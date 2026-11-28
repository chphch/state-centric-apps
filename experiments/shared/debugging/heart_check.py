"""The debugging process run end to end on the Heart test app, one bug of each kind and the paths those nine do not take
(heart_scenarios.py SCENARIOS), with the real model calls (calls.py: claude-opus-5-5 through `claude -p`). The
request-solving agent of step 2's recompose is the scenario's scripted stand-in: the first experiment's agent runs on
b200 and is not used here. Run it on casablanca (../app_builder/casablanca.py) against a throwaway PostgreSQL 16
started with -c max_prepared_transactions=20.

    python3 -I heart_check.py --dsn postgresql://postgres@127.0.0.1:<port>/postgres --out DIR [--only NAME,...]
        [--developer llm]

--developer llm has the developer-role LLM (developer.py) answer the review questions of steps 1 and 2; without it
the defaults stand. DIR gets, for each scenario, its folder (its state spec, translated rules, registered
documentation, trace, report, diagnosis as JSON and Markdown, the model calls' prompts, and result.json with the
expected and the diagnosed kind and place and the developer's answers), and results.json with every scenario's result
in DIR: runs that split the scenarios with --only may share DIR. Standard library and psycopg.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from debugging import heart_scenarios as H  # noqa: E402
from debugging.calls import Calls  # noqa: E402
from debugging.developer import llm as developer_llm  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", help="scenario names, comma separated (a kind, or a name such as library_code_sql)")
    ap.add_argument("--developer", choices=["llm"], help="who answers the review questions (default: the defaults)")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    names = args.only.split(",") if args.only else list(H.SCENARIOS)
    developer = developer_llm if args.developer == "llm" else None
    results = []
    for name in names:
        sc = H.SCENARIOS[name]
        work = out / name
        calls = Calls(prompts=work / "report.diagnosis.prompts.jsonl")
        work.mkdir(parents=True, exist_ok=True)
        (work / "report.diagnosis.prompts.jsonl").unlink(missing_ok=True)
        try:
            got = H.run(sc, args.dsn, work, calls=calls, developer=developer)
            row = {k: got[k] for k in ("kind", "expected", "got", "right", "causes", "undecided", "why_not_found",
                                       "calls", "developer")}
            row["cost_usd"] = round(sum(c.get("cost_usd") or 0 for c in got["diagnosis"]["calls"]), 4)
        except Exception as e:  # noqa: BLE001 - one scenario's failure is its result
            row = {"kind": name, "expected": {"kind": sc.kind, "place": sc.place}, "got": None, "right": False,
                   "error": f"{type(e).__name__}: {e}"}
        row["bug"] = sc.bug
        results.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        (work / "result.json").write_text(json.dumps(row, indent=1, ensure_ascii=False), encoding="utf-8")
    right = sum(r["right"] for r in results)
    print(f"{right} of {len(results)} diagnoses named the bug put in", flush=True)
    # every scenario's result in DIR, also those of runs that shared it (--only splits one check across runs)
    every = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.glob("*/result.json"))]
    order = list(H.SCENARIOS)
    every.sort(key=lambda r: order.index(r["kind"]) if r["kind"] in order else len(order))
    (out / "results.json").write_text(json.dumps(every, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
