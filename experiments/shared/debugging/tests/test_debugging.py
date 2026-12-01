"""Tests of the debugging process (README.md in the folder above). Offline: the ids the README's section 신고와 진단서의
형식 lists are the code's, a report is checked, a report finds its request in a trace, and the small readers (the
documentation's items, a statement's literal, a SELECT's columns, a refusal's rows) read what they should. On a
real PostgreSQL 16 (EXOAPP_PG_DSN, a throwaway superuser of a server started with -c max_prepared_transactions=20,
as ../../exoapp/tests/test_trace.py needs): the state just after a request rebuilt from the trace, and each Heart
scenario (heart_scenarios.py: one bug of each of the nine kinds, and the paths those nine do not take) diagnosed with
canned model answers, so the process's code is tested and no model is called.

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:<port>/postgres \\
      python3 -m unittest discover -s experiments/shared/debugging/tests -v
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1]
for p in (str(SHARED), str(SHARED / "exoapp" / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from debugging import checks as K  # noqa: E402
from debugging import confirm as C  # noqa: E402
from debugging import heart_scenarios as H  # noqa: E402
from debugging import model as M  # noqa: E402
from debugging import trace_back as T  # noqa: E402
from debugging.calls import EFFORT, MODEL, PROMPTS, Calls  # noqa: E402

DSN = os.environ.get("EXOAPP_PG_DSN")
try:
    import psycopg
except ImportError:
    psycopg = None
README = (HERE.parent / "README.md").read_text(encoding="utf-8")


def section(title: str) -> str:
    start = README.index(title)
    nxt = re.search(r"\n#{2,3} ", README[start + len(title):])
    return README[start:start + len(title) + (nxt.start() if nxt else len(README))]


class Contract(unittest.TestCase):
    """The ids the README promises the second experiment are the ones the code writes."""

    def test_the_nine_kinds_and_the_six_shapes_are_the_readmes(self):
        kinds = re.findall(r"^\| [^|]+ \| `(\w+)` \|", section("### 유형과 자리의 이름"), re.M)
        self.assertEqual(kinds[:9], list(M.KINDS))
        self.assertEqual(kinds[9:], list(M.SHAPES))
        tests = re.findall(r"`(\w+)`\(", section("### 유형과 자리의 이름"))
        self.assertEqual(tests, list(M.TESTS))
        self.assertEqual(set(M.FIX), set(M.KINDS))
        self.assertEqual(set(M.PRECEDENCE), set(M.KINDS))

    def test_every_call_names_its_model_and_effort_and_has_its_instructions(self):
        self.assertEqual(MODEL, "claude-opus-5-5")
        for name, effort in EFFORT.items():
            self.assertEqual(effort, "high")
            self.assertTrue((PROMPTS / f"{name}.md").read_text(encoding="utf-8").strip(), name)

    def test_a_report_is_checked(self):
        good = {"format": "exoapp-report/1", "id": "r1", "user": "alice", "at": "2026-11-27T10:00:00+09:00",
                "request": "x", "actual": "y", "expected": "z"}
        self.assertEqual(M.load_report(good)["user"], "alice")
        with self.assertRaises(M.ReportError) as cm:
            M.load_report({**good, "at": "2026-11-27T10:00:00", "expected": "", "until": "2026-11-27T09:00:00+09:00"})
        text = str(cm.exception)
        self.assertIn("no time zone", text)
        self.assertIn("expected is missing", text)


class Readers(unittest.TestCase):
    def test_a_report_finds_its_transactions_in_its_window(self):
        def ev(line, **kw):
            return {"line": line, **kw}
        events = [ev(1, kind="start", t="2026-11-27T10:00:00+00:00"),
                  ev(2, kind="transaction", phase="begin", txn="a", user="alice", session="s",
                     t="2026-11-27T10:00:01+00:00"),
                  ev(3, kind="statement", txn="a", n=1, user="alice", session="s", sql="UPDATE x", ok=True,
                     changes=[{"table": "heart.outbox", "op": "insert", "new": {"id": "m1"}, "by": {}}],
                     t="2026-11-27T10:00:01+00:00"),
                  ev(4, kind="transaction", phase="end", txn="a", committed=True, outcome="committed",
                     t="2026-11-27T10:00:02+00:00"),
                  ev(5, kind="transaction", phase="begin", txn="b", user="bob", session="s",
                     t="2026-11-27T10:00:03+00:00"),
                  ev(6, kind="code", function="send_message", table="heart.outbox", row='["m1"]', committed=True,
                     changes=[], t="2026-11-27T10:00:04+00:00"),
                  ev(7, kind="transaction", phase="begin", txn="c", user="alice", session="s",
                     t="2026-11-27T10:05:00+00:00")]
        schema = H.S.load(H.FIX / "heart_device.md")
        report = {"user": "alice", "at": "2026-11-27T10:00:00+00:00", "until": "2026-11-27T10:01:00+00:00"}
        ex = M.execution(events, report, schema)
        self.assertEqual(ex.txns, ["a"])
        self.assertEqual([c["line"] for c in ex.code_runs], [6])
        self.assertEqual(ex.kept_lines(), [4, 6])
        one = M.execution(events, {"user": "alice", "at": "2026-11-27T10:00:01.500000+00:00"}, schema)
        self.assertEqual(one.txns, ["a"])

    def test_the_documentations_items(self):
        doc = ("# heart\n\n## heart.rest (runtime)\nThe user's running rest.\n\n| column | type | set by | what it holds |"
               "\n|---|---|---|---|\n| `ends_at` | text | user | when it ends |\n\nWrites you may make:\n"
               "- `rest.A2` The user adds a rest and deletes it.\n\n## SQL functions you may call in a statement\n"
               "- `estimate_1rm(weight, reps)`: the estimated one-rep max\n")
        items = C.doc_items(doc, "heart")
        self.assertEqual(items["heart.rest"], "The user's running rest.")
        self.assertTrue(items["heart.rest.ends_at"].startswith("| `ends_at` |"))
        self.assertEqual(items["rest.A2"], "The user adds a rest and deletes it.")
        self.assertIn("estimate_1rm", items)

    def test_a_replay_rolls_back_only_what_the_agent_rolled_back(self):
        from debugging import db as DB
        self.assertFalse(DB.agent_rolled_back({"outcome": "committed"}))
        self.assertFalse(DB.agent_rolled_back({"outcome": "rolled_back", "error": {"kind": "concurrency"}}))
        self.assertTrue(DB.agent_rolled_back({"outcome": "rolled_back"}))
        self.assertTrue(DB.agent_rolled_back({"outcome": "rolled_back", "error": {"kind": "closed"}}))

    def test_small_readers(self):
        self.assertEqual(T.literal_for("UPDATE heart.sets SET weight = 62.5 WHERE id = 's1'", "weight"), "62.5")
        self.assertEqual(T.literal_for("INSERT INTO heart.outbox (body, priority) VALUES ('hi, coach', 1)", "body"),
                         "hi, coach")
        self.assertEqual(T.selected_words("SELECT completed_at FROM heart.sets WHERE id = 'x'"), {"completed_at"})
        self.assertEqual(T.selected_words("SELECT count(*) FROM (SELECT 1 FROM heart.rest) q"), {"count"})
        self.assertEqual(T.writer_kind("sets.T1#2"), ("rule", "sets.T1"))
        self.assertEqual(T.writer_kind("code send_message"), ("code", "send_message"))
        self.assertTrue(K.same(True, 1) and K.same("62.50", 62.5) and not K.same(63, 62.5))
        self.assertTrue(K.same_or_near("2026-11-27T12:33:17.568686Z", "2026-11-27T12:33:17Z"))
        self.assertFalse(K.same_or_near("2026-11-27T12:33:17Z", "2026-11-27T12:33:27Z"))
        self.assertFalse(K.same_or_near("10", "11"))
        self.assertTrue(K.gives("Your rest ends at 10:01:30.", "10:01:30"))
        self.assertTrue(K.gives("You did 3 sets today", "3"))
        self.assertFalse(K.gives("You did 2 sets today", "3"))
        self.assertTrue(K.rows_give([{"e1rm": 76.0}], "76 kg") and K.rows_give([{"n": 3}], "3"))
        self.assertTrue(K.rows_give([{"id": "a"}, {"id": "b"}], "2", count=2))
        self.assertFalse(K.rows_give([{"id": "s_bench2"}], "2") or K.rows_give([{"n": 1}], "3"))
        schema = H.S.load(H.FIX / "heart.md")
        rules = H.pg.load_rules(json.loads((H.FIX / "heart.compiled.json").read_text()))
        self.assertEqual(T.violating_rows("across.S1", ["s9"], rules, schema), [{"table": "heart.sets", "key": "id=s9"}])
        self.assertEqual(T.violating_rows("rest.S1", ["alice"], rules, schema), [])  # its ident is not the key
        self.assertEqual(T.trigger_writes(rules, "sets.T1", schema), {"heart.sets"})
        self.assertEqual(set(T.rule_reads(rules, "across.S1", schema)),
                         {"heart.sets", "heart.workout_exercises", "heart.exercises"})

    def test_the_seat_keeps_the_default_when_there_is_no_answer_that_fits(self):
        from debugging import developer as V
        seat = V.Seat(lambda q, c: {"meant": "maybe"}, {})
        self.assertIsNone(seat.ask(2, "meant", "Is it what you meant?", {}, "the default"))
        self.assertEqual((seat.entries[0]["by"], seat.entries[0]["answer"]), ("default", "the default"))
        self.assertIn("does not fit", seat.entries[0]["error"])
        seat = V.Seat(None, {})
        self.assertIsNone(seat.ask(1, "promised", "Promised?", {}, "yes"))
        self.assertEqual(seat.entries[0]["by"], "default")
        seat = V.Seat(lambda q, c: {"rule": "sets.S1", "new_rule": False, "by": "llm"}, {})
        self.assertEqual(seat.ask(2, "which_rule", "Which?", {}, "none")["rule"], "sets.S1")
        self.assertEqual(seat.entries[0]["by"], "llm")
        self.assertNotIn("by", seat.entries[0]["answer"])

    def test_a_check_of_the_wrong_shape_is_sent_back_once(self):
        schema = H.S.load(H.FIX / "heart.md")
        answers = iter([{"checks": [{"kind": "state", "sql": "UPDATE x"}]},
                        {"checks": [{"kind": "accepted", "value": True, "says": "taken"}]}])
        calls = Calls(fake={"write_checks": lambda prompt: next(answers)})
        got = K.write_checks({"user": "alice", "at": "2026-11-27T10:00:00+00:00", "request": "r", "actual": "a",
                              "expected": "e"}, schema, calls)
        self.assertEqual(got, [{"id": "c1", "kind": "accepted", "value": True, "says": "taken"}])
        self.assertEqual(len(calls.log), 2)
        prompt = K.schema_text(schema)
        self.assertNotIn("sets.T1", prompt)  # the check writer never sees the state rules
        self.assertIn("rest_notification", prompt)


def fake_calls(sc: H.Scenario) -> Calls:
    fake = {"compare_documentation": H.NOTHING, "ask_sentence": H.ask({}),
            "expected_output": {"outputs": []}, **sc.fake}
    return Calls(fake=fake)


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Heart(unittest.TestCase):
    """Each kind of bug in the Heart test app, diagnosed from its trace with canned model answers."""

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(prefix="dbg-heart-"))

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def diagnose(self, kind: str, **answers) -> dict:
        sc = H.SCENARIOS[kind]
        if answers:
            sc = H.Scenario(**{**sc.__dict__, "fake": {**sc.fake, **answers}})
        got = H.run(sc, DSN, self.work / kind, calls=fake_calls(sc))
        self.assertEqual(got["got"], got["expected"], json.dumps(got["diagnosis"], indent=1, default=str)[:6000])
        self.assertTrue(got["diagnosis"]["found"])
        self.assertIsNone(got["diagnosis"]["undecided"])
        return got["diagnosis"]

    def test_state_documentation(self):
        d = self.diagnose("state_documentation")
        doc = next(t for c in d["candidates"] for t in c["tests"] if t["test"] == "compare_documentation")
        self.assertEqual([x["place"] for x in doc["differs_from_the_state_spec"]], ["rest.A2"])

    def test_agent_planning(self):
        d = self.diagnose("agent_planning")
        again = next(t for c in d["candidates"] for t in c["tests"] if t["test"] == "recompose")
        self.assertEqual((again["succeeded"], again["runs"]), (5, 5))

    def test_state_schema(self):
        self.diagnose("state_schema")

    def test_state_schema_from_a_check_that_could_not_be_written(self):
        # the first real run's check writer saw weight as an integer and wrote no check for 62.5 kg
        d = self.diagnose("state_schema", write_checks={"checks": [
            {"cannot": "set s_bench1 weighs 62.5 kg", "why": "heart.sets.weight holds whole numbers"}]})
        self.assertEqual(d["differences"][0]["shape"], None)

    def test_rule_sentence(self):
        d = self.diagnose("rule_sentence")
        off = next(t for c in d["candidates"] for t in c["tests"] if t["test"] == "disable_and_replay")
        self.assertTrue(off["gone"])
        self.assertEqual(d["causes"][0]["fix"]["step"], 1)

    def test_rule_sentence_when_the_sentence_gives_the_stamp_as_a_moment(self):
        # the first real run's sentence call gave the stamp to the microsecond of the transaction's begin
        self.diagnose("rule_sentence", ask_sentence=H.stamped)

    def test_rule_translation(self):
        d = self.diagnose("rule_translation")
        self.assertEqual(d["causes"][0]["fix"]["step"], 2)

    def test_leftover_rows(self):
        d = self.diagnose("leftover_rows")
        rows = d["causes"][0]["fix"]["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["table"], rows[0]["writer"]), ("heart.sets", "sets.T2"))

    def test_state_code_connection(self):
        d = self.diagnose("state_code_connection")  # two differences name it by two candidates: one cause
        self.assertEqual(len(d["causes"]), 1)

    def test_library_code(self):
        self.diagnose("library_code")

    def test_concurrency_timeout(self):
        d = self.diagnose("concurrency_timeout")
        alone = next(t for c in d["candidates"] for t in c["tests"] if t["test"] == "replay_alone")
        self.assertTrue(alone["passed_alone"])
        self.assertGreaterEqual(alone["same_failures"], 1)

    def test_a_transaction_the_server_rolled_back_runs_to_its_commit_when_sent_alone(self):
        # wger 2.0's trial, conc-01: the UPDATE of the transaction is cancelled by a session that committed after the
        # snapshot, the transaction ends rolled back with that failure; sent alone it commits
        d = self.diagnose("concurrency_timeout_at_statement")
        alone = next(t for c in d["candidates"] for t in c["tests"] if t["test"] == "replay_alone")
        self.assertEqual([e["outcome"] for e in alone["replay"]], ["committed"])
        self.assertTrue(alone["passed_alone"])

    # ── the paths the nine do not take: an SQL function called again, a question answered wrongly ────────────────
    def test_an_sql_function_a_trigger_calls(self):
        d = self.diagnose("library_code_sql")
        again = next(t for c in d["candidates"] for t in c["tests"] if t["test"] == "rerun_code")
        self.assertEqual([(x["args"], x["returned"], x["expected"]) for x in again["calls"]], [([60, 10], 60, 80.0)])
        self.assertEqual(d["causes"][0]["fix"]["step"], 2)  # an SQL function goes back to step 2
        rule = next(c for c in d["candidates"] if c["place"] == "sets.T3")
        self.assertEqual(rule["verdict"], "ruled_out")  # with sets.T3 off, e1rm stays empty: the difference stays

    def test_an_sql_function_a_trigger_calls_that_changed_no_row(self):
        # wger 2.0's trial, lib-01: the trigger worked on its row and wrote the value that was there, so no row of the
        # table the check reads changed; the trigger and the function it calls are the candidates
        d = self.diagnose("library_code_sql_unchanged")
        self.assertEqual(d["differences"][0]["shape"], "wrong_value")  # the join has the set, whose reps did change
        self.assertIn("sets.T4", [c["place"] for c in d["candidates"]])
        again = next(t for c in d["candidates"] for t in c["tests"] if t["test"] == "rerun_code")
        self.assertEqual([(x["args"], x["returned"], x["expected"]) for x in again["calls"]], [([60, 10], 76, 80.0)])

    def test_an_sql_function_the_agents_read_calls(self):
        d = self.diagnose("library_code_sql_read")
        self.assertEqual(d["differences"][0]["shape"], "wrong_answer")
        again = next(t for c in d["candidates"] for t in c["tests"] if t["test"] == "rerun_code")
        self.assertEqual([(x["args"], x["returned"]) for x in again["calls"]], [([60, 8], 60)])

    def test_a_read_that_misses_rows_the_access_rule_hides(self):
        d = self.diagnose("wrong_answer_hidden")
        a1 = next(c for c in d["candidates"] if c["place"] == "sets.A1")
        self.assertEqual(a1["ref"]["hidden"], 3)  # s_bench1, s_bench2 (unticked, alice's) and bob's s_squat1
        off = next(t for t in a1["tests"] if t["test"] == "disable_and_replay")
        self.assertTrue(off["gone"])  # with sets.A1 off, the read counts the three sets
        asked = next(t for t in a1["tests"] if t["test"] == "ask_sentence")
        self.assertEqual(sorted(x["key"] for x in asked["requires"]["visible"] if x["visible"]),
                         ["id=s_bench1", "id=s_bench2"])
        self.assertNotIn("heart.workout_exercises.A1", [c["place"] for c in d["candidates"]])

    def test_a_read_of_values_an_earlier_version_wrote(self):
        d = self.diagnose("wrong_answer_leftover")
        self.assertEqual([(r["table"], r["writer"]) for r in d["causes"][0]["fix"]["rows"]], [("heart.sets", "sets.T2")])
        self.assertFalse(any(c["place"] == "sets.A1" for c in d["candidates"]))  # bob's rows change nothing read

    def test_a_read_of_a_cached_value_an_earlier_version_wrote(self):
        # wger 2.0's trial, stale-01: the check's SELECT computes the expected answer from the raw columns, so it gives
        # it before the request too; the rows the agent's read named are the ones to look at
        d = self.diagnose("wrong_answer_leftover_cache")
        self.assertEqual([(r["table"], r["writer"]) for r in d["causes"][0]["fix"]["rows"]], [("heart.sets", "sets.T3")])
        self.assertTrue(d["checks"][0]["actual"]["data"]["value"])  # the check's own SELECT gave the right answer

    def test_a_read_that_returned_the_right_value(self):
        d = self.diagnose("wrong_answer_planning")
        self.assertEqual([c["kinds"] for c in d["candidates"]], [["state_documentation", "agent_planning"]])

    # ── the developer's seat (developer.py) ──────────────────────────────────────────────────────────────────────
    def run_with(self, key: str, developer=None, calls=None, **answers) -> dict:
        sc = H.SCENARIOS[key]
        if answers:
            sc = H.Scenario(**{**sc.__dict__, "fake": {**sc.fake, **answers}})
        return H.run(sc, DSN, self.work / key, calls=calls or fake_calls(sc), developer=developer)

    def test_two_rules_let_a_write_through_and_the_defaults_name_them_all(self):
        # wger 1.0's trial: no sentence requires refusing the write, and the default names every rule; the first is wrong
        d = self.run_with("rule_sentence_lets_through")["diagnosis"]
        self.assertEqual({c["place"] for c in d["causes"]}, {"sets.A2", "sets.S1", "across.S1"})
        self.assertIsNotNone(d["undecided"])
        self.assertEqual({x["by"] for x in d["developer"]}, {"default"})

    def test_two_rules_let_a_write_through_and_the_developer_names_the_one_to_change(self):
        sc = H.SCENARIOS["rule_sentence_lets_through"]
        dev = H.fake_developer(sc.developer)
        got = self.run_with("rule_sentence_lets_through", developer=dev)
        self.assertEqual(got["got"], got["expected"])
        d = got["diagnosis"]
        self.assertEqual((len(d["causes"]), d["undecided"]), (1, None))
        self.assertEqual([q["kind"] for q in dev.asked], ["checks_right", "promised", "which_rule"])
        self.assertEqual([x["by"] for x in d["developer"]], ["fake"] * 3)
        which = next(q for q in dev.asked if q["kind"] == "which_rule")
        self.assertEqual({r["rule"] for r in which["evidence"]["the rules that let the write through"]},
                         {"sets.A2", "sets.S1", "across.S1"})
        self.assertNotIn("verdict", json.dumps(which["evidence"]))  # the developer gets the evidence, not the guess

    def test_the_developer_is_shown_the_rows_an_earlier_version_of_a_rule_wrote(self):
        # wger 2.0's trial, stale-01: asked whether a cached value is promised, the developer-role LLM took the stale
        # cache for what the app holds once (the spec says a delete leaves it); the rule version that wrote it is evidence
        dev = H.fake_developer({})
        self.run_with("wrong_answer_leftover_cache", developer=dev)
        rows = next(q for q in dev.asked if q["kind"] == "promised")["evidence"][K.EARLIER_ROWS]
        self.assertEqual([(r["table"], r["column"], r["value"], r["written by"]) for r in rows],
                         [("heart.sets", "e1rm", 60, "sets.T3")])
        self.assertNotEqual(rows[0]["the rule's version then"], rows[0]["the rule's version now"])
        other = H.fake_developer({})
        self.run_with("rule_sentence", developer=other)  # no earlier version wrote anything there
        self.assertNotIn(K.EARLIER_ROWS, next(q for q in other.asked if q["kind"] == "promised")["evidence"])

    def test_a_developer_who_says_the_result_is_not_promised_ends_it(self):
        dev = H.fake_developer({"promised": {"promised": False, "why": "the app may stamp any change"}})
        d = self.run_with("rule_sentence", developer=dev)["diagnosis"]
        self.assertEqual((d["found"], d["causes"], d["not_a_bug"]["conclusion"]), (False, [], "not_promised"))
        self.assertIn("not a bug", d["why_not_found"])

    def test_a_developer_who_says_the_sentence_is_what_was_meant_ends_it(self):
        dev = H.fake_developer({"meant": {"meant": True}})
        d = self.run_with("rule_sentence", developer=dev)["diagnosis"]
        self.assertEqual((d["found"], d["not_a_bug"]["conclusion"]), (False, "not_promised"))
        self.assertIn("sets.T1", d["not_a_bug"]["why"])

    def test_a_developer_who_corrects_the_checks(self):
        fixed = [{"kind": "state", "says": "s_bench2 has 10 reps (as the developer wrote it)",
                  "sql": "SELECT reps FROM heart.sets WHERE id = 's_bench2'", "after": 10}]
        dev = H.fake_developer({"checks_right": {"right": False, "checks": fixed}})
        got = self.run_with("agent_planning", developer=dev)
        self.assertEqual([c["says"] for c in got["diagnosis"]["checks"]],
                         ["s_bench2 has 10 reps (as the developer wrote it)"])
        self.assertEqual(got["got"], got["expected"])

    def test_a_concurrency_failure_is_not_asked_of_the_developer(self):
        dev = H.fake_developer({})
        got = self.run_with("concurrency_timeout", developer=dev)
        self.assertEqual(got["got"], got["expected"])
        self.assertEqual(got["diagnosis"]["causes"][0]["fix"]["artifact"], "framework")
        self.assertNotIn(2, [q["step"] for q in dev.asked])

    def test_a_developer_who_says_the_state_schema_is_what_was_meant_ends_it(self):
        dev = H.fake_developer({"schema_meant": {"meant": True}})
        d = self.run_with("state_schema", developer=dev)["diagnosis"]
        self.assertEqual((d["found"], d["not_a_bug"]["conclusion"]), (False, "not_promised"))
        self.assertIn("schema_meant", [q["kind"] for q in dev.asked])

    def test_the_developer_role_llm_reads_the_app_files_and_the_question(self):
        from debugging import developer as V
        seen = []

        def answer(prompt, system):
            seen.append((prompt, system))
            kind = next(k for k, form in V.FORMS.items() if form in prompt)
            return {"checks_right": {"right": True}, "promised": {"promised": True}, "meant": {"meant": False},
                    "which_rule": {"rule": "sets.S1", "new_rule": False}, "schema_meant": {"meant": False},
                    "must_hold": {"must_hold": True}}[kind]
        answer.sees_system = True
        sc = H.SCENARIOS["rule_sentence_lets_through"]
        calls = Calls(fake={**fake_calls(sc).fake, "developer": answer})
        got = self.run_with("rule_sentence_lets_through", developer=V.llm, calls=calls)
        self.assertEqual(got["got"], got["expected"])
        self.assertEqual(len(seen), 3)
        prompt, system = seen[-1]
        self.assertIn("## The state spec", system)
        self.assertIn("weight is not negative", system)  # the state spec as it is now, bug and all
        self.assertIn('"violations"', system)  # the translated rules
        self.assertIn("## The state documentation", system)
        self.assertIn("What the app must do", prompt)
        self.assertIn("Which rule's sentence do you change", prompt)
        self.assertEqual({x["by"] for x in got["diagnosis"]["developer"]}, {"llm"})
        self.assertEqual(sum(c["call"] == "developer" for c in got["diagnosis"]["calls"]), 3)

    def test_the_checks_hold_on_the_run_without_the_bug(self):
        # the second experiment lays a diagnosis' checks on the bug-free version's run (checks.evaluate_run)
        from debugging import db as D
        d = self.diagnose("rule_sentence")
        self.assertFalse(all(c["passed"] for c in d["checks"]))
        p = H.prepare(H.SCENARIOS["rule_sentence"], DSN, self.work / "clean", with_bug=False)
        try:
            laid = K.evaluate_run(d["checks"], p.report, H.tracing.read(p.trace), schema=p.schema, rules=p.rules,
                                  admin_dsn=DSN, db=p.db)
        finally:
            D.drop(DSN, p.db)
        self.assertEqual([c["passed"] for c in laid], [True] * len(laid))

    def test_the_command_writes_the_diagnosis_and_its_markdown(self):
        from debugging import db as D
        from debugging import diagnose as G
        sc = H.SCENARIOS["library_code"]
        work = self.work / "cli"
        p = H.prepare(sc, DSN, work)
        made = G.Calls
        G.Calls = lambda prompts=None: fake_calls(sc)  # main() makes its Calls; the canned answers stand in
        try:
            rc = G.main([str(work / "report.json"), "--trace", str(p.trace), "--schema", str(work / "schema.md"),
                         "--rules", str(work / "schema.compiled.json"), "--dsn", DSN, "--db", p.db])
        finally:
            G.Calls = made
            D.drop(DSN, p.db)
        self.assertEqual(rc, 0)
        out = json.loads((work / "report.diagnosis.json").read_text(encoding="utf-8"))
        self.assertEqual(out["format"], "exoapp-diagnosis/1")
        self.assertEqual((out["causes"][0]["kind"], out["causes"][0]["place"]), ("library_code", "rest_notification"))
        self.assertIn("## Cause: library code", (work / "report.diagnosis.md").read_text(encoding="utf-8"))
        with psycopg.connect(DSN, autocommit=True) as c:  # every copy the process made is gone
            left = c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'dbg\\_%\\_before\\_%' "
                             "OR datname LIKE 'dbg\\_%\\_after\\_%' OR datname LIKE 'dbg\\_%\\_scratch\\_%'").fetchone()
        self.assertEqual(left[0], 0)


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class States(unittest.TestCase):
    """The copies the checks are laid on: the state just before and just after the request."""

    def test_the_state_after_the_request_keeps_its_changes_and_undoes_what_came_later(self):
        from debugging import db as D
        work = Path(tempfile.mkdtemp(prefix="dbg-states-"))
        db = f"dbg_states_{uuid.uuid4().hex[:6]}"
        schema, rules, _ = H.app_of("heart", None, {}, work, "schema")
        try:
            H.build(DSN, db, schema, rules, ["alice", "bob"], H.SEED)
            sink = H.tracing.Sink(work / "trace.jsonl")
            sink.bind(schema, rules)
            device = H.Device()
            at = H.now()
            H.run_steps(DSN, db, schema, rules, sink, [("alice", "UPDATE heart.sets SET reps = 9 WHERE id = "
                                                        "'s_bench1'")], device)
            until = H.now()
            H.run_steps(DSN, db, schema, rules, sink, [("alice", "UPDATE heart.sets SET reps = 10 WHERE id = "
                                                        "'s_bench1'")], device)
            events = H.tracing.read(work / "trace.jsonl")
            ex = M.execution(events, {"user": "alice", "at": at, "until": until}, schema)
            copies = D.Copies(DSN, db, schema, rules, events, ex)
            try:
                read = "SELECT reps FROM heart.sets WHERE id = 's_bench1'"
                self.assertEqual(D.value(DSN, copies.before(), read, schema)["value"], 8)
                self.assertEqual(D.value(DSN, copies.after(), read, schema)["value"], 9)
                self.assertEqual(D.value(DSN, db, read, schema)["value"], 10)
                self.assertEqual(copies.mismatches, {"before": [], "after": []})
            finally:
                copies.drop_all()
        finally:
            D.drop(DSN, db)
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
