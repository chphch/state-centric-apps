"""The analysis of README §지표 and §분석, from the graded sessions (grade.py rows). Code only; the numbers go to results.md.

Per app and over all apps, per condition: the bugs, the share found, the share fixed, what the session read and how long
it took. The two conditions are compared on the same bugs with the exact test on the pairs that differ (McNemar's, exact
binomial); the read and the time as the median of the per-bug difference with a bootstrap 95% interval. By bug type and
by shape of the difference: the share and its Wilson interval, no test. For the ten bugs run three times: how often the
three sessions gave the same verdict."""
from __future__ import annotations

import math
import statistics
from typing import Any

from . import common

CONDITIONS = ("trace", "process")


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact p of b and c discordant pairs (b: only the first condition succeeded, c: only the second)."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def bootstrap_median(values: list[float], seed: str, n: int = 10000) -> tuple[float, float, float]:
    """(median, low, high) of the median with a percentile bootstrap 95% interval."""
    if not values:
        return (float("nan"),) * 3
    rng = common.seeded("bootstrap", seed)
    meds = sorted(statistics.median(rng.choices(values, k=len(values))) for _ in range(n))
    return statistics.median(values), meds[int(0.025 * n)], meds[int(0.975 * n) - 1]


def first_runs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The first session of each bug and condition (rep 0): the main result. The repeats only go to consistency."""
    return [r for r in rows if r.get("rep", 0) == 0]


def by_bug(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for r in first_runs(rows):
        out.setdefault(r["bug"], {})[r["condition"]] = r
    return out


def paired(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    return {b: c for b, c in by_bug(rows).items() if all(k in c for k in CONDITIONS)}


def rate(rows: list[dict[str, Any]], field: str) -> dict[str, Any]:
    k, n = sum(1 for r in rows if r[field]), len(rows)
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": k / n if n else None, "low": lo, "high": hi}


def compare_flag(pairs: dict[str, dict[str, dict[str, Any]]], field: str) -> dict[str, Any]:
    b = sum(1 for c in pairs.values() if c["process"][field] and not c["trace"][field])
    cc = sum(1 for c in pairs.values() if c["trace"][field] and not c["process"][field])
    return {"only_process": b, "only_trace": cc, "both": sum(1 for c in pairs.values() if c["trace"][field]
                                                           and c["process"][field]),
            "neither": sum(1 for c in pairs.values() if not c["trace"][field] and not c["process"][field]),
            "p": mcnemar_exact(b, cc)}


def diff_summary(pairs: dict[str, dict[str, dict[str, Any]]], field: str, extra: str | None = None) -> dict[str, Any]:
    """Per-bug (process - trace) of a measure; with `extra`, the process condition's measure plus that field (the time
    the debugging process spent)."""
    d = []
    for c in pairs.values():
        a, b = c["process"].get(field), c["trace"].get(field)
        if a is None or b is None:
            continue
        d.append(a + (c["process"].get(extra) or 0 if extra else 0) - b)
    med, lo, hi = bootstrap_median(d, field + str(extra))
    return {"n": len(d), "median_diff": med, "low": lo, "high": hi}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    first = first_runs(rows)
    out: dict[str, Any] = {"apps": {}}
    for app in [*sorted({r["app"] for r in first}), "all"]:
        sel = [r for r in first if app == "all" or r["app"] == app]
        sub = {"conditions": {}}
        for cond in CONDITIONS:
            rs = [r for r in sel if r["condition"] == cond]
            toks = [r["tool_result_tokens"] for r in rs if r.get("tool_result_tokens") is not None]
            secs = [r["elapsed_seconds"] for r in rs if r.get("elapsed_seconds") is not None]
            proc = [r.get("process_seconds") for r in rs if r.get("process_seconds") is not None]
            sub["conditions"][cond] = {
                "bugs": len(rs), "found": rate(rs, "found"), "fixed": rate(rs, "fixed"),
                "read_tokens_median": statistics.median(toks) if toks else None,
                "seconds_median": statistics.median(secs) if secs else None,
                "process_seconds_median": statistics.median(proc) if proc else None,
                "timed_out": sum(1 for r in rs if r["timed_out"]), "no_answer": sum(1 for r in rs if r["no_answer"]),
                "invalid_type": sum(1 for r in rs if r.get("invalid_type")),
                "type_right_spot_wrong": sum(1 for r in rs if r.get("type_right_spot_wrong"))}
        pairs = paired([r for r in rows if app == "all" or r["app"] == app])
        sub["pairs"] = len(pairs)
        if pairs:
            sub["found_test"], sub["fixed_test"] = compare_flag(pairs, "found"), compare_flag(pairs, "fixed")
            sub["read_diff"] = diff_summary(pairs, "tool_result_tokens")
            sub["time_diff"] = diff_summary(pairs, "elapsed_seconds")
            sub["time_diff_with_process"] = diff_summary(pairs, "elapsed_seconds", "process_seconds")
        out["apps"][app] = sub
    out["by_type"] = {t: {c: rate([r for r in first if r["type"] == t and r["condition"] == c], "found")
                          for c in CONDITIONS} for t in common.TYPES if any(r["type"] == t for r in first)}
    out["by_shape"] = {s: {"bugs": len({r["bug"] for r in first if r["shape"] == s}),
                           **{c: rate([r for r in first if r["shape"] == s and r["condition"] == c], "found")
                              for c in CONDITIONS}} for s in common.SHAPES if any(r["shape"] == s for r in first)}
    process = [r for r in first if r["condition"] == "process" and r.get("diagnosis_correct") is not None]
    out["diagnosis"] = {
        "graded": len(process),
        "wrong_but_found": sum(1 for r in process if not r["diagnosis_correct"] and r["found"]),
        "right_but_not_found": sum(1 for r in process if r["diagnosis_correct"] and not r["found"]),
        "confirmation_correct": sum(1 for r in process if r.get("confirmation_correct"))}
    reps: dict[tuple[str, str], list[bool]] = {}
    for r in rows:
        reps.setdefault((r["bug"], r["condition"]), []).append(bool(r["found"]))
    out["consistency"] = {c: {"bugs": sum(1 for (b, cc), v in reps.items() if cc == c and len(v) >= 3),
                              "same": sum(1 for (b, cc), v in reps.items() if cc == c and len(v) >= 3
                                          and len(set(v)) == 1)} for c in CONDITIONS}
    return out


def fmt_rate(r: dict[str, Any]) -> str:
    return "-" if not r["n"] else f"{r['k']}/{r['n']} ({r['rate']:.0%}; {r['low']:.0%}-{r['high']:.0%})"


def render(summary: dict[str, Any]) -> str:
    """The results table of README §결과 and the supporting numbers, as markdown."""
    lines = ["| app | condition | bugs | found | fixed | read (tokens, median) | time (s, median) |",
             "|---|---|---|---|---|---|---|"]
    for app, sub in summary["apps"].items():
        for cond in CONDITIONS:
            c = sub["conditions"][cond]
            t = c["seconds_median"]
            if cond == "process" and c["process_seconds_median"] is not None:
                t = f"{t:.0f} + {c['process_seconds_median']:.0f} process"
            else:
                t = "-" if t is None else f"{t:.0f}"
            lines.append(f"| {app} | {cond} | {c['bugs']} | {fmt_rate(c['found'])} | {fmt_rate(c['fixed'])} | "
                         f"{c['read_tokens_median'] if c['read_tokens_median'] is not None else '-'} | {t} |")
    allv = summary["apps"].get("all", {})
    if allv.get("pairs"):
        f, x = allv["found_test"], allv["fixed_test"]
        lines += ["", f"Paired over {allv['pairs']} bugs. Found: only process {f['only_process']}, only trace "
                      f"{f['only_trace']}, p = {f['p']:.3g} (exact). Fixed: only process {x['only_process']}, only trace "
                      f"{x['only_trace']}, p = {x['p']:.3g}.",
                  "Read, process minus trace: median {median_diff:.0f} tokens (95% {low:.0f} to {high:.0f}).".format(
                      **allv["read_diff"]),
                  "Time, process minus trace: median {median_diff:.0f} s (95% {low:.0f} to {high:.0f}); with the "
                  "process's own time added: median {m2:.0f} s (95% {l2:.0f} to {h2:.0f}).".format(
                      **allv["time_diff"], m2=allv["time_diff_with_process"]["median_diff"],
                      l2=allv["time_diff_with_process"]["low"], h2=allv["time_diff_with_process"]["high"])]
    lines += ["", "| type | trace found | process found |", "|---|---|---|"]
    for t, v in summary["by_type"].items():
        lines.append(f"| {t} | {fmt_rate(v['trace'])} | {fmt_rate(v['process'])} |")
    lines += ["", "| shape | bugs | trace found | process found |", "|---|---|---|---|"]
    for s, v in summary["by_shape"].items():
        lines.append(f"| {s} | {v['bugs']} | {fmt_rate(v['trace'])} | {fmt_rate(v['process'])} |")
    d = summary["diagnosis"]
    lines += ["", f"Diagnosis (process condition, {d['graded']} graded): wrong but the agent found it {d['wrong_but_found']}; "
                  f"right but the agent did not find it {d['right_but_not_found']}; the process's confirmation was "
                  f"right in {d['confirmation_correct']}."]
    for c, v in summary["consistency"].items():
        lines.append(f"Repeated bugs, {c}: {v['same']} of {v['bugs']} gave the same verdict in all three sessions.")
    return "\n".join(lines) + "\n"
