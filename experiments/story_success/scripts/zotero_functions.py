"""Zotero's API agent's functions for condition 1 (../README.md §정할 것 1, §조건 1): the release's connector HTTP server's
routes, which harness/api_functions.py turns into functions as it does for the other apps, and one function for the path
Zotero's API is really made of: the internal objects its XPCOM service hands to extensions (the `Zotero` object with its
items, collections, tags, searches and database, story_support/inputs/zotero/releases/3.0.8/api/operations.jsonl rows
O0039, O0040, O0060, O0074, O0075).

    python3 -I scripts/zotero_functions.py [--release 3.0.8]
        writes inputs/zotero/api_operations.<release>.jsonl

The file is the release's operations.jsonl with one change: the row O0039 (getService('@zotero.org/Zotero;1')
.wrappedJSObject, the first row that names the object path; the other rows that name it are the same route, and an
extension that holds the object does what they describe) becomes a row with a "function" (api_functions.functions() turns
such a row into that function whatever its text says, as Tasks.org's rows are). Every other field and every other row is the
source's. The function is a call to the container's door (apps/zotero/images/proxy.py): POST /bridge with {"code": "...",
"args": ...}, where the code is the body of a JavaScript function(Zotero, args) run in the app as an outside extension would
run it, and it answers {"ok": true, "value": <what the code returned, as JSON>} or {"ok": false, "error": "..."}. The
routes the other rows name that are not HTTP (the zotero:// pages, the command-line flags, the word-processor and
IPC pipes, the translator scripts) are not functions: a user of the app calls them from a program on their computer, not over
HTTP, and the JavaScript above reaches what they read and write (api_functions.py counts them as operator-only, the open
choice's default in ../README.md §정할 것 1). The connector routes need the preference extensions.zotero.httpServer.enabled,
which the environment turns on as the user would.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
STORY_SUPPORT = EXP.parent / "story_support" / "inputs" / "zotero" / "releases"
OUT_DIR = EXP / "inputs" / "zotero"
OBJECT_ROW = "O0039"
BRIDGE_PATH = "/bridge"

PARAMETERS = [
    {"name": "code", "type": "string", "required": True,
     "description": "JavaScript, the body of a function(Zotero, args) that runs in the app: Zotero is the object the service "
                    "hands to extensions, args the value of the `args` argument; `return` a JSON-serializable value, e.g. "
                    "\"return Zotero.Items.get(5).getField('title');\""},
    {"name": "args", "type": "any", "required": False,
     "description": "a JSON value the code reads as `args` (to keep a long text out of the code)"},
]


def function_row(row: dict) -> dict:
    """Row O0039 as the row of the function that reaches the object."""
    out = dict(row)
    out["name"] = "zotero_object(code, args): run JavaScript on the Zotero object"
    out["function"] = {"name": "run_javascript_on_zotero", "method": "POST", "path": BRIDGE_PATH, "parameters": PARAMETERS}
    out["arguments"] = ("code, the JavaScript to run (the body of a function with the Zotero object as `Zotero` and the "
                        "`args` argument as `args`); args, an optional JSON value. " + (row.get("arguments") or ""))
    out["returns"] = ("What the code returns, as JSON, in {\"ok\": true, \"value\": ...}, or {\"ok\": false, \"error\": ...} "
                      "when the code throws. The code runs with the app's own privileges on the live objects: "
                      + (row.get("returns") or ""))
    return out


def with_function(rows: list[dict]) -> list[dict]:
    if sum(1 for r in rows if r.get("id") == OBJECT_ROW) != 1:
        raise SystemExit(f"zotero_functions.py: the description has no single row {OBJECT_ROW}")
    return [function_row(r) if r.get("id") == OBJECT_ROW else r for r in rows]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--release", default="3.0.8")
    a = ap.parse_args(argv)
    source = STORY_SUPPORT / a.release / "api" / "operations.jsonl"
    rows = [json.loads(x) for x in source.read_text(encoding="utf-8").splitlines() if x.strip()]
    out = with_function(rows)
    target = OUT_DIR / f"api_operations.{a.release}.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    sys.path.insert(0, str(EXP / "harness"))
    import api_functions  # noqa: PLC0415
    got = api_functions.functions(out)
    print(f"{len(rows)} rows -> {target.relative_to(EXP.parent)}; {len(got['functions'])} functions; operator-only rows: "
          f"{sum(got['left_out'].values())} {got['left_out']}")
    for f in got["functions"]:
        print(f"  {f['name']}: {f['method']} {f['path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
