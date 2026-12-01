"""Step 4 of the app builder for an app built from user stories (README.md §단계 4; ../../../REQUIREMENTS.md
§논문 서술, the two-processes line and the new-app line): each story tested on what step 3 deployed, with acceptance
criteria written from the story alone. The extension and its stories are story_writer.py's app.json.

    4a  criteria   a call that sees one story and what the app is for, never the state spec or the app, writes the
                   story's Given–When–Then acceptance criteria (one to three): Given, the start in words (the user's
                   data, and other users' when the story concerns them); When, the request the user's agent gets;
                   Then, a short value the agent must answer, or a question about the app's data with its answer
                   before and after. Every request is made at one moment (app.json's criteria_now, else the hour the
                   criteria are written): the call gets it with the week's calendar, Given begins with it, and code
                   checks that each weekday and relative day ("yesterday") names one of the criterion's dates; a
                   story whose dates disagree is written again, at most twice (on 2026-11-27 a writer that knew no
                   weekday put "Tuesday's lunch" on a Wednesday, and the test failed though the app was right).
    4r  review     the developer (the developer's seat, a coding agent in the experiments) reviews them against the
                   stories and the answers it gave in step 1: keep, change or drop each, with why. A criterion that
                   step 1's findings found at fault (story_writer.py findings) is reviewed once more, with the
                   answers that say why.
    4t  tests      a call that sees the state spec, the tables and one criterion turns it into test code: Given as
                   statements (each user's through the agent interface, the app's own writes as the app), each at
                   its time; the clock at Given's moment; the question as one SELECT with its before and after
                   values, and whether they compare exactly or by meaning (words a person writes freely, which the
                   agent may keep in other words). Each test is tried on a
                   copy (Given runs, the SELECT gives the before value) and written again with what failed, at most
                   twice; a test that still fails is kept as unusable, with why. A test is written again when its
                   criterion changed or the state spec it was written for did.
    4b  run        each criterion on a fresh copy of the app: Given, then the user's agent solves When through our
                   server (test_agent.py, the agent a port's step 4 uses), then Then: the SELECT after the agent, or
                   the agent's answer, compared by code, and read by a call only when code cannot read it (an answer,
                   or a value the check compares by meaning: on 2026-11-27 a letter-for-letter comparison failed a
                   note the agent had kept in its own words). A story passes when every criterion it kept passes.
    4e  triage     a failed criterion: the statements the agent committed run again without it on a fresh copy;
                   when Then passes then, the failure was the run's (no call). Else a call that wrote neither the
                   app, the criteria nor the tests names the cause and the step it goes back to (BACK_TO). What the
                   step gets: a translation cause carries the situation (the rows Given left in the tables involved,
                   the agent's statements, its user and time) that step 2's example writer turns into an example of
                   the rule (rule_checker.py story-examples), and not the outcome, since this call has read the
                   translation; a server- or device-code cause carries the functions involved, which step 3 shows
                   and records when it deploys (deploy.py findings).

The app on a copy. Every copy is made from one template built at the start of a command, as step 3 builds the app:
a new app's tables made from the state spec (pg.emit create=True); an extension of a port over the port's database
(app.json's deploy template on its cluster, or the setup SQL on a throwaway server) with pg.emit create=False. Its
state spec, translated rules and state documentation are step 3's latest run (schema.md, rules.compiled.json,
agent_description.md). A device that follows a runtime table is stood in for by one that applies every change: the
tests test stories, not a device. The server side of the minimal code library is the one step 3 deploys (app.json's
deploy.bodies, ../exoapp/server_worker.py): after the agent (and after the agent's committed statements in 4e's
replay), every queue row they added is run as the deployed server's worker runs it after a COMMIT
(runtime_tester.drain_queues), before Then is read; the rows Given's steps added are held out of its reach
(hold_given), since Given describes a state, and the media files its rows name are not on the server's disk. What
runs on a copy is dropped with it.

What a step-4 run keeps (runs.py), <version> then: .criteria.jsonl (each criterion with who wrote it and the
developer's review), .tests.jsonl (each test with its trial), .story_results.jsonl (each run of a criterion: Given's
outcomes, everything the agent sent and committed, its answer, the values, the verdict), .story_triage.jsonl, and
calls.jsonl and story.prompts.jsonl (every call and each prompt once).

    python3 -I story_tester.py APP_JSON criteria [--only STORY,...] [--force]
    python3 -I story_tester.py APP_JSON review
    python3 -I story_tester.py APP_JSON tests  (--dsn DSN | --casablanca | --deployed) [--only CRITERION,...] [--force]
    python3 -I story_tester.py APP_JSON run    (--dsn DSN | --casablanca | --deployed) [--only ...] [--workers 4]
    python3 -I story_tester.py APP_JSON triage (--dsn DSN | --casablanca | --deployed) [--only ...]
    python3 -I story_tester.py APP_JSON all    (--dsn DSN | --casablanca | --deployed)
(--casablanca: a throwaway postgres:16 there, rule_checker.casablanca_pg; --deployed: app.json deploy's cluster and,
for an extension of a port, its template, as step 3 and a port's twin run use them; tests, run and triage need psycopg.)
"""
from __future__ import annotations

import argparse
import contextlib
import dataclasses
import datetime as dt
import decimal
import json
import re
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
sys.path[:0] = [str(SHARED), str(HERE)]  # python -I leaves the script's folder off sys.path
import runs  # noqa: E402
import runtime_tester as RT  # noqa: E402
import story_writer as SW  # noqa: E402
import test_agent  # noqa: E402
from exoapp import llmcalls, pg  # noqa: E402
from exoapp import schema as S  # noqa: E402

MAX_CRITERIA = 3  # per story
CRITERIA_TRIES = 3  # a story's criteria are written at most this many times while their dates disagree
REVIEW_BATCH = 10  # stories per review call
TEST_TRIES = 3  # a test is written at most this many times
DEVICE_WAIT = 10.0  # seconds a COMMIT waits for the stand-in device, which answers at once
MAX_ROWS = 200  # per table, in the rows a translation finding hands step 2 (as runtime_tester's draft examples)
CONTROL = ("BEGIN", "START", "COMMIT", "END", "ROLLBACK", "ABORT")  # a step-2 example's runner makes the transaction

CRITERIA_SYSTEM = """You write acceptance criteria for one user story of an app, as a tester who knows the story and \
what the app is for, and nothing of how the app keeps its data.

Write the criteria in the Given–When–Then form. Given is where the user starts, in words: the data the user has in \
the app, with concrete values (names, numbers, dates and times), and, when the story is about other users, their \
data too. When is the request the user makes to their agent, in their own words, as one message. Then is what must \
come out, one of two kinds: {"kind": "answer", "value": "<the short value the agent must give: a number with its \
unit, a name, a date, yes or no, or a short list>"} when the user asks something, or {"kind": "check", "question": \
"<a question about the user's data in the app that the request changes the answer to>", "before": "<its answer \
before the request>", "after": "<its answer after>"} when the user asks for a change. Then follows from Given and \
When alone.

Every request is made at the moment below. Given begins with that moment, word for word as below, and every date in \
Given and When is on or before it. A weekday ("Tuesday's lunch") or a relative day ("yesterday", "last night", "this \
morning") names the day the calendar below gives it, and Given gives that day's date too.

Write as many criteria as the story needs, at least one and at most three, each testing a different part of the \
story. Never name tables, columns, screens or code: you do not know how the app keeps its data.

Answer one JSON object and nothing else: {"criteria": [{"given": "...", "when": "...", "then": {...}}, ...]}"""

# An app whose developers read Korean (app.json "language": "ko"): the same call, writing the criteria in Korean, with
# the moment and the calendar in Korean (moment_sentence, calendar) and Korean examples of a weekday and a relative day.
CRITERIA_SYSTEM_KO = (CRITERIA_SYSTEM
                      .replace('A weekday ("Tuesday\'s lunch") or a relative day ("yesterday", "last night", "this \
morning")', 'A weekday ("화요일 점심") or a relative day ("어제", "어젯밤", "오늘 아침")')
                      .replace("\n\nAnswer one JSON object", "\n\nWrite in natural Korean: the developers who read the "
                               "criteria read Korean. Given, When, and Then's value, question, before and after are "
                               "Korean; the JSON keys and Then's kind stay as below. Write a date as the calendar "
                               "below does (2026년 11월 25일 수요일, or 11월 25일).\n\nAnswer one JSON object"))

REVIEW_SYSTEM = """You are the developer of an app. You gave the user stories below, and in building the app you \
answered the questions they left open (your answers are below). A tester wrote acceptance criteria for your stories \
without seeing the app. Review each criterion as the app's developer: does it test what the story asks, and does its \
Then follow from its Given and When as your app should behave? Keep it, change it (give the whole new criterion), or \
drop it (when it tests something none of your stories asks for). Change a criterion only where the story or your \
answers decide it. Keep Given's first sentence, the moment of the request, as it is, and every weekday and relative \
day agreeing with the criterion's dates.

Answer one JSON object and nothing else: {"reviews": [{"id": "<criterion id>", "verdict": "keep" | "change" | \
"drop", "why": "<one sentence>", "criterion": {"given", "when", "then"} (with change only)}, ...]}, one review for \
every criterion."""

TESTS_SYSTEM = """You turn acceptance criteria of an app into test code that runs on a copy of the app's database. \
The app is built with state-centric development: its state spec (below) describes every table, with each table's \
access (who reads and writes which rows), triggers (what the app does with a write) and state constraints (checked \
when a transaction commits). The tables, as PostgreSQL holds them under the names users' statements use, are below \
too.

For one criterion, write:
- "user": the id of the user who makes the request (an app user id: {users}).
- "now": when the request is made, as ISO 8601 with its offset: the moment Given's first sentence gives \
("Today is …, and it is …"), read in the app's time zone, {zone}; when Given has no such sentence, a moment its \
dates and words fit. The app's clock stops there.
- "given": the steps that make Given's state, in order, each {{"as": "<user id>" | "app", "at": "<ISO 8601 time> or \
null", "sql": ["<statement>", ...]}}. A user's statements go through the app's access rules as that user, and the \
app's triggers fill what the app fills (ids, owners, times: give the clock with "at" where a time matters). Write \
what a user could write as that user, and another user's rows as that user. "app" runs as the app itself, past the \
access rules, and with no user: its triggers still run, so a trigger that fills a column with the user (me()) leaves \
it empty there. Use it only for what no user writes (a column only the app sets, data the app makes), and give every \
column the app would fill. Every state constraint is checked when a step's statements commit.
- "check": for a Then of kind "check", {{"sql": "<one SELECT that returns one row and one column answering the \
question>", "before": <the value it returns before the request>, "after": <the value after>, "match": "exact" | \
"meaning"}}, values as JSON (a number, a string, true or false, or null); give a list or a set as one string in a \
fixed order (string_agg with ORDER BY) and a time or date as text in a fixed format (to_char). "match" is "exact" \
for a value the app keeps in a fixed form (a number, a date or time, yes or no, one of a fixed set of options, a \
list of items) and "meaning" for words a person or the agent writes freely (a note, a reason, a place the user \
named), which may be kept in other words; for "meaning", before and after say what the value must say. The SELECT \
reads every row, past the access rules. For a Then of kind "answer", "check": null.

Use the tables' names as users' statements do (<prefix>.<table>), and make Given exactly as the criterion says, \
nothing the criterion does not ask for. Answer one JSON object and nothing else: {{"user", "now", "given", \
"check"}}."""

ANSWER_SYSTEM = """You read an agent's answer to a user's request and say whether it gives an expected value. The \
answer gives the value when a reader would take that value from it as the answer to the request: the same number \
(units and rounding as a person would read them), the same name or date, the same items. Answer one JSON object and \
nothing else: {"gives": true | false, "read": "<the value the answer gives, in a few words>"}"""

VALUE_SYSTEM = """You read a value an app keeps and say whether it says what an expected value says; both answer the \
question given. The value says it when a reader would take the expected value from it as the answer to the question: \
the same thing in other words, other spelling or punctuation, or with more detail that does not change it. A \
different thing does not, and nor does nothing where something is expected. Answer one JSON object and nothing else: \
{"says": true | false, "read": "<what the value says, in a few words>"}"""

TRIAGE_SYSTEM = """You find what to fix after a test of an app built from user stories failed. The app was built with \
state-centric development: a state spec describes its tables and their state rules (access sentences A, triggers T \
and state constraints S, each translated into SQL), and a user's agent acts by sending SQL statements as the user. \
For one acceptance criterion of a story, a test made Given's state on a copy of the app, the user's agent solved \
When, and Then did not come out. Where the test could be repeated, the statements the agent committed were run again \
without it, and Then still did not come out, so the failure is not the run's.

Name the cause, one of:
- "criterion": the criterion does not test what the story asks, or its Then does not follow from its Given and When.
- "test": the test code does not make the criterion's Given, or its check does not ask the criterion's question (a \
wrong row, value, user or time; a SELECT that reads the wrong thing; before or after values that are not Then's).
- "agent": the request, the state spec and the documentation tell how to do it, the app would take the statements \
that do it, but the agent planned wrongly (it misread the request or the documentation, chose other rows or values, \
left a step out or stopped early, or did not recover from a refusal it could have recovered from).
- "sentence": the state spec does not serve the story: the state the story needs is missing, a rule refuses what \
the story needs, or a sentence says something the story does not want (the agent cannot do more than the state spec \
allows).
- "translation": a sentence says what the story needs, but its translated SQL does not do what the sentence says.
- "server_code" or "device_code": what went wrong is what a server-side or device-side function of the minimal code \
library writes.

Answer one JSON object and nothing else: {"cause": "<one of the seven>", "rules": ["<rule id>", ...], "why": "<one \
or two sentences naming the evidence>"}. rules names the state rules involved (empty for "criterion", "test" and \
"agent")."""

CAUSES = ("criterion", "test", "agent", "sentence", "translation", "server_code", "device_code")
BACK_TO = {
    "run": "the run: the failure came from the run, not from the app: a model call of the agent failed, or, replayed "
           "without the agent, the statements it committed pass (statements it did not commit, a device or a worker "
           "that answered otherwise); run the criterion again",
    "criterion": "step 4 (4a and the developer's review): the criterion does not test what the story asks",
    "test": "step 4 (4t): the test code does not make the criterion's Given or ask its question",
    "agent": "nothing to fix in the app: the agent planned wrongly though the request and the documentation tell how "
             "(counted and reported, as for a port; REQUIREMENTS.md §논문 서술, the two-processes line)",
    "sentence": "step 1: the state spec does not serve the story",
    "translation": "step 2: the translation does not do what its sentence says (its rule ids go back to step 2)",
    "server_code": "step 3: the server-side function of the minimal code library",
    "device_code": "step 3: the device-side function of the minimal code library",
}


# ── the extension, its files and calls ───────────────────────────────────────────────────────────────────────────
@dataclass
class Deployed:
    """What step 3 deployed: the state spec, the translated rules and the state documentation."""
    schema_path: Path
    rules_path: Path
    documentation: str
    run: str | None = None

    @property
    def schema(self) -> S.StateSchema:
        return S.load(self.schema_path)

    @property
    def rules(self) -> pg.Rules:
        return pg.load_rules(self.rules_path)


def deployed(ext: SW.Extension) -> Deployed:
    three = runs.latest(ext.cfg.name, ext.cfg.version, "step3")
    if three is None or not (three / "agent_description.md").exists():
        raise SystemExit(f"{ext.cfg.name} {ext.cfg.version}: step 3 has not deployed the app (deploy.py up): step 4 "
                         "tests what step 3 deployed")
    return Deployed(three / "schema.md", three / "rules.compiled.json",
                    (three / "agent_description.md").read_text(encoding="utf-8"), three.name)


class Calls:
    """The run's call log and prompt log."""

    def __init__(self, run: runs.Run):
        self.path = run.file("calls.jsonl")
        self.prompts = llmcalls.PromptLog(run.file("story.prompts.jsonl"))
        self._lock = threading.Lock()

    def add(self, step: str, key: str, answer: llmcalls.Answer | None = None, *, prompt: str | None = None,
            system: str | None = None, meta: dict[str, Any] | None = None, error: str | None = None) -> None:
        if answer is not None:
            meta, error = answer.meta, answer.error
        row = {"step": step, "key": key, "error": error,
               **{k: (meta or {}).get(k) for k in ("model", "effort", "cost_usd", "seconds", "usage", "commit",
                                                    "claude_version")}}
        with self._lock:
            if prompt is not None:
                row["prompt_sha256"] = self.prompts.add(prompt)
            if system is not None:
                row["system_sha256"] = self.prompts.add(system)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


def file_of(ext: SW.Extension, suffix: str) -> Path:
    return ext.cfg.file(suffix)


def meta_of(answer: llmcalls.Answer) -> dict[str, Any]:
    return {k: answer.meta.get(k) for k in ("model", "effort", "cost_usd")}


# ── 4a: criteria from each story alone ───────────────────────────────────────────────────────────────────────────
def valid_then(then: Any) -> bool:
    if not isinstance(then, dict):
        return False
    if then.get("kind") == "answer":
        return isinstance(then.get("value"), (str, int, float)) and str(then["value"]).strip() != ""
    if then.get("kind") == "check":
        return all(isinstance(then.get(k), (str, int, float)) for k in ("question", "before", "after"))
    return False


def valid_criterion(c: Any) -> bool:
    return (isinstance(c, dict) and all(isinstance(c.get(k), str) and c[k].strip() for k in ("given", "when"))
            and valid_then(c.get("then")))


_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MOMENT = re.compile(r"^Today is (?P<wd>[A-Z][a-z]+day), (?P<d>\d{1,2}) (?P<mo>[A-Z][a-z]+) (?P<y>\d{4}), and it is "
                     r"(?P<h>\d{1,2})(?::(?P<mi>\d{2}))? (?P<ap>am|pm)\.\s*", re.IGNORECASE)
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DAY_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(_MONTHS) + r")\b(?:,?\s+(\d{4}))?")
_MONTH_DAY = re.compile(r"\b(" + "|".join(_MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?")
# a weekday that names one day ("Tuesday's lunch", "on Tuesday"), not a recurring one ("every Tuesday", "Tuesdays")
_WEEKDAY = re.compile(r"(?<!every )\b(" + "|".join(_WEEKDAYS) + r")(?!s\b)\b")
_RELATIVE = {"yesterday": 1, "last night": 1, "today": 0, "this morning": 0, "this afternoon": 0, "this evening": 0,
             "tonight": 0}
# The same in Korean (an app.json "language": "ko"): "오늘은 2026년 11월 27일 금요일이고, 지금은 저녁 8시입니다.", dates
# as 2026년 11월 25일 or 11월 25일, a weekday that names one day ("화요일 점심", not "매주 화요일" or "화요일마다"), and the
# relative days. Korean words are matched as they stand: a particle follows them with no space ("어제의").
_WEEKDAYS_KO = ("월", "화", "수", "목", "금", "토", "일")
_PARTS_KO = {"새벽": "am", "오전": "am", "아침": "am", "낮": "noon", "오후": "pm", "저녁": "pm", "밤": "pm"}
_MOMENT_KO = re.compile(r"^오늘은 (?P<y>\d{4})년 (?P<mo>\d{1,2})월 (?P<d>\d{1,2})일 (?P<wd>[월화수목금토일])요일이고, 지금은 "
                        r"(?P<ap>" + "|".join(_PARTS_KO) + r") (?P<h>\d{1,2})시(?: (?P<mi>\d{1,2})분)?입니다\.\s*")
_YMD_KO = re.compile(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일")
_MD_KO = re.compile(r"(?<![\d년])(?<!년 )(\d{1,2})월\s*(\d{1,2})일")
_WEEKDAY_KO = re.compile(r"(?<!매주 )(?<!매주)([월화수목금토일])요일(?!마다)")
_RELATIVE_KO = {"어제": 1, "어젯밤": 1, "지난밤": 1, "그저께": 2, "그제": 2, "오늘": 0}


def criteria_moment(ext: SW.Extension) -> dt.datetime:
    """The moment step 4's criteria make every request, as a wall time the tests read in the app's time zone:
    app.json's criteria_now (ISO 8601), else the hour when the criteria are written."""
    raw = json.loads(ext.path.read_text(encoding="utf-8")).get("criteria_now")
    at = dt.datetime.fromisoformat(raw) if raw else dt.datetime.now().replace(minute=0)
    return at.replace(tzinfo=None, second=0, microsecond=0)


def language_of(ext: SW.Extension) -> str:
    """The language step 4's criteria are written in: app.json's language (port.Config.language)."""
    return ext.cfg.language


def criteria_system(language: str = "en") -> str:
    return CRITERIA_SYSTEM_KO if language == "ko" else CRITERIA_SYSTEM


def _korean_clock(m: dt.datetime) -> str:
    """저녁 8시, 오전 9시 30분, 밤 12시 (midnight): the part of the day, then the hour on a 12-hour clock."""
    h = m.hour
    part = "밤" if h == 0 else "새벽" if h < 6 else "오전" if h < 12 else "낮" if h == 12 else "오후" if h < 18 else "저녁" if h < 22 else "밤"
    return f"{part} {h % 12 or 12}시" + (f" {m.minute}분" if m.minute else "")


def moment_sentence(m: dt.datetime, language: str = "en") -> str:
    if language == "ko":
        return (f"오늘은 {m.year}년 {m.month}월 {m.day}일 {_WEEKDAYS_KO[m.weekday()]}요일이고, 지금은 "
                f"{_korean_clock(m)}입니다.")
    clock = f"{m.hour % 12 or 12}{'' if m.minute == 0 else f':{m.minute:02d}'} {'am' if m.hour < 12 else 'pm'}"
    return f"Today is {_WEEKDAYS[m.weekday()]}, {m.day} {_MONTHS[m.month - 1]} {m.year}, and it is {clock}."


def _moment_ko(given: str) -> dt.datetime | None:
    m = _MOMENT_KO.match(given.strip())
    if m is None:
        return None
    h, part = int(m["h"]), _PARTS_KO[m["ap"]]
    if part == "am":
        hour = h % 12  # 오전 12시, 새벽 12시: midnight
    elif part == "noon":
        hour = 12 if h == 12 else h + 12  # 낮 12시 is noon, 낮 1시 is 13:00
    else:
        hour = 0 if (h == 12 and m["ap"] == "밤") else 12 if h == 12 else h + 12  # 밤 12시: midnight
    with contextlib.suppress(ValueError):
        at = dt.datetime(int(m["y"]), int(m["mo"]), int(m["d"]), hour, int(m["mi"] or 0))
        return at if _WEEKDAYS_KO[at.weekday()] == m["wd"] else None
    return None


def moment_of(given: str) -> dt.datetime | None:
    """The moment Given's first sentence gives, or None when it has none (a criterion written before 4a gave one).
    The sentence is moment_sentence's, in English or in Korean."""
    m = _MOMENT.match(given.strip())
    if m is None or m["mo"].capitalize() not in _MONTHS:
        return _moment_ko(given)
    hour = int(m["h"]) % 12 + (12 if m["ap"].lower() == "pm" else 0)
    with contextlib.suppress(ValueError):
        return dt.datetime(int(m["y"]), _MONTHS.index(m["mo"].capitalize()) + 1, int(m["d"]), hour, int(m["mi"] or 0))
    return None


def without_moment(given: str) -> str:
    """Given without its first sentence's moment (English or Korean)."""
    text = given.strip()
    return _MOMENT_KO.sub("", _MOMENT.sub("", text, count=1), count=1)


def with_moment(given: str, m: dt.datetime, language: str = "en") -> str:
    """Given that begins with the moment's sentence: a sentence for another moment is replaced, a missing one put
    first."""
    return f"{moment_sentence(m, language)} {without_moment(given)}".strip()


def calendar(m: dt.datetime, days: int = 7, language: str = "en") -> str:
    out = []
    for n in range(days):
        d = (m - dt.timedelta(days=n)).date()
        if language == "ko":
            tag = " (오늘)" if n == 0 else " (어제)" if n == 1 else ""
            out.append(f"{d.year}년 {d.month}월 {d.day}일 {_WEEKDAYS_KO[d.weekday()]}요일{tag}")
            continue
        tag = " (today)" if n == 0 else " (yesterday)" if n == 1 else ""
        out.append(f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]} {d.year}{tag}")
    return ", ".join(out)


def _a_date(day: int, month: str | int, year: str, m: dt.datetime) -> set[dt.date]:
    """A date the text gives by its day and month (a month's name, or its number in Korean)."""
    number = month if isinstance(month, int) else _MONTHS.index(month) + 1
    try:
        if year:
            return {dt.date(int(year), number, day)}
        d = dt.date(m.year, number, day)
        return {d if d <= m.date() else d.replace(year=m.year - 1)}
    except ValueError:
        return set()


def dates_in(text: str, m: dt.datetime) -> set[dt.date]:
    """The calendar dates a criterion's text gives (2026-11-25, 25 November 2026, November 25th); a date without
    its year is the latest one on or before the moment."""
    found: set[dt.date] = set()
    for y, mo, d in _ISO_DATE.findall(text):
        with contextlib.suppress(ValueError):
            found.add(dt.date(int(y), int(mo), int(d)))
    for d, mo, y in _DAY_MONTH.findall(text):
        found |= _a_date(int(d), mo, y, m)
    for mo, d, y in _MONTH_DAY.findall(text):
        found |= _a_date(int(d), mo, y, m)
    for y, mo, d in _YMD_KO.findall(text):
        found |= _a_date(int(d), int(mo), y, m)
    for mo, d in _MD_KO.findall(text):
        found |= _a_date(int(d), int(mo), "", m)
    return found


def date_problems(c: dict[str, Any], m: dt.datetime) -> list[str]:
    """Where a criterion's weekdays and relative days disagree with its dates at the moment m: a weekday when none of
    its dates in the week up to m falls on it, or "yesterday" or "this morning" when it gives dates but not that
    day's. A criterion that gives no date cannot disagree."""
    text = without_moment(c["given"]) + "\n" + c["when"]
    dates = dates_in(text, m)
    if not dates:
        return []
    week = {(m - dt.timedelta(days=n)).date() for n in range(7)}
    listed = ", ".join(f"{d.isoformat()} ({_WEEKDAYS[d.weekday()]})" for d in sorted(dates))
    problems = [f"{wd} is none of the criterion's dates: {listed}" for wd in dict.fromkeys(_WEEKDAY.findall(text))
                if not any(_WEEKDAYS[d.weekday()] == wd for d in dates & week)]
    low = text.lower()
    for word, back in _RELATIVE.items():
        day = m.date() - dt.timedelta(days=back)
        if re.search(rf"\b{word}\b", low) and day not in dates:
            problems.append(f'"{word}" is {day.isoformat()}, which is none of the criterion\'s dates: {listed}')
    if _HANGUL.search(text):
        problems += [f"{wd}요일 is none of the criterion's dates: {listed}"
                     for wd in dict.fromkeys(_WEEKDAY_KO.findall(text))
                     if not any(_WEEKDAYS_KO[d.weekday()] == wd for d in dates & week)]
        for word, back in _RELATIVE_KO.items():
            day = m.date() - dt.timedelta(days=back)
            if word in _relative_words_ko(text) and day not in dates:
                problems.append(f'"{word}" is {day.isoformat()}, which is none of the criterion\'s dates: {listed}')
    return problems


_HANGUL = re.compile(r"[\uac00-\ud7a3]")


def _relative_words_ko(text: str) -> set[str]:
    """The Korean relative days a text uses (어제 and 어젯밤 are two words: 어젯밤 does not hold 어제)."""
    return {word for word in _RELATIVE_KO if word in text}


def criteria_prompt(ext: SW.Extension, story: SW.Story, moment: dt.datetime,
                    problems: list[str] | None = None) -> str:
    lang = language_of(ext)
    parts = [f"The app: {ext.cfg.title}, {ext.cfg.what}.", f"The user story ({story.id}):\n{story.text}",
             f"The moment of every request: {moment_sentence(moment, lang)}\nThe calendar: "
             f"{calendar(moment, language=lang)}"]
    if problems:
        parts.append("An earlier answer's dates disagreed; write the criteria again so that they agree:\n"
                     + "\n".join(f"- {p}" for p in problems))
    return "\n\n".join(parts)


def write_criteria(ext: SW.Extension, calls: Calls, *, call: llmcalls.Call = llmcalls.claude_uncached,
                   only: set[str] | None = None, force: bool = False, workers: int = 6) -> dict[str, Any]:
    """Each story's criteria from the story alone (one uncached call per story: no two share a prompt), all made at
    one moment (criteria_moment). A story whose answer holds no valid criterion, or a criterion whose dates disagree
    (date_problems), is written again with what was wrong, at most CRITERIA_TRIES times; after the last, a criterion
    whose dates still disagree is left out."""
    path = file_of(ext, ".criteria.jsonl")
    kept = read_jsonl(path)
    stories = ext.stories()
    due = [s for s in stories if (only is None or s.id in only)
           and (force or not any(c["story"] == s.id for c in kept))]
    effort = llmcalls.EFFORT["story_criteria"]
    moment = criteria_moment(ext)
    lang, system = language_of(ext), criteria_system(language_of(ext))
    by_story: dict[str, list[dict[str, Any]]] = {}
    failed: list[str] = []
    problems_of: dict[str, list[str]] = {}
    rewritten: set[str] = set()
    left_out: list[str] = []
    todo = list(due)
    for attempt in range(CRITERIA_TRIES):
        if not todo:
            break
        last = attempt + 1 == CRITERIA_TRIES
        jobs = [llmcalls.Job(s.id, criteria_prompt(ext, s, moment, problems_of.get(s.id)), system, effort)
                for s in todo]
        answers = llmcalls.run_all(jobs, call=call, workers=workers)
        again = []
        for s, job, a in zip(todo, jobs, answers):
            calls.add("criteria", s.id, a, prompt=job.prompt, system=system)
            got = None
            if a.error is None:
                try:
                    got = llmcalls.parse_json(a.text)
                except Exception:  # noqa: BLE001
                    got = None
            written = [c for c in (got or {}).get("criteria", []) if valid_criterion(c)][:MAX_CRITERIA] \
                if isinstance(got, dict) else []
            rows = [{"given": with_moment(c["given"], moment, lang), "when": c["when"].strip(), "then": c["then"]}
                    for c in written]
            bad = [date_problems(r, moment) for r in rows]
            if (not rows or any(bad)) and not last:
                problems_of[s.id] = ([p for ps in bad for p in ps] if rows
                                     else ["the answer held no valid criterion"])
                rewritten.add(s.id)
                again.append(s)
                continue
            left_out += [f"{s.id}: {'; '.join(ps)}" for ps in bad if ps]
            rows = [r for r, ps in zip(rows, bad) if not ps]
            if not rows:
                failed.append(s.id)
                continue
            by_story[s.id] = [{"id": f"{s.id}.c{n}", "story": s.id, **r, "written_by": meta_of(a)}
                              for n, r in enumerate(rows, 1)]
        todo = again
    out = [c for c in kept if c["story"] not in by_story]
    for s in stories:
        out += by_story.get(s.id, [])
    order = {s.id: i for i, s in enumerate(stories)}
    out.sort(key=lambda c: (order.get(c["story"], 1 << 30), c["id"]))
    write_jsonl(path, out)
    summary = {"stories": len(due), "criteria": sum(len(v) for v in by_story.values()), "failed": failed,
               "rewritten": sorted(rewritten), "left_out_for_dates": left_out}
    print(json.dumps(summary), flush=True)
    return summary


# ── 4r: the developer's review ───────────────────────────────────────────────────────────────────────────────────
def developer_answers(ext: SW.Extension) -> str:
    path = ext.cfg.file(".answers.md")  # step 1's latest
    return path.read_text(encoding="utf-8") if path.exists() else "(no questions were asked)"


def review_prompt(ext: SW.Extension, stories: list[SW.Story], criteria: list[dict[str, Any]], answers: str) -> str:
    shown = [{k: c[k] for k in ("id", "story", "given", "when", "then")} for c in criteria]
    return (f"The app: {ext.cfg.title}, {ext.cfg.what}.\n\n# Your user stories\n{SW.stories_text(stories)}\n"
            f"# Your answers to the questions they left open\n{answers}\n\n# The criteria\n"
            + "\n".join(json.dumps(c, ensure_ascii=False) for c in shown))


def faulted_criteria(ext: SW.Extension) -> tuple[str | None, set[str]]:
    """The criteria that step 1's latest findings found at fault (story_writer.findings: the developer judged that
    the criterion, not the state spec, was wrong), and the step-4 run those findings came from."""
    one = runs.latest(ext.cfg.name, ext.cfg.version, "step1")
    path = one / f"{ext.cfg.version}.findings.json" if one is not None else None
    if path is None or not path.exists():
        return None, set()
    got = json.loads(path.read_text(encoding="utf-8"))
    return got.get("step4_run"), {str(i["id"]) for i in got.get("items", []) if i.get("to") == "criterion"}


def review(ext: SW.Extension, calls: Calls, *, call: llmcalls.Call = llmcalls.claude, workers: int = 6
           ) -> dict[str, Any]:
    """The developer's review of every criterion not yet reviewed, ten stories to a call, and once more of each
    criterion step 1's findings found at fault (its answers, which the review reads, say why)."""
    path = file_of(ext, ".criteria.jsonl")
    crit = read_jsonl(path)
    stories = {s.id: s for s in ext.stories()}
    again_run, at_fault = faulted_criteria(ext)
    again = {c["id"] for c in crit if c["id"] in at_fault and "review" in c
             and c["review"].get("again_for") != again_run}
    todo = [c for c in crit if "review" not in c or c["id"] in again]
    groups: list[list[str]] = []
    for sid in dict.fromkeys(c["story"] for c in todo):
        if not groups or len(groups[-1]) >= REVIEW_BATCH:
            groups.append([])
        groups[-1].append(sid)
    answers = developer_answers(ext)
    effort = "high"
    jobs = [llmcalls.Job(n, review_prompt(ext, [stories[s] for s in g if s in stories],
                                          [c for c in todo if c["story"] in g], answers), REVIEW_SYSTEM, effort)
            for n, g in enumerate(groups)]
    results = llmcalls.run_all(jobs, call=call, workers=workers)
    by_id = {c["id"]: c for c in crit}
    redone: set[str] = set()
    for job, a in zip(jobs, results):
        calls.add("review", str(job.key), a, prompt=job.prompt, system=REVIEW_SYSTEM)
        try:
            got = llmcalls.parse_json(a.text) if a.error is None else None
        except Exception:  # noqa: BLE001
            got = None
        reviews = got.get("reviews", []) if isinstance(got, dict) else []
        for r in reviews:
            c = by_id.get(str(r.get("id")))
            if c is None or ("review" in c and c["id"] not in again - redone) \
                    or r.get("verdict") not in ("keep", "change", "drop"):
                continue
            if r["verdict"] == "change":
                new = r.get("criterion")
                if not valid_criterion(new):
                    continue
                moment = moment_of(c["given"])
                given = with_moment(new["given"], moment, language_of(ext)) if moment else new["given"].strip()
                if moment and date_problems({"given": given, "when": new["when"]}, moment):
                    continue  # a change whose dates disagree is not taken: the criterion stays to be reviewed
                c["written"] = {k: c[k] for k in ("given", "when", "then")}
                c.update(given=given, when=new["when"].strip(), then=new["then"])
            c["review"] = {"verdict": r["verdict"], "why": str(r.get("why", "")), "by": meta_of(a)}
            if c["id"] in again:  # reviewed once more for step 1's findings: not again for the same ones
                c["review"]["again_for"] = again_run
                redone.add(c["id"])
    unread = [c["id"] for c in crit if "review" not in c] + sorted(again - redone)
    write_jsonl(path, crit)
    counts = {v: sum(1 for c in crit if c.get("review", {}).get("verdict") == v) for v in ("keep", "change", "drop")}
    summary = {"reviewed": len(todo) - len(unread), "not_reviewed": unread, **counts}
    print(json.dumps(summary), flush=True)
    return summary


def kept_criteria(ext: SW.Extension) -> list[dict[str, Any]]:
    """The criteria the developer kept or changed (a criterion not yet reviewed is not tested)."""
    return [c for c in read_jsonl(file_of(ext, ".criteria.jsonl"))
            if c.get("review", {}).get("verdict") in ("keep", "change")]


# ── the app on copies ────────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Target:
    """Where the copies are made: the cluster, the database the template starts from (None: an empty one), the setup
    SQL that makes a port's tables in an empty one, the schema of the app's own tables and their owner (a port), the
    users that exist in the app (a port's; a new app's users are whoever the tests name), and the folder of the server
    side's bodies that step 3 deploys (app.json's deploy.bodies) with their bindings to the state spec's server
    functions (server_side; none: queue rows wait, as on a server without bodies)."""
    cluster: RT.Cluster
    source: str | None = None
    setup: Path | None = None
    base: str | None = None
    owner: str | None = None
    users: list[str] = field(default_factory=list)
    bodies: Path | None = None
    bindings: list[Any] = field(default_factory=list)

    @property
    def port(self) -> bool:
        return self.base is not None


def target_for(ext: SW.Extension, dsn: str | None, deployed_cluster: bool) -> Target:
    """A new app builds on an empty database; an extension of a port on the port's database: with --deployed, the
    template its deploy settings name, on the port's cluster (made by deploy.py up); else its setup SQL."""
    raw = json.loads(ext.path.read_text(encoding="utf-8"))
    d, rc = raw.get("deploy") or {}, raw.get("rule_checker") or {}
    base = d.get("base") or rc.get("base")
    users = [str(u) for u in d.get("users", [])]
    bodies = (ext.cfg.home / d["bodies"]).resolve() if d.get("bodies") else None  # as deploy.py up finds them
    if deployed_cluster:
        import deploy  # noqa: PLC0415 - its App knows the deployment's cluster
        app = deploy.App(ext.path)
        password = app.superuser_password()
        cluster = RT.Cluster(app.admin(), user_password=RT.users_password(password))
        return Target(cluster, source=d.get("template") if base else None, base=base, owner=d.get("owner"),
                      users=users, bodies=bodies)
    if dsn is None:
        raise SystemExit("a PostgreSQL 16 superuser is needed: --dsn, --casablanca or --deployed")
    setup = ext.cfg.home / rc["setup"] if base and rc.get("setup") else None
    if base and setup is None:
        raise SystemExit(f"{ext.path}: an extension of a port needs rule_checker.setup (or --deployed)")
    # the setup SQL's tables are owned as step 2 builds them (pg.emit's default owner, <prefix>_owner)
    return Target(RT.Cluster(dsn), setup=setup, base=base, users=users, bodies=bodies)


def server_side(target: Target, schema: S.StateSchema) -> list[Any]:
    """The state spec's server functions bound to the bodies step 3 deploys (server_worker.bind; it names every
    function without a body); none when the app has no bodies folder."""
    if target.bodies is None:
        return []
    from exoapp import server_worker  # noqa: PLC0415 - needs psycopg when it runs
    return server_worker.bind(schema, server_worker.load_bodies(target.bodies))


GIVEN_HOLD = "story-given"  # the lease holder of Given's queue rows (hold_given)


def hold_given(target: Target, db: str, schema: S.StateSchema) -> int:
    """Given's queue rows kept out of the server side's reach on copy `db`: each pending row of a queue table a server
    function follows gets a lease that never runs out (exoapp_sys.queue_claims, the worker's own leases), so the run
    after the agent works only the rows the agent's statements add. Given describes a state, the app having done its
    work or not, and the files its rows name are not on the server's disk, so working its rows would only record
    failures the request never caused. How many rows it held."""
    if not target.bindings:
        return 0
    from exoapp.server_worker import Worker  # noqa: PLC0415
    held = 0
    with Worker(target.cluster.conninfo(db), schema, target.bindings, base=target.base, role=target.owner,
                name=GIVEN_HOLD) as w:
        for b in w.bindings:
            name = b.table.name
            cur = w.conn.execute(  # the worker's own key and table: what its pending scan skips
                f"INSERT INTO exoapp_sys.queue_claims (tbl, row_key, worker, until) "
                f"SELECT %s, {w._key_expr(name)}, %s, 'infinity' FROM {w._qualified(name)} t "  # noqa: SLF001
                f"WHERE ({b.pending}) ON CONFLICT (tbl, row_key) DO NOTHING", (name, GIVEN_HOLD))
            held += max(cur.rowcount, 0)
    return held


def run_server_side(target: Target, db: str, schema: S.StateSchema) -> list[dict[str, Any]]:
    """The server side's work on copy `db` after the agent: every queue row with no outcome yet that Given did not
    leave, run as the deployed server's worker runs it after a COMMIT (runtime_tester.drain_queues), pass after pass,
    since an outcome may queue another row. What each did (function, table, key, the worker's status, attempts and
    reason) and the outcome it wrote to the row (`written`, its short values): a body that tries an action itself
    and records the failure in the row is `done` to the worker, so only the row's own columns tell that the action
    failed (Immich c3's generate_thumbnails, 2026-11-28: 'done' with the row's status failed, its file missing)."""
    if not target.bindings:
        return []
    done = RT.drain_queues(target.cluster, db, schema, target.bindings, base=target.base, owner=target.owner)

    def short(value: Any) -> Any:
        if isinstance(value, (dict, list)):
            text = json.dumps(value, ensure_ascii=False, default=str)
            return value if len(text) <= 300 else text[:300] + "…"
        return value if not isinstance(value, str) or len(value) <= 300 else value[:300] + "…"

    out = []
    for o in done:
        row = {k: o.get(k) for k in ("function", "table", "key", "status", "attempts", "reason")}
        written = o.get("written") or {}
        written = written.get("columns", written) if isinstance(written, dict) else {}
        if written:
            row["written"] = {k: short(v) for k, v in written.items()}
        out.append(row)
    return out


def build_template(target: Target, schema: S.StateSchema, rules: pg.Rules, users: list[str], name: str) -> None:
    """The template every copy is made from: the app built as step 3 builds it, and each user's login role."""
    c0 = target.cluster
    c0.drop(name)
    if target.source:
        c0.copy(target.source, name)
    else:
        with c0.connect() as c:
            c.execute(f"CREATE DATABASE {pg.ident(name)}")
    with c0.connect(name) as c:
        if target.setup is not None and not target.source:
            c.execute(target.setup.read_text(encoding="utf-8"))
        c.execute(pg.emit(schema, rules, base=target.base, create=not target.port,
                          **({"owner": target.owner} if target.owner else {})))
        for u in sorted(set(users)):
            c.execute(pg.user_sql(schema.name, u, password=c0.user_password))


def admin_session(cluster: RT.Cluster, db: str, schema: S.StateSchema, role: str | None = None):
    """A superuser connection to `db`, at the app's isolation (the commit's checks need SERIALIZABLE) and with the
    app's now(); its time zone is the database's, which the copy has from the state spec (runtime_tester.prepare_copy).
    As a superuser it reads every row. With `role`, the owner of the app's tables, it writes as the app does
    (server_worker's SET ROLE): a superuser counts as a member of the users' group, so the access check would take
    its writes for a user's, and the owner is not one."""
    c = cluster.connect(db)
    c.execute("SET default_transaction_isolation TO serializable")
    c.execute(f"SET search_path = exoapp, pg_catalog, {pg.ident(schema.name)}")
    if role:
        c.execute(f"SET ROLE {pg.ident(role)}")
    return c


def set_clock(cluster: RT.Cluster, db: str, at: str) -> None:
    with cluster.connect(db) as c:
        c.execute("DELETE FROM exoapp_sys.clock")
        c.execute("INSERT INTO exoapp_sys.clock (frozen) VALUES (%s::timestamptz)", [at])


def users_of(test: dict[str, Any]) -> list[str]:
    # a test writer may answer "given": null for a Given with no steps (ListenBrainz c3, 2026-11-27: it ended the
    # tests command with a TypeError), so every reader of the steps takes a null as none
    return sorted({str(test["user"])} | {str(s["as"]) for s in test.get("given") or [] if str(s["as"]) != "app"})


def one_transaction(statements: list[str]) -> list[str]:
    """A Given step's statements as one transaction, as TESTS_SYSTEM tells the test writer ("every state constraint
    is checked when a step's statements commit"): a constraint the step breaks on the way and keeps at its end does
    not refuse it. A step whose statements control their transactions themselves runs as it is."""
    if any(first_word(s) in CONTROL for s in statements):
        return list(statements)
    return ["BEGIN", *statements, "COMMIT"]


def apply_given(cluster: RT.Cluster, db: str, schema: S.StateSchema, rules: pg.Rules,
                test: dict[str, Any], owner: str | None = None) -> list[dict[str, Any]]:
    """Given's steps on `db`, in order, stopping at the first statement refused; each step is one transaction
    (one_transaction). A user's statements go through the agent interface as that user (a transaction a step leaves
    open is rolled back); the app's run as the app, the owner of its tables (pg.emit's default owner,
    <prefix>_owner, unless a port names its own)."""
    from exoapp.agent_interface import AgentInterface  # noqa: PLC0415 - needs psycopg
    out: list[dict[str, Any]] = []
    ifaces: dict[str, Any] = {}
    try:
        for n, step in enumerate(test.get("given") or []):
            if step.get("at"):
                set_clock(cluster, db, step["at"])
            who = str(step["as"])
            if who == "app":
                with admin_session(cluster, db, schema, role=owner or f"{schema.name}_owner") as c:
                    for s in one_transaction(step["sql"]):
                        try:
                            c.execute(s)
                            out.append({"step": n, "as": "app", "sql": s, "outcome": "taken"})
                        except Exception as e:  # noqa: BLE001 - a refused step is the trial's finding
                            out.append({"step": n, "as": "app", "sql": s, "outcome": "refused",
                                        "error": str(e).strip()[:600]})
                            return out
                continue
            if who not in ifaces:
                info = cluster.conninfo(db, user=pg.role_name(schema.name, who))
                ifaces[who] = AgentInterface(info, schema, rules, device=lambda changes: True,
                                             device_wait=DEVICE_WAIT)
            ran = RT.run_statements(ifaces[who], one_transaction(step["sql"]))
            out += [{"step": n, "as": who, **r} for r in ran]
            if any(r["outcome"] == "refused" for r in ran):
                return out
    finally:
        for i in ifaces.values():
            with contextlib.suppress(Exception):
                i.conn.close()
    return out


def check_value(cluster: RT.Cluster, db: str, schema: S.StateSchema, sql: str) -> dict[str, Any]:
    try:
        with admin_session(cluster, db, schema) as c:
            row = c.execute(sql).fetchone()
        return {"value": None if row is None else row[0]}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e).strip()[:600]}


@contextlib.contextmanager
def a_copy(cluster: RT.Cluster, template: str, schema: S.StateSchema, users: list[str], lock: threading.Lock):
    name = f"story_{uuid.uuid4().hex[:10]}"
    with lock:  # a template that another copy is being made from is busy
        cluster.copy(template, name)
    try:
        RT.prepare_copy(cluster, name, schema, users)
        yield name
    finally:
        cluster.drop(name)


# ── comparing values ─────────────────────────────────────────────────────────────────────────────────────────────
def norm(value: Any) -> Any:
    """A value as the SELECT gives it and as Then writes it, made comparable: numbers by value, text trimmed and
    lowercased with runs of space made one, empty and none as None."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float, decimal.Decimal)):
        return decimal.Decimal(str(value)).normalize()
    if isinstance(value, (dt.date, dt.datetime, dt.time)):
        return value.isoformat()
    text = " ".join(str(value).split()).strip().lower()
    if text in ("", "none", "null"):
        return None
    if text in ("true", "false"):
        return text == "true"
    try:
        return decimal.Decimal(text).normalize()
    except decimal.InvalidOperation:
        return text


def same(a: Any, b: Any) -> bool:
    return norm(a) == norm(b)


_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")


def answer_gives(answer: str | None, value: Any) -> bool | None:
    """Whether the agent's answer gives Then's value, as code reads it: True when the value's text, or its number
    among the answer's numbers, is in it; None when code cannot tell (a reading call decides)."""
    if not answer:
        return False
    text, want = " ".join(str(answer).split()).lower(), " ".join(str(value).split()).lower()
    if want and want in text:
        return True
    numbers = _NUMBER.findall(want)
    if len(numbers) == 1 and re.fullmatch(r"[^\d]*-?\d+(?:[.,]\d+)?[^\d]*", want):
        target = decimal.Decimal(numbers[0].replace(",", "."))
        if any(decimal.Decimal(n.replace(",", ".")) == target for n in _NUMBER.findall(text)):
            return True
    return None


def read_value(question: str, expected: Any, got: Any, call: llmcalls.Call, calls: Calls | None,
               key: str) -> dict[str, Any]:
    prompt = f"The question: {question}\n\nThe expected value: {expected}\n\nThe value the app keeps: {got}"
    text, meta = call(prompt, VALUE_SYSTEM, llmcalls.EFFORT["value_read"])
    if calls is not None:
        calls.add("value_read", key, prompt=prompt, system=VALUE_SYSTEM, meta=meta)
    try:
        read = llmcalls.parse_json(text)
        return {"says": bool(read.get("says")), "read": str(read.get("read", "")), "by": "call"}
    except Exception as e:  # noqa: BLE001
        return {"says": False, "read": f"unreadable reading: {e}", "by": "call"}


def value_matches(check: dict[str, Any], which: str, got: Any, question: str, call: llmcalls.Call | None = None,
                  calls: Calls | None = None, key: str = "") -> tuple[bool, dict[str, Any] | None]:
    """Whether the SELECT's value is the check's before or after value (which): by code (same); and for a check that
    compares by meaning, when code reads them as different and both say something, by a call that reads both
    (VALUE_SYSTEM). Without a call, by code alone. Returns (whether it is, the call's reading or None)."""
    want = check[which]
    if same(got, want):
        return True, None
    if check.get("match") != "meaning" or call is None or norm(got) is None or norm(want) is None:
        return False, None
    reading = read_value(question, want, got, call, calls, f"{key}.{which}")
    return reading["says"], reading


# ── 4t: the tests ────────────────────────────────────────────────────────────────────────────────────────────────
def tables_text(ext: SW.Extension, schema: S.StateSchema, target: Target) -> str:
    """The tables as PostgreSQL holds them under the users' names: a port's as its setup SQL makes them with what the
    extension adds (rule_checker.port_tables_sql), a new app's as pg.py makes them."""
    import tempfile  # noqa: PLC0415

    import rule_checker as RC  # noqa: PLC0415
    setup = target.setup
    if setup is None and target.port:
        rc = (json.loads(ext.path.read_text(encoding="utf-8")).get("rule_checker") or {})
        setup = ext.cfg.home / rc["setup"] if rc.get("setup") else None
    scratch = Path(tempfile.gettempdir()) / "story-tables"  # Files makes its stem's folder; nothing is written there
    files = RC.Files(schema=scratch / "unused.md", stem=scratch / "unused", calls=scratch / "unused.jsonl",
                     base=target.base, setup_sql=setup)
    return RC.tables_sql(schema, files)


def tests_system(ext: SW.Extension, schema: S.StateSchema, target: Target, schema_text: str, tables: str) -> str:
    users = (f"these users exist in the app: {', '.join(target.users)}; a criterion's other users are among them"
             if target.port and target.users else
             "choose short ids such as alice and bob; each id you use is a user of the app")
    zone = schema.time_zone.name if schema.time_zone is not None else "UTC"
    system = TESTS_SYSTEM.format(users=users, zone=zone)
    if language_of(ext) == "ko":  # its criteria give the moment in Korean (moment_sentence)
        system = system.replace('("Today is …, and it is …")', '("오늘은 …이고, 지금은 …입니다.", Korean for "Today is '
                                '…, and it is …")')
    return (system
            + f"\n\n# The state spec\n\n{schema_text}\n\n# The tables\n\n{tables}")


def test_prompt(c: dict[str, Any], story: SW.Story | None, tried: list[dict[str, Any]]) -> str:
    parts = [f"The story ({c['story']}): {story.text if story else '(not found)'}",
             "The criterion:\n" + json.dumps({k: c[k] for k in ("given", "when", "then")}, ensure_ascii=False,
                                             indent=1)]
    for t in tried:
        parts.append("An earlier test of this criterion failed on a copy of the app; write it again so that it "
                     "runs:\n" + json.dumps({"test": t["test"], "failed": t["failed"]}, ensure_ascii=False,
                                            default=str)[:6000])
    return "\n\n".join(parts)


def valid_test(t: Any, then: dict[str, Any]) -> str | None:
    if not isinstance(t, dict) or not isinstance(t.get("user"), (str, int)) or not isinstance(t.get("now"), str):
        return "the test needs user and now"
    try:
        dt.datetime.fromisoformat(t["now"])
    except ValueError:
        return f"now is not ISO 8601: {t['now']!r}"
    for s in t.get("given") or []:
        if not isinstance(s, dict) or "as" not in s or not isinstance(s.get("sql"), list):
            return "each given step needs as and sql"
        if s.get("at"):
            try:
                dt.datetime.fromisoformat(s["at"])
            except ValueError:
                return f"a step's at is not ISO 8601: {s['at']!r}"
    if then["kind"] == "check":
        chk = t.get("check")
        if not isinstance(chk, dict) or not isinstance(chk.get("sql"), str) or "before" not in chk \
                or "after" not in chk:
            return "a check criterion needs check {sql, before, after}"
        # a check whose value does not change cannot see the change Then asks for, and passes whatever the agent
        # does (ListenBrainz c3, 2026-11-27: four tests whose Given the app could not hold wrote Then's question
        # with the value the app already gave as both its before and its after, and passed with no change made)
        if same(chk["before"], chk["after"]) and not same(then.get("before"), then.get("after")):
            return ("the check gives the same value before and after the request, but Then's answer changes: write "
                    "the check so that its before and after are Then's, or Given as the criterion says it")
        if chk.get("match", "exact") not in ("exact", "meaning"):
            return 'the check\'s match is "exact" or "meaning"'
    return None


def now_problem(t: dict[str, Any], given: str, zone: str) -> str | None:
    """Why the test's now is not the moment Given's first sentence gives, read in the app's time zone; None when it
    is, or when Given gives none."""
    moment = moment_of(given)
    if moment is None:
        return None
    import zoneinfo  # noqa: PLC0415
    at = dt.datetime.fromisoformat(t["now"])
    if at.tzinfo is not None:
        with contextlib.suppress(zoneinfo.ZoneInfoNotFoundError, ValueError):
            at = at.astimezone(zoneinfo.ZoneInfo(zone))
    if at.replace(tzinfo=None, second=0, microsecond=0) != moment:
        return (f"now is {t['now']}, but Given's first sentence gives {moment.isoformat(timespec='minutes')} in the "
                f"app's time zone ({zone})")
    return None


def trial(cluster: RT.Cluster, template: str, schema: S.StateSchema, rules: pg.Rules, test: dict[str, Any],
          then: dict[str, Any], lock: threading.Lock, owner: str | None = None, *, call: llmcalls.Call | None = None,
          calls: Calls | None = None, key: str = "") -> dict[str, Any] | None:
    """The test on a copy: Given runs, and the check gives its before value (value_matches). None when it does; else
    what failed."""
    with a_copy(cluster, template, schema, users_of(test), lock) as db:
        given = apply_given(cluster, db, schema, rules, test, owner)
        refused = [g for g in given if g["outcome"] == "refused"]
        if refused:
            return {"given": refused[0]}
        if then["kind"] == "check":
            set_clock(cluster, db, test["now"])
            got = check_value(cluster, db, schema, test["check"]["sql"])
            if "error" in got:
                return {"check": got["error"]}
            if not value_matches(test["check"], "before", got["value"], then.get("question", ""), call, calls,
                                 key)[0]:
                return {"check": f"before the request the check gives {got['value']!r}, not "
                                 f"{test['check']['before']!r}"}
    return None


def write_tests(ext: SW.Extension, calls: Calls, dep: Deployed, target: Target, template: str, *,
                call: llmcalls.Call = llmcalls.claude, only: set[str] | None = None, force: bool = False,
                workers: int = 6) -> dict[str, Any]:
    path = file_of(ext, ".tests.jsonl")
    kept = {t["id"]: t for t in read_jsonl(path)}
    crit = [c for c in kept_criteria(ext) if (only is None or c["id"] in only)]
    # a test is written again when its criterion changed, or when the state spec it was written for did (step 1
    # revised it after a finding): its Given's statements and its check read the tables
    spec_sha = llmcalls.sha256(dep.schema_path.read_text(encoding="utf-8"))
    due = [c for c in crit if force or c["id"] not in kept or kept[c["id"]].get("criterion_sha256") != crit_sha(c)
           or kept[c["id"]].get("spec_sha256") != spec_sha]
    schema, rules = dep.schema, dep.rules
    system = tests_system(ext, schema, target, dep.schema_path.read_text(encoding="utf-8"),
                          tables_text(ext, schema, target))
    stories = {s.id: s for s in ext.stories()}
    zone = schema.time_zone.name if schema.time_zone is not None else "UTC"
    tried: dict[str, list[dict[str, Any]]] = {c["id"]: [] for c in due}
    done: dict[str, dict[str, Any]] = {}
    lock = threading.Lock()
    effort = llmcalls.EFFORT["story_tests"]
    todo = list(due)
    for _ in range(TEST_TRIES):
        if not todo:
            break
        jobs = [llmcalls.Job(c["id"], test_prompt(c, stories.get(c["story"]), tried[c["id"]]), system, effort)
                for c in todo]
        answers = llmcalls.run_all(jobs, call=call, workers=workers)
        again = []

        def try_one(c: dict[str, Any], job: llmcalls.Job, a: llmcalls.Answer) -> tuple[dict, dict | None]:
            calls.add("tests", c["id"], a, prompt=job.prompt, system=system)
            try:
                t = llmcalls.parse_json(a.text) if a.error is None else None
            except Exception as e:  # noqa: BLE001
                return c, {"test": a.text, "failed": {"answer": f"not one JSON object: {e}"}}
            bad = valid_test(t, c["then"]) or now_problem(t, c["given"], zone)
            if bad:
                return c, {"test": t, "failed": {"shape": bad}}
            t["user"] = str(t["user"])
            for s in t.get("given") or []:
                s["as"] = str(s["as"])
            t["written_by"] = meta_of(a)
            try:
                failed = trial(target.cluster, template, schema, rules, t, c["then"], lock, target.owner, call=call,
                               calls=calls, key=c["id"])
            except Exception as e:  # noqa: BLE001 - one broken trial is that test's failure, not the command's end
                failed = {"trial": f"the trial broke: {type(e).__name__}: {str(e).strip()[:600]}"}
            return c, ({"test": t, "failed": failed} if failed else {"test": t, "failed": None})

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            outcomes = list(pool.map(lambda x: try_one(*x), zip(todo, jobs, answers)))
        for c, o in outcomes:
            if o["failed"] is None:
                done[c["id"]] = {"id": c["id"], "story": c["story"], "criterion_sha256": crit_sha(c),
                                 "spec_sha256": spec_sha, "tries": len(tried[c["id"]]) + 1, **o["test"]}
            else:
                tried[c["id"]].append(o)
                again.append(c)
        todo = again
    for c in todo:  # still failing after TEST_TRIES: kept as unusable, with what failed
        done[c["id"]] = {"id": c["id"], "story": c["story"], "criterion_sha256": crit_sha(c),
                         "spec_sha256": spec_sha, "unusable": True,
                         "tries": len(tried[c["id"]]), "failed": tried[c["id"]][-1]["failed"],
                         "last": tried[c["id"]][-1]["test"]}
    kept.update(done)
    order = {c["id"]: i for i, c in enumerate(kept_criteria(ext))}
    write_jsonl(path, sorted(kept.values(), key=lambda t: order.get(t["id"], 1 << 30)))
    summary = {"written": len(done) - len(todo), "unusable": [c["id"] for c in todo],
               "tries": sum(t.get("tries", 0) for t in done.values())}
    print(json.dumps(summary), flush=True)
    return summary


def crit_sha(c: dict[str, Any]) -> str:
    return llmcalls.sha256(json.dumps({k: c[k] for k in ("given", "when", "then")}, sort_keys=True,
                                      ensure_ascii=False))


# ── 4b: running each criterion ───────────────────────────────────────────────────────────────────────────────────
def read_answer(c: dict[str, Any], answer: str | None, call: llmcalls.Call, calls: Calls) -> dict[str, Any]:
    prompt = (f"The user's request: {c['when']}\n\nThe expected value: {c['then']['value']}\n\n"
              f"The agent's answer: {answer}")
    text, meta = call(prompt, ANSWER_SYSTEM, llmcalls.EFFORT["answer_read"])
    calls.add("answer_read", c["id"], prompt=prompt, system=ANSWER_SYSTEM, meta=meta)
    try:
        got = llmcalls.parse_json(text)
        return {"gives": bool(got.get("gives")), "read": str(got.get("read", "")), "by": "call"}
    except Exception as e:  # noqa: BLE001
        return {"gives": False, "read": f"unreadable reading: {e}", "by": "call"}


def verdict(c: dict[str, Any], test: dict[str, Any], before: Any, after: Any, solved: dict[str, Any],
            call: llmcalls.Call, calls: Calls) -> dict[str, Any]:
    then = c["then"]
    if then["kind"] == "check":
        question = then.get("question", "")
        ok, read_before = value_matches(test["check"], "before", before, question, call, calls, c["id"])
        if not ok:  # the trial saw it; a run that does not is the test's
            return {"passed": False, "cause_hint": "test",
                    "why": f"before the request the check gives {before!r}, not {test['check']['before']!r}",
                    **({"read": {"before": read_before}} if read_before else {})}
        ok, read_after = value_matches(test["check"], "after", after, question, call, calls, c["id"])
        why = None if ok else f"after the request the check gives {after!r}, not {test['check']['after']!r}"
        reads = {k: v for k, v in (("before", read_before), ("after", read_after)) if v}
        return {"passed": ok, "why": why, **({"read": reads} if reads else {})}
    if test_agent.wrote(solved.get("committed") or []):
        return {"passed": False, "why": "the agent changed the app's data on a request that only asks"}
    gives = answer_gives(solved.get("answer"), then["value"])
    read = None
    if gives is None:
        read = read_answer(c, solved.get("answer"), call, calls)
        gives = read["gives"]
    return {"passed": bool(gives), "why": None if gives else f"the answer does not give {then['value']!r}",
            "read": read or {"by": "code"}}


def run_criterion(c: dict[str, Any], test: dict[str, Any], *, target: Target, template: str, dep: Deployed,
                  agent: test_agent.TestAgent, lock: threading.Lock, call: llmcalls.Call, calls: Calls
                  ) -> dict[str, Any]:
    schema, rules = dep.schema, dep.rules
    out: dict[str, Any] = {"id": c["id"], "story": c["story"], "kind": c["then"]["kind"], "user": test["user"]}
    with a_copy(target.cluster, template, schema, users_of(test), lock) as db:
        given = apply_given(target.cluster, db, schema, rules, test, target.owner)
        out["given"] = given
        if any(g["outcome"] == "refused" for g in given):
            return {**out, "passed": False, "why": "Given did not run on this copy", "cause_hint": "test"}
        hold_given(target, db, schema)
        set_clock(target.cluster, db, test["now"])
        before = check_value(target.cluster, db, schema, test["check"]["sql"]) if test.get("check") else {}
        solved = agent.solve(admin=target.cluster.admin, user_password=target.cluster.user_password, db=db,
                             user=test["user"], request=c["when"], name=c["id"])
        out["server_side"] = run_server_side(target, db, schema)  # what the deployed worker does after a COMMIT
        after = check_value(target.cluster, db, schema, test["check"]["sql"]) if test.get("check") else {}
    for k in ("statements", "answer", "ended", "turns", "committed"):
        out[f"agent_{k}"] = solved.get(k)
    out["agent_cost_usd"] = round(sum((x.get("cost_usd") or 0) for x in solved.get("calls", [])), 4)
    for row in solved.get("calls", []):
        calls.add("test_agent", c["id"], meta=row, error=row.get("error"))
    out["before"], out["after"] = before.get("value", before.get("error")), after.get("value", after.get("error"))
    if "error" in after:
        return {**out, "passed": False, "why": f"the check failed after the request: {after['error']}"}
    return {**out, **verdict(c, test, out["before"], out["after"], solved, call, calls)}


def run_all_criteria(ext: SW.Extension, calls: Calls, dep: Deployed, target: Target, template: str, *,
                     call: llmcalls.Call = llmcalls.claude, only: set[str] | None = None, workers: int = 4,
                     agent: test_agent.TestAgent | None = None, log_dir: Path | None = None) -> dict[str, Any]:
    tests = {t["id"]: t for t in read_jsonl(file_of(ext, ".tests.jsonl"))}
    crit = [c for c in kept_criteria(ext) if (only is None or c["id"] in only)]
    agent = agent or test_agent.TestAgent(ext.cfg.title, dep.schema_path, dep.rules_path, dep.documentation,
                                          device_wait=DEVICE_WAIT, log_dir=log_dir, auto_device=True)
    lock = threading.Lock()
    runnable = [c for c in crit if c["id"] in tests and not tests[c["id"]].get("unusable")]
    skipped = [{"id": c["id"], "story": c["story"], "kind": c["then"]["kind"], "passed": False,
                "why": "no usable test" if c["id"] in tests else "no test written", "cause_hint": "test"}
               for c in crit if c not in runnable]

    def one(c: dict[str, Any]) -> dict[str, Any]:
        try:
            return run_criterion(c, tests[c["id"]], target=target, template=template, dep=dep, agent=agent,
                                 lock=lock, call=call, calls=calls)
        except Exception as e:  # noqa: BLE001 - one broken run is a recorded failure, not the step's end
            return {"id": c["id"], "story": c["story"], "kind": c["then"]["kind"], "passed": False,
                    "why": f"the run broke: {type(e).__name__}: {e}"}

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(one, runnable))
    path = file_of(ext, ".story_results.jsonl")
    old = {r["id"]: r for r in read_jsonl(path)}
    old.update({r["id"]: r for r in results + skipped})
    order = {c["id"]: i for i, c in enumerate(kept_criteria(ext))}
    # only the criteria the developer keeps: an earlier run's result of a criterion dropped since would still count
    # its story as failed (ListenBrainz c3, 2026-11-28: three dropped criteria kept two stories failed)
    rows = sorted((r for r in old.values() if r["id"] in order), key=lambda r: order[r["id"]])
    write_jsonl(path, rows)
    summary = summarize(ext, rows)
    print(json.dumps(summary), flush=True)
    return summary


def summarize(ext: SW.Extension, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """A story passes when each criterion it kept passed."""
    by_story: dict[str, list[bool]] = {}
    for r in rows:
        by_story.setdefault(r["story"], []).append(bool(r.get("passed")))
    stories = [s.id for s in ext.stories()]
    passed = [s for s in stories if by_story.get(s) and all(by_story[s])]
    return {"criteria": len(rows), "criteria_passed": sum(1 for r in rows if r.get("passed")),
            "stories": len(stories), "stories_tested": sum(1 for s in stories if s in by_story),
            "stories_passed": len(passed), "failed_criteria": [r["id"] for r in rows if not r.get("passed")],
            "agent_cost_usd": round(sum(r.get("agent_cost_usd") or 0 for r in rows), 2)}


# ── 4e: finding what to fix ──────────────────────────────────────────────────────────────────────────────────────
def replay(c: dict[str, Any], test: dict[str, Any], result: dict[str, Any], *, target: Target, template: str,
           dep: Deployed, lock: threading.Lock, call: llmcalls.Call | None = None,
           calls: Calls | None = None) -> dict[str, Any] | None:
    """The statements the agent committed, run again without it on a fresh copy after Given; for a check criterion,
    whether Then comes out then. None for an answer criterion, which has no answer without the agent."""
    if c["then"]["kind"] != "check":
        return None
    schema, rules = dep.schema, dep.rules
    with a_copy(target.cluster, template, schema, users_of(test), lock) as db:
        apply_given(target.cluster, db, schema, rules, test, target.owner)
        hold_given(target, db, schema)
        set_clock(target.cluster, db, test["now"])
        from exoapp.agent_interface import AgentInterface  # noqa: PLC0415
        iface = AgentInterface(target.cluster.conninfo(db, user=pg.role_name(schema.name, test["user"])), schema,
                               rules, device=lambda changes: True, device_wait=DEVICE_WAIT)
        try:
            ran = RT.run_statements(iface, list(result.get("agent_committed") or []))
        finally:
            with contextlib.suppress(Exception):
                iface.conn.close()
        worked = run_server_side(target, db, schema)
        after = check_value(target.cluster, db, schema, test["check"]["sql"])
    passed = "error" not in after and value_matches(test["check"], "after", after.get("value"),
                                                    c["then"].get("question", ""), call, calls,
                                                    f"{c['id']}.replay")[0]
    return {"passed": passed, "after": after.get("value", after.get("error")), "statements": ran,
            **({"server_side": worked} if worked else {})}


def involved_tables(schema: S.StateSchema, texts: list[str]) -> list[S.Table]:
    names = set()
    for text in texts:
        names |= set(re.findall(rf"\b{re.escape(schema.name)}\.\"?([a-z_][a-z0-9_]*)", text or ""))
        names |= set(re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\.[ATS]\d+\b", text or ""))
    return [t for t in schema.tables if t.name in names]


def evidence_tables(schema: S.StateSchema, test: dict[str, Any], result: dict[str, Any]) -> list[S.Table]:
    """The tables a failed criterion touched: named in what the agent sent and got back, in the test's Given and
    check, and in the errors Given met."""
    statements = [s.get("sql", "") + " " + s.get("error", "") for s in result.get("agent_statements") or []]
    texts = statements + [s for st in test.get("given") or [] for s in st["sql"]] + \
        [(test.get("check") or {}).get("sql", "")] + [g.get("error", "") for g in result.get("given") or []]
    return involved_tables(schema, texts)


def following(schema: S.StateSchema, tables: list[S.Table]) -> list[Any]:
    """The minimal code library functions that follow one of these tables."""
    return [i for i in schema.app_code if i.follows and any(i.follows.split(".")[-1] == t.name for t in tables)]


def first_word(sql: str) -> str:
    return (re.match(r"\s*(\w+)", sql or "") or [None, ""])[1].upper()


WRITES = ("INSERT", "UPDATE", "DELETE", "WITH", "MERGE")


def agent_writes(result: dict[str, Any]) -> list[str]:
    """What the agent did, as a step-2 example's statements, without the transaction control that the example's
    runner supplies: the writes it sent, in order and each once, taken or refused (a write the rule refused is what
    step 2 has to try); and when it sent no write (a request it answered), the reads that ran. The run counts reads
    as committed too, so what it committed does not tell a write from a read (heart_ext e3.c1, 2026-11-27: the
    committed list held two SELECTs and the UPDATE that exercises.S1 refused at COMMIT was not in it)."""
    statements = [s for s in result.get("agent_statements") or [] if s.get("sql")]
    sent = [s["sql"] for s in statements] or list(result.get("agent_committed") or [])
    writes: list[str] = []
    for s in sent:
        if first_word(s) in WRITES and s not in writes:
            writes.append(s)
    if writes:
        return writes
    ran = [s["sql"] for s in statements if s.get("outcome") != "refused" and not s.get("error")] or sent
    return [s for s in ran if first_word(s) not in CONTROL]


def situation(c: dict[str, Any], test: dict[str, Any], result: dict[str, Any], tables: list[S.Table], *,
              rules: list[str], target: Target, template: str, dep: Deployed, lock: threading.Lock
              ) -> dict[str, Any]:
    """What a translation finding hands step 2 (rule_checker.py story-examples): the rows of the tables involved as
    Given left them at the test's time, before the agent, the statements the agent sent, and who sent them. Not what
    should have come out: the triage call that names the cause has read the translation, so the outcome is left to
    step 2's example writer, which reads only the sentence (README.md §단계 2, the examples' writer never sees the
    SQL). Rows are read through exoapp_full, so they carry the columns of the state spec that the user may see."""
    schema = dep.schema
    given: dict[str, list[dict[str, Any]]] = {}
    with a_copy(target.cluster, template, schema, users_of(test), lock) as db:
        apply_given(target.cluster, db, schema, dep.rules, test, target.owner)
        set_clock(target.cluster, db, test["now"])
        with admin_session(target.cluster, db, schema) as conn:
            for t in tables:
                cur = conn.execute(f"SELECT * FROM exoapp_full.{pg.ident(t.name)}")
                cols = [d.name for d in cur.description]
                given[f"{schema.name}.{t.name}"] = [{k: norm(v) for k, v in zip(cols, r, strict=True)}
                                                    for r in cur.fetchmany(MAX_ROWS)]
    return {"rule": rules[0] if rules else None, "rules": rules, "as": test["user"], "now": test["now"],
            "given": given, "statements": agent_writes(result), "criterion": c["id"], "story": c["story"],
            "from": f"step 4, story {c['story']}, criterion {c['id']}"}


def triage_evidence(c: dict[str, Any], test: dict[str, Any], result: dict[str, Any], story: SW.Story | None,
                    dep: Deployed, again: dict[str, Any] | None) -> str:
    schema, rules = dep.schema, dep.rules
    tables = evidence_tables(schema, test, result)
    ids = [s.id for t in tables for s in t.state_rules()]
    ids += [s.id for t in tables for s in schema.across_reading(t.name) if s.id not in ids]
    code = following(schema, tables)
    parts = [f"# Story {c['story']}: {story.text if story else '(not found)'}",
             "## The criterion", json.dumps({k: c[k] for k in ("given", "when", "then")}, ensure_ascii=False,
                                            indent=1),
             "## The test code (Given's steps, the check)", json.dumps({k: test.get(k) for k in
                                                                       ("user", "now", "given", "check")},
                                                                      ensure_ascii=False, indent=1, default=str),
             "## Given's statements as they ran", json.dumps(result.get("given"), indent=1, default=str)[:6000],
             f"## The agent (it ended: {result.get('agent_ended')}; its answer: {result.get('agent_answer')!r})",
             "Everything it sent, in order, and what came back:",
             json.dumps(result.get("agent_statements"), indent=1, default=str)[:20000],
             *(["## What the server side of the minimal code library did after the agent (each queue row the "
                "agent's statements added, run as the deployed server's worker runs it)",
                json.dumps(result["server_side"], indent=1, default=str)[:6000]] if result.get("server_side") else []),
             "## What came out", json.dumps({"before": result.get("before"), "after": result.get("after"),
                                             "why": result.get("why"), "read": result.get("read")},
                                            default=str, indent=1)]
    if again is not None:
        parts += ["## The committed statements run again without the agent",
                  json.dumps(again, indent=1, default=str)[:6000]]
    parts += ["# The state spec's entries of the tables involved", *[RT._table_text(t) for t in tables],
              *(["## State constraints across tables that read them",
                 *[f"- {s.id} {s.text.clean}" for t in tables for s in schema.across_reading(t.name)]]
                if any(schema.across_reading(t.name) for t in tables) else []),
              "# Their translated rules (step 2's SQL)", json.dumps(RT._rule_entries(rules, None, ids), indent=1,
                                                                    default=str)[:20000],
              "# Minimal code library functions that follow these tables",
              "\n".join(f"- {i.name} · {i.side}: {i.text.clean}" for i in code) or "(none)"]
    return "\n\n".join(parts)


def cut_short(r: dict[str, Any]) -> dict[str, Any] | None:
    """The verdict on a failure whose agent run stopped because one of its model calls failed (a usage limit, a lost
    connection): the run did not finish, which is neither the app's fault nor the agent's planning, so it is run
    again and no call is asked. NurtureBites (2026-11-27): three runs stopped so on an account at its weekly limit,
    and the triage call, reading only what the agent had done, put them down to the agent's planning."""
    if r.get("agent_ended") != "call failed":
        return None
    return {"id": r["id"], "story": r["story"], "cause": "run", "rules": [],
            "why": "the agent's run stopped when one of its model calls failed, so it never finished",
            "back_to": BACK_TO["run"]}


def triage(ext: SW.Extension, calls: Calls, dep: Deployed, target: Target, template: str, *,
           call: llmcalls.Call = llmcalls.claude_uncached, only: set[str] | None = None, workers: int = 4
           ) -> dict[str, Any]:
    results = read_jsonl(file_of(ext, ".story_results.jsonl"))
    tests = {t["id"]: t for t in read_jsonl(file_of(ext, ".tests.jsonl"))}
    crit = {c["id"]: c for c in kept_criteria(ext)}
    stories = {s.id: s for s in ext.stories()}
    failed = [r for r in results if not r.get("passed") and r["id"] in crit and (only is None or r["id"] in only)]
    lock = threading.Lock()
    # a Korean app's causes are written in Korean (port.KO_REASONS, as step 2's reasons)
    triage_system = f"{TRIAGE_SYSTEM}\n\n{SW.port.KO_REASONS}" if language_of(ext) == "ko" else TRIAGE_SYSTEM

    def one(r: dict[str, Any]) -> dict[str, Any]:
        c, test = crit[r["id"]], tests.get(r["id"])
        if test is None or test.get("unusable") or r.get("cause_hint") == "test":
            return {"id": r["id"], "story": r["story"], "cause": "test", "rules": [],
                    "why": r.get("why") or "the test did not run", "back_to": BACK_TO["test"]}
        if (stopped := cut_short(r)) is not None:
            return stopped
        again = replay(c, test, r, target=target, template=template, dep=dep, lock=lock, call=call, calls=calls)
        if again is not None and again["passed"]:
            return {"id": r["id"], "story": r["story"], "cause": "run", "rules": [],
                    "why": "replayed without the agent, the committed statements make Then come out",
                    "back_to": BACK_TO["run"], "replay": again}
        prompt = triage_evidence(c, test, r, stories.get(r["story"]), dep, again)
        text, meta = call(prompt, triage_system, llmcalls.EFFORT["story_triage"])
        calls.add("triage", r["id"], prompt=prompt, system=triage_system, meta=meta)
        try:
            got = llmcalls.parse_json(text)
        except Exception as e:  # noqa: BLE001
            return {"id": r["id"], "story": r["story"], "cause": None, "why": f"unreadable answer: {e}",
                    "answer": text}
        cause = got.get("cause") if isinstance(got, dict) else None
        if cause not in CAUSES:
            return {"id": r["id"], "story": r["story"], "cause": None, "why": f"unknown cause {cause!r}",
                    "answer": got}
        verdict = {"id": r["id"], "story": r["story"], "cause": cause, "rules": list(got.get("rules") or []),
                   "why": str(got.get("why", "")), "back_to": BACK_TO[cause], "replay": again,
                   "meta": {k: meta.get(k) for k in ("model", "effort", "cost_usd")}}
        tables = evidence_tables(dep.schema, test, r)
        if cause == "translation":  # step 2's input: the situation, for its example writer (rule_checker story-examples)
            try:
                verdict["situation"] = situation(c, test, r, tables, rules=verdict["rules"], target=target,
                                                 template=template, dep=dep, lock=lock)
            except Exception as e:  # noqa: BLE001 - the verdict stands without it; step 2 then has nothing to add
                verdict["situation_error"] = str(e).strip()[:600]
        elif cause in ("server_code", "device_code"):  # step 3's input: the functions to fix (deploy.py findings)
            side = cause.split("_")[0]
            verdict["code"] = [{"name": i.name, "side": i.side, "follows": i.follows, "text": i.text.clean}
                               for i in following(dep.schema, tables) if i.side == side]
        return verdict

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        verdicts = list(pool.map(one, failed))
    path = file_of(ext, ".story_triage.jsonl")
    # only the criteria that fail now: an earlier verdict of a criterion that passes since, or that the developer
    # dropped, would send its step a fix it no longer needs (rule_checker story-examples reads a translation cause)
    failing = {r["id"] for r in results if not r.get("passed") and r["id"] in crit}
    old = {v["id"]: v for v in read_jsonl(path) if v["id"] in failing}
    old.update({v["id"]: v for v in verdicts})
    write_jsonl(path, list(old.values()))
    counts: dict[str, int] = {}
    for v in verdicts:
        counts[str(v.get("cause"))] = counts.get(str(v.get("cause")), 0) + 1
    summary = {"failed": len(failed), "causes": counts}
    print(json.dumps(summary), flush=True)
    return summary


# ── the command ──────────────────────────────────────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def database(ext: SW.Extension, args: argparse.Namespace):
    """The Target for the command and its template, dropped on the way out."""
    dep = deployed(ext)
    cm: Any = contextlib.nullcontext(args.dsn)
    if args.casablanca:
        import rule_checker as RC  # noqa: PLC0415
        cm = RC.casablanca_pg()
    with cm as dsn:
        target = target_for(ext, dsn, args.deployed)
        target.bindings = server_side(target, dep.schema)
        tests = read_jsonl(file_of(ext, ".tests.jsonl"))
        users = set(target.users) | {u for t in tests if not t.get("unusable") for u in users_of(t)}
        if not target.port and not users:
            users = {"alice", "bob"}
        template = f"story_tmpl_{uuid.uuid4().hex[:8]}"
        build_template(target, dep.schema, dep.rules, sorted(users), template)
        try:
            yield dep, target, template
        finally:
            target.cluster.drop(template)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("app_json")
    ap.add_argument("command", choices=("criteria", "review", "tests", "run", "triage", "all"))
    ap.add_argument("--only", help="criteria: story ids; tests, run, triage: criterion ids; comma-separated")
    ap.add_argument("--force", action="store_true", help="criteria, tests: write them again")
    ap.add_argument("--workers", type=int, default=4, help="calls, and criteria run at once")
    ap.add_argument("--dsn", help="a PostgreSQL 16 superuser connection")
    ap.add_argument("--casablanca", action="store_true", help="a throwaway postgres:16 on casablanca")
    ap.add_argument("--deployed", action="store_true", help="app.json deploy's cluster (and a port's template)")
    a = ap.parse_args(argv)
    only = set(a.only.split(",")) if a.only else None
    ext = SW.Extension(a.app_json)
    needs_db = a.command in ("tests", "run", "triage", "all")
    if needs_db and not (a.dsn or a.casablanca or a.deployed):
        raise SystemExit(f"{a.command} needs --dsn, --casablanca or --deployed")
    with ext.cfg.open_run("step4", a.command) as run:
        calls = Calls(run)
        if a.command in ("criteria", "all"):
            write_criteria(ext, calls, only=only if a.command == "criteria" else None, force=a.force,
                           workers=a.workers)
        if a.command in ("review", "all"):
            review(ext, calls, workers=a.workers)
        if needs_db:
            with database(ext, a) as (dep, target, template):
                if a.command in ("tests", "all"):
                    write_tests(ext, calls, dep, target, template, only=only, force=a.force, workers=a.workers)
                if a.command in ("run", "all"):
                    run.file("agent").mkdir(exist_ok=True)
                    run_all_criteria(ext, calls, dep, target, template, only=only, workers=a.workers,
                                     log_dir=run.file("agent"))
                if a.command in ("triage", "all"):
                    triage(ext, calls, dep, target, template, only=only, workers=a.workers)
    return 0


if __name__ == "__main__":
    sys.exit(main())
