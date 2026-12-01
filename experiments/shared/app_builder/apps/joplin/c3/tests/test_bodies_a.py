"""Offline tests of Joplin c3's server bodies deliver_plugin_event, run_share_request, import_share,
export_with_plugin and upgrade_sync_target (../server/). No database: a fake answers the bodies' reads by the table
they name.

    python3 -m unittest experiments/shared/app_builder/apps/joplin/c3/tests/test_bodies_a.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[4]
sys.path.insert(0, str(SHARED))
from exoapp.server_worker import load_bodies  # noqa: E402

BODIES = load_bodies(HERE.parent / "server")
OUT = sys.modules["_jpa_outside"]


class FakeDB:
    base = "app"

    def __init__(self, **tables: list[dict[str, Any]]):
        self.tables = tables

    def query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        if "exoapp.now()" in sql:
            return [{"ms": 1_000}]
        name = sql.split("app.", 1)[1].split()[0]
        rows = self.tables.get(name, [])
        if "WHERE" not in sql:
            return rows
        p = list(params or [])
        for col in ("id", "plugin_id", "event", "format", "key"):
            if f'"{col}" = %s' in sql or f" {col} = %s" in sql:
                rows = [r for r in rows if r.get(col) == p[0]]
                p = p[1:]
        if "deleted_time IS NULL" in sql:
            rows = [r for r in rows if r.get("deleted_time") is None]
        return rows


def setting(key: str, value: str) -> dict[str, Any]:
    return {"key": key, "value": value}


class Base(unittest.TestCase):
    def tearDown(self) -> None:
        OUT.HANDLERS.clear()


class DeliverPluginEvent(Base):
    body = BODIES["deliver_plugin_event"]
    running = {"id": "p", "enabled": 1, "state": "running"}

    def row(self, **kw: Any) -> dict[str, Any]:
        return {"id": 1, "plugin_id": "p", "event": "note_change", "state": "pending", "item_change_id": 7, **kw}

    def test_delivered(self) -> None:
        seen = []
        OUT.HANDLERS["plugin_handler"] = lambda target, payload: seen.append((target, payload))
        db = FakeDB(plugins=[self.running], plugin_subscriptions=[{"plugin_id": "p", "event": "note_change"}])
        out = self.body.run(self.row(), db)["columns"]
        self.assertEqual((out["state"], out["delivered_time"], out["error"]), ("delivered", 1000, None))
        self.assertEqual(seen[0][1]["item_change_id"], 7)

    def test_command_uses_command_name(self) -> None:
        seen = []
        OUT.HANDLERS["plugin_handler"] = lambda target, payload: seen.append(payload)
        db = FakeDB(plugins=[self.running], plugin_commands=[{"id": 3, "name": "outline.copy"}])
        out = self.body.run(self.row(event="command", command_id=3, item_ids=["n1"]), db)["columns"]
        self.assertEqual(out["state"], "delivered")
        self.assertEqual(seen[0]["handler"], "outline.copy")

    def test_not_running(self) -> None:
        for plugin in ({"id": "p", "enabled": 0, "state": "running"}, {"id": "p", "enabled": 1, "state": "failed"}):
            out = self.body.run(self.row(), FakeDB(plugins=[plugin]))["columns"]
            self.assertEqual(out["state"], "failed")
            self.assertIn("not running", out["error"])
        out = self.body.run(self.row(), FakeDB())["columns"]
        self.assertEqual(out["state"], "failed")

    def test_handler_throws(self) -> None:
        def boom(target: str, payload: dict) -> None:
            raise RuntimeError("bad outline")
        OUT.HANDLERS["plugin_handler"] = boom
        db = FakeDB(plugins=[self.running], plugin_subscriptions=[{"plugin_id": "p", "event": "note_change"}])
        out = self.body.run(self.row(), db)["columns"]
        self.assertEqual(out["state"], "failed")
        self.assertIn("bad outline", out["error"])

    def test_unreachable_records_handover(self) -> None:
        db = FakeDB(plugins=[self.running], plugin_subscriptions=[{"plugin_id": "p", "event": "note_change"}])
        out = self.body.run(self.row(), db)["columns"]
        self.assertEqual(out["state"], "failed")
        self.assertIn('"item_change_id": 7', out["error"])

    def test_no_handler_for_event(self) -> None:
        out = self.body.run(self.row(), FakeDB(plugins=[self.running]))["columns"]
        self.assertIn("no handler", out["error"])

    def test_failed_outcome(self) -> None:
        self.assertEqual(self.body.failed("x", {}), {"state": "failed", "error": "x"})


class RunShareRequest(Base):
    body = BODIES["run_share_request"]
    row = {"id": 1, "action": "publish_note", "note_id": "n1", "state": "pending"}
    ok = dict(settings=[setting("sync.9.path", "https://joplin.example"), setting("sync.9.username", "a@b.c")],
              keychain_items=[{"key": "sync.9.password", "stored_in": "profile", "profile_value": "pw"}])

    def test_missing_pieces(self) -> None:
        cases = [(dict(self.ok, settings=[]), "No Joplin Server set"),
                 (dict(self.ok, settings=[setting("sync.9.path", "https://x")]), "No Joplin Server login set"),
                 (dict(self.ok, keychain_items=[]), "No Joplin Server password set"),
                 (dict(self.ok, keychain_items=[{"key": "sync.9.password", "stored_in": "profile",
                                                 "profile_value": None}]), "No Joplin Server password set")]
        for tables, error in cases:
            out = self.body.run(self.row, FakeDB(**tables))["columns"]
            self.assertEqual((out["state"], out["error"]), ("failed", error))

    def test_unreachable(self) -> None:
        out = self.body.run(self.row, FakeDB(**self.ok))["columns"]
        self.assertEqual(out["state"], "failed")
        self.assertIn("Cannot log in to https://joplin.example", out["error"])
        self.assertIn("n1", out["error"])

    def test_keychain_password_counts_as_present(self) -> None:
        tables = dict(self.ok, keychain_items=[{"key": "sync.9.password", "stored_in": "keychain"}])
        out = self.body.run(self.row, FakeDB(**tables))["columns"]
        self.assertIn("Cannot log in", out["error"])

    def test_server_answer(self) -> None:
        OUT.HANDLERS["joplin_server"] = lambda path, payload: {"columns": {"state": "done", "share_id": "s1"}}
        out = self.body.run(self.row, FakeDB(**self.ok))
        self.assertEqual(out["columns"]["share_id"], "s1")


class UpgradeSyncTarget(Base):
    body = BODIES["upgrade_sync_target"]
    row = {"id": 1, "state": "pending"}

    def test_memory_done(self) -> None:
        out = self.body.run(self.row, FakeDB(settings=[setting("sync.target", "1")]))["columns"]
        self.assertEqual(out["state"], "done")
        self.assertIsNone(out["from_version"] if "from_version" in out else None)

    def test_missing_directory_and_login(self) -> None:
        out = self.body.run(self.row, FakeDB(settings=[setting("sync.target", "2")]))["columns"]
        self.assertEqual(out["error"], "No sync directory set")
        out = self.body.run(self.row, FakeDB(settings=[setting("sync.3.auth", "")]))["columns"]
        self.assertEqual(out["error"], "No OneDrive login set")
        out = self.body.run(self.row, FakeDB(settings=[setting("sync.target", "9")]))["columns"]
        self.assertEqual(out["error"], "Unknown sync target 9")

    def test_unreachable(self) -> None:
        db = FakeDB(settings=[setting("sync.target", "2"), setting("sync.2.path", "/sync")])
        out = self.body.run(self.row, db)["columns"]
        self.assertEqual(out["state"], "failed")
        self.assertIn("Cannot reach the sync target 2 (/sync)", out["error"])

    def test_done_with_versions_and_lock_failure(self) -> None:
        db = FakeDB(settings=[setting("sync.target", "2"), setting("sync.2.path", "/sync")])
        OUT.HANDLERS["sync_target"] = lambda where, payload: {"from_version": 1, "to_version": 2}
        out = self.body.run(self.row, db)["columns"]
        self.assertEqual((out["state"], out["from_version"], out["to_version"]), ("done", 1, 2))

        def locked(where: str, payload: dict) -> None:
            raise RuntimeError("The sync target is locked by another client")
        OUT.HANDLERS["sync_target"] = locked
        out = self.body.run(self.row, db)["columns"]
        self.assertEqual(out["state"], "failed")
        self.assertIn("locked", out["error"])


class ImportShare(Base):
    body = BODIES["import_share"]

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "dev").mkdir()
        (root / "res").mkdir()
        os.environ["JOPLIN_PORT_DEVICE"] = str(root / "dev")
        os.environ["JOPLIN_PORT_RESOURCES"] = str(root / "res")
        (root / "dev" / "a.txt").write_text("hello")
        (root / "dev" / "b.zzzunknown").write_text("x")
        self.root = root

    def tearDown(self) -> None:
        os.environ.pop("JOPLIN_PORT_DEVICE", None)
        os.environ.pop("JOPLIN_PORT_RESOURCES", None)
        self.tmp.cleanup()
        super().tearDown()

    folders = [{"id": "f1", "deleted_time": None}, {"id": "f2", "deleted_time": 5}]

    def test_text_only_into_active_notebook(self) -> None:
        db = FakeDB(folders=self.folders, settings=[setting("activeFolderId", "f1")])
        out = self.body.run({"id": 1, "title": "T", "body": "B", "file_paths": None, "folder_id": None}, db)
        self.assertEqual(out["columns"]["state"], "done")
        self.assertIsNone(out["columns"]["error"])
        sql, params = out["also"][0]
        self.assertIn("INSERT INTO app.notes", sql)
        self.assertIn("f1", params)
        self.assertIn("B", params)

    def test_no_notebook(self) -> None:
        for db, row in ((FakeDB(folders=self.folders), {"folder_id": None}),
                        (FakeDB(folders=self.folders), {"folder_id": "f2"}),
                        (FakeDB(folders=self.folders, settings=[setting("activeFolderId", "f2")]),
                         {"folder_id": None})):
            out = self.body.run({"id": 1, "title": "T", "body": None, "file_paths": None, **row}, db)
            self.assertEqual(out["columns"], {"state": "failed", "error": "No notebook to add the note to"})

    def test_files_attached_and_skipped(self) -> None:
        db = FakeDB(folders=self.folders)
        row = {"id": 1, "title": None, "body": "see", "folder_id": "f1",
               "file_paths": json.dumps(["/a.txt", "/missing.txt", "/b.zzzunknown"])}
        out = self.body.run(row, db)
        cols = out["columns"]
        self.assertEqual(cols["state"], "done")
        self.assertEqual(cols["error"].splitlines(),
                         ["Cannot access /missing.txt", "No MIME type for the extension of /b.zzzunknown"])
        kinds = [s.split("(")[0] for s, _ in out["also"]]
        self.assertEqual(kinds, ["INSERT INTO app.notes ", "INSERT INTO app.resources "])
        note_params = out["also"][0][1]
        body = [p for p in note_params if isinstance(p, str) and p.startswith("see")][0]
        self.assertRegex(body, r"^see\n\n\[a\]\(:/[0-9a-f]{32}\)$")
        self.assertEqual(len(list((self.root / "res").iterdir())), 1)


class ExportWithPlugin(Base):
    body = BODIES["export_with_plugin"]
    tables: dict[str, Any] = {}

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["JOPLIN_PORT_DEVICE"] = self.tmp.name
        os.environ["JOPLIN_PORT_RESOURCES"] = self.tmp.name
        rid = "r" * 32
        self.rid = rid
        self.tables = dict(
            plugin_export_formats=[{"plugin_id": "p", "format": "docx"}],
            plugins=[{"id": "p", "enabled": 1, "state": "running"}],
            folders=[{"id": "f1"}, {"id": "f2"}],
            notes=[{"id": "n1", "parent_id": "f1", "is_conflict": 0, "body": f"x ![i](:/{rid})"},
                   {"id": "n2", "parent_id": "f2", "is_conflict": 0, "body": ""},
                   {"id": "n3", "parent_id": "f1", "is_conflict": 1, "body": ""}],
            resources=[{"id": rid, "mime": "image/png"}],
            note_tags=[{"id": "nt1", "note_id": "n1", "tag_id": "t1"}],
            tags=[{"id": "t1"}])

    def tearDown(self) -> None:
        os.environ.pop("JOPLIN_PORT_DEVICE", None)
        os.environ.pop("JOPLIN_PORT_RESOURCES", None)
        self.tmp.cleanup()
        super().tearDown()

    def row(self, **kw: Any) -> dict[str, Any]:
        return {"id": 1, "dest_dir": "/out/x.docx", "format": "docx", "state": "pending", "folder_ids": None,
                "note_ids": None, **kw}

    def test_done_hands_over_ids(self) -> None:
        seen = []
        OUT.HANDLERS["plugin_export"] = lambda target, payload: seen.append((target, payload))
        out = self.body.run(self.row(folder_ids=json.dumps(["f1"])), FakeDB(**self.tables))["columns"]
        self.assertEqual((out["state"], out["error"], json.loads(out["warnings"])), ("done", None, []))
        target, payload = seen[0]
        self.assertEqual(target, "p")
        self.assertEqual(payload["note_ids"], ["n1"])
        self.assertEqual(payload["folder_ids"], ["f1"])
        self.assertEqual(payload["tag_ids"], ["t1"])
        self.assertTrue(payload["resource_paths"][0].endswith(self.rid + ".png"))
        self.assertTrue(payload["dest_dir"].endswith("/out/x.docx"))

    def test_note_ids_and_warnings(self) -> None:
        seen = []
        OUT.HANDLERS["plugin_export"] = lambda target, payload: seen.append(payload)
        row = self.row(note_ids=["n2", "gone"])
        out = self.body.run(row, FakeDB(**self.tables))["columns"]
        self.assertEqual(out["state"], "done")
        self.assertEqual(json.loads(out["warnings"]), ['Cannot find item with type 1 and ID "gone"'])
        self.assertEqual(seen[0]["note_ids"], ["n2"])
        self.assertEqual(seen[0]["folder_ids"], [])

    def test_failures(self) -> None:
        out = self.body.run(self.row(format="odt"), FakeDB(**self.tables))["columns"]
        self.assertEqual((out["state"], out["error"]), ("failed", "No plugin provides the export format odt"))
        self.tables["plugins"] = [{"id": "p", "enabled": 0, "state": "stopped"}]
        out = self.body.run(self.row(), FakeDB(**self.tables))["columns"]
        self.assertEqual(out["state"], "failed")
        self.assertIn("not running", out["error"])

    def test_handler_throws_and_unreachable(self) -> None:
        out = self.body.run(self.row(), FakeDB(**self.tables))["columns"]
        self.assertEqual(out["state"], "failed")
        self.assertIn("cannot be reached", out["error"])

        def boom(target: str, payload: dict) -> None:
            raise RuntimeError("no docx writer")
        OUT.HANDLERS["plugin_export"] = boom
        out = self.body.run(self.row(), FakeDB(**self.tables))["columns"]
        self.assertIn("no docx writer", out["error"])

    def test_pending_only_with_format(self) -> None:
        self.assertIn("format IS NOT NULL", self.body.PENDING)


if __name__ == "__main__":
    unittest.main()
