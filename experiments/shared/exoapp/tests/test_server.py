"""Tests of the app's server (server.py). Offline: the device hub hands a COMMIT's runtime changes to that user's device
and lets its answer decide, gives up after the wait, and refuses a late answer; rows' values go out as JSON without
losing precision. On a real PostgreSQL 16, as test_pg.py runs them (EXOAPP_PG_DSN, a throwaway superuser of a server
started with -c max_prepared_transactions=20), over HTTP on the heart_device fixture: statements as the user, one
transaction across the requests of a session, a COMMIT that waits for a device that applies the change, refuses it or
never answers, the tokens, and the worker sending a queued message.

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      uv run --no-project --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/exoapp/tests \\
      -p 'test_server.py'
"""
from __future__ import annotations

import datetime as dt
import decimal
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
import test_pg as base  # noqa: E402  (its Database harness; bound as a module so its tests are not collected twice)
from exoapp import server  # noqa: E402
from exoapp.agent_interface import DeviceAnswer  # noqa: E402


class Hub(unittest.TestCase):
    def test_the_users_device_gets_the_changes_and_its_answer_decides(self):
        hub = server.DeviceHub(3.0)
        got: dict = {}
        commit = threading.Thread(target=lambda: got.update(answer=hub.callback("alice")([{"table": "heart.rest"}])))
        commit.start()
        self.assertIsNone(hub.next("bob", 0.2))  # another user's device is not sent alice's changes
        batch = hub.next("alice", 2.0)
        self.assertEqual(batch.changes, [{"table": "heart.rest"}])
        self.assertFalse(hub.answer("bob", batch.id, True, None))  # nor may it answer for them
        self.assertTrue(hub.answer("alice", batch.id, False, "the rest already ended"))
        commit.join(3)
        self.assertEqual(got["answer"], DeviceAnswer(False, "the rest already ended"))
        self.assertFalse(hub.answer("alice", batch.id, True, None))  # one answer per batch

    def test_a_commit_gives_up_after_the_wait_and_a_late_answer_is_refused(self):
        hub = server.DeviceHub(0.3)
        got: dict = {}
        commit = threading.Thread(target=lambda: got.update(answer=hub.callback("alice")([{"table": "heart.rest"}])))
        commit.start()
        batch = hub.next("alice", 1.0)
        commit.join(2)
        self.assertFalse(got["answer"].applied)
        self.assertIn("did not answer within 0.3 s", got["answer"].reason)
        self.assertFalse(hub.answer("alice", batch.id, True, None))

    def test_changes_no_device_fetched_go_when_the_commit_gives_up(self):
        hub = server.DeviceHub(0.2)
        self.assertFalse(hub.callback("alice")([{"table": "heart.rest"}]).applied)
        self.assertIsNone(hub.next("alice", 0.1))
        self.assertEqual(hub.devices(), 1)  # that device asked just now


class Json(unittest.TestCase):
    def test_values_go_out_as_text_without_losing_precision(self):
        row = {"amount": decimal.Decimal("12.3400000001"), "at": dt.datetime(2026, 11, 25, 9, 30, tzinfo=dt.timezone.utc),
               "day": dt.date(2026, 11, 25), "id": uuid.UUID(int=1), "blob": b"\x00\xff"}
        self.assertEqual(json.loads(json.dumps(row, default=server.to_json)),
                         {"amount": "12.3400000001", "at": "2026-11-25T09:30:00+00:00", "day": "2026-11-25",
                          "id": "00000000-0000-0000-0000-000000000001", "blob": "AP8="})


SEND_MESSAGE = '''
import json, os
PENDING = "status = 'queued'"

def run(row):
    with open(os.path.join(os.environ["EXOAPP_RUN_DIR"], "coach.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": row["id"], "body": row["body"]}) + "\\n")
    return {"status": "sent", "reason": None}

def failed(reason, row):
    return {"status": "failed", "reason": reason}
'''


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Http(base.Database):
    app, fixture_file, users = "heart", "heart_device", ("alice", "bob")
    seed = "INSERT INTO heart_app.rest VALUES ('r1', 'alice', '2026-01-01T10:01:00Z');"
    tokens = {"agent": {"alice": "agent-alice", "bob": "agent-bob"}, "device": {"alice": "device-alice"}}
    body: str | None = None  # the server-side body of send_message when it is not SEND_MESSAGE

    @classmethod
    def setUpClass(cls):
        with base.psycopg.connect(base.DSN, autocommit=True) as c:
            if str(c.execute("SHOW max_prepared_transactions").fetchone()[0]) == "0":
                raise unittest.SkipTest("the server has max_prepared_transactions = 0")

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        home = Path(self.tmp.name)
        (home / "bodies").mkdir()
        (home / "bodies" / "send_message.py").write_text(self.body or SEND_MESSAGE, encoding="utf-8")
        hashed = {kind: {server.token_hash(tok): user for user, tok in by_user.items()}
                  for kind, by_user in self.tokens.items()}
        (home / "tokens.json").write_text(json.dumps(hashed), encoding="utf-8")
        conf = {"app": "heart", "listen": "127.0.0.1", "port": 0,
                "db": {"admin": base.DSN, "dbname": self.db, "user_password": None},
                "schema": str(base.FIX / "heart_device.md"), "rules": str(base.FIX / "heart_device.compiled.json"),
                "tokens": str(home / "tokens.json"), "device_wait": 1.0, "idle": 60, "bodies": str(home / "bodies"),
                "worker": {}, "run_dir": str(home), "log": str(home / "requests.jsonl")}
        if self.trace:
            conf["trace"] = str(home / "trace.jsonl")
            conf["documentation"] = str(home / "agent_description.md")
            (home / "agent_description.md").write_text("what the agent was told", encoding="utf-8")
        self.home = home
        self.server_app = server.App(conf)
        self.httpd = server.make_server(self.server_app, "127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        self.device_stop = threading.Event()
        self.devices: list[threading.Thread] = []

    def tearDown(self):
        self.device_stop.set()
        for d in self.devices:  # a device in the middle of a request still logs it; let it end first
            d.join(5)
        self.httpd.shutdown()
        self.server_app.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()
        super().tearDown()

    # HTTP as the agent and the device
    def call(self, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict | None]:
        req = urllib.request.Request(self.url + path, method="GET" if body is None else "POST",
                                     data=None if body is None else json.dumps(body).encode("utf-8"))
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        if body is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                data = r.read()
                return r.status, json.loads(data) if data else None
        except urllib.error.HTTPError as e:
            data = e.read()
            return e.code, json.loads(data) if data else None

    def sql(self, statement: str, session: str | None = None, user: str = "alice") -> dict:
        status, out = self.call("/sql", {"sql": statement, "session": session}, self.tokens["agent"][user])
        self.assertEqual(status, 200)
        return out

    def device(self, answer) -> list:
        """A device of alice's that fetches changes and answers each batch with answer(changes)."""
        seen: list = []

        def loop():
            while not self.device_stop.is_set():
                status, batch = self.call("/device/next?wait=0.5", token=self.tokens["device"]["alice"])
                if status == 200:
                    seen.append(batch["changes"])
                    applied, reason = answer(batch["changes"])
                    self.call("/device/answer", {"id": batch["id"], "applied": applied, "reason": reason},
                              self.tokens["device"]["alice"])

        d = threading.Thread(target=loop, daemon=True)
        d.start()
        self.devices.append(d)
        return seen

    def ends_at(self) -> str:
        return self.value("SELECT ends_at FROM heart_app.rest WHERE id = 'r1'")

    # the tests
    def test_statements_run_as_the_user_and_a_session_holds_its_transaction(self):
        self.assertEqual(self.sql("SELECT me() AS me"), {"ok": True, "result": [{"me": "alice"}]})
        self.assertEqual(self.sql("SELECT me() AS me", user="bob")["result"], [{"me": "bob"}])
        self.assertEqual(self.sql("BEGIN", "one")["result"], {"transaction": "open"})
        self.assertEqual(self.sql("INSERT INTO heart.outbox (body) VALUES ('hi')", "one")["result"],
                         {"rows_changed": 1})
        self.assertEqual(self.sql("SELECT count(*) AS n FROM heart.outbox", "two")["result"], [{"n": 0}])
        self.assertEqual(self.sql("COMMIT", "one")["result"], {"transaction": "committed"})
        self.assertEqual(self.sql("SELECT count(*) AS n FROM heart.outbox", "two")["result"], [{"n": 1}])
        refused = self.sql("SET search_path = public")
        self.assertFalse(refused["ok"])
        self.assertIn("SET is not accepted", refused["error"])

    def test_a_commit_that_changes_the_rest_waits_for_the_device_that_applies_it(self):
        seen = self.device(lambda changes: (True, None))
        out = self.sql("UPDATE heart.rest SET ends_at = '2026-01-01T10:01:30Z' WHERE user_id = me()")
        self.assertEqual(out, {"ok": True, "result": {"rows_changed": 1}})
        [[change]] = seen
        self.assertEqual((change["table"], change["op"], change["new"]["ends_at"]),
                         ("heart.rest", "update", "2026-01-01T10:01:30Z"))
        self.assertEqual(self.ends_at(), "2026-01-01T10:01:30Z")

    def test_a_refusing_device_rolls_the_whole_transaction_back(self):
        self.device(lambda changes: (False, "the rest has already ended"))
        for statement in ("BEGIN", "UPDATE heart.rest SET ends_at = '2026-01-01T10:01:30Z' WHERE user_id = me()",
                          "INSERT INTO heart.outbox (body) VALUES ('rest extended by 30 s')"):
            self.assertTrue(self.sql(statement, "x")["ok"])
        out = self.sql("COMMIT", "x")
        self.assertFalse(out["ok"])
        self.assertIn("the rest has already ended", out["error"])
        self.assertEqual((self.ends_at(), self.value("SELECT count(*) FROM heart_app.outbox")),
                         ("2026-01-01T10:01:00Z", 0))

    def test_without_a_device_the_commit_gives_up_after_the_wait(self):
        out = self.sql("UPDATE heart.rest SET ends_at = '2026-01-01T10:01:30Z' WHERE user_id = me()")
        self.assertFalse(out["ok"])
        self.assertIn("did not answer within 1 s", out["error"])
        self.assertEqual(self.ends_at(), "2026-01-01T10:01:00Z")
        self.assertEqual(self.value("SELECT count(*) FROM pg_prepared_xacts"), 0)

    def test_tokens_decide_who_speaks_and_an_answer_nobody_waits_for_is_refused(self):
        self.assertEqual(self.call("/sql", {"sql": "SELECT 1"}, "wrong")[0], 401)
        self.assertEqual(self.call("/sql", {"sql": "SELECT 1"}, self.tokens["device"]["alice"])[0], 401)
        self.assertEqual(self.call("/device/next?wait=0", token=self.tokens["agent"]["alice"])[0], 401)
        self.assertEqual(self.call("/device/next?wait=0", token=self.tokens["device"]["alice"])[0], 204)
        status, out = self.call("/device/answer", {"id": "nothing", "applied": True}, self.tokens["device"]["alice"])
        self.assertEqual(status, 409)
        self.assertIn("undo what you applied", out["error"])

    def test_the_worker_sends_a_committed_message_and_health_says_so(self):
        self.assertTrue(self.sql("INSERT INTO heart.outbox (body) VALUES ('see you at 6')")["ok"])
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.value("SELECT status FROM heart_app.outbox") != "sent":
            time.sleep(0.1)
        self.assertEqual(self.value("SELECT status FROM heart_app.outbox"), "sent")
        sent = [json.loads(x) for x in (self.home / "coach.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([m["body"] for m in sent], ["see you at 6"])
        status, health = self.call("/health")
        self.assertEqual(status, 200)
        self.assertEqual((health["app"], health["device follows"], health["worker"]["running"]),
                         ("heart", ["heart.rest"], True))
        logged = [json.loads(x) for x in (self.home / "requests.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertIn("see you at 6", json.dumps(logged))
        self.assertNotIn("agent-alice", json.dumps(logged))  # no token is logged


if __name__ == "__main__":
    unittest.main()
