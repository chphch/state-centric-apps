"""The release added to an app's measured releases (../README.md, 측정 릴리스 더하기), picked with no model call.

    python3 add_release.py <app>    # writes ../apps/<app>/api_set/added.json

A story arrives at the first measured release whose API supports it (trajectory.py), and measured releases picked by
date can leave many stories arriving at one of them. In the interval the most stories arrive in, (a, b], the release
added is the tag at which the number of the interval's stories that have arrived is closest to half, so that its point
falls near the middle of the interval along the axis (bisection over the tags between, taking arrivals to grow with
time, then the closer of the last tag short of half and the first tag at or past it). No measured release is dropped.
Only the pick reads code: at a tag the API supports a story when b's API does and every tool b's judgment names is in
that tag's code (code_ops.py; a name code_ops cannot read counts as in the code). The added release is then described
like every measured release (describe_added.py, ../inputs/<app>/releases/<tag>/) and judged by api_support.py, which reads
stories.measured(), so its point in the trajectory is a judged one. Standard library only.
"""
from __future__ import annotations

import json
import sys

import code_ops
import stories as st


def support(d, name: str) -> dict[str, dict[str, dict]]:
    out: dict[str, dict[str, dict]] = {}
    for f in (f"{name}.json", f"{name}_x.json"):
        if (d / f).exists():
            for tag, per in json.loads((d / f).read_text())["support"].items():
                out.setdefault(tag, {}).update(per)
    return out


def run(app: str) -> dict:
    st.set_app(app)
    d = st.OUT
    stories = json.loads((d / "trajectory.json").read_text())["real_order"]
    tags = [v["tag"] for v in st.versions(app)]
    api = support(d, "api_support")
    rel = {s: next(tg for tg in tags if api[tg][s]["supported"]) for s in stories}  # the release each story arrives at
    per = {tg: sum(1 for s in stories if rel[s] == tg) for tg in tags[1:]}
    b = max(tags[1:], key=lambda k: (per[k], -tags.index(k)))
    a = tags[tags.index(b) - 1]

    tools = {s: [x["tool"] for x in api[b][s].get("tools", [])] for s in stories if api[b][s]["supported"]}
    ops_b = [json.loads(line) for line in (st.INPUTS / app / "releases" / b / "api" / "operations.jsonl").read_text()
             .splitlines() if line.strip()]
    iface_ops: dict[str, list[str]] = {}  # a judgment may name a whole interface as its tool
    for o in ops_b:
        if o.get("interface"):
            iface_ops.setdefault(o["interface"], []).append(o["name"])
    words = sorted({w for v in tools.values() for x in v for w in iface_ops.get(x, [x])})

    def present(p: dict, x: str) -> bool | None:
        """A tool in the tag's code: an interface named as a tool is there when any of its operations is."""
        if x not in iface_ops:
            return p[x]
        vals = [p[o] for o in iface_ops[x]]
        return True if True in vals else (False if all(v is False for v in vals) else None)

    def there(tag: str) -> set[str]:
        """The interval's stories, (a, b], whose every tool, as b's judgment names it, is in the tag's code."""
        p = code_ops.present(app, tag, words)
        return {s for s, names in tools.items() if rel[s] == b and names and all(present(p, x) is not False for x in names)}

    target = per[b] / 2
    cands = code_ops.tags_between(app, a, b)
    if not cands:
        raise SystemExit(f"{app}: no release tag between {a} and {b}")
    probes, lo, hi = {}, 0, len(cands)
    while lo < hi:  # the first tag at which half of the interval's stories have arrived
        mid = (lo + hi) // 2
        probes[cands[mid][0]] = len(there(cands[mid][0]))
        lo, hi = (lo, mid) if probes[cands[mid][0]] >= target else (mid + 1, hi)
    near = [i for i in (lo - 1, lo) if 0 <= i < len(cands)]  # the last tag short of half, the first at or past it
    for i in near:
        probes.setdefault(cands[i][0], len(there(cands[i][0])))
    added = min((cands[i][0] for i in near), key=lambda tg: (abs(probes[tg] - target), probes[tg]))
    p_added = code_ops.present(app, added, words)
    out = {"app": app, "tag": added, "commit": code_ops.git(app, "rev-parse", f"{added}^{{commit}}").stdout.strip(),
           "date": code_ops.git(app, "log", "-1", "--format=%as", added).stdout.strip(), "after": a, "interval": [a, b],
           "stories_in_interval": per[b], "target": target, "stories_there": probes[added], "probes": probes,
           "unread_names": sum(1 for x in {x for v in tools.values() for x in v} if present(p_added, x) is None)}
    (d / "added.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"{app}: add {added} ({out['date']}) in ({a}, {b}]: by the code, {probes[added]} of the interval's {per[b]} "
          f"stories have arrived there")
    return out


if __name__ == "__main__":
    for a in sys.argv[1:]:
        run(a)
