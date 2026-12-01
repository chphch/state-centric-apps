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
  - after each call the run writes its context (that call's prompt and completion tokens) to $POOLED_REPORT; with
    assign.json's "context_budget", a call waits while the contexts of its endpoint's runs (the driver's sum, this
    run's grown by its new turns) would pass the budget and another call is open there, so the cached prefixes of
    the runs between calls are not evicted; it never moves to another endpoint for that;
  - with assign.json's "refresh", as soon as a call returns the same request goes to the same endpoint again with
    max_tokens 1 (a cache refresh, not an agent step: its output is dropped, it takes no call slot, and it is logged
    to model_refreshes.jsonl beside $POOLED_REPORT, outside the run's steps and usage). Its prompt is byte-identical
    to the call's, so it finds the call's prefix, recomputing the last sliding-window blocks if they were already
    reused, and leaves them the most recently freed; the next call, after the agent's tool time, starts warm
    (vLLM 0.25.1's sliding-window cache hit needs the last 1,024 tokens' blocks, which a call frees early). The
    next call waits for its run's refresh to end. With "keep_warm" ({"start": s, "every": n}), while a call is open
    the same max_tokens-1 request goes to its endpoint from s seconds, and no sooner than its prefill may take (the
    part of the prompt the endpoint has not seen: the growth since the run's last call there, or the whole prompt on
    a new endpoint, by the last call's bytes per token, plus "margin" tokens, at "prefill_rate" tokens a second: a
    resend during the prefill finds nothing cached and computes the prompt a second time), then every n seconds,
    and after it returns (the refresh first) every n seconds until the run's next call is sent, for at most
    KEEP_AFTER seconds; a resend that finds under 90% of its prompt cached ends the call's resends, and at most
    "per_endpoint" keep-warm resends are in flight on an endpoint across all runs (a file lock in $POOLED_SLOTS;
    with "call_cap" + "per_endpoint" at most vLLM's sequences, calls and resends never queue there), and a resend
    with no lock free is skipped, never waited for. The refresh runs in the call's own slot, which the call hands
    to it instead of letting it go. With "guard_share" (and "guard_window", "guard_pause" seconds), an endpoint
    whose keep-warm resends computed more than that share of its prompt tokens over the window (calls' and
    resends' uncached tokens, in a ledger in $POOLED_SLOTS shared by all runs) sends no keep-warm resends for the
    pause; refreshes go on. With "big_tokens", a run whose last call, refresh or resend on a prompt over that size
    found under 90% of it cached sends no refresh or resend of such a prompt until one of its calls finds it
    cached again: one cold recompute of a 200k-token prompt holds the endpoint for minutes (a
    keep-warm resend: a call frees its prompt's last sliding-window blocks about 1,000 output tokens in, so a
    refresh after a long call comes too late, and a run's tool time and its wait for a call slot let them go
    again; a resend keeps those blocks at most about n seconds old). At most one resend of a run is in flight, and
    the next call is sent after it; resends take no call slot, their output is dropped, and they are logged to
    model_refreshes.jsonl with "during_call" or "after_call" (the call's index) instead of "step". With "big" ({stamp: [run folders]}, the driver's list of
    conversations over "big_tokens" in the order they grew), a run over that size waits until it is first in its
    endpoint's list;
  - with assign.json's "big_lane" ({"stamp", "tokens", "cap"}), one endpoint takes only conversations over
    "tokens": a run whose conversation has grown past it moves there at its next call when one of the lane's
    "cap" places is free (a file lock in $POOLED_SLOTS it holds to its end), taking one uncached prefill there;
    otherwise it stays where it is. Other runs never move to the lane, the big-conversation wait does not apply
    there, and the lane sends no keep-warm resends (its few conversations fit its cache; refreshes go on);
  - every step records which endpoint served it, how long it took and its tokens, the cached prompt tokens included;
  - a call waits up to CALL_TIMEOUT seconds (a long thinking turn under load took more than runner.Model's 600 s);
    a call that times out is sent again to the same endpoint, which is slow, not gone: moving it sends a long
    conversation, uncached, to an endpoint that already has its own (2026-11-29, seven calls off GPU 3 stalled
    GPUs 0 and 1);
  - with no live endpoint for NO_ENDPOINT seconds the run stops with NoEndpoint and leaves no run.json, so it is run
    again (shared/eval/README.md §agent 실행: a model server that keeps failing ends the run with no run.json).
"""
from __future__ import annotations

import fcntl
import hashlib
import threading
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
KEEP_AFTER = 900  # seconds after a call returns that keep-warm resends go on while no next call is sent
RESEND_TIMEOUT = 300  # seconds a refresh or keep-warm resend may take (a hung one must not hold the next call)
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


COLD = 0.9  # a resend that finds less than this share of its prompt cached is cold: the call's resends end


class _Keeper(threading.Thread):
    """One call's resends (PooledModel's docstring): keep-warm while it is open (after its prefill may be done),
    the refresh when it returns, then keep-warm until stop is set (the next call goes out) or KEEP_AFTER passes;
    one at a time, none after a cold one."""

    def __init__(self, model: "PooledModel", e: dict[str, Any], body: bytes, call: int, start: float, every: float,
                 refresh: bool, per_endpoint: int = 0):
        super().__init__(daemon=True)
        self.model, self.e, self.body, self.call = model, e, body, call
        self.start_after, self.every, self.refresh, self.per_endpoint = start, every, refresh, per_endpoint
        self.cold = False
        self.stop, self.back = threading.Event(), threading.Event()
        self.prompt_tokens: Any = None
        self.slot: Any = None
        self.step = 0

    def returned(self, prompt_tokens: Any, step: int, slot: Any = None) -> None:
        """The call is back; `slot`, its call slot, is the refresh's and is let go after it."""
        self.prompt_tokens, self.step, self.slot = prompt_tokens, step, slot
        self.back.set()

    def _sleep_until(self, due: float, also: threading.Event | None = None) -> bool:
        """False when stop is set (or `also`, which is then left set) before due."""
        while time.time() < due:
            if self.stop.is_set() or (also is not None and also.is_set()):
                return False
            time.sleep(min(0.2, max(0.0, due - time.time())))
        return not self.stop.is_set()

    def _warm(self, extra: dict[str, Any]) -> None:
        warm = read_assign(self.model.state).get("keep_warm")
        if not isinstance(warm, dict) or float(warm.get("every") or 0) <= 0:
            self.cold = True  # keep_warm_every set to 0 (or keep-warm off): open calls stop resending at once
            return
        lane = self.model.lane_of(read_assign(self.model.state))
        if lane is not None and lane["stamp"] == self.e.get("stamp"):
            self.cold = True  # no keep-warm on the big lane
            return
        paused = self.model._guard(self.e.get("stamp") or "none", warm)
        if paused:
            self.model._log_resend({"stamp": self.e.get("stamp"), "gpu": self.e.get("gpu"), **extra,
                                    "kind": "keep_warm", "skipped": paused, "at": round(time.time(), 2),
                                    "seconds": 0})
            return
        row = self.model._resend(self.e, self.body, {**extra, "kind": "keep_warm"}, self.per_endpoint)
        if row is not None and not row.get("skipped") and (
                row.get("failed") or (row.get("cached_tokens") or 0) < COLD * (row.get("prompt_tokens") or 1)):
            self.cold = True  # it computed the prompt again (or failed): no more resends of this call

    def run(self) -> None:
        if self.every > 0:
            due = time.time() + self.start_after
            while not self.cold and self._sleep_until(due, self.back):
                self._warm({"during_call": self.call})
                due = time.time() + self.every
        while not (self.back.is_set() or self.stop.is_set()):
            self.back.wait(0.2)
        if not self.back.is_set():
            return  # a try that failed: no refresh
        back = time.time()
        try:
            if self.refresh:
                self.model._resend(self.e, self.body, {"call_prompt_tokens": self.prompt_tokens,
                                                       "kind": "after_call", "step": self.step})
        finally:
            if self.slot is not None:
                self.slot.close()  # the call's slot goes with the refresh
                self.slot = None
        if self.every <= 0:
            return
        due = time.time() + self.every
        while not self.cold and due - back < KEEP_AFTER and self._sleep_until(due):
            self._warm({"after_call": self.call})
            due = time.time() + self.every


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
        self.context = 0  # tokens of this run's conversation at its last call (prompt + completion)
        self.keeper: _Keeper | None = None  # the last call's refresh and keep-warm resends
        self.last: tuple[str, int, int] | None = None  # the last call's endpoint stamp, body bytes, prompt tokens
        self.big_missed = False  # the run's last attempt on a prompt over keep_warm's big_tokens missed the cache
        self.lane_lock: Any = None  # its place on the big lane, held to the run's end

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
                self._to_lane(live)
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
        one = json.dumps({"model": self.name, "messages": sent, "temperature": 0.0, "seed": self.seed,
                          "max_tokens": 1, "chat_template_kwargs": {"enable_thinking": True}}).encode()
        tries = 0
        while True:
            e = self._pick()
            self._wait_for_room(e, len(body))
            self._wait_if_big(e)
            slot = self._slot(e)
            self._end_keeper()  # the last call's resends cover the wait for the slot; the call goes after them
            a = read_assign(self.state)
            warm = a.get("keep_warm") if isinstance(a.get("keep_warm"), dict) else {}
            start = float(warm.get("start") or 0)
            if warm:
                start = max(start, self._prefill_seconds(e, len(body), warm))
            self.keeper = _Keeper(self, e, one, len(self.steps), start, float(warm.get("every") or 0),
                                  bool(a.get("refresh")), int(warm.get("per_endpoint") or 0))
            self.keeper.start()
            started, handed = time.time(), False
            try:
                request = urllib.request.Request(f"{e['url'].rstrip('/')}/chat/completions", data=body,
                                                 headers={"Content-Type": "application/json",
                                                          "Authorization": "Bearer local-vllm-dummy"})
                with urllib.request.urlopen(request, timeout=self.call_timeout) as response:
                    answer = json.loads(response.read())
                message = answer["choices"][0]["message"]
                handed = True  # the slot goes to the call's refresh
            except urllib.error.HTTPError as err:
                detail = err.read().decode(errors="replace")
                if err.code == 400 and "context length" in detail.lower():
                    raise ContextFull(detail[:300]) from err
                self._failed(e, started, f"HTTP {err.code}: {detail[:200]}")
                self._end_keeper()
                tries += 1
                if tries > 40:
                    raise
                continue
            except (urllib.error.URLError, OSError, KeyError, ValueError) as err:
                slow = isinstance(err, TimeoutError) or isinstance(getattr(err, "reason", None), TimeoutError)
                self._failed(e, started, f"{type(err).__name__}: {err}", move=not slow)
                self._end_keeper()
                tries += 1
                if tries > 40:
                    raise
                continue
            finally:
                if slot is not None and not handed:
                    slot.close()  # the slot's lock goes with the file
            kept = {"role": "assistant", "content": message.get("content") or ""}
            # vLLM 0.25 names it `reasoning`; older servers `reasoning_content`
            reasoning = message.get("reasoning") or message.get("reasoning_content")
            if reasoning:
                kept["reasoning"] = reasoning
            usage = answer.get("usage") or {}
            if usage.get("prompt_tokens"):
                self.last = (e.get("stamp") or "", len(body), int(usage["prompt_tokens"]))
                cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
                self._ledger(e.get("stamp") or "none", "call", int(usage["prompt_tokens"]) - cached)
                self._attempt(int(usage["prompt_tokens"]), cached)
            self.context = int(usage.get("prompt_tokens") or 0) + int(usage.get("completion_tokens") or 0)
            self._tell()
            details = usage.get("prompt_tokens_details") or {}
            self.steps.append({"endpoint": e.get("url"), "stamp": e.get("stamp"), "gpu": e.get("gpu"),
                               "seconds": round(time.time() - started, 2),
                               "prompt_tokens": usage.get("prompt_tokens"),
                               "cached_tokens": details.get("cached_tokens"),
                               "completion_tokens": usage.get("completion_tokens")})
            self.keeper.returned(usage.get("prompt_tokens"), len(self.steps), slot)  # its refresh's slot
            return kept, usage

    def _prefill_seconds(self, e: dict[str, Any], body_bytes: int, warm: dict[str, Any]) -> float:
        """How long the call's prefill may take: the tokens the endpoint has not seen (the growth since this run's
        last call there, else the whole prompt; by that call's bytes per token, else 3), plus the margin, at the
        conservative prefill rate."""
        per_token = self.last[1] / self.last[2] if self.last else 3.0
        seen = self.last[1] if self.last and self.last[0] == (e.get("stamp") or "") else 0
        tokens = max(0, body_bytes - seen) / max(per_token, 1.0) + float(warm.get("margin") or 0)
        return tokens / max(float(warm.get("prefill_rate") or 500), 1.0)

    def _end_keeper(self) -> None:
        """No further resend of the last call; one in flight ends first."""
        if self.keeper is not None:
            self.keeper.stop.set()
            self.keeper.join()
            self.keeper = None

    def _resend(self, e: dict[str, Any], body: bytes, extra: dict[str, Any], per_endpoint: int = 0) -> dict:
        """The request with max_tokens 1; what it found in the cache, logged beside the report (and returned).
        With per_endpoint, only while one of the endpoint's that many resend locks is free, else skipped."""
        started, row = time.time(), {"stamp": e.get("stamp"), "gpu": e.get("gpu"), **extra}
        big = self._big_tokens()
        if big and self.big_missed and self._tokens_of(len(body)) > big:
            row.update(skipped=f"a prompt over {big} tokens after the run's last attempt on one missed",
                       at=round(started, 2), seconds=0)
            self._log_resend(row)
            return row
        locks = []
        stamp = e.get("stamp") or "none"
        if per_endpoint > 0 and self.slots is not None:
            locks.append(self._try_lock([f"{stamp}.resend.{k}.lock" for k in range(per_endpoint)]))
        if any(x is None for x in locks):
            for x in locks:
                if x is not None:
                    x.close()
            row.update(skipped="the endpoint's resends are all in flight", at=round(started, 2), seconds=0)
            self._log_resend(row)
            return row
        try:
            request = urllib.request.Request(f"{e['url'].rstrip('/')}/chat/completions", data=body,
                                             headers={"Content-Type": "application/json",
                                                      "Authorization": "Bearer local-vllm-dummy"})
            with urllib.request.urlopen(request, timeout=min(self.call_timeout, RESEND_TIMEOUT)) as response:
                usage = json.loads(response.read()).get("usage") or {}
            row.update(prompt_tokens=usage.get("prompt_tokens"),
                       cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"))
        except Exception as err:  # noqa: BLE001 - a refresh that fails only leaves the next call cold
            row["failed"] = f"{type(err).__name__}: {str(err)[:160]}"
        finally:
            for x in locks:
                x.close()
        row.update(seconds=round(time.time() - started, 2), at=round(started, 2))
        if row.get("prompt_tokens") and not row.get("failed"):
            self._attempt(int(row["prompt_tokens"]), int(row.get("cached_tokens") or 0))
        if row.get("prompt_tokens"):
            self._ledger(stamp, "resend" if row.get("kind") == "keep_warm" else "call",
                         int(row["prompt_tokens"]) - int(row.get("cached_tokens") or 0))
        self._log_resend(row)
        return row

    def _big_tokens(self) -> int:
        warm = read_assign(self.state).get("keep_warm")
        try:
            return int((warm or {}).get("big_tokens") or 0) if isinstance(warm, dict) else 0
        except (TypeError, ValueError):
            return 0

    def _tokens_of(self, body_bytes: int) -> float:
        """A request body's prompt tokens, by the run's last call's bytes per token (else 3)."""
        return body_bytes / max(self.last[1] / self.last[2] if self.last else 3.0, 1.0)

    def _attempt(self, prompt_tokens: int, cached: int) -> None:
        """A call, refresh or resend on a prompt over big_tokens: did it find at least 90% cached?"""
        big = self._big_tokens()
        if big and prompt_tokens > big:
            self.big_missed = cached < COLD * prompt_tokens
        elif big:
            self.big_missed = False

    LEDGER_BUCKET = 300  # seconds a ledger file covers

    def _ledger(self, stamp: str, kind: str, tokens: int) -> None:
        """One line of the endpoint's prompt-token ledger (tokens it computed for a call, or a refresh, or a
        keep-warm resend), shared by every run through $POOLED_SLOTS."""
        if self.slots is None or tokens < 0:
            return
        now = time.time()
        try:
            with open(self.slots / f"{stamp}.ledger.{int(now // self.LEDGER_BUCKET)}", "a") as f:
                f.write(f"{kind} {tokens} {now:.1f}\n")
        except OSError:
            pass

    def _guard(self, stamp: str, warm: dict[str, Any]) -> str | None:
        """Why the endpoint sends no keep-warm resends now (paused), or None."""
        share = float(warm.get("guard_share") or 0)
        if self.slots is None or share <= 0:
            return None
        now = time.time()
        pause = self.slots / f"{stamp}.pause"
        try:
            until, why = pause.read_text().split(" ", 1)
            if now < float(until):
                return why.strip()
        except (OSError, ValueError):
            pass
        window = float(warm.get("guard_window") or 600)
        sums = {"call": 0, "resend": 0}
        for k in range(int((now - window) // self.LEDGER_BUCKET), int(now // self.LEDGER_BUCKET) + 1):
            try:
                lines = (self.slots / f"{stamp}.ledger.{k}").read_text().splitlines()
            except OSError:
                continue
            for line in lines:
                try:
                    kind, tokens, at = line.split()
                    if float(at) >= now - window and kind in sums:
                        sums[kind] += int(tokens)
                except ValueError:
                    continue
        total = sums["call"] + sums["resend"]
        if total and sums["resend"] > share * total:
            why = (f"paused: resends computed {100 * sums['resend'] / total:.0f}% of the endpoint's "
                   f"{total} prompt tokens in {window:.0f} s")
            try:
                tmp = pause.with_name(pause.name + f".{os.getpid()}")
                tmp.write_text(f"{now + float(warm.get('guard_pause') or 600):.1f} {why}")
                tmp.replace(pause)
            except OSError:
                pass
            return why
        return None

    def _try_lock(self, names: list[str]) -> Any:
        """The first of these lock files in $POOLED_SLOTS that is free, held; None when all are held."""
        for name in names:
            f = open(self.slots / name, "a")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return f
            except BlockingIOError:
                f.close()
        return None

    def _log_resend(self, row: dict[str, Any]) -> None:
        if self.report is not None:
            try:
                with open(self.report.with_name("model_refreshes.jsonl"), "a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
            except OSError:
                pass

    def _wait_if_big(self, e: dict[str, Any]) -> None:
        """A conversation over the driver's big_tokens waits while another big one is ahead of it on its endpoint
        (the driver's "big" list, in the order the conversations grew past that size)."""
        while True:
            a = read_assign(self.state)
            limit = a.get("big_tokens")
            if not isinstance(limit, int) or limit < 1 or self.context <= limit or not self.unit:
                return
            lane = self.lane_of(a)
            if lane is not None and lane["stamp"] == e.get("stamp"):
                return  # the big lane holds several
            ahead = (a.get("big") or {}).get(e.get("stamp") or "", [])
            if self.unit not in ahead or ahead[0] == self.unit:
                return
            time.sleep(5)

    def _calls_open(self, stamp: str, cap: int) -> int:
        """Calls open on the endpoint now: its slots another call holds (a slot taken and given back at once is
        free)."""
        busy = 0
        for k in range(cap):
            path = self.slots / f"{stamp}.{k}.lock"
            if not path.exists():
                continue
            with open(path, "a") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(f, fcntl.LOCK_UN)
                except BlockingIOError:
                    busy += 1
        return busy

    def _wait_for_room(self, e: dict[str, Any], body_bytes: int) -> None:
        """Wait while this call would take the endpoint's contexts past the budget, as long as another call is open
        there (an endpoint with no open call always takes the next one, so the runs on it always move on)."""
        while True:
            a = read_assign(self.state)
            budget, cap = a.get("context_budget"), a.get("call_cap")
            if not isinstance(budget, int) or budget < 1 or self.slots is None or not isinstance(cap, int):
                return
            stamp = e.get("stamp") or "none"
            total = int((a.get("context") or {}).get(stamp) or 0)
            mine = max(self.context, body_bytes // 4)  # this call's prompt, about 4 bytes a token
            if total - self.context + mine <= budget or self._calls_open(stamp, cap) == 0:
                return
            time.sleep(5)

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

    @staticmethod
    def lane_of(a: dict[str, Any]) -> dict[str, Any] | None:
        lane = a.get("big_lane")
        return lane if isinstance(lane, dict) and lane.get("stamp") else None

    def _to_lane(self, live: list[dict[str, Any]]) -> None:
        """A conversation past the lane's size moves to the big lane when a place there is free."""
        lane = self.lane_of(read_assign(self.state))
        if lane is None or self.lane_lock is not None or self.slots is None or self.current is None:
            return
        if self.current.get("stamp") == lane["stamp"] or self.context <= int(lane.get("tokens") or 0):
            return
        target = next((e for e in live if e.get("stamp") == lane["stamp"] and self._key(e) not in self.bad), None)
        if target is None:
            return
        lock = self._try_lock([f"{lane['stamp']}.lane.{k}.lock" for k in range(int(lane.get("cap") or 0))])
        if lock is None:
            return  # the lane is full: it stays where it is
        self.lane_lock, self.current = lock, target
        print(f"[pooled] conversation of {self.context} tokens: moving to the big lane {target.get('url')}",
              file=sys.stderr)
        self._tell()

    def _choose(self, fresh: list[dict[str, Any]], first: bool) -> dict[str, Any]:
        """A first pick: the driver's endpoint for this run when it is among them; any other pick (or no such
        endpoint): the one with the fewest runs in assign.json, ties by the run's id; with no assign.json, by the
        run's id alone."""
        h = int(hashlib.sha256(self.run_id.encode()).hexdigest(), 16)
        a = read_assign(self.state)
        lane = self.lane_of(a)
        if lane is not None and self.lane_lock is None and len(fresh) > 1:
            fresh = [e for e in fresh if e.get("stamp") != lane["stamp"]] or fresh  # the lane is not for it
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
                                       "context": self.context, "at": time.time()}), encoding="utf-8")
            os.replace(tmp, self.report)
        except OSError:
            pass

    def _failed(self, e: dict[str, Any], started: float, why: str, move: bool = True) -> None:
        if move:
            self.bad.add(self._key(e))
        self.steps.append({"endpoint": e.get("url"), "stamp": e.get("stamp"), "failed": why[:300],
                           "seconds": round(time.time() - started, 2)})
        print(f"[pooled] {e.get('url')} failed ({why[:120]}); "
              + ("moving to another endpoint" if move else "sending it again there"), file=sys.stderr)
        time.sleep(2)
