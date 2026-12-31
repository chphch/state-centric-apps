"""The agent interface (app builder step 3, part 3d; ../app_builder/README.md): `apis.sql.execute` for a CodeAct
agent acting for one app user on the PostgreSQL app state that pg.py builds. It runs every statement on that user's
own login role (pg.user_sql), so row-level security, the access checks and me() all see that user.

    iface = AgentInterface(conninfo, schema, rules, device=..., device_wait=...)   # conninfo logs in as the user
    iface.apis.sql.execute("SELECT id FROM heart.sets")                            # -> [{"id": ...}, ...]
    iface.batch([("SELECT id FROM heart.sets", None), ...], rollback=False)        # -> [result, ...]

What it accepts (classify): one statement per call that reads or writes (SELECT, WITH, VALUES, TABLE, INSERT,
UPDATE, DELETE, MERGE; a data-modifying CTE is a write), and BEGIN / START TRANSACTION, COMMIT / END and
ROLLBACK / ABORT. Everything else is refused before it reaches PostgreSQL: SET and RESET, SHOW, DO, COPY, EXPLAIN,
DDL, LOCK, SAVEPOINT, PREPARE and the rest. A user may not call set_config either (pg.py revokes it), so the
transaction's bookkeeping in exoapp.* settings cannot be rewritten through a SELECT.
The rules rest on this, so it does not hang on one reading of the text. The text is read as PostgreSQL's own scanner reads it
(sqlread.py, Tokens). A read or a write then goes to PostgreSQL over the extended protocol (send), in which PostgreSQL itself
refuses a text of more than one command. And PostgreSQL's answer says what it ran: when that is no read or write, the
transaction is rolled back.

Transactions. A statement sent outside BEGIN is a
transaction of its own. BEGIN opens a SERIALIZABLE transaction that lasts until the agent's COMMIT or ROLLBACK. When
a statement fails inside it, PostgreSQL aborts the transaction and keeps it aborted until ROLLBACK, as psql does; a
COMMIT of an aborted transaction rolls it back and says so.

A batch (batch) is several statements in one transaction of their own, for a client that knows them all beforehand, as
a GUI does: each statement's result, or an SQLError whose `at` is the index of the one that failed (None when the COMMIT
did). It takes reads and writes only, and runs, commits and refuses as the same statements between BEGIN and COMMIT
would; with rollback=True it undoes what the statements did instead, and asks and tells nobody.

Reads. A statement outside BEGIN and a batch that only read run REPEATABLE READ and READ ONLY: on one snapshot, as in a
SERIALIZABLE transaction, but PostgreSQL keeps no record of what they read. It would keep that for as long as any writing
transaction that ran beside them, in a table for the locks of all (max_pred_locks_per_transaction), and a few hundred
searches beside one long import filled it. A read needs no more. What a snapshot shows is what the transactions committed
by then leave when they run one after the other, since each that wrote was SERIALIZABLE: so every State constraint holds
in it. And nothing is written in the same transaction for what was read. One that calls a function that writes after all
(25006) is run again as a writing transaction.

Running again. PostgreSQL undoes a SERIALIZABLE transaction that it cannot order among those that ran beside it (40001),
or that waits for one waiting for it (40P01). The transactions that the interface begins and ends itself, a statement
outside BEGIN and a batch, are run again then, TRIES times in all, after a short random wait: their client has been told
nothing yet. After the first BESIDE tries, or one that took longer than LONG seconds, they run while no other of them does
(turns.py). No device has been asked either, since a transaction is prepared first and a prepared one can no longer fail
that way. A transaction the agent opened is the agent's to run again: it has read the results.

Giving way. An agent may think for a minute between two statements of its transaction, and what others save meanwhile must
not wait for it. So whoever keeps the sessions may have it undone (give_way; server.py says when). Whatever the agent sends
next is answered with GAVE_WAY until it has sent ROLLBACK, COMMIT or BEGIN, as after a statement that failed.

A connection that the database ended, as when it restarts, is not opened again here. The owner of the interface makes a new
one, and may run a transaction again that the interface began itself unless `committing` says that its COMMIT was on the
way: whether that one took effect is not known (server.py does both).

What changed. `changed` is called after each commit that wrote a table, with those tables (<app>.<table>, the triggers'
writes included; pg.py, Written tables) and the interface's `source`, whatever its owner set it to for the request.

COMMIT (the changes go to the device that
follows the rows). The interface first runs the
transaction's deferred work with SET CONSTRAINTS ALL IMMEDIATE: the triggers run at COMMIT, once per unit the
transaction changed, then the state constraints on what they leave (pg.py, the deferred check). A refusal there rolls
the transaction back before any device is asked, and only then does the interface read what the transaction changed
in runtime and queue tables, so a commit-time trigger's own runtime writes reach the device too. The device follows a
runtime table when a `· device` function of the minimal code library follows it (device_tables). A transaction that
changed none of those tables commits as it is. Every runtime table but a UI table has device code that follows it
(schema.py refuses one that does not); a UI table is followed by the screen, which the framework does not generate
yet, so its changes commit that way too. A transaction that changed a table a device follows (pg.py logs every
runtime change in exoapp.rt) is first prepared, and once prepared it can no longer fail to commit. The interface then
sends those changes to the device callback and waits at most `device_wait` seconds: when the device answers that it
applied them, COMMIT PREPARED; when it refuses, fails or does not answer in time, ROLLBACK PREPARED, and the agent gets
the reason with the whole transaction undone (an outbox row queued in it is gone too, so no message leaves). The wait
limit is not decided, so it has no default: an app with a table a device follows
needs `device` and `device_wait`.

A row the user does not see. A statement that adds or changes rows may leave one that the user does not see, as the write
sentences allow; PostgreSQL refuses it all the same when the statement also reads the table, unless it runs as the role
<app>_writer, which lets that row through (pg.py, the order of the state rules, 1). So a transaction that the interface
began itself is run again when PostgreSQL has refused that, with such statements in that role, and those of a transaction
that the agent opened run in it from the start: there is no way back there but a savepoint, and what runs after one has
another transaction id than the rest, by which a rule may tell the rows of its transaction. A RETURNING whose rows the user
sees when the statement ends gives them, such as the id of a group that the app has just made the user a member of; another
is refused with a sentence that says to leave RETURNING out. `send` is the same for a connection of the caller's
(../app_builder/rule_checker.py).

Time (pg.py, Time). A statement's every read of PostgreSQL's clock reads the app's, exoapp.now(): the user's
search_path makes a bare now() that function, and the interface rewrites the rest before it sends the statement
(pg.clock_sql: CURRENT_DATE is (exoapp.now())::date), so a request run while an experiment freezes the clock sees that
moment however its SQL asks for the time. The trace and the calls keep the statement as the agent wrote it.

Time zone. The database runs every session in the state spec's zone
(pg.py). An app whose zone is per user has each transaction set to the zone of the user it acts for (exoapp.zone(),
read when the transaction starts), with SET LOCAL TIME ZONE, which the agent itself may not send.

What the agent reads back: rows as a list of dicts; a write without RETURNING as {"rows_changed": n}; BEGIN, COMMIT
and ROLLBACK as {"transaction": "open" | "committed" | "rolled back"}. A refusal or a failure raises SQLError whose
text names the rule: the access trigger's own message carries the access sentences' ids; PostgreSQL's privilege
error (42501, an INSERT of a column no sentence lets the user set, or an UPDATE of a column the app sets) is turned
into the table's write sentences and the columns they let the user set; a refused COMMIT names the state constraints
and the rows that newly break them (23514); a serialization failure (40001) says to run the whole transaction again.
The interface does not serve the agent description: the framework registers it with the user's agent
(agent_description.py).

Trace (trace.py; README.md, section trace). Given a trace context (trace.Sink.context) and a database built with
pg.emit(trace=True), the interface writes what each statement did: the statement and what it answered, the rules it met
with the rows each looked at and worked on, the row changes with who wrote them, then the transaction's end with what
ran at COMMIT and the device's answer. The counters are transaction-local settings, so a rollback takes them; the
interface reads them after every statement, and a refusal in the middle of one carries them in its DETAIL (pg.py,
Trace). Without a trace context nothing here runs and the interface does what it did before.

Needs psycopg 3 (`uv run --with 'psycopg[binary]'`); the server needs max_prepared_transactions > 0 when the app has a
runtime table.
"""
from __future__ import annotations

import contextlib
import json
import random
import re
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Callable

from . import pg
from . import trace as tracing
from .schema import StateSchema, Table
from .sqlread import statements, tokens, word
from .turns import Turns

READ_WRITE = {"select", "with", "values", "table", "insert", "update", "delete", "merge"}
ACCEPTED = ("one statement per call: a read or a write (SELECT, WITH, VALUES, TABLE, INSERT, UPDATE, DELETE), "
            "or BEGIN, COMMIT, ROLLBACK")
TRIES = 8  # how often a transaction the interface began itself runs in all (module docstring, Running again)
BESIDE = 3  # how often of these beside others that write, unless one took longer than LONG
LONG = 1.0  # seconds
AGAIN = (0.02, 1.0)  # seconds before the second try, at most; twice as long before each later one, up to this
GAVE_WAY = ("Another transaction ran at the same time, and this one gave way to it: {}. It is undone, and nothing of it was saved. "
            "Send ROLLBACK, then run the whole transaction again from its first statement.")
UNDONE = ("40001", "40P01")  # PostgreSQL undid the transaction for one that ran beside it: it may be run again
CANCELLED = "57014"  # somebody broke the statement off
WRITING = {"insert", "update", "delete", "merge", "into", "share"}  # words of a statement READ ONLY would refuse
RAN = {"SELECT", "INSERT", "UPDATE", "DELETE", "MERGE"}  # what PostgreSQL's answer to a read or a write begins with
PREPARED_AFTER = 5  # uses of a statement on one connection, after which PostgreSQL keeps its plan
COUNTED = 1000  # different statements whose uses are counted before the count begins anew
READS_BACK = {"returning", "conflict", "update"}  # words of a statement that reads a table it adds or changes rows in


class SQLError(Exception):
    """What the agent reads when a statement is refused or fails. `sqlstate` is PostgreSQL's code (None for a refusal of
    the interface's own or the device's); `at` is the index of a batch's statement that failed (None: the COMMIT);
    `unseen`, that PostgreSQL refused a new row because the user would not see it."""
    sqlstate: str | None = None
    at: int | None = None
    unseen: bool = False


@dataclass
class DeviceAnswer:
    """The device's answer to the runtime changes of a transaction: applied, or not with the reason. `did` is what the
    code says it did, when it says (the alarm it moved to 18:42:40); the debugging trace keeps it, and code that does
    not say leaves it empty."""
    applied: bool
    reason: str | None = None
    did: Any = None


# A device callback gets the transaction's runtime changes, each {"table": "<app>.<table>", "op": "insert" | "update"
# | "delete", "old": row or None, "new": row or None} with rows as stored (hidden columns too: the device is the
# app), and answers with a DeviceAnswer, a bool, or (applied, reason) or (applied, reason, did).
Device = Callable[[list[dict[str, Any]]], Any]


# ── which statements pass ─────────────────────────────────────────────────────────────────────────────────────
def _words(statement: list[tuple[str, str]]) -> list[str]:
    """The words that a statement (sqlread.statements) begins with, lower case, past the parentheses before them."""
    words: list[str] = []
    for token in statement:
        if token[0] == "word":
            words.append(word(token))
        elif words or token != ("op", "("):
            break
    return words


def classify(sql: Any) -> str:
    """"statement" (a read or a write), "begin", "commit" or "rollback"; SQLError for anything else."""
    if not isinstance(sql, str) or not sql.strip():
        raise SQLError("apis.sql.execute needs one SQL statement as a string.")
    if "\0" in sql:
        raise SQLError("the text holds a NUL character, where it would end for PostgreSQL: leave it out.")
    parts = statements(sql)
    if len(parts) != 1:
        raise SQLError(f"send {ACCEPTED}; this text holds {len(parts)} statements.")
    words = _words(parts[0])
    first = words[0] if words else ""
    if first in READ_WRITE:
        return "statement"
    tail, more = words[1:], len(parts[0]) > len(words)  # more than words: a parenthesis, a string, a number
    if first in ("begin", "start"):
        if first == "start":
            if tail[:1] != ["transaction"]:
                raise SQLError(f"send {ACCEPTED}.")
            tail = tail[1:]
        elif tail[:1] in (["work"], ["transaction"]):
            tail = tail[1:]
        if more or (tail and tail != ["isolation", "level", "serializable"]):
            raise SQLError("BEGIN takes no options here: every transaction is SERIALIZABLE.")
        return "begin"
    if first in ("commit", "end", "rollback", "abort"):
        if tail[:1] in (["work"], ["transaction"]):
            tail = tail[1:]
        if more or tail:
            raise SQLError(f"{first.upper()} takes no options here (no savepoints, no prepared transactions).")
        return "commit" if first in ("commit", "end") else "rollback"
    shown = first.upper() if first else "this text"
    raise SQLError(f"{shown} is not accepted: send {ACCEPTED}.")


def only_reads(sql: str) -> bool:
    """Whether the statement holds no word that a writing or locking one has (outside strings, quoted names and
    comments), so that it may run READ ONLY. A function it calls may write all the same."""
    return not any(token[0] == "word" and word(token) in WRITING for token in tokens(sql, bodies=False))


def _reads_back(sql: str) -> set[str]:
    """The words by which the statement reads a table that it writes, if it does."""
    words = {word(token) for token in tokens(sql, bodies=False) if token[0] == "word"}
    return words & READS_BACK if words & WRITING else set()


def _unseen(error: Exception) -> bool:
    """Whether PostgreSQL refused a new row because the user would not see it (and not a stored one, which ON CONFLICT DO
    UPDATE would change)."""
    said = (getattr(getattr(error, "diag", None), "message_primary", None) or "")
    return getattr(error, "sqlstate", None) == "42501" and said.startswith("new row violates row-level security policy for")


def _operation(sql: str) -> str | None:
    """insert, update or delete when the statement itself is one (not inside a CTE), else None."""
    parts = statements(sql)
    words = _words(parts[0]) if parts else []
    return words[0] if words and words[0] in ("insert", "update", "delete") else None


def send(conn: Any, sql: str, params: Any = None, *, writer: str | None = None, prepare: bool = False) -> Any:
    """The cursor of a user's statement, run in the transaction that is open on `conn` over the extended protocol (module
    docstring, What it accepts): psycopg sends one without parameters over the simple protocol, which runs every command in
    the text, but a prepared one and one in a pipeline go over the extended protocol. One that reads a table it writes runs as
    the role `writer`, when that is given (A row the user does not see). `prepare` keeps the plan of another for the next time.
    Nothing is prepared in a pipeline: psycopg would not notice there that this failed, as it does in an aborted transaction,
    and would expect the prepared statement from then on."""
    words = _reads_back(sql) if writer else set()
    if prepare and not words:
        return conn.execute(sql, params, prepare=True)
    before = [f"SET LOCAL ROLE {pg.ident(writer)}", "SET LOCAL exoapp.unseen = off",
              f"SET LOCAL exoapp.unread = {'off' if 'returning' in words else 'on'}"] if words else []
    with conn.pipeline():
        for setting in before:
            conn.execute(setting, prepare=False)
        cur = conn.execute(sql, params, prepare=False)
        if before:
            conn.execute("SET LOCAL ROLE NONE", prepare=False)
    return cur


def device_tables(schema: StateSchema) -> list[str]:
    """The runtime tables a device follows: each a `· device` function of the minimal code library names first
    (schema.AppCodeItem.follows). Their changes go to the device before the COMMIT (module docstring)."""
    out = {t.qualified for item in schema.app_code
           if item.side == "device" and item.follows and (t := schema.table(item.follows)) is not None}
    return sorted(out)


# ── the interface ────────────────────────────────────────────────────────────────────────────────────────────
class AgentInterface:
    """apis.sql for one app user. `conninfo` logs in as that user's role (pg.role_name(app, user_id))."""

    def __init__(self, conninfo: str, schema: StateSchema, rules: pg.Rules, *, device: Device | None = None,
                 device_wait: float | None = None, trace: tracing.Trace | None = None,
                 changed: Callable[[list[str], str | None], None] | None = None, turns: Turns | None = None):
        self.followed = set(device_tables(schema))
        if self.followed and device is None:
            raise ValueError(f"a device follows {', '.join(sorted(self.followed))} of {schema.name}: pass device= "
                             "(the callback that applies their changes) and device_wait=")
        if device is not None and device_wait is None:
            raise ValueError("device_wait (seconds) has no default: the wait limit is not decided yet "
                             "")
        import psycopg  # noqa: PLC0415 - only the interface needs a database driver

        self._psycopg = psycopg
        self.schema, self.rules = schema, rules
        self.device, self.device_wait = device, device_wait
        self.zone_per_user = schema.time_zone is not None and schema.time_zone.per_user
        self.conn = psycopg.connect(conninfo, autocommit=True, prepare_threshold=PREPARED_AFTER)
        if self.conn.info.parameter_status("standard_conforming_strings") != "on":  # as sqlread.py reads a string
            self.conn.execute("SET standard_conforming_strings = on")
        self._uses: Counter[int] = Counter()  # of each statement on this connection, by the hash of its text
        self.open = False  # inside the agent's BEGIN ... COMMIT
        self.gave_way: str | None = None  # why the agent's transaction was undone, until it knows
        self.shall_give_way: str | None = None  # why the one whose statement is running now is to be undone
        self.committing = False  # the transaction begun last may have been committed, whatever came of the connection
        self.trace = trace
        self.changed = changed
        self.turns = turns or Turns()  # one for all that write to the database from this process
        self.source: str | None = None  # what `changed` is told of who made the change
        self._tx: tracing.Txn | None = None  # the traced transaction that is open
        self._payload: dict[str, Any] | None = None  # the counters the last refusal carried
        self._unseen = False  # a transaction of the interface's runs again for a row that the user does not see
        self._role: str | None = None  # _writer's answer, once it is known; "" for none
        self.calls: list[dict[str, Any]] = []
        self.apis = SimpleNamespace(sql=SimpleNamespace(execute=self.execute, query=self.execute))

    @property
    def idle(self) -> bool:
        """Whether the connection is sound and in no transaction."""
        return self.conn.info.transaction_status == self._psycopg.pq.TransactionStatus.IDLE

    def alive(self) -> bool:
        """Whether the database answers on the connection; to be asked outside a transaction."""
        try:
            self.conn.execute("SELECT 1")
            return True
        except self._psycopg.Error:
            return False

    def close(self) -> None:
        try:
            if not self.idle:
                self.conn.execute("ROLLBACK")
        finally:
            self._trace_end("rolled_back", error={"kind": "closed", "message": "the session was closed"})
            self.conn.close()

    def __enter__(self) -> AgentInterface:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # what the agent calls
    def execute(self, sql: Any = None, params: Any = None) -> Any:
        record: dict[str, Any] = {"sql": sql, "params": params}
        self.calls.append(record)
        try:
            kind = classify(sql)
            if self.shall_give_way is not None:  # said while the statement before this one ended
                self.give_way(self.shall_give_way)
            if self.gave_way is not None and (out := self._told_of_it(kind)) is not None:
                record["result"] = out
                return out
            if kind == "begin":
                out = self._begin()
            elif kind == "commit":
                out = self._end_commit()
            elif kind == "rollback":
                out = self._rollback()
            elif self.open:
                out = self._run(sql, params)
            else:
                out = self._alone(lambda: self._run(sql, params), read_only=only_reads(sql))
        except SQLError as e:
            if self.shall_give_way is not None and e.sqlstate == CANCELLED:
                e = SQLError(GAVE_WAY.format(self.shall_give_way))
                self.give_way(self.shall_give_way)
                self.gave_way = None if kind == "commit" else self.gave_way
            record["error"] = str(e)
            if self.trace is not None and not getattr(e, "traced", False):
                self.trace.sink.write({"kind": "statement", "txn": self._tx.id if self._tx else None,
                                       "user": self.trace.user, "session": self.trace.session, "sql": sql,
                                       "params": params, "ok": False,
                                       "error": {"kind": "interface", "message": str(e)}})
            raise e from None
        record["result"] = out if isinstance(out, dict) else {"rows": len(out)}
        return out

    def give_way(self, why: str) -> None:
        """Undo the transaction that the agent has open (module docstring, Giving way). Only while no statement of it runs: for
        one that does, set shall_give_way and have PostgreSQL cancel it."""
        self.shall_give_way = None
        if self.open:
            self.conn.execute("ROLLBACK")
            self.open = False
            self.gave_way = why
            self._trace_end("rolled_back", error={"kind": "gave_way", "message": why})

    def _told_of_it(self, kind: str) -> dict[str, str] | None:
        """The answer to the first statements after the transaction gave way; None when the statement is to run."""
        why = self.gave_way
        if kind != "statement":
            self.gave_way = None
        if kind == "begin":
            return None
        if kind == "rollback":
            return {"transaction": "rolled back"}
        raise SQLError(GAVE_WAY.format(why))

    def batch(self, statements: list[tuple[Any, Any]], *, rollback: bool = False) -> list[Any]:
        """The result of each (sql, params) of `statements`, run in one transaction (module docstring, A batch)."""
        record: dict[str, Any] = {"sql": [sql for sql, _ in statements], "params": [params for _, params in statements]}
        self.calls.append(record)

        def run() -> list[Any]:
            out = []
            for at, (sql, params) in enumerate(statements):
                try:
                    out.append(self._run(sql, params))
                except SQLError as e:
                    e.at = at
                    raise
            return out

        try:
            if self.open:
                raise SQLError("a transaction is already open: COMMIT or ROLLBACK it first.")
            for at, (sql, _) in enumerate(statements):
                try:
                    if classify(sql) != "statement":
                        raise SQLError("a batch is one transaction of its own: leave out BEGIN, COMMIT and ROLLBACK.")
                except SQLError as e:
                    e.at = at
                    raise
            if not statements:
                return []
            out = self._alone(run, read_only=all(only_reads(sql) for sql, _ in statements), undo=rollback)
        except SQLError as e:
            record["error"] = str(e)
            raise
        record["result"] = [r if isinstance(r, dict) else {"rows": len(r)} for r in out]
        return out

    # the parts
    def _alone(self, run: Callable[[], Any], *, read_only: bool = False, undo: bool = False) -> Any:
        """What `run` returns, run in a transaction of its own that commits, or is undone when `undo`; run again when
        PostgreSQL undid it for one that ran beside it (module docstring, Running again), when it writes though it was to
        be read_only (Reads), and when it leaves a row that the user does not see."""
        if read_only:
            try:
                return self._in_its_own(run, True, undo)
            except SQLError as e:
                if e.sqlstate != "25006":  # read_only_sql_transaction
                    raise
        try:
            return self._in_its_own(run, False, undo)
        except SQLError as e:
            if not e.unseen or not self._writer():
                raise
            self._unseen = True
        try:
            return self._in_its_own(run, False, undo)
        finally:
            self._unseen = False

    def _writer(self) -> str | None:
        """The role that lets a row through which the user does not see; None in an app state built before it."""
        if self._role is None:
            name = pg.writer_name(self.schema.name)
            self._role = name if self.conn.execute("SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_roles r WHERE r.rolname = %s AND "
                                                   "pg_catalog.pg_has_role(r.oid, 'SET'))", (name,)).fetchone()[0] else ""
        return self._role or None

    def _in_its_own(self, run: Callable[[], Any], read_only: bool, undo: bool) -> Any:
        alone = False
        for attempt in range(1, TRIES + 1):
            began = time.monotonic()
            try:
                with contextlib.nullcontext() if read_only else self.turns.alone() if alone else self.turns.beside():
                    return self._once(run, read_only, undo)
            except SQLError as e:
                if e.sqlstate not in UNDONE or attempt == TRIES:
                    raise
            alone = alone or attempt == BESIDE or time.monotonic() - began > LONG
            first, most = AGAIN
            time.sleep(random.uniform(0.3, 1) * min(most, first * 2 ** attempt))  # apart from the one it collided with, which may retry too

    def _once(self, run: Callable[[], Any], read_only: bool, undo: bool) -> Any:
        self._start(read_only)
        try:
            out = run()
        except SQLError:
            try:
                self.conn.execute("ROLLBACK")
            finally:
                self._trace_end("rolled_back", error=self._failure)
            raise
        if undo:
            self.conn.execute("ROLLBACK")
            self._trace_end("rolled_back")
        else:
            self._commit(read_only)
        return out

    def _start(self, read_only: bool = False) -> None:
        """A SERIALIZABLE transaction, or one that only reads (module docstring, Reads), in the zone of the user it acts for
        when the app's zone is per user."""
        self.committing = False
        self.conn.execute("BEGIN ISOLATION LEVEL " + ("REPEATABLE READ READ ONLY" if read_only else "SERIALIZABLE"))
        if self.zone_per_user:
            zone = self.conn.execute("SELECT exoapp.zone()").fetchone()[0]
            self.conn.execute(f"SET LOCAL TIME ZONE {pg.literal(zone)}")
        if self.trace is not None:
            self._tx = self.trace.begin()
            self._failure = None

    def _begin(self) -> dict[str, str]:
        if self.open:
            raise SQLError("a transaction is already open: COMMIT or ROLLBACK it first.")
        self._start()
        self.open = True
        return {"transaction": "open"}

    def _rollback(self) -> dict[str, str]:
        if self.open:
            self.conn.execute("ROLLBACK")
            self.open = False
            self._trace_end("rolled_back", error=self._failure)
        return {"transaction": "rolled back"}

    def _end_commit(self) -> dict[str, str]:
        if not self.open:
            return {"transaction": "none open: a statement sent without BEGIN commits on its own"}
        self.open = False
        return self._commit()

    def _run(self, sql: str, params: Any) -> Any:
        started = time.monotonic()
        sent = pg.clock_sql(sql, bodies=False)  # the app's clock (pg.py, Time): CURRENT_DATE reads exoapp.now() as now() does
        try:
            cur = send(self.conn, sent, params, writer=self._writer() if self.open or self._unseen else None,
                       prepare=self._often(sent))
            if (ran := (cur.statusmessage or "nothing").split()[0]) not in RAN:
                raise self._stray(ran)
            if cur.description is None:
                out: Any = {"rows_changed": cur.rowcount}
            else:
                names = [d.name for d in cur.description]
                out = [dict(zip(names, row, strict=True)) for row in cur.fetchall()]
        except (self._psycopg.Error, UnicodeError) as e:  # UnicodeError: half a surrogate pair, which no encoding has
            text = self.message(e, sql)
            if self.open:
                text += "\nThe transaction is aborted: send ROLLBACK, then start again."
            error = SQLError(text)
            error.sqlstate, error.unseen = getattr(e, "sqlstate", None), _unseen(e)
            if self._tx is not None:
                failure = self._error(e, text)
                self._failure = self._failure or failure  # the first failure is the transaction's
                self.trace.statement(self._tx, sql=sql, params=params, ms=round(1000 * (time.monotonic() - started)),
                                     error=failure, payload=self._payload)
                error.traced = True
            raise error from None
        if self._tx is not None:
            self.trace.statement(self._tx, sql=sql, params=params, ms=round(1000 * (time.monotonic() - started)),
                                 result=out, payload=self._counters())
        return out

    def _often(self, sql: str) -> bool:
        """Whether the statement has been used so often on this connection that its plan is worth keeping."""
        if len(self._uses) > COUNTED:
            self._uses.clear()
        self._uses[hash(sql)] += 1
        return self._uses[hash(sql)] > PREPARED_AFTER

    def _stray(self, ran: str) -> SQLError:
        """The refusal of a text that was more than a read or a write to PostgreSQL, which classify has to keep from it."""
        if self.open:
            self._rollback()
        return SQLError(f"PostgreSQL ran {ran}, which is not accepted, and the transaction was rolled back: send {ACCEPTED}.")

    # the trace
    _failure: dict[str, Any] | None = None

    def _counters(self) -> dict[str, Any]:
        """The counts and row changes the open transaction has logged so far (pg.py, Trace)."""
        counts, changes = self.conn.execute(
            "SELECT current_setting('exoapp.trc', true), current_setting('exoapp.trw', true)").fetchone()
        return {"counts": json.loads(counts) if counts else {}, "changes": json.loads(changes) if changes else []}

    def _error(self, e: Exception, shown: str) -> dict[str, Any]:
        diag = getattr(e, "diag", None)
        detail, _ = tracing.split_marker(diag.message_detail if diag else None)
        out = tracing.describe_error(getattr(e, "sqlstate", None) or "", (diag.message_primary if diag else None)
                                     or str(e).strip(), detail, diag.constraint_name if diag else None)
        out["shown"] = shown
        return out

    def _trace_end(self, outcome: str, **kw: Any) -> None:
        if self._tx is not None:
            tx, self._tx = self._tx, None
            self.trace.end(tx, outcome, **kw)

    def _commit(self, read_only: bool = False) -> dict[str, str]:
        """Commit the open transaction: through the device when it changed a runtime table (module docstring). A READ
        ONLY one has nothing to check, to send or to tell."""
        status = self.conn.info.transaction_status
        if status == self._psycopg.pq.TransactionStatus.INERROR:
            self.conn.execute("ROLLBACK")
            self._trace_end("rolled_back", error=self._failure)
            raise SQLError("The transaction was rolled back: a statement in it failed, so nothing was committed.")
        try:  # the triggers run at COMMIT, then the state constraints, before the device is asked (module docstring)
            if not read_only:
                self.conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
        except self._psycopg.Error as e:
            self.conn.execute("ROLLBACK")
            text = self.message(e) + "\nThe transaction was rolled back" \
                + ("; the device was not asked." if self.followed else ".")
            self._trace_end("refused_at_commit", error=self._error(e, text), payload=self._payload)
            raise self._traced(SQLError(text), e) from None
        commit_payload = self._counters() if self._tx is not None else None
        changes = [] if read_only else self._runtime_changes()
        queues, written = ([], []) if read_only else self._noted()
        self.committing = not read_only
        if not changes:
            try:
                self.conn.execute("COMMIT")
            except self._psycopg.Error as e:
                if self.conn.closed:  # lost on the way: whether it committed is not known, so nothing says it did not
                    raise
                text = self.message(e) + "\nThe transaction was rolled back."
                self._trace_end("refused_at_commit", error=self._error(e, text), payload=commit_payload)
                raise self._traced(SQLError(text), e) from None
            self._tell(written)
            self._wake(queues)
            self._trace_end("committed", payload=commit_payload, queued=queues)
            return {"transaction": "committed"}
        gid = f"exoapp_{uuid.uuid4().hex}"
        try:
            self.conn.execute(f"PREPARE TRANSACTION {pg.literal(gid)}")
        except self._psycopg.Error as e:
            text = self.message(e) + "\nThe transaction was rolled back; the device was not asked."
            self._trace_end("refused_at_commit", error=self._error(e, text), payload=commit_payload)
            raise self._traced(SQLError(text), e) from None
        asked = time.monotonic()
        answer = self._ask_device(changes)
        device = None
        if self._tx is not None:
            device = {"sent": self.trace.scrub(changes), "applied": answer.applied, "reason": answer.reason,
                      "did": answer.did, "ms": round(1000 * (time.monotonic() - asked)),
                      "result": "applied" if answer.applied else self._device_result(answer)}
        if answer.applied:
            self.conn.execute(f"COMMIT PREPARED {pg.literal(gid)}")
            self._tell(written)
            self._wake(queues)
            self._trace_end("committed", payload=commit_payload, device=device, queued=queues)
            return {"transaction": "committed", "device": "applied"}
        self.conn.execute(f"ROLLBACK PREPARED {pg.literal(gid)}")
        self._trace_end("device_rejected", payload=commit_payload, device=device,
                        error={"kind": "device", "message": answer.reason or "no reason given"})
        raise self._traced(SQLError(
            f"The device did not apply the change to {', '.join(sorted({c['table'] for c in changes}))}: "
            f"{answer.reason or 'no reason given'}. The whole transaction was rolled back."))

    @staticmethod
    def _traced(error: SQLError, cause: Exception | None = None) -> SQLError:
        error.traced = True  # the trace has its own record of it (execute)
        error.sqlstate = getattr(cause, "sqlstate", None)
        return error

    @staticmethod
    def _device_result(answer: DeviceAnswer) -> str:
        reason = answer.reason or ""
        if reason.startswith("the device did not answer"):
            return "no_answer"
        if reason.startswith("the device failed"):
            return "failed"
        return "refused"

    def _noted(self) -> tuple[list[str], list[str]]:
        """The queue tables the open transaction wrote (pg.py, Queue tables: exoapp.q), and every table it wrote (pg.py,
        Written tables: exoapp.w)."""
        queues, written = self.conn.execute(
            "SELECT current_setting('exoapp.q', true), current_setting('exoapp.w', true)").fetchone()
        return [t for t in (queues or "").split(",") if t], [t for t in (written or "").split(",") if t]

    def _tell(self, written: list[str]) -> None:
        """After the commit: the tables it wrote, to whoever listens (module docstring, What changed)."""
        if written and self.changed is not None:
            self.changed(written, self.source)

    def _wake(self, queues: list[str]) -> None:
        """After the commit: tell the server worker (server_worker.py) which queue tables have committed rows. NOTIFY
        cannot run inside the transaction, which PREPARE TRANSACTION would then refuse; and it is the statement, for
        the user may not call the function (pg._own_functions)."""
        for table in queues:
            self.conn.execute(f"NOTIFY {pg.ident(pg.queue_channel(self.schema.name))}, {pg.literal(table)}")

    def _runtime_changes(self) -> list[dict[str, Any]]:
        """The transaction's changes to the tables a device follows (exoapp.rt holds every runtime table's)."""
        raw = self.conn.execute("SELECT current_setting('exoapp.rt', true)").fetchone()[0]
        changes = json.loads(raw) if raw else []
        for c in changes:
            c["table"] = f"{self.schema.name}.{c['table']}"
        return [c for c in changes if c["table"] in self.followed]

    def _ask_device(self, changes: list[dict[str, Any]]) -> DeviceAnswer:
        if self.device is None:
            return DeviceAnswer(False, "no device follows this app's runtime tables")
        # a thread of its own per call, a daemon: a device that never answers holds neither the next call nor exit
        got: dict[str, Any] = {}
        done = threading.Event()
        device = self.device

        def ask() -> None:
            try:
                got["answer"] = device(changes)
            except Exception as e:  # noqa: BLE001 - a failing device is a device that did not apply the change
                got["error"] = e
            finally:
                done.set()

        threading.Thread(target=ask, name="exoapp-device", daemon=True).start()
        if not done.wait(self.device_wait):
            return DeviceAnswer(False, f"the device did not answer within {self.device_wait:g} s")
        if "error" in got:
            return DeviceAnswer(False, f"the device failed: {got['error']}")
        answer = got.get("answer")
        if isinstance(answer, DeviceAnswer):
            return answer
        if isinstance(answer, tuple):
            return DeviceAnswer(bool(answer[0]), answer[1] if len(answer) > 1 else None,
                                answer[2] if len(answer) > 2 else None)
        return DeviceAnswer(bool(answer), None if answer else "the device refused")

    # what the agent reads when PostgreSQL refuses
    def message(self, error: Exception, sql: str | None = None) -> str:
        diag = getattr(error, "diag", None)
        state = getattr(error, "sqlstate", None) or ""
        primary = (diag.message_primary if diag else None) or str(error).strip()
        detail, self._payload = tracing.split_marker(diag.message_detail if diag else None)
        hint = diag.message_hint if diag else None
        if state == "42501":
            text = self._privilege(primary, sql)
        elif state == "23514":
            text = f"refused at COMMIT by the state constraints: {primary}"
        elif state == "40001":
            text = (f"{primary}\nAnother transaction ran at the same time; run the whole transaction again from "
                    "its first statement.")
        else:
            text = f"SQL error ({state}): {primary}" if state else f"SQL error: {primary}"
        for extra in (detail, hint):
            if extra:
                text += f"\n{extra}"
        return text

    def _privilege(self, primary: str, sql: str | None) -> str:
        """A refusal with SQLSTATE 42501: the access trigger's (it names the sentences) as it is; PostgreSQL's own
        privilege error turned into the table's write sentences and the columns they let the user set."""
        if re.match(r"^(no access sentence|[\w]+\.A\d+(, [\w]+\.A\d+)*: )", primary):
            return f"refused: {primary}"
        if m := re.match(r'new row violates row-level security policy( \(USING expression\))? for table "([^"]+)"', primary):
            return "refused: " + self._unseen_message(m.group(2), stored=m.group(1) is not None)
        m = re.search(r'permission denied for (?:table|view|relation) "?([\w]+)"?', primary)
        t = self.schema.table(m.group(1)) if m else None
        if t is None:
            return f"permission denied: {primary}"
        return "refused: " + self._columns_message(t, _operation(sql or ""))

    def _unseen_message(self, name: str, stored: bool) -> str:
        """What PostgreSQL's refusal of a row that the user does not see means: a stored one that ON CONFLICT DO UPDATE
        would change, or a new one in a table whose primary key the user does not see (pg.py, _read_back)."""
        t = self.schema.table(name)
        where = t.qualified if t is not None else name
        who = f"{t.access_read.id}: " if t is not None and t.access_read is not None else ""
        if stored:
            return (f"{who}a row of {where} that the user does not see already has the new row's key, and ON CONFLICT DO UPDATE "
                    "would change it. Give the new row another key.")
        return (f"{who}the statement leaves a row of {where} that the user does not see and reads that table as well, which "
                "PostgreSQL refuses. Add the row without RETURNING and ON CONFLICT; an UPDATE has to leave a row that the user "
                "sees.")

    def _columns_message(self, t: Table, op: str | None) -> str:
        by_app = [c.name for c in t.columns if not c.by_user]
        app_note = f"; the app sets {', '.join(by_app)}" if by_app else ""
        writes = t.access_writes
        if op in ("insert", "update"):
            ids = [s.id for s in writes if (w := self.rules.write.get(s.id)) and op in w.ops]
            verb = "add rows" if op == "insert" else "change rows"
            if not ids:
                listed = " ".join(f"{s.id}: {s.text.clean}" for s in writes) or "it has no write sentence"
                return f"no access sentence of {t.qualified} lets the user {verb} ({listed})"
            cols = pg._settable(t, self.rules, op)
            sets = "set" if op == "insert" else "change"
            return (f"{', '.join(ids)}: when the user {verb.split()[0]}s rows of {t.qualified}, the user may {sets} "
                    f"only {', '.join(cols) or 'no column'}{app_note}")
        listed = " ".join(f"{s.id}: {s.text.clean}" for s in writes) or "it has no write sentence"
        return f"the user may not write that in {t.qualified} ({listed}){app_note}"
