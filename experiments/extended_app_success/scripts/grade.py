"""Grade this experiment's runs (../README.md §채점) into grades.jsonl (§결과), with hypotheses 1–3's frozen grading.

Each run (runner.py's <runs>/exoapp/<cid>/seed<n>/run.json) is graded as its request asks, by code:
  - ask: shared/eval/grade.py judge_answer (the answer read as one value of the expected form is the expected value,
    and the run changed nothing the person sees);
  - change_*: grade.py judge_change with rule B on every change request (grade_rule_b.py, as grade_app.py grades the
    apps after Tasks.org): the check SELECTs give their answers and nothing the request leaves alone changed;
  - call (an X request that only has a function called): the run changed nothing the person sees (app.change),
    as an ask does;
  - a run that never finished or gave up fails (grade.py grade_one: "unfinished", "declined"); a request the version
    has no place for or refuses the write of (version.json "skipped") or no function for (its expected-calls row's "missing") fails.
An X request also needs every expected call made (libapp.match_call: the same function with the same arguments,
canon() normalising them; parameters the expected call ignores are skipped). Its verdict is the base verdict and that.

Only an answer code cannot read as one value, of a run that changed nothing (and, for X, made every expected call),
goes to the answer judge (--judge): grade.py judge(), the category's frozen prompt, model and effort
(shared/eval/judges.py; the category is version.json's), which reads it without the expected value; code compares.
Without --judge such a run is left with decided_by "pending", and aggregate.py refuses it.

grades.jsonl, one run a line (§결과): sid, fid, class, cid, seed, answer, calls (the tools called and their
arguments, run.json's calls), steps, tokens, wall_seconds, model, paths (the conversation and the run's end database,
from <runs>), code_verdict (correct, incorrect or unread), verdict (correct or incorrect), decided_by (code,
answer_judge, or pending), compared (expected and got, the rows changed that the request does not name, the reason,
and the judge's reading), x (for X requests: the expected calls, whether each was made, and all of them; else null).
grades_judge_calls.jsonl: each judge call, with the run, the value read and its reason, the model, effort, prompt
sha256, tokens and cost.

    python3 grade.py --version <version folder> --requests <jsonl> --runs <runner --out> [--judge] [--workers 8]
--judge needs the `claude` CLI (macmini).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
EVAL = HERE.parents[1] / "shared" / "eval"
# shared/eval first: this folder's runner.py and grade.py share their names with the modules wrapped
sys.path[:0] = [str(EVAL), str(HERE)]
import grade  # noqa: E402  (the frozen grading)
import grade_rule_b  # noqa: E402
import judges  # noqa: E402
import libapp  # noqa: E402

ARM = "exoapp"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def base_record(module: ModuleType, path: Path, request: dict[str, Any]) -> dict[str, Any]:
    """grade.py's record of a run, as grade_one gives it (a call request: nothing the person sees changed)."""
    action = request["cell"]["action"]
    if action != "call":
        try:
            return grade.grade_one(module, path, {request["cid"]: request})
        except KeyError as e:  # a change request whose checks the version's materials do not have
            run = json.loads(path.read_text())
            return {"cid": run["cid"], "seed": run["seed"], "verdict": "incorrect", "code_verdict": "incorrect",
                    "reason": f"no checks for this request on the version: {e}", "answer": run.get("answer")}
    run = json.loads(path.read_text())
    record = {"cid": run["cid"], "pid": run["pid"], "arm": run["arm"], "seed": run["seed"], "action": action,
              "steps": run["steps"], "status": run.get("status"), "answer": run.get("answer")}
    if not run.get("completed"):
        out = {**record, "verdict": "unfinished", "reason": run.get("stopped") or f"no complete_task in {run['steps']} steps"}
    elif run.get("status") == "fail":
        out = {**record, "verdict": "declined", "reason": str(run.get("answer"))[:300]}
    else:
        with tempfile.TemporaryDirectory(prefix="grade_") as tmp:
            changed = module.change(path.parent, ARM, Path(tmp))
        out = {**record, "verdict": "incorrect" if changed else "correct",
               "reason": ("it changed the person's data though the request only has a function called: "
                          + ", ".join(sorted(changed))) if changed else "nothing the person sees changed",
               "compared": {"changed": sorted(changed)}}
    return {**out, "code_verdict": out["verdict"]}


def x_part(frame: libapp.LibApp, functions: dict[str, Any], run: dict[str, Any],
           row: dict[str, Any] | None) -> dict[str, Any]:
    """An X request's expected calls, whether the run made each (libapp.match_call), and all of them."""
    if row is None:
        return {"expected_calls": [], "matched": [], "all": False, "missing": "no expected-calls row"}
    if row.get("missing"):
        return {"expected_calls": [], "matched": [], "all": False, "missing": row["missing"]}
    wanted = row.get("calls") or []
    made = [c for c in run.get("calls") or [] if "tool" in c]
    matched = [any(libapp.match_call(e, c, frame.name, (functions.get(e["function"]) or (None,))[0]) for c in made)
               for e in wanted]
    return {"expected_calls": wanted, "matched": matched, "all": bool(wanted) and all(matched)}


def grade_run(frame: libapp.LibApp, module: ModuleType, functions: dict[str, Any], path: Path,
              request: dict[str, Any], expected: dict[str, dict[str, Any]], skipped: dict[str, str]) -> dict[str, Any]:
    """One run: grade.py's record (kept under "raw", for the judge) and this experiment's parts."""
    run = json.loads(path.read_text())
    raw = base_record(module, path, request)
    x = x_part(frame, functions, run, expected.get(request["cid"])) if request.get("class") == "X" else None
    fails = []
    if request["cid"] in skipped:
        fails.append(f"the version cannot hold what the request needs: {skipped[request['cid']]}")
    if x is not None and not x["all"]:
        fails.append("the version has no function for it: " + x["missing"] if x.get("missing") else
                     "not every expected call was made with its arguments")
    if fails:
        raw = {**raw, "verdict": "incorrect", "code_verdict": "incorrect", "unread": False,
               "reason": "; ".join([*fails, raw.get("reason") or ""]).strip("; ")}
    return {"raw": raw, "run": run, "x": x, "path": path}


def row(g: dict[str, Any], request: dict[str, Any], runs: Path) -> dict[str, Any]:
    """The record grades.jsonl keeps (the module's doc)."""
    raw, run = g["raw"], g["run"]
    unread = bool(raw.get("unread")) and raw.get("code_verdict") == "incorrect" \
        and not (raw.get("compared") or {}).get("changed")
    judged = "judge" in raw and not raw.get("judge_error")
    if judged:
        decided_by = "answer_judge"
    elif unread:
        decided_by = "pending"
    else:
        decided_by = "code"
    verdict = "correct" if raw["verdict"] == "correct" else "incorrect"
    compared = {**(raw.get("compared") or {}), "reason": raw.get("reason"),
                **({"outcome": raw["verdict"]} if raw["verdict"] in ("unfinished", "declined") else {})}
    if judged:
        compared["judge"] = {"value": raw["judge"]["value"], "reason": raw["judge"]["reason"]}
    rel = g["path"].parent.relative_to(runs).as_posix()
    return {"sid": request.get("sid"), "fid": request.get("fid"), "class": request.get("class"), "cid": request["cid"],
            "seed": run["seed"], "answer": run.get("answer"), "calls": run.get("calls"), "steps": run.get("steps"),
            "tokens": run.get("usage"), "wall_seconds": run.get("wall_seconds"), "model": run.get("model"),
            "paths": {"conversation": f"{rel}/run.json", "end_db": f"{rel}/tables.db"},
            "code_verdict": "unread" if unread else ("correct" if raw["code_verdict"] == "correct" else "incorrect"),
            "verdict": verdict, "decided_by": decided_by, "compared": compared, "x": g["x"]}


def judge_calls(tmp_calls: Path, judged: list[dict[str, Any]], requests: dict[str, dict[str, Any]], out: Path) -> None:
    """grades_judge_calls.jsonl: each call grade.judge made, with the value it read (§결과)."""
    by_run = {(r["cid"], r["seed"]): r for r in judged if "judge" in r}
    lines = []
    for call in read_jsonl(tmp_calls):
        r = by_run.get((call["cid"], call["seed"])) or {}
        j = r.get("judge") or {}
        meta = call.get("meta") or {}
        lines.append({"cid": call["cid"], "sid": requests[call["cid"]].get("sid"), "seed": call["seed"],
                      "value": j.get("value"), "reason": j.get("reason"), "answer_text": call.get("answer"),
                      "model": j.get("model"), "effort": j.get("effort"), "prompt_sha256": j.get("prompt_sha256"),
                      "usage": meta.get("usage"), "cost_usd": meta.get("cost_usd"), "meta": meta})
    # rewritten each grading, which judges every unread answer again: the file is the calls behind grades.jsonl
    out.write_text("".join(json.dumps(x, ensure_ascii=False, default=str) + "\n" for x in lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", type=Path, required=True)
    ap.add_argument("--requests", type=Path, required=True)
    ap.add_argument("--runs", type=Path, required=True)
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--judge-workers", type=int, default=4)
    a = ap.parse_args()
    frame, module = libapp.load_version(a.version)
    os.environ["TZ"] = str(frame.ZONE)  # SQLite's 'localtime' in the checks is the person's local time
    time.tzset()
    grade.JUDGE = judges.path(frame.category)
    if a.judge and not grade.JUDGE.exists():
        sys.exit(f"no answer judge for {frame.category}: python3 ../../shared/eval/judges.py write {frame.category}")
    grade_rule_b.install(False)
    requests = {r["cid"]: r for r in read_jsonl(a.requests)}
    paths = sorted((a.runs / ARM).glob("*/seed*/run.json"))
    if not paths:
        sys.exit(f"no runs under {a.runs / ARM}")
    unknown = sorted({p.parent.parent.name for p in paths} - {c for c, r in requests.items() if not r.get("excluded")})
    if unknown:
        sys.exit(f"runs of requests the request set leaves out or does not have: {unknown}")
    functions, problems = frame.library()
    if problems:
        print("[grade] the version's library: " + "; ".join(problems), file=sys.stderr)
    expected, skipped = frame.expected(), frame.skipped()
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        graded = list(pool.map(lambda p: grade_run(frame, module, functions, p, requests[p.parent.parent.name],
                                                   expected, skipped), paths))
    if a.judge:
        with tempfile.TemporaryDirectory(prefix="grade_judge_") as tmp:
            raws = grade.judge([g["raw"] for g in graded], requests, Path(tmp), a.judge_workers)
            judge_calls(Path(tmp) / "grades_judge_calls.jsonl", raws, requests, a.runs / "grades_judge_calls.jsonl")
        for g, raw in zip(graded, raws):
            g["raw"] = raw
    rows = [row(g, requests[g["raw"]["cid"]], a.runs) for g in graded]
    tmp_out = a.runs / "grades.jsonl.part"
    tmp_out.write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows))
    os.replace(tmp_out, a.runs / "grades.jsonl")
    correct = sum(r["verdict"] == "correct" for r in rows)
    code = sum(r["code_verdict"] == "correct" for r in rows)
    pending = sum(r["decided_by"] == "pending" for r in rows)
    print(f"{correct}/{len(rows)} runs correct (code alone {code}; {pending} answers wait for the judge) "
          f"-> {a.runs / 'grades.jsonl'}")


if __name__ == "__main__":
    main()
