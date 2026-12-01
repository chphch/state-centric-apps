"""Grade one condition's runs of one app (../README.md §채점), the same code for the three conditions.

    python3 -I scripts/story_grade.py grade --app A --cond c1|c2|c3 --runs DIR --requests JSONL --checks JSONL
            --out runs/<app>-<cond>-<date> [--outside-expected JSONL] [--judge] [--workers 8] [--app-columns JSON]
            (--admin CONNINFO-FILE --start-db DB --base SCHEMAS | --start-json FILE)
    python3 -I scripts/story_grade.py judge-files [--check]   # prompts/answer_judge.<app>.json from the frozen file

A run is DIR/<cid>/seed<n>/{run.json, end/} (harness/state_runner.py, api_runner.py). Only the runs of the plan's seed
(analysis.json "seeds": one run per request, seed 100) are graded; a run folder of another seed is left out and
counted. It is graded as its request asks
(../../extended_app_success/README.md §채점 (5단계), shared/eval/grade.py's rules, on PostgreSQL end states):
  - a run that never called complete_task is "unfinished", one that finished with status "fail" is "declined";
  - ask: the answer read as one value of the expected form (shared/requests/scripts/values.py read) is the expected
    value, and the run changed nothing the person sees (no row differs from the start outside the tables the check
    file names for the request; a table the app changes on its own is in inputs/grading/ignore_tables.json);
  - a request that changes: each check's SELECT (the checks file, one SELECT per check of the request, written for
    this condition's tables; conditions c1 and c2 share one file) run on the run's end state gives the check's
    "after", and nothing outside the tables the checks file names changed; and, when the checks row has the
    reference change's "cells", the run changes no row of those tables the reference leaves (a row it updates or
    deletes may be changed), no column of a row the reference updates that the reference leaves, deletes no row the
    reference keeps, and adds rows only to a table the reference adds rows to (what the added rows hold is the
    SELECTs' to check) — cell_problems; a row the reference keeps that the run deletes and adds again, with the same
    values apart from its key and the columns the reference changes on it, counts as that row kept or updated
    (replaced);
  - in every comparison of what a run changed, the columns the app fills itself do not count (leave): the state
    spec's columns set by the app alone (its Owner and Delete declarations among them), which the frozen app's
    frozen/app_columns.json names (initial_state.py freeze, pool-template), and the columns of the per-app list
    inputs/grading/ignore_columns.json ({app: {table: {column: reason}}}), which a server keeps on its own outside the
    state spec (condition 1's). A row whose Delete column goes from empty to a time is a deleted row;
  - a request with a part outside the app (X): by its row of the outside-expected file (scripts/outside.py write),
    every receipt the row names was received by the stand-in (the run folder's standin.jsonl, harness/standin.py), or
    exactly `times` of it, and no call the row's "absent" names; a row {"none": true, "kind", "reason"} asks nothing of
    the stand-in (nothing has to happen outside now, the result is in the initial state, or the outside calls only
    read what the in-app result shows), so the request is graded on the state and the answer alone, and only a
    request that also asks or changes something may have one; a request that only does its outside part
    ("external") needs a row of another kind: {"kind": "lookup_shown", "answer": {type, options, value}} for a
    request that only looks something up outside the app and shows it, which is graded on the answer alone (the
    answer names every option, read as an ask request's answer is; nothing else is checked, and the stand-in is asked
    for nothing but that the calls "absent" names did not happen), and otherwise the receipts the stand-in must have
    received. A receipt matches a received call when every field it names is in the call with
    the same value (receipts.py: an object's keys within the call's, a list item by item in its order, a string by
    its lowercase words and digits, a number to two decimals);
  - the checks file's row says the app has no place for the request ("missing"), or has no row for a request that
    changes: the run fails, and says why.
What the agent says it did is not counted. An answer code cannot read as one value, from a run that changed nothing,
is read by the answer judge (shared/eval/grade.py judge(), the app category's answer_judge file, model and effort in
it) without the expected value, and code compares; every condition the same way. Two more readers settle what only
looks wrong to code, each only when that finding is all that is wrong with the run (results.md, the 2026-11-29 lines;
model and effort in each prompt file): a number answer that is not the expected value but is that value rounded to
the decimals it is written with (rounds_to: 1773.25 for 1773) goes to the precision reader
(prompts/precision_judge.json), which sees the expected value and says whether the difference is only rounding or
precision; a change whose every check gives its answer and which also changed what the reference change leaves (a
table outside `touched`, or cell_extras) goes to the extra-change reader (prompts/extra_change_judge.json), which sees
the request, the checks, each extra change with its values and the state spec's sections of those tables
(state_spec_for), and says for each change whether the request asked for it. A reader's call is made once per prompt:
its answer is kept in the calls file of --out and used again; so is the answer judge's reading of an answer it read
before (reused_readings: the same run, answer and judge file in --out's earlier grades_judge_calls.jsonl). A right answer to a question with two possible answers (two_choice:
an ask request whose answer is yes or no, or options with exactly two) goes to the guess reader (prompts/guess_judge.json), which reads
the run's conversation (causes.conversation) and says whether what the app returned decided the answer; a guessed or
assumed answer fails (../../REQUIREMENTS.md principle 4, the exception of 2026-11-30). code_verdict keeps code's
verdict, so the code-only count still counts such a run right. Condition 4 is graded as condition 2, on its checks. A request with a part outside the app
whose expected receipts are not written yet is graded "pending" (decided_by) and the aggregation refuses it.

grades.jsonl (one run a line), grades_judge_calls.jsonl (one answer-reading call a line), and what a failed run's
cause is (causes.py) are written in --out. The checks file's rows are {"cid", "sql": [one SELECT per check, in the
request's order], "touched": [table names the reference change may touch], "cells": {table: {"updated": {key:
[column]}, "deleted": [key], "added": n}} (the reference change's, for the tables with a primary key; a key is the
JSON text of its values' list), "missing": "<why the app has no place>"}.
Standard library, psycopg for PostgreSQL (casablanca's python3).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]  # experiments/story_success
SCRIPTS = Path(__file__).resolve().parent
EVAL = HERE.parent / "shared" / "eval"
sys.path.insert(0, str(SCRIPTS))
import endstate  # noqa: E402
import categories  # noqa: E402  (this folder's: the apps' words)
import receipts  # noqa: E402  (this folder's: when a received call matches an expected one)

sys.path.insert(0, str(EVAL))
import grade  # noqa: E402  (shared/eval/grade.py: the answer judge, values)
import values  # noqa: E402  (shared/requests/scripts/values.py, put on the path by grade.py)

# condition -> the key the figure's data file uses; condition 4 (README §조건 4) is graded as condition 2 is, on condition
# 2's check SELECTs, and scripts/condition4_aggregate.py reads its grades (it is not in the figure)
CONDS = {"c1": "api", "c2": "same", "c3": "random", "c4": "rules-as-text"}
ARM = {"c1": "api", "c2": "state", "c3": "state-extended", "c4": "state-rules-as-text"}
SEEDS = tuple(json.loads((HERE / "analysis.json").read_text(encoding="utf-8"))["seeds"])  # the plan's: (100,)
IGNORE = HERE / "inputs" / "grading" / "ignore_tables.json"
IGNORE_COLUMNS = HERE / "inputs" / "grading" / "ignore_columns.json"  # {app: {table: {column: reason}}}
JUDGE_DIR = HERE / "prompts"
FROZEN_JUDGE = EVAL / "answer_judge.json"
PRECISION_JUDGE = JUDGE_DIR / "precision_judge.json"  # a number that is the expected one rounded: is it the same?
EXTRA_JUDGE = JUDGE_DIR / "extra_change_judge.json"  # a run that passed its checks and changed more: asked for?
GUESS_JUDGE = JUDGE_DIR / "guess_judge.json"  # a right answer to a two-option question: read from the app or guessed?
SAID = "their to-do assistant"


# ── the answer judge of an app: the frozen file with the app category's name for the assistant ───────────────────
def judge_path(app: str) -> Path:
    return JUDGE_DIR / f"answer_judge.{app}.json"


def judge_text(app: str) -> str:
    frozen = FROZEN_JUDGE.read_text(encoding="utf-8")
    if frozen.count(SAID) != 1:
        raise SystemExit(f"{FROZEN_JUDGE.name} no longer names the assistant once as {SAID!r}")
    assistant = categories.WORDS[categories.NAME[app]]["ASSISTANT"]
    return frozen.replace(SAID, f"their {assistant}")


def judge_files(check: bool) -> int:
    bad = []
    for app in categories.NAME:
        path = judge_path(app)
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != judge_text(app):
                bad.append(path.name)
        else:
            path.write_text(judge_text(app), encoding="utf-8")
            print(f"{app}: {path.name}")
    if bad:
        print("not what the frozen answer judge gives: " + ", ".join(bad), file=sys.stderr)
    elif check:
        print("every app's answer judge is the frozen one with its assistant's name")
    return 1 if bad else 0


# ── outside-the-app receipts ─────────────────────────────────────────────────────────────────────────────────────
RESERVED = ("times",)  # a receipt's own keys, not fields of the call: how many times it must be received
LOOKUP_SHOWN = "lookup_shown"  # the kind of an outside_expected row of a request graded on its shown answer alone


def answer_graded(request: dict[str, Any], outside_row: dict[str, Any] | None) -> dict[str, Any] | None:
    """The answer spec a request done only outside the app is graded by (its outside_expected row's), else None."""
    if outside_row and outside_row.get("kind") == LOOKUP_SHOWN and request["cell"]["action"] == "external":
        return outside_row["answer"]
    return None


def with_answers(requests: dict[str, dict[str, Any]], outside: dict[str, dict]) -> dict[str, dict[str, Any]]:
    """The requests, a lookup that is graded on its shown answer carrying that answer as an ask request does."""
    return {c: ({**r, "answer": answer_graded(r, outside.get(c))} if answer_graded(r, outside.get(c)) else r)
            for c, r in requests.items()}


def receipt_matches(expected: dict[str, Any], received: dict[str, Any]) -> bool:
    """Every field the expected receipt names is in the received call with the same value (receipts.py, the rule the
    stand-in also picks its fixed values by)."""
    return receipts.matches({k: v for k, v in expected.items() if k not in RESERVED}, received)


def outside_verdict(row: dict[str, Any], received: list[dict[str, Any]]) -> tuple[list[str], dict[str, Any]]:
    """What is wrong with what the stand-in received, by the request's outside_expected row, and what was compared.
    A row with "none" asks nothing of the stand-in (the request is graded on the app's state and the answer); a
    receipt must match at least one received call, or exactly `times` of them; a call "absent" names must match none."""
    wrong: list[str] = []
    absent = [sum(receipt_matches(a, r) for r in received) for a in row.get("absent") or []]
    if any(absent):
        wrong.append("the stand-in received a call the request must not make")
    if row.get("none") or row.get("kind") == LOOKUP_SHOWN:
        return wrong, {"none": row.get("reason") or True, "received": len(received),
                       **({"absent": absent} if absent else {})}
    counts = [sum(receipt_matches(e, r) for r in received) for e in row.get("receipts") or []]
    ok = [n == e["times"] if e.get("times") else n >= 1 for e, n in zip(row.get("receipts") or [], counts)]
    if not row.get("receipts") or not all(ok):
        wrong.append("the stand-in did not receive every expected call")
    return wrong, {"expected": row.get("receipts"), "matched": ok, "counts": counts, "received": len(received),
                   **({"absent": absent} if absent else {})}


def read_jsonl(path: Path | None) -> list[dict[str, Any]]:
    if path is None or not Path(path).exists():
        return []
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


# ── what a run changed, cell by cell ─────────────────────────────────────────────────────────────────────────────
def leave_for(app_columns: dict[str, Any] | None, app: str | None) -> dict[str, Any]:
    """The columns a comparison of changed cells leaves out, per table, and each table's Delete column: the frozen
    app's app_columns ({"columns": {table: [column]}, "delete": {table: column}}, the state spec's columns set by the
    app alone) with the app's entries of IGNORE_COLUMNS added."""
    cols: dict[str, set[str]] = {t: set(c) for t, c in ((app_columns or {}).get("columns") or {}).items()}
    if app and IGNORE_COLUMNS.exists():
        for t, named in (json.loads(IGNORE_COLUMNS.read_text(encoding="utf-8")).get(app) or {}).items():
            cols.setdefault(t, set()).update(named)
    return {"columns": cols, "delete": dict((app_columns or {}).get("delete") or {})}


def run_changes(cells: dict[str, Any], leave: dict[str, Any] | None) -> dict[str, dict[str, Any] | None]:
    """What an end state changed (endstate's `cells`) once the columns `leave` names are left out: per table that still
    changed, {"updated": {key: [column]}, "deleted": [key], "added": [key], "key": [column], "deleted_rows": {key:
    row}, "added_rows": {key: row}} (the rows without the columns left out), a row whose Delete column went from empty
    to a value being deleted; None for a table without a primary key whose rows still differ (compared by table
    only)."""
    leave = leave or {"columns": {}, "delete": {}}
    out: dict[str, dict[str, Any] | None] = {}
    for t, c in cells.items():
        gone = leave["columns"].get(t, set())
        if not c.get("key"):
            def kept(r: dict[str, Any]) -> str:
                return json.dumps({k: v for k, v in r.items() if k not in gone}, sort_keys=True, default=str)
            a = [kept(r) for r in c.get("removed") or []]
            b = [kept(r) for r in c.get("added") or []]
            if sorted(a) != sorted(b):
                out[t] = None
            continue
        delete = leave["delete"].get(t)
        updated: dict[str, list[str]] = {}
        deleted = list(c.get("deleted") or [])
        for k, cols in (c.get("updated") or {}).items():
            if delete and delete in cols and cols[delete][0] is None and cols[delete][1] is not None:
                deleted.append(k)
                continue
            left = sorted(col for col in cols if col not in gone)
            if left:
                updated[k] = left
        added = list(c.get("added") or [])
        if updated or deleted or added:
            def without(rows: dict[str, Any]) -> dict[str, Any]:
                return {k: {col: v for col, v in r.items() if col not in gone} for k, r in (rows or {}).items()}
            out[t] = {"updated": updated, "deleted": sorted(deleted), "added": added, "key": list(c.get("key") or []),
                      "deleted_rows": without(c.get("deleted_rows")), "added_rows": without(c.get("added_rows"))}
    return out


def reference_cells(changes: dict[str, dict[str, Any] | None]) -> dict[str, Any]:
    """The checks row's "cells": the reference change's run_changes, kept for the tables with a primary key."""
    return {t: {"updated": c["updated"], "deleted": c["deleted"], "added": len(c["added"])}
            for t, c in sorted(changes.items()) if c is not None}


def replaced(c: dict[str, Any], r: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The rows of one table that the run deleted and added again (module docstring): a deleted row the reference
    keeps and an added row are paired when they hold the same values apart from the key and the columns the reference
    changes on that row (none, for a row it leaves). (The deleted keys paired, the added keys they took.)"""
    pool = dict(c.get("added_rows") or {})
    paired, used = [], []
    for k in c["deleted"]:
        old = (c.get("deleted_rows") or {}).get(k)
        if k in r["deleted"] or old is None:
            continue
        skip = set(c.get("key") or []) | set(r["updated"].get(k) or [])
        want = {col: v for col, v in old.items() if col not in skip}
        for ak, new in pool.items():
            if {col: v for col, v in new.items() if col not in skip} == want:
                paired.append(k)
                used.append(ak)
                del pool[ak]
                break
    return paired, used


def cell_extras(changes: dict[str, dict[str, Any] | None], check_row: dict[str, Any] | None) -> list[dict[str, Any]]:
    """What a run changed in the tables the reference change changes that the reference leaves (module docstring),
    one item a finding: {"table", "kind": "row" (a row it leaves, with the columns changed) | "columns" (columns of a
    row it updates) | "deletes" | "adds", "key" or "keys", "columns"}; nothing for a checks row without "cells"
    (tables compared only) or for a table compared by table only."""
    ref = (check_row or {}).get("cells")
    if ref is None:
        return []
    out: list[dict[str, Any]] = []
    for t, c in sorted(changes.items()):
        r = ref.get(t)
        if c is None or r is None:
            continue
        paired, used = replaced(c, r)
        c = {**c, "deleted": [k for k in c["deleted"] if k not in paired],
             "added": [k for k in c["added"] if k not in used]}
        for k, cols in c["updated"].items():
            if k in r["deleted"]:
                continue
            if k not in r["updated"]:
                out.append({"table": t, "kind": "row", "key": k, "columns": list(cols)})
            else:
                extra = [col for col in cols if col not in r["updated"][k]]
                if extra:
                    out.append({"table": t, "kind": "columns", "key": k, "columns": extra})
        stray = [k for k in c["deleted"] if k not in r["deleted"]]
        if stray:
            out.append({"table": t, "kind": "deletes", "keys": stray})
        if c["added"] and not r["added"]:
            out.append({"table": t, "kind": "adds", "keys": list(c["added"])})
    return out


def cell_problems(changes: dict[str, dict[str, Any] | None], check_row: dict[str, Any] | None) -> list[str]:
    """cell_extras in words, the reason a run fails on them."""
    out = []
    for x in cell_extras(changes, check_row):
        t = x["table"]
        if x["kind"] == "row":
            out.append(f"{t} row {x['key']} ({', '.join(x['columns'])})")
        elif x["kind"] == "columns":
            out.append(f"{t} row {x['key']}'s {', '.join(x['columns'])}")
        elif x["kind"] == "deletes":
            out.append(f"{t}: it deletes row{'s' if len(x['keys']) > 1 else ''} {', '.join(x['keys'])}")
        else:
            out.append(f"{t}: it adds {len(x['keys'])} row{'s' if len(x['keys']) > 1 else ''}")
    return out


VALUE_CAP = 300  # characters of one value shown to the extra-change reader


def _shown_value(v: Any) -> str:
    text = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return text if len(text) <= VALUE_CAP else text[:VALUE_CAP] + " …"


def _shown_row(row: dict[str, Any] | None, gone: set[str]) -> str:
    return ", ".join(f"{k} = {_shown_value(v)}" for k, v in (row or {}).items() if k not in gone)


def extra_changes(cells: dict[str, Any], changes: dict[str, dict[str, Any] | None], outside: dict[str, Any],
                  check_row: dict[str, Any] | None, leave: dict[str, Any] | None) -> list[str]:
    """What a run changed beyond the reference change, one line a change with its values, for the extra-change
    reader: every change of a table outside the ones the reference touches (`outside`), and cell_extras's findings in
    the tables it touches. The columns the app fills itself (leave) are not shown, as they are not compared."""
    leave = leave or {"columns": {}, "delete": {}}
    lines: list[str] = []
    for t in sorted(outside):
        c, gone = cells.get(t) or {}, leave["columns"].get(t, set())
        if c.get("key"):
            for k, cols in (c.get("updated") or {}).items():
                shown = {col: v for col, v in cols.items() if col not in gone}
                if shown:
                    lines.append(f"table {t}, row {k}: " + "; ".join(
                        f"{col} from {_shown_value(v[0])} to {_shown_value(v[1])}" for col, v in shown.items()))
            lines += [f"table {t}: deleted the row {k} ({_shown_row(row, gone)})"
                      for k, row in (c.get("deleted_rows") or {}).items()]
            lines += [f"table {t}: added a row ({_shown_row(row, gone)})" for row in (c.get("added_rows") or {}).values()]
        else:
            lines += [f"table {t}: a row no longer there ({_shown_row(row, gone)})" for row in c.get("removed") or []]
            lines += [f"table {t}: a new row ({_shown_row(row, gone)})" for row in c.get("added") or []]
        if not c:
            lines.append(f"table {t}: its rows changed")
    for x in cell_extras(changes, check_row):
        t = x["table"]
        c, gone = cells.get(t) or {}, leave["columns"].get(t, set())
        if x["kind"] in ("row", "columns"):
            old_new = (c.get("updated") or {}).get(x["key"]) or {}
            lines.append(f"table {t}, row {x['key']}: " + "; ".join(
                f"{col} from {_shown_value(old_new.get(col, [None, None])[0])} to "
                f"{_shown_value(old_new.get(col, [None, None])[1])}" for col in x["columns"]))
        elif x["kind"] == "deletes":
            lines += [f"table {t}: deleted the row {k} ({_shown_row((c.get('deleted_rows') or {}).get(k), gone)})"
                      for k in x["keys"]]
        else:
            lines += [f"table {t}: added a row ({_shown_row((c.get('added_rows') or {}).get(k), gone)})"
                      for k in x["keys"]]
    return lines


def rounds_to(got: Any, spec: dict[str, Any]) -> bool:
    """Whether a number read from an answer, different from the expected value, is that value rounded to the
    decimals the expected value is written with (1773.25 for 1773, 56.3 for 56.25 is not)."""
    want = spec.get("value")
    if spec.get("type") != "number" or isinstance(got, bool) or not isinstance(got, (int, float)) \
            or isinstance(want, bool) or not isinstance(want, (int, float)):
        return False
    text = repr(float(want))
    places = 0 if float(want).is_integer() else min(2, len(text.split(".", 1)[1].rstrip("0")))
    return round(float(got), places) == round(float(want), places) and float(got) != float(want)


# ── one run ──────────────────────────────────────────────────────────────────────────────────────────────────────
def grade_run(path: Path, request: dict[str, Any], check_row: dict[str, Any] | None,
              outside_row: dict[str, Any] | None, reader: Any, ignore: set[str],
              leave: dict[str, Any] | None = None) -> dict[str, Any]:
    """The record of one run (grade.grade_one's, for the PostgreSQL end states): the run's data, and the verdict by code
    (code_verdict) which is also the verdict until the answer judge reads an answer code could not."""
    run = json.loads(path.read_text(encoding="utf-8"))
    action = request["cell"]["action"]
    record: dict[str, Any] = {"cid": request["cid"], "seed": run["seed"], "action": action, "steps": run.get("steps"),
                              "status": run.get("status"), "answer": run.get("answer"), "calls": run.get("calls"),
                              "tokens": run.get("usage"), "wall_seconds": run.get("wall_seconds"),
                              "model": run.get("model")}
    out: dict[str, Any]
    if not run.get("completed"):
        out = {"verdict": "unfinished", "reason": run.get("stopped") or f"no complete_task in {run.get('steps')} steps"}
    elif run.get("status") == "fail":
        out = {"verdict": "declined", "reason": str(run.get("answer"))[:300]}
    else:
        out = _judge_finished(path.parent, run, request, check_row, outside_row, reader, ignore, leave)
    return {**record, **out, "code_verdict": out["verdict"]}


def _judge_finished(run_dir: Path, run: dict[str, Any], request: dict[str, Any], check_row: dict[str, Any] | None,
                    outside_row: dict[str, Any] | None, reader: Any, ignore: set[str],
                    leave: dict[str, Any] | None = None) -> dict[str, Any]:
    action = request["cell"]["action"]
    wrong: list[str] = []
    compared: dict[str, Any] = {}
    pending = False
    sqls: list[str] = []
    only_if_alone: list[str] | None = None  # the findings a reader may still settle, when they are all that is wrong
    extra: list[str] | None = None  # what the run changed beyond the reference change, for the extra-change reader
    if action not in ("ask", "external"):
        if check_row is None or not check_row.get("sql"):
            wrong.append("no check SELECTs for this request on the condition's tables")
        elif check_row.get("missing"):
            wrong.append(f"the app has no place for it: {check_row['missing']}")
        else:
            sqls = list(check_row["sql"])
            if len(sqls) != len(request["checks"]):
                raise ValueError(f"{request['cid']}: {len(request['checks'])} checks but {len(sqls)} SELECTs for them")
    elif check_row and check_row.get("missing"):
        wrong.append(f"the app has no place for it: {check_row['missing']}")
    ended = reader.evaluate(run_dir / "end", sqls)
    allowed = ignore | set((check_row or {}).get("touched") or [])
    cells = ended.get("cells") or {}
    changes = run_changes({t: cells[t] for t in ended["diff"] if t in cells}, leave)
    changes.update({t: None for t in ended["diff"] if t not in cells})  # a reader that gives no cells: by table
    outside = {t: d for t, d in changes.items() if t not in allowed}
    unread = False
    shown_answer = answer_graded(request, outside_row)
    if shown_answer is not None:  # only looks something up and shows it: the answer alone, whatever the app's state
        a = shown_answer
        got = values.read(a, run.get("answer"))
        want = values.target(a)
        compared = {"expected": grade._plain(want), "got": grade._plain(got), "changed": [], "lookup_shown": True}
        if got is None:
            unread = True
        said = "no one such value" if got is None else values.shown(a["type"], grade._plain(got))
        if got != want:
            wrong.append(f"the answer shows {said}; expected {values.shown(a['type'], grade._plain(want))}")
    elif action == "ask":
        a = request["answer"]
        got = values.read(a, run.get("answer"))
        want = values.target(a)
        compared = {"expected": grade._plain(want), "got": grade._plain(got), "changed": sorted(outside)}
        if got is None:
            unread = True
        said = "no one such value" if got is None else values.shown(a["type"], grade._plain(got))
        if got != want:
            wrong.append(f"the answer gives {said}; expected {values.shown(a['type'], grade._plain(want))}")
            if got is not None and rounds_to(got, a) and len(wrong) == 1:  # the precision reader decides, when
                only_if_alone = list(wrong)  # nothing else is wrong
        if outside:
            wrong.append("it changed the person's data though the request only asks: " + ", ".join(sorted(outside)))
    else:
        checks = []
        for i, (c, sql) in enumerate(zip(request.get("checks") or [], sqls), 1):
            want = values.canonical(c["type"], c["after"])
            err = ended["errors"][i - 1]
            try:
                if err:
                    raise ValueError(err)
                rows = [[endstate.cell_for(c["type"], x) for x in r] for r in ended["rows"][i - 1]]
                got = values.from_rows(c["type"], rows, c.get("options"))
                said = values.shown(c["type"], grade._plain(got))
            except Exception as e:  # noqa: BLE001 - a SELECT that fails or gives no one value gives no answer
                got, said = None, f"no one value ({e})"
            checks.append({"question": c["question"], "expected": grade._plain(want), "got": grade._plain(got)})
            if got != want:
                wrong.append(f"check {i} (\"{c['question']}\") gives {said}; expected "
                             f"{values.shown(c['type'], grade._plain(want))}")
        stray = cell_problems(changes, check_row)
        compared = {"checks": checks, "changed": sorted(outside), **({"stray": stray} if stray else {})}
        checks_met = not wrong
        if outside:
            wrong.append("it changed what the request leaves alone: " + ", ".join(sorted(outside)))
        if stray:
            wrong.append("it changed what the request leaves alone: " + "; ".join(stray))
        if checks_met and sqls and (outside or stray):  # the extra-change reader decides, when nothing else is wrong
            only_if_alone = list(wrong)
            extra = extra_changes(cells, changes, outside, check_row, leave)
    if request.get("outside"):  # a part outside the app: the stand-in must have received what was expected
        if outside_row is None:
            pending = True
            compared["outside"] = {"pending": "no expected receipts written for this request"}
            wrong.append("its expected receipts at the stand-in are not written yet")
        else:
            if outside_row.get("none") and action == "external":
                raise ValueError(f"{request['cid']}: a request done only outside the app is graded by what the "
                                 "stand-in received or by its shown answer; its outside_expected row cannot say none")
            missed, compared["outside"] = outside_verdict(outside_row, read_jsonl(run_dir / "standin.jsonl"))
            wrong += missed
    reason = "; ".join(wrong) if wrong else "every check gives its answer after the change, and nothing else changed"
    alone = only_if_alone is not None and wrong == only_if_alone  # that one finding is all that is wrong
    if alone and extra is not None:
        compared["extra"] = extra
    return {"verdict": "incorrect" if wrong else "correct", "reason": reason, "compared": compared,
            **({"unread": True} if unread else {}), **({"pending_outside": True} if pending else {}),
            **({"near": True} if alone and extra is None else {}),
            **({"extra_changes": True} if alone and extra is not None else {})}


# ── the readers of what code cannot settle: a rounded number, and changes beyond the reference ──────────────────
READERS = {  # raw flag -> (the reader's prompt file, the key its decision is kept under, decided_by, calls file)
    "near": (PRECISION_JUDGE, "precision", "precision_judge", "grades_precision_calls.jsonl"),
    "extra_changes": (EXTRA_JUDGE, "extra_judge", "extra_change_judge", "grades_extra_calls.jsonl"),
    "two_choice": (GUESS_JUDGE, "guess_judge", "guess_judge", "grades_guess_calls.jsonl"),
}


def two_answers(answer: dict[str, Any]) -> list[str]:
    """The answers an answer spec allows when it names them, as the guess reader is shown them: yes and no for a
    yes_no answer, the options of an options answer, none for the other types."""
    if answer.get("type") == "yes_no":
        return ["yes", "no"]
    return list(answer.get("options") or []) if answer.get("type") == "options" else []


def two_choice(request: dict[str, Any]) -> bool:
    """A question with two possible answers (an ask request whose answer is yes or no, or options with exactly two):
    a run can be right without reading the app, so a right answer goes to the guess reader (README §채점)."""
    return request["cell"]["action"] == "ask" and len(two_answers(request.get("answer") or {})) == 2


def reader_spec(path: Path) -> dict[str, Any]:
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return spec


def state_spec_for(checks: Path) -> Path | None:
    """The state spec of the tables a checks file reads (step 3's schema.md that the condition's frozen manifest
    names), for what the tables' columns mean: condition 1 has the tables of condition 2's port, whose file it shares."""
    for cond_dir in (checks.parent, checks.parent.parent / "c2"):
        manifest = cond_dir / "frozen" / "manifest.json"
        if manifest.exists():
            three = json.loads(manifest.read_text(encoding="utf-8")).get("three")
            if three and (Path(three) / "schema.md").exists():
                return Path(three) / "schema.md"
    return None


def spec_sections(spec: str, tables: list[str]) -> str:
    """The sections of a state spec (`## <app>.<table> · ...` up to the next `## `) of the named tables."""
    out, keep = [], False
    for line in spec.splitlines():
        if line.startswith("## "):
            head = line[3:].split(" · ", 1)[0].strip()
            keep = head.split(".", 1)[-1] in tables
        if keep:
            out.append(line)
    return "\n".join(out)


def reader_prompt(kind: str, spec: dict[str, Any], app: str, request: dict[str, Any], raw: dict[str, Any],
                  state_spec: str, run_dir: Path | None = None) -> str:
    moment = grade.request_time(request).strftime("%A, %B %-d, %Y, %-I:%M %p")
    answer = raw.get("answer")
    answer = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    compared = raw.get("compared") or {}
    if kind == "near":
        return spec["prompt"].format(app=app, moment=moment, request=request["request"], answer=answer,
                                     got=values.shown("number", compared.get("got")),
                                     expected=values.shown("number", compared.get("expected")))
    if kind == "two_choice":
        import causes  # noqa: PLC0415 - this folder's: the run's conversation as the cause call reads it
        run = json.loads((run_dir / "run.json").read_text(encoding="utf-8")) if run_dir else {}
        options = " or ".join(f'"{o}"' for o in two_answers(request["answer"]))
        return spec["prompt"].format(app=app, moment=moment, request=request["request"], answer=answer,
                                     options=options, conversation=causes.conversation(run, request))
    checks = "\n".join(f"- {c['question']} -> {values.shown(c2['type'], c['got'])}" for c, c2 in
                       zip(compared.get("checks") or [], request.get("checks") or []))
    changes = "\n".join(f"{i}. {line}" for i, line in enumerate(compared.get("extra") or [], 1))
    tables = sorted({line.split(" ", 2)[1].rstrip(",:") for line in compared.get("extra") or []})
    meaning = spec_sections(state_spec, tables) or "(not available)"
    return spec["prompt"].format(app=app, moment=moment, request=request["request"], answer=answer, checks=checks,
                                 changes=changes, spec=meaning)


def read_decision(kind: str, text: str, raw: dict[str, Any]) -> tuple[bool | None, str]:
    """A reader's JSON answer as (settled in the run's favour, the reason); None when it gives no usable answer."""
    import llm  # noqa: PLC0415 - shared/eval/llm.py, here so grading without readers needs no CLI
    try:
        got = llm.parse_json(text)
    except ValueError:
        got = None
    if not isinstance(got, dict):
        return None, f"the reader's answer is not one JSON object: {text[:200]!r}"
    if kind == "near":
        same = got.get("same")
        return (same if isinstance(same, bool) else None), str(got.get("reason", "")).strip()
    if kind == "two_choice":
        read = got.get("from_app")
        return (read if isinstance(read, bool) else None), str(got.get("reason", "")).strip()
    items = got.get("changes")
    n = len((raw.get("compared") or {}).get("extra") or [])
    if not isinstance(items, list) or len(items) != n or not all(isinstance(x, dict) and isinstance(x.get("asked"), bool)
                                                                for x in items):
        return None, f"the reader did not decide each of the {n} changes: {text[:200]!r}"
    no = [str(x.get("reason", "")).strip() for x in items if not x["asked"]]
    return not no, ("; ".join(no) if no else "; ".join(str(x.get("reason", "")).strip() for x in items))


def readers(app: str, raws: list[dict[str, Any]], requests: dict[str, dict[str, Any]], out: Path, workers: int,
            state_spec: str, run_dirs: dict[str, Path] | None = None) -> list[dict[str, Any]]:
    """The runs whose only problem is a number that is the expected one rounded ("near"), or changes beyond the
    reference change ("extra_changes"), and the right answers to a question with two possible answers ("two_choice"), each decided
    by its reader (READERS; the prompt, model and effort in the file): the first two are correct when the reader says
    the number is the expected one or every change was asked for, and the last stays correct only when the reader
    says the app's output decided the answer (a guess fails). `run_dirs` (cid -> run folder) gives the guess reader
    the run's conversation. A call is made once per prompt: an answer in the calls file for the same prompt is used
    again."""
    import llm  # noqa: PLC0415
    out_raws = list(raws)
    for kind, (path, key, _by, calls_name) in READERS.items():
        todo = [i for i, r in enumerate(raws) if r.get(kind)] if kind != "two_choice" else \
            [i for i, r in enumerate(raws) if r["verdict"] == "correct" and two_choice(requests[r["cid"]])]
        if not todo:
            continue
        spec = reader_spec(path)
        if spec["model"] != llm.MODEL:
            raise ValueError(f"{path.name} names {spec['model']}; llm.py calls {llm.MODEL}")
        calls = out / calls_name
        known = {row["prompt_sha256"]: row for row in read_jsonl(calls)}
        lock = threading.Lock()

        def one(i: int) -> dict[str, Any]:
            raw = raws[i]
            prompt = reader_prompt(kind, spec, app, requests[raw["cid"]], raw, state_spec,
                                   (run_dirs or {}).get(raw["cid"]))
            ph = hashlib.sha256((spec["sha256"] + "\n" + prompt).encode()).hexdigest()
            row = known.get(ph)
            if row is None:
                try:
                    text, meta = llm.claude(prompt, spec["system"], effort=spec["effort"])
                except RuntimeError as e:  # the run keeps code's verdict; grading again asks again
                    return {**raw, f"{key}_error": str(e)[:300]}
                row = {"cid": raw["cid"], "seed": raw["seed"], "prompt_sha256": ph, "text": text,
                       "model": spec["model"], "effort": spec["effort"], "spec_sha256": spec["sha256"],
                       "usage": meta.get("usage"), "cost_usd": meta.get("cost_usd"), "meta": meta}
                with lock:
                    with calls.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            ok, why = read_decision(kind, row["text"], raw)
            decision = {"settled": ok, "reason": why, "prompt_sha256": ph, "model": spec["model"],
                        "effort": spec["effort"]}
            if ok is None:
                return {**raw, key: decision}
            note = {"near": ("the reader takes the number as the expected one rounded",
                             "the reader takes the number as another value"),
                    "extra_changes": ("the reader finds every extra change asked for",
                                      "the reader finds a change the request did not ask for"),
                    "two_choice": ("the reader finds the answer read from what the app returned",
                                   "the reader finds the answer guessed or assumed, not read from the app")}[kind][0 if ok else 1]
            return {**raw, key: decision, "verdict": "correct" if ok else "incorrect",
                    "reason": f"{raw['reason']}; {note}: {why}"}

        with ThreadPoolExecutor(max_workers=workers) as pool:
            done = list(pool.map(one, todo))
        for i, r in zip(todo, done):
            out_raws[i] = r
        raws = out_raws
        settled = sum(r.get(key, {}).get("settled") is not None for r in done)
        print(f"{kind}: {settled} of {len(todo)} runs decided by {path.name} ({spec['model']}, effort "
              f"{spec['effort']}); {sum(r['verdict'] == 'correct' for r in done)} of them correct")
    return out_raws


# ── a folder of runs ─────────────────────────────────────────────────────────────────────────────────────────────
def final_row(raw: dict[str, Any], request: dict[str, Any], run_rel: str, cond: str, app: str) -> dict[str, Any]:
    """The record grades.jsonl keeps (the same fields as ../../extended_app_success/scripts/grade.py row)."""
    unread = bool(raw.get("unread")) and raw.get("code_verdict") == "incorrect" \
        and not (raw.get("compared") or {}).get("changed")
    judged = "judge" in raw and not raw.get("judge_error")
    decided_by = "answer_judge" if judged else "pending" if (unread or raw.get("pending_outside")) else "code"
    compared = {**(raw.get("compared") or {}), "reason": raw.get("reason"),
                **({"outcome": raw["verdict"]} if raw["verdict"] in ("unfinished", "declined") else {})}
    if judged:
        compared["judge"] = {"value": raw["judge"]["value"], "reason": raw["judge"]["reason"]}
    for _flag, (_path, key, by, _calls) in READERS.items():  # a reader that settled the run decided it
        if (raw.get(key) or {}).get("settled") is not None:
            decided_by = by
            compared[key] = {"settled": raw[key]["settled"], "reason": raw[key]["reason"]}
    return {"app": app, "cond": cond, "sid": request.get("sid"), "fid": request.get("fid"), "class": request.get("class"),
            "cid": request["cid"], "seed": raw["seed"], "answer": raw.get("answer"), "calls": raw.get("calls"),
            "steps": raw.get("steps"), "tokens": raw.get("tokens"), "wall_seconds": raw.get("wall_seconds"),
            "model": raw.get("model"), "paths": {"conversation": f"{run_rel}/run.json", "end_state": f"{run_rel}/end"},
            "code_verdict": "unread" if unread else ("correct" if raw["code_verdict"] == "correct" else "incorrect"),
            "verdict": "correct" if raw["verdict"] == "correct" else "incorrect", "decided_by": decided_by,
            "compared": compared}


def judge_calls(tmp_calls: Path, judged: list[dict[str, Any]], requests: dict[str, dict[str, Any]], out: Path,
                kept: list[dict[str, Any]] | None = None) -> None:
    """grades_judge_calls.jsonl: the rows of the answer readings used again (kept, reused_readings) and one row per
    new call, each with the run's answer it read (run_answer), by which a later grading uses it again."""
    by_run = {(r["cid"], r["seed"]): r for r in judged if "judge" in r}
    lines = list(kept or [])
    for call in read_jsonl(tmp_calls):
        raw = by_run.get((call["cid"], call["seed"])) or {}
        j = raw.get("judge") or {}
        meta = call.get("meta") or {}
        lines.append({"cid": call["cid"], "sid": requests[call["cid"]].get("sid"), "seed": call["seed"],
                      "value": j.get("value"), "reason": j.get("reason"), "answer_text": call.get("answer"),
                      "run_answer": raw.get("answer"),
                      "model": j.get("model"), "effort": j.get("effort"), "prompt_sha256": j.get("prompt_sha256"),
                      "usage": meta.get("usage"), "cost_usd": meta.get("cost_usd"), "meta": meta})
    out.write_text("".join(json.dumps(x, ensure_ascii=False, default=str) + "\n" for x in lines), encoding="utf-8")


def reused_readings(raws: list[dict[str, Any]], requests: dict[str, dict[str, Any]],
                    out: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The answer judge's earlier readings used again, so that grading the same runs again reads each answer once
    (../../REQUIREMENTS.md principle 6): a run the judge would read whose answer is the one an earlier reading in --out
    read (its grades_judge_calls.jsonl row, with the same judge file's sha256; the run's answer from that row, or from
    the earlier grades.jsonl of --out for a row written before rows kept it) takes that reading, and code compares it
    as grade.judge_one does; grade.judge then skips it. (The runs, the calls rows kept.)"""
    spec = grade.judge_spec()
    calls = {(r["cid"], r["seed"]): r for r in read_jsonl(out / "grades_judge_calls.jsonl")
             if r.get("prompt_sha256") == spec["sha256"]}
    before = {(r["cid"], r["seed"]): r for r in read_jsonl(out / "grades.jsonl")}
    done, kept = [], []
    for raw in raws:
        key = (raw["cid"], raw["seed"])
        row = calls.get(key)
        wants = raw.get("unread") and raw.get("code_verdict") == "incorrect" \
            and not (raw.get("compared") or {}).get("changed")
        then = (row or {}).get("run_answer", (before.get(key) or {}).get("answer")) if row else None
        if not wants or row is None or then != raw.get("answer"):
            done.append(raw)
            continue
        a = requests[raw["cid"]]["answer"]
        got = None if row.get("value") is None else values.canonical(a["type"], row["value"])
        want = values.target(a)
        said = "no one such value" if got is None else values.shown(a["type"], grade._plain(got))
        judge = {"value": row.get("value"), "reason": row.get("reason"), "prompt_sha256": spec["sha256"],
                 "model": row.get("model"), "effort": row.get("effort"), "cost_usd": None, "reused": True}
        done.append({**raw, "judge": judge, "verdict": "correct" if got == want else "incorrect",
                     "reason": f"code reads no one value; claude -p reads it as {said} ({row.get('reason')}); expected "
                               f"{values.shown(a['type'], grade._plain(want))}",
                     "compared": {**(raw.get("compared") or {}), "got": grade._plain(got)}})
        kept.append({**row, "run_answer": raw.get("answer")})
    return done, kept


def grade_folder(app: str, cond: str, runs: Path, requests: dict[str, dict[str, Any]], checks: dict[str, dict],
                 outside: dict[str, dict], reader: Any, ignore: set[str], out: Path, with_judge: bool, workers: int,
                 judge_workers: int = 4, leave: dict[str, Any] | None = None,
                 seeds: tuple[int, ...] = SEEDS, state_spec: str = "") -> list[dict[str, Any]]:
    every = sorted(runs.glob("*/seed*/run.json"))
    paths = [p for p in every if p.parent.name in {f"seed{s}" for s in seeds}]
    if not paths:
        raise SystemExit(f"no runs of seed(s) {', '.join(map(str, seeds))} under {runs}")
    if len(paths) < len(every):
        print(f"{app} {cond}: {len(every) - len(paths)} run(s) of seeds other than {', '.join(map(str, seeds))} "
              f"left out")
    kept = {c for c, r in requests.items() if not r.get("excluded")}
    unknown = sorted({p.parent.parent.name for p in paths} - kept)
    if unknown:
        raise SystemExit(f"runs of requests the request set leaves out or does not have: {unknown[:20]}")
    cid_of = lambda p: p.parent.parent.name  # noqa: E731
    with ThreadPoolExecutor(max_workers=workers) as pool:
        raws = list(pool.map(lambda p: grade_run(p, requests[cid_of(p)], checks.get(cid_of(p)),
                                                 outside.get(cid_of(p)), reader, ignore, leave), paths))
    for raw in raws:
        raw["arm"] = ARM[cond]  # grade.judge's logs name the arm
    if with_judge:
        requests = with_answers(requests, outside)  # the judge reads a lookup's answer by its shown answer's options
        grade.JUDGE = judge_path(app)
        if not grade.JUDGE.exists():
            sys.exit(f"{grade.JUDGE.name} is not there: python3 -I scripts/story_grade.py judge-files")
        raws, kept = reused_readings(raws, requests, out)  # an earlier reading of the same answer, used again
        with tempfile.TemporaryDirectory(prefix="grade_judge_") as tmp:
            raws = grade.judge(raws, requests, Path(tmp), judge_workers)
            judge_calls(Path(tmp) / "grades_judge_calls.jsonl", raws, requests, out / "grades_judge_calls.jsonl",
                        kept)
        raws = readers(app, raws, requests, out, judge_workers, state_spec,  # a rounded number, extra changes,
                       {cid_of(p): p.parent for p in paths})  # a guessed two-option answer
    rows = [final_row(r, requests[r["cid"]], paths[i].parent.relative_to(runs).as_posix(), cond, app)
            for i, r in enumerate(raws)]
    tmp_out = out / "grades.jsonl.part"
    tmp_out.write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows), encoding="utf-8")
    os.replace(tmp_out, out / "grades.jsonl")
    correct = sum(r["verdict"] == "correct" for r in rows)
    code = sum(r["code_verdict"] == "correct" for r in rows)
    pending = sum(r["decided_by"] == "pending" for r in rows)
    print(f"{app} {cond}: {correct}/{len(rows)} runs correct (code alone {code}; {pending} wait for the answer judge "
          f"or for expected receipts) -> {out / 'grades.jsonl'}")
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    jf = sub.add_parser("judge-files")
    jf.add_argument("--check", action="store_true")
    g = sub.add_parser("grade")
    g.add_argument("--app", required=True, choices=sorted(categories.NAME))
    g.add_argument("--cond", required=True, choices=sorted(CONDS))
    g.add_argument("--runs", type=Path, required=True, help="the runner's --out")
    g.add_argument("--requests", type=Path, required=True)
    g.add_argument("--checks", type=Path, required=True)
    g.add_argument("--outside-expected", type=Path)
    g.add_argument("--out", type=Path, required=True)
    g.add_argument("--judge", action="store_true")
    g.add_argument("--workers", type=int, default=8)
    g.add_argument("--admin", type=Path, help="a file holding the PostgreSQL superuser's conninfo")
    g.add_argument("--start-db")
    g.add_argument("--base", help="the app's schemas, as the harness captured them (app.json deploy.base)")
    g.add_argument("--start-json", type=Path, help="tests: the start state as {table: [rows]}, read by SQLite")
    g.add_argument("--app-columns", type=Path, help="the frozen app's app_columns.json (default: frozen/ beside "
                                                    "--checks, when there)")
    g.add_argument("--state-spec", type=Path, help="the state spec whose tables the checks read, for what the "
                                                   "extra-change reader is shown (default: state_spec_for)")
    a = ap.parse_args(argv)
    if a.cmd == "judge-files":
        return judge_files(a.check)
    requests = {r["cid"]: r for r in read_jsonl(a.requests)}
    checks = {r["cid"]: r for r in read_jsonl(a.checks)}
    outside = {r["cid"]: r for r in read_jsonl(a.outside_expected)}
    ignore = set(json.loads(IGNORE.read_text(encoding="utf-8")).get(a.app, [])) if IGNORE.exists() else set()
    columns_file = a.app_columns or a.checks.parent / "frozen" / "app_columns.json"
    if a.app_columns and not a.app_columns.exists():
        ap.error(f"{a.app_columns} is not there")
    leave = leave_for(json.loads(columns_file.read_text(encoding="utf-8")) if columns_file.exists() else None, a.app)
    if a.start_json:
        reader: Any = endstate.JsonScratch(a.start_json)
    else:
        if not (a.admin and a.start_db and a.base):
            ap.error("--admin, --start-db and --base are needed (or --start-json)")
        admin = a.admin.read_text(encoding="utf-8").strip()
        reader = endstate.PerThread(lambda: endstate.PgScratch(admin, a.start_db, a.base))
    a.out.mkdir(parents=True, exist_ok=True)
    try:
        spec_path = a.state_spec or state_spec_for(a.checks)
        grade_folder(a.app, a.cond, a.runs, requests, checks, outside, reader, ignore, a.out, a.judge, a.workers,
                     leave=leave, state_spec=spec_path.read_text(encoding="utf-8") if spec_path else "")
    finally:
        reader.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
