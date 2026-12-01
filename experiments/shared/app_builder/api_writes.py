"""Step 1 of a port, checked against the app itself (README.md §단계 1 and §옮기기; ../../../REQUIREMENTS.md §논문 서술,
the two-processes line): each of the app's API writes runs once on the original app, every row it changes is read
back, and sessions check that the state spec's sentences explain each change, adding or fixing the sentences that do
not. Checking each sentence against the code it cites (port.py basis) finds what a sentence says wrongly, never what
it leaves out: in Firefly III 6.7.9, after some 470 such checks, step 4 still found about 30 app behaviours the
sentences left out and 23 gaps or errors, most outside the functions the sentences cited (the code that runs on save,
type conversions, the code that puts the first data in).

    python3 -I port.py APP_JSON writes [--only OP,...] [--force] [--batch 20] [--rounds 2] [--workers 6]

It is a run of step 1 (runs.py). What it needs from the app's folder (apps/<app>/):
    app.json deploy   the original app: env, the script that starts it and its PostgreSQL server with `up`,
                      `snapshot NAME` and `down` (deploy.py; Firefly III: pg_env.py), template, cluster and base
    app.json api      adapter, "<file>:<class>" with the file's path from app.json's folder, the class
                      runtime_tester.AppAPI describes (start(db, now), call(operation, arguments), stop(), and reset()
                      when the database it serves was made again); args, optional, what the class is made with (wger:
                      ["2.0"]); notes, optional, what a writer must know of the API's shapes (where a new object's id is);
                      warm, optional, a light operation "<METHOD> <path>" made before each write's "before" read
                      (warm_up; Firefly III: "GET /api/v1/about")
    operations        <version>.operations.json in step 4's latest run, which the app's folder makes
                      (apps/fireflyiii/api_operations.py, apps/wger/api_operations.py): one {"id", "op": "<METHOD>
                      <path>", "parameters", …} per write of the API, with its code either as labelled parts and the
                      fields it accepts ("code": [{"label", "lang", "text"}], "fields": wger) or as the code that
                      handles it and the code that checks its body ("controller", "request": Firefly III); a path may
                      carry a query (wger 1.0's "?do=…"), and a write may be a GET

How it goes:
1. The state spec as step 1 keeps it must pass fix's checks (the format and the migrated database): the writes check
   comes after them, so that its sessions add to a state spec that agrees with the app's tables.
2. The original app comes up when it is down (deploy.App.env_up: env up, and the template by env snapshot), and goes
   down at the end when this run brought it up; one that was up stays up.
3. Writes. A call (api_writes, claude-opus-5-5, effort in ../exoapp/llmcalls.py EFFORT) writes one write per operation
   from the operation's code and the start state: the API calls that make what it needs, then the operation with as
   many of its fields as make sense together, so that the change shows what the app does with each. It is not step 4's
   case writer, and neither sees what the other wrote (REQUIREMENTS.md §평가, principle 5): step 4 then tests with
   cases made apart from what step 1 has matched. A write already kept is not written again unless --force; an answer
   that is not a write is written again once with what was wrong.
4. Each write runs once on the original app, on a copy of the template of its own, and every table of the app's
   database is read before and after (runtime_tester.base_tables and snapshot): the rows it added, deleted and
   changed. The app is served that copy and given one light request (api.warm) before the "before" read, so what it
   writes on its first request after starting is not counted as the write's change. A write the app refused is written again once with the app's answer and runs again; one still refused
   is kept with the answer and goes to no session (step 4 compares refusals).
5. Sessions (port.py's session, in WORK's isolation) get the writes, --batch at a time, as WORK/WRITES.md: each
   write's calls and their outcomes, and its changes table by table, each table marked as one the state spec
   describes, one it names in Out of scope, or neither. A session checks that the sentences explain every change,
   adds or fixes the sentences that do not (with their basis), and writes its verdict per write to
   WORK/out/writes_verdicts.json. It gets the developer's answers too, as fix does. Then fix.

What the run keeps (STEP_OF in runs.py):
    <version>.writes.jsonl           each operation's write: {"name", "op", "api": [[op, body], ...] | "skip", "made_by"}
    <version>.writes_run.jsonl       each write as it ran: its calls with their outcomes, and the rows it changed
    <version>.writes_verdicts.jsonl  each write's verdict: explained, changed (the sentences added or fixed), question,
                                     missing (the session gave none) or refused (the app refused the write), with
                                     the session
    calls.jsonl, writes.prompts.jsonl   every call of the run and each prompt once

A column whose name says it holds a secret (SECRET: password, token, …) is shown as hidden to the writer and in
WRITES.md: the test database's secrets are drawn at `env up` and never leave casablanca, and a session needs to know
only that such a column changed.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import json
import re
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
for _p in (SHARED, HERE):  # python -I leaves the script's folder off sys.path
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import port  # noqa: E402
import runs  # noqa: E402
from exoapp import llmcalls, pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

START_ROWS = 50  # rows of one table shown to the writer
SHOWN = 300  # characters of one value in WRITES.md
BATCH = 20  # writes one session checks
SECRET = re.compile(r"password|token|secret|remember|api_key|apikey|private|salt", re.I)
CALL = re.compile(r"^((GET|POST|PUT|PATCH|DELETE|TASKER|INTENT|BROADCAST) (/\S*)|CLI [\w-]+)$")  # CLI <command>: a terminal app's command (Joplin)
VERDICTS = ("explained", "changed", "question")
VERDICT_FILE = "writes_verdicts.json"  # in WORK/out, where the session writes it


# ── what the writer is told ───────────────────────────────────────────────────────────────────────────────────────
def writer_system(title: str, release: str, notes: str | None, start: dict[str, Any]) -> str:
    extra = f"\n{notes.strip()}\n" if notes and notes.strip() else ""
    return f"""You write one API write for each write operation of {title} (release {release}), to see what the app \
does with it. Each write runs once on the app's own server, as one user, from the start state below, and every row \
of the app's database it changes is read back; a reader then checks that a description of the app says that the app \
makes each change. So a write should show as much as it can of what its operation does with what it is given.

Answer with one JSON object and nothing else:
{{"name": "<the operation's id>", "api": [{{"op": "<METHOD> <path>", "body": <JSON body or null>}}, ...]}}
or, when no write of the operation can change the app's data from this start (it only reads, or it needs what no \
call of the API can make), {{"name": "<id>", "skip": "<why>"}}.

1. The last API call is the operation itself. The calls before it make what it needs (a parent row before a child, \
the row it changes or deletes). Make every such row in the write itself: the start state below is all there is.
2. Give everything the write makes a name, description or text that starts with the operation's id (dots become \
hyphens), so that its rows are easy to tell apart.
3. A later call may use an earlier call's response: "{{{{<i>.<path>}}}}", with i counted from 0 and the path by keys \
and list indices, stands for that value: "/api/v1/tags/{{{{0.data.id}}}}".
4. Give the operation every field its code accepts that makes sense together, optional ones included, with values \
its checks accept, so that the change shows what the app does with each of them. Keep the calls before it to what \
the operation needs.
5. Bodies use the API's field names and formats as its code checks them.
6. Every URL a write gives (a webhook's url, a link) is under https://example.invalid/, followed by the operation's \
id: that name never resolves, so nothing the app sends leaves the machine.
{extra}
The start state (each table of the app's data that holds rows, at most {START_ROWS} rows; a column that holds a \
secret shows as hidden):

{json.dumps(start, ensure_ascii=False, indent=1, default=str)}"""


def writer_prompt(op: dict[str, Any], feedback: str | None = None) -> str:
    """The operation as the app's operations file gives it, in either shape: the code as labelled parts and the fields
    its code accepts (wger: "code": [{"label", "lang", "text"}], "fields"), or the code that handles it and the code
    that checks its body (Firefly III: "controller", "request")."""
    parts = [f"The operation: {op['op']} (its id {op['id']}; its route parameters: "
             f"{', '.join(op.get('parameters') or []) or 'none'})."]
    if op.get("code"):
        parts += [f"{c.get('label') or 'Its code'}:\n```{c.get('lang') or ''}\n{c.get('text') or ''}\n```"
                  for c in op["code"]]
    else:
        if op.get("controller"):
            parts.append(f"The code that handles it:\n```\n{op['controller']}\n```")
        if op.get("request"):
            parts.append(f"The code that checks its body:\n```\n{op['request']}\n```")
        else:
            parts.append("No separate code checks its body.")
    if op.get("fields"):
        parts.append("The fields its code accepts, as the code reads them:\n"
                     + json.dumps(op["fields"], ensure_ascii=False, indent=1, default=str))
    if feedback:
        parts.append(feedback)
    parts.append("Write its write.")
    return "\n\n".join(parts)


def write_problems(write: Any, op: dict[str, Any], routes: list[re.Pattern] | None = None) -> list[str]:
    """What is wrong with a written write: case_writer's case without a request, any path. `routes` are the app's write
    operations (case_writer.route_pattern of each): a call that writes must be one of them; a read (GET) is not
    checked."""
    import case_writer  # noqa: PLC0415 - its route_pattern, the operation's method and path as a pattern
    if not isinstance(write, dict):
        return ["the answer is not a JSON object"]
    out = []
    if write.get("name") != op["id"]:
        out.append(f"name is {write.get('name')!r}, not the operation's id {op['id']!r}")
    if "skip" in write:
        if not isinstance(write["skip"], str) or not write["skip"].strip():
            out.append("skip gives no reason")
        return out
    api = write.get("api")
    if not isinstance(api, list) or not api:
        return [*out, "api is not a list of calls"]
    for i, call in enumerate(api):
        if not isinstance(call, dict) or not isinstance(call.get("op"), str) or not CALL.match(call["op"]):
            out.append(f"api[{i}] is not {{\"op\": \"<METHOD> /<path>\", \"body\": ...}}")
        elif "body" in call and not isinstance(call["body"], (dict, list, type(None))):
            out.append(f"api[{i}].body is not a JSON object, list or null")
        elif routes and not call["op"].startswith("GET ") and not any(r.match(call["op"]) for r in routes):
            out.append(f"api[{i}] {call['op']!r} is none of the app's write routes")
    last = api[-1].get("op") if isinstance(api[-1], dict) else None
    if isinstance(last, str) and not case_writer.route_pattern(op["op"]).match(last):
        out.append(f"the last call {last!r} is not the operation {op['op']!r}")
    return out


def to_line(write: dict[str, Any], op: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    line: dict[str, Any] = {"name": op["id"], "op": op["op"]}
    if "skip" in write:
        line["skip"] = write["skip"]
    else:
        line["api"] = [[c["op"], c.get("body")] for c in write["api"]]
    return {**line, "made_by": meta}


def log_call(path: Path, key: str, answer: llmcalls.Answer, round_: int) -> None:
    meta = answer.meta or {}
    record = {"step": "1 api_writes", "id": key, "round": round_,
              "when": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "model": llmcalls.MODEL,
              "models": meta.get("models"), "effort": meta.get("effort"), "cache": meta.get("cache", True),
              "usage": meta.get("usage") or {}, "cost_usd": meta.get("cost_usd"), "seconds": meta.get("seconds"),
              "prompt_sha256": answer.prompt_sha256, "system_sha256": answer.system_sha256, "error": answer.error,
              **{k: meta.get(k) for k in ("commit", "uncommitted", "claude_version")}}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def make_writes(cfg: Any, ops: list[dict[str, Any]], start: dict[str, Any], have: dict[str, dict[str, Any]], *,
                due: set[str], feedback: dict[str, str] | None = None, call: llmcalls.Call = llmcalls.claude,
                workers: int = 6, round_: int = 1) -> dict[str, Any]:
    """The writes of the operations in `due`, into `have` (by operation id): each written by one call, written again
    once when the answer is not a write. `feedback` adds to an operation's prompt what was wrong with its last write
    (the app's refusal). What happened, for the summary."""
    import rule_checker as RC  # noqa: PLC0415 - its warm runner: the shared system prompt read from the cache
    effort = llmcalls.EFFORT["api_writes"]
    system = writer_system(cfg.title, cfg.release, (cfg.api or {}).get("notes"), start)
    log = llmcalls.PromptLog(cfg.run.file("writes.prompts.jsonl"))
    log.add(system)
    by_id = {o["id"]: o for o in ops}
    routes = [_route(o["op"]) for o in ops]
    shape: dict[str, str] = {}
    todo = [o for o in ops if o["id"] in due]
    summary: dict[str, Any] = {"written": 0, "skipped": 0, "failed": {}, "cost_usd": 0.0}
    for shape_round in (1, 2):
        jobs = []
        for o in todo:
            more = "\n\n".join(x for x in ((feedback or {}).get(o["id"]),
                                           (f"Your earlier answer was not a write:\n{shape[o['id']]}\nWrite it again."
                                            if o["id"] in shape else None)) if x)
            p = writer_prompt(o, more or None)
            log.add(p)
            jobs.append(llmcalls.Job(o["id"], p, system, effort))
        answers = RC.run_warm(jobs, call, workers, RC.default_uncached(call))
        again = []
        for key, a in answers.items():
            log_call(cfg.calls, key, a, round_)
            summary["cost_usd"] += (a.meta or {}).get("cost_usd") or 0
            op = by_id[key]
            meta = {"prompt_sha256": a.prompt_sha256, "system_sha256": a.system_sha256, "round": round_,
                    **{k: (a.meta or {}).get(k) for k in ("effort", "cost_usd", "commit", "claude_version")}}
            if a.error:
                have[key] = {"name": key, "op": op["op"], "error": a.error, "made_by": meta}
                continue
            try:
                got = llmcalls.parse_json(a.text)
            except Exception as e:  # noqa: BLE001 - not JSON is a wrong shape like any other
                got, found = None, [f"not JSON: {e}"]
            else:
                found = write_problems(got, op, routes)
            if found:
                have[key] = {"name": key, "op": op["op"], "error": "; ".join(found), "made_by": meta}
                if shape_round == 1:
                    shape[key] = "\n".join(f"- {x}" for x in found)
                    again.append(op)
            else:
                have[key] = to_line(got, op, meta)
        todo = again
        if not todo:
            break
    for key in due:
        line = have.get(key)
        if line is None:
            continue
        if "error" in line:
            summary["failed"][key] = line["error"][:300]
        elif "skip" in line:
            summary["skipped"] += 1
        else:
            summary["written"] += 1
    summary["cost_usd"] = round(summary["cost_usd"], 4)
    return summary


def _route(op: str) -> re.Pattern:
    import case_writer  # noqa: PLC0415
    return case_writer.route_pattern(op)


# ── running the writes on the original app ───────────────────────────────────────────────────────────────────────
def masked(row: dict[str, Any]) -> dict[str, Any]:
    return {k: ("<hidden>" if SECRET.search(k) and v is not None else v) for k, v in row.items()}


def changes(before: dict[str, dict[str, dict[str, Any]]], after: dict[str, dict[str, dict[str, Any]]]
            ) -> dict[str, dict[str, list[Any]]]:
    """What a write did, table by table, from snapshots before and after it (runtime_tester.snapshot): the rows it
    added and deleted, whole, and for each row it changed, its key and each changed column's value before and after.
    A text holding the same JSON before and after is no change (runtime_tester.same_value). A secret column's values
    are hidden."""
    import runtime_tester as RT  # noqa: PLC0415
    out: dict[str, dict[str, list[Any]]] = {}
    for table in sorted(set(before) | set(after)):
        a, b = before.get(table, {}), after.get(table, {})
        added = [masked(b[k]) for k in sorted(set(b) - set(a))]
        deleted = [masked(a[k]) for k in sorted(set(a) - set(b))]
        changed = []
        for k in sorted(set(a) & set(b)):
            cols = {}
            for c in sorted(set(a[k]) | set(b[k])):
                x, y = a[k].get(c), b[k].get(c)
                if not RT.same_value(x, y):
                    cols[c] = ["<hidden>", "<hidden: changed>"] if SECRET.search(c) else [x, y]
            if cols:
                changed.append({"key": json.loads(k), "columns": cols})
        if added or deleted or changed:
            out[table] = {"added": added, "deleted": deleted, "changed": changed}
    return out


def _short(value: Any, limit: int = 2000) -> Any:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return value if len(text) <= limit else text[:limit] + f"… ({len(text)} characters)"


def warm_up(api: Any, warm: str | None) -> dict[str, Any] | None:
    """One light request before a write's "before" read, so that what the app writes on its first request after
    starting or after a reset (Firefly III's db_version in configuration) is not taken for the write's change. `warm`
    is app.json's api.warm, an operation "<METHOD> <path>" the adapter calls with no arguments; without it, the
    adapter's own warm() when it has one, else nothing. A warm-up that fails is kept with the write and stops nothing:
    the write's change then shows what the app did on its first request too, as before warm-ups existed."""
    if warm:
        try:
            api.call(warm, None)
            return {"op": warm, "outcome": "taken"}
        except Exception as e:  # noqa: BLE001 - recorded with the write; the write itself still runs
            return {"op": warm, "outcome": "error", "error": str(e)[:300]}
    if callable(getattr(api, "warm", None)):
        try:
            api.warm()
            return {"op": "adapter.warm()", "outcome": "taken"}
        except Exception as e:  # noqa: BLE001
            return {"op": "adapter.warm()", "outcome": "error", "error": str(e)[:300]}
    return None


def observe(writes: list[dict[str, Any]], api: Any, cluster: Any, template: str, base: str, *,
            now: dt.datetime | None = None, prefix: str = "apiw", warm: str | None = None) -> dict[str, dict[str, Any]]:
    """Each write once on the app: its own copy of `template` (made again before each write, as an isolated twin run
    makes the app's copy, and the adapter's reset() then lets the app forget what it cached), served and warmed up
    (warm_up) before every table of `base` is read, then read again after the write; the rows the app keeps outside
    PostgreSQL (runtime_tester.extra_rows: ListenBrainz v-2017-07-27's listens in InfluxDB and its now-playing in
    Redis) are read with them, and the write's record names their tables (`outside`), which sheet says are kept
    outside the app's database. The copy is dropped at the end and the adapter stopped."""
    import runtime_tester as RT  # noqa: PLC0415
    db = f"{prefix}_{uuid.uuid4().hex[:8]}"
    out: dict[str, dict[str, Any]] = {}
    tables = None
    serving = False
    try:
        for w in writes:
            cluster.drop(db)
            cluster.copy(template, db)
            if tables is None:
                tables = RT.base_tables(cluster, db, base)
            if not serving:
                api.start(db, now)
                serving = True
            elif callable(getattr(api, "reset", None)):
                api.reset()
            else:
                api.start(db, now)
            warmed = warm_up(api, warm)
            RT.settle(api)  # what the start and the warm-up set running is part of "before"
            outside = RT.extra_rows(api)
            before = {**RT.snapshot(cluster, db, base, tables), **outside}
            t0 = time.monotonic()
            calls, responses = RT.call_api(api, [(op, body) for op, body in w["api"]])
            RT.settle(api)  # and what the write set running is part of its changes
            outside_after = RT.extra_rows(api)
            after = {**RT.snapshot(cluster, db, base, tables), **outside_after}
            kept_outside = sorted(set(outside) | set(outside_after))
            out[w["name"]] = {"name": w["name"], "op": w["op"], "calls": calls,
                              "responses": [_short(r) for r in responses], "changes": changes(before, after),
                              "refused": any(c["outcome"] != "taken" for c in calls),
                              "seconds": round(time.monotonic() - t0, 2),
                              **({"warm": warmed} if warmed else {}),
                              **({"outside": kept_outside} if kept_outside else {})}
    finally:
        if serving:
            api.stop()
        cluster.drop(db)
    return out


def refusal(ran: dict[str, Any]) -> str:
    """For the writer: what the app answered to its last write."""
    lines = ["The app refused your earlier write. Its calls and what the app answered:"]
    for i, c in enumerate(ran["calls"]):
        lines.append(f"{i}. {c['operation']}: {c['outcome']}" + (f" ({c['error']})" if c.get("error") else ""))
    lines.append("Write it again so that the app takes every call.")
    return "\n".join(lines)


# ── the original app ─────────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Original:
    api: Any  # the adapter (runtime_tester.AppAPI)
    cluster: Any  # runtime_tester.Cluster: the original app's PostgreSQL server, as a superuser
    template: str  # the database each write starts from
    base: str  # the schema of the app's own tables


def load_adapter(cfg: Any) -> Any:
    """app.json's api.adapter, "<file>:<class>" with the file's path from app.json's folder ("../adapter.py:WgerAPI"
    for an app whose releases share one adapter), made with api.args (a list, none by default: wger's takes the
    release). app.json's folder and the file's go on sys.path for what it imports beside it (Firefly III's adapter
    imports pg_env, wger's wger_env)."""
    api = cfg.api or {}
    spec = api.get("adapter")
    if not spec or ":" not in spec:
        raise SystemExit(f"{cfg.home / 'app.json'}: api.adapter names no \"<file>:<class>\" (api_writes.py)")
    file, cls = spec.split(":", 1)
    path = (cfg.home / file).resolve()
    for folder in (str(path.parent), str(cfg.home)):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    name = f"{cfg.name}_adapter"
    module_spec = importlib.util.spec_from_file_location(name, path)
    if module_spec is None or module_spec.loader is None:
        raise SystemExit(f"{path}: not a Python file")
    module = importlib.util.module_from_spec(module_spec)
    sys.modules[name] = module
    module_spec.loader.exec_module(module)
    return getattr(module, cls)(*(api.get("args") or []))


@contextlib.contextmanager
def original_app(cfg: Any) -> Iterator[Original]:
    """The original app as app.json's deploy names it (deploy.py): brought up when its server does not answer, its
    template made when missing, and taken down at the end when it was down before, also when bringing it up failed
    half way (a start that left the containers up but the app not answering, Firefly III 2026-11-27). The run holds
    the app's lock (applock) throughout: no twin run or deploy uses or stops the app meanwhile."""
    import applock  # noqa: PLC0415
    import deploy  # noqa: PLC0415
    import runtime_tester as RT  # noqa: PLC0415
    app = deploy.App(cfg.home / "app.json")
    if not app.d.get("env") or not app.d.get("template"):
        raise SystemExit(f"{cfg.home / 'app.json'}: deploy names no original app (env, template): only a port has one")
    with applock.holding(applock.key_for_port(app.db_port), purpose=f"step 1 writes, {cfg.name} {cfg.version}"):
        was_up = app.cluster_answers()
        try:
            app.env_up()
            yield Original(api=load_adapter(cfg), cluster=RT.Cluster(app.admin()), template=app.d["template"],
                           base=app.d.get("base") or "public")
        finally:
            if not was_up:
                print("taking the original app down: it was down before this run", flush=True)
                app.env("down")
            else:
                print("the original app was up before this run: left up", flush=True)


def start_state(orig: Original, schema: S.StateSchema, prefix: str = "apiw") -> dict[str, Any]:
    """What the writer sees: each table of the state spec that the template holds rows in, at most START_ROWS rows,
    secrets hidden; read from a copy, since CREATE DATABASE refuses a template another session is connected to."""
    import runtime_tester as RT  # noqa: PLC0415
    db = f"{prefix}_start_{uuid.uuid4().hex[:8]}"
    orig.cluster.copy(orig.template, db)
    try:
        held = {name for name, _ in RT.base_tables(orig.cluster, db, orig.base)}
        out: dict[str, Any] = {}
        with orig.cluster.connect(db) as c:
            for t in schema.tables:
                if t.name not in held:
                    continue
                cur = c.execute(f"SELECT * FROM {pg.base_rel(orig.base, t.name)} LIMIT {START_ROWS}")
                cols = [d.name for d in cur.description]
                rows = [masked({k: RT.norm(v) for k, v in zip(cols, r, strict=True)}) for r in cur.fetchall()]
                if rows:
                    out[t.name] = rows
        return out
    finally:
        orig.cluster.drop(db)


# ── what the sessions get ────────────────────────────────────────────────────────────────────────────────────────
def _value(v: Any) -> str:
    text = json.dumps(v, ensure_ascii=False, default=str)
    return text if len(text) <= SHOWN else text[:SHOWN] + f"… ({len(text)} characters)"


def _row(row: dict[str, Any]) -> str:
    return "{" + ", ".join(f"{k}: {_value(v)}" for k, v in row.items()) + "}"


def where(schema: S.StateSchema, table: str) -> str:
    if schema.table(table) is not None:
        return f"the state spec's {schema.table(table).qualified}"
    if port.named_out_of_scope(schema, table):
        return "named in Out of scope"
    return "neither described in the state spec nor named in Out of scope"


def sheet(schema: S.StateSchema, ran: list[dict[str, Any]], title: str, release: str) -> str:
    """WRITES.md for one session: each write's calls with their outcomes, and every row it changed."""
    lines = [f"# What {title}'s API writes changed ({len(ran)} writes)", "",
             f"Each write ran once on {title} itself (release {release}), as the API's user, each from the same start "
             "database, and every table of the app's database was read before and after it. A table is named as the "
             "app's database names it; where the state spec describes it, its name there is given. Values are as the "
             f"database holds them (a long one cut at {SHOWN} characters); a column that holds a secret shows as "
             "hidden."]
    for r in ran:
        lines += ["", f"## {r['name']} — {r['op']}", "", "The calls:"]
        for i, c in enumerate(r["calls"]):
            body = "" if c.get("arguments") is None else " " + _value(c["arguments"])
            lines.append(f"{i}. {c['operation']}{body} — {c['outcome']}"
                         + (f": {c['error']}" if c.get("error") else ""))
        if not r["changes"]:
            lines += ["", "It changed no row."]
            continue
        lines += ["", "What it changed:"]
        for table, ch in r["changes"].items():
            kept = ("; the app keeps these rows outside its database, and they are given in the columns of that table"
                    if table in r.get("outside", ()) else "")
            lines.append(f"- {table} ({where(schema, table)}{kept}):")
            lines += [f"  - added {_row(row)}" for row in ch["added"]]
            lines += [f"  - deleted {_row(row)}" for row in ch["deleted"]]
            lines += [f"  - changed the row {_value(c['key'])}: "
                      + "; ".join(f"{col} {_value(x)} → {_value(y)}" for col, (x, y) in c["columns"].items())
                      for c in ch["changed"]]
    return "\n".join(lines) + "\n"


def check_prompt(cfg: Any, n: int, answered: bool) -> str:
    answers = (" The developer's answers to earlier questions are in ./ANSWERS.md. Where saying what the app does \
would undo one of them, leave the state spec as the answer has it and add a question to the questions file that \
quotes the answer and the change, so that the developer decides it again." if answered else "")
    return f"""./out/state_schema/{cfg.version}.md is a state spec for {cfg.title} (release {cfg.release}, its \
code in ./app), written from the code by earlier sessions that followed ./GUIDE.md, with its open questions in \
./out/state_schema/{cfg.version}.questions.md. Its format passes the checks, and it agrees with the database the \
release's migrations make. A sentence was checked against the code it cites, which cannot show what the sentences \
leave out; so each of the app's API writes was run once on the app itself, each from the same start database, and \
every row it changed was read back. ./WRITES.md holds {n} of them, each with the API calls it made and the rows it \
added, deleted and changed, table by table.{answers}

For each write, check that the state spec explains every change it made. A change is explained when the state spec \
says that the app makes it: the access sentence that lets the user make the write, with the columns the user gives; \
a trigger for what the app does with it (a row it adds, changes or deletes, a value it fills, a time it stamps); a \
column's text for a value the app fills or for how it stores what the user gives; or Out of scope, for a table it \
names there with the reason. Where a change is not explained, read the app's code that makes it and add or fix the \
sentences that say it, each with its basis in the guide's form. A change the app makes for its own bookkeeping (a \
time it stamps, a row it logs) is the app's too: say it, or name its table in Out of scope with the reason. \
{port.UNSETTLED} Change nothing the writes do not ask for. {port.AGREE}

Then write ./out/{VERDICT_FILE}, one entry for each write in WRITES.md, by its id: \
{{"<id>": {{"verdict": "explained" | "changed" | "question", "sentences": ["<id of each sentence you added or \
changed for it>"], "note": "<one line: what was missing, or what explains the changes>"}}, …}}, with "explained" when \
the state spec already explained every change, "changed" when you added or fixed sentences for it, and "question" \
when the code does not settle it and you added a question. Edit the files in place as you go. When you are done, \
answer with one paragraph: how many writes the state spec explained already, and for the others what you added or \
fixed."""


def read_verdicts(path: Path, names: list[str]) -> dict[str, dict[str, Any]]:
    """The session's verdict for each write of its batch; a write it gave none for, or an entry that is not one, is
    missing."""
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        got = {}
    out = {}
    for name in names:
        v = got.get(name) if isinstance(got, dict) else None
        if isinstance(v, dict) and v.get("verdict") in VERDICTS:
            out[name] = {"verdict": v["verdict"], "note": str(v.get("note") or ""),
                         "sentences": [str(s) for s in (v.get("sentences") or []) if str(s).strip()]}
        else:
            out[name] = {"verdict": "missing", "sentences": [],
                         "note": "the session gave no verdict" if v is None else f"not a verdict: {_value(v)}"}
    return out


def sessions(cfg: Any, schema: S.StateSchema, ran: list[dict[str, Any]], batch: int) -> dict[str, dict[str, Any]]:
    """The sessions that check the writes against the state spec, `batch` writes each, in turn on WORK/out."""
    sheet_file, answers, verdicts_file = cfg.work / "WRITES.md", cfg.work / "ANSWERS.md", cfg.out / VERDICT_FILE
    answered = cfg.file(".answers.md").exists()
    if answered:
        answers.write_bytes(cfg.file(".answers.md").read_bytes())
    out: dict[str, dict[str, Any]] = {}
    try:
        for k in range(0, len(ran), max(1, batch)):
            part = ran[k:k + batch]
            names = [r["name"] for r in part]
            sheet_file.write_text(sheet(schema, part, cfg.title, cfg.release), encoding="utf-8")
            verdicts_file.unlink(missing_ok=True)
            text = check_prompt(cfg, len(part), answered)
            done = port.session(cfg, text, timeout=port.TIMEOUT_S)
            n = k // max(1, batch) + 1
            port.log(cfg, f"writes-{n}", text, done)
            port.report(done)
            sid = done["out"].get("session_id")
            for name, v in read_verdicts(verdicts_file, names).items():
                out[name] = {**v, "batch": n, "session": sid}
    finally:
        for path in (sheet_file, answers, verdicts_file):
            path.unlink(missing_ok=True)
    return out


# ── the command ──────────────────────────────────────────────────────────────────────────────────────────────────
def operations(cfg: Any) -> list[dict[str, Any]]:
    path = runs.step_dir(cfg.name, cfg.version, "step4") / "latest" / f"{cfg.version}.operations.json"
    if not path.exists():
        raise SystemExit(f"no operations file ({path}): the app's folder makes it (apps/fireflyiii/api_operations.py)")
    return json.loads(path.read_text(encoding="utf-8"))


def _load_lines(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    return {(d := json.loads(line))["name"]: d for line in path.read_text(encoding="utf-8").splitlines() if line}


def _save_lines(path: Path, lines: dict[str, dict[str, Any]], order: list[str]) -> None:
    rest = [n for n in lines if n not in order]
    path.write_text("".join(json.dumps(lines[n], ensure_ascii=False, default=str) + "\n"
                            for n in [*order, *rest] if n in lines), encoding="utf-8")


def check(cfg: Any, *, only: set[str] | None = None, force: bool = False, batch: int = BATCH, rounds: int = 2,
          workers: int = 6, call: llmcalls.Call = llmcalls.claude,
          original: Callable[[Any], Any] = original_app) -> dict[str, Any]:
    """The writes command, in an open run of step 1 (cfg.run). `original` makes the original app (original_app, or a
    test's stand-in)."""
    if cfg.run is None or cfg.run.step != "step1":
        raise SystemExit("the writes command runs in a run of step 1 (port.py opens one)")
    port.to_work(cfg)
    found, differ, listing = port.checks(cfg)
    if found or differ != 0:
        raise SystemExit("the state spec must pass fix's checks before its writes are checked (port.py APP_JSON "
                         f"fix):\n{listing[:3000]}")
    schema = S.load(cfg.out_file(".md"))
    ops = operations(cfg)
    chosen = [o for o in ops if only is None or o["id"] in only]
    order = [o["id"] for o in ops]
    have = _load_lines(cfg.file(".writes.jsonl"))
    summary: dict[str, Any] = {"operations": len(chosen)}
    now = dt.datetime.now(dt.timezone.utc)
    with original(cfg) as orig:
        start = start_state(orig, schema, prefix=f"{cfg.name}_apiw")
        due = {o["id"] for o in chosen if force or o["id"] not in have or "error" in have[o["id"]]}
        summary["write"] = make_writes(cfg, ops, start, have, due=due, call=call, workers=workers)
        _save_lines(cfg.file(".writes.jsonl"), have, order)
        runnable = [have[o["id"]] for o in chosen if "api" in have.get(o["id"], {})]
        warm = (cfg.api or {}).get("warm")
        ran = observe(runnable, orig.api, orig.cluster, orig.template, orig.base, now=now, prefix=f"{cfg.name}_apiw",
                      warm=warm)
        refused = [n for n, r in ran.items() if r["refused"]]
        if refused:  # once more, with what the app answered
            print(f"{len(refused)} writes refused by the app: written again with its answer", flush=True)
            summary["rewrite"] = make_writes(cfg, ops, start, have, due=set(refused),
                                             feedback={n: refusal(ran[n]) for n in refused}, call=call,
                                             workers=workers, round_=2)
            _save_lines(cfg.file(".writes.jsonl"), have, order)
            again = [have[n] for n in refused if "api" in have.get(n, {})]
            ran.update(observe(again, orig.api, orig.cluster, orig.template, orig.base, now=now,
                               prefix=f"{cfg.name}_apiw", warm=warm))
    record = _load_lines(cfg.file(".writes_run.jsonl"))
    record.update({n: {**r, "ran_at": now.isoformat(timespec="seconds")} for n, r in ran.items()})
    _save_lines(cfg.file(".writes_run.jsonl"), record, order)
    taken = [ran[n] for n in order if n in ran and not ran[n]["refused"]]
    verdicts = sessions(cfg, schema, taken, batch) if taken else {}
    for n in order:
        if n in ran and ran[n]["refused"]:
            verdicts[n] = {"verdict": "refused", "sentences": [], "session": None,
                           "note": "; ".join(c.get("error") or c["outcome"] for c in ran[n]["calls"]
                                             if c["outcome"] != "taken")[:600]}
    kept = _load_lines(cfg.file(".writes_verdicts.jsonl"))
    kept.update({n: {"name": n, "op": ran[n]["op"], **v,
                     "when": dt.datetime.now().astimezone().isoformat(timespec="seconds")} for n, v in verdicts.items()})
    _save_lines(cfg.file(".writes_verdicts.jsonl"), kept, order)
    counts: dict[str, int] = {}
    for v in verdicts.values():
        counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
    summary.update(ran=len(ran), refused=len([n for n in ran if ran[n]["refused"]]), verdicts=counts,
                   sentences=sorted({s for v in verdicts.values() for s in v.get("sentences") or []}))
    print(json.dumps(summary, indent=1, ensure_ascii=False), flush=True)
    port.fix(cfg, rounds)
    return summary
