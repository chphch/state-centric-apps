"""Two question shapes whose answers code reads only with a reading of their own (README.md §단계 6, check 7;
README.md §짧은 값; values.py):

  either-or  a question that asks which of two options holds ("Is Statics pset 7 due today, or do I have till
             later?") but was written with a yes-or-no answer, so an answer that names an option ("due today") reads
             as no value. Its answer becomes the options form with the question's two option phrases, each paired
             with the bare yes or no that picks it (yes_no).
  role       an options question whose answer is every option it names, which may ask which option is which ("which
             one is going to ping me, and which is just sitting there"); read as the set of options, an answer that
             names both passes whichever way round it puts them. Its answer gains the role word and the option the
             expected result gives that role (role).

For one request set (--data, a data folder with request_set.jsonl):

    python3 answer_forms.py scan [--data <folder>]             # the candidates code finds; no model
    python3 answer_forms.py confirm [--data <folder>] [--workers 4] # `claude -p` reads each either-or candidate
    python3 answer_forms.py apply [--data <folder>] [--dry]    # the hand decisions into request_set.jsonl
--data defaults to the category's request set folder (common.DATA).

scan: the questions the set keeps that are either-or candidates (a yes-or-no answer and "or" in the question's words)
or role candidates (an options answer whose value is every option). confirm: a `claude -p` call (claude-opus-5-5,
effort high; ../../eval/llm.py), ten either-or candidates at a time, sees only the questions and says for each
whether it offers two options either of which can be the whole answer, and if so the two option phrases word for word
from the question and which one a bare yes and a bare no pick; code checks the phrases as an options answer
(values.spec_problems) and writes <folder>/check/either_or_read.jsonl (one row per question); the calls go to
<folder>/check/either_or_calls.jsonl, and a question already read for the same text is not asked again. Role
candidates are read by hand. apply: <folder>/check/answer_forms.jsonl holds the hand decision for every candidate —
cid, kind (either_or or role), base (sha256 of the answer it was decided for), reason, and the new "answer" or "keep":
true — and apply writes the new answers into request_set.jsonl; a candidate with no decision stops it, and a decision
whose base is not the current answer is reported stale and not applied. apply runs after the step that writes
request_set.jsonl (s6_expected.py, or the set's own step), since that step writes the answers it settled. The
prompt's words and examples are those of the app category DATAACT_CATEGORY names (default todo;
../../categories/), so set it to the category whose request set --data is. Standard library only.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path

import common
import values

SYSTEM = common.fill("You read questions people asked their ${ASSISTANT} and say how each can be answered. Follow "
                     "the instructions exactly and answer in the requested JSON only.")
PROMPT = common.fill("""Each item below is a question a person asked their ${ASSISTANT}. A test set grades the assistant's answer to each with yes or no. Some of these questions offer two options and ask which one holds ("${EITHER_OR}"), so a person could just as well answer by naming an option ("${EITHER_OR_OPTION}") as by saying yes or no. Others are plain yes-or-no questions whose "or" only joins words inside what is asked ("${PLAIN_OR}") or adds "or not".

For each question say:
- "two_options": true when the question offers two options and either one can be the whole answer; false otherwise.
- When true: "options", the two options as short phrases copied word for word from the question, each naming its option so that an answer using those words picks it, neither containing the other; "yes", the option a bare "yes" picks; "no", the option a bare "no" picks.
- "why": one short sentence.

Questions:
{items}

Answer with a JSON list only, one object per question in the same order: [{{"cid": "...", "two_options": true, "options": ["...", "..."], "yes": "...", "no": "...", "why": "..."}}, ...]""")
BATCH = 10
EFFORT = "high"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def sha(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def either_or(r: dict) -> bool:
    """A kept question answered yes or no whose words hold "or" (an answer already converted is still one)."""
    return (not r["excluded"] and r["cell"]["action"] == "ask" and bool(re.search(r"\bor\b", r["request"], re.I))
            and (r["answer"]["type"] == "yes_no" or bool(r["answer"].get("yes_no"))))


def role(r: dict) -> bool:
    """A kept options question whose answer is every option it names."""
    a = r["answer"] or {}
    return (not r["excluded"] and r["cell"]["action"] == "ask" and a.get("type") == "options"
            and not a.get("yes_no") and values.canonical("options", a["value"]) == values.canonical("options",
                                                                                                    a["options"]))


def candidates(rows: list[dict]) -> list[tuple[str, dict]]:
    return [("either_or", r) for r in rows if either_or(r)] + [("role", r) for r in rows if role(r)]


def proposal(r: dict, read: dict) -> tuple[dict | None, list[str]]:
    """The options answer a read gives a yes-or-no question, and what is wrong with it."""
    if not read.get("two_options"):
        return None, []
    pairs = {"yes": read.get("yes"), "no": read.get("no")}
    spec = {"type": "options", "options": read.get("options"), "yes_no": pairs}
    if r["answer"]["type"] != "yes_no" or r["answer"]["value"] not in ("yes", "no"):
        return None, [f"the answer is {r['answer']['type']} {r['answer'].get('value')!r}, not yes or no"]
    spec["value"] = [pairs[r["answer"]["value"]]] if pairs[r["answer"]["value"]] else None
    return spec, values.spec_problems(spec, r["request"]) or values.value_problems("options", spec["value"],
                                                                                  spec["options"])


def confirm(data: Path, workers: int) -> None:
    check = data / "check"
    out, calls = check / "either_or_read.jsonl", check / "either_or_calls.jsonl"
    rows = read_jsonl(data / "request_set.jsonl")
    done = {r["cid"]: r for r in read_jsonl(out) if r.get("request_sha256")}
    found = [r for kind, r in candidates(rows) if kind == "either_or"]
    todo = [r for r in found if done.get(r["cid"], {}).get("request_sha256") != sha(r["request"])]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    print(f"{len(found)} either-or candidates in {data}; {len(todo)} to read in {len(batches)} calls "
          f"(effort {EFFORT})")

    def ask(batch: list[dict]) -> tuple[list[dict], dict]:
        items = "\n".join(f"{r['cid']}: {r['request']}" for r in batch)
        text, meta = common._llm.claude(PROMPT.format(items=items), SYSTEM, effort=EFFORT)
        got = common._llm.parse_json(text)
        if not isinstance(got, list) or [g.get("cid") for g in got] != [r["cid"] for r in batch]:
            raise ValueError(f"the answer does not hold one object per question in order: {text[:300]}")
        return got, {"text": text, **meta}

    for batch, result in common.run_parallel(ask, batches, workers):
        if isinstance(result, Exception):
            print(f"FAILED {[r['cid'] for r in batch]}: {result}")
            continue
        got, meta = result
        common.append_jsonl(calls, {"cids": [r["cid"] for r in batch], **meta})
        for r, read in zip(batch, got):
            spec, wrong = proposal(r, read)
            common.append_jsonl(out, {"cid": r["cid"], "request_sha256": sha(r["request"]), "read": read,
                                      "proposal": spec, "problems": wrong})
            print(f"{r['cid']}: {'two options' if read.get('two_options') else 'yes or no'}"
                  + (f" {spec['options']} yes={spec['yes_no']['yes']!r} value={spec['value']}" if spec else "")
                  + (f" PROBLEMS {wrong}" if wrong else ""))


def apply(data: Path, dry: bool) -> None:
    path = data / "request_set.jsonl"
    rows = read_jsonl(path)
    decided = {d["cid"]: d for d in read_jsonl(data / "check" / "answer_forms.jsonl")}
    missing, stale, changed = [], [], 0
    for kind, r in candidates(rows):
        d = decided.get(r["cid"])
        if d is None or d.get("kind") != kind:
            missing.append(r["cid"])
            continue
        if d.get("keep") or r["answer"] == d["answer"]:
            continue
        if d["base"] != sha(r["answer"]):
            stale.append(r["cid"])
            continue
        wrong = values.spec_problems(d["answer"], r["request"]) or values.value_problems(
            "options", d["answer"]["value"], d["answer"]["options"])
        if wrong:
            raise SystemExit(f"{r['cid']}: the decided answer breaks the form: {wrong}")
        r["answer"] = d["answer"]
        changed += 1
    if missing:
        raise SystemExit(f"{len(missing)} candidates have no decision of their kind in check/answer_forms.jsonl: "
                         f"{missing}")
    if stale:
        print(f"STALE decisions, not applied (the answer changed since): {stale}")
    print(f"{changed} answers changed -> {path}" + (" (dry)" if dry else ""))
    if not dry and changed:
        tmp = path.with_suffix(".jsonl.tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        os.replace(tmp, path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("scan", "confirm", "apply"))
    ap.add_argument("--data", type=Path, default=common.DATA, help="a request set's data folder")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.step == "scan":
        found = candidates(read_jsonl(a.data / "request_set.jsonl"))
        for kind, r in found:
            print(f"{kind} {r['cid']}: {r['request']}")
        print(f"{len(found)} candidates")
    elif a.step == "confirm":
        confirm(a.data, a.workers)
    else:
        apply(a.data, a.dry)


if __name__ == "__main__":
    main()
