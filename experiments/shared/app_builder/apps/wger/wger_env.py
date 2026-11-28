"""wger on PostgreSQL 16, on casablanca: the app's own database and API that a port of release 2.0 or 1.0 needs. It
is each release's deploy.env (the folder's pg_env.py runs it for that release, as deploy.py runs "a script beside
app.json"): step 2 builds its examples' databases from the app's tables (`rule_checker.py --setup pg_setup.sql --base
public`), and step 4's twin copies (../../runtime_tester.py) change one copy through this API (adapter.py) and the
other through our agent interface.

    python3 -I <release>/pg_env.py up        build the release's image when it is not there, start PostgreSQL 16 and
                                             the app over it, make the tables with the release's own steps and load
                                             its fixtures, then sign one person up through the app's own form and keep
                                             the API's credential (client.py)
    python3 -I <release>/pg_env.py check     one API request with the credential and the database's table count
    python3 -I <release>/pg_env.py dump      write <release>/pg_setup.sql: the migrated database's schema, no rows,
                                             owned by the app's database role, then check it builds in a new database
    python3 -I <release>/pg_env.py columns   write <release>/db_columns.json, {table: [columns]}, for step 1's fix check
    python3 -I <release>/pg_env.py snapshot NAME   copy the served database (the person and the credential included)
                                             to NAME while the app is stopped: a twin run's template
    python3 -I <release>/pg_env.py serve DB [NOW]  start the app again over database DB (a twin run's copy); with NOW
                                             (ISO 8601 with its offset) the app's clock stands still at that moment
    python3 -I <release>/pg_env.py down      remove the containers, their network and the secrets

The releases. wger 2.0 (2021-05-01) is built as its own Dockerfile builds it, with the release-day dependencies, and
answers its REST API (Django REST framework) at /api/v2/ with the token the user's API-key page makes. wger 1.0
(2012-10-16, then called Workout Manager) is a Django 1.4 project on Python 2.7 with no REST API: what it opens to
other programs are AJAX endpoints its own pages call (/workout/api/..., /weight/api/..., the searches), which take
the logged-in session. Why each image is as it is: images/<release>/Dockerfile. 1.0's settings.py is the tag's
settings.sample.py with images/1.0/settings_env.py appended; 2.0's is the release's extras/docker/development/settings.py,
configured by the environment.

What runs where. Everything is on casablanca and listens on 127.0.0.1 only. Each release has its own PostgreSQL 16
(container <key>-db, superuser postgres, `max_prepared_transactions` on for a COMMIT that waits for a device; the
port is app.json's deploy.cluster.port) and its own app (container <key>-app on APP_PORT), joined by the network
<key>-net, so the two releases can be up at the same time. The app connects as the database role wger_owner, which
owns its tables (app.json's deploy.owner: the role pg.emit(create=False) gets as `owner`, as the app's own writes
are made as it).

Time. The app runs in Europe/Berlin (TIME_ZONE): 2.0's docker settings default to it (the settings_global.py the tag
also has says UTC), and 1.0's sample leaves TIME_ZONE empty, so the app takes the system's zone, the container's TZ,
set to the same. The state spec of a port states it (the time zone line; app.json no longer carries it). `serve DB
NOW` stops the app's clock at NOW with libfaketime (built into both images): every write of a twin run is stamped
with the run's moment, as the port's frozen clock stamps its own, and a date the app takes as today is the run's.
libfaketime reads the moment in the container's zone, so NOW is written in Europe/Berlin. `up` runs with the real
clock. The database's clock can stand still too (../pg_clock.py: its image has libfaketime, which reads the moment
from the volume <key>-clock; set_db_clock writes it): experiment 1's API pool stops it at the runs' moment with the
app's. Django stamps its times itself, so `up`, `serve` and the twin runs leave the database's clock running.

Data. 2.0's tables come from its migrations (manage.py migrate), then the fixtures the release's own bootstrap loads
(`wger load-fixtures`: languages, exercises, muscles, days of the week, units, the gym, and an `admin` user, id 1),
then the ingredients `wger load-online-fixtures` downloads (an install step of the release's README.md), from
wger-project/data at DATA_COMMIT, its last commit before the release, checked by sha256. 1.0's come from syncdb and
the fixtures the tag holds (languages, days_of_week, categories, muscles, exercises, ingredients). The person is
`user` (2.0: user 2, after the fixtures' admin; 1.0: user 1), made through the app's own sign-up form (client.py).
2.0's credential is the API key the app's own page makes (a row of authtoken_token); 1.0's is a logged-in session,
whose row of django_session is in the database, so every copy a twin run makes keeps it valid. 1.0's five AJAX writes
only change rows its API cannot make (a workout's days, sets and their settings, which the app's form pages make), so
`up` gives the person one such workout (SEED_1_0, loaded once into the served database, as those pages leave it): every
snapshot then carries it, and step 1's API-write check, step 4's twin copies and step 3's deployment start with rows
those writes can change.

Secrets. The superuser's and the app role's passwords, 2.0's SECRET_KEY, the person's password and the credential
are drawn at `up` and kept on casablanca in ~/.cache/wger-<release> (mode 700, files 600); nothing secret is written to
this repository. The superuser's password is the folder's pg_password (app.json's deploy.cluster.password_file).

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
TIME_ZONE = "Europe/Berlin"
DATABASE, OWNER, USERNAME, EMAIL = "wger", "wger_owner", "user", "user@example.invalid"
LOADED = "wger_env: the tables and fixtures of the release are in"  # the database's comment once up has made it
FAKETIME = ("https://github.com/wolfcw/libfaketime/archive/refs/tags/v0.9.10.tar.gz",
            "729ad33b9c750a50d9c68e97b90499680a74afd1568d859c574c0fe56fe7947f")
DATA_COMMIT = "bfa65cbe1ee381af0bad097deec678aa998439eb"  # wger-project/data, 2020-12-20: its last before 2021-05-01
DATA_FILES = {"ingredients.json.zip": "5691274f89bd4017c3afa7850f26a355fed5d2cb9166b2e4429458df5b58d6a3",
              "weight_units.json.zip": "911d1da8e894e013ce56c7ec119c6c08ceb151e46bb66f40b5fc0b15a8a8492a",
              "ingredient_units.json.zip": "3d0acd6c18c685c7d7b5bd09cb0efc9f4e73216d211e5c673ccd717b4b492120"}


@dataclass(frozen=True)
class Release:
    tag: str  # the release (app.json's release and version)
    key: str  # the containers' and network's prefix
    app_port: int  # the app on casablanca's loopback
    health: str  # a page the app answers without a login once it is up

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
        """The image's name: its tag is a hash of what it is built from (the release's commit, this release's image
        folder, the libfaketime source and, for 2.0, the ingredient fixtures), so a change builds a new image."""
        h = hashlib.sha256(f"{self.app_json['commit']}|{FAKETIME[1]}|{sorted(DATA_FILES.items())}".encode())
        for f in sorted((HERE / "images" / self.tag).iterdir()):
            h.update(f.name.encode() + f.read_bytes())
        return f"wger-env-{self.tag.replace('.', '')}:{h.hexdigest()[:12]}"


RELEASES = {"2.0": Release("2.0", "wg20", 18084, "/en/user/login"),
            "1.0": Release("1.0", "wg10", 18085, "/login")}


def release(tag: str) -> Release:
    if tag not in RELEASES:
        raise SystemExit(f"wger_env.py: no release {tag!r} (known: {', '.join(RELEASES)})")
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
        raise SystemExit(f"wger_env.py: {args[-1][:80]!r} failed with exit {done.returncode}")
    return done.stdout


# ── the image ───────────────────────────────────────────────────────────────────────────────────────────────────
def build(r: Release) -> None:
    """The release's image, built on casablanca from the tag (git archive of app.json's source at its commit) and
    this release's images/ folder, when it is not there yet."""
    if not ON_HOST:
        raise SystemExit("wger_env.py up builds the release's image from this folder: run it on casablanca")
    if subprocess.run(["docker", "image", "inspect", r.image], capture_output=True).returncode == 0:
        print(f"image {r.image} is there")
        return
    a = r.app_json
    ctx = f"{BUILD}/wger-{r.tag}-{r.image.rsplit(':', 1)[1]}"
    data = "".join(f'curl -sfL -o "$C/fixtures-online/{name}" '
                   f'https://github.com/wger-project/data/raw/{DATA_COMMIT}/fixtures/{name}\n'
                   f'echo "{sha}  $C/fixtures-online/{name}" | sha256sum -c --quiet\n'
                   for name, sha in DATA_FILES.items()) if r.tag == "2.0" else ""
    settings = ('cat "$C/app/workout_manager/settings.sample.py" "$C/settings_env.py" > "$C/settings.py"\n'
                if r.tag == "1.0" else "")
    script = f"""
set -euo pipefail
C={shlex.quote(ctx)}
rm -rf "$C" && mkdir -p "$C/app" "$C/fixtures-online"
git -C {shlex.quote(a['source'])} archive {shlex.quote(a['commit'])} | tar -x -C "$C/app"
cp -r {shlex.quote(str(HERE / 'images' / r.tag))}/. "$C/"
curl -sfL -o "$C/libfaketime-0.9.10.tar.gz" {FAKETIME[0]}
echo "{FAKETIME[1]}  $C/libfaketime-0.9.10.tar.gz" | sha256sum -c --quiet
{data}{settings}docker build -q -t {r.image} "$C" >/dev/null
rm -rf "$C"
echo "built {r.image}"
"""
    print(ssh(["bash", "-s"], stdin=script, timeout=3600).strip())


def build_db() -> None:
    """The database's image (pg_clock.py), built on casablanca when it is not there yet."""
    if not ON_HOST:
        raise SystemExit("wger_env.py up builds the database's image: run it on casablanca")
    out = ssh(["bash", "-s"], stdin="set -euo pipefail\n" + pg_clock.build_script("postgres16", BUILD), timeout=3600)
    print(out.strip() or f"image {pg_clock.image('postgres16')} is there")


def set_db_clock(r: Release, now: dt.datetime | None) -> None:
    """Stop the database's clock at `now` (every database of the server), or with None let it run again."""
    ssh(["bash", "-s"], stdin="set -euo pipefail\n" + pg_clock.set_script(r.key, now))


# ── the app's container ─────────────────────────────────────────────────────────────────────────────────────────
def app_env(r: Release) -> str:
    """The app container's environment, as docker run's -e flags in bash (the secrets read from their files there):
    the database is $1 of the function the flags are used in."""
    if r.tag == "2.0":
        return (f'-e DJANGO_DB_ENGINE=django.db.backends.postgresql -e DJANGO_DB_DATABASE="$1" '
                f'-e DJANGO_DB_USER={OWNER} -e DJANGO_DB_PASSWORD="$(cat "$S/owner_password")" '
                f'-e DJANGO_DB_HOST={r.key}-db -e DJANGO_DB_PORT=5432 -e SECRET_KEY="$(cat "$S/secret_key")" '
                f'-e SITE_URL={r.base_url} -e DJANGO_CACHE_BACKEND=django.core.cache.backends.filebased.FileBasedCache '
                f'-e DJANGO_CACHE_LOCATION=/tmp/wger-cache -e TZ={TIME_ZONE}')
    return (f'-e DB_NAME="$1" -e DB_USER={OWNER} -e DB_PASSWORD="$(cat "$S/owner_password")" '
            f'-e DB_HOST={r.key}-db -e DB_PORT=5432 -e TZ={TIME_ZONE}')


def functions(r: Release) -> str:
    """Bash functions every script below uses: run_app DB [MOMENT] starts the app over DB (with MOMENT, in the app's
    zone as libfaketime reads it, its clock stands still there); run_once DB CMD... runs a command of the app in a
    container of its own (the release's own database steps)."""
    return f"""
S={r.secrets}
run_app() {{
  local ft=()
  if [ -n "${{2:-}}" ]; then
    ft=(-e LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 -e "FAKETIME=$2" -e FAKETIME_DONT_FAKE_MONOTONIC=1)
  fi
  docker rm -f {r.key}-app >/dev/null 2>&1 || true
  docker run -d --name {r.key}-app --network {r.key}-net -p 127.0.0.1:{r.app_port}:8000 {app_env(r)} \\
    ${{ft[@]+"${{ft[@]}}"}} {r.image} >/dev/null
  timeout 300 bash -c 'until curl -sf -o /dev/null {r.base_url}{r.health}; do sleep 1; done'
}}
run_once() {{
  docker run --rm --network {r.key}-net {app_env(r)} {r.image} "${{@:2}}"
}}
"""


def migrate_and_load(r: Release) -> str:
    if r.tag == "2.0":
        online = " ".join(f"/home/wger/fixtures-online/{name}" for name in DATA_FILES)
        return f"""
run_once {DATABASE} python manage.py migrate --noinput | tail -n 1
run_once {DATABASE} wger load-fixtures | tail -n 1
run_once {DATABASE} python manage.py loaddata {online} | tail -n 3
"""
    return f"""
run_once {DATABASE} python manage.py syncdb --noinput | tail -n 1
run_once {DATABASE} python manage.py loaddata languages days_of_week categories muscles exercises ingredients | tail -n 1
"""


def up_script(r: Release) -> str:
    return f"""
set -euo pipefail
{functions(r)}
mkdir -p "$S"; chmod 700 "$S"
rand() {{ head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }}
for f in pg_password owner_password secret_key; do [ -s "$S/$f" ] || {{ (umask 077; rand 40 > "$S/$f"); }}; done
docker network inspect {r.key}-net >/dev/null 2>&1 || docker network create {r.key}-net >/dev/null
{pg_clock.volume_script(r.key)}docker container inspect {r.key}-db >/dev/null 2>&1 || docker run -d --name {r.key}-db --network {r.key}-net \\
  -e POSTGRES_PASSWORD="$(cat "$S/pg_password")" -p 127.0.0.1:{r.db_port}:5432 {pg_clock.flags(r.key)} \\
  {pg_clock.image('postgres16')} -c max_prepared_transactions=50 >/dev/null
timeout 120 bash -c 'until docker exec {r.key}-db pg_isready -q -U postgres; do sleep 1; done'
sleep 1
{pg_clock.set_script(r.key, None)}docker exec -i {r.key}-db psql -U postgres -v ON_ERROR_STOP=1 -q <<SQL
DO \\$o\\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} LOGIN PASSWORD '$(cat "$S/owner_password")'; END IF; END \\$o\\$;
SQL
# The database is made again unless an earlier up finished it: its comment says so only after the release's steps ran
loaded=$(docker exec {r.key}-db psql -U postgres -tAc \\
  "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '{DATABASE}'")
if [ "$loaded" != "{LOADED}" ]; then
  docker exec {r.key}-db psql -U postgres -q -c "DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)" \\
    -c "CREATE DATABASE {DATABASE} OWNER {OWNER}"
{migrate_and_load(r)}
  docker exec {r.key}-db psql -U postgres -q -c "COMMENT ON DATABASE {DATABASE} IS '{LOADED}'"
fi
docker container inspect {r.key}-app >/dev/null 2>&1 || run_app {DATABASE}
echo "up: PostgreSQL on 127.0.0.1:{r.db_port}, wger {r.tag} on {r.base_url}"
"""


def has_user(r: Release) -> bool:
    out = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tAc",
               f"SELECT count(*) FROM auth_user WHERE username = '{USERNAME}'"]).strip()
    return out == "1"


# 1.0's workout of the person (user 1), as the app's form pages make it: a workout, a day on Monday, two sets of two
# fixture exercises and their settings. Ids from 9001 stay clear of what the sequences hand out for a while.
SEED_1_0 = [
    "INSERT INTO manager_trainingschedule (id, user_id, creation_date, comment) "
    "VALUES (9001, 1, '2026-11-19', 'Smoke workout')",
    "INSERT INTO manager_day (id, training_id, description) VALUES (9002, 9001, 'Smoke day')",
    "INSERT INTO manager_day_day (day_id, daysofweek_id) VALUES (9002, 1)",
    "INSERT INTO manager_set (id, exerciseday_id, \"order\", sets) VALUES (9003, 9002, 1, 3), (9004, 9002, 2, 4)",
    "INSERT INTO manager_set_exercises (set_id, exercise_id) VALUES (9003, 1), (9004, 2)",
    "INSERT INTO manager_setting (id, set_id, exercise_id, reps, \"order\", comment) "
    "VALUES (9005, 9003, 1, 10, 1, ''), (9006, 9003, 1, 8, 2, ''), (9007, 9004, 2, 12, 1, '')",
]


def seed(r: Release) -> None:
    """SEED_1_0 into 1.0's served database, once (the module docstring's Data): in one transaction, skipped when the
    workout is there."""
    if r.tag != "1.0":
        return
    have = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tAc",
                "SELECT count(*) FROM manager_trainingschedule WHERE id = 9001"]).strip()
    if have == "1":
        return
    sql = "BEGIN;\n" + ";\n".join(SEED_1_0) + ";\nCOMMIT;\n"
    ssh(["docker", "exec", "-i", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-v", "ON_ERROR_STOP=1",
         "-q"], stdin=sql)
    print("seed: the person's workout (SEED_1_0)")


def up(r: Release) -> None:
    build(r)
    build_db()
    print(ssh(["bash", "-s"], stdin=up_script(r)).strip())
    if not has_user(r):
        client = (HERE / "client.py").read_text(encoding="utf-8")
        email = EMAIL if r.tag == "2.0" else "-"
        print(ssh(["python3", "-", r.tag, r.base_url, USERNAME, email, r.secrets], stdin=client).strip())
    seed(r)
    check(r)


CHECK_API = """
import json, os, sys, urllib.request
release, base, secrets = sys.argv[1:4]
secrets = os.path.expanduser(secrets)
if release == "2.0":
    token = open(os.path.join(secrets, "token")).read().strip()
    req = urllib.request.Request(base + "/api/v2/userprofile/",
                                 headers={"Authorization": "Token " + token, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        print("api: the user profile of user", json.load(r)["results"][0]["user"])
else:
    cookie = json.load(open(os.path.join(secrets, "session.json")))
    req = urllib.request.Request(base + "/weight/api/get_weight_data/", headers={
        "X-Requested-With": "XMLHttpRequest", "Cookie": "sessionid=" + cookie["sessionid"]})
    with urllib.request.urlopen(req, timeout=60) as r:
        print("api: the session reads", len(json.load(r)), "weight entries")
"""


def check(r: Release) -> None:
    print(ssh(["python3", "-", r.tag, r.base_url, r.secrets], stdin=CHECK_API).strip())
    script = f"""
set -euo pipefail
docker exec {r.key}-db psql -U postgres -d {DATABASE} -tAc \\
  "SELECT 'tables in public: ' || count(*) FROM pg_tables WHERE schemaname = 'public'"
docker exec {r.key}-db psql -U postgres -d {DATABASE} -tAc \\
  "SELECT 'users: ' || string_agg(id || ' ' || username, ', ' ORDER BY id) FROM auth_user"
"""
    print(ssh(["bash", "-s"], stdin=script).strip())


def moment_text(now: dt.datetime) -> str:
    """`now` as libfaketime's FAKETIME reads a moment that stands still: the wall time in the container's zone."""
    if now.tzinfo is None:
        raise SystemExit("wger_env.py serve: the moment needs its offset")
    return now.astimezone(ZoneInfo(TIME_ZONE)).strftime("%Y-%m-%d %H:%M:%S")


def serve(r: Release, db: str, now: dt.datetime | None = None) -> None:
    """Start the app again over database `db` of the server (a twin run's copy); the credential keeps working, as
    it is a row of every copy. With `now`, the app's clock stands still at that moment."""
    moment = moment_text(now) if now is not None else ""
    script = f"set -euo pipefail\n{functions(r)}\nrun_app {shlex.quote(db)} {shlex.quote(moment)}\n"
    ssh(["bash", "-s"], stdin=script)
    print(f"serving {db}" + (f" with the clock at {moment} {TIME_ZONE}" if moment else ""))


def snapshot(r: Release, name: str) -> None:
    """A copy of the served database as it is now, for a twin run's template: made while the app is stopped, as
    PostgreSQL copies only a database nobody is connected to; the app is started again afterwards."""
    ssh(f"docker stop {r.key}-app >/dev/null")
    try:
        ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q", "-c",
             f"CREATE DATABASE {name} TEMPLATE {DATABASE}"])
    finally:
        ssh(f"docker start {r.key}-app >/dev/null && timeout 300 bash -c 'until curl -sf -o /dev/null "
            f"{r.base_url}{r.health}; do sleep 1; done'")
    print(f"snapshot {name} of {DATABASE}")


def header(r: Release) -> str:
    return f"""-- wger {r.tag} on PostgreSQL 16: the tables its own steps make, with no rows (pg_dump --schema-only of the
-- database wger_env.py up makes), owned by the app's database role {OWNER}.
-- Made by apps/wger/{r.tag}/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port runs
-- it in each new database before pg.emit(create=False): rule_checker.py --setup <this file> --base public.
-- pg_dump's psql-only lines (\\restrict, \\unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} NOLOGIN; END IF; END $owner$;
"""


def dump(r: Release) -> None:
    text = ssh(f"docker exec {r.key}-db pg_dump -U postgres -d {DATABASE} --schema-only --no-privileges")
    body = "\n".join(line for line in text.splitlines() if not line.startswith("\\"))
    sql = header(r) + body.rstrip() + "\n\nRESET ALL;\n"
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
    out = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tA", "-c",
               "SELECT json_object_agg(t, c ORDER BY t) FROM (SELECT table_name AS t, json_agg(column_name ORDER BY "
               "ordinal_position) AS c FROM information_schema.columns WHERE table_schema = 'public' "
               "GROUP BY table_name) x"])
    cols = json.loads(out)
    target = HERE / r.tag / "db_columns.json"
    target.write_text(json.dumps(cols, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {target.relative_to(HERE)}: {len(cols)} tables")


def down(r: Release) -> None:
    script = f"""
docker rm -f {r.key}-app {r.key}-db >/dev/null 2>&1 || true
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
