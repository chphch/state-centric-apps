"""The requesting agent's prompt on a version (../README.md §agent 실행: hypothesis 1's ExoApp agent's prompt, with only
the table descriptions and the example the version's). Hypothesis 1's Tasks.org prompt
(../../conversion/tasksorg/make_prompts.py, exoapp) is the text; hypothesis 3's method (../h3/scripts/
prompts.py) writes its example on the version: steps 1 and 2 are Tasks.org's with the version's names (first_steps),
and one call at EFFORT (프롬프트 예시 쓰기, medium) writes step 3 and picks the table step 2 reads, tried on the demo
data until the answer is the demo's (TRIES calls). The outputs are taken live.

    python3 -I insert.py <version> --facts ../apps/<app>/demo/table.json --pid demo --out <version>/prompts/demo
    python3 -I prompts.py write <version>      # <version>/prompts/exoapp.txt and demo_steps.json
    python3 -I prompts.py check <version>      # exits 1 when the prompt is not what the version gives now

The demo data is ../apps/<app>/demo/table.json, a facts table written by hand for hypothesis 1's demo person, task
and moment (Alex White, "How many task lists do I have?", 2023-05-18 12:00) with what the first release already
does (three lists, a few plain tasks): a small dataset apart from the initial state, whose task is like no story (no
story counts lists). It goes into the version the way the initial state does, through insert.py (its own code-writing
call and check), into <version>/prompts/demo/userdb/demo.db. Hypothesis 1's demo database cannot be used: it is the
Tasks.org 15.13 app's.

What changes in hypothesis 1's text, and why (edits()): the example's steps and outputs; its last step hands in
`answer` (hypothesis 3's); the app-specific line that 0 means unset goes, for a version's tables show an unset time as
none (hypothesis 3 drops it too); and where the version has no tasks table, or its items' key or title column differ,
the example names in the instructions take the version's (hypothesis 3's edits for the same lines). Only Tasks.org
has its words here: another app needs its own edits, as hypothesis 3 wrote NurtureBites'.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's folder out
import version_dir  # noqa: E402  (sets the import path)
from version_dir import SE, app_info, app_of, load  # noqa: E402

import insert as h3_insert  # noqa: E402  (../h3/scripts/insert.py)
import prompts as h3  # noqa: E402  (../h3/scripts/prompts.py)

llm = h3.llm
EFFORT = "medium"  # ../README.md §모델 호출: 프롬프트 예시 쓰기
TRIES = h3.TRIES
ARM = "exoapp"
DEMO_PID = "demo"


def demo_table(app: str) -> dict[str, Any]:
    return json.loads((SE / "apps" / app / "demo" / "table.json").read_text(encoding="utf-8"))


def demo_db(folder: Path) -> Path:
    db = folder / "prompts" / "demo" / "userdb" / f"{DEMO_PID}.db"
    if not db.exists():
        raise SystemExit(f"no {db}: put the demo person in first (insert.py {folder} --facts "
                         f"../apps/<app>/demo/table.json --pid {DEMO_PID} --out {folder}/prompts/demo)")
    return db


def setup(folder: Path) -> tuple[Any, Any, dict[str, Any]]:
    """The version's frame, hypothesis 1's prompt module and the demo table, with hypothesis 3's module pointed at
    them (its title, moment and task)."""
    frame, _ = load(folder)
    app = app_of(folder)
    if app != "tasksorg":
        raise SystemExit(f"the prompt's words are Tasks.org's; {app} needs its own edits (the module's doc)")
    base = h3.tasksorg_prompts()
    demo = demo_table(app)
    moment = f"{demo['today']} {demo['time']}"
    if moment != base.DEMO_NOW.strftime("%Y-%m-%d %H:%M") or demo["task"] != base.DEMO_TASK:
        raise SystemExit("the demo table's moment or task is not hypothesis 1's (make_prompts.DEMO_NOW, DEMO_TASK)")
    h3.TITLE, h3.DEMO_NOW, h3.DEMO_TASK = app_info(app)["title"], base.DEMO_NOW, base.DEMO_TASK
    return frame, base, demo


def write_steps(frame: Any, db: Path, demo: dict[str, Any]) -> dict:
    """Steps 2 and 3 from one call, tried on the demo data until they give the demo answer (hypothesis 3's
    write_steps, with this app's words in what the call is told back)."""
    parts = h3.interface_parts(frame)
    prompt = h3.STEP_PROMPT.format(task=demo["task"], interface=h3_insert.interface_text(frame)[0], **parts)
    tries: list[dict] = []
    for _ in range(TRIES):
        text, meta = llm.claude(prompt, h3.STEP_SYSTEM, effort=EFFORT)
        tries.append({"answer": text, "meta": meta})
        try:
            got = llm.parse_json(text)
            read, said, code = str(got["read"]).split(".")[-1], str(got["said"]), str(got["code"])
        except (ValueError, KeyError, TypeError) as e:
            prompt += h3.AGAIN.format(answer=text[:2000], problem=f"It is not the JSON asked for ({e}).")
            continue
        if read not in h3.readable(frame):
            prompt += h3.AGAIN.format(answer=text[:2000], problem=f"The app has no {parts['thing']} {read!r}.")
            continue
        if "apis." not in code:
            prompt += h3.AGAIN.format(answer=text[:2000], problem="Step 3 does not use the app's interface.")
            continue
        steps = [*h3.first_steps(ARM, h3.names(frame, read)), (said, code)]
        outputs, answer = h3.run_steps(frame, db, steps)
        tries[-1]["printed"] = outputs[-1][-1500:]
        if str(answer).strip() == str(demo["answer"]):
            return {"read": read, "said": said, "code": code, "tries": tries}
        prompt += h3.AGAIN.format(answer=text[:2000], problem=(
            f"Run on the person's data after steps 1 and 2, step 3 printed:\n{outputs[-1][-1500:]}\nand left answer = "
            f"{answer!r}, but the person has {demo['answer']} task lists."))
    raise SystemExit(f"no example step gives the demo answer after {TRIES} calls: {json.dumps(tries)[:3000]}")


def edits(frame: Any, base: Any) -> dict[str, list[tuple[str, str]]]:
    """Hypothesis 1's words that do not hold on the version, and what the prompt says in their place (the module's
    doc)."""
    name = frame.name
    table, title, key = frame.items.table, frame.items.title, frame._pk(frame.items.table) or "id"
    intro: list[tuple[str, str]] = []
    specific = [(" in the forms each table's doc gives, and 0 means unset.", " in the forms each table's doc gives.")]
    if "tasks" not in frame.visible_tables():
        intro += [("(e.g. tasksorg.tasks)", f"(e.g. {name}.{table})"),
                  ("e.g. tasksorg app's tasks table", f"e.g. {name} app's {table} table"),
                  ("table_name='tasks'", f"table_name='{table}'")]
    if (table, title) != ("tasks", "title"):
        specific.append(("apis.sql.query(sql=\"SELECT * FROM tasksorg.tasks WHERE title = ?\", params=[title])",
                         f"apis.sql.query(sql=\"SELECT * FROM {name}.{table} WHERE {title} = ?\", params=[{title}])"))
    if key != "_id" or table != "tasks":
        specific.append(("{\"rows_changed\": 1, \"results\": [{\"_id\": 152}]} after adding a task;",
                         f"{{\"rows_changed\": 1, \"results\": [{{\"{key}\": 152}}]}} after adding a row to "
                         f"{name}.{table};"))
    return {"INTRO": intro, "APP_SPECIFIC": specific}


def prompt_text(frame: Any, base: Any, record: dict, db: Path) -> tuple[str, list[str]]:
    steps = [*h3.first_steps(ARM, h3.names(frame, record["read"])), (record["said"], record["code"])]
    outputs, _ = h3.run_steps(frame, db, steps)
    parts = edits(frame, base)
    base.INTRO = {ARM: h3.edited(base.INTRO[ARM], parts["INTRO"])}
    base.APP_SPECIFIC = {ARM: h3.edited(base.APP_SPECIFIC[ARM], parts["APP_SPECIFIC"])}
    base.DEMO = {ARM: steps}
    base.FINAL = {ARM: (base.FINAL[ARM][0], "apis.supervisor.complete_task(answer=answer)")}
    return base.build(ARM, outputs), outputs


def write(folder: Path) -> Path:
    frame, base, demo = setup(folder)
    db = demo_db(folder)
    record = write_steps(frame, db, demo)
    (folder / "prompts" / "demo_steps.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n",
                                                         encoding="utf-8")
    text, _ = prompt_text(frame, base, record, db)
    path = folder / "prompts" / f"{ARM}.txt"
    path.write_text(text, encoding="utf-8")
    return path


def check(folder: Path) -> bool:
    frame, base, _ = setup(folder)
    record = json.loads((folder / "prompts" / "demo_steps.json").read_text(encoding="utf-8"))
    text, _ = prompt_text(frame, base, record, demo_db(folder))
    path = folder / "prompts" / f"{ARM}.txt"
    return path.exists() and path.read_text(encoding="utf-8") == text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("write", "check"))
    ap.add_argument("version", type=Path)
    a = ap.parse_args()
    folder = a.version.resolve()
    if a.step == "write":
        path = write(folder)
        print(f"wrote {path} ({len(path.read_text())} characters)")
    elif not check(folder):
        sys.exit(f"{folder}/prompts is not what the version gives now; run prompts.py write {folder}")
    else:
        print(f"{folder}/prompts: the example's outputs are live")


if __name__ == "__main__":
    main()
