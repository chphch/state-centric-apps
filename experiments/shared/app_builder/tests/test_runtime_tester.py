"""Tests of step 4 for a port (../runtime_tester.py): the twin copies (4p) and finding what to fix (4e).

Offline: comparing rows, what a triage call's answer turns into. On a real PostgreSQL 16: the heart fixture
(../../exoapp/tests/fixtures/pg/heart.md) as a ported app. Its tables are made in a schema of their own (heart_src,
owned by heart_owner) and seeded, as an app's own database is before the port; a stand-in for the app's server makes
each API call directly on its copy with the behaviour the fixture's sentences state, except where a test changes it;
our side is pg.emit(create=False) over the same tables and the agent interface. The database tests are skipped unless
EXOAPP_PG_DSN names a throwaway superuser and psycopg is installed:

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      uv run --no-project --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/app_builder/tests \\
      -p 'test_runtime_tester.py' -v
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # experiments/shared/app_builder
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
import runtime_tester as RT  # noqa: E402
from exoapp import pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

FIX = HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "pg"
DSN = os.environ.get("EXOAPP_PG_DSN")
try:
    import psycopg  # noqa: F401
except ImportError:  # the offline tests need no driver
    psycopg = None

BASE, OWNER = "heart_src", "heart_owner"
NOW = dt.datetime(2026, 11, 25, 9, 30, tzinfo=dt.timezone.utc)
SEED = """
INSERT INTO heart_src.exercises VALUES ('e_bench', 'alice', 'bench press', 'barbell'),
  ('e_plank', 'alice', 'plank', 'duration'), ('e_squat', 'bob', 'squat', 'barbell');
INSERT INTO heart_src.workouts VALUES ('w_a', 'alice', 'monday'), ('w_b', 'bob', 'tuesday');
INSERT INTO heart_src.workout_exercises VALUES ('we_bench', 'w_a', 'e_bench'), ('we_plank', 'w_a', 'e_plank'),
  ('we_squat', 'w_b', 'e_squat');
INSERT INTO heart_src.sets (id, exercise_id, weight, reps, completed, completed_at) VALUES
  ('s_bench1', 'we_bench', 60, 8, 0, NULL),
  ('s_bench2', 'we_bench', NULL, NULL, 0, NULL),
  ('s_plank1', 'we_plank', NULL, NULL, 1, '2026-01-01T00:00:00Z'),
  ('s_squat1', 'we_squat', 100, 5, 0, NULL);
"""


def heart() -> tuple[S.StateSchema, pg.Rules, dict]:
    schema = S.load(FIX / "heart.md")
    raw = json.loads((FIX / "heart.compiled.json").read_text(encoding="utf-8"))
    return schema, pg.load_rules(raw), raw


def stamp(moment: dt.datetime) -> str:
    """completed_at as sets.T1 writes it."""
    return moment.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class StandInApp:
    """The heart app's own server, written as the SQL it runs on its copy, as the tables' owner would. A set belongs
    to the user whose workout holds it; another user's set is refused, as are negative reps."""

    def __init__(self, cluster: RT.Cluster, *, round_weight: bool = False, clock_skew: dt.timedelta | None = None,
                 allow_negative: bool = False):
        self.cluster, self.round_weight, self.skew = cluster, round_weight, clock_skew or dt.timedelta(0)
        self.allow_negative, self.conn, self.now = allow_negative, None, None

    def start(self, db, now):
        self.db, self.conn, self.now = db, self.cluster.connect(db), now

    def reset(self):  # its database was made again (an isolated run): connect anew, as a real app's next request does
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001 - the drop already ended it
            pass
        self.conn = self.cluster.connect(self.db)

    def stop(self):
        if self.conn is not None:
            self.conn.close()

    def _own(self, user, set_id):
        row = self.conn.execute(
            f"SELECT w.user_id FROM {BASE}.sets s JOIN {BASE}.workout_exercises we ON we.id = s.exercise_id "
            f"JOIN {BASE}.workouts w ON w.id = we.workout_id WHERE s.id = %s", [set_id]).fetchone()
        if row is None or row[0] != user:
            raise PermissionError(f"set {set_id} is not one of {user}'s")

    def call(self, operation, arguments):
        user, set_id = arguments["as"], arguments["id"]
        self._own(user, set_id)
        if operation == "find_set":  # changes nothing; its answer names the set, as an API's response names a row
            return {"data": {"id": set_id, "attributes": {"owner": user}}}
        if operation == "update_set":
            if arguments.get("reps") is not None and arguments["reps"] < 0 and not self.allow_negative:
                raise ValueError("reps cannot be negative")
            changes = {k: arguments[k] for k in ("weight", "reps") if k in arguments}
            if self.round_weight and changes.get("weight") is not None:
                changes["weight"] = round(changes["weight"] * 2) / 2  # the app keeps half kilograms
            sets = ", ".join(f"{k} = %s" for k in changes)
            self.conn.execute(f"UPDATE {BASE}.sets SET {sets} WHERE id = %s", [*changes.values(), set_id])
        elif operation == "tick_set":
            self.conn.execute(f"UPDATE {BASE}.sets SET completed = 1, completed_at = %s WHERE id = %s "
                              "AND completed = 0", [stamp(self.now + self.skew), set_id])
        else:
            raise ValueError(f"no operation {operation}")


class Offline(unittest.TestCase):
    def test_a_later_call_uses_an_earlier_calls_response(self):
        responses = [{"data": {"id": 7, "tags": ["a", "b"]}}]
        self.assertEqual(RT.resolve_refs("PUT /api/v1/tags/{{0.data.id}}", responses), "PUT /api/v1/tags/7")
        self.assertEqual(RT.resolve_refs({"id": "{{0.data.id}}", "x": ["{{0.data.tags.1}}"]}, responses),
                         {"id": 7, "x": ["b"]})  # a whole-string reference keeps the value's type
        for bad in ("{{1.data.id}}", "{{0.data.name}}", "{{0.data.tags.9}}"):
            with self.assertRaises(ValueError):
                RT.resolve_refs(bad, responses)
        self.assertEqual(RT.resolve_refs("no reference {here}", responses), "no reference {here}")

    def test_rows_differ_by_column_and_by_presence(self):
        app = {"sets": {'{"id": "a"}': {"id": "a", "reps": 1, "at": "x"}, '{"id": "b"}': {"id": "b", "reps": 2,
                                                                                          "at": "x"}}}
        port = {"sets": {'{"id": "a"}': {"id": "a", "reps": 3, "at": "y"}, '{"id": "c"}': {"id": "c", "reps": 2,
                                                                                          "at": "x"}}}
        found = RT.compare_rows(app, port, {"*": {"at"}})
        self.assertIn({"table": "sets", "key": {"id": "a"}, "column": "reps", "app": 1, "port": 3}, found)
        self.assertIn({"table": "sets", "key": {"id": "b"}, "only": "app"}, found)
        self.assertIn({"table": "sets", "key": {"id": "c"}, "only": "port"}, found)
        self.assertFalse(any(d.get("column") == "at" for d in found))
        self.assertTrue(any(d.get("column") == "at" for d in RT.compare_rows(app, port)))

    def test_a_column_compared_for_presence_and_rows_matched_by_a_natural_key(self):
        app = {"p": {'{"id": 3}': {"id": 3, "deleted_at": "2026-01-01T00:00:00", "v": 1}}}
        port = {"p": {'{"id": 3}': {"id": 3, "deleted_at": "2026-02-02T00:00:00", "v": 1}}}
        self.assertEqual(RT.compare_rows(app, port, presence={"*": {"deleted_at"}}), [])  # both deleted, when differs
        port["p"]['{"id": 3}']["deleted_at"] = None
        [d] = RT.compare_rows(app, port, presence={"*": {"deleted_at"}})
        self.assertEqual((d["column"], d["port"]), ("deleted_at", None))
        report = RT.Report("app", "public", {"*": {"created_at"}}, match={"preferences": ["user_id", "name"]})
        tables = RT.matched_tables([("preferences", ["id"]), ("tags", ["id"])], report)
        self.assertEqual(tables, [("preferences", ["user_id", "name"]), ("tags", ["id"])])
        self.assertEqual(report.ignore["preferences"], {"id"})  # the ids the two sides draw are not compared
        drop = {"name": ["lastActivity"]}
        self.assertTrue(RT.dropped({"name": "lastActivity", "user_id": 1}, drop))
        self.assertFalse(RT.dropped({"name": "language", "user_id": 1}, drop))
        self.assertFalse(RT.dropped({"name": "lastActivity"}, None))

    def test_a_value_inside_json_compared_for_presence(self):
        # ListenBrainz 2022: each side draws the MessyBrainz ids at random, inside listen.data's additional_info
        def row(msid, release, artist="A"):
            return {K: {"data": {"track_metadata": {"artist_name": artist, "additional_info": {
                "recording_msid": msid, "release_msid": release}}}}}
        K = '{"listened_at": 1}'
        presence = {"listen": {"data.track_metadata.additional_info.recording_msid",
                               "data.track_metadata.additional_info.release_msid"}}
        app, port = {"listen": row("r-1", None)}, {"listen": row("r-2", None)}
        self.assertEqual(RT.compare_rows(app, port, presence=presence), [])
        port["listen"][K]["data"] = json.dumps(port["listen"][K]["data"])  # a text holding the JSON
        self.assertEqual(RT.compare_rows(app, port, presence=presence), [])
        for other in (row("r-2", "l-2"), row("r-2", None, artist="B"), row(None, None)):
            [d] = RT.compare_rows(app, {"listen": other}, presence=presence)
            self.assertEqual(d["column"], "data")
        self.assertEqual(len(RT.compare_rows(app, {"listen": row("r-2", None)})), 1)  # without presence they differ

    def test_the_find_what_to_fix_call_reads_a_tables_declarations(self):
        # without them 4e took wger 2.0's user_id (set by the app through **Owner**) for a column nothing fills
        text = (HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "notebook" / "test-2.md").read_text(encoding="utf-8")
        owned = text.replace("**Access**\n- `notes.A1`", "**Owner** `locked`\n\n**Access**\n- `notes.A1`", 1)
        self.assertNotEqual(owned, text)
        notes = next(t for t in S.parse(owned).tables if t.name == "notes")
        shown = RT._table_text(notes)
        self.assertIn("**Owner** `locked`: the app fills it with the user who adds the row", shown)
        self.assertLess(shown.index("**Owner**"), shown.index("notes.A1"))

    def test_a_keys_row_only_one_side_has_is_no_difference_when_it_holds_the_default(self):
        notebook = S.load(HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "notebook" / "test-2.md")
        defaults = RT.key_defaults(notebook)
        self.assertEqual(defaults, {"settings": ["key", "value", {"sort": "due", "show_done": "true"}]})  # no family

        def k(name):
            return json.dumps({"key": name}, sort_keys=True)
        app = {"settings": {k("sort"): {"key": "sort", "value": "due"}, k("show_done"): {"key": "show_done",
                                                                                         "value": True},
                            k("folder_1_sort"): {"key": "folder_1_sort", "value": "due"}}}
        port = {"settings": {k("show_done"): {"key": "show_done", "value": "false"}}}
        found = RT.compare_rows(app, port, defaults=defaults)
        # sort's row holds its default, so the port's missing key is the same state; show_done differs in value;
        # a family member has no default, so its row is a difference
        self.assertEqual(sorted((d["key"]["key"], d.get("column") or d["only"]) for d in found),
                         [("folder_1_sort", "app"), ("show_done", "value")])
        self.assertEqual(len(RT.compare_rows(app, port)), 3)  # without defaults the sort row counts too

    def test_a_replay_reproduces_the_difference_its_case_brought_whatever_earlier_cases_left(self):
        new = {"table": "rates", "key": {"id": 44}, "only": "app"}
        earlier = {"table": "meta", "key": {"id": 13}, "column": "name", "app": "BIC", "port": "role"}
        shifted = {**earlier, "column": "data"}
        run_case = {"new": [new], "differences": [new, earlier], "statements": [{"outcome": "taken"}]}
        self.assertTrue(RT.reproduced(run_case, [new, shifted], [{"outcome": "taken"}]))
        self.assertFalse(RT.reproduced(run_case, [shifted], [{"outcome": "taken"}]))  # the case's own did not
        self.assertFalse(RT.reproduced(run_case, [new], [{"outcome": "refused"}]))  # its statement ended otherwise

    def test_values_compare_as_json_holds_them(self):
        import decimal
        self.assertEqual(RT.norm(decimal.Decimal("61.50")), "61.5")
        self.assertEqual(RT.norm(decimal.Decimal("60.00")), "60")
        self.assertEqual(RT.norm(dt.datetime(2026, 1, 2, 3, 4, 5)), "2026-01-02T03:04:05")
        # one instant read in two sessions' zones (wger 1.0's auth_user.date_joined: UTC and Europe/Berlin)
        berlin = dt.timezone(dt.timedelta(hours=1))
        self.assertEqual(RT.norm(dt.datetime(2026, 11, 27, 9, 36, 39, tzinfo=berlin)),
                         RT.norm(dt.datetime(2026, 11, 27, 8, 36, 39, tzinfo=dt.timezone.utc)))

    def test_a_json_object_in_text_compares_by_what_it_holds(self):
        app = {"audit": {"1": {"after": '{"currency_symbol":"\\u20ac","decimal_places":2,"amount":"-20.0"}'}}}
        same = {"audit": {"1": {"after": '{"amount": "-20.0", "currency_symbol": "\u20ac", "decimal_places": 2}'}}}
        short = {"audit": {"1": {"after": '{"amount": "-20.0", "currency_symbol": "\u20ac"}'}}}
        self.assertEqual(RT.compare_rows(app, same), [])
        [d] = RT.compare_rows(app, short)
        self.assertEqual(d["column"], "after")
        self.assertFalse(RT.same_value('"1"', '1'))  # a JSON scalar stays compared as text
        self.assertFalse(RT.same_value("not json", "not json either"))

    def test_part_of_a_key_names_every_row_with_those_values(self):
        e = RT.Expected("answers.md 36", table="journal_meta", key={"name": "import_hash_v2"}, column="data")
        hit = {"table": "journal_meta", "key": {"transaction_journal_id": 7, "name": "import_hash_v2"},
               "column": "data", "app": "a", "port": "b"}
        self.assertTrue(e.matches_row(hit))
        self.assertFalse(e.matches_row({**hit, "key": {"transaction_journal_id": 7, "name": "original_source"}}))
        self.assertTrue(RT.Expected("x", table="sets", key={"id": "a"}).matches_row(
            {"table": "sets", "key": {"id": "a"}, "column": "w"}))  # a whole key still matches as before

    def test_expected_differences_are_read_and_matched(self):
        items = RT.load_expected([{"answer": "answers.md 10", "table": "sets", "column": "weight"},
                                  {"answer": "answers.md 21", "rule": "sets.S1"}])
        row = {"table": "sets", "key": {"id": "a"}, "column": "weight", "app": 1, "port": 2}
        other = {"table": "sets", "key": {"id": "a"}, "column": "reps", "app": 1, "port": 2}
        failures, deliberate = RT.split_expected([row, other], items)
        self.assertEqual(failures, [other])
        self.assertEqual(deliberate[0]["because"], {"answer": "answers.md 10", "table": "sets", "column": "weight"})
        refused = [{"sql": "...", "outcome": "refused", "error": "refused by sets.S1: reps are not negative"}]
        self.assertTrue(items[1].matches_refusal(refused))
        self.assertFalse(RT.Expected("x", rule="sets.S").matches_refusal(refused))  # a prefix is not the rule
        self.assertFalse(items[1].matches_row(row))  # a rule alone explains no row
        for bad, phrase in (([{"table": "sets"}], "no answer"), ([{"answer": "a"}], "no table, rule or app_error"),
                            ([{"answer": "a", "table": "sets", "colour": "x"}], "unknown field"),
                            ([{"answer": "a", "table": "*"}], "only at one case"),
                            ([{"answer": "a", "table": "sets", "only": "both"}], "only is app or port")):
            with self.assertRaises(ValueError) as cm:
                RT.load_expected(bad)
            self.assertIn(phrase, str(cm.exception))
        # any table at one case, the rows only the port keeps (a purge the port leaves out)
        [purge] = RT.load_expected([{"answer": "a", "table": "*", "only": "port", "case": "purge"}])
        kept = {"table": "tags", "key": {"id": 1}, "only": "port"}
        self.assertTrue(purge.matches_row(kept) and purge.in_case("purge"))
        self.assertFalse(purge.in_case("tags.store"))
        self.assertFalse(purge.matches_row({**kept, "only": "app"}))
        self.assertFalse(purge.matches_row(row))  # a value difference is not a row only one side has

    def test_an_expected_difference_may_hold_at_one_case_and_the_app_may_be_the_side_that_refuses(self):
        # answer 10: a refill only the preference write makes; the same column elsewhere stays a failure
        native = RT.load_expected([{"answer": "answers.md 10", "table": "sets", "column": "weight",
                                    "case": "set_preference"}])
        row = {"table": "sets", "key": {"id": "a"}, "column": "weight", "app": 1, "port": 2}
        there = {RT.diff_id(row): "set_preference"}
        self.assertEqual(RT.split_expected([row], native, there)[0], [])
        self.assertEqual(RT.split_expected([row], native, {RT.diff_id(row): "add_set"})[0], [row])
        self.assertEqual(RT.split_expected([row], native)[0], [row])  # first case unknown: not that case
        # transactions.A3's re-reconcile: the app refuses what the port takes
        reconcile = RT.Expected("answers.md transactions.A3", app_error="reconciled", case="reconcile_again")
        calls = [{"operation": "PUT /x", "outcome": "refused", "error": "HTTP 422 cannot change a reconciled amount"}]
        self.assertTrue(reconcile.matches_app_refusal(calls))
        self.assertFalse(reconcile.matches_app_refusal([{**calls[0], "outcome": "taken"}]))
        self.assertTrue(reconcile.in_case("reconcile_again"))
        self.assertFalse(reconcile.in_case("other"))
        self.assertEqual(len(RT.load_expected([{"answer": "a", "app_error": "reconciled"}])), 1)

    def test_an_open_transaction_is_noticed(self):
        self.assertTrue(RT._transaction_left_open(["BEGIN", "UPDATE x SET a = 1"]))
        self.assertFalse(RT._transaction_left_open(["begin", "UPDATE x SET a = 1", "commit"]))
        self.assertFalse(RT._transaction_left_open(["UPDATE x SET a = 1"]))

    def _report(self) -> RT.Report:
        r = RT.Report("heart", BASE, {})
        diff = {"table": "sets", "key": {"id": "s_bench1"}, "column": "weight", "app": 61.5, "port": 61.3}
        r.cases = [{"case": "weight", "user": "alice", "api": [{"operation": "update_set", "outcome": "taken"}],
                    "statements": [{"sql": "UPDATE heart.sets SET weight = 61.3 WHERE id = 's_bench1'",
                                    "outcome": "taken", "result": '{"rows_changed": 1}'}],
                    "differences": [diff], "new": [diff], "taken_differently": False}]
        r.start = {"sets": {'{"id": "s_bench1"}': {"id": "s_bench1", "weight": 60}}}
        r.after = {"weight": {"sets": {'{"id": "s_bench1"}': {"id": "s_bench1", "weight": 61.5}}}}
        return r

    def _triage(self, answer: str):
        schema, rules, raw = heart()
        seen = {}

        def call(prompt, system, effort):
            seen.update(prompt=prompt, system=system, effort=effort)
            return answer, {"model": "stand-in", "effort": effort}

        with mock.patch.object(RT, "replay", return_value={"reproduced": True}):
            v = RT.triage(self._report(), "weight", cluster=None, template="t", schema=schema, rules=rules,
                          base=BASE, owner=OWNER, compiled=raw, call=call)
        return v, seen

    def test_a_translation_fault_goes_back_to_step_2_as_an_example(self):
        v, seen = self._triage('{"cause": "translation", "rules": ["sets.A2"], "why": "the app keeps halves"}')
        self.assertEqual((v["cause"], v["rules"]), ("translation", ["sets.A2"]))
        self.assertTrue(v["back_to"].startswith("step 2"))
        ex = v["example"]
        self.assertEqual((ex["kind"], ex["as"], ex["rule"], ex["draft"]), ("accept", "alice", "sets.A2", True))
        self.assertEqual(ex["statements"], ["UPDATE heart.sets SET weight = 61.3 WHERE id = 's_bench1'"])
        self.assertEqual(ex["given"]["heart.sets"], [{"id": "s_bench1", "weight": 60}])
        self.assertEqual(ex["after"]["heart.sets"], [{"id": "s_bench1", "weight": 61.5}])
        self.assertEqual(seen["effort"], "high")
        for part in ("# Case weight", "61.3", "sets.A2", "## heart.sets · stored", "sets.T1"):
            self.assertIn(part, seen["prompt"])

    def test_other_causes_and_bad_answers(self):
        v, _ = self._triage('{"cause": "sentence", "rules": ["sets.A2"], "why": "w"}')
        self.assertTrue(v["back_to"].startswith("step 1"))
        self.assertNotIn("example", v)
        self.assertIsNone(self._triage('{"cause": "weather"}')[0]["cause"])
        self.assertIsNone(self._triage("not json")[0]["cause"])


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Twin(unittest.TestCase):
    """The heart fixture ported: the stand-in app on one copy, our app state on the other."""

    @classmethod
    def setUpClass(cls):
        cls.cluster = RT.Cluster(DSN)
        cls.schema, cls.rules, cls.raw = heart()
        cls.template = f"rt_tpl_{uuid.uuid4().hex[:8]}"
        with cls.cluster.connect() as c:
            c.execute(f"CREATE DATABASE {cls.template}")
        with cls.cluster.connect(cls.template) as c:
            c.execute(f"DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN "
                      f"CREATE ROLE {OWNER} NOLOGIN; END IF; END $r$;")
            c.execute(f"CREATE SCHEMA {BASE} AUTHORIZATION {OWNER}")
            for t in cls.schema.tables:
                c.execute("\n".join(pg._create_table(t, BASE, OWNER)))
            c.execute("SET session_replication_role = replica;\n" + SEED)

    @classmethod
    def tearDownClass(cls):
        cls.cluster.drop(cls.template)

    def twin(self, cases, app=None, **kw):
        return RT.run_twin(cases, app or StandInApp(self.cluster), cluster=self.cluster, template=self.template,
                           schema=self.schema, rules=self.rules, base=BASE, owner=OWNER, now=NOW,
                           device=lambda changes: True, device_wait=5.0, **kw)

    def kw(self):
        return dict(cluster=self.cluster, template=self.template, schema=self.schema, rules=self.rules, base=BASE,
                    owner=OWNER, now=NOW, device=lambda changes: True, device_wait=5.0)

    def test_rows_their_key_does_not_tell_apart_are_both_kept(self):
        db = f"rt_dup_{uuid.uuid4().hex[:8]}"
        with self.cluster.connect() as c:
            c.execute(f"CREATE DATABASE {db}")
        try:
            with self.cluster.connect(db) as c:
                c.execute("CREATE SCHEMA app; CREATE TABLE app.meta (id integer PRIMARY KEY, name text, deleted_at text); "
                          "INSERT INTO app.meta VALUES (1, 'x', 'gone'), (2, 'x', NULL), (3, 'y', NULL)")
            rows = RT.snapshot(self.cluster, db, "app", [("meta", ["name"])])["meta"]
            self.assertEqual(len(rows), 3)
            self.assertEqual(sorted(json.loads(k).get("copy", 1) for k in rows if json.loads(k)["name"] == "x"), [1, 2])
        finally:
            self.cluster.drop(db)

    def test_rows_the_app_keeps_outside_postgresql_meet_the_ports_table(self):
        """An app that keeps a table's rows outside PostgreSQL (ListenBrainz v-2017-07-27's listens in InfluxDB) gives
        them through extra_rows(); the twin run compares those, not its database's copy, with the port's table of that
        name, matched by the table's primary key."""
        class Outside(StandInApp):
            def start(self, db, now):
                super().start(db, now)
                cur = self.conn.execute(f"SELECT * FROM {BASE}.exercises")
                cols = [d.name for d in cur.description]
                self.kept = {r[0]: dict(zip(cols, r, strict=True)) for r in cur.fetchall()}  # kept outside the DB

            def call(self, operation, arguments):
                if operation == "rename_exercise":  # only the rows outside PostgreSQL change
                    self.kept[arguments["id"]]["name"] = arguments["name"]
                    return None
                return super().call(operation, arguments)

            def extra_rows(self):
                return {"exercises": {json.dumps([k]): dict(v) for k, v in self.kept.items()}}

        same = self.twin([RT.Case("rename", "alice", [("rename_exercise", {"id": "e_bench", "name": "bench"})],
                                  ["UPDATE heart.exercises SET name = 'bench' WHERE id = 'e_bench'"])],
                         app=Outside(self.cluster))
        self.assertEqual(same.differences, [], json.dumps(same.summary(), indent=1, default=str)[:3000])
        self.assertEqual(same.outside, {"exercises": ["id"]})
        self.assertEqual(same.after["rename"]["exercises"][json.dumps({"id": "e_bench"})]["name"], "bench")
        apart = self.twin([RT.Case("rename", "alice", [("rename_exercise", {"id": "e_bench", "name": "bench"})],
                                   ["UPDATE heart.exercises SET name = 'flat bench' WHERE id = 'e_bench'"])],
                          app=Outside(self.cluster))
        self.assertEqual([(d["table"], d.get("column")) for d in apart.differences], [("exercises", "name")],
                         json.dumps(apart.differences, default=str)[:2000])

    def test_the_same_changes_leave_no_difference(self):
        report = self.twin([
            RT.Case("reps", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "reps": 9})],
                    ["UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'"]),
            RT.Case("tick", "alice", [("tick_set", {"as": "alice", "id": "s_bench1"})],
                    ["UPDATE heart.sets SET completed = 1 WHERE id = 's_bench1'"]),
            RT.Case("negative", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "reps": -1})],
                    ["UPDATE heart.sets SET reps = -1 WHERE id = 's_bench1'"])])
        self.assertEqual(report.differences, [], json.dumps(report.summary(), indent=1, default=str)[:3000])
        self.assertEqual(report.taken_differently, [])
        refused = report.cases[2]["statements"][0]
        self.assertEqual(refused["outcome"], "refused")
        self.assertIn("sets.S1", refused["error"])
        self.assertEqual(report.cases[2]["api"][0]["outcome"], "refused")

    def agent(self, moves):
        """A test agent whose model answers `moves` in turn, through our server on its copy; the prompts it got."""
        import test_agent as TA  # noqa: PLC0415
        prompts: list[str] = []

        def call(prompt, system, effort):
            prompts.append(prompt)
            return json.dumps(moves[min(len(prompts), len(moves)) - 1]), {"cost_usd": 0.01}

        return TA.TestAgent("Heart", FIX / "heart.md", FIX / "heart.compiled.json", "DOC", call=call), prompts

    def test_an_agent_solves_the_request_and_only_what_it_committed_is_compared(self):
        agent, prompts = self.agent([
            {"sql": ["UPDATE heart.sets SET reps = -1 WHERE id = 's_bench1'"]},
            {"sql": ["SELECT id, reps FROM heart.sets WHERE id = 's_bench1'", "BEGIN",
                     "UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'", "COMMIT"]},
            {"done": True, "answer": "set 1 of bench press now has 9 reps"}])
        report = self.twin([RT.Case("reps", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "reps": 9})],
                                    [], request="My first bench press set was 9 reps.")],
                           agent=agent, isolated=True)
        self.assertEqual(report.differences, [], json.dumps(report.summary(), indent=1, default=str)[:3000])
        case = report.cases[0]
        self.assertEqual((case["agent"]["turns"], case["agent"]["ended"]), (3, "done"))
        self.assertEqual([s["outcome"] for s in case["agent"]["sent"]], ["refused", "taken", "taken", "taken", "taken"])
        self.assertIn("sets.S1", case["agent"]["sent"][0]["error"])
        self.assertIn("sets.S1", prompts[1])  # the agent saw the refusal before its next turn
        self.assertEqual([s["sql"] for s in case["statements"]][1:],
                         ["BEGIN", "UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'", "COMMIT"])
        self.assertFalse(case["taken_differently"])

    def test_a_request_neither_side_can_do_is_refused_on_both(self):
        agent, _ = self.agent([{"sql": ["UPDATE heart.sets SET reps = -1 WHERE id = 's_bench1'"]},
                               {"done": True, "answer": "the app does not take a negative number of reps"}])
        report = self.twin([RT.Case("negative", "alice",
                                    [("update_set", {"as": "alice", "id": "s_bench1", "reps": -1})], [],
                                    request="Make my first bench press set -1 reps.")], agent=agent)
        case = report.cases[0]
        self.assertEqual(case["api"][0]["outcome"], "refused")
        self.assertEqual(case["statements"], [])  # nothing committed, nothing run again
        self.assertEqual((report.differences, report.taken_differently), ([], []))

    def test_a_case_with_a_request_needs_an_agent(self):
        with self.assertRaises(ValueError):
            self.twin([RT.Case("r", "alice", [], [], request="anything")])

    def test_a_call_names_a_row_an_earlier_call_returned(self):
        report = self.twin([
            RT.Case("by_response", "alice", [("find_set", {"as": "alice", "id": "s_bench1"}),
                                             ("update_set", {"as": "alice", "id": "{{0.data.id}}", "reps": 7})],
                    ["UPDATE heart.sets SET reps = 7 WHERE id = 's_bench1'"]),
            RT.Case("bad_reference", "alice", [("update_set", {"as": "alice", "id": "{{3.data.id}}", "reps": 6})],
                    ["UPDATE heart.sets SET reps = 6 WHERE id = 's_bench1'"])])
        first, second = report.cases
        self.assertEqual([c["outcome"] for c in first["api"]], ["taken", "taken"])
        self.assertEqual(first["api"][1]["arguments"]["id"], "s_bench1")
        self.assertEqual(first["differences"], [])
        self.assertEqual(second["api"][0]["outcome"], "unresolved")
        self.assertIn("{{3.data.id}}", second["api"][0]["error"])
        self.assertEqual(report.taken_differently, ["bad_reference"])  # the app side did not make the change

    def test_a_difference_is_reported_with_the_case_it_first_appears_at(self):
        report = self.twin([
            RT.Case("weight", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "weight": 61.3})],
                    ["UPDATE heart.sets SET weight = 61.3 WHERE id = 's_bench1'"]),
            RT.Case("reps", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "reps": 9})],
                    ["UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'"])],
            StandInApp(self.cluster, round_weight=True))
        self.assertEqual([(d["table"], d["key"], d.get("column"), d["app"], d["port"], d["first_case"])
                          for d in report.differences],
                         [("sets", {"id": "s_bench1"}, "weight", 61.5, 61.3, "weight")])
        self.assertEqual(report.cases[1]["new"], [])

    def test_an_isolated_run_starts_every_case_from_the_start(self):
        cases = [RT.Case("weight", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "weight": 61.3})],
                         ["UPDATE heart.sets SET weight = 61.3 WHERE id = 's_bench1'"]),
                 RT.Case("reps", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "reps": 9})],
                         ["UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1' AND me() = 'alice'"])]
        shared = self.twin(cases, StandInApp(self.cluster, round_weight=True))
        self.assertEqual([d["column"] for d in shared.cases[1]["differences"]], ["weight"])  # carried along
        isolated = self.twin(cases, StandInApp(self.cluster, round_weight=True), isolated=True)
        # a copy of the built port keeps each user's login settings, so me() is found there
        self.assertEqual([s["outcome"] for s in isolated.cases[1]["statements"]], ["taken"])
        self.assertEqual([(d["column"], d["first_case"]) for d in isolated.differences], [("weight", "weight")])
        self.assertEqual((isolated.cases[1]["differences"], isolated.cases[1]["new"]), ([], []))
        self.assertTrue(isolated.summary()["isolated"])
        with self.cluster.connect() as c:
            left = c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE '%\\_start'").fetchone()[0]
        self.assertEqual(left, 0)

    def test_expected_differences_are_reported_apart(self):
        weight = [RT.Case("weight", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "weight": 61.3})],
                          ["UPDATE heart.sets SET weight = 61.3 WHERE id = 's_bench1'"])]
        report = self.twin(weight, StandInApp(self.cluster, round_weight=True),
                           expected=[RT.Expected("answers.md 99", table="sets", column="weight")])
        self.assertEqual(report.differences, [])
        self.assertEqual([(d["column"], d["first_case"], d["because"]["answer"]) for d in report.expected],
                         [("weight", "weight", "answers.md 99")])
        # the port refuses what the app takes, as a developer answer chose
        negative = [RT.Case("negative", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "reps": -1})],
                            ["UPDATE heart.sets SET reps = -1 WHERE id = 's_bench1'"])]
        report = self.twin(negative, StandInApp(self.cluster, allow_negative=True),
                           expected=[RT.Expected("answers.md 98", table="sets", column="reps", rule="sets.S1")])
        self.assertEqual((report.taken_differently, report.differences), ([], []))
        self.assertEqual(report.expected_taken_differently,
                         [{"case": "negative", "because": {"answer": "answers.md 98", "table": "sets",
                                                           "column": "reps", "rule": "sets.S1"}}])
        self.assertEqual([(d["app"], d["port"]) for d in report.expected], [(-1, 8)])
        without = self.twin(negative, StandInApp(self.cluster, allow_negative=True))
        self.assertEqual(without.taken_differently, ["negative"])

    def test_a_change_taken_on_one_side_only(self):
        report = self.twin([RT.Case("others", "alice", [("update_set", {"as": "alice", "id": "s_squat1", "reps": 1})],
                                    ["UPDATE heart.sets SET reps = 1 WHERE id = 's_squat1'"])])
        self.assertEqual(report.taken_differently, ["others"])  # the app refuses; bob's set is not in alice's view
        self.assertEqual(report.cases[0]["statements"][0]["result"], '{"rows_changed": 0}')
        self.assertEqual(report.differences, [])

    def test_ignored_columns_and_an_open_transaction(self):
        late = StandInApp(self.cluster, clock_skew=dt.timedelta(minutes=1))
        cases = [RT.Case("tick", "alice", [("tick_set", {"as": "alice", "id": "s_bench1"})],
                         ["UPDATE heart.sets SET completed = 1 WHERE id = 's_bench1'"])]
        self.assertEqual([d["column"] for d in self.twin(cases, late).differences], ["completed_at"])
        self.assertEqual(self.twin(cases, StandInApp(self.cluster, clock_skew=dt.timedelta(minutes=1)),
                                   ignore={"sets": {"completed_at"}}).differences, [])
        report = self.twin([RT.Case("open", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "reps": 3})],
                                    ["BEGIN", "UPDATE heart.sets SET reps = 3 WHERE id = 's_bench1'"])])
        self.assertEqual(report.cases[0]["statements"][-1]["result"], "the case left its transaction open")
        self.assertEqual([(d["column"], d["app"], d["port"]) for d in report.differences], [("reps", 3, 8)])

    def test_triage_replays_the_statements_then_asks(self):
        report = self.twin([RT.Case("weight", "alice", [("update_set", {"as": "alice", "id": "s_bench1",
                                                                          "weight": 61.3})],
                                    ["UPDATE heart.sets SET weight = 61.3 WHERE id = 's_bench1'"])],
                           StandInApp(self.cluster, round_weight=True))
        asked = []

        def call(prompt, system, effort):
            asked.append(prompt)
            return '{"cause": "sentence", "rules": ["sets.A2"], "why": "the app keeps half kilograms"}', {}

        v = RT.triage(report, "weight", compiled=self.raw, call=call, **self.kw())
        self.assertEqual((v["reproduced"], v["cause"]), (True, "sentence"))
        self.assertEqual(len(asked), 1)
        # the run's statements were not the ones replayed (an agent that sent other ones at test time)
        report.cases[0]["statements"][0]["sql"] = "UPDATE heart.sets SET weight = 61.5 WHERE id = 's_bench1'"

        def never(*a):
            raise AssertionError("a run's difference needs no call")

        v = RT.triage(report, "weight", compiled=self.raw, call=never, **self.kw())
        self.assertEqual((v["reproduced"], v["cause"]), (False, "run"))

    def test_the_copies_are_dropped(self):
        before = self._databases()
        self.twin([RT.Case("reps", "alice", [("update_set", {"as": "alice", "id": "s_bench1", "reps": 9})],
                           ["UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'"])])
        self.assertEqual(self._databases(), before)

    def _databases(self):
        with self.cluster.connect() as c:
            return sorted(r[0] for r in c.execute("SELECT datname FROM pg_database WHERE datname LIKE 'twin_%' "
                                                  "OR datname LIKE 'replay_%'").fetchall())


class _Sent:
    """A server body of heart_device's send_message: sends nothing, marks the row sent (or fails every try)."""
    PENDING = "status = 'queued'"

    def __init__(self, fail: bool = False):
        self.fail, self.tries = fail, 0

    def run(self, row):
        self.tries += 1
        if self.fail:
            raise ConnectionError("the coach's server is down")
        return {"status": "sent", "reason": None}

    def failed(self, reason, row):
        return {"status": "failed", "reason": reason}


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Schemas(unittest.TestCase):
    """An app that keeps its tables in two schemas (the exoapp atlas fixture): the readers of a twin run and of step
    1's writes see both, a table of the second under its state spec name stats__<table>."""
    base = "main_s,stats"

    def setUp(self):
        self.cluster = RT.Cluster(DSN)
        self.db = f"rt_atlas_{uuid.uuid4().hex[:8]}"
        with self.cluster.connect() as c:
            c.execute(f"CREATE DATABASE {self.db}")
        with self.cluster.connect(self.db) as c:
            c.execute("CREATE SCHEMA main_s; CREATE SCHEMA stats; CREATE SCHEMA other;"
                      "CREATE TABLE main_s.notes (id text PRIMARY KEY, owner_id text, body text);"
                      "CREATE TABLE main_s.counts (id text PRIMARY KEY, label text);"
                      "CREATE TABLE stats.daily (owner_id text PRIMARY KEY, n integer);"
                      "CREATE TABLE stats.counts (id text PRIMARY KEY, label text);"
                      "CREATE TABLE other.ignored (id text PRIMARY KEY);"
                      "INSERT INTO main_s.counts VALUES ('c1', 'main'); INSERT INTO stats.counts VALUES ('c1', 'stats');")

    def tearDown(self):
        self.cluster.drop(self.db)

    def test_every_base_schemas_table_is_read_under_its_state_spec_name(self):
        tables = RT.base_tables(self.cluster, self.db, self.base)
        self.assertEqual(tables, [("counts", ["id"]), ("notes", ["id"]), ("stats__counts", ["id"]),
                                  ("stats__daily", ["owner_id"])])
        rows = RT.snapshot(self.cluster, self.db, self.base, tables)
        self.assertEqual(list(rows["counts"].values()), [{"id": "c1", "label": "main"}])
        self.assertEqual(list(rows["stats__counts"].values()), [{"id": "c1", "label": "stats"}])

    def test_the_compared_tables_follow_the_state_spec(self):
        schema = S.load(Path(__file__).resolve().parents[2] / "exoapp" / "tests" / "fixtures" / "pg" / "atlas.md")
        self.assertEqual([name for name, _ in RT.compared_tables(self.cluster, self.db, schema, self.base)],
                         ["notes", "counts", "stats__daily", "stats__counts"])


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class Drain(unittest.TestCase):
    """drain_queues on heart_device (heart.outbox, followed by send_message): the port's committed queue rows are run
    as the deployed server's worker runs them, so a twin case compares rows after the app's jobs and ours."""

    def setUp(self):
        from exoapp.agent_interface import AgentInterface
        self.cluster = RT.Cluster(DSN)
        self.db = f"rt_drain_{uuid.uuid4().hex[:8]}"
        with self.cluster.connect() as c:
            c.execute(f"CREATE DATABASE {self.db}")
        self.schema = S.load(FIX / "heart_device.md")
        self.rules = pg.load_rules(FIX / "heart_device.compiled.json")
        with self.cluster.connect(self.db) as c:
            c.execute(pg.emit(self.schema, self.rules))
            c.execute(pg.user_sql("heart", "alice"))
        self.iface = AgentInterface(self.cluster.conninfo(self.db, user=pg.role_name("heart", "alice")), self.schema,
                                    self.rules, device=lambda changes: True, device_wait=5.0)

    def tearDown(self):
        self.iface.close()
        self.cluster.drop(self.db)

    def drain(self, body):
        from exoapp import server_worker
        bindings = server_worker.bind(self.schema, {"send_message": body})
        return RT.drain_queues(self.cluster, self.db, self.schema, bindings, base="heart_app", owner="heart_owner")

    def status(self):
        with self.cluster.connect(self.db) as c:
            return c.execute("SELECT status, reason FROM heart_app.outbox").fetchall()

    def test_a_committed_row_is_sent_and_a_failing_one_is_marked_failed_after_its_tries(self):
        self.iface.apis.sql.execute("INSERT INTO heart.outbox (body) VALUES ('see you at 6')")
        out = self.drain(_Sent())
        self.assertEqual([(o["function"], o["status"]) for o in out], [("send_message", "done")])
        self.assertEqual(self.status(), [("sent", None)])
        self.assertEqual(self.drain(_Sent()), [])  # nothing pending any more
        self.iface.apis.sql.execute("INSERT INTO heart.outbox (body) VALUES ('again')")
        down = _Sent(fail=True)
        out = self.drain(down)
        self.assertEqual(([o["status"] for o in out], down.tries), (["failed"], 3))
        self.assertIn(("failed", "ConnectionError: the coach's server is down"), self.status())


if __name__ == "__main__":
    unittest.main()
