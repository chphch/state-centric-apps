"""Tests of the run folders (../runs.py), in a temporary ROOT: a run starts from a copy of its step's latest run and
becomes latest when it ends, even when it fails; a run's own record is not carried into the next run; two runs of
one step cannot overlap; another step's files are read from that step's latest run; a hand-written file goes in as a
run of its own; a run records the version of each plan document, from git in a checkout and from PLAN.json in a
deployed copy. Standard library only (and git):

    python3 -m unittest discover -s experiments/shared/app_builder/tests -p 'test_runs.py' -v
"""
from __future__ import annotations

import io
import json
import subprocess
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

APP, VERSION = "notebook", "test-2"


class Runs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "store"
        self.patch = mock.patch.object(runs, "ROOT", self.root)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def open(self, step: str = "step1", command: str = "write") -> runs.Run:
        return runs.Run.open(APP, VERSION, step, command, argv=["test"])

    def test_a_run_starts_from_the_latest_and_becomes_latest(self):
        with self.open() as first:
            first.file("test-2.md").write_text("one", encoding="utf-8")
        self.assertEqual(runs.latest(APP, VERSION, "step1"), first.folder)
        with self.open(command="fix") as second:
            self.assertEqual(second.file("test-2.md").read_text(encoding="utf-8"), "one")
            second.file("test-2.md").write_text("two", encoding="utf-8")
        self.assertEqual(runs.latest(APP, VERSION, "step1"), second.folder)
        self.assertEqual(first.file("test-2.md").read_text(encoding="utf-8"), "one")  # never written again
        info = json.loads(second.file("run.json").read_text(encoding="utf-8"))
        self.assertEqual((info["command"], info["from"], info["status"]), ("fix", first.folder.name, "ok"))

    def test_a_runs_own_record_is_not_carried_into_the_next(self):
        with self.open() as first:
            first.file("calls.jsonl").write_text("{}\n", encoding="utf-8")
            first.file("test-2.prompts.jsonl").write_text("{}\n", encoding="utf-8")
            first.file("basis.prompts.jsonl").write_text("{}\n", encoding="utf-8")
            first.file("step1-write.log").write_text("an imported console log\n", encoding="utf-8")
            first.file("test-2.md").write_text("kept", encoding="utf-8")
            print("a line for run.log")
        self.assertIn("a line for run.log", first.file("run.log").read_text(encoding="utf-8"))
        with self.open(command="fix") as second:
            for name in ("calls.jsonl", "test-2.prompts.jsonl", "basis.prompts.jsonl", "step1-write.log"):
                self.assertFalse(second.file(name).exists(), name)
            self.assertTrue(second.file("test-2.md").exists())
            self.assertNotIn("a line for run.log", second.file("run.log").read_text(encoding="utf-8"))

    def test_a_failed_run_still_becomes_latest_and_says_how_it_ended(self):
        with self.assertRaises(RuntimeError), self.open() as run:
            raise RuntimeError("the database went away")
        self.assertEqual(runs.latest(APP, VERSION, "step1"), run.folder)
        info = json.loads(run.file("run.json").read_text(encoding="utf-8"))
        self.assertEqual(info["status"], "failed: RuntimeError: the database went away")
        with self.assertRaises(SystemExit), self.open() as run:
            raise SystemExit("no answers")
        self.assertEqual(json.loads(run.file("run.json").read_text(encoding="utf-8"))["status"], "exit: no answers")

    def test_two_runs_of_one_step_cannot_overlap_but_two_steps_can(self):
        with self.open():
            with self.assertRaises(SystemExit) as cm:
                self.open(command="fix")
            self.assertIn("another run of step1", str(cm.exception))
            with self.open("step2", "translate") as other:
                self.assertTrue(other.folder.is_dir())
        with self.open(command="fix"):  # the lock went with the first run
            pass

    def test_a_run_records_the_other_steps_latest_runs(self):
        with self.open() as one:
            pass
        with self.open("step2", "translate") as two:
            pass
        info = json.loads(two.file("run.json").read_text(encoding="utf-8"))
        self.assertEqual(info["inputs"], {"step1": one.folder.name, "step3": None, "step4": None})

    def test_config_reads_another_steps_file_from_its_latest_run(self):
        home = Path(self.tmp.name) / "home"
        home.mkdir()
        raw = {"name": APP, "title": "Notebook", "what": "a note-taking app", "prefix": APP, "source": "src",
               "release": "v1", "commit": "abc", "version": VERSION, "work": str(Path(self.tmp.name) / "work")}
        (home / "app.json").write_text(json.dumps(raw), encoding="utf-8")
        with self.open() as one:
            one.file("test-2.md").write_text("schema", encoding="utf-8")
        cfg = port.Config.load(home / "app.json")
        with cfg.open_run("step2", "translate") as two:
            self.assertEqual(cfg.file(".md"), one.folder.parent / "latest" / "test-2.md")
            self.assertEqual(cfg.file(".md").read_text(encoding="utf-8"), "schema")
            self.assertEqual(cfg.file(".compiled.json").parent, two.folder)
            self.assertEqual(cfg.calls, two.file("calls.jsonl"))
        with self.assertRaises(KeyError):
            cfg.file(".nothing")

    def test_add_puts_a_hand_written_file_in_a_run_of_its_own(self):
        with self.open() as one:
            one.file("test-2.md").write_text("schema", encoding="utf-8")
        with mock.patch.object(sys, "stdin", io.StringIO("1. Yes.\n")):
            target = runs.add(APP, VERSION, "step1", "-", "test-2.answers.md")
        newest = runs.latest(APP, VERSION, "step1")
        self.assertEqual(target, newest / "test-2.answers.md")
        self.assertEqual(target.read_text(encoding="utf-8"), "1. Yes.\n")
        self.assertEqual((newest / "test-2.md").read_text(encoding="utf-8"), "schema")
        self.assertTrue(newest.name.endswith("-add"))


class Plan(unittest.TestCase):
    """A run's plan, in a throwaway repo that holds the plan documents."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        for path in runs.PLAN_DOCS:
            (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / path).write_text(f"{path}\n", encoding="utf-8")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "plan")
        self.first = self.git("rev-parse", "HEAD").strip()
        self.patches = [mock.patch.object(runs, "REPO", self.repo),
                        mock.patch.object(runs, "ROOT", Path(self.tmp.name) / "store")]
        for m in self.patches:
            m.start()

    def tearDown(self):
        for m in self.patches:
            m.stop()
        self.tmp.cleanup()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True,
                              check=True).stdout

    def test_a_run_records_each_plan_document_at_its_last_commit(self):
        with runs.Run.open(APP, VERSION, "step1", "write", argv=["test"]) as run:
            pass
        plan = json.loads((run.folder / "run.json").read_text(encoding="utf-8"))["plan"]
        self.assertEqual([d["path"] for d in plan["docs"]], list(runs.PLAN_DOCS))
        self.assertEqual({d["last_changed"] for d in plan["docs"]}, {self.first})
        self.assertEqual(plan["version"], self.first)
        self.assertFalse(plan["uncommitted"])
        self.assertEqual(runs.plan_label(plan), f"plan {self.first[:8]}")

    def test_a_changed_document_moves_the_label_and_an_uncommitted_one_is_marked(self):
        doc = self.repo / runs.PLAN_DOCS[1]
        doc.write_text("changed\n", encoding="utf-8")
        before = runs.plan()
        self.assertEqual(runs.plan_label(before), f"plan {self.first[:8]}+")
        self.assertTrue(before["docs"][1]["uncommitted"])
        self.assertFalse(before["docs"][0]["uncommitted"])
        self.assertNotEqual(before["docs"][1]["sha256"], runs.plan_at("HEAD")["docs"][1]["sha256"])  # what is read
        # a second commit in the same second as the first: the version comes from git, not from the dates
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-am", "plan 2")
        second = self.git("rev-parse", "HEAD").strip()
        (self.repo / "other.txt").write_text("not a plan document\n", encoding="utf-8")
        self.git("add", "other.txt")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "code only")
        after = runs.plan()
        self.assertEqual(after["docs"][1]["last_changed"], second)
        self.assertEqual(after["docs"][0]["last_changed"], self.first)
        self.assertEqual(runs.plan_label(after), f"plan {second[:8]}")  # a commit that changes no plan document

    def test_a_deployed_copy_reads_plan_json_and_an_older_copy_has_none(self):
        recorded = runs.plan_at("HEAD")
        copy = Path(self.tmp.name) / "copy"
        copy.mkdir()
        with mock.patch.object(runs, "REPO", copy):
            self.assertIsNone(runs.plan())
            self.assertEqual(runs.plan_label(runs.plan()), "plan ?")
            (copy / runs.PLAN_FILE).write_text(json.dumps(recorded), encoding="utf-8")
            self.assertEqual(runs.plan(), recorded)


if __name__ == "__main__":
    unittest.main()
