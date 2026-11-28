"""Offline tests of ListenBrainz c3's server-side bodies (../server/): the calls they make to outside services in the
vocabulary of exoapp/outside.py, what they record in `sent` and write back, with no stand-in configured (as the step-3
deployment and step 4's copies run) and with a local stand-in that answers or refuses. No database: a fake answers the
bodies' reads.

    python3 -m unittest discover -s experiments/shared/app_builder/apps/listenbrainz/c3/tests
"""
from __future__ import annotations

import datetime as dt
import http.server
import json
import os
import sys
import threading
import unittest
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[4]
sys.path.insert(0, str(SHARED))
from exoapp import outside as O  # noqa: E402
from exoapp.server_worker import load_bodies  # noqa: E402

BODIES = load_bodies(HERE.parent / "server")
C = sys.modules["_common"]
C.jsonb = lambda value: value  # psycopg's Jsonb wrapper: the tests read the value itself
NOW = dt.datetime(2026, 11, 27, 12, 0, tzinfo=dt.timezone.utc)


class FakeDB:
    """Answers each read by the first table it names: {table: function(params) -> rows}."""

    def __init__(self, tables: dict[str, Any]):
        self.tables = tables

    def rel(self, name: str) -> str:
        return f"lb.{name}"

    def query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        if "exoapp.now()" in sql:
            return [{"now": NOW}]
        # the earliest name, and of names starting there the longest (lb.playlist_recording, not lb.playlist)
        first = min((sql.index(f"lb.{t}"), -len(t), t) for t in self.tables if f"lb.{t}" in sql)[2]
        return self.tables[first](params or [])


class StandIn(http.server.BaseHTTPRequestHandler):
    calls: list[dict[str, Any]] = []
    reply: dict[str, Any] = {}

    def do_POST(self) -> None:  # noqa: N802 - http.server's name
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        StandIn.calls.append(body)
        data = json.dumps(StandIn.reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: Any) -> None:
        pass


class Base(unittest.TestCase):
    server: http.server.HTTPServer

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), StandIn)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()

    def setUp(self) -> None:
        StandIn.calls, StandIn.reply = [], {}
        os.environ.pop(O.URL_ENV, None)

    def tearDown(self) -> None:
        os.environ.pop(O.URL_ENV, None)

    def stand_in(self, reply: dict[str, Any]) -> None:
        StandIn.reply = reply
        os.environ[O.URL_ENV] = f"http://127.0.0.1:{self.server.server_address[1]}"


REVIEW = {"id": 7, "user_id": 2, "entity_type": "recording", "entity_mbid": "rec-1", "entity_name": "Holocene",
          "review_text": "A quiet song that grows on every listen, with a long fade.", "rating": 4, "language": "en"}


def review_db(connected: bool = True) -> FakeDB:
    return FakeDB({"external_service_oauth": lambda p: [{"external_user_id": "cb-2"}] if connected else [],
                   "musicbrainz_recording": lambda p: [{"artist_credit_name": "Bon Iver", "name": "Holocene"}]
                   if p == ["rec-1"] else [],
                   "musicbrainz_release": lambda p: [{"artist_credit_name": "Bon Iver",
                                                      "release_group_name": "Bon Iver, Bon Iver"}]})


class PublishReview(Base):
    def test_without_stand_in_records_the_post(self) -> None:
        out = BODIES["publish_review"].run(dict(REVIEW), review_db())
        self.assertEqual(out["status"], "published")
        self.assertIsNone(out["critiquebrainz_review_id"])
        self.assertEqual(out["sent"], {"service": "critiquebrainz", "op": "post_review", "fields": {
            "entity_type": "recording", "entity": "Bon Iver – Holocene", "rating": 4, "text": REVIEW["review_text"]}})
        self.assertEqual(StandIn.calls, [])

    def test_with_stand_in_keeps_the_review_id(self) -> None:
        self.stand_in({"value": {"review_id": "r-9", "url": "https://critiquebrainz.org/review/r-9"}})
        out = BODIES["publish_review"].run({**REVIEW, "rating": None}, review_db())
        self.assertEqual(out["critiquebrainz_review_id"], "r-9")
        self.assertEqual(StandIn.calls[0]["op"], "post_review")
        self.assertNotIn("rating", StandIn.calls[0]["fields"])  # a field with no value is left out

    def test_an_album_is_a_release(self) -> None:
        self.stand_in({"value": {"review_id": "r-1", "url": "u"}})
        BODIES["publish_review"].run({**REVIEW, "entity_type": "release_group", "entity_mbid": "rg-1"}, review_db())
        self.assertEqual(StandIn.calls[0]["fields"]["entity_type"], "release")
        self.assertEqual(StandIn.calls[0]["fields"]["entity"], "Bon Iver – Bon Iver, Bon Iver")

    def test_a_refusal_fails_the_review_with_the_post(self) -> None:
        self.stand_in({"refused": True, "error": "rating out of range"})
        out = BODIES["publish_review"].run(dict(REVIEW), review_db())
        self.assertEqual(out["status"], "failed")
        self.assertIn("rating out of range", out["error"])
        self.assertEqual(out["sent"]["op"], "post_review")

    def test_an_unreachable_stand_in_is_left_to_the_worker(self) -> None:
        os.environ[O.URL_ENV] = "http://127.0.0.1:9"
        with self.assertRaises(O.Unavailable):
            BODIES["publish_review"].run(dict(REVIEW), review_db())


def playlist_db() -> FakeDB:
    names = {"rec-1": ("M83", "Midnight City"), "rec-2": ("MGMT", "Electric Feel")}
    return FakeDB({
        "playlist_recording": lambda p: [{"mbid": "rec-1"}, {"mbid": "rec-3"}, {"mbid": "rec-2"}],
        "playlist": lambda p: [{"name": "Summer Drive", "description": None}],
        "external_service_oauth": lambda p: [{"external_user_id": "sp-user"}],
        "streaming_track": lambda p: [{"track_id": f"t-{p[1]}", "url": "u", "track_name": "x",
                                       "artist_names": ["y"]}] if p[1] in names else [],
        "musicbrainz_recording": lambda p: [{"artist_credit_name": names[p[0]][0], "name": names[p[0]][1]}]})


class ExportPlaylist(Base):
    def test_with_stand_in(self) -> None:
        self.stand_in({"value": {"id": "pl-1", "url": "https://open.spotify.com/playlist/pl-1"}})
        out = BODIES["export_playlist"].run({"id": 3, "user_id": 2, "playlist_id": 5, "service": "spotify",
                                             "is_public": 1}, playlist_db())
        self.assertEqual(out["status"], "done")
        self.assertEqual(out["external_playlist_url"], "https://open.spotify.com/playlist/pl-1")
        self.assertEqual(StandIn.calls[0]["fields"], {"account": "sp-user", "name": "Summer Drive", "public": True,
                                                      "tracks": ["M83 – Midnight City", "MGMT – Electric Feel"]})


class ImportLastfm(Base):
    def test_loved_tracks_come_in_by_their_names(self) -> None:
        self.stand_in({"value": {"tracks": [{"track": "Radiohead – Karma Police", "loved_at": "2026-11-01"},
                                            {"track": "no dash here", "loved_at": "2026-11-02"}]}})
        out = BODIES["import_listens"].run({"id": 4, "user_id": 2, "service": "lastfm",
                                            "external_user_name": "rj", "from_date": None, "to_date": None},
                                           FakeDB({}))
        self.assertEqual(StandIn.calls[0], {"service": "lastfm", "op": "get_loved_tracks", "fields": {"user": "rj"}})
        self.assertEqual(out["columns"]["sent"]["op"], "get_loved_tracks")
        (sql, params), = out["also"]
        self.assertIn("recording_feedback", sql)
        self.assertEqual([(f["artist_name"], f["track_name"]) for f in params[0]], [("Radiohead", "Karma Police")])

    def test_a_failure_is_stamped_by_the_apps_clock(self) -> None:
        from exoapp.server_worker import _takes_db  # noqa: PLC0415 - how the worker decides to pass db
        for name in ("import_listens", "export_playlist"):
            self.assertTrue(_takes_db(BODIES[name].failed, 2), name)
            self.assertEqual(BODIES[name].failed("gone", {}, FakeDB({}))["finished_at"], NOW)

    def test_without_stand_in_adds_nothing(self) -> None:
        out = BODIES["import_listens"].run({"id": 4, "user_id": 2, "service": "lastfm", "external_user_name": "rj",
                                            "from_date": None, "to_date": None}, FakeDB({}))
        self.assertEqual(out["status"], "completed")
        self.assertEqual(out["sent"], {"service": "lastfm", "op": "get_loved_tracks", "fields": {"user": "rj"}})


if __name__ == "__main__":
    unittest.main()
