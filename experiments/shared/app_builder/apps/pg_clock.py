"""A PostgreSQL server whose clock can stand still, for the environments of wger and ListenBrainz (wger_env.py,
lb_env.py; Immich's database images carry the same, apps/immich/images/<release>/Dockerfile.db). Experiment 1's API
pool stops the original app's database at the runs' moment, as it stops the app's own clock
(../../../story_success/harness/pools.py): the database stamps rows with its own now() (a column's DEFAULT now(), an
app statement's NOW() or CURRENT_TIMESTAMP), so with only the app's clock stopped a run's rows would carry today's
date (dataact REQUIREMENTS.md §평가; ../README.md §옮기기 lists such columns).

An image here is a pinned base image with libfaketime 0.9.10 added and preloaded. libfaketime reads the moment from
the file `now` in the volume <key>-clock, mounted at /faketime: written, every process of the server reads that moment
and it stands still (at most a second later, FAKETIME_CACHE_DURATION); missing, the clock is the real one, which is
how an environment's `up`, its twin runs and step 3's deployments run it. The monotonic clock is never changed, so
waits and sleeps keep their length. libfaketime is built without its shared memory (FAKE_STATELESS): with it, the
semaphore the entrypoint makes as root cannot be opened by the postgres user. The moment is the wall time in UTC, the
containers' zone. While the clock stands still PostgreSQL's own timers do not run out (deadlock_timeout,
statement_timeout, pg_sleep): nothing of a run waits on one.

    image(base)            the image of BASES[base] ("postgres16", "timescaledb"), its tag a hash of what it is built from
    build_script(base)     the bash that builds it on casablanca when it is not there (a context of its own)
    flags(key)             docker run's flags for <key>-db: the clock volume, mounted
    set_script(key, now)   the bash that writes the moment into <key>-db's clock (None removes it: the real clock)
    moment_text(now)       a moment as the file holds it
"""
from __future__ import annotations

import datetime as dt
import hashlib
import shlex
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAKETIME = ("https://github.com/wolfcw/libfaketime/archive/refs/tags/v0.9.10.tar.gz",
            "729ad33b9c750a50d9c68e97b90499680a74afd1568d859c574c0fe56fe7947f")
BASES = {"postgres16": HERE / "pg_clock" / "postgres16.Dockerfile",
         "timescaledb": HERE / "pg_clock" / "timescaledb.Dockerfile"}
CLOCK = "/faketime/now"  # the moment file every process of the server reads (FAKETIME_TIMESTAMP_FILE)


def image(base: str) -> str:
    h = hashlib.sha256(f"{FAKETIME[1]}|".encode() + BASES[base].read_bytes())
    return f"pg-clock-{base}:{h.hexdigest()[:12]}"


def build_script(base: str, build: str) -> str:
    """Bash that builds image(base) in a context of its own under `build` when docker does not have it."""
    name = image(base)
    ctx = f"{build}/pg-clock-{base}-{name.rsplit(':', 1)[1]}"
    return f"""
if ! docker image inspect {name} >/dev/null 2>&1; then
  C={shlex.quote(ctx)}
  rm -rf "$C" && mkdir -p "$C"
  cp {shlex.quote(str(BASES[base]))} "$C/Dockerfile"
  curl -sfL -o "$C/libfaketime-0.9.10.tar.gz" {FAKETIME[0]}
  echo "{FAKETIME[1]}  $C/libfaketime-0.9.10.tar.gz" | sha256sum -c --quiet
  docker build -q -t {name} "$C" >/dev/null
  rm -rf "$C"
  echo "built {name}"
fi
"""


def flags(key: str) -> str:
    return f"-v {key}-clock:/faketime"


def volume_script(key: str) -> str:
    return f"docker volume inspect {key}-clock >/dev/null 2>&1 || docker volume create {key}-clock >/dev/null\n"


def moment_text(now: dt.datetime) -> str:
    if now.tzinfo is None:
        raise SystemExit("pg_clock.py: the moment needs its offset")
    return now.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def set_script(key: str, now: dt.datetime | None) -> str:
    """Bash that stops <key>-db's clock at `now`, or with None lets it run again, then waits until every process
    reads the file again."""
    if now is None:
        write = f"docker exec {key}-db rm -f {CLOCK}"
    else:
        write = f"docker exec {key}-db sh -c \"printf '%s\\n' '{moment_text(now)}' > {CLOCK}\""
    return f"{write}\nsleep 1.2  # a process reads the file again after at most a second (FAKETIME_CACHE_DURATION)\n"
