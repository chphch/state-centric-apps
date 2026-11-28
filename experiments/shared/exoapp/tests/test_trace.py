"""Tests of the trace (trace.py, rewind.py, and pg.emit(trace=True); README.md, section trace). Offline: with the trace off
the script is the one it was before the trace existed (golden digests of every fixture's script, fixtures/pg/
emit_sha256.json), the trace's helpers read what a refusal carries, rule versions follow the rule. On a real PostgreSQL
16, as test_pg.py runs them (EXOAPP_PG_DSN, a throwaway superuser of a server started with -c
max_prepared_transactions=20): what a statement leaves in the trace file (the rules it met with the rows looked at and
worked on, the rows it changed and who wrote each column), a refusal that rolls back keeps what the transaction tried,
transactions that overlapped, the device's answer and what it said it did, a commit-time trigger, hidden columns never
written, the same scenario with the trace off and on answers the same, and the state before a request rebuilt from the
trace equals the state the request started from.

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      uv run --no-project --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/exoapp/tests \\
      -p 'test_trace.py'

If a change to pg.emit legitimately changes the script of a fixture with the trace off, regenerate the digests of
fixtures/pg/emit_sha256.json in the same commit and say why: a first experiment's app is registered before it runs, and
the script is part of what is registered.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
import test_pg as base  # noqa: E402  (its Database harness; bound as a module so its tests are not collected twice)
import test_server as srv  # noqa: E402  (likewise)
from exoapp import pg, rewind  # noqa: E402
from exoapp import trace as tracing  # noqa: E402
from exoapp.agent_interface import AgentInterface, DeviceAnswer, SQLError  # noqa: E402

GOLDEN = json.loads((base.FIX / "emit_sha256.json").read_text(encoding="utf-8"))


def script_digest(app: str, **kw) -> str:
    schema, rules = base.fixture(app)
    return hashlib.sha256(pg.emit(schema, rules, **kw).encode()).hexdigest()


class Offline(unittest.TestCase):
    def test_with_the_trace_off_every_fixture_builds_the_script_it_built_before(self):
        for app in ("heart", "heart_device", "sns", "club", "ledger", "journal"):
            self.assertEqual(script_digest(app), GOLDEN[app], app)
            self.assertEqual(script_digest(app, trace=False), GOLDEN[app], app)
        self.assertEqual(script_digest("heart", base="heart_port", create=False, owner="heart_owner"),
                         GOLDEN["heart-port"])

    def test_the_script_without_the_trace_holds_nothing_of_it(self):
        schema, rules = base.fixture("heart")
        off, on = pg.emit(schema, rules), pg.emit(schema, rules, trace=True)
        for needle in ("tr_count", "tr_row", "exoapp.trw", "a001_trace", "exoapp-trace"):
            self.assertNotIn(needle, off)
            self.assertIn(needle, on)

    def test_a_before_part_has_a_twin_before_it_and_a_recorder_after_it(self):
        schema, rules = base.fixture("heart")
        script = pg.emit(schema, rules, trace=True)
        look = script.index('CREATE TRIGGER "t_sets_t1_1!" BEFORE UPDATE OF completed ON heart_app.sets')
        part = script.index('CREATE TRIGGER "t_sets_t1_1$" BEFORE UPDATE OF completed ON heart_app.sets')
        post = script.index('CREATE TRIGGER "t_sets_t1_1%" BEFORE UPDATE OF completed ON heart_app.sets')
        self.assertLess(look, part)
        self.assertLess(part, post)
        self.assertNotIn("WHEN", script[look:part].split("EXECUTE FUNCTION")[0])
        self.assertIn("WHEN (OLD.completed = 0 AND NEW.completed = 1)", script[part:post])
        self.assertTrue(sorted(["t_sets_t1_1!", "t_sets_t1_1$", "t_sets_t1_1%", "t_sets_t1_10$"]) ==
                        ["t_sets_t1_1!", "t_sets_t1_1$", "t_sets_t1_1%", "t_sets_t1_10$"])  # the order the names rely on

    def test_a_refusal_carries_its_counters_and_the_agent_never_reads_them(self):
        payload = {"counts": {"sets.A2": {"n": 1, "seen": 1, "did": 0}}, "changes": []}
        detail = "sets.A2: the user adds ...\n" + tracing.MARKER + json.dumps(payload)
        self.assertEqual(tracing.split_marker(detail), ("sets.A2: the user adds ...", payload))
        self.assertEqual(tracing.split_marker("plain"), ("plain", None))
        self.assertEqual(tracing.split_marker(None), (None, None))

    def test_errors_are_described_by_what_they_name(self):
        e = tracing.describe_error("42501", "sets.A2, sets.A3: the user may not add this row of heart.sets", "x")
        self.assertEqual((e["kind"], e["rules"]), ("access", ["sets.A2", "sets.A3"]))
        e = tracing.describe_error("42501", "no access sentence of heart.workouts lets the user delete rows", None)
        self.assertEqual((e["kind"], e["rules"]), ("access", []))
        e = tracing.describe_error("23514", "across.S1: ... | sets.S1: ...",
                                   "rows newly breaking it: across.S1: rows a, b and 3 more; sets.S1: rows c")
        self.assertEqual(e["kind"], "state constraint")
        self.assertEqual(e["violations"], [{"rule": "across.S1", "rows": ["a", "b"], "more": 3},
                                           {"rule": "sets.S1", "rows": ["c"], "more": 0}])
        e = tracing.describe_error("23514", 'new row violates check constraint "x"', "detail", "x")
        self.assertEqual(e["kind"], "database")
        self.assertEqual(tracing.describe_error("40001", "could not serialize", None)["kind"], "concurrency")

    def test_a_rule_has_a_version_that_follows_its_sentence_and_its_translation(self):
        schema, rules = base.fixture("heart")
        v = tracing.rule_versions(schema, rules)
        self.assertEqual(v, tracing.rule_versions(schema, rules))
        self.assertTrue({"sets.T1", "sets.A2", "sets.S1", "across.S1"} <= set(v))
        fixed = base.fixture("heart", {"sets.T1": {"trigger": [
            {"timing": "before", "events": ["update"], "of": ["completed"],
             "when": "OLD.completed = 0 AND NEW.completed = 1 AND true", "body": "NEW.completed_at := now()::text;"}]}})
        w = tracing.rule_versions(*fixed)
        self.assertNotEqual(w["sets.T1"], v["sets.T1"])
        self.assertEqual({k: x for k, x in w.items() if k != "sets.T1"}, {k: x for k, x in v.items() if k != "sets.T1"})

    def test_a_report_finds_its_transaction_by_user_and_time(self):
        events = [{"kind": "transaction", "phase": "begin", "txn": "a", "user": "alice", "t": "2026-11-27T10:00:00+09:00"},
                  {"kind": "transaction", "phase": "end", "txn": "a", "t": "2026-11-27T10:00:05+09:00"},
                  {"kind": "transaction", "phase": "begin", "txn": "b", "user": "alice", "t": "2026-11-27T10:01:00+09:00"},
                  {"kind": "transaction", "phase": "end", "txn": "b", "t": "2026-11-27T10:01:02+09:00"},
                  {"kind": "transaction", "phase": "begin", "txn": "c", "user": "bob", "t": "2026-11-27T10:00:01+09:00"}]
        self.assertEqual(tracing.find_transaction(events, "alice", "2026-11-27T10:00:03+09:00"), "a")
        self.assertEqual(tracing.find_transaction(events, "alice", "2026-11-27T10:00:30+09:00"), "a")  # the last before
        self.assertEqual(tracing.find_transaction(events, "alice", "2026-11-27T10:01:01+09:00"), "b")
        self.assertEqual(tracing.find_transaction(events, "bob", "2026-11-27T10:05:00+09:00"), "c")
        self.assertIsNone(tracing.find_transaction(events, "alice", "2026-11-27T09:59:00+09:00"))


class FakeDevice:
    def __init__(self, answer=True, delay: float = 0.0):
        self.answer, self.delay, self.calls = answer, delay, []

    def __call__(self, changes):
        self.calls.append(changes)
        if self.delay:
            time.sleep(self.delay)
        return self.answer


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Traced(base.Database):
    """A database built with the trace on and agent interfaces that write it."""
    trace_on = True
    app, users, seed = "heart", ("alice", "bob"), base.HEART_SEED

    def setUp(self):
        self.db = f"exoapp_test_{self.app}_{uuid.uuid4().hex[:8]}"
        with base.psycopg.connect(base.DSN, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {self.db}")
        self.schema, self.rules = base.fixture(self.fixture_file or self.app, self.patch)
        with self.admin() as c:
            c.execute(pg.emit(self.schema, self.rules, trace=self.trace_on))
            for u in self.users:
                c.execute(pg.user_sql(self.app, u))
            self.load(self.seed)
        self.open: list = []
        self.tmp = Path(tempfile.mkdtemp(prefix="exoapp-trace-"))
        self.path = self.tmp / "trace.jsonl"
        self.sink = tracing.Sink(self.path)
        self.sink.bind(self.schema, self.rules)
        self.interfaces: list[AgentInterface] = []

    def tearDown(self):
        for i in self.interfaces:
            try:
                i.close()
            except Exception:  # noqa: BLE001 - closed already
                pass
        super().tearDown()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def iface(self, user: str, device=None, wait: float = 5.0, session: str = "s", traced: bool = True):
        info = base.make_conninfo(base.DSN, dbname=self.db, user=pg.role_name(self.app, user))
        kw = {"device": device or FakeDevice(), "device_wait": wait} if self.rules_follow() else {}
        i = AgentInterface(info, self.schema, self.rules, trace=self.sink.context(user, session) if traced else None, **kw)
        self.interfaces.append(i)
        return i

    def rules_follow(self) -> bool:
        from exoapp.agent_interface import device_tables
        return bool(device_tables(self.schema))

    def events(self) -> list[dict]:
        return tracing.read(self.path)

    def statements(self) -> list[dict]:
        return [e for e in self.events() if e["kind"] == "statement"]

    def ends(self) -> list[dict]:
        return [e for e in self.events() if e["kind"] == "transaction" and e["phase"] == "end"]

    @staticmethod
    def rule(event: dict, rid: str, part: int | None = None) -> tuple[int, int] | None:
        for r in event["rules"]:
            if r["rule"] == rid and r.get("part") == part:
                return r["looked_at"], r["worked_on"]
        return None


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Statements(Traced):
    def test_a_statement_leaves_its_rules_its_changes_and_who_wrote_each_column(self):
        sql = self.iface("alice").apis.sql
        sql.execute("UPDATE heart.sets SET completed = 1 WHERE id = 's_bench1'")
        sql.execute("SELECT id, reps FROM heart.sets ORDER BY id")
        st, read = self.statements()
        self.assertEqual((read["rows_returned"], read["rows"][0], read["n"]), (3, {"id": "s_bench1", "reps": 8}, 1))
        self.assertEqual((st["user"], st["session"], st["ok"], st["rows_changed"], st["n"]), ("alice", "s", True, 1, 1))
        self.assertEqual(self.rule(st, "sets.A2"), (1, 1))
        self.assertEqual(self.rule(st, "sets.T1", 1), (1, 1))
        [ch] = st["changes"]
        self.assertEqual((ch["table"], ch["op"]), ("heart.sets", "update"))
        self.assertEqual((ch["old"]["completed"], ch["new"]["completed"]), (0, 1))
        self.assertEqual(ch["by"], {"statement": ["completed"], "sets.T1#1": ["completed_at"]})
        self.assertEqual(ch["versions"], {"sets.T1#1": self.sink.versions["sets.T1"]})
        end = self.ends()[0]
        self.assertEqual((end["outcome"], end["committed"], end["statements"]), ("committed", True, 1))
        # at COMMIT the constraints that read sets were checked: looked at the rows breaking them, none newly
        self.assertEqual(self.rule(end["commit"], "across.S1"), (0, 0))
        self.assertEqual(self.rule(end["commit"], "sets.S1"), (0, 0))

    def test_a_trigger_whose_when_is_false_is_looked_at_and_not_worked_on(self):
        sql = self.iface("alice").apis.sql
        sql.execute("UPDATE heart.sets SET completed = 1 WHERE id = 's_plank1'")  # ticked already: WHEN is false
        [st] = self.statements()
        self.assertEqual(self.rule(st, "sets.T1", 1), (1, 0))
        self.assertEqual(self.rule(st, "sets.A2"), (1, 1))
        self.assertEqual(st["changes"], [])  # nothing changed, so there is no change
        self.assertEqual({r["kind"] for r in self.ends()[0]["commit"]["rules"]}, {"constraint"})  # only the checks

    def test_a_trigger_of_another_event_is_not_looked_at(self):
        sql = self.iface("alice").apis.sql
        sql.execute("UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'")  # sets.T1 is UPDATE OF completed
        [st] = self.statements()
        self.assertIsNone(self.rule(st, "sets.T1", 1))
        self.assertEqual(self.rule(st, "sets.A2"), (1, 1))
        self.assertEqual(st["changes"][0]["by"], {"statement": ["reps"]})

    def test_a_before_insert_trigger_is_the_writer_of_the_columns_it_fills(self):
        sql = self.iface("alice").apis.sql
        sql.execute("INSERT INTO heart.exercises (name, kind) VALUES ('curl', 'barbell')")
        [st] = self.statements()
        self.assertEqual(self.rule(st, "exercises.T1", 1), (1, 1))
        [ch] = st["changes"]
        self.assertEqual(ch["op"], "insert")
        # the key column the app sets fills itself in a new app (main 5f7c2214), so the trigger writes only user_id
        self.assertIn("user_id", ch["by"]["exercises.T1#1"])
        self.assertTrue(set(ch["by"]["exercises.T1#1"]) <= {"id", "user_id"})
        self.assertTrue({"kind", "name"} <= set(ch["by"]["statement"]))  # a filled key column is the statement's too

    def test_a_rows_a_statement_does_not_reach_are_looked_at_by_nobody(self):
        sql = self.iface("alice").apis.sql
        sql.execute("UPDATE heart.sets SET completed = 1 WHERE id = 's_squat1'")  # bob's: A1 hides it, 0 rows
        [st] = self.statements()
        self.assertEqual(st["rows_changed"], 0)
        self.assertEqual(st["rules"], [])
        self.assertEqual(st["changes"], [])

    def test_an_access_refusal_keeps_the_sentences_that_looked_at_the_row(self):
        sql = self.iface("alice").apis.sql
        with self.assertRaises(SQLError) as cm:
            sql.execute("INSERT INTO heart.sets (exercise_id, weight) VALUES ('we_squat', 1)")
        self.assertNotIn("exoapp-trace", str(cm.exception))
        [st] = self.statements()
        self.assertFalse(st["ok"])
        self.assertEqual((st["error"]["kind"], st["error"]["sqlstate"], st["error"]["rules"]),
                         ("access", "42501", ["sets.A2"]))
        self.assertEqual(self.rule(st, "sets.A2"), (1, 0))
        [end] = self.ends()
        self.assertEqual((end["outcome"], end["committed"]), ("rolled_back", False))
        self.assertEqual(self.value("SELECT count(*) FROM heart_app.sets"), 4)

    def test_a_refused_commit_keeps_what_the_transaction_tried_and_the_rows_that_broke_the_rule(self):
        sql = self.iface("alice").apis.sql
        sql.execute("BEGIN")
        sql.execute("UPDATE heart.sets SET weight = 61 WHERE id = 's_bench1'")
        sql.execute("UPDATE heart.sets SET completed = 1, reps = 5 WHERE id = 's_bench2'")
        with self.assertRaises(SQLError) as cm:
            sql.execute("COMMIT")
        self.assertNotIn("exoapp-trace", str(cm.exception))
        self.assertIn("across.S1", str(cm.exception))
        first, second = self.statements()
        self.assertEqual(first["changes"][0]["new"]["weight"], 61)
        self.assertEqual(second["changes"][0]["by"]["sets.T1#1"], ["completed_at"])
        [end] = self.ends()
        self.assertEqual((end["outcome"], end["committed"], end["statements"]), ("refused_at_commit", False, 2))
        self.assertEqual(end["error"]["kind"], "state constraint")
        self.assertEqual(end["error"]["violations"], [{"rule": "across.S1", "rows": ["s_bench2"], "more": 0}])
        self.assertEqual(self.rule(end["commit"], "across.S1"), (1, 1))  # one row breaks it, newly
        self.assertEqual(self.rule(end["commit"], "sets.S1"), (0, 0))
        self.assertEqual(self.value("SELECT weight FROM heart_app.sets WHERE id = 's_bench1'"), 60)

    def test_a_failed_statement_and_the_rollback_that_follows_are_one_transaction(self):
        sql = self.iface("alice").apis.sql
        sql.execute("BEGIN")
        sql.execute("UPDATE heart.sets SET reps = 7 WHERE id = 's_bench1'")
        with self.assertRaises(SQLError):
            sql.execute("UPDATE heart.sets SET exercise_id = 'we_squat' WHERE id = 's_bench1'")
        with self.assertRaises(SQLError):
            sql.execute("SELECT 1")
        sql.execute("ROLLBACK")
        s1, s2, s3 = self.statements()
        self.assertEqual([s["ok"] for s in (s1, s2, s3)], [True, False, False])
        self.assertEqual(s2["error"]["rules"], ["sets.A2"])
        [end] = self.ends()
        self.assertEqual((end["outcome"], end["statements"]), ("rolled_back", 3))
        self.assertEqual(end["error"]["rules"], ["sets.A2"])

    def test_what_the_interface_refuses_before_the_database_is_in_the_trace_too(self):
        sql = self.iface("alice").apis.sql
        with self.assertRaises(SQLError):
            sql.execute("SET search_path = public")
        [st] = self.statements()
        self.assertEqual((st["ok"], st["error"]["kind"], st["txn"]), (False, "interface", None))

    def test_transactions_that_ran_at_the_same_time_know_each_other(self):
        a, b = self.iface("alice", session="a").apis.sql, self.iface("alice", session="b").apis.sql
        a.execute("BEGIN")
        b.execute("BEGIN")
        a.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:01:30Z')")
        b.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:02:00Z')")
        for s in (a, b):
            try:
                s.execute("COMMIT")
            except SQLError:
                pass
        begins = {e["session"]: e for e in self.events() if e["kind"] == "transaction" and e["phase"] == "begin"}
        ends = {e["session"]: e for e in self.ends()}
        self.assertEqual(begins["a"]["concurrent"], [])
        self.assertEqual(begins["b"]["concurrent"], [begins["a"]["txn"]])
        self.assertEqual(ends["a"]["overlapped"], [begins["b"]["txn"]])
        self.assertEqual(ends["b"]["overlapped"], [begins["a"]["txn"]])
        self.assertEqual(sorted(e["outcome"] for e in ends.values()), ["committed", "refused_at_commit"])
        [lost] = [e for e in ends.values() if e["outcome"] == "refused_at_commit"]
        self.assertEqual(lost["error"]["kind"], "concurrency")
        self.assertEqual(lost["error"]["sqlstate"], "40001")

    def test_the_documentation_the_agent_had_is_named_by_its_sha256(self):
        doc = self.tmp / "agent_description.md"
        doc.write_text("the state documentation", encoding="utf-8")
        sink = tracing.Sink(self.tmp / "other.jsonl", documentation=doc)
        sink.bind(self.schema, self.rules)
        info = base.make_conninfo(base.DSN, dbname=self.db, user=pg.role_name(self.app, "alice"))
        i = AgentInterface(info, self.schema, self.rules, trace=sink.context("alice", "s"), device=FakeDevice(),
                           device_wait=5.0)
        self.interfaces.append(i)
        i.execute("SELECT 1 AS one")
        [begin] = [e for e in tracing.read(self.tmp / "other.jsonl") if e.get("phase") == "begin"]
        self.assertEqual(begin["documentation"]["sha256"], hashlib.sha256(b"the state documentation").hexdigest())
        doc.write_text("a newer one", encoding="utf-8")
        time.sleep(0.01)
        import os
        os.utime(doc, (time.time() + 5, time.time() + 5))
        i.execute("SELECT 1 AS one")
        begins = [e for e in tracing.read(self.tmp / "other.jsonl") if e.get("phase") == "begin"]
        self.assertEqual(begins[1]["documentation"]["sha256"], hashlib.sha256(b"a newer one").hexdigest())


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Hidden(Traced):
    app, users, seed = "sns", ("alice", "bob"), base.SNS_SEED

    def test_a_hidden_column_is_never_written(self):
        sql = self.iface("alice").apis.sql
        sql.execute("UPDATE sns.users SET name = 'Alicia' WHERE id = 'alice'")
        [ch] = self.statements()[0]["changes"]
        self.assertEqual(ch["new"], {"id": "alice", "name": "Alicia"})
        self.assertNotIn("h1", self.path.read_text(encoding="utf-8"))
        self.assertNotIn("password_hash", self.path.read_text(encoding="utf-8").replace('"sql"', ""))


    def test_an_after_trigger_is_the_writer_of_the_rows_it_changes_and_comes_after_the_change_that_fired_it(self):
        sql = self.iface("alice").apis.sql
        sql.execute("INSERT INTO sns.likes (post_id) VALUES (1)")
        [st] = self.statements()
        like, post = st["changes"]
        self.assertEqual((like["table"], like["op"]), ("sns.likes", "insert"))
        self.assertEqual(like["by"], {"statement": ["post_id"], "likes.T1#1": ["user_id"]})
        self.assertEqual((post["table"], post["op"], post["by"]), ("sns.posts", "update", {"likes.T1#2": ["like_count"]}))
        self.assertEqual((post["old"]["like_count"], post["new"]["like_count"]), (0, 1))
        self.assertEqual(self.rule(st, "likes.T1", 1), (1, 1))
        self.assertEqual(self.rule(st, "likes.T1", 2), (1, 1))
        self.assertEqual(self.rule(st, "likes.T2", 1), None)  # a delete trigger: no delete here
        sql.execute("DELETE FROM sns.likes WHERE post_id = 1")
        undo = self.statements()[1]
        self.assertEqual(self.rule(undo, "likes.T2", 1), (1, 1))
        self.assertEqual([c["by"] for c in undo["changes"]], [{"statement": ["post_id", "user_id"]}, {"likes.T2#1": ["like_count"]}])


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Device(Traced):
    fixture_file, users = "heart_device", ("alice",)
    seed = "INSERT INTO heart_app.rest VALUES ('r1', 'alice', '2026-01-01T10:01:00Z');"

    @classmethod
    def setUpClass(cls):
        with base.psycopg.connect(base.DSN, autocommit=True) as c:
            if str(c.execute("SHOW max_prepared_transactions").fetchone()[0]) == "0":
                raise unittest.SkipTest("the server has max_prepared_transactions = 0")

    def extend(self, sql) -> None:
        sql.execute("BEGIN")
        sql.execute("UPDATE heart.rest SET ends_at = '2026-01-01T10:01:30Z' WHERE user_id = me()")
        sql.execute("INSERT INTO heart.outbox (body) VALUES ('rest extended by 30 s')")

    def test_what_the_device_was_sent_and_what_it_answered_and_said_it_did(self):
        sql = self.iface("alice", FakeDevice(DeviceAnswer(True, None, "moved the alarm to 10:01:30"))).apis.sql
        self.extend(sql)
        sql.execute("COMMIT")
        [end] = self.ends()
        self.assertEqual((end["outcome"], end["committed"]), ("committed", True))
        self.assertEqual((end["device"]["result"], end["device"]["did"]), ("applied", "moved the alarm to 10:01:30"))
        [sent] = end["device"]["sent"]
        self.assertEqual((sent["table"], sent["new"]["ends_at"]), ("heart.rest", "2026-01-01T10:01:30Z"))
        self.assertIsInstance(end["device"]["ms"], int)
        self.assertEqual(end["queued"], ["outbox"])
        written = [(c["table"], c["by"]) for s in self.statements() for c in s["changes"]]
        self.assertIn(("heart.rest", {"statement": ["ends_at"]}), written)

    def test_a_tuple_answer_may_carry_what_the_code_did(self):
        sql = self.iface("alice", FakeDevice((True, None, {"alarm": "10:01:30"}))).apis.sql
        self.extend(sql)
        sql.execute("COMMIT")
        self.assertEqual(self.ends()[0]["device"]["did"], {"alarm": "10:01:30"})

    def test_a_device_that_refuses_or_stays_silent_turns_the_transaction_back(self):
        sql = self.iface("alice", FakeDevice(DeviceAnswer(False, "the rest already ended")), session="r").apis.sql
        self.extend(sql)
        with self.assertRaises(SQLError):
            sql.execute("COMMIT")
        sql = self.iface("alice", FakeDevice(True, delay=2.0), wait=0.3, session="n").apis.sql
        self.extend(sql)
        with self.assertRaises(SQLError):
            sql.execute("COMMIT")
        refused, silent = self.ends()
        self.assertEqual((refused["outcome"], refused["device"]["result"], refused["device"]["reason"]),
                         ("device_rejected", "refused", "the rest already ended"))
        self.assertEqual((silent["outcome"], silent["device"]["result"]), ("device_rejected", "no_answer"))
        self.assertGreaterEqual(silent["device"]["ms"], 250)
        self.assertEqual(self.value("SELECT ends_at FROM heart_app.rest WHERE id = 'r1'"), "2026-01-01T10:01:00Z")

    def test_a_constraint_refusal_never_reaches_the_device_and_the_trace_says_so(self):
        device = FakeDevice(True)
        sql = self.iface("alice", device).apis.sql
        sql.execute("BEGIN")
        sql.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:05:00Z')")
        with self.assertRaises(SQLError):
            sql.execute("COMMIT")
        [end] = self.ends()
        self.assertEqual((end["outcome"], end["error"]["rules"]), ("refused_at_commit", ["rest.S1"]))
        self.assertNotIn("device", end)
        self.assertEqual(device.calls, [])


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class CommitTrigger(Traced):
    """A trigger run at COMMIT writes what no statement wrote: its rows have its rule as their writer."""
    app, fixture_file, users, seed = "journal", "journal", ("alice",), base.JOURNAL_SEED

    @classmethod
    def setUpClass(cls):
        Device.setUpClass()

    def test_what_a_commit_time_trigger_wrote_is_in_the_transaction_end(self):
        sql = self.iface("alice").apis.sql
        sql.execute("BEGIN")
        sql.execute("INSERT INTO journal.lines VALUES ('l2', 'e_alice', 50)")
        sql.execute("COMMIT")
        [st] = self.statements()
        self.assertEqual(self.rule(st, "lines.T1", 1), (1, 0))  # a row change that could queue a unit, no unit run yet
        [end] = self.ends()
        self.assertEqual(self.rule(end["commit"], "lines.T1", 1), (0, 1))  # the unit ran
        self.assertEqual(self.rule(end["commit"], "entries.T1", 1)[1], 1)
        writers = {w for c in end["commit"]["changes"] for w in c["by"]}
        self.assertIn("entries.T1#1", writers)
        self.assertTrue(any(c["table"] == "journal.entries" and c["by"].get("entries.T1#1") for c in
                            end["commit"]["changes"]))
        self.assertEqual(self.value("SELECT total FROM journal_app.entries WHERE id = 'e_alice'"), 80)

    def test_the_state_before_a_request_includes_undoing_what_the_commit_time_trigger_wrote(self):
        def state(db):
            with base.psycopg.connect(base.make_conninfo(base.DSN, dbname=db), autocommit=True) as c:
                return [c.execute(f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text), '[]') "
                                  f"FROM journal_app.{t} t").fetchone()[0] for t in ("entries", "lines", "focus")]
        before = state(self.db)
        sql = self.iface("alice").apis.sql
        sql.execute("BEGIN")
        sql.execute("INSERT INTO journal.lines VALUES ('l2', 'e_alice', 50)")
        sql.execute("COMMIT")
        self.assertNotEqual(state(self.db), before)
        txn = next(e["txn"] for e in self.events() if e.get("phase") == "begin")
        self.interfaces[0].close()
        target = f"exoapp_test_rewind_{uuid.uuid4().hex[:8]}"
        try:
            report = rewind.restore_before(base.DSN, self.db, target, self.events(), txn, self.schema, self.rules)
            self.assertEqual(report["mismatches"], [])
            self.assertEqual(state(target), before)
        finally:
            with base.psycopg.connect(base.DSN, autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {target} WITH (FORCE)")


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Same(Traced):
    """The trace off, and the trace on, answer a scenario in the same words and leave the same rows."""

    SCENARIO = [
        "SELECT id FROM heart.sets ORDER BY id",
        "UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'",
        "UPDATE heart.sets SET completed = 1 WHERE id = 's_bench1' RETURNING completed",
        "INSERT INTO heart.sets (exercise_id, weight) VALUES ('we_squat', 1)",  # refused by sets.A2
        "UPDATE heart.sets SET completed = 1, reps = 5 WHERE id = 's_bench2'",  # refused at COMMIT by across.S1
        "DELETE FROM heart.workouts WHERE id = 'w_a'",  # no sentence
        "BEGIN", "UPDATE heart.sets SET reps = 3 WHERE id = 's_bench1'", "ROLLBACK",
        "SELECT reps FROM heart.sets WHERE id = 's_bench1'",
        "BEGIN", "UPDATE heart.sets SET weight = 70 WHERE id = 's_bench1'", "COMMIT",
    ]

    def build(self, trace: bool) -> str:
        db = f"exoapp_test_same_{uuid.uuid4().hex[:8]}"
        with base.psycopg.connect(base.DSN, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {db}")
        self.extra = getattr(self, "extra", []) + [db]
        with base.psycopg.connect(base.make_conninfo(base.DSN, dbname=db), autocommit=True) as c:
            c.execute(pg.emit(self.schema, self.rules, trace=trace))
            c.execute(pg.user_sql(self.app, "alice"))
            c.execute("SET session_replication_role = replica;\n" + base.HEART_SEED)
            # Both databases stop their clock at one instant: a trigger stamps now() (sets.T1's completed_at),
            # and the two scenarios run a moment apart, so an unfrozen clock made the rows differ by a second.
            c.execute("INSERT INTO exoapp_sys.clock VALUES ('2026-11-24 10:00:00+00')")
        return db

    def tearDown(self):
        super().tearDown()
        with base.psycopg.connect(base.DSN, autocommit=True) as c:
            for db in getattr(self, "extra", []):
                c.execute(f"DROP DATABASE {db} WITH (FORCE)")

    def observe(self, db: str, traced: bool) -> tuple[list, object]:
        info = base.make_conninfo(base.DSN, dbname=db, user=pg.role_name(self.app, "alice"))
        i = AgentInterface(info, self.schema, self.rules, device=FakeDevice(), device_wait=5.0,
                           trace=self.sink.context("alice", "same") if traced else None)
        self.interfaces.append(i)
        seen = []
        for s in self.SCENARIO:
            try:
                seen.append(i.execute(s))
            except SQLError as e:
                seen.append(("refused", str(e)))
        with base.psycopg.connect(base.make_conninfo(base.DSN, dbname=db), autocommit=True) as c:
            rows = c.execute("SELECT json_agg(t ORDER BY id) FROM heart_app.sets t").fetchone()[0]
        return seen, rows

    def test_the_agent_reads_the_same_with_the_trace_on_and_off(self):
        off, on = self.build(False), self.build(True)
        plain = self.observe(off, False)
        self.assertEqual(self.statements(), [])  # nothing wrote the trace
        traced = self.observe(on, True)
        self.assertEqual(plain, traced)
        self.assertGreater(len(self.statements()), 5)
        self.assertTrue(any(isinstance(x, tuple) and "refused at COMMIT" in x[1] for x in plain[0]))
        self.assertTrue(any(isinstance(x, tuple) and "sets.A2" in x[1] for x in plain[0]))

    def test_a_database_built_without_the_trace_has_none_of_its_triggers_or_functions(self):
        off, on = self.build(False), self.build(True)
        counts = {}
        for name, db in (("off", off), ("on", on)):
            with base.psycopg.connect(base.make_conninfo(base.DSN, dbname=db), autocommit=True) as c:
                counts[name] = (
                    c.execute("SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                              "WHERE n.nspname = 'exoapp_sys' AND p.proname LIKE 'tr\\_%'").fetchone()[0],
                    sorted(r[0] for r in c.execute(
                        "SELECT tgname FROM pg_trigger WHERE tgrelid = 'heart_app.sets'::regclass "
                        "AND NOT tgisinternal").fetchall()))
        self.assertEqual(counts["off"], (0, ["a0_access", "c0_capture", "c9_check", "t_sets_t1_1", "t_sets_t2_1"]))
        self.assertGreater(counts["on"][0], 5)
        self.assertEqual(sorted(counts["on"][1]), sorted(
            ["a0_access", "a000_pre", "a001_trace", "c0_capture", "c9_check", "t_sets_t1_1!", "t_sets_t1_1$",
             "t_sets_t1_1%", "t_sets_t2_1!", "t_sets_t2_1$", "t_sets_t2_1%"]))


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Rewind(Traced):
    """The state before a request, rebuilt from the trace, is the state the request started from."""

    def state(self, db: str | None = None) -> dict:
        out = {}
        with base.psycopg.connect(base.make_conninfo(base.DSN, dbname=db or self.db), autocommit=True) as c:
            for t in self.schema.tables:
                out[t.name] = c.execute(
                    f"SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text), '[]') "
                    f"FROM {pg.base_rel(f'{self.app}_app', t.name)} t").fetchone()[0]
        return out

    def history(self) -> tuple[str, dict]:
        """Some history, a request in the middle of it, and what came after; the state at the request's start."""
        before = self.iface("alice", session="before").apis.sql
        before.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:01:00Z')")
        before.execute("UPDATE heart.sets SET weight = 62.5 WHERE id = 's_bench1'")
        before_state = self.state()
        request = self.iface("alice", session="request").apis.sql
        request.execute("BEGIN")
        request.execute("INSERT INTO heart.exercises (name, kind) VALUES ('curl', 'barbell')")
        request.execute("UPDATE heart.sets SET completed = 1 WHERE id = 's_bench1'")
        request.execute("DELETE FROM heart.rest WHERE user_id = me()")
        request.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:05:00Z')")
        request.execute("COMMIT")
        rolled = self.iface("alice", session="rolled").apis.sql
        rolled.execute("BEGIN")
        rolled.execute("UPDATE heart.sets SET reps = 99 WHERE id = 's_bench1'")
        rolled.execute("ROLLBACK")
        with self.assertRaises(SQLError):
            self.iface("alice", session="refused").apis.sql.execute(
                "UPDATE heart.sets SET completed = 1, reps = 5 WHERE id = 's_bench2'")
        after = self.iface("bob", session="after").apis.sql
        after.execute("UPDATE heart.sets SET reps = 6 WHERE id = 's_squat1'")
        after.execute("UPDATE heart.exercises SET name = 'back squat' WHERE id = 'e_squat'")
        txn = next(e["txn"] for e in self.events() if e.get("phase") == "begin" and e["session"] == "request")
        return txn, before_state

    def close_all(self) -> None:
        for i in self.interfaces:
            i.close()
        self.interfaces = []

    def drop_after(self, db: str) -> None:
        def drop() -> None:
            with base.psycopg.connect(base.DSN, autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        self.addCleanup(drop)

    def test_the_copy_is_the_state_the_request_started_from(self):
        txn, before = self.history()
        now = self.state()
        self.assertNotEqual(now, before)
        self.close_all()
        target = f"exoapp_test_rewind_{uuid.uuid4().hex[:8]}"
        self.drop_after(target)
        report = rewind.restore_before(base.DSN, self.db, target, self.events(), txn, self.schema, self.rules,
                                       users=("alice", "bob"))
        self.assertEqual(report["mismatches"], [])
        self.assertTrue(report["ok"])
        # the request and bob's two statements, each a transaction; the rollback and the refusal changed nothing
        self.assertEqual(report["undone"]["transactions"], 3)
        self.assertEqual(self.state(target), before)
        self.assertEqual(self.state(), now)  # the live database is as it was
        # the copy answers a user's statement as the app did just before the request
        info = base.make_conninfo(base.DSN, dbname=target, user=pg.role_name(self.app, "alice"))
        with AgentInterface(info, self.schema, self.rules, device=FakeDevice(), device_wait=5.0) as i:
            self.assertEqual(i.execute("SELECT weight, completed FROM heart.sets WHERE id = 's_bench1'"),
                             [{"weight": 62.5, "completed": 0}])

    def test_a_row_that_something_else_changed_is_reported_and_left(self):
        txn, _ = self.history()
        self.close_all()
        self.load("UPDATE heart_app.sets SET reps = 77 WHERE id = 's_bench1';")  # a write the trace never saw
        target = f"exoapp_test_rewind_{uuid.uuid4().hex[:8]}"
        self.drop_after(target)
        report = rewind.restore_before(base.DSN, self.db, target, self.events(), txn, self.schema, self.rules)
        self.assertFalse(report["ok"])
        [bad] = report["mismatches"]
        self.assertEqual(bad["change"]["table"], "heart.sets")
        self.assertIn("is not as it was left", bad["problem"])
        with self.assertRaises(rewind.RewindError):
            rewind.restore_before(base.DSN, self.db, target + "b", self.events(), txn, self.schema, self.rules,
                                  strict=True)
        self.drop_after(target + "b")

    def test_the_plan_is_what_committed_after_the_request_began(self):
        txn, _ = self.history()
        plan = rewind.undo_plan(self.events(), txn)
        self.assertEqual(len(plan), 3)
        self.assertEqual(plan[0][0], txn)
        self.assertEqual([c["op"] for c in plan[0][1]], ["insert", "update", "delete", "insert"])
        with self.assertRaises(KeyError):
            rewind.undo_plan(self.events(), "nothing")


SEND_AND_SAY = '''
import json, os
PENDING = "status = 'queued'"

def run(row):
    with open(os.path.join(os.environ["EXOAPP_RUN_DIR"], "coach.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": row["id"], "body": row["body"]}) + "\\n")
    return {"columns": {"status": "sent", "reason": None}, "did": "sent " + row["body"] + " to the coach"}

def failed(reason, row):
    return {"status": "failed", "reason": reason}
'''


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class HttpTraced(srv.Http):
    """test_server's whole HTTP suite on a database built with the trace and a server that writes it, and what the
    trace holds of the device and the server-side code."""
    trace = True
    body = SEND_AND_SAY

    def trace_events(self) -> list[dict]:
        return tracing.read(self.home / "trace.jsonl")

    def test_the_server_writes_the_trace_and_health_names_it(self):
        self.assertEqual(self.sql("UPDATE heart.outbox SET body = 'x' WHERE false")["result"], {"rows_changed": 0})
        events = self.trace_events()
        self.assertEqual(events[0]["kind"], "start")
        self.assertEqual(events[0]["documentation"]["sha256"], hashlib.sha256(b"what the agent was told").hexdigest())
        self.assertEqual(events[0]["schema_sha256"], self.server_app.schema.sha256)
        self.assertEqual(self.call("/health")[1]["trace"], str(self.home / "trace.jsonl"))
        [st] = [e for e in events if e["kind"] == "statement"]
        self.assertEqual((st["user"], st["session"], st["ok"]), ("alice", "default", True))
        self.assertNotIn("agent-alice", json.dumps(events))  # no token

    def test_what_the_device_says_it_did_goes_to_the_trace(self):
        def loop() -> None:
            while not self.device_stop.is_set():
                status, batch = self.call("/device/next?wait=0.5", token=self.tokens["device"]["alice"])
                if status == 200:
                    self.call("/device/answer", {"id": batch["id"], "applied": True, "reason": None,
                                                 "did": "moved the alarm to 10:01:30"}, self.tokens["device"]["alice"])
        d = threading.Thread(target=loop, daemon=True)
        d.start()
        self.devices.append(d)
        self.assertTrue(self.sql("UPDATE heart.rest SET ends_at = '2026-01-01T10:01:30Z' WHERE user_id = me()")["ok"])
        [end] = [e for e in self.trace_events() if e.get("phase") == "end"]
        self.assertEqual((end["device"]["result"], end["device"]["did"]), ("applied", "moved the alarm to 10:01:30"))
        answered = [json.loads(x) for x in (self.home / "requests.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertIn("moved the alarm to 10:01:30", json.dumps(answered))

    def test_the_server_side_code_run_is_in_the_trace_with_what_it_did(self):
        self.assertTrue(self.sql("INSERT INTO heart.outbox (body) VALUES ('see you at 6')")["ok"])
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.value("SELECT status FROM heart_app.outbox") != "sent":
            time.sleep(0.1)
        time.sleep(0.3)
        [code] = [e for e in self.trace_events() if e["kind"] == "code"]
        self.assertEqual((code["function"], code["table"], code["ok"], code["committed"]),
                         ("send_message", "heart.outbox", True, True))
        self.assertEqual(code["did"], "sent see you at 6 to the coach")
        self.assertEqual(code["written"], {"status": "sent", "reason": None})
        [ch] = code["changes"]
        self.assertEqual((ch["table"], ch["op"], ch["by"]), ("heart.outbox", "update",
                                                             {"code send_message": ["status"]}))
        self.assertEqual(ch["old"]["status"], "queued")


if __name__ == "__main__":
    unittest.main()
