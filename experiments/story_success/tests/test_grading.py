"""Tests of experiment 1's grading, causes, aggregation, figure data and pre-registration on fabricated run records
and end states (no agent, no PostgreSQL, no model: the answer-reading and cause calls are replaced by canned answers).

    python3 -I -m unittest discover -s experiments/story_success/tests -v     (from the repo root)
"""
from __future__ import annotations

import gzip
import shutil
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
THREE = ["immich", "listenbrainz", "wger"]  # the apps these tests make aggregates for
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


class ExtraTables(unittest.TestCase):
    """What the app keeps outside its database (condition 1 of ListenBrainz: Redis's playing now) is built as a table
    from end/extra.json, so the checks read it and its rows are compared as a changed table's are."""
    PN = {"columns": [["user_id", "bigint"], ["user_name", "text"], ["track_metadata", "jsonb"],
                      ["expires_at", "timestamp(0) with time zone"]], "key": ["user_id"]}
    FOOL = {"user_id": 1, "user_name": "mira", "track_metadata": {"artist_name": "Adrianne Lenker", "track_name": "Fool"},
            "expires_at": "2026-10-19T16:34:00+00:00"}
    PLAYING = req("p1", "s9", "f9", "S", "change_one",
                  checks=[{"question": "Is Fool playing now?", "type": "yes_no", "before": "no", "after": "yes"}])
    SQL = ("SELECT CASE WHEN EXISTS (SELECT 1 FROM playing_now WHERE user_id = 1 AND expires_at > "
           "'2026-10-19T16:30:00+00:00') THEN 'yes' ELSE 'no' END")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "start.json").write_text(json.dumps(START))
        self.reader = endstate.JsonScratch(self.root / "start.json")

    def tearDown(self):
        self.tmp.cleanup()

    def run_with(self, seed, start, end):
        write_run(self.root / "runs", "p1", seed, answer="done")
        d = self.root / "runs" / "p1" / f"seed{seed}"
        (d / "end" / "extra.json").write_text(json.dumps({"tables": {"playing_now": {**self.PN, "start": start,
                                                                                         "end": end}}}))
        return d

    def test_built_compared_and_read_by_the_checks(self):
        same = self.run_with(100, [self.FOOL], [self.FOOL])
        got = self.reader.evaluate(same / "end", [self.SQL])
        self.assertEqual((got["rows"], got["diff"]), ([[["yes"]]], {}))
        nothing = self.run_with(101, [], [])
        self.assertEqual(self.reader.evaluate(nothing / "end", [self.SQL])["rows"], [[["no"]]])
        set_now = self.run_with(102, [], [self.FOOL])
        got = self.reader.evaluate(set_now / "end", [self.SQL])
        self.assertEqual(got["rows"], [[["yes"]]])
        self.assertEqual(got["cells"]["playing_now"]["added"], ["[1]"])
        allowed = {"cid": "p1", "sql": [self.SQL], "touched": ["playing_now"]}
        self.assertEqual(sg.grade_run(set_now / "run.json", self.PLAYING, allowed, None, self.reader, set())["verdict"],
                         "correct")
        elsewhere = {"cid": "p1", "sql": [self.SQL], "touched": []}
        r = sg.grade_run(set_now / "run.json", self.PLAYING, elsewhere, None, self.reader, set())
        self.assertIn("leaves alone: playing_now", r["reason"])

    def test_condition_one_rows_from_redis(self):
        sys.path.insert(0, str(HERE / "harness"))
        import pools  # noqa: PLC0415
        lb = pools.ListenBrainzPool
        self.assertEqual([lb.pn_seconds(m) for m in (
            {"additional_info": {"duration": 240}}, {"additional_info": {"duration": "200"}},
            {"additional_info": {"duration": 0, "duration_ms": 90000}}, {"additional_info": {"duration_ms": 90500}},
            {"additional_info": {"duration": True}}, {"additional_info": {"duration": "3.5"}}, {})],
            [240, 200, 600, 90, 600, 600, 600])
        now = pools.dt.datetime.fromisoformat("2026-10-19T09:30:00-07:00")
        wrote = {"user_id": 1, "user_name": "mira", "track_metadata": self.FOOL["track_metadata"], "left": 240}
        inst = {"playing_now": [wrote]}
        kept = json.dumps({k: wrote[k] for k in ("user_id", "user_name", "track_metadata")})
        start, end = lb.pn_rows(inst, now, [("listenbrainz:pn.1", kept, 21_000_000)])
        self.assertEqual(start, end)
        self.assertEqual(start[0]["expires_at"], "2026-10-19T16:34:00+00:00")
        other = json.dumps({"user_id": 1, "user_name": "mira",
                            "track_metadata": {"artist_name": "Weyes Blood", "track_name": "Andromeda",
                                               "additional_info": {"duration_ms": 290000}}})
        _, end = lb.pn_rows(inst, now, [("listenbrainz:pn.1", other, 289_000), ("listenbrainz:pn.2", "x", -1)])
        self.assertEqual([(r["user_id"], r["expires_at"]) for r in end], [(1, "2026-10-19T16:34:50+00:00")])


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


class AggregationSetup(unittest.TestCase):
    """A fake app's request set, sets, median order and plan, and run_agg."""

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


class Aggregation(AggregationSetup):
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

    def test_subsets_leave_their_requests_stories_out(self):
        plan = json.loads(self.plan.read_text())
        plan["subsets"] = {
            "without_developer_seen": {"apps": {"immich": {"requests": ["U1-001"]}}},  # another app: no analysis
            "without_load_mismatch": {"apps": {"wger": {
                "c12": {"facts_left": {"facts": ["F1"], "requests": ["U1-001"]},
                        "found_writing_checks": {"facts": ["F2"], "requests": ["U1-005", "U1-099"]}},
                "c3": {"facts_left": {"facts": [], "requests": []},
                       "found_writing_checks": {"facts": ["F2"], "requests": ["U1-005"]}}}}}}
        self.plan.write_text(json.dumps(plan))
        out = self.run_agg()
        self.assertEqual(set(out["analyses"]), {"without_load_mismatch"})
        a = out["analyses"]["without_load_mismatch"]
        # U1-001 (s1) and U1-005 (s5) out; U1-099 is an excluded request, so no story of the set
        self.assertEqual((a["requests_listed"], a["requests_listed_in_the_set"], a["stories_left_out"], a["stories"]),
                         (3, 2, 2, 6))
        self.assertAlmostEqual(a["conditions"]["c1"]["success"]["mean"], 1 / 6)  # s2 of s2,s3,s4,s6,s7,s8
        self.assertAlmostEqual(a["conditions"]["c2"]["success"]["mean"], 3 / 6)
        self.assertAlmostEqual(a["differences"]["c2-c1"]["mean"], 2 / 6)
        self.assertAlmostEqual(out["conditions"]["c1"]["success"]["mean"], 3 / 8)  # the full set unchanged
        self.assertIn("without the requests that rely on a load mismatch", agg.results_text([out]))

    def test_a_subset_not_recorded_or_naming_an_unknown_request_stops(self):
        for entry, said in (("not recorded yet: x", "not recorded yet"), ({"requests": ["U1-777"]}, "U1-777")):
            plan = json.loads(self.plan.read_text())
            plan["subsets"] = {"s": {"apps": {"wger": entry}}}
            self.plan.write_text(json.dumps(plan))
            with self.assertRaises(SystemExit) as e:
                self.run_agg()
            self.assertIn(said, str(e.exception))
            shutil.rmtree(self.runs)
            self.runs.mkdir()

    def test_provisional_keeps_the_stories_graded_everywhere(self):
        make_condition(self.runs, "wger", "d", "c1", {sid: 1.0 for sid in STORIES})
        make_condition(self.runs, "wger", "d", "c2", {sid: 0.0 for sid in STORIES})
        d = make_condition(self.runs, "wger", "d", "c3", {sid: 1.0 for sid in STORIES})
        rows = [json.loads(x) for x in (d / "grades.jsonl").read_text().splitlines()]
        rows = [r for r in rows if r["sid"] != "s8"]  # s8 not graded in c3 yet
        rows[0]["decided_by"] = "pending"  # s1 waits in c3
        (d / "grades.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        plan = json.loads(self.plan.read_text())
        plan["subsets"] = {"s": {"apps": {"wger": "not recorded yet: x"}}}
        self.plan.write_text(json.dumps(plan))
        with mock.patch.object(agg, "SETS", self.sets), mock.patch.object(agg, "MEDIAN", self.median):
            out = agg.aggregate("wger", self.runs, "d", self.requests, None, self.plan, provisional=True)
        self.assertTrue(out["provisional"])
        self.assertEqual((out["stories"], out["not_yet"]["stories"]), (6, 2))
        self.assertEqual(out["left_out"]["stories"], 2)  # the trajectory's 10 less the set's 8, not the stories kept
        self.assertEqual(out["analyses"]["s"], {"pending": "not recorded yet: x"})
        self.assertAlmostEqual(out["conditions"]["c1"]["success"]["mean"], 1.0)
        self.assertEqual(sum(out["conditions"]["c3"]["verdicts"].values()), 6)  # counts over the stories kept
        self.assertIn("Provisional", agg.results_text([out], provisional=True))
        target = self.root / "results.md"
        target.write_text("# r\n\n" + agg.BEGIN + "\nfinal\n" + agg.END + "\n")
        agg.write_results([out], target, provisional=True)
        text = target.read_text()
        self.assertIn("final", text)
        self.assertIn(agg.PBEGIN, text)
        for app in ("immich", "listenbrainz"):
            (self.runs / f"{app}-all-d").mkdir()
            (self.runs / f"{app}-all-d" / "aggregate.json").write_text(
                (self.runs / "wger-all-d" / "aggregate.json").read_text())
        with self.assertRaises(SystemExit):  # the figure is never drawn from a provisional file
            figure_data.build(self.runs, "d", self.plan, only=THREE)

    def test_results_and_figure_data_on_a_temporary_path(self):
        out = self.run_agg()
        self.assertIn("| wger |", agg.results_text([out]))
        for app in ("immich", "listenbrainz"):  # the figure needs the three apps; copy this one's file
            (self.runs / f"{app}-all-d").mkdir()
            (self.runs / f"{app}-all-d" / "aggregate.json").write_text(
                (self.runs / "wger-all-d" / "aggregate.json").read_text())
        target = self.root / "story_success.json"
        data = figure_data.build(self.runs, "d", self.plan, only=THREE)
        target.write_text(json.dumps(data))
        self.assertTrue(data["measured"])
        w = next(a for a in data["apps"] if a["key"] == "wger")
        self.assertEqual(w["bound"], {"api": 2, "same": 4, "random": 6})
        self.assertEqual(set(w["interval"]), {"api", "same", "random"})
        self.assertEqual(len(data["aggregate_sha256"]), 3)


def driver_order(app: str, cids, k: int) -> list[str]:
    """The rule written out again, apart from the code: sha256 of "2026|<app>|<cid>|100", the first k."""
    import hashlib  # noqa: PLC0415
    return sorted(cids, key=lambda c: hashlib.sha256(f"2026|{app}|{c}|100".encode()).hexdigest())[:k]


class StoryLimit(AggregationSetup):
    """The plan's story_limit: each app's first k requests in the driver's order."""
    RULE = {"k": 5, "order_seed": 2026, "seed": 100, "driver_tag": "dtag"}

    def setUp(self):
        super().setUp()
        plan = json.loads(self.plan.read_text())
        plan["story_limit"] = self.RULE
        self.plan.write_text(json.dumps(plan))
        self.chosen = driver_order("wger", [cid for cid, _ in STORIES.values()], 5)

    def test_selection_is_the_drivers_order(self):
        rows = [json.loads(x) for x in self.requests.read_text().splitlines()]
        self.assertEqual(agg.selection("wger", rows, self.RULE), self.chosen)
        self.assertIsNone(agg.selection("wger", rows, None))
        sys.path.insert(0, str(HERE / "harness"))
        import driver  # noqa: PLC0415
        units = driver.order({"wger": [cid for cid, _ in STORIES.values()], "immich": ["U1-001", "U1-002"]},
                             ["c1", "c2", "c3"], [100], 2026)
        ranked = list(dict.fromkeys(u.cid for u in units if u.app == "wger"))  # as driver.story_limit ranks them
        self.assertEqual(ranked[:5], self.chosen)
        twice = rows[:2] + [{**rows[1], "cid": "U1-777"}]  # two requests of one story
        with self.assertRaises(SystemExit):
            agg.selection("wger", twice, self.RULE)
        # fewer requests than k (as Tasks.org, Zotero and Joplin have): k does not bind, all of them in that order
        self.assertEqual(agg.selection("wger", rows, {**self.RULE, "k": len(ranked) + 1}), ranked)

    def test_numbers_over_the_first_k_and_the_grades_outside_unread(self):
        out = self.run_agg()  # every planned request is graded; the three outside are not read
        sids = {sid for sid, (cid, _) in STORIES.items() if cid in self.chosen}
        self.assertEqual(out["stories"], 5)
        self.assertEqual(set(out["conditions"]["c1"]["per_story"]), sids)
        self.assertFalse(out["all_stories"])
        self.assertEqual((out["selection"]["cids"], out["selection"]["planned"]), (self.chosen, 8))
        self.assertFalse(out["selection"]["driver_check"]["checked"])
        self.assertEqual(out["left_out"]["outside_story_limit"], 3)
        self.assertEqual(out["left_out"]["stories"], 2)  # the trajectory's 10 less the plan's 8, as before
        sets = {"api": {"s1", "s2"}, "same": {"s1", "s2", "s3", "s4"}, "random": {f"s{i}" for i in range(1, 7)}}
        self.assertEqual(out["bound"], {k: len(v & sids) for k, v in sets.items()})
        c1 = {"s1", "s2", "s5"}  # c1's done stories in run_agg
        self.assertAlmostEqual(out["conditions"]["c1"]["success"]["mean"], len(c1 & sids) / 5)
        self.assertEqual(sum(out["conditions"]["c1"]["verdicts"].values()), 5)
        self.assertEqual(json.loads((self.runs / "wger-c1-d" / "summary.json").read_text())["stories"], 5)
        self.assertIn("first k of the measured plan's requests", agg.results_text([out]))

    def test_all_stories_beside_it(self):
        self.run_agg()
        with mock.patch.object(agg, "SETS", self.sets), mock.patch.object(agg, "MEDIAN", self.median):
            every = agg.aggregate("wger", self.runs, "d", self.requests, None, self.plan, all_stories=True)
        self.assertEqual((every["stories"], every["all_stories"], every["selection"]), (8, True, None))
        self.assertTrue((self.runs / "wger-every-d" / "aggregate.json").exists())
        self.assertTrue((self.runs / "wger-c1-d" / "summary.every.json").exists())
        self.assertEqual(json.loads((self.runs / "wger-c1-d" / "summary.json").read_text())["stories"], 5)
        self.assertEqual(json.loads((self.runs / "wger-all-d" / "aggregate.json").read_text())["stories"], 5)
        rule = self.RULE
        self.assertTrue(agg.same_stories(every, rule, True))
        self.assertFalse(agg.same_stories(every, rule, False))
        self.assertFalse(agg.same_stories({"stories": 8}, rule, True))  # made before the story_limit: neither
        target = self.root / "results.md"
        target.write_text("# r\n\n" + agg.BEGIN + "\nfinal\n" + agg.END + "\n")
        agg.write_results([every], target, all_stories=True)
        text = target.read_text()
        self.assertIn(agg.markers(all_stories=True)[0], text)
        self.assertIn("final", text)
        self.assertIn("every story of each app's measured plan", text)
        for app in ("immich", "listenbrainz"):  # the figure refuses an every-story aggregate
            (self.runs / f"{app}-all-d").mkdir()
            (self.runs / f"{app}-all-d" / "aggregate.json").write_text(json.dumps(every))
        with self.assertRaises(SystemExit) as e:
            figure_data.build(self.runs, "d", self.plan, only=THREE)
        self.assertIn("story_limit", str(e.exception))
        for app in ("immich", "listenbrainz"):
            (self.runs / f"{app}-all-d" / "aggregate.json").write_text(
                (self.runs / "wger-all-d" / "aggregate.json").read_text())
        data = figure_data.build(self.runs, "d", self.plan, only=THREE)
        self.assertEqual({a["n"] for a in data["apps"]}, {5})
        self.assertEqual(data["story_limit"], self.RULE)

    def test_driver_files_checked(self):
        folder = self.runs / "dtag"
        folder.mkdir()
        (folder / "story_limit.wger.json").write_text(json.dumps({"app": "wger", "k": 5, "cids": self.chosen}))
        (folder / "story_limit.jsonl").write_text(
            json.dumps({"at": "t1", "app": "wger", "k": 0, "cids": []}) + "\n"
            + json.dumps({"at": "t2", "app": "wger", "k": 5, "cids": self.chosen}) + "\n"
            + json.dumps({"at": "t2", "app": "immich", "k": 5, "cids": ["U1-999"]}) + "\n")
        out = self.run_agg()
        self.assertTrue(out["selection"]["driver_check"]["checked"])
        self.assertEqual(len(out["selection"]["driver_check"]["entries"]), 2)
        for cids, said in ((self.chosen[::-1], "first difference at place 1"), (self.chosen[:4] + ["U1-008"], "only")):
            shutil.rmtree(self.runs)
            folder.mkdir(parents=True)
            (folder / "story_limit.wger.json").write_text(json.dumps({"app": "wger", "k": 5, "cids": cids}))
            with self.assertRaises(SystemExit) as e:
                self.run_agg()
            self.assertIn(said, str(e.exception))
        shutil.rmtree(self.runs)
        folder.mkdir(parents=True)
        (folder / "story_limit.wger.json").write_text(json.dumps({"app": "wger", "k": 7, "cids": self.chosen}))
        with self.assertRaises(SystemExit) as e:
            self.run_agg()
        self.assertIn("no entry with k 5", str(e.exception))

    def test_story_groups_counts_the_stories_outside(self):
        import story_groups  # noqa: PLC0415
        out = self.run_agg()
        here = self.root / "here"
        (here / "apps" / "wger").mkdir(parents=True)
        (here / "apps" / "wger" / "stories.jsonl").write_text(
            "".join(json.dumps({"sid": sid, "n": i}) + "\n" for i, sid in enumerate([*STORIES, "s99"])))
        o = self.root / "out" / "wger" / "requests"
        o.mkdir(parents=True)
        shutil.copy(self.requests, o / "request_set.jsonl")
        (o / "left_out.jsonl").write_text(json.dumps({"cid": "U1-099", "rule": "files only on the user's devices"})
                                          + "\n")
        with mock.patch.object(story_groups, "HERE", here), \
                mock.patch.dict("os.environ", {"STORY_SUCCESS_OUT": str(self.root / "out")}):
            counts = story_groups.left_out("wger", out)["by_reason"]
            self.assertEqual((counts["remain"], counts[story_groups.OUTSIDE_LIMIT]), (5, 3))
            self.assertEqual(story_groups.left_out("wger")["by_reason"]["remain"], 8)
            bad = {**out, "selection": {**out["selection"], "cids": self.chosen[::-1]}}
            with self.assertRaises(SystemExit):
                story_groups.left_out("wger", bad)


def drop_grade(folder: Path, cid: str) -> None:
    rows = [json.loads(x) for x in (folder / "grades.jsonl").read_text().splitlines()]
    (folder / "grades.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows if r["cid"] != cid))


def attempt(tag: Path, cond: str, cid: str, stamp: str, rc=None, agent=None) -> Path:
    d = tag / "wger" / cond / ".failed" / cid / f"seed100.{stamp}"
    d.mkdir(parents=True)
    if rc is not None:
        (d / "harness.json").write_text(json.dumps({"worker_rc": rc, "times": {"agent": agent}}))
    return d


class RunLimit(AggregationSetup):
    """A selected run with no grade whose every attempt ended at the run limit is a failure of its condition."""

    def setUp(self):
        super().setUp()
        plan = json.loads(self.plan.read_text())
        plan["story_limit"] = StoryLimit.RULE
        self.plan.write_text(json.dumps(plan))
        self.chosen = driver_order("wger", [cid for cid, _ in STORIES.values()], 5)
        self.cid = self.chosen[0]
        self.sid = next(sid for sid, (cid, _) in STORIES.items() if cid == self.cid)
        self.tag = self.runs / "dtag"

    def agg(self, provisional=False, stopped=None):
        full = {sid: 1.0 for sid in STORIES}
        for c in ("c1", "c2", "c3"):
            if not (self.runs / f"wger-{c}-d").exists():
                make_condition(self.runs, "wger", "d", c, full)
        drop_grade(self.runs / "wger-c2-d", self.cid)
        with mock.patch.object(agg, "SETS", self.sets), mock.patch.object(agg, "MEDIAN", self.median):
            return agg.aggregate("wger", self.runs, "d", self.requests, None, self.plan, provisional=provisional,
                                 stopped_path=stopped)

    def test_the_limit_matches_the_runners(self):
        import re  # noqa: PLC0415
        for f in ("state_runner.py", "api_runner.py"):
            m = re.search(r"^RUN_TIMEOUT = (\d+) \* (\d+)", (HERE / "harness" / f).read_text(), re.M)
            self.assertEqual(int(m.group(1)) * int(m.group(2)), agg.RUN_TIMEOUT, f)
        self.assertIn("return 124", (HERE / "harness" / "sandbox.py").read_text())

    def test_timeouts_fail_and_stops_do_not_count(self):
        attempt(self.tag, "c2", self.cid, "a", 137, 3600)  # a driver stop, named in --stopped
        attempt(self.tag, "c2", self.cid, "b", 124, 14401.5)
        stopped = self.root / "stopped.txt"
        stopped.write_text(f"wger/c2/.failed/{self.cid}/seed100.a\n")
        out = self.agg(stopped=stopped)
        self.assertEqual(out["timeouts"], {"c2": [self.cid]})
        self.assertEqual(out["stories"], 5)
        self.assertEqual(out["conditions"]["c2"]["per_story"][self.sid]["rate"], 0.0)
        self.assertAlmostEqual(out["conditions"]["c2"]["success"]["mean"], 4 / 5)
        self.assertAlmostEqual(out["conditions"]["c1"]["success"]["mean"], 1.0)  # other conditions untouched
        self.assertEqual(out["conditions"]["c2"]["verdicts"].get("timeout"), 1)

    def test_what_cannot_be_told_stops(self):
        for kind, made, said in (("stop not named", lambda: attempt(self.tag, "c2", self.cid, "a", 137, 3600),
                                  "worker_rc 137"),
                                 ("no harness.json", lambda: attempt(self.tag, "c2", self.cid, "a"),
                                  "no readable harness.json"),
                                 ("124 too early", lambda: attempt(self.tag, "c2", self.cid, "a", 124, 30),
                                  "worker_rc 124, agent 30"),
                                 ("no attempt", lambda: self.tag.mkdir(parents=True), "no failed attempt"),
                                 ("live folder", lambda: (self.tag / "wger" / "c2" / self.cid / "seed100").mkdir(
                                     parents=True), "run folder is there")):
            made()
            with self.assertRaises(SystemExit, msg=kind) as e:
                self.agg()
            self.assertIn(said, str(e.exception), kind)
            shutil.rmtree(self.runs)
            self.runs.mkdir()
        attempt(self.tag, "c2", self.cid, "a", 137, 3600)
        stopped = self.root / "stopped.txt"
        stopped.write_text(f"wger/c2/.failed/{self.cid}/seed100.a\n")
        with self.assertRaises(SystemExit) as e:
            self.agg(stopped=stopped)
        self.assertIn("every attempt was ended by a driver stop", str(e.exception))

    def test_provisional_and_without_the_tag_folder_as_before(self):
        attempt(self.tag, "c2", self.cid, "b", 124, 14401)
        out = self.agg(provisional=True)
        self.assertEqual((out["stories"], out["timeouts"]), (4, {}))
        shutil.rmtree(self.tag)
        with self.assertRaises(SystemExit) as e:
            self.agg()
        self.assertIn("0 grades", str(e.exception))

    def test_a_timeout_needs_no_cause_row(self):
        attempt(self.tag, "c2", self.cid, "b", 124, 14401)
        make_condition(self.runs, "wger", "d", "c1", {sid: 1.0 for sid in STORIES})
        d = make_condition(self.runs, "wger", "d", "c2", {sid: 1.0 for sid in STORIES})
        (d / "causes.jsonl").write_text("")
        out = self.agg()
        self.assertEqual(out["conditions"]["c2"]["causes"]["timeouts"], 1)
        self.assertEqual(out["conditions"]["c2"]["causes"]["failed_runs"], 0)


class Condition4(AggregationSetup):
    """Condition 4's aggregate beside experiment 1's (condition4_aggregate.py)."""

    def setUp(self):
        super().setUp()
        import condition4_aggregate as c4  # noqa: PLC0415
        self.c4 = c4
        plan = json.loads(self.plan.read_text())
        plan["story_limit"] = StoryLimit.RULE
        self.plan.write_text(json.dumps(plan))
        self.chosen = driver_order("wger", [cid for cid, _ in STORIES.values()], 5)
        self.sid = {cid: sid for sid, (cid, _) in STORIES.items()}

    def c4_folder(self, passed: set[str], rows: dict[str, dict]):
        """story_grade passes the stories in passed; condition4.jsonl has the given rows (cid -> fields), else a
        clean row, for every story."""
        d = make_condition(self.runs, "wger", "d", "c4", {sid: 1.0 if sid in passed else 0.0 for sid in STORIES})
        lines = []
        for sid, (cid, _) in STORIES.items():
            row = {"cid": cid, "seed": "seed100", "violations": {}, "view_errors": [], "app_writes": [],
                   "fails": False, **rows.get(cid, {})}
            row["fails"] = bool(row["violations"]) or bool(row["app_writes"])
            lines.append(json.dumps(row) + "\n")
        (d / "condition4.jsonl").write_text("".join(lines))
        return d

    def run_c4(self, **kw):
        return self.c4.aggregate("wger", self.runs, "d", self.requests, self.plan, **kw)

    def test_success_rule_breaks_and_the_base_draws(self):
        base_out = self.run_agg()
        base_path = self.runs / "wger-all-d" / "aggregate.json"
        before = base_path.read_bytes()
        a, b, c, d, e = self.chosen
        self.c4_folder({self.sid[x] for x in (a, b, c, d)}, {
            a: {"violations": {"sets.S1": ["7"]}},
            b: {"app_writes": ["sets.done_at: left out"], "violations": {"across.S2": ["1"]}},
            c: {"app_writes": ["the reference change fails on condition 2's app: boom"]},
            e: {"app_writes": None}})
        out = self.run_c4(base_path=base_path)
        self.assertEqual(base_path.read_bytes(), before)  # experiment 1's aggregate is not written again
        self.assertEqual((out["stories"], out["runs"]), (5, 5))
        self.assertAlmostEqual(out["success"]["mean"], 1 / 5)  # d only: a, b, c fail the added checks, e story_grade
        self.assertAlmostEqual(out["story_grade_only"]["mean"], 4 / 5)
        self.assertEqual(out["passed_story_grade_failed_condition4"], 3)
        rb = out["rule_breaks"]
        self.assertEqual((rb["broke"]["runs"], rb["violation"]["runs"], rb["app_writes"]["runs"]), (3, 2, 1))
        self.assertEqual((rb["reference_failed"], rb["not_compared"], rb["violation_and_app_writes"]), (1, 1, 1))
        self.assertAlmostEqual(rb["broke"]["share"]["mean"], 3 / 5)
        self.assertEqual(rb["by_constraint"], {"across.S2": 1, "sets.S1": 1})
        bc2 = base_out["conditions"]["c2"]["success"]
        self.assertEqual(out["base_success"]["c2"]["interval"], bc2["interval"])  # the same draws
        self.assertAlmostEqual(out["differences"]["c2-c4"]["mean"], bc2["mean"] - 1 / 5)
        self.assertIn("Condition 4", self.c4.results_text([out]))

    def test_a_missing_row_stops_or_waits_and_all_stories(self):
        self.c4_folder(set(STORIES), {})
        d = self.runs / "wger-c4-d"
        rows = [json.loads(x) for x in (d / "condition4.jsonl").read_text().splitlines()]
        (d / "condition4.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows
                                                    if r["cid"] != self.chosen[0]))
        with self.assertRaises(SystemExit) as e:
            self.run_c4()
        self.assertIn("0 condition-4 rows", str(e.exception))
        out = self.run_c4(provisional=True)
        self.assertEqual((out["stories"], out["not_yet"]["stories"]), (4, 1))
        (d / "condition4.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        every = self.run_c4(all_stories=True)
        self.assertEqual((every["stories"], every["all_stories"]), (8, True))
        self.assertTrue((d / "aggregate.every.json").exists())

    def test_a_timeout_fails_without_a_rule_break(self):
        self.c4_folder(set(STORIES), {})
        d = self.runs / "wger-c4-d"
        cid = self.chosen[1]
        drop_grade(d, cid)
        rows = [json.loads(x) for x in (d / "condition4.jsonl").read_text().splitlines()]
        (d / "condition4.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows if r["cid"] != cid))
        t = self.runs / "e4" / "wger" / "c4" / ".failed" / cid / "seed100.x"
        t.mkdir(parents=True)
        (t / "harness.json").write_text(json.dumps({"worker_rc": 124, "times": {"agent": 14400.2}}))
        out = self.run_c4()
        self.assertEqual(out["timeouts"], [cid])
        self.assertAlmostEqual(out["success"]["mean"], 4 / 5)
        self.assertEqual((out["rule_breaks"]["timeouts"], out["rule_breaks"]["broke"]["runs"]), (1, 0))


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
