"""Condition 4's app (../README.md §조건 4): a copy of condition 2's start database in which the server no longer keeps
the State rules that step 2 translated, so the agent must keep them itself from the state documentation. Run on
casablanca, where the conditions' databases are. psycopg (casablanca's python3).

    python3 -I scripts/condition4.py make   --app APP --lock-dir DIR   ss_<app>_c4_start and <app>/c4/frozen/
    python3 -I scripts/condition4.py verify --app APP                  what the c4 start keeps and has turned off

What `make` turns off (drops or opens) in the copy, on the base tables of condition 2's port (exoapp/pg.py, which names them):
  - the Access rules' write check: the trigger a0_access, and the check inside each **Delete** trigger
    (exoapp_sys.delete_<table>, whose soft delete stays);
  - every Trigger: the statement-time triggers t_<rule>_<i> and the commit-time ones u_<rule>_<i>_<j>;
  - the State constraints at COMMIT: c0_capture and c9_check (which also runs the commit-time triggers' units);
  - the column and table privileges that keep a user's write to what some write sentence allows (pg._view): every
    column the user sees may be inserted and updated, and every table's rows deleted, through its view.
What it keeps: Visibility (row-level security, the agent's views without the hidden columns), the Owner trigger,
the queue trigger the server-side code waits on, the runtime trigger (none of the three apps has a runtime table),
the clock, defaults, foreign keys, the original app's own triggers, the SQL functions, and the violation views
(exoapp_sys.v_<rule>) that the grader reads (condition4_grade.py).

The copy is made under the lock condition 2's runs copy their start with (common.copy_lock of the running tag's
<app>/c2 folder, --lock-dir): PostgreSQL refuses to copy a template another session is on.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SS = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SS / "harness"))
import env  # noqa: E402
import pgapp  # noqa: E402
from pgapp import pg  # noqa: E402

PROMPT = SS / "prompts" / "state_c4.txt"
CHECKS = ("a0_access", "c0_capture", "c9_check")  # the access check, the capture and the check of the constraints
TRIGGER = r"^[tu]_"  # the translated Triggers: t_<rule>_<i> per statement, u_<rule>_<i>_<j> at COMMIT
OFF_FLAG, ON_FLAG = "exoapp_ok boolean := false", "exoapp_ok boolean := true"


def start_name(app: str) -> str:
    return f"ss_{app}_c4_start"


def c2_manifest(app: str) -> dict:
    return json.loads((env.app_out(app) / "c2" / "frozen" / "manifest.json").read_text(encoding="utf-8"))


def turned_off(c, schemas: list[str] | None) -> list[tuple[str, str, str, str]]:
    """The triggers that `make` drops, on the tables of `schemas` (every schema when None, which takes in the chunks a
    TimescaleDB hypertable copies its triggers to): (schema, table, trigger, its function's schema). Refuses a
    Trigger-named one whose function is not the port's (an original app's trigger named t_...)."""
    rows = c.execute(
        "SELECT n.nspname, r.relname, t.tgname, pn.nspname FROM pg_trigger t JOIN pg_class r ON r.oid = t.tgrelid "
        "JOIN pg_namespace n ON n.oid = r.relnamespace JOIN pg_proc p ON p.oid = t.tgfoid "
        "JOIN pg_namespace pn ON pn.oid = p.pronamespace WHERE NOT t.tgisinternal "
        "AND (%s::text[] IS NULL OR n.nspname = ANY(%s::text[])) "
        "AND (t.tgname = ANY(%s) OR t.tgname ~ %s) ORDER BY 1, 2, 3",
        [schemas, schemas, list(CHECKS), TRIGGER]).fetchall()
    foreign = [r for r in rows if r[3] != "exoapp_sys"]
    if foreign:
        raise SystemExit(f"triggers named like the port's whose function is not in exoapp_sys: {foreign}")
    return [tuple(r) for r in rows]


def relax(c, cond: pgapp.Cond) -> dict:
    """Turn off what condition 4 leaves to the agent (module docstring), on connection `c` to the copy."""
    schemas = pg.base_schemas(cond.base)
    group = pg.ident(cond.prefix + "_user")
    out: dict = {"triggers": [], "deletes": [], "grants": []}
    for schema, table, name, _ in turned_off(c, schemas):
        # dropped, not disabled: PostgreSQL refuses ALTER TABLE ... DISABLE TRIGGER on a TimescaleDB hypertable
        # (ListenBrainz's listens), and the start is a copy made for this condition alone
        c.execute(f"DROP TRIGGER {pg.ident(name)} ON {pg.ident(schema)}.{pg.ident(table)}")
        out["triggers"].append(f"{schema}.{table}.{name}")
    for t in cond.schema.tables:
        if t.delete:
            fn = "delete_" + t.name
            row = c.execute("SELECT pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON "
                            "n.oid = p.pronamespace WHERE n.nspname = 'exoapp_sys' AND p.proname = %s", [fn]).fetchone()
            if row is None:
                raise SystemExit(f"{t.name} declares **Delete** but the copy has no exoapp_sys.{fn}")
            if row[0].count(OFF_FLAG) != 1:
                raise SystemExit(f"exoapp_sys.{fn}: its access check is not the one `{OFF_FLAG}` exoapp/pg.py writes")
            c.execute(row[0].replace(OFF_FLAG, ON_FLAG))
            out["deletes"].append(fn)
        q, view = pg.base_rel(cond.base, t.name), f"{pg.ident(cond.prefix)}.{pg.ident(t.name)}"
        hidden = set(pg.hidden_columns(t, cond.rules))
        shown = ", ".join(pg.ident(col.name) for col in t.columns if col.name not in hidden)
        for sql in (f"GRANT INSERT ({shown}), UPDATE ({shown}) ON {q} TO {group}", f"GRANT DELETE ON {q} TO {group}",
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON {view} TO {group}"):
            c.execute(sql)
            out["grants"].append(sql)
    return out


def verify(cond: pgapp.Cond, db: str) -> dict:
    """What the copy keeps and has turned off: no trigger `make` turns off is enabled, every Delete function has its
    check open, and the kept triggers and the violation views are there."""
    schemas = pg.base_schemas(cond.base)
    with cond.cluster.connect(db) as c:
        left = turned_off(c, None)
        kept = c.execute(
            "SELECT t.tgname, count(*) FROM pg_trigger t JOIN pg_class r ON r.oid = t.tgrelid JOIN pg_namespace n ON "
            "n.oid = r.relnamespace WHERE NOT t.tgisinternal AND n.nspname = ANY(%s) AND t.tgenabled <> 'D' "
            "GROUP BY 1 ORDER BY 1", [schemas]).fetchall()
        closed = [r[0] for r in c.execute(
            "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = "
            "'exoapp_sys' AND p.proname LIKE 'delete\\_%%' AND p.prosrc LIKE %s", [f"%{OFF_FLAG}%"]).fetchall()]
        views = c.execute("SELECT count(*) FROM exoapp_sys.constraints").fetchone()[0]
        policies = c.execute("SELECT count(*) FROM pg_policy pl JOIN pg_class r ON r.oid = pl.polrelid JOIN "
                             "pg_namespace n ON n.oid = r.relnamespace WHERE n.nspname = ANY(%s)", [schemas]).fetchone()[0]
    report = {"still_on": [f"{s}.{t}.{n}" for s, t, n, _ in left], "delete_checks_on": closed,
              "kept_triggers": {n: k for n, k in kept}, "constraint_views": views, "policies": policies}
    report["ok"] = not left and not closed and policies > 0
    return report


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def make(app: str, lock_dir: Path) -> dict:
    import common  # noqa: PLC0415 - ../harness
    cond = pgapp.Cond(app, "c2")
    two = c2_manifest(app)
    db = start_name(app)
    with common.copy_lock(lock_dir):
        cond.copy(two["start"], db, [cond.person])
    with cond.cluster.connect(db) as c:
        with c.transaction():
            done = relax(c, cond)
    report = verify(cond, db)
    if not report["ok"]:
        raise SystemExit(f"{db}: not relaxed as condition 4 wants: {json.dumps(report)}")
    m = {k: v for k, v in two.items() if not k.startswith("_")}
    m.update({"condition": "c4", "start": db, "from": {"condition": "c2", "start": two["start"]},
              "prompt": str(PROMPT.relative_to(SS)), "prompt_sha256": sha256_file(PROMPT),
              "relax_sha256": sha256_file(Path(__file__)),
              "relaxed": {k: len(v) for k, v in done.items()}})
    folder = env.app_out(app) / "c4" / "frozen"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "relaxed.json").write_text(json.dumps({"done": done, "verify": report}, indent=1) + "\n")
    app_columns = (env.app_out(app) / "c2" / "frozen" / "app_columns.json").read_text(encoding="utf-8")
    for name, text in (("app_columns.json", app_columns), ("manifest.json", json.dumps(m, indent=1) + "\n")):
        tmp = folder / f"{name}.tmp"
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(folder / name)
    return {"start": db, "relaxed": m["relaxed"], "verify": report}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make")
    mk.add_argument("--app", required=True, choices=env.APPS)
    mk.add_argument("--lock-dir", required=True, type=Path,
                    help="the running tag's <app>/c2 folder, whose copy lock condition 2's runs take")
    vf = sub.add_parser("verify")
    vf.add_argument("--app", required=True, choices=env.APPS)
    a = ap.parse_args()
    if a.cmd == "make":
        print(json.dumps(make(a.app, a.lock_dir), indent=1))
    else:
        print(json.dumps(verify(pgapp.Cond(a.app, "c2"), start_name(a.app)), indent=1))


if __name__ == "__main__":
    main()
