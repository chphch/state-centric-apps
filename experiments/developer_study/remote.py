"""The way to casablanca for the session tool, on top of the app builder's own (../shared/app_builder/casablanca.py):
its ssh options (one shared connection, so polling a job opens no new connection), its job script (the deployed
code's app_builder folder, its PATH and model-call settings) and its tmux jobs, pinned to one deployed commit. Run it
on macmini. Standard library only.
"""
from __future__ import annotations

import codecs
import json
import re
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path
from collections.abc import Callable
from typing import Any

APP_BUILDER = Path(__file__).resolve().parent.parent / "shared" / "app_builder"
if str(APP_BUILDER) not in sys.path:
    sys.path.insert(0, str(APP_BUILDER))
import casablanca  # noqa: E402

POLL_S = 5.0  # between reads of a running job's console log
ALIVE_EVERY_S = 30.0  # between checks that a job's tmux session is still there
DONE = re.compile(r"__DONE__rc=(\d+)")

# Reads files and run folders on casablanca in one ssh command: {"steps": {step: {"latest", "runs": [...]}},
# "files": {path: text or None}, "globs": {pattern: {path: text}}}. Runs with casablanca's system python3.
READER = r'''
import glob, json, os, sys
want = json.loads(sys.argv[1])
out = {"steps": {}, "files": {}, "globs": {}}
def text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None
for base, steps in (want.get("runs") or {}).items():
    for step in steps:
        d = os.path.join(base, step)
        info = {"latest": None, "runs": []}
        if os.path.isdir(d):
            link = os.path.join(d, "latest")
            if os.path.islink(link) and os.path.isdir(link):
                info["latest"] = os.path.basename(os.path.realpath(link))
            for name in sorted(os.listdir(d)):
                p = os.path.join(d, name)
                if name.startswith(".") or os.path.islink(p) or not os.path.isdir(p):
                    continue
                run = {"run": name}
                try:
                    with open(os.path.join(p, "run.json"), encoding="utf-8") as f:
                        r = json.load(f)
                    run.update({k: r.get(k) for k in ("command", "status", "started", "ended", "inputs")})
                except (OSError, ValueError):
                    pass
                info["runs"].append(run)
        out["steps"][f"{base}|{step}"] = info
for path in want.get("files") or []:
    out["files"][path] = text(path)
for pattern in want.get("globs") or []:
    out["globs"][pattern] = {p: text(p) for p in sorted(glob.glob(pattern)) if os.path.isfile(p)}
print(json.dumps(out))
'''


def q(path: str) -> str:
    return shlex.quote(str(path))


class Casablanca:
    """casablanca, with every app-builder command run on the deployed commit `code` (a folder name under
    casablanca.CODE, as casablanca.pinned gives it)."""

    def __init__(self, code: str | None = None):
        self.code = code

    # plain shell commands, over the shared connection
    def shell(self, command: str, *, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
        return casablanca.remote(command, stdin=stdin, check=check)

    def _bytes(self, command: str) -> bytes:
        done = subprocess.run([*casablanca.SSH, casablanca.HOST, command], capture_output=True,
                              stdin=subprocess.DEVNULL, check=False)
        return done.stdout

    def put(self, path: str, text: str) -> None:
        """A file written whole (to a temporary name first, so no reader sees half of it)."""
        folder = path.rsplit("/", 1)[0]
        self.shell(f"mkdir -p {q(folder)} && cat > {q(path + '.part')} && mv {q(path + '.part')} {q(path)}",
                   stdin=text)

    def put_once(self, path: str, text: str) -> None:
        """A file that is never rewritten (a content-addressed copy of this tool)."""
        folder = path.rsplit("/", 1)[0]
        self.shell(f"if [ -f {q(path)} ]; then cat > /dev/null; else mkdir -p {q(folder)} && "
                   f"cat > {q(path + '.part')} && mv {q(path + '.part')} {q(path)}; fi", stdin=text)

    def append(self, path: str, text: str) -> None:
        folder = path.rsplit("/", 1)[0]
        self.shell(f"mkdir -p {q(folder)} && cat >> {q(path)}", stdin=text)

    def exists(self, path: str) -> bool:
        return self.shell(f"test -e {q(path)}", check=False).returncode == 0

    def read(self, *, files: list[str] | None = None, runs: dict[str, list[str]] | None = None,
             globs: list[str] | None = None) -> dict[str, Any]:
        """Files (None where absent), each run folder of the steps under each base (with its run.json's command,
        status, times and inputs), and the files each glob matches, in one ssh command."""
        want = json.dumps({"files": files or [], "runs": runs or {}, "globs": globs or []})
        done = self.shell(f"python3 - {q(want)}", stdin=READER)
        return json.loads(done.stdout)

    def current_code(self) -> str:
        """The deployed commit casablanca.py deploy last pointed current at (its folder name)."""
        name = self.shell(f"basename \"$(readlink -f {casablanca.CODE}/current)\"").stdout.strip()
        return casablanca.pinned(name)

    def deploy_commit(self, commit: str) -> str:
        """One commit's code on casablanca as casablanca.py deploy sends HEAD's (git archive of casablanca.SENT, its
        COMMIT and PLAN.json, under CODE/<commit12>), leaving current where it is: other sessions use current, and
        this checkout's HEAD need not be the commit. Nothing is sent when that folder already holds the commit.
        Returns the folder's name, as casablanca.pinned gives it."""
        import runs  # noqa: PLC0415 - its plan_at names the plan documents of a commit
        full = subprocess.run(["git", "-C", str(casablanca.REPO), "rev-parse", "--verify", f"{commit}^{{commit}}"],
                              capture_output=True, text=True, check=True).stdout.strip()
        folder = f"{casablanca.CODE}/{full[:12]}"
        have = self.shell(f"cat {q(folder)}/COMMIT 2>/dev/null || true").stdout.strip()
        if have != full:
            archive = subprocess.run(["git", "-C", str(casablanca.REPO), "archive", full, *casablanca.SENT],
                                     capture_output=True, check=True).stdout
            part = q(folder + ".part")
            unpack = (f"rm -rf {part} && mkdir -p {part} && tar -C {part} -xf - && echo {full} > {part}/COMMIT && "
                      f"rm -rf {q(folder)} && mv {part} {q(folder)}")
            done = subprocess.run([*casablanca.SSH, casablanca.HOST, unpack], input=archive, capture_output=True,
                                  check=False)
            if done.returncode != 0:
                raise SystemExit(f"sending {full[:12]} to casablanca failed: {done.stderr.decode(errors='replace')}")
        plan = json.dumps(runs.plan_at(full), ensure_ascii=False, indent=1) + "\n"
        self.put(f"{folder}/{runs.PLAN_FILE}", plan)
        return casablanca.pinned(full[:12])

    def code_commit(self) -> str:
        return self.shell(f"cat {casablanca.CODE}/{self.code}/COMMIT").stdout.strip()

    # app-builder commands, in the deployed code's app_builder folder
    def capture(self, cmd: list[str]) -> subprocess.CompletedProcess:
        """A short command run as casablanca.py sh runs it, waited for here, its output captured (without the
        job script's start and exit lines)."""
        job = f"{casablanca.JOBS}/ds-{uuid.uuid4().hex[:8]}.sh"
        self.shell(f"mkdir -p {casablanca.JOBS} && cat > {q(job)}", stdin=casablanca.script(cmd, "ds", self.code))
        done = self.shell(f"bash {q(job)}; rc=$?; rm -f {q(job)}; exit $rc", check=False)
        keep = [x for x in done.stdout.splitlines() if not x.startswith("start ") and not DONE.search(x)]
        done.stdout = "\n".join(keep) + ("\n" if keep else "")
        return done

    def job(self, name: str, cmd: list[str], *, show: Callable[[str], None] = print) -> tuple[int | None, str]:
        """A long command run as casablanca.py run runs it (tmux session ab-<name>, which outlives this process and
        a dropped connection), followed here until it ends: (its exit code, None when it ended without its exit
        line; what it printed). Each new piece of its console log goes to `show` as it comes."""
        casablanca.run(name, cmd, self.code)
        log = f"{casablanca.CONSOLE}/{name}.log"
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        offset, seen, last_alive = 0, "", time.monotonic()
        while True:
            chunk = self._bytes(f"tail -c +{offset + 1} {q(log)} 2>/dev/null")
            if chunk:
                offset += len(chunk)
                text = decoder.decode(chunk)
                seen += text
                show(text)
            m = DONE.search(seen)
            if m:
                return int(m.group(1)), seen
            if time.monotonic() - last_alive > ALIVE_EVERY_S:
                last_alive = time.monotonic()
                if self.shell(f"tmux has-session -t {q('ab-' + name)}", check=False).returncode != 0:
                    rest = self._bytes(f"tail -c +{offset + 1} {q(log)} 2>/dev/null")
                    seen += decoder.decode(rest, final=True)
                    m = DONE.search(seen)
                    return (int(m.group(1)) if m else None), seen
            time.sleep(POLL_S)

    def jobs(self, prefix: str) -> list[str]:
        """The tmux sessions of running jobs whose name starts with ab-<prefix>."""
        out = self.shell(f"tmux ls -F '#{{session_name}}' 2>/dev/null | grep '^ab-{prefix}' || true").stdout
        return [x.strip() for x in out.splitlines() if x.strip()]

    def ports_in_use(self) -> set[int]:
        """The TCP ports casablanca listens on, and every port a docker container (running or not) binds."""
        out = self.shell("ss -Htln | awk '{print $4}'; docker ps -aq | xargs -r docker inspect --format "
                         "'{{range $p, $b := .HostConfig.PortBindings}}{{range $b}}{{.HostPort}} {{end}}{{end}}'",
                         check=False).stdout
        return {int(x) for x in re.findall(r"(?:^|[:\s])(\d{2,5})(?=\s|$)", out)}
