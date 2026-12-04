"""How many S and X stories ExoApp and the real API support as stories arrive (../README.md, 지원되는 story 의 궤적).

    python3 trajectory.py <app>      # <app> may be "all"; no model
    python3 trajectory.py summary    # one Markdown table row per app (results.md copies it)

The stories are the S stories that mark some state and every X story (matrix.json, its "x"), less those the latest
measured release's API does not support and those the first one's already does (kept under "dropped"), so that the API
goes from none of them to all. An X story needs the state it marks plus a function of its own, the item fn:<sid>,
which no other story brings. Stories arrive one at a time; when one arrives, the items it needs are added. After each
arrival ExoApp supports every story, arrived or not, whose marked state has all been added; the app starts with the
state of its first measured release: the items marked by the stories that the release ported to ExoApp already
supports (start_support.json and start_support_x.json, judged as the API is; none if missing). With the feasible files
(every app now) the orders below are instead the same stories built from scratch, as the red line is (run(), @user
2026-12-04): the state starts with only the items, on the latest version, of the stories the first measured release's
API supports, and a story that has arrived counts as supported. The orders:
  earliest  each time, the story that makes the most stories supported (ties: the one adding the fewest new items,
            then the story id) — a greedy search, so not proven the best order;
  latest    each time, the story that makes the fewest supported (ties: the most new items, then the id);
  random    RANDOM_ORDERS uniformly random orders (seed RANDOM_SEED): per arrival the middle 95% of their supported
            counts (2.5th-97.5th percentile), the median and the mean, and where the API's order taken one story at a
            time (real_single) falls among their areas;
  real      the API's order, counted at the measured releases (stories.measured(): ../inputs/<app>/versions.json and
            the release add_release.py added): a story arrives at the first measured release whose API supports it,
            all of a release's stories together (steps: each measured release's arrival count, ExoApp counts and API
            count). Two ExoApp counts per measured release:
            exoapp_grow  Figure 2's red line (../../../REQUIREMENTS.md, the line on Figure 2's red line, @user
                         2026-12-03 23:31): every story that release's API or an earlier measured release's API
                         supports has been taken, the ones Figure 2 does not count too, and the items each brings on
                         the latest version (implemented_brings) are added to a state that starts empty; it counts the
                         stories taken and those whose items are all in that state (grow per arrival), so it never
                         goes down and is never below the API;
            exoapp       Figure 7's original-stories tick (feasible.py bound): what that release ported to ExoApp
                         supports, the stories its API supports, those judged on its ported state spec
                         (release_support*.json; at the first experiment's half-way release, on condition 2's State
                         catalog, feasible/ported_support.json) and those the items it holds serve (setup_feasible's
                         red; real per arrival).
            Each step also keeps the count of the state the API's order has added, without the release's own state,
            as exoapp_api_order (real_api_order per arrival).
The real API: at each measured release, the number of stories that release's API supports (api_support.json,
api_support_x.json); it moves at the same arrival counts as the real order. The area of a curve is the mean supported
count over arrivals 1..n, divided by n. Writes ../apps/<app>/api_set/trajectory.json.
"""
from __future__ import annotations

import argparse
import json

import stories as st


def curve(order: list[str], need: dict[str, frozenset], stories: list[str], base: frozenset,
          brings: dict[str, frozenset] | None = None, direct: frozenset = frozenset(),
          built: bool = False) -> list[int]:
    """brings: what a story adds when it arrives (need, but for what no story can bring); direct: the stories
    supported from the start whatever arrives (the first release supports them as it stands); built: a story that has
    arrived counts as supported whether or not its items are all in the state (it was built, as the red line counts)."""
    brings = brings or need
    have: set[str] = set(base)
    got: set[str] = set(direct)
    ys = []
    for s in order:
        have |= brings[s]
        if built:
            got.add(s)
        ys.append(sum(1 for t in stories if t in got or need[t] <= have))
    return ys


def greedy(need: dict[str, frozenset], stories: list[str], earliest: bool, base: frozenset,
           brings: dict[str, frozenset] | None = None, direct: frozenset = frozenset(),
           built: bool = False) -> list[str]:
    brings = brings or need
    have: set[str] = set(base)
    got: set[str] = set(direct)
    left, order = set(stories), []
    while left:
        def score(s: str) -> tuple:
            h = have | brings[s]
            g = got | {s} if built else got
            supported = sum(1 for t in stories if t in g or need[t] <= h)
            new = len(brings[s] - have)
            return (-supported, new, s) if earliest else (supported, -new, s)
        s = min(left, key=score)
        order.append(s)
        left.remove(s)
        have |= brings[s]
        if built:
            got.add(s)
    return order


RANDOM_ORDERS = 10000
RANDOM_SEED = 0


def random_orders(need: dict[str, frozenset], stories: list[str], base: frozenset,
                  brings: dict[str, frozenset] | None = None, direct: frozenset = frozenset(),
                  built: bool = False) -> dict:
    """RANDOM_ORDERS uniformly random orders. For one order a story becomes supported at the arrival that brings the
    last of its items not in base (at once when it is in direct; never when no story brings one of them), so the
    curve is the count of stories supported by each arrival; returns, per arrival, the 2.5th, 50th and 97.5th
    percentiles and the mean over orders, and every order's area."""
    import random
    brings = brings or need
    rng = random.Random(RANDOM_SEED)
    n = len(stories)
    idx = {s: k for k, s in enumerate(stories)}
    items = sorted({i for s in stories for i in need[s] - base})
    bringers = {i: [idx[s] for s in stories if i in brings[s]] for i in items}
    own = [[] if s in direct else [i for i in need[s] if i not in base] for s in stories]
    counts = [[0] * (n + 1) for _ in range(n + 1)]  # counts[k][y]: orders with y supported after k arrivals
    areas = []
    order = list(range(n))
    for _ in range(RANDOM_ORDERS):
        rng.shuffle(order)
        pos = [0] * n
        for k, s in enumerate(order):
            pos[s] = k + 1
        t_item = {i: min((pos[s] for s in b), default=n + 1) for i, b in bringers.items()}
        when = [max((t_item[i] for i in own[s]), default=0) for s in range(n)]
        if built:  # an arrived story counts as supported (curve's built)
            when = [min(w, pos[s]) for s, w in enumerate(when)]
        at = [0] * (n + 2)
        for w in when:
            at[w] += 1
        y, ys = at[0], []
        for k in range(1, n + 1):
            y += at[k]
            ys.append(y)
            counts[k][y] += 1
        areas.append(sum(ys) / n / n)

    def pct(row: list[int], q: float) -> int:
        target, acc = q * RANDOM_ORDERS, 0
        for y, c in enumerate(row):
            acc += c
            if acc >= target:
                return y
        return n

    return {"orders": RANDOM_ORDERS, "seed": RANDOM_SEED,
            "lo": [pct(counts[k], .025) for k in range(1, n + 1)],
            "median": [pct(counts[k], .5) for k in range(1, n + 1)],
            "hi": [pct(counts[k], .975) for k in range(1, n + 1)],
            "mean": [round(sum(y * c for y, c in enumerate(counts[k])) / RANDOM_ORDERS, 2) for k in range(1, n + 1)],
            "areas": sorted(round(a, 4) for a in areas)}


def support(d, name: str) -> dict | None:
    """tag -> sid -> verdict over the S file, its X counterpart and the file of the S stories the cells left without
    a mark (name.json, name_x.json, name_n.json) in folder d."""
    parts = [json.loads((d / f).read_text()) for f in (f"{name}.json", f"{name}_x.json", f"{name}_n.json")
             if (d / f).exists()]
    if not parts:
        return None
    tags = list(dict.fromkeys(t for p_ in parts for t in p_["support"]))
    return {"releases": parts[0]["releases"],
            "support": {t: {k: v for p_ in parts for k, v in p_["support"].get(t, {}).items()} for t in tags}}


def setup(app: str) -> dict:
    """The stories, what each needs, the measured releases, the API's order and the state the first measured release
    stands on; and, per measured release, the state that the API's order has added by then (api_order), which
    api_support.py --way exoapp-release reads to judge only the stories that state does not support yet. With the
    files of feasible.py (feasible/), the count that judges support by feasible trajectories (setup_feasible)."""
    d = st.app_dir(app)
    if (d / "feasible" / "marks.json").exists() and (d / "feasible" / "map.json").exists():
        return setup_feasible(app, d, d / "feasible")
    m = json.loads((d / "matrix.json").read_text())
    rows = {r["sid"]: r for r in st.read_jsonl(d / "stories.jsonl")}
    need = {s: frozenset(m["marks"][s]) for s in m["stories"] if m["marks"].get(s)}
    # An X story needs the state it marks plus a function of its own (fn:<sid>), which only that story brings.
    for s in m.get("x", {}).get("stories", []):
        need[s] = frozenset(m["x"]["marks"].get(s, [])) | {f"fn:{s}"}
    # Only the stories the latest measured release's API supports, less those the first one's already supports, so that
    # the API goes from none of them to all of them.
    api = support(d, "api_support")
    first, last = api["support"][api["releases"][0]["tag"]], api["support"][api["releases"][-1]["tag"]]
    dropped = {"not_latest_api": sorted(s for s in need if not last[s]["supported"]),
               "first_api": sorted(s for s in need if last[s]["supported"] and first[s]["supported"])}
    need = {s: v for s, v in need.items() if last[s]["supported"] and not first[s]["supported"]}
    n_s = sum(1 for s in need if not any(i.startswith("fn:") for i in need[s]))
    stories = list(need)
    n = len(stories)
    # A story arrives at the first measured release whose API supports it (pos: that release's index among the
    # measured ones, since two can share a date), not at its feature's release: an older, broader API can do a story
    # before its feature's operations appear (dating.py counts both ways).
    rels = st.measured(app)
    pos = {s: next(i for i, v in enumerate(rels) if api["support"][v["tag"]][s]["supported"]) for s in stories}
    when = {s: rels[pos[s]]["date"] for s in stories}
    real = sorted(stories, key=lambda s: (pos[s], rows[s]["date"], s))
    # Every order starts from the state the first measured release stands on: the items marked by the stories that
    # release, ported to ExoApp, already supports (start_support.json, judged as the API is).
    s0 = support(d, "start_support")
    if s0:
        first = s0["support"][s0["releases"][0]["tag"]]
        base = frozenset(i for s in stories if first[s]["supported"] for i in need[s])
    else:
        base = frozenset()
    # The stories whose first supporting release is a measured release arrive together at it; per measured release, the
    # state the API's order has added by then.
    arrived = [[s for s in real if pos[s] <= i] for i in range(len(rels))]
    api_order = [frozenset(base.union(*(need[s] for s in a))) for a in arrived]
    return {"d": d, "need": need, "stories": stories, "n": n, "n_s": n_s, "rels": rels, "when": when, "real": real,
            "base": base, "api": api, "dropped": dropped, "arrived": arrived, "api_order": api_order}


def corrections(app: str) -> dict:
    """sid -> {"drop", "to_s", "add"}: the agreed corrections to one app's needs (need_audit.py), none before merge."""
    p = st.INPUTS / "need_corrections.json"
    return json.loads(p.read_text())["apps"].get(app, {}) if p.exists() else {}


def setup_feasible(app: str, d, F) -> dict:
    """setup() for the count that judges support by feasible agent action trajectories (../README.md §feasible 한
    trajectory 로 판정, feasible.py):
      need     the items a story's trajectory over the latest version reads or changes (feasible/marks.json), its
               own function fn:<sid> when it needs code beyond SQL, and none:<sid>, which no story brings, when the
               latest version has no place for something it needs;
      brings   what a story adds when it arrives: its need but for none:<sid>;
      both less the items, and less the function, that ../inputs/need_corrections.json drops (need_audit.py);
      API      the API judgments whose supported verdicts kept a checked trajectory (feasible/api_support*.json);
      base     the items of the latest version that the first measured release holds (feasible/map.json), not the
               items of the stories it supports;
      direct0  the stories the first release supports as it stands (feasible/start_support*.json, rechecked):
               supported from the start, without adding their items to the state;
      per measured release, state_at = the API's order's state plus the items that release holds, and direct_rel
               the stories that release supports as it stands (feasible/release_support*.json, rechecked)."""
    fm = json.loads((F / "marks.json").read_text())
    mp = json.loads((F / "map.json").read_text())
    rows = {r["sid"]: r for r in st.read_jsonl(d / "stories.jsonl")}
    need, brings = {}, {}
    for s in fm["stories"]:
        items = set(fm["marks"].get(s, []))
        if fm.get("code", {}).get(s):
            items.add(f"fn:{s}")
        bring = set(items)
        if fm.get("missing", {}).get(s):
            items.add(f"none:{s}")
        if items:
            need[s], brings[s] = frozenset(items), frozenset(bring)
    # The stories with nowhere in the state to keep what they need, sorted (feasible.py never, @user 2026-11-30):
    # out_of_scope, a part the port left outside the state, needs a function of the story's own instead of what no
    # story brings; not_held, information the app itself does not keep, leaves the set when the latest API cannot
    # give it either; in_state, the state does hold it and the marks missed it, needs the items the sorting names
    # instead. A disputed sorting leaves the story as it was.
    nv = json.loads((F / "never.json").read_text())["stories"] if (F / "never.json").exists() else {}
    known = {i["id"] for i in json.loads((d / "columns.json").read_text())["items"]}
    not_held_gone = set()
    for s, v in nv.items():
        if s not in need or not v.get("passed"):
            continue
        if v.get("class") == "out_of_scope":
            need[s] = frozenset(i for i in need[s] if not i.startswith("none:")) | {f"fn:{s}"}
            brings[s] = brings[s] | {f"fn:{s}"}
        elif v.get("class") == "in_state":
            add = frozenset(i for i in v.get("items", []) if i in known)
            need[s] = frozenset(i for i in need[s] if not i.startswith("none:")) | add
            brings[s] = brings[s] | add
        elif v.get("class") == "not_held" and v.get("api", {}).get("cannot"):
            not_held_gone.add(s)
    # The corrections of 2026-12-03 (need_audit.py, ../inputs/need_corrections.json): items a story does not need
    # leave its need, and a story that plain state writes do needs no function of its own.
    for s, c in corrections(app).items():
        if s in need:
            fix = lambda v: frozenset(i for i in v if i not in c["drop"] and not (c["to_s"] and i == f"fn:{s}")) \
                | frozenset(c["add"])
            need[s], brings[s] = fix(need[s]), fix(brings[s])
    # The API judgments rechecked as trajectories (feasible/api_support*.json); until they are, the first judgments,
    # and the result says so (api_rechecked).
    api_rechecked = (F / "api_support.json").exists()
    api = support(F if api_rechecked else d, "api_support")
    first, last = api["support"][api["releases"][0]["tag"]], api["support"][api["releases"][-1]["tag"]]
    ok = lambda v, s: bool(v.get(s, {}).get("supported"))
    # The old count put to the API judges only the stories it could mark, so the stories it marked nothing for have
    # no verdict: they wait for one (not_judged) instead of counting as stories the latest API cannot do.
    dropped = {"not_judged": sorted(s for s in need if s not in last),
               "not_latest_api": sorted(s for s in need if s in last and not ok(last, s)),
               "first_api": sorted(s for s in need if ok(last, s) and ok(first, s)),
               "no_marks": sorted(s for s in fm["stories"] if s not in need),
               "not_held_no_api": sorted(not_held_gone)}
    # The frozen Built app still contains contributions from implemented stories excluded from evaluation.
    implemented_brings = dict(brings)
    need = {s: v for s, v in need.items() if ok(last, s) and not ok(first, s) and s not in not_held_gone}
    # The stories the first experiment does not measure, or that its rules leave out (aligned.py, @user 2026-12-02):
    # Figure 2 and Figure 7 count the same stories.
    import aligned
    gone = aligned.left_out(app, need)
    dropped["not_shared"] = sorted(gone)
    need = {s: v for s, v in need.items() if s not in gone}
    brings = {s: brings[s] for s in need}
    stories = list(need)
    n = len(stories)
    n_s = sum(1 for s in need if not any(i.startswith("fn:") for i in need[s]))
    rels = st.measured(app)
    pos = {s: next(i for i, v in enumerate(rels) if ok(api["support"][v["tag"]], s)) for s in stories}
    when = {s: rels[pos[s]]["date"] for s in stories}
    real = sorted(stories, key=lambda s: (pos[s], rows[s]["date"], s))
    base = frozenset(mp["held"][rels[0]["tag"]])
    s0 = support(F, "start_support")
    direct0 = frozenset(s for s in stories if s0 and ok(s0["support"][s0["releases"][0]["tag"]], s))
    arrived = [[s for s in real if pos[s] <= i] for i in range(len(rels))]
    api_order = [frozenset(base.union(*(brings[s] for s in a))) for a in arrived]
    held = [frozenset(mp["held"].get(v["tag"], [])) for v in rels]
    state_at = [api_order[i] | held[i] for i in range(len(rels))]
    rs = support(F, "release_support")
    direct_rel = [frozenset(s for s in stories if rs and ok(rs["support"].get(v["tag"], {}), s)) for v in rels]
    # The red line, per measured release (@user 2026-12-03, dataact REQUIREMENTS.md, the line on Figure 2's red line
    # and Figure 7's original-stories tick): the stories the release's API supports, those its ported state spec is
    # judged to support (direct0, direct_rel) and those the items it holds serve. The items the API's order brought
    # (api_order, marked on the latest version) are not counted as the release's: they credited the release with state
    # it lacks. At the first experiment's half-way release, the stories judged on the State catalog condition 2's agent
    # was given (feasible/ported_support.json, feasible.py ported) stand in for the ported state spec's.
    api_rel = [frozenset(s for s in stories if ok(api["support"].get(v["tag"], {}), s)) for v in rels]
    ported = json.loads((F / "ported_support.json").read_text()) if (F / "ported_support.json").exists() else None
    red = []
    for i, v in enumerate(rels):
        if ported and ported["release"] == v["tag"]:
            red.append(api_rel[i] | frozenset(s for s in stories if ok(ported["support"], s)))
        else:
            red.append(api_rel[i] | frozenset(s for s in stories
                                               if s in direct0 or s in direct_rel[i] or need[s] <= held[i]))
    return {"d": d, "need": need, "brings": brings, "implemented_brings": implemented_brings,
            "stories": stories, "n": n, "n_s": n_s, "rels": rels,
            "when": when, "real": real, "base": base, "api": api, "dropped": dropped, "arrived": arrived,
            "api_order": api_order, "direct0": direct0, "held": held, "state_at": state_at, "direct_rel": direct_rel,
            "api_rel": api_rel, "red": red, "ported": ported,
            "feasible": True, "api_rechecked": api_rechecked,
            "never": sorted(s for s in stories if any(i.startswith("none:") for i in need[s]))}


def run(app: str) -> dict:
    s_ = setup(app)
    d, need, stories, n, n_s, rels = s_["d"], s_["need"], s_["stories"], s_["n"], s_["n_s"], s_["rels"]
    if not n:
        raise SystemExit(f"{app}: no story is supported by the latest measured release's API and not by the first's")
    when, real, base, api = s_["when"], s_["real"], s_["base"], s_["api"]
    feasible = s_.get("feasible", False)
    brings, direct0 = s_.get("brings", need), s_.get("direct0", frozenset())
    kw = {"brings": brings, "direct": direct0}
    # Figure 2's state-centric curves (earliest, latest, random, real_single) start where the red line does and count
    # as it does (../../../REQUIREMENTS.md, the line on Figure 2's red line, @user 2026-12-04 10:12): the same stories
    # built with our system from scratch, so the state starts empty but for the items, on the latest version, of every
    # story the first measured release's API supports (the stories the red line takes there; the first release's
    # ported state is not in it), and a story that has arrived counts as supported. Without the feasible files the
    # curves keep the first release's state (base).
    cbase, ckw, first_taken = base, kw, set()
    if feasible:
        allb = s_["implemented_brings"]
        first_taken = {s for s in allb if api["support"].get(rels[0]["tag"], {}).get(s, {}).get("supported")}
        cbase = frozenset().union(*(allb[s] for s in first_taken)) if first_taken else frozenset()
        ckw = {"brings": brings, "direct": frozenset(t for t in stories if t in first_taken), "built": True}
    out = {"app": app, "n": n, "n_s": n_s, "n_x": n - n_s,
           "start": sum(1 for t in stories if t in ckw["direct"] or need[t] <= cbase), "base_items": len(cbase),
           "first_taken": len(first_taken),
           "earliest": curve(greedy(need, stories, True, cbase, **ckw), need, stories, cbase, **ckw),
           "latest": curve(greedy(need, stories, False, cbase, **ckw), need, stories, cbase, **ckw),
           "real_order": real, "dates": [when[s] for s in real]}
    if feasible:
        out["model"] = "feasible"
        out["direct_first"] = len(direct0)
        out["never"] = s_["never"]
        out["api_rechecked"] = s_["api_rechecked"]
    # The real order and the real API move together at the measured releases: the stories whose first supporting
    # release is a measured release arrive together at it, and the API is that release's. ExoApp at a measured release
    # supports what that release, ported, supports (setup_feasible's red, @user 2026-12-03), so that the state the app
    # holds and the API's features do not use counts too, and state the release lacks does not; exoapp_api_order keeps
    # the count of the state the API's order has added. Inside a step the counts stay where the release before left
    # them.
    rs = support(d, "release_support")
    steps = []
    taken: set[str] = set()  # exoapp_grow: every story a measured release's API has supported so far
    for i, v in enumerate(rels):
        have = set(s_["api_order"][i])
        if feasible:
            held, direct = s_["held"][i], s_["direct_rel"][i]
            allb = s_["implemented_brings"]
            taken |= {s for s in allb if api["support"].get(v["tag"], {}).get(s, {}).get("supported")}
            grown = frozenset().union(*(allb[s] for s in taken))
            steps.append({"tag": v["tag"], "date": v["date"], "x": len(s_["arrived"][i]),
                          "exoapp_grow": sum(1 for t in stories if t in taken or need[t] <= grown),
                          "exoapp": len(s_["red"][i]),
                          "exoapp_api_order": sum(1 for t in stories if t in direct0 or need[t] <= have),
                          "release_items": len(held - have), "direct": len(direct - direct0),
                          "api": sum(1 for s in stories if api["support"][v["tag"]].get(s, {}).get("supported"))})
            continue
        verdicts = rs["support"].get(v["tag"], {}) if rs else {}
        held = set().union(*(need[s] for s in stories if verdicts.get(s, {}).get("supported")))
        steps.append({"tag": v["tag"], "date": v["date"], "x": len(s_["arrived"][i]),
                      "exoapp": sum(1 for t in stories if need[t] <= have | held),
                      "exoapp_api_order": sum(1 for t in stories if need[t] <= have),
                      "release_items": len(held - have),
                      "api": sum(1 for s in stories if api["support"][v["tag"]][s]["supported"])})
    steps[-1]["x"] = n  # every story has arrived by the latest release
    out["steps"] = steps
    out["dropped"] = s_["dropped"]

    def per_arrival(key: str) -> list[int]:
        # the count after the k-th arrival: the value of the last measured release reached by then; of two releases
        # with the same count of arrived stories, the later one (Firefly III's 3.0.0 and 4.6.5 both have none)
        return [[z for z in steps if z["x"] <= k][-1][key] for k in range(1, n + 1)]

    out["real"] = per_arrival("exoapp")
    if feasible:
        out["grow"] = per_arrival("exoapp_grow")
    out["real_api_order"] = per_arrival("exoapp_api_order")
    out["api"] = per_arrival("api")
    out["api_start"] = steps[0]["api"]
    out["api_per_release"] = [{"tag": z["tag"], "date": z["date"], "supported": z["api"]} for z in steps]
    rnd = random_orders(need, stories, cbase, **ckw)
    out["random"] = {k: v for k, v in rnd.items() if k != "areas"}
    out["area"] = {k: round(sum(out[k]) / n / n, 3)
                   for k in ("earliest", "grow", "real", "real_api_order", "latest", "api") if k in out}
    areas = rnd["areas"]
    out["area"]["random_median"] = areas[len(areas) // 2]
    out["area"]["random_lo"], out["area"]["random_hi"] = areas[int(.025 * len(areas))], areas[int(.975 * len(areas)) - 1]
    # The API's order one story at a time (not held flat between measured releases), which is the order the random
    # orders compare with; and where its area falls among theirs (share of random orders below it).
    out["real_single"] = curve(real, need, stories, cbase, **ckw)
    out["area"]["real_single"] = round(sum(out["real_single"]) / n / n, 3)
    out["area"]["real_single_percentile"] = round(100 * sum(a < out["area"]["real_single"] for a in areas)
                                                  / len(areas), 1)
    (d / "trajectory.json").write_text(json.dumps(out, ensure_ascii=False) + "\n")
    return out


def summary() -> None:
    print("| 앱 | story (S·X) | 처음부터 지원 | 넓이: 가장 이른 순서 · 무작위 순서 중앙값 (95% 범위) · 가장 늦은 순서 | "
          "API 순서를 하나씩 받은 넓이 · 무작위 순서 가운데 백분위 | API 순서 (측정 릴리스마다) 넓이: 빨간 선 (story 를 "
          "쌓음) · 그 릴리스를 옮긴 앱 · API 순서의 state 만 | 실제 API 넓이 | "
          "실제 API 가 지원하는 story (측정 릴리스마다, 괄호는 더한 릴리스) |")
    print("|---|---|---|---|---|---|---|---|")
    for app in st.APPS:
        p = st.app_dir(app) / "trajectory.json"
        if not p.exists():
            continue
        t = json.loads(p.read_text())
        a = t["area"]
        added = st.app_dir(app) / "added.json"
        extra = json.loads(added.read_text())["tag"] if added.exists() else None
        rel = " → ".join(f"({r['supported']})" if r["tag"] == extra else f"{r['supported']}" for r in t["api_per_release"])
        print(f"| {st.APPS[app]['name']} | {t['n']} ({t['n_s']}·{t['n_x']}) | {t['start']} | {a['earliest']:.2f} · "
              f"{a['random_median']:.2f} ({a['random_lo']:.2f}–{a['random_hi']:.2f}) · {a['latest']:.2f} | "
              f"{a['real_single']:.2f} · {a['real_single_percentile']:.0f} | {a.get('grow', a['real']):.2f} · {a['real']:.2f} · "
              f"{a.get('real_api_order', a['real']):.2f} | {a['api']:.2f} | {rel} |")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("app")
    a = ap.parse_args()
    if a.app == "summary":
        summary()
        return
    for app in (list(st.APPS) if a.app == "all" else [a.app]):
        t = run(app)
        print(f"{app}: n={t['n']} area {t['area']}")


if __name__ == "__main__":
    main()
