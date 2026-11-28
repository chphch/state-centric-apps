"""Step 5 (README.md): write one request per (persona, need cell), blind to any app.

    python3 s5_requests.py [--workers 6]

Every request is written by `claude -p`. The writer sees the profile, the log (what was said to the
assistant inside the app, done on the app's screens and done by the app), the moments of today,
one need cell and one feature of the category's feature list (common.APP_FEATURES; to-do: the features common to
to-do apps), drawn with the request's id as seed, so requests spread over the features people use — never an app
name, schema or API.
A question comes with its answer, a change with one to three checks — questions about the to-dos (what people keep
in the app) afterwards with their answers before and after it — all short values that code compares (values.py). A
result whose values break the format is asked again with what is wrong. Resumes; writes data/requests.jsonl. The
app category (../../categories/, chosen by DATAACT_CATEGORY, default todo) gives the prompt's words and examples;
USERS and DATA are its folders (common.py).
"""
import argparse
import datetime as dt
import random
import sys
from pathlib import Path

from common import (APP_FEATURES, DATA, USERS, append_jsonl, claude, fill, load_json, parse_json, read_jsonl,
                    run_parallel)
from needs import ACTIONS, NEED_BY_ID, PEOPLE, TIMES
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "users" / "scripts"))  # s3_logs
from s3_logs import card_text  # noqa: E402
from values import request_problems  # noqa: E402

PROMPT = fill("""This is part of a study of what people would ask a personal assistant that works inside their ${APP} and can see and change everything in it: what they told it, what they did on the app's own screens, and what the app did by itself.

Profile:
{card}

Everything that happened with this person's ${THINGS} over the last four weeks; each line says who did it (said: told the assistant; did: did on the app's own screens; app: the app did by itself):
{log}

Today is {today} ({dow}). Moments of today when they might talk to the assistant:
{moments}

Write one thing this person would say to the assistant today. It should come from this kind of need:
- Need: {need_name} ({need_desc})
- What they want: {action}
- The time it concerns: {time_scope}
- People: {people}
- Something ${APPS} let people do that the request involves: {feature}. If the log shows they have not done it before, the request can be the first time.

First pick the moment above where this need would most naturally come up for this person. Then write what they say at that moment, the way this person would actually say it: their voice, their words, referring to their own things as they described them. Do not name any app, product, feature or field, and do not say how the assistant should do it. It may be a question or an instruction, in one or two sentences.

A program, not a person, will check the result, so every result is a short value worked out from the log, of one of these types:
- number: a count or an amount, in digits; the question fixes what is counted and in which unit (how many weekends, how many dollars);
- date: YYYY-MM-DD;
- time: HH:MM, 24-hour;
- yes_no: yes or no;
- options: one or more of the options the question itself names (for example "${OPTIONS_EXAMPLE}"), in the question's words.
A list of ${ITEMS}, a name the question does not give, an explanation or advice is not a short value.

If they only ask, the request is one question whose answer is one such value, and it asks nothing else.
If they ask for a change, the request does not also ask a question. Give one to three questions someone could ask about their ${THINGS} afterwards, each answered with such a value. Together they show the whole change: when it changes several ${ITEMS}, ask about each of them or ask how many ${ITEMS} are where the change puts them, and when the request says to leave something as it is, ask about that too. Do not ask about anything else, such as what happened before. Give each question's answer as it is now, before the change, and after it; use null when there is nothing to answer about (for example, ${AN_ITEM} that does not exist yet). At least one answer must differ.

The log must settle every value: if a reasonable person could read the request in a way that gives a different value, word the request so that it cannot.

If this kind of need would be unnatural for this person today, set "awkward" to true and say why instead of forcing it.

Answer with JSON only:
{{"moment": <id of the moment you picked>, "request": "...", "answer": <for a question: {{"type": "...", "value": <the value; a list for options>, "options": [<for options: every option the question names, in its words>]}}; for a change: null>, "checks": [<for a change: {{"question": "...", "type": "...", "options": [...], "before": <value>, "after": <value>}}>], "relies_on": ["<date and time of each log line the result depends on>"], "awkward": false, "awkward_reason": ""}}""")

AGAIN = """

Your answer was:
{answer}

It has these problems:
{problems}

Answer again with JSON only, in the same format."""


def items(design: dict) -> list[dict]:
    cards = {r["pid"]: r["card"] for r in read_jsonl(USERS / "personas.jsonl")}
    scenes = {r["pid"]: r["scenes"] for r in read_jsonl(USERS / "scenes.jsonl")}
    features = load_json(APP_FEATURES)["features"]
    out = []
    for p in design["personas"]:
        if p["pid"] not in scenes:
            continue
        log = (USERS / "logs" / f"{p['pid']}.txt").read_text()
        for c in p["cells"]:
            # One common app feature of the category per request, drawn with the request's id as seed.
            out.append({"p": p, "card": cards[p["pid"]], "log": log, "cell": c,
                        "feature": random.Random(c["cid"]).choice(features),
                        "scenes": scenes[p["pid"]]})
    return out


def prompt_for(it: dict) -> str:
    today = dt.date.fromisoformat(it["p"]["today"])
    c = it["cell"]
    need = NEED_BY_ID[c["need"]]
    moments = "\n".join(f"{s['id']}. ({s['time']}) {s['moment']}" for s in it["scenes"])
    return PROMPT.format(card=card_text(it["card"]), log=it["log"], today=today,
                         dow=today.strftime("%a"), moments=moments, need_name=need["name"],
                         need_desc=need["desc"], action=ACTIONS[c["action"]],
                         time_scope=TIMES[c["time"]], people=PEOPLE[c["people"]],
                         feature=it["feature"]["plain"])


def problems(ans, action: str) -> list[str]:
    if not isinstance(ans, dict) or "request" not in ans:
        return ["the answer is not one JSON object with a request"]
    if ans.get("awkward") is True:
        return []
    return request_problems(action, ans["request"], ans.get("answer"), ans.get("checks") or [])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    design = load_json(USERS / "design.json")
    out = DATA / "requests.jsonl"
    done = {r["cid"] for r in read_jsonl(out)}
    todo = [it for it in items(design) if it["cell"]["cid"] not in done]
    print(len(todo), "to write", flush=True)

    def write(it):
        prompt, metas = prompt_for(it), []
        for attempt in range(3):
            text, meta = claude(prompt)
            metas.append(meta)
            try:
                ans = parse_json(text)
            except ValueError:
                continue
            wrong = problems(ans, it["cell"]["action"])
            if not wrong:
                return ans, metas
            prompt = prompt_for(it) + AGAIN.format(answer=text, problems="\n".join(f"- {p}" for p in wrong))
        raise RuntimeError("no valid answer")

    n_ok = 0
    for it, res in run_parallel(write, todo, workers=args.workers):
        cid = it["cell"]["cid"]
        if isinstance(res, Exception):
            print(cid, "FAILED", res, flush=True)
            continue
        ans, metas = res
        scene = next((s for s in it["scenes"] if str(s["id"]) == str(ans.get("moment"))), None)
        meta = {"models": sorted({m for x in metas for m in x["models"]}), "calls": len(metas),
                "cost_usd": round(sum(x.get("cost_usd") or 0 for x in metas), 4),
                **{k: metas[0].get(k) for k in ("effort", "commit", "uncommitted", "claude_version")}}
        append_jsonl(out, {"cid": cid, "pid": it["p"]["pid"],
                           "cell": {k: it["cell"][k] for k in ("need", "action", "time", "people")},
                           "scene": scene, "feature": it["feature"]["id"], "today": it["p"]["today"],
                           "request": ans["request"],
                           "answer": ans.get("answer") or None, "checks": ans.get("checks") or [],
                           "relies_on": ans.get("relies_on") or [], "awkward": ans.get("awkward") is True,
                           "awkward_reason": ans.get("awkward_reason", ""), "moment": ans.get("moment"),
                           "meta": meta})
        n_ok += 1
        if n_ok % 20 == 0:
            print(n_ok, "written", flush=True)
    print("done:", n_ok, flush=True)


if __name__ == "__main__":
    main()
