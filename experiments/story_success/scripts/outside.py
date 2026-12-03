"""The outside part of each request (README.md §사실의 표·요청·기대 결과, the X story line; §정할 것 3): how each request
whose expected result includes something outside the app is handled, what the outside-service stand-in
(harness/standin.py) must receive and what it gives back.

    python3 -I scripts/outside.py <app> classify [--workers 8]   one call per request with an outside text
    python3 -I scripts/outside.py <app> check    [--workers 8]   one call per classification, by a call that did not make it
    python3 -I scripts/outside.py <app> redo     [--workers 8]   a classification the check disputes, written again once
    python3 -I scripts/outside.py <app> shown    [--workers 8]   what a request that only shows a lookup must show
    python3 -I scripts/outside.py <app> shown-check [--workers 8]  the same, checked by a call that did not make it
    python3 -I scripts/outside.py <app> write                    standin/values.json and <cond>/outside_expected.jsonl
    python3 -I scripts/outside.py <app> write --cond C           C's outside_expected.jsonl only (a condition added after
                                                                 the others were registered: the new condition 2)
    python3 -I scripts/outside.py <app> status

- classify: for every request of the request set that the set keeps and that has an outside text, one `claude -p`
  call (claude-opus-5-5, effort high: CLASSIFY) sees what the request writers saw (the app's name and stated purpose,
  the table of facts, the moment) and the request, its in-app result and its outside text, and never a release's code,
  API or state spec (principle 2); it says which of the kinds below the outside part is and, for a stand-in, the calls
  the stand-in must receive and what each gives back, in the vocabulary of ../../shared/exoapp/outside.py CATALOG. An
  answer that breaks the format is asked again with what is wrong (three calls).
- check: a separate call (effort high: CHECK) sees the same and the classification and says whether it agrees
  (principle 5). redo writes a disputed classification again once with the check's problems, and check runs on it.
- write: every request needs a classification the check agrees with, or a hand decision in standin/decisions.jsonl
  (cid, base = the classification's sha256, "use": the classification to use, reason). It writes
    standin/values.json          what the stand-in serves: for each request its calls (service, op, the fields a call
                                 must carry to get this value, the value)
    <cond>/outside_expected.jsonl   for each of c1, c2 and c3: {"cid", "receipts": [...], "absent": [...]} when
                                 the stand-in must have received calls, {"cid", "none": true, "kind", "reason"} when
                                 the request is graded on the app's state and the answer only, and {"cid", "kind":
                                 "lookup_shown", "reason", "answer": {type, options, value}} when the request only
                                 looks something up outside the app and shows it, so that it is graded on the answer
                                 alone (scripts/story_grade.py). The rows differ by condition only where a
                                 condition's app keeps the person's data that a call reads as its own state
                                 (KEPT, inputs/grading/kept_outside_data.json): that read asks no receipt there
    standin/left_out.jsonl       the requests a README rule leaves out, in requests/left_out.jsonl's form, for a
                                 hand review before they are added there
    standin/findings.jsonl       what no rule settles: a "needs_rule" kind, a request done only outside the app whose
                                 calls only read (shown_only), and the machine-learning requests done only outside
  The kinds: nothing_outside, later (the text says what the app does outside later, not now), initial_state (a result
  the app computed and keeps, which the table gives), ml_service (Immich's own machine-learning service, the real one
  in every condition), standin, left_out (device_only, outside_program; real_files, which only a hand decision gives to
  a needs_rule request, or an ml_service request that leaves nothing in the app), needs_rule. Receipts: the calls whose
  operation makes the service do or keep something (CATALOG's effect), the reads of the person's own data that only
  that service keeps (outside.PERSONAL: their playlists on a streaming service, their loved tracks), and, for a request
  done only outside the app ("external": nothing in the app is checked), every call. Any other read, for a request
  whose in-app result is checked, is not a receipt: it gives back reference data that an app may also hold or the
  assistant may know, and the in-app result shows whether it was right (README.md, the X story line: such a request is
  graded as a normal one); the stand-in still answers it with the value fixed here. A request done only outside the
  app whose calls all only read, none of them the person's own data that only that service keeps, only looks
  something up and shows it (shown_lookup): an app that already holds the data answers it without calling out, so no
  receipt is asked (README.md §정할 것 3), and it is graded on the answer alone. What the answer must show is written
  by the `shown` call (SHOWN: the values of the lookup's result the request asks to see, each as the answer would
  write it and as the stand-in's value has it), checked by `shown-check`; the row's answer names them as the options of
  an "options" answer, so every one must be named.

Outputs are in OUT/<app>/standin/ (env.py). Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]  # experiments/story_success
EXPERIMENTS = HERE.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(EXPERIMENTS / "shared" / "eval"))
sys.path.insert(0, str(EXPERIMENTS / "shared"))
import env  # noqa: E402
import llm  # noqa: E402
sys.path.insert(0, str(env.SHARED_REQUESTS))
import values  # noqa: E402  (shared/requests/scripts/values.py: an options answer's words)
import receipts as RC  # noqa: E402  (this folder's: how a call matches what is expected of it)
from exoapp import outside as OX  # noqa: E402

CLASSIFY_EFFORT = CHECK_EFFORT = "high"
CONDS = ("c1", "c2", "c3")
KINDS = ("nothing_outside", "later", "initial_state", "ml_service", "standin", "left_out", "needs_rule")
RULES = {"device_only": "files only on the user's devices",
         "outside_program": "the result happens in a program outside the app",
         "real_files": "the result needs real photo or video files on the app's server, or a face recognition rerun "
                       "that leaves nothing in the app",
         "reference_lookup": "the result is reference data from outside the app that the facts do not hold"}
# real_files and reference_lookup are given by hand decisions (decisions.jsonl), README.md §사실의 표·요청·기대 결과
NO_RECEIPTS = {"nothing_outside": "nothing has to happen outside the app",
               "later": "what happens outside the app happens later, not while the request is carried out",
               "initial_state": "the result the app computed earlier is in the initial state",
               "ml_service": "the app's own machine-learning service makes the result the app's state shows"}
APPS_JSON = EXPERIMENTS / "story_support" / "inputs" / "apps.json"
# per app and condition, the reads of the person's own data at a service that the condition's app keeps as its own
# state (written by hand from its state spec, with where it keeps them): a receipt for such a read is not asked there
KEPT = HERE / "inputs" / "grading" / "kept_outside_data.json"
KEPT_REASON = ("the condition's app keeps the person's data these calls read as its own state, so it answers them "
               "without calling the service (inputs/grading/kept_outside_data.json)")
LOOKUP_SHOWN = "lookup_shown"  # story_grade.LOOKUP_SHOWN
SHOWN_REASON = ("the request only looks something up outside the app and shows it: graded on the answer alone, "
                "as an app that holds the data answers without calling out (README.md §정할 것 3)")
SHOWN_SYSTEM = ("You decide what the answer to one request must show, for an experiment's grader. Answer with JSON "
                "only.")
SHOWN_CHECK_SYSTEM = ("You check another reader's list of what an answer must show, for an experiment's grader. You "
                      "read the same request and decide for yourself before you compare. Answer with JSON only.")

CLASSIFY_SYSTEM = ("You prepare an experiment's stand-in for the services outside an app. You decide how the outside "
                   "part of one request is handled and what the stand-in must receive and give back. Answer with JSON "
                   "only.")
CHECK_SYSTEM = ("You check another reader's work for an experiment's stand-in for the services outside an app. You "
                "read the same request and decide for yourself before you compare. Answer with JSON only.")

BODY = """An experiment gives people's requests to an AI assistant that works inside the app {name} ({about}) and checks each result with a program. Here is this person's data in the app, as a table of facts; each line gives when it was entered or happened, an id, what it is and its values:
{facts}

Now is {today} ({dow}) {time}, {zone_text}. The person says to the assistant:
"{request}"

What the program checks inside the app: {inside}

Carrying the request out needs something to happen outside what the app holds. The experiment wrote down what must happen there:
{outside}

The experiment has no real outside services. Every run of the assistant starts from the person's data above (the initial state), and the outside part is handled in one of these ways (its "kind"):
- "nothing_outside": the text says that nothing has to happen outside the app.
- "later": the text only says what the app will do outside later, when something happens (whenever a new photo comes in, each new playlist); nothing has to happen outside while the request is carried out now, so the program checks the request inside the app.
- "initial_state": the outside part is a result the app itself computed earlier and keeps, such as a recommendation list, a statistic, the people found in photos or the text read from a photo, and the table gives that result, so the initial state already holds it. Use it only when the table gives the values the request's result depends on.
- "ml_service": (a photo library app only) the outside part is the app's own machine-learning service finding faces, recognizing them or matching them into people, or turning a search text into a search vector for a smart search. The experiment runs the real service.
- "standin": the outside part is one or more calls to a service outside the app. A stand-in program takes the service's place: it records every call it receives and answers each with a value fixed in advance.
- "left_out": a rule of the experiment leaves the request out of the experiment:
    "device_only": the request must reach files or records that are only on the person's own computer, phone, camera or drive, not on the app's server;
    "outside_program": what the request wants happens inside a program outside the app that the app does not talk to (a feed reader that subscribes to the app's feed, a calendar app that imports a file the person downloads), so no program can check it.
- "needs_rule": none of these fits: the outside part can be neither stood in for nor checked, and no rule above leaves it out (for example the app's own processing of files on its server). Say why.

The services the stand-in can take the place of, each operation with the fields a call carries and what it gives back:
{catalog}
Write a track as "Artist – Title" (an en dash between spaces), an album as "Artist – Album", a date as YYYY-MM-DD, and a list in the order the text gives.

For "standin", list the calls that must happen while the request is carried out. List them also for "initial_state" when the text names an outside service the app could ask for the same result; the stand-in then gives back the same values. Each call:
- "service" and "op": from the list above.
- "receives": the fields the call must carry for the request to be done, each with the value the text and the table fix. Leave out a field they do not settle: a program checks every field you give. Do not give a value that only another call's answer holds (an id or a link the stand-in makes up): an app may hold the same thing under its own id, so name what the text names (an artist, a title, an album).
- "returns": what the service gives back to this call, in the shape the list gives. Take every value from the request, the text and the table. Where the service would give back something they do not give (an id, a link, the items of a list they only count), make it up by a plain fixed rule (for example "Track 1 of Fado Nights" for the items of a list) and say what you made up in "made_up". It must agree with what the program checks inside the app.
- "times": how many times the service must receive this call, when the text says (for example exactly once); else null.
"must_not": calls the text says must not happen (a playlist it says not to fetch), in the same form without returns; usually empty.

{answer_format}"""

ANSWER = """Answer with JSON only:
{"kind": "<one of the kinds>", "rule": "<device_only or outside_program for left_out, else null>", "reason": "<one or two sentences>", "calls": [{"service": "...", "op": "...", "receives": {...}, "returns": {...}, "made_up": "<what returns makes up, or empty>", "times": null}], "must_not": []}"""

CHECK = """Another reader handled the outside part like this:
{classification}

Decide for yourself how you would handle it, then check the other reader's answer strictly against the kinds above, the request, the text and the table:
1. Kind and rule: is it the right kind (and rule)?
2. Calls: is each call's service and operation right; does "receives" carry every field the request needs, with the value the text and the table fix, and no field they leave open; is a call missing, or listed that the request does not need?
3. Returns: do the values come from the request, the text and the table, and agree with what the program checks inside the app; is anything made up that the table gives?
Flag a problem only if you would bet on it after re-reading the table; a matter of taste is fine.

Answer with JSON only: {{"agrees": <true or false>, "kind": "<the kind you would choose>", "problems": [{{"criterion": <1, 2 or 3>, "why": "<one sentence>"}}]}}"""

AGAIN = """

Your answer was:
{answer}

It has these problems:
{problems}

Answer again with JSON only, in the same format."""

REDO = """

You wrote this before:
{answer}

A separate check found these problems with it:
{problems}
Write it again, in the same format."""


SHOWN_BODY = """An experiment gives people's requests to an AI assistant that works inside the app {name} ({about}). One request only looks something up in a service outside the app and shows the result to the person, so a program grades only the assistant's final answer. The person says:
"{request}"

What the experiment wrote down about the lookup:
{outside}

The service outside the app gives back these values in the experiment (the stand-in's fixed answers; an id, a link or a name made up by a plain rule is marked in "made_up"):
{calls}

Decide which values of that result the answer must show for the request to be done: the things the person asks to see (the tracks, albums, places, numbers or names the request is about), not the ids, links and cover addresses a person would not read out, and not what the request itself already says. Write each as a short text exactly as the result has it (a track as "Artist – Title", an album as "Artist – Album", a place as its name), so that an answer that gives that result contains the text's words. A value of a number or a coordinate is the number as written in the result. Every text must be in the result, no text may be part of another, and a request that wants a list needs every item of the list."""

SHOWN_ANSWER = """Answer with JSON only: {"shown": ["<text>", ...], "reason": "<one sentence>"}"""

SHOWN_CHECK = """Another reader decided that the answer must show these values of the result:
{shown}

Decide for yourself, then check the other reader's list strictly against the request, the lookup and the result:
1. Is each text a value of the result as it is written there, and does no text lie inside another?
2. Does the list hold every value the request asks to see, and nothing the request does not ask for (ids, links, cover addresses, what the request itself says)?
Flag a problem only if you would bet on it after re-reading the request; a matter of taste is fine.

Answer with JSON only: {{"agrees": <true or false>, "problems": [{{"criterion": <1 or 2>, "why": "<one sentence>"}}]}}"""


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def request_key(r: dict[str, Any]) -> str:
    """The key requests/left_out.jsonl gives a decision: ../../shared/requests/scripts/readings.py sha() of the row
    (its import needs the shared request steps set up for one app, so its three lines are here)."""
    graded = {"answer": r["answer"]} if r["cell"]["action"] == "ask" else {"checks": r["checks"]}
    seen = {"request": r["request"], "today": r["today"], "time": r["scene"]["time"], **graded}
    return hashlib.sha256(json.dumps(seen, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


class App:
    def __init__(self, app: str):
        self.app = app
        self.out = env.app_out(app)
        self.dir = self.out / "standin"
        table = json.loads((self.out / "facts" / "table.json").read_text(encoding="utf-8"))
        self.facts = (self.out / "facts" / "table.txt").read_text(encoding="utf-8").rstrip()
        day = dt.date.fromisoformat(table["today"])
        self.when = {"today": table["today"], "dow": day.strftime("%a"), "time": table["time"],
                     "zone_text": {"America/Los_Angeles": "US Pacific time"}.get(table["zone"], table["zone"])}
        meta = json.loads(APPS_JSON.read_text(encoding="utf-8"))[app]
        self.name, self.about = meta["name"], meta["about"]
        self.requests = [r for r in read_jsonl(self.out / "requests" / "request_set.jsonl")
                         if not r.get("excluded") and str(r.get("outside") or "").strip()]

    def body(self, r: dict[str, Any], answer_format: str) -> str:
        return BODY.format(name=self.name, about=self.about, facts=self.facts, request=r["request"],
                           inside=inside_text(r), outside=r["outside"], catalog=OX.catalog_text(),
                           answer_format=answer_format, **self.when)


def inside_text(r: dict[str, Any]) -> str:
    action = r["cell"]["action"]
    if action == "external":
        return "nothing: the request is done only outside the app."
    text = values.expected_text(r)
    if action == "ask" and r["answer"].get("options"):
        text += f" The options are: {', '.join(map(str, r['answer']['options']))}."
    return text


def problems(ans: Any, r: dict[str, Any]) -> list[str]:
    if not isinstance(ans, dict):
        return ["the answer is not one JSON object"]
    out = []
    kind = ans.get("kind")
    if kind not in KINDS:
        return [f"kind must be one of {', '.join(KINDS)}"]
    if kind == "left_out" and ans.get("rule") not in RULES:
        out.append("a left_out kind needs rule device_only or outside_program")
    if kind == "ml_service" and "photo" not in env.categories.NAME.get(r.get("app") or "", "photos"):
        out.append("ml_service is for a photo library app only")
    calls = ans.get("calls") or []
    if not isinstance(calls, list):
        return out + ["calls must be a list"]
    if kind == "standin" and not calls:
        out.append("a standin kind lists the calls the stand-in must receive")
    for i, c in enumerate(calls + [dict(x, returns=None) for x in (ans.get("must_not") or [])], 1):
        if not isinstance(c, dict):
            out.append(f"call {i} is not an object")
            continue
        svc, op = c.get("service"), c.get("op")
        spec = OX.CATALOG.get(svc, {}).get(op)
        if spec is None:
            out.append(f"call {i}: {svc}.{op} is not an operation of the list")
            continue
        rec = c.get("receives")
        if not isinstance(rec, dict):
            out.append(f"call {i}: receives must be an object of fields")
        else:
            extra = sorted(set(rec) - set(spec["fields"]))
            if extra:
                out.append(f"call {i}: {svc}.{op} carries only {spec['fields']}, not {extra}")
        if i <= len(calls) and not isinstance(c.get("returns"), dict):
            out.append(f"call {i}: returns must be an object in the shape the list gives for {svc}.{op}")
        if c.get("times") is not None and not (isinstance(c["times"], int) and c["times"] > 0):
            out.append(f"call {i}: times must be a positive whole number or null")
    if not isinstance(ans.get("must_not") or [], list):
        out.append("must_not must be a list")
    return out


def ask(prompt: str, system: str, effort: str, check_fn) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    metas, text, base = [], "", prompt
    for _ in range(3):
        text, meta = llm.claude(prompt, system, effort=effort)
        metas.append(meta)
        try:
            ans = llm.parse_json(text)
        except ValueError:
            ans, wrong = None, ["the answer is not JSON"]
        else:
            wrong = check_fn(ans)
        if not wrong:
            return ans, text, metas
        prompt = base + AGAIN.format(answer=text, problems="\n".join(f"- {w}" for w in wrong))
    raise RuntimeError(f"no valid answer after 3 calls; the last: {text[:300]}")


def latest(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for x in rows:
        out[x["cid"]] = x
    return out


def classify(a: App, workers: int, redo: bool = False) -> None:
    a.dir.mkdir(parents=True, exist_ok=True)
    path, lock = a.dir / "classify.jsonl", threading.Lock()
    have = latest(read_jsonl(path))
    checks = latest(read_jsonl(a.dir / "check.jsonl"))
    todo = []
    for r in a.requests:
        prompt = a.body({**r, "app": a.app}, ANSWER)
        h = have.get(r["cid"])
        if not redo:
            if h is None or h["base_sha256"] != sha(prompt):
                todo.append((r, prompt, ""))
        elif h is not None and h["base_sha256"] == sha(prompt) and h.get("round", 1) == 1:
            c = checks.get(r["cid"])
            if c is not None and c["classification_sha256"] == h["classification_sha256"] and not c["agrees"]:
                todo.append((r, prompt, REDO.format(answer=h["text"], problems="\n".join(
                    f"- ({p.get('criterion')}) {p.get('why')}" for p in c["problems"]) or "- it chose another kind")))

    def work(item: tuple[dict[str, Any], str, str]) -> None:
        r, prompt, extra = item
        ans, text, metas = ask(prompt + extra, CLASSIFY_SYSTEM, CLASSIFY_EFFORT, lambda x: problems(x, {**r, "app": a.app}))
        row = {"cid": r["cid"], "round": 2 if extra else 1, "base_sha256": sha(prompt),
               "request_sha256": sha(json.dumps({k: r.get(k) for k in ("request", "outside", "answer", "checks")},
                                                sort_keys=True, ensure_ascii=False)),
               "classification": ans, "classification_sha256": sha(json.dumps(ans, sort_keys=True, ensure_ascii=False)),
               "text": text, "model": llm.MODEL, "effort": CLASSIFY_EFFORT, "calls": metas}
        with lock:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(f"{r['cid']}: {ans['kind']} ({len(ans.get('calls') or [])} calls){' [redo]' if extra else ''}", flush=True)

    print(f"{a.app}: {len(a.requests)} requests with an outside text, {len(todo)} to {'redo' if redo else 'classify'}",
          flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for f in [pool.submit(work, t) for t in todo]:
            try:
                f.result()
            except Exception as e:  # noqa: BLE001 - one request's failure is reported; the others go on
                print(f"a call failed: {type(e).__name__}: {e}", flush=True)


def check(a: App, workers: int) -> None:
    path, lock = a.dir / "check.jsonl", threading.Lock()
    have = latest(read_jsonl(a.dir / "classify.jsonl"))
    done = latest(read_jsonl(path))
    todo = [(r, have[r["cid"]]) for r in a.requests if r["cid"] in have
            and (r["cid"] not in done or done[r["cid"]]["classification_sha256"] != have[r["cid"]]["classification_sha256"])]

    def valid(x: Any) -> list[str]:
        if not isinstance(x, dict) or not isinstance(x.get("agrees"), bool) or x.get("kind") not in KINDS:
            return ['answer {"agrees": true or false, "kind": "<one of the kinds>", "problems": [...]}']
        return []

    def work(item: tuple[dict[str, Any], dict[str, Any]]) -> None:
        r, c = item
        prompt = a.body({**r, "app": a.app}, CHECK.format(classification=json.dumps(c["classification"], indent=1,
                                                                                  ensure_ascii=False)))
        ans, text, metas = ask(prompt, CHECK_SYSTEM, CHECK_EFFORT, valid)
        agrees = bool(ans["agrees"]) and ans["kind"] == c["classification"]["kind"]
        row = {"cid": r["cid"], "classification_sha256": c["classification_sha256"], "agrees": agrees,
               "kind": ans["kind"], "problems": ans.get("problems") or [], "text": text, "model": llm.MODEL,
               "effort": CHECK_EFFORT, "calls": metas}
        with lock:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(f"{r['cid']}: {'agrees' if agrees else 'DISPUTES'} ({ans['kind']})", flush=True)

    print(f"{a.app}: {len(todo)} classifications to check", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for f in [pool.submit(work, t) for t in todo]:
            try:
                f.result()
            except Exception as e:  # noqa: BLE001
                print(f"a call failed: {type(e).__name__}: {e}", flush=True)


def lookups(a: App) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The settled requests that only show a lookup in some condition (kept()), with their classification."""
    got, _ = settled(a)
    return [(r, got[r["cid"]]) for r in a.requests if r["cid"] in got
            and any(shown_lookup(r, got[r["cid"]], kept(a.app, cond)) for cond in CONDS)]


def shown_prompt(a: App, r: dict[str, Any], c: dict[str, Any]) -> str:
    calls = [{"service": x["service"], "op": x["op"], "returns": x["returns"], "made_up": x.get("made_up", "")}
             for x in c.get("calls") or []]
    return SHOWN_BODY.format(name=a.name, about=a.about, request=r["request"], outside=r["outside"],
                             calls=json.dumps(calls, indent=1, ensure_ascii=False)) + "\n\n" + SHOWN_ANSWER


def shown(a: App, workers: int, redo: bool = False) -> None:
    """One call per lookup request: what the answer must show (SHOWN_BODY). redo writes a list again once, with the
    problems the check found."""
    path, lock = a.dir / "shown.jsonl", threading.Lock()
    have, checks = latest(read_jsonl(path)), latest(read_jsonl(a.dir / "shown_check.jsonl"))
    todo = []
    for r, c in lookups(a):
        prompt = shown_prompt(a, r, c)
        h = have.get(r["cid"])
        if not redo:
            if h is None or h["base_sha256"] != sha(prompt):
                todo.append((r, c, prompt, ""))
        elif h is not None and h["base_sha256"] == sha(prompt) and h.get("round", 1) == 1:
            k = checks.get(r["cid"])
            if k is not None and k["shown_sha256"] == h["shown_sha256"] and not k["agrees"]:
                todo.append((r, c, prompt, REDO.format(answer=h["text"], problems="\n".join(
                    f"- ({q.get('criterion')}) {q.get('why')}" for q in k["problems"]))))

    def valid(x: Any, c: dict[str, Any]) -> list[str]:
        return ['answer {"shown": [...], "reason": "..."}'] if not isinstance(x, dict) else shown_problems(x.get("shown"), c)

    def work(item: tuple[dict[str, Any], dict[str, Any], str, str]) -> None:
        r, c, prompt, extra = item
        ans, text, metas = ask(prompt + extra, SHOWN_SYSTEM, CLASSIFY_EFFORT, lambda x: valid(x, c))
        row = {"cid": r["cid"], "round": 2 if extra else 1, "base_sha256": sha(prompt), "shown": ans["shown"],
               "shown_sha256": sha(json.dumps(ans["shown"], ensure_ascii=False)), "reason": ans.get("reason", ""),
               "text": text, "model": llm.MODEL, "effort": CLASSIFY_EFFORT, "calls": metas}
        with lock:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(f"{r['cid']}: shows {len(ans['shown'])} values{' [redo]' if extra else ''}", flush=True)

    print(f"{a.app}: {len(todo)} lookup requests to {'redo' if redo else 'write'}", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for f in [pool.submit(work, t) for t in todo]:
            try:
                f.result()
            except Exception as e:  # noqa: BLE001
                print(f"a call failed: {type(e).__name__}: {e}", flush=True)


def shown_check(a: App, workers: int) -> None:
    path, lock = a.dir / "shown_check.jsonl", threading.Lock()
    have, done = latest(read_jsonl(a.dir / "shown.jsonl")), latest(read_jsonl(path))
    todo = [(r, c, have[r["cid"]]) for r, c in lookups(a) if r["cid"] in have
            and (r["cid"] not in done or done[r["cid"]]["shown_sha256"] != have[r["cid"]]["shown_sha256"])]

    def valid(x: Any) -> list[str]:
        return [] if isinstance(x, dict) and isinstance(x.get("agrees"), bool) else \
            ['answer {"agrees": true or false, "problems": [...]}']

    def work(item: tuple[dict[str, Any], dict[str, Any], dict[str, Any]]) -> None:
        r, c, h = item
        prompt = shown_prompt(a, r, c).rsplit("\n\n", 1)[0] + "\n\n" + SHOWN_CHECK.format(
            shown=json.dumps(h["shown"], ensure_ascii=False))
        ans, text, metas = ask(prompt, SHOWN_CHECK_SYSTEM, CHECK_EFFORT, valid)
        row = {"cid": r["cid"], "shown_sha256": h["shown_sha256"], "agrees": ans["agrees"],
               "problems": ans.get("problems") or [], "text": text, "model": llm.MODEL, "effort": CHECK_EFFORT,
               "calls": metas}
        with lock:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(f"{r['cid']}: {'agrees' if ans['agrees'] else 'DISPUTES'}", flush=True)

    print(f"{a.app}: {len(todo)} lists of shown values to check", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for f in [pool.submit(work, t) for t in todo]:
            try:
                f.result()
            except Exception as e:  # noqa: BLE001
                print(f"a call failed: {type(e).__name__}: {e}", flush=True)


def shown_settled(a: App) -> tuple[dict[str, list[str]], list[str]]:
    """Each lookup request's list of shown values the check agrees with (or a hand decision names: standin/
    shown_decisions.jsonl, rows {"cid", "shown"}), and what is still open."""
    have, checks = latest(read_jsonl(a.dir / "shown.jsonl")), latest(read_jsonl(a.dir / "shown_check.jsonl"))
    decisions = latest(read_jsonl(a.dir / "shown_decisions.jsonl"))
    out, open_ = {}, []
    for r, c in lookups(a):
        cid, h, k = r["cid"], have.get(r["cid"]), checks.get(r["cid"])
        d = decisions.get(cid)
        if d is not None and d.get("shown") is not None and not shown_problems(d["shown"], c):
            out[cid] = d["shown"]
        elif h is None or h["base_sha256"] != sha(shown_prompt(a, r, c)):
            open_.append(f"{cid}: what the answer must show is not written")
        elif k is None or k["shown_sha256"] != h["shown_sha256"]:
            open_.append(f"{cid}: what the answer must show is not checked")
        elif not k["agrees"]:
            open_.append(f"{cid}: what the answer must show is disputed: "
                         + "; ".join(q.get("why", "") for q in k["problems"])[:400])
        else:
            out[cid] = h["shown"]
    return out, open_


def settled(a: App) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Each request's classification the check agrees with or a hand decision names; and what is still open."""
    have = latest(read_jsonl(a.dir / "classify.jsonl"))
    checks = latest(read_jsonl(a.dir / "check.jsonl"))
    decisions = latest(read_jsonl(a.dir / "decisions.jsonl"))
    out, open_ = {}, []
    for r in a.requests:
        h = have.get(r["cid"])
        if h is None:
            open_.append(f"{r['cid']}: not classified")
            continue
        d = decisions.get(r["cid"])
        if d is not None and d.get("base") == h["classification_sha256"]:
            out[r["cid"]] = {**d["use"], "_decided": d.get("reason", "")}
            continue
        c = checks.get(r["cid"])
        if c is None or c["classification_sha256"] != h["classification_sha256"]:
            open_.append(f"{r['cid']}: not checked")
        elif not c["agrees"]:
            open_.append(f"{r['cid']}: disputed ({h['classification']['kind']} / {c['kind']}): "
                         + "; ".join(p.get("why", "") for p in c["problems"])[:400])
        else:
            out[r["cid"]] = h["classification"]
    return out, open_


def kept(app: str, cond: str) -> frozenset[tuple[str, str]]:
    """The (service, op) reads of the person's own data that the condition's app keeps as its own state (KEPT)."""
    if not KEPT.exists():
        return frozenset()
    by = (json.loads(KEPT.read_text(encoding="utf-8")).get(app) or {}).get(cond) or {}
    return frozenset((service, op) for service, x in by.items() for op in x["ops"])


def is_receipt(call: dict[str, Any], keeps: frozenset[tuple[str, str]] = frozenset()) -> bool:
    """A call the grader requires even when the request's in-app result is checked: it makes the service do or keep
    something, or it reads the person's own data that only that service keeps (CATALOG's effect, personal), unless
    the condition's app keeps that data as its own state (`keeps`, kept()): then the app answers it without the call."""
    spec = OX.CATALOG[call["service"]][call["op"]]
    if spec["effect"]:
        return True
    return bool(spec["personal"]) and (call["service"], call["op"]) not in keeps


def fields_of(call: dict[str, Any]) -> dict[str, Any]:
    """A call's fixed fields as the grader and the stand-in match them: a list of a field whose order does not matter
    (CATALOG's unordered) as {"$set": [...]} (receipts.py)."""
    spec = OX.CATALOG[call["service"]][call["op"]]
    return {k: ({RC.SET: v} if k in spec["unordered"] and isinstance(v, list) else v)
            for k, v in (call.get("receives") or {}).items()}


def shown_lookup(r: dict[str, Any], c: dict[str, Any], keeps: frozenset[tuple[str, str]] = frozenset()) -> bool:
    """A request done only outside the app whose calls all only read what any service may give (none makes it do or
    keep something, none reads the person's own data that only that service keeps, or the condition's app keeps it:
    `keeps`): it only shows a lookup."""
    calls = c.get("calls") or []
    return (r["cell"]["action"] == "external" and c["kind"] == "standin" and bool(calls)
            and not any(is_receipt(x, keeps) for x in calls))


def shown_problems(shown: Any, c: dict[str, Any]) -> list[str]:
    """What is wrong with a list of what an answer must show: texts, each in the lookup's result, none in another."""
    if not isinstance(shown, list) or not shown or not all(isinstance(x, str) and values.option_key(x) for x in shown):
        return ["shown must be a list of texts"]
    keys = [values.option_key(x) for x in shown]
    result = values.words(json.dumps([x.get("returns") for x in c.get("calls") or []], ensure_ascii=False))
    out = [f"{x!r} is not in the result" for x, k in zip(shown, keys) if not values._inside(k, result)]
    out += [f"{x!r} is part of {y!r}; no text may lie inside another" for x, kx in zip(shown, keys)
            for y, ky in zip(shown, keys) if kx != ky and values._inside(kx, ky)]
    if len(set(keys)) != len(keys):
        out.append("a text is given twice")
    return out


def shown_row(r: dict[str, Any], c: dict[str, Any], shown: list[str]) -> dict[str, Any]:
    absent = [{"service": x["service"], "op": x["op"], **fields_of(x)} for x in c.get("must_not") or []]
    return {"cid": r["cid"], "kind": LOOKUP_SHOWN, "reason": SHOWN_REASON,
            "answer": {"type": "options", "options": list(shown), "value": list(shown)},
            **({"absent": absent} if absent else {})}


def expected_row(r: dict[str, Any], c: dict[str, Any],
                 keeps: frozenset[tuple[str, str]] = frozenset()) -> dict[str, Any] | None:
    """The grader's row for a request in a condition whose app keeps the reads `keeps` as its own state (None: no
    row, so it stays pending until a decision). A request that only shows a lookup has its row from shown_row."""
    kind, external = c["kind"], r["cell"]["action"] == "external"
    if kind in ("left_out", "needs_rule"):
        return None
    if kind in NO_RECEIPTS:
        if external:  # nothing in the app to check, and no receipt: not gradable as it is
            return None
        return {"cid": r["cid"], "none": True, "kind": kind, "reason": NO_RECEIPTS[kind]}
    calls = c.get("calls") or []
    receipts = [{"service": x["service"], "op": x["op"], **fields_of(x), **({"times": x["times"]} if x.get("times") else {})}
                for x in calls if (external and not shown_lookup(r, c, keeps)) or is_receipt(x, keeps)]
    absent = [{"service": x["service"], "op": x["op"], **fields_of(x)} for x in c.get("must_not") or []]
    if not receipts:
        reason = KEPT_REASON if any(is_receipt(x) for x in calls) else \
            "its outside calls only read what the in-app result shows (README.md, the X story line)"
        return {"cid": r["cid"], "none": True, "kind": kind, "reason": reason,
                **({"absent": absent} if absent else {})}
    return {"cid": r["cid"], "kind": kind, "receipts": receipts, **({"absent": absent} if absent else {}),
            **({"shown_only": True} if external and not any(OX.CATALOG[x["service"]][x["op"]]["effect"] for x in calls)
               else {})}


def write(a: App, only: str | None = None) -> int:
    got, open_ = settled(a)
    shown_by, shown_open = shown_settled(a) if not open_ else ({}, [])
    open_ += shown_open
    if open_:
        print("\n".join(open_), file=sys.stderr)
        print(f"{a.app}: {len(open_)} requests are not settled; nothing written", file=sys.stderr)
        return 1
    by_cid = {r["cid"]: r for r in a.requests}
    values, rows, left, findings = {}, [], [], []
    for cid, c in sorted(got.items()):
        r = by_cid[cid]
        values[cid] = {"kind": c["kind"], "calls": [{"service": x["service"], "op": x["op"], "match": fields_of(x),
                                                     "returns": x["returns"], "made_up": x.get("made_up", "")}
                                                    for x in c.get("calls") or []]}
        row = shown_row(r, c, shown_by[cid]) if cid in shown_by and shown_lookup(r, c) else expected_row(r, c)
        if c["kind"] == "left_out":
            left.append({"cid": cid, "request_sha256": request_key(r), "rule": RULES[c["rule"]],
                         "reason": c["reason"] + " (README.md §사실의 표·요청·기대 결과; scripts/outside.py)"})
        elif row is None or row.get("shown_only"):
            findings.append({"cid": cid, "action": r["cell"]["action"], "kind": c["kind"], "reason": c["reason"],
                             "calls": [f"{x['service']}.{x['op']}" for x in c.get("calls") or []],
                             "why": "needs a rule" if c["kind"] == "needs_rule" else
                             "done only outside the app, and its calls only read" if row else
                             "done only outside the app, and nothing receives it"})
        if row is not None:
            rows.append(row)
    a.dir.mkdir(parents=True, exist_ok=True)
    # only: one condition's file, leaving the files the other conditions' pre-registration hashes as they are (a write
    # of all of them dropped the lines of requests excluded after their registration: wger U1-266-269, 2026-12-04)
    if only is None:
        (a.dir / "values.json").write_text(json.dumps({"app": a.app, "requests": values}, ensure_ascii=False,
                                                      indent=1) + "\n", encoding="utf-8")
    for cond in ([only] if only else CONDS):  # a condition's rows differ only where its app keeps a read's data (kept)
        keeps = kept(a.app, cond)
        own = []
        for cid, c in sorted(got.items()):
            r = by_cid[cid]
            row = shown_row(r, c, shown_by[cid]) if cid in shown_by and shown_lookup(r, c, keeps) else \
                expected_row(r, c, keeps)
            if row is not None:
                own.append(row)
        (a.out / cond).mkdir(parents=True, exist_ok=True)
        (a.out / cond / "outside_expected.jsonl").write_text(
            "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in own), encoding="utf-8")
    if only is None:
        (a.dir / "left_out.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in left))
        (a.dir / "findings.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in findings))
    kinds: dict[str, int] = {}
    for c in got.values():
        kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
    print(f"{a.app}: {len(got)} requests {kinds}; {sum('receipts' in x for x in rows)} with receipts, "
          f"{sum(bool(x.get('none')) for x in rows)} graded in the app only, "
          f"{sum(x.get('kind') == LOOKUP_SHOWN for x in rows)} graded on the shown answer alone, "
          f"{len(left)} left out by a rule, "
          f"{len(findings)} findings -> {a.dir}")
    return 0


def status(a: App) -> None:
    got, open_ = settled(a)
    print(f"{a.app}: {len(a.requests)} requests with an outside text, {len(got)} settled, {len(open_)} open")
    for x in open_:
        print("  " + x)
    shown_by, shown_open = shown_settled(a)
    print(f"{a.app}: {len(shown_by)} lookup requests with their shown values settled, {len(shown_open)} open")
    for x in shown_open:
        print("  " + x)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("app", choices=env.APPS)
    ap.add_argument("step", choices=("classify", "check", "redo", "shown", "shown-check", "shown-redo", "write", "status"))
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--cond", choices=CONDS, help="write: this condition's outside_expected.jsonl only")
    x = ap.parse_args()
    a = App(x.app)
    if x.step == "classify":
        classify(a, x.workers)
    elif x.step == "redo":
        classify(a, x.workers, redo=True)
    elif x.step == "check":
        check(a, x.workers)
    elif x.step == "shown":
        shown(a, x.workers)
    elif x.step == "shown-redo":
        shown(a, x.workers, redo=True)
    elif x.step == "shown-check":
        shown_check(a, x.workers)
    elif x.step == "write":
        return write(a, x.cond)
    else:
        status(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
