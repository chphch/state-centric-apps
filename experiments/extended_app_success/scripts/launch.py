"""Steps 4–5 for one app (../README.md §agent 실행, §채점, §결과): the run spec, the runs on b200, grading, aggregation.

    python3 -I launch.py spec <app> --version <folder> --requests <jsonl> [--prereg <list>] [--user-name NAME]
    python3 -I launch.py run <app> --tag T [--only CID ...] [--seeds 100 ...] [--eta 6h] [--workers 16]
    python3 -I launch.py smoke <app> --tag T --fake <folder with exoapp.json> [--only CID ...] [--seeds 100]
    python3 -I launch.py grade <app> --tag T [--date YYYYMMDD] [--no-judge]
    python3 -I launch.py aggregate <app> --tag T [--date YYYYMMDD]

spec writes apps/<app>/run.json, the spec b200_workload.sh reads: the version and request set (paths from this
folder, written from experiments/), the pre-registration list, ../analysis.json for the seeds, and the paths to stage:
this experiment's scripts, plan and aggregation, the version's folder, the request set's folder, the pre-registration
list, and the shared code the runs import (shared/eval, shared/exoapp, shared/exoapp_additions.py).

run stages the spec's paths as committed (../../shared/eval/stage_app.sh: it refuses uncommitted changes in them),
then queues one b200 job (hcs run --wait) of this folder's b200_job.sh, which serves Gemma-4 31B and runs
b200_workload.sh; the runs come back to RUNS/<tag>/. smoke does the same on casablanca without a model or GPU
(FAKE_MODEL_DIR: runner.py --fake-model replays exoapp.json), for checking the staged copy runs.

grade runs grade.py on RUNS/<tag>/ (with the answer judge unless --no-judge; the judge needs the claude CLI, so this
runs on macmini) and copies what the repository keeps, grades.jsonl, grades_judge_calls.jsonl, COMMIT, workload.log
and serve.jsonl, to ../runs/<app>-<date>/ (README.md §결과); aggregate runs ../aggregate.py there.

Like ../../archived/new_app/scripts/build.py, this orchestrates code that the pre-registration freezes and is not itself in it.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent  # experiments/extended_app_success/scripts
STORY = HERE.parent
EXP = STORY.parent
RUNS = Path.home() / "work" / "extended-app-success" / "runs"  # every run's conversation and end database
HCS_USER = "hyunwoo"
SHARED = ["shared/eval", "shared/exoapp", "shared/exoapp_additions.py"]
KEPT = ("grades.jsonl", "grades_judge_calls.jsonl", "COMMIT", "workload.log", "serve.jsonl")


def run(cmd: list, **kw) -> str:
    print("+ " + " ".join(map(str, cmd)), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, capture_output=True, text=True, **kw).stdout


def rel(path: Path) -> str:
    return path.resolve().relative_to(EXP).as_posix()


def spec_path(app: str) -> Path:
    return STORY / "apps" / app / "run.json"


def write_spec(app: str, version: Path, requests: Path, prereg: Path | None, user_name: str | None) -> str:
    """apps/<app>/run.json (the module's doc); its path from experiments/."""
    if not (version / "version.json").exists():
        raise SystemExit(f"{version}: no version.json (libapp.py's version manifest)")
    if prereg is None:
        print("WARN: no pre-registration list: only a smoke run may use this spec", file=sys.stderr)
    body = {"version": rel(version), "requests": rel(requests), "seeds": rel(STORY / "analysis.json"),
            "stage": [rel(HERE), rel(STORY / "analysis.json"), rel(STORY / "aggregate.py"), rel(version),
                      rel(requests.parent), *([rel(prereg)] if prereg else []), *SHARED]}
    if prereg:
        body["prereg"] = rel(prereg)
    if user_name:
        body["user_name"] = user_name
    path = spec_path(app)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n")
    print(rel(path))
    return rel(path)


def settings(only: list[str] | None, seeds: list[int] | None, workers: int | None) -> list[str]:
    out = [f"WORKERS={workers}"] if workers else []
    if seeds:
        out.append("SEEDS=" + ",".join(map(str, seeds)))
    if only:
        out.append("ONLY=" + ",".join(only))
    return out


def stage(spec_rel: str, host: str) -> str:
    out = run(["bash", EXP / "shared" / "eval" / "stage_app.sh", spec_rel], cwd=EXP, env={**os.environ, "HOST": host})
    return out.strip().splitlines()[-1]


def on_b200(app: str, tag: str, only: list[str] | None, seeds: list[int] | None, eta: str, workers: int) -> Path:
    spec_rel = rel(spec_path(app))
    if "prereg" not in json.loads(spec_path(app).read_text()):
        raise SystemExit(f"{spec_rel} names no pre-registration: the agent does not run before one (README.md §사전 등록)")
    staged = stage(spec_rel, "b200")
    job = ["hcs", "run", "--user", HCS_USER, "--title", f"extended-app {app}", "--eta", eta, "--gpus", "1", "--wait",
           "bash", f"{staged}/experiments/extended_app_success/scripts/b200_job.sh", tag, f"RUN={spec_rel}",
           *settings(only, seeds, workers)]
    run(job)
    return fetch("b200", staged, tag)


def smoke(app: str, tag: str, fake: Path, only: list[str] | None, seeds: list[int] | None) -> Path:
    spec_rel = rel(spec_path(app))
    staged = stage(spec_rel, "casablanca")
    scratch = staged.rsplit("/", 1)[0]
    remote_fake = f"{scratch}/fake-{tag}"
    run(["rsync", "-a", "--timeout=120", f"{fake}/", f"casablanca:{remote_fake}/"])
    env = " ".join(settings(only, seeds, 2))
    run(["ssh", "-o", "BatchMode=yes", "casablanca",
         f"cd {scratch} && FAKE_MODEL_DIR={remote_fake} {env} bash {staged}/experiments/extended_app_success/scripts/"
         f"b200_workload.sh 0 fake {tag} {spec_rel}"])
    return fetch("casablanca", staged, tag)


def fetch(host: str, staged: str, tag: str) -> Path:
    out = RUNS / tag
    out.mkdir(parents=True, exist_ok=True)
    scratch = staged.rsplit("/", 1)[0]
    run(["rsync", "-a", "--timeout=120", f"{host}:{scratch}/out/{tag}/", f"{out}/"])
    return out


def kept_folder(app: str, tag: str, date: str | None) -> Path:
    return STORY / "runs" / f"{app}-{date or time.strftime('%Y%m%d')}"


def grade(app: str, tag: str, date: str | None, judge: bool) -> None:
    spec = json.loads(spec_path(app).read_text())
    raw = RUNS / tag
    run([sys.executable, "-I", HERE / "grade.py", "--version", EXP / spec["version"], "--requests",
         EXP / spec["requests"], "--runs", raw, *(["--judge"] if judge else [])])
    target = kept_folder(app, tag, date)
    target.mkdir(parents=True, exist_ok=True)
    for name in KEPT:
        if (raw / name).exists():
            shutil.copyfile(raw / name, target / name)
    (target / "runs.json").write_text(json.dumps({"runs": str(raw), "tag": tag, "spec": rel(spec_path(app))},
                                                 indent=1) + "\n")
    print(target)


def aggregate(app: str, tag: str, date: str | None) -> None:
    spec = json.loads(spec_path(app).read_text())
    print(run([sys.executable, "-I", STORY / "aggregate.py", "--runs", kept_folder(app, tag, date), "--requests",
               EXP / spec["requests"], "--app", app]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("spec", "run", "smoke", "grade", "aggregate"))
    ap.add_argument("app")
    ap.add_argument("--version", type=Path)
    ap.add_argument("--requests", type=Path)
    ap.add_argument("--prereg", type=Path)
    ap.add_argument("--user-name")
    ap.add_argument("--tag")
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--seeds", type=int, nargs="+")
    ap.add_argument("--eta", default="6h")
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--fake", type=Path)
    ap.add_argument("--date")
    ap.add_argument("--no-judge", action="store_true")
    a = ap.parse_args()
    if a.step == "spec":
        if not (a.version and a.requests):
            ap.error("spec needs --version and --requests")
        write_spec(a.app, a.version.resolve(), a.requests.resolve(), a.prereg.resolve() if a.prereg else None,
                   a.user_name)
        return
    if not a.tag:
        ap.error(f"{a.step} needs --tag")
    if a.step == "run":
        print(on_b200(a.app, a.tag, a.only, a.seeds, a.eta, a.workers))
    elif a.step == "smoke":
        if not a.fake:
            ap.error("smoke needs --fake <folder with exoapp.json>")
        print(smoke(a.app, a.tag, a.fake.resolve(), a.only, a.seeds))
    elif a.step == "grade":
        grade(a.app, a.tag, a.date, not a.no_judge)
    else:
        aggregate(a.app, a.tag, a.date)


if __name__ == "__main__":
    main()
