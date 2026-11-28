"""How fast the served model answers at a given concurrency, through PooledModel as the runs call it (a check of the
serving path, not part of a measurement). Run on casablanca with endpoints.py running.

    python3 -I probe_model.py [--state DIR] [--concurrency 16] [--calls 32] [--max-tokens 1024]

Prints per call its endpoint, seconds and tokens, then the totals: calls per minute, generated tokens per second
over all calls at once, and the cached prompt tokens that vLLM reported.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endpoints  # noqa: E402
import pooled_model  # noqa: E402

PROMPT = ("You keep a small workout log. In about 200 words, explain how you would plan three weeks of training "
          "for someone who can run 3 km today and wants to run 5 km, then give the plan as a short list.")


def one(i: int, state: Path, max_tokens: int) -> dict:
    m = pooled_model.PooledModel(state, "google/gemma-4-31B-it", seed=100 + i, run_id=f"probe-{i}",
                                 max_tokens=max_tokens)
    started = time.time()
    m([{"role": "user", "content": PROMPT}])
    step = m.steps[-1]
    return {"i": i, "seconds": round(time.time() - started, 1), **step}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=Path, default=endpoints.STATE)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--calls", type=int, default=32)
    ap.add_argument("--max-tokens", type=int, default=1024)
    a = ap.parse_args()
    state = a.state / "endpoints.json"
    print("endpoints:", [e["url"] for e in pooled_model.read_endpoints(state)], flush=True)
    started = time.time()
    with ThreadPoolExecutor(a.concurrency) as pool:
        rows = list(pool.map(lambda i: one(i, state, a.max_tokens), range(a.calls)))
    wall = time.time() - started
    for r in rows:
        print(json.dumps(r), flush=True)
    gen = sum(r.get("completion_tokens") or 0 for r in rows)
    print(f"{a.calls} calls at concurrency {a.concurrency} in {wall:.1f} s: {a.calls / wall * 60:.1f} calls/min, "
          f"{gen / wall:.0f} generated tokens/s in all, {gen / max(1, a.calls):.0f} per call, "
          f"cached prompt tokens {sum(r.get('cached_tokens') or 0 for r in rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
