"""The parts of an app module that do not depend on the app, for the apps after Tasks.org (../run.py, what an app's
folder gives; research-radar plan SP.8.32 4b). An app's app.py builds one frame and takes the names it makes:

    sys.path.insert(0, str(<experiments/shared/eval>))
    from appframe import Items, LayerApp

    FRAME = LayerApp(here=HERE, title="Firefly III", zone="America/Los_Angeles", zone_text="US Pacific time",
                     schema=HERE / "state_schema" / "6.7.9.md", compiled=HERE / "state_schema" / "6.7.9.compiled.json",
                     mode="port", fresh=fresh_db, items=Items("transaction_journals", "description"), api=api_apis)
    globals().update(FRAME.names())

A LayerApp is an app whose ExoApp side is the layer the generator (../exoapp/) builds from the app's state schema and
compiled artifact. In mode "port" the user databases are the app's own and every run builds its layer from a copy,
as Tasks.org's do (Firefly III, wger); in mode "new" there is no app database, so the user databases are layers
(hypothesis 3's builds the ExoApp way). AppFrame holds what the two kinds share with an app that has no layer (a
hypothesis 3 build the API way, ../../archived/new_app/), whose class says what its tables are.

What the names are for, and the frozen code that reads them (frozen: in the pre-registrations, never changed):
  - runner.py runs a request: ARMS, ZONE, ZONE_TEXT, user_db(pid), prompt_path(arm) and make_apis(...). It takes the
    person's name for the prompt from the users folder TODOLIST_DATA names, so a run of another category sets
    TODOLIST_DATA to that category's users folder (its personas.jsonl) and passes --requests its request set.
  - grade.py grades a run: end_tables, checks_for, check_rows, utc_text, touched, change, CHECKS, reopen and _rows.
    A new app grades through grade_app.py: the frozen grading with rule B on every change request and the answer
    judge of the app's category.
  - convert_logs.py turns a person's records into their user database through the app: TITLE, USERDB, fresh_db,
    writer, docs_text, state_text and export. Its rules and prompts are Tasks.org's, so another app's conversion is
    that app's own step (plan SP.8.32, 9).
Rules A and B of the grading read the person's items, the unit the person sees (eval/README.md §채점: Tasks.org's
to-dos), the way they read Tasks.org's: _rows(tables)["tasks"] holds every item by its key, with its name as
"title" and the key of the item it sits under as "parent", and touched() names a change to an item, or to a row that
belongs to one, "task:<key>". Items says which table, name column and parent column hold them.

What runs is the same as Tasks.org's (../../conversion/tasksorg/app.py): the ExoApp agent's apis.sql with the same
docs, a run's tables before and after it, the checks run at the request's moment, and what a run changed in the
person's terms. A LayerApp builds its layers like Tasks.org's generated ones (../../conversion/tasksorg/
exoapp_generated.py), from the app's frozen artifact; EXOAPP_DRAFT=1 builds drafts instead, for dry runs and tests
only (that module's draft()). The stored time forms the apps after Tasks.org need are added before any layer is
built or opened (../exoapp_additions.py).

For an API side: function_apis gives the agent an app's functions with AppWorld's documentation calls, recording
every call and its arguments in order; Server starts an app server over a run's copy of the user database and
frozen_clock_env stops its clock at the request's moment (eval/README.md §시계).
"""
from __future__ import annotations

import copy
import functools
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent  # experiments/shared/eval
SHARED = HERE.parent
sys.path[:0] = [p for p in (str(HERE), str(SHARED)) if p not in sys.path]
import exoapp_additions  # noqa: E402,F401  (installs itself on import, before any layer is built or opened)
from apis import SUPERVISOR_DOC, Apis, App, Supervisor  # noqa: E402
from exoapp import compiled, describe, layer, legacy, runtime, timeforms  # noqa: E402
from exoapp.schema import load as load_schema  # noqa: E402

SQL_FUNCTION = "apis.sql.query"  # what the agents call, as Tasks.org's do; the generator's own name is execute
LABELS = ("title", "name", "description", "label", "filename", "message")  # columns that name a row for a reader
DRAFT_ENV, CACHE_ENV = "EXOAPP_DRAFT", "EXOAPP_CACHE"
_FORMAT = "appframe/1"  # in the cache keys: what a cached file is made by
TASKSORG = SHARED.parent / "conversion" / "tasksorg"


@dataclass(frozen=True)
class Interface:
    """The agent's interface over one copy of a person's database, with a clock moment() moves: for code that puts
    records in at their moments (hypothesis 3's step 10). The writes go to `tables`, which export() takes."""
    apis: Any
    calls: list[dict[str, Any]]
    moment: Callable[[datetime], None]
    close: Callable[[], None]
    tables: Path


@dataclass(frozen=True)
class Items:
    """The unit the person sees (eval/README.md §채점, 항목; Tasks.org's to-dos): the table that holds the items,
    the column that names one, and the column that holds the key of the item it sits under (None: no parents)."""
    table: str
    title: str
    parent: str | None = None


# ── the agent's interface ─────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Function:
    """One function the agent calls: what runs, its description (the first line is the summary
    show_api_descriptions gives) and its parameters as show_api_doc lists them (json_parameters makes them from a
    JSON Schema)."""
    call: Callable[..., Any]
    description: str
    parameters: list[dict[str, Any]]


def json_parameters(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """A JSON Schema of a function's input as show_api_doc's parameter list, nothing left out: an array's item fields
    (or item type), allowed values, defaults and minimums (Tasks.org app.py _parameters, for its MCP tools)."""
    required = set(schema.get("required") or ())
    parameters = []
    for p, spec in (schema.get("properties") or {}).items():
        parameter = {"name": p, "type": spec.get("type", "any"), "required": p in required,
                     "description": spec.get("description", "")}
        parameter.update({k: v for k, v in spec.items() if k not in ("type", "description", "properties", "items",
                                                                       "required")})
        items = spec.get("items")
        if isinstance(items, dict):
            parameter["items"] = {"type": "object", "fields": json_parameters(items)} if items.get("properties") \
                else items
        if spec.get("properties"):
            parameter["fields"] = json_parameters(spec)
        parameters.append(parameter)
    return parameters


def function_apis(name: str, description: str, functions: dict[str, Function],
                  supervisor: Supervisor) -> tuple[Apis, list[dict[str, Any]]]:
    """An app's functions as the API agent calls them, apis.<name>.<function>(...) with named arguments, and the
    documentation calls Tasks.org's API agent has (show_app_descriptions, show_api_descriptions, show_api_doc);
    every call is recorded in order with its arguments, and the error it raised if it did."""
    calls: list[dict[str, Any]] = []

    def tool(tool_name: str, function: Function) -> Callable[..., Any]:
        def call(**kwargs: Any) -> Any:
            record: dict[str, Any] = {"tool": tool_name, "arguments": kwargs}
            calls.append(record)
            try:
                return function.call(**kwargs)
            except Exception as e:
                record["error"] = str(e)
                raise

        return call

    def show_api_descriptions(app_name: str) -> list[dict[str, str]]:
        if app_name == "supervisor":
            return [{"name": "complete_task", "description": "Finish the task, with the answer if it asks one."}]
        if app_name != name:
            raise Exception(f"No app named '{app_name}' found.")
        return [{"name": n, "description": f.description.split("\n")[0]} for n, f in functions.items()]

    def show_api_doc(app_name: str, api_name: str) -> dict[str, Any]:
        if app_name == "supervisor" and api_name == "complete_task":
            return {"app_name": "supervisor", "api_name": "complete_task",
                    "description": SUPERVISOR_DOC["description"],
                    "parameters": [{"name": "answer", "type": "any", "required": False,
                                    "description": "The answer, if the task asks a question."}]}
        if app_name != name or api_name not in functions:
            raise Exception(f"No API named '{api_name}' found in the {app_name} app.")
        return {"app_name": name, "api_name": api_name, "description": functions[api_name].description,
                "parameters": functions[api_name].parameters}

    apps = {name: App(name, {n: tool(n, f) for n, f in functions.items()}),
            "supervisor": App("supervisor", {"complete_task": supervisor.complete_task})}
    descriptions = [{"name": name, "description": description}, SUPERVISOR_DOC]
    apps["api_docs"] = App("api_docs", {"show_app_descriptions": lambda: descriptions,
                                        "show_api_descriptions": show_api_descriptions,
                                        "show_api_doc": show_api_doc})
    return Apis(apps), calls


def frozen_clock_env(now_local: datetime) -> dict[str, str]:
    """The environment that stops an app server's clock at the request's moment, the person's local time
    (eval/README.md §시계): libfaketime's absolute FAKETIME stays still, while one that starts with '@' would start
    there and run on, as Tasks.org's MCP server's clock did in the first measurements. The monotonic clock stays
    real, so the server's waits and timeouts still pass; the server's own process zone is TZ (runner.py sets the
    app's). FAKETIME_LIB names the library to preload; without it the server keeps the real clock."""
    env = {"FAKETIME": now_local.strftime("%Y-%m-%d %H:%M:%S"), "FAKETIME_DONT_FAKE_MONOTONIC": "1"}
    lib = os.environ.get("FAKETIME_LIB")
    if lib:
        env["LD_PRELOAD" if sys.platform.startswith("linux") else "DYLD_INSERT_LIBRARIES"] = lib
    return env


class Server:
    """An app server started for one run (Tasks.org app.py _api_apis): its own process group, its output in
    work/server.log, up once `health` answers; close() stops the group, gently first."""

    def __init__(self, argv: list[str], work: Path, health: str, env: dict[str, str] | None = None,
                 timeout: float = 180):
        work.mkdir(parents=True, exist_ok=True)
        self.log_path = work / "server.log"
        self._log = self.log_path.open("w")  # noqa: SIM115 - the server writes it until close()
        self.process = subprocess.Popen(argv, stdout=self._log, stderr=subprocess.STDOUT, start_new_session=True,
                                        env={**os.environ, **(env or {})})
        deadline = time.time() + timeout
        while True:
            try:
                with urllib.request.urlopen(health, timeout=5):
                    return
            except (urllib.error.URLError, OSError):
                if self.process.poll() is not None or time.time() > deadline:
                    self.close()
                    raise RuntimeError(f"the app server did not start; see {self.log_path}") from None
                time.sleep(1)

    def close(self) -> None:
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)  # a server's shutdown closes its database cleanly
            try:
                self.process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
                self.process.wait()
        self._log.close()


# ── what every app module gives ───────────────────────────────────────────────────────────────────────────────────
@functools.lru_cache(maxsize=8)
def _checks(path: Path, mtime_ns: int) -> dict[str, dict[str, Any]]:
    rows = (json.loads(line) for line in path.read_text().splitlines() if line.strip())
    return {r["cid"]: {"sql": [c["sql"] for c in r["checks"]], "touched": r["touched"]}
            for r in rows if "checks" in r and "touched" in r}


class AppFrame:
    """An app module's parts that are the same for every app (Tasks.org app.py, with the app's items in place of its
    to-dos). A subclass says what the person's tables are: which are seen, their keys and links, which columns the
    person sets, how a stored row is read and shown, and how a database becomes tables to check (_tables)."""

    arms: tuple[str, ...] = ()
    name: str = ""

    def __init__(self, *, here: Path | str, title: str, zone: str, zone_text: str, items: Items,
                 userdb: Path | str | None = None, checks: Path | str | None = None,
                 prompts: Path | str | None = None, labels: tuple[str, ...] = (),
                 links: dict[str, str] | None = None):
        """here: the app's folder; zone: the users' time zone (an IANA name), and zone_text how prompts name it;
        userdb (default here/userdb), checks (each change request's check SELECTs and what the reference change
        touches, default here/checks.jsonl) and prompts (here/prompts/<arm>.txt); labels: more columns that name a
        row; links: links that are not foreign keys, "<table>.<column>": "<table>.<column>" (the grader's, to find
        the item a row belongs to; the agent never sees them)."""
        self.here = Path(here).resolve()
        self.title, self.zone, self.zone_text, self.items = title, zone, zone_text, items
        self.ZONE = ZoneInfo(zone)
        self.userdb = Path(userdb) if userdb is not None else self.here / "userdb"
        self.checks = Path(checks) if checks is not None else self.here / "checks.jsonl"
        self.prompts = Path(prompts) if prompts is not None else self.here / "prompts"
        self.labels = (*LABELS, items.title, *labels)
        self.links = dict(links or {})

    # what the subclass says ------------------------------------------------------------------------------------
    def visible_tables(self) -> list[str]:
        raise NotImplementedError

    def _pk(self, table: str) -> str | None:
        raise NotImplementedError

    def _kept(self, table: str, column: str) -> bool:
        """Whether a column shows in a change: what the person sets, and the links between rows."""
        raise NotImplementedError

    def _target(self, table: str, column: str) -> tuple[str, str] | None:
        """The seen table and column a link column points at."""
        raise NotImplementedError

    def _stored(self, table: str) -> str:
        """What a plain connection reads a table's stored rows from."""
        raise NotImplementedError

    def _time_text(self, table: str, column: str, value: Any) -> Any:
        """A stored value as the person reads it, when the column holds a time."""
        return value

    def _tables(self, db: Path, work: Path) -> Path:
        """A database (a run's start, or the API side's end) as the tables the checks read."""
        raise NotImplementedError

    def reopen(self, tables: Path, now_utc: str, local: bool = True) -> Any:
        """The tables to go on reading and writing at `now_utc`: an object with query(sql)."""
        raise NotImplementedError

    def make_apis(self, arm: str, db: Path, work: Path, supervisor: Supervisor, now_local: datetime,
                  port: int) -> tuple[Apis, list[dict[str, Any]], Callable[[], None]]:
        raise NotImplementedError

    def api_end(self, run_dir: Path) -> Path:
        """Where an API run leaves the person's database (Tasks.org: its MCP server's)."""
        return run_dir / "server" / "database"

    # runs -----------------------------------------------------------------------------------------------------
    def user_db(self, pid: str) -> Path:
        return self.userdb / f"{pid}.db"

    def prompt_path(self, arm: str) -> Path:
        return self.prompts / f"{arm}.txt"

    def utc_text(self, local: datetime) -> str:
        return timeforms.utc_text(local, self.ZONE)

    # a run's end state, for the grader --------------------------------------------------------------------------
    @staticmethod
    def _settled(db: Path, work: Path) -> Path:
        """A copy of a database with its write-ahead log folded in, safe to read."""
        copy_path = work / f"{db.name}.copy"
        for suffix in ("", "-wal", "-shm"):
            if Path(f"{db}{suffix}").exists():
                shutil.copy(f"{db}{suffix}", f"{copy_path}{suffix}")
        con = sqlite3.connect(copy_path)
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("PRAGMA journal_mode=DELETE")
        con.close()
        return copy_path

    def end_tables(self, run_dir: Path, arm: str, work: Path) -> tuple[Path, Path]:
        """The person's tables before and after a run: the ExoApp agent's end in its tables (make_apis leaves them
        in the run's folder), an API agent's in the database its side leaves (api_end)."""
        start = self._tables(self._settled(run_dir / "start.db", work), work)
        if arm == "exoapp":
            return start, (run_dir / "tables.db" if (run_dir / "tables.db").exists() else start)
        end_db = self.api_end(run_dir)
        return start, (self._tables(self._settled(end_db, work), work) if end_db.exists() else start)

    def rows(self, tables: Path) -> dict[str, dict[Any, dict[str, Any]]]:
        """Every row the person sees, by table and key, with the values as the app stores them."""
        con = sqlite3.connect(tables)
        con.row_factory = sqlite3.Row
        out: dict[str, dict[Any, dict[str, Any]]] = {}
        try:
            for table in self.visible_tables():
                pk = self._pk(table)
                found = [dict(r) for r in con.execute(f'SELECT * FROM "{self._stored(table)}"')]
                out[table] = {(r[pk] if pk else tuple(r.values())): r for r in found}
        finally:
            con.close()
        return out

    def _rows(self, tables: Path) -> dict[str, dict[Any, dict[str, Any]]]:
        """rows(), and under "tasks" the person's items as the frozen grading reads Tasks.org's to-dos: by key, with
        the item's name as "title" and its parent item's key as "parent" (the module's doc)."""
        out = self.rows(tables)
        it = self.items
        out["tasks"] = {k: {**r, "title": r.get(it.title), "parent": r.get(it.parent) if it.parent else None}
                        for k, r in out[it.table].items()}
        return out

    def _names(self, *snapshots: dict[str, dict[Any, dict[str, Any]]]) -> dict[tuple[str, str], dict[Any, str]]:
        """For each column some link points at, the name of the row each value picks, from the snapshots given; a
        later one wins."""
        targets = {target for t in self.visible_tables() for c in self._columns(t)
                   if (target := self._target(t, c)) is not None}
        out: dict[tuple[str, str], dict[Any, str]] = {t: {} for t in targets}
        for rows in snapshots:
            for table, key in targets:
                for r in rows[table].values():
                    label = next((r[c] for c in self.labels if r.get(c)), None)
                    if label and r.get(key) is not None:
                        out[(table, key)][r[key]] = label
        return out

    def _columns(self, table: str) -> list[str]:
        raise NotImplementedError

    def _shown(self, table: str, column: str, row: dict[str, Any], names: dict[tuple[str, str], dict[Any, str]]) -> Any:
        """A stored value as the person reads it: a time in local time, a link with the name of the row it points at."""
        value = row[column]
        target = self._target(table, column)
        if target is not None:
            name = names[target].get(value)
            return f"{value} ({name})" if name else value
        return self._time_text(table, column, value)

    def _label(self, table: str, row: dict[str, Any], names: dict[tuple[str, str], dict[Any, str]]) -> str | None:
        """What names a row: its own name, or else what its first link points at."""
        own = next((row[c] for c in self.labels if row.get(c)), None)
        if own:
            return own
        for column, value in row.items():
            target = self._target(table, column)
            if target is not None and names[target].get(value):
                return f"{column} {self._shown(table, column, row, names)}"
        return None

    def _view(self, table: str, row: dict[str, Any], names: dict[tuple[str, str], dict[Any, str]]) -> dict[str, Any]:
        """A whole row as the person reads it: the values they set and the links, leaving out empty ones."""
        return {c: self._shown(table, c, row, names) for c in row if self._kept(table, c) and row[c] not in (None, "")}

    def _diff(self, before: Path, after: Path) -> dict[str, Any]:
        """What changed between two copies of the person's tables, by table, in the person's terms."""
        a, b = self.rows(before), self.rows(after)
        names = self._names(a, b)
        out: dict[str, Any] = {}
        for table in self.visible_tables():
            added = [self._view(table, r, names) for k, r in b[table].items() if k not in a[table]]
            removed = [self._view(table, r, names) for k, r in a[table].items() if k not in b[table]]
            changed = []
            for k in sorted(a[table].keys() & b[table].keys(), key=str):
                old, new = a[table][k], b[table][k]
                cols = {c: [self._shown(table, c, old, names), self._shown(table, c, new, names)] for c in old
                        if self._kept(table, c) and old[c] != new[c]}
                if cols:
                    label = self._label(table, old, names)
                    changed.append({"row": k, **({"label": label} if label else {}), "changed": cols})
            if added or removed or changed:
                out[table] = {k: v for k, v in (("added", added), ("removed", removed), ("changed", changed)) if v}
        return out

    def change(self, run_dir: Path, arm: str, work: Path) -> dict[str, Any]:
        """What a run changed in the person's data, in the person's terms."""
        return self._diff(*self.end_tables(run_dir, arm, work))

    def _owner(self, table: str, row: dict[str, Any], items_by_key: dict[tuple[str, Any], Any]) -> Any:
        """The key of the item a row belongs to: the item itself, or the item one of its columns names (a list of
        items in one column names none); None for a row of no item."""
        if table == self.items.table:
            return row[self._pk(table)]
        for column, value in row.items():
            target = self._target(table, column)
            if target is not None and target[0] == self.items.table and (target[1], value) in items_by_key:
                return items_by_key[(target[1], value)]
        return None

    def touched(self, before: Path, after: Path) -> dict[str, str]:
        """What the person would see changed between two copies of their tables, as a key and a name each: an item
        ("task:<key>") for a change to it or to a row that belongs to it, else the row ("<table>:<key>"). Only the
        values the person sets and the links count (as in change()). An added row counts only when it belongs to an
        item that was there before: new items, and new rows of no item, are what the request's checks look at."""
        a, b = self.rows(before), self.rows(after)
        names = self._names(a, b)
        it, pk = self.items.table, self._pk(self.items.table)
        keys = {pk}  # the item's columns that rows link to it by (Tasks.org: _id and remoteId)
        for t in self.visible_tables():
            for c in self._columns(t):
                target = self._target(t, c)
                if target is not None and target[0] == it:
                    keys.add(target[1])
        items_by_key = {(k, r[k]): r[pk] for rows in (a, b) for r in rows[it].values()
                        for k in keys if r.get(k) is not None}
        out: dict[str, str] = {}
        for table in self.visible_tables():
            for key in a[table].keys() | b[table].keys():
                old, new = a[table].get(key), b[table].get(key)
                if old is not None and new is not None and all(old[c] == new[c] for c in old if self._kept(table, c)):
                    continue
                row = old if old is not None else new
                assert row is not None  # the key came from one of the two sides
                owner = self._owner(table, row, items_by_key)
                if old is None and (owner is None or owner not in a[it]):
                    continue
                if owner is not None:
                    item = a[it].get(owner) or b[it].get(owner)
                    out[f"task:{owner}"] = item[self.items.title] if item else f"task:{owner}"
                else:
                    out[f"{table}:{key}"] = self._label(table, row, names) or table
        return out

    def check_rows(self, tables: Path, statements: list[str], now_utc: str, work: Path) -> list[list[dict[str, Any]]]:
        """Each SELECT's rows on a copy of the tables at `now_utc` (the request's moment); the copy is the caller's
        own, so threads can check the same tables at once."""
        handle, name = tempfile.mkstemp(prefix=f"{Path(tables).name}.", suffix=".check.db", dir=work)
        os.close(handle)
        copy_path = Path(name)
        shutil.copy(tables, copy_path)
        try:
            app = self.reopen(copy_path, now_utc)
            return [app.query(s) for s in statements]
        finally:
            copy_path.unlink(missing_ok=True)

    def checks_for(self, cid: str) -> dict[str, Any]:
        """A change request's checks on this app: a SELECT per check and the keys of what the reference change
        touches."""
        found = _checks(self.checks, self.checks.stat().st_mtime_ns)
        if cid not in found:
            raise KeyError(f"{cid}: no checks in {self.checks.name}")
        return found[cid]

    def names(self) -> dict[str, Any]:
        """The names app.py takes (globals().update(FRAME.names())): what runner.py and grade.py read from an app
        module (../run.py, what an app's folder gives)."""
        return {"ARMS": self.arms, "NAME": self.name, "TITLE": self.title, "ZONE": self.ZONE,
                "ZONE_TEXT": self.zone_text, "USERDB": self.userdb, "CHECKS": self.checks, "user_db": self.user_db,
                "prompt_path": self.prompt_path, "make_apis": self.make_apis, "end_tables": self.end_tables,
                "check_rows": self.check_rows, "touched": self.touched, "change": self.change,
                "checks_for": self.checks_for, "_rows": self._rows, "reopen": self.reopen, "utc_text": self.utc_text}


# ── an app whose ExoApp side is a generated layer ────────────────────────────────────────────────────────────────
def drafts() -> bool:
    """Whether layers are built as drafts (EXOAPP_DRAFT=1): for trying the pipeline, never for a measured run."""
    return os.environ.get(DRAFT_ENV, "").strip().lower() in ("1", "true", "yes")


def _cache() -> Path:
    path = Path(os.environ.get(CACHE_ENV) or Path(tempfile.gettempdir()) / "exoapp_layers")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _db_shape(db: Path) -> str:
    """A database's tables and their definitions: what a build depends on besides the rows."""
    con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return json.dumps(con.execute("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
                                      "ORDER BY type, name").fetchall())
    finally:
        con.close()


def _draft(schema: Any, art: dict[str, Any], db: Path | None, zone: str, out: Path) -> tuple[dict[str, Any],
                                                                                            dict[str, Any]]:
    """Tasks.org's exoapp_generated.draft (frozen): each entry's chosen SQL, else its first valid try, else SQL that
    does nothing, moved on until the layer builds. Imported only for a draft, and without leaving Tasks.org's folder
    on sys.path, where it would come before an app folder's own modules."""
    saved = list(sys.path)
    try:
        import exoapp_generated  # noqa: PLC0415
    except ImportError:
        sys.path.insert(0, str(TASKSORG))
        import exoapp_generated  # noqa: PLC0415
    finally:
        sys.path[:] = saved
    return exoapp_generated.draft(schema, art, db, zone, out)


class _Layer(runtime.ExoApp):
    """runtime.ExoApp with the agent's name for the SQL function in its message for a call without SQL (as Tasks.org's
    generated layer gives it)."""

    def query(self, sql: Any = None, params: Any = None) -> Any:
        if not isinstance(sql, str) or not sql.strip():
            self.calls.append({"sql": sql, "params": params})
            raise Exception(f"{SQL_FUNCTION} needs SQL as a string (sql=...).")
        return super().query(sql, params)

    execute = query


@dataclass
class _Built:
    """What an app's layers are built from, made once: the artifact builds use (the app's own, or a draft in the
    cache), the reference layer (over a fresh install's database, or new) and the names read from it."""
    artifact: Path
    reference: Path
    draft: bool
    report: dict[str, Any]
    cls: type[runtime.ExoApp]
    names: dict[str, Any]
    meta: dict[str, Any]


class LayerApp(AppFrame):
    """An app whose ExoApp side is a generated layer (the module's doc)."""

    def __init__(self, *, schema: Path | str, compiled: Path | str, mode: str,
                 fresh: Callable[[Path, str], None] | None = None,
                 api: Callable[..., tuple[Apis, list[dict[str, Any]], Callable[[], None]]] | None = None,
                 api_end: Callable[[Path], Path] | None = None,
                 state_text: Callable[..., str] | None = None,
                 after_export: Callable[[sqlite3.Connection, str | None], None] | None = None, **common: Any):
        """schema and compiled: the frozen state schema and its compiled artifact. mode "port" needs fresh(path,
        seed), which writes a fresh install's database (the layer's shape is read from it); "new" has none. api(db,
        work, supervisor, now_local, port) gives the API arm's interface as make_apis returns it, and api_end(run_dir)
        where its run leaves the person's database (default run_dir/server/database). state_text(app) replaces the
        plain listing of every row for the log converter; after_export(con, now_utc) holds the exported database as
        the app would (Tasks.org: hold_as_app)."""
        super().__init__(**common)
        if mode not in ("port", "new"):
            raise ValueError(f"mode is 'port' or 'new', not {mode!r}")
        if mode == "port" and fresh is None:
            raise ValueError("a port needs fresh(path, seed): a fresh install's database")
        self.schema, self.compiled, self.mode = Path(schema).resolve(), Path(compiled).resolve(), mode
        self.fresh, self.api, self.after_export = fresh, api, after_export
        if api_end is not None:
            self.api_end = api_end  # type: ignore[method-assign]
        if state_text is not None:
            self.state_text = state_text  # type: ignore[method-assign]
        tables = load_schema(self.schema).tables
        self.name = tables[0].qualified.split(".", 1)[0] if tables else ""  # the app's name in SQL, as the layer's
        self.arms = ("api", "exoapp") if api is not None else ("exoapp",)
        self._lock = threading.Lock()
        self._made: _Built | None = None

    # the layer ----------------------------------------------------------------------------------------------------
    @property
    def built(self) -> _Built:
        """The artifact, reference layer and names, from the cache or made now (the cache: EXOAPP_CACHE, default
        <temp>/exoapp_layers, files named by the sha256 of what they are made from, so processes and runs share them)."""
        with self._lock:
            if self._made is None:
                self._made = self._build()
            return self._made

    def _build(self) -> _Built:
        draft = drafts()
        schema = load_schema(self.schema)
        cache = _cache()
        with tempfile.TemporaryDirectory(prefix="appframe_", dir=cache) as tmp:
            source = None
            if self.mode == "port":
                source = Path(tmp) / "fresh.db"
                self.fresh(source, "reference")  # type: ignore[misc]
            key = hashlib.sha256("\0".join([
                _FORMAT, self.schema.read_text(encoding="utf-8"), self.compiled.read_text(encoding="utf-8"),
                _db_shape(source) if source else "new", self.zone, str(draft)]).encode()).hexdigest()[:20]
            stem = f"{self.name}.{schema.version}.{key}"
            reference, report_file = cache / f"{stem}.reference.db", cache / f"{stem}.report.json"
            artifact = cache / f"{stem}.compiled.json" if draft else self.compiled
            if not (reference.exists() and report_file.exists() and artifact.exists()):
                report: dict[str, Any] = {"schema": str(self.schema), "compiled": str(self.compiled), "mode": self.mode}
                out = Path(tmp) / "tables.db"
                if draft:
                    art, report["draft"] = _draft(schema, compiled.load(self.compiled), source, self.zone, out)
                    _write_atomic(artifact, json.dumps(art, ensure_ascii=False))
                else:
                    layer.build_files(self.schema, self.compiled, out, zone=self.zone, source_db=source)
                _write_atomic(report_file, json.dumps(report, ensure_ascii=False, indent=1))
                out.replace(reference)  # the same file system: the temporary folder is in the cache
        cls = _Layer.configured(self.schema, artifact, self.zone, require_frozen=not draft, allow_unverified=draft)
        names = legacy.module_names(reference, cls)
        meta = runtime.read_meta(reference)
        if meta["app"] != self.name:
            raise ValueError(f"{self.schema.name} names the app {self.name!r}, its layer {meta['app']!r}")
        ann = copy.deepcopy(names["ANNOTATIONS"])
        for key, ref in self.links.items():
            table, column = key.split(".", 1)
            if not names["SCHEMA"].get(table, {}).get("columns", {}).get(column):
                raise ValueError(f"links: {key} is not a column of {self.name}")
            ann["columns"].setdefault(key, {})["references"] = ref
        names["ANNOTATIONS"] = ann
        return _Built(artifact, reference, draft, json.loads(report_file.read_text(encoding="utf-8")), cls, names,
                      meta)

    def _layer_options(self) -> dict[str, Any]:
        return {"require_frozen": not self.built.draft, "allow_unverified": self.built.draft}

    def make_tables(self, db: Path, path: Path) -> dict[str, int]:
        """The user database `db`'s layer (a port's), written to `path`; the rows each table shows."""
        return layer.build_files(self.schema, self.built.artifact, path, zone=self.zone, source_db=db,
                                 **self._layer_options())["tables"]

    # the person's tables ----------------------------------------------------------------------------------------
    def visible_tables(self) -> list[str]:
        return self.built.names["visible_tables"]()

    def _columns(self, table: str) -> list[str]:
        return list(self.built.names["SCHEMA"][table]["columns"])

    def _pk(self, table: str) -> str | None:
        return next((c for c, d in self.built.names["SCHEMA"][table]["columns"].items() if d["pk"]), None)

    def _kept(self, table: str, column: str) -> bool:
        ann = self.built.names["ANNOTATIONS"]["columns"].get(f"{table}.{column}", {})
        return ann.get("user_write", "none") != "none" or self._target(table, column) is not None

    def _target(self, table: str, column: str) -> tuple[str, str] | None:
        names = self.built.names
        spec = names["SCHEMA"][table]["columns"].get(column)
        ref = (spec or {}).get("fk") or names["ANNOTATIONS"]["columns"].get(f"{table}.{column}", {}).get("references")
        if not ref:
            return None
        target, key = ref.removeprefix(self.name + ".").split(".", 1)
        return (target, key) if target in self.visible_tables() else None

    def _stored(self, table: str) -> str:
        return f"{layer.STORED}{table}"

    def _time_text(self, table: str, column: str, value: Any) -> Any:
        """A stored time as the agent's view shows it (local time text), its "none" value as none."""
        spec = self.built.meta["tables"].get(table, {}).get("times", {}).get(column)
        if spec is None or value is None:
            return value
        if "none" in spec and value == spec["none"]:
            return "none"
        try:
            return timeforms.to_local(value, spec, self.ZONE)
        except Exception:  # noqa: BLE001 - what the reader sees, never a verdict
            return value

    def _tables(self, db: Path, work: Path) -> Path:
        if self.mode == "new":  # a new app's database is its layer
            return db
        path = work / f"{db.name}.tables.db"
        self.make_tables(db, path)
        return path

    # writing ------------------------------------------------------------------------------------------------------
    def writer(self, db: Path, work: Path, now_utc: str, local: bool = True) -> runtime.ExoApp:
        """The person's tables made from the user database `db` in `work` (a port), or a copy of it there (new), to
        write as the agent does (local=False: in the stored form, as the log converter writes)."""
        if self.mode == "port":
            return self.built.cls(db, work, now_utc=now_utc, local=local)
        Path(work).mkdir(parents=True, exist_ok=True)
        tables = Path(work) / "tables.db"
        shutil.copy(db, tables)
        return self.reopen(tables, now_utc, local)

    def reopen(self, tables: Path, now_utc: str, local: bool = True) -> runtime.ExoApp:
        return self.built.cls(None, now_utc=now_utc, tables=tables, local=local)

    def fresh_db(self, path: Path, seed: str) -> None:
        """A fresh install's database at `path`: the app's (a port's fresh), or a new app's empty layer."""
        if self.mode == "port":
            self.fresh(path, seed)  # type: ignore[misc]
            return
        Path(path).unlink(missing_ok=True)
        layer.build_files(self.schema, self.built.artifact, path, zone=self.zone, **self._layer_options())

    def _description(self, local: bool = True) -> dict[str, Any]:
        """The description the agent reads, or with local=False the same with each time column's type as the state
        schema writes it: the stored form, which the log converter writes."""
        desc = self.built.meta["description"]
        if local:
            return desc
        schema = load_schema(self.schema)
        stored = copy.deepcopy(desc)
        for t in stored["tables"]:
            table = schema.table(t["table_name"].split(".", 1)[1])
            for c in t["columns"]:
                column = next((x for x in table.columns if x.name == c["name"]), None) if table else None
                if column is not None and column.time is not None:
                    c["type"] = column.type_text
        return stored

    def docs_text(self, local: bool = True) -> str:
        """Every table's description as text: as the agent reads it, or in the stored form."""
        return describe.render(self._description(local))

    def state_text(self, app: runtime.ExoApp, limit: int = 200) -> str:
        """What the person has in the app at the writer's time, for the log converter: every table they see with its
        rows in the stored form, the values they set and the links (with the name of the row each points at), at
        most `limit` rows a table, the last by key. An app gives its own (state_text=) when that is too long."""
        rows = self.rows(app.path)
        names = self._names(rows)
        out = []
        for table in self.visible_tables():
            found = sorted(rows[table].items(), key=lambda kv: str(kv[0]))
            out.append(f"{table} ({len(found)} rows{', the last ' + str(limit) if len(found) > limit else ''}):")
            for key, row in found[-limit:]:
                shown = {c: v for c, v in self._view(table, row, names).items()}
                out.append(f"  {key}: " + "; ".join(f"{c} {v}" for c, v in shown.items()))
        return "\n".join(out)

    def export(self, tables: Path, out: Path, now_utc: str | None = None) -> dict[str, int]:
        """The tables back as the database the app opens: a port's is a fresh install's database (fresh) with every
        table's rows replaced by the layer's (_base_<table>, the tables the state schema leaves out among them), a
        NOT NULL column the layer left empty (one the app hides on purpose, which a port blanks) taking its default,
        then after_export(con, now_utc); a new app's is its layer. Returns each table's row count."""
        out = Path(out)
        out.unlink(missing_ok=True)
        if self.mode == "new":
            with tempfile.TemporaryDirectory(prefix="appframe_export_") as tmp:
                shutil.copy(self._settled(Path(tables), Path(tmp)), out)
            return {t: len(r) for t, r in self.rows(out).items()}
        self.fresh(out, "export")  # type: ignore[misc]
        con = sqlite3.connect(out)
        counts: dict[str, int] = {}
        try:
            con.execute("PRAGMA foreign_keys = OFF")
            con.execute("ATTACH DATABASE ? AS l", (str(tables),))
            base = {r[0][len(layer.BASE):] for r in con.execute(
                "SELECT name FROM l.sqlite_master WHERE type = 'table' AND substr(name, 1, ?) = ?",
                (len(layer.BASE), layer.BASE))}
            mine = [r[0] for r in con.execute("SELECT name FROM main.sqlite_master WHERE type = 'table' "
                                              "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            missing = [t for t in mine if t not in base]
            if missing:
                raise ValueError(f"{tables}: no layer table for the app's {', '.join(missing)}")
            for table in mine:
                theirs = {r[1] for r in con.execute(f'PRAGMA l.table_info("{layer.BASE}{table}")')}
                columns, values = [], []
                for _, column, ctype, notnull, default, pk in con.execute(f'PRAGMA main.table_info("{table}")'):
                    if column not in theirs:
                        continue
                    columns.append(f'"{column}"')
                    if notnull and not pk:
                        text = any(t in (ctype or "").upper() for t in ("CHAR", "CLOB", "TEXT"))
                        fill = default if default is not None else ("''" if text else "0")
                        values.append(f'COALESCE("{column}", {fill})')
                    else:
                        values.append(f'"{column}"')
                con.execute(f'DELETE FROM main."{table}"')
                con.execute(f'INSERT INTO main."{table}" ({", ".join(columns)}) SELECT {", ".join(values)} '
                            f'FROM l."{layer.BASE}{table}"')
                counts[table] = con.execute(f'SELECT COUNT(*) FROM main."{table}"').fetchone()[0]
            if self.after_export is not None:
                self.after_export(con, now_utc)
            con.commit()
            con.execute("DETACH DATABASE l")
            if con.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError(f"{out}: a row names a row that is not there")
        finally:
            con.close()
        return counts

    # runs ---------------------------------------------------------------------------------------------------------
    def _exoapp_apis(self, db: Path, work: Path, supervisor: Supervisor,
                     now_utc: str) -> tuple[Apis, list[dict[str, Any]], Callable[[], None]]:
        """The ExoApp agent's interface, as Tasks.org's (app.py _exoapp_apis): its layer in work/tables.db."""
        if self.mode == "port":
            app = self.built.cls(db, work, now_utc=now_utc)
        else:
            Path(work).mkdir(parents=True, exist_ok=True)
            shutil.copy(db, Path(work) / "tables.db")
            app = self.reopen(Path(work) / "tables.db", now_utc)
        return self._sql_apis(app, supervisor), app.calls, lambda: None

    def interface(self, db: Path, work: Path, now_local: datetime) -> Interface:
        """The ExoApp agent's apis.sql over the person's tables made from `db` in `work` (Interface)."""
        app = self.writer(db, work, self.utc_text(now_local))
        return Interface(self._sql_apis(app, Supervisor()), app.calls,
                         lambda moment: app.set_now(self.utc_text(moment)), lambda: None, app.path)

    def _sql_apis(self, app: runtime.ExoApp, supervisor: Supervisor) -> Apis:
        name = self.name
        sql_doc = {
            "name": "sql",
            "description": f"One SQL database over your {name} data: list its tables with "
            f"apis.sql.show_table_descriptions(app_name='{name}'), read a table's doc with "
            f"apis.sql.show_table_doc(app_name='{name}', table_name=<table>), and read or change the data with "
            f"apis.sql.query(sql, params): SELECT to read, INSERT, UPDATE or DELETE to change, each table written "
            f"{name}.<table>.",
        }
        apps = {"sql": App("sql", {"query": app.query, "show_table_descriptions": app.show_table_descriptions,
                                   "show_table_doc": app.show_table_doc}),
                "supervisor": App("supervisor", {"complete_task": supervisor.complete_task})}
        descriptions = [sql_doc, SUPERVISOR_DOC]
        apps["api_docs"] = App("api_docs", {"show_app_descriptions": lambda: descriptions})
        return Apis(apps)

    def make_apis(self, arm: str, db: Path, work: Path, supervisor: Supervisor, now_local: datetime,
                  port: int) -> tuple[Apis, list[dict[str, Any]], Callable[[], None]]:
        """The run's interface, its call record and how to close it; the run's clock is `now_local`."""
        if arm == "exoapp":
            return self._exoapp_apis(db, work, supervisor, self.utc_text(now_local))
        if arm == "api" and self.api is not None:
            return self.api(db, work, supervisor, now_local, port)
        raise ValueError(f"no arm {arm!r}; {self.name} has {self.arms}")

    def names(self) -> dict[str, Any]:
        return {**super().names(), "fresh_db": self.fresh_db, "writer": self.writer, "docs_text": self.docs_text,
                "state_text": self.state_text, "export": self.export}
