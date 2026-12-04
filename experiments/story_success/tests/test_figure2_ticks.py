import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "experiments/story_success/scripts"))
import figure2_ticks

spec = importlib.util.spec_from_file_location("plot", ROOT / "scripts/figures/fig_eval_stories.py")
plot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plot)


class Figure2Ticks(unittest.TestCase):
    def test_median_is_not_the_realized_set_or_the_evaluated_denominator(self):
        app = {"key": "test", "name": "Test", "release": "r", "n": 2, "measured": True,
               "success": {"api": .5, "same": .5, "random": 1},
               "bound": {"api": 2, "same": 2, "random": 2}, "bound_undecided": {"random": 1}}
        data = {"apps": [app], "bound_source": {"kind": "request_trajectory"}}
        reference = {"apps": {"test": {"half_way_release": "r", "stories": 4,
                     "story_ids": ["a", "b", "c", "d"], "count": {"api": 1, "same": 2, "random": 3},
                     "sets": {"api": ["a"], "same": ["a", "b"], "random": ["a"]}}}}
        shared = {"apps": {"test": {"stories": {x: "req-" + x for x in "abcd"}}}}
        evaluated = {"apps": {"test": {"kept": ["a", "outside"]}}}
        result = figure2_ticks.attach(data, reference, shared, evaluated)
        self.assertEqual(result["apps"][0]["figure2_ticks"], {
            "api": {"count": 1, "stories": 1}, "same": {"count": 1, "stories": 1},
            "random": {"count": 3, "stories": 4}})
        self.assertEqual(result["apps"][0]["success"], app["success"])
        text = plot.render(result)
        self.assertIn("(2.430, 1.875) -- (3.030, 1.875)", text)  # Built tick is 75% under a 100% bar.
        self.assertIn(f"{{{plot.TICK_LABEL}}}", text)  # the ticks' legend is drawn
        self.assertNotIn("Fig. 2", text)  # the legend does not name a figure
        self.assertNotIn("densely dotted", text)
        app["shared_stories"] = {"a": "req-a", "b": "req-wrong"}
        with self.assertRaisesRegex(ValueError, "mapping differs"):
            figure2_ticks.attach(data, reference, shared)

    def test_checked_in_built_ticks_match_the_plotted_trajectories(self):
        data = json.loads(plot.DATA.read_text())
        regenerated = figure2_ticks.with_sources(data)
        self.assertEqual(regenerated, data)
        for app in data["apps"]:
            path = ROOT / "experiments/story_support/apps" / app["key"] / "api_set/trajectory.json"
            trajectory = json.loads(path.read_text())
            x = next(s["x"] for s in trajectory["steps"] if s["tag"] == app["release"])
            self.assertEqual(app["figure2_ticks"]["random"], {
                "count": trajectory["random"]["median"][x - 1], "stories": trajectory["n"]})


if __name__ == "__main__":
    unittest.main()