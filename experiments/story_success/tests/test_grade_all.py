"""The grading batch must fail before aggregation when any condition fails. No model or database."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "grade_all.sh"


class Batch(unittest.TestCase):
    def batch(self, fail: str = "") -> tuple[subprocess.CompletedProcess, list[str]]:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            runner = root / "python3"
            runner.write_text(f"#!{sys.executable}\n" + '''import json, os, sys
from pathlib import Path
if sys.argv[2] == "-c":
    os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
stage = Path(sys.argv[2]).stem
args = sys.argv[3:]
cond = args[args.index("--cond") + 1] if "--cond" in args else ""
fd = os.open(os.environ["BATCH_LOG"], os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
os.write(fd, (stage + ":" + cond + "\\n").encode())
os.close(fd)
print(stage, cond)
sys.exit(7 if os.environ["BATCH_FAIL"] == stage and cond in ("c2", "") else 0)
''')
            runner.chmod(0o700)
            for cond in ("c1", "c2", "c3"):
                dest = root / "runs" / f"app-{cond}-day"
                dest.mkdir(parents=True)
                (dest / "grading.json").write_text(json.dumps({"grade_db": "db", "base": "public"}))
            log = root / "calls"
            env = {**os.environ, "PATH": str(root) + os.pathsep + os.environ["PATH"],
                   "STORY_SUCCESS_OUT": str(root), "BATCH_LOG": str(log), "BATCH_FAIL": fail}
            result = subprocess.run(["bash", str(SCRIPT), "day", "app"], env=env,
                                    capture_output=True, text=True, timeout=15)
            return result, log.read_text().splitlines()

    def test_a_failed_grade_prevents_causes_for_that_condition_and_any_aggregate(self):
        result, calls = self.batch("story_grade")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("causes:c2", calls)
        self.assertNotIn("story_aggregate:", calls)

    def test_a_failed_cause_prevents_any_aggregate(self):
        result, calls = self.batch("causes")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("story_aggregate:", calls)

    def test_a_failed_aggregate_fails_the_batch(self):
        result, calls = self.batch("story_aggregate")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("story_aggregate:", calls)

    def test_success_waits_for_every_condition_before_aggregating(self):
        result, calls = self.batch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1], "story_aggregate:")
        self.assertEqual(sorted(calls[:-1]), sorted(f"{s}:{c}" for s in ("story_grade", "causes")
                                                   for c in ("c1", "c2", "c3")))


if __name__ == "__main__":
    unittest.main()