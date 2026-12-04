"""The environment of ListenBrainz c2n (the port of ListenBrainz v-2017-07-27 extended with the user stories Figure
2's red line supports at the half-way release; condition 2 of story_success), app.json's deploy.env: the base's original app (../lb_env.py for v-2017-07-27), whose PostgreSQL server holds the app state of an
extension of a port (story_writer.py), and the template the deployment and step 4's copies are made from.

    python3 -I pg_env.py up               the base's environment (lb_env.py up for v-2017-07-27)
    python3 -I pg_env.py snapshot NAME    NAME: a copy of the base's template (made first, as the base's own deploy
                                          makes it, when the server does not have it) with one more person for each
                                          user app.json's deploy.users names after the first, made with the release's
                                          own user function (db/user.py#create)
    python3 -I pg_env.py down             the base's environment down (lb_env.py down), unless another run uses its
                                          server: any database there besides the base's served one and PostgreSQL's
                                          own (a template such as lb_c3_start, a deployment, experiment 1's start
                                          states and grading copies)

Why more people. The base's template holds the one person its port needs (id 1). The stories are also about other
listeners (whom a user follows, who shares a playlist, who loved a track), so step 4's tests need more users, and
story_tester.py tells the test writer that the users deploy.users names exist in the app. A user here is a row of the
release's "user" table, which only signing in makes (Out of scope in the base's state spec): this makes each row as
the release's sign-in does (db/user.py#create: the name and a random token), in the copy only, so the base's own
database and template stay as its port has them. The ids come from the table's sequence, and the snapshot stops when
they are not deploy.users in order.

Why down asks first. The base's server is shared: condition 3 (../c3/) deploys on it, and experiment 1 keeps the start
states and grading copies of conditions 2 and 3 there (ss_listenbrainz_c3_start and the rest). lb_env.py down removes
the server's container, so on 2026-12-04 08:22 a `deploy.py ... down` of this app without --keep-env took them all down
with it (they were restored from the container's data volume). Like wger c3's pg_env.py, down now leaves the
environment up while any other database is on the server, and says which.

Why JIT is off. `up` and `snapshot` turn PostgreSQL's JIT compilation off on the base's server (ALTER SYSTEM, kept in
its data folder until the container is made again). The translated listens.T5 is one large query that a row trigger
runs for every listen added, and PostgreSQL JIT-compiled it on every row: 1.2 s per listen with JIT, 2.6 ms without
(2026-11-27, ten listens in a rolled-back transaction on the deployed database), so a Given of a few hundred listens
took minutes and the agent's submissions as long. JIT changes only how fast a plan runs, not what it gives.
"""
from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # -I leaves the script's folder off sys.path on newer Pythons
import lb_env  # noqa: E402

TAG = "v-2017-07-27"
KEEP = {"postgres", "template0", "template1", lb_env.DATABASE}  # down may remove the server while only these are on it
# the people after the first, in the order of deploy.users; names as MusicBrainz names them, short and plain
NAMES = ["alice", "bob", "carol", "dave", "erin", "frank", "grace", "heidi"]

MAKE_PEOPLE = """
import listenbrainz.config as config
from listenbrainz import db
import listenbrainz.db.user as db_user
db.init_db_connection(config.SQLALCHEMY_DATABASE_URI)
for name in {names!r}:
    print(db_user.create(name), name)
"""


def psql(r: lb_env.Release, db: str, sql: str) -> str:
    return lb_env.ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1",
                       "-tAq", "-c", sql]).strip()


def no_jit(r: lb_env.Release) -> None:
    """JIT off for every later session of the base's server (the module's header says why). ALTER SYSTEM cannot run
    in a transaction block, so it is a statement of its own, then the reload that the sessions read it from."""
    psql(r, "postgres", "ALTER SYSTEM SET jit = off")
    psql(r, "postgres", "SELECT pg_reload_conf()")
    if psql(r, "postgres", "SHOW jit") != "off":
        raise SystemExit("pg_env.py: the base's server still has jit on after ALTER SYSTEM and a reload")


def in_use(r: lb_env.Release) -> list[str]:
    """The databases on the base's server besides its served one and PostgreSQL's own: each is another run's (the
    module's header says why down asks). Empty when the server is down already."""
    try:
        names = psql(r, "postgres", "SELECT datname FROM pg_database").split()
    except (SystemExit, RuntimeError):
        return []
    return [n for n in names if n not in KEEP]


def snapshot(name: str) -> None:
    r = lb_env.release(TAG)
    no_jit(r)
    me = json.loads((HERE / "app.json").read_text(encoding="utf-8"))
    base = json.loads((HERE.parent / TAG / "app.json").read_text(encoding="utf-8"))
    users = [str(u) for u in me["deploy"]["users"]]
    if users[:1] != ["1"] or len(users) - 1 > len(NAMES):
        raise SystemExit(f"pg_env.py: deploy.users must start with the base's person 1 and name at most "
                         f"{len(NAMES)} more ({users})")
    template = base["deploy"]["template"]
    if psql(r, "postgres", f"SELECT count(*) FROM pg_database WHERE datname = '{template}'") != "1":
        lb_env.snapshot(r, template)  # as the base's deploy.py up makes it (env snapshot)
    psql(r, "postgres", f"CREATE DATABASE {name} TEMPLATE {template}")
    names = NAMES[:len(users) - 1]
    script = f"""
set -euo pipefail
{lb_env.functions(r)}
make() {{
  docker run --rm -i --network {r.key}-net {lb_env.app_env(r)} -e LB_INFLUX_DB={lb_env.DATABASE} {r.image} python3 -
}}
make {shlex.quote(name)} <<'PY' | tail -n {len(names)}
{MAKE_PEOPLE.format(names=names)}
PY
"""
    made = lb_env.ssh(["bash", "-s"], stdin=script).split()
    got = [(made[i], made[i + 1]) for i in range(0, len(made), 2)]
    want = list(zip(users[1:], names))
    if got != want:
        psql(r, "postgres", f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        raise SystemExit(f"pg_env.py: the people came back as {got}, not {want}; {name} dropped")
    rows = psql(r, name, "SELECT string_agg(id || ' ' || musicbrainz_id, ', ' ORDER BY id) FROM \"user\"")
    print(f"snapshot {name} of {template}, with the people {rows}")


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[1] == "up":
        done = lb_env.main(TAG, argv)
        no_jit(lb_env.release(TAG))
        return done
    if len(argv) == 2 and argv[1] == "down":
        users = in_use(lb_env.release(TAG))
        if users:
            print(f"ListenBrainz {TAG}'s environment stays up: {', '.join(users)} on its server")
            return 0
        return lb_env.main(TAG, argv)
    if len(argv) == 3 and argv[1] == "snapshot" and argv[2].replace("_", "").isalnum():
        snapshot(argv[2])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
