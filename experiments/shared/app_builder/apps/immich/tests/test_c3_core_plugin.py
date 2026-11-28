"""Tests of the server's own plugin of immich_c3 (../1.6.0_10-dev-stories/server/_core_plugin.py) and of how its
environment installs it in the template (../1.6.0_10-dev-stories/pg_env.py core_plugin_sql): every method it offers
is one run_workflow carries out, its templates call its own methods, and its SQL makes the three tables as pg.emit
makes a table the port adds and puts in its rows once. Offline, and on a real PostgreSQL 16 when EXOAPP_PG_DSN names a
throwaway superuser (psycopg); STATE_SPEC names the state spec to make the tables from (else the test skips):

    STATE_SPEC=<the extension's .md> EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      python3 -m unittest discover -s experiments/shared/app_builder/apps/immich/tests -p 'test_c3_core_plugin.py'
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
import uuid
from pathlib import Path

EXT = Path(__file__).resolve().parents[1] / "1.6.0_10-dev-stories"
SERVER = EXT / "server"
SHARED = Path(__file__).resolve().parents[4]
for p in (str(SHARED), str(SERVER), str(EXT.parent)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
import _core_plugin as CORE  # noqa: E402
import run_workflow as RW  # noqa: E402

DSN, SPEC = os.environ.get("EXOAPP_PG_DSN"), os.environ.get("STATE_SPEC")
try:
    import psycopg
except ImportError:
    psycopg = None


def pg_env():
    spec = importlib.util.spec_from_file_location("pg_env_c3", EXT / "pg_env.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CorePlugin(unittest.TestCase):
    def test_its_methods_are_the_ones_run_workflow_carries_out(self):
        names = [m["name"] for m in CORE.METHODS]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(set(names) <= set(RW.METHODS), set(names) - set(RW.METHODS))
        for m in CORE.METHODS:
            self.assertIn(m["kind"], ("filter", "action"))
            self.assertEqual(m["schema"]["type"], "object")
        filters = {"filter-type": RW.filter_type, "filter-favorite": RW.filter_favorite}
        self.assertEqual({m["name"] for m in CORE.METHODS if m["kind"] == "filter"}, set(filters))
        for t in CORE.TEMPLATES:
            self.assertIn(t["triggerType"], ("asset_created", "asset_metadata_extracted", "asset_tagged"))
            self.assertTrue(all(s["plugin"] == CORE.NAME and s["method"] in names for s in t["steps"]))

    def test_its_rows_have_fixed_ids_and_go_in_once(self):
        self.assertEqual(CORE.row_id("method", "add-to-album"), CORE.row_id("method", "add-to-album"))
        uuid.UUID(CORE.row_id())
        sql = CORE.install_sql()
        self.assertEqual(sql.count("INSERT INTO public.plugins "), 1)
        self.assertEqual(sql.count("INSERT INTO public.plugin_methods "), len(CORE.METHODS))
        self.assertEqual(sql.count("INSERT INTO public.plugin_templates "), len(CORE.TEMPLATES))
        self.assertEqual(sql.count("ON CONFLICT (id) DO NOTHING"), 1 + len(CORE.METHODS) + len(CORE.TEMPLATES))
        json.dumps(CORE.METHODS)

    @unittest.skipUnless(DSN and SPEC and psycopg, "needs EXOAPP_PG_DSN, STATE_SPEC and psycopg")
    def test_the_template_gets_its_tables_and_rows(self):
        sql = pg_env().core_plugin_sql(Path(SPEC))
        name = f"core_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {name}")
            c.execute("DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'immich_owner') THEN "
                      "CREATE ROLE immich_owner NOLOGIN; END IF; END $r$")
        try:
            info = psycopg.conninfo.make_conninfo(DSN, dbname=name)
            with psycopg.connect(info, autocommit=True) as c:
                c.execute(sql)
                c.execute(sql)  # once more, as a second snapshot would: no second row
                got = c.execute("SELECT (SELECT count(*) FROM plugins), (SELECT count(*) FROM plugin_methods), "
                                "(SELECT count(*) FROM plugin_templates), (SELECT tableowner FROM pg_tables "
                                "WHERE tablename = 'plugins')").fetchone()
                self.assertEqual(got, (1, len(CORE.METHODS), len(CORE.TEMPLATES), "immich_owner"))
                schema = c.execute("SELECT schema FROM plugin_methods WHERE name = 'web-request'").fetchone()[0]
                self.assertEqual(schema["required"], ["url"])
        finally:
            with psycopg.connect(DSN, autocommit=True) as c:
                c.execute(f"DROP DATABASE {name} WITH (FORCE)")


if __name__ == "__main__":
    unittest.main()
