"""Requests and expected results for one app (README.md §사실의 표·요청·기대 결과).

This is ../../extended_app_success/scripts/requests.py (commit 1b0c05e0) with only these changes, so that it runs
for this experiment's three apps; its text below is the reference's:
  - the app's words: the prompts that named the to-do app or to-dos (DRAFT, FACTS_INTRO, OUTSIDE_SYSTEM,
    OUTSIDE_REVIEW) take the app's category words through common.fill (${APP}, ${ITEMS}, ${AN_ITEM}; categories.py),
    and OUTSIDE's examples of what happens outside the app are the category's OUTSIDE_EXAMPLES; DATAACT_CATEGORY is
    the app's category;
  - the folders: the stories are apps/<app>/stories.jsonl, the outputs OUT/<app>/facts and OUT/<app>/requests
    (env.py); STORY_SUCCESS_SET=pilot keeps every step to the stories of apps/<app>/pilot.json, and every step
    leaves out the stories apps/<app>/held.json holds back until a user decision (held());
  - the calls: step 5's and step 6's caller goes through ../../shared/eval/llm.py, with the same model, system prompt
    and effort (env.py);
  - assemble reads each request's two gradable verdicts for its current text and the hand decisions on split ones
    from judge/check/ instead of judge/excluded.jsonl, and stops while a split one has no decision: the shared
    gradable.py apply rewrites that file from the requests the set still keeps, so a request an earlier round left
    out came back into the run at the next round's apply (2026-11-27: Immich U1-312 to U1-315, ListenBrainz U1-198 and
    wger U1-128 did).

    python3 -I scripts/requests.py <app> draft     [--workers 8]   # step 5 + the story check, per story
    python3 -I scripts/requests.py <app> expected  [--workers 8]   # step 6 on the drafts (the shared s6_expected.py)
    python3 -I scripts/requests.py <app> outside   [--workers 8]   # X requests: the outside-the-app part reviewed
    python3 -I scripts/requests.py <app> assemble                  # request_set.jsonl, judge/request_set.jsonl
    (then the shared gradable.py judge / readings.py with --data requests/judge, through scripts/step.py <app>)
    python3 -I scripts/requests.py <app> regrade                   # not gradable by both -> rewrite once, else out

- draft: for every story the facts did not leave without data (facts/excluded.jsonl), and every X story, one
  `claude -p` call (the shared step 5's caller and system prompt, common.claude, at medium) sees the story, the
  feature it came from (title, what the user can now do), the table of facts and "today" with the time the clock
  stops at — never a version, a table name or another story — and writes one request and its expected result: for a
  question one short value, for a change one to three checks with their values before and after (values.py; a result
  that breaks the format is asked again with what is wrong, three calls). An X story's request also says in words
  what must happen outside the app ("outside"); one that changes and asks nothing in the app is action "external".
  A writer that finds no data for the story in the table says so ("no_data"), and the story leaves the run.
  A separate call at CHECK_EFFORT (../../archived/new_app/scripts/requests.py's CHECK, copied with its sentence about four weeks of
  use changed) sees only the story and the request with its result and says same, partly or different; a request
  that is not "same" is written again with the check's reason, up to TRIES drafts. Tries go to requests/tries.jsonl.
  The kept drafts with a value to settle go to requests/s6/requests.jsonl in step 5's row shape, and the table to
  requests/s6/logs/<PID>.txt in the shape of a log, for step 6.
- expected: the shared s6_expected.py run on requests/s6 (TODOLIST_DATA), with its prompts' four-week log changed
  to the table of facts (FACTS_INTRO and the word swaps in adapt_s6()); everything else is the shared step's,
  including its hand decisions in requests/s6/check/fixed.jsonl.
- outside: for each X request a call at CHECK_EFFORT that did not write it (OUTSIDE_REVIEW) reads the outside part
  against the table and flags what it would bet is wrong; a flag needs a hand decision in
  requests/outside_fixed.jsonl (n, base = sha256 of the outside text, reason, and "outside" corrected, "excluded":
  true or "keep": true).
- assemble: requests/request_set.jsonl, one row per story taken (cid, pid, n, sid, fid, class, cell, scene, today,
  request, answer, checks, outside, relies_on, excluded, exclude_reason), and requests/judge/request_set.jsonl, the
  rows with an in-app result, which the shared graders read (--data requests/judge). requests/excluded.jsonl lists
  every story left out of the agent run and why, including the facts' and the graders' (both gradable passes say not
  gradable after the one rewrite, or a hand decision in judge/check/gradable_decisions.jsonl leaves a split one out)
  and the hand decisions on two readings (requests/readings_fixed.jsonl: cid, request_sha256 = readings.sha of the
  row, exclude or keep, reason), and the requests a README rule leaves out (requests/left_out.jsonl: cid,
  request_sha256 = readings.sha of the row, rule, reason; README.md §사실의 표·요청·기대 결과, e.g. files only on the
  user's devices). A decision lapses when its request is written again.
- regrade: a request both gradable passes find not gradable is written again once with both reasons (draft, then
  expected, assemble and the judges again); a second one leaves the run.

PID names the one person whose data the table is. Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EXPERIMENTS = HERE.parent
APP = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "wger"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import env  # noqa: E402

OUT = env.app_out(APP)
REQ = OUT / "requests"
S6 = REQ / "s6"
SET = os.environ.get("STORY_SUCCESS_SET", "all")  # "pilot": only the stories of apps/<app>/pilot.json
common = env.setup(APP)  # TODOLIST_DATA = S6, the app's category, the caller through llm.py
from common import append_jsonl, claude, parse_json, read_jsonl, run_parallel  # noqa: E402
from values import request_problems, shown  # noqa: E402

llm = common._llm  # the shared caller (../shared/eval/llm.py)
_facts_spec = importlib.util.spec_from_file_location(
    "story_facts", EXPERIMENTS / "extended_app_success" / "scripts" / "facts.py")  # its clock and time zone words
facts = importlib.util.module_from_spec(_facts_spec)
_facts_spec.loader.exec_module(facts)

PID = "U1"
CHECK_EFFORT = "high"
TRIES = 3  # drafts per story: the first and two rewrites after a story check that is not "same"
ACTIONS = ("ask", "change_one", "change_many")

DRAFT = common.fill("""This is part of a study of what people would ask a personal assistant that works inside their ${APP} and can see and change everything in it.

Here is this person's data in the app, as a table of facts; each line gives when it was entered or happened, an id, what it is and its values:
{facts}

Now is {today} ({dow}) {time}, {zone_text}.

Write one thing this person would say to the assistant now that does the work of this user story, written by the people who made the app:
"{story}"
The story comes from this feature: {title}. {user_can_now}

The request asks for what the story's user wants, on this person's own data in the table. If the story wants the app to behave some way from now on, the request asks the assistant to make it so now. Write it the way this person would actually say it, referring to their own things as the table names them. Do not name any app, product, feature or field, and do not say how the assistant should do it. It may be a question or an instruction, in one or two sentences.
{outside}
A program, not a person, will check the result, so every result is a short value worked out from the table, of one of these types:
- number: a count or an amount, in digits; the question fixes what is counted and in which unit (how many ${ITEMS}, how many days);
- date: YYYY-MM-DD;
- time: HH:MM, 24-hour;
- yes_no: yes or no;
- options: one or more of the options the question itself names (for example "recycling or general?"), in the question's words.
A list of ${ITEMS}, a name the question does not give, an explanation or advice is not a short value.

Say whether the request only asks ("ask"), changes one thing ("change_one") or changes several things at once that match some condition ("change_many"){external_action}.
If they only ask, the request is one question whose answer is one such value, and it asks nothing else.
If they ask for a change, the request does not also ask a question. Give one to three questions someone could ask about what the app holds afterwards, each answered with such a value. Together they show the whole change: when it changes several things, ask about each of them or ask how many are where the change puts them, and when the request says to leave something as it is, ask about that too. Do not ask about anything else, such as what happened before. Give each question's answer as it is now, before the change, and after it; use null when there is nothing to answer about (for example, ${AN_ITEM} that does not exist yet). At least one answer must differ.

The table must settle every value: if a reasonable person could read the request in a way that gives a different value, word the request so that it cannot.

If the table holds nothing this story's work could be done on, set "no_data" to true and say why instead of forcing it.

Answer with JSON only:
{{"action": {action_list}, "request": "...", "answer": <for a question: {{"type": "...", "value": <the value; a list for options>, "options": [<for options: every option the question names, in its words>]}}; otherwise null>, "checks": [<for a change: {{"question": "...", "type": "...", "options": [...], "before": <value>, "after": <value>}}>], {outside_field}"relies_on": ["<date and time of each line of the table the result depends on, as YYYY-MM-DD HH:MM>"], "no_data": false, "no_data_reason": ""}}""")

OUTSIDE = common.fill("""
This story also needs something to happen outside what the app holds (${OUTSIDE_EXAMPLES}). Say in "outside" what must happen outside the app for the request to be done: what, and with which values, worked out from the table and the request. A program will check that the app's code was asked to do exactly that. If the request also changes or asks about what the app holds, give its result as below too; if it does neither, its action is "external", with no answer and no checks.
""")

AGAIN = """

Your answer was:
{answer}

It has these problems:
{problems}

Answer again with JSON only, in the same format."""

REDO = """

You wrote this before:
{answer}

{why}
Write it again, in the same format."""
REDO_STORY = "A separate check found that it does not do the story's work ({verdict}): {reason}"
REDO_GRADABLE = ("A separate check found that a program cannot grade it on what the app holds: {reason}. The result "
                 "must show in what the app holds when the question is asked, or after the change.")

# Copied from ../../archived/new_app/scripts/requests.py (CHECK_SYSTEM, CHECK); only the sentence on when the request is said
# changes, since this person's data is a table of facts and not four weeks of use.
CHECK_SYSTEM = "You compare a request with the user story it was written for. Answer with JSON only."
CHECK = """Below is a user story, written by the people who made an app, and a request that a user said to an assistant inside that app, with the result a program will check.

User story: "{story}"

Request: "{request}"
Result checked: {result}

The request is said by a person who has been using the app for a while and already keeps their data in it. When the story is about first setting the app up, the same kind of work done today on what was set up counts as the story's work: entering or changing it if the story enters it, looking it over if the story reviews it.

Does the request do the work that the story's user wants: the same kind of thing, found out or changed in the way the story describes? Answer "same" when it does, "partly" when it does part of it or something next to it, and "different" when it does other work.

Answer with JSON only: {{"verdict": "same" or "partly" or "different", "reason": "<one sentence>"}}"""

OUTSIDE_SYSTEM = common.fill("You review a test set for a personal assistant that works inside a person's ${APP}. Answer with JSON only.")
OUTSIDE_REVIEW = common.fill("""Here is a person's data in their ${APP}, as a table of facts; each line gives when it was entered or happened, an id, what it is and its values:
{facts}

Now is {today} ({dow}) {time}, {zone_text}. The person says to the assistant:
"{request}"

Carrying this out needs something to happen outside what the app holds. A program will check that the app's code was asked to do exactly this:
{outside}

Review this against the table and the request strictly.
1. Correct: does every value in it follow from the table and the request?
2. Settled: would a careful assistant that reads the request reasonably arrive at the same thing, with the same values?
3. Whole: does it say everything that must happen outside the app for the request, and nothing the request does not ask for?
Flag a problem only if you would bet on it after re-reading the table; a matter of taste is fine.

Answer with JSON only:
{{"problems": [{{"criterion": 1, "why": "<one sentence naming the line of the table>"}}]}}""")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def table() -> dict:
    return json.loads((OUT / "facts" / "table.json").read_text())


def facts_text() -> str:
    return (OUT / "facts" / "table.txt").read_text().rstrip()


def when() -> dict:
    t = table()
    day = dt.date.fromisoformat(t["today"])
    return {"today": t["today"], "dow": day.strftime("%a"), "time": t["time"], "zone_text": facts.ZONE_TEXT}


def held() -> set[int]:
    """The stories apps/<app>/held.json holds back until a user decision (its "why"): no step drafts, settles,
    reviews or assembles them while it names them, and their earlier results stay in the outputs."""
    path = HERE / "apps" / APP / "held.json"
    return set(json.loads(path.read_text())["n"]) if path.exists() else set()


def stories() -> list[dict]:
    rows = read_jsonl(HERE / "apps" / APP / "stories.jsonl")
    if SET == "pilot":
        keep = set(json.loads((HERE / "apps" / APP / "pilot.json").read_text())["n"])
        rows = [s for s in rows if s["n"] in keep]
    elif SET != "all":
        raise SystemExit(f"STORY_SUCCESS_SET must be all or pilot, not {SET!r}")
    hold = held()
    return [s for s in rows if s["n"] not in hold]


def no_facts() -> set[int]:
    return {x["n"] for x in read_jsonl(OUT / "facts" / "excluded.jsonl")}


def cid(n: int) -> str:
    return f"{PID}-{n:03d}"


def draft_prompt(s: dict) -> str:
    x = s["class"] == "X"
    return DRAFT.format(facts=facts_text(), story=s["story"], title=s["feature"]["title"],
                        user_can_now=s["feature"]["user_can_now"], outside=OUTSIDE if x else "",
                        external_action=', or, only when it does neither, does its work only outside the app ("external")'
                        if x else "",
                        action_list='"ask" or "change_one" or "change_many" or "external"' if x
                        else '"ask" or "change_one" or "change_many"',
                        outside_field='"outside": "<what must happen outside the app, with its values>", ' if x else "",
                        **when())


def problems(ans, cls: str) -> list[str]:
    if not isinstance(ans, dict) or "request" not in ans:
        return ["the answer is not one JSON object with a request"]
    if ans.get("no_data") is True:
        return [] if ans.get("no_data_reason") else ["say why the table holds nothing for the story"]
    action = ans.get("action")
    out = []
    if cls == "X" and not str(ans.get("outside") or "").strip():
        out.append("say in \"outside\" what must happen outside the app")
    if action == "external":
        if cls != "X":
            return ["action must be ask, change_one or change_many"]
        if ans.get("answer") or ans.get("checks"):
            out.append("an external request has no answer and no checks")
        return out
    if action not in ACTIONS:
        return out + ["action must be one of ask, change_one, change_many" + (", external" if cls == "X" else "")]
    return out + request_problems(action, ans["request"], ans.get("answer"), ans.get("checks") or [])


def write_one(s: dict, redo: str = "") -> tuple[dict, list[dict]]:
    base = draft_prompt(s) + redo
    prompt, metas = base, []
    for _ in range(3):
        text, meta = claude(prompt)
        metas.append(meta)
        try:
            ans = parse_json(text)
        except ValueError:
            continue
        wrong = problems(ans, s["class"])
        if not wrong:
            return ans, metas
        prompt = base + AGAIN.format(answer=text, problems="\n".join(f"- {w}" for w in wrong))
    raise RuntimeError("no valid answer")


def result_of(ans: dict):
    """What the story check sees as the result: the in-app result, and for an X request what must happen outside."""
    inside = ans.get("answer") if ans["action"] == "ask" else (ans.get("checks") or None)
    if "outside" in ans:
        return {"in the app": inside, "outside the app": ans["outside"]}
    return inside


def check_one(story: str, ans: dict) -> tuple[dict, dict]:
    text, meta = llm.claude(CHECK.format(story=story, request=ans["request"],
                                         result=json.dumps(result_of(ans), ensure_ascii=False)), CHECK_SYSTEM,
                            effort=CHECK_EFFORT)
    verdict = parse_json(text)
    if verdict.get("verdict") not in ("same", "partly", "different"):
        raise ValueError(f"bad verdict: {text[:200]}")
    return verdict, meta


def feedback() -> dict[int, list[dict]]:
    """Reasons from the gradable check for a story to be written again (regrade), by story number."""
    out: dict[int, list[dict]] = {}
    for x in read_jsonl(REQ / "feedback.jsonl"):
        out.setdefault(x["n"], []).append(x)
    return out


def kept(tries: list[dict]) -> dict[int, dict]:
    """The try each story ends on: its last try."""
    last = {}
    for t in tries:
        last[t["n"]] = t
    return last


def draft(workers: int) -> None:
    out = REQ / "tries.jsonl"
    tried = read_jsonl(out)
    fb = feedback()
    skip = no_facts()
    todo = []
    for s in stories():
        if s["n"] in skip:
            continue
        mine = [t for t in tried if t["n"] == s["n"]]
        round_ = len(fb.get(s["n"], []))  # 0 before any gradable feedback, 1 after one
        here = [t for t in mine if t.get("round", 0) == round_]
        if any(t["outcome"] in ("kept", "no data") for t in here) or len(here) >= TRIES:
            continue
        todo.append((s, round_, here))
    print(f"{len(todo)} stories to draft", flush=True)

    def run(job):
        s, round_, here = job
        written = []
        redo = ""
        prev = here[-1] if here else None
        if prev is None and round_ > 0:  # written again after the gradable check
            before = [t for t in tried if t["n"] == s["n"] and t.get("round", 0) == round_ - 1][-1]
            reason = " / ".join(x["reason"] for x in fb[s["n"]] if x["round"] == round_)
            redo = REDO.format(answer=json.dumps(before["ans"], ensure_ascii=False),
                               why=REDO_GRADABLE.format(reason=reason))
        elif prev is not None:
            redo = REDO.format(answer=json.dumps(prev["ans"], ensure_ascii=False),
                               why=REDO_STORY.format(**prev["story_check"]))
        for _ in range(TRIES - len(here)):
            ans, metas = write_one(s, redo)
            if ans.get("no_data") is True:
                verdict, cmeta, outcome = None, None, "no data"
            else:
                verdict, cmeta = check_one(s["story"], ans)
                outcome = "kept" if verdict["verdict"] == "same" else f"not the story's work ({verdict['verdict']})"
            meta = {"models": sorted({m for x in metas for m in x["models"]}), "calls": len(metas),
                    "cost_usd": round(sum(x.get("cost_usd") or 0 for x in metas), 4),
                    **{k: metas[0].get(k) for k in ("effort", "commit", "uncommitted", "claude_version")}}
            written.append({"n": s["n"], "cid": cid(s["n"]), "round": round_, "try": len(here) + len(written),
                            "prompt_sha256": sha(draft_prompt(s) + redo), "ans": ans, "story_check": verdict,
                            "outcome": outcome, "meta": meta, "check_meta": cmeta})
            if outcome in ("kept", "no data"):
                break
            redo = REDO.format(answer=json.dumps(ans, ensure_ascii=False), why=REDO_STORY.format(**verdict))
        return written

    n = 0
    for job, res in run_parallel(run, todo, workers=workers):
        if isinstance(res, Exception):
            print(job[0]["n"], "FAILED", res, flush=True)
            continue
        for r in res:
            append_jsonl(out, r)
        n += 1
        if res[-1]["outcome"] != "kept":
            print(job[0]["n"], res[-1]["outcome"], f"({len(res)} tries)", flush=True)
        if n % 25 == 0:
            print(n, "stories drafted", flush=True)
    write_s6()


def write_s6() -> None:
    """The kept drafts that carry a value to settle, in step 5's row shape, and the table as the person's log."""
    t = table()
    taken = {x["n"]: x for x in stories()}
    rows = []
    for n, r in sorted(kept(read_jsonl(REQ / "tries.jsonl")).items()):
        a = r["ans"]
        if r["outcome"] != "kept" or a["action"] == "external" or n not in taken:  # held, or outside this set
            continue
        s = taken[n]
        rows.append({"cid": r["cid"], "pid": PID, "cell": {"action": a["action"], "story": n}, "feature": s["fid"],
                     "scene": {"id": 0, "time": t["time"], "moment": ""}, "today": t["today"],
                     "request": a["request"], "answer": a.get("answer") or None, "checks": a.get("checks") or [],
                     "relies_on": a.get("relies_on") or [], "awkward": False, "awkward_reason": "",
                     "moment": 0, "meta": r["meta"]})
    S6.mkdir(parents=True, exist_ok=True)
    (S6 / "logs").mkdir(exist_ok=True)
    (S6 / "logs" / f"{PID}.txt").write_text(facts_text() + "\n")
    tmp = S6 / "requests.jsonl.tmp"
    tmp.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows))
    os.replace(tmp, S6 / "requests.jsonl")
    print(f"{len(rows)} drafts -> {S6 / 'requests.jsonl'}", flush=True)


FACTS_INTRO = common.fill(
    "This is part of building a test set for a personal assistant that works inside a person's ${APP} "
    "and can see and change everything in it. Here is this person's data in the app, as a table of "
    "facts; each line gives when it was entered or happened, an id, what it is and its values:\n{log}\n"
    "The table is this person's data before the request, not a list of what the app can do: the assistant "
    "can carry out whatever the request asks.\n")
SWAPS = [("as written in the log, e.g. 2026-10-17 Sat 11:20", "as written in the table, e.g. 2026-10-17 Sat 11:20"),
         ("each log line", "each line of the table"), ("log lines", "lines of the table"),
         ("log line", "line of the table"), ("the log above", "the table above"), ("the log", "the table")]


def adapt_s6():
    """The shared step 6 with its four-week log changed to the table of facts: the prompts' opening (INTRO) and the
    word "log" in the rest of each prompt. The opening also says the table is not a list of what the app can do: the
    stories ask for what later releases added, and without that sentence the settling call left out requests whose
    feature the table does not show (whether a task can hold two random reminders). The table is read through s6's own log reader, from S6/logs."""
    import s6_expected as s6
    s6.claude = claude  # s6 imports common.claude after env.setup replaced it; set here too, so it holds regardless
    for name in ("WRITE_ASK", "WRITE_CHANGE", "SETTLE", "REVIEW"):
        text = getattr(s6, name)
        assert text.startswith(s6.INTRO), name
        rest = text[len(s6.INTRO):]
        for old, new in SWAPS:
            rest = rest.replace(old, new)
        setattr(s6, name, FACTS_INTRO + s6.INTRO[s6.INTRO.index("\nToday is"):] + rest)
    s6.INTRO = FACTS_INTRO + s6.INTRO[s6.INTRO.index("\nToday is"):]
    return s6


def expected(workers: int, show: bool) -> None:
    s6 = adapt_s6()
    if show:
        for name in ("WRITE_ASK", "WRITE_CHANGE", "SETTLE", "REVIEW"):
            print(f"===== {name}\n{getattr(s6, name)}\n")
        return
    sys.argv = ["s6_expected.py", "--workers", str(workers)]
    s6.main()


def outside(workers: int) -> None:
    out = REQ / "outside_review.jsonl"
    done = {(x["n"], x["prompt_sha256"]) for x in read_jsonl(out)}
    taken = {x["n"] for x in stories()}
    rows = [r for r in kept(read_jsonl(REQ / "tries.jsonl")).values()
            if r["outcome"] == "kept" and "outside" in r["ans"] and r["n"] in taken]
    prompts = {r["n"]: OUTSIDE_REVIEW.format(facts=facts_text(), request=r["ans"]["request"],
                                             outside=r["ans"]["outside"], **when()) for r in rows}
    todo = [r for r in rows if (r["n"], sha(prompts[r["n"]])) not in done]
    print(f"{len(todo)} X requests to review", flush=True)

    def ask(r):
        text, meta = llm.claude(prompts[r["n"]], OUTSIDE_SYSTEM, effort=CHECK_EFFORT)
        got = parse_json(text)
        if not isinstance(got, dict) or not isinstance(got.get("problems"), list):
            raise ValueError(text[:200])
        return got, meta

    for r, res in run_parallel(ask, todo, workers=workers):
        if isinstance(res, Exception):
            print(r["n"], "FAILED", res, flush=True)
            continue
        got, meta = res
        append_jsonl(out, {"n": r["n"], "prompt_sha256": sha(prompts[r["n"]]), "outside_sha256": sha(r["ans"]["outside"]),
                           "problems": got["problems"], "meta": meta})
        if got["problems"]:
            print(r["n"], "FLAGGED", got["problems"], flush=True)


def assemble() -> None:
    by_n = {s["n"]: s for s in stories()}
    tries = kept(read_jsonl(REQ / "tries.jsonl"))
    s6_rows = {x["cid"]: x for x in read_jsonl(S6 / "request_set.jsonl")}
    reviews = {}
    for x in read_jsonl(REQ / "outside_review.jsonl"):
        reviews[x["n"]] = x
    fixed = {x["n"]: x for x in read_jsonl(REQ / "outside_fixed.jsonl")}
    gdec = {x["cid"]: x for x in read_jsonl(REQ / "judge" / "check" / "gradable_decisions.jsonl")}
    read_fixed = {x["cid"]: x for x in read_jsonl(REQ / "readings_fixed.jsonl")}
    by_rule = {x["cid"]: x for x in read_jsonl(REQ / "left_out.jsonl")}
    gradable, readings = __import__("gradable"), __import__("readings")
    fb = feedback()
    t = table()
    rows, excluded, open_flags, undecided = [], [], [], []
    for x in read_jsonl(OUT / "facts" / "excluded.jsonl"):
        if x["n"] in by_n:  # the stories this set takes (all, or the pilot's)
            excluded.append({**x, "cid": cid(x["n"])})
    for n, s in sorted(by_n.items()):
        if any(e["n"] == n for e in excluded):
            continue
        r = tries.get(n)
        base = {"cid": cid(n), "pid": PID, "n": n, "sid": s["sid"], "fid": s["fid"], "class": s["class"]}
        if r is None:
            raise SystemExit(f"story {n} has no draft; run draft")
        if r["outcome"] != "kept":
            excluded.append({**base, "kind": r["outcome"], "found_by": "requests.py draft",
                             "reason": (r.get("story_check") or {}).get("reason") or r["ans"].get("no_data_reason", "")})
            continue
        a = r["ans"]
        row = {**base, "cell": {"action": a["action"], "story": n}, "scene": {"id": 0, "time": t["time"], "moment": ""},
               "today": t["today"], "request": a["request"], "answer": None, "checks": [], "outside": a.get("outside"),
               "relies_on": a.get("relies_on") or [], "story_check": r["story_check"], "excluded": False,
               "exclude_reason": ""}
        if a["action"] != "external":
            got = s6_rows.get(cid(n))
            if got is None or got["request"] != a["request"]:
                raise SystemExit(f"story {n}: step 6 has not settled its current request; run expected")
            row.update(answer=got["answer"], checks=got["checks"], relies_on=got["relies_on"], check=got["check"],
                       excluded=got["excluded"], exclude_reason=got["exclude_reason"])
        if "outside" in a:
            rev = reviews.get(n)
            if rev is None or rev["outside_sha256"] != sha(a["outside"]):
                raise SystemExit(f"story {n}: the outside part is not reviewed; run outside")
            if rev["problems"]:
                f = fixed.get(n)
                if f is None or f.get("base") != sha(a["outside"]):
                    open_flags.append((n, sha(a["outside"]), rev["problems"]))
                elif f.get("excluded"):
                    row.update(excluded=True, exclude_reason=f["reason"])
                elif not f.get("keep"):
                    row["outside"] = f["outside"]
                row["outside_review"] = {"problems": rev["problems"], "decision": f}
        v = None if row["excluded"] else gradable.verdicts(REQ / "judge", [row]).get(cid(n))  # on its text now
        if v is not None and v[0][0] != v[1][0] and not (gdec.get(cid(n)) or {}).get("reason"):
            undecided.append(cid(n))
        elif v is not None and not v[0][0] and not v[1][0] and len(fb.get(n, [])) >= 1:  # a first one is regraded
            row.update(excluded=True, exclude_reason=f"not gradable: {v[0][1]} / {v[1][1]}")
        elif v is not None and v[0][0] != v[1][0] and gdec[cid(n)].get("exclude"):
            row.update(excluded=True, exclude_reason=f"not gradable: {gdec[cid(n)]['reason']}")
        if cid(n) in read_fixed and not row["excluded"]:
            f = read_fixed[cid(n)]
            if f.get("request_sha256") == readings.sha(row) and f.get("exclude"):
                row.update(excluded=True, exclude_reason=f"two readings: {f['reason']}")
        if cid(n) in by_rule and not row["excluded"]:
            f = by_rule[cid(n)]
            if f.get("request_sha256") == readings.sha(row):
                row.update(excluded=True, exclude_reason=f"{f['rule']}: {f['reason']}")
        if row["excluded"]:
            excluded.append({**base, "kind": "left out by step 6 or a review", "found_by": "requests.py assemble",
                             "reason": row["exclude_reason"]})
        rows.append(row)
    if open_flags:
        for n, b, p in open_flags:
            print("OPEN outside flag", n, b, p, flush=True)
        raise SystemExit(f"{len(open_flags)} flagged outside parts have no hand decision in outside_fixed.jsonl")
    if undecided:
        raise SystemExit(f"{len(undecided)} requests the gradable passes split on have no hand decision in "
                         f"judge/check/gradable_decisions.jsonl: {undecided}")
    REQ.mkdir(parents=True, exist_ok=True)
    (REQ / "request_set.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows))
    (REQ / "excluded.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in excluded))
    judge = [x for x in rows if x["cell"]["action"] != "external"]
    (REQ / "judge").mkdir(exist_ok=True)
    (REQ / "judge" / "request_set.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in judge))
    live = [x for x in rows if not x["excluded"]]
    acts = {}
    for x in live:
        acts[x["cell"]["action"]] = acts.get(x["cell"]["action"], 0) + 1
    print(f"{len(rows)} requests ({len(live)} in the run: {acts}, X {sum(x['class'] == 'X' for x in live)}); "
          f"{len(excluded)} stories left out -> {REQ}", flush=True)


def regrade() -> None:
    """Both gradable passes say not gradable: the story is written again once with both reasons."""
    gradable = __import__("gradable")
    rows = [r for r in read_jsonl(REQ / "judge" / "request_set.jsonl") if not r["excluded"]]
    seen = gradable.verdicts(REQ / "judge", rows)
    fb = feedback()
    n_new = 0
    for r in rows:
        v = seen.get(r["cid"])
        if v is None or v[0][0] or v[1][0]:
            continue
        if len(fb.get(r["n"], [])) >= 1:
            continue  # written again once already; assemble leaves it out via judge/excluded.jsonl
        append_jsonl(REQ / "feedback.jsonl", {"n": r["n"], "round": 1, "reason": f"{v[0][1]} / {v[1][1]}",
                                              "request": r["request"]})
        n_new += 1
    print(f"{n_new} stories to write again after the gradable check", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("app")
    ap.add_argument("step", choices=("draft", "expected", "outside", "assemble", "regrade"))
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--show", action="store_true", help="expected: print the adapted step-6 prompts and stop")
    a = ap.parse_args()
    if a.app != APP:
        raise SystemExit("the app must be the first argument")
    {"draft": lambda: draft(a.workers), "expected": lambda: expected(a.workers, a.show),
     "outside": lambda: outside(a.workers), "assemble": assemble, "regrade": regrade}[a.step]()


if __name__ == "__main__":
    main()
