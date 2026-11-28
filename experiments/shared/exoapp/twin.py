"""Step 4, the twin copies (README.md, "LLM 단계"; the port's step 5 in ../../conversion/README.md): the same changes
go through the app's own API and through the ExoApp layer, each on its own copy of one user database, and the
stored rows left are compared.

A case is one change written both ways: the API calls (tool, arguments) and the agent's SQL. The app's side is an
adapter with start(db, work, now_local), call(tool, arguments) and stop() -> the database it leaves; it also names
the columns whose values cannot match (a uuid the app draws, a time its clock stamps). The cases run in turn on
both sides, so later ones see what earlier ones left, and the stored rows of the schema's tables are compared at
the end, row by row by the app's primary key. A case taken on one side and refused on the other is a difference
too. An adapter lives in its app's folder (cli.py ADAPTERS): ../../conversion/tasksorg/twin_tasksorg.py is the
one for hypothesis 1's MCP server of Tasks.org 15.13.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from . import layer, runtime, timeforms
from .sqltext import q


@dataclass
class Case:
    name: str
    api: list[tuple[str, dict[str, Any]]]
    sql: list[str]
    tables: list[str] = field(default_factory=list)  # the tables it changes (all compared anyway)


class AppAPI(Protocol):
    ignore: dict[str, set[str]]

    def start(self, db: Path, work: Path, now_local: datetime) -> None: ...

    def call(self, tool: str, arguments: dict[str, Any]) -> Any: ...

    def stop(self) -> Path: ...


def _rows(con: sqlite3.Connection, table: str, key: list[str]) -> dict[Any, dict[str, Any]]:
    con.row_factory = sqlite3.Row
    out = {}
    for r in con.execute(f"SELECT * FROM {q(table)}"):
        d = dict(r)
        out[tuple(d[k] for k in key) if key else json.dumps(d, sort_keys=True, default=str)] = d
    return out


def compare(app_db: Path, layer_db: Path, tables: list[str], ignore: dict[str, set[str]]) -> list[str]:
    """Where the stored rows differ: each table of the app's database against its _base_ table in the layer."""
    out = []
    a = sqlite3.connect(f"{Path(app_db).resolve().as_uri()}?mode=ro", uri=True)
    b = sqlite3.connect(f"{Path(layer_db).resolve().as_uri()}?mode=ro", uri=True)
    try:
        for t in tables:
            info = b.execute(f"PRAGMA table_info({q(layer.BASE + t)})").fetchall()
            key = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]
            try:
                app_rows = _rows(a, t, key)
            except sqlite3.Error as e:
                out.append(f"{t}: the app's database has no such table ({e})")
                continue
            ours = _rows(b, layer.BASE + t, key)
            skip = ignore.get(t, set())
            for k in sorted(set(app_rows) | set(ours), key=str):
                x, y = app_rows.get(k), ours.get(k)
                if x is None or y is None:
                    out.append(f"{t} {k}: only {'ExoApp' if x is None else 'the app'} has this row")
                    continue
                for c in sorted((set(x) & set(y)) - skip):
                    if x[c] != y[c]:
                        out.append(f"{t} {k} {c}: the app {x[c]!r}, ExoApp {y[c]!r}")
    finally:
        a.close()
        b.close()
    return out


def run(cases: list[Case], api: AppAPI, *, user_db: Path, build_layer: Callable[[Path, Path], Any],
        now_local: datetime, zone: str, work: Path, tables: list[str]) -> dict[str, Any]:
    """Every case through both sides on copies of `user_db`; build_layer(db, out) makes the layer over a copy (a
    port with the compiled artifact). Returns each case's outcomes and the differences of the stored rows."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    app_copy, layer_copy = work / "app_start.db", work / "layer_source.db"
    shutil.copy(user_db, app_copy)
    shutil.copy(user_db, layer_copy)
    outcomes: list[dict[str, Any]] = [{"case": c.name, "api": [], "sql": []} for c in cases]
    api.start(app_copy, work / "api", now_local)
    try:
        for c, o in zip(cases, outcomes, strict=True):
            for tool, arguments in c.api:
                try:
                    api.call(tool, arguments)
                    o["api"].append("taken")
                except Exception as e:  # noqa: BLE001 - the app's refusal is an outcome
                    o["api"].append(f"refused: {str(e)[:200]}")
    finally:
        app_end = api.stop()
    tables_db = work / "layer.db"
    build_layer(layer_copy, tables_db)
    now_utc = timeforms.utc_text(now_local, ZoneInfo(zone))
    exo = runtime.ExoApp(None, now_utc=now_utc, tables=tables_db)
    for c, o in zip(cases, outcomes, strict=True):
        for sql in c.sql:
            try:
                exo.query(sql)
                o["sql"].append("taken")
            except Exception as e:  # noqa: BLE001 - ExoApp's refusal is an outcome
                o["sql"].append(f"refused: {str(e).removeprefix('SQL error: ')[:200]}")
    differ = [o for o in outcomes if any(x.startswith("refused") for x in o["api"]) !=
              any(x.startswith("refused") for x in o["sql"])]
    return {"cases": outcomes, "taken_differently": [o["case"] for o in differ],
            "rows": compare(app_end, tables_db, tables, api.ignore)}
