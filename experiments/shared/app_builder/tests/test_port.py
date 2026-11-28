"""Tests of step 1 when porting (../port.py) that need no model: the design quoted to the writing session, the
prompt, an app's config, the comparison with the migrated database, the fix rounds with a stand-in session, and
which refutations go back to a session. Standard library only:

    python3 -m unittest discover -s experiments/shared/app_builder/tests -v      (from the dataact folder)
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # experiments/shared/app_builder
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
import port  # noqa: E402
import runs  # noqa: E402
from exoapp import schema as S  # noqa: E402

NOTEBOOK = HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "notebook" / "test-2.md"
FIREFLY = HERE.parent / "apps" / "fireflyiii" / "app.json"


def config(root: Path, **extra) -> port.Config:
    home = root / "home"
    home.mkdir(parents=True, exist_ok=True)
    raw = {"name": "notebook", "title": "Notebook", "what": "a note-taking app", "prefix": "notebook",
           "source": str(root / "src"), "release": "v1", "commit": "abc", "version": "test-2",
           "work": str(root / "work"), **extra}
    (home / "app.json").write_text(json.dumps(raw), encoding="utf-8")
    return port.Config.load(home / "app.json")


class Design(unittest.TestCase):
    def test_step_one_and_the_ports_differences_are_quoted(self):
        text = port.design_text()
        self.assertTrue(text.startswith("1. **State spec writer**"))
        self.assertIn("## 옮기기", text)
        self.assertNotIn("2. **Translation checker**", text)

    def test_the_prompt_names_the_release_and_asks_for_interfaces_only(self):
        cfg = port.Config.load(FIREFLY)
        text = port.prompt(cfg)
        for part in ("Firefly III", "v6.7.9", "ba26768", "out/state_schema/6.7.9.md", "fireflyiii.<table>",
                     "interfaces only", "Leave out UI state", "out/state_schema/6.7.9.questions.md"):
            self.assertIn(part, text)
        self.assertIn(port.design_text(), text)


class Configs(unittest.TestCase):
    def test_firefly_config_loads_with_its_database_columns(self):
        cfg = port.Config.load(FIREFLY)
        self.assertEqual((cfg.prefix, cfg.version), ("fireflyiii", "6.7.9"))
        self.assertTrue(cfg.db_columns is not None and cfg.db_columns.exists())
        self.assertEqual(cfg.file(".basis.jsonl").name, "6.7.9.basis.jsonl")

    def test_an_unknown_field_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                config(Path(tmp), colour="blue")


class Database(unittest.TestCase):
    def test_differences_from_the_migrated_database(self):
        schema = S.load(NOTEBOOK)
        notes = schema.table("notes")
        have = {c.name for c in notes.columns}
        columns = {"notes": sorted(have - {"title"}) + ["archived"], "folders": [c.name for c in
                   schema.table("folders").columns], "sessions": ["id"]}
        lines = port.db_differences(schema, columns)
        self.assertIn("notebook.notes: the state spec has column title, which the database does not have", lines)
        self.assertIn("notebook.notes: the database has column archived, which the state spec leaves out", lines)
        self.assertIn("sessions: a table of the database that the state spec neither describes nor names in Out of "
                      "scope", lines)

    def test_a_table_named_out_of_scope_is_no_difference(self):
        text = NOTEBOOK.read_text(encoding="utf-8").rstrip("\n") + (
            "\n- the oauth_* tables and migrations: the framework's own bookkeeping, not the app's state\n")
        schema = S.parse(text)
        lines = port.db_differences(schema, {"oauth_clients": ["id"], "migrations": ["id"], "jobs": ["id"]})
        self.assertEqual([line.split(":")[0] for line in lines], ["jobs"])

    def test_out_of_scope_names_a_table_as_the_sentences_do(self):
        # notebook.audit is the name the state spec's sentences give the table; stats.daily is another schema's daily
        text = NOTEBOOK.read_text(encoding="utf-8").rstrip("\n") + (
            "\n- the tables notebook.audit and stats.daily: written only by the data dump\n")
        schema = S.parse(text)
        lines = port.db_differences(schema, {"audit": ["id"], "daily": ["id"]})
        self.assertEqual([line.split(":")[0] for line in lines], ["daily"])

    def test_a_table_of_another_schema_has_the_state_specs_name(self):
        # db_columns keys a table outside the default schema as schema.table; the state spec names it schema__table
        # (../state_schema/README.md §파일 모양, 여러 schema 의 표)
        schema = S.load(NOTEBOOK)
        columns = {t.name: [c.name for c in t.columns] for t in schema.tables}
        columns["stats.daily"] = ["owner_id", "n"]
        lines = port.db_differences(schema, columns)
        self.assertEqual(lines, ["stats__daily: a table of the database that the state spec neither describes nor "
                                 "names in Out of scope"])


SETUP = """CREATE TABLE public.notes (
    id integer NOT NULL,
    title text NOT NULL,
    slug text NOT NULL,
    done_at timestamp(0) without time zone NOT NULL,
    created timestamp(0) without time zone DEFAULT now() NOT NULL,
    locked boolean NOT NULL,
    folder integer,
    CONSTRAINT notes_title CHECK ((title <> ''::text))
);

CREATE TABLE public.screen (
    tab text NOT NULL
);

CREATE TABLE public.settings (
    key character varying(255) NOT NULL,
    value text
);

ALTER TABLE ONLY public.notes ALTER COLUMN id SET DEFAULT nextval('public.notes_id_seq'::regclass);
"""


class Unfilled(unittest.TestCase):
    # Firefly III's step 1 said user_id is set by the app but no trigger set it; every add failed in step 2 and 4.
    def test_required_columns_read_not_null_without_a_default(self):
        need = port.required_columns(SETUP)
        self.assertEqual(need["notes"], {"title", "slug", "done_at", "locked"})  # id: a sequence; created: a default
        self.assertEqual(need["settings"], {"key"})

    def test_a_column_only_the_app_sets_and_no_trigger_fills_is_listed(self):
        lines = port.unfilled_columns(S.load(NOTEBOOK), port.required_columns(SETUP))
        listed = sorted(line.split(":")[0] for line in lines)
        # done_at is named by notes.T1; title is set by the user; screen gets no adds; settings.A2 adds
        self.assertEqual(listed, ["notebook.notes.locked", "notebook.notes.slug", "notebook.settings.key"])
        # a column the table's **Owner** line declares is filled by the app with the user who adds the row
        text = NOTEBOOK.read_text(encoding="utf-8")
        owned = text.replace("**Access**\n- `notes.A1`", "**Owner** `locked`\n\n**Access**\n- `notes.A1`", 1)
        self.assertNotEqual(owned, text)
        lines = port.unfilled_columns(S.parse(owned), port.required_columns(SETUP))
        self.assertNotIn("notebook.notes.locked", [line.split(":")[0] for line in lines])

    def test_a_column_the_app_fills_when_the_user_gives_none_is_listed(self):
        # wger 2.0 (2026-11-27): Django fills has_goal_calories ("default 0") and is_active in the app, never in the
        # database, so an add that left them out was refused in step 4
        text = NOTEBOOK.read_text(encoding="utf-8")
        title = "| `title` | text | user | the note's title |"
        self.assertIn(title, text)
        cases = {"| `title` | text | user, app | the note's title; the app puts Untitled when none is given |": True,
                 "| `title` | text | user | the note's title; default `Untitled` |": True,
                 title: False,
                 # a text that says the database has none names no default (Immich 1.105.1's system_metadata.key)
                 "| `title` | text | user | the note's title; NOT NULL with no default, so every add gives it |": False,
                 "| `title` | text | user | the note's title, a column without a default |": False}
        for line, listed in cases.items():
            lines = port.unfilled_columns(S.parse(text.replace(title, line, 1)), port.required_columns(SETUP))
            names = [x.split(":")[0] for x in lines]
            self.assertEqual("notebook.notes.title" in names, listed, line)
            if listed:
                self.assertIn("filled by the app when the user gives none", next(x for x in lines if "title" in x))

    def test_a_trigger_fills_a_column_only_where_it_names_it_after_what_the_app_does(self):
        # wger 2.0 (2026-11-27): "afterwards its repetition_unit_id is 2 ..., the app sets its reps to 1" named the
        # column in its condition, and "the app sets is_active to 0 on the user's other schedules" filled other rows;
        # the check took both columns as filled and the agent's adds that left them out were refused in step 4
        text = NOTEBOOK.read_text(encoding="utf-8")
        last = "- `notes.T3` When a note is deleted, the app stops its timer in notebook.timer."
        self.assertIn(last, text)
        cases = {"When a note is added and afterwards its locked is 1, the app stamps done_at.": True,
                 "When a note is added with locked 1, the app sets locked to 0 on the user's other notes.": True,
                 "When a note is added, the app sets locked to 0.": False,
                 "When a note is added, the app sets done_at to now and locked to 0 when none is given.": False}
        for sentence, listed in cases.items():
            changed = text.replace(last, f"{last}\n- `notes.T4` {sentence}", 1)
            lines = port.unfilled_columns(S.parse(changed), port.required_columns(SETUP))
            self.assertEqual("notebook.notes.locked" in [x.split(":")[0] for x in lines], listed, sentence)

    def test_the_check_counts_them_once_the_format_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "home").mkdir()
            (root / "home" / "setup.sql").write_text(SETUP, encoding="utf-8")
            cfg = config(root, rule_checker={"setup": "setup.sql"})
            (cfg.out / "state_schema").mkdir(parents=True)
            cfg.out_file(".md").write_text(NOTEBOOK.read_text(encoding="utf-8"), encoding="utf-8")
            found, differ, listing = port.checks(cfg)
            self.assertEqual((found, differ), (0, 3))
            self.assertIn("Columns a user's add would leave empty (3)", listing)


class Fix(unittest.TestCase):
    def test_rounds_stop_once_the_checks_pass_and_the_files_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            cfg = config(Path(tmp))
            (cfg.out / "state_schema").mkdir(parents=True)
            good = NOTEBOOK.read_text(encoding="utf-8")
            cfg.out_file(".md").write_text(good.replace("# Notebook state schema — test-2\n", ""), encoding="utf-8")
            seen: list[str] = []

            def session(c, text, timeout):
                seen.append((c.work / "check.txt").read_text(encoding="utf-8"))
                c.out_file(".md").write_text(good, encoding="utf-8")  # the fix
                return {"out": {"subtype": "success", "num_turns": 1, "result": "fixed"}, "seconds": 0.1}

            with mock.patch.object(port, "session", session), mock.patch.object(port, "log", lambda *a: None):
                with cfg.open_run("step1", "fix") as run:
                    port.fix(cfg, rounds=3)
            self.assertEqual(len(seen), 1)
            self.assertIn("The format check (", seen[0])
            self.assertFalse((cfg.work / "check.txt").exists())
            self.assertNotIn("ANSWERS", port.fix_prompt(cfg))
            self.assertIn("./ANSWERS.md", port.fix_prompt(cfg, True))
            self.assertIn("developer decides it again", port.fix_prompt(cfg, True))
            self.assertEqual(cfg.file(".md"), run.file("test-2.md"))
            self.assertEqual(cfg.file(".md").read_text(encoding="utf-8"), good)
            self.assertEqual(runs.latest("notebook", "test-2", "step1"), run.folder)


class Answer(unittest.TestCase):
    def test_the_session_gets_the_answers_and_no_questions_from_step_two(self):
        # Step 2 sends nothing back to step 1 (README.md §단계 2): a sentences file an older step 2 left is not given
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            root = Path(tmp)
            cfg = config(root)
            for step, name, text in (("step1", "test-2.md", NOTEBOOK.read_text(encoding="utf-8")),
                                     ("step1", "test-2.answers.md", "1. Keep it.\n- `notes.S1`: drop it.\n"),
                                     ("step2", "test-2.sentences.md", "- `notes.S1` (round 1): a key or a rule?\n")):
                (root / name).write_text(text, encoding="utf-8")
                runs.add("notebook", "test-2", step, str(root / name), None)
            seen: dict[str, object] = {}

            def session(c, text, timeout):
                seen.update(prompt=text, work=sorted(p.name for p in c.work.iterdir()),
                            answers=(c.work / "ANSWERS.md").read_text(encoding="utf-8"))
                return {"out": {"subtype": "success", "num_turns": 1, "result": "revised"}, "seconds": 0.1}

            with mock.patch.object(port, "session", session), mock.patch.object(port, "log", lambda *a: None):
                with cfg.open_run("step1", "answer") as run:
                    port.answer(cfg, rounds=1)
            self.assertIn("drop it", seen["answers"])
            self.assertNotIn("SENT_BACK.md", seen["work"])
            self.assertNotIn("SENT_BACK", seen["prompt"])
            self.assertNotIn("a key or a rule?", seen["prompt"])
            self.assertFalse((cfg.work / "ANSWERS.md").exists())
            self.assertTrue(run.file("test-2.md").exists())

    def test_only_what_was_added_since_the_last_answer_session_is_new(self):
        applied = "# Answers\n\n## Questions\n\n1. Keep it.\n2. Drop it.\n"
        now = applied + "\n## What step 4's sixth twin run found\n\n- `x.T1`: say it.\n"
        self.assertEqual(port.new_answers(now, applied), "## What step 4's sixth twin run found\n- `x.T1`: say it.\n")
        self.assertEqual(port.new_answers(now.replace("2. Drop it.", "2. Keep that too."), applied),
                         "## Questions\n2. Keep that too.\n## What step 4's sixth twin run found\n- `x.T1`: say it.\n")
        self.assertEqual(port.new_answers(applied, applied), "")
        self.assertEqual(port.new_answers(now, None), now)

    def test_a_second_answer_session_is_told_what_was_added_since_the_first(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            root = Path(tmp)
            cfg = config(root)
            first = "## Questions\n\n1. Keep it.\n"
            for step, name, text in (("step1", "test-2.md", NOTEBOOK.read_text(encoding="utf-8")),
                                     ("step1", "test-2.answers.md", first)):
                (root / name).write_text(text, encoding="utf-8")
                runs.add("notebook", "test-2", step, str(root / name), None)
            seen: list[tuple[str, str]] = []

            def session(c, text, timeout):
                seen.append((text, (c.work / "NEW_ANSWERS.md").read_text(encoding="utf-8")))
                return {"out": {"subtype": "success", "num_turns": 1, "result": "revised"}, "seconds": 0.1}

            with mock.patch.object(port, "session", session), mock.patch.object(port, "log", lambda *a: None):
                with cfg.open_run("step1", "answer") as run:
                    port.answer(cfg, rounds=1)
                self.assertEqual(run.file("test-2.answers.applied.md").read_text(encoding="utf-8"), first)
                (root / "a.md").write_text(first + "\n## What step 4's sixth twin run found\n\n- `notes.T1`: say it.\n",
                                           encoding="utf-8")
                runs.add("notebook", "test-2", "step1", str(root / "a.md"), "test-2.answers.md")
                with cfg.open_run("step1", "answer"):
                    port.answer(cfg, rounds=1)
            self.assertEqual(seen[0][1], first)  # the first session is given every answer
            self.assertEqual(seen[1][1], "## What step 4's sixth twin run found\n- `notes.T1`: say it.\n")
            self.assertIn("./NEW_ANSWERS.md", seen[1][0])
            self.assertFalse((cfg.work / "NEW_ANSWERS.md").exists())

    def test_the_database_is_not_counted_while_the_format_check_fails(self):
        # The comparison needs the parsed schema; a 0 while the format check fails would read as 'matches the
        # database' (Firefly III step 1, 2026-11-24: two rounds said 0, then 29 showed once the format passed).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = NOTEBOOK.read_text(encoding="utf-8")
            columns = {t.name: [c.name for c in t.columns] for t in S.parse(good).tables}
            columns["notes"].append("archived")
            (root / "home").mkdir()
            (root / "home" / "db.json").write_text(json.dumps(columns), encoding="utf-8")
            cfg = config(root, db_columns="db.json")
            (cfg.out / "state_schema").mkdir(parents=True)
            cfg.out_file(".md").write_text(good.replace("# Notebook state schema — test-2\n", ""), encoding="utf-8")
            found, differ, _ = port.checks(cfg)
            self.assertGreater(found, 0)
            self.assertIsNone(differ)
            self.assertEqual(port.counted(differ), "not compared until the format check passes")
            cfg.out_file(".md").write_text(good, encoding="utf-8")
            found, differ, listing = port.checks(cfg)
            self.assertEqual((found, differ), (0, 1))
            self.assertIn("the database has column archived", listing)


class Refutations(unittest.TestCase):
    def test_each_sentence_is_judged_by_the_latest_judgment_of_its_current_text(self):
        from exoapp import basis
        schema = S.parse(NOTEBOOK.read_text(encoding="utf-8"))
        t1, t2, t3, t4 = basis.targets(schema)[:4]

        def j(t, verdict, resolution, sha=None):
            return {"id": t.id, "verdict": verdict, "resolution": resolution, "source_sha256": sha or t.text.sha256,
                    "basis": ["x.py#f"], "reason": f"{t.id} {verdict}"}
        judgments = [j(t1, "refute", "open"), j(t1, "agree", None),  # its basis grew, and the reader then agreed
                     j(t2, "refute", "open"),
                     j(t3, "refute", "dismissed"),
                     j(t4, "refute", "open"), j(t4, "agree", None, sha="an earlier text")]
        self.assertEqual([x["id"] for x in port.open_refutations(schema, judgments)], [t2.id, t4.id])
        self.assertEqual(basis.open_refutations(schema, judgments), {t2.id: [f"{t2.id} refute"],
                                                                     t4.id: [f"{t4.id} refute"]})

    def test_the_developers_answers_go_to_the_session_and_win_over_a_refutation(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            root = Path(tmp)
            cfg = config(root)
            from exoapp import basis
            [s1] = [t for t in basis.targets(S.load(NOTEBOOK)) if t.id == "notes.S1"]
            judgment = {"id": "notes.S1", "where": "a state constraint of notebook.notes", "verdict": "refute",
                        "resolution": "open", "source_sha256": s1.text.sha256, "sentence": "Titles differ.",
                        "basis": ["app/x.php#store"], "reason": "the store accepts a repeated title"}
            for name, text in (("test-2.md", NOTEBOOK.read_text(encoding="utf-8")),
                               ("test-2.answers.md", "1. Titles differ, as the form checks.\n"),
                               ("test-2.basis.jsonl", json.dumps(judgment) + "\n")):
                (root / name).write_text(text, encoding="utf-8")
                runs.add("notebook", "test-2", "step1", str(root / name), None)
            seen: dict[str, str] = {}

            def session(c, text, timeout):
                seen.update(prompt=text, answers=(c.work / "ANSWERS.md").read_text(encoding="utf-8"),
                            sheet=(c.work / "REFUTED.md").read_text(encoding="utf-8"))
                return {"out": {"subtype": "success", "num_turns": 1, "result": "replied"}, "seconds": 0.1}

            with mock.patch.object(port, "session", session), mock.patch.object(port, "log", lambda *a: None):
                with cfg.open_run("step1", "refuted"):
                    port.refuted(cfg, rounds=1)
            self.assertIn("./ANSWERS.md", seen["prompt"])
            self.assertIn("developer decides it again", seen["prompt"])
            self.assertIn("as the form checks", seen["answers"])
            self.assertIn("accepts a repeated title", seen["sheet"])
            self.assertFalse((cfg.work / "ANSWERS.md").exists())
        self.assertNotIn("ANSWERS", port.refuted_prompt(port.Config.load(FIREFLY), 3))

    def test_resolve_records_the_developers_settlement_of_the_current_text(self):
        from exoapp import basis
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            root = Path(tmp)
            cfg = config(root)
            text = NOTEBOOK.read_text(encoding="utf-8")
            target = basis.targets(S.parse(text))[0]
            judgment = {"id": target.id, "where": target.where, "verdict": "refute", "resolution": "open",
                        "source_sha256": target.text.sha256, "sentence": target.text.clean, "basis": target.text.basis,
                        "reason": "the code does otherwise", "note": ""}
            for name, body in (("test-2.md", text), ("test-2.basis.jsonl", json.dumps(judgment) + "\n")):
                (root / name).write_text(body, encoding="utf-8")
                runs.add("notebook", "test-2", "step1", str(root / name), None)
            with cfg.open_run("step1", "resolve"):
                with self.assertRaises(SystemExit):  # not a sentence with an open refutation
                    port.resolve(cfg, ["notes.nothing"], "dismissed", "answers 1")
                port.resolve(cfg, [target.id], "dismissed", "6.7.9.answers.md: the writer is right")
            [saved] = basis.load(cfg.file(".basis.jsonl"))
            self.assertEqual((saved["resolution"], saved["note"]), ("dismissed", "6.7.9.answers.md: the writer is right"))
            self.assertEqual(port.open_refutations(S.parse(text), [saved]), [])

    def test_a_reply_settles_only_when_it_rests_on_the_cited_code(self):
        j = {"basis": ["app/x.php#store"]}
        self.assertTrue(port.settled_by_reply(j, "the reader misreads `app/x.php#store`"))
        self.assertFalse(port.settled_by_reply(j, "see `app/y.php#update` instead"))
        self.assertFalse(port.settled_by_reply(j, None))


if __name__ == "__main__":
    unittest.main()
