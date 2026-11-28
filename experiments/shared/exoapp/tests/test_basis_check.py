"""Tests of the basis check's sentences, prompts and calls (basis.targets, basis.prompt, basis.check) with a
stand-in call, so no model is needed: every sentence of the new format that carries a basis is judged once; a call
sees the instructions and the cited code as its system prompt and the sentence alone as its prompt; sentences that
cite the same code share the system prompt and all but the first of them run after it, so they can read it from the
cache; a sentence whose code no other cites runs through the uncached caller. Standard library only:

    python3 -m unittest discover -s experiments/shared/exoapp/tests -p 'test_basis_check.py' -v
"""
from __future__ import annotations

import json
import sys
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
from exoapp import basis  # noqa: E402
from exoapp import schema as S  # noqa: E402

NOTEBOOK = HERE / "fixtures" / "notebook"
SCHEMA = NOTEBOOK / "test-2.md"
REPO = NOTEBOOK / "app"


class Recorder:
    """A stand-in for a `claude -p` caller: answers agree, or refute for the ids in `refute`, and records each call
    with the caller's name, in the order the calls ran."""

    def __init__(self, name: str, log: list[tuple[str, str, str]], refute: set[str] = frozenset(),
                 lock: threading.Lock | None = None):
        self.name, self.log, self.refute = name, log, refute
        self.lock = lock or threading.Lock()

    def __call__(self, prompt: str, system: str, effort: str):
        sentence_id = next((i for i in self.refute if i in prompt), None)
        with self.lock:
            self.log.append((self.name, prompt, system))
        verdict = "refute" if sentence_id else "agree"
        return json.dumps({"verdict": verdict, "reason": "the code says so"}), {"usage": {}, "cost_usd": 0.0}


class Targets(unittest.TestCase):
    def test_every_text_with_a_basis_is_a_target_once(self):
        schema = S.load(SCHEMA)
        got = basis.targets(schema)
        self.assertEqual(len(got), sum(1 for t in schema.texts() if t.basis))
        self.assertEqual(len({t.id for t in got}), len(got))

    def test_state_rules_keep_their_own_ids_and_kind(self):
        got = {t.id: t.where for t in basis.targets(S.load(SCHEMA))}
        self.assertEqual(got["notes.A2"], "an access sentence of notebook.notes")
        self.assertEqual(got["notes.T1"], "a trigger of notebook.notes")
        self.assertEqual(got["notes.S1"], "a state constraint of notebook.notes")


class Prompt(unittest.TestCase):
    def test_the_system_holds_the_code_and_the_prompt_the_sentence_alone(self):
        text, system = basis.prompt("A note has a title.", "a state constraint of notebook.notes",
                                    [("src/notes.py#validate", "  1  def validate(n): ...")], "app", "v1")
        self.assertIn("A note has a title.", text)
        self.assertNotIn("def validate", text)
        self.assertIn("def validate", system)
        self.assertIn("the app's repository app at v1", system)
        self.assertNotIn("A note has a title.", system)

    def test_the_same_code_in_another_order_gives_the_same_system(self):
        a = [("x.py#f", "f"), ("y.py#g", "g")]
        self.assertEqual(basis.prompt("s", "w", a, "app", None)[1], basis.prompt("t", "v", a[::-1], "app", None)[1])


class Check(unittest.TestCase):
    def run_check(self, schema: S.StateSchema, refute: set[str] = frozenset()):
        log: list[tuple[str, str, str]] = []
        lock = threading.Lock()
        cached, uncached = Recorder("cached", log, refute, lock), Recorder("uncached", log, refute, lock)
        judgments: list[dict] = []
        summary = basis.check(schema, judgments, repo=REPO, tag=None, call=cached, uncached=uncached, workers=4)
        return summary, judgments, log

    def test_unshared_code_runs_uncached_and_judgments_keep_the_sentences_order(self):
        schema = S.load(SCHEMA)
        summary, judgments, log = self.run_check(schema)
        order = [t.id for t in basis.targets(schema)]
        called = [j["id"] for j in judgments if j["made_by"].get("call", 1) is not None]
        self.assertEqual(called, [i for i in order if i in set(called)])
        self.assertEqual(summary["calls"], len(log))
        self.assertEqual(summary["uncached"], sum(1 for name, _, _ in log if name == "uncached"))

    def test_a_shared_group_runs_its_first_call_before_the_rest(self):
        # notes.T2 cites the same code as notes.T1 here, so the two share a system prompt
        text = SCHEMA.read_text(encoding="utf-8").replace("src/notes.py#reopen", "src/notes.py#mark_done")
        schema = S.parse(text, path=SCHEMA)
        summary, judgments, log = self.run_check(schema)
        self.assertEqual(summary["shared_groups"], 1)
        self.assertEqual(summary["read_shared"], 1)
        shared = [(n, name) for n, (name, prompt, _) in enumerate(log) if "notes.T1" in prompt or "notes.T2" in prompt
                  or "is marked done" in prompt or "opened again" in prompt]
        self.assertEqual([name for _, name in shared], ["cached", "cached"])
        systems = [system for name, prompt, system in log if "mark_done" in system]
        self.assertEqual(len(set(systems)), 1)
        later_at = max(n for n, _ in shared)
        firsts_at = [n for n, (name, _, _) in enumerate(log) if name == "uncached"]
        self.assertTrue(all(n < later_at for n in firsts_at), "the shared group's second call runs after phase one")

    def test_a_refutation_is_open_and_a_rerun_calls_nothing(self):
        schema = S.load(SCHEMA)
        _, judgments, _ = self.run_check(schema, refute={"A note has a title"})
        refuted = [j for j in judgments if j["verdict"] == "refute"]
        self.assertEqual([j["id"] for j in refuted], ["notes.S1"])
        self.assertEqual(refuted[0]["resolution"], "open")
        log: list = []
        again = basis.check(schema, judgments, repo=REPO, tag=None, call=Recorder("c", log),
                            uncached=Recorder("u", log))
        self.assertEqual((again["calls"], log), (0, []))


if __name__ == "__main__":
    unittest.main()
