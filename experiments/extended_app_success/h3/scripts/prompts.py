"""Hypothesis 3's prompt for the agent measured on a build (../README.md §재기와 채점: hypothesis 1's agent, with only
the example and the tables or functions it reads of this app): ../../conversion/tasksorg/make_prompts.py's prompt for
the build's way (exoapp: the ExoApp agent's, api: the API agent's), with Tasks.org's words in this app's (edits())
and its example done on the build.

    python3 -I prompts.py write <build>      # <build>/prompts/<arm>.txt, after writing the example's last step
    python3 -I prompts.py check <build>      # exits 1 when the prompt is not what the build gives now

The example's person is none of the virtual users: the demo caregiver of the app's prompts/demo.jsonl, written by hand
in the tidied records' form about train stories only (a child and three saved meals). The build's own insertion code
(insert.py, <build>/insert/code.py) puts the demo person into the build as <build>/prompts/demo.db, skipping, as for
the virtual people, a value the build has no place for (demo_steps.json keeps what it skipped). The task is
DEMO_TASK. The example's first two steps are Tasks.org's with the build's names: list the app's tables (or APIs), then
read the doc of the one the third step needs. The third step works the answer out into `answer`. One call at EFFORT
writes it and picks the table or API of step 2; the call sees the build's interface as the insertion code's writer
does. The answer must come out as the number of meals the demo person saved, when the steps run on the demo data; a
step that does not is asked again with what it printed (TRIES calls). The steps go to <build>/prompts/demo_steps.json,
so check runs them again without a call. The outputs are taken live, as Tasks.org's are.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from types import ModuleType
from typing import Any

HERE = Path(__file__).resolve().parent  # experiments/new_app/scripts
EXP = HERE.parents[2]
sys.path[:0] = [p for p in (str(HERE), str(EXP / "shared" / "eval")) if p not in sys.path]
import events  # noqa: E402
import insert  # noqa: E402
from apis import Supervisor  # noqa: E402
from runner import run_code  # noqa: E402

llm = events.llm
EFFORT = "medium"  # ../README.md §`claude -p` 호출: 재는 agent 의 프롬프트 예시
TRIES = 3
TITLE = "NurtureBites"
DEMO = events.app_dir() / "prompts" / "demo.jsonl"
DEMO_TASK = "How many meals have I recorded?"
DEMO_NOW = datetime(2026, 9, 16, 12, 0)  # a day after the demo person's last record
TODAY = "Wednesday, September 16, 2026, 12:00 PM (US Pacific time)"
TASKSORG_WORDS = ("tasksorg", "Tasks.org", "task list", "to-do", "dentist")  # none may be left

STEP_SYSTEM = "You write one step of an example that shows an assistant how to use an app. Answer with JSON only."
STEP_PROMPT = """An assistant does a person's tasks in an app by writing Python, one step at a time: each step's code runs and its output is shown before the next step. Its prompt carries an example in which the person asks "{task}" and the assistant
1. lists the app's {things}: {step1}
2. reads the doc of the one it needs: {step2}
3. works out the answer, a number, keeps it in a variable named answer and prints it,
and then hands the answer in. Write steps 2 and 3: the {thing} step 2 reads, and for step 3 one sentence the assistant says first, about what the code does and why (as in "A query returns every matching row at once, so one query counts the lists."), and the code.

How the code reaches the app: {how}

The app's interface:
{interface}

Use only what the interface offers, and work the answer out from the person's data.

Answer with JSON only: {{"read": "<the {thing} step 2 reads>", "said": "<one sentence>", "code": "<the Python of step 3>"}}"""
AGAIN = """

Your answer was: {answer}
{problem} Write steps 2 and 3 again."""


def demo_events() -> list[dict]:
    return [json.loads(x) for x in DEMO.read_text().splitlines() if x.strip()]


def demo_answer() -> int:
    """The number of meals the demo person saved: what the example's answer must be."""
    meals: dict[str, str] = {}
    for e in demo_events():
        if e["kind"] == "meal":
            meals[e["id"]] = (e["values"] or {}).get("status", meals.get(e["id"], ""))
    return sum(status == "saved" for status in meals.values())


def tasksorg_prompts() -> ModuleType:
    """A fresh copy of Tasks.org's prompt module (frozen), whose text this prompt is."""
    spec = importlib.util.spec_from_file_location("tasksorg_make_prompts",
                                                  EXP / "conversion" / "tasksorg" / "make_prompts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def arm_of(frame: Any) -> str:
    return frame.arms[0]


def names(frame: Any, read: str) -> dict[str, str]:
    """The build's names the prompt uses: the app, the table or API the example reads, and the items' table, the
    column that names one and its key (the example SQL of the ExoApp prompt)."""
    table = frame.items.table
    return {"name": frame.name, "read": read, "table": table, "column": frame.items.title,
            "key": frame._pk(table) or "id"}


def edits(arm: str, n: dict[str, str]) -> dict[str, list[tuple[str, str]]]:
    """Tasks.org's words in its prompt and this app's in their place, by the part of make_prompts.py they are in."""
    name, read = n["name"], n["read"]
    return {
        "INTRO": {
            "api": [("e.g. tasksorg\n", f"e.g. {name}\n"),
                    ("e.g. tasksorg app's list_tasks api", f"e.g. {name} app's {read} api"),
                    ("app_name='tasksorg'", f"app_name='{name}'"), ("api_name='list_tasks'", f"api_name='{read}'")],
            "exoapp": [("(e.g. tasksorg.tasks)", f"(e.g. {name}.{read})"), ("e.g. tasksorg\n", f"e.g. {name}\n"),
                       ("e.g. tasksorg app's tasks table", f"e.g. {name} app's {read} table"),
                       ("app_name='tasksorg'", f"app_name='{name}'"), ("table_name='tasks'", f"table_name='{read}'")],
        }[arm],
        "GENERAL": [
            ("if I ask you to finish a task, do not assume its ID is 123",
             "if I ask you to change a meal, do not assume its ID is 123"),
            ("to find which task a note is about", "to find which meal a note is about"),
            ("if I ask you to add a task but don't specify which list, you may pick any one of my lists.",
             "if I ask you to add a meal but don't specify its type, you may pick any type the app allows."),
            ("if I ask you to rename a task, do not complete, move or delete it, or change other tasks.",
             "if I ask you to rename a food, do not move or delete it, or change other foods."),
        ],
        "APP_SPECIFIC": {
            "api": [("- My tasks, lists, tags, places and reminders are in the Tasks.org app (tasksorg).",
                     f"- My child's meals and what I keep about them are in the {TITLE} app ({name}).")],
            "exoapp": [
                ("- My tasks, lists, tags, places and reminders are in the Tasks.org app (tasksorg), in the tables "
                 "listed by apis.sql.show_table_descriptions(app_name='tasksorg').",
                 f"- My child's meals and what I keep about them are in the {TITLE} app ({name}), in the tables listed "
                 f"by apis.sql.show_table_descriptions(app_name='{name}')."),
                (" in the forms each table's doc gives, and 0 means unset.", " in the forms each table's doc gives."),
                ("Write every table as tasksorg.<table>;", f"Write every table as {name}.<table>;"),
                ("apis.sql.query(sql=\"SELECT * FROM tasksorg.tasks WHERE title = ?\", params=[title])",
                 f"apis.sql.query(sql=\"SELECT * FROM {name}.{n['table']} WHERE {n['column']} = ?\", "
                 f"params=[{n['column']}])"),
                ("app_name='tasksorg', table_name=<table>", f"app_name='{name}', table_name=<table>"),
                ("{\"rows_changed\": 1, \"results\": [{\"_id\": 152}]} after adding a task;",
                 f"{{\"rows_changed\": 1, \"results\": [{{\"{n['key']}\": 152}}]}} after adding a row to "
                 f"{name}.{n['table']};"),
            ],
        }[arm],
        "COMPLETION": [
            ("e.g., for \"How many task lists do I have?\"", f"e.g., for \"{DEMO_TASK}\""),
            ("e.g., for \"Move the dentist to Friday.\"", "e.g., for \"Move yesterday's lunch to dinner.\""),
            ("E.g., for how many tasks are due today, return just the number.",
             "E.g., for how many meals I recorded today, return just the number."),
            ("E.g., for the number of task lists, return \"3\", not \"three\".",
             "E.g., for the number of meals, return \"3\", not \"three\"."),
        ],
    }


def edited(text: str, pairs: list[tuple[str, str]]) -> str:
    for old, new in pairs:
        if old not in text:
            raise SystemExit(f"Tasks.org's prompt no longer has {old!r}")
        text = text.replace(old, new)
    return text


def first_steps(arm: str, n: dict[str, str]) -> list[tuple[str, str]]:
    """Tasks.org's first two example steps (make_prompts.DEMO) with the build's names."""
    name, read = n["name"], n["read"]
    if arm == "api":
        return [(f"Okay. Let's first find which APIs are available to use in {TITLE}.",
                 f"print(apis.api_docs.show_api_descriptions(app_name='{name}'))"),
                (f"The `{read}` API seems to be the one we need. Let's check its specifications.",
                 f"print(apis.api_docs.show_api_doc(app_name='{name}', api_name='{read}'))")]
    return [(f"Okay. Let's first find which tables {TITLE} has.",
             f"print(apis.sql.show_table_descriptions(app_name='{name}'))"),
            (f"The `{name}.{read}` table seems to be the one we need. Let's read its doc.",
             f"print(apis.sql.show_table_doc(app_name='{name}', table_name='{read}'))")]


def run_steps(frame: Any, demo_db: Path, steps: list[tuple[str, str]]) -> tuple[list[str], Any]:
    """Each step's output on a copy of the demo data, and the answer the steps leave."""
    with tempfile.TemporaryDirectory(prefix="prompt_demo_") as tmp:
        work = Path(tmp)
        db = work / "start.db"
        shutil.copy(demo_db, db)
        apis, _, close = frame.make_apis(arm_of(frame), db, work, Supervisor(), DEMO_NOW, 8890)
        try:
            namespace: dict[str, Any] = {"apis": apis, "json": json}
            outputs = [run_code(code, namespace) for _, code in steps]
        finally:
            close()
    return outputs, namespace.get("answer")


def prompt_text(frame: Any, steps: list[tuple[str, str]], outputs: list[str], n: dict[str, str]) -> str:
    arm = arm_of(frame)
    base = tasksorg_prompts()
    parts = edits(arm, n)
    base.TODAY, base.DEMO_TASK = TODAY, DEMO_TASK
    base.INTRO = {arm: edited(base.INTRO[arm], parts["INTRO"])}
    base.GENERAL = edited(base.GENERAL, parts["GENERAL"])
    base.APP_SPECIFIC = {arm: edited(base.APP_SPECIFIC[arm], parts["APP_SPECIFIC"])}
    base.COMPLETION = edited(base.COMPLETION, parts["COMPLETION"])
    base.DEMO = {arm: steps}
    base.FINAL = {arm: (base.FINAL[arm][0], "apis.supervisor.complete_task(answer=answer)")}
    text = edited(base.build(arm, outputs), [("(e.g., tasksorg)", f"(e.g., {n['name']})")])
    left = [w for w in TASKSORG_WORDS if w in text]
    if left:
        raise SystemExit(f"Tasks.org's words are left in the prompt: {left}")
    return text


def interface_parts(frame: Any) -> dict[str, str]:
    name = frame.name
    if arm_of(frame) == "api":
        return {"things": "APIs", "thing": "API", "step1": f"apis.api_docs.show_api_descriptions(app_name='{name}')",
                "step2": f"apis.api_docs.show_api_doc(app_name='{name}', api_name=<the API>)",
                "how": f"apis.{name}.<API>(<named arguments>) calls one of the app's APIs and returns what its doc says."}
    return {"things": "tables", "thing": "table",
            "step1": f"apis.sql.show_table_descriptions(app_name='{name}')",
            "step2": f"apis.sql.show_table_doc(app_name='{name}', table_name=<the table, without {name}.>)",
            "how": f"apis.sql.query(sql, params=None) runs one SQL statement over the app's tables, each written "
                   f"{name}.<table>, and returns the rows."}


def readable(frame: Any) -> set[str]:
    if arm_of(frame) == "api":
        import devcheck  # noqa: PLC0415
        tools, _, _ = devcheck.run_api(frame.build)
        return set(tools)
    return set(frame.visible_tables())


def write_steps(frame: Any, demo_db: Path, call: Any = None) -> dict:
    """Steps 2 and 3 from one call, tried on the demo data until they give the demo answer (TRIES calls)."""
    call = call or (lambda prompt, system: llm.claude(prompt, system, effort=EFFORT))
    parts = interface_parts(frame)
    prompt = STEP_PROMPT.format(task=DEMO_TASK, interface=insert.interface_text(frame)[0], **parts)
    expected, tries = demo_answer(), []
    for _ in range(TRIES):
        text, meta = call(prompt, STEP_SYSTEM)
        tries.append({"answer": text, "meta": meta})
        try:
            got = llm.parse_json(text)
            read, said, code = str(got["read"]).split(".")[-1], str(got["said"]), str(got["code"])
        except (ValueError, KeyError, TypeError) as e:
            prompt += AGAIN.format(answer=text[:2000], problem=f"It is not the JSON asked for ({e}).")
            continue
        if read not in readable(frame):
            prompt += AGAIN.format(answer=text[:2000], problem=f"The app has no {parts['thing']} {read!r}.")
            continue
        if "apis." not in code:
            prompt += AGAIN.format(answer=text[:2000], problem="Step 3 does not use the app's interface.")
            continue
        n = names(frame, read)
        steps = [*first_steps(arm_of(frame), n), (said, code)]
        outputs, answer = run_steps(frame, demo_db, steps)
        tries[-1]["printed"] = outputs[-1][-1500:]
        if str(answer).strip() == str(expected):
            return {"read": read, "said": said, "code": code, "tries": tries}
        prompt += AGAIN.format(answer=text[:2000], problem=(
            f"Run on the person's data after steps 1 and 2, step 3 printed:\n{outputs[-1][-1500:]}\nand left answer = "
            f"{answer!r}, but the person has recorded {expected} meals."))
    raise SystemExit(f"no example step gives the demo answer after {TRIES} calls; see the tries in the build's prompts/")


def demo_db(frame: Any, build: Path) -> tuple[Path, list[dict]]:
    """The demo person in the build, through the build's insertion code, and what it skipped. No event may fail; a
    value the build has no place for is skipped, as it is for the virtual people (an age where the build keeps a
    birth date). Whether the meals went in is what the example's answer shows when its steps run."""
    out = build / "prompts" / "demo.db"
    with tempfile.TemporaryDirectory(prefix="prompt_put_") as tmp:
        run = insert.put_person(frame, (build / "insert" / "code.py").read_text(), "demo", Path(tmp),
                                given=demo_events(), out=out)
    if run["failed"]:
        raise SystemExit(f"events of the demo person fail in the build: {run['failed']}")
    return out, run["skipped"]


def build_prompt(build: Path, steps_record: dict) -> tuple[str, Path]:
    frame = insert.frame_of(build)
    n = names(frame, steps_record["read"])
    steps = [*first_steps(arm_of(frame), n), (steps_record["said"], steps_record["code"])]
    outputs, _ = run_steps(frame, build / "prompts" / "demo.db", steps)
    return prompt_text(frame, steps, outputs, n), build / "prompts" / f"{arm_of(frame)}.txt"


def write(build: Path, call: Any = None) -> Path:
    frame = insert.frame_of(build)
    (build / "prompts").mkdir(exist_ok=True)
    db, skipped = demo_db(frame, build)
    record = {**write_steps(frame, db, call), "demo_skipped": skipped}
    (build / "prompts" / "demo_steps.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    text, path = build_prompt(build, record)
    path.write_text(text)
    return path


def check(build: Path) -> bool:
    record = json.loads((build / "prompts" / "demo_steps.json").read_text())
    text, path = build_prompt(build, record)
    return path.exists() and path.read_text() == text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("write", "check"))
    ap.add_argument("build", type=Path)
    a = ap.parse_args()
    build = a.build.resolve()
    if a.step == "write":
        path = write(build)
        print(f"wrote {path} ({len(path.read_text())} characters)")
    elif not check(build):
        sys.exit(f"{build}/prompts is not what the build gives now; run prompts.py write {build}")
    else:
        print(f"{build}/prompts: the example's outputs are live")


if __name__ == "__main__":
    main()
