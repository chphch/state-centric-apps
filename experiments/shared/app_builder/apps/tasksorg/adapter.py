"""Tasks.org's side of a twin run (../../runtime_tester.py, AppAPI): the app itself on an emulator of casablanca, and
what another program on the phone can do with it (the release's api/operations.jsonl) through the bridge of
tasksorg_env.py.

    api = TasksorgAPI("8.7.1")
    api.start(db, now)             the mirror database `db` loaded into the app (its SQLite file replaced), its clock set
    api.call("TASKER /create_task", {"title": "Buy milk", "due_date": "2026-10-20"})
    api.call("GET /tasks")        the provider's read
    api.settle()                   wait until the app is quiet, then write the app's rows into `db` (the twin run reads
                                   the app's side from there)
    api.reset()                    the mirror database was made again (an isolated case): load it again
    api.stop()

Operations. An operation is "<KIND> /<name>", KIND the way the program reaches the app: GET (ContentResolver.query on
the release's provider), TASKER (the Tasker/Locale FIRE_SETTING broadcast with a bundle), INTENT (the Gmail AUTO_SEND
activity intent). OPERATIONS names them for each release; each takes the arguments of the release's code (api_operations.py
writes them with the code that reads them). A broadcast and an activity intent answer nothing: the app does its work in
the background (a JobIntentService for Tasker's), and settle waits for it. call raises RuntimeError with the bridge's
answer when the bridge fails, which is the Android API raising (a missing extra, a null cursor, no such activity).

The clock. The emulator's clock runs (tasksorg_env.py §Time), so the device's date is set to `now` before each call:
what the app stamps is `now` and the few hundred milliseconds the call takes. A twin run compares the app's stamps with the
port's frozen ones, so api_operations.py's cases name the columns it stamps (app.json's twin ignore list).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import tasksorg_env as E  # noqa: E402

PROVIDER = "content://org.tasks.tasksprovider"
VERSION_CODE = {"8.7.1": 713, "4.6.8": 317}
# How each operation is carried by the bridge: (route, the route's JSON body made from the arguments).


def _create_bundle(tag: str, a: dict[str, Any]) -> dict[str, Any]:
    p = "org.tasks.locale.create."
    b: dict[str, Any] = {p + "INT_VERSION_CODE": VERSION_CODE[tag]}
    for key, name in (("title", "STRING_TITLE"), ("due_date", "STRING_DUE_DATE"), ("due_time", "STRING_DUE_TIME"),
                      ("priority", "STRING_PRIORITY"), ("description", "STRING_DESCRIPTION")):
        if a.get(key) is not None:
            b[p + name] = str(a[key])
    return b


def _list_bundle(tag: str, a: dict[str, Any]) -> dict[str, Any]:
    return {"org.tasks.locale.INT_VERSION_CODE": VERSION_CODE[tag], "org.tasks.locale.STRING_FILTER": str(a["filter"])}


OPERATIONS = {
    "8.7.1": {
        "GET /tasks": lambda tag, a: ("/query", {"uri": f"{PROVIDER}/tasks"}),
        "GET /tags": lambda tag, a: ("/query", {"uri": f"{PROVIDER}/tags"}),
        "TASKER /create_task": lambda tag, a: ("/fire_setting", {"bundle": _create_bundle(tag, a)}),
        "TASKER /list_notification": lambda tag, a: ("/fire_setting", {"bundle": _list_bundle(tag, a)}),
        "INTENT /auto_send": lambda tag, a: ("/auto_send", {"text": a.get("text")}),
    },
    # 4.6.8 opens no content provider; what it opens is its manifest's receivers (explicit by package, as a program on
    # Android 8 and later must) and the share activity: Astrid's own broadcasts (AstridApiConstants: the extras are
    # "task", "oldDueDate", "newDueDate") and ACTION_SEND
    "4.6.8": {
        "BROADCAST /task_completed": lambda tag, a: ("/broadcast", {
            "action": "org.tasks.TASK_COMPLETED", "package": "org.tasks", "extras": {"task": {"long": int(a["task"])}}}),
        "BROADCAST /task_repeated": lambda tag, a: ("/broadcast", {
            "action": "org.tasks.TASK_REPEATED", "package": "org.tasks",
            "extras": {"task": {"long": int(a["task"])}, "oldDueDate": {"long": int(a.get("old_due_date", 0))},
                       "newDueDate": {"long": int(a["new_due_date"])}}}),
        "BROADCAST /flush_details": lambda tag, a: ("/broadcast", {"action": "org.tasks.FLUSH_DETAILS", "package": "org.tasks"}),
        "INTENT /share": lambda tag, a: ("/start_activity", {
            "action": "android.intent.action.SEND", "type": "text/plain", "categories": ["android.intent.category.DEFAULT"],
            "component": "org.tasks/com.todoroo.astrid.activity.ShareLinkActivity", "extras": _share_extras(a)}),
    },
}


def _share_extras(a: dict[str, Any]) -> dict[str, Any]:
    names = {"subject": "android.intent.extra.SUBJECT", "text": "android.intent.extra.TEXT"}
    return {names[k]: a[k] for k in names if a.get(k) is not None}


class TasksorgAPI:
    def __init__(self, release: str, slot: int | None = None):
        self.r = E.release(release)
        slot = E.SLOT[release] if slot is None else slot
        self.slot = slot
        self.db: str | None = None
        self.now: dt.datetime | None = None

    def start(self, db: str, now: dt.datetime | None = None) -> None:
        self.db, self.now = db, now
        E.emu_up(self.r.tag, self.slot)
        E.load(self.r, self.slot, db, now)
        self._warm()

    def reset(self) -> None:
        assert self.db is not None, "TasksorgAPI: start() first"
        E.load(self.r, self.slot, self.db, self.now)
        self._warm()

    def _warm(self) -> None:
        """The app's process started (a read of the provider), so that a broadcast right after a load does not wait for
        the app's start-up: the app's own work after a call then takes under a second."""
        if self.r.tag == "4.6.8":  # no provider: a broadcast that does nothing (no task has the id -1)
            self._post(*OPERATIONS["4.6.8"]["BROADCAST /task_completed"]("4.6.8", {"task": -1}))
            E.quiesce(self.slot)
        else:
            self._post("/query_tags", {})

    def call(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        ops = OPERATIONS[self.r.tag]
        if operation not in ops:
            raise RuntimeError(f"{operation}: not an operation of Tasks.org {self.r.tag} ({', '.join(ops)})")
        route, body = ops[operation](self.r.tag, arguments or {})
        if self.now is not None:
            E.set_clock(self.slot, self.now)
        out = self._post(route, body)
        status, text = out
        answer = json.loads(text) if text else None
        if status != 200:
            raise RuntimeError(f"{operation}: HTTP {status} {text[:500]}")
        return answer

    def _post(self, route: str, body: dict[str, Any]) -> tuple[int, str]:
        import subprocess
        args = ["curl", "-s", "-m", "60", "-w", "\n%{http_code}", "--data-binary", "@-", "-X", "POST",
                f"http://127.0.0.1:{E.bridge_port(self.slot)}{route}"]
        if E.ON_HOST:
            done = subprocess.run(args, input=json.dumps(body), capture_output=True, text=True, timeout=90)
            out = done.stdout
        else:
            out = E.ssh(args, stdin=json.dumps(body))
        text, _, code = out.rpartition("\n")
        return int(code or 0), text

    def _fingerprint(self) -> str:
        local = f"{E.ROOT}/tmp/settle-s{self.slot}.db"
        E.pull(self.slot, local)
        tables = E.sqlite_tables(local)
        rows = E.sqlite_rows(local, tables)
        return hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()

    def settle(self, quiet: float = 1.5, minimum: float = 3.0, limit: float = 45.0) -> None:
        """The app is quiet when `minimum` seconds have passed since the call and its rows are the same twice, `quiet`
        seconds apart (a background job of its own, the JobIntentService behind a Tasker broadcast, has ended), and then
        its rows are written into the mirror."""
        assert self.db is not None, "TasksorgAPI: start() first"
        time.sleep(minimum)
        E.quiesce(self.slot)
        deadline = time.monotonic() + limit
        last = self._fingerprint()
        while time.monotonic() < deadline:
            time.sleep(quiet)
            now = self._fingerprint()
            if now == last:
                break
            last = now
        E.dump(self.r, self.slot, self.db)

    def stop(self) -> None:
        """The emulator stays up (the next twin run starts faster); tasksorg_env.py down removes it."""
