"""Step 1 (README §버그 묶음을 만드는 순서, 1단계): the places a bug can be put, a list per bug type, in an order a seed
fixes. A spot is a dict {"type", "id", "kind", "table", "text"}; its id is the name the coding agent must answer with
(README §채점과 판정: the rule's name, table.column, the documentation item, the library code's name). Code only, no
model."""
from __future__ import annotations

import re
from typing import Any

from . import common
from .version import Version, doc_items


def _kind(s: Any) -> str:
    return {"A": "access", "T": "trigger", "S": "constraint"}[s.kind]


def rule_spots(schema: Any, rules: Any) -> list[dict[str, Any]]:
    """Every state rule that has a translated entry: access, trigger and state constraint."""
    out = []
    for s in schema.statements():
        if rules.kind_of(s.id) is None:
            continue
        out.append({"id": s.id, "kind": _kind(s), "table": s.table, "text": s.text.clean})
    return out


def writes_rows(rules: Any, rid: str) -> bool:
    """Whether a trigger can leave a row behind: some part inserts or updates (a BEFORE part that sets NEW counts)."""
    t = rules.triggers.get(rid)
    if t is None:
        return False
    return any(re.search(r"\b(INSERT|UPDATE)\b|\bNEW\.\w+\s*:=", p.body, re.I) for p in t.parts)


def column_spots(schema: Any) -> list[dict[str, Any]]:
    out = []
    for t in schema.tables:
        if t.state != "stored":
            continue
        for c in t.columns:
            if c.key or c.name == "id":
                continue
            out.append({"id": f"{t.name}.{c.name}", "kind": "column", "table": t.name,
                        "text": c.holds.clean, "set_by": list(c.set_by)})
    return out


def code_spots(schema: Any, rules: Any, library: dict[str, str], *, link: bool) -> list[dict[str, Any]]:
    """The minimal code library's code. `link` picks the spots of the state-code link bug (the code that follows a
    table: side server or device); otherwise the library's code itself (SQL functions and server- or device-side code
    that has a body)."""
    out = []
    for i in schema.app_code:
        follows = i.side in ("server", "device")
        if link and not follows:
            continue
        if not link and follows and i.name not in library and not any(i.name in k for k in library):
            continue
        if not link and i.side == "sql" and i.name not in rules.functions:
            continue
        out.append({"id": i.name, "kind": i.side, "table": i.follows, "text": i.text.clean})
    return out


def doc_spots(version: Version) -> list[dict[str, Any]]:
    return [{"id": d["id"], "kind": "doc", "table": d["table"], "text": d["text"]} for d in doc_items(version.doc)]


def enumerate_spots(version: Version, schema: Any, rules: Any) -> dict[str, list[dict[str, Any]]]:
    """The spots of every type that has any, unordered. `schema` and `rules` are the version's, read by exoapp
    (schema.parse, pg.load_rules)."""
    rs = rule_spots(schema, rules)
    return {
        "state documentation": [dict(s, type="state documentation") for s in doc_spots(version)],
        "state schema": [dict(s, type="state schema") for s in column_spots(schema)],
        "rule sentence": [dict(s, type="rule sentence") for s in rs],
        "translated sql": [dict(s, type="translated sql") for s in rs],
        "stale row": [dict(s, type="stale row") for s in rs
                      if s["kind"] == "trigger" and writes_rows(rules, s["id"])],
        "state-code link": [dict(s, type="state-code link") for s in code_spots(schema, rules, version.library,
                                                                                link=True)],
        "code library": [dict(s, type="code library") for s in code_spots(schema, rules, version.library, link=False)],
    }


def order(spots: list[dict[str, Any]], app: str, bug_type: str, seed: int) -> list[dict[str, Any]]:
    """The spots in the order the seed fixes: sorted by id first so the draw does not depend on how they were listed."""
    ordered = sorted(spots, key=lambda s: s["id"])
    common.seeded(app, bug_type, seed, "spots").shuffle(ordered)
    return ordered


def alloc(available: dict[str, int]) -> dict[str, int]:
    """How many bugs of each type an app gets (README §실험 대상): the table's counts, but a type with fewer spots than its
    count (or none: no state-following code, no SQL function) gives the missing ones to the types that have 3, one each
    in the table's order, so the total stays and every type keeps 3-4. `available` has the spot counts of the types
    that have spots; agent planning and concurrency take their count from the requests, not spots."""
    want = dict(common.COUNTS)
    short = 0
    for t in common.SPOT_TYPES:
        have = available.get(t, 0)
        if have < want[t]:
            short += want[t] - have
            want[t] = have
    for t in common.TYPES:  # one more each, in the table's order, never past 4
        if short <= 0:
            break
        cap = available.get(t, 0) if t in common.SPOT_TYPES else 4
        if common.COUNTS[t] == 3 and want[t] == 3 and cap > 3:
            want[t] += 1
            short -= 1
    return want
