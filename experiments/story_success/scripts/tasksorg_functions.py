"""Tasks.org's API agent's functions for condition 1 (../README.md §정할 것 1, §조건 1): one function for each way the
half-way release 8.7.1 opens the app to another program that a program on the phone can call and that the bridge
(../../shared/app_builder/apps/tasksorg/helper) carries, with the description of the release's operation row the
LLM-judged bound read (story_support/inputs/tasksorg/releases/8.7.1/api/operations.jsonl): the row's name, arguments and
returns, nothing else (api_functions.py). The rows with a "function" are what api_functions.functions() turns into the
functions; the file is inputs/tasksorg/api_operations.8.7.1.jsonl.

    python3 -I scripts/tasksorg_functions.py        write the file and print what each function takes and what is left out

What each function is (the operation row it takes its text from, its route on the bridge):
  query_tasks              O0001  ContentResolver.query on content://org.tasks.tasksprovider/tasks     /query_tasks
  query_tags               O0002  ContentResolver.query on content://org.tasks.tasksprovider/tags      /query_tags
  tasker_create_task       O0011  the Tasker FIRE_SETTING broadcast with the create-task bundle         /tasker_create_task
  tasker_list_notification O0012  the same broadcast with the list-notification bundle                 /tasker_list_notification
  voice_add_task           O0003  the Gmail AUTO_SEND activity intent                                   /voice_add_task
A function's arguments are the bundle's or extra's keys the row names, under their short names (the parameter's
description gives the full key); the bridge adds the bundle's version marker, which the row says any value but -1 will do.
Left out, counted in results.md: the DashClock extension (a service a DashClock host program binds with the extension
protocol, which returns one count for the list the user chose in the app's settings) and the home-screen widget's
APPWIDGET_UPDATE broadcast (it redraws the widget and returns nothing); the legacy `content://org.tasks/...` paths of the
org.tasks provider do not exist in this release (the rows O0017, O0020 name the same two queries).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROWS = EXP.parent / "story_support" / "inputs" / "tasksorg" / "releases" / "8.7.1" / "api" / "operations.jsonl"
OUT = EXP / "inputs" / "tasksorg" / "api_operations.8.7.1.jsonl"


def p(name: str, description: str, required: bool = False) -> dict:
    return {"name": name, "type": "string", "required": required, "description": description}


FUNCTIONS = [
    ("O0001", {"name": "query_tasks", "path": "/query_tasks", "parameters": []}),
    ("O0002", {"name": "query_tags", "path": "/query_tags", "parameters": []}),
    ("O0011", {"name": "tasker_create_task", "path": "/tasker_create_task", "parameters": [
        p("title", "the task title (bundle key org.tasks.locale.create.STRING_TITLE)", True),
        p("due_date", "ISO local date yyyy-MM-dd (org.tasks.locale.create.STRING_DUE_DATE)"),
        p("due_time", "ISO local time HH:mm[:ss] (org.tasks.locale.create.STRING_DUE_TIME)"),
        p("priority", "an integer 0..3 as a string, 0 = high, 3 = none (org.tasks.locale.create.STRING_PRIORITY)"),
        p("description", "the notes (org.tasks.locale.create.STRING_DESCRIPTION)")]}),
    ("O0012", {"name": "tasker_list_notification", "path": "/tasker_list_notification", "parameters": [
        p("filter", "the list reference '<type>:<id>' (org.tasks.locale.STRING_FILTER)", True)]}),
    ("O0003", {"name": "voice_add_task", "path": "/voice_add_task", "parameters": [
        p("text", "the task title (android.intent.extra.TEXT)", True)]}),
]


def main() -> int:
    rows = {r["id"]: r for r in (json.loads(x) for x in ROWS.read_text(encoding="utf-8").splitlines() if x.strip())}
    out = []
    for oid, f in FUNCTIONS:
        r = rows[oid]
        out.append({"id": oid, "interface": r["interface"], "name": r["name"], "arguments": r["arguments"],
                    "returns": r["returns"], "function": {**f, "method": "POST"}})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out), encoding="utf-8")
    for r in out:
        print(f"{r['function']['name']:26s} {r['id']}  {r['name'][:70]}")
    left = [r["id"] for r in rows.values() if r["id"] not in {o for o, _ in FUNCTIONS}]
    print(f"{len(rows)} operation rows; {len(out)} functions; the other rows repeat these or are left out: {left}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
