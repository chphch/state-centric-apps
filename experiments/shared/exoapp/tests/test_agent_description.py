"""Tests of the agent description (agent_description.py) on the PostgreSQL fixtures (fixtures/pg/): what it keeps
(write sentences, triggers, state constraints under every table they read (by step 2's record of the
tables a check reads when it is there, else by the sentence), SQL functions) and what it leaves out
(each read sentence A1, the columns A1 hides, the code that follows the state on the server and the device). No
database and no model."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
from exoapp import pg  # noqa: E402
from exoapp import schema as S  # noqa: E402
from exoapp.agent_description import describe  # noqa: E402

FIX = HERE / "fixtures" / "pg"


def described(name: str) -> tuple[S.StateSchema, str]:
    schema = S.load(FIX / f"{name}.md")
    return schema, describe(schema, pg.load_rules(FIX / f"{name}.compiled.json"))


def section(text: str, table: str) -> str:
    start = text.index(f"## {table} (")
    end = text.find("\n## ", start + 1)
    return text[start:] if end < 0 else text[start:end]


class Description(unittest.TestCase):
    def test_read_sentences_are_left_out_and_write_sentences_kept(self):
        for name in ("heart", "sns", "heart_device"):
            schema, text = described(name)
            for t in schema.tables:
                if t.access_read is not None:
                    self.assertNotIn(f"`{t.access_read.id}`", text, name)
                    self.assertNotIn(t.access_read.text.clean, text, name)
                for s in t.access_writes + t.triggers + t.constraints:
                    self.assertIn(f"- `{s.id}` {s.text.clean}", text, name)

    def test_hidden_columns_are_left_out(self):
        _, text = described("sns")
        self.assertNotIn("password_hash", text)
        self.assertIn("| `name` |", section(text, "sns.users"))

    def test_a_constraint_across_tables_is_under_each_table_it_reads(self):
        schema, text = described("heart")
        across = schema.across[0]
        for table in across.tables:
            self.assertIn(f"`{across.id}`", section(text, table), table)
        self.assertNotIn(f"`{across.id}`", section(text, "heart.rest"))

    def test_step_2s_record_of_the_tables_a_check_reads_decides_where_a_constraint_is_listed(self):
        # as if 2c had found sets.S1's query joining heart.workouts, a table its sentence does not name, and
        # across.S1's reading heart.sets and heart.workout_exercises only
        schema = S.load(FIX / "heart.md")
        data = json.loads((FIX / "heart.compiled.json").read_text(encoding="utf-8"))
        data["rules"]["sets.S1"]["tables_read"] = ["heart.workouts", "heart.sets"]
        data["rules"]["across.S1"]["tables_read"] = ["heart.workout_exercises", "heart.sets"]
        text = describe(schema, pg.load_rules(data))
        self.assertIn("`sets.S1`", section(text, "heart.workouts"))
        self.assertIn("`sets.S1`", section(text, "heart.sets"))
        self.assertIn("`across.S1`", section(text, "heart.workout_exercises"))
        self.assertNotIn("`across.S1`", section(text, "heart.exercises"))  # the record, not the sentence
        self.assertNotIn("`rest.S1`", section(text, "heart.sets"))  # no record: a table's own constraint stays there
        sets = section(text, "heart.sets")
        self.assertLess(sets.index("`sets.S1`"), sets.index("`across.S1`"))  # the table's own first

    def test_sql_functions_are_kept_and_code_that_follows_the_state_is_not(self):
        _, text = described("heart_device")
        self.assertIn("`estimate_1rm(weight, reps)`", text)
        self.assertNotIn("send_message", text)
        self.assertNotIn("rest_notification", text)

    def test_transactions_and_the_device(self):
        _, text = described("heart_device")
        self.assertIn("send BEGIN, the statements, then COMMIT", text)
        self.assertIn("Your device follows heart.rest.", text)
        self.assertIn("waits until the device has applied the change", text)
        _, plain = described("sns")
        self.assertNotIn("device", plain)

    def test_the_deployed_databases_types_are_shown_when_given(self):
        schema, plain = described("heart")
        rules = pg.load_rules(FIX / "heart.compiled.json")
        typed = describe(schema, rules, {"sets": {"completed": "boolean",
                                                  "completed_at": "timestamp(0) without time zone"}})
        sets = section(typed, "heart.sets")
        self.assertIn("| `completed` | boolean | user |", sets)
        self.assertIn("| `completed_at` | timestamp(0) without time zone (the state schema's time (ISO 8601 text in "
                      "UTC; moment)) | app |", sets)
        self.assertIn("| `weight` | real | user |", sets)  # a column the deployment named no type for
        self.assertIn("true or false for a boolean", typed)
        self.assertIn("| `completed` | bool | user |", section(plain, "heart.sets"))
        self.assertNotIn("true or false for a boolean", plain)

    def test_a_read_only_table_says_so(self):
        schema = S.parse((FIX / "sns.md").read_text(encoding="utf-8"))
        rules = pg.load_rules(FIX / "sns.compiled.json")
        follows = schema.table("follows")
        follows.access = [s for s in follows.access if s.number == 1]
        self.assertIn("Writes you may make: none", section(describe(schema, rules), "sns.follows"))

    def test_the_zone_the_declarations_and_the_commit_time_triggers_in_words(self):
        # dataact REQUIREMENTS.md §논문 서술: the time zone line, the line on a table entry's declarations, the line on
        # when triggers run
        _, text = described("journal")
        self.assertIn("- Dates and times are in the time zone Asia/Seoul, which every statement runs in", text)
        self.assertIn("A trigger that begins \"At COMMIT\" runs when you COMMIT, once for each unit your transaction "
                      "changed, before the state constraints are checked", text)
        entries = section(text, "journal.entries")
        self.assertIn("When you add a row, the app sets `owner_id` to you (me()); do not give it.", entries)
        self.assertIn("Deleting a row keeps it: the app sets `deleted_at` to the time of the delete instead", entries)
        self.assertIn("`entries.T1` At COMMIT, once for each entry whose rows in journal.entries or journal.lines "
                      "changed", entries)
        self.assertNotIn("What the app does on every add and delete", section(text, "journal.lines"))
        _, heart = described("heart")
        self.assertIn("the time zone UTC", heart)
        self.assertNotIn("At COMMIT", heart)


if __name__ == "__main__":
    unittest.main()
