"""One app's numbers over the three conditions (../README.md §채점 성공률·95% 구간·상한과 맞대기; §결과), by the plan
analysis.json fixed before any agent runs:

  - The stories are those of the request set's requests it keeps (not "excluded"): the same set in all three
    conditions. The stories the experiment leaves out (the trajectory's stories without a kept request, and the
    request writer's left_out.jsonl) are counted and listed, not graded. Every kept request must have one grade for
    the plan's seed in every condition (analysis.json "seeds": one run per request, seed 100; grades.jsonl of each
    condition's folder), none pending (the answer judge, or the expected receipts at the stand-in), and no grade of
    another seed; else this stops with the list of what is missing.
  - A story's success in a condition is its one run's outcome: it is done when every one of its requests is
    "correct" in that run (1), else not (0). A condition's rate is the mean of its stories' successes, each story
    weighing the same. (A plan of more seeds would give each story the share of them it is done in.)
  - The code-only rate is the same with code_verdict in place of verdict: a run the answer judge read counts as a
    failure (principle 4).
  - The 95% interval is the 2.5th and 97.5th percentile (nearest rank) of the plan's "resamples" bootstrap draws from
    its "bootstrap_seed": each draw takes as many features as there are, with replacement, and each drawn feature brings
    all of its stories. One draw serves all three conditions: every rate, the differences between conditions, and the
    rates on the stories the bound counts as supported or not.
  - The bound: per condition, the stories of the set that story_support's judgment counts as supported (inputs/
    supported_sets.json: api for c1, same for c2, random for c3); the rate on those stories and on the others, each with
    its interval from the same draws (a draw with no story on a side leaves that draw out of the side's interval).
    Condition 3 is also split into the stories it received (median order's first N) and the others.
  - Failures by cause: causes.jsonl of each folder (causes.py), runs by final cause; "disputed" is a cause the check
    call did not agree with. Missing when the folder has no causes.jsonl.

    python3 -I scripts/story_aggregate.py aggregate --app A --runs-dir runs --date D --requests JSONL
            [--left-out JSONL] [--plan analysis.json]        # reads runs/<A>-c1|c2|c3-<D>/, writes runs/<A>-all-<D>/aggregate.json and each summary.json
    python3 -I scripts/story_aggregate.py results [--runs-dir runs]            # the tables of results.md, from the aggregate files

Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
CONDS = ("c1", "c2", "c3")
KEY = {"c1": "api", "c2": "same", "c3": "random"}
NAMES = {"c1": "API agent (original app's API)", "c2": "state-centric agent (same release, ported)",
         "c3": "state-centric agent (first release extended in a random order)"}
PLAN = HERE / "analysis.json"
SETS = HERE / "inputs" / "supported_sets.json"
MEDIAN = HERE / "inputs" / "median_order.json"
DIFFS = (("c2", "c1"), ("c3", "c2"), ("c3", "c1"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def interval(draws: list[float]) -> list[float]:
    ranked = sorted(draws)
    return [ranked[round(0.025 * (len(ranked) - 1))], ranked[round(0.975 * (len(ranked) - 1))]]


def load(plan: dict[str, Any], requests: list[dict[str, Any]], grades: dict[str, list[dict[str, Any]]]
         ) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Each story's feature, class and per-condition rates, and what is missing."""
    kept = [r for r in requests if not r.get("excluded")]
    seeds = plan["seeds"]
    missing: list[str] = []
    stories: dict[str, dict[str, Any]] = {}
    for r in kept:
        s = stories.setdefault(r["sid"], {"fid": r["fid"], "class": r["class"], "cids": []})
        if (s["fid"], s["class"]) != (r["fid"], r["class"]):
            missing.append(f"{r['sid']}: its requests name different features or classes")
        s["cids"].append(r["cid"])
    known = {r["cid"] for r in kept}
    for cond in CONDS:
        by_run: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for g in grades[cond]:
            by_run.setdefault((g["cid"], g["seed"]), []).append(g)
        missing += [f"{cond} {c} seed{s}: graded but not a kept request" for c, s in sorted(by_run) if c not in known]
        extra = sorted({s for _, s in by_run} - set(seeds))
        if extra:
            missing.append(f"{cond}: seeds {extra} are not the plan's {seeds}")
        for sid, s in stories.items():
            done, code = [], []
            for seed in seeds:
                found = [by_run.get((c, seed)) or [] for c in s["cids"]]
                for c, f in zip(s["cids"], found):
                    if len(f) != 1:
                        missing.append(f"{cond} {sid} {c} seed{seed}: {len(f)} grades")
                    elif f[0]["decided_by"] == "pending":
                        missing.append(f"{cond} {sid} {c} seed{seed}: waits for the answer judge or expected receipts")
                if all(len(f) == 1 for f in found):
                    done.append(all(f[0]["verdict"] == "correct" for f in found))
                    code.append(all(f[0]["code_verdict"] == "correct" for f in found))
            s.setdefault("rate", {})[cond] = sum(done) / len(seeds)
            s.setdefault("code_rate", {})[cond] = sum(code) / len(seeds)
    return stories, missing


def bootstrap(plan: dict[str, Any], stories: dict[str, dict[str, Any]], sets: dict[str, set[str]],
              first_n: set[str], app: str) -> dict[str, Any]:
    """Point values and intervals of every number from one set of draws."""
    by_feature: dict[str, list[str]] = {}
    for sid in sorted(stories):
        by_feature.setdefault(stories[sid]["fid"], []).append(sid)
    features = [by_feature[f] for f in sorted(by_feature)]
    # a measure is (name, per-story value, per-story weight): its draw is sum(value) / sum(weight) over the drawn stories
    measures: dict[str, tuple[Any, Any]] = {}
    for c in CONDS:
        measures[f"rate:{c}"] = (lambda s, c=c: s["rate"][c], lambda s: 1.0)
        measures[f"code:{c}"] = (lambda s, c=c: s["code_rate"][c], lambda s: 1.0)
        member = sets[KEY[c]]
        measures[f"supported:{c}"] = (lambda s, c=c, m=member: s["rate"][c] if s["sid"] in m else 0.0,
                                      lambda s, m=member: 1.0 if s["sid"] in m else 0.0)
        measures[f"unsupported:{c}"] = (lambda s, c=c, m=member: s["rate"][c] if s["sid"] not in m else 0.0,
                                        lambda s, m=member: 1.0 if s["sid"] not in m else 0.0)
    measures["received:c3"] = (lambda s: s["rate"]["c3"] if s["sid"] in first_n else 0.0,
                               lambda s: 1.0 if s["sid"] in first_n else 0.0)
    measures["notreceived:c3"] = (lambda s: s["rate"]["c3"] if s["sid"] not in first_n else 0.0,
                                  lambda s: 1.0 if s["sid"] not in first_n else 0.0)
    for s in stories.values():
        s.setdefault("sid", None)
    for sid, s in stories.items():
        s["sid"] = sid
    names = list(measures)
    num = {n: [sum(measures[n][0](stories[sid]) for sid in f) for f in features] for n in names}
    den = {n: [sum(measures[n][1](stories[sid]) for sid in f) for f in features] for n in names}
    total = len(features)
    point = {n: (sum(num[n]) / sum(den[n]) if sum(den[n]) else None) for n in names}
    rng = random.Random(f"{plan['bootstrap_seed']}:{app}")
    draws: dict[str, list[float]] = {n: [] for n in names}
    diff_draws: dict[str, list[float]] = {f"{a}-{b}": [] for a, b in DIFFS}
    for _ in range(plan["resamples"]):
        picked = rng.choices(range(total), k=total)
        value: dict[str, float | None] = {}
        for n in names:
            d = sum(den[n][i] for i in picked)
            value[n] = sum(num[n][i] for i in picked) / d if d else None
            if value[n] is not None:
                draws[n].append(value[n])
        for a, b in DIFFS:
            diff_draws[f"{a}-{b}"].append(value[f"rate:{a}"] - value[f"rate:{b}"])
    cells = {n: {"mean": point[n], "interval": interval(draws[n]) if draws[n] else None, "draws": len(draws[n])}
             for n in names}
    diffs = {k: {"mean": point[f"rate:{k.split('-')[0]}"] - point[f"rate:{k.split('-')[1]}"], "interval": interval(v)}
             for k, v in diff_draws.items()}
    return {"features": total, "cells": cells, "differences": diffs}


def cause_counts(cond_dir: Path, grades: list[dict[str, Any]]) -> dict[str, Any] | None:
    path = cond_dir / "causes.jsonl"
    if not path.exists():
        return None
    causes = {(r["cid"], r["seed"]): r for r in read_jsonl(path)}
    failed = [g for g in grades if g["verdict"] != "correct"]
    missing = [(g["cid"], g["seed"]) for g in failed if (g["cid"], g["seed"]) not in causes]
    if missing:
        raise SystemExit(f"{cond_dir.name}: {len(missing)} failed runs have no cause row, e.g. {missing[:3]}")
    runs = Counter(causes[(g["cid"], g["seed"])]["final"] for g in failed)
    chosen = Counter(causes[(g["cid"], g["seed"])]["cause"] for g in failed)
    return {"failed_runs": len(failed), "by_final_cause": dict(sorted(runs.items())),
            "by_chosen_cause": dict(sorted(chosen.items())), "disputed": runs.get("disputed", 0)}


def aggregate(app: str, runs_dir: Path, date: str, requests_path: Path, left_out_path: Path | None,
              plan_path: Path) -> dict[str, Any]:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    requests = read_jsonl(requests_path)
    dirs = {c: runs_dir / f"{app}-{c}-{date}" for c in CONDS}
    grades = {c: read_jsonl(dirs[c] / "grades.jsonl") for c in CONDS}
    empty = [c for c in CONDS if not grades[c]]
    if empty:
        sys.exit(f"no grades.jsonl in {[str(dirs[c]) for c in empty]}")
    stories, missing = load(plan, requests, grades)
    if missing:
        sys.exit(f"not everything planned is graded ({len(missing)}):\n" + "\n".join(missing[:50]))
    committed = json.loads(SETS.read_text(encoding="utf-8"))
    app_sets = committed["apps"][app]
    sets = {k: set(v) for k, v in app_sets["sets"].items()}
    first_n = set(json.loads(MEDIAN.read_text(encoding="utf-8"))["apps"][app]["stories"])
    trajectory_stories = {s for v in app_sets["sets"].values() for s in v}  # at least the supported ones; total below
    result = bootstrap(plan, stories, sets, first_n, app)
    in_set = set(stories)
    left_rows = read_jsonl(left_out_path) if left_out_path else []
    kept_cids = {r["cid"] for r in requests if not r.get("excluded")}
    excluded = [r for r in requests if r.get("excluded")]
    out: dict[str, Any] = {
        "app": app, "date": date, "aggregate_code_sha256": sha256(Path(__file__)), "plan": str(plan_path.name),
        "plan_sha256": sha256(plan_path), "supported_sets_sha256": sha256(SETS),
        "story_support_commit": committed["story_support_commit"], "requests_sha256": sha256(requests_path),
        "seeds": plan["seeds"], "resamples": plan["resamples"], "bootstrap_seed": plan["bootstrap_seed"],
        "half_way_release": app_sets["half_way_release"], "N": app_sets["N"],
        "trajectory_stories": app_sets["stories"], "stories": len(in_set), "features": result["features"],
        "x_stories": sum(s["class"] == "X" for s in stories.values()),
        "left_out": {"stories": app_sets["stories"] - len(in_set), "requests_excluded": len(excluded),
                     "left_out_rows": len(left_rows),
                     "by_reason": dict(Counter((r.get("rule") or r.get("exclude_reason") or "")[:80] for r in
                                               (left_rows or excluded)))},
        "bound": {KEY[c]: len(sets[KEY[c]] & in_set) for c in CONDS},
        "grades_sha256": {c: sha256(dirs[c] / "grades.jsonl") for c in CONDS},
        "conditions": {}, "differences": result["differences"],
    }
    cells = result["cells"]
    for c in CONDS:
        out["conditions"][c] = {
            "name": NAMES[c], "key": KEY[c],
            "success": {k: cells[f"rate:{c}"][k] for k in ("mean", "interval")},
            "code_only": {k: cells[f"code:{c}"][k] for k in ("mean", "interval")},
            "on_supported": {**{k: cells[f"supported:{c}"][k] for k in ("mean", "interval", "draws")},
                             "stories": len(sets[KEY[c]] & in_set)},
            "on_unsupported": {**{k: cells[f"unsupported:{c}"][k] for k in ("mean", "interval", "draws")},
                               "stories": len(in_set - sets[KEY[c]])},
            "judged_runs": sum(g["decided_by"] == "answer_judge" for g in grades[c]),
            "verdicts": dict(Counter(g["compared"].get("outcome") or g["verdict"] for g in grades[c])),
            "causes": cause_counts(dirs[c], grades[c]),
            "per_story": {sid: {"fid": s["fid"], "class": s["class"], "rate": s["rate"][c], "code_rate": s["code_rate"][c]}
                          for sid, s in sorted(stories.items())},
        }
    out["conditions"]["c3"]["received"] = {**{k: cells["received:c3"][k] for k in ("mean", "interval", "draws")},
                                           "stories": len(first_n & in_set)}
    out["conditions"]["c3"]["not_received"] = {**{k: cells["notreceived:c3"][k] for k in ("mean", "interval", "draws")},
                                               "stories": len(in_set - first_n)}
    all_dir = runs_dir / f"{app}-all-{date}"
    all_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
    (all_dir / "aggregate.json").write_text(text, encoding="utf-8")
    agg_hash = hashlib.sha256(text.encode()).hexdigest()
    for c in CONDS:  # each condition's summary.json: its slice, and the joint file it was drawn with
        summary = {"app": app, "cond": c, "date": date, "aggregate_sha256": agg_hash, "stories": len(in_set),
                   "features": result["features"], "x_stories": out["x_stories"], "bound_stories": out["bound"][KEY[c]],
                   "seeds": plan["seeds"], "resamples": plan["resamples"], "bootstrap_seed": plan["bootstrap_seed"],
                   "grades_sha256": out["grades_sha256"][c],
                   **{k: v for k, v in out["conditions"][c].items() if k != "per_story"},
                   "per_story": out["conditions"][c]["per_story"]}
        (dirs[c] / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{app}: {len(in_set)} stories from {result['features']} features; wrote {all_dir / 'aggregate.json'} and "
          f"the three summary.json")
    return out


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}"


def cell(d: dict[str, Any]) -> str:
    return f"{pct(d['mean'])}% ({pct(d['interval'][0])}–{pct(d['interval'][1])})" if d.get("interval") else f"{pct(d['mean'])}%"


BEGIN, END = "<!-- story_aggregate:begin (written by scripts/story_aggregate.py results; do not edit by hand) -->", \
    "<!-- story_aggregate:end -->"


def results_text(aggs: list[dict[str, Any]]) -> str:
    lines = [BEGIN, "", "## Story success by condition (mean over stories; 95% interval from the feature bootstrap)", "",
             "| app | stories (X) | features | c1: API agent | c2: same release, ported | c3: extended, random order | c2 − c1 | c3 − c2 | c3 − c1 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for a in aggs:
        c, d = a["conditions"], a["differences"]
        lines.append(f"| {a['app']} | {a['stories']} ({a['x_stories']}) | {a['features']} | " + " | ".join(
            cell(c[k]["success"]) for k in CONDS) + " | " + " | ".join(cell(d[k]) for k in ("c2-c1", "c3-c2", "c3-c1")) + " |")
    lines += ["", "## Code-only success (an answer the answer-reading call read counts as a failure)", "",
              "| app | c1 | c2 | c3 | runs the answer-reading call read (c1, c2, c3) |", "|---|---|---|---|---|"]
    for a in aggs:
        c = a["conditions"]
        lines.append(f"| {a['app']} | " + " | ".join(cell(c[k]["code_only"]) for k in CONDS) + " | "
                     + ", ".join(str(c[k]["judged_runs"]) for k in CONDS) + " |")
    lines += ["", "## Against the LLM-judged bound (success on the stories the judgment counts as supported, and on the others)", "",
              "| app | condition | bound (stories of the set) | success on supported | success on the others |", "|---|---|---|---|---|"]
    for a in aggs:
        for k in CONDS:
            c = a["conditions"][k]
            lines.append(f"| {a['app']} | {k} | {c['on_supported']['stories']} of {a['stories']} | {cell(c['on_supported'])} | "
                         f"{cell(c['on_unsupported'])} ({c['on_unsupported']['stories']} stories) |")
    lines += ["", "## Condition 3 on the stories it received (the median order's first N) and on the others", "",
              "| app | N received | success on received | success on the others |", "|---|---|---|---|"]
    for a in aggs:
        c3 = a["conditions"]["c3"]
        lines.append(f"| {a['app']} | {c3['received']['stories']} | {cell(c3['received'])} | {cell(c3['not_received'])} |")
    lines += ["", "## Failed runs by cause (cause call; `disputed` = the check call did not agree)", "",
              "| app | condition | failed runs | misread | composed | refused | no_place | disputed |", "|---|---|---|---|---|---|---|---|"]
    for a in aggs:
        for k in CONDS:
            cz = a["conditions"][k]["causes"]
            if cz is None:
                lines.append(f"| {a['app']} | {k} | (causes not chosen yet) | | | | | |")
                continue
            b = cz["by_final_cause"]
            lines.append(f"| {a['app']} | {k} | {cz['failed_runs']} | " + " | ".join(
                str(b.get(x, 0)) for x in ("misread", "composed", "refused", "no_place", "disputed")) + " |")
    lines += ["", "## Stories left out", "",
              "| app | trajectory stories | in the experiment | left out | requests excluded | by reason |", "|---|---|---|---|---|---|"]
    for a in aggs:
        lo = a["left_out"]
        lines.append(f"| {a['app']} | {a['trajectory_stories']} | {a['stories']} | {lo['stories']} | {lo['requests_excluded']} | "
                     + "; ".join(f"{k}: {v}" for k, v in sorted(lo["by_reason"].items())) + " |")
    lines += ["", "Inputs: " + "; ".join(
        f"{a['app']} aggregate over grades {a['grades_sha256']['c1'][:10]}/{a['grades_sha256']['c2'][:10]}/"
        f"{a['grades_sha256']['c3'][:10]}, story_support {a['story_support_commit'][:10]}, {a['resamples']} draws seed "
        f"{a['bootstrap_seed']}" for a in aggs), "", END]
    return "\n".join(lines) + "\n"


def write_results(aggs: list[dict[str, Any]], path: Path) -> None:
    block = results_text(aggs)
    old = path.read_text(encoding="utf-8") if path.exists() else "# Story success at the half-way release: results\n\n"
    if BEGIN in old and END in old:
        head, rest = old.split(BEGIN, 1)
        tail = rest.split(END, 1)[1].lstrip("\n")
        new = head + block + ("\n" + tail if tail else "")
    else:
        new = old.rstrip("\n") + "\n\n" + block
    path.write_text(new, encoding="utf-8")
    print(f"wrote {path}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("aggregate")
    g.add_argument("--app", required=True)
    g.add_argument("--runs-dir", type=Path, default=HERE / "runs")
    g.add_argument("--date", required=True)
    g.add_argument("--requests", type=Path, required=True)
    g.add_argument("--left-out", type=Path)
    g.add_argument("--plan", type=Path, default=PLAN)
    r = sub.add_parser("results")
    r.add_argument("--runs-dir", type=Path, default=HERE / "runs")
    r.add_argument("--date")
    r.add_argument("--out", type=Path, default=HERE / "results.md")
    a = ap.parse_args()
    if a.cmd == "aggregate":
        aggregate(a.app, a.runs_dir, a.date, a.requests, a.left_out, a.plan)
        return 0
    found = {}
    for app in ("immich", "listenbrainz", "wger"):
        paths = sorted(a.runs_dir.glob(f"{app}-all-{a.date or '*'}/aggregate.json"))
        if paths:
            found[app] = json.loads(paths[-1].read_text(encoding="utf-8"))
    if not found:
        sys.exit(f"no <app>-all-<date>/aggregate.json under {a.runs_dir}")
    write_results(list(found.values()), a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
