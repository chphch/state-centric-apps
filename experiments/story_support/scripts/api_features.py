"""The feature list of the story set built from the latest API (../README.md, API 의 기능에서 만든 story 묶음).

    python3 api_features.py link <app>       # each latest operation's first measured release
    python3 api_features.py features <app>   # the operations that first appeared at each measured release, grouped
                                             # into user features
    python3 api_features.py all <app>

The operations are the ones described from the code for each measured release
(../inputs/<app>/releases/<tag>/api/operations.jsonl). An
operation of the latest release is followed back one measured release at a time: to the operation of the release
before with the same name (path variables ignored), or else to the one a call picks as doing the same thing for the
user (a renamed path, a new API version of the same action). A call that did not pick checks each pick; a pick that
fails is picked once more with the reason and checked once more, and one that still fails counts as no earlier
operation. The first measured release an operation is followed back to is where it first appeared.

The operations that first appeared at the same release are grouped by a call into features: what a signed-in user
can newly do with their own data through them. Operations for running the server (installation, authentication,
health checks, scheduled jobs, the app's version) are left out. The operations that appeared at the first measured
release are not grouped: the stories of the API's first version are not in the set. The features are written in the
form stories.py reads (features.jsonl), each dated by the release its operations appeared at. Every answer is kept
in the story set's cache/ and each call's meta in calls.jsonl (stories.ask). Writes links.json and features.jsonl.
"""
from __future__ import annotations

import argparse
import json
import re

import stories as st

LINK_CHUNK, GROUP_CHUNK = 30, 70


def operations(app: str, tag: str) -> list[dict]:
    """The release's operations, one per name (path variables ignored)."""
    path = st.INPUTS / app / "releases" / tag / "api" / "operations.jsonl"
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    seen, out = set(), []
    for r in rows:
        k = norm(r["name"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def norm(name: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", name.strip()).rstrip("/")


def brief(o: dict, limit: int = 160) -> str:
    reach = " ".join(str(o.get("reaches", "")).split())[:limit]
    return f"- {o['name']} ({o['interface']}): {reach}"


def full(o: dict) -> str:
    return (f"- {o['name']} ({o['interface']})\n  takes: {o.get('arguments', '')}\n  returns: "
            f"{str(o.get('returns', ''))[:400]}\n  reads or writes: {o.get('reaches', '')}")


LINK_SYSTEM = """You follow the outside interfaces of {name}, {about}, from one release back to an earlier one. Below are the operations the earlier release opens to other programs.

For each later operation you are given, name the earlier operation that does the same thing for the user: the same action on the same kind of data, even when its path, name, version or arguments changed. Answer "none" when no earlier operation does it: the later operation is new. Name an earlier operation only from the list, exactly as written there.

# The earlier release's operations

{ops}

Answer with JSON only: {{"links": [{{"op": "<later operation name>", "earlier": "<earlier operation name or none>", "why": "<one sentence>"}}]}}, with every later operation given."""

LINK_CHECK_SYSTEM = """You check another reader's links between the outside interfaces of {name}, {about}, in two releases. Below are the operations the earlier release opens to other programs.

A link from a later operation to an earlier one is right when both do the same thing for the user: the same action on the same kind of data, even when the path, name, version or arguments changed. "none" is right when no earlier operation in the list does what the later one does.

# The earlier release's operations

{ops}

Answer with JSON only: {{"checks": [{{"op": "<later operation name>", "pass": true or false, "reason": "<one sentence; empty if it passes>"}}]}}, with every later operation given."""

GROUP_SYSTEM = """You list the features that {name}, {about}, opened to other programs at one release. Below are the operations of its outside interfaces that first appeared at that release, as they read at the app's latest release.

Group the operations into features: what a user signed in to the app can newly do with their own data through them, for example "create, change and delete budgets" or "list the transactions of an account in a date range". One feature is one thing a user wants to do; put the operations it needs together, and split operations that serve different things. An operation may serve more than one feature. Leave out operations that only run the server: installation and upgrades, authentication and tokens, health checks, scheduled jobs, the app's version or configuration; list them under not_user.

For each feature write a short title and what users can now do, in the user's words: name no path, operation, field or other code identifier.

Answer with JSON only: {{"features": [{{"title": "<title>", "user_can_now": "<what users can now do>", "ops": ["<operation name>"]}}], "not_user": ["<operation name>"]}}, with every operation given in a feature or in not_user, named exactly as written."""


def link(app: str) -> None:
    path = st.OUT / "links.json"
    if path.exists():
        print(f"{app}: links.json exists; skipped")
        return
    tags, ops, steps, first_seen, _ = walk(app)
    last = tags[-1]
    out = {"app": app, "releases": tags, "steps": steps,
           "first_seen": {o["name"]: first_seen[norm(o["name"])] for o in ops[last]}}
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    from collections import Counter
    print(f"{app}: first measured release of the {len(ops[last])} latest operations "
          f"{dict(Counter(out['first_seen'].values()))} -> {path}")


def walk(app: str, quiet: bool = False) -> tuple[list[str], dict, list[dict], dict[str, str], dict[str, dict]]:
    """Follow every latest operation back one measured release at a time (link() writes what this finds). Returns the
    measured releases, their operations, the steps, the first measured release of each latest operation, and for each
    measured release the name each latest operation has there (None once it has no earlier operation); a second walk
    reads every answer from the cache."""
    spec = st.APPS[app]
    tags = [v["tag"] for v in st.versions(app)]
    ops = {t: operations(app, t) for t in tags}
    last = tags[-1]
    # chain[name of a latest operation] = the operation it is followed back to, one name per release
    current = {norm(o["name"]): norm(o["name"]) for o in ops[last]}  # latest name -> name at the release in hand
    first_seen = {k: last for k in current}
    names_at = {last: dict(current)}
    steps = []
    for later, earlier in zip(reversed(tags[1:]), reversed(tags[:-1])):
        by_name = {norm(o["name"]): o for o in ops[earlier]}
        later_ops = {norm(o["name"]): o for o in ops[later]}
        alive = {k: v for k, v in current.items() if v is not None}
        same = {k: v for k, v in alive.items() if v in by_name}
        ask = sorted({v for k, v in alive.items() if v not in by_name})
        picks: dict[str, str] = {}
        if ask and by_name:
            catalog = "\n".join(brief(o) for o in ops[earlier])
            lsys = LINK_SYSTEM.format(name=spec["name"], about=spec["about"], ops=catalog)
            csys = LINK_CHECK_SYSTEM.format(name=spec["name"], about=spec["about"], ops=catalog)
            names = {o["name"].strip(): norm(o["name"]) for o in ops[earlier]}

            def valid(key, want):
                def check(ans):
                    got = {norm(x.get("op", "")): x for x in (ans or {}).get(key, [])}
                    out = [f"operation {w} is missing" for w in want if w not in got]
                    if key == "links":
                        out += [f"{x.get('op')}: '{x.get('earlier')}' is not in the list" for x in got.values()
                                if x.get("earlier", "none") != "none" and x.get("earlier", "").strip() not in names]
                    return out
                return check

            def pick(group, notes=None, step="link"):
                body = "Later operations:\n\n" + "\n".join(full(later_ops[n]) for n in group)
                if notes:
                    body += ("\n\nA checker found problems with earlier links for these operations. Link them again "
                             "with the reasons in mind:\n\n" + "\n".join(notes[n] for n in group))
                ans = st.ask_json(f"{step}:{earlier}", ",".join(group), lsys, body, valid("links", group), lenient=True)
                got = {norm(x.get("op", "")): x for x in ans.get("links", [])}
                return {n: (names.get(got.get(n, {}).get("earlier", "none").strip()) or "none") for n in group}

            def check(group, picked, step="link-check"):
                body = "Links:\n\n" + "\n\n".join(
                    f"{full(later_ops[n])}\n  linked to: {picked[n]}" for n in group)
                ans = st.ask_json(f"{step}:{earlier}", ",".join(group), csys, body, valid("checks", group), lenient=True)
                got = {norm(x.get("op", "")): x for x in ans.get("checks", [])}
                return {n: got.get(n, {"pass": False, "reason": "the checker gave no verdict"}) for n in group}

            groups = st.chunks(ask, LINK_CHUNK)
            for part in st.parallel(pick, groups):
                picks.update(part)
            checks = {k: v for part in st.parallel(lambda g: check(g, picks), groups) for k, v in part.items()}
            failed = [n for n in ask if not checks[n].get("pass")]
            if failed:
                notes = {n: f"- {n}: earlier link {picks[n]}; {checks[n].get('reason', '')}" for n in failed}
                regroup = st.chunks(failed, LINK_CHUNK)
                again = {k: v for part in st.parallel(lambda g: pick(g, notes, "relink"), regroup)
                         for k, v in part.items()}
                checks2 = {k: v for part in st.parallel(lambda g: check(g, again, "relink-check"), regroup)
                           for k, v in part.items()}
                for n in failed:
                    picks[n] = again[n] if checks2[n].get("pass") else "none"
            steps.append({"later": later, "earlier": earlier, "same_name": len(same), "asked": len(ask),
                          "linked": sum(1 for n in ask if picks[n] != "none"), "failed_once": len(failed)})
        else:
            steps.append({"later": later, "earlier": earlier, "same_name": len(same), "asked": len(ask), "linked": 0})
        nxt = {}
        for k, v in current.items():
            if v is None:
                nxt[k] = None
            elif v in by_name:
                nxt[k] = v
            else:
                p = picks.get(v, "none")
                nxt[k] = None if p == "none" else p
            if nxt[k] is not None:
                first_seen[k] = earlier
        current = nxt
        names_at[earlier] = dict(current)
        if not quiet:
            print(f"{app} {earlier} <- {later}: {steps[-1]}")
    return tags, ops, steps, first_seen, names_at


def features(app: str) -> None:
    if st.FEATURES.exists():
        print(f"{app}: features.jsonl exists; skipped")
        return
    spec = st.APPS[app]
    links = json.loads((st.OUT / "links.json").read_text())
    vs = {v["tag"]: v for v in st.versions(app)}
    tags = links["releases"]
    latest = {o["name"]: o for o in operations(app, tags[-1])}
    gsys = GROUP_SYSTEM.format(name=spec["name"], about=spec["about"])
    rows, left_out = [], {}
    for tag in tags[1:]:  # the first measured release's operations make the API's first version: not in the set
        new = sorted(n for n, t in links["first_seen"].items() if t == tag)
        if not new:
            continue

        def valid(group):
            def check(ans):
                given = {o for f in (ans or {}).get("features", []) for o in f.get("ops", [])}
                given |= set((ans or {}).get("not_user", []))
                out = [f"operation {n} is in no feature and not in not_user" for n in group if n not in given]
                out += [f"'{n}' is not an operation given" for n in sorted(given - set(group))][:10]
                return out
            return check

        def group_one(group):
            body = f"Release {tag} ({vs[tag]['date']}). Operations that first appeared at it:\n\n" + \
                   "\n".join(full(latest[n]) for n in group)
            ans = st.ask_json("group", f"{tag}:" + ",".join(group), gsys, body, valid(group), lenient=True)
            return ans
        k = 0
        for ans in st.parallel(group_one, st.chunks(new, GROUP_CHUNK)):
            left_out.setdefault(tag, []).extend(ans.get("not_user", []))
            for f in ans.get("features", []):
                opsf = [o for o in f.get("ops", []) if o in latest]
                if not opsf:
                    continue
                k += 1
                rows.append({"fid": f"{tag}#{k}", "release": tag, "date": vs[tag]["date"], "title": f["title"],
                             "user_can_now": f["user_can_now"], "ops": opsf,
                             "evidence": "Operations opened to other programs at this release: " + "; ".join(opsf),
                             "issues": [], "issues_text": "", "source": "api", "class": "feature"})
    st.write_jsonl(st.FEATURES, rows)
    (st.OUT / "left_out_ops.json").write_text(json.dumps(left_out, ensure_ascii=False, indent=1) + "\n")
    from collections import Counter
    print(f"{app}: {len(rows)} features {dict(Counter(r['release'] for r in rows))}; operations left out "
          f"{ {t: len(v) for t, v in left_out.items()} } -> {st.FEATURES}")


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("step", choices=["link", "features", "all"])
    a.add_argument("app")
    args = a.parse_args()
    st.set_app(args.app)
    st.OUT.mkdir(parents=True, exist_ok=True)
    for name in (["link", "features"] if args.step == "all" else [args.step]):
        {"link": link, "features": features}[name](args.app)


if __name__ == "__main__":
    main()
