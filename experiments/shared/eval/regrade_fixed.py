"""Grade a graded run folder again with the grading's mistakes fixed, after the results and not pre-registered
(../../REQUIREMENTS.md §논문 서술, the line on Figures 7 and 8, @user 2026-10-30): the frozen grade.py's functions on
corrected inputs, with two rules for what a run changed, the same for every arm.

The corrected inputs are what ../archived/feature_expansion/pipeline/grading_fixes.py builds and checks (hypothesis 2: the
release's checks, given as H2_CHECKS, and its requests with fixed answers) and the questions whose runs may change some
to-dos (--ask-allow: {cid: [touched keys]}). The two rules leave out of what a run changed (app.py touched) what the
person does not see change:
  - the default list for new tasks (app_settings:p_default_list), when it was empty or named a list the user cannot
    write to and ends naming the list the app takes then, the first one the user can write to by name: the app writes
    that value itself when it files a new top-level task (state schema tasks.C2), and new tasks go to the same list;
  - a to-do whose rows the person sees are the same before and after, its own row and every row that belongs to it,
    compared by the values the person sets and the links (app.py _kept): the app replaces a list link when a to-do
    moves (TaskMover.moveCaldavTask), so a to-do moved away and back has new rows that read the same.
A question's answer that code cannot read was read by `claude -p` in the first grading; that reading is kept when no
fix touches the request (--changed lists those a fix touches), and the record keeps the first verdict, so
grade.py --judge-only reads again only the answers of the requests a fix touches.
--rule-b-all also holds rule B on every change request (grade_rule_b.py; task-tree SP.55.2, @user 2026-11-01): a
run that added more to-dos than the reference change adds is incorrect also when the reference change adds none, not
counting a new parent that holds only the person's own to-dos unless --count-parents. Without it the grading is the
one the reported fixed numbers of 2026-10-30 came from.

    python3 regrade_fixed.py --app <app folder> --runs <graded folder> --requests <jsonl> --out <folder> \
        [--ask-allow <json>] [--changed <json>] [--first <grades.jsonl>] [--workers 32] [--rule-b-all [--count-parents]]
Hypothesis 2: --app ../../archived/feature_expansion/pipeline/h2app with H2_APP, H2_USERDB, H2_CHECKS (the corrected checks)
and H2_PROMPTS set as for its grading. Hypothesis 1: --app ../../conversion/tasksorg. Writes <out>/grades.jsonl in
grade.py's record order and form. REGRADE_NO_RULES=1 with the frozen inputs grades as grade.py does, a control that
the machine changes no verdict.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import string
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import grade  # noqa: E402  (the frozen grading)
import grade_rule_b
from runner import load_app  # noqa: E402

_APP: Any = None
_REQUESTS: dict[str, dict[str, Any]] = {}
_ASK_ALLOW: dict[str, list[str]] = {}
_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def read_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _default_list_taken(rows: dict[str, dict[Any, dict[str, Any]]]) -> str | None:
    """The list the app files a new top-level task in when the default list names none it can use: the first list
    the user can write to (cdl_access not 2), by name compared as SQLite's NOCASE does (tasks.C2)."""
    lists = [r for r in rows["caldav_lists"].values() if r.get("cdl_access") != 2]
    if not lists:
        return None
    return min(lists, key=lambda r: ((r.get("cdl_name") or "").translate(_ASCII_LOWER), str(r.get("cdl_uuid"))))["cdl_uuid"]


def _names_writable(value: Any, rows: dict[str, dict[Any, dict[str, Any]]]) -> bool:
    if not isinstance(value, str) or value[:2] not in ("3:", "4:"):
        return False
    return any(r.get("cdl_uuid") == value[2:] and r.get("cdl_access") != 2 for r in rows["caldav_lists"].values())


def neutral_default_list(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """The default list changed only as the app's own filing of a new top-level task changes it."""
    old = (a.get("app_settings", {}).get("p_default_list") or {}).get("value")
    new = (b.get("app_settings", {}).get("p_default_list") or {}).get("value")
    if _names_writable(old, a):
        return False
    taken = _default_list_taken(b)
    return taken is not None and new in (f"4:{taken}", f"3:{taken}")


def _seen(mod: Any, rows: dict[str, Any], task: int) -> list[Any]:
    """What the person sees of a to-do: its row and the rows that belong to it, by the values they set and the links."""
    by_key = {(k, r[k]): r["_id"] for r in rows["tasks"].values() for k in ("_id", "remoteId") if r.get(k) is not None}
    seen = []
    for table in mod.exoapp.visible_tables():
        for row in rows[table].values():
            if (table == "tasks" and row["_id"] == task) or (table != "tasks" and mod._owner(table, row, by_key) == f"task:{task}"):
                seen.append((table, sorted((c, repr(v)) for c, v in row.items() if mod._kept(table, c))))
    return sorted(seen)


def _touched(frozen: Any, mod: Any) -> Any:
    def touched(before: Path, after: Path) -> dict[str, str]:
        out = frozen(before, after)
        if not out:
            return out
        a, b = mod._rows(before), mod._rows(after)
        if "app_settings:p_default_list" in out and neutral_default_list(a, b):
            out = {k: v for k, v in out.items() if k != "app_settings:p_default_list"}
        for key in [k for k in out if k.startswith("task:")]:
            task = int(key.split(":")[1])
            if task in a["tasks"] and task in b["tasks"] and _seen(mod, a, task) == _seen(mod, b, task):
                out = {k: v for k, v in out.items() if k != key}
        return out
    return touched


def _change(frozen: Any) -> Any:
    def change(run_dir: Path, arm: str, work: Path) -> dict[str, Any]:
        out = frozen(run_dir, arm, work)
        allowed = _ASK_ALLOW.get(run_dir.parent.name)
        if out and allowed:
            start, end = _APP.end_tables(run_dir, arm, work)
            seen = _APP.touched(start, end)
            if seen and set(seen) <= set(allowed):
                return {}
        return out
    return change


def _init(app_path: str, requests: dict[str, dict[str, Any]], ask_allow: dict[str, list[str]], env: dict[str, str],
          rule_b_all: bool = False, count_parents: bool = False) -> None:
    global _APP, _REQUESTS, _ASK_ALLOW
    os.environ.update(env)
    _APP, _REQUESTS, _ASK_ALLOW = load_app(Path(app_path)), requests, ask_allow
    mod = grade._tasksorg(_APP)
    if os.environ.get("REGRADE_NO_RULES") != "1":  # 1: the frozen grading as it is, a control for this machine
        _APP.touched = _touched(_APP.touched, mod)
        _APP.change = _change(_APP.change)
    if rule_b_all:
        grade_rule_b.install(count_parents)
    os.environ["TZ"] = str(_APP.ZONE)  # as grade.grade sets it
    time.tzset()


def _one(path: str) -> dict[str, Any]:
    return grade.grade_one(_APP, Path(path), _REQUESTS)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--app", type=Path, required=True)
    ap.add_argument("--runs", type=Path, required=True, help="the graded folder: <arm>/<cid>/seed<n>/run.json and grades.jsonl")
    ap.add_argument("--requests", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--ask-allow", type=Path)
    ap.add_argument("--changed", type=Path)
    ap.add_argument("--first", type=Path, help="the first grading with its claude -p readings (default <runs>/grades.jsonl)")
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--rule-b-all", action="store_true", help="rule B on every change request (grade_rule_b.py)")
    ap.add_argument("--count-parents", action="store_true", help="with --rule-b-all, count a new parent of own to-dos")
    a = ap.parse_args()
    if a.rule_b_all and os.environ.get("REGRADE_NO_RULES") == "1":
        ap.error("REGRADE_NO_RULES=1 is the frozen grading's control; --rule-b-all adds a rule to it")
    if a.count_parents and not a.rule_b_all:
        ap.error("--count-parents goes with --rule-b-all")
    a.out.mkdir(parents=True, exist_ok=True)
    requests = {r["cid"]: r for r in read_rows(a.requests)}
    ask_allow = json.loads(a.ask_allow.read_text()) if a.ask_allow else {}
    changed = set(json.loads(a.changed.read_text())) if a.changed else set()
    env = {k: os.environ[k] for k in ("H2_APP", "H2_USERDB", "H2_CHECKS", "H2_PROMPTS", "TMPDIR", "REGRADE_NO_RULES")
           if k in os.environ}
    paths = sorted(a.runs.glob("*/*/seed*/run.json"))
    with ProcessPoolExecutor(max_workers=a.workers, mp_context=multiprocessing.get_context("spawn"), initializer=_init,
                             initargs=(str(a.app), requests, ask_allow, env, a.rule_b_all, a.count_parents)) as pool:
        records = list(pool.map(_one, map(str, paths), chunksize=4))
    first = {(r["cid"], r["arm"], r["seed"]): r for r in read_rows(a.first or a.runs / "grades.jsonl")}
    kept = 0
    for i, r in enumerate(records):
        old = first.get((r["cid"], r["arm"], r["seed"]))
        if (r.get("unread") and old and old.get("judge") and r["cid"] not in changed
                and r.get("code_verdict") == old.get("code_verdict") and r.get("answer") == old.get("answer")):
            records[i] = {**r, "verdict": old["verdict"], "reason": old["reason"], "judge": old["judge"],
                          "compared": old.get("compared", r.get("compared"))}
            kept += 1
    grade.write_grades(a.out, records)
    print(f"{len(records)} runs graded again; {kept} answers read by claude -p kept -> {a.out / 'grades.jsonl'}")


if __name__ == "__main__":
    main()
