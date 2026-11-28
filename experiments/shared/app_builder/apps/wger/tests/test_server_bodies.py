"""Tests of wger_c3's server-side bodies (../c3/server/): they read the app's clock, exoapp.now() through the database,
never the machine's (../../../../exoapp/pg.py, Time). Offline, a stand-in `db` answers each query: what a weight
reminder and a routine's calendar stamp is the moment the database gives, and no body's source calls a Python clock.
On a real PostgreSQL 16 (a throwaway superuser in EXOAPP_PG_DSN, as ../../../../exoapp/tests/test_pg.py runs them),
the server worker runs send_weight_reminder over a chain of daily reminders with the clock frozen: each reminder due
by the frozen moment is sent once, and the next one waits.

    python3 -m unittest discover -s experiments/shared/app_builder/apps/wger/tests -p 'test_server_bodies.py' -v
"""
from __future__ import annotations

import datetime as dt
import os
import re
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / "c3" / "server"
SHARED = Path(__file__).resolve().parents[4]
for p in (str(SERVER), str(SHARED)):
    if p not in sys.path:
        sys.path.insert(0, p)
import export_routine_ical as ICAL  # noqa: E402
import send_weight_reminder as REMIND  # noqa: E402
from exoapp import pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

FROZEN = dt.datetime(2026, 10, 19, 16, 30, tzinfo=dt.timezone.utc)  # 18:30 in Berlin, wger's zone
LOCAL = dt.datetime(2026, 10, 19, 18, 30)


class FakeDb:
    """Answers the bodies' queries with one user, their latest weigh-in and reminder setting, and a routine; the
    clock is FROZEN. Records what was asked."""
    base = "public"

    def __init__(self, latest: dt.date | None = dt.date(2026, 10, 16), every: int = 1):
        self.latest, self.every, self.asked = latest, every, []

    def rel(self, table: str) -> str:
        return f'"public"."{table}"'

    def query(self, sql: str, params=None):
        self.asked.append(sql)
        if "exoapp.now()::timestamp(0)" in sql:
            return [{"t": LOCAL}]
        if "exoapp.now()" in sql:
            return [{"now": FROZEN}]
        if '"auth_user"' in sql:
            return [{"username": "ana", "email": "ana@example.invalid"}]
        if '"weight_weightentry"' in sql:
            return [{"d": self.latest}]
        if '"manager_userprofile"' in sql:
            return [{"n": self.every}]
        if '"manager_trainingschedule"' in sql:
            return [{"id": 7, "name": "Strength", "comment": None}]
        if "wger_routine_plan" in sql:
            return [{"plan": [{"date": "2026-10-20", "day_id": 3, "is_rest": False}]}]
        if '"manager_day"' in sql:
            return [{"id": 3, "description": "Legs"}]
        raise AssertionError(f"unexpected query {sql}")


class Offline(unittest.TestCase):
    def test_a_reminder_is_due_and_stamped_by_the_apps_clock(self):
        self.assertIn("exoapp.now()", REMIND.PENDING)
        self.assertEqual(pg.clock_reads(REMIND.PENDING), [])
        db = FakeDb()
        row = {"id": 1, "user_id": 2, "due_at": dt.datetime(2026, 10, 19, 18, 0), "status": "pending"}
        out = REMIND.run(row, db)
        self.assertEqual(out["columns"]["sent_at"], LOCAL)
        self.assertIn("It has been 3 days since your last weigh-in on 2026-10-16", out["columns"]["message"])
        [(insert, params)] = out["also"]
        self.assertEqual(params, [2, dt.datetime(2026, 10, 20, 18, 0)])
        self.assertTrue(all(pg.clock_reads(q) == [] for q in db.asked), db.asked)

    def test_a_calendar_is_stamped_with_the_apps_clock(self):
        out = ICAL.run({"target_id": 7, "kind": "routine_ical", "status": "pending"}, FakeDb())
        text = out["file"].decode("utf-8")
        self.assertIn("DTSTAMP:20261019T163000Z", text)
        self.assertIn("DTSTART;VALUE=DATE:20261020", text)

    def test_no_body_calls_a_python_clock(self):
        clock = re.compile(r"\b(?:datetime|dt\.datetime|date|dt\.date)\.(?:now|utcnow|today)\(|\btime\.time\(")
        for path in sorted(SERVER.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(clock.search(text), path.name)
            pending = re.search(r'^PENDING = "(.*)"$', text, re.M)
            if pending:
                self.assertEqual(pg.clock_reads(pending.group(1)), [], path.name)


# A wger-shaped app with only what send_weight_reminder reads and writes, as a port over the app's own tables.
MINI = """# wger reminders test state schema — pg-1

**Time zone** Europe/Berlin

## wgermini.auth_user · stored
A person who uses the app.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the user |
| `username` | text | app | the user's name |
| `email` | text | user | where reminders go |

**Access**
- `auth_user.A1` The user's own row.

## wgermini.weight_weightentry · stored
One weigh-in.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the entry |
| `user_id` | integer | app | whose weight it is |
| `creation_date` | time (ISO 8601 text in local time; day) | user | the day of the weigh-in |

**Access**
- `weight_weightentry.A1` The user's own entries.

## wgermini.manager_userprofile · stored
A user's settings.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | integer, key | app | whose settings they are |
| `num_days_weight_reminder` | integer | user | days between reminders; 0 for none |

**Access**
- `manager_userprofile.A1` The user's own settings.

## wgermini.weight_reminders · stored
A reminder to weigh in, sent when it is due.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the reminder |
| `user_id` | integer | app | whom it reminds |
| `due_at` | time (ISO 8601 text in local time; moment) | app | when it is due |
| `status` | text | app | `pending` until sent, then `sent` or `failed` |
| `sent_at` | time (ISO 8601 text in local time; moment) | app | when it was sent |
| `error` | text | app | why it failed |
| `message` | text | app | the email it sent |

**Access**
- `weight_reminders.A1` The user's own reminders.

## App code
- `send_weight_reminder` · server: follows wgermini.weight_reminders; when a reminder is due, emails the user and adds the next one.

## Out of scope
- sending email: the body records the email it would send
"""
RULES = {"format": pg.FORMAT, "me_type": "integer", "functions": {},
         "rules": {"auth_user.A1": {"read": {"visible": "id = me()"}},
                   **{f"{t}.A1": {"read": {"visible": "user_id = me()"}}
                      for t in ("weight_weightentry", "manager_userprofile", "weight_reminders")}}}
APP_SQL = """
CREATE SCHEMA wgermini_app AUTHORIZATION wgermini_owner;
CREATE TABLE wgermini_app.auth_user (id integer PRIMARY KEY, username text NOT NULL, email text NOT NULL);
CREATE TABLE wgermini_app.weight_weightentry (id serial PRIMARY KEY, user_id integer NOT NULL, creation_date date);
CREATE TABLE wgermini_app.manager_userprofile (user_id integer PRIMARY KEY, num_days_weight_reminder integer);
CREATE TABLE wgermini_app.weight_reminders (id serial PRIMARY KEY, user_id integer NOT NULL,
  due_at timestamp(0) NOT NULL, status text NOT NULL, sent_at timestamp(0), error text, message text);
DO $o$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['auth_user', 'weight_weightentry', 'manager_userprofile', 'weight_reminders'] LOOP
    EXECUTE format('ALTER TABLE wgermini_app.%I OWNER TO wgermini_owner', t);
  END LOOP; END $o$;
INSERT INTO wgermini_app.auth_user VALUES (2, 'ana', 'ana@example.invalid');
INSERT INTO wgermini_app.weight_weightentry (user_id, creation_date) VALUES (2, '2026-10-15');
INSERT INTO wgermini_app.manager_userprofile VALUES (2, 1);
INSERT INTO wgermini_app.weight_reminders (user_id, due_at, status) VALUES (2, '2026-10-16 18:00', 'pending');
"""
DSN = os.environ.get("EXOAPP_PG_DSN")
try:
    import psycopg
    from psycopg.conninfo import make_conninfo
except ImportError:
    psycopg = None


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class FrozenChain(unittest.TestCase):
    def setUp(self):
        self.db = f"wger_reminders_test_{uuid.uuid4().hex[:8]}"
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {self.db}")
            c.execute("DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wgermini_owner') THEN "
                      "CREATE ROLE wgermini_owner NOLOGIN; END IF; END $r$")
        self.dir = tempfile.TemporaryDirectory()
        Path(self.dir.name, "wgermini.md").write_text(MINI, encoding="utf-8")
        self.schema = S.load(Path(self.dir.name, "wgermini.md"))
        rules = pg.load_rules(RULES)
        with self.admin() as c:
            c.execute(APP_SQL)
            c.execute(pg.emit(self.schema, rules, base="wgermini_app", create=False, owner="wgermini_owner"))
            c.execute(f"INSERT INTO exoapp_sys.clock VALUES ('{FROZEN.isoformat()}')")

    def tearDown(self):
        self.dir.cleanup()
        with psycopg.connect(DSN, autocommit=True) as c:
            c.execute(f"DROP DATABASE {self.db} WITH (FORCE)")

    def admin(self):
        return psycopg.connect(make_conninfo(DSN, dbname=self.db), autocommit=True)

    def test_each_reminder_due_by_the_frozen_moment_is_sent_once(self):
        from exoapp.server_worker import Worker, bind  # noqa: PLC0415 - needs psycopg
        worker = Worker(make_conninfo(DSN, dbname=self.db), self.schema,
                        bind(self.schema, {"send_weight_reminder": REMIND}), base="wgermini_app",
                        role="wgermini_owner", backoff=0)
        try:
            for _ in range(60):  # each pass sends what is due, which adds the next reminder
                if not worker.run_once():
                    break
        finally:
            worker.close()
        with self.admin() as c:
            rows = c.execute("SELECT due_at, status, sent_at FROM wgermini_app.weight_reminders ORDER BY due_at").fetchall()
        due = [dt.datetime(2026, 10, d, 18, 0) for d in (16, 17, 18, 19, 20)]
        self.assertEqual(rows, [(d, "sent", LOCAL) for d in due[:4]] + [(due[4], "pending", None)])


if __name__ == "__main__":
    unittest.main()
