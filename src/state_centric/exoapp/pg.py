"""The PostgreSQL app state (app builder step 3, parts 3a and 3b; ../app_builder/README.md): from a state schema
(schema.py) and its translated rules (the compiled artifact, format exoapp-compiled/2; README.md, section
"translated rules"), the SQL that builds the full app tables, row-level security for the rows each user sees, the
agent table views over the full tables, the access checks that refuse a user's write with the access sentence's id,
the app's triggers, and the commit-time check of the state constraints.

    emit(schema, rules, base=, create=, owner=)  one SQL script, run once by a superuser in the app's database (a later
                                                  version of the app is put over it by upgrade.py)
    user_sql(app, user_id)                        the login role of one app user and its row in exoapp_sys.users
    database_settings_sql(schema)                 what every session of the app's database runs with; a copy needs it too
    clock_sql(sql)                                SQL with every read of PostgreSQL's clock reading exoapp.now()
    clock_report(conn, app, base)                 what in a built database still reads PostgreSQL's clock
    check(schema, rules)                          what in the rules does not fit the schema (emit refuses on any)
    load_rules(path_or_dict)                      the translated rules, read
    queue_channel(app)                            the NOTIFY channel of the app's queue tables (server_worker.py)

Who runs what. Every app user logs in as a role of their own, a member of <app>_user; exoapp.me() maps the login
(session_user) to the app's user id, so a statement cannot speak for another user: SET ROLE to another user's role
is refused and no setting names the user. The agent's tables are views in schema <app> over the full tables in the
base schema, declared security_invoker: reads and writes through them run with the user's privileges, so row-level
security on the full tables decides which rows exist for that user and column privileges decide which columns the
user may read or set. The user has no USAGE on the base schema, so the full tables are reachable only through the
views. The app's own writes (trigger bodies, minimal code library) run as the full tables' owner: row-level
security does not apply to the owner, and the access trigger does not fire for the owner.

What an access condition reads. Every access condition, a table's A1 condition and the conditions of its write
sentences (A2 on) alike, decides from the app's true state: its subqueries see every row of the tables they read,
whether or not the user sees those rows. Nothing narrows them to the user's rows; a condition about the user's rows
says so (… = me()). The script names those tables as the full views, exoapp_full.<table>: one view per table, owned by
the full tables' owner and not security_invoker, so row-level security does not filter them, with the agent's columns
(no hidden column). The users have no USAGE on exoapp_full, so no statement of theirs can name one (a name, a
regclass, table_to_xml and query_to_xml all look the schema up first).
 - An A1 condition is a row-level security policy, whose names were resolved when it was made. PostgreSQL checks a
   policy's subquery with the privileges of the user whose statement runs, so the users hold SELECT on the full views.
   Read through the agent's views instead, a condition that reads its own table, or a table whose condition reads
   back (Firefly III's role_user.A1), makes PostgreSQL expand one policy inside the other without end and refuse
   every statement on those tables (SQLSTATE 42P17).
 - The write conditions run in the access trigger, whose names are resolved when it runs, so its function is
   SECURITY DEFINER, owned by the full tables' owner, with exoapp_full on its search_path. The trigger's WHEN clause
   reads current_user before the function takes the owner's identity and lets only a user's write reach it. me()
   reads session_user, so inside the function it is still the user whose statement runs. Read as the user, a
   condition about other users' rows (a currency another user's subscription uses) would see none of them and let
   the write through.

What reading costs. A policy's condition is looked at for every row a statement touches, so the script writes it for
PostgreSQL's planner without changing which rows it lets through (_policies):
 - me() and now() are read once for the statement: called as they are, each costs some 4 microseconds for every row;
 - the planner takes a condition that reads other tables to hide half of a table's rows, and half again for each table
   joined to it, and then walks through whole libraries row by row; it is told that such a condition lets most rows
   through, which is so in the tables users keep (_weighed);
 - the columns by which a condition looks up rows of another table, or its own by me(), have an index (Indexes, below);
 - the agent's views are not security_barrier views, which PostgreSQL would read whole before joining them. They hide
   columns, not rows, so no condition of theirs could be asked too late, and for the policies under them PostgreSQL
   itself keeps the user's own conditions from seeing a row that the policy has not let through.
Every database of the framework also runs with the settings that database_settings_sql explains.

Indexes. The policies, the access conditions, the trigger bodies and the queries of the state constraints find rows of the
full tables by what they compare for equality (sqlread.lookups), on every row a user reads or writes and at every commit.
Without an index each of these reads a whole table, and a constraint such as "no two items share a key" reads the table
once for every row of it. The script makes the indexes they lack, exoapp_ix_<table>_<columns> (exoapp_sys.install_indexes):
one for each set of columns that some rule compares together, unless a key or an index that is there finds the rows as well,
or one made for a larger set, whose columns are put in the order that serves the smaller ones too. A text column gets a hash
index of its own, which takes a text of any length, where a B-tree refuses to store a row whose text is longer than some
2,700 bytes; only the texts that name things (a key, a user, and what is compared with them) go into a B-tree. The checks at
COMMIT follow the constraints' comparisons the other way round as well, from a changed row to those that are compared with it
(narrow.py), which takes an index on the other side of the comparison.

A user's statement meets the state rules in the order of ../state_schema/README.md, section "쓰기가 지나는 차례":
 1. access, per statement. Row-level security hides the rows the user may not see (A1): they are absent from reads
    and writes. Column privileges refuse an INSERT of a column no write sentence lets the user set, and an UPDATE of
    a column the app sets (set by app). The access trigger (a0_access, the first BEFORE ROW trigger of the table)
    refuses a write to a visible row that no write sentence (A2 on) allows, naming the sentences' ids, so a refused
    write is never silently a write of 0 rows; an UPDATE that changes a user-set column the allowing sentence does
    not let the user set is refused by it too, naming the column (the user holds UPDATE on every user-set column,
    so PostgreSQL's own privilege check, which names no sentence, does not refuse it first). INSERT keeps the
    privilege check: in a port a column default fills NEW before any trigger, so a trigger cannot tell a value the
    user gave from one the default gave.
    The write sentences decide about a write, and A1 only about what is read: the row that a write leaves may be one that
    the user does not see. PostgreSQL has a check of its own there. When the statement reads the table as well (RETURNING,
    ON CONFLICT with its columns, the WHERE of an UPDATE), it holds A1 against the new row before it stores it, so before
    the app's triggers have made the user a member of the group just added, and refuses the statement. The agent interface
    runs such a statement as the role <app>_writer (agent_interface.py), for which one policy more holds, a0_unseen: it
    lets through a row that is not stored yet, which is what that check looks at, and no row that is. What RETURNING gives
    is read by the user all the same: when a row passed by that policy, a trigger at the end of the statement (z1_returned,
    z2_returned) refuses it unless the user sees all its rows then. This takes a primary key that the user sees
    (_read_back).
    A table's declarations (schema.Table.owner, .delete) act here too: **Owner** is a BEFORE INSERT trigger
    (a00_owner, before a0_access) that sets the column to me() on a user's insert; **Delete** is an INSTEAD OF
    DELETE trigger on the agent's view (d0_delete) that applies the table's delete sentences to the full row, then
    keeps the row and sets the column to the transaction's time, and counts the row in the DELETE (_soft_delete).
 2. triggers, within the statement: the app's BEFORE and AFTER row triggers (t_*), run as the owner.
 3. at COMMIT, the triggers run once per changed unit (`At COMMIT, …`): an AFTER ROW trigger on each table a unit
    comes from (u_*) queues the row's unit in exoapp.cu, and the deferred check below first runs each queued unit's
    body once (k_*, exoapp_sys.unit_drain), so the constraints see what the bodies wrote (_commit_part).
 4. state constraints, at COMMIT (or PREPARE TRANSACTION). Each constraint is a view in exoapp_sys returning the
    identities of the rows that break it. A statement-level trigger (c0_capture) on every table a constraint reads
    records, before the transaction's first write to any of them, the rows that already break it (V0); a deferred
    constraint trigger (c9_check) computes the rows breaking it at COMMIT (V1) and refuses the commit when V1 \\ V0 is
    not empty. The tables a constraint reads are taken from PostgreSQL's own dependency record of its view
    (pg_depend), plus any the rules declare for reads hidden inside functions, so a write to any of them selects the
    check: reclassifying an exercise selects the constraint on its ticked sets. A commit need not read whole tables for
    this: V0 is empty, unread, for a constraint that no row was known to break, and of V1 only the rows are looked for that
    the transaction's changes can have made break it (narrow.py).

The transaction's bookkeeping (which constraints it selected, their V0, how many statements it ran, its runtime
changes) lives in transaction-local settings (set_config(..., true), names exoapp.*), not in tables: PREPARE
TRANSACTION refuses a transaction that used a temporary table, and rows in a shared table keyed by transaction would
be read by every transaction, so under SERIALIZABLE two unrelated concurrent transactions would conflict on them.
The users may not call set_config (EXECUTE is revoked from PUBLIC and granted to the owner), and the agent interface
refuses SET (agent_interface.py), so a user cannot rewrite the bookkeeping. Someone who connects as a user's login past the
agent interface can: the logins' password is the app server's alone. Even then no text of a setting is run as SQL
(unit_drain). Of PostgreSQL's other functions with an effect the users keep only the USEFUL ones (_own_functions).

Runtime changes. Every write to a runtime table (`· runtime`) is noted, as JSON with the old and new row, in the
transaction-local settings exoapp.rt_0, exoapp.rt_1 ... by an AFTER ROW trigger (r0_runtime), whoever wrote it; exoapp.rt is
the number of the last of them. A setting is written anew as a whole with each row that is added to it, so none grows beyond
RUNTIME_PIECE. The agent interface reads them before committing (RUNTIME_CHANGES), so the device that follows those rows can
apply them first (agent_interface.py).

Queue tables. A `· server` function of the minimal code library follows a stored queue table (schema.AppCodeItem
follows). A statement trigger (q0_queue) on each queue table appends the table's name to the transaction-local setting
exoapp.q after an insert or update. The agent interface reads it before committing and, once the COMMIT (or COMMIT
PREPARED) succeeds, sends NOTIFY on the app's channel (queue_channel) for each table, which wakes the server worker
(server_worker.py). The trigger cannot send NOTIFY itself: PostgreSQL refuses PREPARE TRANSACTION in a transaction that
ran NOTIFY, and the agent interface prepares every transaction that changed a runtime table, as the request of the paper's Section 5 does
when it extends a rest and queues a message together. exoapp_sys.queue_claims holds the worker's leases. A row that is
deleted, or gets another key, takes its lease along (q1_gone, q2_gone, q3_gone): a new row may get the key of a deleted one,
and the outcome of what the worker did for the old row is not the new row's.

Written tables. A row trigger (w0_change) on every table appends the table's name as the agent writes it
(<app>.<table>) to the transaction-local setting exoapp.w, once per transaction, whoever wrote the row: a statement, a
trigger, a foreign key's cascade. The agent interface and the server worker read it before they commit and tell what
changed after (server.py, /changes). It is a row trigger because a statement trigger also fires for a statement that
reached no row, as many of the app's triggers' statements do, and that is no change.

Isolation. The commit-time check reads a snapshot, so two concurrent transactions can each pass while together
breaking a constraint (write skew: each adds a rest for one user while the other is uncommitted). SERIALIZABLE
isolation makes PostgreSQL abort one of them. A transaction that writes a table a constraint reads therefore runs
SERIALIZABLE: every user role defaults to it, and the check refuses to commit otherwise. One that only reads need not
(agent_interface.py, Reads).

Time. The app's clock is exoapp.now(): the transaction's start time, or the time in exoapp_sys.clock when an
experiment freezes the clock. Every read of PostgreSQL's own clock in what the app state runs reads it instead
(clock_sql): now() and its kin (transaction_timestamp, statement_timestamp, clock_timestamp, timeofday), the SQL value
keywords (CURRENT_DATE, CURRENT_TIME, CURRENT_TIMESTAMP, LOCALTIME, LOCALTIMESTAMP), and the inputs 'now', 'today',
'tomorrow' and 'yesterday' of a date or time type, each as exoapp.now() in the type the read has. A search_path that
puts exoapp before pg_catalog (the users' and the generated functions') is not enough on its own: it decides only a
bare now() parsed while it is set, a keyword is no function at all, and an expression stored earlier keeps the
function it was bound to (a port's column default, made with the app's table, is pg_catalog.now()). So the translated
rules' SQL is rewritten as the script embeds it (to_base, the WHEN clauses, the library's SQL functions); in a port
the app's own column defaults and checks are set again in their rewritten form, and an app function whose body calls
now() gets exoapp first on its search_path (_app_clock); the agent interface and the server worker rewrite the SQL
they send. clock_report lists what in a built database still reads PostgreSQL's clock (deploy.py refuses a
deployment with any). Three things keep the real clock on purpose: exoapp.now() itself, when no moment is frozen; the
server worker's leases (server_worker.py), which run out in real seconds; and a new app's uuid key (UUID_V7), whose
first six bytes only order the ids. Every session of the database runs in the state spec's **Time zone**
(database_zone_sql); exoapp.zone() is the zone of the user whose statement runs, which the agent interface sets per
transaction when the zone is per user.

The script marks each access sentence's block inside its access trigger, each trigger part and each library function
with a `-- <rule id>` line, so an error while building or running one maps back to its rule.

Trace (emit(trace=True); off by default, and with it off the script is the one it was before the trace existed).
The debugging process reads what a request did (../debugging/README.md, section trace; README.md, section trace).
The same transaction-local settings that hold the bookkeeping hold the trace, which the agent interface reads after
every statement and writes out (trace.py): exoapp.trc, per rule, how many rows it looked at and how many it worked on
(a trigger's WHEN is counted by a twin trigger without it, so a body that did not run is still "looked at N, worked
on 0"); exoapp.trw, every row change with its old and new row (hidden columns left out) and who wrote it; exoapp.trk,
exoapp.trs and exoapp.trb, which trigger runs at each trigger depth, the row as the BEFORE triggers found it, and the
columns they changed. A refusal that rolls the transaction back carries the same counts and changes in its DETAIL
after a line `exoapp-trace: `, because the settings go with the rollback.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import narrow
from .schema import RESTORED, Column, StateSchema, Table, app_table
from .sqlread import FULL, NOT_ALIAS, RESERVED, lookups, tokens
from .sqlread import word as _word
from .timeforms import EPOCH_FORMS

FORMAT = "exoapp-compiled/2"
OPS = ("insert", "update", "delete")
TIMINGS = ("before", "after", "commit")
ME_TYPES = ("text", "integer", "bigint", "uuid")
MAX_UNITS = 10000  # commit-time trigger runs in one COMMIT before it is refused (a body that keeps making new units)
RUNTIME_PIECE = 16_000  # bytes of one setting with runtime changes, after which the next one begins
RUNTIME_CHANGES = ("SELECT '[' || coalesce(string_agg(current_setting('exoapp.rt_' || k, true), ',' ORDER BY k), '') || ']' "
                   "FROM generate_series(0, nullif(current_setting('exoapp.rt', true), '')::integer) k")
INDEX_PREFIX = "exoapp_ix_"  # how the names of the indexes begin that the framework makes in the base schemas
_PLAIN = re.compile(r"^[a-z_][a-z0-9_]*$")


class RulesError(Exception):
    """Translated rules that do not fit their state schema: every problem found."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__(f"{len(problems)} problem(s) in the translated rules\n" + "\n".join(problems))


# ── the translated rules (format exoapp-compiled/2) ────────────────────────────────────────────────────────────
@dataclass
class ReadRule:
    """An A1 sentence: which rows the user sees (an SQL condition on the row's columns) and the hidden columns."""
    id: str
    visible: str
    hidden: list[str] = field(default_factory=list)


@dataclass
class WriteOp:
    """One operation a write sentence allows: the rows (a condition on NEW for insert, on OLD for update and
    delete), the columns the user may set (None: every column the user sets), and a condition the write must meet
    (on NEW for insert, on OLD and NEW for update)."""
    rows: str
    columns: list[str] | None = None
    check: str | None = None


@dataclass
class WriteRule:
    id: str
    ops: dict[str, WriteOp]


@dataclass
class Unit:
    """Where a commit-time trigger part's units come from: a row change of `table` (<app>.<table>) of one of
    `events` (an update only of the columns `of`, when given; only when `when` holds, a condition on OLD and NEW),
    whose unit is the value of `key`, SQL over OLD and NEW (NULL: no unit)."""
    table: str
    events: list[str]
    key: str
    of: list[str] = field(default_factory=list)
    when: str | None = None


@dataclass
class TriggerPart:
    """One PostgreSQL trigger of an app trigger sentence: BEFORE row parts may change NEW (or skip the write with
    RETURN NULL), AFTER row parts write other rows, and a COMMIT part runs its body once for each unit its `units`
    queued in the transaction, before the state constraints are checked (the unit's key is the body's variable
    `unit`, text)."""
    timing: str
    events: list[str]
    of: list[str]
    when: str | None
    body: str
    units: list[Unit] = field(default_factory=list)


@dataclass
class TriggerRule:
    id: str
    parts: list[TriggerPart]


@dataclass
class ConstraintRule:
    """A state constraint: a query returning one column, ident, with one value per row that breaks it, and the tables
    it reads through functions (the tables its query names come from pg_depend). tables_read is every table the
    check is put on, as <app>.<table>, which step 2 records from the database it built (pg_depend plus reads); None
    in translated rules step 2 has not run on since it began to record it."""
    id: str
    violations: str
    reads: list[str] = field(default_factory=list)
    tables_read: list[str] | None = None


@dataclass
class Rules:
    me_type: str
    schema_sha256: str | None
    read: dict[str, ReadRule]
    write: dict[str, WriteRule]
    triggers: dict[str, TriggerRule]
    constraints: dict[str, ConstraintRule]
    functions: dict[str, str]

    def kind_of(self, rid: str) -> str | None:
        for kind, d in (("read", self.read), ("write", self.write), ("trigger", self.triggers),
                        ("constraint", self.constraints)):
            if rid in d:
                return kind
        return None


def load_rules(source: Path | str | dict[str, Any]) -> Rules:
    """The translated rules from a compiled artifact (a path or its parsed JSON). Keys step 2 adds to an entry (its
    sentence's sha256, its examples and their results) are kept in the file and ignored here, but a constraint's
    tables_read, which the state documentation reads."""
    data = source if isinstance(source, dict) else json.loads(Path(source).read_text(encoding="utf-8"))
    problems: list[str] = []
    if data.get("format") != FORMAT:
        problems.append(f"the format is {FORMAT!r}, not {data.get('format')!r}")
    me_type = data.get("me_type", "text")
    if me_type not in ME_TYPES:
        problems.append(f"me_type is one of {', '.join(ME_TYPES)}, not {me_type!r}")
    read: dict[str, ReadRule] = {}
    write: dict[str, WriteRule] = {}
    triggers: dict[str, TriggerRule] = {}
    constraints: dict[str, ConstraintRule] = {}
    for rid, entry in (data.get("rules") or {}).items():
        kinds = [k for k in ("read", "write", "trigger", "constraint") if isinstance(entry, dict) and k in entry]
        if len(kinds) != 1:
            problems.append(f"{rid}: an entry has one of read, write, trigger or constraint, not {kinds or 'none'}")
            continue
        kind, body = kinds[0], entry[kinds[0]]
        shape = {"read": "(visible, hidden)", "write": "of operations", "constraint": "(violations, reads)"}
        if kind in shape and not isinstance(body, dict):  # a translation's slip goes back to it, not up the stack
            problems.append(f"{rid}: {kind} is an object {shape[kind]}, not {type(body).__name__}")
            continue
        if kind == "read":
            if not str(body.get("visible", "")).strip():
                problems.append(f"{rid}: read.visible is the condition on a row the user sees")
            read[rid] = ReadRule(rid, str(body.get("visible", "")), list(body.get("hidden") or []))
        elif kind == "write":
            ops: dict[str, WriteOp] = {}
            for op, spec in body.items():
                if op not in OPS:
                    problems.append(f"{rid}: write.{op}: the operations are {', '.join(OPS)}")
                    continue
                if not isinstance(spec, dict):
                    problems.append(f"{rid}: write.{op} is an object (rows, columns, check), not "
                                    f"{type(spec).__name__}")
                    continue
                if not str(spec.get("rows", "")).strip():
                    problems.append(f"{rid}: write.{op}.rows is the condition on the rows it allows")
                cols = spec.get("columns")
                ops[op] = WriteOp(str(spec.get("rows", "")), list(cols) if cols is not None else None,
                                  spec.get("check") or None)
            if not ops:
                problems.append(f"{rid}: write names at least one operation")
            write[rid] = WriteRule(rid, ops)
        elif kind == "trigger":
            parts = []
            for i, p in enumerate(body if isinstance(body, list) else [], 1):
                if not isinstance(p, dict):
                    problems.append(f"{rid} part {i}: a part is an object (timing, events, body), not "
                                    f"{type(p).__name__}")
                    continue
                timing, events = str(p.get("timing", "")).lower(), [str(e).lower() for e in p.get("events") or []]
                if timing not in TIMINGS:
                    problems.append(f"{rid} part {i}: timing is before, after or commit, not {timing!r}")
                units: list[Unit] = []
                if timing == "commit":
                    for j, u in enumerate(p.get("units") or [], 1):
                        u = u if isinstance(u, dict) else {}
                        u_events = [str(e).lower() for e in u.get("events") or []]
                        if not str(u.get("table", "")).strip():
                            problems.append(f"{rid} part {i} unit {j}: table is the <app>.<table> whose changes "
                                            "queue units")
                        if not u_events or any(e not in OPS for e in u_events):
                            problems.append(f"{rid} part {i} unit {j}: events are among {', '.join(OPS)}")
                        if not str(u.get("key", "")).strip():
                            problems.append(f"{rid} part {i} unit {j}: key is the SQL over OLD and NEW that gives "
                                            "the unit")
                        units.append(Unit(str(u.get("table", "")), u_events, str(u.get("key", "")),
                                          list(u.get("of") or []), u.get("when") or None))
                    if not units:
                        problems.append(f"{rid} part {i}: a commit part lists its units (the row changes that "
                                        "queue them)")
                elif not events or any(e not in OPS for e in events):
                    problems.append(f"{rid} part {i}: events are among {', '.join(OPS)}")
                if not str(p.get("body", "")).strip():
                    problems.append(f"{rid} part {i}: body is the PL/pgSQL the app runs")
                parts.append(TriggerPart(timing, events, list(p.get("of") or []), p.get("when") or None,
                                         str(p.get("body", "")), units))
            if not parts:
                problems.append(f"{rid}: trigger is a list of one or more parts")
            triggers[rid] = TriggerRule(rid, parts)
        else:
            if not str(body.get("violations", "")).strip():
                problems.append(f"{rid}: constraint.violations is the query of the rows breaking it")
            read_by = entry.get("tables_read")
            constraints[rid] = ConstraintRule(rid, str(body.get("violations", "")), list(body.get("reads") or []),
                                              [str(x) for x in read_by] if isinstance(read_by, list) else None)
    functions: dict[str, str] = {}
    for name, body in (data.get("functions") or {}).items():
        if not isinstance(body, str) or not body.strip():
            problems.append(f"function {name}: the value is its CREATE FUNCTION statement as a string, not "
                            f"{type(body).__name__}")
            continue
        functions[str(name)] = body
    if problems:
        raise RulesError(problems)
    return Rules(me_type, data.get("schema_sha256"), read, write, triggers, constraints, functions)


def check(schema: StateSchema, rules: Rules) -> list[str]:
    """What in the rules does not fit the schema: a state rule left untranslated or translated as the wrong kind, a
    rule the schema has not, a column the schema has not or one the user may not set."""
    problems: list[str] = []
    if rules.schema_sha256 and rules.schema_sha256 != schema.sha256:
        problems.append("the rules were translated from another version of the state schema (schema_sha256)")
    want: dict[str, str] = {}
    for t in schema.tables:
        for s in t.access:
            want[s.id] = "read" if s.number == 1 else "write"
        for s in t.triggers:
            want[s.id] = "trigger"
        for s in t.constraints:
            want[s.id] = "constraint"
    for s in schema.across:
        want[s.id] = "constraint"
    for rid, kind in want.items():
        got = rules.kind_of(rid)
        if got is None:
            problems.append(f"{rid}: not translated")
        elif got != kind:
            problems.append(f"{rid}: translated as a {got} rule; it is a {kind} sentence")
    every = {**rules.read, **rules.write, **rules.triggers, **rules.constraints}
    for rid in every:
        if rid not in want:
            problems.append(f"{rid}: no such state rule in the schema")
    for rid, r in rules.read.items():
        t = _table_of(schema, rid)
        for c in r.hidden:
            if t is not None and t.column(c) is None:
                problems.append(f"{rid}: hidden column {c} is not a column of {t.qualified}")
    for rid, w in rules.write.items():
        t = _table_of(schema, rid)
        for op, spec in w.ops.items():
            for c in spec.columns or []:
                col = t.column(c) if t is not None else None
                if t is not None and col is None:
                    problems.append(f"{rid}: write.{op} sets {c}, not a column of {t.qualified}")
                elif col is not None and not col.by_user:
                    problems.append(f"{rid}: write.{op} sets {c}, which the app sets (set by app)")
            if op == "delete" and spec.columns:
                problems.append(f"{rid}: write.delete sets no columns")
    for rid, tr in rules.triggers.items():
        t = _table_of(schema, rid)
        sentence = next((s for s in t.triggers if s.id == rid), None) if t is not None else None
        for i, p in enumerate(tr.parts, 1):
            for c in p.of:
                if t is not None and t.column(c) is None:
                    problems.append(f"{rid} part {i}: of {c}, not a column of {t.qualified}")
            if sentence is not None and sentence.at_commit != (p.timing == "commit"):
                problems.append(f"{rid} part {i}: " + ("a trigger run at COMMIT translates to commit parts"
                                                       if sentence.at_commit else
                                                       "a commit part is for a trigger run at COMMIT (`At COMMIT, once "
                                                       "for each …`)"))
            for j, u in enumerate(p.units, 1):
                ut = schema.table(u.table)
                if ut is None or ("." in u.table and u.table.split(".", 1)[0] != schema.name):
                    problems.append(f"{rid} part {i} unit {j}: {u.table} is not a table of the schema")
                    continue
                for c in u.of:
                    if ut.column(c) is None:
                        problems.append(f"{rid} part {i} unit {j}: of {c}, not a column of {ut.qualified}")
    for t in schema.tables:  # the columns the declarations fill: the parser checks them, and so does the compiler
        for part, name in t.declarations():
            c = t.column(name)
            if c is None or (c.set_by != ("app",) and not (part == "Delete" and c.set_by == RESTORED)):
                problems.append(f"{t.qualified}: **{part}** `{name}` is " + ("not a column of the table" if c is None
                                                                            else "not set by the app alone"))
            elif part == "Delete" and c.type != "time":
                problems.append(f"{t.qualified}: **Delete** `{name}` is not a time column")
    names = {t.name for t in schema.tables}
    for rid, c in rules.constraints.items():
        for r in c.reads:
            if r.split(".")[-1] not in names:
                problems.append(f"{rid}: reads {r}, not a table of the schema")
        for r in c.tables_read or []:
            if r.split(".")[-1] not in names:
                problems.append(f"{rid}: tables_read names {r}, not a table of the schema")
    sql_functions = {i.name for i in schema.app_code if i.side == "sql"}
    for name in rules.functions:
        if name not in sql_functions:
            problems.append(f"function {name}: not an SQL function of the schema's App code")
    return problems


def _table_of(schema: StateSchema, rid: str) -> Table | None:
    return schema.table(rid.split(".", 1)[0]) if not rid.startswith("across.") else None


# ── SQL text helpers ───────────────────────────────────────────────────────────────────────────────────────────
def ident(name: str) -> str:
    """An SQL identifier: as it is when plain lower case and not a reserved key word, else double-quoted."""
    return name if _PLAIN.match(name) and name not in RESERVED else '"' + name.replace('"', '""') + '"'


def literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def dollar(body: str) -> str:
    """A dollar-quoted body whose tag the body does not hold."""
    tag, n = "exoapp", 0
    while f"${tag}$" in body:
        n += 1
        tag = f"exoapp{n}"
    return f"${tag}$\n{body}\n${tag}$"


def _name(rid: str) -> str:
    """A rule id as part of an SQL name: sets.T1 -> sets_t1."""
    return re.sub(r"[^a-z0-9_]", "_", rid.lower())


def base_schemas(base: str) -> list[str]:
    """The schemas of the app's database that a port is built over. `base` names one, or several separated by commas
    when the app keeps its tables in more than one schema; the first is the default one, whose tables keep their names
    in the state spec, and a table of another one is <schema>__<table> there (schema.app_table)."""
    schemas = [s.strip() for s in base.split(",") if s.strip()]
    if not schemas:
        raise ValueError(f"no base schema in {base!r}")
    return schemas


def base_rel(base: str, name: str) -> str:
    """The quoted app's table that the state spec's table `name` is over (schema.app_table)."""
    s, t = app_table(name, base_schemas(base))
    return f"{ident(s)}.{ident(t)}"


def base_path(base: str) -> str:
    """The base schemas as a search_path's list (the default first)."""
    return ", ".join(ident(s) for s in base_schemas(base))


def to_base(sql: str, app: str, base: str, tables: list[str]) -> str:
    """The translated rules name tables as the agent does, <app>.<table>; here they become the app's own tables
    (base_rel), for trigger bodies and violation queries, which run as the owner, or the full views (base=FULL) for
    the access conditions. A name followed by '(' is a function and stays. Every read of PostgreSQL's clock reads the
    app's (clock_sql): every rule's SQL that the script embeds passes through here."""
    if not tables:
        return clock_sql(sql)
    names = "|".join(sorted((re.escape(t) for t in tables), key=len, reverse=True))
    # the table name bare or quoted: a translation may write zotero."groupMembers", and left as it is that name is the
    # agent's view, so an access condition reading its own table recursed without end (zotero_c3n, 2026-12-04). A
    # quoted name is a table even before '(' (INSERT INTO zotero."itemData" (...)): no function is named like a table,
    # and an insert target left as the view while its ON CONFLICT clause names the table failed (itemAttachments.T3).
    named = rf"(?<![\w.\"]){re.escape(app)}\.(?:\"({names})\"|({names})\b(?!\s*\())"
    if base == FULL:
        sql = re.sub(named, lambda m: f"{FULL}.{ident(m.group(1) or m.group(2))}", sql)  # a camelCase table (Zotero's groupMembers) must be quoted, or it folds to lower case
    else:
        sql = re.sub(named, lambda m: base_rel(base, m.group(1) or m.group(2)), sql)
    return clock_sql(sql)


# ── the app's clock (module docstring, Time) ───────────────────────────────────────────────────────────────────
NOW = "exoapp.now()"
# timeofday() is the clock as text, in the form PostgreSQL gives it ('Fri Nov 27 12:21:00.123456 2026 CET')
TIMEOFDAY = "to_char(exoapp.now(), 'Dy Mon DD HH24:MI:SS.US YYYY TZ')"
CLOCK_CALLS = ("now", "transaction_timestamp", "statement_timestamp", "clock_timestamp", "timeofday")
# a keyword and the type of what it reads ({} takes a precision, CURRENT_TIME(3)); CURRENT_TIMESTAMP is exoapp.now()'s
CLOCK_KEYWORDS = {"current_date": "date", "current_time": "time{} with time zone",
                  "current_timestamp": "timestamp{} with time zone", "localtime": "time{} without time zone",
                  "localtimestamp": "timestamp{} without time zone"}
# the special inputs of the date and time types that read the clock, as expressions to cast to the input's type
CLOCK_INPUTS = {"now": NOW, "today": "date_trunc('day', exoapp.now())",
                "tomorrow": "date_trunc('day', exoapp.now()) + interval '1 day'",
                "yesterday": "date_trunc('day', exoapp.now()) - interval '1 day'"}
_TIME_TYPES = {"date", "time", "timetz", "timestamp", "timestamptz"}


def _clock_edits(sql: str, *, bare_now: bool = True, bodies: bool = True) -> list[tuple[int, int, str, str]]:
    """Each read of PostgreSQL's clock in `sql` outside strings, quoted names and comments, as (first token, last
    token, the text it is, the text that reads exoapp.now() instead). bare_now=False leaves out a bare now(), which a
    function whose search_path puts exoapp first reads as exoapp.now(); bodies is sqlread.tokens's."""
    toks = tokens(sql, bodies=bodies)
    sig = [i for i, (kind, _) in enumerate(toks) if kind not in ("ws", "comment")]

    def at(k: int) -> tuple[str, str] | None:
        return toks[sig[k]] if 0 <= k < len(sig) else None

    def text(a: int, b: int) -> str:
        return "".join(t for _, t in toks[sig[a]:sig[b] + 1])

    def time_type(k: int) -> int | None:
        """The last significant index of a date or time type that starts at k (date, timestamp(3) with time zone)."""
        if at(k) is None or at(k)[0] != "word" or _word(at(k)) not in _TIME_TYPES:
            return None
        end = k
        if _word(at(k)) != "date" and _word(at(end + 1)) == "(" and at(end + 2) and at(end + 2)[0] == "number" \
                and _word(at(end + 3)) == ")":
            end += 3
        if _word(at(k)) in ("time", "timestamp") and _word(at(end + 1)) in ("with", "without") \
                and _word(at(end + 2)) == "time" and _word(at(end + 3)) == "zone":
            end += 3
        return end

    def type_before(k: int) -> int | None:
        """The first significant index of a date or time type that ends just before k (date 'today')."""
        for start in range(max(0, k - 7), k):
            if time_type(start) == k - 1 and _word(at(start - 1)) not in ("at", "."):
                return start
        return None

    out: list[tuple[int, int, str, str]] = []
    k = 0
    while k < len(sig):
        kind, word = at(k)[0], _word(at(k))
        prev = _word(at(k - 1))
        if kind == "word" and word in CLOCK_CALLS and _word(at(k + 1)) == "(" and _word(at(k + 2)) == ")":
            start = k
            if prev == ".":  # pg_catalog.now() is PostgreSQL's; exoapp.now() and any other schema's stay
                if _word(at(k - 2)) != "pg_catalog" or _word(at(k - 3)) == ".":
                    k += 1
                    continue
                start = k - 2
            elif word == "now" and not bare_now:
                k += 3
                continue
            out.append((sig[start], sig[k + 2], text(start, k + 2), TIMEOFDAY if word == "timeofday" else NOW))
            k += 3
            continue
        if kind == "word" and word in CLOCK_KEYWORDS and prev != ".":
            end, precision = k, ""
            if _word(at(k + 1)) == "(" and at(k + 2) and at(k + 2)[0] == "number" and _word(at(k + 3)) == ")":
                end, precision = k + 3, f"({at(k + 2)[1]})"
            new = NOW if word == "current_timestamp" and not precision else \
                f"({NOW})::{CLOCK_KEYWORDS[word].format(precision)}"
            out.append((sig[k], sig[end], text(k, end), new))
            k = end + 1
            continue
        if kind == "string" and at(k)[1].startswith("'") and at(k)[1][1:-1].strip().lower() in CLOCK_INPUTS:
            expr = CLOCK_INPUTS[at(k)[1][1:-1].strip().lower()]
            if _word(at(k + 1)) == "::" and time_type(k + 2) is not None:  # 'today'::date
                out.append((sig[k], sig[k], at(k)[1], f"({expr})"))
            elif _word(at(k + 1)) == "as" and _word(at(k - 1)) == "(" and _word(at(k - 2)) == "cast" \
                    and time_type(k + 2) is not None:  # CAST('today' AS date)
                out.append((sig[k], sig[k], at(k)[1], f"({expr})"))
            elif (start := type_before(k)) is not None:  # date 'today'
                out.append((sig[start], sig[k], text(start, k), f"({expr})::{text(start, k - 1)}"))
        k += 1
    return out


def clock_sql(sql: str, *, bodies: bool = True) -> str:
    """`sql` with every read of PostgreSQL's own clock reading the app's clock, exoapp.now(), in the type the read
    has (module docstring, Time): now() and its kin become exoapp.now(), CURRENT_DATE (exoapp.now())::date,
    'today'::date (date_trunc('day', exoapp.now()))::date. Text in strings, quoted names and comments stays. What a dollar
    quote encloses is code, a function's or a DO block's body; in a user's statement (bodies=False) it is a string."""
    edits = _clock_edits(sql, bodies=bodies)
    if not edits:
        return sql
    toks = [t for _, t in tokens(sql, bodies=bodies)]
    for first, last, _, new in reversed(edits):
        toks[first:last + 1] = [new]
    return "".join(toks)


def clock_reads(sql: str, *, bare_now: bool = True) -> list[str]:
    """The reads of PostgreSQL's own clock in `sql`, as written (empty when it reads only exoapp.now());
    bare_now=False leaves out a bare now() (_clock_edits)."""
    return [old for _, _, old, _ in _clock_edits(sql, bare_now=bare_now)]


# The same rewrites for the text PostgreSQL gives of an expression it stored (pg_get_expr, pg_get_constraintdef),
# in its regular expressions (_app_clock): that text is normalized (key words in capitals, a function as name(),
# a string as '...'::type), so a pattern per read is enough.
_DEPARSED_CLOCK = (
    (r"(?<![\w.$])(?:pg_catalog\.)?(?:now|transaction_timestamp|statement_timestamp|clock_timestamp)\(\)", NOW),
    (r"(?<![\w.$])(?:pg_catalog\.)?timeofday\(\)", TIMEOFDAY),
    (r"\mcurrent_timestamp\((\d+)\)", r"(exoapp.now())::timestamp(\1) with time zone"),
    (r"\mcurrent_timestamp\M", NOW),
    (r"\mlocaltimestamp\((\d+)\)", r"(exoapp.now())::timestamp(\1) without time zone"),
    (r"\mlocaltimestamp\M", "(exoapp.now())::timestamp without time zone"),
    (r"\mcurrent_date\M", "(exoapp.now())::date"),
    (r"\mcurrent_time\((\d+)\)", r"(exoapp.now())::time(\1) with time zone"),
    (r"\mcurrent_time\M", "(exoapp.now())::time with time zone"),
    (r"\mlocaltime\((\d+)\)", r"(exoapp.now())::time(\1) without time zone"),
    (r"\mlocaltime\M", "(exoapp.now())::time without time zone"),
)


def _app_clock(app: str, base: str) -> list[str]:
    """A port's app keeps its own column defaults and checks, which PostgreSQL bound to its own clock when the app
    made its tables (DEFAULT now() is pg_catalog.now(), and CURRENT_DATE is no function at all): each one, in every
    base schema, that reads that clock is set again with its text rewritten to read exoapp.now() (_DEPARSED_CLOCK,
    outside its strings and quoted names), as clock_sql rewrites SQL. An app function in the base schemas whose body
    calls now() is given exoapp first on its search_path; one that reads the clock otherwise is left for
    clock_report to name. The text is read with pg_catalog alone on the search_path, so PostgreSQL's now() reads as
    now() and exoapp.now() as exoapp.now()."""
    schemas = "ARRAY[" + ", ".join(literal(s) for s in base_schemas(base)) + "]::text[]"
    rewrite = "\n".join(f"        piece := regexp_replace(piece, {literal(p)}, {literal(r)}, 'gi');"
                        for p, r in _DEPARSED_CLOCK)
    pieces = literal(r"""('(?:[^']|'')*'|"(?:[^"]|"")*"|[^'"]+|['"])""")
    now_call = literal(r"(?<![\w.$])now\s*\(\s*\)")
    first = literal(r'^search_path=\s*"?exoapp"?\s*,')
    body = f"""
DECLARE r record; m text[]; piece text; n text;
BEGIN
  SET LOCAL search_path = pg_catalog;
  FOR r IN
    SELECT 'default'::text AS kind, d.adrelid::regclass::text AS rel, a.attname::text AS name,
           pg_get_expr(d.adbin, d.adrelid) AS def
      FROM pg_attrdef d JOIN pg_attribute a ON a.attrelid = d.adrelid AND a.attnum = d.adnum
      JOIN pg_class c ON c.oid = d.adrelid JOIN pg_namespace s ON s.oid = c.relnamespace
     WHERE s.nspname = ANY ({schemas}) AND a.attgenerated = '' AND NOT a.attisdropped
    UNION ALL
    SELECT 'check', k.conrelid::regclass::text, k.conname::text, pg_get_constraintdef(k.oid)
      FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace s ON s.oid = c.relnamespace
     WHERE s.nspname = ANY ({schemas}) AND k.contype = 'c' AND k.conislocal
  LOOP
    n := '';
    FOR m IN SELECT regexp_matches(r.def, {pieces}, 'g') LOOP
      piece := m[1];
      IF length(piece) < 2 OR left(piece, 1) NOT IN ('''', '"') THEN
{rewrite}
      END IF;
      n := n || piece;
    END LOOP;
    CONTINUE WHEN n = r.def;
    IF r.kind = 'default' THEN
      EXECUTE format('ALTER TABLE %s ALTER COLUMN %I SET DEFAULT %s', r.rel, r.name, n);
    ELSE
      EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I, ADD CONSTRAINT %I %s', r.rel, r.name, r.name, n);
    END IF;
  END LOOP;
  FOR r IN
    SELECT p.oid::regprocedure::text AS fn FROM pg_proc p JOIN pg_namespace s ON s.oid = p.pronamespace
      JOIN pg_language l ON l.oid = p.prolang
     WHERE s.nspname = ANY ({schemas}) AND l.lanname IN ('sql', 'plpgsql') AND p.prosqlbody IS NULL
       AND p.prosrc ~* {now_call}
       AND NOT EXISTS (SELECT 1 FROM pg_depend e WHERE e.classid = 'pg_proc'::regclass AND e.objid = p.oid
                       AND e.deptype = 'e')
       AND NOT EXISTS (SELECT 1 FROM unnest(coalesce(p.proconfig, '{{}}')) c WHERE c ~ {first})
  LOOP
    EXECUTE format('ALTER FUNCTION %s SET search_path = exoapp, pg_catalog, %s', r.fn, {literal(base_path(base))});
  END LOOP;
  SET LOCAL search_path = exoapp, pg_catalog, {ident(app)};
END"""
    return ["-- the app's own column defaults, checks and functions that read PostgreSQL's clock read the app's",
            f"DO {dollar(body)};"]


# The objects of a built database whose text can read the clock (clock_report), read with pg_catalog alone on the
# search_path: column defaults, checks, views, row-level security policies, triggers (their WHEN) and the functions
# that are not an extension's. It takes the schemas as a parameter, so its own % are doubled.
_CLOCK_OBJECTS = """
SELECT 'default', format('%%s.%%s', c.oid::regclass, a.attname), pg_get_expr(d.adbin, d.adrelid), NULL::text[]
  FROM pg_attrdef d JOIN pg_attribute a ON a.attrelid = d.adrelid AND a.attnum = d.adnum
  JOIN pg_class c ON c.oid = d.adrelid JOIN pg_namespace s ON s.oid = c.relnamespace
 WHERE s.nspname = ANY (%(schemas)s) AND a.attgenerated = '' AND NOT a.attisdropped
UNION ALL
SELECT 'check', format('%%s %%s', k.conrelid::regclass, k.conname), pg_get_constraintdef(k.oid), NULL
  FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace s ON s.oid = c.relnamespace
 WHERE s.nspname = ANY (%(schemas)s) AND k.contype = 'c'
UNION ALL
SELECT 'view', c.oid::regclass::text, pg_get_viewdef(c.oid), NULL
  FROM pg_class c JOIN pg_namespace s ON s.oid = c.relnamespace
 WHERE s.nspname = ANY (%(schemas)s) AND c.relkind IN ('v', 'm')
UNION ALL
SELECT 'policy', format('%%s %%s', p.polrelid::regclass, p.polname),
       concat_ws(' ', pg_get_expr(p.polqual, p.polrelid), pg_get_expr(p.polwithcheck, p.polrelid)), NULL
  FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid JOIN pg_namespace s ON s.oid = c.relnamespace
 WHERE s.nspname = ANY (%(schemas)s)
UNION ALL
SELECT 'trigger', format('%%s %%s', t.tgrelid::regclass, t.tgname), pg_get_triggerdef(t.oid), NULL
  FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace s ON s.oid = c.relnamespace
 WHERE s.nspname = ANY (%(schemas)s) AND NOT t.tgisinternal
UNION ALL
SELECT 'function', p.oid::regprocedure::text,
       CASE WHEN p.prosqlbody IS NOT NULL THEN pg_get_functiondef(p.oid) ELSE p.prosrc END, p.proconfig
  FROM pg_proc p JOIN pg_namespace s ON s.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang
 WHERE s.nspname = ANY (%(schemas)s) AND l.lanname IN ('sql', 'plpgsql')
   AND NOT EXISTS (SELECT 1 FROM pg_depend e WHERE e.classid = 'pg_proc'::regclass AND e.objid = p.oid
                   AND e.deptype = 'e')
"""


def clock_report(conn: Any, app: str, base: str) -> list[str]:
    """What in a database emit has built still reads PostgreSQL's own clock instead of the app's (module docstring,
    Time), one line per object: [] when nothing does. `conn` is a superuser's (or the owner's) connection to that
    database; the app's base schemas and the app state's own are looked at. A function's bare now() reads exoapp.now()
    when its search_path puts exoapp first, and exoapp.now() itself and a new app's uuid key (UUID_V7) read the real
    clock on purpose."""
    schemas = base_schemas(base) + [app, "exoapp", "exoapp_sys", FULL]
    with conn.transaction():
        conn.execute("SET LOCAL search_path = pg_catalog")
        rows = conn.execute(_CLOCK_OBJECTS, {"schemas": schemas}).fetchall()
    out = []
    for kind, name, text, config in rows:
        if not text or (kind == "function" and name == "exoapp.now()"):
            continue
        if kind == "default" and "gen_random_uuid()" in text and "uuid_send(" in text:  # UUID_V7
            continue
        first = any(re.match(r'^search_path=\s*"?exoapp"?\s*,', c) for c in (config or []))
        reads = clock_reads(text, bare_now=not (kind == "function" and first))
        if reads:
            out.append(f"{kind} {name}: {', '.join(sorted(set(reads)))}")
    return out


def pg_type(c: Column) -> str:
    """The PostgreSQL type of a column of a new app, from the schema's stored form (state_schema/README.md, 파일
    모양): bool keeps 0 and 1, a time keeps its stored form (epoch numbers or text)."""
    if c.type == "time":
        return "bigint" if c.time is not None and c.time.form in EPOCH_FORMS else "text"
    return {"text": "text", "integer": "bigint", "real": "double precision", "bool": "smallint", "json": "jsonb",
            "blob": "bytea"}.get(c.type, "text")


def port_type(c: Column) -> str:
    """The PostgreSQL type of a column of a table a port adds (one the app's database lacks: a runtime table, a queue
    of the minimal code library): the conventions an app's own PostgreSQL tables keep, so its times compare with the
    app's timestamp and date columns and its flags with booleans. A time in an epoch form keeps the number."""
    if c.type == "time":
        t = c.time
        if t is not None and t.form in EPOCH_FORMS:
            return "bigint"
        if t is not None and t.form.startswith("ISO 8601"):
            if t.kind == "day":
                return "date"
            return "timestamp(0) with time zone" if "UTC" in t.form else "timestamp(0) without time zone"
        return "text"
    return {"text": "text", "integer": "bigint", "real": "double precision", "bool": "boolean", "json": "jsonb",
            "blob": "bytea"}.get(c.type, "text")


def _port_columns(t: Table) -> list[str]:
    """The column lines of a table a port adds. Its key: the columns marked `, key`, else an `id` column, which the
    database numbers when the app sets it and it is an integer (as the app's own tables number their rows); a table
    with neither gets no primary key."""
    key = list(t.key_columns) or (["id"] if t.column("id") is not None else [])
    lines = []
    for c in t.columns:
        line = f"{ident(c.name)} {port_type(c)}"
        if key == ["id"] and c.name == "id" and c.type == "integer" and not c.by_user:
            line += " GENERATED BY DEFAULT AS IDENTITY"
        elif c.default is not None:
            line += f" DEFAULT {column_default(c, port_type(c))}"
        lines.append(line)
    if key:
        lines.append(f"PRIMARY KEY ({', '.join(ident(k) for k in key)})")
    return lines


def port_table_text(t: Table, qualified: str) -> str:
    """A table a port adds as a CREATE TABLE statement named `qualified` (the prompts of step 2 name it as the agent
    does)."""
    return f"CREATE TABLE {qualified} (\n" + ",\n".join(f"  {line}" for line in _port_columns(t)) + "\n);"


def _port_table(t: Table, base: str, owner: str) -> list[str]:
    """A port's table, made in the base schema only when the app's database lacks it, owned like the app's tables; a
    table the app has is left as the app made it, but for the columns the schema gives it that it lacks, which are
    added. A port's own schema has no such column (step 1's check refuses a column the database lacks); an app built
    from user stories over a port (../app_builder/story_writer.py) adds them."""
    q = f"{base_rel(base, t.name)}"
    body = ",\n".join(f"      {line}" for line in _port_columns(t))
    added = "".join(f"\n    ALTER TABLE {q} ADD COLUMN IF NOT EXISTS {ident(c.name)} {port_type(c)};"
                    for c in t.columns)
    return [f"-- {t.qualified}: made here when the app's database lacks it (a runtime table, a queue the port adds)",
            "DO $port$ BEGIN\n"
            f"  IF to_regclass({literal(q)}) IS NULL THEN\n"
            f"    CREATE TABLE {q} (\n{body}\n    );\n"
            f"    ALTER TABLE {q} OWNER TO {ident(owner)};\n"
            f"  ELSE{added}\n"
            "  END IF;\nEND $port$;"]


# ── the script ─────────────────────────────────────────────────────────────────────────────────────────────────
def emit(schema: StateSchema, rules: Rules, *, base: str | None = None, create: bool = True,
         owner: str | None = None, trace: bool = False) -> str:
    """The SQL that builds the app state in the current database, as one transaction. create=True makes the full
    tables in schema `base` (default <app>_app) from the schema's table entries (a new app); create=False puts the
    app state over the app's own tables in schema `base` (a port), and `owner` is then the role that owns them (the
    app's own database role, whose writes are the app's writes). A port also makes, with the app's conventions
    (port_type), every table the schema describes that the app's database lacks — its runtime tables and the queues
    it adds — and leaves the tables the app has as the app made them. trace=True also builds what records the trace
    (module docstring, Trace); trace=False builds none of it. A database that holds the app state of another version
    of the state spec is brought to this one by upgrade.py."""
    return "\n".join([f"-- ExoApp PostgreSQL app state for {schema.name} (state schema {schema.sha256[:12]})", "BEGIN;",
                      *script(schema, rules, base=base, create=create, owner=owner, trace=trace), "COMMIT;"]) + "\n"


def script(schema: StateSchema, rules: Rules, *, base: str | None = None, create: bool = True, owner: str | None = None,
           trace: bool = False, existing: Iterable[str] = ()) -> list[str]:
    """emit's statements, to run in a transaction of the caller's. `existing` names a new app's full tables that are there
    already, with this schema's columns: they are not made."""
    problems = check(schema, rules)
    if problems:
        raise RulesError(problems)
    app = schema.name
    base = base or f"{app}_app"
    clash = sorted(set(base_schemas(base)) & {app, "exoapp", "exoapp_sys", FULL})
    if clash:
        raise RulesError([f"the base schema is not {clash[0]!r}: {app}, exoapp, exoapp_sys and {FULL} hold the app "
                          "state's own objects"])
    owner = owner or f"{app}_owner"
    group, writer = f"{app}_user", writer_name(app)
    names = [t.name for t in schema.tables]
    out: list[str] = ["SET LOCAL client_min_messages = warning;",
                      f"SET LOCAL search_path = exoapp, pg_catalog, {ident(app)};"]
    out += _roles(owner, group, writer, create)
    out += _schemas(app, base, owner, group, create)
    out += _core(rules.me_type, owner, group, writer, trace)
    out += _database_settings(schema)
    if trace:
        out += _trace_core(owner)
    out += _built(schema, base, create)
    for t in schema.tables:
        if not create:
            out += _port_table(t, base, owner)
        elif t.name not in existing:
            out += _create_table(t, base, owner)
    if not create:
        out += _app_clock(app, base)
    out += _zone_function(schema, base, owner, group)
    views: list[str] = []
    for t in schema.tables:  # every view first: an access condition may read any table's full view
        views += _view(t, rules, app, base, owner, group)
        views += _full_view(t, rules, base, owner, group)
    # the A1 conditions: their <app>.<table> names become the full views, and so does a bare table name
    policies = [f"SET LOCAL search_path = exoapp, pg_catalog, {FULL};"]
    for t in schema.tables:
        policies += _policies(t, rules, app, base, group, names)
    # The SQL functions a view or an A1 condition calls must exist before it (zotero_c2n's A1 sentences call
    # zotero_library_readable, 2026-12-04). They are made here with their bodies unchecked, since a body may read the
    # views made next; a SQL function's body is parsed when it is called. The others stay below, so an app whose views
    # and policies call none builds from the same SQL as before.
    called = "\n".join(views + policies)
    early = [n for n in rules.functions if re.search(rf"\b{re.escape(n.split('.')[-1])}\s*\(", called)]
    if early:
        out += ["-- SQL functions of the minimal code library that the views and A1 conditions call",
                "SET LOCAL check_function_bodies = off;"]
        for name in early:
            out += [f"-- function {name}", clock_sql(rules.functions[name].rstrip().rstrip(";")) + ";"]
        out.append("SET LOCAL check_function_bodies = on;")
    out += views + policies
    out.append(f"SET LOCAL search_path = exoapp, pg_catalog, {ident(app)};")
    for t in schema.tables:
        if t.access_writes:
            out += _access_trigger(t, rules, app, base, owner, group, names, trace)
    for t in schema.tables:
        out += _read_back(t, rules, app, base, writer)
    for t in schema.tables:
        if t.owner:
            out += _owner_trigger(t, base, owner, group, trace)
        if t.delete:
            out += _soft_delete(t, rules, app, base, owner, names, trace)
    if set(rules.functions) - set(early):
        out.append("-- SQL functions of the minimal code library (step 2 wrote their bodies)")
        for name in _callees_first(rules.functions):
            if name not in early:
                out += [f"-- function {name}", clock_sql(rules.functions[name].rstrip().rstrip(";")) + ";"]
    if rules.functions:
        out += _library_owner(app, owner)
    for t in schema.tables:
        out += _app_triggers(t, rules, app, base, owner, names, trace)
    if trace:
        for t in schema.tables:
            out += _trace_table(t, rules, base)
    for t in schema.tables:
        if t.state == "runtime":
            out += [f"-- {t.qualified}: its changes go to the device before the commit (exoapp.rt)",
                    f"CREATE TRIGGER r0_runtime AFTER INSERT OR UPDATE OR DELETE ON {base_rel(base, t.name)} "
                    "FOR EACH ROW EXECUTE FUNCTION exoapp_sys.runtime_log();"]
    out += _queues(schema, base, owner)
    out += _written(schema, base, owner)
    # with the trace every constraint is evaluated in full, as it counts the rows that break it
    narrowed = {} if trace else {rid: narrow.narrow(rid, c.violations, schema) for rid, c in rules.constraints.items()}
    out += _indexes(schema, rules, base, [n for n in narrowed.values() if isinstance(n, narrow.Narrow)])
    out += _constraints(schema, rules, app, base, owner, names, narrowed)
    return out


def _callees_first(functions: dict[str, str]) -> list[str]:
    """The library's functions in the order they are given in, but each one after those it calls: PostgreSQL reads the body of an SQL
    function when it is made."""
    out: list[str] = []
    begun: set[str] = set()

    def put(name: str) -> None:
        if name in begun:
            return
        begun.add(name)
        for other in functions:
            if re.search(rf"\b{re.escape(other.split('.')[-1])}\s*\(", functions[name]):
                put(other)
        out.append(name)

    for name in functions:
        put(name)
    return out


def _library_owner(app: str, owner: str) -> list[str]:
    """The library's SQL functions belong to the full tables' owner and not to the superuser who runs the script. One that is
    SECURITY DEFINER, to read what the users do not (a hidden column), then has the owner's rights and no more."""
    return ["-- the library's functions belong to the full tables' owner",
            "DO $owner$ DECLARE f regprocedure; BEGIN\n"
            f"  FOR f IN SELECT p.oid FROM pg_proc p WHERE p.pronamespace = {literal(ident(app))}::regnamespace AND p.prokind IN ('f', 'w') LOOP\n"
            f"    EXECUTE format('ALTER FUNCTION %s OWNER TO %I', f, {literal(owner)});\n"
            "  END LOOP;\nEND $owner$;"]


def _roles(owner: str, group: str, writer: str, create: bool) -> list[str]:
    owner_line = (f"  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {literal(owner)}) THEN "
                  f"CREATE ROLE {ident(owner)} NOLOGIN; END IF;\n") if create else ""
    return ["-- roles: the full tables' owner (the app's writes), the group every app user's login is in, and the role in "
            "which a user writes a row that the user does not see (_read_back)",
            "DO $roles$ BEGIN\n" + owner_line + "".join(
                f"  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {literal(role)}) THEN "
                f"CREATE ROLE {ident(role)} NOLOGIN; END IF;\n" for role in (group, writer)) +
            f"  IF NOT pg_has_role({literal(writer)}, {literal(group)}, 'USAGE') THEN "
            f"GRANT {ident(group)} TO {ident(writer)}; END IF;\nEND $roles$;",
            "DO $temp$ BEGIN\n"
            "  EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());\n"
            f"  EXECUTE format('GRANT TEMPORARY ON DATABASE %I TO %I', current_database(), {literal(owner)});\n"
            "END $temp$;"]


def _built(schema: StateSchema, base: str, create: bool) -> list[str]:
    """What this state spec stores, for the next version's upgrade to compare with (upgrade.py): each column, the type the
    framework gives it, and whether the framework makes it, or the app's own database had it already (a port)."""
    rows = ",\n  ".join(f"({literal(t.name)}, {literal(c.name)}, {literal(pg_type(c) if create else port_type(c))}, "
                        f"{literal(base_rel(base, t.name))})" for t in schema.tables for c in t.columns)
    made = "true" if create else ("NOT EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = to_regclass(v.rel) "
                                  "AND a.attname = v.col AND NOT a.attisdropped)")
    return ["-- what the state spec stores, which an upgrade compares with the next one's",
            "CREATE TABLE exoapp_sys.built (tbl text NOT NULL, col text NOT NULL, type text NOT NULL, "
            "made boolean NOT NULL, PRIMARY KEY (tbl, col));",
            f"INSERT INTO exoapp_sys.built SELECT v.tbl, v.col, v.type, {made} FROM (VALUES\n  {rows}) "
            "v(tbl, col, type, rel);"]


def _schemas(app: str, base: str, owner: str, group: str, create: bool) -> list[str]:
    out = ["-- schemas: exoapp (me, now: the users call them), exoapp_sys (the machinery), the agent's views, the "
           "full views the A1 conditions read (no user may name them), the full tables",
           f"CREATE SCHEMA IF NOT EXISTS exoapp AUTHORIZATION {ident(owner)};",
           f"CREATE SCHEMA IF NOT EXISTS exoapp_sys AUTHORIZATION {ident(owner)};",
           f"CREATE SCHEMA IF NOT EXISTS {ident(app)} AUTHORIZATION {ident(owner)};",
           f"CREATE SCHEMA IF NOT EXISTS {FULL} AUTHORIZATION {ident(owner)};"]
    if create:
        out.append(f"CREATE SCHEMA IF NOT EXISTS {ident(base_schemas(base)[0])} AUTHORIZATION {ident(owner)};")
    # CREATE on the base schemas too: the translated triggers run as the owner (SECURITY DEFINER) and may make an
    # object there at run time, as Tasks.org's id rules make the sequence that keeps a deleted row's id from coming
    # back. On a port's base schema, which the owner does not own, USAGE alone refused every delete of such a table
    # with "permission denied for schema public" (tasksorg_c3n store.T1, 2026-12-04).
    out += [f"REVOKE ALL ON SCHEMA {base_path(base)}, exoapp_sys, {FULL} FROM PUBLIC;",
            f"GRANT USAGE, CREATE ON SCHEMA {base_path(base)} TO {ident(owner)};",
            f"GRANT USAGE ON SCHEMA exoapp, {ident(app)} TO {ident(group)};"]
    return out


# The functions of PostgreSQL's own whose answer is not settled by what they are given and what is stored (its volatile ones)
# and that a statement about data has a use for. Every login may call all of them unless they are taken from it, and what
# most of the others do no ROLLBACK undoes: they break off what another connection of the same login runs
# (pg_cancel_backend, pg_terminate_backend), hold a lock beyond the transaction (pg_advisory_lock), change the session that
# the next request gets (setseed), take a number from a sequence (nextval), send a message (pg_notify), write a large object
# or into the log (lo_from_bytea, pg_logical_emit_message). Or they keep the connection busy (pg_sleep), or run a text as SQL
# that nobody has read (query_to_xml). Whoever judges a statement by running it and undoing it would not see any of this; what
# it did to the rows of each table, the triggers' work included, the three counters of the current transaction tell him.
USEFUL = ("array_sample", "array_shuffle", "clock_timestamp", "gen_random_uuid", "pg_stat_get_xact_tuples_deleted",
          "pg_stat_get_xact_tuples_inserted", "pg_stat_get_xact_tuples_updated", "random", "random_normal", "timeofday")


def _own_functions(owner: str, group: str) -> list[str]:
    """Takes PostgreSQL's own volatile functions but the USEFUL ones from everybody, and the ones that give a table or a whole
    schema as XML, and leaves them to the full tables' owner, as whom the app's triggers and functions run. (A superuser may
    call them all the same; those that take or give an internal value nobody can call. A table that numbers its rows with a
    default gives the users nextval back: _view.)"""
    useful = literal("{" + ",".join(USEFUL) + "}")
    return ["-- of PostgreSQL's own functions the users keep those that a statement about data has a use for",
            f"REVOKE EXECUTE ON FUNCTION pg_catalog.nextval(regclass) FROM {ident(group)};",
            "DO $own$ DECLARE f regprocedure; useful boolean; BEGIN\n"
            f"  FOR f, useful IN SELECT p.oid, p.proname = ANY ({useful}::name[]) FROM pg_catalog.pg_proc p\n"
            "      WHERE p.pronamespace = 'pg_catalog'::regnamespace\n"
            "      AND (p.provolatile = 'v' OR p.proname ~ '_to_xml(schema|_and_xmlschema)?$')\n"
            "      AND p.prorettype NOT IN ('trigger'::regtype, 'event_trigger'::regtype)\n"
            "      AND NOT ('internal'::regtype = ANY (p.proargtypes::oid[]))\n"
            f"      AND has_function_privilege('public', p.oid, 'EXECUTE') <> (p.proname = ANY ({useful}::name[])) LOOP\n"
            "    IF useful THEN  -- taken by a version of this list that did not have it\n"
            "      EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO PUBLIC', f);\n"
            "    ELSE\n"
            "      EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC', f);\n"
            f"      EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO %I', f, {literal(owner)});\n"
            "    END IF;\n"
            "  END LOOP;\nEND $own$;"]


def _core(me_type: str, owner: str, group: str, writer: str, trace: bool = False) -> list[str]:
    o = ident(owner)
    # The transaction's bookkeeping is in transaction-local settings (module docstring): exoapp.sel the selected
    # constraints' ids, exoapp.v0_<slot> each one's V0 as a JSON array (none when no row breaks it), exoapp.seq the
    # statements that wrote a table a constraint reads, exoapp.checked the seq the last check saw; and of narrow.py
    # exoapp.open, how many statements have begun whose rows are still to be noted, and exoapp.r_<table>, the noted ones.
    capture = """
DECLARE c record; v0 text;
  sel text := coalesce(current_setting('exoapp.sel', true), '');
BEGIN
  IF TG_OP = 'TRUNCATE' OR current_setting('session_replication_role') = 'replica' THEN  -- rows written past the checks
    UPDATE exoapp_sys.constraints k SET clean = false WHERE k.clean AND TG_RELID = ANY (k.reads);
    PERFORM set_config('exoapp.r_' || TG_RELID::oid, '*', true);
    RETURN NULL;
  END IF;
  IF TG_NARGS > 0 THEN
    PERFORM set_config('exoapp.open',
                       (coalesce(nullif(current_setting('exoapp.open', true), ''), '0')::bigint + 1)::text, true);
  END IF;
  PERFORM set_config('exoapp.seq',
                     (coalesce(nullif(current_setting('exoapp.seq', true), '')::bigint, 0) + 1)::text, true);
  FOR c IN SELECT k.id, k.view, k.slot, k.clean FROM exoapp_sys.constraints k
           WHERE TG_RELID = ANY (k.reads) AND NOT (k.id = ANY (string_to_array(sel, ',')))
           ORDER BY k.id LOOP
    IF NOT c.clean THEN
      EXECUTE format('SELECT coalesce(jsonb_agg(ident ORDER BY ident), ''[]''::jsonb)::text FROM %s', c.view)
        INTO v0;
      PERFORM set_config('exoapp.v0_' || c.slot, v0, true);
    END IF;
    sel := CASE WHEN sel = '' THEN c.id ELSE sel || ',' || c.id END;
  END LOOP;
  PERFORM set_config('exoapp.sel', sel, true);
  RETURN NULL;
END"""
    # The deferred check runs the commit-time triggers first (unit_drain), so the constraints see what they wrote. While
    # they run (exoapp.draining), a check that fires inside one of their statements does nothing: under SET CONSTRAINTS
    # ALL IMMEDIATE, which the agent interface sends before it asks the device, the check would otherwise fire after
    # each of their statements, before the other units have run; the check that started them checks once they are done.
    check_body = """
DECLARE c record; bad text[]; seen bigint; done bigint; msgs text[] := '{}'; details text[] := '{}';
  all_noted boolean := coalesce(nullif(current_setting('exoapp.open', true), ''), '0') = '0'; sel text;
BEGIN
  IF coalesce(current_setting('exoapp.draining', true), '') = '1' THEN RETURN NULL; END IF;
  PERFORM exoapp_sys.unit_drain();
  sel := coalesce(current_setting('exoapp.sel', true), '');
  IF sel = '' THEN RETURN NULL; END IF;
  seen := coalesce(nullif(current_setting('exoapp.seq', true), '')::bigint, 0);
  done := coalesce(nullif(current_setting('exoapp.checked', true), '')::bigint, -1);
  IF done = seen THEN RETURN NULL; END IF;
  IF current_setting('transaction_isolation') <> 'serializable' THEN
    RAISE EXCEPTION USING ERRCODE = '0A000',
      MESSAGE = 'ExoApp checks the state constraints only in a SERIALIZABLE transaction',
      HINT = 'every app user''s transactions default to SERIALIZABLE; do not change the isolation level';
  END IF;
  FOR c IN SELECT k.id, k.view, k.narrow, k.sentence, k.slot, r.few, r.changed FROM exoapp_sys.constraints k
           -- which of the tables it reads have changed in a column it reads, and whether each such row is noted (narrow.py)
           CROSS JOIN LATERAL (
             SELECT k.pure AND all_noted AND bool_and(n.rows <> '*') AS few,
                    array_agg(r.rel::oid) FILTER (WHERE CASE n.cols WHEN '*' THEN true WHEN '' THEN false
                                                                    ELSE n.cols::text[] && r.cols END) AS changed
               FROM exoapp_sys.constraint_reads r
              CROSS JOIN LATERAL (SELECT coalesce(current_setting('exoapp.r_' || r.rel::oid, true), '') AS rows,
                                         coalesce(current_setting('exoapp.c_' || r.rel::oid, true), '') AS cols OFFSET 0) n
              WHERE r.id = k.id) r
           WHERE k.id = ANY (string_to_array(sel, ',')) ORDER BY k.id LOOP
    CONTINUE WHEN c.few AND c.changed IS NULL;
    EXECUTE format('SELECT array_agg(ident ORDER BY ident) FROM (SELECT ident FROM %s EXCEPT '
                   'SELECT jsonb_array_elements_text($1)) q', CASE WHEN c.few AND c.narrow IS NOT NULL
                   THEN format('unnest(exoapp_sys.%I($2)) x(ident)', c.narrow) ELSE c.view::text END)
      INTO bad USING coalesce(nullif(current_setting('exoapp.v0_' || c.slot, true), ''), '[]')::jsonb, c.changed;
    IF bad IS NOT NULL THEN
      msgs := msgs || format('%s: %s', c.id, c.sentence);
      details := details || format('%s: rows %s%s', c.id, array_to_string(bad[1:20], ', '),
                                   CASE WHEN cardinality(bad) > 20
                                        THEN format(' and %s more', cardinality(bad) - 20) ELSE '' END);
    END IF;
  END LOOP;
  IF cardinality(msgs) > 0 THEN
    RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = array_to_string(msgs, ' | '),
      DETAIL = 'rows newly breaking it: ' || array_to_string(details, '; ');
  END IF;
  PERFORM set_config('exoapp.checked', seen::text, true);
  RETURN NULL;
END"""
    if trace:
        check_body = _trace_check_body(check_body)
    runtime_log = f"""
DECLARE last integer := coalesce(nullif(current_setting('exoapp.rt', true), ''), '0')::integer;
  piece text := coalesce(current_setting('exoapp.rt_' || last, true), '');
BEGIN
  IF octet_length(piece) > {RUNTIME_PIECE} THEN
    last := last + 1;
    piece := '';
  END IF;
  PERFORM set_config('exoapp.rt', last::text, true),
          set_config('exoapp.rt_' || last, concat_ws(',', nullif(piece, ''), jsonb_build_object(
            'table', TG_TABLE_NAME, 'op', lower(TG_OP),
            'old', CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE to_jsonb(OLD) END,
            'new', CASE WHEN TG_OP = 'DELETE' THEN NULL ELSE to_jsonb(NEW) END)), true);
  RETURN NULL;
END"""
    relations_read = """
WITH RECURSIVE r(rel) AS (
  SELECT v
  UNION
  SELECT d.refobjid::regclass
  FROM r JOIN pg_rewrite w ON w.ev_class = r.rel
         JOIN pg_depend d ON d.classid = 'pg_rewrite'::regclass AND d.objid = w.oid
                         AND d.refclassid = 'pg_class'::regclass AND d.refobjid <> r.rel
)
SELECT coalesce(array_agg(DISTINCT r.rel) FILTER (WHERE c.relkind IN ('r', 'p')), '{}')
FROM r JOIN pg_class c ON c.oid = r.rel"""
    # A commit-time trigger's units: exoapp.cu is every (body function, unit, rule id) the transaction queued, in
    # order and each once, and exoapp.cu_n how many of them have run; so each pair runs at most once per transaction,
    # and a body's own writes may queue only pairs that have not been queued yet. The function is looked up among the
    # app's own (exoapp_sys.unit_bodies), and what is run is its name there: nothing of a setting becomes SQL.
    unit_queue = """
DECLARE q jsonb := coalesce(nullif(current_setting('exoapp.cu', true), ''), '[]')::jsonb;
  item jsonb := jsonb_build_array(fn, unit, rid);
BEGIN
  IF NOT EXISTS (SELECT 1 FROM jsonb_array_elements(q) e WHERE e = item) THEN
    PERFORM set_config('exoapp.cu', (q || jsonb_build_array(item))::text, true);
  END IF;
END"""
    unit_drain = f"""
DECLARE q jsonb; item jsonb; n integer; st text; msg text; det text; run regproc;
BEGIN
  PERFORM set_config('exoapp.draining', '1', true);
  LOOP
    q := coalesce(nullif(current_setting('exoapp.cu', true), ''), '[]')::jsonb;
    n := coalesce(nullif(current_setting('exoapp.cu_n', true), '')::integer, 0);
    EXIT WHEN n >= jsonb_array_length(q);
    IF n >= {MAX_UNITS} THEN
      RAISE EXCEPTION USING ERRCODE = '54000',
        MESSAGE = format('the triggers run at COMMIT ran {MAX_UNITS} times in one transaction and still queue more '
                         '(the last: %s)', q -> n ->> 2);
    END IF;
    item := q -> n;
    SELECT b.body INTO run FROM exoapp_sys.unit_bodies b WHERE b.name = item ->> 0;
    IF run IS NULL THEN
      RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = format('%L is no trigger that runs at COMMIT', item ->> 0);
    END IF;
    PERFORM set_config('exoapp.cu_n', (n + 1)::text, true);
    BEGIN
      EXECUTE format('SELECT %s($1)', run) USING item ->> 1;
    EXCEPTION WHEN OTHERS THEN
      GET STACKED DIAGNOSTICS st = RETURNED_SQLSTATE, msg = MESSAGE_TEXT, det = PG_EXCEPTION_DETAIL;
      RAISE EXCEPTION USING ERRCODE = st, DETAIL = coalesce(det, ''),
        MESSAGE = format('%s, run at COMMIT for %s: %s', item ->> 2, item ->> 1, msg);
    END;
  END LOOP;
  PERFORM set_config('exoapp.draining', '', true);
END"""
    install = """
DECLARE c record; t regclass;
BEGIN
  FOR c IN SELECT id, view, extra_reads FROM exoapp_sys.constraints LOOP
    UPDATE exoapp_sys.constraints k
    SET reads = (SELECT coalesce(array_agg(DISTINCT x), '{}')
                 FROM unnest(exoapp_sys.relations_read(c.view) || c.extra_reads) x)
    WHERE k.id = c.id;
  END LOOP;
  FOR t IN SELECT DISTINCT x FROM exoapp_sys.constraints, unnest(reads) x LOOP
    -- both fire in a load too (session_replication_role = replica), which writes past the checks
    EXECUTE format('CREATE TRIGGER c0_capture BEFORE INSERT OR UPDATE OR DELETE ON %1$s '
                   'FOR EACH STATEMENT EXECUTE FUNCTION exoapp_sys.capture(%2$s); '
                   'CREATE TRIGGER c0_truncate BEFORE TRUNCATE ON %1$s '
                   'FOR EACH STATEMENT EXECUTE FUNCTION exoapp_sys.capture(); '
                   'ALTER TABLE %1$s ENABLE ALWAYS TRIGGER c0_capture, ENABLE ALWAYS TRIGGER c0_truncate', t,
                   CASE WHEN t IN (SELECT rel FROM exoapp_sys.constraint_reads) THEN quote_literal('noted') ELSE '' END);
  END LOOP;
  FOR t IN SELECT DISTINCT rel FROM exoapp_sys.constraint_reads LOOP
    PERFORM exoapp_sys.log_rows(t, (SELECT array_agg(x) FROM jsonb_each(keep) k, jsonb_array_elements_text(k.value) x
                                     WHERE k.key::regclass = t));
  END LOOP;
  -- the deferred check on every table a constraint reads and every table whose changes queue a commit-time unit:
  -- whichever fires first at COMMIT runs the units, then checks the constraints
  FOR t IN SELECT DISTINCT x FROM (SELECT unnest(reads) FROM exoapp_sys.constraints
                                   UNION SELECT rel FROM exoapp_sys.unit_tables) s(x) LOOP
    EXECUTE format('CREATE CONSTRAINT TRIGGER c9_check AFTER INSERT OR UPDATE OR DELETE ON %s '
                   'DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION exoapp_sys.check_constraints()', t);
  END LOOP;
END"""
    # Rows the user writes and does not see (_read_back), for a table whose primary key the user's view shows. A row that is
    # not stored yet has no place in the table, which its ctid says; a stored one always has. PostgreSQL 16 asks the policies
    # from the last name to the first, so a0_unseen only about a row that a1_select did not let through, and exoapp.unseen
    # says so; in another order the trigger would look for rows that are seen anyway. Its function runs as the user, whom
    # a0_unseen shows no stored row: what it counts is what the user's next statement would read.
    read_back = """
DECLARE key text[]; f text := 'returned_' || replace(replace(v::text, '"', ''), '.', '_'); mine text; theirs text;
BEGIN
  SELECT array_agg(a.attname::text ORDER BY u.n) INTO key
    FROM pg_index p CROSS JOIN LATERAL unnest(p.indkey::int2[]) WITH ORDINALITY u(att, n)
    JOIN pg_attribute a ON a.attrelid = p.indrelid AND a.attnum = u.att WHERE p.indrelid = t AND p.indisprimary;
  IF key IS NULL OR NOT key <@ (SELECT array_agg(a.attname::text) FROM pg_attribute a WHERE a.attrelid = v AND a.attnum > 0) THEN
    RETURN;
  END IF;
  IF length(f) > 63 THEN f := left(f, 54) || '_' || left(md5(f), 8); END IF;
  SELECT string_agg(format('r.%I', k), ', '), string_agg(format('n.%I', k), ', ') INTO mine, theirs FROM unnest(key) k;
  EXECUTE format('CREATE POLICY a0_unseen ON %s FOR SELECT TO %I USING (ctid = %L::pg_catalog.tid AND exoapp_sys.unseen())',
                 t, writer, '(4294967295,0)');
  EXECUTE format('CREATE FUNCTION exoapp_sys.%1$I() RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS %2$L; '
                 'REVOKE EXECUTE ON FUNCTION exoapp_sys.%1$I() FROM PUBLIC', f, format($body$
BEGIN
  IF (SELECT count(*) FROM %1$s r WHERE (%2$s) IN (SELECT %3$s FROM new_rows n))
     < (SELECT count(DISTINCT (%3$s)) FROM new_rows n) THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = CASE TG_OP WHEN 'INSERT' THEN %4$L ELSE %5$L END;
  END IF;
  RETURN NULL;
END$body$, v, mine, theirs, added, changed));
  FOR i IN 1..2 LOOP
    EXECUTE format('CREATE TRIGGER z%s_returned AFTER %s ON %s REFERENCING NEW TABLE AS new_rows FOR EACH STATEMENT '
                   'WHEN (current_user = %L AND current_setting(%L, true) = %L AND current_setting(%L, true) IS DISTINCT FROM %L) '
                   'EXECUTE FUNCTION exoapp_sys.%I()', i, (ARRAY['INSERT', 'UPDATE'])[i], t, writer,
                   'exoapp.unseen', 'on', 'exoapp.unread', 'on', f);
  END LOOP;
END"""
    # `wanted`: the lookups, [{rel, cols, hashed: the one of them that gets a hash index, or ''}]. The larger ones come first,
    # so that a smaller one finds the index that was made for a larger one with its columns in front.
    indexes = f"""
DECLARE w record; u record; made text[]; name text; rest jsonb := '[]';
BEGIN
  FOR w IN SELECT x.rel::regclass AS rel, x.cols, x.hashed FROM jsonb_to_recordset(wanted) x(rel text, cols text[], hashed text) LOOP
    IF NOT exoapp_sys.has_index(w.rel, w.cols, w.hashed) THEN rest := rest || to_jsonb(w); END IF;
  END LOOP;
  FOR w IN SELECT x.rel::regclass AS rel, x.cols, x.hashed FROM jsonb_to_recordset(rest) x(rel text, cols text[], hashed text)
           ORDER BY x.rel, x.hashed = '', cardinality(x.cols) DESC, x.cols LOOP
    CONTINUE WHEN exoapp_sys.has_index(w.rel, w.cols, w.hashed);
    made := CASE WHEN w.hashed = '' THEN '{{}}'::text[] ELSE ARRAY[w.hashed] END;
    IF w.hashed = '' THEN
      FOR u IN SELECT x.cols FROM jsonb_to_recordset(rest) x(rel text, cols text[], hashed text)
               WHERE x.rel::regclass = w.rel AND x.hashed = '' AND x.cols <@ w.cols ORDER BY cardinality(x.cols), x.cols LOOP
        IF made <@ u.cols THEN made := made || ARRAY(SELECT c FROM unnest(u.cols) c WHERE c <> ALL (made) ORDER BY c); END IF;
      END LOOP;
    END IF;
    name := '{INDEX_PREFIX}' || (SELECT relname FROM pg_class WHERE oid = w.rel) || '_' || array_to_string(made, '_');
    IF length(name) > 63 THEN name := left(name, 54) || '_' || left(md5(name), 8); END IF;
    EXECUTE format('CREATE INDEX %I ON %s USING %s (%s)', name, w.rel, CASE WHEN w.hashed = '' THEN 'btree' ELSE 'hash' END,
                   (SELECT string_agg(quote_ident(c), ', ' ORDER BY n) FROM unnest(made) WITH ORDINALITY x(c, n)));
  END LOOP;
END"""
    # A lookup is served by a unique index on some of its columns, which finds one row, and by an index that begins with
    # them, in any order; for the text column that a hash index is for, by any index that begins with it.
    has_index = """
SELECT EXISTS (
  SELECT 1 FROM pg_index i JOIN pg_class x ON x.oid = i.indexrelid JOIN pg_am m ON m.oid = x.relam
    CROSS JOIN LATERAL (SELECT array_agg(a.attname::text ORDER BY k.n) AS cols
                        FROM unnest(i.indkey::int2[]) WITH ORDINALITY k(att, n)
                        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.att WHERE k.n <= i.indnkeyatts) c
   WHERE i.indrelid = r AND i.indisvalid AND i.indpred IS NULL AND i.indexprs IS NULL AND m.amname IN ('btree', 'hash')
     AND ((i.indisunique AND c.cols <@ looked) OR (hashed = '' AND cardinality(c.cols) >= cardinality(looked)
          AND c.cols[1:cardinality(looked)] <@ looked) OR (hashed <> '' AND c.cols[1] = hashed)))"""
    return [
        "-- exoapp_sys: who each login is, the frozen clock, the state constraints and their checks",
        "CREATE TABLE exoapp_sys.users (role_name text PRIMARY KEY, user_id text NOT NULL);",
        "CREATE TABLE exoapp_sys.clock (frozen timestamptz);",
        "CREATE TABLE exoapp_sys.constraints (id text PRIMARY KEY, view regclass NOT NULL, sentence text NOT NULL, "
        "slot text NOT NULL, extra_reads regclass[] NOT NULL DEFAULT '{}', reads regclass[] NOT NULL DEFAULT '{}', "
        "narrow text, why text, pure boolean NOT NULL DEFAULT false, clean boolean NOT NULL DEFAULT false);",
        "CREATE TABLE exoapp_sys.constraint_reads (id text, rel regclass, cols text[] NOT NULL, PRIMARY KEY (id, rel));",
        "CREATE TABLE exoapp_sys.unit_tables (rel regclass PRIMARY KEY);  -- whose changes queue commit-time units",
        "CREATE TABLE exoapp_sys.unit_bodies (name text PRIMARY KEY, body regproc NOT NULL);  -- what runs for a unit",
        "-- the users may not call set_config: the transaction's bookkeeping is in exoapp.* settings",
        "REVOKE EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) FROM PUBLIC;",
        f"GRANT EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) TO {o};",
        *_own_functions(owner, group),
        f"ALTER TABLE exoapp_sys.users OWNER TO {o}; ALTER TABLE exoapp_sys.clock OWNER TO {o}; "
        f"ALTER TABLE exoapp_sys.constraints OWNER TO {o}; ALTER TABLE exoapp_sys.constraint_reads OWNER TO {o}; "
        f"ALTER TABLE exoapp_sys.unit_tables OWNER TO {o}; ALTER TABLE exoapp_sys.unit_bodies OWNER TO {o};",
        f"CREATE FUNCTION exoapp.me() RETURNS {me_type} LANGUAGE sql STABLE SECURITY DEFINER "
        f"SET search_path = pg_catalog AS $me$ SELECT user_id::{me_type} FROM exoapp_sys.users "
        "WHERE role_name = session_user $me$;",
        "CREATE OR REPLACE FUNCTION exoapp.now() RETURNS timestamptz LANGUAGE sql STABLE SECURITY DEFINER "
        "SET search_path = pg_catalog AS $now$ SELECT coalesce((SELECT frozen FROM exoapp_sys.clock LIMIT 1), "
        "pg_catalog.now()) $now$;",
        f"ALTER FUNCTION exoapp.me() OWNER TO {o}; ALTER FUNCTION exoapp.now() OWNER TO {o};",
        "REVOKE EXECUTE ON FUNCTION exoapp.me(), exoapp.now() FROM PUBLIC;",
        f"GRANT EXECUTE ON FUNCTION exoapp.me(), exoapp.now() TO {ident(group)}, {o};",
        "CREATE FUNCTION exoapp_sys.capture() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
        "SET search_path = exoapp, pg_catalog AS " + dollar(capture) + ";",
        "CREATE FUNCTION exoapp_sys.unit_queue(fn text, unit text, rid text) RETURNS void LANGUAGE plpgsql "
        "SECURITY DEFINER SET search_path = exoapp, pg_catalog AS " + dollar(unit_queue) + ";",
        "CREATE FUNCTION exoapp_sys.unit_drain() RETURNS void LANGUAGE plpgsql SECURITY DEFINER "
        "SET search_path = exoapp, pg_catalog AS " + dollar(unit_drain) + ";",
        f"ALTER FUNCTION exoapp_sys.unit_queue(text, text, text) OWNER TO {o}; "
        f"ALTER FUNCTION exoapp_sys.unit_drain() OWNER TO {o};",
        "CREATE FUNCTION exoapp_sys.check_constraints() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
        "SET search_path = exoapp, pg_catalog AS " + dollar(check_body) + ";",
        "CREATE FUNCTION exoapp_sys.runtime_log() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
        "SET search_path = exoapp, pg_catalog AS " + dollar(runtime_log) + ";",
        "CREATE FUNCTION exoapp_sys.relations_read(v regclass) RETURNS regclass[] LANGUAGE sql STABLE "
        "SET search_path = pg_catalog AS " + dollar(relations_read) + ";",
        "CREATE FUNCTION exoapp_sys.install_checks(keep jsonb) RETURNS void LANGUAGE plpgsql "
        "SET search_path = exoapp, pg_catalog AS " + dollar(install) + ";",
        "CREATE FUNCTION exoapp_sys.read_back(t regclass, v regclass, writer text, added text, changed text) RETURNS void "
        "LANGUAGE plpgsql SET search_path = pg_catalog AS " + dollar(read_back) + ";",
        "CREATE FUNCTION exoapp_sys.unseen() RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS "
        + dollar("BEGIN\n  PERFORM set_config('exoapp.unseen', 'on', true);\n  RETURN true;\nEND") + ";",
        f"ALTER FUNCTION exoapp_sys.unseen() OWNER TO {o};",
        "CREATE FUNCTION exoapp_sys.has_index(r regclass, looked text[], hashed text) RETURNS boolean LANGUAGE sql STABLE "
        "SET search_path = pg_catalog AS " + dollar(has_index) + ";",
        "CREATE FUNCTION exoapp_sys.install_indexes(wanted jsonb) RETURNS void LANGUAGE plpgsql "
        "SET search_path = pg_catalog AS " + dollar(indexes) + ";",
        f"ALTER FUNCTION exoapp_sys.capture() OWNER TO {o}; ALTER FUNCTION exoapp_sys.check_constraints() "
        f"OWNER TO {o}; ALTER FUNCTION exoapp_sys.runtime_log() OWNER TO {o};",
        *narrow.functions(o),
        "REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA exoapp_sys FROM PUBLIC;",
        f"GRANT EXECUTE ON FUNCTION exoapp_sys.unseen() TO {ident(writer)};",
    ]


# A new uuid of version 7 (time first, then random) as text: the default of a new app's key column the app sets
# (_create_table). PostgreSQL 16 has no uuidv7(), so a random uuid takes the millisecond time in its first six bytes
# and the version bits 0111. Built-in functions only, so the table needs nothing of the app state's own schemas (a
# test makes an app's own tables with _create_table alone).
UUID_V7 = ("encode(set_bit(set_bit(overlay(uuid_send(gen_random_uuid()) PLACING "
           "substring(int8send((extract(epoch FROM clock_timestamp()) * 1000)::bigint) FROM 3) FROM 1 FOR 6), "
           "52, 1), 53, 1), 'hex')::uuid::text")


def column_default(c: Column, kind: str) -> str | None:
    """The DEFAULT of a column of this PostgreSQL type whose type cell names one (`integer, default 1`). A row gets it where the
    write leaves the column out, and not where it gives NULL: no trigger could tell the two apart."""
    if c.default == "uuid":
        return UUID_V7
    if c.default == "now":
        return f"({_stored_now(c)[1 if kind == 'text' else 0]})" if kind in ("text", "bigint") else "exoapp.now()"
    if c.default is not None and kind == "boolean":  # a port's
        return "true" if c.default == "1" else "false"
    return c.default


def new_column(c: Column) -> str:
    """A column of a new app's table as CREATE TABLE and ADD COLUMN write it."""
    line = f"{ident(c.name)} {pg_type(c)}"
    if c.key and not c.by_user:
        if pg_type(c) == "bigint":
            line += " GENERATED BY DEFAULT AS IDENTITY"
        elif pg_type(c) == "text":
            line += f" DEFAULT {UUID_V7}"
    elif c.default is not None:
        line += f" DEFAULT {column_default(c, pg_type(c))}"
    if c.type == "bool":
        line += f" CHECK ({ident(c.name)} IN (0, 1))"
    return line


def _create_table(t: Table, base: str, owner: str) -> list[str]:
    """A new app's table. A key column the app sets fills itself when an insert leaves it out: a new uuid (v7) for
    text, the next number for an integer. Without it a table whose state spec has no trigger on adding a row had no
    way to get its id: NurtureBites, the first app built from user stories alone (2026-11-27), had three such tables,
    every insert into them failed on a NULL id, and step 2 could not fix that by translating a rule. A trigger that
    sets the column still does, as it runs after the default."""
    if not t.key_columns:
        raise RulesError([f"{t.qualified}: a new app's table marks its key column(s) with `, key`"])
    cols = [f"  {new_column(c)}" for c in t.columns]
    cols.append(f"  PRIMARY KEY ({', '.join(ident(k) for k in t.key_columns)})")
    q = f"{base_rel(base, t.name)}"
    return [f"CREATE TABLE {q} (\n" + ",\n".join(cols) + "\n);", f"ALTER TABLE {q} OWNER TO {ident(owner)};"]


def _settable(t: Table, rules: Rules, op: str) -> list[str]:
    """The columns some write sentence of the table lets the user set in an operation, in table order."""
    cols: set[str] = set()
    for s in t.access_writes:
        w = rules.write.get(s.id)
        spec = w.ops.get(op) if w else None
        if spec is not None:
            cols |= set(spec.columns) if spec.columns is not None else {c.name for c in t.columns if c.by_user}
    return [c.name for c in t.columns if c.name in cols]


def _read_rule(t: Table, rules: Rules) -> ReadRule | None:
    return rules.read.get(t.access_read.id) if t.access_read is not None else None


def hidden_columns(t: Table, rules: Rules) -> list[str]:
    """The columns no user sees: those the state schema marks `hidden` (../state_schema/README.md, 감추는 column),
    and those an A1 sentence of the earlier format hides (its read rule's `hidden`). The read rule's come first, in its
    order, so the script of a state spec in the earlier format is the one it was."""
    read = _read_rule(t, rules)
    out = list(read.hidden if read else [])
    return out + [c.name for c in t.columns if c.hidden and c.name not in out]


def _visible(t: Table, rules: Rules, app: str, base: str, names: list[str]) -> str | None:
    """The table's A1 condition, reading the full views (module docstring, What an access condition reads); None when it
    has none, and then no user sees a row."""
    read = _read_rule(t, rules)
    return _own_row(to_base(read.visible, app, FULL, names), t.name, base) if read else None


def _policies(t: Table, rules: Rules, app: str, base: str, group: str, names: list[str]) -> list[str]:
    """Row-level security from A1: the rows the user sees are the only rows the user's reads, changes and deletes
    reach. A write to a visible row then meets the access trigger, which refuses it with the sentence's id. The
    condition stands in the script as it was translated, in a comment, and in the policies as the planner is to read it
    (module docstring, What reading costs)."""
    q, g = f"{base_rel(base, t.name)}", ident(group)
    read, visible = _read_rule(t, rules), _visible(t, rules, app, base, names)
    vis = f"({_weighed(_once(visible), app)})" if visible else "(false)"
    return [f"-- {t.qualified}: the rows each user sees ({read.id if read else 'no A1'})",
            *(f"--   {line}" for line in (visible or "none").strip().splitlines()),
            f"ALTER TABLE {q} ENABLE ROW LEVEL SECURITY;",
            f"CREATE POLICY a1_select ON {q} FOR SELECT TO {g} USING {vis};",
            f"CREATE POLICY a1_insert ON {q} FOR INSERT TO {g} WITH CHECK (true);",
            f"CREATE POLICY a1_update ON {q} FOR UPDATE TO {g} USING {vis} WITH CHECK (true);",
            f"CREATE POLICY a1_delete ON {q} FOR DELETE TO {g} USING {vis};"]


def _read_back(t: Table, rules: Rules, app: str, base: str, writer: str) -> list[str]:
    """What lets a user's statement read the table and leave a row there that the user does not see (module docstring, the
    order of the state rules, 1), and refuses a RETURNING of such a row with what to do instead. The refusal names the A1
    sentence and not what it says, which the state documentation keeps from the agent too (agent_description.py)."""
    ops = {op for s in t.access_writes if (w := rules.write.get(s.id)) for op in w.ops}
    if not ops & {"insert", "update"}:
        return []
    who = f"{t.access_read.id}: " if t.access_read is not None else "no access sentence: "
    added = (f"{who}the user does not see the row of {t.qualified} that this statement adds, so RETURNING cannot give it. "
             "Leave RETURNING out, and read the row in a later statement if the user comes to see it.")
    changed = (f"{who}after this change the user no longer sees the row of {t.qualified}, so RETURNING cannot give it. Leave "
               "RETURNING out: the change itself is allowed.")
    return [f"-- {t.qualified}: rows the user writes and does not see",
            f"SELECT exoapp_sys.read_back({literal(base_rel(base, t.name))}, {literal(f'{ident(app)}.{ident(t.name)}')}, "
            f"{literal(writer)}, {literal(added)}, {literal(changed)});"]


def _once(condition: str) -> str:
    """The condition with me() and exoapp.now() each in a subquery of its own, which PostgreSQL runs once for the
    statement and not again for every row."""
    toks = [("ws", " ") if kind == "comment" else (kind, text) for kind, text in tokens(condition)]
    sig = [i for i, (kind, _) in enumerate(toks) if kind != "ws"]
    out = [text for _, text in toks]
    for k, i in enumerate(sig):
        if toks[i][0] != "word" or _word(toks[i]) not in ("me", "now"):
            continue
        if [_word(toks[j]) for j in sig[k + 1:k + 3]] != ["(", ")"]:
            continue
        first = i
        if k and _word(toks[sig[k - 1]]) == ".":
            if k < 2 or _word(toks[sig[k - 2]]) != "exoapp":  # another schema's function
                continue
            first = sig[k - 2]
        out[first:sig[k + 2] + 1] = [f"(SELECT exoapp.{_word(toks[i])}())"] + [""] * (sig[k + 2] - first)
    return "".join(out).strip()


def _conjuncts(condition: str) -> list[str]:
    """The parts of the condition that a top-level AND joins; the whole condition when an OR or a BETWEEN stands beside
    them, whose parts are not to be told apart so easily."""
    toks = tokens(condition)
    parts, depth = [[]], 0
    for kind, text in toks:
        word = text.lower() if kind == "word" else text
        if word in ("(", "[", "case"):
            depth += 1
        elif word in (")", "]", "end"):
            depth -= 1
        elif kind == "word" and depth == 0 and word in ("or", "between"):
            return [condition]
        elif kind == "word" and depth == 0 and word == "and":
            parts.append([])
            continue
        parts[-1].append(text)
    return ["".join(p).strip() for p in parts]


def _weighed(condition: str, app: str) -> str:
    """The condition with each part that reads other tables, itself or in a function of the app, written `(part)::integer
    <> 0`: true for the same rows, and to PostgreSQL's planner a comparison that few rows fail (a subquery is one that
    half of them fail, a function one that two thirds do)."""
    def reads(part: str) -> bool:
        words = [_word(t) for t in tokens(part) if t[0] not in ("ws", "comment")]
        return any(w in (FULL, app) and after == "." for w, after in zip(words, words[1:]))
    return " AND ".join(f"(({part})::integer <> 0)" if reads(part) else part for part in _conjuncts(condition))


def _own_row(condition: str, name: str, base: str) -> str:
    """An A1 condition as its policy reads it: the policy's table is known by its own name, so a condition that
    names the row by the state spec's name of a table in another schema (playlist__playlist.id for the table
    playlist.playlist) names it by the table's (playlist.id). A condition that also reads that table without an
    alias (its full view, which the subquery then knows as playlist__playlist) is left as it is: a name there may be
    the subquery's."""
    table = app_table(name, base_schemas(base))[1]
    if table == name:
        return condition
    for m in re.finditer(rf"\b{re.escape(FULL)}\.{re.escape(name)}\b(\s+(?:AS\s+)?([A-Za-z_]\w*))?", condition, re.I):
        if m.group(2) is None or m.group(2).lower() in NOT_ALIAS:
            return condition
    return re.sub(rf"(?<![\w.\"]){re.escape(name)}\.(?=[A-Za-z_\"])", f"{ident(table)}.", condition)


def _user_columns(t: Table, hidden: set[str]) -> list[str]:
    """The columns the user could ever set (set by includes user), shown in the agent's view, in table order."""
    return [c.name for c in t.columns if c.by_user and c.name not in hidden]


def _view(t: Table, rules: Rules, app: str, base: str, owner: str, group: str) -> list[str]:
    """The agent's table: a view over the full table without the hidden columns, run with the user's privileges (why it is
    no security_barrier view: module docstring, What reading costs);
    column privileges on the full table for the columns the user reads and sets. INSERT is granted on the columns
    some write sentence lets the user set; UPDATE on every user-set column and DELETE on the table whenever the table
    has a write sentence, so that the access trigger, not PostgreSQL's own privilege check, refuses an UPDATE or DELETE
    no sentence allows and names the sentences (and the column) in its refusal."""
    q, view, g = f"{base_rel(base, t.name)}", f"{ident(app)}.{ident(t.name)}", ident(group)
    hidden = set(hidden_columns(t, rules))
    shown = [c.name for c in t.columns if c.name not in hidden]
    out = [f"-- {t.qualified}: the agent's view and the columns the user reads and sets",
           f"GRANT SELECT ({', '.join(ident(c) for c in shown)}) ON {q} TO {g};"]
    privileges = ["SELECT"]
    insert_cols = _settable(t, rules, "insert")
    if insert_cols:
        out.append(f"GRANT INSERT ({', '.join(ident(c) for c in insert_cols)}) ON {q} TO {g};")
        privileges.append("INSERT")
    elif any((w := rules.write.get(s.id)) and w.ops.get("insert") is not None for s in t.access_writes):
        # a sentence lets the user add rows whose every column the app sets (wger_c2n's exercises_variation, "Every user
        # adds groups.", 2026-12-04): INSERT ... DEFAULT VALUES names no column, so it needs INSERT on the table
        out.append(f"GRANT INSERT ON {q} TO {g};")
        privileges.append("INSERT")
    if t.access_writes:
        update_cols = _user_columns(t, hidden)
        if update_cols:
            out.append(f"GRANT UPDATE ({', '.join(ident(c) for c in update_cols)}) ON {q} TO {g};")
            privileges.append("UPDATE")
        out.append(f"GRANT DELETE ON {q} TO {g};")
        privileges.append("DELETE")
    out += [f"CREATE VIEW {view} WITH (security_invoker = true) AS SELECT "
            f"{', '.join(ident(c) for c in shown)} FROM {q};",
            f"ALTER VIEW {view} OWNER TO {ident(owner)};",
            f"GRANT {', '.join(privileges)} ON {view} TO {g};"]
    if "INSERT" in privileges:
        # a port's serial keys: the default of such a column takes the next number as the user who adds the row (an identity
        # column, as a new app has, takes it by itself)
        out.append("DO $seq$ DECLARE s regclass; BEGIN\n"
                   "  FOR s IN SELECT d.refobjid::regclass FROM pg_attrdef a JOIN pg_depend d ON d.classid = 'pg_attrdef'::regclass "
                   f"AND d.objid = a.oid AND d.refclassid = 'pg_class'::regclass WHERE a.adrelid = {literal(q)}::regclass\n"
                   "      UNION SELECT d.objid::regclass FROM pg_depend d WHERE d.classid = 'pg_class'::regclass "
                   f"AND d.refobjid = {literal(q)}::regclass AND d.deptype = 'a' LOOP\n"
                   "    CONTINUE WHEN (SELECT c.relkind FROM pg_class c WHERE c.oid = s) <> 'S';\n"
                   f"    EXECUTE format('GRANT USAGE ON SEQUENCE %s TO %I', s, {literal(group)});\n"
                   f"    GRANT EXECUTE ON FUNCTION pg_catalog.nextval(regclass) TO {g};\n"
                   "  END LOOP;\nEND $seq$;")
    return out


def _full_view(t: Table, rules: Rules, base: str, owner: str, group: str) -> list[str]:
    """The table as the access conditions read it: every row, read as the full table's owner (the view is not
    security_invoker, so row-level security does not filter it), with the agent's columns (no hidden column). The
    users hold SELECT on it for the policies' subqueries; with no USAGE on its schema, no statement of theirs can name
    it."""
    hidden = set(hidden_columns(t, rules))
    full = f"{FULL}.{ident(t.name)}"
    return [f"CREATE VIEW {full} AS SELECT {', '.join(ident(c.name) for c in t.columns if c.name not in hidden)} "
            f"FROM {base_rel(base, t.name)};",
            f"ALTER VIEW {full} OWNER TO {ident(owner)};",
            f"GRANT SELECT ON {full} TO {ident(group)};"]


def _access_trigger(t: Table, rules: Rules, app: str, base: str, owner: str, group: str,
                    names: list[str], trace: bool = False) -> list[str]:
    """The table's first BEFORE ROW trigger: a user's write passes when some write sentence allows it for that row,
    and is refused with the ids of the sentences for that operation otherwise. A sentence's conditions read the full
    views, every row (module docstring, What an access condition reads): the function is SECURITY DEFINER, owned by
    the full tables' owner, and a bare table name in a condition finds the full view first on its search_path. The
    trigger's WHEN clause lets only a user's write reach the function; the app's own writes (trigger bodies, the
    minimal code library, the server worker) run as the owner and skip it. A refusal names the sentences, and the
    column of an UPDATE, never a row's values."""
    fq = f"exoapp_sys.{ident('access_' + t.name)}"
    user_cols = _user_columns(t, set(hidden_columns(t, rules)))
    blocks = []
    for op, tg in (("insert", "INSERT"), ("update", "UPDATE"), ("delete", "DELETE")):
        allowed = []
        union = set(_settable(t, rules, op)) if op != "delete" else set()
        ids = []
        for s in t.access_writes:
            w = rules.write.get(s.id)
            spec = w.ops.get(op) if w else None
            if spec is None:
                continue
            ids.append(s.id)
            conds = [f"({to_base(spec.rows, app, FULL, names)})"]
            if op == "update":
                # every user-set column the sentence does not let the user set keeps its value (the user holds
                # UPDATE on all of them, _view)
                own = set(spec.columns) if spec.columns is not None else {c.name for c in t.columns if c.by_user}
                conds += [f"NEW.{ident(c)} IS NOT DISTINCT FROM OLD.{ident(c)}" for c in user_cols if c not in own]
            if spec.check:
                conds.append(f"({to_base(spec.check, app, FULL, names)})")
            back = "OLD" if op == "delete" else "NEW"
            if trace:  # every sentence looked at counts one; the one that allows the row counts a second
                allowed += [f"    -- {s.id}",
                            f"    IF {' AND '.join(conds)} THEN PERFORM exoapp_sys.tr_count({literal(s.id)}, 1, 1); "
                            f"RETURN {back}; END IF;",
                            f"    PERFORM exoapp_sys.tr_count({literal(s.id)}, 1, 0);"]
            else:
                allowed += [f"    -- {s.id}", f"    IF {' AND '.join(conds)} THEN RETURN {back}; END IF;"]
        verb = {"insert": "add", "update": "change", "delete": "delete"}[op]
        if ids:
            sentences = " ".join(f"{s.id}: {s.text.clean}" for s in t.access_writes if s.id in ids)
            message = f"{', '.join(ids)}: the user may not {verb} this row of {t.qualified}"
        else:
            sentences = " ".join(f"{s.id}: {s.text.clean}" for s in t.access_writes)
            message = f"no access sentence of {t.qualified} lets the user {verb} rows"
        named = []
        if op == "update" and ids:
            # the columns no sentence lets the user change: name them when the write changed one
            beyond = [c for c in user_cols if c not in union]
            if beyond:
                named = ["    exoapp_bad := '{}';"]
                named += [f"    IF NEW.{ident(c)} IS DISTINCT FROM OLD.{ident(c)} THEN exoapp_bad := exoapp_bad || "
                          f"{literal(c)}::text; END IF;" for c in beyond]
                named.append(
                    "    IF cardinality(exoapp_bad) > 0 THEN RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = "
                    f"{literal(', '.join(ids) + ': the user may not change ')} || array_to_string(exoapp_bad, ', ') || "
                    f"{literal(' of ' + t.qualified)}, DETAIL = {_detail(sentences, trace)}; END IF;")
        refuse = (f"    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = {literal(message)}, "
                  f"DETAIL = {_detail(sentences, trace)};")
        blocks.append(f"  {'IF' if not blocks else 'ELSIF'} TG_OP = '{tg}' THEN\n"
                      + "\n".join(allowed + named + [refuse]))
    body = "DECLARE exoapp_bad text[] := '{}';\nBEGIN\n" + "\n".join(blocks) + "\n  END IF;\n  RETURN NULL;\nEND"
    # A user's write only: inside the SECURITY DEFINER function current_user is the owner, so the WHEN clause, which
    # runs before the function takes the owner's identity, tells a user's write from the app's own
    return [f"-- {t.qualified} access: {', '.join(s.id for s in t.access_writes)}",
            f"CREATE FUNCTION {fq}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
            f"SET search_path = exoapp, pg_catalog, {FULL}, {ident(app)} AS {dollar(body)};",
            f"ALTER FUNCTION {fq}() OWNER TO {ident(owner)};",
            f"CREATE TRIGGER a0_access BEFORE INSERT OR UPDATE OR DELETE ON {base_rel(base, t.name)} "
            f"FOR EACH ROW WHEN (pg_catalog.pg_has_role(current_user, {literal(group)}, 'MEMBER')) "
            f"EXECUTE FUNCTION {fq}();"]


def database_zone_sql(schema: StateSchema) -> str:
    """The statement that makes every later session of the current database run in the state spec's time zone (for
    a zone per user, the zone of a user without one). A database copied from a template does not keep the template's
    settings, so whoever copies one runs this in the copy too (rule_checker.py, runtime_tester.py)."""
    zone = schema.time_zone
    if zone is None:
        return ""
    return (f"DO $tz$ BEGIN EXECUTE format('ALTER DATABASE %I SET timezone = %L', current_database(), "
            f"{literal(zone.name)}); END $tz$;")


# The views over row-level security look far more expensive to the planner than they are. With JIT on, PostgreSQL compiles
# every query that looks expensive before it runs it: 0.5 to 4 seconds for reads of a few milliseconds. And it takes a
# page read out of order for four times as slow as one in order, which was so on disks that turn; 1.1 is what fits the
# solid-state disks and the memory that a database of today is read from.
PLANNER = {"jit": "off", "random_page_cost": "1.1"}


# A text of more than some 2,000 bytes is kept compressed. With lz4 PostgreSQL reads and writes it several times as fast as with
# its own older method, and it takes about as much room; it is there in the usual builds of PostgreSQL, not in all.
COMPRESSION = ("IF EXISTS (SELECT 1 FROM pg_settings WHERE name = 'default_toast_compression' AND 'lz4' = ANY (enumvals)) THEN "
               "EXECUTE format('ALTER DATABASE %I SET default_toast_compression = lz4', current_database()); END IF;")


# Where a whole number is to be stored, PostgreSQL rounds one with a fraction before any rule can see it: 2.5 becomes 3, and as a
# parameter of a client, a double precision, 2. These statements have it refuse such a number and say which it is. They put a
# question into PostgreSQL's own cast, the one place where the number still has its fraction: a cast's function that takes three
# arguments is told in the third whether the statement itself says that it wants the cast, so x::bigint, CAST and round(x) do what
# they did. Everything that stores a number in such a place goes that way: a statement's literal or parameter, a trigger's NEW
# and a PL/pgSQL variable. The functions have a schema of their own, which no upgrade takes away (upgrade.py), for pg_cast would be
# left with functions that are gone. pg_cast is PostgreSQL's own and comes with a copy of the database, but is in no dump.
WHOLE = "exoapp_whole"


def _whole_numbers() -> list[str]:
    out = [f"CREATE SCHEMA IF NOT EXISTS {WHOLE};", f"GRANT USAGE ON SCHEMA {WHOLE} TO PUBLIC;",
           f"CREATE OR REPLACE FUNCTION {WHOLE}.refuse(given text) RETURNS bigint LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE AS $f$ BEGIN "
           "RAISE EXCEPTION USING ERRCODE = '22P02', MESSAGE = pg_catalog.concat(given, ' is not a whole number, and only a whole number can stand there.'), "
           "HINT = 'If it is meant to be rounded, the statement has to say so: round(...).'; END $f$;"]
    for short, target in (("int2", "smallint"), ("int4", "integer"), ("int8", "bigint")):
        out += [f"CREATE OR REPLACE FUNCTION {WHOLE}.{short}(given {source}, typmod integer, said boolean) RETURNS {target} LANGUAGE sql "
                f"IMMUTABLE PARALLEL SAFE RETURN CASE WHEN said OR given IS NULL OR given OPERATOR(pg_catalog.=) pg_catalog.trunc(given) "
                f"THEN pg_catalog.{short}(given) ELSE {WHOLE}.refuse({shown}::pg_catalog.text)::{target} END;"
                for source, shown in (("numeric", "pg_catalog.trim_scale(given)"), ("double precision", "given"), ("real", "given"))]
    return out + ["UPDATE pg_catalog.pg_cast c SET castfunc = p.oid FROM pg_catalog.pg_proc p "
                  f"WHERE p.pronamespace = '{WHOLE}'::regnamespace AND p.pronargs = 3 AND c.castsource = p.proargtypes[0] "
                  "AND c.casttarget = p.prorettype AND c.castfunc <> p.oid;"]


def database_settings_sql(schema: StateSchema) -> str:
    """The statements that make every later session of the current database run as the framework means it to: in the state
    spec's time zone (database_zone_sql), with the settings above, and without rounding what is to be a whole number.
    PostgreSQL keeps these with the database, so a copy made from a template and a restored dump need them again."""
    sets = " ".join([f"EXECUTE format('ALTER DATABASE %I SET {name} = %L', current_database(), {literal(value)});"
                     for name, value in PLANNER.items()] + [COMPRESSION])
    return "\n".join(x for x in (database_zone_sql(schema), f"DO $set$ BEGIN {sets} END $set$;", *_whole_numbers()) if x)


def _database_settings(schema: StateSchema) -> list[str]:
    return ["-- what every session of this database runs with: the state spec's time zone (**Time zone**) and the "
            "planner's settings", database_settings_sql(schema)]


def _zone_function(schema: StateSchema, base: str, owner: str, group: str) -> list[str]:
    """exoapp.zone(): the time zone of the user whose statement runs. With a zone per user, the column of that user's
    row (agent_interface.py sets each transaction's zone from it, and rule_checker.py each example's); else the app's
    zone."""
    zone = schema.time_zone
    if zone is None:
        return []
    if zone.per_user:
        body = (f"SELECT coalesce((SELECT nullif({ident(zone.column)}, '') FROM {base_rel(base, zone.table)} "
                f"WHERE {ident(zone.user_column)}::text = exoapp.me()::text LIMIT 1), {literal(zone.name)})")
    else:
        body = f"SELECT {literal(zone.name)}::text"
    return [f"-- whose time zone a statement runs in ({'per user, ' + zone.table + '.' + zone.column if zone.per_user else zone.name})",
            f"CREATE FUNCTION exoapp.zone() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER "
            f"SET search_path = exoapp, pg_catalog AS {dollar(body)};",
            f"ALTER FUNCTION exoapp.zone() OWNER TO {ident(owner)};",
            "REVOKE EXECUTE ON FUNCTION exoapp.zone() FROM PUBLIC;",
            f"GRANT EXECUTE ON FUNCTION exoapp.zone() TO {ident(group)}, {ident(owner)};"]


def _owner_trigger(t: Table, base: str, owner: str, group: str, trace: bool = False) -> list[str]:
    """**Owner**: a user's new row gets that user (me()) in the declared column, before any other trigger of the
    table (a00 sorts before a0_access), so the access conditions and the app's triggers see it. Only a user's write:
    the app's own writes set the column themselves. The column is set by the app, so a user's INSERT cannot name it
    (no INSERT privilege on it)."""
    fq = f"exoapp_sys.{ident('owner_' + t.name)}"
    body = f"BEGIN\n  NEW.{ident(t.owner)} := exoapp.me();\n  RETURN NEW;\nEND"
    return [f"-- {t.qualified}: **Owner** {t.owner}, the user who adds a row",
            f"CREATE FUNCTION {fq}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
            f"SET search_path = exoapp, pg_catalog AS {dollar(body)};",
            f"ALTER FUNCTION {fq}() OWNER TO {ident(owner)};",
            f"CREATE TRIGGER a00_owner BEFORE INSERT ON {base_rel(base, t.name)} FOR EACH ROW "
            f"WHEN (pg_catalog.pg_has_role(current_user, {literal(group)}, 'MEMBER')) EXECUTE FUNCTION {fq}();"] + (
        [f"CREATE TRIGGER {ident('a00_owner%')} BEFORE INSERT ON {base_rel(base, t.name)} FOR EACH ROW "
         f"EXECUTE FUNCTION exoapp_sys.tr_post({literal(t.qualified + '.Owner')});"] if trace else [])


def _stored_now(c: Column) -> tuple[str, str]:
    """The transaction's time (exoapp.now()) in a time column's stored form: (for a numeric column, for a text
    column). A timestamp or date column takes exoapp.now() itself (the session's zone makes a local time)."""
    t = c.time
    if t is not None and t.form in EPOCH_FORMS:
        epoch = ("(extract(epoch FROM exoapp.now()) * 1000)::bigint" if EPOCH_FORMS[t.form] == 1000
                 else "extract(epoch FROM exoapp.now())::bigint")
        return epoch, f"{epoch}::text"
    day = t is not None and t.kind == "day"
    if t is not None and "UTC" in t.form:
        text = ("to_char(exoapp.now() AT TIME ZONE 'UTC', 'YYYY-MM-DD')" if day
                else "to_char(exoapp.now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"')")
    else:
        text = "to_char(exoapp.now(), 'YYYY-MM-DD')" if day else "to_char(exoapp.now(), 'YYYY-MM-DD\"T\"HH24:MI:SS')"
    return "(extract(epoch FROM exoapp.now()) * 1000)::bigint", text


def _delete_conditions(t: Table, rules: Rules, app: str, names: list[str], row: str) -> list[tuple[str, str]]:
    """(sentence id, condition) of each write sentence that lets the user delete, on the row named `row` (the
    sentence's OLD), reading the full views as the access trigger does."""
    out = []
    for s in t.access_writes:
        w = rules.write.get(s.id)
        spec = w.ops.get("delete") if w else None
        if spec is None:
            continue
        conds = [f"({to_base(spec.rows, app, FULL, names)})"] + (
            [f"({to_base(spec.check, app, FULL, names)})"] if spec.check else [])
        out.append((s.id, re.sub(r"\bOLD\.", f"{row}.", " AND ".join(conds))))
    return out


def _soft_delete(t: Table, rules: Rules, app: str, base: str, owner: str, names: list[str],
                 trace: bool = False) -> list[str]:
    """**Delete**: a user's DELETE through the agent's view keeps the row and sets the declared column to the
    transaction's time, unless it is set already (a numeric column that an app keeps 0 in for "not deleted", as Tasks.org's
    epoch-millisecond `deleted` is, counts 0 as not set). It is an INSTEAD OF trigger on the view, so the DELETE counts every
    row it reached (a BEFORE trigger that skipped the delete would report DELETE 0, a silent zero that would hide the refusal
    from the agent), and it reaches only the rows the user sees (the view reads the full table as the user). Inside, as the
    owner, it applies the table's delete sentences to the full row, as the access trigger would, refusing with their
    ids; the UPDATE is the app's, so the app's triggers on that column run (a trigger about deleting such a row is an
    update of the column). The view's row identifies the full row by the table's primary key, which the agent's view
    must show; the time takes the column's stored form, read from the database's own type of it."""
    q, view = f"{base_rel(base, t.name)}", f"{ident(app)}.{ident(t.name)}"
    fq = f"exoapp_sys.{ident('delete_' + t.name)}"
    hidden = set(hidden_columns(t, rules))
    shown = [c.name for c in t.columns if c.name not in hidden]
    col = t.column(t.delete)
    numeric_now, text_now = _stored_now(col)
    allowed = _delete_conditions(t, rules, app, names, "exoapp_row")
    verb = f"{', '.join(i for i, _ in allowed)}: the user may not delete this row of {t.qualified}" if allowed else \
        f"no access sentence of {t.qualified} lets the user delete rows"
    sentences = " ".join(f"{s.id}: {s.text.clean}" for s in t.access_writes if not allowed or s.id in dict(allowed))
    checks = "\n".join(f"  -- {sid}\n  IF NOT exoapp_ok AND ({cond}) THEN exoapp_ok := true; END IF;"
                       for sid, cond in allowed)
    d = ident(t.delete)
    entered = f"  PERFORM exoapp_sys.tr_enter({literal(t.qualified + '.Delete')});\n" if trace else ""
    body = (f"DECLARE exoapp_row {q}%ROWTYPE; exoapp_ok boolean := false;\nBEGIN\n{entered}"
            f"  SELECT * INTO exoapp_row FROM {q} WHERE {{pk}};\n"
            "  IF NOT FOUND THEN RETURN NULL; END IF;\n"
            f"{checks}\n"
            f"  IF NOT exoapp_ok THEN\n    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = {literal(verb)}, "
            f"DETAIL = {literal(sentences)};\n  END IF;\n"
            f"  UPDATE {q} SET {d} = {{now}} WHERE {{pk}} AND {{unset}};\n"
            "  RETURN OLD;\nEND")
    create = (f"CREATE FUNCTION {fq}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
              f"SET search_path = exoapp, pg_catalog, {FULL}, {ident(app)} AS {dollar(body)}")
    shown_array = "ARRAY[" + ", ".join(literal(c) for c in shown) + "]::text[]"
    return [f"-- {t.qualified}: **Delete** {t.delete}, a user's delete keeps the row and sets it",
            "DO $soft$\nDECLARE pk text; missing text; ty text; now_sql text; unset_sql text;\nBEGIN\n"
            "  SELECT string_agg(format('%I = OLD.%I', a.attname, a.attname), ' AND ' ORDER BY k.n),\n"
            f"         string_agg(a.attname::text, ', ') FILTER (WHERE NOT a.attname::text = ANY ({shown_array}))\n"
            "    INTO pk, missing\n"
            "    FROM pg_index i CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(attnum, n)\n"
            "    JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum\n"
            f"   WHERE i.indrelid = {literal(base_rel(base, t.name))}::regclass AND i.indisprimary;\n"
            f"  IF pk IS NULL THEN RAISE EXCEPTION {literal(t.qualified + ': **Delete** needs the table to have a primary key')}; END IF;\n"
            f"  IF missing IS NOT NULL THEN RAISE EXCEPTION '%', {literal(t.qualified + ': **Delete** needs the primary key in the agent view, and A1 hides ')} || missing; END IF;\n"
            "  SELECT format_type(a.atttypid, a.atttypmod) INTO ty FROM pg_attribute a\n"
            f"   WHERE a.attrelid = {literal(base_rel(base, t.name))}::regclass AND a.attname = {literal(t.delete)};\n"
            "  now_sql := CASE WHEN ty LIKE 'timestamp%' OR ty = 'date' THEN 'exoapp.now()'\n"
            f"                 WHEN ty IN ('smallint', 'integer', 'bigint', 'numeric', 'real', 'double precision') THEN {literal(numeric_now)}\n"
            f"                 ELSE {literal(text_now)} END;\n"
            f"  unset_sql := CASE WHEN ty IN ('smallint', 'integer', 'bigint', 'numeric', 'real', 'double precision')\n"
            f"                    THEN {literal(f'({d} IS NULL OR {d} = 0)')} ELSE {literal(f'{d} IS NULL')} END;\n"
            f"  EXECUTE replace(replace(replace({literal(create)}, '{{pk}}', pk), '{{now}}', now_sql), '{{unset}}', unset_sql);\n"
            "END $soft$;",
            f"ALTER FUNCTION {fq}() OWNER TO {ident(owner)};",
            f"CREATE TRIGGER d0_delete INSTEAD OF DELETE ON {view} FOR EACH ROW EXECUTE FUNCTION {fq}();"]


def _app_triggers(t: Table, rules: Rules, app: str, base: str, owner: str, names: list[str],
                  trace: bool = False) -> list[str]:
    out = []
    for s in t.triggers:
        for i, p in enumerate(rules.triggers[s.id].parts, 1):
            if p.timing == "commit":
                out += _commit_part(s, i, p, app, base, owner, names, trace)
                continue
            fname = f"t_{_name(s.id)}_{i}"
            fq = f"exoapp_sys.{ident(fname)}"
            tail = ("  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;\n  RETURN NEW;" if p.timing == "before"
                    else "  RETURN NULL;")
            entered = f"  PERFORM exoapp_sys.tr_enter({literal(f'{s.id}#{i}')});\n" if trace else ""
            body = f"BEGIN\n{entered}{to_base(p.body.strip(), app, base, names)}\n{tail}\nEND"
            events = []
            for e in sorted(set(p.events), key=OPS.index):
                ev = e.upper()
                if e == "update" and p.of:
                    ev += " OF " + ", ".join(ident(c) for c in p.of)
                events.append(ev)
            when = f" WHEN ({clock_sql(p.when)})" if p.when else ""
            tname = fname
            if trace:
                # Three triggers of one name stem, in this order (a trigger name sorts by its characters, and '!' < '$' <
                # '%' < every digit and letter): a twin without the WHEN that counts the row as looked at, the part
                # itself, and, for a BEFORE part, one that names the columns the part changed.
                key = literal(f"{s.id}#{i}")
                row_on = f"ON {base_rel(base, t.name)} FOR EACH ROW"
                out += [f"-- {s.id} part {i}: the twin that counts the rows it looks at (the part's WHEN is not on it)",
                        f"CREATE TRIGGER {ident(fname + '!')} {p.timing.upper()} {' OR '.join(events)} {row_on} "
                        f"EXECUTE FUNCTION exoapp_sys.tr_look({key});"]
                if p.timing == "before":
                    tname = fname + "$"
            out += [f"-- {s.id} part {i}: {s.text.clean}",
                    f"CREATE FUNCTION {fq}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
                    f"SET search_path = exoapp, pg_catalog, {base_path(base)} AS {dollar(body)};",
                    f"ALTER FUNCTION {fq}() OWNER TO {ident(owner)};",
                    f"CREATE TRIGGER {ident(tname)} {p.timing.upper()} {' OR '.join(events)} ON "
                    f"{base_rel(base, t.name)} FOR EACH ROW{when} EXECUTE FUNCTION {fq}();"]
            if trace and p.timing == "before":
                out.append(f"CREATE TRIGGER {ident(fname + '%')} BEFORE {' OR '.join(events)} ON "
                           f"{base_rel(base, t.name)} FOR EACH ROW "
                           f"EXECUTE FUNCTION exoapp_sys.tr_post({literal(f'{s.id}#{i}')});")
    return out


def _commit_part(s: Any, i: int, p: TriggerPart, app: str, base: str, owner: str, names: list[str],
                 trace: bool = False) -> list[str]:
    """A trigger run at COMMIT: its body as a function of the unit (exoapp_sys.k_<rule>_<i>(exoapp_unit text)), and on
    each table its units come from an AFTER ROW trigger (u_<rule>_<i>_<j>) that queues the row's unit (exoapp.cu). The
    deferred check runs every queued unit once before it checks the constraints (_core, unit_drain), and each such
    table gets that check too (exoapp_sys.unit_tables, install_checks)."""
    kname = f"k_{_name(s.id)}_{i}"
    kq = f"exoapp_sys.{ident(kname)}"
    entered = f"  PERFORM exoapp_sys.tr_enter({literal(f'{s.id}#{i}')});\n" if trace else ""
    body = f"BEGIN\n{entered}{to_base(p.body.strip(), app, base, names)}\nEND"
    out = [f"-- {s.id} part {i} (at COMMIT, once per unit): {s.text.clean}",
           f"CREATE FUNCTION {kq}(exoapp_unit text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER "
           f"SET search_path = exoapp, pg_catalog, {base_path(base)} AS {dollar(body)};",
           f"ALTER FUNCTION {kq}(text) OWNER TO {ident(owner)};",
           f"REVOKE EXECUTE ON FUNCTION {kq}(text) FROM PUBLIC;",
           f"INSERT INTO exoapp_sys.unit_bodies VALUES ({literal(kname)}, {literal(kq)}::regproc);"]
    for j, u in enumerate(p.units, 1):
        table = u.table.split(".", 1)[-1]
        uname = f"u_{_name(s.id)}_{i}_{j}"
        uq = f"exoapp_sys.{ident(uname)}"
        ubody = (f"DECLARE k text;\nBEGIN\n  k := ({to_base(u.key.strip(), app, base, names)})::text;\n"
                 f"  IF k IS NOT NULL THEN PERFORM exoapp_sys.unit_queue({literal(kname)}, k, {literal(s.id)}); END IF;\n"
                 "  RETURN NULL;\nEND")
        events = []
        for e in sorted(set(u.events), key=OPS.index):
            ev = e.upper()
            if e == "update" and u.of:
                ev += " OF " + ", ".join(ident(c) for c in u.of)
            events.append(ev)
        when = f" WHEN ({clock_sql(u.when)})" if u.when else ""
        q = f"{base_rel(base, table)}"
        out += [f"-- {s.id} part {i} unit {j}: a change of {app}.{table} queues its unit",
                f"CREATE FUNCTION {uq}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
                f"SET search_path = exoapp, pg_catalog, {base_path(base)} AS {dollar(ubody)};",
                f"ALTER FUNCTION {uq}() OWNER TO {ident(owner)};",
                f"CREATE TRIGGER {ident(uname)} AFTER {' OR '.join(events)} ON {q} FOR EACH ROW{when} "
                f"EXECUTE FUNCTION {uq}();",
                f"INSERT INTO exoapp_sys.unit_tables VALUES ({literal(base_rel(base, table))}::regclass) "
                "ON CONFLICT DO NOTHING;"]
        if trace:  # the row changes that could queue a unit, counted without the unit's WHEN
            out.append(f"CREATE TRIGGER {ident(uname + '!')} AFTER {' OR '.join(events)} ON {q} FOR EACH ROW "
                       f"EXECUTE FUNCTION exoapp_sys.tr_look({literal(f'{s.id}#{i}')});")
    return out


# ── the trace (emit(trace=True); module docstring, Trace) ─────────────────────────────────────────────────────────
def _detail(sentences: str, trace: bool) -> str:
    """An access refusal's DETAIL: the sentences, and with the trace on the counts and changes so far, after a line
    `exoapp-trace: ` (the agent interface takes them off before it shows the message)."""
    if not trace:
        return literal(sentences)
    return f"{literal(sentences)} || chr(10) || 'exoapp-trace: ' || exoapp_sys.tr_payload()"


def _trace_check_body(check_body: str) -> str:
    """The commit-time check with the trace: for each constraint it checked, how many rows break it (looked at) and how
    many newly break it (worked on, which refuse the COMMIT), and the counts and changes in a refusal's DETAIL."""
    out = check_body
    for old, new in (
        ("sel text;\nBEGIN", "sel text; n1 bigint;\nBEGIN"),
        ("INTO bad USING coalesce(nullif(current_setting('exoapp.v0_' || c.slot, true), ''), '[]')::jsonb, c.changed;\n",
         "INTO bad USING coalesce(nullif(current_setting('exoapp.v0_' || c.slot, true), ''), '[]')::jsonb, c.changed;\n"
         "    EXECUTE format('SELECT count(*) FROM %s', c.view) INTO n1;\n"
         "    PERFORM exoapp_sys.tr_count(c.id, n1::integer, coalesce(cardinality(bad), 0));\n"),
        ("DETAIL = 'rows newly breaking it: ' || array_to_string(details, '; ');",
         "DETAIL = 'rows newly breaking it: ' || array_to_string(details, '; ')\n"
         "                 || chr(10) || 'exoapp-trace: ' || exoapp_sys.tr_payload();")):
        assert out.count(old) == 1, old
        out = out.replace(old, new)
    return out


def _trace_core(owner: str) -> list[str]:
    """The functions of the trace. The counts, the writers and the changes are in transaction-local settings, so a
    rollback takes them (the agent interface reads them after every statement, trace.py); every function runs as the
    owner, the only role that may call set_config."""
    o = ident(owner)
    sec = "LANGUAGE plpgsql SECURITY DEFINER SET search_path = exoapp, pg_catalog AS "
    count = """
DECLARE c jsonb := coalesce(nullif(current_setting('exoapp.trc', true), ''), '{}')::jsonb;
  e jsonb;
BEGIN
  e := coalesce(c -> k, '{"n": 0, "seen": 0, "did": 0}'::jsonb);
  PERFORM set_config('exoapp.trc', jsonb_set(c, ARRAY[k], jsonb_build_object(
    'n', (e ->> 'n')::integer + 1, 'seen', (e ->> 'seen')::integer + s,
    'did', (e ->> 'did')::integer + d))::text, true);
END"""
    enter = """
BEGIN
  PERFORM exoapp_sys.tr_count(k, 0, 1);
  PERFORM set_config('exoapp.trk', jsonb_set(coalesce(nullif(current_setting('exoapp.trk', true), ''), '{}')::jsonb,
                                             ARRAY[pg_trigger_depth()::text], to_jsonb(k))::text, true);
END"""
    look = """
BEGIN
  PERFORM exoapp_sys.tr_count(TG_ARGV[0], 1, 0);
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END"""
    pre = """
DECLARE d text := pg_trigger_depth()::text;
  b jsonb := coalesce(nullif(current_setting('exoapp.trb', true), ''), '{}')::jsonb;
BEGIN
  PERFORM set_config('exoapp.trs', jsonb_set(coalesce(nullif(current_setting('exoapp.trs', true), ''), '{}')::jsonb,
                                             ARRAY[d], to_jsonb(NEW))::text, true);
  IF b ? d THEN PERFORM set_config('exoapp.trb', (b - d)::text, true); END IF;
  RETURN NEW;
END"""
    post = """
DECLARE d text := pg_trigger_depth()::text;
  snaps jsonb := coalesce(nullif(current_setting('exoapp.trs', true), ''), '{}')::jsonb;
  img jsonb := to_jsonb(NEW);
  b jsonb; changed jsonb := '{}'::jsonb; e record;
BEGIN
  IF snaps ? d THEN
    FOR e IN SELECT j.key FROM jsonb_each(img) j LOOP
      IF img -> e.key IS DISTINCT FROM snaps -> d -> e.key THEN
        changed := changed || jsonb_build_object(e.key, TG_ARGV[0]);
      END IF;
    END LOOP;
    IF changed <> '{}'::jsonb THEN
      b := coalesce(nullif(current_setting('exoapp.trb', true), ''), '{}')::jsonb;
      PERFORM set_config('exoapp.trb', jsonb_set(b, ARRAY[d], coalesce(b -> d, '{}'::jsonb) || changed)::text, true);
    END IF;
  END IF;
  PERFORM set_config('exoapp.trs', jsonb_set(snaps, ARRAY[d], img)::text, true);
  RETURN NEW;
END"""
    row = """
DECLARE d integer := pg_trigger_depth();
  hid text[] := ARRAY(SELECT jsonb_array_elements_text(TG_ARGV[1]::jsonb));
  o jsonb; n jsonb; w text; b jsonb; cols jsonb;
BEGIN
  o := CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE to_jsonb(OLD) END;
  n := CASE WHEN TG_OP = 'DELETE' THEN NULL ELSE to_jsonb(NEW) END;
  IF TG_OP = 'UPDATE' AND o = n THEN RETURN NULL; END IF;
  w := CASE WHEN d >= 2 THEN coalesce(nullif(current_setting('exoapp.trk', true), ''), '{}')::jsonb ->> (d - 1)::text
            ELSE NULL END;
  b := coalesce(nullif(current_setting('exoapp.trb', true), ''), '{}')::jsonb;
  cols := b -> d::text;
  IF cols IS NOT NULL THEN PERFORM set_config('exoapp.trb', (b - d::text)::text, true); END IF;
  PERFORM set_config('exoapp.trw', (coalesce(nullif(current_setting('exoapp.trw', true), ''), '[]')::jsonb
    || jsonb_build_array(jsonb_build_object(
         'table', TG_ARGV[0], 'op', lower(TG_OP), 'old', o - hid, 'new', n - hid,
         'writer', coalesce(w, 'statement'), 'cols', coalesce(cols, '{}'::jsonb) - hid)))::text, true);
  RETURN NULL;
END"""
    payload = """
SELECT jsonb_build_object('counts', coalesce(nullif(current_setting('exoapp.trc', true), ''), '{}')::jsonb,
                          'changes', coalesce(nullif(current_setting('exoapp.trw', true), ''), '[]')::jsonb)::text"""
    out = ["-- the trace (module docstring, Trace): counts per rule, row changes, who wrote them",
           "CREATE FUNCTION exoapp_sys.tr_count(k text, s integer, d integer) RETURNS void " + sec + dollar(count) + ";",
           "CREATE FUNCTION exoapp_sys.tr_enter(k text) RETURNS void " + sec + dollar(enter) + ";",
           "CREATE FUNCTION exoapp_sys.tr_look() RETURNS trigger " + sec + dollar(look) + ";",
           "CREATE FUNCTION exoapp_sys.tr_pre() RETURNS trigger " + sec + dollar(pre) + ";",
           "CREATE FUNCTION exoapp_sys.tr_post() RETURNS trigger " + sec + dollar(post) + ";",
           "CREATE FUNCTION exoapp_sys.tr_row() RETURNS trigger " + sec + dollar(row) + ";",
           "CREATE FUNCTION exoapp_sys.tr_payload() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER "
           "SET search_path = exoapp, pg_catalog AS " + dollar(payload) + ";"]
    for sig in ("tr_count(text, integer, integer)", "tr_enter(text)", "tr_look()", "tr_pre()", "tr_post()",
                "tr_row()", "tr_payload()"):
        out.append(f"ALTER FUNCTION exoapp_sys.{sig} OWNER TO {o};")
    out.append("REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA exoapp_sys FROM PUBLIC;")
    return out


def _trace_table(t: Table, rules: Rules, base: str) -> list[str]:
    """The triggers of the trace on one table: before the BEFORE triggers, the row as it is (when a BEFORE trigger may
    change it), and after the row is written, the change with who wrote it. a000_pre sorts before every other BEFORE
    trigger and a001_trace before every AFTER trigger of the app (a trigger name sorts by its characters), so an
    AFTER trigger's own writes come after the change that fired it."""
    q = base_rel(base, t.name)
    hidden = json.dumps(hidden_columns(t, rules))
    out = [f"-- {t.qualified}: the trace of its row changes"]
    if t.owner or any(p.timing == "before" for s in t.triggers for p in rules.triggers[s.id].parts):
        out.append(f"CREATE TRIGGER a000_pre BEFORE INSERT OR UPDATE ON {q} FOR EACH ROW "
                   "EXECUTE FUNCTION exoapp_sys.tr_pre();")
    out.append(f"CREATE TRIGGER a001_trace AFTER INSERT OR UPDATE OR DELETE ON {q} FOR EACH ROW "
               f"EXECUTE FUNCTION exoapp_sys.tr_row({literal(t.name)}, {literal(hidden)});")
    return out


def queue_channel(app: str) -> str:
    """The NOTIFY channel on which a committed write to one of the app's queue tables is announced, the table's name as
    its payload: the agent interface sends it after the commit, server_worker.py listens on it."""
    return f"exoapp_queue_{re.sub(r'[^a-z0-9_]', '_', app.lower())}"[:63]


def _queues(schema: StateSchema, base: str, owner: str) -> list[str]:
    """The server worker's leases, and the trigger on each queue table a `· server` function follows."""
    queues = sorted({i.follows for i in schema.app_code if i.side == "server" and i.follows})
    if not queues:
        return []
    o = ident(owner)
    body = """
DECLARE q text := coalesce(current_setting('exoapp.q', true), '');
BEGIN
  IF NOT (TG_TABLE_NAME = ANY (string_to_array(q, ','))) THEN
    PERFORM set_config('exoapp.q', CASE WHEN q = '' THEN TG_TABLE_NAME ELSE q || ',' || TG_TABLE_NAME END, true);
  END IF;
  RETURN NULL;
END"""
    ends = """
DECLARE f text := 'lease_' || name; key text; moved text;
BEGIN
  SELECT string_agg(format('OLD.%I', a.attname), ', ' ORDER BY u.n),
         string_agg(format('OLD.%1$I IS DISTINCT FROM NEW.%1$I', a.attname), ' OR ') INTO key, moved
    FROM pg_index p CROSS JOIN LATERAL unnest(p.indkey::int2[]) WITH ORDINALITY u(att, n)
    JOIN pg_attribute a ON a.attrelid = p.indrelid AND a.attnum = u.att WHERE p.indrelid = t AND p.indisprimary;
  IF key IS NULL THEN RETURN; END IF;
  IF length(f) > 63 THEN f := left(f, 54) || '_' || left(md5(f), 8); END IF;
  EXECUTE format('CREATE FUNCTION exoapp_sys.%1$I() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog '
                 'AS %2$L; ALTER FUNCTION exoapp_sys.%1$I() OWNER TO %3$I; REVOKE EXECUTE ON FUNCTION exoapp_sys.%1$I() FROM PUBLIC',
                 f, format($body$
BEGIN
  IF TG_OP = 'TRUNCATE' THEN DELETE FROM exoapp_sys.queue_claims WHERE tbl = %1$L; DELETE FROM exoapp_sys.queue_parts WHERE tbl = %1$L;
  ELSE DELETE FROM exoapp_sys.queue_claims WHERE tbl = %1$L AND row_key = jsonb_build_array(%2$s)::text;
    DELETE FROM exoapp_sys.queue_parts WHERE tbl = %1$L AND row_key = jsonb_build_array(%2$s)::text; END IF;
  RETURN NULL;
END$body$, name, key), owner);
  EXECUTE format('CREATE TRIGGER q1_gone AFTER DELETE ON %1$s FOR EACH ROW EXECUTE FUNCTION exoapp_sys.%2$I(); '
                 'CREATE TRIGGER q2_gone AFTER UPDATE ON %1$s FOR EACH ROW WHEN (%3$s) EXECUTE FUNCTION exoapp_sys.%2$I(); '
                 'CREATE TRIGGER q3_gone AFTER TRUNCATE ON %1$s FOR EACH STATEMENT EXECUTE FUNCTION exoapp_sys.%2$I()', t, f, moved);
END"""
    out = ["-- the server worker (server_worker.py): its leases, and the queue tables a transaction wrote (exoapp.q)",
           "CREATE TABLE exoapp_sys.queue_claims (tbl text NOT NULL, row_key text NOT NULL, worker text NOT NULL, "
           "until timestamptz NOT NULL, PRIMARY KEY (tbl, row_key));",
           f"ALTER TABLE exoapp_sys.queue_claims OWNER TO {o};",
           "CREATE TABLE exoapp_sys.queue_parts (tbl text NOT NULL, row_key text NOT NULL, done integer NOT NULL, "
           "back text NOT NULL, PRIMARY KEY (tbl, row_key));  -- of an outcome that is written in parts",
           f"ALTER TABLE exoapp_sys.queue_parts OWNER TO {o};",
           "CREATE FUNCTION exoapp_sys.queue_note() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
           "SET search_path = exoapp, pg_catalog AS " + dollar(body) + ";",
           f"ALTER FUNCTION exoapp_sys.queue_note() OWNER TO {o};",
           "CREATE FUNCTION exoapp_sys.lease_ends(t regclass, name text, owner text) RETURNS void LANGUAGE plpgsql "
           "SET search_path = pg_catalog AS " + dollar(ends) + ";",
           "REVOKE EXECUTE ON FUNCTION exoapp_sys.lease_ends(regclass, text, text) FROM PUBLIC;"]
    for name in queues:
        followers = ", ".join(i.name for i in schema.app_code if i.side == "server" and i.follows == name)
        out += [f"-- {schema.name}.{name}: the queue of {followers}",
                f"CREATE TRIGGER q0_queue AFTER INSERT OR UPDATE ON {base_rel(base, name)} FOR EACH STATEMENT "
                "EXECUTE FUNCTION exoapp_sys.queue_note();",
                f"SELECT exoapp_sys.lease_ends({literal(base_rel(base, name))}, {literal(name)}, {literal(owner)});"]
    return out


def _written(schema: StateSchema, base: str, owner: str) -> list[str]:
    """What notes the tables a transaction wrote (module docstring, Written tables)."""
    body = """
DECLARE w text := coalesce(current_setting('exoapp.w', true), '');
BEGIN
  IF NOT (TG_ARGV[0] = ANY (string_to_array(w, ','))) THEN
    PERFORM set_config('exoapp.w', CASE WHEN w = '' THEN TG_ARGV[0] ELSE w || ',' || TG_ARGV[0] END, true);
  END IF;
  RETURN NULL;
END"""
    return ["-- the tables a transaction wrote (exoapp.w), which are told after its commit",
            "CREATE FUNCTION exoapp_sys.change_note() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
            "SET search_path = exoapp, pg_catalog AS " + dollar(body) + ";",
            f"ALTER FUNCTION exoapp_sys.change_note() OWNER TO {ident(owner)};"] + [
        f"CREATE TRIGGER w0_change AFTER INSERT OR UPDATE OR DELETE ON {base_rel(base, t.name)} FOR EACH ROW "
        f"EXECUTE FUNCTION exoapp_sys.change_note({literal(t.qualified)});" for t in schema.tables]


def _indexes(schema: StateSchema, rules: Rules, base: str, narrowed: list[narrow.Narrow]) -> list[str]:
    """The indexes that the rules, and the narrowed queries of the state constraints, look rows up by (module docstring,
    Indexes)."""
    app, reads = schema.name, []
    for t in schema.tables:
        if (r := _read_rule(t, rules)) is not None:
            reads.append(lookups(r.visible, schema, own=t.name, known_as=app_table(t.name, base_schemas(base))[1]))
    texts = [x for w in rules.write.values() for op in w.ops.values() for x in (op.rows, op.check) if x]
    texts += [x for r in rules.triggers.values() for p in r.parts for x in (p.body, *(u.key for u in p.units))]
    texts += [c.violations for c in rules.constraints.values()]
    reads += [lookups(x, schema) for x in texts]

    # the text columns that name things: keys and user ids, and whatever is compared with one of them
    names = {(t.name, c.name) for t in schema.tables for c in t.columns if c.key}
    pairs = {p for r in reads for p in r.pairs}
    names |= {a for a, b in pairs if b == "me"}
    while more := {x for a, b in pairs if b != "me" for x, y in ((a, b), (b, a)) if y in names} - names:
        names |= more

    wanted: set[tuple[str, tuple[str, ...], str]] = set()  # (table, the columns looked up by, the text column to hash or "")
    for table, by in {(x.table, x.columns) for r in reads for x in r.lookups} | {x for n in narrowed for x in n.lookups}:
        columns = [c for c in map(schema.table(table).column, sorted(by)) if c is not None]
        columns = [c for c in columns if c.type not in ("bool", "json", "blob")]  # two values tell few rows apart
        free = [c.name for c in columns if c.type == "text" and (table, c.name) not in names]
        if columns:
            wanted.add((table, tuple(c.name for c in columns), free[0] if free else ""))
        if free and (rest := tuple(c.name for c in columns if c.name not in free)):  # which tells the rows apart is not known
            wanted.add((table, rest, ""))
    if not wanted:
        return []
    rows = ",\n  ".join(f"({literal(base_rel(base, t))}, ARRAY[{', '.join(literal(c) for c in cs)}], {literal(free)})"
                        for t, cs, free in sorted(wanted))
    return ["-- the indexes that the rules look rows up by, where a key or an index does not do already",
            f"SELECT exoapp_sys.install_indexes(jsonb_agg(to_jsonb(v))) FROM (VALUES\n  {rows}) v(rel, cols, hashed);"]


def _constraints(schema: StateSchema, rules: Rules, app: str, base: str, owner: str, names: list[str],
                 narrowed: dict[str, narrow.Narrow | str]) -> list[str]:
    """The state constraints' views and what checks them; `narrowed` by id, and those that it has not are evaluated in full."""
    def here(sql: str) -> str:
        return to_base(sql, app, base, names)

    out = ["-- state constraints: each a view of the rows breaking it, checked at COMMIT"]
    keep: dict[str, set[str]] = {}
    every = [s for t in schema.tables for s in t.constraints] + list(schema.across)
    for s in every:
        c = rules.constraints[s.id]
        view = f"exoapp_sys.{ident('v_' + _name(s.id))}"
        extra = ", ".join(f"{literal(base + '.' + r.split('.')[-1])}::regclass" for r in c.reads)
        out += [f"-- {s.id}: {s.text.clean}",
                f"CREATE VIEW {view} AS SELECT q.ident::text AS ident FROM ({here(c.violations.strip().rstrip(';'))}) q;",
                f"ALTER VIEW {view} OWNER TO {ident(owner)};",
                f"INSERT INTO exoapp_sys.constraints (id, view, sentence, slot, extra_reads) VALUES ({literal(s.id)}, "
                f"{literal(view)}::regclass, {literal(s.text.clean)}, {literal(_name(s.id))}, "
                f"ARRAY[{extra}]::regclass[]);"]
        if (n := narrowed.get(s.id)) is None:
            continue
        facts: dict[str, Any] = {"why": n}
        if isinstance(n, narrow.Narrow):
            facts = {"name": "n_" + _name(s.id), "canonical": here(n.canonical),
                     "tables": {base_rel(base, t): k for t, k in n.tables.items()},
                     "branches": [{"sql": here(b.sql), "bare": here(b.bare), "tables": [base_rel(base, t) for t in b.tables],
                                   "ways": [{"sql": here(w.sql), "tables": [base_rel(base, t) for t in w.tables]}
                                            for w in b.ways],
                                   "subject": b.subject and [base_rel(base, b.subject[0]), b.subject[1]],
                                   "groups": b.groups} for b in n.branches]}
            for t, column in n.columns:
                keep.setdefault(base_rel(base, t), set()).add(column)
        out.append(f"SELECT exoapp_sys.narrow_down({literal(s.id)}, {literal(json.dumps(facts, ensure_ascii=False))}::jsonb);")
    out += ["-- what checks them, and which of them no row breaks now",
            f"SELECT exoapp_sys.install_checks({literal(json.dumps({t: sorted(cs) for t, cs in sorted(keep.items())}))}::jsonb);",
            "SELECT exoapp_sys.find_broken();"]
    return out


def tables_read(conn: Any, schema: StateSchema, base: str) -> dict[str, list[str]]:
    """Each state constraint's tables_read in a database emit has built (`conn` a connection that sees exoapp_sys, as
    the tables' owner or a superuser): the tables its check is put on, from exoapp_sys.constraints.reads (pg_depend
    plus the rule's reads), as <app>.<table> in the state schema's order. The state documentation lists the
    constraint under each of them (agent_description.constraints_on)."""
    schemas = base_schemas(base)
    rows = conn.execute(
        "SELECT k.id, array_agg(DISTINCT n.nspname::text || '.' || c.relname::text) FROM exoapp_sys.constraints k "
        "CROSS JOIN LATERAL unnest(k.reads) r(rel) JOIN pg_class c ON c.oid = r.rel "
        "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = ANY(%s) GROUP BY k.id",
        (schemas,)).fetchall()
    order = [t.name for t in schema.tables]
    out: dict[str, list[str]] = {}
    for rid, rels in rows:
        # back to the state spec's names: the default schema's tables as they are, another's as schema__table
        names = {rel.split(".", 1)[1] if rel.split(".", 1)[0] == schemas[0] else rel.replace(".", "__", 1)
                 for rel in rels}
        out[rid] = [f"{schema.name}.{n}" for n in order if n in names]
    return out


def role_name(app: str, user_id: str) -> str:
    """The login role of an app user: <app>_u_<id> when the id is plain, else with a short hash; at most 63 bytes."""
    slug = re.sub(r"[^a-z0-9_]", "_", str(user_id).lower())
    name = f"{app}_u_{slug}"
    if slug != str(user_id) or len(name) > 63:
        name = f"{app}_u_{slug[:40]}_{hashlib.sha256(str(user_id).encode()).hexdigest()[:8]}"
    return name[:63]


def writer_name(app: str) -> str:
    """The role in which the agent interface runs a statement that may leave a row which its user does not see."""
    return f"{app}_writer"


def grant_writer_sql(app: str, roles: str) -> str:
    """Let the logins that the query `roles` names become <app>_writer, where the app state has that role."""
    writer = writer_name(app)
    return (f"DO $w$ DECLARE r text; BEGIN\n  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {literal(writer)}) THEN\n"
            f"    FOR r IN {roles} LOOP\n"
            f"      IF NOT pg_has_role(r, {literal(writer)}, 'SET') THEN "
            f"EXECUTE format('GRANT {ident(writer)} TO %I WITH INHERIT FALSE', r); END IF;\n    END LOOP;\n  END IF;\nEND $w$;")


def user_sql(app: str, user_id: str, *, password: str | None = None) -> str:
    """The login role of one app user, in the <app>_user group, with the search_path that makes now() the app's
    clock and SERIALIZABLE as its default isolation, and the row that tells me() whose login it is. It may become
    <app>_writer (_read_back) and has nothing of that role until it does."""
    role = role_name(app, user_id)
    pw = f" PASSWORD {literal(password)}" if password else ""
    return "\n".join([
        f"DO $u$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {literal(role)}) THEN "
        f"CREATE ROLE {ident(role)} LOGIN{pw}; END IF; END $u$;",
        f"GRANT {ident(app + '_user')} TO {ident(role)};",
        grant_writer_sql(app, f"SELECT {literal(role)}"),
        "DO $s$ BEGIN\n"
        f"  EXECUTE format('ALTER ROLE %I IN DATABASE %I SET search_path = exoapp, pg_catalog, %I', "
        f"{literal(role)}, current_database(), {literal(app)});\n"
        f"  EXECUTE format('ALTER ROLE %I IN DATABASE %I SET default_transaction_isolation = %L', "
        f"{literal(role)}, current_database(), 'serializable');\nEND $s$;",
        f"INSERT INTO exoapp_sys.users (role_name, user_id) VALUES ({literal(role)}, {literal(str(user_id))}) "
        "ON CONFLICT (role_name) DO UPDATE SET user_id = EXCLUDED.user_id;",
    ]) + "\n"
