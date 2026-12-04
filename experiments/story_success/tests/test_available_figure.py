"""Available figure rates require complete grades, but do not require failure-cause labels."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "scripts"))
import figure_data_available as available

spec = importlib.util.spec_from_file_location("plot", HERE.parents[1] / "scripts/figures/fig_eval_stories.py")
plot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plot)


class Available(unittest.TestCase):
    def test_reference_uses_figure2_counts_and_its_full_population(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "figure2.json"
            source.write_text(json.dumps({"apps": {"example": {"half_way_release": "r",
                "stories": 100, "count": {"api": 40, "same": 60, "random": 80},
                "sets_size": {"api": 1, "same": 2, "random": 3}}}}))
            app = {"key": "example", "name": "Example", "release": "r", "n": 10,
                   "success": {k: None for k in ("api", "same", "random")}}
            data = available.with_figure2_reference({"apps": [app]}, source)
            self.assertEqual(app["figure2_reference"]["count"]["random"], 80)
            text = plot.render(data)
            self.assertNotIn(f"{{{plot.TICK_LABEL}}}", text)  # archival metadata is not drawn
            self.assertNotIn("Request-level bound", text)
            app["release"] = "other"
            with self.assertRaises(ValueError):
                available.with_figure2_reference(data, source)

    def test_rates_use_the_registered_exclusions_and_unknown_conditions_remain_null(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            req = root / "joplin/requests/request_set.jsonl"
            req.parent.mkdir(parents=True)
            req.write_text(''.join(json.dumps({"cid": c, "sid": c}) + '\n' for c in ("kept", "left")))
            plan = root / "plan.json"
            plan.write_text(json.dumps({"seeds": [100], "story_limit": {"k": 150, "seed": 100,
                "order_seed": 2026, "driver_tag": "tag"}, "subsets": {
                    "without_load_mismatch": {"apps": {"joplin": {"requests": ["left"]}}}}}))
            sets = root / "sets.json"
            sets.write_text(json.dumps({"apps": {"joplin": {"half_way_release": "r", "N": 1}}}))
            grade = root / "joplin-c1-day/grades.jsonl"
            grade.parent.mkdir()
            row = {"cid": "kept", "seed": 100, "verdict": "correct", "decided_by": "code"}
            grade.write_text(json.dumps(row) + '\n')
            with patch.object(available.figure_data, "APPS", [("joplin", "Joplin")]), \
                 patch.object(available.agg, "sets_path", return_value=sets):
                app = available.build(root, root, "day", plan, root / "no-shared.json")["apps"][0]
                self.assertEqual(app["n"], 1)
                self.assertEqual(app["success"], {"api": 1.0, "same": None, "random": None})
                self.assertEqual(app["bound"], {"api": None, "same": None, "random": None})
                grade.write_text(json.dumps({**row, "decided_by": "pending"}) + '\n')
                self.assertIsNone(available.build(root, root, "day", plan, root / "no-shared.json")["apps"][0]["success"]["api"])
                grade.write_text((json.dumps(row) + '\n') * 2)
                with self.assertRaises(ValueError):
                    available.build(root, root, "day", plan, root / "no-shared.json")

    def test_shared_population_uses_all_shared_requests_and_requires_all_their_grades(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            req = root / "joplin/requests/request_set.jsonl"
            req.parent.mkdir(parents=True)
            requests = [{"cid": f"c{i}", "sid": f"s{i}"} for i in range(3)]
            req.write_text(''.join(json.dumps(r) + '\n' for r in requests))
            plan = root / "plan.json"
            rule = {"k": 1, "seed": 100, "order_seed": 2026, "driver_tag": "tag"}
            plan.write_text(json.dumps({"seeds": [100], "story_limit": rule, "subsets": {}}))
            first = available.agg.selection("joplin", requests, rule)[0]
            mapping = {r["sid"]: r["cid"] for r in requests if r["cid"] != first}
            shared = root / "shared.json"
            shared.write_text(json.dumps({"apps": {"joplin": {"stories": mapping}}}))
            sets = root / "sets.json"
            sets.write_text(json.dumps({"apps": {"joplin": {"half_way_release": "r", "N": 1}}}))
            grade = root / "joplin-c1-day/grades.jsonl"
            grade.parent.mkdir()
            rows = [{"cid": c, "seed": 100, "verdict": "correct", "decided_by": "code"}
                    for c in mapping.values()]
            grade.write_text(json.dumps(rows[0]) + '\n')
            with patch.object(available.figure_data, "APPS", [("joplin", "Joplin")]), \
                 patch.object(available.agg, "sets_path", return_value=sets):
                data = available.build(root, root, "day", plan, shared)
                self.assertEqual(data["apps"][0]["n"], 2)
                self.assertIsNone(data["apps"][0]["success"]["api"])
                self.assertIsNone(data["story_limit"])
                grade.write_text(''.join(json.dumps(r) + '\n' for r in rows))
                self.assertEqual(available.build(root, root, "day", plan, shared)["apps"][0]["success"]["api"], 1)

    def test_shared_mapping_and_reference_denominator_must_match(self):
        population = {"apps": {"example": {"stories": {"s": "c"}}}}
        with self.assertRaises(ValueError):
            available.shared_requests("example", [{"sid": "other", "cid": "c"}], population)
        with self.assertRaises(ValueError):
            available.shared_requests("example", [{"sid": "s", "cid": "c", "excluded": True}], population)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "figure2.json"
            source.write_text(json.dumps({"apps": {"example": {"half_way_release": "r",
                "stories": 2, "count": {"api": 1, "same": 1, "random": 1}}}}))
            with self.assertRaises(ValueError):
                available.with_figure2_reference({"shared_population": True,
                    "apps": [{"key": "example", "release": "r", "n": 1}]}, source)
            # The same denominator is insufficient when it names different stories.
            source.write_text(json.dumps({"apps": {"example": {"half_way_release": "r",
                "stories": 1, "story_ids": ["different"], "count": {"api": 1, "same": 1, "random": 1}}}}))
            with self.assertRaisesRegex(ValueError, "identities"):
                available.with_figure2_reference({"shared_population": True,
                    "apps": [{"key": "example", "release": "r", "n": 1, "shared_stories": {"s": "c"}}]}, source)

    def test_unknown_rates_and_bounds_draw_no_invented_bars_or_ticks(self):
        app = {"key": "joplin", "name": "Joplin", "n": 102,
               "success": {k: None for k in ("api", "same", "random")}, "bound": {}}
        text = plot.render({"measured": "partial", "apps": [app]})
        self.assertEqual(text.count("\\tbd{TBD}"), 4)
        self.assertEqual(text.count("rectangle"), 3)  # legend swatches only
        self.assertNotIn("line width=0.7pt", text)
        self.assertNotIn("N$=", text)  # story counts are in the appendix table (tab:stories-rates)


if __name__ == "__main__":
    unittest.main()