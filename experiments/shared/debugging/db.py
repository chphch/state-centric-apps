"""The databases the debugging process works on (README.md, section 과정): copies of the app state rebuilt from the
trace, and replays of a request's statements on them. Nothing here writes the live database: every copy is made with
CREATE DATABASE ... TEMPLATE, which needs the source to have no other session (the server stopped, or a copy made with
pg_dump given as the source), and dropped by its owner here.

    Copies(admin_dsn, source_db, schema, rules, events, ex)
      .before() / .after()      the state just before and just after the request (rewind.restore_before, keep=)
      .scratch(from_db)         a fresh copy of one of them, for a test that writes
      .drop_all()
    value(admin_dsn, db, sql, schema)          one SELECT as a superuser, past the access rules
    user_interface(admin_dsn, db, schema, rules, user, device=, device_wait=)   an AgentInterface acting as the user
    replay(admin_dsn, db, schema, rules, ex, ...)   the request's statements again, transaction by transaction
"""
from __future__ import annotations

import contextlib
import datetime as dt
import decimal
import json
import uuid
from collections.abc import Callable, Iterator
from typing import Any

from exoapp import pg, rewind
from exoapp.agent_interface import AgentInterface, DeviceAnswer, SQLError, device_tables

from .model import Execution

READ_ROWS = 100  # rows of a replayed read kept, as many as the trace keeps of a read (../exoapp/trace.py MAX_ROWS)


def _psycopg() -> Any:
    import psycopg  # noqa: PLC0415 - only the database parts need a driver
    return psycopg


def conninfo(admin_dsn: str, db: str) -> str:
    from psycopg.conninfo import make_conninfo  # noqa: PLC0415
    return make_conninfo(admin_dsn, dbname=db)


def connect(admin_dsn: str, db: str | None = None) -> Any:
    return _psycopg().connect(conninfo(admin_dsn, db) if db else admin_dsn, autocommit=True)


def jsonable(value: Any) -> Any:
    """A value read from PostgreSQL as JSON keeps it: numbers by value, times as ISO text."""
    if isinstance(value, decimal.Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return "\\x" + bytes(value).hex()
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    return value


def prepare(admin_dsn: str, db: str, schema: Any, users: list[str]) -> None:
    """What a copy made with TEMPLATE lacks (runtime_tester.prepare_copy says why): the database's time zone and each
    user's settings in it."""
    with connect(admin_dsn, db) as c:
        if (zone := pg.database_zone_sql(schema)):
            c.execute(zone)
        for u in sorted(set(users)):
            c.execute(pg.user_sql(schema.name, u))


class Copies:
    """The copies one diagnosis makes, all dropped by drop_all (diagnose.py calls it unless asked to keep them)."""

    def __init__(self, admin_dsn: str, source_db: str, schema: Any, rules: pg.Rules, events: list[dict[str, Any]],
                 ex: Execution, *, base: str | None = None, users: list[str] | None = None, tag: str | None = None):
        self.admin, self.source, self.schema, self.rules = admin_dsn, source_db, schema, rules
        self.events, self.ex, self.base = events, ex, base
        self.users = sorted(set(users or []) | {ex.user})
        self.tag = tag or uuid.uuid4().hex[:8]
        self.made: list[str] = []
        self._before: str | None = None
        self._after: str | None = None
        self.mismatches: dict[str, list[dict[str, Any]]] = {}

    def _name(self, what: str) -> str:
        return f"dbg_{self.tag}_{what}_{uuid.uuid4().hex[:6]}"[:63]

    def before(self) -> str:
        if self._before is None:
            name = self._name("before")
            out = rewind.restore_before(self.admin, self.source, name, self.events, self.ex.txns[0], self.schema,
                                        self.rules, base=self.base, users=self.users)
            self.made.append(name)
            self.mismatches["before"] = out["mismatches"]
            self._before = name
        return self._before

    def after(self) -> str:
        if self._after is None:
            name = self._name("after")
            out = rewind.restore_before(self.admin, self.source, name, self.events, self.ex.txns[0], self.schema,
                                        self.rules, base=self.base, users=self.users, keep=self.ex.kept_lines())
            self.made.append(name)
            self.mismatches["after"] = out["mismatches"]
            self._after = name
        return self._after

    @contextlib.contextmanager
    def scratch(self, from_db: str | None = None) -> Iterator[str]:
        """A copy of `from_db` (the state before the request by default) that a test may write, dropped after."""
        source = from_db or self.before()
        name = self._name("scratch")
        with connect(self.admin) as c:
            c.execute(f"CREATE DATABASE {pg.ident(name)} TEMPLATE {pg.ident(source)}")
        try:
            prepare(self.admin, name, self.schema, self.users)
            yield name
        finally:
            drop(self.admin, name)

    def drop_all(self) -> None:
        for name in self.made:
            drop(self.admin, name)
        self.made = []
        self._before = self._after = None


def drop(admin_dsn: str, name: str) -> None:
    with connect(admin_dsn) as c:
        c.execute(f"DROP DATABASE IF EXISTS {pg.ident(name)} WITH (FORCE)")


# ── reading a copy ───────────────────────────────────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def admin_session(admin_dsn: str, db: str, schema: Any) -> Iterator[Any]:
    """A superuser connection that names tables as the agent does (<app>.<table>) and reads every row: a superuser is
    not held by row-level security, and the agent's views keep the columns A1 does not hide."""
    c = connect(admin_dsn, db)
    try:
        c.execute(f"SET search_path = exoapp, pg_catalog, {pg.ident(schema.name)}")
        yield c
    finally:
        c.close()


def value(admin_dsn: str, db: str, sql: str, schema: Any) -> dict[str, Any]:
    """The first column of the first row one SELECT gives, read-only: {"value": v} or {"error": why}."""
    psycopg = _psycopg()
    try:
        with admin_session(admin_dsn, db, schema) as c:
            c.execute("BEGIN READ ONLY")
            try:
                row = c.execute(sql).fetchone()
            finally:
                c.execute("ROLLBACK")
        return {"value": None if row is None else jsonable(row[0])}
    except psycopg.Error as e:
        return {"error": str(e).strip().splitlines()[0][:400]}


def rows(admin_dsn: str, db: str, sql: str, schema: Any, params: Any = None) -> list[dict[str, Any]]:
    with admin_session(admin_dsn, db, schema) as c:
        cur = c.execute(sql, params)
        names = [d.name for d in cur.description or []]
        return [{k: jsonable(v) for k, v in zip(names, r, strict=True)} for r in cur.fetchall()]


def column_types(admin_dsn: str, db: str, app: str) -> dict[str, dict[str, str]]:
    """The SQL type of each column of the agent's tables, as ../app_builder/deploy.py column_types reads them for the
    state documentation it registers."""
    out: dict[str, dict[str, str]] = {}
    with connect(admin_dsn, db) as c:
        for table, column, kind in c.execute(
                "SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_attribute a JOIN pg_class c "
                "ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND "
                "a.attnum > 0 AND NOT a.attisdropped", [app]).fetchall():
            out.setdefault(table, {})[column] = kind
    return out


# ── acting as the user ───────────────────────────────────────────────────────────────────────────────────────────
def user_interface(admin_dsn: str, db: str, schema: Any, rules: pg.Rules, user: str, *,
                   device: Callable[[list[dict[str, Any]]], Any] | None = None,
                   device_wait: float = 5.0) -> AgentInterface:
    """The agent interface on `db` acting as `user`. It logs in as the superuser and takes on the user's login role
    with SET SESSION AUTHORIZATION, which makes session_user the user's role, so me(), row-level security and the
    privileges are the user's as at login, with no password; the role's per-database settings (search_path, the
    isolation level) are what a login would read, so they are set here as pg.user_sql sets them."""
    kw: dict[str, Any] = {}
    if device_tables(schema):
        kw = {"device": device or (lambda changes: DeviceAnswer(True)), "device_wait": device_wait}
    iface = AgentInterface(conninfo(admin_dsn, db), schema, rules, **kw)
    role = pg.role_name(schema.name, user)
    iface.conn.execute(f"SET SESSION AUTHORIZATION {pg.ident(role)}")
    iface.conn.execute(f"SET search_path = exoapp, pg_catalog, {pg.ident(schema.name)}")
    iface.conn.execute("SET default_transaction_isolation = serializable")
    return iface


def set_clock(admin_dsn: str, db: str, at: str | None) -> None:
    """Freeze the app's clock (exoapp_sys.clock) at `at` unless the copy has one frozen already (the experiment's)."""
    if not at:
        return
    with connect(admin_dsn, db) as c:
        if c.execute("SELECT count(*) FROM exoapp_sys.clock").fetchone()[0]:
            return
        c.execute("INSERT INTO exoapp_sys.clock (frozen) VALUES (%s::timestamptz)", [at])


def clear_clock(admin_dsn: str, db: str) -> None:
    with connect(admin_dsn, db) as c:
        c.execute("DELETE FROM exoapp_sys.clock")


def is_write(sql: Any) -> bool:
    words = str(sql or "").lower().replace("(", " ").split()
    if not words:
        return False
    if words[0] in ("insert", "update", "delete", "merge"):
        return True
    return words[0] == "with" and any(w in ("insert", "update", "delete", "merge") for w in words[1:])


def replay(admin_dsn: str, db: str, schema: Any, rules: pg.Rules, ex: Execution, *,
           device: Callable[[list[dict[str, Any]]], Any] | None = None, device_wait: float = 5.0,
           statements: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The request's statements (or `statements`, trace statement events) sent again as the user, transaction by
    transaction as the trace holds them: BEGIN, the statements, then COMMIT, or ROLLBACK where the agent rolled back
    or a replayed statement failed. Each transaction runs with the clock frozen at the time it began, unless the copy
    has a frozen clock of its own. By default the device answers as it answered in the trace (applied when the trace
    has no answer). Returns one entry per transaction: its statements' outcomes and how it ended."""
    sent = statements if statements is not None else ex.statements
    by_txn: dict[str, list[dict[str, Any]]] = {}
    for s in sent:
        if s.get("txn"):
            by_txn.setdefault(s["txn"], []).append(s)
    out: list[dict[str, Any]] = []
    answer: dict[str, Any] = {}  # the device's recorded answer for the transaction being replayed

    def recorded(changes: list[dict[str, Any]]) -> Any:
        return answer.get("now") or DeviceAnswer(True)

    iface = user_interface(admin_dsn, db, schema, rules, ex.user, device=device or recorded, device_wait=device_wait)
    try:
        for txn in ex.txns:
            had_clock = False
            with connect(admin_dsn, db) as c:
                had_clock = bool(c.execute("SELECT count(*) FROM exoapp_sys.clock").fetchone()[0])
            if not had_clock:
                set_clock(admin_dsn, db, ex.begins[txn]["t"])
            end = ex.ends.get(txn) or {}
            dev = end.get("device") or {}
            # a device that did not answer in time is answered for here: the replay asks what the request does
            # when the device answers (replay_alone)
            answer["now"] = (DeviceAnswer(bool(dev.get("applied")), dev.get("reason"), dev.get("did"))
                             if dev and dev.get("result") != "no_answer" else None)
            entry: dict[str, Any] = {"txn": txn, "statements": [], "outcome": None}
            failed = False
            try:
                iface.execute("BEGIN")
                for s in by_txn.get(txn, []):
                    try:
                        result = iface.execute(s["sql"], s.get("params"))
                        entry["statements"].append({"n": s.get("n"), "sql": s["sql"], "ok": True,
                                                    "result": _short(result),
                                                    **({"rows": jsonable(result[:READ_ROWS])}
                                                       if isinstance(result, list) else {})})
                    except SQLError as e:
                        failed = True
                        entry["statements"].append({"n": s.get("n"), "sql": s["sql"], "ok": False,
                                                    "error": str(e)[:600]})
                        break
                if failed or agent_rolled_back(end):
                    iface.execute("ROLLBACK")
                    entry["outcome"] = "rolled_back"
                else:
                    iface.execute("COMMIT")
                    entry["outcome"] = "committed"
            except SQLError as e:
                entry["outcome"] = "refused_at_commit"
                entry["error"] = str(e)[:600]
                if iface.open:
                    with contextlib.suppress(SQLError):
                        iface.execute("ROLLBACK")
            finally:
                if not had_clock:
                    clear_clock(admin_dsn, db)
            out.append(entry)
    finally:
        iface.close()
    return out


def agent_rolled_back(end: dict[str, Any]) -> bool:
    """Whether the agent itself ended a traced transaction with a ROLLBACK (or left it open): a transaction the
    server rolled back because a statement failed (a refusal, a cancellation by a concurrent transaction, a
    timeout) has the failure in its end event, and the agent would have committed it. A replay ends it the way the
    agent meant to, so that what the request does alone, or with a rule off, is what it shows."""
    if end.get("outcome") != "rolled_back":
        return False
    error = end.get("error")
    return not error or error.get("kind") == "closed"


def _short(result: Any) -> Any:
    if isinstance(result, list):
        return {"rows": len(result), "first": jsonable(result[:5])}
    return jsonable(result)


def replay_accepted(entries: list[dict[str, Any]]) -> bool | None:
    """Whether the replay's last write was taken (committed), as checks.py reads the trace's; None without a write."""
    last = None
    for e in entries:
        for s in e["statements"]:
            if is_write(s["sql"]):
                last = (s["ok"], e["outcome"])
    if last is None:
        return None
    return bool(last[0]) and last[1] == "committed"


def dumps(value_: Any) -> str:
    return json.dumps(jsonable(value_), ensure_ascii=False, sort_keys=True)
