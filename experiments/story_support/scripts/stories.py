"""The rows of the story-state matrix of one app (../README.md, 행: user story): its stories and their S, X or U class.

    python3 stories.py write      # STORIES_PER_FEATURE Connextra stories per feature; a call that wrote none checks each feature's stories
    python3 stories.py classify   # three calls sort every story into S, X or U; two that agree decide
    python3 stories.py all        # the two in order
    (--app <app> or --app all; Tasks.org by default)

The features are the app's latest API's (api_features.py, features.jsonl in the story set's folder, app_dir()). The
prompts were first written for Tasks.org; for another app they name it instead of "a to-do app" (say()).

The calls see only what ../README.md lets them see: the story writer and its checker see the features with their
evidence, never the app's tables or interface; the three classifiers see the story text only, each in its own order.
Every answer is kept in ../apps/<app>/api_set/cache/ by the sha256 of its system prompt and prompt, so a re-run
rebuilds every output from the saved answers without calling a model; calls.jsonl keeps each call's meta (model,
effort, usage, cost, commit, CLI version). A step whose output exists is not run again; delete the output to run it
anew. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import random
import re
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EXPERIMENTS = HERE.parent
_spec = importlib.util.spec_from_file_location("eval_llm", EXPERIMENTS / "shared" / "eval" / "llm.py")
llm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(llm)

# The folder under apps/<app>/ that holds the app's story set, built from the latest API's features (api_features.py),
# and every output made from it.
STORY_SET = "api_set"


def app_dir(app: str) -> Path:
    return HERE / "apps" / app / STORY_SET


APP = "tasksorg"
OUT = app_dir(APP)
CACHE = OUT / "cache"
FEATURES, STORIES, CALLS = OUT / "features.jsonl", OUT / "stories.jsonl", OUT / "calls.jsonl"
# What this experiment reads from outside its own outputs: the apps, their measured releases, each release's API
# description and the ported state schemas (inputs/README.md). Every step reads these copies; inputs/<app>/origin.json
# keeps the path and commit each was copied from.
INPUTS = HERE / "inputs"
APPS = json.loads((INPUTS / "apps.json").read_text())


def versions(app: str) -> list[dict]:
    """The app's measured releases, oldest first."""
    return json.loads((INPUTS / app / "versions.json").read_text())["versions"]


def measured(app: str) -> list[dict]:
    """The measured releases with the release added to them (add_release.py writes app_dir(app)/added.json) right
    after the release it follows, oldest first. Only the API judgments and the trajectory read the added release; the
    features, stories and table come from the measured releases alone."""
    vs = versions(app)
    path = app_dir(app) / "added.json"
    if not path.exists():
        return vs
    a = json.loads(path.read_text())
    i = next(k for k, v in enumerate(vs) if v["tag"] == a["after"]) + 1
    return vs[:i] + [{"tag": a["tag"], "commit": a["commit"], "date": a["date"], "extra": True, "added": True}] + vs[i:]


def origin(app: str) -> dict:
    """Copied path -> {"from": the path it was copied from, "commit": the commit it was copied from}."""
    return json.loads((INPUTS / app / "origin.json").read_text())
# The prompts were first written for Tasks.org; for another app these words are swapped for its own (say()).
APP_DESC, APP_DATA = "a to-do app", "tasks, lists and app"


def set_app(app: str) -> None:
    """Point the outputs and the prompts' app words at one app (Tasks.org keeps the words its prompts were run with)."""
    global APP, OUT, CACHE, FEATURES, STORIES, CALLS, APP_DESC, APP_DATA
    APP, OUT = app, app_dir(app)
    CACHE, FEATURES, STORIES, CALLS = OUT / "cache", OUT / "features.jsonl", OUT / "stories.jsonl", OUT / "calls.jsonl"
    if app == "tasksorg":
        APP_DESC, APP_DATA = "a to-do app", "tasks, lists and app"
    else:
        APP_DESC, APP_DATA = f"{APPS[app]['name']}, {APPS[app]['about']},", "data and app"


def say(system: str) -> str:
    return system.replace("a to-do app", APP_DESC).replace("tasks, lists and app", APP_DATA)

EFFORT = "high"
WORKERS = int(os.environ.get("STORY_WORKERS", "4"))  # calls at a time in one process
WRITE_CHUNK = 8
STORIES_PER_FEATURE = 5  # the number WRITE_SYSTEM asks for (@user 2026-11-13)
CLASSIFY_CHUNK = 25
VOTES = 3


# ---------------------------------------------------------------- calls

def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


# The CLI's words when the account has reached a usage limit ("You've hit your 5-hour limit · resets 9:20pm ...").
LIMIT_WORDS = re.compile(r"hit your [\w -]{0,20}limit|usage limit reached", re.I)
LIMIT_HIT = threading.Event()  # set when a call of this process met the limit; the calls after it stop at once
USED: set[str] = set()  # the answers (cache keys) this process used, saved or new: a step names its provenance by them
LIMIT_TEXT = ""  # what the CLI said at that call (it names when the limit resets)


class LimitReached(RuntimeError):
    """A call met the account's usage limit. Every answer received before it is saved, so the same step run again
    once calls go through (run_api_set.py) calls the model only for the answers still missing."""


def _bullet(o: dict) -> str:
    """One operation as the API documents list it (api_support.api_docs, feasible.agent_api_docs)."""
    return (f"\n- **{o['name']}**\n  - how to call: {o.get('how', '')}\n  - takes: {o.get('arguments', '')}"
            f"\n  - returns: {o.get('returns', '')}\n  - reads or writes: {o.get('reaches', '')}"
            f"\n  - rows: {o.get('rows', '')}")


def _superseded() -> list[tuple[str, str]]:
    """(the text now, the text before) of each operation description ../inputs/superseded.json names."""
    p = INPUTS / "superseded.json"
    if not p.exists():
        return []
    out = []
    for d in json.loads(p.read_text())["descriptions"]:
        now = next(json.loads(l) for l in (INPUTS / d["file"]).read_text().splitlines()
                   if l.strip() and json.loads(l)["id"] == d["id"])
        out.append((_bullet(now), _bullet(d["was"])))
    return out


SUPERSEDED = _superseded()
"""An operation description that changed after answers were made with it (../inputs/superseded.json): ask() looks a
saved answer up under the earlier text too, when the prompt holds the text now and no answer is saved under it."""


def ask(step: str, key: str, system: str, prompt: str, effort: str = EFFORT) -> str:
    """One call, or its saved answer. The cache key covers the system prompt, the prompt and the effort. A call that
    fails is not saved; one that fails on the account's usage limit raises LimitReached, and so does every later
    call of the process that has no saved answer, so a step stops within one call's retries of the limit."""
    h = sha(json.dumps([system, prompt, effort]))
    cached = CACHE / f"{h}.json"
    if not cached.exists():
        for now, before in SUPERSEDED:
            if now in system or now in prompt:
                h_ = sha(json.dumps([system.replace(now, before), prompt.replace(now, before), effort]))
                if (CACHE / f"{h_}.json").exists():
                    h, cached = h_, CACHE / f"{h_}.json"
                    break
    USED.add(h)
    if cached.exists():
        return json.loads(cached.read_text())["text"]
    global LIMIT_TEXT
    if LIMIT_HIT.is_set():
        raise LimitReached(LIMIT_TEXT)
    try:
        text, meta = llm.claude(prompt, system, effort=effort)
    except RuntimeError as e:
        if LIMIT_WORDS.search(str(e)):
            LIMIT_TEXT = str(e)
            LIMIT_HIT.set()
            raise LimitReached(LIMIT_TEXT) from e
        raise
    CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps({"step": step, "key": key, "text": text}, ensure_ascii=False))
    with CALLS.open("a") as f:
        f.write(json.dumps({"step": step, "key": key, "answer": h, **meta}, ensure_ascii=False) + "\n")
    return text


def last_commit(answers: set[str]) -> str | None:
    """The commit recorded on the last calls.jsonl line, in the order of the calls, whose answer is one of these: the
    code the newest of them was asked with. A rebuild from saved answers names the same commit as the run that made
    them."""
    commit = None
    for c in read_jsonl(CALLS):
        if c.get("answer") in answers:
            commit = c.get("commit")
    return commit


def ask_json(step: str, key: str, system: str, prompt: str, valid, lenient: bool = False) -> dict:
    """ask() whose answer must parse as JSON and pass valid(answer) -> list of problems; one retry names them.
    With lenient, a retried answer that still has problems is returned (the caller repairs it); otherwise it
    raises."""
    text = ask(step, key, system, prompt)
    try:
        ans = llm.parse_json(text)
        problems = valid(ans)
    except (ValueError, json.JSONDecodeError) as e:
        ans, problems = None, [f"not JSON: {e}"]
    if not problems:
        return ans
    retry = prompt + "\n\nYour previous answer had these problems; answer again in full:\n- " + "\n- ".join(problems)
    ans = llm.parse_json(ask(step, key + "#retry", system, retry))
    problems = valid(ans)
    if problems and not lenient:
        raise RuntimeError(f"{step} {key}: {problems[:5]}")
    return ans


def parallel(fn, items: list, workers: int = WORKERS) -> list:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, items))


# ---------------------------------------------------------------- 1. stories

WRITE_SYSTEM = """You write user stories for features that a to-do app added after its first release. Each feature comes with what users can now do, the changelog line or commit it comes from, and sometimes the GitHub issues or pull requests behind it.

Write each feature as user stories in the Connextra form: "As a <role>, I want <capability>, so that <benefit>."
- Write exactly five stories per feature. Each asks for a different thing a user can now do with the feature: a different part of what it gives, a different situation or kind of information it is used on, or a different kind of user who wants it for a different reason. No two stories ask for the same thing in other words.
- The capability is what the user wants to do with their own tasks, lists and app, in the user's words. Do not name a screen, menu, button, field, table, column, setting key, function or any other code identifier, even when the evidence does.
- Each story asks only for what the feature newly lets users do: add nothing the feature does not give. Together the five stories cover everything it gives.
- The role is the kind of person who wants this (for example "someone who plans their week ahead"); write "a user" only when nothing more specific fits. The benefit says why they want it; use the issues when they say why.

Answer with JSON only: {"features": [{"fid": "<fid>", "stories": ["As a ...", "..."]}]}, with every feature given, in the order given."""

CHECK_SYSTEM = """You check user stories against the feature of a to-do app they were written for. Another writer wrote the stories from the feature's description and evidence.

For each feature, check each of its stories:
1. It asks for something this feature newly lets users do, and adds nothing the feature does not give.
2. It is in the user's words: it names no screen, menu, button, field, table, column, setting key, function or other code identifier.
3. It has the form "As a <role>, I want <capability>, so that <benefit>."
Then check the feature as a whole: together, its stories cover what the feature lets users do.

Answer with JSON only: {"features": [{"fid": "<fid>", "covered": true or false, "missing": "<what no story covers, or empty>", "stories": [{"n": <story number>, "ok": true or false, "why": "<which check fails and how, or empty>"}]}]}, with every feature and every story given."""


def feature_text(f: dict) -> str:
    return (f"Feature {f['fid']} (release {f['release']}, {f['date']})\n- Title: {f['title']}\n"
            f"- Users can now: {f['user_can_now']}\n- Evidence: {f['evidence']}\n{f['issues_text']}")


def chunks(items: list, size: int) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def valid_written(fids: list[str]):
    def check(ans) -> list[str]:
        got = {x.get("fid"): x.get("stories") for x in (ans or {}).get("features", [])}
        out = [f"feature {fid} is missing" for fid in fids if fid not in got]
        for fid, stories in got.items():
            if fid in fids and isinstance(stories, list) and len(stories) != STORIES_PER_FEATURE:
                out.append(f"feature {fid}: write exactly {STORIES_PER_FEATURE} stories, not {len(stories)}")
            if fid in fids and (not stories or not all(isinstance(s, str) and s.lower().startswith("as ")
                                                       and "i want" in s.lower() and "so that" in s.lower()
                                                       for s in stories)):
                out.append(f"feature {fid}: every story must read 'As a <role>, I want <capability>, so that <benefit>'")
        return out
    return check


def valid_checked(expected: dict[str, int]):
    def check(ans) -> list[str]:
        got = {x.get("fid"): x for x in (ans or {}).get("features", [])}
        out = []
        for fid, n in expected.items():
            x = got.get(fid)
            if x is None:
                out.append(f"feature {fid} is missing")
                continue
            ns = sorted(s.get("n") for s in x.get("stories", []))
            if ns != list(range(1, n + 1)) or not isinstance(x.get("covered"), bool):
                out.append(f"feature {fid}: give covered and one entry for each story 1..{n}")
        return out
    return check


def write_round(feats: list[dict], notes: dict[str, str], step: str) -> dict[str, list[str]]:
    def one(group: list[dict]) -> dict:
        body = "Features:\n\n" + "\n".join(feature_text(f) for f in group)
        if notes:
            body += ("\nA checker found problems with earlier stories for these features. Write each feature's "
                     "stories again, fixing them:\n\n" + "\n\n".join(notes[f["fid"]] for f in group))
        fids = [f["fid"] for f in group]
        ans = ask_json(step, ",".join(fids), say(WRITE_SYSTEM), body, valid_written(fids))
        return {x["fid"]: x["stories"] for x in ans["features"] if x["fid"] in fids}
    out = {}
    for part in parallel(one, chunks(feats, WRITE_CHUNK)):
        out.update(part)
    return out


def check_round(feats: list[dict], stories: dict[str, list[str]], step: str) -> dict[str, dict]:
    def one(group: list[dict]) -> dict:
        body = "\n".join(feature_text(f) + "Stories:\n" + "\n".join(f"{i}. {s}" for i, s in
                                                                  enumerate(stories[f["fid"]], 1)) + "\n"
                         for f in group)
        expected = {f["fid"]: len(stories[f["fid"]]) for f in group}
        ans = ask_json(step, ",".join(expected), say(CHECK_SYSTEM), body, valid_checked(expected))
        return {x["fid"]: x for x in ans["features"] if x["fid"] in expected}
    out = {}
    for part in parallel(one, chunks(feats, WRITE_CHUNK)):
        out.update(part)
    return out


def failing(verdict: dict) -> bool:
    return not verdict["covered"] or not all(s["ok"] for s in verdict["stories"])


def note(f: dict, stories: list[str], verdict: dict) -> str:
    lines = [f"Feature {f['fid']}: earlier stories"] + [f"  {i}. {s}" for i, s in enumerate(stories, 1)]
    lines += [f"  problem with story {s['n']}: {s['why']}" for s in verdict["stories"] if not s["ok"]]
    if not verdict["covered"]:
        lines.append(f"  not covered by any story: {verdict['missing']}")
    return "\n".join(lines)


def write() -> None:
    if STORIES.exists():
        print(f"{STORIES.name} exists; skipped")
        return
    feats = read_jsonl(FEATURES)
    stories = write_round(feats, {}, "write")
    verdicts = check_round(feats, stories, "check")
    redo = [f for f in feats if failing(verdicts[f["fid"]])]
    attempt = {f["fid"]: 1 for f in feats}
    if redo:
        notes = {f["fid"]: note(f, stories[f["fid"]], verdicts[f["fid"]]) for f in redo}
        again = write_round(redo, notes, "rewrite")
        verdicts.update(check_round(redo, again, "recheck"))
        stories.update(again)
        attempt.update({f["fid"]: 2 for f in redo})
    rows, dropped = [], 0
    for f in feats:
        v = verdicts[f["fid"]]
        ok = {s["n"]: s for s in v["stories"]}
        for n, text in enumerate(stories[f["fid"]], 1):
            row = {"sid": f"{f['fid']}/{n}", "fid": f["fid"], "release": f["release"], "date": f["date"],
                   "story": text, "attempt": attempt[f["fid"]], "check_ok": ok[n]["ok"], "check_why": ok[n]["why"],
                   "feature_covered": v["covered"], "feature_missing": v.get("missing", "")}
            dropped += not ok[n]["ok"]
            rows.append(row)
    write_jsonl(STORIES, rows)
    kept = sum(r["check_ok"] for r in rows)
    print(f"{len(rows)} stories for {len(feats)} features ({len(redo)} features rewritten once); "
          f"{kept} pass the check, {dropped} do not and are left out of the set; "
          f"{sum(1 for f in feats if not verdicts[f['fid']]['covered'])} features not fully covered -> {STORIES}")


# ---------------------------------------------------------------- 2. S / X / U

CLASSIFY_SYSTEM = """You sort user stories of a to-do app into three classes, S, X and U, by what the app needs in order to do what the story wants.

S: it is done by reading and changing information the app holds: records, relations among users, settings and what the app remembers about its screens, and the state of the running app. Simple calculations over that information count as S, and so do actions outside the app that the app carries out as that information prescribes (playing the song the user chose, sending the reminder the user set for a time).
X: it needs something that the app's information does not determine: an AI's output at that moment, another service, a device sensor, live voice or video, or logic beyond simple calculation.
U: it is only about accounts, moving between screens, fixed help text, or settings that change only the look of the app or its language.

Judge each story on its own. Answer with JSON only: {"classes": [{"sid": "<sid>", "class": "S" or "X" or "U", "why": "<one sentence>"}]}, with every story given."""


def classify() -> None:
    rows = read_jsonl(STORIES)
    if rows and "class" in rows[0]:
        print("classes exist in stories.jsonl; skipped")
        return
    use = [r for r in rows if r["check_ok"]]

    def vote(v: int) -> dict[str, dict]:
        order = use[:]
        random.Random(v).shuffle(order)
        out = {}
        for group in chunks(order, CLASSIFY_CHUNK):
            sids = [r["sid"] for r in group]

            def valid(ans, sids=sids) -> list[str]:
                got = {x.get("sid"): x.get("class") for x in (ans or {}).get("classes", [])}
                return [f"story {s}: give class S, X or U" for s in sids if got.get(s) not in ("S", "X", "U")]
            body = "Stories:\n" + "\n".join(f"- {r['sid']}: {r['story']}" for r in group)
            ans = ask_json(f"classify{v}", ",".join(sids), say(CLASSIFY_SYSTEM), body, valid, lenient=True)
            got = {x.get("sid"): x for x in (ans or {}).get("classes", [])
                   if x.get("sid") in sids and x.get("class") in ("S", "X", "U")}
            left = [r for r in group if r["sid"] not in got]
            if left:  # a story still without a class after the retry is asked again on its own group
                lsids = [r["sid"] for r in left]
                again = ask_json(f"classify{v}", ",".join(lsids), say(CLASSIFY_SYSTEM),
                                 "Stories:\n" + "\n".join(f"- {r['sid']}: {r['story']}" for r in left),
                                 lambda a, lsids=lsids: valid(a, lsids))
                got.update({x["sid"]: x for x in again["classes"] if x["sid"] in lsids})
            out.update(got)
        return out
    votes = parallel(vote, list(range(VOTES)))
    for r in rows:
        if not r["check_ok"]:  # left out of the set by the check
            r.update(votes=None, vote_why=None)
            r["class"] = None
            continue
        got = [votes[v][r["sid"]]["class"] for v in range(VOTES)]
        top, n = Counter(got).most_common(1)[0]
        r["votes"] = got
        r["vote_why"] = [votes[v][r["sid"]]["why"] for v in range(VOTES)]
        r["class"] = top if n >= 2 else "split"  # three different classes: not S (../README.md 범위)
    write_jsonl(STORIES, rows)
    c = Counter(r["class"] for r in rows if r["check_ok"])
    print(f"classes of {len(use)} stories: {dict(c)}; unanimous {sum(1 for r in use if len(set(r['votes'])) == 1)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["write", "classify", "all"])
    ap.add_argument("--app", default="tasksorg", choices=list(APPS) + ["all"])
    args = ap.parse_args()
    for app in (list(APPS) if args.app == "all" else [args.app]):
        set_app(app)
        OUT.mkdir(parents=True, exist_ok=True)
        steps = {"write": write, "classify": classify}
        for name in (steps if args.step == "all" else [args.step]):
            steps[name]()


if __name__ == "__main__":
    main()
