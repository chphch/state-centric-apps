"""Tests of appframe.py, grade_app.py and judges.py:
  - a small app (the generator tests' notebook, ../exoapp/tests/fixtures/notebook) built new and ported, runs end
    to end through the frozen runner.py with a fake model and is graded by grade_app.py: a right change is correct,
    one that also renames another note is incorrect, one that adds a note the request did not ask for is incorrect
    by rule B, an answer is read, and the API side (plain functions on the frame) records its calls;
  - each category's answer judge is the frozen one with its assistant's name.

    python3 test_appframe.py [-v]

runner.py runs with `uv run` (its freezegun).
"""
from __future__ import annotations

import json
import os
import re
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
EXP = HERE.parents[1]
NOTEBOOK = HERE.parent / "exoapp" / "tests" / "fixtures" / "notebook"
ROOT = tempfile.TemporaryDirectory(prefix="test_appframe_")
os.environ.setdefault("EXOAPP_CACHE", str(Path(ROOT.name) / "cache"))
sys.path.insert(0, str(HERE))
import judges  # noqa: E402
import runner  # noqa: E402
from exoapp import compiled  # noqa: E402
from exoapp.schema import load as load_schema  # noqa: E402

# ── the notebook app ──────────────────────────────────────────────────────────────────────────────────────────────
TABLES = """
CREATE TABLE folders (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, share_token TEXT);
CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, slug TEXT, due INTEGER NOT NULL DEFAULT 0,
  done INTEGER NOT NULL DEFAULT 0, done_at INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL,
  folder INTEGER REFERENCES folders(id) ON DELETE CASCADE, locked INTEGER NOT NULL DEFAULT 0,
  trashed INTEGER NOT NULL DEFAULT 0, extra TEXT);
CREATE TABLE sync_state (note INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
  version INTEGER NOT NULL DEFAULT 1);
"""  # the app's own tables, as ../exoapp/tests/test_layer.py make_app_db makes them, without rows

APP_PY = '''"""The notebook app on the frame, for test_appframe.py."""
import re
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, {eval!r})
from appframe import Function, Items, LayerApp, function_apis, json_parameters

TABLES = {tables!r}


def fresh_db(path, seed):
    """A fresh install of the app: its tables and no rows."""
    con = sqlite3.connect(path)
    con.executescript(TABLES)
    con.commit()
    con.close()


def api_apis(db, work, supervisor, now_local, port):
    """The app's own functions over a copy of the person's database, left where api_end looks."""
    path = Path(work) / "server" / "database"
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(db, path)

    def rename_note(note_id, title):
        con = sqlite3.connect(path)
        try:
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
            changed = con.execute("UPDATE notes SET title = ?, slug = ? WHERE id = ?", (title, slug, note_id)).rowcount
            con.commit()
        finally:
            con.close()
        if not changed:
            raise Exception(f"no note {{note_id}}")
        return {{"id": note_id}}

    schema = {{"type": "object", "required": ["note_id", "title"],
               "properties": {{"note_id": {{"type": "integer", "description": "the note"}},
                              "title": {{"type": "string", "description": "its new title"}}}}}}
    functions = {{"rename_note": Function(rename_note, "Rename a note.\\nReturns its id.", json_parameters(schema))}}
    apis, calls = function_apis("notebook", "Notebook: your notes and folders.", functions, supervisor)
    return apis, calls, lambda: None


FRAME = LayerApp(here=HERE, title="Notebook", zone="America/Los_Angeles", zone_text="US Pacific time",
                 schema=HERE / "test-1.md", compiled=HERE / "test-1.compiled.json", mode={mode!r},
                 items=Items("notes", "title"){port})
globals().update(FRAME.names())
'''

PROMPT = "USER:\nI am {{ name }}. It is {{ today }}.\n{{ instruction }}\n"
RENAME = "UPDATE notebook.notes SET title = 'Call the plumber today' WHERE id = 1"
CHECK = {"question": "How many notes are titled 'Call the plumber today'?", "type": "number", "options": [],
         "before": 0, "after": 1}
REQUESTS = [
    *({"cid": cid, "pid": "P01", "today": "2026-10-21", "scene": {"time": "09:00"}, "excluded": False,
       "request": "Rename my plumber note to 'Call the plumber today'.", "cell": {"action": "change_one"},
       "checks": [CHECK]} for cid in ("P01-C1", "P01-C2", "P01-C3")),
    {"cid": "P01-A1", "pid": "P01", "today": "2026-10-21", "scene": {"time": "09:00"}, "excluded": False,
     "request": "How many notes are in my Work folder?", "cell": {"action": "ask"},
     "answer": {"type": "number", "value": 1, "options": []}},
]
RUNS = {  # the fake model's turns for each request, on the ExoApp side
    "P01-C1": [f'```python\napis.sql.query("{RENAME}")\n```'],
    "P01-C2": [f'```python\napis.sql.query("{RENAME}")\n'
               "apis.sql.query(\"UPDATE notebook.notes SET title = 'Rent paid' WHERE id = 2\")\n```"],
    "P01-C3": [f'```python\napis.sql.query("{RENAME}")\n'
               "apis.sql.query(\"INSERT INTO notebook.notes (title, folder) VALUES ('Plumber number', 1)\")\n```"],
    "P01-A1": ["```python\nprint(apis.sql.query(\"SELECT COUNT(*) AS n FROM notebook.notes WHERE folder = 2\"))\n```"],
}
DONE = {"P01-A1": "```python\napis.supervisor.complete_task(answer=1)\n```"}


def notebook(root: Path, mode: str) -> Path:
    """The notebook app's folder on the frame in `mode`, with its user database for P01 made the way the log
    converter makes one (fresh_db, writer, export), its prompts and its checks."""
    folder = root / f"notebook_{mode}"
    folder.mkdir(parents=True)
    for name in ("test-1.md", "notebook_code.py"):
        shutil.copy(NOTEBOOK / name, folder / name)
    schema = load_schema(folder / "test-1.md")
    sql = json.loads((NOTEBOOK / "test-1.sql.json").read_text(encoding="utf-8"))
    (folder / "test-1.compiled.json").write_text(json.dumps(compiled.with_sql(compiled.skeleton(schema), sql,
                                                                              frozen=True)))
    port = ", fresh=fresh_db, api=api_apis" if mode == "port" else ""
    (folder / "app.py").write_text(APP_PY.format(eval=str(HERE), tables=TABLES, mode=mode, port=port))
    (folder / "prompts").mkdir()
    for arm in ("exoapp", "api"):
        (folder / "prompts" / f"{arm}.txt").write_text(PROMPT)
    (folder / "checks.jsonl").write_text("".join(json.dumps(
        {"cid": r["cid"], "checks": [{"sql": "SELECT COUNT(*) AS n FROM notebook.notes "
                                             "WHERE title = 'Call the plumber today'"}],
         "touched": ["task:1"], "statements": [RENAME]}) + "\n" for r in REQUESTS if "checks" in r))
    app = runner.load_app(folder)
    work = root / f"make_{mode}"
    work.mkdir()
    app.fresh_db(work / "fresh.db", "P01")
    writer = app.writer(work / "fresh.db", work / "w", "2026-10-20 16:00:00", local=False)
    writer.query("INSERT INTO notebook.folders (name) VALUES ('Home'), ('Work')")
    writer.query("INSERT INTO notebook.notes (title, folder) VALUES ('Call the plumber', 1), ('Pay rent', 2)")
    (folder / "userdb").mkdir()
    app.export(writer.path, folder / "userdb" / "P01.db", "2026-10-20 16:00:00")
    return folder


def run(folder: Path, root: Path, arm: str, cid: str, turns: list[str]) -> None:
    """runner.py on one request with the fake model's turns, then complete_task."""
    fake = root / f"fake_{folder.name}_{arm}_{cid}.json"
    fake.write_text(json.dumps([*turns, DONE.get(cid, "```python\napis.supervisor.complete_task()\n```")]))
    env = {**os.environ, "TODOLIST_DATA": str(root / "users")}
    done = subprocess.run(["uv", "run", "--quiet", str(HERE / "runner.py"), "--app", str(folder), "--arm", arm,
                           "--out", str(root / f"runs_{folder.name}"), "--requests", str(root / "requests.jsonl"),
                           "--fake-model", str(fake), "--seeds", "100", "--only", cid],
                          capture_output=True, text=True, env=env, timeout=600)
    if done.returncode != 0 or "steps" not in done.stdout:
        raise AssertionError(f"runner.py {arm} {cid} failed:\n{done.stdout}\n{done.stderr}")


def grade(folder: Path, root: Path) -> dict[tuple[str, str], dict]:
    runs = root / f"runs_{folder.name}"
    done = subprocess.run([sys.executable, str(HERE / "grade_app.py"), "--category", "todo", "--app", str(folder),
                           "--runs", str(runs), "--requests", str(root / "requests.jsonl"), "--workers", "2"],
                          capture_output=True, text=True, timeout=600)
    if done.returncode != 0:
        raise AssertionError(f"grade_app.py failed:\n{done.stdout}\n{done.stderr}")
    rows = [json.loads(line) for line in (runs / "grades.jsonl").read_text().splitlines() if line.strip()]
    return {(g["arm"], g["cid"]): g for g in rows}


class Notebook(unittest.TestCase):
    """The notebook app, new and ported, through the frozen runner and grade_app.py."""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(ROOT.name) / "notebook"
        (cls.root / "users").mkdir(parents=True)
        (cls.root / "users" / "personas.jsonl").write_text(json.dumps({"pid": "P01", "card": {"name": "Ada"}}) + "\n")
        (cls.root / "requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in REQUESTS))
        cls.new, cls.port = notebook(cls.root, "new"), notebook(cls.root, "port")
        for cid, turns in RUNS.items():
            run(cls.new, cls.root, "exoapp", cid, turns)
        run(cls.port, cls.root, "exoapp", "P01-C1", RUNS["P01-C1"])
        run(cls.port, cls.root, "api", "P01-C1",
            ["```python\napis.notebook.rename_note(note_id=1, title='Call the plumber today')\n```"])
        cls.new_grades, cls.port_grades = grade(cls.new, cls.root), grade(cls.port, cls.root)

    def test_user_database(self):
        """The ported user database is the app's own, and its rows went through the layer (app-filled slug)."""
        con = sqlite3.connect(self.port / "userdb" / "P01.db")
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            notes = con.execute("SELECT id, title, slug, folder FROM notes ORDER BY id").fetchall()
        finally:
            con.close()
        self.assertFalse({t for t in tables if t.startswith("_")}, "no layer table is left in the app's database")
        self.assertEqual(notes, [(1, "Call the plumber", "call-the-plumber", 1), (2, "Pay rent", "pay-rent", 2)])

    def test_right_change(self):
        for grades in (self.new_grades, self.port_grades):
            g = grades[("exoapp", "P01-C1")]
            self.assertEqual(g["verdict"], "correct", g["reason"])

    def test_other_note_renamed(self):
        g = self.new_grades[("exoapp", "P01-C2")]
        self.assertEqual(g["verdict"], "incorrect")
        self.assertIn("it changed what the request leaves alone", g["reason"])
        self.assertEqual(g["compared"]["outside"], ["task:2"])

    def test_note_added_rule_b(self):
        g = self.new_grades[("exoapp", "P01-C3")]
        self.assertEqual(g["verdict"], "incorrect")
        self.assertEqual(g["compared"].get("rule"), "B")
        self.assertEqual(g["compared"]["added_tasks"], ["Plumber number"])

    def test_answer(self):
        g = self.new_grades[("exoapp", "P01-A1")]
        self.assertEqual(g["verdict"], "correct", g["reason"])

    def test_api_side(self):
        g = self.port_grades[("api", "P01-C1")]
        self.assertEqual(g["verdict"], "correct", g["reason"])
        self.assertEqual(g["calls"], [{"tool": "rename_note",
                                       "arguments": {"note_id": 1, "title": "Call the plumber today"}}])

    def test_interface_moments(self):
        """interface(): moment() moves the layer's clock, so what the app stamps is each write's moment."""
        frame = runner.load_app(self.new).FRAME
        first, second = datetime(2026, 10, 21, 9, 0), datetime(2026, 10, 22, 18, 30)
        iface = frame.interface(frame.user_db("P01"), self.root / "interface", first)
        iface.apis.sql.query("INSERT INTO notebook.notes (title, folder) VALUES ('first', 1)")
        iface.moment(second)
        iface.apis.sql.query("INSERT INTO notebook.notes (title, folder) VALUES ('second', 1)")
        con = sqlite3.connect(iface.tables)
        try:
            created = dict(con.execute("SELECT title, created FROM _exoapp_ms_notes WHERE title IN ('first', 'second')"))
        finally:
            con.close()
        zone = ZoneInfo("America/Los_Angeles")
        self.assertEqual(created, {"first": int(first.replace(tzinfo=zone).timestamp()) * 1000,
                                   "second": int(second.replace(tzinfo=zone).timestamp()) * 1000})


class Judges(unittest.TestCase):
    def test_todo_is_the_frozen_file(self):
        self.assertEqual(judges.text("todo"), judges.FROZEN.read_text(encoding="utf-8"))

    def test_others_differ_in_the_assistant_only(self):
        frozen = judges.FROZEN.read_text(encoding="utf-8")
        for name in ("finance", "child_meals"):
            text = judges.text(name)
            self.assertEqual(re.sub(r"their [^,]*, on \{moment\}", "", text),
                             re.sub(r"their [^,]*, on \{moment\}", "", frozen))
            self.assertEqual(json.loads(text)["model"], json.loads(frozen)["model"])


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        ROOT.cleanup()
