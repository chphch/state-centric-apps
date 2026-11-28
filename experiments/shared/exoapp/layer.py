"""The layer builder: a state schema and its compiled artifact made into the database an agent reads and writes
with SQL, in two modes:

    port    over an app's own SQLite database (a copy of it): every table of the app is renamed _base_<table>, a
            table or column the state schema has and the database lacks is added (runtime tables among them),
            and the app's foreign keys are kept by triggers on the _base_ tables (see below).
    new     a new app: each table is created as _base_<table> from the state schema.

Over each table of the state schema, in both modes, the same three names Tasks.org's hand-written layer has
(../../conversion/tasksorg/exoapp_tasksorg.py), so the pipeline's readers find what they read today:

    _exoapp_ms_<table>    the stored form: the rows the user's access lets them see (the compiled access's read
                          predicate), with the columns it shows, as the app stores them. Its INSTEAD OF triggers
                          take a write the way the app does: they refuse what the app does not take (the changes'
                          `takes` and `not_taken`, the columns the user does not set, the rules' checks, the
                          access's write predicate, a key's value form), fill what the app fills (the columns'
                          fills, the changes' values) and do what else the app does (the changes' effects). It
                          calls no function of ExoApp's, so a plain SQLite connection reads it.
    <table>               the agent's: the stored form with every time as the user's local text (timeforms.py),
                          whose INSTEAD OF triggers pass a write on to the stored form with its times in the stored
                          form, refusing a time the column does not take.
    _exoapp_rows_<table>  the agent's rows again, read-only (the name the H2 pipeline's folders give that view).

_exoapp_log records each row a write changed (seq, op, tbl, key, rid: the stored row's rowid), from which a
change returns {"rows_changed": n, "results": [{<key column>: <key>}, ...]}. _exoapp_runtime_log records every
change to a runtime table, the agent's or an effect's, which the runtime hands to the app code that follows that
table. _exoapp_meta keeps what the runtime needs (runtime.py): the zone, each table's key and time columns, the
agent's description (describe.py) and the app code's sources.

An effect writes the app's tables directly (their _base_ rows), so it does not run that table's own changes and
rules: a change's effects do all that the app does along with it (deleting a folder deletes its notes and their
timers), as the app's own code does.

Foreign keys. SQLite's own foreign key actions reach the authorizer with no trigger named, so a layer that keeps
the agent off the _base_ tables cannot leave them to SQLite (exoapp_tasksorg._remove says the same). The builder
writes each foreign key of the app's database as triggers on the _base_ tables instead: a row naming a row that
is not there is refused, and deleting or changing a named row does what the key's ON DELETE and ON UPDATE say
(CASCADE, SET NULL, SET DEFAULT, or a refusal for NO ACTION and RESTRICT). Connections keep SQLite's foreign key
enforcement off and recursive triggers on (runtime.py).

build() refuses, listing every problem, when [unverified] marks are left, a time column cannot be stored, the
compiled artifact is incomplete, stale, misshapen or not frozen, the app code is missing, or the SQL does not
compile: each statement of a trigger that SQLite refuses is named with the entry it came from.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import appcode, compiled, describe, sqltext, timeforms
from .schema import Column, KeyRow, StateSchema, Table, key_pattern_parts
from .schema import load as load_schema
from .sqltext import lit, q

BASE = "_base_"
STORED = "_exoapp_ms_"
ROWS = "_exoapp_rows_"
LOG = "_exoapp_log"
META = "_exoapp_meta"
RUNTIME_LOG = "_exoapp_runtime_log"
NEW_ROW = "_exoapp_new_"  # a table's row to be stored, then as stored, while a write runs (_stored_bodies)
OLD_ROW = "_exoapp_old_"  # a table's row before the write, for the columns its view does not show
TRACE = "_exoapp_trace"  # testing only (build(trace=True)): which change's effect wrote which column of which row
TRACE_MARK = "_exoapp_trace_mark"
FORMAT = "exoapp-layer/1"
RESERVED = ("sqlite_", BASE, "_exoapp_")
# The stored row being written: the log records it before the write (UPDATE, DELETE) or just after (INSERT), and
# compiled SQL writes only the _base_ tables, which log nothing, so the last log row is this trigger's own.
ROW = f"(SELECT rid FROM {q(LOG)} ORDER BY seq DESC LIMIT 1)"
_SQL_TYPES = {"text": "TEXT", "integer": "INTEGER", "real": "REAL", "bool": "INTEGER", "json": "TEXT", "blob": "BLOB"}
_CONSTANT = re.compile(r"\s*(-?\d+(\.\d+)?|'(?:[^']|'')*'|NULL)\s*\Z", re.I)
_BUILD_NOW = "2000-01-01 00:00:00"


class BuildError(Exception):
    """A layer that cannot be built; .problems lists every reason."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__(f"{len(problems)} problem(s) keep ExoApp from being built:\n" + "\n".join(problems))


@dataclass
class _Plan:
    """One table of the state schema as it is built."""
    t: Table
    s: compiled.TableSQL
    shown: list[Column]
    hidden: list[Column]
    key: list[str]  # the columns that name a row; empty: a row is matched by every column shown
    defaults: dict[str, str | None] = field(default_factory=dict)  # the storage's DEFAULT, by column
    base: list[dict[str, Any]] = field(default_factory=list)
    fks: list[dict[str, Any]] = field(default_factory=list)
    scratch: list[str] = field(default_factory=list)  # the CREATE TABLE of its scratch rows (_stored_bodies)
    # each link to a table whose read access leaves rows out: (columns, that table, its columns, its read predicate)
    links: list[tuple[list[str], str, list[str], str]] = field(default_factory=list)


def build_files(schema_path: Path | str, compiled_path: Path | str, out: Path | str, *, zone: str,
                source_db: Path | str | None = None, **options: Any) -> dict[str, Any]:
    """build() from the files: the state schema and its compiled artifact."""
    schema = load_schema(schema_path)
    return build(schema, compiled.load(compiled_path), out, zone=zone, source_db=source_db, **options)


def build(schema: StateSchema, art: dict[str, Any], out: Path | str, *, zone: str,
          source_db: Path | str | None = None, require_frozen: bool = True, blank_hidden: bool = True,
          allow_dangling: bool = False, allow_unverified: bool = False, trace: bool = False) -> dict[str, Any]:
    """The layer for `schema` written to `out`: over a copy of the app's database `source_db` (port), or new.
    `zone` is the user's time zone (an IANA name). Returns a report: the mode, the rows each table shows, the
    tables and columns ExoApp added, and the foreign keys it keeps. A draft (require_frozen=False, and
    allow_unverified for a schema with [unverified] marks left) is for trying, and its record says so; `trace`
    (testing.py) also records which change's effect writes which column (trace_overlaps)."""
    zone_info = ZoneInfo(zone)
    out = Path(out)
    problems: list[str] = []
    if schema.fragment:
        problems.append("a fragment (entries only) is not a whole state schema: it has no App code or Out of scope")
    if not allow_unverified:
        problems += [f"line {line}: [unverified: {what}] is left: resolve it, or move the sentence to Out of scope"
                     for line, what in schema.unverified()]
    for t in schema.tables:
        for c in t.columns:
            if c.time is not None:
                problems += [f"{t.qualified}.{c.name}: {p}" for p in timeforms.spec_problems(c.time.as_dict())]
    sources, code_problems = appcode.read_modules(schema)
    problems += code_problems
    signatures = appcode.functions(schema)
    app_tables: set[str] = set()
    if source_db is not None:
        app_tables = _source_tables(Path(source_db))
    problems += compiled.problems(schema, art, require_frozen=require_frozen,
                                  app_functions={n for n, _ in signatures}, tables=app_tables)
    if problems:
        raise BuildError(problems)
    sql = compiled.tables(schema, art)
    problems += _hidden_reports(sql)
    if problems:
        raise BuildError(problems)

    tmp = out.with_name(out.name + ".building")
    tmp.unlink(missing_ok=True)
    if source_db is not None:
        src = sqlite3.connect(f"{Path(source_db).resolve().as_uri()}?mode=ro", uri=True)
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
    con = sqlite3.connect(tmp)
    try:
        con.execute("PRAGMA foreign_keys = OFF")
        timeforms.register(con, zone=zone_info, now_utc=_BUILD_NOW, local=False)
        appcode.register(con, sources, signatures, zone_info)
        report = _build(con, schema, sql, mode="port" if source_db is not None else "new", zone=zone,
                        blank_hidden=blank_hidden, allow_dangling=allow_dangling, trace=trace)
        tables_meta = report.pop("_tables")
        meta = {
            "format": FORMAT, "mode": report["mode"], "draft": (not require_frozen) or allow_unverified or trace,
            "traced": trace,
            "app": schema.name, "title": schema.app,
            "version": schema.version, "zone": zone, "schema_sha256": schema.sha256,
            "compiled_sha256": compiled.sha256(art),
            "source_db_sha256": _file_sha256(Path(source_db)) if source_db is not None else None,
            "tables": tables_meta, "other_tables": report.pop("_other"),
            "description": describe.describe(schema, {t: sql[t].hidden for t in sql}, keys=_keys(tables_meta),
                                             links=_links(tables_meta, schema.name)),
            "app_code": sources, "functions": [list(f) for f in signatures],
        }
        con.executemany(f"INSERT INTO {q(META)} (key, value) VALUES (?, ?)",
                        [(k, json.dumps(v, ensure_ascii=False)) for k, v in meta.items()])
        con.commit()
    except BaseException:
        con.close()
        tmp.unlink(missing_ok=True)
        raise
    con.close()
    tmp.replace(out)
    return report


def _keys(tables_meta: dict[str, Any]) -> dict[str, list[str]]:
    """Each table's primary key columns, as its storage has them (the agent's docs mark them)."""
    return {t: [r["name"] for r in sorted(d["base"], key=lambda r: r["pk"]) if r["pk"]] for t, d in tables_meta.items()}


def _links(tables_meta: dict[str, Any], app: str) -> dict[str, dict[str, str]]:
    """Each column's foreign key in the storage, as "<app>.<table>.<column>" (the agent's docs give them)."""
    out: dict[str, dict[str, str]] = {}
    for t, d in tables_meta.items():
        for fk in d["fks"]:
            parent = fk["table"].removeprefix(BASE)
            for frm, to in zip(fk["from"], fk["to"], strict=True):
                out.setdefault(t, {})[frm] = f"{app}.{parent}.{to}"
    return out


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_tables(db: Path) -> set[str]:
    con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE "
                                          "'sqlite_%'")}
    finally:
        con.close()


def value_overlaps(sql: dict[str, compiled.TableSQL]) -> list[dict[str, Any]]:
    """Each column whose value two changes' effects give on one write ("values"), as a hint only: the layer keeps
    each change's value in force where it alone gives another value (_stored_bodies.composed), so the two clash
    only in a write where both do, which a traced build finds (trace_overlaps, testing.test's developer items)."""
    out = []
    for table, s in sql.items():
        by: dict[tuple[str, str], list[str]] = {}
        for e in s.effects:
            for column in e.values:
                ids = by.setdefault((e.op, column), [])
                if e.id not in ids:
                    ids.append(e.id)
        for (op, column), ids in by.items():
            if len(ids) > 1:
                out.append({"table": table, "column": column, "op": op, "changes": ids,
                            "problem": f"{table}.{column}: {' and '.join(ids)} all give its value on {op}; where more "
                                       f"than one is in force, {ids[-1]}'s (the last by id) is stored"})
    return out


def _hidden_reports(sql: dict[str, compiled.TableSQL]) -> list[str]:
    """A report names the rows a write changed to the agent, so it reads no column the access line hides. (A check may
    read one: it runs inside the layer and says only its own fixed message, never a value.)"""
    out = []
    for table, s in sql.items():
        hidden = {h.lower() for h in s.hidden}
        for e in s.effects:
            if e.report and hidden & {t.name.lower() for t in sqltext.tokens(e.report) if t.kind in ("word", "ident")}:
                out.append(f"{e.id}: its report reads a column {table}'s access line hides, and the agent reads a report")
    return out


def _raise(message: str, condition: str | None = None) -> str:
    return f"SELECT RAISE(ABORT, {lit(message)})" + (f" WHERE {condition};" if condition else ";")


def _sql_type(c: Column) -> str:
    if c.type == "time":
        return "INTEGER" if c.time is not None and c.time.form in timeforms.EPOCH_FORMS else "TEXT"
    return _SQL_TYPES[c.type]


def _constant_default(s: compiled.TableSQL, column: str) -> str | None:
    fill = s.fills.get(column)
    if fill is not None and fill.insert is not None and _CONSTANT.match(fill.insert):
        return fill.insert.strip()
    return None


def _create_base(con: sqlite3.Connection, t: Table, s: compiled.TableSQL) -> None:
    columns = []
    for c in t.columns:
        default = _constant_default(s, c.name)
        columns.append(f"{q(c.name)} {_sql_type(c)}" + (f" DEFAULT {default}" if default is not None else ""))
    if t.key_columns:
        columns.append(f"PRIMARY KEY ({', '.join(q(k) for k in t.key_columns)})")
    con.execute(f"CREATE TABLE {q(BASE + t.name)} ({', '.join(columns)})")


def _table_info(con: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    return [{"name": r[1], "type": r[2], "notnull": bool(r[3]), "default": r[4], "pk": r[5]}
            for r in con.execute(f"PRAGMA table_info({q(table)})")]


def _foreign_keys(con: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    """A base table's foreign keys: {"table" (the parent's base name), "from", "to", "on_update", "on_delete"}."""
    groups: dict[int, dict[str, Any]] = {}
    for fid, _, parent, frm, to, on_update, on_delete, _ in con.execute(f"PRAGMA foreign_key_list({q(table)})"):
        g = groups.setdefault(fid, {"table": parent, "from": [], "to": [], "on_update": on_update.upper(),
                                    "on_delete": on_delete.upper()})
        g["from"].append(frm)
        g["to"].append(to)
    out = []
    for g in groups.values():
        if any(x is None for x in g["to"]):  # REFERENCES parent with no column: the parent's primary key
            pk = sorted((r["pk"], r["name"]) for r in _table_info(con, g["table"]) if r["pk"])
            g["to"] = [name for _, name in pk]
        out.append(g)
    return out


def _shown_name(base: str, app: str) -> str:
    return f"{app}.{base[len(BASE):]}" if base.startswith(BASE) else f"{app}.{base}"


def _fk_triggers(con: sqlite3.Connection, tables: list[str], app: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Triggers on the _base_ tables that keep each foreign key, as SQLite would with its enforcement on."""
    out: list[str] = []
    keys: list[dict[str, Any]] = []
    defaults = {t: {r["name"]: r["default"] for r in _table_info(con, t)} for t in tables}
    for child in tables:
        for n, fk in enumerate(_foreign_keys(con, child)):
            parent, frm, to = fk["table"], fk["from"], fk["to"]
            if parent not in defaults:
                raise BuildError([f"{child}: a foreign key names {parent}, which is not a table of the app"])
            keys.append({"child": child, **fk})
            base = f"_exoapp_fk_{child}_{n}"
            pairs = " AND ".join(f"{q(t)} = NEW.{q(f)}" for f, t in zip(frm, to, strict=True))
            given = " AND ".join(f"NEW.{q(f)} IS NOT NULL" for f in frm)
            missing = f"{given} AND NOT EXISTS (SELECT 1 FROM {q(parent)} WHERE {pairs})"
            msg = (f"a link points to a row that is not there: {_shown_name(child, app)}."
                   f"{', '.join(frm)} names no row of {_shown_name(parent, app)}")
            out.append(f"CREATE TRIGGER {q(base + '_insert')} BEFORE INSERT ON {q(child)} FOR EACH ROW WHEN {missing} "
                       f"BEGIN {_raise(msg)} END")
            changed = " OR ".join(f"NEW.{q(f)} IS NOT OLD.{q(f)}" for f in frm)
            out.append(f"CREATE TRIGGER {q(base + '_update')} BEFORE UPDATE OF {', '.join(map(q, frm))} ON {q(child)} "
                       f"FOR EACH ROW WHEN ({changed}) AND {missing} BEGIN {_raise(msg)} END")
            named = " AND ".join(f"{q(f)} = OLD.{q(t)}" for f, t in zip(frm, to, strict=True))
            held = (f"{_shown_name(parent, app)}: rows of {_shown_name(child, app)} still name this row "
                    f"({', '.join(frm)})")
            for event, action in (("DELETE", fk["on_delete"]), ("UPDATE", fk["on_update"])):
                when = "" if event == "DELETE" else \
                    f" WHEN {' OR '.join(f'NEW.{q(t)} IS NOT OLD.{q(t)}' for t in to)}"
                of = "" if event == "DELETE" else f" OF {', '.join(map(q, to))}"
                name = q(f"{base}_parent_{event.lower()}")
                if action == "CASCADE":
                    body = (f"DELETE FROM {q(child)} WHERE {named};" if event == "DELETE" else
                            f"UPDATE {q(child)} SET {', '.join(f'{q(f)} = NEW.{q(t)}' for f, t in zip(frm, to, strict=True))} "
                            f"WHERE {named};")
                    out.append(f"CREATE TRIGGER {name} AFTER {event}{of} ON {q(parent)} FOR EACH ROW{when} BEGIN "
                               f"{body} END")
                elif action in ("SET NULL", "SET DEFAULT"):
                    value = {f: "NULL" if action == "SET NULL" else (defaults[child].get(f) or "NULL") for f in frm}
                    out.append(f"CREATE TRIGGER {name} AFTER {event}{of} ON {q(parent)} FOR EACH ROW{when} BEGIN "
                               f"UPDATE {q(child)} SET {', '.join(f'{q(f)} = {value[f]}' for f in frm)} WHERE "
                               f"{named}; END")
                else:  # NO ACTION, RESTRICT
                    exists = f"EXISTS (SELECT 1 FROM {q(child)} WHERE {named})"
                    cond = exists if event == "DELETE" else f"({when[6:]}) AND {exists}"
                    out.append(f"CREATE TRIGGER {name} BEFORE {event}{of} ON {q(parent)} FOR EACH ROW WHEN {cond} "
                               f"BEGIN {_raise(held)} END")
    return out, keys


def _build(con: sqlite3.Connection, schema: StateSchema, sql: dict[str, compiled.TableSQL], *, mode: str, zone: str,
           blank_hidden: bool, allow_dangling: bool, trace: bool = False) -> dict[str, Any]:
    app = schema.name
    problems: list[str] = []
    created: list[str] = []
    added: list[str] = []
    existing = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE "
                                          "'sqlite_%' ORDER BY name")]
    others = [r for r in con.execute("SELECT type, name FROM sqlite_master WHERE type IN ('view', 'trigger')")]
    if mode == "port":
        if any(n.startswith(RESERVED) for n in existing):
            raise BuildError(["the database already holds an ExoApp layer (_base_ or _exoapp_ tables): port the "
                              "app's own database"])
        names = {t.name for t in schema.tables} | {STORED + t.name for t in schema.tables} | \
            {ROWS + t.name for t in schema.tables}
        clash = sorted(n for _, n in others if n in names)
        if clash:
            raise BuildError([f"the app's database already has views or triggers named {clash}"])
        for t in schema.tables:
            if t.name in existing:
                ddl = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                                  (t.name,)).fetchone()[0] or ""
                if re.search(r"\bWITHOUT\s+ROWID\b", ddl, re.I):
                    problems.append(f"{t.qualified}: a WITHOUT ROWID table; the layer names rows by their rowid")
        if problems:
            raise BuildError(problems)
        for name in existing:
            con.execute(f"ALTER TABLE {q(name)} RENAME TO {q(BASE + name)}")
    for t in schema.tables:
        if t.name not in existing:
            _create_base(con, t, sql[t.name])
            created.append(t.qualified)
            continue
        have = {r["name"] for r in _table_info(con, BASE + t.name)}
        for c in t.columns:
            if c.name not in have:
                default = _constant_default(sql[t.name], c.name)
                con.execute(f"ALTER TABLE {q(BASE + t.name)} ADD COLUMN {q(c.name)} {_sql_type(c)}"
                            + (f" DEFAULT {default}" if default is not None else ""))
                added.append(f"{t.qualified}.{c.name}")
    base_tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE "
                                             "'\\_base\\_%' ESCAPE '\\' ORDER BY name")]
    if mode == "port":
        dangling = con.execute("PRAGMA foreign_key_check").fetchall()
        if dangling and not allow_dangling:
            by = sorted({f"{r[0]} -> {r[2]}" for r in dangling})
            raise BuildError([f"{len(dangling)} row(s) name a row that is not there ({'; '.join(by[:6])}): the app's "
                              "data is not whole"])

    # each table's plan: the columns shown, the key, the storage's defaults
    plans: dict[str, _Plan] = {}
    for t in schema.tables:
        s = sql[t.name]
        info = _table_info(con, BASE + t.name)
        hidden_names = set(s.hidden) | {c.name for c in t.columns if c.hidden}
        shown = [c for c in t.columns if c.name not in hidden_names]
        hidden = [c for c in t.columns if c.name in hidden_names]
        pk = [name for _, name in sorted((r["pk"], r["name"]) for r in info if r["pk"])]
        if t.key_columns and pk and t.key_columns != pk:
            problems.append(f"{t.qualified}: the schema marks {t.key_columns} as the key, the app's table has {pk}")
        key = pk if pk and all(k in {c.name for c in shown} for k in pk) else []
        plans[t.name] = _Plan(t=t, s=s, shown=shown, hidden=hidden, key=key,
                              defaults={r["name"]: r["default"] for r in info} if mode == "port" else {}, base=info)
        if mode == "port" and s.takes["INSERT"] is not None:  # a column the schema leaves out must not block adding
            listed = {c.name for c in t.columns}
            for r in info:
                if r["name"] not in listed and r["notnull"] and r["default"] is None and not r["pk"]:
                    problems.append(f"{t.qualified}.{r['name']}: the app's storage needs it on a new row (NOT NULL, "
                                    "no default), and the state schema leaves it out")
    if problems:
        raise BuildError(problems)

    # the keys of a table with **Keys**, each with its default
    for t in schema.tables:
        for k in t.keys:
            if k.family:  # a family's members have no row until a write adds one
                continue
            con.execute(f"INSERT INTO {q(BASE + t.name)} (\"key\", \"value\") SELECT ?, ? WHERE NOT EXISTS (SELECT 1 "
                        f"FROM {q(BASE + t.name)} WHERE \"key\" = ?)", (k.key, k.default, k.key))
    if blank_hidden:  # a column hidden on purpose (a password) is not kept behind the views either
        for p in plans.values():
            for c in p.hidden:
                info = next(r for r in p.base if r["name"] == c.name)
                value = "NULL" if not info["notnull"] else (info["default"] or "''")
                con.execute(f"UPDATE {q(BASE + p.t.name)} SET {q(c.name)} = {value}")

    fk_sql, fks = _fk_triggers(con, base_tables, app)
    for statement in fk_sql + (trace_triggers(con, base_tables) if trace else []):
        con.execute(statement)
    for p in plans.values():
        p.fks = [k for k in fks if k["child"] == BASE + p.t.name]

    con.execute(f"CREATE TABLE {q(LOG)} (seq INTEGER PRIMARY KEY, op TEXT, tbl TEXT, key, rid INTEGER)")
    con.execute(f"CREATE TABLE {q(META)} (key TEXT PRIMARY KEY, value TEXT)")
    # every change to a runtime table, the agent's or an effect's, for the app code that follows it (runtime.py)
    con.execute(f"CREATE TABLE {q(RUNTIME_LOG)} (seq INTEGER PRIMARY KEY, op TEXT, tbl TEXT, rid INTEGER)")
    for t in schema.tables:
        if t.state != "runtime":
            continue
        for op, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
            con.execute(f"CREATE TRIGGER {q(f'_exoapp_runtime_{op.lower()}_{t.name}')} AFTER {op} ON "
                        f"{q(BASE + t.name)} FOR EACH ROW BEGIN INSERT INTO {q(RUNTIME_LOG)} (op, tbl, rid) VALUES "
                        f"({lit(op)}, {lit(t.name)}, {row}.rowid); END")
    names = {n[len(BASE):].lower(): n for n in base_tables}

    def prep(text: str) -> str:
        return sqltext.replace_word(sqltext.rewrite_tables(text, names), compiled.ROW, ROW)

    stated = describe.text_links(schema)
    for p in plans.values():  # the links a write must not point at a row the user cannot see (_stored_bodies)
        covered: set[str] = set()
        for fk in p.fks:
            target = fk["table"].removeprefix(BASE)
            read = sql[target].read if target in sql else None
            if read and read.strip() not in ("1", "TRUE"):
                p.links.append((list(fk["from"]), target, list(fk["to"]), prep(read)))
            covered |= set(fk["from"])
        for column, ref in stated.get(p.t.name, {}).items():
            _, target, target_column = ref.split(".", 2)
            read = sql[target].read if target in sql else None
            if column not in covered and read and read.strip() not in ("1", "TRUE"):
                p.links.append(([column], target, [target_column], prep(read)))

    for p in plans.values():  # the stored form of every table first: another table's SQL may read it
        try:
            con.execute(_stored_view(p, prep))
        except sqlite3.Error as e:
            problems.append(f"access {p.t.name}.access: the read predicate does not build: {e}")
    if problems:
        raise BuildError(problems)
    bodies: dict[tuple[str, str], list[tuple[str | None, str]]] = {}
    for p in plans.values():
        stored_bodies = _stored_bodies(p, prep, trace)
        for statement in p.scratch:
            con.execute(statement)
        for op, body in stored_bodies.items():
            bodies[(STORED + p.t.name, op)] = body
            problems += _install(con, _trigger_name(p.t.name, STORED + p.t.name, op), op, STORED + p.t.name, body)
    for p in plans.values():
        view, rows, agent = _agent_layer(p)
        con.execute(view)
        con.execute(rows)
        for op, body in agent.items():
            bodies[(p.t.name, op)] = body
            problems += _install(con, _trigger_name(p.t.name, p.t.name, op), op, p.t.name, body)
    if problems:
        raise BuildError(problems)
    # SQLite compiles a trigger's statements when a write fires it: every write is compiled once, the stored
    # form's first, since the agent's triggers fire them
    for views in ([STORED + p.t.name for p in plans.values()], [p.t.name for p in plans.values()]):
        for view in views:
            problems += _explain(con, plans[view.removeprefix(STORED)], view, bodies)
        if problems:
            raise BuildError(problems)

    counts = {t.name: con.execute(f"SELECT COUNT(*) FROM {q(STORED + t.name)}").fetchone()[0] for t in schema.tables}
    tables_meta = {}
    for t in schema.tables:
        p, s = plans[t.name], sql[t.name]
        tables_meta[t.name] = {
            "qualified": t.qualified, "state": t.state, "key": p.key, "shown": [c.name for c in p.shown],
            "hidden": [c.name for c in p.hidden], "times": {c.name: c.time.as_dict() for c in p.shown if c.time},
            "columns": {c.name: {"type": c.type, "set_by": list(c.set_by), "holds": c.holds.clean} for c in t.columns},
            "takes": {op: (sorted(v) if isinstance(v, set) else v) for op, v in s.takes.items()},
            "read": s.read, "write": s.write, "base": p.base, "fks": p.fks,
            "one_line": t.one_line.clean if t.one_line else "",
        }
    schema_names = {BASE + t.name for t in schema.tables}
    other = {n[len(BASE):]: {"base": _table_info(con, n), "fks": [k for k in fks if k["child"] == n]}
             for n in base_tables if n not in schema_names}
    return {"mode": mode, "app": app, "zone": zone, "tables": counts, "created_tables": created,
            "added_columns": added, "foreign_keys": len(fks), "_tables": tables_meta, "_other": other}


def _family_match(k: KeyRow, key_expr: str) -> str:
    """SQL that is true when `key_expr` is a member of the key family `k`: one of its patterns, each <table.column>
    that column's text in a row of the table the user sees (the table's stored form; the placeholders of one table
    from one row), each <one of …> one of its words, and a last <any text> any text that is not empty. Plain SQL: the
    stored form holding it is read with no function of ExoApp's."""
    out = []
    for pattern in k.patterns:
        sources, pieces, rows = [], [], {}
        parts = key_pattern_parts(pattern)
        opaque = parts[-1:] == [("any",)]
        if opaque:
            parts = parts[:-1]
        for part in parts:
            if isinstance(part, str):
                pieces.append(lit(part))
            elif part[0] == "column":
                if part[1] not in rows:
                    rows[part[1]] = f"_kf{len(sources) + 1}"
                    sources.append(f"{q(STORED + part[1])} AS {q(rows[part[1]])}")
                pieces.append(f"{q(rows[part[1]])}.{q(part[2])}")
            elif part[0] == "words":
                alias = f"_kw{len(sources) + 1}"
                sources.append("(" + " UNION ALL ".join(f"SELECT {lit(w)} AS w" for w in part[1:]) + f") AS {q(alias)}")
                pieces.append(f"{q(alias)}.w")
        head = " || ".join(pieces) or "''"
        test = (f"(length({key_expr}) > length({head}) AND substr({key_expr}, 1, length({head})) = {head})"
                if opaque else f"{key_expr} = {head}")
        out.append(f"EXISTS (SELECT 1 FROM {', '.join(sources)} WHERE {test})" if sources else test)
    return "(" + " OR ".join(out) + ")"


def _keys_shown(t: Table, key_expr: str) -> str:
    """SQL that is true when `key_expr` is one of the table's keys or a member of one of its key families."""
    keys = [k.key for k in t.keys if not k.family]
    out = [f"{key_expr} IN ({', '.join(map(lit, keys))})"] if keys else []
    out += [_family_match(k, key_expr) for k in t.keys if k.family]
    return "(" + " OR ".join(out) + ")" if out else "0"


def _stored_view(p: _Plan, prep: Any) -> str:
    t, s = p.t, p.s
    where = [f"({prep(s.read)})"] if s.read and s.read.strip() not in ("1", "TRUE") else []
    if t.keys:
        where.append(_keys_shown(t, f"{q(BASE + t.name)}.\"key\""))
    return (f"CREATE VIEW {q(STORED + t.name)} AS SELECT {', '.join(q(c.name) for c in p.shown)} FROM "
            f"{q(BASE + t.name)}" + (f" WHERE {' AND '.join(where)}" if where else ""))


def _stored_bodies(p: _Plan, prep: Any, trace: bool = False) -> dict[str, list[tuple[Any, ...]]]:
    """The statements of the stored form's three INSTEAD OF triggers, each with the entry it came from. Which row
    NEW and OLD are in each statement (README.md, "SQL 을 쓰는 약속"):

        the write as given      fills, values, skip_when and key checks; a check or an effect of an UPDATE or a
                                DELETE in phase before or instead (a column the view does not show reads its old
                                value, from the row's snapshot in _exoapp_old_<table>)
        the row to be stored    a check or an effect of an INSERT in phase before or instead: the scratch row
                                _exoapp_new_<table>, computed with the fills, the values and the storage's defaults
                                before the row is written, its key NULL while the storage has yet to number it
        the row as stored       every check and effect in phase after: _exoapp_new_<table> again, read back from the
                                stored row once it is written (its key known, the fills on a change applied)

    With `trace` (testing only) each effect's statements are marked with its id, so the triggers trace_triggers()
    puts on the _base_ tables can tell which change wrote which column of which row."""
    t, s = p.t, p.s
    tbl, base, qual = t.name, q(BASE + t.name), t.qualified
    alias = base  # no alias on a written table: SQLite 3.45 refuses one inside a trigger (sqltext.rewrite_tables)
    shown = {c.name for c in p.shown}
    inserted = s.takes["INSERT"] or set()
    updated = s.takes["UPDATE"] or set()
    new_t, old_t = q(NEW_ROW + tbl), q(OLD_ROW + tbl)
    columns = [r["name"] for r in p.base]
    canon = {c.lower(): c for c in columns}
    in_view = {c.lower() for c in shown}
    used = {"new": False, "old": False}

    def outside(col: str) -> str | None:  # a column of the stored row the view does not show
        c = canon.get(col.lower())
        return c if c is not None and col.lower() not in in_view else None

    def rowid(col: str) -> bool:
        return col.lower() in ("rowid", "oid", "_rowid_")

    def scratch(col: str) -> str | None:  # NEW as _exoapp_new_<table> holds it
        c = canon.get(col.lower())
        if c is None:
            return None
        used["new"] = True
        return f"(SELECT {q(c)} FROM {new_t})"

    def old(col: str) -> str | None:  # the old value of a column the view does not show
        c = outside(col)
        if c is None:
            return ROW if rowid(col) else None
        used["old"] = True
        return f"(SELECT {q(c)} FROM {old_t})"

    rows = {
        "insert given": {"NEW": lambda col: "NULL" if outside(col) or rowid(col) else None},
        "insert to store": {"NEW": lambda col: "NULL" if rowid(col) else scratch(col)},
        "insert stored": {"NEW": lambda col: ROW if rowid(col) else scratch(col)},
        "update given": {"NEW": old, "OLD": old},
        "update stored": {"NEW": lambda col: ROW if rowid(col) else scratch(col), "OLD": old},
        "delete": {"OLD": old},
    }

    def sql(text: str, row: str) -> str:
        return prep(sqltext.replace_pseudo(text, rows[row]))

    def given(op: str) -> str:
        return {"INSERT": "insert given", "UPDATE": "update given", "DELETE": "delete"}[op]

    def seen(op: str, phase: str) -> str:
        if op == "DELETE":
            return "delete"
        if phase == "after":
            return f"{op.lower()} stored"
        return "insert to store" if op == "INSERT" else "update given"

    def mark(effect: str | None) -> list[tuple[None, str]]:
        return [(None, f"INSERT INTO {q(TRACE_MARK)} (effect) VALUES ({'NULL' if effect is None else lit(effect)});")] \
            if trace else []

    def effects(op: str, phase: str) -> list[compiled.Effect]:
        return [e for e in s.effects if e.op == op and e.phase == phase]

    def checks(op: str, phase: str) -> list[tuple[str | None, str]]:
        return [(c.id, _raise(c.message, f"({sql(c.refuse_when, seen(op, phase))})")) for c in s.checks
                if op in c.ops and c.phase == phase]

    def run(op: str, phase: str) -> list[tuple[str | None, str]]:
        out: list[tuple[str | None, str]] = []
        for e in effects(op, phase):
            body = [(e.id, sql(statement, seen(op, phase)) + ";") for text in e.do
                    for statement in sqltext.statements(text)]
            # (no mark among an INSERT's own statements: the log takes their last rowid)
            out += (mark(e.id) if body and not (op == "INSERT" and phase == "instead") else []) + body
        return out

    def skips(op: str) -> list[tuple[str | None, str]]:
        return [(e.id, f"SELECT RAISE(IGNORE) WHERE ({sql(e.skip_when, given(op))});") for e in s.effects
                if e.op == op and e.skip_when]

    def values(op: str) -> dict[str, list[tuple[str, str]]]:
        """Each column's values given by the changes' effects on `op`, in id order, one per change (its last)."""
        out: dict[str, dict[str, str]] = {}
        for e in s.effects:
            if e.op == op:
                for c, v in e.values.items():
                    out.setdefault(c, {})[e.id] = sql(v, given(op))
        return {c: list(by.items()) for c, by in out.items()}

    def composed(vals: list[tuple[str, str]], plain: str) -> str:
        """The value of a column changes give: one change's as it is; several, each in force where it gives another
        value than the column holds without them (`plain`), the last by id first when more than one does (a traced
        build records each that does, so testing.test shows the write in which two do)."""
        if len(vals) == 1:
            return vals[0][1]
        branches = " ".join(f"WHEN ({v}) IS NOT ({plain}) THEN ({v})" for _, v in reversed(vals))
        return f"CASE {branches} ELSE ({plain}) END"

    def fired(vals_of: dict[str, list[tuple[str, str]]], plains: dict[str, str], op: str) -> list[tuple[None, str]]:
        """Traced only, before the write: each change whose value of a column several give is in force (gives
        another value than the column holds without them)."""
        if not trace:
            return []
        out: list[tuple[None, str]] = []
        for c, vals in vals_of.items():
            if len(vals) < 2:
                continue
            for vid, v in vals:
                if op == "INSERT":  # a new row's values read NEW alone; its rowid is not known yet
                    out.append((None, f"INSERT INTO {q(TRACE)} (mark, tbl, rid, col, value, writer) SELECT (SELECT "
                                      f"max(seq) FROM {q(TRACE_MARK)}), {lit(tbl)}, NULL, {lit(c)}, ({v}), {lit(vid)} "
                                      f"WHERE ({v}) IS NOT ({plains[c]});"))
                else:  # a change's values may read the stored row's columns by name, as its SET does
                    out.append((None, f"INSERT INTO {q(TRACE)} (mark, tbl, rid, col, value, writer) SELECT (SELECT "
                                      f"max(seq) FROM {q(TRACE_MARK)}), {lit(tbl)}, {ROW}, {lit(c)}, x.v, {lit(vid)} "
                                      f"FROM (SELECT ({v}) AS v, ({plains[c]}) AS p FROM {base} WHERE rowid = {ROW}) "
                                      "AS x WHERE x.v IS NOT x.p;"))
        return out

    def why(op: str) -> str:
        reasons = "; ".join(f"{sid}: {r}" for sid, r in s.not_taken[op])
        changes = ", ".join(c.id for c in t.changes)
        return f": {reasons}" if reasons else f" (its changes: {changes})" if changes else ""

    def by(op: str) -> str:  # the changes that say which columns a write may set
        return f" ({', '.join(s.granted_by[op])})" if s.granted_by[op] else ""

    if p.key:
        match = " AND ".join(f"{q(k)} IS OLD.{q(k)}" for k in p.key)
        key_old = f"OLD.{q(p.key[0])}" if len(p.key) == 1 else \
            f"json_object({', '.join(f'{lit(k)}, OLD.{q(k)}' for k in p.key)})"
        key_new = (f"(SELECT {q(p.key[0])} FROM {base} WHERE rowid = last_insert_rowid())" if len(p.key) == 1 else
                   f"(SELECT json_object({', '.join(f'{lit(k)}, {q(k)}' for k in p.key)}) FROM {base} WHERE "
                   "rowid = last_insert_rowid())")
    else:
        match = " AND ".join(f"{q(c.name)} IS OLD.{q(c.name)}" for c in p.shown)
        if s.read and s.read.strip() not in ("1", "TRUE"):
            match += f" AND ({prep(s.read)})"
        key_old = key_new = "NULL"
    rid_old = f"(SELECT rowid FROM {alias} WHERE {match} LIMIT 1)"
    every = ", ".join(q(c) for c in columns)

    def log(op: str, rid: str, key: str) -> tuple[None, str]:
        return None, f"INSERT INTO {q(LOG)} (op, tbl, rid, key) VALUES ({lit(op)}, {lit(tbl)}, {rid}, {key});"

    def read_back(table: str) -> list[tuple[None, str]]:  # the stored row, into a scratch row
        return [(None, f"DELETE FROM {table};"),
                (None, f"INSERT INTO {table} ({every}) SELECT {every} FROM {base} WHERE rowid = {ROW};")]

    def attributed(op: str, values_given: dict[str, list[tuple[str, str]]]) -> list[tuple[None, str]]:
        """Traced only, once the stored row is read back: each column the write's own statement stored otherwise
        than the write gave it, with whose it is (a change's values, or a fill), so that trace_overlaps finds a
        fill or a value that an effect writes again."""
        if not trace:
            return []
        out: list[tuple[None, str]] = []
        for c in [*p.shown, *p.hidden]:
            fill = s.fills.get(c.name)
            if c.name in values_given:
                if len(values_given[c.name]) > 1:  # several changes' values: fired() names each that is in force
                    continue
                writer = values_given[c.name][0][0]
            elif fill is not None and (fill.store or (fill.insert is not None if op == "INSERT" else fill.update_set)):
                writer = f"fill {fill.id}"
            else:
                continue
            stored = f"(SELECT {q(c.name)} FROM {new_t})"
            given_value = f"NEW.{q(c.name)}" if c.name in shown else ("NULL" if op == "INSERT" else old(c.name))
            out.append((None, f"INSERT INTO {q(TRACE)} (mark, tbl, rid, col, value, writer) SELECT (SELECT max(seq) "
                              f"FROM {q(TRACE_MARK)}), {lit(tbl)}, {ROW}, {lit(c.name)}, {stored}, {lit(writer)} "
                              f"WHERE {stored} IS NOT {given_value};"))
        return out

    def unseen(op: str) -> list[tuple[None, str]]:
        """A write that makes the row name, by a foreign key or a link its column's text states, a row the user
        cannot see (one the other table's read access leaves out) is refused, in a fixed text: a new tag of a
        deleted task, say. A value that names no row at all is not this check's (a foreign key's own trigger, or
        a stand-in such as '0', which the column's text gives)."""
        out: list[tuple[None, str]] = []
        for frm, target, to, read in p.links:
            if op == "INSERT":
                values_ = [f"(SELECT {q(f)} FROM {new_t})" for f in frm]
                changed = None
            else:
                if not all(f in shown for f in frm):  # a column the agent cannot write keeps its value
                    continue
                values_ = [f"NEW.{q(f)}" for f in frm]
                changed = " OR ".join(f"NEW.{q(f)} IS NOT OLD.{q(f)}" for f in frm)
            pairs = " AND ".join(f"{q(c)} = {v}" for c, v in zip(to, values_, strict=True))
            named = " AND ".join(f"{v} IS NOT NULL" for v in values_)
            cond = (f"{named} AND EXISTS (SELECT 1 FROM {q(BASE + target)} WHERE {pairs}) AND NOT EXISTS (SELECT 1 "
                    f"FROM {q(BASE + target)} WHERE {pairs} AND ({read}))")
            out.append((None, _raise(f"{qual}.{', '.join(frm)} names a row of {t.schema}.{target} that you cannot "
                                     "see", f"({changed}) AND {cond}" if changed else cond)))
        return out

    def reported(op: str) -> list[tuple[str | None, str]]:
        report = next((e for e in effects(op, "instead") if e.report), None)
        if report is None:
            return []
        return [(report.id, f"UPDATE {q(LOG)} SET key = ({sql(report.report, seen(op, 'instead'))}) WHERE seq = "
                            f"(SELECT max(seq) FROM {q(LOG)});")]

    access = []
    if s.write and s.write.strip() not in ("1", "TRUE"):
        access = [(f"{tbl}.access", _raise(f"{tbl}.access: the row is outside what you can change: "
                                          f"{t.access.clean if t.access else ''}",
                                          f"NOT EXISTS (SELECT 1 FROM {alias} WHERE rowid = {ROW} AND "
                                          f"({prep(s.write)}))"))]
    keys = [k.key for k in t.keys if not k.family]
    families = {k.key: k for k in t.keys if k.family}
    key_forms = {k.key: k.value_form.clean for k in t.keys}
    idents = {k.key: k.ident for k in t.keys}  # the key as written in its entry's id

    new_key, old_key = 'NEW."key"', 'OLD."key"'

    def key_message(k: str) -> str:  # a key's refusal, named by its entry's id as a rule's is
        what = f"a key {' or '.join(families[k].patterns)}" if k in families else f"{qual}.{k}"
        return f"{tbl}.key.{idents[k]}: {what} takes {key_forms[k]}"

    def is_key(k: str, key_expr: str) -> str:  # whether key_expr is the key k, or a member of the family k
        return _family_match(families[k], key_expr) if k in families else f"{key_expr} = {lit(k)}"
    begin = [(None, f"INSERT INTO {q(TRACE_MARK)} (effect) VALUES ('#');")] if trace else []

    # INSERT
    ins: list[tuple[Any, ...]] = []
    if s.takes["INSERT"] is None:
        ins.append((None, _raise(f"the app does not add rows to {qual}{why('INSERT')}")))
    else:
        ins += begin + skips("INSERT")
        for c in p.shown:
            if c.by_user and c.name not in inserted:
                message = (f"{qual}.{c.name} is set after the row exists{by('INSERT')}: add the row, then change "
                           "it with UPDATE" if c.name in updated else f"{qual}.{c.name} is not set on a new row"
                           f"{by('INSERT')}")
                ins.append((None, _raise(message, f"NEW.{q(c.name)} IS NOT NULL")))
        if t.keys:
            named = ", ".join(keys) if keys else "none listed"
            fams = "; and the members of its key families " + " / ".join(" or ".join(f.patterns) for f in
                                                                         families.values()) if families else ""
            ins.append((None, _raise(f"{qual}: its keys are {named}{fams}, a member only for rows you can see",
                                     f"NOT {_keys_shown(t, new_key)}")))
            ins.append((None, _raise(f"{qual}: the key has its row already; change its value with UPDATE",
                                     f"EXISTS (SELECT 1 FROM {base} WHERE \"key\" IS NEW.\"key\")")))
            ins += [(f"{tbl}.key.{idents[k]}", _raise(key_message(k), f"{is_key(k, new_key)} AND ({sql(cond, 'insert given')})"))
                    for k, cond in s.key_checks.items() if cond]
        values_given = values("INSERT")
        targets, exprs, parts = [], [], []  # parts: each entry's own expression, to name it if SQLite refuses
        plains: dict[str, str] = {}  # what a column several changes give a value would hold without them
        for c in [*p.shown, *p.hidden]:
            fill = s.fills.get(c.name)
            from_fill = fill is not None and fill.insert is not None
            if c.by_user:
                default = sql(fill.insert, "insert given") if from_fill else p.defaults.get(c.name)
                store = sql(fill.store, "insert given") if fill is not None and fill.store else None
                if from_fill:
                    parts.append((fill.id, default))
                if store:
                    parts.append((fill.id, store))
                if c.name not in shown:
                    expr = default
                elif store:  # the value the write gives, as the app stores it (the column's text: trimmed, ...)
                    expr = f"CASE WHEN NEW.{q(c.name)} IS NULL THEN {default if default is not None else 'NULL'} " \
                           f"ELSE ({store}) END"
                else:
                    expr = f"COALESCE(NEW.{q(c.name)}, {default})" if default is not None else f"NEW.{q(c.name)}"
            else:
                expr = sql(fill.insert, "insert given") if from_fill else None
                if from_fill:
                    parts.append((fill.id, expr))
            if c.name in values_given:
                plains[c.name] = expr if expr is not None else (p.defaults.get(c.name) or "NULL")
                expr = composed(values_given[c.name], plains[c.name])
                parts += values_given[c.name]
            if expr is not None:
                targets.append(q(c.name))
                exprs.append(expr)
        # the row to be stored, before anything is written: what the before phase reads as NEW (SQLite takes no
        # INSERT ... DEFAULT VALUES inside a trigger: a row given nothing names its rowid)
        ins += fired(values_given, plains, "INSERT")
        ins.append((None, f"DELETE FROM {new_t};"))
        ins.append((None, f"INSERT INTO {new_t} ({', '.join(targets)}) VALUES ({', '.join(exprs)});" if targets
                    else f"INSERT INTO {new_t} (rowid) VALUES (NULL);", parts))
        used["new"] = True
        ins += unseen("INSERT") + checks("INSERT", "before") + run("INSERT", "before")
        if effects("INSERT", "instead"):
            ins += run("INSERT", "instead")
            ins.append(log("INSERT", "last_insert_rowid()", "NULL"))
            ins += reported("INSERT")
        else:
            ins += mark(None)
            ins.append((None, f"INSERT INTO {alias} ({every}) SELECT {every} FROM {new_t};"))
            ins.append(log("INSERT", "last_insert_rowid()", key_new))
            ins += read_back(new_t) + attributed("INSERT", values_given)
        ins += access + run("INSERT", "after") + checks("INSERT", "after") + [(None, f"DELETE FROM {new_t};")]

    # UPDATE
    upd: list[tuple[Any, ...]] = []
    if s.takes["UPDATE"] is None:
        upd.append((None, _raise(f"the app does not change rows of {qual}{why('UPDATE')}")))
    else:
        used["old"] = False
        upd += begin + skips("UPDATE")
        upd.append(log("UPDATE", rid_old, key_old))
        at_old = len(upd)  # the old row's snapshot goes here when a statement reads a column the view hides
        for c in p.shown:
            changed = f"NEW.{q(c.name)} IS NOT OLD.{q(c.name)}"
            if not c.by_user:
                upd.append((None, _raise(f"{qual}.{c.name} cannot be changed: ExoApp fills it, as the app does",
                                         changed)))
            elif c.name not in updated:
                upd.append((None, _raise(f"{qual}.{c.name} cannot be changed{by('UPDATE')}"
                                         + (": it is set only when the row is added" if c.name in inserted else ""),
                                         changed)))
        upd += [(f"{tbl}.key.{idents[k]}", _raise(key_message(k), f"{is_key(k, old_key)} AND "
                                          f"NEW.\"value\" IS NOT OLD.\"value\" AND ({sql(cond, 'update given')})"))
                for k, cond in s.key_checks.items() if cond]
        upd += access + unseen("UPDATE") + checks("UPDATE", "before") + run("UPDATE", "before")
        traced = []
        if effects("UPDATE", "instead"):
            upd += run("UPDATE", "instead") + reported("UPDATE")
        else:
            values_given = values("UPDATE")
            sets, parts, plains = [], [], {}
            for c in [*p.shown, *p.hidden]:
                fill = s.fills.get(c.name)
                refill = sql(fill.update_set, "update given") if fill is not None and fill.update_set else None
                when = f"({sql(fill.update_when, 'update given')})" if fill is not None and fill.update_when else "1"
                store = sql(fill.store, "update given") if fill is not None and fill.store else None
                if refill:
                    parts += [(fill.id, refill), (fill.id, when)]
                if store:
                    parts.append((fill.id, store))
                rhs = None  # what the column is set to, without any change's value
                if c.name in shown and c.by_user and c.name in updated:
                    written = f"({store})" if store else f"NEW.{q(c.name)}"  # as the app stores what the user wrote
                    rhs = (f"CASE WHEN NEW.{q(c.name)} IS NOT OLD.{q(c.name)} THEN {written} WHEN {when} THEN "
                           f"({refill}) ELSE {q(c.name)} END" if refill else
                           f"CASE WHEN NEW.{q(c.name)} IS NOT OLD.{q(c.name)} THEN {written} ELSE {q(c.name)} END"
                           if store else f"NEW.{q(c.name)}")
                elif refill:
                    rhs = f"CASE WHEN {when} THEN ({refill}) ELSE {q(c.name)} END"
                if c.name in values_given:
                    plains[c.name] = rhs if rhs is not None else q(c.name)
                    rhs = composed(values_given[c.name], plains[c.name])
                    parts += values_given[c.name]
                if rhs is not None:
                    sets.append(f"{q(c.name)} = {rhs}")
            upd += fired(values_given, plains, "UPDATE")
            if sets:
                upd += mark(None)
                upd.append((None, f"UPDATE {alias} SET {', '.join(sets)} WHERE rowid = {ROW};", parts))
            traced = attributed("UPDATE", values_given)
        after = run("UPDATE", "after") + checks("UPDATE", "after")
        if after or traced:
            used["new"] = True
            upd += read_back(new_t) + traced + after + [(None, f"DELETE FROM {new_t};")]
        if used["old"]:
            upd[at_old:at_old] = read_back(old_t)
            upd.append((None, f"DELETE FROM {old_t};"))
    update_old = used["old"]

    # DELETE
    dele: list[tuple[Any, ...]] = []
    if not s.takes["DELETE"]:
        dele.append((None, _raise(f"the app does not delete rows of {qual}{why('DELETE')}")))
    else:
        used["old"] = False
        dele += begin + skips("DELETE")
        dele.append(log("DELETE", rid_old, key_old))
        at_old = len(dele)
        dele += access + checks("DELETE", "before") + run("DELETE", "before")
        if effects("DELETE", "instead"):
            dele += run("DELETE", "instead") + reported("DELETE")
        else:
            dele += mark(None)
            dele.append((None, f"DELETE FROM {base} WHERE rowid = {ROW};"))
        dele += run("DELETE", "after") + checks("DELETE", "after")
        if used["old"]:
            dele[at_old:at_old] = read_back(old_t)
            dele.append((None, f"DELETE FROM {old_t};"))
    p.scratch = ([_scratch_table(NEW_ROW + tbl, p.base, defaults=True)] if used["new"] else []) + \
        ([_scratch_table(OLD_ROW + tbl, p.base, defaults=False)] if update_old or used["old"] else [])
    return {"INSERT": ins, "UPDATE": upd, "DELETE": dele}


def _scratch_table(name: str, info: list[dict[str, Any]], *, defaults: bool) -> str:
    """A one-row scratch table with the stored table's columns, their declared types (so a value is converted as
    the stored table converts it) and, for the row to be stored, their defaults; no key and no constraint."""
    columns = [f"{q(r['name'])} {r['type'] or ''}".rstrip()
               + (f" DEFAULT ({r['default']})" if defaults and r["default"] is not None else "") for r in info]
    return f"CREATE TABLE {q(name)} ({', '.join(columns)})"


def trace_triggers(con: sqlite3.Connection, base_tables: list[str]) -> list[str]:
    """For testing: tables that record which change's effect wrote which column of which stored row, and the
    triggers on every _base_ table that record it (trace_overlaps reads them)."""
    out = [f"CREATE TABLE {q(TRACE_MARK)} (seq INTEGER PRIMARY KEY, effect TEXT)",
           f"CREATE TABLE {q(TRACE)} (seq INTEGER PRIMARY KEY, mark INTEGER, tbl TEXT, rid INTEGER, col TEXT, value, "
           "writer TEXT)"]  # writer: who stored a column of the write's own statement (_stored_bodies.attributed)
    mark = f"(SELECT max(seq) FROM {q(TRACE_MARK)})"
    for table in base_tables:
        name = table[len(BASE):]
        # one trigger per column, UPDATE OF it: a statement that sets the column is a write of it even when the
        # value stays (an effect that finds its work done, because a fill did it first)
        for n, c in enumerate(r["name"] for r in _table_info(con, table)):
            out.append(f"CREATE TRIGGER {q(f'_exoapp_trace_update_{name}_{n}')} AFTER UPDATE OF {q(c)} ON {q(table)} "
                       f"FOR EACH ROW BEGIN INSERT INTO {q(TRACE)} (mark, tbl, rid, col, value) VALUES ({mark}, "
                       f"{lit(name)}, NEW.rowid, {lit(c)}, NEW.{q(c)}); END")
        out.append(f"CREATE TRIGGER {q(f'_exoapp_trace_delete_{name}')} AFTER DELETE ON {q(table)} FOR EACH ROW BEGIN "
                   f"INSERT INTO {q(TRACE)} (mark, tbl, rid, col, value) VALUES ({mark}, {lit(name)}, OLD.rowid, '*', "
                   "NULL); END")
    return out


def trace_overlaps(path: Path | str, clear: bool = True) -> list[dict[str, Any]]:
    """What a traced layer recorded since it was last cleared: each column of a stored row that two or more writers
    wrote in one firing of a write — the effects of two changes, or a fill ("fill <table>.<column>") or a change's
    values and then an effect, which is one change's work done twice — with whether they wrote the same value (if
    not, the order the effects run in, by id, decides what is left)."""
    con = sqlite3.connect(path)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (TRACE,)).fetchone():
            return []
        marks = con.execute(f"SELECT seq, effect FROM {q(TRACE_MARK)} ORDER BY seq").fetchall()
        firing, effect_of, n = {}, {}, 0
        for seq, effect in marks:
            n += effect == "#"
            firing[seq], effect_of[seq] = n, (None if effect == "#" else effect)
        groups: dict[tuple[Any, ...], list[tuple[str, Any]]] = {}
        for mark, tbl, rid, col, value, writer in con.execute(f"SELECT mark, tbl, rid, col, value, writer FROM "
                                                              f"{q(TRACE)} ORDER BY seq"):
            effect = writer or effect_of.get(mark)
            if effect is not None:
                groups.setdefault((firing.get(mark), tbl, rid, col), []).append((effect, value))
        out = []
        for (_, tbl, rid, col), writes in groups.items():
            changes = sorted({e for e, _ in writes}, key=lambda w: (not w.startswith("fill "), compiled.id_order(
                w.removeprefix("fill "))))
            if len(changes) > 1:
                last = {}
                for e, v in writes:
                    last[e] = v
                out.append({"table": tbl, "column": col, "rowid": rid, "changes": changes,
                            "same_value": len({json.dumps(v, default=str) for v in last.values()}) == 1})
        if clear:
            con.execute(f"DELETE FROM {q(TRACE)}")
            con.execute(f"DELETE FROM {q(TRACE_MARK)}")
            con.commit()
        return out
    finally:
        con.close()


class Probe:
    """The built schema to dry-run a try against (compiling.dry_run, cli.py lint): the layer built with SQL that does
    nothing (compiled.placeholder) over the app's database or new, once; then for each try, the triggers of its
    table written with the try in its entry's place, as the build writes them, and compiled (EXPLAIN), so SQL that
    SQLite refuses in the built layer — a name that is not there, a column a table lacks, a wrong number of
    arguments, a syntax the trigger does not take — is named before the try is picked. (A value that only running
    shows, such as exoapp_now's form, is compiled.lint's.)"""

    def __init__(self, schema: StateSchema, *, source_db: Path | str | None = None, zone: str = "UTC"):
        self.schema = schema
        self._tmp = tempfile.TemporaryDirectory(prefix="exoapp_probe_")
        self.path = Path(self._tmp.name) / "probe.db"
        self.base = compiled.placeholder(schema)
        build(schema, self.base, self.path, zone=zone, source_db=source_db, require_frozen=False,
              allow_unverified=True)
        self.con = sqlite3.connect(self.path)
        meta = {k: json.loads(v) for k, v in self.con.execute(f"SELECT key, value FROM {q(META)}")}
        self.meta = meta
        zone_info = ZoneInfo(zone)
        timeforms.register(self.con, zone=zone_info, now_utc=_BUILD_NOW, local=False)
        appcode.register(self.con, meta.get("app_code") or [], [tuple(f) for f in meta.get("functions") or []],
                         zone_info)
        base_tables = [r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name "
                                                      "LIKE '\\_base\\_%' ESCAPE '\\'")]
        self.names = {n[len(BASE):].lower(): n for n in base_tables}

    def close(self) -> None:
        self.con.close()
        self._tmp.cleanup()

    def _prep(self, text: str) -> str:
        return sqltext.replace_word(sqltext.rewrite_tables(text, self.names), compiled.ROW, ROW)

    def problems(self, kind: str, item_id: str, sql: Any) -> list[str]:
        """What SQLite refuses of one try's `sql` for the entry (kind, item_id), in the built layer."""
        art = copy.deepcopy(self.base)
        entry = next((e for e in art["entries"] if e["kind"] == kind and e["id"] == item_id), None)
        if entry is None:
            return [f"no item {kind} {item_id} in the schema"]
        entry["sql"] = sql
        table = entry["table"]
        if kind == "access":
            out = []
            for name in ("read", "write"):
                if isinstance(sql.get(name), str):
                    try:
                        self.con.execute(f"EXPLAIN SELECT 1 FROM {q(BASE + table)} WHERE ({self._prep(sql[name])}) "
                                         f"/* probe {next(_PROBES)} */").fetchall()
                    except sqlite3.Error as e:
                        out.append(f"{name}: {e}")
            return out
        s = compiled.tables(self.schema, art)[table]
        t = self.schema.table(table)
        d = self.meta["tables"][table]
        hidden = set(s.hidden) | {c.name for c in t.columns if c.hidden}
        shown = [c for c in t.columns if c.name not in hidden]
        pk = [name for _, name in sorted((r["pk"], r["name"]) for r in d["base"] if r["pk"])]
        plan = _Plan(t=t, s=s, shown=shown, hidden=[c for c in t.columns if c.name in hidden],
                     key=pk if pk and all(k in {c.name for c in shown} for k in pk) else [],
                     defaults={r["name"]: r["default"] for r in d["base"]} if self.meta["mode"] == "port" else {},
                     base=d["base"], fks=d["fks"])
        bodies = _stored_bodies(plan, self._prep)
        for statement in plan.scratch:
            self.con.execute(statement.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS", 1))
        view = STORED + table
        columns = [r[1] for r in self.con.execute(f"PRAGMA table_info({q(view)})")]
        out: list[str] = []
        for op, body in bodies.items():
            name = f"_exoapp_dry_{op.lower()}"
            try:
                problems = _install(self.con, name, op, view, body)
                if not problems:
                    try:
                        self.con.execute(_probe_statement(op, view, columns)).fetchall()
                    except sqlite3.Error as e:
                        self.con.execute(f"DROP TRIGGER IF EXISTS {q(name)}")
                        problems = _blame(self.con, op, view, body, columns, e)
                out += [p for p in problems if item_id in p or not p.startswith("entry ")]
            finally:
                self.con.execute(f"DROP TRIGGER IF EXISTS {q(name)}")
        return out


def _agent_layer(p: _Plan) -> tuple[str, str, dict[str, list[tuple[str | None, str]]]]:
    """The agent's view over the stored form, its read-only twin and its triggers' statements."""
    t = p.t
    tbl, view, stored, qual = t.name, q(t.name), q(STORED + t.name), t.qualified
    times = {c.name: c.time for c in p.shown if c.time is not None}
    columns = [c.name for c in p.shown]

    def spec(c: str) -> str:
        return lit(times[c].json())

    def holds_time(c: str, row: str) -> str | None:
        when = times[c].when
        if when is None:
            return None
        return f"{row}{q(when[0])} IN ({', '.join(sqltext.literal(v) for v in when[1])})"

    def shown(c: str) -> str:
        if c not in times:
            return q(c)
        local = f"exoapp_local({q(c)}, {spec(c)})"
        cond = holds_time(c, "")
        return f"CASE WHEN {cond} THEN {local} ELSE {q(c)} END" if cond else local

    def take(c: str, update: bool) -> str:
        stored_value = f"exoapp_stored(NEW.{q(c)}, {spec(c)}, {int(update)})"
        cond = holds_time(c, "NEW.")
        return f"CASE WHEN {cond} THEN {stored_value} ELSE NEW.{q(c)} END" if cond else stored_value

    def none(c: str) -> str:
        return "0" if times[c].none == 0 else "NULL"

    def refusals(update: bool) -> list[tuple[None, str]]:
        out = []
        for c, spec_ in times.items():
            ok = f"exoapp_time_ok(NEW.{q(c)}, {spec(c)})"
            cond = holds_time(c, "NEW.")
            if cond:
                ok = f"CASE WHEN {cond} THEN {ok} ELSE 1 END"
            when = f" (when {spec_.when[0]} is {' or '.join(map(str, spec_.when[1]))})" if spec_.when else ""
            message = (f"{qual}.{c} takes your local time, {timeforms.AGENT_FORMS[spec_.kind]}, or {none(c)} for "
                       f"none{when}")
            given = f"NEW.{q(c)} IS NOT NULL" + (f" AND NEW.{q(c)} IS NOT OLD.{q(c)}" if update else "")
            out.append((None, _raise(message, f"{given} AND NOT ({ok})")))
        return out

    if p.key:
        match = " AND ".join(f"{q(k)} IS OLD.{q(k)}" for k in p.key)
    else:
        match = " AND ".join(f"{shown(c)} IS OLD.{q(c)}" for c in columns)
    select = ", ".join(f"{shown(c)} AS {q(c)}" if c in times else q(c) for c in columns)
    insert = refusals(False) + [(None, f"INSERT INTO {stored} ({', '.join(map(q, columns))}) VALUES "
                                       f"({', '.join(take(c, False) if c in times else f'NEW.{q(c)}' for c in columns)});")]
    sets = [f"{q(c)} = CASE WHEN NEW.{q(c)} IS OLD.{q(c)} THEN {q(c)} WHEN NEW.{q(c)} IS NULL THEN {none(c)} ELSE "
            f"{take(c, True)} END" if c in times else f"{q(c)} = NEW.{q(c)}" for c in columns]
    update = refusals(True) + [(None, f"UPDATE {stored} SET {', '.join(sets)} WHERE {match};")]
    delete = [(None, f"DELETE FROM {stored} WHERE {match};")]
    return (f"CREATE VIEW {view} AS SELECT {select} FROM {stored}",
            f"CREATE VIEW {q(ROWS + tbl)} AS SELECT {select} FROM {stored}",
            {"INSERT": insert, "UPDATE": update, "DELETE": delete})


def _trigger_name(table: str, view: str, op: str) -> str:
    """exoapp_tasksorg's names: _exoapp_<op>_<table> on the stored form, _exoapp_local_<op>_<table> on the agent's."""
    return f"_exoapp_{op.lower()}_{table}" if view.startswith(STORED) else f"_exoapp_local_{op.lower()}_{table}"


def _trigger(name: str, op: str, view: str, body: list[tuple[Any, ...]]) -> str:
    return (f"CREATE TRIGGER {q(name)} INSTEAD OF {op} ON {q(view)} FOR EACH ROW BEGIN\n  "
            + "\n  ".join(item[1] for item in body) + "\nEND")


_PROBES = iter(range(1, 1 << 62))


def _probe_statement(op: str, view: str, columns: list[str]) -> str:
    """An EXPLAIN that compiles the triggers a write on `view` fires. Each text is new: Python's sqlite3 caches
    statements by their text, and a cached EXPLAIN is not compiled again after a trigger is dropped and another
    created, so a probe of a broken trigger would pass on the program of the trigger before it (measured
    2026-10-29 with SQLite 3.53: cached_statements=0 reports the error, the default cache does not)."""
    first = q(columns[0])
    tag = f" /* probe {next(_PROBES)} */"
    return {"INSERT": f"EXPLAIN INSERT INTO {q(view)} ({first}) VALUES (NULL)",
            "UPDATE": f"EXPLAIN UPDATE {q(view)} SET {first} = {first}",
            "DELETE": f"EXPLAIN DELETE FROM {q(view)}"}[op] + tag


def _refused(con: sqlite3.Connection, op: str, view: str, columns: list[str], statement: str) -> str | None:
    """SQLite's error for one statement in a trigger of its own on `view`, or None when it compiles."""
    name = q("_exoapp_probe")
    try:
        con.execute(f"CREATE TRIGGER {name} INSTEAD OF {op} ON {q(view)} FOR EACH ROW BEGIN {statement} END")
        con.execute(_probe_statement(op, view, columns)).fetchall()
        return None
    except sqlite3.Error as e:
        return str(e)
    finally:
        con.execute(f"DROP TRIGGER IF EXISTS {name}")


def _blame(con: sqlite3.Connection, op: str, view: str, body: list[tuple[Any, ...]], columns: list[str],
           error: Exception) -> list[str]:
    """Which statements of a trigger SQLite refuses, each tried in a trigger of its own; a write that merges
    several entries' expressions (a new row's values, a change's) is taken apart to name the entry."""
    out = []
    for item in body:
        sid, statement, parts = item[0], item[1], (item[2] if len(item) > 2 else [])
        problem = _refused(con, op, view, columns, statement)
        if problem is None:
            continue
        named = [(pid, expr, e) for pid, expr in parts
                 if (e := _refused(con, op, view, columns, f"SELECT ({expr});")) is not None]
        if named:
            out += [f"entry {pid} ({view}, {op}): {e}: {expr[:300]}" for pid, expr, e in named]
        else:
            out.append(f"{'entry ' + sid if sid else 'ExoApp'} ({view}, {op}): {problem}: {statement[:300]}")
    return out or [f"{view} {op}: {error}"]


def _install(con: sqlite3.Connection, name: str, op: str, view: str, body: list[tuple[Any, ...]]) -> list[str]:
    try:
        con.execute(_trigger(name, op, view, body))
        return []
    except sqlite3.Error as e:
        columns = [r[1] for r in con.execute(f"PRAGMA table_info({q(view)})")]
        return _blame(con, op, view, body, columns, e)


def _explain(con: sqlite3.Connection, p: _Plan, view: str,
             bodies: dict[tuple[str, str], list[tuple[str | None, str]]]) -> list[str]:
    """Each write on `view` compiled (EXPLAIN), which compiles its trigger and every trigger it fires; a trigger
    that does not compile is taken apart to name its statements that SQLite refuses."""
    columns = [c.name for c in p.shown]
    out = []
    for op in ("INSERT", "UPDATE", "DELETE"):
        try:
            con.execute(_probe_statement(op, view, columns)).fetchall()
        except sqlite3.Error as e:
            con.execute(f"DROP TRIGGER IF EXISTS {q(_trigger_name(p.t.name, view, op))}")
            out += _blame(con, op, view, bodies[(view, op)], columns, e)
    return out
