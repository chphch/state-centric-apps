"""Step 4 of a port, its cases (README.md, step 4 and section 옮기기): from each write operation of the app's API, one
case for the twin copies (runtime_tester.py). A case makes one change twice: through the app's API, and through the
port, where the user's agent solves the case's request (test_agent.py); the two copies are then compared row by row.

    python3 -I case_writer.py APP_JSON start            the start state as the case's user sees it in the port
    python3 -I case_writer.py APP_JSON write [--only ID,...] [--force] [--workers N]   one case per operation
    python3 -I case_writer.py APP_JSON write --again    write again the cases step 4's latest twin run sent back to
                                                        the case, with what the app answered to their calls (sent_back)

A call (case_writer, claude-opus-5-5, effort in exoapp/llmcalls.py EFFORT) writes each case. It sees the operation
(its route and its code, in the app's operations file, <version>.operations.json, which the app's folder makes: the
controller method and the form request that checks its body for Firefly III, apps/fireflyiii/api_operations.py; the
code as labelled parts and the fields it accepts for wger, apps/wger/api_operations.py) and the start state, and
nothing of the port: not the state documentation, the state spec's rules or their translations. Where one app's API
differs from another's (what it answers, how bodies are checked, its words for its things), the instructions take
app.json's api.cases (CASES_WORDS) and api.notes. The request is what a user says to their agent; a request that named the port's tables or told how to write them would do the agent's part
(experiment principles 2 and 5, REQUIREMENTS.md §논문 서술, the two-processes line). What every call shares (the
instructions, the start state) is its system prompt, read from the prompt cache after the first call; the operation is
its prompt. A case that does not have the shape below is written again once with what was wrong.

Each command is a run of step 4 (runs.py). start asks the deployed server (deploy.py, step 3) for every table as the
case's user (app.json's deploy.users, the first) and keeps the tables that hold rows, at most 50 rows each, as
<version>.start.json. write keeps the cases as <version>.cases.jsonl, one per line:

    {"name": "<operation id>", "op": "<METHOD> <route>", "api": [["<METHOD> /api/v1/...", <body>], ...],
     "request": "<what the user asks their agent>", "made_by": {<the call>}}
    {"name": "<operation id>", "op": "...", "skip": "<why no case can make this change>", "made_by": {...}}

A line written before requests (2026-11-26) has "sql" and "change" instead of "request"; load_cases still reads it as
statements sent as they are. Each case makes what it needs and names it after itself. A later API call of a case may use
an earlier one's response, "{{<i>.<path>}}" (runtime_tester.resolve_refs).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import runs  # noqa: E402
from exoapp import llmcalls  # noqa: E402

START_ROWS = 50  # rows of one table shown to the case writer
OP = re.compile(r"^((GET|POST|PUT|PATCH|DELETE|TASKER|INTENT|BROADCAST) (/\S*)|CLI [\w-]+)$")  # any path: wger 1.0's writes are /workout/api/...?do=…

# Where one app's API differs from another's, the system prompt takes the app's own words: app.json's api.cases, each
# key filling one place of system_text. Firefly III's app.json gives the words the prompt was first written with, so
# its cases' system prompt is the same text to the byte (tests/test_case_writer.py); an app without them gets these,
# with its api.notes where the API's shapes are told (api_writes.py's writer takes the same notes).
CASES_WORDS = {
    "kind": "API",  # what the app keeps (Firefly III: "REST API")
    "path": "<path>",  # a call's path in the answer's shape ("/api/v1/...")
    "makes": "a parent row before a child, the row it changes or deletes",  # what calls before the operation make
    "ref": "",  # an example of a reference, after "stands for that value" (': "/api/v1/tags/{{0.data.id}}"')
    "answers": None,  # what the API answers (JSON:API's data.id); None: api.notes
    "request_example": "",  # an example request after "included" (' ("Add an asset account named X …")')
    "nouns": "",  # the app's words for its things after "for its things" (" (account, transaction, …)")
    "bodies": "as its code checks them",  # how bodies are checked ("as the form request checks them: dates …")
}


# ── what the case writer is told ──────────────────────────────────────────────────────────────────────────────────
def makers_text(ops: list[dict[str, Any]] | None) -> str:
    """The fields each create call accepts, for the calls a case makes before its operation, when the operations
    file lists fields (wger's; Firefly III's gives the form request with each operation instead, so its text is
    empty). A call sees only its own operation's code: a wger 2.0 case for a training day made its workout with a
    name and a description, which that release's workout does not have (its only text is comment), so the API
    dropped them while the request asked for them, in 24 of 56 cases (step 4, 2026-11-27)."""
    lines = []
    for o in ops or []:
        method = o["op"].split(" ", 1)[0]
        fields = [f for f in o.get("fields") or [] if isinstance(f, dict) and not f.get("read_only")]
        if method == "POST" and fields:
            lines.append(f"- {o['op']}: " + ", ".join(
                f"{f['name']}{' (required)' if f.get('required') else ''}" for f in fields))
    if not lines:
        return ""
    return ("\n\nThe fields each create call of the API accepts (no other field of a body is stored), for the calls "
            "that make what an operation needs:\n" + "\n".join(lines))


def system_text(title: str, release: str, start: dict[str, Any], cases: dict[str, Any] | None = None,
                notes: str | None = None, ops: list[dict[str, Any]] | None = None) -> str:
    """The instructions every call of one app shares: CASES_WORDS filled with app.json's api.cases, the start state,
    and the fields each create call accepts when the operations list them (makers_text)."""
    w = {**CASES_WORDS, **(cases or {})}
    answers = w["answers"] if w["answers"] is not None else (notes or "").strip()
    answers = f" {answers}" if answers else ""
    return f"""You write test cases for a port of {title} (release {release}) to a framework where the user's agent \
works on the app's data for the user. The app keeps its {w['kind']}. A case makes one change twice, on two copies of \
the same database: once through the app's API, and once by the user's agent, which gets the case's request in the \
user's words and works out by itself how to do it. The two copies are then compared row by row, so the request must \
ask for exactly the change the API calls make.

Answer with one JSON object and nothing else:
{{"name": "<the operation's id>", "api": [{{"op": "<METHOD> {w['path']}", "body": <JSON body or null>}}, ...], \
"request": "<what the user asks their agent>"}}
or, when the operation changes nothing the user's data holds, {{"name": "<id>", "skip": "<why>"}}.

1. The last API call is the operation itself. The calls before it make what it needs ({w['makes']}). Make every such \
row in the case itself: each case starts from the start state below, and only that is there for sure.
2. Give everything the case makes a name, description or text that starts with the case's name (dots become \
hyphens), so that no case collides with another and the agent can find it by that name.
3. A later call may use an earlier call's response: "{{{{<i>.<path>}}}}", with i counted from 0 and the path by keys \
and list indices, stands for that value{w['ref']}.{answers}
4. The request is what this user would say to their agent to get the same result as all of the case's API calls, \
in the same order: one step per call, the steps that make what the operation needs included{w['request_example']}. \
Say it in the app's own words for its things{w['nouns']}, as the app shows them to its user. Give every value the \
calls give that ends up stored: names, amounts, dates (a date the call names is that date, not today), types, \
currencies, flags, order. Leave out what the calls leave to the app, so the agent leaves it too.
5. The request says what to do, never how: no table or column names, no SQL, no API routes or field names, no ids \
(refer to a thing by its name or by what the request said about it). The agent knows the app's data from its own \
documentation, which you do not see, and finding the way is its part of the test.
6. Bodies use the API's field names and formats {w['bodies']}.
7. Every URL a case gives (a webhook's url, a link) is under https://example.invalid/, followed by the case's name: \
that name never resolves, so no test request leaves the machine, and both sides meet the same failure.

The start state, as the case's user has it (each table that holds rows, at most {START_ROWS} rows):

{json.dumps(start, ensure_ascii=False, indent=1, default=str)}{makers_text(ops)}"""


def prompt_text(op: dict[str, Any]) -> str:
    """The operation as the app's operations file gives it, in either shape: the code as labelled parts and the fields
    its code accepts (wger: "code": [{"label", "lang", "text"}], "fields", shown as api_writes.writer_prompt shows
    them), or the controller method and the form request that checks its body (Firefly III: "controller",
    "request", shown as this prompt first showed them)."""
    parts = [f"The operation: {op['op']} (its id {op['id']}; its route parameters: "
             f"{', '.join(op.get('parameters') or []) or 'none'})."]
    if op.get("code"):
        parts += [f"{c.get('label') or 'Its code'}:\n```{c.get('lang') or ''}\n{c.get('text') or ''}\n```"
                  for c in op["code"]]
        if op.get("fields"):
            parts.append("The fields its code accepts, as the code reads them:\n"
                         + json.dumps(op["fields"], ensure_ascii=False, indent=1, default=str))
    else:
        if op.get("controller"):
            parts.append(f"The controller method:\n```php\n{op['controller']}\n```")
        if op.get("request"):
            parts.append(f"The form request that checks its body:\n```php\n{op['request']}\n```")
        else:
            parts.append("It takes no form request.")
    parts.append("Write its case.")
    return "\n\n".join(parts)


# ── what a case must be ───────────────────────────────────────────────────────────────────────────────────────────
def route_pattern(op: str) -> re.Pattern:
    """The operation's method and path: a {parameter} matches any one path segment or a {{reference}}, and an
    optional one, {parameter?} (Laravel's), also nothing with its slash (Firefly III 6.7.9, 2026-11-25:
    PUT /api/v1/currencies/{currency_code?} matched no call, so its case was refused twice)."""
    method, path = op.split(" ", 1)
    segment = r"(?:[^/{}]+|\{\{[^}]+\}\})"
    out = re.escape(path)
    out = re.sub(r"/\\\{\w+\\\?\\\}", lambda m: f"(?:/{segment})?", out)
    out = re.sub(r"\\\{\w+\\\}", lambda m: segment, out)
    return re.compile(rf"^{method} {out}$")


def problems(case: Any, op: dict[str, Any], routes: list[re.Pattern] | None = None,
             ops: list[str] | None = None) -> list[str]:
    """What is wrong with a written case. `routes` are the app's write operations (route_pattern of each): a call that
    writes must be one of them (2026-11-26: a case's first call, POST /api/v1/rule_groups, was a route the app does not
    have, so the app's side changed nothing); a read (GET) is not among them and is not checked. `ops` are the same
    operations as "<METHOD> <path>": the request may name none of their routes (route_prefixes)."""
    if not isinstance(case, dict):
        return ["the answer is not a JSON object"]
    out = []
    if case.get("name") != op["id"]:
        out.append(f"name is {case.get('name')!r}, not the operation's id {op['id']!r}")
    if "skip" in case:
        if not isinstance(case["skip"], str) or not case["skip"].strip():
            out.append("skip gives no reason")
        return out
    api = case.get("api")
    shape = "/api/..." if op["op"].split(" ", 1)[-1].startswith("/api/") else "<path>"
    if not isinstance(api, list) or not api:
        out.append("api is not a list of calls")
    else:
        for i, call in enumerate(api):
            if not isinstance(call, dict) or not isinstance(call.get("op"), str) or not OP.match(call["op"]):
                out.append(f"api[{i}] is not {{\"op\": \"<METHOD> {shape}\", \"body\": ...}}")
            elif "body" in call and not isinstance(call["body"], (dict, list, type(None))):
                out.append(f"api[{i}].body is not a JSON object, list or null")
            elif routes and not call["op"].startswith("GET ") and not any(r.match(call["op"]) for r in routes):
                out.append(f"api[{i}] {call['op']!r} is none of the app's write routes")
        last = api[-1].get("op") if isinstance(api[-1], dict) else None
        if isinstance(last, str) and not route_pattern(op["op"]).match(last):
            out.append(f"the last call {last!r} is not the operation {op['op']!r}")
    request = case.get("request")
    if not isinstance(request, str) or not request.strip():
        out.append("request does not say what the user asks their agent")
    elif SQL_IN_REQUEST.search(request) or any(p in request for p in route_prefixes([op["op"], *(ops or [])])):
        out.append("request says how (SQL or an API route); say only what the user wants done")
    return out


# a request that tells the agent how: a SQL statement (its keywords in capitals, so that "delete from my accounts"
# in a user's words is not one) or an API route
SQL_IN_REQUEST = re.compile(r"\b(INSERT\s+INTO|UPDATE\s+[\w.\"]+\s+SET|DELETE\s+FROM|SELECT\s+.+?\s+FROM)\b|/api/v\d",
                            re.DOTALL)


def route_prefixes(ops: list[str]) -> set[str]:
    """The first two segments of each operation's path ("<METHOD> <path>"), before any parameter or query: what a
    request that names one of the app's routes contains (/workout/api, /api/v2), where one segment alone (/workout)
    could be an ordinary word."""
    out = set()
    for op in ops:
        path = re.split(r"[?{]", op.split(" ", 1)[-1], maxsplit=1)[0]
        segments = [s for s in path.split("/") if s]
        if len(segments) >= 2:
            out.add("/" + "/".join(segments[:2]))
    return out


def to_line(case: dict[str, Any], op: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    line = {"name": op["id"], "op": op["op"]}
    if "skip" in case:
        line["skip"] = case["skip"]
    else:
        line.update(api=[[c["op"], c.get("body")] for c in case["api"]], request=case["request"])
    return {**line, "made_by": meta}


def load_cases(path: Path, user: str) -> list[Any]:
    """The written cases as runtime_tester.Case, in the file's order, skips left out: a request for the agent, or,
    on a line written before requests, the statements sent as they are."""
    import runtime_tester as RT  # noqa: PLC0415
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        if "skip" not in c and "error" not in c:
            out.append(RT.Case(c["name"], user, [tuple(x) for x in c["api"]], c.get("sql") or [],
                               request=c.get("request")))
    return out


# ── the commands ──────────────────────────────────────────────────────────────────────────────────────────────────
def app_settings(app_json: Path) -> dict[str, Any]:
    raw = json.loads(Path(app_json).read_text(encoding="utf-8"))
    return {"name": raw["name"], "version": raw["version"], "title": raw.get("title", raw["name"]),
            "release": raw.get("release", raw["version"]), "prefix": raw["prefix"],
            "user": str(raw["deploy"]["users"][0]), "api": raw.get("api") or {}}


def start(app_json: Path) -> None:
    import deploy  # noqa: PLC0415 - the deployed server is step 3's
    from exoapp import schema as S  # noqa: PLC0415

    s = app_settings(app_json)
    three = runs.latest(s["name"], s["version"], "step3")
    if three is None or not (three / "schema.md").exists():
        raise SystemExit("step 3 has not deployed the app: deploy.py APP_JSON up")
    schema = S.load(three / "schema.md")
    app = deploy.App(app_json)
    with runs.Run.open(s["name"], s["version"], "step4", "start") as run:
        state, refused = {}, {}
        for t in schema.tables:
            out = deploy.run_sql(app, s["user"], f"SELECT * FROM {t.qualified} LIMIT {START_ROWS}")
            if not out["ok"]:
                refused[t.qualified] = out["error"]
            elif out["result"]:
                state[t.qualified] = out["result"]
        target = run.file(f"{s['version']}.start.json")
        target.write_text(json.dumps({"user": s["user"], "deployed": three.name, "tables": state,
                                      "unreadable": refused}, indent=1, ensure_ascii=False, default=str) + "\n",
                          encoding="utf-8")
        print(f"start state as user {s['user']}: {len(state)} tables hold rows, {len(refused)} unreadable -> {target}")


def log_call(path: Path, key: str, answer: llmcalls.Answer, round_: int) -> None:
    meta = answer.meta or {}
    record = {"step": "4 case_writer", "id": key, "round": round_,
              "when": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "model": llmcalls.MODEL,
              "models": meta.get("models"), "effort": meta.get("effort"), "cache": meta.get("cache", True),
              "usage": meta.get("usage") or {}, "cost_usd": meta.get("cost_usd"), "seconds": meta.get("seconds"),
              "prompt_sha256": answer.prompt_sha256, "system_sha256": answer.system_sha256, "error": answer.error,
              **{k: meta.get(k) for k in ("commit", "uncommitted", "claude_version")}}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def sent_back(four: Path) -> dict[str, str]:
    """What `write --again` tells the case writer about each case that step 4's find-what-to-fix sent back to the case
    (cause "statements") in the latest twin run: the earlier case's request and calls with what the app answered to
    each, as step 1 writes a refused write again with the app's answer. Nothing of the port's side goes with it (no
    rule, statement or finding of the port; experiment principles 2 and 5). wger 2.0's nutritionplaninfo.create was
    a case the app answers with HTTP 500 whatever its body, which an earlier run of the writer had skipped."""
    triage_file, report_file = four / "triage.json", four / "report.json"
    if not triage_file.exists() or not report_file.exists():
        raise SystemExit("--again needs step 4's latest run to be a twin run with its find-what-to-fix (triage.json)")
    triage = json.loads(triage_file.read_text(encoding="utf-8"))
    cases = {c["case"]: c for c in json.loads(report_file.read_text(encoding="utf-8"))["cases"]}
    out = {}
    for name, t in triage.items():
        if t.get("cause") != "statements" or name not in cases:
            continue
        c = cases[name]
        calls = "\n".join(f"- {x['operation']} {json.dumps(x.get('arguments'), ensure_ascii=False)}: "
                          + ("taken" if x.get("outcome") == "taken" else f"refused: {str(x.get('error', ''))[:800]}")
                          for x in c.get("api", []))
        out[name] = (f"Your earlier case for this operation asked: {(c.get('agent') or {}).get('request', '')}\n"
                     f"Its calls, as the app answered them:\n{calls}\nRun next to the request, the case did not make "
                     "one change both ways. Write it again so that its calls make the operation's change and its "
                     "request asks for that same change, or skip it when no case can make this change.")
    return out


def write(app_json: Path, only: set[str] | None, force: bool, workers: int,
          call: llmcalls.Call = llmcalls.claude, again: bool = False) -> dict[str, Any]:
    import rule_checker as RC  # noqa: PLC0415 - its warm runner: the shared system prompt read from the cache

    s = app_settings(app_json)
    four = runs.latest(s["name"], s["version"], "step4")
    ops_file = four / f"{s['version']}.operations.json" if four else None
    start_file = four / f"{s['version']}.start.json" if four else None
    if ops_file is None or not ops_file.exists():
        raise SystemExit("no operations file in step 4's latest run: the app's folder makes it (api_operations.py)")
    if start_file is None or not start_file.exists():
        raise SystemExit("no start state in step 4's latest run: case_writer.py APP_JSON start")
    ops = json.loads(ops_file.read_text(encoding="utf-8"))
    effort = llmcalls.EFFORT["case_writer"]
    with runs.Run.open(s["name"], s["version"], "step4", "cases") as run:
        cases_file = run.file(f"{s['version']}.cases.jsonl")
        have = {}
        if cases_file.exists():
            for line in cases_file.read_text(encoding="utf-8").splitlines():
                c = json.loads(line)
                have[c["name"]] = c
        system = system_text(s["title"], s["release"], json.loads(start_file.read_text(encoding="utf-8"))["tables"],
                             s["api"].get("cases"), s["api"].get("notes"), ops)
        log = llmcalls.PromptLog(run.file(f"{s['version']}.prompts.jsonl"))
        log.add(system)
        told = sent_back(four) if again else {}
        due = [o for o in ops if (only is None or o["id"] in only)
               and (force or o["id"] not in have or "error" in have[o["id"]] or o["id"] in told)]
        if again:
            due = [o for o in due if o["id"] in told]
        by_id = {o["id"]: o for o in ops}
        routes = [route_pattern(o["op"]) for o in ops]
        feedback: dict[str, str] = {}
        summary = {"operations": len(ops), "written": 0, "skipped": 0, "failed": {}, "again": sorted(told)}
        for round_ in (1, 2):
            jobs = []
            for o in due:
                p = prompt_text(o) + (f"\n\n{told[o['id']]}" if o["id"] in told else "") + (
                    f"\n\nYour earlier answer was not a case:\n{feedback[o['id']]}\nWrite it again."
                    if o["id"] in feedback else "")
                log.add(p)
                jobs.append(llmcalls.Job(o["id"], p, system, effort))
            answers = RC.run_warm(jobs, call, workers, RC.default_uncached(call))
            again = []
            for key, a in answers.items():
                log_call(run.file("calls.jsonl"), key, a, round_)
                op = by_id[key]
                meta = {"prompt_sha256": a.prompt_sha256, "system_sha256": a.system_sha256, "round": round_,
                        **{k: (a.meta or {}).get(k) for k in ("effort", "cost_usd", "commit", "claude_version")}}
                if a.error:
                    have[key] = {"name": key, "op": op["op"], "error": a.error, "made_by": meta}
                    continue
                try:
                    case = llmcalls.parse_json(a.text)
                except Exception as e:  # noqa: BLE001 - not JSON is a wrong shape like any other
                    case, found = None, [f"not JSON: {e}"]
                else:
                    found = problems(case, op, routes, [o["op"] for o in ops])
                if found:
                    have[key] = {"name": key, "op": op["op"], "error": "; ".join(found), "made_by": meta}
                    feedback[key] = "\n".join(f"- {x}" for x in found)
                    again.append(op)
                else:
                    have[key] = to_line(case, op, meta)
            due = again
            if not due:
                break
        order = [o["id"] for o in ops]
        cases_file.write_text("".join(json.dumps(have[i], ensure_ascii=False) + "\n" for i in order if i in have),
                              encoding="utf-8")
        for i in order:
            c = have.get(i)
            if c is None:
                continue
            if "error" in c:
                summary["failed"][i] = c["error"][:300]
            elif "skip" in c:
                summary["skipped"] += 1
            else:
                summary["written"] += 1
        print(json.dumps(summary, indent=1, ensure_ascii=False))
        return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("app_json", type=Path)
    ap.add_argument("command", choices=["start", "write"])
    ap.add_argument("--only")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--again", action="store_true")
    a = ap.parse_args(argv)
    if a.command == "start":
        start(a.app_json)
    else:
        write(a.app_json, set(a.only.split(",")) if a.only else None, a.force, a.workers, again=a.again)
    return 0


if __name__ == "__main__":
    sys.exit(main())
