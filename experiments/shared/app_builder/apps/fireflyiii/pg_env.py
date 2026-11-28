"""Firefly III v6.7.9 on PostgreSQL 16, on casablanca: the app's own database and REST API that a port of it needs.
Step 2 builds its examples' databases from the app's tables (`rule_checker.py --setup pg_setup.sql --base public`),
and step 4's twin copies (../../runtime_tester.py) change one copy through this API and the other through our agent
interface.

    python3 -I pg_env.py up      start PostgreSQL 16 and the release's image, with its bugs fixed (patches/), over it on
                                 casablanca; the image's own entrypoint makes the database and runs the release's
                                 migrations; then one person signs up through the app's own form and gets a token
    python3 -I pg_env.py check   one API request with the token (GET /api/v1/about) and the database's table count
    python3 -I pg_env.py dump    write pg_setup.sql beside this file: the migrated database's schema, no rows, owned by
                                 the app's database role, then check it builds in a new database
    python3 -I pg_env.py snapshot NAME   copy the served database (the person and the token's client included) to
                                 NAME while the app is stopped: a twin run's template
    python3 -I pg_env.py serve DB        restart the app over database DB of the server (a twin run's copy)
    python3 -I pg_env.py down    remove both containers, their network and the secrets

It is app.json's deploy.env: step 3's `deploy.py up` runs `up` when the server does not answer and `snapshot` for the
deployment's template, and `deploy.py down`, which step 4's twin run calls when it ends, runs `down`.

Why the official image and not the release's PHP run by hand (experiments/conversion/fireflyiii/server/build.sh at git
tag exoapp-v1, which the SQLite runs used): the image is the release as it is distributed, its PHP already has pdo_pgsql, and its entrypoint
runs the release's own database steps (firefly-iii:create-database, firefly-iii:upgrade-database), so the tables are
the ones the release makes on PostgreSQL. Both images are pinned by digest (the Firefly one is build.sh's).

The bugs step 4 found in the app are fixed in the app (REQUIREMENTS.md §평가, experiment principle 7): `up` builds
FF_IMAGE from patches/Dockerfile, which applies patches/*.patch to the pinned release image, and runs that. The image's
tag is the sha256 of the patches folder's Dockerfile and patches, so a changed patch builds a new image. What each patch
fixes, why, and the API checks that show it are in patches/README.md.

What runs where. Everything is on casablanca and listens on 127.0.0.1 only: PostgreSQL on port 55433 (container
ffpg-db, superuser postgres; `max_prepared_transactions` on, as the agent interface needs for a COMMIT that waits for a
device), the app on 18080 (container ffpg-app; NGINX_LISTEN_IP_PROTOCOL=ipv4, because casablanca's containers have no
IPv6 and the image's nginx otherwise keeps failing to listen on [::]:8080), joined by the network ffpg-net. The app connects as the database role
fireflyiii_owner, which owns its tables: that is the role a port's pg.emit(create=False) is given as `owner`, because
the app's own writes are made as it. The person is user@example.invalid, made through the sign-up form (register.py, beside
this file), and the token is made by the release's own Passport (token.php, beside this file).

The steps run on casablanca (../../runs.py), where these commands run as they are; run from another machine, each
goes to casablanca over ssh, and PostgreSQL and the API are reached there through a tunnel
(`ssh -fN -L 55433:127.0.0.1:55433 -L 18080:127.0.0.1:18080 casablanca`).

Secrets. The superuser's and the app role's passwords, the app's APP_KEY and the token are drawn at `up` and kept on
casablanca in ~/.cache/ffpg (mode 700, files 600); nothing secret is written to this repository. The superuser's
password is ~/.cache/ffpg/pg_password there.

A twin run (../../runtime_tester.py) takes its template from `snapshot NAME` and makes its two copies from it; the
app's adapter points the app at its copy with serve(db) in its start(db, now). Passport's keys are drawn once at `up`
and given to every app container (PASSPORT_PRIVATE_KEY, PASSPORT_PUBLIC_KEY), so the one token verifies on every copy.
The app's clock is not stopped (the official image has no libfaketime), so a twin run ignores the columns the app's
clock stamps or compares them only where the port's frozen clock and the app's agree.
"""
from __future__ import annotations

import hashlib
import shlex
import socket
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = HERE  # register.py and token.php, beside this file (not in server/, whose .py files are the bodies)
HOST = "casablanca"
ON_HOST = socket.gethostname() == HOST  # running on casablanca: commands run here, without ssh or a tunnel
PG_IMAGE = "postgres@sha256:07abc3f43c9395b0bdbbab36bc25ddb0e8d83cd4fcafb5fb7d6abe14ff156dd8"  # postgres:16 (16.16)
PATCHES = HERE / "patches"  # the release image (fireflyiii/core version-6.7.9, pinned in its Dockerfile) with fixes
FF_IMAGE = "ffpg-patched:" + hashlib.sha256(b"".join(
    f.name.encode() + f.read_bytes() for f in sorted([PATCHES / "Dockerfile", *PATCHES.glob("*.patch")]))).hexdigest()[:12]
DB_PORT, APP_PORT = 55433, 18080
OWNER, DATABASE, EMAIL = "fireflyiii_owner", "firefly", "user@example.invalid"
SETUP = HERE / "pg_setup.sql"

# The app container over one database of the server ($1): `up` serves the migrated database, a twin run its copy.
# Passport's keys come from ~/.cache/ffpg, so a token made once keeps verifying when the app restarts over a copy.
# The image's service manager (s6) starts nginx only once php-fpm's readiness check passes, and stops checking after a
# few failed tries: on 2026-11-27 php-fpm was up but never marked ready (s6-svstat: up, not ready), so nginx stayed
# "down (not started yet)" and /health never answered. So when the app does not answer in 180 s, nginx is started
# through s6 directly (which made it answer in 20 s that day), and only then is the container restarted.
RUN_APP = f"""
run_app() {{
  docker run -d --name ffpg-app --network ffpg-net \\
    -p 127.0.0.1:{APP_PORT}:8080 -e APP_KEY="$(cat "$S/app_key")" -e DB_CONNECTION=pgsql -e DB_HOST=ffpg-db \\
    -e DB_PORT=5432 -e DB_DATABASE="$1" -e DB_USERNAME={OWNER} -e DB_PASSWORD="$(cat "$S/owner_password")" \\
    -e PASSPORT_PRIVATE_KEY="$(cat "$S/oauth-private.key")" -e PASSPORT_PUBLIC_KEY="$(cat "$S/oauth-public.key")" \\
    -e SITE_OWNER={EMAIL} -e TZ=America/Los_Angeles -e APP_URL=http://127.0.0.1:{APP_PORT} -e TRUSTED_PROXIES='**' \\
    -e NGINX_LISTEN_IP_PROTOCOL=ipv4 {FF_IMAGE} >/dev/null
  ff_answers 180 && return 0
  echo "ffpg-app did not answer in 180 s: starting nginx through s6" >&2
  docker exec ffpg-app /command/s6-svc -u /run/service/nginx || true
  ff_answers 60 && return 0
  echo "ffpg-app still does not answer: restarting the container" >&2
  docker restart ffpg-app >/dev/null
  ff_answers 360
}}
ff_answers() {{
  timeout "$1" bash -c 'until curl -sf -o /dev/null http://127.0.0.1:{APP_PORT}/health; do sleep 2; done'
}}
"""

UP = f"""
set -euo pipefail
S=~/.cache/ffpg; mkdir -p "$S"; chmod 700 "$S"
rand() {{ head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }}
for f in pg_password owner_password; do [ -s "$S/$f" ] || {{ rand 24 > "$S/$f"; chmod 600 "$S/$f"; }}; done
[ -s "$S/app_key" ] || {{ rand 32 > "$S/app_key"; chmod 600 "$S/app_key"; }}
[ -s "$S/oauth-private.key" ] || {{ (umask 077; openssl genrsa -out "$S/oauth-private.key" 4096 2>/dev/null
  openssl rsa -in "$S/oauth-private.key" -pubout -out "$S/oauth-public.key" 2>/dev/null); }}
{RUN_APP}
docker network inspect ffpg-net >/dev/null 2>&1 || docker network create ffpg-net >/dev/null
docker container inspect ffpg-db >/dev/null 2>&1 || docker run -d --name ffpg-db --network ffpg-net \\
  -e POSTGRES_PASSWORD="$(cat "$S/pg_password")" -p 127.0.0.1:{DB_PORT}:5432 {PG_IMAGE} \\
  -c max_prepared_transactions=50 >/dev/null
timeout 120 bash -c 'until docker exec ffpg-db pg_isready -q -U postgres; do sleep 1; done'
docker exec -i ffpg-db psql -U postgres -v ON_ERROR_STOP=1 -q <<SQL
DO \\$o\\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} LOGIN PASSWORD '$(cat "$S/owner_password")'; END IF; END \\$o\\$;
SQL
docker exec ffpg-db psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '{DATABASE}'" | grep -q 1 || \\
  docker exec ffpg-db psql -U postgres -q -c "CREATE DATABASE {DATABASE} OWNER {OWNER}"
docker container inspect ffpg-app >/dev/null 2>&1 || run_app {DATABASE}
echo "up: PostgreSQL on 127.0.0.1:{DB_PORT}, Firefly III on 127.0.0.1:{APP_PORT}"
"""

SERVE = """
set -euo pipefail
S=~/.cache/ffpg
""" + RUN_APP + """
docker rm -f ffpg-app >/dev/null 2>&1 || true
run_app "$DB"
echo "serving $DB"
"""

HAS_USER = f"docker exec ffpg-db psql -U postgres -d {DATABASE} -tAc 'SELECT count(*) FROM users'"

KEEP_TOKEN = ("umask 077; docker exec ffpg-app cat /tmp/ff-token > ~/.cache/ffpg/token && "
              "docker exec ffpg-app rm -f /tmp/ff-token && echo 'token kept in ~/.cache/ffpg/token'")

CHECK = f"""
set -euo pipefail
curl -sf -H "Authorization: Bearer $(cat ~/.cache/ffpg/token)" -H 'Accept: application/vnd.api+json' \\
  http://127.0.0.1:{APP_PORT}/api/v1/about | python3 -c 'import json,sys; d=json.load(sys.stdin)["data"]; \\
print("api: Firefly III", d["version"], "on", d["driver"])'
docker exec ffpg-db psql -U postgres -d {DATABASE} -tAc \\
  "SELECT 'tables in public: ' || count(*) FROM pg_tables WHERE schemaname = 'public'"
docker exec ffpg-db psql -U postgres -d {DATABASE} -tAc \\
  "SELECT 'users.id: ' || data_type FROM information_schema.columns WHERE table_name = 'users' AND column_name = 'id'"
"""

DUMP = f"docker exec ffpg-db pg_dump -U postgres -d {DATABASE} --schema-only --no-privileges"

HEADER = f"""-- Firefly III v6.7.9 on PostgreSQL 16: the tables its own migrations make, with no rows (pg_dump --schema-only of
-- the database the release's official image migrates), owned by the app's database role {OWNER}.
-- Made by apps/fireflyiii/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port runs
-- it in each new database before pg.emit(create=False): rule_checker.py --setup <this file> --base public.
-- pg_dump's psql-only lines (\\restrict, \\unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} NOLOGIN; END IF; END $owner$;
"""

BUILT = ("SELECT 'built in a new database: ' || count(*) || ' tables, owned by ' || string_agg(DISTINCT tableowner, ',') "
         "FROM pg_tables WHERE schemaname = 'public'")

DOWN = """
docker rm -f ffpg-app ffpg-db >/dev/null 2>&1 || true
docker network rm ffpg-net >/dev/null 2>&1 || true
rm -rf ~/.cache/ffpg
echo down
"""


def ssh(command: list[str] | str, *, stdin: str | None = None, timeout: int = 900) -> str:
    """One command on casablanca, run here when this runs there and over ssh otherwise (a list is quoted for the
    shell; a script goes on stdin with "bash -s"); its output, or exit on failure."""
    remote = command if isinstance(command, str) else shlex.join(command)
    args = (["bash", "-c", remote] if ON_HOST
            else ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", HOST, remote])
    done = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)
    if done.returncode != 0:
        sys.stderr.write(done.stdout[-2000:] + done.stderr[-2000:])
        raise SystemExit(f"pg_env.py: {args[-1][:80]!r} failed with exit {done.returncode}")
    return done.stdout


def build() -> None:
    """FF_IMAGE, the release image with patches/ applied, built on casablanca when it is not there yet."""
    if not ON_HOST:
        raise SystemExit("pg_env.py up builds the patched image from this folder: run it on casablanca")
    print(ssh(f"docker image inspect {FF_IMAGE} >/dev/null 2>&1 && echo 'image {FF_IMAGE} is there' || "
              f"(docker build -q -t {FF_IMAGE} {shlex.quote(str(PATCHES))} >/dev/null && echo 'built {FF_IMAGE}')",
              timeout=1800).strip())


def up() -> None:
    build()
    print(ssh(["bash", "-s"], stdin=UP).strip())
    if ssh(HAS_USER).strip() == "0":
        register = (SERVER / "register.py").read_text(encoding="utf-8")
        print(ssh(["python3", "-", f"http://127.0.0.1:{APP_PORT}", EMAIL], stdin=register).strip())
    token = (SERVER / "token.php").read_text(encoding="utf-8")
    ssh(["docker", "exec", "-i", "ffpg-app", "php", "--", "/var/www/html", "/tmp/ff-token"], stdin=token)
    print(ssh(KEEP_TOKEN).strip())
    check()


def check() -> None:
    print(ssh(["bash", "-s"], stdin=CHECK).strip())


def serve(db: str) -> None:
    """Restart the app over database `db` of the server (a twin run's copy); the token keeps working."""
    print(ssh(f"DB={shlex.quote(db)} bash -s", stdin=SERVE).strip())


def snapshot(name: str) -> None:
    """A copy of the served database as it is now, for a twin run's template: made while the app is stopped, as
    PostgreSQL copies only a database nobody is connected to; the app is started again afterwards."""
    ssh("docker stop ffpg-app >/dev/null")
    try:
        ssh(["docker", "exec", "ffpg-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q", "-c",
             f"CREATE DATABASE {name} TEMPLATE {DATABASE}"])
    finally:
        ssh(f"docker start ffpg-app >/dev/null && timeout 600 bash -c 'until curl -sf -o /dev/null "
            f"http://127.0.0.1:{APP_PORT}/health; do sleep 2; done'")
    print(f"snapshot {name} of {DATABASE}")


def dump() -> None:
    text = ssh(DUMP)
    body = "\n".join(line for line in text.splitlines() if not line.startswith("\\"))
    sql = HEADER + body.rstrip() + "\n\nRESET ALL;\n"
    SETUP.write_text(sql, encoding="utf-8")
    tables = sum(1 for line in sql.splitlines() if line.startswith("CREATE TABLE public."))
    print(f"wrote {SETUP.name}: {len(sql.encode())} bytes, {tables} tables")
    psql = ["docker", "exec", "-i", "ffpg-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"]
    ssh([*psql, "-c", "DROP DATABASE IF EXISTS setup_check", "-c", "CREATE DATABASE setup_check"])
    try:
        ssh([*psql, "-d", "setup_check"], stdin=sql)
        print(ssh([*psql, "-d", "setup_check", "-tA", "-c", BUILT]).strip())
    finally:
        ssh([*psql, "-c", "DROP DATABASE IF EXISTS setup_check"])


def down() -> None:
    print(ssh(["bash", "-s"], stdin=DOWN).strip())


def main(argv: list[str]) -> int:
    plain = {"up": up, "check": check, "dump": dump, "down": down}
    named = {"serve": serve, "snapshot": snapshot}
    if len(argv) == 2 and argv[1] in plain:
        plain[argv[1]]()
        return 0
    if len(argv) == 3 and argv[1] in named and argv[2].replace("_", "").isalnum():
        named[argv[1]](argv[2])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
