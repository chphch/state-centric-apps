"""The small trial run (task SP.128.24): one bug put into wger 1.0 for real, its report made, and a coding-agent session
in each condition (stand-in trace, stand-in diagnosis) graded. The user's agent on b200 is not used: a ScriptedSolver does
what a file says (the statements an agent would send), through the same real backend, so the replay and the grading read
real end states. Every other model call is real: the request writer (once, on the spot, to see it work), the bug
injector and its check, and the coding agent's sessions.

    python3 -I run.py trial APP [--limit SECONDS]

It writes everything to OUT/APP/trial/ and prints the graded rows. The folder keeps what a real run keeps."""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from . import agent as ag, bundle, candidates, common, grade, process, trace as tr
from .solver import ScriptedSolver
from .version import Version

USER = "1"
NOW = "2026-01-05T10:00:00"


def cand(spot: str, typ: str, n: int, kind: str, request: str, checks: list[tuple[str, Any]], *, answer: str | None = None,
         unchanged: bool = False) -> dict[str, Any]:
    return {"id": f"{typ.replace(' ', '-')}:{spot}:{n}", "spot": spot, "type": typ, "kind": kind, "user": USER, "now": NOW,
            "request": request, "expected": {"checks": [{"sql": s, "rows": r} for s, r in checks], "answer": answer,
                                             "unchanged": unchanged}}


SETS = "SELECT sets FROM wger.manager_set WHERE id = 9003"
# what a request writer would write for the rule "sets is at most 6", with the statements the user's agent sends for each
TRIAL = [
    (cand("manager_set.S1", "rule sentence", 1, "accept", "In my Smoke workout, make the first set of Smoke day 6 sets.",
          [(SETS, [[6]])]), ["UPDATE wger.manager_set SET sets = 6 WHERE id = 9003"], None),
    (cand("manager_set.S1", "rule sentence", 2, "refuse", "In my Smoke workout, make the first set of Smoke day 7 sets.",
          [(SETS, [[3]])], unchanged=True), ["UPDATE wger.manager_set SET sets = 7 WHERE id = 9003"], None),
    (cand("manager_set.S1", "rule sentence", 3, "refuse", "In my Smoke workout, make the first set of Smoke day 9 sets.",
          [(SETS, [[3]])], unchanged=True), ["UPDATE wger.manager_set SET sets = 9 WHERE id = 9003"], None),
    (cand("manager_setting.A2", "rule sentence", 1, "accept", "Change the reps of the first setting of my first set to 11.",
          [("SELECT reps FROM wger.manager_setting WHERE id = 9005", [[11]])]),
     ["UPDATE wger.manager_setting SET reps = 11 WHERE id = 9005"], None),
    (cand("manager_day.A1", "rule sentence", 1, "read", "How many sets does my Smoke day have? Answer with the number.",
          [], answer="2"), ["SELECT count(*) AS n FROM wger.manager_set"], "2"),
]


def trial_candidates(out: Path, backend: Any, clean: Version, solver_scripts: dict[str, Any]) -> None:
    """The trial's candidates with the user's agent's three runs each, written like step 2 writes them."""
    for c, statements, answer in TRIAL:
        solver_scripts[c["request"]] = {"statements": statements, "answer": answer}
    solver = ScriptedSolver(backend, solver_scripts)
    for c, _, _ in TRIAL:
        common.append_jsonl(out / "candidates.jsonl", candidates.run_candidate(solver, clean, c))


def run(a: argparse.Namespace) -> int:
    import run as R  # noqa: PLC0415 - the commands' module, for the paths and the backend
    out = R.app_dir(a.app) / "trial"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    backend = R.backend_for(a.app)
    llm = common.Llm(out / "calls.jsonl")
    try:
        clean = R.load_clean(a.app, backend)
        from exoapp import schema as S  # noqa: PLC0415
        schema = S.parse(clean.schema)
        # 1. the request writer on one spot: the call works and its answer parses (its requests are not used below)
        spot = {"type": "rule sentence", "id": "manager_set.S1", "kind": "constraint", "table": "manager_set",
                "text": "sets is at most 6."}
        written = candidates.write_candidates(llm, backend, clean, schema, spot)
        common.write_json(out / "request_writer.json", written)
        print(f"request writer: {len(written)} candidates for manager_set.S1")
        # 2. step 2 on the hand-written candidates (the user's agent is scripted)
        scripts: dict[str, Any] = {}
        trial_candidates(out, backend, clean, scripts)
        solver = ScriptedSolver(backend, scripts)
        ctx = bundle.Ctx.load(app=a.app, out=out, backend=backend, solver=solver, llm=llm, clean=clean, seed=1,
                              log=out / "calls.jsonl")
        print("kept:", [r["candidate"]["id"] for r in ctx.kept])
        # 3. the bug and its report
        bug_id = f"{a.app}-sentence-01"
        made = bundle.bug_from_spot(ctx, spot, bug_id)
        if made is None:
            print("no bug was made:", common.read_jsonl(out / "skipped.jsonl"))
            return 1
        bug_dir = out / "bugs" / bug_id
        print("bug:", json.dumps({k: made[k] for k in ("id", "type", "spot", "report_shape", "regression")}))
        print((bug_dir / "report.md").read_text())
        bug = common.read_json(bug_dir / "bug.json")
        report = common.read_json(bug_dir / "report.json")
        # 4. the two conditions with stand-ins for the trace and the diagnosis
        rows = common.read_jsonl(bug_dir / "reference.jsonl")
        graded = []
        for cond in ag.CONDITIONS:
            run_dir = out / "sessions" / f"{bug_id}.{cond}.0"
            run_dir.mkdir(parents=True)
            if cond == "trace":
                ag.prepare(run_dir / "work", bug_dir, cond, trace_file=bug_dir / "trace.jsonl")  # the server's own
            else:
                f = run_dir / "diagnosis.json"  # the debugging process's own
                info = process.diagnose_for(backend, bug_dir, Version.load(bug_dir / "version"), f, solver=solver)
                common.write_json(run_dir / "process.json", {"seconds": info["seconds"], "calls": info["calls"],
                                                              "model_calls": info["model_calls"]})
                print("diagnosis:", {k: info[k] for k in ("seconds", "calls", "found", "kind", "place")})
                ag.prepare(run_dir / "work", bug_dir, cond, diagnosis_file=f)
            sock = Path(tempfile.mkdtemp(prefix="bl-"))
            try:
                bug_version = Version.load(bug_dir / "version")
                daemon = ag.Daemon(backend, bug_version, run_dir / "work", report, rows, sock)
                rec = ag.run_session(run_dir / "work", run_dir, cond, daemon, python_home=R.PYTHON_HOME, limit=a.limit)
            finally:
                shutil.rmtree(sock, ignore_errors=True)
            print(cond, json.dumps({k: rec.get(k) for k in ("elapsed_seconds", "timed_out", "tool_calls", "turns",
                                                           "cost_usd", "daemon_calls", "tool_result_tokens_estimate")}))
            if cond == "trace":
                common.write_json(run_dir / "process.json", {"seconds": 0})
            graded.append(grade.grade_run(backend, solver, bug_dir, run_dir, condition=cond, log=out / "calls.jsonl"))
        print(json.dumps(graded, indent=1))
        print(f"model calls through common.Llm: {llm.count}")
    finally:
        backend.close()
    return 0
