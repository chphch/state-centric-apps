"""The initial state (../README.md §초기 상태와 요청, 버전에 넣기): the facts table put into a version through the
version's own SQL, by code a `claude -p` call writes (초기 상태 넣는 코드 쓰기) and checked against the table by
another call (넣은 결과 대조). Hypothesis 3's insert.py (../h3/scripts/insert.py) with the facts table in
place of the tidied records: its interface text, its run of one person (put_person, through its given= hook), its
state listing and its write–run–check–fix loop are imported; the prompts are rewritten for facts.

    python3 -I insert.py <version folder> [--facts <table.json>] [--pid U1] [--out <folder>] [--workers 4]

The default facts table is ../apps/<app>/facts/table.json (track A) and the default out the version folder, so the
initial state is <version>/userdb/U1.db, which version.json names as start_db. prompts.py puts the example's demo
person in the same way: --facts ../apps/<app>/demo/table.json --pid demo --out <version>/prompts/demo.

The code is

    def put(apis, fact, keys): ...

called once per row of the table in its order, after the app's clock is set to the row's moment ("when", the
person's local time), so what the app fills in by itself (keys, the times it stamps) is what it would have filled
then. A fact is {"id", "when", "what", "values"} as the table has it, values being the table's "name=value; ..." text.
`keys` stays from one row to the next. The code reaches the app only through apis.sql.query, the requesting agent's
SQL, so every write passes the version's checks (its layer's triggers); the minimal library's functions are not
offered: they do work outside the app's state, which an initial state does not hold. A row the version has no place
for raises NoPlace("<what the app lacks>"); a row that states only what the person or the app does not have (such as
"other ready-made filters available=none") raises NoPlace("nothing to put in: <why>"). Both are skipped with their
reason; any other exception is a failed row.

Steps, resumed from <out>/insert/:
  1. write: one call at EFFORT gets the version's interface (hypothesis 3's interface text: apis.sql.query and the
     tables' docs), the app's name and what it is, and the whole facts table, and writes the code (tries.jsonl,
     code.py).
  2. run: every row through the code into a fresh database of the version, exported to <out>/userdb/<pid>.db
     (run.jsonl).
  3. check: calls at CHECK_EFFORT that wrote neither the version nor the code each get what the version holds now
     and CHUNK rows of the table with what the code skipped of them and why; per row they say whether the app holds
     what it says (ok, missing or wrong; a skipped row is ok only when the app indeed has no place for it, or it
     states nothing to hold). Every row is checked (check.jsonl).
  4. fix: failed rows (one line per error, with the rows it failed and the code line it names) and rows not ok go
     back to the writing call with its code; 2 and 3 run again, at most FIXES times. The code with the fewest problems is kept (a fix can make things worse; chosen.json), run once
     more so that code.py and the database are its; what is left stays in its check, which results.md reports.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves the script's folder out
import version_dir  # noqa: E402,F401  (sets the import path: hypothesis 3's scripts before this folder)
from version_dir import PID, SE, app_info, app_of, load, read_jsonl, write_jsonl

import insert as h3  # noqa: E402  (../h3/scripts/insert.py)

llm = h3.llm
EFFORT = "medium"  # ../README.md §모델 호출: 초기 상태 넣는 코드 쓰기
CHECK_EFFORT = "medium"  # the same table: 넣은 결과 대조
FIXES = 2
CHUNK = 60  # facts a check call judges
NOTHING = "nothing to put in"

SYSTEM = "You write a short Python function that puts a person's data into an app. Answer with one code block."
WRITE = """A person has used {title}, {about}. The table below says, row by row, what they put into the app and how they set it up, with the moment of each. Write the code that puts those rows into the app below, so that it holds them as if the person had done each at its moment.

The app's interface, which is all the code may use:
{interface}

The facts table. Each row is {{"id": <row id>, "when": "YYYY-MM-DD HH:MM", the moment, in the person's local time, "what": <what the person did>, "values": "<name>=<value>; ..."}}:
{facts}

Write:

def put(apis, fact, keys):
    ...

It is called once for each row, in the order above, with the row as fact. Before each call the app's clock is set to the row's moment, so what the app fills in by itself (its keys, the times it stamps) it fills for that moment. The code may branch on fact["id"].
- Use only {how}. Do nothing the app's interface does not offer, and keep every value in the place the app keeps that kind of value.
- keys is a dict that stays from one row to the next: keep in it the key the app gives each thing you create (by a name you choose, such as the thing's name), and look up there the key of a thing an earlier row created.
- Put every value a row gives where the app keeps it, in the form the interface asks for (dates and times as it describes them). A row that says a setting was left at its default still puts that value where the app keeps the setting, unless the app already holds it so.
- Where the app keeps a value as a link to a row of another table, find that row, or create it the way the app creates one, and link it; do not keep such a value only as text in a note.
- Write only what the person writes in the app. A column or setting that the interface says only the app sets is never written by the code, not even to make a later row fit; when a row cannot go in without such a write, put in what the person's writes can and leave the rest as the app leaves it.
- When the app has no place for what a row keeps, raise NoPlace("<what the app lacks>"), which is given to you; do not put it somewhere it does not belong. When a row states only what the person or the app does not have (such as "available=none"), raise NoPlace("{nothing}: <why>"). Raise NoPlace for that row only, after putting in the part of it the app holds.
- Import only {allowed}.

Answer with the whole code in one ```python block."""
CHECK_SYSTEM = "You check what an app holds against the data that was put into it. Answer with JSON only."
CHECK = """A person's data in {title}, {about}, was written as a table of facts, and code put the facts into the app below through its interface, each at its moment. Below are what the app holds for this person now, and some rows of the facts table: each with its moment, what the person did and its values, and, when the code skipped some of it, the reason it gave.

The app's interface:
{interface}

What the app holds now:
{state}

Rows:
{facts}

For each row, say whether the app holds what it says now: "ok" when it holds it with those values (in whatever form and place its tables keep them; a later row may have changed or removed what an earlier row put in, which is then ok too; what the code skipped counts as ok only when the app indeed has no place for it, or the row states nothing the app would hold), "missing" when the app could hold it and does not, "wrong" when it holds it with a wrong value, in the wrong place or attached to the wrong thing. Times the app stamped by itself are right when they are the row's moment. A row is ok only when what the app holds also shows what doing it in the app does to the app's other state: what the action removes, ends or creates there (such as a notification or reminder that completing or opening a thing clears, or one that setting a time adds), as the interface describes the app's behaviour, must be as the action leaves it, unless a later row changed it again; when it is not, the verdict is "wrong" and why names what the app still holds or lacks.

Answer with JSON only: {{"rows": [{{"id": "<the row's id>", "verdict": "ok" or "missing" or "wrong", "why": "<one sentence; empty when ok>"}}, ...]}}"""


# Appended to the written code before it runs (the lines above keep their numbers): an error names the code's line,
# which hypothesis 3's put_person does not (it keeps the exception's type and message only), so the fix call sees
# where its code broke.
WHERE = """

_put_written = put


def put(apis, fact, keys):
    try:
        return _put_written(apis, fact, keys)
    except NoPlace:
        raise
    except Exception as e:
        tb = e.__traceback__
        line = None
        while tb is not None:
            if tb.tb_frame.f_code.co_filename.startswith("<insert code"):
                line = tb.tb_lineno
            tb = tb.tb_next
        raise RuntimeError(f"{type(e).__name__}: {e}" + (f" (code line {line})" if line else "")) from None
"""


def facts_of(path: Path) -> dict[str, Any]:
    table = json.loads(path.read_text(encoding="utf-8"))
    ids = [r["id"] for r in table["rows"]]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"{path}: a row id appears twice")
    return table


def as_events(table: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows in the shape hypothesis 3's put_person runs (line, id, at, do), each still the row it was (id, when,
    what, values: what put() reads)."""
    return [{"line": r["id"], "id": r["id"], "at": r["when"], "do": "set", "when": r["when"], "what": r["what"],
             "values": r["values"]} for r in table["rows"]]


def fact_text(row: dict[str, Any]) -> str:
    return json.dumps({k: row[k] for k in ("id", "when", "what", "values")}, ensure_ascii=False)


class Facts:
    """One facts table into one version."""

    def __init__(self, version: Path, facts: Path, pid: str, out: Path):
        self.frame, _ = load(version)
        self.info = app_info(app_of(version))
        self.table = facts_of(facts)
        self.pid, self.out = pid, out
        self.folder = out / "insert"
        self.db = out / "userdb" / f"{pid}.db"
        self.interface, self.how = h3.interface_text(self.frame)

    # 1. write ------------------------------------------------------------------------------------------------------
    def write(self, before: dict | None = None, problems: list[str] | None = None) -> dict:
        prompt = WRITE.format(title=self.info["title"], about=self.info["about"], interface=self.interface,
                              facts="\n".join(fact_text(r) for r in self.table["rows"]), how=self.how,
                              nothing=NOTHING, allowed=", ".join(h3.ALLOWED))
        if before is not None:
            prompt += h3.AGAIN.format(code=before["code"], problems="\n".join(f"- {p}" for p in problems or []))
        bad: list[str] = []
        for _ in range(3):  # an answer with no valid code is asked once more, then twice
            text, meta = llm.claude(prompt, SYSTEM, effort=EFFORT)
            code = h3.code_of(text)
            bad = h3.import_problems(code) if code else ["the answer has no ```python block"]
            if not bad:
                return {"code": code, "meta": meta}
            prompt += h3.AGAIN.format(code=code or text[:2000], problems="\n".join(f"- {p}" for p in bad))
        raise RuntimeError(f"no valid code after three answers: {bad}")

    # 2. run --------------------------------------------------------------------------------------------------------
    def run(self, code: str) -> dict:
        with tempfile.TemporaryDirectory(prefix="se_insert_") as tmp:
            res = h3.put_person(self.frame, code + WHERE, self.pid, Path(tmp), given=as_events(self.table),
                                out=self.db)
        for s in res["skipped"]:
            s["kind"] = "nothing" if s["why"].lower().startswith(NOTHING) else "no place"
        return res

    # 3. check ------------------------------------------------------------------------------------------------------
    def check_chunk(self, rows: list[dict], skipped: dict[str, list[str]], state: str) -> dict:
        shown = "\n".join(json.dumps({**json.loads(fact_text(r)), **({"skipped": skipped[r["id"]]}
                                                                      if r["id"] in skipped else {})},
                                     ensure_ascii=False) for r in rows)
        text, meta = llm.claude(CHECK.format(title=self.info["title"], about=self.info["about"],
                                             interface=self.interface, state=state, facts=shown),
                                CHECK_SYSTEM, effort=CHECK_EFFORT)
        verdicts = {v.get("id"): v for v in llm.parse_json(text).get("rows", []) if isinstance(v, dict)}
        missing = [r["id"] for r in rows if r["id"] not in verdicts]
        if missing:
            raise RuntimeError(f"no verdict for {missing[:5]}")
        return {"rows": [{"id": r["id"], "verdict": verdicts[r["id"]].get("verdict"),
                          "why": verdicts[r["id"]].get("why", "")} for r in rows], "meta": meta}

    def check(self, run: dict, workers: int) -> tuple[list[dict], list[dict]]:
        state = h3.state_text(self.frame, self.db)
        skipped: dict[str, list[str]] = {}
        for s in run["skipped"]:
            skipped.setdefault(s["id"], []).append(s["why"])
        rows = self.table["rows"]
        chunks = [rows[i:i + CHUNK] for i in range(0, len(rows), CHUNK)]
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            done = list(pool.map(lambda c: self.check_chunk(c, skipped, state), chunks))
        return [v for d in done for v in d["rows"]], [d["meta"] for d in done]

    # the loop ------------------------------------------------------------------------------------------------------
    def keep_best(self, tries: list[dict]) -> dict:
        """After the last fix: the code with the fewest problems (the earliest of equals), run again so that
        code.py and the database are its; a fix can make things worse. The choice is kept in chosen.json."""
        best = min(tries, key=lambda t: (len(t["problems"]), t["try"]))
        if best is not tries[-1]:
            res = self.run(best["code"])
            then = [r for r in read_jsonl(self.folder / "run.jsonl") if r["try"] == best["try"]][0]
            if (len(res["failed"]), len(res["skipped"])) != (len(then["failed"]), len(then["skipped"])):
                raise RuntimeError(f"code {best['try']} does not run as it did")
            (self.folder / "code.py").write_text(best["code"], encoding="utf-8")
        (self.folder / "chosen.json").write_text(json.dumps(
            {"try": best["try"], "problems": len(best["problems"]),
             "problems_by_try": {t["try"]: len(t["problems"]) for t in tries}}, indent=1) + "\n", encoding="utf-8")
        print(f"{len(best['problems'])} problems left after {FIXES} fixes; kept code {best['try']}", flush=True)
        return best

    def go(self, workers: int) -> dict:
        self.folder.mkdir(parents=True, exist_ok=True)
        tries = read_jsonl(self.folder / "tries.jsonl")
        while True:
            last = tries[-1] if tries else None
            if last is None or "problems" in last:
                if last is not None and not last["problems"]:
                    print(f"code {len(tries)} puts the facts in with no problem left", flush=True)
                    return last
                if last is not None and sum(bool(t.get("fixes")) for t in tries) >= FIXES:
                    return self.keep_best(tries)
                new = self.write(last, last["problems"] if last else None)
                tries.append({"try": len(tries) + 1, **({"fixes": True} if last else {}), **new})
                write_jsonl(self.folder / "tries.jsonl", tries)
                (self.folder / "code.py").write_text(new["code"], encoding="utf-8")
                continue
            res = self.run(last["code"])
            with (self.folder / "run.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"try": last["try"], **res}, ensure_ascii=False) + "\n")
            print(f"code {last['try']}: {res['events']} rows, {len(res['failed'])} failed, "
                  f"{len(res['skipped'])} skipped", flush=True)
            verdicts, metas = self.check(res, workers)
            with (self.folder / "check.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"try": last["try"], "rows": verdicts, "metas": metas}, ensure_ascii=False) + "\n")
            bad = [v for v in verdicts if v["verdict"] != "ok"]
            print(f"code {last['try']}: {len(verdicts)} rows checked, {len(bad)} not ok", flush=True)
            by_error: dict[str, list[str]] = {}  # one line per error, with its rows: a helper's bug fails most rows
            for f in res["failed"]:
                by_error.setdefault(f["error"], []).append(f["line"])
            problems = [f"row {rows[0]}: {e}" if len(rows) == 1 else f"rows {', '.join(rows)} ({len(rows)} rows): {e}"
                        for e, rows in by_error.items()]
            problems += [f"row {v['id']} is {v['verdict']}: {v['why']}" for v in bad]
            last["problems"] = problems
            write_jsonl(self.folder / "tries.jsonl", tries)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("version", type=Path)
    ap.add_argument("--facts", type=Path, help="default: ../apps/<app>/facts/table.json")
    ap.add_argument("--pid", default=PID)
    ap.add_argument("--out", type=Path, help="default: the version folder")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    version = a.version.resolve()
    facts = (a.facts or SE / "apps" / app_of(version) / "facts" / "table.json").resolve()
    out = (a.out or version).resolve()
    last = Facts(version, facts, a.pid, out).go(a.workers)
    print(json.dumps({"try": last["try"], "problems": len(last["problems"]),
                      "db": str(out / "userdb" / f"{a.pid}.db")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
