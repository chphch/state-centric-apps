"""Tests of the layer builder (layer.py), the runtime (runtime.py), the description (describe.py) and the legacy
shapes (legacy.py), on the test app (fixtures/notebook: test-1.md, its app code and its hand-written compiled SQL)
in both modes: new, and a port of a small app database made here. Standard library only:

    python3 -m unittest discover -s experiments/shared/exoapp/tests -v      (from the dataact folder)
"""
from __future__ import annotations

import unittest

raise unittest.SkipTest("tests the SQLite layer on the v1 state schema format, which schema.py no longer reads; "
                        "run it from git tag exoapp-v1 (the PostgreSQL compiler replaces this layer)")

import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
from exoapp import compiled, describe, layer, legacy, runtime  # noqa: E402
from exoapp import schema as S  # noqa: E402

NOTEBOOK = HERE / "fixtures" / "notebook"
ZONE = "America/Los_Angeles"
LA = ZoneInfo(ZONE)
NOW_UTC = "2026-10-28 17:00:00"  # 10:00 in Los Angeles
NOW_MS = int(datetime(2026, 10, 28, 17, tzinfo=ZoneInfo("UTC")).timestamp()) * 1000


def ms(*parts: int) -> int:
    return int(datetime(*parts, tzinfo=LA).timestamp()) * 1000


def notebook_schema(text: str | None = None) -> S.StateSchema:
    path = NOTEBOOK / "test-1.md"
    return S.parse(text if text is not None else path.read_text(encoding="utf-8"), path=path)


def notebook_sql() -> dict:
    return json.loads((NOTEBOOK / "test-1.sql.json").read_text(encoding="utf-8"))


def artifact(schema: S.StateSchema, sql: dict | None = None, frozen: bool = True) -> dict:
    return compiled.with_sql(compiled.skeleton(schema), notebook_sql() if sql is None else sql, frozen=frozen)


def make_app_db(path: Path, dangling: bool = False, required_extra: bool = False) -> None:
    """The test app's own database, as a port finds it: two of its tables (a third, sync_state, outside the state
    schema, with a foreign key to notes), a column the state schema leaves out (notes.extra), no settings table and
    no runtime table."""
    con = sqlite3.connect(path)
    extra = "extra TEXT NOT NULL" if required_extra else "extra TEXT"
    con.executescript(f"""
        CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, share_token TEXT);
        CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, slug TEXT, due INTEGER NOT NULL DEFAULT 0,
          done INTEGER NOT NULL DEFAULT 0, done_at INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL,
          folder INTEGER REFERENCES folders(id) ON DELETE CASCADE, locked INTEGER NOT NULL DEFAULT 0,
          trashed INTEGER NOT NULL DEFAULT 0, {extra});
        CREATE TABLE sync_state (note INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
          version INTEGER NOT NULL DEFAULT 1);
        INSERT INTO folders (id, name, share_token) VALUES (1, 'Home', 'tok-1'), (2, 'Work', 'tok-2');
        INSERT INTO notes (id, title, slug, due, done, done_at, created, folder, locked, trashed, extra) VALUES
          (1, 'Call the plumber', 'call-the-plumber', {ms(2026, 11, 3, 12)}, 0, 0, {ms(2026, 10, 1, 9)}, 1, 0, 0, 'x'),
          (2, 'Pay rent', 'pay-rent', {ms(2026, 11, 1, 9, 30, 1)}, 0, 0, {ms(2026, 10, 2, 9)}, 2, 1, 0, 'x'),
          (3, 'Old idea', 'old-idea', 0, 0, 0, {ms(2026, 9, 1, 9)}, 1, 0, 1, 'x'),
          (4, 'Gym', 'gym', 0, 1, {ms(2026, 10, 20, 18, 15, 42)}, {ms(2026, 10, 3, 9)}, 2, 0, 0, 'x');
        INSERT INTO sync_state VALUES (1, 3), (3, 1), (4, 1){", (99, 1)" if dangling else ""};
    """)
    con.commit()
    con.close()


class Built(unittest.TestCase):
    """The test app built once in each mode; each test works on fresh copies."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="exoapp_test_")
        cls.dir = Path(cls.tmp.name)
        cls.schema = notebook_schema()
        cls.app_db = cls.dir / "app.db"
        make_app_db(cls.app_db)
        cls.layers = {"new": cls.dir / "new.db", "port": cls.dir / "port.db"}
        cls.reports = {
            "new": layer.build(cls.schema, artifact(cls.schema), cls.layers["new"], zone=ZONE),
            "port": layer.build(cls.schema, artifact(cls.schema), cls.layers["port"], zone=ZONE, source_db=cls.app_db),
        }
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def fresh(self, mode: str, local: bool = True, now_utc: str = NOW_UTC) -> runtime.ExoApp:
        type(self).n += 1
        path = self.dir / f"{mode}.{self.n}.db"
        shutil.copy(self.layers[mode], path)
        return runtime.ExoApp(None, now_utc=now_utc, tables=path, local=local)

    def base(self, app: runtime.ExoApp, sql: str, params: tuple = ()) -> list[tuple]:
        con = sqlite3.connect(app.path)  # a plain connection, as the grader's
        try:
            return con.execute(sql, params).fetchall()
        finally:
            con.close()

    def refused(self, app: runtime.ExoApp, sql: str, phrase: str, params=None) -> None:
        with self.assertRaises(Exception) as caught:
            app.query(sql, params)
        self.assertIn(phrase, str(caught.exception))


class Building(Built):
    def test_reports(self):
        new, port = self.reports["new"], self.reports["port"]
        self.assertEqual(new["tables"], {"folders": 0, "notes": 0, "settings": 2, "timer": 0})
        self.assertEqual(port["tables"], {"folders": 2, "notes": 3, "settings": 2, "timer": 0})
        self.assertEqual(port["created_tables"], ["notebook.settings", "notebook.timer"])
        self.assertEqual(port["foreign_keys"], 2)

    def test_the_pipelines_names(self):
        con = sqlite3.connect(self.layers["port"])
        names = {(t, n) for t, n in con.execute("SELECT type, name FROM sqlite_master")}
        for table in ("folders", "notes", "settings", "timer"):
            self.assertIn(("table", f"_base_{table}"), names)
            for view in (f"_exoapp_ms_{table}", f"_exoapp_rows_{table}", table):
                self.assertIn(("view", view), names)
            for op in ("insert", "update", "delete"):
                self.assertIn(("trigger", f"_exoapp_{op}_{table}"), names)
                self.assertIn(("trigger", f"_exoapp_local_{op}_{table}"), names)
        self.assertIn(("table", "_base_sync_state"), names)
        self.assertIn(("table", "_exoapp_log"), names)
        sql = con.execute("SELECT sql FROM sqlite_master WHERE name = 'notes'").fetchone()[0]
        self.assertTrue(sql.startswith('CREATE VIEW "notes" AS '), sql)
        self.assertEqual([r[1] for r in con.execute("PRAGMA table_info(_exoapp_log)")], ["seq", "op", "tbl", "key", "rid"])
        con.close()

    def test_a_plain_connection_reads_the_stored_form(self):
        con = sqlite3.connect(self.layers["port"])  # no function of ExoApp's registered
        self.assertEqual(con.execute("SELECT id, due, done_at FROM _exoapp_ms_notes ORDER BY id").fetchall(),
                         [(1, ms(2026, 11, 3, 12), 0), (2, ms(2026, 11, 1, 9, 30, 1), 0),
                          (4, 0, ms(2026, 10, 20, 18, 15, 42))])
        with self.assertRaises(sqlite3.OperationalError):  # the agent's views need the layer's functions
            con.execute("SELECT * FROM notes").fetchall()
        con.close()

    def test_the_apps_keys_and_rows_are_kept(self):
        app = self.fresh("port")
        self.assertEqual(self.base(app, "SELECT id, extra FROM _base_notes ORDER BY id"),
                         [(1, "x"), (2, "x"), (3, "x"), (4, "x")])
        self.assertEqual(self.base(app, "SELECT * FROM _base_sync_state ORDER BY note"), [(1, 3), (3, 1), (4, 1)])


class Reading(Built):
    def test_times_as_local_text(self):
        app = self.fresh("port")
        rows = {r["id"]: r for r in app.query("SELECT * FROM notebook.notes")}
        self.assertEqual(sorted(rows), [1, 2, 4])  # the note in the trash is not the user's to see
        self.assertEqual((rows[1]["due"], rows[2]["due"], rows[4]["due"]), ("2026-11-03", "2026-11-01 09:30", 0))
        self.assertEqual((rows[4]["done_at"], rows[1]["done_at"]), ("2026-10-20 18:15:42", 0))
        self.assertEqual(rows[1]["created"], "2026-10-01 09:00:00")
        self.assertNotIn("extra", rows[1])  # left out of the state schema

    def test_a_hidden_column(self):
        app = self.fresh("port")
        self.assertEqual(app.query("SELECT * FROM notebook.folders"), [{"id": 1, "name": "Home"}, {"id": 2, "name": "Work"}])
        self.assertEqual(self.base(app, "SELECT share_token FROM _base_folders"), [(None,), (None,)])
        self.refused(app, "SELECT share_token FROM notebook.folders", "no such column")

    def test_the_clock(self):
        app = self.fresh("new")
        self.assertEqual(app.query("SELECT datetime('now') AS a, datetime('now', 'localtime') AS b, "
                                   "datetime('now', 'utc') AS c, date('now') AS d, current_timestamp AS e")[0],
                         {"a": "2026-10-28 10:00:00", "b": "2026-10-28 10:00:00", "c": "2026-10-28 10:00:00",
                          "d": "2026-10-28", "e": "2026-10-28 10:00:00"})
        stored = self.fresh("new", local=False)
        self.assertEqual(stored.query("SELECT datetime('now') AS a")[0], {"a": NOW_UTC})

    def test_the_stored_form_for_the_pipelines_writers(self):
        app = self.fresh("port", local=False)
        rows = app.query("SELECT id, due FROM notebook.notes ORDER BY id")
        self.assertEqual(rows[0], {"id": 1, "due": ms(2026, 11, 3, 12)})
        res = app.query("INSERT INTO notebook.notes (title, due, folder) VALUES ('Stored', ?, 1)", [ms(2026, 12, 1, 12)])
        self.assertEqual(self.base(app, "SELECT due, created FROM _base_notes WHERE id = ?", (res["results"][0]["id"],)),
                         [(ms(2026, 12, 1, 12), NOW_MS)])


class Writing(Built):
    def test_a_new_row(self):
        for mode in ("new", "port"):
            with self.subTest(mode=mode):
                app = self.fresh(mode)
                if mode == "new":
                    self.assertEqual(app.query("INSERT INTO notebook.folders (name) VALUES ('Home')"),
                                     {"rows_changed": 1, "results": [{"id": 1}]})
                res = app.query("INSERT INTO notebook.notes (title, due, folder) VALUES ('Fix the sink', "
                                "'2026-11-05 18:05', 1)")
                key = res["results"][0]["id"]
                self.assertEqual(res["rows_changed"], 1)
                self.assertEqual(self.base(app, "SELECT slug, due, done, done_at, created, locked, trashed FROM "
                                                "_base_notes WHERE id = ?", (key,)),
                                 [("fix-the-sink", ms(2026, 11, 5, 18, 5, 1), 0, 0, NOW_MS, 0, 0)])
                self.assertEqual(app.query("SELECT due, created FROM notebook.notes WHERE id = ?", [key]),
                                 [{"due": "2026-11-05 18:05", "created": "2026-10-28 10:00:00"}])
                token = self.base(app, "SELECT share_token FROM _base_folders WHERE id = 1")[0][0]
                if mode == "new":
                    self.assertRegex(token, r"^[0-9a-f-]{36}$")  # filled by the app, hidden from the agent

    def test_refusals(self):
        cases = [
            ("INSERT INTO notebook.notes (title, done) VALUES ('x', 1)", "done is set after the row exists"),
            ("INSERT INTO notebook.notes (due) VALUES ('2026-11-03')", "notes.R1: A note has a title."),
            ("INSERT INTO notebook.notes (title, folder) VALUES ('y', 99)", "notes.R2:"),
            ("INSERT INTO notebook.notes (title, due) VALUES ('z', 'next friday')", "due takes your local time"),
            ("INSERT INTO notebook.notes (title, due) VALUES ('z', 1793736000000)", "due takes your local time"),
            ("INSERT INTO notebook.notes (title, due) VALUES ('z', '2026-02-30')", "due takes your local time"),
            ("UPDATE notebook.notes SET created = 0", "created cannot be changed: ExoApp fills it"),
            ("UPDATE notebook.notes SET title = 'Rent' WHERE id = 2", "notes.access:"),
            ("DELETE FROM notebook.notes WHERE id = 2", "notes.access:"),
            ("INSERT INTO notebook.folders (name) VALUES ('Home')", "folders.R1:"),
            ("INSERT INTO notebook.folders (name, share_token) VALUES ('W', 'x')", "has no column named share_token"),
            ("UPDATE notebook.settings SET value = 'color' WHERE key = 'sort'", "sort takes `title` or `due`"),
            ("UPDATE notebook.settings SET key = 'order' WHERE key = 'sort'", "key cannot be changed"),
            ("INSERT INTO notebook.settings (key, value) VALUES ('x', 'y')",
             "does not add rows to notebook.settings: settings.C1: the settings are the app's own keys"),
            ("DELETE FROM notebook.settings", "does not delete rows of notebook.settings"),
            ("INSERT INTO notebook.timer (note, ends_at) VALUES (1, '2026-10-28 09:00')", "timer.R1:"),
            ("SELECT * FROM notebook._base_notes", "only the tables listed"),
            ("SELECT * FROM notebook._exoapp_ms_notes", "only the tables listed"),
            ("SELECT * FROM notebook._exoapp_log", "only the tables listed"),
            ("DELETE FROM notebook._base_notes", "only the tables listed"),
            ("DROP VIEW notebook.notes", "structure cannot be changed"),
            ("PRAGMA notebook.table_info(notes)", "structure cannot be changed"),
            ("SELECT 1; SELECT 2", "one statement per call"),
        ]
        app = self.fresh("port")
        for sql, phrase in cases:
            with self.subTest(sql=sql):
                self.refused(app, sql, phrase)
        self.assertEqual(len(app.query("SELECT * FROM notebook.notes")), 3)  # nothing of a refused write is kept

    def test_effects(self):
        app = self.fresh("port")
        app.query("UPDATE notebook.notes SET done = 1 WHERE id = 1")
        self.assertEqual(app.query("SELECT done_at FROM notebook.notes WHERE id = 1"), [{"done_at": "2026-10-28 10:00:00"}])
        app.query("UPDATE notebook.notes SET done = 0, title = 'Call the electrician' WHERE id = 1")
        self.assertEqual(app.query("SELECT done_at, slug FROM notebook.notes WHERE id = 1"),
                         [{"done_at": 0, "slug": "call-the-electrician"}])
        before = self.base(app, "SELECT due FROM _base_notes WHERE id = 1")
        app.query("UPDATE notebook.notes SET title = 'Plumber' WHERE id = 1")
        self.assertEqual(self.base(app, "SELECT due FROM _base_notes WHERE id = 1"), before)  # a time left alone
        app.query("UPDATE notebook.notes SET due = NULL WHERE id = 1")
        self.assertEqual(self.base(app, "SELECT due FROM _base_notes WHERE id = 1"), [(0,)])  # NULL in a change: none

    def test_deleting_follows_the_app_and_its_foreign_keys(self):
        for mode in ("new", "port"):
            with self.subTest(mode=mode):
                app = self.fresh(mode)
                if mode == "new":
                    app.query("INSERT INTO notebook.folders (name) VALUES ('Home')")
                    app.query("INSERT INTO notebook.notes (title, folder) VALUES ('a', 1)")
                app.query("INSERT INTO notebook.timer (note, ends_at) VALUES (1, '2026-10-28 11:00')")
                res = app.query("DELETE FROM notebook.folders WHERE id = 1")
                self.assertEqual(res, {"rows_changed": 1, "results": [{"id": 1}]})
                self.assertEqual(self.base(app, "SELECT COUNT(*) FROM _base_notes WHERE folder = 1"), [(0,)])
                self.assertEqual(app.query("SELECT * FROM notebook.timer"), [])
                if mode == "port":  # the app's own key cascades to a table the state schema leaves out
                    self.assertEqual(self.base(app, "SELECT * FROM _base_sync_state"), [(4, 1)])

    def test_the_apps_foreign_keys_refuse_a_missing_row(self):
        app = self.fresh("port")
        self.assertRaisesRegex(Exception, "names no row of notebook.notes", app.as_app,
                               "INSERT INTO notebook.sync_state (note) VALUES (77)")
        self.assertEqual(app.as_app("UPDATE notebook.notes SET locked = 1 WHERE id = 1"), 1)  # the app's own write
        self.refused(app, "UPDATE notebook.notes SET title = 'x' WHERE id = 1", "notes.access:")

    def test_keys(self):
        app = self.fresh("new")
        self.assertEqual(app.query("SELECT * FROM notebook.settings ORDER BY key"),
                         [{"key": "show_done", "value": "true"}, {"key": "sort", "value": "due"}])
        self.assertEqual(app.query("UPDATE notebook.settings SET value = 'title' WHERE key = 'sort'"),
                         {"rows_changed": 1, "results": [{"key": "sort"}]})

    def test_a_runtime_table_without_a_key(self):
        app = self.fresh("port")
        heard = []
        app.on_runtime("timer", lambda op, rid: heard.append(op))
        self.assertEqual(app.query("INSERT INTO notebook.timer (note, ends_at) VALUES (1, '2026-10-28 11:00')"),
                         {"rows_changed": 1, "results": [{}]})
        app.query("INSERT INTO notebook.timer (note, ends_at) VALUES (2, '2026-10-28 12:30')")  # stops the one running
        self.assertEqual(app.query("SELECT * FROM notebook.timer"),
                         [{"note": 2, "ends_at": "2026-10-28 12:30:00", "started": "2026-10-28 10:00:00"}])
        self.assertEqual(self.base(app, "SELECT * FROM _base_timer"),
                         [(2, "2026-10-28T19:30:00.000Z", "2026-10-28T17:00:00.000Z")])
        self.refused(app, "UPDATE notebook.timer SET ends_at = '2026-10-29 09:00'",
                     "does not change rows of notebook.timer")
        app.query("DELETE FROM notebook.notes WHERE id = 1")  # nothing to stop: the timer is on note 2
        self.assertEqual(app.query("DELETE FROM notebook.timer"), {"rows_changed": 1, "results": [{}]})
        self.assertEqual(heard, ["INSERT", "DELETE", "INSERT", "DELETE"])

    def test_trial(self):
        out = runtime.trial(self.layers["port"], ["UPDATE notebook.notes SET done = 1 WHERE id = 1",
                                                  "INSERT INTO notebook.notes (due) VALUES ('2026-11-03')"],
                            now_utc=NOW_UTC)
        self.assertEqual([o["taken"] for o in out["outcomes"]], [True, False])
        self.assertEqual(out["outcomes"][1]["id"], "notes.R1")
        self.assertEqual(out["changed"], {"notes": {"added": [], "removed": [], "changed": {
            "[1]": {"done": [0, 1], "done_at": [0, NOW_MS]}}}})
        self.assertEqual(self.base(runtime.ExoApp(None, now_utc=NOW_UTC, tables=self.layers["port"]),
                                   "SELECT done FROM _base_notes WHERE id = 1"), [(0,)])  # the layer itself is untouched

    def test_a_class_that_builds_from_a_user_database(self):
        cls = runtime.ExoApp.configured(NOTEBOOK / "test-1.md", self.compiled_file(), ZONE)
        app = cls(self.app_db, self.dir / f"work{self.n}", now_utc=NOW_UTC)
        self.assertEqual(app.counts["notes"], 3)
        self.assertEqual(app.query("SELECT COUNT(*) AS n FROM notebook.notes"), [{"n": 3}])

    def compiled_file(self) -> Path:
        path = self.dir / "test-1.compiled.json"
        compiled.save(artifact(self.schema), path)
        return path


class Docs(Built):
    def test_the_agents_description(self):
        app = self.fresh("port")
        self.assertEqual([t["name"] for t in app.show_table_descriptions("notebook")],
                         ["notebook.folders", "notebook.notes", "notebook.settings", "notebook.timer"])
        doc = app.show_table_doc("notebook", "notes")
        self.assertEqual(doc["changes"][1]["id"], "notes.C2")
        self.assertEqual(doc["rules"][0], {"id": "notes.R1", "text": "A note has a title."})
        due = next(c for c in doc["columns"] if c["name"] == "due")
        self.assertIn("'YYYY-MM-DD' for a day, 'YYYY-MM-DD HH:MM' for a day and a time", due["type"])
        self.assertIn("0 is not equal to the text '0'", due["type"])
        text = json.dumps(app.meta["description"])
        for gone in ("basis", "src/notes.py", "unverified", "share_token"):
            self.assertNotIn(gone, text)
        self.assertEqual(app.show_table_doc("notebook", "notebook.settings")["keys"][0]["default"], "due")
        self.assertRaisesRegex(Exception, "no table", app.show_table_doc, "notebook", "nope")

    def test_marks_are_left_out_of_the_description(self):
        text = (NOTEBOOK / "test-1.md").read_text().replace("the folder's name |", "the folder's name "
                                                                                    "[unverified: unique?] |")
        desc = describe.describe(notebook_schema(text))
        self.assertNotIn("unverified", json.dumps(desc))
        self.assertIn("the folder's name", describe.render(desc))

    def test_legacy_shapes(self):
        schema, ann = legacy.shapes(self.layers["port"])
        self.assertEqual(schema["notes"]["columns"]["folder"]["fk"], "folders.id")
        self.assertTrue(schema["notes"]["columns"]["id"]["pk"])
        self.assertTrue(schema["notes"]["columns"]["extra"]["hidden_on_purpose"])
        self.assertTrue(schema["folders"]["columns"]["share_token"]["hidden_on_purpose"])
        self.assertEqual(ann["columns"]["notes.due"]["time_unit"], "epoch_ms")
        self.assertEqual({c: ann["columns"][f"notes.{c}"]["user_write"] for c in ("title", "done", "slug")},
                         {"title": "create_update", "done": "update", "slug": "none"})
        self.assertEqual(ann["tables"]["notes"]["read_predicate"], "trashed = 0")
        self.assertEqual(ann["tables"]["sync_state"]["read_scope"], "none")
        names = legacy.module_names(self.layers["port"])
        self.assertEqual(names["visible_tables"](), ["folders", "notes", "settings", "timer"])
        self.assertEqual(names["utc_ms"](NOW_UTC), NOW_MS)


class Refusing(unittest.TestCase):
    """What keeps a layer from being built: every problem is listed, named by its entry."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="exoapp_refuse_")
        self.out = Path(self.tmp.name) / "tables.db"

    def tearDown(self):
        self.tmp.cleanup()

    def problems(self, schema: S.StateSchema, art: dict, **kw) -> list[str]:
        try:
            layer.build(schema, art, self.out, zone=ZONE, **kw)
        except layer.BuildError as e:
            self.assertFalse(self.out.exists())
            return e.problems
        self.fail("built")

    def changed(self, key: str, path: tuple, value) -> dict:
        sql = notebook_sql()
        node = sql[key]
        for k in path[:-1]:
            node = node[k]
        if value is None:
            del node[path[-1]]
        else:
            node[path[-1]] = value
        return sql

    def test_entries(self):
        schema = notebook_schema()
        cases = [
            (self.changed("check notes.R1", ("checks", 0, "refuse_when"), "NEW.titel IS NULL"),
             "entry notes.R1 (_exoapp_ms_notes, INSERT): no such column: NEW.titel"),
            (self.changed("fill notes.slug", ("insert",), "note_slugg(NEW.title)"),
             "entry notes.slug (_exoapp_ms_notes, INSERT): no such function: note_slugg"),
            (self.changed("effect notes.C2", ("effects", 0, "do"), ["UPDATE notes SET done_at = 1 WHERE"]),
             "entry notes.C2 (_exoapp_ms_notes, UPDATE): near \";\": syntax error"),
            (self.changed("fill notes.created", ("insert",), "strftime('%s', 'now') * 1000"),
             "fill notes.created: insert reads SQL's own clock"),
            (self.changed("access notes.access", ("read",), "note_slug(title) IS NOT NULL"),
             "access notes.access: read calls note_slug"),
            (self.changed("effect timer.C1", ("effects", 0, "do"), ["DELETE FROM _exoapp_ms_timer"]),
             "writes _exoapp_ms_timer, which is not one of the app's tables"),
            (self.changed("check notes.R2", ("checks", 0, "refuse_when"), "{row} IS NULL"), "uses {row}"),
            (self.changed("effect notes.C1", ("takes", "INSERT"), ["slug"]), "'slug', which is not a column the user sets"),
            ({k: v for k, v in notebook_sql().items() if k != "fill notes.created"}, "fill notes.created: no SQL yet"),
        ]
        for sql, phrase in cases:
            with self.subTest(phrase=phrase):
                found = self.problems(schema, artifact(schema, sql))
                self.assertTrue(any(phrase in p for p in found), found)

    def test_not_frozen_unless_a_draft(self):
        schema = notebook_schema()
        self.assertTrue(all("not frozen" in p for p in self.problems(schema, artifact(schema, frozen=False))))
        layer.build(schema, artifact(schema, frozen=False), self.out, zone=ZONE, require_frozen=False)
        self.assertTrue(self.out.exists())

    def test_an_entry_written_for_another_text(self):
        old = notebook_schema()
        new = notebook_schema((NOTEBOOK / "test-1.md").read_text().replace("A note has a title.",
                                                                           "A note has a title of one line."))
        self.assertIn("check notes.R1: written for another text of the item; write it again from the current text",
                      self.problems(new, artifact(old)))

    def test_a_mark_left(self):
        text = (NOTEBOOK / "test-1.md").read_text().replace("A note has a title.",
                                                            "A note has a title [unverified: can it be blank?].")
        schema = notebook_schema(text)
        found = self.problems(schema, artifact(schema))
        self.assertEqual(len(found), 1)
        self.assertIn("[unverified: can it be blank?] is left", found[0])

    def test_the_guides_type_cannot_store_a_day_in_epoch_ms(self):
        text = (NOTEBOOK / "test-1.md").read_text().replace(
            "time (epoch ms; day or moment; day at 12:00; moment at :01; none 0)", "time (epoch ms; day or moment)")
        schema = notebook_schema(text)
        self.assertTrue(any("notebook.notes.due: a day alone in epoch ms needs the local time" in p
                            for p in self.problems(schema, artifact(schema))))

    def test_a_port_needs_whole_data(self):
        schema = notebook_schema()
        db = Path(self.tmp.name) / "dangling.db"
        make_app_db(db, dangling=True)
        self.assertTrue(any("name a row that is not there" in p
                            for p in self.problems(schema, artifact(schema), source_db=db)))
        db = Path(self.tmp.name) / "required.db"
        make_app_db(db, required_extra=True)
        self.assertTrue(any("notebook.notes.extra: the app's storage needs it on a new row" in p
                            for p in self.problems(schema, artifact(schema), source_db=db)))


class CommandLine(unittest.TestCase):
    def test_check_and_skeleton(self):
        cli = HERE.parent / "cli.py"
        run = subprocess.run([sys.executable, "-I", str(cli), "check", str(NOTEBOOK / "test-1.md")],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("4 tables", run.stdout)
        run = subprocess.run([sys.executable, "-I", str(cli), "check", str(HERE / "fixtures" / "broken.md")],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("line 8:", run.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "c.json"
            run = subprocess.run([sys.executable, "-I", str(cli), "skeleton", str(NOTEBOOK / "test-1.md"), "-o",
                                  str(out)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            art = json.loads(out.read_text())
            self.assertEqual(len(art["entries"]), len(compiled.items(notebook_schema())))
            self.assertTrue(all(e["sql"] is None and e["frozen"] is False for e in art["entries"]))


class SqlText(unittest.TestCase):
    def test_tables_named_plainly_read_the_stored_rows(self):
        from exoapp import sqltext
        names = {n: f"_base_{n}" for n in ("tasks", "alarms", "tags")}
        cases = {
            "SELECT t._id FROM tasks t, alarms WHERE alarms.task = t._id AND x = 'FROM tasks'":
                "SELECT t._id FROM \"_base_tasks\" t, \"_base_alarms\" WHERE \"_base_alarms\".task = t._id AND "
                "x = 'FROM tasks'",
            "INSERT INTO tasks (title) VALUES ('a')": "INSERT INTO \"_base_tasks\" (title) VALUES ('a')",
            "UPDATE OR IGNORE tags SET name = (SELECT 1 FROM tags g WHERE g.task = tags.task)":
                "UPDATE OR IGNORE \"_base_tags\" SET name = (SELECT 1 FROM \"_base_tags\" g WHERE "
                "g.task = \"_base_tags\".task)",
            "SELECT 1 WHERE NEW.task IN tasks AND y IN (1, 2)": "SELECT 1 WHERE NEW.task IN \"_base_tasks\" AND y IN (1, 2)",
            "SELECT * FROM json_each(NEW.ids) j JOIN tasks ON tasks._id = j.value":
                "SELECT * FROM json_each(NEW.ids) j JOIN \"_base_tasks\" ON \"_base_tasks\"._id = j.value",
            "SELECT main.tasks.x FROM tasks": "SELECT main.tasks.x FROM \"_base_tasks\"",
        }
        for sql, want in cases.items():
            self.assertEqual(sqltext.rewrite_tables(sql, names), want)
        self.assertEqual(sqltext.function_calls("SELECT exoapp_now('epoch ms') WHERE x IN (1) AND EXISTS (SELECT 1)"),
                         {"exoapp_now"})
        self.assertEqual(sqltext.clock_uses("SELECT datetime('now', 'localtime'), CURRENT_DATE, 'nowhere'"),
                         ["'now'", "'localtime'", "CURRENT_DATE"])
        self.assertEqual(sqltext.statements("UPDATE a SET x = ';'; DELETE FROM b"), ["UPDATE a SET x = ';'",
                                                                                   "DELETE FROM b"])
        self.assertEqual(sqltext.replace_word("x = {row} AND y = '{row}'", "{row}", "5"), "x = 5 AND y = '{row}'")


if __name__ == "__main__":
    unittest.main()
