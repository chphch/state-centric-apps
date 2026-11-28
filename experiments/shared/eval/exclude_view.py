"""An app's hypothesis 1 aggregation without some requests, for the apps after Tasks.org (research-radar plan SP.8.32
4c): the frozen aggregation (aggregate.py, with the app's plan) run on a graded run's grades without the listed
requests' runs and on a copy of the app's request set that marks those requests excluded. It is
../../archived/feature_coverage/exclude_requests.py, which the first pre-registration froze with Tasks.org's request set and
plan built in, with the two given:

    python3 exclude_view.py --runs <graded run> --exclude <list> --requests <request set> --plan <analysis.json> \\
        --out <folder>

The list is an excluded.json ({"excluded": [cid ...], "reason": ...}) or an excluded.jsonl (one row per request no
agent is graded on: cid, kind, reason; a request listed twice takes its last row's reason). Writes
<folder>/grades.jsonl (the run's lines, in order, without those requests), <folder>/request_set.jsonl, the run's
COMMIT (so the summary names the commit its runs came from) and, by aggregate.py, <folder>/summary.json. Standard
library only.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--runs", type=Path, required=True, help="a graded run folder (its grades.jsonl)")
    ap.add_argument("--exclude", type=Path, required=True, help="the requests to leave out and why")
    ap.add_argument("--requests", type=Path, required=True, help="the app's request set")
    ap.add_argument("--plan", type=Path, required=True, help="the app's aggregation plan (analysis.json)")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.exclude.suffix == ".jsonl":
        rows = [json.loads(line) for line in a.exclude.read_text().splitlines() if line.strip()]
        reasons = {r["cid"]: f"{r['kind']}: {r['reason']}" for r in rows}
    else:
        spec = json.loads(a.exclude.read_text())
        reasons = {cid: spec["reason"] for cid in spec["excluded"]}
    left_out = set(reasons)
    a.out.mkdir(parents=True, exist_ok=True)
    if (a.runs / "COMMIT").exists():
        (a.out / "COMMIT").write_text((a.runs / "COMMIT").read_text())
    kept = [line for line in (a.runs / "grades.jsonl").read_text().splitlines(keepends=True)
            if line.strip() and json.loads(line)["cid"] not in left_out]
    (a.out / "grades.jsonl").write_text("".join(kept))
    out_rows = []
    for line in a.requests.read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            if row["cid"] in left_out:
                row["excluded"], row["exclude_reason"] = True, reasons[row["cid"]]
            out_rows.append(row)
    (a.out / "request_set.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out_rows))
    subprocess.run([sys.executable, str(HERE / "aggregate.py"), "--plan", str(a.plan), "--runs", str(a.out),
                    "--requests", str(a.out / "request_set.jsonl")], check=True)


if __name__ == "__main__":
    main()
