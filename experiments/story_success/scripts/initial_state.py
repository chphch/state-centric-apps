"""The initial state of one condition (../README.md §초기 상태): the app's facts table put into the condition's app
through its own interface, by code a `claude -p` call writes (초기 상태 넣는 코드 쓰기) and checked against the table by
other calls (넣은 결과 대조), as ../../extended_app_success/scripts/insert.py does on its versions. Run it on
casablanca, where the conditions' PostgreSQL servers are. Needs psycopg 3 (casablanca's python3).

    python3 -I scripts/initial_state.py prepare --app wger --cond c3     the database the facts go into
    python3 -I scripts/initial_state.py insert  --app wger --cond c3 [--workers 6] [--rerun]
    python3 -I scripts/initial_state.py finish  --app joplin --cond c3   the condition's finish step on the kept database
                                                                          (pgapp.Spec.finish), checked again
    python3 -I scripts/initial_state.py freeze  --app wger --cond c3     the start database, its dump and hashes
    python3 -I scripts/initial_state.py restore --app wger --cond c3     the start database again from its dump
    python3 -I scripts/initial_state.py pool-template --app wger          condition 1's: condition 2's start rows in
                                                                          the API pool's own PostgreSQL
    python3 -I scripts/initial_state.py pool-media --app wger             condition 1's media files (wger: the
                                                                          exercise images its start rows name)

What is the reference's. The prompts are insert.py's WRITE, CHECK and its code-line wrapper, read from that file's
text (not imported: it loads hypothesis 3's SQLite layer) with the edits EDITS lists, each of which must match once:
the interface is the PostgreSQL agent interface the requesting agent gets (the state documentation), and the rules of
../README.md §초기 상태 that insert.py's track had no need of (other people's writes, results the app computes,
totals, what the person's devices only keep). The loop is insert.py's: write (EFFORT), run, check (CHECK_EFFORT, CHUNK
rows a call), fix at most FIXES times, keep the code with the fewest problems.

The steps, resumed from OUT/<app>/<cond>/insert/:
  prepare  a copy of the condition's template (pgapp.CONDITIONS) without its rows of the person that are not the
           person's data (Spec.clean), the person's account given the name and sign-up time the facts' sign-up row
           gives (Spec.person_account: the deployment makes it under its own name, at its own time), with the
           condition's app state built over it (runtime_tester.build_port: the users' login roles, the clock stopped
           at the first row's moment): database ss_<app>_<cond>_load0.
  insert   1. write: one call gets the app's name and what it is, the state documentation (pgapp.Cond.documentation),
              the two calls beyond the person's (apis.app.execute, apis.account) and the whole facts table, and writes
              `def put(apis, fact, keys)` (tries.jsonl, code.py);
           2. run: every row through the code into a fresh copy of load0, the clock set to the row's moment first
              (pgapp.local_moment of its "when" in the table's zone): apis.sql is the person's agent interface,
              apis.app the app's own writes, apis.account(username) another person's interface (pgapp.Writes);
              NoPlace skips a row with its reason; any other exception fails it (run.jsonl);
           3. check: calls that wrote neither the app nor the code each get the person's view of what the app holds
              (pgapp.state_text against load0) and CHUNK rows with what the code skipped of them; per row ok, missing
              or wrong (check.jsonl);
           4. fix: failed rows and rows not ok go back to the writing call with its code; 2 and 3 again, at most
              FIXES times; the code with the fewest problems is kept and its database renamed ss_<app>_<cond>_loaded
              (chosen.json).
  freeze   ss_<app>_<cond>_start: a copy of the loaded database with the clock at the runs' moment (the table's
           "today" and "time"), the server-side queues drained there as every run's are (pgapp.drain), then its
           stored tables' hashes (start.tables.json, ../harness/capture.py), a dump (start.dump, pg_dump's custom
           format, with its sha256) and start.json.

A mismatch the fixes leave that comes from the app not doing what its sentence says is a finding for that app's
builder: the condition's app is frozen and is not changed here (../README.md §앱을 만들고 얼리기).
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's folder out
import pgapp  # noqa: E402  (sets the import path: the harness, the app builder, the shared code)
import env  # noqa: E402

import llm  # noqa: E402  (../../shared/eval/llm.py, after pgapp's path)

EFFORT = "medium"  # ../README.md §모델 호출: 초기 상태 넣는 코드 쓰기
CHECK_EFFORT = "medium"  # the same row: 넣은 결과 대조
FIXES = 2
CHUNK = 60  # rows a check call judges
WRITE_TIMEOUT = 3600  # seconds: the code for a whole facts table is a long answer (llm.claude's default is 1200)
CHECK_TIMEOUT = 1800
NOTHING = "nothing to put in"
ALLOWED = ("json", "re", "datetime", "math")
REFERENCE = pgapp.SS.parent / "extended_app_success" / "scripts" / "insert.py"


def reference_strings(path: Path, names: tuple[str, ...]) -> dict[str, str]:
    """The string constants `names` of a script, read from its text without running it."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in names:
                found[node.targets[0].id] = ast.literal_eval(node.value)
    missing = [n for n in names if n not in found]
    if missing:
        raise SystemExit(f"{path}: no string constant {', '.join(missing)}")
    return found


REF = reference_strings(REFERENCE, ("SYSTEM", "WRITE", "CHECK_SYSTEM", "CHECK", "WHERE"))
AGAIN = """

Your code was:
```python
{code}
```

Running it and checking what went in found these problems:
{problems}

Write the whole code again, in one ```python block."""  # hypothesis 3's insert.py AGAIN, as insert.py imports it

# (prompt, old, new): each old text must be in the reference's prompt exactly once
EDITS = [
    ("WRITE", "with the moment of each.", "with the moment of each, in the person's local time ({person_zone})."),
    ("WRITE", "\"when\": \"YYYY-MM-DD HH:MM\", the moment, in the person's local time,",
     "\"when\": \"YYYY-MM-DD HH:MM\", the moment, in the person's local time ({person_zone}),"),
    ("WRITE", "- Use only {how}.",
     "- The app keeps its dates and times in its own time zone, which its interface names; the rows' moments are the "
     "person's local time. Write a moment as a time with its zone (such as '2026-06-13 20:05 {person_zone}'), and a "
     "day or a time of day that the person enters as the person gives it.\n- Use only {how}."),
    ("WRITE", "\n- When the app has no place for what a row keeps,",
     "\n- Other people: what a row says another person of the app did (shared a public routine, added a picture as "
     "its author) is that person's own write: apis.account(\"<their username>\") gives their interface, with the "
     "same .sql.execute, acting as them, and makes their account the way the app's deployment makes accounts when "
     "there is none with that username yet. Use it only for what the row says that person did; everything the "
     "person did goes through apis.sql.execute.\n"
     "- What the app computes: when a row gives, as a value, a result that the app computes from the data and stores "
     "by itself (an award it grants, statistics it keeps, a recognition result), the app stores such results in a "
     "table, and the person's writes do not make the app store that value, write it as the app does: "
     "apis.app.execute(sql, params=None) runs one statement as the app itself on its full tables, each written "
     "{full} (the tables and columns of {prefix}.<table> with every user's rows), and the state constraints "
     "still check it.\n"
     "- What the app copies from an outside database: rows of a catalogue that the app keeps as it copies it from "
     "an outside database (the songs, releases and artists of a music database, the products of a food database), "
     "which no user's write makes, go in as the app writes them, with apis.app.execute: only those that the table "
     "names or that its rows point at, as that database would give them, before the rows that point at them. A "
     "number of such rows that a row gives (how many products the database holds) makes no rows: this rule, not "
     "the one on totals below, decides a catalogue's rows.\n"
     "- Roles: when a row says the person or another person holds a role in the app (a trusted contributor, a "
     "moderator, an administrator) that the app's administrators grant outside its interface (its docs name the "
     "tables of permissions and groups that hold such roles, and the app's users cannot write them), grant it as the "
     "administrators do, with apis.app.execute, at that row's moment, before the rows that need it. Use apis.app."
     "execute for nothing but such roles and the results and catalogue rows above.\n"
     "- Totals: when a row gives only a total (a number of sessions, sets or entries, or a sum) of things the app "
     "keeps a row for each of, and the table does not list them, put in that many rows, made by a fixed rule in the "
     "code (the same rows every time it runs: no randomness): the made-up rows keep what the table says about them "
     "(their dates, how many there are, what they add up to) and take the app's most ordinary values for everything "
     "else (done as planned, the default settings), so that they meet no condition the table does not state.\n"
     "- What the app works out when it is read: when a row gives, as a value, a result that the app does not store "
     "but works out from rows it keeps each time it is read (statistics made from listens, a count made from "
     "entries), that result is a total of those rows: put in the rows that make the app work out that value, made "
     "as the totals rule above makes rows. A result worked out over many other people's records (the whole site's "
     "top artists, an artist's top listeners) is the one exception: the table does not give those records, so it "
     "has no place.\n"
     "- What the app does not hold: a row about something kept only on the person's own device or not sent to the "
     "app yet (made offline and not uploaded, drafted and not submitted) puts nothing in.\n"
     "- A write that fails raises: do not catch an exception that apis.sql.execute, apis.app.execute or "
     "apis.account raises in order to go on (catching it only to roll back and raise again is fine), so that the "
     "run records the row as failed with the app's message.\n"
     "- When the app has no place for what a row keeps,"),
    ("CHECK", "and code put the facts into the app below through its interface, each at its moment.",
     "and code put the facts into the app below through its interface, each at its moment: what the person did as "
     "the person's writes, what another person did as that person's writes, results the app computes and stores, "
     "rows of a catalogue it copies from an outside database (only those the facts name or point at: a number of "
     "such rows that a fact gives makes none) and roles its administrators grant as the app's own writes, a total "
     "of things the app keeps a row for each of as that many rows made by a fixed rule, and a result the app works "
     "out from its rows each time it is read as the rows that make it work out that value (one worked out over "
     "many other people's records has no place)."),
    ("CHECK", "each with its moment, what the person did",
     "each with its moment (the person's local time, {person_zone}; the app shows times with their offset), what the "
     "person did"),
    ("CHECK", "Times the app stamped by itself are right when they are the row's moment.",
     "Times the app stamped by itself are right when they are the row's moment. Rows made up for a total are right "
     "when there are as many as the row says and they keep what it says about them (their dates, what they add up "
     "to), whatever ordinary values the rest of their columns take. A result the app works out each time it is "
     "read is right when its rows make the app work out the value the row gives."),
]


def prompts() -> dict[str, str]:
    out = dict(REF)
    for name, old, new in EDITS:
        if out[name].count(old) != 1:
            raise SystemExit(f"insert.py's {name} no longer holds once: {old[:80]!r}")
        out[name] = out[name].replace(old, new)
    return out


P = prompts()


class NoPlace(Exception):
    """The app has no place for what this row keeps."""


def code_of(text: str) -> str:
    found = re.findall(r"```python\n(.*?)```", text, re.S)
    return found[-1].strip() + "\n" if found else ""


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
        found.append("the code defines no top-level put(apis, fact, keys)")
    return found + swallowed(tree)


def _rollback_only(calls: list[ast.Call]) -> bool:
    return all(c.args and isinstance(c.args[0], ast.Constant) and isinstance(c.args[0].value, str)
               and c.args[0].value.strip().upper().startswith("ROLLBACK") for c in calls)


def swallowed(tree: ast.AST) -> list[str]:
    """Handlers that catch what the app's interface raises and go on: a try whose body calls .execute( or .account(
    and a handler with no raise in it (one around a ROLLBACK alone is fine). A write that fails in silence leaves
    its row half in, which the run cannot record and the check may not see (the ListenBrainz catalogue rows that a
    NOT NULL column refused, 2026-11-28)."""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        calls = [n for b in node.body for n in ast.walk(b) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute) and n.func.attr in ("execute", "account")]
        if not calls or _rollback_only(calls):
            continue
        for h in node.handlers:
            if not any(isinstance(n, ast.Raise) for n in ast.walk(h)):
                out.append(f"line {h.lineno} catches what apis.sql.execute, apis.app.execute or apis.account raises "
                           "and goes on: let a write that fails raise (catching it only to roll back and raise again "
                           "is fine), so the run records the row as failed")
    return out


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def write_jsonl(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def zone_text(zone: str) -> str:
    return {"America/Los_Angeles": "US Pacific time"}.get(zone, zone)


class Loading:
    """One condition's facts table into its app."""

    def __init__(self, app: str, cond: str):
        self.c = pgapp.Cond(app, cond)
        self.out = env.app_out(app) / cond
        self.folder = self.out / "insert"
        self.start_dir = self.out / "start"  # the start state's files, which the pre-registration hashes
        self.facts_path = env.app_out(app) / "facts" / "table.json"
        self.table = json.loads(self.facts_path.read_text(encoding="utf-8"))
        ids = [r["id"] for r in self.table["rows"]]
        if len(set(ids)) != len(ids):
            raise SystemExit(f"{self.facts_path}: a row id appears twice")
        self.zone = self.table["zone"]
        self.load0, self.loaded, self.start = self.c.db("load0"), self.c.db("loaded"), self.c.db("start")
        self.fixes = FIXES  # --fixes N: a table whose code needs more rounds (Immich's recognised people) goes on

    def moment(self, row: dict) -> dt.datetime:
        return pgapp.local_moment(row["when"], self.zone)

    def moment_of(self, fact_id: str) -> dt.datetime:
        """The moment of the facts table's row `fact_id`."""
        return self.moment(next(r for r in self.table["rows"] if r["id"] == fact_id))

    def runs_moment(self) -> dt.datetime:
        return pgapp.local_moment(f"{self.table['today']} {self.table['time']}", self.zone)

    # prepare ---------------------------------------------------------------------------------------------------
    def prepare(self) -> None:
        import runtime_tester as RT  # noqa: PLC0415
        c = self.c
        if c.exists(self.load0):
            print(f"{self.load0} is there")
            return
        if not c.exists(c.template):
            if not c.spec.snapshot:
                raise SystemExit(f"the template {c.template} is not there")
            subprocess.run([sys.executable, "-I", str(pgapp.BUILDER / c.spec.snapshot), "snapshot", c.template],
                           check=True)  # the environment's own snapshot of its served app
        part = c.db("load0_part")
        c.cluster.drop(part)
        c.cluster.copy(c.template, part)
        with c.cluster.connect(part) as conn:
            with conn.transaction():
                for s in c.spec.clean:
                    conn.execute(s)
                for s in c.spec.person_account:  # the person's account as the facts' sign-up row makes it
                    conn.execute(s, [c.person])
            left = person_rows(conn, c)
            others = conn.execute(c.spec.solo, [c.person]).fetchone()[0] if c.spec.solo else 0
        extra = {t: n for t, n in left.items() if t not in {r[0] for r in c.spec.registered} | set(c.spec.kept)}
        if extra:
            raise SystemExit(f"{part}: the person still has rows that are not the facts' in {extra}")
        if others:
            raise SystemExit(f"{part}: {others} accounts besides the person, which the facts table does not give")
        first = self.moment(self.table["rows"][0])
        RT.build_port(c.cluster, part, c.schema, c.rules, base=c.base, owner=c.owner, users=c.users, now=first)
        if c.spec.person_port:  # the person's account in the columns our app state adds (Spec.person_port)
            with c.cluster.connect(part) as conn:
                with conn.transaction():
                    conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")  # the state constraints want it
                    conn.execute(f"SET LOCAL ROLE {pgapp.pg.ident(c.owner)}")  # the app's write: no access check
                    for s in c.spec.person_port:
                        conn.execute(s, [c.person])
        with c.cluster.connect() as conn:
            conn.execute(f"ALTER DATABASE {part} RENAME TO {self.load0}")
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "prepare.json").write_text(json.dumps({
            "database": self.load0, "template": c.template, "clean": list(c.spec.clean),
            "person_account": list(c.spec.person_account), "person_port": list(c.spec.person_port),
            "person_rows": left,
            "users": c.users,
            "clock": first.isoformat(), "schema": str(c.A.schema_path), "rules": str(c.A.rules_path),
            "commit": commit()}, indent=1) + "\n", encoding="utf-8")
        print(f"{self.load0}: {c.template} without the environment's rows of the person, our app state over it, "
              f"login roles for {', '.join(c.users)}, the clock at {first.isoformat()}")

    # 1. write --------------------------------------------------------------------------------------------------
    def interface(self) -> str:
        return self.c.documentation(self.load0)

    def write(self, before: dict | None = None, problems: list[str] | None = None) -> dict:
        c = self.c
        prompt = P["WRITE"].format(title=c.A.title, about=c.A.what, interface=self.interface(),
                                   facts="\n".join(fact_text(r) for r in self.table["rows"]), how="apis.sql.execute",
                                   nothing=NOTHING, allowed=", ".join(ALLOWED), person_zone=self.zone,
                                   full=pgapp.full_tables_text(c.base, c.prefix), prefix=c.prefix)
        if before is not None:
            prompt += AGAIN.format(code=before["code"], problems="\n".join(f"- {p}" for p in problems or []))
        bad: list[str] = []
        for _ in range(3):  # an answer with no valid code is asked once more, then twice
            text, meta = llm.claude(prompt, P["SYSTEM"], effort=EFFORT, timeout=WRITE_TIMEOUT)
            code = code_of(text)
            bad = import_problems(code) if code else ["the answer has no ```python block"]
            if not bad:
                return {"code": code, "meta": meta}
            prompt += AGAIN.format(code=code or text[:2000], problems="\n".join(f"- {p}" for p in bad))
        raise RuntimeError(f"no valid code after three answers: {bad}")

    # 2. run ----------------------------------------------------------------------------------------------------
    def run(self, code: str, db: str) -> dict:
        from types import SimpleNamespace  # noqa: PLC0415
        c = self.c
        namespace: dict[str, Any] = {"NoPlace": NoPlace, "__name__": "insert_code"}
        exec(compile(code + P["WHERE"], "<insert code>", "exec"), namespace)  # noqa: S102 - the written code
        put = namespace["put"]
        c.copy(self.load0, db)
        failed, skipped = [], []
        t0 = time.time()
        with pgapp.Writes(c, db) as w:
            person = c.interface(db, c.person)
            apis = SimpleNamespace(sql=person.apis.sql, app=SimpleNamespace(execute=w.app_execute),
                                   account=w.account)
            keys: dict[str, Any] = {}
            try:
                for row in self.table["rows"]:
                    w.set(self.moment(row))
                    try:
                        put(apis, json.loads(json.dumps(row)), keys)
                    except NoPlace as x:
                        why = str(x)
                        skipped.append({"id": row["id"], "why": why,
                                        "kind": "nothing" if why.lower().startswith(NOTHING) else "no place"})
                    except Exception as x:  # noqa: BLE001 - kept to fix the code
                        failed.append({"id": row["id"], "error": f"{type(x).__name__}: {str(x)[:400]}"})
                    for i in [person, *w.others.values()]:
                        if i.open:  # a transaction the code left open is not the next row's
                            i.execute("ROLLBACK")
                            failed.append({"id": row["id"], "error": "the code left a transaction open "
                                                                     "(no COMMIT): it was rolled back"})
                if c.spec.finish:  # a step the condition needs after the code has run (pgapp.Spec.finish)
                    person.close()
                    c.spec.finish(c, db, self.moment_of)
                w.set(self.runs_moment())
            finally:
                person.close()
            made = dict(w.made)
        return {"rows": len(self.table["rows"]), "failed": failed, "skipped": skipped, "accounts": made,
                "seconds": round(time.time() - t0, 1), "db": db}

    # 3. check --------------------------------------------------------------------------------------------------
    def check_chunk(self, rows: list[dict], skipped: dict[str, list[str]], state: str, interface: str) -> dict:
        shown = "\n".join(json.dumps({**json.loads(fact_text(r)), **({"skipped": skipped[r["id"]]}
                                                                      if r["id"] in skipped else {})},
                                     ensure_ascii=False) for r in rows)
        text, meta = llm.claude(P["CHECK"].format(title=self.c.A.title, about=self.c.A.what, interface=interface,
                                                  state=state, facts=shown, person_zone=self.zone),
                                P["CHECK_SYSTEM"], effort=CHECK_EFFORT, timeout=CHECK_TIMEOUT)
        verdicts = {v.get("id"): v for v in llm.parse_json(text).get("rows", []) if isinstance(v, dict)}
        missing = [r["id"] for r in rows if r["id"] not in verdicts]
        if missing:
            raise RuntimeError(f"no verdict for {missing[:5]}")
        return {"rows": [{"id": r["id"], "verdict": verdicts[r["id"]].get("verdict"),
                          "why": verdicts[r["id"]].get("why", "")} for r in rows], "meta": meta}

    def digest(self, db: str) -> str:
        """The condition's digest (pgapp.Spec.digest) of a try's database: the aggregates the app works out from its
        rows, which the check calls compare with the values the facts give."""
        if not self.c.spec.digest:
            return ""
        now = self.runs_moment()
        month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        parts = ["\n\nWhat the app works out from these rows (its own aggregates, worked out now for the checks):"]
        with self.c.cluster.connect(db) as conn:
            for title, sql in self.c.spec.digest:
                rows = conn.execute(sql.format(month=month.isoformat(), moment=now.isoformat())).fetchall()
                parts.append(f"\n{title}:\n" + "\n".join(" | ".join(str(v) for v in r) for r in rows))
        return "\n".join(parts)

    def check(self, run: dict, workers: int) -> tuple[list[dict], list[dict], str]:
        state = pgapp.state_text(self.c, run["db"], self.load0) + self.digest(run["db"])
        interface = self.interface()
        skipped: dict[str, list[str]] = {}
        for s in run["skipped"]:
            skipped.setdefault(s["id"], []).append(s["why"])
        rows = self.table["rows"]
        chunks = [rows[i:i + CHUNK] for i in range(0, len(rows), CHUNK)]
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            done = list(pool.map(lambda ch: self.check_chunk(ch, skipped, state, interface), chunks))
        return [v for d in done for v in d["rows"]], [d["meta"] for d in done], state

    # the loop --------------------------------------------------------------------------------------------------
    def try_db(self, n: int) -> str:
        return self.c.db(f"try{n}")

    def integrity(self, db: str) -> list[str]:
        """What the condition's integrity queries (pgapp.Spec.integrity) find broken in a try's database, as problems
        for the code's fixes: what the check calls cannot see, such as catalogue rows a write that failed in silence
        left out."""
        problems = []
        with self.c.cluster.connect(db) as conn:
            for what, sql in self.c.spec.integrity:
                keys = [str(r[0]) for r in conn.execute(sql).fetchall()]
                if keys:
                    problems.append(f"{len(keys)} break this: {what} (for example {', '.join(keys[:5])})")
        return problems

    def keep_best(self, tries: list[dict]) -> dict:
        """The code with the fewest problems (the earliest of equals): its database becomes the loaded one, run
        again first when a later try's has replaced it."""
        best = min(tries, key=lambda t: (len(t["problems"]), t["try"]))
        db = self.try_db(best["try"])
        if not self.c.exists(db):
            res = self.run(best["code"], db)
            then = [r for r in read_jsonl(self.folder / "run.jsonl") if r["try"] == best["try"]][-1]
            if (len(res["failed"]), len(res["skipped"])) != (len(then["failed"]), len(then["skipped"])):
                raise RuntimeError(f"code {best['try']} does not run as it did")
        (self.folder / "code.py").write_text(best["code"], encoding="utf-8")
        self.c.cluster.drop(self.loaded)
        with self.c.cluster.connect() as conn:
            conn.execute(f"ALTER DATABASE {db} RENAME TO {self.loaded}")
        for t in tries:
            self.c.cluster.drop(self.try_db(t["try"]))
        (self.folder / "chosen.json").write_text(json.dumps(
            {"try": best["try"], "problems": len(best["problems"]), "database": self.loaded,
             "problems_by_try": {t["try"]: len(t["problems"]) for t in tries}}, indent=1) + "\n", encoding="utf-8")
        print(f"{len(best['problems'])} problems left; kept code {best['try']} -> {self.loaded}", flush=True)
        return best

    def insert(self, workers: int) -> dict:
        if not self.c.exists(self.load0):
            raise SystemExit(f"{self.load0} is not there: run prepare first")
        self.folder.mkdir(parents=True, exist_ok=True)
        tries = read_jsonl(self.folder / "tries.jsonl")
        while True:
            last = tries[-1] if tries else None
            if last is None or "problems" in last:
                if last is not None and (not last["problems"]
                                         or sum(bool(t.get("fixes")) for t in tries) >= self.fixes):
                    return self.keep_best(tries)
                new = self.write(last, last["problems"] if last else None)
                tries.append({"try": len(tries) + 1, **({"fixes": True} if last else {}), **new})
                write_jsonl(self.folder / "tries.jsonl", tries)
                (self.folder / "code.py").write_text(new["code"], encoding="utf-8")
                continue
            res = self.run(last["code"], self.try_db(last["try"]))
            with (self.folder / "run.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"try": last["try"], **res}, ensure_ascii=False, default=str) + "\n")
            print(f"code {last['try']}: {res['rows']} rows, {len(res['failed'])} failed, {len(res['skipped'])} "
                  f"skipped, accounts {res['accounts']}, {res['seconds']} s", flush=True)
            verdicts, metas, state = self.check(res, workers)
            broken = self.integrity(self.try_db(last["try"]))
            (self.folder / f"state.try{last['try']}.txt").write_text(state, encoding="utf-8")
            with (self.folder / "check.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"try": last["try"], "rows": verdicts, "metas": metas, "integrity": broken},
                                   ensure_ascii=False) + "\n")
            bad = [v for v in verdicts if v["verdict"] != "ok"]
            print(f"code {last['try']}: {len(verdicts)} rows checked, {len(bad)} not ok, {len(broken)} integrity "
                  "problems", flush=True)
            by_error: dict[str, list[str]] = {}  # one line per error, with its rows: a helper's bug fails most rows
            for f in res["failed"]:
                by_error.setdefault(f["error"], []).append(f["id"])
            problems = [f"row {ids[0]}: {e}" if len(ids) == 1 else f"rows {', '.join(ids)} ({len(ids)} rows): {e}"
                        for e, ids in by_error.items()]
            problems += [f"row {v['id']} is {v['verdict']}: {v['why']}" for v in bad]
            last["problems"] = problems + broken
            write_jsonl(self.folder / "tries.jsonl", tries)

    def finish(self, workers: int) -> None:
        """The condition's finish step (pgapp.Spec.finish) on the kept database, for an insertion made before the step
        existed: the database as it was is kept beside it (<loaded>_before_<step>), the step runs, and the facts are
        checked again against the result by the check calls (the same rows the insert checked, a new line of
        check.jsonl for the kept try), so what the start holds and what the check says of it agree."""
        c = self.c
        if not c.spec.finish:
            raise SystemExit(f"{c.name} {c.cond} has no finish step")
        if not c.exists(self.loaded):
            raise SystemExit(f"{self.loaded} is not there: run insert first")
        chosen = json.loads((self.folder / "chosen.json").read_text(encoding="utf-8"))
        before = f"{self.loaded}_before_{c.spec.finish.__name__.split('_')[-1]}"
        if c.exists(before):
            raise SystemExit(f"{before} is there: the step ran on {self.loaded} already")
        c.copy(self.loaded, before, c.users_in(self.loaded))
        res = c.spec.finish(c, self.loaded, self.moment_of)
        with pgapp.Writes(c, self.loaded) as w:
            w.set(self.runs_moment())
        run = [r for r in read_jsonl(self.folder / "run.jsonl") if r["try"] == chosen["try"]][-1]
        run = {**run, "db": self.loaded}
        verdicts, metas, state = self.check(run, workers)
        broken = self.integrity(self.loaded)
        (self.folder / f"state.try{chosen['try']}.finish.txt").write_text(state, encoding="utf-8")
        with (self.folder / "check.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"try": chosen["try"], "after": c.spec.finish.__name__, "rows": verdicts, "metas": metas,
                                "integrity": broken}, ensure_ascii=False) + "\n")
        (self.folder / "finish.json").write_text(json.dumps({"step": c.spec.finish.__name__, "kept_before": before,
                                                             "did": res, "integrity": broken, "commit": commit()},
                                                            indent=1) + "\n", encoding="utf-8")
        bad = [v for v in verdicts if v["verdict"] != "ok"]
        print(f"{c.spec.finish.__name__}: {res}; {len(verdicts)} rows checked, {len(bad)} not ok "
              f"({', '.join(v['id'] for v in bad)}), {len(broken)} integrity problems {broken}", flush=True)

    def rerun(self, workers: int) -> dict:
        """The kept code run again into a load0 that prepare made again (a change to where the facts go that the code
        does not name, such as pgapp.Spec.person_account), checked as insert checks it and kept as a new try: no call
        writes code."""
        if not self.c.exists(self.load0):
            raise SystemExit(f"{self.load0} is not there: run prepare first")
        tries = read_jsonl(self.folder / "tries.jsonl")
        chosen = json.loads((self.folder / "chosen.json").read_text(encoding="utf-8"))
        kept = [t for t in tries if t["try"] == chosen.get("rerun_of", chosen["try"])][-1]
        n = len(tries) + 1
        res = self.run(kept["code"], self.try_db(n))
        with (self.folder / "run.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"try": n, **res}, ensure_ascii=False, default=str) + "\n")
        print(f"code {kept['try']} again as try {n}: {res['rows']} rows, {len(res['failed'])} failed, "
              f"{len(res['skipped'])} skipped, {res['seconds']} s", flush=True)
        verdicts, metas, state = self.check(res, workers)
        broken = self.integrity(self.try_db(n))
        (self.folder / f"state.try{n}.txt").write_text(state, encoding="utf-8")
        with (self.folder / "check.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"try": n, "rows": verdicts, "metas": metas, "integrity": broken},
                               ensure_ascii=False) + "\n")
        bad = [v for v in verdicts if v["verdict"] != "ok"]
        problems = [f"row {x['id']}: {x['error']}" for x in res["failed"]]
        problems += [f"row {v['id']} is {v['verdict']}: {v['why']}" for v in bad] + broken
        tries.append({"try": n, "rerun_of": kept["try"], "code": kept["code"], "problems": problems})
        write_jsonl(self.folder / "tries.jsonl", tries)
        self.c.cluster.drop(self.loaded)
        with self.c.cluster.connect() as conn:
            conn.execute(f"ALTER DATABASE {self.try_db(n)} RENAME TO {self.loaded}")
        (self.folder / "chosen.json").write_text(json.dumps(
            {"try": n, "rerun_of": kept["try"], "problems": len(problems), "database": self.loaded,
             "before": chosen}, indent=1) + "\n", encoding="utf-8")
        print(f"code {kept['try']} again: {len(verdicts)} rows checked, {len(bad)} not ok; kept as try {n} -> "
              f"{self.loaded}", flush=True)
        return tries[-1]

    # freeze ----------------------------------------------------------------------------------------------------
    def freeze(self) -> dict:
        import capture  # noqa: PLC0415 - ../harness
        c = self.c
        if not c.exists(self.loaded):
            raise SystemExit(f"{self.loaded} is not there: run insert first")
        moment = self.runs_moment()
        c.copy(self.loaded, self.start, c.users_in(self.loaded))
        with pgapp.Writes(c, self.start) as w:
            w.set(moment)
        settled = 0
        if c.spec.settle:  # the queue rows the facts' own writes left, done by the app (Spec.settle)
            with c.cluster.connect(self.start) as conn:
                with conn.transaction():
                    conn.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")  # the state constraints want it
                    conn.execute(f"SET LOCAL ROLE {pgapp.pg.ident(c.owner)}")
                    for s in c.spec.settle:
                        settled += conn.execute(s).rowcount
        if c.spec.first_start:  # the app run once over the frozen rows (Spec.first_start)
            c.spec.first_start(c, self.start, moment)
        drained = pgapp.drain(c, self.start, moment)
        for _ in range(c.spec.drain_rounds - 1):  # an app whose facts left more queue rows than one drain finishes
            if not (more := pgapp.drain(c, self.start, moment)):
                break
            drained += more
        hashes = capture.table_hashes(c.cluster, self.start, c.base)
        self.start_dir.mkdir(parents=True, exist_ok=True)
        (self.start_dir / "tables.json").write_text(json.dumps(hashes, indent=1) + "\n")
        dump = self.start_dir / "start.dump"
        container = self.c.A.d["deploy"].get("db_container") or container_of(c)
        with open(dump.with_suffix(".tmp"), "wb") as f:
            subprocess.run(["docker", "exec", container, "pg_dump", "-U", "postgres", "-Fc", "-d", self.start],
                           stdout=f, check=True)
        dump.with_suffix(".tmp").replace(dump)
        chosen = json.loads((self.folder / "chosen.json").read_text(encoding="utf-8"))
        record = {"app": c.name, "condition": c.cond, "database": self.start, "cluster_port": c.A.d["deploy"]
                  ["cluster"]["port"], "made_from": self.loaded, "clock": moment.isoformat(),
                  "users": c.users_in(self.start), "person": c.person, "settled": settled, "drained": len(drained),
                  "facts": {"file": str(self.facts_path), "sha256": sha256_file(self.facts_path)},
                  "code": {"try": chosen["try"], "problems": chosen["problems"],
                           "sha256": hashlib.sha256((self.folder / "code.py").read_bytes()).hexdigest()},
                  "dump": {"file": str(dump), "sha256": sha256_file(dump), "bytes": dump.stat().st_size},
                  "tables": {t: v["rows"] for t, v in hashes.items() if v["rows"]}, "commit": commit()}
        record["facts_left"] = self.left(chosen["try"])
        record["manifest"] = self.manifest(hashes, moment)
        (self.start_dir / "start.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
        counts = {k: v for k, v in record["facts_left"].items() if k not in ("rows", "requests")}
        print(f"{self.start}: the clock at {moment.isoformat()}, {len(drained)} queue rows drained, dump "
              f"{record['dump']['bytes']} bytes; facts left {json.dumps(counts)}")
        return record

    def manifest(self, hashes: dict, moment: dt.datetime) -> dict:
        """The run driver's manifest of this condition (../harness/driver.py, read_manifest), which it reads at
        <app>/<cond>/frozen/manifest.json under the outputs (write_manifest)."""
        c = self.c
        m = {"condition": c.cond, "kind": "state", "app_json": str(c.app_json.relative_to(pgapp.SS.parents[1])),
             "three": str(c.three), "start": self.start, "person": PERSON[c.name], "now": moment.isoformat(),
             "tables_sha256": hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
             "files_sha256": {f: sha256_file(c.three / f) for f in ("schema.md", "rules.compiled.json")}}
        write_manifest(self.out, m, pgapp.app_columns(c.schema, c.rules))
        return m

    def left(self, chosen: int) -> dict:
        """What the kept code left of the facts table (../README.md §초기 상태, 넣은 결과 대조): rows its check found
        missing or wrong, rows it skipped as having no place and as holding nothing to put in, and how many kept
        requests rely on a missing or wrong row (a request's relies_on names rows by their moment)."""
        verdicts = [r for r in read_jsonl(self.folder / "check.jsonl") if r["try"] == chosen][-1]["rows"]
        run = [r for r in read_jsonl(self.folder / "run.jsonl") if r["try"] == chosen][-1]
        bad = {v["id"]: v for v in verdicts if v["verdict"] != "ok"}
        when = {r["id"]: r["when"] for r in self.table["rows"]}
        bad_moments = {when[i] for i in bad}
        requests = [r for r in read_jsonl(env.app_out(self.c.name) / "requests" / "request_set.jsonl")
                    if not r.get("excluded")]
        relying = [r["cid"] for r in requests
                   if any(m[:16] in bad_moments or f"{m[:10]} {m[-5:]}" in bad_moments for m in r.get("relies_on") or [])]
        kinds: dict[str, int] = {}
        for s in run["skipped"]:
            kinds[s["kind"]] = kinds.get(s["kind"], 0) + 1
        return {"missing": sum(v["verdict"] == "missing" for v in bad.values()),
                "wrong": sum(v["verdict"] == "wrong" for v in bad.values()),
                "skipped_no_place": kinds.get("no place", 0), "skipped_nothing": kinds.get("nothing", 0),
                "failed": len(run["failed"]), "requests_relying_on_missing_or_wrong": len(relying),
                "rows": [{"id": i, "verdict": v["verdict"], "why": v["why"]} for i, v in sorted(bad.items())],
                "requests": relying}


def restore(app: str, cond: str) -> None:
    """The start database again from its dump (freeze's start.dump), for when the condition's PostgreSQL was made
    anew (an environment's down removes its container with every database in it): the app's group role and the
    users' login roles first (a dump holds no roles), then pg_restore into a new database, the per-database login
    settings and time zone (runtime_tester.prepare_copy), and every stored table's hash compared with freeze's."""
    import capture  # noqa: PLC0415 - ../harness
    import runtime_tester as RT  # noqa: PLC0415
    loading = Loading(app, cond)
    c, out = loading.c, loading.start_dir
    record = json.loads((out / "start.json").read_text(encoding="utf-8"))
    dump = out / "start.dump"
    if sha256_file(dump) != record["dump"]["sha256"]:
        raise SystemExit(f"{dump} is not the dump freeze made (sha256 differs)")
    group = f"{c.prefix}_user"
    with c.cluster.connect() as conn:
        conn.execute(f"DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {pgapp.pg.literal(group)}) "
                     f"THEN CREATE ROLE {pgapp.pg.ident(group)} NOLOGIN; END IF; END $r$;")
        for u in record["users"]:
            role = pgapp.pg.role_name(c.prefix, str(u))
            conn.execute(f"DO $r$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = "
                         f"{pgapp.pg.literal(role)}) THEN CREATE ROLE {pgapp.pg.ident(role)} LOGIN PASSWORD "
                         f"{pgapp.pg.literal(c.cluster.user_password)}; END IF; END $r$;")
            conn.execute(f"GRANT {pgapp.pg.ident(group)} TO {pgapp.pg.ident(role)}")
    c.cluster.drop(loading.start)
    with c.cluster.connect() as conn:
        conn.execute(f"CREATE DATABASE {pgapp.pg.ident(loading.start)}")
    container = container_of(c)
    with open(dump, "rb") as f:
        done = subprocess.run(["docker", "exec", "-i", container, "pg_restore", "-U", "postgres", "-d",
                               loading.start], stdin=f, capture_output=True, check=False)
    RT.prepare_copy(c.cluster, loading.start, c.schema, [str(u) for u in record["users"]])
    hashes = capture.table_hashes(c.cluster, loading.start, c.base)
    want = json.loads((out / "tables.json").read_text(encoding="utf-8"))
    differ = sorted(t for t in set(hashes) | set(want) if hashes.get(t) != want.get(t))
    if differ:
        raise SystemExit(f"{loading.start} restored from {dump} differs in {differ[:10]} (pg_restore said: "
                         f"{done.stderr.decode(errors='replace')[-1500:]})")
    print(f"{loading.start} restored from {dump}: {len(hashes)} tables as freeze left them")


POOL_RELEASE = {"tasksorg": "8.7.1", "wger": "2.0", "immich": "1.105.1", "listenbrainz": "v-2022-03-16.0",
                "joplin": "v1.4.10", "zotero": "3.0.8"}  # ../harness/pools.py
OPERATIONS = {"tasksorg": "experiments/story_success/inputs/tasksorg/api_operations.8.7.1.jsonl",  # the five bridge functions
              "wger": "experiments/story_support/inputs/wger/releases/2.0/api/operations.jsonl",
              # the description's rows with the terminal app's command-line rows made into functions (joplin_functions.py)
              "joplin": "experiments/story_success/inputs/joplin/api_operations.v1.4.10.jsonl",
              # the description's rows with the Zotero-object row made into the function that runs JavaScript (zotero_functions.py)
              "zotero": "experiments/story_success/inputs/zotero/api_operations.3.0.8.jsonl",
              "immich": "experiments/story_support/inputs/immich/releases/v1.105.1/api/operations.jsonl",
              "listenbrainz": "experiments/story_support/inputs/listenbrainz/releases/v-2022-03-16.0/api/operations.jsonl"}
# the name the run prompts give the person (the driver's manifest: the same in every condition of an app): the name
# the facts table gives its person
PERSON = {"tasksorg": "Alex Morgan",  # the facts table names none (its Jordan is the partner): an agent default
          "wger": "Jordan Reyes", "listenbrainz": "Mira Kowalczyk", "immich": "Dana Whitfield",  # F066, F001, F001
          "zotero": "Alex Moreno",  # the facts table names no one for the person: a name it does not use (agent default)
          # the facts table gives the login maya.okafor (F027) and the family name Okafor (F047, F174) and names no one
          # else as the person (agent default 2026-11-30, 사용자 확인 전)
          "joplin": "Maya Okafor"}


# ListenBrainz v-2022-03-16.0 finds a recording's names only through mbid_mapping JOIN mbid_mapping_metadata USING
# (recording_mbid) (listenbrainz/db/msid_mbid_mapping.py load_recordings_from_mapping, which the pins, the feed and
# the feedback with metadata call). Condition 2's start holds mapping rows only for the listens the facts map
# themselves (F094, F108, F124, F125), so a pinned, rated or listed recording had no names and the feed's pin events
# raised a TypeError (results.md §조건 1 이 받은 HTTP 500). The service's mapping job maps every MessyBrainz recording
# it can match by name to a MusicBrainz recording; lb_fill_mapping makes those rows in condition 1's start:
#   - each MessyBrainz recording (public.recording + recording_json) not mapped yet whose title and artist equal a
#     catalogue row's recording_name and artist_credit_name (case-insensitive) maps to that row, exact_match;
#   - each catalogue row that still has no mapping row gets one from the MessyBrainz id the service would hold for
#     that recording from other users' listens: uuid5(LB_MSID_NS, recording_mbid), a fixed function of the row, with
#     no MessyBrainz row of its own (the lookup goes by mbid), exact_match.
# last_updated is the catalogue row's. Rows the facts give (mapped or no_match) are left as they are.
LB_MSID_NS = __import__("uuid").UUID("6f1c2b9e-4d7a-5e3b-9a10-2c8d4e6f7a81")


def lb_fill_mapping(cluster: Any, db: str) -> dict[str, int]:
    import uuid  # noqa: PLC0415
    with cluster.connect(db) as conn:
        matched = conn.execute(
            "INSERT INTO public.mbid_mapping (recording_msid, recording_mbid, match_type, last_updated) "
            "SELECT r.gid, mm.recording_mbid, 'exact_match', mm.last_updated FROM public.recording r "
            "JOIN public.recording_json rj ON rj.id = r.data JOIN public.mbid_mapping_metadata mm "
            "ON lower(rj.data->>'title') = lower(mm.recording_name) "
            "AND lower(rj.data->>'artist') = lower(mm.artist_credit_name) "
            "WHERE NOT EXISTS (SELECT 1 FROM public.mbid_mapping m WHERE m.recording_msid = r.gid)").rowcount
        rest = [r[0] for r in conn.execute(
            "SELECT mm.recording_mbid::text, mm.last_updated FROM public.mbid_mapping_metadata mm WHERE NOT EXISTS "
            "(SELECT 1 FROM public.mbid_mapping m WHERE m.recording_mbid = mm.recording_mbid) ORDER BY 1").fetchall()]
        for mbid in rest:
            conn.execute("INSERT INTO public.mbid_mapping (recording_msid, recording_mbid, match_type, last_updated) "
                         "SELECT %s::uuid, recording_mbid, 'exact_match', last_updated FROM "
                         "public.mbid_mapping_metadata WHERE recording_mbid = %s::uuid",
                         [str(uuid.uuid5(LB_MSID_NS, mbid)), mbid])
        left = conn.execute(
            "SELECT count(*) FROM public.mbid_mapping_metadata mm WHERE NOT EXISTS "
            "(SELECT 1 FROM public.mbid_mapping m WHERE m.recording_mbid = mm.recording_mbid)").fetchone()[0]
        total = conn.execute("SELECT count(*) FROM public.mbid_mapping").fetchone()[0]
    if left:
        raise SystemExit(f"lb_fill_mapping: {left} catalogue rows still have no mapping row")
    return {"by_name": matched, "made_msid": len(rest), "mbid_mapping_rows": total}


def pool_template(app: str) -> dict:
    """Condition 1's start (../README.md §초기 상태, 조건 1·2 는 같은 row 에서 시작한다): in the API pool's own
    PostgreSQL (../harness/pools.py), a copy of the pool's snapshot of its served app (ss_<app>_c1_base, made once
    while the pool's stack is up) whose tables then hold condition 2's start rows, table by table (copy_rows), and,
    for Immich, the base's upload library as the template's (pools.ImmichPool.library). Then every table the two
    have is compared row by row by primary key (same_rows.json): condition 1 starts from the rows condition 2
    starts from, without the port's views, triggers and tables."""
    import pools  # noqa: PLC0415 - ../harness
    import runtime_tester as RT  # noqa: PLC0415
    if app not in PERSON or not PERSON[app]:
        raise SystemExit(f"initial_state.py: the person's name for {app} is not set (PERSON: the facts table's)")
    two = Loading(app, "c2p")  # the port that was condition 2 until 2026-12-04 (pgapp.py _load_condition2)
    c = two.c
    if not c.exists(two.start):
        raise SystemExit(f"{two.start} is not there: make condition 2's start first (freeze --cond c2)")
    pool = pools.pool_for(app, POOL_RELEASE[app])
    pc = pool.cluster()
    base, t1 = f"ss_{app}_c1_base", f"ss_{app}_c1_start"
    with pc.connect() as conn:
        have = {r[0] for r in conn.execute("SELECT datname FROM pg_database").fetchall()}
    if base not in have:
        pool.snapshot(base)  # the pool's served app, with its person and credential
    pc.drop(t1)
    pc.copy(base, t1)
    copied = copy_rows(c.cluster, two.start, pc, t1, c.base)
    if hasattr(pool, "library"):  # Immich keeps its upload library outside the database
        pool.sh(f"docker volume rm {pool.library(t1)} >/dev/null 2>&1 || true\n"
                f"docker volume create {pool.library(t1)} >/dev/null\n"
                f"docker run --rm -v {pool.library(base)}:/from:ro -v {pool.library(t1)}:/to {pool.helper} "
                "sh -c 'cp -a /from/. /to/'")
    tables = RT.base_tables(pc, t1, c.base)
    in_two = {n for n, _ in RT.base_tables(c.cluster, two.start, c.base)}
    shared = [(n, k) for n, k in tables if n in in_two]
    diffs = RT.compare_rows(RT.snapshot(c.cluster, two.start, c.base, shared), RT.snapshot(pc, t1, c.base, shared))
    only_two = sorted(in_two - {n for n, _ in tables})
    mapping = None
    if app == "listenbrainz" and not diffs:  # after the comparison: the start differs from condition 2's only there
        mapping = lb_fill_mapping(pc, t1)
        rest = [(n, k) for n, k in shared if n != "mbid_mapping"]
        again = RT.compare_rows(RT.snapshot(c.cluster, two.start, c.base, rest), RT.snapshot(pc, t1, c.base, rest))
        if again:
            raise SystemExit(f"condition 1's start differs from condition 2's beyond mbid_mapping: {again[:5]}")
    out = env.app_out(app) / "c1" / "start"  # the start state's files, which the pre-registration hashes
    out.mkdir(parents=True, exist_ok=True)
    with c.cluster.connect(two.start) as conn:
        port_rows = {t: conn.execute(f"SELECT count(*) FROM {pgapp.pg.base_rel(c.base, t)}").fetchone()[0]
                     for t in only_two}
    report = {"condition 2": two.start, "condition 1": t1, "pool": pool.KEY, "tables": len(shared),
              "differences": len(diffs), "first": diffs[:20], "port_only_tables": port_rows,
              **({"mbid_mapping_filled": mapping} if mapping else {})}
    (out / "same_rows.json").write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    record = {"app": app, "condition": "c1", "database": t1, "pool": pool.KEY, "made_from": two.start,
              "base": base, "copied": copied, "same_rows": {"tables": len(shared), "differences": len(diffs)},
              **({"mbid_mapping_filled": mapping} if mapping else {}),
              "commit": commit()}
    (out / "start.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    manifest = {"condition": "c1", "kind": "api", "release": POOL_RELEASE[app], "template": t1,
                "operations": OPERATIONS[app], "person": PERSON[app],
                "now": two.runs_moment().isoformat(), "tables_sha256": hashlib.sha256(json.dumps(
                    capture_hashes(pc, t1, c.base), sort_keys=True).encode()).hexdigest()}
    write_manifest(env.app_out(app) / "c1", manifest, pgapp.app_columns(c.schema, c.rules))  # condition 2's spec
    if hasattr(pool, "make_media"):  # the files the rows name, which the database copy does not bring
        pool_media(app)
    print(f"{t1} in {pool.KEY}'s PostgreSQL: {sum(copied.values())} rows of {len(copied)} tables from {two.start}; "
          f"{len(diffs)} differences over {len(shared)} tables; port-only tables {port_rows}")
    if diffs:
        raise SystemExit(f"condition 1's start differs from condition 2's: {diffs[:5]}")
    return record


MEDIA_SIZE = re.compile(r"\bsize=(\d+)×(\d+) px")


def pool_media(app: str) -> dict:
    """Condition 1's media files (../README.md §초기 상태): the start rows name files the database copy does not bring
    (wger's exercise images under MEDIA_ROOT, which the API's search and thumbnail calls read; without them those calls
    answer 500). For each exercise image row, a picture of the size its fact gives (the file f<NNN> is the image of
    fact F<NNN>), made in the pool's volume of the template (pools.WgerPool.make_media); no row changes. The files'
    sha256s go to the manifest's media and their digest to its media_sha256 (the pre-registration hashes the
    manifest), which the driver checks against the volume before a pool starts."""
    import pools  # noqa: PLC0415 - ../harness
    pool = pools.pool_for(app, POOL_RELEASE[app])
    if not hasattr(pool, "make_media"):
        raise SystemExit(f"initial_state.py: {app}'s pool keeps no media files apart from its database")
    folder = env.app_out(app) / "c1" / "frozen"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    facts = json.loads((env.app_out(app) / "facts" / "table.json").read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in facts["rows"]}
    template = manifest["template"]
    paths = pool.psql("SELECT image FROM exercises_exerciseimage ORDER BY id", db=template).split()
    sizes = {}
    for path in paths:
        fact = by_id.get("F" + Path(path).stem[1:]) if re.fullmatch(r"f\d+", Path(path).stem) else None
        m = MEDIA_SIZE.search(fact["values"]) if fact else None
        if not m:
            raise SystemExit(f"initial_state.py: no fact gives the size of {path}")
        sizes[path] = (int(m.group(1)), int(m.group(2)))
    files = pool.make_media(template, sizes)
    record = {"volume": pool.media(template), "files": files}
    manifest["media"] = files
    manifest["media_sha256"] = pools.media_digest(files)
    tmp = folder / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    tmp.replace(folder / "manifest.json")
    print(f"{pool.media(template)}: {len(files)} files; media_sha256 {manifest['media_sha256']}")
    return record


def write_manifest(cond_out: Path, manifest: dict, app_columns: dict) -> None:
    """The run driver's manifest of a condition, where it reads it (../harness/driver.py manifest_path), and the
    columns the app fills itself, where the grader reads them (story_grade.py --app-columns: frozen/ beside the
    condition's checks.jsonl): the condition's frozen/ folder under the outputs, which the pre-registration hashes."""
    folder = cond_out / "frozen"
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in (("app_columns.json", app_columns), ("manifest.json", manifest)):
        tmp = folder / f"{name}.tmp"
        tmp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        tmp.replace(folder / name)


def capture_hashes(cluster: Any, db: str, base: str) -> dict:
    import capture  # noqa: PLC0415 - ../harness
    return capture.table_hashes(cluster, db, base)


def copy_rows(src: Any, src_db: str, dst: Any, dst_db: str, base: str) -> dict[str, int]:
    """Every table of `dst_db`'s base schemas emptied and filled with the same table's rows in `src_db` (COPY between
    the two servers, the destination's columns, its triggers and foreign keys off while it loads), then each sequence
    set as the source has it. A column the destination has and the source lacks stops it."""
    schemas = pgapp.pg.base_schemas(base)
    out: dict[str, int] = {}
    with dst.connect(dst_db) as d, src.connect(src_db) as s:
        rels = d.execute(
            "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p') AND NOT c.relispartition ORDER BY 1, 2",
            [schemas]).fetchall()
        names = [f"{pgapp.pg.ident(n)}.{pgapp.pg.ident(r)}" for n, r in rels]
        d.execute("SET session_replication_role = replica")
        d.execute("TRUNCATE " + ", ".join(names) + " CASCADE")
        for (nsp, rel), name in zip(rels, names):
            cols = [r[0] for r in d.execute(
                "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped "
                "AND attgenerated = '' ORDER BY attnum", [name]).fetchall()]
            have = {r[0] for r in s.execute(
                "SELECT attname FROM pg_attribute WHERE attrelid = to_regclass(%s) AND attnum > 0 AND NOT "
                "attisdropped", [name]).fetchall()}
            if not have:
                raise SystemExit(f"{src_db} has no table {name}")
            missing = [x for x in cols if x not in have]
            if missing:
                raise SystemExit(f"{src_db}'s {name} lacks {missing}, which {dst_db}'s has")
            listed = ", ".join(pgapp.pg.ident(x) for x in cols)
            with s.cursor().copy(f"COPY (SELECT {listed} FROM {name}) TO STDOUT") as cin:
                with d.cursor().copy(f"COPY {name} ({listed}) FROM STDIN") as cout:
                    for data in cin:
                        cout.write(data)
            n = d.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            out[rel if nsp == schemas[0] else f"{nsp}__{rel}"] = n
        for nsp, seq in d.execute("SELECT sequence_schema, sequence_name FROM information_schema.sequences WHERE "
                                  "sequence_schema = ANY(%s)", [schemas]).fetchall():
            q = f"{pgapp.pg.ident(nsp)}.{pgapp.pg.ident(seq)}"
            row = s.execute(f"SELECT last_value, is_called FROM {q}").fetchone() if s.execute(
                "SELECT to_regclass(%s)", [q]).fetchone()[0] else None
            if row:
                d.execute("SELECT setval(%s, %s, %s)", [q, row[0], row[1]])
        d.execute("SET session_replication_role = DEFAULT")
    return out


def person_rows(conn: Any, c: pgapp.Cond) -> dict[str, int]:
    """The person's rows in every table of the base schemas that has a user_id column."""
    schemas = pgapp.pg.base_schemas(c.base)
    out = {}
    for nsp, rel in conn.execute(
            "SELECT table_schema, table_name FROM information_schema.columns WHERE column_name = 'user_id' AND "
            "table_schema = ANY(%s) ORDER BY 1, 2", [schemas]).fetchall():
        n = conn.execute(f"SELECT count(*) FROM {pgapp.pg.ident(nsp)}.{pgapp.pg.ident(rel)} WHERE user_id::text = %s",
                         [c.person]).fetchone()[0]
        if n:
            out[rel if nsp == schemas[0] else f"{nsp}__{rel}"] = n
    return out


def container_of(c: pgapp.Cond) -> str:
    """The docker container of the condition's PostgreSQL: the one that publishes the cluster's port."""
    port = c.A.d["deploy"]["cluster"]["port"]
    out = subprocess.run(["docker", "ps", "--format", "{{.Names}} {{.Ports}}"], capture_output=True, text=True,
                         check=True).stdout
    found = [x.split()[0] for x in out.splitlines() if f":{port}->5432" in x]
    if len(found) != 1:
        raise SystemExit(f"no single container publishes port {port}: {found}")
    return found[0]


def fact_text(row: dict) -> str:
    return json.dumps({k: row[k] for k in ("id", "when", "what", "values")}, ensure_ascii=False)


def commit() -> str | None:
    f = pgapp.SS.parents[1] / "COMMIT"
    return f.read_text().strip() if f.exists() else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=("prepare", "insert", "finish", "freeze", "restore", "pool-template", "pool-media"))
    ap.add_argument("--app", required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--cond", default=None)
    ap.add_argument("--fixes", type=int, default=FIXES, help="insert: fix rounds at most (resumes from tries.jsonl)")
    ap.add_argument("--rerun", action="store_true", help="insert: the kept code again into a load0 made again")
    a = ap.parse_args()
    if a.step == "pool-template":
        pool_template(a.app)
        return
    if a.step == "pool-media":
        pool_media(a.app)
        return
    if not a.cond:
        raise SystemExit("--cond is needed")
    if a.step == "restore":
        restore(a.app, a.cond)
        return
    loading = Loading(a.app, a.cond)
    loading.fixes = a.fixes
    if a.step == "prepare":
        loading.prepare()
    elif a.step == "finish":
        loading.finish(a.workers)
    elif a.step == "insert":
        last = loading.rerun(a.workers) if a.rerun else loading.insert(a.workers)
        print(json.dumps({"try": last["try"], "problems": len(last["problems"])}))
    else:
        loading.freeze()


if __name__ == "__main__":
    main()
