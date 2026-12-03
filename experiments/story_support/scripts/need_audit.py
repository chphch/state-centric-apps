"""Correcting what Figure 2 says a story needs (dataact REQUIREMENTS.md §평가, the line of 2026-12-03 after the one
on the stories Figure 2 and Figure 7 share, items (2) and (3); ../README.md §feasible 한 trajectory 로 판정).

    python3 need_audit.py audit <app> [--only SID ...]   # calls propose changes, others check them;
                                                         # writes ../apps/<app>/api_set/feasible/need_audit.json
                                                         # (with --only: need_audit.<n>.json, a trial on those stories)
    python3 need_audit.py merge                          # ../inputs/need_corrections.json from every app's audit
    python3 need_audit.py report                         # per app: stories whose needs change, X -> S, items dropped

A story's need (trajectory.setup_feasible) is the items its trajectory over the latest version's state spec reads or
changes (feasible/marks.json), the items the never step named for it (in_state), and a function of its own (fn:<sid>)
when the trajectory said it needs code beyond SQL or the never step put what it needs outside the port (out_of_scope).
Reviewing 53 runs above Figure 7's ticks found two kinds of error in it (@user 2026-12-03): items the story does not
need (a flag the story never asks about), and a function of its own for a story that plain state writes do (deleting
an alias, which an Access rule gives only to some accounts). For the S and X stories of marks.json, AUDIT_CHUNK at a time, an audit call sees
the latest version's state spec and items (the same shared prefix for every call of an app, so it is read from the
prompt cache) and, per story, the story, its need with each item's description, the statements the trajectory wrote, and why it
needs a function of its own; it proposes items to drop and, for a story with a function of its own, whether plain
statements do it (then the items they need that the need lacks). A check call that did not make the proposals decides
itself, for each proposed change, whether the item is needed or the story needs code, and may name items the
statements take that the proposal left out (principle 5); only changes it agrees with are applied, and none that would leave a story
needing nothing. An X story still needs its own function when it needs code (@user 2026-11-14); only stories that do
not are moved. Every call is claude-opus-5-5 at effort high through stories.ask (cache and calls.jsonl as there);
need_audit.json names the commit of the newest call whose answer it used (stories.last_commit), so a rebuild from the
saved answers writes the same file.
Standard library only.
"""
from __future__ import annotations

import argparse
import json

import matrix as mx
import stories as st
from feasible import fdir, story_text

CORRECTIONS = st.INPUTS / "need_corrections.json"
AUDIT_CHUNK = 5  # stories per call: they share the app's state spec, the prompt's long prefix

AUDIT_SYSTEM = """You review what an earlier reader said a user story of an app needs from the app's state. The app is {name}, {about}. Below is its state spec at its latest version: its tables and columns, what changes them, their rules, what the user can see and change (Access), its App code (the functions the app runs besides its state) and its Out of scope section. After it, the state's items by id.

# The setting

An assistant does what its user wants by sending SQL statements through apis.sql.execute(statement). It is signed in as the user and sees and changes what the Access lines let that user see and change. The story's user holds whatever account, role or permission the story's user must hold for what the story wants, including an administrator account that the Out of scope section leaves outside the state: when the code lets some account make a change, a story that asks for it is judged as that account, so the change is a plain state write and not a reason for code (the app's API is judged with the same user and permission). When removing or replacing a row makes the app delete or remake files it keeps for it (a picture and its thumbnails), that is the app's own behaviour. The assistant can send as many statements as it needs, read what each returns, and compute over the returned values in code between statements (counting, summing, comparing, date and time arithmetic, converting stored times into the user's time zone). What the app does by itself from the values it stores (sending a reminder at the time stored for it, playing the song chosen) needs no statement.

A story counts as supported by an app only when the app holds every item of the story's need, and, when the story needs a function of its own, only once that function is written for it alone. So an item listed that the story does not need, or a function of its own for a story that plain statements do, makes the story look harder than it is.

# What to do

You get several stories, each judged on its own: its text, its need (items with what each holds), the statements the earlier reader wrote, and, when the earlier reader said it needs a function of its own, why.

1. drop: the items of the need that the story does not need. An item is not needed when no way of doing all of what the story asks has to read, filter, join, order on or change it: for example a flag the story never asks about, a column selected only to show more than the story wants, or a column read only to tell rows apart when another needed column already does. Keep an item if some part of what the story asks cannot be done without it, including the columns that pick out the rows the story works on and the columns that must hold the story's information for its change to mean what the story wants. Judge by the story's words, not by the statements, which may do more than the story asks. When in doubt, keep the item.
2. to_s: only for a story that needs a function of its own. true when plain statements over this state, with the app's own behaviour from its stored values, do all of what the story asks; then add lists the items those statements need that the need lacks (ids from the list; empty if none). false when the story needs what statements cannot give: an App code function that must run on what the story gives, another service, a file or picture the app must make or process, a device sensor, an AI's output, logic beyond simple computation over returned values, or information this state does not hold. A permission, a role (an administrator's included), the app's own file housekeeping or a simple computation is no such need. For a story without a function of its own, to_s is null and add is empty.

Answer with JSON only: {{"stories": [{{"sid": "<sid>", "drop": [{{"id": "<item id>", "reason": "<one sentence>"}}], "to_s": true | false | null, "to_s_reason": "<one sentence, or empty>", "add": ["<item id>"]}}]}}, with every story given."""

CHECK_SYSTEM = """You check changes another reader proposed to what a user story of an app needs from the app's state. The app is {name}, {about}. Below is its state spec at its latest version: its tables and columns, what changes them, their rules, its Access lines, its App code and its Out of scope section. After it, the state's items by id.

# The setting

An assistant does what its user wants by sending SQL statements through apis.sql.execute(statement), signed in as the user, within the Access lines. The story's user holds whatever account, role or permission the story's user must hold for what the story wants, including an administrator account that the Out of scope section leaves outside the state: when the code lets some account make a change, a story that asks for it is judged as that account, so the change is a plain state write (the app's API is judged with the same user and permission). When removing or replacing a row makes the app delete or remake files it keeps for it, that is the app's own behaviour. The assistant can compute over returned values between statements (counting, summing, comparing, date and time arithmetic, converting stored times into the user's time zone). What the app does by itself from its stored values needs no statement. A story counts as supported only when the app holds every item of its need and, if it needs a function of its own, once that function is written for it alone.

# What to check

You get several stories, each with its need (items with what each holds), the statements an earlier reader wrote, why that reader said it needs a function of its own (if so), and the proposed changes. Judge each story on its own.
For each proposed drop, decide yourself whether the story needs the item: needed is true when some part of what the story asks cannot be done without it (to pick out the rows the story works on, to hold the story's information, or to read or change what the story asks for), and false when all of the story can be done without it.
For a proposed to_s true, decide yourself whether the story needs code: code_needed is true when plain statements over this state, with the app's own behaviour from its stored values, cannot do all of what the story asks (it needs an App code function that must run on what the story gives, another service, a file or picture the app must make or process, a sensor, an AI's output, logic beyond simple computation, or information the state does not hold), and false otherwise. When it is false, also_needs lists the items those statements take that are neither in the need nor among the added items (ids from the list; empty if none).

Judge each story on its own, from the story and the state spec, not from the other reader's reasons. Answer with JSON only: {{"stories": [{{"sid": "<sid>", "drops": [{{"id": "<item id>", "needed": true | false, "reason": "<one sentence>"}}], "to_s": {{"code_needed": true | false, "also_needs": ["<item id>"], "reason": "<one sentence>"}} or null when no to_s true is proposed}}]}}, with every story given."""


def contexts(app: str) -> tuple[str, str, dict, dict]:
    """The audit and check system prompts of one app (state spec and items: the shared prefix), its items by id and
    its stories by sid."""
    cols = json.loads((st.OUT / "columns.json").read_text())
    known = {i["id"]: i for i in cols["items"]}
    schema = mx.latest_schema(app)[0]
    spec = st.APPS[app]
    context = "\n\n# The state spec\n\n" + schema + "\n\n# State items\n\n" + mx.catalog(cols)
    return (AUDIT_SYSTEM.format(name=spec["name"], about=spec["about"]) + context,
            CHECK_SYSTEM.format(name=spec["name"], about=spec["about"]) + context, known,
            {r["sid"]: r for r in st.read_jsonl(st.STORIES)})


def needs(app: str) -> dict:
    """sid -> {"items", "fn", "fn_from", "why_fn", "sql", "missing"}: what setup_feasible makes a story need before
    the corrections, for every S and X story of marks.json."""
    F = fdir(app)
    fm = json.loads((F / "marks.json").read_text())
    nv = json.loads((F / "never.json").read_text())["stories"] if (F / "never.json").exists() else {}
    known = {i["id"] for i in json.loads((st.app_dir(app) / "columns.json").read_text())["items"]}
    out = {}
    for s in fm["stories"]:
        items = set(fm["marks"].get(s, []))
        fn_from, why = None, ""
        if fm.get("code", {}).get(s):
            fn_from, why = "code", fm["code"][s]
        missing = fm.get("missing", {}).get(s, "")
        v = nv.get(s, {})
        if v.get("passed"):
            if v.get("class") == "out_of_scope":
                fn_from = fn_from or "out_of_scope"
                why = (why + " " if why else "") + f"Outside the port: {v.get('part', '')}. {v.get('why', '')}".strip()
                missing = ""
            elif v.get("class") == "in_state":
                items |= {i for i in v.get("items", []) if i in known}
                missing = ""
        out[s] = {"items": sorted(items), "fn": fn_from is not None, "fn_from": fn_from, "why_fn": why,
                  "sql": fm.get("sql", {}).get(s, []), "missing": missing}
    return out


def body(s: str, n: dict, rows: dict, feats: dict, known: dict) -> str:
    lines = [story_text(rows[s], feats), "", "Its need:"]
    lines += [f"- {i}: {known[i]['desc']}" if i in known else f"- {i}" for i in n["items"]] or ["- (no item)"]
    lines += ["", "The statements the earlier reader wrote:"]
    lines += [f"- {q}" for q in n["sql"]] or ["- (none)"]
    if n["fn"]:
        lines += ["", f"The earlier reader said it needs a function of its own: {n['why_fn']}"]
    else:
        lines += ["", "It does not need a function of its own."]
    if n["missing"]:
        lines += [f"The earlier reader also found that nothing in the state holds: {n['missing']}"]
    return "\n".join(lines)


def audit(app: str, only: list[str] | None = None) -> dict:
    st.set_app(app)
    asys, csys, known, rows = contexts(app)
    feats = {f["fid"]: f for f in st.read_jsonl(st.FEATURES)}
    nd = needs(app)
    sids = [s for s in nd if not only or s in only]

    def propose(group: list[str]) -> dict:
        def valid(ans) -> list[str]:
            got = {x.get("sid"): x for x in (ans or {}).get("stories", []) if isinstance(x, dict)}
            out = [f"story {s} is missing" for s in group if s not in got]
            for s, a in got.items():
                if s not in nd:
                    continue
                bad = [d.get("id") for d in a.get("drop", []) if d.get("id") not in nd[s]["items"]]
                if bad:
                    out.append(f"story {s}: drop names items not in its need: {bad}")
                if [i for i in a.get("add", []) if i not in known]:
                    out.append(f"story {s}: add names ids not in the list")
            return out

        text = "\n\n---\n\n".join(body(s, nd[s], rows, feats, known) for s in group)
        ans = st.ask_json("naudit", ",".join(group), asys, text, valid, lenient=True) or {}
        got = {x.get("sid"): x for x in ans.get("stories", []) if isinstance(x, dict)}
        res = {}
        for s in group:
            n, a = nd[s], got.get(s, {})
            drop = [{"id": d["id"], "reason": str(d.get("reason", ""))} for d in a.get("drop", [])
                    if isinstance(d, dict) and d.get("id") in n["items"]]
            to_s = bool(a.get("to_s")) if n["fn"] else False
            add = sorted({i for i in a.get("add", []) if i in known and i not in n["items"]}) if to_s else []
            res[s] = {"drop": drop, "to_s": to_s, "to_s_reason": str(a.get("to_s_reason", "") or ""), "add": add,
                      **({} if s in got else {"no_answer": True})}
        return res

    def check(group: list[str]) -> dict:
        def changes(s):
            p = props[s]
            c = {"drop": p["drop"]}
            if p["to_s"]:
                c["to_s"] = {"reason": p["to_s_reason"], "add": [f"{i}: {known[i]['desc']}" for i in p["add"]]}
            return c

        def valid(ans) -> list[str]:
            got = {x.get("sid"): x for x in (ans or {}).get("stories", []) if isinstance(x, dict)}
            out = []
            for s in group:
                if s not in got:
                    out.append(f"story {s} is missing")
                    continue
                have = {d.get("id") for d in got[s].get("drops", []) if isinstance(d, dict)}
                out += [f"story {s}: drop {d['id']} has no verdict" for d in props[s]["drop"] if d["id"] not in have]
                if props[s]["to_s"] and not isinstance(got[s].get("to_s"), dict):
                    out.append(f"story {s}: to_s has no verdict")
            return out

        text = "\n\n---\n\n".join(body(s, nd[s], rows, feats, known) + "\n\nProposed changes: "
                                   + json.dumps(changes(s), ensure_ascii=False) for s in group)
        ans = st.ask_json("naudit-check", ",".join(group), csys, text, valid, lenient=True) or {}
        got = {x.get("sid"): x for x in ans.get("stories", []) if isinstance(x, dict)}
        res = {}
        for s in group:
            c = got.get(s, {})
            by = {d.get("id"): d for d in c.get("drops", []) if isinstance(d, dict)}
            ts = c.get("to_s") if isinstance(c.get("to_s"), dict) else {}
            res[s] = {"drops": {d["id"]: {"agree": by.get(d["id"], {}).get("needed") is False,
                                          "reason": str(by.get(d["id"], {}).get("reason", ""))}
                                for d in props[s]["drop"]},
                      "to_s": ({"agree": ts.get("code_needed") is False, "reason": str(ts.get("reason", "")),
                                "also_needs": sorted({i for i in ts.get("also_needs", []) or [] if i in known
                                                      and i not in nd[s]["items"]})}
                               if props[s]["to_s"] else None)}
        return res

    def run(fn, items: list[str]) -> dict:
        """fn over chunks of AUDIT_CHUNK; the first chunk alone, so the others read the shared prefix from the
        prompt cache instead of each writing it."""
        groups = st.chunks(items, AUDIT_CHUNK)
        out = fn(groups[0]) if groups else {}
        for part in st.parallel(fn, groups[1:]):
            out.update(part)
        return out

    props = run(propose, sids)
    todo = [s for s in sids if props[s]["drop"] or props[s]["to_s"]]
    checks = run(check, todo)
    result = {}
    for s in sids:
        n, p, c = nd[s], props[s], checks.get(s)
        drop = [d["id"] for d in p["drop"] if c and c["drops"][d["id"]]["agree"]]
        to_s = bool(p["to_s"] and c and c["to_s"]["agree"])
        add = sorted(set(p["add"]) | set(c["to_s"]["also_needs"])) if to_s else []
        left = (set(n["items"]) - set(drop)) | set(add)
        refused = ""
        if not left and not (n["fn"] and not to_s) and not n["missing"]:
            refused, drop, to_s, add = "the agreed changes would leave the story needing nothing", [], False, []
        result[s] = {"before": {"items": n["items"], "fn": n["fn"], "fn_from": n["fn_from"]},
                     "proposed": p, "check": c, "drop": sorted(drop), "to_s": to_s, "add": add,
                     "changed": bool(drop or to_s), **({"refused": refused} if refused else {})}
    out = {"app": app, "model": st.llm.MODEL, "effort": st.EFFORT,
           "prompts": {"audit": st.sha(AUDIT_SYSTEM), "check": st.sha(CHECK_SYSTEM)},
           "commit": st.last_commit(st.USED), "only": only or None, "stories": result}
    F = fdir(app)
    path = F / ("need_audit.json" if not only else f"need_audit.{len(only)}.json")
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    ch = [s for s in result if result[s]["changed"]]
    print(f"{app}: {len(sids)} stories audited; {len(todo)} with proposals; {len(ch)} changed "
          f"({sum(result[s]['to_s'] for s in ch)} X -> S, {sum(len(result[s]['drop']) for s in ch)} items dropped) -> "
          f"{path}", flush=True)
    return out


def merge() -> None:
    """../inputs/need_corrections.json: per app, the agreed changes of every story whose need changes."""
    apps, prov = {}, {}
    for app in st.APPS:
        p = fdir(app) / "need_audit.json"
        if not p.exists():
            raise SystemExit(f"{app}: no feasible/need_audit.json; run audit first")
        a = json.loads(p.read_text())
        prov[app] = {k: a[k] for k in ("model", "effort", "prompts", "commit")}
        apps[app] = {s: {"drop": v["drop"], "to_s": v["to_s"], "add": v["add"],
                         "reasons": {**{d["id"]: d["reason"] for d in v["proposed"]["drop"] if d["id"] in v["drop"]},
                                     **({"to_s": v["proposed"]["to_s_reason"]} if v["to_s"] else {})}}
                     for s, v in a["stories"].items() if v["changed"]}
    out = {"rule": "dataact REQUIREMENTS.md §평가, the line of 2026-12-03 (items 2 and 3): items a story does not need are "
                   "dropped from its need, and a story that plain state writes do needs no function of its own; "
                   "applied by trajectory.setup_feasible and feasible.per_item (need_audit.py)",
           "made_by": prov, "apps": apps}
    CORRECTIONS.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"-> {CORRECTIONS}: {sum(len(v) for v in apps.values())} stories change")


def report() -> None:
    print("| 앱 | audit 한 story | 제안이 있는 story | 바뀐 story | X → S | 뺀 항목 | 검사가 거절한 제안 |")
    print("|---|---|---|---|---|---|---|")
    for app in st.APPS:
        p = fdir(app) / "need_audit.json"
        if not p.exists():
            continue
        r = json.loads(p.read_text())["stories"]
        prop = [s for s, v in r.items() if v["proposed"]["drop"] or v["proposed"]["to_s"]]
        rej = sum(len(v["proposed"]["drop"]) - len(v["drop"]) + (v["proposed"]["to_s"] and not v["to_s"])
                  for v in r.values())
        print(f"| {st.APPS[app]['name']} | {len(r)} | {len(prop)} | {sum(v['changed'] for v in r.values())} | "
              f"{sum(v['to_s'] for v in r.values())} | {sum(len(v['drop']) for v in r.values())} | {rej} |")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["audit", "merge", "report"])
    ap.add_argument("app", nargs="?")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    if a.step == "merge":
        merge()
    elif a.step == "report":
        report()
    else:
        audit(a.app, a.only)


if __name__ == "__main__":
    main()
