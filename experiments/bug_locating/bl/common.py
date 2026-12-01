"""What every part of the second experiment shares (../README.md): the bug types and counts, seeds, files, the plan the
run follows, and the one place that calls `claude -p` (Llm). Standard library only.

Every model call of this experiment other than the coding agent goes through Llm.ask: it runs the `claude` binary
(../../shared/eval/llm.py: isolated, no tools, model and effort named in code) and appends the call to calls.jsonl with
the code's commit, the CLI's version and the plan, so a run's record says what it ran with (principle 6)."""
from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parents[1]  # experiments/bug_locating
EXPERIMENTS = HERE.parent
SHARED = EXPERIMENTS / "shared"
REPO = EXPERIMENTS.parent
PROMPTS = HERE / "prompts"
MODEL = "claude-opus-5-5"
CODING_EFFORT = "high"  # the design (README §coding agent); `run.py code --effort` runs a session at another
CODING_EFFORTS = ("low", "medium", "high", "xhigh", "max")  # what `claude --effort` takes
CODING_LIMIT_SECONDS = 30 * 60  # README §coding agent: the limit; a session past it counts as not found, not fixed

# Where the experiment's outputs stay (the bug versions, reports, session records): casablanca, not the repository
# (REQUIREMENTS.md §평가, the line on where the run's files go). BUG_LOCATING_OUT overrides it (tests, trial runs).
OUT = Path(os.environ.get("BUG_LOCATING_OUT")
           or "/data/users/hyunwoojung/efficient-agent/2-traces/dataact/bug_locating")

# README §실험 대상: the nine bug types in the order of the debugging README, and how many of each an app gets.
TYPES = ("state documentation", "agent planning", "state schema", "rule sentence", "translated sql", "stale row",
         "state-code link", "code library", "concurrency")
LABEL = {"state documentation": "state documentation", "agent planning": "agent 의 planning",
         "state schema": "state schema", "rule sentence": "상태 규칙의 문장", "translated sql": "옮긴 SQL",
         "stale row": "앞선 버그가 남긴 row", "state-code link": "state 와 코드의 연결",
         "code library": "code library", "concurrency": "동시 실행과 시간 초과"}
COUNTS = {"rule sentence": 4, "translated sql": 4, "state schema": 4, "state documentation": 3, "agent planning": 3,
          "stale row": 3, "state-code link": 3, "code library": 3, "concurrency": 3}
SPOT_TYPES = tuple(t for t in TYPES if t not in ("agent planning", "concurrency"))  # types that have spots
RULE_KINDS = ("access", "trigger", "constraint")
METHODS = ("drop a condition", "wrong boundary or direction", "other column", "wrong target rows",
           "missing or wrong follow-up value", "wrong default or constant")  # README step 3's six
SHAPES = ("unexpected change", "wrong value", "missing change", "accept-refuse reversed", "wrong answer",
          "outside result differs")  # debugging README §이 문서에서 쓰는 말, 차이의 모양
# Which types change the app, so the replay filter applies (README step 3); the others change the document, the
# start state, or nothing.
APP_CHANGING = ("state schema", "rule sentence", "translated sql", "state-code link", "code library")

# README step 3, 동시 실행과 시간 초과: the two ways a concurrency bug is put in, and when each one's rival transaction
# (another session of the same user) runs in the reported request's replay. "cancel": right after the first statement
# of the request's transaction, writing the same rows with the values they hold, so the request's writes are cancelled
# (a serialization failure). "overwrite": right after the request's transaction committed, writing the rows back to
# the values they held before, so the request's change is gone with no error.
CONCURRENCY_WAYS = ("cancel", "overwrite")
RIVAL_AT = ("first statement", "after commit")
WAY_RIVAL_AT = dict(zip(CONCURRENCY_WAYS, RIVAL_AT))


def rival_session(request_id: str | None) -> str:
    """The trace session of a request's rival transaction (real.py replay)."""
    return f"rival-{request_id}"


def writes(sql: str) -> bool:
    """Whether a statement may change the state (anything but a read or a transaction control)."""
    first = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
    return bool(first) and first not in ("SELECT", "GET", "WITH", "SHOW", "BEGIN", "START", "COMMIT", "ROLLBACK",
                                        "END", "SAVEPOINT", "RELEASE")


# One effort per call, written here so a run's code names it (check_llm_calls.py reads the literal command lists).
EFFORT = {"request writer": "high", "bug injector": "high", "injection check": "high"}


def sha256_text(text: str | bytes) -> str:
    return hashlib.sha256(text if isinstance(text, bytes) else text.encode("utf-8")).hexdigest()


def opaque(request_id: str) -> str:
    """The name a request has in the trace and the report: candidate ids carry the type and spot of the place they
    were written for, which must not reach the coding agent."""
    return "req-" + sha256_text(request_id)[:10]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def seeded(*parts: Any) -> random.Random:
    """A generator fixed by its parts (a seed, a type, an app): the same parts give the same draws on any machine."""
    return random.Random(int(sha256_text("|".join(str(p) for p in parts))[:16], 16))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(value, indent=1, ensure_ascii=False, sort_keys=True, default=str) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def append_jsonl(path: Path, row: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def refinement(app: str) -> dict[str, Any]:
    """The places that shaped the debugging process and so are left out of the measured bugs (README §타당성 위협):
    refinement/<app>.json holds {"spots": {bug type: [spot id, ...]}, "candidates": [request candidate id, ...]}, the
    candidates being the places of the types that have no spot (agent planning, concurrency). An app without a file
    leaves nothing out."""
    f = HERE / "refinement" / f"{app}.json"
    data = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    return {"spots": data.get("spots") or {}, "candidates": data.get("candidates") or []}


def without_left_out(ordered: dict[str, list[dict[str, Any]]], left_out: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """`ordered` (spots.json's lists) without the spots of `left_out` (refinement())."""
    return {t: [s for s in lst if s["id"] not in (left_out.get("spots") or {}).get(t, [])]
            for t, lst in ordered.items()}


def read_jsonl(path: Path) -> list[Any]:
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: Iterable[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


# ── the plan a run follows (principle 6) ───────────────────────────────────────────────────────────────────────
PLAN_DOCS = ("REQUIREMENTS.md", "experiments/bug_locating/README.md", "experiments/shared/debugging/README.md")
PLAN_FILE = "PLAN.json"  # beside COMMIT in a copy that scripts/casa.py deployed


def _git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=True).stdout


def plan_at(commit: str) -> dict[str, Any]:
    """The plan as a commit holds it: the last commit that changed any plan document, and each document's last
    commit and sha256 (the same record the app builder keeps, ../../shared/app_builder/runs.py plan_at)."""
    version, date = _git("log", "-1", "--format=%H %cI", commit, "--", *PLAN_DOCS).decode().split()
    docs = []
    for path in PLAN_DOCS:
        last = _git("log", "-1", "--format=%H", commit, "--", path).decode().strip()
        docs.append({"path": path, "last_changed": last, "sha256": sha256_text(_git("show", f"{commit}:{path}")),
                     "uncommitted": False})
    return {"version": version, "date": date, "uncommitted": False, "docs": docs}


def plan() -> dict[str, Any] | None:
    """The plan this run follows: in a deployed copy (no git) its PLAN.json; in a checkout, each document as the
    working tree holds it, marked uncommitted when it differs from HEAD."""
    if not (REPO / ".git").exists():
        f = REPO / PLAN_FILE
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    out = plan_at("HEAD")
    for doc in out["docs"]:
        doc["sha256"] = sha256_text((REPO / doc["path"]).read_bytes())
        doc["uncommitted"] = bool(_git("status", "--porcelain", "--", doc["path"]).strip())
    out["uncommitted"] = any(d["uncommitted"] for d in out["docs"])
    return out


_PROVENANCE: dict[str, Any] | None = None


def provenance() -> dict[str, Any]:
    """The code's commit and the files that differ from it, the CLI's version (../../shared/eval/llm.py), and the
    plan. Read once per process."""
    global _PROVENANCE
    if _PROVENANCE is None:
        _PROVENANCE = {**shared_llm().provenance(), "plan": plan()}
    return _PROVENANCE


def shared_llm():
    """../../shared/eval/llm.py (its folder is named eval, so it cannot be imported as a package)."""
    if str(SHARED / "eval") not in sys.path:
        sys.path.insert(0, str(SHARED / "eval"))
    import llm  # noqa: PLC0415
    return llm


# ── model calls ────────────────────────────────────────────────────────────────────────────────────────────────
class Llm:
    """The experiment's calls through `claude -p` (never the API): ask(name, ...) runs one call at the effort EFFORT
    names for it and appends it to calls.jsonl. A test passes `call` to run offline."""

    def __init__(self, log: Path | None = None,
                 call: Callable[[str, str, str], tuple[str, dict[str, Any]]] | None = None):
        self.log, self.call, self.count = log, call, 0

    def ask(self, name: str, prompt: str, system: str, *, cache: bool = False, tag: str = "") -> str:
        effort = EFFORT[name]
        if self.call is not None:
            text, meta = self.call(name, prompt, system)
        else:
            text, meta = shared_llm().claude(prompt, system, effort=effort, cache=cache)
        self.count += 1
        if self.log is not None:
            append_jsonl(self.log, {"call": name, "tag": tag, "model": MODEL, "effort": effort, "meta": meta,
                                    "answer": text, "prompt_sha256": sha256_text(prompt),
                                    "system_sha256": sha256_text(system),
                                    "provenance": provenance() if self.call is None else None})
        return text

    def json(self, name: str, prompt: str, system: str, **kw: Any) -> Any:
        return shared_llm().parse_json(self.ask(name, prompt, system, **kw))


def prompt_file(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")
