"""The developer's seat in steps 1 and 2 (README.md, section 과정, the developer's reviews): the questions the process
asks there, and the developer-role LLM that answers them in the second experiment (REQUIREMENTS.md §평가, the second
experiment's line: @user 2026-11-28).

A developer is a function developer(question, context) -> answer:

    question  {"step": 1 | 2, "kind": one of QUESTIONS, "question": the question in words, "evidence": what the process
              gathered for it, "answer_form": the JSON the answer takes}
    context   {"report": the report, "state_spec", "documentation", "translated_rules": the app's texts as they are
              now, "calls": the process's calls.Calls, so a model-backed developer's calls are in the diagnosis}
    answer    the JSON of answer_form; "by" in it names who answered (default "developer")

    checks_right  step 1: do the checks say what the app should have done? {"right", "checks" (corrected), "why"}
    promised      step 1: is the expected result one the app promises? {"promised", "why"}
    must_hold     step 1: must the app hold a fact no column holds? {"must_hold", "why"}
    meant         step 2: is a rule's sentence, left after the tests, what you meant? {"meant", "why"}
    schema_meant  step 2: is the state schema's item, left after the tests, what you meant? {"meant", "why"}
    which_rule    step 2: no sentence requires refusing the write the user expected refused: which rule's sentence do
                  you change, or is a new rule needed? {"rule", "new_rule", "why"}

Seat keeps every question with its answer and who gave it (developer, llm, or the default when there is no
developer or its answer does not fit the form) for the diagnosis' `developer`.

llm(question, context) is the developer-role LLM: one call (calls.py `developer`, claude-opus-5-5 at high) per question.
It sees the report, with the expected result given as what the app must do (as both conditions' coding agents are
told), the state spec, the state documentation and the translated rules as they are now, and the evidence the process
gathered for that question. It never sees a bug-free version of the app, the original app's code or the user stories:
the developer's own intent is what the process asks for, and showing what stands in for it would hand the process
condition information close to the answer (REQUIREMENTS.md, the line above).
"""
from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

QUESTIONS = ("checks_right", "promised", "must_hold", "meant", "schema_meant", "which_rule")
FORMS = {
    "checks_right": '{"right": true | false, "checks": [the corrected checks, in the form of the checks shown, only '
                    'when they are not right], "why": "<one or two sentences>"}',
    "promised": '{"promised": true | false, "why": "<one or two sentences>"}',
    "must_hold": '{"must_hold": true | false, "why": "<one or two sentences>"}',
    "meant": '{"meant": true | false, "why": "<one or two sentences>"}',
    "schema_meant": '{"meant": true | false, "why": "<one or two sentences>"}',
    "which_rule": '{"rule": "<the id of the one rule whose sentence you change>" or null, "new_rule": true | false, '
                  '"why": "<one or two sentences>"}',
}
Developer = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]


def fits(kind: str, answer: Any) -> bool:
    if not isinstance(answer, dict):
        return False
    if kind == "checks_right":
        return isinstance(answer.get("right"), bool) and (answer["right"] or isinstance(answer.get("checks"), list))
    if kind == "which_rule":
        return (answer.get("rule") is None or isinstance(answer.get("rule"), str)) and (
            answer.get("rule") is not None or answer.get("new_rule") is True)
    key = {"promised": "promised", "must_hold": "must_hold", "meant": "meant", "schema_meant": "meant"}[kind]
    return isinstance(answer.get(key), bool)


class Seat:
    """The developer's seat of one diagnosis."""

    def __init__(self, developer: Developer | None, context: dict[str, Any]):
        self.developer, self.context = developer, context
        self.entries: list[dict[str, Any]] = []

    @property
    def active(self) -> bool:
        return self.developer is not None

    def ask(self, step: int, kind: str, question: str, evidence: Any, default: str) -> dict[str, Any] | None:
        """The developer's answer, or None (and `default` written as the answer) when there is no developer or its
        answer does not fit the question's form."""
        entry: dict[str, Any] = {"step": step, "kind": kind, "question": question}
        answer = None
        if self.developer is not None:
            q = {"step": step, "kind": kind, "question": question, "evidence": evidence, "answer_form": FORMS[kind]}
            try:
                answer = self.developer(q, self.context)
            except Exception as e:  # noqa: BLE001 - a developer that fails leaves the default
                entry["error"] = f"{type(e).__name__}: {e}"[:300]
                answer = None
            if answer is not None and not fits(kind, answer):
                entry["error"] = f"the answer does not fit {FORMS[kind]}: {json.dumps(answer, default=str)[:300]}"
                answer = None
        if answer is None:
            entry.update(answer=default, by="default")
        else:
            entry.update(answer={k: v for k, v in answer.items() if k != "by"}, by=str(answer.get("by") or
                                                                                    "developer"))
        self.entries.append(entry)
        return answer


# ── the app's texts the developer-role LLM reads ─────────────────────────────────────────────────────────────────
def rules_text(rules: Any) -> str:
    """The translated rules as JSON: each rule's SQL by its id, and the SQL functions' source."""
    out: dict[str, Any] = {}
    for d in (rules.read, rules.write, rules.triggers, rules.constraints):
        for rid, rule in d.items():
            out[rid] = dataclasses.asdict(rule)
    return json.dumps({"rules": out, "functions": rules.functions}, ensure_ascii=False, indent=1, default=str)


def rule_entry(rules: Any, rid: str) -> Any:
    for d in (rules.read, rules.write, rules.triggers, rules.constraints):
        if rid in d:
            return dataclasses.asdict(d[rid])
    return None


def context_of(report: dict[str, Any], schema: Any, rules: Any, documentation: str | None, calls: Any,
               texts: dict[str, str] | None = None) -> dict[str, Any]:
    """What a developer is given besides each question. `texts` gives the app's files as the experiment's coding
    agents receive them (state_spec, translated_rules, documentation); without it they are read from the schema's
    file and the rules."""
    texts = dict(texts or {})
    if "state_spec" not in texts and getattr(schema, "path", None) and Path(schema.path).is_file():
        texts["state_spec"] = Path(schema.path).read_text(encoding="utf-8")
    texts.setdefault("translated_rules", rules_text(rules))
    if documentation is not None:
        texts.setdefault("documentation", documentation)
    return {"report": report, "state_spec": texts.get("state_spec"), "translated_rules": texts["translated_rules"],
            "documentation": texts.get("documentation"), "calls": calls}


# ── the developer-role LLM ───────────────────────────────────────────────────────────────────────────────────────
def report_for_developer(report: dict[str, Any]) -> str:
    lines = [f"Request (user {report.get('user')}, at {report.get('at')}): {report.get('request')}"]
    if report.get("answer"):
        lines.append(f"The agent's answer to the user: {report['answer']}")
    lines += [f"What the user saw: {report.get('actual')}",
              f"What the app must do (the user's expected result): {report.get('expected')}"]
    return "\n".join(lines)


def llm(question: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """The developer-role LLM (module docstring): one call per question."""
    calls = context["calls"]
    app = "\n\n".join([
        "# The app's files, as they are now",
        "## The state spec", context.get("state_spec") or "(not available)",
        "## The translated rules (each rule's sentence turned into SQL)", context.get("translated_rules") or "",
        "## The state documentation (what the user's agent reads)", context.get("documentation") or "(not available)"])
    prompt = "\n\n".join([
        "## The report", report_for_developer(context["report"]),
        f"## The question (step {question['step']} of the debugging process)", question["question"],
        "## What the process found for this question",
        json.dumps(question["evidence"], ensure_ascii=False, indent=1, default=str),
        "## Your answer", f"Answer one JSON object and nothing else: {question['answer_form']}"])
    answer = calls.ask("developer", prompt, system_extra=app, cache=True)
    if isinstance(answer, dict):
        answer["by"] = "llm"
    return answer
