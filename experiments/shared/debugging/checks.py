"""Step 1's first half (README.md, section 과정, 1단계; the check format is section 확인): the check writer turns the
report's expected result into checks, and code lays each check on the trace, on the states just before and after
the request that rewind.py rebuilds from it. The checks that fail are the differences, each with its shape and what
it points to. The request is not run again.

    schema_text(schema)                         what the check writer sees of the state spec: no state rules
    write_checks(report, schema, calls)         the check writer's checks, each with an id
    evaluate(checks, report, ex, copies, schema)  each check with `passed` and `actual`
    differences(evaluated, ex, schema, copies)  the failed checks, each with its shape and what it points to
    evaluate_run(checks, report, events, ...)   the same checks laid on another run (the second experiment lays a
                                                report's checks on the bug-free version's run)
"""
from __future__ import annotations

import datetime as dt
import decimal
import re
from typing import Any

from . import db as D
from .model import Execution

CHECK_KINDS = ("state", "accepted", "answer", "code")


# ── what the check writer sees ───────────────────────────────────────────────────────────────────────────────────
def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def schema_text(schema: Any) -> str:
    """The state schema as the check writer and the documentation check see it: each table's one line and columns
    (type, who sets it, what it holds), the time zone, and the minimal code library's interfaces; none of the state
    rules (REQUIREMENTS.md §논문 서술: the state schema is the part of the state spec that describes the tables)."""
    out = [f"# {schema.app or schema.name} state schema"]
    zone = schema.time_zone
    if zone is not None:
        out.append(f"Time zone: {zone.name}" + (f" (per user: {schema.name}.{zone.table}.{zone.column})"
                                                if zone.per_user else ""))
    for t in schema.tables:
        out += ["", f"## {t.qualified} ({'runtime, ui' if t.ui else t.state})"]
        if t.one_line is not None and t.one_line.clean:
            out.append(t.one_line.clean)
        out += ["", "| column | type | set by | what it holds |", "|---|---|---|---|"]
        out += [f"| `{c.name}` | {_cell(c.type_text)} | {', '.join(c.set_by)} | {_cell(c.holds.clean)} |"
                for c in t.columns]
    if schema.app_code:
        out += ["", "## App code (the minimal code library)"]
        out += [f"- `{i.name}{'(' + ', '.join(i.args) + ')' if i.args is not None else ''}` · {i.side}: "
                f"{i.text.clean}" for i in schema.app_code]
    return "\n".join(out) + "\n"


def report_text(report: dict[str, Any]) -> str:
    lines = [f"User id: {report['user']}", f"When: {report['at']}", f"Request: {report['request']}"]
    if report.get("answer"):
        lines.append(f"The agent's answer: {report['answer']}")
    lines += [f"What the user saw: {report['actual']}", f"What the user expected: {report['expected']}"]
    return "\n".join(lines)


def check_problem(c: Any) -> str | None:
    if not isinstance(c, dict):
        return "a check is a JSON object"
    if "cannot" in c:
        return None if isinstance(c.get("cannot"), str) and c["cannot"].strip() else "cannot names the fact"
    kind = c.get("kind")
    if kind not in CHECK_KINDS:
        return f"kind is one of {', '.join(CHECK_KINDS)}"
    if kind == "state":
        if not isinstance(c.get("sql"), str) or not c["sql"].strip().lower().startswith(("select", "with")):
            return "a state check's sql is one SELECT"
        if "after" not in c and c.get("unchanged") is not True:
            return "a state check gives after, or unchanged: true"
    if kind == "accepted" and not isinstance(c.get("value"), bool):
        return "an accepted check's value is true or false"
    if kind == "answer" and c.get("value") in (None, ""):
        return "an answer check gives the value"
    if kind == "code" and not (isinstance(c.get("function"), str) and isinstance(c.get("did"), str)):
        return "a code check gives function and did"
    return None


def write_checks(report: dict[str, Any], schema: Any, calls: Any) -> list[dict[str, Any]]:
    """The check writer's checks (README.md, section 확인). It sees the report and the state schema, never the
    translated SQL nor the trace (../../bug_locating/README.md, the LLM call table). A check of the wrong shape is
    sent back once with what is wrong; one that is still wrong is left out and kept in `dropped`."""
    prompt = f"{report_text(report)}\n\n{schema_text(schema)}"
    answer = calls.ask("write_checks", prompt)
    checks = answer.get("checks") if isinstance(answer, dict) else None
    problems = ([f"check {i + 1}: {p}" for i, c in enumerate(checks or []) if (p := check_problem(c))]
                if isinstance(checks, list) and checks else ["no checks"])
    if problems:
        answer = calls.ask("write_checks", prompt + "\n\nYour last answer had these problems; answer again:\n"
                           + "\n".join(problems))
        checks = answer.get("checks") if isinstance(answer, dict) else []
    out = []
    for c in checks or []:
        if check_problem(c) is None:
            out.append({"id": f"c{len(out) + 1}", **{k: v for k, v in c.items() if k != "id"}})
    return out


# ── comparing values (as ../app_builder/story_tester.py norm and answer_gives compare Then's values) ─────────────
def norm(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float, decimal.Decimal)):
        return decimal.Decimal(str(value)).normalize()
    if isinstance(value, (dt.date, dt.datetime, dt.time)):
        return value.isoformat()
    text = " ".join(str(value).split()).strip().lower()
    if text in ("", "none", "null"):
        return None
    if text in ("true", "false"):
        return text == "true"
    try:
        return decimal.Decimal(text).normalize()
    except decimal.InvalidOperation:
        return text


def same(a: Any, b: Any) -> bool:
    na, nb = norm(a), norm(b)
    if isinstance(na, bool) and isinstance(nb, decimal.Decimal):  # bool columns hold 0 or 1
        return decimal.Decimal(int(na)) == nb
    if isinstance(nb, bool) and isinstance(na, decimal.Decimal):
        return decimal.Decimal(int(nb)) == na
    return na == nb


def moment(value: Any) -> dt.datetime | None:
    if isinstance(value, dt.datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
    if not isinstance(value, str) or not re.match(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d", value.strip()):
        return None
    try:
        when = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)


def same_or_near(a: Any, b: Any, seconds: float = 2.0) -> bool:
    """same(), and two moments within `seconds` of each other: a time the app stamped as a write ran is read back
    from the database, while whoever expects it knows only when the trace says the transaction began."""
    if same(a, b):
        return True
    x, y = moment(a), moment(b)
    return x is not None and y is not None and abs((x - y).total_seconds()) <= seconds


_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")


def gives(answer: str | None, value: Any) -> bool:
    """Whether the agent's answer gives the expected short value: the value's text is in it, or its one number is
    among the answer's numbers."""
    if not answer:
        return False
    text, want = " ".join(str(answer).split()).lower(), " ".join(str(value).split()).lower()
    if want and want in text:
        return True
    numbers = _NUMBER.findall(want)
    if len(numbers) == 1 and re.fullmatch(r"[^\d]*-?\d+(?:[.,]\d+)?[^\d]*", want):
        target = decimal.Decimal(numbers[0].replace(",", "."))
        return any(decimal.Decimal(n.replace(",", ".")) == target for n in _NUMBER.findall(text))
    return False


def rows_give(rows: Any, value: Any, count: int | None = None) -> bool:
    """Whether what a read returned gives an answer check's value: one of its values is that value (a number may
    carry a unit in the check, `76 kg`), or the value is how many rows it returned. A text value must be the whole
    value, so `s_bench2` does not give `2`."""
    if count is not None and same(count, value):
        return True
    for r in rows or []:
        for v in (r.values() if isinstance(r, dict) else r if isinstance(r, list) else [r]):
            if same(v, value) or (isinstance(norm(v), decimal.Decimal) and gives(str(v), value)):
                return True
    return False


def contains(did: Any, want: str) -> bool:
    return bool(did) and " ".join(want.split()).lower() in " ".join(str(did).split()).lower()


# ── what the trace says ──────────────────────────────────────────────────────────────────────────────────────────
def last_write(ex: Execution) -> dict[str, Any] | None:
    """The request's last statement that writes, with whether it was taken: the statement passed and its
    transaction committed (the user sees what stayed)."""
    last = None
    for s in ex.statements:
        if D.is_write(s.get("sql")):
            end = ex.ends.get(s.get("txn") or "") or {}
            taken = bool(s.get("ok")) and bool(end.get("committed"))
            last = {"line": s["line"], "txn": s.get("txn"), "n": s.get("n"), "sql": s.get("sql"), "taken": taken,
                    "error": s.get("error") or (end.get("error") if not end.get("committed") else None),
                    "outcome": end.get("outcome"), "device": end.get("device")}
    return last


def deliveries(ex: Execution, schema: Any, function: str) -> list[dict[str, Any]]:
    """What the trace holds of a library function's work in the request: a device function's answers to the changes
    of the table it follows, a server function's runs on the request's queue rows."""
    item = next((i for i in schema.app_code if i.name == function), None)
    if item is None:
        return []
    followed = f"{schema.name}.{item.follows.split('.')[-1]}" if item.follows else None
    out = []
    if item.side == "device":
        for txn in ex.txns:
            dev = (ex.ends.get(txn) or {}).get("device")
            if dev and followed in {c.get("table") for c in dev.get("sent") or []}:
                out.append({"txn": txn, "line": ex.ends[txn]["line"], "side": "device", "result": dev.get("result"),
                            "did": dev.get("did"), "reason": dev.get("reason"), "sent": dev.get("sent")})
    elif item.side == "server":
        for run in ex.code_runs:
            if run.get("function") == function:
                out.append({"line": run["line"], "side": "server", "row": run.get("row"), "ok": run.get("ok"),
                            "did": run.get("did"), "reason": run.get("reason"), "written": run.get("written"),
                            "committed": run.get("committed")})
    return out


def state_result(c: dict[str, Any], admin_dsn: str, before_db: str, after_db: str, schema: Any) -> dict[str, Any]:
    """A state check on two databases: {"passed", "actual": {"before", "after"[, "error"]}}."""
    before = D.value(admin_dsn, before_db, c["sql"], schema)
    after = D.value(admin_dsn, after_db, c["sql"], schema)
    actual: dict[str, Any] = {"before": before.get("value"), "after": after.get("value")}
    if "error" in before or "error" in after:
        actual["error"] = before.get("error") or after.get("error")
        return {"passed": False, "actual": actual}
    ok = True
    if "after" in c:
        ok &= same(c["after"], after["value"])
    if c.get("unchanged"):
        ok &= same(before["value"], after["value"])
    if "before" in c:
        ok &= same(c["before"], before["value"])
    return {"passed": bool(ok), "actual": actual}


def evaluate(checks: list[dict[str, Any]], report: dict[str, Any], ex: Execution, copies: Any,
             schema: Any) -> list[dict[str, Any]]:
    """Each check with `passed` and `actual`, laid on the request's trace and on the states just before and after it
    (copies.before(), copies.after())."""
    out = []
    for c in checks:
        r = dict(c)
        if "cannot" in c:
            r.update(passed=False, actual={"cannot": c["cannot"]})
        elif c["kind"] == "state":
            r.update(state_result(c, copies.admin, copies.before(), copies.after(), schema))
        elif c["kind"] == "accepted":
            last = last_write(ex)
            taken = last["taken"] if last else None
            r["actual"] = {"taken": taken, "statement": last}
            r["passed"] = (taken is True) if c["value"] else (taken is not True)
        elif c["kind"] == "answer":
            answer = report.get("answer") or report.get("actual")
            r["actual"] = {"answer": answer}
            r["passed"] = gives(answer, c["value"])
            if c.get("sql"):
                data = D.value(copies.admin, copies.before(), c["sql"], schema)
                r["actual"]["data"] = data
        elif c["kind"] == "code":
            found = deliveries(ex, schema, c["function"])
            r["actual"] = {"deliveries": found}
            r["passed"] = any(contains(d.get("did"), c["did"]) for d in found)
        out.append(r)
    return out


# ── step 1's review ──────────────────────────────────────────────────────────────────────────────────────────────
def shown(evaluated: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The checks as the developer sees them: what each says and asks for, and what the request's trace gave."""
    keys = ("id", "kind", "says", "sql", "after", "unchanged", "before", "value", "function", "did", "cannot", "why",
            "passed", "actual")
    return [{k: c[k] for k in keys if k in c} for c in evaluated]


EARLIER_ROWS = "rows of the tables the request touched that an earlier version of a rule wrote (the rule has been " \
               "changed since, so the app as it is now would not write them)"


def earlier_rule_rows(ex: Execution, copies: Any, schema: Any, limit: int = 10) -> list[dict[str, Any]]:
    """The rows of the tables the request's statements name whose column a rule wrote in a version that is not the
    rule's version now (trace_back.old_version_rows), with the value the row held: what a developer needs to tell a
    value the app promises from one a rule left before it was fixed. Empty without copies or such rows."""
    from exoapp import trace as tracing  # noqa: PLC0415

    from .model import history  # noqa: PLC0415
    from .trace_back import old_version_rows  # noqa: PLC0415
    if copies is None:
        return []
    tables = sorted({t for st in ex.statements for t in tables_in(str(st.get("sql") or ""), schema)})
    past = history(copies.events, ex.first_line, schema)
    olds = old_version_rows(past, tracing.rule_versions(schema, copies.rules), tables)
    return [{"table": o["table"], "row": o["key"], "column": o["column"],
             "value": ((past.get((o["table"], o["key"])) or {}).get("row") or {}).get(o["column"]),
             "written by": o["writer"], "the rule's version then": o["version"],
             "the rule's version now": o["current_version"]} for o in olds[:limit]]


def review(seat: Any, report: dict[str, Any], written: list[dict[str, Any]], evaluated: list[dict[str, Any]],
           ex: Execution, copies: Any, schema: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]],
                                                         dict[str, Any] | None]:
    """Step 1's review (README.md, section 과정, 1단계): the developer says whether the checks say what the app should
    have done (and gives them as they should be when not; they are laid on the trace again), whether a fact no column
    holds must be held, and whether the app promises the expected result. Returns the checks, the checks laid on the
    trace, and the conclusion that it is not a bug (None when it is one). With no developer the defaults stand."""
    ans = seat.ask(1, "checks_right", "The process turned the expected result into the checks below and laid them on "
                   "what the app recorded of the request (`passed`, `actual`). Do the checks say what the app should "
                   "have done for this request? When they do not, give them as they should be, in the same form.",
                   {"checks": shown(evaluated)},
                   "the checks as the check writer wrote them (no developer reviewed them)")
    if ans is not None and not ans["right"]:
        fixed = [c for c in ans.get("checks") or [] if check_problem(c) is None]
        if fixed:
            written = [{"id": f"c{i + 1}", **{k: v for k, v in c.items() if k not in ("id", "passed", "actual")}}
                       for i, c in enumerate(fixed)]
            evaluated = evaluate(written, report, ex, copies, schema)
    cannot = [c for c in evaluated if "cannot" in c]
    if cannot:
        ans = seat.ask(1, "must_hold", "No column of the state schema holds a fact the expected result needs (below). "
                       "Must the app hold it?", {"facts": [{"fact": c["cannot"], "why": c.get("why")} for c in cannot]},
                       "yes: the expected result is what the app promises (no developer reviewed it)")
        if ans is not None and not ans["must_hold"]:
            return written, evaluated, {"conclusion": "not_promised", "why": "the developer says the app need not hold "
                                        f"it: {ans.get('why') or ''}".strip()}
    ans = seat.ask(1, "promised", "Is the expected result one the app promises for this request? The checks the "
                   "process wrote from it, and what the request's trace gave for each, are below.",
                   {"checks": shown(evaluated), **({EARLIER_ROWS: earlier} if (earlier := earlier_rule_rows(
                       ex, copies, schema)) else {})},
                   "yes: the expected result is what the app promises (no developer reviewed it)")
    if ans is not None and not ans["promised"]:
        return written, evaluated, {"conclusion": "not_promised", "why": "the developer says the app does not promise "
                                    f"it: {ans.get('why') or ''}".strip()}
    return written, evaluated, None


# ── differences ──────────────────────────────────────────────────────────────────────────────────────────────────
def tables_in(sql: str, schema: Any) -> list[str]:
    """The app's tables a statement names (<prefix>.<table>), in the schema's order."""
    named = set(re.findall(rf"\b{re.escape(schema.name)}\.\"?(\w+)", sql or ""))
    return [t.qualified for t in schema.tables if t.name in named]


def words_in(sql: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", sql or "")}


def literals_in(sql: str) -> set[str]:
    return set(re.findall(r"'((?:[^']|'')*)'", sql or ""))


def named_keys(c: dict[str, Any], schema: Any, copies: Any) -> set[str]:
    """The keys of rows of the check's tables that its SELECT names as text literals, as either copy holds them."""
    from .model import key_columns  # noqa: PLC0415
    literals = sorted(literals_in(c.get("sql", "")))
    found: set[str] = set()
    if not literals or copies is None:
        return found
    for table in tables_in(c.get("sql", ""), schema):
        keys = key_columns(schema, table)
        if len(keys) != 1:
            continue
        for db in (copies.before(), copies.after()):
            got = D.rows(copies.admin, db, f"SELECT {keys[0]}::text AS k FROM {table} WHERE {keys[0]}::text = ANY(%s)",
                         schema, [literals])
            found |= {r["k"] for r in got}
    return found


def relevant_changes(c: dict[str, Any], ex: Execution, schema: Any, named: set[str], *,
                     committed_only: bool = True) -> list[dict[str, Any]]:
    """The request's row changes a state check reads: those of the tables its SELECT names, narrowed to the rows
    whose key the SELECT names when it names any row's key (`named`, from named_keys)."""
    from .model import key_columns  # noqa: PLC0415
    tables = set(tables_in(c.get("sql", ""), schema))
    found = [ch for ch in ex.changes(committed_only=committed_only) if ch["table"] in tables]
    if not named:
        return found

    def key_values(ch: dict[str, Any]) -> set[str]:
        image = ch.get("new") or ch.get("old") or {}
        return {str(image.get(k)) for k in key_columns(schema, ch["table"], image)}

    return [ch for ch in found if key_values(ch) & named]


def differences(evaluated: list[dict[str, Any]], ex: Execution, schema: Any, copies: Any = None
                ) -> list[dict[str, Any]]:
    """Each failed check as a difference: its shape (README.md, section 신고와 진단서의 형식) and what it points to,
    in the order of the trace (the earliest first)."""
    out = []
    for c in evaluated:
        if c.get("passed"):
            continue
        d: dict[str, Any] = {"check": c["id"], "says": c.get("says") or c.get("cannot")}
        if "cannot" in c:
            d.update(shape=None, cannot=c["cannot"], points_to={}, line=ex.first_line)
        elif c["kind"] == "state":
            actual = c["actual"]
            named = named_keys(c, schema, copies)
            changes = relevant_changes(c, ex, schema, named)
            tried = [ch for ch in relevant_changes(c, ex, schema, named, committed_only=False) if not ch["committed"]]
            expects_change = "after" in c and not same(c["after"], actual.get("before"))
            if actual.get("error"):
                shape = "missing_change"
            elif c.get("unchanged") or ("after" in c and not expects_change):
                shape = "unwanted_change"
            elif "before" in c and not same(c["before"], actual.get("before")):
                shape = "wrong_value"
                d["before_differs"] = True
            elif changes:
                shape = "wrong_value"
            else:
                shape = "missing_change"
            d.update(shape=shape, points_to={"changes": changes, "tried": tried, "tables": tables_in(c["sql"], schema)},
                     line=(changes[0]["line"] if changes else tried[0]["line"] if tried else ex.first_line))
        elif c["kind"] == "accepted":
            last = c["actual"].get("statement")
            d.update(shape="acceptance_reversed", expected=c["value"], points_to={"statement": last},
                     line=last["line"] if last else ex.first_line)
        elif c["kind"] == "answer":
            reads = [s for s in ex.statements if not D.is_write(s.get("sql")) and s.get("ok")
                     and s.get("rows_returned") is not None]
            d.update(shape="wrong_answer", points_to={"reads": [{"line": s["line"], "txn": s.get("txn"),
                                                                 "n": s.get("n"), "sql": s.get("sql"),
                                                                 "rows_returned": s.get("rows_returned")}
                                                                for s in reads]},
                     line=reads[-1]["line"] if reads else ex.lines[1])
        elif c["kind"] == "code":
            found = c["actual"]["deliveries"]
            d.update(shape="outside_effect", function=c["function"], points_to={"deliveries": found},
                     line=found[0]["line"] if found else ex.lines[1])
        out.append(d)
    return sorted(out, key=lambda d: d["line"])


def evaluate_run(checks: list[dict[str, Any]], report: dict[str, Any], events: list[dict[str, Any]], *, schema: Any,
                 rules: Any, admin_dsn: str, db: str, base: str | None = None,
                 keep_copies: bool = False) -> list[dict[str, Any]]:
    """The checks of a diagnosis laid on another run: `report` names that run's request in `events` (its user and
    times), `db` is that run's database (no other session may be on it). The copies it makes are dropped."""
    from .model import execution  # noqa: PLC0415
    ex = execution(events, report, schema)
    if not ex.txns:
        raise ValueError(f"no transaction of user {report['user']} in the report's window")
    copies = D.Copies(admin_dsn, db, schema, rules, events, ex, base=base)
    try:
        return evaluate(checks, report, ex, copies, schema)
    finally:
        if not keep_copies:
            copies.drop_all()
