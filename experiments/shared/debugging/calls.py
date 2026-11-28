"""The debugging process's model calls (README.md, section 과정; the LLM call table of ../../bug_locating/README.md).
Each goes through shared/eval's one-shot caller (../eval/llm.py: `claude -p --safe-mode --tools ""`, a neutral folder,
the code and the CLI it ran with), with the model and the effort named here and its instructions in prompts/<call>.md.
Nothing here calls a model provider any other way.

    write_checks           step 1: the report's expected result as checks (sees the report and the state schema)
    ask_sentence           step 2: what a rule's sentence requires of one write (sees the sentence, the tables' state
                           schema, the write and the rows it met; never the translated SQL nor the expected result)
    compare_documentation  step 2: the documentation and the state schema against the request (sees the report, the
                           statements, the state schema and the registered documentation; never the translated SQL)
    expected_output        step 2: what an SQL function of the library returns for given arguments (sees only its
                           interface)
    developer              steps 1 and 2: the developer-role LLM answers one review question (developer.py: sees
                           the report with its expected result as what the app must do, the state spec, the state
                           documentation, the translated rules and the process's evidence for that question; never a
                           bug-free version, the original app's code or the user stories). Its instructions and the
                           app's files go in the system prompt, cached, since one diagnosis asks several questions

The request-solving agent that step 2 composes the request again with is not a call of this file: diagnose.py takes
it as a function (confirm.Agent).

Calls(call=...) takes the caller, a function (prompt, system, effort) -> (text, meta); tests give canned answers with
Calls(fake={name: answer or function(prompt)}). Every call is kept in `log` (name, model, effort, the prompt's and the
instructions' sha256, cost) and, with `prompts=` a file, its prompt once in that file.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from exoapp import llmcalls

HERE = Path(__file__).resolve().parent
PROMPTS = HERE / "prompts"
MODEL = "claude-opus-5-5"
EFFORT = {"write_checks": "high", "ask_sentence": "high", "compare_documentation": "high", "expected_output": "high",
          "developer": "high"}
assert MODEL == llmcalls.MODEL, "shared/eval/llm.py calls another model than this file names"

Call = Callable[..., tuple[str, dict[str, Any]]]


def claude(prompt: str, system: str, effort: str, cache: bool = False) -> tuple[str, dict[str, Any]]:
    """One isolated call to claude-opus-5-5 at `effort` (../eval/llm.py claude: MODEL is its model). A prompt no other
    call shares goes uncached (cache=False): writing it to the cache costs twice the plain input price."""
    return llmcalls.llm.claude(prompt, system, effort=effort, cache=cache)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Calls:
    def __init__(self, call: Call | None = None, *, fake: dict[str, Any] | None = None,
                 prompts: Path | None = None):
        self.call = call or claude
        self.fake = fake
        self.prompts = prompts
        self.log: list[dict[str, Any]] = []

    def system(self, name: str) -> str:
        return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")

    def ask(self, name: str, prompt: str, *, system_extra: str | None = None, cache: bool = False) -> Any:
        """The call's answer, parsed as JSON; an answer that is not JSON is asked once more. `system_extra` goes after
        the call's instructions in the system prompt (what several calls of one diagnosis share, cached)."""
        system = self.system(name) + ("\n\n" + system_extra if system_extra else "")
        effort = EFFORT[name]
        started = time.monotonic()
        if self.fake is not None:
            answer = self.fake[name]
            parsed = answer(prompt, system) if callable(answer) and getattr(answer, "sees_system", False) else \
                answer(prompt) if callable(answer) else answer
            self.log.append({"call": name, "model": "fake", "effort": effort, "prompt_sha256": sha256(prompt),
                             "system_sha256": sha256(system), "cost_usd": 0, "ms": 0})
            return json.loads(json.dumps(parsed))
        text, meta = self.call(prompt, system, effort, cache) if cache else self.call(prompt, system, effort)
        try:
            parsed = llmcalls.parse_json(text)
        except ValueError:
            again = prompt + "\n\nAnswer with the one JSON object asked for and nothing else."
            text, meta = self.call(again, system, effort, cache) if cache else self.call(again, system, effort)
            parsed = llmcalls.parse_json(text)
        self.log.append({"call": name, "model": MODEL, "models": meta.get("models"), "effort": effort,
                         "prompt_sha256": sha256(prompt), "system_sha256": sha256(system),
                         "cost_usd": meta.get("cost_usd"), "ms": round(1000 * (time.monotonic() - started)),
                         "commit": meta.get("commit"), "claude_version": meta.get("claude_version")})
        if self.prompts is not None:
            with open(self.prompts, "a", encoding="utf-8") as f:
                f.write(json.dumps({"call": name, "prompt_sha256": sha256(prompt), "system_sha256": sha256(system),
                                    "prompt": prompt, "answer": text}, ensure_ascii=False) + "\n")
        return parsed
