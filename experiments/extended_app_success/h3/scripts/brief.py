"""Hypothesis 3's brief for the development agent (../README.md, 개발 agent): the files a build starts from and the
instruction it is given. The two ways get the same developer, purpose, stories and instruction; only the guide and the
files the way writes differ.

    python3 brief.py <way> <dir>      # way: exoapp or api; writes the brief into dir, the instruction into dir/../

dir gets developer.md (the one developer card), purpose.md (the app's purpose, from train stories only), stories.md
(the train stories, numbered, each with its acceptance criteria: Given as givens.py wrote it from the record lines the
criterion relies on, When the request, Then the expected value or each check's value before and after) and guide.md
(the way's building guide).
Nothing else of the experiment goes in: no held-out story, no test request, and no team story id, whose numbering
shows the gaps the held-out stories leave. The instruction for building goes to <dir>.instruction.txt. follow_up()
is the instruction for answering the reviewer's questions (../README.md, 만드는 절차 5) and check_again() the one for a
./check that still fails when a session ends, each for a new session of the developer, its card first.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
DATA = HERE / "stories" / "data"
APP = HERE / "apps" / "snuhcs-course_swpp-2026-project-team-08"  # K is 1 (../stories/scripts/s6_draw.py)
GUIDES = {"exoapp": HERE / "guides" / "state_schema.md", "api": HERE / "guides" / "api.md"}
FILES = {"exoapp": "state_schema.md, and the app code files that it names, next to it",
         "api": "schema.sql, tools.py and tests.py"}

INSTRUCTION = """You are {name}. {card}

You have been asked to build a new app. Its purpose: {purpose}

Everything you have is in this folder. stories.md holds the user stories the people who asked for the app wrote, each with acceptance criteria, and guide.md says how to build the app. The app's users have an assistant that works inside the app for them, through what you build. Each acceptance criterion shows a person's situation (Given: what their app holds, from the lines of their record that matter), what they say to the assistant (When) and what must be true afterwards (Then).

Build the app:
1. Decide what the app does: which stories it takes, which it leaves out, and why. Write this to scope.md.
2. Build it as guide.md says, writing {files}. Write what the app is and what it keeps, not the answer to any one request.
3. Run ./check and fix what it reports until it passes.

No one can answer questions while you build. Where a story or a criterion leaves something open, decide as the stories suggest and write down the assumption in scope.md.
"""

FOLLOW_UP = """A reviewer checked your app against the acceptance criteria and could not settle these questions from the stories and criteria alone:
{questions}

Answer each question in answers.md, change your files where an answer needs it, and run ./check again until it passes.
"""

CHECK_AGAIN = """./check still reports these problems with the app in this folder:
{report}

Fix them, and run ./check again until it passes.
"""


def value_text(value) -> str:
    if value is None:
        return "nothing (no answer)"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def log_lines(pid: str) -> dict[tuple[str, str], str]:
    lines = (re.match(r"^(\d{4}-\d{2}-\d{2}) \w{3} (\d{2}:\d{2}) \| (.*)$", x)
             for x in (APP / "users" / "logs" / f"{pid}.txt").read_text().splitlines())
    return {(m.group(1), m.group(2)): m.group(0) for m in lines if m}


def given_lines(pid: str, relies_on: list[str]) -> list[str]:
    """The record lines a criterion relies on, once each and in time order (relies_on may name a line in two forms)."""
    lines = log_lines(pid)
    keys = sorted({(s[:10], s[-5:]) for s in relies_on} & set(lines))
    return [lines[k] for k in keys]


def excluded() -> set[str]:
    """The requests left out of every config (requests/excluded.jsonl: not gradable, and any other exclusion)."""
    path = APP / "requests" / "excluded.jsonl"
    return {json.loads(x)["cid"] for x in path.read_text().splitlines() if x.strip()} if path.exists() else set()


def givens() -> dict[str, str]:
    """Each criterion's Given (givens.py): the last written one, or the hand decision in givens_fixed.jsonl."""
    out = {}
    for name in ("givens.jsonl", "givens_fixed.jsonl"):
        path = APP / "requests" / name
        if path.exists():
            out.update({r["cid"]: r["given"] for r in map(json.loads, path.read_text().splitlines())})
    return out


def criterion_text(n: int, r: dict, given: str) -> str:
    when = (r.get("scene") or {}).get("time") or ""
    out = [f"Criterion {n}", f"Given: {given}",
           f'When: on {r["today"]}{" at " + when if when else ""}, they say to the assistant: "{r["request"]}"']
    if r.get("answer"):
        out.append(f"Then: the answer is {value_text(r['answer']['value'])}.")
    else:
        out.append("Then, afterwards:")
        out += [f'- "{c["question"]}" goes from {value_text(c["before"])} to {value_text(c["after"])}.'
                for c in r["checks"]]
    return "\n".join(out)


def train_stories() -> list[tuple[int, str, str, list[dict]]]:
    """The train stories as the developer sees them, numbered from 1: (number, story id, text, its acceptance
    criteria in the order stories.md numbers them)."""
    splits = json.loads((APP / "splits.json").read_text())
    text = {s["story_id"]: s["text"] for s in map(json.loads, (DATA / "selected.jsonl").read_text().splitlines())}
    rows = [json.loads(x) for x in (APP / "requests" / "request_set.jsonl").read_text().splitlines() if x.strip()]
    train_users = set(splits["users"]["train"])
    out = excluded()
    rows = [r for r in rows if r["cid"] not in out]
    stories = []
    for i, sid in enumerate(sorted(splits["stories"]["train"]), 1):
        crit = sorted((r for r in rows if r["cell"]["story"] == sid and r["pid"] in train_users and not r.get("excluded")),
                      key=lambda r: r["cid"])
        stories.append((i, sid, text[sid], crit))
    return stories


def stories_text() -> str:
    given = givens()
    parts = ["# User stories", ""]
    for i, _, text, crit in train_stories():
        missing = [r["cid"] for r in crit if r["cid"] not in given]
        if missing:
            sys.exit(f"no Given for {missing}: run givens.py")
        parts += [f"## Story {i}", "", text, "", "Acceptance criteria:", ""]
        parts += [criterion_text(n, r, given[r["cid"]]) + "\n" for n, r in enumerate(crit, 1)]
    return "\n".join(parts).rstrip() + "\n"


def developer() -> dict:
    """The one developer card (../developers/personas.jsonl)."""
    return json.loads((HERE / "developers" / "personas.jsonl").read_text().splitlines()[0])


def follow_up(questions: str) -> str:
    """The instruction for a new session of the developer that answers the reviewer's questions (만드는 절차 5)."""
    card = developer()
    return f"You are {card['name']}. {card['card']}\n\n" + FOLLOW_UP.format(questions=questions)


def check_again(report: str) -> str:
    """The instruction for a new session of the developer when ./check still fails after a session ended."""
    card = developer()
    return f"You are {card['name']}. {card['card']}\n\n" + CHECK_AGAIN.format(report=report)


def write(way: str, folder: Path) -> str:
    card = developer()
    purpose = json.loads((APP / "purpose.json").read_text())["purpose"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "developer.md").write_text(f"# {card['name']}\n\n{card['card']}\n")
    (folder / "purpose.md").write_text(purpose + "\n")
    (folder / "stories.md").write_text(stories_text())
    (folder / "guide.md").write_text(GUIDES[way].read_text())
    instruction = INSTRUCTION.format(name=card["name"], card=card["card"], purpose=purpose, files=FILES[way])
    folder.with_name(folder.name + ".instruction.txt").write_text(instruction)
    return instruction


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in GUIDES:
        sys.exit(__doc__)
    print(write(sys.argv[1], Path(sys.argv[2])))
