"""A `claude -p` call that the CLI reports as failed (usage limit) or that returns no text is a failed call, not
an answer. The stand-in is a `claude` script on PATH that prints the JSON the CLI prints; no model is called:

    python3 -m unittest discover -s experiments/shared/exoapp/tests -p 'test_llmcalls.py' -v
"""
from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # experiments/shared
from exoapp import llmcalls  # noqa: E402

LIMIT = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429,
         "result": "You've hit your 5-hour limit · resets 2:20am (Asia/Seoul)"}


class FakeClaude(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="llmcalls_test_"))
        self.counter = self.dir / "count"
        self.old_path = os.environ["PATH"]
        # the stand-in is `claude` on PATH, not what EXOAPP_CLAUDE may name (casablanca's account tool refuses it)
        self.old_launch, llmcalls.llm.LAUNCH = llmcalls.llm.LAUNCH, ["claude"]

    def tearDown(self):
        os.environ["PATH"] = self.old_path
        llmcalls.llm.LAUNCH = self.old_launch
        for p in self.dir.iterdir():
            p.unlink()
        self.dir.rmdir()

    def install(self, out: dict):
        exe = self.dir / "claude"
        exe.write_text("#!/bin/sh\n"
                       "if [ \"$1\" = --version ]; then echo 0.0-test; exit 0; fi\n"
                       f"echo x >> {self.counter}\ncat > /dev/null\ncat <<'EOF'\n{json.dumps(out)}\nEOF\n")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        os.environ["PATH"] = f"{self.dir}:{self.old_path}"

    def calls(self) -> int:
        return len(self.counter.read_text().split()) if self.counter.exists() else 0

    def test_a_limit_cut_call_fails_with_its_reason_and_is_not_retried(self):
        self.install(LIMIT)
        answers = llmcalls.run_all([llmcalls.Job("r", "p", "s", "high")], llmcalls.claude)
        a = answers[0]
        self.assertIsNone(a.text)
        self.assertIn("usage limit", a.error)
        self.assertIn("hit your 5-hour limit", a.error)
        self.assertIn("api_error_status=429", a.error)
        self.assertEqual(self.calls(), 1)  # waiting seconds does not lift the limit

    def test_the_limit_is_read_from_the_message_when_no_status_comes(self):
        self.install({**LIMIT, "api_error_status": None})
        a = llmcalls.run_all([llmcalls.Job("r", "p", "s", "high")], llmcalls.claude)[0]
        self.assertIn("usage limit", a.error)
        self.assertEqual(self.calls(), 1)

    def test_an_empty_result_is_a_failed_call(self):
        self.install({"type": "result", "subtype": "success", "is_error": False, "result": "  ", "usage": {}})
        with self.assertRaises(RuntimeError) as cm:
            llmcalls.llm.claude("p", "s", effort="high", retries=1)
        self.assertIn("empty result", str(cm.exception))

    def test_a_caller_returning_no_text_is_a_failed_call(self):
        a = llmcalls.run_all([llmcalls.Job("r", "p", "s", "high")], lambda p, s, e: ("", {"usage": {}}))[0]
        self.assertIsNone(a.text)
        self.assertIn("no text", a.error)

    def test_an_answer_is_unchanged(self):
        self.install({"type": "result", "subtype": "success", "is_error": False, "result": "[1]", "usage": {}})
        a = llmcalls.run_all([llmcalls.Job("r", "p", "s", "high")], llmcalls.claude)[0]
        self.assertEqual((a.text, a.error), ("[1]", None))

    def wrapper(self, body: str) -> Path:
        exe = self.dir / "wrap"
        exe.write_text(f"#!/bin/sh\necho \"$@\" >> {self.dir / 'wrapped'}\n{body}\n")
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        return exe

    def test_a_wrapper_named_by_launch_starts_claude(self):
        # casablanca runs every call as `claude-accounts exec auto -- claude …` (EXOAPP_CLAUDE)
        self.install({"type": "result", "subtype": "success", "is_error": False, "result": "[2]", "usage": {}})
        wrap = self.wrapper('shift; exec "$@"')  # drops the "--" and runs the rest
        llmcalls.llm.LAUNCH = [str(wrap), "--", "claude"]
        a = llmcalls.run_all([llmcalls.Job("r", "p", "s", "high")], llmcalls.claude)[0]
        self.assertEqual((a.text, a.error), ("[2]", None))
        seen = (self.dir / "wrapped").read_text()
        self.assertTrue(seen.startswith("-- claude -p --safe-mode"), seen)
        self.assertIn("--effort high", seen)
        self.assertEqual(self.calls(), 1)

    def test_no_account_with_room_is_a_usage_limit_and_is_not_retried(self):
        wrap = self.wrapper("echo 'claude-accounts: no account has room (all capped or dead); see: claude-accounts "
                            "usage' >&2; exit 4")
        llmcalls.llm.LAUNCH = [str(wrap), "--", "claude"]
        a = llmcalls.run_all([llmcalls.Job("r", "p", "s", "high")], llmcalls.claude)[0]
        self.assertIsNone(a.text)
        self.assertIn("usage limit", a.error)
        self.assertEqual(len((self.dir / "wrapped").read_text().splitlines()), 1)

    def test_launch_takes_only_a_claude_command(self):
        with self.assertRaises(ValueError):
            llmcalls.llm.launch(["git", "status"])


if __name__ == "__main__":
    unittest.main()
