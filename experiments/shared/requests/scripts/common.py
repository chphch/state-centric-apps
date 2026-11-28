"""Shared pieces of the request pipeline (../README.md): where the app category's virtual users and request set
live, its words in the prompts, and the model calls and JSON helpers every step uses.

The app category is the one DATAACT_CATEGORY names (default todo; ../../categories/__init__.py), loaded by
needs.py: its folders are USERS and DATA, its feature list APP_FEATURES, and fill() puts its words into a prompt's
${NAME} slots when a step's module is imported. TODOLIST_DATA points both folders at one other folder, such as a
trial run's, which then also holds app_features.json.

Every model call here is blind to the app: Claude runs through the `claude` binary from a neutral
folder with --safe-mode (no CLAUDE.md, skills, hooks or MCP servers) and no tools, so the writer
sees only the prompt. A call's meta also names the code and the CLI it ran with (shared/eval's
provenance(), ../../eval/llm.py, loaded by path so its module name does not clash). Standard
library only.
"""
import importlib.util
import json
import os
import re
import string
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from needs import CATEGORY

EXPERIMENTS = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("eval_llm", EXPERIMENTS / "shared" / "eval" / "llm.py")
_llm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_llm)
# The category's virtual users and the request set written on them (hypothesis 1); the to-do category's are
# shared/users/data and shared/requests/data. TODOLIST_DATA points both at one other folder, such as a
# trial run's.
_TRIAL = os.environ.get("TODOLIST_DATA")
USERS = Path(_TRIAL) if _TRIAL else EXPERIMENTS / CATEGORY.USERS_DATA
DATA = Path(_TRIAL) if _TRIAL else EXPERIMENTS / CATEGORY.REQUESTS_DATA
APP_FEATURES = USERS / "app_features.json" if _TRIAL else EXPERIMENTS / CATEGORY.APP_FEATURES
CLAUDE_MODEL = "claude-opus-5-5"


def fill(template: str, **values) -> str:
    """A prompt with the category's words in its ${NAME} slots, and the values a script gives for slots of its own;
    the prompt's {fields}, filled per call, and its {{ }} stay for str.format. Stops when the prompt needs a slot the
    category leaves None or "" (a step that category does not run)."""
    given = {**vars(CATEGORY), **values}
    names = {m.group("named") or m.group("braced") for m in string.Template.pattern.finditer(template)} - {None}
    empty = sorted(n for n in names if n in given and given[n] in (None, ""))
    if empty:
        raise SystemExit(f"{CATEGORY.__name__} leaves {empty} empty, and this step's prompt needs them")
    return string.Template(template).substitute(given)


SYSTEM = fill("You are a careful writer helping build a realistic study of ${STUDY}. Follow the instructions "
              "exactly and answer in the requested format only.")
NEUTRAL_CWD = Path(tempfile.gettempdir()) / "exp1_new_app_claude_cwd"  # name of the recorded run
EFFORT = "medium"  # the effort the recorded steps ran at (../../eval/README.md, "claude -p 호출")


def claude(prompt: str, retries: int = 3, timeout: int = 900) -> tuple[str, dict]:
    """One isolated `claude -p` call at EFFORT. Returns (text, meta) where meta keeps the models, the effort and
    usage."""
    NEUTRAL_CWD.mkdir(parents=True, exist_ok=True)
    cmd = ["claude", "-p", "--safe-mode", "--tools", "", "--model", CLAUDE_MODEL,
           "--system-prompt", SYSTEM, "--effort", EFFORT, "--output-format", "json"]
    last = None
    for attempt in range(retries):
        try:
            res = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                                 timeout=timeout, cwd=NEUTRAL_CWD)
            out = json.loads(res.stdout)
            if out.get("is_error"):
                raise RuntimeError(str(out.get("result"))[:300])
            meta = {"models": sorted((out.get("modelUsage") or {}).keys()), "effort": EFFORT,
                    "usage": out.get("usage", {}), "cost_usd": out.get("total_cost_usd"), **_llm.provenance()}
            return out["result"].strip(), meta
        except (subprocess.TimeoutExpired, json.JSONDecodeError, RuntimeError, KeyError) as e:
            last = e
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"claude call failed after {retries} tries: {last}")


def parse_json(text: str):
    """The JSON object or list in a model answer. Models sometimes wrap it in prose, and that prose can hold brackets
    of its own ('After: ["my checking"].' before the answer), so a fenced ```json block is read first, then the span
    from the first bracket to the last, then the first object that parses."""
    fenced = re.search(r"```(?:json)?\s*\n(.*?)```", text, re.DOTALL)
    if fenced:
        try:
            return json.loads(fenced.group(1))
        except json.JSONDecodeError:
            pass
    starts = [i for i in (text.find("["), text.find("{")) if i >= 0]
    if not starts:
        raise ValueError(f"no JSON in: {text[:200]}")
    start = min(starts)
    end = max(text.rfind("]"), text.rfind("}")) + 1
    try:
        return json.loads(text[start:end])
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for brace in re.finditer(r"\{", text):
        try:
            return decoder.raw_decode(text, brace.start())[0]
        except json.JSONDecodeError:
            continue
    raise ValueError(f"no JSON in: {text[:200]}")


def run_parallel(fn, items, workers: int = 6):
    """Run fn over items with a thread pool; yields (item, result or exception) as they finish."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fn, it): it for it in items}
        for fut in as_completed(futures):
            try:
                yield futures[fut], fut.result()
            except Exception as e:  # noqa: BLE001 — the caller records and retries failures
                yield futures[fut], e


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_json(path: Path):
    return json.loads(path.read_text())


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    os.replace(tmp, path)
