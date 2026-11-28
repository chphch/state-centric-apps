"""Check a no-model dry run of the Tasks.org agent runs (b200_workload.sh with FAKE_MODEL_DIR=<this folder>).

The fake model (api.json, exoapp.json beside this file) prints Python's clock, reads the app, writes one task
titled "dry-run probe" and finishes. This checks, for every run.json under <out>:
  - the run finished with the fake answer and no code block failed (a missing freezegun shows up only as an
    "Execution failed" observation, since runner.run_code reports the agent's code errors to the agent);
  - Python's clock in the agent's code read the request's local moment (freezegun and TZ);
  - the probe task was stored at the request's moment: exactly, by ExoApp's frozen SQLite 'now'; and within
    the run's own duration after it by the MCP server, whose clock libfaketime starts at the request's moment;
  - the files the grader reads are there (start.db, and server/database or tables.db);
and that the number of runs is <requests> x <seeds> x <arms>.

    python3 -I check.py --app <experiments/conversion/tasksorg> --out <runner --out> --runs-expected N [--requests <jsonl>]
--requests names the request set when the app folder is not Tasks.org's (default: the to-do request set beside it).
"""

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

PROBE = "dry-run probe"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--runs-expected", type=int, required=True)
    parser.add_argument("--requests", type=Path, help="the request set (default: <app>/../../shared/requests/data/request_set.jsonl)")
    args = parser.parse_args()
    sys.path[:0] = [str(Path(__file__).resolve().parents[1])]  # this folder's parent: runner.py
    from runner import load_app, request_time  # noqa: E402

    app = load_app(args.app)
    requests = {}
    for line in (args.requests or args.app.resolve().parent.parent / "shared" / "requests" / "data" /
                 "request_set.jsonl").read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            requests[row["cid"]] = row
    runs = sorted(args.out.glob("*/*/seed*/run.json"))
    problems = []
    for path in runs:
        run, where = json.loads(path.read_text()), path.parent
        name = f"{run['arm']} {run['cid']} seed{run['seed']}"
        now = request_time(requests[run["cid"]])
        expected_ms = int(now.replace(tzinfo=app.ZONE).timestamp() * 1000)
        seen = "\n".join(m["content"] for m in run["messages"] if m["role"] == "user")
        if not (run["completed"] and run["answer"] == "dry run"):
            problems.append(f"{name}: did not finish with the fake answer")
        if "Execution failed" in seen:
            problems.append(f"{name}: a code block failed:\n{seen[seen.index('Execution failed'):][:600]}")
        clock = re.search(r"python now (\S+) (\S+)", seen)
        if not clock or clock.group(1) != now.isoformat(timespec="minutes"):
            problems.append(f"{name}: Python's clock read {clock.group(0) if clock else None}, not {now}")
        db = where / ("server/database" if run["arm"] == "api" else "tables.db")
        for needed in (where / "start.db", db):
            if not needed.exists():
                problems.append(f"{name}: no {needed.relative_to(where)}")
        if not db.exists():
            continue
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        table = "tasks" if run["arm"] == "api" else "_base_tasks"
        try:
            created = [r[0] for r in con.execute(f"SELECT created FROM {table} WHERE title = ?", [PROBE])]
        except sqlite3.Error as e:
            created = []
            problems.append(f"{name}: cannot read {db.name}: {e}")
        con.close()
        if len(created) != 1:
            problems.append(f"{name}: {len(created)} probe tasks in {db.name}")
            continue
        late = (created[0] - expected_ms) / 1000
        allowed = 0 if run["arm"] == "exoapp" else 300 + run["wall_seconds"]
        if not 0 <= late <= allowed:
            problems.append(f"{name}: the probe task was stored {late:+.0f} s from the request's moment")
        print(f"[check] {name}: clock {clock.group(1) if clock else '?'}, probe stored {late:+.0f} s after {now}")
    if len(runs) != args.runs_expected:
        problems.append(f"{len(runs)} runs, expected {args.runs_expected}")
    for p in problems:
        print(f"[check] FAIL {p}")
    print(f"[check] {len(runs)} runs, {len(problems)} problems")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
