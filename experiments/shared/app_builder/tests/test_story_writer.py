"""Tests of step 1 for an app built from user stories (../story_writer.py), offline: the stories file, the extension
and its base, the writer's prompt, the checks, and a run of write, fix, develop and answer with sessions stood in for
(no model is called). Run with python3 -m unittest discover -s experiments/shared/app_builder/tests -p
'test_story_writer.py'."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1]))
import runs  # noqa: E402
import story_writer as SW  # noqa: E402
from exoapp import schema as S  # noqa: E402

FIX = HERE.parents[1] / "exoapp" / "tests" / "fixtures" / "pg"
STORIES = """# stories
- s1: As a lifter, I want to record how hard each set felt on a 1–10 scale, so that I know when to add weight.
- s2: As a lifter, I want to see my heaviest ticked set for each barbell exercise, so that I know my records.
"""


class Tmp(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._root = runs.ROOT
        runs.ROOT = self.tmp / "archive"
        (self.tmp / "app").mkdir()
        (self.tmp / "app" / "stories.md").write_text(STORIES, encoding="utf-8")

    def tearDown(self):
        runs.ROOT = self._root
        self._tmp.cleanup()

    def app_json(self, **over) -> Path:
        raw = {"name": "heart_ext", "title": "Heart test", "what": "a workout log", "prefix": "heart",
               "version": "pg-1+t", "work": str(self.tmp / "work"), "stories": "stories.md",
               "base": {"spec": str(FIX / "heart.md"), "rules": str(FIX / "heart.compiled.json")}}
        raw.update(over)
        path = self.tmp / "app" / "app.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        return path


class Stories(Tmp):
    def test_markdown_and_json(self):
        got = SW.load_stories(self.tmp / "app" / "stories.md")
        self.assertEqual([s.id for s in got], ["s1", "s2"])
        self.assertTrue(got[0].text.startswith("As a lifter"))
        js = self.tmp / "app" / "stories.json"
        js.write_text(json.dumps([{"id": "a", "story": "As a user, I want x, so that y."}]), encoding="utf-8")
        self.assertEqual(SW.load_stories(js)[0].text, "As a user, I want x, so that y.")

    def test_duplicate_ids_refused(self):
        bad = self.tmp / "app" / "bad.md"
        bad.write_text("- s1: one\n- s1: two\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            SW.load_stories(bad)


class Extension(Tmp):
    def test_file_base_and_name(self):
        ext = SW.Extension(self.app_json())
        self.assertEqual(ext.base.kind, "file")
        self.assertEqual(ext.base.version, "heart")
        with self.assertRaises(SystemExit):
            SW.Extension(self.app_json(name="heart-ext"))  # deploy.py names a database and a package after it

    def test_empty_base(self):
        ext = SW.Extension(self.app_json(base=None))
        self.assertEqual(ext.base.kind, "empty")
        self.assertIn("no state spec exists yet", SW.prompt(ext))

    def test_prompt_quotes_step_1_and_names_the_files(self):
        text = SW.prompt(SW.Extension(self.app_json()))
        self.assertIn("State spec writer", text)
        self.assertNotIn("## 옮기기", text)  # no code to read: the port's differences are not quoted
        for name in ("pg-1+t.list.md", "pg-1+t.md", "pg-1+t.questions.md", "pg-1+t.changes.md"):
            self.assertIn(name, text)
        self.assertIn("./base/heart.md", text)


class Korean(Tmp):
    """An app whose developers read Korean (app.json "language": "ko"): its sessions write in Korean and get the
    guide's section on it; every other app's prompts and guide are as they were."""

    def test_prompts(self):
        ko, en = SW.Extension(self.app_json(language="ko")), SW.Extension(self.app_json())
        self.assertEqual(ko.cfg.language, "ko")
        self.assertEqual(en.cfg.language, "en")
        for make in (SW.prompt, SW.fix_prompt, SW.answer_prompt, SW.develop_prompt):
            self.assertIn("Write in Korean", make(ko))
            self.assertNotIn("Write in Korean", make(en))
        self.assertIn("in Korean (below)", SW.prompt(ko))
        self.assertIn("in English like the guide's examples", SW.prompt(en))
        self.assertIn(SW.KO_ANSWERED, SW.answer_prompt(ko))
        self.assertIn("Answered: see ANSWERS.md.", SW.answer_prompt(en))
        with self.assertRaises(SystemExit):
            SW.Extension(self.app_json(language="fr"))

    def test_guide(self):
        en, ko = SW.port.guide_text(), SW.port.guide_text("ko")
        self.assertNotIn(SW.port.KOREAN_SECTION, en)
        self.assertIn(SW.port.KOREAN_SECTION, ko)
        self.assertTrue(ko.startswith(en.rstrip("\n")))
        SW.prepare(SW.Extension(self.app_json(language="ko")))
        self.assertIn(SW.port.KOREAN_SECTION, (self.tmp / "work" / "GUIDE.md").read_text(encoding="utf-8"))


class Checks(Tmp):
    def test_base_differences_allow_added_columns_and_tables(self):
        schema = S.load(FIX / "heart.md")
        cols = {"sets": ["id", "exercise_id", "weight", "reps", "completed", "completed_at", "legacy"],
                "audit": ["id"], "exercises": ["id", "user_id", "name", "kind"]}
        lines = SW.base_differences(schema, cols)
        self.assertTrue(any("column legacy" in x for x in lines))
        self.assertTrue(any(x.startswith("audit:") for x in lines))
        self.assertFalse(any("workouts" in x for x in lines))  # a table the spec adds is not a difference

    def test_story_gaps(self):
        stories = SW.load_stories(self.tmp / "app" / "stories.md")
        self.assertEqual(SW.story_gaps(stories, "## s1\n…"), ["story s2 is not in the list file"])
        self.assertEqual(SW.story_gaps(stories, "s1 and s2"), [])
        self.assertEqual(len(SW.story_gaps(stories, "s10 s21")), 2)  # whole ids only

    def test_prepare_retitles_the_base(self):
        ext = SW.Extension(self.app_json())
        SW.prepare(ext)
        head = ext.out_file(".md").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(head, "# Heart test state schema — pg-1+t")
        self.assertTrue((ext.work / "base" / "heart.md").exists())
        self.assertIn("s2:", (ext.work / "STORIES.md").read_text(encoding="utf-8"))
        found, other, listing = SW.checks(ext)
        self.assertEqual(found, 0)
        self.assertEqual(other, 2)  # no list yet: both stories are missing from it
        self.assertIn("story s1 is not in the list file", listing)


class Sessions(Tmp):
    """write, fix, develop and answer through stand-in sessions that write what a session would."""

    def fake_session(self, ext, text, timeout, system=SW.SYSTEM):
        out = ext.work / "out" / "state_schema"
        v = ext.cfg.version
        if "Write these files" in text:
            spec = (out / f"{v}.md").read_text(encoding="utf-8").replace(
                "| `completed_at` |", "| `rpe` | integer | user | how hard the set felt, 1 to 10; NULL until given |\n"
                "| `completed_at` |")
            (out / f"{v}.md").write_text(spec, encoding="utf-8")
            (out / f"{v}.list.md").write_text("- s1: heart.sets.rpe (new)\n- s2: heart.sets, heart.exercises\n",
                                              encoding="utf-8")
            (out / f"{v}.questions.md").write_text("1. Is rpe whole numbers? Chose: yes. (s1)\n", encoding="utf-8")
            (out / f"{v}.changes.md").write_text("- added column heart.sets.rpe (s1)\n", encoding="utf-8")
        elif system == SW.DEVELOPER_SYSTEM and "FINDINGS.md" in text:
            found = (ext.work / "FINDINGS.md").read_text(encoding="utf-8")
            run = found.splitlines()[0].split("its run ")[1].rstrip(")")
            self.assertIn("s1.c2 (story s1)", found)
            self.assertNotIn("s2.c2", found)  # the agent's own failure does not go back to step 1
            old = (ext.work / "ANSWERS.md").read_text(encoding="utf-8")
            (out / f"{v}.answers.md").write_text(
                old + f"\n## Step 4 findings ({run})\n- s1.c2 (story s1): state spec: a set keeps when it was "
                "ticked, so sets of two days can be told apart.\n- s2.c1 (story s2): criterion: the story asks for "
                "no week; drop it.\n", encoding="utf-8")
        elif system == SW.DEVELOPER_SYSTEM:
            (out / f"{v}.answers.md").write_text("## Answers\n1. Yes, whole numbers.\n\n## Review\nnone.\n",
                                                 encoding="utf-8")
        elif "NEW_ANSWERS.md" in text:
            added = (ext.work / "NEW_ANSWERS.md").read_text(encoding="utf-8")
            if "Step 4 findings" in added:
                self.assertNotIn("whole numbers", added)  # only what is new since the last answer session
            else:
                self.assertIn("whole numbers", added)
        self.texts.append(text)
        return {"out": {"subtype": "success", "result": "done", "total_cost_usd": 0.0, "num_turns": 1}, "seconds": 0}

    def test_write_fix_develop_answer(self):
        self.texts = []
        ext = SW.Extension(self.app_json())
        with mock.patch.object(SW, "session", self.fake_session), \
                mock.patch.object(SW.llm, "provenance", lambda: {"commit": "test"}):
            SW.prepare(ext)
            with ext.cfg.open_run("step1", "write"):
                SW.write(ext, force=False)
                SW.fix(ext, rounds=1)
            run = runs.latest("heart_ext", "pg-1+t", "step1")
            spec = S.load(run / "pg-1+t.md")
            self.assertIsNotNone(spec.table("sets").column("rpe"))
            self.assertTrue((run / "pg-1+t.stories.md").exists())
            self.assertEqual(json.loads((run / "pg-1+t.base.json").read_text())["kind"], "file")
            self.assertEqual(SW.checks(ext)[:2], (0, 0))
            with ext.cfg.open_run("step1", "develop"):
                SW.develop(ext)
            with ext.cfg.open_run("step1", "answer"):
                SW.answer(ext, rounds=1)
            run = runs.latest("heart_ext", "pg-1+t", "step1")
            self.assertTrue((run / "pg-1+t.answers.md").exists())
            self.assertTrue((run / "pg-1+t.answers.applied.md").exists())
            calls = [json.loads(x) for x in (run / "calls.jsonl").read_text().splitlines()]
            self.assertEqual([c["step"] for c in calls], ["answer"])  # each run keeps its own calls

    def test_findings_go_to_the_developer_and_back(self):
        self.texts = []
        ext = SW.Extension(self.app_json())
        with mock.patch.object(SW, "session", self.fake_session), \
                mock.patch.object(SW.llm, "provenance", lambda: {"commit": "test"}):
            SW.prepare(ext)
            with ext.cfg.open_run("step1", "write"):
                SW.write(ext, force=False)
                SW.develop(ext)
                SW.answer(ext, rounds=1)
            crit = [{"id": "s1.c2", "story": "s1", "given": "Alice ticked sets on two days.",
                     "when": "Rate my Monday set 8.", "then": {"kind": "check", "question": "q", "before": None,
                                                               "after": 8}},
                    {"id": "s2.c1", "story": "s2", "given": "g", "when": "w", "then": {"kind": "answer", "value": 1}},
                    {"id": "s2.c2", "story": "s2", "given": "g", "when": "w", "then": {"kind": "answer", "value": 2}}]
            triage = [{"id": "s1.c2", "story": "s1", "cause": "sentence", "rules": ["sets.T1"],
                       "why": "heart.sets keeps no day for a set"},
                      {"id": "s2.c1", "story": "s2", "cause": "sentence", "rules": [], "why": "no week is kept"},
                      {"id": "s2.c2", "story": "s2", "cause": "agent", "rules": [], "why": "the agent stopped"}]
            with ext.cfg.open_run("step4", "all") as four:
                four.file("pg-1+t.criteria.jsonl").write_text("".join(json.dumps(c) + "\n" for c in crit))
                four.file("pg-1+t.story_triage.jsonl").write_text("".join(json.dumps(t) + "\n" for t in triage))
            n = len(self.texts)
            with ext.cfg.open_run("step1", "findings"):
                kept = SW.findings(ext, rounds=1)
            self.assertEqual(kept["step4_run"], runs.latest("heart_ext", "pg-1+t", "step4").name)
            self.assertEqual({i["id"]: i["to"] for i in kept["items"]},
                             {"s1.c2": "state spec", "s2.c1": "criterion"})
            self.assertEqual(len(self.texts), n + 2)  # the developer, then the answer session (fix found nothing)
            run = runs.latest("heart_ext", "pg-1+t", "step1")
            answers = (run / "pg-1+t.answers.md").read_text(encoding="utf-8")
            self.assertIn("whole numbers", answers)  # the earlier answers are kept
            self.assertTrue((run / "pg-1+t.findings.json").exists())
            with ext.cfg.open_run("step1", "findings"):
                again = SW.findings(ext, rounds=1)  # the answers already hold that step-4 run's findings
            self.assertEqual(again["items"], [])
            self.assertEqual(len(self.texts), n + 2)

    def test_findings_verdicts(self):
        got = SW.findings_verdicts("## Step 4 findings (x)\n- `a.c1` (story a): state spec: keep the day.\n"
                                   "- b.c2 (story b): criterion: drop it.\n- c.c3: nothing\n")
        self.assertEqual(got, {"a.c1": "state spec", "b.c2": "criterion"})

    def test_seed_copies_the_base_rules(self):
        ext = SW.Extension(self.app_json())
        with mock.patch.object(SW.llm, "provenance", lambda: {"commit": "test"}):
            SW.seed(ext)
        two = runs.latest("heart_ext", "pg-1+t", "step2")
        self.assertTrue((two / "pg-1+t.compiled.json").exists())


if __name__ == "__main__":
    unittest.main()
