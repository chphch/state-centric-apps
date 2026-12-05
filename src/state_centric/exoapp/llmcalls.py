"""The generator's `claude -p` calls, through shared/eval's one-shot caller (../eval/llm.py: claude-opus-5-5,
--safe-mode, no tools, a neutral folder, an explicit --effort, and the code and CLI each call ran with). Three call
sites (README.md, "LLM 단계"; their row in ../eval/README.md, "`claude -p` 호출"):

    compile    writes one item's SQL from its sentence, the schema and the storage's tables (three tries)
    examples   writes a rule's or a change's example writes from the sentence and the schema, never any SQL
    basis      judges one sentence against the app code its basis cites

Every step takes `call`, a function (prompt, system, effort) -> (text, meta); the default is shared/eval's
claude(). Tests give a stand-in, so no step needs a model to be tried. Calls that do not depend on each other run
in a thread pool (run_all).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EVAL = Path(__file__).resolve().parents[1] / "eval"


def _eval_llm() -> Any:
    """experiments/shared/eval/llm.py, loaded by its path: a module named llm elsewhere on sys.path is not it."""
    name = "exoapp_eval_llm"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, EVAL / "llm.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


llm = _eval_llm()

MODEL = llm.MODEL
EFFORTS = llm.EFFORTS
# Each call site's effort; a step's caller may name another, which the call's record keeps. translate, rule_examples,
# confirm_unviolable and find_fix are the app builder's step 2 (../app_builder/rule_checker.py: 2a, 2b, 2b's check of
# a claim that no write can break a rule, 2d), and explain_failure tells the developer each failed example of a rule that
# still fails, in words (2e); case_writer writes a port's twin cases from the app's API
# (../app_builder/case_writer.py), test_agent solves a case's request on the port (../app_builder/test_agent.py) and
# twin_triage is step 4's finding what to fix after the twin copies differ (../app_builder/runtime_tester.py: 4e);
# api_writes writes, in step 1 of a port, the API write that each operation runs once on the original app
# (../app_builder/api_writes.py), apart from step 4's cases. Step 4 of an app built from user stories
# (../app_builder/story_tester.py): story_criteria writes a story's acceptance criteria from the story alone,
# story_tests turns a criterion into test code from the state spec, answer_read reads an agent's answer that code
# could not compare, value_read reads a check's value that code could not compare with the words it must say, and
# story_triage finds what to fix after a criterion fails.
EFFORT = {"compile": "high", "examples": "high", "basis": "high", "translate": "high", "rule_examples": "high",
          "confirm_unviolable": "high", "find_fix": "high", "case_writer": "high", "test_agent": "high",
          "twin_triage": "high", "api_writes": "high", "story_criteria": "high", "story_tests": "high",
          "answer_read": "high", "value_read": "high", "story_triage": "high",
          "explain_failure": "high"}

Call = Callable[[str, str, str], tuple[str, dict[str, Any]]]


def claude(prompt: str, system: str, effort: str) -> tuple[str, dict[str, Any]]:
    """shared/eval's isolated call (llm.claude)."""
    return llm.claude(prompt, system, effort=effort)


def claude_uncached(prompt: str, system: str, effort: str) -> tuple[str, dict[str, Any]]:
    """The same call with prompt caching off (llm.claude cache=False): for a prompt no other call shares, which
    would otherwise be written to the cache at twice the plain input price and never read back."""
    return llm.claude(prompt, system, effort=effort, cache=False)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def parse_json(text: str) -> Any:
    return llm.parse_json(text)


@dataclass
class Job:
    key: Any
    prompt: str
    system: str
    effort: str
    call: Call | None = None  # this job's caller instead of run_all's (claude_uncached for an unshared prompt)


@dataclass
class Answer:
    key: Any
    text: str | None
    meta: dict[str, Any]
    error: str | None
    prompt_sha256: str
    system_sha256: str


def run_all(jobs: list[Job], call: Call = claude, workers: int = 6) -> list[Answer]:
    """Each job's answer, in the jobs' order; a call that fails gives its error instead of stopping the rest."""
    def one(job: Job) -> Answer:
        base = {"prompt_sha256": sha256(job.prompt), "system_sha256": sha256(job.system)}
        try:
            text, meta = (job.call or call)(job.prompt, job.system, job.effort)
            if not (text or "").strip():  # a call with no text failed, whatever the caller said
                return Answer(job.key, None, {**meta, "effort": meta.get("effort", job.effort)},
                              "EmptyAnswer: the call returned no text", **base)
            return Answer(job.key, text, {**meta, "effort": meta.get("effort", job.effort)}, None, **base)
        except Exception as e:  # noqa: BLE001 - one failed call is a recorded outcome, not the step's end
            return Answer(job.key, None, {"effort": job.effort}, f"{type(e).__name__}: {e}", **base)

    if workers <= 1 or len(jobs) <= 1:
        return [one(j) for j in jobs]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, jobs))


class PromptLog:
    """Each prompt and system text once, by its sha256, in a JSONL file beside the artifact: what a call saw, for
    whoever runs it again."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.seen: set[str] = set()
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.seen.add(json.loads(line)["sha256"])

    def add(self, text: str) -> str:
        digest = sha256(text)
        if digest not in self.seen:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"sha256": digest, "text": text}, ensure_ascii=False) + "\n")
            self.seen.add(digest)
        return digest
