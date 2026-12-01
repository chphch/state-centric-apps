"""The figure's data file from the aggregate files (../README.md §결과): run.py's last stage.

    python3 -I scripts/figure_data.py write [--runs-dir runs] [--date D] [--out PATH] [--plan analysis.json] [--redraw]
                                            [--analysis NAME [--requests-dir DIR]]

Reads runs/<app>-all-<date>/aggregate.json of each app (story_aggregate.py) and writes scripts/figures/data/
story_success.json: per app and condition `success` (the share of the stories done in their one run per request)
and `interval` (the 95% interval) and `bound` (the stories evaluated that story_support's judgment counts as
supported for that condition), `n` (the stories evaluated: the plan's story_limit, analysis.json), `x` (N),
`"measured": true`, `story_limit` (the rule the stories were chosen by), and the sha256 of every aggregate file read.
It refuses an aggregate that is provisional or not over exactly the plan's story_limit (an every-story one, or one
made before the story_limit). No number is typed by hand.
--apps KEY ... keeps only those apps (in APPS order), for drawing before every app is graded. An app the analysis
does not name (Tasks.org, Zotero and Joplin are in no subset of the plan) is drawn with every story evaluated.
--analysis NAME draws one of the analyses decided before any grade (results.md §결과를 보기 전에 정한 분석; the plan's
"subsets", the aggregate's `analyses`) instead of every story evaluated: `success` and `interval` are that analysis's,
`n` is the stories it keeps, `bound` counts the kept stories that supported_sets.json judges supported for the
condition, and each app carries `analysis_left_out` (the stories the analysis leaves out; the figure's own `left_out` counts stories every condition leaves out) and the data file `analysis`. The paper states the
numbers of the registered analysis (results.md, the line recording that rule). An app is refused when another subset of
the plan names a request among the stories evaluated that NAME does not leave out, because then NAME is not the
combination of the registered rules (an app with one subset inside the other, as Immich's developer-seen request is
inside its load-mismatch list, is the larger one). Reads each app's request set from DIR/<app>/requests/request_set.jsonl
(default $STORY_SUCCESS_OUT, else apps/), which maps a request to its story.
--redraw then runs `uv run scripts/figures/fig_eval_stories.py`. --out is for tests: write a temporary path and the
figure is not redrawn. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_aggregate  # noqa: E402 - beside this file (same_stories, PLAN)

SETS = HERE / "inputs" / "supported_sets.json"
DEFAULT_OUT = REPO / "scripts" / "figures" / "data" / "story_success.json"
APPS = (("immich", "Immich"), ("listenbrainz", "ListenBrainz"), ("wger", "wger"), ("tasksorg", "Tasks.org"),
        ("zotero", "Zotero"), ("joplin", "Joplin"))
KEY = {"c1": "api", "c2": "same", "c3": "random"}


def requests_dir() -> Path:
    return Path(os.environ.get("STORY_SUCCESS_OUT") or HERE / "apps")


def analysis_set(app: str, aggregate: dict, plan: dict, name: str, requests: list[dict]) -> tuple[dict, set[str], set[str]]:
    """The analysis NAME of the aggregate with the stories it keeps and leaves out (their story ids), after the checks
    that make it the paper's set: it exists and is recorded, and no other subset of the plan names an evaluated request
    that it keeps."""
    an = (aggregate.get("analyses") or {}).get(name)
    if an is None or "pending" in an:
        sys.exit(f"{app}: the aggregate has no recorded analysis {name} ({sorted(aggregate.get('analyses') or [])})")
    chosen = story_aggregate.subsets(plan, app, requests, False)
    selected = set((aggregate.get("selection") or {}).get("cids") or ())
    if not selected:
        sys.exit(f"{app}: the aggregate names no selected requests; --analysis needs one over the story_limit")
    stray = {other: sorted((cids & selected) - chosen[name]) for other, cids in chosen.items()
             if other != name and (cids & selected) - chosen[name]}
    if stray:
        sys.exit(f"{app}: analysis {name} keeps requests that another registered analysis leaves out ({stray}); "
                 "the two rules have to be combined into one analysis first")
    sid = {r["cid"]: r["sid"] for r in requests if not r.get("excluded")}
    dropped = {sid[c] for c in chosen[name] & selected if c in sid}
    kept = set(aggregate["conditions"]["c1"]["per_story"]) - dropped
    if len(kept) != an["stories"] or len(dropped) != an["stories_left_out"]:
        sys.exit(f"{app}: the request set leaves out {len(dropped)} and keeps {len(kept)} stories, the aggregate's "
                 f"{name} {an['stories_left_out']} and {an['stories']}; the request set is not the one aggregated")
    return an, kept, dropped


def build(runs_dir: Path, date: str | None, plan_path: Path = story_aggregate.PLAN, analysis: str | None = None,
          requests_root: Path | None = None, sets_path: Path = SETS, only: list[str] | None = None) -> dict:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    rule = plan.get("story_limit")
    apps, hashes = [], {}
    for key, name in APPS:
        if only and key not in only:
            continue
        paths = sorted(runs_dir.glob(f"{key}-all-{date or '*'}/aggregate.json"))
        if not paths:
            sys.exit(f"no {key}-all-{date or '*'}/aggregate.json under {runs_dir}")
        path = paths[-1]
        raw = path.read_bytes()
        hashes[str(path.relative_to(runs_dir))] = hashlib.sha256(raw).hexdigest()
        a = json.loads(raw)
        if a.get("provisional"):  # story_aggregate.py --provisional: not every planned run is graded
            sys.exit(f"{path} is a provisional aggregate; the figure is drawn only from the final ones")
        if not story_aggregate.same_stories(a, rule, False):
            sys.exit(f"{path} is not over the plan's story_limit ({rule}); aggregate it again")
        conds = a["conditions"]
        entry = {"key": key, "name": name, "release": a["half_way_release"], "n": a["stories"], "x": a["N"],
                 "bound": {KEY[c]: a["bound"][KEY[c]] for c in KEY},
                 "success": {KEY[c]: conds[c]["success"]["mean"] for c in KEY},
                 "interval": {KEY[c]: conds[c]["success"]["interval"] for c in KEY}}
        if analysis and analysis not in (plan.get("subsets") or {}):
            sys.exit(f"the plan has no analysis {analysis} ({sorted(plan.get('subsets') or [])})")
        if analysis and key not in plan["subsets"][analysis]["apps"]:
            # the analysis names only the apps it leaves stories out of: for the others it is every story evaluated
            entry["analysis_left_out"] = 0
        elif analysis:
            req_path = (requests_root or requests_dir()) / key / "requests" / "request_set.jsonl"
            if not req_path.exists():
                sys.exit(f"no request set at {req_path} (--requests-dir)")
            hashes[f"{key}/requests/request_set.jsonl"] = hashlib.sha256(req_path.read_bytes()).hexdigest()
            if hashes[f"{key}/requests/request_set.jsonl"] != a.get("requests_sha256"):
                sys.exit(f"{req_path} is not the request set that {path} aggregated (requests_sha256)")
            an, kept, dropped = analysis_set(key, a, plan, analysis, story_aggregate.read_jsonl(req_path))
            own = sets_path if key in json.loads(sets_path.read_text(encoding="utf-8"))["apps"] else \
                sets_path.with_name(f"supported_sets.{key}.json")  # an app added later has its own file
            sets = {k: set(v) for k, v in json.loads(own.read_text(encoding="utf-8"))["apps"][key]["sets"].items()}
            entry.update({"n": an["stories"], "analysis_left_out": len(dropped),
                          "bound": {KEY[c]: len(sets[KEY[c]] & kept) for c in KEY},
                          "success": {KEY[c]: an["conditions"][c]["success"]["mean"] for c in KEY},
                          "interval": {KEY[c]: an["conditions"][c]["success"]["interval"] for c in KEY}})
        apps.append(entry)
    return {"measured": True,
            "note": "Written by experiments/story_success/scripts/figure_data.py from the aggregate files named in "
                    "aggregate_sha256; no value is edited by hand.",
            **({"analysis": analysis} if analysis else {}),
            "story_limit": rule, "aggregate_sha256": hashes, "apps": apps}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("write",))
    ap.add_argument("--runs-dir", type=Path, default=HERE / "runs")
    ap.add_argument("--date")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--plan", type=Path, default=story_aggregate.PLAN)
    ap.add_argument("--redraw", action="store_true")
    ap.add_argument("--analysis", help="draw this analysis decided before any grade (the paper's set), not every story")
    ap.add_argument("--requests-dir", type=Path, help="DIR/<app>/requests/request_set.jsonl (default $STORY_SUCCESS_OUT)")
    ap.add_argument("--apps", nargs="+", help="only these apps, in APPS order (an app not graded yet left out)")
    a = ap.parse_args()
    out = a.out or DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build(a.runs_dir, a.date, a.plan, a.analysis, a.requests_dir, only=a.apps), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    if a.redraw:
        if a.out:
            sys.exit("--redraw draws from the real data file; do not combine it with --out")
        subprocess.run(["uv", "run", str(REPO / "scripts" / "figures" / "fig_eval_stories.py")], check=True, cwd=REPO)
    return 0


if __name__ == "__main__":
    sys.exit(main())
