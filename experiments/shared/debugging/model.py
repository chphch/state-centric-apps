"""What the debugging process shares with the second experiment's runner (README.md, section 신고와 진단서의 형식): the
ids of the nine kinds of bug, the six shapes of a difference and the eight tests, the report file, and the request's
execution that a report points to in the server's trace (../exoapp/README.md, section trace).

    load_report(path_or_dict) -> dict          a report, checked (ReportError lists every problem)
    execution(events, report, schema)          the transactions, statements and server-side code runs of the request
    history(events, before_line, schema)       for each row, the last committed change of each column before a line
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

KINDS = ("state_documentation", "agent_planning", "state_schema", "rule_sentence", "rule_translation",
         "leftover_rows", "state_code_connection", "library_code", "concurrency_timeout")
SHAPES = ("unwanted_change", "wrong_value", "missing_change", "acceptance_reversed", "wrong_answer", "outside_effect")
TESTS = ("disable_and_replay", "ask_sentence", "compare_documentation", "recompose", "find_leftover_rows",
         "compare_delivery", "rerun_code", "replay_alone")
REPORT_FORMAT = "exoapp-report/1"
DIAGNOSIS_FORMAT = "exoapp-diagnosis/1"

# What each kind's fix is and the app builder step it goes back to (README.md, section 버그의 유형, the second table):
# (step or None, artifact, what to fix).
FIX: dict[str, tuple[int | None, str, str]] = {
    "state_documentation": (3, "state documentation", "Make the state documentation again from the state spec and "
                            "register it (app builder step 3); a description the state spec lacks goes into the state "
                            "spec first (step 1)."),
    "agent_planning": (None, "nothing", "Nothing in the app: the agent composed a wrong statement from correct "
                       "documentation. When the same failure recurs, strengthen the documentation."),
    "state_schema": (1, "state spec", "The table or column of the state schema (app builder step 1); the rows that "
                     "exist move with it."),
    "rule_sentence": (1, "state spec", "The rule's sentence (app builder step 1); step 2 translates it again."),
    "rule_translation": (2, "translated rules", "Add the failing write as an example of the rule and translate the "
                         "rule again (app builder step 2)."),
    "leftover_rows": (None, "rows", "A statement that fixes the rows an earlier version of the rule wrote, which the "
                      "developer reviews before it runs; the rules stay as they are."),
    "state_code_connection": (1, "state spec", "The library interface's declaration of what the code follows or "
                              "writes (app builder step 1), or the part that connects the code to its table (step 3)."),
    "library_code": (3, "library code", "The library code: code that follows the state goes back to app builder step "
                     "3, an SQL function to step 2."),
    "concurrency_timeout": (None, "framework", "Run the request again when such failures are rare; when they are "
                            "frequent, narrow what the check reads or lengthen the time it waits (the framework)."),
}

# When candidates of several kinds are confirmed for a report, the kind earlier here is the diagnosis' answer and the
# later ones are explained by it (README.md, section 과정, step 2): an aborted or timed-out transaction explains
# whatever else its replay shows, rows an earlier version wrote explain the rule that read them, and so on down to the
# agent's planning, which is what is left when the app is not at fault.
PRECEDENCE = ("concurrency_timeout", "leftover_rows", "state_code_connection", "library_code", "state_schema",
              "rule_translation", "rule_sentence", "state_documentation", "agent_planning")


class ReportError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("the report does not fit exoapp-report/1:\n" + "\n".join(f"  {p}" for p in problems))


def parse_time(text: str) -> dt.datetime:
    when = dt.datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ValueError(f"{text!r} has no time zone")
    return when


def load_report(source: str | Path | dict[str, Any]) -> dict[str, Any]:
    report = dict(source) if isinstance(source, dict) else json.loads(Path(source).read_text(encoding="utf-8"))
    problems = []
    if report.get("format") != REPORT_FORMAT:
        problems.append(f"format is {report.get('format')!r}, not {REPORT_FORMAT!r}")
    for key in ("id", "user", "at", "request", "actual", "expected"):
        if report.get(key) in (None, ""):
            problems.append(f"{key} is missing")
    for key in ("at", "until"):
        if report.get(key):
            try:
                parse_time(str(report[key]))
            except ValueError as e:
                problems.append(f"{key}: {e}")
    if report.get("at") and report.get("until") and not problems:
        if parse_time(report["until"]) < parse_time(report["at"]):
            problems.append("until is before at")
    if problems:
        raise ReportError(problems)
    report["user"] = str(report["user"])
    return report


# ── the request's execution in the trace ─────────────────────────────────────────────────────────────────────────
def key_columns(schema: Any, table: str, image: dict[str, Any] | None = None) -> list[str]:
    """A table's key columns as the state schema marks them (`, key`), else every column of the image."""
    t = schema.table(table)
    cols = t.key_columns if t is not None else []
    return cols or sorted(image or {})


def row_key(schema: Any, table: str, image: dict[str, Any]) -> str:
    """A row's key as text: `id=s_bench1`, or `a=1, b=2` for a key of several columns."""
    return ", ".join(f"{c}={image.get(c)}" for c in key_columns(schema, table, image))


@dataclass
class Execution:
    """What the report's request did, as the trace holds it."""
    user: str
    session: str | None
    txns: list[str]  # in the order they began
    begins: dict[str, dict[str, Any]]
    ends: dict[str, dict[str, Any]]
    statements: list[dict[str, Any]]  # trace order; also the statements the interface refused before the database
    code_runs: list[dict[str, Any]] = field(default_factory=list)

    @property
    def lines(self) -> tuple[int, int]:
        seen = [e["line"] for e in (*self.begins.values(), *self.ends.values(), *self.statements, *self.code_runs)]
        return (min(seen), max(seen)) if seen else (0, 0)

    @property
    def first_line(self) -> int:
        return self.begins[self.txns[0]]["line"] if self.txns else self.lines[0]

    def committed(self, txn: str | None) -> bool:
        end = self.ends.get(txn or "")
        return bool(end and end.get("committed"))

    def outcome(self, txn: str | None) -> str | None:
        end = self.ends.get(txn or "")
        return end.get("outcome") if end else None

    def kept_lines(self) -> list[int]:
        """The lines of the request's committed units (ends and code runs): rewind.restore_before(keep=) keeps them,
        so the copy is the state just after the request."""
        return sorted([e["line"] for t, e in self.ends.items() if e.get("committed")]
                      + [c["line"] for c in self.code_runs if c.get("committed")])

    def changes(self, *, committed_only: bool = True) -> list[dict[str, Any]]:
        """Every row change of the request with where it came from: `source` statement (with its `n`), commit (what
        ran at COMMIT) or code (a server-side code run); `committed` says whether it stayed."""
        out = []
        for s in self.statements:
            if not s.get("txn"):
                continue
            kept = self.committed(s["txn"])
            for c in s.get("changes") or []:
                if kept or not committed_only:
                    out.append({**c, "line": s["line"], "txn": s["txn"], "n": s.get("n"), "source": "statement",
                                "committed": kept})
        for txn, end in self.ends.items():
            kept = bool(end.get("committed"))
            for c in (end.get("commit") or {}).get("changes") or []:
                if kept or not committed_only:
                    out.append({**c, "line": end["line"], "txn": txn, "n": None, "source": "commit",
                                "committed": kept})
        for run in self.code_runs:
            kept = bool(run.get("committed"))
            for c in run.get("changes") or []:
                if kept or not committed_only:
                    out.append({**c, "line": run["line"], "txn": None, "n": None, "source": "code",
                                "function": run.get("function"), "committed": kept})
        return sorted(out, key=lambda c: c["line"])

    def summary(self) -> dict[str, Any]:
        return {"user": self.user, "session": self.session, "transactions": list(self.txns),
                "code_runs": [{"function": c.get("function"), "row": c.get("row"), "line": c["line"]}
                              for c in self.code_runs],
                "lines": list(self.lines)}


def _in_window(e: dict[str, Any], at: dt.datetime, until: dt.datetime | None) -> bool:
    when = dt.datetime.fromisoformat(e["t"])
    return when >= at and (until is None or when <= until)


def execution(events: list[dict[str, Any]], report: dict[str, Any], schema: Any) -> Execution:
    """The request a report names (README.md, section 신고): the user's transactions that began between `at` and
    `until` (and in `session`, when the report names one), or, without `until`, the one transaction
    trace.find_transaction finds; the statements the interface refused in that window; and the server-side code runs
    on the queue rows those transactions added."""
    from exoapp import trace as tracing  # noqa: PLC0415

    user, session = str(report["user"]), report.get("session")
    at = parse_time(report["at"])
    until = parse_time(report["until"]) if report.get("until") else None

    def ours(e: dict[str, Any]) -> bool:
        return str(e.get("user")) == user and (session is None or e.get("session") == session)

    begins_all = [e for e in events if e.get("kind") == "transaction" and e.get("phase") == "begin" and ours(e)]
    if until is not None:
        chosen = [b["txn"] for b in begins_all if _in_window(b, at, until)]
    else:
        mine = [e for e in events if not (e.get("kind") == "transaction" and e.get("phase") == "begin") or ours(e)]
        tid = tracing.find_transaction(mine, user, at)
        chosen = [tid] if tid else []
    begins = {b["txn"]: b for b in begins_all if b["txn"] in chosen}
    ends = {e["txn"]: e for e in events if e.get("kind") == "transaction" and e.get("phase") == "end"
            and e.get("txn") in begins}
    statements = [e for e in events if e.get("kind") == "statement" and (
        e.get("txn") in begins or (not e.get("txn") and ours(e) and until is not None and _in_window(e, at, until)))]
    ex = Execution(user, session, sorted(begins, key=lambda t: begins[t]["line"]), begins, ends, statements)
    # the server-side code runs on the queue rows the request added and committed
    followed = {f"{schema.name}.{i.follows.split('.')[-1]}": i.name for i in schema.app_code
                if i.side == "server" and i.follows}
    added: set[tuple[str, str]] = set()
    for c in ex.changes():
        if c["op"] == "insert" and c["table"] in followed and c.get("new"):
            values = [c["new"].get(k) for k in key_columns(schema, c["table"], c["new"])]
            # the worker names a row by jsonb_build_array(<key columns>)::text (server_worker.Worker._key_expr)
            added.add((c["table"], json.dumps(values, ensure_ascii=False)))
            added.add((c["table"], ",".join(str(v) for v in values)))
    ex.code_runs = [e for e in events if e.get("kind") == "code" and (e.get("table"), str(e.get("row"))) in added
                    and e["line"] > ex.first_line]
    return ex


def history(events: list[dict[str, Any]], before_line: int, schema: Any) -> dict[tuple[str, str], dict[str, Any]]:
    """For each row (table, key) that committed changes before `before_line`: the row as the last change left it
    (None when it was deleted), and for each column the writer and its rule version that last wrote it."""
    committed = {e["txn"] for e in events if e.get("kind") == "transaction" and e.get("phase") == "end"
                 and e.get("committed") and e["line"] < before_line}
    units: list[tuple[int, list[dict[str, Any]]]] = []
    for e in events:
        if e["line"] >= before_line:
            continue
        if e.get("kind") == "statement" and e.get("txn") in committed:
            units.append((e["line"], e.get("changes") or []))
        elif e.get("kind") == "transaction" and e.get("phase") == "end" and e.get("committed"):
            units.append((e["line"], (e.get("commit") or {}).get("changes") or []))
        elif e.get("kind") == "code" and e.get("committed"):
            units.append((e["line"], e.get("changes") or []))
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    for line, changes in sorted(units, key=lambda u: u[0]):
        for c in changes:
            image = c.get("new") or c.get("old") or {}
            key = (c["table"], row_key(schema, c["table"], image))
            entry = rows.setdefault(key, {"table": c["table"], "key": row_key(schema, c["table"], image),
                                          "row": None, "writers": {}})
            entry["row"] = c.get("new") if c["op"] != "delete" else None
            versions = c.get("versions") or {}
            for writer, cols in (c.get("by") or {}).items():
                for col in cols:
                    entry["writers"][col] = {"writer": writer, "version": versions.get(writer), "line": line}
    return rows
