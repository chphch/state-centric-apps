"""The way into casablanca, where every step of the app builder runs (runs.py): send the committed code there and
run a step's command on it. Run it on macmini. Standard library only.

    python3 -I casablanca.py deploy                send HEAD's code (git archive) to casablanca: CODE/<commit12>/,
                                                   with its commit in COMMIT and the experiment plan at that commit
                                                   in PLAN.json (runs.py plan_at), and point CODE/current at it
    python3 -I casablanca.py run NAME -- CMD ...   run CMD in the deployed code's app_builder folder, in the tmux
                                                   session ab-NAME; what it prints goes to CONSOLE/NAME.log too
    python3 -I casablanca.py sh -- CMD ...         run CMD the same way but wait for it here (short commands; this
                                                   process's stdin goes to it)
    run and sh take --code COMMIT to run that deployed commit instead of current: sessions that work at the same
    time each deploy their own commit and move current, so a session pins the commit it deployed.
    python3 -I casablanca.py status                the ab-* tmux sessions, and each console log's last line
    python3 -I casablanca.py log NAME [-n N]       the last N lines of CONSOLE/NAME.log

The code is a copy of one commit, never edited there: only committed code runs, so each run's record names the code
it ran (deploy refuses while the code it sends has uncommitted changes). What it sends: experiments/shared (the
steps, their libraries and each app's scripts) and REQUIREMENTS.md (port.py smoke reads it as a file outside the session's folder). A command runs with casablanca's
Anaconda python3 first on PATH (it has psycopg), ~/.local/bin for claude and claude-accounts, and
EXOAPP_CLAUDE="claude-accounts exec auto -- claude", so each model call takes the account with the most 5-hour room
(../eval/llm.py). A command that is still running keeps the code it started with; a later deploy changes current only.

    python3 -I casablanca.py deploy
    python3 -I casablanca.py run ff-answer -- python3 -I port.py apps/fireflyiii/app.json answer
    python3 -I casablanca.py sh -- python3 -I runs.py apps/fireflyiii/app.json show
"""
from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]  # the dataact repo
HOST = "casablanca"
WORK = "/data/users/hyunwoojung/work/app-builder"
CODE, CONSOLE, JOBS = f"{WORK}/code", f"{WORK}/console", f"{WORK}/jobs"
CODE_PATHS = ["experiments/shared"]  # must be committed to be sent
SENT = [*CODE_PATHS, "REQUIREMENTS.md"]  # the archive takes each at the commit, whatever the working tree holds
PYTHON_BIN = "/home/hyunwoojung/anaconda3/bin"  # python3 3.10 with psycopg 3.2
ENV = {"PATH": f"$HOME/.local/bin:{PYTHON_BIN}:$PATH", "EXOAPP_CLAUDE": "claude-accounts exec auto -- claude",
       "PYTHONUNBUFFERED": "1"}
# One shared connection: the campus network cuts macmini off from an address that gets more than 60 new SSH
# connections a minute (a rule of the global requirements), and without this a session that polls status or runs
# tests one by one opens a new connection per command.
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30",
       "-o", "ControlMaster=auto", "-o", "ControlPath=~/.ssh/cm-%r@%h:%p", "-o", "ControlPersist=10m"]


def remote(command: str, *, stdin: str | bytes | None = None, check: bool = True,
           capture: bool = True) -> subprocess.CompletedProcess:
    """One shell command on casablanca. Without stdin of its own it reads /dev/null: ssh would otherwise read this
    process's stdin, which `sh` forwards to its job (runs.py add STEP - reads the file from there), and an earlier
    call such as pinned()'s lookup would swallow it."""
    text = not isinstance(stdin, bytes)
    feed = {"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}
    done = subprocess.run([*SSH, HOST, command], capture_output=capture, text=text, check=False, **feed)
    if check and done.returncode != 0:
        err = (done.stderr or "") if capture else ""
        raise SystemExit(f"casablanca: {command[:120]!r} failed with exit {done.returncode}\n{str(err)[-2000:]}")
    return done


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, check=True).stdout


def deploy() -> str:
    dirty = git("status", "--porcelain", "--", *CODE_PATHS).strip()
    if dirty:
        raise SystemExit(f"commit first; uncommitted in the code deploy sends:\n{dirty}")
    commit = git("rev-parse", "HEAD").strip()
    folder = f"{CODE}/{commit[:12]}"
    have = remote(f"test -f {folder}/COMMIT && cat {folder}/COMMIT", check=False).stdout.strip()
    if have != commit:
        archive = subprocess.run(["git", "-C", str(REPO), "archive", commit, *SENT], capture_output=True,
                                 check=True).stdout
        # Each deploy unpacks into a folder of its own and swaps it in under a lock, only when the commit is not there
        # yet: several conversations deploying the same commit at once removed each other's .part (2026-12-04).
        remote(f"P={folder}.part.$$ && rm -rf $P && mkdir -p $P && tar -C $P -xf - && echo {commit} > $P/COMMIT && "
               f"flock {CODE}/.deploy.lock sh -c 'if [ \"$(cat {folder}/COMMIT 2>/dev/null)\" = {commit} ]; then "
               f"rm -rf $0; else rm -rf {folder} && mv $0 {folder}; fi' $P",
               stdin=archive)
    sys.path.insert(0, str(HERE))
    import runs  # noqa: PLC0415 - its PLAN_DOCS name the plan documents
    plan = json.dumps(runs.plan_at(commit), ensure_ascii=False, indent=1) + "\n"
    remote(f"cat > {folder}/{runs.PLAN_FILE}.tmp && mv {folder}/{runs.PLAN_FILE}.tmp {folder}/{runs.PLAN_FILE}",
           stdin=plan)
    remote(f"ln -sfn {commit[:12]} {CODE}/current.new && mv -T {CODE}/current.new {CODE}/current && "
           f"mkdir -p {CONSOLE} {JOBS}")
    print(f"casablanca:{folder} ({'sent' if have != commit else 'already there'}), current -> {commit[:12]}")
    return folder


def pinned(code: str | None) -> str | None:
    """The folder name of the one deployed commit whose hash starts with `code`, or None (current) without --code.
    Refuses here, before any job starts, when none or several match: the job would otherwise stop at once with exit
    90 and an empty log."""
    if not code:
        return None
    prefix = code.lower()[:12]
    if len(prefix) < 7 or any(c not in "0123456789abcdef" for c in prefix):
        raise SystemExit(f"--code needs at least 7 hex characters of a deployed commit's hash: {code!r}")
    found = remote(f"cd {CODE} 2>/dev/null && for d in {prefix}*; do [ -f \"$d/COMMIT\" ] && echo \"$d\"; done; true"
                   ).stdout.split()
    # deploy() names a folder by exactly the commit's first 12 hex characters; other tools deploy beside it under
    # longer names (story_success's casa.py: <commit12>-ss), which are not this script's code
    found = [d for d in found if len(d) == 12 and all(c in "0123456789abcdef" for c in d)]
    if len(found) != 1:
        raise SystemExit(f"--code {code}: {'several deployed commits start with it: ' + ' '.join(found) if found else 'no deployed commit starts with it; run deploy first'}")
    return found[0]


def script(cmd: list[str], name: str, code: str | None = None) -> str:
    """The job: the env, the deployed code's app_builder folder (the deployed folder `code` names, as pinned()
    returns it, or current, read now), the command, its exit code."""
    exports = "\n".join(f'export {k}="{v}"' for k, v in ENV.items())
    where = f"{CODE}/{code}" if code else f"{CODE}/current"
    return f"""#!/bin/bash
set -o pipefail
{exports}
code=$(readlink -f {where}) || exit 90
test -f "$code/COMMIT" || exit 90
cd "$code/experiments/shared/app_builder" || exit 91
echo "start $(date '+%F %T') job {name} code $(cat "$code/COMMIT") on $(hostname)"
{shlex.join(cmd)}
rc=$?
echo "__DONE__rc=$rc $(date '+%F %T')"
exit $rc
"""


def run(name: str, cmd: list[str], code: str | None = None) -> None:
    if not name.replace("-", "").replace("_", "").isalnum():
        raise SystemExit(f"NAME must be letters, digits, - and _: {name!r}")
    session = f"ab-{name}"
    if remote(f"tmux has-session -t {session}", check=False).returncode == 0:
        raise SystemExit(f"tmux session {session} is still running on casablanca")
    job = f"{JOBS}/{name}.sh"
    remote(f"mkdir -p {JOBS} {CONSOLE} && cat > {job}", stdin=script(cmd, name, code))
    remote(f"tmux new-session -d -s {session} {shlex.quote(f'bash {job} 2>&1 | tee -a {CONSOLE}/{name}.log')}")
    print(f"started {session} on casablanca; log: {CONSOLE}/{name}.log (casablanca.py log {name})")


def sh(cmd: list[str], code: str | None = None) -> int:
    job = f"{JOBS}/sh-{uuid.uuid4().hex[:8]}.sh"
    remote(f"mkdir -p {JOBS} && cat > {job}", stdin=script(cmd, "sh", code))
    done = subprocess.run([*SSH, HOST, f"bash {job}; rc=$?; rm -f {job}; exit $rc"], check=False)
    return done.returncode


def status() -> None:
    """The ab-* sessions and each app-builder job's last log line. It leaves out experiment 1's job logs (ss-*,
    written by ../../story_success/scripts/casa.py into the same folder): their lines hold requests and expected
    outcomes, which an agent in a developer's seat must not see (REQUIREMENTS.md §평가, principle 2). On 2026-11-27
    this command showed lines of two Immich requests to condition 3's developer seat."""
    sessions = remote("tmux ls 2>/dev/null | grep '^ab-' || true").stdout.strip()
    print(sessions or "no ab-* session is running")
    print(remote(f"cd {CONSOLE} 2>/dev/null && for f in *.log; do [ -e \"$f\" ] || continue; "
                 f"case \"$f\" in ss-*) continue;; esac; "
                 f"printf '%s: %s\\n' \"${{f%.log}}\" \"$(tail -n 1 \"$f\" | cut -c1-160)\"; done").stdout.rstrip())


def log(name: str, lines: int) -> None:
    print(remote(f"tail -n {lines} {CONSOLE}/{shlex.quote(name)}.log").stdout.rstrip())


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, cmd = argv[:cut], argv[cut + 1:]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("deploy")
    s = sub.add_parser("run")
    s.add_argument("name")
    s.add_argument("--code", help="run the deployed commit whose hash starts with this (7 or more characters) "
                                  "instead of current, which another session's deploy may move")
    s = sub.add_parser("sh")
    s.add_argument("--code", help="as for run")
    sub.add_parser("status")
    s = sub.add_parser("log")
    s.add_argument("name")
    s.add_argument("-n", type=int, default=40)
    a = ap.parse_args(argv)
    if a.command in ("run", "sh") and not cmd:
        raise SystemExit(f"{a.command} needs the command after --")
    if a.command == "deploy":
        deploy()
    elif a.command == "run":
        run(a.name, cmd, pinned(a.code))
    elif a.command == "sh":
        return sh(cmd, pinned(a.code))
    elif a.command == "status":
        status()
    else:
        log(a.name, a.n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
