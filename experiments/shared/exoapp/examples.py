"""Step 2, example writes: a separate `claude -p` call per rule or change writes example writes from the sentence and
the description the agent reads, never any SQL of ExoApp's (README.md, "LLM 단계"). They are kept beside the schema
in `<version>.examples.jsonl`, one per line, for the developer to check:

    {"id": "notes.R1#1", "item": "notes.R1", "kind": "rule" | "change", "source_sha256": <the sentence's>,
     "now": "<local time the write runs at>", "given": {"<app>.<table>": [{<column>: <value>}, ...]},
     "write": "<one SQL statement on the agent's tables>", "expect": "refuse" | "accept", "by": "<id>" | null,
     "after": {"<app>.<table>": [{<column>: <value>}, ...]} | null, "why": "...",
     "check": "unchecked" | "ok" | "wrong", "note": "<the developer's>", "made_by": {<the call>}}

Values are the agent's: a time is the user's local text. An example runs on a layer whose tables hold only the
`given` rows (run()): a refusal passes when the write is refused, by whatever check refuses it first (the result's
`refused_by` names it: the rule's id, or what the table takes, a time's form, a key, a link, the storage), and an
acceptance when each table in `after` holds those rows: every row the user sees, and any row the user does not see
that `after` names, compared on the columns they give in the stored form. A table named twice (`tasks` and
`<app>.tasks`, or the same name twice in the JSON) is one table whose rows are put together; a row given twice is
refused. The number the app gives a new row is never compared: a key `after` gives for a row `given` does not hold
is left out, and the rows that name it are compared with the number the row got. A rule's examples are writes it refuses and writes close to it
that it takes; a change's are writes the app takes and the rows they leave: a refusal belongs to the rule that
refuses it, so a change's example that expects one is dropped when it is written and left out where examples are
used (misplaced()). Only examples checked "ok" gate freezing (freeze.py); "wrong" ones are left out.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import layer, llmcalls, prompts, runtime, sqltext, timeforms
from .schema import StateSchema, stem
from .sqltext import q

CHECKS = ("unchecked", "ok", "wrong")
NOW_LOCAL = "2026-10-28 10:00:00"  # the moment examples and random writes run at, local time


def path_for(schema: StateSchema) -> Path:
    """`<version>.examples.jsonl` beside the schema file."""
    base = schema.path.parent if schema.path else Path.cwd()
    return base / f"{stem(schema)}.examples.jsonl"


def load(path: Path) -> list[dict[str, Any]]:
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def save(path: Path, examples: list[dict[str, Any]]) -> None:
    Path(path).write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in examples), encoding="utf-8")


def misplaced(example: dict[str, Any]) -> bool:
    """A change's example that expects a refusal: the refusal is a rule's, and its examples are the rule's."""
    return example.get("kind") == "change" and example.get("expect") == "refuse"


def current(schema: StateSchema, examples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The examples written for the current text of their sentence, a misplaced one left out."""
    sha = {s.id: s.text.sha256 for s in schema.statements()}
    return [e for e in examples if sha.get(e["item"]) == e.get("source_sha256") and not misplaced(e)]


def storage(schema: StateSchema, source_db: Path | str | None) -> tuple[dict[str, list[str]], dict[str, dict[str, str]]]:
    """The primary keys and foreign keys of the app's own database (a port), as the agent's docs give them
    (describe.describe's keys and links); empty for a new app."""
    if source_db is None:
        return {}, {}
    con = sqlite3.connect(f"{Path(source_db).resolve().as_uri()}?mode=ro", uri=True)
    try:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        tables = {t.name: {"base": layer._table_info(con, t.name), "fks": layer._foreign_keys(con, t.name)}
                  for t in schema.tables if t.name in have}
    finally:
        con.close()
    return layer._keys(tables), layer._links(tables, schema.name)


def mark(examples: list[dict[str, Any]], example_id: str, check: str, note: str = "") -> dict[str, Any]:
    """The developer's check of one example: ok (it reads the sentence as meant) or wrong (with why)."""
    if check not in CHECKS:
        raise ValueError(f"check is one of {CHECKS}")
    e = next((x for x in examples if x["id"] == example_id), None)
    if e is None:
        raise ValueError(f"no example {example_id}")
    e["check"], e["note"] = check, note
    return e


def write_examples(schema: StateSchema, examples: list[dict[str, Any]], *, call: llmcalls.Call = llmcalls.claude,
                   effort: str = llmcalls.EFFORT["examples"], workers: int = 6, only: set[str] | None = None,
                   zone: str, now_local: str = NOW_LOCAL, prompt_log: Path | None = None,
                   source_db: Path | str | None = None) -> dict[str, Any]:
    """Write the examples of every rule and change (or of `only`) that has none for its current text, appended to
    `examples` (changed in place). Returns a summary of the calls, the answers that held no usable example and the
    change examples dropped for expecting a refusal. `source_db` (a port) gives the docs its keys and links."""
    have = {e["item"] for e in current(schema, examples)}
    keys, links = storage(schema, source_db)
    log = llmcalls.PromptLog(prompt_log) if prompt_log else None
    jobs = []
    for s in schema.statements():
        if s.id in have or (only and s.id not in only and s.table not in only):
            continue
        kind = "rule" if s.kind == "R" else "change"
        prompt, system = prompts.examples_prompt(schema, s.id, kind, now_local, zone, keys=keys, links=links)
        if log:
            log.add(prompt)
            log.add(system)
        jobs.append(llmcalls.Job(key=(s, kind), prompt=prompt, system=system, effort=effort))
    summary: dict[str, Any] = {"calls": len(jobs), "written": 0, "unusable": {}, "dropped": {}}
    taken = {e["id"] for e in examples}
    for a in llmcalls.run_all(jobs, call, workers):
        s, kind = a.key
        try:
            got = _parse(a.text or "")
            rows = got.get("examples") if isinstance(got, dict) else None
            if not isinstance(rows, list) or not rows:
                raise ValueError("no examples list")
        except ValueError as e:
            summary["unusable"].setdefault(s.id, []).append(a.error or str(e))
            continue
        n = 1
        for row in rows:
            problem = _shape(row)
            if problem:
                summary["unusable"].setdefault(s.id, []).append(problem)
                continue
            if kind == "change" and row["expect"] == "refuse":  # a rule's refusal, not this change's example
                summary["dropped"][s.id] = summary["dropped"].get(s.id, 0) + 1
                continue
            try:
                given = merged(row.get("given") or {}, schema.name)
                after = merged(row["after"], schema.name) if row.get("after") else None
            except ValueError as e:
                summary["unusable"].setdefault(s.id, []).append(str(e))
                continue
            if after:
                unpinned = _unpin(schema, given, after, keys)
                summary["unpinned"] = summary.get("unpinned", 0) + unpinned
            while f"{s.id}#{n}" in taken:
                n += 1
            taken.add(f"{s.id}#{n}")
            examples.append({
                "id": f"{s.id}#{n}", "item": s.id, "kind": kind, "source_sha256": s.text.sha256, "now": now_local,
                "given": given, "write": row["write"].strip(), "expect": row["expect"],
                "by": s.id if row["expect"] == "refuse" else None, "after": after,
                "why": row.get("why", ""), "check": "unchecked", "note": "",
                "made_by": {"prompt_sha256": a.prompt_sha256, "system_sha256": a.system_sha256, **a.meta}})
            summary["written"] += 1
    return summary


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A JSON object whose key comes twice with a list each time (a table named twice) keeps both lists' rows."""
    out: dict[str, Any] = {}
    for k, v in pairs:
        out[k] = out[k] + v if k in out and isinstance(out[k], list) and isinstance(v, list) else v
    return out


def _parse(text: str) -> Any:
    """The JSON in a model answer, as llm.parse_json reads it, a repeated key's lists put together."""
    starts = [i for i in (text.find("["), text.find("{")) if i >= 0]
    if not starts:
        raise ValueError(f"no JSON in: {text[:200]}")
    return json.JSONDecoder(object_pairs_hook=_pairs).raw_decode(text, min(starts))[0]


def merged(tables: dict[str, Any], app: str, keys: dict[str, list[str]] | None = None) -> dict[str, list[Any]]:
    """`given` or `after` with each table once, named <app>.<table>: the rows of a table named twice put together.
    With `keys` (each table's key columns), a row whose key comes twice is refused."""
    out: dict[str, list[Any]] = {}
    for name, rows in tables.items():
        if not isinstance(rows, list):
            raise ValueError(f"{name} is not a list of rows")
        out.setdefault(f"{app}.{_bare(name, app)}", []).extend(rows)
    for name, rows in out.items():
        key = (keys or {}).get(_bare(name, app)) or []
        seen: set[str] = set()
        for row in rows:
            if isinstance(row, dict) and key and all(k in row for k in key):
                mark = json.dumps([row[k] for k in key], default=str)
                if mark in seen:
                    raise ValueError(f"{name} holds the row {dict(zip(key, json.loads(mark)))} twice")
                seen.add(mark)
    return out


def _app_numbered(schema: StateSchema, table: str, keys: dict[str, list[str]]) -> list[str]:
    """The key of `table` when the app numbers its rows (its one key column is set by the app only), else []."""
    t = next((x for x in schema.tables if x.name == table), None)
    key = keys.get(table) or (t.key_columns if t else [])
    if t is None or len(key) != 1:
        return []
    c = next((x for x in t.columns if x.name == key[0]), None)
    return key if c is not None and list(c.set_by) == ["app"] else []


def _unpin(schema: StateSchema, given: dict[str, list[Any]], after: dict[str, list[Any]],
           keys: dict[str, list[str]]) -> int:
    """The number the app gives a new row, left out of `after` (changed in place): a key of an app-numbered table
    that no row of `given` holds. Returns how many were left out. (compare_after does the same for older examples,
    and compares the rows that name the new row with the number it got.)"""
    n = 0
    for name, rows in after.items():
        table = _bare(name, schema.name)
        key = _app_numbered(schema, table, keys)
        if not key:
            continue
        held = {json.dumps(r.get(key[0]), default=str) for r in given.get(name, []) if isinstance(r, dict)}
        for r in rows:
            if isinstance(r, dict) and key[0] in r and json.dumps(r[key[0]], default=str) not in held:
                if not _named_elsewhere(after, name, r[key[0]]):
                    del r[key[0]]
                    n += 1
    return n


def _named_elsewhere(after: dict[str, list[Any]], name: str, value: Any) -> bool:
    """Whether another table's expected rows hold `value` (a link to the new row, kept so compare_after maps it)."""
    return any(isinstance(r, dict) and value in r.values() for k, rows in after.items() if k != name for r in rows)


def refuser(message: str | None) -> str:
    """What refused a write, from its message: the rule's or change's id it starts with, else what the layer
    checked (what a table takes, a time's form, a key, a link, the storage)."""
    text = message or ""
    m = re.match(r"([A-Za-z_]\w*\.(?:[CR]\d+|access|key\.[^\s:]+)):", text)
    if m:
        return m.group(1)
    for words, what in ((("does not add rows", "does not change rows", "does not delete rows", "is not set on a new",
                          "is set after the row exists", "cannot be changed"), "what the table takes"),
                        (("takes your local time",), "a time's form"),
                        (("its keys are", "has its row already"), "the table's keys"),
                        (("a link points to a row", "still name this row"), "a link"),
                        (("that you cannot see",), "a link to a row out of sight"),
                        (("constraint failed",), "the storage")):
        if any(w in text for w in words):
            ids = re.findall(r"\b[A-Za-z_]\w*\.(?:[CR]\d+)\b", text)
            return what + (f" ({', '.join(sorted(set(ids)))})" if ids else "")
    return "other: " + text[:80]


def _shape(row: Any) -> str | None:
    if not isinstance(row, dict):
        return "an example is an object"
    if row.get("expect") not in ("refuse", "accept"):
        return "expect is refuse or accept"
    if not isinstance(row.get("write"), str) or not row["write"].strip():
        return "write is one SQL statement"
    for part in ("given", "after"):
        value = row.get(part)
        if value is not None and (not isinstance(value, dict) or any(not isinstance(v, list) for v in value.values())):
            return f"{part} maps tables to lists of rows"
    return None


# ── running an example ───────────────────────────────────────────────────────────────────────────────────────
def empty_layer(schema: StateSchema, art: dict[str, Any], out: Path, *, zone: str,
                source_db: Path | None = None, require_frozen: bool = False, allow_unverified: bool = True,
                trace: bool = False) -> dict[str, Any]:
    """The layer with no rows: a port of the app's database emptied first (its tables, keys and foreign keys kept),
    or a new app. The keys of a Keys table keep their defaults."""
    if source_db is None:
        return layer.build(schema, art, out, zone=zone, require_frozen=require_frozen,
                           allow_unverified=allow_unverified, trace=trace)
    with tempfile.TemporaryDirectory(prefix="exoapp_empty_") as tmp:
        empty = Path(tmp) / "empty.db"
        src = sqlite3.connect(f"{Path(source_db).resolve().as_uri()}?mode=ro", uri=True)
        dst = sqlite3.connect(empty)
        try:
            src.backup(dst)
            dst.execute("PRAGMA foreign_keys = OFF")
            for (name,) in dst.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE "
                                       "'sqlite_%'").fetchall():
                dst.execute(f"DELETE FROM {q(name)}")
            dst.commit()
        finally:
            src.close()
            dst.close()
        return layer.build(schema, art, out, zone=zone, source_db=empty, require_frozen=require_frozen,
                           allow_unverified=allow_unverified, trace=trace)


def _bare(table: str, app: str) -> str:
    return table.split(".", 1)[1] if table.startswith(app + ".") else table


def _zero(declared: str) -> Any:
    declared = (declared or "").upper()
    return 0 if "INT" in declared or "BOOL" in declared else 0.0 if any(t in declared for t in ("REAL", "FLOA", "DOUB")) \
        else b"" if "BLOB" in declared else ""


def _order(tables: list[str], meta: dict[str, Any]) -> list[str]:
    """Parents before the rows that name them (the app's foreign keys)."""
    info = {**meta.get("other_tables", {}), **meta["tables"]}
    parents = {t: {fk["table"].removeprefix(layer.BASE) for fk in info.get(t, {}).get("fks", [])} for t in tables}
    done: list[str] = []
    while len(done) < len(tables):
        ready = [t for t in tables if t not in done and parents[t] - {t} <= set(done) | (set(parents[t]) - set(tables))]
        if not ready:  # a cycle: the rest in the order given
            done += [t for t in tables if t not in done]
            break
        done += ready
    return done


def _stored_value(table: str, column: str, value: Any, meta: dict[str, Any], zone: ZoneInfo) -> Any:
    if isinstance(value, bool):
        value = int(value)
    spec = (meta["tables"].get(table) or {}).get("times", {}).get(column)
    if spec is None or isinstance(value, (dict, list)):
        return json.dumps(value) if isinstance(value, (dict, list)) else value
    if spec.get("when") is not None:  # a time only in some rows: a number stays as written
        if isinstance(value, (int, float)) and value != 0:
            return value
    if not timeforms.time_ok(value, spec, zone):
        raise ValueError(f"{table}.{column}: {value!r} is not a local time of its form")
    return timeforms.to_stored(value, spec, zone, update=True)


def set_up(path: Path, given: dict[str, list[dict[str, Any]]], meta: dict[str, Any]) -> None:
    """The `given` rows in the layer at `path`, as the app holds them: each named table's rows replaced by these,
    times turned to the stored form, a NOT NULL column with no default and no value given set to its type's zero."""
    zone = ZoneInfo(meta["zone"])
    app = meta["app"]
    info = {**meta.get("other_tables", {}), **meta["tables"]}
    given = merged(given, app, {t: _key_of(d) for t, d in info.items()})
    tables = [_bare(t, app) for t in given]
    for t in tables:
        if t not in info:
            raise ValueError(f"given names {t}, which is not a table of the app")
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA foreign_keys = OFF")
        con.execute("PRAGMA recursive_triggers = ON")
        order = _order(tables, meta)
        for t in reversed(order):
            con.execute(f"DELETE FROM {q(layer.BASE + t)}")
        for t in order:
            rows = given[f"{app}.{t}"]
            base = {r["name"]: r for r in info[t]["base"]}
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError(f"a row of {t} is not an object")
                unknown = sorted(set(row) - set(base))
                if unknown:
                    raise ValueError(f"{t} has no column {unknown}")
                values = {c: _stored_value(t, c, v, meta, zone) for c, v in row.items()}
                for c, r in base.items():
                    if c not in values and r["notnull"] and r["default"] is None and not r["pk"]:
                        values[c] = _zero(r["type"])
                cols = list(values)
                con.execute(f"INSERT INTO {q(layer.BASE + t)} ({', '.join(map(q, cols))}) VALUES "
                            f"({', '.join('?' * len(cols))})" if cols else
                            f"INSERT INTO {q(layer.BASE + t)} DEFAULT VALUES", [values[c] for c in cols])
        con.commit()
    except sqlite3.Error as e:
        raise ValueError(f"the given rows do not go in: {runtime.sql_message(e, app)}") from None
    finally:
        con.close()


def _key_of(d: dict[str, Any]) -> list[str]:
    """A table's key columns, from the built layer's record."""
    return d.get("key") or [r["name"] for r in sorted(d["base"], key=lambda r: r["pk"]) if r["pk"]]


def _norm(value: Any) -> Any:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, bytes):
        return value.hex()
    return value


def compare_after(path: Path, after: dict[str, list[dict[str, Any]]], meta: dict[str, Any],
                  given: dict[str, list[dict[str, Any]]] | None = None) -> list[str]:
    """Where the stored rows differ from `after`: each named table's rows, on the columns the expected rows give,
    the expected values turned to the stored form. Every row the user sees must be expected; a row the user does not
    see (the access's read) is compared only when an expected row is it. A key that `after` gives an app-numbered new
    row (one `given` does not hold) is not compared; the rows of other tables that name it are compared with the
    number the row got (parents first)."""
    zone = ZoneInfo(meta["zone"])
    app = meta["app"]
    info = {**meta.get("other_tables", {}), **meta["tables"]}
    after = merged(after, app)
    given = merged(given or {}, app)
    names = {n.lower(): layer.BASE + n for n in info}
    out = []
    pins: dict[tuple[str, str], dict[Any, Any]] = {}  # (table, key column): number written -> number given
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        tables = [_bare(n, app) for n in after]
        for t in _linked_order([x for x in tables if x in info], meta) + [x for x in tables if x not in info]:
            rows = after[f"{app}.{t}"]
            if t not in info:
                out.append(f"{t}: not a table of the app")
                continue
            d = info[t]
            try:
                stored = [{k: _norm(r[k]) for k in r.keys()} for r in
                          con.execute(f"SELECT rowid AS \"__rowid\", * FROM {q(layer.BASE + t)}")]
                read = d.get("read")
                seen = {r[0] for r in con.execute(f"SELECT rowid FROM {q(layer.BASE + t)} WHERE "
                                                  f"({sqltext.rewrite_tables(read, names)})")} \
                    if read and str(read).strip() not in ("1", "TRUE") else {r["__rowid"] for r in stored}
                want = [{c: _norm(_stored_value(t, c, v, meta, zone)) for c, v in r.items()} for r in rows]
                held = [{c: _norm(_stored_value(t, c, v, meta, zone)) for c, v in r.items()}
                        for r in given.get(f"{app}.{t}", [])]
            except (sqlite3.Error, ValueError) as e:
                out.append(f"{t}: {runtime.sql_message(e, app) if isinstance(e, sqlite3.Error) else e}")
                continue
            links = {f: (fk["table"].removeprefix(layer.BASE), to) for fk in d.get("fks", [])
                     for f, to in zip(fk["from"], fk["to"], strict=True)}
            for c, ref in _described_links(meta, t).items():
                links.setdefault(c, ref)
            key = _key_of(d)
            numbered = key if len(key) == 1 and t in meta["tables"] and \
                list(meta["tables"][t]["columns"].get(key[0], {}).get("set_by", [])) == ["app"] else []
            held_keys = {json.dumps(r.get(key[0]), default=str) for r in held} if numbered else set()
            left_seen = [r for r in stored if r["__rowid"] in seen]
            left_unseen = [r for r in stored if r["__rowid"] not in seen]
            failed = False
            for w in want:  # each expected row, by the columns it gives, against a stored row of its own
                w = {c: pins.get(links[c], {}).get(v, v) if c in links else v for c, v in w.items()}
                pinned = None
                if numbered and numbered[0] in w and json.dumps(w[numbered[0]], default=str) not in held_keys:
                    pinned = w.pop(numbered[0])
                match = next((r for r in left_seen if all(c in r and r[c] == v for c, v in w.items())), None) or \
                    next((r for r in left_unseen if all(c in r and r[c] == v for c, v in w.items())), None)
                if match is None:
                    out.append(f"{t}: no stored row is {w}; stored "
                               f"{[{c: r.get(c) for c in w} for r in left_seen + left_unseen]}")
                    failed = True
                    break
                (left_seen if match in left_seen else left_unseen).remove(match)
                if pinned is not None:
                    pins.setdefault((t, numbered[0]), {})[pinned] = match[numbered[0]]
            if not failed and left_seen:
                out.append(f"{t}: {len(want)} rows expected, and the user sees {len(left_seen)} more: "
                           f"{[{k: v for k, v in r.items() if k != '__rowid'} for r in left_seen[:3]]}")
    finally:
        con.close()
    return out


def _linked_order(tables: list[str], meta: dict[str, Any]) -> list[str]:
    """Parents before the rows that name them: by the app's foreign keys and by the links the agent's docs give."""
    info = {**meta.get("other_tables", {}), **meta["tables"]}
    parents = {t: {fk["table"].removeprefix(layer.BASE) for fk in info[t].get("fks", [])}
               | {target for target, _ in _described_links(meta, t).values()} for t in tables}
    done: list[str] = []
    while len(done) < len(tables):
        ready = [t for t in tables if t not in done and (parents[t] - {t}) & set(tables) <= set(done)]
        if not ready:  # a cycle: the rest in the order given
            done += [t for t in tables if t not in done]
            break
        done += ready
    return done


_DRAWN = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|\d{9,}")


def _digests(path: Path, tables: list[str]) -> dict[str, str]:
    """Each table's stored rows, as a digest: to see which tables a write changed."""
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    try:
        return {t: hashlib.sha256(json.dumps(sorted(json.dumps(r, default=str) for r in
                                                    con.execute(f"SELECT * FROM {q(layer.BASE + t)}"))).encode()
                                  ).hexdigest() for t in tables}
    finally:
        con.close()


def left_rows(path: Path, meta: dict[str, Any], tables: list[str], given: dict[str, list[dict[str, Any]]]
              ) -> dict[str, list[str]]:
    """The stored rows of `tables` (those a write changed), each row as JSON, sorted, with what differs between two
    tries that did the same: the number the app gives a new row (an app-numbered key no row of `given` holds) and
    every value naming it become a label given by the row's content, parents first; and a value the app drew at
    random for a new row (a uuid, or a long number written as text, in a column only the app sets) becomes
    "<drawn>". The clock is frozen, so times stay as stored."""
    app = meta["app"]
    info = {**meta.get("other_tables", {}), **meta["tables"]}
    given = merged(given, app)
    con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        stored = {t: [{k: _norm(r[k]) for k in r.keys()} for r in con.execute(f"SELECT * FROM {q(layer.BASE + t)}")]
                  for t in tables}
    finally:
        con.close()
    labels: dict[tuple[str, str], dict[str, str]] = {}  # (table, key column): JSON of a new number -> its label
    drawn: set[str] = set()
    links = {t: {f: (fk["table"].removeprefix(layer.BASE), to) for fk in info[t].get("fks", [])
                 for f, to in zip(fk["from"], fk["to"], strict=True)} | _described_links(meta, t) for t in tables}
    news: dict[str, list[dict[str, Any]]] = {}
    for t in tables:
        key = _key_of(info[t])
        columns = (meta["tables"].get(t) or {}).get("columns", {})
        numbered = key if len(key) == 1 and list(columns.get(key[0], {}).get("set_by", [])) == ["app"] else []
        held = {json.dumps(_norm(r.get(numbered[0])), default=str) for r in given.get(f"{app}.{t}", [])} \
            if numbered else set()
        times = set((meta["tables"].get(t) or {}).get("times", {}))
        news[t] = [r for r in stored[t] if numbered and json.dumps(r.get(numbered[0]), default=str) not in held]
        for r in news[t]:
            for c, v in r.items():
                if c not in times and c not in numbered and isinstance(v, str) and _DRAWN.fullmatch(v) \
                        and list(columns.get(c, {}).get("set_by", [])) == ["app"]:
                    drawn.add(v)
        if numbered:
            labels[(t, numbered[0])] = {}

    def shown(t: str, r: dict[str, Any], skip: str | None = None) -> dict[str, Any]:
        out = {}
        for c, v in r.items():
            if c == skip:
                continue
            ref = links[t].get(c)
            text = json.dumps(v, default=str)
            if isinstance(v, str) and v in drawn:
                v = "<drawn>"
            elif ref is not None and text in labels.get(ref, {}):
                v = labels[ref][text]
            out[c] = v
        return out

    for t in _linked_order(tables, meta):  # parents first, so a child's content holds its parent's label
        key = _key_of(info[t])
        if (t, key[0] if key else "") in labels:
            ordered = sorted(news[t], key=lambda r: json.dumps(shown(t, r, key[0]), sort_keys=True, default=str))
            for n, r in enumerate(ordered, 1):
                labels[(t, key[0])][json.dumps(r[key[0]], default=str)] = f"<new {t} {n}>"
    out = {}
    for t in tables:
        key = _key_of(info[t])
        own = labels.get((t, key[0])) if key else None
        rows = []
        for r in stored[t]:
            row = shown(t, r)
            if own is not None and json.dumps(r.get(key[0]), default=str) in own:
                row[key[0]] = own[json.dumps(r[key[0]], default=str)]
            rows.append(json.dumps(row, sort_keys=True, default=str))
        out[t] = sorted(rows)
    return out


def _described_links(meta: dict[str, Any], table: str) -> dict[str, tuple[str, str]]:
    """The links the agent's docs give a table's columns (describe.py): column -> (table, column)."""
    out = {}
    for t in meta.get("description", {}).get("tables", []):
        if t["table_name"].split(".", 1)[1] == table:
            for c in t["columns"]:
                if c.get("references"):
                    _, target, column = c["references"].split(".", 2)
                    out[c["name"]] = (target, column)
    return out


def run(template: Path, example: dict[str, Any], work: Path, seed: int = 0) -> dict[str, Any]:
    """One example on a copy of the empty layer `template`: {"passed", "taken", "message", "problems", "set_up",
    "refused_by", "rows"}: rows are those of every table the write changed, as left_rows gives them, which testing
    compares between tries. On a traced layer (layer.build(trace=True)) also the effects that wrote one column of
    one row, "overlaps"."""
    handle, name = tempfile.mkstemp(prefix="example_", suffix=".db", dir=work)
    os.close(handle)
    copy = Path(name)
    shutil.copy(template, copy)
    try:
        meta = runtime.read_meta(copy)
        try:
            set_up(copy, example.get("given") or {}, meta)
        except ValueError as e:
            return {"passed": False, "set_up": str(e), "taken": None, "message": None, "problems": []}
        now_utc = timeforms.utc_text(datetime.fromisoformat(example.get("now") or NOW_LOCAL), ZoneInfo(meta["zone"]))
        app = runtime.ExoApp(None, now_utc=now_utc, tables=copy, seed=seed)
        layer.trace_overlaps(copy)  # what setting the given rows up wrote is not the write's
        tables = [*meta.get("other_tables", {}), *meta["tables"]]
        before = _digests(copy, tables)
        try:
            result = app.query(example["write"])
            taken, message = True, json.dumps(result)
        except Exception as e:  # noqa: BLE001 - a refusal is an outcome
            taken, message = False, str(e).removeprefix("SQL error: ")
        overlaps = layer.trace_overlaps(copy)
        after_digests = _digests(copy, tables) if taken else before
        touched = [t for t in tables if after_digests[t] != before[t]]
        rows = left_rows(copy, meta, touched, example.get("given") or {}) if touched else {}
        problems: list[str] = []
        refused_by = None if taken else refuser(message)
        if example["expect"] == "refuse":
            # refused is what the example asks, whichever check refuses first (what the table takes, a time's form
            # and the like come before a rule): refused_by says which, for the developer and the test report
            if taken:
                problems.append("taken, but it should be refused")
        else:
            if not taken:
                problems.append(f"refused: {message}")
            elif example.get("after"):
                problems += compare_after(copy, example["after"], meta, example.get("given") or {})
        return {"passed": not problems, "set_up": None, "taken": taken, "message": message, "problems": problems,
                "overlaps": overlaps, "refused_by": refused_by, "rows": rows}
    finally:
        copy.unlink(missing_ok=True)
