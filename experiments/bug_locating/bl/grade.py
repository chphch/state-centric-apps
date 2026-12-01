"""Grading (README §채점과 판정): code decides, from the agent's answer and the files it left, whether it found the bug and
whether it fixed it. Nothing here asks a model except the app builder's retranslation of a sentence the agent changed
(the same call that put the bug in) and, for a documentation fix, the user's agent solving the report's request once.

found   the answer's type is the bug's type and, for a type that has a spot, the spot's name is the bug's spot
fixed   by type:
          state schema, rule sentence, translated sql, state-code link, code library: the report's request and every
            regression request (both halves) end as they did on the reference version: each statement taken or
            refused alike with the same rows, and the same end state
          state documentation: the app replays the same, and the user's agent does the report's request in its one
            run on the fixed documentation
          stale row: the SQL the agent wrote, run on the stale rows, leaves the same state as the reference start state,
            and the replay criterion holds from it
          agent planning, concurrency: the app is unchanged (the replay criterion then holds as it did)"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import agent as ag, common
from .backend import Backend, Solver, judge
from .candidates import RUN_SEED
from . import trace as tr
from .trace import TYPE_NAME
from .version import Version

NO_SPOT = ("agent planning", "concurrency")


def norm_spot(s: Any) -> str:
    """A spot name as compared: lower case, no quotes, the app's prefix off a table name (wger.manager_set.S1 and
    manager_set.S1 are the same rule; wger.manager_set#4 and manager_set#4 the same item)."""
    t = str(s or "").strip().strip("`'\"").lower()
    if "#" in t:
        table, _, n = t.rpartition("#")
        return f"{table.split('.')[-1]}#{n.strip()}"
    parts = t.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else t


def found(bug: dict[str, Any], answer: dict[str, Any] | None) -> tuple[bool, dict[str, Any]]:
    """Whether the answer names the bug, and notes: the answer's type was not one of the nine labels, the type was
    right but the spot's name differs."""
    notes = {"invalid_type": False, "type_right_spot_wrong": False}
    if not answer:
        return False, notes
    t = str(answer.get("type", "")).strip().lower()
    t = TYPE_NAME.get(t, t)  # the answer names the type by the process's id (debugging README)
    if t not in common.TYPES:
        notes["invalid_type"] = True
        return False, notes
    if t != bug["type"]:
        return False, notes
    if bug["type"] in NO_SPOT:
        return True, notes
    ok = norm_spot(answer.get("place", answer.get("spot"))) == norm_spot(bug.get("place") or bug["spot"])
    notes["type_right_spot_wrong"] = not ok
    return ok, notes


SENTENCE = re.compile(r"(?m)^- `([\w.]+)` (.*?)(?: — basis: .*)?$")


def changed_sentences(before: str, after: str) -> list[str]:
    a = {m.group(1): m.group(2) for m in SENTENCE.finditer(before)}
    b = {m.group(1): m.group(2) for m in SENTENCE.finditer(after)}
    return sorted(k for k in b if k in a and a[k] != b[k])


def fixed_version(backend: Backend, bug: Version, work_app: Path, log: Any = None) -> Version:
    """The app the agent left, made ready to run: a changed rule sentence is translated again (the app builder's
    step 2 for those rules), and the documentation is made again from the state spec and rules unless the agent edited
    the documentation itself."""
    v = ag.version_from_work(work_app.parent, bug, work_app)
    v.name = bug.name + "-fixed"
    changed = changed_sentences(bug.schema, v.schema)
    if changed:
        v = backend.retranslate(v, changed, log)
    elif v.schema != bug.schema:  # a spec edit outside the sentences: step 2 stamps the rules for the new spec
        v.rules = backend.stamp(v)
    if v.doc == bug.doc and (v.schema != bug.schema or v.rules != bug.rules or v.library != bug.library):
        v.doc = backend.render_doc(v)
    return v


def replay_all(backend: Backend, v: Version, rows: list[dict[str, Any]], roles: tuple[str, ...] = ("report", "visible", "hidden")
               ) -> dict[str, Any]:
    """Every reference request replayed on `v`: {"same": n, "total": m, "differs": [ids]}."""
    bad, total = [], 0
    for r in rows:
        if r["role"] not in roles:
            continue
        c = r["candidate"]
        total += 1
        out = backend.replay(v, r["statements"], c["user"], c["now"], initial=v.initial,
                             checks=[x["sql"] for x in c["expected"]["checks"]])
        if not ag.same_as_reference(out, r["reference"]):
            bad.append(c["id"])
    return {"same": total - len(bad), "total": total, "differs": bad}


def grade_fix(backend: Backend, solver: Solver, bug: dict[str, Any], bug_version: Version, report: dict[str, Any],
              rows: list[dict[str, Any]], run_dir: Path, log: Any = None) -> dict[str, Any]:
    """Whether the agent's files and row fix make the bug fixed (the table above)."""
    t = bug["type"]
    work_app = run_dir / "app_after"
    if not (work_app / "state_spec.md").exists():
        return {"fixed": False, "why": "no files left"}
    try:
        v = fixed_version(backend, bug_version, work_app, log)
    except Exception as e:  # noqa: BLE001 - files that do not read or an app that does not build are not a fix
        return {"fixed": False, "why": f"{type(e).__name__}: {str(e)[:300]}"}
    unchanged = v.digest() == bug_version.digest()
    if t in NO_SPOT:
        return {"fixed": unchanged, "why": "" if unchanged else "the app was changed"}
    if t == "stale row":
        return _grade_row_fix(backend, bug, bug_version, v, report, rows, run_dir)
    if unchanged:
        return {"fixed": False, "why": "the app was not changed"}
    res = replay_all(backend, v, rows)
    if res["differs"]:
        return {"fixed": False, "why": f"{len(res['differs'])} of {res['total']} requests end differently",
                "replay": res}
    if t == "state documentation":
        cand = next(r["candidate"] for r in rows if r["role"] == "report")
        done = judge(cand, solver.solve(v, cand, RUN_SEED))  # one run, as every request (README §채점과 판정)
        return {"fixed": done, "why": "" if done else "the agent did not do it on the fixed documentation",
                "replay": res, "agent_runs": [done]}
    return {"fixed": True, "why": "", "replay": res}


def _grade_row_fix(backend: Backend, bug: dict[str, Any], bug_version: Version, v: Version, report: dict[str, Any],
                   rows: list[dict[str, Any]], run_dir: Path) -> dict[str, Any]:
    sql = [s.strip() for s in (run_dir / "row_fix.sql").read_text(encoding="utf-8").splitlines() if s.strip()] \
        if (run_dir / "row_fix.sql").exists() else []
    if not sql:
        return {"fixed": False, "why": "no row fix"}
    user, now = report["user"], report["when"]
    name = f"fixrow_{bug['id']}_{run_dir.name}".replace("-", "_")[:60]
    # the coding agent corrects the rows as the app's developer, not through a user's agent interface (README
    # §채점과 판정): as the owner, with the app's triggers and state constraints, and a refusal is the reason it failed
    snap, errors = backend.snapshot_after_owner(v, sql, now, name, initial=bug_version.initial)
    if errors:
        return {"fixed": False, "why": f"the row fix failed: {errors[0]['error'][:200]}", "errors": errors}
    got = backend.replay(v, [], user, now, initial=snap).get("state_hash")
    want = backend.replay(bug_version, [], user, now, initial=bug["base_initial"]).get("state_hash")
    if got != want:
        return {"fixed": False, "why": "the state after the row fix is not the reference state"}
    after = v.copy(v.name + "-rows")
    after.initial = snap
    res = replay_all(backend, after, rows)
    return {"fixed": not res["differs"], "why": "" if not res["differs"] else "requests end differently after the fix",
            "replay": res}


def backend_confirmation(backend: Backend, diag: Path, bug_dir: Path, bug_version: Version) -> bool | None:
    """The check of the process's checks on the bug-free run (process.confirmation); None with a backend that has no
    database (the fakes) or a diagnosis without checks."""
    if not hasattr(backend, "spec_of"):
        return None
    from . import process
    return process.confirmation(backend, diag, bug_dir, bug_version, Version.load(bug_dir / "ref_version"))


def confirmation_verdict(passes_on_clean_run: list[bool], passes_on_failed_run: list[bool]) -> bool:
    """README §채점과 판정, 1단계의 확인이 맞았는지: the checks (확인) the process wrote all hold on the run in which the
    bug-free version did the request, and at least one fails on the reported run."""
    return bool(passes_on_clean_run) and all(passes_on_clean_run) and not all(passes_on_failed_run)


def grade_run(backend: Backend, solver: Solver, bug_dir: Path, run_dir: Path, *, condition: str, rep: int = 0,
              log: Any = None) -> dict[str, Any]:
    """The row for one session: found, fixed and what the session cost."""
    bug = common.read_json(bug_dir / "bug.json")
    report = common.read_json(bug_dir / "report.json")
    rows = common.read_jsonl(bug_dir / "reference.jsonl")
    bug_version = Version.load(bug_dir / "version")
    session = common.read_json(run_dir / "session.json")
    answer = ag.read_answer(run_dir)
    if session.get("is_error") and not session.get("tool_calls") and not session.get("timed_out"):
        # the session never worked (a usage limit, an API error): it is not a result, run it again
        raise RuntimeError(f"the session did not run: {session.get('result_text') or session.get('subtype')}")
    timed_out = bool(session.get("timed_out"))
    ok, notes = (False, {"invalid_type": False, "type_right_spot_wrong": False}) if timed_out \
        else found(bug, answer)
    fix = {"fixed": False, "why": "timed out"} if timed_out else grade_fix(backend, solver, bug, bug_version, report,
                                                                          rows, run_dir, log)
    row = {"bug": bug["id"], "app": bug["app"], "type": bug["type"], "shape": bug["report_shape"],
           "condition": condition, "rep": rep, "effort": session.get("effort"), "found": ok, "fixed": bool(fix["fixed"]), "fix_why": fix.get("why", ""),
           **notes, "timed_out": timed_out, "no_answer": answer is None,
           "tool_result_tokens": session.get("tool_result_tokens_estimate"),
           "elapsed_seconds": session.get("elapsed_seconds"), "turns": session.get("turns"),
           "cost_usd": session.get("cost_usd")}
    diag = run_dir / "work" / "input" / "diagnosis.json"  # the process condition's: was its answer right
    p = run_dir / "process.json"  # what the debugging process wrote about itself (its time)
    if diag.exists():
        got = tr.read_diagnosis(diag)
        same = got["type"] == bug["type"] and (bug["type"] in NO_SPOT
                                                or norm_spot(got["place"]) == norm_spot(bug.get("place") or bug["spot"]))
        row |= {"diagnosis_correct": bool(got["found"] and same),
                "confirmation_correct": backend_confirmation(backend, diag, bug_dir, bug_version),
                "process_seconds": common.read_json(p).get("seconds") if p.exists() else None}
    common.write_json(run_dir / "grade.json", row)
    return row
