"""ListenBrainz on PostgreSQL 16, on casablanca: the app's own database and API that a port of release
v-2022-03-16.0 or v-2017-07-27 needs. It is each release's deploy.env (the folder's pg_env.py runs it for that
release, as deploy.py runs "a script beside app.json"): step 2 builds its examples' databases from the app's tables
(`rule_checker.py --setup pg_setup.sql`), and step 4's twin copies (../../runtime_tester.py) change one copy through
this API (adapter.py) and the other through our agent interface.

    python3 -I <release>/pg_env.py up        build the release's image when it is not there, start PostgreSQL 16, Redis,
                                             RabbitMQ (and InfluxDB for 2017), make the tables with the release's own
                                             manage.py commands, start the web app and the listen writer, and make the
                                             one person with the app's own user function, keeping its API token
    python3 -I <release>/pg_env.py check     one API request with the token and the database's table count
    python3 -I <release>/pg_env.py dump      write <release>/pg_setup.sql: the database's schema, no rows, owned by the
                                             app's database role, then check it builds in a new database
    python3 -I <release>/pg_env.py columns   write <release>/db_columns.json, {table: [columns]}, for step 1's fix check
    python3 -I <release>/pg_env.py snapshot NAME   copy the served database (the person and the token included) to
                                             NAME while the app is stopped: a twin run's template (2017: its InfluxDB
                                             database too)
    python3 -I <release>/pg_env.py serve DB [NOW]  start the app and the writer again over database DB (a twin run's
                                             copy); with NOW (ISO 8601 with its offset) their clocks stand still there
    python3 -I <release>/pg_env.py down      remove the containers, their network and the secrets

The releases. Both are built from the tag (no published image of the app exists; images/<release>/Dockerfile says
what differs from the release's own Dockerfile and why). Both answer the REST API at /1/ with the user's token
("Authorization: Token <uuid>"). A listen is asynchronous in both: the web app puts it on RabbitMQ's `incoming` queue
and a writer process stores it (v-2022-03-16.0: timescale_writer into the `listen` table, a TimescaleDB hypertable;
v-2017-07-27: influx-writer into InfluxDB, one measurement per user). Both writers acknowledge a message only after
storing it (timescale_writer.py and influx-writer.py at the tags, `callback`), so a write is stored once `incoming`
holds no message, ready or unacknowledged (adapter.py settle). v-2022-03-16.0 also keeps per-user listen counts and
first and last listen times in `listen_user_metadata`, which an hourly cron job of the release brings up to date
(docker/services/cron/crontab: manage.py delete_listens_and_update_metadata); the listens API reads through it, so the
adapter runs that job after each write, as the hour's run would. The user's row in it is made by the release's
`add_missing_to_listen_users_metadata`, which `up` runs after making the person.

One database. v-2022-03-16.0 keeps its state in three databases (listenbrainz, listenbrainz_ts, messybrainz) and
v-2017-07-27 in two (listenbrainz, messybrainz). A port builds its app state inside one database, so here every
connection string of the release points at one database, `listenbrainz`, owned by one role, `listenbrainz` (images/
<release>/config_env.py). Their tables, types and schemas share no name (admin/sql, admin/timescale and
admin/messybrainz/sql at the tags), and the release's own init_db, init_msb_db and init_ts_db make them side by side
when run without --create-db; the database and its extensions (uuid-ossp; for 2022 also pg_trgm, cube and
timescaledb, which the release's create_extensions.sql files and the timescale image's template give it) are made
here as the superuser. The tables are in several schemas: public, and for 2022 also api_compat, statistics,
recommendation and playlist (2017: public and api_compat).

What runs where. Everything is on casablanca and listens on 127.0.0.1 only. Each release has its own containers
(<key>-db, -redis, -mq, -influx for 2017, -app on APP_PORT, -writer) on the network <key>-net, so the two releases can
be up at the same time. PostgreSQL 16 runs `max_prepared_transactions` on for a COMMIT that waits for a device (the
port is app.json's deploy.cluster.port); for 2022 it is TimescaleDB 2.13.0's image with its background workers off, so
nothing holds a connection to the database a snapshot copies (the release adds no TimescaleDB job of its own).

Time. The app runs in UTC (the release sets no time zone; its containers and the database run in UTC), which the
state spec of a port states (the time zone line). `serve DB NOW` stops the web app's clock at NOW with libfaketime:
whatever it stamps from its own clock (a pin's expiry, a timeline event's time, playing-now's start) carries the run's
moment, as the port's frozen clock stamps its own. The writers keep the real clock: they stamp nothing they store from
it. The database stamps columns with DEFAULT now() from its own clock, which is not stopped, on both sides of a twin
run (measured on 2022: listen.created, recording_feedback.created, user_relationship.created, a playlist's created and
last_updated, MessyBrainz's recording.submitted; a pin's created and pinned_until are the app's, frozen); and the 2022
metadata job compares `created` with its own time, so the adapter runs it with the real clock. The database's clock
can stand still too (../pg_clock.py: its image has libfaketime, which reads the moment from the volume <key>-clock;
set_db_clock writes it): experiment 1's API pool stops it with the web app's at the runs' moment, and runs the
metadata job at that moment too, once after each run. A twin run leaves it running: its adapter runs the job after
every write, and a job run at a moment that stands still counts no later listen made at that moment.

2017's listens are in InfluxDB, whose database follows the PostgreSQL one: the app and the writer use the InfluxDB
database of the PostgreSQL database's name (LB_INFLUX_DB). `snapshot NAME` copies both and records NAME as the
template; `serve DB` makes DB's InfluxDB database a new copy of the recorded template's each time (a twin run serves
only a PostgreSQL copy just made from the template, and copies no InfluxDB database itself); drop_copy drops both.

Secrets. The superuser's and the app role's passwords, the app's SECRET_KEY and the person's token are drawn at `up`
(the token by the app's own user function) and kept on casablanca in ~/.cache/listenbrainz-<release> (mode 700, files
600); nothing secret is written to this repository. The superuser's password is the folder's pg_password (app.json's
deploy.cluster.password_file).

The steps run on casablanca (../../runs.py), where these commands run as they are; run from another machine, each goes
to casablanca over ssh, and the image can only be built there.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import shlex
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:  # apps/, where pg_clock.py is
    sys.path.insert(0, str(HERE.parent))
import pg_clock  # noqa: E402
HOST = "casablanca"
ON_HOST = socket.gethostname() == HOST  # running on casablanca: commands run here, without ssh
BUILD = "/data/users/hyunwoojung/work/app-builder/build"  # build contexts, made again from the tag each build
TIME_ZONE = "UTC"
DATABASE, OWNER, USERNAME = "listenbrainz", "listenbrainz", "listener"
LOADED = "lb_env: the tables of the release are in"  # the database's comment once up has made it
FAKETIME = ("https://github.com/wolfcw/libfaketime/archive/refs/tags/v0.9.10.tar.gz",
            "729ad33b9c750a50d9c68e97b90499680a74afd1568d859c574c0fe56fe7947f")
REDIS_622 = "redis@sha256:e10f55f92478715698a2cef97c2bbdc48df2a05081edd884938903aa60df6396"  # redis:6.2.2
REDIS_321 = "redis@sha256:b50f15d427aea5b579f9bf972ab82ff8c1c47bffc0481b225c6a714095a9ec34"  # redis:3.2.1
RABBIT_3816 = "rabbitmq@sha256:6a19edb3d1c2041e7ca7c63fe230bfc880bcfc226e54d1fcd1f3556b0e0858eb"  # rabbitmq:3.8.16
RABBIT_365 = "rabbitmq@sha256:0eed7d52710144f2600b99d2a467d7444d86b0434b6a515f05bebd1049fd2bac"  # rabbitmq:3.6.5
INFLUX_124 = "influxdb@sha256:20459db7820d8cc435b555b32f58973340bd9b47ee8392cbac89c755ab4eb442"  # influxdb:1.2.4
# the app's schemas, for dump and columns (the rest are PostgreSQL's and TimescaleDB's own)
NOT_APP = "('pg_catalog', 'information_schema', 'pg_toast', 'timescaledb_information', 'timescaledb_experimental', " \
          "'_timescaledb_cache', '_timescaledb_catalog', '_timescaledb_config', '_timescaledb_internal', " \
          "'_timescaledb_functions', '_timescaledb_debug', 'toolkit_experimental')"
HYPERTABLE = "SELECT create_hypertable('listen', 'listened_at', chunk_time_interval => 432000)"  # admin/timescale


@dataclass(frozen=True)
class Release:
    tag: str  # the release (app.json's release and version)
    key: str  # the containers' and network's prefix
    app_port: int  # the web app on casablanca's loopback
    timescale: bool  # 2022: listens in a TimescaleDB hypertable; 2017: in InfluxDB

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
    def images(self) -> dict[str, str]:
        if self.timescale:
            return {"db": pg_clock.image(self.db_base), "redis": REDIS_622, "mq": RABBIT_3816}
        return {"db": pg_clock.image(self.db_base), "redis": REDIS_321, "mq": RABBIT_365, "influx": INFLUX_124}

    @property
    def db_base(self) -> str:
        """The database's image (pg_clock.BASES): TimescaleDB 2.13.0 on PostgreSQL 16 for 2022, PostgreSQL 16 for
        2017."""
        return "timescaledb" if self.timescale else "postgres16"

    @property
    def image(self) -> str:
        """The image's name: its tag is a hash of what it is built from (the release's commit, this release's image
        folder and the libfaketime source), so a change builds a new image."""
        h = hashlib.sha256(f"{self.app_json['commit']}|{FAKETIME[1]}".encode())
        for f in sorted((HERE / "images" / self.tag).iterdir()):
            h.update(f.name.encode() + f.read_bytes())
        return f"lb-env-{self.key[2:]}:{h.hexdigest()[:12]}"

    @property
    def services(self) -> list[str]:
        return ["app", "writer", "db", "redis", "mq"] + ([] if self.timescale else ["influx"])


RELEASES = {"v-2022-03-16.0": Release("v-2022-03-16.0", "lb22", 18090, True),
            "v-2017-07-27": Release("v-2017-07-27", "lb17", 18092, False)}


def release(tag: str) -> Release:
    if tag not in RELEASES:
        raise SystemExit(f"lb_env.py: no release {tag!r} (known: {', '.join(RELEASES)})")
    return RELEASES[tag]


def ssh(command: list[str] | str, *, stdin: str | None = None, timeout: int = 1800) -> str:
    """One command on casablanca, run here when this runs there and over ssh otherwise (a list is quoted for the
    shell; a script goes on stdin with "bash -s"); its output, or exit on failure."""
    remote = command if isinstance(command, str) else shlex.join(command)
    args = (["bash", "-c", remote] if ON_HOST else
            ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", "-o", "ControlMaster=auto",
             "-o", "ControlPath=~/.ssh/cm-%r@%h:%p", "-o", "ControlPersist=10m", HOST, remote])
    done = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)
    if done.returncode != 0:
        sys.stderr.write(done.stdout[-3000:] + done.stderr[-3000:])
        raise SystemExit(f"lb_env.py: {args[-1][:80]!r} failed with exit {done.returncode}")
    return done.stdout


# ── the image ───────────────────────────────────────────────────────────────────────────────────────────────────
def build(r: Release) -> None:
    """The release's image, built on casablanca from the tag (git archive of app.json's source at its commit) and
    this release's images/ folder, when it is not there yet. config.py is the tag's sample with config_env.py
    appended."""
    if not ON_HOST:
        raise SystemExit("lb_env.py up builds the release's image from this folder: run it on casablanca")
    if subprocess.run(["docker", "image", "inspect", r.image], capture_output=True).returncode == 0:
        print(f"image {r.image} is there")
        return
    a = r.app_json
    ctx = f"{BUILD}/listenbrainz-{r.tag}-{r.image.rsplit(':', 1)[1]}"
    script = f"""
set -euo pipefail
C={shlex.quote(ctx)}
rm -rf "$C" && mkdir -p "$C/app"
git -C {shlex.quote(a['source'])} archive {shlex.quote(a['commit'])} | tar -x -C "$C/app"
cp -r {shlex.quote(str(HERE / 'images' / r.tag))}/. "$C/"
cat "$C/app/listenbrainz/config.py.sample" "$C/config_env.py" > "$C/config.py"
curl -sfL -o "$C/libfaketime-0.9.10.tar.gz" {FAKETIME[0]}
echo "{FAKETIME[1]}  $C/libfaketime-0.9.10.tar.gz" | sha256sum -c --quiet
docker build -q -t {r.image} "$C" >/dev/null
rm -rf "$C"
echo "built {r.image}"
"""
    print(ssh(["bash", "-s"], stdin=script, timeout=5400).strip())


def build_db(r: Release) -> None:
    """The database's image (pg_clock.py), built on casablanca when it is not there yet."""
    if not ON_HOST:
        raise SystemExit("lb_env.py up builds the database's image: run it on casablanca")
    out = ssh(["bash", "-s"], stdin="set -euo pipefail\n" + pg_clock.build_script(r.db_base, BUILD), timeout=3600)
    print(out.strip() or f"image {r.images['db']} is there")


def set_db_clock(r: Release, now: dt.datetime | None) -> None:
    """Stop the database's clock at `now` (every database of the server), or with None let it run again."""
    ssh(["bash", "-s"], stdin="set -euo pipefail\n" + pg_clock.set_script(r.key, now))


# ── the containers ──────────────────────────────────────────────────────────────────────────────────────────────
def app_env(r: Release) -> str:
    """The app's and the writer's environment, as docker run's -e flags in bash (the secrets read from their files
    there): the database is $1 of the function the flags are used in."""
    env = (f'-e LB_DB_HOST={r.key}-db -e LB_DB_NAME="$1" -e LB_DB_PASSWORD="$(cat "$S/owner_password")" '
           f'-e LB_REDIS_HOST={r.key}-redis -e LB_RABBITMQ_HOST={r.key}-mq -e LB_SECRET_KEY="$(cat "$S/secret_key")" '
           f'-e TZ={TIME_ZONE}')
    if r.timescale:
        return env + ' -e "FLASK_APP=listenbrainz.webserver:create_web_app()"'
    return env + f' -e LB_INFLUX_HOST={r.key}-influx'


def app_command(r: Release) -> str:
    return ("flask run -h 0.0.0.0 -p 80" if r.timescale else "python3 manage.py runserver -h 0.0.0.0 -p 80")


def writer_command(r: Release) -> str:
    return ("python3 -m listenbrainz.timescale_writer.timescale_writer" if r.timescale else
            "python3 -m listenbrainz.influx-writer.influx-writer")


def functions(r: Release) -> str:
    """Bash functions every script below uses: run_app DB [MOMENT] starts the web app and the writer over DB (with
    MOMENT, in UTC as libfaketime reads it, the web app's clock stands still there; the writer keeps the real clock, as
    it stamps nothing it stores from its own: a listen's time is its listened_at, and 2022's `created` is the
    database's DEFAULT now()); run_once DB CMD... runs a command of the app in a container of its own (the release's
    own manage.py steps), its stdin closed: these scripts reach bash on stdin, and a container that kept it open would
    take the rest of the script (the bug that ended `up` before the app started, 2026-11-27); run_py DB runs the
    Python script on its stdin (a heredoc) the same way; influx Q runs one InfluxQL statement (2017)."""
    influx = (f"""
influx() {{ docker exec {r.key}-influx influx -format json -execute "$1"; }}
""" if not r.timescale else "")
    influx_env = '-e LB_INFLUX_DB="$1"' if not r.timescale else ""
    return f"""
S={r.secrets}
run_app() {{
  local ft=()
  if [ -n "${{2:-}}" ]; then
    ft=(-e LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 -e "FAKETIME=$2" -e FAKETIME_DONT_FAKE_MONOTONIC=1)
  fi
  docker rm -f {r.key}-app {r.key}-writer >/dev/null 2>&1 || true
  docker run -d --name {r.key}-writer --network {r.key}-net {app_env(r)} {influx_env} \\
    {r.image} {writer_command(r)} >/dev/null
  docker run -d --name {r.key}-app --network {r.key}-net -p 127.0.0.1:{r.app_port}:80 {app_env(r)} {influx_env} \\
    ${{ft[@]+"${{ft[@]}}"}} {r.image} {app_command(r)} >/dev/null
  timeout 300 bash -c 'until [ "$(curl -s -o /dev/null -w "%{{http_code}}" {r.base_url}/1/latest-import)" != 000 ]; do sleep 1; done'
}}
run_once() {{
  docker run --rm --network {r.key}-net {app_env(r)} {influx_env} {r.image} "${{@:2}}" </dev/null
}}
run_py() {{
  docker run --rm -i --network {r.key}-net {app_env(r)} {influx_env} {r.image} python3 -
}}
{influx}"""


def extensions(r: Release) -> str:
    names = ['"uuid-ossp"'] + (['"pg_trgm"', '"cube"', 'timescaledb'] if r.timescale else [])
    sql = "".join(f"CREATE EXTENSION IF NOT EXISTS {n};\n" for n in names)
    if r.timescale:  # admin/sql/create_extensions.sql at the tag
        sql += f"ALTER DATABASE {DATABASE} SET pg_trgm.word_similarity_threshold = 0.1;\n"
    return sql


def init_steps(r: Release) -> str:
    """The release's own table steps, without --create-db: the database and its extensions are made already."""
    steps = ["init_db", "init_msb_db"] + (["init_ts_db"] if r.timescale else ["init_influx"])
    return "".join(f"run_once {DATABASE} python3 manage.py {s} | tail -n 1\n" for s in steps)


# The person and its Last.fm-compatible session: the user as the login makes it after MusicBrainz's OAuth (2022 takes
# the MusicBrainz row id too), then a token as auth.gettoken makes one (its api_key is the user's ListenBrainz token,
# which Token.is_valid_api_key accepts), approved as the website's /api/auth/ page approves it, and the session key
# auth.getsession makes from it (views/api_compat.py at the tags). Prints the token, then the session key.
MAKE_USER = """
from listenbrainz.webserver import create_app
import listenbrainz.db.user as db_user
from listenbrainz.db.lastfm_token import Token
from listenbrainz.db.lastfm_session import Session
app = create_app()
with app.app_context():
    user = db_user.get_or_create({args})
    token = Token.generate(user["auth_token"])
    token.approve(user["musicbrainz_id"])
    print(user["auth_token"])
    print(Session.create(token).sid)
"""


def up_script(r: Release) -> str:
    services = [f"docker container inspect {r.key}-redis >/dev/null 2>&1 || docker run -d --name {r.key}-redis "
                f"--network {r.key}-net {r.images['redis']}" + ("" if r.timescale else " redis-server --bind 0.0.0.0")
                + " >/dev/null",
                f"docker container inspect {r.key}-mq >/dev/null 2>&1 || docker run -d --name {r.key}-mq "
                f"--hostname {r.key}-mq --network {r.key}-net {r.images['mq']} >/dev/null"]
    if not r.timescale:
        services.append(
            f"docker container inspect {r.key}-influx >/dev/null 2>&1 || docker run -d --name {r.key}-influx "
            f"--network {r.key}-net -e INFLUXDB_REPORTING_DISABLED=true -e INFLUXDB_HTTP_LOG_ENABLED=false "
            f"{r.images['influx']} >/dev/null")
    # 2017's libpq (9.5, in its psycopg2) cannot answer SCRAM, PostgreSQL 16's default: that server keeps md5
    # passwords and asks for md5
    db_flags = "-c max_prepared_transactions=50 -c timezone=UTC" + \
        (" -c timescaledb.max_background_workers=0 -c timescaledb.telemetry_level=off" if r.timescale
         else " -c password_encryption=md5")
    db_env = "" if r.timescale else " -e POSTGRES_HOST_AUTH_METHOD=md5"
    services_text = "\n".join(services)
    return f"""
set -euo pipefail
{functions(r)}
mkdir -p "$S"; chmod 700 "$S"
rand() {{ head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }}
for f in pg_password owner_password secret_key; do [ -s "$S/$f" ] || {{ (umask 077; rand 40 > "$S/$f"); }}; done
docker network inspect {r.key}-net >/dev/null 2>&1 || docker network create {r.key}-net >/dev/null
{pg_clock.volume_script(r.key)}docker container inspect {r.key}-db >/dev/null 2>&1 || docker run -d --name {r.key}-db --network {r.key}-net \\
  -e POSTGRES_PASSWORD="$(cat "$S/pg_password")" -e TZ=UTC{db_env} -p 127.0.0.1:{r.db_port}:5432 \\
  {pg_clock.flags(r.key)} {r.images['db']} {db_flags} >/dev/null
{services_text}
timeout 120 bash -c 'until docker exec {r.key}-db pg_isready -q -U postgres; do sleep 1; done'
sleep 2
{pg_clock.set_script(r.key, None)}# each probe has its own limit: a rabbitmqctl started while the broker boots can hang for minutes on a loaded host
# (measured on casablanca 2026-11-27 at load 35: one probe took the whole 120 s while the broker was up after 10 s).
# The probe runs as the broker's own user: run as root before the broker has written its Erlang cookie, rabbitmqctl
# writes one itself, root's and readable by root only, and the broker then stops at its start, unable to read it
# (casablanca 2026-11-27 21:00: "Error when reading /var/lib/rabbitmq/.erlang.cookie: eacces", the container exited)
timeout 120 bash -c 'until timeout 15 docker exec -u rabbitmq {r.key}-mq rabbitmqctl -q list_queues >/dev/null 2>&1; do sleep 2; done'
docker exec -i {r.key}-db psql -U postgres -v ON_ERROR_STOP=1 -q <<SQL
DO \\$o\\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} LOGIN PASSWORD '$(cat "$S/owner_password")'; END IF; END \\$o\\$;
SQL
# The database is made again unless an earlier up finished it: its comment says so only after the release's steps ran
loaded=$(docker exec {r.key}-db psql -U postgres -tAc \\
  "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '{DATABASE}'")
if [ "$loaded" != "{LOADED}" ]; then
  docker rm -f {r.key}-app {r.key}-writer >/dev/null 2>&1 || true
  docker exec {r.key}-db psql -U postgres -q -c "DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)" \\
    -c "CREATE DATABASE {DATABASE} OWNER {OWNER} TEMPLATE template0 ENCODING 'UTF8'"
  docker exec -i {r.key}-db psql -U postgres -d {DATABASE} -v ON_ERROR_STOP=1 -q <<'SQL'
{extensions(r)}SQL
{init_steps(r)}  docker exec {r.key}-db psql -U postgres -q -c "COMMENT ON DATABASE {DATABASE} IS '{LOADED}'"
fi
docker container inspect {r.key}-app >/dev/null 2>&1 || run_app {DATABASE}
echo "up: PostgreSQL on 127.0.0.1:{r.db_port}, ListenBrainz {r.tag} on {r.base_url}"
"""


def has_user(r: Release) -> bool:
    out = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tAc",
               f"SELECT count(*) FROM \"user\" WHERE musicbrainz_id = '{USERNAME}'"]).strip()
    return out == "1"


def make_user(r: Release) -> None:
    """The person, made with the release's own functions (as its login does after MusicBrainz's OAuth, which this
    environment cannot reach), and its Last.fm-compatible session (MAKE_USER); the API token and the session key go to
    the secrets folder. 2022 then gives the user the row of listen_user_metadata its listens API reads through, with
    the release's own command."""
    script = MAKE_USER.format(args=f'1, "{USERNAME}"' if r.timescale else f'"{USERNAME}"')
    run = f"""
set -euo pipefail
{functions(r)}
made=$(run_py {DATABASE} <<'PY' | tail -n 2
{script}
PY
)
token=$(printf '%s\\n' "$made" | sed -n 1p); session=$(printf '%s\\n' "$made" | sed -n 2p)
case "$token" in *[!0-9a-f-]*|"") echo "lb_env.py: no token came back: $made" >&2; exit 1;; esac
# 2017's session id is bytes under Python 3, which the database keeps as their escaped text (\x3438…); that text is
# the key the app's own Session.load matches, so it is kept as it is
case "$session" in ""|*[[:space:]]*) echo "lb_env.py: no session key came back: $made" >&2; exit 1;; esac
(umask 077; printf '%s' "$token" > "$S/token"; printf '%s' "$session" > "$S/compat_session")
"""
    if r.timescale:
        run += f"run_once {DATABASE} python3 manage.py add_missing_to_listen_users_metadata | tail -n 1\n"
    run += (f'echo "made the person {USERNAME}; the token is in $S/token, the Last.fm-compatible session key in '
            '$S/compat_session"\n')
    print(ssh(["bash", "-s"], stdin=run).strip())


def up(r: Release) -> None:
    build(r)
    build_db(r)
    print(ssh(["bash", "-s"], stdin=up_script(r), timeout=3600).strip())
    if not has_user(r):
        make_user(r)
    check(r)


CHECK_API = """
import json, os, sys, urllib.request
base, secrets, name = sys.argv[1:4]
token = open(os.path.join(os.path.expanduser(secrets), "token")).read().strip()
req = urllib.request.Request(base + "/1/user/" + name + "/listens",
                             headers={"Authorization": "Token " + token})
with urllib.request.urlopen(req, timeout=60) as r:
    print("api: the person's listens:", json.load(r)["payload"]["count"])
"""


def check(r: Release) -> None:
    print(ssh(["python3", "-", r.base_url, r.secrets, USERNAME], stdin=CHECK_API).strip())
    script = f"""
set -euo pipefail
docker exec {r.key}-db psql -U postgres -d {DATABASE} -tAc \\
  "SELECT 'tables: ' || count(*) || ' in ' || string_agg(DISTINCT schemaname, ', ') FROM pg_tables WHERE schemaname NOT IN {NOT_APP}"
docker exec {r.key}-db psql -U postgres -d {DATABASE} -tAc \\
  "SELECT 'users: ' || string_agg(id || ' ' || musicbrainz_id, ', ' ORDER BY id) FROM \\"user\\""
"""
    print(ssh(["bash", "-s"], stdin=script).strip())


def moment_text(now: dt.datetime) -> str:
    """`now` as libfaketime's FAKETIME reads a moment that stands still: the wall time in UTC, without "@" (which
    would let the clock run on from there)."""
    if now.tzinfo is None:
        raise SystemExit("lb_env.py serve: the moment needs its offset")
    return now.astimezone(ZoneInfo(TIME_ZONE)).strftime("%Y-%m-%d %H:%M:%S")


def influx_copy(r: Release, source: str, target: str) -> str:
    """Bash that makes InfluxDB database `target` a copy of `source` (every measurement, every point, its tags kept
    as tags), dropping what `target` held. Either may be a bash variable ($tpl): the statements are in double quotes so
    it expands."""
    return f"""
influx "DROP DATABASE \\"{target}\\"" >/dev/null
influx "CREATE DATABASE \\"{target}\\"" >/dev/null
influx "SELECT * INTO \\"{target}\\"..:MEASUREMENT FROM \\"{source}\\"../.*/ GROUP BY *" >/dev/null
"""


def serve(r: Release, db: str, now: dt.datetime | None = None) -> None:
    """Start the app and the writer again over database `db` of the server (a twin run's copy); the token keeps
    working, as it is a row of every copy. With `now`, their clocks stand still at that moment. Redis (playing-now
    and cached counts) is emptied and RabbitMQ's queues purged, as both belong to the run that ends here. 2017: a
    copy's InfluxDB database is made a copy of the recorded template's every time, as the PostgreSQL copy a twin run
    serves is always new from the template (a same-named InfluxDB database left by an earlier run would carry its
    listens); the main database and the template itself keep theirs."""
    moment = moment_text(now) if now is not None else ""
    script = f"set -euo pipefail\n{functions(r)}\n"
    script += f"docker exec {r.key}-redis redis-cli FLUSHALL >/dev/null\n"
    script += (f"for q in $(docker exec {r.key}-mq rabbitmqctl -q list_queues name | tail -n +1); do "
               f"docker exec {r.key}-mq rabbitmqctl -q purge_queue \"$q\" >/dev/null 2>&1 || true; done\n")
    if not r.timescale and db != DATABASE:
        script += f"""
tpl=$(cat "$S/influx_template")
if [ "$tpl" != {shlex.quote(db)} ]; then
{influx_copy(r, '$tpl', db)}fi
"""
    script += f"run_app {shlex.quote(db)} {shlex.quote(moment)}\n"
    ssh(["bash", "-s"], stdin=script)
    print(f"serving {db}" + (f" with the clock at {moment} {TIME_ZONE}" if moment else ""))


def snapshot(r: Release, name: str) -> None:
    """A copy of the served database as it is now, for a twin run's template: made while the app and the writer are
    stopped, as PostgreSQL copies only a database nobody is connected to; both are started again afterwards. 2017: the
    InfluxDB database is copied too, and `name` is recorded as the template serve copies from."""
    ssh(f"docker stop {r.key}-app {r.key}-writer >/dev/null")
    try:
        ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q", "-c",
             f"CREATE DATABASE {name} TEMPLATE {DATABASE}"])
        if not r.timescale:
            script = f"set -euo pipefail\n{functions(r)}\n{influx_copy(r, DATABASE, name)}"
            script += f"(umask 077; printf '%s' {shlex.quote(name)} > \"$S/influx_template\")\n"
            ssh(["bash", "-s"], stdin=script)
    finally:
        ssh(f"docker start {r.key}-writer {r.key}-app >/dev/null && timeout 300 bash -c 'until [ \"$(curl -s -o "
            f"/dev/null -w \"%{{http_code}}\" {r.base_url}/1/latest-import)\" != 000 ]; do sleep 1; done'")
    print(f"snapshot {name} of {DATABASE}")


def drop_copy(r: Release, name: str) -> None:
    """Drop a copy: its PostgreSQL database and, for 2017, the InfluxDB database of the same name."""
    ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",
         f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"])
    if not r.timescale:
        ssh(["docker", "exec", f"{r.key}-influx", "influx", "-execute", f'DROP DATABASE "{name}"'])


def header(r: Release) -> str:
    return f"""-- ListenBrainz {r.tag} on PostgreSQL 16: the tables its own manage.py steps make (init_db, init_msb_db{', init_ts_db' if r.timescale else ''}),
-- with no rows (pg_dump --schema-only of the one database lb_env.py up makes), owned by the app's database role {OWNER}.
-- Made by apps/listenbrainz/{r.tag}/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port
-- runs it in each new database before pg.emit(create=False).
-- pg_dump's psql-only lines (\\restrict, \\unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} NOLOGIN; END IF; END $owner$;
"""


def hypertable_tail() -> str:
    """The end of 2022's setup: `listen` becomes a hypertable again (a schema-only dump keeps it as a plain table, as
    TimescaleDB's catalog is data), on a server that has TimescaleDB; on plain PostgreSQL 16 it stays a plain
    table with the same columns."""
    return f"""
-- `listen` is a TimescaleDB hypertable in the release (admin/timescale/create_tables.sql): made one again where the
-- server has TimescaleDB; on a server without it the table stays plain, with the same columns. The function is named
-- with its schema, as pg_dump empties search_path above.
DO $ts$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb') THEN
    CREATE EXTENSION IF NOT EXISTS timescaledb WITH SCHEMA public;
    PERFORM public.create_hypertable('public.listen'::regclass, 'listened_at'::name,
                                     chunk_time_interval => 432000::bigint);
  END IF;
END $ts$;
"""


def dump(r: Release) -> None:
    excluded = " ".join(f"--exclude-schema={s.strip(chr(39))}" for s in NOT_APP.strip("()").split(", ")
                        if s.strip("'").startswith(("_timescaledb", "timescaledb", "toolkit")))
    text = ssh(f"docker exec {r.key}-db pg_dump -U postgres -d {DATABASE} --schema-only --no-privileges {excluded}")
    keep = []
    for line in text.splitlines():
        if line.startswith("\\"):
            continue
        # TimescaleDB's own: the extension, and what create_hypertable puts on `listen` (its insert blocker trigger
        # and its default time index), all made again, where the server has TimescaleDB, at the end (hypertable_tail)
        if ("EXTENSION IF NOT EXISTS timescaledb" in line or "COMMENT ON EXTENSION timescaledb" in line
                or line.startswith("CREATE TRIGGER ts_insert_blocker ")
                or line.startswith("CREATE INDEX listen_listened_at_idx ")):
            continue
        keep.append(line)
    body = "\n".join(keep)
    sql = header(r) + body.rstrip() + "\n" + (hypertable_tail() if r.timescale else "") + "\nRESET ALL;\n"
    target = HERE / r.tag / "pg_setup.sql"
    target.write_text(sql, encoding="utf-8")
    tables = sum(1 for line in sql.splitlines() if line.startswith("CREATE TABLE "))
    print(f"wrote {target.relative_to(HERE)}: {len(sql.encode())} bytes, {tables} tables")
    psql = ["docker", "exec", "-i", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"]
    # template0: the timescale image's template1 already holds TimescaleDB, which a plain server's does not
    ssh([*psql, "-c", "DROP DATABASE IF EXISTS setup_check", "-c", "CREATE DATABASE setup_check TEMPLATE template0"])
    try:
        ssh([*psql, "-d", "setup_check"], stdin=sql)
        print(ssh([*psql, "-d", "setup_check", "-tA", "-c",
                   f"SELECT 'built in a new database: ' || count(*) || ' tables, owned by ' || "
                   f"string_agg(DISTINCT tableowner, ',') FROM pg_tables WHERE schemaname NOT IN {NOT_APP}"]).strip())
        if r.timescale:
            print(ssh([*psql, "-d", "setup_check", "-tA", "-c",
                       "SELECT 'hypertables: ' || string_agg(hypertable_name, ', ') FROM "
                       "timescaledb_information.hypertables"]).strip())
    finally:
        ssh([*psql, "-c", "DROP DATABASE IF EXISTS setup_check"])


def columns(r: Release) -> None:
    """{table: [columns]} of the app's tables: a table of the public schema by its name, any other by
    schema.table (statistics.user)."""
    out = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tA", "-c",
               "SELECT json_object_agg(t, c ORDER BY t) FROM (SELECT CASE WHEN table_schema = 'public' THEN "
               "table_name ELSE table_schema || '.' || table_name END AS t, json_agg(column_name ORDER BY "
               "ordinal_position) AS c FROM information_schema.columns WHERE table_schema NOT IN "
               f"{NOT_APP} AND table_name IN (SELECT tablename FROM pg_tables WHERE schemaname = table_schema) "
               "GROUP BY table_schema, table_name) x"])
    cols = json.loads(out)
    target = HERE / r.tag / "db_columns.json"
    target.write_text(json.dumps(cols, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {target.relative_to(HERE)}: {len(cols)} tables")


def down(r: Release) -> None:
    names = " ".join(f"{r.key}-{s}" for s in r.services)
    script = f"""
docker rm -f {names} >/dev/null 2>&1 || true
docker volume rm {r.key}-clock >/dev/null 2>&1 || true
docker network rm {r.key}-net >/dev/null 2>&1 || true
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
    if len(argv) in (3, 4) and argv[1] == "serve" and argv[2].replace("_", "").isalnum():
        serve(r, argv[2], dt.datetime.fromisoformat(argv[3]) if len(argv) == 4 else None)
        return 0
    print(__doc__)
    return 2
