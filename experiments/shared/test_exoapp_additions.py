"""exoapp_additions.py leaves the frozen stored forms as they were and writes its own with a space; it gives every
layer connection exoapp_user(), the signed-in account, tells the SQL and example writers about it, and keeps it out
of access predicates as the frozen lint keeps the layer's other functions.

    python3 -I experiments/shared/test_exoapp_additions.py -v      (from the dataact folder)
"""

from __future__ import annotations

import importlib
import sqlite3
import sys
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exoapp import compiled, prompts, schema, timeforms

ZONE = ZoneInfo("America/Los_Angeles")
NOW = "2026-11-01 08:30:00"  # SQLite's UTC text; 01:30 on Sunday where the user lives
TEXTS = [("2026-10-31 10:05", "moment"), ("2026-10-31", "day"), ("2026-10-31 10:05", "day or moment"),
         ("2026-10-31", "day or moment"), ("2026-03-08 02:30", "moment")]  # the last is in a summer-time gap
FROZEN_FORMS = ("epoch ms", "epoch s", timeforms.UTC_TEXT, timeforms.LOCAL_TEXT)


def spec(form: str, kind: str) -> dict:
    epoch = form in timeforms.EPOCH_FORMS
    return {"form": form, "kind": kind, "day_at": [12, 0, 0] if epoch else None,
            "mark": 1 if epoch and kind == "day or moment" else None}


def outputs() -> dict:
    out = {}
    for form in FROZEN_FORMS:
        for text, kind in TEXTS:
            s = spec(form, kind)
            out[form, text, kind] = (timeforms.to_stored(text, s, ZONE, False), timeforms.time_ok(text, s, ZONE))
        out[form, "now"] = timeforms.now_value(form, NOW, ZONE)
        out[form, "day"] = timeforms.day_value(form, "09:00", 1, NOW, ZONE)
    return out


class Additions(unittest.TestCase):
    def test_frozen_forms_unchanged(self) -> None:
        if "exoapp_additions" in sys.modules:
            self.skipTest("the additions were installed before this test could see the frozen functions")
        before = outputs()
        importlib.import_module("exoapp_additions")
        self.assertEqual(outputs(), before)

    def test_space_form(self) -> None:
        ea = importlib.import_module("exoapp_additions")
        form = ea.LOCAL_SPACE
        self.assertIn(form, schema.FORMS)
        self.assertIn(form, compiled.FORMS)
        self.assertEqual(timeforms.to_stored("2026-10-31 10:05", spec(form, "moment"), ZONE, False),
                         "2026-10-31 10:05:00")
        self.assertEqual(timeforms.to_stored("2026-10-31", spec(form, "day"), ZONE, False), "2026-10-31")
        self.assertEqual(timeforms.to_stored("2026-03-08 02:30", spec(form, "moment"), ZONE, False),
                         "2026-03-08 03:30:00")
        self.assertEqual(timeforms.to_local("2026-10-31 23:59:59", spec(form, "moment"), ZONE), "2026-10-31 23:59:59")
        self.assertEqual(timeforms.now_value(form, NOW, ZONE), "2026-11-01 01:30:00")
        self.assertEqual(timeforms.day_value(form, "09:00", 1, NOW, ZONE), "2026-11-02 09:00:00")

    def test_signed_in_account(self) -> None:
        ea = importlib.import_module("exoapp_additions")
        con = sqlite3.connect(":memory:")
        timeforms.register(con, zone=ZONE, now_utc=NOW, local=False)
        self.assertEqual(con.execute("SELECT exoapp_user()").fetchone()[0], "account-1")
        try:
            ea.signed_in("7")
            self.assertEqual(con.execute("SELECT exoapp_user()").fetchone()[0], "7")
            self.assertIn("is the text '7'", prompts.conventions())
        finally:
            ea.signed_in("account-1")
        self.assertEqual(con.execute("SELECT exoapp_now('epoch s') > 0").fetchone()[0], 1)  # the frozen ones stay

    def test_prompts_say_it(self) -> None:
        importlib.import_module("exoapp_additions")
        text = prompts.conventions()
        self.assertIn("exoapp_user() is its id", text)
        self.assertIn("account is the text 'account-1'", text)
        self.assertLess(text.index("exoapp_user()"), text.index("- Never use 'now'"))


if __name__ == "__main__":
    unittest.main()
