"""Immich on PostgreSQL 16, on casablanca: the app's own database and API that a port of release v1.105.1 or
v1.6.0_10-dev needs. It is each release's deploy.env (the folder's pg_env.py runs it for that release, as deploy.py
runs "a script beside app.json"): step 2 builds its examples' databases from the app's tables (`rule_checker.py --setup
pg_setup.sql --base public`), and step 4's twin copies (../../runtime_tester.py) change one copy through this API
(adapter.py) and the other through our agent interface.

    python3 -I <release>/pg_env.py up        build the release's two images when they are not there, start Redis,
                                             PostgreSQL 16 and the app over it (the app makes its tables with its own
                                             migrations when it starts), then sign the person up through the app's
                                             own API and keep the API's credential (client.py)
    python3 -I <release>/pg_env.py check     one API request with the credential and the database's table count
    python3 -I <release>/pg_env.py dump      write <release>/pg_setup.sql: the migrated database's schema, no rows,
                                             owned by the app's database role, then check it builds in a new database
    python3 -I <release>/pg_env.py columns   write <release>/db_columns.json, {table: [columns]}, for step 1's fix check
    python3 -I <release>/pg_env.py snapshot NAME   copy the served database (the person and the credential included)
                                             to NAME while the app is stopped: a twin run's template
    python3 -I <release>/pg_env.py serve DB [NOW]  start the app again over database DB (a twin run's copy); with NOW
                                             (ISO 8601 with its offset) the app's clock and the database's stand still
                                             at that moment
    python3 -I <release>/pg_env.py down      remove the containers, their volumes, their network and the secrets
                                             (not ML_CACHE, the downloaded model)
    python3 -I <release>/pg_env.py scratch PORT   a throwaway server of the release's database image on 127.0.0.1:PORT,
                                             with trust login, for step 2 (rule_checker.py --dsn); scratch-down PORT
                                             removes it

The releases. Immich v1.105.1 (2024-05-14) runs the release's own image (ghcr.io/immich-app/immich-server:v1.105.1),
started as its docker-compose.yml starts the API (`start.sh immich`); its REST API is at /api and takes the person's
API key as x-api-key. v1.6.0_10-dev (2022-04-05) runs the image its author published on Docker Hub
(altran1502/immich-server:v1.6.0_10-dev): a NestJS server with no /api prefix, whose only users' routes are sign-up,
login, assets and device info, and which takes a JWT as "Authorization: Bearer". The release's entrypoint compiles the
TypeScript at every start (`npm run build && npm run start:prod`); its image here compiles it once when it is built,
which gives the same dist and lets a twin run restart the app in seconds. Why each image is as it is:
images/<release>/Dockerfile.app and Dockerfile.db.

What runs where. Everything is on casablanca and listens on 127.0.0.1 only. Each release has its own PostgreSQL 16
(container <key>-db, superuser postgres, `max_prepared_transactions` on for a COMMIT that waits for a device; the
port is app.json's deploy.cluster.port), its own Redis (<key>-redis, the queue the app's background jobs go through)
and its own app (<key>-app on APP_PORT), joined by the network <key>-net, so the two releases can be up at the same
time. v1.6.0_10-dev's code names its database and Redis hosts immich_postgres and immich_redis, so the containers
carry those names as aliases on that release's network. The app connects as the database role immich_owner, which
owns the database and its tables (app.json's deploy.owner: the role pg.emit(create=False) gets as `owner`, as the app's
own writes are made as it). v1.105.1's database is the pgvecto.rs build for PostgreSQL 16 that its compose file's
pg14 image comes from (vectors 0.2.0, loaded with shared_preload_libraries); the extensions the app's migrations ask
for are made by the superuser first (`vectors` needs it), so the migrations find them. v1.105.1's job worker runs
inside the app (INTERNAL_MICROSERVICES=true, the release's own switch for one container); its media and
machine-learning queues (PAUSED_QUEUES) are paused at every start, so a write's jobs that change rows (deletions,
clean-ups) run and the ones that compute media wait in Redis. v1.6.0_10-dev runs its thumbnail and metadata jobs
inside the server.

v1.105.1 also runs the release's machine-learning service (<key>-ml, ML_IMAGE), on <key>-net only, with no port on
the host: it answers at http://immich-machine-learning:3003, the release's default machineLearning.url. The port's
SQL function immich_encode_text calls it from inside the database, to turn a smart search's text into its CLIP
embedding at request time; that is what PL/Python (plpython3u, in the database image and made with the other
extensions) is for, and the app itself never uses it. The service listens on IPv4 (MACHINE_LEARNING_HOST=0.0.0.0:
its default, [::], cannot bind on a network without IPv6) and loads its model from the volume ML_CACHE, read-only
(ml_cache prepares it). In this release's own environment the original app runs with machine learning on, the
release's default (app_env), and its machine-learning queues paused, so no write calls the service; another
environment made from this one (experiment 1's pools) sets that flag itself.

Time. Both releases run in UTC: the images set no zone and the containers get TZ=UTC (the compose files mount the
host's /etc/localtime instead, which would make the zone the host's). The state spec of a port states it (its time
zone line). Immich stamps most times in the database, not in Node: TypeORM's CreateDateColumn and UpdateDateColumn are
the database's now(); the rest are node's new Date(). So `serve DB NOW` stops both clocks: libfaketime (built without
its shared memory, which breaks when the database's entrypoint changes user) is preloaded in the app (through
/etc/ld.so.preload in this release's own environment, since v1.105.1's start.sh replaces LD_PRELOAD: preload_mount)
and in the database, and both read the moment from
the file `now` in the volume <key>-clock, which `serve` writes before it starts the app (a missing file is the real
clock: `up` runs with it). The moment is written as UTC wall time. A database connection reads the file again after
at most a second, so `serve` waits that second before it starts the app.

Data. The tables come from the app's own migrations, run when the app starts. There are no fixtures. The person is
user@example.invalid, made through the app's own API (client.py): on v1.105.1 the person signs up as the admin, the
first account, so the writes that only an admin may make (libraries, jobs, users, settings) are reachable as the person
(the release has one admin at most), and then makes a second, ordinary user (other@example.invalid) for the writes
that share with someone; on v1.6.0_10-dev, which has no admin,
the person signs up. Right after the person is made, and before any row refers to the person, their id is set to
PERSON_ID: the id is random otherwise, and app.json's deploy.users names the person by id. v1.105.1's credential is an
API key the person makes (stored hashed in api_keys, so every copy a twin run makes keeps it valid); v1.6.0_10-dev's is
the JWT its login signs with JWT_SECRET (valid 36,500 days, kept with the secrets).

Secrets. The superuser's and the app role's passwords, the JWT secret, the person's and the other user's passwords
and the credential are drawn at `up` and kept on casablanca in ~/.cache/immich-<release> (mode 700, files 600); nothing secret
is written to this repository. The superuser's password is the folder's pg_password (app.json's
deploy.cluster.password_file).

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
HOST = "casablanca"
ON_HOST = socket.gethostname() == HOST  # running on casablanca: commands run here, without ssh
BUILD = "/data/users/hyunwoojung/work/app-builder/build"  # build contexts, made again for each build
TIME_ZONE = "UTC"
DATABASE, OWNER = "immich", "immich_owner"
PERSON_EMAIL, OTHER_EMAIL = "user@example.invalid", "other@example.invalid"  # v1.105.1: the admin, and a user
PERSON_ID = "00000000-0000-4000-8000-000000000002"  # a v4-shaped uuid, as the app's id checks want one
LOADED = "immich_env: the migrations of the release ran"  # the database's comment once up has made it (no quotes)
FAKETIME = ("https://github.com/wolfcw/libfaketime/archive/refs/tags/v0.9.10.tar.gz",
            "729ad33b9c750a50d9c68e97b90499680a74afd1568d859c574c0fe56fe7947f")
CLOCK = "/faketime/now"  # the moment file both containers read (FAKETIME_TIMESTAMP_FILE in their images)
ML_IMAGE = ("ghcr.io/immich-app/immich-machine-learning@sha256:"  # :v1.105.1, the release's compose file's
            "2e2736ba2f2270485c0b6fa33eee66ea0b2279b70b92ea838a015c4d5289c9f0")
ML_CACHE = "immich-env-ml-cache"  # the docker volume with the models the machine-learning service loads (ml_cache)
CLIP_MODEL = "ViT-B-32__openai"  # machineLearning.clip.modelName's default in v1.105.1


@dataclass(frozen=True)
class Release:
    tag: str  # the release folder and app.json's version
    key: str  # the containers', volumes' and network's prefix
    app_port: int  # the app on casablanca's loopback
    inner_port: int  # the port the app listens on in its container
    api: str  # the API's path prefix
    redis_image: str  # the Redis the release's compose file names, pinned
    aliases: bool  # the code names its hosts immich_postgres and immich_redis
    ml_image: str | None = None  # the release's machine-learning service, pinned; None: the release has none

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
    def health(self) -> str:
        """A route the app answers without a login once its migrations ran."""
        return f"{self.api}/server-info/ping"

    def image(self, part: str) -> str:
        """The image of the app or the database: its tag is a hash of what it is built from (this release's image
        folder, which pins each base image by digest, and the libfaketime source), so a change builds a new one."""
        h = hashlib.sha256(f"{part}|{FAKETIME[1]}".encode())
        for f in sorted((HERE / "images" / self.tag).iterdir()):
            h.update(f.name.encode() + f.read_bytes())
        return f"immich-env-{self.key}-{part}:{h.hexdigest()[:12]}"


REDIS_62_ALPINE = "redis@sha256:3f9c6e23ed6bea3b41d0ef709fc164c1a0b7c00d5a21a60e0e9c33ada5496881"  # redis:6.2-alpine
REDIS_62 = "redis@sha256:25e5c748e65892d29c2682a0f42d3b12765f9406cbe8eabe7acdc569f4708542"  # redis:6.2
RELEASES = {"1.105.1": Release("1.105.1", "im1105", 18088, 3001, "/api", REDIS_62_ALPINE, False, ML_IMAGE),
            "1.6.0_10-dev": Release("1.6.0_10-dev", "im160", 18089, 3000, "", REDIS_62, True)}


def release(tag: str) -> Release:
    if tag not in RELEASES:
        raise SystemExit(f"immich_env.py: no release {tag!r} (known: {', '.join(RELEASES)})")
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
        raise SystemExit(f"immich_env.py: {args[-1][:80]!r} failed with exit {done.returncode}")
    return done.stdout


# ── the images ──────────────────────────────────────────────────────────────────────────────────────────────────
def build(r: Release) -> None:
    """The release's app and database images, built on casablanca from this release's images/ folder (each Dockerfile
    names its base image by digest) and the libfaketime source checked by sha256, when they are not there yet."""
    if not ON_HOST:
        raise SystemExit("immich_env.py up builds the release's images from this folder: run it on casablanca")
    for part in ("app", "db"):
        image = r.image(part)
        if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode == 0:
            print(f"image {image} is there")
            continue
        ctx = f"{BUILD}/immich-{r.tag}-{part}-{image.rsplit(':', 1)[1]}"
        script = f"""
set -euo pipefail
C={shlex.quote(ctx)}
rm -rf "$C" && mkdir -p "$C"
cp -r {shlex.quote(str(HERE / 'images' / r.tag))}/. "$C/"
curl -sfL -o "$C/libfaketime-0.9.10.tar.gz" {FAKETIME[0]}
echo "{FAKETIME[1]}  $C/libfaketime-0.9.10.tar.gz" | sha256sum -c --quiet
docker build -q -f "$C/Dockerfile.{part}" -t {image} "$C" >/dev/null
rm -rf "$C"
echo "built {image}"
"""
        print(ssh(["bash", "-s"], stdin=script, timeout=3600).strip())


# ── the containers ──────────────────────────────────────────────────────────────────────────────────────────────
def app_env(r: Release) -> str:
    """The app container's environment, as docker run's -e flags in bash (the secrets read from their files there):
    the database is $1 of the function the flags are used in."""
    common = f'-e DB_USERNAME={OWNER} -e DB_PASSWORD="$(cat "$S/owner_password")" -e DB_DATABASE_NAME="$1" -e TZ={TIME_ZONE}'
    if r.tag == "1.105.1":
        # The twin environment's app runs with machine learning on, the release's default: the variable also sets the
        # default of the machineLearning.enabled setting (server/src/config.ts), which the port takes as true, so a
        # settings write of the full config stored machineLearning.enabled only in an app run with it off (step 4,
        # 2026-11-27, system-config.updateConfig). Its media and machine-learning queues stay paused (pause_media), so
        # no write calls the service. The flag that turns it off stays first: experiment 1's pools rewrite it.
        twin = " -e IMMICH_MACHINE_LEARNING_ENABLED=true" if own_environment(r) else ""
        return (f'{common} -e DB_HOSTNAME={r.key}-db -e DB_PORT=5432 -e REDIS_HOSTNAME={r.key}-redis '
                f'-e IMMICH_MACHINE_LEARNING_ENABLED=false -e INTERNAL_MICROSERVICES=true{twin}')
    # UPLOAD_LOCATION only passes the config's validation (the compose file uses it for the host's folder); the code
    # stores uploads in ./upload, the volume mounted below
    return (f'{common} -e JWT_SECRET="$(cat "$S/jwt_secret")" -e ENABLE_MAPBOX=false -e MAPBOX_KEY=x '
            f'-e NODE_ENV=production -e UPLOAD_LOCATION=/usr/src/app/upload')


def own_environment(r: Release) -> bool:
    """Whether `r` is v1.105.1's own environment (key im1105: steps 1-4 of its port), not another environment made
    from it under its own key (experiment 1's pools), whose app the fixes below leave as it was."""
    return r.tag == "1.105.1" and r.key == RELEASES["1.105.1"].key


LIBFAKETIME = "/usr/local/lib/faketime/libfaketime.so.1"  # where the release's images keep it (Dockerfile.app, .db)


def preload_file(r: Release) -> str:
    """run_app's line that writes the file the app's /etc/ld.so.preload is mounted from (preload_mount)."""
    if not own_environment(r):
        return ""
    return (f'\n  printf "%s\\n" {LIBFAKETIME} > "$S/ld.so.preload" && chmod 644 "$S/ld.so.preload"')


def preload_mount(r: Release) -> str:
    """libfaketime for every process of v1.105.1's app, through /etc/ld.so.preload. The image sets LD_PRELOAD to it,
    but the release's start.sh exports LD_PRELOAD as mimalloc, so node ran with the real clock: the times the app
    stamps in node (new Date(): an album's or a memory's updatedAt when its assets change, a deleted user's
    deletedAt) were the wall clock in a twin run while the database's stood still (step 4, 2026-11-27). The loader
    reads /etc/ld.so.preload whatever LD_PRELOAD holds."""
    return ' -v "$S/ld.so.preload":/etc/ld.so.preload:ro' if own_environment(r) else ""


def app_command(r: Release) -> str:
    return "start.sh immich" if r.tag == "1.105.1" else ""


# v1.105.1's job queues that make files or app-computed data (thumbnails, EXIF read from the file, video encoding,
# the machine-learning jobs, file moves): paused, so a twin run compares what a write changes, not what the media
# pipeline computes. The experiment loads app-computed results as rows the app wrote (dataact REQUIREMENTS.md §평가,
# the first line). The other queues (backgroundTask: deletions and clean-ups; library; sidecar; search;
# notifications) run, so a write whose rows change in a job (emptying the trash, deleting a user) ends as in the app.
PAUSED_QUEUES = ("thumbnailGeneration", "metadataExtraction", "videoConversion", "faceDetection", "facialRecognition",
                 "smartSearch", "storageTemplateMigration", "migration")


def functions(r: Release) -> str:
    """Bash functions every script below uses: set_clock [MOMENT] writes (or, empty, removes) the moment file both
    containers read; run_app DB [MOMENT] sets the clock, then starts the app over DB and waits until it answers;
    pause_media pauses v1.105.1's PAUSED_QUEUES through the API with the person's API key, the admin's (a queue's
    pause lives in Redis, so it is done at every start, and an up whose person is not made yet has nothing to
    pause). The app's own start pauses metadataExtraction and resumes it (MetadataService.init, while it loads the
    reverse geocoder), as the last step before it logs "Immich Microservices is listening"; a pause made before that
    line is undone, as an upload's extraction running in a twin run showed (2026-11-27). So pause_media waits for that
    line of the container's current start, pauses, and checks each queue's paused flag in Redis, pausing again until
    all hold, and fails when they do not."""
    if r.tag == "1.105.1":
        pause = f"""
pause_media() {{
  [ -s "$S/api_key" ] || return 0
  local since i q missing
  since=$(docker inspect -f '{{{{.State.StartedAt}}}}' {r.key}-app)
  timeout 900 bash -c "until docker logs --since '$since' {r.key}-app 2>&1 | grep -q 'Immich Microservices is listening'; \\
do sleep 1; done" || true
  missing="{' '.join(PAUSED_QUEUES)}"
  for i in 1 2 3 4 5; do
    for q in $missing; do
      curl -sf -o /dev/null -X PUT -H "x-api-key: $(cat "$S/api_key")" -H 'Content-Type: application/json' \\
        -d '{{"command":"pause","force":false}}' {r.base_url}{r.api}/jobs/$q
    done
    sleep 1
    missing=""
    for q in {' '.join(PAUSED_QUEUES)}; do
      [ "$(docker exec {r.key}-redis redis-cli HGET "immich_bull:$q:meta" paused)" = 1 ] || missing="$missing $q"
    done
    [ -z "$missing" ] && return 0
  done
  echo "pause_media: the queues$missing are not paused" >&2
  return 1
}}"""
    else:
        pause = "\npause_media() { return 0; }"
    return f"""
S={r.secrets}{pause}
set_clock() {{
  if [ -n "${{1:-}}" ]; then
    docker exec {r.key}-db sh -c "printf '%s\\n' '$1' > {CLOCK}"
  else
    docker exec {r.key}-db rm -f {CLOCK}
  fi
  sleep 1.2  # a connection reads the file again after at most a second (FAKETIME_CACHE_DURATION)
}}
run_app() {{
  set_clock "${{2:-}}"
  docker rm -f {r.key}-app >/dev/null 2>&1 || true{preload_file(r)}
  docker run -d --name {r.key}-app --network {r.key}-net -p 127.0.0.1:{r.app_port}:{r.inner_port} \\
    -v {r.key}-clock:/faketime:ro -v {r.key}-upload:/usr/src/app/upload{preload_mount(r)} {app_env(r)} \\
    {r.image('app')} {app_command(r)} >/dev/null
  timeout 600 bash -c 'until curl -sf -o /dev/null {r.base_url}{r.health}; do sleep 1; done'
  pause_media
}}
"""


def db_flags(r: Release) -> str:
    """The database server's settings: the prepared transactions a COMMIT that waits for a device needs, and for
    v1.105.1 what its compose file starts PostgreSQL with for pgvecto.rs (the library loaded at start, its schema on
    the search path). The predicate locks of the port's serializable transactions get room for many concurrent
    statements over Immich's large tables: with the default 64 a transaction, statements that read some 37,000 assets
    and faces in several databases of the server at once fail with "out of shared memory" (the check SELECTs' 16
    writers, 2026-11-28), a failure of the server, not of the statement."""
    flags = "-c max_prepared_transactions=50 -c max_pred_locks_per_transaction=1024"
    if r.tag == "1.105.1":
        flags += " -c shared_preload_libraries=vectors.so -c 'search_path=\"$user\", public, vectors'"
    return flags


def extensions_sql(r: Release) -> str:
    """The extensions the release's migrations make, made first by the superuser: pgvecto.rs's `vectors` may only be
    made by a superuser, and the app connects as its owner role; the others are trusted, but are made here too so the
    database is the same whichever path made them. The release's compose file connects the app as the superuser, so
    the app also reads pgvecto.rs's own views (vectors.pg_vector_index_stat, an index's state) at start: the owner
    role is given that. v1.105.1's database also gets PL/Python (plpython3u), which no migration asks for: the port's
    SQL function immich_encode_text is written in it, to call the machine-learning service. Copies of the database
    (twin runs, deploy.py's template) and pg_setup.sql (dump) carry it from here; it is an untrusted language, so only
    the superuser makes functions in it."""
    if r.tag != "1.105.1":
        return 'CREATE EXTENSION IF NOT EXISTS "uuid-ossp";'
    return ('CREATE EXTENSION IF NOT EXISTS vectors; CREATE EXTENSION IF NOT EXISTS "uuid-ossp"; '
            'CREATE EXTENSION IF NOT EXISTS cube; CREATE EXTENSION IF NOT EXISTS earthdistance; '
            'CREATE EXTENSION IF NOT EXISTS pg_trgm; CREATE EXTENSION IF NOT EXISTS unaccent; '
            'CREATE EXTENSION IF NOT EXISTS plpython3u; '
            f'GRANT USAGE ON SCHEMA vectors TO {OWNER}; GRANT SELECT ON ALL TABLES IN SCHEMA vectors TO {OWNER};')


ML_CACHE_PREPARE = r"""
import json, os, sys
from huggingface_hub import snapshot_download
root, model = sys.argv[1:3]
folder = f"{root}/clip/{model}"
if not os.path.exists(f"{folder}/textual/model.onnx"):
    snapshot_download(f"immich-app/{model}", cache_dir=folder, local_dir=folder, local_dir_use_symlinks=False,
                      ignore_patterns=["*.armnn"])
    print(f"ml cache: downloaded {model}")
path = f"{folder}/textual/tokenizer.json"
with open(path, encoding="utf-8") as f:
    tok = json.load(f)
merges = tok["model"]["merges"]
if merges and isinstance(merges[0], list):
    tok["model"]["merges"] = [" ".join(m) for m in merges]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(tok, f, ensure_ascii=False)
    print(f"ml cache: wrote the merges of {path} as strings")
print(f"ml cache: {model} is ready")
"""


def ml_cache(r: Release) -> None:
    """The model the machine-learning service loads, in the volume ML_CACHE: CLIP_MODEL in clip/<model>, downloaded
    when it is missing the way the service downloads it on its first request (app/models/base.py#_download in the
    release's machine-learning code: snapshot_download of immich-app/<model> without *.armnn). Then its
    textual/tokenizer.json is made readable by the image's tokenizers 0.19.1: the file in the model's repository is now
    written by a newer tokenizers, which writes each merge as a pair ["a", "b"], while 0.19.1 reads a merge only as the
    string "a b", so the service cannot load the text model until the merges are rewritten (fixed by hand first on
    2026-11-27; this does the same). The service mounts the volume read-only, so nothing it does changes the model."""
    if not r.ml_image:
        return
    script = (f"docker volume inspect {ML_CACHE} >/dev/null 2>&1 || docker volume create {ML_CACHE} >/dev/null; "
              f"docker run --rm -i -v {ML_CACHE}:/cache --entrypoint python3 {r.ml_image} - /cache {CLIP_MODEL}")
    print(ssh(["bash", "-c", script], stdin=ML_CACHE_PREPARE, timeout=3600).strip())


def ml_container(r: Release) -> str:
    """The bash line that starts the machine-learning service when it is not running: on the release's network
    only, under the host name the release's default machineLearning.url names, listening on IPv4, the model read-only.
    The CLIP model is loaded when the service starts and never unloaded (MACHINE_LEARNING_PRELOAD__CLIP,
    MACHINE_LEARNING_MODEL_TTL=0), as experiment 1's pools run it: by default the service unloads a model after 300 s
    without a request and restarts its worker, and the next request then waits for a fresh worker to load the model,
    longer than immich_encode_text's 60-second wait (step 2, 2026-11-27: its examples failed on that timeout)."""
    if not r.ml_image:
        return ""
    return (f"docker container inspect {r.key}-ml >/dev/null 2>&1 || docker run -d --name {r.key}-ml "
            f"--network {r.key}-net --network-alias immich-machine-learning \\\n"
            f"  -e MACHINE_LEARNING_HOST=0.0.0.0 -e MACHINE_LEARNING_MODEL_TTL=0 "
            f"-e MACHINE_LEARNING_PRELOAD__CLIP={CLIP_MODEL} -v {ML_CACHE}:/cache:ro {r.ml_image} >/dev/null")


def up_script(r: Release) -> str:
    db_alias = "--network-alias immich_postgres" if r.aliases else ""
    redis_alias = "--network-alias immich_redis" if r.aliases else ""
    return f"""
set -euo pipefail
{functions(r)}
mkdir -p "$S"; chmod 700 "$S"
rand() {{ head -c 64 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }}
for f in pg_password owner_password jwt_secret; do [ -s "$S/$f" ] || {{ (umask 077; rand 40 > "$S/$f"); }}; done
docker network inspect {r.key}-net >/dev/null 2>&1 || docker network create {r.key}-net >/dev/null
for v in clock upload; do docker volume inspect {r.key}-$v >/dev/null 2>&1 || docker volume create {r.key}-$v >/dev/null; done
docker container inspect {r.key}-redis >/dev/null 2>&1 || docker run -d --name {r.key}-redis --network {r.key}-net \\
  {redis_alias} {r.redis_image} >/dev/null
{ml_container(r)}
docker container inspect {r.key}-db >/dev/null 2>&1 || docker run -d --name {r.key}-db --network {r.key}-net {db_alias} \\
  -e POSTGRES_PASSWORD="$(cat "$S/pg_password")" -p 127.0.0.1:{r.db_port}:5432 -v {r.key}-clock:/faketime \\
  {r.image('db')} postgres {db_flags(r)} >/dev/null
timeout 120 bash -c 'until docker exec {r.key}-db pg_isready -q -U postgres; do sleep 1; done'
sleep 1
docker exec {r.key}-db rm -f {CLOCK}
docker exec -i {r.key}-db psql -U postgres -v ON_ERROR_STOP=1 -q <<SQL
DO \\$o\\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} LOGIN PASSWORD '$(cat "$S/owner_password")'; END IF; END \\$o\\$;
SQL
# The database is made again unless an earlier up finished it: its comment says so only after the migrations ran
loaded=$(docker exec {r.key}-db psql -U postgres -tAc \\
  "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = '{DATABASE}'")
if [ "$loaded" != "{LOADED}" ]; then
  docker rm -f {r.key}-app >/dev/null 2>&1 || true
  docker exec {r.key}-db psql -U postgres -q -c "DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)" \\
    -c "CREATE DATABASE {DATABASE} OWNER {OWNER}"
  docker exec {r.key}-db psql -U postgres -d {DATABASE} -v ON_ERROR_STOP=1 -q -c '{extensions_sql(r)}'
  run_app {DATABASE}
  docker exec {r.key}-db psql -U postgres -q -c "COMMENT ON DATABASE {DATABASE} IS '{LOADED}'"
fi
docker container inspect {r.key}-app >/dev/null 2>&1 || run_app {DATABASE}
echo "up: PostgreSQL on 127.0.0.1:{r.db_port}, Immich {r.tag} on {r.base_url}"
"""


def has_person(r: Release) -> bool:
    out = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tAc",
               f"SELECT count(*) FROM users WHERE id = '{PERSON_ID}'"]).strip()
    return out == "1"


def wait_geodata(r: Release, db: str = DATABASE, timeout: float = 900.0) -> None:
    """v1.105.1's worker imports the reverse-geocoding places (about 200,000 rows of geodata_places, from files in
    the image) into a database whose system_metadata lacks the import's date, at every start. Waiting for it in the
    served database before any template is taken means every copy has the places already and the worker skips the
    import there, so a twin run's case does not see it as a change."""
    if r.tag != "1.105.1":
        return
    import time  # noqa: PLC0415
    deadline = time.monotonic() + timeout
    while True:
        done = ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", db, "-tAc",
                    "SELECT count(*) FROM system_metadata WHERE key = 'reverse-geocoding-state'"]).strip()
        if done == "1":
            return
        if time.monotonic() > deadline:
            raise SystemExit(f"immich_env: the geodata import of {db} did not finish in {timeout:.0f} s")
        time.sleep(3)


def up(r: Release) -> None:
    build(r)
    ml_cache(r)
    print(ssh(["bash", "-s"], stdin=up_script(r)).strip())
    if not has_person(r):
        client = (HERE / "client.py").read_text(encoding="utf-8")
        print(ssh(["python3", "-", r.tag, r.base_url, r.secrets, f"{r.key}-db", PERSON_ID], stdin=client).strip())
    wait_geodata(r)
    no_version_check(r)
    seed(r)
    check(r)


def no_version_check(r: Release) -> None:
    """v1.105.1 asks GitHub's API for the newest release at every start (server-info.service.ts#handleVersionCheck),
    and a twin run starts the app again for each case, which would spend the GitHub quota of casablanca's address,
    which other users share. The served database gets the setting the app's settings page writes to turn the check
    off (newVersionCheck.enabled false, a row of system_config), before the photos' start serves it again."""
    if r.tag != "1.105.1":
        return
    ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-v", "ON_ERROR_STOP=1", "-q",
         "-c", "INSERT INTO system_config (key, value) VALUES ('newVersionCheck.enabled', 'false') "
               "ON CONFLICT (key) DO NOTHING"])


# The photos v1.105.1's two users start with (seed): (whose, label, when it was taken). A port of v1.105.1 leaves
# uploading out of its scope (the file is on the user's device), so a twin case cannot make a photo the way the app's
# API does; the cases' photos are these, in the start state both copies are made from.
SEED = [("person", "seed-beach", "2024-07-14T09:30:00.000Z"), ("person", "seed-birthday", "2024-11-02T18:05:00.000Z"),
        ("person", "seed-mountain", "2025-02-20T07:45:00.000Z"), ("person", "seed-dog", "2025-06-08T16:20:00.000Z"),
        ("person", "seed-city", "2025-12-24T21:10:00.000Z"), ("person", "seed-garden", "2026-05-03T11:00:00.000Z"),
        ("other", "seed-lake", "2025-08-17T10:15:00.000Z"), ("other", "seed-concert", "2026-03-28T20:40:00.000Z")]


def seed(r: Release) -> None:
    """v1.105.1's start photos (SEED), uploaded through the app's own API by the person (with the person's key) and by
    the other user (with a key of their own, made at a login), when the database has no asset yet; then the app's jobs
    of the running queues are waited for (the media queues stay paused, so the photos have no thumbnails or EXIF).
    A template taken before (deploy.py's, app.json's deploy.template) is older than the photos: drop it to remake it."""
    if r.tag != "1.105.1":
        return
    if ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", DATABASE, "-tAc",
            "SELECT count(*) FROM assets"]).strip() != "0":
        return
    import json  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415
    import adapter  # noqa: PLC0415 - it imports this module
    serve(r, DATABASE)  # the app may still serve a copy an earlier run made and dropped (step 1's writes check)
    person = adapter.ImmichAPI(r.tag, env=r)
    person.credential = ssh(f"cat {r.secrets}/api_key").strip()
    other = adapter.ImmichAPI(r.tag, env=r)
    login = json.dumps({"email": OTHER_EMAIL, "password": ssh(f"cat {r.secrets}/other_password").strip()}).encode()
    req = urllib.request.Request(r.base_url + f"{r.api}/auth/login", data=login, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        token = json.load(resp)["accessToken"]
    req = urllib.request.Request(r.base_url + f"{r.api}/api-key", data=b'{"name": "seed"}', method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        other.credential = json.load(resp)["secret"]
    for whose, label, taken in SEED:
        api = person if whose == "person" else other
        api.call(f"POST {r.api}/asset/upload", {"assetData": {"$jpeg": label}, "deviceAssetId": label,
                                                "deviceId": "seed", "fileCreatedAt": taken, "fileModifiedAt": taken})
    person.settle()
    print(f"seed: {sum(w == 'person' for w, _, _ in SEED)} photos of the person and "
          f"{sum(w == 'other' for w, _, _ in SEED)} of {OTHER_EMAIL}")


CHECK_API = """
import json, os, sys, urllib.request
release, base, secrets = sys.argv[1:4]
secrets = os.path.expanduser(secrets)
if release == "1.105.1":
    key = open(os.path.join(secrets, "api_key")).read().strip()
    req = urllib.request.Request(base + "/api/user/me", headers={"x-api-key": key, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        print("api: the key is the person's,", json.load(r)["id"])
else:
    token = open(os.path.join(secrets, "token")).read().strip()
    req = urllib.request.Request(base + "/auth/validateToken", data=b"", method="POST",
                                 headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=60) as r:
        print("api: the token validates:", r.read().decode()[:200])
"""


def check(r: Release) -> None:
    print(ssh(["python3", "-", r.tag, r.base_url, r.secrets], stdin=CHECK_API).strip())
    script = f"""
set -euo pipefail
docker exec {r.key}-db psql -U postgres -d {DATABASE} -tAc \\
  "SELECT 'tables in public: ' || count(*) FROM pg_tables WHERE schemaname = 'public'"
docker exec {r.key}-db psql -U postgres -d {DATABASE} -tAc \\
  "SELECT 'users: ' || string_agg(id || ' ' || email, ', ' ORDER BY email) FROM users"
"""
    print(ssh(["bash", "-s"], stdin=script).strip())


def moment_text(now: dt.datetime) -> str:
    """`now` as libfaketime reads a moment that stands still: the wall time in the containers' zone, UTC."""
    if now.tzinfo is None:
        raise SystemExit("immich_env.py serve: the moment needs its offset")
    return now.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def serve(r: Release, db: str, now: dt.datetime | None = None) -> None:
    """Start the app again over database `db` of the server (a twin run's copy); the credential keeps working, as
    it is a row of every copy (v1.105.1) or a signed token (v1.6.0_10-dev). With `now`, the app's clock and the
    database's stand still at that moment; without it both run with the real clock."""
    moment = moment_text(now) if now is not None else ""
    script = f"set -euo pipefail\n{functions(r)}\nrun_app {shlex.quote(db)} {shlex.quote(moment)}\n"
    ssh(["bash", "-s"], stdin=script)
    print(f"serving {db}" + (f" with the clock at {moment} {TIME_ZONE}" if moment else ""))


def snapshot(r: Release, name: str) -> None:
    """A copy of the served database as it is now, for a twin run's template: made while the app is stopped, as
    PostgreSQL copies only a database nobody is connected to; the app is started again afterwards. On v1.105.1 the
    worker's geodata import is waited for first (wait_geodata)."""
    wait_geodata(r)
    ssh(f"docker stop {r.key}-app >/dev/null")
    try:
        ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q", "-c",
             f"CREATE DATABASE {name} TEMPLATE {DATABASE}"])
    finally:
        ssh(f"docker start {r.key}-app >/dev/null && timeout 600 bash -c 'until curl -sf -o /dev/null "
            f"{r.base_url}{r.health}; do sleep 1; done'")
    print(f"snapshot {name} of {DATABASE}")


def header(r: Release) -> str:
    extra = ""
    if r.tag == "1.105.1":
        extra = ("-- It needs pgvecto.rs (the `vectors` extension, preloaded with shared_preload_libraries=vectors.so) and\n"
                 "-- PL/Python (plpython3u, for the port's immich_encode_text): a server built from plain postgres:16\n"
                 "-- refuses its CREATE EXTENSION vectors; the release's database image has both.\n")
    return f"""-- Immich {r.tag} on PostgreSQL 16: the tables its own migrations make, with no rows (pg_dump --schema-only of the
-- database immich_env.py up makes), owned by the app's database role {OWNER}.
-- Made by apps/immich/{r.tag}/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port
-- runs it in each new database before pg.emit(create=False): rule_checker.py --setup <this file> --base public.
{extra}-- pg_dump's psql-only lines (\\restrict, \\unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN
  CREATE ROLE {OWNER} NOLOGIN; END IF; END $owner$;
"""


VECTORS_GRANTS = f"GRANT USAGE ON SCHEMA vectors TO {OWNER};\nGRANT SELECT ON ALL TABLES IN SCHEMA vectors TO {OWNER};"


def dump(r: Release) -> None:
    text = ssh(f"docker exec {r.key}-db pg_dump -U postgres -d {DATABASE} --schema-only --no-privileges")
    body = "\n".join(line for line in text.splitlines() if not line.startswith("\\"))
    if r.tag == "1.105.1":
        # --no-privileges leaves out the grants up gives the owner role on pgvecto.rs's schema; CREATE INDEX runs the
        # vector index's operator class as the table's owner, so it fails without them (extensions_sql)
        made = "CREATE EXTENSION IF NOT EXISTS vectors WITH SCHEMA vectors;"
        if made not in body:
            raise SystemExit(f"immich_env.py dump: the dump has no {made!r} to put the owner's grants after")
        body = body.replace(made, f"{made}\n\n-- the owner role's grants that up gives (immich_env.extensions_sql)\n"
                                  f"{VECTORS_GRANTS}", 1)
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
docker rm -f -v {r.key}-app {r.key}-db {r.key}-redis {r.key}-ml >/dev/null 2>&1 || true
docker volume rm {r.key}-clock {r.key}-upload >/dev/null 2>&1 || true
docker network rm {r.key}-net >/dev/null 2>&1 || true
rm -rf {r.secrets}
echo down
"""
    print(ssh(["bash", "-s"], stdin=script).strip())


def scratch_name(r: Release, port: int) -> str:
    return f"{r.key}-scratch-{port}"


def scratch(r: Release, port: int) -> None:
    """A throwaway database server for step 2's examples (rule_checker.py --dsn): the release's database image with its
    settings (db_flags), on the release's network, so the port's immich_encode_text reaches the machine-learning
    service, and on casablanca's 127.0.0.1:PORT with trust login, like rule_checker's own throwaway postgres:16
    (rule_checker logs in as each user role it makes, and those have no password). Its clock is the real one, and
    nothing in it outlives scratch-down PORT."""
    name = scratch_name(r, port)
    script = f"""
set -euo pipefail
docker run -d --rm --name {name} --network {r.key}-net -e POSTGRES_HOST_AUTH_METHOD=trust \\
  -p 127.0.0.1:{port}:5432 {r.image('db')} postgres {db_flags(r)} >/dev/null
timeout 120 bash -c 'until docker exec {name} pg_isready -q -h 127.0.0.1 -U postgres; do sleep 0.5; done'
echo "scratch: postgresql://postgres@127.0.0.1:{port}/postgres ({name})"
"""
    print(ssh(["bash", "-s"], stdin=script).strip())


def scratch_down(r: Release, port: int) -> None:
    print(ssh(f"docker stop {scratch_name(r, port)} >/dev/null && echo 'scratch: removed {scratch_name(r, port)}'"
              ).strip())


def main(tag: str, argv: list[str]) -> int:
    r = release(tag)
    plain = {"up": up, "check": check, "dump": dump, "columns": columns, "down": down}
    if len(argv) == 2 and argv[1] in plain:
        plain[argv[1]](r)
        return 0
    if len(argv) == 3 and argv[1] in ("scratch", "scratch-down") and argv[2].isdigit():
        (scratch if argv[1] == "scratch" else scratch_down)(r, int(argv[2]))
        return 0
    if len(argv) == 3 and argv[1] == "snapshot" and argv[2].replace("_", "").isalnum():
        snapshot(r, argv[2])
        return 0
    if len(argv) in (3, 4) and argv[1] == "serve" and argv[2].replace("_", "").isalnum():
        serve(r, argv[2], dt.datetime.fromisoformat(argv[3]) if len(argv) == 4 else None)
        return 0
    print(__doc__)
    return 2
