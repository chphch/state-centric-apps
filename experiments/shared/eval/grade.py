"""Grade agent runs against the requests' expected values (README.md, "채점").

For every run (runner.py's <runs>/<arm>/<cid>/seed<n>/run.json) of a request that only asks, code reads the agent's
final answer as the expected value's form (../requests/scripts/values.py read: exactly one number, one
YYYY-MM-DD date, one HH:MM time, yes or no as its first word, or the options it names among those the question names;
a question that asks which of its two options holds also reads a bare yes or no as the option paired with it, and a
question that asks which option is which reads the option the clause that says the role names), and the run is
correct when that is the expected value and the run changed nothing the person would see (app.py change: a question
asks for no change). A request to change something is correct when, on the tables the run ends with, each check's
SELECT (the app's folder writes them: app.py checks_for) gives the check's answer after the change, the run changed
nothing the person would see that the reference change leaves alone (app.py touched), and two more rules hold:
  A  when the reference change changes to-dos that were there before, a run that adds a to-do leaves none of those
     as it was (the checks find a to-do by its title, so a new to-do named like the person's own can meet them);
  B  when the reference change adds to-dos, a run adds no more than it does (the checks look only at the to-dos the
     request asks for). The reference's to-dos are counted by running its statements (the app's CHECKS file) on the
     run's start tables at the request's moment through the app's write layer.
A check whose SELECT fails on those tables, or gives no one value, does not give its answer. What the agent says it
did does not count. A run that never called complete_task is "unfinished" and one that finished with status "fail" is
"declined". Rules A and B, and the reading of role questions, are ../../archived/feature_expansion/README.md §채점 고치기's
(first applied by its pipeline/strict_count.py); rules A and B read the to-dos through the Tasks.org app module
(app.py's _rows and reopen, as hypothesis 2's h2app gives it under .tasksorg).

Code alone decides every verdict but one kind: a question's answer that code cannot read as one value. --judge then
asks `claude -p` (answer_judge.json: its prompt, model and effort, frozen with this file) to read that answer as one
value of the expected form, without seeing the expected value, and code compares what it reads with the expected
value; the same for every arm. Each record keeps code_verdict, the verdict code alone gives (an answer it cannot read
is incorrect), next to verdict; a judged record keeps judge (the value read, the reason, the call). The verdicts go to
grades.jsonl in the runs folder, each with what was compared, the run's answer, tool calls and token use (the
conversation stays in run.json); each call to grades_judge_calls.jsonl.

    python3 grade.py --app ../../conversion/tasksorg --runs <dir> [--requests <jsonl>] [--workers 8] [--dry] [--judge]
    python3 grade.py --runs <dir> --judge-only [--requests <jsonl>]       # judge a graded folder's unread answers
--dry prints, for the first run of each request and arm, what it is compared with, and writes nothing. Grading runs
where the runs are (b200 or casablanca); --judge needs the `claude` CLI, so where it is not, grade without it there and
run --judge-only on grades.jsonl where it is (macmini).
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "requests" / "scripts")]
import values  # noqa: E402
from runner import REQUESTS, load_app, request_time  # noqa: E402

JUDGE = HERE / "answer_judge.json"  # the fallback's prompt, model and effort


def _plain(value: Any) -> Any:
    return sorted(value) if isinstance(value, frozenset) else value


def judge_answer(app: ModuleType, request: dict[str, Any], run: dict[str, Any], run_dir: Path,
                 work: Path) -> dict[str, Any]:
    """A question's run: the value its final answer gives against the expected one, and nothing the person
    would see changed (a question asks for no change)."""
    a = request["answer"]
    got = values.read(a, run.get("answer"))
    want = values.target(a)
    changed = app.change(run_dir, run["arm"], work)
    compared = {"expected": _plain(want), "got": _plain(got), "changed": sorted(changed)}
    said = "no one such value" if got is None else values.shown(a["type"], _plain(got))
    wrong = [] if got == want else [f"the answer gives {said}; expected {values.shown(a['type'], _plain(want))}"]
    if changed:
        wrong.append("it changed the person's data though the request only asks: " + ", ".join(sorted(changed)))
    reason = "; ".join(wrong) if wrong else f"the answer gives {values.shown(a['type'], _plain(want))}"
    return {"verdict": "incorrect" if wrong else "correct", "reason": reason, "compared": compared,
            **({"unread": True} if got is None else {})}


# ── rules A and B: the to-dos a run and the reference change add ──────────────────────────────────────────────────
_REFERENCE_LOCK = threading.Lock()
_REFERENCE_ADDED: dict[tuple[str, str], int] = {}


def _tasksorg(app: ModuleType) -> ModuleType:
    """The Tasks.org app module behind an app module (hypothesis 2's h2app keeps it as .tasksorg)."""
    return getattr(app, "tasksorg", app)


def _task_keys(app: ModuleType, tables: Path) -> dict[Any, str]:
    """The to-dos the person sees on the tables, by key, with their titles."""
    return {k: r.get("title") for k, r in _tasksorg(app)._rows(tables)["tasks"].items()}


def _reference_statements(app: ModuleType) -> dict[str, list[str]]:
    """Each change request's reference statements, from the app's checks file (the same rows checks_for reads)."""
    path = getattr(app, "CHECKS", None)
    if path is None:
        raise AttributeError("rule B needs the app module's CHECKS file, whose rows hold each change request's "
                             "reference statements")
    rows = (json.loads(line) for line in Path(path).read_text().splitlines() if line.strip())
    return {r["cid"]: r.get("statements") or [] for r in rows if "checks" in r}


def reference_added(app: ModuleType, cid: str, start: Path, now_utc: str, work: Path) -> int:
    """How many to-dos the reference change adds: its statements run on a copy of the run's start tables at the
    request's moment through the app's write layer (as the checks were made), counted once per request."""
    key = (str(getattr(app, "CHECKS", "")), cid)
    with _REFERENCE_LOCK:
        if key in _REFERENCE_ADDED:
            return _REFERENCE_ADDED[key]
    statements = _reference_statements(app).get(cid, [])
    copy = work / "reference.tables.db"
    shutil.copy(start, copy)
    try:
        writer = _tasksorg(app).reopen(copy, now_utc)
        for statement in statements:
            writer.query(statement)
        added = len(set(_task_keys(app, copy)) - set(_task_keys(app, start)))
    finally:
        copy.unlink(missing_ok=True)
    with _REFERENCE_LOCK:
        _REFERENCE_ADDED[key] = added
    return added


def judge_change(app: ModuleType, request: dict[str, Any], run_dir: Path, arm: str, work: Path) -> dict[str, Any]:
    """A change's run: each check on the tables it ends with, what it changed beyond the reference change, and the
    to-dos it added against the reference change's (rules A and B)."""
    checks = app.checks_for(request["cid"])
    start, end = app.end_tables(run_dir, arm, work)
    now_utc = app.utc_text(request_time(request))
    if len(checks["sql"]) != len(request["checks"]):
        raise ValueError(f"{request['cid']}: {len(request['checks'])} checks but {len(checks['sql'])} SELECTs for "
                         "them; make the checks again (groups.py)")
    wrong, compared = [], []
    for i, (c, sql) in enumerate(zip(request["checks"], checks["sql"]), 1):
        want = values.canonical(c["type"], c["after"])
        try:  # a SELECT that fails or gives no one value on the run's end gives no answer
            got = values.from_rows(c["type"], app.check_rows(end, [sql], now_utc, work)[0], c.get("options"))
            said = values.shown(c["type"], _plain(got))
        except Exception as e:  # noqa: BLE001
            got, said = None, f"no one value ({e})"
        compared.append({"question": c["question"], "expected": _plain(want), "got": _plain(got)})
        if got != want:
            wrong.append(f"check {i} (\"{c['question']}\") gives {said}; expected {values.shown(c['type'], _plain(want))}")
    allowed = set(checks["touched"])
    run_touched = app.touched(start, end)
    outside = {k: name for k, name in run_touched.items() if k not in allowed}
    if outside:
        wrong.append("it changed what the request leaves alone: " + "; ".join(sorted(outside.values())))
    before, after = _task_keys(app, start), _task_keys(app, end)
    added = [after[k] for k in sorted(set(after) - set(before), key=str)]
    rule = {}
    if not wrong and added:
        reference = {k for k in allowed if k.startswith("task:")}
        left = reference - {k for k in run_touched if k.startswith("task:")}
        if reference and left:
            rule = {"rule": "A", "added_tasks": added, "left_tasks": sorted(left)}
            names = {f"task:{k}": title for k, title in before.items()}
            wrong.append("it met the checks with to-dos it added (" + "; ".join(map(str, added)) + ") and left the "
                         "person's own as they were: " + "; ".join(sorted(str(names.get(k, k)) for k in left)))
        else:
            adds = reference_added(app, request["cid"], start, now_utc, work)
            if adds and len(added) > adds:
                rule = {"rule": "B", "added_tasks": added, "reference_adds": adds}
                wrong.append(f"it added {len(added)} to-dos; the reference change adds {adds}")
    reason = "; ".join(wrong) if wrong else "every check gives its answer after the change, and nothing else changed"
    return {"verdict": "incorrect" if wrong else "correct", "reason": reason,
            "compared": {"checks": compared, "outside": sorted(outside), **({"added": added} if added else {}),
                         **rule}}


def grade_one(app: ModuleType, path: Path, requests: dict[str, dict[str, Any]]) -> dict[str, Any]:
    run = json.loads(path.read_text())
    request = requests[run["cid"]]
    record = {"cid": run["cid"], "pid": run["pid"], "arm": run["arm"], "seed": run["seed"],
              "action": request["cell"]["action"], "steps": run["steps"], "status": run.get("status"),
              "answer": run.get("answer"), "calls": run.get("calls"), "tokens": run.get("usage"),
              "wall_seconds": run.get("wall_seconds"), "model": run.get("model")}
    if not run.get("completed"):
        out = {**record, "verdict": "unfinished", "reason": run.get("stopped") or f"no complete_task in {run['steps']} steps"}
    elif run.get("status") == "fail":
        out = {**record, "verdict": "declined", "reason": str(run.get("answer"))[:300]}
    else:
        with tempfile.TemporaryDirectory(prefix="grade_") as tmp:
            if request["cell"]["action"] == "ask":
                out = {**record, **judge_answer(app, request, run, path.parent, Path(tmp))}
            else:
                out = {**record, **judge_change(app, request, path.parent, run["arm"], Path(tmp))}
    return {**out, "code_verdict": out["verdict"]}


# ── the fallback: an answer code cannot read, read by `claude -p` ─────────────────────────────────────────────────
def judge_spec() -> dict[str, Any]:
    spec = json.loads(JUDGE.read_text())
    spec["sha256"] = hashlib.sha256(JUDGE.read_bytes()).hexdigest()
    return spec


def judge_prompt(spec: dict[str, Any], request: dict[str, Any], answer: Any) -> str:
    moment = request_time(request)
    return spec["prompt"].format(moment=moment.strftime("%A, %B %-d, %Y, %-I:%M %p"), request=request["request"],
                                 form=values.form_text(request["answer"]),
                                 answer=answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False))


def judged_value(request: dict[str, Any], text: str) -> tuple[Any, str]:
    """The value a judge's JSON answer reads, in canonical form (None: the answer gives no one value), and its reason;
    a value that is not of the form is read as no value."""
    import llm  # noqa: E402  (here, so grading without --judge needs no CLI)
    try:
        got = llm.parse_json(text)
    except ValueError:
        got = None
    if not isinstance(got, dict):
        return None, f"the judge's answer is not one JSON object: {text[:200]!r}"
    a = request["answer"]
    value, why = got.get("value"), str(got.get("reason", "")).strip()
    if value is None:
        return None, why
    if a["type"] == "options" and not isinstance(value, list):
        value = [value]
    if values.value_problems(a["type"], value, a.get("options")):
        return None, why + f" (the value read, {value!r}, is not of the form)"
    canon = values.canonical(a["type"], value)
    if a["type"] == "options" and (a.get("yes_no") or a.get("role")) and len(canon) != 1:
        return None, why + " (it names more than one option)"
    return canon, why


def judge_one(spec: dict[str, Any], request: dict[str, Any], record: dict[str, Any], calls: Path,
              lock: threading.Lock) -> dict[str, Any]:
    import llm  # noqa: E402
    if spec["model"] != llm.MODEL:
        raise ValueError(f"{JUDGE.name} names {spec['model']}; llm.py calls {llm.MODEL}")
    prompt = judge_prompt(spec, request, record.get("answer"))
    try:
        text, meta = llm.claude(prompt, spec["system"], effort=spec["effort"])
    except RuntimeError as e:  # the record keeps code's verdict; --judge-only asks again
        return {**record, "judge_error": str(e)[:300]}
    got, why = judged_value(request, text)
    want = values.target(request["answer"])
    ok = got == want and not (record.get("compared") or {}).get("changed")
    a = request["answer"]
    said = "no one such value" if got is None else values.shown(a["type"], _plain(got))
    judge = {"value": _plain(got), "reason": why, "prompt_sha256": spec["sha256"], "model": spec["model"],
             "effort": spec["effort"], "cost_usd": meta.get("cost_usd")}
    with lock:
        with calls.open("a") as f:
            f.write(json.dumps({"cid": record["cid"], "arm": record["arm"], "seed": record["seed"], "answer": text,
                                "meta": meta}, ensure_ascii=False, default=str) + "\n")
    reason = (f"code reads no one value; claude -p reads it as {said} ({why}); expected "
              f"{values.shown(a['type'], _plain(want))}")
    return {**record, "verdict": "correct" if ok else "incorrect", "reason": reason, "judge": judge,
            "compared": {**(record.get("compared") or {}), "got": _plain(got)}}


def judge(grades: list[dict[str, Any]], requests: dict[str, dict[str, Any]], runs: Path, workers: int) -> list[dict]:
    """The records whose answer code could not read and whose run changed nothing, judged; a record judged before with
    the same prompt file and answer is kept."""
    spec = judge_spec()
    todo = [i for i, g in enumerate(grades) if g.get("unread") and g.get("code_verdict") == "incorrect"
            and not (g.get("compared") or {}).get("changed")
            and (g.get("judge") or {}).get("prompt_sha256") != spec["sha256"]]
    calls, lock = runs / "grades_judge_calls.jsonl", threading.Lock()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        done = list(pool.map(lambda i: judge_one(spec, requests[grades[i]["cid"]], grades[i], calls, lock), todo))
    out = list(grades)
    for i, g in zip(todo, done):
        out[i] = g
    failed = sum("judge_error" in g for g in done)
    print(f"judged {len(todo) - failed} of {len(todo)} answers code could not read ({spec['model']}, effort "
          f"{spec['effort']}, {JUDGE.name} {spec['sha256'][:12]})"
          + (f"; {failed} calls FAILED and keep code's verdict: run --judge-only again" if failed else ""))
    return out


def write_grades(runs: Path, grades: list[dict[str, Any]]) -> None:
    tmp = runs / "grades.jsonl.part"
    tmp.write_text("".join(json.dumps(g, ensure_ascii=False, default=str) + "\n" for g in grades))
    os.replace(tmp, runs / "grades.jsonl")
    for arm in sorted({g["arm"] for g in grades}):
        mine = [g for g in grades if g["arm"] == arm]
        count, code = Counter(g["verdict"] for g in mine), Counter(g.get("code_verdict", g["verdict"]) for g in mine)
        print(f"{arm}: {count['correct']}/{len(mine)} runs correct ({count['correct'] / len(mine):.1%}; code alone "
              f"{code['correct']}); " + ", ".join(f"{v} {n}" for v, n in sorted(count.items())))
    print(f"{len(grades)} runs graded -> {runs / 'grades.jsonl'}")


def load_requests(path: Path) -> dict[str, dict[str, Any]]:
    return {r["cid"]: r for r in (json.loads(line) for line in path.read_text().splitlines() if line)}


def grade(app_path: Path, runs: Path, requests_path: Path, workers: int, dry: bool, with_judge: bool,
          judge_workers: int) -> None:
    app = load_app(app_path)
    os.environ["TZ"] = str(app.ZONE)  # SQLite's 'localtime' in the checks is the person's local time
    time.tzset()
    requests = load_requests(requests_path)
    paths = sorted(runs.glob("*/*/seed*/run.json"))
    if not paths:
        sys.exit(f"no runs under {runs}")
    left_out = sorted({json.loads(p.read_text())["cid"] for p in paths} - {c for c, r in requests.items()
                                                                          if not r["excluded"]})
    if left_out:
        sys.exit(f"runs of requests the request set leaves out or does not have: {left_out}")
    if dry:
        seen: set[tuple[str, str]] = set()
        for p in paths:
            run = json.loads(p.read_text())
            if (run["arm"], run["cid"]) in seen:
                continue
            seen.add((run["arm"], run["cid"]))
            r = requests[run["cid"]]
            target = values.expected_text(r) if r["cell"]["action"] == "ask" else "\n".join(
                f"{c['question']} -> {values.shown(c['type'], c['after'])}\n  {s}"
                for c, s in zip(r["checks"], app.checks_for(r["cid"])["sql"]))
            print(f"===== {run['arm']} {run['cid']} seed{run['seed']}\n{target}\n")
        return
    with ThreadPoolExecutor(max_workers=workers) as pool:
        grades = list(pool.map(lambda p: grade_one(app, p, requests), paths))
    if with_judge:
        grades = judge(grades, requests, runs, judge_workers)
    write_grades(runs, grades)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path, help="the app's folder (its app.py)")
    parser.add_argument("--runs", type=Path, required=True, help="runner.py's --out")
    parser.add_argument("--requests", type=Path, default=REQUESTS / "request_set.jsonl")
    parser.add_argument("--workers", type=int, default=8, help="runs graded at once")
    parser.add_argument("--dry", action="store_true")
    parser.add_argument("--judge", action="store_true", help="after grading, judge the answers code cannot read")
    parser.add_argument("--judge-only", action="store_true", help="judge the unread answers of <runs>/grades.jsonl")
    parser.add_argument("--judge-workers", type=int, default=4, help="claude -p calls at once")
    args = parser.parse_args()
    if args.judge_only:
        requests = load_requests(args.requests)
        grades = [json.loads(line) for line in (args.runs / "grades.jsonl").read_text().splitlines() if line.strip()]
        write_grades(args.runs, judge(grades, requests, args.runs, args.judge_workers))
        return
    if args.app is None:
        parser.error("--app is needed to grade")
    grade(args.app, args.runs, args.requests, args.workers, args.dry, args.judge, args.judge_workers)


if __name__ == "__main__":
    main()
