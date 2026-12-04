"""Figure 2's red line at the first experiment's half-way release under four rules for what a story adds to the state
when it arrives (results.md, the section on counting Figure 2 and Figure 7 the same way). No model.

    python3 -I scripts/count_rules.py

column  the items the story uses on the latest version: Figure 2's count (../story_support/scripts/trajectory.py,
        implemented_brings)
base    + for each table it uses, the columns that table had in the app's first measured release
first   + for each table it uses, the columns it had in the first measured release that held it
whole   + every column, on the latest version, of each table it uses (columns.json)
A release "had" a column when ../story_support/apps/<app>/api_set/feasible/map.json lists it under that release's
held. For each app and rule, prints the red line's value at the release (inputs/median_order.json) and how many of the
stories the rule counts beyond column need a column that no measured release up to that one held.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent / "story_support" / "scripts"))
import trajectory as tj  # noqa: E402

RULES = ("column", "base", "first", "whole")


def red_line(app: str, release: str) -> dict:
    s_ = tj.setup(app)
    d = s_["d"]
    mp = json.loads((d / "feasible" / "map.json").read_text())
    items = json.loads((d / "columns.json").read_text())["items"]
    table_of = {i["id"]: i["table"] for i in items}
    whole: dict[str, set] = {}
    for i in items:
        whole.setdefault(i["table"], set()).add(i["id"])
    order = list(mp["releases"])
    held = {r: set(mp["held"].get(r, [])) for r in order}
    base = {t: cs & held[order[0]] for t, cs in whole.items()}
    first = {}
    for t, cs in whole.items():
        r = next((r for r in order if cs & held[r]), order[-1])
        first[t] = cs & held[r] if cs & held[r] else cs
    since = {}
    for r in order:
        for i in held[r]:
            since.setdefault(i, r)
    tags = [v["tag"] for v in s_["rels"]]
    hi = tags.index(release)
    api = s_["api"]["support"]
    taken = {s for s in s_["implemented_brings"]
             if any(api.get(t, {}).get(s, {}).get("supported") for t in tags[:hi + 1])}
    out, column_set, column_state = {}, None, None
    for rule in RULES:
        add = {"base": base, "first": first, "whole": whole}.get(rule)
        brings = s_["implemented_brings"]
        if add is not None:
            brings = {s: frozenset(b).union(*(add[table_of[i]] for i in b if i in table_of)) for s, b in brings.items()}
        state = frozenset().union(*(brings[s] for s in taken))
        counted = {s for s in s_["stories"] if s in taken or s_["need"][s] <= state}
        if rule == "column":
            column_set, column_state = counted, state
        later = [s for s in counted - column_set
                 if any(i in since and order.index(since[i]) > order.index(release)
                        for i in s_["need"][s] - column_state)]
        out[rule] = {"red": len(counted), "beyond_column": len(counted - column_set), "need_later_column": len(later)}
    return {"n": len(s_["stories"]), "release": release, "rules": out}


def main() -> None:
    half = json.loads((HERE / "inputs" / "median_order.json").read_text())["apps"]
    print("| app (release, stories) | " + " | ".join(RULES) + " |")
    print("|---|" + "---:|" * len(RULES))
    for app, v in half.items():
        r = red_line(app, v["half_way_release"])
        cells = [f"{r['rules'][k]['red']}" + (f" (+{r['rules'][k]['beyond_column']}, later {r['rules'][k]['need_later_column']})"
                                              if k != "column" else "") for k in RULES]
        print(f"| {app} ({r['release']}, {r['n']}) | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
