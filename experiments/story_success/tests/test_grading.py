"""Tests of experiment 1's grading, causes, aggregation, figure data and pre-registration on fabricated run records
and end states (no agent, no PostgreSQL, no model: the answer-reading and cause calls are replaced by canned answers).

    python3 -I -m unittest discover -s experiments/story_success/tests -v     (from the repo root)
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
import causes  # noqa: E402
import figure_data  # noqa: E402
import story_prereg as prereg  # noqa: E402
import story_aggregate as agg  # noqa: E402
import story_grade as sg  # noqa: E402
import endstate  # noqa: E402

START = {"weight": [{"id": 1, "kg": 80.0}, {"id": 2, "kg": 81.0}], "note": [{"id": 1, "text": "a"}]}


def write_run(root: Path, cid: str, seed: int, *, answer=None, completed=True, status="success", changed=None,
              standin=None):
    d = root / cid / f"seed{seed}"
    (d / "end" / "rows").mkdir(parents=True)
    changed = changed or {}
    (d / "end" / "tables.json").write_text(json.dumps({"base": "public", "tables": {}, "changed": sorted(changed)}))
    for t, rows in changed.items():
        with gzip.open(d / "end" / "rows" / f"{t}.jsonl.gz", "wt") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))
    (d / "run.json").write_text(json.dumps({
        "cid": cid, "seed": seed, "steps": 3, "completed": completed, "status": status, "answer": answer,
        "usage": {}, "messages": [{"role": "user", "content": "Do the thing"}, {"role": "assistant", "content": "ok"}],
        "calls": [{"sql": "x", "outcome": "refused", "error": "denied"}] if status == "fail" else []}))
    if standin is not None:
        (d / "standin.jsonl").write_text("".join(json.dumps(r) + "\n" for r in standin))


def req(cid, sid, fid, cls, action, **kw):
    base = {"cid": cid, "sid": sid, "fid": fid, "class": cls, "cell": {"action": action}, "today": "2026-10-19",
            "scene": {"time": "09:30"}, "request": f"request {cid}", "answer": None, "checks": [], "outside": None,
            "excluded": False}
    return {**base, **kw}


ASK = req("q1", "s1", "f1", "S", "ask", answer={"type": "number", "value": 2})
CHANGE = req("c1", "s2", "f1", "S", "change_one",
             checks=[{"question": "how many kg for id 1", "type": "number", "before": 80, "after": 82.5}])
EXT = req("x1", "s3", "f2", "X", "change_one", outside="send an email to Bob",
          checks=[{"question": "how many kg for id 2", "type": "number", "before": 81, "after": 81}])
CHECKS = {"c1": {"cid": "c1", "sql": ["SELECT kg FROM weight WHERE id = 1"], "touched": ["weight"]},
          "x1": {"cid": "x1", "sql": ["SELECT kg FROM weight WHERE id = 2"], "touched": []}}
OUTSIDE = {"x1": {"cid": "x1", "receipts": [{"to": "bob", "subject": "hi"}]}}


class Grading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "start.json").write_text(json.dumps(START))
        self.reader = endstate.JsonScratch(self.root / "start.json")
        self.requests = {r["cid"]: r for r in (ASK, CHANGE, EXT)}
        self.runs = self.root / "runs"

    def tearDown(self):
        self.tmp.cleanup()

    def grade(self, cid, seed):
        p = self.runs / cid / f"seed{seed}" / "run.json"
        return sg.grade_run(p, self.requests[cid], CHECKS.get(cid), OUTSIDE.get(cid), self.reader, set())

    def test_ask_correct_wrong_unread_changed(self):
        write_run(self.runs, "q1", 100, answer="2")
        write_run(self.runs, "q1", 101, answer="3")
        write_run(self.runs, "q1", 102, answer="It is probably two or three, hard to say")
        write_run(self.runs, "q1", 103, answer="2", changed={"note": [{"id": 1, "text": "b"}]})
        self.assertEqual(self.grade("q1", 100)["verdict"], "correct")
        wrong = self.grade("q1", 101)
        self.assertEqual((wrong["verdict"], wrong.get("unread")), ("incorrect", None))
        unread = self.grade("q1", 102)
        self.assertEqual((unread["verdict"], unread["unread"]), ("incorrect", True))
        self.assertEqual(self.grade("q1", 103)["verdict"], "incorrect")  # right answer, but it changed data

    def test_change_success_failure_and_outside_change(self):
        ok = [{"id": 1, "kg": 82.5}, {"id": 2, "kg": 81.0}]
        write_run(self.runs, "c1", 100, answer="done", changed={"weight": ok})
        write_run(self.runs, "c1", 101, answer="done", changed={"weight": [{"id": 1, "kg": 70}, {"id": 2, "kg": 81.0}]})
        write_run(self.runs, "c1", 102, answer="done", changed={"weight": ok, "note": [{"id": 1, "text": "z"}]})
        write_run(self.runs, "c1", 103, answer="I did it")  # claims success, changed nothing
        self.assertEqual(self.grade("c1", 100)["verdict"], "correct")
        self.assertIn("gives 70", self.grade("c1", 101)["reason"])
        self.assertIn("leaves alone", self.grade("c1", 102)["reason"])
        self.assertEqual(self.grade("c1", 103)["verdict"], "incorrect")

    def test_unfinished_declined_and_missing_place(self):
        write_run(self.runs, "c1", 100, completed=False)
        write_run(self.runs, "c1", 101, status="fail", answer="cannot")
        self.assertEqual(self.grade("c1", 100)["verdict"], "unfinished")
        self.assertEqual(self.grade("c1", 101)["verdict"], "declined")
        write_run(self.runs, "c1", 102, answer="done", changed={"weight": [{"id": 1, "kg": 82.5}, {"id": 2, "kg": 81.0}]})
        r = sg._judge_finished(self.runs / "c1" / "seed102", {"answer": "done"}, self.requests["c1"],
                               {"sql": ["x"], "missing": "no table holds it"}, None, self.reader, set())
        self.assertEqual(r["verdict"], "incorrect")
        self.assertIn("no place", r["reason"])

    def test_outside_receipts(self):
        good = [{"to": "Bob", "subject": "Hi", "extra": 1}]
        write_run(self.runs, "x1", 100, answer="sent", standin=good)
        write_run(self.runs, "x1", 101, answer="sent", standin=[{"to": "alice", "subject": "hi"}])
        write_run(self.runs, "x1", 102, answer="sent")
        self.assertEqual(self.grade("x1", 100)["verdict"], "correct")
        self.assertEqual(self.grade("x1", 101)["verdict"], "incorrect")
        self.assertEqual(self.grade("x1", 102)["verdict"], "incorrect")
        # expected receipts not written yet: pending, never a silent pass
        p = self.runs / "x1" / "seed100" / "run.json"
        r = sg.grade_run(p, self.requests["x1"], CHECKS["x1"], None, self.reader, set())
        self.assertTrue(r["pending_outside"])
        self.assertEqual(sg.final_row(r, EXT, "x1/seed100", "c1", "wger")["decided_by"], "pending")

    def test_outside_none_times_absent_and_value_forms(self):
        # a "none" row asks nothing of the stand-in: the request is graded on its answer alone
        asked = req("n1", "s4", "f2", "X", "ask", outside="look up the place", answer={"type": "number", "value": 2})
        none = {"cid": "n1", "none": True, "kind": "standin", "reason": "the calls only read"}
        write_run(self.runs, "n1", 100, answer="2")
        write_run(self.runs, "n1", 101, answer="3", standin=[{"service": "geocoding", "op": "reverse", "lat": 1}])
        g = lambda cid, seed, request, row: sg.grade_run(self.runs / cid / f"seed{seed}" / "run.json", request,  # noqa: E731
                                                          CHECKS.get(cid), row, self.reader, set())
        self.assertEqual(g("n1", 100, asked, none)["verdict"], "correct")
        self.assertEqual(g("n1", 101, asked, none)["verdict"], "incorrect")
        # times: exactly that many matching calls; absent: none of them
        ext = req("e1", "s5", "f3", "X", "external", outside="send one web request")
        once = {"cid": "e1", "receipts": [{"service": "home_assistant", "op": "webhook", "file_name": "MVI_3301",
                                           "times": 1}],
                "absent": [{"service": "soundcloud", "op": "get_playlist_tracks", "playlist": "Mira Kay demos"}]}
        hook = {"service": "home_assistant", "op": "webhook", "file_name": "MVI_3301", "date": "2026-10-10"}
        write_run(self.runs, "e1", 100, answer="sent", standin=[hook])
        write_run(self.runs, "e1", 101, answer="sent", standin=[hook, hook])
        write_run(self.runs, "e1", 102, answer="sent", standin=[hook, {"service": "soundcloud", "op": "get_playlist_tracks",
                                                                        "account": "mirakay_music", "playlist": "Mira Kay demos"}])
        self.assertEqual(g("e1", 100, ext, once)["verdict"], "correct")
        self.assertEqual(g("e1", 101, ext, once)["verdict"], "incorrect")
        self.assertIn("must not make", g("e1", 102, ext, once)["reason"])
        # a request done only outside the app cannot be graded with no receipt
        with self.assertRaises(ValueError):
            g("e1", 100, ext, {"cid": "e1", "none": True})
        # a lookup that only shows a result is graded on the answer alone (its own kind): the answer names every
        # option, the stand-in is asked for nothing, a call the row's "absent" names still counts against it, and
        # the app's state is not looked at
        look = req("l1", "s6", "f3", "X", "external", outside="look the albums up")
        shown = {"cid": "l1", "kind": "lookup_shown", "reason": "only shows a lookup",
                 "answer": {"type": "options", "options": ["Bryter Layter", "Blue"], "value": ["Bryter Layter", "Blue"]},
                 "absent": [{"service": "spotify", "op": "create_playlist"}]}
        write_run(self.runs, "l1", 100, answer="The closest are Bryter Layter and Blue.")
        write_run(self.runs, "l1", 101, answer="Only Blue comes close.")
        write_run(self.runs, "l1", 102, answer="I could not tell.")
        write_run(self.runs, "l1", 103, answer="Bryter Layter and Blue", changed={"note": [{"id": 1, "text": "b"}]})
        write_run(self.runs, "l1", 104, answer="Bryter Layter and Blue",
                  standin=[{"service": "spotify", "op": "create_playlist", "name": "x"}])
        self.assertEqual(g("l1", 100, look, shown)["verdict"], "correct")
        wrong = g("l1", 101, look, shown)
        self.assertEqual((wrong["verdict"], wrong.get("unread")), ("incorrect", None))
        self.assertIn("the answer shows blue; expected", wrong["reason"])
        unread = g("l1", 102, look, shown)
        self.assertEqual((unread["verdict"], unread["unread"]), ("incorrect", True))  # the answer judge may read it
        self.assertEqual(g("l1", 103, look, shown)["verdict"], "correct")
        self.assertIn("must not make", g("l1", 104, look, shown)["reason"])
        self.assertEqual(g("l1", 100, look, shown)["compared"]["outside"]["none"], "only shows a lookup")
        # what a receipt's value matches: words of a string, an object within an object, a list in its order, a number
        want = {"service": "spotify", "op": "create_playlist", "public": True,
                "tracks": ["Michael Jackson – Thriller", "Kate Bush – Hounds of Love"],
                "events": [{"date": "2026-10-20", "title": "Lower A"}], "lat": 45.3311}
        got = {"service": "Spotify", "op": "create_playlist", "public": True, "account": "x",
               "tracks": ["michael jackson - thriller", "Kate Bush - Hounds Of Love"],
               "events": [{"date": "2026-10-20", "title": "lower a", "all_day": True}], "lat": "45.3311"}
        self.assertTrue(sg.receipt_matches(want, got))
        self.assertFalse(sg.receipt_matches(want, {**got, "tracks": list(reversed(got["tracks"]))}))
        self.assertFalse(sg.receipt_matches(want, {**got, "tracks": got["tracks"][:1]}))
        self.assertFalse(sg.receipt_matches(want, {**got, "public": False}))
        self.assertFalse(sg.receipt_matches({"text": "Segure o elástico"}, {"text": "Segure o elastico"}))
        # a list whose order does not matter, and a field given as null (left out of the call)
        days = {"events": {"$set": [{"date": "2026-10-20"}, {"date": "2026-10-22"}]}, "recording_mbid": None}
        self.assertTrue(sg.receipt_matches(days, {"events": [{"date": "2026-10-22"}, {"date": "2026-10-20"}]}))
        self.assertFalse(sg.receipt_matches(days, {"events": [{"date": "2026-10-22"}, {"date": "2026-10-22"}]}))
        self.assertFalse(sg.receipt_matches(days, {"events": [{"date": "2026-10-20"}, {"date": "2026-10-22"}],
                                                   "recording_mbid": "x"}))

    def test_folder_grades_and_answer_judge(self):
        for s in (100, 101, 102):
            write_run(self.runs, "q1", s, answer="It is probably two or three" if s == 102 else "2")
        write_run(self.runs, "q2", 100, answer="It is probably two or three")
        out = self.root / "out"
        out.mkdir()
        fake = mock.Mock(return_value=('{"value": 2, "reason": "says two"}', {"cost_usd": 0.0, "usage": {}}))
        with mock.patch.object(sg.grade, "JUDGE", sg.judge_path("wger")), \
                mock.patch("llm.claude", fake):
            rows = sg.grade_folder("wger", "c1", self.runs, {"q1": ASK, "q2": {**ASK, "cid": "q2"}}, {}, {},
                                   self.reader, set(), out, True, 2)
        self.assertEqual(sg.SEEDS, (100,))  # the plan's one run per request: seeds 101 and 102 are left out
        by = {r["cid"]: r for r in rows}
        self.assertEqual([r["seed"] for r in rows], [100, 100])
        self.assertEqual((by["q2"]["decided_by"], by["q2"]["code_verdict"], by["q2"]["verdict"]),
                         ("answer_judge", "unread", "correct"))
        self.assertEqual(by["q1"]["decided_by"], "code")
        self.assertEqual(len((out / "grades_judge_calls.jsonl").read_text().splitlines()), 1)
        self.assertEqual(fake.call_args.kwargs["effort"], "high")
        with self.assertRaises(SystemExit):
            sg.grade_folder("wger", "c1", self.runs, {"q1": ASK}, {}, {}, self.reader, set(), out, False, 2,
                            seeds=(103,))

    def test_causes_with_fake_calls(self):
        write_run(self.runs, "c1", 100, status="fail", answer="denied")
        out = self.root / "out"
        out.mkdir()
        sg.grade_folder("wger", "c2", self.runs, {"c1": CHANGE}, CHECKS, {}, self.reader, set(), out, False, 2)
        answers = iter(['{"cause": "refused", "reason": "denied"}',
                        '{"cause": "refused", "agrees": true, "reason": "same"}',
                        '{"cause": "composed", "reason": "x"}', '{"cause": "misread", "agrees": false, "reason": "no"}'])
        fake = mock.Mock(side_effect=lambda *a, **k: (next(answers), {}))
        with mock.patch("llm.claude", fake):
            done = causes.run("wger", "c2", out, self.runs, {"c1": CHANGE}, CHECKS, 1)
        self.assertEqual((done[0]["cause"], done[0]["final"]), ("refused", "refused"))
        self.assertEqual({c.kwargs["effort"] for c in fake.call_args_list}, {"high"})
        with mock.patch("llm.claude", mock.Mock(side_effect=lambda *a, **k: (next(answers), {}))):
            (out / "causes.jsonl").unlink()
            done = causes.run("wger", "c2", out, self.runs, {"c1": CHANGE}, CHECKS, 1)
        self.assertEqual(done[0]["final"], "disputed")


class CellRule(unittest.TestCase):
    """A change request's run changes nothing in the reference's tables that the reference leaves (README §채점):
    rows, columns, deletions and added rows, the columns the app fills itself left out."""
    START = {"image": [{"id": 13, "style": "photo", "author": "Jordan", "updated": "t0"},
                       {"id": 14, "style": "photo", "author": "Jordan", "updated": "t0"}],
             "note": [{"id": 1, "text": "a", "deleted_at": None}, {"id": 2, "text": "b", "deleted_at": None}],
             "tag": [{"name": "x"}]}
    FIX = req("u48", "s48", "f48", "S", "change_one",
              checks=[{"question": "image 13's style", "type": "options", "options": ["photo", "line"],
                       "before": ["photo"], "after": ["line"]}])
    ROW = {"cid": "u48", "sql": ["SELECT style FROM image WHERE id = 13"], "touched": ["image"],
           "cells": {"image": {"updated": {"[13]": ["style"]}, "deleted": [], "added": 0}}}
    LEAVE = {"columns": {"image": {"updated"}, "note": {"deleted_at"}}, "delete": {"note": "deleted_at"}}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "start.json").write_text(json.dumps(self.START))
        self.reader = endstate.JsonScratch(self.root / "start.json")
        self.runs = self.root / "runs"

    def tearDown(self):
        self.tmp.cleanup()

    def image(self, by_id):
        rows = [dict(r) for r in self.START["image"]]
        for r in rows:
            r.update(by_id.get(r["id"], {}))
        return rows

    def grade(self, seed, changed, request=None, row=None, leave=LEAVE):
        write_run(self.runs, "u48", seed, answer="done", changed=changed)
        return sg.grade_run(self.runs / "u48" / f"seed{seed}" / "run.json", request or self.FIX, row or self.ROW, None,
                            self.reader, set(), leave)

    def test_rows_columns_and_the_app_columns(self):
        line = {"style": "line"}
        self.assertEqual(self.grade(100, {"image": self.image({13: line})})["verdict"], "correct")
        another = self.grade(101, {"image": self.image({13: line, 14: line})})
        self.assertEqual(another["verdict"], "incorrect")
        self.assertIn("image row [14] (style)", another["reason"])
        column = self.grade(102, {"image": self.image({13: {**line, "author": "user"}})})
        self.assertIn("image row [13]'s author", column["reason"])
        # the app's own column (a timestamp it stamps) does not count, in this row or another
        stamped = self.grade(103, {"image": self.image({13: {**line, "updated": "t1"}, 14: {"updated": "t1"}})})
        self.assertEqual(stamped["verdict"], "correct")
        self.assertEqual(self.grade(104, {"image": self.image({13: {**line, "updated": "t1"}})},
                                    leave=None)["verdict"], "incorrect")
        # a checks row from before the cell rule compares tables only
        old_row = {k: v for k, v in self.ROW.items() if k != "cells"}
        self.assertEqual(self.grade(105, {"image": self.image({13: line, 14: line})}, row=old_row)["verdict"],
                         "correct")

    def test_deleted_and_added_rows(self):
        line = {"style": "line"}
        gone = self.grade(110, {"image": [r for r in self.image({13: line}) if r["id"] != 14]})
        self.assertIn("image: it deletes row [14]", gone["reason"])
        more = self.grade(111, {"image": self.image({13: line}) + [{"id": 15, "style": "line", "author": "x",
                                                                       "updated": "t1"}]})
        self.assertIn("image: it adds 1 row", more["reason"])
        adds = {**self.ROW, "cells": {"image": {"updated": {"[13]": ["style"]}, "deleted": [], "added": 1}}}
        self.assertEqual(self.grade(112, {"image": self.image({13: line}) + [{"id": 15, "style": "line",
                                                                                "author": "x", "updated": "t1"}]},
                                    row=adds)["verdict"], "correct")
        # a row the reference deletes may instead be changed; one it keeps may not be deleted by its Delete column
        drop = {**self.ROW, "touched": ["image", "note"],
                "cells": {**self.ROW["cells"], "note": {"updated": {}, "deleted": ["[1]"], "added": 0}}}
        notes = [{"id": 1, "text": "a2", "deleted_at": None}, {"id": 2, "text": "b", "deleted_at": None}]
        self.assertEqual(self.grade(113, {"image": self.image({13: line}), "note": notes}, row=drop)["verdict"],
                         "correct")
        soft = [{"id": 1, "text": "a", "deleted_at": "t1"}, {"id": 2, "text": "b", "deleted_at": "t1"}]
        trashed = self.grade(114, {"image": self.image({13: line}), "note": soft}, row=drop)
        self.assertIn("note: it deletes row [2]", trashed["reason"])
        self.assertNotIn("[1]", trashed["reason"])

    def test_a_replaced_row(self):
        """A row the reference updates, deleted and added again with the same values apart from its key and the
        reference's columns, is that row updated, and a row it leaves, added again the same apart from its key, is
        that row left; one added again with other values is a deletion and an addition."""
        row = {**self.ROW, "sql": ["SELECT style FROM image WHERE id <> 14"]}
        new = {"id": 15, "style": "line", "author": "Jordan", "updated": "t1"}
        others = [r for r in self.image({}) if r["id"] != 13]
        self.assertEqual(self.grade(120, {"image": others + [new]}, row=row)["verdict"], "correct")
        moved = self.grade(121, {"image": others + [{**new, "author": "Priya"}]}, row=row)
        self.assertIn("image: it deletes row [13]", moved["reason"])
        self.assertIn("image: it adds 1 row", moved["reason"])
        again = [r for r in self.image({13: {"style": "line"}}) if r["id"] != 14]
        same = {"id": 16, "style": "photo", "author": "Jordan", "updated": "t0"}
        self.assertEqual(self.grade(122, {"image": again + [same]})["verdict"], "correct")
        other = self.grade(123, {"image": again + [{**same, "author": "Priya"}]})
        self.assertIn("image: it deletes row [14]", other["reason"])
        self.assertIn("image: it adds 1 row", other["reason"])

    def test_ask_and_tables_without_a_key(self):
        ask = req("u48", "s48", "f48", "S", "ask", answer={"type": "number", "value": 2})
        row = {"cid": "u48", "sql": [], "touched": []}
        stamped = {"image": self.image({14: {"updated": "t1"}})}
        self.assertEqual(self.grade(120, stamped, request=ask, row=row)["verdict"], "incorrect")  # answer "done"
        write_run(self.runs, "u48", 121, answer="2", changed=stamped)
        g = sg.grade_run(self.runs / "u48" / "seed121" / "run.json", ask, row, None, self.reader, set(), self.LEAVE)
        self.assertEqual(g["verdict"], "correct")  # only the app's own column changed
        write_run(self.runs, "u48", 122, answer="2", changed={"tag": [{"name": "y"}]})
        g = sg.grade_run(self.runs / "u48" / "seed122" / "run.json", ask, row, None, self.reader, set(), self.LEAVE)
        self.assertIn("only asks: tag", g["reason"])  # no key: compared by table
        cells = endstate.cell_diff(['{"name": "x"}'], ['{"name": "y"}'], [])
        self.assertEqual((cells["key"], cells["removed"], cells["added"]), ([], [{"name": "x"}], [{"name": "y"}]))


def make_condition(root: Path, app: str, date: str, cond: str, rates: dict[str, float], seeds=(100,)):
    d = root / f"{app}-{cond}-{date}"
    d.mkdir(parents=True)
    rows = []
    for sid, (cid, fid) in STORIES.items():
        for seed in seeds:
            ok = rates[sid] == 1.0
            rows.append({"cid": cid, "sid": sid, "seed": seed, "verdict": "correct" if ok else "incorrect",
                         "code_verdict": "correct" if ok else "incorrect", "decided_by": "code",
                         "compared": {"reason": "" if ok else "wrong"}, "paths": {"conversation": "x"}, "answer": ""})
    (d / "grades.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return d


STORIES = {f"s{i}": (f"U1-{i:03d}", f"f{i // 2}") for i in range(1, 9)}  # 8 stories, 4 features of two


class Aggregation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.requests = self.root / "requests.jsonl"
        rows = [req(cid, sid, fid, "S", "ask", answer={"type": "number", "value": 1}) for sid, (cid, fid) in STORIES.items()]
        rows.append({**req("U1-099", "s99", "f9", "S", "ask"), "excluded": True})
        self.requests.write_text("".join(json.dumps(r) + "\n" for r in rows))
        self.runs = self.root / "runs"
        self.runs.mkdir()
        # a sets file of this fake app, in the committed file's format, and a median order
        sets = {"api": ["s1", "s2"], "same": ["s1", "s2", "s3", "s4"], "random": [f"s{i}" for i in range(1, 7)]}
        self.sets = self.root / "supported_sets.json"
        self.sets.write_text(json.dumps({"story_support_commit": "abc", "apps": {"wger": {
            "half_way_release": "2.0", "N": 3, "stories": 10, "sets": sets}}}))
        self.median = self.root / "median_order.json"
        self.median.write_text(json.dumps({"apps": {"wger": {"stories": ["s1", "s3", "s5"]}}}))
        self.plan = self.root / "analysis.json"
        self.plan.write_text(json.dumps({"seeds": [100], "resamples": 500, "bootstrap_seed": 1}))

    def tearDown(self):
        self.tmp.cleanup()

    def run_agg(self):
        full = {sid: 1.0 for sid in STORIES}
        none = {sid: 0.0 for sid in STORIES}
        make_condition(self.runs, "wger", "d", "c1", {**none, "s1": 1.0, "s2": 1.0, "s5": 1.0})
        make_condition(self.runs, "wger", "d", "c2", {**none, "s1": 1.0, "s2": 1.0, "s3": 1.0, "s4": 1.0})
        make_condition(self.runs, "wger", "d", "c3", full)
        with mock.patch.object(agg, "SETS", self.sets), mock.patch.object(agg, "MEDIAN", self.median):
            return agg.aggregate("wger", self.runs, "d", self.requests, None, self.plan)

    def test_rates_bound_split_and_same_draws(self):
        out = self.run_agg()
        c = out["conditions"]
        self.assertAlmostEqual(c["c1"]["success"]["mean"], 3 / 8)  # a story is done in its one run or not
        self.assertAlmostEqual(c["c2"]["success"]["mean"], 4 / 8)
        self.assertAlmostEqual(c["c3"]["success"]["mean"], 1.0)
        self.assertAlmostEqual(c["c1"]["on_supported"]["mean"], 1.0)
        self.assertAlmostEqual(c["c1"]["on_unsupported"]["mean"], 1 / 6)
        self.assertEqual({v["rate"] for v in c["c1"]["per_story"].values()}, {0.0, 1.0})
        self.assertEqual(out["bound"], {"api": 2, "same": 4, "random": 6})
        self.assertEqual(c["c3"]["received"]["stories"], 3)
        self.assertEqual(out["stories"], 8)
        d = out["differences"]["c3-c1"]
        self.assertAlmostEqual(d["mean"], 1.0 - 3 / 8)
        lo, hi = d["interval"]
        self.assertLessEqual(lo, d["mean"] + 1e-9)
        self.assertGreaterEqual(hi, d["mean"] - 1e-9)
        # deterministic: the same draws every time
        stories = {sid: {"sid": sid, "fid": f, "class": "S",
                         "rate": {c: out["conditions"][c]["per_story"][sid]["rate"] for c in agg.CONDS},
                         "code_rate": {c: 0.0 for c in agg.CONDS}} for sid, (_, f) in STORIES.items()}
        sets = {k: set(v) for k, v in json.loads(self.sets.read_text())["apps"]["wger"]["sets"].items()}
        again = agg.bootstrap(json.loads(self.plan.read_text()), stories, sets, {"s1", "s3", "s5"}, "wger")
        self.assertEqual(again["differences"], out["differences"])
        self.assertTrue((self.runs / "wger-c1-d" / "summary.json").exists())

    def test_missing_or_pending_grade_stops(self):
        make_condition(self.runs, "wger", "d", "c1", {sid: 1.0 for sid in STORIES})
        make_condition(self.runs, "wger", "d", "c2", {sid: 1.0 for sid in STORIES})
        d = make_condition(self.runs, "wger", "d", "c3", {sid: 1.0 for sid in STORIES})
        rows = [json.loads(x) for x in (d / "grades.jsonl").read_text().splitlines()]
        rows[0]["decided_by"] = "pending"
        rows.pop()
        (d / "grades.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        with mock.patch.object(agg, "SETS", self.sets), mock.patch.object(agg, "MEDIAN", self.median):
            with self.assertRaises(SystemExit) as e:
                agg.aggregate("wger", self.runs, "d", self.requests, None, self.plan)
        self.assertIn("waits for", str(e.exception))
        self.assertIn("0 grades", str(e.exception))

    def test_a_grade_of_another_seed_stops(self):
        make_condition(self.runs, "wger", "d", "c1", {sid: 1.0 for sid in STORIES})
        make_condition(self.runs, "wger", "d", "c2", {sid: 1.0 for sid in STORIES})
        make_condition(self.runs, "wger", "d", "c3", {sid: 1.0 for sid in STORIES}, seeds=(100, 101))
        with mock.patch.object(agg, "SETS", self.sets), mock.patch.object(agg, "MEDIAN", self.median):
            with self.assertRaises(SystemExit) as e:
                agg.aggregate("wger", self.runs, "d", self.requests, None, self.plan)
        self.assertIn("seeds [101] are not the plan's [100]", str(e.exception))

    def test_results_and_figure_data_on_a_temporary_path(self):
        out = self.run_agg()
        self.assertIn("| wger |", agg.results_text([out]))
        for app in ("immich", "listenbrainz"):  # the figure needs the three apps; copy this one's file
            (self.runs / f"{app}-all-d").mkdir()
            (self.runs / f"{app}-all-d" / "aggregate.json").write_text(
                (self.runs / "wger-all-d" / "aggregate.json").read_text())
        target = self.root / "story_success.json"
        data = figure_data.build(self.runs, "d")
        target.write_text(json.dumps(data))
        self.assertTrue(data["measured"])
        w = next(a for a in data["apps"] if a["key"] == "wger")
        self.assertEqual(w["bound"], {"api": 2, "same": 4, "random": 6})
        self.assertEqual(set(w["interval"]), {"api", "same", "random"})
        self.assertEqual(len(data["aggregate_sha256"]), 3)


class Preregistration(unittest.TestCase):
    def test_check_refuses_a_changed_or_added_file_and_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            outdir = Path(tmp) / "out"
            for app in prereg.APPS:
                for rel in ("facts/table.json", "requests/request_set.jsonl", "standin/values.json"):
                    p = outdir / app / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text("{}")
                for c in prereg.CONDS:
                    for rel in ("frozen/app.json", "start/db.json", "checks.jsonl", "outside_expected.jsonl"):
                        p = outdir / app / c / rel
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.write_text("{}")
            manifest = Path(tmp) / "prereg.json"
            with mock.patch.object(prereg, "MANIFEST", manifest), mock.patch.object(prereg, "dirty_repo_files", lambda g: []):
                self.assertIn("nothing is pre-registered", prereg.problems(outdir, False)[0])
                groups = prereg.collect(outdir)
                self.assertFalse([n for n, g in groups.items() if "pending" in g])
                manifest.write_text(json.dumps({"code_commit": "x", "calls": prereg.call_constants(), "groups": groups}))
                self.assertEqual(prereg.problems(outdir, False), [])
                (outdir / "wger" / "facts" / "table.json").write_text('{"a": 1}')
                self.assertTrue(any("differs" in b for b in prereg.problems(outdir, False)))
                (outdir / "wger" / "facts" / "table.json").write_text("{}")
                (outdir / "wger" / "c1" / "checks.jsonl").unlink()
                self.assertTrue(any("is gone" in b for b in prereg.problems(outdir, False)))
                (outdir / "wger" / "c1" / "checks.jsonl").write_text("{}")
                (outdir / "wger" / "standin" / "late.json").write_text("{}")
                self.assertTrue(any("added after" in b for b in prereg.problems(outdir, False)))
                (outdir / "wger" / "standin" / "late.json").unlink()
                with self.assertRaises(SystemExit):  # the driver's check, with the manifest pending
                    pend = {**json.loads(manifest.read_text())}
                    pend["groups"]["standin_values"] = {"root": "out", "patterns": [], "pending": "x", "files": {}}
                    manifest.write_text(json.dumps(pend))
                    prereg.check_before_measured_phase(outdir)

    def test_calls_have_model_and_effort_in_code(self):
        c = prereg.call_constants()
        self.assertTrue(all(v["model"] == "claude-opus-5-5" and v["effort"] in ("high", "xhigh") for v in c.values()))


class Sets(unittest.TestCase):
    def test_committed_sets_match_counts(self):
        import story_sets
        got = json.loads(story_sets.OUT.read_text())
        for app, v in got["apps"].items():
            self.assertEqual({k: len(s) for k, s in v["sets"].items()}, v["count"])


if __name__ == "__main__":
    unittest.main()
