"""Project trajectory judgments onto Figure 7's registered population, preserving its measured bars.

Unresolved judgments stay unresolved unless a provenance-checked independent audit resolves them.
Figure 2's story-level reference is retained as provenance, but is no longer drawn.
"""
from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
from pathlib import Path
import tempfile

KEY = {"c1": "api", "c2": "same", "c3": "random"}


def review_hash(record: dict) -> str:
    return hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode()).hexdigest()


def resolve(judgments: dict, population: dict, resolutions: dict) -> dict:
    """Apply only agreed decisions about the retained, previously undecided requests."""
    result = copy.deepcopy(judgments)
    seen = set()
    for row in resolutions["cases"]:
        app, cond, cid, sid = (row[k] for k in ("app", "cond", "cid", "sid"))
        identity = app, cond, cid
        pop = population["apps"][app]
        own = result["apps"][app][cond]
        verdict = row["verdict"]
        if (identity in seen or pop["selected"].get(cid) != sid or sid not in pop["kept"]
                or sid not in own["undecided"]):
            raise ValueError(f"{identity}: resolution is duplicated or does not identify a retained unknown")
        if verdict not in ("feasible", "infeasible") or not row.get("reason") or not row.get("evidence"):
            raise ValueError(f"{identity}: resolution needs a decision and evidence")
        for review in ("decision", "check"):
            if row[review].get("verdict") != verdict or not row[review].get("reason"):
                raise ValueError(f"{identity}: independent judgments do not agree")
            digest = row[review].get("source_sha256")
            record = resolutions.get("review_records", {}).get(digest)
            if not record or review_hash(record) != digest:
                raise ValueError(f"{identity}: independent review record does not match its hash")
            content = record["content"]
            matches = [r for r in content["cases"] if r["cond"] == cond and r["cid"] == cid]
            if content["app"] != app or len(matches) != 1 or matches[0]["recommendation"] != verdict:
                raise ValueError(f"{identity}: referenced review does not establish this verdict")
        if not row["decision"].get("source_sha256") or not row["check"].get("source_sha256") \
                or row["decision"]["source_sha256"] == row["check"]["source_sha256"]:
            raise ValueError(f"{identity}: independent review provenance is missing")
        sessions = [resolutions["review_records"][row[r]["source_sha256"]].get("session_id")
                    for r in ("decision", "check")]
        if not all(sessions) or sessions[0] == sessions[1]:
            raise ValueError(f"{identity}: reviews must come from separate sessions")
        if row["basis"] == "replay" and (verdict != "feasible"
                or row["replay"]["verdict"] != "correct" or not row["replay"]["computed"]):
            raise ValueError(f"{identity}: replay did not establish a grounded successful trajectory")
        seen.add(identity)
        del own["undecided"][sid]
        own[verdict][sid] = "resolution: " + row["reason"]
    for app, pop in population["apps"].items():
        for cond in KEY:
            if set(result["apps"][app][cond]["undecided"]) & set(pop["kept"]):
                raise ValueError(f"{app}/{cond}: unresolved requests remain; cannot draw a decided support tick")
    return result


def build(previous: dict, judgments: dict, population: dict) -> dict:
    if previous["analysis"] != population["analysis"]:
        raise ValueError("figure and population use different exclusions")
    if previous["date"] != judgments["date"]:
        raise ValueError("figure and trajectory judgments use different grading dates")
    if previous["source_sha256"]["analysis.json"] != population["plan_sha256"]:
        raise ValueError("population uses a different registered plan")
    result = copy.deepcopy(previous)
    for app in result["apps"]:
        name = app["key"]
        pop = population["apps"][name]
        if previous["source_sha256"][f"{name}/requests/request_set.jsonl"] != pop["requests_sha256"]:
            raise ValueError(f"{name}: request sets differ")
        selected, kept = set(pop["selected"].values()), set(pop["kept"])
        if len(selected) != len(pop["selected"]) or not kept <= selected or len(kept) != app["n"]:
            raise ValueError(f"{name}: invalid story population")
        if "shared_population" in previous or "shared_stories" in app:
            reviewed = {sid: cid for cid, sid in pop["selected"].items() if sid in kept}
            if app.get("shared_stories") != reviewed:
                raise ValueError(f"{name}: reviewed requests differ from the shared story-to-request mapping")
        app["bound"], app["bound_confirmed"], app["bound_undecided"] = {}, {}, {}
        for cond, key in KEY.items():
            own = judgments["apps"][name][cond]
            groups = [set(own[k]) for k in ("feasible", "infeasible", "undecided", "pending")]
            if set.union(*groups) != selected or sum(map(len, groups)) != len(selected):
                raise ValueError(f"{name}/{cond}: judgments do not partition the selected stories")
            if groups[3]:
                raise ValueError(f"{name}/{cond}: unfinished trajectory judgments")
            original = sum(reason == "run" for sid, reason in own["feasible"].items() if sid in kept)
            if original != app["completed"][key]:
                raise ValueError(f"{name}/{cond}: experimental successes differ from the measured bars")
            confirmed, unresolved = len(groups[0] & kept), len(groups[2] & kept)
            app["bound"][key] = confirmed + unresolved
            app["bound_confirmed"][key] = confirmed
            app["bound_undecided"][key] = unresolved
    return result


def correct_witnesses(judgments: dict, population: dict, corrections: dict) -> dict:
    """Withdraw an invalid oracle witness after two independent no-trajectory audits; protect measured runs."""
    result = copy.deepcopy(judgments)
    seen = set()
    for row in corrections["cases"]:
        app, cond, sid = (row[k] for k in ("app", "cond", "sid"))
        identity = app, cond, sid
        own = result["apps"][app][cond]
        previous = own["feasible"].get(sid)
        if (identity in seen or previous not in ("phase 1", "phase 2")
                or row.get("previous_reason") != previous or row["verdict"] != "infeasible"):
            raise ValueError(f"{identity}: correction must identify an invalid oracle witness, never a measured run")
        seen.add(identity)
        del own["feasible"][sid]
        own["undecided"][sid] = "previous witness withdrawn for independent audit"
    return resolve(result, population, corrections)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--figure", type=Path, required=True)
    p.add_argument("--judgments", type=Path, required=True)
    p.add_argument("--population", type=Path, required=True)
    p.add_argument("--resolutions", type=Path, help="independent audit resolving the retained unknowns")
    p.add_argument("--corrections", type=Path, help="independent audit withdrawing invalid oracle witnesses")
    a = p.parse_args()
    judgments_raw, population_raw = a.judgments.read_bytes(), a.population.read_bytes()
    judgments, population = json.loads(judgments_raw), json.loads(population_raw)
    resolutions_raw = a.resolutions.read_bytes() if a.resolutions else None
    if resolutions_raw is not None:
        resolutions = json.loads(resolutions_raw)
        for name, raw in (("judgments", judgments_raw), ("population", population_raw)):
            if resolutions[f"{name}_sha256"] != hashlib.sha256(raw).hexdigest():
                raise ValueError(f"resolution audit refers to different {name}")
        judgments = resolve(judgments, population, resolutions)
    corrections_raw = a.corrections.read_bytes() if a.corrections else None
    if corrections_raw is not None:
        if resolutions_raw is None:
            raise ValueError("witness corrections require the original resolution audit")
        corrections = json.loads(corrections_raw)
        for name, raw in (("judgments", judgments_raw), ("population", population_raw), ("resolutions", resolutions_raw)):
            if corrections[f"{name}_sha256"] != hashlib.sha256(raw).hexdigest():
                raise ValueError(f"correction audit refers to different {name}")
        judgments = correct_witnesses(judgments, population, corrections)
    with a.figure.with_suffix(".json.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        original = a.figure.read_text()
        previous = json.loads(original)
        for audit in ("resolutions", "corrections"):
            if previous.get("bound_source", {}).get(audit) and getattr(a, audit) is None:
                raise ValueError(f"existing {audit} audit must be supplied; refusing to discard reviewed decisions")
        result = build(previous, judgments, population)
        result["bound_source"] = provenance(a.judgments, judgments_raw, a.population, population_raw)
        if resolutions_raw is not None:
            result["bound_source"].update(resolutions=str(a.resolutions),
                resolutions_sha256=hashlib.sha256(resolutions_raw).hexdigest(),
                rule="Same registered requests, exclusions and expected outcomes as the bars. Successful "
                     "trajectories plus independently audited witnesses; unresolved cases were audited against "
                     "the original task context, interface, initial state and runtime, with focused replays. "
                     "Every retained request is decided. Empirical support estimates, not proven upper bounds. "
                     "Figure 2 keeps its full-story estimates under the same feasibility criterion.")
        if corrections_raw is not None:
            result["bound_source"].update(corrections=str(a.corrections),
                corrections_sha256=hashlib.sha256(corrections_raw).hexdigest())
        with tempfile.NamedTemporaryFile(mode="w", dir=a.figure.parent, delete=False) as temporary:
            temporary.write(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
            pending = Path(temporary.name)
        try:
            if a.figure.read_text() != original:
                raise RuntimeError("figure data changed during the refresh")
            pending.replace(a.figure)
        finally:
            pending.unlink(missing_ok=True)
    for app in result["apps"]:
        print(app["key"], app["n"], app["bound_confirmed"], app["bound"], app["bound_undecided"])


def provenance(judgments_path: Path, judgments_raw: bytes, population_path: Path, population_raw: bytes) -> dict:
    return {
        "kind": "request_trajectory",
        "judgments": str(judgments_path),
        "judgments_sha256": hashlib.sha256(judgments_raw).hexdigest(),
        "population": str(population_path),
        "population_sha256": hashlib.sha256(population_raw).hexdigest(),
        "rule": "Same registered requests and exclusions as the bars. Lower endpoint: successful trajectories; "
                "upper endpoint: those plus unresolved judgments. Excluded: agreed no_place causes or an "
                "agreed no-trajectory judgment. These are empirical support estimates, not proven upper bounds. "
                "Figure 2 keeps its full-story estimates under the same feasibility criterion."
    }


if __name__ == "__main__":
    main()