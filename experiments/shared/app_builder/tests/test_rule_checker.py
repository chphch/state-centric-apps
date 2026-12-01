"""Tests of step 2, the Translation checker (../rule_checker.py). Offline: with a stand-in for the model call, what each
call is shown (the shared part first, no translation shown to the example writer), how answers become the compiled
artifact and the examples, how an outcome is judged, and how 2d's verdicts are carried out. On a real PostgreSQL 16
(skipped unless EXOAPP_PG_DSN names a throwaway superuser connection and psycopg is installed): the heart fixture's
rules run against hand-written examples, a translation that breaks the build is found, and a broken example's state
is found by its constraint's check.

    python3 -m unittest discover -s experiments/shared/app_builder/tests -p 'test_rule_checker.py'
    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:<port>/postgres \\
      uv run --no-project --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/app_builder/tests \\
      -p 'test_rule_checker.py'
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import rule_checker as rc  # noqa: E402
from exoapp import llmcalls, pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

FIX = HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "pg"
DSN = os.environ.get("EXOAPP_PG_DSN")
try:
    import psycopg  # noqa: F401
except ImportError:
    psycopg = None


def fixture_rules(app: str) -> dict:
    return json.loads((FIX / f"{app}.compiled.json").read_text(encoding="utf-8"))["rules"]


class Work(unittest.TestCase):
    """A copy of a fixture schema in a temporary folder, its outputs beside it."""
    app = "heart"

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="rc_test_"))
        shutil.copy(FIX / f"{self.app}.md", self.dir / f"{self.app}.md")
        self.files = rc.Files.beside(self.dir / f"{self.app}.md")
        self.schema = S.load(self.files.schema)
        self.calls: list[tuple[str, str]] = []
        self.lock = threading.Lock()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def answering(self, answer):
        """A stand-in call: answer(prompt) gives the text; every (system, prompt) is recorded."""
        def call(prompt: str, system: str, effort: str):
            with self.lock:
                self.calls.append((system, prompt))
            return answer(prompt), {"effort": effort, "usage": {}, "cost_usd": 0.0}
        return call


def rule_in(prompt: str) -> str:
    return re.search(r"(?:state rule|examples for) (\S+) \(", prompt).group(1)


class Prompts(Work):
    def test_every_translation_shares_its_system_and_names_its_rule(self):
        system = rc.translate_system(self.schema, self.files)
        self.assertIn("<format>", system)
        self.assertIn("## heart.sets · stored", system)
        self.assertIn("CREATE TABLE heart.sets", system)
        for s in rc.rules_of(self.schema):
            p = rc.translate_prompt(self.schema, s, None)
            self.assertIn(s.id, p)
            self.assertIn(s.text.clean, p)
            self.assertNotIn("## heart.sets", p)  # the schema is in the shared part only

    def test_the_example_writer_sees_no_translation(self):
        system = rc.examples_system(self.schema)
        for entry in fixture_rules("heart").values():
            for sql in re.findall(r'"(?:visible|rows|violations|body|check)": "([^"]{25,})"', json.dumps(entry)):
                self.assertNotIn(sql, system)
        self.assertNotIn("exoapp-compiled", system)
        self.assertIn(rc.CLOCK_TEXT, system)


class Translate(Work):
    def test_a_constraint_the_ports_database_keeps_refuses_by_its_basis(self):
        # ListenBrainz 2022: the app's unique index refuses a breaking write (23505) before the rule's check runs
        text = (FIX / "heart.md").read_text(encoding="utf-8").replace(
            "- `rest.S1` A user has at most one rest.",
            "- `rest.S1` A user has at most one rest. — basis: `admin/sql/create_indexes.sql#rest_user_ndx`")
        schema = S.parse(text)
        message = 'duplicate key value violates unique constraint "rest_user_ndx"'
        self.assertEqual(rc.refusal(schema, "23505", message), (True, ["rest.S1"]))
        self.assertEqual(rc.refusal(schema, "23505", 'duplicate key value violates unique constraint "other"'),
                         (False, []))
        self.assertEqual(rc.refusal(self.schema, "23505", message), (False, []))  # no basis names it: an error
        refused = {"result": "refused", "refused_by": ["rest.S1"], "sqlstate": "23505", "message": message}
        self.assertIsNone(rc.judge(schema, {"kind": "refuse", "rule": "rest.S1", "by": "rest.S1"}, refused))
        self.assertIsNone(rc.judge(schema, {"kind": "broken", "rule": "rest.S1"}, {"kept_by_database": message}))

    def test_a_list_of_uuids_compares_as_their_text(self):
        import uuid  # a uuid[] column comes back as UUIDs (ListenBrainz 2022), an example writes their text
        one = uuid.UUID(int=1)
        self.assertTrue(rc.same([one], ["00000000-0000-0000-0000-000000000001"]))
        self.assertFalse(rc.same([one], ["00000000-0000-0000-0000-000000000002"]))

    def test_a_trigger_run_at_commit_stands_in_as_commit_parts(self):
        # find_culprit stubs every rule to find the one that breaks a build; an after part for a trigger run at COMMIT
        # never built (pg.check refuses it), so no rule was blamed (ListenBrainz 2022, 2026-11-27)
        unit = {"table": "app.listens", "events": ["insert", "delete"], "key": "COALESCE(NEW.user_id, OLD.user_id)"}
        body = [{"timing": "commit", "units": [unit], "body": "UPDATE app.totals SET n = 0;"}]
        self.assertEqual(rc.stub("trigger", body), [{"timing": "commit", "units": [unit], "body": "NULL;"}])
        self.assertEqual(rc.stub("trigger", [{"timing": "after", "events": ["update"], "body": "x"}]),
                         [{"timing": "after", "events": ["insert"], "body": "NULL;"}])

    def test_a_trigger_run_at_commit_translated_without_commit_parts_stands_in_on_its_table(self):
        # ListenBrainz c3, 2026-11-27: playlist_recording.T1 (At COMMIT) came back as a before and an after part; its
        # stand-in was an after part, which pg.emit refused, and the run stopped before any example ran
        text = (FIX / "heart.md").read_text(encoding="utf-8").replace(
            "- `sets.T2` When a set is added,",
            "- `sets.T3` At COMMIT, once for each workout whose rows in heart.sets changed, the app counts its sets.\n"
            "- `sets.T2` When a set is added,")
        schema = S.parse(text)
        self.assertEqual(rc.commit_table_of(schema, "sets.T3"), "heart.sets")
        self.assertIsNone(rc.commit_table_of(schema, "sets.T1"))
        wrong = [{"timing": "before", "events": ["insert"], "body": "NULL;"},
                 {"timing": "after", "events": ["delete"], "body": "NULL;"}]
        stood = rc.fitting_stub(schema, "sets.T3", "trigger", wrong)
        self.assertEqual([p["timing"] for p in stood], ["commit"])
        self.assertEqual(stood[0]["units"][0]["table"], "heart.sets")
        rules = fixture_rules("heart")
        rules["sets.T3"] = {"trigger": stood}
        data = {"format": "exoapp-compiled/2", "me_type": "text", "rules": rules, "functions": {}}
        self.assertEqual([p for p in pg.check(schema, pg.load_rules(rc._rules_only(data))) if "sets.T3" in p], [])

    def test_a_rule_that_does_not_load_leaves_the_others_checked(self):
        # ListenBrainz c3, 2026-11-27: A2 entries with no operation did not load, so pg.check never ran and the
        # COMMIT trigger translated as before and after parts was not found until pg.emit stopped the run on it
        text = (FIX / "heart.md").read_text(encoding="utf-8").replace(
            "- `sets.T2` When a set is added,",
            "- `sets.T3` At COMMIT, once for each workout whose rows in heart.sets changed, the app counts its sets.\n"
            "- `sets.T2` When a set is added,")
        schema = S.parse(text)
        rules = fixture_rules("heart")
        rules["sets.A2"] = {"write": {}}
        rules["sets.T3"] = {"trigger": [{"timing": "after", "events": ["insert"], "body": "NULL;"}]}
        data = {"format": "exoapp-compiled/2", "me_type": "text", "rules": rules, "functions": {}}
        fits = rc.fit_problems(schema, data)
        self.assertTrue(fits.get("sets.A2"))
        self.assertTrue(any("commit parts" in p for p in fits.get("sets.T3", [])))
        built, unfit = rc.buildable(schema, data, fits)
        self.assertEqual(unfit, ["sets.A2", "sets.T3"])
        self.assertEqual(pg.check(schema, pg.load_rules(rc._rules_only(built))), [])

    def test_a_ports_build_uses_the_apps_own_owner_role(self):
        # ListenBrainz's tables belong to the role listenbrainz, not pg.emit's default <app>_owner (2026-11-27)
        rules = fixture_rules("heart")
        rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(rules[rule_in(p)])), workers=3)
        data = rc.load_compiled(self.files, self.schema)
        port = rc.Files.beside(self.dir / f"{self.app}.md", base="public", owner="heart_app_role")
        self.assertIn("TO %I', current_database(), 'heart_app_role')", rc.build_script(self.schema, data, port))
        self.assertIn("'heart_owner'", rc.build_script(self.schema, data, rc.Files.beside(self.dir / "heart.md",
                                                                                           base="public")))

    def test_answers_become_the_compiled_artifact(self):
        rules = fixture_rules("heart")
        call = self.answering(lambda p: json.dumps(rules[rule_in(p)]))
        out = rc.translate(self.schema, self.files, call=call, workers=3)
        self.assertEqual(out["calls"], len(rules))
        data = rc.load_compiled(self.files, self.schema)
        self.assertEqual(set(data["rules"]), set(rules))
        self.assertTrue(all(e["status"] == "untested" and "problems" not in e for e in data["rules"].values()))
        self.assertEqual(pg.check(self.schema, pg.load_rules(rc._rules_only(data))), [])
        self.assertEqual(len({s for s, _ in self.calls}), 1)  # one shared system prompt
        self.assertEqual(rc.translate(self.schema, self.files, call=call)["calls"], 0)  # nothing new to do
        self.assertEqual(rc.translate(self.schema, self.files, call=call, only={"sets.S1"})["calls"], 1)
        logged = [json.loads(line) for line in self.files.calls.read_text().splitlines()]
        self.assertEqual({r["step"] for r in logged}, {"2a translate"})
        self.assertTrue(all(r["seconds"] is not None for r in logged))

    def test_an_unusable_answer_leaves_the_rule_untranslated(self):
        rules = fixture_rules("heart")
        call = self.answering(lambda p: "no idea" if rule_in(p) == "sets.S1" else json.dumps(rules[rule_in(p)]))
        out = rc.translate(self.schema, self.files, call=call)
        self.assertIn("sets.S1", out["unusable"])
        self.assertIn("sets.S1: not translated", out["other_problems"])

    def test_a_rule_the_schema_no_longer_has_loses_its_entry(self):
        # step 1 removed rules by the developer's answers; their old entries made pg.emit refuse every example run
        rules = fixture_rules("heart")
        call = self.answering(lambda p: json.dumps(rules[rule_in(p)]))
        rc.translate(self.schema, self.files, call=call)
        data = rc.load_compiled(self.files, self.schema)
        data["rules"]["sets.S9"] = {"constraint": data["rules"]["sets.S1"]["constraint"], "sentence": "gone"}
        rc.save_compiled(self.files, data)
        out = rc.translate(self.schema, self.files, call=call)
        self.assertEqual((out["calls"], out["removed"]), (0, ["sets.S9"]))
        data = rc.load_compiled(self.files, self.schema)
        self.assertNotIn("sets.S9", data["rules"])
        self.assertEqual(pg.check(self.schema, pg.load_rules(rc._rules_only(data))), [])

    def test_a_new_translation_that_does_not_fit_keeps_the_earlier_one(self):
        # pg.emit builds every rule or none: a re-translation that names another table's column would stop every run
        rules = fixture_rules("heart")
        call = self.answering(lambda p: json.dumps(rules[rule_in(p)]))
        rc.translate(self.schema, self.files, call=call)
        good = rc.load_compiled(self.files, self.schema)["rules"]["sets.A2"]
        bad = json.loads(json.dumps(rules["sets.A2"]))
        bad["write"]["update"]["columns"].append("no_such_column")
        out = rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(bad)), only={"sets.A2"},
                           force=True)
        self.assertEqual(out["kept_earlier"], ["sets.A2"])
        self.assertIn("does not fit the state spec", out["unusable"]["sets.A2"])
        data = rc.load_compiled(self.files, self.schema)
        self.assertEqual(data["rules"]["sets.A2"], good)
        self.assertEqual(pg.check(self.schema, pg.load_rules(rc._rules_only(data))), [])

    def test_a_translation_that_does_not_fit_is_marked(self):
        rules = fixture_rules("heart")
        bad = json.loads(json.dumps(rules["sets.A2"]))
        bad["write"]["update"]["columns"].append("completed_at")
        call = self.answering(lambda p: json.dumps(bad if rule_in(p) == "sets.A2" else rules[rule_in(p)]))
        rc.translate(self.schema, self.files, call=call)
        entry = rc.load_compiled(self.files, self.schema)["rules"]["sets.A2"]
        self.assertTrue(any("completed_at" in p for p in entry["problems"]))

    def test_a_function_stays_the_text_pg_reads(self):
        path = self.files.schema
        path.write_text(path.read_text().replace(
            "## App code\n", "## App code\n- `estimate_1rm(weight, reps)` · sql: the one-rep maximum by Epley's "
            "formula, weight × (1 + reps / 30)\n"))
        self.schema = S.load(path)
        rules = fixture_rules("heart")
        body = ("CREATE FUNCTION heart.estimate_1rm(weight double precision, reps bigint) RETURNS double precision "
                "LANGUAGE sql IMMUTABLE AS $$ SELECT weight * (1 + reps / 30.0) $$")

        def answer(p):
            return json.dumps({"function": body}) if "estimate_1rm" in p.split("\n")[0] else json.dumps(rules[rule_in(p)])
        rc.translate(self.schema, self.files, call=self.answering(answer))
        loaded = pg.load_rules(self.files.path(".compiled.json"))  # as step 3 reads it
        self.assertEqual(loaded.functions["estimate_1rm"], body)
        self.assertEqual(pg.check(self.schema, loaded), [])
        notes = rc.load_compiled(self.files, self.schema)["function_notes"]["estimate_1rm"]
        self.assertEqual(notes["status"], "untested")
        self.assertEqual(rc.data_entry(rc.load_compiled(self.files, self.schema), "estimate_1rm")["sql"], body)

    def test_the_first_call_of_a_shared_system_runs_alone(self):
        order: list[str] = []
        started = threading.Event()

        def call(prompt, system, effort):
            order.append(prompt)
            started.set()
            return "{}", {"effort": effort}
        jobs = [llmcalls.Job(i, f"p{i}", "shared", "high") for i in range(5)] + [llmcalls.Job("x", "px", "alone", "high")]
        uncached_used = []
        answers = rc.run_warm(jobs, call, 4, uncached=lambda p, s, e: (uncached_used.append(p) or "{}", {"effort": e}))
        self.assertEqual(set(answers), {0, 1, 2, 3, 4, "x"})
        self.assertEqual(uncached_used, ["px"])
        self.assertEqual(order[0], "p0")  # the shared system's first call came before its other four
        self.assertEqual(sorted(order[1:]), ["p1", "p2", "p3", "p4"])


class FailedCalls(Work):
    """A call that failed (usage limit, no text) is recorded as failed with its reason, is no answer, and is made
    again by the next run without --force; a malformed answer stays an unusable answer."""

    @staticmethod
    def limit(prompt, system, effort):
        raise RuntimeError("usage limit: You've hit your 5-hour limit [subtype=success, api_error_status=429]")

    def test_examples_a_limit_cut_rule_is_called_again(self):
        out = rc.write_examples(self.schema, self.files, call=self.limit, workers=2)
        self.assertEqual(out["unusable"], {})
        self.assertEqual(len(out["failed"]), out["calls"])
        self.assertTrue(all("hit your 5-hour limit" in e for e in out["failed"].values()))
        logged = [json.loads(line) for line in self.files.calls.read_text().splitlines()]
        self.assertTrue(all("usage limit" in r["error"] for r in logged))
        again = rc.write_examples(self.schema, self.files, call=self.answering(lambda p: "[]"), workers=2)
        self.assertEqual(again["calls"], out["calls"])  # nothing was counted as answered

    def test_examples_an_empty_text_is_failed_and_malformed_text_is_unusable(self):
        rid = rc.example_targets(self.schema)[0][0]
        call = self.answering(lambda p: "" if rule_in(p) == rid else "no idea")
        out = rc.write_examples(self.schema, self.files, call=call, workers=2)
        self.assertIn("no text", out["failed"][rid])
        self.assertNotIn(rid, out["unusable"])
        self.assertTrue(all(v.startswith("not JSON") for v in out["unusable"].values()))
        self.assertTrue(out["unusable"])

    def test_translate_a_limit_cut_rule_is_failed_not_unusable(self):
        out = rc.translate(self.schema, self.files, call=self.limit, workers=2)
        self.assertEqual(out["unusable"], {})
        self.assertEqual(len(out["failed"]), out["calls"])
        self.assertEqual(rc.translate(self.schema, self.files, call=self.limit, workers=2)["calls"], out["calls"])

    def test_find_fixes_a_failed_call_gives_no_verdict(self):
        failed: dict = {}
        result = {"rules": {"sets.S1": "failed"}, "examples": {}, "functions": {}}
        try:
            v = rc.find_fixes(self.schema, self.files, result, call=self.limit, only={"sets.S1"}, failed=failed)
        except Exception as e:  # noqa: BLE001 - the fixture may lack a translation to review; not what is tested
            self.skipTest(f"no review prompt for the fixture: {e}")
        self.assertEqual(v, {})
        self.assertIn("sets.S1", failed)


class Examples(Work):
    def test_answers_become_numbered_examples(self):
        def answer(p):
            rid = rule_in(p)
            return json.dumps([{"kind": "refuse", "as": "alice", "given": {}, "statements": ["SELECT 1"], "by": rid},
                               {"kind": "accept", "as": "alice", "given": {}, "statements": ["SELECT 1"]}])
        out = rc.write_examples(self.schema, self.files, call=self.answering(answer), workers=4)
        self.assertEqual(out["calls"], len(rc.example_targets(self.schema)))
        ex = rc.load_examples(self.files)
        self.assertEqual(ex[0]["id"], f"{ex[0]['rule']}#1")
        self.assertTrue(all(e["sentence_sha256"] for e in ex))
        reads = [e for e in ex if e["rule"] == "sets.A1"]
        self.assertEqual(rc.coverage_problems("sets.A1", "read", reads), ["sets.A1 has no read example"])
        self.assertEqual(rc.write_examples(self.schema, self.files, call=self.answering(answer))["calls"], 0)

    def test_a_read_that_calls_a_function_counts_as_its_call(self):
        """A function returning rows is tested by reads over it (t1's suggest_foods, 2026-11-30)."""
        read = {"kind": "read", "as": "u1", "statements": ["SELECT count(*) <= 2 FROM nb.suggest_foods(NULL::text, 2)"]}
        other = {"kind": "read", "as": "u1", "statements": ["SELECT * FROM nb.not_suggest_foods(1)"]}
        self.assertEqual(rc.coverage_problems("suggest_foods", "function", [read]), [])
        self.assertEqual(rc.coverage_problems("suggest_foods", "function", [other]),
                         ["suggest_foods has no function example"])
        self.assertEqual(rc.coverage_problems("suggest_foods", "function", []), ["suggest_foods has no function example"])

    def test_what_makes_an_example_unrunnable(self):
        p = rc.example_problems(self.schema, {"kind": "accept", "as": "alice", "statements": ["UPDATE heart.sets SET reps = 1"],
                                              "given": {"heart.sets": [{"reps": 1}], "heart.nope": []},
                                              "after": {"heart.sets": [{"colour": "red"}]}})
        self.assertIn("given: a row of heart.sets lacks its key id", p)
        self.assertIn("given: heart.nope is not a table of the state spec", p)
        self.assertIn("after: heart.sets has no column colour", p)
        self.assertEqual(rc.example_problems(self.schema, {"kind": "maybe"}),
                         ["kind is refuse, accept, read, function, unviolable or broken, not 'maybe'"])
        self.assertEqual(rc.example_problems(self.schema, {"kind": "unviolable", "claim": "never", "because": ""}),
                         ["an unviolable claim is kept_by_rule or allows_all_visible, not 'never'",
                          "an unviolable claim names the rule that makes it so (because: an id, or a list of ids)"])
        listed = {"kind": "unviolable", "claim": "kept_by_rule", "because": ["sets.A2", " "]}
        self.assertEqual(rc.example_problems(self.schema, listed),
                         ["an unviolable claim names the rule that makes it so (because: an id, or a list of ids)"])
        self.assertEqual(rc.example_problems(self.schema, {**listed, "because": ["sets.A2", "sets.T1"]}), [])
        broken = {"kind": "broken", "given": {"heart.rest": [{"id": "r1", "user_id": "alice"}]}}
        self.assertEqual(rc.example_problems(self.schema, broken),
                         ["a broken example lists the keys of the rows that break it (violations)"])
        self.assertEqual(rc.example_problems(self.schema, {**broken, "violations": ["alice"]}), [])  # no user, no SQL


class Judge(Work):
    def test_a_refusal_must_name_the_rule(self):
        ex = {"kind": "refuse", "by": "sets.A2"}
        ok = {"result": "refused", "refused_by": ["sets.A2"]}
        self.assertIsNone(rc.judge(self.schema, ex, ok))
        self.assertIn("not by sets.A2", rc.judge(self.schema, ex, {"result": "refused", "refused_by": ["across.S1"]}))
        self.assertEqual(rc.judge(self.schema, ex, {"result": "accepted"}), "accepted, not refused")
        self.assertIn("not a refusal", rc.judge(self.schema, ex, {"result": "error", "sqlstate": "42703"}))

    def test_a_refusal_by_another_rule_does_not_test_the_rule(self):
        # A state constraint's refused example that an access sentence refuses first never reaches the constraint's
        # check, even when its by names that sentence: the example is for across.S1, so only across.S1 passes it.
        ex = {"kind": "refuse", "rule": "across.S1", "by": "sets.A2"}
        why = rc.judge(self.schema, ex, {"result": "refused", "refused_by": ["sets.A2"]})
        self.assertIn("not by across.S1, the rule it tests (its by names sets.A2)", why)
        self.assertIsNone(rc.judge(self.schema, ex, {"result": "refused", "refused_by": ["across.S1"]}))
        # named among others (two constraints broken at once) still passes
        self.assertIsNone(rc.judge(self.schema, {**ex, "by": "across.S1"},
                                   {"result": "refused", "refused_by": ["across.S1", "sets.S1"]}))

    def test_postgres_own_column_refusal_counts_for_the_tables_write_sentences(self):
        self.assertEqual(rc.refusal(self.schema, "42501", "permission denied for table sets"), (True, ["sets.A2"]))
        self.assertEqual(rc.refusal(self.schema, "42501", "sets.A2: the user may not change this row of heart.sets"),
                         (True, ["sets.A2"]))
        self.assertEqual(rc.refusal(self.schema, "23514", "across.S1: A ticked set … | sets.S1: weight …"),
                         (True, ["across.S1", "sets.S1"]))
        self.assertEqual(rc.refusal(self.schema, "42703", "column x does not exist"), (False, []))

    def test_rows_after_an_accepted_write(self):
        ex = {"kind": "accept", "after": {"heart.sets": [{"id": "s1", "completed": 1}]}, "gone": {"heart.rest": [{"id": "r1"}]}}
        tables = {"heart.sets": [{"id": "s1", "completed": 1, "weight": 60.0}], "heart.rest": []}
        self.assertIsNone(rc.judge(self.schema, ex, {"result": "accepted", "tables": tables}))
        tables["heart.rest"] = [{"id": "r1"}]
        self.assertIn("still has", rc.judge(self.schema, ex, {"result": "accepted", "tables": tables}))
        self.assertTrue(rc.same(True, 1) and rc.same("60", 60.0) and rc.same(None, None) and not rc.same(None, 0))

    def test_a_read_returns_exactly_its_rows(self):
        ex = {"kind": "read", "rows": [["s1"], ["s2"]]}
        self.assertIsNone(rc.judge(self.schema, ex, {"result": "accepted", "rows": [("s2",), ("s1",)]}))
        self.assertIsNotNone(rc.judge(self.schema, ex, {"result": "accepted", "rows": [("s1",)]}))
        f = {"kind": "function", "value": 93.3, "tolerance": 0.05}
        self.assertIsNone(rc.judge(self.schema, f, {"value": 93.333}))
        self.assertIsNotNone(rc.judge(self.schema, f, {"value": 90}))
        self.assertIsNone(rc.judge(self.schema, f, {"values": [93.333], "value": 93.333}))

    def test_a_set_returning_function_returns_its_rows(self):
        f = {"kind": "function", "value": ["2026-11-02", "2026-11-09"]}
        self.assertIsNone(rc.judge(self.schema, f, {"values": ["2026-11-09", "2026-11-02"]}))
        self.assertEqual(rc.judge(self.schema, f, {"values": ["2026-11-02"], "value": "2026-11-02"}),
                         "returned '2026-11-02', not ['2026-11-02', '2026-11-09']")
        self.assertIsNone(rc.judge(self.schema, {**f, "value": ["2026-02-10"]},
                                   {"values": ["2026-02-10"], "value": "2026-02-10"}))
        self.assertIsNone(rc.judge(self.schema, {**f, "value": []}, {"values": []}))
        self.assertEqual(rc.judge(self.schema, {**f, "value": "2026-01-01"}, {"values": []}),
                         "returned [], not '2026-01-01'")
        self.assertIsNone(rc.judge(self.schema, {**f, "value": [1, 2]}, {"values": [[1, 2]], "value": [1, 2]}))

    def test_a_timestamp_compares_with_the_text_an_example_writes(self):
        import datetime as dt
        got = rc._jsonable(dt.datetime(2026, 1, 2, 3, 4, 5))
        self.assertEqual(got, "2026-01-02 03:04:05")
        self.assertTrue(rc.same("2026-01-02T03:04:05", got) and rc.same("2026-01-02 03:04", "2026-01-02 03:04:00"))
        self.assertFalse(rc.same("2026-01-02 03:04:06", got))
        self.assertEqual(rc._jsonable(dt.date(2026, 1, 2)), "2026-01-02")

    def test_a_timestamp_with_time_zone_compares_with_the_wall_time_an_example_writes(self):
        # the database gives the session's offset; an example writes the app's wall time without one (ListenBrainz
        # v-2017-07-27's user.latest_import and playing_now.expires_at)
        import datetime as dt
        got = rc._jsonable(dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc))
        self.assertTrue(rc.same("2026-01-01 00:00:00", got) and rc.same("2026-01-01T00:00", got))
        self.assertFalse(rc.same("2026-01-01 00:00:01", got))
        # with an offset on both sides, the moments: the same instant in two zones is the same, two instants are not
        self.assertTrue(rc.same("2026-01-01T09:00:00+09:00", got) and rc.same("2026-01-01T00:00:00Z", got))
        self.assertTrue(rc.same("2026-01-01 09:00:00+0900", got) and rc.same("2026-01-01 09:00:00+09", got))
        self.assertFalse(rc.same("2026-01-01T00:00:00+09:00", got))
        self.assertFalse(rc.same("2026-01-01 00:00:00", "2026-01-01 00:00:00 UTC"))  # not a time this reads: text


class Port(Work):
    """A port's prompts show the app's own tables (cut from its setup SQL) and the tables the port adds, and state the
    app's column types; a new app's prompts are as before."""
    app = "heart_device"

    def setUp(self):
        super().setUp()
        self.setup_sql = self.dir / "setup.sql"
        self.setup_sql.write_text("-- pg_dump\nCREATE TABLE heart_port.outbox (\n    id text NOT NULL,\n"
                                  "    user_id text NOT NULL,\n    body text,\n    priority integer DEFAULT 0 NOT NULL,\n"
                                  "    status text,\n    reason text\n);\n\nALTER TABLE heart_port.outbox OWNER TO o;\n",
                                  encoding="utf-8")
        self.port = rc.Files.beside(self.dir / f"{self.app}.md", base="heart_port", setup_sql=self.setup_sql)

    def test_the_tables_are_the_apps_and_the_added_ones(self):
        text = rc.tables_sql(self.schema, self.port)
        self.assertIn("CREATE TABLE heart.outbox (\n    id text NOT NULL,", text)
        self.assertIn("-- added by the port: the app's database lacks it\nCREATE TABLE heart.rest (", text)
        self.assertIn("ends_at timestamp(0) with time zone", text)
        self.assertNotIn("CHECK (", rc.tables_sql(self.schema, self.port))

    def test_the_prompts_state_the_ports_types(self):
        for system in (rc.translate_system(self.schema, self.port), rc.examples_system(self.schema, self.port),
                       rc.fix_system(self.schema, self.port)):
            self.assertIn(rc.TYPES_PORT, system)
            self.assertNotIn(rc.TYPES_NEW, system)
        ex = rc.examples_system(self.schema, self.port)
        self.assertIn("<tables>\n-- added by the port: the app's database lacks it\nCREATE TABLE heart.rest", ex)
        self.assertIn("CREATE TABLE heart.outbox (\n    id text NOT NULL,", ex)
        self.assertIn("filled with a neutral value", ex)
        new = rc.examples_system(self.schema, self.files)
        self.assertIn(rc.TYPES_NEW, new)
        self.assertNotIn("<tables>", new)


class PortSchemas(unittest.TestCase):
    """A port over an app with tables in two schemas: a table of the second has the state spec's name
    <schema>__<table>, so two tables with one name in different schemas stay apart (pg.base_schemas)."""

    def test_each_schemas_table_is_shown_under_its_state_spec_name(self):
        schema = S.load(FIX / "atlas.md")
        setup = ("CREATE TABLE main_s.counts (\n    id text NOT NULL,\n    label text\n);\n\n"
                 "CREATE TABLE stats.counts (\n    id text NOT NULL,\n    label text,\n    weight integer\n);\n")
        text = rc.port_tables_sql(schema, setup, "main_s,stats")
        self.assertIn("CREATE TABLE atlas.counts (\n    id text NOT NULL,\n    label text\n);", text)
        self.assertIn("CREATE TABLE atlas.stats__counts (\n    id text NOT NULL,\n    label text,\n    weight integer",
                      text)


class TimeZone(Work):
    """Step 2's examples run in the state spec's time zone (its **Time zone** line), the one step 3 deploys the app in
    and step 4 runs the port in: the prompts say so with the clock's local time (dataact REQUIREMENTS.md §논문 서술,
    the time zone line)."""

    def zoned(self, line: str) -> S.StateSchema:
        path = self.dir / f"{self.app}.md"
        path.write_text(path.read_text(encoding="utf-8").replace("**Time zone** UTC", line), encoding="utf-8")
        return S.load(path)

    def test_the_clock_reads_local_time_in_the_apps_zone(self):
        self.assertEqual(rc.clock_local(None), dt.datetime(2026, 11, 24, 10, 0))
        self.assertEqual(rc.clock_local("America/Los_Angeles"), dt.datetime(2026, 11, 24, 2, 0))
        self.assertEqual(rc.clock_local("Asia/Seoul"), dt.datetime(2026, 11, 24, 19, 0))

    def test_every_prompt_states_the_state_specs_zone(self):
        schema = self.zoned("**Time zone** America/Los_Angeles")
        self.assertEqual(rc.zone_of(schema), "America/Los_Angeles")
        for system in (rc.translate_system(schema, self.files), rc.examples_system(schema, self.files),
                       rc.fix_system(schema, self.files), rc.confirm_system(schema, self.files)):
            self.assertIn("Every session runs in the app's time zone, America/Los_Angeles", system)
            self.assertIn("where the clock reads 2026-11-24 02:00:00.", system)

    def test_a_zone_per_user_is_each_sessions_users(self):
        schema = self.zoned("**Time zone** per user: `heart.workouts.name` in the row whose `user_id` is the user, "
                            "else Asia/Seoul")
        self.assertEqual(rc.zone_of(schema), "Asia/Seoul")
        system = rc.examples_system(schema, self.files)
        self.assertIn("Every session runs in the time zone of its user: heart.workouts.name of the user's row (the "
                      "row whose user_id is the user), read when the transaction starts, else Asia/Seoul", system)
        self.assertIn("in Asia/Seoul the clock reads 2026-11-24 19:00:00.", system)

    def test_app_json_no_longer_names_a_zone(self):
        app = self.dir / "app.json"
        app.write_text(json.dumps({"name": "x", "deploy": {"time_zone": "Asia/Seoul"}}), encoding="utf-8")
        with self.assertRaises(SystemExit) as cm:
            rc.Files.from_app(app, "run")
        self.assertIn("deploy.time_zone is gone", str(cm.exception))


class Declarations(Work):
    """A table's **Owner** and **Delete** lines get examples like a trigger's, written from a sentence the frame
    states for them, and the prompts say what the frame does (REQUIREMENTS.md §논문 서술, the line on a table entry's
    declarations); a trigger run at COMMIT is translated to commit parts."""
    app = "journal"

    def test_each_declaration_is_a_target_with_its_sentence(self):
        targets = {rid: (kind, sentence) for rid, kind, sentence in rc.example_targets(self.schema)}
        self.assertEqual(targets["entries.Owner"], (
            "declaration", "When the user adds a row of journal.entries, the app sets owner_id to the user who adds "
                           "it (me())."))
        self.assertEqual(targets["entries.Delete"][0], "declaration")
        self.assertIn("keeps the row and sets deleted_at to the transaction's time", targets["entries.Delete"][1])
        self.assertNotIn("lines.Owner", targets)
        self.assertEqual(rc.coverage_problems("entries.Owner", "declaration", []),
                         ["entries.Owner has no accept example"])

    def test_the_prompts_say_what_the_frame_does(self):
        translate = rc.translate_system(self.schema, self.files)
        self.assertIn("A table's **Owner** and **Delete** lines are not rules to translate", translate)
        self.assertIn('A trigger that begins "At COMMIT" translates to parts with timing "commit"', translate)
        self.assertIn("exoapp_unit", translate)
        examples = rc.examples_system(self.schema, self.files)
        self.assertIn("a declaration of a table (<table>.Owner, <table>.Delete)", examples)
        self.assertIn('first the triggers that begin "At COMMIT"', examples)
        self.assertIn("Every session runs in the app's time zone, Asia/Seoul", examples)

    def test_a_declaration_is_kept_apart_from_the_rules_and_its_sql_is_the_frames(self):
        data = {"format": pg.FORMAT, "rules": {}, "functions": {}, "function_notes": {}}
        result = {"build": None, "examples": {}, "rules": {}}
        rc._finish(self.schema, self.files, data, [], result)
        self.assertEqual(result["rules"]["entries.Owner"], "failed")  # no example yet
        self.assertEqual(data["declarations"]["entries.Owner"]["coverage"], ["entries.Owner has no accept example"])
        reqs = dict(rc.fix_requests(self.schema, data, [], result))
        self.assertIn("It has no translation: the frame's own SQL carries it out", reqs["entries.Delete"])
        done = rc.apply_fixes(self.schema, self.files, {"entries.Owner": {"fix": "sql", "rule": "entries.Owner"}},
                              result, 1, call=self.answering(lambda p: "[]"))
        self.assertEqual((done.get("frame"), done["sql"]), (["entries.Owner"], []))


class Fix(Work):
    def setUp(self):
        super().setUp()
        rules = fixture_rules("heart")
        rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(rules[rule_in(p)])))
        rc.save_examples(self.files, [
            {"id": "sets.S1#1", "rule": "sets.S1", "kind": "refuse", "as": "alice", "given": {},
             "statements": ["UPDATE heart.sets SET weight = -1"], "by": "sets.S1", "sentence_sha256": "x"},
            {"id": "rest.S1#1", "rule": "rest.S1", "kind": "refuse", "as": "alice", "given": {},
             "statements": ["INSERT INTO heart.rest (ends_at) VALUES ('x')"], "by": "rest.S1", "sentence_sha256": "x"},
            {"id": "rest.A2#1", "rule": "rest.A2", "kind": "refuse", "as": "alice", "given": {},
             "statements": ["DELETE FROM heart.rest"], "by": "rest.A2", "sentence_sha256": "x"}])
        data = rc.load_compiled(self.files, self.schema)
        for rid in ("sets.S1", "rest.S1", "rest.A2"):
            data["rules"][rid].update(status="failed", examples={f"{rid}#1": "accepted, not refused"})
        rc.save_compiled(self.files, data)
        self.result = {"build": None, "rules": {"sets.S1": "failed", "rest.S1": "failed", "rest.A2": "failed"},
                       "examples": {f"{r}#1": {"result": "accepted"} for r in ("sets.S1", "rest.S1", "rest.A2")}}
        self.calls.clear()

    def test_each_failed_rule_gets_one_review_with_its_translation_and_examples(self):
        reqs = dict(rc.fix_requests(self.schema, rc.load_compiled(self.files, self.schema), rc.load_examples(self.files),
                                    self.result))
        self.assertEqual(set(reqs), {"sets.S1", "rest.S1", "rest.A2"})
        self.assertIn("Its translation:", reqs["sets.S1"])
        self.assertIn("accepted, not refused", reqs["sets.S1"])

    def test_only_the_named_failures_are_reviewed(self):
        answer = self.answering(lambda p: json.dumps({"fix": "example", "why": "x"}))
        verdicts = rc.find_fixes(self.schema, self.files, self.result, call=answer, only={"rest.S1", "users.A9"})
        self.assertEqual(list(verdicts), ["rest.S1"])
        self.assertEqual(len(self.calls), 1)
        self.assertIn("Rule rest.S1:", self.calls[0][1])
        # filling under `among` writes nothing for a rule that already has its translation and examples
        self.assertEqual(rc.translate(self.schema, self.files, call=answer, among={"rest.S1"})["calls"], 0)
        self.assertEqual(rc.write_examples(self.schema, self.files, call=answer, among={"sets.T1"})["calls"], 1)
        self.assertEqual(rc.write_examples(self.schema, self.files, call=answer, among=set())["calls"], 0)

    def test_a_rule_that_still_fails_is_reviewed_again_and_nothing_goes_to_step_1(self):
        # Step 2 fixes its own failures (README.md §단계 2): an answer that blames the sentence is no verdict, and round
        # 2 reviews all three rules again (each run below fails the same three rules again)
        from unittest import mock
        sentences = {rid: s for rid, _, s in rc.example_targets(self.schema)}
        rc.save_examples(self.files, [{**e, "sentence_sha256": rc.sha(sentences[e["rule"]])}
                                      for e in rc.load_examples(self.files)])
        rules = fixture_rules("heart")
        verdict = {"rest.A2": {"fix": "sentence", "note": "May a user delete a rest that has ended?"},
                   "rest.S1": {"fix": "example", "note": "a rest needs a time"},
                   "sets.S1": {"fix": "sql", "note": "weight below zero"}}

        def answer(p):
            if p.startswith("Translate"):
                return json.dumps(rules[rule_in(p)])
            if p.startswith("Write the examples"):
                return json.dumps([{"kind": "refuse", "as": "alice", "given": {}, "statements": ["SELECT 1"],
                                    "by": "rest.S1"}])
            return json.dumps(verdict[re.match(r"Rule (\S+):", p).group(1)])
        with mock.patch.object(rc, "run_examples", lambda *a, **k: {**self.result, "summary": {}}):
            out = rc.fix_loop(self.schema, self.files, "unused", rounds=2, call=self.answering(answer),
                              only={"sets.S1", "rest.S1", "rest.A2"})
        reviews = [re.match(r"Rule (\S+):", p).group(1) for _, p in self.calls if p.startswith("Rule ")]
        self.assertEqual(sorted(reviews), ["rest.A2", "rest.A2", "rest.S1", "rest.S1", "sets.S1", "sets.S1"])
        first = [h["verdicts"] for h in out["history"] if "verdicts" in h][0]
        self.assertEqual(first, {"rest.A2": "unread", "rest.S1": "example", "sets.S1": "sql"})
        review = next(s for s, p in self.calls if p.startswith("Rule "))  # the reviewer's shared instructions
        self.assertIn('{"fix": "sql" | "function" | "example", "rule"', review)
        self.assertNotIn('| "sentence"', review)
        self.assertFalse(self.files.path(".sentences.md").exists())

    def test_what_still_fails_is_told_in_words_without_the_translation(self):
        # 2e (README.md §단계 2, part 4): the developer reads the failures, not the SQL
        said = {"summary": "u1 could set a negative weight.",
                "examples": [{"id": "sets.S1#1", "situation": "alice has a set", "write": "alice sets its weight to -1",
                              "expected": "refused: a weight is never negative", "actual": "nothing refused it"}]}
        out = rc.explain_failures(self.schema, self.files, {**self.result, "rules": {**self.result["rules"],
                                                                                    "rest.A2": "passed"}},
                                  call=self.answering(lambda p: json.dumps(said)))
        self.assertEqual((out["calls"], out["explained"], out["errors"]), (2, ["rest.S1", "sets.S1"], []))
        prompts = {re.match(r"Explain rule (\S+):", p).group(1): (s, p) for s, p in self.calls}
        system, prompt = prompts["sets.S1"]
        self.assertIn("Sentence: ", prompt)
        self.assertIn("accepted, not refused", prompt)
        translation = json.dumps(rc.load_compiled(self.files, self.schema)["rules"]["sets.S1"]["constraint"])
        self.assertNotIn(translation[:40], system + prompt)
        self.assertIn("write no SQL", system)
        self.assertNotIn("natural Korean", system)
        kept = json.loads(self.files.path(".failures.json").read_text())
        self.assertEqual(kept["sets.S1"], said)
        self.files.language = "ko"
        self.assertIn("natural Korean", rc.explain_system(self.schema, self.files))

    def test_verdicts_are_carried_out(self):
        verdict = {"sets.S1": {"fix": "sql", "note": "weight below zero"},
                   "rest.S1": {"fix": "example", "note": "a rest needs a time"}}
        rules = fixture_rules("heart")

        def answer(p):
            if p.startswith("Translate"):
                return json.dumps(rules[rule_in(p)])
            return json.dumps([{"kind": "refuse", "as": "alice", "given": {}, "statements": ["SELECT 1"], "by": "rest.S1"}])
        done = rc.apply_fixes(self.schema, self.files, verdict, self.result, 1, call=self.answering(answer))
        self.assertEqual(done["sql"], ["sets.S1"])
        self.assertEqual(done["example"], ["rest.S1"])
        self.assertNotIn("sentence", done)
        translated = [p for _, p in self.calls if p.startswith("Translate")]
        self.assertEqual(len(translated), 1)
        self.assertIn("Failed examples", translated[0])
        self.assertIn("weight below zero", translated[0])
        rewrite = [(s, p) for s, p in self.calls if p.startswith("Write the examples")]
        self.assertEqual(len(rewrite), 1)
        self.assertIn("a rest needs a time", rewrite[0][1])
        self.assertNotIn("GROUP BY user_id", rewrite[0][0] + rewrite[0][1])  # no translation reaches the writer
        self.assertEqual(len(self.files.path(".fixes.jsonl").read_text().splitlines()), 2)

    def test_what_an_undone_translation_broke_reaches_its_next_review_and_translation(self):
        data = rc.load_compiled(self.files, self.schema)
        data["rules"]["sets.S1"]["broke"] = [{"example": "rest.S1#1", "rule": "rest.S1", "what": "P0001 broken"}]
        rc.save_compiled(self.files, data)
        reqs = dict(rc.fix_requests(self.schema, rc.load_compiled(self.files, self.schema),
                                    rc.load_examples(self.files), self.result))
        self.assertIn("was undone", reqs["sets.S1"])
        self.assertIn('"id": "rest.S1#1"', reqs["sets.S1"])
        self.assertNotIn("was undone", reqs["rest.S1"])
        rules = fixture_rules("heart")
        rc.apply_fixes(self.schema, self.files, {"sets.S1": {"fix": "sql", "note": "weight below zero"}}, self.result, 1,
                       call=self.answering(lambda p: json.dumps(rules[rule_in(p)])))
        [translated] = [p for _, p in self.calls if p.startswith("Translate")]
        self.assertIn("must keep them passing", translated)
        self.assertIn("P0001 broken", translated)
        # a new translation of the same sentence keeps the note; a changed sentence would start without it
        self.assertEqual(rc.load_compiled(self.files, self.schema)["rules"]["sets.S1"]["broke"][0]["example"],
                         "rest.S1#1")

    def test_changed_translations_compare_the_translation_not_its_results(self):
        before = {"rules": {"a.T1": {"trigger": [1], "status": "failed"}, "a.S1": {"constraint": {"v": "x"}}},
                  "functions": {"f": "CREATE A", "g": "CREATE G"}}
        after = {"rules": {"a.T1": {"trigger": [2], "status": "passed"},
                           "a.S1": {"constraint": {"v": "x"}, "status": "passed", "examples": {"a.S1#1": "pass"}}},
                 "functions": {"f": "CREATE B", "g": "CREATE G"}}
        self.assertEqual(rc.changed_translations(before, after), ["a.T1", "f"])


def claim(rid: str, name: str, because: str, agree: bool | None = None, why: str = "", n: int = 2) -> dict:
    """A rule's claim that no write breaks it, confirmed (agree) or not yet (None)."""
    out = {"id": f"{rid}#{n}", "rule": rid, "kind": "unviolable", "claim": name, "because": because,
           "why": "the claimant's reason"}
    return out if agree is None else {**out, "confirmed": {"agree": agree, "why": why}}


class Unviolable(Work):
    """A rule no write can break has no refused example (REQUIREMENTS.md, the two-process line): the example writer
    claims so instead, a call that sees the sentences but no example confirms it, and the rule passes on its accepted
    write ("allows_all_visible") or on its accepted write and a broken state its check finds ("trigger_kept"); a claim
    not confirmed counts as a missing refused example."""

    def setUp(self):
        super().setUp()
        rules = fixture_rules("heart")
        rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(rules[rule_in(p)])))
        self.calls.clear()

    def test_the_writer_and_the_reviewer_are_told_of_claims(self):
        system = rc.examples_system(self.schema, self.files)
        for words in ('"kind": "unviolable"', '"allows_all_visible" | "kept_by_rule"', '"kind": "broken"',
                      "violations: the key", "an access write sentence that refuses such a write before the commit"):
            self.assertIn(words, system)
        self.assertIn('"unviolable"', rc.fix_system(self.schema, self.files))

    def test_a_claim_is_confirmed_by_a_call_that_never_sees_the_examples(self):
        written = {
            "rest.S1": [{"kind": "accept", "as": "alice", "given": {},
                         "statements": ["INSERT INTO heart.rest (ends_at) VALUES ('2026-11-24T10:01:30Z')"]},
                        {"kind": "unviolable", "claim": "trigger_kept", "because": "rest.T1",
                         "why": "the trigger replaces the rest"},
                        {"kind": "broken", "given": {"heart.rest": [{"id": "r1", "user_id": "alice"},
                                                                    {"id": "r2", "user_id": "alice"}]},
                         "violations": ["alice"]}],
            "rest.A2": [{"kind": "accept", "as": "alice", "given": {}, "statements": ["DELETE FROM heart.rest"]},
                        {"kind": "unviolable", "claim": "allows_all_visible", "because": "rest.A1",
                         "why": "the user sees only their own rest"}]}

        def answer(p):
            if p.startswith("The claim about"):
                rid = re.match(r"The claim about (\S+) \(", p).group(1)
                return json.dumps({"agree": rid == "rest.A2", "why": "a second insert leaves two rests"
                                   if rid == "rest.S1" else "every visible rest may be deleted"})
            return json.dumps(written[rule_in(p)])
        out = rc.write_examples(self.schema, self.files, call=self.answering(answer), only=set(written))
        self.assertEqual(out["calls"], 2)
        self.assertEqual((out["confirm"]["calls"], out["confirm"]["agreed"], out["confirm"]["disagreed"]),
                         (2, ["rest.A2#2"], ["rest.S1#2"]))
        confirms = [(sy, p) for sy, p in self.calls if p.startswith("The claim about")]
        self.assertEqual(len(confirms), 2)
        for system, prompt in confirms:
            self.assertNotIn("INSERT INTO heart.rest", system + prompt)  # no example's SQL reaches the confirmer
            self.assertNotIn("DELETE FROM", system + prompt)
            self.assertNotIn("GROUP BY user_id", system + prompt)  # nor the translation
            self.assertIn("## heart.rest", system)
        s1 = next(p for _, p in confirms if "rest.S1" in p)
        self.assertIn("Because of rest.T1: When a rest is added", s1)
        self.assertIn("the trigger replaces the rest", s1)
        ex = {e["id"]: e for e in rc.load_examples(self.files)}
        self.assertEqual(ex["rest.S1#2"]["confirmed"], {"agree": False, "why": "a second insert leaves two rests"})
        self.assertTrue(ex["rest.A2#2"]["confirmed"]["agree"])
        logged = [json.loads(line) for line in self.files.calls.read_text().splitlines()]
        confirm_logs = [r for r in logged if r["step"] == "2b confirm"]
        self.assertEqual(sorted(r["id"] for r in confirm_logs), ["rest.A2", "rest.S1"])
        self.assertTrue(all(r["effort"] == llmcalls.EFFORT["confirm_unviolable"] for r in confirm_logs))
        # a confirmed claim is not asked again
        again = rc.write_examples(self.schema, self.files, call=self.answering(answer), among=set(written))
        self.assertEqual((again["calls"], again["confirm"]["calls"]), (0, 0))

    def test_a_failed_confirming_call_leaves_the_claim_unconfirmed_and_it_is_asked_again(self):
        rc.save_examples(self.files, [claim("rest.A2", "allows_all_visible", "rest.A1")])

        def limit(prompt, system, effort):
            raise RuntimeError("usage limit")
        out = rc.confirm_claims(self.schema, self.files, call=limit)
        self.assertEqual((out["calls"], list(out["failed"])), (1, ["rest.A2#2"]))
        self.assertNotIn("confirmed", rc.load_examples(self.files)[0])
        self.assertIn("has not been confirmed yet", rc.claim_verdict("write", rc.load_examples(self.files)[0]))
        out = rc.confirm_claims(self.schema, self.files, call=self.answering(lambda p: '{"agree": true, "why": "ok"}'))
        self.assertEqual(out["agreed"], ["rest.A2#2"])
        # a claim that does not fit its rule's kind is no claim, and no call reads it
        rc.save_examples(self.files, [claim("rest.A2", "trigger_kept", "rest.T1")])
        self.assertEqual(rc.confirm_claims(self.schema, self.files, call=limit)["calls"], 0)
        self.assertIn("is for a state constraint", rc.claim_verdict("write", rc.load_examples(self.files)[0]))

    def test_rules_that_refuse_or_change_every_breaking_write_keep_a_constraint(self):
        # Firefly III 6.7.9's across.S10: an access write sentence (account_piggy_bank.A2) refuses, before the commit,
        # every write that would break it, so it has no refused example of its own; the claim names that rule, or
        # several, and a broken state backs it as it backs a trigger's
        rc.save_examples(self.files, [claim("rest.S1", "kept_by_rule", ["rest.A2", "rest.T1"])])
        out = rc.confirm_claims(self.schema, self.files, call=self.answering(lambda p: '{"agree": true, "why": "ok"}'))
        self.assertEqual(out["agreed"], ["rest.S1#2"])
        system, prompt = next((sy, p) for sy, p in self.calls if p.startswith("The claim about"))
        self.assertIn("Because of rest.A2: The user adds a rest and deletes it.", prompt)
        self.assertIn("Because of rest.T1: When a rest is added", prompt)
        self.assertIn("is refused by one of them", prompt)
        self.assertIn("A write that another rule refuses before the commit is not one the user can make", system)
        # how access meets a statement of several rows, which a claim on an access sentence rests on (across.S10's
        # first confirming call disagreed for want of it, 2026-11-27)
        self.assertIn("the second is checked against the state with the first already raised", system)
        confirmed = rc.load_examples(self.files)[0]
        self.assertEqual(rc.claim_verdict("constraint", confirmed), "pass")
        self.assertEqual(rc.coverage_problems("rest.S1", "constraint", [confirmed]),
                         ["rest.S1 has no accept example", "rest.S1 has no broken example"])
        self.assertIn("because rest.A2, rest.T1", rc.claim_verdict("constraint", {**confirmed, "confirmed": None}))
        # the earlier name, in examples written before the claim took access rules, reads the same
        old = {**confirmed, "claim": "trigger_kept", "because": "rest.T1"}
        self.assertEqual(rc.coverage_problems("rest.S1", "constraint", [old]),
                         ["rest.S1 has no accept example", "rest.S1 has no broken example"])

    def test_a_refused_claims_write_must_be_answered_and_is_checked_again(self):
        # Firefly III 6.7.9's across.S10 (SP.111.35): a confirming call named a write the claim's rules did not stop,
        # the rewrite never heard of it, and later rounds refused and confirmed the claim in turn
        write = "a second rest inserted in the same transaction, before rest.T1 replaces the first"
        refused = {**claim("rest.S1", "kept_by_rule", "rest.A2", agree=False, why="rest.A2 lets the user add rests"),
                   "confirmed": {"agree": False, "why": "rest.A2 lets the user add rests", "path": write}}
        accept = {"id": "rest.S1#1", "rule": "rest.S1", "kind": "accept", "as": "alice", "given": {},
                  "statements": ["INSERT INTO heart.rest (ends_at) VALUES ('2026-11-24T10:01:30Z')"]}
        rc.save_examples(self.files, [accept, refused])
        answered = {"kind": "unviolable", "claim": "kept_by_rule", "because": ["rest.A2", "rest.T1"],
                    "why": "rest.T1 replaces any earlier rest of the user",
                    "answers": [{"refusal": 1, "blocked_by": "rest.T1", "how": "rest.T1 deletes the first rest"}],
                    "confirmed": {"agree": True, "why": "copied by the writer"}}
        prompts = {}

        def answer(p):
            if p.startswith("The claim about"):
                prompts["confirm"] = p
                return json.dumps({"agree": True, "why": "rest.T1 stops the second rest"})
            prompts["examples"] = p
            return json.dumps([{k: v for k, v in accept.items() if k not in ("id", "rule")}, answered,
                               {"kind": "broken", "given": {"heart.rest": [{"id": "r1", "user_id": "alice"},
                                                                           {"id": "r2", "user_id": "alice"}]},
                                "violations": ["alice"]}])
        out = rc.write_examples(self.schema, self.files, call=self.answering(answer), only={"rest.S1"})
        # the writer hears the refused write and is told to answer it, or to give the claim up
        self.assertIn(f"(1) {write} (its reason: rest.A2 lets the user add rests)", prompts["examples"])
        self.assertIn("make no claim, and write the refused example through that write", prompts["examples"])
        # the rewritten examples carry the refusal, the writer's own confirmation is dropped, and the next confirming
        # call sees the refused write with the claimant's answer before it judges
        new = {e["id"]: e for e in rc.load_examples(self.files)}
        self.assertEqual(new["rest.S1#2"]["claim_refusals"],
                         [{"path": write, "why": "rest.A2 lets the user add rests", "because": ["rest.A2"]}])
        self.assertTrue(all(e.get("claim_refusals") for e in new.values()))
        self.assertEqual(out["confirm"]["agreed"], ["rest.S1#2"])
        self.assertIn(f"(1) {write}", prompts["confirm"])
        self.assertIn("Answer: stopped by rest.T1: rest.T1 deletes the first rest", prompts["confirm"])
        self.assertIn("check each of those writes first", rc.confirm_system(self.schema, self.files))
        self.assertEqual(rc.claim_verdict("constraint", new["rest.S1#2"]), "pass")
        # a claim made again without answering, or answering with a rule it does not name, fails without a call
        for answers in ([], [{"refusal": 1, "blocked_by": "rest.T9", "how": "?"}]):
            bare = {**new["rest.S1#2"], "because": ["rest.A2", "rest.T1"], "answers": answers}
            bare.pop("confirmed")
            rc.save_examples(self.files, [bare])
            self.assertIn("does not answer the earlier refusal (1) a second rest",
                          rc.claim_verdict("constraint", bare))
            got = rc.confirm_claims(self.schema, self.files, call=self.answering(lambda p: '{"agree": true}'))
            self.assertEqual((got["calls"], got["unanswered"]), (0, ["rest.S1#2"]))
        # a confirming call that disagrees names its write, which the next rewrite carries after the earlier one
        bare = {**bare, "answers": answered["answers"]}
        rc.save_examples(self.files, [bare])
        rc.confirm_claims(self.schema, self.files, call=self.answering(
            lambda p: json.dumps({"agree": False, "why": "a rule run", "path": "a rule run that adds a rest"})))
        again = rc.load_examples(self.files)
        self.assertEqual(again[0]["confirmed"]["path"], "a rule run that adds a rest")
        sentence = next(s for r, _, s in rc.example_targets(self.schema) if r == "rest.S1")
        self.assertEqual([r["path"] for r in rc.refusals_of(again, sentence)], [write, "a rule run that adds a rest"])
        # refusals of a sentence since changed are not carried
        self.assertEqual(rc.refusals_of(again, sentence + " (changed)"), [])

    def test_a_broken_example_must_find_exactly_its_rows(self):
        ex = {"kind": "broken", "violations": ["alice", 5]}
        self.assertIsNone(rc.judge(self.schema, ex, {"violations": ["5", "alice", "alice"]}))
        self.assertIn("found ['alice'], not ['5', 'alice']", rc.judge(self.schema, ex, {"violations": ["alice"]}))
        self.assertIn("found ['5', 'alice', 'bob']", rc.judge(self.schema, ex, {"violations": ["alice", "5", "bob"]}))
        self.assertIn("the constraint's check failed", rc.judge(self.schema, ex, {"error": "syntax error"}))

    def test_what_passes_and_what_fails(self):
        accepted = {"result": "accepted", "tables": {}}

        def accept(rid):
            return {"id": f"{rid}#1", "rule": rid, "kind": "accept", "as": "alice", "given": {},
                    "statements": ["SELECT 1"]}

        def broken(rid, n=3):
            return {"id": f"{rid}#{n}", "rule": rid, "kind": "broken", "violations": ["alice"],
                    "given": {"heart.rest": [{"id": "r1", "user_id": "alice"}, {"id": "r2", "user_id": "alice"}]}}
        examples = [
            accept("rest.A2"), claim("rest.A2", "allows_all_visible", "rest.A1", True),  # passes on its accept
            accept("rest.S1"), claim("rest.S1", "trigger_kept", "rest.T1", True), broken("rest.S1"),  # passes
            accept("sets.S1"), claim("sets.S1", "trigger_kept", "sets.T2", True),  # no broken example: fails
            accept("across.S1"),  # a claim the confirmer did not agree with: fails, the refused example missing
            claim("across.S1", "trigger_kept", "sets.T1", False, "ticking a set without weight is not changed"),
            accept("workouts.A2"), claim("workouts.A2", "allows_all_visible", "workouts.A1"),  # never confirmed
            accept("exercises.A2"), claim("exercises.A2", "trigger_kept", "exercises.T1", True)]  # wrong kind
        outcomes = {e["id"]: accepted for e in examples if e["kind"] == "accept"}
        outcomes["rest.S1#3"] = {"violations": ["alice"]}
        result = {"build": None, "examples": outcomes, "rules": {}}
        out = rc._finish(self.schema, self.files, rc.load_compiled(self.files, self.schema), examples, result)
        rules = out["rules"]
        self.assertEqual((rules["rest.A2"], rules["rest.S1"]), ("passed", "passed"))
        for rid in ("sets.S1", "across.S1", "workouts.A2", "exercises.A2"):
            self.assertEqual(rules[rid], "failed", rid)
        data = rc.load_compiled(self.files, self.schema)["rules"]
        self.assertEqual(data["sets.S1"]["coverage"], ["sets.S1 has no broken example"])
        self.assertEqual(data["across.S1"]["coverage"], ["across.S1 has no refuse example"])
        self.assertIn("was not confirmed: ticking a set without weight is not changed",
                      data["across.S1"]["examples"]["across.S1#2"])
        self.assertIn("has not been confirmed yet", data["workouts.A2"]["examples"]["workouts.A2#2"])
        self.assertIn("is for a state constraint", data["exercises.A2"]["examples"]["exercises.A2#2"])
        self.assertEqual(data["exercises.A2"]["coverage"], ["exercises.A2 has no refuse example"])
        self.assertEqual(data["rest.S1"]["unviolable"], {"claim": "trigger_kept", "because": "rest.T1",
                                                         "confirmed": True, "why": ""})
        self.assertEqual(out["summary"]["unviolable_confirmed"], ["rest.A2", "rest.S1", "sets.S1"])
        self.assertEqual(out["summary"]["unviolable_not_confirmed"], ["across.S1", "exercises.A2", "workouts.A2"])
        # the review of a claim not confirmed treats it as a missing refused example
        reqs = dict(rc.fix_requests(self.schema, rc.load_compiled(self.files, self.schema), examples, out))
        self.assertNotIn("rest.S1", reqs)
        self.assertIn("counts as a missing refused example", reqs["across.S1"])
        self.assertIn("ticking a set without weight is not changed", reqs["across.S1"])
        self.assertIn("- (missing) across.S1 has no refuse example", reqs["across.S1"])
        self.assertIn("by a state that breaks it (its broken example)", reqs["sets.S1"])
        self.assertIn("- (missing) sets.S1 has no broken example", reqs["sets.S1"])


HEART_GIVEN = {
    "heart.exercises": [{"id": "e_bench", "user_id": "alice", "name": "bench", "kind": "barbell"},
                        {"id": "e_plank", "user_id": "alice", "name": "plank", "kind": "duration"},
                        {"id": "e_squat", "user_id": "bob", "name": "squat", "kind": "barbell"}],
    "heart.workouts": [{"id": "w_a", "user_id": "alice", "name": "mon"}, {"id": "w_b", "user_id": "bob", "name": "tue"}],
    "heart.workout_exercises": [{"id": "we_bench", "workout_id": "w_a", "exercise_id": "e_bench"},
                                {"id": "we_plank", "workout_id": "w_a", "exercise_id": "e_plank"},
                                {"id": "we_squat", "workout_id": "w_b", "exercise_id": "e_squat"}],
    "heart.sets": [{"id": "s1", "exercise_id": "we_bench", "weight": None, "reps": None, "completed": 0},
                   {"id": "s9", "exercise_id": "we_squat", "weight": 100, "reps": 5, "completed": 0}]}

HEART_EXAMPLES = [
    {"rule": "across.S1", "kind": "refuse", "as": "alice", "statements": ["UPDATE heart.sets SET completed = 1 WHERE id = 's1'"],
     "by": "across.S1"},
    {"rule": "across.S1", "kind": "accept", "as": "alice",
     "statements": ["UPDATE heart.sets SET completed = 1 WHERE id = 's1'",
                    "UPDATE heart.sets SET weight = 60, reps = 5 WHERE id = 's1'"],
     "after": {"heart.sets": [{"id": "s1", "completed": 1, "completed_at": "2026-11-24T10:00:00Z"}]}},
    {"rule": "sets.A1", "kind": "read", "as": "alice", "statements": ["SELECT id FROM heart.sets"], "rows": [["s1"]]},
    {"rule": "sets.A2", "kind": "refuse", "as": "alice", "statements": ["UPDATE heart.sets SET completed_at = 'x' WHERE id = 's1'"],
     "by": "sets.A2"},
    {"rule": "sets.A2", "kind": "accept", "as": "alice", "statements": ["UPDATE heart.sets SET reps = 3 WHERE id = 's1'"],
     "after": {"heart.sets": [{"id": "s1", "reps": 3}]}},
    {"rule": "rest.S1", "kind": "refuse", "as": "alice",
     "statements": ["INSERT INTO heart.rest (ends_at) VALUES ('2026-11-24T10:01:30Z')",
                    "INSERT INTO heart.rest (ends_at) VALUES ('2026-11-24T10:02:00Z')"], "by": "rest.S1"},
    {"rule": "sets.T2", "kind": "accept", "as": "alice",  # wrong on purpose: a new set is not ticked
     "statements": ["INSERT INTO heart.sets (exercise_id, weight, reps) VALUES ('we_bench', 40, 10)"],
     "after": {"heart.sets": [{"exercise_id": "we_bench", "weight": 40, "completed": 1}]}},
]


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Seed(unittest.TestCase):
    """A port's given rows load into the app's own column types, and a NOT NULL column without a default that a row
    leaves out gets a neutral value (Firefly III's pilot: every example failed to load before)."""

    def test_given_rows_load_into_the_apps_types(self):
        db = rc.Database(DSN)
        name = f"exoapp_rc_seed_{db.run}"
        db.create(name)
        try:
            with db.admin(name) as c:
                c.execute('CREATE SCHEMA app; CREATE TABLE app.jobs (id integer PRIMARY KEY, active boolean NOT NULL, '
                          'at timestamp(0) without time zone NOT NULL, tags integer NOT NULL, note text, meta json, '
                          '"order" integer DEFAULT 0 NOT NULL)')
                fill = rc.neutral_fill(c, "app")
                self.assertEqual([col for col, _ in fill["jobs"]], ["id", "active", "at", "tags"])
                filled = rc.seed_rows(c, "app", {"ff.jobs": [
                    {"id": 1, "active": True, "at": "2026-01-02 03:04:05", "tags": 2, "meta": {"a": 1}},
                    {"id": 2, "active": 1}]}, fill)
                self.assertEqual(filled, {"ff.jobs": ["at", "tags"]})
                rows = c.execute('SELECT id, active, at::text, tags, meta::text, "order" FROM app.jobs ORDER BY id'
                                 ).fetchall()
                self.assertEqual([r[:4] + r[5:] for r in rows],
                                 [(1, True, "2026-01-02 03:04:05", 2, 0), (2, True, rc.CLOCK[:19], 0, 0)])
                self.assertEqual((json.loads(rows[0][4]), rows[1][4]), ({"a": 1}, None))
        finally:
            db.drop(name)

    def test_a_neutral_vector_has_the_columns_size(self):
        self.assertEqual(rc.neutral_vector("vector(3)"), "[1,1,1]")
        self.assertEqual(len(json.loads(rc.neutral_vector("vector(512)"))), 512)
        self.assertIsNone(rc.neutral_vector("vector"))  # no size: nothing to fill with
        self.assertIsNone(rc.neutral_vector("integer[]"))
        self.assertIsNone(rc.neutral_vector(None))

    def test_a_neutral_time_is_the_clocks_in_the_apps_zone(self):
        db = rc.Database(DSN)
        name = f"exoapp_rc_zone_{db.run}"
        db.create(name)
        try:
            with db.admin(name) as c:
                c.execute("CREATE SCHEMA app; CREATE TABLE app.t (at timestamp(0) without time zone NOT NULL, "
                          "day date NOT NULL, stamp timestamp(0) with time zone NOT NULL)")
                fill = dict(rc.neutral_fill(c, "app", "America/Los_Angeles")["t"])
                self.assertEqual(fill, {"at": "2026-11-24 02:00:00", "day": "2026-11-24", "stamp": rc.CLOCK})
        finally:
            db.drop(name)


class TwinExamples(Work):
    def test_step_4s_translation_finds_join_their_rules_examples(self):
        rules = fixture_rules("heart")
        rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(rules[rule_in(p)])))
        draft = {"draft": True, "kind": "refuse", "as": "alice", "rule": "sets.S1",
                 "given": {"heart.sets": [{"id": "s1", "exercise_id": "we", "weight": 1, "completed": 0}]},
                 "statements": ["UPDATE heart.sets SET weight = -1 WHERE id = 's1'"], "by": "sets.S1",
                 "why": "the port took a negative weight", "from": "step 4 twin, case api.sets.update"}
        triage = [{"case": "api.sets.update", "cause": "translation", "rules": ["sets.S1"], "example": draft},
                  {"case": "api.sets.store", "cause": "sentence", "rules": ["sets.T2"], "example": None},
                  {"case": "api.x", "cause": "translation", "rules": ["nope.S9"], "example": {**draft, "rule": "nope.S9"}}]
        out = rc.twin_examples(self.schema, self.files, triage)
        self.assertEqual(out["added"], {"sets.S1": 1})
        self.assertIn("api.x", out["skipped"])
        [ex] = [e for e in rc.load_examples(self.files) if e["rule"] == "sets.S1"]
        self.assertEqual(ex["id"], "sets.S1#twin1")
        self.assertNotIn("draft", ex)
        self.assertEqual(ex["from"], "step 4 twin, case api.sets.update")
        sentence = {rid: s for rid, _, s in rc.example_targets(self.schema)}["sets.S1"]
        self.assertEqual(ex["sentence_sha256"], rc.sha(sentence))  # so the example writer keeps it
        self.assertEqual(rc.write_examples(self.schema, self.files, call=self.answering(lambda p: "[]"),
                                           among={"sets.S1"})["calls"], 0)
        self.assertEqual(ex["twin"], {"case": "api.sets.update", "kind": "refuse", "statements": draft["statements"]})

    def test_a_rewrite_of_a_twin_examples_rule_keeps_checking_what_the_app_did(self):
        draft = {"draft": True, "kind": "accept", "as": "alice", "rule": "sets.T2", "given": {},
                 "statements": ["INSERT INTO heart.sets (exercise_id, weight) VALUES ('we', 5)"],
                 "after": {"heart.sets": [{"weight": 5, "completed": 0}]}, "why": "the port left completed NULL"}
        rc.twin_examples(self.schema, self.files, [{"case": "api.sets.store", "cause": "translation",
                                                    "rules": ["sets.T2"], "example": draft}])
        one = [{"kind": "accept", "as": "alice", "given": {}, "statements": ["SELECT 1"], "after": {}}]
        for _ in range(2):  # a review judged the examples wrong: the rule's examples are written again, twice
            self.calls.clear()
            rc.write_examples(self.schema, self.files, call=self.answering(lambda p: json.dumps(one)),
                              notes={"sets.T2": "the given rows are short"}, among={"sets.T2"})
            [(_, prompt)] = self.calls
            self.assertIn("Step 4 made these changes on the app itself", prompt)
            self.assertIn('"completed": 0', prompt)
            self.assertIn("the given rows are short", prompt)
            self.assertNotIn("the port left completed NULL", prompt)  # the triage's reason is not shown
        [ex] = [e for e in rc.load_examples(self.files) if e["rule"] == "sets.T2"]
        self.assertEqual(ex["twin_findings"][0]["case"], "api.sets.store")


class StoryExamples(Work):
    """Step 4's translation finds on a story-built app (story_examples): the situation goes to the rule's example
    writer, which decides the outcome from the sentence; the rule's examples carry it on through later rewrites."""
    situation = {"rule": "sets.S1", "rules": ["sets.S1"], "as": "alice", "now": "2026-11-20T10:00:00+00:00",
                 "given": {"heart.sets": [{"id": "s1", "exercise_id": "we", "weight": 60, "completed": 0}]},
                 "statements": ["UPDATE heart.sets SET weight = -1 WHERE id = 's1'"], "criterion": "s4.c1",
                 "story": "s4", "from": "step 4, story s4, criterion s4.c1"}
    triage = [{"id": "s4.c1", "story": "s4", "cause": "translation", "rules": ["sets.S1"],
               "why": "its SQL reads weight > -1", "situation": situation},
              {"id": "s5.c1", "story": "s5", "cause": "translation", "rules": ["sets.S1"]},
              {"id": "s6.c1", "story": "s6", "cause": "sentence", "rules": ["sets.T1"], "situation": situation},
              {"id": "s7.c1", "story": "s7", "cause": "translation", "rules": ["nope.S9"],
               "situation": {**situation, "rule": "nope.S9", "rules": ["nope.S9"]}}]
    one = [{"kind": "refuse", "as": "alice", "given": situation["given"], "statements": situation["statements"],
            "by": "sets.S1", "why": "weight is not negative"}]

    def test_a_situation_goes_to_its_rules_example_writer_without_the_outcome(self):
        out = rc.story_examples(self.schema, self.files, self.triage, call=self.answering(lambda p: json.dumps(self.one)))
        self.assertEqual(out["rules"], {"sets.S1": 1})
        self.assertEqual(set(out["skipped"]), {"s5.c1", "s7.c1"})  # no situation; a rule not in the state spec
        [(_, prompt)] = [c for c in self.calls if "examples for sets.S1" in c[1]]
        self.assertIn("Step 4 tested user stories on the app", prompt)
        self.assertIn("UPDATE heart.sets SET weight = -1 WHERE id = 's1'", prompt)
        self.assertIn('"weight": 60', prompt)
        self.assertNotIn("weight > -1", prompt)  # the triage's reason, which has read the translation, is not shown
        [ex] = [e for e in rc.load_examples(self.files) if e["rule"] == "sets.S1"]
        self.assertEqual(ex["kind"], "refuse")  # the writer's outcome
        self.assertEqual(ex["story_findings"][0]["criterion"], "s4.c1")

    def test_a_rewrite_keeps_the_situation_and_the_same_one_is_told_once(self):
        call = self.answering(lambda p: json.dumps(self.one))
        rc.story_examples(self.schema, self.files, self.triage[:1], call=call)
        rc.story_examples(self.schema, self.files, self.triage[:1], call=call)  # the same triage again
        self.calls.clear()
        rc.write_examples(self.schema, self.files, call=call, notes={"sets.S1": "the given rows are short"},
                          among={"sets.S1"})
        [(_, prompt)] = self.calls
        self.assertEqual(prompt.count("criterion s4.c1"), 1)
        self.assertIn("the given rows are short", prompt)
        [ex] = [e for e in rc.load_examples(self.files) if e["rule"] == "sets.S1"]
        self.assertEqual(len(ex["story_findings"]), 1)


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Run(Work):
    def setUp(self):
        super().setUp()
        rules = fixture_rules("heart")
        rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(rules[rule_in(p)])))
        exs = []
        for n, e in enumerate(HEART_EXAMPLES, 1):
            exs.append({"id": f"{e['rule']}#{n}", "given": HEART_GIVEN, **e})
        rc.save_examples(self.files, exs)

    def test_examples_run_each_in_its_own_database(self):
        out = rc.run_examples(self.schema, self.files, DSN, workers=4)
        verdicts = {k: v for e in rc.load_compiled(self.files, self.schema)["rules"].values()
                    for k, v in e.get("examples", {}).items()}
        wrong = {k: v for k, v in verdicts.items() if v != "pass"}
        self.assertEqual(list(wrong), ["sets.T2#7"], wrong)
        self.assertIn("after: no row of heart.sets", wrong["sets.T2#7"])
        self.assertEqual(out["rules"]["across.S1"], "passed")
        self.assertEqual(out["rules"]["sets.A2"], "passed")
        self.assertEqual(out["rules"]["sets.T2"], "failed")
        self.assertEqual(out["rules"]["sets.T1"], "failed")  # no example: its coverage is missing
        compiled = rc.load_compiled(self.files, self.schema)["rules"]
        # the tables each check is put on, from the build: across.S1's query links its two tables through a third
        self.assertEqual(compiled["across.S1"]["tables_read"],
                         ["heart.exercises", "heart.workout_exercises", "heart.sets"])
        self.assertEqual(compiled["sets.S1"]["tables_read"], ["heart.sets"])
        self.assertNotIn("tables_read", compiled["sets.A2"])  # only a state constraint has one
        with rc.Database(DSN).admin() as c:
            left = c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'exoapp_rc_%'").fetchone()[0]
        self.assertEqual(left, 0)

    def test_examples_run_in_the_apps_time_zone(self):
        path = self.files.schema  # the state spec's **Time zone** is every example's
        path.write_text(path.read_text(encoding="utf-8").replace("**Time zone** UTC",
                                                                 "**Time zone** America/Los_Angeles"), encoding="utf-8")
        self.schema = S.load(path)
        data = rc.load_compiled(self.files, self.schema)
        data["schema_sha256"] = self.schema.sha256  # the rules are the same; only the zone line changed
        rc.save_compiled(self.files, data)
        rc.save_examples(self.files, [{"id": "sets.A1#1", "rule": "sets.A1", "kind": "read", "as": "alice",
                                       "given": {}, "rows": [["America/Los_Angeles", "2026-11-24 02:00:00"]],
                                       "statements": ["SELECT current_setting('TimeZone'), now()::timestamp(0)::text"]}])
        outcome = rc.run_examples(self.schema, self.files, DSN)["examples"]["sets.A1#1"]
        rows = [list(r) for r in outcome.get("rows") or []]
        self.assertEqual(rows, [["America/Los_Angeles", "2026-11-24 02:00:00"]], outcome)

    def test_an_example_reads_the_examples_clock_however_it_asks(self):
        # CURRENT_DATE and LOCALTIMESTAMP are no functions the search_path could point at exoapp.now(): the statement
        # is rewritten as the agent interface rewrites it (pg.clock_sql), so they read CLOCK, not the machine's day
        stamp = rc.CLOCK[:19]
        rc.save_examples(self.files, [{"id": "sets.A1#1", "rule": "sets.A1", "kind": "read", "as": "alice",
                                       "given": {}, "rows": [[stamp[:10], stamp, stamp[:10]]],
                                       "statements": ["SELECT CURRENT_DATE::text, LOCALTIMESTAMP(0)::text, "
                                                      "'today'::date::text"]}])
        outcome = rc.run_examples(self.schema, self.files, DSN)["examples"]["sets.A1#1"]
        rows = [list(r) for r in outcome.get("rows") or []]
        self.assertEqual(rows, [[stamp[:10], stamp, stamp[:10]]], outcome)

    def test_a_function_example_with_a_user_calls_it_as_that_user(self):
        # ListenBrainz c3, 2026-11-27: external_playlists reads me(); called in the superuser's session, me() did not
        # resolve and every example failed through three fix rounds
        path = self.files.schema
        path.write_text(path.read_text(encoding="utf-8").replace(
            "## App code\n",
            "## App code\n- `my_exercise_count()` · sql: how many exercises the caller has in heart.exercises.\n"),
            encoding="utf-8")
        self.schema = S.load(path)
        data = rc.load_compiled(self.files, self.schema)
        data["schema_sha256"] = self.schema.sha256
        data["functions"] = {"my_exercise_count": "CREATE FUNCTION heart.my_exercise_count() RETURNS bigint "
                                                  "LANGUAGE sql STABLE AS $f$ SELECT count(*) FROM heart.exercises "
                                                  "WHERE user_id = me() $f$;"}
        rc.save_compiled(self.files, data)
        call = "SELECT heart.my_exercise_count()"
        rc.save_examples(self.files, [
            {"id": "my_exercise_count#1", "rule": "my_exercise_count", "kind": "function", "as": "alice",
             "given": HEART_GIVEN, "call": call, "value": 2},
            {"id": "my_exercise_count#2", "rule": "my_exercise_count", "kind": "function", "as": "bob",
             "given": HEART_GIVEN, "call": call, "value": 1},
            {"id": "my_exercise_count#3", "rule": "my_exercise_count", "kind": "function", "given": HEART_GIVEN,
             "call": "SELECT count(*) FROM heart_app.exercises", "value": 3}])
        out = rc.run_examples(self.schema, self.files, DSN, workers=3)["examples"]
        self.assertEqual(out["my_exercise_count#1"].get("value"), 2, out["my_exercise_count#1"])
        self.assertEqual(out["my_exercise_count#2"].get("value"), 1, out["my_exercise_count#2"])
        self.assertEqual(out["my_exercise_count#3"].get("value"), 3, out["my_exercise_count#3"])  # the superuser's

    def test_a_function_whose_rows_have_several_columns_is_compared_by_them(self):
        # Immich c3, 2026-11-27: timeline_buckets returns rows (timeBucket, count); its examples give objects of both
        # columns, and comparing only the first column failed it through four fix rounds
        path = self.files.schema
        path.write_text(path.read_text(encoding="utf-8").replace(
            "## App code\n",
            "## App code\n- `exercise_kinds()` · sql: each kind of the exercises in heart.exercises with how many.\n"),
            encoding="utf-8")
        self.schema = S.load(path)
        data = rc.load_compiled(self.files, self.schema)
        data["schema_sha256"] = self.schema.sha256
        data["functions"] = {"exercise_kinds": "CREATE FUNCTION heart.exercise_kinds() RETURNS TABLE(kind text, n "
                                               "bigint) LANGUAGE sql STABLE AS $f$ SELECT kind, count(*) FROM "
                                               "heart_app.exercises GROUP BY kind ORDER BY kind $f$;"}
        rc.save_compiled(self.files, data)
        call = "SELECT * FROM heart.exercise_kinds()"
        one = f"{call} WHERE kind = 'duration'"
        examples = [  # HEART_GIVEN's exercises: two barbell, one duration
            {"id": "exercise_kinds#1", "rule": "exercise_kinds", "kind": "function", "given": HEART_GIVEN,
             "call": call, "value": [{"kind": "duration", "n": 1}, {"kind": "barbell", "n": 2}]},
            {"id": "exercise_kinds#2", "rule": "exercise_kinds", "kind": "function", "given": HEART_GIVEN,
             "call": one, "value": {"kind": "duration", "n": 1}},
            {"id": "exercise_kinds#3", "rule": "exercise_kinds", "kind": "function", "given": HEART_GIVEN,
             "call": one, "value": "duration"},  # a plain value: the first column, as before
            {"id": "exercise_kinds#4", "rule": "exercise_kinds", "kind": "function", "given": HEART_GIVEN,
             "call": call, "value": [{"kind": "barbell", "n": 3}, {"kind": "duration", "n": 1}]}]
        rc.save_examples(self.files, examples)
        out = rc.run_examples(self.schema, self.files, DSN, workers=2)["examples"]
        verdicts = {e["id"]: rc.judge(self.schema, e, out[e["id"]]) for e in examples}
        self.assertEqual([verdicts[f"exercise_kinds#{n}"] for n in (1, 2, 3)], [None] * 3, out)
        self.assertIn("not", verdicts["exercise_kinds#4"])  # a wrong count fails

    def test_a_rule_that_does_not_build_stands_in_and_the_others_still_run(self):
        data = rc.load_compiled(self.files, self.schema)
        data["rules"]["sets.S1"]["constraint"]["violations"] = "SELEC id AS ident FROM heart.sets"
        rc.save_compiled(self.files, data)
        out = rc.run_examples(self.schema, self.files, DSN, workers=4)
        self.assertIsNone(out["build"])
        self.assertEqual(out["summary"]["stood_in"], ["sets.S1"])
        self.assertEqual(out["rules"]["sets.S1"], "failed")
        self.assertEqual(out["rules"]["across.S1"], "passed")  # another rule's examples ran
        entry = rc.load_compiled(self.files, self.schema)["rules"]["sets.S1"]
        self.assertEqual(entry["examples"], {})  # its own examples did not run
        self.assertIn("SELEC", entry["build_error"]["message"] + entry["build_error"]["near"])
        reqs = dict(rc.fix_requests(self.schema, rc.load_compiled(self.files, self.schema), rc.load_examples(self.files),
                                    out))
        self.assertIn("sets.S1", reqs)
        self.assertIn("does not build, so the others ran with a stand-in", reqs["sets.S1"])
        # once it builds again, the next run forgets the error
        data = rc.load_compiled(self.files, self.schema)
        data["rules"]["sets.S1"]["constraint"]["violations"] = fixture_rules("heart")["sets.S1"]["constraint"]["violations"]
        rc.save_compiled(self.files, data)
        out = rc.run_examples(self.schema, self.files, DSN, workers=4)
        self.assertNotIn("stood_in", out["summary"])
        self.assertNotIn("build_error", rc.load_compiled(self.files, self.schema)["rules"]["sets.S1"])

    def test_two_rules_that_do_not_build_both_stand_in(self):
        # two broken rules far apart in the rules' order: halving the rules found neither (ListenBrainz 2022)
        data = rc.load_compiled(self.files, self.schema)
        order = [s.id for s in rc.rules_of(self.schema) if s.id in data["rules"]]
        first = next(r for r in order if "constraint" in data["rules"][r])
        last = next(r for r in reversed(order) if "constraint" in data["rules"][r] and r != first)
        for rid in (first, last):
            data["rules"][rid]["constraint"]["violations"] = "SELEC id AS ident FROM heart.sets"
        rc.save_compiled(self.files, data)
        out = rc.run_examples(self.schema, self.files, DSN, workers=4)
        self.assertIsNone(out["build"])
        self.assertEqual(sorted(out["summary"]["stood_in"]), sorted([first, last]))

    def test_a_trigger_whose_if_holds_an_unbracketed_case_does_not_build(self):
        # the PL/pgSQL rule the prompts now state (rc.PLPGSQL): IF reads its condition up to the first THEN
        data = rc.load_compiled(self.files, self.schema)
        trigger = data["rules"]["sets.T2"]["trigger"]
        trigger[0]["body"] = "IF CASE WHEN true THEN true ELSE false END THEN NULL; END IF; " + trigger[0]["body"]
        rc.save_compiled(self.files, data)
        out = rc.run_examples(self.schema, self.files, DSN, workers=4)
        self.assertIsNone(out["build"])
        self.assertIn("sets.T2", out["summary"]["stood_in"])
        self.assertIn("IF (CASE", rc.PLPGSQL)

    def test_a_rule_that_does_not_fit_stands_in_and_the_others_still_run(self):
        data = rc.load_compiled(self.files, self.schema)
        data["rules"]["sets.A2"]["write"]["update"]["columns"].append("no_such_column")
        rc.save_compiled(self.files, data)
        out = rc.run_examples(self.schema, self.files, DSN, workers=4)
        self.assertIsNone(out["build"])
        self.assertEqual(out["summary"]["stood_in"], ["sets.A2"])
        self.assertEqual(out["rules"]["sets.A2"], "failed")
        self.assertEqual(out["rules"]["across.S1"], "passed")  # another rule's examples ran
        entry = rc.load_compiled(self.files, self.schema)["rules"]["sets.A2"]
        self.assertEqual(entry["examples"], {})  # its own examples did not run
        self.assertTrue(any("no_such_column" in p for p in entry["problems"]))
        reqs = dict(rc.fix_requests(self.schema, rc.load_compiled(self.files, self.schema), rc.load_examples(self.files),
                                    out))
        self.assertIn("does not fit the state spec", reqs["sets.A2"])

    def test_a_fix_that_breaks_rules_that_passed_is_undone(self):
        # sets.T2's example is wrong on purpose, so its review asks for new SQL; the new translation also raises on
        # every update of a set, which breaks the examples of across.S1 and sets.A2 that passed: the round undoes it
        sentences = {rid: s for rid, _, s in rc.example_targets(self.schema)}
        rc.save_examples(self.files, [{**e, "sentence_sha256": rc.sha(sentences[e["rule"]])}
                                      for e in rc.load_examples(self.files)])
        bad = [{"timing": "before", "events": ["insert", "update"],
                "body": "IF TG_OP = 'UPDATE' THEN RAISE EXCEPTION 'broken'; END IF;\n"
                        "NEW.id := coalesce(NEW.id, gen_random_uuid()::text);\nNEW.completed := coalesce(NEW.completed, 0);"}]

        def answer(p):
            if p.startswith("Translate"):
                return json.dumps({"trigger": bad})
            return json.dumps({"fix": "sql", "note": "a new set is ticked"})
        out = rc.fix_loop(self.schema, self.files, DSN, rounds=1, call=self.answering(answer), only={"sets.T2"})
        self.assertEqual([h["undone"] for h in out["history"] if "undone" in h], [{"sets.T2": ["across.S1", "sets.A2"]}])
        self.assertEqual((out["rules"]["across.S1"], out["rules"]["sets.A2"]), ("passed", "passed"))
        entry = rc.load_compiled(self.files, self.schema)["rules"]["sets.T2"]
        self.assertEqual(entry["trigger"], fixture_rules("heart")["sets.T2"]["trigger"])  # the earlier one is back
        self.assertEqual(sorted(b["example"] for b in entry["broke"]), ["across.S1#1", "across.S1#2", "sets.A2#5"])
        self.assertIn('"undone": "sets.T2"', self.files.path(".fixes.jsonl").read_text())
        with rc.Database(DSN).admin() as c:
            left = c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'exoapp_rc_%'").fetchone()[0]
        self.assertEqual(left, 0)


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class RunJournal(Work):
    """On PostgreSQL, the journal fixture: the declarations' examples run like a trigger's on the frame's SQL, a
    trigger run at COMMIT leaves its rows by the COMMIT, and the constraint sees them; every session is in Asia/Seoul,
    the state spec's zone."""
    app = "journal"

    def test_declarations_and_commit_time_triggers_meet_their_examples(self):
        rules = fixture_rules("journal")
        rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(rules[rule_in(p)])))
        entry = {"owner_id": "alice", "title": "t", "pinned": 0, "line_count": 0, "total": 0}
        rc.save_examples(self.files, [
            {"id": "entries.Owner#1", "rule": "entries.Owner", "kind": "accept", "as": "alice", "given": {},
             "statements": ["INSERT INTO journal.entries (id, title, pinned) VALUES ('e1', 'x', 0)"],
             "after": {"journal.entries": [{"id": "e1", "owner_id": "alice"}]}},
            {"id": "entries.Delete#1", "rule": "entries.Delete", "kind": "accept", "as": "alice",
             "given": {"journal.entries": [{"id": "e2", **entry}]},
             "statements": ["DELETE FROM journal.entries WHERE id = 'e2'"],
             "after": {"journal.entries": [{"id": "e2", "deleted_at": "2026-11-24T19:00:00"}]}},
            {"id": "entries.T1#1", "rule": "entries.T1", "kind": "accept", "as": "alice",
             "given": {"journal.entries": [{"id": "e3", **entry}]},
             "statements": ["INSERT INTO journal.lines VALUES ('l1', 'e3', 10)",
                            "INSERT INTO journal.lines VALUES ('l2', 'e3', 20)"],
             "after": {"journal.entries": [{"id": "e3", "line_count": 2, "total": 30}]}},
            {"id": "entries.S1#1", "rule": "entries.S1", "kind": "refuse", "as": "alice", "by": "entries.S1",
             "given": {"journal.entries": [{"id": "e4", **entry}]},
             "statements": ["INSERT INTO journal.lines VALUES ('l3', 'e4', 60), ('l4', 'e4', 60)"]}])
        out = rc.run_examples(self.schema, self.files, DSN, workers=4)
        compiled = rc.load_compiled(self.files, self.schema)
        verdicts = {**compiled["declarations"]["entries.Owner"]["examples"],
                    **compiled["declarations"]["entries.Delete"]["examples"],
                    **compiled["rules"]["entries.T1"]["examples"], **compiled["rules"]["entries.S1"]["examples"]}
        self.assertEqual(verdicts, {"entries.Owner#1": "pass", "entries.Delete#1": "pass", "entries.T1#1": "pass",
                                    "entries.S1#1": "pass"}, out["examples"])
        self.assertEqual((out["rules"]["entries.Owner"], out["rules"]["entries.Delete"]), ("passed", "passed"))

    def test_with_a_zone_per_user_each_example_runs_in_its_users_zone(self):
        path = self.files.schema
        path.write_text(path.read_text(encoding="utf-8").replace(
            "**Time zone** Asia/Seoul",
            "**Time zone** per user: `journal.prefs.zone` in the row whose `user_id` is the user, else UTC").replace(
            "## App code", "## journal.prefs · stored\nOne user's settings: the user and the user's time zone.\n\n"
            "| column | type | set by | what it holds |\n|---|---|---|---|\n"
            "| `user_id` | text, key | app | the user |\n| `zone` | text | user | the user's IANA time zone |\n\n"
            "**Access**\n- `prefs.A1` The user's own row.\n\n## App code"), encoding="utf-8")
        self.schema = S.load(path)
        rules = {**fixture_rules("journal"), "prefs.A1": {"read": {"visible": "user_id = me()", "hidden": []}}}
        rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(rules[rule_in(p)])))
        read = ["SELECT current_setting('TimeZone'), now()::timestamp(0)::text"]
        rc.save_examples(self.files, [
            {"id": "prefs.A1#1", "rule": "prefs.A1", "kind": "read", "as": "alice", "statements": read,
             "given": {"journal.prefs": [{"user_id": "alice", "zone": "America/New_York"}]},
             "rows": [["America/New_York", "2026-11-24 05:00:00"]]},
            {"id": "prefs.A1#2", "rule": "prefs.A1", "kind": "read", "as": "bob", "statements": read, "given": {},
             "rows": [["UTC", "2026-11-24 10:00:00"]]}])
        out = rc.run_examples(self.schema, self.files, DSN, workers=2)
        self.assertEqual(rc.load_compiled(self.files, self.schema)["rules"]["prefs.A1"]["examples"],
                         {"prefs.A1#1": "pass", "prefs.A1#2": "pass"}, out["examples"])


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class RunClaims(Work):
    """On PostgreSQL: a broken example's rows go in without triggers, and the constraint's translated violation query
    must find exactly its rows; a confirmed claim stands in for the refused write."""

    def test_a_broken_state_is_found_by_the_constraints_check(self):
        rules = fixture_rules("heart")
        rc.translate(self.schema, self.files, call=self.answering(lambda p: json.dumps(rules[rule_in(p)])))
        at = "2026-11-24T10:01:30Z"
        two = {"heart.rest": [{"id": "r1", "user_id": "alice", "ends_at": at},  # two rests: only without triggers
                              {"id": "r2", "user_id": "alice", "ends_at": at},
                              {"id": "r3", "user_id": "bob", "ends_at": at}]}
        rc.save_examples(self.files, [
            {"id": "rest.S1#1", "rule": "rest.S1", "kind": "accept", "as": "alice", "given": {},
             "statements": [f"INSERT INTO heart.rest (ends_at) VALUES ('{at}')"],
             "after": {"heart.rest": [{"user_id": "alice"}]}},
            claim("rest.S1", "trigger_kept", "rest.T1", True),
            {"id": "rest.S1#3", "rule": "rest.S1", "kind": "broken", "given": two, "violations": ["alice"]},
            {"id": "rest.A2#1", "rule": "rest.A2", "kind": "accept", "as": "alice",
             "given": {"heart.rest": [{"id": "r1", "user_id": "alice", "ends_at": at}]},
             "statements": ["DELETE FROM heart.rest WHERE id = 'r1'"], "gone": {"heart.rest": [{"id": "r1"}]}},
            claim("rest.A2", "allows_all_visible", "rest.A1", True),
            {"id": "sets.S1#1", "rule": "sets.S1", "kind": "broken", "violations": ["s2"],  # wrong on purpose
             "given": {"heart.sets": [{"id": "s1", "exercise_id": "we", "weight": -1, "reps": 5, "completed": 0},
                                      {"id": "s2", "exercise_id": "we", "weight": 10, "reps": 5, "completed": 0}]}}])
        out = rc.run_examples(self.schema, self.files, DSN, workers=4)
        self.assertEqual(out["examples"]["rest.S1#3"]["violations"], ["alice"])
        self.assertEqual((out["rules"]["rest.S1"], out["rules"]["rest.A2"]), ("passed", "passed"),
                         rc.load_compiled(self.files, self.schema)["rules"]["rest.S1"])
        self.assertNotIn("rest.S1#2", out["examples"])  # a claim runs nothing
        self.assertEqual(out["rules"]["sets.S1"], "failed")
        verdict = rc.load_compiled(self.files, self.schema)["rules"]["sets.S1"]["examples"]["sets.S1#1"]
        self.assertEqual(verdict, "the constraint's check found ['s1'], not ['s2']")
        with rc.Database(DSN).admin() as c:
            left = c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'exoapp_rc_%'").fetchone()[0]
        self.assertEqual(left, 0)


if __name__ == "__main__":
    unittest.main()
