"""Offline tests of the Tasks.org pieces of experiment 1 (the fifth app): the API agent's functions, the bridge routes
they name, the adapter's operations, and the SQLite-to-PostgreSQL mirror's pure functions. What needs the emulator
(booting, the bridge, load and dump) is run on casablanca by apps/tasksorg/tests/smoke.py.

    python3 -I -m unittest discover -s experiments/story_success/harness/tests -p 'test_tasksorg.py' -v
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
REPO = HERE.parents[3]
APP = REPO / "experiments" / "shared" / "app_builder" / "apps" / "tasksorg"
sys.path[:0] = [str(HERE.parent), str(APP)]
import api_functions  # noqa: E402
import adapter  # noqa: E402
import tasksorg_env as E  # noqa: E402

ROWS = EXP / "inputs" / "tasksorg" / "api_operations.8.7.1.jsonl"
BRIDGE = (APP / "helper" / "src" / "com" / "dataact" / "bridge" / "BridgeService.java").read_text(encoding="utf-8")


class Functions(unittest.TestCase):
    def setUp(self):
        self.f = api_functions.functions(api_functions.load(ROWS))["functions"]

    def test_the_five_ways_the_release_is_opened(self):
        self.assertEqual(sorted(x["name"] for x in self.f), ["query_tags", "query_tasks", "tasker_create_task",
                                                             "tasker_list_notification", "voice_add_task"])

    def test_descriptions_are_the_rows_text(self):
        rows = {json.loads(x)["id"]: json.loads(x) for x in ROWS.read_text(encoding="utf-8").splitlines()}
        for f in self.f:
            r = rows[f["operation"]]
            self.assertEqual(f["description"], f"{r['name']}\nArguments: {r['arguments']}\nReturns: {r['returns']}")

    def test_every_route_is_one_the_bridge_serves(self):
        for f in self.f:
            self.assertIn(f'case "{f["path"]}"', BRIDGE, f["path"])

    def test_the_create_task_function_takes_the_bundles_fields(self):
        f = next(x for x in self.f if x["name"] == "tasker_create_task")
        self.assertEqual([p["name"] for p in f["parameters"]], ["title", "due_date", "due_time", "priority", "description"])
        self.assertEqual([p["name"] for p in f["parameters"] if p["required"]], ["title"])

    def test_the_rows_file_is_what_the_script_writes(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("tf", EXP / "scripts" / "tasksorg_functions.py")
        tf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tf)
        with tempfile.TemporaryDirectory() as d:
            tf.OUT = Path(d) / "out.jsonl"
            tf.main()
            self.assertEqual(tf.OUT.read_text(encoding="utf-8"), ROWS.read_text(encoding="utf-8"))


class Adapter(unittest.TestCase):
    def test_bundles_use_the_releases_keys(self):
        route, body = adapter.OPERATIONS["8.7.1"]["TASKER /create_task"]("8.7.1", {"title": "A", "due_date": "2026-10-20", "priority": 1})
        self.assertEqual(route, "/fire_setting")
        self.assertEqual(body["bundle"], {"org.tasks.locale.create.INT_VERSION_CODE": 713, "org.tasks.locale.create.STRING_TITLE": "A",
                                          "org.tasks.locale.create.STRING_DUE_DATE": "2026-10-20",
                                          "org.tasks.locale.create.STRING_PRIORITY": "1"})
        route, body = adapter.OPERATIONS["8.7.1"]["TASKER /list_notification"]("8.7.1", {"filter": "0:1"})
        self.assertEqual(body["bundle"], {"org.tasks.locale.INT_VERSION_CODE": 713, "org.tasks.locale.STRING_FILTER": "0:1"})
        self.assertEqual(adapter.OPERATIONS["8.7.1"]["INTENT /auto_send"]("8.7.1", {"text": "x"}), ("/auto_send", {"text": "x"}))

    def test_the_bridges_create_task_bundle_has_the_same_keys(self):
        keys = set(re.findall(r'"org\.tasks\.locale\.create\.([A-Z_]+)"', BRIDGE)) | set(re.findall(r'\{"[a-z_]+", "([A-Z_]+)"\}', BRIDGE))
        self.assertEqual(keys, {"INT_VERSION_CODE", "STRING_TITLE", "STRING_DUE_DATE", "STRING_DUE_TIME", "STRING_PRIORITY",
                                "STRING_DESCRIPTION"})


class Mirror(unittest.TestCase):
    DDL = ("CREATE TABLE `tasks` (`_id` INTEGER PRIMARY KEY AUTOINCREMENT, `title` TEXT, `dueDate` INTEGER, `remoteId` TEXT, "
           "`collapsed` INTEGER NOT NULL);"
           "CREATE UNIQUE INDEX `t_rid` ON `tasks` (`remoteId`);"
           "CREATE TABLE `places` (`place_id` INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, `latitude` REAL NOT NULL);"
           "CREATE INDEX `active` ON `tasks` (`collapsed`, `dueDate`);")

    def make(self, d):
        path = str(Path(d) / "db")
        c = sqlite3.connect(path)
        c.executescript(self.DDL + "CREATE TABLE android_metadata (locale TEXT);")
        c.commit(); c.close()
        return path

    def test_tables_and_ddl(self):
        with tempfile.TemporaryDirectory() as d:
            t = E.sqlite_tables(self.make(d))
        self.assertEqual(list(t), ["tasks", "places"], "Android's own table is not the app's")
        ddl = E.mirror_ddl(t)
        self.assertIn('"_id" bigserial PRIMARY KEY', ddl)
        self.assertIn('"collapsed" bigint NOT NULL', ddl)
        self.assertIn('"latitude" double precision NOT NULL', ddl)
        self.assertIn('CREATE UNIQUE INDEX "tasks_t_rid" ON public."tasks" ("remoteId");', ddl)
        self.assertIn('CREATE INDEX "tasks_active" ON public."tasks" ("collapsed", "dueDate");', ddl)

    def test_copy_values(self):
        self.assertEqual(E.copy_value(None), "\\N")
        self.assertEqual(E.copy_value("a\tb\nc\\d"), "a\\tb\\nc\\\\d")
        self.assertEqual(E.copy_value(5), "5")

    def test_the_committed_mirrors_match_the_column_lists(self):
        for tag in ("8.7.1", "4.6.8"):
            cols = json.loads((APP / tag / "db_columns.json").read_text(encoding="utf-8"))
            setup = (APP / tag / "pg_setup.sql").read_text(encoding="utf-8")
            for table, names in cols.items():
                self.assertIn(f'CREATE TABLE public."{table}"' if f'CREATE TABLE public."{table}"' in setup else f"CREATE TABLE public.{table}", setup)
                for n in names:
                    self.assertIn(n, setup)


if __name__ == "__main__":
    unittest.main()
