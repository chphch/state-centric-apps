"""The generator's check step done by `claude -p` (../conversion/README.md §옮기기 절차 (how) 5, ../archived/new_app/README.md
§만드는 절차 (how) 4; research-radar task-tree SP.8.19.15.4.18), beside the frozen generator (exoapp/) as
exoapp_additions.py is. What a developer did by hand with exoapp/cli.py check-example, choose and resolve-basis is done
by calls that wrote none of what they judge, and written through the same functions (examples.mark, compiling.choose,
basis.resolve), so the frozen generator reads the outcome as it reads a developer's. What the sentence and its basis
leave open goes to the developer as a question.

    python3 -I experiments/shared/exoapp_checks.py examples <schema.md> [--workers 6]
    python3 -I experiments/shared/exoapp_checks.py choose <schema.md> [--repo R --tag T | --basis-text F]
    python3 -I experiments/shared/exoapp_checks.py replies <schema.md> --replies <file> [--basis F] [--workers 4]

examples: the examples still unchecked (<판>.examples.jsonl), item by item: one call at EFFORT sees what the example
writer saw (every table as the agent reads it, how a write runs, the item's sentence), the code the sentence names
when it is a port's (--repo, --tag), and the item's examples (the rows given, the write, whether the app takes or
refuses it, the rows left after), not the SQL nor the example writer's reasons; it says of each whether it is right
about the app (ok, or wrong with what the app does instead).

choose: the items whose tries behave differently (<판>.test.json, status "diverged", with where they differ): one call
sees the sentence, each try's SQL and the differences, and what decides the sentence's meaning — the code its basis
names (a port: --repo, --tag) or the acceptance criteria (a new app: --basis-text) — and picks the try that behaves as
the sentence says, or says the sentence and its basis do not decide it, which becomes a question
(<판>.questions.jsonl).

replies: the refutations a writer answered without changing the sentence (lines "<id>: <reply>" in --replies), of the
sentence as it now stands (a refutation of an older wording is left alone, as freezing leaves it): one call that
wrote neither the sentence nor the refutation sees the sentence, the code its basis names, the code the refutation or
the reply names besides (each `<path>#<name>` in them, cut the same way at the same tag), the refutation and the
reply, and says which holds. The reply holding resolves the refutation as dismissed (basis.resolve, the note the
reply and why); the refutation holding goes to <basis>.arbitration.jsonl for the writer, who alone changes the state
schema. A reply with no such refutation is listed as unmatched.

Every call is recorded in <file>.checks_calls.jsonl beside what it judged (prompt sha256, model, effort).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the exoapp package is in this folder
import exoapp_additions  # noqa: E402,F401  (the stored forms and the signed-in account the apps after Tasks.org use)
from exoapp import basis, compiled, compiling, describe, examples, llmcalls  # noqa: E402
from exoapp.schema import load as load_schema  # noqa: E402

EFFORT = "high"  # as the generator's own calls (exoapp/README.md §LLM 단계)

EXAMPLE_SYSTEM = "You check example writes against what an app's sentence says. Answer with JSON only."
EXAMPLE_PROMPT = """An app's data model is written in sentences. For one rule or change, examples were written to show what it means: the rows the tables hold first, one write, and whether the app takes or refuses it, with the rows the tables hold after it when the app takes it. Say for each example whether it is right about this app.

# The app's tables, as the agent reads them (every sentence of every table)
{docs}

# How a write runs
A write is one SQL statement on the tables named {app}.<table>. Times are the user's local wall-clock text in the forms each column's type gives, in the zone {zone}. Each write runs at the moment its example gives, local time. A table takes only the writes its change sentences say it takes; its rules refuse what they say; the app fills what the columns say it fills. The app checks the rows a statement writes one after another, each against the tables as they are when that row is written. {signed_in}

# The {kind} the examples are for
{item} {sentence}
{code}
# The examples
{examples}

An example is "ok" when the app would take or refuse its write as the example says, and the rows after are what the app leaves (a value the app fills that cannot be known beforehand, such as a new key, may be left out): judge by this sentence together with every other sentence of the tables{by_code}. Else it is "wrong", and say what the app does instead.

Answer with JSON only: {{"examples": [{{"id": "<the example's id>", "check": "ok" or "wrong", "why": "<one sentence>"}}, ...]}}"""

CHOOSE_SYSTEM = "You pick which SQL behaves as an app's sentence says. Answer with JSON only."
CHOOSE_PROMPT = """An app's data model is written in sentences, and SQL was written three times, separately, for one of them. The tries behave differently on the same writes. Pick the try whose behaviour is what the sentence says.

The sentence ({item}): {sentence}

The tries:
{tries}

Where they behave differently (the same examples and random writes run on each):
{differences}

What decides what the sentence means:
{basis}

Answer with JSON only: {{"pick": <the try's number, or null when the sentence and what decides it leave the difference open>, "why": "<one sentence>", "question": "<when pick is null: what the developer must decide, in one sentence; else empty>"}}"""

REPLY_SYSTEM = "You decide, from an app's code, between a refutation of a sentence and its author's reply. Answer with JSON only."
REPLY_PROMPT = """A sentence of an app's data model was checked against the code it names, and the check refuted it. The sentence's writer answered the refutation without changing the sentence. Read the code and say which holds.

The sentence ({where}): {sentence}

The code it names:
{code}
{named}
The refutation: {refutation}

The writer's reply: {reply}

Answer with JSON only: {{"holds": "reply" or "refutation", "why": "<one sentence, citing the code>"}}"""


def _record(path: Path, row: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def _call(prompt: str, system: str, log: Path, what: dict[str, Any], call: llmcalls.Call) -> Any:
    text, meta = call(prompt, system, EFFORT)
    _record(log, {**what, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "answer": text,
                  "meta": meta})
    return llmcalls.parse_json(text)


def _signed(why: str) -> str:
    return f"{why} [claude -p, effort {EFFORT}, exoapp_checks.py]"


# ── examples ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _example_text(e: dict[str, Any]) -> str:
    takes = "refuses" if e.get("expect") == "refuse" else "takes"
    lines = [f"Example {e['id']} (at {e.get('now')}):", f"  rows first: {json.dumps(e.get('given'), ensure_ascii=False)}",
             f"  the write: {e.get('write')}", f"  the app {takes} it"]
    if e.get("after") is not None:
        lines.append(f"  rows after: {json.dumps(e.get('after'), ensure_ascii=False)}")
    return "\n".join(lines)


def _cut(repo: Path, tag: str | None, refs: list[str]) -> str:
    """Each `<path>#<name>` cut from the repository at the tag as the basis check cuts it."""
    parts = []
    for ref in refs:
        path, _, name = ref.partition("#")
        source = basis.read_file(repo, tag, path)
        part = basis.excerpt(source, name, path) if source is not None else None
        parts.append(f"{ref}:\n{part}" if part else f"{ref}: not found")
    return "\n\n".join(parts)


def _code_of(item: str, schema: Any, repo: Path | None, tag: str | None) -> str:
    """The code a sentence's basis names (a port's); empty without a repo."""
    if repo is None:
        return ""
    return _cut(repo, tag, next((t.text.basis for t in basis.targets(schema) if t.id == item), []))


def judge_examples(schema_path: Path, examples_path: Path | None = None, workers: int = 6,
                   call: llmcalls.Call = llmcalls.claude, repo: Path | None = None,
                   tag: str | None = None, zone: str = "America/Los_Angeles") -> dict[str, Any]:
    schema = load_schema(schema_path)
    path = examples_path or examples.path_for(schema)
    rows = examples.load(path)
    sentence = {it.id: it.source for it in compiled.items(schema)}
    kinds = {it.id: it.kind for it in compiled.items(schema)}
    docs = describe.render(describe.describe(schema))
    todo: dict[str, list[dict[str, Any]]] = {}
    for e in examples.current(schema, rows):
        if e.get("check") == "unchecked":
            todo.setdefault(e["item"], []).append(e)
    log = path.with_name(path.name + ".checks_calls.jsonl")
    jobs = []
    for item, group in todo.items():
        code = _code_of(item, schema, repo, tag)
        jobs.append(llmcalls.Job(key=item, prompt=EXAMPLE_PROMPT.format(
            docs=docs, app=schema.name, zone=zone, kind="rule" if kinds.get(item) == "check" else "change",
            signed_in=exoapp_additions.EXAMPLE_LINE.format(account=exoapp_additions._account_text()),
            item=item, sentence=sentence.get(item, "(not in the schema)"),
            code=f"\nThe code this sentence names:\n{code}\n" if code else "",
            by_code=" and with what the code above does" if code else "",
            examples="\n\n".join(_example_text(e) for e in group)), system=EXAMPLE_SYSTEM, effort=EFFORT))
    judged, unusable = 0, {}
    for a in llmcalls.run_all(jobs, call, workers):
        _record(log, {"item": a.key, "prompt_sha256": a.prompt_sha256, "answer": a.text, "meta": a.meta})
        try:
            got = {x["id"]: x for x in llmcalls.parse_json(a.text or "")["examples"]}
        except (ValueError, KeyError, TypeError) as e:
            unusable[a.key] = a.error or str(e)
            continue
        for e in todo[a.key]:
            verdict = got.get(e["id"])
            if verdict and verdict.get("check") in ("ok", "wrong"):
                examples.mark(rows, e["id"], verdict["check"], _signed(verdict.get("why", "")))
                judged += 1
    examples.save(path, rows)
    return {"items": len(jobs), "judged": judged, "unusable": unusable}


# ── choose ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _basis_text(item: Any, schema: Any, repo: Path | None, tag: str | None, basis_text: str | None) -> str:
    if basis_text:
        return basis_text
    if repo is None:
        return "(nothing beyond the sentence)"
    return _code_of(item, schema, repo, tag) or "(the sentence names no code)"


def choose_tries(schema_path: Path, compiled_path: Path | None = None, report_path: Path | None = None,
                 repo: Path | None = None, tag: str | None = None, basis_text: str | None = None,
                 call: llmcalls.Call = llmcalls.claude) -> dict[str, Any]:
    schema = load_schema(schema_path)
    compiled_path = compiled_path or schema_path.with_name(schema_path.stem + ".compiled.json")
    report_path = report_path or schema_path.with_name(schema_path.stem + ".test.json")
    art = compiled.load(compiled_path)
    report = json.loads(report_path.read_text())
    sentence = {f"{it.kind} {it.id}": it.source for it in compiled.items(schema)}
    log = compiled_path.with_name(compiled_path.name + ".checks_calls.jsonl")
    questions = schema_path.with_name(schema_path.stem + ".questions.jsonl")
    picked, asked = [], []
    for key, entry_report in report.get("items", {}).items():
        if entry_report.get("status") != "diverged":
            continue
        kind, item = key.split(" ", 1)
        entry = next((e for e in art["entries"] if e["kind"] == kind and e["id"] == item), None)
        if entry is None or entry.get("choice"):
            continue
        tries = "\n\n".join(f"Try {t['n']}:\n{json.dumps(t.get('sql'), ensure_ascii=False, indent=1)}"
                            for t in entry.get("tries") or [] if t.get("sql") is not None)
        differences = "\n".join(f"- {pair}: {'; '.join(found)}"
                                for pair, found in (entry_report.get("differences") or {}).items())
        got = _call(CHOOSE_PROMPT.format(item=item, sentence=sentence.get(key, ""), tries=tries,
                                         differences=differences or "(not reported)",
                                         basis=_basis_text(item, schema, repo, tag, basis_text)),
                    CHOOSE_SYSTEM, log, {"item": key}, call)
        if isinstance(got, dict) and isinstance(got.get("pick"), int):
            compiling.choose(art, kind, item, got["pick"], _signed(got.get("why", "")))
            picked.append(key)
        else:
            _record(questions, {"item": key, "question": (got or {}).get("question", ""),
                                "why": (got or {}).get("why", ""), "from": "choose"})
            asked.append(key)
    compiled.save(art, compiled_path)
    return {"picked": picked, "questions": asked}


# ── replies ────────────────────────────────────────────────────────────────────────────────────────────────────────
REPLY_LINE = re.compile(r"^\s*(?:[-*]\s*)?`?([\w.]+)`?\s*:\s*(.+?)\s*$")
CODE_REF = re.compile(r"[\w./-]+\.[A-Za-z]\w*#[\w$]+")  # a basis's `<path>#<name>`


def replies_of(path: Path) -> dict[str, str]:
    """The writer's replies: lines "<id>: <reply>", the last for an id counting."""
    out = {}
    for line in path.read_text().splitlines():
        m = REPLY_LINE.match(line)
        if m and "." in m.group(1):
            out[m.group(1)] = m.group(2)
    return out


def arbitrate(schema_path: Path, replies_path: Path, basis_path: Path | None = None, workers: int = 4,
              call: llmcalls.Call = llmcalls.claude) -> dict[str, Any]:
    schema = load_schema(schema_path)
    basis_path = basis_path or basis.path_for(schema)
    judgments = basis.load(basis_path)
    replies = replies_of(replies_path)
    current = {t.id: t.text.sha256 for t in basis.targets(schema)}
    log = basis_path.with_name(basis_path.name + ".checks_calls.jsonl")
    out_path = basis_path.with_name(basis_path.name.removesuffix(".jsonl") + ".arbitration.jsonl")
    open_ = {}
    for j in judgments:
        if j.get("resolution") == "open" and j["id"] in replies and current.get(j["id"]) == j["source_sha256"]:
            open_[j["id"]] = j  # the latest open refutation of the sentence as it stands
    jobs = []
    for item, j in open_.items():
        repo, tag, own = Path(j["repo"]), j.get("tag"), j.get("basis") or []
        named = list(dict.fromkeys(r for r in CODE_REF.findall(f"{j.get('reason', '')}\n{replies[item]}")
                                   if r not in own))
        jobs.append(llmcalls.Job(key=item, prompt=REPLY_PROMPT.format(
            where=j.get("where", item), sentence=j.get("sentence", ""), code=_cut(repo, tag, own),
            named=f"\nThe code the refutation or the reply names besides:\n{_cut(repo, tag, named)}\n" if named
            else "", refutation=j.get("reason", ""), reply=replies[item]), system=REPLY_SYSTEM, effort=EFFORT))
    dismissed, kept = [], []
    for a in llmcalls.run_all(jobs, call, workers):
        _record(log, {"item": a.key, "prompt_sha256": a.prompt_sha256, "answer": a.text, "meta": a.meta})
        try:
            got = llmcalls.parse_json(a.text or "")
            holds = got["holds"]
        except (ValueError, KeyError, TypeError):
            continue
        if holds == "reply":
            basis.resolve(judgments, a.key, "dismissed", _signed(f"{replies[a.key]} — {got.get('why', '')}"))
            dismissed.append(a.key)
        elif holds == "refutation":
            _record(out_path, {"id": a.key, "holds": "refutation", "why": got.get("why", ""),
                               "reply": replies[a.key]})
            kept.append(a.key)
    basis.save(basis_path, judgments)
    return {"dismissed": dismissed, "refutation_holds": kept, "unmatched": sorted(set(replies) - set(open_))}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="step", required=True)
    e = sub.add_parser("examples")
    e.add_argument("schema", type=Path)
    e.add_argument("--examples", type=Path)
    e.add_argument("--workers", type=int, default=6)
    e.add_argument("--repo", type=Path, help="a port's app repository: the code a sentence names goes to the call")
    e.add_argument("--tag")
    e.add_argument("--zone", default="America/Los_Angeles")
    c = sub.add_parser("choose")
    c.add_argument("schema", type=Path)
    c.add_argument("--compiled", type=Path)
    c.add_argument("--report", type=Path)
    c.add_argument("--repo", type=Path)
    c.add_argument("--tag")
    c.add_argument("--basis-text", type=Path)
    r = sub.add_parser("replies")
    r.add_argument("schema", type=Path)
    r.add_argument("--replies", type=Path, required=True)
    r.add_argument("--basis", type=Path, help="the basis judgments (default: <판>.basis.jsonl beside the schema)")
    r.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.step == "examples":
        out = judge_examples(a.schema, a.examples, a.workers, repo=a.repo, tag=a.tag, zone=a.zone)
    elif a.step == "choose":
        out = choose_tries(a.schema, a.compiled, a.report, a.repo, a.tag,
                           a.basis_text.read_text() if a.basis_text else None)
    else:
        out = arbitrate(a.schema, a.replies, a.basis, a.workers)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
