"""Step 3 (README.md): four weeks of what happened in each persona's app (to-do category: with their to-dos) — the
user's state.

    python3 s3_logs.py [--workers 6]   # resumes: skips personas that already have a log

Each log line is "YYYY-MM-DD Ddd HH:MM | <who>: <what>", where <who> says whose event it is:
said (told the assistant that works inside the app), did (done on the app's own screens) or app
(done by the app itself). Which screen features a person uses follows their tool habit, from the
category's feature list (common.APP_FEATURES; to-do: data/app_features.json, the features common to to-do apps).
The moment and request writers (steps 4 and 5) read the same log. Writes data/logs/<pid>.txt and data/logs.jsonl (meta). A log outside
the category's line bounds (to-do: 90-180 lines), out of its four-week window or out of order is redone.
The app category (../../categories/, chosen by DATAACT_CATEGORY, default todo) gives the prompt's words and
examples and those bounds; data/ is its users folder.
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "requests" / "scripts"))  # common, needs
from common import (APP_FEATURES, CATEGORY, USERS, append_jsonl, claude, fill, load_json, read_jsonl,  # noqa: E402
                    run_parallel)

FEWEST_LINES, MOST_LINES = CATEGORY.LOG_LINES
PROMPT = fill("""Below is a profile of a person who keeps their ${THINGS} in ${AN_APP} on their phone. They use the app's own screens, and they also have a personal assistant that works inside the app. Write a log of everything that happened with their ${THINGS} over four weeks, from {start} ({start_dow}) to {end} ({end_dow}).

Profile:
{card}

How they keep track of things: {habit_desc}

What ${AN_APP} lets people do on its own screens:
{features}

Rules:
- One line per event, exactly in this form: "YYYY-MM-DD Ddd HH:MM | <who>: <what>", for example "{example}". <who> is one of:
  - said: something the person told the assistant, in their own words and voice from the profile;
  - did: something the person did on the app's own screens, described plainly;
  - app: something the app did by itself, such as ${APP_EVENTS}.
- On the screens the person uses only the things above that fit how they keep track of things: ${HABIT_USE}. Do not use every one.
- Mix the three kinds as this person would: they talk to the assistant for much of it and use the screens for the rest.
- Write ${fewest} to ${most} lines across the four weeks, oldest first: some days several, busy days more, quiet days none.
- Mix what people really tell such an assistant: ${SAID_MIX}.
- Include ordinary loose ends: ${LOOSE_ENDS}.
- By the end of the four weeks ${OPEN_AT_END}.
- Keep it consistent with the profile's week, household and current situation.
- Do not name any app, product or brand, and say what the app has in plain words (${PLAIN_WORDS}), not by a product's name for it.
Output only the log lines.""", fewest=FEWEST_LINES, most=MOST_LINES)

LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{2}):(\d{2}) \| (said|did|app): \S")


def card_text(card: dict) -> str:
    return "\n".join(f"{k}: {' '.join(v) if isinstance(v, list) else v}" for k, v in card.items())


def check(text: str, start: dt.date, end: dt.date) -> list[str]:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    problems, prev = [], ""
    for l in lines:
        m = LINE.match(l)
        if not m:
            problems.append(f"bad line: {l[:80]}")
            continue
        d = dt.date.fromisoformat(m.group(1))
        if not start <= d <= end:
            problems.append(f"out of window: {l[:40]}")
        if d.strftime("%a") != m.group(2):
            problems.append(f"wrong weekday: {l[:40]}")
        stamp = l[:21]
        if stamp < prev:
            problems.append(f"out of order: {l[:40]}")
        prev = stamp
    if not FEWEST_LINES <= len(lines) <= MOST_LINES:
        problems.append(f"{len(lines)} lines, want {FEWEST_LINES}-{MOST_LINES}")
    return problems


def features_text() -> str:
    """The screen features of the category's feature list, in plain words (common.APP_FEATURES)."""
    return "\n".join(f"- {f['plain']}" for f in load_json(APP_FEATURES)["features"])


def one(args) -> dict:
    p, card = args
    start, end = dt.date.fromisoformat(p["log_start"]), dt.date.fromisoformat(p["log_end"])
    example = f"{(start + dt.timedelta(days=3)).isoformat()} {(start + dt.timedelta(days=3)).strftime('%a')} 07:40 | said: ..."
    prompt = PROMPT.format(start=start, start_dow=start.strftime("%a"), end=end,
                           end_dow=end.strftime("%a"), card=card_text(card),
                           habit_desc=p["habit_desc"], features=features_text(), example=example)
    for attempt in range(3):
        text, meta = claude(prompt)
        problems = check(text, start, end)
        if not problems:
            break
        print(p["pid"], "redo", attempt, problems[:3], flush=True)
    else:
        raise RuntimeError(f"{p['pid']}: {problems[:5]}")
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    (USERS / "logs").mkdir(parents=True, exist_ok=True)
    (USERS / "logs" / f"{p['pid']}.txt").write_text("\n".join(lines) + "\n")
    return {"pid": p["pid"], "lines": len(lines), "meta": meta}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--pids", nargs="*", help="only these personas (default: every one without a log)")
    args = ap.parse_args()
    design = {p["pid"]: p for p in load_json(USERS / "design.json")["personas"]}
    cards = {r["pid"]: r["card"] for r in read_jsonl(USERS / "personas.jsonl")}
    done = {r["pid"] for r in read_jsonl(USERS / "logs.jsonl")}
    todo = [(design[pid], cards[pid]) for pid in sorted(cards)
            if pid not in done and (not args.pids or pid in args.pids)]
    failed = []
    for (p, _), res in run_parallel(one, todo, workers=args.workers):
        if isinstance(res, Exception):
            failed.append(p["pid"])
            print(p["pid"], "FAILED", res, flush=True)
            continue
        append_jsonl(USERS / "logs.jsonl", res)
        print(p["pid"], res["lines"], "lines", flush=True)
    print("failed:", failed)


if __name__ == "__main__":
    main()
