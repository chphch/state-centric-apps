"""Write each virtual user's four-week log into an app's database (README.md, "앱의 초기 상태").

    python3 convert_logs.py --app ../../conversion/tasksorg [--users P01 P02 ...] [--workers 6]
    python3 convert_logs.py --app ../../conversion/tasksorg --check [--users ...] [--sample 20] [--new-only]
    python3 convert_logs.py --app ../../conversion/tasksorg --fix

The log (../users/data/logs/<pid>.txt) is what the person entered into the app over
four weeks, a line per moment. A day at a time, `claude -p` (llm.py) reads the person's profile, what they
have in the app before the day, and the day's lines, and writes for each line the SQL that makes the
app's data what it would be after they did it in the app. The script runs each line's statements
through the app's ExoApp write layer with the clock at the line's time, so the app's rules hold and the
app fills what it fills; a line whose statement is refused is asked again with the reason, at most twice.
The app's folder gives the app-specific parts (app.py: fresh_db, writer, reopen, docs_text, state_text,
export, utc_text, ZONE) and, when it has its own, the prompts of the conversion and of the check
(convert_text.py: SYSTEM and CHECK_SYSTEM, which hold the app's RULES); an app whose folder has none gets
the Tasks.org texts below, RULES, SYSTEM and CHECK_SYSTEM.

Out, in the app's folder: userdb/<pid>.db (the app's own database, as of the log's last line),
userdb/convert/<pid>.jsonl (each line: its text, time, SQL, results or errors), <pid>.days.jsonl (the
state shown before each day), <pid>.meta.json (calls, tokens, cost). Work files (userdb/work/<pid>/) let
a stopped run go on: a day is redone from the tables as they were before it.

--check: a separate `claude -p` reads, for every line a request relies on (request_set.jsonl, relies_on)
and `--sample` more drawn with the user's id as seed, the line, the state before its day and the SQL that
ran, and says whether the data now records what the line says; CHECK_LINES lines per call, a day's state
shown once. Only users whose conversion finished are checked. With --new-only, a line the last check already
judged keeps its verdict (its flag has its hand decision) and only the other lines are asked about, e.g. after
the requests change. The app's folder may add flags found by code over every line (app.py placed_by_default:
a task the app put in a list only because that list comes first by name; rang_without_reminder: a task the app
rang that holds no reminder and no due time). Out: userdb/convert/<pid>.check.json,
with the sha256 of the conversion record it checked ("base").

--fix: the hand fixes a person wrote after the check, userdb/fixes.jsonl, one per flagged line: {"pid",
"n" (the line), "base" (the sha256 of the conversion record userdb/convert/<pid>.jsonl it was written
for), "problem" (the check's), "decision": "fix" or "keep" (the check was wrong), "reason", and for a fix
"sql" and, if not the line's time, "at" (local "YYYY-MM-DD HH:MM")}. Each fix runs on the database the
conversion made (kept as userdb/convert/<pid>.unfixed.db), in time order, at its time, through the
app's write layer, all or none; a fix whose base is not the current record was written for another
conversion and is left out and named. Nothing is fixed while a user's check was made on another record or a
flagged line has no decision, and a user's fixes are refused if one runs before a later change of the task it
changes (the app's went_back: the task's last change would go back), which needs that later time as "at".
Out: userdb/<pid>.db, userdb/convert/<pid>.fixes.json.
"""

import argparse
import functools
import hashlib
import importlib.util
import json
import os
import random
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from llm import MODEL, claude, parse_json  # noqa: E402

EFFORT = "medium"  # the effort the recorded conversions ran at (README.md, "claude -p 호출")
from runner import REQUESTS, USERS, load_app  # noqa: E402

LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) \w{3} (\d{2}):(\d{2}) \| (.*)$")
RETRIES = 2
CHECK_LINES = 20  # lines per check call
FIXES = "fixes.jsonl"  # hand fixes, in the app's user database folder

RULES = """1. Record what the line says and nothing more: no dates, people, tasks or details the line does not give. Titles are short and in the person's own wording and spelling.
2. Every line is something the person typed into the app, so every line leaves a trace in it, the way a to-do app holds things, and a line that names several things handles each of them (a list of things still to do keeps an open task for each). A line that is something to do adds a task. A line about something another person is doing or taking care of adds a task that says who, in the title (e.g. 'gutters before the rain — appa'), so the person can keep track of it. Before adding a task, look through the open tasks for one the line is about — the same event, errand or item, even in other words — and change that one instead of adding another: a new date, a new detail, a new title, a different list; a line that only repeats an open task goes into that task's notes. A line saying something got done completes the open task for exactly that thing, and only once all of it is done (a task with two parts, such as taking someone somewhere and bringing them back, stays open with a note while one part is left). Something else done along the way, or done instead, is added as a task completed at once, and the task it served stays open unless the line says that is done too. If no open task matches a thing that got done, add the task and complete it at once. A line that settles what an open task was waiting for (someone found to do it, a slot booked) completes that task, or retitles it to what is still left, keeping only the dates that still hold for it. What will matter later (a new place, time or step for something still coming) goes on an open task, not into the notes of a task the line completes. A line saying something is off or no longer needed deletes the matching task, or completes it if it got done. A line that only gives information goes into the notes of the task it is about; if there is no such task, it adds one that holds it.
3. What the app has no column for (who is doing it, who it is waiting on, why, a number or a name to keep) goes where this person would type it: into the title if it is short, else into the task's notes. When a later line adds to a task, append to its notes with the date, e.g. UPDATE tasksorg.tasks SET notes = CASE WHEN COALESCE(notes, '') = '' THEN 'Sep 24: Gina sends the PO list Monday' ELSE notes || char(10) || 'Sep 24: Gina sends the PO list Monday' END WHERE _id = 7. Only a comment the person posts on a task on the app's screens (a did line) goes in the comments table; a note they type into a task's notes on its screen goes in its notes.
4. Dates and times are the person's local time, and the database's clock reads local time, so compute stored times with SQLite: CAST(strftime('%s', '<local date and time>', 'utc') AS INTEGER) * 1000. A due date without a time is 'YYYY-MM-DD 12:00:00'; a due time is 'YYYY-MM-DD HH:MM:01' (the extra second marks that it has a time; without it the time is dropped). A start date (hideUntil) without a time is 'YYYY-MM-DD 00:00:00', with a time 'YYYY-MM-DD HH:MM:01'. Read weekdays and words like "tomorrow", "next fri" or "by the 30th" from the line's own date, as the person meant them; leave a date out when the line gives none. A due date is when the person means to do the task or must have it done: a date that only bounds it or is someone else's wish (the earliest someone can come, the day another person wants an answer) goes in the notes, and a span the person names ("this week", "next weekend") makes the span's last day the due date: weeks run Monday to Sunday, so "this week" ends on the coming Sunday (said on a Sunday, it is the week that starts the next day), "next week" is the Monday-to-Sunday week after it, and a weekend ends on its Sunday. Something the person has to be at (an appointment, a booked slot, a pickup) is a task due at its date and time. In notes, keep the line's own words for times ("tonight", "yesterday") rather than turning them into dates.
5. 'now' is the line's time: complete a task with completed = CAST(strftime('%s', 'now') AS INTEGER) * 1000.
6. A reminder goes in tasksorg.alarms only when the line asks to be reminded; a place and its geofence only when the line ties a reminder to a place. A repeat goes in recurrence as an iCalendar RRULE only when the line says the task repeats.
7. Keep the way the person sorts their things, as the profile or the log shows it. Where they keep kinds of things apart — separate lists, a list shared with someone, the columns or pages of a notebook (work on the left, home on the right) — make a list for each kind the first time a task belongs in it and put those tasks there. Where they mark items with a sign or a label (a box for school jobs, a star for grandfather's, '@home'), make a tag for each mark, named for what it means to them (school, Grandpa, home), and put it on every task that carries the mark. Otherwise tasks stay in "Default list" with no tag. Name the list of every task a line adds, in the same line: the app gives a new task its row in tasksorg.caldav_tasks in whichever list comes first by name, so set that row's cd_calendar to the list the task belongs in, or to "Default list" when it belongs in none of their own lists.
8. Refer to tasks already in the app by the _id shown. A task added earlier the same day is not shown yet: refer to it as (SELECT MAX(_id) FROM tasksorg.tasks WHERE title = '<its exact title>'), and to the task just added in the same line as (SELECT MAX(_id) FROM tasksorg.tasks).
9. Only INSERT, UPDATE and DELETE on the tables below, written tasksorg.<table>; do not set the columns the app fills. One statement per string; quote text in single quotes, doubling a quote inside it.
10. Each line says who did it. said: the person told the assistant inside the app; handle it by the rules above. did: the person did it on the app's own screens; make exactly that change, in the column or table that screen keeps it in: a timer started or stopped (timerStart, elapsedSeconds), how long a task should take (estimatedSeconds), dragging tasks into their own order (order), a comment (userActivity), a photo or file attached (attachment_file with uri 'file:///attachments/<the file's name>', the app's copy of it, then attachment), a reminder swiped away (the task's reminderDismissed), a reminder set to keep ringing (notificationFlags). A snooze is the app's own reminder, written as 'AS APP: ' statements that delete the task's earlier snooze (its tasksorg.alarms rows of type 4), add a tasksorg.alarms row of type 4 at the time it will ring again, and set the task's reminderDismissed to the time of the snooze. Putting a task on the phone's calendar is the app's too: the app makes the calendar event and keeps its address in the task's calendarUri ('content://com.android.calendar/events/<a number>'), written as 'AS APP: '. A did line often does on the screens what the said line just before had the assistant do: it is then about the same task, so change the task that line added or changed and leave out what is already done. app: the app did it by itself. What the app does on its own or through its server is written as a statement that starts with 'AS APP: ' and runs as the app on the same tables with no rule checked: a reminder going off adds its tasksorg.notification row and sets the task's lastNotified; someone the person shares a list with changing a task or answering an invite; sharing a list (its account, tasksorg.principals and tasksorg.principal_access rows; an address or name the app needs and the log does not give is made up for the person, e.g. their first name at example.com, never taken from anywhere else); saving a view (a tasksorg.filters row with its criteria and query). Use AS APP only for these, and never to add a task, list, tag, comment, attachment, place or reminder other than a snooze: anyone's new row of that kind (also one added by someone they share a list with) goes through the tables, which fill what it needs; AS APP then only changes or marks it."""

SYSTEM = """You keep one person's {app_title} database, the app they use for their to-dos. Over four weeks they entered things into the app themselves; the log you get a day at a time lists, in time order, what they entered or did at each moment, in their own words. For each line, write the SQL that makes the app's data what it would be after it happened: add a task, give it a due date, a start date, a reminder or a repeat, put it in a list or under a tag, add a subtask, mark it done, reopen it, move or postpone it, rename it, add to its notes, or delete it.

Rules:
""" + RULES + """

The app's tables, with what each column holds and the changes each table takes:

{docs}"""

DAY = """The person:
{card}

What they have in the app at the start of {day}:
{state}

The day's lines (each happens at its time):
{lines}

Answer with JSON only: {{"lines": [{{"n": <line number>, "sql": ["<statement>", ...]}}, ...]}} — one entry for every line above, in order; "sql" is [] when the line changes nothing the app keeps."""

AGAIN = """The person:
{card}

What they have in the app now:
{state}

Line [{n}] at {time} — {text}
was written as:
{sql}
and the app refused it: {error}
The statements before the refused one were undone too.

Write the line again so the app takes it. Answer with JSON only: {{"n": {n}, "sql": ["<statement>", ...]}}"""

CHECK_SYSTEM = """You check how one person's to-do log was entered into their {app_title} app. For each day you get what they had in the app at the start of the day, then lines the person entered that day, each with the SQL that ran for it (with the app's answer). Lines of the day not shown also ran, in time order. For each line shown, decide whether the data now records what the line says, as the person would have entered it: the right task added, changed, completed or deleted; dates and times as the line gives them, in local time (stored times are epoch milliseconds; a due date of 12:00:00 local means a date without a time, HH:MM:01 a due time); nothing the line does not give. Details the app has no column for may sit in the title or the notes. Be strict about wrong dates, wrong tasks, missing tasks and invented details; a matter of wording is fine.

The SQL was written by these rules; what follows them is right, and only what breaks them or misreads the line is a problem:
""" + RULES

CHECK = """The person:
{card}

{days}

Answer with JSON only: {{"items": [{{"n": <line number>, "ok": true or false, "problem": "<one sentence, empty when ok>"}}, ...]}} — one entry per line shown, in order."""


@functools.cache
def _texts_in(folder: Path) -> tuple[str, str] | None:
    """SYSTEM and CHECK_SYSTEM of the convert_text.py in an app's folder, None when it has none."""
    path = folder / "convert_text.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(f"convert_text_{folder.name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SYSTEM, module.CHECK_SYSTEM


def app_texts(app: Any) -> tuple[str, str]:
    """The system prompt of the conversion call (placeholders {app_title} and {docs}) and of the check call
    ({app_title}): the app's own when the folder of its app.py has a convert_text.py, else the Tasks.org ones above."""
    where = getattr(app, "__file__", None)
    return (_texts_in(Path(where).resolve().parent) if where else None) or (SYSTEM, CHECK_SYSTEM)


def read_log(pid: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    for raw in (USERS / "logs" / f"{pid}.txt").read_text().splitlines():
        if not raw.strip():
            continue
        m = LINE.match(raw.strip())
        if not m:
            raise ValueError(f"{pid}: a log line not in the form 'YYYY-MM-DD Day HH:MM | text': {raw!r}")
        day, hour, minute, text = m.groups()
        lines.append({"n": len(lines) + 1, "day": day, "time": f"{hour}:{minute}", "text": text,
                      "local": datetime.fromisoformat(f"{day} {hour}:{minute}")})
    return lines


def card_text(pid: str) -> str:
    for line in (USERS / "personas.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["pid"] == pid:
            c = row["card"]
            parts = [f"{c['name']}, {c['age']}, {c['occupation']}.", c.get("week", ""), c.get("household", ""),
                     "How they keep track of things: " + c.get("habit", "")]
            if c.get("current"):
                parts.append("These weeks: " + " ".join(c["current"]))
            return "\n".join(p for p in parts if p)
    raise KeyError(pid)


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    with path.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def run_line(app: Any, writer: Any, line: dict[str, Any], sql: list[str]) -> tuple[list[Any], str | None]:
    """The line's statements at its time, all or none; (results, the refusal or None)."""
    writer.set_now(app.utc_text(line["local"]))
    snapshot = writer.path.with_suffix(".line.db")
    shutil.copy(writer.path, snapshot)
    results = []
    for statement in sql:
        try:
            if statement.startswith("AS APP:"):  # the app itself, no rule checked (RULES 10; Firefly III 16)
                results.append(writer.as_app(statement.removeprefix("AS APP:").strip()))
            else:
                results.append(writer.query(statement))
        except Exception as e:  # noqa: BLE001 — ExoApp's refusal goes back to the model
            shutil.copy(snapshot, writer.path)
            return results, f"{statement!r}: {e}"
    return results, None


def convert(app: Any, pid: str, out: Path, limit: int | None = None) -> dict[str, Any]:
    """One user's log into out/<pid>.db, a day at a time, going on from where a stopped run left off. With
    `limit`, only the first `limit` days are done and the work files stay for the rest (a trial)."""
    # the converter records what the app stored, so it writes and reads the stored form (local=False)
    system = app_texts(app)[0].format(app_title=app.TITLE, docs=app.docs_text(local=False))
    card = card_text(pid)
    log = read_log(pid)
    days = sorted({line["day"] for line in log})
    work = out / "work" / pid
    records, states, meta_path = (out / "convert" / f"{pid}.jsonl", out / "convert" / f"{pid}.days.jsonl",
                                  out / "convert" / f"{pid}.meta.json")
    progress_path = work / "progress.json"
    progress = json.loads(progress_path.read_text()) if progress_path.exists() else {"done": [], "calls": []}
    tables, before = work / "tables.db", work / "before.db"
    if not progress["done"]:
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        for path in (records, states, out / "convert" / f"{pid}.unfixed.db", out / "convert" / f"{pid}.fixes.json"):
            path.unlink(missing_ok=True)  # hand fixes belong to the conversion they were written for
        fresh = work / "fresh.db"
        app.fresh_db(fresh, pid)
        writer = app.writer(fresh, work / "make", app.utc_text(log[0]["local"]), local=False)
        shutil.move(str(writer.path), tables)
        shutil.rmtree(work / "make", ignore_errors=True)
    elif before.exists():
        shutil.copy(before, tables)  # the day that was under way starts over, and so do its records
        for path in (records, states):
            kept = [x for x in path.read_text().splitlines() if json.loads(x)["day"] in progress["done"]] \
                if path.exists() else []
            path.write_text("".join(x + "\n" for x in kept))
    writer = app.reopen(tables, app.utc_text(log[0]["local"]), local=False)
    for day in days[:limit]:
        if day in progress["done"]:
            continue
        shutil.copy(tables, before)
        lines = [line for line in log if line["day"] == day]
        writer.set_now(app.utc_text(lines[0]["local"]))
        state = app.state_text(writer)
        prompt = DAY.format(card=card, day=datetime.fromisoformat(day).strftime("%A %Y-%m-%d"), state=state,
                            lines="\n".join(f"[{x['n']}] {x['time']} — {x['text']}" for x in lines))
        answer = None
        for attempt in range(3):
            text, meta = claude(prompt, system, effort=EFFORT)
            progress["calls"].append({"day": day, "kind": "day", **meta})
            try:
                answer = {int(e["n"]): [str(s) for s in e.get("sql") or []] for e in parse_json(text)["lines"]}
                if set(answer) == {x["n"] for x in lines}:
                    break
            except (ValueError, KeyError, TypeError):
                pass
            answer = None
        if answer is None:
            raise RuntimeError(f"{pid} {day}: no usable answer after 3 tries")
        for line in lines:
            sql = answer[line["n"]]
            results, error = run_line(app, writer, line, sql)
            tries = [{"sql": sql, "error": error}]
            for _ in range(RETRIES):
                if error is None:
                    break
                writer.set_now(app.utc_text(line["local"]))
                ask = AGAIN.format(card=card, state=app.state_text(writer), n=line["n"], time=f"{day} {line['time']}",
                                   text=line["text"], sql=json.dumps(sql, ensure_ascii=False), error=error)
                text, meta = claude(ask, system, effort=EFFORT)
                progress["calls"].append({"day": day, "kind": "again", "n": line["n"], **meta})
                try:
                    sql = [str(s) for s in parse_json(text).get("sql") or []]
                except (ValueError, AttributeError):
                    sql = []
                results, error = run_line(app, writer, line, sql)
                tries.append({"sql": sql, "error": error})
            append_jsonl(records, {"n": line["n"], "day": day, "time": line["time"], "text": line["text"],
                                   "sql": sql, "results": results, "error": error, "tries": tries})
        append_jsonl(states, {"day": day, "state": state})
        progress["done"].append(day)
        progress_path.write_text(json.dumps(progress, indent=1))
    if limit is not None and len(progress["done"]) < len(days):
        writer.set_now(app.utc_text(log[-1]["local"]))
        print(app.state_text(writer))
        return {"pid": pid, "partial": True, "lines": sum(1 for x in log if x["day"] in progress["done"]),
                "calls": len(progress["calls"]), "refused_lines": "-", "rows": {},
                "cost_usd": round(sum(c.get("cost_usd") or 0 for c in progress["calls"]), 2)}
    db = out / f"{pid}.db"
    counts = app.export(tables, db, app.utc_text(log[-1]["local"]))
    usage = [c.get("usage") or {} for c in progress["calls"]]
    meta = {"pid": pid, "model": MODEL, "lines": len(log), "days": len(days), "calls": len(progress["calls"]),
            "refused_lines": sum(1 for r in map(json.loads, records.read_text().splitlines()) if r["error"]),
            "last_line": log[-1]["local"].isoformat(), "zone": str(app.ZONE), "rows": counts,
            "input_tokens": sum(u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                                + u.get("cache_creation_input_tokens", 0) for u in usage),
            "cache_read_tokens": sum(u.get("cache_read_input_tokens", 0) for u in usage),
            "output_tokens": sum(u.get("output_tokens", 0) for u in usage),
            "cost_usd": round(sum(c.get("cost_usd") or 0 for c in progress["calls"]), 2)}
    meta_path.write_text(json.dumps(meta, indent=1) + "\n")
    shutil.rmtree(work, ignore_errors=True)
    return meta


def relied_on(pid: str) -> set[tuple[str, str]]:
    """The (day, time) of every log line some request of the user relies on."""
    out = set()
    for line in (REQUESTS / "request_set.jsonl").read_text().splitlines():
        request = json.loads(line)
        if request["pid"] == pid and not request["excluded"]:
            out |= {(stamp[:10], stamp[-5:]) for stamp in request["relies_on"]}
    return out


def check(app: Any, pid: str, out: Path, sample: int, new_only: bool = False) -> dict[str, Any]:
    """The lines of one converted log that requests rely on, and a sample of the rest, judged against what
    ran for them, and the app's code flags over every line. With new_only, a line the user's last check
    already judged keeps that verdict and is not judged again (its flag has a hand decision in fixes.jsonl);
    only the other lines are asked about."""
    records = [json.loads(x) for x in (out / "convert" / f"{pid}.jsonl").read_text().splitlines()]
    states = {r["day"]: r["state"] for r in map(json.loads, (out / "convert" / f"{pid}.days.jsonl")
                                                .read_text().splitlines())}
    relied = {r["n"] for r in records if (r["day"], r["time"]) in relied_on(pid)}
    drawn = {r["n"] for r in random.Random(f"check|{pid}").sample(records, min(sample, len(records)))}
    last = out / "convert" / f"{pid}.check.json"
    judged = {v["n"]: v for v in json.loads(last.read_text())["verdicts"]} if new_only and last.exists() else {}
    picked = [r for r in records if r["n"] in relied | drawn and r["n"] not in judged]
    chunks: list[list[dict[str, Any]]] = []
    for r in picked:  # a day's lines stay in one call, so its state is shown once
        if chunks and (r["day"] == chunks[-1][-1]["day"] or len(chunks[-1]) < CHECK_LINES):
            chunks[-1].append(r)
        else:
            chunks.append([r])
    verdicts, cost = [], 0.0
    for chunk in chunks:
        days = []
        for day in dict.fromkeys(r["day"] for r in chunk):
            lines = []
            for r in (r for r in chunk if r["day"] == day):
                ran = "\n".join(f"  {s}" for s in r["sql"]) or "  (nothing)"
                answer = f"refused: {r['error']}" if r["error"] else json.dumps(r["results"], ensure_ascii=False)
                lines.append(f"Line [{r['n']}] at {r['time']}: {r['text']}\nSQL that ran for it:\n{ran}\n"
                             f"The app's answer: {answer}")
            days.append(f"=== {day}\nWhat they had at the start of the day:\n{states[day]}\n\n" + "\n\n".join(lines))
        for _ in range(3):  # an answer that leaves out a line is asked again
            text, meta = claude(CHECK.format(card=card_text(pid), days="\n\n".join(days)),
                                app_texts(app)[1].format(app_title=app.TITLE), effort=EFFORT)
            cost += meta.get("cost_usd") or 0
            said = {v["n"]: v for v in parse_json(text)["items"]}
            missing = [r["n"] for r in chunk if r["n"] not in said]
            if not missing:
                break
        else:
            raise ValueError(f"{pid}: the check left out lines {missing} three times")
        verdicts += [said[r["n"]] for r in chunk]
    new = sorted(v["n"] for v in verdicts)
    verdicts = sorted([v for n, v in judged.items() if n in relied | drawn] + verdicts, key=lambda v: v["n"])
    unfixed = out / "convert" / f"{pid}.unfixed.db"
    converted = unfixed if unfixed.exists() else out / f"{pid}.db"
    code = [flag for name in ("placed_by_default", "rang_without_reminder") if hasattr(app, name)
            for flag in getattr(app, name)(converted, records)]
    before = {v["n"] for v in json.loads(last.read_text())["flagged"]} if new_only and last.exists() else set()
    result = {"pid": pid, "model": MODEL, "base": record_sha(out, pid), "relied_on": sorted(relied),
              "sample": sorted(drawn), "calls": len(chunks), "verdicts": verdicts, "code_flagged": code,
              "flagged": [v for v in verdicts if not v.get("ok")] + code, "new": new,
              "new_flagged": [v for v in verdicts if not v.get("ok") and v["n"] in new]
              + [c for c in code if c["n"] not in before], "cost_usd": round(cost, 2)}
    (out / "convert" / f"{pid}.check.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    return result


def record_sha(out: Path, pid: str) -> str:
    """The sha256 of a user's conversion record; a hand fix names the conversion it was written for."""
    return hashlib.sha256((out / "convert" / f"{pid}.jsonl").read_bytes()).hexdigest()


def apply_fixes(app: Any, pid: str, out: Path, fixes: list[dict[str, Any]]) -> dict[str, Any]:
    """A user's hand fixes on the database the conversion made (see --fix above)."""
    unfixed = out / "convert" / f"{pid}.unfixed.db"
    if not unfixed.exists():
        shutil.copy(out / f"{pid}.db", unfixed)
    base = record_sha(out, pid)
    log = {line["n"]: line for line in read_log(pid)}
    current = [f for f in fixes if f["base"] == base]
    todo = sorted(((datetime.fromisoformat(f["at"]) if f.get("at") else log[f["n"]]["local"], f)
                   for f in current if f["decision"] == "fix"), key=lambda pair: pair[0])
    work = out / "work" / f"{pid}.fix"
    shutil.rmtree(work, ignore_errors=True)
    writer = app.writer(unfixed, work, app.utc_text(log[max(log)]["local"]), local=False)
    applied = []
    for when, f in todo:
        results, error = run_line(app, writer, {"local": when}, f["sql"])
        if error:
            raise RuntimeError(f"{pid} [{f['n']}]: the fix was refused: {error}")
        applied.append({"n": f["n"], "at": when.isoformat(), "results": results})
    fixed = out / "convert" / f"{pid}.fixed.db"
    counts = app.export(writer.path, fixed, app.utc_text(log[max(log)]["local"]))
    shutil.rmtree(work, ignore_errors=True)
    if hasattr(app, "went_back") and (back := app.went_back(unfixed, fixed)):
        fixed.unlink()
        raise RuntimeError(f"{pid}: a fix ran before a later change of the task it changes, so the task's last "
                           f"change went back; give that fix the later time ('at'): {back}")
    os.replace(fixed, out / f"{pid}.db")
    result = {"pid": pid, "base": base, "applied": applied,
              "kept": [f["n"] for f in current if f["decision"] == "keep"],
              "stale": [f["n"] for f in fixes if f["base"] != base], "rows": counts}
    (out / "convert" / f"{pid}.fixes.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str)
                                                        + "\n")
    return result


def read_fixes(out: Path) -> dict[str, list[dict[str, Any]]]:
    """The hand fixes by user, each checked for the fields it needs."""
    by_user: dict[str, list[dict[str, Any]]] = {}
    path = out / FIXES
    for i, line in enumerate(path.read_text().splitlines() if path.exists() else [], 1):
        if not line.strip():
            continue
        fix = json.loads(line)
        need = {"pid", "n", "base", "problem", "decision", "reason"} | ({"sql"} if fix.get("decision") == "fix" else set())
        if fix.get("decision") not in ("fix", "keep") or need - fix.keys():
            raise ValueError(f"{path}:{i}: a fix needs {sorted(need)} and a decision of fix or keep")
        by_user.setdefault(fix["pid"], []).append(fix)
    return by_user


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", type=Path, required=True, help="the app's folder (with app.py)")
    ap.add_argument("--users", nargs="+", help="virtual users (default: every log)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--check", action="store_true", help="check converted logs instead of converting")
    ap.add_argument("--fix", action="store_true", help="apply the hand fixes (userdb/fixes.jsonl)")
    ap.add_argument("--sample", type=int, default=20)
    ap.add_argument("--new-only", action="store_true", help="with --check: judge only lines the last check did not")
    ap.add_argument("--days", type=int, help="a trial: only the first DAYS days, keeping the work files")
    ap.add_argument("--out", type=Path, help="write user databases here instead of the app's userdb/ (a trial)")
    args = ap.parse_args()
    app = load_app(args.app)
    os.environ["TZ"] = str(app.ZONE)  # SQLite's 'utc' modifier reads local times in the user's zone
    time.tzset()
    out = args.out or app.USERDB
    (out / "convert").mkdir(parents=True, exist_ok=True)
    users = args.users or sorted(p.stem for p in (USERS / "logs").glob("*.txt"))
    if args.check:
        users = [pid for pid in users if (out / "convert" / f"{pid}.meta.json").exists()]
    fixes = read_fixes(out) if args.fix else {}
    if args.fix:
        undecided: dict[str, Any] = {}  # every flagged line of a check on the current record needs a decision first
        for pid in users:
            path = out / "convert" / f"{pid}.check.json"
            if not path.exists():
                continue
            last_check, base = json.loads(path.read_text()), record_sha(out, pid)
            if last_check.get("base") != base:
                undecided[pid] = "checked on another conversion record: check again"
                continue
            decided = {f["n"] for f in fixes.get(pid, []) if f["base"] == base}
            if left := sorted({v["n"] for v in last_check["flagged"]} - decided):
                undecided[pid] = left
        if undecided:
            sys.exit(f"flagged lines without a hand decision in {FIXES}: {undecided}")
        users = [pid for pid in users if any(f["decision"] == "fix" for f in fixes.get(pid, []))
                 or (out / "convert" / f"{pid}.unfixed.db").exists()]  # a user with only "keep" stays as converted
    mode = "check" if args.check else "fix" if args.fix else "convert"
    job = {"check": lambda pid: check(app, pid, out, args.sample, args.new_only),
           "fix": lambda pid: apply_fixes(app, pid, out, fixes.get(pid, [])),
           "convert": lambda pid: convert(app, pid, out, args.days)}[mode]
    failed = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(job, pid): pid for pid in users}
        for future in as_completed(futures):
            pid = futures[future]
            try:
                r = future.result()
                if mode == "check":
                    print(f"[check] {pid}: {len(r['flagged']) - len(r['code_flagged'])}/{len(r['verdicts'])} flagged, "
                          f"{len(r['code_flagged'])} lines by code, {len(r['new_flagged'])} new flags "
                          f"({len(r['new'])} lines newly judged), ${r['cost_usd']}", flush=True)
                elif mode == "fix":
                    print(f"[fix] {pid}: applied {len(r['applied'])}, kept {len(r['kept'])}, "
                          f"written for another conversion {r['stale']}", flush=True)
                else:
                    print(f"[convert] {pid}: {r['lines']} lines, {r['calls']} calls, refused {r['refused_lines']}, "
                          f"tasks {r['rows'].get('tasks')}, ${r['cost_usd']}", flush=True)
            except Exception as e:  # noqa: BLE001 — one user's failure does not stop the others
                failed.append(pid)
                print(f"[{mode}] {pid}: FAILED {e}", flush=True)
    if failed:
        print("failed:", " ".join(failed))
        sys.exit(1)


if __name__ == "__main__":
    main()
