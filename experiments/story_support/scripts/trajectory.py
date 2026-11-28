"""How many S and X stories ExoApp and the real API support as stories arrive (../README.md, 지원되는 story 의 궤적).

    python3 trajectory.py <app>      # <app> may be "all"; no model
    python3 trajectory.py summary    # one Markdown table row per app (results.md copies it)

The stories are the S stories that mark some state and every X story (matrix.json, its "x"), less those the latest
measured release's API does not support and those the first one's already does (kept under "dropped"), so that the API
goes from none of them to all. An X story needs the state it marks plus a function of its own, the item fn:<sid>,
which no other story brings. Stories arrive one at a time; when one arrives, the items it needs are added. After each
arrival ExoApp supports every story, arrived or not, whose marked state has all been added; the app starts with the
state of its first measured release: the items marked by the stories that the release ported to ExoApp already
supports (start_support.json and start_support_x.json, judged as the API is; none if missing). The orders:
  earliest  each time, the story that makes the most stories supported (ties: the one adding the fewest new items,
            then the story id) — a greedy search, so not proven the best order;
  latest    each time, the story that makes the fewest supported (ties: the most new items, then the id);
  random    RANDOM_ORDERS uniformly random orders (seed RANDOM_SEED): per arrival the middle 95% of their supported
            counts (2.5th-97.5th percentile), the median and the mean, and where the API's order taken one story at a
            time (real_single) falls among their areas;
  real      the API's order, counted at the measured releases (stories.measured(): ../inputs/<app>/versions.json and
            the release add_release.py added): a story arrives at the first measured release whose API supports it,
            all of a release's stories together (steps: each measured release's arrival count, ExoApp count and API
            count), so ExoApp is never below the API at a measured release.
The real API: at each measured release, the number of stories that release's API supports (api_support.json,
api_support_x.json); it moves at the same arrival counts as the real order. The area of a curve is the mean supported
count over arrivals 1..n, divided by n. Writes ../apps/<app>/api_set/trajectory.json.
"""
from __future__ import annotations

import argparse
import json

import stories as st


def curve(order: list[str], need: dict[str, frozenset], stories: list[str], base: frozenset) -> list[int]:
    have: set[str] = set(base)
    ys = []
    for s in order:
        have |= need[s]
        ys.append(sum(1 for t in stories if need[t] <= have))
    return ys


def greedy(need: dict[str, frozenset], stories: list[str], earliest: bool, base: frozenset) -> list[str]:
    have: set[str] = set(base)
    left, order = set(stories), []
    while left:
        def score(s: str) -> tuple:
            h = have | need[s]
            supported = sum(1 for t in stories if need[t] <= h)
            new = len(need[s] - have)
            return (-supported, new, s) if earliest else (supported, -new, s)
        s = min(left, key=score)
        order.append(s)
        left.remove(s)
        have |= need[s]
    return order


RANDOM_ORDERS = 10000
RANDOM_SEED = 0


def random_orders(need: dict[str, frozenset], stories: list[str], base: frozenset) -> dict:
    """RANDOM_ORDERS uniformly random orders. For one order a story becomes supported at the arrival that brings the
    last of its items not in base, so the curve is the count of stories supported by each arrival; returns, per
    arrival, the 2.5th, 50th and 97.5th percentiles and the mean over orders, and every order's area."""
    import random
    rng = random.Random(RANDOM_SEED)
    n = len(stories)
    idx = {s: k for k, s in enumerate(stories)}
    items = sorted({i for s in stories for i in need[s] - base})
    bringers = {i: [idx[s] for s in stories if i in need[s]] for i in items}
    own = [[i for i in need[s] if i not in base] for s in stories]
    counts = [[0] * (n + 1) for _ in range(n + 1)]  # counts[k][y]: orders with y supported after k arrivals
    areas = []
    order = list(range(n))
    for _ in range(RANDOM_ORDERS):
        rng.shuffle(order)
        pos = [0] * n
        for k, s in enumerate(order):
            pos[s] = k + 1
        t_item = {i: min(pos[s] for s in b) for i, b in bringers.items()}
        when = [max((t_item[i] for i in own[s]), default=0) for s in range(n)]
        at = [0] * (n + 1)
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


def run(app: str) -> dict:
    d = st.app_dir(app)
    m = json.loads((d / "matrix.json").read_text())
    rows = {r["sid"]: r for r in st.read_jsonl(d / "stories.jsonl")}
    need = {s: frozenset(m["marks"][s]) for s in m["stories"] if m["marks"].get(s)}
    # An X story needs the state it marks plus a function of its own (fn:<sid>), which only that story brings.
    for s in m.get("x", {}).get("stories", []):
        need[s] = frozenset(m["x"]["marks"].get(s, [])) | {f"fn:{s}"}
    def support(name: str) -> dict | None:
        """tag -> sid -> verdict over the S file and its X counterpart (name.json, name_x.json)."""
        parts = [json.loads((d / f).read_text()) for f in (f"{name}.json", f"{name}_x.json") if (d / f).exists()]
        if not parts:
            return None
        return {"releases": parts[0]["releases"],
                "support": {t: {k: v for p_ in parts for k, v in p_["support"].get(t, {}).items()}
                            for t in parts[0]["support"]}}

    # Only the stories the latest measured release's API supports, less those the first one's already supports, so that
    # the API goes from none of them to all of them.
    api = support("api_support")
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
    s0 = support("start_support")
    if s0:
        first = s0["support"][s0["releases"][0]["tag"]]
        base = frozenset(i for s in stories if first[s]["supported"] for i in need[s])
    else:
        base = frozenset()
    out = {"app": app, "n": n, "n_s": n_s, "n_x": n - n_s, "start": sum(1 for t in stories if need[t] <= base), "base_items": len(base),
           "earliest": curve(greedy(need, stories, True, base), need, stories, base),
           "latest": curve(greedy(need, stories, False, base), need, stories, base),
           "real_order": real, "dates": [when[s] for s in real]}
    # The real order and the real API move together at the measured releases: the stories whose first supporting
    # release is a measured release arrive together at it, ExoApp then supports what their state allows, and the API is
    # that release's. Inside a step both counts stay where the release before left them.
    steps = []
    for i, v in enumerate(rels):
        arrived = [s for s in real if pos[s] <= i]
        have = set(base).union(*(need[s] for s in arrived))
        steps.append({"tag": v["tag"], "date": v["date"], "x": len(arrived),
                      "exoapp": sum(1 for t in stories if need[t] <= have),
                      "api": sum(1 for s in stories if api["support"][v["tag"]][s]["supported"])})
    steps[-1]["x"] = n  # every story has arrived by the latest release
    out["steps"] = steps
    out["dropped"] = dropped

    def per_arrival(key: str) -> list[int]:
        # the count after the k-th arrival: the value of the last measured release reached by then
        return [max((st_ for st_ in steps if st_["x"] <= k), key=lambda z: z["x"])[key] for k in range(1, n + 1)]

    out["real"] = per_arrival("exoapp")
    out["api"] = per_arrival("api")
    out["api_start"] = steps[0]["api"]
    out["api_per_release"] = [{"tag": z["tag"], "date": z["date"], "supported": z["api"]} for z in steps]
    rnd = random_orders(need, stories, base)
    out["random"] = {k: v for k, v in rnd.items() if k != "areas"}
    out["area"] = {k: round(sum(out[k]) / n / n, 3) for k in ("earliest", "real", "latest", "api")}
    areas = rnd["areas"]
    out["area"]["random_median"] = areas[len(areas) // 2]
    out["area"]["random_lo"], out["area"]["random_hi"] = areas[int(.025 * len(areas))], areas[int(.975 * len(areas)) - 1]
    # The API's order one story at a time (not held flat between measured releases), which is the order the random
    # orders compare with; and where its area falls among theirs (share of random orders below it).
    out["real_single"] = curve(real, need, stories, base)
    out["area"]["real_single"] = round(sum(out["real_single"]) / n / n, 3)
    out["area"]["real_single_percentile"] = round(100 * sum(a < out["area"]["real_single"] for a in areas)
                                                  / len(areas), 1)
    (d / "trajectory.json").write_text(json.dumps(out, ensure_ascii=False) + "\n")
    return out


def summary() -> None:
    print("| 앱 | story (S·X) | 처음부터 지원 | 넓이: 가장 이른 순서 · 무작위 순서 중앙값 (95% 범위) · 가장 늦은 순서 | "
          "API 순서를 하나씩 받은 넓이 · 무작위 순서 가운데 백분위 | API 순서 (측정 릴리스마다) 넓이 | 실제 API 넓이 | "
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
              f"{a['real_single']:.2f} · {a['real_single_percentile']:.0f} | {a['real']:.2f} | {a['api']:.2f} | {rel} |")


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
