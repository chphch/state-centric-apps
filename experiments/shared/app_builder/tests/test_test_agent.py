"""Tests of step 4's agent for a port (../test_agent.py) without a database or a model: which of the agent's
statements took effect, and which of them write. Standard library only:

    python3 -m unittest discover -s experiments/shared/app_builder/tests -p 'test_test_agent.py' -v
"""
from __future__ import annotations

import sys
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1]))
import test_agent as TA  # noqa: E402


def sent(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"sql": s, "outcome": o} for s, o in pairs]


class Committed(unittest.TestCase):
    def test_a_taken_statement_outside_a_transaction_counts_and_a_refused_one_does_not(self):
        got = TA.committed(sent(("UPDATE t SET a = -1", "refused"), ("SELECT 1", "taken"), ("UPDATE t SET a = 9", "taken")))
        self.assertEqual(got, ["SELECT 1", "UPDATE t SET a = 9"])

    def test_a_transaction_counts_only_when_its_commit_is_taken_and_nothing_in_it_failed(self):
        ok = sent(("BEGIN", "taken"), ("INSERT INTO t VALUES (1)", "taken"), ("COMMIT", "taken"))
        failed_inside = sent(("BEGIN", "taken"), ("INSERT INTO t VALUES (2)", "refused"), ("COMMIT", "taken"))
        refused_commit = sent(("begin;", "taken"), ("INSERT INTO t VALUES (3)", "taken"), ("COMMIT", "refused"))
        rolled_back = sent(("BEGIN", "taken"), ("INSERT INTO t VALUES (4)", "taken"), ("ROLLBACK", "taken"))
        left_open = sent(("BEGIN", "taken"), ("INSERT INTO t VALUES (5)", "taken"))
        got = TA.committed(failed_inside + refused_commit + rolled_back + ok + left_open)
        self.assertEqual(got, ["BEGIN", "INSERT INTO t VALUES (1)", "COMMIT"])

    def test_a_savepoint_rollback_stays_inside_its_transaction(self):
        got = TA.committed(sent(("BEGIN", "taken"), ("SAVEPOINT a", "taken"), ("ROLLBACK TO SAVEPOINT a", "taken"),
                                ("INSERT INTO t VALUES (1)", "taken"), ("END", "taken")))
        self.assertEqual(got[-1], "END")
        self.assertIn("INSERT INTO t VALUES (1)", got)

    def test_what_writes(self):
        self.assertFalse(TA.wrote(["BEGIN", "SELECT * FROM t", "WITH x AS (SELECT 1) SELECT * FROM x", "COMMIT"]))
        self.assertTrue(TA.wrote(["BEGIN", "DELETE FROM t WHERE a = 1", "COMMIT"]))
        self.assertTrue(TA.wrote(["WITH x AS (INSERT INTO t VALUES (1) RETURNING a) SELECT * FROM x"]))


class GivenBack(unittest.TestCase):
    """The sequences' numbers a transaction that took no effect drew are given back (test_agent.Sequences), so the
    ids the agent reads back are the ids the run without it makes (wger 2.0's setting.update, 2026-11-27)."""

    def test_which_statements_end_a_transaction_that_took_no_effect(self):
        steps = [(False, "UPDATE t SET a = 1", True, (False, False)),
                 (False, "INSERT INTO t VALUES (1)", False, (False, True)),  # refused outside a transaction
                 (False, "BEGIN", True, (True, False)),
                 (True, "INSERT INTO t VALUES (2)", False, (True, False)),  # the transaction is aborted, still open
                 (True, "ROLLBACK TO SAVEPOINT a", True, (True, False)),
                 (True, "ROLLBACK", True, (False, True)),
                 (True, "COMMIT", False, (False, True)),  # rolled back: a statement in it failed
                 (True, "COMMIT;", True, (False, False)),
                 (False, "start transaction", True, (True, False))]
        for open_tx, statement, taken, want in steps:
            self.assertEqual(TA.transaction_step(open_tx, statement, taken), want, statement)

    def test_the_agent_gets_back_the_numbers_a_rolled_back_transaction_drew(self):
        events: list[str] = []
        answers = iter(['{"sql": ["BEGIN", "WITH w AS (INSERT INTO w VALUES (DEFAULT) RETURNING id) SELECT 1"]}',
                        '{"sql": ["ROLLBACK", "BEGIN", "INSERT INTO w VALUES (DEFAULT) RETURNING id", "COMMIT"]}',
                        '{"done": true, "answer": "made"}'])

        class Server:
            def __init__(self, **kw):
                pass

            def sql(self, s):
                events.append(s.split(" ")[0])
                return {"ok": False, "error": "refused"} if s.startswith("WITH") else {"ok": True, "result": []}

            def close(self):
                pass

        class Seqs:
            def __init__(self, admin, db):
                self.n = 0

            def values(self):
                events.append("read")
                return {"w_id_seq": (self.n, 1)}

            def set_back(self, before):
                events.append(f"set back to {before['w_id_seq'][0]}")

            def close(self):
                pass

        agent = TA.TestAgent(title="T", schema_path=Path("s"), rules_path=Path("r"), documentation="D",
                             call=lambda prompt, system, effort: (next(answers), {}))
        with mock.patch.object(TA, "CopyServer", Server), mock.patch.object(TA, "Sequences", Seqs):
            got = agent.solve(admin="", user_password=None, db="copy", user="1", request="r", name="c")
        # read before each transaction; the ROLLBACK gives back what the refused statement's transaction drew
        self.assertEqual(events, ["read", "BEGIN", "WITH", "ROLLBACK", "set back to 0", "read", "BEGIN", "INSERT",
                                  "COMMIT"])
        self.assertEqual(got["committed"], ["BEGIN", "INSERT INTO w VALUES (DEFAULT) RETURNING id", "COMMIT"])


class Prompt(unittest.TestCase):
    def test_the_agent_reads_the_request_and_what_came_back(self):
        p = TA.prompt_text("Rename tag x to y.", [{"sql": "UPDATE t SET a = 1", "outcome": "refused", "error": "t.A2"}])
        self.assertIn("Rename tag x to y.", p)
        self.assertIn("t.A2", p)
        self.assertIn("(nothing yet)", TA.prompt_text("r", []))
        self.assertIn("documentation for agents:\n\nDOC", TA.system_text("Heart", "DOC"))


if __name__ == "__main__":
    unittest.main()
