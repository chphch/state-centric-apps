"""Tests of the initial-state and check-SELECT steps' parts that need no PostgreSQL and no model: the reference
prompts they edit still hold every edited text once, and `assemble` writes the grader's checks file (one row per
request, the same rows for conditions 1 and 2).

    python3 -I -m unittest discover -s experiments/story_success/tests -v     (from the repo root)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "scripts"))
import checks  # noqa: E402
import initial_state  # noqa: E402


class Prompts(unittest.TestCase):
    def test_insert_prompts_render(self):
        p = initial_state.prompts()  # raises when an edited text is not in the reference once
        text = p["WRITE"].format(title="wger", about="a log", interface="DOC", facts="FACTS", how="apis.sql.execute",
                                 nothing=initial_state.NOTHING, allowed="json", person_zone="America/Los_Angeles",
                                 full="public.<table>", prefix="wger")
        for part in ("apis.account(", "apis.app.execute(", "- Roles:", "- Totals:", "America/Los_Angeles"):
            self.assertIn(part, text)
        p["CHECK"].format(title="wger", about="a log", interface="DOC", state="STATE", facts="F",
                          person_zone="America/Los_Angeles")

    def test_checks_prompts_render(self):
        t = checks.texts()
        system = t["SYSTEM"].format(title="wger", about="a log", name="wger", docs="DOCS", full="public.<table>",
                                    person="1",
                                    moment_sql="TIMESTAMPTZ '2026-10-19 09:30:00-07:00'", zone="Europe/Berlin",
                                    person_zone="US Pacific time", state="STATE", empty="none")
        self.assertIn("public.<table>", system)
        self.assertIn("AT TIME ZONE 'Europe/Berlin'", system)
        self.assertNotIn("to-do", system)
        self.assertNotIn("SQLite", system)
        t["PROMPT"].format(moment="M", request="R", expected="E")

    def test_full_table_names(self):
        import pgapp  # noqa: PLC0415
        self.assertEqual(pgapp.full_tables_text("public", "wger"), "public.<table>")
        text = pgapp.full_tables_text("public,statistics,playlist", "listenbrainz")
        self.assertTrue(text.startswith("public.<table>, and statistics.<name> for listenbrainz.statistics__<name>"))
        self.assertIn("playlist.<name> for listenbrainz.playlist__<name>", text)

    def test_app_columns(self):
        """The columns the grader leaves out: set by the app alone, and named by a declaration or written by a
        trigger; a column only the app sets that nothing writes on a user's write stays compared."""
        from types import SimpleNamespace as NS  # noqa: PLC0415
        import pgapp  # noqa: PLC0415
        rules = NS(triggers={
            "manager_workout.T1": NS(parts=[NS(timing="before", body="NEW.creation_date := now()::date;")]),
            "manager_workoutlog.T1": NS(parts=[NS(timing="after", body=(
                "UPDATE wger.core_usercache AS u SET last_activity = exoapp.now(), hits = coalesce(hits, 0) + 1 "
                "WHERE u.user_id = NEW.user_id;"))])})
        col = lambda name, by: NS(name=name, set_by=by)  # noqa: E731
        schema = NS(tables=[
            NS(name="manager_workout", state="stored", owner="user_id", delete=None,
               columns=[col("creation_date", ("app",)), col("name", ("user",)), col("user_id", ("app",)),
                        col("comment", ("app",))]),
            NS(name="core_usercache", state="stored", owner=None, delete=None,
               columns=[col("last_activity", ("app",)), col("hits", ("app",)), col("user_id", ("app",))]),
            NS(name="playlist__playlist", state="stored", owner=None, delete="deleted_at",
               columns=[col("deleted_at", ("user", "app")), col("name", ("user",))])])
        self.assertEqual(pgapp.app_columns(schema, rules), {
            "columns": {"manager_workout": ["creation_date", "user_id"], "core_usercache": ["hits", "last_activity"]},
            "delete": {"playlist__playlist": "deleted_at"}})

    def test_external_expected_text(self):
        q = {"cell": {"action": "external"}, "outside": "Send it to the calendar."}
        self.assertIn("Send it to the calendar.", checks.expected_text(q))
        self.assertIn("no checks", checks.expected_text(q))


class Assemble(unittest.TestCase):
    def test_insert_code_that_swallows_a_failed_write(self):
        """A handler around the app's interface that goes on is a problem; rolling back and raising again is not."""
        code = '''
def _tx(api, fn):
    api.sql.execute("BEGIN")
    try:
        r = fn()
        api.sql.execute("COMMIT")
        return r
    except Exception:
        try:
            api.sql.execute("ROLLBACK")
        except Exception:
            pass
        raise

def _cat(apis, sql):
    try:
        apis.app.execute(sql)
    except Exception:
        pass

def put(apis, fact, keys):
    try:
        x = keys["a"]
    except KeyError:
        x = None
'''
        got = initial_state.import_problems(code)
        self.assertEqual(len(got), 1, got)
        self.assertIn("line 18 catches what apis.sql.execute", got[0])

    def test_what_the_checks_misjudge(self):
        """An end state that does the request but changes more fails by the side-effect comparison, not the checks."""
        self.assertFalse(checks.misjudges({"verdict": "incorrect", "compared": {"stray": ["row [14]"]}}, True))
        self.assertFalse(checks.misjudges({"verdict": "incorrect", "side": True}, True))
        self.assertTrue(checks.misjudges({"verdict": "incorrect", "compared": {"checks": [], "changed": []}}, True))
        self.assertTrue(checks.misjudges({"verdict": "correct", "side": False}, False))
        self.assertFalse(checks.misjudges({"verdict": "incorrect", "side": True}, False))

    def test_rows_for_both_conditions(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            old = os.environ.get("STORY_SUCCESS_OUT")
            os.environ["STORY_SUCCESS_OUT"] = str(out)
            try:
                req = out / "wger" / "requests"
                req.mkdir(parents=True)
                rows = [{"cid": "U1-001", "cell": {"action": "ask"}}, {"cid": "U1-002", "cell": {"action": "change_one"}},
                        {"cid": "U1-003", "cell": {"action": "change_one"}}, {"cid": "U1-004", "excluded": True,
                                                                               "cell": {"action": "ask"}},
                        {"cid": "U1-005", "cell": {"action": "change_one"}}]
                (req / "request_set.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
                work = out / "wger" / "checks.c12"
                work.mkdir()
                (work / "rows.jsonl").write_text(
                    json.dumps({"cid": "U1-001", "statements": ["SELECT 1"]}) + "\n" +
                    json.dumps({"cid": "U1-002", "checks": [{"sql": "SELECT 'yes'", "before": "no", "after": "yes"}],
                                "touched": ["manager_set"]}) + "\n")
                (work / "skipped.jsonl").write_text(json.dumps(
                    {"cid": "U1-003", "missing": "the app keeps no tempo", "no_place": ["no tempo", "no tempo"]}) + "\n")
                (work / "review.jsonl").write_text(json.dumps({"cid": "U1-005", "why": ["mismatch"], "row": {}}) + "\n")
                summary = checks.assemble("wger", "c12")
                files = [out / "wger" / c / "checks.jsonl" for c in ("c1", "c2")]
                self.assertEqual(files[0].read_text(), files[1].read_text())
                got = {r["cid"]: r for r in map(json.loads, files[0].read_text().splitlines())}
                self.assertEqual(got["U1-001"], {"cid": "U1-001", "sql": [], "touched": []})
                self.assertEqual(got["U1-002"], {"cid": "U1-002", "sql": ["SELECT 'yes'"], "touched": ["manager_set"]})
                self.assertEqual(got["U1-003"]["missing"], "the app keeps no tempo")
                self.assertNotIn("U1-004", got)  # excluded before
                self.assertNotIn("U1-005", got)  # in review: no row, so the grader fails its runs
                self.assertEqual(summary["in_review"], ["U1-005"])
                # a hand decision that the start has no place for what U1-005 relies on gives it the missing row
                (work / "decisions.jsonl").write_text(json.dumps(
                    {"cid": "U1-005", "decision": "missing", "reason": "the start has no second translation"}) + "\n")
                summary = checks.assemble("wger", "c12")
                got = {r["cid"]: r for r in map(json.loads, files[1].read_text().splitlines())}
                self.assertEqual(got["U1-005"], {"cid": "U1-005", "sql": [], "touched": [],
                                                 "missing": "the start has no second translation"})
                self.assertEqual((summary["in_review"], summary["missing_by_hand"]), ([], ["U1-005"]))
            finally:
                if old is None:
                    os.environ.pop("STORY_SUCCESS_OUT", None)
                else:
                    os.environ["STORY_SUCCESS_OUT"] = old


if __name__ == "__main__":
    unittest.main()
