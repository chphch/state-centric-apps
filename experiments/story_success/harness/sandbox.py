"""The sandbox of one agent run on casablanca: worker.py in a container of sandbox/Dockerfile's image, so the agent's
code never runs in a process that holds a database superuser, a secrets folder or Docker. Standard library only.

What the container gets, and why:
  - the deployed code, read-only at /code; the run's folder (its spec in, run.json out) at /run; endpoints.py's state
    folder, read-only at /state; a small /tmp. Nothing else of casablanca's file system: not ~/.cache (the apps'
    secrets), not the Docker socket;
  - the host's network, because the model forwards, our per-run servers and the apps' instances listen on
    casablanca's 127.0.0.1 only; worker.py lets the agent's sockets connect to loopback only;
  - no capabilities, no new privileges, a read-only root, and limits on memory, CPUs and processes;
  - casablanca's own uid and gid, so what it writes in the run's folder is the harness's.

    run_worker(code, run_dir, state, timeout)   -> the worker's exit code (124 when it ran past timeout)
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCKERFILE = HERE / "sandbox" / "Dockerfile"


def image() -> str:
    return "ss-agent-sandbox:" + hashlib.sha256(DOCKERFILE.read_bytes()).hexdigest()[:12]


def ensure_image() -> str:
    """The sandbox image, built here (on casablanca) when it is not there yet."""
    name = image()
    if subprocess.run(["docker", "image", "inspect", name], capture_output=True).returncode != 0:
        subprocess.run(["docker", "build", "-q", "-t", name, str(DOCKERFILE.parent)], check=True,
                       capture_output=True)
    return name


def run_worker(code: Path, run_dir: Path, state: Path, timeout: float, name: str) -> int:
    """worker.py on run_dir/spec.json in a fresh container named `name`; its output goes to run_dir/worker.log."""
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "host", "--read-only", "--cap-drop", "ALL",
           "--security-opt", "no-new-privileges", "--pids-limit", "256", "--memory", "4g", "--cpus", "2",
           "--user", f"{os.getuid()}:{os.getgid()}", "--tmpfs", "/tmp:rw,size=256m",
           "-e", "POOLED_REPORT=/run/model_endpoint.json",  # where the run's model is now (pooled_model.py)
           "-e", f"POOLED_UNIT={Path(run_dir).resolve()}",  # the run's key in the driver's assign.json
           *(["-v", f"{(Path(state) / 'slots').resolve()}:/slots:rw", "-e", "POOLED_SLOTS=/slots"]
             if (Path(state) / "slots").is_dir() else []),  # the endpoints' call slots, shared by the runs
           "-v", f"{Path(code).resolve()}:/code:ro", "-v", f"{Path(run_dir).resolve()}:/run:rw",
           "-v", f"{Path(state).resolve()}:/state:ro", image(),
           "python3", "-I", "/code/experiments/story_success/harness/worker.py", "/run/spec.json"]
    with open(Path(run_dir) / "worker.log", "ab") as log:
        try:
            return subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            return 124
