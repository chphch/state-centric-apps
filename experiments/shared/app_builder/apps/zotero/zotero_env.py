"""Zotero on casablanca, headless, with a PostgreSQL 16 mirror of its profile: the original app a port of release 1.0.0 or
3.0.8 needs (experiment 1's Zotero, ../../../../story_success/README.md). It is each release's deploy.env (the folder's
pg_env.py runs it): step 2 builds its examples' databases from the mirror's tables (`rule_checker.py --setup
pg_setup.sql`), and step 4's twin copies (../../runtime_tester.py) change one copy through the app (adapter.py) and the
other through our agent interface. The design is Joplin's (../joplin/joplin_env.py): the state is a SQLite file the
app keeps in its user's profile, the PostgreSQL database is its home for the port, the profile a working copy.

    python3 -I <release>/pg_env.py up        build the images when they are not there, start PostgreSQL 16, make the
                                             blank profile by starting the release once and quitting it, make the mirror's
                                             tables from the file's schema and load the blank profile's rows into them
    python3 -I <release>/pg_env.py check     the mirror's table count, and the app answering from a profile pushed from it
    python3 -I <release>/pg_env.py dump      write <release>/pg_setup.sql, then check it builds in a new database
    python3 -I <release>/pg_env.py columns   write <release>/db_columns.json, {table: [columns]}
    python3 -I <release>/pg_env.py snapshot NAME   copy the baseline database `zotero` to NAME: a twin run's template
    python3 -I <release>/pg_env.py serve DB [NOW]  push database DB's rows into a new profile and start the app over it;
                                             with NOW (ISO 8601 with its offset) the app's clock stands still at that moment
    python3 -I <release>/pg_env.py pull DB   write the served profile's rows into database DB (adapter.py settle)
    python3 -I <release>/pg_env.py down      remove the containers, the volume and the secrets

The app. Zotero is a Firefox extension. 3.0.8 runs from its source checkout (src/3.0.8, made by prepare_src.py) in
Firefox 12, the newest Firefox its install.rdf allows that this container runs; 1.0.0 was written for Firefox 2, which exits at
start in this container (as does Firefox 3.6), so it runs in Firefox 12 from a copy of its source with the changes Firefox 4 forces
(prepare_src.py's COMPAT; Zotero's behaviour is not changed). Both run in the image images/ makes (Firefox under a virtual
display, libfaketime, an HTTP door), with two extensions: Zotero, and the bridge (bridge/): the way an outside extension
reaches the internal objects Zotero hands to extensions (the experiment's condition 1 API), as a loopback socket that runs a JavaScript
call on the Zotero object (`Components.classes['@zotero.org/Zotero;1'].getService(Ci.nsISupports).wrappedJSObject`) and
answers its result as JSON. proxy.py is the container's door: POST /bridge with the token, and the release's own connector
HTTP server (3.0.8 only) behind the same token. The app has no credential of its own; the token is a file in the secrets
folder.

Why a mirror, and what is mirrored: mirror.py's header. There is no per-user data: the profile is the single user (the
port's user 1). Time: the container runs in UTC; libfaketime stops the app's clock at the run's moment (FAKETIME,
monotonic clocks left alone). Network: the container resolves no name (--dns), so a call the app makes out fails closed.

What runs where. Everything is on casablanca and listens on 127.0.0.1 only. A release has its own PostgreSQL 16
(container <key>-db, superuser postgres, `max_prepared_transactions` on) and one app container <key>-app on APP_PORT, run as the
host user. Profiles are in the secrets folder (~/.cache/zotero-<tag>, mode 700): the blank profile and `serving/`, the one the
app container serves. The passwords and the token are drawn at `up`; nothing secret is written to this repository.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import shlex
import socket
import subprocess
import sys
import dataclasses
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:  # apps/, where pg_clock.py is
    sys.path.insert(0, str(HERE.parent))
import pg_clock  # noqa: E402
HOST = "casablanca"
ON_HOST = socket.gethostname() == HOST  # running on casablanca: commands run here, without ssh
BUILD = "/data/users/hyunwoojung/work/app-builder/build"  # build contexts, made again each build
ROOT = "/data/users/hyunwoojung/app-builder/zotero"  # src/<tag>: prepare_src.py's sources
TIME_ZONE = "UTC"
DATABASE, OWNER = "zotero", "zotero_owner"
LOADED = "zotero_env: the mirror of the blank profile is in"  # the database's comment once up has made it
BASE_IMAGE = "zotero-ff12"
START_WAIT = 180  # seconds a start may take until the bridge answers
EXTENSION_ID, BRIDGE_ID = "zotero@chnm.gmu.edu", "zotero-bridge@dataact.local"
PREFS = {  # the profile's user.js
    "extensions.autoDisableScopes": 0, "extensions.enabledScopes": 15, "extensions.update.enabled": False,
    "app.update.enabled": False, "browser.shell.checkDefaultBrowser": False, "browser.startup.page": 0,
    "browser.rights.3.shown": True, "datareporting.healthreport.uploadEnabled": False,
    "network.dns.disableIPv6": True, "network.proxy.type": 0, "browser.safebrowsing.enabled": False,
    "browser.safebrowsing.malware.enabled": False, "extensions.blocklist.enabled": False,
    "extensions.zotero.httpServer.enabled": True, "extensions.zotero.automaticScraperUpdates": False,
    "extensions.zotero.firstRun2": False, "extensions.zotero.firstRunGuidance": False,
    "extensions.zotero.lastVersion": "", "extensions.zotero.trashAutoEmptyDays": 0, "zoteroBridge.zoteroDir": "/zotero", "toolkit.telemetry.enabled": False,
}


@dataclass(frozen=True)
class Release:
    tag: str  # the release (app.json's release and version)
    key: str  # the containers' prefix
    app_port: int  # the HTTP door on casablanca's loopback
    source: str  # the Zotero source folder under ROOT/src that Firefox loads as the extension
    version: str  # what Zotero.version answers (the 1.0.0 shim answers the pref; 3.0.8 reads its install.rdf)
    int_values: bool = True  # 3.0.8 stores a whole-number value as an SQLite integer and looks it up so; 1.0.0 always as text

    @property
    def app_json(self) -> dict:
        return json.loads((HERE / self.tag / "app.json").read_text(encoding="utf-8"))

    @property
    def db_port(self) -> int:
        return int(self.app_json["deploy"]["cluster"]["port"])

    @property
    def secrets(self) -> str:
        """The secrets' folder on casablanca: the one app.json's deploy.cluster.password_file is in."""
        return str(Path(self.app_json["deploy"]["cluster"]["password_file"]).parent)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.app_port}"

    @property
    def image(self) -> str:
        """The environment's image: its tag is a hash of what it is built from (the base image's Dockerfile, the door
        and the start script), so a change builds a new image."""
        h = hashlib.sha256(b"")
        for f in sorted((HERE / "images").glob("*")):
            h.update(f.name.encode() + f.read_bytes())
        return f"zotero-env:{h.hexdigest()[:12]}"


RELEASES = {"1.0.0": Release("1.0.0", "zt10", 18561, "1.0.0-ff12", "1.0.0", False),
            "3.0.8": Release("3.0.8", "zt30", 18560, "3.0.8", "3.0.8.SOURCE")}


def release(tag: str, twin: bool = False) -> Release:
    """The release; twin=True is the original app as the twin run starts it: its source tree is src/<source>-twin
    (prepare_src.py's TWIN_PATCHES), which draws new ids as the next number, as the port does."""
    if tag not in RELEASES:
        raise SystemExit(f"zotero_env.py: no release {tag!r} (known: {', '.join(RELEASES)})")
    r = RELEASES[tag]
    return dataclasses.replace(r, source=r.source + "-twin") if twin else r


def ssh(command: list[str] | str, *, stdin: str | None = None, timeout: int = 1800, check: bool = True
        ) -> str | tuple[int, str, str]:
    """One command on casablanca, run here when this runs there and over ssh otherwise (a list is quoted for the
    shell; a script goes on stdin with "bash -s"); its output, or exit on failure. With check=False the exit status,
    output and error text are returned instead."""
    remote = command if isinstance(command, str) else shlex.join(command)
    args = (["bash", "-c", remote] if ON_HOST else
            ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", "-o", "ControlMaster=auto",
             "-o", "ControlPath=~/.ssh/cm-%r@%h:%p", "-o", "ControlPersist=10m", HOST, remote])
    done = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)
    if not check:
        return done.returncode, done.stdout, done.stderr
    if done.returncode != 0:
        sys.stderr.write(done.stdout[-3000:] + done.stderr[-3000:])
        raise SystemExit(f"zotero_env.py: {args[-1][:80]!r} failed with exit {done.returncode}")
    return done.stdout




# ── the images ──────────────────────────────────────────────────────────────────────────────────────────────────
def build(r: Release) -> None:
    """The base image zotero-ff12 (images/Dockerfile) and the environment's image (images/env.Dockerfile), each built
    on casablanca when it is not there yet. The Zotero sources are not in them: prepare_src.py makes ROOT/src."""
    if not ON_HOST:
        raise SystemExit("zotero_env.py up builds the images from this folder: run it on casablanca")
    if subprocess.run(["docker", "image", "inspect", BASE_IMAGE], capture_output=True).returncode != 0:
        ssh(["docker", "build", "-q", "-f", str(HERE / "images" / "Dockerfile"), "-t", BASE_IMAGE,
             str(HERE / "images")], timeout=7200)
        print(f"built {BASE_IMAGE}")
    if subprocess.run(["docker", "image", "inspect", r.image], capture_output=True).returncode == 0:
        print(f"image {r.image} is there")
        return
    ctx = f"{BUILD}/zotero-{r.image.rsplit(':', 1)[1]}"
    script = f"""
set -euo pipefail
C={shlex.quote(ctx)}
rm -rf "$C" && mkdir -p "$C"
cp {shlex.quote(str(HERE / 'images' / 'env.Dockerfile'))} "$C/Dockerfile"
cp {shlex.quote(str(HERE / 'images' / 'proxy.py'))} {shlex.quote(str(HERE / 'images' / 'run.sh'))} "$C/"
docker build -q -t {r.image} "$C" >/dev/null
rm -rf "$C"
echo "built {r.image}"
"""
    print(ssh(["bash", "-s"], stdin=script, timeout=3600).strip())


def build_db() -> None:
    """The database's image (pg_clock.py), built on casablanca when it is not there yet."""
    if not ON_HOST:
        raise SystemExit("zotero_env.py up builds the database's image: run it on casablanca")
    out = ssh(["bash", "-s"], stdin="set -euo pipefail\n" + pg_clock.build_script("postgres16", BUILD), timeout=3600)
    print(out.strip() or f"image {pg_clock.image('postgres16')} is there")



# ── the mirror: mirror.py, run on casablanca ────────────────────────────────────────────────────────────────────
def conninfo(r: Release) -> list[str]:
    return ["--conninfo", f"host=127.0.0.1 port={r.db_port} user=postgres",
            "--password-file", f"{r.secrets}/pg_password"]


def run_mirror(r: Release, command: str, *args: str) -> str:
    """mirror.py's command on casablanca (the file goes to its python3 on stdin: no copy of the repo is needed there);
    its output."""
    text = (HERE / "mirror.py").read_text(encoding="utf-8")
    return ssh(["python3", "-", command, *args], stdin=text, timeout=3600)


def profile_dir(r: Release, name: str) -> str:
    return f"{r.secrets}/{name}"


def blank_dir(r: Release) -> str:
    return profile_dir(r, "blank")


def push(r: Release, db: str, profile: str) -> dict[str, int]:
    """A new profile folder from database `db`'s mirror tables (mirror.py push)."""
    out = run_mirror(r, "push", *conninfo(r), "--db", db, "--blank", blank_dir(r), "--profile", profile,
                     *([] if r.int_values else ["--text-values"]))
    return json.loads(out.strip().splitlines()[-1])


def pull(r: Release, db: str, profile: str) -> dict[str, int]:
    """Database `db`'s mirror tables replaced by the profile's rows (mirror.py pull)."""
    out = run_mirror(r, "pull", *conninfo(r), "--db", db, "--profile", profile)
    return json.loads(out.strip().splitlines()[-1])


def token(r: Release) -> str:
    """The door's token: a file of the secrets folder (the app has no credential of its own)."""
    return ssh(["cat", f"{r.secrets}/bridge_token"]).strip()



# ── the containers ──────────────────────────────────────────────────────────────────────────────────────────────
def moment_text(now: dt.datetime) -> str:
    """`now` as libfaketime's FAKETIME reads a moment that stands still: the wall time in the container's zone (UTC)."""
    if now.tzinfo is None:
        raise SystemExit("zotero_env.py: the moment needs its offset")
    return now.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def user_js(r: Release) -> str:
    prefs = dict(PREFS, **{"zoteroBridge.zoteroVersion": r.version})
    return "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items())


def container_script(r: Release, name: str, profile: str, port: int | None, moment: str = "",
                     limits: str = "--memory 3g --pids-limit 512", dns: str = "--dns 127.0.0.1") -> str:
    """Bash that starts container `name` over the profile folder `profile` (a path on casablanca, ~ allowed): Firefox
    with Zotero and the bridge under a virtual display, and the HTTP door published on 127.0.0.1:`port`. It runs as the
    host user. With `moment` (in UTC as libfaketime reads it) the app's clock stands still there. It answers once the
    bridge does (the first call starts Zotero). Network: the container resolves no name (--dns), so a call out fails."""
    ft = (f'-e LD_PRELOAD=/usr/lib/x86_64-linux-gnu/faketime/libfaketime.so.1 -e "FAKETIME={moment}" '
          "-e FAKETIME_DONT_FAKE_MONOTONIC=1") if moment else ""
    publish = f"-p 127.0.0.1:{port}:8000" if port else ""
    wait = f"""ready=0
for i in $(seq 1 {START_WAIT * 2}); do
  if curl -s -H "Authorization: Token $T" -d '{{"code":"return Zotero.version"}}' http://127.0.0.1:{port}/bridge | grep -q '"ok":true'; then ready=1; break; fi
  sleep 0.5
done
[ "$ready" = 1 ] || {{ echo "{name}: Zotero did not answer in {START_WAIT} s" >&2; docker logs {name} 2>&1 | tail -5 >&2; exit 1; }}
""" if port else ""
    return f"""
P={profile}
T="$(cat {r.secrets}/bridge_token)"
docker rm -f {name} >/dev/null 2>&1 || true
docker run -d --name {name} -u "$(id -u):$(id -g)" -e HOME=/tmp -e TZ={TIME_ZONE} -e BRIDGE_TOKEN="$T" {ft} \
  -v "$P":/profile -v {ROOT}/src/{r.source}:/zotero:ro -v {HERE}/bridge:/zbridge:ro {publish} {dns} {limits} {r.image} sh /opt/zt/run.sh >/dev/null
{wait}"""


def serve(r: Release, db: str, now: dt.datetime | None = None, name: str | None = None,
          profile: str | None = None, port: int | None = None) -> None:
    """Push database `db` into a new profile and start the app over it (a twin run's copy). With `now`, the app's
    clock stands still at that moment. The environment's own container is <key>-app on the profile `serving/`."""
    name = name or f"{r.key}-app"
    profile = profile or profile_dir(r, "serving")
    ssh(f"docker rm -f {name} >/dev/null 2>&1 || true")  # nothing holds the old profile while it is replaced
    push(r, db, profile)
    moment = moment_text(now) if now is not None else ""
    ssh(["bash", "-s"], stdin="set -euo pipefail\n" + container_script(r, name, profile, port or r.app_port, moment),
        timeout=START_WAIT * 3)
    print(f"serving {db}" + (f" with the clock at {moment} {TIME_ZONE}" if moment else ""))


def stop(r: Release, name: str | None = None) -> None:
    ssh(f"docker rm -f {name or r.key + '-app'} >/dev/null 2>&1 || true")


def request(r: Release, method: str, path: str, body: str | None = None, *, port: int | None = None,
            timeout: int = 600) -> tuple[int, str]:
    """One HTTP request to the door, from casablanca, with the token: (status, body text)."""
    cmd = (f'curl -s -o /tmp/zt-$$.out -w "%{{http_code}}" -X {shlex.quote(method)} -H "Authorization: Token $(cat '
           f'{r.secrets}/bridge_token)" -H "Content-Type: application/json" ' + ("--data-binary @- " if body is not None else "")
           + f'http://127.0.0.1:{port or r.app_port}{shlex.quote(path)}; echo; cat /tmp/zt-$$.out; rm -f /tmp/zt-$$.out')
    out = ssh(["bash", "-c", cmd], stdin=body if body is not None else "", timeout=timeout)
    status, _, text = out.partition("\n")
    return int(status), text


def call(r: Release, code: str, args: object = None, *, port: int | None = None, timeout: int = 600) -> dict:
    """One call of the bridge through the door, from casablanca: {"ok": true, "value": ...} or {"ok": false, "error":
    "..."}. A caller elsewhere opens a tunnel to the port (adapter.py)."""
    status, text = request(r, "POST", "/bridge", json.dumps({"code": code, "args": args}), port=port, timeout=timeout)
    if status != 200:
        raise RuntimeError(f"the door answered {status}: {text[:300]}")
    return json.loads(text)


QUIT = ("Components.classes['@mozilla.org/toolkit/app-startup;1'].getService(Components.interfaces.nsIAppStartup)"
        ".quit(Components.interfaces.nsIAppStartup.eForceQuit); return 1")



# ── the stack ───────────────────────────────────────────────────────────────────────────────────────────────────
def up_script(r: Release) -> str:
    return f"""
set -euo pipefail
S={r.secrets}
mkdir -p "$S"; chmod 700 "$S"
rand() {{ head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }}
for f in pg_password owner_password bridge_token; do [ -s "$S/$f" ] || {{ (umask 077; rand 40 > "$S/$f"); }}; done
{pg_clock.volume_script(r.key)}docker container inspect {r.key}-db >/dev/null 2>&1 || docker run -d --name {r.key}-db \\
  -e POSTGRES_PASSWORD="$(cat "$S/pg_password")" -p 127.0.0.1:{r.db_port}:5432 {pg_clock.flags(r.key)} \\
  {pg_clock.image('postgres16')} -c max_prepared_transactions=50 -c timezone=UTC >/dev/null
timeout 120 bash -c 'until docker exec {r.key}-db pg_isready -q -U postgres; do sleep 1; done'
sleep 1
{pg_clock.set_script(r.key, None)}docker exec -i {r.key}-db psql -U postgres -v ON_ERROR_STOP=1 -q <<SQL
DO \\$o\\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} LOGIN PASSWORD '$(cat "$S/owner_password")'; END IF; END \\$o\\$;
SQL
"""


def make_blank(r: Release) -> None:
    """The blank profile: the release started once on an empty profile (its own first start makes its database, with the
    schema and the system rows, and registers its extensions) and quit through the bridge. It is kept: every profile is
    made from it."""
    blank = blank_dir(r)
    if ssh(f"test -s {blank}/zotero/zotero.sqlite && echo yes || true").strip() == "yes":
        return
    raw = profile_dir(r, "blank-raw")
    ssh(["bash", "-s"], stdin=f"""
set -euo pipefail
rm -rf {raw} {blank}; mkdir -p {raw}/extensions
printf %s /zotero > {raw}/extensions/{EXTENSION_ID}
printf %s /zbridge > {raw}/extensions/{BRIDGE_ID}
cat > {raw}/user.js <<'EOF'
{user_js(r)}EOF
""")
    ssh(["bash", "-s"], stdin="set -euo pipefail\n" + container_script(r, f"{r.key}-blank", raw, r.app_port), timeout=START_WAIT * 3)
    try:
        print("the blank profile's Zotero:", call(r, "return [Zotero.version, Zotero.DB.valueQuery('select count(*) from items')]"))
        call(r, QUIT)
    finally:
        ssh(f"sleep 4; docker rm -f {r.key}-blank >/dev/null 2>&1 || true")
    ssh(f"mv {raw} {blank} && rm -f {blank}/lock {blank}/.parentlock {blank}/firefox.out && rm -rf {blank}/Cache {blank}/startupCache "
        f"{blank}/minidumps && ls {blank}/zotero")


def up(r: Release) -> None:
    build(r)
    build_db()
    print(ssh(["bash", "-s"], stdin=up_script(r), timeout=1800).strip())
    make_blank(r)
    loaded = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-tAc",
                  f"SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '{DATABASE}'"]).strip()
    if loaded != LOADED:
        psql = ["docker", "exec", "-i", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"]
        ssh([*psql, "-c", f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)", "-c",
             f"CREATE DATABASE {DATABASE} OWNER {OWNER}"])
        sql = run_mirror(r, "ddl", "--sqlite", f"{blank_dir(r)}/zotero/zotero.sqlite", "--owner", OWNER)
        ssh([*psql, "-d", DATABASE], stdin=sql)
        print("the blank profile's rows:", pull(r, DATABASE, blank_dir(r)))
        ssh([*psql, "-c", f"COMMENT ON DATABASE {DATABASE} IS '{LOADED}'"])
    print(f"up: PostgreSQL on 127.0.0.1:{r.db_port}, Zotero {r.tag} on {r.base_url}")


def check(r: Release) -> None:
    n = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tAc",
             "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"]).strip()
    print(f"the mirror has {n} tables")
    serve(r, DATABASE)
    try:
        print("Zotero:", call(r, "return [Zotero.version, Zotero.DB.valueQuery('select count(*) from items')]"))
    finally:
        stop(r)


def snapshot(r: Release, name: str) -> None:
    """A copy of the baseline database `zotero` (the blank profile's rows), for a twin run's template. The mirror
    holds no connection between calls, so the copy needs no stop."""
    ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q", "-c",
         f"CREATE DATABASE {name} TEMPLATE {DATABASE} OWNER {OWNER}"])
    print(f"snapshot {name} of {DATABASE}")


def header(r: Release) -> str:
    return f"""-- Zotero {r.tag}: the PostgreSQL mirror of the profile's SQLite tables (mirror.py, zotero_env.py), no rows, owned by
-- the app's database role {OWNER}. The release's SQLite schema was read from the blank profile the release's own
-- first start makes (PRAGMA table_info), so the columns are the app's. Made by apps/zotero/{r.tag}/pg_env.py dump; rebuild
-- with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port runs it in each new database before
-- pg.emit(create=False): rule_checker.py --setup <this file> --base public.
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} NOLOGIN; END IF; END $owner$;
"""


def dump(r: Release) -> None:
    sql = header(r) + run_mirror(r, "ddl", "--sqlite", f"{blank_dir(r)}/zotero/zotero.sqlite", "--owner", OWNER)
    target = HERE / r.tag / "pg_setup.sql"
    target.write_text(sql, encoding="utf-8")
    tables = sum(1 for line in sql.splitlines() if line.startswith("CREATE TABLE public."))
    print(f"wrote {target.relative_to(HERE)}: {len(sql.encode())} bytes, {tables} tables")
    psql = ["docker", "exec", "-i", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"]
    ssh([*psql, "-c", "DROP DATABASE IF EXISTS setup_check", "-c", "CREATE DATABASE setup_check"])
    try:
        ssh([*psql, "-d", "setup_check"], stdin=sql)
        print(ssh([*psql, "-d", "setup_check", "-tA", "-c",
                   "SELECT 'built in a new database: ' || count(*) || ' tables, owned by ' || "
                   "string_agg(DISTINCT tableowner, ',') FROM pg_tables WHERE schemaname = 'public'"]).strip())
    finally:
        ssh([*psql, "-c", "DROP DATABASE IF EXISTS setup_check"])


def columns(r: Release) -> None:
    out = run_mirror(r, "columns", "--sqlite", f"{blank_dir(r)}/zotero/zotero.sqlite")
    cols = json.loads(out)
    target = HERE / r.tag / "db_columns.json"
    target.write_text(json.dumps(cols, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {target.relative_to(HERE)}: {len(cols)} tables")


def down(r: Release) -> None:
    script = f"""
docker rm -f {r.key}-app {r.key}-blank {r.key}-db >/dev/null 2>&1 || true
docker volume rm {r.key}-clock >/dev/null 2>&1 || true
rm -rf {r.secrets}
echo down
"""
    print(ssh(["bash", "-s"], stdin=script).strip())


def main(tag: str, argv: list[str]) -> int:
    r = release(tag)
    plain = {"up": up, "check": check, "dump": dump, "columns": columns, "down": down}
    if len(argv) == 2 and argv[1] in plain:
        plain[argv[1]](r)
        return 0
    if len(argv) == 3 and argv[1] == "snapshot" and argv[2].replace("_", "").isalnum():
        snapshot(r, argv[2])
        return 0
    if len(argv) == 3 and argv[1] == "pull" and argv[2].replace("_", "").isalnum():
        print(pull(r, argv[2], profile_dir(r, "serving")))
        return 0
    if len(argv) in (3, 4) and argv[1] == "serve" and argv[2].replace("_", "").isalnum():
        serve(r, argv[2], dt.datetime.fromisoformat(argv[3]) if len(argv) == 4 else None)
        return 0
    print(__doc__)
    return 2
