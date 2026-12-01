"""A run's end state, for grading (../README.md §채점): the check SELECTs run on it, and what the run changed is read
from it. The harness keeps an end state as end/tables.json (every table's md5 and row count, and which tables differ
from the start database's) and end/rows/<table>.jsonl.gz (every row of a table that differs, as row_to_json text; harness/capture.py), not as a
database. Two readers give the same two answers:

  PgScratch   (casablanca) a scratch copy of the condition's start database, where each run is applied inside one
              transaction that is rolled back: for each changed table the start rows are read, the table is
              emptied and the end rows are put in (triggers and foreign keys off, as a superuser), the SELECTs run,
              and the transaction ends. The copy is dropped when the reader is closed.
  JsonScratch (tests)      the same over an SQLite memory database built from a start file {table: [row, ...]}, so the
              grading code runs where no PostgreSQL is. Check SELECTs of the plain kind (no PostgreSQL-only syntax)
              give the same on both.

    reader.evaluate(end_dir, sqls) -> {"rows": [<rows of each SELECT, or None>], "errors": [<message or None>],
                                       "diff": {table: {"added": [...], "removed": [...], "n_added": n,
                                                        "n_removed": n}},
                                       "cells": {table: <cell_diff>}}

What the app keeps outside its database (end/extra.json, harness/capture.py write_extra: condition 1 of ListenBrainz
keeps each user's playing-now track in Redis, which the port keeps in its table playing_now) is a table of the first
schema too: each reader builds it with its columns and key, holds the start rows the end state carries and then its
end rows, so its check SELECTs read it and its rows are compared as any changed table's are. A table the start database
has is never built this way.

A row is "added" when the end has it and the start does not, "removed" the other way round, so a row whose value
changed is one removed (its old text) and one added (its new text). `diff` holds only tables that differ in rows (a
table whose md5 differs but whose rows are the same text, which cannot happen, is left out). `cells` says the same of
each of those tables cell by cell (cell_diff): the rows by their primary key (PgScratch reads it from the database,
JsonScratch takes `id` when every row has one), which of them were updated and in which columns, deleted or added,
or, for a table without a key, every row that differs on each side. Standard library and psycopg (casablanca's
python3) for PgScratch.
"""
from __future__ import annotations

import datetime as dt
import decimal
import gzip
import json
import sqlite3
import threading
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

SAMPLE = 5  # rows of each side kept in a diff, as examples


def read_extra(end: Path) -> dict[str, dict[str, Any]]:
    """end/extra.json's tables (harness/capture.py write_extra: what the app keeps outside its database, as tables of
    the port, each with its columns, key, start rows and end rows), or {} for an end state without them."""
    path = Path(end) / "extra.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("tables") or {}


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def read_end(end: Path) -> tuple[dict[str, Any], dict[str, list[str]]]:
    """end/tables.json and the rows (row_to_json text) of every table it lists as changed."""
    summary = json.loads((end / "tables.json").read_text(encoding="utf-8"))
    rows: dict[str, list[str]] = {}
    for t in summary["changed"]:
        with gzip.open(end / "rows" / f"{t}.jsonl.gz", "rt", encoding="utf-8") as f:
            rows[t] = [line.rstrip("\n") for line in f if line.strip()]
    return summary, rows


def diff_rows(start: list[str], end: list[str]) -> dict[str, Any] | None:
    s, e = Counter(start), Counter(end)
    added, removed = list((e - s).elements()), list((s - e).elements())
    if not added and not removed:
        return None
    return {"added": added[:SAMPLE], "removed": removed[:SAMPLE], "n_added": len(added), "n_removed": len(removed)}


def _by_key(rows: list[str], key: list[str]) -> dict[str, dict[str, Any]] | None:
    """Rows (row_to_json text) by their key's values (the JSON text of the list); None when a row lacks a key column
    or two rows share a key."""
    out: dict[str, dict[str, Any]] = {}
    for text in rows:
        r = json.loads(text)
        if any(k not in r for k in key):
            return None
        k = json.dumps([r[c] for c in key])
        if k in out:
            return None
        out[k] = r
    return out


def cell_diff(start: list[str], end: list[str], key: list[str]) -> dict[str, Any]:
    """A table's change cell by cell: with a key, {"key", "updated": {key: {column: [old, new]}}, "deleted": [key],
    "added": [key], "deleted_rows": {key: row}, "added_rows": {key: row}}, a row being the same row when its key is;
    without one (or when the rows do not keep it unique), {"key": [], "removed": [row], "added": [row]}, every row that
    one side has more of than the other."""
    s = _by_key(start, key) if key else None
    e = _by_key(end, key) if s is not None else None
    if s is None or e is None:
        a, b = Counter(start), Counter(end)
        return {"key": [], "removed": [json.loads(r) for r in (a - b).elements()],
                "added": [json.loads(r) for r in (b - a).elements()]}
    updated = {}
    for k in sorted(s.keys() & e.keys()):
        old, new = s[k], e[k]
        cols = {c: [old.get(c), new.get(c)] for c in sorted(set(old) | set(new)) if old.get(c) != new.get(c)}
        if cols:
            updated[k] = cols
    deleted, added = sorted(s.keys() - e.keys()), sorted(e.keys() - s.keys())
    return {"key": list(key), "updated": updated, "deleted": deleted, "added": added,
            "deleted_rows": {k: s[k] for k in deleted}, "added_rows": {k: e[k] for k in added}}


def cell_for(kind: str, cell: Any) -> Any:
    """A database value in the form values.from_rows reads for a check of this kind."""
    if isinstance(cell, bool):
        return ("yes" if cell else "no") if kind == "yes_no" else cell
    if isinstance(cell, decimal.Decimal):
        return float(cell)
    if kind == "date" and isinstance(cell, (dt.date, dt.datetime)):
        return cell.strftime("%Y-%m-%d")
    if kind == "time" and isinstance(cell, (dt.time, dt.datetime)):
        return cell.strftime("%H:%M")
    if kind == "date" and isinstance(cell, str) and len(cell) > 10 and cell[10] in "T ":
        return cell[:10]
    if kind == "time" and isinstance(cell, str) and len(cell) > 5 and cell[2] == ":":
        return cell[:5]
    return cell


class JsonScratch:
    """The SQLite stand-in: the start file is {table: [row dict, ...]} (every table of the start state)."""

    def __init__(self, start_file: Path):
        self.start = json.loads(Path(start_file).read_text(encoding="utf-8"))

    def evaluate(self, end: Path, sqls: list[str]) -> dict[str, Any]:
        summary, end_rows = read_end(end)
        db = sqlite3.connect(":memory:")
        diff: dict[str, Any] = {}
        cells: dict[str, Any] = {}
        tables = {t: [json.dumps(r, sort_keys=True) for r in rows] for t, rows in self.start.items()}
        for t, rows in end_rows.items():
            end_rows[t] = [json.dumps(json.loads(r), sort_keys=True) for r in rows]
            d = diff_rows(tables.get(t, []), end_rows[t])
            if d:
                diff[t] = d
                both = [json.loads(r) for r in tables.get(t, []) + end_rows[t]]
                cells[t] = cell_diff(tables.get(t, []), end_rows[t], ["id"] if all("id" in r for r in both) else [])
            tables[t] = end_rows[t]
        extra_columns: dict[str, list[str]] = {}
        for t, spec in read_extra(end).items():  # kept outside the app's database: its own start and end rows
            if t in self.start:
                continue
            old = [json.dumps(r, sort_keys=True) for r in spec.get("start") or []]
            new = [json.dumps(r, sort_keys=True) for r in spec.get("end") or []]
            d = diff_rows(old, new)
            if d:
                diff[t] = d
                cells[t] = cell_diff(old, new, list(spec.get("key") or []))
            tables[t] = new
            extra_columns[t] = [c for c, _ in spec["columns"]]
        for t, rows in tables.items():
            parsed = [json.loads(r) for r in rows]
            columns = list(self.start.get(t, [{}])[0].keys()) if self.start.get(t) else \
                extra_columns.get(t) or (list(parsed[0]) if parsed else [])
            columns = columns or ["id"]
            db.execute(f'CREATE TABLE "{t}" ({", ".join(chr(34) + c + chr(34) for c in columns)})')
            for r in parsed:
                db.execute(f'INSERT INTO "{t}" VALUES ({", ".join("?" * len(columns))})',
                           [r.get(c) if not isinstance(r.get(c), (dict, list)) else json.dumps(r.get(c)) for c in columns])
        rows_out: list[Any] = []
        errors: list[str | None] = []
        for sql in sqls:
            try:
                rows_out.append([list(r) for r in db.execute(sql).fetchall()])
                errors.append(None)
            except sqlite3.Error as e:
                rows_out.append(None)
                errors.append(str(e)[:300])
        db.close()
        return {"rows": rows_out, "errors": errors, "diff": diff, "cells": cells}

    def close(self) -> None:
        pass


class PgScratch:
    """A scratch database made from the condition's start database, one per reader (so one per grading thread)."""

    COPY_LOCK = threading.Lock()

    def __init__(self, admin: str, start_db: str, base: str):
        import psycopg  # noqa: PLC0415 - casablanca's python3
        from psycopg.conninfo import make_conninfo  # noqa: PLC0415
        self.admin, self.start_db, self.base = admin, start_db, base
        self.name = f"gr_{uuid.uuid4().hex[:12]}"
        with PgScratch.COPY_LOCK:  # PostgreSQL copies a template nobody else is copying from
            for attempt in range(60):
                try:
                    with psycopg.connect(admin, autocommit=True) as c:
                        c.execute(f'CREATE DATABASE "{self.name}" TEMPLATE "{start_db}"')
                    break
                except psycopg.errors.ObjectInUse:
                    time.sleep(2)
            else:
                raise RuntimeError(f"the start database {start_db} stayed in use for 120 s")
        self.conn = psycopg.connect(make_conninfo(admin, dbname=self.name), autocommit=True)
        self._rels: dict[str, str] | None = None
        self._columns: dict[str, list[str]] = {}
        self._keys: dict[str, list[str]] = {}

    def _key(self, rel: str) -> list[str]:
        """The primary key's columns of `rel`, in key order; empty when it has none."""
        if rel not in self._keys:
            self._keys[rel] = [r[0] for r in self.conn.execute(
                "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid "
                "AND a.attnum = ANY(i.indkey) WHERE i.indrelid = %s::regclass AND i.indisprimary "
                "ORDER BY array_position(i.indkey::int2[], a.attnum)", [rel]).fetchall()]
        return self._keys[rel]

    def _relations(self) -> dict[str, str]:
        if self._rels is None:
            names = [s.strip() for s in self.base.split(",") if s.strip()]
            rows = self.conn.execute(
                "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p') AND NOT c.relispartition", [names]).fetchall()
            q = lambda x: '"' + x.replace('"', '""') + '"'  # noqa: E731
            self._rels = {(t if s == names[0] else f"{s}__{t}"): f"{q(s)}.{q(t)}" for s, t in rows}
        return self._rels

    def _insertable(self, rel: str) -> list[str]:
        if rel not in self._columns:
            self._columns[rel] = [r[0] for r in self.conn.execute(
                "SELECT a.attname FROM pg_attribute a WHERE a.attrelid = %s::regclass AND a.attnum > 0 "
                "AND NOT a.attisdropped AND a.attgenerated = ''", [rel]).fetchall()]
        return self._columns[rel]

    def evaluate(self, end: Path, sqls: list[str]) -> dict[str, Any]:
        summary, end_rows = read_end(end)
        rels = self._relations()
        diff: dict[str, Any] = {}
        cells: dict[str, Any] = {}
        rows_out: list[Any] = []
        errors: list[str | None] = []
        names = [s.strip() for s in self.base.split(",") if s.strip()]
        with self.conn.transaction(force_rollback=True):
            self.conn.execute("SET LOCAL session_replication_role = replica")
            self.conn.execute("SET LOCAL search_path = " + ", ".join('"' + n + '"' for n in names))
            for t, new in end_rows.items():
                rel = rels.get(t)
                if rel is None:
                    diff[t] = {"added": new[:SAMPLE], "removed": [], "n_added": len(new), "n_removed": 0,
                               "note": "a table the start database does not have"}
                    cells[t] = cell_diff([], new, [])
                    continue
                old = [r[0] for r in self.conn.execute(f"SELECT row_to_json(t)::text FROM {rel} t").fetchall()]
                d = diff_rows(old, new)
                if d:
                    diff[t] = d
                    cells[t] = cell_diff(old, new, self._key(rel))
                cols = ", ".join('"' + c + '"' for c in self._insertable(rel))
                self.conn.execute(f"DELETE FROM {rel}")
                for i in range(0, len(new), 2000):
                    chunk = "[" + ",".join(new[i:i + 2000]) + "]"
                    self.conn.execute(f"INSERT INTO {rel} ({cols}) SELECT {cols} FROM json_populate_recordset("
                                      f"NULL::{rel}, %s::json)", [chunk])
            for t, spec in read_extra(end).items():  # kept outside the app's database (condition 1's Redis)
                if t in rels:  # a port holds the table in its database: its rows are the end state's own
                    continue
                rel = f"{_q(names[0])}.{_q(t)}"
                key = list(spec.get("key") or [])
                pk = f", PRIMARY KEY ({', '.join(_q(k) for k in key)})" if key else ""
                self.conn.execute(f"CREATE TABLE {rel} ("
                                  + ", ".join(f"{_q(c)} {kind}" for c, kind in spec["columns"]) + pk + ")")
                cols = ", ".join(_q(c) for c, _ in spec["columns"])

                def held(rows: list[dict[str, Any]], rel: str = rel, cols: str = cols) -> list[str]:
                    """The table holding exactly `rows`, read back as the other tables' rows are."""
                    self.conn.execute(f"DELETE FROM {rel}")
                    if rows:
                        self.conn.execute(f"INSERT INTO {rel} ({cols}) SELECT {cols} FROM json_populate_recordset("
                                          f"NULL::{rel}, %s::json)", [json.dumps(rows, ensure_ascii=False)])
                    return [r[0] for r in self.conn.execute(f"SELECT row_to_json(t)::text FROM {rel} t").fetchall()]
                old, new = held(spec.get("start") or []), held(spec.get("end") or [])
                d = diff_rows(old, new)
                if d:
                    diff[t] = d
                    cells[t] = cell_diff(old, new, key)
            for sql in sqls:
                try:
                    with self.conn.transaction():  # a savepoint: one failing SELECT leaves the others usable
                        rows_out.append([list(r) for r in self.conn.execute(sql).fetchall()])
                    errors.append(None)
                except Exception as e:  # noqa: BLE001
                    rows_out.append(None)
                    errors.append(str(e).strip()[:300])
        return {"rows": rows_out, "errors": errors, "diff": diff, "cells": cells}

    def close(self) -> None:
        import psycopg  # noqa: PLC0415
        self.conn.close()
        with psycopg.connect(self.admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{self.name}" WITH (FORCE)')


class PerThread:
    """One reader per thread of a pool (a PostgreSQL connection is not shared), all closed together."""

    def __init__(self, make):
        self.make, self.local, self.readers, self.lock = make, threading.local(), [], threading.Lock()

    def get(self):
        if not hasattr(self.local, "reader"):
            reader = self.make()
            with self.lock:
                self.readers.append(reader)
            self.local.reader = reader
        return self.local.reader

    def evaluate(self, end: Path, sqls: list[str]) -> dict[str, Any]:
        return self.get().evaluate(end, sqls)

    def close(self) -> None:
        for r in self.readers:
            r.close()
