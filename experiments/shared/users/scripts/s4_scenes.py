"""Step 4 (README.md): N_MOMENTS moments of "today" (the day after the log; to-do: 15) when each persona might talk
to their assistant. The moments are independent alternatives; every request is graded on a fresh
copy of the same state, so they need not be consistent with one another.

    python3 s4_scenes.py [--workers 6]   # resumes

Writes data/scenes.jsonl. The app category (../../categories/, chosen by DATAACT_CATEGORY, default todo) gives the
number of moments and the prompt's words for the app and what people keep and talk about in it; data/ is its users
folder.
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "requests" / "scripts"))  # common, needs
from common import (CATEGORY, USERS, append_jsonl, claude, fill, load_json, parse_json, read_jsonl,  # noqa: E402
                    run_parallel)
from s3_logs import card_text  # noqa: E402

N_MOMENTS = CATEGORY.N_MOMENTS
PROMPT = fill("""Below are a profile of a person and four weeks of what happened with their ${THINGS}: what they told the personal assistant that works inside their ${APP} (said), what they did on the app's own screens (did), and what the app did by itself (app). Today is {today} ({dow}), the day after the log ends.

Profile:
{card}

Log:
{log}

Write ${N_MOMENTS} different moments of today when this person might talk to their assistant about ${TOPIC}. Each moment is a short situation (one or two sentences) grounded in their life and in what the log shows: the time of day, where they are, what just happened or is about to happen — which can also be something the app just did or something they just did in it. The moments are independent alternatives; do not chain them. Vary them: morning and evening, at home and out, calm and hurried, planning ahead and looking back.
Do not name any app, product or feature.
Answer with JSON only: a list of ${N_MOMENTS} objects {{"id": <1-${N_MOMENTS}>, "time": "HH:MM", "moment": "..."}}.""")


def one(args) -> dict:
    p, card = args
    today = dt.date.fromisoformat(p["today"])
    log = (USERS / "logs" / f"{p['pid']}.txt").read_text()
    prompt = PROMPT.format(today=today, dow=today.strftime("%a"), card=card_text(card), log=log)
    for attempt in range(3):
        text, meta = claude(prompt)
        try:
            scenes = parse_json(text)
            if len(scenes) == N_MOMENTS and all({"id", "time", "moment"} <= set(s) for s in scenes):
                return {"pid": p["pid"], "today": p["today"], "scenes": scenes, "meta": meta}
            print(p["pid"], "redo", attempt, len(scenes), flush=True)
        except ValueError as e:
            print(p["pid"], "redo", attempt, e, flush=True)
    raise RuntimeError(f"{p['pid']}: no valid scenes")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    design = {p["pid"]: p for p in load_json(USERS / "design.json")["personas"]}
    cards = {r["pid"]: r["card"] for r in read_jsonl(USERS / "personas.jsonl")}
    logs = {r["pid"] for r in read_jsonl(USERS / "logs.jsonl")}
    done = {r["pid"] for r in read_jsonl(USERS / "scenes.jsonl")}
    todo = [(design[pid], cards[pid]) for pid in sorted(cards) if pid in logs and pid not in done]
    for (p, _), res in run_parallel(one, todo, workers=args.workers):
        if isinstance(res, Exception):
            print(p["pid"], "FAILED", res, flush=True)
            continue
        append_jsonl(USERS / "scenes.jsonl", res)
        print(p["pid"], N_MOMENTS, "scenes", flush=True)


if __name__ == "__main__":
    main()
