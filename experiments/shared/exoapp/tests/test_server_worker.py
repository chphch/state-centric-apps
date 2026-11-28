"""Tests of the server worker (server_worker.py). Offline: binding the schema's server functions to bodies, reading
bodies from a folder, and the queue trigger pg.emit installs. On a real PostgreSQL 16, as test_pg.py runs them (a
throwaway superuser in EXOAPP_PG_DSN): the heart_device fixture's heart.outbox and its send_message function (fixtures/
pg/) — a committed row is sent once and marked sent, a rolled-back row is never seen, a failing sender is retried and
then marked failed, a row left without an outcome is resumed after a restart, two workers do not send one row twice,
a commit through the agent interface wakes a serving worker, a message queued with a rest change reaches the worker
only when the device applied the change (the paper's Section 5), and an outcome a state constraint refuses is not written.

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      uv run --no-project --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/exoapp/tests \\
      -p 'test_server_worker.py'
"""
from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
import test_pg as base  # noqa: E402  (its Database harness; bound as a module so its tests are not collected twice)
from exoapp import pg  # noqa: E402
from exoapp.agent_interface import AgentInterface, SQLError  # noqa: E402
from exoapp.server_worker import BindError, Permanent, Worker, bind, load_bodies  # noqa: E402


class Sender:
    """A stand-in for send_message: records what it sent; fails its first `fail` tries; waits `delay` per try."""
    PENDING = "status = 'queued'"

    def __init__(self, fail: int = 0, delay: float = 0.0, error: type[Exception] = RuntimeError):
        self.fail, self.delay, self.error = fail, delay, error
        self.tries = 0
        self.sent: list[str] = []
        self.lock = threading.Lock()

    def run(self, row: dict) -> dict:
        with self.lock:
            self.tries += 1
            n = self.tries
        if self.delay:
            time.sleep(self.delay)
        if n <= self.fail:
            raise self.error("the coach's mail server is down")
        with self.lock:
            self.sent.append(row["id"])
        return {"status": "sent", "reason": None}

    def failed(self, reason: str, row: dict) -> dict:
        return {"status": "failed", "reason": reason}


class Offline(unittest.TestCase):
    def test_every_server_function_needs_a_body_of_the_right_shape(self):
        schema, _ = base.fixture("heart_device")
        bindings = bind(schema, {"send_message": Sender()})
        self.assertEqual([(b.function, b.table.name, b.pending) for b in bindings],
                         [("send_message", "outbox", "status = 'queued'")])
        with self.assertRaises(BindError) as cm:
            bind(schema, {})
        self.assertIn("send_message: no body (it follows heart.outbox)", cm.exception.problems)

        class NoPending:
            run = failed = staticmethod(lambda *a: {})
        with self.assertRaises(BindError) as cm:
            bind(schema, {"send_message": NoPending(), "rest_notification": Sender()})
        self.assertTrue(any("PENDING is the SQL condition" in p for p in cm.exception.problems))
        self.assertIn("rest_notification: a body for no server function of the schema", cm.exception.problems)

    def test_bodies_are_read_one_module_per_function(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "send_message.py").write_text(
                "PENDING = \"status = 'queued'\"\n"
                "def run(row):\n    return {'status': 'sent'}\n"
                "def failed(reason, row):\n    return {'status': 'failed', 'reason': reason}\n", encoding="utf-8")
            Path(tmp, "_helpers.py").write_text("X = 1\n", encoding="utf-8")
            bodies = load_bodies(tmp)
            self.assertEqual(sorted(bodies), ["send_message"])
            schema, _ = base.fixture("heart_device")
            self.assertEqual(bind(schema, bodies)[0].run({}), {"status": "sent"})

    def test_emit_notes_writes_to_each_queue_table_only(self):
        schema, rules = base.fixture("heart_device")
        script = pg.emit(schema, rules)
        self.assertIn("CREATE TABLE exoapp_sys.queue_claims", script)
        self.assertIn("CREATE TRIGGER q0_queue AFTER INSERT OR UPDATE ON heart_app.outbox FOR EACH STATEMENT "
                      "EXECUTE FUNCTION exoapp_sys.queue_note();", script)
        self.assertNotIn("q0_queue AFTER INSERT OR UPDATE ON heart_app.rest", script)
        self.assertNotIn("pg_notify", script)  # PREPARE TRANSACTION refuses a transaction that ran NOTIFY
        self.assertEqual(pg.queue_channel("heart"), "exoapp_queue_heart")
        schema, rules = base.fixture("heart")  # no server function: nothing for a worker
        self.assertNotIn("queue_claims", pg.emit(schema, rules))

    def test_a_pending_condition_reads_the_apps_clock(self):
        class Due(Sender):
            PENDING = "status = 'queued' AND CURRENT_DATE >= DATE '2031-01-01'"
        schema, _ = base.fixture("heart_device")
        [b] = bind(schema, {"send_message": Due()})
        self.assertEqual(b.pending, "status = 'queued' AND (exoapp.now())::date >= DATE '2031-01-01'")


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Queue(base.Database):
    """heart.outbox as alice writes it through the agent's view, and send_message run by workers as heart_owner."""
    app, fixture_file, users = "heart", "heart_device", ("alice",)

    def worker(self, body: Sender, **kw) -> Worker:
        schema, _ = base.fixture("heart_device")
        w = Worker(base.make_conninfo(base.DSN, dbname=self.db), schema, bind(schema, {"send_message": body}),
                   backoff=0, **kw)
        self.open.append(w.conn)
        return w

    def add(self, *bodies: str) -> list[str]:
        values = ", ".join(f"('{b}')" for b in bodies)
        return [r[0] for r in self.run_as("alice", f"INSERT INTO heart.outbox (body) VALUES {values} RETURNING id")]

    def statuses(self) -> dict[str, tuple]:
        with self.admin() as c:
            return {r[0]: (r[1], r[2]) for r in c.execute("SELECT id, status, reason FROM heart_app.outbox")}

    def test_a_committed_row_is_sent_once_and_marked_sent(self):
        [mid] = self.add("hello coach")
        sender = Sender()
        w = self.worker(sender)
        self.assertEqual([(o.status, o.attempts) for o in w.run_once()], [("done", 1)])
        self.assertEqual(sender.sent, [mid])
        self.assertEqual(self.statuses(), {mid: ("sent", None)})
        self.assertEqual(w.run_once(), [])
        self.assertEqual(sender.sent, [mid])
        self.assertEqual(self.value("SELECT count(*) FROM exoapp_sys.queue_claims"), 0)

    def test_a_rolled_back_row_is_never_seen(self):
        sender = Sender()
        w = self.worker(sender)
        c = self.connect("alice")
        c.execute("INSERT INTO heart.outbox (body) VALUES ('draft')")
        self.assertEqual(w.run_once(), [])  # uncommitted: not visible to the worker
        c.rollback()
        self.assertEqual(w.run_once(), [])
        self.assertEqual((sender.tries, self.statuses()), (0, {}))

    def test_a_failing_sender_is_retried_then_marked_failed(self):
        [mid] = self.add("hello coach")
        sender = Sender(fail=99)
        out = self.worker(sender, attempts=3).run_once()
        self.assertEqual([(o.status, o.attempts) for o in out], [("failed", 3)])
        self.assertEqual(sender.tries, 3)
        self.assertEqual(self.statuses(), {mid: ("failed", "RuntimeError: the coach's mail server is down")})

        [other] = self.add("again")  # Permanent: no retry
        sender = Sender(fail=99, error=Permanent)
        out = self.worker(sender, attempts=3).run_once()
        self.assertEqual([(o.status, o.attempts) for o in out], [("failed", 1)])
        self.assertEqual(self.statuses()[other], ("failed", "the coach's mail server is down"))

        [late] = self.add("third")  # fails twice, then sends: done on the third try
        sender = Sender(fail=2)
        self.assertEqual([(o.status, o.attempts) for o in self.worker(sender, attempts=3).run_once()], [("done", 3)])
        self.assertEqual(self.statuses()[late], ("sent", None))

    def test_a_restart_resumes_a_row_left_without_an_outcome(self):
        [mid] = self.add("hello coach")
        crashed = self.worker(Sender(), lease=0.5)
        [b] = crashed.bindings
        self.assertTrue(crashed._claim(b, crashed._pending_keys(b)[0]))  # claimed, then stopped before any outcome
        crashed.close()
        sender = Sender()
        restarted = self.worker(sender, lease=0.5)
        self.assertEqual(restarted.run_once(), [])  # the lease still holds the row
        time.sleep(0.7)
        self.assertEqual([o.status for o in restarted.run_once()], ["done"])
        self.assertEqual((sender.sent, self.statuses()), ([mid], {mid: ("sent", None)}))

    def test_two_workers_do_not_send_one_row_twice(self):
        ids = self.add(*[f"message {i}" for i in range(6)])
        sender = Sender(delay=0.2)  # shared: it counts every send of both workers
        workers = [self.worker(sender), self.worker(sender)]
        threads = [threading.Thread(target=w.run_once) for w in workers]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(sorted(sender.sent), sorted(ids))
        self.assertEqual(len(sender.sent), len(set(sender.sent)))
        self.assertEqual({s for s, _ in self.statuses().values()}, {"sent"})

    def agent(self, device) -> AgentInterface:
        schema, rules = base.fixture("heart_device")
        conninfo = base.make_conninfo(base.DSN, dbname=self.db, user=pg.role_name(self.app, "alice"))
        iface = AgentInterface(conninfo, schema, rules, device=device, device_wait=2.0)
        self.open.append(iface.conn)
        return iface

    def wait_for(self, sender: Sender, n: int, seconds: float = 5.0) -> None:
        deadline = time.monotonic() + seconds
        while len(sender.sent) < n and time.monotonic() < deadline:
            time.sleep(0.05)

    def test_a_commit_through_the_agent_interface_wakes_a_serving_worker(self):
        sender = Sender()
        w = self.worker(sender)
        stop = threading.Event()
        t = threading.Thread(target=w.serve, kwargs={"stop": stop, "poll": 60.0})
        t.start()
        try:
            time.sleep(0.3)  # the worker is listening
            [row] = self.agent(lambda changes: True).apis.sql.execute(
                "INSERT INTO heart.outbox (body) VALUES ('hello coach') RETURNING id")
            self.wait_for(sender, 1)
            self.assertEqual(sender.sent, [row["id"]])  # well before the 60 s poll: the NOTIFY after the commit
        finally:
            stop.set()
            t.join(5)
        self.assertFalse(t.is_alive())

    def test_a_message_queued_with_a_rest_change_waits_for_the_device(self):
        # The paper's Section 5 request: extend the rest and queue the coach's message in one transaction. The transaction is
        # prepared until the device answers (agent_interface.py), so the message reaches the worker only if the
        # device extended the rest.
        sender = Sender()
        w = self.worker(sender)
        stop = threading.Event()
        t = threading.Thread(target=w.serve, kwargs={"stop": stop, "poll": 60.0})
        t.start()
        try:
            time.sleep(0.3)
            sql = self.agent(lambda changes: True).apis.sql
            sql.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T00:10:00Z')")
            for stmt in ("BEGIN", "UPDATE heart.rest SET ends_at = '2026-01-01T00:10:30Z'",
                         "INSERT INTO heart.outbox (body) VALUES ('the rest got 30 s longer')"):
                sql.execute(stmt)
            self.assertEqual(sql.execute("COMMIT"), {"transaction": "committed", "device": "applied"})
            self.wait_for(sender, 1)
            self.assertEqual(len(sender.sent), 1)

            refusing = self.agent(lambda changes: (False, "the rest already ended")).apis.sql
            for stmt in ("BEGIN", "UPDATE heart.rest SET ends_at = '2026-01-01T00:11:00Z'",
                         "INSERT INTO heart.outbox (body) VALUES ('and another 30 s')"):
                refusing.execute(stmt)
            with self.assertRaises(SQLError) as cm:
                refusing.execute("COMMIT")
            self.assertIn("the rest already ended", str(cm.exception))
            self.assertEqual(w.run_once(), [])  # the message was rolled back with the rest change
            self.assertEqual(len(sender.sent), 1)
            self.assertEqual(self.value("SELECT count(*) FROM heart_app.outbox"), 1)
        finally:
            stop.set()
            t.join(5)

    def test_an_outcome_a_state_constraint_refuses_is_not_written(self):
        [mid] = self.add("hello coach")

        class Blanker(Sender):
            def run(self, row):
                super().run(row)
                return {"status": "sent", "body": ""}  # outbox.S1: body is not empty
        out = self.worker(Blanker()).run_once()
        self.assertEqual([o.status for o in out], ["unrecorded"])
        self.assertIn("outbox.S1", out[0].reason)
        self.assertEqual(self.statuses(), {mid: ("queued", None)})

    def test_a_body_reads_other_rows_and_writes_others_with_its_outcome(self):
        # a webhook body reads the webhook's url and secret, and a failed try adds an attempt row with the outcome
        [mid] = self.add("hello coach")
        with self.admin() as c:
            c.execute("CREATE TABLE heart_app.sent_log (outbox_id text, body text)")
            c.execute("ALTER TABLE heart_app.sent_log OWNER TO heart_owner")  # the app's tables are the owner's

        class Logger(Sender):
            def run(self, row, db):
                [got] = db.query(f"SELECT body FROM {db.base}.outbox WHERE id = %s", [row["id"]])
                return {"columns": {"status": "sent"},
                        "also": [(f"INSERT INTO {db.base}.sent_log VALUES (%s, %s)", [row["id"], got["body"]])]}
        out = self.worker(Logger()).run_once()
        self.assertEqual([o.status for o in out], ["done"], [o.reason for o in out])
        self.assertEqual(self.statuses(), {mid: ("sent", None)})
        self.assertEqual(self.value("SELECT body FROM heart_app.sent_log WHERE outbox_id = '%s'" % mid), "hello coach")

        [again] = self.add("refused")

        class Refused(Sender):
            def run(self, row):
                return {"columns": {"status": "sent", "body": ""},  # outbox.S1 refuses: the other write goes too
                        "also": [("INSERT INTO heart_app.sent_log VALUES (%s, 'x')", [row["id"]])]}
        out = self.worker(Refused()).run_once()
        self.assertEqual([o.status for o in out], ["unrecorded"])
        self.assertEqual(self.value("SELECT count(*) FROM heart_app.sent_log WHERE outbox_id = '%s'" % again), 0)

    def test_a_body_reads_the_apps_clock_however_its_sql_asks(self):
        # frozen five years on: the row is due only by the app's clock, and what the body reads and writes, in its
        # queries, its outcome's other writes and its failed outcome, is that moment
        [due, failing] = self.add("hello coach", "fail")
        with self.admin() as c:
            c.execute("INSERT INTO exoapp_sys.clock VALUES ('2031-03-01 10:00:00+00')")
            c.execute("CREATE TABLE heart_app.sent_log (outbox_id text, day date)")
            c.execute("ALTER TABLE heart_app.sent_log OWNER TO heart_owner")

        class Dated(Sender):
            PENDING = "status = 'queued' AND CURRENT_DATE >= DATE '2031-01-01'"

            def run(self, row, db):
                if row["body"] == "fail":
                    raise Permanent("no coach")
                [today] = db.query("SELECT CURRENT_DATE AS d")
                return {"columns": {"status": "sent", "reason": str(today["d"])},
                        "also": [(f"INSERT INTO {db.base}.sent_log VALUES (%s, CURRENT_DATE)", [row["id"]])]}

            def failed(self, reason, row, db):
                return {"status": "failed", "reason": str(db.query("SELECT LOCALTIMESTAMP(0) AS t")[0]["t"])}
        out = self.worker(Dated()).run_once()
        self.assertEqual(sorted(o.status for o in out), ["done", "failed"], [o.reason for o in out])
        self.assertEqual(self.statuses(), {due: ("sent", "2031-03-01"), failing: ("failed", "2031-03-01 10:00:00")})
        self.assertEqual(str(self.value("SELECT day FROM heart_app.sent_log")), "2031-03-01")


if __name__ == "__main__":
    unittest.main()
