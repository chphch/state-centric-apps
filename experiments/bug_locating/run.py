"""The second experiment's stages and the checks that they are reproducible (README §전체 흐름). Run it on casablanca through
scripts/casa.py (only committed code runs there). Every command takes the app's name, the folder OUT/<app>/ keeps what it
made (the bug versions, reports, sessions: not the repository), and writes nothing else.

    python3 -I run.py selftest                         the unit tests and the check that every `claude` command names
                                                       --model and --effort
    python3 -I run.py init APP --app-json J --three T --source-container C --source-db D [--examples E] [--now ISO]
                                                       start the app's own PostgreSQL (container sp128-pipe-db-APP), copy
                                                       the app's roles and data into it as the start state, write config
                                                       ([--data-from DB]: the start rows from another database of C;
                                                       [--image I --pg-option K=V ...]: C's image and settings, for
                                                       tables that need an extension, as Immich's vectors)
    python3 -I run.py down APP                         stop and remove that container
    python3 -I run.py spots APP [--seed N]             step 1: the spots of each type in their order, and how many bugs
                                                       of each type the app gets (spots.json)
    python3 -I run.py candidates APP --types T,.. [--per-type N] [--scripts F] [--workers W]
                                                       step 2: request candidates and the agent's one run (a second
                                                       for one that failed) for the first N spots of each type (a
                                                       bundle run uses b200's agent; --scripts F uses ScriptedSolver
                                                       for a trial)
    python3 -I run.py scripted-candidates APP --file F step 2 for hand-written candidates and a scripted agent (no
                                                       b200; F is also the --scripts of later commands)
    python3 -I run.py first-kept APP --grades F --runs DIR
                                                       the first experiment's requests the bug-free version did in
                                                       their one run (its c2 grades.jsonl and run folders), into the
                                                       regression pool (first_experiment_kept.jsonl)
    python3 -I run.py solve-smoke APP [--n 3] [--workers W] [--state DIR | --serve TAG | --fake-model F] [--recompose]
                                                       b200's agent (HarnessSolver) on the first N kept candidates of
                                                       candidates.jsonl, on the bug-free version, judged as step 2
                                                       judges them; --serve TAG submits one serve job of the first
                                                       experiment's (driver.Serves) and brings it down after;
                                                       --fake-model F answers with a scripted stand-in instead (no
                                                       GPU); --recompose also runs the process's recompose agent once.
                                                       Only when the first experiment has left b200's GPUs free:
                                                       scripts/casa.py run smoke --code C -- python3 -I run.py
                                                       solve-smoke wger_2_0_trial --n 3 --serve bl-smoke1 --recompose
    python3 -I run.py bundle APP [--types T,..] [--scripts F] [--schema-op OP] [--conc-way W]
                                                       step 3: the bugs, with reports and regression halves
                                                       (--schema-op: a state schema bug's change instead of the drawn
                                                       one; --conc-way: cancel (default) or overwrite)
    python3 -I run.py code APP BUG CONDITION [--rep N] [--trace F | --diagnosis F | --fake] [--under DIR]
                       [--scripts F | --trial-scripts] [--effort E]
                                                       step 4: one coding-agent session (CONDITION trace or process;
                                                       process makes the diagnosis first, with the developer-role
                                                       LLM answering the process's review questions; --effort: the
                                                       coding agent's effort, default high, the design's; the
                                                       session's record keeps it)
    python3 -I run.py grade APP BUG CONDITION [--rep N] [--under DIR] [--scripts F | --trial-scripts]
                                                       step 5: found and fixed for one session
    python3 -I run.py retrace APP BUG [--under DIR]    a bug's trace and kept databases made again from its folder
                                                       (when the app's PostgreSQL container was made again)
    --under DIR: the bug and its sessions are under OUT/APP/DIR (a trial's folder, e.g. trial); --trial-scripts: the
    user's agent is the trial's scripted one (bl/trial.py)
    python3 -I run.py analyze APP [APP ...]            the tables of README §결과 over every graded session
    python3 -I run.py repro APP                        the checks of principle 6 on what is in OUT/APP/
    python3 -I run.py trial APP                        the small run: one bug, both conditions, graded (stand-ins for
                                                       the trace, the diagnosis and the agent that solves requests)

Defaults that a run records: the seed of the spot order is 1; the coding agent's limit is 30 minutes (common.py); the
user's agent runs each request once, with seed 100 (candidates.RUN_SEED; a failed candidate of step 2 once more with
101). b200's agent is used when config.json names endpoints.py's state folder ("state"; init --state) or a command
gives --state."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for _p in (HERE.parent / "shared" / "app_builder", HERE.parent / "shared", HERE.parent / "story_success" / "harness"):
    sys.path.insert(1, str(_p))  # exoapp, the app builder's steps and the first experiment's harness

from bl import analyze, common, grade, spots, trace as tr  # noqa: E402
from bl import agent as ag  # noqa: E402
from bl.version import Version  # noqa: E402

PG_PASSWORD_DIR = Path("~/.cache/sp128-pipe").expanduser()
STATE_PROMPT = common.EXPERIMENTS / "story_success" / "prompts" / "state.txt"  # the first experiment's (driver.PROMPTS)
PYTHON_HOME = os.environ.get("BL_PYTHON_HOME", "/home/hyunwoojung/anaconda3")


def app_dir(app: str) -> Path:
    return common.OUT / app


def config(app: str) -> dict[str, Any]:
    return common.read_json(app_dir(app) / "config.json")


def backend_for(app: str):
    from bl.real import RealBackend  # noqa: PLC0415
    c = config(app)
    return RealBackend(common.REPO / c["app_json"], Path(c["three"]), port=c["port"], password_file=Path(c["password_file"]),
                       template=c["template"], examples=Path(c["examples"]) if c.get("examples") else None,
                       out=app_dir(app), now=c.get("now", "2026-01-05T10:00:00"))


def solver_for(backend: Any, args: argparse.Namespace):
    from bl.solver import ScriptedSolver, HarnessSolver  # noqa: PLC0415
    if getattr(args, "scripts", None):
        return ScriptedSolver(backend, Path(args.scripts))
    if getattr(args, "trial_scripts", False):  # the trial's user agent: the statements bl/trial.py holds per request
        from bl.trial import TRIAL  # noqa: PLC0415
        return ScriptedSolver(backend, {c["request"]: {"statements": s, "answer": ans} for c, s, ans in TRIAL})
    c = config(args.app)
    state = getattr(args, "state", None) or c.get("state")
    if not state:
        return None  # b200's agent is not configured: no request is solved (the process's recompose is not run)
    # a stand-in model's runs go to their own folder: a stored run is reused by its request, seed and version alone, so
    # in one folder a later run on b200's agent would read the stand-in's answers back (the smoke of 2026-11-28 did)
    out = app_dir(args.app) / ("agent-fake" if getattr(args, "fake_model", None) else "agent")
    return HarnessSolver(backend, common.REPO / c["app_json"], Path(c.get("prompt") or STATE_PROMPT), out,
                         Path(state), name=c.get("person"))


def load_clean(app: str, backend: Any) -> Version:
    folder = app_dir(app) / "clean"
    if (folder / "version.json").exists():
        return Version.load(folder)
    v = backend.clean()
    v.save(folder)
    return v


# ── commands ────────────────────────────────────────────────────────────────────────────────────────────────────
def selftest(_: argparse.Namespace) -> int:
    suite = unittest.defaultTestLoader.discover(str(HERE / "tests"))
    ok = unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful()
    chk = subprocess.run([sys.executable, "-I", str(common.SHARED / "check_llm_calls.py")], capture_output=True, text=True)
    print(chk.stdout.strip())
    return 0 if ok and chk.returncode == 0 else 1


def sh(*cmd: str, stdin: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(list(cmd), input=stdin, capture_output=True, check=check)


def init(a: argparse.Namespace) -> int:
    """The app's PostgreSQL: a container of our own (README: casablanca's docker, port not shared with other sessions),
    with the roles and the data of the app's own database copied in as the raw start state."""
    PG_PASSWORD_DIR.mkdir(parents=True, exist_ok=True)
    pw_file = PG_PASSWORD_DIR / f"{a.app}.password"
    if not pw_file.exists():
        import secrets
        pw_file.write_text(secrets.token_urlsafe(18))
        pw_file.chmod(0o600)
    pw = pw_file.read_text().strip()
    name = a.container or f"sp128-pipe-db-{a.app.replace('_', '-')}"
    have = sh("docker", "ps", "-a", "--filter", f"name=^{name}$", "--format", "{{.Names}}").stdout.decode().strip()
    if not have:
        sh("docker", "run", "-d", "--name", name, "-p", f"127.0.0.1:{a.port}:5432", "-e", f"POSTGRES_PASSWORD={pw}",
           # trust on the loopback only: the app builder's step 2 logs in as its test roles without a password
           "-e", "POSTGRES_HOST_AUTH_METHOD=trust",
           # an app whose tables need an extension (Immich's vectors) runs on its own database image (--image)
           a.image, "-c", "max_prepared_transactions=50", "-c", "max_connections=300",
           *[x for o in a.pg_option for x in ("-c", o)])
    for _ in range(60):
        if sh("docker", "exec", name, "pg_isready", "-U", "postgres", check=False).returncode == 0:
            break
        time.sleep(1)
    time.sleep(2)
    roles = sh("docker", "exec", a.source_container, "pg_dumpall", "-U", "postgres", "--roles-only").stdout
    # the source's login roles for the app's users carry the source server's passwords: build_port makes them again here
    roles = b"".join(l for l in roles.splitlines(keepends=True) if b"_u_" not in l)
    sh("docker", "exec", "-i", name, "psql", "-U", "postgres", "-q", stdin=roles, check=False)
    # the dump carries the source server's postgres role and its password: put ours back
    sh("docker", "exec", name, "psql", "-U", "postgres", "-qc", f"ALTER USER postgres PASSWORD '{pw}'")
    tpl = f"bl_{a.app}_start"
    sh("docker", "exec", name, "psql", "-U", "postgres", "-qc", f"DROP DATABASE IF EXISTS {tpl}")
    sh("docker", "exec", name, "createdb", "-U", "postgres", tpl)
    dump = subprocess.Popen(["docker", "exec", a.source_container, "pg_dump", "-U", "postgres", "-Fc", a.source_db],
                            stdout=subprocess.PIPE)
    restore = subprocess.run(["docker", "exec", "-i", name, "pg_restore", "-U", "postgres", "-d", tpl],
                             stdin=dump.stdout, capture_output=True)
    dump.wait()
    if dump.returncode != 0:
        raise SystemExit(f"pg_dump failed: {dump.returncode}")
    if a.data_from:  # the start rows of another database of the source (the first experiment's start state, README
        # §초기 상태): every table of the app's own schema emptied, then that database's rows and sequences put in
        base = json.loads((common.REPO / a.app_json).read_text(encoding="utf-8"))["deploy"].get("base", "public")
        truncate = ("DO $$ DECLARE r record; BEGIN FOR r IN SELECT format('%I.%I', schemaname, tablename) AS t FROM "
                    f"pg_tables WHERE schemaname = '{base}' LOOP EXECUTE 'TRUNCATE ' || r.t || ' RESTART IDENTITY "
                    "CASCADE'; END LOOP; END $$")
        sh("docker", "exec", name, "psql", "-U", "postgres", "-d", tpl, "-qc", truncate)
        add_port_tables(a.source_container, a.data_from, name, tpl, base)
        rows = subprocess.Popen(["docker", "exec", a.source_container, "pg_dump", "-U", "postgres", "-Fc", "--data-only",
                                 "-n", base, a.data_from], stdout=subprocess.PIPE)
        put = subprocess.run(["docker", "exec", "-i", name, "pg_restore", "-U", "postgres", "--data-only",
                              "--disable-triggers", "-d", tpl], stdin=rows.stdout, capture_output=True)
        rows.wait()
        if rows.returncode != 0 or put.returncode != 0:
            raise SystemExit(f"the start rows from {a.data_from} did not go in: {put.stderr.decode()[-400:]}")
    cfg = {"app": a.app, "app_json": str((common.REPO / a.app_json).resolve().relative_to(common.REPO.resolve())), "three": str(Path(a.three).resolve()),
           "port": a.port, "password_file": str(pw_file), "template": tpl, "container": name,
           "examples": a.examples, "now": a.now, "prompt": a.prompt, "state": a.state, "person": a.person,
           "restore_note": restore.stderr.decode()[-300:]}
    common.write_json(app_dir(a.app) / "config.json", cfg)
    print(json.dumps({k: v for k, v in cfg.items() if k != "password_file"}, indent=1))
    return 0


def add_port_tables(source: str, db: str, name: str, tpl: str, base: str) -> list[str]:
    """The tables of `base` that the start state `db` has and the app's own database lacks, defined in `tpl`: the tables
    a port adds (Immich 1.105.1's queue immich.jobs and immich.job_queues), whose rows are part of the start state.
    pg.emit makes such a table only when a version is built, after the start rows went in. Their triggers, grants and
    row-level security policies are left out: they name our app state's functions, views and the users' roles, which
    pg.emit makes again."""
    def tables(container: str, database: str) -> set[str]:
        return set(sh("docker", "exec", container, "psql", "-U", "postgres", "-d", database, "-Atc",
                      f"SELECT tablename FROM pg_tables WHERE schemaname = '{base}'").stdout.decode().split())
    added = sorted(tables(source, db) - tables(name, tpl))
    if not added:
        return []
    ddl = sh("docker", "exec", source, "pg_dump", "-U", "postgres", "-Fc", "--schema-only",
             *[x for t in added for x in ("-t", f'{base}."{t}"')], db).stdout
    sh("docker", "exec", "-i", name, "sh", "-c", "cat > /tmp/bl_port_tables.dump", stdin=ddl)
    listing = sh("docker", "exec", name, "pg_restore", "-l", "/tmp/bl_port_tables.dump").stdout.decode()
    keep = "".join(line + "\n" for line in listing.splitlines()
                   if not any(w in line for w in (" TRIGGER ", " ACL ", " POLICY ", " ROW SECURITY ")))
    sh("docker", "exec", "-i", name, "sh", "-c", "cat > /tmp/bl_port_tables.list", stdin=keep.encode())
    put = sh("docker", "exec", name, "pg_restore", "-U", "postgres", "-d", tpl, "-L", "/tmp/bl_port_tables.list",
             "/tmp/bl_port_tables.dump", check=False)
    sh("docker", "exec", name, "rm", "-f", "/tmp/bl_port_tables.dump", "/tmp/bl_port_tables.list")
    if put.returncode != 0:
        raise SystemExit(f"the tables {added} of {db} were not defined in {tpl}: {put.stderr.decode()[-400:]}")
    print(f"defined the start state's tables the app's database lacks: {added}")
    return added


def down(a: argparse.Namespace) -> int:
    c = config(a.app)
    sh("docker", "rm", "-f", c["container"], check=False)
    print(f"removed {c['container']}")
    return 0


def spots_cmd(a: argparse.Namespace) -> int:
    from exoapp import pg, schema as S  # noqa: PLC0415 - shared/ is on sys.path through bl.real
    backend = backend_for(a.app)
    try:
        clean = load_clean(a.app, backend)
        schema, rules = S.parse(clean.schema), pg.load_rules(json.loads(json.dumps(clean.rules)))
        found = spots.enumerate_spots(clean, schema, rules)
        counts = spots.alloc({t: len(found.get(t, [])) for t in common.SPOT_TYPES})
        ordered = {t: spots.order(found[t], a.app, t, a.seed) for t in found}
        common.write_json(app_dir(a.app) / "spots.json", {"seed": a.seed, "counts": counts, "ordered": ordered,
                                                          "available": {t: len(v) for t, v in found.items()}})
        print(json.dumps({"available": {t: len(v) for t, v in found.items()}, "counts": counts}, indent=1))
    finally:
        backend.close()
    return 0


def candidates_cmd(a: argparse.Namespace) -> int:
    from exoapp import schema as S  # noqa: PLC0415
    from bl import candidates  # noqa: PLC0415
    backend = backend_for(a.app)
    try:
        clean = load_clean(a.app, backend)
        schema = S.parse(clean.schema)
        llm = common.Llm(app_dir(a.app) / "calls.jsonl")
        solver = solver_for(backend, a)
        data = common.read_json(app_dir(a.app) / "spots.json")
        types = a.types.split(",") if a.types else list(data["ordered"])
        ordered = common.without_left_out(data["ordered"], common.refinement(a.app))  # the refined places need none
        todo = [s for t in types for s in ordered.get(t, [])[:a.per_type]]
        if a.workers > 1 and backend.bodies:
            # the harness drains a run's server-side queues with process-wide environment (state_runner.run_unit)
            raise SystemExit("--workers > 1 needs an app without server-side code; this one has some")
        made = candidates.stage2(llm, backend, solver, clean, schema, todo, app_dir(a.app), workers=a.workers)
        print(f"{len(made)} candidates; {llm.count} model calls")
    finally:
        backend.close()
    return 0


def scripted_candidates_cmd(a: argparse.Namespace) -> int:
    """Step 2 for hand-written candidates and a scripted agent (a trial without b200): each entry of the file
    ({"candidate": {...}, "statements": [...], ...}, ScriptedSolver's scripts) run as step 2 runs a candidate, into
    candidates.jsonl; a candidate already there is not run again. The same file is the --scripts of later commands."""
    from bl import candidates  # noqa: PLC0415
    from bl.solver import ScriptedSolver  # noqa: PLC0415
    entries = common.read_json(Path(a.file))
    backend = backend_for(a.app)
    try:
        clean = load_clean(a.app, backend)
        solver = ScriptedSolver(backend, entries)
        path = app_dir(a.app) / "candidates.jsonl"
        have = {r["candidate"]["id"] for r in common.read_jsonl(path)}
        for e in entries:
            if e["candidate"]["id"] in have:
                continue
            rec = candidates.run_candidate(solver, clean, e["candidate"])
            common.append_jsonl(path, rec)
            print(json.dumps({"candidate": e["candidate"]["id"], "status": rec["status"],
                              "outcomes": [s["outcome"] for s in rec["runs"][0].get("outcomes") or []],
                              "check_rows": rec["runs"][0].get("check_rows")}, default=str), flush=True)
    finally:
        backend.close()
    return 0


def first_kept_cmd(a: argparse.Namespace) -> int:
    from bl import candidates  # noqa: PLC0415
    grades = common.read_jsonl(Path(a.grades))
    backend_user = json.loads((common.REPO / config(a.app)["app_json"]).read_text(encoding="utf-8"))["deploy"]["users"][0]
    rows = candidates.from_first_experiment(grades, Path(a.runs), str(backend_user))
    common.write_jsonl(app_dir(a.app) / "first_experiment_kept.jsonl", rows)
    print(f"{len(rows)} of the first experiment's {len(grades)} graded runs: done in their one run, with statements "
          f"-> {app_dir(a.app) / 'first_experiment_kept.jsonl'}")
    return 0


def solve_smoke_cmd(a: argparse.Namespace) -> int:
    """README §요청을 푸는 agent: a few kept candidates solved by b200's agent on the bug-free version, to see the path
    work before a bundle run; nothing it writes is used by the bundle (its runs stay under agent/)."""
    from bl.backend import judge  # noqa: PLC0415
    from bl.candidates import RUN_SEED  # noqa: PLC0415
    serves = fake = None
    if a.fake_model:  # the harness's whole path with a scripted stand-in for the model (bl/fake_model.py), no GPU
        from bl.fake_model import FakeModel  # noqa: PLC0415
        from bl.solver import read_scripts  # noqa: PLC0415
        import common as harness_common  # noqa: PLC0415 - story_success/harness/common.py (MODEL)
        fake = FakeModel(read_scripts(Path(a.fake_model)), app_dir(a.app) / "fake-endpoints", harness_common.MODEL)
        a.state = str(fake.state)
    if a.serve:
        import driver  # noqa: PLC0415 - the first experiment's serve jobs (story_success/harness)
        folder = app_dir(a.app) / "serves" / a.serve
        folder.mkdir(parents=True, exist_ok=True)
        serves = driver.Serves(a.serve, folder, driver.Log(folder / "serves.log"))
        serves.submit(1, time.time() + a.minutes * 60, serves.stage(), 32)
        serves.manager_up()
        a.state = str(serves.state)
    backend = backend_for(a.app)
    try:
        if serves is not None:
            deadline = time.time() + a.wait * 60
            while not serves.healthy():
                if time.time() > deadline:
                    raise SystemExit(f"no healthy endpoint after {a.wait} minutes (serve tag {a.serve})")
                time.sleep(30)
        solver = solver_for(backend, a)
        if solver is None:
            raise SystemExit("no endpoints.py state folder: give --state DIR or --serve TAG")
        clean = load_clean(a.app, backend)
        source = Path(a.candidates) if a.candidates else app_dir(a.app) / "candidates.jsonl"
        kept = [r for r in common.read_jsonl(source) if r["status"] == "kept"][:a.n]
        from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:  # as step 2's workers run them
            runs = list(pool.map(lambda rec: solver.solve(clean, rec["candidate"], RUN_SEED), kept))
        for rec, run in zip(kept, runs):
            print(json.dumps({"candidate": rec["candidate"]["id"], "done": judge(rec["candidate"], run),
                              "ended": run.get("ended"), "steps": run.get("steps"),
                              "statements": run.get("statements"), "run": run.get("run")}), flush=True)
        print(f"{len(kept)} runs, {a.workers} at a time, in {time.time() - t0:.0f} s")
        if a.recompose and kept:  # the process's recompose agent (solver.agent): its statements on a copy, relayed
            c = kept[0]["candidate"]
            db = backend._new_db(backend._start_db(clean, None), "rc")
            schema, _ = backend.spec_of(clean)
            backend.RT.prepare_copy(backend.cluster, db, schema, backend.users)
            backend._clock(db, c["now"])
            iface = backend._iface(clean, db, c["user"])
            try:
                answer = solver.agent(clean)({"request": c["request"], "documentation": None, "execute": iface.execute,
                                              "user": c["user"], "at": c["now"], "run": 0})
                print(json.dumps({"recompose": c["id"], "answer": answer,
                                  "sent": [(x.get("sql"), x.get("error")) for x in iface.calls]}, default=str))
            finally:
                iface.close()
    finally:
        backend.close()
        if serves is not None:
            serves.down()
        if fake is not None:
            print(f"the stand-in model answered {fake.calls} calls")
            fake.stop()
    return 0


def bundle_cmd(a: argparse.Namespace) -> int:
    from bl import bundle  # noqa: PLC0415
    backend = backend_for(a.app)
    try:
        clean = load_clean(a.app, backend)
        llm = common.Llm(app_dir(a.app) / "calls.jsonl")
        data = common.read_json(app_dir(a.app) / "spots.json")
        ctx = bundle.Ctx.load(app=a.app, out=app_dir(a.app), backend=backend, solver=solver_for(backend, a), llm=llm,
                              clean=clean, seed=data["seed"], log=app_dir(a.app) / "calls.jsonl",
                              left_out=common.refinement(a.app), schema_op=a.schema_op, conc_way=a.conc_way)
        only = set(a.types.split(",")) if a.types else None
        ordered = data["ordered"]
        if a.spot:  # one spot of each named type (a trial of one place)
            ordered = {t: [s for s in lst if s["id"] == a.spot] for t, lst in ordered.items()}
        bugs = bundle.build(ctx, ordered, data["counts"] if not a.count else {t: a.count for t in common.TYPES}, only)
        print(json.dumps([{k: b[k] for k in ("id", "type", "spot", "report_shape")} for b in bugs], indent=1))
        print(f"{llm.count} model calls (not counting the app builder's)")
    finally:
        backend.close()
    return 0


def rerun_allowed(a: argparse.Namespace) -> bool:
    """Whether the process may call server-side code again with its recorded input: it repeats what that code does
    outside the app. On by default: the experiment's apps send nothing out of casablanca (README §debugging process);
    an app's config.json can say `"rerun_server_code": false`."""
    return bool(a.rerun_server_code or config(a.app).get("rerun_server_code", True))


def root_of(a: argparse.Namespace) -> Path:
    """Where a command's bugs/ and sessions/ are: OUT/APP, or with --under DIR the folder OUT/APP/DIR (a trial's: the
    trial's bugs are for shaping the process and are not measured, README §타당성 위협)."""
    return app_dir(a.app) / a.under if getattr(a, "under", None) else app_dir(a.app)


def work_dir(app: str, bug: str, condition: str, rep: int, root: Path | None = None) -> Path:
    return (root or app_dir(app)) / "sessions" / f"{bug}.{condition}.{rep}"


def retrace_cmd(a: argparse.Namespace) -> int:
    """A bug's trace and its kept databases made again from the bug's folder, as bundle.finish made them: for a bug
    whose databases are gone with the app's PostgreSQL container (bundle.remake, which says what older bugs are made
    again from)."""
    from bl import bundle  # noqa: PLC0415
    backend = backend_for(a.app)
    try:
        out = bundle.remake(backend, root_of(a) / "bugs" / a.bug, clean=load_clean(a.app, backend), out=app_dir(a.app),
                            log=root_of(a) / "calls.jsonl")
    finally:
        backend.close()
    print(json.dumps(out))
    return 0


def code_cmd(a: argparse.Namespace) -> int:
    bug_dir = root_of(a) / "bugs" / a.bug
    run_dir = work_dir(a.app, a.bug, a.condition, a.rep, root_of(a))
    work = run_dir / "work"
    report = common.read_json(bug_dir / "report.json")
    key = common.read_json(bug_dir / "bug.json")
    trace_file = diag = None
    t_process = 0.0
    if a.condition == "trace":
        trace_file = Path(a.trace) if a.trace else bug_dir / "trace.jsonl"  # the server's trace made with the bug
    else:
        diag = Path(a.diagnosis) if a.diagnosis else None
        if diag is None and a.fake:
            diag = run_dir / "fake_diagnosis.json"
            tr.fake_diagnosis(diag, report, key)
        elif diag is None:  # the debugging process's own diagnosis, made now from the trace and the kept database
            from bl import process  # noqa: PLC0415
            run_dir.mkdir(parents=True, exist_ok=True)
            diag = run_dir / "diagnosis.json"
            pb = backend_for(a.app)
            try:
                info = process.diagnose_for(pb, bug_dir, Version.load(bug_dir / "version"), diag,
                                            solver=solver_for(pb, a), rerun_server_code=rerun_allowed(a))
            finally:
                pb.close()
            t_process = info["seconds"]
            common.write_json(run_dir / "process.json", {"seconds": t_process, "calls": info["calls"],
                                                          "model_calls": info["model_calls"], "found": info["found"]})
            print("diagnosis:", json.dumps({k: info[k] for k in ("seconds", "calls", "found", "kind", "place")}))
            if a.no_session:  # the diagnosis alone (a trial of the process on a bug)
                key_place = key.get("place") or key.get("spot")
                print(json.dumps({"bug": key["type"], "place": key_place, "diagnosis_right":
                                  bool(info["found"] and info["kind"] in (key["type"], tr.TYPE_ID.get(key["type"]))
                                       and (key["type"] in ("agent planning", "concurrency")
                                            or grade.norm_spot(info["place"]) == grade.norm_spot(key_place)))}))
                return 0
    run_dir.mkdir(parents=True, exist_ok=True)
    common.write_json(run_dir / "process_report.json",  # what the debugging process is given for this report
                      tr.report_for_process(report, bug_dir / "trace.jsonl"))
    ag.prepare(work, bug_dir, a.condition, trace_file=trace_file, diagnosis_file=diag)
    backend = backend_for(a.app)
    sock = Path(tempfile.mkdtemp(prefix="bl-"))
    try:
        bug_version = Version.load(bug_dir / "version")
        rows = common.read_jsonl(bug_dir / "reference.jsonl")
        daemon = ag.Daemon(backend, bug_version, work, report, rows, sock)
        rec = ag.run_session(work, run_dir, a.condition, daemon, python_home=PYTHON_HOME, effort=a.effort)
        if a.condition == "trace" or a.fake or a.diagnosis:
            common.write_json(run_dir / "process.json", {"seconds": t_process, "fake": bool(a.fake)})
        print(json.dumps({k: rec[k] for k in ("elapsed_seconds", "timed_out", "tool_calls", "turns", "cost_usd",
                                              "daemon_calls")}, indent=1))
    finally:
        backend.close()
        shutil.rmtree(sock, ignore_errors=True)
    return 0


def grade_cmd(a: argparse.Namespace) -> int:
    backend = backend_for(a.app)
    try:
        solver = solver_for(backend, a)
        row = grade.grade_run(backend, solver, root_of(a) / "bugs" / a.bug,
                              work_dir(a.app, a.bug, a.condition, a.rep, root_of(a)), condition=a.condition, rep=a.rep,
                              log=root_of(a) / "calls.jsonl")
        print(json.dumps(row, indent=1))
    finally:
        backend.close()
    return 0


def analyze_cmd(a: argparse.Namespace) -> int:
    rows = []
    for app in a.apps:
        for p in sorted((app_dir(app) / "sessions").glob("*/grade.json")):
            rows.append(common.read_json(p))
    text = analyze.render(analyze.summarize(rows))
    print(text)
    common.write_json(common.OUT / "analysis.json", analyze.summarize(rows))
    (common.OUT / "results.table.md").write_text(text, encoding="utf-8")
    return 0


def repro(a: argparse.Namespace) -> int:
    """Principle 6 on what a run left: every bug's version still hashes to what its bug.json says; the spots and their
    order come out the same when made again; each session's record names the code, CLI, models and plan; every model call
    in calls.jsonl names a model and an effort."""
    problems = []
    for bug_json in sorted((app_dir(a.app) / "bugs").glob("*/bug.json")):
        bug = common.read_json(bug_json)
        v = Version.load(bug_json.parent / "version")
        if v.digest() != bug["version_digest"]:
            problems.append(f"{bug['id']}: the version's files changed after the bug was made")
    for s in sorted((app_dir(a.app) / "sessions").glob("*/session.json")):
        rec = common.read_json(s)
        prov = rec.get("provenance") or {}
        for need in ("commit", "claude_version", "plan"):
            if not prov.get(need):
                problems.append(f"{s.parent.name}: no {need} in the record")
        if (prov.get("plan") or {}).get("uncommitted"):
            problems.append(f"{s.parent.name}: a plan document had uncommitted changes")
        if rec.get("model") != common.MODEL or rec.get("effort") not in common.CODING_EFFORTS:
            problems.append(f"{s.parent.name}: the model differs from common.py, or the record names no effort")
    for row in common.read_jsonl(app_dir(a.app) / "calls.jsonl"):
        if not row.get("model") or not row.get("effort"):
            problems.append(f"a call without model or effort: {row.get('call')}")
    sp = app_dir(a.app) / "spots.json"
    if sp.exists():
        data = common.read_json(sp)
        for t, lst in data["ordered"].items():
            again = spots.order(lst, a.app, t, data["seed"])
            if [s["id"] for s in again] != [s["id"] for s in lst]:
                problems.append(f"spots of {t} do not come out in the same order")
    print("\n".join(problems) if problems else "reproducible: versions, spot orders, records and calls check out")
    return 1 if problems else 0


def trial(a: argparse.Namespace) -> int:
    from bl import trial as T  # noqa: PLC0415
    return T.run(a)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest")
    s = sub.add_parser("init")
    s.add_argument("app")
    s.add_argument("--app-json", required=True)
    s.add_argument("--three", required=True)
    s.add_argument("--source-container", required=True)
    s.add_argument("--source-db", required=True)
    s.add_argument("--examples")
    s.add_argument("--now", default="2026-01-05T10:00:00")
    s.add_argument("--port", type=int, default=55471)
    s.add_argument("--prompt", default=None, help="the first experiment's prompt for the user's agent")
    s.add_argument("--state", default=None, help="the folder of b200's model endpoints")
    s.add_argument("--container", help="the container's name (default sp128-pipe-db-APP)")
    s.add_argument("--person", help="the person the prompt names (the first experiment's manifest's `person`)")
    s.add_argument("--data-from", help="a database of the source container whose rows of the app's own schema are "
                                       "the start state (the first experiment's start database)")
    s.add_argument("--image", default="postgres:16", help="the PostgreSQL image of the container (an app whose tables "
                                                          "need an extension: the source container's image)")
    s.add_argument("--pg-option", action="append", default=[], help="a server setting the container starts with, "
                                                                     "KEY=VALUE (repeatable; the source's -c settings)")
    s = sub.add_parser("down")
    s.add_argument("app")
    s = sub.add_parser("spots")
    s.add_argument("app")
    s.add_argument("--seed", type=int, default=1)
    s = sub.add_parser("candidates")
    s.add_argument("app")
    s.add_argument("--types")
    s.add_argument("--per-type", type=int, default=8)
    s.add_argument("--scripts")
    s.add_argument("--workers", type=int, default=1, help="spots at once (b200's agent runs at once)")
    s = sub.add_parser("scripted-candidates")
    s.add_argument("app")
    s.add_argument("--file", required=True, help="hand-written candidates with their scripts (a trial)")
    s = sub.add_parser("first-kept")
    s.add_argument("app")
    s.add_argument("--grades", required=True, help="the first experiment's grades.jsonl of condition c2")
    s.add_argument("--runs", required=True, help="the folder of those runs (<cid>/seed100/run.json)")
    s = sub.add_parser("solve-smoke")
    s.add_argument("app")
    s.add_argument("--n", type=int, default=3)
    s.add_argument("--state", help="endpoints.py's state folder of serve jobs already up")
    s.add_argument("--serve", help="a serve tag of our own: one serve job submitted, brought down after")
    s.add_argument("--minutes", type=int, default=60, help="the serve job's ETA")
    s.add_argument("--wait", type=int, default=120, help="minutes to wait for the serve job's endpoint")
    s.add_argument("--fake-model", help="a scripts file (ScriptedSolver's format): a stand-in model answers instead "
                                        "of b200 (bl/fake_model.py), to try the path without a GPU")
    s.add_argument("--candidates", help="a candidates.jsonl to take the kept candidates from (default: the app's)")
    s.add_argument("--recompose", action="store_true", help="also the process's recompose agent once, on a copy")
    s.add_argument("--workers", type=int, default=1, help="runs at once")
    s = sub.add_parser("bundle")
    s.add_argument("app")
    s.add_argument("--types")
    s.add_argument("--scripts")
    s.add_argument("--count", type=int, help="bugs per type instead of the table's counts (a trial)")
    s.add_argument("--spot", help="only this spot (its id) of each type (a trial)")
    s.add_argument("--schema-op", choices=("remove column", "turn round who fills it"),
                   help="a state schema bug's change (default: drawn by the seed, bl/inject.py schema_bug)")
    s.add_argument("--conc-way", choices=common.CONCURRENCY_WAYS, default="cancel",
                   help="how a concurrency bug is put in (common.CONCURRENCY_WAYS; README step 3)")
    s = sub.add_parser("code")
    s.add_argument("app")
    s.add_argument("bug")
    s.add_argument("condition", choices=ag.CONDITIONS)
    s.add_argument("--rep", type=int, default=0)
    s.add_argument("--trace")
    s.add_argument("--diagnosis")
    s.add_argument("--fake", action="store_true", help="the stand-in diagnosis (a trial of the plumbing)")
    s.add_argument("--scripts", help="the user's agent as a file of statements per request (no b200): ScriptedSolver")
    s.add_argument("--trial-scripts", action="store_true", help="the user's agent as the trial scripts it (bl/trial.py)")
    s.add_argument("--under", help="the bug and its sessions are under OUT/APP/UNDER (a trial's folder)")
    s.add_argument("--rerun-server-code", action="store_true")
    s.add_argument("--no-session", action="store_true", help="process: stop after the diagnosis (a trial)")
    s.add_argument("--effort", choices=common.CODING_EFFORTS, default=common.CODING_EFFORT,
                   help="the coding agent's effort (default: the design's, common.CODING_EFFORT)")
    s = sub.add_parser("grade")
    s.add_argument("app")
    s.add_argument("bug")
    s.add_argument("condition", choices=ag.CONDITIONS)
    s.add_argument("--rep", type=int, default=0)
    s.add_argument("--scripts")
    s.add_argument("--trial-scripts", action="store_true")
    s.add_argument("--under")
    s = sub.add_parser("retrace")
    s.add_argument("app")
    s.add_argument("bug")
    s.add_argument("--under")
    s = sub.add_parser("analyze")
    s.add_argument("apps", nargs="+")
    s = sub.add_parser("repro")
    s.add_argument("app")
    s = sub.add_parser("trial")
    s.add_argument("app")
    s.add_argument("--limit", type=int, default=600, help="seconds a trial session may run")
    for name in ("candidates", "bundle", "code", "grade"):
        sub.choices[name].add_argument("--state", help="endpoints.py's state folder for b200's agent (default: "
                                                       "config.json's state)")
    a = ap.parse_args(argv)
    return {"selftest": selftest, "init": init, "down": down, "spots": spots_cmd, "candidates": candidates_cmd,
            "scripted-candidates": scripted_candidates_cmd, "first-kept": first_kept_cmd, "solve-smoke": solve_smoke_cmd, "bundle": bundle_cmd, "code": code_cmd, "grade": grade_cmd, "retrace": retrace_cmd, "analyze": analyze_cmd,
            "repro": repro, "trial": trial}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
