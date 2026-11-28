"""Step 4's twin copies (../../runtime_tester.py) for wger 2.0 or 1.0: a few hand-written cases over common writes (a
smoke run), each as the API calls (adapter.py) and as the SQL statements an agent sends as the same user for the same
change; or with --generated the cases ../../case_writer.py wrote from every write of the release's API.

    python3 -I twin_smoke.py 2.0|1.0 --app-only [--cases a,b] [--keep]     the API side alone (no port needed)
    python3 -I twin_smoke.py 2.0|1.0 [--keep] [--cases a,b] [--leave-up]   the twin run (a port deployed first)
    python3 -I twin_smoke.py 2.0|1.0 --generated [--shared] [--triage-all]  the written cases; --triage(-all) finds
                                                                            what to fix where a difference appears (4e)

--app-only checks the environment before any port exists: it copies the served database (the release's pg_env.py
snapshot), serves the copy with the app's clock stopped at MOMENT (wger_env.serve), runs each case's API calls through
the adapter, and prints what each case changed, table by table; a case fails when a table it names did not change or
a call was refused. It calls no model and needs no deployment.

The twin run needs step 3's deployment (`deploy.py apps/wger/<release>/app.json up`, which also starts the release's
pg_env.py) and takes it down when it ends (--leave-up or --keep leaves it up), as apps/fireflyiii/twin_smoke.py does:
it is a run of step 4 (../../runs.py) that tests the state spec and the translated rules in step 3's latest run, takes
the template with `pg_env.py snapshot`, and keeps the report as report.json in the run's folder. The port side's SQL
of the hand-written cases names the app's own tables (wger.<table>), as a port keeps them, and leaves to the app what
it fills (the owner of a row, the creation date); no port of wger has been made yet, so that SQL has not run.

The app's clock and the port's stand still at the same moment, so the columns the app stamps (a workout's creation
date, a weight entry's default date) are compared as they are; IGNORE stays empty until a twin run shows otherwise.
The port's copies run in the state spec's time zone (its **Time zone** line, which pg.emit sets), so a port of wger
states Europe/Berlin, the zone the app runs in (wger_env.TIME_ZONE).
1.0's AJAX writes change rows its API cannot make (a workout's days, sets and settings): the served database already
holds such a workout of the person's (wger_env.SEED_1_0, which `up` loads), so every snapshot, and the copies made
from it, starts with those rows.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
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
import wger_env  # noqa: E402
from adapter import WgerAPI  # noqa: E402

W = "wger"  # the port's app prefix
MOMENT = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)  # the smoke's frozen clock
IGNORE: dict[str, set[str]] = {}
# 1.0's edit_set saves a set's exercises by clearing the many-to-many rows and adding them again (Django 1.4's
# save_m2m), so a kept exercise comes back with a new id; a row of that table is the pair, not its id
MATCH: dict[str, list[str]] = {"manager_set_exercises": ["set_id", "exercise_id"]}


@dataclass
class Smoke:
    name: str
    api: list[tuple[str, dict[str, Any] | None]]
    sql: list[str]
    changes: set[str] = field(default_factory=set)  # tables the API calls must change


def cases_2_0() -> list[Smoke]:
    return [
        Smoke("weight", [("POST /api/v2/weightentry/", {"date": "2026-11-19", "weight": "80.5"})],
              [f"INSERT INTO {W}.weight_weightentry (date, weight) VALUES ('2026-11-19', 80.5)"],
              {"weight_weightentry"}),
        Smoke("workout_day", [("POST /api/v2/workout/", {"comment": "Smoke plan"}),
                              ("POST /api/v2/day/", {"training": "{{0.id}}", "description": "Leg day", "day": [1]})],
              ["BEGIN",
               f"WITH w AS (INSERT INTO {W}.manager_workout (comment) VALUES ('Smoke plan') "
               f"RETURNING id), d AS (INSERT INTO {W}.manager_day (training_id, description) SELECT w.id, 'Leg day' "
               f"FROM w RETURNING id) INSERT INTO {W}.manager_day_day (day_id, daysofweek_id) SELECT d.id, 1 FROM d",
               "COMMIT"],
              {"manager_workout", "manager_day", "manager_day_day"}),
        Smoke("nutrition_plan", [("POST /api/v2/nutritionplan/", {"description": "Smoke diet"})],
              [f"INSERT INTO {W}.nutrition_nutritionplan (description) VALUES ('Smoke diet')"],
              {"nutrition_nutritionplan"}),
        Smoke("weight_change", [("POST /api/v2/weightentry/", {"date": "2026-11-18", "weight": "81"}),
                                ("PATCH /api/v2/weightentry/{{0.id}}/", {"weight": "80.9"})],
              ["BEGIN", f"INSERT INTO {W}.weight_weightentry (date, weight) VALUES ('2026-11-18', 81)",
               f"UPDATE {W}.weight_weightentry SET weight = 80.9 WHERE date = '2026-11-18'", "COMMIT"],
              {"weight_weightentry"}),
    ]




def cases_1_0() -> list[Smoke]:
    return [
        Smoke("show_comments", [("GET /workout/api/user-preferences?do=set_show-comments", {"show": 1})],
              [f"UPDATE {W}.manager_userprofile SET show_comments = true"], {"manager_userprofile"}),
        Smoke("english_ingredients", [("GET /workout/api/user-preferences?do=set_english-ingredients", {"show": 1})],
              [f"UPDATE {W}.manager_userprofile SET show_english_ingredients = true"], {"manager_userprofile"}),
        Smoke("set_order", [("GET /workout/api/edit-set?do=set_order", {"day_id": 9002, "order": "set-9004,set-9003,"})],
              [f"UPDATE {W}.manager_set SET \"order\" = CASE id WHEN 9004 THEN 1 ELSE 2 END WHERE exerciseday_id = 9002"],
              {"manager_set"}),
        Smoke("setting_order", [("GET /workout/api/edit-settting?do=set_order", {"order": "setting-9006,setting-9005,"})],
              [f"UPDATE {W}.manager_setting SET \"order\" = CASE id WHEN 9006 THEN 1 ELSE 2 END WHERE set_id = 9003"],
              {"manager_setting"}),
        Smoke("edit_set", [("POST /workout/api/edit-set?do=edit_set&set=9003&exercise=1",
                            {"current_exercise": 1, "exercises": [1], "sets": 3, "setting-9005": 12,
                             "setting-9006": "", "new-setting-a": 6})],
              ["BEGIN", f"UPDATE {W}.manager_setting SET reps = 12 WHERE id = 9005",
               f"DELETE FROM {W}.manager_setting WHERE id = 9006",
               f"INSERT INTO {W}.manager_setting (set_id, exercise_id, reps, \"order\", comment) VALUES (9003, 1, 6, 5, '')",
               "COMMIT"],
              {"manager_setting"}),
    ]


def resolve(value: Any, responses: list[Any]) -> Any:
    import runtime_tester as RT  # noqa: PLC0415 - the twin run's own reference resolver
    return RT.resolve_refs(value, responses)


@contextlib.contextmanager
def tunnel(r: wger_env.Release):
    """One ssh master to casablanca forwarding the release's PostgreSQL and app to the same local ports; closed on
    exit. On casablanca itself there is nothing to forward."""
    if wger_env.ON_HOST:
        yield
        return
    sock = Path(tempfile.gettempdir()) / f"{r.key}-{uuid.uuid4().hex[:8]}.sock"
    fwd = [x for port in (r.db_port, r.app_port) for x in ("-L", f"{port}:127.0.0.1:{port}")]
    base = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30"]
    subprocess.run([*base, "-o", "ExitOnForwardFailure=yes", "-M", "-S", str(sock), "-fN", *fwd, wger_env.HOST],
                   check=True)
    try:
        yield
    finally:
        subprocess.run([*base, "-S", str(sock), "-O", "exit", wger_env.HOST], capture_output=True, check=False)
        sock.unlink(missing_ok=True)


def admin(r: wger_env.Release, db: str = "postgres") -> str:
    password = wger_env.ssh(f"cat {r.secrets}/pg_password").strip()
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


def app_only(r: wger_env.Release, chosen: list[Smoke], keep: bool) -> int:
    import psycopg  # noqa: PLC0415 - on casablanca's python3
    template, db = f"{r.key}_smoke_tpl", f"{r.key}_smoke"
    drop = lambda name: wger_env.ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",  # noqa: E731
                                      f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"])
    drop(template)
    wger_env.snapshot(r, template)
    failed = 0
    api = WgerAPI(r.tag)
    try:
        with tunnel(r):
            with psycopg.connect(admin(r), autocommit=True) as c:
                c.execute(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
                c.execute(f"CREATE DATABASE {db} TEMPLATE {template}")
            api.start(db, MOMENT)
            with psycopg.connect(admin(r, db), autocommit=True) as c:
                for case in chosen:
                    before, responses, refused = table_rows(c), [], []
                    for op, arguments in case.api:
                        op, arguments = resolve(op, responses), resolve(arguments, responses)
                        try:
                            responses.append(api.call(op, arguments))
                        except RuntimeError as e:
                            responses.append(None)
                            refused.append(str(e)[:300])
                    diff = changed(before, table_rows(c))
                    missing = sorted(case.changes - set(diff))
                    ok = not refused and not missing
                    failed += not ok
                    print(json.dumps({"case": case.name, "ok": ok, "changed": diff, "missing": missing,
                                      "refused": refused,
                                      "answers": [str(x)[:160] for x in responses]}, default=str), flush=True)
            if r.tag == "2.0":
                with psycopg.connect(admin(r, db), autocommit=True) as c:
                    stamped = c.execute("SELECT max(creation_date)::text FROM manager_workout").fetchone()[0]
                print(f"the app's clock: a workout made in the smoke is dated {stamped} "
                      f"(the frozen moment is {MOMENT.astimezone(wger_env.ZoneInfo(wger_env.TIME_ZONE))})")
    finally:
        api.stop()
        wger_env.serve(r, wger_env.DATABASE)
        if not keep:
            drop(db)
        drop(template)
    print(f"{len(chosen) - failed} of {len(chosen)} smoke cases changed what they should, with no refusal")
    return 1 if failed else 0


def twin(r: wger_env.Release, chosen: list[Smoke], args: argparse.Namespace) -> int:
    """The twin run, as apps/fireflyiii/twin_smoke.py makes it (step 3's deployment, runtime_tester.run_twin)."""
    import runs  # noqa: PLC0415
    import runtime_tester as RT  # noqa: PLC0415
    from exoapp import pg  # noqa: PLC0415
    from exoapp import schema as S  # noqa: PLC0415
    from exoapp.agent_interface import DeviceAnswer  # noqa: PLC0415
    from port import Config  # noqa: PLC0415
    cfg = Config.load(HERE / r.tag / "app.json")
    user = str(cfg_users(r)[0])
    with cfg.open_run("step4", "twin" if args.generated else "twin-smoke") as run:
        three = runs.latest(cfg.name, cfg.version, "step3")
        if three is None or not (three / "schema.md").exists() or not (three / "rules.compiled.json").exists():
            raise SystemExit(f"step 3 has deployed nothing to test: run `deploy.py apps/wger/{r.tag}/app.json up` first")
        schema = S.load(three / "schema.md")
        rules = pg.load_rules(three / "rules.compiled.json")
        if args.generated:
            import case_writer  # noqa: PLC0415
            written = case_writer.load_cases(cfg.file(".cases.jsonl"), user)
        else:
            written = [RT.Case(c.name, user, c.api, c.sql) for c in chosen]
        expected_file = cfg.file(".twin_expected.json")
        expected = RT.load_expected(expected_file) if expected_file.exists() else []
        agent = None
        if any(getattr(c, "request", None) for c in written):
            import test_agent  # noqa: PLC0415
            agent = test_agent.TestAgent(cfg.title, three / "schema.md", three / "rules.compiled.json",
                                         (three / "agent_description.md").read_text(encoding="utf-8"),
                                         device_wait=10, log_dir=run.file("agent"))
            run.file("agent").mkdir(exist_ok=True)
        password = wger_env.ssh(f"cat {r.secrets}/pg_password").strip()
        cluster = RT.Cluster(admin(r), user_password=RT.users_password(password))
        template = f"{r.key}_twin_tpl"
        drop = ["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-q", "-c",
                f"DROP DATABASE IF EXISTS {template} WITH (FORCE)"]
        wger_env.serve(r, wger_env.DATABASE)
        wger_env.ssh(drop)
        wger_env.snapshot(r, template)
        try:
            with tunnel(r):
                report = RT.run_twin(written, WgerAPI(r.tag), cluster=cluster, template=template, schema=schema,
                                     rules=rules, base="public", owner=wger_env.OWNER, ignore=IGNORE, now=MOMENT,
                                     expected=expected, device=lambda changes: DeviceAnswer(True, None),
                                     device_wait=10, keep=args.keep, prefix=f"{r.key}smoke", match=MATCH,
                                     isolated=args.generated and not args.shared,
                                     agent=agent)
                summary = report.summary()
                run.file("report.json").write_text(json.dumps(summary, indent=1, default=str) + "\n",
                                                   encoding="utf-8")
                print(json.dumps(summary, indent=1, default=str)[:60000])
                # a case at which a difference first appears, or that one side took and the other refused (4e), as
                # apps/fireflyiii/twin_smoke.py does it
                firsts = [c["case"] for c in report.cases if c["new"] or c["taken_differently"]]
                if firsts:
                    print("first differing case:", firsts[0], f"({len(firsts)} cases where a difference first appears)")
                    if args.triage or args.triage_all:
                        compiled = json.loads(cfg.file(".compiled.json").read_text())
                        verdicts = {}
                        for name in firsts if args.triage_all else firsts[:1]:
                            verdicts[name] = RT.triage(report, name, cluster=cluster, template=template, schema=schema,
                                                       rules=rules, base="public", owner=wger_env.OWNER, now=MOMENT,
                                                       device=lambda changes: DeviceAnswer(True, None),
                                                       device_wait=10, compiled=compiled)
                            print("triage", name, json.dumps(verdicts[name], default=str)[:1500], flush=True)
                        run.file("triage.json").write_text(json.dumps(verdicts, indent=1, default=str) + "\n",
                                                           encoding="utf-8")
        finally:
            wger_env.serve(r, wger_env.DATABASE)
            wger_env.ssh(drop)
    return 0


def cfg_users(r: wger_env.Release) -> list[str]:
    return [str(u) for u in r.app_json["deploy"]["users"]]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("release", choices=sorted(wger_env.RELEASES))
    ap.add_argument("--app-only", action="store_true", help="the API side alone, on a copy (no port needed)")
    ap.add_argument("--cases", help="comma-separated case names")
    ap.add_argument("--keep", action="store_true", help="leave the copies (and the deployment) for a look")
    ap.add_argument("--generated", action="store_true", help="the cases case_writer.py wrote")
    ap.add_argument("--shared", action="store_true", help="with --generated: one pair of copies for every case")
    ap.add_argument("--leave-up", action="store_true", help="leave step 3's deployment and the app up at the end")
    ap.add_argument("--triage", action="store_true",
                    help="run triage (4e) on the first differing case: replays without an agent, and makes one "
                         "twin_triage call when the difference comes back")
    ap.add_argument("--triage-all", action="store_true",
                    help="triage every case at which a difference first appears, not only the first")
    args = ap.parse_args(argv)
    r = wger_env.release(args.release)
    every = cases_2_0() if r.tag == "2.0" else cases_1_0()
    chosen = [c for c in every if not args.cases or c.name in args.cases.split(",")]
    if args.app_only:
        return app_only(r, chosen, args.keep)
    try:
        return twin(r, chosen, args)
    finally:
        if not (args.leave_up or args.keep) and wger_env.ON_HOST:
            import deploy  # noqa: PLC0415
            deploy.down(deploy.App(HERE / r.tag / "app.json"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
