"""Tests of scripts/story_prereg.py's per-app pre-registration: an app's manifest holds the shared groups and its own
files, is written and checked while the other apps have nothing yet, notices every kind of difference, and the full
manifest still wants all apps. Synthetic output folders and a manifest folder in a temp dir; the repo files are the
real ones (read only). No model, no Docker.

    python3 -I -m unittest discover -s experiments/story_success/tests -p 'test_prereg.py' -v   (from the repo root)
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "scripts"), str(HERE.parent / "shared" / "eval")]
import story_prereg as sp  # noqa: E402


def put(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_app(out: Path, app: str) -> None:
    for rel in ("facts/table.json", "facts/excluded.jsonl", "requests/request_set.jsonl", "requests/left_out.jsonl",
                "requests/excluded.jsonl", "standin/values.json"):
        put(out / app / rel, f"{app} {rel}")
    for c in sp.CONDS:
        put(out / app / c / "checks.jsonl", f"{app} {c} checks")
        put(out / app / c / "outside_expected.jsonl", f"{app} {c} outside")
        put(out / app / c / "start" / "start.json", f"{app} {c} start")
        put(out / app / c / "frozen" / "app_columns.json", "{}")
        put(out / app / c / "frozen" / "manifest.json", json.dumps({"condition": c}))


class PerApp(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "out"
        self.saved = sp.MANIFEST
        sp.MANIFEST = Path(self.tmp.name) / "prereg.json"
        self.addCleanup(setattr, sp, "MANIFEST", self.saved)
        self.dirty = sp.dirty_repo_files
        sp.dirty_repo_files = lambda groups: []  # the repo files are the real ones, maybe uncommitted in a test run
        self.addCleanup(setattr, sp, "dirty_repo_files", self.dirty)
        make_app(self.out, "wger")

    def test_an_amendment_covers_exactly_its_hash_and_needs_its_results_line(self) -> None:
        results = Path(self.tmp.name) / "results.md"
        saved = sp.RESULTS
        sp.RESULTS = results
        self.addCleanup(setattr, sp, "RESULTS", saved)
        self.assertEqual(sp.write(False, self.out, "wger"), 0)
        self.assertEqual(sp.amend_path("wger").name, "prereg.wger.amend.json")
        f, group = "wger/c2/checks.jsonl", "check_selects"
        put(self.out / "wger" / "c2" / "checks.jsonl", "changed")
        self.assertEqual(sp.amend(self.out, "wger", ["wger/c1/checks.jsonl"], "r", "T", "2026-11-28"), 1)  # unchanged
        self.assertEqual(sp.amend(self.out, "wger", [f], "one run per request", "T", "2026-11-28"), 0)
        entry = json.loads(sp.amend_path("wger").read_text())["amendments"][0]
        self.assertEqual((entry["file"], entry["group"], entry["sha256"]),
                         (f, group, sp.sha(self.out / "wger" / "c2" / "checks.jsonl")))
        bad = sp.problems(self.out, False, ("wger",))
        self.assertTrue(any("results.md has no line **T**" in b for b in bad))  # the line is not written yet
        self.assertTrue(any("differs" in b for b in bad))
        results.write_text("- **T** (2026-11-28): what changed and why\n")
        self.assertEqual(sp.problems(self.out, False, ("wger",)), [])
        sp.check_before_measured_phase(self.out, ["wger"])
        put(self.out / "wger" / "c2" / "checks.jsonl", "changed again")  # a change after the amendment
        self.assertTrue(any("and from its amendments" in b for b in sp.problems(self.out, False, ("wger",))))
        put(self.out / "wger" / "c2" / "checks.jsonl", "changed")
        put(self.out / "wger" / "c3" / "checks.jsonl", "unrecorded")  # another file, no amendment
        bad = sp.problems(self.out, False, ("wger",))
        self.assertEqual([b for b in bad if "differs" in b],
                         ["wger: check_selects: wger/c3/checks.jsonl differs from its registered hash"])
        doc = json.loads(sp.amend_path("wger").read_text())
        del doc["amendments"][0]["reason"]
        sp.amend_path("wger").write_text(json.dumps(doc))
        self.assertTrue(any("no reason" in b for b in sp.problems(self.out, False, ("wger",))))

    def test_wgers_committed_amendments_are_well_formed(self) -> None:
        path = self.saved.with_name("prereg.wger.amend.json")
        manifest = json.loads(self.saved.with_name("prereg.wger.json").read_text())
        results = (HERE / "results.md").read_text()
        for e in json.loads(path.read_text())["amendments"]:
            self.assertEqual([k for k in sp.AMEND_FIELDS if not e.get(k)], [])
            self.assertIn(e["file"], manifest["groups"][e["group"]]["files"])
            self.assertIn(f"**{e['results_line']}**", results)
            if e["group"] != "grading_and_aggregation_code" or not (HERE.parent / e["file"]).exists():
                continue
            self.assertNotEqual(e["sha256"], manifest["groups"][e["group"]]["files"][e["file"]])

    def test_manifest_path_is_per_app(self) -> None:
        self.assertEqual(sp.manifest_path("wger").name, "prereg.wger.json")
        self.assertEqual(sp.manifest_path(None), sp.MANIFEST)

    def test_app_groups_are_complete_for_one_app_while_the_others_are_pending(self) -> None:
        one = sp.collect(self.out, ("wger",))
        self.assertEqual([n for n, g in one.items() if "pending" in g], [])
        self.assertTrue(any("wger/c3/checks.jsonl" in f for f in one["check_selects"]["files"]))
        self.assertFalse(any("immich" in f or "listenbrainz" in f for g in one.values() for f in g["files"]))
        everyone = sp.collect(self.out)
        self.assertIn("nothing yet for immich", everyone["facts_tables"]["pending"])
        self.assertIn("immich/c1", everyone["check_selects"]["pending"])

    def test_write_and_check_one_app_and_a_change_is_seen(self) -> None:
        self.assertEqual(sp.write(False, self.out, "wger"), 0)
        manifest = json.loads(sp.manifest_path("wger").read_text())
        self.assertEqual(manifest["app"], "wger")
        self.assertEqual(sp.problems(self.out, False, ("wger",)), [])
        sp.check_before_measured_phase(self.out, ["wger"])  # does not raise while immich and listenbrainz are empty
        put(self.out / "wger" / "c2" / "checks.jsonl", "changed")
        self.assertTrue(any("differs" in b for b in sp.problems(self.out, False, ("wger",))))
        with self.assertRaises(sp.PreregError):
            sp.check_before_measured_phase(self.out, ["wger"])

    def test_added_and_removed_files_and_the_other_apps_are_seen_or_ignored(self) -> None:
        sp.write(False, self.out, "wger")
        put(self.out / "wger" / "standin" / "late.json")
        self.assertTrue(any("added after" in b for b in sp.problems(self.out, False, ("wger",))))
        (self.out / "wger" / "standin" / "late.json").unlink()
        (self.out / "wger" / "c1" / "start" / "start.json").unlink()
        self.assertTrue(any("is gone" in b for b in sp.problems(self.out, False, ("wger",))))
        put(self.out / "wger" / "c1" / "start" / "start.json", "wger c1 start")
        make_app(self.out, "immich")  # another app's files appear: wger's manifest does not care
        self.assertEqual(sp.problems(self.out, False, ("wger",)), [])

    def test_an_unregistered_app_and_a_full_manifest_with_pending_apps_refuse(self) -> None:
        sp.write(False, self.out, "wger")
        self.assertTrue(any("does not exist" in b for b in sp.problems(self.out, False, ("wger", "immich"))))
        self.assertEqual(sp.write(False, self.out, None), 1)  # the full manifest needs every app
        self.assertEqual(sp.write(True, self.out, None), 0)
        self.assertTrue(any("pending in the manifest" in b for b in sp.problems(self.out, False, None)))

    def test_files_a_conditions_manifest_names_are_hashed(self) -> None:
        three = Path(self.tmp.name) / "three"
        for name in ("schema.md", "rules.compiled.json", "agent_description.md", "run.log"):
            put(three / name, name)
        put(self.out / "wger" / "c2" / "frozen" / "manifest.json", json.dumps({
            "condition": "c2", "app_json": "experiments/shared/app_builder/apps/wger/2.0/app.json",
            "three": str(three)}))
        files = sp.collect(self.out, ("wger",))["frozen_apps_and_start_templates"]["files"]
        self.assertIn(f"abs:{three / 'schema.md'}", files)
        self.assertIn(f"abs:{three / 'rules.compiled.json'}", files)
        self.assertNotIn(f"abs:{three / 'run.log'}", files)  # a log is not part of the frozen app
        self.assertIn("repo:experiments/shared/app_builder/apps/wger/2.0/app.json", files)
        sp.write(False, self.out, "wger")
        put(three / "schema.md", "edited")
        self.assertTrue(any("schema.md differs" in b for b in sp.problems(self.out, False, ("wger",))))


if __name__ == "__main__":
    unittest.main()
