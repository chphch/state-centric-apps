"""One app's numbers over the three conditions (../README.md §채점 성공률·95% 구간·상한과 맞대기; §결과), by the plan
analysis.json fixed before any agent runs:

  - The stories are those of the request set's requests it keeps (not "excluded"): the same set in all three
    conditions. The stories the experiment leaves out (the trajectory's stories without a kept request, and the
    request writer's left_out.jsonl) are counted and listed, not graded. Every kept request must have one grade for
    the plan's seed in every condition (analysis.json "seeds": one run per request, seed 100; grades.jsonl of each
    condition's folder), none pending (the answer judge, or the expected receipts at the stand-in), and no grade of
    another seed; else this stops with the list of what is missing.
  - A story's success in a condition is its one run's outcome: it is done when every one of its requests is
    "correct" in that run (1), else not (0). A condition's rate is the mean of its stories' successes, each story
    weighing the same. (A plan of more seeds would give each story the share of them it is done in.)
  - The code-only rate is the same with code_verdict in place of verdict: a run the answer judge read counts as a
    failure (principle 4).
  - The 95% interval is the 2.5th and 97.5th percentile (nearest rank) of the plan's "resamples" bootstrap draws from
    its "bootstrap_seed": each draw takes as many features as there are, with replacement, and each drawn feature brings
    all of its stories. One draw serves all three conditions: every rate, the differences between conditions, and the
    rates on the stories the bound counts as supported or not.
  - The bound: per condition, the stories of the set that story_support's judgment counts as supported (inputs/
    supported_sets.json: api for c1, same for c2, random for c3); the rate on those stories and on the others, each with
    its interval from the same draws (a draw with no story on a side leaves that draw out of the side's interval).
    Condition 3 is also split into the stories it received (median order's first N) and the others.
  - Failures by cause: causes.jsonl of each folder (causes.py), runs by final cause; "disputed" is a cause the check
    call did not agree with. Missing when the folder has no causes.jsonl.
  - The analyses decided before any grade (results.md §결과를 보기 전에 정한 분석; the plan's "subsets"): for each
    subset that names the app, every rate, the code-only rates and the differences again on the stories of the set
    without the stories of the requests it lists (for the load mismatches, the union over the condition groups), with
    the same bootstrap over the features that keep a story. A subset whose entry for the app is a string (a list not
    recorded yet) stops the aggregation; a listed request the request set does not have stops it too.
  - The stories evaluated (the plan's "story_limit", the paper's numbers): each app's first k requests of the measured
    plan (the request set's rows not excluded; all of them when there are fewer than k, as for Tasks.org, Zotero and
    Joplin) in the driver's order, the sha256 of "<order_seed>|<app>|<cid>|<seed>" (harness/driver.py order();
    selection() here is the one place the rule is computed). Every number above, the
    left-out counts and the bound are taken over those stories; a grade of a planned request outside them is not
    read. The cids are checked against the driver's runs/<driver_tag>/story_limit.<app>.json and story_limit.jsonl
    when they are there (any entry with the same k that names other cids, or files with no entry of that k, stop
    it). --all-stories gives the pre-registered analysis over every story of the plan instead: it writes
    runs/<A>-every-<D>/aggregate.json and each condition's summary.every.json, and `results --all-stories` writes
    its tables between markers of their own; figure_data.py reads only the story_limit aggregates.
  - A run that never finishes (agent default 2026-11-29, not reviewed by the user; README §채점): a selected request
    with no grade of the plan's seed in a condition, whose every attempt kept in the driver's
    <tag>/<app>/<cond>/.failed/<cid>/seed<n>.* ended at the run limit (harness.json worker_rc 124, the sandbox's code
    past its timeout, after times.agent >= RUN_TIMEOUT), counts as a failed run of that condition (verdict
    "incorrect", decided_by "timeout"; no cause row is asked for it). Attempts the driver's stop or handover ended do
    not count: they are named in --stopped (a file of paths from the tag folder, one a line). An attempt that is
    neither stops the aggregate with what it read, and so do a request with no attempt at all, one whose attempts
    were all stops, and a run folder still there without a grade. The tag folder is --driver-folder, by default
    RUNS_DIR/<the story_limit's driver_tag>; without it the missing grades stop the aggregate as before. Not applied
    with --provisional, which leaves an ungraded request out as "not yet".
  - --provisional, while runs are still being recorded: the stories with one grade of the plan's seed in every
    condition, none pending, are aggregated, and the others are counted and listed instead of stopping. The file says
    "provisional": true; figure_data.py and `results` without --provisional refuse such a file, and `results
    --provisional` writes its tables between markers of their own.

    python3 -I scripts/story_aggregate.py aggregate --app A --runs-dir runs --date D --requests JSONL
            [--left-out JSONL] [--plan analysis.json] [--provisional] [--all-stories] [--driver-folder DIR]
            [--stopped FILE]
                                    # reads runs/<A>-c1|c2|c3-<D>/, writes runs/<A>-all-<D>/aggregate.json and each summary.json
    python3 -I scripts/story_aggregate.py results [--runs-dir runs] [--provisional] [--all-stories]
                                    # the tables of results.md, from the aggregate files

Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
CONDS = ("c1", "c2", "c3")
KEY = {"c1": "api", "c2": "same", "c3": "random"}
NAMES = {"c1": "API agent (original app's API)", "c2": "state-centric agent (same release, ported)",
         "c3": "state-centric agent (first release extended in a random order)"}
PLAN = HERE / "analysis.json"
SETS = HERE / "inputs" / "supported_sets.json"  # the registered three apps; an app added later has its own file


def sets_path(app: str) -> Path:
    """The app's supported sets: the registered file's entry, or inputs/supported_sets.<app>.json for an app added
    later (story_sets.py write --app)."""
    if app in json.loads(SETS.read_text(encoding="utf-8"))["apps"]:
        return SETS
    own = SETS.with_name(f"supported_sets.{app}.json")
    if not own.exists():
        sys.exit(f"{app}: no supported sets in {SETS.name} or {own.name}")
    return own
MEDIAN = HERE / "inputs" / "median_order.json"
DIFFS = (("c2", "c1"), ("c3", "c2"), ("c3", "c1"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def interval(draws: list[float]) -> list[float]:
    ranked = sorted(draws)
    return [ranked[round(0.025 * (len(ranked) - 1))], ranked[round(0.975 * (len(ranked) - 1))]]


def driver_rank(app: str, cid: str, rule: dict[str, Any]) -> str:
    """A request's key in the driver's order (harness/driver.py order(), one seed: one request at a time)."""
    return hashlib.sha256(f"{rule['order_seed']}|{app}|{cid}|{rule['seed']}".encode()).hexdigest()


def selection(app: str, requests: list[dict[str, Any]], rule: dict[str, Any] | None) -> list[str] | None:
    """The cids of the requests evaluated, in the driver's order: the first rule["k"] of the request set's rows not
    excluded (the measured plan, one request a story). None without a rule: every request of the plan."""
    if not rule:
        return None
    kept = [r for r in requests if not r.get("excluded")]
    cids = [r["cid"] for r in kept]
    if len(set(cids)) != len(cids) or len({r["sid"] for r in kept}) != len(cids):
        sys.exit(f"{app}: the plan's requests are not one a story with distinct cids; the story_limit counts requests")
    # an app with fewer requests than k (Tasks.org, Zotero, Joplin): k does not bind, every request is evaluated
    # (../README.md §앱, the Zotero line), in the same order
    return sorted(cids, key=lambda c: driver_rank(app, c, rule))[:rule["k"]]


def check_driver(app: str, chosen: list[str], rule: dict[str, Any], folder: Path) -> dict[str, Any]:
    """The selection against the driver's story_limit files of the app in folder: every entry with the same k must
    name the same cids in the same order, and files with no such entry stop it too. Without any file it says so on
    stderr and records that nothing was checked."""
    single, log = folder / f"story_limit.{app}.json", folder / "story_limit.jsonl"
    if len(chosen) < rule["k"]:  # k does not bind, so the driver kept no story_limit for the app (it runs them all)
        print(f"{app}: {len(chosen)} requests, fewer than k {rule['k']}: every request is evaluated, and the driver "
              "keeps no story_limit to check against", file=sys.stderr)
        return {"checked": False, "folder": str(folder), "why": f"fewer requests than k ({len(chosen)})"}
    if not single.exists() and not log.exists():
        print(f"{app}: no driver story_limit file under {folder}; the selection is not checked against the driver",
              file=sys.stderr)
        return {"checked": False, "folder": str(folder)}
    entries = [(single.name, json.loads(single.read_text(encoding="utf-8")))] if single.exists() else []
    entries += [(f"{log.name} at {r.get('at')}", r) for r in read_jsonl(log) if r.get("app") == app]
    same = [(where, e) for where, e in entries if e.get("k") == rule["k"]]
    if not same:
        sys.exit(f"{app}: the driver's story_limit files under {folder} have no entry with k {rule['k']} "
                 f"(entries: {[e.get('k') for _, e in entries]})")
    for where, e in same:
        if e.get("cids") != chosen:
            theirs = e.get("cids") or []
            first = next((i for i, (a, b) in enumerate(zip(chosen, theirs)) if a != b), min(len(chosen), len(theirs)))
            sys.exit(f"{app}: the selection differs from the driver's {folder / where.split(' at ')[0]} ({where}): "
                     f"{len(chosen)} cids here, {len(theirs)} there, first difference at place {first + 1}; "
                     f"only here {sorted(set(chosen) - set(theirs))[:10]}, "
                     f"only there {sorted(set(theirs) - set(chosen))[:10]}")
    return {"checked": True, "folder": str(folder), "entries": [where for where, _ in same],
            "sha256": {p.name: sha256(p) for p in (single, log) if p.exists()}}


RUN_TIMEOUT = 4 * 3600  # harness/state_runner.py's and api_runner.py's RUN_TIMEOUT (a test checks they agree)
TIMEOUT_RC = 124  # harness/sandbox.py run_worker's exit code for a worker it stopped at its timeout


class CannotTell(Exception):
    pass


def attempt_kind(folder: Path, tag_folder: Path, stopped: set[str]) -> str:
    """How one failed attempt ended: "stop" when --stopped names it (its path from the tag folder), "timeout" when its
    harness.json says the sandbox stopped the worker at RUN_TIMEOUT; else CannotTell, with what it read."""
    rel = folder.relative_to(tag_folder).as_posix()
    if rel in stopped:
        return "stop"
    try:
        h = json.loads((folder / "harness.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CannotTell(f"{rel}: no readable harness.json, and --stopped does not name it") from None
    rc, agent = h.get("worker_rc"), (h.get("times") or {}).get("agent")
    if rc == TIMEOUT_RC and isinstance(agent, (int, float)) and agent >= RUN_TIMEOUT:
        return "timeout"
    raise CannotTell(f"{rel}: worker_rc {rc}, agent {agent} s; not the run limit, and --stopped does not name it")


def timed_out(app: str, cond: str, cids: dict[str, str], seeds: list[int], tag_folder: Path,
              stopped: set[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """The grade rows of the requests (cid -> sid) without a grade whose every attempt ended at the run limit, and
    what keeps the others from being graded."""
    rows, wrong = [], []
    for cid, sid in sorted(cids.items()):
        for seed in seeds:
            where = f"{cond} {cid} seed{seed}"
            if (tag_folder / app / cond / cid / f"seed{seed}").exists():
                wrong.append(f"{where}: its run folder is there but not graded (in flight, or grade it)")
                continue
            attempts = sorted((tag_folder / app / cond / ".failed" / cid).glob(f"seed{seed}.*"))
            if not attempts:
                wrong.append(f"{where}: no grade, no record and no failed attempt")
                continue
            try:
                kinds = [attempt_kind(a, tag_folder, stopped) for a in attempts]
            except CannotTell as e:
                wrong.append(f"{where}: cannot tell how an attempt ended: {e}")
                continue
            if "timeout" not in kinds:
                wrong.append(f"{where}: every attempt was ended by a driver stop or handover; run it again")
                continue
            rows.append({"cid": cid, "sid": sid, "seed": seed, "verdict": "incorrect", "code_verdict": "incorrect",
                         "decided_by": "timeout", "compared": {"outcome": "timeout"},
                         "timeout": {"attempts": [a.relative_to(tag_folder).as_posix() for a in attempts],
                                     "kinds": kinds}})
    return rows, wrong


def load(plan: dict[str, Any], requests: list[dict[str, Any]], grades: dict[str, list[dict[str, Any]]],
         provisional: bool = False) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Each story's feature, class and per-condition rates, and what is missing. With provisional, a story whose
    grades are not all there yet (a request without its one grade, or with a pending one, in some condition) is left
    out of the stories and named in a list of its own (the "not yet" lines of the second value); anything else wrong
    is still in the second value."""
    kept = [r for r in requests if not r.get("excluded")]
    seeds = plan["seeds"]
    missing: list[str] = []
    not_yet: dict[str, list[str]] = {}
    stories: dict[str, dict[str, Any]] = {}
    for r in kept:
        s = stories.setdefault(r["sid"], {"fid": r["fid"], "class": r["class"], "cids": []})
        if (s["fid"], s["class"]) != (r["fid"], r["class"]):
            missing.append(f"{r['sid']}: its requests name different features or classes")
        s["cids"].append(r["cid"])
    known = {r["cid"] for r in kept}
    for cond in CONDS:
        by_run: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for g in grades[cond]:
            by_run.setdefault((g["cid"], g["seed"]), []).append(g)
        missing += [f"{cond} {c} seed{s}: graded but not a kept request" for c, s in sorted(by_run) if c not in known]
        extra = sorted({s for _, s in by_run} - set(seeds))
        if extra:
            missing.append(f"{cond}: seeds {extra} are not the plan's {seeds}")
        for sid, s in stories.items():
            done, code = [], []
            for seed in seeds:
                found = [by_run.get((c, seed)) or [] for c in s["cids"]]
                for c, f in zip(s["cids"], found):
                    if provisional and (not f or (len(f) == 1 and f[0]["decided_by"] == "pending")):
                        not_yet.setdefault(sid, []).append(f"{cond} {c} seed{seed}: "
                                                           + ("not graded yet" if not f else "pending"))
                    elif len(f) != 1:
                        missing.append(f"{cond} {sid} {c} seed{seed}: {len(f)} grades")
                    elif f[0]["decided_by"] == "pending":
                        missing.append(f"{cond} {sid} {c} seed{seed}: waits for the answer judge or expected receipts")
                if all(len(f) == 1 for f in found):
                    done.append(all(f[0]["verdict"] == "correct" for f in found))
                    code.append(all(f[0]["code_verdict"] == "correct" for f in found))
            s.setdefault("rate", {})[cond] = sum(done) / len(seeds)
            s.setdefault("code_rate", {})[cond] = sum(code) / len(seeds)
    if provisional:
        for sid in not_yet:
            del stories[sid]
        return stories, missing + [f"not yet: {sid}: " + "; ".join(v) for sid, v in sorted(not_yet.items())]
    return stories, missing


def bootstrap(plan: dict[str, Any], stories: dict[str, dict[str, Any]], sets: dict[str, set[str]],
              first_n: set[str], app: str) -> dict[str, Any]:
    """Point values and intervals of every number from one set of draws."""
    by_feature: dict[str, list[str]] = {}
    for sid in sorted(stories):
        by_feature.setdefault(stories[sid]["fid"], []).append(sid)
    features = [by_feature[f] for f in sorted(by_feature)]
    # a measure is (name, per-story value, per-story weight): its draw is sum(value) / sum(weight) over the drawn stories
    measures: dict[str, tuple[Any, Any]] = {}
    for c in CONDS:
        measures[f"rate:{c}"] = (lambda s, c=c: s["rate"][c], lambda s: 1.0)
        measures[f"code:{c}"] = (lambda s, c=c: s["code_rate"][c], lambda s: 1.0)
        member = sets[KEY[c]]
        measures[f"supported:{c}"] = (lambda s, c=c, m=member: s["rate"][c] if s["sid"] in m else 0.0,
                                      lambda s, m=member: 1.0 if s["sid"] in m else 0.0)
        measures[f"unsupported:{c}"] = (lambda s, c=c, m=member: s["rate"][c] if s["sid"] not in m else 0.0,
                                        lambda s, m=member: 1.0 if s["sid"] not in m else 0.0)
    measures["received:c3"] = (lambda s: s["rate"]["c3"] if s["sid"] in first_n else 0.0,
                               lambda s: 1.0 if s["sid"] in first_n else 0.0)
    measures["notreceived:c3"] = (lambda s: s["rate"]["c3"] if s["sid"] not in first_n else 0.0,
                                  lambda s: 1.0 if s["sid"] not in first_n else 0.0)
    for s in stories.values():
        s.setdefault("sid", None)
    for sid, s in stories.items():
        s["sid"] = sid
    names = list(measures)
    num = {n: [sum(measures[n][0](stories[sid]) for sid in f) for f in features] for n in names}
    den = {n: [sum(measures[n][1](stories[sid]) for sid in f) for f in features] for n in names}
    total = len(features)
    point = {n: (sum(num[n]) / sum(den[n]) if sum(den[n]) else None) for n in names}
    rng = random.Random(f"{plan['bootstrap_seed']}:{app}")
    draws: dict[str, list[float]] = {n: [] for n in names}
    diff_draws: dict[str, list[float]] = {f"{a}-{b}": [] for a, b in DIFFS}
    for _ in range(plan["resamples"]):
        picked = rng.choices(range(total), k=total)
        value: dict[str, float | None] = {}
        for n in names:
            d = sum(den[n][i] for i in picked)
            value[n] = sum(num[n][i] for i in picked) / d if d else None
            if value[n] is not None:
                draws[n].append(value[n])
        for a, b in DIFFS:
            diff_draws[f"{a}-{b}"].append(value[f"rate:{a}"] - value[f"rate:{b}"])
    cells = {n: {"mean": point[n], "interval": interval(draws[n]) if draws[n] else None, "draws": len(draws[n])}
             for n in names}
    diffs = {k: {"mean": point[f"rate:{k.split('-')[0]}"] - point[f"rate:{k.split('-')[1]}"], "interval": interval(v)}
             for k, v in diff_draws.items()}
    return {"features": total, "cells": cells, "differences": diffs}


def cause_counts(cond_dir: Path, grades: list[dict[str, Any]]) -> dict[str, Any] | None:
    path = cond_dir / "causes.jsonl"
    if not path.exists():
        return None
    causes = {(r["cid"], r["seed"]): r for r in read_jsonl(path)}
    failed = [g for g in grades if g["verdict"] != "correct" and g["decided_by"] != "timeout"]
    missing = [(g["cid"], g["seed"]) for g in failed if (g["cid"], g["seed"]) not in causes]
    if missing:
        raise SystemExit(f"{cond_dir.name}: {len(missing)} failed runs have no cause row, e.g. {missing[:3]}")
    runs = Counter(causes[(g["cid"], g["seed"])]["final"] for g in failed)
    chosen = Counter(causes[(g["cid"], g["seed"])]["cause"] for g in failed)
    out = {"failed_runs": len(failed), "by_final_cause": dict(sorted(runs.items())),
           "by_chosen_cause": dict(sorted(chosen.items())), "disputed": runs.get("disputed", 0)}
    timeouts = sum(g["decided_by"] == "timeout" for g in grades)
    if timeouts:  # failed at the run limit: no end state to choose a cause from
        out["timeouts"] = timeouts
    return out


def subsets(plan: dict[str, Any], app: str, requests: list[dict[str, Any]], provisional: bool
            ) -> dict[str, set[str] | str]:
    """The plan's subsets that name the app: the requests each leaves out (for a subset listed by condition group, the
    union of its groups' lists), or the text of one not recorded yet (which stops the aggregation unless provisional)."""
    known = {r["cid"] for r in requests}
    out: dict[str, set[str] | str] = {}
    for name, sub in (plan.get("subsets") or {}).items():
        entry = sub["apps"].get(app)
        if entry is None:
            continue
        if isinstance(entry, str):
            if not provisional:
                sys.exit(f"{name} of {app} is not recorded yet ({entry}): record it in the plan before aggregating")
            out[name] = entry
            continue
        cids = set(entry["requests"]) if "requests" in entry else \
            {c for group in entry.values() for part in group.values() for c in part["requests"]}
        unknown = sorted(cids - known)
        if unknown:
            sys.exit(f"{name} of {app} lists requests the request set does not have: {unknown}")
        out[name] = cids
    return out


def subset_result(plan: dict[str, Any], app: str, name: str, cids: set[str] | str, requests: list[dict[str, Any]],
                  stories: dict[str, dict[str, Any]], sets: dict[str, set[str]], first_n: set[str]) -> dict[str, Any]:
    """One analysis decided before any grade: every number again on the stories without those of the subset's
    requests (draws seeded by the app and the subset's name)."""
    if isinstance(cids, str):
        return {"pending": cids}
    kept = [r for r in requests if not r.get("excluded")]
    drop = {r["sid"] for r in kept if r["cid"] in cids}
    rest = {sid: s for sid, s in stories.items() if sid not in drop}
    res = bootstrap(plan, rest, sets, first_n, f"{app}:{name}")
    cells = res["cells"]
    return {"requests_listed": len(cids), "requests_listed_in_the_set": len(cids & {r["cid"] for r in kept}),
            "stories_left_out": len(drop & set(stories)), "stories": len(rest), "features": res["features"],
            "conditions": {c: {"success": {k: cells[f"rate:{c}"][k] for k in ("mean", "interval")},
                               "code_only": {k: cells[f"code:{c}"][k] for k in ("mean", "interval")}} for c in CONDS},
            "differences": res["differences"]}


def run_limit(app: str, conds: tuple[str, ...], requests: list[dict[str, Any]], grades: dict[str, list[dict[str, Any]]],
              seeds: list[int], tag_folder: Path | None, stopped_path: Path | None, provisional: bool
              ) -> dict[str, list[str]]:
    """The requests that failed at the run limit, added to grades (each condition's list) as failed runs; it stops on
    an ungraded request it cannot settle (timed_out). Nothing with provisional, or without the tag folder (the missing
    grades then stop load() as before). Returns condition -> the cids so graded."""
    if provisional or tag_folder is None or not tag_folder.is_dir():
        return {}
    stopped = {x.strip() for x in stopped_path.read_text(encoding="utf-8").splitlines() if x.strip()} \
        if stopped_path else set()
    kept = {r["cid"]: r["sid"] for r in requests if not r.get("excluded")}
    out, wrong = {}, []
    for c in conds:
        graded = {g["cid"] for g in grades[c] if g["seed"] in seeds}
        lacking = {cid: sid for cid, sid in kept.items() if cid not in graded}
        if not lacking:
            continue
        rows, bad = timed_out(app, c, lacking, seeds, tag_folder, stopped)
        grades[c] += rows
        wrong += bad
        if rows:
            out[c] = sorted({r["cid"] for r in rows})
    if wrong:
        sys.exit(f"{app}: {len(wrong)} selected runs have no grade and are not failures at the run limit:\n"
                 + "\n".join(wrong[:50]))
    return out


def aggregate(app: str, runs_dir: Path, date: str, requests_path: Path, left_out_path: Path | None,
              plan_path: Path, provisional: bool = False, all_stories: bool = False,
              driver_folder: Path | None = None, stopped_path: Path | None = None) -> dict[str, Any]:
    """One app's aggregate over the plan's story_limit (the paper's numbers), or with all_stories over every story of
    the measured plan (the pre-registered analysis, written beside it under runs/<app>-every-<date>/)."""
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    requests = read_jsonl(requests_path)
    rule = None if all_stories else plan.get("story_limit")
    picked = selection(app, requests, rule)
    planned = {r["cid"] for r in requests if not r.get("excluded")}
    outside = planned - set(picked) if picked is not None else set()
    limit = plan.get("story_limit")
    tag_folder = driver_folder or (runs_dir / limit["driver_tag"] if limit else None)
    driver = check_driver(app, picked, rule, tag_folder) if picked is not None else None
    full_requests = requests
    requests = [r for r in requests if r["cid"] not in outside]  # the excluded rows stay, as in the whole set
    chosen = subsets(plan, app, full_requests, provisional)
    dirs = {c: runs_dir / f"{app}-{c}-{date}" for c in CONDS}
    grades = {c: read_jsonl(dirs[c] / "grades.jsonl") for c in CONDS}
    empty = [c for c in CONDS if not grades[c]]
    if empty:
        sys.exit(f"no grades.jsonl in {[str(dirs[c]) for c in empty]}")
    grades = {c: [g for g in grades[c] if g["cid"] not in outside] for c in CONDS}  # a planned request not evaluated
    timeouts = run_limit(app, CONDS, requests, grades, plan["seeds"], tag_folder, stopped_path, provisional)
    stories, missing = load(plan, requests, grades, provisional)
    not_yet = [m[len("not yet: "):] for m in missing if m.startswith("not yet: ")]
    missing = [m for m in missing if not m.startswith("not yet: ")]
    if missing:
        sys.exit(f"not everything planned is graded ({len(missing)}):\n" + "\n".join(missing[:50]))
    grades = {c: [g for g in grades[c] if g.get("sid") in stories] for c in CONDS}  # provisional: the stories kept
    sets_file = sets_path(app)
    committed = json.loads(sets_file.read_text(encoding="utf-8"))
    app_sets = committed["apps"][app]
    sets = {k: set(v) for k, v in app_sets["sets"].items()}
    first_n = set(json.loads(MEDIAN.read_text(encoding="utf-8"))["apps"][app]["stories"])
    trajectory_stories = {s for v in app_sets["sets"].values() for s in v}  # at least the supported ones; total below
    result = bootstrap(plan, stories, sets, first_n, app)
    in_set = set(stories)
    left_rows = read_jsonl(left_out_path) if left_out_path else []
    kept_sids = {r["sid"] for r in full_requests if not r.get("excluded")}
    excluded = [r for r in full_requests if r.get("excluded")]
    out: dict[str, Any] = {
        "app": app, "date": date, "aggregate_code_sha256": sha256(Path(__file__)), "plan": str(plan_path.name),
        "plan_sha256": sha256(plan_path), "supported_sets_sha256": sha256(sets_file),
        "story_support_commit": committed["story_support_commit"], "requests_sha256": sha256(requests_path),
        "seeds": plan["seeds"], "resamples": plan["resamples"], "bootstrap_seed": plan["bootstrap_seed"],
        "half_way_release": app_sets["half_way_release"], "N": app_sets["N"],
        "trajectory_stories": app_sets["stories"], "stories": len(in_set), "features": result["features"],
        "all_stories": picked is None,
        "selection": None if picked is None else {"rule": rule, "planned": len(planned), "evaluated": len(picked),
                                                  "cids": picked, "driver_check": driver},
        "x_stories": sum(s["class"] == "X" for s in stories.values()),
        "left_out": {"stories": app_sets["stories"] - len(kept_sids), "requests_excluded": len(excluded),
                     "outside_story_limit": len(outside),
                     "left_out_rows": len(left_rows),
                     "by_reason": dict(Counter((r.get("rule") or r.get("exclude_reason") or "")[:80] for r in
                                               (left_rows or excluded)))},
        "bound": {KEY[c]: len(sets[KEY[c]] & in_set) for c in CONDS},
        "timeouts": timeouts,
        "grades_sha256": {c: sha256(dirs[c] / "grades.jsonl") for c in CONDS},
        "conditions": {}, "differences": result["differences"],
        "analyses": {name: subset_result(plan, app, name, cids, requests, stories, sets, first_n)
                     for name, cids in chosen.items()},
    }
    if provisional:
        out["provisional"] = True
        out["not_yet"] = {"stories": len(not_yet), "lines": not_yet}
    cells = result["cells"]
    for c in CONDS:
        out["conditions"][c] = {
            "name": NAMES[c], "key": KEY[c],
            "success": {k: cells[f"rate:{c}"][k] for k in ("mean", "interval")},
            "code_only": {k: cells[f"code:{c}"][k] for k in ("mean", "interval")},
            "on_supported": {**{k: cells[f"supported:{c}"][k] for k in ("mean", "interval", "draws")},
                             "stories": len(sets[KEY[c]] & in_set)},
            "on_unsupported": {**{k: cells[f"unsupported:{c}"][k] for k in ("mean", "interval", "draws")},
                               "stories": len(in_set - sets[KEY[c]])},
            "judged_runs": sum(g["decided_by"] == "answer_judge" for g in grades[c]),
            "verdicts": dict(Counter(g["compared"].get("outcome") or g["verdict"] for g in grades[c])),
            "causes": cause_counts(dirs[c], grades[c]),
            "per_story": {sid: {"fid": s["fid"], "class": s["class"], "rate": s["rate"][c], "code_rate": s["code_rate"][c]}
                          for sid, s in sorted(stories.items())},
        }
    out["conditions"]["c3"]["received"] = {**{k: cells["received:c3"][k] for k in ("mean", "interval", "draws")},
                                           "stories": len(first_n & in_set)}
    out["conditions"]["c3"]["not_received"] = {**{k: cells["notreceived:c3"][k] for k in ("mean", "interval", "draws")},
                                               "stories": len(in_set - first_n)}
    all_dir = runs_dir / f"{app}-{'every' if picked is None and all_stories else 'all'}-{date}"
    all_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(out, ensure_ascii=False, indent=1) + "\n"
    (all_dir / "aggregate.json").write_text(text, encoding="utf-8")
    agg_hash = hashlib.sha256(text.encode()).hexdigest()
    for c in CONDS:  # each condition's summary.json: its slice, and the joint file it was drawn with
        summary = {"app": app, "cond": c, "date": date, "aggregate_sha256": agg_hash,
                   **({"provisional": True} if provisional else {}), "all_stories": picked is None,
                   "stories": len(in_set),
                   "features": result["features"], "x_stories": out["x_stories"], "bound_stories": out["bound"][KEY[c]],
                   "seeds": plan["seeds"], "resamples": plan["resamples"], "bootstrap_seed": plan["bootstrap_seed"],
                   "grades_sha256": out["grades_sha256"][c],
                   **{k: v for k, v in out["conditions"][c].items() if k != "per_story"},
                   "per_story": out["conditions"][c]["per_story"]}
        name = "summary.every.json" if all_stories else "summary.json"
        (dirs[c] / name).write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{app}: {len(in_set)} stories from {result['features']} features"
          + (f" (provisional: {len(not_yet)} stories not graded in every condition yet)" if provisional else "")
          + f"; wrote {all_dir / 'aggregate.json'} and the three summary.json")
    return out


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.1f}"


def cell(d: dict[str, Any]) -> str:
    return f"{pct(d['mean'])}% ({pct(d['interval'][0])}–{pct(d['interval'][1])})" if d.get("interval") else f"{pct(d['mean'])}%"


def markers(provisional: bool = False, all_stories: bool = False) -> tuple[str, str]:
    """The begin and end lines of a block of results.md: the story_limit's final and provisional blocks, and the
    every-story (--all-stories) final and provisional blocks."""
    name = "story_aggregate" + (":all_stories" if all_stories else "") + (":provisional" if provisional else "")
    flags = (" --all-stories" if all_stories else "") + (" --provisional" if provisional else "")
    return (f"<!-- {name}:begin (written by scripts/story_aggregate.py results{flags}; do not edit by hand) -->",
            f"<!-- {name}:end -->")


BEGIN, END = markers()
PBEGIN, PEND = markers(provisional=True)
ANALYSES = {"without_developer_seen": "without the requests the developer seat saw",
            "without_load_mismatch": "without the requests that rely on a load mismatch"}


def stories_line(aggs: list[dict[str, Any]]) -> str:
    """Which stories the block's numbers are over."""
    if all(a.get("all_stories") for a in aggs):
        return ("Stories: every story of each app's measured plan (the pre-registered analysis; `aggregate "
                "--all-stories`): " + ", ".join(f"{a['app']} {a['stories']}" for a in aggs) + ".")
    return ("Stories: each app's first k of the measured plan's requests in the driver's order (analysis.json "
            "story_limit): " + ", ".join(
                f"{a['app']} {a['selection']['evaluated']} of {a['selection']['planned']}"
                + ("" if a["selection"]["driver_check"]["checked"] else " (not checked against the driver's file)")
                for a in aggs) + ".")


def results_text(aggs: list[dict[str, Any]], provisional: bool = False, all_stories: bool = False) -> str:
    begin, end = markers(provisional, all_stories)
    head = "## " if not (provisional or all_stories) else "### "
    lines = [begin, "", stories_line(aggs), ""]
    if provisional:
        lines += ["Provisional (" + ", ".join(f"{a['app']} aggregated {a['date']}" for a in aggs) + "): only the stories "
                  "graded in all three conditions; " + ", ".join(f"{a['app']} {a['not_yet']['stories']} stories not yet"
                                                                 for a in aggs) + ".", ""]
    lines += [head + "Story success by condition (mean over stories; 95% interval from the feature bootstrap)", "",
             "| app | stories (X) | features | c1: API agent | c2: same release, ported | c3: extended, random order | c2 − c1 | c3 − c2 | c3 − c1 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for a in aggs:
        c, d = a["conditions"], a["differences"]
        lines.append(f"| {a['app']} | {a['stories']} ({a['x_stories']}) | {a['features']} | " + " | ".join(
            cell(c[k]["success"]) for k in CONDS) + " | " + " | ".join(cell(d[k]) for k in ("c2-c1", "c3-c2", "c3-c1")) + " |")
    lines += ["", head + "Code-only success (an answer the answer-reading call read counts as a failure)", "",
              "| app | c1 | c2 | c3 | runs the answer-reading call read (c1, c2, c3) |", "|---|---|---|---|---|"]
    for a in aggs:
        c = a["conditions"]
        lines.append(f"| {a['app']} | " + " | ".join(cell(c[k]["code_only"]) for k in CONDS) + " | "
                     + ", ".join(str(c[k]["judged_runs"]) for k in CONDS) + " |")
    lines += ["", head + "Against the LLM-judged bound (success on the stories the judgment counts as supported, and on the others)", "",
              "| app | condition | bound (stories of the set) | success on supported | success on the others |", "|---|---|---|---|---|"]
    for a in aggs:
        for k in CONDS:
            c = a["conditions"][k]
            lines.append(f"| {a['app']} | {k} | {c['on_supported']['stories']} of {a['stories']} | {cell(c['on_supported'])} | "
                         f"{cell(c['on_unsupported'])} ({c['on_unsupported']['stories']} stories) |")
    lines += ["", head + "Condition 3 on the stories it received (the median order's first N) and on the others", "",
              "| app | N received | success on received | success on the others |", "|---|---|---|---|"]
    for a in aggs:
        c3 = a["conditions"]["c3"]
        lines.append(f"| {a['app']} | {c3['received']['stories']} | {cell(c3['received'])} | {cell(c3['not_received'])} |")
    lines += ["", head + "Failed runs by cause (cause call; `disputed` = the check call did not agree)", "",
              "| app | condition | failed runs | misread | composed | refused | no_place | disputed | at the run limit |",
              "|---|---|---|---|---|---|---|---|---|"]
    for a in aggs:
        for k in CONDS:
            cz = a["conditions"][k]["causes"]
            if cz is None:
                lines.append(f"| {a['app']} | {k} | (causes not chosen yet) | | | | | | |")
                continue
            b = cz["by_final_cause"]
            lines.append(f"| {a['app']} | {k} | {cz['failed_runs']} | " + " | ".join(
                str(b.get(x, 0)) for x in ("misread", "composed", "refused", "no_place", "disputed"))
                + f" | {cz.get('timeouts', 0)} |")
    lines += ["", head + "The analyses decided before any grade (results.md §결과를 보기 전에 정한 분석)", "",
              "| app | analysis | stories (left out) | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 | code only (c1, c2, c3) |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for a in aggs:
        for name, v in sorted((a.get("analyses") or {}).items()):
            if "pending" in v:
                lines.append(f"| {a['app']} | {ANALYSES.get(name, name)} | (list not recorded yet) | | | | | | | |")
                continue
            c, d = v["conditions"], v["differences"]
            lines.append(f"| {a['app']} | {ANALYSES.get(name, name)} | {v['stories']} ({v['stories_left_out']}) | "
                         + " | ".join(cell(c[k]["success"]) for k in CONDS) + " | "
                         + " | ".join(cell(d[k]) for k in ("c2-c1", "c3-c2", "c3-c1")) + " | "
                         + ", ".join(pct(c[k]["code_only"]["mean"]) for k in CONDS) + " |")
    lines += ["", head + "Stories left out", "",
              "| app | trajectory stories | in the experiment | left out | requests excluded | outside the story_limit "
              "| by reason |",
              "|---|---|---|---|---|---|---|"]
    for a in aggs:
        lo = a["left_out"]
        lines.append(f"| {a['app']} | {a['trajectory_stories']} | {a['stories']} | {lo['stories']} | {lo['requests_excluded']} | "
                     f"{lo.get('outside_story_limit', 0) or '–'} | "
                     + "; ".join(f"{k}: {v}" for k, v in sorted(lo["by_reason"].items())) + " |")
    lines += ["", "Inputs: " + "; ".join(
        f"{a['app']} aggregate over grades {a['grades_sha256']['c1'][:10]}/{a['grades_sha256']['c2'][:10]}/"
        f"{a['grades_sha256']['c3'][:10]}, story_support {a['story_support_commit'][:10]}, {a['resamples']} draws seed "
        f"{a['bootstrap_seed']}" for a in aggs), "", end]
    return "\n".join(lines) + "\n"


def write_results(aggs: list[dict[str, Any]], path: Path, provisional: bool = False, all_stories: bool = False) -> None:
    """The block between its markers (markers()); a file without them gets it appended."""
    begin, end = markers(provisional, all_stories)
    block = results_text(aggs, provisional, all_stories)
    old = path.read_text(encoding="utf-8") if path.exists() else "# Story success at the half-way release: results\n\n"
    if begin in old and end in old:
        head, rest = old.split(begin, 1)
        tail = rest.split(end, 1)[1].lstrip("\n")
        new = head + block + ("\n" + tail if tail else "")
    else:
        new = old.rstrip("\n") + "\n\n" + block
    path.write_text(new, encoding="utf-8")
    print(f"wrote {path}")


def same_stories(aggregate_doc: dict[str, Any], rule: dict[str, Any] | None, all_stories: bool) -> bool:
    """The aggregate is over the stories asked for: every story of the plan (all_stories, or a plan without a
    story_limit), or the plan's story_limit exactly. An aggregate made before story_limit existed has neither key and
    is over neither."""
    if all_stories or not rule:
        return aggregate_doc.get("all_stories") is True
    return aggregate_doc.get("all_stories") is False and (aggregate_doc.get("selection") or {}).get("rule") == rule


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("aggregate")
    g.add_argument("--app", required=True)
    g.add_argument("--runs-dir", type=Path, default=HERE / "runs")
    g.add_argument("--date", required=True)
    g.add_argument("--requests", type=Path, required=True)
    g.add_argument("--left-out", type=Path)
    g.add_argument("--plan", type=Path, default=PLAN)
    g.add_argument("--provisional", action="store_true", help="aggregate the stories graded in every condition so far")
    g.add_argument("--all-stories", action="store_true",
                   help="every story of the measured plan (the pre-registered analysis), not the plan's story_limit")
    g.add_argument("--stopped", type=Path,
                   help="failed attempts the driver's stop or handover ended, paths from the tag folder, one a line")
    g.add_argument("--driver-folder", type=Path,
                   help="the driver's tag folder with story_limit.<app>.json "
                        "(default RUNS_DIR/<the story_limit's driver_tag>)")
    r = sub.add_parser("results")
    r.add_argument("--runs-dir", type=Path, default=HERE / "runs")
    r.add_argument("--date")
    r.add_argument("--out", type=Path, default=HERE / "results.md")
    r.add_argument("--plan", type=Path, default=PLAN)
    r.add_argument("--provisional", action="store_true", help="the provisional aggregate files, into their own block")
    r.add_argument("--all-stories", action="store_true", help="the every-story aggregate files, into their own block")
    a = ap.parse_args()
    if a.cmd == "aggregate":
        aggregate(a.app, a.runs_dir, a.date, a.requests, a.left_out, a.plan, a.provisional, a.all_stories,
                  a.driver_folder, a.stopped)
        return 0
    found = {}
    kind = "every" if a.all_stories else "all"
    for app in ("immich", "listenbrainz", "wger"):
        paths = sorted(a.runs_dir.glob(f"{app}-{kind}-{a.date or '*'}/aggregate.json"))
        if paths:
            found[app] = json.loads(paths[-1].read_text(encoding="utf-8"))
    if not found:
        sys.exit(f"no <app>-{kind}-<date>/aggregate.json under {a.runs_dir}")
    wrong = sorted(app for app, v in found.items() if bool(v.get("provisional")) != a.provisional)
    if wrong:
        sys.exit(f"{', '.join(wrong)}: the latest aggregate file is " + ("not " if a.provisional else "")
                 + "provisional; " + ("drop --provisional" if not a.provisional else "aggregate with --provisional"))
    rule = json.loads(a.plan.read_text(encoding="utf-8")).get("story_limit")
    stale = sorted(app for app, v in found.items() if not same_stories(v, rule, a.all_stories))
    if stale:
        sys.exit(f"{', '.join(stale)}: the latest aggregate file is not over "
                 + ("every story" if a.all_stories else "the plan's story_limit") + "; aggregate again")
    write_results(list(found.values()), a.out, a.provisional, a.all_stories)
    return 0


if __name__ == "__main__":
    sys.exit(main())
