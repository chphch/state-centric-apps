"""The API agent's functions (../README.md §조건 1): one function per HTTP operation of a release's API description
(story_support/inputs/<app>/releases/<tag>/api/operations.jsonl, the description the LLM-judged bound read), so the
agent and the bound see the same text. Standard library only.

    functions(rows) -> {"functions": [...], "left_out": {...}}
    python3 -I api_functions.py OPERATIONS.jsonl      prints the counts and the first functions

A function is the HTTP request its row names: "GET /api/v2/workout/{id}/" becomes get_workout_by_id(id=...). Its
description is the row's name, arguments and returns, nothing else: the row's code and rows fields name the app's
files and tables, which the API agent does not see (§정할 것 1). Path parameters are its required parameters; any other
argument goes in the query (GET, HEAD, DELETE) or the JSON body, as worker.py's http_function sends it.

A row with a "function" ({"name", "path", "parameters"}) is that function whatever it says (an app whose API is not
HTTP: Tasks.org's calls go to the bridge program, apps/tasksorg/helper, over HTTP on the device's forwarded port).
Rows that are not HTTP requests (command-line and console tasks, management commands, settings loading) are
operator-only: a user of the app cannot call them, so they are left out and counted by interface (the open choice's
default in ../README.md §정할 것 1). A row that names several requests at once (a viewset's POST, PUT, PATCH and
DELETE) gives a function for each request no other row already gives; an optional part of a path ("[<id>/]") gives
both paths.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

METHOD = r"(?:GET|POST|PUT|PATCH|DELETE|HEAD)"
DIRECT = re.compile(rf"^({METHOD})\s+(/\S*)")
NAMED = re.compile(rf"\b({METHOD}(?:/{METHOD})*)\s+(?:<SITE_URL>|https?\S*?<host>|http\(s\)://<host>)?(/[^\s,;)]*)")
PARAM = re.compile(r"<([A-Za-z_][A-Za-z0-9_]*)>|\{([A-Za-z_][A-Za-z0-9_]*)\}")
COLON = re.compile(r"(?<=/):([A-Za-z_][A-Za-z0-9_]*)")  # NestJS's and Express's form, /api/album/:id (Immich)


def clean_path(path: str) -> list[str]:
    """A path as {name} parameters (<name>, {name} and a segment's :name); an optional part in brackets gives the
    path without it and with it."""
    path = path.split("?")[0].split("[?")[0]
    paths = [path]
    m = re.search(r"\[([^\]]*)\]", path)
    if m:
        paths = [path[:m.start()] + path[m.end():], path[:m.start()] + m.group(1) + path[m.end():]]
    paths = [COLON.sub(lambda p: "{" + p.group(1) + "}", p) for p in paths]
    return [PARAM.sub(lambda p: "{" + (p.group(1) or p.group(2)) + "}", p).replace("//", "/") for p in paths]


def function_name(method: str, path: str) -> str:
    parts = []
    for seg in [s for s in path.strip("/").split("/") if s]:
        if not parts and (seg == "api" or re.fullmatch(r"v\d+", seg)):
            continue
        m = re.fullmatch(r"\{(\w+)\}", seg)
        parts.append(f"by_{m.group(1)}" if m else re.sub(r"\W+", "_", seg).strip("_"))
    return "_".join([method.lower(), *[p for p in parts if p]]) or method.lower()


def requests_of(row: dict[str, Any]) -> list[tuple[str, str]]:
    """The (method, path) requests a row names: its name when it starts with one, else those in its `how`."""
    m = DIRECT.match(row.get("name", ""))
    if m:
        return [(m.group(1), p) for p in clean_path(m.group(2))]
    out = []
    for methods, path in NAMED.findall(row.get("how", "")):
        for method in methods.split("/"):
            out += [(method, p) for p in clean_path(path)]
    return out


def functions(rows: list[dict[str, Any]]) -> dict[str, Any]:
    made: dict[tuple[str, str], dict[str, Any]] = {}
    combined: list[tuple[dict[str, Any], tuple[str, str]]] = []
    left_out: dict[str, int] = {}
    explicit = [r for r in rows if r.get("function")]  # a row that names its own function (Tasks.org's bridge)
    for row in [r for r in rows if not r.get("function")]:
        reqs = requests_of(row)
        if not reqs:
            left_out[row.get("interface", "?")] = left_out.get(row.get("interface", "?"), 0) + 1
            continue
        if DIRECT.match(row.get("name", "")):
            for r in reqs:
                made.setdefault(r, {"row": row, "single": True})
        else:
            combined += [(row, r) for r in reqs]
    added_from_combined = 0
    for row, r in combined:
        if r not in made:
            made[r] = {"row": row, "single": False}
            added_from_combined += 1
    out, names = [], set()
    for (method, path), m in made.items():
        row = m["row"]
        name = base = function_name(method, path)
        k = 2
        while name in names:
            name, k = f"{base}_{k}", k + 1
        names.add(name)
        head = row["name"] if m["single"] else f"{method} {path} ({row['name']})"
        params = [p.group(1) or p.group(2) for p in PARAM.finditer(path)]
        out.append({"name": name, "method": method, "path": path, "path_params": params, "operation": row.get("id"),
                    "description": f"{head}\nArguments: {row.get('arguments') or 'none'}\nReturns: "
                                   f"{row.get('returns') or 'not stated'}",
                    "parameters": [{"name": p, "type": "any", "required": True,
                                    "description": f"the {p} in the path"} for p in params]})
    for row in explicit:
        f = row["function"]
        names.add(f["name"])
        out.append({"name": f["name"], "method": f.get("method", "POST"), "path": f["path"], "path_params": [],
                    "operation": row.get("id"),
                    "description": f"{row['name']}\nArguments: {row.get('arguments') or 'none'}\nReturns: "
                                   f"{row.get('returns') or 'not stated'}",
                    "parameters": f.get("parameters") or []})
    out.sort(key=lambda f: (f["path"], f["method"]))
    return {"functions": out, "left_out": left_out, "from_combined_rows": added_from_combined}


def load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def main(argv: list[str]) -> int:
    got = functions(load(Path(argv[1])))
    print(f"{len(got['functions'])} functions ({got['from_combined_rows']} from rows naming several requests); "
          f"left out as operator-only: {sum(got['left_out'].values())} {got['left_out']}")
    for f in got["functions"][:8]:
        print(f"  {f['name']}: {f['method']} {f['path']} | {f['description'].splitlines()[0][:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
