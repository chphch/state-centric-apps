"""Step 4's twin copies (../../runtime_tester.py) for Zotero 3.0.8 or 1.0.0: a few hand-written cases over common writes (a smoke
run), each as the app's calls (adapter.py: JavaScript run on the Zotero object through the bridge, and 3.0.8's connector routes)
and as the SQL statements an agent sends as the same user for the same change; or with --generated the cases ../../case_writer.py
wrote from every write family of the release's interfaces (api_operations.py).

    python3 -I twin_smoke.py 3.0.8|1.0.0 --app-only [--cases a,b] [--keep] [--twice]   the app's side alone
    python3 -I twin_smoke.py 3.0.8|1.0.0 [--keep] [--cases a,b] [--leave-up]          the twin run (a port first)
    python3 -I twin_smoke.py 3.0.8|1.0.0 --generated [--shared] [--triage-all]        the written cases

--app-only checks the environment before any port exists: it copies the baseline database (the release's pg_env.py snapshot: the blank
profile's rows), serves the copy (zotero_env.serve: a profile pushed from it, the app started over it with its clock stopped at
MOMENT), runs each case's calls through the adapter, and prints what each case changed in the database's tables after the adapter's
settle; a case fails when a table it names did not change or a call was refused. With --twice every case also runs a second time on a
new copy of the same template with the same clock, and the two runs' rows must be the same once the random keys are named by their
order of appearance (normalize). Zotero 3.0.8 draws an item's key at random (8 characters) and numbers rows from the table's
counter; 1.0.0 draws the row numbers at random too, so its --twice run differs in them (agent default: --twice is a check of 3.0.8,
and of 1.0.0 only up to those numbers, which the twin run's MATCH names by natural key). It calls no model and needs no deployment.

The twin run needs step 3's deployment (`deploy.py apps/zotero/<release>/app.json up`) and takes it down when it ends (--leave-up or
--keep leaves it up), as apps/wger/twin_smoke.py does. The port side's SQL of the hand-written cases names the app's own tables
(zotero.<table>), as a port keeps them, and leaves to the app what it fills (a row's key, its times); no port of Zotero has been made
yet, so that SQL, MATCH and PRESENCE have not run.

The app's clock and the port's stand still at the same moment, so the times the app stamps are compared as they are; what never
matches between the two sides is a random key: MATCH names, per table, the natural key its rows are matched by, and PRESENCE the
columns compared for being set rather than for being equal (agent defaults; a twin run shows whether they are enough).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[2]
for p in (str(HERE), str(HERE.parent.parent), str(SHARED)):
    if p not in sys.path:
        sys.path.insert(0, p)
import zotero_env  # noqa: E402
from adapter import ZoteroAPI  # noqa: E402

J = "zotero"  # the port's app prefix
MOMENT = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)  # the smoke's frozen clock
IGNORE: dict[str, set[str]] = {}
# Zotero 3.0.8 draws an item's, collection's and search's key at random (8 characters from A-Z and 2-9), so the app's rows and the
# port's part ways in every key; a table with a natural key is matched by it (the smoke's cases give each item, collection and
# tag its own name); the columns that hold a key are compared for being set.
MATCH: dict[str, list[str]] = {"collections": ["collectionName"], "tags": ["name"], "itemDataValues": ["value"]}
PRESENCE: dict[str, set[str]] = {
    "items": {"key", "itemID"}, "collections": {"key", "collectionID"}, "tags": {"tagID", "key"}, "savedSearches": {"key", "savedSearchID"},
    "itemNotes": {"itemID", "sourceItemID"}, "itemData": {"itemID", "valueID"}, "itemDataValues": {"valueID"},
    "collectionItems": {"collectionID", "itemID"}, "itemTags": {"itemID", "tagID"}, "creators": {"creatorID", "creatorDataID", "key"},
    "creatorData": {"creatorDataID"}, "itemCreators": {"itemID", "creatorID"}}
# Zotero 3.0.8 makes each transaction's time at least one second after the previous transaction's (db.js: `transactionDate`
# adds 1000 ms when the clock has not moved), so with the app's clock stopped, two calls of the API stamp 10:00:00 and 10:00:01,
# while the port's transactions all see the stopped clock. A stamp is compared for being set, not for its value (a request does not
# read a one-second difference between two writes).
for _t, _c in {"items": {"dateAdded", "dateModified", "clientDateModified"}, "creators": {"dateAdded", "dateModified", "clientDateModified"},
               "tags": {"dateAdded", "dateModified", "clientDateModified"}, "collections": {"dateAdded", "dateModified", "clientDateModified"},
               "savedSearches": {"dateAdded", "dateModified", "clientDateModified"}, "relations": {"clientDateModified"},
               "deletedItems": {"dateDeleted"}, "annotations": {"dateModified"}, "highlights": {"dateModified"}}.items():
    PRESENCE[_t] = PRESENCE.get(_t, set()) | _c
# The stamps in accessDate rows (itemDataValues.value is the text '2026-11-20 10:00:0N'): the same one-second rule moves the app's
# stamp (its second transaction) off the port's. The rows are left out of the comparison on both sides; the itemData row that
# points at one is still compared, for being there.
DROP: dict[str, dict[str, list[Any]]] = {"itemDataValues": {"value": [f"2026-11-20 10:00:0{n}" for n in range(8)]}}
# A difference the state spec makes deliberate (runtime_tester.Expected): the connector's saveSnapshot writes the page's HTML into the
# attachment's storage folder and stores its name in path; the spec leaves file bytes out of the state ("Out of scope", attachment
# files), and its file tasks only copy a file that is already on disk, so the port's path stays NULL.
EXPECTED: dict[str, list[dict[str, Any]]] = {"3.0.8": [
    {"table": "itemAttachments", "column": "path", "case": "connector.saveSnapshot",
     "answer": "3.0.8.md, Out of scope: attachment files (saving a snapshot writes the page into the storage folder; bytes are not state)"}]}
# Zotero 1.0.0 has no keys at all (its rows are told apart by their random ids) and names its columns differently
MATCH_100: dict[str, list[str]] = {"collections": ["collectionName"], "tags": ["tag"], "itemDataValues": ["value"]}
PRESENCE_100: dict[str, set[str]] = {
    "items": {"itemID"}, "collections": {"collectionID", "parentCollectionID"}, "tags": {"tagID"},
    "savedSearches": {"savedSearchID"}, "itemNotes": {"itemID", "sourceItemID"}, "itemData": {"itemID", "valueID"},
    "itemDataValues": {"valueID"}, "collectionItems": {"collectionID", "itemID"}, "itemTags": {"itemID", "tagID"},
    "creators": {"creatorID"}, "itemCreators": {"itemID", "creatorID"}, "itemAttachments": {"itemID", "sourceItemID"}}
HEX = re.compile(r"\b[A-Z2-9]{8}\b")  # a key


@dataclass
class Smoke:
    name: str
    api: list[tuple[str, dict[str, Any] | None]]
    sql: list[str]
    changes: set[str] = field(default_factory=set)  # tables the calls must change


def cases(tag: str) -> list[Smoke]:
    """The smoke cases for a release: 1.0.0's collections and notes are made with Zotero.Collections.add and Zotero.Notes.add (it
    has no Zotero.Collection constructor with a save, nor Item.setNote), 3.0.8's with the objects' own save."""
    book = "var i = new Zotero.Item('book'); i.setField('title', args.title); return {id: i.save()};"
    if tag == "1.0.0":
        collection = ("var c = Zotero.Collections.add('Smoke collection'); c.addItem(args); return {id: c.getID()};")
        note = "return {id: Zotero.Notes.add('Smoke note')};"
    else:
        collection = ("var c = new Zotero.Collection(); c.name = 'Smoke collection'; var id = c.save(); "
                      "Zotero.Collections.get(id).addItem(args); return {id: id};")
        note = "var n = new Zotero.Item('note'); n.setNote('Smoke note'); return {id: n.save()};"
    return [
        Smoke("item", [("POST /bridge/items", {"code": book, "args": {"title": "Smoke book"}})], [], {"items", "itemData"}),
        Smoke("item_tag", [("POST /bridge/items", {"code": book, "args": {"title": "Smoke tagged"}}),
                           ("POST /bridge/tags", {"code": "Zotero.Items.get(args).addTag('smoke tag', 0); return 1;", "args": "{{0.id}}"})],
              [], {"items", "tags", "itemTags"}),
        Smoke("collection", [("POST /bridge/items", {"code": book, "args": {"title": "Smoke filed"}}),
                             ("POST /bridge/collections", {"code": collection, "args": "{{0.id}}"})],
              [], {"collections", "collectionItems"}),
        Smoke("note", [("POST /bridge/notes", {"code": note})], [], {"items", "itemNotes"}),
        Smoke("erase", [("POST /bridge/items", {"code": book, "args": {"title": "Smoke doomed"}}),
                        ("POST /bridge/items", {"code": "Zotero.Items.get(args).erase(); return 1;", "args": "{{0.id}}"})],
              [], {"itemDataValues"}),
    ]


def resolve(value: Any, responses: list[Any]) -> Any:
    import runtime_tester as RT  # noqa: PLC0415 - the twin run's own reference resolver
    return RT.resolve_refs(value, responses)


@contextlib.contextmanager
def tunnel(r: zotero_env.Release):
    """One ssh master to casablanca forwarding the release's PostgreSQL port to the same local port; closed
    on exit. On casablanca itself there is nothing to forward."""
    if zotero_env.ON_HOST:
        yield
        return
    sock = Path(tempfile.gettempdir()) / f"{r.key}-{uuid.uuid4().hex[:8]}.sock"
    fwd = [x for port in (r.db_port,) for x in ("-L", f"{port}:127.0.0.1:{port}")]
    base = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30"]
    subprocess.run([*base, "-o", "ExitOnForwardFailure=yes", "-M", "-S", str(sock), "-fN", *fwd, zotero_env.HOST],
                   check=True)
    try:
        yield
    finally:
        subprocess.run([*base, "-S", str(sock), "-O", "exit", zotero_env.HOST], capture_output=True, check=False)
        sock.unlink(missing_ok=True)


def admin(r: zotero_env.Release, db: str = "postgres") -> str:
    password = zotero_env.ssh(f"cat {r.secrets}/pg_password").strip()
    return f"host=127.0.0.1 port={r.db_port} user=postgres password={password} dbname={db}"


def table_rows(conn: Any) -> dict[str, dict[str, Any]]:
    """Every table of the mirror: its rows by primary key (a row's JSON when a table has none)."""
    tables = [t for (t,) in conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename").fetchall()]
    out = {}
    for t in tables:
        keys = [k for (k,) in conn.execute(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
            "WHERE i.indrelid = %s::regclass AND i.indisprimary ORDER BY a.attnum", [f'public."{t}"']).fetchall()]
        rows = conn.execute(f'SELECT row_to_json(r_t_)::text FROM public."{t}" r_t_').fetchall()
        table = {}
        for (text,) in rows:
            row = json.loads(text)
            table[json.dumps([row[k] for k in keys]) if keys else text] = row
        out[t] = table
    return out


def changed(before: dict, after: dict) -> dict[str, dict[str, int]]:
    out = {}
    for t in sorted(set(before) | set(after)):
        b, a = before.get(t, {}), after.get(t, {})
        added = len(set(a) - set(b))
        removed = len(set(b) - set(a))
        updated = sum(1 for k in set(a) & set(b) if a[k] != b[k])
        if added or removed or updated:
            out[t] = {"added": added, "removed": removed, "updated": updated}
    return out


def normalize(rows: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    """The rows with every random key (8 characters) named by its order of appearance: the rows of a table are
    sorted by their text with the ids masked, and an id is named the first time it is met in that order, so two runs
    that differ only in the ids they drew give the same text."""
    masked = {t: sorted((json.dumps(r, sort_keys=True) for r in table.values()),
                        key=lambda text: HEX.sub("#" * 32, text)) for t, table in rows.items()}
    names: dict[str, str] = {}
    for t in sorted(masked):
        for text in masked[t]:
            for h in HEX.findall(text):
                names.setdefault(h, f"id{len(names) + 1}")
    return {t: [HEX.sub(lambda m: names[m.group(0)], text) for text in texts] for t, texts in masked.items()}


def app_only(r: zotero_env.Release, chosen: list[Smoke], keep: bool, twice: bool) -> int:
    import psycopg  # noqa: PLC0415 - on casablanca's python3
    template, db, db2 = f"{r.key}_smoke_tpl", f"{r.key}_smoke", f"{r.key}_smoke2"
    drop = lambda name: zotero_env.ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",  # noqa: E731
                                        f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"])
    drop(template)
    zotero_env.snapshot(r, template)
    failed = 0
    api = ZoteroAPI(r.tag)

    def run_cases(target: str) -> dict[str, Any]:
        """Every case on a fresh copy of the template (the app started over it again), by case: the tables it changed,
        its answers, the refusals and the normalized rows after it."""
        results = {}

        def fresh() -> None:
            with psycopg.connect(admin(r), autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {target} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {target} TEMPLATE {template}")

        fresh()
        api.start(target, MOMENT)
        for k, case in enumerate(chosen):
            if k:  # as run_twin does between isolated cases: the database made again, then the app started over it
                fresh()
                api.reset()
            with psycopg.connect(admin(r, target), autocommit=True) as c:
                before, responses, refused = table_rows(c), [], []
            for op, arguments in case.api:
                op, arguments = resolve(op, responses), resolve(arguments, responses)
                try:
                    responses.append(api.call(op, arguments))
                except RuntimeError as e:
                    responses.append(None)
                    refused.append(str(e)[:300])
            api.settle()
            with psycopg.connect(admin(r, target), autocommit=True) as c:
                after = table_rows(c)
            results[case.name] = {"diff": changed(before, after), "answers": [str(x)[:160] for x in responses],
                                  "refused": refused, "rows": normalize(after)}
        return results

    try:
        with tunnel(r):
            first = run_cases(db)
            second = run_cases(db2) if twice else {}
            for case in chosen:
                got = first[case.name]
                missing = sorted(case.changes - set(got["diff"]))
                ok = not got["refused"] and not missing
                deterministic = None if not twice else got["rows"] == second[case.name]["rows"]
                failed += (not ok) or deterministic is False
                print(json.dumps({"case": case.name, "ok": ok, "deterministic": deterministic, "changed": got["diff"],
                                  "missing": missing, "refused": got["refused"], "answers": got["answers"]},
                                 default=str), flush=True)
    finally:
        api.stop()
        if not keep:
            drop(db)
            drop(db2)
        drop(template)
    print(f"{len(chosen) - failed} of {len(chosen)} smoke cases changed what they should, with no refusal"
          + (" and the same rows in a second run" if twice else ""))
    return 1 if failed else 0


def twin(r: zotero_env.Release, chosen: list[Smoke], args: argparse.Namespace) -> int:
    """The twin run, as apps/wger/twin_smoke.py makes it (step 3's deployment, runtime_tester.run_twin)."""
    import runs  # noqa: PLC0415
    import runtime_tester as RT  # noqa: PLC0415
    from exoapp import pg  # noqa: PLC0415
    from exoapp import schema as S  # noqa: PLC0415
    from exoapp.agent_interface import DeviceAnswer  # noqa: PLC0415
    from port import Config  # noqa: PLC0415
    cfg = Config.load(HERE / r.tag / "app.json")
    user = str(r.app_json["deploy"]["users"][0])
    with cfg.open_run("step4", "twin" if args.generated else "twin-smoke") as run:
        three = runs.latest(cfg.name, cfg.version, "step3")
        if three is None or not (three / "schema.md").exists() or not (three / "rules.compiled.json").exists():
            raise SystemExit(f"step 3 has deployed nothing to test: run `deploy.py apps/zotero/{r.tag}/app.json up` first")
        schema = S.load(three / "schema.md")
        rules = pg.load_rules(three / "rules.compiled.json")
        if args.generated:
            import case_writer  # noqa: PLC0415
            written = case_writer.load_cases(cfg.file(".cases.jsonl"), user)
        else:
            written = [RT.Case(c.name, user, c.api, c.sql) for c in chosen]
        expected_file = cfg.file(".twin_expected.json")
        expected = RT.load_expected(expected_file) if expected_file.exists() else []
        expected += RT.load_expected(EXPECTED.get(r.tag, []))
        agent = None
        if any(getattr(c, "request", None) for c in written):
            import test_agent  # noqa: PLC0415
            agent = test_agent.TestAgent(cfg.title, three / "schema.md", three / "rules.compiled.json",
                                         (three / "agent_description.md").read_text(encoding="utf-8"),
                                         device_wait=10, log_dir=run.file("agent"))
            run.file("agent").mkdir(exist_ok=True)
        password = zotero_env.ssh(f"cat {r.secrets}/pg_password").strip()
        cluster = RT.Cluster(admin(r), user_password=RT.users_password(password))
        template = f"{r.key}_twin_tpl"
        drop = ["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",
                f"DROP DATABASE IF EXISTS {template} WITH (FORCE)"]
        zotero_env.ssh(drop)
        zotero_env.snapshot(r, template)
        try:
            with tunnel(r):
                report = RT.run_twin(written, ZoteroAPI(r.tag, twin=True), cluster=cluster, template=template, schema=schema,
                                     rules=rules, base="public", owner=zotero_env.OWNER, ignore=IGNORE, now=MOMENT,
                                     expected=expected, device=lambda changes: DeviceAnswer(True, None),
                                     device_wait=10, keep=args.keep, prefix=f"{r.key}smoke",
                                     match=MATCH if r.tag == "3.0.8" else MATCH_100,
                                     presence=PRESENCE if r.tag == "3.0.8" else PRESENCE_100, drop=DROP if r.tag == "3.0.8" else None, isolated=args.generated and not args.shared, agent=agent)
                summary = report.summary()
                run.file("report.json").write_text(json.dumps(summary, indent=1, default=str) + "\n",
                                                   encoding="utf-8")
                print(json.dumps(summary, indent=1, default=str)[:60000])
                firsts = [c["case"] for c in report.cases if c["new"] or c["taken_differently"]]
                if firsts:
                    print("first differing case:", firsts[0], f"({len(firsts)} cases where a difference first appears)")
                    if args.triage or args.triage_all:
                        compiled = json.loads(cfg.file(".compiled.json").read_text())
                        verdicts = {}
                        for name in firsts if args.triage_all else firsts[:1]:
                            verdicts[name] = RT.triage(report, name, cluster=cluster, template=template, schema=schema,
                                                       rules=rules, base="public", owner=zotero_env.OWNER, now=MOMENT,
                                                       device=lambda changes: DeviceAnswer(True, None),
                                                       device_wait=10, compiled=compiled)
                            print("triage", name, json.dumps(verdicts[name], default=str)[:1500], flush=True)
                        run.file("triage.json").write_text(json.dumps(verdicts, indent=1, default=str) + "\n",
                                                           encoding="utf-8")
        finally:
            zotero_env.ssh(drop)
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("release", choices=sorted(zotero_env.RELEASES))
    ap.add_argument("--app-only", action="store_true", help="the app's side alone, on a copy (no port needed)")
    ap.add_argument("--twice", action="store_true", help="with --app-only: each case again on a new copy, same rows")
    ap.add_argument("--cases", help="comma-separated case names")
    ap.add_argument("--keep", action="store_true", help="leave the copies (and the deployment) for a look")
    ap.add_argument("--generated", action="store_true", help="the cases case_writer.py wrote")
    ap.add_argument("--shared", action="store_true", help="with --generated: one pair of copies for every case")
    ap.add_argument("--leave-up", action="store_true", help="leave step 3's deployment up at the end")
    ap.add_argument("--triage", action="store_true", help="run triage (4e) on the first differing case")
    ap.add_argument("--triage-all", action="store_true", help="triage every case at which a difference first appears")
    args = ap.parse_args(argv)
    r = zotero_env.release(args.release)
    chosen = [c for c in cases(args.release) if not args.cases or c.name in args.cases.split(",")]
    if args.app_only:
        return app_only(r, chosen, args.keep, args.twice)
    try:
        return twin(r, chosen, args)
    finally:
        if not (args.leave_up or args.keep) and zotero_env.ON_HOST:
            import deploy  # noqa: PLC0415
            deploy.down(deploy.App(HERE / r.tag / "app.json"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
