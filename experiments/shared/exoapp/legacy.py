"""The module-level shapes that exoapp_tasksorg's callers read (counts.py, judge_paths.py, appfolder.py, app.py's
grading helpers), made for a generated layer from its record, so those callers can run on it unchanged:

    SCHEMA        {table: {"rows": None, "columns": {column: {"type", "pk", "fk", "not_null", "meaning",
                   "hidden_on_purpose", ...}}}}: every table of the app's storage. A column the agent does not see
                   (its access line hides it, or the state schema leaves it out) is hidden_on_purpose, which is what those
                   callers skip.
    ANNOTATIONS   {"app", "tables": {table: {"read_scope", "read_predicate", "write_predicate", "insert",
                   "delete", "own_only_columns"}}, "columns": {"<table>.<column>": {"role", "user_write", "kind",
                   "time_unit", "meaning", "references"}}}: read_scope "own" for a table of the state schema, "none"
                   for the rest; "references" ("<table>.<column>") for a link that is not a foreign key of the
                   app's storage, as the agent's docs give it (describe.py: the column's text says it).
    TABLE_DESCRIPTIONS, visible_tables(), STORED, _sql_message, open_tables, utc_text, utc_ms, local_now

What the state schema does not hold is not made up: the annotations' reasons ("read_why", "why") are left out, a
column's role is key, fk, user or app (not "copy"), and its kind is time, bool, json, number or text (not
"category"). The predicates are the compiled access's SQL, which names the app's tables plainly, as hypothesis 1's
annotations do.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import runtime, timeforms
from .layer import BASE, STORED

_KINDS = {"time": "time", "bool": "bool", "json": "json", "integer": "number", "real": "number"}


def _column(r: dict[str, Any], fk: str | None, meaning: str, hidden: bool) -> dict[str, Any]:
    return {"type": (r["type"] or "").upper(), "pk": bool(r["pk"]), "fk": fk, "not_null": bool(r["notnull"]),
            "distinct": None, "meaning": meaning, "api_verdict": None, "api_not_returned_kind": None,
            "hidden_on_purpose": hidden}


def _fk_targets(fks: list[dict[str, Any]]) -> dict[str, str]:
    return {f: f"{fk['table'].removeprefix(BASE)}.{to}" for fk in fks for f, to in zip(fk["from"], fk["to"], strict=True)}


def shapes(tables: Path | str) -> tuple[dict[str, Any], dict[str, Any]]:
    """SCHEMA and ANNOTATIONS for the layer built at `tables`."""
    meta = runtime.read_meta(tables)
    schema: dict[str, Any] = {}
    ann: dict[str, Any] = {"app": meta["app"], "tables": {}, "columns": {}}
    linked = {(t["table_name"].split(".", 1)[1], c["name"]): c["references"].split(".", 1)[1]
              for t in meta["description"]["tables"] for c in t["columns"] if c.get("references")}
    for t, d in meta["tables"].items():
        fk = _fk_targets(d["fks"])
        shown = set(d["shown"])
        cols = {r["name"]: _column(r, fk.get(r["name"]), (d["columns"].get(r["name"]) or {}).get("holds", ""),
                                   r["name"] not in shown) for r in d["base"]}
        schema[t] = {"rows": None, "columns": cols}
        takes = d["takes"]
        ann["tables"][t] = {"read_scope": "own", "read_predicate": d["read"] or "1", "own_only_columns": [],
                            "write_predicate": d["write"], "insert": takes["INSERT"] is not None,
                            "delete": bool(takes["DELETE"])}
        inserted, updated = set(takes["INSERT"] or []), set(takes["UPDATE"] or [])
        for name, info in d["columns"].items():
            by_user = "user" in info["set_by"]
            created, changed = by_user and name in inserted, by_user and name in updated
            entry = {"role": "key" if cols[name]["pk"] else "fk" if cols[name]["fk"] else "user" if by_user else "app",
                     "user_write": "create_update" if created and changed else "create" if created else
                     "update" if changed else "none",
                     "kind": _KINDS.get(info["type"], "text"), "meaning": info["holds"]}
            spec = d["times"].get(name)
            if spec is not None and spec["form"] == "epoch ms":
                entry["time_unit"] = "epoch_ms"
            if (t, name) in linked and not cols[name]["fk"]:
                entry["references"] = linked[(t, name)]
            ann["columns"][f"{t}.{name}"] = entry
    for t, d in meta.get("other_tables", {}).items():
        fk = _fk_targets(d["fks"])
        schema[t] = {"rows": None, "columns": {r["name"]: _column(r, fk.get(r["name"]), "", True) for r in d["base"]}}
        ann["tables"][t] = {"read_scope": "none", "read_predicate": "0", "own_only_columns": [], "write_predicate": None,
                            "insert": False, "delete": False}
    return schema, ann


def module_names(tables: Path | str, exoapp_class: type | None = None) -> dict[str, Any]:
    """The names exoapp_tasksorg's callers take from it, for the layer built at `tables` (all users of one app
    version share them): set them on that module, as appfolder.configure() sets its own, to run those callers on
    generated layers. exoapp_class is an ExoApp.configured(...) class, which builds a user's layer as
    TasksOrgExoApp(db, work, ...) does."""
    meta = runtime.read_meta(tables)
    schema, ann = shapes(tables)
    zone, app = ZoneInfo(meta["zone"]), meta["app"]
    visible = [t for t, a in ann["tables"].items() if a["read_scope"] != "none"]
    names: dict[str, Any] = {
        "APP": app, "STORED": STORED, "SCHEMA": schema, "ANNOTATIONS": ann,
        "TABLE_DESCRIPTIONS": {t: d["one_line"] for t, d in meta["tables"].items()},
        "visible_tables": lambda: list(visible),
        "_sql_message": lambda e: runtime.sql_message(e, app),
        "open_tables": runtime.open_tables,
        "utc_text": lambda local: timeforms.utc_text(local, zone),
        "utc_ms": lambda now_utc: timeforms.now_value("epoch ms", now_utc, zone),
        "local_now": lambda now_utc: timeforms.local_now(now_utc, zone),
    }
    if exoapp_class is not None:
        names["TasksOrgExoApp"] = exoapp_class
    return names

