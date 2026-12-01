"""Apps outside a registered exclusion keep their full evaluated set in the paper's breakdowns."""
from __future__ import annotations

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import story_groups as groups


class PaperSet(unittest.TestCase):
    def setUp(self):
        self.plan = {"story_limit": {"k": 150, "order_seed": 2026, "seed": 100},
                     "subsets": {"without_load_mismatch": {"apps": {}}}}
        self.requests = [{"cid": "c1", "sid": "s1"}]
        self.aggregate = {"selection": {"cids": ["c1"]}, "conditions": {"c1": {"per_story": {"s1": {}}}}}

    def test_an_app_with_no_registered_exclusion_keeps_every_evaluated_story(self):
        row, kept, dropped = groups.paper_set("joplin", self.aggregate, self.plan,
                                             "without_load_mismatch", self.requests)
        self.assertEqual(kept, {"s1"})
        self.assertEqual(dropped, set())
        self.assertEqual(row["requests_listed"], 0)

    def test_another_registered_exclusion_cannot_be_ignored(self):
        self.plan["subsets"]["other"] = {"apps": {"joplin": {"requests": ["c1"]}}}
        with self.assertRaises(SystemExit):
            groups.paper_set("joplin", self.aggregate, self.plan, "without_load_mismatch", self.requests)

    def test_a_different_request_set_is_rejected(self):
        with self.assertRaises(SystemExit):
            groups.paper_set("joplin", self.aggregate, self.plan, "without_load_mismatch",
                             [{"cid": "other", "sid": "s2"}])


if __name__ == "__main__":
    unittest.main()