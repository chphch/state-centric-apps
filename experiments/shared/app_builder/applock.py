"""One lock per original app (README.md §실행 환경과 산출물): the app a port's steps run against serves one database at
a time and is started and stopped as a whole, so two runs that use it at once spoil each other — a twin run's start()
points the app at its copy while step 1's write run reads another, and `deploy.py down` stops it under both. Every
user takes the lock of the app's environment, named for the resource and not for the caller: the original app's
PostgreSQL server port (deploy.App.db_port, the port in runtime_tester.Cluster's conninfo), so two app.json files that
name the same environment (a confirmation copy of an app) share it.

    with holding(key_for_port(55434), purpose="step 1 writes wger 2.0"):
        ...

Who takes it: deploy.App.env_up (starting the environment) and deploy.down (stopping it), api_writes.original_app for
its whole run, and runtime_tester.run_twin from its copies to its end.

- A file lock (fcntl.flock) under LOCKS on the host that drives the app (casablanca, where every step runs). The
  kernel frees it when the holding process ends, however it ends, so a dead holder never keeps the app.
- The holder (pid, host, what it is doing, since when) is written into the lock file, for the message of whoever
  waits; the next holder writes its own.
- Re-entrant within a process and for the processes it starts: a held key goes into the environment variable HELD,
  so a holder that calls deploy.py, or a holder's nested call, does not wait for itself.
- The wait is bounded (WAIT seconds, APP_BUILDER_LOCK_WAIT overrides it) and prints who holds the app every few
  minutes; past it, it stops with the holder named instead of going on without the lock.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import Iterator

LOCKS = Path(os.environ.get("APP_BUILDER_LOCKS", "~/.cache/app-builder/locks")).expanduser()
HELD = "APP_BUILDER_HELD_LOCKS"
WAIT = float(os.environ.get("APP_BUILDER_LOCK_WAIT", 2 * 3600))
SAY_EVERY = 300.0


def key_for_port(port: int | str) -> str:
    return f"original-app-{int(port)}"


def key_for_dsn(dsn: str) -> str:
    """The key of the app whose PostgreSQL server a conninfo string or URI names (5432 when it names no port)."""
    from psycopg.conninfo import conninfo_to_dict  # noqa: PLC0415 - only where a cluster is reached at all
    return key_for_port(conninfo_to_dict(dsn).get("port") or 5432)


def held() -> set[str]:
    return {k for k in os.environ.get(HELD, "").split(",") if k}


def _holder(fd: int) -> str:
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        info = json.loads(os.read(fd, 4096).decode() or "{}")
    except (OSError, ValueError):
        return "an unknown holder"
    return (f"pid {info.get('pid')} on {info.get('host')} ({info.get('purpose')}, since {info.get('since')})"
            if info else "an unknown holder")


@contextlib.contextmanager
def holding(key: str, *, purpose: str, wait: float | None = None, poll: float = 2.0) -> Iterator[None]:
    """Hold the lock `key` for the block; see the module's docstring."""
    if key in held():
        yield
        return
    wait = WAIT if wait is None else wait
    LOCKS.mkdir(parents=True, exist_ok=True)
    path = LOCKS / f"{key}.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        start = last_said = time.monotonic()
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                now = time.monotonic()
                if now - start > wait:
                    raise SystemExit(f"{key}: {_holder(fd)} has held the original app for longer than this run "
                                     f"waits ({wait:.0f} s); wait for it to end, or stop it, and run again") from None
                if now - last_said > SAY_EVERY:
                    print(f"{key}: waiting for {_holder(fd)}", file=sys.stderr, flush=True)
                    last_said = now
                time.sleep(poll)
        info = {"pid": os.getpid(), "host": socket.gethostname(), "purpose": purpose,
                "since": time.strftime("%Y-%m-%d %H:%M:%S"), "argv": sys.argv[:6]}
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, json.dumps(info).encode())
        before = os.environ.get(HELD)
        os.environ[HELD] = ",".join(sorted(held() | {key}))
        try:
            yield
        finally:
            if before is None:
                os.environ.pop(HELD, None)
            else:
                os.environ[HELD] = before
            os.ftruncate(fd, 0)
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
