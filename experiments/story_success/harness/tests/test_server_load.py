"""Offline tests of server_load.py's choice of what to replay: the graded run of each request found through merged
gradings, and a measured line counted only while the run it replayed is still the graded one.

    python3 -I -m unittest discover -s experiments/story_success/harness/tests -p 'test_server_load.py' -v
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent)]
TMP = tempfile.mkdtemp(prefix="sl-test-")
os.environ["STORY_SUCCESS_OUT"] = TMP
import server_load as SL  # noqa: E402


def write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.out = Path(TMP)
        SL.OUT = self.out
        runs = self.out / "runs"
        old, new = runs / "old" / "app" / "c1", runs / "rerun" / "app" / "c1"
        for folder_, cids, tables in ((old, ["U1-001", "U1-002"], {"t": {"md5": "a"}}),
                                      (new, ["U1-002"], {"t": {"md5": "b"}})):
            write(folder_ / "start.tpl.tables.json", tables)
            for cid in cids:
                write(folder_ / cid / "seed100" / "run.json", {"calls": [], "where": folder_.parts[-3]})
                write(folder_ / cid / "seed100" / "harness.json", {"template": "tpl"})
        c2 = runs / "old" / "app" / "c2"
        write(c2 / "start.c2tpl.tables.json", {"t": {"md5": "c"}})
        for cid in ("U1-001", "U1-002"):
            write(c2 / cid / "seed100" / "run.json", {"calls": []})
            write(c2 / cid / "seed100" / "harness.json", {"start": "c2tpl"})  # condition 2 names it `start`
        write(runs / "app-c1-d0" / "grading.json", {"source": str(old)})
        write(runs / "app-c1-d" / "grading.json", {"source": str(new)})
        write(runs / "app-c1-d" / "merged_from.json", {"merged_from": "app-c1-d0"})
        write(runs / "app-c2-d" / "grading.json", {"source": str(c2)})
        for c in ("c1", "c2"):
            (runs / f"app-{c}-d" / "grades.jsonl").write_text(
                "\n".join(json.dumps({"cid": x, "verdict": "correct"}) for x in ("U1-001", "U1-002")) + "\n")
        write(runs / "old" / f"story_limit.app.json", {"cids": ["U1-001"]})
        self.old, self.new, self.c2 = old, new, c2

    def test_a_merged_grading_finds_each_run_where_it_was_graded(self):
        cids, source, first = SL.both_solved("app", "d")
        self.assertEqual(cids, ["U1-001", "U1-002"])
        self.assertEqual(source["c1"]["U1-001"], self.old)  # not rerun: the earlier grading's folder
        self.assertEqual(source["c1"]["U1-002"], self.new)  # rerun: the merged grading's own folder
        self.assertEqual(first, {"U1-001"})

    def test_the_start_of_a_run_is_its_folders_start(self):
        self.assertNotEqual(SL.run_start_sha256(self.old, "U1-002"), SL.run_start_sha256(self.new, "U1-002"))
        self.assertEqual(len(SL.run_start_sha256(self.c2, "U1-001")), 64)

    def test_a_line_counts_only_while_its_run_is_the_graded_one(self):
        run_json = self.new / "U1-002" / "seed100" / "run.json"
        self.assertTrue(SL.replays_current_run({"run_sha256": SL.file_sha256(run_json)}, run_json))
        self.assertFalse(SL.replays_current_run({"run_sha256": "0" * 64}, run_json))
        written = dt.datetime.fromtimestamp(run_json.stat().st_mtime)
        before = (written - dt.timedelta(hours=1)).isoformat(timespec="seconds")
        after = (written + dt.timedelta(hours=1)).isoformat(timespec="seconds")
        self.assertFalse(SL.replays_current_run({"at": before}, run_json))  # the rerun came after the measurement
        self.assertTrue(SL.replays_current_run({"at": after}, run_json))


if __name__ == "__main__":
    unittest.main()
