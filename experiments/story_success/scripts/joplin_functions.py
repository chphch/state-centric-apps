"""Joplin's API agent's functions for condition 1 (../README.md §정할 것 1, §조건 1): the Data REST API's routes, which
harness/api_functions.py turns into functions as it does for the other apps, and the terminal app's command line, one
function for each command the release runs headless (shared/app_builder/apps/joplin/api_operations.py lists them), with
the text of the operation row the LLM-judged bound read (story_support/inputs/joplin/releases/<tag>/api/operations.jsonl):
the usage line, the arguments and what it returns, nothing else (the row's code, reaches and rows fields stay out, as for
a REST function).

    python3 -I scripts/joplin_functions.py OPS_DIR [--release v1.4.10]
        OPS_DIR holds the files of `api_operations.py <release> --out OPS_DIR` (run on casablanca); writes
        inputs/joplin/api_operations.<release>.jsonl and prints what each command function takes

The file is the release's operations.jsonl with one change: the first row of each runnable command that names it (the
judgment ran two description passes, each with a row for the command; the first one in the file is the one used, as
api_functions.py's first single-request row is for a route) is a row with a "function" (api_functions.functions() turns
such a row into that function whatever its text says, as Tasks.org's rows are) and its "name" is the usage line of the
row's "how" (the REST rows' name is "<METHOD> <path>", the way to call it). Every other field and every other row is the
source's, which tests/test_joplin_functions.py checks; the REST functions are exactly the ones the source makes.

A command function is a call to the container's command-line route (apps/joplin/images/proxy.js): POST /__cli/<command>
with {"args": [...], "options": [...], "stdin": "..."}, which worker.py sends as it sends any other function's arguments.
It returns {"exit_status", "stdout", "stderr"}, and raises with that body when the command exits with another status, as
a REST function raises with a refused request's body. The commands the route runs are the commands of these rows
(harness/pools.py JoplinPool.bridge).

The commands that do not run headless stay out, with the reason api_operations.py gives: `edit` (it waits for an editor),
`sync` (a sync target and the network), and the terminal UI's own `exit` and `search`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
STORY_SUPPORT = EXP.parent / "story_support" / "inputs" / "joplin" / "releases"
OUT_DIR = EXP / "inputs" / "joplin"
CLI_PATH = "/__cli/"
COMMAND_INTERFACES = ("Terminal CLI command-line API", "Terminal app command-line interface",  # v1.4.10
                      "Joplin terminal app command line", "joplin CLI commands")  # v0.10.65

PARAMETERS = [
    {"name": "args", "type": "array", "required": False,
     "description": "the command's positional arguments in the order of the usage line, each one a string, e.g. "
                    "['My notebook']; a title with spaces is one string, with no quoting"},
    {"name": "options", "type": "array", "required": False,
     "description": "the command's flags, each flag and each value its own string, e.g. ['-n', '5', '-l']"},
    {"name": "stdin", "type": "string", "required": False,
     "description": "text for the command's standard input, e.g. 'y\\n' to answer a question the command asks"},
]


def function_name(command: str) -> str:
    return "cli_" + re.sub(r"\W+", "_", command)


def runnable_commands(ops_dir: Path, release: str) -> list[str]:
    """The commands `api_operations.py <release> --out ops_dir` found runnable headless (its writes and reads)."""
    found: list[str] = []
    for kind in ("operations", "reads"):
        for op in json.loads((ops_dir / f"{release}.{kind}.json").read_text(encoding="utf-8")):
            if op["op"].startswith("CLI "):
                found.append(op["op"][4:])
    return sorted(found)


def command_of(row: dict[str, Any]) -> str | None:
    """The command a command-line row describes: its name's first word, when its interface is a command line's."""
    if not row.get("interface", "").startswith(COMMAND_INTERFACES) or not row.get("name", "").strip():
        return None
    return row["name"].split()[0]


def with_functions(rows: list[dict[str, Any]], commands: list[str]) -> list[dict[str, Any]]:
    """`rows` with the first row of each command in `commands` made into its function's row."""
    out, done = [], set()
    for row in rows:
        command = command_of(row)
        if command in commands and command not in done and row.get("how"):
            done.add(command)
            usage = re.sub(r"\[--profile <dir>\]\s*", "", row["how"])  # the profile is the container's, not the agent's
            row = {**row, "name": usage, "command": command,
                   "function": {"name": function_name(command), "method": "POST", "path": CLI_PATH + command,
                                "parameters": PARAMETERS}}
        out.append(row)
    missing = sorted(set(commands) - done)
    if missing:
        raise SystemExit(f"joplin_functions.py: no row of the description names {missing}")
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("ops_dir", type=Path)
    ap.add_argument("--release", default="v1.4.10")
    a = ap.parse_args(argv)
    source = STORY_SUPPORT / a.release / "api" / "operations.jsonl"
    rows = [json.loads(x) for x in source.read_text(encoding="utf-8").splitlines() if x.strip()]
    commands = runnable_commands(a.ops_dir, a.release)
    out = with_functions(rows, commands)
    target = OUT_DIR / f"api_operations.{a.release}.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    for r in out:
        if r.get("function"):
            print(f"{r['function']['name']:24s} {r['id']}  {r['name'][:80]}")
    print(f"{len(rows)} rows; {len(commands)} command functions -> {target.relative_to(EXP.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
