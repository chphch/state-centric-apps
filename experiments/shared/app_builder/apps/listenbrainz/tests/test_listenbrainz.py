"""Offline tests of the ListenBrainz environment's pieces (no casablanca, no network): what the adapter sends for each
kind of call and that a write waits for the writer, the environment's moment and names, and how api_operations.py
turns the release's routes into operations.

    python3 -m unittest discover -s experiments/shared/app_builder/apps/listenbrainz/tests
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
import adapter  # noqa: E402
import api_operations  # noqa: E402
import lb_env  # noqa: E402
from adapter import ListenBrainzAPI  # noqa: E402

TOKEN, SESSION = "7d3c2b1a-0000-4000-8000-000000000001", "s3ss10n"


class _Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Opener:
    """Records each request and answers `answer` (bytes) or raises HTTPError(code, body)."""

    def __init__(self, answer: bytes = b"", code: int | None = None):
        self.answer, self.code, self.requests = answer, code, []

    def open(self, req, timeout=None):  # noqa: ANN001 - urllib's signature
        self.requests.append(req)
        if self.code is not None:
            raise urllib.error.HTTPError(req.full_url, self.code, "no", email.message.Message(),
                                         io.BytesIO(self.answer))
        return _Reply(self.answer)


def api(release: str = "v-2022-03-16.0", answer: bytes = b"", code: int | None = None) -> ListenBrainzAPI:
    a = ListenBrainzAPI(release, base="http://app")
    a.token, a.session, a.db = TOKEN, SESSION, "lb22_smoke"
    a.opener = _Opener(answer, code)
    a.settled = 0
    a.settle = lambda: setattr(a, "settled", a.settled + 1)  # no casablanca: count the waits instead
    a.note_playing_now = lambda: None  # reads Redis on casablanca (PlayingNowTest runs the real one)
    return a


class AdapterTest(unittest.TestCase):
    def test_a_rest_write_is_json_with_the_token_and_waits_for_the_writer(self):
        a = api(answer=b'{"status": "ok"}')
        out = a.call("POST /1/submit-listens", {"listen_type": "single", "payload": []})
        req = a.opener.requests[0]
        self.assertEqual(out, {"status": "ok"})
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.full_url, "http://app/1/submit-listens")
        self.assertEqual(req.headers["Authorization"], f"Token {TOKEN}")
        self.assertEqual(json.loads(req.data), {"listen_type": "single", "payload": []})
        self.assertEqual(a.settled, 1)

    def test_a_write_without_arguments_still_sends_json(self):
        a = api(answer=b'{"status": "ok"}')
        a.call("POST /1/user/friend/follow", None)
        self.assertEqual(a.opener.requests[0].data, b"{}")

    def test_a_get_takes_its_arguments_as_the_query_and_does_not_wait(self):
        a = api(answer=b'{"payload": {"count": 0}}')
        a.call("GET /1/user/listener/listens", {"count": 5})
        self.assertEqual(a.opener.requests[0].full_url, "http://app/1/user/listener/listens?count=5")
        self.assertEqual(a.settled, 0)

    def test_a_compat_write_is_a_form_with_the_session_and_its_method(self):
        a = api("v-2017-07-27", answer=b'{"scrobbles": {}}')
        a.call("POST /2.0/?method=track.scrobble", {"artist[0]": "A", "track[0]": "T", "timestamp[0]": 1})
        req = a.opener.requests[0]
        form = dict(urllib.parse.parse_qsl(req.data.decode()))
        self.assertEqual(req.full_url, "http://app/2.0/")
        self.assertEqual(form["method"], "track.scrobble")
        self.assertEqual((form["sk"], form["api_key"]), (SESSION, TOKEN))
        # no format with a write, as scrobblers send it: the answer is XML
        self.assertNotIn("format", form)
        self.assertEqual(form["track[0]"], "T")
        self.assertNotIn("Authorization", req.headers)
        self.assertEqual(a.settled, 1)

    def test_a_compat_read_is_a_query(self):
        a = api(answer=b'{"user": {}}')
        a.call("GET /2.0/?method=user.getinfo", {"user": "listener"})
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(a.opener.requests[0].full_url).query))
        self.assertEqual((query["method"], query["user"], query["sk"], query["format"]),
                         ("user.getinfo", "listener", SESSION, "json"))
        self.assertIsNone(a.opener.requests[0].data)

    def test_an_error_answer_is_a_refusal_and_a_write_still_waits(self):
        a = api(answer=b'{"error": "Invalid JSON"}', code=400)
        with self.assertRaisesRegex(RuntimeError, r"HTTP 400 .*Invalid JSON"):
            a.call("POST /1/submit-listens", {"payload": "x"})
        self.assertEqual(a.settled, 1)

    def test_an_empty_answer_is_none(self):
        self.assertIsNone(api().call("GET /1/latest-import", {"user_name": "listener"}))

    def test_2022_keeps_only_its_now_playing_outside_postgresql(self):
        # the key brainzutils writes (namespace, then pn.<user id>), its listen as JSON, 10 minutes to live
        moment = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)
        listen = {"user_id": 1, "user_name": "listener", "listen_type": "playing_now",
                  "track_metadata": {"artist_name": "A", "track_name": "T", "additional_info": {"duration": 200}}}
        a = api()
        a.now = moment
        real = adapter.redis_playing_now
        adapter.redis_playing_now = lambda r: (1000.0, [("listenbrainz:pn.1", json.dumps(listen), 199_000)])
        try:
            a.playing = {"listenbrainz:pn.1": {"expires": 1199.0, "ttl": 200}}
            rows = a.extra_rows()
        finally:
            adapter.redis_playing_now = real
        self.assertEqual(rows, {"playing_now": {json.dumps([1]): {
            "user_id": 1, "user_name": "listener", "track_metadata": listen["track_metadata"],
            "expires_at": dt.datetime(2026, 11, 20, 10, 3, 20, tzinfo=dt.timezone.utc)}}})

    def test_2022s_read_script_unpacks_brainzutils_values(self):
        self.assertIn("listenbrainz:pn.*", adapter.PLAYING_LUA_2022)
        self.assertIn("payload(v)", adapter.PLAYING_LUA_2022)


class InfluxRowsTest(unittest.TestCase):
    def test_points_become_rows_of_listens_in_the_state_specs_columns(self):
        cols = ["time", "artist_name", "dedup_tag", "duration", "recording_msid", "release_name", "track_name",
                "user_name"]
        points = {'"listener"': {"results": [{"series": [{"name": '"listener"', "columns": cols, "values": [
            [1763629200, "A", None, "180", "r1", "", "T1", "listener"],
            [1763629200, "B", "1", None, "r2", "Album", "T2", "listener"]]}]}]}}
        real = lb_env.ssh
        lb_env.ssh = lambda *a, **k: json.dumps(points) + "\n"
        try:
            rows = adapter.listens_rows(adapter.influx_points(lb_env.release("v-2017-07-27"), "lb17_smoke"))
        finally:
            lb_env.ssh = real
        first, second = json.dumps(["listener", 1763629200, 0]), json.dumps(["listener", 1763629200, 1])
        self.assertEqual(set(rows), {first, second})
        # a field the point lacks is NULL, and the extra fields it has go to additional_info
        self.assertEqual(rows[first]["additional_info"], {"duration": "180"})
        self.assertEqual(rows[second]["additional_info"], {})
        self.assertEqual((rows[first]["release_name"], rows[first]["tags"]), ("", None))
        self.assertEqual(set(rows[first]), {"time", "dedup_tag", "additional_info", *adapter.LISTEN_FIELDS})


class PlayingNowTest(unittest.TestCase):
    MOMENT = dt.datetime(2026, 11, 20, 10, 0, 0, 400000, tzinfo=dt.timezone.utc)

    @staticmethod
    def value(info: dict) -> str:
        return json.dumps({"user_id": 1, "user_name": "listener", "recording_msid": "r1",
                           "track_metadata": {"artist_name": "A", "track_name": "T", "additional_info": info}})

    def test_a_key_becomes_a_row_with_its_ids_in_their_own_columns(self):
        entries = [("playing_now:1", self.value({"artist_msid": "a1", "release_msid": "l1", "duration": 180}), 9000)]
        rows = adapter.playing_now_rows(1.0e9, entries, {"playing_now:1": 180}, self.MOMENT)
        row = rows[json.dumps([1])]
        self.assertEqual((row["artist_msid"], row["release_msid"], row["recording_msid"]), ("a1", "l1", "r1"))
        self.assertEqual(row["track_metadata"], {"artist_name": "A", "track_name": "T",
                                                 "additional_info": {"duration": 180}})
        # the app's clock stands at the moment in whole seconds (lb_env.moment_text); the key lived 180 s from there
        self.assertEqual(row["expires_at"], dt.datetime(2026, 11, 20, 10, 3, 0, tzinfo=dt.timezone.utc))

    def test_the_time_to_live_is_what_the_write_gave_not_what_is_left(self):
        a = ListenBrainzAPI("v-2017-07-27", base="http://app")
        reads = iter([(1000.0, [("playing_now:1", self.value({}), 599_800)]),   # just after the write that set it
                      (1003.0, [("playing_now:1", self.value({}), 596_800)]),   # a later write: same expiry
                      (1003.5, [("playing_now:1", self.value({}), 596_300)])])  # extra_rows
        real_read, real_points = adapter.redis_playing_now, adapter.influx_points
        adapter.redis_playing_now = lambda r: next(reads)
        adapter.influx_points = lambda r, db: {}
        try:
            a.db, a.now = "lb17_smoke", self.MOMENT
            a.called = adapter.time.monotonic() - 0.2  # the answer came 0.2 s before the read
            a.note_playing_now()
            a.called = adapter.time.monotonic() - 3.0  # a later write's answer: its read must not shorten the key
            a.note_playing_now()
            rows = a.extra_rows()
        finally:
            adapter.redis_playing_now, adapter.influx_points = real_read, real_points
        self.assertEqual(a.playing["playing_now:1"]["ttl"], 600)
        self.assertEqual(rows["playing_now"][json.dumps([1])]["expires_at"],
                         dt.datetime(2026, 11, 20, 10, 10, 0, tzinfo=dt.timezone.utc))

    def test_a_key_set_again_is_noted_again(self):
        a = ListenBrainzAPI("v-2017-07-27", base="http://app")
        reads = iter([(1000.0, [("playing_now:1", self.value({}), 599_900)]),
                      (1010.0, [("playing_now:1", self.value({"duration": 30}), 29_900)])])
        real_read = adapter.redis_playing_now
        adapter.redis_playing_now = lambda r: next(reads)
        try:
            a.called = adapter.time.monotonic() - 0.1
            a.note_playing_now()
            a.called = adapter.time.monotonic() - 0.1
            a.note_playing_now()
        finally:
            adapter.redis_playing_now = real_read
        self.assertEqual(a.playing["playing_now:1"]["ttl"], 30)

    def test_the_read_script_is_one_redis_call(self):
        calls = []
        real = lb_env.ssh
        lb_env.ssh = lambda command, **k: calls.append(command) or '[["1763629200","500000"],{}]\n'
        try:
            clock, entries = adapter.redis_playing_now(lb_env.release("v-2017-07-27"))
        finally:
            lb_env.ssh = real
        self.assertEqual((clock, entries), (1763629200.5, []))  # cjson writes an empty list as {}
        self.assertEqual(calls[0][:5], ["docker", "exec", f"{lb_env.release('v-2017-07-27').key}-redis",
                                        "redis-cli", "--raw"])

    def test_a_measurement_name_with_quotes_is_escaped_as_an_identifier(self):
        scope: dict = {}
        source = "def ident" + adapter.INFLUX_READ.split("def ident")[1].split("\nnames = ")[0]
        exec(source, scope)  # noqa: S102 - the script's own function, run here as it runs on casablanca
        self.assertEqual(scope["ident"]('"listener"'), '"\\"listener\\""')


class EnvTest(unittest.TestCase):
    def test_the_moment_is_the_wall_time_in_utc_and_stands_still(self):
        moment = dt.datetime(2026, 11, 20, 19, 0, tzinfo=dt.timezone(dt.timedelta(hours=9)))
        self.assertEqual(lb_env.moment_text(moment), "2026-11-20 10:00:00")
        self.assertNotIn("@", lb_env.functions(lb_env.release("v-2022-03-16.0")).split("FAKETIME=")[1][:3])

    def test_each_release_has_its_own_image_containers_and_ports(self):
        a, b = lb_env.release("v-2022-03-16.0"), lb_env.release("v-2017-07-27")
        self.assertNotEqual(a.image, b.image)
        self.assertNotEqual((a.app_port, a.db_port), (b.app_port, b.db_port))
        self.assertNotEqual(a.key, b.key)
        self.assertIn("influx", b.services)
        self.assertNotIn("influx", a.services)

    def test_only_2017_keeps_md5_passwords(self):
        self.assertIn("password_encryption=md5", lb_env.up_script(lb_env.release("v-2017-07-27")))
        self.assertNotIn("password_encryption=md5", lb_env.up_script(lb_env.release("v-2022-03-16.0")))

    def test_a_step_container_does_not_take_the_rest_of_the_script(self):
        """The scripts reach bash on stdin; a container started with -i and no stdin of its own reads the rest of
        the script, and bash then ends with exit 0 before the app starts."""
        text = lb_env.functions(lb_env.release("v-2022-03-16.0"))
        run_once = text.split("run_once() {")[1].split("\n}")[0]
        self.assertNotIn(" -i ", run_once)
        self.assertIn("</dev/null", run_once)
        scripts: list[str] = []

        def fake_ssh(command, stdin=None, **kwargs):  # noqa: ANN001, ANN202 - lb_env.ssh's signature
            scripts.append(stdin or "")
            return ""

        real, lb_env.ssh = lb_env.ssh, fake_ssh
        try:
            lb_env.make_user(lb_env.release("v-2022-03-16.0"))
        finally:
            lb_env.ssh = real
        self.assertIn(f"run_py {lb_env.DATABASE} <<'PY'", scripts[0])

    def test_the_writer_keeps_the_real_clock(self):
        text = lb_env.functions(lb_env.release("v-2022-03-16.0"))
        writer = text.split("--name lb22-writer")[1].split(">/dev/null")[0]
        self.assertNotIn("ft[@]", writer)


class OperationsTest(unittest.TestCase):
    def found(self) -> list[dict]:
        compat_source = "def api_methods():\n" + "".join(
            f"    if method == '{m}': pass\n" for m, _, _ in api_operations.COMPAT_METHODS)
        return [
            {"app": "web", "route": "/1/submit-listens", "endpoint": "api_v1.submit_listen", "methods": ["POST"],
             "view": "listenbrainz.webserver.views.api.submit_listen",
             "source": "def submit_listen():\n    data = request.get_json()\n    t = data['listen_type']\n",
             "helpers": {}},
            {"app": "web", "route": "/1/user/<user_name>/listens", "endpoint": "api_v1.get_listens",
             "methods": ["GET"], "view": "v.get_listens",
             "source": "def get_listens(user_name):\n    c = request.args.get('count')\n", "helpers": {}},
            {"app": "web", "route": "/2.0/", "endpoint": "api_compat.api_methods", "methods": ["GET", "POST"],
             "view": "v.api_methods", "source": compat_source, "helpers": {}},
            {"app": "web", "route": "/user/<user_name>", "endpoint": "user.profile", "methods": ["GET"],
             "view": "v.profile", "source": "def profile(user_name): pass\n", "helpers": {}},
        ]

    def test_writes_reads_and_pages(self):
        writes, reads, pages = api_operations.operations(self.found())
        ops = {o["op"] for o in writes}
        self.assertIn("POST /1/submit-listens", ops)
        self.assertIn("POST /2.0/?method=track.scrobble", ops)
        self.assertIn("POST /2.0/?method=auth.gettoken", ops)
        self.assertIn("GET /1/user/{user_name}/listens", {o["op"] for o in reads})
        self.assertIn("GET /2.0/?method=user.getinfo", {o["op"] for o in reads})
        self.assertEqual(pages, ["GET /user/<user_name>"])
        listens = next(o for o in reads if o["id"] == "api_v1.get_listens")
        self.assertEqual(listens["parameters"], ["user_name"])
        self.assertEqual(listens["fields"], [{"name": "count", "in": "query"}])
        self.assertEqual(next(o for o in writes if o["id"] == "api_v1.submit_listen")["fields"],
                         [{"name": "listen_type", "in": "body"}])

    def test_the_compat_apps_handshake_is_not_the_web_apps_index(self):
        found = self.found() + [
            {"app": "web", "route": "/", "endpoint": "index.index", "methods": ["GET"], "view": "v.index",
             "source": "def index(): pass\n", "helpers": {}},
            {"app": "compat", "route": "/", "endpoint": "api_compat_old.handshake", "methods": ["GET", "POST"],
             "view": "v.handshake", "source": "def handshake():\n    u = request.args.get('u')\n", "helpers": {}},
            {"app": "compat", "route": "/2.0/", "endpoint": "api_compat.api_methods", "methods": ["GET", "POST"],
             "view": "v.api_methods", "source": self.found()[2]["source"], "helpers": {}}]
        writes, _, pages = api_operations.operations(found)
        ids = [o["id"] for o in writes]
        self.assertIn("api_compat_old.handshake.GET", ids)
        self.assertEqual(ids.count("compat.track.scrobble"), 1)
        self.assertIn("GET /", pages)

    def test_a_compat_method_the_view_does_not_handle_stops_the_run(self):
        found = self.found()
        found[2]["source"] = found[2]["source"].replace("'track.scrobble'", "'track.other'")
        with self.assertRaisesRegex(SystemExit, "track.scrobble"):
            api_operations.operations(found)


if __name__ == "__main__":
    unittest.main()
