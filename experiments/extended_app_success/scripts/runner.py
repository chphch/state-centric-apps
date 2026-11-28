# /// script
# requires-python = ">=3.10"
# dependencies = ["freezegun==1.5.1"]
# ///
"""Run the requesting agent on this experiment's requests (../README.md §agent 실행): shared/eval/runner.py's loop,
model settings and prompt shape unchanged (its solve, Model, FakeModel, request_time, moment_text are called as they
are), over a version (libapp.py) instead of an app module, one arm ("exoapp"), and no virtual users.

What differs from shared/eval/runner.py run_unit, and why:
  - the interface is libapp.LibApp.run_apis: apis.sql as hypothesis 1's ExoApp agent has it, and the version's
    library functions; the functions the request's expected calls name return their fixed value instead of running;
  - every run starts from the version's one initial state (version.json start_db), for there are no virtual users;
  - {{ name }} in the prompt is the request's "name" when it has one, else --user-name (default USER_NAME): there is
    no personas.jsonl to read it from (runner.person_name). The facts table is one person's data, so one name;
  - run.json also keeps the request's story, feature and class, the version manifest's sha256 and the name used.

    uv run runner.py --version <version folder> --requests <jsonl> --out <dir> [--model-url http://localhost:8000/v1]
        [--model <served name>] [--seeds 100 101 102] [--max-steps 40] [--workers N] [--only <cid> ...]
        [--user-name NAME] [--fake-model <json list of assistant texts>]
A request row: cid, sid (story), fid (feature), class (S or X), cell.action (ask, change_*, or call: an X request
that only calls a function), today, scene.time, request, answer (ask), checks (change), excluded; optional name.
Out: <out>/exoapp/<cid>/seed<n>/run.json, start.db and tables.db (the run's end), as shared/eval/runner.py writes.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
EVAL = HERE.parents[1] / "shared" / "eval"
# shared/eval first: this folder's runner.py and grade.py share their names with the modules wrapped
sys.path[:0] = [str(EVAL), str(HERE)]
import libapp  # noqa: E402
import runner as shared  # noqa: E402  (shared/eval/runner.py: the loop)
from apis import Supervisor  # noqa: E402

ARM = "exoapp"
USER_NAME = "Jordan Lee"  # the one person of the facts table, when the request names none (notes/track_c.md)
PID = "U1"  # grade.py keeps a run's pid; every request here is the one person's


def read_requests(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def run_unit(*, version: Path, request: dict[str, Any], seed: int, out: Path, model_url: str, model: str,
             fake_model: Path | None, max_steps: int, user_name: str) -> str:
    """One request with one seed; writes run.json in its folder (skipped if already there)."""
    frame, module = libapp.load_version(version)
    out = out / ARM / request["cid"] / f"seed{seed}"
    if (out / "run.json").exists():
        return f"[runner] {request['cid']} seed{seed}: already run"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    db = out / "start.db"
    shutil.copy(frame.start_db, db)
    os.environ["TZ"] = str(frame.ZONE)  # the user's zone for the agent's code and SQLite's 'localtime'
    time.tzset()
    now = shared.request_time(request)
    supervisor = Supervisor()
    expected = frame.expected().get(request["cid"])
    apis, calls, close = frame.run_apis(db, out, supervisor, now, expected)
    name = request.get("name") or user_name
    text = (frame.prompt_file.read_text(encoding="utf-8").replace("{{ name }}", name)
            .replace("{{ today }}", shared.moment_text(module, now)).replace("{{ instruction }}", request["request"]))
    llm = shared.FakeModel(fake_model) if fake_model else shared.Model(model_url, model, seed)
    started = time.time()
    try:
        result = shared.solve(text, apis, supervisor, llm, max_steps, now.replace(tzinfo=frame.ZONE))
    finally:
        close()
    manifest = Path(version) / "version.json"
    result.update({"cid": request["cid"], "pid": request.get("pid") or PID, "sid": request.get("sid"),
                   "fid": request.get("fid"), "class": request.get("class"), "request": request["request"],
                   "now": now.isoformat(), "arm": ARM, "seed": seed, "calls": calls,
                   "wall_seconds": round(time.time() - started, 1), "model": "fake" if fake_model else model,
                   "user_name": name, "version": str(Path(version).resolve()),
                   "version_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest()})
    (out / "run.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n")
    library = sum(1 for c in calls if "tool" in c)
    return (f"[runner] {request['cid']} seed{seed}: steps {result['steps']}, completed {result['completed']}, "
            f"library calls {library}, answer {str(result['answer'])[:80]!r}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", type=Path, required=True, help="the version's folder (with version.json)")
    parser.add_argument("--requests", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model-url", default="http://localhost:8000/v1")
    parser.add_argument("--model", default="gemma-4-31b-it")
    parser.add_argument("--fake-model", type=Path)
    parser.add_argument("--seeds", type=int, nargs="+", default=[100, 101, 102])
    parser.add_argument("--max-steps", type=int, default=40)
    parser.add_argument("--workers", type=int, default=1, help="runs at once, each in its own process")
    parser.add_argument("--only", nargs="+", help="only these requests (cid)")
    parser.add_argument("--user-name", default=USER_NAME)
    args = parser.parse_args()
    if importlib.util.find_spec("freezegun") is None:  # else every code block fails as if the agent's own error
        parser.error("freezegun is not installed: run with `uv run runner.py` or a venv with its dependencies")
    frame, _ = libapp.load_version(args.version)
    _, problems = frame.library()
    if problems:  # before any run: a version whose library the runs cannot load
        parser.error("the version's library: " + "; ".join(problems))
    units = [(r, s) for r in read_requests(args.requests) for s in args.seeds
             if not r.get("excluded") and (not args.only or r["cid"] in args.only)]
    common = {"version": args.version.resolve(), "out": args.out, "model_url": args.model_url, "model": args.model,
              "fake_model": args.fake_model, "max_steps": args.max_steps, "user_name": args.user_name}
    if args.workers <= 1:
        for request, seed in units:
            print(run_unit(request=request, seed=seed, **common), flush=True)
        return
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_unit, request=r, seed=s, **common) for r, s in units]
        for future in as_completed(futures):
            print(future.result(), flush=True)


if __name__ == "__main__":
    main()
