"""Agent runs through the original app's API (../README.md §조건 1): each run on a warm instance of the half-way
release (pools.py) whose database was just made again from the condition's start database, with the agent's code in
the sandbox (sandbox.py, worker.py) calling one function per operation of the release's API description
(api_functions.py). Run it on casablanca, with endpoints.py running. Standard library and psycopg.

    python3 -I api_runner.py stack-up   --app wger --release 2.0
    python3 -I api_runner.py snapshot   --app wger --release 2.0 --name DB          a template from the stack (tests)
    python3 -I api_runner.py pool-up    --app wger --release 2.0 --template DB --now ISO --size N --out DIR
    python3 -I api_runner.py run        --out DIR --operations OPS.jsonl --requests JSONL --prompt FILE
                                        [--seeds 100 101 102] [--workers N] [--only CID ...] [--max-steps 40]
    python3 -I api_runner.py pool-down  --out DIR
    python3 -I api_runner.py stack-down --app wger --release 2.0

`pool-up` hashes --template's tables (the same rows the state-centric condition's start database is built on,
state_runner.py start), then starts N instances over copies of it and writes DIR/pool.json; the hashes come first, as
a pool may close the template to connections while it is up (pools.py, ListenBrainz). `run` takes every request and
seed whose run.json is not there yet, each in its own process:
  1. lease a free instance (a lock file per instance under DIR), make its database again from the template (one copy
     at a time, under the lock the runner passes), make what the app keeps outside the database as the template's
     again, and audit it (pools.py: the canary read, and what the app keeps outside its database);
  2. write the run's spec (the prompt with the request in it, the functions, the instance's address and the person's
     credential, the model) and run worker.py in the sandbox;
  3. settle the app (pools.py: its background jobs or queued writes done), capture the end state against the
     template (capture.py), with what the app keeps outside its database as tables of the port beside it
     (pools.py extra_tables, end/extra.json), then give the instance back. A settle that times out is kept in
     harness.json (settle_error) and the end state is captured as it is.
The run's folder (<out>/<cid>/seed<n>/) keeps spec.json (the credential taken out), run.json, worker.log, end/ and
harness.json (the steps' times, the instance, the code's commit, the prompt's and the functions' sha256).
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import api_functions  # noqa: E402
import capture  # noqa: E402
import common  # noqa: E402
import endpoints  # noqa: E402
import pools  # noqa: E402
import sandbox  # noqa: E402

RUN_TIMEOUT = 4 * 3600
LEASE_WAIT = 3600  # seconds a run waits for a free instance before it gives up


class lease:
    """One instance for one run at a time, across the runs' processes: the first instance whose lock file is free."""

    def __init__(self, out: Path, instances: list[dict[str, Any]]):
        self.out, self.instances = out, instances

    def __enter__(self) -> dict[str, Any]:
        deadline = time.monotonic() + LEASE_WAIT
        while True:
            for inst in self.instances:
                f = open(self.out / f".lease.{inst['name']}.lock", "a")
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    f.close()
                    continue
                self.f = f
                return inst
            if time.monotonic() > deadline:
                raise TimeoutError(f"no instance was free for {LEASE_WAIT} s")
            time.sleep(1)

    def __exit__(self, *exc):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def template_hashes(pool: Any, template: str, out: Path) -> dict[str, Any]:
    path = out / f"start.{template}.tables.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    hashes = capture.table_hashes(pool.cluster(), template, pool.base_schema)
    path.write_text(json.dumps(hashes, indent=1) + "\n", encoding="utf-8")
    return hashes


def run_unit(out: Path, request: dict[str, Any], seed: int, prompt_file: Path, functions: dict[str, Any],
             state: Path, max_steps: int) -> str:
    meta = json.loads((out / "pool.json").read_text(encoding="utf-8"))
    pool = pools.pool_for(meta["app"], meta["release"])
    run_dir = out / request["cid"] / f"seed{seed}"
    if (run_dir / "run.json").exists():
        return f"[api] {request['cid']} seed{seed}: already run"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    (run_dir / "end").mkdir()
    times: dict[str, float] = {}
    now = dt.datetime.fromisoformat(meta["now"])
    t0 = time.time()
    hashes = json.loads((out / f"start.{meta['template']}.tables.json").read_text(encoding="utf-8"))
    with lease(out, meta["instances"]) as inst:
        times["lease"] = round(time.time() - t0, 2)
        t1 = time.time()
        # the pool copies the template under the lock (one copy at a time, as state_runner.py makes them) and makes
        # the rest of the instance again outside it
        pool.reset(inst, meta["template"], common.copy_lock(out))
        headers = pool.headers(inst["db"])  # read from the fresh copy: a session on the template would block copies
        pool.audit(inst, headers, now)
        times["reset"] = round(time.time() - t1, 2)
        prompt = common.prompt(prompt_file, request, app=pool.prefix, app_title=meta.get("title") or pool.prefix,
                               zone_text=request.get("zone_text") or request["zone"])
        run_id = f"{pool.prefix}/{request['cid']}/seed{seed}"
        spec = {"run_id": run_id, "kind": "api", "prompt": prompt, "now": request["now"], "zone": request["zone"],
                "seed": seed, "max_steps": max_steps, "model": {"state": "/state/endpoints.json", "name": common.MODEL},
                "app": pool.prefix, "app_description": meta.get("what") or pool.prefix,
                "api": {"base": inst["base_url"], "headers": headers, "functions": functions["functions"]}}
        (run_dir / "spec.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
        os.chmod(run_dir / "spec.json", 0o600)
        t2 = time.time()
        rc = sandbox.run_worker(common.code_dir(), run_dir, state, RUN_TIMEOUT, name=f"ss-api-{inst['name']}")
        times["agent"] = round(time.time() - t2, 2)
        t3, settle_error = time.time(), None
        try:
            pool.settle(inst)
        except RuntimeError as e:  # kept with the run: its end state may lack what the app had not done yet
            settle_error = str(e)[:500]
        times["settle"] = round(time.time() - t3, 2)
        t4 = time.time()
        summary = capture.capture(pool.cluster(), inst["db"], pool.base_schema, hashes, run_dir / "end")
        extra = pool.extra_tables(inst, now)  # what the app keeps outside its database (ListenBrainz: Redis)
        capture.write_extra(run_dir / "end", extra)
        times["capture"] = round(time.time() - t4, 2)
    spec["api"]["headers"] = {k: ("(taken out after the run)" if k.lower() == "authorization" else v)
                              for k, v in headers.items()}
    (run_dir / "spec.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False))
    harness = {"instance": {k: inst[k] for k in ("name", "db", "port")}, "template": meta["template"],
               "worker_rc": rc, "times": times, "overhead_seconds": round(time.time() - t0 - times.get("agent", 0), 2),
               "commit": common.commit(), "prompt_sha256": common.sha256(prompt),
               "functions_sha256": common.sha256(json.dumps(functions["functions"], sort_keys=True)),
               "changed_tables": summary["changed"], "extra_tables": sorted(extra), "settle_error": settle_error}
    (run_dir / "harness.json").write_text(json.dumps(harness, indent=1) + "\n")
    ran = json.loads((run_dir / "run.json").read_text()) if (run_dir / "run.json").exists() else None
    if ran is None:
        return f"[api] {request['cid']} seed{seed}: no run.json (worker exit {rc}); run it again"
    return (f"[api] {request['cid']} seed{seed}: steps {ran['steps']}, completed {ran['completed']}, "
            f"answer {str(ran['answer'])[:60]!r}, changed {summary['changed']}, times {times}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("stack-up", "snapshot", "pool-up", "stack-down"):
        s = sub.add_parser(name)
        s.add_argument("--app", required=True)
        s.add_argument("--release", required=True)
    sub.choices["snapshot"].add_argument("--name", required=True)
    s = sub.choices["pool-up"]
    s.add_argument("--template", required=True)
    s.add_argument("--now", required=True, help="the runs' moment, ISO 8601 with its offset")
    s.add_argument("--size", type=int, required=True)
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--title")
    s.add_argument("--what")
    s = sub.add_parser("run")
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--operations", type=Path, required=True, help="the release's operations.jsonl")
    s.add_argument("--requests", type=Path, required=True, help="JSONL: cid, request, now, zone, zone_text, name")
    s.add_argument("--prompt", type=Path, required=True)
    s.add_argument("--state", type=Path, default=endpoints.STATE)
    s.add_argument("--seeds", type=int, nargs="+", default=[100, 101, 102])
    s.add_argument("--workers", type=int, help="runs at a time (default: common.default_workers, RUNS_PER_GPU for "
                                               "each healthy endpoint; at most the pool's instances)")
    s.add_argument("--only", nargs="+")
    s.add_argument("--max-steps", type=int, default=40)
    sub.add_parser("pool-down").add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)

    if a.cmd in ("stack-up", "snapshot", "stack-down"):
        pool = pools.pool_for(a.app, a.release)
        {"stack-up": pool.stack_up, "stack-down": pool.stack_down,
         "snapshot": lambda: pool.snapshot(a.name)}[a.cmd]()
        return 0
    if a.cmd == "pool-up":
        pool = pools.pool_for(a.app, a.release)
        now = dt.datetime.fromisoformat(a.now)
        a.out.mkdir(parents=True, exist_ok=True)
        template_hashes(pool, a.template, a.out)  # first: a pool may close the template to connections
        instances = pool.up(a.size, a.template, now)
        meta = {"app": a.app, "release": a.release, "template": a.template, "now": now.isoformat(),
                "title": a.title or a.app, "what": a.what or a.app, "instances": instances}
        (a.out / "pool.json").write_text(json.dumps(meta, indent=1) + "\n")
        print(f"pool.json: {len(instances)} instance(s) over copies of {a.template}")
        return 0
    meta = json.loads((a.out / "pool.json").read_text(encoding="utf-8"))
    pool = pools.pool_for(meta["app"], meta["release"])
    if a.cmd == "pool-down":
        pool.down(meta["instances"], meta["template"])
        return 0
    sandbox.ensure_image()
    functions = api_functions.functions(api_functions.load(a.operations))
    (a.out / "functions.json").write_text(json.dumps(functions, indent=1) + "\n")
    requests = [json.loads(x) for x in a.requests.read_text(encoding="utf-8").splitlines() if x.strip()]
    units = [(r, s) for r in requests for s in a.seeds if not a.only or r["cid"] in a.only]
    kw = dict(out=a.out.resolve(), prompt_file=a.prompt.resolve(), functions=functions, state=a.state.resolve(),
              max_steps=a.max_steps)
    workers = a.workers or common.default_workers(a.state)
    with ProcessPoolExecutor(max_workers=max(1, min(workers, len(meta["instances"])))) as ex:
        futures = [ex.submit(run_unit, request=r, seed=s, **kw) for r, s in units]
        for f in as_completed(futures):
            try:
                print(f.result(), flush=True)
            except Exception as e:  # noqa: BLE001 - one run's failure is reported; the others go on
                print(f"[api] a run failed: {type(e).__name__}: {e}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
