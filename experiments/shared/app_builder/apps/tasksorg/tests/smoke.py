"""Tasks.org's environment on casablanca, end to end, with no model: the mirror, the adapter's twin protocol (start, call,
settle, reset) and the API pool (up, reset, audit, a call through the bridge, settle, capture). It boots emulators (about
a minute) and takes slots 0 (the adapter) and 10 (the pool). Run it on casablanca from the deployed code:

    python3 -I apps/tasksorg/tests/smoke.py [8.7.1 | 4.6.8]

It stops at the first thing that is not as the release does it, and takes the emulators and the scratch databases down.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent
sys.path[:0] = [str(APP), str(APP.parents[3] / "story_success" / "harness")]
import adapter  # noqa: E402
import capture  # noqa: E402
import pools  # noqa: E402
import tasksorg_env as E  # noqa: E402

NOW = dt.datetime(2026, 10, 19, 9, 30, tzinfo=dt.timezone(dt.timedelta(hours=-7)))
SEED = ('INSERT INTO public.tasks (title, importance, "dueDate", "hideUntil", created, modified, completed, deleted, notes, '
        'collapsed, parent, "remoteId") VALUES ($q$Pay rent$q$, 1, 1792465200000, 0, 1792000000000, 1792000000000, 0, 0, '
        '$q$$q$, 0, 0, $q$abc-123$q$)')


def titles(r, db: str) -> list[str]:
    return E.psql(r, "SELECT title FROM public.tasks ORDER BY _id", db=db).splitlines()


def smoke_468() -> None:
    """4.6.8 opens receivers and the share activity (no provider, no pool: only the twin protocol)."""
    tag = "4.6.8"
    r = E.release(tag)
    E.psql(r, "DROP DATABASE IF EXISTS tso_smoke WITH (FORCE)")
    E.snapshot(r, "tso_smoke")
    E.psql(r, f'''INSERT INTO public.tasks (title, completed, "dueDate", recurrence, created, modified, deleted, "remoteId", importance,
        "hideUntil", "timerStart", "elapsedSeconds") VALUES ($q$Water plants$q$, {int(NOW.timestamp() * 1000) - 3600000},
        1792425600000, $q$RRULE:FREQ=DAILY;INTERVAL=1$q$, 1792000000000, 1792000000000, 0, $q$u1$q$, 2, 0, 0, 0)''', db="tso_smoke")
    api = adapter.TasksorgAPI(tag)
    try:
        api.start("tso_smoke", NOW)
        tid = E.psql(r, "SELECT _id FROM public.tasks", db="tso_smoke")
        api.call("BROADCAST /task_completed", {"task": tid})
        api.call("INTENT /share", {"subject": "Call Ana tomorrow", "text": "about the lease"})
        api.settle()
        rows = E.psql(r, 'SELECT title, completed, "dueDate", notes FROM public.tasks ORDER BY _id', db="tso_smoke").splitlines()
        assert rows == ["Water plants|0|1792522800000|", "Call Ana tomorrow|0|1792522800000|about the lease"], rows
        print("4.6.8 ok:", rows)
    finally:
        E.emu_down(0)
        E.psql(r, "DROP DATABASE IF EXISTS tso_smoke WITH (FORCE)")


def main(tag: str) -> None:
    if tag == "4.6.8":
        return smoke_468()
    r = E.release(tag)
    # the adapter: twin protocol
    E.psql(r, "DROP DATABASE IF EXISTS tso_smoke WITH (FORCE)")
    E.snapshot(r, "tso_smoke")
    E.psql(r, "DELETE FROM public.tasks", db="tso_smoke")
    E.psql(r, SEED, db="tso_smoke")
    api = adapter.TasksorgAPI(tag)
    api.start("tso_smoke", NOW)
    assert api.call("GET /tasks")["rows"][0][0] == "Pay rent"
    api.call("TASKER /create_task", {"title": "Buy milk", "due_date": "2026-10-20", "priority": 1})
    api.call("INTENT /auto_send", {"text": "Water plants"})
    api.settle()
    got = titles(r, "tso_smoke")
    assert sorted(got) == ["Buy milk", "Pay rent", "Water plants"], got  # the two writes finish in either order
    created = E.psql(r, "SELECT created FROM public.tasks WHERE title = 'Water plants'", db="tso_smoke")
    assert abs(int(created) / 1000 - NOW.timestamp()) < 30, created  # the device's clock was set to the moment
    print("adapter ok:", got)
    # the pool
    pool = pools.pool_for("tasksorg", tag)
    pool.stack_up()
    pool.psql("DELETE FROM public.tasks", db=E.DATABASE)
    pool.psql(SEED, db=E.DATABASE)
    pool.snapshot("tso_pool_smoke")
    hashes = capture.table_hashes(pool.cluster(), "tso_pool_smoke", "public")
    insts = pool.up(1, "tso_pool_smoke", NOW)
    inst = insts[0]
    try:
        pool.reset(inst, "tso_pool_smoke", threading.Lock())
        pool.audit(inst, pool.headers(inst["db"]), NOW)
        def call(route, body):
            return json.loads(E.ssh(["curl", "-s", "-m", "30", "-X", "POST", "-d", json.dumps(body), inst["base_url"] + route]))
        call("/tasker_create_task", {"title": "Call Ana #family", "due_date": "2026-10-20"})
        pool.settle(inst)
        out = Path("/tmp/tso_smoke_end")
        s = capture.capture(pool.cluster(), inst["db"], "public", hashes, out)
        assert "tasks" in s["changed"] and "tags" in s["changed"], s["changed"]
        print("pool ok: changed", s["changed"])
        pool.reset(inst, "tso_pool_smoke", threading.Lock())
        pool.audit(inst, {}, NOW)
        assert [row[0] for row in call("/query_tasks", {})["rows"]] == ["Pay rent"], "reset leaves nothing of the run"
        print("reset ok")
    finally:
        pool.down([inst])
        E.emu_down(0)
        E.psql(r, "DROP DATABASE IF EXISTS tso_smoke WITH (FORCE)")
        pool.psql("DROP DATABASE IF EXISTS tso_pool_smoke WITH (FORCE)")


if __name__ == "__main__":
    t = time.time()
    main(sys.argv[1] if len(sys.argv) > 1 else "8.7.1")
    print(f"smoke passed in {time.time() - t:.0f} s")
