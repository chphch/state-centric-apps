"""Tests of step 4 for an app built from user stories (../story_tester.py). Offline: comparing values (by code,
and by meaning through a stand-in reading), reading an answer, the moment of the requests and the check that
weekdays agree with dates, the shapes of criteria and tests, and criteria and review through stand-in calls.
On a real PostgreSQL 16 (EXOAPP_PG_DSN, a throwaway superuser of a server with max_prepared_transactions > 0,
which a runtime write needs; psycopg): the heart fixture as a new app (a test's Given as a user and as the
app, its trial, a criterion run by an agent whose model is stood in for, the replay without it), the heart_device
fixture with a body for its server function (the agent's queue rows run after it, Given's held), and an extension of
heart as a port (a column and a table added over the port's own tables, with an Owner declaration).

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      uv run --no-project --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/app_builder/tests \\
      -p 'test_story_tester.py' -v
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1]))
import runs  # noqa: E402
import runtime_tester as RT  # noqa: E402
import story_tester as ST  # noqa: E402
import story_writer as SW  # noqa: E402
import test_agent  # noqa: E402
from exoapp import pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

FIX = HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "pg"
DSN = os.environ.get("EXOAPP_PG_DSN")
try:
    import psycopg  # noqa: F401
except ImportError:
    psycopg = None

STORIES = "- s1: As a lifter, I want to tick a set I lifted, so that my log shows it.\n" \
          "- s2: As a lifter, I want to know my heaviest set of an exercise, so that I know my record.\n"


class Values(unittest.TestCase):
    def test_same(self):
        self.assertTrue(ST.same(8, "8"))
        self.assertTrue(ST.same("8.0", 8))
        self.assertTrue(ST.same(None, "none"))
        self.assertTrue(ST.same("  Bench   Press ", "bench press"))
        self.assertFalse(ST.same(0, None))
        self.assertTrue(ST.same(True, "true"))

    def test_value_matches(self):
        check = {"sql": "SELECT 1", "before": None, "after": "Grandma's house", "match": "meaning"}
        asked = []

        def reader(prompt, system, effort):
            asked.append(prompt)
            return json.dumps({"says": "grandma" in prompt.split("keeps:")[-1].lower(), "read": "where"}), {}
        self.assertEqual(ST.value_matches(check, "after", "  grandma's HOUSE ", "Where?", reader), (True, None))
        self.assertEqual(asked, [])  # code saw it
        ok, read = ST.value_matches(check, "after", "at Grandma's place", "Where?", reader)
        self.assertTrue(ok)
        self.assertEqual(read["by"], "call")
        self.assertFalse(ST.value_matches(check, "after", "the park", "Where?", reader)[0])
        self.assertFalse(ST.value_matches(check, "after", None, "Where?", reader)[0])  # nothing where something is
        self.assertEqual(len(asked), 2)  # an empty value is not read by a call
        exact = {**check, "match": "exact"}
        self.assertFalse(ST.value_matches(exact, "after", "at Grandma's place", "Where?", reader)[0])
        self.assertFalse(ST.value_matches(check, "after", "at Grandma's place", "Where?")[0])  # no call: code only
        self.assertEqual(len(asked), 2)

    def test_answer_gives(self):
        self.assertTrue(ST.answer_gives("Your heaviest bench set was 100 kg.", "100 kg"))
        self.assertTrue(ST.answer_gives("It was 100kg on Monday", "100 kg"))
        self.assertIsNone(ST.answer_gives("one hundred kilograms", "100 kg"))
        self.assertFalse(ST.answer_gives("", "100 kg"))
        self.assertIsNone(ST.answer_gives("bench and squat", "squat, bench"))


class Shapes(unittest.TestCase):
    def test_criteria(self):
        good = {"given": "g", "when": "w", "then": {"kind": "check", "question": "q", "before": 0, "after": 1}}
        self.assertTrue(ST.valid_criterion(good))
        self.assertFalse(ST.valid_criterion({**good, "then": {"kind": "answer", "value": ""}}))
        self.assertFalse(ST.valid_criterion({**good, "when": ""}))

    def test_tests(self):
        then = {"kind": "check", "question": "q", "before": 0, "after": 1}
        t = {"user": "alice", "now": "2026-11-20T10:00:00+00:00", "given": [{"as": "alice", "sql": ["SELECT 1"]}],
             "check": {"sql": "SELECT 1", "before": 0, "after": 1}}
        self.assertIsNone(ST.valid_test(t, then))
        self.assertIn("ISO", ST.valid_test({**t, "now": "yesterday"}, then))
        self.assertIn("check", ST.valid_test({**t, "check": None}, then))
        unchanged = {**t, "check": {"sql": "SELECT 9", "before": 9, "after": 9}}  # cannot see Then's change
        self.assertIn("same value", ST.valid_test(unchanged, {**then, "before": "4", "after": "9"}))
        self.assertIsNone(ST.valid_test(unchanged, {**then, "before": "9", "after": "9"}))  # Then keeps it too
        bare = {**t, "given": None}  # a Given with no steps, as a writer may answer it
        self.assertIsNone(ST.valid_test(bare, then))
        self.assertEqual(ST.users_of(bare), ["alice"])
        meaning = {**t, "check": {**t["check"], "match": "meaning"}}
        self.assertIsNone(ST.valid_test(meaning, then))
        self.assertIn("exact", ST.valid_test({**t, "check": {**t["check"], "match": "loose"}}, then))

    def test_a_test_runs_at_the_moment_given_gives(self):
        given = "Today is Friday, 27 November 2026, and it is 8 pm. Alice has a set."
        self.assertIsNone(ST.now_problem({"now": "2026-11-27T20:00:00+09:00"}, given, "Asia/Seoul"))
        self.assertIsNone(ST.now_problem({"now": "2026-11-27T11:00:00+00:00"}, given, "Asia/Seoul"))  # the same moment
        self.assertIn("first sentence", ST.now_problem({"now": "2026-11-26T20:00:00+09:00"}, given, "Asia/Seoul"))
        self.assertIsNone(ST.now_problem({"now": "2026-11-26T20:00:00+09:00"}, "Alice has a set.", "UTC"))  # none

    def test_a_given_step_is_one_transaction(self):
        self.assertEqual(ST.one_transaction(["INSERT 1", "INSERT 2"]), ["BEGIN", "INSERT 1", "INSERT 2", "COMMIT"])
        own = ["INSERT 1", "begin", "INSERT 2", "COMMIT"]  # a step that controls its transactions runs as it is
        self.assertEqual(ST.one_transaction(own), own)

    def test_involved_tables(self):
        schema = S.load(FIX / "heart.md")
        got = ST.involved_tables(schema, ["UPDATE heart.sets SET weight = 1", "refused by exercises.A2"])
        self.assertEqual(sorted(t.name for t in got), ["exercises", "sets"])

    def test_what_the_agent_did_as_an_examples_statements(self):
        committed = {"agent_committed": ["BEGIN", "UPDATE heart.sets SET weight = 2", "COMMIT"]}
        self.assertEqual(ST.agent_writes(committed), ["UPDATE heart.sets SET weight = 2"])
        answered = {"agent_committed": [], "agent_statements": [
            {"sql": "SELECT weight FROM heart.sets"}, {"sql": "SELECT nope FROM heart.sets", "error": "no column"}]}
        self.assertEqual(ST.agent_writes(answered), ["SELECT weight FROM heart.sets"])  # what it read, if no write
        update = "UPDATE heart.exercises SET muscle_group = 'hamstrings'"
        refused = {"agent_committed": ["SELECT id FROM heart.exercises"],  # heart_ext e3.c1: reads count as committed
                   "agent_statements": [
                       {"sql": "SELECT id FROM heart.exercises", "outcome": "taken"},
                       {"sql": update, "outcome": "refused", "error": "refused at COMMIT … exercises.S1: …"},
                       {"sql": update, "outcome": "refused", "error": "refused at COMMIT … exercises.S1: …"}]}
        self.assertEqual(ST.agent_writes(refused), [update])  # the refused write, once; not the read it committed

    def test_a_code_finding_names_the_functions_that_follow_the_tables(self):
        schema = S.load(FIX / "heart_device.md")
        rest = [t for t in schema.tables if t.name == "rest"]
        names = {(i.name, i.side) for i in ST.following(schema, rest)}
        self.assertTrue(names and all(side == "device" for _, side in names), names)


class Dates(unittest.TestCase):
    """The moment of the requests and the check that a criterion's weekdays and relative days name its dates."""
    M = dt.datetime(2026, 11, 27, 20, 0)

    def crit(self, given, when):
        return {"given": ST.with_moment(given, self.M), "when": when}

    def test_the_moment(self):
        self.assertEqual(ST.moment_sentence(self.M), "Today is Friday, 27 November 2026, and it is 8 pm.")
        for at in (self.M, dt.datetime(2026, 11, 27, 0, 0), dt.datetime(2026, 11, 27, 12, 0),
                   dt.datetime(2026, 11, 27, 8, 30)):
            self.assertEqual(ST.moment_of(ST.moment_sentence(at) + " Leo has rice."), at)
        self.assertEqual(ST.moment_of("Today is friday, 27 november 2026, and it is 8 PM. x"), self.M)
        self.assertIsNone(ST.moment_of("Leo has rice."))
        other = "Today is Monday, 1 June 2026, and it is 9 am. Leo has rice."  # a sentence for another moment
        self.assertEqual(ST.with_moment(other, self.M),
                         "Today is Friday, 27 November 2026, and it is 8 pm. Leo has rice.")
        self.assertEqual(ST.with_moment("Leo has rice.", self.M), ST.with_moment(other, self.M))
        self.assertTrue(ST.calendar(self.M).startswith("Friday 27 November 2026 (today), Thursday 26 November 2026 "
                                                       "(yesterday), Wednesday 25 November 2026"))

    def test_weekdays_and_relative_days_name_the_criterions_dates(self):
        # the two NurtureBites criteria of 2026-11-27 that named the day before their date
        self.assertTrue(ST.date_problems(self.crit("A lunch on 2026-11-25 at 12:15.", "In Tuesday's stir-fry lunch, "
                                                   "Mia picked out the mushrooms."), self.M))
        self.assertTrue(ST.date_problems(self.crit("A breakfast on 2026-11-24 at 08:00.", "What did Mia refuse in "
                                                   "Monday's fruit yogurt bowl breakfast?"), self.M))
        self.assertTrue(ST.date_problems(self.crit("A lunch on 2026-11-20.", "Yesterday's lunch was fine."), self.M))
        fine = [("Lunch on 2026-11-25 and lunch on 2026-11-24.", "Find last Wednesday's lunch."),
                ("Leo's lunch on 26 November 2026 is a draft.", "Yesterday's lunch didn't save."),
                ("Breakfast on 2026-11-27 at 08:00.", "For Leo's breakfast this morning, note the yogurt."),
                ("A breakfast on November 24th.", "Is the reason for November 24th confirmed?"),
                ("Swimming is every Tuesday; a lunch on 2026-11-25.", "What did Mia eat?"),
                ("Mia has fish on Tuesdays; a lunch on 2026-11-25.", "What did Mia eat?"),
                ("Mia likes rice.", "What did I give Mia on Tuesday?")]  # no date to disagree with
        for given, when in fine:
            self.assertEqual(ST.date_problems(self.crit(given, when), self.M), [], (given, when))


class KoreanDates(unittest.TestCase):
    """The same moment and date check for an app whose criteria are written in Korean (app.json "language": "ko")."""
    M = dt.datetime(2026, 11, 27, 20, 0)

    def crit(self, given, when):
        return {"given": ST.with_moment(given, self.M, "ko"), "when": when}

    def test_the_moment(self):
        self.assertEqual(ST.moment_sentence(self.M, "ko"), "오늘은 2026년 11월 27일 금요일이고, 지금은 저녁 8시입니다.")
        for h in range(24):
            for minute in (0, 30):
                at = self.M.replace(hour=h, minute=minute)
                self.assertEqual(ST.moment_of(ST.moment_sentence(at, "ko") + " 레오는 밥을 먹는다."), at)
        self.assertIsNone(ST.moment_of("오늘은 2026년 11월 27일 목요일이고, 지금은 저녁 8시입니다. x"))  # a wrong weekday
        english = "Today is Friday, 27 November 2026, and it is 8 pm. Leo has rice."
        self.assertEqual(ST.with_moment(english, self.M, "ko"), "오늘은 2026년 11월 27일 금요일이고, 지금은 저녁 8시입니다. Leo has rice.")
        self.assertTrue(ST.calendar(self.M, language="ko").startswith(
            "2026년 11월 27일 금요일 (오늘), 2026년 11월 26일 목요일 (어제), 2026년 11월 25일 수요일"))

    def test_dates(self):
        got = ST.dates_in("2026-11-20, 11월 25일, 2026년 11월 24일, 2025년 12월 1일", self.M)
        self.assertEqual(got, {dt.date(2026, 11, 20), dt.date(2026, 11, 25), dt.date(2026, 11, 24),
                               dt.date(2025, 12, 1)})
        self.assertEqual(ST.dates_in("12월 3일", self.M), {dt.date(2025, 12, 3)})  # the latest one on or before

    def test_weekdays_and_relative_days_name_the_criterions_dates(self):
        self.assertTrue(ST.date_problems(self.crit("2026년 11월 25일 점심.", "화요일 점심에 미아가 버섯을 골라냈어."),
                                         self.M))
        self.assertTrue(ST.date_problems(self.crit("11월 20일의 점심.", "어제 점심은 괜찮았어."), self.M))
        self.assertTrue(ST.date_problems(self.crit("11월 24일 저녁.", "어젯밤 저녁 기록을 보여줘."), self.M))
        self.assertTrue(ST.date_problems(self.crit("11월 24일 저녁.", "오늘 아침 기록을 고쳐줘."), self.M))
        fine = [("2026년 11월 25일 수요일 점심과 11월 24일 점심.", "수요일 점심을 찾아줘."),
                ("11월 26일 점심은 draft 다.", "어제 점심이 저장되지 않았어."),
                ("11월 26일 저녁.", "어젯밤 저녁을 보여줘."),
                ("2026-11-27 오전 8시의 아침.", "오늘 아침 레오의 아침에 요거트를 적어줘."),
                ("수영은 매주 화요일이다. 11월 25일 점심.", "미아가 뭘 먹었어?"),
                ("미아는 화요일마다 생선을 먹는다. 11월 25일 점심.", "미아가 뭘 먹었어?"),
                ("미아는 밥을 좋아한다.", "화요일에 미아에게 뭘 줬어?")]  # no date to disagree with
        for given, when in fine:
            self.assertEqual(ST.date_problems(self.crit(given, when), self.M), [], (given, when))

    def test_a_test_runs_at_the_moment_given_gives(self):
        given = "오늘은 2026년 11월 27일 금요일이고, 지금은 저녁 8시입니다. 앨리스에게 세트가 있다."
        self.assertIsNone(ST.now_problem({"now": "2026-11-27T20:00:00+09:00"}, given, "Asia/Seoul"))
        self.assertIn("first sentence", ST.now_problem({"now": "2026-11-27T08:00:00+09:00"}, given, "Asia/Seoul"))

    def test_the_writer_is_told_korean(self):
        self.assertNotEqual(ST.criteria_system("ko"), ST.criteria_system())
        self.assertIn("natural Korean", ST.criteria_system("ko"))
        self.assertIs(ST.criteria_system("en"), ST.CRITERIA_SYSTEM)

    def test_criteria_of_a_korean_app(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        saved, runs.ROOT = runs.ROOT, root / "archive"
        self.addCleanup(setattr, runs, "ROOT", saved)
        (root / "stories.md").write_text(STORIES, encoding="utf-8")
        (root / "app.json").write_text(json.dumps({
            "name": "heart_ko", "title": "Heart", "what": "a workout log", "prefix": "heart", "version": "v",
            "work": str(root / "work"), "stories": "stories.md", "language": "ko",
            "criteria_now": "2026-11-27T20:00:00+09:00"}), encoding="utf-8")
        ext = SW.Extension(root / "app.json")
        seen = []

        def writer(prompt, system, effort):
            seen.append((prompt, system))
            day = "화요일" if len(seen) == 1 else "수요일"  # 2026-11-25 is a Wednesday
            return json.dumps({"criteria": [
                {"given": "앨리스는 2026년 11월 25일에 60 kg 벤치 세트를 체크했다.", "when": f"{day} 벤치 세트 체크를 풀어줘.",
                 "then": {"kind": "check", "question": "그 세트가 체크돼 있는가?", "before": "예", "after": "아니요"}}]}), {}

        with ext.cfg.open_run("step4", "criteria") as run:
            got = ST.write_criteria(ext, ST.Calls(run), call=writer, only={"s1"}, workers=1)
        self.assertEqual((got["criteria"], got["rewritten"]), (1, ["s1"]))
        self.assertIn("오늘은 2026년 11월 27일 금요일이고, 지금은 저녁 8시입니다.", seen[0][0])
        self.assertIn("natural Korean", seen[0][1])
        self.assertIn("화요일 is none of the criterion's dates", seen[1][0])
        crit = ST.read_jsonl(runs.latest("heart_ko", "v", "step4") / "v.criteria.jsonl")
        self.assertTrue(crit[0]["given"].startswith("오늘은 2026년 11월 27일 금요일이고, 지금은 저녁 8시입니다. 앨리스"))


class Triage(unittest.TestCase):
    def test_only_criteria_that_fail_now_keep_a_verdict(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        saved, runs.ROOT = runs.ROOT, root / "archive"
        self.addCleanup(setattr, runs, "ROOT", saved)
        app = root / "app"
        app.mkdir()
        (app / "stories.md").write_text(STORIES, encoding="utf-8")
        (app / "app.json").write_text(json.dumps({
            "name": "heart_tri", "title": "Heart test", "what": "a workout log", "prefix": "heart", "version": "v",
            "work": str(root / "work"), "stories": "stories.md"}), encoding="utf-8")
        ext = SW.Extension(app / "app.json")
        keep = {"verdict": "keep", "why": "tests the story"}
        with mock.patch.object(SW.llm, "provenance", lambda: {"commit": "test"}), \
                ext.cfg.open_run("step4", "run") as run:
            ST.write_jsonl(run.file("v.criteria.jsonl"), [
                {"id": i, "story": "s1", "given": "g", "when": "w", "then": {"kind": "answer", "value": "x"},
                 "review": keep} for i in ("s1.c1", "s1.c2")])
            ST.write_jsonl(run.file("v.story_results.jsonl"), [{"id": "s1.c1", "story": "s1", "passed": True},
                                                               {"id": "s1.c2", "story": "s1", "passed": False}])
            ST.write_jsonl(run.file("v.story_triage.jsonl"), [  # an earlier run's verdicts, the first since fixed
                {"id": "s1.c1", "story": "s1", "cause": "translation", "rules": ["sets.S1"]},
                {"id": "s1.c2", "story": "s1", "cause": "agent", "rules": []}])
        with mock.patch.object(SW.llm, "provenance", lambda: {"commit": "test"}), \
                ext.cfg.open_run("step4", "triage") as run:
            ST.triage(ext, ST.Calls(run), None, None, None, only={"none"}, workers=1)  # nothing to triage again
        kept = ST.read_jsonl(ST.file_of(ext, ".story_triage.jsonl"))
        self.assertEqual([v["id"] for v in kept], ["s1.c2"])

    def test_a_run_a_failed_call_stopped_is_run_again(self):
        verdict = ST.cut_short({"id": "s1.c1", "story": "s1", "agent_ended": "call failed"})
        self.assertEqual(verdict["cause"], "run")
        self.assertEqual(verdict["back_to"], ST.BACK_TO["run"])
        self.assertIsNone(ST.cut_short({"id": "s1.c1", "story": "s1", "agent_ended": "done"}))


class Calls(unittest.TestCase):
    """criteria and review through stand-in calls, on a run in a temporary archive."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._root, runs.ROOT = runs.ROOT, self.tmp / "archive"
        app = self.tmp / "app"
        app.mkdir()
        (app / "stories.md").write_text(STORIES, encoding="utf-8")
        (app / "app.json").write_text(json.dumps({
            "name": "heart_ext", "title": "Heart test", "what": "a workout log", "prefix": "heart",
            "version": "pg-1+t", "work": str(self.tmp / "work"), "stories": "stories.md",
            "criteria_now": "2026-11-27T20:00:00+09:00", "base": {"spec": str(FIX / "heart.md")}}), encoding="utf-8")
        self.ext = SW.Extension(app / "app.json")
        self._prov = mock.patch.object(SW.llm, "provenance", lambda: {"commit": "test"})
        self._prov.start()

    def tearDown(self):
        self._prov.stop()
        runs.ROOT = self._root
        self._tmp.cleanup()

    def test_criteria_then_review(self):
        seen = []

        def writer(prompt, system, effort):
            seen.append(prompt)
            if "s1" in prompt:
                return json.dumps({"criteria": [
                    {"given": "Alice has an unticked bench set of 60 kg x 8.", "when": "Tick my bench set.",
                     "then": {"kind": "check", "question": "Is the set ticked?", "before": "no", "after": "yes"}},
                    {"given": "bad", "when": "", "then": {}}]}), {"cost_usd": 0.01}
            return json.dumps({"criteria": [{"given": "Alice lifted 100 kg once.", "when": "What is my record?",
                                             "then": {"kind": "answer", "value": "100 kg"}}]}), {}

        with self.ext.cfg.open_run("step4", "criteria") as run:
            got = ST.write_criteria(self.ext, ST.Calls(run), call=writer, workers=1)
        self.assertEqual(got["criteria"], 2)  # the invalid one is dropped
        self.assertTrue(all("heart." not in p and "Access" not in p for p in seen))  # the story alone
        moment = "Today is Friday, 27 November 2026, and it is 8 pm."
        self.assertTrue(all(f"The moment of every request: {moment}" in p and "Thursday 26 November 2026 (yesterday)"
                            in p for p in seen))
        crit = ST.read_jsonl(runs.latest("heart_ext", "pg-1+t", "step4") / "pg-1+t.criteria.jsonl")
        self.assertEqual([c["id"] for c in crit], ["s1.c1", "s2.c1"])
        self.assertTrue(all(c["given"].startswith(moment) for c in crit))

        def developer(prompt, system, effort):
            self.assertIn("Your user stories", prompt)
            return json.dumps({"reviews": [
                {"id": "s1.c1", "verdict": "keep", "why": "tests the story"},
                {"id": "s2.c1", "verdict": "change", "why": "a record is of ticked sets",
                 "criterion": {"given": "Alice ticked a 100 kg set.", "when": "What is my record?",
                               "then": {"kind": "answer", "value": "100 kg"}}}]}), {}

        with self.ext.cfg.open_run("step4", "review") as run:
            got = ST.review(self.ext, ST.Calls(run), call=developer, workers=1)
        self.assertEqual((got["keep"], got["change"]), (1, 1))
        kept = ST.kept_criteria(self.ext)
        self.assertEqual(kept[1]["given"], f"{moment} Alice ticked a 100 kg set.")  # the change keeps the moment
        self.assertIn("written", kept[1])
        self.assertEqual(ST.summarize(self.ext, [{"id": "s1.c1", "story": "s1", "passed": True},
                                                 {"id": "s2.c1", "story": "s2", "passed": False}])["stories_passed"], 1)

        # step 1's findings found s2.c1 at fault: the review takes it once more (and only it), then not again
        with self.ext.cfg.open_run("step1", "findings") as one:
            one.file("pg-1+t.answers.md").write_text("## Step 4 findings (r1)\n- s2.c1 (story s2): criterion: drop "
                                                     "it, no story asks for a record.\n", encoding="utf-8")
            one.file("pg-1+t.findings.json").write_text(json.dumps({"step4_run": "r1", "items": [
                {"id": "s2.c1", "story": "s2", "to": "criterion"}, {"id": "s1.c1", "story": "s1", "to": "state spec"}]}))
        asked = []

        def developer_again(prompt, system, effort):
            asked.append(prompt)
            self.assertIn("no story asks for a record", prompt)  # the answers that say why
            return json.dumps({"reviews": [{"id": "s2.c1", "verdict": "drop", "why": "no story asks for it"},
                                           {"id": "s1.c1", "verdict": "drop", "why": "not asked again"}]}), {}

        with self.ext.cfg.open_run("step4", "review") as run:
            got = ST.review(self.ext, ST.Calls(run), call=developer_again, workers=1)
        self.assertEqual(len(asked), 1)
        self.assertNotIn('"s1.c1"', asked[0])  # only the criterion found at fault is shown again
        self.assertEqual([c["id"] for c in ST.kept_criteria(self.ext)], ["s1.c1"])
        with self.ext.cfg.open_run("step4", "review") as run:
            ST.review(self.ext, ST.Calls(run), call=developer_again, workers=1)
        self.assertEqual(len(asked), 1)  # the same findings do not bring it back a second time


    def test_criteria_whose_dates_disagree_are_written_again(self):
        prompts = []

        def writer(prompt, system, effort):
            prompts.append(prompt)
            day = "Tuesday" if len(prompts) == 1 else "Wednesday"  # 2026-11-25 is a Wednesday
            return json.dumps({"criteria": [
                {"given": "Alice ticked a bench set of 60 kg on 2026-11-25.", "when": f"Untick {day}'s bench set.",
                 "then": {"kind": "check", "question": "Is the set ticked?", "before": "yes", "after": "no"}}]}), {}

        with self.ext.cfg.open_run("step4", "criteria") as run:
            got = ST.write_criteria(self.ext, ST.Calls(run), call=writer, only={"s1"}, workers=1)
        self.assertEqual((got["criteria"], got["rewritten"], got["left_out_for_dates"]), (1, ["s1"], []))
        self.assertIn("Tuesday is none of the criterion's dates", prompts[1])  # the second try is told why
        crit = ST.read_jsonl(runs.latest("heart_ext", "pg-1+t", "step4") / "pg-1+t.criteria.jsonl")
        self.assertEqual(crit[0]["when"], "Untick Wednesday's bench set.")

        def stubborn(prompt, system, effort):
            return json.dumps({"criteria": [
                {"given": "Alice ticked a set on 2026-11-25.", "when": "Untick Tuesday's set.",
                 "then": {"kind": "check", "question": "Is it ticked?", "before": "yes", "after": "no"}}]}), {}

        with self.ext.cfg.open_run("step4", "criteria") as run:
            got = ST.write_criteria(self.ext, ST.Calls(run), call=stubborn, only={"s2"}, workers=1)
        self.assertEqual((got["criteria"], got["failed"]), (0, ["s2"]))  # left out after the last try
        self.assertEqual(len(got["left_out_for_dates"]), 1)

    def test_a_change_whose_dates_disagree_is_not_taken(self):
        moment = "Today is Friday, 27 November 2026, and it is 8 pm."
        with self.ext.cfg.open_run("step4", "criteria") as run:
            ST.write_jsonl(run.file("pg-1+t.criteria.jsonl"), [
                {"id": "s1.c1", "story": "s1", "given": f"{moment} Alice ticked a set on 2026-11-25.",
                 "when": "Untick it.", "then": {"kind": "answer", "value": "no"}}])

        def developer(prompt, system, effort):
            return json.dumps({"reviews": [{"id": "s1.c1", "verdict": "change", "why": "say the day",
                                            "criterion": {"given": "Alice ticked a set on 2026-11-25.",
                                                          "when": "Untick Tuesday's set.",
                                                          "then": {"kind": "answer", "value": "no"}}}]}), {}

        with self.ext.cfg.open_run("step4", "review") as run:
            got = ST.review(self.ext, ST.Calls(run), call=developer, workers=1)
        self.assertEqual(got["not_reviewed"], ["s1.c1"])
        self.assertEqual(ST.read_jsonl(ST.file_of(self.ext, ".criteria.jsonl"))[0]["when"], "Untick it.")


# ── on PostgreSQL ──────────────────────────────────────────────────────────────────────────────────────────────
def scripted(moves):
    """A stand-in for the agent's model: each turn's JSON object in turn."""
    it = iter(moves)

    def call(prompt, system, effort):
        return json.dumps(next(it)), {"effort": effort, "cost_usd": 0.0}
    return call


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class NewApp(unittest.TestCase):
    """The heart fixture as a new app: its tests and runs on copies of one template."""

    @classmethod
    def setUpClass(cls):
        cls.cluster = RT.Cluster(DSN)
        cls.schema = S.load(FIX / "heart.md")
        cls.rules = pg.load_rules(FIX / "heart.compiled.json")
        cls.target = ST.Target(cls.cluster)
        cls.template = f"story_t_{uuid.uuid4().hex[:8]}"
        ST.build_template(cls.target, cls.schema, cls.rules, ["alice", "bob"], cls.template)
        cls.dep = ST.Deployed(FIX / "heart.md", FIX / "heart.compiled.json", "(the documentation)")
        cls.lock = threading.Lock()

    @classmethod
    def tearDownClass(cls):
        cls.cluster.drop(cls.template)

    case = {"user": "alice", "now": "2026-11-20T10:00:00+00:00",
             "given": [{"as": "alice", "at": "2026-11-20T09:00:00+00:00",
                        "sql": ["INSERT INTO heart.exercises (name, kind) VALUES ('bench', 'barbell')",
                                "INSERT INTO heart.workouts (name) VALUES ('monday')",
                                "INSERT INTO heart.workout_exercises (workout_id, exercise_id) SELECT w.id, e.id "
                                "FROM heart.workouts w, heart.exercises e",
                                "INSERT INTO heart.sets (exercise_id, weight, reps) SELECT id, 60, 8 "
                                "FROM heart.workout_exercises"]},
                       {"as": "bob", "at": None,  # another user's row is written as that user
                        "sql": ["INSERT INTO heart.exercises (name, kind) VALUES ('squat', 'barbell')"]}],
             "check": {"sql": "SELECT count(*) FROM heart.sets WHERE completed = 1", "before": 0, "after": 1}}
    crit = {"id": "s1.c1", "story": "s1", "given": "g", "when": "Tick my bench set.",
            "then": {"kind": "check", "question": "How many sets are ticked?", "before": "0", "after": "1"}}

    def test_given_and_trial(self):
        self.assertIsNone(ST.trial(self.cluster, self.template, self.schema, self.rules, self.case,
                                   self.crit["then"], self.lock))
        wrong = {**self.case, "check": {**self.case["check"], "before": 3}}
        self.assertIn("check", ST.trial(self.cluster, self.template, self.schema, self.rules, wrong,
                                        self.crit["then"], self.lock))
        refused = {**self.case, "given": [{"as": "alice", "sql": ["UPDATE heart.sets SET weight = -5"]}]}
        stamp = "UPDATE heart.sets SET completed_at = '2026-11-19T10:00:00Z'"  # a column only the app sets
        with ST.a_copy(self.cluster, self.template, self.schema, ST.users_of(self.case), self.lock) as db:
            ST.apply_given(self.cluster, db, self.schema, self.rules, self.case)
            out = ST.apply_given(self.cluster, db, self.schema, self.rules, refused)
            self.assertEqual(out[-1]["outcome"], "refused")  # sets.S1: weight is not negative
            bob = ST.check_value(self.cluster, db, self.schema, "SELECT user_id FROM heart.exercises WHERE "
                                 "name = 'squat'")
            self.assertEqual(bob["value"], "bob")  # the trigger filled the owner with the user who added it
            mine = ST.apply_given(self.cluster, db, self.schema, self.rules, {"given": [{"as": "alice",
                                                                                        "sql": [stamp]}]})
            self.assertEqual(mine[-1]["outcome"], "refused")
            app = ST.apply_given(self.cluster, db, self.schema, self.rules, {"given": [{"as": "app",
                                                                                       "sql": [stamp]}]})
            self.assertEqual(app[-1]["outcome"], "taken")  # the app writes past the user's access
            got = ST.check_value(self.cluster, db, self.schema, "SELECT max(completed_at) FROM heart.sets")
            self.assertEqual(got["value"], "2026-11-19T10:00:00Z")

    def test_a_given_step_commits_its_statements_together(self):
        """across.S1 (a ticked barbell set has a weight) breaks after the first statement and holds after the
        second: the step is one transaction, so neither the user's step nor the app's is refused."""
        halfway = ["UPDATE heart.sets SET completed = 1, weight = NULL", "UPDATE heart.sets SET weight = 60"]
        with ST.a_copy(self.cluster, self.template, self.schema, ST.users_of(self.case), self.lock) as db:
            ST.apply_given(self.cluster, db, self.schema, self.rules, self.case)
            for who in ("alice", "app"):
                out = ST.apply_given(self.cluster, db, self.schema, self.rules, {"given": [{"as": who,
                                                                                          "sql": halfway}]})
                self.assertEqual([o["outcome"] for o in out], ["taken"] * 4, (who, out))
            got = ST.check_value(self.cluster, db, self.schema,
                                 "SELECT count(*) FROM heart.sets WHERE completed = 1 AND weight = 60")
            self.assertEqual(got["value"], 1)
            broken = ST.apply_given(self.cluster, db, self.schema, self.rules,
                                    {"given": [{"as": "app", "sql": ["UPDATE heart.sets SET weight = NULL"]}]})
            self.assertEqual(broken[-1]["outcome"], "refused")  # refused at the step's COMMIT
            self.assertEqual(broken[-1]["sql"], "COMMIT")

    def test_a_translation_finding_hands_step_2_the_situation(self):
        result = {"agent_committed": ["BEGIN", "UPDATE heart.sets SET weight = -1", "COMMIT"]}
        tables = [t for t in self.schema.tables if t.name in ("sets", "exercises")]
        got = ST.situation(self.crit, self.case, result, tables, rules=["sets.S1"], target=self.target,
                           template=self.template, dep=self.dep, lock=self.lock)
        self.assertEqual((got["rule"], got["as"], got["criterion"]), ("sets.S1", "alice", "s1.c1"))
        self.assertEqual(got["statements"], ["UPDATE heart.sets SET weight = -1"])
        [s] = got["given"]["heart.sets"]
        self.assertEqual((s["weight"], s["reps"], s["completed"]), (60, 8, 0))  # as Given left it, before the agent
        self.assertEqual(sorted(e["name"] for e in got["given"]["heart.exercises"]), ["bench", "squat"])
        self.assertNotIn("outcome", got)  # the outcome is step 2's example writer's

    def test_run_and_replay(self):
        agent = test_agent.TestAgent("Heart test", FIX / "heart.md", FIX / "heart.compiled.json", "(docs)",
                                     call=scripted([{"sql": ["UPDATE heart.sets SET completed = 1"]},
                                                    {"done": True, "answer": "ticked"}]),
                                     device_wait=5, auto_device=True)
        calls = mock.Mock()
        r = ST.run_criterion(self.crit, self.case, target=self.target, template=self.template, dep=self.dep,
                             agent=agent, lock=self.lock, call=None, calls=calls)
        self.assertTrue(r["passed"], r)
        self.assertEqual(r["agent_committed"], ["UPDATE heart.sets SET completed = 1"])
        again = ST.replay(self.crit, self.case, {**r, "agent_committed": []}, target=self.target,
                          template=self.template, dep=self.dep, lock=self.lock)
        self.assertFalse(again["passed"])  # without the agent's statements nothing is ticked

    def test_answer_and_a_runtime_write(self):
        crit = {"id": "s2.c1", "story": "s2", "given": "g", "when": "What weight was my set?",
                "then": {"kind": "answer", "value": "60 kg"}}
        test = {**self.case, "check": None}
        agent = test_agent.TestAgent("Heart test", FIX / "heart.md", FIX / "heart.compiled.json", "(docs)",
                                     call=scripted([{"sql": ["SELECT weight FROM heart.sets",
                                                             "INSERT INTO heart.rest (ends_at) VALUES "
                                                             "('2026-11-20T10:01:30Z')", "DELETE FROM heart.rest"]},
                                                    {"done": True, "answer": "Your set was 60 kg."}]),
                                     device_wait=5, auto_device=True)
        r = ST.run_criterion(crit, test, target=self.target, template=self.template, dep=self.dep, agent=agent,
                             lock=self.lock, call=None, calls=mock.Mock())
        # the stand-in device took the runtime change, so the rest's INSERT committed; then the answer is checked
        self.assertEqual([s["outcome"] for s in r["agent_statements"]], ["taken", "taken", "taken"])
        self.assertFalse(r["passed"])  # the agent wrote on a request that only asks
        self.assertIn("changed the app's data", r["why"])


SEND_MESSAGE = """PENDING = "t.status = 'queued'"


def run(row):
    return {"status": "sent"}


def failed(reason, row):
    return {"status": "failed", "reason": reason}
"""


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class ServerSide(unittest.TestCase):
    """The heart_device fixture as a new app whose server side (send_message, following heart.outbox) has a body, as
    step 3 deploys it: the queue rows the agent's statements add are run after the agent, the ones Given left are
    held, and the replay without the agent runs them the same way."""

    @classmethod
    def setUpClass(cls):
        cls.cluster = RT.Cluster(DSN)
        cls.schema = S.load(FIX / "heart_device.md")
        cls.rules = pg.load_rules(FIX / "heart_device.compiled.json")
        cls.bodies = tempfile.TemporaryDirectory()
        (Path(cls.bodies.name) / "send_message.py").write_text(SEND_MESSAGE, encoding="utf-8")
        cls.target = ST.Target(cls.cluster, bodies=Path(cls.bodies.name))
        cls.target.bindings = ST.server_side(cls.target, cls.schema)
        cls.template = f"story_s_{uuid.uuid4().hex[:8]}"
        ST.build_template(cls.target, cls.schema, cls.rules, ["alice"], cls.template)
        cls.dep = ST.Deployed(FIX / "heart_device.md", FIX / "heart_device.compiled.json", "(the documentation)")
        cls.lock = threading.Lock()

    @classmethod
    def tearDownClass(cls):
        cls.cluster.drop(cls.template)
        cls.bodies.cleanup()

    case = {"user": "alice", "now": "2026-11-20T10:00:00+00:00",
            "given": [{"as": "alice", "at": None, "sql": ["INSERT INTO heart.outbox (body) VALUES ('from given')"]}],
            "check": {"sql": "SELECT string_agg(body || ':' || status, ',' ORDER BY body) FROM heart.outbox",
                      "before": "from given:queued", "after": "from agent:sent,from given:queued"}}
    crit = {"id": "s1.c1", "story": "s1", "given": "g", "when": "Tell my coach I am done.",
            "then": {"kind": "check", "question": "Which messages are sent?", "before": "none", "after": "one"}}

    def agent(self):
        return test_agent.TestAgent("Heart test", FIX / "heart_device.md", FIX / "heart_device.compiled.json",
                                    "(docs)", call=scripted([{"sql": ["INSERT INTO heart.outbox (body) VALUES "
                                                                      "('from agent')"]},
                                                             {"done": True, "answer": "sent"}]),
                                    device_wait=5, auto_device=True)

    def test_the_agents_queue_rows_are_run_and_givens_are_held(self):
        self.assertEqual(len(self.target.bindings), 1)  # send_message, the fixture's one server function
        r = ST.run_criterion(self.crit, self.case, target=self.target, template=self.template, dep=self.dep,
                             agent=self.agent(), lock=self.lock, call=None, calls=mock.Mock())
        self.assertTrue(r["passed"], r)
        self.assertEqual([(o["function"], o["status"]) for o in r["server_side"]], [("send_message", "done")])
        self.assertEqual(r["server_side"][0]["written"], {"status": "sent"})  # the outcome the row now holds
        again = ST.replay(self.crit, self.case, r, target=self.target, template=self.template, dep=self.dep,
                          lock=self.lock)
        self.assertTrue(again["passed"], again)
        self.assertEqual(len(again["server_side"]), 1)
        without = ST.Target(self.cluster)  # no bodies: the agent's row waits, as on a server without them
        r = ST.run_criterion(self.crit, self.case, target=without, template=self.template, dep=self.dep,
                             agent=self.agent(), lock=self.lock, call=None, calls=mock.Mock())
        self.assertFalse(r["passed"])
        self.assertEqual(r["after"], "from agent:queued,from given:queued")
        self.assertEqual(r["server_side"], [])


EXTENSION = """
## heart.notes · stored
One note of a user on a workout: its text.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the note |
| `user_id` | text | app | the user it belongs to |
| `workout_id` | text | user | links to heart.workouts |
| `body` | text | user | the text |

**Owner** `user_id`

**Access**
- `notes.A1` The user's own notes.
- `notes.A2` The user adds notes to the user's own workouts.

**Triggers**
- `notes.T1` When a note is added, the app gives it a new id.

"""


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class PortBase(unittest.TestCase):
    """heart as a port (its tables in heart_src, owned by heart_owner, as test_runtime_tester makes them) extended
    with a column of an existing table and a new table: pg.emit(create=False) adds both."""

    def test_columns_and_tables_added(self):
        base_schema = S.load(FIX / "heart.md")
        text = (FIX / "heart.md").read_text(encoding="utf-8")
        text = text.replace("| `completed_at` |", "| `rpe` | integer | user | how hard it felt, 1 to 10 |\n"
                            "| `completed_at` |")
        text = text.replace("## State constraints across tables", EXTENSION + "## State constraints across tables")
        spec = Path(tempfile.mkdtemp()) / "heart_ext.md"
        spec.write_text(text, encoding="utf-8")
        schema = S.load(spec)
        raw = json.loads((FIX / "heart.compiled.json").read_text(encoding="utf-8"))
        raw["rules"]["notes.A1"] = {"read": {"visible": "user_id = me()", "hidden": []}}
        raw["rules"]["notes.A2"] = {"write": {"insert": {"rows": "EXISTS (SELECT 1 FROM heart.workouts w WHERE "
                                                                 "w.id = NEW.workout_id AND w.user_id = me())"}}}
        raw["rules"]["notes.T1"] = {"trigger": [{"timing": "before", "events": ["insert"],
                                                 "body": "NEW.id := coalesce(NEW.id, gen_random_uuid()::text);"}]}
        rules = pg.load_rules(raw)
        cluster = RT.Cluster(DSN)
        db = f"story_p_{uuid.uuid4().hex[:8]}"
        with cluster.connect() as c:
            c.execute(f"CREATE DATABASE {db}")
        try:
            with cluster.connect(db) as c:
                c.execute("DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'heart_owner') THEN "
                          "CREATE ROLE heart_owner NOLOGIN; END IF; END $r$;")
                c.execute("CREATE SCHEMA heart_src AUTHORIZATION heart_owner")
                for t in base_schema.tables:
                    c.execute("\n".join(pg._create_table(t, "heart_src", "heart_owner")))
                c.execute("INSERT INTO heart_src.workouts VALUES ('w_a', 'alice', 'monday')")
                c.execute(pg.emit(schema, rules, base="heart_src", create=False, owner="heart_owner"))
                c.execute(pg.user_sql(schema.name, "alice"))
                cols = [r[0] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE "
                                                "table_schema = 'heart_src' AND table_name = 'sets'").fetchall()]
                self.assertIn("rpe", cols)
                self.assertIsNotNone(c.execute("SELECT to_regclass('heart_src.notes')").fetchone()[0])
            from exoapp.agent_interface import AgentInterface
            iface = AgentInterface(cluster.conninfo(db, user=pg.role_name("heart", "alice")), schema, rules,
                                   device=lambda changes: True, device_wait=5)
            try:
                iface.apis.sql.execute("INSERT INTO heart.notes (workout_id, body) VALUES ('w_a', 'felt strong')")
                rows = iface.apis.sql.execute("SELECT user_id, body FROM heart.notes")
            finally:
                iface.conn.close()
            self.assertEqual([(r["user_id"], r["body"]) for r in rows], [("alice", "felt strong")])  # Owner filled
        finally:
            cluster.drop(db)


if __name__ == "__main__":
    unittest.main()
