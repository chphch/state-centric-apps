"""Tests of which row each statement of the built layer sees (layer._stored_bodies, prompts.CONVENTIONS), of columns
the access line hides read inside the layer, of the order effects run in and the overlaps a traced build finds
(layer.trace_overlaps, testing.test), of the primary keys and links in the agent's docs (describe.py), and of
change examples that expect a refusal (examples.py). The test app is the notebook fixture with a few sentences
added here. Standard library only:

    python3 -m unittest discover -s experiments/shared/exoapp/tests -p 'test_rows.py' -v      (from the dataact folder)
"""
from __future__ import annotations

import unittest

raise unittest.SkipTest("tests the SQLite layer on the v1 state schema format, which schema.py no longer reads; "
                        "run it from git tag exoapp-v1 (the PostgreSQL compiler replaces this layer)")

import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
sys.path.insert(0, str(HERE))
from exoapp import compiled, describe, examples, layer, prompts, runtime, testing  # noqa: E402
from exoapp import schema as S  # noqa: E402
from test_layer import NOTEBOOK, NOW_UTC, ZONE, make_app_db, notebook_sql  # noqa: E402

ADDED = {  # after the line that starts with the key, these lines
    "- `folders.C1`": ["- `folders.C10` Renaming a folder marks its token as renamed.",
                       "- `folders.C2` Adding a folder names its token after the folder; renaming it marks the token."],
    "- `folders.R1`": ["- `folders.R2` A folder whose token is still secret is not deleted, and a rename keeps the token."],
    "- `notes.R2`": ["- `notes.R3` done is 0 or 1.", "- `notes.R4` A note's short name follows its title."],
}
SQL = {
    "check notes.R3": {"checks": [
        {"ops": ["INSERT", "UPDATE"], "refuse_when": "NEW.done IS NULL OR NEW.done NOT IN (0, 1)"},
        # the row to be stored: the fill of created applied, and no key yet
        {"ops": ["INSERT"], "refuse_when": "NEW.created IS NULL OR NEW.created = 0 OR NEW.id IS NOT NULL"}]},
    "check notes.R4": {"checks": [
        {"ops": ["UPDATE"], "phase": "before", "refuse_when": "NEW.slug IS NOT OLD.slug"},  # the write as given
        {"ops": ["UPDATE"], "phase": "after", "refuse_when": "NEW.title IS NOT OLD.title AND NEW.slug IS OLD.slug"}]},
    "effect folders.C2": {"effects": [
        {"op": "INSERT", "phase": "after", "do": ["UPDATE folders SET share_token = 'tok-' || NEW.id WHERE id = NEW.id"]},
        {"op": "UPDATE", "phase": "after",
         "do": ["UPDATE folders SET share_token = 'two' WHERE rowid = {row} AND NEW.name IS NOT OLD.name"]}]},
    "effect folders.C10": {"effects": [
        {"op": "UPDATE", "phase": "after",
         "do": ["UPDATE folders SET share_token = 'ten' WHERE rowid = {row} AND NEW.name IS NOT OLD.name"]}]},
    "check folders.R2": {"checks": [
        {"ops": ["DELETE"], "refuse_when": "OLD.share_token LIKE 'secret%'"},
        {"ops": ["UPDATE"], "refuse_when": "NEW.share_token IS NOT OLD.share_token"},
        {"ops": ["UPDATE"], "phase": "after", "refuse_when": "OLD.share_token LIKE 'forbid%'"}]},
}


def rows_schema() -> S.StateSchema:
    lines = []
    for line in (NOTEBOOK / "test-1.md").read_text(encoding="utf-8").splitlines():
        lines.append(line)
        for start, more in ADDED.items():
            if line.startswith(start):
                lines += more
    return S.parse("\n".join(lines) + "\n", path=NOTEBOOK / "test-1.md")


def rows_artifact(schema: S.StateSchema, extra: dict | None = None) -> dict:
    return compiled.with_sql(compiled.skeleton(schema), {**notebook_sql(), **SQL, **(extra or {})}, frozen=True)


class Rows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="exoapp_rows_")
        cls.dir = Path(cls.tmp.name)
        cls.schema = rows_schema()
        cls.app_db = cls.dir / "app.db"
        make_app_db(cls.app_db)
        cls.new = cls.dir / "new.db"
        layer.build(cls.schema, rows_artifact(cls.schema), cls.new, zone=ZONE)
        cls.port = cls.dir / "port.db"  # the tokens kept behind the views, to see that none leaks
        layer.build(cls.schema, rows_artifact(cls.schema), cls.port, zone=ZONE, source_db=cls.app_db,
                    blank_hidden=False)
        cls.traced = cls.dir / "traced.db"
        layer.build(cls.schema, rows_artifact(cls.schema), cls.traced, zone=ZONE, trace=True)
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def fresh(self, built: Path) -> runtime.ExoApp:
        type(self).n += 1
        path = self.dir / f"copy.{self.n}.db"
        shutil.copy(built, path)
        return runtime.ExoApp(None, now_utc=NOW_UTC, tables=path)

    def base(self, app: runtime.ExoApp, sql: str, params: tuple = ()) -> list[tuple]:
        con = sqlite3.connect(app.path)
        try:
            rows = con.execute(sql, params).fetchall()
            con.commit()
            return rows
        finally:
            con.close()

    def test_an_insert_is_checked_as_it_will_be_stored(self):
        app = self.fresh(self.new)
        app.query("INSERT INTO notebook.folders (name) VALUES ('Home')")
        # done and created are left out of the write: the check sees their fills (0, the clock), and no key yet
        app.query("INSERT INTO notebook.notes (title, folder) VALUES ('Buy milk', 1)")
        self.assertEqual(self.base(app, "SELECT title, done FROM _base_notes"), [("Buy milk", 0)])
        # the table does not hold the new row yet: folders.R1 finds no other folder with the name
        app.query("INSERT INTO notebook.folders (name) VALUES ('Work')")
        with self.assertRaises(Exception) as caught:
            app.query("INSERT INTO notebook.folders (name) VALUES ('Work')")
        self.assertIn("folders.R1", str(caught.exception))

    def test_after_an_insert_new_has_its_key(self):
        app = self.fresh(self.new)
        res = app.query("INSERT INTO notebook.folders (name) VALUES ('Trips')")
        fid = res["results"][0]["id"]
        self.assertEqual(self.base(app, "SELECT share_token FROM _base_folders WHERE id = ?", (fid,)), [(f"tok-{fid}",)])
        self.assertEqual(self.base(app, "SELECT COUNT(*) FROM _exoapp_new_folders"), [(0,)])  # the scratch row goes

    def test_an_update_before_sees_the_write_and_after_the_stored_row(self):
        app = self.fresh(self.new)
        app.query("INSERT INTO notebook.notes (title) VALUES ('Buy milk')")
        # slug is refilled when the title changes: notes.R4's before check sees the write (slug as it was), its
        # after check the stored row (slug made again)
        app.query("UPDATE notebook.notes SET title = 'Buy oat milk' WHERE title = 'Buy milk'")
        self.assertEqual(self.base(app, "SELECT slug FROM _base_notes"), [("buy-oat-milk",)])

    def test_effects_run_by_id(self):
        app = self.fresh(self.new)
        app.query("INSERT INTO notebook.folders (name) VALUES ('Home')")
        app.query("UPDATE notebook.folders SET name = 'House' WHERE name = 'Home'")
        # folders.C10 is above folders.C2 in the file, and runs after it: its value is left
        self.assertEqual(self.base(app, "SELECT share_token FROM _base_folders"), [("ten",)])
        self.assertEqual([e.id for e in compiled.tables(self.schema, rows_artifact(self.schema))["folders"].effects
                          if e.op == "UPDATE"], ["folders.C2", "folders.C10"])

    def test_checks_read_hidden_columns_without_showing_them(self):
        app = self.fresh(self.port)
        self.base(app, "UPDATE _base_folders SET share_token = 'secret-42' WHERE id = 1")
        with self.assertRaises(Exception) as caught:
            app.query("DELETE FROM notebook.folders WHERE id = 1")
        self.assertIn("folders.R2", str(caught.exception))
        self.assertNotIn("secret-42", str(caught.exception))
        # a rename: the before check reads the token as given (the old one), the after check the old row's
        app.query("UPDATE notebook.folders SET name = 'Office' WHERE id = 2")
        self.assertEqual(self.base(app, "SELECT name, share_token FROM _base_folders WHERE id = 2"), [("Office", "ten")])
        # OLD in phase after is the row before the write, though the effects changed the token since
        self.base(app, "UPDATE _base_folders SET share_token = 'forbid-1' WHERE id = 2")
        with self.assertRaises(Exception) as caught:
            app.query("UPDATE notebook.folders SET name = 'Desk' WHERE id = 2")
        self.assertIn("folders.R2", str(caught.exception))
        self.assertNotIn("forbid-1", str(caught.exception))
        self.assertEqual(self.base(app, "SELECT name, share_token FROM _base_folders WHERE id = 2"),
                         [("Office", "forbid-1")])
        with self.assertRaises(Exception):
            app.query("SELECT * FROM notebook._exoapp_old_folders")

    def test_a_report_may_not_read_a_hidden_column(self):
        extra = {"effect folders.C10": {"effects": [{"op": "DELETE", "phase": "instead",
                                                      "do": ["DELETE FROM folders WHERE id = OLD.id"],
                                                      "report": "OLD.share_token"}]}}
        with self.assertRaises(layer.BuildError) as caught:
            layer.build(self.schema, rows_artifact(self.schema, extra), self.dir / "leak.db", zone=ZONE)
        self.assertIn("report reads a column", "\n".join(caught.exception.problems))

    def test_a_traced_layer_finds_two_changes_writing_one_column(self):
        app = self.fresh(self.traced)
        app.query("INSERT INTO notebook.folders (name) VALUES ('Home')")
        # folders.C2 names the new folder's token, which the fill gave it a moment before
        self.assertEqual([(o["column"], o["changes"]) for o in layer.trace_overlaps(app.path)],
                         [("share_token", ["fill folders.share_token", "folders.C2"])])
        app.query("UPDATE notebook.folders SET name = 'House' WHERE name = 'Home'")
        found = layer.trace_overlaps(app.path)
        self.assertEqual([(o["table"], o["column"], o["changes"], o["same_value"]) for o in found],
                         [("folders", "share_token", ["folders.C2", "folders.C10"], False)])
        self.assertEqual(layer.trace_overlaps(app.path), [])  # read once, then cleared

    def test_a_fill_that_does_a_changes_work_is_caught(self):
        # the fill of done_at stamps it when done changes, which notes.C2 already does after the write: the work
        # runs twice (or the change finds it done), and the test report says so
        extra = {"fill notes.done_at": {"insert": "0", "update": {
            "set": "CASE WHEN NEW.done = 1 THEN exoapp_now('epoch ms') ELSE 0 END", "when": "NEW.done IS NOT OLD.done"}}}
        mark = {"id": "notes.C2#1", "item": "notes.C2", "kind": "change",
                "source_sha256": next(s.text.sha256 for s in self.schema.statements() if s.id == "notes.C2"),
                "now": examples.NOW_LOCAL, "given": {"notebook.notes": [{"id": 4, "title": "Gym", "done": 0}]},
                "write": "UPDATE notebook.notes SET done = 1 WHERE id = 4", "expect": "accept", "by": None,
                "after": {"notebook.notes": [{"id": 4, "done": 1, "done_at": "2026-10-28 10:00:00"}]}, "why": "",
                "check": "ok", "note": ""}
        report = testing.test(self.schema, rows_artifact(self.schema, extra), [mark], zone=ZONE, n_random=0,
                              work=self.dir / "fill_run")
        self.assertEqual(report["checked_failures"], [])  # the row is right: the double work hides in it
        self.assertIn(("done_at", ["fill notes.done_at", "notes.C2"]),
                      [(o["column"], o["changes"]) for o in report["effect_overlaps"]])
        self.assertTrue(report["developer_items"][0].startswith("the fill notes.done_at and notes.C2 both write"),
                        report["developer_items"])
        # without the copy, nothing is reported for done_at
        clean = testing.test(self.schema, rows_artifact(self.schema), [mark], zone=ZONE, n_random=0,
                             work=self.dir / "fill_run_clean")
        self.assertNotIn("done_at", [o["column"] for o in clean["effect_overlaps"]])

    def test_the_test_report_lists_overlaps_as_developer_items(self):
        rename = {"id": "folders.C2#1", "item": "folders.C2", "kind": "change",
                  "source_sha256": next(s.text.sha256 for s in self.schema.statements() if s.id == "folders.C2"),
                  "now": examples.NOW_LOCAL, "given": {"notebook.folders": [{"id": 1, "name": "Home"}]},
                  "write": "UPDATE notebook.folders SET name = 'House' WHERE id = 1", "expect": "accept", "by": None,
                  "after": {"notebook.folders": [{"id": 1, "name": "House", "share_token": "ten"}]}, "why": "",
                  "check": "ok", "note": ""}
        report = testing.test(self.schema, rows_artifact(self.schema), [rename], zone=ZONE, n_random=5,
                              work=self.dir / "test_run")
        self.assertEqual(report["checked_failures"], [])
        self.assertIn(("share_token", ["folders.C2", "folders.C10"]),
                      [(o["column"], o["changes"]) for o in report["effect_overlaps"]])
        self.assertTrue(any("folders.C10's is left" in item for item in report["developer_items"]))


class Docs(unittest.TestCase):
    """The agent's docs give each primary key and each link, as the hand-written docs do."""

    def test_keys_and_links(self):
        tmp = tempfile.TemporaryDirectory(prefix="exoapp_docs_")
        self.addCleanup(tmp.cleanup)
        schema = rows_schema()
        app_db = Path(tmp.name) / "app.db"
        make_app_db(app_db)
        for source in (None, app_db):
            out = Path(tmp.name) / f"{'port' if source else 'new'}.db"
            layer.build(schema, rows_artifact(schema), out, zone=ZONE, source_db=source)
            app = runtime.ExoApp(None, now_utc=NOW_UTC, tables=out)
            notes = {c["name"]: c for c in app.show_table_doc("notebook", "notes")["columns"]}
            self.assertTrue(notes["id"]["type"].endswith("(primary key)"), notes["id"])
            self.assertEqual(notes["folder"]["references"], "notebook.folders.id")
            self.assertNotIn("references", notes["title"])
            folders = {c["name"]: c for c in app.show_table_doc("notebook", "folders")["columns"]}
            self.assertNotIn("share_token", folders)  # hidden
        timer = {c["name"]: c for c in describe.table_doc(describe.describe(schema), "timer")["columns"]}
        self.assertEqual(timer["note"]["references"], "notebook.notes.id")  # "links to notebook.notes": its key
        self.assertIn("(references notebook.notes.id)", describe.render(describe.describe(schema)))

    def test_a_link_by_column_and_to_a_hidden_column(self):
        text = (NOTEBOOK / "test-1.md").read_text(encoding="utf-8").replace(
            "| `note` | integer | user | the note the timer runs on; links to notebook.notes |",
            "| `note` | integer | user | the note the timer runs on, by notes.slug |")
        schema = S.parse(text, path=NOTEBOOK / "test-1.md")
        timer = {c["name"]: c for c in describe.table_doc(describe.describe(schema), "timer")["columns"]}
        self.assertEqual(timer["note"]["references"], "notebook.notes.slug")
        hidden = describe.describe(schema, {"notes": ["slug"]})
        timer = {c["name"]: c for c in describe.table_doc(hidden, "timer")["columns"]}
        self.assertNotIn("references", timer["note"])  # the agent cannot join on a column it does not see


class ChangeExamples(unittest.TestCase):
    """A change's examples are writes the app takes; a refusal is a rule's."""

    def test_the_prompt_asks_a_change_for_writes_taken(self):
        schema = rows_schema()
        prompt, _ = prompts.examples_prompt(schema, "notes.C2", "change", examples.NOW_LOCAL, ZONE)
        self.assertIn('"expect": "accept"', prompt)
        self.assertNotIn('"refuse"', prompt)
        self.assertIn("Write no write the app refuses", prompt)
        rule, _ = prompts.examples_prompt(schema, "notes.R1", "rule", examples.NOW_LOCAL, ZONE)
        self.assertIn('"expect": "refuse" | "accept"', rule)

    def test_a_change_example_that_expects_a_refusal_is_dropped(self):
        schema = rows_schema()
        answer = {"examples": [
            {"given": {}, "write": "UPDATE notebook.settings SET value = 'title' WHERE key = 'sort'", "expect": "accept",
             "after": {"notebook.settings": [{"key": "sort", "value": "title"}]}, "why": "a value changes"},
            {"given": {}, "write": "INSERT INTO notebook.settings (key, value) VALUES ('x', 'y')", "expect": "refuse",
             "why": "settings are not added"}]}

        def model(prompt: str, system: str, effort: str):
            return json.dumps(answer), {"models": ["stand-in"], "effort": effort, "usage": {}, "cost_usd": 0}

        rows: list[dict] = []
        summary = examples.write_examples(schema, rows, call=model, workers=1, only={"settings.C1"}, zone=ZONE)
        self.assertEqual(summary["dropped"], {"settings.C1": 1})
        self.assertEqual([r["expect"] for r in rows], ["accept"])
        # one written before the rule came in is left out where examples are used
        old = dict(rows[0], id="settings.C1#9", expect="refuse", after=None)
        self.assertTrue(examples.misplaced(old))
        self.assertEqual([r["id"] for r in examples.current(schema, rows + [old])], [rows[0]["id"]])


class RemovedItems(unittest.TestCase):
    def test_compiling_drops_the_entry_of_a_removed_item(self):
        from exoapp import compiling
        schema = rows_schema()
        art = compiled.skeleton(schema)
        art["entries"].append({"kind": "check", "id": "notes.R9", "table": "notes", "source": "gone",
                               "source_sha256": "0", "required": True, "sql": None, "tries": [], "frozen": False})

        def model(prompt: str, system: str, effort: str):
            return "{}", {"models": ["stand-in"], "effort": effort, "usage": {}, "cost_usd": 0}

        summary = compiling.compile_items(schema, art, call=model, workers=1, only={"notes.R1"})
        self.assertEqual(summary["removed"], ["check notes.R9"])
        self.assertNotIn("notes.R9", {e["id"] for e in art["entries"]})


if __name__ == "__main__":
    unittest.main()
