"""The table of facts for one app (README.md §초기 상태와 요청): one person's data in the app, written from the app's
stories and its own description only, then checked story by story.

    python3 scripts/facts.py <app> [--workers 8]

- write: one `claude -p` call (WRITE_EFFORT) sees every story of the app (S and X, numbered, without feature or
  release) and the app's description (../story_support/inputs/apps.json "about"), and writes the person's data as a
  table of facts: one line per fact with an id, when it was entered or happened, what it is and its values. It never
  sees a version, a state schema or a table name. "Today", the time of day the clock stops at and the time zone are
  fixed here (TODAY, NOW, ZONE) and told to the writer. A table that breaks the line format is asked again with what
  is wrong (three calls).
- check: separate calls (CHECK_EFFORT) that did not write the table read it with BATCH S stories at a time and say,
  for each, whether the table holds the data a request doing the story's work would read or change (principle 5).
- rewrite: the stories without data go back to the writer with the check's reasons; it writes the whole table again
  once, and the check runs again on every S story (a rewrite can drop what another story needed).
- finish: the last table is written as facts/table.txt in the line shape of a virtual user's log
  ("YYYY-MM-DD Ddd HH:MM | F001 | what | values"), so the shared step 6 reads it as it reads a log, and facts/table.json
  (today, time, zone, rows). S stories the second check still finds without data go to facts/excluded.jsonl.

Every call is in facts/calls.jsonl; each round's table is facts/round<k>.txt and its check facts/check<k>.jsonl. A
finished round or batch is not asked again. Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EXPERIMENTS = HERE.parent
_spec = importlib.util.spec_from_file_location("eval_llm", EXPERIMENTS / "shared" / "eval" / "llm.py")
llm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(llm)

WRITE_EFFORT = "high"
CHECK_EFFORT = "high"
BATCH = 20
ROUNDS = 2  # the first table and one rewrite (README.md §초기 상태와 요청)
TODAY = "2026-10-19"  # a Monday; the first "today" of the shared virtual users (shared/categories/todo.py)
NOW = "09:30"
ZONE = "America/Los_Angeles"
ZONE_TEXT = "US Pacific time"
LINE = re.compile(r"^\s*(F\d{3,4})\s*\|\s*(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})\s*\|\s*([^|]+?)\s*\|\s*(.*?)\s*$")

WRITE_SYSTEM = ("You write realistic test data for a study of personal apps. Follow the instructions exactly and "
                "answer in the requested format only.")
WRITE = """This is part of a study of what people ask a personal assistant that works inside an app they use and that can see and change everything in it. The app is {about}. Below are user stories its makers wrote: what its users want to do with it.

User stories:
{stories}

Write the data that one person keeps in this app, as a table of facts. Picture one ordinary person who has used the app for a few months and uses it for the kinds of things these stories describe. The table must give every story something to work on: for each story, the things a request doing that story's work would read or change, on this person's own data, with at least one concrete case (a story about moving things between lists needs at least two lists with things in them; a story about a choice the person makes needs what they chose now, or what it would apply to). When a story changes something (turns a choice on or off, sets, moves, adds to or removes something), leave that change still to be made on at least one case: a choice the story turns on is still off or at its default, a thing the story moves is still where it was. The person may have made the same kind of change elsewhere before. Keep everything else to what such a person would plausibly have.

Now is {today} ({dow}) {now}, {zone_text}.

Each line of the table is one fact: something the person entered, set or changed, or something that happened to their data (a reminder went off, an account synced, someone they share with changed something). Give each line
- an id: F001, F002, ... in order;
- when it was entered or happened, as YYYY-MM-DD HH:MM in the person's local time. Every line is before now, and no two lines share the same date and time;
- what it is, in plain words;
- its values: every detail a request could ask about or change, as name=value pairs separated by "; ". Dates and times are written YYYY-MM-DD and HH:MM; things due or planned later than now are fine.

Write the data the way the person would describe it, not the way a program would store it: no table, column or field names of any software, no version numbers, and no ids other than the line ids. A line that changes or removes something an earlier line entered names that line's id (for example "changed F012: due moved").

Answer with the table only, one fact per line, in time order:
F001 | YYYY-MM-DD HH:MM | what | name=value; name=value"""

AGAIN = """

Your answer was:
{answer}

It has these problems:
{problems}

Answer again with the whole table only, in the same format."""

REWRITE = """

You wrote this table:
{table}

A separate check found that these stories have nothing to work on in it:
{missing}

Write the whole table again: keep what is there, and add or change what these stories need. Answer with the table only, in the same format."""

CHECK_SYSTEM = "You check whether a table of test data gives user stories something to work on. Answer with JSON only."
CHECK = """Below is a table of facts: the data one person keeps in an app ({about}). Each line gives an id, when it was entered or happened, what it is and its values. Now is {today} ({dow}) {now}, {zone_text}.

{table}

For each user story below, decide whether the table holds the data that a request doing this story's work, on this person's own data, would read or change: at least one concrete thing of the kind the story is about, with the details the story needs; and when the story changes something (turns a choice on or off, sets, moves, adds to or removes something), at least one case where that change is not made yet, such as a choice the story turns on that is still off. For example, a story about moving a thing between lists needs at least two lists and something in one of them; a story about a choice the person makes needs what they chose now, or what it would apply to; a story about how the app behaves needs the things that behaviour acts on. Say "has_data" true or false, and when false, "missing": what the table lacks, in one sentence.

Stories:
{items}

Answer with a JSON list only, one object per story in the same order: [{{"n": 1, "has_data": true, "missing": ""}}, ...]"""


def jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def append(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def when() -> dict:
    day = dt.date.fromisoformat(TODAY)
    return {"today": TODAY, "dow": day.strftime("%a"), "now": NOW, "zone_text": ZONE_TEXT}


def parse_table(text: str) -> tuple[list[dict], list[str]]:
    """The rows of a written table, and what is wrong with it (empty when nothing)."""
    rows, problems, seen_ids, seen_at = [], [], set(), set()
    now = dt.datetime.fromisoformat(f"{TODAY} {NOW}")
    for raw in text.strip().strip("`").splitlines():
        if not raw.strip() or raw.strip().startswith("```"):
            continue
        m = LINE.match(raw)
        if not m:
            problems.append(f"not in the line format: {raw[:120]}")
            continue
        fid, day, time, what, values = m.groups()
        try:
            at = dt.datetime.fromisoformat(f"{day} {time}")
        except ValueError:
            problems.append(f"{fid}: {day} {time} is not a date and time")
            continue
        if at >= now:
            problems.append(f"{fid}: {day} {time} is not before now")
        if fid in seen_ids:
            problems.append(f"{fid}: the id is used twice")
        if (day, time) in seen_at:
            problems.append(f"{fid}: another line has the same date and time {day} {time}")
        seen_ids.add(fid)
        seen_at.add((day, time))
        rows.append({"id": fid, "when": f"{day} {time}", "what": what, "values": values})
    if not rows:
        problems.append("no table lines")
    return rows, problems[:30]


def table_text(rows: list[dict]) -> str:
    """The table in a virtual user's log shape (YYYY-MM-DD Ddd HH:MM | ...), which the shared step 6 reads."""
    out = []
    for r in rows:
        at = dt.datetime.fromisoformat(r["when"])
        out.append(f"{at:%Y-%m-%d %a %H:%M} | {r['id']} | {r['what']} | {r['values']}")
    return "\n".join(out) + "\n"


def story_lines(stories: list[dict]) -> str:
    return "\n".join(f"{s['n']}. {s['story']}" for s in stories)


def write_table(folder: Path, k: int, prompt: str) -> list[dict]:
    """Round k's table: read from round<k>.txt when written, else written (three calls at most)."""
    done = folder / f"round{k}.txt"
    if done.exists():
        return [r for r in jsonl(folder / f"round{k}.jsonl")]
    base, metas = prompt, []
    for attempt in range(3):
        text, meta = llm.claude(prompt, WRITE_SYSTEM, effort=WRITE_EFFORT, timeout=3600)
        rows, problems = parse_table(text)
        append(folder / "calls.jsonl", {"step": f"write{k}", "attempt": attempt, "prompt_sha256": sha(prompt),
                                        "rows": len(rows), "problems": problems, "text": text, **meta})
        if not problems:
            (folder / f"round{k}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
            done.write_text(table_text(rows))
            print(f"round {k}: {len(rows)} rows", flush=True)
            return rows
        prompt = base + AGAIN.format(answer=text, problems="\n".join(f"- {p}" for p in problems))
    raise SystemExit(f"round {k}: no table in the line format after three calls")


def check_table(folder: Path, k: int, rows: list[dict], stories: list[dict], about: str, workers: int) -> dict:
    """Round k's check: {n: (has_data, missing)} for every S story."""
    out = folder / f"check{k}.jsonl"
    table = table_text(rows)
    done = {x["n"]: x for x in jsonl(out) if x["table_sha256"] == sha(table)}
    todo = [s for s in stories if s["n"] not in done]
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    print(f"check {k}: {len(todo)} stories in {len(batches)} calls", flush=True)

    def ask(batch: list[dict]):
        prompt = CHECK.format(about=about, table=table, items=story_lines(batch), **when())
        text, meta = llm.claude(prompt, CHECK_SYSTEM, effort=CHECK_EFFORT)
        got = llm.parse_json(text)
        if not isinstance(got, list) or [g.get("n") for g in got] != [s["n"] for s in batch] \
                or any(not isinstance(g.get("has_data"), bool) for g in got):
            raise ValueError(f"not one verdict per story in order: {text[:300]}")
        return got, {"prompt_sha256": sha(prompt), "text": text, **meta}

    for attempt in range(2):
        failed = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(ask, b): b for b in batches}
            for fut in as_completed(futures):
                batch = futures[fut]
                try:
                    got, meta = fut.result()
                except Exception as e:  # noqa: BLE001 — asked once more below
                    failed.append(batch)
                    print("FAILED", [s["n"] for s in batch], str(e)[:200], flush=True)
                    continue
                append(folder / "calls.jsonl", {"step": f"check{k}", "ns": [s["n"] for s in batch], **meta})
                for g in got:
                    row = {"n": g["n"], "has_data": g["has_data"], "missing": g.get("missing", ""),
                           "table_sha256": sha(table)}
                    append(out, row)
                    done[g["n"]] = row
        batches = failed
        if not batches:
            break
    if batches:
        raise SystemExit(f"check {k}: {sum(map(len, batches))} stories left unchecked; run again")
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("app")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    app_dir = HERE / "apps" / a.app
    folder = app_dir / "facts"
    folder.mkdir(parents=True, exist_ok=True)
    stories = jsonl(app_dir / "stories.jsonl")
    s_stories = [s for s in stories if s["class"] == "S"]
    about = json.loads((EXPERIMENTS / "story_support" / "inputs" / "apps.json").read_text())[a.app]["about"]
    base = WRITE.format(about=about, stories=story_lines(stories), **when())

    rows = write_table(folder, 1, base)
    verdicts = check_table(folder, 1, rows, s_stories, about, a.workers)
    for k in range(2, ROUNDS + 1):
        missing = [s for s in s_stories if not verdicts[s["n"]]["has_data"]]
        print(f"round {k - 1}: {len(missing)} S stories without data", flush=True)
        if not missing:
            break
        reasons = "\n".join(f"{s['n']}. {s['story']}\n   lacks: {verdicts[s['n']]['missing']}" for s in missing)
        rows = write_table(folder, k, base + REWRITE.format(table=table_text(rows).rstrip(), missing=reasons))
        verdicts = check_table(folder, k, rows, s_stories, about, a.workers)

    (folder / "table.txt").write_text(table_text(rows))
    (folder / "table.json").write_text(json.dumps({"app": a.app, "today": TODAY, "time": NOW, "zone": ZONE,
                                                   "rows": rows}, ensure_ascii=False, indent=1) + "\n")
    excluded = [{"n": s["n"], "sid": s["sid"], "fid": s["fid"], "class": s["class"], "kind": "no data in the facts",
                 "reason": verdicts[s["n"]]["missing"], "found_by": "facts.py"}
                for s in s_stories if not verdicts[s["n"]]["has_data"]]
    (folder / "excluded.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in excluded))
    print(f"{len(rows)} rows -> {folder / 'table.txt'}; {len(excluded)} S stories without data -> excluded.jsonl")


if __name__ == "__main__":
    sys.exit(main())
