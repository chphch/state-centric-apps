"""The API condition's instances (../README.md §조건 1): warm copies of the original app at the half-way release,
each over its own database, so every run starts from a fresh copy of the condition's start database without paying
the app's whole start-up. Run it on casablanca. Standard library and psycopg (casablanca's python3).

A pool has its own stack of the release (its own PostgreSQL 16, network and secrets), made by the app's environment
code (apps/<app>/<app>_env.py) under another key and other ports, from the release's own images, so the port's runs of
the same release, which bring their environment up and down, never take the pool's down with them. An instance is the
app over one database of that PostgreSQL, and whatever else the app keeps state in is the instance's own too:
  - up: the database is a copy of the template (the start database with the initial state), and the app serves it
    with its clock standing still at the runs' moment, as the database's own clock does (the stack's PostgreSQL has
    libfaketime, which reads the moment from the stack's clock volume: apps/pg_clock.py, and Immich's database image),
    so what the database stamps (a column's DEFAULT now(), an app statement's NOW() or CURRENT_TIMESTAMP) is that
    moment too; down lets the database's clock run again;
  - reset, before every run: the database is made again from the template (under the lock the runner passes, as
    PostgreSQL copies a database only while nobody is on it), and what the app keeps outside the database is made as
    the template's again;
  - audit, before an instance is leased: the instance's database reads the runs' moment (SELECT now() and
    clock_timestamp()), the API answers the person with the template's credential, and what the app keeps outside the
    database is as reset left it; an instance that fails has the clock set again and is started again, then must pass;
  - settle, after the run and before its end state is read: the app has done what it does after the run's calls (its
    background jobs, its queued writes), as each environment's adapter waits for it in a twin run.
The credential is read from the database the instance serves, so a template made elsewhere (the environment's own
stack, restored here) keeps working.

The apps:
  wger 2.0 (Django REST framework, a token): one container per instance, started once; reset clears its file cache
    and makes its media files (MEDIA_ROOT, a volume per instance) as the template's media volume holds them
    (<KEY>-media-<template>, which initial_state.py pool-media makes: the exercise images the start rows name); the
    audit also compares the container's file system with what it held after its start, and the media files with
    the template's.
  Immich v1.105.1 (NestJS under /api, an API key as x-api-key): per instance, the app with its job worker inside
    (immich_env), its own Redis and its own upload library; the stack adds the release's machine-learning service on
    the pool's network, which smart search asks to turn a text into an embedding (../README.md §정할 것 3). A template
    is a database of the pool's PostgreSQL and the volume <KEY>-lib-<template> with its upload library (snapshot makes
    both). Reset starts the app again (its connections are to the dropped database), with its library and Redis made
    again: Redis emptied, the media and machine-learning queues paused before the worker starts and again once it has
    started (immich_env.PAUSED_QUEUES; the pause is a field of a queue's meta hash, which BullMQ's own pause writes,
    so no admin login is needed and no session row lands in the run's database). The audit also checks the library
    against the template's and that the queues are paused. settle waits for the other queues to be empty.
  ListenBrainz v-2022-03-16.0 (Flask, a token): per instance, the web app and the listen writer, its own Redis, and
    its own virtual host on the stack's RabbitMQ; the release reads the host from its config only, so the instances
    run with the image's config.py and one line appended that reads LB_RABBITMQ_VHOST (a copy kept in the pool's
    secrets folder, mounted read-only). The template takes no connections while the pool is up: a copy fails while
    any session is on the template, and TimescaleDB's scheduler opens one on every database that accepts connections
    once its workers are on (they are off here). settle waits until the writer has stored every queued listen, then
    runs the release's hourly listen-metadata job, as adapter.py's settle does. The release keeps each user's "playing
    now" in Redis, which a database copy does not carry: up takes the rows of the state-centric start's table that
    holds them (STATE_ROWS, which the driver reads from condition 2's start), and each start of an instance writes the
    ones still playing at the runs' moment into the instance's Redis through the release's own code
    (RedisListenStore.put_playing_now, so the key and value are the release's format, adapter.py's extra_rows reads
    it). Their expiry stands at the moment as the app's clock does: Redis counts the time left on the real clock, which
    goes on during a run while the app's stands still, so the key is given the time it has left at the moment plus
    RUN_ALLOWANCE, longer than any run, and the app shows it for the whole run. The audit reads each through the API.
    A run's end state holds the instance's Redis as the port's table playing_now, next to the rows the start wrote
    (extra_tables, capture.write_extra), so a check that reads that table reads condition 1's end state too.

  Joplin v1.4.10 (the Data REST API of `joplin server start`, a token): a device app with no server and no database
    server; its state is a SQLite profile, and the stack's PostgreSQL holds the mirror of it (apps/joplin/mirror.py,
    joplin_env.py: the original app's database of the port). An instance is one container (the release's server behind
    a forwarder that turns the person's `Authorization: Token` header into the `token` query parameter the release
    takes) over its own profile folder. up and reset make the instance's database a copy of the template and push its
    rows into a new profile; the app's clock stands still at the runs' moment (libfaketime; nothing in the mirror's
    PostgreSQL stamps a time, so the database's clock is left running). settle writes the profile's SQLite rows into the
    instance's database (mirror.py pull), so the run's end state is read from it as for every other app, and the audit
    compares the app's clock, the canary read, the command-line route's answer and the profile's resources folder
    (empty at a start). The attachments' files are not in the database (mirror.py header): they are not part of the end
    state. The terminal app's command line is the API agent's second route (../README.md §조건 1): the forwarder in the
    instance's container runs a command of the description's rows in that container, over the instance's profile with the
    app's clock standing still, for the person's token (apps/joplin/images/proxy.js; the commands are those of
    ../inputs/joplin/api_operations.v1.4.10.jsonl's function rows), so the agent's code reaches the command line the way
    it reaches the REST API, over HTTP on this machine's loopback, and nothing else of the container or the host.

    pool = pool_for("wger", "2.0")
    pool.stack_up()                          the pool's own stack, with the person and their credential
    pool.snapshot(name)                      a template from the stack's served app (tests)
    instances = pool.up(n, template, now)    n warm instances
    pool.reset(instance, template, lock); pool.audit(instance, headers, now); pool.settle(instance)
    pool.headers(db)                         the HTTP headers a request of the person carries (read from db)
    pool.down(instances, template); pool.stack_down()
"""
from __future__ import annotations

import base64
import dataclasses
import datetime as dt
import hashlib
import importlib.util
import json
import re
import shlex
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1] / "shared"
APPS = SHARED / "app_builder" / "apps"
sys.path.insert(0, str(APPS))
import pg_clock as PG_CLOCK  # noqa: E402 - apps/pg_clock.py: the stack's PostgreSQL clock (Immich's has the same file)
SETTLE_TIMEOUT = 300  # seconds an app may take to finish what a run's calls queued
# An instance's containers resolve no name outside the pool's network (Docker's own resolver still gives the stack's
# containers): none of the three releases calls, from its API, a service the requests' outside parts need (each one's
# handling is scripts/outside.py's), so every call the app makes out fails closed instead of reaching the internet
# (../README.md §정할 것 3; ../../../REQUIREMENTS.md §평가, the run environment line): wger's and Immich's mail,
# Immich's version check. ListenBrainz's lookup of a playlist's recordings in labs.api.listenbrainz.org is answered
# inside the instance's own network, from the instance's catalogue rows (lb_labs_shim.py). A call to a literal address
# is not stopped by this; none of the three makes one.
FAIL_CLOSED = "--dns 127.0.0.1"


class AuditFailed(RuntimeError):
    pass


def pool_release(base: Any, members: dict[str, Any], **fields: Any) -> Any:
    """The environment's release `base` under the pool's key and ports: its own PostgreSQL port and secrets folder,
    and `members` in place of the release's (an image's name carries the environment's key, so the pool names the
    release's own images)."""
    ns: dict[str, Any] = {"__annotations__": {"pool_db_port": int, "pool_secrets": str}, "pool_db_port": 0,
                          "pool_secrets": "", "db_port": property(lambda self: self.pool_db_port),
                          "secrets": property(lambda self: self.pool_secrets), **members}
    cls = dataclasses.dataclass(frozen=True)(type("PoolRelease", (type(base),), ns))
    values = {f.name: getattr(base, f.name) for f in dataclasses.fields(base)}
    values.update(fields)
    return cls(**values)


class Pool:
    """What the pools share: their stack's PostgreSQL, the instances' names and ports, the canary read, the audit."""

    KEY, APP_PORT, DB_PORT, FIRST_PORT, MAX_INSTANCES = "", 0, 0, 0, 90
    # instances 0-29 are on FIRST_PORT + i, 30-89 on MORE_PORT + i - 30 (the first block sits between the pools' other
    # ports, so the rest has a block of its own)
    BLOCK, MORE_PORT = 30, 0
    SECRETS = CANARY = CANARY_OK = ""
    E: Any  # the app's environment module
    env: Any  # its release under the pool's key, ports and secrets
    prefix = base_schema = owner = ""

    def sh(self, script: str, timeout: int = 1800) -> str:
        return self.E.ssh(["bash", "-s"], stdin="set -euo pipefail\n" + script, timeout=timeout)

    def psql(self, sql: str, db: str = "postgres") -> str:
        return self.E.ssh(["docker", "exec", f"{self.KEY}-db", "psql", "-U", "postgres", "-d", db, "-v",
                           "ON_ERROR_STOP=1", "-qtAc", sql]).strip()

    def cluster(self) -> Any:
        sys.path.insert(0, str(SHARED / "app_builder"))
        import runtime_tester as RT  # noqa: PLC0415
        password = self.E.ssh(f"cat {self.SECRETS}/pg_password").strip()
        return RT.Cluster(f"host=127.0.0.1 port={self.DB_PORT} user=postgres password={password} dbname=postgres")

    def instance(self, i: int) -> dict[str, Any]:
        port = self.FIRST_PORT + i if i < self.BLOCK else self.MORE_PORT + i - self.BLOCK
        return {"i": i, "name": f"{self.KEY}-p{i}", "db": f"sspool{i}", "port": port,
                "base_url": f"http://127.0.0.1:{port}"}

    # ── template copies: a reset copies its instance's own one, so resets wait on as many copy locks ─────────────
    def template_copy(self, template: str, j: int) -> str:
        return f"{template}_t{j}"

    @staticmethod
    def source(template: str) -> str:
        """The template a template copy (template_copy) was made from, or `template` itself: a copy has its rows, so
        it shares the files kept beside them (wger's media volume, Immich's library volume)."""
        m = re.fullmatch(r"(.+)_t\d+", template)
        return m.group(1) if m else template

    def make_template_copy(self, template: str, j: int, lock: Any) -> str:
        """Copy j of `template` (made under the condition's copy lock, as every copy of the template is), taking no
        connections once made: the same rows, which the caller checks by their table hashes before using it."""
        name = self.template_copy(template, j)
        if self.psql(f"SELECT count(*) FROM pg_database WHERE datname = '{name}'") != "1":
            with lock:
                self.psql(f"CREATE DATABASE {name} TEMPLATE {template} OWNER {self.owner}")
        return name

    def close_template_copy(self, name: str) -> None:
        self.psql(f"ALTER DATABASE {name} ALLOW_CONNECTIONS false")

    @staticmethod
    def copy_lock_of(inst: dict[str, Any], lock: Any) -> Any:
        """The lock a reset copies under: its instance's template copy's own (a file beside the condition's lock),
        or the condition's lock when the instance copies the template itself."""
        own = inst.get("template")
        if not own:
            return lock
        folder = Path(lock.path).parent / ".templates" / own
        folder.mkdir(parents=True, exist_ok=True)
        return type(lock)(folder)

    def check_size(self, n: int) -> None:
        if not 1 <= n <= self.MAX_INSTANCES:
            raise SystemExit(f"pools.py: a pool has 1 to {self.MAX_INSTANCES} instances (their ports), not {n}")

    def _make_db(self, inst: dict[str, Any], template: str) -> None:
        self.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
        self.psql(f"CREATE DATABASE {inst['db']} TEMPLATE {template} OWNER {self.owner}")

    MAX_CONNECTIONS = 1000

    def more_connections(self, restart: str) -> None:
        """The stack's PostgreSQL takes MAX_CONNECTIONS (its default is 100): an Immich or ListenBrainz instance holds
        several pooled connections (two TypeORM pools in one Immich process; ListenBrainz's SQLAlchemy engines in its
        app, its writer and the metadata job), so a full pool would pass 100, and a refused connection reaches the
        agent as the app's 500. The setting needs a restart; `restart` is the stack's containers to start again
        after it (its own app, which connected to the old server)."""
        if self.psql("SHOW max_connections") == str(self.MAX_CONNECTIONS):
            return
        self.psql(f"ALTER SYSTEM SET max_connections = {self.MAX_CONNECTIONS}")
        self.sh(f"""docker restart {self.KEY}-db >/dev/null
timeout 120 bash -c 'until docker exec {self.KEY}-db pg_isready -q -U postgres; do sleep 1; done'
sleep 2
docker restart {restart} >/dev/null
""")
        got = self.psql("SHOW max_connections")
        if got != str(self.MAX_CONNECTIONS):
            raise SystemExit(f"pools.py: {self.KEY}-db takes {got} connections, not {self.MAX_CONNECTIONS}")

    def _canary(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        """A read of the person's through the API (the headers on stdin, not in a command line)."""
        code = ("import json,sys,urllib.request\n"
                f"req = urllib.request.Request({inst['base_url'] + self.CANARY!r}, headers=json.load(sys.stdin))\n"
                "try:\n    r = urllib.request.urlopen(req, timeout=60); d = json.load(r)\n"
                f"    print('ok' if ({self.CANARY_OK}) else 'unexpected ' + json.dumps(d)[:200])\n"
                "except Exception as e:\n    print('error', type(e).__name__, str(e)[:200])\n")
        answer = self.E.ssh(["python3", "-c", code], stdin=json.dumps(headers)).strip()
        return None if answer == "ok" else f"the canary read answered {answer!r}"

    def audit(self, inst: dict[str, Any], headers: dict[str, str], now: dt.datetime) -> None:
        """The database's clock, the canary read and what the app keeps outside its database; an instance that fails
        any has the clock set again and is started again, then must pass."""
        for attempt in (1, 2):
            problem = self._clock_problem(inst, now) or self._audit_once(inst, headers)
            if problem is None:
                return
            if attempt == 2:
                raise AuditFailed(f"{inst['name']}: {problem}")
            print(f"[pool] {inst['name']}: {problem}; starting it again", flush=True)
            self.set_db_clock(now)
            self._start(inst, now)

    def set_db_clock(self, now: dt.datetime | None) -> None:
        """Stop the stack's PostgreSQL at `now`, every database of it, or with None let it run again
        (apps/pg_clock.py; Immich's app reads the same file, so its clock stops with it)."""
        self.sh(PG_CLOCK.set_script(self.KEY, now))

    def _clock_problem(self, inst: dict[str, Any], now: dt.datetime) -> str | None:
        """Whether the instance's database reads the runs' moment, now() and clock_timestamp() both."""
        got = self.psql("SELECT extract(epoch FROM now())::numeric(20, 3) || ' ' || "
                        "extract(epoch FROM clock_timestamp())::numeric(20, 3)", db=inst["db"])
        want = now.timestamp()
        try:
            read = [float(x) for x in got.split()]
        except ValueError:
            read = []
        if len(read) != 2 or any(abs(x - want) > 1 for x in read):
            return f"its database's clock reads {got!r}, not the runs' moment {now.isoformat()} ({want:.0f})"
        return None

    def _audit_once(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        raise NotImplementedError

    def _start(self, inst: dict[str, Any], now: dt.datetime) -> None:
        raise NotImplementedError

    def settle(self, inst: dict[str, Any]) -> None:
        """Nothing to wait for: the app answers a write once it is stored."""

    def extra_tables(self, inst: dict[str, Any], now: dt.datetime) -> dict[str, dict[str, Any]]:
        """What the app keeps outside its database, as tables of the port, for the end state (capture.write_extra):
        {name: {"columns": [[column, PostgreSQL type]], "key": [column], "start": [row], "end": [row]}}, the rows the
        instance's start put there and the rows there now. Nothing for an app that keeps everything in its database."""
        return {}

    def _wait(self, what: str, done: Any, timeout: float = SETTLE_TIMEOUT) -> None:
        deadline = time.monotonic() + timeout
        while True:
            state = done()
            if state is True:
                return
            if time.monotonic() > deadline:
                raise RuntimeError(f"pools.py: {what} after {timeout:.0f} s: {state}")
            time.sleep(0.5)


def media_digest(files: dict[str, str]) -> str:
    """The sha256 of a set of files' paths and sha256s (WgerPool.media_sha256, the manifest's media_sha256)."""
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


# ── wger ────────────────────────────────────────────────────────────────────────────────────────────────────────
class WgerPool(Pool):
    """wger 2.0's REST API (Django REST framework, token authentication)."""

    KEY, APP_PORT, DB_PORT, FIRST_PORT, MORE_PORT = "sswg20", 18310, 55510, 18320, 18600
    SECRETS = "~/.cache/ss-wger-2.0"
    CACHE = "/tmp/wger-cache"  # wger_env.app_env's DJANGO_CACHE_LOCATION
    CANARY, CANARY_OK = "/api/v2/userprofile/", "d.get('results')"

    def __init__(self, release: str):
        if release != "2.0":
            raise SystemExit(f"pools.py: the API condition uses wger's half-way release 2.0, not {release}")
        sys.path.insert(0, str(APPS / "wger"))
        import wger_env  # noqa: PLC0415 - apps/wger/wger_env.py: the release's own environment code
        self.E = self.W = wger_env
        self.env = pool_release(wger_env.release(release), {}, key=self.KEY, app_port=self.APP_PORT,
                                pool_db_port=self.DB_PORT, pool_secrets=self.SECRETS)
        self.prefix, self.base_schema, self.owner = "wger", "public", wger_env.OWNER

    # ── the exercise images' files (MEDIA_ROOT): the start rows name files that no database copy brings ──────────
    MEDIA_ROOT = "/home/wger/media"  # the release's docker settings.py, as the image makes it
    MEDIA_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
    # Each file a plain picture of the size its row's fact gives, one colour from its path's sha256: Pillow of the
    # release's image writes the same bytes each time (JPEG quality 85, no metadata), so the template's files and
    # their hashes come out the same whenever they are made again.
    MEDIA_SCRIPT = (
        "import hashlib, json, os, sys\n"
        "from PIL import Image\n"
        "for path, (w, h, fmt) in sorted(json.loads(sys.argv[1]).items()):\n"
        "    out = os.path.join('/m', path)\n"
        "    os.makedirs(os.path.dirname(out), exist_ok=True)\n"
        "    d = hashlib.sha256(path.encode()).digest()\n"
        "    im = Image.new('RGB', (w, h), (d[0], d[1], d[2]))\n"
        "    im.save(out, fmt, **({'quality': 85} if fmt == 'JPEG' else {}))\n")

    def media(self, template: str) -> str:
        """The volume holding `template`'s media files (make_media makes it; every instance copies it)."""
        return f"{self.KEY}-media-{self.source(template)}"

    def make_media(self, template: str, sizes: dict[str, tuple[int, int]]) -> dict[str, str]:
        """The media volume of `template`: for each exercise image row's path (exercises_exerciseimage.image), a real
        picture in the format its extension names, of the size `sizes` gives for that path. No row changes. Returns
        each file's sha256."""
        paths = self.psql("SELECT image FROM exercises_exerciseimage ORDER BY id", db=template).split()
        spec = {}
        for path in paths:
            fmt = self.MEDIA_FORMATS.get(Path(path).suffix.lower())
            if fmt is None or path not in sizes:
                raise SystemExit(f"pools.py: no format or size for the exercise image {path}")
            spec[path] = [*sizes[path], fmt]
        vol = self.media(template)
        self.sh(f"""
docker volume rm {vol} >/dev/null 2>&1 || true
docker volume create {vol} >/dev/null
docker run --rm --network none -v {vol}:/m {self.env.image} python -c {shlex.quote(self.MEDIA_SCRIPT)} \\
  {shlex.quote(json.dumps(spec))}
""")
        files = self.media_files(vol)
        if sorted(files) != sorted(paths):
            raise SystemExit(f"pools.py: {vol} holds {sorted(files)}, not the rows' {sorted(paths)}")
        return files

    def media_files(self, volume: str) -> dict[str, str]:
        out = self.W.ssh(["docker", "run", "--rm", "--network", "none", "-v", f"{volume}:/m:ro", self.env.image,
                          "sh", "-c", "cd /m && find . -type f -exec sha256sum {} + | sort -k 2"])
        return {name[2:]: digest for digest, name in (x.split(None, 1) for x in out.splitlines() if x.strip())}

    def media_sha256(self, template: str) -> str:
        """The sha256 of `template`'s media files and their hashes (the manifest's media_sha256)."""
        return media_digest(self.media_files(self.media(template)))

    def _copy_media(self, inst: dict[str, Any]) -> str:
        v = f"{inst['name']}-media"
        return (f"docker volume inspect {v} >/dev/null 2>&1 || docker volume create {v} >/dev/null\n"
                f"docker run --rm --network none -v {inst['media']}:/from:ro -v {v}:/to {self.env.image} \\\n"
                "  sh -c 'rm -rf /to/..?* /to/.[!.]* /to/* && cp -a /from/. /to/'\n")

    def stack_up(self) -> None:
        self.W.up(self.env)

    def snapshot(self, name: str) -> None:
        self.W.snapshot(self.env, name)

    def stack_down(self) -> None:
        self.W.down(self.env)

    def _start(self, inst: dict[str, Any], now: dt.datetime) -> None:
        e = self.env
        moment = self.W.moment_text(now)
        self.sh(f"""
S={e.secrets}
docker rm -f {inst['name']} >/dev/null 2>&1 || true
{self._copy_media(inst)}pool_app() {{  # database, container, port, moment: wger_env's run_app with its own name and port
  local ft=(-e LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 -e "FAKETIME=$4" -e FAKETIME_DONT_FAKE_MONOTONIC=1)
  docker rm -f "$2" >/dev/null 2>&1 || true
  docker run -d --name "$2" --network {e.key}-net -p "127.0.0.1:$3:8000" {self.W.app_env(e)} "${{ft[@]}}" \\
    -v {inst['name']}-media:{self.MEDIA_ROOT} {FAIL_CLOSED} --memory 2g --pids-limit 512 {e.image} >/dev/null
}}
pool_app {shlex.quote(inst['db'])} {shlex.quote(inst['name'])} {inst['port']} {shlex.quote(moment)}
timeout 300 bash -c 'until curl -sf -o /dev/null {inst['base_url']}{e.health}; do sleep 1; done'
""")
        inst["baseline"] = self._diff(inst)

    def _diff(self, inst: dict[str, Any]) -> list[str]:
        """What the container's file system holds beyond its image, less what the app writes for itself and never
        reads back as a user's data: Python's compiled modules (made as later requests import them) and /tmp (the
        file cache, the server's own files)."""
        out = self.W.ssh(["docker", "diff", inst["name"]])
        keep = []
        for x in out.splitlines():
            path = x[2:].strip() if len(x) > 2 else ""
            if not path or path == "/tmp" or path.startswith("/tmp/") or "__pycache__" in path or path.endswith(".pyc"):
                continue
            keep.append(x.strip())
        return sorted(keep)

    def up(self, n: int, template: str, now: dt.datetime, first: int = 0) -> list[dict[str, Any]]:
        """Instances first..n-1 (first > 0: more instances for a pool that has the others already)."""
        self.check_size(n)
        vol = self.media(template)
        if self.W.ssh(f"docker volume inspect {vol} >/dev/null 2>&1 && echo yes || echo no").strip() != "yes":
            raise SystemExit(f"pools.py: the template {template} has no media volume {vol} "
                             "(initial_state.py pool-media makes it)")
        media_sum = self.media_sha256(template)
        self.set_db_clock(now)
        instances = []
        for i in range(first, n):
            inst = self.instance(i)
            inst.update(media=vol, media_sum=media_sum)
            self._make_db(inst, template)
            self._start(inst, now)
            instances.append(inst)
            print(f"[pool] {inst['name']} serves {inst['db']} on {inst['base_url']}", flush=True)
        return instances

    def reset(self, inst: dict[str, Any], template: str, lock: Any) -> None:
        """The database made again (Django opens a connection per request, so the app reaches the new one at once),
        the media files made as the template's (a run may add, replace or delete images and their thumbnails) and the
        file cache cleared."""
        with self.copy_lock_of(inst, lock):
            self._make_db(inst, inst.get("template") or template)
        self.sh(self._copy_media(inst))
        self.W.ssh(f"docker exec {inst['name']} sh -c 'rm -rf {self.CACHE}/*'")

    def headers(self, db: str) -> dict[str, str]:
        """The person's credential as the database `db` holds it (an instance's fresh copy of the template: reading
        the template itself would put a session on it and block the next copy): the token of the first account that
        is not an administrator. The person is the environment's (wger_env.USERNAME) in the pool's own snapshot, and
        the experiment's start names it as the facts do (jreyes), keeping the environment's token."""
        token = self.psql("SELECT t.key FROM authtoken_token t JOIN auth_user u ON u.id = t.user_id "
                          "WHERE NOT u.is_superuser ORDER BY u.id LIMIT 1", db=db)
        if not token:
            raise SystemExit(f"pools.py: {db} holds no API token of an account that is not an administrator")
        return {"Authorization": f"Token {token}", "Accept": "application/json"}

    def _audit_once(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        problem = self._canary(inst, headers)
        if problem:
            return problem
        now_diff = self._diff(inst)
        if now_diff != inst.get("baseline"):
            extra = sorted(set(now_diff) - set(inst.get("baseline") or []))
            return f"its file system changed: {extra[:5]}"
        if media_digest(self.media_files(f"{inst['name']}-media")) != inst.get("media_sum"):
            return "its media files are not the template's"
        return None

    def down(self, instances: list[dict[str, Any]], template: str | None = None) -> None:
        copies = sorted({i['template'] for i in instances if i.get('template')})
        for inst in instances:
            self.W.ssh(f"docker rm -f {inst['name']} >/dev/null 2>&1 || true; "
                       f"docker volume rm {inst['name']}-media >/dev/null 2>&1 || true")
            try:
                self.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
            except SystemExit:
                pass
        self.set_db_clock(None)
        for name in copies:  # the template copies its instances copied (make_template_copy)
            try:
                self.psql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
            except SystemExit:
                pass
        print(f"[pool] removed {len(instances)} instance(s)")


# ── Immich ──────────────────────────────────────────────────────────────────────────────────────────────────────
class ImmichPool(Pool):
    """Immich v1.105.1's REST API (NestJS under /api, the person's API key as x-api-key)."""

    KEY, APP_PORT, DB_PORT, FIRST_PORT, MORE_PORT = "ssim1105", 18350, 55511, 18360, 18660
    SECRETS = "~/.cache/ss-immich-1.105.1"
    CANARY = "/api/user/me"
    # The release's machine-learning service, pinned (ghcr.io/immich-app/immich-machine-learning:v1.105.1), and the
    # model cache the environment's first run of it filled (CLIP ViT-B-32__openai, buffalo_l), copied once into the
    # pool's own volume so the pool never writes to, or loses, the environment's.
    ML_IMAGE = ("ghcr.io/immich-app/immich-machine-learning@sha256:"
                "2e2736ba2f2270485c0b6fa33eee66ea0b2279b70b92ea838a015c4d5289c9f0")
    ML_SOURCE_CACHE = "immich-env-ml-cache"
    CLIP = "ViT-B-32__openai"  # the release's default CLIP model (server/src/config.ts)

    def __init__(self, release: str):
        if release != "1.105.1":
            raise SystemExit(f"pools.py: the API condition uses Immich's half-way release 1.105.1, not {release}")
        sys.path.insert(0, str(APPS / "immich"))
        import immich_env  # noqa: PLC0415 - apps/immich/immich_env.py: the release's own environment code
        self.E = immich_env
        base = immich_env.release(release)
        images = {part: base.image(part) for part in ("app", "db")}
        self.env = pool_release(base, {"image": lambda self, part: images[part]}, key=self.KEY,
                                app_port=self.APP_PORT, pool_db_port=self.DB_PORT, pool_secrets=self.SECRETS)
        self.base_release = base
        self.prefix, self.base_schema, self.owner = "immich", "public", immich_env.OWNER
        self.CANARY_OK = f"d.get('id') == {immich_env.PERSON_ID!r}"
        self.helper = base.redis_image  # a small image with a shell (busybox): volume copies and sums
        self.ml, self.ml_cache = f"{self.KEY}-ml", f"{self.KEY}-ml-cache"

    def instance(self, i: int) -> dict[str, Any]:
        inst = super().instance(i)
        inst.update(redis=f"{inst['name']}-redis", upload=f"{inst['name']}-upload")
        return inst

    def library(self, template: str) -> str:
        return f"{self.KEY}-lib-{self.source(template)}"

    # ── the stack ──────────────────────────────────────────────────────────────────────────────────────────────
    def stack_up(self) -> None:
        """immich_env's up under the pool's key (its PostgreSQL, Redis and app; the admin, the person and their API
        key), then the machine-learning service on the pool's network, with the CLIP model loaded and kept loaded,
        checked by turning one text into an embedding."""
        self.E.up(self.env)
        e = self.env
        self.more_connections(f"{e.key}-app")
        self.E.ssh(f"timeout 600 bash -c 'until curl -sf -o /dev/null {e.base_url}{e.health}; do sleep 1; done'")
        self.sh(f"""
docker volume inspect {self.ml_cache} >/dev/null 2>&1 || {{
  docker volume create {self.ml_cache} >/dev/null
  if docker volume inspect {self.ML_SOURCE_CACHE} >/dev/null 2>&1; then
    docker run --rm -v {self.ML_SOURCE_CACHE}:/from:ro -v {self.ml_cache}:/to {self.helper} sh -c 'cp -a /from/. /to/'
  fi
}}
# the release's start.sh binds [::] by default, which a Docker network without IPv6 refuses
docker rm -f {self.ml} >/dev/null 2>&1 || true
docker run -d --name {self.ml} --network {self.KEY}-net -v {self.ml_cache}:/cache -e MACHINE_LEARNING_HOST=0.0.0.0 \\
  -e MACHINE_LEARNING_MODEL_TTL=0 -e MACHINE_LEARNING_PRELOAD__CLIP={self.CLIP} -e MACHINE_LEARNING_REQUEST_THREADS=8 \\
  -e MACHINE_LEARNING_MODEL_INTRA_OP_THREADS=4 --cpus 8 --memory 6g {self.ML_IMAGE} >/dev/null
""")
        self._wait("the machine-learning service did not load its CLIP model", self._ml_ready, timeout=600)
        print(f"[pool] {self.ml}: a text is a {len(self.encode_text('a photo'))}-number CLIP embedding")

    def _ml_ready(self) -> bool | str:
        running = self.E.ssh(f"docker inspect -f '{{{{.State.Running}}}}' {self.ml} 2>/dev/null || true").strip()
        if running != "true":
            tail = self.E.ssh(f"docker logs --tail 5 {self.ml} 2>&1 || true")
            raise SystemExit(f"pools.py: {self.ml} is not running: {tail[-600:]}")
        try:
            return len(self.encode_text("a photo")) > 0
        except SystemExit as e:
            return str(e)[:200]

    def encode_text(self, text: str) -> list[float]:
        """The service's embedding of `text`, asked as the app asks it (machine-learning.repository.ts at the tag:
        POST /predict with modelName, modelType, options and text), from inside the service's container."""
        code = ("import json,sys,urllib.request,uuid\n"
                "text = sys.stdin.read(); b = uuid.uuid4().hex\n"
                f"fields = {{'modelName': {self.CLIP!r}, 'modelType': 'clip', 'options': json.dumps({{'mode': 'text'}}),"
                " 'text': text}\n"
                "body = b''.join(f'--{b}\\r\\nContent-Disposition: form-data; name=\"{k}\"\\r\\n\\r\\n{v}\\r\\n'.encode()"
                " for k, v in fields.items()) + f'--{b}--\\r\\n'.encode()\n"
                "req = urllib.request.Request('http://127.0.0.1:3003/predict', data=body, method='POST',"
                " headers={'Content-Type': 'multipart/form-data; boundary=' + b})\n"
                "print(json.dumps(json.load(urllib.request.urlopen(req, timeout=120))))\n")
        out = self.E.ssh(["docker", "exec", "-i", self.ml, "python3", "-c", code], stdin=text)
        return json.loads(out.strip().splitlines()[-1])

    def snapshot(self, name: str) -> None:
        """A template: a copy of the served database and of its upload library (the volume library(name)), both
        made while the app is stopped, after the worker's geodata import (immich_env.wait_geodata)."""
        e = self.env
        self.E.wait_geodata(e)
        self.E.ssh(f"docker stop {e.key}-app >/dev/null")
        try:
            self.psql(f"CREATE DATABASE {name} TEMPLATE {self.E.DATABASE}")
            lib = self.library(name)
            self.sh(f"""
docker volume rm {lib} >/dev/null 2>&1 || true
docker volume create {lib} >/dev/null
docker run --rm -v {e.key}-upload:/from:ro -v {lib}:/to {self.helper} sh -c 'cp -a /from/. /to/'
""")
        finally:
            self.E.ssh(f"docker start {e.key}-app >/dev/null && timeout 600 bash -c 'until curl -sf -o /dev/null "
                       f"{e.base_url}{e.health}; do sleep 1; done'")
        print(f"[pool] snapshot {name}: the database and the library volume {self.library(name)}")

    def stack_down(self) -> None:
        self.sh(f"""
for c in $(docker ps -a --format '{{{{.Names}}}}' | grep -E '^{self.KEY}-p[0-9]+(-redis)?$' || true); do
  docker rm -f "$c" >/dev/null
done
docker rm -f {self.ml} >/dev/null 2>&1 || true
for v in $(docker volume ls --format '{{{{.Name}}}}' | grep -E '^{self.KEY}-(lib-.+|p[0-9]+-upload|ml-cache)$' || true); do
  docker volume rm "$v" >/dev/null
done
""")
        self.E.down(self.env)

    # ── instances ──────────────────────────────────────────────────────────────────────────────────────────────
    def _library_sum(self, volume: str) -> str:
        return self.E.ssh(["docker", "run", "--rm", "-v", f"{volume}:/v:ro", self.helper, "sh", "-c",
                           "cd /v && find . -type f -exec md5sum {} + | sort | md5sum"]).split()[0]

    def _pause_script(self, redis: str) -> str:
        cmds = "".join(f"HSET immich_bull:{q}:meta paused 1\\n" for q in self.E.PAUSED_QUEUES)
        return f"printf '{cmds}' | docker exec -i {redis} redis-cli >/dev/null"

    def _paused(self, inst: dict[str, Any]) -> int:
        cmds = "".join(f"HEXISTS immich_bull:{q}:meta paused\\n" for q in self.E.PAUSED_QUEUES)
        out = self.E.ssh(f"printf '{cmds}' | docker exec -i {inst['redis']} redis-cli")
        return sum(1 for x in out.split() if x.strip() == "1")

    def _start(self, inst: dict[str, Any], now: dt.datetime | None = None) -> None:
        """The app started again over the instance's database, with its library made as the template's and its
        Redis emptied, the media queues paused before the worker starts and again once it has (an app's start may
        resume one); it answers once the job worker is up too. Its clock is the stack's, which up set (`now` is not
        needed)."""
        e = self.env
        env = self.E.app_env(e)
        for old, new in ((f"-e REDIS_HOSTNAME={e.key}-redis", f"-e REDIS_HOSTNAME={inst['redis']}"),
                         ("-e IMMICH_MACHINE_LEARNING_ENABLED=false",
                          f"-e IMMICH_MACHINE_LEARNING_ENABLED=true -e IMMICH_MACHINE_LEARNING_URL=http://{self.ml}:3003")):
            if old not in env:
                raise SystemExit(f"pools.py: immich_env.app_env no longer holds {old!r}")
            env = env.replace(old, new)
        n, r, u = inst["name"], inst["redis"], inst["upload"]
        self.sh(f"""
S={e.secrets}
docker rm -f {n} >/dev/null 2>&1 || true
docker volume inspect {u} >/dev/null 2>&1 || docker volume create {u} >/dev/null
docker run --rm -v {inst['library']}:/from:ro -v {u}:/to {self.helper} \\
  sh -c 'rm -rf /to/..?* /to/.[!.]* /to/* && cp -a /from/. /to/'
docker container inspect {r} >/dev/null 2>&1 || docker run -d --name {r} --network {e.key}-net {e.redis_image} >/dev/null
timeout 60 bash -c 'until docker exec {r} redis-cli ping 2>/dev/null | grep -q PONG; do sleep 0.2; done'
docker exec {r} redis-cli FLUSHALL >/dev/null
{self._pause_script(r)}
# The release's start.sh replaces the image's LD_PRELOAD (libfaketime) with mimalloc, so node would read the wall
# clock; the loader reads /etc/ld.so.preload whatever LD_PRELOAD holds (immich_env.preload_mount)
printf '%s\\n' {self.E.LIBFAKETIME} > "$S/ld.so.preload.$$" && chmod 644 "$S/ld.so.preload.$$" \\
  && mv -f "$S/ld.so.preload.$$" "$S/ld.so.preload"
pool_app() {{  # database: immich_env's run_app with the instance's name, port, Redis and library
  # The version check asks GitHub for the latest release at every start; it is pointed at a closed local port, so no
  # run's app reaches outside (it only feeds a notification, no API answer)
  docker run -d --name {n} --network {e.key}-net -p 127.0.0.1:{inst['port']}:{e.inner_port} \\
    -v {e.key}-clock:/faketime:ro -v {u}:/usr/src/app/upload \\
    -v "$S/ld.so.preload":/etc/ld.so.preload:ro {env} --add-host api.github.com:127.0.0.1 \\
    {FAIL_CLOSED} --memory 4g --pids-limit 4096 {e.image('app')} {self.E.app_command(e)} >/dev/null
}}
pool_app {shlex.quote(inst['db'])}
timeout 600 bash -c 'until curl -sf -o /dev/null {inst['base_url']}{e.health}; do sleep 1; done'
timeout 300 bash -c 'until docker logs {n} 2>&1 | grep -aq "Immich Microservices is listening"; do sleep 0.5; done'
{self._pause_script(r)}
""", timeout=900)

    def up(self, n: int, template: str, now: dt.datetime, first: int = 0) -> list[dict[str, Any]]:
        """Instances first..n-1 over copies of `template`, after the stack's clock is set to the runs' moment (the
        app and the database read it: immich_env §Time)."""
        self.check_size(n)
        lib = self.library(template)
        if self.E.ssh(f"docker volume inspect {lib} >/dev/null 2>&1 && echo yes || echo no").strip() != "yes":
            raise SystemExit(f"pools.py: the template {template} has no library volume {lib} (snapshot makes one)")
        library_sum = self._library_sum(lib)
        self.set_db_clock(now)
        instances = []
        for i in range(first, n):
            inst = self.instance(i)
            inst.update(library=lib, library_sum=library_sum)
            self._make_db(inst, template)
            self._start(inst, now)
            instances.append(inst)
            print(f"[pool] {inst['name']} serves {inst['db']} on {inst['base_url']}", flush=True)
        return instances

    def reset(self, inst: dict[str, Any], template: str, lock: Any) -> None:
        self.E.ssh(f"docker rm -f {inst['name']} >/dev/null 2>&1 || true")
        with self.copy_lock_of(inst, lock):
            self._make_db(inst, inst.get("template") or template)
        self._start(inst)

    def headers(self, db: str) -> dict[str, str]:
        """The person's API key, found by its hash in the database `db` (Immich keeps base64(sha256(key)) in
        api_keys, auth.service.ts at the tag) among the keys this pool's stack and immich_env's own stack made: a
        template from either works."""
        stored = set(self.psql(f"SELECT key FROM api_keys WHERE \"userId\" = '{self.E.PERSON_ID}'", db=db).split())
        for folder in (self.SECRETS, self.base_release.secrets):
            raw = self.E.ssh(f"cat {folder}/api_key 2>/dev/null || true").strip()
            if raw and base64.b64encode(hashlib.sha256(raw.encode()).digest()).decode() in stored:
                return {"x-api-key": raw, "Accept": "application/json"}
        raise SystemExit(f"pools.py: {db} holds no API key of the person that {self.SECRETS} or "
                         f"{self.base_release.secrets} keeps")

    def _clock_problem(self, inst: dict[str, Any], now: dt.datetime) -> str | None:
        """The database's clock (Pool), and the app's own: node stamps times itself (an album's or a memory's
        updatedAt, a deleted user's deletedAt), and every response of node's HTTP server carries a Date header read
        from node's clock, in whole seconds. It must be the runs' moment."""
        problem = super()._clock_problem(inst, now)
        if problem:
            return problem
        code = ("import urllib.request, email.utils\n"
                f"r = urllib.request.urlopen({inst['base_url'] + self.env.health!r}, timeout=60)\n"
                "print(email.utils.parsedate_to_datetime(r.headers['Date']).timestamp())\n")
        got = self.E.ssh(["python3", "-c", code]).strip()
        want = now.timestamp()
        try:
            ok = abs(float(got) - want) <= 2
        except ValueError:
            ok = False
        if not ok:
            return f"the app's own clock reads {got!r}, not the runs' moment {now.isoformat()} ({want:.0f})"
        return None

    def _audit_once(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        problem = self._canary(inst, headers)
        if problem:
            return problem
        paused = self._paused(inst)
        if paused != len(self.E.PAUSED_QUEUES):
            return f"{paused} of the {len(self.E.PAUSED_QUEUES)} media queues are paused"
        if self._library_sum(inst["upload"]) != inst["library_sum"]:
            return "its upload library is not the template's"
        return None

    def settle(self, inst: dict[str, Any]) -> None:
        """The jobs the run's calls queued in the queues that are not paused (deletions, clean-ups) have run
        (adapter.py ImmichAPI.settle, whose script this asks the instance's Redis)."""
        spec = importlib.util.spec_from_file_location("immich_adapter", APPS / "immich" / "adapter.py")
        adapter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(adapter)
        script = adapter.ImmichAPI.BULLMQ_JOBS  # loaded by path: ListenBrainz's adapter.py has the same module name

        def done() -> bool | str:
            left = self.E.ssh(f"docker exec {inst['redis']} redis-cli EVAL {shlex.quote(script)} 0").strip()
            return True if left in ("0", "") else f"{left} jobs queued"
        self._wait(f"{inst['name']}'s background jobs did not finish", done)

    def down(self, instances: list[dict[str, Any]], template: str | None = None) -> None:
        copies = sorted({i['template'] for i in instances if i.get('template')})
        for inst in instances:
            self.E.ssh(f"docker rm -f {inst['name']} {inst['redis']} >/dev/null 2>&1 || true; "
                       f"docker volume rm {inst['upload']} >/dev/null 2>&1 || true")
            try:
                self.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
            except SystemExit:
                pass
        self.set_db_clock(None)
        for name in copies:  # the template copies its instances copied (make_template_copy)
            try:
                self.psql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
            except SystemExit:
                pass
        print(f"[pool] removed {len(instances)} instance(s)")


# The certificate of the host the ListenBrainz release posts a playlist's recordings to (lb_labs_shim.py): self-signed,
# valid across the runs' clock (the app's clock stands at 2022), trusted by the app's container alone.
LABS_CERT = """import sys, datetime as dt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
host = "labs.api.listenbrainz.org"
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(dt.datetime(2000, 1, 1))
        .not_valid_after(dt.datetime(2100, 1, 1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256()))
crt = cert.public_bytes(serialization.Encoding.PEM)
open(sys.argv[1] + "/labs.crt", "wb").write(crt)
open(sys.argv[1] + "/labs.pem", "wb").write(key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()) + crt)"""


# ── ListenBrainz ────────────────────────────────────────────────────────────────────────────────────────────────
class ListenBrainzPool(Pool):
    """ListenBrainz v-2022-03-16.0's REST API (/1/, the person's token as "Authorization: Token")."""

    KEY, APP_PORT, DB_PORT, FIRST_PORT, MORE_PORT = "sslb22", 18390, 55512, 18400, 18720
    SECRETS = "~/.cache/ss-listenbrainz-v-2022-03-16.0"
    CANARY_OK = "'payload' in d"
    CONFIG = "/code/listenbrainz/listenbrainz/config.py"  # where the release's image keeps its config (Dockerfile)
    VHOST_LINE = ('\n# Appended by experiment 1\'s API pool (story_success/harness/pools.py): each instance has its own '
                  'RabbitMQ virtual host\nRABBITMQ_VHOST = _os.environ.get("LB_RABBITMQ_VHOST", RABBITMQ_VHOST)\n')

    LABS_HOST = "labs.api.listenbrainz.org"  # the host the release's playlist read posts to (lb_labs_shim.py)
    STATE_ROWS = "listenbrainz.playing_now"  # the state-centric table of what the release keeps in Redis (playing now)
    RUN_ALLOWANCE = 6 * 3600  # seconds added to a playing-now key's time left: no run lasts this long
    PN_WRITE = """import json, sys
from brainzutils import cache
from listenbrainz import config
from listenbrainz.listenstore.redis_listenstore import RedisListenStore
cache.init(host=config.REDIS_HOST, port=config.REDIS_PORT, namespace=config.REDIS_NAMESPACE)
for e in json.loads(sys.argv[1]):
    listen = {"user_id": e["user_id"], "user_name": e["user_name"], "track_metadata": e["track_metadata"]}
    RedisListenStore.put_playing_now(RedisListenStore, e["user_id"], listen, e["expire"])
print("ok")
"""

    def __init__(self, release: str):
        if release != "v-2022-03-16.0":
            raise SystemExit("pools.py: the API condition uses ListenBrainz's half-way release v-2022-03-16.0, not "
                             f"{release}")
        sys.path.insert(0, str(APPS / "listenbrainz"))
        import lb_env  # noqa: PLC0415 - apps/listenbrainz/lb_env.py: the release's own environment code
        self.E = lb_env
        base = lb_env.release(release)
        image = base.image
        self.env = pool_release(base, {"image": property(lambda self: image)}, key=self.KEY, app_port=self.APP_PORT,
                                pool_db_port=self.DB_PORT, pool_secrets=self.SECRETS)
        self.prefix, self.owner = "listenbrainz", lb_env.OWNER
        self.base_schema = base.app_json["deploy"]["base"]  # public,statistics,recommendation,playlist,api_compat
        self.CANARY = f"/1/user/{lb_env.USERNAME}/listens"

    def instance(self, i: int) -> dict[str, Any]:
        inst = super().instance(i)
        inst.update(writer=f"{inst['name']}-writer", redis=f"{inst['name']}-redis", vhost=inst["db"],
                    labs=f"{inst['name']}-labs")
        return inst

    # ── the stack ──────────────────────────────────────────────────────────────────────────────────────────────
    def stack_up(self) -> None:
        """lb_env's up under the pool's key (PostgreSQL with TimescaleDB, Redis, RabbitMQ, the app and the writer;
        the person and their token), then the instances' config: the image's config.py with VHOST_LINE appended."""
        self.E.up(self.env)
        e = self.env
        self.more_connections(f"{e.key}-writer {e.key}-app")
        self.sh(f"""
S={e.secrets}
docker run --rm --entrypoint cat {e.image} {self.CONFIG} > "$S/config.py.tmp"
printf '%s' {shlex.quote(self.VHOST_LINE)} >> "$S/config.py.tmp"
mv "$S/config.py.tmp" "$S/config.py"
""")
        self.labs_cert()

    def labs_cert(self) -> None:
        """The certificate lb_labs_shim.py serves (made once; a stack that was up before this existed gets it at `up`)."""
        self.sh(f"""
S={self.env.secrets}
[ -f "$S/labs.pem" ] && [ -f "$S/labs.crt" ] || python3 - "$S" <<'PY'
{LABS_CERT}
PY
""")

    def snapshot(self, name: str) -> None:
        self.E.snapshot(self.env, name)

    def stack_down(self) -> None:
        self.sh(f"""
for c in $(docker ps -a --format '{{{{.Names}}}}' | grep -E '^{self.KEY}-p[0-9]+(-writer|-redis|-labs)?$' || true); do
  docker rm -f "$c" >/dev/null
done
""")
        self.E.down(self.env)

    # ── instances ──────────────────────────────────────────────────────────────────────────────────────────────
    def _mq(self, args: str) -> str:
        return self.E.ssh(f"docker exec {self.KEY}-mq rabbitmqctl -q {args}")

    def _queues(self, inst: dict[str, Any]) -> list[list[str]]:
        """The virtual host's queues as [name, ready, unacknowledged, consumers] (a header row, if the release's
        rabbitmqctl prints one, is not a queue)."""
        out = self._mq(f"-p {inst['vhost']} list_queues name messages_ready messages_unacknowledged consumers")
        rows = [x.split() for x in out.splitlines()]
        return [r for r in rows if len(r) == 4 and all(v.isdigit() for v in r[1:])]

    def _start(self, inst: dict[str, Any], now: dt.datetime | None = None) -> None:
        """The writer and the web app started again over the instance's database, its Redis emptied and its virtual
        host made again empty; it answers once the writer consumes the listens' queue. The web app's clock stands at
        the instance's moment (up kept it, as libfaketime reads it); the writer keeps the real clock (lb_env §Time)."""
        e = self.env
        env = self.E.app_env(e)
        old = f"-e LB_REDIS_HOST={e.key}-redis"
        if old not in env:
            raise SystemExit(f"pools.py: lb_env.app_env no longer holds {old!r}")
        env = env.replace(old, f"-e LB_REDIS_HOST={inst['redis']}") + \
            f' -e LB_RABBITMQ_VHOST={inst["vhost"]} -v "$S/config.py:{self.CONFIG}:ro"'
        n, w, r, v, lb = inst["name"], inst["writer"], inst["redis"], inst["vhost"], inst["labs"]
        moment = inst["moment"]
        self.sh(f"""
S={e.secrets}
docker rm -f {n} {w} {lb} >/dev/null 2>&1 || true
docker container inspect {r} >/dev/null 2>&1 || docker run -d --name {r} --network {e.key}-net {e.images['redis']} >/dev/null
timeout 60 bash -c 'until docker exec {r} redis-cli ping 2>/dev/null | grep -q PONG; do sleep 0.2; done'
docker exec {r} redis-cli FLUSHALL >/dev/null
docker exec {e.key}-mq rabbitmqctl -q delete_vhost {v} >/dev/null 2>&1 || true
docker exec {e.key}-mq rabbitmqctl -q add_vhost {v} >/dev/null
docker exec {e.key}-mq rabbitmqctl -q set_permissions -p {v} guest '.*' '.*' '.*' >/dev/null
pool_lb() {{  # database, container, then docker run's flags and the command (lb_env's run_app, the instance's own)
  docker run -d --name "$2" --network {e.key}-net {env} {FAIL_CLOSED} --memory 2g --pids-limit 512 "${{@:3}}" >/dev/null
}}
pool_lb {shlex.quote(inst['db'])} {w} {e.image} {self.E.writer_command(e)}
pool_lb {shlex.quote(inst['db'])} {lb} -v "$S/labs.pem:/labs.pem:ro" -v {shlex.quote(str(HERE / 'lb_labs_shim.py'))}:/shim.py:ro \\
  {e.image} python3 /shim.py /labs.pem
timeout 60 bash -c 'until docker exec {lb} python3 -c "import socket; socket.create_connection((\\"127.0.0.1\\", 443))" 2>/dev/null; do sleep 0.3; done'
LABS_IP=$(docker inspect -f '{{{{(index .NetworkSettings.Networks "{e.key}-net").IPAddress}}}}' {lb})
pool_lb {shlex.quote(inst['db'])} {n} -p 127.0.0.1:{inst['port']}:80 \\
  --add-host {self.LABS_HOST}:"$LABS_IP" -e REQUESTS_CA_BUNDLE=/labs-ca.crt -v "$S/labs.crt:/labs-ca.crt:ro" \\
  -e LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 -e FAKETIME={shlex.quote(moment)} \\
  -e FAKETIME_DONT_FAKE_MONOTONIC=1 {e.image} {self.E.app_command(e)}
timeout 300 bash -c 'until [ "$(curl -s -o /dev/null -w "%{{http_code}}" {inst['base_url']}/1/latest-import)" != 000 ]; do sleep 1; done'
timeout 120 bash -c 'until docker exec {e.key}-mq rabbitmqctl -q -p {v} list_queues name consumers 2>/dev/null | awk "\\$1 == \\"incoming\\" && \\$2 > 0 {{f = 1}} END {{exit !f}}"; do sleep 1; done'
""", timeout=900)
        if inst.get("playing_now"):
            done = self.E.ssh(["docker", "exec", n, "python3", "-c", self.PN_WRITE, json.dumps(inst["playing_now"])])
            if done.strip().splitlines()[-1:] != ["ok"]:
                raise SystemExit(f"pools.py: {n}: writing the playing-now keys answered {done.strip()[-200:]!r}")

    # STATE_ROWS's table as the port holds it (condition 2's state spec, the types exoapp/pg.py port_type gives a
    # table the app's database lacks): the end state of a run holds the instance's Redis as this table
    # (extra_tables), so the checks that read public.playing_now give the same answers on condition 1's end states
    EXTRA = {"playing_now": {"columns": [["user_id", "bigint"], ["user_name", "text"], ["track_metadata", "jsonb"],
                                         ["expires_at", "timestamp(0) with time zone"]], "key": ["user_id"]}}
    PN_FALLBACK = 10 * 60  # the release's PLAYING_NOW_MAX_DURATION (listenbrainz/config.py at the tag)

    @staticmethod
    def pn_seconds(track_metadata: dict[str, Any] | None) -> int:
        """The seconds the release keeps a new playing-now track (api_tools.handle_playing_now with _whole_seconds,
        condition 2's playing_now.T1): additional_info's duration in whole seconds, or else its duration_ms divided by
        1000 and rounded down, when that gives a number above zero, otherwise PN_FALLBACK."""
        def whole(value: Any, per_second: int) -> int | None:
            if isinstance(value, bool):
                return None
            try:
                seconds = int(value) // per_second
            except (TypeError, ValueError, OverflowError):
                return None
            return seconds if seconds > 0 else None
        info = (track_metadata or {}).get("additional_info")
        seconds = None
        if isinstance(info, dict):
            if "duration" in info:
                seconds = whole(info["duration"], 1)
            elif "duration_ms" in info:
                seconds = whole(info["duration_ms"], 1000)
        return seconds if seconds is not None else ListenBrainzPool.PN_FALLBACK

    @classmethod
    def pn_rows(cls, inst: dict[str, Any], now: dt.datetime,
                entries: list[tuple[str, Any, int]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """The playing-now rows the instance's start wrote and the rows its Redis holds (`entries`, as
        adapter.redis_playing_now reads them), in EXTRA's columns. A key whose listen is the one the start wrote keeps
        that row's expiry (the moment plus the time it had left there); any other key was set during the run, while the
        app's clock stood at the moment, so it expires the release's time for that track (pn_seconds) after it. A key
        without a time to live is not a row, as adapter.playing_now_rows_2022 has it."""
        def at(seconds: int) -> str:
            return (now + dt.timedelta(seconds=seconds)).astimezone(dt.timezone.utc).isoformat()
        start, wrote = [], {}
        for e in inst.get("playing_now") or []:
            start.append({"user_id": e["user_id"], "user_name": e["user_name"], "track_metadata": e["track_metadata"],
                          "expires_at": at(e["left"])})
            wrote[e["user_id"]] = ({"user_id": e["user_id"], "user_name": e["user_name"],
                                    "track_metadata": e["track_metadata"]}, start[-1]["expires_at"])
        end = []
        for key, value, pttl in entries:
            if not isinstance(value, str) or pttl < 0:
                continue
            listen = json.loads(value)
            user_id = int(key.rsplit("pn.", 1)[1])
            same = wrote.get(user_id)
            expires = same[1] if same is not None and same[0] == listen else at(cls.pn_seconds(listen.get("track_metadata")))
            end.append({"user_id": user_id, "user_name": listen.get("user_name"),
                        "track_metadata": listen.get("track_metadata"), "expires_at": expires})
        return sorted(start, key=lambda r: r["user_id"]), sorted(end, key=lambda r: r["user_id"])

    def extra_tables(self, inst: dict[str, Any], now: dt.datetime) -> dict[str, dict[str, Any]]:
        """The instance's Redis playing-now keys as rows of EXTRA's playing_now, with the rows its start wrote
        (pn_rows), read in one script as adapter.py's extra_rows reads them (PLAYING_LUA_2022)."""
        sys.path.insert(0, str(APPS / "listenbrainz"))
        import adapter as lb_adapter  # noqa: PLC0415 - apps/listenbrainz/adapter.py: the release's Redis format
        out = self.E.ssh(["docker", "exec", inst["redis"], "redis-cli", "--raw", "EVAL", lb_adapter.PLAYING_LUA_2022,
                          "0"])
        _clock, entries = json.loads(out.strip().splitlines()[-1])
        start, end = self.pn_rows(inst, now, [(k, v, int(p)) for k, v, p in (entries or [])])
        return {name: {**spec, "start": start, "end": end} for name, spec in self.EXTRA.items()}

    @classmethod
    def playing_now(cls, rows: list[dict[str, Any]], now: dt.datetime) -> list[dict[str, Any]]:
        """The rows of STATE_ROWS still playing at the moment `now`, each with the seconds it has left there ("left")
        and the expiry its Redis key gets ("expire": left + RUN_ALLOWANCE)."""
        out = []
        for r in sorted(rows, key=lambda r: r["user_id"]):
            left = round((dt.datetime.fromisoformat(r["expires_at"]) - now).total_seconds())
            if left > 0:
                out.append({"user_id": r["user_id"], "user_name": r["user_name"], "track_metadata": r["track_metadata"],
                            "left": left, "expire": left + cls.RUN_ALLOWANCE})
        return out

    def up(self, n: int, template: str, now: dt.datetime, state_rows: list[dict[str, Any]] | None = None,
           first: int = 0) -> list[dict[str, Any]]:
        self.check_size(n)
        self.labs_cert()
        # the stack's PostgreSQL keeps its dynamic shared memory in files of its data folder (mmap), not in the
        # container's 64 MB /dev/shm, which 60 instances filled: a backend crashed and the server's restart ended every
        # instance's connections (2026-11-28, twice; turning parallel query off was not enough). The setting takes a
        # restart, done here only for a new pool, before any instance serves; no parallel query either (a reload)
        self.psql("ALTER SYSTEM SET max_parallel_workers_per_gather = 0")
        self.psql("SELECT pg_reload_conf()")
        if self.psql("SHOW dynamic_shared_memory_type") != "mmap":
            if first:
                raise SystemExit(f"pools.py: {self.KEY}-db keeps its shared memory in /dev/shm; more instances would "
                                 f"fill it (bring the pool down and up again)")
            self.psql("ALTER SYSTEM SET dynamic_shared_memory_type = 'mmap'")
            self.sh(f"docker restart {self.KEY}-db >/dev/null\n"
                    f"timeout 120 bash -c 'until docker exec {self.KEY}-db pg_isready -U postgres -q; do sleep 1; done'")
        playing = self.playing_now(state_rows or [], now)
        self.set_db_clock(now)
        self.psql(f"ALTER DATABASE {template} ALLOW_CONNECTIONS false")
        instances = []
        for i in range(first, n):
            inst = self.instance(i)
            inst["moment"] = self.E.moment_text(now)
            inst["playing_now"] = playing
            self._make_db(inst, template)
            self._start(inst)
            instances.append(inst)
            print(f"[pool] {inst['name']} serves {inst['db']} on {inst['base_url']}", flush=True)
        return instances

    def reset(self, inst: dict[str, Any], template: str, lock: Any) -> None:
        self.E.ssh(f"docker rm -f {inst['name']} {inst['writer']} {inst['labs']} >/dev/null 2>&1 || true")
        with self.copy_lock_of(inst, lock):
            self._make_db(inst, inst.get("template") or template)
        self._start(inst)

    def headers(self, db: str) -> dict[str, str]:
        """The person's token, and the canary read by the person's name: the person is the database's first account
        (the deployment's, user 1), which the experiment's start names as the facts' sign-up row does
        (scripts/pgapp.py LB_PERSON_ACCOUNT), not as the environment does (lb_env.USERNAME)."""
        row = self.psql("SELECT auth_token || ' ' || musicbrainz_id FROM \"user\" ORDER BY id LIMIT 1", db=db)
        if not row or " " not in row:
            raise SystemExit(f"pools.py: {db} holds no account with a token")
        token, name = row.split(" ", 1)
        self.CANARY = f"/1/user/{name}/listens"
        return {"Authorization": f"Token {token}", "Accept": "application/json"}

    def _audit_once(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        problem = self._canary(inst, headers)
        if problem:
            return problem
        queues = self._queues(inst)
        if not any(q[0] == "incoming" and q[3] != "0" for q in queues):
            return f"no writer consumes its listens' queue: {queues}"
        if any(q[1] != "0" or q[2] != "0" for q in queues):
            return f"its queues hold messages: {queues}"
        return self._playing_now_problem(inst, headers)

    def _playing_now_problem(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        """Each playing-now key the start wrote, as the API shows it (/1/user/<name>/playing-now)."""
        want = [{"url": f"{inst['base_url']}/1/user/{e['user_name']}/playing-now",
                 "track": [e["track_metadata"].get("artist_name"), e["track_metadata"].get("track_name")]}
                for e in inst.get("playing_now") or []]
        if not want:
            return None
        code = ("import json,sys,urllib.request\n"
                "a = json.load(sys.stdin); bad = []\n"
                "for w in a['want']:\n"
                "    try:\n"
                "        d = json.load(urllib.request.urlopen(urllib.request.Request(w['url'], headers=a['headers']), "
                "timeout=60))['payload']\n"
                "        t = d['listens'][0]['track_metadata'] if d.get('count') == 1 else {}\n"
                "        if [t.get('artist_name'), t.get('track_name')] != w['track']: bad.append([w['url'], d])\n"
                "    except Exception as e:\n"
                "        bad.append([w['url'], type(e).__name__ + ' ' + str(e)[:120]])\n"
                "print(json.dumps(bad)[:400] if bad else 'ok')\n")
        answer = self.E.ssh(["python3", "-c", code], stdin=json.dumps({"want": want, "headers": headers})).strip()
        return None if answer == "ok" else f"the playing-now reads answered {answer}"

    def settle(self, inst: dict[str, Any]) -> None:
        """The writer has stored every listen the run put on `incoming` (it acknowledges a message only after storing
        it), then the release's hourly metadata job has run once, at the runs' moment: in the instance's web app
        container, whose clock stands there, as the database's does (adapter.py settle runs it with the real clock,
        as the twin runs' database keeps it). It counts the listens made after the template's last count, up to that
        moment."""
        def done() -> bool | str:
            row = next((q for q in self._queues(inst) if q[0] == "incoming"), None)
            return True if row and row[1:3] == ["0", "0"] and row[3] != "0" else f"incoming: {row}"
        self._wait(f"{inst['name']}'s writer did not store the run's listens", done)
        self.E.ssh(f"docker exec {inst['name']} python3 manage.py delete_listens_and_update_metadata >/dev/null")

    def down(self, instances: list[dict[str, Any]], template: str | None = None) -> None:
        copies = sorted({i['template'] for i in instances if i.get('template')})
        for inst in instances:
            self.E.ssh(f"docker rm -f {inst['name']} {inst['writer']} {inst['redis']} {inst['labs']} >/dev/null 2>&1 || true; "
                       f"docker exec {self.KEY}-mq rabbitmqctl -q delete_vhost {inst['vhost']} >/dev/null 2>&1 || true")
            try:
                self.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
            except SystemExit:
                pass
        if template:
            self.psql(f"ALTER DATABASE {template} ALLOW_CONNECTIONS true")
        self.set_db_clock(None)
        for name in copies:  # the template copies its instances copied (make_template_copy)
            try:
                self.psql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
            except SystemExit:
                pass
        print(f"[pool] removed {len(instances)} instance(s)")


# ── Joplin ──────────────────────────────────────────────────────────────────────────────────────────────────────
class JoplinPool(Pool):
    """Joplin v1.4.10's Data REST API (`joplin server start`, behind images/proxy.js; the person's token)."""

    KEY, APP_PORT, DB_PORT, FIRST_PORT, MORE_PORT = "ssjp14", 18430, 55513, 18440, 18800
    SECRETS = "~/.cache/ss-joplin-v1.4.10"
    CANARY, CANARY_OK = "/folders", "'items' in d"
    CLOCK_TOLERANCE = 2.0  # seconds: the app's clock is read through a container command
    RELEASE = "v1.4.10"  # the half-way release; a smoke of the command-line route over v0.10.65 subclasses this
    OPERATIONS = HERE.parent / "inputs" / "joplin" / "api_operations.v1.4.10.jsonl"  # the API agent's function rows
    CLI_PATH = "/__cli/"  # scripts/joplin_functions.py's route of a command function

    @classmethod
    def bridge_commands(cls) -> list[str]:
        """The commands the forwarder runs: those of the function rows of OPERATIONS, the commands the API agent's
        functions call."""
        found = []
        for line in cls.OPERATIONS.read_text(encoding="utf-8").splitlines():
            f = json.loads(line).get("function") if line.strip() else None
            if f and f["path"].startswith(cls.CLI_PATH):
                found.append(f["path"][len(cls.CLI_PATH):])
        return sorted(found)

    def __init__(self, release: str):
        if release != self.RELEASE:
            raise SystemExit(f"pools.py: the API condition uses Joplin's half-way release v1.4.10, not {release}")
        sys.path.insert(0, str(APPS / "joplin"))
        import joplin_env  # noqa: PLC0415 - apps/joplin/joplin_env.py: the release's own environment code
        self.E = joplin_env
        self.env = pool_release(joplin_env.release(release), {}, key=self.KEY, app_port=self.APP_PORT,
                                pool_db_port=self.DB_PORT, pool_secrets=self.SECRETS)
        self.prefix, self.base_schema, self.owner = "joplin", "public", joplin_env.OWNER

    def instance(self, i: int) -> dict[str, Any]:
        inst = super().instance(i)
        inst["profile"] = f"{self.SECRETS}/profiles/{inst['name']}"
        return inst

    # ── the stack ──────────────────────────────────────────────────────────────────────────────────────────────
    def stack_up(self) -> None:
        """joplin_env's up under the pool's key: PostgreSQL 16 with the mirror of the blank profile as the database
        `joplin` (the baseline a template is a snapshot of)."""
        self.E.up(self.env)

    def snapshot(self, name: str) -> None:
        self.E.snapshot(self.env, name)

    def stack_down(self) -> None:
        self.sh(f"""
for c in $(docker ps -a --format '{{{{.Names}}}}' | grep -E '^{self.KEY}-p[0-9]+$' || true); do
  docker rm -f "$c" >/dev/null
done
""")
        self.E.down(self.env)

    def set_db_clock(self, now: dt.datetime | None) -> None:
        """Nothing in the mirror's PostgreSQL stamps a time (every time is the app's, from the app's clock), so its
        clock runs."""

    # ── instances ──────────────────────────────────────────────────────────────────────────────────────────────
    def _start(self, inst: dict[str, Any], now: dt.datetime | None = None) -> None:
        """The instance's profile made again from its database (mirror.py push: a new profile folder) and the app
        started over it, the clock standing at the instance's moment; it answers when the server does."""
        self.sh(f"docker rm -f {inst['name']} >/dev/null 2>&1 || true")
        self.E.push(self.env, inst["db"], inst["profile"])
        token = self.token(inst["db"])
        if not token and self.env.rest:  # the route would answer anyone
            raise SystemExit(f"pools.py: {inst['db']} holds no Data API token (the settings row api.token)")
        bridge = {"commands": self.bridge_commands(), "token": token}
        self.sh(self.E.container_script(self.env, inst["name"], inst["profile"], inst["port"], inst["moment"],
                                        limits="--memory 1g --pids-limit 256", dns=FAIL_CLOSED, bridge=bridge),
                timeout=600)

    def up(self, n: int, template: str, now: dt.datetime, first: int = 0) -> list[dict[str, Any]]:
        self.check_size(n)
        instances = []
        for i in range(first, n):  # the copies one at a time (PostgreSQL copies a template for one at a time)
            inst = self.instance(i)
            inst["moment"] = self.E.moment_text(now)
            self._make_db(inst, template)
            instances.append(inst)

        def start(inst: dict[str, Any]) -> None:
            self._start(inst)
            print(f"[pool] {inst['name']} serves {inst['db']} on {inst['base_url']}", flush=True)
        with ThreadPoolExecutor(max_workers=8) as ex:  # a start waits for the app's index timer (joplin_env.INDEX_WAIT)
            list(ex.map(start, instances))
        return instances

    def reset(self, inst: dict[str, Any], template: str, lock: Any) -> None:
        self.sh(f"docker rm -f {inst['name']} >/dev/null 2>&1 || true")
        with self.copy_lock_of(inst, lock):
            self._make_db(inst, inst.get("template") or template)
        self._start(inst)

    def token(self, db: str) -> str:
        """The Data API token of database `db`'s `settings` table (empty for a release with no credential)."""
        return self.psql("SELECT value FROM settings WHERE \"key\" = 'api.token'", db=db)

    def headers(self, db: str) -> dict[str, str]:
        """The person's credential as the database `db` holds it: the Data API token of the `settings` table, which
        the forwarder moves into the `token` query parameter."""
        token = self.token(db)
        if not token:
            raise SystemExit(f"pools.py: {db} holds no Data API token (the settings row api.token)")
        return {"Authorization": f"Token {token}", "Accept": "application/json"}

    def _clock_problem(self, inst: dict[str, Any], now: dt.datetime) -> str | None:
        """Whether the app's clock (node's Date.now() in the instance's container, under libfaketime) reads the runs'
        moment: the only clock the app stamps from."""
        got = self.E.ssh(f"docker exec {inst['name']} node -e 'console.log(Date.now() / 1000)'", ).strip()
        try:
            read = float(got.splitlines()[-1])
        except (ValueError, IndexError):
            return f"the app's clock reads {got!r}"
        if abs(read - now.timestamp()) > self.CLOCK_TOLERANCE:
            return f"the app's clock reads {read:.0f}, not the runs' moment {now.isoformat()} ({now.timestamp():.0f})"
        return None

    def _audit_once(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        problem = self._canary(inst, headers)
        if problem:
            return problem
        problem = self._bridge_problem(inst, headers)
        if problem:
            return problem
        held = self.E.ssh(f"docker exec {inst['name']} sh -c 'ls -A /profile/resources | wc -l'").strip()
        if held != "0":
            return f"its resources folder holds {held} file(s) at a start"
        return None

    def _bridge_problem(self, inst: dict[str, Any], headers: dict[str, str]) -> str | None:
        """The command-line route answers the person's token with the release's version (the headers on stdin, as the
        canary read's) and refuses a request without it."""
        code = ("import json,sys,urllib.request,urllib.error\n"
                f"url = {inst['base_url'] + self.CLI_PATH + 'version'!r}\n"
                "def post(h):\n"
                "    req = urllib.request.Request(url, data=b'{}', method='POST', headers={'Content-Type': 'application/json', **h})\n"
                "    try:\n        return urllib.request.urlopen(req, timeout=60).status\n"
                "    except urllib.error.HTTPError as e:\n        return e.code\n"
                "    except Exception as e:\n        return type(e).__name__\n"
                "print(post(json.load(sys.stdin)), post({}))\n")
        answer = self.E.ssh(["python3", "-c", code], stdin=json.dumps(headers)).strip()
        want = "200 403" if headers.get("Authorization") else "200 200"  # a release with no credential takes any caller
        return None if answer == want else f"the command-line route answered {answer!r} (with the token, without), not {want!r}"

    def settle(self, inst: dict[str, Any]) -> None:
        """The run's calls are done when they answer (the server starts none of the release's background services,
        joplin_env.py §Time): the profile's SQLite rows are written into the instance's database, the run's end
        state."""
        try:
            self.E.pull(self.env, inst["db"], inst["profile"])
        except SystemExit as e:
            raise RuntimeError(f"{inst['name']}'s rows could not be written to {inst['db']}: {e}") from None

    def down(self, instances: list[dict[str, Any]], template: str | None = None) -> None:
        copies = sorted({i['template'] for i in instances if i.get('template')})
        for inst in instances:
            self.E.ssh(f"docker rm -f {inst['name']} >/dev/null 2>&1 || true; rm -rf {inst['profile']}")
            try:
                self.psql(f"DROP DATABASE IF EXISTS {inst['db']} WITH (FORCE)")
            except SystemExit:
                pass
        for name in copies:  # the template copies its instances copied (make_template_copy)
            try:
                self.psql(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
            except SystemExit:
                pass
        print(f"[pool] removed {len(instances)} instance(s)")


POOLS = {"wger": WgerPool, "immich": ImmichPool, "listenbrainz": ListenBrainzPool, "joplin": JoplinPool}


def pool_for(app: str, release: str) -> Any:
    if app == "tasksorg":  # a phone app: its instances are emulators (pool_tasksorg.py)
        import pool_tasksorg  # noqa: PLC0415
        return pool_tasksorg.TasksorgPool(release)
    if app == "zotero":  # a Firefox extension: its instances are containers over profile folders (pool_zotero.py)
        import pool_zotero  # noqa: PLC0415
        return pool_zotero.ZoteroPool(release)
    if app not in POOLS:
        raise SystemExit(f"pools.py: no pool for {app!r} (known: {', '.join(POOLS)})")
    return POOLS[app](release)
