"""Hypothesis 3's step 10 (../README.md §user story 와 요청, 초기 상태; research-radar plan SP.8.20 단계 10): for one
build, the short code that puts the tidied records (events.final) into its tables, written by a `claude -p` call that
did not build the app, run for each person, and checked against the records by another call.

    python3 insert.py <build folder> --users train|test [--workers 4]

The build folder is the one its app.py is in (FRAME: appframe.LayerApp for the ExoApp way, apiapp.ApiApp for the API
way). The code goes through the build's own interface, the one its agent gets: apis.sql over the layer, or the
build's functions; so what goes in passes the build's rule checks (its layer's triggers, or its functions' code).
Each event runs at its moment ("at", the person's local time): the clock is set there first, so what the app fills in
(keys, the times it stamps) is what it would have filled then. The code is

    def put(apis, event, keys): ...

called once per event of a person in line order ("none" events left out), with `keys` kept across the person's events
for the key the app gave each thing, since an event's "id" and "of" name things across events. An event the build has
no place for is skipped by raising NoPlace(why); any other exception is a failed event.

Steps, all resumed from what <build>/insert/ holds:
  1. write: one call at EFFORT gets the build's interface, the event kinds (events.py, the tidying's) and examples of
     every kind from the people being put in, and writes the code (tries.jsonl, code.py).
  2. run: each person's events go into a fresh database of the build, exported to its user database (FRAME.userdb).
  3. check: for each person, a call at CHECK_EFFORT that wrote neither the app nor the code gets what the build holds
     and the things the records left (events.apply over the person's events): every thing a line the requests rely
     on wrote, with what it belongs to, and SAMPLE more drawn at random; it says per thing whether the build holds it
     (ok, missing or wrong; a thing skipped as having no place is ok when the build's tables indeed have none).
  4. fix: failed events and things not ok go back to the writing call with its code, which writes it again; then 2
     and 3 run again, at most FIXES times. What is left stays in the last check, which the results report.
"""
from __future__ import annotations

import argparse
import ast
import json
import random
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent  # experiments/new_app/scripts
EVAL = HERE.parents[2] / "shared" / "eval"
sys.path[:0] = [p for p in (str(HERE), str(EVAL)) if p not in sys.path]
import events  # noqa: E402
from common import append_jsonl, read_jsonl, run_parallel  # noqa: E402  (shared/requests/scripts, events.py's path)

llm = events.llm
EFFORT = "medium"  # ../README.md §`claude -p` 호출: 판마다 기록을 넣는 코드
CHECK_EFFORT = "medium"  # the same table: 판마다 넣은 기록의 대조
FIXES = 2
SAMPLE = events.SAMPLE
SEED = events.SEED
ALLOWED = ("json", "re", "datetime")
EXAMPLES = 3  # events of each kind shown to the writing call


class NoPlace(Exception):
    """The build has no place for what this event keeps."""


SYSTEM = "You write a short Python function that puts a person's records into an app. Answer with one code block."
WRITE = """A caregiver used a new app for four weeks to keep track of a young child's meals. Their records of what they did in the app have been turned into events, one or more per record line, in the order they happened. Write the code that puts those events into the app below, so that it holds them as if the caregiver had entered them over the four weeks.

The app's interface, which is all the code may use:
{interface}

The events. Each is {{"line": <record line>, "do": "set" or "remove", "kind": <kind>, "id": <id>, "of": <id of the thing it belongs to, or null>, "values": {{...}}, "rest": "<what the line says that the values do not hold, or empty>", "at": "YYYY-MM-DD HH:MM", the moment, in the person's local time}}. "set" creates the thing named by id the first time, and later changes only the values it gives; "remove" deletes it and the things that belong to it. An id never changes. The kinds, their ids and their values:
{kinds}

Examples of the events, from the people whose records go in:
{examples}

Write:

def put(apis, event, keys):
    ...

It is called once for each event of one person, in order. Before each call the app's clock is set to the event's moment, so what the app fills in by itself (its keys, the times it stamps) it fills for that moment.
- Use only {how}. Do nothing the app's interface does not offer, and keep every value in the place the app keeps that kind of value.
- keys is a dict that stays from one event of the person to the next: keep in it the key the app gives each thing you create, by the event's id, and look up there the key of the thing an event's "of" names, or one an earlier event created.
- Put every value an event gives where the app keeps it, in the form the interface asks for (dates and times as it describes them). Put "rest" only where the app keeps free text about that thing.
- Where the app keeps a value as a link to a row of another table (such as a meal's setting as one of the person's places), find that row, or create it the way the app creates one, and link it; do not keep such a value only as text in a note.
- When the app has no place for what an event keeps, raise NoPlace("<what the app lacks>"), which is given to you; do not put it somewhere it does not belong. Raise NoPlace for that event only, and go on with the rest of it when the app holds part of it.
- Import only {allowed}.

Answer with the whole code in one ```python block."""
AGAIN = """

Your code was:
```python
{code}
```

Running it and checking what went in found these problems:
{problems}

Write the whole code again, in one ```python block."""
CHECK_SYSTEM = "You check what an app holds against the records that were put into it. Answer with JSON only."
CHECK = """A caregiver's four-week record of a child-feeding app was turned into events, and code put the events into the app below through its interface. Below are what the app holds for this person now, and things the events left: each with its kind, the thing it belongs to, its values as the events last left them, when it was first and last written, and, when the code skipped some of it, the reason it gave (that the app has no place for it).

The app's interface:
{interface}

What the app holds now:
{state}

Things:
{things}

For each thing, say whether the app holds it now: "ok" when it holds the thing with those values (in whatever form and place its tables keep them, counting what the code skipped only when the app indeed has no place for it), "missing" when the app could hold it and does not, "wrong" when it holds it with a wrong value, in the wrong place or attached to the wrong thing. Times the app stamped by itself are right when they are the moments the thing was written.

Answer with JSON only: {{"things": [{{"id": "<the thing's id>", "verdict": "ok" or "missing" or "wrong", "why": "<one sentence; empty when ok>"}}, ...]}}"""


# ── the build ──────────────────────────────────────────────────────────────────────────────────────────────────────
def frame_of(build: Path) -> Any:
    import runner  # noqa: PLC0415  (the shared runner's loader: the build's app.py and its folder on sys.path)
    return runner.load_app(build).FRAME


def interface_text(frame: Any) -> tuple[str, str]:
    """What the writing call reads of the build's interface, and how the code reaches it."""
    if hasattr(frame, "docs_text"):  # appframe.LayerApp
        head = (f"apis.sql.query(sql, params=None) runs one SQL statement on the app's tables, each written "
                f"{frame.name}.<table>: SELECT reads and returns the rows, INSERT, UPDATE and DELETE change and return "
                "{'rows_changed': <n>, 'results': [<the keys of the rows changed>]}. A write the app does not take "
                "raises an exception that says why. The tables:\n\n")
        return head + frame.docs_text(), "apis.sql.query"
    import devcheck  # noqa: PLC0415
    tools, _, _ = devcheck.run_api(frame.build)
    parts = [f"apis.{frame.name}.<function>(<named arguments>) calls one of the app's functions; a call the app does "
             f"not take raises an exception that says why. The app: {frame.description}"]
    for name, call in tools.items():
        spec = call.__tool__
        parts.append(f"{name}: {spec['description']}\n  input: {json.dumps(spec['input_schema'], ensure_ascii=False)}")
    return "\n\n".join(parts), f"the functions apis.{frame.name}.<function>(...)"


def kinds_text() -> str:
    """The kinds, their ids and their values, as the tidying call was told them (events.TIDY)."""
    text = events.TIDY.split("- The kinds, their ids and their values:\n", 1)[1].split("\n- Use the ids below", 1)[0]
    return text.replace("{{", "{").replace("}}", "}")


def examples_text(pids: list[str]) -> str:
    shown: dict[tuple[str, str], list[dict]] = {}
    for pid in pids:
        for e in events.final(pid):
            if e["do"] != "none":
                shown.setdefault((e["kind"], e["do"]), [])
                if len(shown[(e["kind"], e["do"])]) < EXAMPLES:
                    shown[(e["kind"], e["do"])].append(e)
    return "\n".join(json.dumps(e, ensure_ascii=False) for k in sorted(shown) for e in shown[k])


def import_problems(code: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"the code does not parse: {e}"]
    found = []
    for node in ast.walk(tree):
        names = ([a.name for a in node.names] if isinstance(node, ast.Import) else
                 [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
        found += [f"line {node.lineno} imports {n}; only {', '.join(ALLOWED)} may be imported"
                  for n in names if n.split(".")[0] not in ALLOWED]
    if not any(isinstance(n, ast.FunctionDef) and n.name == "put" for n in tree.body):
        found.append("the code defines no top-level put(apis, event, keys)")
    return found


def code_of(text: str) -> str:
    found = re.findall(r"```python\n(.*?)```", text, re.S)
    return found[-1].strip() + "\n" if found else ""


# ── 1. write ───────────────────────────────────────────────────────────────────────────────────────────────────────
def write(frame: Any, pids: list[str], before: dict | None = None, problems: list[str] | None = None) -> dict:
    interface, how = interface_text(frame)
    prompt = WRITE.format(interface=interface, kinds=kinds_text(), examples=examples_text(pids), how=how,
                          allowed=", ".join(ALLOWED))
    if before is not None:
        prompt += AGAIN.format(code=before["code"], problems="\n".join(f"- {p}" for p in problems or []))
    for _ in range(3):  # an answer with no valid code is asked once more, then twice
        text, meta = llm.claude(prompt, SYSTEM, effort=EFFORT)
        code = code_of(text)
        bad = import_problems(code) if code else ["the answer has no ```python block"]
        if not bad:
            return {"code": code, "meta": meta}
        prompt += AGAIN.format(code=code or text[:2000], problems="\n".join(f"- {p}" for p in bad))
    raise RuntimeError(f"no valid code after three answers: {bad}")


# ── 2. run ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def put_person(frame: Any, code: str, pid: str, work: Path, given: list[dict] | None = None,
               out: Path | None = None) -> dict:
    """pid's events (or the given ones, such as the prompt's demo person's) through the code into a fresh database of
    the build, exported to the build's user database (or to out)."""
    namespace: dict[str, Any] = {"NoPlace": NoPlace, "__name__": "insert_code"}
    exec(compile(code, f"<insert code for {pid}>", "exec"), namespace)
    put = namespace["put"]
    todo = [e for e in (events.final(pid) if given is None else given) if e["do"] != "none"]
    moments = [datetime.fromisoformat(e["at"]) for e in todo]
    fresh = work / "fresh.db"
    frame.fresh_db(fresh, pid)
    iface = frame.interface(fresh, work / "w", moments[0])
    keys: dict[str, Any] = {}
    failed, skipped = [], []
    try:
        for e, at in zip(todo, moments):
            iface.moment(at)
            try:
                put(iface.apis, json.loads(json.dumps(e)), keys)
            except NoPlace as x:
                skipped.append({"line": e["line"], "id": e["id"], "why": str(x)})
            except Exception as x:  # noqa: BLE001 - what the code or the app raised, kept to fix the code
                failed.append({"line": e["line"], "id": e["id"], "error": f"{type(x).__name__}: {str(x)[:300]}"})
    finally:
        iface.close()
    target = out or frame.user_db(pid)
    target.parent.mkdir(parents=True, exist_ok=True)
    rows = frame.export(iface.tables, target, frame.utc_text(moments[-1]))
    return {"pid": pid, "events": len(todo), "failed": failed, "skipped": skipped, "rows": rows}


# ── 3. check ───────────────────────────────────────────────────────────────────────────────────────────────────────
def state_text(frame: Any, db: Path) -> str:
    """Every row the person sees in the build, with the values they set and the links."""
    rows = frame.rows(db)
    names = frame._names(rows)
    out = []
    for table in frame.visible_tables():
        out.append(f"{table} ({len(rows[table])} rows):")
        out += [f"  {key}: " + "; ".join(f"{c} {v}" for c, v in frame._view(table, row, names).items())
                for key, row in sorted(rows[table].items(), key=lambda kv: str(kv[0]))]
    return "\n".join(out)


def things(pid: str, skipped: list[dict]) -> tuple[list[dict], set[str]]:
    """The things pid's events leave (events.apply), each with its first and last moment, the lines that wrote it and
    what the code skipped of it; and the ids to check: every thing a line the requests rely on wrote, with what it
    belongs to, and SAMPLE more drawn at random."""
    final = [e for e in events.final(pid) if e["do"] != "none"]
    registry: dict[str, dict] = {}
    events.apply(registry, final)
    written: dict[str, list[dict]] = {}
    for e in final:
        written.setdefault(e["id"], []).append(e)
    request_set = read_jsonl(events.app_dir() / "requests" / "request_set.jsonl")
    relied = events.relied_lines(pid, request_set)
    chosen = {e["id"] for e in final if e["line"] in relied and e["id"] in registry}
    for thing in list(chosen):
        of = registry[thing]["of"]
        while of and of in registry and of not in chosen:
            chosen.add(of)
            of = registry[of]["of"]
    rest = sorted(set(registry) - chosen)
    chosen |= set(random.Random(f"{SEED}-{pid}-insert").sample(rest, min(SAMPLE, len(rest))))
    why = {}
    for s in skipped:
        why.setdefault(s["id"], []).append(f"line {s['line']}: {s['why']}")
    out = [{"id": k, "kind": v["kind"], "of": v["of"], "values": v["values"],
            "first": written[k][0]["at"], "last": written[k][-1]["at"],
            "lines": sorted({e["line"] for e in written[k]}), **({"skipped": why[k]} if k in why else {})}
           for k, v in registry.items() if k in chosen]
    return out, chosen


def check_person(frame: Any, interface: str, pid: str, run: dict) -> dict:
    found, _ = things(pid, run["skipped"])
    text, meta = llm.claude(CHECK.format(interface=interface, state=state_text(frame, frame.user_db(pid)),
                                         things="\n".join(json.dumps(t, ensure_ascii=False) for t in found)),
                            CHECK_SYSTEM, effort=CHECK_EFFORT)
    verdicts = {v.get("id"): v for v in llm.parse_json(text).get("things", [])}
    missing = [t["id"] for t in found if t["id"] not in verdicts]
    if missing:
        raise RuntimeError(f"{pid}: no verdict for {missing[:5]}")
    return {"pid": pid, "things": [{"id": t["id"], "kind": t["kind"], "verdict": verdicts[t["id"]].get("verdict"),
                                    "why": verdicts[t["id"]].get("why", "")} for t in found], "meta": meta}


# ── the steps ──────────────────────────────────────────────────────────────────────────────────────────────────────
def problems_of(runs: list[dict], checks: list[dict]) -> list[str]:
    """What the code gets back: first each person the code wrote nothing for (no row in any table after all the
    events, which the checker's lines only show one missing thing at a time), then failed events, then the checks."""
    out = []
    for r in runs:
        if r.get("rows") and not any(r["rows"].values()):
            counts = ", ".join(f"{t} {n}" for t, n in r["rows"].items())
            out.append(f"{r['pid']}: after its {r['events']} events the app holds no row in any table ({counts}): "
                       f"the code wrote nothing for this person ({len(r['skipped'])} events skipped with a reason, "
                       f"{len(r['failed'])} failed)")
    for r in runs:
        out += [f"{r['pid']} line {f['line']} ({f['id']}): {f['error']}" for f in r["failed"]]
    for c in checks:
        out += [f"{c['pid']} {t['id']} ({t['kind']}) is {t['verdict']}: {t['why']}" for t in c["things"]
                if t["verdict"] != "ok"]
    return out


def save(folder: Path, tries: list[dict]) -> None:
    (folder / "tries.jsonl").write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in tries))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("build", type=Path)
    ap.add_argument("--users", choices=("train", "test"), required=True)
    ap.add_argument("--only", nargs="+", help="only these people (a trial; the folder is then not the build's)")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    build = a.build.resolve()
    frame = frame_of(build)
    pids = json.loads((events.app_dir() / "splits.json").read_text())["users"][a.users]
    pids = [p for p in pids if not a.only or p in a.only]
    folder = build / "insert"
    folder.mkdir(exist_ok=True)
    tries = read_jsonl(folder / "tries.jsonl")  # each code, and per set of people what running and checking it found
    interface, _ = interface_text(frame)
    found = f"problems_{a.users}"
    while True:
        last = tries[-1] if tries else None
        if last is None or found in last:
            if last is not None and not last[found]:
                print(f"code {len(tries)} puts the {a.users} people in with no problem left", flush=True)
                break
            fixes = sum(t.get("fixes") == a.users for t in tries)
            if last is not None and fixes >= FIXES:
                print(f"{len(last[found])} problems left after {FIXES} fixes for the {a.users} people", flush=True)
                break
            new = write(frame, pids, last, last[found] if last else None)
            tries.append({"try": len(tries) + 1, **({"fixes": a.users} if last else {}), **new})
            save(folder, tries)
            (folder / "code.py").write_text(new["code"])
            continue
        with tempfile.TemporaryDirectory(prefix="insert_") as tmp:
            runs = []
            for pid in pids:
                (Path(tmp) / pid).mkdir()
                runs.append(put_person(frame, last["code"], pid, Path(tmp) / pid))
        for r in runs:
            append_jsonl(folder / f"run_{a.users}.jsonl", {"try": last["try"], **r})
            print(f"{r['pid']}: {r['events']} events, {len(r['failed'])} failed, {len(r['skipped'])} skipped", flush=True)
        by_pid = {r["pid"]: r for r in runs}
        checks = []
        for pid, res in run_parallel(lambda p: check_person(frame, interface, p, by_pid[p]), pids, a.workers):
            if isinstance(res, Exception):
                raise res
            append_jsonl(folder / f"check_{a.users}.jsonl", {"try": last["try"], **res})
            checks.append(res)
            bad = [t for t in res["things"] if t["verdict"] != "ok"]
            print(f"{pid}: {len(res['things'])} things checked, {len(bad)} not ok", flush=True)
        last[found] = problems_of(runs, checks)
        save(folder, tries)
        print(f"code {last['try']}: {len(last[found])} problems for the {a.users} people", flush=True)


if __name__ == "__main__":
    main()
