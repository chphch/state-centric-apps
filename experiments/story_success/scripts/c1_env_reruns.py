"""The condition-1 runs to run again after the three condition-1 environment fixes of 2026-11-30 (results.md, the
line on the HTTP 500s that condition 1 met, and §사전 등록과 변경 기록): chosen by what each run's own record shows
it called, never by whether it succeeded. Run it where the runs are (casablanca); standard library.

    python3 -I scripts/c1_env_reruns.py --tag-dir RUNS/e2wger --grades RUNS --date 20261129r4 [--out JSON]
    python3 -I scripts/c1_env_reruns.py --tag-dir RUNS/e2wger --outside-limit OUT [--out JSON]

With --outside-limit OUT (the folder of <app>/requests/request_set.jsonl), the runs are instead the recorded
condition-1 runs of the measured requests outside the driver's first 150 (TAG_DIR/story_limit.<app>.json), the same
rule applied to the stories the paper's 150 left out (@user 2026-12-02); no grade is read, so no verdict is given.

The runs are each app's condition-1 runs graded on DATE (RUNS/<app>-c1-<DATE>/grades.jsonl) of the stories that DATE's
first-150 aggregate counts (RUNS/<app>-all-<DATE>/aggregate.json, conditions.c1.per_story: the first 150 requests of
the measured plan in the driver's order). A run is chosen when its record (TAG_DIR/<app>/c1/<cid>/seed100/run.json)
  immich:       calls GET /api/memories, or reads that function's description (show_api_doc of get_memories), which
                said the call answers 500;
  listenbrainz: calls one of the four reads whose track names come from mbid_mapping (listenbrainz/db/
                msid_mbid_mapping.py#fetch_track_metadata_for_items): GET /1/user/<u>/feed/events, GET /1/<u>/pins,
                GET /1/<u>/pins/following, GET /1/feedback/user/<u>/get-feedback with metadata=true;
  wger:         calls GET /api/v2/exercise/search/, GET /api/v2/exerciseinfo/search/ (the same view) or
                GET /api/v2/exerciseimage/<n>/thumbnails/, which make thumbnails of the exercise images.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

GET_RULES = {
    "immich": [r"^/api/memories$"],
    "listenbrainz": [r"^/1/user/[^/]+/feed/events$", r"^/1/[^/]+/pins$", r"^/1/[^/]+/pins/following$"],
    "wger": [r"^/api/v2/exercise/search/$", r"^/api/v2/exerciseinfo/search/$",
             r"^/api/v2/exerciseimage/\d+/thumbnails/$"],
}
LB_FEEDBACK = re.compile(r"^/1/feedback/user/[^/]+/get-feedback$")
IMMICH_DOC = re.compile(r"show_api_doc\([^)]*get_memories")


def chosen(app: str, run: dict) -> list[str]:
    """Why the run is chosen: the matching calls (method and path), empty if it is not."""
    why = []
    for h in run.get("http") or []:
        if h.get("method") != "GET":
            continue
        u = urlsplit(h.get("url", ""))
        if any(re.search(p, u.path) for p in GET_RULES[app]):
            why.append(f"GET {u.path}")
        elif app == "listenbrainz" and LB_FEEDBACK.search(u.path):
            if (parse_qs(u.query).get("metadata") or [""])[0].lower() == "true":
                why.append(f"GET {u.path}?metadata=true")
    if app == "immich":
        for m in run.get("messages") or []:
            if m.get("role") == "assistant" and IMMICH_DOC.search(str(m.get("content", ""))):
                why.append("show_api_doc get_memories")
                break
    return sorted(set(why))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--tag-dir", type=Path, required=True)
    p.add_argument("--grades", type=Path)
    p.add_argument("--date")
    p.add_argument("--outside-limit", type=Path, metavar="OUT")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.outside_limit:
        return outside_limit(a)
    if not (a.grades and a.date):
        p.error("--grades and --date, or --outside-limit")
    doc: dict = {"date": a.date, "apps": {}}
    for app in GET_RULES:
        counted = set(json.loads((a.grades / f"{app}-all-{a.date}" / "aggregate.json").read_text())
                      ["conditions"]["c1"]["per_story"])
        graded = [g for g in (json.loads(x) for x in
                              (a.grades / f"{app}-c1-{a.date}" / "grades.jsonl").read_text().splitlines() if x.strip())
                  if g["sid"] in counted]
        rows = []
        for g in graded:
            path = a.tag_dir / app / "c1" / g["cid"] / f"seed{g['seed']}" / "run.json"
            why = chosen(app, json.loads(path.read_text()))
            if why:
                rows.append({"cid": g["cid"], "seed": g["seed"], "verdict": g["verdict"], "why": why})
        doc["apps"][app] = {"graded": len(graded), "chosen": len(rows),
                            "chosen_correct": sum(r["verdict"] == "correct" for r in rows), "runs": rows}
        print(f"{app}: {len(rows)} of {len(graded)} runs (of them {doc['apps'][app]['chosen_correct']} correct)")
    if a.out:
        a.out.write_text(json.dumps(doc, indent=1) + "\n")
    return 0


def outside_limit(a: argparse.Namespace) -> int:
    doc: dict = {"outside_limit": True, "apps": {}}
    for app in GET_RULES:
        kept = set(json.loads((a.tag_dir / f"story_limit.{app}.json").read_text())["cids"])
        rows_in = [json.loads(x) for x in (a.outside_limit / app / "requests" / "request_set.jsonl").read_text()
                   .splitlines() if x.strip()]
        measured = [r["cid"] for r in rows_in if not r.get("excluded") and r["cid"] not in kept]
        rows, recorded = [], 0
        for cid in measured:
            path = a.tag_dir / app / "c1" / cid / "seed100" / "run.json"
            if not path.exists():
                continue
            recorded += 1
            why = chosen(app, json.loads(path.read_text()))
            if why:
                rows.append({"cid": cid, "seed": 100, "why": why})
        doc["apps"][app] = {"outside": len(measured), "recorded": recorded, "chosen": len(rows), "runs": rows}
        print(f"{app}: {len(rows)} of {recorded} recorded runs outside the first 150 ({len(measured)} requests)")
    if a.out:
        a.out.write_text(json.dumps(doc, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
