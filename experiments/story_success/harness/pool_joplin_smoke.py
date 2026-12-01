"""End-to-end check of condition 1's Joplin pool (pools.py JoplinPool): a stack of its own, a template with a notebook,
a note and a tag put into its database (as the initial state does), two instances over copies of it with the app's
clock stopped at the runs' moment, and the lifecycle the runner uses (api_runner.run_unit): reset, audit, the API's
calls with the person's `Authorization: Token` header, settle, capture.

  - the template's rows were put straight into its tables, so the app's first start over them (joplin_env.first_start)
    builds the search index and selects the notebook; an instance that has done nothing, settled and captured, then shows
    no table changed against the template (the mirror's round trip leaves every row as it was: the end state of a run that
    did nothing is the start state), and a REST search finds the seeded note;
  - a run's calls (a notebook, a note in it, a tag on the note, an edit, a delete) stamp the runs' moment and change the
    tables they should, and the end state holds them after settle;
  - reset makes the instance the template again (no table changed, the resources folder empty);
  - the audit fails when the app's clock runs (an instance started without libfaketime).

It runs under a pool key and ports of its own, never the experiment's pool, and removes everything it made. Run it on
casablanca (casa.py sh). Standard library and psycopg.

    python3 -I harness/pool_joplin_smoke.py [KEY APP_PORT DB_PORT FIRST_PORT]       (defaults: ssjpsmoke 18860 55540 18862)
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import capture  # noqa: E402
import pools  # noqa: E402

TEMPLATE = "ssjp_tmpl"
MOMENT = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)
MS = int(MOMENT.timestamp() * 1000)
FOLDER, NOTE, TAG = "f" * 32, "a" * 32, "c" * 32


def call(base: str, headers: dict[str, str], method: str, path: str, body: object = None) -> object:
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), method=method,
                                 headers={**headers, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        text = r.read().decode()
    return json.loads(text) if text.strip() else None


def main() -> int:
    key, app_port, db_port, first = (sys.argv[1], *map(int, sys.argv[2:5])) if len(sys.argv) == 5 else \
        ("ssjpsmoke", 18860, 55540, 18862)
    assert key not in ("sswg20", "sslb22", "ssim1105", "ssjp14"), key

    class SmokePool(pools.JoplinPool):
        KEY, APP_PORT, DB_PORT, FIRST_PORT = key, app_port, db_port, first
        SECRETS = f"~/.cache/{key}-secrets"
        MAX_INSTANCES = 2

    pool = SmokePool("v1.4.10")
    insts: list = []
    out = Path(tempfile.mkdtemp(prefix="jpsmoke-"))
    try:
        pool.stack_up()
        pool.snapshot(TEMPLATE)
        pool.psql(f"""
INSERT INTO folders (id, title, created_time, updated_time, user_created_time, user_updated_time)
  VALUES ('{FOLDER}', 'Seed notebook', {MS - 1000}, {MS - 1000}, {MS - 1000}, {MS - 1000});
INSERT INTO notes (id, parent_id, title, body, created_time, updated_time, user_created_time, user_updated_time)
  VALUES ('{NOTE}', '{FOLDER}', 'Seed note', 'seed body', {MS - 1000}, {MS - 1000}, {MS - 1000}, {MS - 1000});
INSERT INTO tags (id, title, created_time, updated_time, user_created_time, user_updated_time)
  VALUES ('{TAG}', 'seed-tag', {MS - 1000}, {MS - 1000}, {MS - 1000}, {MS - 1000});
""", db=TEMPLATE)
        done = pool.E.first_start(pool.env, TEMPLATE, MOMENT)  # the app's own first-start work: index, selected notebook
        print("first start copied", done)
        assert pool.psql("SELECT count(*) FROM notes_normalized", db=TEMPLATE) == "1"
        assert pool.psql("SELECT value FROM settings WHERE key = 'activeFolderId'", db=TEMPLATE) == FOLDER
        hashes = capture.table_hashes(pool.cluster(), TEMPLATE, pool.base_schema)
        insts = pool.up(2, TEMPLATE, MOMENT)
        a, b = insts
        lock = type("L", (), {"path": out / "lock", "__enter__": lambda s: s, "__exit__": lambda s, *e: None})()

        # 1. the run that does nothing
        headers = pool.headers(a["db"])
        pool.audit(a, headers, MOMENT)
        seen = call(a["base_url"], headers, "GET", "/folders")
        assert [x["title"] for x in seen["items"]] == ["Seed notebook"], seen
        found = call(a["base_url"], headers, "GET", "/search?query=seed")
        assert [x["title"] for x in found["items"]] == ["Seed note"], found
        pool.settle(a)
        idle = capture.capture(pool.cluster(), a["db"], pool.base_schema, hashes, out / "idle")
        print("idle run, tables changed against the template:", idle["changed"])
        assert idle["changed"] == [], idle["changed"]
        print("PASS: an instance that did nothing is the template after settle (the round trip keeps every row)")

        # 2. a run's calls
        folder = call(b["base_url"], headers, "POST", "/folders", {"title": "Smoke notebook"})
        note = call(b["base_url"], headers, "POST", "/notes", {"title": "Smoke note", "body": "text",
                                                               "parent_id": folder["id"]})
        tag = call(b["base_url"], headers, "POST", "/tags", {"title": "smoke"})
        call(b["base_url"], headers, "POST", f"/tags/{tag['id']}/notes", {"id": note["id"]})
        call(b["base_url"], headers, "PUT", f"/notes/{NOTE}", {"title": "Seed note, edited"})
        call(b["base_url"], headers, "DELETE", f"/notes/{note['id']}")
        stamped = {x["created_time"] for x in (folder, note, tag)}
        assert stamped == {MS}, f"the app stamped {stamped}, not the runs' moment {MS}"
        print("PASS: the app stamps the runs' moment:", MS)
        pool.settle(b)
        ran = capture.capture(pool.cluster(), b["db"], pool.base_schema, hashes, out / "run")
        print("run, tables changed against the template:", ran["changed"])
        for table in ("folders", "notes", "tags", "note_tags", "item_changes", "deleted_items"):
            assert table in ran["changed"], (table, ran["changed"])
        edited = pool.psql("SELECT title FROM notes WHERE id = '" + NOTE + "'", db=b["db"])
        assert edited == "Seed note, edited", edited
        gone = pool.psql("SELECT count(*) FROM notes WHERE title = 'Smoke note'", db=b["db"])
        assert gone == "0", gone
        print("PASS: the end state holds the run's changes")

        # 3. reset
        pool.reset(b, TEMPLATE, lock)
        pool.audit(b, pool.headers(b["db"]), MOMENT)
        pool.settle(b)
        again = capture.capture(pool.cluster(), b["db"], pool.base_schema, hashes, out / "reset")
        assert again["changed"] == [], again["changed"]
        print("PASS: reset makes the instance the template again")

        # 4. a running clock fails the audit
        pool.sh(f"docker rm -f {b['name']} >/dev/null 2>&1 || true")
        real = pool.E.container_script
        pool.E.container_script = lambda r, name, profile, port, moment="", **kw: real(r, name, profile, port, "", **kw)
        try:
            pool._start(b)
        finally:
            pool.E.container_script = real
        problem = pool._clock_problem(b, MOMENT)
        print("unfrozen:", problem)
        assert problem, "the unfrozen instance passed the clock check"
        print("PASS: the audit sees an app whose clock runs")
        return 0
    finally:
        pool.down(insts, TEMPLATE)
        pool.stack_down()
        print("cleaned up")


if __name__ == "__main__":
    sys.exit(main())
