"""App code: what the state schema cannot say, which its App code section names (schema.AppCodeItem). A function
SQL calls (an item whose text shows its shape, `name(a, b)`) is looked up by that name in the Python files the
section names (`<file>.py`, from the schema file's folder) and registered on every connection of the layer.

The built layer keeps each file's source and sha256 in its record (layer.py, the _exoapp_meta table), so a layer
runs on another machine without the schema's folder. A file may define exoapp_setup(zone), which the layer calls
once with the user's zone (a zoneinfo.ZoneInfo) before the file's functions are used; a file without it keeps its
own zone. Its own imports must be importable where it runs (the folder it came from is put on sys.path while it
loads, when that folder exists). A function SQL calls returns NULL when any argument is NULL, without being called.
"""
from __future__ import annotations

import hashlib
import inspect
import re
import sqlite3
import sys
import threading
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .schema import StateSchema

_LOCK = threading.Lock()
_LOADED: dict[tuple[str, str], types.ModuleType] = {}


def functions(schema: StateSchema) -> list[tuple[str, int]]:
    """The functions SQL calls that App code names: (name, number of arguments, -1 for any)."""
    return [f for f in (item.sql_function for item in schema.app_code) if f is not None]


def read_modules(schema: StateSchema) -> tuple[list[dict[str, Any]], list[str]]:
    """The Python files App code names, with their sources, and the problems: a file that is not there, or a
    function no file defines."""
    sources, problems = [], []
    base = schema.path.parent if schema.path else Path.cwd()
    for item in schema.app_code:
        if not item.module:
            continue
        path = (base / item.module).resolve()
        if not path.is_file():
            problems.append(f"App code `{item.module}`: no such file next to the schema ({path})")
            continue
        source = path.read_text(encoding="utf-8")
        sources.append({"path": item.module, "dir": str(path.parent), "file": str(path),
                        "sha256": hashlib.sha256(source.encode()).hexdigest(),
                        "source": source})
    if problems:
        return sources, problems
    try:
        found = load(sources, ZoneInfo("UTC"))
    except Exception as e:  # noqa: BLE001 - the file's own error, reported as the build's problem
        return sources, [f"App code: a file does not load: {type(e).__name__}: {e}"]
    for name, arity in functions(schema):
        fn = found.get(name)
        if fn is None:
            problems.append(f"App code `{name}`: none of the files App code names defines it")
            continue
        try:
            params = inspect.signature(fn).parameters.values()
        except (TypeError, ValueError):
            continue
        if arity >= 0 and not any(p.kind == p.VAR_POSITIONAL for p in params) \
                and len([p for p in params if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]) != arity:
            problems.append(f"App code `{name}`: its shape takes {arity} arguments, the function does not")
    return sources, problems


def _module(source: dict[str, Any], zone: ZoneInfo) -> types.ModuleType:
    """A fresh module of one app code file for one zone, kept for the process. It is in sys.modules under a name of
    its own while it runs and after (a dataclass, among others, looks its module up there), and its exoapp_setup(zone)
    hook, when it has one, is called once before its functions are used."""
    key = (source["sha256"], str(zone))
    with _LOCK:
        if key in _LOADED:
            return _LOADED[key]
        name = f"exoapp_app_code_{source['sha256'][:12]}_{re.sub(r'[^A-Za-z0-9]', '_', str(zone))}"
        module = types.ModuleType(name)
        module.__file__ = source.get("file") or str(Path(source.get("dir") or ".") / Path(source["path"]).name)
        folder = source.get("dir")
        added = bool(folder) and Path(folder).is_dir() and folder not in sys.path
        if added:
            sys.path.insert(0, folder)
        sys.modules[name] = module
        try:
            exec(compile(source["source"], module.__file__, "exec"), module.__dict__)  # noqa: S102 - the app's own code
        except BaseException:
            sys.modules.pop(name, None)
            raise
        finally:
            if added:
                sys.path.remove(folder)
        setup = getattr(module, "exoapp_setup", None)
        if callable(setup):
            setup(zone)
        _LOADED[key] = module
        return module


def load(sources: list[dict[str, Any]], zone: ZoneInfo) -> dict[str, Callable[..., Any]]:
    """Every public callable of the app code files, by name."""
    out: dict[str, Callable[..., Any]] = {}
    for source in sources:
        module = _module(source, zone)
        for name, value in vars(module).items():
            if callable(value) and not name.startswith("_"):
                out.setdefault(name, value)
    return out


def keep_null(fn: Callable[..., Any]) -> Callable[..., Any]:
    """A function SQL calls: NULL in any argument gives NULL without calling it, as SQLite's own functions do (and as
    exoapp_tasksorg's _keep_null registers Tasks.org's date rules)."""
    def call(*args: Any) -> Any:
        return None if any(a is None for a in args) else fn(*args)

    return call


def register(con: sqlite3.Connection, sources: list[dict[str, Any]], signatures: list[tuple[str, int]],
             zone: ZoneInfo) -> None:
    """The functions SQL calls, on `con`, each through keep_null."""
    if not signatures:
        return
    found = load(sources, zone)
    for name, arity in signatures:
        con.create_function(name, arity, keep_null(found[name]))
