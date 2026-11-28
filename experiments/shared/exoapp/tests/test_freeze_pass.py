"""Tests of the generator fixes the 15.13 freeze called for, on the notebook fixture: key families (a Keys row
whose key is a pattern with <table.column> and <one of …> placeholders), writes that point a row at a row the
user cannot see, and artifacts named from the schema file. Standard library only:

    python3 -m unittest discover -s experiments/shared/exoapp/tests -p 'test_freeze_pass.py' -v  (from the dataact folder)
"""
from __future__ import annotations

import unittest

raise unittest.SkipTest("tests the SQLite layer on the v1 state schema format, which schema.py no longer reads; "
                        "run it from git tag exoapp-v1 (the PostgreSQL compiler replaces this layer)")

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
sys.path.insert(0, str(HERE))
from exoapp import basis, compiled, describe, examples, layer, runtime  # noqa: E402
from exoapp import schema as S  # noqa: E402
from test_layer import NOTEBOOK, NOW_UTC, ZONE, make_app_db, notebook_schema, notebook_sql  # noqa: E402

FAMILY_TEXT = (NOTEBOOK / "test-1.md").read_text(encoding="utf-8").replace(
    "| `key` | text, key | app | the setting's name |",
    "| `key` | text, key | user, app | the setting's name: a key below, or a member of a family below |").replace(
    "- `settings.C1` A setting's value is changed; settings are not added or deleted.",
    "- `settings.C1` A setting's value is changed; settings are not added or deleted.\n"
    "- `settings.C2` A member of a key family is added with its value.").replace(
    "| `show_done` | `true` or `false` | `true` | whether done notes are listed |",
    "| `show_done` | `true` or `false` | `true` | whether done notes are listed |\n"
    "| `sort_folder_<folders.id>` | `title` or `due` | none | one folder's own order of its notes |\n"
    "| `view_<one of list, board>_columns` or `view_folder_<folders.id>_columns` | a whole number | none | "
    "how many columns a view shows |")
SQL = {"effect settings.C2": {"takes": {"INSERT": True}},
       "key settings.key.sort_folder_*": {"refuse_when": "NEW.value NOT IN ('title', 'due')"},
       "key settings.key.view_*_columns": {"refuse_when": "NEW.value GLOB '*[^0-9]*' OR NEW.value = ''"}}


def family_schema(text: str = FAMILY_TEXT) -> S.StateSchema:
    return S.parse(text, path=NOTEBOOK / "test-1.md")


def build(out: Path, extra: dict | None = None, source_db: Path | None = None, text: str = FAMILY_TEXT) -> Path:
    schema = family_schema(text)
    art = compiled.with_sql(compiled.skeleton(schema), {**notebook_sql(), **SQL, **(extra or {})}, frozen=True)
    layer.build(schema, art, out, zone=ZONE, source_db=source_db)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="exoapp_freeze_pass_")
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def refused(self, app: runtime.ExoApp, sql: str, phrase: str) -> None:
        with self.assertRaises(Exception) as caught:
            app.query(sql)
        self.assertIn(phrase, str(caught.exception))


class KeyFamilies(Base):
    def test_a_family_is_read_from_its_row(self):
        settings = family_schema().table("settings")
        sort, view = [k for k in settings.keys if k.family]
        self.assertEqual((sort.key, sort.patterns, sort.default), ("sort_folder_*", ["sort_folder_<folders.id>"], None))
        self.assertEqual(view.key, "view_*_columns")
        self.assertEqual(view.patterns, ["view_<one of list, board>_columns", "view_folder_<folders.id>_columns"])
        self.assertEqual(S.key_pattern_parts(view.patterns[0]), ["view_", ("words", "list", "board"), "_columns"])
        self.assertIn("key settings.key.sort_folder_*", {f"{i.kind} {i.id}" for i in compiled.items(family_schema())})
        bad = FAMILY_TEXT.replace("| `sort_folder_<folders.id>` | `title` or `due` | none |",
                                  "| `sort_folder_<folders.nope>` | `title` or `due` | `due` |")
        with self.assertRaises(S.SchemaError) as caught:
            family_schema(bad)
        found = " ".join(p.message for p in caught.exception.problems)
        self.assertIn("its default is none, written without backticks", found)
        self.assertIn("names no column of another table", found)

    def test_members_are_shown_taken_and_checked(self):
        out = build(self.dir / "new.db")
        app = runtime.ExoApp(None, now_utc=NOW_UTC, tables=out)
        app.query("INSERT INTO notebook.folders (name) VALUES ('Home')")
        fid = app.query("SELECT id FROM notebook.folders")[0]["id"]
        app.query(f"INSERT INTO notebook.settings (key, value) VALUES ('sort_folder_{fid}', 'title')")
        app.query("INSERT INTO notebook.settings (key, value) VALUES ('view_board_columns', '3')")
        app.query(f"INSERT INTO notebook.settings (key, value) VALUES ('view_folder_{fid}_columns', '2')")
        shown = {r["key"]: r["value"] for r in app.query("SELECT key, value FROM notebook.settings")}
        self.assertEqual(shown, {"sort": "due", "show_done": "true", f"sort_folder_{fid}": "title",
                                 "view_board_columns": "3", f"view_folder_{fid}_columns": "2"})
        self.refused(app, "INSERT INTO notebook.settings (key, value) VALUES ('sort_folder_99', 'title')", "its keys")
        self.refused(app, "INSERT INTO notebook.settings (key, value) VALUES ('view_grid_columns', '3')", "its keys")
        self.refused(app, "INSERT INTO notebook.settings (key, value) VALUES ('colour', 'red')", "its keys")
        self.refused(app, f"INSERT INTO notebook.settings (key, value) VALUES ('sort_folder_{fid}', 'due')",
                     "has its row already")
        self.refused(app, "INSERT INTO notebook.settings (key, value) VALUES ('sort', 'title')", "has its row already")
        self.refused(app, f"UPDATE notebook.settings SET value = 'size' WHERE key = 'sort_folder_{fid}'",
                     "settings.key.sort_folder_*")
        self.refused(app, "UPDATE notebook.settings SET value = 'x' WHERE key = 'view_board_columns'",
                     "settings.key.view_*_columns")
        app.query(f"UPDATE notebook.settings SET value = 'due' WHERE key = 'sort_folder_{fid}'")
        # the stored form is plain SQL: a connection with no function of ExoApp's reads the members
        con = sqlite3.connect(out)
        self.assertIn((f"sort_folder_{fid}", "due"), con.execute("SELECT key, value FROM _exoapp_ms_settings").fetchall())
        con.close()

    def test_the_docs_tell_a_family_once(self):
        out = build(self.dir / "docs.db")
        doc = runtime.ExoApp(None, now_utc=NOW_UTC, tables=out).show_table_doc("notebook", "settings")
        self.assertIn("<table.column> in a pattern stands for that column", doc["key_families"])
        family = next(k for k in doc["keys"] if k.get("family"))
        self.assertEqual(family["family"], ["sort_folder_<folders.id>"])
        text = describe.render(describe.describe(family_schema()))
        self.assertEqual(text.count("Key families:"), 1)
        self.assertIn("keys view_<one of list, board>_columns or view_folder_<folders.id>_columns", text)


class UnseenRows(Base):
    def test_a_new_row_cannot_point_at_a_row_the_user_cannot_see(self):
        out = build(self.dir / "new.db")
        app = runtime.ExoApp(None, now_utc=NOW_UTC, tables=out)
        app.query("INSERT INTO notebook.notes (title) VALUES ('Seen')")
        app.query("INSERT INTO notebook.notes (title) VALUES ('Binned')")
        con = sqlite3.connect(out)
        con.execute("UPDATE _base_notes SET trashed = 1 WHERE title = 'Binned'")  # out of the notes' read access
        con.commit()
        seen, binned = (con.execute("SELECT id FROM _base_notes WHERE title = ?", (t,)).fetchone()[0]
                        for t in ("Seen", "Binned"))
        con.close()
        later = "2026-10-28 12:00:00"
        # timer.note links to notebook.notes (its text says so): no timer for a note in the trash
        self.refused(app, f"INSERT INTO notebook.timer (note, ends_at) VALUES ({binned}, '{later}')",
                     "notebook.timer.note names a row of notebook.notes that you cannot see")
        app.query(f"INSERT INTO notebook.timer (note, ends_at) VALUES ({seen}, '{later}')")
        try:  # a number that names no note is not this check's to refuse
            app.query(f"INSERT INTO notebook.timer (note, ends_at) VALUES (999, '{later}')")
        except Exception as e:  # noqa: BLE001
            self.assertNotIn("that you cannot see", str(e))

    def test_a_foreign_key_into_the_read_scope(self):
        app_db = self.dir / "app.db"
        make_app_db(app_db)
        extra = {"access folders.access": {"read": "name <> 'Archive'", "write": None, "hidden": ["share_token"]}}
        out = build(self.dir / "port.db", extra, source_db=app_db)
        con = sqlite3.connect(out)
        con.execute("INSERT INTO _base_folders (id, name) VALUES (9, 'Archive')")
        con.commit()
        con.close()
        app = runtime.ExoApp(None, now_utc=NOW_UTC, tables=out)
        self.refused(app, "INSERT INTO notebook.notes (title, folder) VALUES ('Old', 9)",
                     "notebook.notes.folder names a row of notebook.folders that you cannot see")
        self.refused(app, "UPDATE notebook.notes SET folder = 9 WHERE id = 1", "that you cannot see")
        app.query("INSERT INTO notebook.notes (title, folder) VALUES ('New', 1)")


class Names(Base):
    def test_artifacts_are_named_from_the_schema_file(self):
        text = (NOTEBOOK / "test-1.md").read_text(encoding="utf-8").replace(
            "# Notebook state schema — test-1", "# Notebook state schema — test 1, the second pass")
        path = self.dir / "test-1.h2.md"
        path.write_text(text, encoding="utf-8")
        schema = S.load(path)
        self.assertEqual(schema.version, "test 1, the second pass")
        self.assertEqual(S.stem(schema), "test-1.h2")
        self.assertEqual(examples.path_for(schema), self.dir / "test-1.h2.examples.jsonl")
        self.assertEqual(basis.path_for(schema), self.dir / "test-1.h2.basis.jsonl")
        sys.path.insert(0, str(HERE.parent))
        import cli  # noqa: E402
        self.assertEqual(cli.beside(schema, ".prompts.jsonl"), self.dir / "test-1.h2.prompts.jsonl")
        self.assertEqual(S.stem(notebook_schema()), "test-1")


if __name__ == "__main__":
    unittest.main()
