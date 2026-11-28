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
it) without the expected value, and code compares; every condition the same way. A request with a part outside the app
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

CONDS = {"c1": "api", "c2": "same", "c3": "random"}  # condition -> the key the figure's data file uses
ARM = {"c1": "api", "c2": "state", "c3": "state-extended"}
SEEDS = tuple(json.loads((HERE / "analysis.json").read_text(encoding="utf-8"))["seeds"])  # the plan's: (100,)
IGNORE = HERE / "inputs" / "grading" / "ignore_tables.json"
IGNORE_COLUMNS = HERE / "inputs" / "grading" / "ignore_columns.json"  # {app: {table: {column: reason}}}
JUDGE_DIR = HERE / "prompts"
FROZEN_JUDGE = EVAL / "answer_judge.json"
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


def cell_problems(changes: dict[str, dict[str, Any] | None], check_row: dict[str, Any] | None) -> list[str]:
    """What a run changed in the tables the reference change changes that the reference leaves (module docstring):
    nothing for a checks row without "cells" (tables compared only) or for a table compared by table only."""
    ref = (check_row or {}).get("cells")
    if ref is None:
        return []
    out = []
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
                out.append(f"{t} row {k} ({', '.join(cols)})")
            else:
                extra = [col for col in cols if col not in r["updated"][k]]
                if extra:
                    out.append(f"{t} row {k}'s {', '.join(extra)}")
        stray = [k for k in c["deleted"] if k not in r["deleted"]]
        if stray:
            out.append(f"{t}: it deletes row{'s' if len(stray) > 1 else ''} {', '.join(stray)}")
        if c["added"] and not r["added"]:
            out.append(f"{t}: it adds {len(c['added'])} row{'s' if len(c['added']) > 1 else ''}")
    return out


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
        if outside:
            wrong.append("it changed what the request leaves alone: " + ", ".join(sorted(outside)))
        if stray:
            wrong.append("it changed what the request leaves alone: " + "; ".join(stray))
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
    return {"verdict": "incorrect" if wrong else "correct", "reason": reason, "compared": compared,
            **({"unread": True} if unread else {}), **({"pending_outside": True} if pending else {})}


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
    return {"app": app, "cond": cond, "sid": request.get("sid"), "fid": request.get("fid"), "class": request.get("class"),
            "cid": request["cid"], "seed": raw["seed"], "answer": raw.get("answer"), "calls": raw.get("calls"),
            "steps": raw.get("steps"), "tokens": raw.get("tokens"), "wall_seconds": raw.get("wall_seconds"),
            "model": raw.get("model"), "paths": {"conversation": f"{run_rel}/run.json", "end_state": f"{run_rel}/end"},
            "code_verdict": "unread" if unread else ("correct" if raw["code_verdict"] == "correct" else "incorrect"),
            "verdict": "correct" if raw["verdict"] == "correct" else "incorrect", "decided_by": decided_by,
            "compared": compared}


def judge_calls(tmp_calls: Path, judged: list[dict[str, Any]], requests: dict[str, dict[str, Any]], out: Path) -> None:
    by_run = {(r["cid"], r["seed"]): r for r in judged if "judge" in r}
    lines = []
    for call in read_jsonl(tmp_calls):
        j = (by_run.get((call["cid"], call["seed"])) or {}).get("judge") or {}
        meta = call.get("meta") or {}
        lines.append({"cid": call["cid"], "sid": requests[call["cid"]].get("sid"), "seed": call["seed"],
                      "value": j.get("value"), "reason": j.get("reason"), "answer_text": call.get("answer"),
                      "model": j.get("model"), "effort": j.get("effort"), "prompt_sha256": j.get("prompt_sha256"),
                      "usage": meta.get("usage"), "cost_usd": meta.get("cost_usd"), "meta": meta})
    out.write_text("".join(json.dumps(x, ensure_ascii=False, default=str) + "\n" for x in lines), encoding="utf-8")


def grade_folder(app: str, cond: str, runs: Path, requests: dict[str, dict[str, Any]], checks: dict[str, dict],
                 outside: dict[str, dict], reader: Any, ignore: set[str], out: Path, with_judge: bool, workers: int,
                 judge_workers: int = 4, leave: dict[str, Any] | None = None,
                 seeds: tuple[int, ...] = SEEDS) -> list[dict[str, Any]]:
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
        with tempfile.TemporaryDirectory(prefix="grade_judge_") as tmp:
            raws = grade.judge(raws, requests, Path(tmp), judge_workers)
            judge_calls(Path(tmp) / "grades_judge_calls.jsonl", raws, requests, out / "grades_judge_calls.jsonl")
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
        grade_folder(a.app, a.cond, a.runs, requests, checks, outside, reader, ignore, a.out, a.judge, a.workers,
                     leave=leave)
    finally:
        reader.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
