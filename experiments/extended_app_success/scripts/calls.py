"""The X requests' expected calls (../README.md §초기 상태와 요청, X story 의 기대 호출): for each X request, a `claude
-p` call (함수 호출 옮기기, xhigh) turns what its expected result says must happen outside the app (track A's
"outside") into calls of the version's minimal library functions that the agent calls, with the fixed value each
returns in the runs; a call that did not write them (함수 호출 옮기기 검사, high) checks them against that text.

    python3 -I calls.py write <version> [--workers 4] [--only CID ...]
    python3 -I calls.py show <version>          # the functions the agent gets, and how many rows are done

What the translating call sees: the request and its moment, its expected result (in the app: the answer, or the
checks with their values before and after; outside the app: track A's text), the person's data in the initial state
(<version>/userdb/U1.db, hypothesis 3's state listing), the version's table docs, and the functions the agent gets
(libapp.agent_functions: each with its parameters, from its signature, and its description, the App code item's text,
which is all the requesting agent reads of them). It does not see the library's source, which the agent does not see
either. It answers the calls in libapp.py's expected-call form, or that no function does the work.

Code checks each answer (CODE_TRIES answers, each asked again with what is wrong): every function is one the agent
gets, the arguments bind to its signature with every required parameter given, "ignore" names only its parameters,
and "returns" is JSON. Then:
  - calls found: the check call gets the request, the outside text and the functions, and the calls; "ok", or
    "wrong" with why. A wrong answer goes back to the translating call once with why, and is checked again; one still
    wrong goes to review.jsonl, with no row in expected.jsonl until a decision (review_decisions.jsonl, {"cid",
    "decision": "keep" or "leave out", "why"}) is applied by `materials.py assemble`'s rule (a kept row is written to
    expected.jsonl by hand, with the why).
  - a version that gives the agent no function at all: "missing" by code, with no call.
  - no function: a second translating call that does not see the first (CANNOT_FIND = 2, as materials.py's
    CANNOT_HOLD); only when it finds none too is the row {"cid", "calls": [], "missing": <both reasons>}, which fails
    the request (README.md: the extension falls short). When it finds calls, those are checked as above.
Writes <version>/calls/expected.jsonl (libapp.py's expected-call file, which version.json names), tries.jsonl (every
call with its answer and meta) and review.jsonl; resumes by request.
"""
from __future__ import annotations

import argparse
import inspect
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's folder out
import version_dir  # noqa: E402  (sets the import path)
from version_dir import app_info, app_of, load, read_jsonl, requests_of  # noqa: E402

import insert as h3_insert  # noqa: E402  (../h3/scripts/insert.py: the state listing)
import llm  # noqa: E402  (../../shared/eval/llm.py)
from runner import moment_text, request_time  # noqa: E402  (../../shared/eval/runner.py)

EFFORT = "xhigh"  # ../README.md §모델 호출: 함수 호출 옮기기 (as 정답 SQL 쓰기)
CHECK_EFFORT = "high"  # 함수 호출 옮기기 검사
CODE_TRIES = 3
CANNOT_FIND = 2
_LOCK = threading.Lock()

SYSTEM = ("You turn what must happen outside an app into calls of the app's functions. Answer with JSON only.")
PROMPT = """A person asked the assistant of their {kind}, {title}, on {moment}: "{request}"

Doing it needs work outside the app's data (an outside service, a model, the phone), which the app does through functions the assistant calls. What must happen:
- In the app's data: {inside}
- Outside the app: {outside}

Write the calls of the functions below that do the work outside the app, in the order they would be made: each function, its arguments by parameter name, and what it returns in this case (null when it returns nothing). The runs are graded on whether the assistant calls these functions with these arguments, and in the runs a function you name returns the value you give instead of doing its work, so:
- Give an argument the value the expected result fixes. Leave out a parameter that may keep its default. List in "ignore" every parameter whose value the expected result does not fix (such as a message's wording), and still give it a plausible value.
- Make what a function returns agree with the expected result and the person's data (a place, an identifier, a text the assistant then keeps in the app's data).
- Write only calls of the functions below, and only the calls the work outside the app needs: what the app's data must hold is written there by SQL, not by these calls.
- If none of the functions below can do the work outside the app, write no calls and say in "missing" what the app lacks.

The functions the assistant can call (apis.{name}.<function>(<parameter>=<value>, ...)):
{functions}

The app's tables:
{docs}

The person's data in the app now:
{state}

Answer with JSON only: {{"calls": [{{"function": "<name>", "arguments": {{"<parameter>": <value>, ...}}, "ignore": ["<parameter>", ...], "returns": <JSON value or null>}}, ...], "missing": "<what the app lacks; empty when there are calls>", "note": "<one short line>"}}"""
AGAIN = """

Your answer was:
{answer}
{problem} Answer again."""
CHECK_SYSTEM = "You check calls of an app's functions against what they must do. Answer with JSON only."
CHECK = """A person asked the assistant of their {kind}, {title}: "{request}"

What must happen outside the app: {outside}

Someone turned that into these calls of the app's functions, each with its arguments, the parameters whose value does not matter ("ignore"), and the value it returns in this case:
{calls}

The functions:
{functions}

Do these calls do what must happen outside the app: all of it, nothing it does not ask for, each argument the value the text fixes (a parameter in "ignore" may have any value), and each returned value one that agrees with the text? Work the app keeps in its own data is not theirs to do.

Answer with JSON only: {{"verdict": "ok" or "wrong", "why": "<one sentence; empty when ok>"}}"""


def functions_of(frame: Any) -> dict[str, tuple[Any, Any]]:
    functions, problems = frame.library()
    if problems:
        raise SystemExit("the version's library: " + "; ".join(problems))
    return functions


def functions_text(functions: dict[str, tuple[Any, Any]]) -> str:
    """Each function as the agent reads it: its signature and its description (the App code item's text)."""
    seen_items: dict[str, str] = {}
    out = []
    for name, (fn, f) in functions.items():
        out.append(f"- {name}{inspect.signature(fn)}")
        if f.module not in seen_items:
            seen_items[f.module] = name
            out.append(f"  description (shared by the functions of {f.module}): {f.description}")
        else:
            out.append(f"  description: as {seen_items[f.module]}'s above")
    return "\n".join(out)


def inside_text(request: dict[str, Any]) -> str:
    """The request's expected result in the app's data: the answer, or each check's value before and after."""
    if request["cell"]["action"] == "ask":
        return f"the assistant answers {json.dumps(request.get('answer'), ensure_ascii=False)}"
    if not request.get("checks"):
        return "nothing changes"
    return "; ".join(f"{c['question']} (before: {json.dumps(c.get('before'), ensure_ascii=False)}, after: "
                     f"{json.dumps(c.get('after'), ensure_ascii=False)})" for c in request["checks"])


def problems_of(answer: Any, functions: dict[str, tuple[Any, Any]]) -> list[str]:
    """What code finds wrong in an answer (the module's doc)."""
    if not isinstance(answer, dict):
        return ["the answer is not one JSON object"]
    calls = answer.get("calls") or []
    if not isinstance(calls, list):
        return ['"calls" is not a list']
    if not calls and not str(answer.get("missing") or "").strip():
        return ['there are no calls and "missing" says nothing']
    found = []
    for i, c in enumerate(calls, 1):
        if not isinstance(c, dict) or c.get("function") not in functions:
            found.append(f"call {i} names no function the assistant can call ({c.get('function') if isinstance(c, dict) else c!r})")
            continue
        fn = functions[c["function"]][0]
        args = c.get("arguments") or {}
        if not isinstance(args, dict):
            found.append(f"call {i}: arguments is not an object")
            continue
        try:
            inspect.signature(fn).bind(**args)
        except TypeError as e:
            found.append(f"call {i} ({c['function']}): the arguments do not fit its parameters: {e}")
        params = set(inspect.signature(fn).parameters)
        bad = [p for p in c.get("ignore") or [] if p not in params]
        if bad:
            found.append(f"call {i} ({c['function']}): ignore names {bad}, which are not its parameters")
        try:
            json.dumps(c.get("returns"))
        except (TypeError, ValueError):
            found.append(f"call {i} ({c['function']}): returns is not a JSON value")
    return found


def clean(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"function": c["function"], "arguments": c.get("arguments") or {}, "ignore": list(c.get("ignore") or []),
             "returns": c.get("returns")} for c in calls]


class Calls:
    def __init__(self, folder: Path):
        self.folder = folder
        self.frame, self.module = load(folder)
        self.info = app_info(app_of(folder))
        self.functions = functions_of(self.frame)
        self.out = folder / "calls"
        self.out.mkdir(exist_ok=True)
        self.state = h3_insert.state_text(self.frame, self.frame.start_db)
        self.docs = self.frame.docs_text()

    def log(self, cid: str, kind: str, answer: str, meta: dict) -> None:
        with _LOCK, (self.out / "tries.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"cid": cid, "kind": kind, "answer": answer, "meta": meta}, ensure_ascii=False) + "\n")

    def translate(self, request: dict[str, Any], told: str = "") -> dict[str, Any]:
        now = request_time(request)
        prompt = PROMPT.format(kind=self.info["kind"], title=self.info["title"], moment=moment_text(self.module, now),
                               request=request["request"], inside=inside_text(request), outside=request["outside"],
                               name=self.frame.name, functions=functions_text(self.functions), docs=self.docs,
                               state=self.state) + told
        for _ in range(CODE_TRIES):
            text, meta = llm.claude(prompt, SYSTEM, effort=EFFORT)
            self.log(request["cid"], "translate", text, meta)
            try:
                answer = llm.parse_json(text)
            except ValueError as e:
                prompt += AGAIN.format(answer=text[:3000], problem=f"It is not the JSON asked for ({e}).")
                continue
            bad = problems_of(answer, self.functions)
            if not bad:
                return {"calls": clean(answer.get("calls") or []), "missing": str(answer.get("missing") or "").strip(),
                        "note": answer.get("note", "")}
            prompt += AGAIN.format(answer=text[:3000], problem="It has these problems: " + "; ".join(bad) + ".")
        raise RuntimeError(f"{request['cid']}: no answer that fits after {CODE_TRIES} tries")

    def check(self, request: dict[str, Any], calls: list[dict[str, Any]]) -> dict[str, Any]:
        text, meta = llm.claude(CHECK.format(kind=self.info["kind"], title=self.info["title"],
                                             request=request["request"], outside=request["outside"],
                                             calls="\n".join(json.dumps(c, ensure_ascii=False) for c in calls),
                                             functions=functions_text(self.functions)),
                                CHECK_SYSTEM, effort=CHECK_EFFORT)
        self.log(request["cid"], "check", text, meta)
        got = llm.parse_json(text)
        return {"verdict": got.get("verdict"), "why": got.get("why", "")}

    def one(self, request: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        cid = request["cid"]
        if not self.functions:  # nothing to find: code knows the answer, no call is needed
            return "expected", {"cid": cid, "calls": [], "missing": "the version gives the agent no function "
                                "(no App code item says the agent calls one)"}
        first = self.translate(request)
        if not first["calls"]:
            second = self.translate(request)  # a call that does not see the first
            if not second["calls"]:
                return "expected", {"cid": cid, "calls": [], "missing": f"{first['missing']} | {second['missing']}"}
            first = {**second, "first_missing": first["missing"]}
        verdict = self.check(request, first["calls"])
        if verdict["verdict"] == "ok":
            return "expected", {"cid": cid, "calls": first["calls"], **({"note": first["note"]} if first["note"] else {})}
        again = self.translate(request, f"\n\nThese calls were written for it:\n"
                               f"{json.dumps(first['calls'], ensure_ascii=False)}\nA check found: {verdict['why']} "
                               "Write the calls again.")
        if not again["calls"]:
            return "review", {"cid": cid, "why": "the check found the calls wrong, and the rewrite found no function",
                              "first": first, "check": verdict, "again": again}
        verdict2 = self.check(request, again["calls"])
        if verdict2["verdict"] == "ok":
            return "expected", {"cid": cid, "calls": again["calls"], "rewritten": verdict["why"]}
        return "review", {"cid": cid, "why": "the check still finds the calls wrong after one rewrite",
                          "first": first, "check": verdict, "again": again, "check_again": verdict2}

    def write(self, workers: int, only: list[str] | None) -> None:
        done = {r["cid"] for kind in ("expected", "review") for r in read_jsonl(self.out / f"{kind}.jsonl")}
        todo = [r for r in requests_of(app_of(self.folder)) if r.get("class") == "X" and not r.get("excluded")
                and r["cid"] not in done and (not only or r["cid"] in only)]
        no_outside = [r["cid"] for r in todo if not str(r.get("outside") or "").strip()]
        if no_outside:
            raise SystemExit(f"X requests with no outside text (track A's): {no_outside}")
        print(f"{len(todo)} X requests to translate ({len(done)} done); {len(self.functions)} functions", flush=True)

        def run(r: dict[str, Any]) -> tuple[dict[str, Any], Any]:
            try:
                return r, self.one(r)
            except Exception as e:  # noqa: BLE001 - reported, the request stays to do
                return r, e

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for r, res in pool.map(run, todo):
                if isinstance(res, Exception):
                    print(r["cid"], "FAILED", str(res)[:300], flush=True)
                    continue
                kind, row = res
                with _LOCK, (self.out / f"{kind}.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                print(r["cid"], kind, "missing" if row.get("missing") else len(row.get("calls") or []), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("write", "show"))
    ap.add_argument("version", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", nargs="+")
    a = ap.parse_args()
    folder = a.version.resolve()
    if a.step == "show":
        frame, _ = load(folder)
        print(functions_text(functions_of(frame)))
        for kind in ("expected", "review"):
            print(kind, len(read_jsonl(folder / "calls" / f"{kind}.jsonl")))
        return
    Calls(folder).write(a.workers, a.only)


if __name__ == "__main__":
    main()
