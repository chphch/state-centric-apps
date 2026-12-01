import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("figure_success", Path(__file__).resolve().parents[1] /
                                             "scripts/figure_success.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class FigureSuccess(unittest.TestCase):
    def inputs(self):
        app = {"key": "app", "release": "1", "n": 10, "analysis_left_out": 0,
               "bound": {"api": 7}, "figure2_reference": {"stories": 20, "count": {"api": 9}},
               "success": {"api": None}}
        current = {"analysis": "kept", "story_limit": {"k": 150}, "apps": [app],
                   "figure2_reference_source": {"sha256": "original"}}
        source = {**app, "success": {"api": .4, "same": .6, "random": .8}, "interval": {}}
        measured = {"analysis": "kept", "story_limit": {"k": 150}, "measured": True,
                    "apps": [source], "aggregate_sha256": {"aggregate": "hash"}}
        return current, measured

    def test_preserves_ticks_and_source_without_mutating_input(self):
        current, measured = self.inputs()
        result = module.merge(current, measured)
        for field in ("bound", "figure2_reference"):
            self.assertEqual(result["apps"][0][field], current["apps"][0][field])
        self.assertEqual(result["figure2_reference_source"], current["figure2_reference_source"])
        self.assertEqual(result["apps"][0]["completed"], {"api": 4, "same": 6, "random": 8})
        self.assertIsNone(current["apps"][0]["success"]["api"])

    def test_refuses_changed_tick_denominator(self):
        current, measured = self.inputs()
        measured["apps"][0]["n"] = 11
        with self.assertRaises(ValueError):
            module.merge(current, measured)


if __name__ == "__main__":
    unittest.main()