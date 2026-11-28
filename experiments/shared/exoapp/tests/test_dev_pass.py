"""Tests of the generator fixes the 11.2 developer pass called for, on the notebook fixture: a fill that stores a
user's value as the app does (store), refusal examples that another check refuses first, `given` and `after` that
name a table twice, pin a new row's number or leave out rows the user does not see, a basis judgment made again
when a reference stops resolving, and tries that only fail once built (the dry run, and exoapp_now's form). The
fill that repeats a change's work is test_rows.py's. Standard library only:

    python3 -m unittest discover -s experiments/shared/exoapp/tests -p 'test_dev_pass.py' -v   (from the dataact folder)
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
from exoapp import basis, compiled, compiling, examples, layer, prompts, runtime  # noqa: E402
from exoapp import schema as S  # noqa: E402
from test_layer import NOTEBOOK, NOW_UTC, ZONE, notebook_schema, notebook_sql  # noqa: E402


def build(tmp: Path, extra: dict | None = None, name: str = "new.db") -> Path:
    schema = notebook_schema()
    out = tmp / name
    layer.build(schema, compiled.with_sql(compiled.skeleton(schema), {**notebook_sql(), **(extra or {})}, frozen=True),
                out, zone=ZONE)
    return out


def example(item: str, write: str, expect: str, given: dict | None = None, after: dict | None = None) -> dict:
    schema = notebook_schema()
    sha = next(s.text.sha256 for s in schema.statements() if s.id == item)
    return {"id": f"{item}#1", "item": item, "kind": "rule" if ".R" in item else "change", "source_sha256": sha,
            "now": examples.NOW_LOCAL, "given": given or {}, "write": write, "expect": expect,
            "by": item if expect == "refuse" else None, "after": after, "why": "", "check": "ok", "note": ""}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="exoapp_dev_")
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


class Store(Base):
    def test_a_fill_stores_the_users_value_as_the_app_does(self):
        out = build(self.dir, {"fill notes.title": {"insert": None, "store": "trim(NEW.title)"}})
        app = runtime.ExoApp(None, now_utc=NOW_UTC, tables=out)
        app.query("INSERT INTO notebook.notes (title) VALUES ('  Buy milk  ')")
        app.query("UPDATE notebook.notes SET title = ' Buy oat milk ' WHERE title = 'Buy milk'")
        con = sqlite3.connect(out)
        self.assertEqual(con.execute("SELECT title FROM _base_notes").fetchall(), [("Buy oat milk",)])
        con.close()
        # a fill's insert stays the default of a value the write leaves out, and a fill with no store keeps what
        # the user wrote
        plain = build(self.dir, name="plain.db")
        app = runtime.ExoApp(None, now_utc=NOW_UTC, tables=plain)
        app.query("INSERT INTO notebook.notes (title) VALUES ('  Gym  ')")
        con = sqlite3.connect(plain)
        self.assertEqual(con.execute("SELECT title, done FROM _base_notes").fetchall(), [("  Gym  ", 0)])
        con.close()

    def test_the_fill_prompt_keeps_a_changes_work_out(self):
        schema = notebook_schema()
        prompt, _ = prompts.compile_prompt(schema, prompts.storage_ddl(schema, None), "fill", schema.table("notes"),
                                           "Every column")
        self.assertIn("Never write a change's work here", prompt)
        self.assertIn('"store"', prompt)


class Examples(Base):
    def test_a_refusal_counts_whichever_check_refuses_it(self):
        template = build(self.dir)
        # done is set after the row exists (what notes.C1 takes) before notes.R1 sees the empty title
        r = examples.run(template, example("notes.R1", "INSERT INTO notebook.notes (title, done) VALUES ('', 1)",
                                           "refuse"), self.dir)
        self.assertTrue(r["passed"], r)
        self.assertEqual(r["refused_by"], "what the table takes (notes.C1)")
        r = examples.run(template, example("notes.R1", "INSERT INTO notebook.notes (title) VALUES ('')", "refuse"),
                         self.dir)
        self.assertEqual(r["refused_by"], "notes.R1")

    def test_a_table_named_twice_is_one_table(self):
        template = build(self.dir)
        both = {"notebook.folders": [{"id": 1, "name": "Home"}], "folders": [{"id": 2, "name": "Work"}]}
        r = examples.run(template, example("folders.C1", "UPDATE notebook.folders SET name = 'House' WHERE id = 1",
                                           "accept", both, {"folders": [{"id": 1, "name": "House"}],
                                                            "notebook.folders": [{"id": 2, "name": "Work"}]}),
                         self.dir)
        self.assertTrue(r["passed"], r)
        twice = {"notebook.folders": [{"id": 1, "name": "Home"}], "folders": [{"id": 1, "name": "Work"}]}
        r = examples.run(template, example("folders.C1", "DELETE FROM notebook.folders WHERE id = 1", "accept",
                                           twice), self.dir)
        self.assertIn("holds the row {'id': 1} twice", r["set_up"])
        # the same key twice in the model's JSON keeps both lists
        got = examples._parse('{"examples": [{"given": {"notebook.folders": [{"id": 1}], '
                              '"notebook.folders": [{"id": 2}]}}]}')
        self.assertEqual(got["examples"][0]["given"]["notebook.folders"], [{"id": 1}, {"id": 2}])

    def test_a_new_rows_number_is_not_compared(self):
        template = build(self.dir)
        given = {"notebook.folders": [{"id": 7, "name": "Home"}]}
        r = examples.run(template, example("folders.C1", "INSERT INTO notebook.folders (name) VALUES ('Trips')",
                                           "accept", given, {"notebook.folders": [{"id": 7, "name": "Home"},
                                                                                  {"id": 99, "name": "Trips"}]}),
                         self.dir)
        self.assertTrue(r["passed"], r)
        # a row that names the new row is compared with the number it got (parents first)
        path = self.dir / "linked.db"
        shutil.copy(template, path)
        app = runtime.ExoApp(None, now_utc=NOW_UTC, tables=path)
        app.query("INSERT INTO notebook.folders (name) VALUES ('Trips')")
        fid = app.query("SELECT id FROM notebook.folders")[0]["id"]
        app.query(f"INSERT INTO notebook.notes (title, folder) VALUES ('Pack', {fid})")
        meta = runtime.read_meta(path)
        after = {"notebook.notes": [{"title": "Pack", "folder": 50}], "notebook.folders": [{"id": 50, "name": "Trips"}]}
        self.assertEqual(examples.compare_after(path, after, meta, {}), [])
        wrong = {"notebook.notes": [{"title": "Pack", "folder": 51}], "notebook.folders": [{"id": 50, "name": "Trips"}]}
        self.assertTrue(examples.compare_after(path, wrong, meta, {}))
        # the writer leaves the number out of a new row no other row names
        schema = notebook_schema()
        after = {"notebook.folders": [{"id": 99, "name": "Trips"}]}
        self.assertEqual(examples._unpin(schema, {}, after, {"folders": ["id"]}), 1)
        self.assertEqual(after, {"notebook.folders": [{"name": "Trips"}]})

    def test_rows_the_user_does_not_see_need_not_be_expected(self):
        template = build(self.dir)
        given = {"notebook.notes": [{"id": 1, "title": "Call", "trashed": 0}, {"id": 2, "title": "Old", "trashed": 1}]}
        r = examples.run(template, example("notes.C1", "UPDATE notebook.notes SET title = 'Call Bo' WHERE id = 1",
                                           "accept", given, {"notebook.notes": [{"id": 1, "title": "Call Bo"}]}),
                         self.dir)
        self.assertTrue(r["passed"], r)  # the trashed row is not seen, so it need not be listed
        r = examples.run(template, example("notes.C1", "UPDATE notebook.notes SET title = 'Call Bo' WHERE id = 1",
                                           "accept", given, {"notebook.notes": [{"id": 1, "title": "Call Bo"},
                                                                                {"id": 2, "trashed": 1}]}),
                         self.dir)
        self.assertTrue(r["passed"], r)  # and it may be
        given = {"notebook.notes": [{"id": 1, "title": "Call"}, {"id": 3, "title": "Shop"}]}
        r = examples.run(template, example("notes.C1", "UPDATE notebook.notes SET title = 'Call Bo' WHERE id = 1",
                                           "accept", given, {"notebook.notes": [{"id": 1, "title": "Call Bo"}]}),
                         self.dir)
        self.assertFalse(r["passed"])  # a row the user sees must be expected
        self.assertIn("the user sees 1 more", r["problems"][0])


class Basis(Base):
    def test_a_judgment_is_made_again_when_a_reference_stops_resolving(self):
        repo = self.dir / "app"
        shutil.copytree(NOTEBOOK / "app", repo)
        calls: list[str] = []

        def model(prompt: str, system: str, effort: str):
            calls.append(prompt)
            return json.dumps({"verdict": "agree", "reason": "the code says so"}), {"models": ["stand-in"]}

        text = (NOTEBOOK / "test-1.md").read_text(encoding="utf-8")
        schema = S.parse(text, path=NOTEBOOK / "test-1.md")
        judgments: list[dict] = []
        basis.check(schema, judgments, repo=repo, tag=None, call=model, only={"notes.R1"})
        self.assertEqual([j["verdict"] for j in judgments], ["agree"])
        # the sentence cites a second place that is not there: the same code was cut, and the sentence is not
        # backed as it says any more
        cited = S.parse(text.replace("`src/notes.py#validate`", "`src/notes.py#validate`; `src/notes.py#gone`"),
                        path=NOTEBOOK / "test-1.md")
        summary = basis.check(cited, judgments, repo=repo, tag=None, call=model, only={"notes.R1"})
        self.assertEqual(summary["without_call"], 1)
        self.assertEqual(judgments[-1]["verdict"], "cannot-tell")
        self.assertIn("does not define gone", judgments[-1]["reason"])
        # another place that is not there: judged again, with its own reason
        other = S.parse(text.replace("`src/notes.py#validate`", "`src/notes.py#validate`; `src/notes.py#lost`"),
                        path=NOTEBOOK / "test-1.md")
        basis.check(other, judgments, repo=repo, tag=None, call=model, only={"notes.R1"})
        self.assertIn("does not define lost", judgments[-1]["reason"])
        self.assertEqual(len(calls), 1)


class DryRun(Base):
    def test_lint_reads_exoapp_nows_form(self):
        schema = notebook_schema()
        problems = compiled.lint(schema, "fill", "insert", "exoapp_now('epoch ms; day; day at 12:00')", "", set(),
                                 {"notes"})
        self.assertIn("calls exoapp_now with a form it does not take", problems[0])
        self.assertEqual(compiled.lint(schema, "fill", "insert", "exoapp_now('epoch ms')", "", set(), {"notes"}), [])
        self.assertTrue(compiled.lint(schema, "fill", "insert", "exoapp_uuid('v5')", "", set(), {"notes"}))

    def test_a_try_that_does_not_build_is_not_valid(self):
        schema = notebook_schema()
        art = compiled.skeleton(schema)
        good = notebook_sql()["effect notes.C2"]
        broken = {"effects": [{"op": "UPDATE", "phase": "after",
                               "do": ["UPDATE notes SET done_at = 0 WHERE rowid = {row} AND (NEW.done = 0))"]}]}
        no_column = {"effects": [{"op": "UPDATE", "phase": "after",
                                  "do": ["UPDATE notes SET finished_at = 0 WHERE rowid = {row}"]}]}
        answers = iter([good, broken, no_column])

        def model(prompt: str, system: str, effort: str):
            return json.dumps(next(answers)), {"models": ["stand-in"]}

        summary = compiling.compile_items(schema, art, call=model, workers=1, only={"notes.C2"})
        entry = next(e for e in art["entries"] if e["id"] == "notes.C2")
        self.assertEqual([t["n"] for t in compiling.valid_tries(entry)], [1])
        problems = {t["n"]: t["problems"] for t in entry["tries"]}
        self.assertIn("syntax error", problems[2][0])
        self.assertIn("finished_at", problems[3][0])
        self.assertEqual(sorted(summary["items_with_problems"]), ["notes.C2"])
        # an artifact compiled before: cli.py lint finds the same
        old = compiled.skeleton(schema)
        e = next(x for x in old["entries"] if x["id"] == "notes.C2")
        e["tries"] = [{"n": 1, "sql": broken, "error": None, "problems": []}]
        e["sql"] = broken
        found = compiling.dry_run(schema, old, write=True)
        self.assertIn("1", found["effect notes.C2"])
        self.assertIsNone(e["sql"])  # a pick of the broken try is undone
        self.assertEqual(compiling.valid_tries(e), [])


if __name__ == "__main__":
    unittest.main()
