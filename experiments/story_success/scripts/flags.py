"""The open flags of step 6 for one app, with what a hand decision needs (README.md §사실의 표·요청·기대 결과; the
decisions go in OUT/<app>/requests/s6/check/fixed.jsonl, as ../../shared/requests/scripts/s6_expected.py says).

It runs the shared step's own assemble on the step's saved rows, with its output file pointed elsewhere, and keeps
the lines it prints for flags without a decision, so the base each line names is the one a decision must carry. For
each flag it prints the story, the request, the settled answer or checks, the problems, and the lines of the table
of facts that the result relies on (by their date and time). No model is called.

    python3 -I scripts/flags.py <app> [--json PATH]

Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
APP = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "wger"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import env  # noqa: E402

OUT = env.app_out(APP)
common = env.setup(APP)
import s6_expected as s6  # noqa: E402  (after env.setup, which sets its folders)
from common import read_jsonl  # noqa: E402

LINE = re.compile(r"^(U1-\d+) ([0-9a-f]{64}) \| (.*)$")


def last(path: Path) -> dict:
    return {x["cid"]: x for x in read_jsonl(path)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("app")
    ap.add_argument("--json", help="also write the flags here as JSON lines")
    a = ap.parse_args()
    reqs = [r for r in read_jsonl(s6.DATA / "requests.jsonl") if not r.get("awkward")]
    written, settled, reviewed = (last(s6.CHECK / f"{p}.jsonl") for p in ("written", "settled", "reviewed"))
    printed: list[str] = []
    s6.print = lambda *x, **k: printed.append(" ".join(str(v) for v in x))
    with tempfile.TemporaryDirectory() as tmp:
        s6.OUT = Path(tmp) / "request_set.jsonl"  # never the real one
        s6.assemble(reqs, written, settled, reviewed, {})
    by_cid = {r["cid"]: r for r in reqs}
    stories = {s["n"]: s for s in read_jsonl(HERE / "apps" / APP / "stories.jsonl")}
    table = (OUT / "facts" / "table.txt").read_text().splitlines()
    rows = []
    for line in printed:
        m = LINE.match(line)
        if not m:
            continue
        cid, base, why = m.groups()
        r = by_cid[cid]
        result = s6.chosen(r, written[cid], settled)
        answer, checks = s6.with_values(r, result) if result is not None else (None, [])
        relies = sorted({str(x) for x in (r.get("relies_on") or []) + (written[cid].get("relies_on") or [])
                         + ((settled.get(cid) or {}).get("relies_on") or [])})
        lines = [t for t in table if any(t.startswith(x[:10]) and x[11:16] in t[:30] for x in relies)]
        story = stories[r["cell"]["story"]]
        rows.append({"cid": cid, "base": base, "problems": why, "story": story["story"], "class": story["class"],
                     "action": r["cell"]["action"], "request": r["request"], "answer": answer, "checks": checks,
                     "relies_on": relies, "lines": lines,
                     "settled_reason": (settled.get(cid) or {}).get("reason", "")})
    for x in rows:
        print(f"### {x['cid']} base {x['base']}\nSTORY ({x['class']}): {x['story']}\nREQUEST ({x['action']}): "
              f"{x['request']}\nRESULT: {json.dumps(x['answer'] or x['checks'], ensure_ascii=False)}\n"
              f"PROBLEMS: {x['problems']}\nSETTLED: {x['settled_reason']}\nLINES:\n  " + "\n  ".join(x["lines"]) + "\n")
    print(f"{len(rows)} open flags; other lines the step printed:", *[p for p in printed if not LINE.match(p)][:5],
          sep="\n")
    if a.json:
        Path(a.json).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
