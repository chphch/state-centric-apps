# /// script
# requires-python = ">=3.10"
# dependencies = ["freezegun==1.5.1"]
# ///
"""Run agents on the todolist requests: one CodeAct loop for every arm of an app (README.md, "agent 실행").

The loop is AppWorld's simplified CodeAct (appworld-slm experiments/code/simplified/react_code_agent.py):
  - the prompt is a USER/ASSISTANT demo conversation followed by the task, split into chat messages;
  - each turn the model writes text and a ```python block; only the first block runs (an unterminated
    one at the end is closed), in one Python namespace kept across turns;
  - the block's printed output comes back as "Output:\\n```\\n...\\n```", a failure as its traceback;
  - the assistant message is kept as the model returned it, its reasoning in run.json only: the next turn's
    prompt carries role and content, never an earlier turn's reasoning;
  - the run ends when the code calls apis.supervisor.complete_task(answer=...), or after max_steps, or when
    the conversation no longer fits the model's context (the agent's own doing: graded like running out of
    steps). A model server that keeps failing otherwise stops the run with no run.json, to be run again.
Arms differ only in `apis`, which the app's folder builds (app.py: make_apis): for Tasks.org the API
agent calls the developer's MCP tools, the ExoApp agent SQL over the person's tables. Every run gets a
fresh copy of the virtual user's database (app.py: user_db) and runs at the request's "today" and the
time of its situation, in the app's time zone. The agent's code sees that moment too: each block runs
with Python's clock frozen at it (freezegun, as AppWorld runs agent code) and the process in the app's
time zone, so datetime.now(), date.today() and SQLite's 'localtime' give the user's local time, the
moment ExoApp's SQL 'now' and the MCP server's clock give. Requests the request set leaves out are not
run.

    uv run runner.py --app ../../conversion/tasksorg --arm exoapp|api --out <dir> \\
        [--requests ../requests/data/request_set.jsonl] [--model-url http://localhost:8000/v1]
        [--model <served name>] [--seeds 100 101 102] [--max-steps 40] [--workers N] [--only <cid> ...]
The API arm starts an MCP server per run, run n on port --port + n. Testing with no model:
--fake-model <json list of assistant texts> replays them in order.

The prompt (the app's prompts/<arm>.txt) is plain text with {{ name }}, {{ today }} and {{ instruction }};
it ends with the task. Out: <out>/<arm>/<cid>/seed<n>/run.json.
"""

import argparse
import contextlib
import importlib.util
import io
import json
import linecache
import os
import re
import shutil
import signal
import sys
import time
import traceback
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from apis import Apis, Supervisor, TaskDone  # noqa: E402

# The virtual users (../users/data) and the to-do request set (../requests/data); TODOLIST_DATA
# points both at one other folder, such as a trial run's (../requests/scripts/common.py).
_TRIAL = os.environ.get("TODOLIST_DATA")
USERS = Path(_TRIAL) if _TRIAL else HERE.parent / "users" / "data"
REQUESTS = Path(_TRIAL) if _TRIAL else HERE.parents[1] / "shared" / "requests" / "data"
FULL_CODE = re.compile(r"```python\n(.*?)```", re.DOTALL)
PARTIAL_CODE = re.compile(r".*```python\n(.*)", re.DOTALL)
EXEC_TIMEOUT = 120  # seconds one code block may run


def load_app(path: Path) -> ModuleType:
    """An app's folder's app.py (README.md, "코드")."""
    spec = importlib.util.spec_from_file_location("app", path.resolve() / "app.py")
    if spec is None or spec.loader is None:
        raise SystemExit(f"no app.py in {path}")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.resolve()))
    spec.loader.exec_module(module)
    return module


# ── the loop ────────────────────────────────────────────────────────────────────
def text_to_messages(text: str) -> list[dict[str, Any]]:
    """AppWorld's prompt format: sections headed USER:/ASSISTANT:/SYSTEM: become chat messages."""
    messages: list[dict[str, Any]] = []
    last = 0
    for m in re.finditer("(USER|ASSISTANT|SYSTEM):\n", text, flags=re.IGNORECASE):
        if not messages and m.start() != 0:
            raise ValueError(f"the prompt starts with no role: {text[:m.start()]!r}")
        if messages:
            messages[-1]["content"] = text[last : m.start()]
        messages.append({"role": m.group(1).lower(), "content": None})
        last = m.end()
    messages[-1]["content"] = text[last:]
    return messages


def extract_code(text: str) -> tuple[str, str]:
    """The first ```python block and the text cut after it; an unterminated block at the end is closed."""
    full = FULL_CODE.search(text)
    if full:
        return full.group(1).strip(), text[: full.end()]
    partial = PARTIAL_CODE.match(text)
    if partial:
        return partial.group(1).strip(), text.rstrip("\n") + "\n```"
    return "", text


@contextlib.contextmanager
def frozen_clock(now: datetime) -> Iterator[None]:
    """Python's clock frozen at `now` (a time with its zone), as AppWorld freezes it for agent code with
    freezegun: datetime.now() and date.today() give the local time, time.time() the instant. Two freezegun
    1.5 quirks are fixed while it runs: now(tz) adds the local offset to the zone's time too
    (FakeDatetime.now), and localtime() uses the zone's standard offset, an hour off in summer time
    (fake_localtime). freezegun is imported here, so grade.py and convert_logs.py, which import this file,
    do not need it."""
    from freezegun import api, freeze_time

    fake_now = api.FakeDatetime.__dict__["now"]
    fake_localtime = api.fake_localtime

    def now_in(cls: Any, tz: Any = None) -> Any:
        result = fake_now.__func__(cls, tz)
        return result - cls._tz_offset() if tz is not None else result

    def localtime(t: float | None = None) -> time.struct_time:
        return api.real_localtime(api.fake_time() if t is None else t)

    api.FakeDatetime.now = classmethod(now_in)
    api.fake_localtime = localtime
    try:
        with freeze_time(now, tz_offset=now.utcoffset()):
            yield
    finally:
        api.FakeDatetime.now = fake_now
        api.fake_localtime = fake_localtime


def run_code(code: str, namespace: dict[str, Any], now: datetime | None = None) -> str:
    """Run one block in the namespace, Python's clock frozen at `now` (a time with its zone) when given."""
    out = io.StringIO()
    clock = frozen_clock(now) if now is not None else contextlib.nullcontext()

    def timeout(signum: int, frame: Any) -> None:
        raise TimeoutError(f"the code ran for more than {EXEC_TIMEOUT} seconds and was stopped")

    # The traceback shows the failing line of the block, as AppWorld's shell does.
    linecache.cache["<python-input>"] = (len(code), None, code.splitlines(True), "<python-input>")
    previous = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(EXEC_TIMEOUT)
    try:
        with clock, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            exec(compile(code, "<python-input>", "exec"), namespace)
    except TaskDone:
        raise
    except BaseException as e:  # what the agent's code raised, shown as AppWorld shows it
        frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == "<python-input>"]
        lines = "".join(traceback.format_list(frames))
        out.write(f"Execution failed. Traceback:\n{lines}{type(e).__name__}: {e}\n")
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    return out.getvalue()


class ContextFull(Exception):
    """The model server refused the conversation as longer than the model's context."""


class Model:
    def __init__(self, url: str, name: str, seed: int, max_tokens: int = 8192):
        self.url, self.name, self.seed, self.max_tokens = url.rstrip("/"), name, seed, max_tokens

    def __call__(self, messages: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, int]]:
        # the model sees only role and content: earlier turns' reasoning stays in run.json, not in the prompt
        sent = [{"role": m["role"], "content": m["content"]} for m in messages]
        body = {
            "model": self.name, "messages": sent, "temperature": 0.0, "seed": self.seed,
            "max_tokens": self.max_tokens, "chat_template_kwargs": {"enable_thinking": True},
        }
        for attempt in range(20):
            try:
                request = urllib.request.Request(f"{self.url}/chat/completions", data=json.dumps(body).encode(),
                                                 headers={"Content-Type": "application/json",
                                                          "Authorization": "Bearer local-vllm-dummy"})
                with urllib.request.urlopen(request, timeout=600) as response:
                    answer = json.loads(response.read())
                message = answer["choices"][0]["message"]
                kept = {"role": "assistant", "content": message.get("content") or ""}
                # vLLM 0.25 names it `reasoning`; older servers `reasoning_content`
                reasoning = message.get("reasoning") or message.get("reasoning_content")
                if reasoning:
                    kept["reasoning"] = reasoning
                return kept, answer.get("usage") or {}
            except (urllib.error.URLError, OSError, KeyError) as e:
                if isinstance(e, urllib.error.HTTPError) and e.code == 400:
                    detail = e.read().decode(errors="replace")
                    if "context length" in detail.lower():
                        raise ContextFull(detail[:300]) from e
                if attempt == 19:
                    raise
                print(f"[runner] model call failed ({e}); retrying", file=sys.stderr)
                time.sleep(15)
        raise RuntimeError("unreachable")


class FakeModel:
    def __init__(self, path: Path):
        self.texts = json.loads(path.read_text())
        self.turn = 0

    def __call__(self, messages: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, int]]:
        text = self.texts[min(self.turn, len(self.texts) - 1)]
        self.turn += 1
        return {"role": "assistant", "content": text}, {}


def solve(prompt: str, apis: Apis, supervisor: Supervisor, model: Callable[..., Any], max_steps: int,
          now: datetime | None = None) -> dict[str, Any]:
    messages = text_to_messages(prompt)
    namespace: dict[str, Any] = {"apis": apis, "json": json}
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    steps, stopped = 0, None
    for steps in range(1, max_steps + 1):
        try:
            reply, used = model(messages)
        except ContextFull as e:
            stopped = f"the conversation outgrew the model's context at step {steps}: {e}"
            break
        for key in usage:
            usage[key] += int(used.get(key) or 0)
        code, kept = extract_code(reply["content"])
        reply["content"] = kept + "\n\n"
        messages.append(reply)
        try:
            output = run_code(code, namespace, now)
        except TaskDone:
            break
        newline = "" if output.endswith("\n") else "\n"
        messages.append({"role": "user", "content": "Output:\n```\n" + output + newline + "```\n\n"})
    return {"messages": messages, "steps": steps, "usage": usage, "completed": supervisor.done,
            "status": supervisor.status, "answer": supervisor.answer, "stopped": stopped}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path, required=True, help="the app's folder (with app.py)")
    parser.add_argument("--arm", required=True)
    parser.add_argument("--requests", type=Path, default=REQUESTS / "request_set.jsonl")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model-url", default="http://localhost:8000/v1")
    parser.add_argument("--model", default="gemma-4-31b-it")
    parser.add_argument("--fake-model", type=Path)
    parser.add_argument("--seeds", type=int, nargs="+", default=[100, 101, 102])
    parser.add_argument("--max-steps", type=int, default=40)
    parser.add_argument("--port", type=int, default=8808, help="the first MCP server port; run n uses port + n")
    parser.add_argument("--workers", type=int, default=1, help="runs at once, each in its own process")
    parser.add_argument("--only", nargs="+", help="only these requests (cid)")
    args = parser.parse_args()
    if importlib.util.find_spec("freezegun") is None:  # else every code block fails as if the agent's own error
        parser.error("freezegun is not installed: run with `uv run runner.py` or a venv with its dependencies")

    app = load_app(args.app)
    if args.arm not in app.ARMS:
        parser.error(f"--arm must be one of {app.ARMS}")
    requests = [json.loads(line) for line in args.requests.read_text().splitlines() if line.strip()]
    units = [(request, seed) for request in requests for seed in args.seeds
             if not request.get("excluded") and (not args.only or request["cid"] in args.only)]
    common = {k: getattr(args, k) for k in ("app", "arm", "out", "model_url", "model", "fake_model", "max_steps")}
    if args.workers <= 1:
        for n, (request, seed) in enumerate(units):
            print(run_unit(request=request, seed=seed, port=args.port + n, **common), flush=True)
        return
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(run_unit, request=request, seed=seed, port=args.port + n, **common)
                   for n, (request, seed) in enumerate(units)]
        for future in as_completed(futures):
            print(future.result(), flush=True)


def person_name(pid: str) -> str:
    for line in (USERS / "personas.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["pid"] == pid:
            return row["card"]["name"]
    raise KeyError(pid)


def request_time(request: dict[str, Any]) -> datetime:
    """The request's moment: its "today" at the time of its situation, the user's local time."""
    return datetime.fromisoformat(f"{request['today']} {request['scene']['time']}")


def moment_text(app_module: ModuleType, now: datetime) -> str:
    """A moment as prompts give it: "Wednesday, October 21, 2026, 11:05 PM (US Pacific time)"."""
    return now.strftime("%A, %B %-d, %Y, %-I:%M %p") + f" ({app_module.ZONE_TEXT})"


def run_unit(*, app: Path, arm: str, request: dict[str, Any], seed: int, port: int, out: Path, model_url: str,
             model: str, fake_model: Path | None, max_steps: int) -> str:
    """One request with one seed; writes run.json in its folder (skipped if already there)."""
    app_module = load_app(app)
    out = out / arm / request["cid"] / f"seed{seed}"
    if (out / "run.json").exists():
        return f"[runner] {arm} {request['cid']} seed{seed}: already run"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    db = out / "start.db"
    shutil.copy(app_module.user_db(request["pid"]), db)
    os.environ["TZ"] = str(app_module.ZONE)  # the user's zone for the agent's code and SQLite's 'localtime'
    time.tzset()
    now = request_time(request)
    supervisor = Supervisor()
    apis, calls, close = app_module.make_apis(arm, db, out, supervisor, now, port)
    today = moment_text(app_module, now)
    text = (app_module.prompt_path(arm).read_text().replace("{{ name }}", person_name(request["pid"]))
            .replace("{{ today }}", today).replace("{{ instruction }}", request["request"]))
    llm = FakeModel(fake_model) if fake_model else Model(model_url, model, seed)
    started = time.time()
    try:
        result = solve(text, apis, supervisor, llm, max_steps, now.replace(tzinfo=app_module.ZONE))
    finally:
        close()
    result.update({"cid": request["cid"], "pid": request["pid"], "request": request["request"], "now": now.isoformat(),
                   "arm": arm, "seed": seed, "calls": calls, "wall_seconds": round(time.time() - started, 1),
                   "model": "fake" if fake_model else model})
    (out / "run.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str) + "\n")
    return (f"[runner] {arm} {request['cid']} seed{seed}: steps {result['steps']}, completed {result['completed']}, "
            f"status {result['status']}, answer {str(result['answer'])[:80]!r}")


if __name__ == "__main__":
    main()
