"""The `state-centric` command: one subcommand per script of the app builder. Each script keeps its own arguments
(`state-centric <command> --help`) and runs as `python -I <script>`, the way the scripts are written to run."""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMANDS = {
    "spec": ("app_builder/story_writer.py", "step 1, State spec writer: a state spec from user stories"),
    "translate": ("app_builder/rule_checker.py", "step 2, Translator: each state rule into SQL, tested by examples"),
    "deploy": ("app_builder/deploy.py", "step 3, App generator: the app server, its database and Runtime catalog"),
    "test": ("app_builder/story_tester.py", "step 4, Runtime tester: each user story tested on the deployed app"),
    "port": ("app_builder/port.py", "step 1 of a port: a state spec from an existing app's code"),
    "port-cases": ("app_builder/case_writer.py", "step 4 of a port: the requests that test the ported app"),
    "runs": ("app_builder/runs.py", "the record of each step's runs"),
}


def usage() -> str:
    width = max(map(len, COMMANDS))
    lines = [f"  {name:<{width}}  {about}" for name, (_, about) in COMMANDS.items()]
    return "usage: state-centric <command> [arguments]\n\ncommands:\n" + "\n".join(lines) + \
        "\n\n`state-centric <command> --help` shows a command's arguments."


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(usage())
        raise SystemExit(0)
    name = sys.argv[1]
    if name not in COMMANDS:
        raise SystemExit(f"unknown command {name!r}\n\n{usage()}")
    script = HERE / COMMANDS[name][0]
    os.execv(sys.executable, [sys.executable, "-I", str(script), *sys.argv[2:]])


if __name__ == "__main__":
    main()
