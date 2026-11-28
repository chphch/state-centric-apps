"""The concurrency pilot of experiment 1's agent runs: how many runs one GPU's serve job takes at a time before it slows
down. Run it on casablanca, with endpoints.py running over one serve job. Standard library only.

    python3 -I pilot.py --out DIR --levels 8 12 16 24 --state-endpoints DIR
        --state-cmd "<state_runner.py run arguments, without --requests, --out, --seeds, --workers>"
        --state-requests JSONL
        --api-cmd "<api_runner.py run arguments, without --requests, --seeds, --workers>"
        --api-requests JSONL

For each level L, in turn: L/2 state-centric runs and L/2 API runs at a time, through the two runners at once (the
experiment runs its conditions interleaved over the same serve jobs, README §측정), each over L requests made from
the hand-written ones (never experiment 1's own requests, which stay unrun until they are pre-registered). Each made
request is a hand-written one with a word of its own put into its first quoted name (or a short sentence added), so no
two runs of a level are the same conversation: the shared prefix that vLLM's prefix cache keeps is then only what
the real runs share (the prompt and the documentation), not whole identical turns. While a level runs, every 5 s it
reads each healthy endpoint's /metrics (vLLM's Prometheus text). The level's summary (<out>/L<level>/summary.json):
runs that finished, the level's wall time, runs per GPU-hour, the runs' agent seconds (median, p90, max), steps,
and from /metrics the KV cache's highest use, the prefix cache's hit rate, preemptions, and prompt and generation
tokens per second. <out>/pilot.json collects the levels.
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SAMPLE = 5  # seconds between looks at /metrics

GAUGES = ("vllm:kv_cache_usage_perc", "vllm:gpu_cache_usage_perc", "vllm:num_requests_running",
          "vllm:num_requests_waiting")
COUNTERS = ("vllm:num_preemptions_total", "vllm:prefix_cache_queries_total", "vllm:prefix_cache_hits_total",
            "vllm:gpu_prefix_cache_queries_total", "vllm:gpu_prefix_cache_hits_total", "vllm:prompt_tokens_total",
            "vllm:generation_tokens_total", "vllm:request_success_total")
LINE = re.compile(r"^(?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{[^}]*\})?\s+(?P<value>[-+0-9.eE]+|NaN|\+Inf|-Inf)")


def variants(rows: list[dict[str, Any]], n: int, level: int) -> list[dict[str, Any]]:
    """n requests made from the hand-written rows, in turn: each puts a word of its own into its first quoted name
    (or ends with a sentence that names it), and its cid says which level and which copy it is."""
    out = []
    for k in range(n):
        base = dict(rows[k % len(rows)])
        tag = f"L{level}k{k}"
        text = base["request"]
        m = re.search(r'"([^"]+)"', text)
        if m:
            text = text[:m.start(1)] + f"{m.group(1)} {tag}" + text[m.end(1):]
        else:
            text = text.rstrip() + f" (This is my request {tag}.)"
        base.update(cid=f"{base['cid']}.{tag}", request=text)
        out.append(base)
    return out


def scrape(url: str) -> dict[str, float]:
    """The sums over label sets of the metrics we read, from one endpoint's /metrics."""
    with urllib.request.urlopen(url.rstrip("/").removesuffix("/v1") + "/metrics", timeout=10) as r:
        text = r.read().decode(errors="replace")
    got: dict[str, float] = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if not m or m.group("name") not in GAUGES + COUNTERS:
            continue
        try:
            got[m.group("name")] = got.get(m.group("name"), 0.0) + float(m.group("value"))
        except ValueError:
            pass
    return got


class Sampler(threading.Thread):
    def __init__(self, state: Path, path: Path):
        super().__init__(daemon=True)
        self.state, self.path, self.stop = state, path, threading.Event()

    def endpoints(self) -> list[dict[str, Any]]:
        try:
            return [e for e in json.loads((self.state / "endpoints.json").read_text())["endpoints"] if e["healthy"]]
        except (OSError, ValueError, KeyError):
            return []

    def run(self) -> None:
        with open(self.path, "a", encoding="utf-8") as f:
            while not self.stop.is_set():
                for e in self.endpoints():
                    try:
                        f.write(json.dumps({"t": time.time(), "stamp": e["stamp"], **scrape(e["url"])}) + "\n")
                    except Exception as err:  # noqa: BLE001 - a missed look is a gap, not a failure
                        f.write(json.dumps({"t": time.time(), "stamp": e.get("stamp"), "error": str(err)[:200]}) + "\n")
                f.flush()
                self.stop.wait(SAMPLE)


def metrics_summary(path: Path) -> dict[str, Any]:
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [r for r in rows if "error" not in r]
    if len(rows) < 2:
        return {"samples": len(rows)}
    first, last = rows[0], rows[-1]
    span = max(1e-9, last["t"] - first["t"])

    def delta(name: str) -> float | None:
        return (last[name] - first[name]) if name in first and name in last else None

    kv = [r.get("vllm:kv_cache_usage_perc", r.get("vllm:gpu_cache_usage_perc")) for r in rows]
    kv = [x for x in kv if x is not None]
    queries = delta("vllm:prefix_cache_queries_total") or delta("vllm:gpu_prefix_cache_queries_total")
    hits = delta("vllm:prefix_cache_hits_total") or delta("vllm:gpu_prefix_cache_hits_total")
    return {"samples": len(rows), "seconds": round(span, 1),
            "kv_cache_use_max": round(max(kv), 3) if kv else None,
            "kv_cache_use_mean": round(statistics.mean(kv), 3) if kv else None,
            "running_max": max(r.get("vllm:num_requests_running", 0) for r in rows),
            "waiting_max": max(r.get("vllm:num_requests_waiting", 0) for r in rows),
            "preemptions": delta("vllm:num_preemptions_total"),
            "prefix_cache_hit_rate": round(hits / queries, 3) if queries else None,
            "prompt_tokens_per_s": round((delta("vllm:prompt_tokens_total") or 0) / span, 1),
            "generation_tokens_per_s": round((delta("vllm:generation_tokens_total") or 0) / span, 1)}


def runs_summary(folder: Path, cid_mark: str = "") -> dict[str, Any]:
    """The runs under `folder` (<cid>/seed<n>/), only those whose cid holds `cid_mark` when it is given: the API
    runner keeps every level's runs in its pool's folder."""
    agent, steps, done, missing = [], [], 0, 0
    for h in folder.rglob("harness.json"):
        if cid_mark and cid_mark not in h.parent.parent.name:
            continue
        harness = json.loads(h.read_text())
        ran = h.parent / "run.json"
        if ran.exists():
            done += 1
            agent.append(harness["times"].get("agent", 0.0))
            steps.append(json.loads(ran.read_text()).get("steps", 0))
        else:
            missing += 1
    if not agent:
        return {"finished": 0, "missing_run_json": missing}
    agent.sort()
    return {"finished": done, "missing_run_json": missing,
            "agent_s_median": round(statistics.median(agent), 1),
            "agent_s_p90": round(agent[min(len(agent) - 1, int(0.9 * len(agent)))], 1),
            "agent_s_max": round(agent[-1], 1), "steps_mean": round(statistics.mean(steps), 1)}


def level(a: argparse.Namespace, n: int) -> dict[str, Any]:
    half = max(1, n // 2)
    folder = a.out / f"L{n}"
    folder.mkdir(parents=True, exist_ok=True)
    state_rows = [json.loads(x) for x in a.state_requests.read_text().splitlines() if x.strip()]
    api_rows = [json.loads(x) for x in a.api_requests.read_text().splitlines() if x.strip()]
    (folder / "state.requests.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in variants(state_rows, n, n)), encoding="utf-8")
    (folder / "api.requests.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in variants(api_rows, n, n)), encoding="utf-8")
    state_cmd = [sys.executable, "-I", str(HERE / "state_runner.py"), "run", *shlex.split(a.state_cmd),
                 "--requests", str(folder / "state.requests.jsonl"), "--out", str(folder / "state"),
                 "--seeds", "100", "--workers", str(half), "--state", str(a.state_endpoints)]
    api_cmd = [sys.executable, "-I", str(HERE / "api_runner.py"), "run", *shlex.split(a.api_cmd),
               "--requests", str(folder / "api.requests.jsonl"), "--seeds", "100", "--workers", str(half),
               "--state", str(a.state_endpoints)]
    sampler = Sampler(a.state_endpoints, folder / "metrics.jsonl")
    sampler.start()
    started = time.time()
    with open(folder / "state.log", "w") as s_log, open(folder / "api.log", "w") as a_log:
        procs = [subprocess.Popen(state_cmd, stdout=s_log, stderr=subprocess.STDOUT),
                 subprocess.Popen(api_cmd, stdout=a_log, stderr=subprocess.STDOUT)]
        rcs = [p.wait() for p in procs]
    wall = time.time() - started
    sampler.stop.set()
    sampler.join(timeout=30)
    state_runs, api_runs = runs_summary(folder / "state"), runs_summary(a.api_out, cid_mark=f".L{n}k")
    finished = state_runs.get("finished", 0) + api_runs.get("finished", 0)
    summary = {"level": n, "per_runner_workers": half, "planned_runs": 2 * n, "finished": finished,
               "exit_codes": rcs, "wall_s": round(wall, 1),
               "runs_per_gpu_hour": round(finished / (wall / 3600), 1) if wall else None,
               "state": state_runs, "api": api_runs, "metrics": metrics_summary(folder / "metrics.jsonl")}
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary), flush=True)
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--levels", type=int, nargs="+", default=[8, 12, 16, 24])
    ap.add_argument("--state-endpoints", type=Path, required=True, help="endpoints.py's state folder")
    ap.add_argument("--state-cmd", required=True)
    ap.add_argument("--state-requests", type=Path, required=True)
    ap.add_argument("--api-cmd", required=True, help="must name --out POOL (the API runner's pool folder)")
    ap.add_argument("--api-requests", type=Path, required=True)
    a = ap.parse_args(argv)
    m = re.search(r"--out\s+(\S+)", a.api_cmd)
    if not m:
        raise SystemExit("pilot.py: --api-cmd must name the pool folder with --out")
    a.api_out = Path(m.group(1))
    a.out.mkdir(parents=True, exist_ok=True)
    results = [level(a, n) for n in a.levels]
    (a.out / "pilot.json").write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
