"""The answer judge of each app category (grade.py --judge; README.md §채점, the answers code cannot read): the frozen
answer_judge.json with the person's assistant named as the category names it (../categories/<name>.py, ASSISTANT)
and nothing else changed, so every category's answers are read with the same prompt, model and effort. The to-do
category's judge is the frozen file itself, and text("todo") gives it byte for byte.

    python3 judges.py write <category> ...   # answer_judge.<category>.json beside the frozen file
    python3 judges.py check                  # each category file is what write gives; todo's is the frozen file

grade_app.py --category <name> grades with path(name). Standard library only.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "answer_judge.json"
SAID = "their to-do assistant"  # how the frozen prompt names the person's assistant
sys.path.insert(0, str(HERE.parent))
import categories  # noqa: E402


def path(category: str) -> Path:
    """The answer judge file of a category."""
    return FROZEN if category == "todo" else HERE / f"answer_judge.{category}.json"


def text(category: str) -> str:
    """The category's answer judge: the frozen file with its name for the assistant."""
    frozen = FROZEN.read_text(encoding="utf-8")
    if frozen.count(SAID) != 1:
        raise SystemExit(f"{FROZEN.name} no longer names the assistant once as {SAID!r}")
    assistant = categories.load(category).ASSISTANT
    if any(c in assistant for c in '"\\\n'):
        raise SystemExit(f"category {category}: ASSISTANT {assistant!r} would need escaping inside the JSON text")
    return frozen.replace(SAID, f"their {assistant}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    w = sub.add_parser("write")
    w.add_argument("categories", nargs="+")
    sub.add_parser("check")
    a = ap.parse_args()
    if a.step == "write":
        for name in a.categories:
            if name == "todo":
                raise SystemExit("todo's judge is the frozen answer_judge.json; it is not written")
            path(name).write_text(text(name), encoding="utf-8")
            print(f"{name}: {path(name).name}")
        return
    bad = [] if text("todo") == FROZEN.read_text(encoding="utf-8") else ["todo: text() is not the frozen file"]
    for found in sorted(HERE.glob("answer_judge.*.json")):
        name = found.name.removeprefix("answer_judge.").removesuffix(".json")
        if found.read_text(encoding="utf-8") != text(name):
            bad.append(f"{name}: {found.name} is not what write gives")
    print("\n".join(bad) if bad else "every category's answer judge is the frozen one with its assistant's name")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
