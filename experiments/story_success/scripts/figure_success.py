"""Refresh Figure 7's rates from a final figure_data.py snapshot, preserving its ticks.

    python3 -I scripts/figure_success.py --measured JSON --out scripts/figures/data/story_success.json

The input is figure_data.py write --analysis without_load_mismatch's output. Tick
fields belong to the bound analysis. Refuse a changed app set, release or denominator,
which could change what the existing tick counts mean.
"""
from __future__ import annotations

import argparse
import copy
import fcntl
import json
from pathlib import Path
import tempfile


def merge(current: dict, measured: dict) -> dict:
    if measured.get("measured") is not True or current.get("analysis") != measured.get("analysis"):
        raise ValueError("need a final measured snapshot of the same analysis")
    if current.get("story_limit") != measured.get("story_limit"):
        raise ValueError("the request sampling rule changed")
    new = copy.deepcopy(current)
    apps = {a["key"]: a for a in measured["apps"]}
    if len(apps) != len(measured["apps"]) or set(apps) != {a["key"] for a in current["apps"]}:
        raise ValueError("the app set changed")
    for app in new["apps"]:
        source = apps[app["key"]]
        if any(app.get(k) != source.get(k) for k in ("release", "n", "analysis_left_out")):
            raise ValueError(f"{app['key']}: the release or evaluated denominator changed")
        rates = source["success"]
        if set(rates) != {"api", "same", "random"} or any(v is None or not 0 <= v <= 1 for v in rates.values()):
            raise ValueError(f"{app['key']}: incomplete success rates")
        app.update(success=copy.deepcopy(rates), interval=copy.deepcopy(source["interval"]), measured=True,
                   completed={k: round(v * app["n"]) for k, v in rates.items()},
                   graded={k: app["n"] for k in rates})
    new["measured"] = True
    new["success_aggregate_sha256"] = measured["aggregate_sha256"]
    new["note"] = ("Final success rates from the six aggregate files in success_aggregate_sha256, refreshed by "
                   "figure_success.py. Tick fields and their provenance are preserved from the separate bound analysis.")
    return new


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measured", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with args.out.with_suffix(".json.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        original = args.out.read_text()
        result = merge(json.loads(original), json.loads(args.measured.read_text()))
        with tempfile.NamedTemporaryFile(mode="w", dir=args.out.parent, delete=False) as temporary:
            temporary.write(json.dumps(result, indent=1) + "\n")
            pending = Path(temporary.name)
        try:
            if args.out.read_text() != original:
                raise RuntimeError("figure data changed during the refresh; run again with the latest file")
            pending.replace(args.out)
        finally:
            pending.unlink(missing_ok=True)
    print(f"updated success rates in {args.out}")