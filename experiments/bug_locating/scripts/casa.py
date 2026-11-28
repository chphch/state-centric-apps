"""Send this experiment's committed code to casablanca and run its commands there, the way
../../shared/app_builder/casablanca.py does for the app builder and ../../story_success/scripts/casa.py for the first
experiment: only committed code runs, from a copy of one commit (git archive) with its commit in COMMIT and the plan at
that commit in PLAN.json. Run it on macmini.

    python3 -I scripts/casa.py deploy [--commit C]    send C's (default HEAD's) code to CODE/<commit12>-bl
    python3 -I scripts/casa.py run NAME --code C -- CMD ...
                                                      run CMD from that copy's experiments/bug_locating in the tmux
                                                      session bl-NAME; output also in CONSOLE/bl-NAME.log
    python3 -I scripts/casa.py sh --code C -- CMD ... the same, waiting for it here
    python3 -I scripts/casa.py log NAME [-n N]        the last N lines of CONSOLE/bl-NAME.log

Other sessions deploy too, so a command names the commit it runs (--code, at least 7 hex characters of a commit this
script deployed): this script never moves CODE/current. A job exports BUG_LOCATING_OUT, the folder the outputs stay in
across deploys (bl/common.py OUT). Standard library only."""
from __future__ import annotations

import argparse
import importlib.util
import json
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # experiments/bug_locating
REPO = HERE.parents[1]
TOOL = HERE.parent / "shared" / "app_builder"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


casa = _load("app_builder_casablanca", TOOL / "casablanca.py")
runs = _load("app_builder_runs", TOOL / "runs.py")
runs.PLAN_DOCS = ("REQUIREMENTS.md", "experiments/bug_locating/README.md", "experiments/shared/debugging/README.md")
# story_success/harness is the user's agent (bl/solver.py) and the end-state capture (bl/real.py); the two files after
# it are what that agent's prompt reads as the first experiment's driver gives it (the app's name and description, the
# zone's words)
SENT = ["experiments/shared", "experiments/bug_locating", "experiments/story_success",
        "experiments/story_support/inputs/apps.json", "experiments/extended_app_success/scripts/facts.py",
        "REQUIREMENTS.md"]
OUT = "/data/users/hyunwoojung/efficient-agent/2-traces/dataact/bug_locating"
SUFFIX = "-bl"


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout


def folder_of(commit: str) -> str:
    return f"{casa.CODE}/{commit[:12]}{SUFFIX}"


def deploy(commit: str | None) -> str:
    commit = git("rev-parse", commit or "HEAD").strip()
    if not commit_is_head(commit):
        pass  # a commit other than HEAD is sent as it is committed: git archive reads the commit, not the tree
    elif git("status", "--porcelain", "--", *SENT).strip():
        raise SystemExit(f"commit first; uncommitted in the code deploy sends:\n{git('status', '--porcelain', '--', *SENT)}")
    folder = folder_of(commit)
    have = casa.remote(f"test -f {folder}/COMMIT && cat {folder}/COMMIT", check=False).stdout.strip()
    if have != commit:
        archive = subprocess.run(["git", "-C", str(REPO), "archive", commit, *SENT], capture_output=True,
                                 check=True).stdout
        casa.remote(f"rm -rf {folder}.part && mkdir -p {folder}.part && tar -C {folder}.part -xf - && "
                    f"echo {commit} > {folder}.part/COMMIT && rm -rf {folder} && mv {folder}.part {folder}",
                    stdin=archive)
    plan = json.dumps(runs.plan_at(commit), ensure_ascii=False, indent=1) + "\n"
    casa.remote(f"cat > {folder}/{runs.PLAN_FILE}.tmp && mv {folder}/{runs.PLAN_FILE}.tmp {folder}/{runs.PLAN_FILE} "
                f"&& mkdir -p {casa.CONSOLE} {casa.JOBS} {OUT}", stdin=plan)
    print(f"casablanca:{folder} ({'sent' if have != commit else 'already there'}); outputs in {OUT}")
    return folder


def commit_is_head(commit: str) -> bool:
    return git("rev-parse", "HEAD").strip() == commit


def pinned(code: str) -> str:
    prefix = code.lower()[:12]
    if len(prefix) < 7 or any(c not in "0123456789abcdef" for c in prefix):
        raise SystemExit(f"--code needs at least 7 hex characters of a deployed commit: {code!r}")
    found = casa.remote(f"cd {casa.CODE} && for d in {prefix}*{SUFFIX}; do [ -f \"$d/COMMIT\" ] && echo \"$d\"; done; true"
                        ).stdout.split()
    if len(found) != 1:
        raise SystemExit(f"--code {code}: {len(found)} deployed commits match; run deploy first")
    return found[0]


def script(cmd: list[str], name: str, folder_name: str) -> str:
    exports = "\n".join(f'export {k}="{v}"' for k, v in {**casa.ENV, "BUG_LOCATING_OUT": OUT}.items())
    return f"""#!/bin/bash
set -o pipefail
{exports}
code={casa.CODE}/{folder_name}
test -f "$code/COMMIT" || {{ echo "not deployed: $code"; exit 90; }}
cd "$code/experiments/bug_locating" || exit 91
echo "start $(date '+%F %T') job {name} code $(cat "$code/COMMIT") on $(hostname)"
{shlex.join(cmd)}
rc=$?
echo "__DONE__rc=$rc $(date '+%F %T')"
exit $rc
"""


def run(name: str, cmd: list[str], code: str) -> None:
    if not name.replace("-", "").replace("_", "").isalnum():
        raise SystemExit(f"NAME must be letters, digits, - and _: {name!r}")
    folder_name = pinned(code)
    session = f"bl-{name}"
    if casa.remote(f"tmux has-session -t {session}", check=False).returncode == 0:
        raise SystemExit(f"tmux session {session} is still running on casablanca")
    job = f"{casa.JOBS}/bl-{name}.sh"
    casa.remote(f"mkdir -p {casa.JOBS} {casa.CONSOLE} && cat > {job}", stdin=script(cmd, name, folder_name))
    casa.remote(f"tmux new-session -d -s {session} {shlex.quote(f'bash {job} 2>&1 | tee -a {casa.CONSOLE}/bl-{name}.log')}")
    print(f"started {session}; log: {casa.CONSOLE}/bl-{name}.log (casa.py log {name})")


def sh(cmd: list[str], code: str) -> int:
    folder_name = pinned(code)
    job = f"{casa.JOBS}/bl-sh-{uuid.uuid4().hex[:8]}.sh"
    casa.remote(f"mkdir -p {casa.JOBS} && cat > {job}", stdin=script(cmd, "sh", folder_name))
    return subprocess.run([*casa.SSH, casa.HOST, f"bash {job}; rc=$?; rm -f {job}; exit $rc"], check=False).returncode


def main() -> int:
    argv = sys.argv[1:]
    cmd: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, cmd = argv[:cut], argv[cut + 1:]
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("deploy")
    s.add_argument("--commit")
    s = sub.add_parser("run")
    s.add_argument("name")
    s.add_argument("--code", required=True)
    s = sub.add_parser("sh")
    s.add_argument("--code", required=True)
    s = sub.add_parser("log")
    s.add_argument("name")
    s.add_argument("-n", type=int, default=40)
    a = ap.parse_args(argv)
    if a.command in ("run", "sh") and not cmd:
        raise SystemExit(f"{a.command} needs the command after --")
    if a.command == "deploy":
        deploy(a.commit)
    elif a.command == "run":
        run(a.name, cmd, a.code)
    elif a.command == "sh":
        return sh(cmd, a.code)
    else:
        print(casa.remote(f"tail -n {a.n} {casa.CONSOLE}/bl-{shlex.quote(a.name)}.log").stdout.rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
