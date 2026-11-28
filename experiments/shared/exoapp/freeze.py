"""Step 6, freezing (README.md, "LLM 단계"): an entry of the compiled artifact is frozen only when

- it has SQL: picked because its tries behave alike (testing.py), or chosen by the developer (compiling.choose);
- the artifact with every entry's SQL builds;
- every example of its rule or change that the developer checked "ok" passes on that artifact, and a rule or a
  change has at least one such example (the guide: the SQL ExoApp makes passes every checked example before it is
  frozen);
- no refuting basis judgment of its current text is open (basis.py);
- its own text has no [unverified] mark left (the build refuses a schema with any mark left anyway).

Anything else is a blocker, listed by entry. The build (layer.py) takes only frozen entries.
"""
from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import basis as basis_mod, examples as ex, layer, testing
from .schema import StateSchema


def _marks(schema: StateSchema) -> dict[str, list[str]]:
    """The [unverified] marks left in each item's own text, by item id."""
    out: dict[str, list[str]] = {}
    for t in schema.tables:
        texts = [(f"{t.name}.{c.name}", c.holds) for c in t.columns] + [(s.id, s.text) for s in (*t.changes, *t.rules)]
        texts += [(f"{t.name}.access", t.access)] if t.access else []
        texts += [(f"{t.name}.key.{k.ident}", x) for k in t.keys for x in (k.value_form, k.does)]
        for item_id, text in texts:
            if text.unverified:
                out.setdefault(item_id, []).extend(text.unverified)
    return out


def freeze(schema: StateSchema, art: dict[str, Any], examples: list[dict[str, Any]],
           judgments: list[dict[str, Any]], *, zone: str, source_db: Path | str | None = None, seed: int = 7,
           work: Path | None = None) -> dict[str, Any]:
    """Freeze every entry that has no blocker (in `art`) and unfreeze the rest. Returns {"frozen": [...],
    "blocked": {entry: [why, ...]}}."""
    blocked: dict[str, list[str]] = {}

    def block(e: dict[str, Any], why: str) -> None:
        blocked.setdefault(f"{e['kind']} {e['id']}", []).append(why)

    for e in art["entries"]:
        if e.get("sql") is None and e.get("required"):
            block(e, "no SQL picked or chosen (its tries diverge, or none keeps the conventions)")
    checked = [e for e in ex.current(schema, examples) if e.get("check") == "ok"]
    statements = {s.id for s in schema.statements()}
    for e in art["entries"]:
        if e["kind"] in ("check", "effect") and e["id"] in statements and not any(x["item"] == e["id"] for x in checked):
            block(e, "no example of its sentence is checked ok")
    marked = _marks(schema)
    for e in art["entries"]:
        if marked.get(e["id"]):
            block(e, f"its text still has [unverified: {marked[e['id']][0]}]")
    for item_id, reasons in basis_mod.open_refutations(schema, judgments).items():
        for e in art["entries"]:
            if e["id"] == item_id:
                block(e, f"an open refuting basis judgment: {reasons[-1]}")
    # the checked examples run with every entry's SQL, an unsettled entry's first valid try standing in (it stays
    # blocked itself); freezing again after a choice runs them all again
    candidate, _ = testing.baseline(art)
    with tempfile.TemporaryDirectory(prefix="exoapp_freeze_", dir=work) as tmp:
        template = Path(tmp) / "empty.db"
        try:
            ex.empty_layer(schema, candidate, template, zone=zone,
                           source_db=Path(source_db) if source_db is not None else None)
        except layer.BuildError as err:
            for e in art["entries"]:
                block(e, "the artifact does not build: " + "; ".join(err.problems[:3]))
        else:
            for x in checked:
                r = ex.run(template, x, Path(tmp), seed)
                if not r["passed"]:
                    for e in art["entries"]:
                        if e["id"] == x["item"] and e["kind"] in ("check", "effect"):
                            block(e, f"the checked example {x['id']} fails: "
                                     f"{r['set_up'] or '; '.join(r['problems'])}")
    at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017 - Python 3.10 on casablanca
    frozen = []
    for e in art["entries"]:
        key = f"{e['kind']} {e['id']}"
        if key in blocked or (e.get("sql") is None and not e.get("required")):
            e["frozen"] = False
            continue
        e["frozen"] = True
        e["frozen_with"] = {"at": at, "examples": sorted(x["id"] for x in checked if x["item"] == e["id"]),
                            "source_sha256": e["source_sha256"]}
        frozen.append(key)
    return {"frozen": frozen, "blocked": blocked}
