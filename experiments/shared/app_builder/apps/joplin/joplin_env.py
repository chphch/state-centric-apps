"""Joplin on casablanca, headless, with a PostgreSQL 16 mirror of its profile: the original app a port of release
v0.10.65 or v1.4.10 needs (experiment 1's fourth app, ../../../../story_success/README.md). It is each release's
deploy.env (the folder's pg_env.py runs it, as deploy.py runs "a script beside app.json"): step 2 builds its examples'
databases from the mirror's tables (`rule_checker.py --setup pg_setup.sql`), and step 4's twin copies
(../../runtime_tester.py) change one copy through the app (adapter.py) and the other through our agent interface.

    python3 -I <release>/pg_env.py up        build the images when they are not there, start PostgreSQL 16, make the
                                             blank profile with the release's own commands, make the mirror's tables
                                             from its SQLite schema and load the blank profile's rows into them
    python3 -I <release>/pg_env.py check     the mirror's table count, and the app answering from a profile pushed
                                             from it
    python3 -I <release>/pg_env.py dump      write <release>/pg_setup.sql: the mirror's schema, no rows, owned by the
                                             app's database role, then check it builds in a new database
    python3 -I <release>/pg_env.py columns   write <release>/db_columns.json, {table: [columns]}, for step 1's fix check
    python3 -I <release>/pg_env.py snapshot NAME   copy the baseline database `joplin` (the blank profile's rows) to
                                             NAME: a twin run's template
    python3 -I <release>/pg_env.py serve DB [NOW]  push database DB's rows into a new profile and start the app over it
                                             (a twin run's copy); with NOW (ISO 8601 with its offset) the app's clock
                                             stands still at that moment
    python3 -I <release>/pg_env.py pull DB   write the served profile's rows into database DB (adapter.py settle)
    python3 -I <release>/pg_env.py firststart DB [NOW]   run the app once over database DB's rows and write what it did
                                             back (first_start: the search index, the selected notebook)
    python3 -I <release>/pg_env.py down      remove the containers, the volume and the secrets

Why a mirror (agent default, 2026-11-30, coordinator OK'd; the open choice is task-tree SP.128.32). Joplin is an app on
the user's device: no server and no database server; its state is one SQLite file, `database.sqlite`, in the profile
folder, and the attachments' files in `resources/`. The app builder builds a port inside a PostgreSQL 16 database that
holds the original app's tables (../../README.md §옮기기), and the first experiment's three conditions start from the
same rows in it. ListenBrainz v-2017-07-27 set the precedent for state outside PostgreSQL: its listens are in InfluxDB
and the adapter reads them as rows of PostgreSQL tables. Here all of the state is outside, so the PostgreSQL database
is the state's home and the profile a working copy of it:
  - PUSH, before the app starts: mirror.py makes a profile from the blank one of the release (its own schema after the
    migrations) and the rows of the database (settings, folders, notes, tags, ...);
  - the app runs on the profile (v1.4.10: the Data REST API of `joplin server start`, and the command line; v0.10.65:
    the command line), its clock stopped where the run says;
  - PULL, when the app has done what it does after a call (adapter.py settle): the profile's SQLite rows replace the
    database's mirror tables, so everything that reads the database (the twin run's comparison, the first experiment's
    end state capture) reads the app's state.
The mirror, its type mapping and what it leaves out are in mirror.py's header. The PostgreSQL database is therefore
"the original app's database" of the port; there is no per-user data: the profile is the single user (the port's user
1).

Releases. Both are the release's own terminal app, built into images joplin-cli:<tag> from the tag's clone
(images/<tag>/Dockerfile); the environment's image adds libfaketime and the forwarder below (images/<tag>/env.Dockerfile).
  v0.10.65 (2017): CliClient, node 8. The command line is the whole API; there is no server, so the container only
    sleeps and each command is run in it with `docker exec` (images/cli-headless.js preloaded, which only makes a failed
    command exit 1, as v1.4.10 does); the first experiment's API pool starts it instead with only the forwarder, whose
    command-line route (container_script's bridge) runs the commands over HTTP. Its one-shot mode has no selected notebook, so only the commands that name no note
    run (api_operations.py lists the others as not runnable headless).
  v1.4.10 (2020): packages/app-cli, node 12. `joplin server start` runs the Data REST API (the Web Clipper service) on
    the profile's `api.port` (set to 41184 in the blank profile); the release binds it to 127.0.0.1 inside the
    container, so images/proxy.js listens on 0.0.0.0:8000 and forwards to it, with the person's token, which the API
    takes as the query parameter `token`, taken from an `Authorization: Token <t>` header when the request has no
    `token` (experiment 1's API functions send that header for every app). The command line also runs in the same
    container on the same profile with `docker exec` (the release's own advice is a separate profile for the server; the
    two processes share a SQLite file, which holds; a setting a command saves, such as the selected notebook, is read by
    the server's process only when it starts).
  The plugin API, the Android intents and the Electron debugging port belong to the desktop and mobile apps and have no
  headless equivalent (api_operations.py lists them with the reason).

Identity. The user is the profile; its credential is the Data API token, `api.token` of the `settings` table (random,
made by the release at the blank profile's first start and kept in every copy of the database, as the other apps keep
the token in the template). v0.10.65 has no credential.

Time. The container runs in UTC (TZ); the app stamps every time from its own clock (milliseconds since the epoch), which
`serve DB NOW` stops with libfaketime at NOW (FAKETIME_DONT_FAKE_MONOTONIC: timers keep their length). Nothing in
the mirror's PostgreSQL stamps a time, so its clock is not stopped. The release's background services (revisions,
resource service) are not started by the command line or the server (app-cli's app.js starts them only for the
interactive terminal UI), so a call's effect is done when it answers: settle has nothing to wait for. The search index
is the exception: v1.4.10 syncs it once, 10 s after it starts (INDEX_WAIT), from the rows of item_changes, and not again
for the writes that follow (no other call schedules it in the command-line app), so a REST search finds the notes that
were there at the start and not the ones a run made. `serve` waits for that timer before the first call, so no call
races it, and `first_start` builds the index for rows put straight into the tables.

What runs where. Everything is on casablanca and listens on 127.0.0.1 only. A release has its own PostgreSQL 16
(container <key>-db, superuser postgres, `max_prepared_transactions` on for a COMMIT that waits for a device; the port
is app.json's deploy.cluster.port) and one app container <key>-app (v1.4.10: on APP_PORT), run as the host user so the
profile folder's files are the host user's. Profiles are in the secrets folder (the blank profile, and `serving/` for
the one the app container serves).

Secrets. The superuser's and the app role's passwords are drawn at `up` and kept on casablanca in ~/.cache/joplin-<tag>
(mode 700, files 600); the Data API token is a row of the database. Nothing secret is written to this repository.

The steps run on casablanca (../../runs.py), where these commands run as they are; run from another machine, each goes
to casablanca over ssh, and the images can only be built there.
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

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:  # apps/, where pg_clock.py is
    sys.path.insert(0, str(HERE.parent))
import pg_clock  # noqa: E402
HOST = "casablanca"
ON_HOST = socket.gethostname() == HOST  # running on casablanca: commands run here, without ssh
BUILD = "/data/users/hyunwoojung/work/app-builder/build"  # build contexts, made again each build
CLONES = "/data/users/hyunwoojung/app-builder/joplin"  # the base images' build context: src/<tag> is the tag's clone
TIME_ZONE = "UTC"
DATABASE, OWNER = "joplin", "joplin_owner"
LOADED = "joplin_env: the mirror of the blank profile is in"  # the database's comment once up has made it
API_PORT = 41184  # the profile's api.port (inside the container, behind images/proxy.js)
# Seconds `serve` waits after the server answers: v1.4.10 starts a timer for its search index at start-up
# (BaseApplication.ts start(): SearchEngine.scheduleSyncTables(), a 10 s setTimeout on the real clock, which
# libfaketime leaves alone) that builds the index when the setting searchEngine.initialIndexingDone is false and else
# adds the notes in the rows of item_changes it has not yet seen. A call that came before it would be indexed or not
# by the moment it came, so the first call waits for it; the release starts no other timer (§Time).
INDEX_WAIT = 12
FAKETIME = ("https://github.com/wolfcw/libfaketime/archive/refs/tags/v0.9.10.tar.gz",
            "729ad33b9c750a50d9c68e97b90499680a74afd1568d859c574c0fe56fe7947f")
MAIN = {"v0.10.65": "/joplin/CliClient/build/main.js", "v1.4.10": "/joplin/packages/app-cli/build/main.js"}


@dataclass(frozen=True)
class Release:
    tag: str  # the release (app.json's release and version)
    key: str  # the containers' prefix
    app_port: int  # the Data REST API on casablanca's loopback (0: the release has no server)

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
    def rest(self) -> bool:
        return self.app_port > 0

    @property
    def main(self) -> str:
        """The release's command-line entry point in its container."""
        return MAIN[self.tag]

    @property
    def node(self) -> list[str]:
        """node's command for the release's command line. v0.10.65's runs with images/cli-headless.js preloaded: its
        one-shot mode exits 0 after a failed command (that file's header)."""
        return ["node"] + ([] if self.rest else ["-r", "/opt/jp/cli-headless.js"]) + [self.main]

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.app_port}"

    @property
    def base_image(self) -> str:
        return f"joplin-cli:{self.tag}"

    @property
    def image(self) -> str:
        """The environment's image: its tag is a hash of what it is built from (the release's commit, the image folder,
        the forwarder and start script, the libfaketime source), so a change builds a new image."""
        h = hashlib.sha256(f"{self.app_json['commit']}|{FAKETIME[1]}".encode())
        for f in sorted((HERE / "images" / self.tag).iterdir()) + [HERE / "images" / n for n in
                                                                   ("proxy.js", "run.sh", "cli-headless.js")]:
            h.update(f.name.encode() + f.read_bytes())
        return f"joplin-env-{self.tag.replace('.', '').replace('v', '')}:{h.hexdigest()[:12]}"


RELEASES = {"v0.10.65": Release("v0.10.65", "jp010", 0), "v1.4.10": Release("v1.4.10", "jp14", 18471)}


def release(tag: str) -> Release:
    if tag not in RELEASES:
        raise SystemExit(f"joplin_env.py: no release {tag!r} (known: {', '.join(RELEASES)})")
    return RELEASES[tag]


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
        raise SystemExit(f"joplin_env.py: {args[-1][:80]!r} failed with exit {done.returncode}")
    return done.stdout


# ── the images ──────────────────────────────────────────────────────────────────────────────────────────────────
def build(r: Release) -> None:
    """The base image joplin-cli:<tag> (images/<tag>/Dockerfile over the tag's clone, CLONES/src/<tag>) and the
    environment's image (images/<tag>/env.Dockerfile), each built on casablanca when it is not there yet."""
    if not ON_HOST:
        raise SystemExit("joplin_env.py up builds the images from this folder: run it on casablanca")
    if subprocess.run(["docker", "image", "inspect", r.base_image], capture_output=True).returncode != 0:
        a = r.app_json
        head = ssh(["git", "-C", f"{CLONES}/src/{r.tag}", "rev-parse", "HEAD"]).strip()
        if not head.startswith(a["commit"]):
            raise SystemExit(f"joplin_env.py: {CLONES}/src/{r.tag} is at {head}, not the release's {a['commit']}")
        ssh(["bash", "-c", f"cd {shlex.quote(CLONES)} && docker build -q -f {shlex.quote(str(HERE / 'images' / r.tag / 'Dockerfile'))} "
                           f"-t {r.base_image} ."], timeout=7200)
        print(f"built {r.base_image}")
    if subprocess.run(["docker", "image", "inspect", r.image], capture_output=True).returncode == 0:
        print(f"image {r.image} is there")
        return
    ctx = f"{BUILD}/joplin-{r.tag}-{r.image.rsplit(':', 1)[1]}"
    script = f"""
set -euo pipefail
C={shlex.quote(ctx)}
rm -rf "$C" && mkdir -p "$C"
cp {shlex.quote(str(HERE / 'images' / r.tag / 'env.Dockerfile'))} "$C/Dockerfile"
cp {" ".join(shlex.quote(str(HERE / 'images' / n)) for n in ("proxy.js", "run.sh", "cli-headless.js"))} "$C/"
curl -sfL -o "$C/libfaketime-0.9.10.tar.gz" {FAKETIME[0]}
echo "{FAKETIME[1]}  $C/libfaketime-0.9.10.tar.gz" | sha256sum -c --quiet
docker build -q -t {r.image} "$C" >/dev/null
rm -rf "$C"
echo "built {r.image}"
"""
    print(ssh(["bash", "-s"], stdin=script, timeout=3600).strip())


def build_db() -> None:
    """The database's image (pg_clock.py), built on casablanca when it is not there yet."""
    if not ON_HOST:
        raise SystemExit("joplin_env.py up builds the database's image: run it on casablanca")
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
    out = run_mirror(r, "push", *conninfo(r), "--db", db, "--blank", blank_dir(r), "--profile", profile)
    return json.loads(out.strip().splitlines()[-1])


def pull(r: Release, db: str, profile: str) -> dict[str, int]:
    """Database `db`'s mirror tables replaced by the profile's rows (mirror.py pull)."""
    out = run_mirror(r, "pull", *conninfo(r), "--db", db, "--profile", profile)
    return json.loads(out.strip().splitlines()[-1])


def token(r: Release, db: str) -> str:
    """The Data API token the database's `settings` table holds."""
    return run_mirror(r, "setting", *conninfo(r), "--db", db, "--key", "api.token").strip()


# ── the containers ──────────────────────────────────────────────────────────────────────────────────────────────
def moment_text(now: dt.datetime) -> str:
    """`now` as libfaketime's FAKETIME reads a moment that stands still: the wall time in the container's zone (UTC)."""
    if now.tzinfo is None:
        raise SystemExit("joplin_env.py: the moment needs its offset")
    return now.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def container_script(r: Release, name: str, profile: str, port: int | None, moment: str = "",
                     limits: str = "--memory 1g --pids-limit 256", dns: str = "--dns 127.0.0.1",
                     bridge: dict | None = None) -> str:
    """Bash that starts container `name` over the profile folder `profile` (a path on casablanca, ~ allowed): the
    release's server behind the forwarder, published on 127.0.0.1:`port`, or (no server) `sleep`. It runs as the host
    user. With `moment` (in UTC as libfaketime reads it) the app's clock stands still there. It answers once the
    server does. Network: the container resolves no name (--dns), so a call the app makes out fails closed.

    `bridge` ({"commands": [command, ...], "token": "..."}) turns on the forwarder's command-line route (images/proxy.js:
    the commands the agent of experiment 1's condition 1 may run, which only the token's holder may) and publishes the
    forwarder on `port` for a release with no server too, which then runs only the forwarder. The token goes into the
    container through the script's own environment, not through a command line."""
    ft = (f'-e LD_PRELOAD=/usr/local/lib/faketime/libfaketime.so.1 -e "FAKETIME={moment}" '
          "-e FAKETIME_DONT_FAKE_MONOTONIC=1") if moment else ""
    served = r.rest or bool(bridge)  # the forwarder runs (v0.10.65 without a bridge has no process but `sleep`)
    publish = f"-p 127.0.0.1:{port}:8000" if served and port else ""
    command = "sh /opt/jp/run.sh" if served else "sleep infinity"
    cli = ""
    token_env = ""
    if bridge:
        cli = f"-e CLI_COMMANDS={shlex.quote(','.join(bridge['commands']))} "
        if not r.rest:
            cli += "-e NO_SERVER=1 -e CLI_PRELOAD=/opt/jp/cli-headless.js "
        if bridge.get("token"):
            cli += "-e BRIDGE_TOKEN "
            token_env = f"BRIDGE_TOKEN={shlex.quote(bridge['token'])} "
    if r.rest and port:
        wait = (f"timeout 120 bash -c 'until [ \"$(curl -s http://127.0.0.1:{port}/ping)\" = JoplinClipperServer ]; "
                f"do sleep 0.5; done'\nsleep {INDEX_WAIT}\n")
    elif served and port:  # no server: the forwarder answers 404 to anything but its command-line route
        wait = f"timeout 120 bash -c 'until curl -s -o /dev/null http://127.0.0.1:{port}/; do sleep 0.5; done'\n"
    else:
        wait = ""
    return f"""
P={profile}
docker rm -f {name} >/dev/null 2>&1 || true
{token_env}docker run -d --name {name} -u "$(id -u):$(id -g)" -e HOME=/tmp -e TZ={TIME_ZONE} -e MAIN={r.main} {cli}{ft} \\
  -v "$P":/profile {publish} {dns} {limits} {r.image} {command} >/dev/null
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
    ssh(["bash", "-s"], stdin="set -euo pipefail\n" + container_script(r, name, profile, port or r.app_port or None,
                                                                       moment), timeout=300)
    print(f"serving {db}" + (f" with the clock at {moment} {TIME_ZONE}" if moment else ""))


# The tables the app's first-start work writes (first_start): the settings (the selected notebook, the index's marks),
# the search index's rows and the change log with its counter
FIRST_START_TABLES = ("settings", "notes_normalized", "item_changes", "sqlite_sequence")


def first_start(r: Release, db: str, now: dt.datetime | None = None) -> dict[str, int]:
    """The work the app does on rows it has not run over yet, done once and written back into database `db`: rows put
    straight into the mirror tables (an initial state) have no search index and no selected notebook. v1.4.10: the
    setting searchEngine.initialIndexingDone is set to false, so the app builds the whole index (its own rebuildIndex_)
    at its start-up timer, and its start-up selects a notebook (settings.activeFolderId: the newest one when the setting
    names none that exists, Folder.defaultFolder); v0.10.65 selects the notebook when any command runs. The app is served
    over `db` with its clock at `now`, its profile pulled into a scratch database, and the tables in FIRST_START_TABLES
    (those of them the release has) copied from there into `db`, so what a port added to `db` (columns, other schemas) is
    left alone. An idle run of the app over the result changes no table. Returns the rows copied by table."""
    scratch = f"{db}_firststart"
    psql = ["docker", "exec", "-i", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"]
    if r.rest:
        # triggers off for this session: over a port's start database the settings table has the port's access rule,
        # which refuses a write by anyone but the user's own login (the app's first start is not the user's write)
        ssh([*psql, "-d", db, "-c", "SET session_replication_role = replica", "-c",
             "UPDATE public.settings SET value = '0' WHERE \"key\" = 'searchEngine.initialIndexingDone'"])
    ssh([*psql, "-c", f"DROP DATABASE IF EXISTS {scratch} WITH (FORCE)", "-c",
         f"CREATE DATABASE {scratch} TEMPLATE {DATABASE} OWNER {OWNER}"])
    serve(r, db, now)
    try:
        if not r.rest:
            cli(r, ["version"])
        pull(r, scratch, profile_dir(r, "serving"))
        tables = [t for t in FIRST_START_TABLES if t in json.loads(
            run_mirror(r, "columns", "--sqlite", f"{blank_dir(r)}/database.sqlite"))]
        out = run_mirror(r, "copy", *conninfo(r), "--db", scratch, "--to", db, "--tables", ",".join(tables))
        return json.loads(out.strip().splitlines()[-1])
    finally:
        stop(r)
        ssh([*psql, "-c", f"DROP DATABASE IF EXISTS {scratch} WITH (FORCE)"])


def stop(r: Release, name: str | None = None) -> None:
    ssh(f"docker rm -f {name or r.key + '-app'} >/dev/null 2>&1 || true")


def cli(r: Release, args: list[str], *, name: str | None = None, stdin: str | None = None, timeout: int = 300
        ) -> tuple[int, str, str]:
    """One command of the release's command line, run in the running container over the profile: (exit status,
    stdout, stderr). A command that fails prints its message and exits 1."""
    return ssh(["docker", "exec", "-i", name or f"{r.key}-app", *r.node, "--profile", "/profile", *args],
               stdin=stdin if stdin is not None else "", timeout=timeout, check=False)


# ── the stack ───────────────────────────────────────────────────────────────────────────────────────────────────
def up_script(r: Release) -> str:
    return f"""
set -euo pipefail
S={r.secrets}
mkdir -p "$S"; chmod 700 "$S"
rand() {{ head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }}
for f in pg_password owner_password; do [ -s "$S/$f" ] || {{ (umask 077; rand 40 > "$S/$f"); }}; done
{pg_clock.volume_script(r.key)}docker container inspect {r.key}-db >/dev/null 2>&1 || docker run -d --name {r.key}-db \\
  -e POSTGRES_PASSWORD="$(cat "$S/pg_password")" -p 127.0.0.1:{r.db_port}:5432 {pg_clock.flags(r.key)} \\
  {pg_clock.image('postgres16')} -c max_prepared_transactions=50 -c timezone=UTC >/dev/null
timeout 120 bash -c 'until docker exec {r.key}-db pg_isready -q -U postgres; do sleep 1; done'
sleep 1
{pg_clock.set_script(r.key, None)}docker exec -i {r.key}-db psql -U postgres -v ON_ERROR_STOP=1 -q <<SQL
DO \\$o\\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} LOGIN PASSWORD '$(cat "$S/owner_password")'; END IF; END \\$o\\$;
SQL
# The blank profile: the release's own command makes the database and runs its migrations (and, for v1.4.10, makes the
# Data API token); v1.4.10 also gets its API port. It is kept: every profile is made from it.
if [ ! -s "$S/blank/database.sqlite" ]; then
  rm -rf "$S/blank"; mkdir -p "$S/blank"
  blank() {{ docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e TZ={TIME_ZONE} -v "$S/blank":/profile {r.image} \\
    {" ".join(r.node)} --profile /profile "$@" </dev/null; }}
  blank config >/dev/null
{f'  blank config api.port {API_PORT} >/dev/null' if r.rest else ''}
  rm -rf "$S/blank/log"* "$S/blank/resources" "$S/blank/tmp" "$S/blank/clipper-pid.txt"
fi
"""


def up(r: Release) -> None:
    build(r)
    build_db()
    print(ssh(["bash", "-s"], stdin=up_script(r), timeout=1800).strip())
    loaded = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-tAc",
                  f"SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '{DATABASE}'"]).strip()
    if loaded != LOADED:
        psql = ["docker", "exec", "-i", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"]
        ssh([*psql, "-c", f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)", "-c",
             f"CREATE DATABASE {DATABASE} OWNER {OWNER}"])
        sql = run_mirror(r, "ddl", "--sqlite", f"{blank_dir(r)}/database.sqlite", "--owner", OWNER)
        ssh([*psql, "-d", DATABASE], stdin=sql)
        print("the blank profile's rows:", pull(r, DATABASE, blank_dir(r)))
        ssh([*psql, "-c", f"COMMENT ON DATABASE {DATABASE} IS '{LOADED}'"])
    print(f"up: PostgreSQL on 127.0.0.1:{r.db_port}, Joplin {r.tag}" + (f" on {r.base_url}" if r.rest else " (no server)"))


def check(r: Release) -> None:
    n = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tAc",
             "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"]).strip()
    print(f"the mirror has {n} tables")
    serve(r, DATABASE)
    try:
        if r.rest:
            print("ping:", ssh(f"curl -s {r.base_url}/ping").strip())
        code, out, err = cli(r, ["version"])
        print(f"joplin version (exit {code}):", (out or err).strip())
    finally:
        stop(r)


def snapshot(r: Release, name: str) -> None:
    """A copy of the baseline database `joplin` (the blank profile's rows), for a twin run's template. The mirror
    holds no connection between calls, so the copy needs no stop."""
    ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q", "-c",
         f"CREATE DATABASE {name} TEMPLATE {DATABASE} OWNER {OWNER}"])
    print(f"snapshot {name} of {DATABASE}")


def header(r: Release) -> str:
    return f"""-- Joplin {r.tag}: the PostgreSQL mirror of the profile's SQLite tables (mirror.py, joplin_env.py), no rows, owned by
-- the app's database role {OWNER}. The release's SQLite schema was read from the blank profile the release's own
-- command makes (PRAGMA table_info), so the columns are the app's. Made by apps/joplin/{r.tag}/pg_env.py dump; rebuild
-- with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port runs it in each new database before
-- pg.emit(create=False): rule_checker.py --setup <this file> --base public.
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} NOLOGIN; END IF; END $owner$;
"""


def dump(r: Release) -> None:
    sql = header(r) + run_mirror(r, "ddl", "--sqlite", f"{blank_dir(r)}/database.sqlite", "--owner", OWNER)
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
    out = run_mirror(r, "columns", "--sqlite", f"{blank_dir(r)}/database.sqlite")
    cols = json.loads(out)
    target = HERE / r.tag / "db_columns.json"
    target.write_text(json.dumps(cols, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {target.relative_to(HERE)}: {len(cols)} tables")


def down(r: Release) -> None:
    script = f"""
docker rm -f {r.key}-app {r.key}-db >/dev/null 2>&1 || true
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
    if len(argv) in (3, 4) and argv[1] == "firststart" and argv[2].replace("_", "").isalnum():
        print(first_start(r, argv[2], dt.datetime.fromisoformat(argv[3]) if len(argv) == 4 else None))
        return 0
    if len(argv) in (3, 4) and argv[1] == "serve" and argv[2].replace("_", "").isalnum():
        serve(r, argv[2], dt.datetime.fromisoformat(argv[3]) if len(argv) == 4 else None)
        return 0
    print(__doc__)
    return 2
