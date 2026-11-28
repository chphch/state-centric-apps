"""The debugging process as the experiment calls it (../../shared/debugging/README.md, section 쓰는 법): the diagnosis
of a report for the process condition, and the check of the process's checks on the bug-free run (README §채점과 판정).
Everything that names the process's code is here: `diagnose.diagnose`, `checks.evaluate_run`, `confirm.Agent`,
`developer.llm`.

The review questions of the process's steps 1 and 2 are answered by the developer-role LLM (README §debugging process;
REQUIREMENTS.md §평가, @user 2026-11-28). It is given the app's files as the coding agent gets them in `app/` (the state
spec, the translated rules and the state documentation of the buggy version), never the bug-free version, the original
app's code or the user stories.

The process works on a copy of the app's database and the server's trace. This experiment keeps both for each bug:
`trace.jsonl` and the database `state_db` for the reported run on the buggy version, `reference_trace.jsonl` and
`ref_state_db` for the same request done by the bug-free version (bundle.finish). The process copies them
(CREATE DATABASE ... TEMPLATE), so no session may be on them while it runs."""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from . import common, trace as tr
from .backend import Backend
from .version import Version, doc_text, for_agent


def _shared() -> None:
    import sys
    if str(common.SHARED) not in sys.path:
        sys.path.insert(0, str(common.SHARED))


def agent_for(solver: Any, version: Version) -> Callable[[dict[str, Any]], Any] | None:
    """The request-solving agent in the process's form (confirm.Agent: task -> the answer to the user), made from this
    experiment's solver (solver.py, `agent`): the task's `execute` sends a statement as the user on the process's copy.
    A ScriptedSolver (a trial) sends the statements it holds for the request; HarnessSolver runs the first experiment's
    agent on b200 in its sandbox, its statements relayed to `execute`. With no solver the recompose test is not run."""
    make = getattr(solver, "agent", None)
    return make(version) if make is not None else None


def diagnose_for(backend: Any, bug_dir: Path, bug_version: Version, out: Path, *, solver: Any = None,
                 rerun_server_code: bool = False) -> dict[str, Any]:
    """Make the diagnosis of the bug's report and write it to `out` (with the process's Markdown and prompts beside it).
    Returns {"seconds", "calls", "found", "kind", "place"}: what process.json keeps."""
    _shared()
    from debugging import diagnose as D  # noqa: PLC0415
    from debugging import developer  # noqa: PLC0415
    from debugging.calls import Calls  # noqa: PLC0415
    from exoapp import trace as tracing  # noqa: PLC0415
    from .version import dumps  # noqa: PLC0415
    bug = common.read_json(bug_dir / "bug.json")
    report = common.read_json(bug_dir / "report.json")
    trace = bug_dir / "trace.jsonl"
    process_report = tr.report_for_process(report, trace)
    common.write_json(out.with_name("process_report.json"), process_report)
    schema, rules = backend.spec_of(bug_version)
    bodies = None
    if bug_version.library:
        from exoapp import server_worker  # noqa: PLC0415
        folder = Path(tempfile.mkdtemp(prefix="bl-bodies-"))
        for name, text in bug_version.library.items():
            (folder / name).write_text(text, encoding="utf-8")
        bodies = server_worker.load_bodies(folder)
    calls = Calls(prompts=out.with_suffix(".prompts.jsonl"))
    t0 = time.monotonic()
    # the app's files as the coding agent gets them in app/ (agent.prepare: for_agent, Version.save), for the
    # developer-role LLM
    given = for_agent(bug_version)
    texts = {"state_spec": given.schema, "translated_rules": dumps(given.rules), "documentation": doc_text(given.doc)}
    diag = D.diagnose(process_report, events=tracing.read(trace), schema=schema, rules=rules,
                      admin_dsn=backend.dsn, db=bug["state_db"], documentation=doc_text(bug_version.doc),
                      bodies=bodies, base=backend.base, calls=calls, agent=agent_for(solver, bug_version),
                      developer=developer.llm, texts=texts, rerun_server_code=rerun_server_code,
                      users=backend.users)
    seconds = round(time.monotonic() - t0, 1)
    out.write_text(json.dumps(diag, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    from debugging import diagnosis as G  # noqa: PLC0415
    out.with_suffix(".md").write_text(G.markdown(diag), encoding="utf-8")
    first = diag["causes"][0] if diag["causes"] else None
    return {"seconds": seconds, "calls": len(diag["calls"]), "found": diag["found"],
            "kind": first and first["kind"], "place": first and first["place"], "model_calls": diag["calls"]}


def evaluate_on(backend: Any, version: Version, trace: Path, db: str, report: dict[str, Any],
                checks: list[dict[str, Any]]) -> list[bool]:
    """Each check of a diagnosis laid on one run (checks.evaluate_run): whether it passed. A check the process could not
    write (`cannot`) has no kind and is left out."""
    _shared()
    from debugging import checks as K  # noqa: PLC0415
    from exoapp import trace as tracing  # noqa: PLC0415
    schema, rules = backend.spec_of(version)
    run_report = tr.report_for_process(report, trace)
    done = K.evaluate_run([c for c in checks if c.get("kind")], run_report, tracing.read(trace), schema=schema,
                          rules=rules, admin_dsn=backend.dsn, db=db, base=backend.base)
    return [bool(c.get("passed")) for c in done]


def confirmation(backend: Any, diagnosis: Path, bug_dir: Path, bug_version: Version, ref_version: Version) -> bool | None:
    """README §채점과 판정: the checks of the diagnosis all hold on the run in which the bug-free version did the reported
    request, and at least one fails on the reported run. None when the diagnosis wrote no check."""
    from .grade import confirmation_verdict
    d = json.loads(Path(diagnosis).read_text(encoding="utf-8"))
    checks = [c for c in d.get("checks", []) if c.get("kind")]
    if not checks:
        return None
    bug = common.read_json(bug_dir / "bug.json")
    report = common.read_json(bug_dir / "report.json")
    on_ref = evaluate_on(backend, ref_version, bug_dir / "reference_trace.jsonl", bug["ref_state_db"], report, checks)
    on_bug = evaluate_on(backend, bug_version, bug_dir / "trace.jsonl", bug["state_db"], report, checks)
    return confirmation_verdict(on_ref, on_bug)
