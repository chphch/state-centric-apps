"""Tasks.org's API condition (../README.md §조건 1) at the half-way release 8.7.1: the original app is an Android app on the
user's phone, so an instance of the pool is an emulator (apps/tasksorg/tasksorg_env.py) holding the release's APK, with
the bridge program next to it that does what another program on the phone does with the app (a ContentResolver query on
Astrid2TaskProvider, a Tasker FIRE_SETTING broadcast, the Gmail AUTO_SEND intent). Run it on casablanca. pools.py's
pool_for("tasksorg", "8.7.1") returns it. The pool is the other pools' (pools.py docstring) with these differences:

  - the state is the app's SQLite file, and the mirror is a PostgreSQL 16 database of tables with its tables' names and
    columns (tasksorg_env.py): the pool's own stack, <KEY>-db, holds the TEMPLATE (condition 2's start rows, the same rows
    as condition 2 starts from, made by scripts/initial_state.py pool-template) and one scratch database per instance;
  - reset: the app is stopped, its SQLite file and settings file are replaced by the template's (built once from the
    template database, kept next to the pool's secrets), and the app starts at the first call. The device clock is set to
    the runs' moment at the audit, and then runs: Android has no preload to stop it (README, §Time), which results.md
    records as a difference from the other pools;
  - settle: the app's rows are the same twice in a row, then the SQLite file is written into the instance's scratch
    database, so capture.capture reads the end state from it as it does for the other apps (its table hashes against the
    template's);
  - the bridge answers on the host's loopback at BRIDGE_PORT_0 + slot, with no credential (a program on the phone needs
    none), and an instance's base_url is that address.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import threading
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pools  # noqa: E402

sys.path.insert(0, str(pools.APPS / "tasksorg"))
import tasksorg_env as E  # noqa: E402


class PoolRelease:
    """What tasksorg_env's mirror functions use of a release, under the pool's key, port and secrets folder."""

    def __init__(self, tag: str, key: str, db_port: int, secrets: str):
        self.tag, self.key, self.db_port, self.secrets = tag, key, db_port, secrets


class TasksorgPool(pools.Pool):
    KEY, DB_PORT = "sstso871", 55530
    SECRETS = "~/.cache/ss-tasksorg-8.7.1"
    POOL_SLOT0 = 10  # the pool's emulators are slots 10 and up (the port's twin runs use 0-9)
    MAX_INSTANCES = 28
    TEMPLATES = f"{E.ROOT}/pool-templates"
    CANARY = "/query_tags"

    def __init__(self, release: str):
        if release != "8.7.1":
            raise SystemExit(f"pools.py: the API condition uses Tasks.org's half-way release 8.7.1, not {release}")
        self.E = E
        self.base_release = E.release(release)
        self.env = PoolRelease(release, self.KEY, self.DB_PORT, self.SECRETS)
        self.prefix, self.base_schema, self.owner = "tasksorg", "public", E.OWNER
        self.lock = threading.Lock()

    # ── instances ─────────────────────────────────────────────────────────────────────────────────────────────
    def slot(self, i: int) -> int:
        return self.POOL_SLOT0 + i

    def instance(self, i: int) -> dict[str, Any]:
        slot = self.slot(i)
        port = E.bridge_port(slot)
        return {"i": i, "name": f"{self.KEY}-p{i}", "db": f"sspool{i}", "port": port, "slot": slot,
                "base_url": f"http://127.0.0.1:{port}"}

    def check_size(self, n: int) -> None:
        if not 1 <= n <= self.MAX_INSTANCES:
            raise SystemExit(f"pools.py: a Tasks.org pool has 1 to {self.MAX_INSTANCES} instances (its emulators), not {n}")

    # ── the stack ─────────────────────────────────────────────────────────────────────────────────────────────
    def stack_up(self) -> None:
        """The pool's PostgreSQL with the mirror database `tasksorg` (the fresh install's rows) in it."""
        E.mirror_stack(self.env)

    def snapshot(self, name: str) -> None:
        self.psql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        self.psql(f"CREATE DATABASE {name} TEMPLATE {E.DATABASE} OWNER {self.owner}")

    def stack_down(self) -> None:
        for i in range(self.MAX_INSTANCES):
            E.emu_down(self.slot(i))
        self.E.ssh(f"docker rm -f {self.KEY}-db >/dev/null 2>&1 || true")

    # ── the template as the app's files ───────────────────────────────────────────────────────────────────────
    def template_file(self, template: str) -> str:
        """The SQLite file of the template database (the app's tables holding its rows), made once and kept; a change
        of the template's rows (its table hashes) makes it again."""
        tables = E.sqlite_tables(f"{E.fresh_dir(self.env.tag)}/database")
        rows = E.pg_rows(self.env, template, tables)
        digest = hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()[:16]
        path = f"{self.TEMPLATES}/{template}-{digest}.sqlite"
        with self.lock:
            if E.ssh(f"test -f {path} && echo yes || echo no").strip() != "yes":
                E.sh(f"mkdir -p {self.TEMPLATES}")
                E.sqlite_from_rows(self.env.tag, rows, path)
        return path

    # ── up, reset, audit, settle, down ────────────────────────────────────────────────────────────────────────
    def _make_db(self, inst: dict[str, Any], template: str) -> None:
        self.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
        self.psql(f"CREATE DATABASE {inst['db']} TEMPLATE {template} OWNER {self.owner}")

    def up(self, n: int, template: str, now: dt.datetime, first: int = 0) -> list[dict[str, Any]]:
        """Instances first..n-1: each an emulator booted, the release and the bridge installed, the template's files
        in, the clock set; started at once (booting is the wait)."""
        self.check_size(n)
        path = self.template_file(template)
        instances = [self.instance(i) for i in range(first, n)]
        errors: list[str] = []

        def start(inst: dict[str, Any]) -> None:
            try:
                self._make_db(inst, template)
                E.emu_up(self.env.tag, inst["slot"])
                self._load(inst, path)
                self.audit(inst, {}, now)
                print(f"[pool] {inst['name']}: emulator {E.serial(inst['slot'])}, bridge {inst['base_url']}", flush=True)
            except BaseException as e:  # noqa: BLE001 - reported once, below
                errors.append(f"{inst['name']}: {e}")

        threads = [threading.Thread(target=start, args=(inst,)) for inst in instances]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if errors:
            raise SystemExit("pool_tasksorg.py: " + "; ".join(errors))
        for inst in instances:
            inst["template_file"] = path
        return instances

    def _load(self, inst: dict[str, Any], path: str) -> None:
        E.push_files(inst["slot"], path, f"{E.fresh_dir(self.env.tag)}/org.tasks_preferences.xml")

    def reset(self, inst: dict[str, Any], template: str, lock: Any) -> None:
        """The app's files made again from the template's (the app stopped; nothing of the previous run stays: its
        SQLite file, its settings, its notifications' state in the file)."""
        with self.copy_lock_of(inst, lock):
            self._make_db(inst, inst.get("template") or template)
        self._load(inst, inst.get("template_file") or self.template_file(template))

    def headers(self, db: str) -> dict[str, str]:
        return {}  # a program on the phone calls the app with no credential

    def audit(self, inst: dict[str, Any], headers: dict[str, str], now: dt.datetime) -> None:
        """The device's clock at the runs' moment, the bridge answering, and the app's rows the template's. An instance
        that fails has the clock set and the files loaded again, then must pass."""
        for attempt in (1, 2):
            E.set_clock(inst["slot"], now)
            problem = self._audit_once(inst, now)
            if problem is None:
                return
            if attempt == 2:
                raise pools.AuditFailed(f"{inst['name']}: {problem}")
            print(f"[pool] {inst['name']}: {problem}; starting it again", flush=True)
            if "no answer" in problem:
                E.emu_up(self.env.tag, inst["slot"])
            if inst.get("template_file"):
                self._load(inst, inst["template_file"])

    def _audit_once(self, inst: dict[str, Any], now: dt.datetime) -> str | None:
        got = E.adb_shell(inst["slot"], "date +%s", check=False).strip()
        try:
            read = int(got)
        except ValueError:
            return f"no answer to the device's date ({got!r})"
        if abs(read - now.timestamp()) > 120:
            return f"the device's clock reads {read}, not the runs' moment {now.isoformat()} ({now.timestamp():.0f})"
        out = E.ssh(["curl", "-s", "-m", "30", "-X", "POST", "-d", "{}", inst["base_url"] + self.CANARY], check=False)
        if '"columns"' not in out:
            return f"no answer from the bridge to {self.CANARY}: {out[:100]!r}"
        return None

    def settle(self, inst: dict[str, Any], quiet: float = 1.5, minimum: float = 3.0, limit: float = 45.0) -> None:
        """The app is quiet when its rows are the same twice, `quiet` seconds apart (the JobIntentService behind a
        Tasker broadcast, an activity's save, have ended); then its rows go into the instance's scratch database."""
        def fingerprint() -> str:
            local = f"{E.ROOT}/tmp/pool-s{inst['slot']}.db"
            E.pull(inst["slot"], local)
            tables = E.sqlite_tables(local)
            return hashlib.sha256(json.dumps(E.sqlite_rows(local, tables), default=str, sort_keys=True).encode()).hexdigest()

        time.sleep(minimum)  # the app's own job after a call (a Tasker broadcast's JobIntentService) takes about a second
        E.quiesce(inst["slot"])
        deadline, last, timed_out = time.monotonic() + limit, fingerprint(), True
        while time.monotonic() < deadline:
            time.sleep(quiet)
            now = fingerprint()
            if now == last:
                timed_out = False
                break
            last = now
        E.dump(self.env, inst["slot"], inst["db"])
        if timed_out:
            raise RuntimeError(f"pools.py: {inst['name']}'s app kept changing its rows for {limit:.0f} s")

    def down(self, instances: list[dict[str, Any]], template: str | None = None) -> None:
        for inst in instances:
            E.emu_down(inst["slot"])
            try:
                self.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
            except SystemExit:
                pass
        print(f"[pool] removed {len(instances)} instance(s)")
