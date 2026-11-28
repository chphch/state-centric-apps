"""The two agents' prompts differ only in the interface (../README.md §세 조건이 같게 받는 것; principle 1): state.txt
(the state-centric agent) and api.txt (the API agent) must be the same text once every interface block is taken out.
A block is the lines between a line `{% interface %}` and the next line `{% end %}`; both marker lines are dropped
when a prompt is rendered. Standard library only.

    python3 -I prompt_check.py [STATE.txt API.txt]   exit 0 when they agree, else 1 with the first differences

Also checked: the markers pair up, both prompts have the same number of blocks, the placeholders outside the blocks
are the same, and every placeholder a run fills ({{ name }}, {{ today }}, {{ instruction }}, {{ app }},
{{ app_title }}, {{ zone_text }}) is there. render() is what the runners use to make a run's prompt.
"""
from __future__ import annotations

import difflib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OPEN, CLOSE = "{% interface %}", "{% end %}"
PLACEHOLDER = re.compile(r"\{\{ (\w+) \}\}")
FILLED = ("name", "today", "instruction", "app", "app_title", "zone_text")


def blocks(text: str) -> tuple[list[str], list[list[str]]]:
    """The lines outside the blocks, and each block's lines; raises when the markers do not pair up."""
    outside, inside, current = [], [], None
    for n, line in enumerate(text.splitlines(), 1):
        if line == OPEN:
            if current is not None:
                raise ValueError(f"line {n}: a block opens inside another")
            current = []
        elif line == CLOSE:
            if current is None:
                raise ValueError(f"line {n}: a block closes that was not opened")
            inside.append(current)
            current = None
        elif current is None:
            outside.append(line)
        else:
            current.append(line)
    if current is not None:
        raise ValueError("a block is not closed")
    return outside, inside


def render(text: str, values: dict[str, str]) -> str:
    """The prompt a run gets: marker lines dropped, every placeholder filled; raises on one left unfilled."""
    blocks(text)  # the markers pair up
    kept = "\n".join(line for line in text.splitlines() if line not in (OPEN, CLOSE)) + "\n"
    missing = sorted({m.group(1) for m in PLACEHOLDER.finditer(kept)} - set(values))
    if missing:
        raise ValueError(f"placeholders with no value: {missing}")
    return PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), kept)


def check(state: Path, api: Path) -> list[str]:
    problems = []
    texts = {p.name: p.read_text(encoding="utf-8") for p in (state, api)}
    parsed = {}
    for name, text in texts.items():
        try:
            parsed[name] = blocks(text)
        except ValueError as e:
            problems.append(f"{name}: {e}")
    if problems:
        return problems
    (out_s, in_s), (out_a, in_a) = parsed[state.name], parsed[api.name]
    if len(in_s) != len(in_a):
        problems.append(f"{len(in_s)} interface blocks in {state.name}, {len(in_a)} in {api.name}")
    if out_s != out_a:
        diff = list(difflib.unified_diff(out_s, out_a, state.name, api.name, lineterm="", n=1))
        problems.append("the text outside the interface blocks differs:\n" + "\n".join(diff[:40]))
    for name, (outside, _) in parsed.items():
        have = {m.group(1) for m in PLACEHOLDER.finditer(texts[name])}
        for p in FILLED:
            if p not in have:
                problems.append(f"{name}: no {{{{ {p} }}}}")
    return problems


def main(argv: list[str]) -> int:
    state, api = (Path(argv[1]), Path(argv[2])) if len(argv) == 3 else (HERE / "state.txt", HERE / "api.txt")
    problems = check(state, api)
    for p in problems:
        print(p)
    if not problems:
        outside, inside = blocks(state.read_text(encoding="utf-8"))
        print(f"the prompts agree outside their {len(inside)} interface blocks ({len(outside)} shared lines)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
