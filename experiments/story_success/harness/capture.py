"""The end state of one run (../README.md §측정, what each run keeps): a content hash of every table of the app's
schemas, and the rows of every table whose hash differs from the start template's, so grading reads the run's end
without the run's database, which is dropped. Standard library and psycopg (casablanca's python3).

    hashes = table_hashes(cluster, db, base)                      the start template's, once per template
    summary = capture(cluster, db, base, template_hashes, out)    writes out/tables.json and out/rows/<table>.jsonl.gz
    write_extra(out, pool.extra_tables(instance, now))            out/extra.json: what the app keeps outside it

`base` is the app's schema, or several separated by commas as app.json's deploy.base names them (ListenBrainz keeps
tables in public, statistics, recommendation, playlist and api_compat). A table of the first schema is named by its
name and a table of another as <schema>__<table> (statistics__user), the state spec's name for it, as the shared steps
name them (exoapp/pg.py base_schemas, app_builder/runtime_tester.py base_tables), so the two conditions' end states
name a table alike; partitions are read through their parent. A table's hash is the md5 of its rows' text, sorted, so
it does not depend on the order PostgreSQL returns them in. Tables named in `skip` (a credential the pool rotates per
run, the app's session rows) are left out and listed.
"""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
from typing import Any

HASH_SQL = "SELECT md5(coalesce(string_agg(t::text, E'\\n' ORDER BY t::text), '')), count(*) FROM {rel} t"


def ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def schemas(base: str) -> list[str]:
    return [s.strip() for s in base.split(",") if s.strip()]


def base_tables(c: Any, base: str) -> list[tuple[str, str]]:
    """(name, relation) of every table of the schemas in `base`: the name the end state uses, and the qualified
    relation to read."""
    names = schemas(base)
    rows = c.execute(
        "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p') AND NOT c.relispartition "
        "ORDER BY array_position(%s::text[], n.nspname::text), c.relname", [names, names]).fetchall()
    return [(t if s == names[0] else f"{s}__{t}", f"{ident(s)}.{ident(t)}") for s, t in rows]


def table_hashes(cluster: Any, db: str, base: str, skip: tuple[str, ...] = ()) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    with cluster.connect(db) as c:
        for name, rel in base_tables(c, base):
            if name in skip:
                continue
            h, n = c.execute(HASH_SQL.format(rel=rel)).fetchone()
            out[name] = {"md5": h, "rows": n}
    return out


def capture(cluster: Any, db: str, base: str, start: dict[str, dict[str, Any]], out: Path,
            skip: tuple[str, ...] = ()) -> dict[str, Any]:
    out = Path(out)
    (out / "rows").mkdir(parents=True, exist_ok=True)
    end = table_hashes(cluster, db, base, skip)
    changed = sorted(t for t in end if start.get(t, {}).get("md5") != end[t]["md5"])
    missing = sorted(t for t in start if t not in end)
    with cluster.connect(db) as c:
        rels = dict(base_tables(c, base))
        for t in changed:
            path = out / "rows" / f"{t}.jsonl.gz"
            with gzip.open(path.with_suffix(".tmp"), "wt", encoding="utf-8") as f:
                cur = c.execute(f"SELECT row_to_json(t)::text AS r FROM {rels[t]} t ORDER BY 1")
                for (row,) in cur:
                    f.write(row + "\n")
            os.replace(path.with_suffix(".tmp"), path)
    summary = {"base": base, "tables": end, "changed": changed, "missing": missing, "skipped": list(skip)}
    tmp = out / "tables.json.tmp"
    tmp.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, out / "tables.json")
    return summary


def write_extra(out: Path, extra: dict[str, dict[str, Any]]) -> None:
    """What the app keeps outside its database, as tables of the port (pools.py extra_tables: each table's columns
    and key, the rows the instance's start put there and the rows there at the end), in out/extra.json beside
    tables.json. Grading builds each one in its scratch database (scripts/endstate.py) and compares it there."""
    if not extra:
        return
    tmp = Path(out) / "extra.json.tmp"
    tmp.write_text(json.dumps({"tables": extra}, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    os.replace(tmp, Path(out) / "extra.json")
