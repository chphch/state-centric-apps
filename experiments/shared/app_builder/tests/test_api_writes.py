"""Tests of step 1's check against the app itself (../api_writes.py): offline, what a write must be, what a write
changed and how a session is shown it, the verdicts, and the whole command with stand-ins for the model, the sessions
and the original app; on a real PostgreSQL 16, each write once on the heart fixture as an app's own database, through
a stand-in for its server with a REST-shaped API. The database test is skipped unless EXOAPP_PG_DSN names a throwaway
superuser and psycopg is installed:

    EXOAPP_PG_DSN=postgresql://postgres@127.0.0.1:55432/postgres \\
      uv run --no-project --with 'psycopg[binary]' python -m unittest discover -s experiments/shared/app_builder/tests \\
      -p 'test_api_writes.py' -v
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # experiments/shared/app_builder
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
import api_writes as AW  # noqa: E402
import port  # noqa: E402
import runs  # noqa: E402
import runtime_tester as RT  # noqa: E402
from exoapp import llmcalls, pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

FIX = HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "pg"
NOTEBOOK = HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "notebook" / "test-2.md"
DSN = os.environ.get("EXOAPP_PG_DSN")
try:
    import psycopg  # noqa: F401
except ImportError:  # the offline tests need no driver
    psycopg = None

BASE, OWNER = "heart_src", "heart_owner"
NOW = dt.datetime(2026, 11, 25, 9, 30, tzinfo=dt.timezone.utc)
SEED = """
INSERT INTO heart_src.exercises VALUES ('e_bench', 'alice', 'bench press', 'barbell'),
  ('e_squat', 'bob', 'squat', 'barbell');
INSERT INTO heart_src.workouts VALUES ('w_a', 'alice', 'monday'), ('w_b', 'bob', 'tuesday');
INSERT INTO heart_src.workout_exercises VALUES ('we_bench', 'w_a', 'e_bench'), ('we_squat', 'w_b', 'e_squat');
INSERT INTO heart_src.sets (id, exercise_id, weight, reps, completed, completed_at) VALUES
  ('s_bench1', 'we_bench', 60, 8, 0, NULL), ('s_bench2', 'we_bench', NULL, NULL, 0, NULL),
  ('s_squat1', 'we_squat', 100, 5, 0, NULL);
"""
OPS = [{"id": "sets.update", "op": "PATCH /api/sets/{id}", "parameters": ["id"], "controller": "def update(...)",
        "request": "weight: number, reps: integer >= 0"},
       {"id": "sets.tick", "op": "POST /api/sets/{id}/tick", "parameters": ["id"], "controller": "def tick(...)",
        "request": None},
       {"id": "workouts.store", "op": "POST /api/workouts", "parameters": [], "controller": "def store(...)",
        "request": "name: text"}]


def write(name: str, op: str, calls: list) -> dict:
    return {"name": name, "op": op, "api": calls}


class Writes(unittest.TestCase):
    def test_what_a_write_must_be(self):
        op = OPS[1]
        routes = [AW._route(o["op"]) for o in OPS]
        good = {"name": "sets.tick", "api": [{"op": "POST /api/workouts", "body": {"name": "sets-tick w"}},
                                             {"op": "POST /api/sets/s1/tick", "body": None}]}
        self.assertEqual(AW.write_problems(good, op, routes), [])
        self.assertEqual(AW.write_problems({"name": "sets.tick", "skip": "it only reads"}, op), [])
        self.assertEqual(AW.write_problems({"name": "sets.tick", "skip": " "}, op), ["skip gives no reason"])
        bad = {"name": "tick", "api": [{"op": "POST /api/sets", "body": "x"}, {"op": "DELETE /api/sets/s1"}]}
        self.assertEqual(AW.write_problems(bad, op, routes),
                         ["name is 'tick', not the operation's id 'sets.tick'", "api[0].body is not a JSON object, "
                          "list or null", "api[1] 'DELETE /api/sets/s1' is none of the app's write routes",
                          "the last call 'DELETE /api/sets/s1' is not the operation 'POST /api/sets/{id}/tick'"])
        # any path, not only /api/ (ListenBrainz's API is under /1/): a call is "<METHOD> /<path>"
        lb = {"id": "listens.submit", "op": "POST /1/submit-listens", "parameters": []}
        self.assertEqual(AW.write_problems({"name": "listens.submit", "api": [{"op": "POST /1/submit-listens",
                                                                                 "body": {}}]}, lb), [])
        self.assertEqual(AW.write_problems({"name": "listens.submit", "api": [{"op": "submit", "body": {}}]}, lb),
                         ['api[0] is not {"op": "<METHOD> /<path>", "body": ...}',
                          "the last call 'submit' is not the operation 'POST /1/submit-listens'"])

    def test_the_writer_is_told_the_operation_the_start_and_the_apps_notes_and_nothing_of_step_four(self):
        system = AW.writer_system("Heart", "v1", "A new object's id is at data.id.", {"sets": [{"id": "s1"}]})
        self.assertIn("A new object's id is at data.id.", system)
        self.assertIn('"id": "s1"', system)
        self.assertIn("https://example.invalid/", system)
        for words in ("agent", "request", "twin"):  # step 4's case writer's words: this call is not it
            self.assertNotIn(words, system)
        p = AW.writer_prompt(OPS[0], "The app refused your earlier write.")
        self.assertIn("PATCH /api/sets/{id} (its id sets.update; its route parameters: id)", p)
        self.assertIn("The code that checks its body:\n```\nweight: number", p)
        self.assertIn("The app refused your earlier write.", p)
        self.assertIn("No separate code checks its body.", AW.writer_prompt(OPS[1]))

    def test_wger_operations_their_code_parts_fields_and_get_writes(self):
        # wger's operations file gives the code as labelled parts and the fields its serializer accepts, and a 1.0
        # write is a GET whose path carries what to do (apps/wger/api_operations.py)
        op = {"id": "weightentry.create", "op": "POST /api/v2/weightentry/", "parameters": [],
              "code": [{"label": "The view set", "lang": "python", "text": "class WeightEntryViewSet: ..."},
                       {"label": "The serializer", "lang": "python", "text": "class WeightEntrySerializer: ..."}],
              "fields": [{"name": "date", "type": "DateField", "required": True}]}
        p = AW.writer_prompt(op)
        self.assertIn("The view set:\n```python\nclass WeightEntryViewSet: ...\n```", p)
        self.assertIn("The serializer:\n```python\nclass WeightEntrySerializer", p)
        self.assertIn('"name": "date"', p)
        self.assertNotIn("No separate code checks its body", p)
        get = {"id": "user-preferences.set_show-comments", "op": "GET /workout/api/user-preferences?do=set_show-comments",
               "parameters": []}
        self.assertEqual(AW.write_problems({"name": get["id"], "api": [
            {"op": "GET /workout/api/user-preferences?do=set_show-comments", "body": {"show": 1}}]}, get, []), [])
        with tempfile.TemporaryDirectory() as tmp:  # one adapter for every release, made with the release
            root = Path(tmp)  # config() keeps app.json in root/home, so ../adapter.py is root/adapter.py
            (root / "aw_helper.py").write_text("NAME = 'helper'\n", encoding="utf-8")
            (root / "adapter.py").write_text("import aw_helper\nclass App:\n    def __init__(self, release):\n"
                                             "        self.release, self.helper = release, aw_helper.NAME\n",
                                             encoding="utf-8")
            cfg = config(root, api={"adapter": "../adapter.py:App", "args": ["2.0"]})
            made = AW.load_adapter(cfg)
            self.assertEqual((made.release, made.helper), ("2.0", "helper"))

    def test_a_write_is_made_per_operation_and_a_wrong_shape_is_written_again_once(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            cfg = config(Path(tmp))
            answers = {"sets.update": ['{"name": "sets.update", "api": [{"op": "PATCH /api/sets/s1"}]}'],
                       "sets.tick": ["not json", '{"name": "sets.tick", "api": [{"op": "POST /api/sets/s1/tick"}]}'],
                       "workouts.store": ['{"name": "workouts.store", "skip": "nothing to make"}']}
            seen: list[tuple[str, str, str]] = []

            def call(prompt, system, effort):
                seen.append((prompt, system, effort))
                op = re.search(r"its id (\S+);", prompt).group(1)
                return answers[op].pop(0), {"cost_usd": 0.01}
            have: dict = {}
            with cfg.open_run("step1", "writes"):
                out = AW.make_writes(cfg, OPS, {}, have, due={o["id"] for o in OPS}, call=call, workers=1)
                logged = [json.loads(x) for x in cfg.calls.read_text(encoding="utf-8").splitlines()]
            self.assertEqual((out["written"], out["skipped"], out["failed"]), (2, 1, {}))
            self.assertEqual(have["sets.tick"]["api"], [["POST /api/sets/s1/tick", None]])
            self.assertEqual(have["workouts.store"]["skip"], "nothing to make")
            self.assertEqual(len(seen), 4)
            self.assertIn("Your earlier answer was not a write:\n- not JSON", seen[-1][0])
            self.assertTrue(all(e == llmcalls.EFFORT["api_writes"] for _, _, e in seen))
            self.assertEqual({r["step"] for r in logged}, {"1 api_writes"})


class Changes(unittest.TestCase):
    def test_rows_added_deleted_and_changed_with_secrets_hidden(self):
        before = {"sets": {'{"id": "s1"}': {"id": "s1", "reps": 8, "meta": '{"a": 1, "b": 2}'},
                           '{"id": "s2"}': {"id": "s2", "reps": 1, "meta": None}},
                  "users": {'{"id": 1}': {"id": 1, "password": "h1", "name": "a"}}}
        after = {"sets": {'{"id": "s1"}': {"id": "s1", "reps": 9, "meta": '{"b": 2, "a": 1}'},
                          '{"id": "s3"}': {"id": "s3", "reps": 2, "meta": None}},
                 "users": {'{"id": 1}': {"id": 1, "password": "h2", "name": "a"}},
                 "tokens": {'{"id": 7}': {"id": 7, "token": "t", "user_id": 1}}}
        self.assertEqual(AW.changes(before, after), {
            "sets": {"added": [{"id": "s3", "reps": 2, "meta": None}], "deleted": [{"id": "s2", "reps": 1,
                                                                                   "meta": None}],
                     "changed": [{"key": {"id": "s1"}, "columns": {"reps": [8, 9]}}]},  # the same JSON is no change
            "tokens": {"added": [{"id": 7, "token": "<hidden>", "user_id": 1}], "deleted": [], "changed": []},
            "users": {"added": [], "deleted": [],
                      "changed": [{"key": {"id": 1}, "columns": {"password": ["<hidden>", "<hidden: changed>"]}}]}})
        self.assertEqual(AW.changes(before, before), {})

    def test_the_sheet_shows_each_write_and_where_each_table_is(self):
        schema = S.load(FIX / "heart.md")
        ran = [{"name": "sets.tick", "op": "POST /api/sets/{id}/tick",
                "calls": [{"operation": "POST /api/sets/s1/tick", "arguments": None, "outcome": "taken"}],
                "changes": {"sets": {"added": [], "deleted": [], "changed": [
                                {"key": {"id": "s1"}, "columns": {"completed": [0, 1]}}]},
                            "audit_log": {"added": [{"id": 1, "what": "x" * 400}], "deleted": [], "changed": []}}},
               {"name": "sets.update", "op": "PATCH /api/sets/{id}",
                "calls": [{"operation": "PATCH /api/sets/s1", "arguments": {"reps": 8}, "outcome": "taken"}],
                "changes": {}}]
        text = AW.sheet(schema, ran, "Heart", "v1")
        self.assertIn("## sets.tick — POST /api/sets/{id}/tick", text)
        self.assertIn("0. POST /api/sets/s1/tick — taken", text)
        self.assertIn("- sets (the state spec's heart.sets):", text)
        self.assertIn('  - changed the row {"id": "s1"}: completed 0 → 1', text)
        self.assertIn("- audit_log (neither described in the state spec nor named in Out of scope):", text)
        self.assertIn("… (402 characters)", text)
        self.assertIn('0. PATCH /api/sets/s1 {"reps": 8} — taken', text)
        self.assertIn("It changed no row.", text)
        self.assertNotIn("outside its database", text)
        # rows the app keeps outside its database (an adapter's extra_rows) are said to be so
        ran[0]["outside"] = ["sets"]
        self.assertIn("- sets (the state spec's heart.sets; the app keeps these rows outside its database, and they "
                      "are given in the columns of that table):", AW.sheet(schema, ran, "Heart", "v1"))

    def test_verdicts_and_what_a_session_is_told(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v.json"
            path.write_text(json.dumps({"a": {"verdict": "changed", "sentences": ["sets.T1", ""], "note": "stamp"},
                                        "b": {"verdict": "fine"}}), encoding="utf-8")
            got = AW.read_verdicts(path, ["a", "b", "c"])
            self.assertEqual(got["a"], {"verdict": "changed", "note": "stamp", "sentences": ["sets.T1"]})
            self.assertEqual(got["b"]["verdict"], "missing")
            self.assertIn("not a verdict", got["b"]["note"])
            self.assertEqual(got["c"], {"verdict": "missing", "sentences": [], "note": "the session gave no verdict"})
            self.assertEqual(AW.read_verdicts(Path(tmp) / "none.json", ["a"])["a"]["verdict"], "missing")
            cfg = config(Path(tmp))
            text = AW.check_prompt(cfg, 3, answered=False)
            self.assertIn("./WRITES.md holds 3 of them", text)
            self.assertIn(f"./out/{AW.VERDICT_FILE}", text)
            self.assertNotIn("ANSWERS", text)
            self.assertIn("./ANSWERS.md", AW.check_prompt(cfg, 3, answered=True))


def config(root: Path, **extra) -> port.Config:
    home = root / "home"
    home.mkdir(parents=True, exist_ok=True)
    raw = {"name": "notebook", "title": "Notebook", "what": "a note-taking app", "prefix": "notebook",
           "source": str(root / "src"), "release": "v1", "commit": "abc", "version": "test-2",
           "work": str(root / "work"), "api": {"adapter": "adapter.py:App", "notes": "ids at data.id"}, **extra}
    (home / "app.json").write_text(json.dumps(raw), encoding="utf-8")
    return port.Config.load(home / "app.json")


class WarmUp(unittest.TestCase):
    """One light request before a write's "before" read (api.warm), or the adapter's own warm(), or nothing."""

    class Api:
        def __init__(self, fail=False, own=False):
            self.calls, self.fail = [], fail
            if own:
                self.warm = lambda: self.calls.append("warm()")

        def call(self, operation, arguments):
            self.calls.append(operation)
            if self.fail:
                raise RuntimeError("HTTP 500 boom")

    def test_the_named_operation_then_the_adapters_own_then_nothing(self):
        api = self.Api(own=True)
        self.assertEqual(AW.warm_up(api, "GET /api/v1/about"), {"op": "GET /api/v1/about", "outcome": "taken"})
        self.assertEqual(api.calls, ["GET /api/v1/about"])  # the named one wins over the adapter's warm()
        api = self.Api(own=True)
        self.assertEqual(AW.warm_up(api, None), {"op": "adapter.warm()", "outcome": "taken"})
        self.assertIsNone(AW.warm_up(self.Api(), None))

    def test_a_failed_warm_up_is_kept_and_stops_nothing(self):
        got = AW.warm_up(self.Api(fail=True), "GET /api/v1/about")
        self.assertEqual((got["outcome"], got["error"]), ("error", "HTTP 500 boom"))


class Command(unittest.TestCase):
    """The writes command with stand-ins for the model, the original app (its runs given), and the sessions."""

    def test_writes_are_made_run_rewritten_once_when_refused_and_checked_by_sessions(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            root = Path(tmp)
            cfg = config(root)
            ops = [{"id": "notes.store", "op": "POST /api/notes", "parameters": []},
                   {"id": "notes.update", "op": "PUT /api/notes/{id}", "parameters": ["id"]},
                   {"id": "notes.destroy", "op": "DELETE /api/notes/{id}", "parameters": ["id"]}]
            (root / "test-2.md").write_text(NOTEBOOK.read_text(encoding="utf-8"), encoding="utf-8")
            runs.add("notebook", "test-2", "step1", str(root / "test-2.md"), None)
            (root / "test-2.operations.json").write_text(json.dumps(ops), encoding="utf-8")
            runs.add("notebook", "test-2", "step4", str(root / "test-2.operations.json"), None)
            (cfg.out / "state_schema").mkdir(parents=True)

            def call(prompt, system, effort):
                op = re.search(r"its id (\S+);", prompt).group(1)
                path = {"notes.store": "/api/notes", "notes.update": "/api/notes/1",
                        "notes.destroy": "/api/notes/1"}[op]
                method = {"notes.store": "POST", "notes.update": "PUT", "notes.destroy": "DELETE"}[op]
                body = {"title": "again"} if "refused your earlier write" in prompt else {"title": "x"}
                return json.dumps({"name": op, "api": [{"op": f"{method} {path}", "body": body}]}), {}

            runs_seen: list[list[str]] = []

            def observe(writes, api, cluster, template, base, *, now=None, prefix="apiw", warm=None):
                runs_seen.append([w["name"] for w in writes])
                out = {}
                for w in writes:
                    refused = w["name"] == "notes.destroy" or (w["name"] == "notes.update"
                                                                and w["api"][0][1] == {"title": "x"})
                    calls = [{"operation": w["api"][0][0], "arguments": w["api"][0][1],
                              "outcome": "refused" if refused else "taken", **({"error": "HTTP 422"} if refused
                                                                               else {})}]
                    out[w["name"]] = {"name": w["name"], "op": w["op"], "calls": calls, "responses": [None],
                                      "changes": {} if refused else {"notes": {"added": [{"id": 1}], "deleted": [],
                                                                                "changed": []}},
                                      "refused": refused, "seconds": 0.1}
                return out

            @contextlib.contextmanager
            def original(c):
                yield AW.Original(api=None, cluster=None, template="tpl", base="public")

            told: list[str] = []

            def session(c, text, timeout):
                told.append((c.work / "WRITES.md").read_text(encoding="utf-8"))
                names = re.findall(r"^## (\S+) — ", told[-1], re.M)
                (c.out / AW.VERDICT_FILE).write_text(json.dumps(
                    {n: {"verdict": "explained", "sentences": [], "note": "notes.A2"} for n in names[:1]}),
                    encoding="utf-8")
                return {"out": {"subtype": "success", "num_turns": 1, "result": "checked", "session_id": "s-1"},
                        "seconds": 0.1}

            with mock.patch.object(AW, "observe", observe), mock.patch.object(AW, "start_state", lambda o, s, **k: {}), \
                    mock.patch.object(port, "session", session), mock.patch.object(port, "log", lambda *a: None):
                with cfg.open_run("step1", "writes") as run:
                    out = AW.check(cfg, call=call, original=original, batch=1, workers=1)
            self.assertEqual(runs_seen, [["notes.store", "notes.update", "notes.destroy"],
                                         ["notes.update", "notes.destroy"]])  # the refused ones once more
            self.assertEqual(out["refused"], 1)
            self.assertEqual(out["verdicts"], {"explained": 2, "refused": 1})
            self.assertEqual(len(told), 2)  # batch 1: a session per write the app took
            kept = [json.loads(x) for x in run.file("test-2.writes.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([k["name"] for k in kept], ["notes.store", "notes.update", "notes.destroy"])
            self.assertEqual(kept[1]["api"], [["PUT /api/notes/1", {"title": "again"}]])
            self.assertEqual(kept[1]["made_by"]["round"], 2)
            ran = [json.loads(x) for x in run.file("test-2.writes_run.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["refused"] for r in ran], [False, False, True])
            verdicts = {v["name"]: v for v in map(json.loads, run.file("test-2.writes_verdicts.jsonl")
                                                  .read_text(encoding="utf-8").splitlines())}
            self.assertEqual((verdicts["notes.store"]["verdict"], verdicts["notes.store"]["session"]),
                             ("explained", "s-1"))
            self.assertEqual(verdicts["notes.destroy"]["verdict"], "refused")
            self.assertIn("HTTP 422", verdicts["notes.destroy"]["note"])
            for left in ("WRITES.md", "ANSWERS.md", f"out/{AW.VERDICT_FILE}"):
                self.assertFalse((cfg.work / left).exists(), left)
            self.assertTrue(run.file("test-2.md").exists())  # fix copied the state spec into the run

    def test_the_state_spec_must_pass_the_checks_first(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            root = Path(tmp)
            cfg = config(root)
            (root / "test-2.md").write_text(NOTEBOOK.read_text(encoding="utf-8").replace(
                "# Notebook state schema — test-2\n", ""), encoding="utf-8")
            runs.add("notebook", "test-2", "step1", str(root / "test-2.md"), None)
            with cfg.open_run("step1", "writes"):
                with self.assertRaises(SystemExit) as e:
                    AW.check(cfg, call=None, original=None)
            self.assertIn("must pass fix's checks", str(e.exception))


class RestStandIn:
    """The heart app's own server behind a REST-shaped API, as the SQL it runs on its copy as the tables' owner:
    PATCH /api/sets/{id} changes weight and reps, POST /api/sets/{id}/tick ticks a set, stamps completed_at and logs it
    in a table the state spec does not describe; another user's set is refused."""

    def __init__(self, cluster: RT.Cluster, user: str = "alice"):
        self.cluster, self.user, self.conn, self.now, self.started = cluster, user, None, None, 0

    def start(self, db, now):
        self.db, self.conn, self.now = db, self.cluster.connect(db), now
        self.started += 1

    def reset(self):
        with contextlib.suppress(Exception):
            self.conn.close()
        self.conn = self.cluster.connect(self.db)

    def stop(self):
        if self.conn is not None:
            self.conn.close()

    def call(self, operation, arguments):
        method, path = operation.split(" ", 1)
        m = re.fullmatch(r"/api/sets/(\w+)(/tick)?", path)
        if not m:
            raise ValueError(f"no route {operation}")
        set_id = m.group(1)
        owner = self.conn.execute(
            f"SELECT w.user_id FROM {BASE}.sets s JOIN {BASE}.workout_exercises we ON we.id = s.exercise_id "
            f"JOIN {BASE}.workouts w ON w.id = we.workout_id WHERE s.id = %s", [set_id]).fetchone()
        if owner is None or owner[0] != self.user:
            raise PermissionError(f"HTTP 403: set {set_id} is not one of {self.user}'s")
        if method == "PATCH" and not m.group(2):
            changes = {k: arguments[k] for k in ("weight", "reps") if k in (arguments or {})}
            self.conn.execute(f"UPDATE {BASE}.sets SET {', '.join(f'{k} = %s' for k in changes)} WHERE id = %s",
                              [*changes.values(), set_id])
        elif method == "POST" and m.group(2):
            stamp = self.now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.conn.execute(f"UPDATE {BASE}.sets SET completed = 1, completed_at = %s WHERE id = %s",
                              [stamp, set_id])
            self.conn.execute(f"INSERT INTO {BASE}.audit_log (what) VALUES (%s)", [f"ticked {set_id}"])
        else:
            raise ValueError(f"no route {operation}")
        return {"data": {"id": set_id}}


class BootingStandIn(RestStandIn):
    """RestStandIn that, like Firefly III with its db_version, writes a row on its first request after each start or
    reset, whatever the request; GET /api/ping is its light request."""

    def start(self, db, now):
        super().start(db, now)
        self.fresh = True

    def reset(self):
        super().reset()
        self.fresh = True

    def call(self, operation, arguments):
        if getattr(self, "fresh", False):
            self.conn.execute(f"INSERT INTO {BASE}.audit_log (what) VALUES ('booted')")
            self.fresh = False
        if operation == "GET /api/ping":
            return {"ok": True}
        return super().call(operation, arguments)


class QueuedStandIn(RestStandIn):
    """RestStandIn that, like Immich v1.6.0_10-dev with an upload's exif row, writes its audit row in a background job
    after the call has answered: the row lands only when settle() runs."""

    def call(self, operation, arguments):
        held = []
        real = self.conn.execute

        class Hold:  # the stand-in's own audit insert is queued instead of run
            def execute(_, sql, params=None):
                if "audit_log" in sql:
                    held.append((sql, params))
                    return None
                return real(sql, params) if params is not None else real(sql)

        self.conn, conn = Hold(), self.conn
        try:
            out = super().call(operation, arguments)
        finally:
            self.conn = conn
        self.queued = getattr(self, "queued", []) + held
        return out

    def settle(self):
        for sql, params in getattr(self, "queued", []):
            self.conn.execute(sql, params)
        self.queued = []


class Settle(unittest.TestCase):
    def test_settle_runs_an_adapters_settle_and_skips_one_without_it(self):
        class With:
            settled = 0

            def settle(self):
                self.settled += 1

        w = With()
        RT.settle(w)
        RT.settle(object())  # an adapter without settle(): nothing to wait for
        self.assertEqual(w.settled, 1)


@unittest.skipUnless(DSN and psycopg, "needs EXOAPP_PG_DSN (a throwaway PostgreSQL 16 superuser) and psycopg")
class OnTheApp(unittest.TestCase):
    """Each write once on the heart fixture's own database, from the same template, read whole before and after."""

    @classmethod
    def setUpClass(cls):
        cls.cluster = RT.Cluster(DSN)
        cls.schema = S.load(FIX / "heart.md")
        cls.template = f"aw_tpl_{uuid.uuid4().hex[:8]}"
        with cls.cluster.connect() as c:
            c.execute(f"CREATE DATABASE {cls.template}")
        with cls.cluster.connect(cls.template) as c:
            c.execute(f"DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER}') THEN "
                      f"CREATE ROLE {OWNER} NOLOGIN; END IF; END $r$;")
            c.execute(f"CREATE SCHEMA {BASE} AUTHORIZATION {OWNER}")
            for t in cls.schema.tables:
                c.execute("\n".join(pg._create_table(t, BASE, OWNER)))
            c.execute(f"CREATE TABLE {BASE}.audit_log (id serial PRIMARY KEY, what text)")
            c.execute("SET session_replication_role = replica;\n" + SEED)

    @classmethod
    def tearDownClass(cls):
        cls.cluster.drop(cls.template)

    def test_each_write_runs_once_from_the_template_and_every_table_is_read(self):
        prefix = f"awt_{uuid.uuid4().hex[:6]}"
        writes = [write("sets.update", "PATCH /api/sets/{id}", [["PATCH /api/sets/s_bench2", {"weight": 70, "reps": 6}]]),
                  write("sets.tick", "POST /api/sets/{id}/tick", [["POST /api/sets/s_bench1/tick", None]]),
                  write("sets.other", "PATCH /api/sets/{id}", [["PATCH /api/sets/s_squat1", {"reps": 1}]])]
        app = RestStandIn(self.cluster)
        ran = AW.observe(writes, app, self.cluster, self.template, BASE, now=NOW, prefix=prefix)
        self.assertEqual(app.started, 1)  # started once, reset before each later write
        self.assertEqual(ran["sets.update"]["changes"], {"sets": {"added": [], "deleted": [], "changed": [
            {"key": {"id": "s_bench2"}, "columns": {"reps": [None, 6], "weight": [None, 70.0]}}]}})
        tick = ran["sets.tick"]["changes"]  # its own copy: the update above is not there
        self.assertEqual(tick["sets"]["changed"], [{"key": {"id": "s_bench1"}, "columns": {
            "completed": [0, 1], "completed_at": [None, "2026-11-25T09:30:00Z"]}}])
        self.assertEqual(tick["audit_log"]["added"], [{"id": 1, "what": "ticked s_bench1"}])  # outside the state spec
        self.assertTrue(ran["sets.other"]["refused"])
        self.assertIn("HTTP 403", ran["sets.other"]["calls"][0]["error"])
        self.assertEqual(ran["sets.other"]["changes"], {})
        self.assertIn("neither described in the state spec", AW.sheet(self.schema, [ran["sets.tick"]], "Heart", "v1"))
        names = sorted(n for n, _ in RT.base_tables(self.cluster, self.template, BASE))
        self.assertEqual(names, ["audit_log", "exercises", "rest", "sets", "workout_exercises", "workouts"])
        with self.cluster.connect() as c:
            left = c.execute("SELECT datname FROM pg_database WHERE datname LIKE %s", [f"{prefix}%"]).fetchall()
        self.assertEqual(left, [])  # the copy is dropped

    def test_a_warm_up_keeps_what_the_app_writes_on_its_first_request_out_of_the_write(self):
        writes = [write("sets.update", "PATCH /api/sets/{id}", [["PATCH /api/sets/s_bench2", {"reps": 6}]]),
                  write("sets.again", "PATCH /api/sets/{id}", [["PATCH /api/sets/s_bench2", {"reps": 7}]])]
        cold = AW.observe(writes, BootingStandIn(self.cluster), self.cluster, self.template, BASE, now=NOW,
                          prefix=f"awc_{uuid.uuid4().hex[:6]}")
        self.assertEqual([r["what"] for r in cold["sets.update"]["changes"]["audit_log"]["added"]], ["booted"])
        self.assertNotIn("warm", cold["sets.update"])
        warm = AW.observe(writes, BootingStandIn(self.cluster), self.cluster, self.template, BASE, now=NOW,
                          prefix=f"aww_{uuid.uuid4().hex[:6]}", warm="GET /api/ping")
        for name in ("sets.update", "sets.again"):  # after the start and after the reset alike
            self.assertEqual(set(warm[name]["changes"]), {"sets"})
            self.assertEqual(warm[name]["warm"], {"op": "GET /api/ping", "outcome": "taken"})

    def test_rows_a_write_leaves_to_a_background_job_count_once_the_app_has_settled(self):
        writes = [write("sets.tick", "POST /api/sets/{id}/tick", [["POST /api/sets/s_bench1/tick", None]])]
        ran = AW.observe(writes, QueuedStandIn(self.cluster), self.cluster, self.template, BASE, now=NOW,
                         prefix=f"awq_{uuid.uuid4().hex[:6]}")
        self.assertEqual(ran["sets.tick"]["changes"]["audit_log"]["added"], [{"id": 1, "what": "ticked s_bench1"}])

    def test_the_writer_sees_the_state_specs_tables_with_secrets_hidden(self):
        orig = AW.Original(api=None, cluster=self.cluster, template=self.template, base=BASE)
        start = AW.start_state(orig, self.schema, prefix=f"aws_{uuid.uuid4().hex[:6]}")
        self.assertEqual(sorted(start), ["exercises", "sets", "workout_exercises", "workouts"])  # rest holds no row
        self.assertNotIn("audit_log", start)  # not the state spec's
        self.assertEqual(len(start["sets"]), 3)


if __name__ == "__main__":
    unittest.main()
