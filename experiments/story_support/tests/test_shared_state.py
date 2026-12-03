"""Changing the evaluated stories must preserve the frozen Built app's contributions."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import aligned
import stories
import trajectory


class SharedState(unittest.TestCase):
    def test_excluded_implemented_story_still_supplies_state_to_a_retained_story(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            feasible = root / "feasible"
            feasible.mkdir()
            releases = [{"tag": tag, "date": str(i)} for i, tag in enumerate(("first", "last"))]
            (root / "stories.jsonl").write_text(''.join(
                json.dumps({"sid": sid, "date": "1"}) + '\n' for sid in ("retained", "excluded")))
            (root / "columns.json").write_text(json.dumps({"items": [{"id": "shared-value"}]}))
            (feasible / "marks.json").write_text(json.dumps({
                "stories": ["retained", "excluded"],
                "marks": {sid: ["shared-value"] for sid in ("retained", "excluded")}}))
            (feasible / "map.json").write_text(json.dumps({"held": {"first": [], "last": ["shared-value"]}}))
            (feasible / "api_support.json").write_text(json.dumps({"releases": releases, "support": {
                "first": {sid: {"supported": False} for sid in ("retained", "excluded")},
                "last": {sid: {"supported": True} for sid in ("retained", "excluded")}}}))
            population = root / "aligned.json"
            population.write_text(json.dumps({"apps": {"demo": {"keep": {"retained": "request"}}}}))
            with patch.object(aligned, "OUT", population), patch.object(stories, "measured", return_value=releases):
                own = trajectory.setup_feasible("demo", root, feasible)
            self.assertEqual(own["stories"], ["retained"])
            self.assertEqual(own["dropped"]["not_shared"], ["excluded"])
            self.assertNotIn("excluded", own["brings"])
            frozen_state = own["base"] | own["implemented_brings"]["excluded"]
            self.assertLessEqual(own["need"]["retained"], frozen_state)
            self.assertFalse(own["need"]["retained"] <= own["base"])


if __name__ == "__main__":
    unittest.main()