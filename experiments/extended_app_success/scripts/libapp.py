"""A version of this experiment as the requesting agent and the grader see it (../README.md §agent 실행, the minimal
library bullet): hypothesis 3's ExoApp side (appframe.LayerApp in mode "new": the initial state is the version's
layer itself) with the minimal library functions the version's state schema says the agent calls, as
apis.<app>.<function>(...) beside apis.sql. shared/ is frozen by other experiments' pre-registrations, so this wraps
it and changes nothing there.

Which functions the agent gets. An App code item of the state schema names them when its text says "the agent
calls" or "the assistant calls" (any case; the developer agent's instruction, extend.py, says "assistant"): every backticked shape in that item, `<function>(...` (what follows the name is free: a signature,
a return type), names one, and the item's name is the Python file, from the schema file's folder, that defines them
(`../library/notify.py`). The function's description, which show_api_doc gives, is that item's text as the agent
reads it (the schema's clean text), unchanged; its parameters are the function's own signature. A file the item names
is read from the version's folder each run and must be the source the version's layer recorded (its sha256 in the
layer's App code record), so a run uses the frozen code. The item is named by the file, not the function, so the
generator never takes the function for one SQL calls (schema.AppCodeItem.sql_function matches the item's own name).

A run (run_apis). Each call is recorded in the run's call list, after the SQL calls made before it, as
{"tool": "<app>.<function>", "arguments": what the agent passed, "bound": every parameter after binding them to the
signature with its defaults, "stubbed": bool, "result" or "error"}. A function the request's expected calls name is
not run: the call returns the expected call's fixed value ("returns"), the first expected call of that function
whose arguments match (match_call), else the first expected call of that function. Every other function runs for
real, with the network and new processes blocked while it runs (no_network): b200, where the runs are, does reach
the internet (checked 2026-11-15), and the README's runs must not. The agent sees a function's error as it sees any
error of its code.

The expected-calls file (one JSON object a line, made by the 함수 호출 옮기기 call):
    {"cid": <request id>, "calls": [{"function": <name>, "arguments": {<parameter>: <value>, ...},
                                     "ignore": [<parameter>, ...], "returns": <JSON value or null>}, ...],
     "missing": <why, when the version has no function for what the request needs; then "calls" is empty>}
"arguments" are by parameter name (a parameter left out takes its default when it has one); "ignore" names the
parameters whose value the expected result does not fix (a message's wording), which matching skips.

Matching (match_call, grading's X rule and the stub's choice of value): a recorded call matches an expected call when
it named the same function, raised nothing, and every parameter of the bound expected call that is not ignored has
the same value as the recorded call's bound value, both through canon(): a string is compared after Unicode NFC,
stripping outer white space, folding runs of white space to one space and case folding; a number by its value (1 and
1.0 are the same; a bool is not a number); a list or tuple item by item in order; a dict key by key; None as None.

The version manifest (version.json, in the version's folder; paths from that folder):
    {"title", "zone", "zone_text", "category" (the answer judge's app category, judges.py),
     "schema", "compiled", "start_db" (the initial state: the version's layer with the facts put in),
     "prompt" (the requesting agent's prompt, {{ name }}, {{ today }}, {{ instruction }}),
     "checks" (each change request's check SELECTs, touched and statements: ../h3/scripts/materials.py's checks.jsonl form),
     "skipped" (optional: requests with no place for their expected result, one {"cid", "why"} a line),
     "expected_calls" (optional: the file above), "items": {"table", "title", "parent"} (appframe.Items),
     "labels" (optional), "links" (optional)}

    python3 libapp.py check <version folder>    # the agent's functions and the problems found
"""
from __future__ import annotations

import copy
import errno
import hashlib
import inspect
import json
import os
import re
import socket
import subprocess
import sys
import types
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent  # experiments/extended_app_success/scripts
EXP = HERE.parents[1]
EVAL = EXP / "shared" / "eval"
sys.path[:0] = [p for p in (str(EVAL), str(EXP / "shared")) if p not in sys.path]
from apis import SUPERVISOR_DOC, Apis, App, Supervisor  # noqa: E402
from appframe import Function, Items, LayerApp, function_apis  # noqa: E402
from exoapp.schema import load as load_schema  # noqa: E402

AGENT_CALLS = re.compile(r"\bthe (?:agent|assistant) calls\b", re.IGNORECASE)  # extend.py's prompt says "assistant"
SHAPE = re.compile(r"`(?P<name>[A-Za-z_][A-Za-z0-9_]*)\(")


# ── the agent's functions ─────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class AgentFunction:
    name: str
    module: str  # the App code item's name: the file, from the schema file's folder
    description: str  # the item's text as the agent reads it


def agent_functions(schema_path: Path) -> tuple[list[AgentFunction], list[str]]:
    """The functions the state schema's App code says the agent calls, and the problems found."""
    schema = load_schema(schema_path)
    found, problems, seen = [], [], set()
    for item in schema.app_code:
        if not AGENT_CALLS.search(item.text.clean):
            continue
        names = list(dict.fromkeys(m["name"] for m in SHAPE.finditer(item.text.clean)))
        if not item.module:
            problems.append(f"App code `{item.name}` says the agent calls {names or 'something'}, but is not named "
                            "by the Python file that defines it")
            continue
        if not names:
            problems.append(f"App code `{item.name}` says the agent calls it, but shows no `<function>(...` shape")
        for name in names:
            if name in seen:
                problems.append(f"App code: the agent's function {name} is named twice")
                continue
            seen.add(name)
            found.append(AgentFunction(name, item.module, item.text.clean))
    sql = {n for n, _ in (i.sql_function for i in schema.app_code if i.sql_function)}
    problems += [f"App code: {f.name} is both a function SQL calls and one the agent calls" for f in found
                 if f.name in sql]
    return found, problems


def _fresh_module(path: Path, zone: Any) -> types.ModuleType:
    """A new module of one library file, for one run: no state carries over from an earlier run in the process. Its
    folder is on sys.path while it loads (its sibling modules), and exoapp_setup(zone) runs when it has one."""
    source = path.read_text(encoding="utf-8")
    name = f"extended_app_success_lib_{hashlib.sha256(source.encode()).hexdigest()[:12]}_{id(object())}"
    module = types.ModuleType(name)
    module.__file__ = str(path)
    folder = str(path.parent)
    added = folder not in sys.path
    if added:
        sys.path.insert(0, folder)
    sys.modules[name] = module
    try:
        exec(compile(source, str(path), "exec"), module.__dict__)  # noqa: S102 - the version's own code
    finally:
        if added:
            sys.path.remove(folder)
    setup = getattr(module, "exoapp_setup", None)
    if callable(setup):
        setup(zone)
    return module


def _parameters(fn: Callable[..., Any]) -> list[dict[str, Any]]:
    """A function's parameters as show_api_doc lists them (appframe.Function.parameters)."""
    out = []
    for p in inspect.signature(fn).parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        entry: dict[str, Any] = {"name": p.name, "required": p.default is p.empty, "description": "",
                                 "type": "any" if p.annotation is p.empty else
                                 (p.annotation if isinstance(p.annotation, str) else getattr(p.annotation, "__name__",
                                                                                            str(p.annotation)))}
        if p.default is not p.empty:
            entry["default"] = jsonable(p.default)
        out.append(entry)
    return out


# ── matching ──────────────────────────────────────────────────────────────────────────────────────────────────────
def jsonable(value: Any) -> Any:
    """A value as JSON keeps it (what run.json records); what JSON cannot hold is kept as its repr."""
    try:
        return json.loads(json.dumps(value, ensure_ascii=False))
    except (TypeError, ValueError):
        if isinstance(value, (list, tuple, set, frozenset)):
            return [jsonable(v) for v in value]
        if isinstance(value, dict):
            return {str(k): jsonable(v) for k, v in value.items()}
        return repr(value)


def canon(value: Any) -> Any:
    """The form two argument values are compared in (the module's doc, Matching)."""
    if value is None or isinstance(value, bool):
        return ("v", value)
    if isinstance(value, (int, float)):
        return ("n", float(value))
    if isinstance(value, str):
        return ("s", " ".join(unicodedata.normalize("NFC", value).split()).casefold())
    if isinstance(value, (list, tuple)):
        return ("l", tuple(canon(v) for v in value))
    if isinstance(value, dict):
        return ("d", tuple(sorted((str(k), canon(v)) for k, v in value.items())))
    return ("r", repr(value))


def bind(fn: Callable[..., Any] | None, arguments: dict[str, Any]) -> dict[str, Any]:
    """Named arguments with each parameter's default filled in (as given when there is no function to bind to)."""
    if fn is None:
        return dict(arguments)
    bound = inspect.signature(fn).bind(**arguments)
    bound.apply_defaults()
    out = dict(bound.arguments)
    for p in inspect.signature(fn).parameters.values():  # **kwargs spread out, as the agent named them
        if p.kind == p.VAR_KEYWORD and p.name in out:
            out.update(out.pop(p.name))
    return out


def match_call(expected: dict[str, Any], record: dict[str, Any], app: str,
               fn: Callable[..., Any] | None = None) -> bool:
    """Whether a recorded call is the expected call (the module's doc, Matching)."""
    if record.get("tool") != f"{app}.{expected['function']}" or "error" in record:
        return False
    try:
        want = bind(fn, expected.get("arguments") or {})
    except TypeError:
        want = dict(expected.get("arguments") or {})
    got = record.get("bound") if record.get("bound") is not None else record.get("arguments") or {}
    ignore = set(expected.get("ignore") or ())
    return all(k in got and canon(got[k]) == canon(v) for k, v in want.items() if k not in ignore)


def read_expected(path: Path | None) -> dict[str, dict[str, Any]]:
    """The expected calls by request (an absent file: none)."""
    if path is None or not path.exists():
        return {}
    rows = (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip())
    return {r["cid"]: r for r in rows}


# ── no network while a library function runs ──────────────────────────────────────────────────────────────────────
@contextmanager
def no_network() -> Iterator[None]:
    """Socket connections, name lookups and new processes refused while the block runs (a process could reach the
    network for it: curl). The model client runs in this process too, but never during the agent's code."""
    def refuse(*_: Any, **__: Any) -> Any:
        raise OSError(errno.ENETUNREACH, "the network cannot be reached here")

    def no_process(*_: Any, **__: Any) -> Any:
        raise PermissionError(errno.EPERM, "no new process can be started here")

    saved: list[tuple[Any, str, Any]] = []

    def patch(owner: Any, attr: str, value: Any) -> None:
        if hasattr(owner, attr):
            saved.append((owner, attr, getattr(owner, attr)))
            setattr(owner, attr, value)

    for attr in ("connect", "connect_ex", "sendto", "sendmsg"):
        patch(socket.socket, attr, refuse)
    for attr in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
        patch(socket, attr, refuse)
    patch(subprocess.Popen, "_execute_child", no_process)
    for attr in ("system", "fork", "forkpty", "posix_spawn", "posix_spawnp", "execv", "execve", "execvp", "execvpe",
                 "execl", "execle", "execlp", "execlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe"):
        patch(os, attr, no_process)
    try:
        yield
    finally:
        for owner, attr, value in reversed(saved):
            setattr(owner, attr, value)


# ── the version ───────────────────────────────────────────────────────────────────────────────────────────────────
class LibApp(LayerApp):
    """A version (the module's doc): LayerApp in mode "new" over the version's start database, with the agent's
    library functions beside apis.sql."""

    def __init__(self, *, start_db: Path | str, expected_calls: Path | str | None = None,
                 skipped: Path | str | None = None, category: str = "todo", port_key: str | None = None,
                 **common: Any):
        super().__init__(mode="new", **common)
        self.start_db = Path(start_db).resolve()
        self.expected_path = Path(expected_calls).resolve() if expected_calls else None
        self.skipped_path = Path(skipped).resolve() if skipped else None
        self.category = category
        self.port_key = port_key

    def _pk(self, table: str) -> str | None:
        """The table's key: the column the state schema marks `, key` (a new app's form), else, for a table of the
        port the first version came from, the column the original app's database made its primary key (port_key,
        version.json). A port's state schema marks no key, since a port takes its keys from the app's database
        (../../shared/state_schema/README.md, key); the versions here are built with no such database (mode "new"),
        so without this every row of a ported table would be keyed by all of its values, and a change to one
        column would read as one row removed and another added (../notes/track_d.md, the port key)."""
        marked = super()._pk(table)
        if marked is not None or not self.port_key:
            return marked
        return self.port_key if self.port_key in self._columns(table) else None

    def user_db(self, pid: str) -> Path:  # one initial state for every request (../README.md §초기 상태와 요청)
        return self.start_db

    def expected(self) -> dict[str, dict[str, Any]]:
        return read_expected(self.expected_path)

    def skipped(self) -> dict[str, str]:
        if self.skipped_path is None or not self.skipped_path.exists():
            return {}
        rows = (json.loads(x) for x in self.skipped_path.read_text().splitlines() if x.strip())
        return {r["cid"]: r.get("why") or r.get("missing") or "no place in the version" for r in rows}

    def agent_functions(self) -> tuple[list[AgentFunction], list[str]]:
        return agent_functions(self.schema)

    def library(self) -> tuple[dict[str, tuple[Callable[..., Any], AgentFunction]], list[str]]:
        """The agent's functions, loaded afresh from the version's folder, and the problems: a file missing, not the
        source the layer recorded, or not defining a function."""
        found, problems = self.agent_functions()
        recorded = {s["path"]: s["sha256"] for s in (self.built.meta.get("app_code") or [])}
        modules: dict[str, types.ModuleType] = {}
        out: dict[str, tuple[Callable[..., Any], AgentFunction]] = {}
        for f in found:
            path = (self.schema.parent / f.module).resolve()
            if f.module not in modules:
                if not path.is_file():
                    problems.append(f"App code `{f.module}`: no such file ({path})")
                    continue
                sha = hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()
                if f.module in recorded and recorded[f.module] != sha:
                    problems.append(f"App code `{f.module}`: not the source the version's layer recorded")
                    continue
                if f.module not in recorded:
                    problems.append(f"App code `{f.module}`: the version's layer recorded no such file")
                modules[f.module] = _fresh_module(path, self.ZONE)
            fn = getattr(modules.get(f.module), f.name, None)
            if not callable(fn):
                problems.append(f"App code `{f.module}` defines no function {f.name}")
                continue
            out[f.name] = (fn, f)
        return out, problems

    def run_apis(self, db: Path, work: Path, supervisor: Supervisor, now_local: datetime,
                 expected: dict[str, Any] | None = None, strict: bool = True,
                 ) -> tuple[Apis, list[dict[str, Any]], Callable[[], None]]:
        """The run's interface over a copy of `db` in `work` (work/tables.db), its call record (SQL calls and library
        calls in order) and how to close it. expected: the request's row of the expected-calls file. strict: refuse a
        version whose library has problems."""
        sql_apis, calls, close = self._exoapp_apis(db, work, supervisor, self.utc_text(now_local))
        functions, problems = self.library()
        if problems and strict:
            raise ValueError(f"{self.schema.name}: " + "; ".join(problems))
        if not functions:
            return sql_apis, calls, close
        wanted = (expected or {}).get("calls") or []
        stubbed = {c["function"] for c in wanted}
        name = self.name

        def wrap(fn_name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
            def call(**kwargs: Any) -> Any:
                record: dict[str, Any] = {"tool": f"{name}.{fn_name}", "arguments": jsonable(kwargs),
                                          "stubbed": fn_name in stubbed}
                calls.append(record)
                try:
                    bound = bind(fn, kwargs)
                except TypeError as e:
                    record["error"] = f"TypeError: {e}"
                    raise TypeError(f"{fn_name}(): {e}") from None
                record["bound"] = jsonable(bound)
                if fn_name in stubbed:
                    mine = [c for c in wanted if c["function"] == fn_name]
                    hit = next((c for c in mine if match_call(c, record, name, fn)), None)
                    value = (hit or mine[0]).get("returns")
                    record["result"], record["stub_matched"] = jsonable(value), hit is not None
                    return copy.deepcopy(value)
                try:
                    with no_network():
                        value = fn(**kwargs)
                except Exception as e:
                    record["error"] = f"{type(e).__name__}: {e}"
                    raise
                record["result"] = jsonable(value)
                return value

            return call

        lib = {n: Function(wrap(n, fn), f.description, _parameters(fn)) for n, (fn, f) in functions.items()}
        lib_doc = (f"Functions of {self.title} for what its data cannot do: list them with "
                   f"apis.api_docs.show_api_descriptions(app_name='{name}'), read one's doc with "
                   f"apis.api_docs.show_api_doc(app_name='{name}', api_name=<function>), and call one with named "
                   f"arguments, apis.{name}.<function>(<parameter>=<value>, ...).")
        lib_apis, _ = function_apis(name, lib_doc, lib, supervisor)  # its own record of calls is not kept: ours is
        docs = lib_apis._apps["api_docs"]._functions
        sql_doc = next(d for d in sql_apis._apps["api_docs"]._functions["show_app_descriptions"]()
                       if d["name"] == "sql")
        descriptions = [sql_doc, {"name": name, "description": lib_doc}, SUPERVISOR_DOC]
        apps = {**sql_apis._apps, name: lib_apis._apps[name],
                "api_docs": App("api_docs", {"show_app_descriptions": lambda: descriptions,
                                             "show_api_descriptions": docs["show_api_descriptions"],
                                             "show_api_doc": docs["show_api_doc"]})}
        return Apis(apps), calls, close

    def names(self) -> dict[str, Any]:
        return {**super().names(), "user_db": self.user_db, "CATEGORY": self.category}


def load_version(folder: Path | str) -> tuple[LibApp, types.ModuleType]:
    """A version's LibApp and a module of its names, which shared/eval/grade.py takes as an app module."""
    folder = Path(folder).resolve()
    m = json.loads((folder / "version.json").read_text(encoding="utf-8"))

    def at(key: str) -> Path | None:
        return folder / m[key] if m.get(key) else None

    it = m["items"]
    frame = LibApp(here=folder, title=m["title"], zone=m["zone"], zone_text=m["zone_text"], schema=at("schema"),
                   compiled=at("compiled"), start_db=at("start_db"), checks=at("checks"), prompts=folder,
                   expected_calls=at("expected_calls"), skipped=at("skipped"), category=m.get("category", "todo"),
                   port_key=m.get("port_key"),
                   items=Items(it["table"], it["title"], it.get("parent")), labels=tuple(m.get("labels") or ()),
                   links=m.get("links"))
    frame.prompt_file = at("prompt")  # type: ignore[attr-defined]
    module = types.ModuleType(f"extended_app_success_version_{folder.name}")
    module.__dict__.update(frame.names())
    module.FRAME = frame  # type: ignore[attr-defined]
    return frame, module


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] != "check":
        raise SystemExit("usage: python3 libapp.py check <version folder>")
    frame, _ = load_version(sys.argv[2])
    functions, problems = frame.library()
    for n, (fn, f) in functions.items():
        print(f"{frame.name}.{n}{inspect.signature(fn)}  ({f.module})")
    for p in problems:
        print(f"PROBLEM {p}")
    print(f"{len(functions)} functions the agent calls, {len(problems)} problems")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
