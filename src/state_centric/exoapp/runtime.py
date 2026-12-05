"""The built layer at run time: `apis.sql` for an agent, and the connections the pipeline's other steps use.

ExoApp has the interface of Tasks.org's hand-written exoapp_tasksorg.TasksOrgExoApp, so the code that runs and
grades the experiments takes it in that class's place (README.md, "파이프라인과 맞물리는 이름"):

    ExoApp(db, work, now_utc=..., local=True)    a port built from the user database `db` into work/tables.db
                                                 (a class made by ExoApp.configured(schema, compiled, zone))
    ExoApp(None, now_utc=..., tables=<path>)     a layer built earlier, which it goes on changing
    .query(sql, params) = .execute(...)          rows for a SELECT; {"rows_changed", "results"} for a change
    .show_table_descriptions(app_name), .show_table_doc(app_name, table_name)
    .as_app(sql)                                 one statement on the _base_ tables, as the app itself
    ._connect(local=None) -> (con, internal)     the layer attached under the app's name, its functions on
    .set_now(now_utc), .path, .counts, .calls, .now_utc, .local

With local=False the agent's SQL over <app>.<table> reads and writes the stored form (_exoapp_ms_<table>) and
SQL's 'now' is UTC, as the log converter and the API side's tools write. open_tables() gives a connection with
the layer as its main schema, as exoapp_tasksorg.open_tables does; a plain sqlite3 connection reads the stored
form and the _base_ tables, never the agent's views (they call the layer's functions).

trial() runs writes on a copy of a layer and reports, for each, whether it was taken and what it left: what the
LLM step needs to try example writes and compiled SQL on.
"""
from __future__ import annotations

import json
import random as random_module
import re
import shutil
import uuid
import sqlite3
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import appcode, describe, layer, timeforms
from .layer import BASE, LOG, META, RUNTIME_LOG, STORED
from .sqltext import q

_HIDDEN = ("sqlite_", BASE, "_exoapp_")
_SCHEMA_ACTIONS = {getattr(sqlite3, name) for name in dir(sqlite3) if name.startswith(("SQLITE_CREATE_", "SQLITE_DROP_"))
                   or name in ("SQLITE_ALTER_TABLE", "SQLITE_ATTACH", "SQLITE_DETACH", "SQLITE_PRAGMA",
                               "SQLITE_REINDEX", "SQLITE_ANALYZE")}


def read_meta(path: Path | str) -> dict[str, Any]:
    """A built layer's record (layer.py, the _exoapp_meta table)."""
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = con.execute(f"SELECT key, value FROM {q(META)}").fetchall()
    except sqlite3.Error as e:
        raise ValueError(f"{path} is not an ExoApp layer: {e}") from None
    finally:
        con.close()
    meta = {k: json.loads(v) for k, v in rows}
    if meta.get("format") != layer.FORMAT:
        raise ValueError(f"{path} is a layer of format {meta.get('format')!r}, not {layer.FORMAT!r}")
    return meta


def register(con: sqlite3.Connection, meta: dict[str, Any], now_utc: str, local: bool) -> None:
    """The layer's functions on `con`: its time functions and clock, and the app code SQL calls."""
    zone = ZoneInfo(meta["zone"])
    timeforms.register(con, zone=zone, now_utc=now_utc, local=local)
    appcode.register(con, meta.get("app_code") or [], [tuple(f) for f in meta.get("functions") or []], zone)
    con.execute("PRAGMA foreign_keys = OFF")  # the _base_ tables' triggers keep the app's foreign keys
    con.execute("PRAGMA recursive_triggers = ON")  # a foreign key to its own table cascades through it


def seeded(con: sqlite3.Connection, rng: random_module.Random, now_utc: str, zone: ZoneInfo) -> None:
    """SQLite's random() and exoapp_uuid() on `con` drawn from `rng`."""
    con.create_function("random", 0, lambda: rng.getrandbits(64) - (1 << 63))

    def new_uuid(version: Any) -> str:
        if version == "v4":
            return str(uuid.UUID(int=rng.getrandbits(128), version=4))
        if version == "v7":  # (uuid.UUID takes version=7 only from Python 3.14)
            value = (timeforms.now_value("epoch ms", now_utc, zone) << 80) | rng.getrandbits(80)
            value = (value & ~(0xF << 76)) | (0x7 << 76)
            return str(uuid.UUID(int=(value & ~(0x3 << 62)) | (0x2 << 62)))
        raise ValueError(f"exoapp_uuid takes 'v4' or 'v7', not {version!r}")

    con.create_function("exoapp_uuid", 1, new_uuid)


def open_tables(path: Path | str, now_utc: str, local: bool = True) -> sqlite3.Connection:
    """A connection with the layer as its main schema and its functions on, at `now_utc` (local time with
    `local`), with no authorizer: exoapp_tasksorg.open_tables for a generated layer."""
    meta = read_meta(path)
    con = sqlite3.connect(path)
    register(con, meta, now_utc, local)
    return con


def sql_message(error: Exception, app: str) -> str:
    """An SQLite error as the agent reads it: internal names (_base_<table>) shown as the app's tables."""
    message = str(error)
    if "only execute one statement at a time" in message:  # ProgrammingError on 3.12+, sqlite3.Warning on 3.10
        return "one statement per call"
    message = re.sub(rf"\b{BASE}(\w+)", rf"{app}.\1", message)
    message = re.sub(rf"\b{STORED}(\w+)", rf"{app}.\1", message)
    if message.startswith("no such table"):
        return message + f" — tables are written {app}.<table> and listed by " \
                         f"apis.sql.show_table_descriptions(app_name='{app}')"
    if message == "not authorized" or (message.startswith("access to ") and message.endswith(" is prohibited")):
        return "only the tables listed by apis.sql.show_table_descriptions can be read and changed, and the " \
               "database's structure cannot be changed"
    if "RETURNING" in message.upper():
        return message + " — RETURNING does not work on these tables; a change returns the keys of the rows it changed"
    return message


class ExoApp:
    """`apis.sql` over one built layer."""

    schema_file: Path | None = None
    compiled_file: Path | None = None
    zone: str | None = None
    build_options: dict[str, Any] = {}

    @classmethod
    def configured(cls, schema: Path | str, compiled: Path | str, zone: str, **options: Any) -> type[ExoApp]:
        """A class that builds its layer from a user database, as TasksOrgExoApp(db, work, ...) does: the port of
        `schema` with its compiled artifact, in the user's `zone`. options go to layer.build_files."""
        return type("ConfiguredExoApp", (cls,), {"schema_file": Path(schema), "compiled_file": Path(compiled),
                                                 "zone": zone, "build_options": dict(options)})

    def __init__(self, db: Path | str | None = None, work: Path | str | None = None, *, now_utc: str,
                 tables: Path | str | None = None, local: bool = True, seed: int | None = None):
        """seed makes SQLite's random() and exoapp_uuid() a seeded sequence over this object's statements, so two
        layers that behave alike leave the same rows (testing.py); None keeps them random."""
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self._seed, self._statements = seed, 0
        self._rng = random_module.Random(seed) if seed is not None else None
        self.now_utc = now_utc
        self.local = local
        self.calls: list[dict[str, Any]] = []
        self.counts: dict[str, int] = {}
        self._handlers: dict[str, list[Callable[[str, Any], None]]] = {}
        if tables is not None:
            self.path = Path(tables)
        else:
            if self.schema_file is None or self.compiled_file is None or self.zone is None:
                raise ValueError("a layer is built from a user database by a class from ExoApp.configured(schema, "
                                 "compiled, zone); or pass tables=<a built layer>")
            if work is None:
                self._tmp = tempfile.TemporaryDirectory(prefix="exoapp_")
                work = self._tmp.name
            Path(work).mkdir(parents=True, exist_ok=True)
            self.path = Path(work) / "tables.db"
            report = layer.build_files(self.schema_file, self.compiled_file, self.path, zone=self.zone,
                                       source_db=db, **self.build_options)
            self.counts = report["tables"]
        self.meta = read_meta(self.path)
        self.app = self.meta["app"]
        self.tables = self.meta["tables"]

    def set_now(self, now_utc: str) -> None:
        self.now_utc = now_utc

    def on_runtime(self, table: str, handler: Callable[[str, Any], None]) -> None:
        """Call handler(op, rowid) for each change to a runtime table that an agent's statement made, its effects'
        among them, once the statement is kept: how the app code that follows runtime state hears of it."""
        if self.tables.get(table, {}).get("state") != "runtime":
            raise ValueError(f"{table} is not a runtime table of {self.app}")
        self._handlers.setdefault(table, []).append(handler)

    # ── docs ────────────────────────────────────────────────────────────────────────────────────────────────
    def _check_app(self, app_name: Any) -> None:
        if app_name not in (None, self.app):
            raise Exception(f"there is no app named {app_name!r} here; the one app is {self.app!r}")

    def show_table_descriptions(self, app_name: str | None = None) -> list[dict[str, str]]:
        self._check_app(app_name)
        return describe.table_descriptions(self.meta["description"])

    def show_table_doc(self, app_name: str | None = None, table_name: str = "") -> dict[str, Any]:
        self._check_app(app_name)
        doc = describe.table_doc(self.meta["description"], str(table_name))
        if doc is None:
            raise Exception(f"no table {table_name!r}; list the tables with "
                            f"apis.sql.show_table_descriptions(app_name='{self.app}')")
        return doc

    # ── SQL ─────────────────────────────────────────────────────────────────────────────────────────────────
    def _connect(self, local: bool | None = None) -> tuple[sqlite3.Connection, list[bool]]:
        """A connection with the layer attached under the app's name and its clock in local time unless `local`
        (by default this one's) is False; while internal[0] is False, SQL may read and change only the agent's
        tables (with local=False, their stored form), never _base_*, the log, the record or the schema."""
        local = self.local if local is None else local
        con = sqlite3.connect(":memory:")
        con.execute(f"ATTACH DATABASE ? AS {q(self.app)}", (str(self.path),))
        register(con, self.meta, self.now_utc, local)
        if self._rng is not None:  # each statement its own sequence: what a refused one drew does not shift the next
            self._statements += 1
            self._rng.seed(f"{self._seed}:{self._statements}")
            seeded(con, self._rng, self.now_utc, ZoneInfo(self.meta["zone"]))
        internal = [True]

        def authorize(action: int, arg1: Any, arg2: Any, dbname: Any, source: Any) -> int:
            if internal[0] or source is not None:  # ExoApp's own statements, views and triggers
                return sqlite3.SQLITE_OK
            if action in _SCHEMA_ACTIONS:
                return sqlite3.SQLITE_DENY
            name = str(arg1 or "").lower()
            hidden = name.startswith(_HIDDEN) and (local or not name.startswith(STORED))
            if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE) and hidden:
                return sqlite3.SQLITE_DENY
            # a read of a column; SQLite also checks a view's table with no column (and no source) when it folds
            # the view into a query, which shows nothing the view does not
            if action == sqlite3.SQLITE_READ and hidden and arg2:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        con.set_authorizer(authorize)
        return con, internal

    def stored_names(self, sql: str) -> str:
        """SQL over the agent's tables (<app>.<table>) turned to their stored form (<app>._exoapp_ms_<table>)."""
        tables = {t.lower(): t for t in self.tables}

        def swap(match: re.Match[str]) -> str:
            table = tables.get((match.group(1) or match.group(2)).lower())
            return f"{self.app}.{q(STORED + table)}" if table else match.group(0)

        return re.sub(rf'\b{re.escape(self.app)}\.(?:"([^"]+)"|(\w+))', swap, sql, flags=re.I)

    def query(self, sql: Any = None, params: Any = None) -> Any:
        record: dict[str, Any] = {"sql": sql, "params": params}
        self.calls.append(record)
        if not isinstance(sql, str) or not sql.strip():
            raise Exception("apis.sql.execute needs SQL as a string (sql=...).")
        if not self.local:
            sql = self.stored_names(sql)
        con, internal = self._connect()
        try:
            last = con.execute(f"SELECT COALESCE(MAX(seq), 0) FROM {self.app}.{q(LOG)}").fetchone()[0]
            last_runtime = con.execute(f"SELECT COALESCE(MAX(seq), 0) FROM {self.app}.{q(RUNTIME_LOG)}").fetchone()[0]
            internal[0] = False
            try:
                cursor = con.execute(sql, params) if params is not None else con.execute(sql)
                names = [d[0] for d in cursor.description or ()]
                rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()] if cursor.description else None
            except (sqlite3.Error, sqlite3.Warning) as e:
                con.rollback()
                record["error"] = sql_message(e, self.app)
                raise Exception(f"SQL error: {record['error']}") from None
            internal[0] = True
            if rows is not None:
                con.rollback()  # a SELECT changes nothing (a write in a CTE is not SQLite's)
                record["rows"] = len(rows)
                return rows
            changed = self._changes(con, last)
            runtime_changes = con.execute(f"SELECT op, tbl, rid FROM {self.app}.{q(RUNTIME_LOG)} WHERE seq > ? ORDER "
                                          "BY seq", (last_runtime,)).fetchall()
            con.commit()
            record["writes"] = [[op, tbl, key] for op, tbl, key, _ in changed]
            for op, tbl, rid in runtime_changes:  # after the commit: the app code sees the state the agent left
                for handler in self._handlers.get(tbl, []):
                    handler(op, rid)
            return {"rows_changed": len(changed), "results": [self._result(tbl, key) for _, tbl, key, _ in changed]}
        finally:
            con.close()

    execute = query

    def _changes(self, con: sqlite3.Connection, after: int) -> list[tuple[str, str, Any, Any]]:
        """The rows a statement changed, once each (a row matched by all its columns can be logged twice)."""
        seen, out = set(), []
        for op, tbl, key, rid in con.execute(f"SELECT op, tbl, key, rid FROM {self.app}.{q(LOG)} WHERE seq > ? "
                                             "ORDER BY seq", (after,)):
            mark = (op, tbl, rid if rid is not None else key)
            if mark in seen:
                continue
            seen.add(mark)
            out.append((op, tbl, key, rid))
        return out

    def _result(self, table: str, key: Any) -> dict[str, Any]:
        columns = self.tables.get(table, {}).get("key") or []
        if not columns:
            return {}
        if len(columns) == 1:
            return {columns[0]: key}
        return json.loads(key) if isinstance(key, str) else {}

    def as_app(self, sql: str, params: Any = None) -> int:
        """One statement as the app itself, on the _base_ tables with no rule checked (the app's own foreign keys
        still hold): what the app does by itself. Only the steps that fill state call it; the agent never gets
        it. Returns the rows changed."""
        tables = {t.lower(): t for t in self.tables} | {t.lower(): t for t in self.meta.get("other_tables", {})}

        def swap(match: re.Match[str]) -> str:
            table = tables.get((match.group(1) or match.group(2)).lower())
            return f"{self.app}.{q(BASE + table)}" if table else match.group(0)

        con, _ = self._connect(local=False)
        try:
            n = con.execute(re.sub(rf'\b{re.escape(self.app)}\.(?:"([^"]+)"|(\w+))', swap, sql, flags=re.I),
                            params if params is not None else ()).rowcount
            con.commit()
            return n
        except sqlite3.Error as e:
            con.rollback()
            raise Exception(f"SQL error (as the app): {sql_message(e, self.app)}") from None
        finally:
            con.close()


# ── trying writes, for the LLM step ─────────────────────────────────────────────────────────────────────────
def snapshot(path: Path | str) -> dict[str, list[dict[str, Any]]]:
    """Every table's rows in the stored form, read with a plain connection (as the grader reads them)."""
    meta = read_meta(path)
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return {t: [dict(r) for r in con.execute(f"SELECT * FROM {q(STORED + t)}")] for t in meta["tables"]}
    finally:
        con.close()


def diff(before: dict[str, list[dict[str, Any]]], after: dict[str, list[dict[str, Any]]],
         keys: dict[str, list[str]]) -> dict[str, dict[str, Any]]:
    """What changed per table: rows added and removed, and for a table with a key the rows changed, by key."""
    out: dict[str, dict[str, Any]] = {}
    for table in after:
        old, new = before.get(table, []), after[table]
        key = keys.get(table) or []
        if key:
            by_old = {tuple(r[k] for k in key): r for r in old}
            by_new = {tuple(r[k] for k in key): r for r in new}
            added = [r for k, r in by_new.items() if k not in by_old]
            removed = [r for k, r in by_old.items() if k not in by_new]
            changed = {json.dumps(list(k), default=str): {c: [by_old[k][c], r[c]] for c in r if by_old[k].get(c) != r[c]}
                       for k, r in by_new.items() if k in by_old and by_old[k] != r}
        else:
            rest = [json.dumps(r, sort_keys=True, default=str) for r in old]
            added = []
            for r in new:
                text = json.dumps(r, sort_keys=True, default=str)
                if text in rest:
                    rest.remove(text)
                else:
                    added.append(r)
            removed, changed = [json.loads(x) for x in rest], {}
        if added or removed or changed:
            out[table] = {"added": added, "removed": removed, "changed": changed}
    return out


def trial(tables: Path | str, writes: list[str | tuple[str, Any]], *, now_utc: str, local: bool = True
          ) -> dict[str, Any]:
    """`writes` in turn on a copy of the layer at `now_utc`: for each, the result or the refusal (with the id
    its message starts with, e.g. sets.R1), and in the end what changed in the stored form."""
    with tempfile.TemporaryDirectory(prefix="exoapp_trial_") as tmp:
        copy = Path(tmp) / "tables.db"
        shutil.copy(tables, copy)
        app = ExoApp(None, now_utc=now_utc, tables=copy, local=local)
        before = snapshot(copy)
        outcomes = []
        for w in writes:
            sql, params = (w, None) if isinstance(w, str) else (w[0], w[1])
            try:
                outcomes.append({"sql": sql, "taken": True, "result": app.query(sql, params)})
            except Exception as e:  # noqa: BLE001 - a refusal is an outcome
                message = str(e).removeprefix("SQL error: ")
                m = re.match(r"([A-Za-z_]\w*\.(?:[CR]\d+|access|key\.\S+?)):", message)
                outcomes.append({"sql": sql, "taken": False, "error": message, "id": m.group(1) if m else None})
        after = snapshot(copy)
        keys = {t: d.get("key") or [] for t, d in app.tables.items()}
        return {"outcomes": outcomes, "changed": diff(before, after, keys)}
