"""Random writes made from the state schema's types and value lists, with no model (README.md, "LLM 단계", step 3).

A write is one SQL statement on the agent's tables, in the agent's form (a time as local text). Values come from
each column's type and from the values its "what it holds" text names (numbers, 'quoted' and `backticked` words);
a column that links to another table ("links to <app>.<table>", or a foreign key of the app's database) takes a
row of that table. A write names its row by its place, e.g. WHERE "id" = (SELECT "id" FROM app.notes ORDER BY "id"
LIMIT 1 OFFSET 2), so the same text runs on any state: every try is tried on exactly the same writes.
"""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta
from typing import Any

from .schema import Column, StateSchema, Table
from .sqltext import lit, q

_LINK = re.compile(r"\blinks to `?(?P<app>[A-Za-z_]\w*)\.(?P<table>[A-Za-z_]\w*)`?")
_QUOTED = re.compile(r"'([^'\n]{0,40})'")
_TICKED = re.compile(r"`([^`\s]{1,40})`")
_NUMBER = re.compile(r"(?<![\w.:-])-?\d+(?:\.\d+)?(?![\w.:])")
OPS = (("INSERT", 0.45), ("UPDATE", 0.40), ("DELETE", 0.15))


def _mined(text: str) -> tuple[list[str], list[str]]:
    """The numbers and the words a column's text names: its value list."""
    return _NUMBER.findall(text), _QUOTED.findall(text) + [w for w in _TICKED.findall(text) if not w.isdigit()]


def _time_values(c: Column, now: datetime) -> list[str]:
    days = [now + timedelta(days=d) for d in (-3, -1, 0, 1, 7, 30)]
    kind = c.time.kind
    out = []
    for d in days:
        if kind in ("day", "day or moment"):
            out.append(lit(d.strftime("%Y-%m-%d")))
        if kind in ("moment", "day or moment"):
            out.append(lit(d.strftime("%Y-%m-%d") + " 09:30" + (":15" if kind == "moment" else "")))
            out.append(lit(d.strftime("%Y-%m-%d") + " 18:00"))
    none = "0" if c.time.none == 0 else "NULL"
    out += [none, "''", "NULL", lit("next week"), "1793736000000"]
    if c.time.when is not None:
        out += ["-3600000", "900000", "0"]
    return out


def value_pool(c: Column) -> list[str]:
    """SQL literals a write may give the column."""
    numbers, words = _mined(c.holds.clean)
    if c.time is not None:
        return _time_values(c, datetime(2026, 10, 28, 10))
    if c.type == "bool":
        return ["0", "1", "NULL", "2"]
    if c.type == "integer":
        return sorted(set(["0", "1", "-1", "2", "3", "99", "NULL"] + [n for n in numbers if "." not in n]))
    if c.type == "real":
        return sorted(set(["0", "2.5", "-5", "60", "NULL"] + numbers))
    if c.type == "json":
        return ["'[]'", "'{}'", lit('["1"]'), lit("not json"), "NULL"]
    if c.type == "blob":
        return ["NULL", "x'00'"]
    return sorted(set(["''", "'a'", "'Errands'", "' padded '", lit("it's"), "NULL"] + [lit(w) for w in words]))


class Writer:
    """Random writes for one schema and one built layer's record (runtime.read_meta)."""

    def __init__(self, schema: StateSchema, meta: dict[str, Any], seed: int = 0, tables: list[str] | None = None):
        self.schema, self.meta, self.rng = schema, meta, random.Random(seed)
        self.tables = [t for t in schema.tables if tables is None or t.name in tables]
        self.app = schema.name
        self.links: dict[tuple[str, str], tuple[str, str]] = {}  # (table, column) -> (table, key column)
        for t in schema.tables:
            info = meta["tables"][t.name]
            for fk in info.get("fks", []):
                if len(fk["from"]) == 1:
                    self.links[(t.name, fk["from"][0])] = (fk["table"].removeprefix("_base_"), fk["to"][0])
            for c in t.columns:
                m = _LINK.search(c.holds.clean)
                if m and (t.name, c.name) not in self.links and schema.table(m["table"]) is not None:
                    key = meta["tables"].get(m["table"], {}).get("key") or []
                    if len(key) == 1:
                        self.links[(t.name, c.name)] = (m["table"], key[0])

    def _row(self, t: Table) -> str:
        """A WHERE clause naming one row of `t` by its place."""
        info = self.meta["tables"][t.name]
        key = (info.get("key") or [info["shown"][0]])[0]
        offset = self.rng.randrange(4)
        return (f"{q(key)} = (SELECT {q(key)} FROM {self.app}.{q(t.name)} ORDER BY {q(key)} LIMIT 1 OFFSET "
                f"{offset})")

    def _value(self, t: Table, c: Column) -> str:
        link = self.links.get((t.name, c.name))
        if link is not None and self.rng.random() < 0.85:
            target, key = link
            return (f"(SELECT {q(key)} FROM {self.app}.{q(target)} ORDER BY {q(key)} LIMIT 1 OFFSET "
                    f"{self.rng.randrange(3)})")
        return self.rng.choice(value_pool(c) + (["999999"] if link else []))

    def write(self) -> str:
        t = self.rng.choice(self.tables)
        info = self.meta["tables"][t.name]
        shown = [c for c in t.columns if c.name in info["shown"]]
        if t.keys and any(not k.family for k in t.keys):  # a Keys table: a key's value
            k = self.rng.choice([k for k in t.keys if not k.family])
            numbers, words = _mined(k.value_form.clean)
            value = self.rng.choice([lit(w) for w in words] + [lit(n) for n in numbers] + ["''", "'x'", "NULL",
                                                                                             lit(k.default or "")])
            return f"UPDATE {self.app}.{q(t.name)} SET \"value\" = {value} WHERE \"key\" = {lit(k.key)}"
        users = [c for c in shown if c.by_user] or shown
        op = self.rng.choices([o for o, _ in OPS], [w for _, w in OPS])[0]
        if op == "INSERT":
            picked = [c for c in users if self.rng.random() < 0.6 or (t.name, c.name) in self.links]
            if self.rng.random() < 0.1:
                picked += [self.rng.choice(shown)]
            picked = _unique(picked) or [self.rng.choice(users)]
            return (f"INSERT INTO {self.app}.{q(t.name)} ({', '.join(q(c.name) for c in picked)}) VALUES "
                    f"({', '.join(self._value(t, c) for c in picked)})")
        if op == "UPDATE":
            picked = _unique([self.rng.choice(users if self.rng.random() < 0.9 else shown)
                              for _ in range(self.rng.choice((1, 1, 2)))])
            sets = ", ".join(f"{q(c.name)} = {self._value(t, c)}" for c in picked)
            return f"UPDATE {self.app}.{q(t.name)} SET {sets} WHERE {self._row(t)}"
        return f"DELETE FROM {self.app}.{q(t.name)} WHERE {self._row(t)}"

    def writes(self, n: int) -> list[str]:
        return [self.write() for _ in range(n)]


def _unique(columns: list[Column]) -> list[Column]:
    seen: set[str] = set()
    return [c for c in columns if not (c.name in seen or seen.add(c.name))]


def generate(schema: StateSchema, meta: dict[str, Any], n: int, seed: int = 0, tables: list[str] | None = None
             ) -> list[str]:
    """`n` random writes for the layer whose record is `meta` (to `tables` only, when given)."""
    return Writer(schema, meta, seed, tables).writes(n)
