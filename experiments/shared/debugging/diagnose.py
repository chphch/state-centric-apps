"""The way into the debugging process (README.md, section 쓰는 법): a report, the server's trace and the app in, a
diagnosis out. Steps 1 and 2 of README.md, section 과정, and the diagnosis of step 3; the coding agent that reads the
diagnosis and the app builder that takes its fix are not here.

    python3 -I experiments/shared/debugging/diagnose.py REPORT.json --trace TRACE.jsonl --schema SCHEMA.md \\
        --rules RULES.compiled.json --dsn ADMIN_DSN --db DATABASE [--documentation DOC.md] [--bodies FOLDER] \\
        [--base SCHEMA] [--agent FILE.py:FUNCTION] [--developer llm | FILE.py:FUNCTION] [--rerun-server-code] \\
        [--out DIAGNOSIS.json] [--keep-copies]

ADMIN_DSN is a superuser's connection to the app's PostgreSQL server and DATABASE the app's database there. The
process copies DATABASE (CREATE DATABASE ... TEMPLATE), so no other session may be on it: stop the server, or give a
copy made with pg_dump as DATABASE. Every copy is dropped at the end unless --keep-copies. The diagnosis goes to
--out (default: beside the report, <report>.diagnosis.json) with a Markdown view (.md) and the model calls' prompts
(.prompts.jsonl). The deployment folder of ../app_builder/deploy.py holds schema.md, rules.compiled.json,
agent_description.md and server/trace.jsonl; the trace names the documentation file itself, so --documentation is
needed only when that file has moved.

--agent names the request-solving agent that step 2 composes the request again with (confirm.Agent): without it
that test is not run. --developer names who answers the review questions of steps 1 and 2 (developer.py): `llm` is
the developer-role LLM, FILE.py:FUNCTION another developer(question, context); without it the defaults of
README.md, section 과정, stand. --rerun-server-code lets step 2 call server-side code again with its recorded input,
which repeats what that code does outside the app, so it is off by default.

From Python: diagnose(report, events=..., schema=..., rules=..., admin_dsn=..., db=...) -> the diagnosis (a dict).
The checks of a diagnosis are laid on another run with checks.evaluate_run.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

SHARED = Path(__file__).resolve().parents[1]
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))  # python -I leaves the script's folders off sys.path

from debugging import checks as K  # noqa: E402
from debugging import confirm as C  # noqa: E402
from debugging import db as D  # noqa: E402
from debugging import diagnosis as G  # noqa: E402
from debugging.calls import Calls  # noqa: E402
from debugging.developer import Developer, Seat, context_of  # noqa: E402
from debugging.developer import llm as developer_llm  # noqa: E402
from debugging.model import execution, load_report  # noqa: E402
from debugging.trace_back import candidates  # noqa: E402
from exoapp import llmcalls, pg  # noqa: E402
from exoapp import schema as S  # noqa: E402
from exoapp import trace as tracing  # noqa: E402


def diagnose(report: dict[str, Any] | str | Path, *, events: list[dict[str, Any]] | str | Path, schema: Any,
             rules: pg.Rules, admin_dsn: str, db: str, documentation: str | None = None,
             bodies: dict[str, Any] | None = None, base: str | None = None, calls: Calls | None = None,
             agent: C.Agent | None = None, developer: Developer | None = None, texts: dict[str, str] | None = None,
             rerun_server_code: bool = False, keep_copies: bool = False,
             users: list[str] | None = None) -> dict[str, Any]:
    """The diagnosis of one report (README.md, section 신고와 진단서의 형식). `developer` answers the review questions
    of steps 1 and 2 (developer.py; developer.llm is the developer-role LLM); without it the defaults stand. `texts`
    gives it the app's files as a coding agent would get them (state_spec, translated_rules, documentation)."""
    report = load_report(report)
    if not isinstance(events, list):
        events = tracing.read(events)
    calls = calls or Calls()
    ex = execution(events, report, schema)
    provenance = llmcalls.llm.provenance()
    if not ex.txns:
        return G.write(report, ex, [], [], [], [], None, [], events=events, schema=schema, copies=None,
                       calls=calls.log, provenance=provenance,
                       why_not_found="the trace holds no transaction of the report's user in its window")
    copies = D.Copies(admin_dsn, db, schema, rules, events, ex, base=base, users=users)
    try:
        ctx = C.Context(report, ex, events, schema, rules, copies, calls, [], [], documentation=documentation,
                        bodies=bodies, agent=agent, rerun_server_code=rerun_server_code)
        registered, _ = C.registered_documentation(ctx)
        seat = Seat(developer, context_of(report, schema, rules, registered, calls, texts))
        written = K.write_checks(report, schema, calls)
        evaluated = K.evaluate(written, report, ex, copies, schema)
        written, evaluated, not_a_bug = K.review(seat, report, written, evaluated, ex, copies, schema)
        if not_a_bug is not None:
            return G.write(report, ex, evaluated, [], [], [], None, seat.entries, events=events, schema=schema,
                           copies=copies, calls=calls.log, provenance=provenance, not_a_bug=not_a_bug)
        diffs = K.differences(evaluated, ex, schema, copies)
        cands = candidates(diffs, evaluated, ex, events, schema, rules, copies)
        ctx.checks, ctx.diffs = evaluated, diffs
        C.confirm(cands, ctx)
        top, note, not_a_bug = C.decide(cands, seat, ctx)
        return G.write(report, ex, evaluated, diffs, cands, top, note, seat.entries, events=events, schema=schema,
                       copies=copies, calls=calls.log, provenance=provenance, not_a_bug=not_a_bug)
    finally:
        if not keep_copies:
            copies.drop_all()


def load_agent(spec: str) -> C.Agent:
    """FILE.py:FUNCTION, loaded by its path."""
    path, _, name = spec.rpartition(":")
    loaded = importlib.util.spec_from_file_location("debugging_agent", path)
    module = importlib.util.module_from_spec(loaded)
    loaded.loader.exec_module(module)
    return getattr(module, name)


def load_developer(spec: str) -> Developer:
    """`llm` (the developer-role LLM, developer.llm) or FILE.py:FUNCTION."""
    return developer_llm if spec == "llm" else load_agent(spec)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("report")
    ap.add_argument("--trace", required=True)
    ap.add_argument("--schema", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--dsn", required=True, help="a superuser's connection to the app's PostgreSQL server")
    ap.add_argument("--db", required=True, help="the app's database (no other session on it)")
    ap.add_argument("--documentation", help="the state documentation the agent had, when the trace's file moved")
    ap.add_argument("--bodies", help="the folder of the server-side bodies (server_worker.load_bodies)")
    ap.add_argument("--base", help="the schema of the app's own tables (a port's; default <app>_app)")
    ap.add_argument("--agent", help="FILE.py:FUNCTION, the request-solving agent of step 2's recompose")
    ap.add_argument("--developer", help="who answers the review questions of steps 1 and 2: `llm` (the developer-role "
                                        "LLM) or FILE.py:FUNCTION; without it the defaults stand")
    ap.add_argument("--rerun-server-code", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--keep-copies", action="store_true")
    args = ap.parse_args(argv)
    report_path = Path(args.report)
    out = Path(args.out) if args.out else report_path.with_suffix(".diagnosis.json")
    schema = S.load(args.schema)
    rules = pg.load_rules(Path(args.rules))
    bodies = None
    if args.bodies:
        from exoapp import server_worker  # noqa: PLC0415
        bodies = server_worker.load_bodies(args.bodies)
    documentation = Path(args.documentation).read_text(encoding="utf-8") if args.documentation else None
    calls = Calls(prompts=out.with_suffix(".prompts.jsonl"))
    diag = diagnose(report_path, events=Path(args.trace), schema=schema, rules=rules, admin_dsn=args.dsn, db=args.db,
                    documentation=documentation, bodies=bodies, base=args.base, calls=calls,
                    agent=load_agent(args.agent) if args.agent else None,
                    developer=load_developer(args.developer) if args.developer else None,
                    rerun_server_code=args.rerun_server_code, keep_copies=args.keep_copies)
    out.write_text(json.dumps(diag, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    out.with_suffix(".md").write_text(G.markdown(diag), encoding="utf-8")
    first = diag["causes"][0] if diag["causes"] else None
    print(json.dumps({"diagnosis": str(out), "found": diag["found"],
                      "kind": first and first["kind"], "place": first and first["place"],
                      "undecided": diag["undecided"], "why_not_found": diag["why_not_found"],
                      "calls": len(diag["calls"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
