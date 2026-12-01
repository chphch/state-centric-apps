"""Offline tests of the Joplin environment's pieces (no casablanca, no network, no PostgreSQL): the mirror's schema
derivation from a SQLite schema shaped like the releases' (a TEXT and an INTEGER primary key, AUTOINCREMENT, quoted
defaults, FTS virtual table with its shadow tables, a view, a trigger, a unique index), the committed pg_setup.sql and
db_columns.json of both releases against each other, what the adapter sends for each kind of call (REST with the
token in the query, a form upload, a command's argv), the release's names and ports, and the smoke cases.

    python3 -I -m unittest discover -s experiments/shared/app_builder/apps/joplin/tests -v
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (str(HERE.parent), str(HERE.parents[2])):
    if p not in sys.path:
        sys.path.insert(0, p)
import api_operations  # noqa: E402
import joplin_env  # noqa: E402
import mirror  # noqa: E402
import twin_smoke  # noqa: E402
from adapter import JoplinAPI  # noqa: E402

SCHEMA = """
CREATE TABLE folders (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT "", created_time INT NOT NULL,
  user_created_time INT NOT NULL DEFAULT 0, is_shared INT NOT NULL DEFAULT "0");
CREATE INDEX folders_title ON folders (title);
CREATE TABLE notes (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT "", latitude NUMERIC NOT NULL DEFAULT 0,
  created_time INT NOT NULL);
CREATE TABLE note_tags (id TEXT PRIMARY KEY, note_id TEXT NOT NULL, tag_id TEXT NOT NULL);
CREATE TABLE item_changes (id INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT NOT NULL, type INT NOT NULL);
CREATE TABLE sync_items (id INTEGER PRIMARY KEY, sync_target INT NOT NULL);
CREATE TABLE key_values (id INTEGER PRIMARY KEY, `key` TEXT NOT NULL, value TEXT NOT NULL);
CREATE UNIQUE INDEX key_values_key ON key_values (key);
CREATE TABLE version (version INT NOT NULL);
CREATE TABLE notes_normalized (id TEXT NOT NULL, title TEXT NOT NULL DEFAULT "");
CREATE VIRTUAL TABLE notes_fts USING fts4(content="notes_normalized", notindexed="id", id, title);
CREATE VIEW tags_with_note_count AS SELECT 1 AS x;
CREATE TRIGGER notes_after_insert AFTER INSERT ON notes_normalized BEGIN
  INSERT INTO notes_fts(docid, id, title) SELECT rowid, id, title FROM notes_normalized WHERE rowid = new.rowid;
END;
"""


def connection() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.executescript(SCHEMA)
    c.execute("INSERT INTO item_changes (item_id, type) VALUES ('x', 1)")  # makes sqlite_sequence
    return c


class Mirror(unittest.TestCase):
    def test_the_tables_that_are_mirrored(self):
        got = {t["name"]: t for t in mirror.mirror_tables(connection())}
        self.assertEqual(sorted(got), ["folders", "item_changes", "key_values", "note_tags", "notes", "notes_normalized",
                                       "sqlite_sequence", "sync_items", "version"])
        self.assertNotIn("notes_fts", got, "the virtual table is rebuilt by the triggers")
        self.assertFalse([n for n in got if n.startswith("notes_fts_")], "its shadow tables too")
        self.assertEqual([c["name"] for c in got["sqlite_sequence"]["columns"]], ["name", "seq"])
        self.assertEqual([c["type"] for c in got["sqlite_sequence"]["columns"]], ["text", "bigint"],
                         "sqlite_sequence's columns are declared without a type")

    def test_types_defaults_and_keys(self):
        got = {t["name"]: t for t in mirror.mirror_tables(connection())}
        folders = {c["name"]: c for c in got["folders"]["columns"]}
        self.assertEqual((folders["id"]["type"], folders["title"]["type"], folders["created_time"]["type"]),
                         ("text", "text", "bigint"))
        self.assertEqual(folders["title"]["default"], "''", 'a double-quoted "" is the empty string')
        self.assertEqual(folders["is_shared"]["default"], "'0'", 'a double-quoted "0" is a string that bigint takes')
        self.assertEqual(folders["user_created_time"]["default"], "0")
        self.assertEqual({c["name"]: c["type"] for c in got["notes"]["columns"]}["latitude"], "double precision")
        self.assertEqual(got["folders"]["pk"], ["id"])
        self.assertFalse(got["folders"]["rowid_alias"], "a TEXT key is not the rowid")
        self.assertTrue(got["item_changes"]["rowid_alias"])
        self.assertTrue(got["sync_items"]["rowid_alias"])
        self.assertEqual(got["version"]["pk"], [])
        self.assertEqual(got["key_values"]["unique"], [["key"]], "a unique index is mirrored, a plain one is not")
        self.assertEqual(got["folders"]["unique"], [])

    def test_the_ddl(self):
        sql = mirror.ddl(mirror.mirror_tables(connection()), "joplin_owner")
        item = sql.split('CREATE TABLE public."item_changes" (')[1].split(");")[0]
        self.assertIn('"id" bigint GENERATED BY DEFAULT AS IDENTITY', item)
        self.assertIn('PRIMARY KEY ("id")', item)
        folders = sql.split('CREATE TABLE public."folders" (')[1].split(");")[0]
        self.assertIn('"title" text NOT NULL DEFAULT \'\'', folders)
        self.assertIn('"is_shared" bigint NOT NULL DEFAULT \'0\'', folders)
        self.assertIn('"id" text,', folders)
        self.assertIn("ALTER TABLE public.\"folders\" OWNER TO joplin_owner;", sql)
        self.assertIn('CREATE UNIQUE INDEX "key_values_key_key" ON public."key_values" ("key");', sql)
        self.assertNotIn("notes_fts", sql)
        self.assertNotIn("tags_with_note_count", sql)
        self.assertEqual(mirror.columns_json(mirror.mirror_tables(connection()))["version"], ["version"])

    def test_an_unknown_type_stops_the_derivation(self):
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE t (a DATETIME)")
        with self.assertRaises(SystemExit):
            mirror.mirror_tables(c)

    def test_values_that_do_not_fit_stop_a_pull(self):
        col = {"name": "x", "type": "bigint"}
        self.assertEqual(mirror.check_value("t", col, 5), 5)
        self.assertIsNone(mirror.check_value("t", col, None))
        for bad in ("5", 5.5, True):
            with self.assertRaises(SystemExit):
                mirror.check_value("t", col, bad)
        num = {"name": "latitude", "type": "double precision"}
        self.assertEqual(mirror.check_value("t", num, 0), 0.0, "SQLite keeps a whole REAL as an INTEGER")
        self.assertIsInstance(mirror.check_value("t", num, 0), float)
        with self.assertRaises(SystemExit):
            mirror.check_value("t", {"name": "n", "type": "text"}, 7)

    def test_the_push_order_does_not_depend_on_the_locale(self):
        got = {t["name"]: t for t in mirror.mirror_tables(connection())}
        self.assertEqual(mirror.order_by(got["folders"]), '"id" COLLATE "C"')
        self.assertEqual(mirror.order_by(got["item_changes"]), '"id"')
        self.assertEqual(mirror.order_by(got["version"]), '"version"', "a table without a key by every column")
        self.assertEqual(mirror.order_by(got["notes_normalized"]), '"id" COLLATE "C", "title" COLLATE "C"')

    def test_a_default_is_as_the_release_wrote_it(self):
        self.assertIsNone(mirror.default_sql(None))
        self.assertEqual(mirror.default_sql('""'), "''")
        self.assertEqual(mirror.default_sql('"it\'s"'), "'it''s'")
        self.assertEqual(mirror.default_sql("1"), "1")


class Committed(unittest.TestCase):
    """The files `pg_env.py dump` and `columns` made agree with each other and with the release's schema."""

    def tables(self, tag: str) -> dict[str, list[str]]:
        sql = (HERE.parent / tag / "pg_setup.sql").read_text(encoding="utf-8")
        out = {}
        for name, body in re.findall(r'CREATE TABLE public\."(\w+)" \((.*?)\n\);', sql, re.S):
            out[name] = re.findall(r'^  "(\w+)" ', body, re.M)
        return out

    def test_setup_and_columns_agree(self):
        for tag in joplin_env.RELEASES:
            cols = json.loads((HERE.parent / tag / "db_columns.json").read_text(encoding="utf-8"))
            self.assertEqual(self.tables(tag), cols, tag)

    def test_the_releases_schemas(self):
        old, new = self.tables("v0.10.65"), self.tables("v1.4.10")
        self.assertEqual(sorted(old), ["deleted_items", "folders", "note_tags", "notes", "resources", "settings",
                                       "sync_items", "table_fields", "tags", "version"])
        self.assertIn("notes_normalized", new)
        self.assertIn("sqlite_sequence", new)
        self.assertNotIn("notes_fts", new)
        self.assertNotIn("sqlite_sequence", old, "v0.10.65 has no AUTOINCREMENT table")
        self.assertIn("parent_id", new["folders"])
        self.assertNotIn("parent_id", old["folders"])
        self.assertEqual(old["notes"][:8], new["notes"][:8])

    def test_app_json_loads(self):
        from port import Config  # noqa: PLC0415
        for tag in joplin_env.RELEASES:
            cfg = Config.load(HERE.parent / tag / "app.json")
            self.assertEqual((cfg.name, cfg.release, cfg.version), ("joplin", tag, tag))
            r = joplin_env.release(tag)
            self.assertEqual(r.db_port, int(cfg.api and r.app_json["deploy"]["cluster"]["port"]))
            self.assertEqual(cfg.api["args"], [tag])
            self.assertTrue((HERE.parent / "adapter.py").exists())
            self.assertEqual(r.app_json["deploy"]["owner"], joplin_env.OWNER)


class Environment(unittest.TestCase):
    def test_the_releases(self):
        old, new = joplin_env.release("v0.10.65"), joplin_env.release("v1.4.10")
        self.assertFalse(old.rest)
        self.assertTrue(new.rest)
        self.assertNotEqual((old.key, old.db_port, old.secrets), (new.key, new.db_port, new.secrets))
        self.assertEqual(old.node, ["node", "-r", "/opt/jp/cli-headless.js", "/joplin/CliClient/build/main.js"])
        self.assertEqual(new.node, ["node", "/joplin/packages/app-cli/build/main.js"])
        self.assertTrue(new.image.startswith("joplin-env-1410:"))
        self.assertTrue(old.image.startswith("joplin-env-01065:"))
        with self.assertRaises(SystemExit):
            joplin_env.release("v3.7.22")

    def test_the_moment_is_utc(self):
        now = dt.datetime(2026, 11, 20, 12, 0, tzinfo=dt.timezone(dt.timedelta(hours=2)))
        self.assertEqual(joplin_env.moment_text(now), "2026-11-20 10:00:00")
        with self.assertRaises(SystemExit):
            joplin_env.moment_text(dt.datetime(2026, 11, 20, 12, 0))

    def test_the_container(self):
        r = joplin_env.release("v1.4.10")
        script = joplin_env.container_script(r, "jp14-app", "~/p", 18471, "2026-11-20 10:00:00")
        self.assertIn('-u "$(id -u):$(id -g)"', script)
        self.assertIn('-e "FAKETIME=2026-11-20 10:00:00"', script)
        self.assertIn("-e FAKETIME_DONT_FAKE_MONOTONIC=1", script)
        self.assertIn("-p 127.0.0.1:18471:8000", script)
        self.assertIn("--dns 127.0.0.1", script)
        self.assertIn("sh /opt/jp/run.sh", script)
        self.assertIn("JoplinClipperServer", script)
        self.assertIn(f"sleep {joplin_env.INDEX_WAIT}", script, "the first call waits for the app's search index timer")
        free = joplin_env.container_script(r, "jp14-app", "~/p", 18471)
        self.assertNotIn("FAKETIME", free, "no moment, no stopped clock")
        old = joplin_env.container_script(joplin_env.release("v0.10.65"), "jp010-app", "~/p", None)
        self.assertIn("sleep infinity", old)
        self.assertNotIn(f"sleep {joplin_env.INDEX_WAIT}", old)
        self.assertNotIn("-p 127.0.0.1", old, "no server to publish")
        self.assertNotIn("CLI_COMMANDS", script + free + old, "no bridge unless asked for: the twin run's adapter is unchanged")

    def test_the_container_with_the_command_line_route(self):
        """bridge= turns the forwarder's command-line route on (images/proxy.js); the token reaches the container through
        the script's environment, not a command line; v0.10.65 has no server, so its container runs only the forwarder."""
        bridge = {"commands": ["ls", "mknote"], "token": "t0k"}
        new = joplin_env.container_script(joplin_env.release("v1.4.10"), "p0", "~/p", 18440, "2026-11-20 10:00:00",
                                          bridge=bridge)
        self.assertIn("BRIDGE_TOKEN=t0k docker run", new)
        self.assertIn("-e BRIDGE_TOKEN ", new)
        self.assertIn("-e CLI_COMMANDS=ls,mknote ", new)
        self.assertNotIn("NO_SERVER", new)
        self.assertIn("JoplinClipperServer", new)
        old = joplin_env.container_script(joplin_env.release("v0.10.65"), "p0", "~/p", 18900, "2026-11-20 10:00:00",
                                          bridge={"commands": ["ls"]})
        self.assertIn("sh /opt/jp/run.sh", old)
        self.assertIn("-e NO_SERVER=1 -e CLI_PRELOAD=/opt/jp/cli-headless.js", old, "the release's headless preload")
        self.assertIn("-p 127.0.0.1:18900:8000", old)
        self.assertNotIn("BRIDGE_TOKEN", old, "the release has no credential")
        self.assertNotIn("sleep infinity", old)
        self.assertNotIn("JoplinClipperServer", old)


class FirstStart(unittest.TestCase):
    """first_start's order of work, with every command on casablanca replaced by a record."""

    def run_it(self, tag: str):
        from unittest import mock  # noqa: PLC0415
        log: list = []
        r = joplin_env.release(tag)
        cols = json.dumps({"settings": [], "notes_normalized": [], "sqlite_sequence": [], "item_changes": [], "notes": []}
                          if r.rest else {"settings": [], "notes": []})

        def mirror_cmd(rel, command, *args):
            log.append(("mirror", command, args[args.index("--tables") + 1] if "--tables" in args else None))
            return cols if command == "columns" else '{"settings": 1}\n'
        with mock.patch.object(joplin_env, "ssh", side_effect=lambda cmd, **kw: log.append(("ssh", " ".join(cmd) if isinstance(cmd, list) else cmd)) or ""), \
                mock.patch.object(joplin_env, "serve", side_effect=lambda *a, **k: log.append(("serve", a[1]))), \
                mock.patch.object(joplin_env, "stop", side_effect=lambda *a, **k: log.append(("stop",))), \
                mock.patch.object(joplin_env, "cli", side_effect=lambda rel, args, **k: log.append(("cli", args)) or (0, "", "")), \
                mock.patch.object(joplin_env, "pull", side_effect=lambda rel, db, profile: log.append(("pull", db))), \
                mock.patch.object(joplin_env, "run_mirror", side_effect=mirror_cmd):
            joplin_env.first_start(r, "start_db", MOMENT_)
        return log

    def test_v1_4_10_has_the_app_build_its_index_then_copies_what_it_wrote(self):
        log = self.run_it("v1.4.10")
        kinds = [x[0] for x in log]
        self.assertIn("initialIndexingDone", log[0][1], "the index is rebuilt from the notes")
        self.assertEqual(kinds.index("serve") < kinds.index("pull") < kinds.index("mirror"), True)
        self.assertEqual(("pull", "start_db_firststart"), log[kinds.index("pull")], "pulled into a scratch database")
        copied = [x for x in log if x[:2] == ("mirror", "copy")][0]
        self.assertEqual(copied[2], "settings,notes_normalized,item_changes,sqlite_sequence", "only what the app writes")
        self.assertEqual(log[-1][0], "ssh", "the scratch database is dropped last")
        self.assertIn("DROP DATABASE IF EXISTS start_db_firststart", log[-1][1])
        self.assertIn(("stop",), log)

    def test_v0_10_65_runs_a_command_so_the_app_starts(self):
        log = self.run_it("v0.10.65")
        self.assertIn(("cli", ["version"]), log)
        copied = [x for x in log if x[:2] == ("mirror", "copy")][0]
        self.assertEqual(copied[2], "settings", "the release has no search index")
        self.assertFalse([x for x in log if x[0] == "ssh" and "initialIndexingDone" in x[1]])


MOMENT_ = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)


class _Server(BaseHTTPRequestHandler):
    seen: list[dict] = []
    answer = ("200", b'{"items": []}')

    def log_message(self, *a):  # noqa: D102
        pass

    def handle_any(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.seen.append({"method": self.command, "path": self.path, "body": self.rfile.read(length),
                          "type": self.headers.get("Content-Type")})
        code, body = self.answer
        self.send_response(int(code))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_DELETE = handle_any


class Adapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Server)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def api(self) -> JoplinAPI:
        a = JoplinAPI("v1.4.10", base=f"http://127.0.0.1:{self.server.server_port}")
        a.db, a.token = "db", "tok"
        _Server.seen.clear()
        _Server.answer = ("200", b'{"items": []}')
        return a

    def test_a_get_takes_its_arguments_in_the_query_with_the_token(self):
        a = self.api()
        self.assertEqual(a.call("GET /notes", {"fields": "id,title", "limit": 5}), {"items": []})
        self.assertEqual(_Server.seen[0]["path"], "/notes?token=tok&fields=id%2Ctitle&limit=5")
        a.call("GET /search?query=cats", {"type": "folder"})
        self.assertEqual(_Server.seen[1]["path"], "/search?query=cats&token=tok&type=folder", "an operation's own query is kept")

    def test_a_write_takes_a_json_body(self):
        a = self.api()
        a.call("POST /notes", {"title": "T", "parent_id": "p"})
        got = _Server.seen[0]
        self.assertEqual((got["method"], got["path"], got["type"]), ("POST", "/notes?token=tok", "application/json"))
        self.assertEqual(json.loads(got["body"]), {"title": "T", "parent_id": "p"})
        a.call("DELETE /notes/abc", None)
        self.assertEqual((_Server.seen[1]["method"], _Server.seen[1]["body"]), ("DELETE", b""))

    def test_an_error_answer_is_a_refusal(self):
        a = self.api()
        _Server.answer = ("404", b'{"error": "Not Found"}')
        with self.assertRaises(RuntimeError) as e:
            a.call("GET /notes/nope")
        self.assertIn("HTTP 404", str(e.exception))

    def test_an_upload_is_a_form_with_props_and_the_file(self):
        a = self.api()
        a.call("POST /resources", {"data": {"filename": "a.txt", "text": "hello", "content_type": "text/plain"},
                                   "title": "A"})
        got = _Server.seen[0]
        self.assertTrue(got["type"].startswith("multipart/form-data; boundary="))
        body = got["body"].decode()
        self.assertIn('name="props"', body)
        self.assertIn('{"title": "A"}', body)
        self.assertIn('name="data"; filename="a.txt"', body)
        self.assertIn("hello", body)

    def test_a_command_is_its_options_then_its_arguments(self):
        self.assertEqual(JoplinAPI.argv("rmnote", {"args": ["Doomed"], "options": ["-f"]}), ["rmnote", "-f", "Doomed"])
        self.assertEqual(JoplinAPI.argv("ls", {"options": {"-n": 3, "-l": True}}), ["ls", "-n", "3", "-l"])
        self.assertEqual(JoplinAPI.argv("mkbook", {"args": ["A b"]}), ["mkbook", "A b"])
        self.assertEqual(JoplinAPI.argv("version", {}), ["version"])

    def test_nothing_runs_before_start(self):
        with self.assertRaises(RuntimeError):
            JoplinAPI("v1.4.10").call("GET /ping")
        a = JoplinAPI("v0.10.65")
        a.db = "db"
        with self.assertRaises(RuntimeError) as e:
            a.call("GET /folders")
        self.assertIn("no REST API", str(e.exception))


class Smoke(unittest.TestCase):
    def test_the_cases(self):
        for tag, cases in (("v1.4.10", twin_smoke.cases_1_4_10()), ("v0.10.65", twin_smoke.cases_0_10_65())):
            names = [c.name for c in cases]
            self.assertEqual(len(set(names)), len(names), tag)
            tables = set(json.loads((HERE.parent / tag / "db_columns.json").read_text(encoding="utf-8")))
            for c in cases:
                self.assertTrue(c.changes <= tables, (tag, c.name, c.changes - tables))
                for op, _args in c.api:
                    self.assertTrue(op.startswith("CLI ") or (tag == "v1.4.10" and re.match(r"^(GET|POST|PUT|DELETE) /", op)),
                                    (tag, op))
        self.assertFalse([op for c in twin_smoke.cases_0_10_65() for op, _ in c.api if not op.startswith("CLI ")],
                         "v0.10.65 has no REST API")

    def test_random_ids_are_named_by_their_order_of_appearance(self):
        a, b, c, d = "a" * 32, "b" * 32, "c" * 32, "d" * 32
        run1 = {"notes": {"1": {"id": a, "parent_id": b, "title": "Note"}}, "folders": {"1": {"id": b, "title": "F"}}}
        run2 = {"notes": {"1": {"id": c, "parent_id": d, "title": "Note"}}, "folders": {"1": {"id": d, "title": "F"}}}
        self.assertEqual(twin_smoke.normalize(run1), twin_smoke.normalize(run2))
        other = {"notes": {"1": {"id": c, "parent_id": c, "title": "Note"}}, "folders": {"1": {"id": d, "title": "F"}}}
        self.assertNotEqual(twin_smoke.normalize(run1), twin_smoke.normalize(other), "a changed link is a difference")

    def test_changed(self):
        before = {"t": {"1": {"a": 1}, "2": {"a": 2}}, "u": {}}
        after = {"t": {"1": {"a": 1}, "2": {"a": 3}, "3": {"a": 4}}, "u": {}}
        self.assertEqual(twin_smoke.changed(before, after), {"t": {"added": 1, "removed": 0, "updated": 1}})


class Operations(unittest.TestCase):
    def test_a_command_file_is_read(self):
        text = """class Command extends BaseCommand {
	usage() { return 'rmnote <note-pattern>'; }
	description() { return _('Deletes the notes matching <note-pattern>.'); }
	options() { return [['-f, --force', _('Deletes the notes without asking for confirmation.')]]; }
	async action(args) { await Note.delete(1); }
}"""
        c = api_operations.cli_command("rmnote", text)
        self.assertEqual((c["usage"], c["parameters"], c["writes"], c["enabled"], c["compatible_uis"]),
                         ("rmnote <note-pattern>", ["note-pattern"], True, True, None))
        self.assertEqual(c["options"], [{"flags": "-f, --force",
                                         "description": "Deletes the notes without asking for confirmation."}])
        gui = api_operations.cli_command("exit", "usage() { return 'exit'; }\ncompatibleUis() { return ['gui']; }\n"
                                                  "enabled() { return false; }")
        self.assertEqual((gui["compatible_uis"], gui["enabled"], gui["writes"]), (["gui"], False, False))
        read = api_operations.cli_command("cat", "usage() { return 'cat <note>'; }\nasync action(a) { "
                                                  "const item = await app().loadItem(BaseModel.TYPE_NOTE, t); }")
        self.assertFalse(read["writes"])
        self.assertTrue(read["loads_note"])

    def test_the_rest_table(self):
        ops = {f"{m} {p}": w for m, p, w, _ in api_operations.REST}
        self.assertEqual(sum(1 for w in ops.values() if w), 17)
        for op in ("GET /ping", "POST /notes", "PUT /notes/{id}", "DELETE /tags/{id}/notes/{noteId}",
                   "POST /resources", "GET /resources/{id}/file", "GET /search"):
            self.assertIn(op, ops)
        self.assertFalse(ops["GET /search"])
        self.assertTrue(ops["POST /tags/{id}/notes"])
        self.assertEqual(len(ops), len(api_operations.REST), "no route twice")

    def test_every_story_support_row_has_a_place_for_both_releases(self):
        """The rows' interfaces are all ones the tables above name, or ones that do not run headless."""
        for tag in joplin_env.RELEASES:
            rows = [json.loads(x) for x in (api_operations.STORY_SUPPORT / tag / "api" / "operations.jsonl")
                    .read_text(encoding="utf-8").splitlines() if x.strip()]
            for r in rows:
                iface = r["interface"]
                known = (iface.startswith(("Data REST API", "Terminal", "joplin", "Joplin", "CLI command module"))
                         or any(iface.startswith(p) for p, _ in api_operations.NOT_HEADLESS_INTERFACES))
                self.assertTrue(known, (tag, r["id"], iface))


if __name__ == "__main__":
    unittest.main()
