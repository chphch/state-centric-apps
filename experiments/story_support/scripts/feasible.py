"""Judging support by feasible agent action trajectories (../README.md §feasible 한 trajectory 로 판정).

    python3 feasible.py mark <app>      # per S and X story, a SQL trajectory over the latest version's state spec;
                                        # the items it reads or changes are the story's marks, and code beyond SQL
                                        # is a function of the story's own
    python3 feasible.py map <app>       # per measured release, which items of the latest version it holds
    python3 feasible.py recheck <app>   # every judgment that says supported, again as a concrete trajectory
    python3 feasible.py release <app>   # the per-release state judgments the count needs, then their recheck
    python3 feasible.py place <app>     # where the first experiment's half-way release and median order fall
    python3 feasible.py numbers <app>   # the numbers results.md and the paper's §2.2 give, from the trajectory
    python3 feasible.py admin <app>     # the API descriptions' tools that need the server's host, and their use
    python3 feasible.py cost <app>      # the API-equivalent cost of this file's calls so far
    python3 feasible.py state <app>     # as all, but without the recheck of the API judgments
    python3 feasible.py summary [old]   # the results.md table (old: beside the count before it, in brackets)
    python3 feasible.py steps           # the results.md table of each measured release
    python3 feasible.py table           # the results.md table of stories per state item
    python3 feasible.py bound [check]   # ../story_success/inputs/figure2_bound.json (check: compare with a fresh one)
    python3 feasible.py api <app>       # the API judgments rechecked without the operator's tools, and the rest after
    python3 feasible.py never <app> [--never-prompt 2026-11-30]   # stories with nowhere in the state to keep
                                        # what they need: X, or out (alone); the prompts' version (NEVER_PROMPTS)
    python3 feasible.py installed <app> [--extend-installed]   # the API judgments that rely on code left in the
                                        # app, written again without it: one pass per run (INSTALL_WORDS)
    python3 feasible.py inapp <app>     # Joplin's API judgments that run code inside the app (its remote debugging
                                        # port, Node.js in a plugin window), written again without those ways
    python3 feasible.py complete <app> [--first]   # API verdicts a check turned unsupported, written again with
                                        # the prompts' second version (api_support.complete_rule)
    python3 feasible.py all <app>       # mark, map, recheck, release, then trajectory.py and place

A story is supported at a point when an assistant can carry it out with the actions it has there: a trajectory of
those actions that reads every value and leaves every change the story wants (dataact REQUIREMENTS.md, the line that
replaces hypothesis 2, @user 2026-11-29). Every call is claude-opus-5-5 at effort high through stories.ask, which
keeps each answer in ../apps/<app>/api_set/cache/ and each call's meta in calls.jsonl; a call that did not write an
answer checks it (principle 5). Writes ../apps/<app>/api_set/feasible/. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import re

import api_support as aps
import matrix as mx
import stories as st

MARK_CHUNK = 8
MAP_CHUNK = 60
TRAJ_CHUNK = 10


def fdir(app: str):
    d = st.app_dir(app) / "feasible"
    d.mkdir(parents=True, exist_ok=True)
    return d


def story_rows(classes=("S", "X")) -> list[dict]:
    return [r for r in st.read_jsonl(st.STORIES) if r.get("class") in classes]


def story_text(r: dict, feats: dict) -> str:
    f = feats[r["fid"]]
    return f"Story {r['sid']}: {r['story']}\n(From the feature \"{f['title']}\": {f['user_can_now']})"


def has_all(key: str, ids: list[str]):
    def check(ans) -> list[str]:
        got = {x.get("sid", x.get("id")) for x in (ans or {}).get(key, [])}
        return [f"{i} is missing" for i in ids if i not in got]
    return check


# ---------------------------------------------------------------- marks: a SQL trajectory per story

MARK_SYSTEM = """You work out how an assistant carries out each user story of an app on the app's state, and which parts of the state that takes. The app is {name}, {about}. Below is its state spec at its latest version: its tables and columns, what changes them, their rules, what the user can see and change (Access), and its App code, the functions the app runs besides its state. After it, the state's items by id.

# The setting

The assistant does what its user wants by sending SQL statements through apis.sql.execute(statement). It is signed in as the user: it sees only the rows and columns that the Access lines let the user see, and changes only what they let the user change. It can send as many statements as it needs, read what each returns, and compute over the returned values in code between statements. What the app does by itself from the values it stores (sending a reminder at the time stored for it, playing the song chosen) needs no statement: the statements only read or change the values it follows.

# What to do

For each story:
1. sql: the statements, in order, that do all of what the story wants: every value it must read and every change it must leave. Use only the tables and columns of the spec, within the Access lines. Read only what the story needs: select the columns whose values the story shows or works with, never every column of a table because the story looks at its rows. Write a value that comes from the user or from an earlier statement's result as a placeholder such as :exercise_id.
2. needs: the ids of the items the statements read or change, including the columns they filter, join or order on, and the columns that must hold the story's information for its change to mean what the story wants. Use only ids from the list. Leave out columns the statements do not touch.
3. code: if the story also needs what these statements and the app's own behaviour from its stored values cannot give (an App code function the agent's statements must make run, another service, a file or picture the app must make, a device sensor, an AI's output, or logic beyond simple computation over the returned values), say what in one sentence; else empty.
4. missing: if the state has no place for something the story needs, so that it cannot be done even with code, say what; else empty.

Answer with JSON only: {{"stories": [{{"sid": "<sid>", "sql": ["<statement>"], "needs": ["<id>"], "code": "<or empty>", "missing": "<or empty>"}}]}}, with every story given."""

MARK_CHECK_SYSTEM = """You check another reader's work: for each user story of an app, the SQL statements an assistant would send to carry it out on the app's state, the state items those statements take, and what else the story needs. The app is {name}, {about}. Below is its state spec at its latest version, then the state's items by id.

The assistant is signed in as the user and sends SQL statements through apis.sql.execute(statement); it sees and changes only what the Access lines let the user see and change, and can compute over returned values between statements. What the app does by itself from the values it stores needs no statement.

For each story check:
1. The statements do all of what the story wants, read nothing the story does not need (no column selected only because it is in a table the story looks at), use only tables and columns of the spec, and stay within the Access lines.
2. needs lists every item the statements read or change (including columns they filter, join or order on) and nothing else: give the listed items not needed (not_needed) and the needed items not listed (unmarked).
3. code is right: empty only when the statements and the app's own behaviour from its stored values give all of the story.
4. missing is right.

Use only ids from the list. Answer with JSON only: {{"checks": [{{"sid": "<sid>", "pass": true | false, "not_needed": ["<id>"], "unmarked": ["<id>"], "reason": "<one or two sentences; empty if it passes>"}}]}}, with every story given."""


def mark(app: str) -> None:
    path = fdir(app) / "marks.json"
    if path.exists():
        print(f"{app}: feasible/marks.json exists; skipped")
        return
    st.set_app(app)
    cols = json.loads((st.OUT / "columns.json").read_text())
    known = {i["id"]: i for i in cols["items"]}
    schema, commit, tag, source = mx.latest_schema(app)
    spec = st.APPS[app]
    context = "\n\n# The state spec\n\n" + schema + "\n\n# State items\n\n" + mx.catalog(cols)
    msys = MARK_SYSTEM.format(name=spec["name"], about=spec["about"]) + context
    csys = MARK_CHECK_SYSTEM.format(name=spec["name"], about=spec["about"]) + context
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = story_rows()

    def valid(sids):
        def check(ans) -> list[str]:
            got = {x.get("sid"): x for x in (ans or {}).get("stories", [])}
            out = [f"story {s} is missing" for s in sids if s not in got]
            for s, x in got.items():
                bad = sorted({i for i in x.get("needs", []) if i not in known})
                if bad:
                    out.append(f"story {s} uses ids not in the list: {', '.join(bad[:8])}")
            return out
        return check

    def flags(a: dict) -> list[str]:
        """What code can see is wrong with one answer: an item of a table no statement uses, or no statement at all
        for a story that needs neither code nor anything missing."""
        sql = " ".join(a.get("sql", [])).lower()
        out = []
        if not sql.strip() and not a.get("code") and not a.get("missing"):
            out.append("no statement, though no code and nothing missing is given")
        for i in a.get("needs", []):
            item = known.get(i)
            if item and item["kind"] != "setting" and item["table"].lower() not in sql:
                out.append(f"needs {i}, but no statement uses table {item['table']}")
        return out

    def do_mark(group: list[dict], notes: dict | None = None, step: str = "fmark") -> dict:
        sids = [r["sid"] for r in group]
        body = "Stories:\n\n" + "\n\n".join(story_text(r, feats) for r in group)
        if notes:
            body += ("\n\nA checker found problems with earlier answers for these stories. Answer them again, fixing "
                     "them:\n\n" + "\n\n".join(notes[s] for s in sids))
        ans = st.ask_json(step, ",".join(sids), msys, body, valid(sids), lenient=True)
        got = {x.get("sid"): x for x in ans.get("stories", []) if x.get("sid") in sids}
        return {s: {"sql": [str(q) for q in got.get(s, {}).get("sql", [])],
                    "needs": sorted({i for i in got.get(s, {}).get("needs", []) if i in known}),
                    "code": str(got.get(s, {}).get("code", "") or ""),
                    "missing": str(got.get(s, {}).get("missing", "") or "") if s in got else "no answer"}
                for s in sids}

    def do_check(group: list[dict], ans: dict, step: str = "fmark-check") -> dict:
        sids = [r["sid"] for r in group]
        body = "\n\n".join(f"{story_text(r, feats)}\nAnswer: {json.dumps(ans[r['sid']], ensure_ascii=False)}"
                           for r in group)
        got = st.ask_json(step, ",".join(sids), csys, body, has_all("checks", sids), lenient=True)
        by = {x.get("sid"): x for x in got.get("checks", [])}
        return {s: {"pass": bool(by.get(s, {}).get("pass")),
                    "not_needed": [i for i in by.get(s, {}).get("not_needed", []) if i in known],
                    "unmarked": [i for i in by.get(s, {}).get("unmarked", []) if i in known],
                    "reason": by.get(s, {}).get("reason", "the checker gave no verdict" if s not in by else "")}
                for s in sids}

    groups = st.chunks(rows, MARK_CHUNK)
    ans = {k: v for part in st.parallel(do_mark, groups) for k, v in part.items()}
    chk = {k: v for part in st.parallel(lambda g: do_check(g, ans), groups) for k, v in part.items()}
    fl = {s: flags(a) for s, a in ans.items()}
    bad = lambda s: not chk[s]["pass"] or chk[s]["not_needed"] or chk[s]["unmarked"] or fl[s]
    failed = [r for r in rows if bad(r["sid"])]
    first, first_chk, first_fl = dict(ans), dict(chk), dict(fl)
    if failed:
        notes = {r["sid"]: (f"Story {r['sid']}: earlier answer {json.dumps(ans[r['sid']], ensure_ascii=False)}\n"
                            f"Checker: {chk[r['sid']]['reason']} Not needed: "
                            f"{', '.join(chk[r['sid']]['not_needed']) or 'none'}; needed but not listed: "
                            f"{', '.join(chk[r['sid']]['unmarked']) or 'none'}."
                            + (f" Also: {'; '.join(fl[r['sid']])}." if fl[r["sid"]] else "")) for r in failed}
        regroup = st.chunks(failed, MARK_CHUNK)
        ans.update({k: v for part in st.parallel(lambda g: do_mark(g, notes, "fremark"), regroup) for k, v in part.items()})
        chk.update({k: v for part in st.parallel(lambda g: do_check(g, ans, "fremark-check"), regroup)
                    for k, v in part.items()})
        fl.update({r["sid"]: flags(ans[r["sid"]]) for r in failed})
    result = {"app": app, "version": tag, "commit": commit, "source": source, "stories": [r["sid"] for r in rows],
              "classes": {r["sid"]: r["class"] for r in rows},
              "marks": {s: a["needs"] for s, a in ans.items()},
              "code": {s: a["code"] for s, a in ans.items() if a["code"]},
              "missing": {s: a["missing"] for s, a in ans.items() if a["missing"]},
              "sql": {s: a["sql"] for s, a in ans.items()},
              "open_checks": {s: {**chk[s], "flags": fl[s]} for s in ans if bad(s)},
              "remarked": [r["sid"] for r in failed],
              "first": {s: {k: first[s][k] for k in ("needs", "code", "missing")} for s in first},
              "first_checks": {s: {**first_chk[s], "flags": first_fl[s]} for s in first
                               if not first_chk[s]["pass"] or first_chk[s]["not_needed"] or first_chk[s]["unmarked"]
                               or first_fl[s]}}
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(f"{app}: {len(rows)} stories marked from trajectories; {len(result['code'])} need code, "
          f"{len(result['missing'])} have something missing; {len(failed)} answered again, "
          f"{len(result['open_checks'])} still flagged -> {path}")


# ---------------------------------------------------------------- never: what a story with nowhere to keep it needs

NEVER_SYSTEM_1130 = """You sort out why some user stories of an app cannot be carried out on the app's state at its latest version. The app is {name}, {about}. Below is its state spec at its latest version, written from the app's code: its tables, what changes them, their rules, its Access lines, its App code and its Out of scope section, which names what the port left outside the state. For each story an earlier reader wrote the SQL an assistant would send and found that something the story needs has no place in this state.

For each story, decide which of three it is:
- out_of_scope: the app has what the story needs, but the port left it outside the state: a part the Out of scope section names or one like it (a machine-learning service, a media pipeline such as thumbnails, transcoding or stored files, reference data from outside the app such as a place gazetteer or a music catalogue, another service the app calls), or a permission the port gives only to the app's administrators.
- not_held: the app itself does not keep or make what the story needs: no part of the app, inside or outside the state, records or produces it.
- in_state: the earlier reader was wrong and the state does hold what the story needs: for example the app's own Triggers already make the change it thought the user cannot make, or a column it overlooked holds the value. Name the state's items that hold it, as table.column exactly as the spec gives them (none when the statements the reader wrote already read and write them).

Answer with JSON only: {{"stories": [{{"sid": "<sid>", "class": "out_of_scope" | "not_held" | "in_state", "part": "<the part the port left out, or the information the app does not hold, or what the reader missed>", "items": ["<table.column>"], "why": "<one sentence pointing at the spec>"}}]}}, with every story given; items only for in_state."""

NEVER_CHECK_SYSTEM_1130 = """You check another reader's sorting of user stories of an app that cannot be carried out on the app's state at its latest version. The app is {name}, {about}. Below is its state spec at its latest version, written from the app's code, with its Out of scope section.

A story is out_of_scope when the app has what it needs but the port left that outside the state (a part the Out of scope section names or one like it: a machine-learning service, a media pipeline, reference data from outside the app, another service the app calls, or a permission the port gives only to administrators). It is not_held when no part of the app, inside or outside the state, records or produces what the story needs. It is in_state when the state does hold what the story needs and the earlier reader missed it (for example the app's own Triggers already make the change); then the items named must be the state's items that hold it.

For each story, say whether the sorting is right. Answer with JSON only: {{"checks": [{{"sid": "<sid>", "pass": true | false, "reason": "<one sentence; empty if it passes>"}}]}}, with every story given."""

"""The sorting prompts every sort in feasible/never.json was made with (2026-11-30 to 2026-12-02). They name "a
permission the port gives only to the app's administrators" as a part left out, which made such stories X stories;
the user decided on 2026-12-03 that both sides judge an administrator-only change with the administrator's account
(dataact REQUIREMENTS.md, the line that replaces hypothesis 2), and need_audit.py applied that to these sorts (a story
needing a function of its own only for a permission became an S story, inputs/need_corrections.json)."""

NEVER_SYSTEM = """You sort out why some user stories of an app cannot be carried out on the app's state at its latest version. The app is {name}, {about}. Below is its state spec at its latest version, written from the app's code: its tables, what changes them, their rules, its Access lines, its App code and its Out of scope section, which names what the port left outside the state. For each story an earlier reader wrote the SQL an assistant would send and found that something the story needs has no place in this state.

For each story, decide which of three it is:
- out_of_scope: the app has what the story needs, but the port left it outside the state: a part the Out of scope section names or one like it (a machine-learning service, a media pipeline such as thumbnails, transcoding or stored files, reference data from outside the app such as a place gazetteer or a music catalogue, another service the app calls). A permission is never what the port left out: the story's user holds whatever account, role or permission the story's change needs, an administrator's included, so a story that only an administrator's account may carry out is judged with that account.
- not_held: the app itself does not keep or make what the story needs: no part of the app, inside or outside the state, records or produces it.
- in_state: the earlier reader was wrong and the state does hold what the story needs: for example the app's own Triggers already make the change it thought the user cannot make, or a column it overlooked holds the value. Name the state's items that hold it, as table.column exactly as the spec gives them (none when the statements the reader wrote already read and write them).

Answer with JSON only: {{"stories": [{{"sid": "<sid>", "class": "out_of_scope" | "not_held" | "in_state", "part": "<the part the port left out, or the information the app does not hold, or what the reader missed>", "items": ["<table.column>"], "why": "<one sentence pointing at the spec>"}}]}}, with every story given; items only for in_state."""

NEVER_CHECK_SYSTEM = """You check another reader's sorting of user stories of an app that cannot be carried out on the app's state at its latest version. The app is {name}, {about}. Below is its state spec at its latest version, written from the app's code, with its Out of scope section.

A story is out_of_scope when the app has what it needs but the port left that outside the state (a part the Out of scope section names or one like it: a machine-learning service, a media pipeline, reference data from outside the app, another service the app calls; a permission is not such a part, since the story's user holds whatever account the change needs, an administrator's included). It is not_held when no part of the app, inside or outside the state, records or produces what the story needs. It is in_state when the state does hold what the story needs and the earlier reader missed it (for example the app's own Triggers already make the change); then the items named must be the state's items that hold it.

For each story, say whether the sorting is right. Answer with JSON only: {{"checks": [{{"sid": "<sid>", "pass": true | false, "reason": "<one sentence; empty if it passes>"}}]}}, with every story given."""

"""The sorting prompts of the current design (2026-12-03): a permission is not a part the port left out."""
NEVER_PROMPTS = {"2026-11-30": (NEVER_SYSTEM_1130, NEVER_CHECK_SYSTEM_1130),
                 "2026-12-03": (NEVER_SYSTEM, NEVER_CHECK_SYSTEM)}

NEVER_API_TAIL = """Stories, each with what an earlier reader found the app's state does not hold:

{stories}

For each story, say whether an assistant can still do all of what the story wants with the tools above, including the part named. If it can, give the trajectory: the tool calls in order, each named exactly as the documents name it, with the arguments it passes and where each comes from, and what the assistant takes from what it returns. If no tool gives that part, say so.

Answer with JSON only: {{"stories": [{{"sid": "<story id>", "feasible": true | false, "steps": [{{"tool": "<tool name exactly as the documents give it>", "arguments": "<what it is passed and where each value comes from>", "takes": "<what the assistant takes from what it returns>"}}], "missing": "<what no tool gives, if feasible is false>"}}]}}"""


def never(app: str, prompt: str = "2026-12-03") -> None:
    """The stories of the trajectory whose marks found something with no place in the latest version's state
    (feasible/marks.json missing), sorted by a call and checked by another (@user 2026-11-30, dataact REQUIREMENTS.md,
    the line that replaces hypothesis 2): out_of_scope, a part the port left outside the state, makes the story an X
    story with a function of its own; not_held, information the app itself does not keep, has the latest measured
    release's API judged again for that part (its agent-callable tools, a trajectory written and checked), and the
    story leaves the set when the API cannot give it either. A sorting that stays disputed after a second answer
    leaves the story as it was. Adds to feasible/never.json the stories it has not sorted yet, with the sorting
    prompts NEVER_PROMPTS[prompt]; a sort made with other prompts than 2026-11-30's records which ("prompt")."""
    import trajectory as tr
    path = fdir(app) / "never.json"
    done = json.loads(path.read_text()) if path.exists() else {"app": app, "stories": {}}
    st.set_app(app)
    fm = json.loads((fdir(app) / "marks.json").read_text())
    tj = tr.setup(app)
    todo = [s for s in tj["stories"] if fm.get("missing", {}).get(s) and s not in done["stories"]]
    if not todo:
        print(f"{app}: no story with nothing to keep it in is left to sort")
        return
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = {r["sid"]: r for r in st.read_jsonl(st.STORIES)}
    schema, commit, tag, source = mx.latest_schema(app)
    spec = st.APPS[app]
    context = "\n\n# The state spec\n\n" + schema
    sort_sys, check_sys = NEVER_PROMPTS[prompt]
    jsys = sort_sys.format(name=spec["name"], about=spec["about"]) + context
    csys = check_sys.format(name=spec["name"], about=spec["about"]) + context
    found = lambda s: (f"{story_text(rows[s], feats)}\nStatements: {json.dumps(fm['sql'].get(s, []), ensure_ascii=False)}"
                       f"\nNo place for: {fm['missing'][s]}")

    def sort(group, notes=None, step="fnever"):
        body = "Stories:\n\n" + "\n\n".join(found(s) for s in group)
        if notes:
            body += "\n\nA checker disagreed with earlier answers for these stories; answer again:\n\n" + \
                    "\n\n".join(notes[s] for s in group)
        got = st.ask_json(step, ",".join(group), jsys, body, has_all("stories", group), lenient=True)
        by = {x.get("sid"): x for x in got.get("stories", [])}
        return {s: {"class": by.get(s, {}).get("class", ""), "part": by.get(s, {}).get("part", ""),
                    "items": [str(i) for i in by.get(s, {}).get("items") or []] if by.get(s, {}).get("class") == "in_state"
                    else [], "why": by.get(s, {}).get("why", "no answer" if s not in by else "")} for s in group}

    def check(group, ans, step="fnever-check"):
        body = "\n\n".join(f"{found(s)}\nSorting: {json.dumps(ans[s], ensure_ascii=False)}" for s in group)
        got = st.ask_json(step, ",".join(group), csys, body, has_all("checks", group), lenient=True)
        by = {x.get("sid"): x for x in got.get("checks", [])}
        return {s: {"pass": bool(by.get(s, {}).get("pass")), "reason": by.get(s, {}).get("reason", "")} for s in group}

    known = {i["id"] for i in json.loads((st.OUT / "columns.json").read_text())["items"]}
    unknown = lambda s: [i for i in ans[s].get("items", []) if i not in known]  # items the spec does not have
    groups = st.chunks(todo, TRAJ_CHUNK)
    ans = {k: v for part in st.parallel(sort, groups) for k, v in part.items()}
    chk = {k: v for part in st.parallel(lambda g: check(g, ans), groups) for k, v in part.items()}
    again = [s for s in todo if not chk[s]["pass"] or ans[s]["class"] not in ("out_of_scope", "not_held", "in_state")
             or unknown(s)]
    if again:
        notes = {s: f"Story {s}: earlier answer {json.dumps(ans[s], ensure_ascii=False)}; checker: {chk[s]['reason']}"
                 + (f"; these items are not in the spec: {', '.join(unknown(s))}" if unknown(s) else "") for s in again}
        regroup = st.chunks(again, TRAJ_CHUNK)
        ans.update({k: v for part in st.parallel(lambda g: sort(g, notes, "fnever-again"), regroup) for k, v in part.items()})
        chk.update({k: v for part in st.parallel(lambda g: check(g, ans, "fnever-again-check"), regroup)
                    for k, v in part.items()})
    # a sorting passes when the checker agrees and names only items the spec has
    out = {s: {**ans[s], "passed": chk[s]["pass"] and ans[s]["class"] in ("out_of_scope", "not_held", "in_state")
               and not unknown(s), "check": chk[s]["reason"], "answered_again": s in again,
               **({"prompt": prompt} if prompt != "2026-11-30" else {})} for s in todo}
    # not_held: the latest measured release's API judged again for the part the app does not keep
    held_not = [s for s in todo if out[s]["passed"] and out[s]["class"] == "not_held"]
    if held_not:
        last = tj["rels"][-1]["tag"]
        docs, allowed, _ = agent_api_docs(app, last)
        tsys = TRAJ_SYSTEM.format(docs=docs, name=spec["name"], about=spec["about"])
        tcsys = TRAJ_CHECK_SYSTEM.format(docs=docs, name=spec["name"], about=spec["about"])

        def write(group, step="fnever-api"):
            body = NEVER_API_TAIL.format(stories="\n\n".join(
                f"{story_text(rows[s], feats)}\nThe state does not hold: {out[s]['part'] or fm['missing'][s]}"
                for s in group))
            got = st.ask_json(step, f"{last}:" + ",".join(group), tsys, body, has_all("stories", group), lenient=True)
            by = {x.get("sid"): x for x in got.get("stories", [])}
            return {s: by.get(s, {"feasible": False, "steps": [], "missing": "no answer"}) for s in group}

        def tcheck(group, a, step="fnever-api-check"):
            body = TRAJ_CHECK_TAIL.format(stories="\n\n".join(
                f"{story_text(rows[s], feats)}\nAnswer: {json.dumps(a[s], ensure_ascii=False)}" for s in group))
            got = st.ask_json(step, f"{last}:" + ",".join(group), tcsys, body, has_all("checks", group), lenient=True)
            by = {x.get("sid"): x for x in got.get("checks", [])}
            return {s: by.get(s, {"pass": False, "reason": "the checker gave no verdict"}) for s in group}

        g2 = st.chunks(held_not, TRAJ_CHUNK)
        wa = {k: v for part in st.parallel(write, g2) for k, v in part.items()}
        wc = {k: v for part in st.parallel(lambda g: tcheck(g, wa), g2) for k, v in part.items()}
        for s in held_not:
            unk = [str(x.get("tool")) for x in wa[s].get("steps", []) if not tool_ok(str(x.get("tool", "")), allowed)]
            can = bool(wa[s].get("feasible")) and not unk and bool(wc[s].get("pass"))
            # the API cannot either only when the writer says so and the checker agrees
            cannot = not bool(wa[s].get("feasible")) and bool(wc[s].get("pass"))
            out[s]["api"] = {"release": last, "can": can, "cannot": cannot, "steps": wa[s].get("steps", []),
                             "missing": wa[s].get("missing", ""), "check": wc[s].get("reason", ""), "unknown_tools": unk}
    done["stories"].update(out)
    path.write_text(json.dumps(done, ensure_ascii=False, indent=1) + "\n")
    c = lambda f: sum(1 for v in out.values() if f(v))
    print(f"{app}: sorted {len(out)} stories with nothing to keep them in: out_of_scope (now X) "
          f"{c(lambda v: v['passed'] and v['class'] == 'out_of_scope')}, in_state "
          f"{c(lambda v: v['passed'] and v['class'] == 'in_state')}, not_held "
          f"{c(lambda v: v['passed'] and v['class'] == 'not_held')} (the API cannot either: "
          f"{c(lambda v: v.get('api', {}).get('cannot'))}), disputed {c(lambda v: not v['passed'])} -> {path}")


# ---------------------------------------------------------------- map: what each release holds

MAP_SYSTEM = """You compare an earlier release of an app with its latest version, part by part of the state. The app is {name}, {about}. Below is the state spec of its release {tag}, written from that release's code: its tables and columns and what they hold. After the spec come items of the app's latest version, each an id with what it holds.

For each item, say whether release {tag} holds the same information: the same meaning, for the same records, with the same range of values. When the release holds only part of it (fewer values or kinds, coarser detail, only some of the records, a different meaning or unit that cannot be converted), it does not hold it. A different table or column name does not matter; what it holds does.

Answer with JSON only: {{"items": [{{"id": "<item id>", "held": true | false, "where": "<the release's table.column(s) that hold it, or empty>", "why": "<a short reason>"}}]}}, with every item given."""

MAP_CHECK_SYSTEM = """You check another reader's comparison of an earlier release of an app with its latest version. The app is {name}, {about}. Below is the state spec of its release {tag}, written from that release's code. After it come items of the latest version, each with what it holds, and the reader's answer: whether release {tag} holds the same information (the same meaning, for the same records, with the same range of values; holding only part of it is not holding it), and where.

For each item, say whether the answer is right. Answer with JSON only: {{"checks": [{{"id": "<item id>", "pass": true | false, "reason": "<one sentence; empty if it passes>"}}]}}, with every item given."""


def map_(app: str) -> None:
    path = fdir(app) / "map.json"
    if path.exists():
        print(f"{app}: feasible/map.json exists; skipped")
        return
    st.set_app(app)
    cols = json.loads((st.OUT / "columns.json").read_text())
    items = cols["items"]
    latest = st.versions(app)[-1]["tag"]
    spec = st.APPS[app]
    item_text = lambda i: f"- {i['id']} ({cols['tables'][i['table']]['kind']} table {i['table']}): {i['desc']}"

    def one(tag: str) -> dict:
        if tag == latest:
            return {"held": [i["id"] for i in items], "detail": {}, "answered_again": 0, "note": "the latest version"}
        rel = f"releases/{tag}/exoapp/state_schema/{tag}.md"
        schema = (st.INPUTS / app / rel).read_text()
        context = "\n\n# The state spec of release " + tag + "\n\n" + schema
        msys = MAP_SYSTEM.format(name=spec["name"], about=spec["about"], tag=tag) + context
        csys = MAP_CHECK_SYSTEM.format(name=spec["name"], about=spec["about"], tag=tag) + context
        groups = st.chunks(items, MAP_CHUNK)

        def ask(group, notes=None, step="fmap"):
            ids = [i["id"] for i in group]
            body = "Items of the latest version:\n\n" + "\n".join(item_text(i) for i in group)
            if notes:
                body += "\n\nA checker found problems with earlier answers for some items; answer again:\n\n" + \
                        "\n".join(notes[i] for i in ids if i in notes)
            got = st.ask_json(step, f"{tag}:" + ",".join(ids), msys, body, has_all("items", ids), lenient=True)
            by = {x.get("id"): x for x in got.get("items", [])}
            return {i: {"held": bool(by.get(i, {}).get("held")), "where": by.get(i, {}).get("where", ""),
                        "why": by.get(i, {}).get("why", "no answer" if i not in by else "")} for i in ids}

        def check(group, ans, step="fmap-check"):
            ids = [i["id"] for i in group]
            body = "\n".join(f"{item_text(i)}\n  answer: {json.dumps(ans[i['id']], ensure_ascii=False)}" for i in group)
            got = st.ask_json(step, f"{tag}:" + ",".join(ids), csys, body, has_all("checks", ids), lenient=True)
            by = {x.get("id"): x for x in got.get("checks", [])}
            return {i: {"pass": bool(by.get(i, {}).get("pass")), "reason": by.get(i, {}).get("reason", "")} for i in ids}

        ans = {k: v for part in st.parallel(ask, groups) for k, v in part.items()}
        chk = {k: v for part in st.parallel(lambda g: check(g, ans), groups) for k, v in part.items()}
        failed = [i for i in items if not chk[i["id"]]["pass"]]
        if failed:
            notes = {i["id"]: f"{i['id']}: earlier answer {json.dumps(ans[i['id']], ensure_ascii=False)}; checker: "
                              f"{chk[i['id']]['reason']}" for i in failed}
            regroup = st.chunks(failed, MAP_CHUNK)
            ans.update({k: v for part in st.parallel(lambda g: ask(g, notes, "fmap-again"), regroup)
                        for k, v in part.items()})
            chk.update({k: v for part in st.parallel(lambda g: check(g, ans, "fmap-again-check"), regroup)
                        for k, v in part.items()})
        # Held only when the answer says so and its check passes: an item whose comparison stays disputed counts as
        # not held, so the release is never credited with state it may lack.
        held = [i["id"] for i in items if ans[i["id"]]["held"] and chk[i["id"]]["pass"]]
        detail = {i["id"]: {**ans[i["id"]], "check": chk[i["id"]]} for i in items}
        print(f"{app} {tag}: {len(held)}/{len(items)} items held ({len(failed)} answered again)", flush=True)
        return {"held": held, "detail": detail, "answered_again": len(failed)}

    rels = st.measured(app)
    have_schema = lambda tag: tag == latest or (st.INPUTS / app / f"releases/{tag}/exoapp/state_schema/{tag}.md").exists()
    res = st.parallel(lambda v: one(v["tag"]) if have_schema(v["tag"]) else None, rels, workers=len(rels))
    # A release with no ported state schema (Tasks.org 4.6.9, whose port stopped at a usage limit) is taken to hold
    # what the measured release before it holds, and says so.
    for k, (v, r) in enumerate(zip(rels, res)):
        if r is None:
            res[k] = {**res[k - 1], "note": f"no ported state schema; taken to hold what {rels[k - 1]['tag']} holds"}
    out = {"app": app, "latest": latest, "items": len(items), "releases": [v["tag"] for v in rels],
           "notes": {v["tag"]: r["note"] for v, r in zip(rels, res) if r.get("note")},
           "held": {v["tag"]: r["held"] for v, r in zip(rels, res)},
           "detail": {v["tag"]: r["detail"] for v, r in zip(rels, res)},
           "answered_again": {v["tag"]: r["answered_again"] for v, r in zip(rels, res)}}
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"{app}: -> {path}")


# ---------------------------------------------------------------- recheck: a concrete trajectory per "supported"

TRAJ_SYSTEM = """You write, from an app's documents only, how an assistant carries out user stories with the tools there. Answer with one JSON object only.

# The app's documents and tools

{docs}

""" + aps.SETTING + """

# What to do

Another reader judged each story below supported, and named tools. For each story, write the trajectory: the tool calls in the order the assistant makes them, each with the arguments it passes and where each argument comes from (the story, a value the user gives, or what an earlier call returned), and what the assistant takes from what the call returns. Together the calls must read every value and leave every change the story wants, for all the records it needs. Name every tool exactly as the documents name it, and use only arguments and values the documents give. If no such trajectory exists with these tools, say so and what is missing; do not stretch a tool beyond what the documents say it does."""

TRAJ_TAIL = """Stories, each with the earlier reader's judgment:

{stories}

Answer with JSON only: {{"stories": [{{"sid": "<story id>", "feasible": true | false, "steps": [{{"tool": "<tool name exactly as the documents give it>", "arguments": "<what it is passed and where each value comes from>", "takes": "<what the assistant takes from what it returns>"}}], "missing": "<what no trajectory can get, if feasible is false>"}}]}}"""

TRAJ_CHECK_SYSTEM = """You check, strictly against an app's documents, another reader's trajectories: how an assistant carries out user stories with the tools there. Answer with one JSON object only.

# The app's documents and tools

{docs}

""" + aps.SETTING + """

# What to check

For each story and answer:
1. If it gives a trajectory: every tool is in the documents under that name and takes and returns what the step says; every argument is at hand when its call is made (from the story, the user, or an earlier call); together the calls read every value and leave every change the story needs, for all the records it needs.
2. If it says there is none: really no trajectory with these tools does what the story wants."""

TRAJ_CHECK_TAIL = """Stories and answers:

{stories}

Answer with JSON only: {{"checks": [{{"sid": "<story id>", "pass": true | false, "reason": "<one or two sentences, pointing at the documents; empty if it passes>"}}]}}"""


def norm_tool(name: str) -> str:
    n = str(name).strip().strip("`").strip()
    n = re.sub(r"\?.*$", "", n)                 # a query string
    n = re.sub(r"\s*\([^()]*\)\s*$", "", n)    # a trailing gloss: "GET /api/v2/ (API root)"
    n = re.sub(r"\{[^}]*\}|<[^>]*>|:\w+", "{}", n)  # path variables, whatever they are called
    n = re.sub(r"\s+", " ", n).lower().rstrip("/")
    return n


def api_tools(app: str, tag: str) -> set[str]:
    base = st.INPUTS / app / "releases" / tag
    ops = [json.loads(l) for l in (base / "api" / "operations.jsonl").read_text().splitlines() if l.strip()]
    names = {norm_tool(o["name"]) for o in ops}
    interfaces = json.loads((base / "api" / "interfaces.json").read_text())["interfaces"]
    if any(i.get("hands_app_objects") for i in interfaces):
        for f in aps.library_functions(base / "exoapp" / "library"):
            head = f.split("(")[0]
            names |= {head.lower(), head.split(".")[-1].lower()}
    return names


def state_tools(schema: str) -> set[str]:
    names = {"apis.sql.execute"}
    code = schema.split("## App code", 1)[1].split("\n## ", 1)[0] if "## App code" in schema else ""
    for f in re.findall(r"`([A-Za-z_][\w.]*)\(", code):
        names |= {f.lower(), f.split(".")[-1].lower()}
    return names


def tool_ok(tool: str, allowed: set[str]) -> bool:
    n = norm_tool(tool)
    head = n.split("(")[0].strip()
    return n in allowed or head in allowed or head.split(".")[-1] in allowed


def recheck_release(app: str, tag: str, docs: str, allowed: set[str], judged: dict, rows: dict, feats: dict,
                    exoapp: bool, pre: str, complete: bool = False) -> dict:
    """The supported verdicts of one release, each again as a trajectory; returns sid -> new verdict. With complete,
    the prompts' second version (aps.complete_rule: a trajectory does not fail for completeness the story does not
    ask about), which the calls from 2026-12-03 on carry."""
    spec = st.APPS[app]
    version = aps.complete_rule if complete else (lambda p: p)
    tsys = version(TRAJ_SYSTEM).format(docs=docs, name=spec["name"], about=spec["about"])
    csys = version(TRAJ_CHECK_SYSTEM).format(docs=docs, name=spec["name"], about=spec["about"])
    sids = sorted(s for s, v in judged.items() if v.get("supported"))
    if not sids:
        return {}
    earlier = lambda s: json.dumps({"tools": judged[s].get("tools", [])}, ensure_ascii=False)

    def write(group: list[str], notes: dict | None = None, step: str = pre + "-traj") -> dict:
        body = TRAJ_TAIL.format(stories="\n\n".join(f"{story_text(rows[s], feats)}\nEarlier judgment: {earlier(s)}"
                                                    for s in group))
        if notes:
            body += aps.RETRY.format(notes="\n\n".join(notes[s] for s in group))
        got = st.ask_json(step, f"{tag}:" + ",".join(group), tsys, body, has_all("stories", group), lenient=True)
        by = {x.get("sid"): x for x in got.get("stories", [])}
        return {s: by.get(s, {"feasible": False, "steps": [], "missing": "the writer gave no answer"}) for s in group}

    def check(group: list[str], ans: dict, step: str = pre + "-traj-check") -> dict:
        body = TRAJ_CHECK_TAIL.format(stories="\n\n".join(
            f"{story_text(rows[s], feats)}\nAnswer: {json.dumps(ans[s], ensure_ascii=False)}" for s in group))
        got = st.ask_json(step, f"{tag}:" + ",".join(group), csys, body, has_all("checks", group), lenient=True)
        by = {x.get("sid"): x for x in got.get("checks", [])}
        return {s: by.get(s, {"pass": False, "reason": "the checker gave no verdict"}) for s in group}

    def unknown(a: dict) -> list[str]:
        return [str(x.get("tool")) for x in a.get("steps", []) if not tool_ok(str(x.get("tool", "")), allowed)]

    groups = st.chunks(sids, TRAJ_CHUNK)
    ans = {k: v for part in st.parallel(write, groups) for k, v in part.items()}
    chk = {k: v for part in st.parallel(lambda g: check(g, ans), groups) for k, v in part.items()}
    unk = {s: unknown(ans[s]) for s in sids}
    good = lambda s: bool(ans[s].get("feasible")) and not unk[s] and bool(chk[s].get("pass"))
    # A trajectory that fails a check, names a tool the documents do not have, or is said not to exist while the
    # checker says one does, is written once more with the reason.
    again = [s for s in sids if not good(s) and (ans[s].get("feasible") or not chk[s].get("pass"))]
    first = {s: (ans[s], chk[s], unk[s]) for s in again}
    if again:
        notes = {s: (f"Story {s}: earlier answer {json.dumps(ans[s], ensure_ascii=False)}\nfailed: "
                     f"{chk[s].get('reason', '')}"
                     + (f" These tools are not in the documents under these names: {', '.join(unk[s])}." if unk[s] else ""))
                 for s in again}
        regroup = st.chunks(again, TRAJ_CHUNK)
        ans.update({k: v for part in st.parallel(lambda g: write(g, notes, pre + "-traj-again"), regroup)
                    for k, v in part.items()})
        chk.update({k: v for part in st.parallel(lambda g: check(g, ans, pre + "-traj-again-check"), regroup)
                    for k, v in part.items()})
        unk.update({s: unknown(ans[s]) for s in again})
    out = {}
    for s in sids:
        out[s] = {"supported": good(s), "was_supported": True, "feasible": bool(ans[s].get("feasible")),
                  "steps": ans[s].get("steps", []), "missing": ans[s].get("missing", ""),
                  "check": chk[s].get("reason", ""), "passed": bool(chk[s].get("pass")), "unknown_tools": unk[s],
                  "answered_again": s in first,
                  "tools": judged[s].get("tools", [])}
        if s in first:
            a, c, u = first[s]
            out[s]["first"] = {"feasible": bool(a.get("feasible")), "passed": bool(c.get("pass")), "unknown_tools": u,
                               "check": c.get("reason", "")}
    print(f"{app} {tag} ({pre}): {sum(v['supported'] for v in out.values())}/{len(sids)} supported verdicts keep a "
          f"checked trajectory ({len(again)} written again)", flush=True)
    return out


OPERATOR = re.compile(r"manage\.py|management command|django shell|\bshell\b|runscript|invoke|console command|"
                      r"command[- ]line tasks|console script|wger command|artisan|cron|immich-admin|settings module|"
                      r"app loading|installed_apps|service-provider|package auto-discovery|drop-in command|"
                      r"plug-?in loading|auth_class|middleware|data/plugins|barcode lookup plug|custom page code|"
                      r"custom html|custom_js", re.I)
"""The interfaces left out of the API side's actions (@user 2026-11-29 23:35, dataact REQUIREMENTS.md, the line that
replaces hypothesis 2): the server operator's tools (the server's management commands and console scripts, its
scheduled-job triggers, a shell into the app's code and database) and, for the same reason, plug-ins that must be
installed on the server (code the server loads at startup). Kept: what an agent acting for a user can call (REST and
MCP APIs, Android content providers, a desktop app's user-installable extension interface, a desktop app's own
command line). Matched on the interface's name and how it is reached."""


def operator_interface(i: dict, app: str | None = None) -> bool:
    """An interface of the server operator's (OPERATOR). Only an app that runs on a server has one: on a desktop or
    phone app (Tasks.org, Joplin, Zotero) every interface is on the user's own device."""
    if app and not re.search(r"self-hosted|web service", st.APPS[app].get("platform", "")):
        return False
    return bool(OPERATOR.search(f"{i['name']} {i.get('how_to_call', '')}")) and not re.search(
        r"rest api|web api|ajax|api v\d|api 2\.0|audioscrobbler|ical|calendar|sitemap|immich cli|@immich/cli|chart data|"
        r"terminal|joplin|zotero|xpcom|gecko|translator|electron|plugin api|content script|remote debug",
        i["name"], re.I)


def agent_api_docs(app: str, tag: str, drop=None) -> tuple[str, set[str], list[str]]:
    """aps.api_docs of one release without the operator's interfaces: the documents, the tool names they allow, and
    the interfaces left out. drop(operation) -> True leaves that operation out as well (inapp: INAPP_OPERATION)."""
    base = st.INPUTS / app / "releases" / tag
    ops = [json.loads(l) for l in (base / "api" / "operations.jsonl").read_text().splitlines() if l.strip()]
    interfaces = json.loads((base / "api" / "interfaces.json").read_text())["interfaces"]
    out_names = sorted(i["name"] for i in interfaces if operator_interface(i, app))
    kept_ops = [o for o in ops if o["interface"] not in out_names and not (drop and drop(o))]
    if drop:  # an interface whose every operation drop took out is left out too
        out_names = sorted(set(out_names) | {o["interface"] for o in ops} - {o["interface"] for o in kept_ops})
    kept_if = [i for i in interfaces if i["name"] not in out_names]
    if not kept_ops:
        return "## Tools\n\nNone an agent acting for the user can call.\n", set(), out_names
    parts = ["## Tools"]
    by_if: dict[str, list[dict]] = {}
    for o in kept_ops:
        by_if.setdefault(o["interface"], []).append(o)
    reach = {i["name"]: i.get("how_to_call", "") for i in kept_if}
    for name, its in by_if.items():
        parts.append(f"\n### {name}" + (f"\n\nReached by: {reach[name]}" if reach.get(name) else ""))
        for o in its:
            parts.append(f"\n- **{o['name']}**\n  - how to call: {o.get('how', '')}\n  - takes: {o.get('arguments', '')}"
                         f"\n  - returns: {o.get('returns', '')}\n  - reads or writes: {o.get('reaches', '')}"
                         f"\n  - rows: {o.get('rows', '')}")
    allowed = {norm_tool(o["name"]) for o in kept_ops}
    handing = [i for i in kept_if if i.get("hands_app_objects")]
    if handing:
        funcs = aps.library_functions(base / "exoapp" / "library")
        parts.append(f"\n## The app's own functions\n\n{', '.join(i['name'] for i in handing)} hands outside code the "
                     "app's own objects, so outside code can call what the app calls:\n\n"
                     + "\n".join(f"- {f}" for f in funcs) + "\n")
        for f in funcs:
            head = f.split("(")[0]
            allowed |= {head.lower(), head.split(".")[-1].lower()}
    return "\n".join(parts), allowed, out_names


FILES = {"api_support": "api", "api_support_x": "api", "api_support_n": "api", "start_support": "state",
         "start_support_x": "state", "start_support_n": "state", "release_support": "state", "release_support_x": "state"}


def recheck(app: str, names: list[str] | None = None, src_dir=None, src_name: str | None = None,
            complete: bool = False) -> None:
    """Every supported verdict of the named judgment files, again as a concrete trajectory (recheck_release; complete:
    the prompts' second version)."""
    st.set_app(app)
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = {r["sid"]: r for r in st.read_jsonl(st.STORIES)}
    for name in names or list(FILES):
        src = (src_dir or st.OUT) / f"{src_name or name}.json"
        dst = fdir(app) / f"{name}.json"
        if not src.exists():
            continue
        if dst.exists() and src_dir is None:
            print(f"{app}: feasible/{name}.json exists; skipped")
            continue
        data = json.loads(src.read_text())
        kind = FILES[name]
        pre = {"api": "fapi2", "state": "fstart" if name.startswith("start") else "frelease"}[kind]

        def one(r: dict) -> tuple[str, dict]:
            tag = r["tag"]
            judged = data["support"].get(tag, {})
            if not any(v.get("supported") for v in judged.values()):
                return tag, {s: {**v, "supported": False, "was_supported": False} for s, v in judged.items()}
            if kind == "api":
                docs, allowed, left_out = agent_api_docs(app, tag)
                if not allowed:  # nothing an agent can call: no story is supported
                    return tag, {s: {**v, "supported": False, "was_supported": bool(v.get("supported")),
                                     "missing": "no interface an agent acting for the user can call"}
                                 for s, v in judged.items()}
            else:
                docs = aps.exoapp_docs(app, tag, state_only=True)[0]
                schema = (st.INPUTS / app / f"releases/{tag}/exoapp/state_schema/{tag}.md").read_text()
                allowed = state_tools(schema)
            new = recheck_release(app, tag, docs, allowed, judged, rows, feats, kind == "state", pre, complete)
            merged = {s: (new[s] if s in new else {**v, "supported": False, "was_supported": False})
                      for s, v in judged.items()}
            return tag, merged

        res = dict(st.parallel(one, data["releases"], workers=max(1, len(data["releases"]))))
        out = dict(data)
        out["support"] = {r["tag"]: res[r["tag"]] for r in data["releases"]}
        if kind == "api":
            out["rule"] = "agent-callable interfaces only: the server operator's tools left out (@user 2026-11-29 23:35)"
            out["left_out_interfaces"] = {r["tag"]: agent_api_docs(app, r["tag"])[2] for r in data["releases"]}
        out["rechecked"] = {r["tag"]: {"was": sum(1 for v in data["support"].get(r["tag"], {}).values()
                                                  if v.get("supported")),
                                       "now": sum(1 for v in res[r["tag"]].values() if v.get("supported"))}
                            for r in data["releases"]}
        dst.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        print(f"{app}: {name} rechecked {out['rechecked']} -> {dst}")


# ---------------------------------------------------------------- release: the per-release state judgments

def release(app: str) -> None:
    """Per later measured release, the stories of the trajectory that the count does not support there yet (the
    first release's direct support, and the state the latest version's items the release holds plus those the API's
    order has added: trajectory.setup with the feasible files) are judged on that release's ported state schema with
    the agent's tools (api_support.py's prompts, state-only tools), keeping the verdicts release_support.json already
    has, and every supported verdict is then rechecked as a trajectory (feasible/release_support.json). The check and
    the trajectory prompts are in their second version (aps.complete_rule), as the judgments of 2026-12-03 were; the
    verdicts made before then, with the first version, are kept in the two files and not judged again."""
    import trajectory as tr
    path = fdir(app) / "release_support.json"
    st.set_app(app)
    tj = tr.setup(app)
    old = tr.support(st.OUT, "release_support")
    done = json.loads(path.read_text()) if path.exists() else None  # a run before the story set changed
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = {r["sid"]: r for r in st.read_jsonl(st.STORIES)}
    spec = st.APPS[app]
    result = {"app": app, "stories": tj["stories"], "releases": [], "support": {}}
    tmp_dir = fdir(app) / "release_judged"
    tmp_dir.mkdir(exist_ok=True)
    half_way = half_way_release(app)

    def one(i_v):
        i, v = i_v
        tag = v["tag"]
        if i == 0:
            return tag, {}, 0
        # Every story the red line could count that the release's API does not support and the items it holds do
        # not serve (trajectory.setup_feasible's red, @user 2026-12-03); before then, only the stories the API's
        # order had not already credited (state_at), so the stories that credit counted were never judged here.
        api_s = tj["api"]["support"].get(tag, {})
        todo = [s for s in tj["stories"] if s not in tj["direct0"] and not tj["need"][s] <= tj["held"][i]
                and not api_s.get(s, {}).get("supported")]
        prior = dict(old["support"].get(tag, {}) if old else {})
        raw = tmp_dir / "release_support.json"
        if raw.exists():  # what an earlier run of this step judged
            prior.update(json.loads(raw.read_text())["support"].get(tag, {}))
        verdicts = {s: prior[s] for s in todo if s in prior}
        new = [s for s in todo if s not in prior]
        if tag == half_way:
            new = []  # judged on condition 2's State catalog instead (ported)
        if new and not (st.INPUTS / app / f"releases/{tag}/exoapp/state_schema/{tag}.md").exists():
            return tag, verdicts, 0  # no ported state schema to judge on (map_ takes it as the release before)
        if new:
            docs = aps.exoapp_docs(app, tag, state_only=True)[0]
            verdicts.update(judge(app, tag, docs, [rows[s] for s in new], feats, spec))
        return tag, verdicts, len(new)

    res = st.parallel(one, list(enumerate(tj["rels"])), workers=len(tj["rels"]))
    for (tag, verdicts, n_new), v in zip(res, tj["rels"]):
        result["releases"].append({"tag": tag, "date": v["date"], "judged": len(verdicts), "judged_new": n_new})
        result["support"][tag] = verdicts
    raw = tmp_dir / "release_support.json"
    if raw.exists():  # keep every verdict an earlier run judged, for stories the set no longer needs judged too
        earlier = json.loads(raw.read_text())["support"]
        for tag, verdicts in result["support"].items():
            result["support"][tag] = {**earlier.get(tag, {}), **verdicts}
    raw.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    fresh_any = done and any(s not in done["support"].get(t, {}) for t, vs in result["support"].items() for s in vs)
    if done and not fresh_any:
        print(f"{app}: every per-release verdict the count needs is judged and rechecked already")
    elif done:  # recheck only the supported verdicts the earlier run had not rechecked
        fresh = {"releases": result["releases"], "support": {
            t: {s: v for s, v in vs.items() if s not in done["support"].get(t, {})} for t, vs in result["support"].items()}}
        part = tmp_dir / "release_support_new.json"
        part.write_text(json.dumps({**result, **fresh}, ensure_ascii=False, indent=1) + "\n")
        recheck(app, ["release_support"], src_dir=tmp_dir, src_name="release_support_new", complete=True)
        new_part = json.loads(path.read_text())
        for t in done["support"]:
            done["support"][t].update(new_part["support"].get(t, {}))
        path.write_text(json.dumps(done, ensure_ascii=False, indent=1) + "\n")
    else:
        recheck(app, ["release_support"], src_dir=tmp_dir, complete=True)
    print(f"{app}: per-release judgments {[(r['tag'], r['judged'], r['judged_new']) for r in result['releases']]}")


def judge(app: str, tag: str, docs: str, group_rows: list[dict], feats: dict, spec: dict,
          pre: str = "frelease") -> dict:
    """api_support.py's judge, check, judge again and check again, for some stories of one release's ExoApp
    documents (its prompts with "API" taken out); pre names the calls' steps."""
    jsys = aps.exoapp_prompt(aps.JUDGE_SYSTEM.format(docs=docs, name=spec["name"], about=spec["about"]))
    csys = aps.exoapp_prompt(aps.complete_rule(aps.CHECK_SYSTEM).format(docs=docs, name=spec["name"],
                                                                       about=spec["about"]))
    key = f"{tag}:"
    story = lambda r: story_text(r, feats)

    def j(group, notes=None, step=pre + "-judge"):
        sids = [r["sid"] for r in group]
        body = aps.JUDGE_TAIL.format(stories="\n\n".join(story(r) for r in group))
        if notes:
            body += aps.RETRY.format(notes="\n\n".join(notes[s] for s in sids))
        ans = st.ask_json(step, key + ",".join(sids), jsys, body, has_all("stories", sids), lenient=True)
        got = {x.get("sid"): x for x in ans.get("stories", [])}
        return {s: got.get(s, {"supported": False, "tools": [], "missing": "the judge gave no answer"}) for s in sids}

    def c(group, judged, step=pre + "-check"):
        sids = [r["sid"] for r in group]
        body = aps.CHECK_TAIL.format(stories="\n\n".join(
            f"{story(r)}\nJudgment: {json.dumps(judged[r['sid']], ensure_ascii=False)}" for r in group))
        ans = st.ask_json(step, key + ",".join(sids), csys, body, has_all("checks", sids), lenient=True)
        got = {x.get("sid"): x for x in ans.get("checks", [])}
        return {s: got.get(s, {"pass": False, "reason": "the checker gave no verdict"}) for s in sids}

    groups = st.chunks(group_rows, aps.CHUNK)
    judged = {k: v for part in st.parallel(j, groups) for k, v in part.items()}
    checks = {k: v for part in st.parallel(lambda g: c(g, judged), groups) for k, v in part.items()}
    failed = [r for r in group_rows if not checks[r["sid"]].get("pass")]
    judged2, checks2 = {}, {}
    if failed:
        notes = {r["sid"]: f"Story {r['sid']}: earlier judgment {json.dumps(judged[r['sid']], ensure_ascii=False)}"
                           f"\nfailed: {checks[r['sid']].get('reason', '')}" for r in failed}
        regroup = st.chunks(failed, aps.CHUNK)
        judged2 = {k: v for part in st.parallel(lambda g: j(g, notes, pre + "-rejudge"), regroup) for k, v in part.items()}
        checks2 = {k: v for part in st.parallel(lambda g: c(g, judged2, pre + "-recheck"), regroup)
                   for k, v in part.items()}
    out = {}
    for r in group_rows:
        s = r["sid"]
        final, verdict = (judged2[s], checks2[s]) if s in judged2 else (judged[s], checks[s])
        out[s] = {"supported": bool(final.get("supported")) and bool(verdict.get("pass")),
                  "judged_supported": bool(final.get("supported")), "passed": bool(verdict.get("pass")),
                  "tools": final.get("tools", []), "missing": final.get("missing", ""),
                  "check": verdict.get("reason", ""), "rejudged": s in judged2}
    return out


PORTED_CATALOG = st.HERE.parent / "story_success" / "inputs" / "ported_catalog"
"""The State catalog condition 2's agent was given, per app (sources.json says which run's spec.json it came from)."""
REDLINE_CATALOG = st.HERE.parent / "story_success" / "inputs" / "redline_catalog"
"""The State catalog the red-line condition 2's agent was given, per app (../story_success/scripts/redline_catalog.py
writes it from the runs' spec.json, and sources.json says which)."""


def half_way_release(app: str) -> str | None:
    """The first experiment's half-way release of an app (../story_success/inputs/median_order.json), or None."""
    if app not in BOUND_APPS:
        return None
    path = st.HERE.parent / "story_success" / "inputs" / "median_order.json"
    return json.loads(path.read_text())["apps"][app]["half_way_release"]


def catalog_docs(app: str, folder=PORTED_CATALOG) -> tuple[str, set[str]]:
    """Condition 2's State catalog (in folder) as the documents a judgment reads: the state-only tools of the other
    releases' judgments (aps.STATE_ONLY_TOOLS, naming the State catalog where they name the state schema), then the
    catalog; and the tool names a trajectory may use (apis.sql.execute and the functions the catalog names)."""
    text = (folder / f"{app}.md").read_text()
    tools = aps.STATE_ONLY_TOOLS.replace("the state schema below", "the State catalog below").replace(
        "the state schema's App code section names", "the State catalog names")
    allowed = {"apis.sql.execute"} | {x for f in re.findall(r"`([A-Za-z_][\w.]*)\(", text)
                                      for x in (f.lower(), f.split(".")[-1].lower())}
    return tools + "## The State catalog\n\n" + text, allowed


def ported(app: str) -> None:
    """The stories of the half-way release judged on the State catalog condition 2's agent was given (@user
    2026-12-03, dataact REQUIREMENTS.md, the line on Figure 2's red line and Figure 7's original-stories tick), so that
    the red line there and Figure 7's original-stories tick come from the app the bars ran on: judge, check, judge
    again and check again (judge), and every supported verdict again as a trajectory (recheck_release, the prompts'
    second version), the same steps as the other releases' judgments. Judged: the stories the release's API does not
    support that the count before 2026-12-03 credited there (the first release's direct support, the release's own
    verdicts, and the state the API's order had added plus the items the release holds: trajectory.setup's
    state_at), the scope the user approved; a story outside it was judged unsupported on the release's ported state
    spec and stays so. Writes feasible/ported_support.json; the answers are cached, so a rerun calls no model."""
    import hashlib
    import trajectory as tr
    tag = half_way_release(app)
    if not tag:
        return
    st.set_app(app)
    tj = tr.setup(app)
    i = [v["tag"] for v in tj["rels"]].index(tag)
    api_s = tj["api"]["support"].get(tag, {})
    todo = sorted(s for s in tj["stories"]
                  if (s in tj["direct0"] or s in tj["direct_rel"][i] or tj["need"][s] <= tj["state_at"][i])
                  and not api_s.get(s, {}).get("supported"))
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = {r["sid"]: r for r in st.read_jsonl(st.STORIES)}
    docs, allowed = catalog_docs(app)
    judged = judge(app, tag, docs, [rows[s] for s in todo], feats, st.APPS[app], pre="fported") if todo else {}
    new = recheck_release(app, tag, docs, allowed, judged, rows, feats, True, "fported", complete=True)
    support = {s: (new[s] if s in new else {**v, "supported": False, "was_supported": False})
               for s, v in judged.items()}
    text = (PORTED_CATALOG / f"{app}.md").read_bytes()
    out = {"app": app, "release": tag, "catalog": f"story_success/inputs/ported_catalog/{app}.md",
           "catalog_sha256": hashlib.sha256(text).hexdigest(), "judged": todo,
           "judged_supported": sum(1 for v in judged.values() if v.get("supported")),
           "supported": sum(1 for v in support.values() if v.get("supported")), "support": support}
    (fdir(app) / "ported_support.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"{app} {tag}: {out['supported']}/{len(todo)} supported on condition 2's State catalog "
          f"({out['judged_supported']} judged supported before the trajectory recheck)", flush=True)


def redline(app: str) -> None:
    """Figure 7's original-stories tick for an app whose condition 2 is the red-line app (@user 2026-12-04 14:53,
    ../../REQUIREMENTS.md §평가 1a): the stories the app was built from (../story_success/inputs/condition2/<app>/
    map.json, the red line's at the half-way release) count as supported, and every other story Figure 2 counts is
    judged on the State catalog the app's agent was given (REDLINE_CATALOG) with ported()'s steps: judge, check, judge
    again and check again, then every supported verdict again as a trajectory. The red line counts only the columns
    its stories' latest-version trajectories touch, while the app built from them holds whole tables
    (../story_success/results.md, the section on the red-line runs outside the tick). Writes
    feasible/redline_support.json; the answers are cached, so a rerun calls no model."""
    import hashlib
    import trajectory as tr
    tag = half_way_release(app)
    catalog = REDLINE_CATALOG / f"{app}.md"
    if not tag or not catalog.exists():
        return
    st.set_app(app)
    tj = tr.setup(app)
    cmap = st.HERE.parent / "story_success" / "inputs" / "condition2" / app / "map.json"
    built = set(json.loads(cmap.read_text())["ids"].values())
    todo = sorted(s for s in tj["stories"] if s not in built)
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = {r["sid"]: r for r in st.read_jsonl(st.STORIES)}
    docs, allowed = catalog_docs(app, REDLINE_CATALOG)
    judged = judge(app, tag, docs, [rows[s] for s in todo], feats, st.APPS[app], pre="fredline") if todo else {}
    new = recheck_release(app, tag, docs, allowed, judged, rows, feats, True, "fredline", complete=True)
    support = {s: (new[s] if s in new else {**v, "supported": False, "was_supported": False})
               for s, v in judged.items()}
    out = {"app": app, "release": tag, "catalog": f"story_success/inputs/redline_catalog/{app}.md",
           "catalog_sha256": hashlib.sha256(catalog.read_bytes()).hexdigest(),
           "map_sha256": hashlib.sha256(cmap.read_bytes()).hexdigest(),
           "built": sorted(built & set(tj["stories"])), "judged": todo,
           "judged_supported": sum(1 for v in judged.values() if v.get("supported")),
           "supported": sum(1 for v in support.values() if v.get("supported")), "support": support}
    (fdir(app) / "redline_support.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"{app} {tag}: built from {len(out['built'])}; {out['supported']}/{len(todo)} others supported on the "
          f"red-line app's State catalog ({out['judged_supported']} judged supported before the trajectory recheck)",
          flush=True)


# ---------------------------------------------------------------- place: the first experiment's points

def tr_path(app: str):
    """The trajectory of the count (trajectory.run)."""
    return st.app_dir(app) / "trajectory.json"


HALF_WAY = {"immich": "v1.105.1", "listenbrainz": "v-2022-03-16.0", "wger": "2.0"}  # story_success/README.md §앱


def place(app: str) -> dict | None:
    import random
    import trajectory as tr
    if app not in HALF_WAY:
        return None
    st.set_app(app)
    tj = tr.setup(app)
    t = json.loads(tr_path(app).read_text())
    step = next(z for z in t["steps"] if z["tag"] == HALF_WAY[app])
    median = json.loads((st.HERE.parent / "story_success" / "inputs" / "median_order.json").read_text())["apps"][app]
    got = [s for s in median["stories"] if s in tj["need"]]
    have = set(tj["base"])
    for s in median["stories"]:
        have |= tj["implemented_brings"].get(s, frozenset())
    count = sum(1 for s in tj["stories"] if s in tj["direct0"] or tj["need"][s] <= have)
    # the random orders' counts after N arrivals, by trajectory.random_orders' seed and rule
    # the same orders as trajectory.random_orders: one list of story indices shuffled again and again
    rng = random.Random(tr.RANDOM_SEED)
    order = list(range(len(tj["stories"])))
    counts = []
    for _ in range(tr.RANDOM_ORDERS):
        rng.shuffle(order)
        h = set(tj["base"])
        for k in order[:median["N"]]:
            h |= tj["brings"][tj["stories"][k]]
        counts.append(sum(1 for s in tj["stories"] if s in tj["direct0"] or tj["need"][s] <= h))
    below = sum(c < count for c in counts) / len(counts)
    at_or_below = sum(c <= count for c in counts) / len(counts)
    out = {"app": app, "half_way_release": HALF_WAY[app], "stories": t["n"], "x_at_half_way": step["x"],
           "share_implemented": round(step["x"] / t["n"], 3), "median_order_N": median["N"],
           "median_order_stories_in_set": len(got), "median_order_supported": count,
           "random_median_at_N": sorted(counts)[len(counts) // 2],
           "percentile_below": round(100 * below, 1), "percentile_at_or_below": round(100 * at_or_below, 1),
           "old": {"stories_total": median.get("stories_total"), "median_supported": median.get("median_supported")}}
    (fdir(app) / "place.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(out, ensure_ascii=False))
    return out


# ---------------------------------------------------------------- the numbers §2.2 gives

def numbers(app: str) -> dict:
    """The trajectory's numbers for one app, as results.md and the paper's §2.2 give them: the stories, how many
    stories one state item serves on average (over the items any story of the trajectory marks; the latest version's
    items, from the trajectory marks), the area of the median random order and of the real API."""
    import trajectory as tr
    st.set_app(app)
    tj = tr.setup(app)
    t = json.loads(tr_path(app).read_text())
    use: dict[str, int] = {}
    for s in tj["stories"]:
        for i in tj["need"][s]:
            if not i.startswith(("fn:", "none:")):
                use[i] = use.get(i, 0) + 1
    out = {"app": app, "stories": t["n"], "stories_s_x": [t["n_s"], t["n_x"]], "start": t["start"],
           "stories_per_item": round(sum(use.values()) / max(1, len(use)), 2), "items_used": len(use),
           "area_random_median": t["area"]["random_median"], "area_api": t["area"]["api"],
           "area_earliest": t["area"]["earliest"], "area_latest": t["area"]["latest"],
           "never": len(t.get("never", [])), "direct_first": t.get("direct_first")}
    print(json.dumps(out, ensure_ascii=False))
    return out


# ---------------------------------------------------------------- installed: code left in the app
# The API side's actions leave out code the assistant would leave in the app (@user 2026-12-02, dataact
# REQUIREMENTS.md, the line that replaces hypothesis 2): the first experiment's agent only makes calls while it
# handles a request, so a trajectory that installs a plugin or registers a handler the app runs later is not one it
# has. Only the supported API verdicts whose trajectory might rely on such code are sorted (INSTALL_CANDIDATE, and a
# sample of the others to measure what the words miss); those sorted as relying on it are written again under
# INSTALL_RULE. The rule only takes actions away, so a trajectory without such code stays valid and is not redone.

_WORDS_1 = (r"plug-?ins?\b|extension|add-?on|\bregister|\.on[A-Z]\w*|observer|listener|addEventListener|callback|"
            r"\bhook|webhook|\bcron\b|schedul|onStart|install")
_WORDS_2 = _WORDS_1 + (r"|socket|subscri|\bwatch|poll|long-?(running|lived)|\blive\b|as (it|they) happen|\.on\(|"
                       r"keeps? running|daemon|background")
_WORDS_3 = _WORDS_2 + r"|command[-_](?:<|[a-z])|command module|app director|custom command"
INSTALL_WORDS = (_WORDS_1, _WORDS_2, _WORDS_3)
"""The words that pick the candidates, one set per kind of pass: pass 1 (2026-12-02 18:30) used the words up to
"install"; its sample of the other verdicts found socket listeners and folder watchers it missed, so pass 2 adds the
words after it and sorts the verdicts pass 1 did not; a targeted supplement (--extend-installed) adds command modules
after pass 2's Joplin audit found that wording, and checks only remaining keyword matches, with no random sample. The
supplement ran twice: on 2026-12-02 after pass 2, and on 2026-12-03 after complete() made verdicts supported again."""
INSTALL_CANDIDATE = re.compile(_WORDS_3, re.I)
INSTALL_FIRST_WITH_PASS_2 = {("joplin", "api_support_n")}
"""The files whose first pass ran with pass 2's words and record (2026-12-02): a rebuild sorts them so."""
INSTALL_AUDIT = 0.1   # share of the other supported verdicts sorted too, at most INSTALL_AUDIT_MAX per file
INSTALL_AUDIT_MAX = 60
INSTALL_CHUNK = 15

INSTALL_RULE = """

# What the assistant cannot do

The assistant's code runs only while it handles the request, and stops when it is done. It cannot install a plugin, extension, add-on or script in the app, and it cannot register code that the app runs later (an event handler, observer, listener, callback, hook or scheduled job). Calling the app's operations now, through any interface above, is allowed. When a story wants something to keep happening later, it is supported only if the app already does it by itself from stored values that the tools can set.
"""

INSTALL_SYSTEM = "You read trajectories: how an assistant would carry out user stories with an app's tools. Answer with one JSON object only."
INSTALL_BODY = """An assistant carries out a request by writing code that calls an app's tools while the request is handled; its code stops when it is done. For each trajectory below, decide whether it relies on code that must stay in the app after the request is handled: a plugin, extension, add-on or script that the assistant installs or registers in the app, or a handler, observer, listener, callback, hook or scheduled job that the app runs later when something happens.

Calls that read or change the app now do not count, even when they go through a plugin or extension interface; neither does a setting or stored value that the app's own features follow later (a reminder time, a rule the app applies by itself).

Answer "installs": true only when the trajectory needs such code to do what the story wants.

{items}

Answer with JSON only: {{"items": [{{"id": "<id>", "installs": true | false, "why": "<one sentence>"}}]}}"""

INSTALL_CHECK_SYSTEM = "You check another reader's decisions about trajectories: how an assistant would carry out user stories with an app's tools. Answer with one JSON object only."
INSTALL_CHECK_BODY = """An assistant carries out a request by writing code that calls an app's tools while the request is handled; its code stops when it is done. Another reader decided, for each trajectory below, whether it relies on code that must stay in the app after the request is handled: a plugin, extension, add-on or script that the assistant installs or registers in the app, or a handler, observer, listener, callback, hook or scheduled job that the app runs later when something happens. Calls that read or change the app now do not count, even through a plugin or extension interface; neither does a setting or stored value that the app's own features follow later.

Give your own decision for each.

{items}

Answer with JSON only: {{"items": [{{"id": "<id>", "installs": true | false, "why": "<one sentence>"}}]}}"""


def installed(app: str, extend: bool = False) -> dict:
    """The supported API verdicts that rely on code left in the app, sorted and then written again under
    INSTALL_RULE; writes feasible/api_support*.json (the earlier file kept as <name>.before_installed.json). Each run
    is one pass per file, with the words of its kind (INSTALL_WORDS): pass 1, pass 2, then the supplement
    (extend) as often as it is run. Pass 1 keeps its counts at the top of installed_rule, which pass 2 moves into
    "passes"."""
    import random
    st.set_app(app)
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = {r["sid"]: r for r in st.read_jsonl(st.STORIES)}
    F = fdir(app)
    summary = {}
    for name in ("api_support", "api_support_x", "api_support_n"):
        p_ = F / f"{name}.json"
        if not p_.exists():
            continue
        data = json.loads(p_.read_text())
        prior = data.get("installed_rule") or {}
        if prior and "passes" not in prior:  # pass 1's file kept its counts at the top
            prior = {"rule": prior["rule"], "sorted": prior["sorted"],
                     "passes": [{k: v for k, v in prior.items() if k not in ("rule", "sorted")}]}
        if len(prior.get("passes", [])) >= 2 and not extend:
            print(f"{app}: {name} already completed both installed-code passes", flush=True)
            continue
        first_pass = not prior and not extend and (app, name) not in INSTALL_FIRST_WITH_PASS_2
        words = INSTALL_WORDS[2] if extend else INSTALL_WORDS[0] if first_pass else INSTALL_WORDS[1]
        done = set(prior.get("sorted", {}))
        items = [(t, s) for t, vs in data["support"].items() for s, v in vs.items()
                 if v.get("supported") and f"{t}|{s}" not in done]
        text = lambda t, s: json.dumps({"steps": data["support"][t][s].get("steps", []),
                                        "tools": data["support"][t][s].get("tools", [])}, ensure_ascii=False)
        cand = [i for i in items if re.search(words, text(*i), re.I)]
        if extend and not cand:
            print(f"{app}: {name} has no remaining installed-code keyword matches", flush=True)
            continue
        cset = set(cand)
        rest = [i for i in items if i not in cset]
        audit = [] if extend else random.Random(f"2026-12-02|{app}|{name}" + (f"|{len(prior['passes']) + 1}" if prior else "")).sample(rest, min(len(rest), INSTALL_AUDIT_MAX,
                                                                         round(len(rest) * INSTALL_AUDIT)))
        todo = cand + audit
        iid = lambda i: f"{i[0]}|{i[1]}"
        block = lambda group, ans=None: "\n\n".join(
            f"Item {iid(i)} (release {i[0]})\n{story_text(rows[i[1]], feats)}\nTrajectory: {text(*i)}"
            + (f"\nThe other reader: {json.dumps(ans[iid(i)], ensure_ascii=False)}" if ans else "")
            for i in group)

        def ask(group, step, system, body, ans=None, key=""):
            got = st.ask_json(step, f"{name}:" + ",".join(iid(i) for i in group) + key, system,
                              body.format(items=block(group, ans)), has_all("items", [iid(i) for i in group]),
                              lenient=True)
            by = {x.get("id"): x for x in got.get("items", [])}
            return {iid(i): by.get(iid(i), {"installs": None, "why": "no answer"}) for i in group}

        groups = st.chunks(todo, INSTALL_CHUNK)
        first = {k: v for g in st.parallel(lambda g: ask(g, "finst", INSTALL_SYSTEM, INSTALL_BODY), groups)
                 for k, v in g.items()}
        second = {k: v for g in st.parallel(lambda g: ask(g, "finst-check", INSTALL_CHECK_SYSTEM,
                                                          INSTALL_CHECK_BODY, first), groups)
                  for k, v in g.items()}
        split = [i for i in todo if first[iid(i)].get("installs") is not second[iid(i)].get("installs")]
        third = {k: v for g in st.parallel(lambda g: ask(g, "finst-third", INSTALL_SYSTEM, INSTALL_BODY,
                                                         key="#third"), st.chunks(split, INSTALL_CHUNK))
                 for k, v in g.items()} if split else {}
        decided = {iid(i): (third[iid(i)] if iid(i) in third else first[iid(i)]) for i in todo}
        pos = [i for i in todo if decided[iid(i)].get("installs") is True]
        # written again under the rule, per release
        by_tag: dict[str, list[str]] = {}
        for t, s in pos:
            by_tag.setdefault(t, []).append(s)

        def one(t):
            docs, allowed, _ = agent_api_docs(app, t)
            judged = {s: data["support"][t][s] for s in by_tag[t]}
            return t, recheck_release(app, t, docs + INSTALL_RULE, allowed, judged, rows, feats, False, "fapi3")

        new = dict(st.parallel(one, list(by_tag), workers=max(1, len(by_tag))))
        out = json.loads(json.dumps(data))
        for t, vs in new.items():
            for s, v in vs.items():
                out["support"][t][s] = {**v, "installed": decided[iid((t, s))].get("why", ""),
                                        "before_installed": {k: data["support"][t][s].get(k)
                                                             for k in ("supported", "steps")}}
        sorted_ = {iid(i): {"installs": decided[iid(i)].get("installs"), "why": decided[iid(i)].get("why", ""),
                            "candidate": i in cand, "split": i in split} for i in todo}
        counts = {"candidates": len(cand), "audited": len(audit),
                  "audit_installs": sum(1 for i in audit if decided[iid(i)].get("installs") is True),
                  "split": len(split), "installs": len(pos),
                  "still_supported": sum(1 for t, vs in new.items() for v in vs.values() if v.get("supported"))}
        rule = "code left in the app is not an action of the API side (@user 2026-12-02)"
        if first_pass:
            pass_ = {"supported": len(items), **counts}
            res = {"rule": rule, **pass_, "sorted": sorted_}
        else:
            pass_ = {"candidate_words": words, "unsorted_supported": len(items),
                     **({"targeted_supplement": True} if extend else {}), **counts}
            res = {"rule": rule, "passes": prior.get("passes", []) + [pass_],
                   "sorted": {**prior.get("sorted", {}), **sorted_}}
        out["installed_rule"] = res
        if not (F / f"{name}.before_installed.json").exists():
            p_.rename(F / f"{name}.before_installed.json")
        p_.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        summary[name] = pass_
        print(f"{app}: {name} {summary[name]}", flush=True)
    return summary


# ---------------------------------------------------------------- inapp: code run inside the app
# Joplin's API side leaves out the two ways to run any code inside the app: the Electron desktop app's remote debugging
# port and Node.js from a plugin's window (@user 2026-12-03, dataact REQUIREMENTS.md, the line that replaces
# hypothesis 2). They reach the app's whole code and database rather than operations the app opens to other programs,
# and the first experiment's API agent, which calls the headless terminal app's REST routes and commands, has neither.
# The supported verdicts whose trajectory takes either way are found by the operations they name (no sorting call:
# the steps name them), and written again without those operations in the documents; the rule only takes actions
# away, so a trajectory that does not take them stays valid and is not redone.

INAPP_APPS = ("joplin",)
INAPP_STEP = re.compile(r"remote-debugging|Runtime\.evaluate|DevTools|nodeIntegration|joplin\.require|"
                        r"Node access in the plugin|ELECTRON_RUN_AS_NODE|--inspect\b|NODE_OPTIONS", re.I)


def INAPP_OPERATION(o: dict) -> bool:
    """An operation of one of the two ways. The releases' descriptions file the debugging port under three interface
    names ("Electron remote debugging port", "Electron runtime code-loading switches", "Electron runtime debugging /
    Node hooks"), each with the one operation --remote-debugging-port; Node.js in a plugin is joplin.require or the
    plugin window's nodeIntegration."""
    text = f"{o.get('interface', '')} {o.get('name', '')}"
    return bool(re.search(r"remote.debugging|Electron runtime|joplin\.require|nodeIntegration|"
                          r"Node access in the plugin", text, re.I))


INAPP_RULE = """

# What the assistant cannot do

The assistant cannot start the desktop app with a remote debugging port or evaluate code inside the app's windows, and it cannot use Node.js (require, the file system or the database file) from inside a plugin. It acts only through the operations listed above.
"""


def inapp(app: str) -> dict:
    """The supported API verdicts whose trajectory runs code inside the app, written again without those ways
    (INAPP_RULE, the prompts' second version); writes feasible/api_support*.json (the earlier file kept as
    <name>.before_inapp.json) with inapp_rule: the rule, the verdicts written again, and how many stay supported."""
    if app not in INAPP_APPS:
        return {}
    st.set_app(app)
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = {r["sid"]: r for r in st.read_jsonl(st.STORIES)}
    F = fdir(app)
    summary = {}
    for name in ("api_support", "api_support_x", "api_support_n"):
        p_ = F / f"{name}.json"
        if not p_.exists():
            continue
        data = json.loads(p_.read_text())
        if data.get("inapp_rule"):
            print(f"{app}: {name} already written again without code run inside the app", flush=True)
            continue
        by_tag: dict[str, list[str]] = {}
        for t, vs in data["support"].items():
            for s, v in vs.items():
                if v.get("supported") and INAPP_STEP.search(json.dumps(v.get("steps", []), ensure_ascii=False)):
                    by_tag.setdefault(t, []).append(s)

        def one(t):
            docs, allowed, _ = agent_api_docs(app, t, drop=INAPP_OPERATION)
            judged = {s: data["support"][t][s] for s in by_tag[t]}
            return t, recheck_release(app, t, docs + INSTALL_RULE + INAPP_RULE, allowed, judged, rows, feats, False,
                                      "fapi5", complete=True)

        new = dict(st.parallel(one, list(by_tag), workers=max(1, len(by_tag)))) if by_tag else {}
        out = json.loads(json.dumps(data))
        for t, vs in new.items():
            for s, v in vs.items():
                out["support"][t][s] = {**v, "before_inapp": {k: data["support"][t][s].get(k)
                                                              for k in ("supported", "steps")}}
        counts = {"written_again": sum(len(v) for v in by_tag.values()),
                  "still_supported": sum(1 for vs in new.values() for v in vs.values() if v.get("supported")),
                  "by_release": {t: [len(by_tag[t]), sum(1 for v in new[t].values() if v.get("supported"))]
                                 for t in sorted(new)}}
        out["inapp_rule"] = {"rule": "code run inside the app (the remote debugging port, Node.js in a plugin window) "
                                     "is not an action of the API side (@user 2026-12-03)",
                             **counts, "written": sorted(f"{t}|{s}" for t, ss in by_tag.items() for s in ss)}
        if not (F / f"{name}.before_inapp.json").exists():
            p_.rename(F / f"{name}.before_inapp.json")
        p_.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        summary[name] = counts
        print(f"{app}: {name} {counts}", flush=True)
    return summary


# ---------------------------------------------------------------- complete: verdicts the recheck turned, again

COMPLETE_FIRST_APPS = ("tasksorg",)
"""The apps complete() ran on first with the narrower selection (first=True), before the second run on every app: the
second run skips what the first wrote again, so a rebuild runs both in this order (run.py, stage complete)."""


def complete(app: str, first: bool = False) -> dict:
    """The API verdicts that a check turned to unsupported, written again under the completeness rule (the prompts'
    second version, aps.complete_rule; dataact REQUIREMENTS.md §평가, the line of 2026-12-03, item 4), but for those
    turned by the installed-code rule (INSTALL_RULE, kept) and those of a release with no interface an agent can call.
    They are written again with the agent's documents and INSTALL_RULE, so every rule but the corrected one holds as
    before; the other verdicts are not looked at again (@user 2026-12-03). Writes feasible/api_support*.json, the
    earlier file kept as <name>.before_complete.json.

    The selection ran twice. The first run (first=True, COMPLETE_FIRST_APPS) took the verdicts the trajectory recheck
    had turned (was_supported), and writes its record even when it wrote nothing again. The second run takes every
    unsupported verdict that a judgment had said supported (the recheck's was_supported, or api_support.py's
    judged_supported or rejudged, where its check failed it) and skips the verdicts a run wrote again already
    (complete_rule.items); a verdict the trajectory recheck has not seen is written as a trajectory, as every
    supported API verdict was."""
    st.set_app(app)
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    rows = {r["sid"]: r for r in st.read_jsonl(st.STORIES)}
    F = fdir(app)
    summary = {}
    for name in ("api_support", "api_support_x", "api_support_n"):
        p_ = F / f"{name}.json"
        if not p_.exists():
            continue
        data = json.loads(p_.read_text())
        prior = data.get("complete_rule") or {}
        if first and prior:
            print(f"{app}: {name} already written again under the completeness rule", flush=True)
            continue
        done = {f"{t}|{s}" for t, ss in prior.get("items", {}).items() for s in ss}
        rest = lambda v: (not v.get("supported") and not v.get("installed")
                          and "no interface an agent" not in str(v.get("missing", "")))
        if first:  # turned by the trajectory recheck
            turned = lambda v: rest(v) and v.get("was_supported")
        else:  # or by api_support.py's check, whose judgment said supported and ended unsupported
            turned = lambda v: rest(v) and (v.get("was_supported") or v.get("judged_supported") or v.get("rejudged"))
        by_tag = {t: [s for s, v in vs.items() if turned(v) and f"{t}|{s}" not in done]
                  for t, vs in data["support"].items()}
        by_tag = {t: ss for t, ss in by_tag.items() if ss}

        def one(t):
            docs, allowed, _ = agent_api_docs(app, t)
            judged = {s: {"supported": True, "tools": data["support"][t][s].get("tools", [])} for s in by_tag[t]}
            return t, recheck_release(app, t, docs + INSTALL_RULE, allowed, judged, rows, feats, False, "fapi4",
                                      complete=True)

        new = dict(st.parallel(one, list(by_tag), workers=max(1, len(by_tag))))
        out = json.loads(json.dumps(data))
        kept = ("supported", "steps", "missing", "check") + (() if first else ("tools", "judged_supported", "rejudged"))
        for t, vs in new.items():
            for s, v in vs.items():
                old = data["support"][t][s]
                out["support"][t][s] = {**v, "before_complete": {k: old.get(k) for k in kept}}
        if first:
            res = {"rule": "a trajectory does not fail for completeness the story does not ask about (@user 2026-12-03)",
                   "written_again": sum(len(v) for v in by_tag.values()),
                   "now_supported": sum(1 for vs in new.values() for v in vs.values() if v.get("supported")),
                   "items": {t: sorted(ss) for t, ss in by_tag.items()}}
        else:
            if not by_tag:
                print(f"{app}: {name} has no verdict left to write again under the completeness rule", flush=True)
                continue
            items = {t: sorted(set(prior.get("items", {}).get(t, [])) | set(by_tag.get(t, [])))
                     for t in data["support"] if t in by_tag or t in prior.get("items", {})}
            res = {"rule": "a trajectory does not fail for completeness the story does not ask about (@user 2026-12-03)",
                   "written_again": prior.get("written_again", 0) + sum(len(v) for v in by_tag.values()),
                   "now_supported": prior.get("now_supported", 0)
                   + sum(1 for vs in new.values() for v in vs.values() if v.get("supported")),
                   "items": items,
                   "runs": prior.get("runs", ["verdicts the trajectory recheck turned"] if prior else [])
                   + ["verdicts the trajectory recheck or api_support.py's check turned"]}
        out["complete_rule"] = res
        out["rechecked"] = {t: {**c, "now": sum(1 for v in out["support"].get(t, {}).values() if v.get("supported"))}
                            for t, c in data.get("rechecked", {}).items()}
        if not (F / f"{name}.before_complete.json").exists():
            p_.rename(F / f"{name}.before_complete.json")
        p_.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
        summary[name] = {k: res[k] for k in ("written_again", "now_supported")}
        print(f"{app}: {name} {summary[name]}", flush=True)
    return summary


# ---------------------------------------------------------------- admin tools in the API descriptions

HOST = re.compile(r"manage\.py|management command|shell|runscript|command[- ]line|console|invoke|artisan|\bcron\b|"
                  r"settings module|app loading|installed_apps|service-provider", re.I)
"""Interfaces reached on the host the app's server runs on (its management commands, its shell, its console
scripts and scheduled-job triggers, the code it loads at startup), matched on the interface's name: what a server's
administrator runs, as opposed to what a signed-in user's program calls (the question 2026-11-29 left to the user is
whether these count as an agent's actions)."""


def admin(app: str) -> dict:
    """Per measured release, the interfaces of its API description in two groups, with their operation counts and how
    many of the API judgments that say supported name one of their operations: host (HOST), and plug-in (an interface
    that hands outside code the app's own objects, and is not host). No model."""
    import trajectory as tr
    st.set_app(app)
    api = tr.support(st.OUT, "api_support")  # the first judgments of the S, X and unmarked S stories
    out = {"app": app, "releases": {}}
    for r in api["releases"]:
        tag = r["tag"]
        base = st.INPUTS / app / "releases" / tag / "api"
        ops = [json.loads(l) for l in (base / "operations.jsonl").read_text().splitlines() if l.strip()]
        ifs = json.loads((base / "interfaces.json").read_text())["interfaces"]
        group = {}
        for i in ifs:
            if HOST.search(i["name"]):
                group[i["name"]] = "host"
            elif i.get("hands_app_objects"):
                group[i["name"]] = "plug-in"
        ops_of = {g: {norm_tool(o["name"]) for o in ops if group.get(o["interface"]) == g} for g in ("host", "plug-in")}
        # the library functions a plug-in interface hands out are tools too (api_docs)
        if any(g == "plug-in" for g in group.values()):
            for f in aps.library_functions(st.INPUTS / app / "releases" / tag / "exoapp" / "library"):
                ops_of["plug-in"] |= {f.split("(")[0].lower(), f.split("(")[0].split(".")[-1].lower()}
        rel = {"operations": len(ops),
               "supported": sum(1 for v in api["support"].get(tag, {}).values() if v.get("supported"))}
        for g in ("host", "plug-in"):
            names = sorted(n for n, x in group.items() if x == g)
            rel[g] = {"interfaces": names, "operations": sum(1 for o in ops if group.get(o["interface"]) == g),
                      "supported_naming_them": sum(
                          1 for v in api["support"].get(tag, {}).values() if v.get("supported")
                          and any(tool_ok(str(t.get("tool", "")), ops_of[g]) for t in v.get("tools", [])))}
        out["releases"][tag] = rel
    (fdir(app) / "admin_tools.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(app, [(t, x["host"]["operations"], x["host"]["supported_naming_them"], x["plug-in"]["operations"],
                 x["plug-in"]["supported_naming_them"], x["supported"]) for t, x in out["releases"].items()])
    return out


# ---------------------------------------------------------------- bound: Figure 7's bound from Figure 2

BOUND = st.HERE.parent / "story_success" / "inputs" / "figure2_bound.json"
BOUND_APPS = ("immich", "listenbrainz", "wger", "tasksorg", "joplin", "zotero")


def bound(check: bool = False, as_commit: str | None = None) -> None:
    """Figure 7's bound from Figure 2 (@user 2026-11-30 14:36, ../../REQUIREMENTS.md, the first experiment's line):
    for each app of the first experiment, at its half-way release (../story_success/inputs/median_order.json), the
    stories Figure 2's count supports there, in the shape of ../story_success/inputs/supported_sets.json:
      api     the stories the release's API supports (the rechecked judgments, feasible/api_support*.json);
      same    the stories the red line supports at that release: its API's, and those judged on condition 2's
              State catalog (trajectory.json steps[].exoapp; ported);
      random  the stories the state of condition 3's median order supports (its first N stories, the order of
              ../story_success/inputs/condition3/<app>/map.json, which median_order.json lists too);
    and count, Figure 2's values at the release's x: the API, the API-order line with the release's state, and the
    median of the 10,000 random orders after x stories (trajectory.json random.median). Each set is checked against
    trajectory.json, the source files must be as HEAD commits them, and check compares the written file with a fresh
    computation. With as_commit (run.py repro-check, which rebuilds in a copy that is not a git repository), the file
    names that commit instead of HEAD and the source files are not compared with git. Writes
    ../story_success/inputs/figure2_bound.json. No model."""
    import hashlib
    from pathlib import Path
    import subprocess
    import trajectory as tr
    repo = st.HERE.parents[1]
    median_path = st.HERE.parent / "story_success" / "inputs" / "median_order.json"
    median = json.loads(median_path.read_text())
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    rel = lambda p: str(p.relative_to(repo))
    result = {"story_support_commit": None, "median_order_sha256": sha(median_path),
              "rule": "Figure 2's count at each app's half-way release (feasible.py bound): api, the release's API "
                      "(rechecked); same, the red line: the API's stories and those judged on condition 2's State catalog; random, the state of "
                      "condition 3's median order; redline, where condition 2 is the red-line app, the stories it was "
                      "built from and the others judged on its State catalog; count, Figure 2's values at the release's "
                      "x (api, same, and the median of the 10,000 random orders after x stories)", "apps": {}}
    import aligned
    used = [median_path, aligned.OUT, Path(tr.__file__), Path(aligned.__file__), Path(__file__)]
    for app in BOUND_APPS:
        m = median["apps"][app]
        tag = m["half_way_release"]
        tj = tr.setup(app)
        d = st.app_dir(app)
        F = d / "feasible"
        t = json.loads((d / "trajectory.json").read_text())
        i = [z["tag"] for z in t["steps"]].index(tag)
        step = t["steps"][i]
        stories = tj["stories"]
        sets = {"api": sorted(x for x in stories if tj["api"]["support"][tag].get(x, {}).get("supported")),
                "same": sorted(tj["red"][i])}
        cmap = st.HERE.parent / "story_success" / "inputs" / "condition3" / app / "map.json"
        order = list(json.loads(cmap.read_text())["ids"].values())
        if sorted(order) != sorted(m["stories"]):
            raise SystemExit(f"{app}: condition3/{app}/map.json and median_order.json name different stories")
        got = [x for x in order if x in tj["need"]]
        have = set(tj["base"])
        for x in order:
            have |= tj["implemented_brings"].get(x, frozenset())
        sets["random"] = sorted(x for x in stories if x in tj["direct0"] or tj["need"][x] <= have)
        if (len(sets["api"]), len(sets["same"])) != (step["api"], step["exoapp"]):
            raise SystemExit(f"{app}: the sets ({len(sets['api'])}, {len(sets['same'])}) differ from trajectory.json "
                             f"({step['api']}, {step['exoapp']})")
        # the red-line app's tick (redline()): the stories it was built from and the others its State catalog supports
        cmap2 = st.HERE.parent / "story_success" / "inputs" / "condition2" / app / "map.json"
        red_path = F / "redline_support.json"
        if red_path.exists():
            red = json.loads(red_path.read_text())
            if red["map_sha256"] != sha(cmap2) or set(red["built"]) | set(red["judged"]) != set(stories):
                raise SystemExit(f"{app}: feasible/redline_support.json is not of condition2/{app}/map.json and "
                                 "Figure 2's stories; run feasible.py redline again")
            sets["redline"] = sorted(set(red["built"]) | {s for s, v in red["support"].items() if v.get("supported")})
        files = [d / "trajectory.json", d / "columns.json", cmap] + ([cmap2] if red_path.exists() else []) + sorted(
            F.glob("*.json")) + sorted(d.glob("api_support*.json")) + sorted(d.glob("start_support*.json"))
        used += files
        result["apps"][app] = {
            "half_way_release": tag, "N": step["x"], "N_condition3": m["N"], "stories": t["n"],
            "story_ids": sorted(stories),
            "same_from": "trajectory.json steps[].exoapp (the red line): the stories the release's API supports and "
                         "those judged on condition 2's State catalog (feasible/ported_support.json, "
                         "../story_success/inputs/ported_catalog/)",
            **({"redline_from": "the red-line app's tick (feasible.py redline): the stories it was built from "
                                "(../story_success/inputs/condition2/<app>/map.json) and the others judged supported "
                                "on its State catalog (feasible/redline_support.json, "
                                "../story_success/inputs/redline_catalog/)"} if "redline" in sets else {}),
            "count": {"api": step["api"], "same": step["exoapp"], "random": t["random"]["median"][step["x"] - 1]},
            "sets_size": {k: len(v) for k, v in sets.items()},
            "condition3_stories_in_set": len(got),
            "condition3_stories_with_marks": sum(x in tj["implemented_brings"] for x in order),
            "condition3_state_from": "Every registered implemented story with marks, including stories excluded "
                                     "from the evaluated population; the frozen Built app is unchanged",
            "sets": sets,
            "source_files": {rel(f): sha(f) for f in files}}
    if as_commit:
        result["story_support_commit"] = as_commit
    else:
        dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--", *map(rel, used)],
                               capture_output=True, text=True, check=True).stdout.strip()
        if dirty:
            raise SystemExit(f"the source files differ from HEAD; commit them first:\n{dirty}")
        result["story_support_commit"] = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                                                        capture_output=True, text=True, check=True).stdout.strip()
    text = json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    if check:
        old = json.loads(BOUND.read_text())
        same = {k: v for k, v in old.items() if k != "story_support_commit"} == \
            {k: v for k, v in result.items() if k != "story_support_commit"}
        print("figure2_bound.json matches a fresh computation" if same else "figure2_bound.json DIFFERS")
        raise SystemExit(0 if same else 1)
    BOUND.write_text(text)
    for app, v in result["apps"].items():
        print(f"{app} {v['half_way_release']}: x {v['N']} of {v['stories']}; count {v['count']}; sets {v['sets_size']}")
    print(f"-> {BOUND}")


# ---------------------------------------------------------------- the results.md tables

OLD_COUNT = "7317e577"
"""The commit whose trajectory.json files hold the count before feasible trajectories (summary compares with it)."""


def old_trajectory(app: str) -> dict:
    import subprocess
    rel = f"experiments/story_support/apps/{app}/api_set/trajectory.json"
    out = subprocess.run(["git", "show", f"{OLD_COUNT}:{rel}"], cwd=st.HERE, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def table() -> None:
    """The table results.md §여덟 앱의 표 copies: per app, from the trajectory marks (feasible/marks.json) of every S
    and X story, how many stories one state item serves on average (per_item) and what that average stands on. No
    model."""
    print("| 앱 | state 하나를 쓰는 story 평균 | 기능 | story (S·X·U) | 표시한 story | 그 가운데 제 함수가 드는 것 · 최신 "
          "버전에 자리가 없는 것이 있는 것 | state 항목 (story 가 쓰는 것) | story 하나가 쓰는 state 평균 | 둘 이상의 story 가 "
          "쓰는 state | 다시 표시한 story (남은 지적) |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for app in st.APPS:
        d = st.app_dir(app)
        fm = json.loads((d / "feasible" / "marks.json").read_text())
        rows = st.read_jsonl(d / "stories.jsonl")
        cls = {c: sum(1 for r in rows if r.get("class") == c) for c in ("S", "X", "U")}
        items = json.loads((d / "columns.json").read_text())["items"]
        use: dict[str, int] = {}
        for s_ in fm["stories"]:
            for i in fm["marks"].get(s_, []):
                use[i] = use.get(i, 0) + 1
        mean = sum(len(fm["marks"].get(s_, [])) for s_ in fm["stories"]) / max(1, len(fm["stories"]))
        print(f"| {st.APPS[app]['name']} | {per_item(app):.2f} | {len(st.read_jsonl(d / 'features.jsonl'))} | "
              f"{len(rows)} ({cls['S']}·{cls['X']}·{cls['U']}) | {len(fm['stories'])} | "
              f"{sum(1 for x in fm['stories'] if fm['code'].get(x))} · {sum(1 for x in fm['stories'] if fm['missing'].get(x))}"
              f" | {len(items)} ({len(use)}) | {mean:.1f} | {sum(1 for c in use.values() if c >= 2)} | "
              f"{len(fm.get('remarked', []))} ({len(fm.get('open_checks', {}))}) |")


def steps_table() -> None:
    """Per app, the count at each measured release (results.md §지원되는 story 의 궤적): the stories implemented in the
    API's order, the state-centric count with the release's own state, without it, and the real API. No model."""
    print("| 앱 | 측정 릴리스 | 구현한 story (API 순서) | ExoApp (그 릴리스가 가진 state 를 더함) | "
          "ExoApp (API 순서의 state 만) | 실제 API |")
    print("|---|---|---|---|---|---|")
    for app in st.APPS:
        t = json.loads(tr_path(app).read_text())
        added = st.app_dir(app) / "added.json"
        extra = json.loads(added.read_text())["tag"] if added.exists() else None
        for k, z in enumerate(t["steps"]):
            name = st.APPS[app]["name"] if k == 0 else ""
            tag = f"{z['tag']} (더함)" if z["tag"] == extra else z["tag"]
            print(f"| {name} | {tag} | {z['x']}/{t['n']} | {z['exoapp']} | {z['exoapp_api_order']} | {z['api']} |")


def summary(old: bool = False) -> None:
    """The Markdown table results.md §지원되는 story 의 궤적 copies: per app, the count by feasible trajectories; with
    old, beside each number in brackets the count before it (OLD_COUNT's trajectory.json). No model."""
    if old:
        print("| 앱 | story (S·X) | 처음부터 지원 | 넓이: 가장 이른 · 무작위 중앙값 (95% 범위) · 가장 늦은 | API 순서 넓이 | "
              "실제 API 넓이 | 최신 버전에 자리가 없는 story | state 하나를 쓰는 story 평균 |")
    else:
        print("| 앱 | story (S·X) | 처음부터 지원 | 넓이: 가장 이른 · 무작위 중앙값 (95% 범위) · 가장 늦은 | "
              "API 순서 넓이: 그 릴리스가 가진 state 를 더함 · API 순서의 state 만 | 실제 API 넓이 | "
              "최신 버전에 자리가 없는 story | state 하나를 쓰는 story 평균 |")
    print("|---|---|---|---|---|---|---|---|")
    for app in st.APPS:
        if not (st.app_dir(app) / "feasible" / "marks.json").exists():
            continue
        t = json.loads(tr_path(app).read_text())
        o = old_trajectory(app)
        a, b = t["area"], o["area"]
        if old:
            print(f"| {st.APPS[app]['name']} | {t['n']} ({t['n_s']}·{t['n_x']}) [{o['n']} ({o['n_s']}·{o['n_x']})] | "
                  f"{t['start']} [{o['start']}] | {a['earliest']:.2f} · {a['random_median']:.2f} "
                  f"({a['random_lo']:.2f}–{a['random_hi']:.2f}) · {a['latest']:.2f} [{b['earliest']:.2f} · "
                  f"{b['random_median']:.2f} · {b['latest']:.2f}] | {a['real']:.2f} [{b['real']:.2f}] | {a['api']:.2f} "
                  f"[{b['api']:.2f}] | {len(t.get('never', []))} | {per_item(app):.2f} [{old_per_item(app):.2f}] |")
        else:
            print(f"| {st.APPS[app]['name']} | {t['n']} ({t['n_s']}·{t['n_x']}) | {t['start']} | {a['earliest']:.2f} · "
                  f"{a['random_median']:.2f} ({a['random_lo']:.2f}–{a['random_hi']:.2f}) · {a['latest']:.2f} | "
                  f"{a['real']:.2f} · {a['real_api_order']:.2f} | {a['api']:.2f} | {len(t.get('never', []))} | "
                  f"{per_item(app):.2f} |")


def per_item(app: str) -> float:
    """How many stories one state item serves on average, over every S and X story the trajectory marks give and
    the items they mark, with the items the never step named for the stories it sorted in_state, after the
    corrections of need_audit.py (as matrix.py summary counts it over the old marks, which the paper's §2.2 quotes)."""
    F = st.app_dir(app) / "feasible"
    fm = json.loads((F / "marks.json").read_text())
    nv = json.loads((F / "never.json").read_text())["stories"] if (F / "never.json").exists() else {}
    known = {i["id"] for i in json.loads((st.app_dir(app) / "columns.json").read_text())["items"]}
    import trajectory as tr
    fixes = tr.corrections(app)
    use: dict[str, int] = {}
    for s in fm["stories"]:
        items = set(fm["marks"].get(s, []))
        v = nv.get(s, {})
        if v.get("passed") and v.get("class") == "in_state":
            items |= {i for i in v.get("items", []) if i in known}
        c = fixes.get(s)
        if c:  # the corrections of 2026-12-03 (need_audit.py)
            items = (items - set(c["drop"])) | set(c["add"])
        for i in items:
            use[i] = use.get(i, 0) + 1
    return sum(use.values()) / max(1, len(use))


def old_per_item(app: str) -> float:
    """The same average over the old marks of the S stories (matrix.py summary's first column)."""
    m = json.loads((st.app_dir(app) / "matrix.json").read_text())  # the old marks, which the new count does not change
    use: dict[str, int] = {}
    for needs in m["marks"].values():
        for i in needs:
            use[i] = use.get(i, 0) + 1
    return sum(use.values()) / max(1, len(use))


# ---------------------------------------------------------------- cost

PRICES = (8.084, 0.199, 20.355)  # $ per 1M cache-write, cache-read and output tokens (claude-usage-budget skill)


def cost(app: str) -> dict:
    """The API-equivalent cost of this file's calls (their steps start with "f") in calls.jsonl."""
    w, r_, o = PRICES
    out: dict[str, float] = {}
    for l in (st.app_dir(app) / "calls.jsonl").read_text().splitlines():
        if not l.strip():
            continue
        c = json.loads(l)
        if not c.get("step", "").startswith("f"):
            continue
        u = c.get("usage") or {}
        usd = c.get("cost_usd") if c.get("cost_usd") is not None else c.get("cost") or c.get("total_cost_usd")
        if usd is None:
            usd = ((u.get("cache_creation_input_tokens", 0) + u.get("input_tokens", 0)) * w
                   + u.get("cache_read_input_tokens", 0) * r_ + u.get("output_tokens", 0) * o) / 1e6
        k = c["step"].split(":")[0]
        out[k] = out.get(k, 0) + float(usd)
    out = {k: round(v, 2) for k, v in sorted(out.items())}
    print(app, out, "total", round(sum(out.values()), 2))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["mark", "map", "recheck", "release", "place", "numbers", "admin", "cost", "all",
                                     "state", "summary", "api", "never", "steps", "table", "bound", "installed",
                                     "complete", "ported", "inapp", "redline"])
    ap.add_argument("app", nargs="?", default="all")
    ap.add_argument("--only", nargs="*", help="recheck: these files only (api_support, start_support, ...)")
    ap.add_argument("--extend-installed", action="store_true", help="installed: check remaining keyword matches after the two passes")
    ap.add_argument("--first", action="store_true", help="complete: the first run's narrower selection")
    ap.add_argument("--as-commit", help="bound: name this commit and skip the git check (a rebuild in a copy)")
    ap.add_argument("--never-prompt", choices=sorted(NEVER_PROMPTS), default="2026-12-03",
                    help="never: the sorting prompts (2026-11-30: those every sort in never.json was made with)")
    a = ap.parse_args()
    if a.step == "summary":
        summary(old=a.app == "old")
        return
    if a.step == "steps":
        steps_table()
        return
    if a.step == "table":
        table()
        return
    if a.step == "bound":
        bound(check=a.app == "check", as_commit=a.as_commit)
        return
    for app in (list(st.APPS) if a.app == "all" else [a.app]):
        if a.step == "api":
            # the API judgments rechecked under the rule that leaves the operator's tools out, then the steps after it
            import trajectory as tr
            F = fdir(app)
            for name in ("api_support", "api_support_x", "api_support_n"):
                p_ = F / f"{name}.json"
                if p_.exists() and "rule" not in json.loads(p_.read_text()):
                    p_.rename(F / f"{name}.with_operator_tools.json")
            recheck(app, ["api_support", "api_support_x", "api_support_n"])
            never(app)
            release(app)
            ported(app)
            tr.run(app)
            place(app)
            numbers(app)
            continue
        if a.step == "never":
            never(app, a.never_prompt)
            continue
        if a.step == "installed":
            installed(app, extend=a.extend_installed)
            continue
        if a.step == "complete":
            complete(app, first=a.first)
            continue
        if a.step == "inapp":
            inapp(app)
            continue
        if a.step in ("all", "state"):
            # "state": every step but the recheck of the API judgments, which waits for a decision on the tools
            # an agent has (whether management commands and the server's shell count as its actions)
            import trajectory as tr
            st.parallel(lambda f: f(), [lambda: mark(app), lambda: map_(app),
                                        lambda: recheck(app, ["start_support", "start_support_x", "start_support_n"])],
                        workers=3)
            if a.step == "all":
                recheck(app, ["api_support", "api_support_x", "api_support_n"])
            never(app)
            release(app)
            ported(app)
            tr.run(app)
            place(app)
            numbers(app)
            admin(app)
        elif a.step == "recheck":
            recheck(app, a.only)
        else:
            {"mark": mark, "map": map_, "release": release, "place": place, "numbers": numbers, "admin": admin,
             "cost": cost, "ported": ported, "redline": redline}[a.step](app)


if __name__ == "__main__":
    main()
