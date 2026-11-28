"""The version fixed where the initial state shows that it does not do what its state schema says (README.md
§초기 상태와 요청, 버전에 넣기, the bullets of @user 2026-11-16). The rows of the facts table that the last check of
the insertion (insert.py) still finds not held, after the insertion code's own fixes, are each traced to a cause and
sent to whoever that cause says fixes it; then the version is built again, the facts table put in again and checked
again.

    python3 -I scripts/version_fix.py <version folder> [--facts <table.json>] [--rounds 2] [--workers 4]
                                       [--leftovers <verdicts.json>] [--only F232 ...] [--decide-only]
                                       [--work <developer folder>] [--no-developer]

A round, resumed from <version>/version_fix/<r>/ (round.json marks each step done):
  1. leftovers: the rows not ok in the check of the insertion code the version holds (insert/chosen.json's try, else
     the last checked), or, in the first round, the verdicts of --leftovers (a list of insert.py check rows).
  2. trace: that code run once more into a fresh database of the version, keeping for each leftover row what it sent
     through apis and what the app answered (no model).
  3. cause (원인 가르기): per row, a call at EFFORT that wrote neither the version nor the insertion code gets the
     row, the check's verdict, the trace, what the app holds in the tables the row concerns, those tables' part of the
     state schema and the compiler's SQL of their sentences, and names one cause:
        insertion     the code did not put the row in as the app offers (넣는 코드의 잘못; not routed: the insertion
                      runs its own fixes again in step 7)
        compiled_sql  a sentence says what the app does here and its SQL does otherwise
        sentence      no sentence says it, or one says otherwise than doing it in the app does
        no_place      the row keeps a value or a choice the app has no place or option for: not a fault
        held          the app holds it: the check was wrong
     A second call at EFFORT that did not decide checks it (원인 가르기 검사, principle 5). When it disagrees, the first
     call decides once more with the check's reason and is checked again; a cause still disputed is "split": routed
     nowhere and listed for a person (summary.json).
  4. compiled_sql → ExoApp's compiler (README: 고칠 방향을 문장이 정하므로 그 문장의 SQL 을 다시 쓴다). For each named
     sentence, the compiler's example writing call (its own prompt, prompts.examples_prompt, and effort, with a section
     naming the case) writes example writes of the case with rows of its own, appended as unchecked examples; the
     compiler's example judge (exoapp_checks.py examples) judges them. A confirmed (ok) one that the version's SQL
     fails (examples.run on the version's empty layer, no model) goes to the compiler's SQL writing call (its prompt,
     prompts.compile_prompt, with a section holding those examples and what the SQL left), which writes the
     sentence's three tries again (compiling.compile_items, force); then the compiler's test on casablanca
     (first.test), the choice among tries that differ with the confirmed examples as what decides (exoapp_checks.py
     choose), a choice of a refused try undone (first.unpick_invalid), and the test again when something was chosen.
     A case whose examples are not confirmed, or pass already, is recorded and the SQL is left. With
     extend.COMPILE_ONLY (the default, @user 2026-11-17) the sentence's SQL is written once (extend.TRIES) and no
     test, choice or test again follows: whether the fix worked is judged by step 7's insertion check alone.
  5. sentence → the developer agent, when the version has one (extend.py's work folder). review/behaviour.md lists
     each app behaviour that differs, as the cause call wrote it, in general terms: code refuses a text that holds a
     row id, a date or a value of the facts table, and the call is asked again (README §개발자 agent: the developer
     sees neither the initial state nor the requests). check_stories.py's FOLLOW_UP with the card first, then ./check,
     sync and extend.py's generator pass (compile, examples, judged, test, choice, test again; compile only with
     extend.COMPILE_ONLY). With extend.COMPILE_ONLY the entries the change compiled get their first valid try right
     after that pass, by the rebuild's rule (step 6): compile only picks no SQL, and step 4 runs the examples on the
     version's empty layer, which needs SQL for every entry. A version without a developer (the first version)
     records these causes unrouted. In a round, step 5 runs before step 4, so the compiler writes SQL for the
     sentences as the developer left them.
  6. rebuild, when 4 or 5 changed anything, as the last generate finishes (extend.py finish, first.py final): the
     examples written and judged once more for a changed item with no confirmed example, every entry left unpicked
     given its first valid try, freeze, what freezing still blocks frozen as it is, the database built. With
     extend.COMPILE_ONLY: no examples again, and the freeze is given no examples or basis judgments
     (extend.freeze_report), so it holds the compiled artifact only.
  7. insert again: insert/ and the initial state kept in version_fix/<r>/insert.before/, and insert.py's loop run
     again from the code it kept (as its try 1; then run, check, at most FIXES fixes), so the next check is of the
     fixed version.
At most ROUNDS rounds; a round that routes nothing, or changes nothing, ends them. What remains is
version_fix/summary.json: the rows the last check still finds not ok with their causes, and the requests of the
request set whose relies_on names a moment of those rows (results.md reports both counts).

Every claude call names its model and effort through ../../shared/eval/llm.py (and the compiler's llmcalls.py); the
compiler steps run in this process with exoapp_additions installed, as the GENERATOR command runs them. Standard
library and this repository's modules only.
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import inspect
import json
import re
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

HERE = Path(__file__).resolve().parent  # experiments/extended_app_success/scripts


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# insert.py first: it imports version_dir, which sets the import path, and hypothesis 3's insert.py as .h3 (the two
# share a name, so ours is loaded by its path).
se_insert = _load("se_insert", HERE / "insert.py")
import version_dir  # noqa: E402
from version_dir import PID, SE, app_of, read_jsonl, requests_of, schema_files, write_jsonl  # noqa: E402

sys.path.insert(0, str(HERE))
import check_stories  # noqa: E402  (its FOLLOW_UP; it imports extend.py, which imports first.py)

version_dir.use_paths()
extend = check_stories.extend
first = extend.first
h3 = se_insert.h3
llm = se_insert.llm
import exoapp_additions  # noqa: E402,F401  (installs what the GENERATOR command has: ../../shared/exoapp_additions.py)
import exoapp_checks  # noqa: E402
from exoapp import compiled, compiling, examples, prompts  # noqa: E402
from exoapp.schema import load as load_schema  # noqa: E402

EFFORT = "high"  # README.md §모델 호출 has no row for these two yet: claude-opus-5-5 · high (원인 가르기, 그 검사)
COMPILER_EFFORT = "high"  # the compiler's own calls (SQL 쓰기, 예시 쓰기), as llmcalls.EFFORT
ROUNDS = 2  # README.md 버전에 넣기, as 3단계: at most two
CAUSES = ("insertion", "compiled_sql", "sentence", "no_place", "held")
# A case goes to the compiler's example writer, which does not see the SQL (../../shared/exoapp/README.md, 예시와 시험)
SQL_WORDS = re.compile(r"\b(?:SQL|NEW\.|OLD\.|trigger|before-phase|after-phase|WHERE)\b")
SHOWN = 1500  # characters of one call's arguments or answer in the trace
TRACE_CAP = 16000
FIRST_TRY = "no call chose among the tries after version_fix.py: the first try the compiler found valid"
AFTER_FIX = "version_fix.py, after its rounds (README.md 버전에 넣기): frozen as it is, with what freezing found"
if extend.COMPILE_ONLY:  # @user 2026-11-17
    FIRST_TRY += "; compile only, no test compared tries"
    AFTER_FIX += "; compile only: no example, test or basis judgment checked it"
BEHAVIOUR = ("ways the app behaves otherwise than using the same app does, found when a user's data was put into it; "
             "each says what the app does and what it should do")

DECIDE_SYSTEM = "You find why an app does not hold what was put into it. Answer with JSON only."
MATERIALS = """A person's data in {title}, {about}, was written as a table of facts, and code put the facts into a version of the app through the app's interface (SQL on its tables), each row at its moment, in the table's order. A check then compared what the app holds with the table and found that the app does not hold what one row says.

The version is made from a state schema: sentences that say what the app keeps and what it does when a row is written (its changes, its rules and the values it fills in by itself). A compiler turned each sentence into SQL that runs on every write; that SQL is below with the sentences.

# The row
{row}

# What the check found
{verdict}: {why}

# What the code sent to the app for this row, in order, with what the app answered
{trace}

# What the app holds now, in the tables this concerns
{state}

# The state schema: the parts about these tables
{schema}

# The compiler's SQL for these sentences ("<kind> <sentence id>": its SQL)
{sql}"""
DECIDE = MATERIALS + """

# What to decide
Say which one of these is the cause:
- "insertion": the code did not put the row in as the app offers to: it wrote a wrong value or the wrong row, skipped what the app could hold, or wrote by itself what the app fills in.
- "compiled_sql": the code did what the row says, a sentence of the state schema says what the app does then, and the SQL the compiler wrote does something else (alone, or together with the SQL of another sentence). Name the sentence whose outcome is not met.
- "sentence": the code did what the row says and the SQL does what its sentences say, but no sentence says what the app does here, or a sentence says otherwise than what doing the same in this app does, as the row and the check describe it.
- "no_place": the row keeps a value or a choice the app has no place or option for, so the app cannot hold it as the row says. That is not a fault of the app.
- "held": the app does hold what the row says, and the check was wrong.

Answer with JSON only:
{{"cause": "insertion" | "compiled_sql" | "sentence" | "no_place" | "held",
  "why": "<two or three sentences: what happened, naming the statement, the sentence id or the value>",
  "sentence": "<compiled_sql: the id of the sentence whose outcome is not met, such as tables.C4; otherwise null>",
  "case": "<compiled_sql: the case in the state schema's terms and without the person's names, titles or text: the kind of rows the write meets and the values that matter in them, the write, and what the sentence says the tables hold after it. It goes to a writer of examples who does not see the SQL, so say nothing of the SQL or of why it fails; otherwise null>",
  "behaviour": "<sentence: one or two sentences, in general terms, saying what the app does here and what doing it in the app does instead (such as: completing a task that repeats leaves its notification, while completing a task removes it); no name, title, date, number or text of the person's data; otherwise null>"}}"""
AGAIN = """

# A check of an earlier answer
An earlier answer was:
{answer}
A reader who checked it against the materials above disagreed: {why}
Decide again from the materials above."""
CHECK_SYSTEM = "You check another reader's finding about why an app does not hold what was put into it. Answer with JSON only."
CHECK = MATERIALS + """

# Another reader's finding
{finding}

# What to check
The causes it chooses from: "insertion" (the code did not put the row in as the app offers), "compiled_sql" (a sentence says what the app does here and the compiler's SQL does otherwise), "sentence" (no sentence says it, or one says otherwise than doing the same in this app does), "no_place" (the row keeps a value or a choice the app has no place for), "held" (the app holds it; the check was wrong). Say whether the finding is right: its cause is the one the materials show; for compiled_sql, the sentence it names is one whose outcome the SQL does not give here and its case would show that; for sentence, its behaviour says what differs, in general terms, with nothing of the person's data.

Answer with JSON only: {{"agree": true or false, "why": "<one or two sentences>", "cause": "<the cause you find, when you disagree; else the same>"}}"""
CASE = """# The case to show
This {kind} was found not to hold in the case below. Write one or two examples of exactly this case: the same kind of rows with the values that matter, the same kind of write, and the rows the tables hold after it as the {kind} says. Use rows, names and text of your own.
{cases}"""
COMPILE = """# Example writes this SQL must give
A reader who did not write this SQL confirmed that the examples below are right for the sentence. SQL written earlier from the sentence alone did not give them: what it left is shown under each. Write the SQL so that each of these writes leaves the rows after it, and every other write still does what the sentence says.

{examples}"""
DECIDES = """The examples below were written for the sentence and confirmed right for it by a reader who wrote neither them nor the SQL. The try whose behaviour gives the rows after each of them is what the sentence means.

{examples}"""


# ── the version folder ─────────────────────────────────────────────────────────────────────────────────────────────
class Folder:
    """A version folder (version_dir.py) with what the compiler steps need: its schema, stem, zone and app, and,
    when it is an extended version (extend.json), its developer's work folder."""

    def __init__(self, folder: Path, work: Path | None = None, developer: bool = True):
        self.dir = folder.resolve()
        manifest = json.loads((self.dir / version_dir.MANIFEST).read_text(encoding="utf-8"))
        self.app, self.zone = manifest["app"], manifest["zone"]
        self.schema, _ = schema_files(self.dir)
        self.stem = self.schema.name.removesuffix(".md")
        self.build = self.schema.parent
        self.fixes = self.dir / "version_fix"
        extended = (self.dir / "extend.json").exists()
        self.work = (work or extend.WORK / self.app) if developer and extended else None

    def beside(self, suffix: str) -> Path:
        return self.build / f"{self.stem}{suffix}"

    def ns(self) -> SimpleNamespace:
        """What first.py's test and freezing helpers read of a version."""
        return SimpleNamespace(dir=self.dir, app=self.app, stem=self.stem, zone=self.zone, schema=self.schema,
                               beside=self.beside)

    def extended(self) -> Any:
        """extend.py's Version of this app, pointed at this folder (its session, sync and generator pass)."""
        v = extend.Version(self.app)
        v.dir, v.build, v.schema, v.work = self.dir, self.build, self.schema, self.work
        return v


def test(f: Folder, again: bool = False) -> dict:
    """first.py's test on casablanca. Its remote folder is the version's path in this repository; a folder outside
    it (a scratch copy) goes to <TEST_ROOT>/<its name>."""
    try:
        f.dir.relative_to(first.DATAACT)
        return first.test(f.ns(), again=again)
    except ValueError:
        pass
    saved = first.DATAACT
    first.DATAACT = f.dir.parent
    try:
        return first.test(f.ns(), again=again)
    finally:
        first.DATAACT = saved


def generator(*args: Any, check: bool = True) -> str:
    return first.run(first.GENERATOR + list(args), check=check, timeout=12 * 3600)


def checks(*args: Any) -> dict:
    return first.as_json(first.run(first.CHECKS + list(args), timeout=12 * 3600))


# ── the round's record ─────────────────────────────────────────────────────────────────────────────────────────────
class Round:
    def __init__(self, f: Folder, r: int):
        self.f, self.r = f, r
        self.dir = f.fixes / str(r)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "round.json"

    def record(self) -> dict:
        return json.loads(self.path.read_text()) if self.path.exists() else {"round": self.r, "steps": {}}

    def done(self, step: str) -> Any:
        return self.record()["steps"].get(step)

    def mark(self, step: str, what: Any) -> Any:
        rec = self.record()
        rec["steps"][step] = {"when": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "what": what}
        self.path.write_text(json.dumps(rec, ensure_ascii=False, indent=1, default=str) + "\n")
        return rec["steps"][step]


# ── 1. leftovers ───────────────────────────────────────────────────────────────────────────────────────────────────
def kept_try(f: Folder) -> int:
    folder = f.dir / "insert"
    chosen = folder / "chosen.json"
    if chosen.exists():
        return json.loads(chosen.read_text())["try"]
    checked = read_jsonl(folder / "check.jsonl")
    if not checked:
        raise SystemExit(f"{folder}: no check yet; run insert.py {f.dir} first")
    return checked[-1]["try"]


def leftovers(f: Folder) -> list[dict]:
    """The rows not ok in the check of the code the version holds."""
    n = kept_try(f)
    rows = [c for c in read_jsonl(f.dir / "insert" / "check.jsonl") if c["try"] == n][-1]["rows"]
    return [v for v in rows if v["verdict"] != "ok"]


def kept_code(f: Folder) -> str:
    n = kept_try(f)
    return next(t["code"] for t in read_jsonl(f.dir / "insert" / "tries.jsonl") if t["try"] == n)


# ── 2. trace ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _short(value: Any, n: int = SHOWN) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= n else text[:n] + f"... ({len(text)} characters)"


class Recorder:
    """apis as the insertion code sees it, every function it calls through it kept with its arguments and answer."""

    def __init__(self, target: Any, log: list[dict], where: str = "apis"):
        self._target, self._log, self._where = target, log, where

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._target, name)
        where = f"{self._where}.{name}"
        if not inspect.isroutine(attr):
            return Recorder(attr, self._log, where)

        def call(*args: Any, **kwargs: Any) -> Any:
            rec: dict[str, Any] = {"call": where, "args": _short([*args, *([kwargs] if kwargs else [])])}
            self._log.append(rec)
            try:
                result = attr(*args, **kwargs)
            except Exception as e:  # noqa: BLE001 - the app's refusal is what the trace is for; it goes on up
                rec["error"] = str(e)[:SHOWN]
                raise
            rec["answer"] = _short(result)
            return result

        return call


def trace(fx: Any, code: str, want: set[str]) -> dict[str, dict]:
    """The code run once more as put_person runs it (../h3/scripts/insert.py), into a fresh database of the
    version; for the rows in want, what it sent through apis and how the row ended."""
    namespace: dict[str, Any] = {"NoPlace": h3.NoPlace, "__name__": "insert_code"}
    exec(compile(code + se_insert.WHERE, "<insert code, traced>", "exec"), namespace)  # noqa: S102
    put = namespace["put"]
    todo = se_insert.as_events(fx.table)
    moments = [datetime.fromisoformat(e["at"]) for e in todo]
    out: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="vf_trace_") as tmp:
        fresh = Path(tmp) / "fresh.db"
        fx.frame.fresh_db(fresh, fx.pid)
        iface = fx.frame.interface(fresh, Path(tmp) / "w", moments[0])
        keys: dict[str, Any] = {}
        try:
            for e, at in zip(todo, moments):
                iface.moment(at)
                log: list[dict] = []
                apis = Recorder(iface.apis, log) if e["id"] in want else iface.apis
                end = "put in"
                try:
                    put(apis, json.loads(json.dumps(e)), keys)
                except h3.NoPlace as x:
                    end = f"skipped by the code (NoPlace): {x}"
                except Exception as x:  # noqa: BLE001 - kept as the row's end, as put_person keeps it
                    end = f"failed: {type(x).__name__}: {str(x)[:300]}"
                if e["id"] in want:
                    out[e["id"]] = {"calls": log, "end": end}
        finally:
            iface.close()
    return out


def trace_text(t: dict) -> str:
    lines = []
    for i, c in enumerate(t["calls"], 1):
        said = f"error: {c['error']}" if "error" in c else f"answer: {c.get('answer')}"
        lines.append(f"{i}. {c['call']}({c['args']}) -> {said}")
    text = "\n".join(lines) or "(nothing sent)"
    if len(text) > TRACE_CAP:
        text = text[:TRACE_CAP] + "\n... (cut)"
    return f"{text}\nThe row ended: {t['end']}"


# ── 3. cause ───────────────────────────────────────────────────────────────────────────────────────────────────────
class Context:
    """What the cause calls see of the version: its tables' part of the state schema, the compiler's SQL, and what
    the app holds."""

    def __init__(self, f: Folder, fx: Any):
        self.f, self.fx = f, fx
        self.schema = load_schema(f.schema)
        self.app = self.schema.name
        self.tables = [t.name for t in self.schema.tables]
        self.items_table = json.loads((f.dir / version_dir.MANIFEST).read_text())["items"]["table"]
        text = f.schema.read_text(encoding="utf-8")
        self.sections = {}
        for part in re.split(r"(?m)^(?=## )", text):
            for t in self.tables:
                if re.match(rf"## {re.escape(self.app)}\.{re.escape(t)}\b(?![.\w])", part):
                    self.sections[t] = part.rstrip()
        self.art = compiled.load(f.beside(".compiled.json"))
        self.state = h3.state_text(fx.frame, fx.db)
        self.statements = {s.id for s in self.schema.statements()}

    def tables_in(self, text: str) -> list[str]:
        return [t for t in self.tables
                if re.search(rf"(?<![\w.])(?:{re.escape(self.app)}\.)?{re.escape(t)}\b(?![.\w])", text)]

    def concern(self, verdict: dict, t: dict) -> list[str]:
        """The tables a row concerns: those its trace and its check name, else the items' table."""
        found = self.tables_in(json.dumps(t["calls"], ensure_ascii=False) + " " + verdict.get("why", ""))
        return found or [self.items_table]

    def state_of(self, tables: list[str]) -> str:
        blocks, keep = [], False
        for line in self.state.splitlines():
            if not line.startswith("  "):
                keep = line.split(" (", 1)[0] in tables
            if keep:
                blocks.append(line)
        return "\n".join(blocks)

    def schema_of(self, tables: list[str]) -> tuple[str, str]:
        """The tables' sections, then the sentences of other tables that name one of them; and the compiler's SQL
        of every change, rule and filled value among them."""
        named = [f"{self.app}.{t}" for t in tables]
        others = [e for e in self.art["entries"] if e["table"] not in tables and e["kind"] in ("effect", "check")
                  and any(n in (e.get("source") or "") for n in named)]
        parts = [self.sections.get(t, f"## {self.app}.{t} (no section)") for t in tables]
        if others:
            parts.append("## Sentences of other tables that name these\n\n" +
                         "\n".join(f"- `{e['id']}` {e.get('source', '')}" for e in others))
        mine = [e for e in self.art["entries"] if e["table"] in tables and e["kind"] in ("effect", "check", "fill")]
        sql = "\n".join(f"- {e['kind']} {e['id']}: " + (json.dumps(e["sql"], ensure_ascii=False)
                                                       if e.get("sql") is not None else "(no SQL)")
                        for e in mine + others)
        return "\n\n".join(parts), sql

    def materials(self, row: dict, verdict: dict, t: dict) -> dict[str, str]:
        tables = self.concern(verdict, t)
        schema, sql = self.schema_of(tables)
        info = self.fx.info
        return {"title": info["title"], "about": info["about"], "row": se_insert.fact_text(row),
                "verdict": verdict["verdict"], "why": verdict.get("why", ""), "trace": trace_text(t),
                "state": self.state_of(tables), "schema": schema, "sql": sql}


def leaks(text: str, table: dict) -> list[str]:
    """What of the facts table a text for the developer holds: a row id, a row's date, or a value of six or more
    characters with a letter."""
    found = sorted(set(re.findall(r"\bF\d{3}\b", text)))
    low = text.lower()
    for r in table["rows"]:
        if r["when"][:10] in text:
            found.append(r["when"][:10])
        for part in r["values"].split(";"):
            value = part.partition("=")[2].strip()
            if len(value) >= 6 and re.search(r"[A-Za-z]", value) and value.lower() in low:
                found.append(value)
    return sorted(set(found))


def decide_one(ctx: Context, row: dict, verdict: dict, t: dict, again: tuple[dict, str] | None = None) -> dict:
    m = ctx.materials(row, verdict, t)
    prompt = DECIDE.format(**m)
    if again:
        prompt += AGAIN.format(answer=json.dumps(again[0], ensure_ascii=False), why=again[1])
    problems: list[str] = []
    for _ in range(3):  # an answer that breaks the form is asked once more, then twice
        text, meta = llm.claude(prompt + ("\n\nYour last answer could not be used: " + "; ".join(problems)
                                          if problems else ""), DECIDE_SYSTEM, effort=EFFORT)
        try:
            got = llm.parse_json(text)
        except ValueError as e:
            problems = [f"no JSON: {e}"]
            continue
        problems = []
        cause = got.get("cause")
        if cause not in CAUSES:
            problems.append(f"cause must be one of {CAUSES}")
        if cause == "compiled_sql" and (got.get("sentence") not in ctx.statements or not got.get("case")):
            problems.append("compiled_sql needs the id of a sentence of the state schema and the case")
        elif cause == "compiled_sql" and SQL_WORDS.search(got["case"]):
            problems.append("the case speaks of the SQL (it goes to a writer who does not see it); say only the "
                            "rows, the write and what the sentence says the tables hold after it")
        if cause == "sentence":
            if not got.get("behaviour"):
                problems.append("sentence needs the behaviour")
            else:
                leaked = leaks(got["behaviour"], ctx.fx.table)
                if leaked:
                    problems.append(f"the behaviour holds the person's data ({', '.join(leaked)}); say it in "
                                    "general terms")
        if not problems:
            return {**{k: got.get(k) for k in ("cause", "why", "sentence", "case", "behaviour")}, "meta": meta}
    raise RuntimeError(f"{row['id']}: no usable cause after three answers: {problems}")


def check_one(ctx: Context, row: dict, verdict: dict, t: dict, finding: dict) -> dict:
    shown = {k: finding.get(k) for k in ("cause", "why", "sentence", "case", "behaviour") if finding.get(k)}
    text, meta = llm.claude(CHECK.format(**ctx.materials(row, verdict, t), finding=json.dumps(shown, ensure_ascii=False,
                                                                                              indent=1)),
                            CHECK_SYSTEM, effort=EFFORT)
    got = llm.parse_json(text)
    return {"agree": bool(got.get("agree")), "why": got.get("why", ""), "cause": got.get("cause"), "meta": meta}


def cause_of(ctx: Context, row: dict, verdict: dict, t: dict) -> dict:
    """Decided, checked, and once more when the check disagrees; still disputed is "split"."""
    tries = []
    d = decide_one(ctx, row, verdict, t)
    c = check_one(ctx, row, verdict, t, d)
    tries.append({"decided": d, "checked": c})
    if not c["agree"]:
        shown = {k: d.get(k) for k in ("cause", "why", "sentence", "case", "behaviour") if d.get(k)}
        d = decide_one(ctx, row, verdict, t, again=(shown, c["why"]))
        c = check_one(ctx, row, verdict, t, d)
        tries.append({"decided": d, "checked": c})
    final = d["cause"] if c["agree"] else "split"
    return {"id": row["id"], "verdict": verdict["verdict"], "check_why": verdict.get("why", ""), "cause": final,
            "sentence": d.get("sentence") if final == "compiled_sql" else None,
            "case": d.get("case") if final == "compiled_sql" else None,
            "behaviour": d.get("behaviour") if final == "sentence" else None,
            "tables": ctx.concern(verdict, t), "tries": tries}


def causes(rd: Round, context: Callable[[], Context], rows: dict[str, dict], left: list[dict], traced: dict,
           workers: int) -> list[dict]:
    """Step 3 for the rows with no cause recorded yet; context() reads the version, only when such a row is left."""
    path = rd.dir / "causes.jsonl"
    have = {c["id"]: c for c in read_jsonl(path)}
    todo = [v for v in left if v["id"] not in have]
    if todo:
        ctx = context()

        def one(v: dict) -> dict:
            return cause_of(ctx, rows[v["id"]], v, traced[v["id"]])

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for c in pool.map(one, todo):
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(c, ensure_ascii=False) + "\n")
                have[c["id"]] = c
                print(f"{c['id']}: {c['cause']}" + (f" ({c['sentence']})" if c.get("sentence") else ""), flush=True)
    return [have[v["id"]] for v in left]


# ── 4. compiled_sql: the compiler ──────────────────────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def added(name: str, section: str):
    """The compiler's prompt `name` (prompts.examples_prompt or prompts.compile_prompt) with a section after it, for
    the calls made inside."""
    original = getattr(prompts, name)

    def with_section(*args: Any, **kwargs: Any) -> tuple[str, str]:
        prompt, system = original(*args, **kwargs)
        return prompt + "\n\n" + section, system

    setattr(prompts, name, with_section)
    try:
        yield
    finally:
        setattr(prompts, name, original)


def case_examples(f: Folder, rd: Round, sentence: str, cases: list[str]) -> list[str]:
    """The compiler's example writing call for the sentence, told the case; its examples appended unchecked. Returns
    their ids."""
    schema = load_schema(f.schema)
    statement = next(s for s in schema.statements() if s.id == sentence)
    kind = "rule" if statement.kind == "R" else "change"
    path = f.beside(".examples.jsonl")
    rows = examples.load(path)
    fresh: list[dict] = []
    with added("examples_prompt", CASE.format(kind=kind, cases="\n".join(f"- {c}" for c in cases))):
        summary = examples.write_examples(schema, fresh, effort=COMPILER_EFFORT, workers=1, zone=f.zone,
                                          only={sentence}, prompt_log=f.beside(".prompts.jsonl"))
    taken = {e["id"] for e in rows}
    ids = []
    for e in fresh:
        n = 1
        while f"{sentence}#{n}" in taken:
            n += 1
        e["id"] = f"{sentence}#{n}"
        e["written_for"] = f"version_fix.py round {rd.r}: a case the initial state showed"
        taken.add(e["id"])
        ids.append(e["id"])
    examples.save(path, rows + fresh)
    if not ids:
        print(f"{sentence}: the example writing call gave no usable example: {summary}", flush=True)
    return ids


def run_examples(f: Folder, ids: list[str]) -> dict[str, dict]:
    """The examples on the version's empty layer as it is (examples.run), no model."""
    schema = load_schema(f.schema)
    art = compiled.load(f.beside(".compiled.json"))
    by_id = {e["id"]: e for e in examples.load(f.beside(".examples.jsonl"))}
    out = {}
    with tempfile.TemporaryDirectory(prefix="vf_examples_") as tmp:
        template = Path(tmp) / "template.db"
        examples.empty_layer(schema, art, template, zone=f.zone)
        for i in ids:
            res = examples.run(template, by_id[i], Path(tmp))
            out[i] = {"passed": res["passed"], "problems": res["problems"], "set_up": res.get("set_up")}
    return out


def to_compiler(f: Folder, rd: Round, found: list[dict]) -> dict:
    """Step 4 for every sentence the causes name."""
    by_sentence: dict[str, list[dict]] = {}
    for c in found:
        by_sentence.setdefault(c["sentence"], []).append(c)
    what: dict[str, Any] = {"sentences": {}}
    failing: dict[str, list[tuple[dict, list[str]]]] = {}
    for sentence, cs in sorted(by_sentence.items()):
        step = f"examples {sentence}"
        done = rd.done(step)
        ids = done["what"]["ids"] if done else rd.mark(step, {"ids": case_examples(
            f, rd, sentence, [c["case"] for c in cs]), "rows": [c["id"] for c in cs]})["what"]["ids"]
        what["sentences"][sentence] = {"rows": [c["id"] for c in cs], "examples": ids}
    if not rd.done("judged"):
        rd.mark("judged", checks("examples", f.schema, "--zone", f.zone, "--workers", "4"))
    by_id = {e["id"]: e for e in examples.load(f.beside(".examples.jsonl"))}
    for sentence, w in what["sentences"].items():
        ok = [i for i in w["examples"] if by_id.get(i, {}).get("check") == "ok"]
        w["confirmed"] = ok
        w["judged_wrong"] = {i: by_id[i].get("note", "") for i in w["examples"] if by_id.get(i, {}).get("check") == "wrong"}
        if not ok:
            w["left"] = "no example of the case was confirmed; its SQL is left as it is"
            continue
        ran = rd.done(f"ran {sentence}") or rd.mark(f"ran {sentence}", run_examples(f, ok))
        w["before"] = ran["what"]
        fails = [(by_id[i], r["problems"] or [r.get("set_up") or "failed"]) for i, r in ran["what"].items()
                 if not r["passed"]]
        if not fails:
            w["left"] = "the version's SQL already gives the confirmed examples; its SQL is left as it is"
            continue
        failing[sentence] = fails
    for sentence, fails in failing.items():
        step = f"compiled {sentence}"
        if rd.done(step):
            continue
        shown = "\n\n".join(exoapp_checks._example_text(e) + "\n  what the earlier SQL left: " + "; ".join(p)
                            for e, p in fails)
        schema = load_schema(f.schema)
        art = compiled.load(f.beside(".compiled.json"))
        with added("compile_prompt", COMPILE.format(examples=shown)):
            summary = compiling.compile_items(schema, art, tries=extend.TRIES, effort=COMPILER_EFFORT, workers=3,
                                              only={sentence}, force=True, prompt_log=f.beside(".prompts.jsonl"))
        compiled.save(art, f.beside(".compiled.json"))
        rd.mark(step, first.brief(summary))
        what["sentences"][sentence]["compiled"] = first.brief(summary)
    if failing and extend.COMPILE_ONLY:  # no test, choice or test again: step 7 judges the fix (@user 2026-11-17)
        what["rewritten"] = sorted(failing)
    elif failing:
        decides = rd.dir / "decides.md"
        decides.write_text(DECIDES.format(examples="\n\n".join(
            exoapp_checks._example_text(by_id[i]) for s in failing for i in what["sentences"][s]["confirmed"])) + "\n")
        if not rd.done("test"):
            rd.mark("test", test(f))
        if not rd.done("chosen"):
            chosen = checks("choose", f.schema, "--basis-text", decides)
            rd.mark("chosen", {**chosen, "unpicked_invalid": first.unpick_invalid(f.ns())})
        if rd.done("chosen")["what"].get("picked") and not rd.done("test_again"):
            rd.mark("test_again", test(f, again=True))
        what["rewritten"] = sorted(failing)
    return what


# ── 5. sentence: the developer agent ───────────────────────────────────────────────────────────────────────────────
def to_developer(f: Folder, rd: Round, found: list[dict]) -> dict:
    behaviours = sorted({c["behaviour"].strip() for c in found})
    for b in behaviours:  # the decide call was asked again until none leaked; checked once more before it goes out
        leaked = leaks(b, se_insert.facts_of(rd.facts))
        if leaked:
            raise SystemExit(f"a behaviour for the developer holds the facts table's data ({leaked}): {b}")
    (rd.dir / "behaviour.md").write_text("\n\n".join(f"## Behaviour {i}\n\n{b}" for i, b in
                                                    enumerate(behaviours, 1)) + "\n")
    if f.work is None:
        return {"behaviours": len(behaviours), "left": "this version has no developer agent (not an extended "
                                                      "version, or --no-developer); the causes stay unrouted"}
    v = f.extended()
    if not rd.done("developer"):
        review = f.work / "review"
        shutil.rmtree(review, ignore_errors=True)
        review.mkdir(parents=True)
        shutil.copyfile(rd.dir / "behaviour.md", review / "behaviour.md")
        card = extend.brief.developer()
        text = f"You are {card['name']}. {card['card']}\n\n" + check_stories.FOLLOW_UP.format(
            found=f"- review/behaviour.md: {len(behaviours)} {BEHAVIOUR}")
        extend.session(v, text, "version-fix", rd.r)
        extend.until_checked(v, rd.r, "version-fix")
        rd.mark("developer", {"files": extend.sync(v)})
        shutil.rmtree(rd.dir / "review", ignore_errors=True)
        shutil.copytree(review, rd.dir / "review")
    if not rd.done("generator_pass"):
        rd.mark("generator_pass", extend.generator_pass(v))
    if extend.COMPILE_ONLY and not rd.done("first_tries"):  # step 4's examples need SQL for every entry
        with fix_notes():
            rd.mark("first_tries", first.first_tries(f.ns()))
    return {"behaviours": len(behaviours), "developer": True}


# ── 6. rebuild ─────────────────────────────────────────────────────────────────────────────────────────────────────
@contextlib.contextmanager
def fix_notes():
    """first.py's notes while this script picks a try or freezes: a pick or a freeze records version_fix.py."""
    saved = first.FIRST_TRY, first.AFTER_ROUNDS
    first.FIRST_TRY, first.AFTER_ROUNDS = FIRST_TRY, AFTER_FIX
    try:
        yield
    finally:
        first.FIRST_TRY, first.AFTER_ROUNDS = saved


def rebuild(f: Folder) -> dict:
    """The last generate's finishing (first.py final, extend.py finish) for what this round changed: examples once
    more for an item left unfrozen with no confirmed example, first valid tries, freeze, the rest frozen as it is,
    the database built."""
    ns = f.ns()
    with fix_notes():
        if extend.COMPILE_ONLY:
            return rebuild_compiled(f, ns)
        what: dict[str, Any] = {}
        art = compiled.load(f.beside(".compiled.json"))
        open_items = {e["id"] for e in art["entries"] if not e.get("frozen")}
        again = [i for i in first.without_confirmed(ns) if i in open_items]
        if again:
            what["examples_again"] = again
            path = f.beside(".examples.jsonl")
            rows = examples.load(path)
            current = {id(e) for e in examples.current(load_schema(f.schema), rows)}
            examples.save(path, [e for e in rows if not (id(e) in current and e["item"] in set(again))])
            generator("examples", f.schema, "--zone", f.zone, "--effort", COMPILER_EFFORT, "--only", *again)
            what["judged_again"] = checks("examples", f.schema, "--zone", f.zone)
        what["first_tries"] = first.first_tries(ns)
        report = first.as_json(generator("freeze", f.schema, "--zone", f.zone, check=False))
        what["freeze"] = {"frozen": report.get("frozen"), "blocked": report.get("blocked")}
        if report.get("blocked"):
            what["frozen_as_is"] = first.freeze_rest(ns, report["blocked"])
        db = f.beside(".db")
        db.unlink(missing_ok=True)
        built = generator("build", f.schema, f.beside(".compiled.json"), "--out", db, "--zone", f.zone, check=False)
        what["build"] = {"ok": db.exists(), "report": first.brief(first.as_json(built)) if db.exists()
                         else built[-2000:]}
        if not db.exists():
            raise SystemExit(f"the version does not build after the fix: {built[-1500:]}")
        return what


def rebuild_compiled(f: Folder, ns: SimpleNamespace) -> dict:
    """Compile only (@user 2026-11-17): first valid tries, freeze with what the compiled artifact holds
    (extend.freeze_report), what it blocks frozen as it is, the database built."""
    what: dict[str, Any] = {"compile_only": True, "first_tries": first.first_tries(ns)}
    report = extend.freeze_report(f.schema, f.zone)
    blocked = report.get("blocked") or {}
    what["freeze"] = {"frozen": report.get("frozen"), "blocked": len(blocked),
                      "reasons": extend.blocked_reasons(blocked)}
    if blocked:
        what["frozen_as_is"] = first.freeze_rest(ns, blocked)
        if what["frozen_as_is"]["no_sql"]:
            required = {e["kind"] + " " + e["id"] for e in compiled.load(f.beside(".compiled.json"))["entries"]
                        if e.get("required")}
            stuck = [k for k in what["frozen_as_is"]["no_sql"] if k in required]
            if stuck:
                raise SystemExit(f"entries the layer needs have no SQL after the fix: {stuck}")
    db = f.beside(".db")
    db.unlink(missing_ok=True)
    built = generator("build", f.schema, f.beside(".compiled.json"), "--out", db, "--zone", f.zone, check=False)
    what["build"] = {"ok": db.exists(), "report": first.brief(first.as_json(built)) if db.exists() else built[-2000:]}
    if not db.exists():
        raise SystemExit(f"the version does not build after the fix: {built[-1500:]}")
    return what


# ── 7. insert again ────────────────────────────────────────────────────────────────────────────────────────────────
def insert_again(f: Folder, rd: Round, facts: Path, workers: int) -> dict:
    """insert/ and the initial state kept in <round>/insert.before/, and insert.py's loop run again from the code it
    kept (its try 1), so the next check is of the fixed version."""
    folder, before = f.dir / "insert", rd.dir / "insert.before"
    if not before.exists():
        code = kept_code(f)
        shutil.copytree(folder, before)
        db = f.dir / "userdb" / f"{PID}.db"
        if db.exists():
            shutil.copyfile(db, before / db.name)
        shutil.rmtree(folder)
        write_jsonl(folder / "tries.jsonl", [{"try": 1, "code": code, "meta": {
            "carried": f"version_fix.py round {rd.r}: the code kept before the version was fixed"}}])
        (folder / "code.py").write_text(code, encoding="utf-8")
    last = se_insert.Facts(f.dir, facts, PID, f.dir).go(workers)
    return {"try": last["try"], "problems": len(last["problems"])}


# ── what remains ───────────────────────────────────────────────────────────────────────────────────────────────────
MOMENT = re.compile(r"(\d{4}-\d{2}-\d{2})(?: [A-Za-z]{3})? (\d{2}:\d{2})")


def relying(f: Folder, moments: set[str]) -> list[str]:
    """The requests (not left out) whose relies_on names one of the moments: the version's request set, else track
    A's."""
    path = f.dir / "request_set.jsonl"
    rows = read_jsonl(path) if path.exists() else requests_of(f.app)
    out = []
    for r in rows:
        if r.get("excluded"):
            continue
        said = {f"{m[1]} {m[2]}" for m in (MOMENT.match(str(x).strip()) for x in r.get("relies_on") or []) if m}
        if said & moments:
            out.append(r["cid"])
    return out


def summary(f: Folder, facts: Path, rounds: list[dict]) -> dict:
    table = se_insert.facts_of(facts)
    when = {r["id"]: r["when"] for r in table["rows"]}
    left = leftovers(f)
    last_cause: dict[str, str] = {}
    for rd in rounds:
        for c in rd.get("causes", []):
            last_cause[c["id"]] = c["cause"]
    rows = [{"id": v["id"], "verdict": v["verdict"], "why": v.get("why", ""),
             "cause": last_cause.get(v["id"], "not decided (new after the last round's fix)")} for v in left]
    requests = relying(f, {when[v["id"]] for v in left})
    out = {"rounds": rounds, "left": rows, "rows_left": len(rows), "requests_relying": requests,
           "requests_relying_count": len(requests),
           "split": [r["id"] for r in rows if r["cause"] == "split"]}
    (f.fixes / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    return out


# ── the order ──────────────────────────────────────────────────────────────────────────────────────────────────────
def one_round(f: Folder, r: int, facts: Path, a: argparse.Namespace) -> dict:
    rd = Round(f, r)
    rd.facts = facts
    if rd.done("end"):
        return rd.done("end")["what"]
    table = se_insert.facts_of(facts)
    rows = {x["id"]: x for x in table["rows"]}
    got = rd.done("leftovers")
    if got is None:
        left = json.loads(Path(a.leftovers).read_text()) if a.leftovers and r == 1 else leftovers(f)
        left = [v for v in left if v["verdict"] != "ok" and (not a.only or v["id"] in set(a.only))]
        got = rd.mark("leftovers", left)
    left = got["what"]
    print(f"round {r}: {len(left)} rows not ok", flush=True)
    if not left:
        return rd.mark("end", {"leftovers": 0, "routed": False})["what"]
    # The version is read (insert.Facts, Context) only when a step still needs it: a round resumed after its developer
    # step holds entries the rebuild has not frozen yet, and the version does not load then.
    made: dict[str, Any] = {}

    def fx() -> Any:
        if "fx" not in made:
            made["fx"] = se_insert.Facts(f.dir, facts, PID, f.dir)
        return made["fx"]

    traced_path = rd.dir / "trace.json"
    if not traced_path.exists():
        traced_path.write_text(json.dumps(trace(fx(), kept_code(f), {v["id"] for v in left}), ensure_ascii=False,
                                          indent=1) + "\n")
    traced = json.loads(traced_path.read_text())
    found = causes(rd, lambda: Context(f, fx()), rows, left, traced, a.workers)
    counts = {k: sum(c["cause"] == k for c in found) for k in (*CAUSES, "split")}
    to_sql = [c for c in found if c["cause"] == "compiled_sql"]
    to_dev = [c for c in found if c["cause"] == "sentence"]
    what: dict[str, Any] = {"leftovers": len(left), "counts": counts,
                            "causes": [{k: c[k] for k in ("id", "cause", "sentence", "behaviour")} for c in found]}
    if a.decide_only or not (to_sql or to_dev):
        what["routed"] = False
        return rd.mark("end", what)["what"] if not a.decide_only else what
    changed = False
    if to_dev:
        what["developer"] = to_developer(f, rd, to_dev)
        changed |= bool(what["developer"].get("developer"))
    if to_sql:
        what["compiler"] = to_compiler(f, rd, to_sql)
        changed |= bool(what["compiler"].get("rewritten"))
    what["routed"] = True
    what["changed"] = changed
    if not changed:
        return rd.mark("end", what)["what"]
    if not rd.done("rebuild"):
        rd.mark("rebuild", rebuild(f))
    if not rd.done("insert"):
        rd.mark("insert", insert_again(f, rd, facts, a.workers))
    what["insert"] = rd.done("insert")["what"]
    return rd.mark("end", what)["what"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("version", type=Path)
    ap.add_argument("--facts", type=Path, help="default: ../apps/<app>/facts/table.json")
    ap.add_argument("--rounds", type=int, default=ROUNDS)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--leftovers", help="round 1's not-ok rows from this list of check verdicts instead of insert/")
    ap.add_argument("--only", nargs="*", help="these rows only (a test)")
    ap.add_argument("--decide-only", action="store_true", help="steps 1-3 of round 1 only (a test)")
    ap.add_argument("--work", type=Path, help="the developer's work folder (default: extend.py's)")
    ap.add_argument("--no-developer", action="store_true", help="leave sentence causes unrouted (a test)")
    a = ap.parse_args()
    f = Folder(a.version, a.work, developer=not a.no_developer)
    facts = (a.facts or SE / "apps" / app_of(f.dir) / "facts" / "table.json").resolve()
    rounds = []
    for r in range(1, min(a.rounds, ROUNDS) + 1):
        what = one_round(f, r, facts, a)
        rounds.append({"round": r, **what, "causes": [
            {"id": c["id"], "cause": c["cause"]} for c in read_jsonl(f.fixes / str(r) / "causes.jsonl")]})
        if a.decide_only or not what.get("changed"):
            break
    if a.decide_only:
        print(json.dumps(rounds[-1]["counts"], ensure_ascii=False))
        return
    out = summary(f, facts, rounds)
    print(json.dumps({"rows_left": out["rows_left"], "requests_relying": out["requests_relying_count"],
                      "split": out["split"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
