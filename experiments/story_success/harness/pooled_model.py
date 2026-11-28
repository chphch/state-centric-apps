"""The model an agent run calls (../README.md §측정): shared/eval/runner.py's Model, the same request body and the same
handling of a conversation that outgrows the context, over whichever of the b200 serve jobs are up (endpoints.py
keeps their list in a state file on casablanca). Standard library only: the sandboxed worker (worker.py) imports it.

What it adds to runner.Model:
  - a run stays on one endpoint while that endpoint answers, so vLLM's prefix cache keeps its earlier turns. Its first
    endpoint is the one the driver gave its run (by its run folder, $POOLED_UNIT) in assign.json beside the state file (the healthy endpoint with
    the fewest runs, harness/driver.py choose_endpoint); without that file, the run's id spreads runs over the healthy
    endpoints;
  - a step whose endpoint stops answering goes to the live endpoint with the fewest runs in assign.json (else by the
    run's id), and the run writes where it now is to $POOLED_REPORT (its run folder, sandbox.py), which the driver
    counts (relegate, preempt, a dropped forward);
  - with $POOLED_SLOTS (a folder every run's sandbox shares, sandbox.py) and assign.json's "call_cap", at most that
    many calls are open on one endpoint at once across the driver's runs: a call waits for a slot (a file lock) on its
    own endpoint and stays there (vLLM 0.25's Triton attention runs its split kernel only up to 8 sequences);
  - every step records which endpoint served it, how long it took and its tokens, the cached prompt tokens included;
  - a call waits up to CALL_TIMEOUT seconds (a long thinking turn under load took more than runner.Model's 600 s);
  - with no live endpoint for NO_ENDPOINT seconds the run stops with NoEndpoint and leaves no run.json, so it is run
    again (shared/eval/README.md §agent 실행: a model server that keeps failing ends the run with no run.json).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CALL_TIMEOUT = 1800  # seconds one model call may take
NO_ENDPOINT = 1800  # seconds a run waits for any live endpoint before giving up
POLL = 15  # seconds between looks at the state file while no endpoint is live
ASSIGN = "assign.json"  # beside the state file: {"runs": {run folder: stamp}, "load": {stamp: runs}, "cap": n}


def read_assign(state: Path) -> dict[str, Any]:
    """The driver's endpoint for each run id and its count of runs per endpoint; empty when there is none."""
    try:
        return json.loads((Path(state).parent / ASSIGN).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class ContextFull(Exception):
    """The model server refused the conversation as longer than the model's context (runner.ContextFull's twin, so
    this file needs no runner import; worker.py maps it onto runner's)."""


class NoEndpoint(Exception):
    """No serve job answered for NO_ENDPOINT seconds."""


def read_endpoints(state: Path) -> list[dict[str, Any]]:
    """The healthy endpoints in endpoints.py's state file, in its order; none when the file is missing or torn."""
    try:
        data = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in data.get("endpoints", []) if e.get("healthy")]


class PooledModel:
    def __init__(self, state: Path, name: str, seed: int, run_id: str, max_tokens: int = 8192,
                 call_timeout: float = CALL_TIMEOUT, no_endpoint: float = NO_ENDPOINT):
        self.state, self.name, self.seed, self.run_id = Path(state), name, seed, run_id
        self.max_tokens, self.call_timeout, self.no_endpoint = max_tokens, call_timeout, no_endpoint
        self.current: dict[str, Any] | None = None
        self.bad: set[str] = set()  # endpoints that failed this run (their url and stamp)
        self.steps: list[dict[str, Any]] = []  # one per model call: endpoint, seconds, tokens
        self.report = Path(os.environ["POOLED_REPORT"]) if os.environ.get("POOLED_REPORT") else None
        self.unit = os.environ.get("POOLED_UNIT")  # the run's folder (a request's conditions share run_id)
        self.slots = Path(os.environ["POOLED_SLOTS"]) if os.environ.get("POOLED_SLOTS") else None

    @staticmethod
    def _key(e: dict[str, Any]) -> str:
        return f"{e.get('url')}|{e.get('stamp')}"

    def _pick(self) -> dict[str, Any]:
        """The endpoint for the next call: the current one while it is listed healthy and has not failed, else the
        run's spread pick among the others; waits for one up to no_endpoint seconds."""
        waited_since = time.time()
        while True:
            live = read_endpoints(self.state)
            if self.current is not None and any(self._key(e) == self._key(self.current) for e in live) \
                    and self._key(self.current) not in self.bad:
                return self.current
            fresh = [e for e in live if self._key(e) not in self.bad] or live  # all failed once: try them again
            if fresh:
                first = self.current is None
                self.current = self._choose(fresh, first)
                if all(self._key(e) in self.bad for e in live):
                    self.bad.clear()
                self._tell()
                return self.current
            if time.time() - waited_since > self.no_endpoint:
                raise NoEndpoint(f"no live model endpoint for {self.no_endpoint:.0f} s (state file {self.state})")
            time.sleep(POLL)

    def __call__(self, messages: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, int]]:
        # the model sees only role and content: earlier turns' reasoning stays in run.json, not in the prompt
        sent = [{"role": m["role"], "content": m["content"]} for m in messages]
        body = json.dumps({
            "model": self.name, "messages": sent, "temperature": 0.0, "seed": self.seed,
            "max_tokens": self.max_tokens, "chat_template_kwargs": {"enable_thinking": True},
        }).encode()
        tries = 0
        while True:
            e = self._pick()
            slot = self._slot(e)
            started = time.time()
            try:
                request = urllib.request.Request(f"{e['url'].rstrip('/')}/chat/completions", data=body,
                                                 headers={"Content-Type": "application/json",
                                                          "Authorization": "Bearer local-vllm-dummy"})
                with urllib.request.urlopen(request, timeout=self.call_timeout) as response:
                    answer = json.loads(response.read())
                message = answer["choices"][0]["message"]
            except urllib.error.HTTPError as err:
                detail = err.read().decode(errors="replace")
                if err.code == 400 and "context length" in detail.lower():
                    raise ContextFull(detail[:300]) from err
                self._failed(e, started, f"HTTP {err.code}: {detail[:200]}")
                tries += 1
                if tries > 40:
                    raise
                continue
            except (urllib.error.URLError, OSError, KeyError, ValueError) as err:
                self._failed(e, started, f"{type(err).__name__}: {err}")
                tries += 1
                if tries > 40:
                    raise
                continue
            finally:
                if slot is not None:
                    slot.close()  # the slot's lock goes with the file
            kept = {"role": "assistant", "content": message.get("content") or ""}
            # vLLM 0.25 names it `reasoning`; older servers `reasoning_content`
            reasoning = message.get("reasoning") or message.get("reasoning_content")
            if reasoning:
                kept["reasoning"] = reasoning
            usage = answer.get("usage") or {}
            details = usage.get("prompt_tokens_details") or {}
            self.steps.append({"endpoint": e.get("url"), "stamp": e.get("stamp"), "gpu": e.get("gpu"),
                               "seconds": round(time.time() - started, 2),
                               "prompt_tokens": usage.get("prompt_tokens"),
                               "cached_tokens": details.get("cached_tokens"),
                               "completion_tokens": usage.get("completion_tokens")})
            return kept, usage

    def _slot(self, e: dict[str, Any]) -> Any:
        """One of the endpoint's call slots, held until the call returns; none when there is no cap."""
        if self.slots is None:
            return None
        cap = read_assign(self.state).get("call_cap")
        if not isinstance(cap, int) or cap < 1:
            return None
        stamp = e.get("stamp") or "none"
        while True:
            for k in range(cap):
                f = open(self.slots / f"{stamp}.{k}.lock", "a")
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return f
                except BlockingIOError:
                    f.close()
            time.sleep(1)

    def _choose(self, fresh: list[dict[str, Any]], first: bool) -> dict[str, Any]:
        """A first pick: the driver's endpoint for this run when it is among them; any other pick (or no such
        endpoint): the one with the fewest runs in assign.json, ties by the run's id; with no assign.json, by the
        run's id alone."""
        h = int(hashlib.sha256(self.run_id.encode()).hexdigest(), 16)
        a = read_assign(self.state)
        if first:
            home = (a.get("runs") or {}).get(self.unit or self.run_id)
            for e in fresh:
                if home and e.get("stamp") == home:
                    return e
        load = a.get("load")
        if not isinstance(load, dict):
            return fresh[h % len(fresh)]
        n = len(fresh)
        return min(fresh, key=lambda e: (load.get(e.get("stamp"), 0), (fresh.index(e) - h) % n))

    def _tell(self) -> None:
        """Where this run is now, for the driver's count (a failed write is only a stale count)."""
        if self.report is None or self.current is None:
            return
        try:
            tmp = self.report.with_name(self.report.name + ".tmp")
            tmp.write_text(json.dumps({"stamp": self.current.get("stamp"), "gpu": self.current.get("gpu"),
                                       "at": time.time()}), encoding="utf-8")
            os.replace(tmp, self.report)
        except OSError:
            pass

    def _failed(self, e: dict[str, Any], started: float, why: str) -> None:
        self.bad.add(self._key(e))
        self.steps.append({"endpoint": e.get("url"), "stamp": e.get("stamp"), "failed": why[:300],
                           "seconds": round(time.time() - started, 2)})
        print(f"[pooled] {e.get('url')} failed ({why[:120]}); moving to another endpoint", file=sys.stderr)
        time.sleep(2)
