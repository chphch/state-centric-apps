"""Send this experiment's committed code to casablanca and run its stages there, the way
../../shared/app_builder/casablanca.py does for the app builder: only committed code runs, from a copy of one commit
(git archive), with its commit in COMMIT and the experiment plan at that commit in PLAN.json, through the same ssh
connection, environment (casablanca's account tool for every claude call) and job and console folders. Run it on
macmini.

    python3 -I scripts/casa.py deploy                send HEAD's SENT paths to CODE/<commit12>-ss
    python3 -I scripts/casa.py run NAME -- CMD ...   run CMD from that copy's experiments/story_success in the tmux
                                                     session ss-NAME; output also in CONSOLE/ss-NAME.log
    python3 -I scripts/casa.py sh -- CMD ...         the same, waiting for it here
    python3 -I scripts/casa.py log NAME [-n N]       the last N lines of CONSOLE/ss-NAME.log

What differs from casablanca.py: it sends this experiment's code with the shared code (casablanca.py sends
experiments/shared only); the copy goes to its own folder (suffix -ss), so a copy of the same commit that
casablanca.py made is never mixed with it; it never moves CODE/current, which other sessions' app-builder jobs
start from; a job runs the copy deployed from HEAD now, so deploy first; and every job exports STORY_SUCCESS_OUT, the
folder the outputs stay in across deploys (env.py). The plan documents are this experiment's (PLAN_DOCS). Standard
library only.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # experiments/story_success
REPO = HERE.parents[1]
TOOL = HERE.parent / "shared" / "app_builder"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


casa = _load("app_builder_casablanca", TOOL / "casablanca.py")
runs = _load("app_builder_runs", TOOL / "runs.py")
runs.PLAN_DOCS = ("REQUIREMENTS.md", "experiments/story_success/README.md",
                  "experiments/extended_app_success/README.md")
SENT = ["experiments/shared", "experiments/extended_app_success/scripts", "experiments/story_success",
        # hypothesis 3's materials.py: checks.py reads its end-state prompts from that file's text
        "experiments/extended_app_success/h3/scripts",
        "REQUIREMENTS.md",
        # the apps' names and stated purposes, which harness/driver.py gives the agents of every condition
        "experiments/story_support/inputs/apps.json",
        # the half-way releases' API descriptions: the API agent's functions are made from them (harness/api_functions.py)
        "experiments/story_support/inputs/wger/releases/2.0/api",
        "experiments/story_support/inputs/immich/releases/v1.105.1/api",
        "experiments/story_support/inputs/listenbrainz/releases/v-2022-03-16.0/api",
        "experiments/story_support/inputs/joplin/releases/v1.4.10/api",
        # the first measured release's operation rows, which apps/joplin/api_operations.py (its port's step 4) reads
        "experiments/story_support/inputs/joplin/releases/v0.10.65/api"]
OUT = str(runs.ROOT.parent / "story_success")  # beside the app builder's archive folder (runs.ROOT) on casablanca
SUFFIX = "-ss"


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout


def folder_of(commit: str) -> str:
    return f"{casa.CODE}/{commit[:12]}{SUFFIX}"


def deploy() -> str:
    dirty = git("status", "--porcelain", "--", *SENT).strip()
    if dirty:
        raise SystemExit(f"commit first; uncommitted in the code deploy sends:\n{dirty}")
    commit = git("rev-parse", "HEAD").strip()
    folder = folder_of(commit)
    have = casa.remote(f"test -f {folder}/COMMIT && cat {folder}/COMMIT", check=False).stdout.strip()
    if have != commit:
        archive = subprocess.run(["git", "-C", str(REPO), "archive", commit, *SENT], capture_output=True,
                                 check=True).stdout
        # Each deploy unpacks into a folder of its own and swaps it in under a lock, only when the commit is not there
        # yet: several conversations deploying the same commit at once removed each other's .part (2026-12-04).
        casa.remote(f"P={folder}.part.$$ && rm -rf $P && mkdir -p $P && tar -C $P -xf - && echo {commit} > $P/COMMIT && "
                    f"flock {folder}.lock sh -c 'if [ \"$(cat {folder}/COMMIT 2>/dev/null)\" = {commit} ]; then "
                    f"rm -rf $0; else rm -rf {folder} && mv $0 {folder}; fi' $P",
                    stdin=archive)
    plan = json.dumps(runs.plan_at(commit), ensure_ascii=False, indent=1) + "\n"
    casa.remote(f"cat > {folder}/{runs.PLAN_FILE}.tmp && mv {folder}/{runs.PLAN_FILE}.tmp "
                f"{folder}/{runs.PLAN_FILE} && mkdir -p {casa.CONSOLE} {casa.JOBS} {OUT}", stdin=plan)
    print(f"casablanca:{folder} ({'sent' if have != commit else 'already there'}); outputs in {OUT}")
    return folder


def script(cmd: list[str], name: str) -> str:
    commit = git("rev-parse", "HEAD").strip()
    exports = "\n".join(f'export {k}="{v}"' for k, v in {**casa.ENV, "STORY_SUCCESS_OUT": OUT}.items())
    return f"""#!/bin/bash
set -o pipefail
{exports}
code={folder_of(commit)}
test -f "$code/COMMIT" || {{ echo "not deployed: $code"; exit 90; }}
cd "$code/experiments/story_success" || exit 91
echo "start $(date '+%F %T') job {name} code $(cat "$code/COMMIT") on $(hostname)"
{shlex.join(cmd)}
rc=$?
echo "__DONE__rc=$rc $(date '+%F %T')"
exit $rc
"""


def deployed() -> None:
    """Stop unless HEAD's copy is on casablanca: a job runs HEAD's copy, and one started without it ends at once
    while run() has already said it started."""
    commit = git("rev-parse", "HEAD").strip()
    have = casa.remote(f"cat {folder_of(commit)}/COMMIT 2>/dev/null", check=False).stdout.strip()
    if have != commit:
        raise SystemExit(f"HEAD {commit[:12]} is not deployed; run casa.py deploy first")


def run(name: str, cmd: list[str]) -> None:
    if not name.replace("-", "").replace("_", "").isalnum():
        raise SystemExit(f"NAME must be letters, digits, - and _: {name!r}")
    deployed()
    session = f"ss-{name}"
    if casa.remote(f"tmux has-session -t {session}", check=False).returncode == 0:
        raise SystemExit(f"tmux session {session} is still running on casablanca")
    job = f"{casa.JOBS}/ss-{name}.sh"
    casa.remote(f"mkdir -p {casa.JOBS} {casa.CONSOLE} && cat > {job}", stdin=script(cmd, name))
    casa.remote(f"tmux new-session -d -s {session} "
                f"{shlex.quote(f'bash {job} 2>&1 | tee -a {casa.CONSOLE}/ss-{name}.log')}")
    print(f"started {session} on casablanca; log: {casa.CONSOLE}/ss-{name}.log (casa.py log {name})")


def sh(cmd: list[str]) -> int:
    deployed()
    job = f"{casa.JOBS}/ss-sh-{uuid.uuid4().hex[:8]}.sh"
    casa.remote(f"mkdir -p {casa.JOBS} && cat > {job}", stdin=script(cmd, "sh"))
    return subprocess.run([*casa.SSH, casa.HOST, f"bash {job}; rc=$?; rm -f {job}; exit $rc"], check=False).returncode


def main() -> int:
    argv = sys.argv[1:]
    cmd: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, cmd = argv[:cut], argv[cut + 1:]
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("deploy")
    sub.add_parser("run").add_argument("name")
    sub.add_parser("sh")
    s = sub.add_parser("log")
    s.add_argument("name")
    s.add_argument("-n", type=int, default=40)
    a = ap.parse_args(argv)
    if a.command in ("run", "sh") and not cmd:
        raise SystemExit(f"{a.command} needs the command after --")
    if a.command == "deploy":
        deploy()
    elif a.command == "run":
        run(a.name, cmd)
    elif a.command == "sh":
        return sh(cmd)
    else:
        print(casa.remote(f"tail -n {a.n} {casa.CONSOLE}/ss-{shlex.quote(a.name)}.log").stdout.rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
