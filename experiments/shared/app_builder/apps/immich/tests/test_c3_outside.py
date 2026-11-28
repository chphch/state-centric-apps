"""Tests of the one way immich_c3's bodies reach a service outside the app (../1.6.0_10-dev-stories/server/_outside.py)
and of what a workflow's web-request step hands it (run_workflow.web_request), with the minimal code library's way out
(../../../../exoapp/outside.py) stood in for: without the outside-service stand-in a call reaches nothing; with it, an
email is the email service's send and a web request the home_assistant webhook. Standard library only:

    python3 -m unittest discover -s experiments/shared/app_builder/apps/immich/tests -p 'test_c3_outside.py' -v
"""
from __future__ import annotations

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
import _outside  # noqa: E402
import run_workflow as RW  # noqa: E402

from exoapp import outside  # noqa: E402

EMAIL = {"to": "user2@example.invalid", "subject": "You have been added to Trip", "text": "Ana added you."}
HTTP = {"method": "POST", "url": "http://ha.example.invalid/api/webhook/photos", "headers": {}, "body": {"a": 1}}


class Outside(unittest.TestCase):
    def setUp(self):
        _outside.SENT.clear()

    def test_without_the_stand_in_a_call_reaches_nothing(self):
        with mock.patch.object(outside, "configured", return_value=False), \
                mock.patch.object(outside, "call") as call:
            self.assertIsNone(_outside.send("email", EMAIL))
            self.assertIsNone(_outside.send("http", HTTP, file_name="a.jpg", date="2026-11-20"))
        call.assert_not_called()
        self.assertEqual([s["kind"] for s in _outside.SENT], ["email", "http"])  # recorded all the same
        with self.assertRaises(ValueError):
            _outside.send("sms", {})

    def test_an_email_is_the_email_services_send(self):
        with mock.patch.object(outside, "configured", return_value=True), \
                mock.patch.object(outside, "call", return_value={"accepted": True}) as call:
            self.assertEqual(_outside.send("email", EMAIL), {"accepted": True})
        call.assert_called_once_with("email", "send", to=EMAIL["to"], subject=EMAIL["subject"], text=EMAIL["text"])
        for error in (outside.Unavailable("down"), outside.Refused("no")):  # the try fails; the worker tries again
            with mock.patch.object(outside, "configured", return_value=True), \
                    mock.patch.object(outside, "call", side_effect=error), self.assertRaises(type(error)):
                _outside.send("email", EMAIL)

    def test_a_web_request_is_the_home_assistant_webhook(self):
        answer = {"status": 200, "reply": {"message": "ok"}}
        with mock.patch.object(outside, "configured", return_value=True), \
                mock.patch.object(outside, "call", return_value=answer) as call:
            got = _outside.send("http", HTTP, file_name="beach.jpg", date="2026-07-14")
        call.assert_called_once_with("home_assistant", "webhook", url=HTTP["url"], file_name="beach.jpg",
                                     date="2026-07-14")
        self.assertEqual(got, {"status": 200, "body": {"message": "ok"}})
        with mock.patch.object(outside, "configured", return_value=True), \
                mock.patch.object(outside, "call", side_effect=outside.Unavailable("down")):
            self.assertIsNone(_outside.send("http", HTTP, file_name="beach.jpg"))  # as a URL it cannot reach
        with mock.patch.object(outside, "configured", return_value=True), \
                mock.patch.object(outside, "call", side_effect=outside.Refused("not this one")):
            got = _outside.send("http", HTTP)
        self.assertIsNone(got["status"])
        self.assertIn("not this one", got["body"]["refused"])

    def test_the_web_request_step_names_the_assets_file_and_day(self):
        asset = {"id": "a1", "originalPath": "upload/u1/original/phone/beach.jpg",
                 "localDateTime": "2026-07-14T21:30:00", "createdAt": "2026-07-15T08:00:00.000"}
        ctx = {"requests": []}
        with mock.patch.object(outside, "configured", return_value=True), \
                mock.patch.object(outside, "call", return_value={"status": 200, "reply": None}) as call:
            self.assertTrue(RW.web_request(None, asset, {"method": "POST", "url": HTTP["url"]}, ctx))
        self.assertEqual(call.call_args.kwargs, {"url": HTTP["url"], "file_name": "beach.jpg", "date": "2026-07-14"})
        [sent] = ctx["requests"]
        self.assertEqual((sent["url"], sent["response"]), (HTTP["url"], {"status": 200, "body": None}))
        ctx = {"requests": []}  # no stand-in: the request is recorded with no answer
        with mock.patch.object(outside, "configured", return_value=False):
            RW.web_request(None, {**asset, "localDateTime": None}, {"url": HTTP["url"]}, ctx)
        self.assertIsNone(ctx["requests"][0]["response"])
        self.assertEqual(_outside.SENT[-1]["about"], {"file_name": "beach.jpg", "date": "2026-07-15"})


if __name__ == "__main__":
    unittest.main()
