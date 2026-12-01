"""Tests of scripts/figure_data.py: the figure's data file from the aggregates, over every story evaluated or over one
of the analyses decided before any grade (--analysis, the set the paper states). Synthetic aggregates; no model.

    python3 -I -m unittest discover -s experiments/story_success/tests -p 'test_figure_data.py' -v   (from the repo root)
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE / "scripts")]
import figure_data  # noqa: E402

RULE = {"k": 4, "order_seed": 1}
CIDS = ["c1", "c2", "c3", "c4"]
SIDS = {"c1": "s1", "c2": "s2", "c3": "s3", "c4": "s4", "c5": "s5"}  # c5 is outside the story_limit
PLAN = {"story_limit": RULE,
        "subsets": {"without_a": {"apps": {k: {"requests": ["c4"]} for k, _ in figure_data.APPS}},
                    "without_b": {"apps": {k: {"requests": ["c3", "c4", "c5"]} for k, _ in figure_data.APPS}}}}
SETS = {"api": ["s1", "s2", "s3"], "same": ["s1", "s2", "s3", "s4"], "random": ["s2", "s3", "s4"]}


def cond(mean, low, high):
    return {"success": {"mean": mean, "interval": [low, high]}}


def aggregate(requests_sha: str) -> dict:
    per = {s: {"fid": s, "class": "S", "rate": 1.0, "code_rate": 1.0} for c, s in SIDS.items() if c in CIDS}
    return {"app": "x", "half_way_release": "r1", "N": 7, "stories": 4, "all_stories": False,
            "selection": {"rule": RULE, "cids": CIDS}, "requests_sha256": requests_sha,
            "bound": {"api": 3, "same": 4, "random": 3},
            "conditions": {"c1": {**cond(0.4, 0.3, 0.5), "per_story": per}, "c2": cond(0.5, 0.4, 0.6),
                           "c3": cond(0.7, 0.6, 0.8)},
            "analyses": {"without_a": {"stories": 3, "stories_left_out": 1, "conditions": {
                             "c1": cond(0.41, 0.31, 0.51), "c2": cond(0.51, 0.41, 0.61), "c3": cond(0.71, 0.61, 0.81)}},
                         "without_b": {"stories": 2, "stories_left_out": 2, "conditions": {
                             "c1": cond(0.42, 0.32, 0.52), "c2": cond(0.52, 0.42, 0.62), "c3": cond(0.72, 0.62, 0.82)}}}}


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.runs, self.out = root / "runs", root / "out"
        rows = "".join(json.dumps({"cid": c, "sid": s}) + "\n" for c, s in SIDS.items())
        sha = hashlib.sha256(rows.encode()).hexdigest()
        for key, _ in figure_data.APPS:
            (self.runs / f"{key}-all-d").mkdir(parents=True)
            (self.runs / f"{key}-all-d" / "aggregate.json").write_text(json.dumps(aggregate(sha)))
            (self.out / key / "requests").mkdir(parents=True)
            (self.out / key / "requests" / "request_set.jsonl").write_text(rows)
        self.plan = root / "analysis.json"
        self.plan.write_text(json.dumps(PLAN))
        self.sets = root / "sets.json"
        self.sets.write_text(json.dumps({"apps": {k: {"sets": SETS} for k, _ in figure_data.APPS}}))

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, analysis=None):
        return figure_data.build(self.runs, "d", self.plan, analysis, self.out, self.sets)

    def test_every_story_evaluated_is_the_default(self):
        app = self.build()["apps"][0]
        self.assertEqual((app["n"], app["bound"], app["success"]["api"]), (4, {"api": 3, "same": 4, "random": 3}, 0.4))
        self.assertNotIn("analysis_left_out", app)

    def test_an_analysis_takes_its_numbers_and_counts_the_bound_on_the_kept_stories(self):
        d = self.build("without_b")
        app = d["apps"][0]
        self.assertEqual(d["analysis"], "without_b")
        self.assertEqual((app["n"], app["analysis_left_out"]), (2, 2))
        self.assertEqual(app["success"], {"api": 0.42, "same": 0.52, "random": 0.72})
        self.assertEqual(app["interval"]["random"], [0.62, 0.82])
        # s1 and s2 stay: the api set holds both, same holds both, random holds s2 only
        self.assertEqual(app["bound"], {"api": 2, "same": 2, "random": 1})
        self.assertIn("immich/requests/request_set.jsonl", d["aggregate_sha256"])

    def test_the_analysis_that_leaves_out_less_is_refused_when_another_rule_names_more(self):
        with self.assertRaises(SystemExit) as stop:
            self.build("without_a")  # without_b also leaves out c3, which this one keeps
        self.assertIn("c3", str(stop.exception))

    def test_a_request_set_other_than_the_aggregated_one_is_refused(self):
        path = self.out / "wger" / "requests" / "request_set.jsonl"
        path.write_text(path.read_text() + json.dumps({"cid": "c6", "sid": "s6"}) + "\n")
        with self.assertRaises(SystemExit) as stop:
            self.build("without_b")
        self.assertIn("requests_sha256", str(stop.exception))

    def test_an_unknown_analysis_is_refused(self):
        with self.assertRaises(SystemExit):
            self.build("without_c")


if __name__ == "__main__":
    unittest.main()
