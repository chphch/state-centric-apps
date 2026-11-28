"""Aggregate graded runs into the numbers a hypothesis reports, by a plan fixed before any run (README.md, "채점").
This code and each hypothesis's plan (e.g. ../archived/feature_coverage/analysis.json) are pre-registered with the
requests, groups and grading, so nothing below is chosen after the results are seen:

  - Every request the request set keeps runs with every seed of the plan in both arms and is graded (grade.py);
    a missing run or grade stops the aggregation with the list of what is missing. A run the infrastructure
    stops (the model server or the app's server failing) leaves no run.json and is run again, which runner.py
    does for the runs it lacks. What the agent does counts: running out of steps or of context ("unfinished"),
    giving up ("declined") and a wrong answer or change ("incorrect") all fail.
  - A run succeeds when its verdict is "correct". A request's rate in an arm is the share of its seeds that
    succeed, and a set of requests has the mean of its requests' rates, each request weighing the same.
  - The arms are compared request by request, treatment minus baseline. A 95% interval is the 2.5th and 97.5th
    percentile (nearest rank) of RESAMPLES bootstrap draws that resample, with replacement, the virtual users
    who have requests in the set, each drawn user bringing all of theirs; one draw serves both arms and their
    difference, and every set draws from its own fixed seed.
  - Tokens: a run's prompt and completion tokens (thinking included) and steps as runner.py records them; a
    request's value in an arm is the mean over its seeds. The arms are compared by the difference and the ratio
    of their means, over every run (main) and over correct runs only, among the requests where both arms have one.
  - A criterion holds when the lower end of the interval of the difference in its set is above its bound.

    python3 aggregate.py --plan ../archived/feature_coverage/analysis.json --runs <runs dir> [--requests <jsonl>]
The plan names the baseline and treatment arms, the seeds, the groups file (if the sets use groups), the request
attributes to break the results down by (group, a key of the request's cell such as need and action, or one of the request's own fields such as feature), the set
whose tokens are compared, and the criteria. Out: <runs>/summary.json and the tables on stdout.
"""

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runner import REQUESTS  # noqa: E402

RESAMPLES = 10_000
SEED = 20261022
MEASURES = ("prompt_tokens", "completion_tokens", "total_tokens", "steps")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _interval(draws: list[float]) -> list[float]:
    ranked = sorted(draws)
    return [ranked[round(0.025 * (len(ranked) - 1))], ranked[round(0.975 * (len(ranked) - 1))]]


def compare(label: str, cids: list[str], user_of: dict[str, str], base: dict[str, float],
            treat: dict[str, float], ratio: bool = False) -> dict[str, Any]:
    """The arms' means over a set of requests and their difference (and ratio), each with its 95% interval."""
    per_user: dict[str, list[float]] = {}
    for c in cids:
        n, b, t = per_user.get(user_of[c], [0, 0.0, 0.0])
        per_user[user_of[c]] = [n + 1, b + base[c], t + treat[c]]
    sums = [per_user[u] for u in sorted(per_user)]
    n, b, t = (sum(s[i] for s in sums) for i in range(3))
    point = {"baseline": b / n, "treatment": t / n, "difference": (t - b) / n}
    ratio = ratio and all(s[1] > 0 for s in sums)  # no ratio when a user's baseline is zero
    if ratio:
        point["ratio"] = t / b
    draws: dict[str, list[float]] = {k: [] for k in point}
    rng = random.Random(f"{SEED}:{label}")
    for _ in range(RESAMPLES):
        dn = db = dt = 0.0
        for s in rng.choices(sums, k=len(sums)):
            dn, db, dt = dn + s[0], db + s[1], dt + s[2]
        draws["baseline"].append(db / dn)
        draws["treatment"].append(dt / dn)
        draws["difference"].append((dt - db) / dn)
        if ratio:
            draws["ratio"].append(dt / db)
    return {"set": label, "requests": int(n), "users": len(sums),
            **{k: {"mean": v, "interval": _interval(draws[k])} for k, v in point.items()}}


def aggregate(plan_path: Path, runs: Path, requests_path: Path) -> dict[str, Any]:
    plan = json.loads(plan_path.read_text())
    arms = (plan["baseline"], plan["treatment"])
    requests = [r for r in map(json.loads, requests_path.read_text().splitlines()) if not r["excluded"]]
    grades = [g for g in map(json.loads, (runs / "grades.jsonl").read_text().splitlines()) if g["arm"] in arms]
    want = {(a, r["cid"], s) for r in requests for a in arms for s in plan["seeds"]}
    have = Counter((g["arm"], g["cid"], g["seed"]) for g in grades)
    missing, extra, twice = sorted(want - set(have)), sorted(set(have) - want), sorted(k for k, n in have.items() if n > 1)
    if missing or extra or twice:
        sys.exit(f"the runs do not match the plan: {len(missing)} missing {missing[:20]}, {len(extra)} not planned "
                 f"{extra[:20]}, {len(twice)} graded twice {twice[:20]}")

    groups: dict[str, str] = {}
    if plan.get("groups"):
        rows = map(json.loads, (plan_path.parent / plan["groups"]).read_text().splitlines())
        groups = {row["cid"]: row["group"] for row in rows}
        lacking = sorted({r["cid"] for r in requests} - set(groups))
        if lacking:
            sys.exit(f"{len(lacking)} requests have no group: {lacking[:20]}")

    def value(request: dict[str, Any], key: str) -> str:
        if key == "group":
            return groups[request["cid"]]
        return str(request["cell"][key] if key in request["cell"] else request.get(key))

    user_of = {r["cid"]: r["pid"] for r in requests}
    sets = {"all": [r["cid"] for r in requests]}
    for key in plan.get("by", []):
        for v in sorted({value(r, key) for r in requests}):
            sets[f"{key}={v}"] = [r["cid"] for r in requests if value(r, key) == v]

    runs_of: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for g in grades:
        tokens = g.get("tokens") or {}
        measures = {"prompt_tokens": int(tokens.get("prompt_tokens") or 0),
                    "completion_tokens": int(tokens.get("completion_tokens") or 0), "steps": int(g["steps"])}
        measures["total_tokens"] = measures["prompt_tokens"] + measures["completion_tokens"]
        runs_of.setdefault((g["arm"], g["cid"]), []).append({"correct": g["verdict"] == "correct", **measures})
    rate = {a: {c: sum(r["correct"] for r in runs_of[(a, c)]) / len(plan["seeds"]) for c in user_of} for a in arms}

    out: dict[str, Any] = {
        "plan": str(plan_path), "plan_sha256": _sha256(plan_path), "aggregate_sha256": _sha256(Path(__file__)),
        "runs": str(runs), "grades_sha256": _sha256(runs / "grades.jsonl"),
        "runs_commit": (runs / "COMMIT").read_text().strip() if (runs / "COMMIT").exists() else None,
        "baseline": arms[0], "treatment": arms[1], "seeds": plan["seeds"], "resamples": RESAMPLES, "seed": SEED,
        "success": [compare(label, cids, user_of, rate[arms[0]], rate[arms[1]]) for label, cids in sets.items()],
        "verdicts": {},
    }
    for label, cids in sets.items():
        members = set(cids)
        out["verdicts"][label] = {a: dict(Counter(g["verdict"] for g in grades if g["arm"] == a and g["cid"] in members))
                                  for a in arms}

    if plan.get("tokens"):
        (key, v), = plan["tokens"].items()
        label = f"{key}={v}"
        cids = sets[label]
        out["tokens"] = {"set": label, "all_runs": {}, "correct_runs": {}}
        for m in MEASURES:
            mean = {a: {c: sum(r[m] for r in runs_of[(a, c)]) / len(runs_of[(a, c)]) for c in cids} for a in arms}
            out["tokens"]["all_runs"][m] = compare(f"{label}:{m}", cids, user_of, mean[arms[0]], mean[arms[1]],
                                                   ratio=True)
            both = [c for c in cids if all(any(r["correct"] for r in runs_of[(a, c)]) for a in arms)]
            mean = {a: {c: sum(r[m] for r in runs_of[(a, c)] if r["correct"])
                        / sum(r["correct"] for r in runs_of[(a, c)]) for c in both} for a in arms}
            out["tokens"]["correct_runs"][m] = compare(f"{label}:{m}:correct", both, user_of, mean[arms[0]],
                                                       mean[arms[1]], ratio=True) if both else None

    by_label = {s["set"]: s for s in out["success"]}
    out["criteria"] = []
    for criterion in plan.get("criteria", []):
        (key, v), = criterion["set"].items()
        low = by_label[f"{key}={v}"]["difference"]["interval"][0]
        out["criteria"].append({**criterion, "difference_low": low, "holds": low > criterion["above"]})
    out["holds"] = all(c["holds"] for c in out["criteria"]) if out["criteria"] else None
    return out


def _pct(x: float) -> str:
    return f"{100 * x:.1f}"


def report(out: dict[str, Any]) -> str:
    b, t = out["baseline"], out["treatment"]
    lines = ["## Success rate (% of runs; 95% interval)", "",
             f"| set | requests | users | {b} | {t} | {t} - {b} |", "|---|---|---|---|---|---|"]
    for s in out["success"]:
        cells = [f"{_pct(s[k]['mean'])} ({_pct(s[k]['interval'][0])}–{_pct(s[k]['interval'][1])})"
                 for k in ("baseline", "treatment", "difference")]
        lines.append(f"| {s['set']} | {s['requests']} | {s['users']} | " + " | ".join(cells) + " |")
    lines += ["", "## Verdicts (runs)", "", f"| set | {b} | {t} |", "|---|---|---|"]
    for label, by_arm in out["verdicts"].items():
        lines.append(f"| {label} | " + " | ".join(", ".join(f"{k} {n}" for k, n in sorted(by_arm[a].items()))
                                                 for a in (b, t)) + " |")
    if out.get("tokens"):
        lines += ["", f"## Tokens and steps per run in {out['tokens']['set']} (mean; 95% interval)", "",
                  f"| runs | measure | requests | {b} | {t} | {t} - {b} | {t} / {b} |", "|---|---|---|---|---|---|---|"]
        for kind in ("all_runs", "correct_runs"):
            for m, s in out["tokens"][kind].items():
                if s is None:
                    continue
                cells = [f"{s[k]['mean']:,.0f} ({s[k]['interval'][0]:,.0f}–{s[k]['interval'][1]:,.0f})"
                         for k in ("baseline", "treatment", "difference")]
                r = s.get("ratio")
                cells.append(f"{r['mean']:.2f} ({r['interval'][0]:.2f}–{r['interval'][1]:.2f})" if r else "-")
                lines.append(f"| {kind} | {m} | {s['requests']} | " + " | ".join(cells) + " |")
    if out["criteria"]:
        lines += ["", "## Criteria", ""]
        for c in out["criteria"]:
            lines.append(f"- {'holds' if c['holds'] else 'does not hold'}: {c['what']} (lower end "
                         f"{_pct(c['difference_low'])} %p, bound {_pct(c['above'])} %p)")
        lines.append(f"- all criteria hold: {out['holds']}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True, help="the hypothesis's analysis plan (json)")
    parser.add_argument("--runs", type=Path, required=True, help="runner.py's --out, graded by grade.py")
    parser.add_argument("--requests", type=Path, default=REQUESTS / "request_set.jsonl")
    args = parser.parse_args()
    out = aggregate(args.plan.resolve(), args.runs, args.requests)
    (args.runs / "summary.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(report(out))
    print(f"\n-> {args.runs / 'summary.json'}")


if __name__ == "__main__":
    main()
