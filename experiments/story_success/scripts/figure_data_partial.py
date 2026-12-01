"""The figure's data file while some apps are not measured yet: the interim paper draft (@user 2026-11-29: the
evaluation shows the results that are in, in black, and \\tbd only for what is not).

    python3 -I scripts/figure_data_partial.py write --runs-dir DIR [--date D] [--plan analysis.json] [--redraw]

For each app, reads the newest DIR/<app>-all-<date>/aggregate.json (story_aggregate.py, final or --provisional) and
writes its entry as figure_data.py does (an aggregate not over exactly the plan's story_limit is refused, as
there), with "measured": true and the aggregate's "provisional" flag. An app with no
aggregate keeps its entry from the present data file, marked "measured": false, so the generator prints its values in
\\tbd red. Its expected values assume that it comes out like the measured apps (@user 2026-11-29): the API agent keeps
its expected rate, and each state-centric condition adds the mean over the measured apps of that condition's
difference from the API agent. The file records the sha256 of every aggregate read. No number is typed by hand.

figure_data.py stays the only writer of the final data file (README §결과; it refuses provisional aggregates and is
pre-registered). This script is not part of the pre-registration: it changes no number, only which aggregates the
draft's figure shows while the measured phase runs. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figure_data  # noqa: E402 - beside this file (APPS, KEY, DEFAULT_OUT, REPO)


def build(runs_dir: Path, date: str | None, previous: dict,
          plan_path: Path = figure_data.story_aggregate.PLAN) -> dict:
    rule = json.loads(plan_path.read_text(encoding="utf-8")).get("story_limit")
    old = {a["key"]: a for a in previous.get("apps", [])}
    apps, hashes, gaps = [], {}, {"same": [], "random": []}
    for key, name in figure_data.APPS:
        paths = sorted(runs_dir.glob(f"{key}-all-{date or '*'}/aggregate.json"))
        if not paths:
            if key not in old:
                sys.exit(f"no aggregate for {key} under {runs_dir} and no entry for it in the present data file")
            entry = dict(old[key])
            entry.pop("interval", None)  # an expected value has no interval
            entry.pop("provisional", None)
            entry["measured"] = False
            apps.append(entry)
            continue
        path = paths[-1]
        raw = path.read_bytes()
        hashes[str(path.relative_to(runs_dir))] = hashlib.sha256(raw).hexdigest()
        a = json.loads(raw)
        if not figure_data.story_aggregate.same_stories(a, rule, False):
            sys.exit(f"{path} is not over the plan's story_limit ({rule}); aggregate it again")
        conds = a["conditions"]
        gaps["same"].append(a["differences"]["c2-c1"]["mean"])
        gaps["random"].append(a["differences"]["c3-c1"]["mean"])
        apps.append({"key": key, "name": name, "release": a["half_way_release"], "n": a["stories"], "x": a["N"],
                     "bound": {figure_data.KEY[c]: a["bound"][figure_data.KEY[c]] for c in figure_data.KEY},
                     "success": {figure_data.KEY[c]: conds[c]["success"]["mean"] for c in figure_data.KEY},
                     "interval": {figure_data.KEY[c]: conds[c]["success"]["interval"] for c in figure_data.KEY},
                     "measured": True, "provisional": bool(a.get("provisional"))})
    if gaps["same"]:  # expected apps come out like the measured ones: API rate kept, mean measured gaps added
        mean = {k: sum(v) / len(v) for k, v in gaps.items()}
        for entry in apps:
            if not entry["measured"]:
                api = entry["success"]["api"]
                entry["success"] = {"api": api, "same": round(api + mean["same"], 2),
                                    "random": round(api + mean["random"], 2)}
    measured = [a["measured"] for a in apps]
    return {"measured": True if all(measured) else ("partial" if any(measured) else False),
            "note": "Written by experiments/story_success/scripts/figure_data_partial.py for the interim draft: apps "
                    "with an aggregate (named in aggregate_sha256, final or provisional) are measured; an app without "
                    "one keeps its expected API rate, and its state-centric rates add the mean measured difference "
                    "from the API agent (@user 2026-11-29: assume the rest come out alike). No value is edited by "
                    "hand. figure_data.py writes the final file.",
            "story_limit": rule, "aggregate_sha256": hashes, "apps": apps}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("write",))
    ap.add_argument("--runs-dir", type=Path, required=True)
    ap.add_argument("--date")
    ap.add_argument("--plan", type=Path, default=figure_data.story_aggregate.PLAN)
    ap.add_argument("--redraw", action="store_true")
    a = ap.parse_args()
    out = figure_data.DEFAULT_OUT
    previous = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    out.write_text(json.dumps(build(a.runs_dir, a.date, previous, a.plan), ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    print(f"wrote {out}")
    if a.redraw:
        subprocess.run(["uv", "run", str(figure_data.REPO / "scripts" / "figures" / "fig_eval_stories.py")],
                       check=True, cwd=figure_data.REPO)
    return 0


if __name__ == "__main__":
    sys.exit(main())
