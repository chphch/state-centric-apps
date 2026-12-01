"""Step 2 (README.md, section 과정, 2단계): each candidate is tested by its kind before any coding agent starts
(@user 2026-11-27), and the candidates that pass their tests decide the diagnosis.

    disable_and_replay    a rule's candidate: the rule turned off, the request's statements sent again on the state
                          before the request; does the difference disappear?
    ask_sentence          a rule's candidate: what the rule's sentence alone requires of the write (a call that never
                          sees the translated SQL nor the expected result), against what the translated SQL did
    compare_documentation the statement's and the state schema's candidates: the documentation the agent had against
                          the one the state spec makes now, and a call that lays the request on the state schema and
                          that documentation
    recompose             the statement's candidate: the request solved again from the documentation, five times
    find_leftover_rows    rows an earlier version of a rule wrote, and the state constraints already broken before
                          the request
    compare_delivery      library code: the trace's deliveries against the library interface
    rerun_code            library code: what it reported against what was expected; server code called again with its
                          recorded input when that is allowed; an SQL function called again on the replay and laid
                          against the output its interface alone gives
    replay_alone          an aborted or timed-out transaction: the request's statements alone, on the state before it,
                          and how often the same failure is in the trace

A test that replays runs on a copy of the state before the request (db.Copies.scratch), never on the live database.
Nobody reviews here: the second experiment's defaults stand in for the developer (../../bug_locating/README.md,
section debugging process): the checks are used as written, the expected result is what the app promises, and a
rule's sentence that the tests leave is the one at fault. Each answer the developer would give is written to the
diagnosis' `developer` with `by: default`.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from exoapp import agent_description, pg
from exoapp import trace as tracing
from exoapp.agent_interface import DeviceAnswer

from . import checks as K
from . import db as D
from .model import KINDS, PRECEDENCE, Execution, history, row_key
from .trace_back import CODE, RULE, STATEMENT, old_version_rows, rule_reads

RECOMPOSE_RUNS = 5  # README.md §정할 것, the default: five runs, "mostly" is four or more
MOSTLY = 4
ROWS_SHOWN = 15  # rows of a table the sentence's call sees

# The agent that solves a request again (2d): agent(task) -> its answer to the user (or None), where task is
# {"request", "documentation", "execute" (the user's apis.sql.execute on a copy), "user", "at", "run"}. The experiment
# gives the first experiment's request-solving agent; tests give a scripted stand-in.
Agent = Callable[[dict[str, Any]], Any]


@dataclass
class Context:
    report: dict[str, Any]
    ex: Execution
    events: list[dict[str, Any]]
    schema: Any
    rules: pg.Rules
    copies: D.Copies
    calls: Any
    checks: list[dict[str, Any]]  # evaluated
    diffs: list[dict[str, Any]]
    documentation: str | None = None  # the state documentation registered when the request ran, when it is known
    bodies: dict[str, Any] | None = None  # the server-side bodies (server_worker.load_bodies)
    agent: Agent | None = None
    rerun_server_code: bool = False
    cache: dict[str, Any] = field(default_factory=dict)

    @property
    def admin(self) -> str:
        return self.copies.admin

    def failing(self, cand: dict[str, Any]) -> list[dict[str, Any]]:
        return [c for c in self.checks if c["id"] in cand["differences"]]

    def statement(self, line: int | None) -> dict[str, Any] | None:
        return next((s for s in self.ex.statements if s["line"] == line), None) if line else None


# ── laying checks on a replay ─────────────────────────────────────────────────────────────────────────────────────
def lay(ctx: Context, checks: list[dict[str, Any]], after_db: str, accepted: bool | None,
        answer: str | None = None, entries: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The checks that a replay can show, on the state before the request and `after_db`: state checks, the
    acceptance of the replay's last write, and an answer when the replay has one. A replay of the agent's statements
    (`entries`, db.replay's) has no agent to answer, so an answer check is laid on what its reads returned: it passes
    when a read gives the expected value (checks.rows_give). A code check needs the device's or the server code's
    report, which a replay does not make, so it is left out."""
    reads = [s for e in entries or [] for s in e["statements"] if s.get("ok") and "rows" in s]
    out = []
    for c in checks:
        if c.get("cannot"):
            continue
        if c["kind"] == "state":
            r = K.state_result(c, ctx.admin, ctx.copies.before(), after_db, ctx.schema)
            out.append({"check": c["id"], **r})
        elif c["kind"] == "accepted":
            ok = (accepted is True) if c["value"] else (accepted is not True)
            out.append({"check": c["id"], "passed": ok, "actual": {"taken": accepted}})
        elif c["kind"] == "answer" and answer is not None:
            out.append({"check": c["id"], "passed": K.gives(answer, c["value"]), "actual": {"answer": answer}})
        elif c["kind"] == "answer" and reads:
            out.append({"check": c["id"], "passed": any(K.rows_give(s["rows"], c["value"], s["result"].get("rows"))
                                                        for s in reads),
                        "actual": {"reads": [{"n": s.get("n"), "rows": s["rows"][:ROWS_SHOWN]} for s in reads]}})
    return out


def gone(results: list[dict[str, Any]]) -> bool:
    return bool(results) and all(r["passed"] for r in results)


def summary(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"txn": e["txn"], "outcome": e["outcome"],
             "statements": [{"n": s.get("n"), "ok": s["ok"], **({"error": s["error"]} if not s["ok"] else {})}
                            for s in e["statements"]], **({"error": e["error"]} if e.get("error") else {})}
            for e in entries]


# ── 2a: the rule turned off ───────────────────────────────────────────────────────────────────────────────────────
def _like(prefix: str, name: str) -> str:
    return (prefix + "_" + name + "_").replace("_", "\\_") + "%"


def disable_rule(admin: str, db: str, rid: str, schema: Any, rules: pg.Rules, base: str) -> str:
    """Turn one state rule off in a copy; what was done, in words."""
    kind = rules.kind_of(rid)
    name = pg._name(rid)  # noqa: SLF001 - the rule's part of every SQL name pg.py gives it
    table = rid.split(".", 1)[0]
    rel = pg.base_rel(base, table) if schema.table(table) is not None else None
    with D.connect(admin, db) as c:
        if kind == "trigger":
            found = c.execute("SELECT tgrelid::regclass::text, tgname FROM pg_trigger WHERE NOT tgisinternal "
                              "AND (tgname LIKE %s OR tgname LIKE %s)", [_like("t", name), _like("u", name)]).fetchall()
            for target, tg in found:
                c.execute(f"ALTER TABLE {target} DISABLE TRIGGER {pg.ident(tg)}")
            return f"its {len(found)} PostgreSQL trigger(s) disabled"
        if kind == "constraint":
            c.execute(f"CREATE OR REPLACE VIEW exoapp_sys.{pg.ident('v_' + name)} AS SELECT NULL::text AS ident "
                      "WHERE false")
            return "its view of breaking rows emptied"
        if kind == "write" and rel:
            group = pg.ident(f"{schema.name}_user")
            c.execute(f"ALTER TABLE {rel} DISABLE TRIGGER a0_access")
            c.execute(f"GRANT INSERT, UPDATE, DELETE ON {rel} TO {group}")
            c.execute(f"GRANT INSERT, UPDATE, DELETE ON {schema.name}.{pg.ident(table)} TO {group}")
            return "the table's access trigger disabled and every write granted"
        if kind == "read" and rel:
            c.execute(f"ALTER TABLE {rel} DISABLE ROW LEVEL SECURITY")
            return "the table's row-level security disabled"
    return "nothing to turn off"


def disable_and_replay(cand: dict[str, Any], ctx: Context) -> dict[str, Any]:
    rid = cand["place"]
    test: dict[str, Any] = {"test": "disable_and_replay", "rule": rid}
    if cand["ref"].get("passed"):
        return {**test, "ran": False, "result": "not run: the rules let the write through, so there is no rule to "
                                                "turn off (README.md, 2단계)"}
    if set(cand["shapes"]) <= {"missing_change"} and not cand["ref"].get("refused"):
        return {**test, "ran": False, "result": "not run: a rule that did not work cannot bring the missing change "
                                                "back by being turned off"}
    base = ctx.copies.base or f"{ctx.schema.name}_app"
    with ctx.copies.scratch() as db:
        done = disable_rule(ctx.admin, db, rid, ctx.schema, ctx.rules, base)
        entries = D.replay(ctx.admin, db, ctx.schema, ctx.rules, ctx.ex)
        results = lay(ctx, ctx.failing(cand), db, D.replay_accepted(entries), entries=entries)
    away = gone(results)
    return {**test, "ran": True, "disabled": done, "replay": summary(entries), "checks": results, "gone": away,
            "result": f"with {rid} off, the difference {'disappears' if away else 'stays'}"}


# ── 2b: what the sentence requires ────────────────────────────────────────────────────────────────────────────────
def sentence_of(schema: Any, rid: str) -> str | None:
    return next((s.text.clean for s in schema.statements() if s.id == rid), None)


def schema_part(schema: Any, tables: list[str]) -> str:
    """schema_text, kept to the tables named (and their columns)."""
    keep = set(tables)
    out = []
    for t in schema.tables:
        if t.qualified not in keep:
            continue
        out += ["", f"## {t.qualified} ({t.state})"]
        if t.one_line is not None and t.one_line.clean:
            out.append(t.one_line.clean)
        out += ["| column | type | set by | what it holds |", "|---|---|---|---|"]
        out += [f"| `{c.name}` | {K._cell(c.type_text)} | {', '.join(c.set_by)} | {K._cell(c.holds.clean)} |"  # noqa: SLF001
                for c in t.columns]
    return "\n".join(out).strip()


def met_rows(ctx: Context, rid: str, st: dict[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    """The rows the write met, as the state before the request holds them: for each table the rule reads, the rows
    the statement changed or names first, then others, at most ROWS_SHOWN."""
    out: dict[str, list[dict[str, Any]]] = {}
    literals = K.literals_in(str((st or {}).get("sql") or ""))
    changed = {(c["table"], json.dumps(c.get("old") or c.get("new"), sort_keys=True, default=str))
               for c in (st or {}).get("changes") or []}
    for table in rule_reads(ctx.rules, rid, ctx.schema):
        got = D.rows(ctx.admin, ctx.copies.before(), f"SELECT * FROM {table} LIMIT 500", ctx.schema)

        def rank(r: dict[str, Any]) -> int:
            text = json.dumps(r, sort_keys=True, default=str)
            if (table, text) in changed:
                return 0
            return 1 if any(str(v) in literals for v in r.values()) else 2

        out[table] = sorted(got, key=rank)[:ROWS_SHOWN]
    return out


def hidden_from(ctx: Context, table: str, sql: str | None = None) -> list[dict[str, Any]]:
    """The rows of `table` that the user's reads do not show, as the state before the request holds them: every row a
    superuser reads less those the user reads (README.md, section trace: counted after the report). The rows a
    statement `sql` names by a literal come first."""
    every = D.rows(ctx.admin, ctx.copies.before(), f"SELECT * FROM {table}", ctx.schema)
    iface = D.user_interface(ctx.admin, ctx.copies.before(), ctx.schema, ctx.rules, ctx.ex.user)
    try:
        seen = iface.execute(f"SELECT * FROM {table}")
    finally:
        iface.close()
    shown = {row_key(ctx.schema, table, r) for r in seen}
    literals = K.literals_in(str(sql or ""))
    out = [r for r in every if row_key(ctx.schema, table, r) not in shown]
    return sorted(out, key=lambda r: 0 if any(str(v) in literals for v in r.values()) else 1)


def ask_read_sentence(cand: dict[str, Any], ctx: Context, rid: str, sentence: str) -> dict[str, Any]:
    """2b for an access sentence on reading (A1) that hid rows from a read of a question answered wrongly: the call
    sees the read and the rows the translated SQL keeps from the user, and says for each whether the sentence lets
    the user see it. The translated SQL did what the sentence says when the sentence shows none of them."""
    test: dict[str, Any] = {"test": "ask_sentence", "rule": rid}
    ref = cand["ref"].get("statement") or {}
    st = ctx.statement(ref.get("line"))
    table = rule_reads(ctx.rules, rid, ctx.schema)[0]
    if st is None:
        return {**test, "ran": False, "result": "not run: no read"}
    hidden = hidden_from(ctx, table, st.get("sql"))[:ROWS_SHOWN]
    if not hidden:
        return {**test, "ran": False, "result": f"not run: {rid} keeps no row of {table} from the user"}
    others = {t: r for t, r in met_rows(ctx, rid, st).items() if t != table}
    prompt = "\n".join([
        f"The rule: `{rid}` {sentence}", "", "The tables:", schema_part(ctx.schema, rule_reads(ctx.rules, rid,
                                                                                               ctx.schema)), "",
        f"The read, sent by the agent of user {ctx.ex.user} at {ctx.ex.begins.get(st.get('txn'), {}).get('t')}:",
        f"{st.get('sql')}" + (f"\nwith parameters {json.dumps(st.get('params'))}" if st.get("params") else ""), "",
        f"The rows of {table} that the app keeps from this user's reads, numbered:",
        *[f"{i + 1}. {json.dumps(r, ensure_ascii=False, default=str)}" for i, r in enumerate(hidden)],
        *(["", "Rows of the other tables the rule concerns, as they were before the read:"] +
          [f"{t}: {json.dumps(r, ensure_ascii=False, default=str)}" for t, r in others.items()] if others else [])])
    answer = ctx.calls.ask("ask_sentence", prompt)
    marks = {v.get("row"): v.get("visible") for v in (answer.get("visible") or []) if isinstance(v, dict)} \
        if isinstance(answer, dict) else {}
    shown = [i + 1 for i in range(len(hidden)) if marks.get(i + 1) is True]
    told = all(isinstance(marks.get(i + 1), bool) for i in range(len(hidden)))
    same = told and not shown
    result = (f"the translated SQL keeps {len(hidden)} row(s) of {table} from the user; " +
              ("the answer did not say of every row whether the sentence shows it" if not told else
               f"the sentence lets the user see {len(shown)} of them" if shown else
               "the sentence lets the user see none of them") + (" (the same)" if same else " (not the same)"))
    return {**test, "ran": True, "statement": {"line": st["line"], "txn": st.get("txn"), "n": st.get("n"),
                                               "sql": st.get("sql")},
            "requires": {"visible": [{"row": i + 1, "key": row_key(ctx.schema, table, r), "visible": marks.get(i + 1)}
                                     for i, r in enumerate(hidden)],
                         "why": answer.get("why") if isinstance(answer, dict) else None},
            "did": {"hidden": len(hidden), "table": table}, "same": same, "result": result}


def ask_sentence(cand: dict[str, Any], ctx: Context) -> dict[str, Any]:
    rid = cand["place"]
    sentence = sentence_of(ctx.schema, rid)
    if sentence is not None and cand["ref"].get("read") and ctx.rules.kind_of(rid) == "read":
        return ask_read_sentence(cand, ctx, rid, sentence)
    ref = cand["ref"].get("statement") or {}
    st = ctx.statement(ref.get("line")) or next((s for s in ctx.ex.statements if D.is_write(s.get("sql"))), None)
    test: dict[str, Any] = {"test": "ask_sentence", "rule": rid}
    if sentence is None or st is None:
        return {**test, "ran": False, "result": "not run: " + ("no sentence" if sentence is None else "no write")}
    tables = rule_reads(ctx.rules, rid, ctx.schema)
    rows = met_rows(ctx, rid, st)
    prompt = "\n".join([
        f"The rule: `{rid}` {sentence}", "", "The tables:", schema_part(ctx.schema, tables), "",
        f"The write, sent by the agent of user {ctx.ex.user} at {ctx.ex.begins.get(st.get('txn'), {}).get('t')}:",
        f"{st.get('sql')}" + (f"\nwith parameters {json.dumps(st.get('params'))}" if st.get("params") else ""), "",
        "The rows it met before it ran (some rows of each table the rule concerns):",
        *[f"{t}: {json.dumps(r, ensure_ascii=False, default=str)}" for t, r in rows.items()]])
    answer = ctx.calls.ask("ask_sentence", prompt)
    accept = answer.get("accept") if isinstance(answer, dict) else None
    effects = [e for e in (answer.get("effects") or []) if isinstance(e, dict) and isinstance(e.get("sql"), str)
               and "after" in e] if isinstance(answer, dict) else []
    taken = bool(st.get("ok")) and ctx.ex.committed(st.get("txn"))
    laid = []
    if taken:
        for e in effects:
            got = D.value(ctx.admin, ctx.copies.after(), e["sql"], ctx.schema)
            laid.append({"says": e.get("says"), "sql": e["sql"], "after": e["after"], "got": got.get("value"),
                         "passed": "error" not in got and K.same_or_near(e["after"], got.get("value"))})
    same = isinstance(accept, bool) and accept == taken and all(x["passed"] for x in laid)
    did = "took the write" if taken else "refused the write"
    wants = "take" if accept else "refuse"
    unmet = [x["says"] for x in laid if not x["passed"]]
    result = (f"the sentence asks to {wants} it and the translated SQL {did}" +
              (f"; the translated SQL did not do: {'; '.join(map(str, unmet))}" if unmet else "") +
              (" (the same)" if same else " (not the same)"))
    return {**test, "ran": True, "statement": {"line": st["line"], "txn": st.get("txn"), "n": st.get("n"),
                                               "sql": st.get("sql")},
            "requires": {"accept": accept, "effects": effects, "why": answer.get("why") if isinstance(answer, dict)
                         else None},
            "did": {"accepted": taken, "effects": laid}, "same": same, "result": result}


# ── 2c: the documentation and the state schema ────────────────────────────────────────────────────────────────────
_COLUMN = re.compile(r"^\|\s*`([^`]+)`\s*\|")
_SENTENCE = re.compile(r"^- `([\w.]+)` (.*)$")
_FUNCTION = re.compile(r"^- `(\w+)\(")


def doc_items(text: str, app: str) -> dict[str, str]:
    """The items of a state documentation (agent_description.describe's Markdown), by the place they describe: a
    table's description `<app>.<table>`, a column's row `<app>.<table>.<column>`, a rule's line by its id, an SQL
    function's line by its name."""
    items: dict[str, str] = {}
    table: str | None = None
    in_functions = False
    want_line = False
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            m = re.match(rf"## ({re.escape(app)}\.\w+) \(", line)
            table, in_functions = (m.group(1) if m else None), line.startswith("## SQL functions")
            want_line = table is not None
            continue
        if want_line:
            if line and not line.startswith("|"):
                items[table] = line
            want_line = False if line else want_line
            if line:
                continue
        if table and (m := _COLUMN.match(line)) and m.group(1) != "key" and not line.startswith("|---"):
            items[f"{table}.{m.group(1)}"] = line
        elif (m := _SENTENCE.match(line)):
            items[m.group(1)] = m.group(2)
        elif in_functions and (m := _FUNCTION.match(line)):
            items[m.group(1)] = line
    return items


def registered_documentation(ctx: Context) -> tuple[str | None, dict[str, Any]]:
    """The documentation the agent had when the request ran: the file the trace names, when it still has the
    sha256 the trace recorded (or the text diagnose() was given)."""
    first = ctx.ex.begins.get(ctx.ex.txns[0]) if ctx.ex.txns else None
    info = (first or {}).get("documentation") or {}
    meta = {"file": info.get("file"), "sha256": info.get("sha256")}
    if ctx.documentation is not None:
        meta["given"] = True
        return ctx.documentation, meta
    path = info.get("file")
    if path and os.path.isfile(path):
        data = Path(path).read_bytes()
        if not info.get("sha256") or hashlib.sha256(data).hexdigest() == info["sha256"]:
            return data.decode("utf-8"), meta
        meta["changed_since"] = True
    return None, meta


def compare_documentation(ctx: Context) -> dict[str, Any]:
    if "compare_documentation" in ctx.cache:
        return ctx.cache["compare_documentation"]
    registered, meta = registered_documentation(ctx)
    types = D.column_types(ctx.admin, ctx.copies.before(), ctx.schema.name)
    current = agent_description.describe(ctx.schema, ctx.rules, types)
    differs = []
    if registered is not None:
        had, now = doc_items(registered, ctx.schema.name), doc_items(current, ctx.schema.name)
        for place in sorted(set(had) | set(now)):
            if had.get(place) != now.get(place):
                differs.append({"place": place, "registered": had.get(place), "from_the_state_spec": now.get(place)})
    stmts = []
    for s in ctx.ex.statements:
        what = (f"refused: {(s.get('error') or {}).get('shown') or (s.get('error') or {}).get('message')}"
                if not s.get("ok") else f"rows changed {s['rows_changed']}" if "rows_changed" in s
                else f"returned {s.get('rows_returned')} row(s)")
        stmts.append(f"- {s.get('sql')}  -> {what}")
    for txn in ctx.ex.txns:
        end = ctx.ex.ends.get(txn) or {}
        if end and not end.get("committed"):
            err = end.get("error") or {}
            stmts.append(f"- (its transaction was {end.get('outcome')}: {err.get('shown') or err.get('message')})")
    prompt = "\n".join([K.report_text(ctx.report), "", "The statements the agent sent:", *stmts, "",
                        K.schema_text(ctx.schema), "", "# The state documentation the agent had", "",
                        registered if registered is not None else "(not available: the trace names a documentation "
                        "that is no longer at hand)"])
    answer = ctx.calls.ask("compare_documentation", prompt)
    schema_found = [x for x in (answer.get("schema") or []) if isinstance(x, dict) and x.get("place")]
    doc_found = [x for x in (answer.get("documentation") or []) if isinstance(x, dict) and x.get("place")]
    out = {"test": "compare_documentation", "ran": True, "registered": meta, "registered_available":
           registered is not None, "differs_from_the_state_spec": differs, "schema": schema_found,
           "documentation": doc_found, "why": answer.get("why"),
           "result": (f"the documentation the agent had differs from the state spec's at "
                      f"{', '.join(d['place'] for d in differs)}" if differs else
                      "the documentation the agent had is the one the state spec makes") +
                     (f"; the call found schema problems at {', '.join(x['place'] for x in schema_found)}"
                      if schema_found else "") +
                     (f"; the call found documentation problems at {', '.join(x['place'] for x in doc_found)}"
                      if doc_found else "")}
    ctx.cache["compare_documentation"] = out
    return out


# ── 2d: the request solved again ──────────────────────────────────────────────────────────────────────────────────
def interface_accepted(calls: list[dict[str, Any]]) -> bool | None:
    """Whether the last write an agent sent through an AgentInterface was taken (its `calls` record)."""
    last: bool | None = None
    pending: bool | None = None
    open_ = False
    for r in calls:
        first = str(r.get("sql") or "").strip().split(None, 1)[0].lower() if str(r.get("sql") or "").strip() else ""
        if first in ("begin", "start"):
            open_, pending = "error" not in r, None
        elif first in ("commit", "end"):
            if open_ and pending is not None:
                last = pending and "error" not in r
            open_, pending = False, None
        elif first in ("rollback", "abort"):
            if pending is not None:
                last = False
            open_, pending = False, None
        elif D.is_write(r.get("sql")):
            ok = "error" not in r
            if open_:
                pending = ok if pending is None else (pending and ok)
            else:
                last = ok
    return last


def recompose(ctx: Context) -> dict[str, Any]:
    if "recompose" in ctx.cache:
        return ctx.cache["recompose"]
    test: dict[str, Any] = {"test": "recompose"}
    if ctx.agent is None:
        out = {**test, "ran": False, "result": "not run: no request-solving agent was given"}
        ctx.cache["recompose"] = out
        return out
    documentation, _ = registered_documentation(ctx)
    runs = []
    for i in range(RECOMPOSE_RUNS):
        with ctx.copies.scratch() as db:
            D.set_clock(ctx.admin, db, ctx.ex.begins[ctx.ex.txns[0]]["t"] if ctx.ex.txns else None)
            iface = D.user_interface(ctx.admin, db, ctx.schema, ctx.rules, ctx.ex.user,
                                     device=lambda changes: DeviceAnswer(True))
            error = None
            try:
                answer = ctx.agent({"request": ctx.report["request"], "documentation": documentation,
                                    "execute": iface.execute, "user": ctx.ex.user, "at": ctx.report["at"], "run": i})
            except Exception as e:  # noqa: BLE001 - an agent that fails is a run that did not do it
                answer, error = None, f"{type(e).__name__}: {e}"
            accepted = interface_accepted(iface.calls)
            sent = [r.get("sql") for r in iface.calls]
            with contextlib.suppress(Exception):
                iface.close()
            results = lay(ctx, ctx.checks, db, accepted, answer=None if answer is None else str(answer))
        runs.append({"run": i + 1, "passed": gone(results), "statements": sent, "checks": results,
                     **({"error": error} if error else {})})
    k = sum(r["passed"] for r in runs)
    out = {**test, "ran": True, "runs": len(runs), "succeeded": k, "detail": runs,
           "result": f"composed again from the documentation, {k} of {len(runs)} runs did what the user expected"}
    ctx.cache["recompose"] = out
    return out


# ── 2e: rows an earlier version wrote ────────────────────────────────────────────────────────────────────────────
def present(ctx: Context, table: str, key: str) -> bool:
    parts = [p.split("=", 1) for p in key.split(", ") if "=" in p]
    if not parts:
        return False
    cond = " AND ".join(f"{pg.ident(k)}::text = %s" for k, _ in parts)
    got = D.rows(ctx.admin, ctx.copies.before(), f"SELECT count(*) AS n FROM {table} WHERE {cond}", ctx.schema,
                 [v for _, v in parts])
    return bool(got and got[0]["n"])


def find_leftover_rows(cand: dict[str, Any], ctx: Context) -> dict[str, Any]:
    current = tracing.rule_versions(ctx.schema, ctx.rules)
    past = ctx.cache.setdefault("history", history(ctx.events, ctx.ex.first_line, ctx.schema))
    tables = sorted({r["table"] for r in cand["ref"].get("rows") or []}
                    | ({t for rid in [cand["ref"].get("rule")] if rid for t in rule_reads(ctx.rules, rid, ctx.schema)}))
    olds = [o for o in old_version_rows(past, current, tables) if present(ctx, o["table"], o["key"])]
    writers = Counter((o["writer"], o["version"]) for o in olds)
    same_version = []
    for (rid, version), _ in writers.items():
        same_version += [o for o in old_version_rows(past, current, [t.qualified for t in ctx.schema.tables])
                         if o["writer"] == rid and o["version"] == version and present(ctx, o["table"], o["key"])]
    broken = []
    for s in ctx.schema.statements():
        if s.kind != "S" or s.id not in ctx.rules.constraints:
            continue
        got = D.rows(ctx.admin, ctx.copies.before(), ctx.rules.constraints[s.id].violations, ctx.schema)
        if got:
            broken.append({"rule": s.id, "rows": [str(r.get("ident")) for r in got][:20], "count": len(got)})
    place = writers.most_common(1)[0][0][0] if writers else None
    found = bool(olds)
    rows = list({(o["table"], o["key"]): o for o in same_version or olds}.values())
    return {"test": "find_leftover_rows", "ran": True, "rows": rows, "writer": place,
            "constraints_broken_before": broken, "found": found,
            "result": (f"{len(rows)} row(s) that an earlier version of {place} wrote are still there"
                       if found else "no row an earlier version of a rule wrote is among the rows involved") +
                      (f"; state constraints already broken before the request: "
                       f"{', '.join(b['rule'] for b in broken)}" if broken else "")}


# ── 2f, 2g: library code ──────────────────────────────────────────────────────────────────────────────────────────
def code_item(ctx: Context, fn: str) -> Any:
    return next((i for i in ctx.schema.app_code if i.name == fn), None)


def compare_delivery(cand: dict[str, Any], ctx: Context) -> dict[str, Any]:
    fn = cand["place"]
    item = code_item(ctx, fn)
    test: dict[str, Any] = {"test": "compare_delivery", "function": fn}
    if item is None or not item.follows:
        return {**test, "ran": False, "result": f"not run: the state spec's App code has no code {fn} that follows "
                                                "a table"}
    followed = f"{ctx.schema.name}.{item.follows.split('.')[-1]}"
    changed = [c for c in ctx.ex.changes() if c["table"] == followed and c["source"] != "code"]
    if item.side == "device":
        sent = K.deliveries(ctx.ex, ctx.schema, fn)
        txns = {c["txn"] for c in ctx.ex.changes(committed_only=False) if c["table"] == followed}
        asked = [t for t in txns if (ctx.ex.ends.get(t or "") or {}).get("device")]
        answered = [d for d in sent if d.get("result") in ("applied", "refused", "failed")]
        ok = bool(txns) and len(asked) == len(txns) and bool(answered)
        result = ("the changes to the table it follows reached the device code, which answered" if ok else
                  f"{len(txns)} transaction(s) changed {followed} and the device was asked in {len(asked)}, answered "
                  f"in {len(answered)}")
        return {**test, "ran": True, "side": "device", "followed": followed, "delivered": ok,
                "deliveries": sent, "result": result}
    # server code: each queue row the request added and committed, and the code's run on it
    inserted = [c for c in changed if c["op"] == "insert"]
    runs = K.deliveries(ctx.ex, ctx.schema, fn)
    declared = {c.name for c in (ctx.schema.table(followed).columns if ctx.schema.table(followed) else [])
                if c.by_app} & K.words_in(item.text.clean)
    written = set().union(*[set((r.get("written") or {}).keys()) for r in runs]) if runs else set()
    problems = []
    if inserted and not runs:
        problems.append(f"the request added {len(inserted)} row(s) to {followed}, which {fn} follows, and the trace "
                        f"has no run of {fn} on them")
    for r in runs:
        if not r.get("committed"):
            problems.append(f"{fn} ran on row {r.get('row')} but its result did not reach the row: {r.get('reason')}")
    missing = sorted(declared - written) if runs else []
    if missing:
        problems.append(f"by its interface {fn} writes {', '.join(sorted(declared))}, and its runs wrote "
                        f"{', '.join(sorted(written)) or 'nothing'}")
    return {**test, "ran": True, "side": "server", "followed": followed, "rows_added": len(inserted),
            "runs": runs, "delivered": not problems, "problems": problems,
            "result": "; ".join(problems) if problems else f"every row the request added reached {fn}, and its "
                                                            "result came back"}


def expected_dids(ctx: Context, cand: dict[str, Any], fn: str) -> list[str]:
    return [c["did"] for c in ctx.checks if c.get("kind") == "code" and c.get("function") == fn
            and not c.get("passed")]


def rerun_code(cand: dict[str, Any], ctx: Context) -> dict[str, Any]:
    fn = cand["place"]
    item = code_item(ctx, fn)
    test: dict[str, Any] = {"test": "rerun_code", "function": fn}
    if item is None:
        return {**test, "ran": False, "result": "not run: no such library code"}
    if item.side == "sql":
        return rerun_sql_function(cand, ctx, item)
    wants = expected_dids(ctx, cand, fn)
    found = K.deliveries(ctx.ex, ctx.schema, fn)
    reported = [d.get("did") for d in found if d.get("did") is not None]
    out: dict[str, Any] = {**test, "side": item.side, "reported": reported, "expected": wants}
    if item.side == "device":
        differs = bool(wants) and bool(reported) and not any(K.contains(r, w) for r in reported for w in wants)
        return {**out, "ran": False, "differs": differs,
                "result": ("device code is not called again on the server (README.md §정할 것, the default); what it "
                           f"reported ({'; '.join(map(str, reported)) or 'nothing'}) " +
                           ("lacks what was expected (" + "; ".join(wants) + ")" if differs else
                            "does not settle it"))}
    # server code: what it reported and wrote, and, when allowed, the code called again with its recorded input
    again = None
    if ctx.rerun_server_code and ctx.bodies and fn in ctx.bodies:
        again = call_server_code(ctx, fn, found)
    differs = bool(wants) and not any(K.contains(r, w) for r in reported for w in wants)
    if again is not None and wants:
        differs = differs and not any(K.contains(a.get("did"), w) for a in again for w in wants)
    return {**out, "ran": again is not None, "again": again, "differs": differs,
            "result": ("its report lacks what was expected" if differs else "its report does not settle it") +
                      ("" if again is not None else " (not called again: rerun_server_code is off, since calling it "
                                                     "repeats what it does outside the app)")}


def call_server_code(ctx: Context, fn: str, runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The server body called again with each row the request added, in a folder of its own (EXOAPP_RUN_DIR)."""
    body = ctx.bodies[fn]
    item = code_item(ctx, fn)
    followed = f"{ctx.schema.name}.{item.follows.split('.')[-1]}"
    rows = [c["new"] for c in ctx.ex.changes() if c["table"] == followed and c["op"] == "insert" and c.get("new")]
    out = []
    with tempfile.TemporaryDirectory(prefix="dbg-code-") as folder:
        old = os.environ.get("EXOAPP_RUN_DIR")
        os.environ["EXOAPP_RUN_DIR"] = folder
        try:
            for row in rows:
                try:
                    got = body.run(dict(row))
                    columns, did = (got.get("columns"), got.get("did")) if isinstance(got, dict) and "columns" in got \
                        else (got, None)
                    out.append({"row": row, "columns": columns, "did": did})
                except Exception as e:  # noqa: BLE001
                    out.append({"row": row, "error": f"{type(e).__name__}: {e}"})
        finally:
            if old is None:
                os.environ.pop("EXOAPP_RUN_DIR", None)
            else:
                os.environ["EXOAPP_RUN_DIR"] = old
    return out


def rerun_sql_function(cand: dict[str, Any], ctx: Context, item: Any) -> dict[str, Any]:
    """An SQL function called again: on a copy of the state before the request, the function is wrapped so every
    call's arguments and result are kept, the request's statements are sent again, and a call that sees only the
    function's interface gives the output it means for those arguments."""
    fn = item.name
    test: dict[str, Any] = {"test": "rerun_code", "function": fn, "side": "sql"}
    with ctx.copies.scratch() as db:
        with D.connect(ctx.admin, db) as c:
            row = c.execute("SELECT p.oid::regprocedure::text, pg_get_function_result(p.oid), "
                            "array(SELECT format_type(t, NULL) FROM unnest(p.proargtypes) t), "
                            "pg_get_functiondef(p.oid) FROM pg_proc p JOIN "
                            "pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = %s AND p.proname = %s",
                            [ctx.schema.name, fn]).fetchone()
            if row is None:
                return {**test, "ran": False, "result": f"not run: {ctx.schema.name}.{fn} is not in the database"}
            signature, result_type, arg_types, definition = row
            args = ", ".join(f"a{i + 1} {t}" for i, t in enumerate(arg_types))
            passed = ", ".join(f"a{i + 1}" for i in range(len(arg_types)))
            c.execute("CREATE TABLE exoapp_sys.dbg_calls (n serial, args jsonb, result jsonb)")
            c.execute(f"ALTER FUNCTION {signature} RENAME TO {pg.ident(fn + '__dbg')}")
            # An SQL function names its parameters by its own name (`user_last_activity.user_id`), which the rename
            # would turn into a missing table: the definition is put back under the new name, in place, so that what
            # depends on the function keeps depending on it.
            c.execute(re.sub(rf"\b{re.escape(fn)}\b", fn + "__dbg", definition))
            c.execute(f"CREATE FUNCTION {ctx.schema.name}.{pg.ident(fn)}({args}) RETURNS {result_type} LANGUAGE "
                      f"plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $w$ DECLARE r {result_type}; BEGIN "
                      f"r := {ctx.schema.name}.{pg.ident(fn + '__dbg')}({passed}); INSERT INTO exoapp_sys.dbg_calls "
                      f"(args, result) VALUES (jsonb_build_array({passed}), to_jsonb(r)); RETURN r; END $w$")
            c.execute(f"GRANT EXECUTE ON FUNCTION {ctx.schema.name}.{pg.ident(fn)}({', '.join(arg_types)}) TO PUBLIC")
        D.replay(ctx.admin, db, ctx.schema, ctx.rules, ctx.ex)
        seen = D.rows(ctx.admin, db, "SELECT args, result FROM exoapp_sys.dbg_calls ORDER BY n", ctx.schema)
    calls = list({json.dumps(r["args"]): r for r in seen}.values())[:10]
    if not calls:
        return {**test, "ran": True, "calls": [], "differs": False,
                "result": f"the replayed request did not call {fn}"}
    prompt = "\n".join([f"The function: `{fn}({', '.join(item.args or [])})`: {item.text.clean}", "", "The calls:",
                        *[f"{i + 1}. {fn}({', '.join(json.dumps(a) for a in r['args'])})"
                          for i, r in enumerate(calls)]])
    answer = ctx.calls.ask("expected_output", prompt)
    wanted = {o.get("call"): o.get("value") for o in (answer.get("outputs") or []) if isinstance(o, dict)}
    laid = []
    for i, r in enumerate(calls):
        want = wanted.get(i + 1)
        laid.append({"args": r["args"], "returned": r["result"], "expected": want,
                     "same": close(r["result"], want)})
    differs = any(not x["same"] for x in laid)
    return {**test, "ran": True, "calls": laid, "differs": differs,
            "result": f"{sum(not x['same'] for x in laid)} of {len(laid)} call(s) returned other than its interface "
                      "says"}


def close(a: Any, b: Any) -> bool:
    try:
        x, y = float(a), float(b)
        return abs(x - y) <= 1e-3 * max(1.0, abs(x), abs(y))
    except (TypeError, ValueError):
        return K.same(a, b)


# ── 2h: alone ─────────────────────────────────────────────────────────────────────────────────────────────────────
def failure_kind(end: dict[str, Any]) -> str | None:
    err = end.get("error") or {}
    dev = end.get("device") or {}
    if err.get("kind") == "concurrency":
        return f"concurrency {err.get('sqlstate')}"
    if dev.get("result") == "no_answer":
        return "device no_answer"
    return None


def replay_alone(cand: dict[str, Any], ctx: Context) -> dict[str, Any]:
    with ctx.copies.scratch() as db:
        entries = D.replay(ctx.admin, db, ctx.schema, ctx.rules, ctx.ex)
        results = lay(ctx, ctx.failing(cand), db, D.replay_accepted(entries), entries=entries)
    alone = gone(results)
    kinds = {failure_kind(ctx.ex.ends[t]) for t in ctx.ex.txns if ctx.ex.ends.get(t)} - {None}
    ends = [e for e in ctx.events if e.get("kind") == "transaction" and e.get("phase") == "end"]
    same = [e for e in ends if failure_kind(e) in kinds]
    return {"test": "replay_alone", "ran": True, "replay": summary(entries), "checks": results, "passed_alone": alone,
            "failure": sorted(kinds), "same_failures": len(same), "transactions": len(ends),
            "result": (f"alone, the request does what the user expected" if alone else
                       "alone, the request still fails") +
                      f"; the trace has {len(same)} transaction(s) of {len(ends)} ended by the same failure"}


# ── the verdict of each candidate ─────────────────────────────────────────────────────────────────────────────────
def on_tables(place: str, tables: set[str], schema: Any) -> bool:
    """Whether a place (a column <app>.<table>.<column>, a table <app>.<table>, a rule id) is on one of `tables`."""
    parts = str(place).split(".")
    if len(parts) >= 2 and parts[0] == schema.name:
        return f"{parts[0]}.{parts[1]}" in tables
    t = schema.table(parts[0]) if parts and parts[0] != "across" else None
    if t is not None:
        return t.qualified in tables
    st = next((s for s in schema.across if s.id == place), None)
    return bool(st and set(st.tables) & tables)


def findings_on(doc: dict[str, Any], tables: set[str], schema: Any, also: set[str] = frozenset()) -> list[dict]:
    """The documentation check's findings that bear on this request: every difference between the documentation
    the agent had and the state spec's, and the call's findings on `tables` or naming one of `also` (rule ids). A
    finding elsewhere is about something the request did not touch."""
    found = list(doc.get("differs_from_the_state_spec") or [])
    for x in (doc.get("documentation") or []) + (doc.get("schema") or []):
        if x["place"] in also or on_tables(x["place"], tables, schema):
            found.append(x)
    return found


def request_tables(ctx: Context, cand: dict[str, Any] | None = None) -> set[str]:
    """The tables the request's statements and the failing checks name, and those the refusing rules read."""
    out: set[str] = set()
    for s in ctx.ex.statements:
        out |= set(K.tables_in(str(s.get("sql") or ""), ctx.schema))
    for c in ctx.checks:
        if not c.get("passed") and c.get("sql"):
            out |= set(K.tables_in(c["sql"], ctx.schema))
    for other in ctx.cache.get("candidates", []):
        if other["ref"].get("refused") and other.get("place"):
            out |= set(rule_reads(ctx.rules, other["place"], ctx.schema))
    return out


def judge(cand: dict[str, Any], ctx: Context) -> tuple[str, str]:
    kinds = set(cand["kinds"])
    t = {x["test"]: x for x in cand["tests"]}
    if kinds == {"concurrency_timeout"}:
        r = t["replay_alone"]
        return (("concurrency_timeout", r["result"]) if r["passed_alone"] else ("ruled_out", r["result"]))
    if kinds == {"leftover_rows"}:
        r = t["find_leftover_rows"]
        return ("leftover_rows", r["result"]) if r["found"] else ("ruled_out", r["result"])
    if kinds & set(CODE):
        f, g = t.get("compare_delivery"), t.get("rerun_code")
        if "state_code_connection" in kinds and f and f.get("ran") and not f["delivered"]:
            return "state_code_connection", f["result"]
        if "library_code" in kinds and g and g.get("differs"):
            return "library_code", g["result"]
        return "ruled_out", "; ".join(x["result"] for x in (f, g) if x) or "no test settled it"
    if kinds == {"state_schema"}:
        doc = t.get("compare_documentation") or {}
        found = [x for x in doc.get("schema") or [] if on_tables(x["place"], request_tables(ctx), ctx.schema)]
        if cand.get("place") is None and found:
            cand["place"] = found[0]["place"]  # a check that could not be written names no column; the call does
        if "stored" in cand["why"] or "No column of the state schema" in cand["why"]:
            return "state_schema", cand["why"]
        if found:
            return "state_schema", doc["result"]
        return "ruled_out", doc.get("result") or "no test settled it"
    if kinds == set(RULE):
        a, b = t.get("disable_and_replay"), t.get("ask_sentence")
        if a and a.get("ran") and not a["gone"]:
            return "ruled_out", a["result"]
        if not b or not b.get("ran"):
            return "undecided", "the sentence could not be asked"
        if not b["same"]:
            return "rule_translation", b["result"]
        if cand["ref"].get("passed") and b["requires"]["accept"]:
            return "ruled_out", b["result"] + "; the sentence lets this write through"
        if cand["ref"].get("refused") and b["requires"]["accept"] is False:
            doc = compare_documentation(ctx)
            rc = recompose(ctx)
            mine = set(K.tables_in(str((b.get("statement") or {}).get("sql") or ""), ctx.schema))
            if findings_on(doc, mine, ctx.schema, {cand["place"]}):
                return "ruled_out", b["result"] + "; the documentation or the schema explains the refused statement"
            if rc.get("ran") and rc["succeeded"] >= MOSTLY:
                return "ruled_out", b["result"] + "; " + rc["result"] + ", so the rule allows a way"
        return "rule_sentence", b["result"] + "; the translated SQL did what the sentence says, and the user expected "\
                                              "otherwise"
    if kinds == set(STATEMENT):
        doc, rc = t.get("compare_documentation") or {}, t.get("recompose") or {}
        items = findings_on({**doc, "schema": []}, request_tables(ctx), ctx.schema)
        if items:
            cand["place"] = items[0]["place"]
            return "state_documentation", doc["result"]
        schema_found = [x for x in doc.get("schema") or [] if on_tables(x["place"], request_tables(ctx), ctx.schema)]
        if schema_found:  # README.md, 2단계: a fact no column holds, or a column that cannot hold it, is the schema's
            cand["place"] = schema_found[0]["place"]
            return "state_schema", doc["result"]
        if rc.get("ran"):
            if rc["succeeded"] >= MOSTLY:
                return "agent_planning", rc["result"]
            if rc["succeeded"] <= RECOMPOSE_RUNS - MOSTLY:
                return "state_documentation", rc["result"] + " (the same failure from the same documentation)"
            return "undecided", rc["result"]
        return "undecided", "the documentation shows nothing wrong and the request was not composed again"
    return "undecided", "no test for these kinds"


def confirm(cands: list[dict[str, Any]], ctx: Context) -> list[dict[str, Any]]:
    """Run each candidate's tests (README.md, 2단계: only those of its kinds) and judge it."""
    ctx.cache["candidates"] = cands
    for cand in cands:
        kinds = set(cand["kinds"])
        tests: list[dict[str, Any]] = []
        if kinds == set(RULE):
            tests.append(disable_and_replay(cand, ctx))
            tests.append(ask_sentence(cand, ctx))
        if kinds == set(STATEMENT) or kinds == {"state_schema"}:
            tests.append(compare_documentation(ctx))
        if kinds == set(STATEMENT):
            tests.append(recompose(ctx))
        if kinds == {"leftover_rows"}:
            tests.append(find_leftover_rows(cand, ctx))
        if kinds & set(CODE):
            tests.append(compare_delivery(cand, ctx))
            tests.append(rerun_code(cand, ctx))
        if kinds == {"concurrency_timeout"}:
            tests.append(replay_alone(cand, ctx))
        cand["tests"] = tests
        cand["verdict"], cand["reason"] = judge(cand, ctx)
        if cand["verdict"] in ("rule_sentence", "rule_translation") or (
                kinds == set(RULE) and cand["ref"].get("refused")):
            for x in (ctx.cache.get("compare_documentation"), ctx.cache.get("recompose")):
                if x is not None and x not in cand["tests"]:
                    cand["tests"].append(x)
    return cands


# ── step 2's review and the answer ───────────────────────────────────────────────────────────────────────────────
def test_of(cand: dict[str, Any], name: str) -> dict[str, Any]:
    return next((t for t in cand.get("tests") or [] if t["test"] == name), {})


def rule_facts(cand: dict[str, Any], ctx: Context) -> dict[str, Any]:
    """A rule candidate as the developer sees it: the rule, its sentence and translated SQL, and what its tests gave."""
    from .developer import rule_entry  # noqa: PLC0415
    rid = cand["place"]
    b, a = test_of(cand, "ask_sentence"), test_of(cand, "disable_and_replay")
    return {"rule": rid, "kind": ctx.rules.kind_of(rid), "sentence": sentence_of(ctx.schema, rid),
            "translated": rule_entry(ctx.rules, rid), "the write": b.get("statement") or cand["ref"].get("statement"),
            "what the sentence asks of the write (a call that saw only the sentence)": b.get("requires"),
            "what the translated SQL did": b.get("did"),
            "with the rule turned off and the request sent again": a.get("result")}


def failing_shown(cand: dict[str, Any], ctx: Context) -> list[dict[str, Any]]:
    return K.shown(ctx.failing(cand))


def which_rule(cands: list[dict[str, Any]], passed: list[dict[str, Any]], seat: Any, ctx: Context) -> str | None:
    """README.md, 2단계, the developer's review: the app took a write the user expected refused, and no sentence of the
    rules that let it through requires refusing it. The developer names the rule whose sentence changes (one of them
    or another rule of the state spec) or says a new rule is needed; without that answer every such rule is named
    and the note says why."""
    ans = seat.ask(2, "which_rule", "The app took a write the user expected it to refuse, and none of the sentences "
                   "of the rules that let it through requires refusing it. Which rule's sentence do you change so that "
                   "the app refuses this write? Name one rule (one of those below, or another rule of the state spec), "
                   "or say that a new rule is needed.",
                   {"the rules that let the write through": [rule_facts(c, ctx) for c in passed],
                    "the failed checks": failing_shown(passed[0], ctx)},
                   "not answered: every rule that let the write through is named")
    ids = {s.id for s in ctx.schema.statements()}
    if ans is not None and (ans.get("rule") in ids or (ans.get("rule") is None and ans.get("new_rule"))):
        rid = ans.get("rule")
        chosen = next((c for c in passed if c["place"] == rid), None) if rid else None
        if chosen is None:
            chosen = {"id": f"k{len(cands) + 1}", "kinds": list(RULE) if rid else ["rule_sentence"], "place": rid,
                      "why": "The developer named it.", "differences": list(passed[0]["differences"]),
                      "shapes": list(passed[0]["shapes"]), "ref": {"new_rule": not rid, "statement":
                                                                    passed[0]["ref"].get("statement")}, "tests": []}
            cands.append(chosen)
        chosen.update(verdict="rule_sentence", chosen=True)
        why = f"the developer changes the sentence of {rid}" if rid else "the developer says a new rule is needed"
        why += f": {ans['why']}" if ans.get("why") else ""
        chosen["reason"] = f"{chosen['reason']}; {why}" if chosen.get("reason") else why
        for c in passed:
            if c is not chosen:
                c["reason"] += f"; the developer changes {'the sentence of ' + rid if rid else 'a new rule'} instead"
        return None
    for c in passed:
        c["verdict"] = "rule_sentence"
        c["reason"] += "; no sentence that let the write through requires refusing it"
    return ("no sentence that let the write through requires refusing it, so every such rule is named; which sentence "
            "to change, or what new rule to write, is the developer's (README.md §정할 것, the default)")


def pick_top(confirmed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The confirmed candidates of the kind earliest in PRECEDENCE (model.py), one per kind and place: two differences
    can name the same cause by two candidates."""
    rank = min(PRECEDENCE.index(c["verdict"]) for c in confirmed)
    top: list[dict[str, Any]] = []
    for c in confirmed:
        if PRECEDENCE.index(c["verdict"]) != rank:
            continue
        same = next((x for x in top if (x["verdict"], x.get("place")) == (c["verdict"], c.get("place"))), None)
        if same is None:
            top.append(c)
        else:
            same.setdefault("merged", []).append(c["id"])
    return top


def decide(cands: list[dict[str, Any]], seat: Any, ctx: Context
           ) -> tuple[list[dict[str, Any]], str | None, dict[str, Any] | None]:
    """The diagnosis' answer after step 2's review (README.md, 2단계): the causes, the reason when there are several,
    and the conclusion that it is not a bug (the developer says a sentence or a state schema the tests leave says what
    was meant, so the app does not promise the expected result). With no developer the defaults stand (seat.ask)."""
    note = None
    passed = [c for c in cands if c["ref"].get("passed")]
    if passed and all(c["verdict"] == "ruled_out" for c in passed):
        note = which_rule(cands, passed, seat, ctx)
    confirmed = [c for c in cands if c["verdict"] in KINDS]
    if not confirmed:
        both = [c for c in cands if c["verdict"] == "undecided" and set(c["kinds"]) == set(STATEMENT)]
        if both:
            c = both[0]
            return ([{**c, "verdict": "state_documentation"}, {**c, "verdict": "agent_planning"}],
                    f"the statement's candidate was not settled: {c['reason']}", None)
        return [], None, None
    top = pick_top(confirmed)
    for c in top:
        if c["verdict"] == "rule_sentence" and not c.get("chosen"):
            ans = seat.ask(2, "meant", f"After the tests, the sentence of {c['place']} is left as the cause: the "
                           "translated SQL did what the sentence says, and the user expected otherwise. Is the "
                           "sentence what you meant?", {**rule_facts(c, ctx), "the failed checks": failing_shown(c, ctx)},
                           "taken as not what you meant: the expected result is what the app promises, so a sentence "
                           "the tests leave is the one at fault")
            if ans is not None and ans["meant"]:
                c["verdict"] = "ruled_out"
                c["reason"] += "; the developer says the sentence says what was meant"
                return [], None, {"conclusion": "not_promised", "why": f"the developer says the sentence of "
                                  f"{c['place']} says what was meant, so the app does not promise the expected result"
                                  + (f": {ans.get('why')}" if ans.get("why") else "")}
        # A state schema left after the tests is, like a sentence, the developer's intent written down: whether it is
        # what was meant is the developer's (README.md, 2단계, @user 2026-11-29). A check that could not be written
        # was asked in step 1 (must_hold), so it is not asked again.
        if c["verdict"] == "state_schema" and "No column of the state schema" not in c["why"]:
            ans = seat.ask(2, "schema_meant", f"After the tests, {c['place']} in the state schema is left as the "
                           "cause: the expected result does not fit what the state schema says there. Is the state "
                           "schema there what you meant?",
                           {"place": c["place"], "what the tests found": c.get("reason"),
                            "the failed checks": failing_shown(c, ctx)},
                           "taken as not what you meant: the expected result is what the app promises, so the state "
                           "schema the tests leave is the one at fault")
            if ans is not None and ans["meant"]:
                c["verdict"] = "ruled_out"
                c["reason"] = (c.get("reason") or "") + "; the developer says the state schema says what was meant"
                return [], None, {"conclusion": "not_promised", "why": f"the developer says {c['place']} in the "
                                  "state schema says what was meant, so the app does not promise the expected result"
                                  + (f": {ans.get('why')}" if ans.get("why") else "")}
    for c in confirmed:
        if c not in top and not any(c["id"] in x.get("merged", []) for x in top):
            c["explained_by"] = top[0]["verdict"]
    if len(top) > 1 and note is None:
        note = "several candidates of the same kind passed their tests: " + ", ".join(
            f"{c['verdict']} {c['place']}" for c in top)
    return top, note, None
