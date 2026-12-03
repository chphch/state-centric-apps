"""The server load of the requests condition 1 and condition 2 both solved (../README.md §서버 부하): each run's
recorded calls sent again without the model, in their order, to a fresh copy of its condition's start state, with the
server's CPU time read before and after. Run it on casablanca. Standard library and psycopg (casablanca's python3).

    python3 -I server_load.py up      --app wger            the app's own stack and the two start databases
    python3 -I server_load.py idle    --app wger            the idle CPU rate of what is measured (idle.json)
    python3 -I server_load.py run     --app wger --date 20261129 [--reps 3] [--only CID ...]
    python3 -I server_load.py summary --app wger --date 20261129 [--every]    summary.json and a table
    python3 -I server_load.py pooled  --apps wger listenbrainz immich [--every]    the apps' requests together
    (--figure7 on summary and pooled: Figure 7's population with its place-checked grades, the paper's numbers)
    python3 -I server_load.py down    --app wger

Why a stack of its own: the runs' two database servers (the pool's and app.json's cluster) serve other jobs at the
same time, so a CPU counter read there mixes their work in. `up` makes the pool's stack again under another key and
ports (the same images and settings: pools.py's class with KEY, ports and SECRETS of its own), copies condition 1's
template and condition 2's start database into its one PostgreSQL (pg_dump | pg_restore, the login roles made first
with this server's password, as runtime_tester.users_password derives it), checks both against the manifests' table
hashes, and starts one instance of the app. Nothing else uses that PostgreSQL, and `run` measures one request at a
time.

One measurement (`run`), condition 1: the instance's database made again from the template (pools.py reset, audit),
then every recorded function call sent through worker.http_function (the requests the run sent, byte for byte), then
the pool's settle. Condition 2: a copy of the start database (prepare_copy) and our server over it, as
state_runner.py starts one, then every recorded statement posted to /sql in the agent's session. Read before and
after the calls:
  - the app server's CPU time: condition 1 the instance's containers' cgroups (cpu.stat usage_usec; RabbitMQ's read
    before the settle, whose polls run inside it), condition 2 our server's own systemd user scope (the same counter);
  - the database's CPU time: the stack's PostgreSQL container's cgroup, read after the app's connections to the
    run's database are closed (condition 1: terminated; condition 2: the server stopped), so the backends' exit work
    is in;
  - pg_stat_database of the run's database: rows read (tup_returned, tup_fetched), rows written, buffer pages (blks_hit,
    blks_read), transactions and active_time (read after the connections are closed: a backend writes its counts as
    it exits).
A replay matches when every call has the run's outcome: condition 1 the same method, path and status of every HTTP
request; condition 2 the same taken or refused and the same number of rows of every statement (summary checks the
rows, from the replay's server.jsonl and the run's). Each (request, condition, repetition) is one line
of OUT/server_load/<app>/units.jsonl; a line already there is not measured again while the run it replayed is still
the graded one (replays_current_run: a rerun that replaced the run.json makes it measured again, and summary reads
only the last line of each measurement of a graded run). The graded run of a request is looked up through merged
gradings (run_folders), and a run is replayed only on a stack holding the start it started from (stack.json's
tables_sha256 against the run folder's start.<template>.tables.json).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import random
import secrets
import shutil
import statistics as st
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1] / "shared"
sys.path[:0] = [str(SHARED / "app_builder"), str(SHARED), str(HERE)]
import capture  # noqa: E402
import common  # noqa: E402
import pools  # noqa: E402

OUT = Path(os.environ.get("STORY_SUCCESS_OUT") or "/data/users/hyunwoojung/efficient-agent/2-traces/dataact/story_success")
STATS = ("xact_commit", "xact_rollback", "blks_read", "blks_hit", "tup_returned", "tup_fetched", "tup_inserted",
         "tup_updated", "tup_deleted", "active_time", "sessions")
SETTLE_PAUSE = 0.5  # seconds between closing the connections and reading the database's counters


class WgerLoadPool(pools.WgerPool):
    """wger 2.0's pool under a key, ports and secrets folder of its own."""
    KEY, APP_PORT, DB_PORT, FIRST_PORT, MORE_PORT = "slwg20", 18910, 55910, 18920, 18950
    SECRETS = "~/.cache/sl-wger-2.0"


class ListenBrainzLoadPool(pools.ListenBrainzPool):
    """ListenBrainz v-2022-03-16.0's pool under a key, ports and secrets folder of its own."""
    KEY, APP_PORT, DB_PORT, FIRST_PORT, MORE_PORT = "sllb22", 18960, 55912, 18970, 18990
    SECRETS = "~/.cache/sl-listenbrainz-v-2022-03-16.0"


class ImmichLoadPool(pools.ImmichPool):
    """Immich v1.105.1's pool under a key, ports and secrets folder of its own."""
    KEY, APP_PORT, DB_PORT, FIRST_PORT, MORE_PORT = "slim1105", 19010, 55914, 19020, 19050
    SECRETS = "~/.cache/sl-immich-1.105.1"

    def headers(self, db: str) -> dict[str, str]:
        """The person's API key as pools.py finds it, also among the keys of the driver's pool stack, which made the
        template this stack copies."""
        stored = set(self.psql(f"SELECT key FROM api_keys WHERE \"userId\" = '{self.E.PERSON_ID}'", db=db).split())
        for folder in (self.SECRETS, pools.ImmichPool.SECRETS, self.base_release.secrets):
            raw = self.E.ssh(f"cat {folder}/api_key 2>/dev/null || true").strip()
            if raw and base64.b64encode(hashlib.sha256(raw.encode()).digest()).decode() in stored:
                return {"x-api-key": raw, "Accept": "application/json"}
        raise SystemExit(f"server_load: {db} holds no API key of the person in any secrets folder")


POOLS = {"wger": (WgerLoadPool, "2.0"), "listenbrainz": (ListenBrainzLoadPool, "v-2022-03-16.0"),
         "immich": (ImmichLoadPool, "1.105.1")}


def folder(app: str) -> Path:
    return OUT / "server_load" / app


def manifest(app: str, cond: str) -> dict[str, Any]:
    return json.loads((OUT / app / cond / "frozen" / "manifest.json").read_text(encoding="utf-8"))


def load_pool(app: str) -> Any:
    cls, release = POOLS[app]
    return cls(release)


def tables_sha256(cluster: Any, db: str, base: str) -> str:
    return hashlib.sha256(json.dumps(capture.table_hashes(cluster, db, base), sort_keys=True).encode()).hexdigest()


def sh(script: str) -> str:
    r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + script], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"exit {r.returncode}: {script.strip()[:300]}\n{r.stderr.strip()[-1500:]}")
    return r.stdout


def container_of_port(port: int) -> str:
    name = sh(f"docker ps --filter publish={port} --format '{{{{.Names}}}}'").strip()
    if not name or "\n" in name:
        raise SystemExit(f"server_load: no single container publishes port {port}: {name!r}")
    return name


# ── counters ────────────────────────────────────────────────────────────────────────────────────────────────────
def cgroup_usec(container: str) -> int:
    cid = sh(f"docker inspect -f '{{{{.Id}}}}' {container}").strip()
    text = Path(f"/sys/fs/cgroup/system.slice/docker-{cid}.scope/cpu.stat").read_text()
    return int(next(x.split()[1] for x in text.splitlines() if x.startswith("usage_usec")))


def scope_usec(pid: int) -> int:
    """The CPU time of the cgroup `pid` runs in (our server's own systemd scope): the same counter as a container's,
    exact where /proc/<pid>/stat counts in clock ticks (10 ms, coarser than one statement)."""
    path = Path(f"/proc/{pid}/cgroup").read_text().strip().split("::", 1)[1]
    text = Path(f"/sys/fs/cgroup{path}/cpu.stat").read_text()
    return int(next(x.split()[1] for x in text.splitlines() if x.startswith("usage_usec")))


def pg_stats(cluster: Any, db: str) -> dict[str, float]:
    with cluster.connect() as c:
        row = c.execute(f"SELECT {', '.join(STATS)} FROM pg_stat_database WHERE datname = %s", [db]).fetchone()
    return {k: float(v or 0) for k, v in zip(STATS, row)}


def close_connections(cluster: Any, db: str) -> None:
    with cluster.connect() as c:
        c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> "
                  "pg_backend_pid()", [db])
        for _ in range(50):
            if not c.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = %s", [db]).fetchone()[0]:
                break
            time.sleep(0.1)


def diff(after: dict[str, float], before: dict[str, float]) -> dict[str, float]:
    return {k: after[k] - before[k] for k in before}


# ── up ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def copy_db(src_container: str, src_db: str, dst_container: str, dst_db: str, owner: str) -> None:
    """pg_dump | pg_restore, with TimescaleDB's restore mode around it when the source has the extension (its
    hypertables' catalog rows are restored as they are only then), and the database's own settings."""
    ts = sh(f"docker exec {src_container} psql -U postgres -d {src_db} -qtAc \"SELECT count(*) FROM pg_extension "
            f"WHERE extname = 'timescaledb'\"").strip() == "1"
    psql = f"docker exec {dst_container} psql -U postgres -v ON_ERROR_STOP=1 -q"
    # two passes: the schemas, tables, rows and grants first, the indexes and constraints after. pg_restore builds an
    # index as its table's owner and restores grants last, so in one pass Immich's vector index fails with
    # "permission denied for schema vectors" (pgvecto.rs's schema, usable by the owner only through a grant)
    dump = f"/tmp/sl_{dst_db}.dump"
    restore = f"docker exec {dst_container} pg_restore -U postgres -d {dst_db} --exit-on-error"
    sh(f"""{psql} -c 'DROP DATABASE IF EXISTS {dst_db} WITH (FORCE)'
{psql} -c 'CREATE DATABASE {dst_db} OWNER {owner} TEMPLATE template0'
{f"{psql} -d {dst_db} -c 'CREATE EXTENSION IF NOT EXISTS timescaledb' -c 'SELECT timescaledb_pre_restore()'" if ts else ""}
docker exec {src_container} pg_dump -U postgres -Fc {src_db} | docker exec -i {dst_container} sh -c 'cat > {dump}'
{restore} --section=pre-data --section=data {dump}
{restore} --section=post-data {dump}
docker exec {dst_container} rm -f {dump}
{f"{psql} -d {dst_db} -c 'SELECT timescaledb_post_restore()'" if ts else ""}""")
    # the database's own settings (ALTER DATABASE ... SET, such as the state spec's time zone), which pg_dump leaves
    # out: a timestamptz's text depends on the zone, so without them the table hashes differ
    settings = sh(f"docker exec {src_container} psql -U postgres -qtAc \"SELECT unnest(s.setconfig) FROM "
                  f"pg_db_role_setting s JOIN pg_database d ON d.oid = s.setdatabase WHERE d.datname = '{src_db}' "
                  f"AND s.setrole = 0\"")
    for kv in [x for x in settings.splitlines() if "=" in x]:
        k, v = kv.split("=", 1)
        sh(f"docker exec {dst_container} psql -U postgres -v ON_ERROR_STOP=1 -qc "
           f"\"ALTER DATABASE {dst_db} SET {k} = '{v}'\"")


def copy_roles(src_container: str, dst_cluster: Any, prefix: str, user_password: str) -> list[str]:
    """The app's roles of the source server (<prefix>_*) made in the stack's, with their memberships: a login role
    gets this server's users' password (our server logs in with it), the others none."""
    rows = sh(f"docker exec {src_container} psql -U postgres -qtAF'|' -c \"SELECT r.rolname, r.rolcanlogin, "
              f"coalesce(string_agg(g.rolname, ','), '') FROM pg_roles r LEFT JOIN pg_auth_members m ON m.member = "
              f"r.oid LEFT JOIN pg_roles g ON g.oid = m.roleid WHERE r.rolname LIKE '{prefix}\\_%' GROUP BY 1, 2\"")
    roles = [x.split("|") for x in rows.splitlines() if x.strip()]
    from exoapp import pg  # noqa: PLC0415
    with dst_cluster.connect() as c:
        for name, login, _ in sorted(roles, key=lambda r: r[1]):  # groups (no login) first
            if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name]).fetchone():
                pw = f" PASSWORD {pg.literal(user_password)}" if login == "t" else ""
                c.execute(f"CREATE ROLE {pg.ident(name)} {'LOGIN' if login == 't' else 'NOLOGIN'}{pw}")
        for name, _, groups in roles:
            for g in [x for x in groups.split(",") if x]:
                c.execute(f"GRANT {pg.ident(g)} TO {pg.ident(name)}")
    return [r[0] for r in roles]


def connectable_copy(container: str, db: str, lock_folder: Path) -> tuple[str, bool]:
    """`db` itself when it takes connections, else a copy of it made under the condition's copy lock (the driver's
    pool closes ListenBrainz's template while it is up, and its instances copy it under that lock)."""
    if sh(f"docker exec {container} psql -U postgres -qtAc \"SELECT datallowconn FROM pg_database WHERE datname = "
          f"'{db}'\"").strip() == "t":
        return db, False
    name = f"sl_dump_{db}"[:63]
    with common.copy_lock(lock_folder):
        sh(f"docker exec {container} psql -U postgres -v ON_ERROR_STOP=1 -qc 'DROP DATABASE IF EXISTS {name} WITH "
           f"(FORCE)' -c 'CREATE DATABASE {name} TEMPLATE {db}'")
    return name, True


def up(app: str, tag: str) -> None:
    pool = load_pool(app)
    # an earlier up stopped the stack's own app (below); the environment's up checks its person through it
    sh(f"for c in {pool.KEY}-app {pool.KEY}-writer; do docker start $c >/dev/null 2>&1 || true; done")
    pool.stack_up()
    if app == "listenbrainz":  # the stack's own web app and writer serve its own database, which no run uses
        sh(f"docker stop {pool.KEY}-app {pool.KEY}-writer >/dev/null")
    if app == "immich":
        # the stack's own app serves its own database, which no run uses; the machine-learning service answers by the
        # release's default name too, which condition 2's immich_encode_text asks (immich_env names it so, and
        # pools.py's stack_up starts it again without the name), so both conditions use the same service
        sh(f"""docker stop {pool.KEY}-app >/dev/null
docker network disconnect {pool.KEY}-net {pool.ml}
docker network connect --alias immich-machine-learning {pool.KEY}-net {pool.ml}""")
    cluster = pool.cluster()
    m1, m2 = manifest(app, "c1"), manifest(app, "c2")
    src1 = f"{pools.pool_for(app, m1['release']).KEY}-db"
    app_json = HERE.parents[2] / m2["app_json"]
    dep = json.loads(app_json.read_text(encoding="utf-8"))["deploy"]
    src2 = container_of_port(dep["cluster"]["port"])
    me = f"{pool.KEY}-db"
    import runtime_tester as RT  # noqa: PLC0415
    password = sh(f"cat {pool.SECRETS}/pg_password").strip()
    roles = copy_roles(src2, cluster, json.loads(app_json.read_text(encoding="utf-8"))["prefix"],
                       RT.users_password(password))
    starts: dict[str, str] = {}
    for cond, src, db, want in (("c1", src1, m1["template"], m1["tables_sha256"]),
                                ("c2", src2, m2["start"], m2["tables_sha256"])):
        dump, made = connectable_copy(src, db, OUT / "runs" / tag / app / cond)
        try:
            copy_db(src, dump, me, db, pool.owner)
        finally:
            if made:
                sh(f"docker exec {src} psql -U postgres -qc 'DROP DATABASE IF EXISTS {dump} WITH (FORCE)'")
        base = pool.base_schema if cond == "c1" else dep.get("base", "public")
        got = tables_sha256(cluster, db, base)
        if got != want:
            raise SystemExit(f"server_load: {db} copied into {me} hashes to {got}, the manifest says {want}")
        starts[cond] = got
        print(f"[up] {cond}: {db} copied from {src}, its tables as the manifest's")
    if app == "immich":  # condition 1's template is a database and its upload library (pools.py snapshot)
        src_lib, lib = pools.pool_for(app, m1["release"]).library(m1["template"]), pool.library(m1["template"])
        sh(f"""docker volume rm {lib} >/dev/null 2>&1 || true
docker volume create {lib} >/dev/null
docker run --rm -v {src_lib}:/from:ro -v {lib}:/to {pool.helper} sh -c 'cp -a /from/. /to/'""")
        print(f"[up] c1: the library {src_lib} copied to {lib}")
    if hasattr(pool, "media"):  # wger: the exercise images the start rows name (initial_state.py pool-media)
        src_pool = pools.pool_for(app, m1["release"])
        src_media, media = src_pool.media(m1["template"]), pool.media(m1["template"])
        sh(f"""docker volume rm {media} >/dev/null 2>&1 || true
docker volume create {media} >/dev/null
docker run --rm --network none -v {src_media}:/from:ro -v {media}:/to {pool.env.image} sh -c 'cp -a /from/. /to/'""")
        if pool.media_sha256(m1["template"]) != m1["media_sha256"]:
            raise SystemExit(f"server_load: {media} copied from {src_media} does not hold the manifest's media files")
        print(f"[up] c1: the media files {src_media} copied to {media}, as the manifest's")
    now = dt.datetime.fromisoformat(m1["now"])
    extra = {}
    if getattr(pool, "STATE_ROWS", None):  # as driver.py's state_rows reads them, from condition 2's start
        with cluster.connect(m2["start"]) as c:
            extra["state_rows"] = [r[0] for r in c.execute(f"SELECT row_to_json(t) FROM {pool.STATE_ROWS} t")]
    instances = pool.up(1, m1["template"], now, **extra)
    f = folder(app)
    f.mkdir(parents=True, exist_ok=True)
    meta = {"app": app, "key": pool.KEY, "db_container": me, "template": m1["template"], "start": m2["start"],
            "tables_sha256": starts, "now": now.isoformat(), "instances": instances, "roles": roles,
            "admin_port": pool.DB_PORT, "made": dt.datetime.now().isoformat(timespec="seconds"),
            "commit": common.commit()}
    (f / "stack.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(f"[up] {pool.KEY}: one instance over {m1['template']}, {m2['start']} beside it; {f / 'stack.json'}")


# ── one measurement ─────────────────────────────────────────────────────────────────────────────────────────────
class Stack:
    def __init__(self, app: str):
        self.app = app
        self.f = folder(app)
        self.meta = json.loads((self.f / "stack.json").read_text(encoding="utf-8"))
        self.pool = load_pool(app)
        self.cluster = self.pool.cluster()
        self.inst = self.meta["instances"][0]
        self.now = dt.datetime.fromisoformat(self.meta["now"])
        self.lock = common.copy_lock(self.f)
        m2 = manifest(app, "c2")
        import runtime_tester as RT  # noqa: PLC0415
        import state_runner  # noqa: PLC0415
        self.state = state_runner.App(HERE.parents[2] / m2["app_json"], Path(m2["three"]))
        password = sh(f"cat {self.pool.SECRETS}/pg_password").strip()
        self.state.cluster = RT.Cluster(self.cluster.admin, user_password=RT.users_password(password))

    def app_containers(self) -> list[str]:
        """Condition 1's app server: the instance's containers, and for ListenBrainz the stack's RabbitMQ too (the
        listens go through it to the writer; nothing else of the stack uses it)."""
        i = self.inst
        if self.app == "listenbrainz":
            return [i["name"], i["writer"], i["labs"], i["redis"], f"{self.pool.KEY}-mq"]
        return [i["name"]]

    def shared_containers(self) -> list[str]:
        """What both conditions call alike and is measured for both: Immich's machine-learning service (smart search
        turns the query into an embedding there, through the app in condition 1 and immich_encode_text in 2)."""
        return [self.pool.ml] if self.app == "immich" else []

    def settle(self) -> None:
        """pools.py's settle, but for ListenBrainz only the wait for the writer: the release's hourly metadata job
        runs on a schedule, not for a request, so its time is not one request's (leaving it out lightens condition
        1)."""
        if self.app != "listenbrainz":
            self.pool.settle(self.inst)
            return

        def done() -> bool | str:
            row = next((q for q in self.pool._queues(self.inst) if q[0] == "incoming"), None)
            return True if row and row[1:3] == ["0", "0"] and row[3] != "0" else f"incoming: {row}"
        self.pool._wait(f"{self.inst['name']}'s writer did not store the run's listens", done)


def measure_c1(s: Stack, run_dir: Path, functions: dict[str, dict[str, Any]]) -> dict[str, Any]:
    import worker  # noqa: PLC0415 - worker.http_function: the requests as the run sent them
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    inst, db = s.inst, s.inst["db"]
    s.pool.reset(inst, s.meta["template"], s.lock)
    headers = s.pool.headers(db)
    s.pool.audit(inst, headers, s.now)
    close_connections(s.cluster, db)
    time.sleep(SETTLE_PAUSE)
    names = s.app_containers()
    app0 = {c: cgroup_usec(c) for c in names}
    ml0 = sum(cgroup_usec(c) for c in s.shared_containers())
    db0, st0, t0 = cgroup_usec(s.meta["db_container"]), pg_stats(s.cluster, db), time.monotonic()
    log: list[dict[str, Any]] = []
    unknown = 0
    for call in run["calls"]:
        f = functions.get(call["tool"])
        if f is None:
            unknown += 1
            continue
        try:
            worker.http_function(inst["base_url"], headers, f, log)(**(call.get("arguments") or {}))
        except Exception:  # noqa: BLE001 - a refused call is the run's outcome too
            pass
    # RabbitMQ is read before the settle: the settle's own polls (docker exec rabbitmqctl) run inside its container
    queue = {c: cgroup_usec(c) for c in names if c.endswith("-mq")}
    s.settle()
    app1 = {c: queue.get(c) or cgroup_usec(c) for c in names}
    ml1, t1 = sum(cgroup_usec(c) for c in s.shared_containers()), time.monotonic()
    by = {c: app1[c] - app0[c] for c in names}
    close_connections(s.cluster, db)
    time.sleep(SETTLE_PAUSE)
    db1, st1 = cgroup_usec(s.meta["db_container"]), pg_stats(s.cluster, db)
    sent = [(e["method"], e["url"], e.get("status")) for e in log]
    want = [(e["method"], e["url"], e.get("status")) for e in run["http"]]
    return {"calls": len(log), "recorded_calls": len(run["http"]), "unknown_tools": unknown,
            "matched": sent == want and unknown == 0,
            "first_difference": next((i for i, (a, b) in enumerate(zip(sent, want)) if a != b),
                                     None if len(sent) == len(want) else min(len(sent), len(want))),
            "app_usec": sum(by.values()), "app_usec_by_container": by, "ml_usec": ml1 - ml0, "db_usec": db1 - db0,
            "window_seconds": round(t1 - t0, 3), "pg": diff(st1, st0)}


def measure_c2(s: Stack, run_dir: Path, unit_dir: Path, cid: str) -> dict[str, Any]:
    import runtime_tester as RT  # noqa: PLC0415
    import standin  # noqa: PLC0415
    import state_runner  # noqa: PLC0415
    from exoapp import server as SRV  # noqa: PLC0415
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    app = s.state
    db = f"sl_{app.prefix}_{uuid.uuid4().hex[:10]}"
    priv = Path(tempfile.mkdtemp(prefix="sl-server-"))
    os.chmod(priv, 0o700)
    if unit_dir.exists():
        shutil.rmtree(unit_dir)
    (unit_dir / "server").mkdir(parents=True)
    proc, reg = None, None
    try:
        reg = standin.register(unit_dir, app.prefix, "server-load", cid, 100)
        with s.lock:
            app.cluster.copy(s.meta["start"], db)
        RT.prepare_copy(app.cluster, db, app.schema, [app.user])
        token = secrets.token_urlsafe(24)
        (priv / "tokens.json").write_text(json.dumps({"agent": {SRV.token_hash(token): app.user}, "device": {}}))
        port = common.free_port()
        conf = {"app": app.prefix, "listen": "127.0.0.1", "port": port,
                "db": {"admin": app.cluster.admin, "dbname": db, "user_password": app.cluster.user_password},
                "schema": str(app.schema_path), "rules": str(app.rules_path), "tokens": str(priv / "tokens.json"),
                "device_wait": app.device_wait, "idle": 3600, "bodies": str(app.bodies) if app.bodies else None,
                "worker": {"base": app.base, "role": app.owner}, "run_dir": str(unit_dir / "server"),
                "log": str(unit_dir / "server.jsonl")}
        (priv / "server.json").write_text(json.dumps(conf))
        os.chmod(priv / "server.json", 0o600)
        env = {k: v for k, v in os.environ.items() if k not in standin.ENV_KEYS} | standin.env(reg)
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        scope = ["systemd-run", "--user", "--scope", "--quiet", f"--unit=sl-server-{db[-10:]}"]
        with open(unit_dir / "server.console.log", "ab") as log:
            proc = subprocess.Popen([*scope, sys.executable, "-I", "-c", state_runner.SERVE, str(SHARED),
                                     str(priv / "server.json")], stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=True, env=env)
        url = f"http://127.0.0.1:{port}"
        state_runner.wait_health(url, proc)
        # one read first in the agent's session, as condition 1's audit reads through the API before its counters:
        # the session's first statement opens its database connection, which the run's statements then reuse
        warm = urllib.request.Request(f"{url}/sql", method="POST", data=json.dumps(
            {"sql": "SELECT 1", "params": None, "session": "agent"}).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(warm, timeout=60) as r:
            r.read()
        time.sleep(SETTLE_PAUSE)
        srv0, ml0 = scope_usec(proc.pid), sum(cgroup_usec(c) for c in s.shared_containers())
        db0, st0, t0 = cgroup_usec(s.meta["db_container"]), pg_stats(s.cluster, db), time.monotonic()
        outcomes = []
        auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        for call in run["calls"]:
            body = json.dumps({"sql": call["sql"], "params": call.get("params"), "session": "agent"}).encode()
            req = urllib.request.Request(f"{url}/sql", data=body, method="POST", headers=auth)
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    out = json.loads(r.read())
            except urllib.error.HTTPError as e:
                out = {"ok": False, "error": f"HTTP {e.code}"}
            outcomes.append("taken" if out.get("ok") else "refused")
        srv1, t1 = scope_usec(proc.pid), time.monotonic()
        ml1 = sum(cgroup_usec(c) for c in s.shared_containers())
        proc.terminate()
        proc.wait(timeout=60)
        close_connections(s.cluster, db)
        time.sleep(SETTLE_PAUSE)
        db1, st1 = cgroup_usec(s.meta["db_container"]), pg_stats(s.cluster, db)
        want = [c.get("outcome") for c in run["calls"]]
        return {"calls": len(outcomes), "recorded_calls": len(want), "matched": outcomes == want,
                "first_difference": next((i for i, (a, b) in enumerate(zip(outcomes, want)) if a != b), None),
                "app_usec": srv1 - srv0, "ml_usec": ml1 - ml0, "db_usec": db1 - db0, "window_seconds": round(t1 - t0, 3),
                "pg": diff(st1, st0)}
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
        standin.release(reg)
        app.cluster.drop(db)
        shutil.rmtree(priv, ignore_errors=True)


# ── which requests ──────────────────────────────────────────────────────────────────────────────────────────────
def run_folders(grading: Path) -> list[Path]:
    """The run folders a grading graded, in the order to look a request up: its grading.json's source, then those of
    the gradings it was merged from (merged_from.json: a grading of some reruns joined to an earlier grading of every
    other run, each run graded against the start it started from). A grading merged from cohorts graded on
    different start snapshots (merged_from.json's "cohorts", no grading.json of its own) looks a request up in each
    cohort's source."""
    merged = grading / "merged_from.json"
    if not (grading / "grading.json").exists() and merged.exists():
        return [Path(c["source"]) for c in json.loads(merged.read_text(encoding="utf-8"))["cohorts"]]
    out = [Path(json.loads((grading / "grading.json").read_text(encoding="utf-8"))["source"])]
    if merged.exists():
        out += run_folders(OUT / "runs" / json.loads(merged.read_text(encoding="utf-8"))["merged_from"])
    return out


def run_folder(folders: list[Path], cid: str) -> Path:
    """The folder holding the run of `cid` that the grading graded: the first of `folders` that has it."""
    for f in folders:
        if (f / cid / "seed100" / "run.json").exists():
            return f
    raise SystemExit(f"server_load: no run of {cid} in {[str(f) for f in folders]}")


def both_solved(app: str, date: str) -> tuple[list[str], dict[str, dict[str, Path]], set[str]]:
    """The requests whose condition 1 and condition 2 runs are graded correct (grades.jsonl of runs/<app>-<c>-<date>),
    for each condition and request the folder of the graded run, and the 150 the paper reports (story_limit.<app>.json,
    in the tag folder of condition 1's first source)."""
    verdict, folders = {}, {}
    for c in ("c1", "c2"):
        g = OUT / "runs" / f"{app}-{c}-{date}"
        folders[c] = run_folders(g)
        for line in (g / "grades.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                verdict[(r["cid"], c)] = r["verdict"]
    cids = sorted({cid for cid, _ in verdict if all(verdict.get((cid, c)) == "correct" for c in ("c1", "c2"))})
    source = {c: {cid: run_folder(folders[c], cid) for cid in cids} for c in ("c1", "c2")}
    first: set[str] = set()
    for f in folders["c1"]:
        limit = f.parents[1] / f"story_limit.{app}.json"
        if limit.exists():
            first = set(json.loads(limit.read_text(encoding="utf-8"))["cids"])
            break
    return cids, source, first


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_start_sha256(folder_: Path, cid: str) -> str:
    """The table hash of the start the run of `cid` started from: its harness.json's start database (condition 1's
    `template`, condition 2's `start`), whose table hashes the driver wrote beside the runs
    (start.<name>.tables.json), hashed as the manifests hash them."""
    harness = json.loads((folder_ / cid / "seed100" / "harness.json").read_text(encoding="utf-8"))
    template = harness.get("template") or harness["start"]
    tables = json.loads((folder_ / f"start.{template}.tables.json").read_text(encoding="utf-8"))
    return hashlib.sha256(json.dumps(tables, sort_keys=True).encode()).hexdigest()


def replays_current_run(line: dict[str, Any], run_json: Path) -> bool:
    """A measured line counts only while the run it replayed is the graded one: the same run.json bytes (run_sha256),
    or, for a line measured before the hash was recorded, a run.json not written after the measurement (a rerun that
    replaced it came later)."""
    if "run_sha256" in line:
        return line["run_sha256"] == file_sha256(run_json)
    return dt.datetime.fromtimestamp(run_json.stat().st_mtime) <= dt.datetime.fromisoformat(line["at"])


def run(app: str, date: str, reps: int, only: list[str] | None) -> None:
    s = Stack(app)
    cids, source, first = both_solved(app, date)
    if only:
        cids = [c for c in cids if c in only]
    functions: dict[Path, dict[str, dict[str, Any]]] = {}  # condition 1's functions, per run folder
    stack_starts = s.meta.get("tables_sha256") or {}
    out = s.f / "units.jsonl"
    done = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                src = source[r["cond"]].get(r["cid"])
                # a failed measurement is tried again; summary reads the last line of each measurement
                if src and "error" not in r and replays_current_run(r, src / r["cid"] / "seed100" / "run.json"):
                    done.add((r["cid"], r["cond"], r["rep"]))
    print(f"[run] {app}: {len(cids)} requests both conditions solved, {len(done)} measurements of their graded runs "
          f"already there", flush=True)
    for rep in range(reps):
        order = cids[:]
        random.Random(f"{app}-{rep}").shuffle(order)  # each repetition in its own order, so drift is not tied to one
        for cid in order:
            for cond in (("c1", "c2") if rep % 2 == 0 else ("c2", "c1")):
                if (cid, cond, rep) in done:
                    continue
                src = source[cond][cid]
                run_dir = src / cid / "seed100"
                start = run_start_sha256(src, cid)
                try:
                    if stack_starts.get(cond) != start:
                        # the stack holds another start than the run's (a rerun from a start frozen again): `down`
                        # and `up` copy the manifest's current start
                        raise RuntimeError(f"the run started from tables {start[:16]}, the stack holds "
                                           f"{str(stack_starts.get(cond))[:16]}")
                    if cond == "c1":
                        # the driver writes functions.json beside its runs; a grading folder that links the runs
                        # (grade_casa.py prepare) does not copy it, so read it where the run really is
                        home = run_dir.resolve().parents[1]
                        if home not in functions:
                            functions[home] = {f["name"]: f for f in json.loads(
                                (home / "functions.json").read_text(encoding="utf-8"))["functions"]}
                        got = measure_c1(s, run_dir, functions[home])
                    else:
                        got = measure_c2(s, run_dir, s.f / "units" / cid / f"rep{rep}", cid)
                except Exception as e:  # noqa: BLE001 - one failed measurement is recorded; the others go on
                    got = {"error": f"{type(e).__name__}: {str(e)[:500]}"}
                line = {"app": app, "cid": cid, "cond": cond, "rep": rep, "in_150": cid in first,
                        "at": dt.datetime.now().isoformat(timespec="seconds"), "commit": common.commit(),
                        "source": str(src), "run_sha256": file_sha256(run_dir / "run.json"), "start_sha256": start,
                        **got}
                with open(out, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(line) + "\n")
                print(f"[run] {cid} {cond} rep{rep}: " + (got.get("error") or
                      f"calls {got['calls']}, matched {got['matched']}, app {got['app_usec'] / 1000:.1f} ms, "
                      f"db {got['db_usec'] / 1000:.1f} ms"), flush=True)


# ── idle ────────────────────────────────────────────────────────────────────────────────────────────────────────
def idle(app: str, seconds: float) -> None:
    """The CPU rate of what `run` measures with nothing sent: the instance's containers, the PostgreSQL container
    and our server, each over `seconds` (the summary subtracts rate x window)."""
    s = Stack(app)
    def read() -> tuple[int, int, int, float]:
        return (sum(cgroup_usec(c) for c in s.app_containers()), cgroup_usec(s.meta["db_container"]),
                sum(cgroup_usec(c) for c in s.shared_containers()), time.monotonic())
    a0, d0, m0, t0 = read()
    time.sleep(seconds)
    a1, d1, m1, t1 = read()
    got = {"seconds": round(t1 - t0, 3), "c1_app_usec_per_s": (a1 - a0) / (t1 - t0),
           "db_usec_per_s": (d1 - d0) / (t1 - t0), "ml_usec_per_s": (m1 - m0) / (t1 - t0)}
    (s.f / "idle.json").write_text(json.dumps(got, indent=1) + "\n", encoding="utf-8")
    print(f"[idle] {got}")


def statement_rows(path: Path) -> list[tuple[bool, Any]]:
    """(ok, rows) of every statement of the agent's session in a server.jsonl, in order."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        e = json.loads(line) if line.strip() else {}
        if e.get("kind") == "sql" and e.get("session") == "agent":
            out.append((bool(e.get("ok")), e.get("rows")))
    return out


def same_rows(app: str, cid: str, rep: int, source: Path) -> bool:
    """Condition 2's replay did what the run did statement by statement: each statement taken or refused as in the
    run and touching as many rows (a statement naming a random id the run's app made, which the replay's app makes
    otherwise, is taken there with 0 rows, so the outcome alone does not show it). The replay's first statement is
    its warm-up read."""
    replay = statement_rows(folder(app) / "units" / cid / f"rep{rep}" / "server.jsonl")
    return replay[1:] == statement_rows(source / cid / "seed100" / "server.jsonl")


# ── summary ─────────────────────────────────────────────────────────────────────────────────────────────────────
def scope_name(only_150: bool, figure7: bool) -> str:
    """The suffix of a summary's files: "" for the 150, ".every" for every request, ".figure7" for Figure 7's."""
    return ".figure7" if figure7 else ("" if only_150 else ".every")


def figure7_cids(app: str) -> set[str]:
    """The requests of Figure 7's population (../scripts/shared_counts.py population)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import shared_counts
    shared = json.loads((shared_counts.HERE / "inputs/shared_stories.json").read_text())["apps"]
    return set(shared_counts.population(OUT, app, shared))


def summary(app: str, date: str, only_150: bool = True, figure7: bool = False) -> dict[str, Any]:
    """Over the requests both conditions solved under the grades of runs/<app>-<c>-<date> (measured lines of
    requests a later grade no longer counts as solved by both are left out). figure7: only the requests of Figure 7's
    population (figure7_cids), with the place-checked grades of that date; nothing is measured again."""
    f = folder(app)
    solved, source, _ = both_solved(app, date)
    if figure7:
        population = figure7_cids(app)
        solved = [c for c in solved if c in population]
        only_150 = False
    lines = [json.loads(x) for x in (f / "units.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    last: dict[tuple[str, str, int], dict[str, Any]] = {}  # the last line of each measurement of a graded run
    replaced = 0
    for r in lines:
        if r["cid"] not in set(solved):
            continue
        src = source[r["cond"]][r["cid"]]
        if replays_current_run(r, src / r["cid"] / "seed100" / "run.json"):
            last[(r["cid"], r["cond"], r["rep"])] = r
        else:
            replaced += 1
    rows = list(last.values())
    for r in rows:  # condition 2's statement-by-statement check (same_rows) on top of the outcomes the run checked
        if r["cond"] == "c2" and r.get("matched"):
            r["matched"] = same_rows(app, r["cid"], r["rep"], source["c2"][r["cid"]])
    rate = json.loads((f / "idle.json").read_text()) if (f / "idle.json").exists() else {}
    by: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        if only_150 and not r.get("in_150"):
            continue
        by.setdefault((r["cid"], r["cond"]), []).append(r)
    cids = sorted({c for c, _ in by})
    kept, dropped = [], {}
    for cid in cids:
        reps = {c: by.get((cid, c), []) for c in ("c1", "c2")}
        bad = [c for c, rs in reps.items() if not rs or any("error" in r or not r["matched"] for r in rs)]
        if bad:
            dropped[cid] = bad
            continue
        one = {}
        for c, rs in reps.items():
            app_rate = rate.get("c1_app_usec_per_s", 0) if c == "c1" else 0
            appv = st.median(r["app_usec"] - app_rate * r["window_seconds"] for r in rs) / 1e3
            dbv = st.median(r["db_usec"] - rate.get("db_usec_per_s", 0) * r["window_seconds"] for r in rs) / 1e3
            mlv = st.median(r.get("ml_usec", 0) - rate.get("ml_usec_per_s", 0) * r["window_seconds"] for r in rs) / 1e3
            one[c] = {"calls": rs[0]["calls"], "app_ms": appv, "ml_ms": mlv, "db_ms": dbv, "total_ms": appv + mlv + dbv,
                      "rows_read": st.median(r["pg"]["tup_returned"] + r["pg"]["tup_fetched"] for r in rs),
                      "pages": st.median(r["pg"]["blks_hit"] + r["pg"]["blks_read"] for r in rs)}
        kept.append({"cid": cid, **one})

    def ratio_of_sums(xs: list[dict[str, Any]], key: str) -> float:
        b = sum(x["c2"][key] for x in xs)
        return sum(x["c1"][key] for x in xs) / b if b else float("nan")

    def boot(key: str, n: int = 10000) -> list[float]:
        rnd = random.Random(2026)
        vals = sorted(ratio_of_sums([rnd.choice(kept) for _ in kept], key) for _ in range(n))
        return [vals[int(0.025 * n)], vals[int(0.975 * n) - 1]]

    out: dict[str, Any] = {"app": app, "grades": date, "only_150": only_150, "figure7": figure7,
                           "requests_both_solved": len(cids), "kept": len(kept),
                           "dropped_unmatched": dropped, "lines_of_replaced_runs": replaced, "idle": rate}
    if kept:
        for key in ("calls", "app_ms", "ml_ms", "db_ms", "total_ms", "rows_read", "pages"):
            out[key] = {"c1_median": st.median(x["c1"][key] for x in kept),
                        "c2_median": st.median(x["c2"][key] for x in kept),
                        "c1_sum": sum(x["c1"][key] for x in kept), "c2_sum": sum(x["c2"][key] for x in kept),
                        "ratio_of_sums": ratio_of_sums(kept, key), "ratio_of_sums_95": boot(key),
                        "c1_more": sum(x["c1"][key] > x["c2"][key] for x in kept)}
    s = scope_name(only_150, figure7)
    (f / f"summary{s}.json").write_text(json.dumps(out, indent=1) + "\n")
    (f / f"per_request{s}.json").write_text(json.dumps(kept, indent=1) + "\n")
    print(f"{app}: {len(kept)} of {len(cids)} requests both solved replayed alike (dropped {len(dropped)})")
    for key in ("calls", "app_ms", "ml_ms", "db_ms", "total_ms", "rows_read", "pages"):
        if key in out:
            v = out[key]
            print(f"  {key:10s} median c1 {v['c1_median']:10.1f}  c2 {v['c2_median']:10.1f}   sum ratio c1/c2 "
                  f"{v['ratio_of_sums']:.2f} ({v['ratio_of_sums_95'][0]:.2f}-{v['ratio_of_sums_95'][1]:.2f}), "
                  f"c1 more in {v['c1_more']}/{len(kept)}")
    return out


def pooled(apps: list[str], only_150: bool = True, figure7: bool = False) -> dict[str, Any]:
    """The requests that summary kept for each app, taken together: the paper's server-load paragraph states these
    totals, not each app's (@user 2026-12-01). For each measure, the medians over all the requests and on how many
    the API (c1) spends more than the state-centric app (c2). Reads each app's per_request file; measures nothing."""
    s = scope_name(only_150, figure7)
    kept = [x for app in apps for x in json.loads((folder(app) / f"per_request{s}.json").read_text(encoding="utf-8"))]
    out: dict[str, Any] = {"apps": apps, "only_150": only_150 and not figure7, "figure7": figure7, "requests": len(kept)}
    for key in ("calls", "app_ms", "ml_ms", "db_ms", "total_ms", "rows_read", "pages"):
        out[key] = {"c1_median": st.median(x["c1"][key] for x in kept),
                    "c2_median": st.median(x["c2"][key] for x in kept),
                    "c1_more": sum(x["c1"][key] > x["c2"][key] for x in kept)}
    (OUT / "server_load" / f"pooled{s}.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"{'+'.join(apps)}: {len(kept)} requests")
    for key in ("calls", "app_ms", "ml_ms", "db_ms", "total_ms", "rows_read", "pages"):
        v = out[key]
        print(f"  {key:10s} median c1 {v['c1_median']:10.1f}  c2 {v['c2_median']:10.1f}   c1 more in "
              f"{v['c1_more']}/{len(kept)}")
    return out


def down(app: str) -> None:
    pool = load_pool(app)
    f = folder(app)
    if (f / "stack.json").exists():
        meta = json.loads((f / "stack.json").read_text(encoding="utf-8"))
        pool.down(meta["instances"], meta["template"])
    pool.stack_down()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("up", "idle", "run", "summary", "down"):
        sub.add_parser(name).add_argument("--app", required=True, choices=sorted(POOLS))
    sub.choices["up"].add_argument("--tag", default="e2wger", help="the driver's tag: runs/<tag>/<app>/<c> holds the "
                                                                   "copy locks")
    sub.choices["idle"].add_argument("--seconds", type=float, default=60)
    r = sub.choices["run"]
    r.add_argument("--date", required=True, help="the grading folders' date: runs/<app>-<c>-<date>")
    r.add_argument("--reps", type=int, default=3)
    r.add_argument("--only", nargs="+")
    sub.choices["summary"].add_argument("--date", required=True, help="the grading folders' date")
    sub.choices["summary"].add_argument("--every", action="store_true", help="every request both solved, not the 150")
    sub.choices["summary"].add_argument("--figure7", action="store_true", help="Figure 7's population (figure7_cids)")
    p = sub.add_parser("pooled")
    p.add_argument("--apps", nargs="+", required=True, choices=sorted(POOLS))
    p.add_argument("--every", action="store_true", help="the summaries over every request both solved")
    p.add_argument("--figure7", action="store_true", help="the summaries over Figure 7's population")
    a = ap.parse_args(argv)
    if a.cmd == "up":
        up(a.app, a.tag)
    elif a.cmd == "idle":
        idle(a.app, a.seconds)
    elif a.cmd == "run":
        run(a.app, a.date, a.reps, a.only)
    elif a.cmd == "summary":
        summary(a.app, a.date, only_150=not a.every, figure7=a.figure7)
    elif a.cmd == "pooled":
        pooled(a.apps, only_150=not a.every, figure7=a.figure7)
    else:
        down(a.app)
    return 0


if __name__ == "__main__":
    sys.exit(main())
