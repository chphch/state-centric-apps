"""Where the first experiment's differences between the API agent (c1) and the state-centric agents (c2, c3) come
from, for the paper's §7.2 result paragraphs: a breakdown of the graded runs, not part of the pre-registered analysis
(it is not hashed by inputs/prereg.<app>.json and changes no grade). Run it where the outputs are (casablanca), or on a
copy of the files it reads.

    python3 -I scripts/story_gains.py --runs-dir RUNS --date D [--apps immich listenbrainz wger] [--out JSON]

Over the stories the paper keeps (figure_data.analysis_set, analysis without_load_mismatch, on
RUNS/<app>-all-<D>/aggregate.json), with each story's one run per condition from RUNS/<app>-<c>-<D>/grades.jsonl and
the failed runs' causes from RUNS/<app>-<c>-<D>/causes.jsonl ("final"), it counts
  lost:   stories c1 completes that c2 (or c3) does not;
  gained: stories c2 (or c3) completes that c1 does not, split by the cause of c1's failed run: no_place (the
          release's API has no place for the data) or another cause (the API could have done it in principle);
          for the latter, the API calls of c1's run against the statements of c2's (or c3's) run; for c3 the
          no_place ones are also split by whether c3's app was built from the story (inputs/median_order.json);
  failed with a place: c3's failed runs whose cause is not no_place;
  built over ported: stories c3 completes that c2 does not (and the reverse), split by the cause of c2's failed run:
          no_place (the ported app, which stores what the release stores, has no place for the data) or another
          cause, and the no_place ones by whether c3's app was built from the story.
The request ids of each set are printed, so the paper's examples can be read from the requests and the runs.
"all" adds each count up over the apps, with the three conditions' success rates over the apps' stories taken
together: the paper's result paragraphs state these totals, not each app's (@user 2026-12-01).
STORY_SUCCESS_OUT is the output root that holds <app>/requests/request_set.jsonl. Standard library.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_aggregate as agg  # noqa: E402  (the plan)
import story_groups as sg  # noqa: E402  (jl, out_root)
import figure_data  # noqa: E402  (analysis_set: the stories the paper keeps)

ANALYSIS = "without_load_mismatch"


def by_cid(path: Path) -> dict[str, dict]:
    return {r["cid"]: r for r in sg.jl(path)}


def app_rows(app: str, runs: Path, date: str, plan: dict) -> dict:
    a = json.loads((runs / f"{app}-all-{date}" / "aggregate.json").read_text(encoding="utf-8"))
    requests = sg.jl(sg.out_root() / app / "requests" / "request_set.jsonl")
    _, kept, _ = sg.paper_set(app, a, plan, ANALYSIS, requests)
    cid = {r["sid"]: r["cid"] for r in requests if not r.get("excluded")}
    done = {c: {s for s in kept if a["conditions"][c]["per_story"][s]["rate"] == 1} for c in agg.CONDS}
    grades = {c: by_cid(runs / f"{app}-{c}-{date}" / "grades.jsonl") for c in agg.CONDS}
    causes = {c: by_cid(runs / f"{app}-{c}-{date}" / "causes.jsonl") for c in agg.CONDS}

    def cause(c: str, s: str) -> str | None:
        return causes[c].get(cid[s], {}).get("final")

    def calls(c: str, s: str) -> int:
        return len(grades[c][cid[s]].get("calls") or [])

    built_from = set(json.loads(sg.MEDIAN.read_text(encoding="utf-8"))["apps"][app]["stories"])
    row: dict = {"stories": len(kept), "completed": {c: len(done[c]) for c in agg.CONDS}}
    for c in ("c2", "c3"):
        lost = sorted(done["c1"] - done[c])
        gained = sorted(done[c] - done["c1"])
        possible = [s for s in gained if cause("c1", s) != "no_place"]
        row[c] = {"lost": len(lost), "lost_cids": [cid[s] for s in lost],
                  "gained": len(gained), "gained_no_place": len(gained) - len(possible),
                  "gained_no_place_cids": [cid[s] for s in gained if cause("c1", s) == "no_place"],
                  "gained_possible": len(possible), "possible_cids": [cid[s] for s in possible],
                  "possible_c1_calls_median": statistics.median([calls("c1", s) for s in possible]) if possible else None,
                  "possible_calls_median": statistics.median([calls(c, s) for s in possible]) if possible else None,
                  "possible_c1_calls_100_or_more": sum(calls("c1", s) >= 100 for s in possible)}
        if c == "c3":
            row[c]["gained_no_place_not_built_from"] = sum(
                s not in built_from for s in gained if cause("c1", s) == "no_place")
    placed = sorted(s for s in set(kept) - done["c3"] if cause("c3", s) != "no_place")
    row["c3"]["failed_with_a_place"] = len(placed)
    row["c3"]["failed_with_a_place_cids"] = [cid[s] for s in placed]
    over = sorted(done["c3"] - done["c2"])
    no_place = [s for s in over if cause("c2", s) == "no_place"]
    others: dict[str, int] = {}
    for s in over:
        if cause("c2", s) != "no_place":
            others[str(cause("c2", s))] = others.get(str(cause("c2", s)), 0) + 1
    row["c3_over_c2"] = {"gained": len(over), "lost": len(done["c2"] - done["c3"]),
                         "gained_no_place": len(no_place), "gained_other_causes": others,
                         "no_place_cids": [cid[s] for s in no_place],
                         "gained_no_place_not_built_from": sum(s not in built_from for s in no_place)}
    return row


def pooled(rows: dict[str, dict]) -> dict:
    """The apps' counts added up, and each condition's success rate over all their stories."""
    def total(*path: str) -> int:
        out = 0
        for r in rows.values():
            v = r
            for k in path:
                v = v[k]
            out += v
        return out

    stories = total("stories")
    done = {c: total("completed", c) for c in agg.CONDS}
    out: dict = {"apps": list(rows), "stories": stories, "completed": done,
                 "rate": {c: done[c] / stories for c in agg.CONDS}}
    for c in ("c2", "c3"):
        out[c] = {k: total(c, k) for k in ("lost", "gained", "gained_no_place", "gained_possible")}
    out["c3"]["gained_no_place_not_built_from"] = total("c3", "gained_no_place_not_built_from")
    out["c3"]["failed"] = stories - done["c3"]
    out["c3"]["failed_with_a_place"] = total("c3", "failed_with_a_place")
    out["c3_over_c2"] = {k: total("c3_over_c2", k)
                         for k in ("gained", "lost", "gained_no_place", "gained_no_place_not_built_from")}
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--runs-dir", type=Path, required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--apps", nargs="+", default=["immich", "listenbrainz", "wger"])
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    plan = json.loads(agg.PLAN.read_text(encoding="utf-8"))
    doc = {"date": args.date, "analysis": ANALYSIS,
           "apps": {app: app_rows(app, args.runs_dir, args.date, plan) for app in args.apps}}
    doc["all"] = pooled(doc["apps"])
    text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    for app, r in doc["apps"].items():
        print(app, r["stories"], r["completed"])
        for c in ("c2", "c3"):
            print(f"  {c}: lost {r[c]['lost']}, gained {r[c]['gained']} (no place {r[c]['gained_no_place']}, possible "
                  f"{r[c]['gained_possible']}, calls median c1 {r[c]['possible_c1_calls_median']} vs "
                  f"{r[c]['possible_calls_median']}, c1 >=100 calls {r[c]['possible_c1_calls_100_or_more']})")
        print(f"  c3 no-place gains not built from: {r['c3']['gained_no_place_not_built_from']}")
        print(f"  c3 failed with a place: {r['c3']['failed_with_a_place']}")
        o = r["c3_over_c2"]
        print(f"  c3 over c2: gained {o['gained']}, lost {o['lost']} (no place in c2 {o['gained_no_place']}, "
              f"of those not built from {o['gained_no_place_not_built_from']}, other causes {o['gained_other_causes']})")
    t = doc["all"]
    print("all", t["stories"], t["completed"], {c: round(100 * v, 1) for c, v in t["rate"].items()})
    for c in ("c2", "c3"):
        print(f"  {c}: lost {t[c]['lost']}, gained {t[c]['gained']} (no place {t[c]['gained_no_place']}, possible "
              f"{t[c]['gained_possible']})")
    print(f"  c3 no-place gains not built from: {t['c3']['gained_no_place_not_built_from']}")
    print(f"  c3 failed {t['c3']['failed']}, with a place {t['c3']['failed_with_a_place']}")
    print(f"  c3 over c2: {t['c3_over_c2']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
