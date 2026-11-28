"""Step 2 (README §버그 묶음을 만드는 순서, 2단계): request candidates for each spot, written by a call that sees only that spot
and a summary of the user's data, then run once by the user's agent on the bug-free version (one run per request, as in
the first experiment: REQUIREMENTS.md §평가, @user 2026-11-28). A candidate the agent does in that run is kept, and that
run is its recorded run. One it fails is run once more: done the second time, it is a candidate for the agent-planning
type (the same documentation produced both a success and a failure, so the first run's failure is the agent's) and the
second run is its recorded run; failed again, it is dropped (the request, the expected result or the agent is at fault,
not an app we can break).

A candidate is a dict {"id", "spot", "type", "kind", "user", "now", "request", "expected"}; expected is
{"checks": [{"sql", "rows"}], "answer", "unchanged"} as backend.judge reads it."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import common
from .backend import Backend, Solver, judge
from .version import Version

RUN_SEED = 100  # a request's one run, with the first experiment's seed (README §요청을 푸는 agent)
AGAIN_SEED = 101  # the second run of a candidate whose one run failed (README 2단계: the agent-planning reports)
MAX_PER_SPOT = 4
KINDS = ("accept", "refuse", "trigger", "write", "read")


def table_context(schema: Any, spot: dict[str, Any]) -> str:
    """What the request writer sees besides the spot: the table the spot belongs to (its line and its columns), so the
    SELECTs it writes name real columns. A state constraint across tables names its tables in its sentence."""
    names = [spot.get("table")] if spot.get("table") and spot.get("table") != "across" else []
    names += [n.split(".", 1)[-1] for n in re.findall(r"\b\w+\.\w+\b", spot.get("text", "")) if schema.table(n)]
    seen, out = set(), []
    for n in names:
        t = schema.table(n) if n else None
        if t is None or t.name in seen:
            continue
        seen.add(t.name)
        cols = "\n".join(f"- `{c.name}` ({c.type}): {c.holds.clean}" for c in t.columns)
        out.append(f"{t.qualified}: {t.one_line.clean if t.one_line else ''}\n{cols}")
    return "\n\n".join(out)


def request_prompt(spot: dict[str, Any], context: str, facts: str) -> str:
    return (f"The part of the app (a {spot['type']} spot, kind {spot['kind']}, id {spot['id']}):\n{spot['text']}\n\n"
            f"The table it belongs to:\n{context or '(none)'}\n\nWhat the user's data holds:\n{facts}\n")


def _clean(r: Any, spot: dict[str, Any], n: int, default_user: str) -> dict[str, Any] | None:
    """One request as the writer gave it, checked in code; None when it cannot be used (a check that is not a SELECT
    is dropped with its request: the check runs against the end state and must not change it)."""
    if not isinstance(r, dict) or not str(r.get("request", "")).strip():
        return None
    exp = r.get("expected") if isinstance(r.get("expected"), dict) else {}
    checks = []
    for c in exp.get("checks") or []:
        sql = str((c or {}).get("sql", "")).strip().rstrip(";")
        if not re.match(r"(?is)^\s*(select|with)\b", sql) or re.search(r"(?i)\b(insert|update|delete|drop|alter)\b", sql):
            return None
        checks.append({"sql": sql, "rows": c.get("rows") or []})
    answer = exp.get("answer")
    if not checks and answer is None and not exp.get("unchanged"):
        return None
    kind = r.get("kind") if r.get("kind") in KINDS else "write"
    return {"id": f"{spot['type'].replace(' ', '-')}:{spot['id']}:{n}", "spot": spot["id"], "type": spot["type"],
            "kind": kind, "user": str(r.get("user") or default_user), "now": str(r.get("now") or ""),
            "request": str(r["request"]).strip(),
            "expected": {"checks": checks, "answer": None if answer is None else str(answer),
                         "unchanged": bool(exp.get("unchanged"))}}


def parse_requests(obj: Any, spot: dict[str, Any], default_user: str) -> list[dict[str, Any]]:
    rows = obj.get("requests") if isinstance(obj, dict) else obj
    out = []
    for r in (rows or [])[:MAX_PER_SPOT]:
        c = _clean(r, spot, len(out) + 1, default_user)
        if c is not None:
            out.append(c)
    return out


def write_candidates(llm: common.Llm, backend: Backend, version: Version, schema: Any, spot: dict[str, Any]
                     ) -> list[dict[str, Any]]:
    """The request writer's candidates for one spot."""
    prompt = request_prompt(spot, table_context(schema, spot), backend.facts(version, backend.user))
    obj = llm.json("request writer", prompt, common.prompt_file("request_writer.md"), tag=spot["id"])
    return parse_requests(obj, spot, backend.user)


def classify(first: bool, again: bool | None) -> str:
    """kept (done in its one run), planning (failed, then done when run once more: the agent does it on this
    documentation sometimes), dropped (failed twice)."""
    return "kept" if first else ("planning" if again else "dropped")


def run_candidate(solver: Solver, clean: Version, cand: dict[str, Any]) -> dict[str, Any]:
    """The agent's run of the candidate on the bug-free version, and a second run when that one failed. The record keeps
    every run (statements, answer, outcomes) and the run that did it as the recorded run; a planning candidate also keeps
    the failed first run as `failed` (its report, bundle.bug_planning)."""
    first = solver.solve(clean, cand, RUN_SEED)
    runs = [dict(first, seed=RUN_SEED, success=judge(cand, first))]
    if not runs[0]["success"]:
        again = solver.solve(clean, cand, AGAIN_SEED)
        runs.append(dict(again, seed=AGAIN_SEED, success=judge(cand, again)))
    status = classify(runs[0]["success"], runs[1]["success"] if len(runs) > 1 else None)
    rec = {"candidate": cand, "status": status, "successes": sum(1 for r in runs if r["success"]), "runs": runs}
    if status == "kept":
        rec["recorded"] = runs[0]
    elif status == "planning":
        rec["failed"], rec["recorded"] = runs[0], runs[1]
    return rec


def stage2(llm: common.Llm, backend: Backend, solver: Solver, clean: Version, schema: Any,
           spots: list[dict[str, Any]], out: Path, workers: int = 1) -> list[dict[str, Any]]:
    """Candidates and their runs for each of `spots`, appended to out/candidates.jsonl (a spot already there is not done
    again, so an interrupted run goes on where it stopped). `workers` spots go at once (their request writing and their
    agent runs), each record appended as it is made: the agent's runs are the step's time on b200."""
    import threading  # noqa: PLC0415
    from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415
    path = out / "candidates.jsonl"
    done = {r["candidate"]["spot"] + "|" + r["candidate"]["type"] for r in common.read_jsonl(path)}
    done |= {r["spot"] + "|" + r["type"] for r in common.read_jsonl(out / "spots_done.jsonl")}
    todo = [s for s in spots if s["id"] + "|" + s["type"] not in done]
    lock = threading.Lock()
    made: list[dict[str, Any]] = []

    def one(spot: dict[str, Any]) -> None:
        cands = write_candidates(llm, backend, clean, schema, spot)
        for cand in cands:
            rec = run_candidate(solver, clean, cand)
            with lock:
                common.append_jsonl(path, rec)
                made.append(rec)
        with lock:
            common.append_jsonl(out / "spots_done.jsonl", {"spot": spot["id"], "type": spot["type"],
                                                           "written": len(cands)})

    if workers <= 1:
        for spot in todo:
            one(spot)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for f in [pool.submit(one, s) for s in todo]:
                f.result()
    return made


FIRST = "first experiment"  # the type of a regression request taken from the first experiment


def from_first_experiment(grades: list[dict[str, Any]], runs: Path, user: str, seed: int = RUN_SEED
                          ) -> list[dict[str, Any]]:
    """The first experiment's requests the bug-free version did in their one run (README §채점과 판정, 회귀 요청 묶음), as
    kept records the regression pool reads (bundle.Ctx.extra): from its grades (../../story_success/scripts/
    story_grade.py, one row per run: cid, seed, verdict) the correct runs of `seed`, and from each run's run.json the
    statements the agent committed. The request has no checks of ours: a regression request is compared by its
    statements' outcomes and the end state (agent.compare), which need none."""
    from .solver import committed  # noqa: PLC0415
    out = []
    for g in sorted(grades, key=lambda g: g["cid"]):
        if g.get("verdict") != "correct" or int(g.get("seed", -1)) != seed:
            continue
        run = runs / g["cid"] / f"seed{seed}" / "run.json"
        if not run.exists():
            continue
        ran = common.read_json(run)
        statements = committed(ran.get("calls") or [])
        if not statements:  # an ask request that only read: nothing to replay that a fix could break
            continue
        cand = {"id": f"first:{g['cid']}", "spot": f"first:{g['cid']}", "type": FIRST, "kind": "write", "user": user,
                "now": str(ran.get("now") or ""), "request": str(g.get("request") or g["cid"]),
                "expected": {"checks": [], "answer": None, "unchanged": False}}
        out.append({"candidate": cand, "status": "kept", "successes": 1,
                    "recorded": {"statements": statements, "seed": seed, "from": str(run)}})
    return out
