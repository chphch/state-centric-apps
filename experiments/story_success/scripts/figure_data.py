"""The figure's data file from the aggregate files (../README.md §결과): run.py's last stage.

    python3 -I scripts/figure_data.py write [--runs-dir runs] [--date D] [--out PATH] [--redraw]

Reads runs/<app>-all-<date>/aggregate.json of each app (story_aggregate.py) and writes scripts/figures/data/
story_success.json: per app and condition `success` (the share of the stories done in their one run per request)
and `interval` (the 95% interval) and `bound` (the stories of the
experiment's story set that story_support's judgment counts as supported for that condition), `n` (the stories in the
experiment), `x` (N), `"measured": true`, and the sha256 of every aggregate file read. No number is typed by hand.
--redraw then runs `uv run scripts/figures/fig_eval_stories.py`. --out is for tests: write a temporary path and the
figure is not redrawn. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[1]
DEFAULT_OUT = REPO / "scripts" / "figures" / "data" / "story_success.json"
APPS = (("immich", "Immich"), ("listenbrainz", "ListenBrainz"), ("wger", "wger"))
KEY = {"c1": "api", "c2": "same", "c3": "random"}


def build(runs_dir: Path, date: str | None) -> dict:
    apps, hashes = [], {}
    for key, name in APPS:
        paths = sorted(runs_dir.glob(f"{key}-all-{date or '*'}/aggregate.json"))
        if not paths:
            sys.exit(f"no {key}-all-{date or '*'}/aggregate.json under {runs_dir}")
        path = paths[-1]
        raw = path.read_bytes()
        hashes[str(path.relative_to(runs_dir))] = hashlib.sha256(raw).hexdigest()
        a = json.loads(raw)
        conds = a["conditions"]
        apps.append({"key": key, "name": name, "release": a["half_way_release"], "n": a["stories"], "x": a["N"],
                     "bound": {KEY[c]: a["bound"][KEY[c]] for c in KEY},
                     "success": {KEY[c]: conds[c]["success"]["mean"] for c in KEY},
                     "interval": {KEY[c]: conds[c]["success"]["interval"] for c in KEY}})
    return {"measured": True,
            "note": "Written by experiments/story_success/scripts/figure_data.py from the aggregate files named in "
                    "aggregate_sha256; no value is edited by hand.",
            "aggregate_sha256": hashes, "apps": apps}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=("write",))
    ap.add_argument("--runs-dir", type=Path, default=HERE / "runs")
    ap.add_argument("--date")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--redraw", action="store_true")
    a = ap.parse_args()
    out = a.out or DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build(a.runs_dir, a.date), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    if a.redraw:
        if a.out:
            sys.exit("--redraw draws from the real data file; do not combine it with --out")
        subprocess.run(["uv", "run", str(REPO / "scripts" / "figures" / "fig_eval_stories.py")], check=True, cwd=REPO)
    return 0


if __name__ == "__main__":
    sys.exit(main())
