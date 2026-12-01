"""Where this experiment touches the server's trace and the debugging process's report and diagnosis, which other work
makes (research-radar task-tree SP.128.9). They are read and written through the functions here and nowhere else, so
when those formats change this file is the only one to change.

The trace is the server's (../../shared/exoapp/README.md, section trace; exoapp/trace.py): JSON lines, oldest first, each
with `t` and `kind`; transactions and statements carry the `session` of the interface that sent them. This experiment
runs each request through its own interface and names the session after the request (real.py make_trace: the session is
the candidate's id), so the lines of the reported request are the ones whose session is the report's `candidate`.
`trace_until` gives the lines up to and including the report's request; `request_range` the lines (1-based, first and
last) that belong to it.

The formats of the report (`exoapp-report/1`), of the diagnosis (`exoapp-diagnosis/1`) and of the checks, and the ids of
the nine bug types, are the process's (../shared/debugging/README.md, section 신고와 진단서의 형식). What the experiment
does with them is in this file, one function each: `report_for_process` writes the report, `read_diagnosis` reads the
diagnosis, `TYPE_ID` names the types. The process's own code is called from process.py."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import common

# The experiment's name of each bug type -> the id of the process (debugging README, 유형과 자리의 이름).
TYPE_ID = {"state documentation": "state_documentation", "agent planning": "agent_planning",
           "state schema": "state_schema", "rule sentence": "rule_sentence", "translated sql": "rule_translation",
           "stale row": "leftover_rows", "state-code link": "state_code_connection", "code library": "library_code",
           "concurrency": "concurrency_timeout"}
TYPE_NAME = {v: k for k, v in TYPE_ID.items()}
SHAPE_ID = {"unexpected change": "unwanted_change", "wrong value": "wrong_value", "missing change": "missing_change",
            "accept-refuse reversed": "acceptance_reversed", "wrong answer": "wrong_answer",
            "outside result differs": "outside_effect"}


def _checks_text(items: list[dict[str, Any]]) -> str:
    return "; ".join(f"reading the data with `{c['sql']}` gives {json.dumps(c['rows'], default=str)}" for c in items)


def report_for_process(report: dict[str, Any], trace: Path) -> dict[str, Any]:
    """The report as `exoapp-report/1`: the user, the session the request ran in, the real times of its first and last
    trace line (`at`, `until`), the request, and what the user saw and expected as text. Nothing in it names the bug. The
    agent's answer is given when the request asks a question."""
    events = [json.loads(x) for x in Path(trace).read_text(encoding="utf-8").splitlines() if x.strip()]
    mine = [e for e in events if e.get("session") == common.opaque(report["candidate"]) and e.get("t")]
    exp, act = report["expected"], report["actual"]
    saw = _checks_text(act.get("checks", []))
    if exp.get("unchanged") is True:
        saw = (saw + "; " if saw else "") + ("the user's data changed" if act.get("state_changed")
                                             else "the user's data did not change")
    want = _checks_text(exp.get("checks", []))
    if exp.get("unchanged"):
        want = (want + "; " if want else "") + "the user's data does not change"
    out = {"format": "exoapp-report/1", "id": report["id"], "user": report["user"], "session": common.opaque(report["candidate"]),
           "at": mine[0]["t"], "until": mine[-1]["t"], "request": report["request"], "actual": saw, "expected": want}
    if exp.get("answer") is not None:
        out["answer"] = act.get("answer") or ""
        out["expected"] = f"the answer is {exp['answer']}"
    return out


def read_diagnosis(path: Path) -> dict[str, Any]:
    """What a diagnosis says the bug is, as {"found", "type": the experiment's name or None, "place"}: its first cause,
    which is the process's answer."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    causes = d.get("causes") or []
    if not d.get("found") or not causes:
        return {"found": False, "type": None, "place": None}
    c = causes[0]
    return {"found": True, "type": TYPE_NAME.get(c.get("kind")), "place": c.get("place")}


def _belongs(entry: dict[str, Any], report: dict[str, Any]) -> bool:
    return entry.get("session") == common.opaque(report.get("candidate", ""))


def trace_until(trace: Path, report: dict[str, Any]) -> list[str]:
    """The trace's lines up to and including the last entry of the report's request, as the server wrote them, and of
    the rival transaction that ran with it (a concurrency bug's, common.rival_session). The rival of the overwrite way
    commits after the request's last statement; without its lines the trace condition would lack what the process
    reads, which is the whole trace file (process.diagnose_for), against README §목표 (the two conditions' information
    comes from the same trace)."""
    lines = Path(trace).read_text(encoding="utf-8").splitlines()
    rival = common.rival_session(common.opaque(report.get("candidate", "")))
    last = 0
    for i, line in enumerate(lines, 1):
        try:
            e = json.loads(line)
            if _belongs(e, report) or e.get("session") == rival:
                last = i
        except json.JSONDecodeError:
            continue
    if last == 0:
        raise LookupError(f"no entry of request {report.get('candidate')} in {trace}")
    return lines[:last]


def request_range(lines: list[str], report: dict[str, Any]) -> dict[str, int]:
    """{"first": n, "last": m}: the lines of the trace_until output that are the reported request's."""
    hits = [i for i, line in enumerate(lines, 1) if _belongs(json.loads(line), report)]
    return {"first": hits[0], "last": hits[-1]}


def trace_for(trace: Path, report: dict[str, Any]) -> tuple[str, dict[str, int]]:
    lines = trace_until(trace, report)
    return "\n".join(lines) + "\n", request_range(lines, report)


def diagnosis_for(diagnosis: Path) -> str:
    """The diagnosis file the process wrote for a report, as the coding agent reads it (the file as it is)."""
    return Path(diagnosis).read_text(encoding="utf-8")


# ── the stand-in for the diagnosis, until the process writes real ones ─────────────────────────────────────────
def fake_diagnosis(path: Path, report: dict[str, Any], bug: dict[str, Any], *, correct: bool = True) -> None:
    """A diagnosis in `exoapp-diagnosis/1`'s shape whose first cause names the bug's type and place (correct) or another
    type (not): the stand-in for what the process will write."""
    t = bug["type"] if correct else next(x for x in common.TYPES if x != bug["type"])
    d = {"format": "exoapp-diagnosis/1", "report": report["id"], "found": True,
         "causes": [{"kind": TYPE_ID[t], "place": bug.get("place") if correct else None,
                     "evidence": ["(stand-in: the debugging process writes the real evidence)"],
                     "fix": {"step": None, "artifact": "nothing", "what": "(stand-in)", "rows": []}}],
         "undecided": None, "why_not_found": None, "checks": [], "differences": [], "candidates": [], "developer": [],
         "calls": [], "code": {"stand_in": True}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
