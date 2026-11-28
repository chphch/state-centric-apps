"""Tests of the outside-service stand-in (../harness/standin.py) and the client bodies call it through
(../../shared/exoapp/outside.py), with its server in a thread on this machine: no Docker, no app.

    python3 -I -m unittest discover -s experiments/story_success/tests -p 'test_standin.py' -v   (from the repo root)

What they check: a call gets the value fixed for its run's request, the most specific one when several match, and the
operation's default otherwise; every call is recorded in its run's standin.jsonl with the run; a call with no
registered run is refused and kept apart; a call the vocabulary does not have is refused by the client and by the
stand-in; without the stand-in's address the client fails closed; and what the stand-in records is what the grader
matches (story_grade.outside_verdict).
"""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "harness"), str(HERE / "scripts"), str(HERE.parent / "shared")]
import standin  # noqa: E402
import story_grade as sg  # noqa: E402
from exoapp import outside as OX  # noqa: E402

VALUES = {"app": "listenbrainz", "requests": {
    "U1-259": {"kind": "standin", "calls": [
        {"service": "spotify", "op": "search_tracks", "match": {"artist": "Johnny Cash", "title": "Hurt"},
         "returns": {"tracks": [{"track": "Johnny Cash – Hurt", "album": "American IV", "id": "sp1", "url": "u"}]}},
        {"service": "spotify", "op": "search_tracks",
         "match": {"artist": "Johnny Cash", "title": "Hurt", "album": "American IV: The Man Comes Around"},
         "returns": {"tracks": [{"track": "Johnny Cash – Hurt", "album": "American IV: The Man Comes Around",
                                 "id": "sp2", "url": "u2"}]}}]}}}


class StandIn(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        (self.out / "listenbrainz" / "standin").mkdir(parents=True)
        (self.out / "listenbrainz" / "standin" / "values.json").write_text(json.dumps(VALUES))
        (self.out / "standin-state" / "leases").mkdir(parents=True)
        self.run_dir = self.out / "runs" / "t" / "listenbrainz" / "c3" / "U1-259" / "seed100"
        self.run_dir.mkdir(parents=True)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.server = threading.Thread(target=standin.serve, args=(self.out, self.port), daemon=True)
        self.server.start()
        self.url = f"http://127.0.0.1:{self.port}"
        for _ in range(100):
            if standin.healthy(self.url, timeout=0.2):
                break
        self.key = "ab" * 16
        (self.out / "standin-state" / "leases" / f"{self.key}.json").write_text(json.dumps(
            {"key": self.key, "app": "listenbrainz", "cond": "c3", "cid": "U1-259", "seed": 100,
             "run_dir": str(self.run_dir)}))
        self.env = mock.patch.dict(os.environ, {OX.URL_ENV: self.url, OX.RUN_ENV: self.key})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def records(self):
        return [json.loads(x) for x in (self.run_dir / "standin.jsonl").read_text().splitlines() if x.strip()]

    def test_values_default_record_and_grade(self):
        # the most specific fixed value answers; a call nothing fixes gets the operation's default
        got = OX.call("spotify", "search_tracks", artist="Johnny Cash", title="Hurt",
                      album="American IV: The Man Comes Around")
        self.assertEqual(got["tracks"][0]["id"], "sp2")
        self.assertEqual(OX.call("spotify", "search_tracks", artist="johnny cash", title="HURT")["tracks"][0]["id"],
                         "sp1")
        self.assertEqual(OX.call("spotify", "create_playlist", account="mira.kowalczyk", name="Halloween Party 2026",
                                 public=True, tracks=["Michael Jackson – Thriller"])["url"], None)
        self.assertEqual(OX.call("musicbrainz", "lookup_recording", artist="Starship"), {"recordings": []})
        rows = self.records()
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["_run"], {"app": "listenbrainz", "cond": "c3", "cid": "U1-259", "seed": 100})
        self.assertEqual([r["_answer"]["by"] for r in rows], ["request", "request", "default", "default"])
        # what was recorded is what the grader matches
        row = {"cid": "U1-259", "receipts": [{"service": "spotify", "op": "create_playlist", "public": True,
                                              "name": "halloween party 2026", "tracks": ["Michael Jackson - Thriller"]}]}
        self.assertEqual(sg.outside_verdict(row, rows)[0], [])
        self.assertTrue(sg.outside_verdict({**row, "receipts": [{**row["receipts"][0], "public": False}]}, rows)[0])

    def test_refusals_and_failing_closed(self):
        with mock.patch.dict(os.environ, {OX.RUN_ENV: "cd" * 16}):
            with self.assertRaises(OX.Unavailable):
                OX.call("spotify", "list_playlists", account="x")
        self.assertTrue((self.out / "standin-state" / "unattributed.jsonl").exists())
        self.assertFalse((self.run_dir / "standin.jsonl").exists())
        with self.assertRaises(OX.BadCall):
            OX.call("spotify", "delete_everything")
        with self.assertRaises(OX.BadCall):
            OX.call("spotify", "list_playlists", password="x")
        code, body = standin.Stand(self.out).call(self.key, {"service": "spotify", "op": "nope", "fields": {}})
        self.assertEqual(code, 400)
        self.assertEqual(self.records()[-1]["_answer"]["by"], "refused")
        with mock.patch.dict(os.environ, {OX.URL_ENV: ""}):
            with self.assertRaises(OX.Unavailable):
                OX.call("email", "send", to="a@b.c", subject="s", text="t")

    def test_every_default_has_its_operations_shape(self):
        for service, ops in OX.CATALOG.items():
            for op, spec in ops.items():
                value = standin.default(service, op, {})
                keys = OX.answer_keys(service, op)
                self.assertTrue(keys, f"{service}.{op}")
                self.assertIsInstance(value, dict, f"{service}.{op}")
                self.assertLessEqual(set(value), keys, f"{service}.{op}: {value} against {spec['returns']}")


if __name__ == "__main__":
    unittest.main()
