"""The coding agent (README §coding agent): a new Claude Code session per bug and condition, in a work folder that holds the
report, the app's files, the visible regression requests, the tools, and, in the one folder `input/`, what the condition
gives (the trace as it is, or the diagnosis). The two conditions' instructions are the same text except for the input
paragraph (render_task); the work folders differ in `input/` only.

The session runs `claude` (Claude Code, claude-opus-5-5, effort high unless a run names another) with its own tools off and one MCP tool, `shell`
(sandbox_mcp.py), that runs commands in a sandbox with no network. The replay daemon (Daemon) answers the sandbox's
tools/sql and tools/replay on a unix socket: it is how the agent reaches the buggy app, the way a developer reaches
a running app, and the only way."""
from __future__ import annotations

import json
import os
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from . import common, trace as tr
from .backend import Backend, norm_rows, same_outcome
from .version import FILES, Version, restamp, for_agent, with_basis

CONDITIONS = ("trace", "process")
INPUT_FILE = {"trace": "input_trace.md", "process": "input_process.md"}


def render_task(condition: str) -> str:
    """The instructions: one text, with the input paragraph of the condition in {{INPUT}}."""
    text = common.prompt_file("coding_agent.md")
    return text.replace("{{INPUT}}", common.prompt_file(INPUT_FILE[condition]).rstrip("\n"))


def version_from_work(work: Path, base: Version, app: Path | None = None) -> Version:
    """The app as the agent left it: the files of app/ over the bug's version (its start state and notes stay). app/
    holds the state spec without its basis (prepare, for_agent); the basis of `base` goes back before anything is
    built, so a copy the agent did not edit is `base` again."""
    app = app or work / "app"
    v = base.copy(base.name + "-edited")
    given = (app / FILES["schema"]).read_text(encoding="utf-8")
    v.schema = with_basis(given, base.schema)
    v.rules = restamp(common.read_json(app / FILES["rules"]), given, v.schema)
    v.doc = restamp(common.read_json(app / FILES["doc"]), given, v.schema)
    v.library = {p.name: p.read_text(encoding="utf-8") for p in sorted((app / "library").glob("*")) if p.is_file()} \
        if (app / "library").is_dir() else {}
    return v


def prepare(work: Path, bug_dir: Path, condition: str, *, trace_file: Path | None = None,
            diagnosis_file: Path | None = None) -> None:
    """Make the work folder for a bug and a condition."""
    if work.exists():
        shutil.rmtree(work)
    (work / "app").mkdir(parents=True)
    (work / "out").mkdir()
    (work / "input").mkdir()
    (work / "regression").mkdir()
    (work / "tools").mkdir()
    for_agent(Version.load(bug_dir / "version")).save(work / "app")
    (work / "app" / "version.json").unlink(missing_ok=True)
    shutil.copy(bug_dir / "report.md", work / "report.md")
    rows = common.read_jsonl(bug_dir / "reference.jsonl")
    visible = [{"id": common.opaque(r["candidate"]["id"]), "user": r["candidate"]["user"], "now": r["candidate"]["now"],
                "request": r["candidate"]["request"], "statements": r["statements"]}
               for r in rows if r["role"] == "visible"]
    common.write_jsonl(work / "regression" / "visible.jsonl", visible)
    for src in sorted((Path(__file__).parent / "tools").iterdir()):
        dst = work / "tools" / src.name
        shutil.copy(src, dst)
        dst.chmod(0o755)
    report = common.read_json(bug_dir / "report.json")
    if condition == "trace":
        text, scope = tr.trace_for(trace_file, report)
        (work / "input" / "trace.jsonl").write_text(text, encoding="utf-8")
        common.write_json(work / "input" / "trace_scope.json", scope)
    elif condition == "process":
        (work / "input" / "diagnosis.json").write_text(tr.diagnosis_for(diagnosis_file), encoding="utf-8")
    else:
        raise ValueError(condition)


# ── the replay daemon ───────────────────────────────────────────────────────────────────────────────────────────
class Daemon:
    """What tools/sql and tools/replay talk to, in the runner's process: the buggy version for `sql --app bug`, the
    agent's edited files for `--app current` and `replay`."""

    def __init__(self, backend: Backend, bug: Version, work: Path, report: dict[str, Any],
                 rows: list[dict[str, Any]], sock_dir: Path):
        self.backend, self.bug, self.work, self.report, self.rows = backend, bug, work, report, rows
        self.sock = sock_dir / "sock"
        self.lock = threading.Lock()
        self.calls = {"sql": 0, "replay": 0}
        self.server: socketserver.ThreadingUnixStreamServer | None = None

    def handle(self, req: dict[str, Any]) -> dict[str, Any]:
        try:
            with self.lock:
                if req.get("op") == "sql":
                    self.calls["sql"] += 1
                    v = self.bug if req.get("app", "bug") == "bug" else version_from_work(self.work, self.bug)
                    user = req.get("user") or self.report["user"]
                    out = self.backend.replay(v, list(req["statements"]), user, self.report["when"], initial=v.initial)
                    return {"results": out["statements"], "error": out.get("error")}
                if req.get("op") == "replay":
                    self.calls["replay"] += 1
                    return {"items": self.replay_items()}
            return {"error": f"unknown op {req.get('op')}"}
        except Exception as e:  # noqa: BLE001 - the tool prints it; the session goes on
            return {"error": f"{type(e).__name__}: {str(e)[:500]}"}

    def replay_items(self) -> list[dict[str, Any]]:
        cur = version_from_work(self.work, self.bug)
        items = []
        for r in self.rows:
            if r["role"] not in ("report", "visible"):
                continue
            c = r["candidate"]
            out = self.backend.replay(cur, r["statements"], c["user"], c["now"], initial=cur.initial,
                                      checks=[x["sql"] for x in c["expected"]["checks"]])
            items.append({"id": ("report: " if r["role"] == "report" else "") + common.opaque(c["id"]), **compare(out, r["reference"])})
        return items

    def start(self) -> None:
        self.sock.parent.mkdir(parents=True, exist_ok=True)
        daemon = self

        class H(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                req = json.loads(self.rfile.readline())
                self.wfile.write((json.dumps(daemon.handle(req), default=str) + "\n").encode())

        self.server = socketserver.ThreadingUnixStreamServer(str(self.sock), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.sock.chmod(0o777)

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()


def compare(out: dict[str, Any], ref: dict[str, Any]) -> dict[str, Any]:
    """{"verdict": "same"|"differs", "detail"}: whether a replay ended as the reference did (README §채점과 판정, 다시 실행
    기준), and where it first differs."""
    a, b = out.get("statements") or [], ref.get("statements") or []
    for i, (x, y) in enumerate(zip(a, b), 1):
        if (x.get("outcome"), x.get("result") if x.get("outcome") == "taken" else None) != \
                (y.get("outcome"), y.get("result") if y.get("outcome") == "taken" else None):
            return {"verdict": "differs", "detail": f"statement {i}: now {x.get('outcome')}"
                    + (f" ({str(x.get('error'))[:120]})" if x.get("error") else "")
                    + f", before {y.get('outcome')}"}
    if len(a) != len(b):
        return {"verdict": "differs", "detail": "a different number of statements ran"}
    if out.get("state_hash") != ref.get("state_hash") or \
            [norm_rows(r) for r in out.get("check_rows") or []] != [norm_rows(r) for r in ref.get("check_rows") or []]:
        return {"verdict": "differs", "detail": "the statements did the same but the data ends differently"}
    return {"verdict": "same", "detail": ""}


def same_as_reference(out: dict[str, Any], ref: dict[str, Any]) -> bool:
    return compare(out, ref)["verdict"] == "same"


# ── the session ─────────────────────────────────────────────────────────────────────────────────────────────────
def summarize_stream(lines: list[str]) -> dict[str, Any]:
    """What the session read and cost, from Claude Code's stream-json: the tool calls, the characters (and an estimate
    of the tokens: 4 characters each, which Claude Code does not report per tool result) of the tool results, and the
    final result event's usage, cost, turns and duration."""
    calls = chars = 0
    result: dict[str, Any] = {}
    for line in lines:
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            calls += sum(1 for b in (ev.get("message") or {}).get("content") or [] if b.get("type") == "tool_use")
        elif ev.get("type") == "user":
            for b in (ev.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    c = b.get("content")
                    chars += len(c) if isinstance(c, str) else sum(len(x.get("text", "")) for x in c or []
                                                                   if isinstance(x, dict))
        elif ev.get("type") == "result":
            result = ev
    return {"tool_calls": calls, "tool_result_chars": chars, "tool_result_tokens_estimate": chars // 4,
            "usage": result.get("usage"), "cost_usd": result.get("total_cost_usd"),
            "turns": result.get("num_turns"), "duration_ms": result.get("duration_ms"),
            "is_error": result.get("is_error"), "subtype": result.get("subtype"),
            "result_text": str(result.get("result") or "")[:2000]}


def session_command(system: Path, mcp: Path, effort: str = common.CODING_EFFORT) -> list[str]:
    """The Claude Code command of a session: the model and effort named in the list (check_llm_calls.py reads it), its
    own tools off, only our MCP server, no settings, skills or memory of the machine. The effort is the design's
    (common.CODING_EFFORT) unless a run names another of common.CODING_EFFORTS."""
    if effort not in common.CODING_EFFORTS:
        raise ValueError(f"effort {effort!r} is not one of {common.CODING_EFFORTS}")
    return ["claude", "-p", "--model", common.MODEL, "--effort", effort,
            "--output-format", "stream-json", "--verbose", "--tools", "", "--mcp-config", str(mcp),
            "--strict-mcp-config", "--allowedTools", "mcp__sandbox__shell", "--permission-mode", "bypassPermissions",
            "--system-prompt-file", str(system), "--setting-sources", "", "--disable-slash-commands",
            "--no-session-persistence"]


def run_session(work: Path, run_dir: Path, condition: str, daemon: Daemon, *, python_home: str | None,
                limit: int = common.CODING_LIMIT_SECONDS, effort: str = common.CODING_EFFORT) -> dict[str, Any]:
    """Run one session and keep what it made in run_dir: the raw stream, the session record (with the effort it ran
    at), the answer, the app's files after (app_after/) and the row fix if any. The session is stopped at `limit`
    seconds."""
    run_dir.mkdir(parents=True, exist_ok=True)
    system = run_dir / "system.md"
    system.write_text(render_task(condition), encoding="utf-8")
    sock_dir = daemon.sock.parent
    mcp = run_dir / "mcp.json"
    common.write_json(mcp, {"mcpServers": {"sandbox": {"command": python_home + "/bin/python3" if python_home else "python3",
                                                       "args": [str(Path(__file__).with_name("sandbox_mcp.py")),
                                                                "--work", str(work), "--sock", str(sock_dir)]
                                                       + (["--python", python_home] if python_home else [])}}})
    cmd = common.shared_llm().launch(session_command(system, mcp, effort))
    daemon.start()
    t0 = time.monotonic()
    timed_out = False
    neutral = Path(tempfile.gettempdir()) / "bug_locating_session_cwd"
    neutral.mkdir(exist_ok=True)
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                cwd=neutral, start_new_session=True)
        try:
            out, err = proc.communicate("Begin.", timeout=limit)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(proc.pid, 9)
            out, err = proc.communicate()
    finally:
        daemon.stop()
    elapsed = time.monotonic() - t0
    (run_dir / "stream.jsonl").write_text(out or "", encoding="utf-8")
    (run_dir / "stderr.log").write_text(err or "", encoding="utf-8")
    summary = summarize_stream((out or "").splitlines())
    if (run_dir / "app_after").exists():
        shutil.rmtree(run_dir / "app_after")
    shutil.copytree(work / "app", run_dir / "app_after")
    for name in ("answer.json", "row_fix.sql"):
        if (work / "out" / name).exists():
            shutil.copy(work / "out" / name, run_dir / name)
    record = {"condition": condition, "model": common.MODEL, "effort": effort, "limit_seconds": limit,
              "elapsed_seconds": round(elapsed, 1), "timed_out": timed_out, "returncode": proc.returncode,
              "daemon_calls": daemon.calls, **summary, "provenance": common.provenance()}
    common.write_json(run_dir / "session.json", record)
    return record


def read_answer(run_dir: Path) -> dict[str, Any] | None:
    """The agent's answer: {"type", "spot"} as written, or None when there is none or it is not JSON."""
    p = run_dir / "answer.json"
    if not p.exists():
        return None
    try:
        a = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return a if isinstance(a, dict) else None
