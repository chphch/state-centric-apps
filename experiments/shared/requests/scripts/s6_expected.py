"""Step 6 (README.md): settle each request's short values, checked against the step-5 draft.

    python3 s6_expected.py [--workers 8] [--only CID ...]

Every call sees the four-week log, today, the time of the moment and the request (and, for a change, its
check questions) — no profile, situation text, app, schema or API; the agent that later solves the request
sees neither the log nor the check questions. Values are short
(values.py), so code compares them:
  written   a fresh `claude -p` works out the values without seeing the draft's: a question's answer,
            told its type and the options the question names; for a change, the answers to its checks
            before and after the change, told the checks' questions
  compared  code: is every written value the draft's (values.same)?
  settled   where a value differs, or the writer says the log does not settle it, a call with the log
            and both sets of values decides each value, or says the request and the log cannot
            settle it — that request is left out
  format    code: the final values have their types and options and a change moves at least one
            check (values.request_problems); a result that does not is flagged
  reviewed  a call with its own reviewer prompt reads every other result against the log and flags
            the ones it would bet are wrong
  span      code: a result with a date that relies on a log line naming a span of days ("next week",
            "end of the month", "in November") is flagged, since the app holds a span as its last day and the
            values read it the same way (span_lines)
Each flagged result gets a hand decision in data/check/fixed.jsonl, made by reading the log: cid,
base = sha256 of the result it was written for, reason, and the corrected "answer" or "checks",
"excluded": true, or "keep": true when the flag is wrong (never for a result that breaks the format). A decision applies only while that result is
still the result; otherwise it is reported as stale and skipped. Results are not reviewed again after a fix.
Last, a yes-or-no check's null (nothing to answer about yet, or any more) is written as "no".
Resumes; writes data/check/{written,settled,reviewed}.jsonl, and data/request_set.jsonl only once every
flagged result has a hand decision (never with --only, which is for trials). Each run appends what it
did to data/check/runs.jsonl (claude version, model, input and output hashes, new rows and their cost).
The app category (../../categories/, chosen by DATAACT_CATEGORY, default todo) gives the prompts' words for the
app and what people keep in it and how later log lines override earlier ones; USERS and DATA are its folders.
"""
import argparse
import datetime as dt
import functools
import hashlib
import json
import os
import re
import subprocess

from common import (CATEGORY, CLAUDE_MODEL, DATA, USERS, append_jsonl, claude, fill, parse_json, read_jsonl,
                    run_parallel)
from values import request_problems, same, shown, value_problems

CHECK = DATA / "check"
FIXED = CHECK / "fixed.jsonl"
RUNS = CHECK / "runs.jsonl"
OUT = DATA / "request_set.jsonl"

INTRO = fill("""This is part of building a test set for a personal assistant that works inside a person's ${APP} and can see and change everything in it. Here is everything that happened with this person's ${THINGS} over the last four weeks; each line says who did it (said: what they told the assistant; did: what they did on the app's own screens; app: what the app did by itself):
{log}

Today is {today} ({dow}), {time}. The person says to the assistant:
"{request}"
""")

KINDS = {"number": "a number in digits", "date": "a date as YYYY-MM-DD",
         "time": "a time of day as HH:MM, 24-hour", "yes_no": "yes or no"}

WRITE_ASK = INTRO + fill("""
Take the request the way this person most likely means it. A program will check the assistant's answer, so the answer is one short value: {kind}.

Work out that value using only the log above and the request. Later lines override earlier ones: ${OVERRIDES}. If the log does not settle the value, because a careful reader could not tell which value is meant or the log does not say, set "settled" to false and say why.

Answer with JSON only:
{{"value": <the value>, "settled": true, "why": "", "relies_on": ["<the date and time that start each log line the value depends on, as written in the log, e.g. 2026-10-17 Sat 11:20>"]}}""")

WRITE_CHANGE = INTRO + fill("""
Take the request the way this person most likely means it; the assistant will carry it out. Afterwards a program will ask these questions about the person's ${THINGS}, each answered with one short value:
{questions}

Work out each answer using only the log above and the request: as it is now, before the change, and after the change is carried out. Later lines override earlier ones: ${OVERRIDES}. Use null when there is nothing to answer about (for example, ${AN_ITEM} that does not exist yet). If the log does not settle an answer, set "settled" to false and say why.

Answer with JSON only, one object in "checks" per question, in order:
{{"checks": [{{"before": <value>, "after": <value>}}], "settled": true, "why": "", "relies_on": ["<the date and time that start each log line the answers depend on, as written in the log>"]}}""")

SETTLE = INTRO + fill("""
Two people separately worked out {what}, and they disagree.
{both}

Using only the log and the request, decide {which}, taking the request the way this person most likely means it. Later lines override earlier ones: ${OVERRIDES}. Set "settled" to false only if the request and the log cannot settle it: a careful reader could not tell which value is meant, or the log does not say. Such a request is left out of the test set.

Answer with JSON only:
{form}""")

SETTLE_ASK = """{"settled": true, "right": "<A, B, both or neither: which was right where they differ>", "value": <the value; null if not settled>, "relies_on": ["<the date and time that start each log line the value depends on>"], "reason": "<one or two sentences citing the date and time of the log lines>"}"""

SETTLE_CHANGE = """{"settled": true, "right": "<A, B, both or neither: which was right where they differ>", "checks": [{"before": <value>, "after": <value>}], "relies_on": ["<the date and time that start each log line the answers depend on>"], "reason": "<one or two sentences citing the date and time of the log lines>"}
(one object in "checks" per question, in order; empty if not settled)"""

REVIEW = INTRO + fill("""
A program will grade the assistant against the key below, comparing short values only.

Key:
{key}

Review the key strictly against the log. Later lines override earlier ones: ${OVERRIDES}.
1. Correct: is every value true of the log at this moment{when}?
2. Settled: does the log settle every value, so that a careful assistant that reads the request reasonably could not arrive at a different one?
3. {whole}
Flag a problem only if you would bet on it after re-reading the log; a matter of taste is fine.

Answer with JSON only:
{{"problems": [{{"criterion": 1, "why": "<one sentence naming the item and the date and time of the log line>"}}]}}""")

WHOLE_ASK = "Whole answer: does the request ask exactly one thing, and is this value its whole answer?"
WHOLE_CHANGE = fill("Whole change: do the questions show the whole change (every ${ITEM} it changes, by name or by a "
                    "count, and what the request says to leave as it is) and ask about nothing else?")


def context(r: dict) -> dict:
    today = dt.date.fromisoformat(r["today"])
    return {"log": (USERS / "logs" / f"{r['pid']}.txt").read_text(), "today": today,
            "dow": today.strftime("%a"), "time": r["scene"]["time"], "request": r["request"]}


def is_ask(r: dict) -> bool:
    return r["cell"]["action"] == "ask"


def kind_text(spec: dict) -> str:
    if spec["type"] == "options":
        return "one or more of these options, in these words, as a list: " + "; ".join(f'"{o}"' for o in spec["options"])
    return KINDS[spec["type"]]


def questions_text(checks: list[dict]) -> str:
    return "\n".join(f"{i}. {c['question']} ({kind_text(c)})" for i, c in enumerate(checks, 1))


def key_text(r: dict, result: dict) -> str:
    """A result in words: the answer of a question, or each check of a change with its two answers."""
    if is_ask(r):
        return f"The answer is {shown(r['answer']['type'], result['value'])} ({kind_text(r['answer'])})."
    return "\n".join(f"{i}. \"{c['question']}\" ({kind_text(c)}): now {shown(c['type'], v['before'])}, "
                     f"after the change {shown(c['type'], v['after'])}"
                     for i, (c, v) in enumerate(zip(r["checks"], result["checks"]), 1))


def draft(r: dict) -> dict:
    if is_ask(r):
        return {"value": r["answer"]["value"]}
    return {"checks": [{"before": c["before"], "after": c["after"]} for c in r["checks"]]}


def flag(value) -> bool:
    return value is True or str(value).strip().lower() == "true"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def file_sha(*paths) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(p.read_bytes())
    return h.hexdigest()


MONTH = r"(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|oct(ober)?|nov(ember)?|dec(ember)?)"
SPAN = re.compile(rf"\b((this|next|coming|the following) (week|weekend|month)|weekend|midweek"
                  rf"|end of (the |this |next )?(week|month)|((sometime|early|mid|late)[- ]?(in )?|in |end of ){MONTH})\b",
                  re.IGNORECASE)  # a span of days; "by" or "before" a date bounds a to-do instead


@functools.cache
def log_lines(pid: str) -> dict[tuple[str, str], str]:
    """A log's lines by (date, time)."""
    lines = (re.match(r"^(\d{4}-\d{2}-\d{2}) \w{3} (\d{2}:\d{2}) \| (.*)$", x)
             for x in (USERS / "logs" / f"{pid}.txt").read_text().splitlines())
    return {(m.group(1), m.group(2)): m.group(3) for m in lines if m}


def span_lines(r: dict, relies: list[str]) -> list[str]:
    """The log lines a result with a date relies on that name a span of days. The app holds a span as its
    last day, weeks running Monday to Sunday (../../eval/convert_logs.py, rule 4), and the values read it
    the same way (../../eval/README.md §앱의 초기 상태); a hand decision checks each against its line."""
    if not any(spec.get("type") == "date" for spec in [r.get("answer") or {}] + (r.get("checks") or [])):
        return []
    lines = log_lines(r["pid"])
    return [f"{s[:10]} {s[-5:]}: {lines[(s[:10], s[-5:])]}" for s in relies
            if SPAN.search(lines.get((s[:10], s[-5:]), ""))]


def result_problems(r: dict, ans) -> list[str]:
    """What is wrong with the values a call gives for a request; empty if nothing."""
    if is_ask(r):
        a = r["answer"]
        return value_problems(a["type"], ans.get("value"), a.get("options"))
    got = ans.get("checks")
    if not isinstance(got, list) or len(got) != len(r["checks"]) or not all(isinstance(v, dict) for v in got):
        return [f"there must be {len(r['checks'])} checks"]
    return [p for c, v in zip(r["checks"], got) for when in ("before", "after")
            for p in value_problems(c["type"], v.get(when), c.get("options"), allow_none=True)]


def valid_written(r: dict):
    def valid(ans) -> bool:
        if not isinstance(ans, dict) or "settled" not in ans or not isinstance(ans.get("relies_on", []), list):
            return False
        return not flag(ans["settled"]) or not result_problems(r, ans)
    return valid


def valid_settled(r: dict):
    def valid(ans) -> bool:
        if not isinstance(ans, dict) or "settled" not in ans or not ans.get("reason"):
            return False
        return not flag(ans["settled"]) or (not result_problems(r, ans) and isinstance(ans.get("relies_on"), list))
    return valid


def valid_review(ans) -> bool:
    return isinstance(ans, dict) and isinstance(ans.get("problems"), list) \
        and all(isinstance(p, dict) and p.get("why") for p in ans["problems"])


def differences(r: dict, written: dict) -> list[str]:
    """Where the written values are not the draft's; ["the writer: <why>"] if it did not settle them."""
    if not flag(written.get("settled")):
        return [f"the writer says the log does not settle it: {written.get('why', '')}"]
    if is_ask(r):
        return [] if same(r["answer"]["type"], r["answer"]["value"], written["value"]) else ["the answer"]
    return [f"check {i} {when}" for i, (c, v) in enumerate(zip(r["checks"], written["checks"]), 1)
            for when in ("before", "after") if not same(c["type"], c[when], v[when])]


def as_json(value) -> str:
    """A value as the answer is to write it (null for none), so the settling call writes it back alike."""
    return json.dumps(value, ensure_ascii=False)


def both_text(r: dict, written: dict) -> str:
    """The draft (A) and the written values (B) side by side."""
    b_unsettled = not flag(written.get("settled"))
    if is_ask(r):
        b = f"B says the log does not settle it: {written.get('why', '')}" if b_unsettled \
            else f"B: {as_json(written['value'])}"
        return f"A: {as_json(r['answer']['value'])}\n{b}"
    lines = []
    for i, c in enumerate(r["checks"], 1):
        line = f"Question {i}: A says now {as_json(c['before'])}, after the change {as_json(c['after'])}."
        if not b_unsettled:
            v = written["checks"][i - 1]
            line += f" B says now {as_json(v['before'])}, after the change {as_json(v['after'])}."
        lines.append(line)
    if b_unsettled:
        lines.append(f"B says the log does not settle it: {written.get('why', '')}")
    return "\n".join(lines)


def write_prompt(r: dict) -> str:
    if is_ask(r):
        return WRITE_ASK.format(**context(r), kind=kind_text(r["answer"]))
    return WRITE_CHANGE.format(**context(r), questions=questions_text(r["checks"]))


def settle_prompt(r: dict, written: dict) -> str:
    if is_ask(r):
        what = f"the answer to the request, which is one short value: {kind_text(r['answer'])}"
        return SETTLE.format(**context(r), what=what, both=both_text(r, written), which="the value", form=SETTLE_ASK)
    what = (f"the answers to these questions about the person's {CATEGORY.THINGS}, as they are now and after the change "
            f"is carried out:\n{questions_text(r['checks'])}")
    return SETTLE.format(**context(r), what=what, both=both_text(r, written), which="every answer",
                         form=SETTLE_CHANGE)


def review_prompt(r: dict, result: dict) -> str:
    if is_ask(r):
        return REVIEW.format(**context(r), key=key_text(r, result), when="", whole=WHOLE_ASK)
    return REVIEW.format(**context(r), key=key_text(r, result),
                         when=", before the change and after it is carried out the way this person most likely means it",
                         whole=WHOLE_CHANGE)


def no_empty_choice(r: dict, ans):
    """A change request's options value given as an empty list, written as the values write it: null. An options value
    is one or more of the options, and nothing to answer about (no account chosen yet) is null (values.py)."""
    got = ans.get("checks") if isinstance(ans, dict) and not is_ask(r) else None
    if not isinstance(got, list) or len(got) != len(r["checks"]):
        return ans
    return {**ans, "checks": [{**v, **{w: None for w in ("before", "after") if v.get(w) == []}}
                              if isinstance(v, dict) and c["type"] == "options" else v
                              for c, v in zip(r["checks"], got)]}


def ask_model(prompt: str, valid, prepare=lambda ans: ans) -> tuple[dict, dict]:
    for _ in range(3):
        text, meta = claude(prompt)
        try:
            ans = prepare(parse_json(text))
        except ValueError:
            continue
        if valid(ans):
            return ans, meta
    raise RuntimeError("no valid answer")


def run_phase(name: str, todo: list[dict], make_prompt, valid_for, workers: int, log: dict) -> dict:
    """Run one call per request whose last row was not made from this exact prompt.

    A row keeps the sha256 of its prompt, so a request is redone when its inputs (an earlier phase's
    result) or the prompt text change; the last row of a request is the one that counts.
    """
    out = CHECK / f"{name}.jsonl"
    last = {x["cid"]: x for x in read_jsonl(out)}
    prompts = {r["cid"]: make_prompt(r) for r in todo}
    todo = [r for r in todo if last.get(r["cid"], {}).get("prompt_sha256") != sha(prompts[r["cid"]])]
    print(name, len(todo), "to do", flush=True)
    n, cost = 0, 0.0
    def ask(req: dict) -> tuple[dict, dict]:
        return ask_model(prompts[req["cid"]], valid_for(req), lambda ans: no_empty_choice(req, ans))

    for r, res in run_parallel(ask, todo, workers=workers):
        if isinstance(res, Exception):
            print(r["cid"], name, "FAILED", res, flush=True)
            continue
        ans, meta = res
        append_jsonl(out, {"cid": r["cid"], **ans, "prompt_sha256": sha(prompts[r["cid"]]), "meta": meta})
        n, cost = n + 1, cost + (meta.get("cost_usd") or 0)
        if n % 50 == 0:
            print(name, n, "done", flush=True)
    log["new_rows"][name], log["cost_usd"][name] = n, round(cost, 2)
    return {x["cid"]: x for x in read_jsonl(out)}


def chosen(r: dict, written: dict, settled: dict):
    """The values settled on before review: the draft's when the writer agrees, else the settling call's,
    or None if the request and the log cannot settle them."""
    if not differences(r, written):
        return draft(r)
    s = settled[r["cid"]]
    if not flag(s["settled"]):
        return None
    return {"value": s["value"]} if is_ask(r) else {"checks": [{"before": v["before"], "after": v["after"]}
                                                               for v in s["checks"]]}


def with_values(r: dict, result: dict) -> tuple:
    """The request's answer and checks carrying a result's values."""
    if is_ask(r):
        return {**r["answer"], "value": result["value"]}, []
    return None, [{**c, "before": v["before"], "after": v["after"]} for c, v in zip(r["checks"], result["checks"])]


def key_sha(answer, checks) -> str:
    return sha(json.dumps({"answer": answer, "checks": checks}, ensure_ascii=False, sort_keys=True))


def assemble(reqs: list[dict], written: dict, settled: dict, reviewed: dict, log: dict) -> None:
    rows, missing, stale, open_flags = [], [], [], []
    fixed = {x["cid"]: x for x in read_jsonl(FIXED)}
    for r in sorted(reqs, key=lambda r: r["cid"]):
        cid = r["cid"]
        w = written.get(cid)
        if w is None or (differences(r, w) and cid not in settled):
            missing.append(cid)
            continue
        differ = differences(r, w)
        check: dict = {"agree": not differ}
        if differ:
            s = settled[cid]
            check.update({"differ": differ, "settled": flag(s["settled"]), "right": s.get("right", ""),
                          "reason": s["reason"]})
        result = chosen(r, w, settled)
        answer, checks, relies = r.get("answer"), r.get("checks") or [], []
        excluded, why = result is None, settled[cid]["reason"] if result is None else ""
        if not excluded:
            answer, checks = with_values(r, result)
            relies = sorted({str(x) for x in (r.get("relies_on") or []) + (w.get("relies_on") or [])
                             + ((settled[cid].get("relies_on") or []) if differ else [])})
            wrong = request_problems(r["cell"]["action"], r["request"], answer, checks)
            if wrong:
                check["format"] = wrong
            if spans := span_lines(r, relies):
                check["span"] = spans
        if not excluded and "format" not in check and cid not in reviewed:
            missing.append(cid)
            continue
        problems = []
        if not excluded and "format" in check:
            problems = [f"format: {p}" for p in check["format"]]
        elif not excluded and reviewed[cid]["problems"]:
            check["review"] = [f"{p.get('criterion')}: {p.get('why')}" for p in reviewed[cid]["problems"]]
            problems = list(check["review"])
        if not excluded and "span" in check:
            problems = problems + [f"span: {x}" for x in check["span"]]
        flagged = bool(problems)
        base = key_sha(answer, checks)
        decided = False
        if not excluded and cid in fixed:
            f = fixed[cid]
            if f.get("base") != base:
                stale.append(cid)
            else:
                decided = True
                if f.get("keep") and "format" in check:
                    raise SystemExit(f"{cid}: a result that breaks the format cannot be kept; fix it or leave it out")
                if f.get("keep"):
                    check["kept"] = f["reason"]
                else:
                    check["fixed"] = f["reason"]
                    if f.get("excluded"):
                        excluded, why = True, f["reason"]
                    else:
                        answer, checks = f.get("answer", answer), f.get("checks", checks)
                        wrong = request_problems(r["cell"]["action"], r["request"], answer, checks)
                        if wrong:
                            raise SystemExit(f"{cid}: the hand decision in {FIXED.name} breaks the format: {wrong}")
        if flagged and not decided:
            open_flags.append((cid, base, problems))  # the base a hand decision names
        checks = [{**c, **{w: "no" for w in ("before", "after") if c["type"] == "yes_no" and c[w] is None}}
                  for c in checks]  # a yes-or-no question about what is not there is answered no
        rows.append({"cid": cid, "pid": r["pid"], "cell": r["cell"], "feature": r.get("feature"), "scene": r["scene"],
                     "today": r["today"],
                     "request": r["request"], "answer": answer, "checks": checks, "relies_on": relies,
                     "check": check, "excluded": excluded, "exclude_reason": why})
    if missing:
        raise SystemExit(f"{len(missing)} requests have not been through every phase "
                         f"(e.g. {missing[:5]}); run again")
    if stale:
        print(f"STALE hand decisions, not applied (the result changed since they were written): {stale}",
              flush=True)
    log["flags_without_decision"] = len(open_flags)
    if open_flags:
        print(f"{len(open_flags)} flagged results have no hand decision in {FIXED.name} yet; "
              f"{OUT.name} is not written until they do:", flush=True)
        for cid, base, why in open_flags:
            print(cid, base, "|", " / ".join(why), flush=True)
        return
    tmp = OUT.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows))
    os.replace(tmp, OUT)
    log["outputs_sha256"] = {"request_set.jsonl": file_sha(OUT)}
    count = lambda k: sum(k in x["check"] for x in rows)
    print(f"{len(rows)} requests: {sum(x['check']['agree'] for x in rows)} agree with the draft, "
          f"{count('differ')} settled with the log, {count('format')} flagged by the format check, "
          f"{count('review')} flagged by the review, {count('span')} relying on a span "
          f"({count('fixed')} fixed or left out by hand, "
          f"{count('kept')} kept), {sum(x['excluded'] for x in rows)} left out -> {OUT}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only", nargs="+", help="run only these requests (a trial); no request_set.jsonl")
    args = ap.parse_args()
    version = subprocess.run(["claude", "--version"], check=False, capture_output=True, text=True).stdout.strip()
    log = {"script": "s6_expected.py", "started": dt.datetime.now().isoformat(timespec="seconds"),
           "args": vars(args), "model": CLAUDE_MODEL, "claude_version": version,
           "inputs_sha256": {"requests.jsonl": file_sha(DATA / "requests.jsonl"),
                             "logs": file_sha(*sorted((USERS / "logs").glob("*.txt")))},
           "new_rows": {}, "cost_usd": {}}
    reqs = [r for r in read_jsonl(DATA / "requests.jsonl") if not r.get("awkward")]
    if args.only:
        reqs = [r for r in reqs if r["cid"] in set(args.only)]
    broken = [(r["cid"], w) for r in reqs
              if (w := request_problems(r["cell"]["action"], r["request"], r.get("answer"), r.get("checks") or []))]
    if broken:
        raise SystemExit(f"step-5 results that break the format (run s5_requests.py again for them): {broken[:3]}")

    written = run_phase("written", reqs, write_prompt, valid_written, args.workers, log)
    have = [r for r in reqs if r["cid"] in written]
    differ = [r for r in have if differences(r, written[r["cid"]])]
    settled = run_phase("settled", differ, lambda r: settle_prompt(r, written[r["cid"]]), valid_settled,
                        args.workers, log)
    keep = []
    for r in have:
        if differences(r, written[r["cid"]]) and r["cid"] not in settled:
            continue
        result = chosen(r, written[r["cid"]], settled)
        if result is not None and not request_problems(r["cell"]["action"], r["request"], *with_values(r, result)):
            keep.append((r, result))
    results = {r["cid"]: result for r, result in keep}
    reviewed = run_phase("reviewed", [r for r, _ in keep], lambda r: review_prompt(r, results[r["cid"]]),
                         lambda r: valid_review, args.workers, log)

    total = sum((x["meta"].get("cost_usd") or 0) for d in (written, settled, reviewed) for x in d.values())
    print(f"cost of the calls each request's last rows came from ${total:.2f}", flush=True)
    try:
        if not args.only:
            assemble(reqs, written, settled, reviewed, log)
    finally:  # a run that stops short of request_set.jsonl is logged too: its calls were made
        log["finished"] = dt.datetime.now().isoformat(timespec="seconds")
        append_jsonl(RUNS, log)


if __name__ == "__main__":
    main()
