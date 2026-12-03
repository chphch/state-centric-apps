"""Which S stories each measured release's API supports (../README.md, 지원되는 story 의 궤적).

    python3 api_support.py <app>                      # <app> may be "all"
    python3 api_support.py <app> --way exoapp-first   # the first measured release ported to ExoApp, judged the same way
    python3 api_support.py <app> --cls X              # the X stories instead (api_support_x.json, start_support_x.json)
    python3 api_support.py <app> --cls N              # the S stories the cells left without a mark (api_support_n.json)
    python3 api_support.py <app> --way exoapp-first --state-only   # judge again for the agent that only writes state
    python3 api_support.py <app> --way exoapp-release   # every later measured release ported to ExoApp (release_support)

For each measured release (../inputs/<app>/versions.json, with the one add_release.py added: stories.measured()), a
call sees that release's API as described from its code (../inputs/<app>/releases/<tag>/api/), and the S stories
that mark some state; it answers per
story whether an assistant signed in as the user can do what the story wants with those operations alone, and with
which. A call that did not answer checks each answer against the same documents; a story that fails the check is
judged once more with the reason and checked once more, and one that still fails counts as not supported. A release
that opens no operation supports no story, with no call.

The API documents are the operations of each interface, then the minimal library's functions when an interface hands
outside code the app's own objects (../inputs/<app>/releases/<tag>/exoapp/library/); the commit each release
records is the one its copy came from (../inputs/<app>/origin.json).
Every answer is kept in ../apps/<app>/cache/ and each call's meta in calls.jsonl (stories.ask). Writes
../apps/<app>/api_support.json. Standard library only.
"""
from __future__ import annotations

import argparse
import ast
import json

import stories as st

CHUNK = 10
RELEASE_NOT_JUDGED = {"listenbrainz", "immich", "tasksorg"}
"""The apps whose later releases on ExoApp this file never judged (its run stopped at a usage limit, 2026-11-24): the
count that judges by feasible trajectories judges those releases instead (feasible.py release)."""


def library_functions(folder) -> list[str]:
    """Each public function of the minimal library in folder: its signature and docstring."""
    out = []
    for path in sorted(folder.glob("*.py")):
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                doc = (ast.get_docstring(node) or "").strip()
                out.append(f"{path.stem}.{node.name}({ast.unparse(node.args)})" + (f"\n    {doc}" if doc else ""))
    return out


def api_docs(app: str, tag: str) -> tuple[str, int, str]:
    """The release's API documents, its number of operations, and the commit they were copied from."""
    base = st.INPUTS / app / "releases" / tag
    commit = st.origin(app)[f"releases/{tag}/api"]["commit"]
    ops = [json.loads(l) for l in (base / "api" / "operations.jsonl").read_text().splitlines() if l.strip()]
    interfaces = json.loads((base / "api" / "interfaces.json").read_text())["interfaces"]
    if not ops:
        return "## Tools\n\nNone: this release opens no operation to other programs.\n", 0, commit
    parts = ["## Tools"]
    by_if: dict[str, list[dict]] = {}
    for o in ops:
        by_if.setdefault(o["interface"], []).append(o)
    reach = {i["name"]: i.get("how_to_call", "") for i in interfaces}
    for name, its in by_if.items():
        parts.append(f"\n### {name}" + (f"\n\nReached by: {reach[name]}" if reach.get(name) else ""))
        for o in its:
            parts.append(f"\n- **{o['name']}**\n  - how to call: {o.get('how', '')}\n  - takes: {o.get('arguments', '')}"
                         f"\n  - returns: {o.get('returns', '')}\n  - reads or writes: {o.get('reaches', '')}"
                         f"\n  - rows: {o.get('rows', '')}")
    handing = [i for i in interfaces if i.get("hands_app_objects")]
    if handing:
        funcs = library_functions(base / "exoapp" / "library")
        parts.append(f"\n## The app's own functions\n\n{', '.join(i['name'] for i in handing)} hands outside code the "
                     "app's own objects, so outside code can call what the app calls:\n\n"
                     + "\n".join(f"- {f}" for f in funcs) + "\n")
    return "\n".join(parts), len(ops), commit


SETTING = """# The setting

An assistant does what its user wants by writing code that calls the tools above: it can call them as many times as it needs, read what each call returns, and filter, combine and compute over the returned values in code before the next call. It is signed in as the user, on the user's device. It knows only the documents above and what the calls return.

A user story below says what a user of {name}, {about}, wants to do with their own data in the app. A story is supported when the assistant can do all of what it wants, every value it must read and every change it must leave, with these tools alone. What the app does by itself from its stored values (sending a reminder at the time stored for it, playing the song chosen) needs no tool: only the stored values it follows must be read or changed through a tool. A story is not supported when a value it needs cannot be read, or a change it needs cannot be made, through the tools: the tool is missing, it reaches only some of the records the story needs, or it takes a value only as a filter."""

JUDGE_SYSTEM = """You judge, from an app's API documents only, which user stories an assistant can carry out with that API. Answer with one JSON object only.

# The app's documents and tools

{docs}

""" + SETTING + """

# What to do

For each story, say whether it is supported. If it is, name the tools the assistant calls, and for each what it reads or changes for the story. If it is not, say which value or change the tools do not give. Every tool you name must be in the documents above; do not use an endpoint, argument or value that the documents do not give, even if you know the app."""

CHECK_SYSTEM = """You check, strictly against an app's API documents, another reader's judgments of which user stories an assistant can carry out with that API. Answer with one JSON object only.

# The app's documents and tools

{docs}

""" + SETTING + """

# What to check

For each story and judgment:
1. If it says supported: every tool it names is in the documents and does what the judgment says it does; together they read every value and leave every change the story needs, for all the records it needs.
2. If it says not supported: what it says is missing is really not given by any tool in the documents."""

COMPLETE_RULE = """
The records a story needs are the ones its words cover. A trajectory does not fail for leaving out records the story does not ask about: rows a tool hides by a filter or default the story does not mention (for example tasks hidden until a later start date, when the story asks for the open tasks), or rows past a fixed number one call returns, unless the story asks for more rows than that. It fails only when it cannot read or change something the story itself asks for."""
"""Added 2026-12-03 (dataact REQUIREMENTS.md §평가, that day's line, item 4): the checks had turned API verdicts to
unsupported for completeness the story does not ask about (Tasks.org's open-tasks story, request U1-077). It is a
second version of the check and trajectory prompts, not a change to the first: every judgment made before 2026-12-03
keeps the prompt it was made with, so its saved answer is found again (stories.ask keys answers by the prompt).
complete_rule() appends it; the calls that carry it are feasible.py complete's and those of feasible.py release made
for the corrected count (2026-12-03)."""


def complete_rule(system: str) -> str:
    """A check or trajectory system prompt in its second version, with COMPLETE_RULE after it."""
    return system + "\n" + COMPLETE_RULE

JUDGE_TAIL = """Stories:

{stories}

Answer with JSON only: {{"stories": [{{"sid": "<story id>", "supported": true | false, "tools": [{{"tool": "<tool name>", "for": "<what it reads or changes for this story>"}}], "missing": "<what the tools do not give, if supported is false>"}}]}}"""

CHECK_TAIL = """Stories and judgments:

{stories}

Answer with JSON only: {{"checks": [{{"sid": "<story id>", "pass": true | false, "reason": "<one or two sentences, pointing at the documents; empty if it passes>"}}]}}"""

RETRY = """

An earlier judgment of these stories failed a check; judge them again with the reason in mind:

{notes}"""


STATE_ONLY_TOOLS = (
    "## Tools\n\n- apis.sql.execute(statement): runs one SQL statement on the app's state as the state schema below "
    "describes it, and returns its rows or what it changed.\n- the functions that the state schema's App code "
    "section names, reached through apis.sql.execute: a function that only computes or reads, and changes nothing "
    "outside the database, is called inside a statement, as a built-in SQL function is; a function that changes "
    "something outside the database runs when a statement writes a row to a table of its own that holds the "
    "function's arguments, and it writes its result back into that row, which a later statement reads.\n\n")
"""The tools of the design in which the agent only reads and writes state: the first judgment's tools word for word,
but for how the App code functions are reached (dataact REQUIREMENTS.md, the line on the minimal code library)."""


def exoapp_docs(app: str, tag: str, state_only: bool = False) -> tuple[str, int, str]:
    """The release's ExoApp documents as the ExoApp agent gets them (the tools, then the state schema of that release
    ported to ExoApp, ../inputs/<app>/releases/<tag>/exoapp/state_schema/), its number of state items, and the
    commit the copy came from. state_only: the tools of the design in which the agent only reads and writes state
    (dataact REQUIREMENTS.md, the line on the minimal code library, 2026-11-23): apis.sql.execute alone, the App code
    functions called inside statements or run on a row written to their own table (STATE_ONLY_TOOLS)."""
    rel = f"releases/{tag}/exoapp/state_schema/{tag}.md"
    commit = st.origin(app)[rel]["commit"]
    schema = (st.INPUTS / app / rel).read_text()
    import matrix as mx
    tools = STATE_ONLY_TOOLS if state_only else (
        "## Tools\n\n- apis.sql.execute(statement): runs one SQL statement on the app's state as the state schema "
        "below describes it, and returns its rows or what it changed.\n- the minimal library's functions that "
        "the state schema's App code section names.\n\n")
    docs = tools + "## The state schema\n\n" + schema
    return docs, len(mx.parse(schema)[0]), commit


def exoapp_prompt(text: str) -> str:
    """The API judging prompts, with "API" taken out, for judging the ExoApp documents of a release."""
    return (text.replace("from an app's API documents only, which user stories an assistant can carry out with that "
                         "API", "from an app's documents only, which user stories an assistant can carry out with its "
                         "tools")
            .replace("strictly against an app's API documents, another reader's judgments of which user stories an "
                     "assistant can carry out with that API", "strictly against an app's documents, another reader's "
                     "judgments of which user stories an assistant can carry out with its tools"))


PAIRED_RUN = "\n\nThis judging run: 2026-11-23."
"""Added alike to the control and to the state-only judgment of run(state_only=True): the cache key covers the system
prompt (stories.ask), so both are judged anew, at the same time and by the same steps, and differ only in the tools."""


def run(app: str, way: str = "api", cls: str = "S", state_only: bool = False) -> None:
    """way "api": every measured release's API (api_support.json). way "exoapp-first": the first measured release
    ported to ExoApp, judged the same way, so that ExoApp's curves start where that release's state stands
    (start_support.json). way "exoapp-release": every later measured release ported to ExoApp
    (../inputs/<app>/releases/<tag>/exoapp/state_schema/, release_states.py), judged the same way with the tools of
    the design in which the agent only reads and writes state, for the stories of the trajectory that the state the
    API's order has added by then does not support (trajectory.setup), so that the API's order counts the state each
    release holds (release_support.json; each release records how many stories it judged).

    state_only (with way "exoapp-first"): the paired judgment for the design in which the agent only reads and writes
    state (../README.md, 지원되는 story 의 궤적). The stories that start_support judged supported with an App code
    function among their tools are judged twice more, alike but for the tools: once with the documents of the first
    judgment (the control) and once with the state-only tools (exoapp_docs, STATE_ONLY_TOOLS). Only these stories can
    change: the design takes no tool away from a story that did not use one and gives none to a story judged not
    supported. A story whose two new verdicts differ changes to the state-only verdict, which the design caused; every
    other story keeps its first verdict, since a difference between the first verdict and the control is the judging
    varying from run to run. Each entry records both new verdicts under paired, and the file records the stories
    judged, those whose control differs from the first verdict, those with a design effect and those that changed,
    under state_only."""
    name = ({"api": "api_support", "exoapp-first": "start_support", "exoapp-release": "release_support"}[way]
            + {"S": "", "X": "_x", "N": "_n"}[cls] + ".json")
    path = st.app_dir(app) / name
    tags = [v["tag"] for v in st.measured(app)]
    want = {"api": tags, "exoapp-first": tags[:1], "exoapp-release": tags[1:]}[way]
    old = None
    if state_only:
        assert way != "api", "--state-only judges the first release on ExoApp again"
        old = json.loads(path.read_text())
        if "state_only" in old:
            print(f"{app}: {name} was judged again for the state-only agent; skipped")
            return
    elif path.exists() and [r["tag"] for r in json.loads(path.read_text())["releases"]] == want:
        print(f"{app}: {name} exists; skipped")
        return  # a file that lacks a measured release (the one add_release.py added) is written again from the cache
    elif way == "exoapp-release" and app in RELEASE_NOT_JUDGED:
        print(f"{app}: {name} was not judged here; feasible.py release judges these releases")
        return
    st.set_app(app)
    spec = st.APPS[app]
    m = json.loads((st.OUT / "matrix.json").read_text())
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    # cls N: the S stories the cells left without a mark, which the first judgments left out (../README.md, feasible
    # 한 trajectory 로 판정); judged apart from the others, so that the others' chunks and cached answers stay as they are.
    rows = ([r for r in st.read_jsonl(st.STORIES) if r.get("class") == "S" and m["marks"].get(r["sid"])] if cls == "S"
            else [r for r in st.read_jsonl(st.STORIES) if r.get("class") == "S" and not m["marks"].get(r["sid"])]
            if cls == "N" else [r for r in st.read_jsonl(st.STORIES) if r.get("class") == "X"])
    story = lambda r: (f"Story {r['sid']}: {r['story']}\n(From the feature \"{feats[r['fid']]['title']}\": "
                       f"{feats[r['fid']]['user_can_now']})")
    vs = [v for v in st.measured(app) if v["tag"] in want]
    pre = {"api": "api", "exoapp-first": "start", "exoapp-release": "release"}[way]
    # way "exoapp-release": per later measured release, the stories of the trajectory that the state the API's order
    # has added by then does not support (trajectory.setup); a story it supports adds no state when judged again.
    to_judge: dict[str, set] = {}
    if way == "exoapp-release":
        import trajectory as tr
        tj = tr.setup(app)
        to_judge = {v["tag"]: {s for s in tj["stories"] if not tj["need"][s] <= tj["api_order"][i]}
                    for i, v in enumerate(tj["rels"])}
    if state_only:
        uses_code = lambda r: r.get("supported") and any(t.get("tool") != "apis.sql.execute" for t in r.get("tools", []))
        again = {s for s, r in old["support"][old["releases"][0]["tag"]].items() if uses_code(r)}
        rows = [r for r in rows if r["sid"] in again]
        if not rows:
            old["state_only"] = {"rejudged": [], "control_differs_from_first": [], "design_effect": [], "changed": []}
            path.write_text(json.dumps(old, ensure_ascii=False, indent=1) + "\n")
            print(f"{app}: no {cls} story used an App code function; {name} marked")
            return

    def valid(key: str, sids: list[str]):
        def check(ans) -> list[str]:
            got = {x.get("sid") for x in (ans or {}).get(key, [])}
            return [f"story {s} is missing" for s in sids if s not in got]
        return check

    def judge_release(tag: str, docs: str, pre: str, run_line: str = "", subset: list[dict] | None = None) -> dict:
        """Each row's verdict over docs (subset: only those rows): judge, check, judge again with the reason those that
        fail the check, check again; a story is supported when its last judgment says so and its check passes."""
        rows_ = rows if subset is None else subset
        jsys = JUDGE_SYSTEM.format(docs=docs, name=spec["name"], about=spec["about"])
        csys = CHECK_SYSTEM.format(docs=docs, name=spec["name"], about=spec["about"])
        if way != "api":
            jsys, csys = exoapp_prompt(jsys), exoapp_prompt(csys)
            assert "API" not in jsys.split("# The app's documents")[0] and "API" not in csys.split("# The app's documents")[0]
        jsys, csys = jsys + run_line, csys + run_line
        key = f"{tag}:"

        def judge(group: list[dict], notes: dict | None = None, step: str = pre + "-judge") -> dict:
            sids = [r["sid"] for r in group]
            body = JUDGE_TAIL.format(stories="\n\n".join(story(r) for r in group))
            if notes:
                body += RETRY.format(notes="\n\n".join(notes[s] for s in sids))
            ans = st.ask_json(step, key + ",".join(sids), jsys, body, valid("stories", sids), lenient=True)
            got = {x.get("sid"): x for x in ans.get("stories", [])}
            return {s: got.get(s, {"supported": False, "tools": [], "missing": "the judge gave no answer"})
                    for s in sids}

        def check(group: list[dict], judged: dict, step: str = pre + "-check") -> dict:
            sids = [r["sid"] for r in group]
            body = CHECK_TAIL.format(stories="\n\n".join(
                f"{story(r)}\nJudgment: {json.dumps(judged[r['sid']], ensure_ascii=False)}" for r in group))
            ans = st.ask_json(step, key + ",".join(sids), csys, body, valid("checks", sids), lenient=True)
            got = {x.get("sid"): x for x in ans.get("checks", [])}
            return {s: got.get(s, {"pass": False, "reason": "the checker gave no verdict"}) for s in sids}

        groups = st.chunks(rows_, CHUNK)
        lead = judge(groups[0])  # alone first, so the calls after it read the shared system prompt from the cache
        judged = dict(lead)
        for part in st.parallel(judge, groups[1:]):
            judged.update(part)
        checks = {k: c for part in st.parallel(lambda g: check(g, judged), groups) for k, c in part.items()}
        failed = [r for r in rows_ if not checks[r["sid"]].get("pass")]
        judged2, checks2 = {}, {}
        if failed:
            notes = {r["sid"]: (f"Story {r['sid']}: earlier judgment {json.dumps(judged[r['sid']], ensure_ascii=False)}"
                                f"\nfailed: {checks[r['sid']].get('reason', '')}") for r in failed}
            regroup = st.chunks(failed, CHUNK)
            for part in st.parallel(lambda g: judge(g, notes, pre + "-rejudge"), regroup):
                judged2.update(part)
            for part in st.parallel(lambda g: check(g, judged2, pre + "-recheck"), regroup):
                checks2.update(part)
        sup = {}
        for r in rows_:
            s = r["sid"]
            final, verdict = (judged2[s], checks2[s]) if s in judged2 else (judged[s], checks[s])
            sup[s] = {"supported": bool(final.get("supported")) and bool(verdict.get("pass")),
                      "judged_supported": bool(final.get("supported")), "passed": bool(verdict.get("pass")),
                      "tools": final.get("tools", []), "missing": final.get("missing", ""),
                      "check": verdict.get("reason", ""), "rejudged": s in judged2}
        print(f"{app} {tag}{' (' + pre + ')' if run_line else ''}: {sum(x['supported'] for x in sup.values())}/{len(rows_)} "
              f"supported ({len(failed)} judged again)", flush=True)
        return sup

    if state_only:
        tag0 = old["releases"][0]["tag"]
        control_docs, state_docs = exoapp_docs(app, tag0)[0], exoapp_docs(app, tag0, True)[0]
        control, state = st.parallel(lambda a: judge_release(tag0, a[0], a[1], PAIRED_RUN),
                                     [(control_docs, "start-control"), (state_docs, "start-state")], workers=2)
        merged = old["support"][tag0]
        differs, effect, changed = [], [], []
        brief = lambda v: {"supported": v["supported"], "tools": v.get("tools", []), "missing": v.get("missing", "")}
        for r in rows:
            s = r["sid"]
            first = merged[s]
            design = control[s]["supported"] != state[s]["supported"]
            entry = dict(state[s]) if design else dict(first)
            entry["paired"] = {"control": brief(control[s]), "state_only": brief(state[s]), "design_effect": design}
            if design:
                entry["before_state_only"] = {"supported": first["supported"], "tools": first.get("tools", [])}
                effect.append(s)
            if control[s]["supported"] != first["supported"]:
                differs.append(s)
            if entry["supported"] != first["supported"]:
                changed.append(s)
            merged[s] = entry
        old["state_only"] = {"rejudged": sorted(r["sid"] for r in rows), "control_differs_from_first": sorted(differs),
                             "design_effect": sorted(effect), "changed": sorted(changed)}
        path.write_text(json.dumps(old, ensure_ascii=False, indent=1) + "\n")
        print(f"{app}: {len(rows)} judged again in pairs; control differs from the first verdict in {len(differs)}, "
              f"design effect in {len(effect)}, changed {len(changed)} -> {path}")
        return

    result = {"app": app, "stories": [r["sid"] for r in rows], "releases": [], "support": {}}
    def one_release(v: dict) -> None:
        tag = v["tag"]
        # A later release on ExoApp gets the tools of the design in which the agent only reads and writes state
        # (STATE_ONLY_TOOLS), the design the first release's verdicts were judged again for.
        docs, n_ops, commit = (api_docs(app, tag) if way == "api"
                               else exoapp_docs(app, tag, state_only=way == "exoapp-release"))
        entry = {"tag": tag, "date": v["date"], "operations": n_ops, "commit": commit}
        subset = None
        if way == "exoapp-release":
            subset = [r for r in rows if r["sid"] in to_judge[tag]]
            entry["judged"] = len(subset)
        result["releases"].append(entry)
        if subset == []:  # the API's order already supports every story at this release
            result["support"][tag] = {}
            print(f"{app} {tag}: nothing to judge", flush=True)
            return
        if not n_ops or not rows:  # no operation open, or no story of this class
            result["support"][tag] = {r["sid"]: {"supported": False, "missing": "no operation is open", "calls": 0}
                                      for r in rows}
            print(f"{app} {tag}: no operation; 0/{len(rows)}")
            return
        result["support"][tag] = judge_release(tag, docs, pre, subset=subset)

    # The releases are judged at the same time; each keeps its own cache keys, so the answers are the same.
    st.parallel(one_release, vs, workers=len(vs))
    order = [v["tag"] for v in vs]
    result["releases"].sort(key=lambda r: order.index(r["tag"]))
    result["support"] = {t: result["support"][t] for t in order}
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(f"{app}: -> {path}")

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("app")
    ap.add_argument("--way", choices=("api", "exoapp-first", "exoapp-release"), default="api")
    ap.add_argument("--cls", choices=("S", "X", "N"), default="S",
                    help="X: the X stories; N: the S stories the cells left without a mark")
    ap.add_argument("--state-only", action="store_true",
                    help="with --way exoapp-first: judge again, for the agent that only writes state, the stories "
                         "judged supported with an App code function")
    a = ap.parse_args()
    for app in (list(st.APPS) if a.app == "all" else [a.app]):
        run(app, a.way, a.cls, a.state_only)


if __name__ == "__main__":
    main()
