"""Requests that read two ways (README.md §단계 6, check 8): a `claude -p` call that does not see the person's records
reads each request with what the set grades as its result, and flags the requests a careful assistant could take in
two ways that lead to different results, where the graded result follows only one.

    python3 readings.py [--data <folder>] [--workers 4] [--only CID ...]

For one request set (--data, a data folder with request_set.jsonl; by default the category's, common.DATA), every request the set keeps is read, ten at a
time, by claude-opus-5-5 at effort high (../../eval/llm.py): the request, the day and time it is made, and what
is graded — a question's answer form and value, or a change's checks with their answers before and after — and no
record, profile or app. Out: <folder>/check/readings.jsonl, one row per request (cid, request_sha256, two_readings, the
readings, which one the graded result follows when the call can tell, why), and the calls in
<folder>/check/readings_calls.jsonl. A request already read for the same text and result is not asked again. A flagged
request is decided by hand against the records (keep, or leave it out of every config — the set's exclusion list).
The prompt's words and examples are those of the app category DATAACT_CATEGORY names (default todo;
../../categories/), so set it to the category whose request set --data is. Standard library only.
"""
import argparse
import hashlib
import json
from pathlib import Path

import common
import values

SYSTEM = common.fill("You review a test set for a personal assistant that works inside a person's ${APP}. Follow "
                     "the instructions exactly and answer in the requested JSON only.")
PROMPT = common.fill("""Each item below is something a person said to their ${ASSISTANT}, with the day and time they said it and what the test set counts as the right result: for a question, the answer; for a change, questions about the person's ${THINGS} that a program asks after the change, with their answers now and after it. You do not see the person's ${THINGS} or history.

For each item, decide whether the request, as worded, can be taken in two different ways that lead to a different counted result, where a careful assistant who reads it attentively could well take the other way. Think of which ${ITEMS} it covers (${READ_COVERS}), where or how a thing is recorded (${READ_RECORDED}), what an order, a time or a day means (${READ_MEANS}), and whether something counts (${READ_COUNTS}). Flag it when the counted result follows one way and the other way is also a natural reading of these exact words. Do not flag a reading only a careless assistant would take, or a vague request whose counted result is what any careful reading gives.

For each item say "two_readings" (true or false), and when true, "readings" (the two ways, one short sentence each), "graded" (0 or 1: the reading the counted result follows, or null when you cannot tell without the person's data) and "why" (one short sentence). When false, "why" alone.

Items:
{items}

Answer with a JSON list only, one object per item in the same order: [{{"cid": "...", "two_readings": false, "why": "..."}}, ...]""")
BATCH = 10
EFFORT = "high"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def graded(r: dict) -> dict:
    """What a request is graded on, as the call reads it."""
    return {"answer": r["answer"]} if r["cell"]["action"] == "ask" else {"checks": r["checks"]}


def sha(r: dict) -> str:
    seen = {"request": r["request"], "today": r["today"], "time": r["scene"]["time"], **graded(r)}
    return hashlib.sha256(json.dumps(seen, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def item_text(r: dict) -> str:
    day = __import__("datetime").date.fromisoformat(r["today"]).strftime("%A %Y-%m-%d")
    lines = [f"[{r['cid']}] {day}, {r['scene']['time']}: \"{r['request']}\""]
    if r["cell"]["action"] == "ask":
        a = r["answer"]
        lines.append(f"  Counted answer: {values.shown(a['type'], a['value'])} (the answer is {values.form_text(a)})")
    else:
        for c in r["checks"]:
            lines.append(f"  Check \"{c['question']}\" ({c['type']}): now {values.shown(c['type'], c['before'])}, "
                         f"after the change {values.shown(c['type'], c['after'])}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", type=Path, default=common.DATA)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", nargs="+")
    a = ap.parse_args()
    out, calls = a.data / "check" / "readings.jsonl", a.data / "check" / "readings_calls.jsonl"
    rows = [r for r in read_jsonl(a.data / "request_set.jsonl") if not r["excluded"]
            and (not a.only or r["cid"] in a.only)]
    done = {x["cid"]: x["request_sha256"] for x in read_jsonl(out)}
    todo = [r for r in rows if done.get(r["cid"]) != sha(r)]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    print(f"{len(rows)} requests in {a.data}; {len(todo)} to read in {len(batches)} calls (effort {EFFORT})",
          flush=True)

    def ask(batch: list[dict]) -> tuple[list[dict], dict]:
        text, meta = common._llm.claude(PROMPT.format(items="\n\n".join(map(item_text, batch))), SYSTEM,
                                        effort=EFFORT)
        got = common._llm.parse_json(text)
        if not isinstance(got, list) or [g.get("cid") for g in got] != [r["cid"] for r in batch]:
            raise ValueError(f"the answer does not hold one object per item in order: {text[:300]}")
        return got, {"text": text, **meta}

    flagged = 0
    for attempt in range(2):  # a batch whose answer cannot be read is asked once more
        failed = []
        for batch, result in common.run_parallel(ask, batches, a.workers):
            if isinstance(result, Exception):
                failed.append(batch)
                print(f"FAILED {[r['cid'] for r in batch]}: {str(result)[:200]}", flush=True)
                continue
            got, meta = result
            common.append_jsonl(calls, {"cids": [r["cid"] for r in batch], **meta})
            for r, x in zip(batch, got):
                common.append_jsonl(out, {"cid": r["cid"], "request_sha256": sha(r),
                                          **{k: x.get(k) for k in ("two_readings", "readings", "graded", "why")}})
                flagged += bool(x.get("two_readings"))
                if x.get("two_readings"):
                    print(f"{r['cid']}: TWO READINGS {x.get('readings')} graded={x.get('graded')}", flush=True)
        batches = failed
        if not batches:
            break
    print(f"{flagged} flagged; {sum(len(b) for b in batches)} requests left unread", flush=True)


if __name__ == "__main__":
    main()
