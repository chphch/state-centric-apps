"""A stand-in for the `claude` binary, for a dry run of the request materials (README.md §사실의 표·요청·기대 결과) with
no model and no cost: `EXOAPP_CLAUDE="python3 tests/fake_claude.py"` makes ../../shared/eval/llm.py run this file where
it would run `claude -p`, so every stage's own code builds its real prompts, parses the answers and writes its files.

It answers from the prompt alone, with the smallest valid answer of the stage the prompt belongs to (the stage is told
by the system prompt and the prompt's own words), and appends one row per call to $FAKE_CLAUDE_LOG (stage, effort, the
size of the prompt, a hash of it): the dry run counts the calls of each stage from that file. A prompt it does not
know fails the call (is_error), so a stage whose prompt changed stops the dry run instead of passing. Never calls a
model. Standard library only.

    python3 tests/dry_run_step3.py <app> [--pilot]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

LOG = os.environ.get("FAKE_CLAUDE_LOG")


def arg(name: str) -> str:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else ""


def numbered(text: str, start: str) -> list[tuple[int, str]]:
    """The "<n>. <story>" lines after the line that starts with `start`."""
    body = text.split(start, 1)[1]
    return [(int(n), s) for n, s in re.findall(r"^(\d+)\. (.*)$", body.split("\n\nAnswer", 1)[0], re.M)]


def facts_table() -> str:
    """Forty facts, each at its own date and time before "now" (2026-10-19 09:30)."""
    return "\n".join(f"F{i:03d} | 2026-{9 + (i - 1) // 28:02d}-{1 + (i - 1) % 28:02d} 10:{i:02d} | "
                     f"the person did thing {i} | name=value {i}; count={i}" for i in range(1, 41))


def canon(kind: str, options=None, after: bool = False):
    """The value this fake gives a type, the same for the request writer and the value writers so they agree."""
    if kind == "number":
        return 4 if after else 3
    if kind == "date":
        return "2026-10-20" if after else "2026-10-19"
    if kind == "time":
        return "09:45" if after else "09:30"
    if kind == "yes_no":
        return "yes" if after else "no"
    if kind == "options":
        o = list(options or [])
        return [o[1] if after and len(o) > 1 else o[0]]
    raise ValueError(kind)


def draft(prompt: str) -> dict:
    story = re.search(r'made the app:\n"(.*?)"\nThe story comes', prompt, re.S).group(1)
    x = '"external"' in prompt
    h = int(hashlib.sha256(story.encode()).hexdigest(), 16)
    mine = ("notes in my Inbox notebook", "to-dos I have not finished", "tags I use")[h % 3]
    out = {"relies_on": ["2026-09-01 10:01"], "no_data": False, "no_data_reason": ""}
    if x:
        out["outside"] = "The app asks a sync service to upload the notes and gives it the notebook name Inbox."
        if h % 2 == 0:
            return {**out, "action": "external", "request": f"Please upload my {mine} somewhere else.", "answer": None,
                    "checks": []}
    if h % 4 == 1:  # an either-or question answered yes or no (answer_forms)
        return {**out, "action": "ask", "request": "Is my newest note in Inbox or in Archive?",
                "answer": {"type": "yes_no", "value": canon("yes_no"), "options": []}, "checks": []}
    if h % 4 == 2:
        opts = ["Inbox", "Archive"]
        return {**out, "action": "change_one",
                "request": f"Move my newest note to Archive. Which notebook has it, Inbox or Archive, before and after?",
                "answer": None,
                "checks": [{"question": "Which notebook holds my newest note, Inbox or Archive?", "type": "options",
                            "options": opts, "before": canon("options", opts), "after": canon("options", opts, True)}]}
    if h % 4 == 3:
        return {**out, "action": "change_one", "request": f"Delete the oldest of my {mine}.", "answer": None,
                "checks": [{"question": f"How many {mine} do I have?", "type": "number", "before": canon("number"),
                            "after": canon("number", None, True)}]}
    return {**out, "action": "ask", "request": f"How many {mine} do I have? Answer with the number only.",
            "answer": {"type": "number", "value": canon("number"), "options": []}, "checks": []}


def kinds_in(text: str) -> list[tuple[str, list[str]]]:
    """The (type, options) of each "(<kind>)" in a prompt's question list or a key line."""
    out = []
    for m in re.finditer(r"(?:\(|value: )(a number in digits|a date as YYYY-MM-DD|a time of day as HH:MM, 24-hour|"
                         r"yes or no|one or more of these options, in these words, as a list: [^)\n]*?)(?:\)|\.\n)",
                         text):
        k = m.group(1)
        if k.startswith("one or more"):
            out.append(("options", re.findall(r'"([^"]+)"', k)))
        else:
            out.append(({"a number in digits": "number", "a date as YYYY-MM-DD": "date",
                         "a time of day as HH:MM, 24-hour": "time", "yes or no": "yes_no"}[k], []))
    return out


def reply(system: str, prompt: str):
    if system.startswith("You write realistic test data"):
        return "facts-write", facts_table()
    if system.startswith("You check whether a table of test data"):
        return "facts-check", [{"n": n, "has_data": True, "missing": ""} for n, _ in numbered(prompt, "Stories:\n")]
    if system.startswith("You compare a request with the user story"):
        return "request-story-check", {"verdict": "same", "reason": "the same work"}
    if "Write one thing this person would say to the assistant now" in prompt:
        return "request-draft", draft(prompt)
    if "The table is this person's data before the request" in prompt:
        if "Review the key strictly" in prompt:
            return "expected-review", {"problems": []}
        if "disagree." in prompt:
            raise SystemExit("the fake never makes two writers disagree, so no settle call is expected")
        if '{"value": <the value>' in prompt:
            kind = kinds_in(prompt.split("Take the request", 1)[1])[0]
            return "expected-write", {"value": canon(*kind), "settled": True,
                                      "why": "", "relies_on": ["2026-09-01 Tue 10:01"]}
        questions = prompt.split("each answered with one short value:\n", 1)[1].split("\n\nWork out", 1)[0]
        return "expected-write", {"checks": [{"before": canon(k, o), "after": canon(k, o, True)}
                                             for k, o in kinds_in(questions)], "settled": True, "why": "",
                                  "relies_on": ["2026-09-01 Tue 10:01"]}
    if system.startswith("You read questions people asked"):
        items = re.findall(r"^(U1-\d+): (.*)$", prompt.split("Questions:\n", 1)[1], re.M)
        return "answer-forms", [{"cid": c, "two_options": True, "options": ["in Inbox", "in Archive"], "yes": "in Inbox",
                                 "no": "in Archive", "why": "either can be the whole answer"} for c, _ in items]
    if system.startswith("You review a test set for a personal assistant"):
        if "Carrying this out needs something to happen outside" in prompt:
            return "outside-review", {"problems": []}
        items = re.findall(r"^\[(U1-\d+)\]", prompt.split("Items:\n", 1)[1].split("\n\nAnswer", 1)[0], re.M)
        if "can be taken in two different ways" in prompt:
            return "readings", [{"cid": c, "two_readings": False, "why": "one reading"} for c in items]
        return "gradable", [{"cid": c, "gradable": True, "why": "the app's state settles it"} for c in items]
    if system.startswith("You prepare an experiment's stand-in"):
        if "the request is done only outside the app" in prompt:  # a request that only looks something up
            return "outside-classify", {"kind": "standin", "rule": None, "reason": "a lookup that is shown",
                                        "calls": [{"service": "geocoding", "op": "search", "receives": {"name": "Portland"},
                                                   "returns": {"places": [{"name": "Portland", "lat": 45.5, "lon": -122.7,
                                                                           "region": "Oregon", "country": "US"}]},
                                                   "made_up": "", "times": None}], "must_not": []}
        return "outside-classify", {"kind": "standin", "rule": None, "reason": "a call to a sync service",
                                    "calls": [{"service": "email", "op": "send", "receives": {}, "returns": {"id": "m1"},
                                               "made_up": "", "times": None}], "must_not": []}
    if system.startswith("You decide what the answer to one request must show"):
        return "outside-shown", {"shown": ["Portland"], "reason": "the place the request asks to see"}
    if system.startswith("You check another reader's list"):
        return "outside-shown-check", {"agrees": True, "problems": []}
    if system.startswith("You check another reader's work"):
        return "outside-check", {"agrees": True, "kind": "standin", "problems": []}
    raise SystemExit(f"fake_claude: a prompt it does not know ({system[:80]!r})")


def main() -> int:
    system = Path(arg("--system-prompt-file")).read_text() if arg("--system-prompt-file") else ""
    prompt = sys.stdin.read()
    try:
        stage, answer = reply(system, prompt)
    except (SystemExit, AttributeError, IndexError, KeyError, ValueError) as e:  # an unknown or changed prompt
        print(json.dumps({"is_error": True, "subtype": "fake", "result": f"{type(e).__name__}: {e}"}))
        return 0
    if LOG:
        with open(LOG, "a") as f:
            f.write(json.dumps({"stage": stage, "effort": arg("--effort"), "prompt_chars": len(prompt),
                                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}) + "\n")
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    print(json.dumps({"is_error": False, "result": text, "total_cost_usd": 0.0, "usage": {},
                      "modelUsage": {arg("--model") or "fake": {}}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
