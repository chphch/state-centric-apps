"""Bounds must use the bars' population and must never disguise unresolved cases as successes."""
import copy
import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "experiments/story_success/scripts"))
import figure_bound

spec = importlib.util.spec_from_file_location("plot", ROOT / "scripts/figures/fig_eval_stories.py")
plot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plot)


class Bounds(unittest.TestCase):
    def fixture(self):
        keys = ("api", "same", "random")
        figure = {"analysis": "filtered", "date": "day", "source_sha256": {
            "analysis.json": "plan", "example/requests/request_set.jsonl": "requests"},
            "figure2_reference_source": {}, "apps": [{"key": "example", "name": "Example", "n": 3,
                "completed": dict.fromkeys(keys, 1), "success": dict.fromkeys(keys, 1/3), "measured": True,
                "figure2_reference": {"stories": 100, "count": dict.fromkeys(keys, 1)}}]}
        own = {"feasible": {"a": "run", "excluded": "phase 2"}, "infeasible": {"b": "no_place"},
               "undecided": {"c": "disputed"}, "pending": []}
        judgments = {"date": "day", "apps": {"example": {c: copy.deepcopy(own) for c in figure_bound.KEY}}}
        population = {"analysis": "filtered", "plan_sha256": "plan", "apps": {"example": {
            "requests_sha256": "requests", "selected": {s: s for s in ("a", "b", "c", "excluded")},
            "kept": ["a", "b", "c"]}}}
        return figure, judgments, population

    def test_projection_preserves_bars_and_separates_unknown_from_confirmed(self):
        figure, judgments, population = self.fixture()
        result = figure_bound.build(figure, judgments, population)
        own = result["apps"][0]
        self.assertEqual(own["success"], figure["apps"][0]["success"])
        self.assertEqual(own["bound"]["api"], 2)
        self.assertEqual(own["bound_confirmed"]["api"], 1)
        self.assertEqual(own["bound_undecided"]["api"], 1)
        result["bound_source"] = {"kind": "request_trajectory"}
        text = plot.render(result)
        self.assertNotIn("Estimated support range", text)
        self.assertNotIn("densely dotted", text)
        self.assertNotIn("Fig. 2 support estimate", text)

    def test_refuses_pending_overlapping_populations_and_stale_bars(self):
        for kind in ("pending", "overlap", "bars", "requests"):
            with self.subTest(kind=kind):
                figure, judgments, population = self.fixture()
                own = judgments["apps"]["example"]["c1"]
                if kind == "pending":
                    own["pending"] = ["c"]
                    own["undecided"] = {}
                elif kind == "overlap":
                    own["infeasible"]["a"] = "wrong"
                elif kind == "bars":
                    figure["apps"][0]["completed"]["api"] = 0
                else:
                    population["apps"]["example"]["requests_sha256"] = "different"
                with self.assertRaises(ValueError):
                    figure_bound.build(figure, judgments, population)

    def test_shared_population_requires_the_exact_reviewed_story_to_request_mapping(self):
        figure, judgments, population = self.fixture()
        figure["shared_population"] = {}
        with self.assertRaisesRegex(ValueError, "shared story-to-request mapping"):
            figure_bound.build(figure, judgments, population)
        population["apps"]["example"]["selected"] = {"ra": "a", "rb": "b", "rc": "c", "rx": "excluded"}
        figure["apps"][0]["shared_stories"] = {"a": "ra", "b": "rb", "c": "rc"}
        figure_bound.build(figure, judgments, population)
        figure["apps"][0]["shared_stories"].update(a="rb", b="ra")
        with self.assertRaisesRegex(ValueError, "shared story-to-request mapping"):
            figure_bound.build(figure, judgments, population)

    def resolution(self):
        result = {"cases": [{"app": "example", "cond": cond, "cid": "c", "sid": "c",
            "verdict": "feasible", "reason": "A grounded witness was independently verified.",
            "basis": "recorded_witness", "evidence": ["actual task and tool output"],
            "decision": {"verdict": "feasible", "reason": "Verified witness", "source_sha256": "first"},
            "check": {"verdict": "feasible", "reason": "Independently verified", "source_sha256": "second"}}
            for cond in figure_bound.KEY]}
        result["review_records"] = {}
        for source in ("decision", "check"):
            record = {"source": source, "session_id": source, "content": {"app": "example", "cases": [
                {"cond": cond, "cid": "c", "recommendation": "feasible"} for cond in figure_bound.KEY]}}
            digest = figure_bound.review_hash(record)
            result["review_records"][digest] = record
            for row in result["cases"]:
                row[source]["source_sha256"] = digest
        return result

    def test_agreed_resolution_remains_archived_without_changing_bars(self):
        figure, judgments, population = self.fixture()
        resolved = figure_bound.resolve(judgments, population, self.resolution())
        result = figure_bound.build(figure, resolved, population)
        self.assertEqual(result["apps"][0]["success"], figure["apps"][0]["success"])
        self.assertEqual(result["apps"][0]["bound_undecided"], dict.fromkeys(figure_bound.KEY.values(), 0))
        self.assertTrue(judgments["apps"]["example"]["c1"]["undecided"])
        result["bound_source"] = {"kind": "request_trajectory"}
        text = plot.render(result)
        self.assertNotIn("Estimated support}", text)
        self.assertNotIn("densely dotted", text)

    def test_rejects_disagreement_duplicate_missing_and_unsuccessful_replay(self):
        for defect in ("disagree", "duplicate", "missing", "replay", "same_review", "tampered_review"):
            with self.subTest(defect=defect):
                _, judgments, population = self.fixture()
                resolutions = self.resolution()
                first = resolutions["cases"][0]
                if defect == "disagree":
                    first["check"]["verdict"] = "infeasible"
                elif defect == "duplicate":
                    resolutions["cases"].append(copy.deepcopy(first))
                elif defect == "missing":
                    resolutions["cases"].pop()
                elif defect == "same_review":
                    first["check"]["source_sha256"] = first["decision"]["source_sha256"]
                elif defect == "tampered_review":
                    record = resolutions["review_records"][first["check"]["source_sha256"]]
                    record["content"]["cases"][0]["recommendation"] = "infeasible"
                else:
                    first.update(basis="replay", replay={"verdict": "incorrect", "computed": False})
                with self.assertRaises(ValueError):
                    figure_bound.resolve(judgments, population, resolutions)

    def test_invalid_oracle_witness_can_be_withdrawn_but_measured_success_cannot(self):
        figure, judgments, population = self.fixture()
        resolved = figure_bound.resolve(judgments, population, self.resolution())
        own = resolved["apps"]["example"]["c1"]
        del own["infeasible"]["b"]
        own["feasible"]["b"] = "phase 2"
        audit = {"cases": [], "review_records": {}}
        row = {"app": "example", "cond": "c1", "cid": "b", "sid": "b",
               "previous_reason": "phase 2", "verdict": "infeasible", "basis": "invalid_witness",
               "reason": "The selection predicate has no supporting observation.", "evidence": ["returned data"]}
        for source in ("decision", "check"):
            record = {"session_id": source, "content": {"app": "example", "cases": [
                {"cond": "c1", "cid": "b", "recommendation": "infeasible"}]}}
            digest = figure_bound.review_hash(record)
            audit["review_records"][digest] = record
            row[source] = {"source_sha256": digest, "verdict": "infeasible", "reason": row["reason"]}
        audit["cases"].append(row)
        corrected = figure_bound.correct_witnesses(resolved, population, audit)
        result = figure_bound.build(figure, corrected, population)
        self.assertEqual(result["apps"][0]["completed"], figure["apps"][0]["completed"])
        self.assertNotIn("b", corrected["apps"]["example"]["c1"]["feasible"])
        for sid, previous in (("a", "run"), ("b", "wrong old reason")):
            invalid = copy.deepcopy(audit)
            invalid["cases"][0].update(cid=sid, sid=sid, previous_reason=previous)
            with self.assertRaises(ValueError):
                figure_bound.correct_witnesses(resolved, population, invalid)

    def test_refresh_cannot_silently_drop_an_existing_correction_audit(self):
        figure, judgments, population = self.fixture()
        figure["bound_source"] = {"corrections": "reviewed.json"}
        with tempfile.TemporaryDirectory() as folder:
            paths = {name: Path(folder) / (name + ".json") for name in ("figure", "judgments", "population", "resolutions")}
            for name, data in (("figure", figure), ("judgments", judgments), ("population", population)):
                paths[name].write_text(json.dumps(data))
            resolutions = self.resolution()
            for name in ("judgments", "population"):
                resolutions[name + "_sha256"] = hashlib.sha256(paths[name].read_bytes()).hexdigest()
            paths["resolutions"].write_text(json.dumps(resolutions))
            before = paths["figure"].read_bytes()
            args = [arg for name, path in paths.items() for arg in ("--" + name, str(path))]
            process = subprocess.run([sys.executable, str(Path(figure_bound.__file__)), *args], capture_output=True, text=True)
            self.assertNotEqual(process.returncode, 0)
            self.assertIn("refusing to discard reviewed decisions", process.stderr)
            self.assertEqual(paths["figure"].read_bytes(), before)


if __name__ == "__main__":
    unittest.main()