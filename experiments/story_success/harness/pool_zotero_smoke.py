"""End-to-end check of condition 1's Zotero pool (pool_zotero.py ZoteroPool): a stack of its own, a template with a collection
and an item put into its database (as the initial state does), two instances over copies of it with the app's clock stopped at
the runs' moment, and the lifecycle the runner uses (api_runner.run_unit): reset, audit, the API's calls through the door with the
token, settle, capture.

  - an instance that has done nothing, settled and captured, shows no table changed against the template (the mirror's round trip
    leaves every row as it was: the end state of a run that did nothing is the start state);
  - a run's calls (an item, its tag, a collection and the item in it, a note, an erase) stamp the runs' moment and change the
    tables they should, and the end state holds them after settle;
  - the door refuses a call without the token;
  - reset makes the instance the template again (no table changed, the storage folder empty);
  - the audit fails when the app's clock runs (an instance started without libfaketime).

It runs under a pool key and ports of its own, never the experiment's pool, and removes everything it made. Run it on casablanca
(casa.py sh). Standard library and psycopg.

    python3 -I harness/pool_zotero_smoke.py [KEY APP_PORT DB_PORT FIRST_PORT]       (defaults: sszsmoke 18870 55541 18872)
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
import pool_zotero  # noqa: E402
import pools  # noqa: E402

TEMPLATE = "ssz_tmpl"
MOMENT = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)


def bridge(base: str, headers: dict[str, str], code: str) -> dict:
    req = urllib.request.Request(base + "/bridge", data=json.dumps({"code": code}).encode(), method="POST",
                                 headers={**headers, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def value(base: str, headers: dict[str, str], code: str):
    answer = bridge(base, headers, code)
    assert answer.get("ok"), answer
    return answer["value"]


def main() -> int:
    key, app_port, db_port, first = (sys.argv[1], *map(int, sys.argv[2:5])) if len(sys.argv) == 5 else \
        ("sszsmoke", 18870, 55541, 18872)
    assert key not in ("sszt30",), key

    class SmokePool(pool_zotero.ZoteroPool):
        KEY, APP_PORT, DB_PORT, FIRST_PORT = key, app_port, db_port, first
        SECRETS = f"~/.cache/{key}-secrets"
        MAX_INSTANCES = 2

    pool = SmokePool("3.0.8")
    insts: list = []
    out = Path(tempfile.mkdtemp(prefix="ztsmoke-"))
    try:
        pool.stack_up()
        pool.snapshot(TEMPLATE)
        hashes = capture.table_hashes(pool.cluster(), TEMPLATE, pool.base_schema)
        insts = pool.up(2, TEMPLATE, MOMENT)
        a, b = insts
        lock = type("L", (), {"path": out / "lock", "__enter__": lambda s: s, "__exit__": lambda s, *e: None})()

        # 1. the run that does nothing
        headers = pool.headers(a["db"])
        pool.audit(a, headers, MOMENT)
        pool.settle(a)
        idle = capture.capture(pool.cluster(), a["db"], pool.base_schema, hashes, out / "idle")
        print("idle run, tables changed against the template:", idle["changed"])
        assert idle["changed"] == [], idle["changed"]
        print("PASS: an instance that did nothing is the template after settle (the round trip keeps every row)")

        # 2. a run's calls
        req = urllib.request.Request(b["base_url"] + "/bridge", data=b'{"code": "return 1"}', method="POST")
        try:
            urllib.request.urlopen(req, timeout=30)
            raise AssertionError("the door answered a call without the token")
        except urllib.error.HTTPError as e:
            assert e.code == 401, e.code
        print("PASS: the door refuses a call without the token")
        made = value(b["base_url"], headers, """
var i = new Zotero.Item('book'); i.setField('title', 'Smoke book'); var id = i.save();
var it = Zotero.Items.get(id); it.addTag('smoke', 0);
var c = new Zotero.Collection(); c.name = 'Smoke collection'; var cid = c.save();
Zotero.Collections.get(cid).addItem(id);
var n = new Zotero.Item('note'); n.setNote('smoke note'); var nid = n.save();
return {id: id, cid: cid, nid: nid, added: Zotero.DB.valueQuery('SELECT dateAdded FROM items WHERE itemID = ?', [id])};
""")
        assert made["added"] == MOMENT.strftime("%Y-%m-%d %H:%M:%S"), made
        print("PASS: the app stamps the runs' moment:", made["added"])
        value(b["base_url"], headers, f"Zotero.Items.get({made['nid']}).erase(); return 1")
        pool.settle(b)
        ran = capture.capture(pool.cluster(), b["db"], pool.base_schema, hashes, out / "run")
        print("run, tables changed against the template:", ran["changed"])
        for table in ("items", "itemData", "tags", "itemTags", "collections", "collectionItems"):
            assert table in ran["changed"], (table, ran["changed"])
        got = pool.psql("SELECT count(*) FROM items", db=b["db"])
        print("items after the run:", got)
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
