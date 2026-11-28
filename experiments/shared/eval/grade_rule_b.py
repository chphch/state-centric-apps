"""grade.py with rule B on every change request (README.md §채점; task-tree SP.55.2, @user 2026-11-01).

The frozen grade.py checks that a change's run added no more of the person's items than the reference change adds
only when the reference change adds some (its rule B). On a change request whose reference change adds none, a run
that also adds items the request does not ask for passes whenever the checks hold, because the app's touched() leaves
new items out (the checks look at the items the request asks for). Here rule B holds on every change request: a run
the frozen grading finds correct that added more items than the reference change adds is incorrect, with the frozen
record's form (compared.rule "B", added_tasks, reference_adds) and its reason. Nothing else changes: the frozen
functions grade every run, and this only turns a correct record incorrect.

An added item that holds only items that were there before (a new parent grouping the person's own, such as a "Done"
to-do holding the six finished ones) is the shape rule A takes as correct, and the checks accept it as a group's
subtask form; it is not counted unless count_parents is set (the record names it in parents_of_own).

The items are what grade.py reads as to-dos: the app module's _rows(tables)["tasks"] (or its .tasksorg's), keyed as
the rows' "parent" values name them, and the reference change's count runs its statements through the module's
reopen() (grade.py reference_added). An app folder gives its items in that form (../run.py, what an app's folder
gives); an app whose items have no parent has no such parents.

    python3 grade_rule_b.py [--count-parents] --app <app folder> --runs <dir> [grade.py's other arguments]
regrade_fixed.py --rule-b-all [--count-parents] puts the same rule on its re-grading.
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import grade  # the frozen grading

JudgeChange = Callable[[ModuleType, dict[str, Any], Path, str, Path], dict[str, Any]]


def parents_of_own(before: dict[Any, dict[str, Any]], after: dict[Any, dict[str, Any]]) -> set[Any]:
    """The items added between `before` and `after` (rows by key) that hold at least one item and only items that
    were there before."""
    children: dict[Any, list[Any]] = {}
    for key, row in after.items():
        if row.get("parent"):
            children.setdefault(row["parent"], []).append(key)
    return {k for k in set(after) - set(before) if children.get(k) and all(c in before for c in children[k])}


def rule_b_everywhere(frozen: JudgeChange, count_parents: bool = False) -> JudgeChange:
    """grade.judge_change with rule B on every change request."""
    def judge_change(app: ModuleType, request: dict[str, Any], run_dir: Path, arm: str, work: Path) -> dict[str, Any]:
        out = frozen(app, request, run_dir, arm, work)
        if out["verdict"] != "correct" or not (out.get("compared") or {}).get("added"):
            return out
        start, end = app.end_tables(run_dir, arm, work)
        rows = grade._tasksorg(app)._rows
        before, after = rows(start)["tasks"], rows(end)["tasks"]
        added = sorted(set(after) - set(before), key=str)
        parents = set() if count_parents else parents_of_own(before, after)
        counted = [k for k in added if k not in parents]
        adds = grade.reference_added(app, request["cid"], start, app.utc_text(grade.request_time(request)), work)
        if len(counted) <= adds:
            return out
        names = [after[k].get("title") for k in added]
        held = {"parents_of_own": [after[k].get("title") for k in added if k in parents]} if parents else {}
        return {**out, "verdict": "incorrect",
                "reason": f"it added {len(counted)} to-dos; the reference change adds {adds}",
                "compared": {**out["compared"], "rule": "B", "added_tasks": names, "reference_adds": adds, **held}}
    judge_change.frozen = frozen  # type: ignore[attr-defined]
    return judge_change


def install(count_parents: bool = False) -> None:
    """Grade with rule B on every change request from here on (grade.grade_one calls grade.judge_change)."""
    if not hasattr(grade.judge_change, "frozen"):
        grade.judge_change = rule_b_everywhere(grade.judge_change, count_parents)  # type: ignore[assignment]


if __name__ == "__main__":
    count = "--count-parents" in sys.argv
    if count:
        sys.argv.remove("--count-parents")
    install(count)
    grade.main()
