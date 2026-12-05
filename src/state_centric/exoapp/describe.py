"""The description the agent reads: made from a state schema's sentences and ids only (../state_schema/README.md,
the paragraph after "접근 범위·트리거·상태 제약에 붙이는 것"). Each table's one-line description, its columns, its changes and rules
with their ids, its access and its keys. No basis, no example writes (they are not in the schema file) and no
[unverified: ...] mark; columns the access line hides are left out.

A column's type is what the agent writes: a time column is the user's local text (timeforms.AGENT_FORMS), the
one thing here not copied from a sentence, since the agent's tables do not show the stored form. Two things the
agent needs to join and to change a row are added as the hand-written docs give them (exoapp_tasksorg.table_doc):
" (primary key)" after the type of a column of the table's primary key, and "references": "<app>.<table>.<column>"
for a column that names a row of another table. Both come from the built layer's storage when there is one (its
primary keys and foreign keys); otherwise, and for a link the storage does not hold, from the schema: the `, key`
mark, and a column's text that says "by <table>.<column>" or "links to <table>" (that table's key).
"""
from __future__ import annotations

import re
from typing import Any

from .schema import Column, StateSchema, Table
from .timeforms import AGENT_FORMS

_BY = re.compile(r"\bby\s+([A-Za-z_]\w*)\.([A-Za-z_]\w*)\b")
_LINKS_TO = re.compile(r"\blinks\s+to\s+([A-Za-z_]\w*)(?:\.([A-Za-z_]\w*))?(?:\.([A-Za-z_]\w*))?")


# How the agent's docs tell what a family of keys is, once for the table (each family row gives its patterns).
FAMILY_TEXT = ("some keys come in families, written as patterns: a <table.column> in a pattern stands for that "
               "column of a row of {app}.<table> you can see (the placeholders of one table from the same row), and "
               "<one of a, b> for one of those words. A key the pattern makes for such rows is a member: it has no "
               "row until an INSERT adds one with a value in the family's value form, and then changes by an UPDATE "
               "of its value as the other keys do.")


def agent_type(c: Column) -> str:
    """A column's type as the agent reads and writes it."""
    if c.time is not None:
        text = f"text, your local time: {AGENT_FORMS[c.time.kind]}"
        if c.time.none == 0:
            text += (f", or the integer 0 for none: 0 is not equal to the text '0' and sorts before every date text, "
                     f"so a comparison such as {c.name} < '<a date>' also holds for a row with none")
        else:
            text += ", or NULL for none"
        if c.time.when is not None:
            column, values = c.time.when
            shown = " or ".join(repr(v) if isinstance(v, str) else str(v) for v in values)
            text = f"when {column} is {shown}, {text}; otherwise the value its description gives"
    elif c.type == "bool":
        text = "bool (0 or 1)"
    else:
        text = c.type + (f" {c.note}" if c.note else "")
    return text


def text_links(schema: StateSchema) -> dict[str, dict[str, str]]:
    """The links the columns' texts state, {table: {column: "<app>.<table>.<column>"}}: "by <table>.<column>" for a
    column of that table, or "links to [<app>.]<table>[.<column>]" (no column: the table's one key column)."""
    tables = {t.name.lower(): t for t in schema.tables}
    out: dict[str, dict[str, str]] = {}

    def target(table: str, column: str | None) -> str | None:
        t: Table | None = tables.get(table.lower())
        if t is None:
            return None
        if column is None:
            return f"{schema.name}.{t.name}.{t.key_columns[0]}" if len(t.key_columns) == 1 else None
        c = next((x for x in t.columns if x.name.lower() == column.lower()), None)
        return f"{schema.name}.{t.name}.{c.name}" if c is not None else None

    for t in schema.tables:
        for c in t.columns:
            text, found = c.holds.clean, None
            for m in _BY.finditer(text):
                found = target(m.group(1), m.group(2))
                if found:
                    break
            if not found and (m := _LINKS_TO.search(text)):
                parts = [x for x in m.groups() if x]
                if parts and parts[0].lower() == schema.name.lower():
                    parts = parts[1:]
                if parts:
                    found = target(parts[0], parts[1] if len(parts) > 1 else None)
            if found:
                out.setdefault(t.name, {})[c.name] = found
    return out


def describe(schema: StateSchema, hidden: dict[str, list[str]] | None = None, *,
             keys: dict[str, list[str]] | None = None, links: dict[str, dict[str, str]] | None = None
             ) -> dict[str, Any]:
    """Every table's description, as the agent reads it. `hidden` names the columns each table's access line hides (the
    compiled access's "hidden"); `keys` each table's primary key columns and `links` each column's link
    ("<app>.<table>.<column>"), from the built layer's storage (layer.py), over what the schema says."""
    hidden = hidden or {}
    stated = text_links(schema)
    tables = []
    for t in schema.tables:
        gone = set(hidden.get(t.name, ())) | {c.name for c in t.columns if c.hidden}
        key = set((keys or {}).get(t.name) or t.key_columns)
        link = {**stated.get(t.name, {}), **(links or {}).get(t.name, {})}

        def shown_target(ref: str) -> bool:  # a link to a table and column the agent sees
            _, table, column = ref.split(".", 2)
            target = next((x for x in schema.tables if x.name == table), None)
            gone_there = set(hidden.get(table, ())) | ({c.name for c in target.columns if c.hidden} if target else set())
            return target is not None and column not in gone_there

        columns = []
        for c in t.columns:
            if c.name in gone:
                continue
            entry = {"name": c.name, "type": agent_type(c) + (" (primary key)" if c.name in key else ""),
                     "set_by": ", ".join(c.set_by), "description": c.holds.clean}
            if c.name in link and shown_target(link[c.name]):
                entry["references"] = link[c.name]
            columns.append(entry)
        tables.append({
            "table_name": t.qualified,
            "state": t.state,
            "description": t.one_line.clean if t.one_line else "",
            "columns": columns,
            "changes": [{"id": s.id, "text": s.text.clean} for s in t.changes],
            "rules": [{"id": s.id, "text": s.text.clean} for s in t.rules],
            "access": t.access.clean if t.access else "",
            **({"keys": [{"key": k.key, "value_form": k.value_form.clean, "default": k.default,
                          "description": k.does.clean, **({"family": k.patterns} if k.family else {})}
                         for k in t.keys]} if t.keys else {}),
            **({"key_families": FAMILY_TEXT.format(app=schema.name)} if any(k.family for k in t.keys) else {}),
        })
    return {"app": schema.name, "title": schema.app, "version": schema.version, "tables": tables}


def table_descriptions(desc: dict[str, Any]) -> list[dict[str, str]]:
    """apis.sql.show_table_descriptions: each table's name and one-line description."""
    return [{"name": t["table_name"], "description": t["description"]} for t in desc["tables"]]


def table_doc(desc: dict[str, Any], table: str) -> dict[str, Any] | None:
    """apis.sql.show_table_doc: one table's description, by its name with or without the app's."""
    bare = table.split(".", 1)[1] if table.startswith(desc["app"] + ".") else table
    return next((t for t in desc["tables"] if t["table_name"] == f"{desc['app']}.{bare}"), None)


def render(desc: dict[str, Any]) -> str:
    """The description as plain text, every table in turn (for a prompt or a review)."""
    parts = []
    for t in desc["tables"]:
        lines = [f"{t['table_name']} ({t['state']}): {t['description']}"]
        lines += [f"  {c['name']} — {c['type']}; set by {c['set_by']}: {c['description']}"
                  + (f" (references {c['references']})" if c.get("references") else "") for c in t["columns"]]
        if t["changes"]:
            lines.append("  Changes:")
            lines += [f"    {s['id']} {s['text']}" for s in t["changes"]]
        if t["rules"]:
            lines.append("  Rules:")
            lines += [f"    {s['id']} {s['text']}" for s in t["rules"]]
        lines.append(f"  Access: {t['access']}")
        if t.get("key_families"):
            lines.append(f"  Key families: {t['key_families']}")
        for k in t.get("keys", []):
            default = "none" if k["default"] is None else repr(k["default"])
            if k.get("family"):
                lines.append(f"  keys {' or '.join(k['family'])} — {k['value_form']}; a member has no row until a "
                             f"write adds it: {k['description']}")
            else:
                lines.append(f"  key {k['key']} — {k['value_form']}; default {default}: {k['description']}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)
