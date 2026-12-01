"""Offline tests of condition 1's Zotero pool (../pool_zotero.py) and of the API agent's functions made from Zotero 3.0.8's
description (what needs no Docker, no PostgreSQL and no casablanca): the pool's ports and names apart from the other pools' and
from the environment's, the door's token as the credential, the clock check, and the functions api_functions.py makes from
inputs/zotero/api_operations.3.0.8.jsonl.

    python3 -I -m unittest discover -s experiments/story_success/harness/tests -v
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent
EXP = HARNESS.parent
REPO = EXP.parents[1]
sys.path[:0] = [str(HARNESS), str(EXP / "scripts"), str(REPO / "experiments" / "shared" / "eval")]
import api_functions  # noqa: E402
import pool_zotero  # noqa: E402
import pools  # noqa: E402
import zotero_functions  # noqa: E402

NOW = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)
OPS = EXP / "inputs" / "zotero" / "api_operations.3.0.8.jsonl"


class ZoteroPool(unittest.TestCase):
    def pool(self) -> pool_zotero.ZoteroPool:
        return pool_zotero.ZoteroPool("3.0.8")

    def test_only_the_half_way_release(self):
        with self.assertRaises(SystemExit):
            pool_zotero.ZoteroPool("1.0.0")

    def test_ports_and_names_are_the_pools_own(self):
        z = self.pool()
        others = [pools.WgerPool, pools.ImmichPool, pools.ListenBrainzPool, pools.JoplinPool]
        self.assertNotIn(z.KEY, {c.KEY for c in others})
        self.assertNotIn(z.DB_PORT, {c.DB_PORT for c in others})
        used = {c.APP_PORT for c in others} | {c.FIRST_PORT for c in others}
        self.assertNotIn(z.APP_PORT, used)
        self.assertNotIn(z.FIRST_PORT, used)
        for r in __import__("zotero_env").RELEASES.values():  # the environment's own stack, which the pool must not touch
            self.assertNotEqual(z.DB_PORT, r.db_port)
            self.assertNotEqual(z.APP_PORT, r.app_port)

    def test_instances(self):
        z = self.pool()
        a, b = z.instance(0), z.instance(1)
        self.assertEqual(a["name"], "sszt30-p0")
        self.assertEqual(b["port"], a["port"] + 1)
        self.assertTrue(a["profile"].endswith("/profiles/sszt30-p0"))

    def test_headers_carry_the_door_token(self):
        z = self.pool()
        with mock.patch.object(z.E, "ssh", return_value="tok\n"):
            self.assertEqual(z.headers("db")["Authorization"], "Token tok")

    def test_clock_check(self):
        z = self.pool()
        inst = z.instance(0)
        with mock.patch.object(z, "_bridge", return_value={"ok": True, "value": NOW.timestamp()}), \
                mock.patch.object(z, "headers", return_value={}):
            self.assertIsNone(z._clock_problem(inst, NOW))
        with mock.patch.object(z, "_bridge", return_value={"ok": True, "value": NOW.timestamp() + 3600}), \
                mock.patch.object(z, "headers", return_value={}):
            self.assertIn("not the runs' moment", z._clock_problem(inst, NOW))
        with mock.patch.object(z, "_bridge", return_value={"ok": False, "error": "x"}), \
                mock.patch.object(z, "headers", return_value={}):
            self.assertIn("answered", z._clock_problem(inst, NOW))

    def test_canary(self):
        z = self.pool()
        inst = z.instance(0)
        with mock.patch.object(z, "_bridge", return_value={"ok": True, "value": 2}):
            self.assertIsNone(z._canary(inst, {}))
        with mock.patch.object(z, "_bridge", return_value={"ok": False, "error": "x"}):
            self.assertIn("canary", z._canary(inst, {}))


class Functions(unittest.TestCase):
    def rows(self):
        return [json.loads(x) for x in OPS.read_text(encoding="utf-8").splitlines() if x.strip()]

    def test_the_file_is_the_sources_with_one_row_changed(self):
        source = zotero_functions.STORY_SUPPORT / "3.0.8" / "api" / "operations.jsonl"
        src = [json.loads(x) for x in source.read_text(encoding="utf-8").splitlines() if x.strip()]
        mine = self.rows()
        self.assertEqual(len(src), len(mine))
        changed = [m["id"] for s, m in zip(src, mine) if s != m]
        self.assertEqual(changed, [zotero_functions.OBJECT_ROW])

    def test_functions(self):
        got = api_functions.functions(self.rows())
        names = {f["name"] for f in got["functions"]}
        self.assertEqual(len(got["functions"]), 14)
        self.assertIn("run_javascript_on_zotero", names)
        self.assertIn("post_connector_saveItems", names)
        js = next(f for f in got["functions"] if f["name"] == "run_javascript_on_zotero")
        self.assertEqual((js["method"], js["path"]), ("POST", "/bridge"))
        self.assertEqual([p["name"] for p in js["parameters"] if p["required"]], ["code"])
        self.assertNotIn("code:", js["description"].split("Arguments:")[0])  # the row's code and rows fields stay out


if __name__ == "__main__":
    unittest.main()
