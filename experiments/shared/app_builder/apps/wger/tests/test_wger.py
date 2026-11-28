"""Offline tests of the wger environment's pieces (no casablanca, no network): what the adapter sends for each kind of
call (2.0's JSON with the API key, 1.0's query and form with the session and its CSRF token, an operation's own
query kept), that a redirect or an error answer is a refusal, the moment libfaketime is given, the image names, and
1.0's operation list.

    python3 -I -m unittest discover -s experiments/shared/app_builder/apps/wger/tests -v
"""
from __future__ import annotations

import datetime as dt
import email.message
import io
import json
import sys
import unittest
import urllib.error
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (str(HERE.parent), str(HERE.parents[2])):
    if p not in sys.path:
        sys.path.insert(0, p)
import api_operations  # noqa: E402
import wger_env  # noqa: E402
from adapter import WgerAPI  # noqa: E402


class _Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Opener:
    """Records each request and answers `text`, or raises `error` (an HTTPError)."""

    def __init__(self, text: str = "", error: urllib.error.HTTPError | None = None):
        self.text, self.error, self.sent = text, error, []

    def open(self, req, timeout=None):  # noqa: ANN001 - urllib's
        self.sent.append(req)
        if self.error is not None:
            raise self.error
        return _Reply(self.text.encode())


def api_for(release: str, opener: _Opener) -> WgerAPI:
    api = WgerAPI(release, base="http://app")
    api.credential = ({"token": "tok"} if release == "2.0" else {"sessionid": "sid", "csrftoken": "csrf"})
    api.opener = opener
    return api


class AdapterTest(unittest.TestCase):
    def test_2_0_write_is_json_with_the_api_key(self):
        o = _Opener('{"id": 7}')
        answer = api_for("2.0", o).call("POST /api/v2/weightentry/", {"date": "2026-11-19", "weight": "80.5"})
        req = o.sent[0]
        self.assertEqual(answer, {"id": 7})
        self.assertEqual((req.get_method(), req.full_url), ("POST", "http://app/api/v2/weightentry/"))
        self.assertEqual(json.loads(req.data), {"date": "2026-11-19", "weight": "80.5"})
        self.assertEqual(req.get_header("Authorization"), "Token tok")

    def test_2_0_get_arguments_are_the_query(self):
        o = _Opener("[]")
        api_for("2.0", o).call("GET /api/v2/weightentry/", {"date": "2026-11-19"})
        self.assertEqual(o.sent[0].full_url, "http://app/api/v2/weightentry/?date=2026-11-19")
        self.assertIsNone(o.sent[0].data)

    def test_1_0_get_keeps_the_operations_own_query(self):
        o = _Opener("Success")
        answer = api_for("1.0", o).call("GET /workout/api/user-preferences?do=set_show-comments", {"show": 1})
        req = o.sent[0]
        self.assertEqual(answer, "Success")
        url = urllib.parse.urlsplit(req.full_url)
        self.assertEqual(url.path, "/workout/api/user-preferences")
        self.assertEqual(urllib.parse.parse_qsl(url.query), [("do", "set_show-comments"), ("show", "1")])
        self.assertEqual(req.get_header("X-requested-with"), "XMLHttpRequest")
        self.assertEqual(req.get_header("Cookie"), "sessionid=sid; csrftoken=csrf")
        self.assertIsNone(req.get_header("X-csrftoken"))

    def test_1_0_post_is_a_form_with_the_csrf_token(self):
        o = _Opener("<form>")
        api_for("1.0", o).call("POST /workout/api/edit-set?do=edit_set&set=9003&exercise=1",
                               {"exercises": [1, 2], "sets": 3, "setting-9006": ""})
        req = o.sent[0]
        self.assertIn("do=edit_set&set=9003&exercise=1", req.full_url)
        self.assertEqual(urllib.parse.parse_qsl(req.data.decode(), keep_blank_values=True),
                         [("exercises", "1"), ("exercises", "2"), ("sets", "3"), ("setting-9006", "")])
        self.assertEqual(req.get_header("X-csrftoken"), "csrf")

    def test_a_redirect_is_a_refusal(self):
        headers = email.message.Message()
        headers["Location"] = "/login?next=/workout/api/edit-set"
        err = urllib.error.HTTPError("http://app/x", 302, "Found", headers, io.BytesIO(b""))
        with self.assertRaisesRegex(RuntimeError, r"HTTP 302 to /login"):
            api_for("1.0", _Opener(error=err)).call("GET /workout/api/edit-set?do=set_order", {"day_id": 1})

    def test_an_error_answer_is_a_refusal_with_its_body(self):
        err = urllib.error.HTTPError("http://app/x", 400, "Bad", email.message.Message(),
                                     io.BytesIO(b'{"weight": ["required"]}'))
        with self.assertRaisesRegex(RuntimeError, r"HTTP 400 .*required"):
            api_for("2.0", _Opener(error=err)).call("POST /api/v2/weightentry/", {})

    def test_an_empty_answer_is_none(self):
        self.assertIsNone(api_for("2.0", _Opener("")).call("DELETE /api/v2/weightentry/1/"))


class EnvTest(unittest.TestCase):
    def test_the_moment_is_the_wall_time_in_berlin(self):
        winter = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)
        summer = dt.datetime(2026, 7, 1, 10, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(wger_env.moment_text(winter), "2026-11-20 11:00:00")
        self.assertEqual(wger_env.moment_text(summer), "2026-07-01 12:00:00")
        with self.assertRaises(SystemExit):
            wger_env.moment_text(dt.datetime(2026, 11, 20, 10, 0))

    def test_each_release_has_its_own_image_and_ports(self):
        a, b = wger_env.release("2.0"), wger_env.release("1.0")
        self.assertNotEqual(a.image, b.image)
        self.assertEqual(a.image, wger_env.release("2.0").image)
        self.assertEqual(len({a.db_port, b.db_port, a.app_port, b.app_port}), 4)
        self.assertEqual(a.secrets, "~/.cache/wger-2.0")


class OperationsTest(unittest.TestCase):
    def test_1_0_variants_are_unique_and_shaped(self):
        ids = [v["id"] for v in api_operations.VARIANTS_1_0]
        self.assertEqual(len(ids), len(set(ids)))
        for v in api_operations.VARIANTS_1_0:
            method, path = v["op"].split(" ", 1)
            self.assertIn(method, {"GET", "POST"})
            self.assertTrue(path.startswith(v["route"]), v["id"])
            if v["do"]:
                self.assertIn(f"do={v['do']}", path, v["id"])
        self.assertEqual(sum(1 for v in api_operations.VARIANTS_1_0 if v["write"]), 5)

    def test_2_0_code_shows_the_permission_classes_and_base_classes_of_the_view(self):
        # without UpdateOnlyPermission's body the case writer took the profile's PUT for allowed (2026-11-27)
        found = {"route": "/api/v2/userprofile/{pk}/", "method": "PUT", "action": "update",
                 "view": "wger.core.api.views.UserProfileViewSet", "serializer": None, "fields": [],
                 "view_source": "class UserProfileViewSet(viewsets.ModelViewSet): ...",
                 "permission_sources": ["class WgerPermission: ...", "class UpdateOnlyPermission: ..."],
                 "base_sources": [], "serializer_source": None}
        op = api_operations.operations_2_0([found])[0]
        labels = [c["label"] for c in op["code"]]
        self.assertEqual(len(labels), 2)
        self.assertIn("permission classes", labels[1])
        self.assertIn("class UpdateOnlyPermission", op["code"][1]["text"])
        based = api_operations.operations_2_0([dict(found, base_sources=["class WgerOwnerObjectModelViewSet: ..."])])
        self.assertIn("builds on", based[0]["code"][2]["label"])
        # a list written before these keys existed still reads
        old = {k: v for k, v in found.items() if k not in ("permission_sources", "base_sources")}
        self.assertEqual(len(api_operations.operations_2_0([old])[0]["code"]), 1)


if __name__ == "__main__":
    unittest.main()
