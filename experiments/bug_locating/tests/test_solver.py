"""HarnessSolver's binding of a version to the first experiment's harness (bl/solver.py), with the harness replaced by a
stand-in (no database, no sandbox, no model): the cluster in the app.json it writes, the version's own documentation for
its runs and the harness's for a folder without one, a run already there used again, and what the agent committed
replayed on the backend. And the Relay the recompose agent's statements go through. Run: python3 -m unittest discover -s
experiments/bug_locating/tests."""
from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from bl import candidates, fake, solver as S  # noqa: E402


def stand_in(seen: dict) -> types.ModuleType:
    sr = types.ModuleType("state_runner_stand_in")

    class App:
        def __init__(self, app_json, three):
            self.schema_path = Path(three) / "schema.md"
            d = json.loads(Path(app_json).read_text())
            self.cluster, self.prefix, self.title, self.what = d["deploy"]["cluster"], d["prefix"], "Fake", "fake"
            self.schema = types.SimpleNamespace(time_zone=None)

        def documentation(self, db):
            return {"usage": "the harness's own", "tables": []}

    def make_start(app, template, start, now):
        seen.setdefault("starts", []).append((template, start, now.isoformat()))

    def run_unit(app_json, three, start, request, seed, prompt, out, state, max_steps, zone_text, title=None, what=None):
        seen["runs"] = seen.get("runs", 0) + 1
        seen["cluster"] = json.loads(Path(app_json).read_text())["deploy"]["cluster"]
        seen["doc"] = App(app_json, three).documentation(None)
        run = Path(out) / request["cid"] / f"seed{seed}"
        run.mkdir(parents=True)
        calls = [{"sql": "SET sets 5", "outcome": "taken"}, {"sql": "SET sets 9", "outcome": "refused", "error": "no"}]
        (run / "run.json").write_text(json.dumps({"calls": calls, "answer": None, "completed": True, "steps": 2}))
        return "ran"

    sr.App, sr.make_start, sr.run_unit, sr.RUN_TIMEOUT = App, make_start, run_unit, 60
    sr.sandbox = types.SimpleNamespace(ensure_image=lambda: "image")
    return sr


class Harness(unittest.TestCase):
    def test_solve_binds_the_version(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            app_json = d / "app.json"
            app_json.write_text(json.dumps({"name": "fake", "prefix": "fake", "deploy": {
                "cluster": {"port": 1, "password_file": "~/x"}, "users": ["u1"], "owner": "o"}}))
            backend = fake.FakeBackend()
            backend.port, backend.password_file, backend.template, backend.now = 5555, d / "pw", "start", \
                "2026-01-05T10:00:00"
            seen: dict = {}
            sr = S._patch(stand_in(seen))
            old_h, old_e = S._harness, S._exists
            S._harness, S._exists = (lambda: sr), (lambda cluster, name: bool(seen.get("starts")))
            try:
                hs = S.HarnessSolver(backend, app_json, d / "prompt.txt", d / "agent", d / "state")
                clean = backend.clean()
                cand = {"id": "rule-sentence:t.S1:1", "user": "u1", "now": "2026-01-05T10:00:00",
                        "request": "Set my sets to 5",
                        "expected": {"checks": [{"sql": "SELECT sets", "rows": [[5]]}], "answer": None,
                                     "unchanged": False}}
                run = hs.solve(clean, cand, candidates.RUN_SEED)
                self.assertEqual(seen["cluster"]["port"], 5555)  # the experiment's own PostgreSQL
                self.assertEqual(seen["doc"]["usage"], clean.doc["usage"])  # the version's documentation reached it
                self.assertEqual(sr.App(app_json, d).documentation(None)["usage"], "the harness's own")  # no file
                self.assertEqual(run["statements"], ["SET sets 5"])  # the refused one did not take effect
                self.assertEqual(run["check_rows"], [[[5]]])
                self.assertEqual(len(seen["starts"]), 1)
                hs.solve(clean, cand, candidates.RUN_SEED)
                self.assertEqual(seen["runs"], 1)  # a run already there is used again
                self.assertNotIn("rule-sentence", json.dumps(run["run"]))  # the run's name hides the spot
            finally:
                S._harness, S._exists = old_h, old_e


class RelayTest(unittest.TestCase):
    def test_relay_answers_as_the_server(self):
        try:
            sys.path.insert(0, str(HERE.parent / "shared"))
            from exoapp.agent_interface import SQLError  # noqa: PLC0415
        except ImportError as e:  # psycopg is casablanca's
            self.skipTest(f"exoapp needs {e}")
        sent = []

        def execute(sql, params=None):
            sent.append(sql)
            if "bad" in sql:
                raise SQLError("refused by t.S1")
            return [{"n": 1}]

        r = S.Relay(execute)
        try:
            def post(sql, token):
                req = urllib.request.Request(f"{r.url}/sql", data=json.dumps({"sql": sql}).encode(), method="POST",
                                             headers={"Authorization": f"Bearer {token}",
                                                      "Content-Type": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return json.loads(resp.read())
                except urllib.error.HTTPError as e:
                    return e.code
            self.assertEqual(post("SELECT 1", r.token), {"ok": True, "result": [{"n": 1}]})
            self.assertEqual(post("bad", r.token), {"ok": False, "error": "refused by t.S1"})
            self.assertEqual(post("SELECT 1", "wrong"), 403)
            self.assertEqual(sent, ["SELECT 1", "bad"])
        finally:
            r.stop()


if __name__ == "__main__":
    unittest.main()
