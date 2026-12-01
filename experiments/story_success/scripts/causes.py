"""Why a run failed (../README.md §채점, 상한과 맞대기): the cause call chooses one cause of each failed run from the run's
record, and the cause check call, which did not choose, reads the same record and the chosen cause and says whether it
agrees (principle 5). Both are `claude -p` calls of shared/eval/llm.py, claude-opus-5-5 at effort high.

    python3 -I scripts/causes.py run --app A --cond c1|c2|c3 --out runs/<app>-<cond>-<date> --runs DIR
            --requests JSONL [--checks JSONL] [--workers 4]       # reads --out/grades.jsonl, writes --out/causes.jsonl
    python3 -I scripts/causes.py show-prompts                      # the two calls' system prompts and the cause names

The four causes: misread (the agent took the request to mean something else), composed (it meant the right thing and
wrote the statement or the calls wrongly, or did not finish), refused (the app refused what it sent and the agent did not
get past it), no_place (the app has nothing that holds or does what the request needs). A cause the check call does not
agree with is final "disputed" and is reported as such; the chosen cause and the check's are both kept. Rows already in
causes.jsonl for the same prompt are kept. Standard library.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]
EVAL = HERE.parent / "shared" / "eval"
sys.path.insert(0, str(EVAL))
import llm  # noqa: E402

EFFORT = "high"
CAUSES = {
    "misread": "the agent took the request to mean something other than what the person asked (a different item, "
               "value, period or action)",
    "composed": "the agent read the request right but wrote the statement or the calls wrongly: wrong values, a "
                "missing or extra step, wrong arguments, a result it did not check, or it stopped before it finished",
    "refused": "the app refused what the agent sent (an error, a rejected statement or call) and the agent did not "
               "get the request done in another way",
    "no_place": "the app has nothing that holds or does what the request needs (no table or column, no function or "
                "operation), so no statement or call could have done it",
}
MESSAGE_CAP = 1500  # characters kept of each message of the conversation
CONVERSATION_CAP = 24000

CHOOSE_SYSTEM = (
    "You read the record of one failed run of an AI assistant on a person's request to an app, and say why it failed. "
    "A program already decided that the run failed and says how; you choose the one cause that best explains it. "
    "Answer in the requested JSON only.")
CHECK_SYSTEM = (
    "You check another reader's choice of the cause of a failed run of an AI assistant. You read the same record and "
    "the cause the other reader chose, decide for yourself which cause explains the failure, and say whether you "
    "agree. Answer in the requested JSON only.")

PROMPT = """A person asked their assistant, working on the app "{app}", on {moment}:
"{request}"

The assistant used {interface}.

What a correct run leaves: {expected}

The program's verdict on the run: {verdict}. {reason}
{refusals}
The assistant's work (its code and what the app returned), cut where long:
{conversation}

The assistant's final answer: {answer}

The possible causes:
{causes}
{choice}"""

CHOOSE = ('Choose the one cause that best explains why the run failed. Answer with JSON only: {{"cause": "<{names}>", '
          '"reason": "<one or two sentences that point to the step of the record>"}}')
CHECK = ('The other reader chose the cause "{cause}": {why}\nDecide for yourself which cause best explains the failure, '
         'then say whether it is the same. Answer with JSON only: {{"cause": "<{names}>", "agrees": <true or false>, '
         '"reason": "<one or two sentences>"}}')


def clip(text: str, cap: int) -> str:
    text = str(text)
    return text if len(text) <= cap else text[:cap * 2 // 3] + f"\n[... {len(text) - cap} characters left out ...]\n" + text[-cap // 3:]


def conversation(run: dict[str, Any], request: dict[str, Any]) -> str:
    """The run's messages from the one that carries the request on, each cut, with the whole cut to a cap."""
    messages = run.get("messages") or []
    start = next((i for i, m in enumerate(messages) if m.get("role") == "user" and request["request"] in str(m.get("content"))),
                 max(0, len(messages) - 12))
    parts = [f"[{m.get('role')}] {clip(m.get('content'), MESSAGE_CAP)}" for m in messages[start + 1:]]
    text = "\n".join(parts)
    return clip(text, CONVERSATION_CAP) if text else "(no steps)"


def refusals(run: dict[str, Any]) -> str:
    out = []
    for c in run.get("calls") or []:
        if c.get("outcome") == "refused":
            out.append(f"- refused: {clip(c.get('sql') or c.get('tool'), 300)} -> {clip(c.get('error'), 400)}")
    for h in run.get("http") or []:
        if isinstance(h.get("status"), int) and h["status"] >= 400:
            out.append(f"- HTTP {h['status']}: {h.get('method')} {h.get('url')}")
    return ("What the app refused:\n" + "\n".join(out[:15]) + "\n") if out else "The app refused nothing.\n"


def expected_text(request: dict[str, Any]) -> str:
    sys.path.insert(0, str(HERE.parent / "shared" / "requests" / "scripts"))
    import values  # noqa: PLC0415
    base = values.expected_text(request) if (request.get("answer") or request.get("checks")) else ""
    if request.get("outside"):
        base = (base + " " if base else "") + f"Outside the app: {request['outside']}"
    return base or "(nothing in the app)"


def build(row: dict[str, Any], request: dict[str, Any], run: dict[str, Any], check_row: dict[str, Any] | None,
          cond: str, app: str) -> str:
    interface = ("SQL statements over the app's tables (apis.sql.execute)" if cond in ("c2", "c3")
                 else "one function for each operation of the app's API")
    reason = row["compared"].get("reason") or ""
    if check_row and check_row.get("missing"):
        reason += f" (the checks file says: {check_row['missing']})"
    from datetime import datetime  # noqa: PLC0415
    moment = datetime.fromisoformat(f"{request['today']} {request['scene']['time']}").strftime("%A, %B %-d, %Y, %-I:%M %p")
    return PROMPT.format(app=app, request=request["request"], moment=moment, interface=interface,
                         expected=expected_text(request), verdict=row["verdict"] + (
                             f" ({row['compared']['outcome']})" if row["compared"].get("outcome") else ""),
                         reason=reason, refusals=refusals(run), conversation=conversation(run, request),
                         answer=clip(row.get("answer"), 600), causes="\n".join(f"- {k}: {v}" for k, v in CAUSES.items()),
                         choice="{choice}")


def chosen(body: str) -> str:
    """The cause call's prompt for a run's prompt body (its sha256 is the row's prompt_sha256)."""
    return body.replace("{choice}", CHOOSE.format(names="|".join(CAUSES)))


def one(row: dict[str, Any], request: dict[str, Any], run: dict[str, Any], check_row: dict[str, Any] | None, cond: str,
        app: str) -> dict[str, Any]:
    names = "|".join(CAUSES)
    body = build(row, request, run, check_row, cond, app)
    chosen_prompt = chosen(body)
    text, meta = llm.claude(chosen_prompt, CHOOSE_SYSTEM, effort=EFFORT)
    got = llm.parse_json(text)
    cause = got.get("cause") if isinstance(got, dict) else None
    if cause not in CAUSES:
        raise ValueError(f"{row['cid']} seed{row['seed']}: the cause call named {cause!r}: {text[:200]}")
    check_prompt = body.replace("{choice}", CHECK.format(names=names, cause=cause, why=got.get("reason", ""),))
    ctext, cmeta = llm.claude(check_prompt, CHECK_SYSTEM, effort=EFFORT)
    c = llm.parse_json(ctext)
    ccause = c.get("cause") if isinstance(c, dict) else None
    agrees = bool(isinstance(c, dict) and c.get("agrees") is True and ccause == cause)
    return {"cid": row["cid"], "seed": row["seed"], "cond": cond, "cause": cause, "reason": got.get("reason", ""),
            "check": {"cause": ccause, "agrees": agrees, "reason": (c or {}).get("reason", "") if isinstance(c, dict) else ""},
            "final": cause if agrees else "disputed", "prompt_sha256": hashlib.sha256(chosen_prompt.encode()).hexdigest(),
            "calls": {"cause": {"model": llm.MODEL, "effort": EFFORT, "answer": text, "meta": meta},
                      "check": {"model": llm.MODEL, "effort": EFFORT, "answer": ctext, "meta": cmeta}}}


def run(app: str, cond: str, out: Path, runs: Path, requests: dict[str, dict], checks: dict[str, dict],
        workers: int) -> list[dict[str, Any]]:
    grades = [json.loads(x) for x in (out / "grades.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    failed = [g for g in grades if g["verdict"] != "correct"]
    path = out / "causes.jsonl"
    # a row is kept only for the same prompt: a run that was run again (or a grade that changed) builds another prompt,
    # so its earlier row, keyed by (cid, seed) alone, would be carried over to a run it never read
    have = {(r["cid"], r["seed"], r.get("prompt_sha256")): r
            for r in map(json.loads, path.read_text().splitlines())} if path.exists() else {}

    def key(g: dict[str, Any]) -> tuple[str, int, str]:
        run_json = json.loads((runs / g["paths"]["conversation"]).read_text(encoding="utf-8"))
        body = build(g, requests[g["cid"]], run_json, checks.get(g["cid"]), cond, app)
        return g["cid"], g["seed"], hashlib.sha256(chosen(body).encode()).hexdigest()

    keys = {(g["cid"], g["seed"]): key(g) for g in failed}
    todo = [g for g in failed if keys[(g["cid"], g["seed"])] not in have]
    lock = threading.Lock()

    def work(g: dict[str, Any]) -> None:
        run_json = json.loads((runs / g["paths"]["conversation"]).read_text(encoding="utf-8"))
        row = one(g, requests[g["cid"]], run_json, checks.get(g["cid"]), cond, app)
        with lock:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            have[(row["cid"], row["seed"], row["prompt_sha256"])] = row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(work, todo))
    done = [have[keys[(g["cid"], g["seed"])]] for g in failed]
    print(f"{app} {cond}: {len(failed)} failed runs, {len(todo)} causes chosen now, "
          f"{sum(d['final'] == 'disputed' for d in done)} disputed -> {path}")
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show-prompts")
    r = sub.add_parser("run")
    r.add_argument("--app", required=True)
    r.add_argument("--cond", required=True, choices=("c1", "c2", "c3"))
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--runs", type=Path, required=True)
    r.add_argument("--requests", type=Path, required=True)
    r.add_argument("--checks", type=Path)
    r.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "show-prompts":
        print(CHOOSE_SYSTEM, "\n", CHECK_SYSTEM, "\n", PROMPT, "\n", CHOOSE, "\n", CHECK, "\n", json.dumps(CAUSES, indent=1))
        return 0
    rd = lambda p: [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p and p.exists() else []  # noqa: E731
    run(a.app, a.cond, a.out, a.runs, {x["cid"]: x for x in rd(a.requests)}, {x["cid"]: x for x in rd(a.checks)}, a.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
