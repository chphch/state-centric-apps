"""Tests of how scripts/outside.py turns a request's classification into the grader's expected row: which requests only
show a lookup (graded on the answer alone, with their own kind) and which keep receipts, the check of the values an
answer must show, and the row the grader reads. No model, no Docker.

    python3 -I -m unittest discover -s experiments/story_success/tests -p 'test_outside.py' -v   (from the repo root)
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "scripts"), str(HERE.parent / "shared")]
import outside  # noqa: E402
import story_grade as sg  # noqa: E402


def call(service, op, returns, **receives):
    return {"service": service, "op": op, "receives": receives, "returns": returns, "made_up": ""}


def ext(cid):
    return {"cid": cid, "cell": {"action": "external"}}


COVER = call("musicbrainz", "cover_colour",
             {"releases": [{"album": "Nick Drake – Bryter Layter", "release_mbid": "00000000-0000-0000-0000-00000000d401"},
                           {"album": "Joni Mitchell – Blue", "release_mbid": "00000000-0000-0000-0000-00000000d402"}]},
             colour="#D4A017")
APPLE_LIST = call("apple_music", "list_playlists", {"playlists": [{"name": "City Pop Essentials", "tracks": 40}]},
                  account="mira")
CREATE = call("spotify", "create_playlist", {"id": "sp1", "url": None}, name="Halloween", public=True)


class Rows(unittest.TestCase):
    def test_which_requests_only_show_a_lookup(self):
        look = {"kind": "standin", "calls": [COVER]}
        self.assertTrue(outside.shown_lookup(ext("a"), look))
        # a read of the person's own data that only the service keeps, and a call that makes the service do something,
        # keep their receipts; so does a request that also asks or changes something in the app
        self.assertFalse(outside.shown_lookup(ext("b"), {"kind": "standin", "calls": [APPLE_LIST]}))
        self.assertFalse(outside.shown_lookup(ext("c"), {"kind": "standin", "calls": [COVER, CREATE]}))
        self.assertFalse(outside.shown_lookup({"cid": "d", "cell": {"action": "ask"}}, look))
        self.assertFalse(outside.shown_lookup(ext("e"), {"kind": "initial_state", "calls": [COVER]}))
        self.assertFalse(outside.shown_lookup(ext("f"), {"kind": "standin", "calls": []}))

    def test_receipts_stay_for_the_other_external_requests(self):
        row = outside.expected_row(ext("b"), {"kind": "standin", "calls": [APPLE_LIST]})
        self.assertEqual([x["op"] for x in row["receipts"]], ["list_playlists"])
        row = outside.expected_row(ext("c"), {"kind": "standin", "calls": [COVER, CREATE]})
        self.assertEqual([x["op"] for x in row["receipts"]], ["cover_colour", "create_playlist"])

    def test_shown_values_come_from_the_result(self):
        c = {"kind": "standin", "calls": [COVER]}
        self.assertEqual(outside.shown_problems(["Nick Drake – Bryter Layter", "Joni Mitchell – Blue"], c), [])
        self.assertTrue(outside.shown_problems(["Nick Drake – Bryter Layter", "Led Zeppelin – IV"], c))  # not in it
        self.assertTrue(outside.shown_problems(["Nick Drake", "Nick Drake – Bryter Layter"], c))  # one inside another
        self.assertTrue(outside.shown_problems([], c))

    def test_the_row_is_graded_on_the_answer_alone(self):
        c = {"kind": "standin", "calls": [COVER]}
        shown = ["Nick Drake – Bryter Layter", "Joni Mitchell – Blue"]
        row = outside.shown_row(ext("a"), c, shown)
        self.assertEqual((row["kind"], row["answer"]["type"], row["answer"]["value"]), ("lookup_shown", "options", shown))
        self.assertNotIn("receipts", row)
        request = {**ext("a"), "answer": None}
        self.assertEqual(sg.answer_graded(request, row), row["answer"])
        self.assertEqual(sg.with_answers({"a": request}, {"a": row})["a"]["answer"], row["answer"])
        self.assertIsNone(sg.answer_graded(request, {"cid": "a", "receipts": []}))

    def test_a_read_the_conditions_app_keeps_asks_no_receipt(self):
        keeps = frozenset({("apple_music", "list_playlists"), ("apple_music", "get_playlist_tracks")})
        listing = {"kind": "standin", "calls": [APPLE_LIST]}
        # done only outside the app: where the app keeps the playlists, it only shows a lookup
        self.assertFalse(outside.shown_lookup(ext("a"), listing))
        self.assertTrue(outside.shown_lookup(ext("a"), listing, keeps))
        # a change that reads them: no receipt there, graded on the app's state
        change = {"cid": "b", "cell": {"action": "change_one"}}
        row = outside.expected_row(change, listing, keeps)
        self.assertEqual((row.get("none"), row["reason"]), (True, outside.KEPT_REASON))
        self.assertEqual(outside.expected_row(change, listing)["receipts"][0]["op"], "list_playlists")
        # a call that makes the service do something is a receipt wherever the reads are kept
        both = {"kind": "standin", "calls": [APPLE_LIST, CREATE]}
        self.assertEqual([x["op"] for x in outside.expected_row(change, both, keeps)["receipts"]], ["create_playlist"])

    def test_the_kept_reads_file(self):
        self.assertEqual(outside.kept("listenbrainz", "c3"),
                         frozenset((s, op) for s in ("spotify", "apple_music", "soundcloud")
                                   for op in ("list_playlists", "get_playlist_tracks")))
        self.assertEqual(outside.kept("listenbrainz", "c2"), frozenset())
        self.assertEqual(outside.kept("wger", "c3"), frozenset())


if __name__ == "__main__":
    unittest.main()
