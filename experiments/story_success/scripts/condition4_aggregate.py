"""Condition 4's numbers (the strawman, ../README.md §조건 4, §채점 의 조건 4 줄), per app, beside experiment 1's
aggregate: story_aggregate.py's files stay as they are, so conditions 1-3 and their registration do not change.

    python3 -I scripts/condition4_aggregate.py aggregate --app A --runs-dir RUNS --date D --requests JSONL
            [--plan analysis.json] [--provisional] [--all-stories] [--driver-folder DIR] [--base AGGREGATE]
            [--stopped FILE]
                                    # reads RUNS/<A>-c4-<D>/{grades.jsonl,condition4.jsonl}, writes its aggregate.json
    python3 -I scripts/condition4_aggregate.py results --runs-dir RUNS [--date D] [--provisional] [--all-stories]
                                    # the table of results.md, between its own markers

What it reads, in RUNS/<A>-c4-<D>/: grades.jsonl, story_grade.py's grades of condition 4's runs (condition 2's check
SELECTs), and condition4.jsonl, condition4_grade.py grade's rows of the same runs (`--out` there). Both have one row
per run of the plan's seed (analysis.json "seeds"); condition4.jsonl's seed is the run folder's name (seed100).

  - The stories: story_aggregate.selection with the plan's story_limit, the first k requests in the driver's order,
    checked with story_aggregate.check_driver against condition 4's driver tag (TAG, runs/e4/story_limit.<app>.json)
    when its files are there. --all-stories: every story of the measured plan (aggregate.every.json).
  - A run succeeds when story_grade.py's verdict is "correct" and condition4_grade.py's `fails` is false; the
    code-only success uses code_verdict in place of verdict. A story's success is the share of its runs that succeed
    (one run per request: 0 or 1); the rate is the mean over stories, each weighing the same.
  - The rule breaks, as condition4_grade.py reports them: a run breaks the rules when `fails` is true; counted apart,
    a new violation of a State constraint (`violations` not empty) and an app-filled column or Trigger row left out or
    written otherwise (`app_writes` not empty). Rows whose app_writes is the reference change failing on condition
    2's app ("the reference change fails ...") are counted too, under reference_failed, since the grader fails them.
    Writes past the Access rules are not counted: the design does not check them (README §조건 4) and the grader
    reports no such field. A run whose violation view failed on its end state (`view_errors`) is counted, not failed.
  - The 95% intervals: the feature bootstrap of story_aggregate.bootstrap, the same draws (seed
    "<bootstrap_seed>:<app>", features in fid order, the plan's resamples). With --base (experiment 1's aggregate.json
    over the same stories) the stories also carry conditions 1-3's outcomes, and the differences c2 − c4 and c1 − c4
    come from the same draws as condition 4's rate; on exactly the base's stories these are the base's draws.
  - The analyses decided before any grade (analysis.json "subsets", story_aggregate.subsets): every number again on
    the stories without those of the requests listed.
  - A run that never finishes: story_aggregate.run_limit's rule (README §채점) on condition 4's tag folder; such a
    run fails, has no condition-4 row, and is counted under timeouts, not as a rule break.
  - --provisional: the stories whose every run has both rows (none pending) are aggregated, the others listed.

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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_aggregate as agg  # noqa: E402 - beside this file (selection, check_driver, subsets, interval)

TAG = "e4"  # condition 4's driver tag (README §조건 4; harness/driver.py runs it alone)
REFERENCE_FAILED = "the reference change fails on condition 2's app"
BASE_DIFFS = (("c2", "c4"), ("c1", "c4"))


def seed_of(value: Any) -> int:
    return int(str(value).removeprefix("seed"))


def load(plan: dict[str, Any], requests: list[dict[str, Any]], grades: list[dict[str, Any]],
         c4rows: list[dict[str, Any]], provisional: bool) -> tuple[dict[str, dict[str, Any]], list[str], list[str]]:
    """Each story's feature, class, success, code-only success and rule breaks; what is wrong; what is not there yet
    (provisional only)."""
    kept = [r for r in requests if not r.get("excluded")]
    known = {r["cid"] for r in kept}
    seeds = plan["seeds"]
    by_grade: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for g in grades:
        by_grade.setdefault((g["cid"], g["seed"]), []).append(g)
    by_c4: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for r in c4rows:
        by_c4.setdefault((r["cid"], seed_of(r["seed"])), []).append(r)
    wrong, not_yet = [], {}
    for name, rows in (("grades.jsonl", by_grade), ("condition4.jsonl", by_c4)):
        wrong += [f"{name} {c} seed{s}: not a request evaluated" for c, s in sorted(rows) if c not in known]
        extra = sorted({s for _, s in rows} - set(seeds))
        if extra:
            wrong.append(f"{name}: seeds {extra} are not the plan's {seeds}")
    stories: dict[str, dict[str, Any]] = {}
    for r in kept:
        s = stories.setdefault(r["sid"], {"fid": r["fid"], "class": r["class"], "cids": []})
        s["cids"].append(r["cid"])
    for sid, s in stories.items():
        runs, by_seed = [], {}
        for seed in seeds:
            for cid in s["cids"]:
                g, c = by_grade.get((cid, seed)) or [], by_c4.get((cid, seed)) or []
                if len(g) == 1 and g[0]["decided_by"] == "timeout" and not c:  # no end state to check
                    c = [{"cid": cid, "seed": f"seed{seed}", "violations": {}, "view_errors": [], "app_writes": None,
                          "fails": False, "timeout": True}]
                lack = [n for n, v in (("graded", g), ("condition-4 checked", c)) if not v]
                if g and len(g) == 1 and g[0]["decided_by"] == "pending":
                    lack.append("story_grade pending")
                if lack and provisional and len(g) <= 1 and len(c) <= 1:
                    not_yet.setdefault(sid, []).append(f"{cid} seed{seed}: not " + ", ".join(lack))
                    continue
                if len(g) != 1 or len(c) != 1 or g[0]["decided_by"] == "pending":
                    wrong.append(f"{sid} {cid} seed{seed}: {len(g)} grades, {len(c)} condition-4 rows"
                                 + (" (pending)" if len(g) == 1 and g[0]["decided_by"] == "pending" else ""))
                    continue
                runs.append((g[0], c[0]))
                by_seed.setdefault(seed, []).append((g[0], c[0]))
        if sid in not_yet or len(runs) != len(seeds) * len(s["cids"]):
            continue
        n = len(seeds)
        per_seed = list(by_seed.values())  # a story is done in a seed when all its requests are
        s["rate"] = sum(all(g["verdict"] == "correct" and not c["fails"] for g, c in part) for part in per_seed) / n
        s["code_rate"] = sum(all(g["code_verdict"] == "correct" and not c["fails"] for g, c in part)
                             for part in per_seed) / n
        s["story_grade_rate"] = sum(all(g["verdict"] == "correct" for g, _ in part) for part in per_seed) / n
        s["runs"] = [{"cid": g["cid"], "seed": g["seed"], "verdict": g["verdict"], "c4": c} for g, c in runs]
    stories = {sid: s for sid, s in stories.items() if "rate" in s}
    return stories, wrong, [f"{sid}: " + "; ".join(v) for sid, v in sorted(not_yet.items())]


def breaks(row: dict[str, Any]) -> dict[str, bool]:
    """What condition4_grade.py's row says the run broke."""
    writes = row.get("app_writes") or []
    reference = any(str(w).startswith(REFERENCE_FAILED) for w in writes)
    return {"broke": bool(row["fails"]), "violation": bool(row.get("violations")),
            "app_writes": bool(writes) and not reference, "reference_failed": reference,
            "not_compared": row.get("app_writes") is None and not row.get("timeout"),
            "view_errors": bool(row.get("view_errors")), "timeout": bool(row.get("timeout"))}


def bootstrap(plan: dict[str, Any], stories: dict[str, dict[str, Any]], measures: dict[str, Any],
              diffs: tuple[tuple[str, str], ...], key: str) -> dict[str, Any]:
    """story_aggregate.bootstrap's draws over these stories: features in fid order, rng seeded
    "<bootstrap_seed>:<key>", each draw as many features as there are, with replacement; a measure is (value, weight)
    per story, its draw sum(value) / sum(weight) over the drawn stories."""
    by_feature: dict[str, list[str]] = {}
    for sid in sorted(stories):
        by_feature.setdefault(stories[sid]["fid"], []).append(sid)
    features = [by_feature[f] for f in sorted(by_feature)]
    names = list(measures)
    num = {n: [sum(measures[n][0](stories[sid]) for sid in f) for f in features] for n in names}
    den = {n: [sum(measures[n][1](stories[sid]) for sid in f) for f in features] for n in names}
    total = len(features)
    point = {n: (sum(num[n]) / sum(den[n]) if sum(den[n]) else None) for n in names}
    rng = random.Random(f"{plan['bootstrap_seed']}:{key}")
    draws: dict[str, list[float]] = {n: [] for n in names}
    diff_draws: dict[str, list[float]] = {f"{a}-{b}": [] for a, b in diffs}
    for _ in range(plan["resamples"]):
        picked = rng.choices(range(total), k=total)
        value: dict[str, float | None] = {}
        for n in names:
            d = sum(den[n][i] for i in picked)
            value[n] = sum(num[n][i] for i in picked) / d if d else None
            if value[n] is not None:
                draws[n].append(value[n])
        for a, b in diffs:
            diff_draws[f"{a}-{b}"].append(value[f"rate:{a}"] - value[f"rate:{b}"])
    cells = {n: {"mean": point[n], "interval": agg.interval(draws[n]) if draws[n] else None} for n in names}
    differences = {k: {"mean": point[f"rate:{k.split('-')[0]}"] - point[f"rate:{k.split('-')[1]}"],
                       "interval": agg.interval(v)} for k, v in diff_draws.items()}
    return {"features": total, "cells": cells, "differences": differences}


def numbers(plan: dict[str, Any], stories: dict[str, dict[str, Any]], key: str, base: bool) -> dict[str, Any]:
    """Every number of condition 4 over these stories."""
    one = lambda s: 1.0  # noqa: E731
    measures: dict[str, Any] = {"rate:c4": (lambda s: s["rate"], one), "code:c4": (lambda s: s["code_rate"], one),
                                "story_grade:c4": (lambda s: s["story_grade_rate"], one)}
    kinds = ("broke", "violation", "app_writes")
    for k in kinds:  # the share of runs, each story weighing as many runs as it has
        measures[f"share:{k}"] = (lambda s, k=k: sum(breaks(r["c4"])[k] for r in s["runs"]), lambda s: len(s["runs"]))
    if base:
        for c in ("c1", "c2", "c3"):
            measures[f"rate:{c}"] = (lambda s, c=c: s["base"][c], one)
    res = bootstrap(plan, stories, measures, BASE_DIFFS if base else (), key)
    cells = res["cells"]
    runs = [r for s in stories.values() for r in s["runs"]]
    counted = Counter(k for r in runs for k, v in breaks(r["c4"]).items() if v)
    out: dict[str, Any] = {
        "stories": len(stories), "features": res["features"], "runs": len(runs),
        "success": cells["rate:c4"], "code_only": cells["code:c4"], "story_grade_only": cells["story_grade:c4"],
        "passed_story_grade_failed_condition4": sum(r["verdict"] == "correct" and r["c4"]["fails"] for r in runs),
        "rule_breaks": {**{k: {"runs": counted.get(k, 0), "share": cells[f"share:{k}"]} for k in kinds},
                        "violation_and_app_writes": sum(breaks(r["c4"])["violation"] and breaks(r["c4"])["app_writes"]
                                                        for r in runs),
                        **{k: counted.get(k, 0) for k in ("reference_failed", "not_compared", "view_errors")},
                        "timeouts": counted.get("timeout", 0),
                        "by_constraint": dict(sorted(Counter(rule for r in runs
                                                             for rule in (r["c4"].get("violations") or {})).items()))}}
    if base:
        out["base_success"] = {c: cells[f"rate:{c}"] for c in ("c1", "c2", "c3")}
        out["differences"] = res["differences"]
    return out


def aggregate(app: str, runs_dir: Path, date: str, requests_path: Path, plan_path: Path, provisional: bool = False,
              all_stories: bool = False, driver_folder: Path | None = None, base_path: Path | None = None,
              stopped_path: Path | None = None) -> dict[str, Any]:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    requests = agg.read_jsonl(requests_path)
    rule = None if all_stories else plan.get("story_limit")
    picked = agg.selection(app, requests, rule)
    planned = {r["cid"] for r in requests if not r.get("excluded")}
    outside = planned - set(picked) if picked is not None else set()
    tag_folder = driver_folder or runs_dir / TAG
    driver = agg.check_driver(app, picked, rule, tag_folder) if picked is not None else None
    evaluated = [r for r in requests if r["cid"] not in outside]
    folder = runs_dir / f"{app}-c4-{date}"
    paths = {"grades": folder / "grades.jsonl", "condition4": folder / "condition4.jsonl"}
    lacking = [str(p) for p in paths.values() if not p.exists()]
    if lacking:
        sys.exit(f"{app}: no {', '.join(lacking)}")
    grades = [g for g in agg.read_jsonl(paths["grades"]) if g["cid"] not in outside]
    c4rows = [r for r in agg.read_jsonl(paths["condition4"]) if r["cid"] not in outside]
    graded = {"c4": grades}
    timeouts = agg.run_limit(app, ("c4",), evaluated, graded, plan["seeds"], tag_folder, stopped_path, provisional)
    grades = graded["c4"]
    stories, wrong, not_yet = load(plan, evaluated, grades, c4rows, provisional)
    if wrong:
        sys.exit(f"{app}: not everything planned is graded and checked ({len(wrong)}):\n" + "\n".join(wrong[:50]))
    base = None
    if base_path is not None:
        base = json.loads(base_path.read_text(encoding="utf-8"))
        if base.get("app") != app or bool(base.get("all_stories")) != (picked is None) or \
                (picked is not None and (base.get("selection") or {}).get("cids") != picked):
            sys.exit(f"{base_path}: not experiment 1's aggregate of {app} over the same stories")
        per = {c: base["conditions"][c]["per_story"] for c in ("c1", "c2", "c3")}
        missing = sorted(sid for sid in stories if sid not in per["c1"])
        if missing:
            sys.exit(f"{base_path}: has no outcome for {len(missing)} stories, e.g. {missing[:5]}")
        for sid, s in stories.items():
            s["base"] = {c: per[c][sid]["rate"] for c in per}
    chosen = agg.subsets(plan, app, requests, provisional)
    out: dict[str, Any] = {
        "app": app, "date": date, "condition": "c4", "tag": TAG,
        "aggregate_code_sha256": agg.sha256(Path(__file__)), "story_aggregate_sha256": agg.sha256(Path(agg.__file__)),
        "plan_sha256": agg.sha256(plan_path), "requests_sha256": agg.sha256(requests_path),
        "grades_sha256": agg.sha256(paths["grades"]), "condition4_sha256": agg.sha256(paths["condition4"]),
        "seeds": plan["seeds"], "resamples": plan["resamples"], "bootstrap_seed": plan["bootstrap_seed"],
        "all_stories": picked is None,
        "selection": None if picked is None else {"rule": rule, "planned": len(planned), "evaluated": len(picked),
                                                  "cids": picked, "driver_check": driver},
        "base": None if base is None else {"path": str(base_path), "sha256": agg.sha256(base_path)},
        "x_stories": sum(s["class"] == "X" for s in stories.values()), "timeouts": timeouts.get("c4", []),
        **numbers(plan, stories, app, base is not None),
        "analyses": {},
        "per_story": {sid: {"fid": s["fid"], "class": s["class"], "rate": s["rate"], "code_rate": s["code_rate"],
                            "breaks": [k for r in s["runs"] for k, v in breaks(r["c4"]).items() if v]}
                      for sid, s in sorted(stories.items())},
    }
    for name, cids in chosen.items():
        if isinstance(cids, str):
            out["analyses"][name] = {"pending": cids}
            continue
        drop = {r["sid"] for r in evaluated if not r.get("excluded") and r["cid"] in cids}
        rest = {sid: s for sid, s in stories.items() if sid not in drop}
        out["analyses"][name] = {"stories_left_out": len(drop & set(stories)),
                                 **numbers(plan, rest, f"{app}:{name}", base is not None)}
    if provisional:
        out["provisional"] = True
        out["not_yet"] = {"stories": len(not_yet), "lines": not_yet}
    target = folder / ("aggregate.every.json" if all_stories else "aggregate.json")
    target.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{app} c4: {out['stories']} stories from {out['features']} features"
          + (f" (provisional: {len(not_yet)} not yet)" if provisional else "") + f"; wrote {target}")
    return out


def markers(provisional: bool = False, all_stories: bool = False) -> tuple[str, str]:
    name = "condition4_aggregate" + (":all_stories" if all_stories else "") + (":provisional" if provisional else "")
    flags = (" --all-stories" if all_stories else "") + (" --provisional" if provisional else "")
    return (f"<!-- {name}:begin (written by scripts/condition4_aggregate.py results{flags}; do not edit by hand) -->",
            f"<!-- {name}:end -->")


def results_text(aggs: list[dict[str, Any]], provisional: bool = False, all_stories: bool = False) -> str:
    begin, end = markers(provisional, all_stories)
    cell, pct = agg.cell, agg.pct
    lines = [begin, "", agg.stories_line(aggs), ""]
    if provisional:
        lines += ["Provisional: " + ", ".join(f"{a['app']} {a['not_yet']['stories']} stories not yet" for a in aggs)
                  + ".", ""]
    lines += ["### Condition 4: rules given only as text (success: story_grade passes and condition4_grade finds no "
              "fail; 95% interval from the feature bootstrap)", "",
              "| app | analysis | stories (features) | c4 success | c4 code only | story_grade alone | c2 − c4 | c1 − c4 "
              "| runs breaking rules | new constraint violations | app-filled columns or Trigger rows | reference failed "
              "| at the run limit |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for a in aggs:
        for name, v in [("all", a)] + sorted(a["analyses"].items()):
            if "pending" in v:
                lines.append(f"| {a['app']} | {agg.ANALYSES.get(name, name)} | (list not recorded yet) |"
                             + " |" * 10)
                continue
            d, rb = v.get("differences") or {}, v["rule_breaks"]
            lines.append(
                f"| {a['app']} | {'every story evaluated' if name == 'all' else agg.ANALYSES.get(name, name)} | "
                f"{v['stories']} ({v['features']}) | {cell(v['success'])} | {cell(v['code_only'])} | "
                f"{pct(v['story_grade_only']['mean'])}% | "
                + " | ".join(cell(d[k]) if k in d else "–" for k in ("c2-c4", "c1-c4")) + " | "
                + " | ".join(f"{rb[k]['runs']} ({cell(rb[k]['share'])})" for k in ("broke", "violation", "app_writes"))
                + f" | {rb['reference_failed']} | {rb['timeouts']} |")
    lines += ["", "Writes past the Access rules are not counted (README §조건 4). Inputs: " + "; ".join(
        f"{a['app']} grades {a['grades_sha256'][:10]}, condition4 {a['condition4_sha256'][:10]}"
        + (f", base {a['base']['sha256'][:10]}" if a.get("base") else "") for a in aggs), "", end]
    return "\n".join(lines) + "\n"


def write_results(aggs: list[dict[str, Any]], path: Path, provisional: bool = False, all_stories: bool = False) -> None:
    """The block between its markers; without them, after story_aggregate's block of the same kind, else appended."""
    begin, end = markers(provisional, all_stories)
    block = results_text(aggs, provisional, all_stories)
    old = path.read_text(encoding="utf-8")
    if begin in old and end in old:
        head, rest = old.split(begin, 1)
        new = head + block + rest.split(end, 1)[1].lstrip("\n")
    else:
        anchor = agg.markers(provisional, all_stories)[1] + "\n"
        new = old.replace(anchor, anchor + "\n" + block, 1) if anchor in old else old.rstrip("\n") + "\n\n" + block
    path.write_text(new, encoding="utf-8")
    print(f"wrote {path}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("aggregate")
    g.add_argument("--app", required=True)
    g.add_argument("--runs-dir", type=Path, default=agg.HERE / "runs")
    g.add_argument("--date", required=True)
    g.add_argument("--requests", type=Path, required=True)
    g.add_argument("--plan", type=Path, default=agg.PLAN)
    g.add_argument("--provisional", action="store_true")
    g.add_argument("--all-stories", action="store_true")
    g.add_argument("--driver-folder", type=Path, help=f"condition 4's driver tag folder (default RUNS_DIR/{TAG})")
    g.add_argument("--base", type=Path, help="experiment 1's aggregate.json of the app over the same stories")
    g.add_argument("--stopped", type=Path, help="as story_aggregate.py's --stopped, from condition 4's tag folder")
    r = sub.add_parser("results")
    r.add_argument("--runs-dir", type=Path, default=agg.HERE / "runs")
    r.add_argument("--date")
    r.add_argument("--out", type=Path, default=agg.HERE / "results.md")
    r.add_argument("--plan", type=Path, default=agg.PLAN)
    r.add_argument("--provisional", action="store_true")
    r.add_argument("--all-stories", action="store_true")
    a = ap.parse_args()
    if a.cmd == "aggregate":
        aggregate(a.app, a.runs_dir, a.date, a.requests, a.plan, a.provisional, a.all_stories, a.driver_folder,
                  a.base, a.stopped)
        return 0
    name = "aggregate.every.json" if a.all_stories else "aggregate.json"
    found = {}
    for app in ("immich", "listenbrainz", "wger"):
        paths = sorted(a.runs_dir.glob(f"{app}-c4-{a.date or '*'}/{name}"))
        if paths:
            found[app] = json.loads(paths[-1].read_text(encoding="utf-8"))
    if not found:
        sys.exit(f"no <app>-c4-<date>/{name} under {a.runs_dir}")
    rule = json.loads(a.plan.read_text(encoding="utf-8")).get("story_limit")
    wrong = sorted(app for app, v in found.items() if bool(v.get("provisional")) != a.provisional
                   or not agg.same_stories(v, rule, a.all_stories))
    if wrong:
        sys.exit(f"{', '.join(wrong)}: the latest condition-4 aggregate is not of the kind asked for "
                 "(provisional or not; story_limit or every story); aggregate again")
    write_results(list(found.values()), a.out, a.provisional, a.all_stories)
    return 0


if __name__ == "__main__":
    sys.exit(main())
