# /// script
# requires-python = ">=3.10"
# dependencies = ["freezegun==1.5.1"]
# ///
"""libapp.py, runner.py and grade.py end to end with the fake model, on a version made from hypothesis 3's ExoApp
build exoapp-1 (NurtureBites; its first test person's data as the initial state) with one App code file the agent
calls, two functions that need the network. Checks: the functions are found and documented; a function the request's
expected calls name returns its fixed value without running, the other runs and meets the blocked network, and both
calls land in run.json in order; the network is back after the call; a library file changed after the layer was built
is refused; an X request is correct only when its expected call is made with matching arguments.

    uv run test_libapp.py [-v]
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
sys.path[:0] = [str(EXP / "shared" / "eval"), str(HERE)]
import libapp  # noqa: E402

BUILD = EXP / "extended_app_success" / "h3" / "apps" / "snuhcs-course_swpp-2026-project-team-08" / "builds" / "exoapp-1"
ITEM = ("- `library/notify.py`: the agent calls `send_reminder(to, text, at=None)` to send a reminder message to a "
        "person outside the app, and `food_facts(name)` to look a food up in an outside nutrition service.\n")
NOTIFY = '''import urllib.request


def send_reminder(to, text, at=None):
    urllib.request.urlopen("https://example.com/send", data=text.encode(), timeout=5)
    return {"sent": True}


def food_facts(name):
    with urllib.request.urlopen(f"https://example.com/food/{name}", timeout=5) as r:
        return r.read().decode()
'''
GOOD = ["Try.\n\n```python\ntry:\n    print(apis.nurture.food_facts(name='peas'))\nexcept Exception as e:\n"
        "    print('error', e)\nprint(apis.nurture.send_reminder(to=' darnell ', text='Please buy PEAS'))\n```",
        "Done.\n\n```python\napis.supervisor.complete_task()\n```"]
BAD = ["Send.\n\n```python\nprint(apis.nurture.send_reminder(to='Luis', text='buy peas'))\n```",
       "Done.\n\n```python\napis.supervisor.complete_task()\n```"]


def make_version(root: Path) -> Path:
    v = root / "version"
    (v / "library").mkdir(parents=True)
    for name in ("state_schema.compiled.json", "meal_sync.js"):
        shutil.copy(BUILD / name, v / name)
    shutil.copy(BUILD / "prompts" / "exoapp.txt", v / "prompt.txt")
    text = (BUILD / "state_schema.md").read_text()
    (v / "state_schema.md").write_text(text.replace("\n## Out of scope", ITEM + "\n## Out of scope", 1))
    (v / "library" / "notify.py").write_text(NOTIFY)
    (v / "checks.jsonl").write_text("")
    (v / "expected_calls.jsonl").write_text(json.dumps({"cid": "X-1", "calls": [
        {"function": "send_reminder", "arguments": {"to": "Darnell", "text": "buy peas"}, "ignore": ["text"],
         "returns": {"sent": True}}]}) + "\n")
    (v / "version.json").write_text(json.dumps({
        "title": "NurtureBites", "zone": "America/Los_Angeles", "zone_text": "US Pacific time",
        "category": "child_meals", "schema": "state_schema.md", "compiled": "state_schema.compiled.json",
        "start_db": "start.db", "prompt": "prompt.txt", "checks": "checks.jsonl",
        "expected_calls": "expected_calls.jsonl", "items": {"table": "meals", "title": "meal_type", "parent": None}}))
    frame, _ = libapp.load_version(v)
    frame.fresh_db(v / "start.db", "test")
    con = sqlite3.connect(v / "start.db")
    con.execute("ATTACH ? AS s", (str(BUILD / "userdb" / "P01.db"),))
    for (table,) in con.execute("SELECT name FROM main.sqlite_master WHERE type = 'table' AND name LIKE '\\_base\\_%' "
                                "ESCAPE '\\'").fetchall():
        cols = ", ".join(f'"{r[1]}"' for r in con.execute(f'PRAGMA main.table_info("{table}")'))
        con.execute(f'INSERT INTO main."{table}" ({cols}) SELECT {cols} FROM s."{table}"')
    con.commit()
    con.close()
    return v


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="test_libapp_")
        root = Path(cls.tmp.name)
        os.environ["EXOAPP_CACHE"] = str(root / "cache")
        cls.version = make_version(root)
        request = {"cid": "X-1", "sid": "F2-S1", "fid": "F2", "class": "X", "cell": {"action": "call"},
                   "today": "2026-10-19", "scene": {"time": "20:00"}, "excluded": False, "answer": None, "checks": [],
                   "request": "Remind Darnell by message to buy peas."}
        cls.requests = root / "requests.jsonl"
        cls.requests.write_text(json.dumps(request) + "\n")
        cls.runs = root / "runs"
        for seed, texts in ((100, GOOD), (101, BAD)):
            fake = root / f"fake{seed}.json"
            fake.write_text(json.dumps(texts))
            subprocess.run([sys.executable, HERE / "runner.py", "--version", cls.version, "--requests", cls.requests,
                            "--out", cls.runs, "--seeds", str(seed), "--fake-model", fake], check=True,
                           capture_output=True)
        subprocess.run([sys.executable, HERE / "grade.py", "--version", cls.version, "--requests", cls.requests,
                        "--runs", cls.runs], check=True, capture_output=True)
        cls.grades = {g["seed"]: g for g in map(json.loads, (cls.runs / "grades.jsonl").read_text().splitlines())}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_json(self, seed: int) -> dict:
        return json.loads((self.runs / "exoapp" / "X-1" / f"seed{seed}" / "run.json").read_text())

    def test_functions_found(self):
        frame, _ = libapp.load_version(self.version)
        functions, problems = frame.library()
        self.assertEqual(problems, [])
        self.assertEqual(sorted(functions), ["food_facts", "send_reminder"])

    def test_calls_recorded(self):
        calls = [c for c in self.run_json(100)["calls"] if "tool" in c]
        self.assertEqual([c["tool"] for c in calls], ["nurture.food_facts", "nurture.send_reminder"])
        self.assertFalse(calls[0]["stubbed"])
        self.assertIn("network cannot be reached", calls[0]["error"])
        self.assertTrue(calls[1]["stubbed"])
        self.assertEqual(calls[1]["result"], {"sent": True})
        self.assertEqual(calls[1]["bound"], {"to": " darnell ", "text": "Please buy PEAS", "at": None})

    def test_grades(self):
        self.assertEqual((self.grades[100]["verdict"], self.grades[100]["x"]["matched"]), ("correct", [True]))
        self.assertEqual((self.grades[101]["verdict"], self.grades[101]["x"]["matched"]), ("incorrect", [False]))
        self.assertEqual(set(self.grades[100]), {"sid", "fid", "class", "cid", "seed", "answer", "calls", "steps",
                                                 "tokens", "wall_seconds", "model", "paths", "code_verdict",
                                                 "verdict", "decided_by", "compared", "x"})

    def test_network_back(self):
        with libapp.no_network():
            with self.assertRaises(OSError):
                socket.create_connection(("127.0.0.1", 9), 1)
        a, b = socket.socketpair()  # the patched methods are restored
        self.assertIs(socket.socket.connect, socket.socket.__dict__["connect"])
        a.close(), b.close()

    def test_changed_source_refused(self):
        path = self.version / "library" / "notify.py"
        kept = path.read_text()
        try:
            path.write_text(kept + "\n# changed\n")
            frame, _ = libapp.load_version(self.version)
            _, problems = frame.library()
            self.assertTrue(any("not the source" in p for p in problems))
        finally:
            path.write_text(kept)

    def test_matching(self):
        e = {"function": "f", "arguments": {"a": 1, "b": "Hello  World"}}
        rec = {"tool": "app.f", "bound": {"a": 1.0, "b": " hello world"}}
        self.assertTrue(libapp.match_call(e, rec, "app"))
        self.assertFalse(libapp.match_call(e, {**rec, "error": "x"}, "app"))
        self.assertFalse(libapp.match_call(e, {"tool": "app.f", "bound": {"a": True, "b": "hello world"}}, "app"))
        self.assertTrue(libapp.match_call({**e, "ignore": ["b"]}, {"tool": "app.f", "bound": {"a": 1, "b": "x"}}, "app"))


if __name__ == "__main__":
    unittest.main()
