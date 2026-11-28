"""Tests of the clock immich_c3's bodies write times by (../1.6.0_10-dev-stories/server/_c3.py now): the app's clock,
exoapp.now(), read through the database, so a frozen moment (a test's, a run's) is what a body writes, and no body
reads Python's clock. A stand-in `db` answers the queries. Standard library only:

    python3 -m unittest discover -s experiments/shared/app_builder/apps/immich/tests -p 'test_c3_clock.py' -v
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / "1.6.0_10-dev-stories" / "server"
SHARED = Path(__file__).resolve().parents[4]
for p in (str(SHARED), str(SERVER)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
import _c3  # noqa: E402
import push_client_events as PUSH  # noqa: E402
import run_workflow as RW  # noqa: E402
import send_email as MAIL  # noqa: E402

FROZEN = dt.datetime(2026, 7, 14, 21, 30, 5, 250000, tzinfo=dt.timezone.utc)


class ClockDb:
    """Answers exoapp.now() with the frozen moment and the user's email; records what was asked."""
    base = "public"

    def __init__(self, at=FROZEN):
        self.at, self.asked = at, []

    def rel(self, table: str) -> str:
        return f'"public"."{table}"'

    def query(self, sql: str, params=None):
        self.asked.append(sql)
        if "exoapp.now()" in sql:
            return [{"now": self.at}]
        if "email FROM" in sql:
            return [{"email": "user2@example.invalid"}]
        raise AssertionError(f"unexpected query: {sql}")


class Clock(unittest.TestCase):
    def test_now_is_the_apps_clock_read_through_the_database(self):
        db = ClockDb()
        self.assertEqual(_c3.now(db), FROZEN.replace(microsecond=0))
        self.assertIn("SELECT exoapp.now()", db.asked[0])
        self.assertEqual(_c3.now(ClockDb("2026-07-14T21:30:05+00:00")), FROZEN.replace(microsecond=0))
        naive = _c3.now(ClockDb(dt.datetime(2026, 7, 14, 21, 30, 5)))
        self.assertEqual(naive.tzinfo, dt.timezone.utc)

    def test_the_bodies_write_the_apps_clock(self):
        want = FROZEN.replace(microsecond=0)
        row = {"id": 1, "userId": "u1", "event": "asset.update", "payload": {}, "workflowId": "w1",
               "template": "album-invite", "data": {"albumName": "Trip", "senderName": "Ana"}, "attempts": 0}
        self.assertEqual(PUSH.run(row, ClockDb())["sentAt"], want)
        self.assertEqual(PUSH.failed("down", row, ClockDb())["sentAt"], want)
        self.assertEqual(RW.failed("boom", row, ClockDb())["finishedAt"], want)
        with mock.patch.object(_c3, "jsonb", side_effect=lambda v: v):  # psycopg's Jsonb, which only the server has
            self.assertEqual(MAIL.run(row, ClockDb())["sentAt"], want)
            _, params = _c3.task(ClockDb(), "detect-faces", "u1", {"id": "a1", "originalPath": "p",
                                                                    "resizePath": None})
            self.assertIn(want, params)
            _, params = _c3.event(ClockDb(), "u1", "asset.update", {"assetId": "a1"})
            self.assertIn(want, params)

    def test_no_body_reads_pythons_clock(self):
        # _outside's SENT keeps the process's own record of its calls, which no row holds
        clock = re.compile(r"datetime\.now\(|datetime\.utcnow\(|date\.today\(|time\.time\(")
        found = [f"{p.name}:{n}" for p in sorted(SERVER.glob("*.py")) if p.name != "_outside.py"
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if clock.search(line)]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
