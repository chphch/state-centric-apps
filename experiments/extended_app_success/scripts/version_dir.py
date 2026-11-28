"""A version folder as the steps after it is built see it (../README.md §초기 상태와 요청, §agent 실행): where its state
schema and compiled artifact are, its manifest (version.json, libapp.py's), the app's words the prompts use, and
the import path the steps share. insert.py, materials.py, calls.py and prompts.py import this; it calls no model.

A version folder (first.py's apps/<app>/first/, extend.py's apps/<app>/extended/) holds state_schema/<stem>.md and
the compiled artifact beside it, state_schema/<stem>.compiled.json, and library/. What the steps here add to it:

    version.json           the manifest (materials.py frame): the paths below and the items the grader counts
    insert/, userdb/U1.db  the code that put the facts table in, and the initial state (insert.py)
    materials/             the answer SQL and check SELECTs (materials.py checks)
    calls/expected.jsonl   the X requests' expected calls (calls.py)
    prompts/exoapp.txt     the requesting agent's prompt, and the example's demo data (prompts.py)
    request_set.jsonl      track A's request set with the requests left out on this version marked (materials.py
                           assemble): the request set the runs take

Standard library and this repository's modules only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent  # experiments/extended_app_success/scripts
SE = HERE.parent
EXP = SE.parent
H3 = SE / "h3" / "scripts"  # hypothesis 3's insert.py, materials.py and prompts.py, which share names with ours
EVAL = EXP / "shared" / "eval"


def use_paths() -> None:
    """Hypothesis 3's scripts and shared/eval before this folder, which comes last: our insert.py, materials.py and
    prompts.py share their names with the modules they wrap, and shared/eval/runner.py with ours."""
    sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != HERE]
    sys.path[:0] = [p for p in (str(H3), str(EVAL), str(EXP / "shared")) if p not in sys.path]
    sys.path.append(str(HERE))


use_paths()
import libapp  # noqa: E402

PID = "U1"  # the one person of the facts table (track A's request ids are U1-<n>)
MANIFEST = "version.json"
# What a version's manifest names, from its folder (libapp.py's version manifest).
LAYOUT = {"start_db": f"userdb/{PID}.db", "prompt": "prompts/exoapp.txt", "checks": "materials/checks.jsonl",
          "skipped": "materials/skipped.jsonl", "expected_calls": "calls/expected.jsonl"}

# The app's words in the prompts these steps write: the app as the person names it, what kind of app it is, what
# one of its items is, and the answer judge's category (../../shared/eval/judges.py). An app is added here when the
# experiment runs it (../README.md §앱).
WORDS = {
    "tasksorg": {"kind": "to-do app", "item": "to-do", "items": "to-dos", "category": "todo",
                 "zone": "America/Los_Angeles", "zone_text": "US Pacific time",
                 # 4.6.8 makes _id the INTEGER PRIMARY KEY AUTOINCREMENT of every table its models store
                 # (api/.../andlib/data/AbstractDatabase.java and astrid/.../dao/Database.java at the 4.6.8 commit)
                 "port_key": "_id"},
}


def app_info(app: str) -> dict[str, Any]:
    """apps.json's entry (name, about) with WORDS."""
    apps = json.loads((EXP / "story_support" / "inputs" / "apps.json").read_text(encoding="utf-8"))
    if app not in apps:
        raise SystemExit(f"{app} is not one of ../story_support/inputs/apps.json's apps")
    if app not in WORDS:
        raise SystemExit(f"no words for {app} in version_dir.WORDS yet (the app's kind, item and answer category)")
    return {"app": app, "title": apps[app]["name"], "about": apps[app]["about"], **WORDS[app]}


def schema_files(folder: Path) -> tuple[Path, Path]:
    """The version's state schema and its compiled artifact: the one <stem>.compiled.json in state_schema/ whose
    <stem>.md is there too."""
    found = [(p.with_name(p.name.removesuffix(".compiled.json") + ".md"), p)
             for p in sorted((folder / "state_schema").glob("*.compiled.json"))]
    found = [(md, c) for md, c in found if md.exists()]
    if len(found) != 1:
        raise SystemExit(f"{folder}: expected one compiled state schema in state_schema/, found "
                         f"{[c.name for _, c in found] or 'none'} (is the version frozen?)")
    return found[0]


def app_of(folder: Path) -> str:
    """The app a version belongs to: its manifest's, else the folder apps/<app>/<version>."""
    path = folder / MANIFEST
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["app"]
    return folder.resolve().parent.name


def manifest(folder: Path, app: str, items: dict[str, Any]) -> dict[str, Any]:
    """The version's manifest (libapp.py) for these items, every path from the folder."""
    info = app_info(app)
    schema, compiled = schema_files(folder)
    return {"app": app, "title": info["title"], "zone": info["zone"], "zone_text": info["zone_text"],
            "category": info["category"], "schema": schema.relative_to(folder).as_posix(),
            "compiled": compiled.relative_to(folder).as_posix(), **LAYOUT,
            "items": {"table": items["table"], "title": items["title"], "parent": items.get("parent")},
            "port_key": info["port_key"]}


def load(folder: Path) -> tuple[libapp.LibApp, Any]:
    """The version's LibApp and its module of names (libapp.load_version), refusing a folder with no manifest."""
    if not (folder / MANIFEST).exists():
        raise SystemExit(f"{folder}: no {MANIFEST}; run materials.py frame {folder} first")
    return libapp.load_version(folder)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


def requests_of(app: str) -> list[dict[str, Any]]:
    """Track A's request set for the app (requests.py assemble), every row."""
    return read_jsonl(SE / "apps" / app / "requests" / "request_set.jsonl")
