"""Tests of the readers that settle what only looks wrong to grading code (scripts/story_grade.py readers): a number
answer that is the expected one rounded, and a change whose checks all pass but that changed more than the reference
change; the place reader, which reads every run still correct; and condition 4's place in the grader. No model: the reader's call is replaced by canned answers.

    python3 -I -m unittest discover -s experiments/story_success/tests -p "test_grading_readers.py" -v
"""
from __future__ import annotations

import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "scripts"))
import endstate  # noqa: E402
import story_grade as sg  # noqa: E402
import llm  # noqa: E402  (shared/eval/llm.py, on the path story_grade sets)

START = {"weight": [{"id": 1, "kg": 80.0, "note": "a"}, {"id": 2, "kg": 81.0, "note": "b"}]}
BMR = {"cid": "q1", "sid": "s1", "fid": "f1", "class": "S", "cell": {"action": "ask"}, "today": "2026-10-19",
       "scene": {"time": "09:30"}, "request": "How many kcal a day do I burn at rest?", "checks": [],
       "outside": None, "excluded": False, "answer": {"type": "number", "value": 1773}}
CHANGE = {"cid": "c1", "sid": "s2", "fid": "f1", "class": "S", "cell": {"action": "change_one"}, "today": "2026-10-19",
          "scene": {"time": "09:30"}, "request": "Set row 1 to 82.5 kg", "answer": None, "outside": None,
          "excluded": False, "checks": [{"question": "kg of row 1", "type": "number", "before": 80, "after": 82.5}]}
CHECK = {"cid": "c1", "sql": ["SELECT kg FROM weight WHERE id = 1"], "touched": ["weight"],
         "cells": {"weight": {"updated": {"[1]": ["kg"]}, "deleted": [], "added": 0}}}


def write_run(root: Path, cid: str, answer, changed=None, messages=None) -> Path:
    d = root / cid / "seed100"
    (d / "end" / "rows").mkdir(parents=True)
    changed = changed or {}
    (d / "end" / "tables.json").write_text(json.dumps({"base": "public", "tables": {}, "changed": sorted(changed)}))
    for t, rows in changed.items():
        with gzip.open(d / "end" / "rows" / f"{t}.jsonl.gz", "wt") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))
    (d / "run.json").write_text(json.dumps({"cid": cid, "seed": 100, "steps": 3, "completed": True,
                                            "status": "success", "answer": answer, "usage": {}, "calls": [],
                                            "messages": messages or []}))
    (d / "spec.json").write_text(json.dumps({"app": "wger", "documentation": {
        "usage": "You read and change wger's state with SQL.",
        "tables": [{"name": "wger.weight", "doc": "## wger.weight (stored)\n| `kg` | number | user | the body weight |\n"
                                                  "| `note` | text | user | a free-text note |"}]}}))
    return d / "run.json"


NOT_PLACE = tuple(k for k in sg.READERS if k != "place")  # the tests of the readers before the place reader


class Readers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "start.json").write_text(json.dumps(START))
        self.reader = endstate.JsonScratch(self.root / "start.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_rounds_to(self):
        n = lambda v: {"type": "number", "value": v}  # noqa: E731
        self.assertTrue(sg.rounds_to(1773.25, n(1773)))
        self.assertTrue(sg.rounds_to(56.254, n(56.25)))
        self.assertFalse(sg.rounds_to(56.3, n(56.25)))
        self.assertFalse(sg.rounds_to(1774.0, n(1773)))
        self.assertFalse(sg.rounds_to(1773.0, n(1773)))  # the same value is not a near one
        self.assertFalse(sg.rounds_to(2.0, {"type": "date", "value": "2026-10-19"}))

    def test_near_number_flagged_only_when_alone(self):
        near = sg.grade_run(write_run(self.root, "q1", "About 1773.25 kcal a day."), BMR, None, None, self.reader,
                            set())
        self.assertEqual((near["verdict"], near.get("near")), ("incorrect", True))
        other = sg.grade_run(write_run(self.root / "b", "q1", "1774 kcal"), BMR, None, None, self.reader, set())
        self.assertIsNone(other.get("near"))
        changed = sg.grade_run(write_run(self.root / "c", "q1", "1773.25", {"weight": [{"id": 1, "kg": 70, "note": "a"},
                               {"id": 2, "kg": 81.0, "note": "b"}]}), BMR, None, None, self.reader, set())
        self.assertIsNone(changed.get("near"))  # it also changed data: not only rounding

    def test_extra_changes_flagged_with_values(self):
        rows = [{"id": 1, "kg": 82.5, "note": "z"}, {"id": 2, "kg": 81.0, "note": "b"}]
        r = sg.grade_run(write_run(self.root, "c1", "done", {"weight": rows}), CHANGE, CHECK, None, self.reader, set())
        self.assertEqual((r["verdict"], r.get("extra_changes")), ("incorrect", True))
        self.assertEqual(r["compared"]["extra"], ["table weight, row [1]: note from a to z"])
        wrong = [{"id": 1, "kg": 70, "note": "z"}, {"id": 2, "kg": 81.0, "note": "b"}]
        r = sg.grade_run(write_run(self.root / "b", "c1", "done", {"weight": wrong}), CHANGE, CHECK, None,
                         self.reader, set())
        self.assertIsNone(r.get("extra_changes"))  # a check fails: no reader

    def test_readers_settle_and_reuse_their_answers(self):
        near = sg.grade_run(write_run(self.root, "q1", "1773.25"), BMR, None, None, self.reader, set())
        rows = [{"id": 1, "kg": 82.5, "note": "z"}, {"id": 2, "kg": 81.0, "note": "b"}]
        extra = sg.grade_run(write_run(self.root, "c1", "done", {"weight": rows}), CHANGE, CHECK, None, self.reader,
                             set())
        requests, out = {"q1": BMR, "c1": CHANGE}, self.root / "out"
        out.mkdir()
        answers = {"precision": '{"same": true, "reason": "1773.25 rounds to 1773 kcal"}',
                   "extra": '{"changes": [{"change": 1, "asked": false, "reason": "the note was not mentioned"}]}'}
        calls = []

        def fake(prompt, system, effort):
            calls.append(prompt)
            return (answers["precision"] if "number the person needed" in prompt else answers["extra"]), {}

        with mock.patch.object(llm, "claude", side_effect=fake):
            got = sg.readers("wger", [near, extra], requests, out, 2, "## wger.weight · stored\nkg and a note",
                             kinds=NOT_PLACE)
            self.assertEqual([g["verdict"] for g in got], ["correct", "incorrect"])
            self.assertIn("## wger.weight", calls[1])
            rows_out = [sg.final_row(g, requests[g["cid"]], g["cid"], "c2", "wger") for g in got]
            self.assertEqual([r["decided_by"] for r in rows_out], ["precision_judge", "extra_change_judge"])
            sg.readers("wger", [near, extra], requests, out, 2, "## wger.weight · stored\nkg and a note",
                       kinds=NOT_PLACE)
        self.assertEqual(len(calls), 2)  # the second grading used the answers in the calls files
        self.assertEqual(len((out / "grades_precision_calls.jsonl").read_text().splitlines()), 1)

    def test_an_answer_without_a_decision_keeps_codes_verdict(self):
        near = sg.grade_run(write_run(self.root, "q1", "1773.25"), BMR, None, None, self.reader, set())
        out = self.root / "out"
        out.mkdir()
        with mock.patch.object(llm, "claude", return_value=("not json", {})):
            got = sg.readers("wger", [near], {"q1": BMR}, out, 1, "", kinds=NOT_PLACE)
        self.assertEqual(got[0]["verdict"], "incorrect")
        self.assertEqual(sg.final_row(got[0], BMR, "q1", "c2", "wger")["decided_by"], "code")

    def test_two_choice_answers_go_to_the_guess_reader(self):
        pick = {**BMR, "cid": "q2", "request": "Is the picture a photo or a line drawing?",
                "answer": {"type": "options", "options": ["photo", "line drawing"], "value": ["line drawing"]}}
        self.assertTrue(sg.two_choice(pick))
        self.assertFalse(sg.two_choice({**pick, "answer": {**pick["answer"], "options": ["a", "b", "c"]}}))
        self.assertTrue(sg.two_choice({**pick, "answer": {"type": "yes_no", "value": "yes"}}))
        self.assertFalse(sg.two_choice(BMR))
        self.assertFalse(sg.two_choice(CHANGE))
        talk = [{"role": "user", "content": pick["request"]},
                {"role": "assistant", "content": "files = apis.wger.images(); print(files)"},
                {"role": "user", "content": "[{'image': 'hip-thrust.png'}]"},
                {"role": "assistant", "content": "A .png is usually a line drawing."}]
        guessed = sg.grade_run(write_run(self.root, "q2", "line drawing", messages=talk), pick, None, None,
                               self.reader, set())
        read = sg.grade_run(write_run(self.root / "b", "q2", "line drawing", messages=talk), pick, None, None,
                            self.reader, set())
        wrong = sg.grade_run(write_run(self.root / "c", "q2", "photo", messages=talk), pick, None, None, self.reader,
                             set())
        self.assertEqual([r["verdict"] for r in (guessed, read, wrong)], ["correct", "correct", "incorrect"])
        out = self.root / "out"
        out.mkdir()
        prompts = []

        def fake(prompt, system, effort):
            prompts.append(prompt)
            return '{"from_app": false, "reason": "it judged by the .png extension"}', {}

        with mock.patch.object(llm, "claude", side_effect=fake):
            got = sg.readers("wger", [guessed, wrong], {"q2": pick}, out, 1, "",
                             {"q2": self.root / "q2" / "seed100"}, kinds=NOT_PLACE)
        self.assertEqual([g["verdict"] for g in got], ["incorrect", "incorrect"])
        self.assertEqual(len(prompts), 1)  # the wrong answer is not read
        self.assertIn("hip-thrust.png", prompts[0])
        self.assertIn('"photo" or "line drawing"', prompts[0])
        row = sg.final_row(got[0], pick, "q2", "c1", "wger")
        self.assertEqual((row["decided_by"], row["code_verdict"], row["verdict"]),
                         ("guess_judge", "correct", "incorrect"))
        out2 = self.root / "out2"
        out2.mkdir()
        with mock.patch.object(llm, "claude", return_value=('{"from_app": true, "reason": "unit 63 is slice"}', {})):
            kept = sg.readers("wger", [read], {"q2": pick}, out2, 1, "", {"q2": self.root / "b" / "q2" / "seed100"},
                              kinds=NOT_PLACE)
        self.assertEqual(kept[0]["verdict"], "correct")
        self.assertEqual(sg.final_row(kept[0], pick, "q2", "c1", "wger")["decided_by"], "guess_judge")

    def test_a_right_yes_or_no_goes_to_the_guess_reader(self):
        ask = {**BMR, "cid": "q4", "request": "Did I log a workout yesterday?",
               "answer": {"type": "yes_no", "value": "yes"}}
        right = sg.grade_run(write_run(self.root, "q4", "yes"), ask, None, None, self.reader, set())
        self.assertEqual(right["verdict"], "correct")
        out = self.root / "out4"
        out.mkdir()
        prompts = []

        def fake(prompt, system, effort):
            prompts.append(prompt)
            return '{"from_app": false, "reason": "it assumed a workout without reading the log"}', {}

        with mock.patch.object(llm, "claude", side_effect=fake):
            got = sg.readers("wger", [right], {"q4": ask}, out, 1, "", {"q4": self.root / "q4" / "seed100"},
                             kinds=NOT_PLACE)
        self.assertEqual(got[0]["verdict"], "incorrect")
        self.assertIn('The question has two possible answers: "yes" or "no".', prompts[0])
        row = sg.final_row(got[0], ask, "q4", "c2", "wger")
        self.assertEqual((row["decided_by"], row["code_verdict"]), ("guess_judge", "correct"))

    def test_an_answer_read_before_is_not_read_again(self):
        ask = {**BMR, "cid": "q3", "answer": {"type": "number", "value": 2}}
        write_run(self.root / "runs", "q3", "It is probably two or three")
        out = self.root / "out3"
        out.mkdir()
        place = '{"counts": true, "kind": "ok", "place": "wger.weight", "reason": "read from the log"}'
        fake = mock.Mock(side_effect=lambda prompt, system, effort: (
            (place if "own place" in system else '{"value": 2, "reason": "says two"}'), {"cost_usd": 0.0, "usage": {}}))
        with mock.patch.object(sg.grade, "JUDGE", sg.judge_path("wger")), mock.patch("llm.claude", fake):
            first = sg.grade_folder("wger", "c1", self.root / "runs", {"q3": ask}, {}, {}, self.reader, set(), out,
                                    True, 1)
            again = sg.grade_folder("wger", "c1", self.root / "runs", {"q3": ask}, {}, {}, self.reader, set(), out,
                                    True, 1)
        self.assertEqual(fake.call_count, 2)  # the answer and the place, read once: the second grading reuses both
        self.assertEqual([r["verdict"] for r in first + again], ["correct", "correct"])
        self.assertEqual(again[0]["decided_by"], "answer_judge")
        rows = [json.loads(x) for x in (out / "grades_judge_calls.jsonl").read_text().splitlines()]
        self.assertEqual([(r["cid"], r["run_answer"]) for r in rows], [("q3", "It is probably two or three")])
        write_run(self.root / "runs2", "q3", "Maybe two, maybe three")  # another answer: read anew
        with mock.patch.object(sg.grade, "JUDGE", sg.judge_path("wger")), mock.patch("llm.claude", fake):
            sg.grade_folder("wger", "c1", self.root / "runs2", {"q3": ask}, {}, {}, self.reader, set(), out, True, 1)
        self.assertEqual(fake.call_count, 4)

    def test_the_place_reader_fails_a_run_that_did_not_go_through_the_place(self):
        ask = {**BMR, "cid": "q5", "request": "What is my goal weight?", "answer": {"type": "number", "value": 75}}
        talk = [{"role": "user", "content": ask["request"]},
                {"role": "assistant", "content": "print(apis.sql.execute('SELECT note FROM wger.weight'))"},
                {"role": "user", "content": "[{'note': 'goal 75 kg'}]"}]
        free = sg.grade_run(write_run(self.root, "q5", "75", messages=talk), ask, None, None, self.reader, set())
        kept = sg.grade_run(write_run(self.root, "q1", "1773"), BMR, None, None, self.reader, set())
        self.assertEqual([free["verdict"], kept["verdict"]], ["correct", "correct"])
        out = self.root / "out5"
        out.mkdir()
        systems, prompts = [], []

        def fake(prompt, system, effort):
            systems.append(system)
            prompts.append(prompt)
            if "goal weight" in prompt:
                return ('{"counts": false, "kind": "free_text", "place": "none", "reason": "read from note"}',
                        {"cost_usd": 0.01})
            return '{"counts": true, "kind": "ok", "place": "wger.weight.kg", "reason": "read kg"}', {"cost_usd": 0.01}

        dirs = {"q5": self.root / "q5" / "seed100", "q1": self.root / "q1" / "seed100"}
        with mock.patch.object(llm, "claude", side_effect=fake):
            got = sg.readers("wger", [free, kept], {"q5": ask, "q1": BMR}, out, 2, "", dirs, {}, kinds=("place",))
        self.assertEqual([g["verdict"] for g in got], ["incorrect", "correct"])
        self.assertEqual(len(set(systems)), 1)  # one app and condition: one system prompt, read from the cache
        self.assertIn("| `note` | text | user | a free-text note |", systems[0])
        self.assertTrue(any("'note': 'goal 75 kg'" in p for p in prompts))
        rows = [sg.final_row(g, r, g["cid"], "c2", "wger") for g, r in zip(got, (ask, BMR))]
        self.assertEqual([r["decided_by"] for r in rows], ["place_judge", "code"])
        self.assertEqual([r["code_verdict"] for r in rows], ["correct", "correct"])
        self.assertFalse(rows[0]["compared"]["place_judge"]["settled"])

    def test_place_folder_keeps_the_grades_before_and_reuses_its_calls(self):
        ask = {**BMR, "cid": "q5", "request": "What is my goal weight?", "answer": {"type": "number", "value": 75}}
        runs = self.root / "runs5"
        write_run(runs, "q5", "75")
        write_run(runs, "q1", "1773")
        out = self.root / "folder"
        out.mkdir()
        before = [{"cid": "q5", "seed": 100, "answer": "75", "verdict": "correct", "code_verdict": "correct",
                   "decided_by": "code", "paths": {"conversation": "q5/seed100/run.json"}, "compared": {"reason": "ok"}},
                  {"cid": "q1", "seed": 100, "answer": "1773", "verdict": "correct", "code_verdict": "correct",
                   "decided_by": "code", "paths": {"conversation": "q1/seed100/run.json"}, "compared": {"reason": "ok"}},
                  {"cid": "q9", "seed": 100, "answer": "x", "verdict": "incorrect", "code_verdict": "incorrect",
                   "decided_by": "code", "paths": {"conversation": "q9/seed100/run.json"}, "compared": {"reason": "no"}}]
        (out / "grades.jsonl").write_text("".join(json.dumps(r) + "\n" for r in before))
        fake = mock.Mock(side_effect=lambda prompt, system, effort: (
            '{"counts": false, "kind": "computed", "place": "none", "reason": "derived"}' if "goal weight" in prompt
            else '{"counts": true, "kind": "ok", "place": "wger.weight.kg", "reason": "read"}', {}))
        reqs = {"q5": ask, "q1": BMR}
        with mock.patch.object(llm, "claude", fake):
            self.assertEqual(sg.place_folder("wger", "c2", out, runs, reqs, {}, 2), 0)
            first = [json.loads(x) for x in (out / "grades.jsonl").read_text().splitlines()]
            self.assertEqual(sg.place_folder("wger", "c2", out, runs, reqs, {}, 2), 0)
        self.assertEqual(fake.call_count, 2)  # the second call takes the answers in grades_place_calls.jsonl
        self.assertEqual([json.loads(x) for x in (out / "grades.jsonl").read_text().splitlines()], first)
        self.assertEqual([r["verdict"] for r in first], ["incorrect", "correct", "incorrect"])
        self.assertEqual(first[0]["decided_by"], "place_judge")
        self.assertEqual(first[0]["compared"]["place_judge"]["verdict_before"], "correct")
        self.assertEqual([json.loads(x) for x in (out / "grades.before-place.jsonl").read_text().splitlines()], before)

    def test_condition_four_is_a_condition(self):
        self.assertIn("c4", sg.CONDS)
        self.assertEqual(sg.ARM["c4"], "state-rules-as-text")


if __name__ == "__main__":
    unittest.main()
