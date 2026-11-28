"""Every `claude` command that the experiments' code builds names its model and its effort (../../REQUIREMENTS.md
§평가, principle 6). The CLI picks an unnamed effort from the server's model catalog and flags, so the same call can
run at a different effort the next time. Files frozen by a pre-registration (any prereg*.sha256 under experiments/)
are skipped: they ran before this check and changing them would stop the frozen runs from starting.

    python3 check_llm_calls.py      # prints each claude command that misses --model or --effort; exit 1 if any

A claude command is a Python list literal that starts with "claude" and holds "-p" (a call to a model, unlike
`claude --version`); flags appended to it later are not seen, so such a command is reported and should name both
flags in the literal. Standard library only.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

EXPERIMENTS = Path(__file__).resolve().parents[1]
REPO = EXPERIMENTS.parent
START = re.compile(r"""\[\s*["']claude["']""")
SKIP_PARTS = ("stories/wikis", "__pycache__")


def frozen() -> set[Path]:
    """The files that some pre-registration froze (paths in prereg*.sha256 are relative to the repo root)."""
    paths = set()
    for listing in EXPERIMENTS.glob("**/prereg*.sha256"):
        for line in listing.read_text().splitlines():
            parts = line.split(maxsplit=1)
            if len(parts) == 2:
                paths.add((REPO / parts[1].strip()).resolve())
    return paths


def literal_at(text: str, start: int) -> str:
    """The list literal opening at start, up to its matching bracket (brackets inside strings are rare enough here
    that a depth count is enough)."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "[":
            depth += 1
        elif text[i] == "]":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return text[start:]


def problems() -> list[str]:
    skip = frozen()
    found = []
    for path in sorted(EXPERIMENTS.rglob("*.py")):
        if path.resolve() in skip or any(part in str(path) for part in SKIP_PARTS) or path.name == Path(__file__).name:
            continue
        text = path.read_text(errors="ignore")
        for m in START.finditer(text):
            literal = literal_at(text, m.start())
            if not any(f"{q}{flag}{q}" in literal for flag in ("-p", "--print") for q in "\"'"):
                continue
            missing = [flag for flag in ("--model", "--effort") if f'"{flag}"' not in literal and f"'{flag}'" not in literal]
            if missing:
                line = text.count("\n", 0, m.start()) + 1
                found.append(f"{path.relative_to(REPO)}:{line}: claude command without {' and '.join(missing)}")
    return found


if __name__ == "__main__":
    found = problems()
    print("\n".join(found) if found else "every claude command outside the frozen files names --model and --effort")
    sys.exit(1 if found else 0)
