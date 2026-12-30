"""The trace of a deployed app (the debugging process's input; ../debugging/README.md, section trace). The server writes
one JSON object per line to the deployment's trace file (README.md, section trace, has the format), so that a report
can be traced without running the request again.

    Sink(path, documentation=None)         the file, shared by every session of one server process
      .bind(schema, rules)                 writes the `start` event and keeps the rule versions
      .context(user, session) -> Trace     what an AgentInterface (agent_interface.py) is given
      .code_run(...)                       what a server-side code body did for one queue row (server_worker.py)
    read(path) -> list[dict]               the events of a trace file, in the order they were written
    find_transaction(events, user, at)     the transaction a user's report points to
    rule_versions(schema, rules)           a version for each rule and library function

The trace is off unless the deployment asks for it (deploy.py, `trace`), and then the database is built with
pg.emit(trace=True): its triggers count, per rule, the rows each looked at and the rows each worked on, and log every
row change with who wrote it, in transaction-local settings. The agent interface reads them after every statement and
writes them here; a transaction that rolls back keeps what its statements did, because they were read before the
rollback. A refusal that rolls back in the middle of a statement (an access refusal, a state constraint refusing the
COMMIT) carries the counts and changes so far in its DETAIL (pg.py, Trace).

What is not here: the rows A1 hides from a user (counted after the report, on a copy of the state before the request,
rewind.py), what the agent thought, hidden columns of any row (never written), a secret. The request text and its
parameters are the agent's own words and are written as they came.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import pg
from .schema import StateSchema

MAX_ROWS = 100  # rows of a read's answer a statement event keeps (the count is kept whole)
MARKER = "exoapp-trace: "  # the line of a refusal's DETAIL that carries the counts and changes (pg.py, Trace)
FORMAT = "exoapp-trace/1"


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="microseconds")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── rule versions ────────────────────────────────────────────────────────────────────────────────────────────────
def rule_versions(schema: StateSchema, rules: pg.Rules) -> dict[str, str]:
    """A version for each state rule and each library function: the first 12 hex digits of the sha256 of the rule's
    sentence and its translated entry (the SQL the app builder wrote), so the version changes when the sentence or its
    translation does. A row's writer in the trace carries its rule's version at the time; comparing it with the
    version of the rule as it is now finds the rows a rule wrote before it was fixed."""
    sentences: dict[str, str] = {}
    for t in schema.tables:
        for s in (*t.access, *t.triggers, *t.constraints):
            sentences[s.id] = s.text.clean
    for s in schema.across:
        sentences[s.id] = s.text.clean
    out: dict[str, str] = {}
    for rid, rule in {**rules.read, **rules.write, **rules.triggers, **rules.constraints}.items():
        doc = {"sentence": sentences.get(rid), "rule": dataclasses.asdict(rule)}
        out[rid] = sha256_text(json.dumps(doc, sort_keys=True, ensure_ascii=False))[:12]
    for name, body in rules.functions.items():
        out[f"function {name}"] = sha256_text(body)[:12]
    return out


def base_rule(writer: str) -> str:
    """sets.T1#1 -> sets.T1 (the part number is not part of the rule's id)."""
    return writer.split("#", 1)[0]


# ── what PostgreSQL's refusals carry ─────────────────────────────────────────────────────────────────────────────
def split_marker(detail: str | None) -> tuple[str | None, dict[str, Any] | None]:
    """A refusal's DETAIL without the trace line, and the trace line's counts and changes (None when it has none)."""
    if not detail or MARKER not in detail:
        return detail, None
    head, _, tail = detail.partition("\n" + MARKER)
    try:
        payload = json.loads(tail)
    except ValueError:
        payload = None
    return head or None, payload if isinstance(payload, dict) else None


_SENTENCES = re.compile(r"^((?:[\w]+\.A\d+)(?:, [\w]+\.A\d+)*): ")
_ROWS = re.compile(r"^(?P<rule>\S+): rows (?P<rows>.*?)(?: and (?P<more>\d+) more)?$")


def describe_error(sqlstate: str, primary: str, detail: str | None, constraint: str | None = None) -> dict[str, Any]:
    """What a refusal or a failure was, for the trace: its SQLSTATE, a kind, the rules it names, and for a state
    constraint refusing a COMMIT the rows that newly broke each constraint."""
    out: dict[str, Any] = {"sqlstate": sqlstate or None, "message": primary}
    if sqlstate == "23514" and not constraint and detail and detail.startswith("rows newly breaking it: "):
        out["kind"] = "state constraint"
        violations = []
        for seg in detail[len("rows newly breaking it: "):].split("; "):
            m = _ROWS.match(seg.strip())
            if m:
                violations.append({"rule": m["rule"], "rows": m["rows"].split(", "),
                                   "more": int(m["more"] or 0)})
        out["violations"] = violations
        out["rules"] = [v["rule"] for v in violations]
    elif sqlstate == "42501":
        m = _SENTENCES.match(primary) or re.match(r"^no access sentence of ", primary)
        out["kind"] = "access"
        out["rules"] = m.group(1).split(", ") if m is not None and m.groups() else []
    elif sqlstate in ("40001", "40P01"):
        out["kind"] = "concurrency"
    elif sqlstate == "0A000":
        out["kind"] = "isolation"
    elif sqlstate:
        out["kind"] = "database"
    else:
        out["kind"] = "refused"
    return out


# ── the file ─────────────────────────────────────────────────────────────────────────────────────────────────────
class Txn:
    """One traced transaction of one agent interface: what has been read of the database's counters so far."""

    def __init__(self, tid: str, user: str, session: str):
        self.id, self.user, self.session = tid, user, session
        self.n = 0  # statements sent
        self.seen_counts: dict[str, dict[str, int]] = {}
        self.seen_changes = 0
        self.overlap: set[str] = set()
        self.started = time.monotonic()


class Sink:
    """The trace file of one server process. Lines are appended whole under a lock, one JSON object each."""

    def __init__(self, path: str | Path, *, documentation: str | Path | None = None):
        self.path = Path(path)
        self.documentation = Path(documentation) if documentation else None
        self._doc: tuple[float, dict[str, Any]] | None = None
        self._lock = threading.Lock()
        self._open: dict[str, Txn] = {}
        self._counter = 0
        self.schema: StateSchema | None = None
        self.rules: pg.Rules | None = None
        self.versions: dict[str, str] = {}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            os.close(os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600))

    def write(self, event: dict[str, Any]) -> None:
        line = json.dumps({"t": now_iso(), **event}, ensure_ascii=False, default=_json_default)
        with self._lock, open(self.path, "a", encoding="utf-8", errors="backslashreplace") as f:
            f.write(line + "\n")

    def bind(self, schema: StateSchema, rules: pg.Rules) -> None:
        """Say which state spec and rules the events that follow are about; written once for each pair."""
        self.schema, self.rules = schema, rules
        self.versions = rule_versions(schema, rules)
        whole = sha256_text(json.dumps(self.versions, sort_keys=True))
        self.write({"kind": "start", "format": FORMAT, "app": schema.name, "schema_sha256": schema.sha256,
                    "rules_version": whole[:12], "versions": self.versions, "documentation": self.doc_info()})

    def doc_info(self) -> dict[str, Any] | None:
        """The state documentation registered with the agent: its file and sha256 (read again when the file changes)."""
        if self.documentation is None:
            return None
        try:
            mtime = self.documentation.stat().st_mtime
        except OSError:
            return {"file": str(self.documentation), "sha256": None}
        if self._doc is None or self._doc[0] != mtime:
            digest = hashlib.sha256(self.documentation.read_bytes()).hexdigest()
            self._doc = (mtime, {"file": str(self.documentation), "sha256": digest})
        return self._doc[1]

    def context(self, user: str, session: str) -> Trace:
        return Trace(self, str(user), str(session))

    # the transactions open at once, so each can say which others overlapped it
    def begin(self, user: str, session: str) -> Txn:
        with self._lock:
            self._counter += 1
            tx = Txn(f"{uuid.uuid4().hex[:8]}-{self._counter}", user, session)
            for other in self._open.values():
                other.overlap.add(tx.id)
            tx.overlap = set(self._open)
            self._open[tx.id] = tx
            return tx

    def finish(self, tx: Txn) -> list[str]:
        with self._lock:
            self._open.pop(tx.id, None)
            return sorted(tx.overlap)

    def open_ids(self, besides: Txn | None = None) -> list[str]:
        with self._lock:
            return sorted(i for i in self._open if besides is None or i != besides.id)

    def code_run(self, *, function: str, table: str, key: str, ok: bool, attempts: int, ms: int,
                 did: Any = None, reason: str | None = None, written: dict[str, Any] | None = None,
                 payload: dict[str, Any] | None = None, committed: bool = False) -> None:
        """A server-side code body ran for one queue row (server_worker.py): the row it was given, what it wrote back,
        what it said it did, and the row changes of the outcome's transaction."""
        trace = Trace(self, "server code", function)
        changes = trace.changes_of(payload["changes"] if payload else [], default_writer=f"code {function}")
        self.write({"kind": "code", "function": function, "table": f"{self.schema.name if self.schema else ''}.{table}",
                    "row": key, "ok": ok, "attempts": attempts, "ms": ms, "did": did, "reason": reason,
                    "written": written, "committed": committed, "changes": changes})


def _json_default(value: Any) -> Any:
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "\\x" + bytes(value).hex()
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    return str(value)


# ── one agent interface's view of the sink ───────────────────────────────────────────────────────────────────────
class Trace:
    """What one AgentInterface writes: events for one user's session."""

    def __init__(self, sink: Sink, user: str, session: str):
        self.sink, self.user, self.session = sink, user, session

    @property
    def schema(self) -> StateSchema:
        assert self.sink.schema is not None, "Sink.bind(schema, rules) first"
        return self.sink.schema

    # rows and rules as the file shows them
    def changes_of(self, raw: list[dict[str, Any]], default_writer: str = "statement") -> list[dict[str, Any]]:
        """Row changes as the database logged them (pg.py, tr_row), with the columns grouped by who wrote them and
        the version of each writing rule."""
        out = []
        app = self.sink.schema.name if self.sink.schema else ""
        for e in raw:
            old, new, op = e.get("old") or {}, e.get("new") or {}, e["op"]
            cols = e.get("cols") or {}
            writer = e.get("writer") or "statement"
            if writer == "statement":
                writer = default_writer
            names = list(new) if op == "insert" else list(old) if op == "delete" else \
                [c for c in new if new.get(c) != old.get(c)]
            by: dict[str, list[str]] = {}
            for c in names:
                by.setdefault(cols.get(c, writer), []).append(c)
            versions = {w: v for w in by if (v := self.sink.versions.get(base_rule(w)))}
            out.append({"table": f"{app}.{e['table']}", "op": op, "old": e.get("old"), "new": e.get("new"),
                        "by": by, **({"versions": versions} if versions else {})})
        return out

    def rules_of(self, delta: dict[str, dict[str, int]]) -> list[dict[str, Any]]:
        """The rules a statement met: for each, how many rows it looked at and how many it worked on. An access
        sentence worked on a row it allowed; a trigger part on a row it ran for (a commit part on a unit it ran, and
        it looked at the row changes that could queue one); a state constraint looked at the rows breaking it and
        worked on those newly breaking it, which refuse the COMMIT."""
        rules = self.sink.rules
        out = []
        for key in sorted(delta):
            rid, _, part = key.partition("#")
            kind = rules.kind_of(rid) if rules else None
            kind = {"read": "access", "write": "access", "trigger": "trigger", "constraint": "constraint"}.get(kind or "")
            item: dict[str, Any] = {"rule": rid, "kind": kind or "declaration"}
            if part:
                item["part"] = int(part)
            item["looked_at"], item["worked_on"] = delta[key]["seen"], delta[key]["did"]
            if (v := self.sink.versions.get(rid)):
                item["version"] = v
            out.append(item)
        return out

    def scrub(self, changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Runtime changes as they are sent to a device, without the columns A1 hides."""
        out = []
        rules = self.sink.rules
        for c in changes:
            t = self.schema.table(c["table"])
            hidden = (set() if t is None else set(pg.hidden_columns(t, rules)) if rules is not None
                      else {col.name for col in t.columns if col.hidden})
            out.append({**c, **{side: None if c.get(side) is None else {k: v for k, v in c[side].items()
                                                                       if k not in hidden}
                                for side in ("old", "new")}})
        return out

    # the transaction
    def begin(self) -> Txn:
        tx = self.sink.begin(self.user, self.session)
        self.sink.write({"kind": "transaction", "phase": "begin", "txn": tx.id, "user": self.user,
                         "session": self.session, "concurrent": sorted(tx.overlap),
                         "documentation": self.sink.doc_info()})
        return tx

    def take(self, tx: Txn, payload: dict[str, Any] | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """The rules met and the row changes since the last time, from the database's counters (cumulative for the
        transaction)."""
        if not payload:
            return [], []
        counts, changes = payload.get("counts") or {}, payload.get("changes") or []
        delta: dict[str, dict[str, int]] = {}
        for key, c in counts.items():
            before = tx.seen_counts.get(key, {"n": -1, "seen": 0, "did": 0})
            if c["n"] != before["n"]:
                delta[key] = {"seen": c["seen"] - before["seen"], "did": c["did"] - before["did"]}
        tx.seen_counts = {k: dict(v) for k, v in counts.items()}
        new = changes[tx.seen_changes:]
        tx.seen_changes = max(tx.seen_changes, len(changes))
        return self.rules_of(delta), self.changes_of(new)

    def statement(self, tx: Txn, *, sql: Any, params: Any, ms: int, result: Any = None,
                  error: dict[str, Any] | None = None, payload: dict[str, Any] | None = None) -> None:
        tx.n += 1
        rules, changes = self.take(tx, payload)
        event: dict[str, Any] = {"kind": "statement", "txn": tx.id, "n": tx.n, "user": self.user,
                                 "session": self.session, "ms": ms, "sql": sql, "params": params, "ok": error is None}
        if error is None:
            if isinstance(result, list):
                event["rows_returned"] = len(result)
                event["rows"] = result[:MAX_ROWS]  # what the agent read, for a question answered wrongly
            elif isinstance(result, dict):
                event["rows_changed"] = result.get("rows_changed")
        else:
            event["error"] = error
        event["rules"], event["changes"] = rules, changes
        self.sink.write(event)

    def end(self, tx: Txn, outcome: str, *, error: dict[str, Any] | None = None, payload: dict[str, Any] | None = None,
            device: dict[str, Any] | None = None, queued: list[str] | None = None) -> None:
        """The transaction's end: committed, rolled back (by the agent, by a failed statement or by the session's
        end), refused at COMMIT (by the state constraints, or by a serialization failure) or turned back by the device.
        What the triggers run at COMMIT and the state constraints did is its `commit` part."""
        rules, changes = self.take(tx, payload)
        overlapped = self.sink.finish(tx)
        event: dict[str, Any] = {"kind": "transaction", "phase": "end", "txn": tx.id, "user": self.user,
                                 "session": self.session, "outcome": outcome,
                                 "committed": outcome == "committed", "statements": tx.n,
                                 "ms": round(1000 * (time.monotonic() - tx.started)), "overlapped": overlapped}
        if error is not None:
            event["error"] = error
        if rules or changes:
            event["commit"] = {"rules": rules, "changes": changes}
        if device is not None:
            event["device"] = device
        if queued:
            event["queued"] = queued
        self.sink.write(event)


# ── reading a trace file ─────────────────────────────────────────────────────────────────────────────────────────
def read(path: str | Path) -> list[dict[str, Any]]:
    """The events of a trace file in the order they were written, each with its position (`line`)."""
    out = []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            out.append({**json.loads(line), "line": i})
    return out


def find_transaction(events: list[dict[str, Any]], user: str, at: str | dt.datetime) -> str | None:
    """The transaction of `user` that was open at time `at` (an ISO 8601 time with its offset), or the user's last
    one that began before it; None when there is none. A report names a user and a time (the debugging process
    links a report to its trace that way)."""
    when = dt.datetime.fromisoformat(at) if isinstance(at, str) else at
    begins = {e["txn"]: e for e in events if e.get("kind") == "transaction" and e.get("phase") == "begin"
              and e.get("user") == str(user)}
    ends = {e["txn"]: e for e in events if e.get("kind") == "transaction" and e.get("phase") == "end"}
    best = None
    for tid, b in begins.items():
        start = dt.datetime.fromisoformat(b["t"])
        if start > when:
            continue
        end = dt.datetime.fromisoformat(ends[tid]["t"]) if tid in ends else None
        if end is None or end >= when:
            return tid
        if best is None or start > best[0]:
            best = (start, tid)
    return best[1] if best else None
