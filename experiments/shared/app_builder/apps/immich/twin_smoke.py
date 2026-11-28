"""Step 4's twin copies (../../runtime_tester.py) for Immich v1.105.1 or v1.6.0_10-dev: a few hand-written cases over
common writes (a smoke run), each as the API calls (adapter.py) and as the SQL statements an agent sends as the same
user for the same change; or with --generated the cases ../../case_writer.py wrote from every write of the release's
API.

    python3 -I twin_smoke.py 1.105.1|1.6.0_10-dev --app-only [--cases a,b] [--keep]     the API side alone
    python3 -I twin_smoke.py 1.105.1|1.6.0_10-dev [--keep] [--cases a,b] [--leave-up]   the twin run (a port first)
    python3 -I twin_smoke.py 1.105.1|1.6.0_10-dev --generated [--shared] [--triage|--triage-all]   the written cases

--app-only checks the environment before any port exists: it copies the served database (the release's pg_env.py
snapshot), serves the copy with the app's and the database's clocks stopped at MOMENT (immich_env.serve), runs each
case's API calls through the adapter on a copy of its own (made again from the template, then the adapter's reset, as
an isolated twin run does), and prints what each case changed, table by table, once its calls are done and the
adapter's settle() has waited for the background jobs they queued (v1.6.0_10-dev reads an upload's EXIF in a job inside
the server after the call has answered), and again SETTLE seconds later. A case fails when a table it names did not
change, a call was refused, or a row changed after settle(): a twin run reads the rows right after it. It also prints the times the app and the database stamped, which must be MOMENT for every row the case made.
It calls no model and needs no deployment.

The twin run needs step 3's deployment (`deploy.py apps/immich/<release>/app.json up`, which also starts the release's
pg_env.py) and takes it down when it ends (--leave-up or --keep leaves it up), as apps/fireflyiii/twin_smoke.py does:
it is a run of step 4 (../../runs.py) that tests the state spec and the translated rules in step 3's latest run, takes
the template with `pg_env.py snapshot`, and keeps the report as report.json in the run's folder. The port side's SQL
of the hand-written cases names the app's own tables (immich.<table>), as a port keeps them, and leaves to the app what
it fills (the owner of a row, the creation time). When the release's app.json names server-side bodies (its
deploy.bodies, v1.6.0_10-dev's EXIF, tagging and file jobs), they are bound, so the port's queue rows run after each case
(runtime_tester.drain_queues) as the app's jobs have run before settle() returns. --triage runs step 4e on the first
case where a difference appears (--triage-all on every such case) and keeps the verdicts as triage.json.

The app's clock, the database's and the port's stand still at the same moment, so the columns the app stamps (a row's
createdAt and updatedAt, an asset's deletedAt) are compared as they are; IGNORE leaves out only what never matches
between two copies (v1.105.1's password and API-key hashes). The port's copies run in the state spec's time zone (its
**Time zone** line), so a port of Immich states UTC, the zone the app runs in (immich_env.TIME_ZONE).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[2]
for p in (str(HERE), str(HERE.parent.parent), str(SHARED)):
    if p not in sys.path:
        sys.path.insert(0, p)
import immich_env  # noqa: E402
from adapter import ImmichAPI  # noqa: E402

I = "immich"  # the port's app prefix
MOMENT = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)  # the smoke's frozen clock
STAMP = "2026-11-20T10:00:00.000Z"  # a client's file times in the cases, the same moment
SETTLE = 5  # seconds to wait before looking again for what the app's jobs wrote after a case's calls
# Per release, the columns the twin run leaves out: v1.105.1's users.password (a bcrypt hash with a random salt) and
# api_keys.key (the hash of a random secret) never match between two copies, and the port leaves passwords and a key's
# secret out of its scope (the developer's answers 4 and 5).
IGNORE: dict[str, dict[str, set[str]]] = {"1.105.1": {"users": {"password"}, "api_keys": {"key"}}, "1.6.0_10-dev": {}}
# Per release, the twin run's natural keys (runtime_tester.run_twin's match) and the columns it compares for being set
# (its presence). v1.6.0_10-dev's database draws an asset's and a user's id at random (uuid_generate_v4), so the two
# sides' ids part ways: an asset is matched by the key the app keeps it by (UQ_b599ab0bd9574958acb0b30a90e on
# deviceAssetId, userId and deviceId), a user by the email, and an exif or smart_info row's assetId, the asset's random
# id, is compared for being set. An exif row is matched by imageName, the stored file's name, not by its serial id: the
# app's EXIF job runs while a case's later calls go on, so an upload and a delete in one case can let the job add a row
# that the delete then removes, using up an id the port, whose job runs after the case's statements, never draws (the
# smoke run's one pair of copies, 2026-11-27: the next upload's row was id 2 in the app and 1 in the port). A
# smart_info row keeps its serial id: no ML service answers in this deployment, so no case makes one.
MATCH: dict[str, dict[str, list[str]]] = {
    "1.105.1": {},
    "1.6.0_10-dev": {"assets": ["deviceAssetId", "userId", "deviceId"], "users": ["email"], "exif": ["imageName"]}}
# v1.105.1's shared link key is 50 random bytes each side draws (cryptoRepository.randomBytes; shared_links.T1), so
# it is compared for being set (step 4, 2026-11-27: every shared-link case differed in it alone).
PRESENCE: dict[str, dict[str, set[str]]] = {
    "1.105.1": {"shared_links": {"key"}},
    "1.6.0_10-dev": {"exif": {"assetId"}, "smart_info": {"assetId"}}}


@dataclass
class Smoke:
    name: str
    api: list[tuple[str, dict[str, Any] | None]]
    sql: list[str]
    changes: set[str] = field(default_factory=set)  # tables the API calls must change
    undone: bool = False  # the case's calls undo each other (make a row, then delete it): no table may differ


EXIF = {"make": "SmokeCam", "model": "S1", "taken": "2026:11:19 09:30:00"}  # what a phone's photo carries


def upload_1105(label: str) -> tuple[str, dict[str, Any]]:
    return ("POST /api/asset/upload", {"assetData": {"$jpeg": label, "exif": EXIF}, "deviceAssetId": label,
                                       "deviceId": "smoke-device", "fileCreatedAt": STAMP, "fileModifiedAt": STAMP,
                                       "isFavorite": False})


def cases_1105() -> list[Smoke]:
    return [
        Smoke("album", [("POST /api/album", {"albumName": "Smoke trip", "description": "From the smoke"})],
              [f"INSERT INTO {I}.albums (\"albumName\", description) VALUES ('Smoke trip', 'From the smoke')"],
              {"albums"}),
        Smoke("upload_into_album", [upload_1105("smoke-1"),
                                    ("POST /api/album", {"albumName": "With a photo", "assetIds": ["{{0.id}}"]})],
              ["-- an upload carries a file's bytes, which no SQL statement can: the port's way is its state spec's"],
              {"assets", "albums", "albums_assets_assets"}),
        Smoke("favorite", [upload_1105("smoke-2"), ("PUT /api/asset/{{0.id}}", {"isFavorite": True})],
              [f"UPDATE {I}.assets SET \"isFavorite\" = true WHERE \"deviceAssetId\" = 'smoke-2'"],
              {"assets"}),
        Smoke("trash", [upload_1105("smoke-3"), ("DELETE /api/asset", {"ids": ["{{0.id}}"]})],
              [f"DELETE FROM {I}.assets WHERE \"deviceAssetId\" = 'smoke-3'"],
              {"assets"}),
        Smoke("tag", [("POST /api/tag", {"name": "Beach", "type": "CUSTOM"})],
              [f"INSERT INTO {I}.tags (name, type) VALUES ('Beach', 'CUSTOM')"], {"tags"}),
    ]


def upload_160(label: str) -> tuple[str, dict[str, Any]]:
    return ("POST /asset/upload", {"assetData": {"$jpeg": label, "exif": EXIF}, "deviceAssetId": label,
                                   "deviceId": "smoke-device",
                                   "assetType": "IMAGE", "createdAt": STAMP, "modifiedAt": STAMP,
                                   "isFavorite": False, "fileExtension": ".jpg"})


def insert_160(label: str) -> str:
    """The asset row an upload of upload_160(label) stores, as the port's agent writes it, with the paths in the app's
    shape. A file's bytes reach the server's disk outside statements (step 1's answer 6), and the two sides of a twin
    run share the release's upload volume, so the port's extract_exif reads the file the app's side of the case
    stored (1.6.0_10-dev/server/_release.py)."""
    path = f"upload/{immich_env.PERSON_ID}/original/smoke-device/{label}.jpg"
    return (f"INSERT INTO {I}.assets (\"deviceAssetId\", \"deviceId\", type, \"originalPath\", \"createdAt\", "
            f"\"modifiedAt\", \"isFavorite\", \"mimeType\") VALUES ('{label}', 'smoke-device', 'IMAGE', '{path}', "
            f"'{STAMP}', '{STAMP}', false, 'image/jpeg')")


def cases_160() -> list[Smoke]:
    return [
        Smoke("device", [("POST /device-info", {"deviceId": "smoke-device", "deviceType": "ANDROID",
                                                "isAutoBackup": True})],
              [f"INSERT INTO {I}.device_info (\"deviceId\", \"deviceType\", \"isAutoBackup\") "
               f"VALUES ('smoke-device', 'ANDROID', true)"], {"device_info"}),
        Smoke("device_update", [("POST /device-info", {"deviceId": "smoke-phone", "deviceType": "IOS"}),
                                ("PATCH /device-info", {"deviceId": "smoke-phone", "deviceType": "IOS",
                                                        "isAutoBackup": True})],
              ["BEGIN", f"INSERT INTO {I}.device_info (\"deviceId\", \"deviceType\") VALUES ('smoke-phone', 'IOS')",
               f"UPDATE {I}.device_info SET \"isAutoBackup\" = true WHERE \"deviceId\" = 'smoke-phone'", "COMMIT"],
              {"device_info"}),
        # before any other upload: GET /asset lists every asset of the user, and the upload answers no id, so the
        # delete takes the first one listed, which in the twin run's one pair of copies must be this case's own
        Smoke("delete", [upload_160("smoke-2"), ("GET /asset", None), ("DELETE /asset", {"ids": ["{{1.0.id}}"]})],
              [insert_160("smoke-2"), f"DELETE FROM {I}.assets WHERE \"deviceAssetId\" = 'smoke-2'"], undone=True),
        Smoke("upload", [upload_160("smoke-1")], [insert_160("smoke-1")], {"assets", "exif"}),
    ]


def resolve(value: Any, responses: list[Any]) -> Any:
    import runtime_tester as RT  # noqa: PLC0415 - the twin run's own reference resolver
    return RT.resolve_refs(value, responses)


@contextlib.contextmanager
def tunnel(r: immich_env.Release):
    """One ssh master to casablanca forwarding the release's PostgreSQL and app to the same local ports; closed on
    exit. On casablanca itself there is nothing to forward."""
    if immich_env.ON_HOST:
        yield
        return
    sock = Path(tempfile.gettempdir()) / f"{r.key}-{uuid.uuid4().hex[:8]}.sock"
    fwd = [x for port in (r.db_port, r.app_port) for x in ("-L", f"{port}:127.0.0.1:{port}")]
    base = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30"]
    subprocess.run([*base, "-o", "ExitOnForwardFailure=yes", "-M", "-S", str(sock), "-fN", *fwd, immich_env.HOST],
                   check=True)
    try:
        yield
    finally:
        subprocess.run([*base, "-S", str(sock), "-O", "exit", immich_env.HOST], capture_output=True, check=False)
        sock.unlink(missing_ok=True)


def admin(r: immich_env.Release, db: str = "postgres") -> str:
    password = immich_env.ssh(f"cat {r.secrets}/pg_password").strip()
    return f"host=127.0.0.1 port={r.db_port} user=postgres password={password} dbname={db}"


def table_rows(conn: Any) -> dict[str, dict[str, Any]]:
    """Every table of the app's schema: its rows by primary key (a row's JSON when a table has none)."""
    tables = [t for (t,) in conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename").fetchall()]
    out = {}
    for t in tables:
        keys = [k for (k,) in conn.execute(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
            "WHERE i.indrelid = %s::regclass AND i.indisprimary ORDER BY a.attnum", [f'public."{t}"']).fetchall()]
        rows = conn.execute(f'SELECT row_to_json(x)::text FROM public."{t}" x').fetchall()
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


STAMPED = {"1.105.1": ("albums", ["createdAt", "updatedAt"], "assets", ["createdAt", "updatedAt", "deletedAt"]),
           "1.6.0_10-dev": ("device_info", ["createdAt"], "users", ["createdAt"])}


def stamps(conn: Any, tag: str) -> dict[str, list[str]]:
    """The distinct times the app or the database stamped in the smoke's tables (they must all be MOMENT)."""
    t1, c1, t2, c2 = STAMPED[tag]
    out = {}
    for table, cols in ((t1, c1), (t2, c2)):
        for c in cols:
            rows = conn.execute(f'SELECT DISTINCT "{c}"::text FROM public."{table}" WHERE "{c}" IS NOT NULL '
                                f'ORDER BY 1').fetchall()
            out[f"{table}.{c}"] = [v for (v,) in rows]
    return out


SAME_IDS = r"""
CREATE FUNCTION public.twin_uuid(t text) RETURNS uuid LANGUAGE sql VOLATILE SECURITY DEFINER AS $f$
  SELECT overlay(overlay(md5(t || ':' || nextval(('public.twin_ids_' || t)::regclass)) placing '4' from 13 for 1)
                 placing '8' from 17 for 1)::uuid $f$;
DO $d$ DECLARE r record; BEGIN
  FOR r IN SELECT c.relname FROM pg_attrdef d JOIN pg_class c ON c.oid = d.adrelid
             JOIN pg_namespace n ON n.oid = c.relnamespace
             JOIN pg_attribute a ON a.attrelid = d.adrelid AND a.attnum = d.adnum
           WHERE n.nspname = 'public' AND a.attname = 'id' AND pg_get_expr(d.adbin, d.adrelid) LIKE '%uuid_generate_v4()%'
  LOOP
    EXECUTE format('CREATE SEQUENCE public.%I', 'twin_ids_' || r.relname);
    EXECUTE format('ALTER TABLE public.%I ALTER COLUMN id SET DEFAULT public.twin_uuid(%L)', r.relname, r.relname);
  END LOOP;
END $d$;
"""


def same_ids(r: immich_env.Release, template: str) -> None:
    """v1.105.1's tables draw a new row's id at random (DEFAULT uuid_generate_v4()), so the two copies would give the
    same new row different ids, and every row and column that points to it would differ too. In the twin run's
    template only (both copies are made from it, each case's afresh), a table's id is drawn instead from a sequence of
    that table's own: the n-th row a case adds to a table gets the same id on both sides, a v4-shaped uuid, as the
    app's checks want one (ValidateUUID). A case that adds two rows of one table in another order than the app shows
    them swapped. The served database and the deployment keep the app's random ids."""
    immich_env.ssh(["docker", "exec", "-i", f"{r.key}-db", "psql", "-U", "postgres", "-d", template, "-v",
                    "ON_ERROR_STOP=1", "-q"], stdin=SAME_IDS)


def app_only(r: immich_env.Release, chosen: list[Smoke], keep: bool) -> int:
    import psycopg  # noqa: PLC0415 - on casablanca's python3
    template, db = f"{r.key}_smoke_tpl", f"{r.key}_smoke"
    drop = lambda name: immich_env.ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",  # noqa: E731
                                        f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"])
    drop(template)
    immich_env.snapshot(r, template)
    failed = 0
    api = ImmichAPI(r.tag)
    try:
        with tunnel(r):
            with psycopg.connect(admin(r), autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {db} TEMPLATE {template}")
            with psycopg.connect(admin(r, db), autocommit=True) as c:
                copied = table_rows(c)
            api.start(db, MOMENT)
            with psycopg.connect(admin(r, db), autocommit=True) as c:
                started = changed(copied, table_rows(c))
            print(json.dumps({"the app's start wrote": started}), flush=True)
            for n, case in enumerate(chosen):
                if n:  # each case on a copy of its own, as an isolated twin run makes them (adapter.reset)
                    with psycopg.connect(admin(r), autocommit=True) as a:
                        a.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
                        a.execute(f"CREATE DATABASE {db} TEMPLATE {template}")
                    api.reset()
                with psycopg.connect(admin(r, db), autocommit=True) as c:
                    before, responses, refused = table_rows(c), [], []
                    for op, arguments in case.api:
                        op, arguments = resolve(op, responses), resolve(arguments, responses)
                        try:
                            responses.append(api.call(op, arguments))
                        except RuntimeError as e:
                            responses.append(None)
                            refused.append(str(e)[:300])
                    api.settle()  # the jobs the calls queued have run; what changes after this, a twin run misses
                    right_after = table_rows(c)
                    time.sleep(SETTLE)
                    later = changed(right_after, table_rows(c))
                    diff = changed(before, right_after)
                    missing = sorted(case.changes - set(diff))
                    ok = not refused and not missing and not later and not (case.undone and diff)
                    failed += not ok
                    print(json.dumps({"case": case.name, "ok": ok, "changed": diff, "changed_later": later,
                                      "missing": missing, "refused": refused,
                                      "answers": [str(x)[:160] for x in responses],
                                      "stamped": stamps(c, r.tag)}, default=str), flush=True)
            print(f"the frozen moment: {MOMENT.isoformat()}; a stamped time from before it is a row the copy had")
    finally:
        api.stop()
        immich_env.serve(r, immich_env.DATABASE)
        if not keep:
            drop(db)
        drop(template)
    print(f"{len(chosen) - failed} of {len(chosen)} smoke cases changed what they should, with no refusal")
    return 1 if failed else 0


def twin(r: immich_env.Release, chosen: list[Smoke], args: argparse.Namespace) -> int:
    """The twin run, as apps/fireflyiii/twin_smoke.py makes it (step 3's deployment, runtime_tester.run_twin)."""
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
            raise SystemExit(f"step 3 has deployed nothing to test: run `deploy.py apps/immich/{r.tag}/app.json up` "
                             f"first")
        schema = S.load(three / "schema.md")
        rules = pg.load_rules(three / "rules.compiled.json")
        if args.generated:
            import case_writer  # noqa: PLC0415
            written = case_writer.load_cases(cfg.file(".cases.jsonl"), user)
        else:
            written = [RT.Case(c.name, user, c.api, c.sql) for c in chosen]
        expected_file = cfg.file(".twin_expected.json")
        expected = RT.load_expected(expected_file) if expected_file.exists() else []
        bindings = None  # the server-side bodies (deploy.bodies): with them, the port's queues run after each case
        bodies = r.app_json["deploy"].get("bodies")
        if bodies:
            import os  # noqa: PLC0415
            from exoapp import server_worker  # noqa: PLC0415
            os.environ["EXOAPP_RUN_DIR"] = str(run.file("server"))
            run.file("server").mkdir(exist_ok=True)
            bindings = server_worker.bind(schema, server_worker.load_bodies(HERE / r.tag / bodies))
        agent = None
        if any(getattr(c, "request", None) for c in written):
            import test_agent  # noqa: PLC0415
            agent = test_agent.TestAgent(cfg.title, three / "schema.md", three / "rules.compiled.json",
                                         (three / "agent_description.md").read_text(encoding="utf-8"),
                                         device_wait=10, log_dir=run.file("agent"))
            run.file("agent").mkdir(exist_ok=True)
        password = immich_env.ssh(f"cat {r.secrets}/pg_password").strip()
        cluster = RT.Cluster(admin(r), user_password=RT.users_password(password))
        template = f"{r.key}_twin_tpl"
        drop = ["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",
                f"DROP DATABASE IF EXISTS {template} WITH (FORCE)"]
        immich_env.serve(r, immich_env.DATABASE)
        immich_env.ssh(drop)
        immich_env.snapshot(r, template)
        if r.tag == "1.105.1":
            same_ids(r, template)
        try:
            with tunnel(r):
                report = RT.run_twin(written, ImmichAPI(r.tag), cluster=cluster, template=template, schema=schema,
                                     rules=rules, base="public", owner=immich_env.OWNER, ignore=IGNORE[r.tag],
                                     now=MOMENT, expected=expected, device=lambda changes: DeviceAnswer(True, None),
                                     device_wait=10, keep=args.keep, prefix=f"{r.key}smoke", match=MATCH[r.tag],
                                     presence=PRESENCE[r.tag], bindings=bindings,
                                     isolated=args.generated and not args.shared, agent=agent)
                summary = report.summary()
                run.file("report.json").write_text(json.dumps(summary, indent=1, default=str) + "\n",
                                                   encoding="utf-8")
                print(json.dumps(summary, indent=1, default=str)[:60000])
                # a case at which a difference first appears, or that one side took and the other refused
                firsts = [c["case"] for c in report.cases if c["new"] or c["taken_differently"]]
                if firsts:
                    print("first differing case:", firsts[0], f"({len(firsts)} cases where a difference first appears)")
                if firsts and (args.triage or args.triage_all):
                    compiled = json.loads((three / "rules.compiled.json").read_text(encoding="utf-8"))
                    verdicts = {}
                    for name in firsts if args.triage_all else firsts[:1]:
                        verdicts[name] = RT.triage(report, name, cluster=cluster, template=template, schema=schema,
                                                   rules=rules, base="public", owner=immich_env.OWNER, now=MOMENT,
                                                   device=lambda changes: DeviceAnswer(True, None), device_wait=10,
                                                   compiled=compiled, bindings=bindings)
                        print("triage", name, json.dumps(verdicts[name], default=str)[:1500], flush=True)
                    run.file("triage.json").write_text(json.dumps(verdicts, indent=1, default=str) + "\n",
                                                       encoding="utf-8")
        finally:
            immich_env.serve(r, immich_env.DATABASE)
            immich_env.ssh(drop)
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("release", choices=sorted(immich_env.RELEASES))
    ap.add_argument("--app-only", action="store_true", help="the API side alone, on a copy (no port needed)")
    ap.add_argument("--cases", help="comma-separated case names")
    ap.add_argument("--keep", action="store_true", help="leave the copies (and the deployment) for a look")
    ap.add_argument("--generated", action="store_true", help="the cases case_writer.py wrote")
    ap.add_argument("--shared", action="store_true", help="with --generated: one pair of copies for every case")
    ap.add_argument("--leave-up", action="store_true", help="leave step 3's deployment and the app up at the end")
    ap.add_argument("--triage", action="store_true",
                    help="run triage (4e) on the first differing case: replays without an agent, and makes one "
                         "model call only when the difference comes back")
    ap.add_argument("--triage-all", action="store_true",
                    help="triage every case at which a difference first appears, not only the first")
    args = ap.parse_args(argv)
    r = immich_env.release(args.release)
    every = cases_1105() if r.tag == "1.105.1" else cases_160()
    chosen = [c for c in every if not args.cases or c.name in args.cases.split(",")]
    if args.app_only:
        return app_only(r, chosen, args.keep)
    try:
        return twin(r, chosen, args)
    finally:
        if not (args.leave_up or args.keep) and immich_env.ON_HOST:
            import deploy  # noqa: PLC0415
            deploy.down(deploy.App(HERE / r.tag / "app.json"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
