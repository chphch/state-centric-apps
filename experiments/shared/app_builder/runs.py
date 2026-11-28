"""Where the app builder runs and keeps what it makes (../../../REQUIREMENTS.md §평가, the line on where runs and
outputs live): every step runs on casablanca, and what a step makes for an app stays in the dataact archive folder
there, ROOT. The repo keeps code and design documents only. ROOT is named here and nowhere else.

    ROOT/<app>/<version>/<step>/<run>/   one run of one step (step1 … step4). <run> is the run's start time (KST) and
                                         its command, 20261125-143000-answer. A run writes only into its own folder.
    ROOT/<app>/<version>/<step>/latest   a link to the step's run that ended last. A new run of the step starts from a
                                         copy of that run's files, and the other steps read the step's files there.

A run's folder holds the step's files (<version>.md and the rest; STEP_OF says which step keeps which), calls.jsonl
(the run's model calls), *prompts.jsonl (each prompt those calls were given, once; own()), run.log (what the command
printed) and run.json: the command and its arguments, the code's
commit and the claude version, the experiment plan it follows (plan()), when the run started and ended and how it ended, and the run that each other step's
latest was when it started. A run that fails still becomes latest: the steps keep each item's own status (a rule's
translation, an example's outcome), so the next run goes on from what the last one finished. To go back to an earlier
state, point latest at that run (`ln -sfn <run> latest` in the step's folder). One run of a step at a time: a run
holds <step>/.lock while it lasts, and a second run of the same step refuses to start.

    python3 -I runs.py APP_JSON show [STEP]                 the runs of each step (or of STEP), latest marked *
    python3 -I runs.py APP_JSON add STEP FILE [--as NAME]   a run of STEP that adds a file written by hand (the
                                                            developer's answers to step 1's questions, step 4's
                                                            expected differences); FILE - reads it from stdin
"""
from __future__ import annotations

import argparse
import atexit
import datetime as dt
import fcntl
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any, TextIO

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
HOST = os.environ.get("APP_BUILDER_HOST") or "casablanca"  # the machine every step runs on; another machine with docker
# names itself here (APP_BUILDER_HOST=$(hostname)) to run the steps on its own docker: RUNNING.md
ON_HOST = socket.gethostname() == HOST  # this process runs there, so a step uses its docker without ssh
ROOT = Path(os.environ.get("APP_BUILDER_ROOT")
            or "/data/users/hyunwoojung/efficient-agent/2-traces/dataact/app-builder")
STEPS = ("step1", "step2", "step3", "step4")
# Which step keeps a file, by what follows <version> in its name.
STEP_OF = {".md": "step1", ".list.md": "step1", ".questions.md": "step1", ".answers.md": "step1",
           ".answers.draft.md": "step1", ".answers.applied.md": "step1", ".basis.jsonl": "step1",
           ".basis_replies.md": "step1", ".writes.jsonl": "step1", ".writes_run.jsonl": "step1",
           ".writes_verdicts.jsonl": "step1",
           # an app built from user stories (story_writer.py): the stories it was given, the base it started from,
           # what it changed in the base for which stories, and the developer's verdicts on step 4's findings
           ".stories.md": "step1", ".base.json": "step1", ".changes.md": "step1", ".findings.json": "step1",
           ".compiled.json": "step2", ".examples.jsonl": "step2", ".runs.json": "step2", ".fixes.jsonl": "step2",
           ".prompts.jsonl": "step2",
           ".operations.json": "step4", ".start.json": "step4", ".cases.jsonl": "step4", ".twin_expected.json": "step4",
           # step 4 of an app built from user stories (story_tester.py)
           ".criteria.jsonl": "step4", ".tests.jsonl": "step4", ".story_results.jsonl": "step4",
           ".story_triage.jsonl": "step4"}
KST = dt.timezone(dt.timedelta(hours=9))


def own(name: str) -> bool:
    """A run's own record, which the next run does not start from: what it ran, printed (any .log), called and
    prompted."""
    return name == "run.json" or name.endswith((".log", "calls.jsonl", "prompts.jsonl"))


def now() -> str:
    return dt.datetime.now(KST).isoformat(timespec="seconds")


def step_dir(app: str, version: str, step: str) -> Path:
    """ROOT/<app>/<version>/<step>, with ROOT's links resolved (as latest's target is) and read at each call so that
    a test can point ROOT elsewhere."""
    if step not in STEPS:
        raise ValueError(f"step must be one of {STEPS}, not {step!r}")
    return ROOT.resolve() / app / version / step


def latest(app: str, version: str, step: str) -> Path | None:
    """The step's latest run, or None when the step has not run."""
    link = step_dir(app, version, step) / "latest"
    return link.resolve() if link.is_symlink() and link.resolve().is_dir() else None


def provenance() -> dict[str, Any]:
    """The code's commit and the claude version (../eval/llm.py, which every model call records too)."""
    if str(SHARED) not in sys.path:
        sys.path.insert(0, str(SHARED))
    from exoapp import llmcalls  # noqa: PLC0415 - only a run needs it
    return dict(llmcalls.llm.provenance())


# The experiment plan a run follows: the documents that say what the app builder must do and what its files must hold.
# A run records the version of each, so that runs made under different plans can be told apart (../../../REQUIREMENTS.md
# §평가, the line on the experiments' principles, 6, @user 2026-11-26).
PLAN_DOCS = ("REQUIREMENTS.md", "experiments/shared/app_builder/README.md",
             "experiments/shared/state_schema/README.md", "experiments/shared/exoapp/README.md")
REPO = HERE.parents[2]  # the dataact repo, or the copy of one commit of it that casablanca.py deploys
PLAN_FILE = "PLAN.json"  # in a deployed copy, beside COMMIT: plan_at() of the commit it holds (casablanca.py deploy)


def _git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=True).stdout


def plan_at(commit: str) -> dict[str, Any]:
    """The plan as a commit of the repo holds it: its version, the last commit (at or before that one) that changed
    any plan document, with that commit's date; and each document's path, the commit that last changed it, and its
    sha256. Two runs follow the same plan exactly when their versions are the same and neither had uncommitted
    changes."""
    version, date = _git("log", "-1", "--format=%H %cI", commit, "--", *PLAN_DOCS).decode().split()
    docs = []
    for path in PLAN_DOCS:
        last = _git("log", "-1", "--format=%H", commit, "--", path).decode().strip()
        text = _git("show", f"{commit}:{path}")
        docs.append({"path": path, "last_changed": last, "sha256": hashlib.sha256(text).hexdigest(),
                     "uncommitted": False})
    return {"version": version, "date": date, "uncommitted": False, "docs": docs}


def plan() -> dict[str, Any] | None:
    """The plan this run follows. In casablanca's deployed copy, which has no git, the PLAN.json that deploy wrote
    (None for a copy deployed before there was one). In a checkout, each document as the working tree holds it: one
    with uncommitted changes is marked uncommitted, its sha256 is of the text the run reads, and the plan is marked
    uncommitted too."""
    if not (REPO / ".git").exists():  # a submodule's .git is a file
        deployed = REPO / PLAN_FILE
        return json.loads(deployed.read_text(encoding="utf-8")) if deployed.is_file() else None
    out = plan_at("HEAD")
    for doc in out["docs"]:
        doc["sha256"] = hashlib.sha256((REPO / doc["path"]).read_bytes()).hexdigest()
        doc["uncommitted"] = bool(_git("status", "--porcelain", "--", doc["path"]).strip())
    out["uncommitted"] = any(d["uncommitted"] for d in out["docs"])
    return out


def plan_label(record: dict[str, Any] | None) -> str:
    """A run's plan in a few characters: its version, and + when a plan document had uncommitted changes."""
    if not record:
        return "plan ?"
    return f"plan {record['version'][:8]}" + ("+" if record["uncommitted"] else "")


class Tee:
    """The console stream, with every write also going to run.log. Each write reaches the console at once: the steps
    run as `python3 -I`, which ignores PYTHONUNBUFFERED, so a console that is a pipe (casablanca.py's tmux job) would
    otherwise hold a phase's output until the process ends."""

    def __init__(self, stream: TextIO, log: TextIO):
        self.stream, self.log = stream, log

    def write(self, text: str) -> int:
        self.stream.write(text)
        self.stream.flush()
        self.log.write(text)
        return len(text)

    def flush(self) -> None:
        self.stream.flush()
        self.log.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stream, name)


class Run:
    """One run of one step. Open it with Run.open and close it with close() or a with block; a run left open is
    closed when the process exits."""

    def __init__(self, app: str, version: str, step: str, folder: Path, info: dict[str, Any], lock: TextIO):
        self.app, self.version, self.step, self.folder, self.info = app, version, step, folder, info
        self._lock, self._log, self._streams, self._closed = lock, None, None, False

    @classmethod
    def open(cls, app: str, version: str, step: str, command: str, argv: list[str] | None = None) -> Run:
        base = step_dir(app, version, step)
        base.mkdir(parents=True, exist_ok=True)
        lock = (base / ".lock").open("w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            raise SystemExit(f"{base}: another run of {step} is going on (it holds {base / '.lock'})") from None
        stamp = dt.datetime.now(KST).strftime("%Y%m%d-%H%M%S")
        folder, n = base / f"{stamp}-{command}", 2
        while folder.exists():
            folder, n = base / f"{stamp}-{command}-{n}", n + 1
        folder.mkdir()
        prev = latest(app, version, step)
        if prev is not None:
            for p in sorted(prev.iterdir()):
                if p.is_file() and not own(p.name):
                    shutil.copy2(p, folder / p.name)
        inputs = {s: (r.name if (r := latest(app, version, s)) else None) for s in STEPS if s != step}
        info = {"app": app, "version": version, "step": step, "command": command,
                "argv": list(sys.argv if argv is None else argv), "host": socket.gethostname(), "started": now(),
                "from": prev.name if prev else None, "inputs": inputs, **provenance(), "plan": plan()}
        run = cls(app, version, step, folder, info, lock)
        run._write_info()
        run._log = (folder / "run.log").open("a", encoding="utf-8", buffering=1)
        run._streams = (sys.stdout, sys.stderr)
        sys.stdout, sys.stderr = Tee(sys.stdout, run._log), Tee(sys.stderr, run._log)
        atexit.register(run.close, "ended without close")
        print(f"run {folder}", flush=True)
        return run

    def _write_info(self) -> None:
        tmp = self.folder / ".run.json.tmp"
        tmp.write_text(json.dumps(self.info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, self.folder / "run.json")

    def file(self, name: str) -> Path:
        return self.folder / name

    def close(self, status: str = "ok") -> None:
        """Record how the run ended, point the step's latest at it, and let the next run of the step start."""
        if self._closed:
            return
        self._closed = True
        self.info.update(ended=now(), status=status)
        self._write_info()
        if self._streams is not None:
            sys.stdout.flush()
            sys.stderr.flush()
            sys.stdout, sys.stderr = self._streams
        if self._log is not None:
            self._log.close()
        link, tmp = self.folder.parent / "latest", self.folder.parent / f".latest-{os.getpid()}"
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(self.folder.name)
        os.replace(tmp, link)
        fcntl.flock(self._lock, fcntl.LOCK_UN)
        self._lock.close()

    def __enter__(self) -> Run:
        return self

    def __exit__(self, kind: Any, value: Any, tb: Any) -> bool:
        if kind is None:
            status = "ok"
        elif issubclass(kind, SystemExit):
            status = "ok" if value.code in (None, 0) else f"exit: {value.code}"
        elif issubclass(kind, KeyboardInterrupt):
            status = "interrupted"
        else:
            status = f"failed: {kind.__name__}: {value}"
        self.close(status)
        return False


# ── the command ──────────────────────────────────────────────────────────────────────────────────────────────────
def app_of(app_json: str | Path) -> tuple[str, str]:
    raw = json.loads(Path(app_json).read_text(encoding="utf-8"))
    return raw["name"], raw["version"]


def show(app: str, version: str, only: str | None) -> None:
    for step in [only] if only else STEPS:
        base = step_dir(app, version, step)
        if not base.is_dir():
            continue
        cur = latest(app, version, step)
        for r in sorted(p for p in base.iterdir() if p.is_dir() and not p.is_symlink()):
            info = json.loads((r / "run.json").read_text(encoding="utf-8")) if (r / "run.json").exists() else {}
            mark = "*" if cur is not None and r.resolve() == cur else " "
            print(f"{mark} {step}/{r.name}  {info.get('status', 'not ended')}  {(info.get('commit') or '')[:8]}  "
                  f"{plan_label(info.get('plan'))}")


def add(app: str, version: str, step: str, source: str, name: str | None) -> Path:
    if source == "-":
        if not name:
            raise SystemExit("add - (stdin) needs --as NAME")
        text = sys.stdin.read()
    else:
        text, name = Path(source).read_text(encoding="utf-8"), name or Path(source).name
    with Run.open(app, version, step, "add") as run:
        target = run.file(name)
        target.write_text(text, encoding="utf-8")
        print(f"added {target} ({len(text.encode())} bytes)")
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("app_json")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("show")
    s.add_argument("step", nargs="?", choices=STEPS)
    s = sub.add_parser("add")
    s.add_argument("step", choices=STEPS)
    s.add_argument("file")
    s.add_argument("--as", dest="name")
    a = ap.parse_args(argv)
    app, version = app_of(a.app_json)
    if a.command == "show":
        show(app, version, a.step)
    else:
        add(app, version, a.step, a.file, a.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
