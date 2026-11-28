"""What both runners (state_runner.py, api_runner.py) share: the run's prompt, the deployed code's folder, a free
loopback port, hashes, and the lock that keeps copies of a start database one at a time. Standard library only."""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import socket
import sys
from pathlib import Path
from typing import Any


class copy_lock:
    """One copy of a start database at a time across the runs' processes: PostgreSQL refuses CREATE DATABASE ...
    TEMPLATE while another session is on the template, and another copy's session is one."""

    def __init__(self, folder: Path):
        self.path = Path(folder) / ".copy.lock"

    def __enter__(self):
        self.f = open(self.path, "a")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "prompts"))
import prompt_check  # noqa: E402

MODEL = "google/gemma-4-31B-it"
NAME = "Jordan Lee"  # the one person of an app's facts table, when the request names none (as extended_app_success)

# Runs at a time per GPU (one serve job is one GPU), for all runners together: the concurrency pilot's choice
# (pilot.py, 2026-11-27: one B200 serving Gemma-4 31B with MAX_SEQS=32, half state-centric runs on the Firefly III port
# and half API runs on the wger 2.0 pool, 112 runs). Throughput in steady state (runs at a time x 3600 / mean run time)
# rose at every level tried: 418, 549, 615 and 750 runs per GPU-hour at 8, 12, 16 and 24 runs at a time, with no
# preemption at any level and the KV cache at most 37% full at 24, where a model call took 13 s on average (7 s at 8).
# 24 is the highest level measured, not a measured peak: a later pilot may raise it. b200_serve_job.sh's MAX_SEQS
# (32) leaves room above it, as runs spread over the endpoints by a hash of their id (pooled_model.py), not evenly.
RUNS_PER_GPU = 24


def default_workers(state: Path) -> int:
    """A runner's runs at a time when --workers is not given: RUNS_PER_GPU for each healthy endpoint in endpoints.py's
    state folder (as if one, when none is healthy yet). That is the runner alone over the serve jobs; runners that
    share them split it (pilot.py gives each half)."""
    import pooled_model  # noqa: PLC0415 - beside this file
    return RUNS_PER_GPU * max(1, len(pooled_model.read_endpoints(Path(state) / "endpoints.json")))


def code_dir() -> Path:
    """The deployed copy these files run from (casa.py's folder): what the sandbox mounts at /code."""
    return HERE.parents[2]


def commit() -> str | None:
    f = code_dir() / "COMMIT"
    return f.read_text().strip() if f.exists() else None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def today_text(now: dt.datetime, zone_text: str) -> str:
    """A moment as the prompts give it: "Thursday, May 18, 2023, 12:00 PM (Central European time)"."""
    return now.strftime("%A, %B %-d, %Y, %-I:%M %p") + f" ({zone_text})"


def prompt(template: Path, request: dict[str, Any], *, app: str, app_title: str, zone_text: str,
           interface_usage: str = "") -> str:
    """The run's prompt: the condition's template (../prompts/) rendered with the request, its moment and the app."""
    now = dt.datetime.fromisoformat(request["now"])
    return prompt_check.render(Path(template).read_text(encoding="utf-8"), {
        "name": request.get("name") or NAME, "today": today_text(now, zone_text), "instruction": request["request"],
        "app": app, "app_title": app_title, "zone_text": zone_text, "interface_usage": interface_usage})
