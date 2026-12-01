"""For each attempt of tag e2wger-c1env that ended at the 4-hour limit (harness.json worker_rc 124), when its last model
call started (model_endpoint.json's `at`), how long before the limit that was, and how many `Connection refused` lines
its worker.log holds; and when the driver could not read either endpoint (its "in flight" lines with an error). This is
what results.md's line on the nine e2wger-c1env timeouts read. Run it on casablanca; standard library.

    python3 -I scripts/c1env_timeouts.py [--runs RUNS/e2wger-c1env] [--log CONSOLE/ss-ss-c1env.log]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os

RUNS = "/data/users/hyunwoojung/efficient-agent/2-traces/dataact/story_success/runs/e2wger-c1env"
LOG = "/data/users/hyunwoojung/work/app-builder/console/ss-ss-c1env.log"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--runs", default=RUNS)
    p.add_argument("--log", default=LOG)
    a = p.parse_args()
    t = lambda s: dt.datetime.fromtimestamp(s).strftime("%H:%M:%S")  # noqa: E731
    failing = [line[1:20] for line in open(a.log) if "in flight" in line and ("Error" in line or "no healthy" in line)]
    print("driver could not read the endpoints at:", ", ".join(x[11:16] for x in failing))
    for f in sorted(glob.glob(f"{a.runs}/*/c1/.failed/*/seed100.*")):
        h = json.load(open(f + "/harness.json"))
        if h.get("worker_rc") != 124:
            continue
        me = json.load(open(f + "/model_endpoint.json")) if os.path.exists(f + "/model_endpoint.json") else {}
        wl = open(f + "/worker.log").read() if os.path.exists(f + "/worker.log") else ""
        end, last = os.path.getmtime(f + "/harness.json"), me.get("at")
        app, cid = f.split("/c1/.failed/")[0].split("/")[-1], f.split("/")[-2]
        print(app, cid, "start", t(end - h["times"]["agent"]), "last model call", t(last) if last else "-",
              "gap to the limit", f"{(end - last) / 60:.0f} min" if last else "-",
              "| Connection refused lines", wl.count("Connection refused"), "| agent s", round(h["times"]["agent"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
