"""One-shot `claude -p` calls, the same for every hypothesis (README.md, "claude -p 호출").

Every call runs the `claude` binary from a neutral folder with --safe-mode (no CLAUDE.md, skills, hooks or
MCP servers) and no tools, so the model sees only the prompt — none of this project's documents — and the
calling script acts on its answer. The model is claude-opus-5-5, or the one STATE_CENTRIC_MODEL names. Every call names its effort: the CLI's own default
is picked per model from the server's model catalog and flags, so an unnamed effort can change between runs, and
--safe-mode also leaves out the user's effortLevel setting. The calls made before effort was named (to 2026-10-26)
ran at medium, claude-opus-5-5's catalog default then (README.md, "claude -p 호출"). A call's meta also names the
code and the CLI it ran with (provenance()). Standard library only.

What starts claude is LAUNCH, `claude` itself unless the environment variable STATE_CENTRIC_CLAUDE names a wrapper
command to run instead. A claude command is written as a list that starts with "claude" and run through launch().

The CLI replaces `@/some/path` in a prompt by that file's content, with no tools and with --safe-mode too. The prompts
here carry text that others wrote (user stories, an app's code and rows), so importing this module switches those
attachments off for every claude this process starts; a caller that attaches a file on purpose sets the variable to "".
"""

import functools
import json
import os
import re
import shlex
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

os.environ.setdefault("CLAUDE_CODE_DISABLE_ATTACHMENTS", "1")  # module docstring
MODEL = os.environ.get("STATE_CENTRIC_MODEL") or "claude-opus-5-5"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
NEUTRAL_CWD = Path(tempfile.gettempdir()) / "exoapp_harness_claude_cwd"
EXPERIMENTS = Path(__file__).resolve().parents[2]
LAUNCH = shlex.split(os.environ.get("STATE_CENTRIC_CLAUDE") or "claude")


def launch(cmd: list[str]) -> list[str]:
    """A claude command (a list whose first word is "claude") as LAUNCH runs it."""
    if not cmd or cmd[0] != "claude":
        raise ValueError(f"not a claude command: {cmd[:2]}")
    return [*LAUNCH, *cmd[1:]]


@functools.cache
def provenance() -> dict[str, Any]:
    """What a call ran with, read once per process: the commit of the checkout this file is in, the Python files
    under experiments/ that differ from it (uncommitted or untracked; empty when the code is the commit's), and
    `claude --version`. Each experiment's apps/ folder is left out of that list: it holds what the runs made (the
    apps they ported or built), which that folder records itself, and listing those files made each call's record
    hundreds of paths long. A copy made by `git archive` is no checkout:
    its commit is the COMMIT file beside experiments/, and nothing in it differs from that commit. A value that
    cannot be read is None."""
    def run(*cmd: str) -> str | None:
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            return None
    commit = run("git", "-C", str(EXPERIMENTS), "rev-parse", "HEAD")
    status = run("git", "-C", str(EXPERIMENTS), "status", "--porcelain", "--untracked-files=all", "--", ".",
                 ":(exclude,glob)*/apps/**")
    archived = EXPERIMENTS.parent / "COMMIT"
    if commit is None and archived.is_file():
        commit, status = archived.read_text(encoding="utf-8"), ""
    version = run("claude", "--version")
    return {"commit": commit.strip() if commit else None,
            "uncommitted": None if status is None else sorted(line[3:] for line in status.splitlines()
                                                              if line.endswith(".py")),
            "claude_version": version.strip() if version else None}


class CallFailed(RuntimeError):
    """A call the CLI reported as failed (its JSON has is_error true), with the fields that say why."""

    def __init__(self, out: dict[str, Any]):
        self.subtype = out.get("subtype")
        self.api_error_status = out.get("api_error_status")
        self.text = str(out.get("result") or "")
        self.usage_limit = (self.api_error_status == 429
                            or re.search(r"hit your .{0,40}limit|usage limit|rate limit", self.text, re.I) is not None)
        reason = self.text[:300] or "no message"
        super().__init__(f"{'usage limit: ' if self.usage_limit else ''}{reason} "
                         f"[subtype={self.subtype}, api_error_status={self.api_error_status}]")


def claude(prompt: str, system: str, *, effort: str, retries: int = 3,
           timeout: int = 1200, cache: bool = True) -> tuple[str, dict[str, Any]]:
    """One isolated call at the given effort (one of EFFORTS). Returns (text, meta); meta keeps the models, the
    effort, the usage and the cost. The system prompt goes in through a file: one that carries an app's documents
    can be too long for a command line.

    cache=False runs the CLI with prompt caching off (DISABLE_PROMPT_CACHING=1). The CLI writes the prompt to the
    cache by default, which costs twice the plain input price; a call whose prompt no other call shares never reads
    that entry back, so for it the write is pure cost. A batch whose calls share a long system prompt keeps the
    default, so all but the first read the shared part from the cache."""
    effort = os.environ.get("EXOAPP_EFFORT_OVERRIDE") or effort  # a trial run at a lower effort (developer study)
    if effort not in EFFORTS:
        raise ValueError(f"effort must be one of {EFFORTS}, not {effort!r}")
    NEUTRAL_CWD.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as f:
        f.write(system)
    cmd = ["claude", "-p", "--safe-mode", "--tools", "", "--model", MODEL, "--system-prompt-file", f.name,
           "--effort", effort, "--output-format", "json"]
    env = None if cache else {**os.environ, "DISABLE_PROMPT_CACHING": "1"}
    last: Exception | None = None
    try:
        for attempt in range(retries):
            try:
                res = subprocess.run(launch(cmd), input=prompt, capture_output=True, text=True, timeout=timeout,
                                     cwd=NEUTRAL_CWD, env=env, check=False)  # a failed call shows in its JSON or its absence
                if not res.stdout.strip() and "no account has room" in res.stderr:  # a wrapper that found no account with room
                    raise CallFailed({"subtype": "no_account", "result": f"usage limit: {res.stderr.strip()[:300]}"})
                out = json.loads(res.stdout)
                if out.get("is_error"):
                    raise CallFailed(out)
                if not str(out.get("result") or "").strip():  # a call that ended with no text is not an answer
                    raise CallFailed({**out, "result": f"empty result (stop_reason={out.get('stop_reason')})"})
                meta = {"models": sorted((out.get("modelUsage") or {}).keys()), "effort": effort,
                        "usage": out.get("usage", {}), "cache": cache,
                        "cost_usd": out.get("total_cost_usd"), **provenance()}
                return out["result"].strip(), meta
            except (subprocess.TimeoutExpired, json.JSONDecodeError, RuntimeError, KeyError) as e:
                last = e
                if isinstance(e, CallFailed) and e.usage_limit:
                    break  # waiting seconds does not lift a 5-hour or 7-day limit
                if attempt + 1 < retries:
                    time.sleep(10 * (attempt + 1))
    finally:
        Path(f.name).unlink(missing_ok=True)
    raise RuntimeError(f"claude call failed after {attempt + 1} tries: {last}")


def parse_json(text: str) -> Any:
    """The JSON object or list in a model answer (models sometimes wrap it in prose or a code fence). Only the
    first JSON value is read, so a note after it that holds a bracket of its own does not break the parse."""
    starts = [i for i in (text.find("["), text.find("{")) if i >= 0]
    if not starts:
        raise ValueError(f"no JSON in: {text[:200]}")
    return json.JSONDecoder().raw_decode(text, min(starts))[0]
