"""The original app's lock (../applock.py): one holder at a time across processes, a bounded wait that names the
holder, re-entrant for a holder and the processes it starts, freed when the holder dies however it dies."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import applock  # noqa: E402

HOLD = """
import sys, time
sys.path.insert(0, {folder!r})
import applock
with applock.holding({key!r}, purpose="a test holder"):
    print("held", flush=True)
    time.sleep({seconds})
"""


class Lock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(applock, "LOCKS", Path(self.tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(applock.HELD, None)

    def holder(self, key: str, seconds: float = 30) -> subprocess.Popen:
        env = {**os.environ, "APP_BUILDER_LOCKS": self.tmp.name}
        env.pop(applock.HELD, None)
        p = subprocess.Popen([sys.executable, "-c", HOLD.format(folder=str(HERE.parent), key=key, seconds=seconds)],
                             stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(p.stdout.close)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        self.assertEqual(p.stdout.readline().strip(), "held")
        return p

    def test_a_second_user_waits_then_stops_naming_the_holder(self):
        p = self.holder("original-app-55434")
        with self.assertRaises(SystemExit) as e:
            with applock.holding("original-app-55434", purpose="a twin run", wait=0.5, poll=0.1):
                self.fail("got the lock another process holds")
        self.assertIn(f"pid {p.pid}", str(e.exception))
        self.assertIn("a test holder", str(e.exception))

    def test_another_app_is_not_held_by_it(self):
        self.holder("original-app-55434")
        with applock.holding("original-app-55435", purpose="another app", wait=0.5, poll=0.1):
            pass

    def test_a_killed_holder_frees_the_app(self):
        p = self.holder("original-app-55434")
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
        with applock.holding("original-app-55434", purpose="after the holder died", wait=2, poll=0.1):
            pass

    def test_a_holder_and_its_children_do_not_wait_for_it(self):
        with applock.holding("original-app-55434", purpose="the run", wait=0.5, poll=0.1):
            with applock.holding("original-app-55434", purpose="a nested call", wait=0.5, poll=0.1):
                pass  # the same process, nested: no wait
            child = subprocess.run([sys.executable, "-c", HOLD.format(
                folder=str(HERE.parent), key="original-app-55434", seconds=0)], capture_output=True, text=True,
                env={**os.environ, "APP_BUILDER_LOCKS": self.tmp.name}, timeout=20)
            self.assertEqual(child.stdout.strip(), "held")  # deploy.py down started by the holder
        self.assertNotIn(applock.HELD, os.environ)  # given back at the end
        with applock.holding("original-app-55434", purpose="the next run", wait=0.5, poll=0.1):
            pass

    def test_the_key_is_the_apps_postgresql_port(self):
        self.assertEqual(applock.key_for_port("55434"), "original-app-55434")
        try:
            import psycopg  # noqa: F401
        except ImportError:
            self.skipTest("needs psycopg")
        self.assertEqual(applock.key_for_dsn("host=127.0.0.1 port=55434 user=postgres dbname=postgres"),
                         "original-app-55434")
        self.assertEqual(applock.key_for_dsn("postgresql://postgres@127.0.0.1:55432/postgres"),
                         "original-app-55432")


if __name__ == "__main__":
    unittest.main()
