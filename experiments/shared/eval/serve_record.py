"""What served one b200 job's agent runs (README.md, "agent 실행"): the model's files, the server's settings and the
versions of the packages that serve it, since the served model name alone names no revision. b200_job.sh (and
hypothesis 2's) runs it with the vLLM environment's Python just before the server starts, and it appends one JSON line
to <out>/serve.jsonl, which comes back with the run's grades.

    <vllm-env>/bin/python serve_record.py <out>/serve.jsonl
Reads what the job script set, from the environment: TAG, STAMP (the stamp in the server log's name), SETTINGS (the
job's KEY=VALUE arguments), MF_SERVED_NAME, MF_MODEL_PATH, MF_MAX_MODEL_LEN, MF_RP, SERVE (the serve command) and
MANIFEST (the run_cell.manifest.sh the model settings came from). Standard library only.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

PACKAGES = ("vllm", "torch", "transformers")


def version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def gpus() -> list[str] | None:
    try:
        res = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=60, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout.strip().splitlines()


def main() -> None:
    env = os.environ
    model = Path(env["MF_MODEL_PATH"])
    record = {"stamp": env["STAMP"], "log": f"vllm.{env['STAMP']}.log", "tag": env["TAG"],
              "settings": env.get("SETTINGS", "").split(), "host": socket.gethostname(),
              "cuda_visible_devices": env.get("CUDA_VISIBLE_DEVICES"), "served_name": env["MF_SERVED_NAME"],
              "model_path": str(model), "snapshot": model.name if model.parent.name == "snapshots" else None,
              "max_model_len": int(env["MF_MAX_MODEL_LEN"]), "reasoning_parser": env["MF_RP"], "serve": env["SERVE"],
              "packages": {p: version(p) for p in PACKAGES},
              "manifest_sha256": hashlib.sha256(Path(env["MANIFEST"]).read_bytes()).hexdigest(), "gpus": gpus()}
    with Path(sys.argv[1]).open("a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"[job] served by {record['served_name']} snapshot {record['snapshot']} on vllm {record['packages']['vllm']}")


if __name__ == "__main__":
    main()
