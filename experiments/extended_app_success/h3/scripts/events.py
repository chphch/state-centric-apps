"""Hypothesis 3's records, tidied once into events that belong to no app (../README.md, user story 와 요청: 초기 상태),
so that every build starts from the same reading of the records.

    python3 events.py tidy [--workers 6]    # each user's record, a day per call, into events
    python3 events.py check [--workers 6]   # a separate call compares lines with their events

- tidy: for each user and each day of the four-week record, one `claude -p` call (../../shared/eval/llm.py) at
  EFFORT turns every line into the events that say what the app keeps after it: "set" (create a thing or change its
  values), "remove", or "none" (the line changes nothing the app keeps). A thing has one of KINDS, an id that never
  changes and, for a part of something, the id it belongs to ("of"). The call gets the things that exist before the
  day (built by code from the earlier days' events), never the app, a schema, the requests or the split. Code
  checks every line has an event, the kinds, and that every "of" exists; a day that fails is asked again with what
  is wrong (three calls). Writes apps/<app>/events/<pid>.jsonl (the events in line order) and calls.jsonl; resumes
  by (user, day). A rerun gives other events, so the files are frozen once written.
- check: for each user, the lines that the request set relies on and SAMPLE more at random (random.Random(SEED)) go
  with their events, and with up to CONTEXT earlier lines of the same day and their events (a change is put down
  once, at the first line that says it), go to a call at EFFORT that did not write them; it answers per line whether
  the events hold what the line says the app keeps (ok, missing or wrong, with why). Writes apps/<app>/events/check.jsonl. A mistake that
  recurs across users is fixed in the instruction and every user is tidied again; one that code can find on every
  line is fixed by one rule; the rest are fixed by hand in events/fixed.jsonl with a reason (../../shared/eval/
  README.md §앱의 초기 상태), and final() gives the events with those fixes in place.
"""
import argparse
import csv
import datetime as dt
import importlib.util
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
DATA = HERE / "stories" / "data"
APPS = HERE / "apps"
sys.path.insert(0, str(HERE.parents[1] / "shared" / "requests" / "scripts"))
from common import append_jsonl, load_json, parse_json, read_jsonl, run_parallel  # noqa: E402

_spec = importlib.util.spec_from_file_location("eval_llm", HERE.parents[1] / "shared" / "eval" / "llm.py")
llm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(llm)

EFFORT = "medium"
SEED = 20261104
SAMPLE = 20
CONTEXT = 8
KINDS = ("child", "allergy", "restriction", "family_food", "accepted_food", "setup", "meal", "food", "ingredient",
         "outcome", "reason", "photo", "suggestion", "plan", "try", "note")
SYSTEM = ("You turn a caregiver's record of an app into structured events. Follow the format exactly and answer with "
          "JSON only.")
TIDY = """Below is one day of a caregiver's four-week record of an app where they keep track of a young child's meals. Each line has a number, a time and who did it: said (told the app's assistant, which then did it), did (done on the app's own screens), app (done by the app itself). Turn every line into the events that say what the app keeps after it, in the order of the lines.

An event is {{"line": <number>, "do": "set" or "remove" or "none", "kind": <kind>, "id": <id>, "of": <id of what it belongs to, or null>, "values": {{...}}, "rest": "<what the line says that the values do not hold, or empty>"}}.
- "set" creates the thing named by id, or changes the values it gives; "remove" deletes it; "none" means the line changes nothing the app keeps (looking at a screen, searching, asking, the app only showing or confirming something), with kind, id, of and values null.
- Put each change down once, at the first line that says it was done. A later line that only confirms it is "none"; an app line that says the app did something no earlier line put down (recorded a try, saved a meal, added a reason) gets the events.
- A said line is done by the assistant: when the person tells it what was served, how the child took a food or anything else to keep, the events go at that line, and the app line that confirms it is "none". A said line that only asks something is "none".
- When a line names several things (several foods, accepted foods, outcomes or reasons), set every one of them.
- Put down only what the line says the app keeps, in the line's own words for names and amounts; add no value the line does not give (a meal type, a setting or a flag it does not name). A meal's setting is where and with whom the child ate; who cooked goes in rest.
- A new meal's values always give its date (YYYY-MM-DD) and its type.
- A meal's status is "draft" when the line says it is a draft or left unfinished, and "saved" when the line says it was saved, finished or completed, or when the assistant records a meal it was told about and the person does not ask to keep it as a draft. A meal started on the screens stays a draft until a line saves or finishes it.
- A meal is one thing however many lines put it down. A line that starts, enters or fills in a meal with the same date and type as one that an earlier line of the day put down, or that the things below hold, means that meal: set only its new values. It is a second meal only when the line says it is another one.
- What the person says they will put in later, or leaves for someone else to fill in, is not kept at that line: put down only what the line says to keep now.
- Attach an outcome or a reason to the food or ingredient the line names. When it names a part of a food (the peas in a cake, the coating of the fish), set that ingredient of the food and attach to it.
- Linking a suggestion to a food that is planned or about to be served is a plan. When a line says the suggestion was tried at a meal or counted as a try, set its try (of the suggestion, with the meal's food) as well as its status "tried"; a plan stays when it is later tried.
- The kinds, their ids and their values:
  - child: name, age, notes (id "child")
  - allergy: food, required (true when it must always be avoided), note (id "allergy:<food>")
  - restriction: what, note: a required diet or rule that is not an allergy (id "restriction:<short name>")
  - family_food: what, note: the family's food choices (id "family:<short name>")
  - accepted_food: food, note: a food the child already accepts (id "accepted:<food>")
  - setup: status, "draft" or "finished" (id "setup")
  - meal: date (YYYY-MM-DD), type (breakfast, lunch, dinner, tea, supper, snack and so on), setting (where and with whom), status ("draft" or "saved") (id "meal:<date>:<type>", with ":2" and so on for a second one)
  - food: name, detail (how it was prepared or served), new (true when offered for the first time); of a meal (id "<meal id>/food:<name>")
  - ingredient: name; of a food (id "<food id>/ingredient:<name>")
  - outcome: taken (how the child took it, in the person's words: all eaten, most, half, a little, tasted, refused, picked out and so on), note; of a food or an ingredient (id "<food or ingredient id>/outcome")
  - reason: text, certain (false unless the person says it is certain); of a food (id "<food id>/reason:<n>")
  - photo: when, "before" or "after"; of a meal (id "<meal id>/photo:<when>")
  - suggestion: text, foods, why, status ("shown", "withheld", "kept", "dismissed" or "tried") (id "suggestion:<n>")
  - plan: food (the id of the food it is planned for); of a suggestion: the suggestion linked to a food that is planned or about to be served, before it is tried (id "<suggestion id>/plan:<meal id>")
  - try: food (the id of the food it was tried as); of a suggestion: the suggestion tried as that food (id "<suggestion id>/try:<meal id>")
  - note: text: anything else the app keeps that no kind above holds (id "note:<n>")
- Use the ids below for things that already exist. Give a new thing the next free id. An id never changes: a new date or type of a meal is a "set" of its values.

Things that exist before this day (id | kind | of | values):
{registry}

Lines:
{lines}

Answer with JSON only: {{"events": [...]}}"""

AGAIN = """

Your answer was:
{answer}

It has these problems:
{problems}

Answer again with JSON only, in the same format."""

CHECK_SYSTEM = "You check structured events against the record lines they came from. Answer with JSON only."
CHECK = """Below are lines of a caregiver's record of an app where they keep track of a young child's meals (said: told the app's assistant, which then did it; did: done on the app's screens; app: done by the app itself), each with the events written for it. An event says what the app keeps after the line: "set" creates or changes a thing, "remove" deletes it, "none" means the line changes nothing the app keeps. A change is put down once, at the first line that says it, so a line that only confirms an earlier change has "none".

The events follow these conventions, so judge them by these too:
- A said line is done by the assistant: what the person tells it to keep goes in events at that line; a said line that only asks something is "none". An app line that says the app did something no earlier line put down gets the events.
- A new meal's values give its date and type. A meal's status is "draft" when the line says it is a draft or left unfinished, and "saved" when the line says it was saved, finished or completed, or when the assistant records a meal it was told about and the person does not ask to keep it as a draft; a meal started on the screens stays a draft until a line saves or finishes it.
- A setting is where and with whom the child ate; who cooked goes in rest. An outcome or reason is attached to the food or ingredient the line names. Linking a suggestion to a food that is planned or about to be served is a plan; a tried suggestion has a try as well as its status "tried", and a plan stays when it is later tried.
- A meal is one thing however many lines put it down: a line that starts or enters a meal with the same date and type as one already put down means that meal, unless the line says it is another one. What the person says they will put in later is not kept at that line.

Each line comes with the earlier lines of the same day and their events. A change put down at one of those earlier lines counts as put down; judge only the line itself.

For each line, answer whether its events hold what the line says the app keeps: "ok"; "missing" when something the line says the app keeps is not in the events (and not put down at an earlier line, as far as you can tell); "wrong" when an event says something the line does not say, or gives a wrong value.

{items}

Answer with JSON only: {{"lines": [{{"line": <number>, "verdict": "ok" or "missing" or "wrong", "why": "<one sentence; empty when ok>"}}]}}"""


def app_dir() -> Path:
    rows = list(csv.DictReader(open(DATA / "draw.tsv"), delimiter="\t"))
    if len(rows) != 1:
        sys.exit(f"draw.tsv holds {len(rows)} apps; this script handles one")
    return APPS / rows[0]["repo"].replace("/", "_")


def log_lines(pid: str) -> list[str]:
    return [x.strip() for x in (app_dir() / "users" / "logs" / f"{pid}.txt").read_text().splitlines() if x.strip()]


def chunks(p: dict) -> list[tuple[int, list[int]]]:
    """The record's line numbers (1-based) by day of the 28-day window: a call reads one day, as the shared
    conversion does (../../shared/eval/README.md §앱의 초기 상태)."""
    start = dt.date.fromisoformat(p["log_start"])
    out: dict[int, list[int]] = {}
    for n, line in enumerate(log_lines(p["pid"]), 1):
        out.setdefault((dt.date.fromisoformat(line[:10]) - start).days, []).append(n)
    return sorted(out.items())


def apply(registry: dict, events: list[dict]) -> None:
    for e in events:
        if e["do"] == "set":
            thing = registry.setdefault(e["id"], {"kind": e["kind"], "of": e["of"], "values": {}})
            thing["values"].update(e["values"] or {})
        elif e["do"] == "remove":
            gone = {e["id"]}
            while True:  # a removed thing takes its parts with it, and their parts
                more = {k for k, v in registry.items() if v["of"] in gone and k not in gone}
                if not more:
                    break
                gone |= more
            for k in gone:
                registry.pop(k, None)


def registry_text(registry: dict) -> str:
    return "\n".join(f"{k} | {v['kind']} | {v['of'] or '-'} | {json.dumps(v['values'], ensure_ascii=False)}"
                     for k, v in registry.items()) or "(nothing yet)"


def problems(ans, numbers: list[int], registry: dict) -> list[str]:
    if not isinstance(ans, dict) or not isinstance(ans.get("events"), list):
        return ["the answer is not one JSON object with a list of events"]
    out, known, seen = [], set(registry), set()
    for i, e in enumerate(ans["events"], 1):
        if not isinstance(e, dict) or e.get("line") not in numbers:
            out.append(f"event {i} has no line number of this day")
            continue
        seen.add(e["line"])
        if e.get("do") == "none":
            continue
        if e.get("do") not in ("set", "remove") or e.get("kind") not in KINDS or not e.get("id"):
            out.append(f"event {i} (line {e['line']}) needs do set/remove/none, a kind of the list and an id")
            continue
        if e.get("of") and e["of"] not in known:
            out.append(f"event {i} (line {e['line']}) belongs to {e['of']}, which does not exist")
        if e["do"] == "set":
            known.add(e["id"])
        else:
            known.discard(e["id"])
    out += [f"line {n} has no event" for n in numbers if n not in seen]
    return out


def tidy_user(p: dict) -> list[dict]:
    folder = app_dir() / "events"
    done = {(r["pid"], r["chunk"]) for r in read_jsonl(folder / "calls.jsonl")}
    registry: dict = {}
    for e in read_jsonl(folder / f"{p['pid']}.jsonl"):
        apply(registry, [e])
    lines, written = log_lines(p["pid"]), []
    for chunk, numbers in chunks(p):
        if (p["pid"], chunk) in done:
            continue
        base = TIDY.format(registry=registry_text(registry),
                           lines="\n".join(f"{n}. {lines[n - 1]}" for n in numbers))
        prompt, metas = base, []
        for _ in range(3):
            text, meta = llm.claude(prompt, SYSTEM, effort=EFFORT)
            metas.append(meta)
            try:
                ans = parse_json(text)
            except ValueError:
                ans = None
            wrong = problems(ans, numbers, registry)
            if not wrong:
                break
            prompt = base + AGAIN.format(answer=text, problems="\n".join(f"- {w}" for w in wrong[:20]))
        else:
            raise RuntimeError(f"{p['pid']} day {chunk}: {wrong[:5]}")
        events = sorted(ans["events"], key=lambda e: e["line"])
        for e in events:
            e["at"] = lines[e["line"] - 1][:10] + " " + lines[e["line"] - 1][15:20]
        apply(registry, events)
        for e in events:
            append_jsonl(folder / f"{p['pid']}.jsonl", e)
        append_jsonl(folder / "calls.jsonl", {"pid": p["pid"], "chunk": chunk, "events": len(events), "calls": len(metas),
                                              "meta": metas[-1]})
        written.append(chunk)
    return written


def tidy(workers: int) -> None:
    people = load_json(app_dir() / "users" / "design.json")["personas"]
    for p, res in run_parallel(tidy_user, people, workers=workers):
        print(p["pid"], "FAILED" if isinstance(res, Exception) else f"{len(res)} days", res if isinstance(res, Exception) else "",
              flush=True)


def final(pid: str) -> list[dict]:
    """pid's events with the hand fixes of events/fixed.jsonl in place, in line order. The file holds a decision for
    every line the check flagged ({"pid", "line", "decision", "reason"}): "keep" leaves the line as tidied, "fix"
    replaces every event of the line with its "events". The code that puts the records into a build reads these."""
    folder = app_dir() / "events"
    fixes = {r["line"]: r for r in read_jsonl(folder / "fixed.jsonl") if r["pid"] == pid and r["decision"] == "fix"}
    lines = log_lines(pid)
    out = [e for e in read_jsonl(folder / f"{pid}.jsonl") if e["line"] not in fixes]
    for n, fix in fixes.items():
        out += [{**e, "line": n, "at": lines[n - 1][:10] + " " + lines[n - 1][15:20]} for e in fix["events"]]
    return sorted(out, key=lambda e: e["line"])  # stable, so a line keeps the order of its events


def relied_lines(pid: str, request_set: list[dict]) -> set[int]:
    """The line numbers of pid's record that its requests rely on ("YYYY-MM-DD[ Ddd] HH:MM" in relies_on)."""
    stamps = {}
    for n, line in enumerate(log_lines(pid), 1):
        stamps.setdefault(line[:10] + " " + line[15:20], []).append(n)
    out = set()
    for r in request_set:
        if r["pid"] != pid:
            continue
        for s in r.get("relies_on") or []:
            m = re.match(r"(\d{4}-\d{2}-\d{2})(?: \w{3})? (\d{2}:\d{2})", str(s))
            if m:
                out.update(stamps.get(f"{m.group(1)} {m.group(2)}", []))
    return out


def check_user(p: dict) -> dict:
    folder = app_dir() / "events"
    request_set = read_jsonl(app_dir() / "requests" / "request_set.jsonl")
    lines = log_lines(p["pid"])
    relied = relied_lines(p["pid"], request_set)
    rest = sorted(set(range(1, len(lines) + 1)) - relied)
    drawn = set(random.Random(f"{SEED}-{p['pid']}").sample(rest, min(SAMPLE, len(rest))))
    chosen = sorted(relied | drawn)
    events = read_jsonl(folder / f"{p['pid']}.jsonl")
    def of_line(n: int) -> str:
        return json.dumps([{k: e.get(k) for k in ("do", "kind", "id", "of", "values", "rest")} for e in events
                           if e["line"] == n], ensure_ascii=False)
    items = []
    for n in chosen:
        before = [m for m in range(1, n) if lines[m - 1][:10] == lines[n - 1][:10]][-CONTEXT:]
        context = "".join(f"\n  earlier {m}: {lines[m - 1]}\n    events: {of_line(m)}" for m in before)
        items.append(f"Line {n}: {lines[n - 1]}\nEvents: {of_line(n)}" + (f"\nEarlier lines that day:{context}" if context else ""))
    text, meta = llm.claude(CHECK.format(items="\n\n".join(items)), CHECK_SYSTEM, effort=EFFORT)
    verdicts = {v["line"]: v for v in parse_json(text)["lines"]}
    missing = [n for n in chosen if n not in verdicts]
    if missing:
        raise RuntimeError(f"{p['pid']}: no verdict for lines {missing[:5]}")
    return {"pid": p["pid"], "lines": [{"line": n, "relied": n in relied, **{k: verdicts[n].get(k) for k in ("verdict", "why")}}
                                       for n in chosen], "meta": meta}


def check(workers: int) -> None:
    folder = app_dir() / "events"
    done = {r["pid"] for r in read_jsonl(folder / "check.jsonl")}
    people = [p for p in load_json(app_dir() / "users" / "design.json")["personas"] if p["pid"] not in done]
    for p, res in run_parallel(check_user, people, workers=workers):
        if isinstance(res, Exception):
            print(p["pid"], "FAILED", res, flush=True)
            continue
        append_jsonl(folder / "check.jsonl", res)
        bad = [x for x in res["lines"] if x["verdict"] != "ok"]
        print(p["pid"], f"{len(res['lines'])} lines, {len(bad)} not ok", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("tidy", "check"))
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    tidy(args.workers) if args.step == "tidy" else check(args.workers)


if __name__ == "__main__":
    main()
