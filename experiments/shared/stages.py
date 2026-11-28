"""An experiment's stages in order, so that its README stays at the level of the paper: README.md says what must
hold, and run.py, built on this module, says how it runs (../../REQUIREMENTS.md §평가, the line on experiment files).

Each experiment folder's run.py lists its stages and calls main(). A stage names the host it runs on, the commands
it runs from the experiment folder, the files it reads and writes, and whether it calls an LLM. A re-run of an LLM
stage gives different output, so the reported numbers are reproduced from that stage's frozen output (repro-check),
not by running it again.

    python3 run.py                  # the stages in order, with their host and whether they call an LLM
    python3 run.py show STAGE       # its commands, what it reads and writes, and its notes
    python3 run.py run STAGE        # run it here when this machine is its host; otherwise print what to run where
    python3 run.py repro-check      # recompute the reported numbers from frozen files and compare them

Set EXOAPP_HOST (macmini, casablanca or b200) where the hostname does not tell. Standard library only.
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

HOSTS = ("macmini", "casablanca", "b200")


@dataclass(frozen=True)
class Stage:
    name: str
    host: str
    cmds: tuple[str, ...]
    reads: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()
    llm: bool = False
    notes: str = ""

    def __post_init__(self) -> None:
        if self.host not in HOSTS:
            raise ValueError(f"stage {self.name}: host must be one of {HOSTS}, not {self.host!r}")
        if not self.cmds:
            raise ValueError(f"stage {self.name}: no commands")


def here() -> str:
    """This machine among HOSTS: EXOAPP_HOST when set, else read from the hostname (the macmini's has 'macmini')."""
    named = os.environ.get("EXOAPP_HOST")
    if named:
        return named
    host = socket.gethostname().lower()
    for name in HOSTS:
        if name in host:
            return name
    return host


def describe(stage: Stage) -> str:
    lines = [f"{stage.name} — on {stage.host}"
             + (" — calls an LLM, so a re-run gives different output" if stage.llm else "")]
    lines += ["commands (from the experiment folder):"] + [f"  {c}" for c in stage.cmds]
    if stage.reads:
        lines += ["reads:"] + [f"  {r}" for r in stage.reads]
    if stage.writes:
        lines += ["writes:"] + [f"  {w}" for w in stage.writes]
    if stage.notes:
        lines += ["notes:", f"  {stage.notes}"]
    return "\n".join(lines)


def main(stages: Sequence[Stage], folder: Path, repro: Callable[[], bool] | None = None) -> None:
    names = [s.name for s in stages]
    if len(set(names)) != len(names):
        raise SystemExit("two stages share a name")
    doc = (sys.modules["__main__"].__doc__ or "").strip()
    parser = argparse.ArgumentParser(description=doc.splitlines()[0] if doc else None)
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("list", help="the stages in order (the default)")
    sub.add_parser("show", help="one stage in full").add_argument("stage", choices=names)
    sub.add_parser("run", help="run one stage").add_argument("stage", choices=names)
    sub.add_parser("repro-check", help="recompute the reported numbers from frozen files")
    args = parser.parse_args()
    by_name = {s.name: s for s in stages}

    if args.cmd in (None, "list"):
        for i, s in enumerate(stages, 1):
            print(f"{i:2d}. {s.name:<28} {s.host:<11}{'LLM' if s.llm else ''}")
        return
    if args.cmd == "show":
        print(describe(by_name[args.stage]))
        return
    if args.cmd == "run":
        stage = by_name[args.stage]
        if here() != stage.host:
            print(f"{stage.name} runs on {stage.host}, not here ({here()}); there, from {folder}:")
            for c in stage.cmds:
                print(f"  {c}")
            return
        if stage.llm:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import check_llm_calls
            found = check_llm_calls.problems()
            if found:
                raise SystemExit("claude commands that do not name their model and effort:\n" + "\n".join(found))
        for c in stage.cmds:
            print(f"+ {c}", flush=True)
            subprocess.run(c, shell=True, cwd=folder, check=True)
        return
    if repro is None:
        raise SystemExit("this experiment has no repro-check")
    sys.exit(0 if repro() else 1)
