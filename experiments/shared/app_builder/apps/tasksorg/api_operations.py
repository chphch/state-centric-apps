"""Tasks.org's API, for step 4's cases (../../case_writer.py), step 1's runs of the original app and the API agent of the
first experiment: every way the release opens the app to another program on the phone that the bridge carries
(adapter.py), read from the release's own code at its commit (the clone app.json names) and checked against the
operation rows the API judgments read (experiments/story_support/inputs/tasksorg/releases/<tag>/api/operations.jsonl). It
is a run of step 4 (../../runs.py) that writes two files:

    <version>.operations.json   the writes: what changes the app's rows; case_writer.py writes one case for each
    <version>.reads.json        the reads, and what changes nothing in the app's rows (a notification)

    [{"id": "tasker.create_task", "op": "TASKER /create_task", "interface": "...", "parameters": [],
      "fields": [{"name": "title", "type": "string", "required": true, "help": "..."}, ...],
      "story_support": ["O0011"], "code": [{"label": "...", "lang": "java", "text": "<the source>"}, ...]}, ...]

    python3 -I api_operations.py 8.7.1 | 4.6.8       (on casablanca)

What counts as the API: what another program on the phone can reach through the app's manifest, as the judgments'
operation rows list it. At 8.7.1: a content provider (Astrid2TaskProvider, read only: it ignores the caller's projection,
selection and sort order and always answers the fixed columns), the Tasker/Locale plug-in receiver (FireReceiver, with
two bundles: a task to create, a list to notify about), the Gmail AUTO_SEND activity (VoiceCommandActivity), a DashClock
extension service and the home-screen widget's update broadcast. The DashClock service needs a DashClock host program
that binds it with the extension protocol, and the widget broadcast redraws the widget: neither is carried by the bridge,
so they are listed in <version>.reads.json under "not_carried" with the reason, not dropped.

The sources are the code as it is at the release. The fields of a write are what the code reads from the bundle or the
intent's extras (written out here from TaskCreationBundle and VoiceCommandActivity, as the bundle has no schema to read
them from). The app is on the phone: it answers a broadcast or an activity intent with nothing, and a twin run reads the
app's rows after the app has done its work (adapter.py settle).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)
from port import Config  # noqa: E402

STORY_SUPPORT = HERE.parents[3] / "story_support" / "inputs" / "tasksorg" / "releases"
J = "app/src/main/java/"
A = "astrid/src/main/java/com/todoroo/astrid/"  # 4.6.8


def field(name: str, help: str, required: bool = False, type: str = "string") -> dict[str, Any]:
    return {"name": name, "type": type, "required": required, "read_only": False, "allow_null": not required, "help": help}


TASK_FIELDS = [
    field("title", "the task title; trimmed and run through the app's title parser (#tag and @tag become tags, '!' marks "
                   "set a priority, date, time and repeat words set the due date and the repeat); a missing title makes "
                   "the service throw", True),
    field("due_date", "ISO local date yyyy-MM-dd; the task's due date, day only (no time); an unparsable value is ignored"),
    field("due_time", "ISO local time HH:mm[:ss]; the due time on the due date, or on today when the task has none"),
    field("priority", "an integer as a string, clamped to 0 (high) .. 3 (none)"),
    field("description", "the task's notes"),
]

OPERATIONS = {
    "8.7.1": {
        "writes": [
            {"id": "tasker.create_task", "op": "TASKER /create_task", "interface": "Tasker/Locale plug-in (FireReceiver)",
             "fields": TASK_FIELDS, "story_support": ["O0006", "O0011", "O0021"],
             "files": [J + "org/tasks/locale/receiver/FireReceiver.java", J + "org/tasks/locale/receiver/TaskerIntentService.java",
                       J + "org/tasks/locale/receiver/TaskerTaskCreator.java", J + "org/tasks/locale/bundle/TaskCreationBundle.java",
                       J + "com/todoroo/astrid/service/TaskCreator.java", J + "com/todoroo/astrid/utility/TitleParser.java"]},
            {"id": "intent.auto_send", "op": "INTENT /auto_send", "interface": "Gmail AUTO_SEND activity (VoiceCommandActivity)",
             "fields": [field("text", "the task title; trimmed and run through the app's title parser; null or empty: "
                                      "nothing is created", True)],
             "story_support": ["O0003"],
             "files": [J + "org/tasks/voice/VoiceCommandActivity.java", J + "com/todoroo/astrid/service/TaskCreator.java",
                       J + "com/todoroo/astrid/utility/TitleParser.java"]},
        ],
        "reads": [
            {"id": "provider.tasks", "op": "GET /tasks", "interface": "Astrid2TaskProvider", "fields": [],
             "story_support": ["O0001", "O0007", "O0009", "O0018"], "files": [J + "com/todoroo/astrid/provider/Astrid2TaskProvider.java"]},
            {"id": "provider.tags", "op": "GET /tags", "interface": "Astrid2TaskProvider", "fields": [],
             "story_support": ["O0002", "O0008", "O0010", "O0017", "O0019"], "files": [J + "com/todoroo/astrid/provider/Astrid2TaskProvider.java"]},
            {"id": "tasker.list_notification", "op": "TASKER /list_notification", "interface": "Tasker/Locale plug-in (FireReceiver)",
             "fields": [field("filter", "the list reference '<type>:<id>' ('0:0' My Tasks, '0:1' Today, '0:2' Uncategorized, "
                                        "'0:3' Recently modified, '1:<id>' a saved filter, '2:<tag uuid>', '3:<Google list id>', "
                                        "'4:<CalDAV list uuid>', '5:<place uid>'); an unknown value means My Tasks", True)],
             "story_support": ["O0005", "O0012", "O0016", "O0022"],
             "note": "posts a notification on the Tasker channel (the list's tasks); no row of the app changes",
             "files": [J + "org/tasks/locale/receiver/TaskerIntentService.java", J + "org/tasks/Notifier.java"]},
        ],
        "not_carried": [
            {"op": "DashClock extension update", "story_support": ["O0004", "O0014", "O0015"],
             "reason": "a service a DashClock host program binds with the extension protocol; it publishes one count for "
                       "the list the user chose in the app's settings"},
            {"op": "APPWIDGET_UPDATE broadcast to TasksWidget", "story_support": ["O0023"],
             "reason": "redraws the home-screen widget and answers nothing"},
        ],
    },
    "4.6.8": {
        "writes": [
            {"id": "broadcast.task_completed", "op": "BROADCAST /task_completed", "interface": "Task event receivers (org.tasks.TASK_COMPLETED)",
             "fields": [field("task", "the id of the task (the extra \"task\", a long); the receivers act only on a task that is "
                                      "completed: a repeating one is moved to its next due date and its completion cleared, a "
                                      "running timer is stopped, a linked calendar event is retitled", True, "integer")],
             "story_support": ["O0018", "O0019", "O0020", "O0039", "O0040", "O0041"],
             "files": [A + "repeats/RepeatTaskCompleteListener.java", A + "timers/TimerTaskCompleteListener.java",
                       A + "gcal/GCalTaskCompleteListener.java"]},
            {"id": "broadcast.task_repeated", "op": "BROADCAST /task_repeated", "interface": "Task event receivers (org.tasks.TASK_REPEATED)",
             "fields": [field("task", "the id of the task (the extra \"task\", a long)", True, "integer"),
                        field("old_due_date", "the task's old due date in epoch milliseconds (oldDueDate; 0 means now)", False, "integer"),
                        field("new_due_date", "the new due date (newDueDate), later than the old one, or the call does nothing", True, "integer")],
             "story_support": ["O0021", "O0042", "O0035"], "files": [A + "alarms/AlarmTaskRepeatListener.java"]},
            {"id": "broadcast.flush_details", "op": "BROADCAST /flush_details", "interface": "Task event receivers (org.tasks.FLUSH_DETAILS)",
             "fields": [], "story_support": ["O0022"], "files": [A + "service/GlobalEventReceiver.java"]},
            {"id": "intent.share", "op": "INTENT /share", "interface": "Share-to-Tasks task creation (ACTION_SEND text/plain)",
             "fields": [field("subject", "the task title (EXTRA_SUBJECT; empty when missing); parsed like the quick-add bar's text"),
                        field("text", "the task's notes (EXTRA_TEXT)")],
             "story_support": ["O0038"], "files": [A + "activity/ShareLinkActivity.java", A + "ui/QuickAddBar.java"]},
        ],
        "reads": [],
        "not_carried": [
            {"op": "add-on request broadcasts (REQUEST_ADDONS, REQUEST_FILTERS, REQUEST_DETAILS, REQUEST_CUSTOM_FILTER_CRITERIA, "
                   "REQUEST_PEOPLE_FILTERS, REQUEST_FEATURED_LISTS)",
             "story_support": [f"O{n:04d}" for n in range(1, 18)],
             "reason": "an add-on's host asks, and the answer comes back as a broadcast the asker registered for; nothing of the "
                       "app's rows changes"},
            {"op": "SHOW_REENGAGEMENT, SCHEDULE_CAL_REMINDERS", "story_support": ["O0023", "O0024"],
             "reason": "start the re-engagement notification and the calendar reminders: system alarms and a notification"},
            {"op": "Locale/Tasker FIRE_SETTING (LocaleReceiver)", "story_support": ["O0025"],
             "reason": "needs the Locale add-on installed (PluginServices.hasLocalePlugin), then shows a notification and writes "
                       "a preference key; no row of the app changes"},
            {"op": "Google Tasks sync service", "story_support": ["O0026"], "reason": "a network sync with an account"},
            {"op": "receivers registered at runtime by the app's own screens, IN_APP_NOTIFY",
             "story_support": [f"O{n:04d}" for n in range(27, 38)], "reason": "they exist only while a screen of the app is open"},
        ],
    },
}


def git_show(source: Path, commit: str, path: str) -> str:
    done = subprocess.run(["git", "-C", str(source), "show", f"{commit}:{path}"], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else ""


def build(tag: str, source: Path, commit: str, kind: str) -> list[dict[str, Any]]:
    out = []
    for o in OPERATIONS[tag][kind]:
        code = []
        for f in o.get("files", []):
            text = git_show(source, commit, f)
            if not text:
                raise SystemExit(f"api_operations.py: {f} is not in {tag} ({commit})")
            code.append({"label": f"{f.rsplit('/', 1)[1]} ({f.removeprefix(J).removeprefix(A)})", "lang": "java", "text": text})
        item = {k: v for k, v in o.items() if k != "files"}
        out.append({**item, "parameters": [], "code": code})
    return out


def check_rows(tag: str, ops: list[dict[str, Any]]) -> None:
    """Every operation row the judgments read is named by an operation here or is left out with its reason."""
    path = STORY_SUPPORT / tag / "api" / "operations.jsonl"
    if not path.exists():  # the deployed code holds experiments/shared only (../../casablanca.py)
        print("the judgments' operation rows are not here; not checked against them")
        return
    named = {r for o in ops for r in o.get("story_support", [])}
    named |= {r for o in OPERATIONS[tag]["not_carried"] for r in o["story_support"]}
    rows = [json.loads(x)["id"] for x in path.read_text().splitlines() if x.strip()]
    missing = [r for r in rows if r not in named]
    if missing:
        print(f"operation rows that no operation names: {missing}")


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in OPERATIONS:
        print(__doc__)
        return 2
    tag = argv[1]
    cfg = Config.load(HERE / tag / "app.json")
    source, commit = cfg.source, cfg.commit
    writes, reads = build(tag, source, commit, "writes"), build(tag, source, commit, "reads")
    reads_file = reads + [{"id": f"not_carried.{i}", **o, "parameters": [], "code": []}
                          for i, o in enumerate(OPERATIONS[tag]["not_carried"])]
    check_rows(tag, writes + reads)
    with cfg.open_run("step4", "operations") as run:
        for name, items in ((f"{cfg.version}.operations.json", writes), (f"{cfg.version}.reads.json", reads_file)):
            run.file(name).write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"tasksorg {tag}: {len(writes)} write operations, {len(reads)} reads -> {run.folder}")
        for o in writes:
            print(f"  write {o['id']}: {o['op']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
