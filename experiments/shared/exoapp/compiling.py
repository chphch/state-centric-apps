"""Step 1, compiling: `claude -p` writes each item's SQL from the state schema, three separate times (README.md,
"LLM 단계"). The tries go into the compiled artifact, every one with what its call saw and gave; the entry's `sql`
is left for testing.py to pick when the tries behave alike, or for the developer to choose (choose()).

A call writes one unit: a rule (its checks and its invariant), a change (what its table takes and does), or one
table's fills (every column's value on a new row and on a change), access or keys. A table's fills share a call so
that its columns are written together; each column is still an item of its own, with its own three tries.

Every try is checked twice before it can be picked: its shape and the conventions (compiled.py's lint, which also
reads the arguments of ExoApp's own functions), and a dry run against the built schema (dry_run: layer.Probe
compiles the try's table's triggers with the try in place, as the build writes them). A try that fails either
records why in its problems and is not a valid try (valid_tries).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import compiled, llmcalls, prompts
from .schema import StateSchema, Table


@dataclass
class Unit:
    kind: str  # check, effect, fill, access, key
    key: str  # "check notes.R1", "fill notes"
    table: Table
    items: list[compiled.Item]
    subject: str


def units(schema: StateSchema, only: set[str] | None = None, kinds: set[str] | None = None) -> list[Unit]:
    """What one call writes, in the schema's order; with `only` (item ids, or table names for a table's fills,
    access and keys), the units holding one of them; with `kinds` (check, effect, fill, access, key), those kinds."""
    by_table: dict[str, list[compiled.Item]] = {}
    for it in compiled.items(schema):
        by_table.setdefault(it.table, []).append(it)
    out = []
    for t in schema.tables:
        items = by_table[t.name]
        fills = [it for it in items if it.kind == "fill"]
        out.append(Unit("fill", f"fill {t.name}", t, fills, "Every column of the table (above), each with its "
                                                            "type, who sets it and what it holds."))
        out.append(Unit("access", f"access {t.name}", t, [it for it in items if it.kind == "access"],
                        f"The access: {t.access.clean if t.access else ''}"))
        keys = [it for it in items if it.kind == "key"]
        if keys:
            out.append(Unit("key", f"key {t.name}", t, keys, "Every key of the table (above), with its value form."))
        for s in t.changes:
            out.append(Unit("effect", f"effect {s.id}", t, [it for it in items if it.id == s.id and it.kind == "effect"],
                            f"The change: {s.id} {s.text.clean}"))
        for s in t.rules:
            out.append(Unit("check", f"check {s.id}", t, [it for it in items if it.id == s.id and it.kind == "check"],
                            f"The rule: {s.id} {s.text.clean}"))
    if only:
        out = [u for u in out if u.table.name in only or any(it.id in only for it in u.items)]
    if kinds:
        out = [u for u in out if u.kind in kinds]
    return out


def dry_run(schema: StateSchema, art: dict[str, Any], *, source_db: Path | str | None = None,
            only: set[str] | None = None, write: bool = False) -> dict[str, Any]:
    """Every try of `art` (or of the items `only` names) compiled against the built schema (layer.Probe), with the
    static checks again: {"<kind> <id>": {"<try n>": [problems]}} for the tries that fail. With `write`, each such
    try's problems are recorded (it stops being a valid try), and an entry whose picked or chosen SQL fails is left
    to pick again (a frozen one is only reported). For an artifact compiled before the dry run existed."""
    from .appcode import functions
    from .layer import Probe, _source_tables
    app_functions = {name for name, _ in functions(schema)}
    tables = _source_tables(Path(source_db)) if source_db is not None else set()
    items = {(it.kind, it.id): it for it in compiled.items(schema)}
    probe = Probe(schema, source_db=source_db)
    out: dict[str, Any] = {}
    try:
        for e in art["entries"]:
            it = items.get((e["kind"], e["id"]))
            if it is None or (only and e["id"] not in only and e["table"] not in only):
                continue
            for t in e.get("tries") or []:
                if t.get("sql") is None or t.get("error"):
                    continue
                found = item_problems(schema, it, t["sql"], app_functions, tables)
                if not found:
                    found = [f"dry run: {p}" for p in probe.problems(it.kind, it.id, t["sql"])]
                new = [p for p in found if p not in (t.get("problems") or [])]
                if not new:
                    continue
                out.setdefault(f"{e['kind']} {e['id']}", {})[str(t["n"])] = new
                if write:
                    t["problems"] = (t.get("problems") or []) + new
                    if e.get("sql") is not None and same(e["sql"], t["sql"]):
                        if e.get("frozen"):
                            out[f"{e['kind']} {e['id']}"]["frozen"] = "its frozen SQL is this try's"
                        else:
                            e["sql"] = None
                            e.pop("picked", None)
                            e.pop("choice", None)
    finally:
        probe.close()
    return out


def split(unit: Unit, data: Any) -> dict[str, tuple[Any, str | None]]:
    """One call's answer as each item's sql, or why it gives none: {item id: (sql, error)}."""
    if not isinstance(data, dict):
        return {it.id: (None, "the answer is not a JSON object") for it in unit.items}
    if unit.kind in ("check", "effect", "access"):
        return {unit.items[0].id: (data, None)}
    out: dict[str, tuple[Any, str | None]] = {}
    for it in unit.items:
        name = it.column if unit.kind == "fill" else it.key
        if name not in data:
            out[it.id] = (None, f"the answer gives nothing for {name!r}")
            continue
        value = data[name]
        if unit.kind == "fill" and value is None:
            value = {"insert": None, "update": None}
        out[it.id] = (value, None)
    return out


def item_problems(schema: StateSchema, it: compiled.Item, sql: Any, app_functions: set[str],
                  tables: set[str]) -> list[str]:
    """What is wrong with one try's sql before SQLite reads it (compiled.py's shape and lint)."""
    table = schema.table(it.table)
    out = compiled._shape(it.kind, sql, table)
    if not out:
        names = {t.name.lower() for t in schema.tables} | {n.lower() for n in tables}
        for path, text, context in compiled._sql_strings(it.kind, sql):
            out += compiled.lint(schema, it.kind, path, text, context, {f.lower() for f in app_functions}, names)
    return out


def compile_items(schema: StateSchema, art: dict[str, Any], *, source_db: Path | str | None = None, tries: int = 3,
                  call: llmcalls.Call = llmcalls.claude, effort: str = llmcalls.EFFORT["compile"], workers: int = 6,
                  only: set[str] | None = None, force: bool = False, prompt_log: Path | None = None,
                  kinds: set[str] | None = None) -> dict[str, Any]:
    """Write the tries of every unit (or of `only`) that lacks one for its items' current text, into `art` (changed
    in place), and return a summary: the calls made, the items whose try failed or broke the conventions, and the
    entries dropped because the schema no longer has their item."""
    from .appcode import functions
    from .layer import _source_tables
    want = {(it.kind, it.id) for it in compiled.items(schema)}
    removed = [f"{e['kind']} {e['id']}" for e in art["entries"] if (e["kind"], e["id"]) not in want]
    art["entries"] = [e for e in art["entries"] if (e["kind"], e["id"]) in want]  # an item the schema no longer has
    entries = {(e["kind"], e["id"]): e for e in art["entries"]}
    for it in compiled.items(schema):  # an item added to the schema since the artifact was made
        if (it.kind, it.id) not in entries:
            entry = {"kind": it.kind, "id": it.id, "table": it.table, **({"column": it.column} if it.column else {}),
                     **({"key": it.key} if it.key else {}), "source": it.source, "source_sha256": it.source_sha256,
                     "required": it.required, "sql": None, "tries": [], "frozen": False}
            art["entries"].append(entry)
            entries[(it.kind, it.id)] = entry
    for it in compiled.items(schema):  # tries written for another text are dropped, and so is a choice made on them
        e = entries[(it.kind, it.id)]
        if e.get("source_sha256") != it.source_sha256:
            e.update({"source": it.source, "source_sha256": it.source_sha256, "sql": None, "tries": [],
                      "frozen": False})
            e.pop("picked", None)
            e.pop("choice", None)
    app_functions = {name for name, _ in functions(schema)}
    tables = _source_tables(Path(source_db)) if source_db is not None else set()
    ddl = prompts.storage_ddl(schema, Path(source_db) if source_db is not None else None)
    log = llmcalls.PromptLog(prompt_log) if prompt_log else None
    jobs = []
    for unit in units(schema, only, kinds):
        for n in range(1, tries + 1):
            have = all(any(t["n"] == n for t in entries[(it.kind, it.id)]["tries"]) for it in unit.items)
            if have and not force:
                continue
            prompt, system = prompts.compile_prompt(schema, ddl, unit.kind, unit.table, unit.subject)
            jobs.append(llmcalls.Job(key=(unit, n), prompt=prompt, system=system, effort=effort))
            if log:
                log.add(prompt)
                log.add(system)
    answers = llmcalls.run_all(jobs, call, workers)
    summary: dict[str, Any] = {"calls": len(jobs), "failed_calls": 0, "items_with_problems": {}, "removed": removed}
    probe = None  # the built schema the tries are dry-run against, built once if an answer gives SQL
    if any(not a.error for a in answers):
        from .layer import BuildError, Probe
        try:
            probe = Probe(schema, source_db=source_db)
        except BuildError as err:
            summary["dry_run"] = "the schema does not build, so no try was dry-run: " + "; ".join(err.problems[:3])
    for a in answers:
        unit, n = a.key
        if a.error:
            # A call that failed (a usage limit, a timeout) records no try, so compiling again asks again, as the
            # examples and basis steps do; an answer the model gave, however unusable, is a try.
            summary["failed_calls"] += 1
            for it in unit.items:
                summary["items_with_problems"].setdefault(it.id, []).append({"try": n, "error": a.error,
                                                                             "problems": []})
            continue
        else:
            try:
                parts = split(unit, llmcalls.parse_json(a.text))
            except ValueError as e:
                parts = {it.id: (None, f"no JSON in the answer: {e}") for it in unit.items}
        for it in unit.items:
            sql, error = parts[it.id]
            problems = item_problems(schema, it, sql, app_functions, tables) if sql is not None else []
            if sql is not None and not error and not problems and probe is not None:
                problems = [f"dry run: {p}" for p in probe.problems(it.kind, it.id, sql)]
            if error or problems:
                summary["items_with_problems"].setdefault(it.id, []).append({"try": n, "error": error,
                                                                             "problems": problems})
            e = entries[(it.kind, it.id)]
            e["tries"] = [t for t in e["tries"] if t["n"] != n] + [{
                "n": n, "unit": unit.key, "source_sha256": it.source_sha256, "sql": sql, "error": error,
                "problems": problems, "prompt_sha256": a.prompt_sha256, "system_sha256": a.system_sha256,
                "answer": a.text, "meta": a.meta}]
            e["tries"].sort(key=lambda t: t["n"])
            e.update({"frozen": False, "sql": None})  # a try written again: what was picked or chosen goes
            e.pop("picked", None)
            e.pop("choice", None)
    if probe is not None:
        probe.close()
    return summary


def valid_tries(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """The tries that gave SQL in the expected shape that keeps the conventions."""
    return [t for t in entry.get("tries") or [] if t.get("sql") is not None and not t.get("error")
            and not t.get("problems")]


def same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def choose(art: dict[str, Any], kind: str, item_id: str, n: int, note: str) -> dict[str, Any]:
    """The developer's choice of try `n` for an item whose tries behave differently, with why."""
    entry = next(e for e in art["entries"] if e["kind"] == kind and e["id"] == item_id)
    tried = next((t for t in entry.get("tries") or [] if t["n"] == n), None)
    if tried is None or tried.get("sql") is None:
        raise ValueError(f"{kind} {item_id} has no try {n} with SQL")
    entry["sql"] = tried["sql"]
    entry["choice"] = {"try": n, "note": note, "source_sha256": entry["source_sha256"]}
    entry["frozen"] = False
    return entry
