"""Tests of the PostgreSQL app state (pg.py). Offline: the translated rules checked against their schema. On a real
PostgreSQL 16: the Heart of yours, SNS, Club and Ledger test schemas (fixtures/pg/) built by emit() into a fresh
database per test, seeded as a migration loads data (no triggers), then used as their users through the agent's views.
Club's two tables have A1 conditions that read each other, and one reads its own table. Ledger's write conditions read
other users' rows: a currency another user's subscription uses, an account another user owns.

The database tests need a throwaway server and a superuser connection to it (each test makes and drops its own
database and makes login roles); they are skipped unless EXOAPP_PG_DSN names one and psycopg is installed:

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      uv run --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/exoapp/tests -p 'test_pg.py' -v
"""
from __future__ import annotations

import os
import sys
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
from exoapp import pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

FIX = HERE / "fixtures" / "pg"
DSN = os.environ.get("EXOAPP_PG_DSN")
try:
    import psycopg
    from psycopg import errors
    from psycopg.conninfo import make_conninfo
except ImportError:  # the offline tests still run
    psycopg = None


def fixture(app: str, patch: dict | None = None) -> tuple[S.StateSchema, pg.Rules]:
    """A fixture's schema and rules; `patch` replaces rule entries by id (a translation that differs from the
    fixture's)."""
    import json
    data = json.loads((FIX / f"{app}.compiled.json").read_text(encoding="utf-8"))
    data["rules"].update(patch or {})
    return S.load(FIX / f"{app}.md"), pg.load_rules(data)


class Offline(unittest.TestCase):
    """The rules must translate every state rule of the schema, as the right kind, over its columns."""

    def raw(self, app: str) -> dict:
        import json
        return json.loads((FIX / f"{app}.compiled.json").read_text(encoding="utf-8"))

    def test_the_fixtures_fit(self):
        for app, view in (("heart", "sets"), ("sns", "posts"), ("club", "members"), ("ledger", "subscriptions")):
            schema, rules = fixture(app)
            self.assertEqual(pg.check(schema, rules), [], app)
            script = pg.emit(schema, rules)
            self.assertIn(f"CREATE VIEW {app}.{view}", script)

    def test_a_user_restores_a_deleted_row_when_its_delete_column_is_user_app(self):
        """A **Delete** column set by `user, app` (schema.RESTORED): a write sentence may empty it, a restore."""
        restore = {"entries.A2": {"write": {"insert": {"rows": "true", "columns": ["id", "title", "pinned"]},
                                            "update": {"rows": "true", "columns": ["title", "pinned", "deleted_at"],
                                                       "check": "NEW.deleted_at IS NULL"}}}}
        _, rules = fixture("journal", restore)
        text = (FIX / "journal.md").read_text(encoding="utf-8")
        app_only = S.parse(text)
        self.assertTrue(any("sets deleted_at, which the app sets" in p for p in pg.check(app_only, rules)))
        both = text.replace("| `deleted_at` | time (ISO 8601 text in local time; moment) | app |",
                            "| `deleted_at` | time (ISO 8601 text in local time; moment) | user, app |")
        self.assertNotEqual(both, text)
        restored = S.parse(both)
        self.assertEqual([p for p in pg.check(restored, rules) if "deleted_at" in p or "schema_sha256" in p], [])
        self.assertIn("CREATE VIEW journal.entries", pg.emit(restored, rules))

    def test_access_conditions_read_the_full_views(self):
        # the policies read every row through exoapp_full; the users hold SELECT on those views (a policy's subquery
        # is checked as the user) but no USAGE on their schema. The write conditions read them too, inside the
        # access function, which runs as the owner and is reached only by a user's write (the trigger's WHEN)
        schema, rules = fixture("club")
        script = pg.emit(schema, rules)
        policy = next(line for line in script.splitlines()
                      if line.startswith("CREATE POLICY a1_select ON club_app.members"))
        self.assertIn("FROM exoapp_full.teams t", policy)
        self.assertIn("FROM exoapp_full.members m", policy)
        self.assertNotIn("club.", policy)
        self.assertIn("CREATE VIEW exoapp_full.teams AS SELECT id, name, public FROM club_app.teams;", script)
        self.assertIn("GRANT SELECT ON exoapp_full.teams TO club_user;", script)
        self.assertNotIn("SCHEMA exoapp_full TO", script)
        head = ("CREATE FUNCTION exoapp_sys.access_teams() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
                "SET search_path = exoapp, pg_catalog, exoapp_full, club AS ")
        body = script[script.index(head):script.index("ALTER FUNCTION exoapp_sys.access_teams() OWNER TO club_owner;")]
        self.assertIn("IF (EXISTS (SELECT 1 FROM exoapp_full.members m WHERE m.team_id = OLD.id", body)
        self.assertNotIn("club.members", body)
        self.assertNotIn("pg_has_role", body)
        self.assertIn("CREATE TRIGGER a0_access BEFORE INSERT OR UPDATE OR DELETE ON club_app.teams FOR EACH ROW WHEN "
                      "(pg_catalog.pg_has_role(current_user, 'club_user', 'MEMBER')) EXECUTE FUNCTION "
                      "exoapp_sys.access_teams();", script)
        with self.assertRaises(pg.RulesError):
            pg.emit(schema, rules, base="exoapp_full")

    def test_a_missing_or_misplaced_rule_is_reported(self):
        schema, _ = fixture("heart")
        data = self.raw("heart")
        del data["rules"]["sets.S1"]
        data["rules"]["sets.T1"] = {"constraint": {"violations": "SELECT 1 AS ident"}}
        data["rules"]["sets.A9"] = {"read": {"visible": "true"}}
        problems = pg.check(schema, pg.load_rules(data))
        self.assertIn("sets.S1: not translated", problems)
        self.assertIn("sets.T1: translated as a constraint rule; it is a trigger sentence", problems)
        self.assertIn("sets.A9: no such state rule in the schema", problems)
        with self.assertRaises(pg.RulesError):
            pg.emit(schema, pg.load_rules(data))

    def test_a_write_may_not_set_what_the_app_sets(self):
        schema, _ = fixture("sns")
        data = self.raw("sns")
        data["rules"]["posts.A3"]["write"]["update"]["columns"] = ["body", "like_count", "nope"]
        problems = pg.check(schema, pg.load_rules(data))
        self.assertIn("posts.A3: write.update sets like_count, which the app sets (set by app)", problems)
        self.assertIn("posts.A3: write.update sets nope, not a column of sns.posts", problems)

    def test_a_new_apps_key_the_app_sets_fills_itself(self):
        sql = pg.emit(*fixture("heart"))
        self.assertIn(f"  id text DEFAULT {pg.UUID_V7},", sql)

    def test_a_function_body_is_a_string(self):
        data = self.raw("heart")
        data["functions"] = {"estimate_1rm": {"sql": "CREATE FUNCTION ..."}}
        with self.assertRaises(pg.RulesError) as cm:
            pg.load_rules(data)
        self.assertIn("function estimate_1rm", str(cm.exception))

    def test_an_entry_of_the_wrong_shape_is_reported_not_raised(self):
        # a translation of Immich 1.105.1 (2026-11-27) gave a write operation as a list, and step 2 stopped on it
        data = self.raw("heart")
        first = lambda kind: next(r for r, e in data["rules"].items() if kind in e)  # noqa: E731
        w, rd, t, c = first("write"), first("read"), first("trigger"), first("constraint")
        op = next(iter(data["rules"][w]["write"]))
        data["rules"][w]["write"][op] = ["the rows", "the columns"]
        data["rules"][rd]["read"] = ["true"]
        data["rules"][t]["trigger"] = ["BEGIN RETURN NEW; END"]
        data["rules"][c]["constraint"] = "SELECT 1"
        with self.assertRaises(pg.RulesError) as cm:
            pg.load_rules(data)
        text = str(cm.exception)
        for rid in (f"{w}: write.{op} is an object", f"{rd}: read is an object", f"{t} part 1: a part is an object",
                    f"{c}: constraint is an object"):
            self.assertIn(rid, text)

    def test_the_script_marks_each_rule(self):
        schema, rules = fixture("heart_device")
        script = pg.emit(schema, rules)
        self.assertIn("-- function estimate_1rm", script)
        self.assertIn("    -- outbox.A3", script)
        self.assertIn("-- heart.outbox access: outbox.A2, outbox.A3", script)
        self.assertIn("CREATE TRIGGER r0_runtime AFTER INSERT OR UPDATE OR DELETE ON heart_app.rest", script)
        self.assertNotIn("r0_runtime AFTER INSERT OR UPDATE OR DELETE ON heart_app.outbox", script)
        self.assertNotIn("TEMP TABLE", script)

    def test_app_names_become_the_full_tables_in_app_code(self):
        sql = "UPDATE sns.posts SET like_count = like_count + 1 WHERE id = NEW.post_id; SELECT sns.f(1)"
        self.assertEqual(pg.to_base(sql, "sns", "sns_app", ["posts", "f2"]),
                         "UPDATE sns_app.posts SET like_count = like_count + 1 WHERE id = NEW.post_id; SELECT sns.f(1)")

    def test_the_schema_marks_a_hidden_column_as_an_a1_sentence_did(self):
        # The format since 2026-11-28 (../../state_schema/README.md, 감추는 column): the type cell marks the column
        # `hidden` and the A1 sentence names rows only. The earlier format's A1 sentence hid it; both make one script.
        text = (FIX / "sns.md").read_text(encoding="utf-8")
        new = text.replace("| `password_hash` | text | app |", "| `password_hash` | text, hidden | app |").replace(
            "- `users.A1` All users; password_hash is hidden.", "- `users.A1` All users.")
        self.assertNotEqual(new, text)
        schema = S.parse(new)
        _, rules = fixture("sns", {"users.A1": {"read": {"visible": "true", "hidden": []}}})
        old_schema, old_rules = fixture("sns")
        self.assertEqual(pg.hidden_columns(schema.table("users"), rules), ["password_hash"])

        def body(script: str) -> str:  # the first line names the state schema's digest, which the text changes
            return script.split("\n", 1)[1]
        self.assertEqual(body(pg.emit(schema, rules)), body(pg.emit(old_schema, old_rules)))
        from exoapp import agent_description
        self.assertNotIn("password_hash", agent_description.describe(schema, rules))

HEART_SEED = """
INSERT INTO heart_app.exercises VALUES ('e_bench', 'alice', 'bench press', 'barbell'),
  ('e_plank', 'alice', 'plank', 'duration'), ('e_squat', 'bob', 'squat', 'barbell');
INSERT INTO heart_app.workouts VALUES ('w_a', 'alice', 'monday'), ('w_b', 'bob', 'tuesday');
INSERT INTO heart_app.workout_exercises VALUES ('we_bench', 'w_a', 'e_bench'), ('we_plank', 'w_a', 'e_plank'),
  ('we_squat', 'w_b', 'e_squat');
INSERT INTO heart_app.sets (id, exercise_id, weight, reps, completed, completed_at) VALUES
  ('s_bench1', 'we_bench', 60, 8, 0, NULL),
  ('s_bench2', 'we_bench', NULL, NULL, 0, NULL),
  ('s_plank1', 'we_plank', NULL, NULL, 1, '2026-01-01T00:00:00Z'),
  ('s_squat1', 'we_squat', 100, 5, 0, NULL);
"""

SNS_SEED = """
INSERT INTO sns_app.users VALUES ('alice', 'Alice', 'h1'), ('bob', 'Bob', 'h2'), ('carol', 'Carol', 'h3');
INSERT INTO sns_app.user_contacts VALUES ('alice', 'alice@example.com'), ('bob', 'bob@example.com');
INSERT INTO sns_app.follows VALUES ('alice', 'bob');
INSERT INTO sns_app.posts VALUES (1, 'bob', 'public', 'b1', 0), (2, 'bob', 'followers', 'b2', 0),
  (3, 'carol', 'followers', 'c3', 0), (4, 'carol', 'private', 'c4', 0), (5, 'alice', 'private', 'a5', 0);
"""

CLUB_SEED = """
INSERT INTO club_app.teams VALUES ('t_open', 'Open', 1, 'code-open'), ('t_core', 'Core', 0, 'code-core'),
  ('t_side', 'Side', 0, 'code-side');
INSERT INTO club_app.members VALUES ('t_open', 'dave'), ('t_core', 'alice'), ('t_core', 'bob'), ('t_side', 'carol');
"""

LEDGER_SEED = """
INSERT INTO ledger_app.currencies VALUES ('EUR', 'Euro'), ('USD', 'US dollar'), ('JPY', 'Yen');
INSERT INTO ledger_app.accounts VALUES ('acc_alice', 'alice', 'Checking'), ('acc_bob', 'bob', 'Savings');
INSERT INTO ledger_app.subscriptions VALUES ('sub_bob', 'acc_bob', 'EUR', 'Streaming'),
  ('sub_alice', 'acc_alice', 'USD', 'Gym');
"""


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Database(unittest.TestCase):
    app = ""
    fixture_file = ""  # the fixture's file name when it is not the app prefix (heart_device is app heart)
    patch: dict = {}  # rule entries that replace the fixture's, by id
    trace = False  # build the app state with the trace (pg.emit(trace=True); test_trace.py)
    users: tuple[str, ...] = ()
    seed = ""

    def setUp(self):
        self.db = f"exoapp_test_{self.app}_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {self.db}")
        schema, rules = fixture(self.fixture_file or self.app, self.patch)
        with self.admin() as c:
            c.execute(pg.emit(schema, rules, trace=self.trace))
            for u in self.users:
                c.execute(pg.user_sql(self.app, u))
            self.load(self.seed)
        self.open: list = []

    def tearDown(self):
        for c in self.open:
            c.close()
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"DROP DATABASE {self.db} WITH (FORCE)")

    def admin(self):
        return psycopg.connect(make_conninfo(DSN, dbname=self.db), autocommit=True)

    def load(self, sql: str) -> None:
        """Rows as the app's migration loads them: no triggers, no checks."""
        with self.admin() as c:
            c.execute("SET session_replication_role = replica;\n" + sql)

    def value(self, sql: str):
        with self.admin() as c:
            row = c.execute(sql).fetchone()
            return row[0] if row else None

    def connect(self, user: str, **kw):
        c = psycopg.connect(make_conninfo(DSN, dbname=self.db, user=pg.role_name(self.app, user)), **kw)
        self.open.append(c)
        return c

    def run_as(self, user: str, *statements: str):
        """One transaction of statements as the user; the last statement's rows when it returns any."""
        c = self.connect(user)
        rows = None
        for s in statements:
            cur = c.execute(s)
            rows = cur.fetchall() if cur.description else cur.rowcount
        c.commit()
        return rows

    def refused(self, error, user: str, *statements: str) -> str:
        with self.assertRaises(error) as cm:
            self.run_as(user, *statements)
        return str(cm.exception)


class HeartWithoutIdTrigger(Database):
    """A table whose state spec has no trigger that sets its key: the insert still gets a new uuid (v7) as its id."""
    app, users, seed = "heart", ("alice",), HEART_SEED
    patch = {"workouts.T1": {"trigger": [{"timing": "before", "events": ["insert"],
                                          "body": "NEW.user_id := me();"}]}}

    def test_an_insert_that_leaves_out_the_key_gets_a_uuid_v7(self):
        rows = self.run_as("alice", "INSERT INTO heart.workouts (name) VALUES ('thursday') RETURNING id")
        ident = rows[0][0]
        self.assertEqual(str(uuid.UUID(ident)), ident)
        self.assertEqual(uuid.UUID(ident).version, 7)
        again = self.run_as("alice", "INSERT INTO heart.workouts (name) VALUES ('friday') RETURNING id")[0][0]
        self.assertNotEqual(again, ident)


class Heart(Database):
    app, users, seed = "heart", ("alice", "bob"), HEART_SEED

    def test_tick_with_weight_commits_and_the_trigger_stamps_it(self):
        rows = self.run_as("alice", "UPDATE heart.sets SET completed = 1 WHERE id = 's_bench1' RETURNING completed_at")
        self.assertIsNotNone(rows[0][0])

    def test_a_ticked_barbell_set_without_weight_is_refused_at_commit(self):
        msg = self.refused(errors.CheckViolation, "alice",
                           "UPDATE heart.sets SET completed = 1, reps = 5 WHERE id = 's_bench2'")
        self.assertIn("across.S1", msg)
        self.assertIn("s_bench2", msg)
        self.assertEqual(self.value("SELECT completed FROM heart_app.sets WHERE id = 's_bench2'"), 0)

    def test_a_constraint_of_one_table(self):
        self.assertIn("sets.S1", self.refused(errors.CheckViolation, "alice",
                                              "UPDATE heart.sets SET weight = -5 WHERE id = 's_bench1'"))
        self.run_as("alice", "UPDATE heart.sets SET weight = 0 WHERE id = 's_bench1'")

    def test_reclassifying_an_exercise_selects_the_constraint_on_its_sets(self):
        msg = self.refused(errors.CheckViolation, "alice",
                           "UPDATE heart.exercises SET kind = 'barbell' WHERE id = 'e_plank'")
        self.assertIn("across.S1", msg)
        self.assertIn("s_plank1", msg)

    def test_the_state_may_break_a_constraint_until_commit(self):
        self.run_as("alice", "UPDATE heart.sets SET completed = 1 WHERE id = 's_bench2'",
                    "UPDATE heart.sets SET weight = 50, reps = 5 WHERE id = 's_bench2'")
        self.assertEqual(self.value("SELECT completed FROM heart_app.sets WHERE id = 's_bench2'"), 1)

    def test_rows_that_broke_it_before_do_not_refuse_other_writes(self):
        self.load("INSERT INTO heart_app.sets VALUES ('s_bad', 'we_bench', NULL, 5, 1, '2026-01-01T00:00:00Z');")
        self.run_as("alice", "UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'")
        self.run_as("alice", "UPDATE heart.sets SET reps = 6 WHERE id = 's_bad'")  # still breaking it, not newly
        msg = self.refused(errors.CheckViolation, "alice",
                           "UPDATE heart.sets SET completed = 1, reps = 5 WHERE id = 's_bench2'")
        self.assertIn("s_bench2", msg)
        self.assertNotIn("s_bad", msg)

    def test_other_users_rows_are_absent(self):
        self.assertEqual(sorted(r[0] for r in self.run_as("alice", "SELECT id FROM heart.sets")),
                         ["s_bench1", "s_bench2", "s_plank1"])
        self.assertEqual(self.run_as("alice", "UPDATE heart.sets SET reps = 1 WHERE id = 's_squat1'"), 0)
        self.assertEqual(self.run_as("alice", "DELETE FROM heart.sets WHERE id = 's_squat1'"), 0)
        self.assertEqual(self.value("SELECT reps FROM heart_app.sets WHERE id = 's_squat1'"), 5)

    def test_a_write_outside_the_sentence_is_refused_with_its_id(self):
        msg = self.refused(errors.InsufficientPrivilege, "alice",
                           "UPDATE heart.sets SET exercise_id = 'we_squat' WHERE id = 's_bench1'")
        self.assertIn("sets.A2", msg)
        msg = self.refused(errors.InsufficientPrivilege, "alice",
                           "INSERT INTO heart.sets (exercise_id, reps) VALUES ('we_squat', 3)")
        self.assertIn("sets.A2", msg)

    def test_columns_the_app_sets_are_refused(self):
        self.refused(errors.InsufficientPrivilege, "alice",
                     "UPDATE heart.sets SET completed_at = 'x' WHERE id = 's_bench1'")

    def test_inserts_get_what_the_app_fills(self):
        rows = self.run_as("alice", "INSERT INTO heart.workouts (name) VALUES ('wednesday') RETURNING id, user_id")
        self.assertTrue(rows[0][0])
        self.assertEqual(rows[0][1], "alice")
        rows = self.run_as("alice", "INSERT INTO heart.sets (exercise_id, weight, reps) VALUES ('we_bench', 40, 10) "
                                    "RETURNING completed")
        self.assertEqual(rows[0][0], 0)

    def test_the_full_tables_and_other_users_are_out_of_reach(self):
        self.refused(errors.InsufficientPrivilege, "alice", "SELECT * FROM heart_app.sets")
        self.refused(errors.InsufficientPrivilege, "alice", "SELECT * FROM exoapp_sys.users")
        self.refused(errors.InsufficientPrivilege, "alice", f"SET ROLE {pg.role_name('heart', 'bob')}")
        self.assertEqual(self.run_as("alice", "SELECT me()"), [("alice",)])

    def test_two_concurrent_rests_cannot_both_commit(self):
        a, b = self.connect("alice"), self.connect("alice")
        a.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:01:30Z')")
        b.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:02:00Z')")
        outcomes = []
        for c in (a, b):
            try:
                c.commit()
                outcomes.append("committed")
            except (errors.SerializationFailure, errors.CheckViolation) as e:
                outcomes.append(type(e).__name__)
        self.assertEqual(sorted(outcomes), ["SerializationFailure", "committed"])
        self.assertEqual(self.value("SELECT count(*) FROM heart_app.rest WHERE user_id = 'alice'"), 1)

    def test_a_writing_transaction_must_be_serializable(self):
        c = self.connect("alice")
        c.isolation_level = psycopg.IsolationLevel.READ_COMMITTED
        c.execute("INSERT INTO heart.rest (ends_at) VALUES ('2026-01-01T10:01:30Z')")
        with self.assertRaises(errors.FeatureNotSupported) as cm:
            c.commit()
        self.assertIn("SERIALIZABLE", str(cm.exception))

    def test_the_clock_can_be_frozen(self):
        with self.admin() as c:
            c.execute("INSERT INTO exoapp_sys.clock VALUES ('2026-03-01 10:00:00+00')")
        rows = self.run_as("alice", "UPDATE heart.sets SET completed = 1 WHERE id = 's_bench1' RETURNING completed_at")
        self.assertEqual(rows[0][0], "2026-03-01T10:00:00Z")

    def test_an_update_no_sentence_allows_is_refused_by_the_access_trigger(self):
        # workout_exercises.A2 only adds: the user holds UPDATE on its user-set columns so the access trigger, not
        # PostgreSQL's privilege check, refuses it and says why
        msg = self.refused(errors.InsufficientPrivilege, "alice",
                           "UPDATE heart.workout_exercises SET exercise_id = 'e_plank' WHERE id = 'we_bench'")
        self.assertIn("no access sentence of heart.workout_exercises lets the user change rows", msg)
        self.assertIn("workout_exercises.A2", msg)

    def test_the_users_may_not_rewrite_the_bookkeeping(self):
        self.refused(errors.InsufficientPrivilege, "alice", "SELECT set_config('exoapp.sel', '', true)")

    def test_prepare_transaction_runs_the_checks(self):
        if str(self.value("SHOW max_prepared_transactions")) == "0":
            self.skipTest("the server has max_prepared_transactions = 0")
        c = self.connect("alice", autocommit=True)
        c.execute("BEGIN")
        c.execute("UPDATE heart.sets SET completed = 1, reps = 5 WHERE id = 's_bench2'")
        with self.assertRaises(errors.CheckViolation) as cm:
            c.execute("PREPARE TRANSACTION 'exo_bad'")
        self.assertIn("across.S1", str(cm.exception))
        c.execute("BEGIN")
        c.execute("UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'")
        c.execute("PREPARE TRANSACTION 'exo_good'")
        self.assertEqual(self.value("SELECT reps FROM heart_app.sets WHERE id = 's_bench1'"), 8)
        c.execute("COMMIT PREPARED 'exo_good'")
        self.assertEqual(self.value("SELECT reps FROM heart_app.sets WHERE id = 's_bench1'"), 9)
        self.assertEqual(self.value("SELECT count(*) FROM pg_prepared_xacts"), 0)


class Sns(Database):
    app, users, seed = "sns", ("alice", "bob", "carol"), SNS_SEED

    def test_each_user_sees_what_a1_says(self):
        self.assertEqual([r[0] for r in self.run_as("alice", "SELECT id FROM sns.posts ORDER BY id")], [1, 2, 5])
        self.assertEqual([r[0] for r in self.run_as("carol", "SELECT id FROM sns.posts ORDER BY id")], [1, 3, 4])

    def test_a_visible_row_the_user_may_not_change_is_refused_with_the_id(self):
        self.assertEqual(self.run_as("alice", "UPDATE sns.posts SET body = 'edited' WHERE id = 5"), 1)
        msg = self.refused(errors.InsufficientPrivilege, "alice", "UPDATE sns.posts SET body = 'x' WHERE id = 1")
        self.assertIn("posts.A3", msg)
        self.assertEqual(self.value("SELECT body FROM sns_app.posts WHERE id = 1"), "b1")
        self.assertIn("posts.A3", self.refused(errors.InsufficientPrivilege, "alice", "DELETE FROM sns.posts "
                                                                                     "WHERE id = 1"))
        self.assertEqual(self.run_as("alice", "DELETE FROM sns.posts WHERE id = 3"), 0)  # not alice's to see
        self.assertIn("users.A2", self.refused(errors.InsufficientPrivilege, "alice",
                                               "UPDATE sns.users SET name = 'B' WHERE id = 'bob'"))
        self.assertEqual(self.run_as("alice", "UPDATE sns.users SET name = 'Al' WHERE id = 'alice'"), 1)

    def test_a_hidden_column_is_not_in_the_agents_table(self):
        c = self.connect("alice")
        cur = c.execute("SELECT * FROM sns.users")
        self.assertEqual([d.name for d in cur.description], ["id", "name"])
        c.rollback()
        self.refused(errors.UndefinedColumn, "alice", "SELECT password_hash FROM sns.users")

    def test_a_column_some_viewers_may_not_see_lives_in_its_own_table(self):
        self.assertEqual(self.run_as("alice", "SELECT user_id, email FROM sns.user_contacts"),
                         [("alice", "alice@example.com")])

    def test_the_apps_writes_reach_rows_the_user_may_not_write(self):
        self.run_as("alice", "INSERT INTO sns.likes (post_id) VALUES (1)")
        self.assertEqual(self.value("SELECT like_count FROM sns_app.posts WHERE id = 1"), 1)
        self.run_as("alice", "DELETE FROM sns.likes WHERE post_id = 1")
        self.assertEqual(self.value("SELECT like_count FROM sns_app.posts WHERE id = 1"), 0)
        self.assertIn("likes.A2", self.refused(errors.InsufficientPrivilege, "alice",
                                               "INSERT INTO sns.likes (post_id) VALUES (4)"))

    def test_a_write_condition_spells_out_the_rows_the_user_sees(self):
        # likes.A2 reads every post, so it writes posts.A1's condition into its subquery: alice follows bob, so she
        # may like his followers-only post 2 but not carol's followers-only post 3
        self.run_as("alice", "INSERT INTO sns.likes (post_id) VALUES (2)")
        self.assertIn("likes.A2", self.refused(errors.InsufficientPrivilege, "alice",
                                               "INSERT INTO sns.likes (post_id) VALUES (3)"))
        self.assertEqual(self.value("SELECT string_agg(id || ':' || like_count, ',' ORDER BY id) FROM sns_app.posts "
                                    "WHERE id IN (2, 3)"), "2:1,3:0")

    def test_a_new_post_gets_what_the_app_fills(self):
        rows = self.run_as("alice", "INSERT INTO sns.posts (visibility, body) VALUES ('public', 'hi') "
                                    "RETURNING id, author_id, like_count")
        self.assertEqual(rows, [(6, "alice", 0)])
        self.refused(errors.InsufficientPrivilege, "alice", "UPDATE sns.posts SET like_count = 9 WHERE id = 5")

    def test_one_statement_may_change_two_tables(self):
        # the shape of the paper's Section 5 example: an UPDATE ... RETURNING whose rows feed an INSERT
        self.run_as("alice", "WITH u AS (UPDATE sns.posts SET body = body || '!' WHERE id = 5 RETURNING id) "
                             "INSERT INTO sns.likes (post_id) SELECT id FROM u")
        self.assertEqual(self.value("SELECT body || ' ' || like_count FROM sns_app.posts WHERE id = 5"), "a5! 1")


class Club(Database):
    """teams.A1 reads club.members, members.A1 reads club.teams and club.members: through the agent's views each
    policy would expand the other's without end (SQLSTATE 42P17, Firefly III's role_user). The conditions decide from
    every row of the tables they read, so a user sees the members of a team through the user's own membership."""
    app, users, seed = "club", ("alice", "bob", "carol", "dave"), CLUB_SEED

    def rows(self, user: str, sql: str) -> list:
        return sorted(self.run_as(user, sql))

    def test_conditions_that_read_each_other_decide_from_every_row(self):
        for user, teams, members in (
                ("alice", ["t_core", "t_open"], [("t_core", "alice"), ("t_core", "bob"), ("t_open", "dave")]),
                ("carol", ["t_open", "t_side"], [("t_open", "dave"), ("t_side", "carol")]),
                ("dave", ["t_open"], [("t_open", "dave")])):
            self.assertEqual([r[0] for r in self.rows(user, "SELECT id FROM club.teams")], teams, user)
            self.assertEqual(self.rows(user, "SELECT team_id, user_id FROM club.members"), members, user)

    def test_a_write_condition_reads_every_row_and_names_the_user(self):
        # teams.A2 reads every member and names the user: alice changes her team, not the public team she only sees
        self.assertEqual(self.run_as("alice", "UPDATE club.teams SET name = 'Core!' WHERE id = 't_core'"), 1)
        self.assertIn("teams.A2", self.refused(errors.InsufficientPrivilege, "alice",
                                               "UPDATE club.teams SET name = 'x' WHERE id = 't_open'"))
        self.assertEqual(self.run_as("alice", "UPDATE club.teams SET name = 'x' WHERE id = 't_side'"), 0)
        self.assertEqual(self.value("SELECT string_agg(name, ',' ORDER BY id) FROM club_app.teams"), "Core!,Open,Side")

    def test_the_full_views_show_no_hidden_column_and_no_user_reaches_them(self):
        # the users hold SELECT on the full views (a policy's subquery needs it) but no USAGE on exoapp_full: by name,
        # by a table's oid (table_to_xml) or inside a query string, the schema is looked up first and refused
        self.assertEqual(self.value("SELECT string_agg(attname, ',' ORDER BY attnum) FROM pg_attribute WHERE "
                                    "attrelid = 'exoapp_full.teams'::regclass AND attnum > 0"), "id,name,public")
        self.refused(errors.UndefinedColumn, "alice", "SELECT invite_code FROM club.teams")
        oid = self.value("SELECT 'exoapp_full.members'::regclass::oid")
        for sql in ("SELECT * FROM exoapp_full.members", "SELECT invite_code FROM exoapp_full.teams",
                    f"SELECT table_to_xml({oid}::regclass, true, false, '')",
                    "SELECT query_to_xml('SELECT * FROM exoapp_full.members', true, false, '')"):
            self.assertIn("permission denied for schema exoapp_full",
                          self.refused(errors.InsufficientPrivilege, "carol", sql), sql)


class Ledger(Database):
    """Write conditions decide from every row (pg.py, What an access condition reads): currencies.A2 reads every
    user's subscriptions, though each user sees only their own; subscriptions.A2 names the parent account's owner."""
    app, users, seed = "ledger", ("alice", "bob", "carol"), LEDGER_SEED

    def test_a_currency_another_users_subscription_uses_cannot_be_deleted(self):
        self.assertEqual(self.run_as("alice", "SELECT id FROM ledger.subscriptions"), [("sub_alice",)])
        self.assertEqual(self.run_as("carol", "SELECT count(*) FROM ledger.subscriptions"), [(0,)])
        for user, code in (("alice", "EUR"), ("carol", "EUR"), ("carol", "USD")):
            msg = self.refused(errors.InsufficientPrivilege, user, f"DELETE FROM ledger.currencies WHERE id = '{code}'")
            self.assertIn("currencies.A2: the user may not delete this row of ledger.currencies", msg)
            for hidden in ("sub_bob", "Streaming", "acc_bob", "sub_alice", "Gym"):  # the refusal reveals no row
                self.assertNotIn(hidden, msg)
        self.assertEqual(self.run_as("carol", "DELETE FROM ledger.currencies WHERE id = 'JPY'"), 1)
        self.assertEqual(self.value("SELECT string_agg(id, ',' ORDER BY id) FROM ledger_app.currencies"), "EUR,USD")

    def test_a_write_condition_that_names_a_parent_checks_its_owner(self):
        msg = self.refused(errors.InsufficientPrivilege, "alice", "INSERT INTO ledger.subscriptions (account_id, "
                                                                  "currency_id, name) VALUES ('acc_bob', 'EUR', 'x')")
        self.assertIn("subscriptions.A2", msg)
        self.assertEqual(self.run_as("alice", "INSERT INTO ledger.subscriptions (account_id, currency_id, name) "
                                              "VALUES ('acc_alice', 'EUR', 'Music')"), 1)
        self.assertEqual(self.value("SELECT string_agg(name, ',' ORDER BY name) FROM ledger_app.subscriptions WHERE "
                                    "account_id = 'acc_bob'"), "Streaming")

    def test_no_user_reaches_the_full_views_or_the_access_functions(self):
        self.assertIn("permission denied for schema exoapp_full",
                      self.refused(errors.InsufficientPrivilege, "alice", "SELECT * FROM exoapp_full.subscriptions"))
        self.assertIn("permission denied for schema exoapp_sys",
                      self.refused(errors.InsufficientPrivilege, "alice", "SELECT exoapp_sys.access_currencies()"))
        self.assertEqual(self.value("SELECT prosecdef FROM pg_proc WHERE oid = 'exoapp_sys.access_currencies'::regproc"),
                         True)


class LedgerUnscoped(Database):
    """subscriptions.A2 translated without the parent's owner: the condition sees bob's account, so alice's
    subscription on it goes through. Naming the parent is not enough; the condition must name its owner."""
    app, users, seed = "ledger", ("alice", "bob"), LEDGER_SEED
    patch = {"subscriptions.A2": {"write": {"insert": {
        "rows": "EXISTS (SELECT 1 FROM ledger.accounts a WHERE a.id = NEW.account_id)",
        "columns": ["account_id", "currency_id", "name"]}}}}

    def test_a_parent_condition_without_its_owner_lets_another_users_parent_through(self):
        self.assertEqual(self.run_as("alice", "INSERT INTO ledger.subscriptions (account_id, currency_id, name) "
                                              "VALUES ('acc_bob', 'EUR', 'x')"), 1)
        self.assertEqual(self.value("SELECT count(*) FROM ledger_app.subscriptions WHERE account_id = 'acc_bob'"), 2)
        self.assertEqual(self.run_as("alice", "SELECT id FROM ledger.subscriptions"), [("sub_alice",)])


def _col(name: str, type_: str, set_by: str = "user", time: S.TimeSpec | None = None, key: bool = False) -> S.Column:
    text = S.Text(name, name, [], [], 1)
    return S.Column(name, 1, type_, type_, "", time, key, (set_by,), text)


class Ports(unittest.TestCase):
    """A port keeps the app's tables and adds the ones the app's database lacks (Firefly III lacks 7: its runtime
    tables and the queues the port adds), in the app's own conventions."""

    def test_reserved_key_words_are_quoted(self):
        self.assertEqual([pg.ident(n) for n in ("end", "order", "user", "date", "start", "2fa_tokens")],
                         ['"end"', '"order"', '"user"', "date", "start", '"2fa_tokens"'])

    def test_an_added_table_takes_the_apps_conventions(self):
        t = S.Table("ff", "exports", "stored", 1, columns=[
            _col("id", "integer", "app"),
            _col("created_at", "time", "app", S.TimeSpec("ISO 8601 text in local time", "moment")),
            _col("start", "time", "user", S.TimeSpec("ISO 8601 text in local time", "day")),
            _col("end", "time", "user", S.TimeSpec("ISO 8601 text in local time", "day")),
            _col("test_only", "bool"), _col("account_ids", "json")])
        text = pg.port_table_text(t, "ff.exports")
        for line in ("id bigint GENERATED BY DEFAULT AS IDENTITY", "created_at timestamp(0) without time zone",
                     "start date", '"end" date', "test_only boolean", "account_ids jsonb", "PRIMARY KEY (id)"):
            self.assertIn(line, text)
        keyless = S.Table("ff", "write_options", "runtime", 1, columns=[_col("user_id", "integer", "app")])
        self.assertNotIn("PRIMARY KEY", pg.port_table_text(keyless, "ff.write_options"))

    def test_a_policy_names_its_own_row_by_the_tables_own_name(self):
        # ListenBrainz 2022: playlist__playlist_collaborator is the table playlist.playlist_collaborator
        base, name = "public,playlist", "playlist__playlist_collaborator"
        own = (f"EXISTS (SELECT 1 FROM {pg.FULL}.playlist__playlist p WHERE p.id = {name}.playlist_id AND "
               f"(p.public OR EXISTS (SELECT 1 FROM {pg.FULL}.{name} c2 WHERE c2.playlist_id = p.id)))")
        self.assertIn("= playlist_collaborator.playlist_id", pg._own_row(own, name, base))
        self.assertIn(f"{pg.FULL}.{name} c2", pg._own_row(own, name, base))  # the aliased read stays
        unaliased = f"{name}.collaborator_id = me() OR EXISTS (SELECT 1 FROM {pg.FULL}.{name} WHERE true)"
        self.assertEqual(pg._own_row(unaliased, name, base), unaliased)  # a bare name may be the subquery's
        self.assertEqual(pg._own_row("notes.owner_id = me()", "notes", base), "notes.owner_id = me()")

    def test_a_port_makes_a_table_only_when_the_app_lacks_it(self):
        schema, rules = fixture("heart_device")
        script = pg.emit(schema, rules, base="heart_port", create=False, owner="heart_port_owner")
        self.assertIn("IF to_regclass('heart_port.rest') IS NULL THEN", script)
        self.assertIn("ALTER TABLE heart_port.outbox OWNER TO heart_port_owner;", script)
        self.assertNotIn("CREATE SCHEMA IF NOT EXISTS heart_port ", script)


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class PortDatabase(unittest.TestCase):
    """emit(create=False) over a base schema that lacks the fixture's runtime table (rest) and queue table (outbox)."""

    def setUp(self):
        self.db = f"exoapp_test_port_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {self.db}")
            c.execute("DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'heart_port_owner') THEN "
                      "CREATE ROLE heart_port_owner NOLOGIN; END IF; END $r$")

    def tearDown(self):
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"DROP DATABASE {self.db} WITH (FORCE)")

    def admin(self):
        return psycopg.connect(make_conninfo(DSN, dbname=self.db), autocommit=True)

    def build(self, app_sql: str = "") -> None:
        schema, rules = fixture("heart_device")
        with self.admin() as c:
            c.execute("CREATE SCHEMA heart_port AUTHORIZATION heart_port_owner;" + app_sql)
            c.execute(pg.emit(schema, rules, base="heart_port", create=False, owner="heart_port_owner"))

    def rows(self, sql: str) -> list:
        with self.admin() as c:
            return c.execute(sql).fetchall()

    def test_the_tables_the_app_lacks_are_made_and_owned_like_its_own(self):
        self.build()
        self.assertEqual(dict(self.rows("SELECT tablename, tableowner FROM pg_tables WHERE schemaname = 'heart_port'")),
                         {"rest": "heart_port_owner", "outbox": "heart_port_owner"})
        self.assertEqual(self.rows("SELECT data_type FROM information_schema.columns WHERE table_schema = "
                                   "'heart_port' AND table_name = 'rest' AND column_name = 'ends_at'"),
                         [("timestamp with time zone",)])
        self.assertIn(("r0_runtime",), self.rows("SELECT tgname FROM pg_trigger WHERE tgrelid = 'heart_port.rest'::regclass"))
        self.assertEqual(self.rows("SELECT count(*) FROM pg_constraint WHERE conrelid = 'heart_port.outbox'::regclass "
                                   "AND contype = 'p'"), [(1,)])
        self.assertEqual(self.rows("SELECT count(*) FROM heart.outbox"), [(0,)])  # the agent's view over it

    def test_a_table_the_app_has_is_left_as_the_app_made_it(self):
        self.build("CREATE TABLE heart_port.rest (id text PRIMARY KEY, user_id text, ends_at text, app_note text);"
                   "ALTER TABLE heart_port.rest OWNER TO heart_port_owner;")
        cols = self.rows("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = "
                         "'heart_port' AND table_name = 'rest' ORDER BY ordinal_position")
        self.assertEqual(cols, [("id", "text"), ("user_id", "text"), ("ends_at", "text"), ("app_note", "text")])
        self.assertEqual(self.rows("SELECT to_regclass('heart_port.outbox') IS NOT NULL"), [(True,)])


# The atlas fixture: a port over an app that keeps its tables in two schemas, main_s (the default) and stats, with a
# table named counts in both; a table of stats has the state spec's name stats__<table> (schema.app_table).
ATLAS_APP = """
CREATE SCHEMA main_s AUTHORIZATION atlas_owner; CREATE SCHEMA stats AUTHORIZATION atlas_owner;
CREATE TABLE main_s.notes (id text PRIMARY KEY, owner_id text NOT NULL, body text);
CREATE TABLE main_s.counts (id text PRIMARY KEY, label text);
CREATE TABLE stats.daily (owner_id text PRIMARY KEY, n integer NOT NULL);
CREATE TABLE stats.counts (id text PRIMARY KEY, label text);
ALTER TABLE main_s.notes OWNER TO atlas_owner; ALTER TABLE main_s.counts OWNER TO atlas_owner;
ALTER TABLE stats.daily OWNER TO atlas_owner; ALTER TABLE stats.counts OWNER TO atlas_owner;
INSERT INTO main_s.counts VALUES ('c1', 'main');
INSERT INTO stats.counts VALUES ('c1', 'stats');
"""


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class AtlasPort(unittest.TestCase):
    """emit(create=False) with base='main_s,stats': every agent view, rule and check reaches its own schema's table."""
    base = "main_s,stats"

    def setUp(self):
        self.db = f"exoapp_test_atlas_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {self.db}")
            c.execute("DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'atlas_owner') THEN "
                      "CREATE ROLE atlas_owner NOLOGIN; END IF; END $r$")
        self.schema, rules = fixture("atlas")
        with self.admin() as c:
            c.execute(ATLAS_APP)
            c.execute(pg.emit(self.schema, rules, base=self.base, create=False, owner="atlas_owner"))
            for u in ("alice", "bob"):
                c.execute(pg.user_sql("atlas", u))
        self.open: list = []

    def tearDown(self):
        for c in self.open:
            c.close()
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"DROP DATABASE {self.db} WITH (FORCE)")

    def admin(self, **kw):
        kw.setdefault("autocommit", True)
        return psycopg.connect(make_conninfo(DSN, dbname=self.db), **kw)

    def as_user(self, user: str, *statements: str):
        c = psycopg.connect(make_conninfo(DSN, dbname=self.db, user=pg.role_name("atlas", user)))
        self.open.append(c)
        rows = None
        for s in statements:
            cur = c.execute(s)
            rows = cur.fetchall() if cur.description else cur.rowcount
        c.commit()
        return rows

    def test_a_name_in_both_schemas_reads_each_schemas_table(self):
        self.assertEqual(self.as_user("alice", "SELECT label FROM atlas.counts"), [("main",)])
        self.assertEqual(self.as_user("alice", "SELECT label FROM atlas.stats__counts"), [("stats",)])

    def test_a_trigger_writes_into_the_other_schema(self):
        self.as_user("alice", "INSERT INTO atlas.notes (id, owner_id, body) VALUES ('n1', 'alice', 'hi')")
        with self.admin() as c:
            self.assertEqual(c.execute("SELECT owner_id, n FROM stats.daily").fetchall(), [("alice", 1)])
        self.assertEqual(self.as_user("alice", "SELECT n FROM atlas.stats__daily"), [(1,)])
        self.assertEqual(self.as_user("bob", "SELECT n FROM atlas.stats__daily"), [])

    def test_a_constraint_reads_both_schemas_and_refuses_at_commit(self):
        self.as_user("alice", "INSERT INTO atlas.notes (id, owner_id, body) VALUES ('n1', 'alice', 'hi')")
        c = self.admin(autocommit=False)
        self.open.append(c)
        c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        c.execute("UPDATE stats.daily SET n = 5 WHERE owner_id = 'alice'")  # more than her one note
        with self.assertRaises(errors.CheckViolation) as cm:
            c.commit()
        self.assertIn("across.S1", str(cm.exception))

    def test_tables_read_names_the_other_schemas_table_by_its_state_spec_name(self):
        with self.admin() as c:
            self.assertEqual(pg.tables_read(c, self.schema, self.base),
                             {"across.S1": ["atlas.notes", "atlas.stats__daily"]})

    def test_the_user_reaches_no_schema_of_the_app(self):
        for rel in ("main_s.notes", "stats.daily"):
            with self.assertRaises(errors.InsufficientPrivilege):
                self.as_user("alice", f"SELECT * FROM {rel}")


# The journal fixture: the Owner and Delete declarations, two triggers run at COMMIT (entries.T1 keeps an entry's
# line count and total, lines.T1 points the runtime journal.focus at an entry) and a constraint on what entries.T1
# writes, in the zone Asia/Seoul (dataact REQUIREMENTS.md §논문 서술: the lines on a table entry's declarations, on
# when triggers run, and on the time zone).
JOURNAL_SEED = """
INSERT INTO journal_app.entries VALUES ('e_alice', 'alice', 'Monday', 0, 1, 30, NULL),
  ('e_pin', 'alice', 'Pinned', 1, 0, 0, NULL), ('e_bob', 'bob', 'Tuesday', 0, 0, 0, NULL);
INSERT INTO journal_app.lines VALUES ('l1', 'e_alice', 30);
INSERT INTO exoapp_sys.clock VALUES ('2026-11-24 10:00:00+00');
"""


class Journal(Database):
    app, users, seed = "journal", ("alice", "bob"), JOURNAL_SEED

    def test_the_app_fills_the_owner_of_a_users_new_row(self):
        rows = self.run_as("alice", "INSERT INTO journal.entries (id, title, pinned) VALUES ('e_new', 'New', 0) "
                                    "RETURNING owner_id")
        self.assertEqual(rows, [("alice",)])
        self.assertEqual(self.value("SELECT owner_id FROM journal_app.entries WHERE id = 'e_new'"), "alice")
        # the column is the app's: a user's INSERT cannot name it, not even with the user's own id
        self.refused(errors.InsufficientPrivilege, "alice",
                     "INSERT INTO journal.entries (id, owner_id, title) VALUES ('e_x', 'alice', 'x')")

    def test_a_delete_keeps_the_row_counts_it_and_hides_it(self):
        c = self.connect("alice")
        cur = c.execute("DELETE FROM journal.entries WHERE id = 'e_alice'")
        self.assertEqual(cur.rowcount, 1)  # not the silent zero a skipping trigger would report
        c.commit()
        self.assertEqual(self.run_as("alice", "SELECT id FROM journal.entries ORDER BY id"), [("e_pin",)])
        # kept, with the delete's time in the column's stored form: local text in Asia/Seoul, 10:00 UTC -> 19:00
        self.assertEqual(self.value("SELECT deleted_at FROM journal_app.entries WHERE id = 'e_alice'"),
                         "2026-11-24T19:00:00")
        # entries.T2 ran on that change and deleted the entry's lines; entries.T1 then counted them at COMMIT
        self.assertEqual(self.value("SELECT count(*) FROM journal_app.lines WHERE entry_id = 'e_alice'"), 0)
        self.assertEqual(self.value("SELECT line_count || '/' || total FROM journal_app.entries WHERE id = 'e_alice'"),
                         "0/0")

    def test_a_delete_meets_the_delete_sentences(self):
        message = self.refused(errors.InsufficientPrivilege, "alice", "DELETE FROM journal.entries WHERE id = 'e_pin'")
        self.assertIn("entries.A3", message)
        self.assertIsNone(self.value("SELECT deleted_at FROM journal_app.entries WHERE id = 'e_pin'"))
        # a row the user does not see is not reached at all
        self.assertEqual(self.run_as("alice", "DELETE FROM journal.entries WHERE id = 'e_bob'"), 0)
        self.assertIsNone(self.value("SELECT deleted_at FROM journal_app.entries WHERE id = 'e_bob'"))

    def test_a_commit_trigger_runs_at_commit_before_the_constraints(self):
        c = self.connect("alice")
        c.execute("INSERT INTO journal.lines VALUES ('l2', 'e_alice', 50)")
        # in the middle of the transaction the trigger has not run yet
        self.assertEqual(c.execute("SELECT total FROM journal.entries WHERE id = 'e_alice'").fetchone(), (30,))
        c.commit()
        self.assertEqual(self.value("SELECT line_count || '/' || total FROM journal_app.entries WHERE id = 'e_alice'"),
                         "2/80")
        # the constraint sees what the trigger wrote: a total over 100 is refused at COMMIT, and so is the line
        message = self.refused(errors.CheckViolation, "alice", "INSERT INTO journal.lines VALUES ('l3', 'e_alice', 40)")
        self.assertIn("entries.S1", message)
        self.assertEqual(self.value("SELECT count(*) FROM journal_app.lines WHERE id = 'l3'"), 0)
        self.assertEqual(self.value("SELECT total FROM journal_app.entries WHERE id = 'e_alice'"), 80)

    def test_each_unit_runs_once_and_a_new_entry_is_counted(self):
        self.run_as("alice", "INSERT INTO journal.entries (id, title, pinned) VALUES ('e_two', 'Two', 0)",
                    "INSERT INTO journal.lines VALUES ('l4', 'e_two', 5), ('l5', 'e_two', 6)",
                    "UPDATE journal.lines SET amount = 7 WHERE id = 'l4'")
        self.assertEqual(self.value("SELECT line_count || '/' || total FROM journal_app.entries WHERE id = 'e_two'"),
                         "2/13")
        self.assertEqual(self.value("SELECT entry_id FROM journal_app.focus WHERE user_id = 'alice'"), "e_two")

    def test_every_session_runs_in_the_state_specs_zone(self):
        self.assertEqual(self.run_as("alice", "SELECT current_setting('TimeZone'), exoapp.zone()"),
                         [("Asia/Seoul", "Asia/Seoul")])


class JournalFailingBody(Database):
    """A commit-time body that fails names its rule and its unit, and the transaction is undone."""
    app, fixture_file, users, seed = "journal", "journal", ("alice",), JOURNAL_SEED
    patch = {"lines.T1": {"trigger": [{"timing": "commit", "units": [{"table": "journal.lines",
                                                                      "events": ["insert"], "key": "NEW.entry_id"}],
                                       "body": "RAISE EXCEPTION 'no focus for %', exoapp_unit;"}]}}

    def test_the_error_names_the_rule_and_the_unit(self):
        message = self.refused(errors.RaiseException, "alice", "INSERT INTO journal.lines VALUES ('l9', 'e_alice', 1)")
        self.assertIn("lines.T1, run at COMMIT for e_alice: no focus for e_alice", message)
        self.assertEqual(self.value("SELECT count(*) FROM journal_app.lines WHERE id = 'l9'"), 0)


class CommitOffline(unittest.TestCase):
    """A commit part is for a trigger run at COMMIT and the other way round; its units name the schema's tables."""

    def test_checked(self):
        import json
        schema = S.load(FIX / "journal.md")
        data = json.loads((FIX / "journal.compiled.json").read_text(encoding="utf-8"))
        rules = json.loads(json.dumps(data))
        rules["rules"]["entries.T2"]["trigger"][0]["timing"] = "commit"
        rules["rules"]["entries.T2"]["trigger"][0]["units"] = [{"table": "journal.nope", "events": ["update"],
                                                                 "key": "NEW.id"}]
        rules["rules"]["lines.T1"]["trigger"][0]["timing"] = "after"
        rules["rules"]["lines.T1"]["trigger"][0]["events"] = ["insert"]
        problems = pg.check(schema, pg.load_rules(rules))
        self.assertIn("entries.T2 part 1: a commit part is for a trigger run at COMMIT (`At COMMIT, once for each …`)",
                      problems)
        self.assertIn("entries.T2 part 1 unit 1: journal.nope is not a table of the schema", problems)
        self.assertIn("lines.T1 part 1: a trigger run at COMMIT translates to commit parts", problems)
        bad = json.loads(json.dumps(data))
        bad["rules"]["entries.T1"]["trigger"][0]["units"] = []
        with self.assertRaises(pg.RulesError) as cm:
            pg.load_rules(bad)
        self.assertIn("a commit part lists its units", str(cm.exception))


class Clock(unittest.TestCase):
    """Every read of PostgreSQL's clock reads the app's, exoapp.now(), in the type the read has (pg.py, Time)."""

    def test_each_read_becomes_exoapp_now_in_its_type(self):
        cases = {
            "SELECT now(), NOW ( ), pg_catalog.now()": "SELECT exoapp.now(), exoapp.now(), exoapp.now()",
            "SELECT transaction_timestamp(), statement_timestamp(), clock_timestamp()":
                "SELECT exoapp.now(), exoapp.now(), exoapp.now()",
            "SELECT CURRENT_TIMESTAMP, current_timestamp(0)":
                "SELECT exoapp.now(), (exoapp.now())::timestamp(0) with time zone",
            "SELECT CURRENT_DATE - 7, LOCALTIMESTAMP, localtimestamp(3)":
                "SELECT (exoapp.now())::date - 7, (exoapp.now())::timestamp without time zone, "
                "(exoapp.now())::timestamp(3) without time zone",
            "SELECT CURRENT_TIME, LOCALTIME(2)":
                "SELECT (exoapp.now())::time with time zone, (exoapp.now())::time(2) without time zone",
            "SELECT timeofday()": f"SELECT {pg.TIMEOFDAY}",
            "SELECT 'today'::date, date 'tomorrow', timestamp(0) with time zone 'yesterday', CAST('now' AS timestamptz)":
                "SELECT (date_trunc('day', exoapp.now()))::date, "
                "(date_trunc('day', exoapp.now()) + interval '1 day')::date, "
                "(date_trunc('day', exoapp.now()) - interval '1 day')::timestamp(0) with time zone, "
                "CAST((exoapp.now()) AS timestamptz)",
        }
        for sql, want in cases.items():
            self.assertEqual(pg.clock_sql(sql), want, sql)
            self.assertNotEqual(pg.clock_reads(sql), [], sql)
            self.assertEqual(pg.clock_reads(pg.clock_sql(sql)), [], sql)

    def test_strings_names_comments_and_other_schemas_stay(self):
        sql = ("SELECT 'now()', 'CURRENT_DATE', \"current_date\", t.localtime, exoapp.now(), other.now(), "
               "'now'::text, x AT TIME ZONE 'now' -- CURRENT_DATE\n/* now() */")
        self.assertEqual(pg.clock_sql(sql), sql)
        self.assertEqual(pg.clock_reads(sql), [])

    def test_a_body_in_dollar_quotes_is_rewritten_and_a_bare_now_may_be_left(self):
        f = ("CREATE FUNCTION wger.unix_now() RETURNS bigint LANGUAGE sql AS $f$ SELECT extract(epoch FROM now())"
             "::bigint + 0 * extract(epoch FROM statement_timestamp()) $f$")
        self.assertEqual(pg.clock_sql(f), "CREATE FUNCTION wger.unix_now() RETURNS bigint LANGUAGE sql AS $f$ SELECT "
                         "extract(epoch FROM exoapp.now())::bigint + 0 * extract(epoch FROM exoapp.now()) $f$")
        self.assertEqual(pg.clock_reads(f, bare_now=False), ["statement_timestamp()"])

    def test_the_script_embeds_every_rule_reading_the_apps_clock(self):
        # a trigger body, its WHEN, an access condition and a library function that ask for the time the ways
        # PostgreSQL has; the script's own reads are exoapp.now()'s fallback and the new app's uuid keys (UUID_V7)
        patch = {
            "outbox.T1": {"trigger": [{"timing": "before", "events": ["insert"],
                                       "when": "CURRENT_DATE > DATE '2000-01-01'",
                                       "body": "NEW.id := coalesce(NEW.id, to_char(LOCALTIMESTAMP, 'HH24MISS'));\n"
                                               "NEW.user_id := me();\nNEW.status := 'queued';\n"
                                               "NEW.priority := coalesce(NEW.priority, 0);"}]},
            "outbox.A1": {"read": {"visible": "user_id = me() AND clock_timestamp() > TIMESTAMPTZ '2000-01-01'"}},
        }
        schema, rules = fixture("heart_device", patch)
        self.assertEqual(list(rules.functions), ["estimate_1rm"])
        rules.functions["estimate_1rm"] = (
            "CREATE FUNCTION heart.estimate_1rm(weight double precision, reps bigint) RETURNS double precision "
            "LANGUAGE sql STABLE AS $$ SELECT weight * (1 + reps / 30.0) + 0 * extract(epoch FROM CURRENT_TIMESTAMP) $$")
        script = pg.emit(schema, rules).replace(pg.UUID_V7, "")
        for read in ("CURRENT_DATE", "LOCALTIMESTAMP", "clock_timestamp()", "CURRENT_TIMESTAMP"):
            self.assertNotIn(read, script, read)
        self.assertIn("WHEN ((exoapp.now())::date > DATE '2000-01-01')", script)
        self.assertIn("to_char((exoapp.now())::timestamp without time zone, 'HH24MISS')", script)
        self.assertIn("exoapp.now() > TIMESTAMPTZ '2000-01-01'", script)
        self.assertIn("extract(epoch FROM exoapp.now())", script)
        self.assertIn("pg_catalog.now()) $now$", script)  # exoapp.now() itself falls back to the real clock


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class PortClock(PortDatabase):
    """A port's app keeps the column defaults, checks and functions it made with its tables, bound to PostgreSQL's
    clock; built over them, the app state reads the app's (pg.py, _app_clock)."""

    APP = """
CREATE TABLE heart_port.app_log (id serial PRIMARY KEY, at timestamptz DEFAULT now() NOT NULL,
  stamped timestamp(0) DEFAULT LOCALTIMESTAMP(0), day date DEFAULT CURRENT_DATE CHECK (day <= CURRENT_DATE),
  note text DEFAULT 'now()');
CREATE FUNCTION heart_port.unix_now() RETURNS bigint LANGUAGE sql STABLE AS $$ SELECT extract(epoch FROM now())::bigint $$;
ALTER TABLE heart_port.app_log OWNER TO heart_port_owner;
ALTER FUNCTION heart_port.unix_now() OWNER TO heart_port_owner;
"""
    FROZEN = "2026-03-01 10:00:00+00"

    def test_the_apps_defaults_checks_and_functions_read_the_apps_clock(self):
        import datetime as dt
        self.build(self.APP)
        with self.admin() as c:
            c.execute("SET TIME ZONE 'UTC'")
            c.execute(f"INSERT INTO exoapp_sys.clock VALUES ('{self.FROZEN}')")
            at, stamped, day, note = c.execute(
                "INSERT INTO heart_port.app_log DEFAULT VALUES RETURNING at, stamped, day, note").fetchone()
            moment = dt.datetime(2026, 3, 1, 10, tzinfo=dt.timezone.utc)
            self.assertEqual((at, stamped, day, note), (moment, moment.replace(tzinfo=None), moment.date(), "now()"))
            with self.assertRaises(errors.CheckViolation):  # a day after the frozen one, long before the real one
                c.execute("INSERT INTO heart_port.app_log (day) VALUES ('2026-03-02')")
            self.assertEqual(c.execute("SELECT heart_port.unix_now()").fetchone()[0], int(moment.timestamp()))
            self.assertEqual(pg.clock_report(c, "heart", "heart_port"), [])

    def test_what_still_reads_postgresqls_clock_is_named(self):
        self.build("CREATE FUNCTION heart_port.today_text() RETURNS text LANGUAGE plpgsql AS "
                   "$$ BEGIN RETURN CURRENT_DATE::text; END $$;")
        with self.admin() as c:
            self.assertEqual(pg.clock_report(c, "heart", "heart_port"),
                             ["function heart_port.today_text(): CURRENT_DATE"])
            c.execute("CREATE VIEW heart_port.recent AS SELECT now() AS at")
            self.assertIn("view heart_port.recent: now()", pg.clock_report(c, "heart", "heart_port"))


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class HeartClock(Database):
    """A new app reads nothing of PostgreSQL's clock but its uuid keys' first bytes (UUID_V7)."""
    app, users, seed = "heart", ("alice",), HEART_SEED

    def test_a_new_app_reads_only_the_apps_clock(self):
        with self.admin() as c:
            self.assertEqual(pg.clock_report(c, "heart", "heart_app"), [])


if __name__ == "__main__":
    unittest.main()
