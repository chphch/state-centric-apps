"""The state before a request, rebuilt from the trace (the debugging process's second step re-runs rules on it, and the
rows A1 hides from a user are counted on it; ../debugging/README.md, sections trace and 과정).

    restore_before(admin_dsn, source_db, target_db, events, txn, schema, rules, base=, users=, copy=True, strict=False,
                   keep=())
        -> {"target", "request", "undone": {"transactions": n, "changes": m}, "mismatches": [...], "ok": bool}

It copies the live database (CREATE DATABASE ... TEMPLATE, which needs the source to have no other session: the
experiment's runner stops the server, or copies it with pg_dump and passes copy=False) and then undoes, newest first,
every change that committed after the request's transaction began: each committed transaction's row changes and each
server-side code run's, which the trace holds with the old and new row. A transaction that rolled back changed nothing
and is not undone. The copy's triggers are off while it is undone (session_replication_role = replica), so the app's
own triggers do not write again.

A change is undone only when the row is as the change left it: an insert's row is deleted when it still equals the
row that was inserted, an update puts the old row back when the row still equals the new one, a deleted row is put
back when no row has its key. A change whose row is not as expected is not undone and is listed in `mismatches` (strict
raises RewindError after the rest is done): the trace does not hold something that wrote the row, which is a finding of
its own (a write that bypassed the server, or a trace that started after the database did).

`keep` names, by their trace line, committed transactions' `end` events and `code` events whose changes are not undone:
with the request's own units kept, the copy is the state just after the request (the debugging process's step 1 lays
the checks on the states before and after it, ../debugging/README.md, section 확인).

What cannot be restored: a hidden column (A1) is not in the trace, so a row put back has it empty, and an updated row
keeps the hidden column it has now. Sequences are not rewound.
"""
from __future__ import annotations

import json
from collections.abc import Collection
from pathlib import Path
from typing import Any

from . import pg
from . import trace as tracing
from .schema import StateSchema


class RewindError(Exception):
    """A change the copy could not undo, all of them."""

    def __init__(self, mismatches: list[dict[str, Any]]):
        self.mismatches = mismatches
        super().__init__(f"{len(mismatches)} change(s) could not be undone:\n"
                         + "\n".join(f"  {m['txn']}: {m['problem']}" for m in mismatches))


def undo_plan(events: list[dict[str, Any]], txn: str,
              keep: Collection[int] = ()) -> list[tuple[str, list[dict[str, Any]]]]:
    """What committed after transaction `txn` began, oldest first: (the transaction's id or `code <function>`, its row
    changes in the order they were made). The request's own transaction is in it when it committed. An `end` or `code`
    event whose line is in `keep` is left out (module docstring)."""
    begin = next((e for e in events if e.get("kind") == "transaction" and e.get("phase") == "begin"
                  and e.get("txn") == txn), None)
    if begin is None:
        raise KeyError(f"no transaction {txn} in the trace")
    statements: dict[str, list[dict[str, Any]]] = {}
    for e in events:
        if e.get("kind") == "statement" and e.get("txn"):
            statements.setdefault(e["txn"], []).extend(e.get("changes") or [])
    plan = []
    for e in events:
        if e["line"] <= begin["line"] or e["line"] in keep:
            continue
        if e.get("kind") == "transaction" and e.get("phase") == "end" and e.get("committed"):
            plan.append((e["txn"], statements.get(e["txn"], []) + list((e.get("commit") or {}).get("changes") or [])))
        elif e.get("kind") == "code" and e.get("committed"):
            plan.append((f"code {e['function']}", list(e.get("changes") or [])))
    return plan


def restore_before(admin_dsn: str, source_db: str, target_db: str, events: list[dict[str, Any]] | str | Path,
                   txn: str, schema: StateSchema, rules: pg.Rules, *, base: str | None = None,
                   users: tuple[str, ...] | list[str] = (), copy: bool = True, strict: bool = False,
                   keep: Collection[int] = ()) -> dict[str, Any]:
    """The database `target_db` as `source_db` was before transaction `txn` began (module docstring). `admin_dsn` is a
    superuser's connection string; `users` are the app users whose login roles get their settings in the copy again
    (a role's per-database settings are not copied). With copy=False `target_db` already holds a copy of the source."""
    import psycopg  # noqa: PLC0415
    from psycopg.conninfo import make_conninfo  # noqa: PLC0415

    if not isinstance(events, list):
        events = tracing.read(events)
    plan = undo_plan(events, txn, keep)
    base = base or f"{schema.name}_app"
    if copy:
        with psycopg.connect(admin_dsn, autocommit=True) as c:
            c.execute(f"CREATE DATABASE {pg.ident(target_db)} TEMPLATE {pg.ident(source_db)}")
    mismatches: list[dict[str, Any]] = []
    undone = 0
    with psycopg.connect(make_conninfo(admin_dsn, dbname=target_db), autocommit=True) as c:
        zone = pg.database_zone_sql(schema)
        if zone:
            c.execute(zone)
        for u in users:
            c.execute(pg.user_sql(schema.name, str(u)))
        c.execute("SET session_replication_role = replica")
        keys: dict[str, list[str]] = {}
        for unit, changes in reversed(plan):
            for change in reversed(changes):
                problem = _undo(c, schema, rules, base, change, keys)
                if problem is None:
                    undone += 1
                else:
                    mismatches.append({"txn": unit, "change": change, "problem": problem})
    result = {"target": target_db, "request": txn,
              "undone": {"transactions": len(plan), "changes": undone}, "mismatches": mismatches,
              "ok": not mismatches}
    if strict and mismatches:
        raise RewindError(mismatches)
    return result


def _hidden(schema: StateSchema, rules: pg.Rules, table: str) -> list[str]:
    t = schema.table(table)
    read = pg._read_rule(t, rules) if t is not None else None
    return list(read.hidden if read else [])


def _key_columns(c: Any, rel: str, image: dict[str, Any], cache: dict[str, list[str]]) -> list[str]:
    """The primary key of the table when it has one, else every column of the image (a row is then its whole content)."""
    if rel not in cache:
        rows = c.execute(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey) "
            "WHERE i.indrelid = %s::regclass AND i.indisprimary ORDER BY array_position(i.indkey::int2[], a.attnum)",
            (rel,)).fetchall()
        cache[rel] = [r[0] for r in rows]
    return cache[rel] or list(image)


def _undo(c: Any, schema: StateSchema, rules: pg.Rules, base: str, change: dict[str, Any],
          keys: dict[str, list[str]]) -> str | None:
    """Undo one change on the copy; None when done, else why not."""
    table = change["table"].split(".", 1)[1]
    rel = pg.base_rel(base, table)
    hidden = _hidden(schema, rules, table)
    op, old, new = change["op"], change.get("old"), change.get("new")
    record = f"jsonb_populate_record(NULL::{rel}, %s::jsonb)"

    def current(image: dict[str, Any]) -> list[dict[str, Any]]:
        """The rows of the copy with the key of `image`, as the trace shows a row (hidden columns left out)."""
        cond = " AND ".join(f"t.{pg.ident(k)} IS NOT DISTINCT FROM n.{pg.ident(k)}"
                            for k in _key_columns(c, rel, image, keys))
        return [r[0] for r in c.execute(
            f"WITH n AS (SELECT * FROM {record}) SELECT to_jsonb(t) - %s::text[] FROM {rel} t, n WHERE {cond}",
            (json.dumps(image), hidden)).fetchall()]

    if op == "insert":
        rows = current(new)
        if rows != [new]:
            return f"the inserted row of {change['table']} is not as it was left: found {rows}, expected {[new]}"
        cond = " AND ".join(f"t.{pg.ident(k)} IS NOT DISTINCT FROM n.{pg.ident(k)}" for k in _key_columns(c, rel, new, keys))
        cur = c.execute(f"WITH n AS (SELECT * FROM {record}) DELETE FROM {rel} t USING n WHERE {cond}", (json.dumps(new),))
        return None if cur.rowcount == 1 else f"deleted {cur.rowcount} rows of {change['table']}, not 1"
    if op == "update":
        rows = current(new)
        if rows != [new]:
            return f"the updated row of {change['table']} is not as it was left: found {rows}, expected {[new]}"
        cond = " AND ".join(f"t.{pg.ident(k)} IS NOT DISTINCT FROM n.{pg.ident(k)}" for k in _key_columns(c, rel, new, keys))
        sets = ", ".join(f"{pg.ident(k)} = o.{pg.ident(k)}" for k in old)
        cur = c.execute(f"WITH n AS (SELECT * FROM {record}), o AS (SELECT * FROM {record}) "
                        f"UPDATE {rel} t SET {sets} FROM n, o WHERE {cond}", (json.dumps(new), json.dumps(old)))
        return None if cur.rowcount == 1 else f"updated {cur.rowcount} rows of {change['table']}, not 1"
    if op == "delete":
        if current(old):
            return f"a row with the key of the deleted row of {change['table']} exists"
        cols = ", ".join(pg.ident(k) for k in old)
        c.execute(f"INSERT INTO {rel} ({cols}) OVERRIDING SYSTEM VALUE SELECT {cols} FROM {record}", (json.dumps(old),))
        return None
    return f"unknown operation {op!r}"
