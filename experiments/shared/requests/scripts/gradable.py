"""Requests whose counted result the person's app state settles (../../eval/README.md §요청, 채점할 수 있는 요청;
README.md §단계 6, check 9): two `claude -p` calls that did not write the requests and do not see the person's records
judge, apart from each other, whether each request can be graded on the app's state.

    python3 gradable.py judge [--data <folder>] [--workers 4] [--only CID ...]
    python3 gradable.py apply [--data <folder>] --exclude <exclusion list>

judge: for one request set (--data, a data folder with request_set.jsonl; by default the category's,
common.DATA), every request the set keeps is read ten at a
time by claude-opus-5-5 at effort high (../../eval/llm.py) twice, by two separate calls (pass "a" in the set's order,
pass "b" with each batch reversed): the request, the day and time it is made and what is graded, and no record,
profile or app. A request is gradable when its counted result follows from the app's state: a question's answer from
what the app holds when it is asked (stored and running) and what the app does with it, a change's result from the
app's state after it. Out: <folder>/check/gradable.jsonl, one row per request and pass (cid, request_sha256, pass,
gradable, why), and the calls in <folder>/check/gradable_calls.jsonl. A request already judged for the same text and
result is not asked again.

apply: requests both passes find not gradable leave every config, with both reasons; a request the passes split on
needs a hand decision in <folder>/check/gradable_decisions.jsonl (cid, keep: true or exclude: true, reason), and apply
stops while one is missing. The excluded requests are written to the set's exclusion list (--exclude; rows cid, pid,
kind "not gradable", reason, found_by "gradable.py"), replacing the rows this script wrote before. The prompt's words
are those of the app category DATAACT_CATEGORY names (default todo; ../../categories/). Standard library only.
"""
import argparse
import json
from pathlib import Path

import common
import readings

SYSTEM = readings.SYSTEM
PROMPT = common.fill("""Each item below is something a person said to their ${ASSISTANT}, with the day and time they said it and what the test set counts as the right result: for a question, the answer; for a change, questions about the person's ${THINGS} that a program asks after the change, with their answers now and after it. You do not see the person's ${THINGS} or history.

A program grades each item on the ${APP}'s state alone, so an item can be graded only when that state settles its counted result. For a question, the answer must follow from what the ${APP} holds when the question is asked (what it stores and what it is doing at that moment) and from what the ${APP} itself does with that state. For a change, the counted result must show in the ${APP}'s state after the change. An item cannot be graded when its result lies outside the ${APP} (in the phone's calendar, a message sent to someone, another app or the person's memory), or when its answer depends on the way the assistant chooses to go about it rather than on the ${APP}'s state.

For each item say "gradable" (true or false) and "why" (one short sentence).

Items:
{items}

Answer with a JSON list only, one object per item in the same order: [{{"cid": "...", "gradable": true, "why": "..."}}, ...]""")
BATCH = readings.BATCH
EFFORT = "high"
KIND = "not gradable"


def judge(a: argparse.Namespace) -> None:
    out, calls = a.data / "check" / "gradable.jsonl", a.data / "check" / "gradable_calls.jsonl"
    rows = [r for r in readings.read_jsonl(a.data / "request_set.jsonl") if not r["excluded"]
            and (not a.only or r["cid"] in a.only)]
    done = {(x["cid"], x["pass"]): x["request_sha256"] for x in readings.read_jsonl(out)}
    jobs = []
    for name in ("a", "b"):
        todo = [r for r in rows if done.get((r["cid"], name)) != readings.sha(r)]
        for i in range(0, len(todo), BATCH):
            batch = todo[i:i + BATCH]
            jobs.append((name, batch if name == "a" else batch[::-1]))
    print(f"{len(rows)} requests in {a.data}; {len(jobs)} calls to make (two passes, effort {EFFORT})", flush=True)

    def ask(job: tuple[str, list[dict]]) -> tuple[list[dict], dict]:
        _, batch = job
        text, meta = common._llm.claude(PROMPT.format(items="\n\n".join(map(readings.item_text, batch))), SYSTEM,
                                        effort=EFFORT)
        got = common._llm.parse_json(text)
        if not isinstance(got, list) or [g.get("cid") for g in got] != [r["cid"] for r in batch] \
                or any(not isinstance(g.get("gradable"), bool) for g in got):
            raise ValueError(f"the answer does not hold one verdict per item in order: {text[:300]}")
        return got, {"text": text, **meta}

    for attempt in range(2):  # a batch whose answer cannot be read is asked once more
        failed = []
        for job, result in common.run_parallel(ask, jobs, a.workers):
            name, batch = job
            if isinstance(result, Exception):
                failed.append(job)
                print(f"FAILED pass {name} {[r['cid'] for r in batch]}: {str(result)[:200]}", flush=True)
                continue
            got, meta = result
            common.append_jsonl(calls, {"pass": name, "cids": [r["cid"] for r in batch], **meta})
            for r, x in zip(batch, got):
                common.append_jsonl(out, {"cid": r["cid"], "request_sha256": readings.sha(r), "pass": name,
                                          "gradable": x["gradable"], "why": x.get("why", "")})
        jobs = failed
        if not jobs:
            break
    print(f"{sum(len(b) for _, b in jobs)} judgments left unmade", flush=True)
    verdicts(a.data, rows, show=True)


def verdicts(data: Path, rows: list[dict], show: bool = False) -> dict[str, tuple]:
    """For each request the set keeps: (pass a's verdict, pass b's), each (gradable, why), from the last rows judged for
    its current text and result."""
    last = {}
    for x in readings.read_jsonl(data / "check" / "gradable.jsonl"):
        last[(x["cid"], x["pass"])] = x
    out = {}
    for r in rows:
        got = [last.get((r["cid"], p)) for p in ("a", "b")]
        if all(g and g["request_sha256"] == readings.sha(r) for g in got):
            out[r["cid"]] = tuple((g["gradable"], g["why"]) for g in got)
    if show:
        both = [c for c, v in out.items() if not v[0][0] and not v[1][0]]
        split = [c for c, v in out.items() if v[0][0] != v[1][0]]
        print(f"{len(out)} judged twice: {len(out) - len(both) - len(split)} gradable, {len(both)} not gradable by both, "
              f"{len(split)} split", flush=True)
        for c in both + split:
            print(f"{c}: {'NOT GRADABLE' if c in both else 'SPLIT'} | a: {out[c][0]} | b: {out[c][1]}", flush=True)
    return out


def apply(a: argparse.Namespace) -> None:
    rows = [r for r in readings.read_jsonl(a.data / "request_set.jsonl") if not r["excluded"]]
    seen = verdicts(a.data, rows)
    unjudged = [r["cid"] for r in rows if r["cid"] not in seen]
    if unjudged:
        raise SystemExit(f"{len(unjudged)} requests are not judged twice for their current text: {unjudged[:5]}")
    decisions = {d["cid"]: d for d in readings.read_jsonl(a.data / "check" / "gradable_decisions.jsonl")}
    split = [c for c, v in seen.items() if v[0][0] != v[1][0]]
    missing = [c for c in split if c not in decisions or not decisions[c].get("reason")]
    if missing:
        raise SystemExit(f"split requests without a hand decision in check/gradable_decisions.jsonl: {missing}")
    pid = {r["cid"]: r["pid"] for r in rows}
    out = []
    for c, v in seen.items():
        if not v[0][0] and not v[1][0]:
            out.append({"cid": c, "pid": pid[c], "kind": KIND, "reason": f"{v[0][1]} / {v[1][1]}",
                        "found_by": "gradable.py"})
        elif c in split and decisions[c].get("exclude"):
            out.append({"cid": c, "pid": pid[c], "kind": KIND, "reason": decisions[c]["reason"],
                        "found_by": "gradable.py, hand decision"})
    kept = [x for x in readings.read_jsonl(a.exclude) if not str(x.get("found_by", "")).startswith("gradable.py")]
    a.exclude.parent.mkdir(parents=True, exist_ok=True)
    a.exclude.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in kept + out))
    print(f"{len(out)} requests not gradable -> {a.exclude} ({len(kept)} other rows kept)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    j = sub.add_parser("judge")
    j.add_argument("--data", type=Path, default=common.DATA)
    j.add_argument("--workers", type=int, default=4)
    j.add_argument("--only", nargs="+")
    p = sub.add_parser("apply")
    p.add_argument("--data", type=Path, default=common.DATA)
    p.add_argument("--exclude", type=Path, required=True)
    a = ap.parse_args()
    {"judge": judge, "apply": apply}[a.step](a)


if __name__ == "__main__":
    main()
