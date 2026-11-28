"""The report (신고) of a bug and what is derived from a failed run: the shape of the difference between what the user got
and what they expected (../shared/debugging/README.md §이 문서에서 쓰는 말, 여섯), and the report as the coding agent reads it
(README §이 문서에서 쓰는 말, 신고: the request with who and when, what the user saw, what they expected, the start state).
The report holds nothing that names the bug."""
from __future__ import annotations

from typing import Any

from .backend import norm_rows


def shape(cand: dict[str, Any], failed: dict[str, Any], clean_run: dict[str, Any] | None) -> str:
    """The shape of the difference of a failed run, from the six of the debugging README.

    - a question (expected answer, no check) with a wrong answer: "wrong answer"
    - a write whose statements the app took where the clean run was refused, or refused where it took: "accept-refuse
      reversed" (for a request the app must refuse: the failed run changed the state and the clean one was refused)
    - otherwise the first check that differs from what was expected: extra rows are an "unexpected change", missing rows
      a "missing change", the same number of rows with other values a "wrong value"
    - a request about what the app does outside the database (kind "external"): "outside result differs"
    """
    exp = cand.get("expected") or {}
    if cand.get("kind") == "external":
        return "outside result differs"
    checks = exp.get("checks") or []
    if exp.get("answer") is not None and not checks:
        return "wrong answer"
    taken = lambda r: sum(1 for s in (r.get("outcomes") or r.get("statements") or []) if isinstance(s, dict)  # noqa: E731
                          and s.get("outcome") == "taken")
    refused = lambda r: sum(1 for s in (r.get("outcomes") or r.get("statements") or []) if isinstance(s, dict)  # noqa: E731
                            and s.get("outcome") == "refused")
    if clean_run is not None:
        if cand.get("kind") == "refuse" and failed.get("state_hash") != failed.get("start_hash") \
                and refused(clean_run) > refused(failed):
            return "accept-refuse reversed"
        if cand.get("kind") != "refuse" and refused(failed) > refused(clean_run):
            return "accept-refuse reversed"
    if exp.get("unchanged") and failed.get("state_hash") != failed.get("start_hash"):
        return "unexpected change"
    for want, rows in zip(checks, failed.get("check_rows") or []):
        w, g = norm_rows(want.get("rows")), norm_rows(rows)
        if w == g:
            continue
        if len(g) > len(w) and all(r in g for r in w):
            return "unexpected change"
        if len(g) < len(w) and all(r in w for r in g):
            return "missing change"
        return "wrong value"
    if exp.get("answer") is not None:
        return "wrong answer"
    return "missing change" if taken(failed) == 0 else "wrong value"


def actual_result(cand: dict[str, Any], failed: dict[str, Any]) -> dict[str, Any]:
    """What the user got from the failed run: the agent's answer and what each of the expected checks read at the end
    (the user's own view of the end state; not the statements, which are in the trace)."""
    checks = []
    for want, rows in zip((cand.get("expected") or {}).get("checks") or [], failed.get("check_rows") or []):
        checks.append({"sql": want["sql"], "rows": rows})
    return {"answer": failed.get("answer"), "checks": checks,
            "state_changed": failed.get("state_hash") != failed.get("start_hash")}


def make_report(cand: dict[str, Any], failed: dict[str, Any], clean_run: dict[str, Any] | None, *, bug_id: str,
                initial: str | None) -> dict[str, Any]:
    return {"id": bug_id, "user": cand["user"], "when": cand["now"], "request": cand["request"],
            "expected": cand["expected"], "actual": actual_result(cand, failed), "initial": initial,
            "shape": shape(cand, failed, clean_run), "candidate": cand["id"]}


def render(report: dict[str, Any]) -> str:
    """The report as the coding agent reads it (report.md): no shape, no candidate id, nothing that names the bug."""
    exp, act = report["expected"], report["actual"]
    lines = [f"# Report {report['id']}", "",
             f"User `{report['user']}` asked their agent at {report['when']}:", "", f"> {report['request']}", "",
             "## What the user saw", ""]
    if act.get("answer"):
        lines += [f"The agent answered: {act['answer']}", ""]
    for c in act.get("checks", []):
        lines += [f"Reading the data afterwards with `{c['sql']}` gave:", "", "```json",
                  _rows(c["rows"]), "```", ""]
    if exp.get("unchanged") is True:
        lines += ["The user's data " + ("changed." if act.get("state_changed") else "did not change."), ""]
    lines += ["## What the user expected", ""]
    if exp.get("answer") is not None:
        lines += [f"The answer: {exp['answer']}", ""]
    for c in exp.get("checks", []):
        lines += [f"Reading the data afterwards with `{c['sql']}` should give:", "", "```json", _rows(c["rows"]),
                  "```", ""]
    if exp.get("unchanged"):
        lines += ["The user's data should not change.", ""]
    return "\n".join(lines)


def _rows(rows: Any) -> str:
    import json
    return json.dumps(rows, ensure_ascii=False, indent=1, default=str)
