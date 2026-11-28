"""Tests of Firefly III's server-side bodies (../server/) without a database: a stand-in `db` answers each query, and
the webhook test POSTs to a receiver on this machine's loopback. Standard library only:

    python3 -m unittest discover -s experiments/shared/app_builder/apps/fireflyiii/tests -p 'test_server_bodies.py' -v
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import http.server
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER))
import _common  # noqa: E402
import download_exchange_rates as DL  # noqa: E402
import send_notification as SN  # noqa: E402
import send_webhook_message as WH  # noqa: E402

NOW = dt.datetime(2026, 11, 24, 18, 30, 0)


class FakeDb:
    """Answers a query by the first (substring, rows) whose substring the SQL holds; records what was asked."""
    base = "public"

    def __init__(self, answers: list[tuple[str, list[dict]]]):
        self.answers, self.asked = answers, []

    def query(self, sql, params=None):
        self.asked.append((sql, params))
        if "exoapp.now()" in sql:
            return [{"now": NOW}]
        for part, rows in self.answers:
            if part in sql:
                return rows(params) if callable(rows) else rows
        return []


class Common(unittest.TestCase):
    def test_json_is_written_as_php_writes_it(self):
        self.assertEqual(_common.php_json({"url": "https://x/y", "name": "café", "content": {}, "n": [1, 2]}),
                         '{"url":"https:\\/\\/x\\/y","name":"caf\\u00e9","content":[],"n":[1,2]}')


class Receiver(http.server.BaseHTTPRequestHandler):
    status = 200
    got: list = []

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        type(self).got.append({"headers": dict(self.headers), "body": self.rfile.read(n).decode()})
        self.send_response(type(self).status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


class Webhook(unittest.TestCase):
    def setUp(self):
        Receiver.got, Receiver.status = [], 200
        self.httpd = http.server.HTTPServer(("127.0.0.1", 0), Receiver)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/hook"
        self.row = {"id": 7, "webhook_id": 3, "sent": False, "errored": False,
                    "message": json.dumps({"uuid": "u", "url": "https://x/y", "content": {}})}

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def db(self, attempts=0, url=None):
        return FakeDb([("FROM public.webhooks", [{"url": url or self.url, "secret": "s3cret", "deleted_at": None}]),
                       ("count(*) AS n", [{"n": attempts}])])

    def test_a_sent_message_is_signed_as_the_app_signs_it(self):
        out = WH.run(self.row, self.db())
        self.assertEqual(out["columns"], {"sent": True, "updated_at": NOW})
        self.assertTrue(out["also"][-1][0].startswith("DELETE FROM public.webhook_messages WHERE sent"))
        [got] = Receiver.got
        body = got["body"]
        self.assertEqual(body, '{"uuid":"u","url":"https:\\/\\/x\\/y","content":[]}')
        t, v1 = got["headers"]["Signature"].split(",")
        at = t.removeprefix("t=")
        want = hmac.new(b"s3cret", f"{at}.{body}".encode(), hashlib.sha3_256).hexdigest()
        self.assertEqual(v1, f"v1={want}")
        self.assertEqual(got["headers"]["User-Agent"], "FireflyIII/6.7.9")

    def test_failed_tries_leave_attempt_rows_and_an_errored_message(self):
        Receiver.status = 500
        out = WH.run(self.row, self.db(attempts=1))
        self.assertEqual(out["columns"], {"errored": True, "sent": False, "updated_at": NOW})
        inserts = [a for a in out["also"] if a[0].startswith("INSERT INTO public.webhook_attempts")]
        self.assertEqual(len(inserts), 2)  # one try already made: two left
        self.assertEqual(inserts[0][1][3], 500)
        self.assertEqual(len(Receiver.got), 2)

    def test_a_url_the_app_refuses_stops_the_send_as_its_exception_does(self):
        out = WH.run(self.row, self.db(url="https://example.invalid/x"))
        self.assertEqual(out["columns"], {"sent": True, "updated_at": NOW})
        self.assertEqual(Receiver.got, [])
        self.assertFalse(WH.url_allowed("gopher://127.0.0.1/", WH.PROTOCOLS))
        self.assertTrue(WH.url_allowed("http://127.0.0.1:1/", WH.PROTOCOLS))
        self.assertEqual(WH.failed("x", self.row), {"sent": True})


class Notification(unittest.TestCase):
    def test_mail_goes_to_the_log_and_sent_at_is_set(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"EXOAPP_RUN_DIR": tmp}):
            preferences = {"language": '"nl_NL"', "slack_webhook_url": '""', "pushover_app_token": '"a"'}
            db = FakeDb([("FROM public.users", [{"email": "user@example.invalid"}]),
                         ("FROM public.preferences", lambda params: [{"data": preferences[params[1]]}]
                          if params[1] in preferences else [])])
            row = {"id": 4, "user_id": 1, "email": None, "kind": "bill_reminder", "payload": '{"bill": 2}'}
            with mock.patch.object(SN, "_post") as post:
                self.assertEqual(SN.run(row, db), {"sent_at": NOW})
            [line] = (Path(tmp) / "mail.log").read_text(encoding="utf-8").splitlines()
            self.assertEqual(json.loads(line), {"to": "user@example.invalid", "kind": "bill_reminder",
                                                "language": "nl_NL", "payload": {"bill": 2}, "notification": 4})
            post.assert_not_called()  # no Slack URL, and only one of the two pushover tokens
            self.assertEqual(SN.failed("down", row), {"error": "down"})

    def test_a_rule_failure_is_never_mailed(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"EXOAPP_RUN_DIR": tmp}):
            row = {"id": 5, "user_id": 1, "email": None, "kind": "rule_action_failed", "payload": "{}"}
            with mock.patch.object(SN, "_post"):
                SN.run(row, FakeDb([("FROM public.users", [{"email": "u@x"}])]))
            self.assertFalse((Path(tmp) / "mail.log").exists())
        self.assertTrue(SN.valid_slack("https://discordapp.com/api/webhooks/1"))
        self.assertFalse(SN.valid_slack("https://example.com/hook"))


class Download(unittest.TestCase):
    def test_the_url_mixes_the_calendar_year_with_the_iso_week(self):
        self.assertTrue(DL.file_url(dt.date(2027, 1, 1), "EUR").endswith("/2027/53/EUR.json"))

    def test_rates_are_added_once_for_enabled_pairs_and_a_bad_file_stops_it(self):
        db = FakeDb([("JOIN public.transaction_currency_user_group", [{"id": 1, "code": "EUR"}, {"id": 2, "code": "USD"},
                                                                       {"id": 3, "code": "XXX"}]),
                     ("FROM public.currency_exchange_rates", [{"from_currency_id": 1, "to_currency_id": 2,
                                                              "date": dt.date(2026, 11, 23)}])])
        files = {"EUR": ({"date": "2026-11-23", "rates": {"USD": 1.05, "GBP": 0.8, "EUR": 1}}, None, False),
                 "USD": ({"date": "2026-11-23", "rates": {"EUR": 0.95}}, None, False),
                 "XXX": (None, "x: not a rate file; the download stopped here", True)}
        with mock.patch.object(DL, "fetch", lambda url: files[url.rsplit("/", 1)[1].removesuffix(".json")]):
            out = DL.run({"id": 1, "user_id": 1, "user_group_id": 1, "date": dt.date(2026, 11, 25)}, db)
        pairs = [(a[1][4], a[1][5], a[1][8]) for a in out["also"]]
        self.assertEqual(pairs, [(2, 1, "0.95")])  # EUR->USD is there already, GBP is not enabled, EUR->EUR is itself
        self.assertEqual(out["columns"], {"finished_at": NOW, "error": "x: not a rate file; the download stopped here"})
        self.assertEqual(DL.failed("down", {}), {"error": "down"})


if __name__ == "__main__":
    unittest.main()
