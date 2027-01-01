"""The server side of the minimal code library (app builder step 3, part 3e; ../app_builder/README.md): a worker that
runs each `· server` function of a state schema over the queue table it follows (schema.AppCodeItem.follows) and writes
the outcome back to the row (../state_schema/README.md, minimal code library).

    bind(schema, bodies)                  the schema's server functions, each bound to its body (BindError names every
                                          function without one, or with a body of the wrong shape)
    load_bodies(folder)                   the bodies in a folder, one module per function: <function>.py
    by_queue(bindings)                    the bindings of each queue table, for a worker of its own each
    Worker(conninfo, schema, bindings, *, base=, role=, attempts=3, backoff=1.0, lease=300.0, name=, changed=)
      .run_once() -> list[Outcome]        every row that has no outcome yet: claim it, run its body, write the outcome
      .serve(stop=None, poll=30.0, told=None)   LISTEN for committed queue writes and run_once on each, and every `poll` s
      .close()

A body is a module or any object with
    PENDING               an SQL condition on the queue row, over its columns, that holds while the row has no outcome
                          (heart.outbox: "status = 'queued'"); the row is `t`, and it may read other tables of the
                          base schema by their qualified names
    run(row) -> outcome   does the action for one row (a dict of all its columns) and returns its outcome, which must
                          end PENDING. Raise to fail; raise Permanent when retrying cannot help. A run that takes a
                          second argument gets `db`: db.query(sql, params) -> rows as dicts, a read as the tables'
                          owner outside the outcome's transaction, and db.base, the schema of the full tables.
    failed(reason, row) -> outcome   the outcome when the last attempt failed; one that takes a third argument gets
                          `db` too (a failed outcome that stamps the time reads the app's clock through it)
run() may yield its outcome instead of returning it. What stands behind the yield then runs once the outcome is
committed, and when it is not written, whatever the reason, NotWritten is raised at the yield: a body that puts files in
place before the rows that name them takes them back there, in an except clause or a context manager. When the process
stops in between, neither happens, and the action is run again (At least once, below).
An outcome is the columns of the row to write back, {column: value}, or {"columns": {...}, "also": [(sql, params),
...]}: `also` holds the app's writes to other tables that go with the outcome (a failed webhook's attempt row, the
rates a download adds), run in the outcome's transaction before the row is written, so they commit or roll back with
it.
An outcome that takes long to write may come in parts, so that others do not wait for it: {"parts": [[(sql, params), ...],
...], "back": [[(sql, params), ...], ...], "columns": ..., "also": ...}. Each part is committed by itself, one after the other,
and `columns` and `also` when all are. The state constraints hold after each. When a part or the end is not written, the
statements of `back` undo those that were, whichever they are (deletes by id, say); they are committed list by list, too, and
hold nothing but what JSON does. Without `back` the parts that were committed stay.
For a port the body adapts the original app's code for that function.

What the worker guarantees.
- Committed rows only. It reads the queue table outside the writer's transaction, so a row whose transaction rolled
  back, is still open, or is prepared and waiting for the device is never seen. The agent interface sends NOTIFY on
  the app's channel (pg.queue_channel) after a commit that wrote a queue table (pg.py, Queue tables: not from a
  trigger, since PREPARE TRANSACTION refuses a transaction that ran NOTIFY). serve() also scans once at start and
  every `poll` seconds, which picks up rows written while no worker ran and rows written by anything but the agent
  interface.
- One row of a queue at a time, in the order of their keys. A worker runs its rows in turn, so an action that takes
  minutes holds up every row behind it. Run a worker for each queue table (by_queue), each in a thread of its own, and
  it holds up those of its own queue only (server.py does so). Bodies of different queues then run at the same time, in
  one process: what they share in Python has to stand that. A worker whose outcome wrote another's queue wakes it.
- One worker per row at a time. A worker claims a row in exoapp_sys.queue_claims (a lease keyed by the table and the
  row's primary key, `lease` seconds long) before running its body, and reads the row again to see it still has no
  outcome. It renews the lease, on a connection of its own, for as long as the body and the write of its outcome take, so
  an action may take longer than a lease; the lease of a worker whose process died runs out. A lease is its worker's by
  name: serve() begins by giving up those that a worker of its name held when it stopped, and goes on with their rows. So
  no two workers that run over one queue at once may share a name.
- An outcome is its row's own. A row that is deleted while its body runs takes the lease along (pg.py, Queue tables), and
  the worker drops the outcome, its `also` included, when it does not hold the lease any more: a new row may have the key
  of the deleted one by then, and it is run for itself. The claim, which reads the row, and a transaction that deletes the
  row are both SERIALIZABLE, so none of the two can miss the other.
- Retries. run() is tried up to `attempts` times in all (default 3), waiting backoff * 2^(i-1) seconds between tries
  (default 1 s, then 2 s); Permanent fails at once. After the last failure, failed(reason, row) is written.
- The outcome is an app write. The worker runs as the full tables' owner (pg.py), so the access checks do not apply to
  it, but the state constraints do: the outcome is written in a SERIALIZABLE transaction and checked at COMMIT
  (pg.py, Isolation); a serialization failure is retried, after a short random wait that grows with each try. Without
  the wait, two workers writing outcomes to one queue table, whose constraint check reads the whole table, retried in
  step and could collide on every try (test_server_worker's two-worker test, 2026-11-27: 1 to 6 runs in
  60 left a row with no outcome after 5 serialization failures in a row).
- An outcome that cannot be written fails the action. When the database refuses it (a state constraint, a value that a
  column does not take), or it is none (no column of the row, or one that leaves the row pending), the row gets
  failed(reason, row) at once, with a reason that begins with REFUSED. Running the action again would end the same way,
  and never come to an outcome. When that one cannot be written either, the row keeps none, the Outcome says why, and the
  action is run again when the lease has run out.
- A large outcome gets through. One that writes for seconds, the rows of an import above all, would collide on every try
  with a user who saves something each second: PostgreSQL notes the pages that a transaction read, and thousands of new
  rows touch every page of an index. So after BESIDE tries the worker takes the app's tables for itself
  (SHARE ROW EXCLUSIVE) before it reads anything. Others that write then wait until the outcome is committed, and those
  that read do not. For the ones that are writing already it waits LOCK_WAIT seconds at most and then lets everybody go on
  before it tries again, for an agent may leave a transaction open between two statements. How long the others wait is up
  to the body: as long as its outcome, or the longest of its parts, takes to write. The other way round, a user's save
  that keeps colliding waits for what the worker is writing, and what the worker writes next waits for it (turns.py).
- Parts are written once. exoapp_sys.queue_parts keeps with each row how many of its outcome's parts are committed, and what
  undoes them. An action that is run again, since the worker stopped in the middle, begins with that.
- At least once, not exactly once. The action and the write of its outcome are separate events. A worker that stops
  after the action and before the outcome is written leaves the row without an outcome; when its lease runs out another
  worker runs the action again (paper §5). A body whose destination can deduplicate passes it a key derived from the
  row's primary key, so the second run is recognised there.

- The clock. A body reads the app's clock, exoapp.now() (pg.py, Time): the time it stamps or compares is the
  moment an experiment froze, not the machine's. The SQL the worker sends for a body reads it so whatever the text
  asks: PENDING, db.query and an outcome's `also` go through pg.clock_sql, so CURRENT_DATE and LOCALTIMESTAMP read
  exoapp.now() as now() does. A body's own Python clock (datetime.now(), time.time()) is not the app's: a body asks
  the database (db.query("SELECT exoapp.now() AS now")). Only the leases run on the real clock (clock_timestamp()),
  since a lease runs out in real seconds.

- What it says it did. An outcome may carry `did`, what the action did in the body's own words ({"columns": ...,
  "did": "sent the message to <address>"}); the debugging trace (trace.py) keeps it with the row, the outcome and the
  row changes of the outcome's transaction, and a body that does not say leaves it empty.

- When the database goes away (it restarts, say), serve() waits for it, 1 second at first and twice as long after each
  try up to 30, and goes on on a new connection: the rows that came meanwhile are found by the pass it then makes, a
  body's db.query waits and runs then, and an outcome whose write was cut off is written then, or found written, so the
  action is not run again for it. `lost` says why there is no connection now (None: there is one), and serve's `told` is
  called when it is lost and when it is back.

- What it changed. `changed` is called after the commit of an outcome with the tables its transaction wrote, the
  triggers' writes included (pg.py, Written tables), and the function's name.

Needs psycopg 3.2 or later (Connection.notifies with a timeout).
"""
from __future__ import annotations

import contextlib
import importlib.util
import inspect
import json
import random
import sys
import threading
import time
import traceback
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from . import pg
from . import trace as tracing
from .schema import StateSchema, Table, app_table
from .turns import Turns

ATTEMPTS = 3
BACKOFF = 1.0  # seconds before the second try; doubled before each later one
LEASE = 300.0  # seconds a claim holds a row; renewed whenever a third of it has passed
BATCH = 100  # rows of one queue table taken per scan
SERIALIZATION_RETRIES = 5
BESIDE = 2  # tries to write an outcome beside the app's other writers, before one that they wait for
LOCK_WAIT = 2.0  # seconds that this one waits for those that are writing already
REFUSED = "the outcome was refused: "  # what failed() is told of an outcome that could not be written begins with this
NO_FAULT = ("08", "53", "57", "58")  # SQLSTATE classes of an error that is not the outcome's: no disk or memory left, a stop
RECONNECT = (1.0, 30.0)  # seconds between tries for a new connection: at first, and at most


class Permanent(Exception):
    """Raised by a body when retrying cannot help (a malformed row, a recipient the destination refuses)."""


class NotWritten(Exception):
    """Raised at the yield of a run whose outcome was not written (module docstring); the message says why."""


class BindError(Exception):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


@dataclass
class Binding:
    function: str
    table: Table
    pending: str
    run: Callable[[dict[str, Any]], dict[str, Any]]
    failed: Callable[[str, dict[str, Any]], dict[str, Any]]


@dataclass
class Unwritten:
    """Why an outcome was not written."""
    why: str
    wrong: bool = False  # the outcome is at fault: written again it would be refused again
    ended: bool = False  # the row has one by now, which may be this very one, written before the connection was lost


@dataclass
class Outcome:
    """What a worker did with one row: done (run succeeded, outcome written), failed (every try failed, failed()'s
    outcome written), unrecorded (the outcome could not be written, or its row is gone; reason says why), or skipped (the
    row had an outcome by the time it was claimed)."""
    function: str
    table: str
    key: str  # the row's primary key, as a JSON array
    status: str
    attempts: int
    reason: str | None = None
    written: dict[str, Any] | None = None


class Db:
    """What a body may read (run(row, db)): db.query(sql, params) on the worker's connection, as the tables' owner,
    db.base, the schema of the full tables (or several, comma-separated, when the app keeps its tables in more than
    one; pg.base_schemas), and db.rel(table), the quoted full table of a state-spec table name in any of them."""

    def __init__(self, worker: Worker):
        self._worker, self.base = worker, worker.base

    def rel(self, table: str) -> str:
        return pg.base_rel(self.base, table)

    def query(self, sql: str, params: Any = None) -> list[dict[str, Any]]:
        sql = pg.clock_sql(sql)  # the app's clock (module docstring, The clock)
        cur = self._worker._ask(sql, params)
        if cur.description is None:
            return []
        names = [d.name for d in cur.description]
        return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def _takes_db(fn: Callable[..., Any], before: int = 1) -> bool:
    """Whether `fn` takes `db` after its `before` arguments (run(row, db), failed(reason, row, db))."""
    try:
        params = [p for p in inspect.signature(fn).parameters.values()
                  if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    except (TypeError, ValueError):
        return False
    return len(params) >= before + 1


_KEYS = {"columns", "also", "did", "parts", "back"}  # of an outcome that is more than the row's columns


def _whole(outcome: Any) -> bool:
    return isinstance(outcome, dict) and "columns" in outcome and set(outcome) <= _KEYS


def split_outcome(outcome: Any) -> tuple[Any, list[Any]]:
    """(the row's columns, the other writes at the end) of an outcome in either form."""
    return (outcome["columns"], list(outcome.get("also") or [])) if _whole(outcome) else (outcome, [])


def outcome_parts(outcome: Any) -> tuple[list[Any], list[Any] | None]:
    """(the parts, what undoes them) of an outcome."""
    return (list(outcome.get("parts") or []), outcome.get("back")) if _whole(outcome) else ([], None)


def outcome_did(outcome: Any) -> Any:
    """What the body said it did (the outcome's `did`), or None."""
    return outcome.get("did") if _whole(outcome) else None


def bind(schema: StateSchema, bodies: Mapping[str, Any]) -> list[Binding]:
    out: list[Binding] = []
    problems: list[str] = []
    for item in schema.app_code:
        if item.side != "server":
            continue
        body = bodies.get(item.name)
        table = schema.table(item.follows) if item.follows else None
        if table is None:
            problems.append(f"{item.name}: the schema names no table it follows")
            continue
        if body is None:
            problems.append(f"{item.name}: no body (it follows {table.qualified})")
            continue
        pending = getattr(body, "PENDING", None)
        if not isinstance(pending, str) or not pending.strip():
            problems.append(f"{item.name}: PENDING is the SQL condition on a row of {table.qualified} that holds "
                            "while the row has no outcome")
        for need in ("run", "failed"):
            if not callable(getattr(body, need, None)):
                problems.append(f"{item.name}: the body has no {need}()")
        if not problems or not problems[-1].startswith(f"{item.name}:"):
            out.append(Binding(item.name, table, pg.clock_sql(pending.strip()), body.run, body.failed))
    extra = sorted(set(bodies) - {i.name for i in schema.app_code if i.side == "server"})
    problems += [f"{name}: a body for no server function of the schema" for name in extra]
    if problems:
        raise BindError(problems)
    return out


def by_queue(bindings: list[Binding]) -> list[list[Binding]]:
    """The bindings of each queue table. Functions that follow one table stay together: a row that waits for one of them may
    be the other's until then."""
    out: dict[str, list[Binding]] = {}
    for b in bindings:
        out.setdefault(b.table.name, []).append(b)
    return list(out.values())


def load_bodies(folder: Path | str) -> dict[str, Any]:
    """The bodies in a folder: each <function>.py (a name not starting with _) is one function's body. A module whose
    name starts with _ is a helper the bodies may import by name (`import _common`): the folder is on sys.path while
    they load."""
    bodies: dict[str, Any] = {}
    folder = str(Path(folder).resolve())
    # A helper another folder's bodies imported under the same name (every app's `_common`) stays in sys.modules and would
    # be the one `import _common` finds here, so a process that loads two apps' bodies (the driver runs several conditions
    # of an app, which each have a server folder) must not keep it.
    for helper in {p.stem for p in Path(folder).glob("_*.py") if not p.name.startswith("__")}:
        loaded = sys.modules.get(helper)
        if loaded is not None and Path(getattr(loaded, "__file__", None) or "").resolve().parent != Path(folder):
            del sys.modules[helper]
    added = folder not in sys.path
    if added:
        sys.path.insert(0, folder)
    try:
        for path in sorted(Path(folder).glob("*.py")):
            if path.name.startswith("_"):
                continue
            spec = importlib.util.spec_from_file_location(f"exoapp_server_body_{path.stem}", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module  # where Python itself looks for it, as for a dataclass of its
            spec.loader.exec_module(module)
            bodies[path.stem] = module
    finally:
        if added:
            sys.path.remove(folder)
    return bodies


class Worker:
    """One worker, with its own connection, over the queues of its bindings. Several may run over one queue (threads or
    processes, each with a name of its own) for more throughput: the leases keep them off each other's rows."""

    def __init__(self, conninfo: str, schema: StateSchema, bindings: list[Binding], *, base: str | None = None,
                 role: str | None = None, attempts: int = ATTEMPTS, backoff: float = BACKOFF, lease: float = LEASE,
                 name: str | None = None, trace: tracing.Sink | None = None,
                 changed: Callable[[list[str], str], None] | None = None, turns: Turns | None = None):
        if attempts < 1:
            raise ValueError("attempts counts every try, the first included: at least 1")
        import psycopg  # noqa: PLC0415 - only the worker needs a database driver
        from psycopg import sql

        self._psycopg, self._sql = psycopg, sql
        errors = psycopg.errors  # what a transaction may meet beside another, and is run again for
        self._collided = (errors.SerializationFailure, errors.DeadlockDetected, errors.LockNotAvailable)
        self.schema, self.bindings = schema, bindings
        self.base = base or f"{schema.name}_app"
        self.attempts, self.backoff, self.lease = attempts, backoff, lease
        self.name = name or f"worker-{uuid.uuid4().hex[:8]}"
        self.trace = trace
        self.changed = changed
        self.turns = turns or Turns()  # one for all that write to the database from this process
        self._payload: dict[str, Any] | None = None  # the outcome's counts and row changes (trace.py)
        self.channel = pg.queue_channel(schema.name)
        self.conninfo, self.role = conninfo, role or f"{schema.name}_owner"
        # a queue table by either of its names, as what announces it may have it (pg.queue_channel)
        queues = {t: {t, app_table(t, pg.base_schemas(self.base))[1]} for t in
                  {i.follows for i in schema.app_code if i.side == "server" and i.follows} | {b.table.name for b in bindings}}
        self._mine = set().union(*(queues[b.table.name] for b in bindings))
        self._others = set().union(*queues.values()) - self._mine
        self.lost: str | None = None
        self._stop: threading.Event | None = None  # while it serves: what ends it
        self._told: Callable[[str | None], None] | None = None
        self._connect()
        self._keys = {b.table.name: self._primary_key(b.table.name) for b in bindings}
        self._has_parts = self.conn.execute("SELECT to_regclass('exoapp_sys.queue_parts') IS NOT NULL").fetchone()[0]
        tables = ", ".join(sorted(self._qualified(t.name) for t in schema.tables))
        self._alone = (f"SET LOCAL lock_timeout = {round(1000 * LOCK_WAIT)}; "
                       f"LOCK TABLE {tables} IN SHARE ROW EXCLUSIVE MODE; SET LOCAL lock_timeout TO DEFAULT")
        self.db = Db(self)

    def close(self) -> None:
        self.conn.close()

    # ── the connection ─────────────────────────────────────────────────────────────────────────────────────────────
    def _open(self) -> Any:
        """A connection of the tables' owner."""
        conn = self._psycopg.connect(self.conninfo, autocommit=True)
        try:
            conn.execute(self._sql.SQL("SET ROLE {}").format(self._sql.Identifier(self.role)))
        except BaseException:
            conn.close()
            raise
        return conn

    def _connect(self) -> None:
        self.conn = self._open()
        if self._stop is not None:
            try:
                self.conn.execute(self._sql.SQL("LISTEN {}").format(self._sql.Identifier(self.channel)))
            except BaseException:
                self.close()
                raise

    def _ask(self, query: Any, params: Any = None) -> Any:
        """A statement outside any transaction, one that may run twice: sent again when the connection was lost."""
        while True:
            try:
                return self.conn.execute(query, params) if params is not None else self.conn.execute(query)
            except self._psycopg.OperationalError as e:
                self._reconnect(e)

    def _gone(self, error: Exception) -> bool:
        """Whether `error` came of the connection's end and not of a statement."""
        return self.conn.closed or getattr(error, "sqlstate", None) in ("57P01", "57P02", "57P03", "57P05")

    def _reconnect(self, error: Exception) -> None:
        """A new connection in place of one that was lost (module docstring). Raises `error` when the connection is there,
        when the worker does not serve, and when serve() is to stop."""
        if self._stop is None or not self._gone(error):
            raise error
        self.close()
        self._tell(f"{type(error).__name__}: {str(error).strip().splitlines()[0]}")
        wait, most = RECONNECT
        while not self._stop.wait(wait):
            try:
                self._connect()
            except self._psycopg.OperationalError as e:
                self.lost, wait = f"{type(e).__name__}: {str(e).strip().splitlines()[0]}", min(most, 2 * wait)
                continue
            self._tell(None)
            return
        raise error

    def _tell(self, lost: str | None) -> None:
        self.lost = lost
        if self._told is not None:
            self._told(lost)

    def __enter__(self) -> Worker:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ── SQL pieces ─────────────────────────────────────────────────────────────────────────────────────────────────
    def _qualified(self, table: str) -> str:
        return pg.base_rel(self.base, table)  # the app's table in whichever of its schemas holds it

    def _primary_key(self, table: str) -> list[str]:
        rows = self.conn.execute(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid "
            "AND a.attnum = ANY (i.indkey) WHERE i.indrelid = %s::regclass AND i.indisprimary "
            "ORDER BY array_position(i.indkey::int2[], a.attnum)", (self._qualified(table),)).fetchall()
        if not rows:
            raise ValueError(f"{self._qualified(table)} has no primary key: the worker keys its leases by it")
        return [r[0] for r in rows]

    def _key_expr(self, table: str) -> str:
        return "jsonb_build_array(" + ", ".join(f"t.{pg.ident(k)}" for k in self._keys[table]) + ")::text"

    # ── one pass ────────────────────────────────────────────────────────────────────────────────────────────────────
    def run_once(self) -> list[Outcome]:
        outcomes: list[Outcome] = []
        for b in self.bindings:
            for key in self._pending_keys(b):
                outcome = self._process(b, key)
                if outcome is not None:
                    outcomes.append(outcome)
        return outcomes

    def _pending_keys(self, b: Binding) -> list[str]:
        key = self._key_expr(b.table.name)
        in_order = ", ".join(f"t.{pg.ident(k)}" for k in self._keys[b.table.name])  # as numbers, not as their text
        rows = self._ask(
            f"SELECT {key} FROM {self._qualified(b.table.name)} t WHERE ({b.pending}) AND NOT EXISTS ("
            f"SELECT 1 FROM exoapp_sys.queue_claims c WHERE c.tbl = %s AND c.row_key = {key} "
            f"AND c.until > clock_timestamp()) ORDER BY {in_order} LIMIT {BATCH}", (b.table.name,)).fetchall()
        return [r[0] for r in rows]

    def _claim(self, b: Binding, key: str) -> tuple[bool, dict[str, Any] | None]:
        """Claim the row and read it, in one transaction: whether it was this worker's to take, and the row, None when it has
        an outcome already or is gone. The claim is made again when a transaction beside it, one that deletes the row above
        all, does not let it through."""
        claim = (
            "INSERT INTO exoapp_sys.queue_claims (tbl, row_key, worker, until) "
            "VALUES (%s, %s, %s, clock_timestamp() + make_interval(secs => %s)) "
            "ON CONFLICT (tbl, row_key) DO UPDATE SET worker = EXCLUDED.worker, until = EXCLUDED.until "
            # its own again, should the answer to the first try have been lost
            "WHERE exoapp_sys.queue_claims.until <= clock_timestamp() OR exoapp_sys.queue_claims.worker = EXCLUDED.worker "
            "RETURNING worker")
        read = (f"SELECT t.* FROM {self._qualified(b.table.name)} t WHERE {self._key_expr(b.table.name)} = %s "
                f"AND ({b.pending})")
        while True:
            try:
                with self.turns.beside():
                    self.conn.execute("BEGIN ISOLATION LEVEL SERIALIZABLE")
                    if self.conn.execute(claim, (b.table.name, key, self.name, self.lease)).fetchone() is None:
                        self.conn.execute("ROLLBACK")
                        return False, None  # another worker holds it
                    cur = self.conn.execute(read, (key,))
                    row = cur.fetchone()
                    self.conn.execute("COMMIT" if row is not None else "ROLLBACK")
                    return True, None if row is None else {d.name: v for d, v in zip(cur.description, row)}
            except self._collided:
                self.conn.execute("ROLLBACK")
                time.sleep(random.uniform(0.01, 0.05))
            except self._psycopg.OperationalError as e:
                self._reconnect(e)

    def _held(self, b: Binding, key: str) -> bool:
        """Whether the row's lease is this worker's still."""
        return self._ask(self._MINE, (b.table.name, key, self.name)).fetchone() is not None

    _MINE = "SELECT 1 FROM exoapp_sys.queue_claims WHERE tbl = %s AND row_key = %s AND worker = %s"

    @contextlib.contextmanager
    def _renewed(self, b: Binding, key: str) -> Iterator[None]:
        """Renew the row's lease for as long as the block runs, on a connection of its own, which is made when the first
        third of the lease has passed: the body may be using the worker's."""
        done = threading.Event()

        def renew() -> None:
            conn = None
            while not done.wait(self.lease / 3):
                try:
                    conn = conn or self._open()
                    conn.execute("UPDATE exoapp_sys.queue_claims SET until = clock_timestamp() + make_interval(secs => %s) "
                                 "WHERE tbl = %s AND row_key = %s AND worker = %s", (self.lease, b.table.name, key, self.name))
                except self._psycopg.Error:  # the database is away: again after the next third
                    if conn is not None:
                        conn.close()
                    conn = None
            if conn is not None:
                conn.close()

        threading.Thread(target=renew, name="exoapp-lease", daemon=True).start()
        try:
            yield
        finally:
            done.set()

    def _release(self, b: Binding, key: str) -> None:
        self._ask("DELETE FROM exoapp_sys.queue_claims WHERE tbl = %s AND row_key = %s AND worker = %s",
                  (b.table.name, key, self.name))

    def _process(self, b: Binding, key: str) -> Outcome | None:
        mine, row = self._claim(b, key)
        if not mine:
            return None
        if row is None:
            return Outcome(b.function, b.table.name, key, "skipped", 0, "the row has an outcome already")
        with self._renewed(b, key):
            if (problem := self._take_back(b, key)) is not None:  # of a run that was cut off
                return Outcome(b.function, b.table.name, key, "unrecorded", 0, problem.why)
            return self._run(b, key, row)

    def _run(self, b: Binding, key: str, row: dict[str, Any]) -> Outcome:
        """Run the body for a row that is claimed, and write the outcome."""
        run = written = reason = None
        tries = 0
        started = time.monotonic()
        while tries < self.attempts:
            tries += 1
            try:
                run = b.run(dict(row), self.db) if _takes_db(b.run) else b.run(dict(row))
                written = next(run, None) if inspect.isgenerator(run) else run
                reason = None
                break
            except Permanent as e:
                reason = f"{e}" or type(e).__name__
                break
            except Exception as e:  # noqa: BLE001 - every failure of the action is retried, whatever its kind
                reason = f"{type(e).__name__}: {e}"
                if tries < self.attempts and self.backoff > 0:
                    time.sleep(self.backoff * 2 ** (tries - 1))
                if not self._held(b, key):
                    break
        status, problem = "done", None
        if reason is None:
            problem = self._recorded(b, key, written)
            self._go_on(run, problem)
            if problem is not None and problem.wrong:
                reason = REFUSED + problem.why
        if reason is not None:
            status = "failed"
            written = b.failed(reason, dict(row), self.db) if _takes_db(b.failed, 2) else b.failed(reason, dict(row))
            problem = self._recorded(b, key, written)
        if self.trace is not None:
            self.trace.code_run(function=b.function, table=b.table.name, key=key, ok=status == "done",
                                attempts=tries, ms=round(1000 * (time.monotonic() - started)),
                                did=outcome_did(written), reason=problem.why if problem else reason,
                                written=split_outcome(written)[0], payload=self._payload if problem is None else None,
                                committed=problem is None)
        if problem is not None:
            return Outcome(b.function, b.table.name, key, "unrecorded", tries, problem.why, written)
        return Outcome(b.function, b.table.name, key, status, tries, reason, written)

    @staticmethod
    def _go_on(run: Any, problem: Unwritten | None) -> None:
        """What a run that yielded its outcome has to do after it was written, or was not. An error there is no longer the
        action's: it is told on the console."""
        if not inspect.isgenerator(run):
            return
        try:
            if problem is None or problem.ended:
                next(run, None)
            else:
                run.throw(NotWritten(problem.why))
        except (NotWritten, StopIteration):
            pass
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def _recorded(self, b: Binding, key: str, outcome: Any) -> Unwritten | None:
        """Write the outcome, its parts first; what of these is written goes again when the rest is not."""
        self._payload = None
        parts, back = outcome_parts(outcome)
        if parts and (self.trace is not None or not self._has_parts):  # all at once: a trace has one transaction for an outcome
            outcome = {**outcome, "also": [s for part in parts for s in part] + list(outcome.get("also") or []), "parts": None}
            parts = []
        problem = None
        for n, part in enumerate(parts, 1):
            if problem is None:
                problem = self._sure(b, key, part, part=(n, back))
        problem = problem or self._record(b, key, outcome)
        if parts and problem is not None and not problem.ended and self._held(b, key):
            problem = self._take_back(b, key) or problem
        return problem

    def _take_back(self, b: Binding, key: str) -> Unwritten | None:
        """Undo the parts of an outcome that were committed without its end; None when nothing of them is left."""
        if not self._has_parts or (kept := self._ask("SELECT back FROM exoapp_sys.queue_parts WHERE tbl = %s AND row_key = %s",
                                                     (b.table.name, key)).fetchone()) is None:
            return None
        for statements in json.loads(kept[0]) or []:
            if (problem := self._sure(b, key, statements)) is not None:
                return Unwritten(f"what was written of the outcome could not be undone: {problem.why}")
        self._ask("DELETE FROM exoapp_sys.queue_parts WHERE tbl = %s AND row_key = %s", (b.table.name, key))
        return None

    def _record(self, b: Binding, key: str, outcome: Any) -> Unwritten | None:
        """Write the end of the outcome, the row's own columns and what goes with them, and give up the lease; None when written,
        else why not. The lease is not the transaction's to delete: it is renewed while that runs, which may take as long as an
        action does."""
        sql = self._sql
        values, also = split_outcome(outcome)
        if not isinstance(values, dict) or not values:
            return Unwritten(f"{b.function}: the body returned {outcome!r}, not the columns to write back", wrong=True)
        unknown = [c for c in values if b.table.column(c) is None]
        if unknown:
            return Unwritten(f"{b.function}: {', '.join(unknown)} is not a column of {b.table.qualified}", wrong=True)
        setters = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in values)
        update = sql.SQL("UPDATE {} t SET {} WHERE {} = %s AND ({}) RETURNING ({})").format(
            sql.SQL(self._qualified(b.table.name)), setters, sql.SQL(self._key_expr(b.table.name)),
            sql.SQL(b.pending), sql.SQL(b.pending))
        problem = self._sure(b, key, also, end=(update, [*values.values(), key]))
        if problem is None or problem.ended:
            self._release(b, key)
        return problem

    def _sure(self, b: Binding, key: str, statements: list[Any], **what: Any) -> Unwritten | None:
        """_write, again when the connection was lost before it was known to be done."""
        while True:
            try:
                return self._write(b, key, statements, **what)
            except self._psycopg.OperationalError as e:
                self._reconnect(e)

    def _write(self, b: Binding, key: str, statements: list[Any], *, part: tuple[int, Any] | None = None,
               end: tuple[Any, list[Any]] | None = None) -> Unwritten | None:
        """The statements in one SERIALIZABLE transaction: a `part` of the row's outcome (its number, and what undoes all of them),
        its `end` (the UPDATE of the row), or neither."""
        if not all(isinstance(a, (list, tuple)) and len(a) == 2 and isinstance(a[0], str) for a in statements):
            return Unwritten(f"{b.function}: {'also' if end else 'a part'} is not a list of (sql, params)", wrong=True)
        at = (b.table.name, key)
        for attempt in range(SERIALIZATION_RETRIES):
            if attempt:  # apart from the transaction it collided with, which may be retrying too (module docstring)
                time.sleep(random.uniform(0.01, 0.05) * attempt)
            try:
                with self.turns.beside():
                    self.conn.execute("BEGIN ISOLATION LEVEL SERIALIZABLE")
                    if attempt >= BESIDE:
                        self.conn.execute(self._alone)
                    if self.conn.execute(self._MINE, (*at, self.name)).fetchone() is None:
                        self.conn.execute("ROLLBACK")
                        return Unwritten("the row was deleted while its function ran, or another worker has it now: the outcome "
                                         "is dropped")
                    if part is not None:
                        number, back = part
                        counted = self.conn.execute(
                            "INSERT INTO exoapp_sys.queue_parts (tbl, row_key, done, back) VALUES (%s, %s, 1, %s) ON CONFLICT DO NOTHING RETURNING 1",
                            (*at, json.dumps(back))) if number == 1 else self.conn.execute(
                            "UPDATE exoapp_sys.queue_parts SET done = %s WHERE tbl = %s AND row_key = %s AND done = %s RETURNING 1", (number, *at, number - 1))
                        if counted.fetchone() is None:  # committed already: the connection was lost before that was known
                            self.conn.execute("ROLLBACK")
                            return None
                    for statement, params in statements:
                        self.conn.execute(pg.clock_sql(statement), params)
                    if end is not None:
                        if self._has_parts:
                            self.conn.execute("DELETE FROM exoapp_sys.queue_parts WHERE tbl = %s AND row_key = %s", at)
                        rows = self.conn.execute(*end).fetchall()
                        if not rows:
                            self.conn.execute("ROLLBACK")
                            return Unwritten("the row had an outcome by the time this one was written; the action may have run "
                                             "twice", ended=True)
                        if rows[0][0]:
                            self.conn.execute("ROLLBACK")
                            return Unwritten(f"{b.function}: the outcome leaves the row pending ({b.pending})", wrong=True)
                    # the triggers run at COMMIT and the state constraints now, so that what they write is noted too
                    self.conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
                    written, queues = self.conn.execute(
                        "SELECT current_setting('exoapp.w', true), current_setting('exoapp.q', true)").fetchone()
                    if self.trace is not None and end is not None:
                        counts, changes = self.conn.execute(
                            "SELECT current_setting('exoapp.trc', true), current_setting('exoapp.trw', true)").fetchone()
                        self._payload = {"counts": json.loads(counts) if counts else {},
                                         "changes": json.loads(changes) if changes else []}
                    self.conn.execute("COMMIT")
                    break
            except self._collided:
                self.conn.execute("ROLLBACK")
            except Exception as e:  # noqa: BLE001 - a refusal, or a value that cannot be sent, which psycopg says in many ways
                if isinstance(e, self._psycopg.OperationalError) and self._gone(e):
                    raise
                if self.conn.info.transaction_status != self._psycopg.pq.TransactionStatus.IDLE:
                    self.conn.execute("ROLLBACK")
                diag = getattr(e, "diag", None)
                detail = f" ({diag.message_detail})" if diag is not None and diag.message_detail else ""
                return Unwritten(f"{type(e).__name__}: {(str(e).splitlines() or [''])[0]}{detail}",
                                 wrong=(getattr(e, "sqlstate", None) or "")[:2] not in NO_FAULT)
        else:
            return Unwritten(f"the outcome collided with other transactions {SERIALIZATION_RETRIES} times in a row")
        if written and self.changed is not None:
            self.changed(written.split(","), b.function)
        for table in (queues or "").split(","):
            if table in self._others:  # its own it looks through again after this pass
                self._ask("SELECT pg_notify(%s, %s)", (self.channel, table))
        return None

    # ── serving ─────────────────────────────────────────────────────────────────────────────────────────────────────
    def serve(self, stop: threading.Event | None = None, poll: float = 30.0,
              told: Callable[[str | None], None] | None = None) -> None:
        """Run until `stop` is set: a pass at start, a pass after each commit to one of its queues that is announced
        (NOTIFY), and a pass every `poll` seconds for rows no notification announced. A pass that ran something is
        followed by another, for the rows that came meanwhile."""
        self._stop, self._told = stop or threading.Event(), told
        try:
            self._ask(self._sql.SQL("LISTEN {}").format(self._sql.Identifier(self.channel)))
            self._ask("DELETE FROM exoapp_sys.queue_claims WHERE worker = %s AND tbl = ANY (%s)",
                      (self.name, [b.table.name for b in self.bindings]))
            wakes, last = True, time.monotonic()
            while not self._stop.is_set():
                if wakes or time.monotonic() - last >= poll:
                    wakes, last = bool(self.run_once()), time.monotonic()
                    continue
                try:
                    for n in self.conn.notifies(timeout=min(0.5, poll), stop_after=1):
                        wakes = n.payload not in self._others
                except self._psycopg.OperationalError as e:
                    self._reconnect(e)
                    wakes = True
        except self._psycopg.OperationalError:
            if not self._stop.is_set():
                raise
        finally:
            self._stop = self._told = None
