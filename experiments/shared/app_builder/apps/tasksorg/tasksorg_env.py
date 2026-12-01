"""Tasks.org on casablanca: the Android app of one release on an emulator, and a PostgreSQL mirror of its SQLite database
that a port of the release is built on. It is each release's deploy.env (the folder's pg_env.py runs it for that
release), as wger_env.py is wger's.

Tasks.org is an app on the user's phone: no server, no PostgreSQL. Its state is a SQLite file, `database`, in the app's
data folder (Room since 6.x; Astrid's own tables at 4.6.8), and a SharedPreferences file for the settings. Another
program on the phone reaches it through what the release exports (a content provider, a broadcast receiver, an
activity), which the release's api/operations.jsonl lists. So:

  - the original app is the release's APK (an official release: 4.6.8 from the project's GitHub releases, 8.7.1 from
    F-Droid, which builds it from the tag) on an Android 10 emulator (x86_64, Google APIs, adb root), one emulator per
    instance (SLOT), booted from a read-only AVD so that any number can run at once;
  - what another program does with the app is done by a small program on the same device (helper/, bridge.apk): an HTTP
    server on the device's loopback, one route per way the release is opened (ContentResolver.query, a Tasker
    FIRE_SETTING broadcast with its bundle, the Gmail AUTO_SEND intent), reached from the host through `adb forward`;
  - the port's "original app's database" is the mirror: PostgreSQL 16 tables with the SQLite tables' names and columns
    (INTEGER is bigint, TEXT text, REAL double precision; a primary key is a bigserial), made from a freshly
    installed app's own SQLite schema. A twin run starts both copies from the same mirror database: the original side
    is `load` (the mirror's rows into the app's SQLite file, the app stopped and started again over it), the operation
    through the bridge, `settle` and `dump` (the app's SQLite rows into the mirror). The file the app keeps its
    settings in is the template's too and is put back at each load.

    python3 -I <release>/pg_env.py up                start the release's PostgreSQL 16, make the mirror's tables from
                                                     a fresh install's schema, and keep that install's files (the
                                                     template zero: the app as a new user finds it)
    python3 -I <release>/pg_env.py check             the emulator answers the bridge and the mirror has its tables
    python3 -I <release>/pg_env.py dump              write <release>/pg_setup.sql (the mirror's schema, no rows)
    python3 -I <release>/pg_env.py columns           write <release>/db_columns.json, {table: [columns]}
    python3 -I <release>/pg_env.py snapshot NAME     the mirror's database NAME with the fresh install's rows
    python3 -I <release>/pg_env.py serve DB [NOW]    load database DB into the instance's emulator (SLOT 0) and set the
                                                     device clock to NOW (ISO 8601 with its offset)
    python3 -I <release>/pg_env.py down              stop the emulators and the PostgreSQL container

Also (the pool's and the port's building blocks; the first argument is the release's tag):
    emu-up TAG SLOT | emu-down SLOT | load TAG SLOT SQLITE_FILE [NOW] | pull TAG SLOT OUT_FILE

Time. The emulator's clock cannot be stopped as libfaketime stops the other apps' (Android has no such preload for an
app), so a load sets the device's date and time zone and the clock then runs: the runs of a day's data take minutes, and
the app reads dates as days (a due date) or minutes (a due time). The difference from the other apps (a stopped clock) is
recorded in results.md (the Tasks.org section). The time zone is America/Los_Angeles, the facts' zone.

The commands run on casablanca (where the code is deployed, ../../casablanca.py); run from another machine each goes
to casablanca over ssh.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
import socket
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOST = "casablanca"
ON_HOST = socket.gethostname() == HOST
ROOT = "/data/users/hyunwoojung/app-builder/tasksorg"
SDK = "/home/hyunwoojung/Android/Sdk"
ADB = f"{SDK}/platform-tools/adb"
EMULATOR = f"{SDK}/emulator/emulator"
AVD = "tasksorg29"  # Android 10 (API 29), Google APIs x86_64: created by `avdmanager create avd` (README, Tasks.org)
PKG = "org.tasks"
BRIDGE_PKG = "com.dataact.bridge"
ZONE = "America/Los_Angeles"
FIRST_CONSOLE, BRIDGE_PORT_0 = 5600, 19750  # slot s: emulator console 5600 + 2s (adb port +1), bridge on host 19750 + s
OWNER, DATABASE = "tasks_owner", "tasksorg"
SLOT = {"8.7.1": 0, "4.6.8": 1}  # the emulator slot of a release's port work (twin runs, step 1's writes): two ports at once
SKIP_TABLES = {"android_metadata", "sqlite_sequence", "room_master_table"}


@dataclass(frozen=True)
class Release:
    tag: str
    key: str
    apk: str
    note: str

    @property
    def app_json(self) -> dict:
        return json.loads((HERE / self.tag / "app.json").read_text(encoding="utf-8"))

    @property
    def db_port(self) -> int:
        return int(self.app_json["deploy"]["cluster"]["port"])

    @property
    def secrets(self) -> str:
        return str(Path(self.app_json["deploy"]["cluster"]["password_file"]).parent)


RELEASES = {
    "8.7.1": Release("8.7.1", "tso871", "org.tasks_713.apk",
                     "F-Droid's build of the tag (versionCode 713): the Room database, Astrid2TaskProvider"),
    "4.6.8": Release("4.6.8", "tso468", "astrid-4.6.8-x86_64.apk",
                     "the project's GitHub release astrid-4.6.8.apk with its ARM voice-note encoder library replaced by "
                     "an empty x86_64 one of the same name (the emulator refuses an APK whose only libraries are ARM) and "
                     "re-signed (make_apk_468.sh)"),
}


def release(tag: str) -> Release:
    if tag not in RELEASES:
        raise SystemExit(f"tasksorg_env.py: no release {tag!r} (known: {', '.join(RELEASES)})")
    return RELEASES[tag]


# ── running commands on casablanca ────────────────────────────────────────────────────────────────────────────────
def ssh(command: list[str] | str, *, stdin: str | bytes | None = None, timeout: int = 1800, check: bool = True,
        binary: bool = False):
    """One command on casablanca, run here when this runs there and over ssh otherwise; its output, or exit."""
    remote = command if isinstance(command, str) else shlex.join(command)
    args = (["bash", "-c", remote] if ON_HOST else
            ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", "-o", "ControlMaster=auto",
             "-o", "ControlPath=~/.ssh/cm-%r@%h:%p", "-o", "ControlPersist=10m", HOST, remote])
    done = subprocess.run(args, input=stdin, capture_output=True, text=not binary, timeout=timeout)
    if done.returncode != 0 and check:
        err = done.stderr if binary is False else done.stderr.decode("utf-8", "replace")
        out = done.stdout if binary is False else done.stdout.decode("utf-8", "replace")
        sys.stderr.write(out[-3000:] + err[-3000:])
        raise SystemExit(f"tasksorg_env.py: {args[-1][:100]!r} failed with exit {done.returncode}")
    return done.stdout


def sh(script: str, timeout: int = 1800) -> str:
    return ssh(["bash", "-s"], stdin="set -euo pipefail\n" + script, timeout=timeout)


# ── an emulator: one instance of the original app ─────────────────────────────────────────────────────────────────
def console(slot: int) -> int:
    return FIRST_CONSOLE + 2 * slot


def serial(slot: int) -> str:
    return f"127.0.0.1:{console(slot) + 1}"


def bridge_port(slot: int) -> int:
    return BRIDGE_PORT_0 + slot


def adb(slot: int, *args: str, check: bool = True, timeout: int = 300) -> str:
    return ssh([ADB, "-s", serial(slot), *args], check=check, timeout=timeout)


def adb_shell(slot: int, script: str, check: bool = True, timeout: int = 300) -> str:
    return ssh([ADB, "-s", serial(slot), "shell", script], check=check, timeout=timeout)


def emu_up(tag: str, slot: int, memory: int = 2048, cores: int = 2) -> None:
    """Boot the emulator of SLOT (read-only AVD, no window, no snapshot), install the release's APK and the bridge as
    a third-party app would be installed, start the bridge and forward its port to the host's 19750 + SLOT."""
    r = release(tag)
    port = console(slot)
    log = f"{ROOT}/emu/s{slot}.log"
    script = f"""mkdir -p {ROOT}/emu
if ! pgrep -f '[q]emu-system.*-port {port} ' >/dev/null; then
  nohup {EMULATOR} -avd {AVD} -port {port} -read-only -no-window -no-audio -no-snapshot -no-boot-anim \\
    -gpu swiftshader_indirect -memory {memory} -cores {cores} > {log} 2>&1 < /dev/null &
fi
b=
for i in $(seq 1 120); do
  {ADB} connect 127.0.0.1:{port + 1} >/dev/null 2>&1 || true
  b=$({ADB} -s {serial(slot)} shell getprop sys.boot_completed 2>/dev/null | tr -d '\\r' || true)
  [ "$b" = 1 ] && break
  sleep 2
done
[ "$b" = 1 ] || {{ echo "slot {slot}: no boot"; exit 1; }}
"""
    sh(script)
    adb(slot, "root")
    time.sleep(2)
    sh(f"{ADB} connect {serial(slot)} >/dev/null; for i in $(seq 1 20); do {ADB} -s {serial(slot)} shell id | grep -q uid=0 && break; sleep 1; done")
    # many emulators booting at once (a pool of 24) answer sys.boot_completed before the package service does: an
    # install then dies with "Broken pipe", so wait for the service and try an install again a few times
    sh(f"for i in $(seq 1 90); do {ADB} -s {serial(slot)} shell pm path android 2>/dev/null | grep -q package: && exit 0; sleep 2; done; "
       f"echo 'slot {slot}: the package service does not answer'; exit 1")

    def install(apk: str) -> None:
        for attempt in range(5):
            try:
                adb(slot, "install", "-g", apk)
                return
            except Exception:  # noqa: BLE001  (the package service was still starting)
                if attempt == 4:
                    raise
                time.sleep(6)

    have = adb_shell(slot, f"dumpsys package {PKG} | grep -m1 versionName=", check=False).strip()
    if have != f"versionName={r.tag}":  # nothing, or the other release: a clean install of this one
        adb_shell(slot, f"pm uninstall {PKG} >/dev/null 2>&1; true", check=False)
        install(f"{ROOT}/apks/{r.apk}")
    if not adb_shell(slot, f"pm path {BRIDGE_PKG}", check=False).strip():
        install(f"{ROOT}/helper/bridge.apk")
    adb_shell(slot, f"appops set {BRIDGE_PKG} SYSTEM_ALERT_WINDOW allow; cmd deviceidle whitelist +{BRIDGE_PKG}; "
                    "settings put global auto_time 0; settings put global auto_time_zone 0; "
                    "settings put global window_animation_scale 0; settings put global transition_animation_scale 0; "
                    "settings put global animator_duration_scale 0; "
                    # a job the app queues for itself (the JobIntentService behind a Tasker broadcast) must not wait in
                    # an app-standby bucket: without this it ran minutes later, when something else woke the app
                    f"settings put global app_standby_enabled 0; settings put global adaptive_battery_management_enabled 0; "
                    f"cmd deviceidle whitelist +{PKG}; am set-standby-bucket {PKG} active")
    adb_shell(slot, f"am start-foreground-service -n {BRIDGE_PKG}/.BridgeService")
    # a forward left by an emulator that is gone holds the port (adb: "cannot bind listener"): take it first
    sh(f"{ADB} forward --remove tcp:{bridge_port(slot)} >/dev/null 2>&1 || true; "
       f"{ADB} -s {serial(slot)} forward tcp:{bridge_port(slot)} tcp:8080")
    wait_bridge(slot)


def wait_bridge(slot: int, seconds: int = 60) -> None:
    url = f"http://127.0.0.1:{bridge_port(slot)}/ping"
    sh(f"for i in $(seq 1 {seconds}); do curl -sf -m 3 -X POST {url} >/dev/null && exit 0; sleep 1; done; echo 'bridge of slot {slot} does not answer'; exit 1")


def emu_down(slot: int) -> None:
    """The slot's emulator process ended (the pattern's bracket keeps pkill from matching this command's own shell)."""
    ssh([ADB, "disconnect", serial(slot)], check=False)
    ssh(f"pkill -f '[q]emu-system.*-port {console(slot)} '; for i in $(seq 1 30); do pgrep -f '[q]emu-system.*-port {console(slot)} ' "
        f">/dev/null || exit 0; sleep 1; done; pkill -9 -f '[q]emu-system.*-port {console(slot)} '; true", check=False)


def set_clock(slot: int, now: dt.datetime | None, zone: str = ZONE) -> None:
    """The device's time zone and clock at NOW (it runs on from there): `date` takes MMDDhhmmYYYY.ss in the zone."""
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(__import__("zoneinfo").ZoneInfo(zone))
    adb_shell(slot, f"service call alarm 3 s16 {zone} >/dev/null; setprop persist.sys.timezone {zone}; "
                    f"date {now:%m%d%H%M%Y.%S} >/dev/null")


def stop_app(slot: int) -> None:
    adb_shell(slot, f"am force-stop {PKG}")


DB_DIR = f"/data/data/{PKG}/databases"
PREFS = f"/data/data/{PKG}/shared_prefs/org.tasks_preferences.xml"


def push_files(slot: int, db: str, prefs: str | None) -> None:
    """The app's SQLite file (and its settings file) replaced by the files DB (and PREFS) on casablanca, the app
    stopped while it is done, owned by the app's user."""
    stop_app(slot)
    adb(slot, "push", db, "/data/local/tmp/ts.db")
    cmds = [f"U=$(stat -c %u:%g /data/data/{PKG})",  # the folders a release makes when it first runs (4.6.8 has none yet)
            f"mkdir -p {DB_DIR} /data/data/{PKG}/shared_prefs", f"chown $U {DB_DIR} /data/data/{PKG}/shared_prefs",
            f"chmod 771 {DB_DIR} /data/data/{PKG}/shared_prefs", f"rm -f {DB_DIR}/database*",
            f"cp /data/local/tmp/ts.db {DB_DIR}/database",
            f"chown $U {DB_DIR}/database", f"chmod 660 {DB_DIR}/database"]
    if prefs:
        adb(slot, "push", prefs, "/data/local/tmp/ts.prefs.xml")
        cmds += [f"cp /data/local/tmp/ts.prefs.xml {PREFS}", f"chown $U {PREFS}", f"chmod 660 {PREFS}"]
    cmds += [f"restorecon -R /data/data/{PKG} 2>/dev/null; true"]
    adb_shell(slot, "; ".join(cmds))


def pending_broadcasts(slot: int) -> int:
    """Broadcasts to the app that the system still holds, not yet delivered to every receiver: the ones in a queue's
    "Active"/"In-Flight" records and its "Pending" list, not the "Historical" ones (an ordered broadcast waits for the
    app's process to start and for each receiver in turn, and the first start of the app after a boot takes many
    seconds)."""
    n, live = 0, False
    for line in adb_shell(slot, "dumpsys activity broadcasts", check=False).splitlines():
        if re.search(r"Historical", line):
            live = False
        elif re.search(r"(Active|In-Flight) .*Broadcast.* #\d+:|Pending broadcast", line):
            live = True
        elif live and re.search(r"BroadcastRecord\{\w+ u0 (org\.tasks\.|com\.twofortyfouram)", line):
            n += 1
    return n


def quiesce(slot: int, limit: float = 60.0) -> None:
    """Wait until the system has delivered every broadcast it holds for the app, so the app's rows are final."""
    deadline = time.monotonic() + limit
    while pending_broadcasts(slot) and time.monotonic() < deadline:
        time.sleep(0.5)


def checkpoint(slot: int) -> None:
    """The app's WAL written into its SQLite file (the app keeps a -wal file next to it since 6.x)."""
    adb_shell(slot, f"sqlite3 {DB_DIR}/database 'PRAGMA wal_checkpoint(TRUNCATE)' >/dev/null 2>&1; true")


def pull(slot: int, out: str) -> None:
    """The app's SQLite file as it is now (checkpointed) in OUT on casablanca."""
    checkpoint(slot)
    ssh([ADB, "-s", serial(slot), "pull", f"{DB_DIR}/database", out])


def fresh_dir(tag: str) -> str:
    return f"{ROOT}/fresh/{tag}"


def make_fresh(tag: str, slot: int = 0) -> None:
    """The template zero: a new emulator with the release installed, the app started once so that it makes its own
    database and settings, and those files kept. The mirror's tables are made from them."""
    emu_up(tag, slot)
    stop_app(slot)
    adb_shell(slot, f"pm uninstall {PKG} >/dev/null 2>&1; true", check=False)  # not `pm clear`: a release before Android's
    adb(slot, "install", "-g", f"{ROOT}/apks/{release(tag).apk}")             # runtime permissions then asks to review them
    adb_shell(slot, f"monkey -p {PKG} -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1; sleep 15; am force-stop {PKG}")
    d = fresh_dir(tag)
    sh(f"mkdir -p {d}")
    pull(slot, f"{d}/database")
    ssh([ADB, "-s", serial(slot), "pull", PREFS, f"{d}/org.tasks_preferences.xml"], check=False)


# ── the mirror: the SQLite tables as PostgreSQL tables ────────────────────────────────────────────────────────────
def sqlite_tables(db: str) -> dict[str, dict]:
    """{table: {"columns": [(name, type, notnull, pk)], "sql": create statement}} of the app's tables, in the SQLite
    file DB (an app table is any but Android's and Room's own)."""
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out = {}
    for name, sql in c.execute("SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY rowid"):
        if name in SKIP_TABLES or name.startswith("sqlite_"):
            continue
        cols = [(r[1], (r[2] or "TEXT").upper(), bool(r[3]), bool(r[5])) for r in c.execute(f"PRAGMA table_info('{name}')")]
        out[name] = {"columns": cols, "sql": sql, "indexes": [(n, s) for n, s in c.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (name,))]}
    c.close()
    return out


PG_TYPE = {"INTEGER": "bigint", "TEXT": "text", "REAL": "double precision", "BLOB": "bytea", "NUMERIC": "numeric"}


def ident(n: str) -> str:
    return '"' + n.replace('"', '""') + '"'


def index_columns(text: str) -> str:
    """An index's column list as PostgreSQL takes it: each name quoted (the app's names are mixed case)."""
    out = []
    for part in text.split(","):
        name, _, rest = part.strip().partition(" ")
        out.append(ident(name.strip('`"[]')) + (" " + rest if rest else ""))
    return ", ".join(out)


def mirror_ddl(tables: dict[str, dict]) -> str:
    """CREATE TABLE and CREATE INDEX statements of the mirror (schema public, owned by tasks_owner)."""
    out = [f"DO $o$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN CREATE ROLE {OWNER} NOLOGIN; END IF; END $o$;"]
    for t, d in tables.items():
        cols = []
        pks = [c for c in d["columns"] if c[3]]
        for name, typ, notnull, pk in d["columns"]:
            pgt = PG_TYPE.get(typ, "text")
            if pk and len(pks) == 1 and typ == "INTEGER":
                cols.append(f"{ident(name)} bigserial PRIMARY KEY")  # a default from a sequence, as the app's AUTOINCREMENT gives one
            else:
                cols.append(f"{ident(name)} {pgt}" + (" NOT NULL" if notnull else ""))
        out.append(f"CREATE TABLE public.{ident(t)} ({', '.join(cols)});")
        out.append(f"ALTER TABLE public.{ident(t)} OWNER TO {OWNER};")
        for iname, isql in d["indexes"]:
            if isql.upper().startswith("CREATE UNIQUE"):
                m = re.search(r"\((.*)\)", isql)
                cols_sql = index_columns(m.group(1))
                out.append(f"CREATE UNIQUE INDEX {ident(t + '_' + iname)} ON public.{ident(t)} ({cols_sql});")
            else:
                m = re.search(r"\((.*)\)", isql)
                cols_sql = index_columns(m.group(1))
                out.append(f"CREATE INDEX {ident(t + '_' + iname)} ON public.{ident(t)} ({cols_sql});")
    return "\n".join(out) + "\n"


def sqlite_rows(db: str, tables: dict[str, dict]) -> dict[str, list[tuple]]:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out = {t: list(c.execute(f"SELECT {', '.join(ident(n) for n, *_ in d['columns'])} FROM {ident(t)} ORDER BY 1"))
           for t, d in tables.items()}
    c.close()
    return out


# ── the mirror's PostgreSQL ───────────────────────────────────────────────────────────────────────────────────────
def cluster_password(r: Release) -> str:
    return ssh(f"cat {r.secrets}/pg_password").strip()


def psql(r: Release, sql: str, db: str = "postgres", stdin: str | None = None) -> str:
    return ssh(["docker", "exec", "-i", f"{r.key}-db", "psql", "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1",
                "-qtA", *(["-c", sql] if stdin is None else [])], stdin=stdin).strip()


def up(r: Release) -> None:
    """The template zero (a fresh install's files) and the mirror made from it."""
    make_fresh(r.tag, SLOT[r.tag])
    emu_down(SLOT[r.tag])
    mirror_stack(r)


def mirror_stack(r) -> None:  # noqa: ANN001 - a Release, or the pool's (tag, key, db_port, secrets)
    """The release's PostgreSQL 16 container (key, port and secrets folder of R) with the mirror database made from the
    fresh install's schema and holding its rows."""
    sh(f"""mkdir -p {r.secrets} && chmod 700 {r.secrets}
[ -f {r.secrets}/pg_password ] || (umask 077; head -c 24 /dev/urandom | base64 | tr -d '/+=' > {r.secrets}/pg_password)
if ! docker ps --format '{{{{.Names}}}}' | grep -qx {r.key}-db; then
  docker rm -f {r.key}-db >/dev/null 2>&1 || true
  docker run -d --name {r.key}-db -p 127.0.0.1:{r.db_port}:5432 -e POSTGRES_PASSWORD="$(cat {r.secrets}/pg_password)" \\
    postgres:16 -c max_prepared_transactions=100 -c max_connections=1000 >/dev/null
  until docker exec {r.key}-db pg_isready -q -U postgres; do sleep 1; done; sleep 2
fi""")
    tables = sqlite_tables(f"{fresh_dir(r.tag)}/database")
    psql(r, f"DO $o$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN CREATE ROLE {OWNER} NOLOGIN; END IF; END $o$")
    psql(r, f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
    psql(r, f"CREATE DATABASE {DATABASE} OWNER {OWNER}")
    psql(r, "", db=DATABASE, stdin=mirror_ddl(tables))
    load_rows(r, DATABASE, sqlite_rows(f"{fresh_dir(r.tag)}/database", tables), tables)
    print(f"mirror of {r.tag}: {len(tables)} tables")


def snapshot(r: Release, name: str) -> None:
    psql(r, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
    psql(r, f"CREATE DATABASE {name} TEMPLATE {DATABASE} OWNER {OWNER}")


def load_rows(r: Release, db: str, rows: dict[str, list[tuple]], tables: dict[str, dict]) -> None:
    """Replace every row of the mirror database DB by ROWS (what a dump of the app's SQLite file read)."""
    lines = ["BEGIN;"]
    for t, d in tables.items():
        names = ", ".join(ident(n) for n, *_ in d["columns"])
        lines.append(f"DELETE FROM public.{ident(t)};")
        if rows.get(t):
            lines.append(f"COPY public.{ident(t)} ({names}) FROM STDIN;")
            for row in rows[t]:
                lines.append("\t".join(copy_value(v) for v in row))
            lines.append("\\.")
    for t, d in tables.items():
        pk = [n for n, _, _, p in d["columns"] if p]
        if len(pk) == 1:
            lines.append(f"SELECT setval(pg_get_serial_sequence('public.{ident(t)}', '{pk[0]}'), "
                         f"greatest((SELECT max({ident(pk[0])}) FROM public.{ident(t)}), 1), "
                         f"(SELECT count(*) > 0 FROM public.{ident(t)}));")
    lines.append("COMMIT;")
    psql(r, "", db=db, stdin="\n".join(lines) + "\n")


def copy_value(v: object) -> str:
    if v is None:
        return "\\N"
    if isinstance(v, bytes):
        return "\\\\x" + v.hex()
    s = str(v)
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def pg_rows(r: Release, db: str, tables: dict[str, dict]) -> dict[str, list[tuple]]:
    """The mirror database DB's rows as the SQLite file takes them (text, integers, floats, NULL)."""
    out: dict[str, list[tuple]] = {}
    for t, d in tables.items():
        names = ", ".join(ident(n) for n, *_ in d["columns"])
        raw = psql(r, f"COPY (SELECT {names} FROM public.{ident(t)} ORDER BY 1) TO STDOUT", db=db)
        rows = []
        for line in raw.split("\n") if raw else []:
            vals = []
            for (n, typ, *_), cell in zip(d["columns"], line.split("\t")):
                if cell == "\\N":
                    vals.append(None)
                else:
                    cell = (cell.replace("\\t", "\t").replace("\\n", "\n").replace("\\r", "\r").replace("\\\\", "\\"))
                    vals.append(int(cell) if typ == "INTEGER" else float(cell) if typ == "REAL" else cell)
            rows.append(tuple(vals))
        out[t] = rows
    return out


def sqlite_from_rows(tag: str, rows: dict[str, list[tuple]], out: str) -> None:
    """A SQLite file for the release with the app's tables holding ROWS: the fresh install's file (its schema, its Room
    identity, its metadata) emptied and filled."""
    src = f"{fresh_dir(tag)}/database"
    sh(f"cp {src} {out}")
    c = sqlite3.connect(out)
    tables = sqlite_tables(src)
    for t, d in tables.items():
        c.execute(f"DELETE FROM {ident(t)}")
        names = ", ".join(ident(n) for n, *_ in d["columns"])
        marks = ", ".join("?" for _ in d["columns"])
        if rows.get(t):
            c.executemany(f"INSERT INTO {ident(t)} ({names}) VALUES ({marks})", rows[t])
    c.execute("DELETE FROM sqlite_sequence WHERE name NOT IN (SELECT name FROM sqlite_master)")
    c.commit()
    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    c.close()


def load(r: Release, slot: int, db: str, now: dt.datetime | None, fresh_prefs: bool = True) -> None:
    """Mirror database DB into the instance of SLOT (its app stopped, its SQLite file replaced, the clock set)."""
    tables = sqlite_tables(f"{fresh_dir(r.tag)}/database")
    out = f"{ROOT}/tmp/load-s{slot}.db"
    sh(f"mkdir -p {ROOT}/tmp")
    sqlite_from_rows(r.tag, pg_rows(r, db, tables), out)
    push_files(slot, out, f"{fresh_dir(r.tag)}/org.tasks_preferences.xml" if fresh_prefs else None)
    set_clock(slot, now)


def dump(r: Release, slot: int, db: str) -> None:
    """The instance's SQLite rows into the mirror database DB."""
    local = f"{ROOT}/tmp/dump-s{slot}.db"
    sh(f"mkdir -p {ROOT}/tmp")
    pull(slot, local)
    tables = sqlite_tables(f"{fresh_dir(r.tag)}/database")
    load_rows(r, db, sqlite_rows(local, tables), tables)


# ── the commands ──────────────────────────────────────────────────────────────────────────────────────────────────
def check(r: Release) -> None:
    n = psql(r, "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'", db=DATABASE)
    print(f"mirror {r.tag}: {n} tables")


def write_schema(r: Release) -> None:
    out = ssh(["docker", "exec", f"{r.key}-db", "pg_dump", "-U", "postgres", "--schema-only", "--no-privileges", "-d", DATABASE])
    body = "\n".join(l for l in out.splitlines() if not l.startswith("\\restrict") and not l.startswith("\\unrestrict"))
    head = (f"-- Tasks.org {r.tag}'s mirror on PostgreSQL 16: the tables of the app's SQLite file as tasks_owner's tables, no rows.\n"
            f"-- Made by apps/tasksorg/{r.tag}/pg_env.py dump.\nDO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') "
            f"THEN CREATE ROLE {OWNER} NOLOGIN; END IF; END $owner$;\n")
    ddl = head + body + "\nRESET ALL;\n"
    ddl = ddl.replace("CREATE TABLE ", f"CREATE TABLE ").replace("ALTER TABLE", "ALTER TABLE")
    (HERE / r.tag / "pg_setup.sql").write_text(ddl, encoding="utf-8")


def write_columns(r: Release) -> None:
    tables = sqlite_tables(f"{fresh_dir(r.tag)}/database") if ON_HOST else None
    if tables is None:
        raise SystemExit("tasksorg_env.py columns reads the fresh install's file: run it on casablanca")
    (HERE / r.tag / "db_columns.json").write_text(
        json.dumps({t: [c[0] for c in d["columns"]] for t, d in tables.items()}, indent=1) + "\n", encoding="utf-8")


def down(r: Release) -> None:
    for s in range(0, 40):
        emu_down(s)
    ssh(f"docker rm -f {r.key}-db", check=False)


def main(tag: str, argv: list[str]) -> int:
    r = release(tag)
    plain = {"up": up, "check": check, "dump": write_schema, "columns": write_columns, "down": down}
    if len(argv) == 2 and argv[1] in plain:
        plain[argv[1]](r)
        return 0
    if len(argv) == 3 and argv[1] == "snapshot":
        snapshot(r, argv[2])
        return 0
    if len(argv) in (3, 4) and argv[1] == "serve":
        emu_up(tag, SLOT[tag])
        load(r, SLOT[tag], argv[2], dt.datetime.fromisoformat(argv[3]) if len(argv) == 4 else None)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    # tasksorg_env.py <release> <command> ...   (the folder's pg_env.py passes its own release)
    if len(sys.argv) >= 3 and sys.argv[1] in RELEASES:
        sys.exit(main(sys.argv[1], sys.argv[1:2] + sys.argv[2:]))
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "emu-up":
        emu_up(sys.argv[2], int(sys.argv[3]))
    elif cmd == "emu-down":
        emu_down(int(sys.argv[2]))
    elif cmd == "load":
        load(release(sys.argv[2]), int(sys.argv[3]), sys.argv[4],
             dt.datetime.fromisoformat(sys.argv[5]) if len(sys.argv) > 5 else None)
    elif cmd == "pull":
        pull(int(sys.argv[3]), sys.argv[4])
    else:
        print(__doc__)
        sys.exit(2)
