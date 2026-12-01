"""The story-group split of experiment 1 for the paper's §7.2, and the stories each rule leaves out: a breakdown of the
aggregate files, not part of the pre-registered analysis (it is not hashed by inputs/prereg.<app>.json and changes no
rule). Run it on casablanca, where the outputs are; `results` then writes its block of results.md anywhere.

    python3 -I scripts/story_groups.py compute --date D --out JSON [--apps wger listenbrainz] [--runs-dir RUNS]
                                                 [--all-stories] [--without NAME]
    python3 -I scripts/story_groups.py results --json JSON [--out results.md]

compute reads, per app, runs/<app>-all-<date>/aggregate.json (story_aggregate.py; each story's outcome in each
condition, over the plan's story_limit; with --all-stories runs/<app>-every-<date>/, over every story of the plan), inputs/supported_sets.json, and the c1/c2 check file $STORY_SUCCESS_OUT/<app>/c1/checks.jsonl, and splits
the aggregate's stories into
  A: the stories the half-way release's API supports (supported_sets.json "api", the bound of condition 1), and
  B: the others, which the app's developers added in later releases,
each also restricted to the stories whose request has a place at the half-way release (a check row with SELECTs; a
row with "missing" and no SELECT has none). For each set it gives every condition's success rate on those same
stories, and the c2 − c1 and c3 − c1 differences, with the 95% interval of story_aggregate.bootstrap (imported, the
plan's draws, over the features that have a story in the set; draws seeded by the app, the group and the scope).
For each condition it also takes the stories judged supported for that condition (its own set in
supported_sets.json: api, same, random), counts how many have no place for their request at that condition's tables
(the c1/c2 check file for c1 and c2, $STORY_SUCCESS_OUT/<app>/c3/checks.jsonl for c3), and gives that condition's
success rate on the judged-supported stories with a place, with the same bootstrap. It also counts the stories of the §2.2 set (apps/<app>/stories.jsonl) by why they are not in the experiment, one
reason a story (LEFT_OUT below, from the request set's excluded rows and requests/left_out.jsonl's rules,
requests/excluded.jsonl, facts/excluded.jsonl and apps/<app>/held.json; a story of the plan outside the story_limit
is "outside the story limit", the selection taken again by story_aggregate.selection and checked against the
aggregate's). An aggregate marked provisional makes the whole file provisional; `results` writes the file between
markers of its kind (final or provisional, story_limit or every story), after story_aggregate's block of the same
kind. With --without NAME every number is again over the stories of the analysis NAME (the paper's set: the analyses
decided before any grade, figure_data.analysis_set), with draws seeded by the app and NAME too, and the app's rows also
give the analysis's own numbers (checked against the aggregate's), the failed runs by cause of the kept stories, the
stories judged supported or not, and condition 3 on the stories it received and the others; `results` writes that
block between markers of its own, after the block of the same kind over every story evaluated. Standard library.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]  # experiments/story_success
sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_aggregate as agg  # noqa: E402  (the bootstrap and the plan's draws)
import figure_data  # noqa: E402  (analysis_set: the stories an analysis keeps)

SETS = HERE / "inputs" / "supported_sets.json"
MEDIAN = HERE / "inputs" / "median_order.json"


def markers(provisional: bool, all_stories: bool, without: str | None = None, date: str | None = None
            ) -> tuple[str, str]:
    """The begin and end lines of this file's block of results.md, by kind; a final block carries the date of the
    grading it is over, so a later grading's block is added beside the earlier one."""
    name = ("story_groups" + (":all_stories" if all_stories else "") + (f":{without}" if without else "")
            + (":provisional" if provisional else f":{date}:final" if date else ":final"))
    return (f"<!-- {name}:begin (written by scripts/story_groups.py results; do not edit by hand) -->",
            f"<!-- {name}:end -->")

GROUPS = (("A", "the half-way release's API supports"), ("B", "added in later releases"))

# why a story of the §2.2 set is not in the experiment, in this order of precedence:
#   offline sync: apps/<app>/held.json (wger's offline-use features, the user's decision 2026-11-27)
#   a request row the request set excludes: its requests/left_out.jsonl rule by RULE, else its exclude_reason by TEXT
#   no request row: requests/excluded.jsonl's row of the story ("dropped when written"), else facts/excluded.jsonl
RULE = [("only on the user's devices", "files only on the user's devices"),
        ("checks cannot judge the end state", "its check SELECTs cannot be made"),
        ("counts of a catalogue the app ships", "its expected answer counts or lists rows of a catalogue"),
        ("real files needed on the server", "the result needs real photo or video files"),
        ("reference data looked up outside the app", "the result is reference data from outside the app"),
        ("relies on many other users' records", "its expected result relies on a result worked out over many"),
        ("facts table does not give the needed data", "its expected result needs data the facts table does not give")]
TEXT = [("only on the user's devices", r"only on (his|her|the person's) phone|Health Connect|ThinkPad|laptop"),
        ("result lives outside the app", r"feed reader|Feedly|external calendar|outside the app|outside the service|"
                                         r"not in the service|her own note"),
        ("request ambiguous", r"Not settled|does not say|can be read|can mean|two numbers")]
OUTSIDE_WORDS = r"feed reader|Feedly|outside the app|outside the service"


def jl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def out_root() -> Path:
    return Path(os.environ.get("STORY_SUCCESS_OUT") or HERE / "apps")


def no_place(row: dict[str, Any] | None) -> bool:
    return bool(row) and "missing" in row and not row.get("sql")


def app_sets(app: str) -> dict[str, set[str]]:
    path = agg.sets_path(app)
    return {k: set(v) for k, v in json.loads(path.read_text(encoding="utf-8"))["apps"][app]["sets"].items()}


def paper_set(app: str, aggregate: dict, plan: dict, name: str, requests: list[dict]) -> tuple[dict, set, set]:
    """Apps added later have no registered exclusions; all of their evaluated stories remain."""
    if name not in plan.get("subsets", {}):
        raise SystemExit(f"the plan has no analysis {name}")
    if app in plan["subsets"][name]["apps"]:
        return figure_data.analysis_set(app, aggregate, plan, name, requests)
    selected = set(aggregate["selection"]["cids"])
    chosen = agg.selection(app, requests, plan["story_limit"])
    if selected != set(chosen):
        raise SystemExit(f"{app}: the request set differs from the aggregate's selection")
    if any(cids & selected for cids in agg.subsets(plan, app, requests, False).values()):
        raise SystemExit(f"{app}: another registered analysis leaves out evaluated requests")
    kept = set(aggregate["conditions"]["c1"]["per_story"])
    return {**aggregate, "requests_listed": 0, "requests_listed_in_the_set": 0}, kept, set()


def split(app: str, aggregate: dict[str, Any], plan: dict[str, Any], tag: str = "") -> list[dict[str, Any]]:
    sets = app_sets(app)
    first_n = set(json.loads(MEDIAN.read_text(encoding="utf-8"))["apps"][app]["stories"])
    checks = {r["cid"]: r for r in jl(out_root() / app / "c1" / "checks.jsonl")}
    cid = {r["sid"]: r["cid"] for r in jl(out_root() / app / "requests" / "request_set.jsonl") if not r.get("excluded")}
    ps = {c: aggregate["conditions"][c]["per_story"] for c in agg.CONDS}
    stories = {sid: {"fid": v["fid"], "class": v["class"], "rate": {c: ps[c][sid]["rate"] for c in agg.CONDS},
                     "code_rate": {c: ps[c][sid]["code_rate"] for c in agg.CONDS}} for sid, v in ps["c1"].items()}
    rows = []
    for g, _ in GROUPS:
        members = sorted(s for s in stories if (s in sets["api"]) == (g == "A"))
        lacking = [s for s in members if no_place(checks.get(cid[s]))]
        for scope, chosen in (("all", members), ("with a place", [s for s in members if s not in lacking])):
            res = agg.bootstrap(plan, {s: dict(stories[s]) for s in chosen}, sets, first_n, f"{app}:{tag}{g}:{scope}")
            cells, diff = res["cells"], res["differences"]
            rows.append({"app": app, "group": g, "scope": scope, "stories": len(chosen), "features": res["features"],
                         **({"no_place_at_half_way": len(lacking)} if scope == "all" else {}),
                         "success": {c: {k: cells[f"rate:{c}"][k] for k in ("mean", "interval")} for c in agg.CONDS},
                         "differences": {k: diff[k] for k in ("c2-c1", "c3-c1")}})
    return rows


def bounds(app: str, aggregate: dict[str, Any], plan: dict[str, Any], tag: str = "") -> list[dict[str, Any]]:
    """Per condition: its judged-supported stories, how many have no place for their request at its tables, and its
    rate on the ones with a place."""
    sets = app_sets(app)
    first_n = set(json.loads(MEDIAN.read_text(encoding="utf-8"))["apps"][app]["stories"])
    cid = {r["sid"]: r["cid"] for r in jl(out_root() / app / "requests" / "request_set.jsonl") if not r.get("excluded")}
    ps = {c: aggregate["conditions"][c]["per_story"] for c in agg.CONDS}
    stories = {sid: {"fid": v["fid"], "class": v["class"], "rate": {c: ps[c][sid]["rate"] for c in agg.CONDS},
                     "code_rate": {c: ps[c][sid]["code_rate"] for c in agg.CONDS}} for sid, v in ps["c1"].items()}
    rows = []
    for c in agg.CONDS:
        checks = {r["cid"]: r for r in jl(out_root() / app / ("c3" if c == "c3" else "c1") / "checks.jsonl")}
        judged = sorted(s for s in stories if s in sets[agg.KEY[c]])
        placed = [s for s in judged if not no_place(checks.get(cid[s]))]
        res = agg.bootstrap(plan, {s: dict(stories[s]) for s in placed}, sets, first_n, f"{app}:{tag}bound:{c}")
        rows.append({"app": app, "cond": c, "set": agg.KEY[c], "judged_supported": len(judged),
                     "no_place": len(judged) - len(placed), "with_a_place": len(placed), "features": res["features"],
                     "success_with_a_place": {k: res["cells"][f"rate:{c}"][k] for k in ("mean", "interval")}})
    return rows


OUTSIDE_LIMIT = "outside the story limit (not among the first k requests in the driver's order)"


def left_out(app: str, aggregate: dict[str, Any] | None = None) -> dict[str, Any]:
    o = out_root() / app
    stories = jl(HERE / "apps" / app / "stories.jsonl")
    chosen = None
    if aggregate is not None and aggregate.get("selection"):
        rule = aggregate["selection"]["rule"]
        chosen = agg.selection(app, jl(o / "requests" / "request_set.jsonl"), rule)
        if chosen != aggregate["selection"]["cids"]:
            raise SystemExit(f"{app}: the story_limit taken again from {o / 'requests' / 'request_set.jsonl'} differs "
                             f"from the aggregate's")
    held_path = HERE / "apps" / app / "held.json"
    held = set(json.loads(held_path.read_text(encoding="utf-8"))["n"]) if held_path.exists() else set()
    by_sid: dict[str, list[dict[str, Any]]] = {}
    for r in jl(o / "requests" / "request_set.jsonl"):
        by_sid.setdefault(r["sid"], []).append(r)
    rules = {r["cid"]: r["rule"] for r in jl(o / "requests" / "left_out.jsonl")}
    dropped = {r["sid"]: r for r in jl(o / "requests" / "excluded.jsonl")}
    facts = {r["sid"]: r for r in jl(o / "facts" / "excluded.jsonl")}
    count: Counter[str] = Counter()
    unplaced, also_outside = [], []
    for s in stories:
        rs = by_sid.get(s["sid"]) or []
        if any(not r.get("excluded") for r in rs):
            planned = [r["cid"] for r in rs if not r.get("excluded")]
            count["remain" if chosen is None or set(planned) & set(chosen) else OUTSIDE_LIMIT] += 1
        elif s["n"] in held:
            count["offline sync"] += 1
        elif rs:
            r = rs[0]
            rule = rules.get(r["cid"])
            reason = next((name for name, prefix in RULE if rule and rule.startswith(prefix)), None) or \
                next((name for name, rx in TEXT if re.search(rx, r.get("exclude_reason") or "")), None)
            if reason is None:
                unplaced.append(s["sid"])
                reason = "other"
            count[reason] += 1
        elif s["sid"] in dropped or s["sid"] in facts:
            count["request dropped when written (does not cover its story, or the facts give no data)"] += 1
            if re.search(OUTSIDE_WORDS, (dropped.get(s["sid"]) or facts.get(s["sid"]) or {}).get("reason") or ""):
                also_outside.append(s["sid"])
        else:
            unplaced.append(s["sid"])
            count["other"] += 1
    if sum(count.values()) != len(stories):
        raise SystemExit(f"{app}: counted {sum(count.values())} of {len(stories)} stories")
    return {"stories": len(stories), "by_reason": dict(count), "dropped_and_outside": also_outside,
            "other": unplaced}


def analysis_rows(app: str, aggregate: dict[str, Any], plan: dict[str, Any], name: str, an: dict[str, Any],
                  kept: set[str], dropped: set[str], runs_dir: Path, date: str) -> dict[str, Any]:
    """The analysis NAME of one app: its numbers again from the bootstrap (and checked against the aggregate's own, which
    drew the same way), the stories judged supported or not for each condition with how many of them each agent
    completed, condition 3 on the stories it received and the others, and the failed runs of the kept stories by cause."""
    sets = app_sets(app)
    first_n = set(json.loads(MEDIAN.read_text(encoding="utf-8"))["apps"][app]["stories"])
    ps = {c: aggregate["conditions"][c]["per_story"] for c in agg.CONDS}
    stories = {sid: {"fid": ps["c1"][sid]["fid"], "class": ps["c1"][sid]["class"],
                     "rate": {c: ps[c][sid]["rate"] for c in agg.CONDS},
                     "code_rate": {c: ps[c][sid]["code_rate"] for c in agg.CONDS}} for sid in sorted(kept)}
    seed = f"{app}:{name}" if app in plan["subsets"][name]["apps"] else app
    res = agg.bootstrap(plan, stories, sets, first_n, seed)
    cells = res["cells"]
    for c in agg.CONDS:  # the same stories and seed as the aggregate's analysis: the same numbers
        got = {k: cells[f"rate:{c}"][k] for k in ("mean", "interval")}
        if got != an["conditions"][c]["success"]:
            raise SystemExit(f"{app} {c}: the analysis {name} drawn again differs from the aggregate's ({got})")

    def cell(key: str, members: set[str], c: str) -> dict[str, Any]:
        done = sum(stories[s]["rate"][c] for s in members)
        return {"stories": len(members), "completed": round(done), **{k: cells[key][k] for k in ("mean", "interval")}}

    conditions = {}
    for c in agg.CONDS:
        judged = kept & sets[agg.KEY[c]]
        grades = [g for g in agg.read_jsonl(runs_dir / f"{app}-{c}-{date}" / "grades.jsonl") if g.get("sid") in kept]
        conditions[c] = {"supported": cell(f"supported:{c}", judged, c), "unsupported": cell(f"unsupported:{c}", kept - judged, c),
                         "causes": agg.cause_counts(runs_dir / f"{app}-{c}-{date}", grades)}
    got = kept & first_n
    return {"analysis": name, "stories": len(kept), "left_out": len(dropped), "features": res["features"],
            "requests_listed": an["requests_listed"], "requests_listed_in_the_set": an["requests_listed_in_the_set"],
            "success": {c: {k: cells[f"rate:{c}"][k] for k in ("mean", "interval")} for c in agg.CONDS},
            "differences": res["differences"], "conditions": conditions,
            "c3_received": cell("received:c3", got, "c3"), "c3_not_received": cell("notreceived:c3", kept - got, "c3")}


def compute(apps: list[str], runs_dir: Path, date: str, out: Path, all_stories: bool = False,
            without: str | None = None) -> None:
    plan = json.loads(agg.PLAN.read_text(encoding="utf-8"))
    doc: dict[str, Any] = {"date": date, "provisional": False, "all_stories": all_stories,
                           "story_limit": None if all_stories else plan.get("story_limit"), "apps": {}, "rows": [],
                           "bounds": [], "supported_sets_sha256": agg.sha256(SETS), "plan_sha256": agg.sha256(agg.PLAN),
                           "without": without}
    for app in apps:
        path = runs_dir / f"{app}-{'every' if all_stories else 'all'}-{date}" / "aggregate.json"
        a = json.loads(path.read_text(encoding="utf-8"))
        if not agg.same_stories(a, plan.get("story_limit"), all_stories):
            raise SystemExit(f"{path} is not over " + ("every story" if all_stories else "the plan's story_limit")
                             + "; aggregate it again")
        doc["provisional"] = doc["provisional"] or bool(a.get("provisional"))
        doc["apps"][app] = {"aggregate": str(path), "aggregate_sha256": agg.sha256(path), "stories": a["stories"],
                            "supported_sets_sha256": agg.sha256(agg.sets_path(app)),
                            "not_yet": (a.get("not_yet") or {}).get("stories", 0), "left_out": left_out(app, a)}
        tag = ""
        if without:
            requests = agg.read_jsonl(out_root() / app / "requests" / "request_set.jsonl")
            an, kept, dropped = paper_set(app, a, plan, without, requests)
            a = {**a, "conditions": {c: {**a["conditions"][c], "per_story": {
                s: v for s, v in a["conditions"][c]["per_story"].items() if s in kept}} for c in agg.CONDS}}
            doc["apps"][app]["stories"] = len(kept)
            doc["apps"][app]["analysis"] = analysis_rows(app, a, plan, without, an, kept, dropped, runs_dir, date)
            tag = f"{without}:"
        doc["rows"] += split(app, a, plan, tag)
        doc["bounds"] += bounds(app, a, plan, tag)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}")


def pc(d: dict[str, Any]) -> str:
    return f"{100 * d['mean']:.1f} ({100 * d['interval'][0]:.1f}–{100 * d['interval'][1]:.1f})"


REASONS = ["offline sync", "only on the user's devices", "reference data looked up outside the app",
           "result lives outside the app", "checks cannot judge the end state", "real files needed on the server",
           "counts of a catalogue the app ships", "relies on many other users' records",
           "facts table does not give the needed data", "request ambiguous",
           "request dropped when written (does not cover its story, or the facts give no data)", OUTSIDE_LIMIT, "other"]


def analysis_tables(doc: dict[str, Any]) -> list[str]:
    apps = doc["apps"]
    lines = ["", "### Success by condition on the kept stories", "",
             "| app | stories (features), left out | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 |", "|---|---|---|---|---|---|---|---|"]
    for a, v in apps.items():
        x = v["analysis"]
        lines.append(f"| {a} | {x['stories']} ({x['features']}), {x['left_out']} | "
                     + " | ".join(pc(x["success"][c]) for c in agg.CONDS) + " | "
                     + " | ".join(pc(x["differences"][k]) for k in ("c2-c1", "c3-c2", "c3-c1")) + " |")
    lines += ["", "### Stories the bound judges supported or not, and condition 3 on the stories it received", "",
              "Completed / stories, with the rate in % and its 95% interval.", "",
              "| app | condition | judged supported | judged unsupported |", "|---|---|---|---|"]
    for a, v in apps.items():
        for c in agg.CONDS:
            s, u = v["analysis"]["conditions"][c]["supported"], v["analysis"]["conditions"][c]["unsupported"]
            lines.append(f"| {a} | {c} | {s['completed']} / {s['stories']}, {pc(s)} | {u['completed']} / {u['stories']}, {pc(u)} |")
    lines += ["", "| app | c3 on the stories it received | c3 on the others |", "|---|---|---|"]
    for a, v in apps.items():
        r, o = v["analysis"]["c3_received"], v["analysis"]["c3_not_received"]
        lines.append(f"| {a} | {r['completed']} / {r['stories']}, {pc(r)} | {o['completed']} / {o['stories']}, {pc(o)} |")
    lines += ["", "### Failed runs of the kept stories by cause", "",
              "| app | condition | failed runs | no place | composed | misread | refused | disputed |", "|---|---|---|---|---|---|---|---|"]
    for a, v in apps.items():
        for c in agg.CONDS:
            k = v["analysis"]["conditions"][c]["causes"] or {}
            by = k.get("by_final_cause", {})
            lines.append(f"| {a} | {c} | {k.get('failed_runs', '–')} | " + " | ".join(
                str(by.get(n, 0)) for n in ("no_place", "composed", "misread", "refused", "disputed")) + " |")
    return lines


def block(doc: dict[str, Any]) -> str:
    apps = list(doc["apps"])
    without = doc.get("without")
    begin, end = markers(doc["provisional"], bool(doc.get("all_stories")), without, doc["date"])
    limit = doc.get("story_limit")
    over = ("every story of the measured plan" if doc.get("all_stories") or not limit else
            f"each app's first {limit['k']} requests of the measured plan in the driver's order (analysis.json "
            "story_limit)")
    if without:
        over += (f", without the stories of the registered analysis {without} (results.md §결과를 보기 전에 정한 분석; "
                 "the paper states these numbers): " + ", ".join(
                     f"{a} keeps {v['analysis']['stories']} and leaves out {v['analysis']['left_out']}"
                     for a, v in doc["apps"].items()))
    lines = [begin, "", ("Provisional" if doc["provisional"] else "Final") + f" ({doc['date']}), over {over}: "
             + ", ".join(f"{a} {v['stories']} stories graded in all three conditions, {v['not_yet']} not yet"
                         for a, v in doc["apps"].items()) + ". Group A: the stories inputs/supported_sets.json "
             "counts as supported for condition 1 (the half-way release's API); group B: the others. \"No place\": "
             "the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the "
             "feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.", "",
             "### Success by story group", "",
             "| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in doc["rows"]:
        name = dict(GROUPS)[r["group"]]
        lines.append(f"| {r['app']} | {r['group']}: {name}{'' if r['scope'] == 'all' else ', with a place'} | "
                     f"{r['stories']} ({r['features']}) | {r.get('no_place_at_half_way', '–')} | "
                     + " | ".join(pc(r["success"][c]) for c in agg.CONDS) + " | "
                     + " | ".join(pc(r["differences"][k]) for k in ("c2-c1", "c3-c1")) + " |")
    if without:
        lines += analysis_tables(doc)
    lines += ["", "### The judged-supported stories of each condition", "",
              "Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); \"no place\" "
              "by that condition's check file (c1 and c2 share theirs).", "",
              "| app | condition | judged supported | no place | with a place (features) | success on those with a place |",
              "|---|---|---|---|---|---|"]
    for b in doc.get("bounds") or []:
        lines.append(f"| {b['app']} | {b['cond']} | {b['judged_supported']} | {b['no_place']} | {b['with_a_place']} "
                     f"({b['features']}) | {pc(b['success_with_a_place'])} |")
    if not without:  # the §2.2 set and what leaves it is the same for every analysis
        lines += ["", "### Stories of the §2.2 set not in the experiment, one reason a story", "",
                  "| reason | " + " | ".join(apps) + " |", "|---|" + "---|" * len(apps)]
        lines.append("| stories in the §2.2 set (apps/<app>/stories.jsonl) | "
                     + " | ".join(str(doc["apps"][a]["left_out"]["stories"]) for a in apps) + " |")
        for reason in REASONS:
            vals = [doc["apps"][a]["left_out"]["by_reason"].get(reason, 0) for a in apps]
            if any(vals):
                lines.append(f"| {reason} | " + " | ".join(str(v) if v else "–" for v in vals) + " |")
        lines.append("| **stories that remain** | " + " | ".join(
            f"**{doc['apps'][a]['left_out']['by_reason'].get('remain', 0)}**" for a in apps) + " |")
        notes = [f"{a}: {len(v['left_out']['dropped_and_outside'])} of the stories dropped when written are also about a "
                 f"result outside the app ({', '.join(v['left_out']['dropped_and_outside'])})"
                 for a, v in doc["apps"].items() if v["left_out"]["dropped_and_outside"]]
    if not without:
        lines += ["", "Grouped by cause instead of by the record each reason is in, these stories belong to \"result lives "
                  "outside the app\" too: " + "; ".join(notes) + "." if notes else ""]
    lines += ["", "Inputs: " + "; ".join(f"{a} aggregate {v['aggregate_sha256'][:10]}" for a, v in doc["apps"].items())
              + f"; supported_sets {doc['supported_sets_sha256'][:10]}; plan {doc['plan_sha256'][:10]}", "", end]
    return "\n".join(x for x in lines if x is not None) + "\n"


def results(json_path: Path, out: Path) -> None:
    doc = json.loads(json_path.read_text(encoding="utf-8"))
    text = block(doc)
    old = out.read_text(encoding="utf-8")
    begin, end = markers(doc["provisional"], bool(doc.get("all_stories")), doc.get("without"), doc["date"])
    if begin in old and end in old:
        head, rest = old.split(begin, 1)
        tail = rest.split(end, 1)[1].lstrip("\n")
        new = head + text + ("\n" + tail if tail else "")
    else:
        # after the block over every story evaluated when this one is over an analysis's stories, else after story_aggregate's
        anchor = (markers(doc["provisional"], bool(doc.get("all_stories")), None, doc["date"])[1] + "\n"
                  if doc.get("without")
                  else agg.markers(doc["provisional"], bool(doc.get("all_stories")))[1] + "\n")
        if anchor not in old:
            raise SystemExit(f"{out} has neither this block's markers nor the block it follows (story_groups' over every "
                             "story evaluated for --without, story_aggregate's otherwise)")
        new = old.replace(anchor, anchor + "\n" + text, 1)
    out.write_text(new, encoding="utf-8")
    print(f"wrote {out}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compute")
    c.add_argument("--date", required=True)
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--apps", nargs="+", default=["wger", "listenbrainz"])
    c.add_argument("--runs-dir", type=Path, default=None)
    c.add_argument("--all-stories", action="store_true", help="the every-story aggregates (runs/<app>-every-<date>/)")
    c.add_argument("--without", metavar="NAME",
                   help="over the stories of the analysis NAME (the paper's set), not every story evaluated")
    r = sub.add_parser("results")
    r.add_argument("--json", type=Path, required=True)
    r.add_argument("--out", type=Path, default=HERE / "results.md")
    a = ap.parse_args()
    if a.cmd == "compute":
        compute(a.apps, a.runs_dir or out_root() / "runs", a.date, a.out, a.all_stories, a.without)
    else:
        results(a.json, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
