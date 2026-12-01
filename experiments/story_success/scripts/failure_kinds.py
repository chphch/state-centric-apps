"""How condition 3's failed runs of stories whose data the app has a place for go wrong (the paper's limitation
paragraph of the first experiment; @user 2026-11-30): an analysis after the results, not part of the pre-registered
analysis, and it changes no grade. The kinds were fixed before any record was read.

The kind call chooses one kind for each run from the same record that causes.py builds (the request, the expected
result, the refusals, the conversation, the answer) and says whether the request needs app behavior beyond the change
it names; the kind check call, which did not choose, reads the same record and the choice and says whether it agrees
(principle 5). Both are `claude -p` calls of shared/eval/llm.py, claude-opus-5-5 at effort high.

    python3 -I scripts/failure_kinds.py run --root DIR [--workers 4]   # DIR/<app>/{grades.jsonl,request_set.jsonl,
                                                                          #   runs/<cid>/seed100/run.json}, DIR/cids.json
    python3 -I scripts/failure_kinds.py summary --root DIR

The runs are story_gains.py's failed_with_a_place_cids of condition 3 (runs/story_gains-<date>.json), whose cause
(causes.py) is not no_place. Writes DIR/<app>/kinds.jsonl; rows already there for the same prompt are kept.
Standard library.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import causes  # noqa: E402  (build, the record of a run)

llm = causes.llm
EFFORT = "high"
APPS = ("immich", "listenbrainz", "wger")
KINDS = {
    "app_behavior": "the agent made the change the request names but did not reproduce the rest of what the app does "
                    "for that operation (related rows in other tables, follow-up work, cleanup, or a check that the "
                    "work finished), or it changed more than the request asked",
    "query_logic": "the agent read the request right but read or computed the answer wrongly: a wrong filter, join, "
                   "aggregate, date or time, or unit",
    "misread": "the agent took the request to mean something other than what the person asked (a different item, "
               "value, period or action)",
    "unfinished": "the agent stopped before it finished: it gave no answer, gave up, or ran out of steps",
    "refused": "the app's rules refused what the agent sent and the agent did not get the request done another way",
    "other": "none of the above",
}
BEYOND = ("Say also whether the request needs app behavior beyond the change it names: rows in other tables, follow-up "
          "work, cleanup, or a side effect that the app carries out for that operation (true or false).")

CHOOSE_SYSTEM = (
    "You read the record of one failed run of an AI assistant on a person's request to an app, and say how it went "
    "wrong. A program already decided that the run failed and says how; you choose the one kind that best describes "
    "the failure. Answer in the requested JSON only.")
CHECK_SYSTEM = (
    "You check another reader's choice of the kind of a failed run of an AI assistant. You read the same record and the "
    "kind the other reader chose, decide for yourself, and say whether you agree. Answer in the requested JSON only.")
CHOOSE = ('Choose the one kind that best describes how the run failed. ' + BEYOND + ' Answer with JSON only: '
          '{{"kind": "<{names}>", "beyond": <true or false>, "reason": "<one or two sentences that point to the step '
          'of the record>"}}')
CHECK = ('The other reader chose the kind "{kind}" and said the request {beyond_text} app behavior beyond the change it '
         'names: {why}\nDecide for yourself which kind best describes the failure and whether the request needs such '
         'behavior, then say whether both are the same. Answer with JSON only: {{"kind": "<{names}>", "beyond": <true '
         'or false>, "agrees": <true or false>, "reason": "<one or two sentences>"}}')


def body(row: dict[str, Any], request: dict[str, Any], run: dict[str, Any], app: str) -> str:
    text = causes.build(row, request, run, None, "c3", app)
    head, _, _ = text.partition("The possible causes:")
    return head + "The possible kinds:\n" + "\n".join(f"- {k}: {v}" for k, v in KINDS.items()) + "\n{choice}"


def one(row: dict[str, Any], request: dict[str, Any], run: dict[str, Any], app: str) -> dict[str, Any]:
    names = "|".join(KINDS)
    b = body(row, request, run, app)
    prompt = b.replace("{choice}", CHOOSE.format(names=names))
    text, meta = llm.claude(prompt, CHOOSE_SYSTEM, effort=EFFORT)
    got = llm.parse_json(text)
    kind = got.get("kind") if isinstance(got, dict) else None
    if kind not in KINDS or not isinstance(got.get("beyond"), bool):
        raise ValueError(f"{app} {row['cid']}: the kind call answered {text[:200]}")
    check = b.replace("{choice}", CHECK.format(names=names, kind=kind, why=got.get("reason", ""),
                                                beyond_text="needs" if got["beyond"] else "does not need"))
    ctext, cmeta = llm.claude(check, CHECK_SYSTEM, effort=EFFORT)
    c = llm.parse_json(ctext)
    c = c if isinstance(c, dict) else {}
    agrees = c.get("agrees") is True and c.get("kind") == kind and c.get("beyond") == got["beyond"]
    return {"app": app, "cid": row["cid"], "seed": row["seed"], "kind": kind, "beyond": got["beyond"],
            "reason": got.get("reason", ""), "check": {"kind": c.get("kind"), "beyond": c.get("beyond"),
                                                       "agrees": agrees, "reason": c.get("reason", "")},
            "final": kind if agrees else "disputed", "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "calls": {"kind": {"model": llm.MODEL, "effort": EFFORT, "answer": text, "meta": meta},
                      "check": {"model": llm.MODEL, "effort": EFFORT, "answer": ctext, "meta": cmeta}}}


def jl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def run(root: Path, workers: int) -> None:
    cids = json.loads((root / "cids.json").read_text())
    jobs, lock = [], threading.Lock()
    for app in APPS:
        grades = {g["cid"]: g for g in jl(root / app / "grades.jsonl")}
        requests = {r["cid"]: r for r in jl(root / app / "request_set.jsonl")}
        have = {r["cid"] for r in jl(root / app / "kinds.jsonl")}
        jobs += [(app, grades[c], requests[c]) for c in cids[app] if c not in have]

    def work(job: tuple[str, dict, dict]) -> None:
        app, g, req = job
        r = json.loads((root / app / "runs" / g["paths"]["conversation"]).read_text(encoding="utf-8"))
        row = one(g, req, r, app)
        with lock, (root / app / "kinds.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(work, jobs))
    print(f"{len(jobs)} runs read now")


def summary(root: Path) -> None:
    rows = [r for app in APPS for r in jl(root / app / "kinds.jsonl")]
    print(f"{len(rows)} runs; disputed {sum(r['final'] == 'disputed' for r in rows)}")
    for app in APPS + ("all",):
        rs = [r for r in rows if app in ("all", r["app"])]
        print(app, dict(collections.Counter(r["final"] for r in rs).most_common()),
              "beyond (agreed):", sum(r["final"] != "disputed" and r["beyond"] for r in rs), "of",
              sum(r["final"] != "disputed" for r in rs))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "summary"):
        p = sub.add_parser(name)
        p.add_argument("--root", type=Path, required=True)
        if name == "run":
            p.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    run(a.root, a.workers) if a.cmd == "run" else summary(a.root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
