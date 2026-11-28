"""The one command the development agent can run while it builds (../README.md, 개발 agent): ./check in its folder.

    python3 devcheck.py exoapp <dir>   # state_schema.md has the guide's file shape; the app code files it names exist
    python3 devcheck.py api <dir>      # schema.sql, tools.py and tests.py have the guide's file shape; every test passes

The ExoApp way checks only the shape, since ExoApp itself turns the state schema into the app and tests it (만드는
절차 3). The API way's developer writes the app's code, so its check also runs the developer's own tests, each on a
fresh database built from schema.sql (guides/api.md, 파일 모양). Prints what is wrong and exits 1, or prints "ok".

API apps run on run_api(): tools.py gets `tool` when it loads, and `db` is the app's database and clock — read and
write over SQLite, now() in the user's zone — with each call to a tool one transaction (a SAVEPOINT released when the
function returns, rolled back when it raises). The measuring frame gives the built app's functions to the agent the
same way (task-tree SP.8.20.7.5.4).
"""
import ast
import functools
import inspect
import sqlite3
import sys
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parents[1] / "shared"))

ZONE = ZoneInfo("America/Los_Angeles")  # the app clock of every app in the experiments (../README.md)
ALLOWED_IMPORTS = {"datetime", "json", "math", "re", "uuid"}
JSON_TYPES = {"string", "number", "integer", "boolean", "array", "object", "null"}


class DB:
    """The app's database and clock as tools.py sees them."""

    def __init__(self, con: sqlite3.Connection, zone=ZONE):
        self.con, self.zone = con, zone

    def read(self, sql: str, params=()) -> list[dict]:
        cur = self.con.execute(sql, list(params))
        names = [d[0] for d in cur.description or []]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def write(self, sql: str, params=()) -> dict:
        cur = self.con.execute(sql, list(params))
        return {"rows_changed": cur.rowcount, "last_id": cur.lastrowid}

    def now(self) -> datetime:
        return datetime.now(self.zone)


def tool(description: str, input_schema: dict):
    """The decorator tools.py uses: the function becomes one transaction per call and keeps its description."""
    def wrap(fn):
        @functools.wraps(fn)
        def call(db, *args, **kwargs):
            db.con.execute("SAVEPOINT tool")
            try:
                out = fn(db, *args, **kwargs)
            except BaseException:
                db.con.execute("ROLLBACK TO tool")
                db.con.execute("RELEASE tool")
                raise
            db.con.execute("RELEASE tool")
            return out
        call.__tool__ = {"description": description, "input_schema": input_schema, "function": fn}
        return call
    return wrap


def fresh_db(schema_sql: str) -> DB:
    con = sqlite3.connect(":memory:", isolation_level=None)  # autocommit, so each tool call's SAVEPOINT is its transaction
    con.executescript(schema_sql)
    return DB(con)


def import_problems(path: Path) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        names = ([a.name for a in node.names] if isinstance(node, ast.Import) else
                 [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
        found += [f"{path.name}:{node.lineno}: imports {n}; only {', '.join(sorted(ALLOWED_IMPORTS))} may be imported"
                  for n in names if n.split(".")[0] not in ALLOWED_IMPORTS]
    return found


def schema_problems(name: str, call) -> list[str]:
    spec, fn = call.__tool__["input_schema"], call.__tool__["function"]
    where = f"tools.py: {name}"
    if not str(call.__tool__["description"]).strip():
        return [f"{where}: needs a description"]
    if not isinstance(spec, dict) or spec.get("type", "object") != "object":
        return [f"{where}: input_schema must be a JSON Schema object"]
    params = list(inspect.signature(fn).parameters.values())
    if not params or params[0].name != "db":
        return [f"{where}: the first parameter must be db"]
    named = {p.name: p for p in params[1:]}
    props = spec.get("properties") or {}
    found = [f"{where}: name the parameters one by one (no *args or **kwargs)" for p in params[1:]
             if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
    for prop, s in props.items():
        if prop not in named:
            found.append(f"{where}: input_schema has {prop!r}, which the function does not take")
        types = s.get("type") if isinstance(s, dict) else None
        types = [types] if isinstance(types, str) else types or []
        if not types or any(t not in JSON_TYPES for t in types):
            found.append(f"{where}: {prop} needs a JSON Schema type")
        if not isinstance(s, dict) or not str(s.get("description", "")).strip():
            found.append(f"{where}: {prop} needs a description")
    required = spec.get("required") or []
    for pname, p in named.items():
        if pname not in props:
            found.append(f"{where}: parameter {pname!r} is not in input_schema")
        elif p.default is p.empty and pname not in required:
            found.append(f"{where}: {pname!r} has no default, so it must be in required")
    return found


def run_api(folder: Path) -> tuple[dict, dict, list[str]]:
    """Load an API app: (its tools by name, the module's names, problems)."""
    problems = []
    for name in ("schema.sql", "tools.py", "tests.py"):
        if not (folder / name).exists():
            problems.append(f"{name} is missing")
    if problems:
        return {}, {}, problems
    schema_sql = (folder / "schema.sql").read_text()
    try:
        fresh_db(schema_sql)
    except sqlite3.Error as e:
        return {}, {}, [f"schema.sql: {e}"]
    problems += import_problems(folder / "tools.py") + import_problems(folder / "tests.py")
    names = {"tool": tool, "__name__": "tools"}
    try:
        exec(compile((folder / "tools.py").read_text(), str(folder / "tools.py"), "exec"), names)
    except Exception:
        return {}, names, problems + ["tools.py does not load:\n" + traceback.format_exc(limit=2)]
    tools = {k: v for k, v in names.items() if callable(v) and hasattr(v, "__tool__")}
    if not tools:
        problems.append("tools.py has no @tool function")
    if not str(names.get("APP_DESCRIPTION", "")).strip():
        problems.append("tools.py needs APP_DESCRIPTION")
    for name, call in tools.items():
        problems += schema_problems(name, call)
    return tools, names, problems


def check_api(folder: Path) -> list[str]:
    tools, names, problems = run_api(folder)
    if problems:
        return problems
    tests_ns = dict(names)
    try:
        exec(compile((folder / "tests.py").read_text(), str(folder / "tests.py"), "exec"), tests_ns)
    except Exception:
        return ["tests.py does not load:\n" + traceback.format_exc(limit=2)]
    tests = {k: v for k, v in tests_ns.items() if k.startswith("test_") and callable(v)}
    if not tests:
        return ["tests.py has no test_ function"]
    schema_sql = (folder / "schema.sql").read_text()
    for name, test in tests.items():
        try:
            test(fresh_db(schema_sql))
        except Exception:
            problems.append(f"{name} fails:\n" + traceback.format_exc(limit=3))
    return problems


def check_exoapp(folder: Path) -> list[str]:
    from exoapp import schema as state_schema
    path = folder / "state_schema.md"
    if not path.exists():
        return ["state_schema.md is missing"]
    try:
        parsed = state_schema.load(path)
    except state_schema.SchemaError as e:
        return [str(e)]
    problems = []
    for item in parsed.app_code:
        if item.module:
            module = folder / item.module
            if not module.exists():
                problems.append(f"state_schema.md names app code {item.module}, which is missing")
                continue
            try:
                compile(module.read_text(), str(module), "exec")
            except SyntaxError as e:
                problems.append(f"{item.module}: {e}")
    return problems


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] not in ("exoapp", "api"):
        sys.exit(__doc__)
    folder = Path(sys.argv[2])
    problems = (check_exoapp if sys.argv[1] == "exoapp" else check_api)(folder)
    print("\n\n".join(problems) if problems else "ok")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
