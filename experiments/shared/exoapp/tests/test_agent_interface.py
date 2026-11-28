"""Tests of the agent interface (agent_interface.py). Offline: which statements it accepts, and that an app with a
runtime table needs a device and a wait. On a real PostgreSQL 16, as test_pg.py runs them (a throwaway superuser in
EXOAPP_PG_DSN; the device tests also need the server started with -c max_prepared_transactions=20): what the agent
reads back for rows, writes, transactions and refusals on the heart fixture, and the device's answer at COMMIT on
the heart_device fixture (fixtures/pg/).

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      uv run --no-project --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/exoapp/tests \\
      -p 'test_agent_interface.py'
"""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
import test_pg as base  # noqa: E402  (its Database harness; bound as a module so its tests are not collected twice)
from exoapp import pg  # noqa: E402
from exoapp import schema as S  # noqa: E402
from exoapp.agent_interface import AgentInterface, DeviceAnswer, SQLError, classify, device_tables  # noqa: E402


class Classify(unittest.TestCase):
    def test_reads_writes_and_transaction_control_pass(self):
        for sql in ["SELECT 1", "  select * from heart.sets;", "-- note\nSELECT 1", "/* SET x */ SELECT 1",
                    "(SELECT 1) UNION (SELECT 2)",
                    "WITH u AS (UPDATE heart.rest SET ends_at = 'x' RETURNING id) "
                    "INSERT INTO heart.outbox (body) SELECT 'b' FROM u",
                    "INSERT INTO heart.outbox (body) VALUES ('a;b')", "UPDATE t SET a = $$;SET x$$",
                    "UPDATE t SET a = $q$ ; $q$ WHERE b = 'it''s; x'", "DELETE FROM t", "VALUES (1)",
                    "TABLE heart.sets", "SELECT E'it\\'s; SET x'", 'SELECT 1 AS ";"', "SELECT 1 -- ; SET x"]:
            self.assertEqual(classify(sql), "statement", sql)
        for sql, kind in [("BEGIN", "begin"), ("begin work;", "begin"), ("START TRANSACTION", "begin"),
                          ("BEGIN ISOLATION LEVEL SERIALIZABLE", "begin"), ("COMMIT", "commit"), ("end", "commit"),
                          ("COMMIT WORK", "commit"), ("ROLLBACK", "rollback"), ("abort work", "rollback")]:
            self.assertEqual(classify(sql), kind, sql)

    def test_everything_else_is_refused(self):
        for sql in ["SET search_path = public", "SET LOCAL exoapp.sel = ''", "RESET ALL", "SHOW search_path",
                    "DO $$ BEGIN END $$", "COPY heart.sets TO STDOUT", "EXPLAIN SELECT 1", "CREATE TABLE x (a int)",
                    "DROP VIEW heart.sets", "TRUNCATE heart.sets", "LOCK heart.sets", "SAVEPOINT a",
                    "ROLLBACK TO SAVEPOINT a", "PREPARE TRANSACTION 'x'", "COMMIT PREPARED 'x'",
                    "BEGIN ISOLATION LEVEL READ COMMITTED", "BEGIN READ ONLY", "COMMIT AND CHAIN",
                    "SELECT 1; SELECT 2", "SELECT 1; SET x = 1", "", "   ", "-- only a comment", None]:
            with self.assertRaises(SQLError, msg=repr(sql)):
                classify(sql)


class Construct(unittest.TestCase):
    def test_a_runtime_table_needs_a_device_and_a_wait_with_no_default(self):
        schema, rules = base.fixture("heart_device")
        with self.assertRaises(ValueError) as cm:
            AgentInterface("dbname=none", schema, rules)
        self.assertIn("heart.rest", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            AgentInterface("dbname=none", schema, rules, device=lambda changes: True)
        self.assertIn("SP.108.8", str(cm.exception))

    def test_a_runtime_table_no_device_code_follows_is_refused(self):
        # A runtime table holds state that the running app keeps in effect, so something must follow it; a table
        # nothing follows is stored (REQUIREMENTS.md, runtime state line).
        schema, _ = base.fixture("heart_device")
        self.assertEqual(device_tables(schema), ["heart.rest"])
        text = (base.FIX / "heart_device.md").read_text(encoding="utf-8")
        line = next(x for x in text.splitlines() if x.startswith("- `rest_notification` · device"))
        with self.assertRaises(S.SchemaError) as cm:
            S.parse(text.replace(line + "\n", ""))
        self.assertIn("heart.rest is runtime, and no device code", str(cm.exception))
        stored = S.parse(text.replace(line + "\n", "").replace("## heart.rest · runtime", "## heart.rest · stored"))
        self.assertEqual(device_tables(stored), [])

    def test_a_ui_table_does_not_go_to_the_device(self):
        # The screen follows a UI table, and the framework generates no screen yet: its changes commit at once.
        schema, rules = base.fixture("heart_device")
        text = (base.FIX / "heart_device.md").read_text(encoding="utf-8")
        line = next(x for x in text.splitlines() if x.startswith("- `rest_notification` · device"))
        ui = S.parse(text.replace(line + "\n", "").replace("## heart.rest · runtime", "## heart.rest · runtime, ui"))
        self.assertEqual(device_tables(ui), [])
        with self.assertRaises(Exception) as cm:  # no device needed: it gets as far as connecting
            AgentInterface("host=/nonexistent dbname=none connect_timeout=1", ui, rules)
        self.assertNotIsInstance(cm.exception, ValueError)


class FakeDevice:
    """A device that records what it is sent and answers as told, after an optional delay."""

    def __init__(self, answer=True, delay: float = 0.0):
        self.answer, self.delay, self.calls = answer, delay, []

    def __call__(self, changes):
        self.calls.append(changes)
        if self.delay:
            time.sleep(self.delay)
        return self.answer


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Interface(base.Database):
    """The heart fixture as the agent sees it through apis.sql.execute."""
    app, users, seed = "heart", ("alice", "bob"), base.HEART_SEED

    def iface(self, user: str, device=None, wait: float = 5.0) -> AgentInterface:
        schema, rules = base.fixture(self.fixture_file or self.app)
        info = base.make_conninfo(base.DSN, dbname=self.db, user=pg.role_name(self.app, user))
        i = AgentInterface(info, schema, rules, device=device or FakeDevice(), device_wait=wait)
        self.open.append(i.conn)  # closed by the harness before it drops the database
        return i

    def test_rows_come_back_as_dicts_and_writes_as_a_count(self):
        sql = self.iface("alice").apis.sql
        self.assertEqual(sql.execute("SELECT id FROM heart.sets ORDER BY id"),
                         [{"id": "s_bench1"}, {"id": "s_bench2"}, {"id": "s_plank1"}])
        self.assertEqual(sql.execute("UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'"), {"rows_changed": 1})
        self.assertEqual(sql.execute("UPDATE heart.sets SET reps = 9 WHERE id = %s", ["s_bench1"]),
                         {"rows_changed": 1})
        self.assertEqual(self.value("SELECT reps FROM heart_app.sets WHERE id = 's_bench1'"), 9)

    def test_a_statement_reads_the_apps_clock_however_it_asks(self):
        import datetime as dt
        with self.admin() as c:
            c.execute("DELETE FROM exoapp_sys.clock")
            c.execute("INSERT INTO exoapp_sys.clock VALUES ('2031-03-01 10:00:00+00')")
        i = self.iface("alice")
        asked = ("SELECT now() AS n, CURRENT_TIMESTAMP AS t, date_trunc('second', clock_timestamp()) AS c, "
                 "CURRENT_DATE AS d, 'today'::date AS today")
        [row] = i.apis.sql.execute(asked)
        moment = dt.datetime(2031, 3, 1, 10, tzinfo=dt.timezone.utc)
        self.assertEqual((row["n"], row["t"], row["c"]), (moment, moment, moment))
        self.assertEqual((row["d"], row["today"]), (moment.date(), moment.date()))
        self.assertEqual(i.calls[-1]["sql"], asked)  # kept as the agent wrote it

    def test_settings_stay_out_of_reach(self):
        sql = self.iface("alice").apis.sql
        with self.assertRaises(SQLError):
            sql.execute("SET search_path = public")
        with self.assertRaises(SQLError) as cm:
            sql.execute("SELECT set_config('exoapp.sel', '', false)")
        self.assertIn("permission denied", str(cm.exception))
        self.assertEqual(sql.execute("SELECT me() AS me"), [{"me": "alice"}])

    def test_a_transaction_may_pass_through_a_broken_state(self):
        sql = self.iface("alice").apis.sql
        self.assertEqual(sql.execute("BEGIN"), {"transaction": "open"})
        sql.execute("UPDATE heart.sets SET completed = 1 WHERE id = 's_bench2'")
        sql.execute("UPDATE heart.sets SET weight = 50, reps = 5 WHERE id = 's_bench2'")
        self.assertEqual(sql.execute("COMMIT"), {"transaction": "committed"})
        self.assertEqual(self.value("SELECT completed FROM heart_app.sets WHERE id = 's_bench2'"), 1)

    def test_a_refused_commit_names_the_constraint_and_the_rows(self):
        sql = self.iface("alice").apis.sql
        sql.execute("BEGIN")
        sql.execute("UPDATE heart.sets SET completed = 1, reps = 5 WHERE id = 's_bench2'")
        with self.assertRaises(SQLError) as cm:
            sql.execute("COMMIT")
        msg = str(cm.exception)
        self.assertIn("across.S1", msg)
        self.assertIn("s_bench2", msg)
        self.assertIn("rolled back", msg)
        self.assertEqual(self.value("SELECT completed FROM heart_app.sets WHERE id = 's_bench2'"), 0)
        self.assertEqual(sql.execute("SELECT 1 AS one"), [{"one": 1}])  # the next statement starts afresh

    def test_a_failed_statement_aborts_the_transaction_until_rollback(self):
        sql = self.iface("alice").apis.sql
        sql.execute("BEGIN")
        sql.execute("UPDATE heart.sets SET reps = 7 WHERE id = 's_bench1'")
        with self.assertRaises(SQLError) as cm:
            sql.execute("UPDATE heart.sets SET exercise_id = 'we_squat' WHERE id = 's_bench1'")
        self.assertIn("sets.A2", str(cm.exception))
        self.assertIn("send ROLLBACK", str(cm.exception))
        with self.assertRaises(SQLError):
            sql.execute("SELECT 1")
        with self.assertRaises(SQLError) as cm:
            sql.execute("COMMIT")
        self.assertIn("rolled back", str(cm.exception))
        self.assertEqual(self.value("SELECT reps FROM heart_app.sets WHERE id = 's_bench1'"), 8)
        self.assertEqual(sql.execute("UPDATE heart.sets SET reps = 7 WHERE id = 's_bench1'"), {"rows_changed": 1})

    def test_privilege_errors_name_the_sentences_and_the_columns(self):
        sql = self.iface("alice").apis.sql
        with self.assertRaises(SQLError) as cm:
            sql.execute("INSERT INTO heart.sets (id, exercise_id) VALUES ('x', 'we_bench')")
        msg = str(cm.exception)
        self.assertIn("sets.A2", msg)
        self.assertIn("may set only exercise_id, weight, reps, completed", msg)
        self.assertIn("the app sets id, completed_at", msg)
        with self.assertRaises(SQLError) as cm:
            sql.execute("UPDATE heart.sets SET completed_at = 'x' WHERE id = 's_bench1'")
        self.assertIn("may change only exercise_id, weight, reps, completed", str(cm.exception))
        with self.assertRaises(SQLError) as cm:
            sql.execute("UPDATE heart.workout_exercises SET exercise_id = 'e_plank' WHERE id = 'we_bench'")
        self.assertIn("no access sentence of heart.workout_exercises lets the user change rows", str(cm.exception))
        with self.assertRaises(SQLError) as cm:
            sql.execute("DELETE FROM heart.workouts WHERE id = 'w_a'")
        self.assertIn("no access sentence of heart.workouts lets the user delete rows", str(cm.exception))

    def test_a_transaction_that_ran_beside_another_is_told_to_run_again(self):
        a, b = self.iface("alice").apis.sql, self.iface("alice").apis.sql
        a.execute("BEGIN")
        b.execute("BEGIN")
        a.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:01:30Z')")
        b.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:02:00Z')")
        outcomes = []
        for s in (a, b):
            try:
                outcomes.append(s.execute("COMMIT")["transaction"])
            except SQLError as e:
                outcomes.append("again" if "run the whole transaction again" in str(e) else str(e))
        self.assertEqual(sorted(outcomes), ["again", "committed"])
        self.assertEqual(self.value("SELECT count(*) FROM heart_app.rest WHERE user_id = 'alice'"), 1)


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Device(Interface):
    """The heart_device fixture: a COMMIT that changed heart.rest asks the device first."""
    fixture_file, users = "heart_device", ("alice",)
    seed = "INSERT INTO heart_app.rest VALUES ('r1', 'alice', '2026-01-01T10:01:00Z');"

    @classmethod
    def setUpClass(cls):
        with base.psycopg.connect(base.DSN, autocommit=True) as c:
            if str(c.execute("SHOW max_prepared_transactions").fetchone()[0]) == "0":
                raise unittest.SkipTest("the server has max_prepared_transactions = 0")

    # the heart tests above do not apply to this fixture
    test_rows_come_back_as_dicts_and_writes_as_a_count = None
    test_settings_stay_out_of_reach = None
    test_a_transaction_may_pass_through_a_broken_state = None
    test_a_refused_commit_names_the_constraint_and_the_rows = None
    test_a_failed_statement_aborts_the_transaction_until_rollback = None
    test_privilege_errors_name_the_sentences_and_the_columns = None
    test_a_transaction_that_ran_beside_another_is_told_to_run_again = None

    def outbox(self) -> int:
        return self.value("SELECT count(*) FROM heart_app.outbox")

    def unchanged(self) -> None:
        self.assertEqual(self.value("SELECT ends_at FROM heart_app.rest WHERE id = 'r1'"), "2026-01-01T10:01:00Z")
        self.assertEqual(self.outbox(), 0)
        self.assertEqual(self.value("SELECT count(*) FROM pg_prepared_xacts"), 0)

    def extend_and_tell(self, sql) -> None:
        sql.execute("BEGIN")
        sql.execute("UPDATE heart.rest SET ends_at = '2026-01-01T10:01:30Z' WHERE user_id = me()")
        sql.execute("INSERT INTO heart.outbox (body) VALUES ('rest extended by 30 s')")

    def test_the_device_applies_the_change_then_the_transaction_commits(self):
        device = FakeDevice(True)
        sql = self.iface("alice", device).apis.sql
        self.extend_and_tell(sql)
        self.assertEqual(sql.execute("COMMIT"), {"transaction": "committed", "device": "applied"})
        self.assertEqual(len(device.calls), 1)
        [change] = device.calls[0]  # the outbox row is stored state: the device is not asked about it
        self.assertEqual((change["table"], change["op"]), ("heart.rest", "update"))
        self.assertEqual((change["old"]["ends_at"], change["new"]["ends_at"]),
                         ("2026-01-01T10:01:00Z", "2026-01-01T10:01:30Z"))
        self.assertEqual(self.value("SELECT ends_at FROM heart_app.rest WHERE id = 'r1'"), "2026-01-01T10:01:30Z")
        self.assertEqual(self.value("SELECT status FROM heart_app.outbox"), "queued")
        self.assertEqual(self.value("SELECT count(*) FROM pg_prepared_xacts"), 0)

    def test_a_refusal_rolls_the_whole_transaction_back_with_the_reason(self):
        sql = self.iface("alice", FakeDevice(DeviceAnswer(False, "the rest already ended"))).apis.sql
        self.extend_and_tell(sql)
        with self.assertRaises(SQLError) as cm:
            sql.execute("COMMIT")
        self.assertIn("the rest already ended", str(cm.exception))
        self.assertIn("whole transaction was rolled back", str(cm.exception))
        self.unchanged()

    def test_no_answer_in_time_rolls_back(self):
        sql = self.iface("alice", FakeDevice(True, delay=2.0), wait=0.3).apis.sql
        self.extend_and_tell(sql)
        with self.assertRaises(SQLError) as cm:
            sql.execute("COMMIT")
        self.assertIn("did not answer within 0.3 s", str(cm.exception))
        self.unchanged()

    def test_a_refused_constraint_never_reaches_the_device(self):
        device = FakeDevice(True)
        sql = self.iface("alice", device).apis.sql
        sql.execute("BEGIN")
        sql.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:05:00Z')")
        sql.execute("INSERT INTO heart.outbox (body) VALUES ('second rest')")
        with self.assertRaises(SQLError) as cm:
            sql.execute("COMMIT")
        self.assertIn("rest.S1", str(cm.exception))
        self.assertIn("device was not asked", str(cm.exception))
        self.assertEqual(device.calls, [])
        self.unchanged()

    def test_stored_state_alone_does_not_ask_the_device(self):
        device = FakeDevice(False)
        sql = self.iface("alice", device).apis.sql
        self.assertEqual(sql.execute("INSERT INTO heart.outbox (body) VALUES ('hi')"), {"rows_changed": 1})
        self.assertEqual(device.calls, [])
        self.assertEqual(self.outbox(), 1)

    def test_a_statement_on_its_own_goes_through_the_device_too(self):
        device = FakeDevice(True)
        sql = self.iface("alice", device).apis.sql
        self.assertEqual(sql.execute("UPDATE heart.rest SET ends_at = '2026-01-01T10:02:00Z' WHERE id = 'r1'"),
                         {"rows_changed": 1})
        self.assertEqual(len(device.calls), 1)
        self.assertEqual(self.value("SELECT ends_at FROM heart_app.rest WHERE id = 'r1'"), "2026-01-01T10:02:00Z")

    def test_an_update_names_the_column_no_sentence_lets_the_user_change(self):
        sql = self.iface("alice").apis.sql
        sql.execute("INSERT INTO heart.outbox (body, priority) VALUES ('hi', 0)")
        with self.assertRaises(SQLError) as cm:
            sql.execute("UPDATE heart.outbox SET priority = 1")
        self.assertIn("outbox.A3: the user may not change priority of heart.outbox", str(cm.exception))
        self.assertEqual(sql.execute("UPDATE heart.outbox SET body = 'hello'"), {"rows_changed": 1})
        self.load("UPDATE heart_app.outbox SET status = 'sent';")
        with self.assertRaises(SQLError) as cm:
            sql.execute("UPDATE heart.outbox SET body = 'too late'")
        self.assertIn("outbox.A3: the user may not change this row of heart.outbox", str(cm.exception))


class JournalDevice(Interface):
    """The journal fixture: a trigger run at COMMIT (lines.T1) writes journal.focus, which a device follows, so the
    order at COMMIT is the triggers run at COMMIT, the state constraints, the device, the commit (REQUIREMENTS.md
    §논문 서술, the line on when triggers run)."""
    app, fixture_file, users, seed = "journal", "journal", ("alice",), base.JOURNAL_SEED

    @classmethod
    def setUpClass(cls):
        Device.setUpClass()

    # the heart tests above do not apply to this fixture
    test_rows_come_back_as_dicts_and_writes_as_a_count = None
    test_settings_stay_out_of_reach = None
    test_a_transaction_may_pass_through_a_broken_state = None
    test_a_refused_commit_names_the_constraint_and_the_rows = None
    test_a_failed_statement_aborts_the_transaction_until_rollback = None
    test_privilege_errors_name_the_sentences_and_the_columns = None
    test_a_transaction_that_ran_beside_another_is_told_to_run_again = None

    def test_a_runtime_write_made_at_commit_reaches_the_device(self):
        device = FakeDevice(True)
        sql = self.iface("alice", device).apis.sql
        sql.execute("BEGIN")
        sql.execute("INSERT INTO journal.lines VALUES ('l2', 'e_alice', 50)")
        self.assertEqual(sql.execute("SELECT count(*) AS n FROM journal.focus"), [{"n": 0}])  # not yet
        self.assertEqual(sql.execute("COMMIT"), {"transaction": "committed", "device": "applied"})
        [[change]] = device.calls
        self.assertEqual((change["table"], change["op"], change["new"]["entry_id"]), ("journal.focus", "insert",
                                                                                      "e_alice"))
        self.assertEqual(self.value("SELECT total FROM journal_app.entries WHERE id = 'e_alice'"), 80)

    def test_a_refusal_undoes_what_the_commit_time_trigger_wrote(self):
        sql = self.iface("alice", FakeDevice((False, "the screen is locked"))).apis.sql
        with self.assertRaises(SQLError) as cm:
            sql.execute("INSERT INTO journal.lines VALUES ('l2', 'e_alice', 50)")
        self.assertIn("the screen is locked", str(cm.exception))
        self.assertEqual(self.value("SELECT count(*) FROM journal_app.focus"), 0)
        self.assertEqual(self.value("SELECT count(*) FROM journal_app.lines WHERE id = 'l2'"), 0)
        self.assertEqual(self.value("SELECT total FROM journal_app.entries WHERE id = 'e_alice'"), 30)

    def test_a_constraint_refused_at_commit_never_reaches_the_device(self):
        device = FakeDevice(True)
        sql = self.iface("alice", device).apis.sql
        with self.assertRaises(SQLError) as cm:
            sql.execute("INSERT INTO journal.lines VALUES ('l2', 'e_alice', 90)")  # a total of 120
        self.assertIn("refused at COMMIT by the state constraints: entries.S1", str(cm.exception))
        self.assertEqual(device.calls, [])
        self.assertEqual(self.value("SELECT count(*) FROM pg_prepared_xacts"), 0)

    def test_the_delete_counts_the_row_it_keeps(self):
        sql = self.iface("alice").apis.sql
        self.assertEqual(sql.execute("DELETE FROM journal.entries WHERE id = 'e_alice'"), {"rows_changed": 1})
        self.assertEqual(sql.execute("SELECT id FROM journal.entries"), [{"id": "e_pin"}])


def zone_fixture() -> tuple[S.StateSchema, pg.Rules]:
    """The journal fixture with a zone per user: each user's row of journal.prefs holds it, else UTC."""
    import json
    text = (base.FIX / "journal.md").read_text(encoding="utf-8").replace(
        "**Time zone** Asia/Seoul",
        "**Time zone** per user: `journal.prefs.zone` in the row whose `user_id` is the user, else UTC").replace(
        "## App code", "## journal.prefs · stored\nOne user's settings: the user and the user's time zone.\n\n"
        "| column | type | set by | what it holds |\n|---|---|---|---|\n"
        "| `user_id` | text, key | app | the user |\n| `zone` | text | user | the user's IANA time zone |\n\n"
        "**Access**\n- `prefs.A1` The user's own row.\n- `prefs.A2` The user changes the zone of the user's own "
        "row.\n\n## App code")
    data = json.loads((base.FIX / "journal.compiled.json").read_text(encoding="utf-8"))
    data["rules"]["prefs.A1"] = {"read": {"visible": "user_id = me()", "hidden": []}}
    data["rules"]["prefs.A2"] = {"write": {"update": {"rows": "OLD.user_id = me()", "columns": ["zone"]}}}
    return S.parse(text), pg.load_rules(data)


@unittest.skipUnless(base.DSN and base.psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class ZonePerUser(base.Database):
    """Each transaction runs in the zone of the user it acts for, which the user may change."""
    app, users, seed = "journal", ("alice", "bob"), base.JOURNAL_SEED + (
        "INSERT INTO journal_app.prefs VALUES ('alice', 'America/New_York');")

    def setUp(self):
        self.db = f"exoapp_test_zone_{base.uuid.uuid4().hex[:8]}"
        with base.psycopg.connect(base.DSN, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {self.db}")
        self.schema, self.rules = zone_fixture()
        with self.admin() as c:
            c.execute(pg.emit(self.schema, self.rules))
            for u in self.users:
                c.execute(pg.user_sql(self.app, u))
        self.load(self.seed)
        self.open = []

    def iface(self, user: str) -> AgentInterface:
        info = base.make_conninfo(base.DSN, dbname=self.db, user=pg.role_name(self.app, user))
        i = AgentInterface(info, self.schema, self.rules, device=FakeDevice(), device_wait=5.0)
        self.open.append(i.conn)
        return i

    def test_each_user_runs_in_that_users_zone(self):
        alice, bob = self.iface("alice").apis.sql, self.iface("bob").apis.sql
        self.assertEqual(alice.execute("SELECT current_setting('TimeZone') AS z"), [{"z": "America/New_York"}])
        self.assertEqual(bob.execute("SELECT current_setting('TimeZone') AS z"), [{"z": "UTC"}])
        self.assertEqual(alice.execute("UPDATE journal.prefs SET zone = 'Europe/Paris'"), {"rows_changed": 1})
        alice.execute("BEGIN")
        self.assertEqual(alice.execute("SELECT current_setting('TimeZone') AS z"), [{"z": "Europe/Paris"}])
        alice.execute("COMMIT")


if __name__ == "__main__":
    unittest.main()
