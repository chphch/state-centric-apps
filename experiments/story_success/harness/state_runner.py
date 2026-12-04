"""Agent runs on a state-centric app (../README.md §조건 2, 3): each run on a fresh copy of the condition's start
database, with our server over that copy and the agent's code in the sandbox (sandbox.py, worker.py). Run it on
casablanca, with endpoints.py running. Standard library and psycopg (casablanca's python3).

    python3 -I state_runner.py start  --app-json A --three DIR --template DB --start DB --now ISO
    python3 -I state_runner.py run    --app-json A --three DIR --start DB --requests JSONL --prompt FILE --out DIR
                                      [--seeds 100 101 102] [--workers N] [--only CID ...] [--max-steps 40]

`start` makes the start database: a copy of the app's template with our app state built over it (runtime_tester's
build_port: pg.emit(create=False), the users' login roles, the clock stopped at --now). For a port the template is the
app's database with the initial state in it; the same template, without our app state, is what the API condition's
instances copy (api_runner.py), so the two conditions start from the same rows.

`run` takes A's deploy settings (cluster, users, base, owner, bodies) and step 3's files in --three (schema.md,
rules.compiled.json: the pair step 2 checked and step 3 deployed). For every request and seed whose run.json is not
there yet, in its own process:
  1. copy --start to a new database (one copy at a time: PostgreSQL copies a template nobody else is copying from) and
     give the copy what CREATE DATABASE does not copy (runtime_tester.prepare_copy);
  2. register the run with the outside-service stand-in (standin.py register: when it is up, and always when
     STANDIN_REQUIRED=1) and start our server (exoapp/server.py) over the copy, on a free port of 127.0.0.1, with a
     token made for this run alone and A's server-side bodies, whose calls to outside services go to the stand-in as
     this run (exoapp/outside.py; without a registration they fail closed); its configuration and token stay in a
     private folder, not in the run's;
  3. write the run's spec (the prompt with the request in it, the state documentation as step 3 makes it, the
     server's address and token, the model) and run worker.py in the sandbox;
  4. stop the server, run what the run left in the queues (runtime_tester.drain_queues, as the same run to the
     stand-in), capture the end state against the start database (capture.py), drop the copy and end the run's
     registration.
The run's folder (<out>/<cid>/seed<n>/) keeps spec.json (the token taken out), run.json, worker.log, server.jsonl,
end/, harness.json (the steps' times, the database, the code's commit, the prompt's and documentation's sha256,
whether the stand-in was registered) and standin.jsonl (every call the stand-in received for the run).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1] / "shared"
sys.path[:0] = [str(SHARED / "app_builder"), str(SHARED), str(HERE)]
import capture  # noqa: E402
import common  # noqa: E402
import endpoints  # noqa: E402
import sandbox  # noqa: E402
import standin  # noqa: E402

RUN_TIMEOUT = 4 * 3600  # seconds one sandboxed run may take before it is stopped
SERVE = ("import json, sys; sys.path.insert(0, sys.argv[1]); from exoapp import server; "
         "server.serve(json.load(open(sys.argv[2])))")


copy_lock = common.copy_lock


class App:
    """A's deploy settings and step 3's files, and the cluster they name."""

    def __init__(self, app_json: Path, three: Path):
        import runtime_tester as RT  # noqa: PLC0415
        from exoapp import pg, schema as S  # noqa: PLC0415
        self.home = app_json.resolve().parent
        self.d = json.loads(app_json.read_text(encoding="utf-8"))
        dep = self.d["deploy"]
        self.schema_path, self.rules_path = three / "schema.md", three / "rules.compiled.json"
        self.schema = S.load(self.schema_path)
        self.rules = pg.load_rules(self.rules_path)
        self.prefix, self.title = self.d["prefix"], self.d.get("title") or self.d["name"]
        self.what = self.d.get("what") or self.title
        self.base, self.owner = dep.get("base", "public"), dep["owner"]
        self.user = str(dep["users"][0])
        self.device_wait = dep.get("device_wait", 10)
        self.bodies = (self.home / dep["bodies"]) if dep.get("bodies") else None
        password = Path(os.path.expanduser(dep["cluster"]["password_file"])).read_text().strip()
        admin = f"host=127.0.0.1 port={dep['cluster']['port']} user=postgres password={password} dbname=postgres"
        self.cluster = RT.Cluster(admin, user_password=RT.users_password(password))

    def documentation(self, db: str) -> dict[str, Any]:
        """The state documentation as the agent reads it a table at a time: agent_description's usage paragraph (with
        the SQL functions and skills) and each table's section, with the SQL types the database has (as deploy.py
        gives them)."""
        from exoapp import agent_description as AD  # noqa: PLC0415
        import deploy  # noqa: PLC0415
        with self.cluster.connect(db) as c:
            types = deploy.column_types(c, self.prefix)
        usage = "\n".join(AD.usage(self.schema, typed=bool(types)))
        functions = [i for i in self.schema.app_code if i.side == "sql"]
        if functions:
            usage += "\n\nSQL functions you may call in a statement:\n" + "\n".join(
                f"- `{i.name}({', '.join(i.args or [])})`: {i.text.clean}" for i in functions)
        if self.schema.skills:
            usage += "\n\nSkills (steps saved from earlier requests):\n" + "\n".join(
                f"- `{k.name}({', '.join(k.args)})`: {k.text.clean}" for k in self.schema.skills)
        tables = [{"name": t.qualified,
                   "summary": t.one_line.clean if t.one_line is not None and t.one_line.clean else "",
                   "doc": "\n".join(AD.table_section(self.schema, t, self.rules, types.get(t.name)))}
                  for t in self.schema.tables]
        return {"usage": usage, "tables": tables}


def make_start(app: App, template: str, start: str, now: dt.datetime) -> None:
    import runtime_tester as RT  # noqa: PLC0415
    app.cluster.drop(start)
    app.cluster.copy(template, start)
    RT.build_port(app.cluster, start, app.schema, app.rules, base=app.base, owner=app.owner, users=[app.user],
                  now=now)
    print(f"start database {start}: {template} with our app state, the clock at {now.isoformat()}")


def start_hashes(app: App, start: str, out: Path) -> dict[str, Any]:
    path = out / f"start.{start}.tables.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    hashes = capture.table_hashes(app.cluster, start, app.base)
    out.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(hashes, indent=1) + "\n", encoding="utf-8")
    return hashes


def wait_health(url: str, proc: subprocess.Popen, seconds: float = 90) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"our server exited with {proc.returncode} before it answered")
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=5):
                return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError(f"our server did not answer /health in {seconds:.0f} s")


def _device_standin(url: str, token: str, stop: threading.Event) -> None:
    """The device stand-in: fetches the runtime changes of the user's COMMITs and answers each as applied."""
    auth = {"Authorization": f"Bearer {token}"}
    while not stop.is_set():
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{url}/device/next?wait=2", headers=auth),
                                        timeout=10) as r:
                if r.status != 200:
                    continue
                batch = json.loads(r.read())
            body = json.dumps({"id": batch["id"], "applied": True, "reason": None}).encode()
            urllib.request.urlopen(urllib.request.Request(
                f"{url}/device/answer", data=body, method="POST",
                headers={**auth, "Content-Type": "application/json"}), timeout=10).close()
        except Exception:  # noqa: BLE001 - a dropped poll is tried again until the run ends
            stop.wait(0.2)


def run_unit(app_json: Path, three: Path, start: str, request: dict[str, Any], seed: int, prompt_file: Path,
             out: Path, state: Path, max_steps: int, zone_text: str, title: str | None = None,
             what: str | None = None) -> str:
    """One run. `title` and `what`, when given, are the app's name and description the agent reads in place of
    app.json's: driver.py gives every condition of an app the same ones (../README.md §세 조건이 같게 받는 것)."""
    import runtime_tester as RT  # noqa: PLC0415
    from exoapp import server as SRV, server_worker  # noqa: PLC0415
    app = App(app_json, three)
    app.title, app.what = title or app.title, what or app.what
    run_dir = out / request["cid"] / f"seed{seed}"
    if (run_dir / "run.json").exists():
        return f"[state] {request['cid']} seed{seed}: already run"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    (run_dir / "end").mkdir()
    times: dict[str, float] = {}
    t0 = time.time()
    db = f"ss_{app.prefix}_{uuid.uuid4().hex[:10]}"
    hashes = start_hashes(app, start, out)
    priv = Path(tempfile.mkdtemp(prefix="ss-server-"))
    os.chmod(priv, 0o700)
    proc: subprocess.Popen | None = None
    rc = None
    reg = None
    device_stop = threading.Event()
    try:
        reg = standin.register(run_dir, app.prefix, out.name, request["cid"], seed)
        with copy_lock(out):
            app.cluster.copy(start, db)
        RT.prepare_copy(app.cluster, db, app.schema, [app.user])
        times["copy"] = round(time.time() - t0, 2)
        token = secrets.token_urlsafe(24)
        # the user's device, stood in for by one that applies every runtime change it is handed, as step 4's
        # (test_agent.CopyServer auto_device): without it a COMMIT that changes a runtime table waited device_wait and
        # was rolled back as "the device did not answer" (../../../REQUIREMENTS.md §평가 1a, @user 2026-12-04)
        device_token = secrets.token_urlsafe(24)
        (priv / "tokens.json").write_text(json.dumps({"agent": {SRV.token_hash(token): app.user},
                                                      "device": {SRV.token_hash(device_token): app.user}}))
        port = common.free_port()
        (run_dir / "server").mkdir()
        conf = {"app": app.prefix, "listen": "127.0.0.1", "port": port,
                "db": {"admin": app.cluster.admin, "dbname": db, "user_password": app.cluster.user_password},
                "schema": str(app.schema_path), "rules": str(app.rules_path), "tokens": str(priv / "tokens.json"),
                "device_wait": app.device_wait, "idle": 3600, "bodies": str(app.bodies) if app.bodies else None,
                "worker": {"base": app.base, "role": app.owner}, "run_dir": str(run_dir / "server"),
                "log": str(run_dir / "server.jsonl")}
        (priv / "server.json").write_text(json.dumps(conf))
        os.chmod(priv / "server.json", 0o600)
        t1 = time.time()
        server_env = {k: v for k, v in os.environ.items() if k not in standin.ENV_KEYS} | standin.env(reg)
        with open(run_dir / "server.console.log", "ab") as log:
            proc = subprocess.Popen([sys.executable, "-I", "-c", SERVE, str(SHARED), str(priv / "server.json")],
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=server_env)
        url = f"http://127.0.0.1:{port}"
        wait_health(url, proc)
        device = threading.Thread(target=_device_standin, args=(url, device_token, device_stop), daemon=True)
        device.start()
        times["server"] = round(time.time() - t1, 2)
        docs = app.documentation(db)
        now = dt.datetime.fromisoformat(request["now"])
        prompt = common.prompt(prompt_file, request, app=app.prefix, app_title=app.title, zone_text=zone_text,
                               interface_usage=docs["usage"])
        run_id = f"{app.prefix}/{request['cid']}/seed{seed}"
        spec = {"run_id": run_id, "kind": "sql", "prompt": prompt, "now": now.isoformat(),
                "zone": request["zone"], "seed": seed, "max_steps": max_steps,
                "model": {"state": "/state/endpoints.json", "name": common.MODEL}, "app": app.prefix,
                "app_description": app.what, "server": {"url": url, "token": token}, "documentation": docs}
        (run_dir / "spec.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
        os.chmod(run_dir / "spec.json", 0o600)
        t2 = time.time()
        rc = sandbox.run_worker(common.code_dir(), run_dir, state, RUN_TIMEOUT, name=f"ss-run-{db[-10:]}")
        times["agent"] = round(time.time() - t2, 2)
        t3 = time.time()
        proc.terminate()
        proc.wait(timeout=60)
        if app.bodies:
            os.environ["EXOAPP_RUN_DIR"] = str(run_dir / "server")
            standin.set_env(reg)  # the bodies run here call out to the stand-in as this run
            bindings = server_worker.bind(app.schema, server_worker.load_bodies(app.bodies))
            drained = RT.drain_queues(app.cluster, db, app.schema, bindings, base=app.base, owner=app.owner)
            (run_dir / "drained.json").write_text(json.dumps(drained, indent=1, default=str))
        times["drain"] = round(time.time() - t3, 2)
        t4 = time.time()
        summary = capture.capture(app.cluster, db, app.base, hashes, run_dir / "end")
        times["capture"] = round(time.time() - t4, 2)
        spec["server"]["token"] = "(taken out after the run)"
        (run_dir / "spec.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
        commit = common.commit()
        harness = {"db": db, "start": start, "port": port, "worker_rc": rc, "times": times,
                   "overhead_seconds": round(time.time() - t0 - times.get("agent", 0), 2), "commit": commit,
                   "prompt_sha256": common.sha256(prompt),
                   "documentation_sha256": common.sha256(json.dumps(docs, sort_keys=True)),
                   "changed_tables": summary["changed"], "standin": {"registered": reg is not None},
                   "device_standin": True}
        (run_dir / "harness.json").write_text(json.dumps(harness, indent=1) + "\n")
        ran = json.loads((run_dir / "run.json").read_text()) if (run_dir / "run.json").exists() else None
        if ran is None:
            return f"[state] {request['cid']} seed{seed}: no run.json (worker exit {rc}); run it again"
        return (f"[state] {request['cid']} seed{seed}: steps {ran['steps']}, completed {ran['completed']}, "
                f"answer {str(ran['answer'])[:60]!r}, changed {summary['changed']}, times {times}")
    finally:
        device_stop.set()
        if proc is not None and proc.poll() is None:
            proc.kill()
        standin.release(reg)
        standin.set_env(None)
        app.cluster.drop(db)
        shutil.rmtree(priv, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("start", "run"):
        s = sub.add_parser(name)
        s.add_argument("--app-json", type=Path, required=True)
        s.add_argument("--three", type=Path, required=True, help="step 3's run folder (schema.md, rules.compiled.json)")
        s.add_argument("--start", required=True, help="the start database")
    s = sub.choices["start"]
    s.add_argument("--template", required=True)
    s.add_argument("--now", required=True, help="the clock of every run, ISO 8601 with its offset")
    s = sub.choices["run"]
    s.add_argument("--requests", type=Path, required=True, help="JSONL: cid, request, now, zone, zone_text, name")
    s.add_argument("--prompt", type=Path, required=True)
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--state", type=Path, default=endpoints.STATE)
    s.add_argument("--seeds", type=int, nargs="+", default=[100, 101, 102])
    s.add_argument("--workers", type=int, help="runs at a time (default: common.default_workers, RUNS_PER_GPU for "
                                               "each healthy endpoint)")
    s.add_argument("--only", nargs="+")
    s.add_argument("--max-steps", type=int, default=40)
    a = ap.parse_args(argv)
    if a.cmd == "start":
        make_start(App(a.app_json, a.three), a.template, a.start, dt.datetime.fromisoformat(a.now))
        return 0
    sandbox.ensure_image()
    requests = [json.loads(x) for x in a.requests.read_text(encoding="utf-8").splitlines() if x.strip()]
    units = [(r, s) for r in requests for s in a.seeds if not a.only or r["cid"] in a.only]
    start_hashes(App(a.app_json, a.three), a.start, a.out)  # before any copy is made from the start database
    kw = dict(app_json=a.app_json.resolve(), three=a.three.resolve(), start=a.start, prompt_file=a.prompt.resolve(),
              out=a.out.resolve(), state=a.state.resolve(), max_steps=a.max_steps)
    with ProcessPoolExecutor(max_workers=max(1, a.workers or common.default_workers(a.state))) as pool:
        futures = [pool.submit(run_unit, request=r, seed=s, zone_text=r.get("zone_text") or r["zone"], **kw)
                   for r, s in units]
        for f in as_completed(futures):
            try:
                print(f.result(), flush=True)
            except Exception as e:  # noqa: BLE001 - one run's failure is reported; the others go on
                print(f"[state] a run failed: {type(e).__name__}: {e}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
