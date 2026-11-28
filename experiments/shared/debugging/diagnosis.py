"""Step 3's first part (README.md, section 과정, 3단계): the diagnosis, in the format of README.md, section
신고와 진단서의 형식 (exoapp-diagnosis/1), and a Markdown view of it for a reader.

    write(...) -> dict        the diagnosis
    markdown(diagnosis) -> str
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from . import db as D
from .checks import tables_in
from .model import DIAGNOSIS_FORMAT, FIX, Execution, history
from .trace_back import writer_kind

MAX_ROWS = 50  # rows a fix lists


def said(entry: dict[str, Any]) -> str:
    """A developer's answer in words, for the evidence."""
    a = entry["answer"]
    if not isinstance(a, dict):
        return str(a)
    head = {"checks_right": lambda: "right" if a.get("right") else f"not right, {len(a.get('checks') or [])} "
                                                                     "check(s) given instead",
            "promised": lambda: "promised" if a.get("promised") else "not promised",
            "must_hold": lambda: "must hold it" if a.get("must_hold") else "need not hold it",
            "meant": lambda: "what was meant" if a.get("meant") else "not what was meant",
            "which_rule": lambda: f"change {a['rule']}" if a.get("rule") else "a new rule is needed",
            "rare": lambda: "rare: a one-off" if a.get("rare") else "not rare"}.get(entry["kind"], lambda: "")()
    return head + (f" ({a['why']})" if a.get("why") else "")


def evidence(cand: dict[str, Any], diffs: dict[str, dict[str, Any]]) -> list[str]:
    lines = []
    for did in cand["differences"]:
        d = diffs.get(did) or {}
        lines.append(f"The difference ({d.get('shape') or 'no check could be written'}): check {did} failed: "
                     f"{str(d.get('says') or '').rstrip('.')}.")
    lines.append(cand["why"])
    for t in cand.get("tests") or []:
        lines.append(f"{t['test']}: {t['result']}.")
    if cand.get("reason") and cand["reason"] not in " ".join(lines):
        lines.append(f"So: {cand['reason']}.")
    return [" ".join(x.split()) for x in lines]


def rows_of_rule(rid: str, ex: Execution, events: list[dict[str, Any]], schema: Any, copies: Any) -> list[dict]:
    """Rows a rule wrote (before the request or in it) that are still there after the request: when the rule is
    fixed, they are rows its earlier version wrote."""
    past = history(events, ex.lines[1] + 1, schema)
    out = []
    for (table, key), entry in past.items():
        if entry["row"] is None:
            continue
        for col, w in entry["writers"].items():
            kind, wid = writer_kind(w["writer"])
            if kind == "rule" and wid == rid:
                out.append({"table": table, "key": key, "column": col, "writer": rid, "version": w.get("version")})
                break
    if copies is None or not out:
        return out[:MAX_ROWS]
    kept = []
    for r in out[:MAX_ROWS * 2]:
        parts = [p.split("=", 1) for p in r["key"].split(", ") if "=" in p]
        cond = " AND ".join(f"{k}::text = %s" for k, _ in parts)
        got = D.rows(copies.admin, copies.after(), f"SELECT count(*) AS n FROM {r['table']} WHERE {cond}", schema,
                     [v for _, v in parts]) if parts else []
        if got and got[0]["n"]:
            kept.append(r)
    return kept[:MAX_ROWS]


def fix(cand: dict[str, Any], kind: str, ex: Execution, events: list[dict[str, Any]], schema: Any,
        copies: Any) -> dict[str, Any]:
    step, artifact, what = FIX[kind]
    place = cand.get("place")
    rows: list[dict[str, Any]] = []
    if kind == "leftover_rows":
        found = next((t for t in cand.get("tests") or [] if t["test"] == "find_leftover_rows"), {})
        rows = [{k: r.get(k) for k in ("table", "key", "writer", "version")} for r in found.get("rows") or []]
        what = (f"A statement that fixes the rows an earlier version of {place} wrote, which the developer reviews "
                "before it runs; the rules stay as they are.") if place else what
    elif kind == "rule_sentence" and cand["ref"].get("new_rule"):
        tables = tables_in(str((cand["ref"].get("statement") or {}).get("sql") or ""), schema)
        what = (f"A new state rule{' on ' + ', '.join(tables) if tables else ''} that refuses the write (app builder "
                "step 1); step 2 translates it.")
    elif kind in ("rule_sentence", "rule_translation") and place:
        rows = [{k: r.get(k) for k in ("table", "key", "writer", "version")}
                for r in rows_of_rule(place, ex, events, schema, copies)]
        what = (f"The sentence of {place} (app builder step 1); step 2 translates it again." if kind == "rule_sentence"
                else f"Add the failing write as an example of {place} and translate it again (app builder step 2).")
    elif kind == "concurrency_timeout" and cand.get("one_off") is not None:
        what = ("Nothing: the developer counts this failure as rare, so the request is run again." if cand["one_off"]
                else "The framework: the developer counts this failure as frequent, so narrow what the check reads or "
                     "lengthen the time it waits.")
        artifact = "nothing" if cand["one_off"] else "framework"
    elif kind == "state_schema" and place:
        what = f"{place} in the state schema (app builder step 1); the rows that exist move with it."
    elif kind == "state_documentation" and place:
        what = (f"The documentation's item for {place}: make the documentation again from the state spec and register "
                "it (app builder step 3); a description the state spec lacks goes into the state spec first (step 1).")
    elif kind in ("state_code_connection", "library_code") and place:
        item = next((i for i in schema.app_code if i.name == place), None)
        side = item.side if item else None
        if kind == "library_code":
            step = 2 if side == "sql" else 3
            what = (f"The SQL function {place} (app builder step 2)." if side == "sql"
                    else f"The {side or 'library'} code {place} (app builder step 3).")
        else:
            what = (f"What {place} follows and writes back: the library interface's declaration (app builder step 1) "
                    "or the part that connects the code to its table (step 3).")
    return {"step": step, "artifact": artifact, "what": what, "rows": rows}


def write(report: dict[str, Any], ex: Execution, evaluated: list[dict[str, Any]], diffs: list[dict[str, Any]],
          cands: list[dict[str, Any]], top: list[dict[str, Any]], note: str | None, developer: list[dict[str, Any]],
          *, events: list[dict[str, Any]], schema: Any, copies: Any, calls: list[dict[str, Any]],
          provenance: dict[str, Any] | None = None, why_not_found: str | None = None,
          not_a_bug: dict[str, Any] | None = None) -> dict[str, Any]:
    """`developer` is the seat's entries (developer.Seat): each review question with its answer and who gave it."""
    by_id = {d["check"]: d for d in diffs}
    heard = [f"Developer, step {x['step']} ({x['by']}): {x['question']} Answer: {said(x)}." for x in developer]
    causes = []
    for c in top:
        kind = c["verdict"]
        causes.append({"kind": kind, "place": c.get("place") if kind not in ("agent_planning",
                                                                              "concurrency_timeout") else None,
                       "candidate": c["id"], "evidence": evidence(c, by_id) + heard,
                       "fix": fix(c, kind, ex, events, schema, copies)})
    if not_a_bug is not None:
        why_not_found = f"not a bug: {not_a_bug['why']}"
    if not causes and why_not_found is None:
        why_not_found = ("every check passed: the trace shows no difference from the expected result" if not diffs
                         else "every candidate was ruled out by its test")
    return {"format": DIAGNOSIS_FORMAT, "report": report["id"],
            "made_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "found": bool(causes), "causes": causes, "undecided": note if len(causes) > 1 else None,
            "why_not_found": None if causes else why_not_found, "not_a_bug": None if causes else not_a_bug,
            "execution": ex.summary(), "checks": evaluated,
            "differences": [{k: v for k, v in d.items() if k != "line"} | {"line": d.get("line")} for d in diffs],
            "candidates": [{k: v for k, v in c.items() if k not in ("shapes",)} for c in cands],
            "developer": developer, "calls": calls, "code": provenance or {}}


KIND_NAMES = {"state_documentation": "state documentation", "agent_planning": "the agent's planning",
              "state_schema": "state schema", "rule_sentence": "a rule's sentence",
              "rule_translation": "a rule's translation", "leftover_rows": "rows an earlier bug left",
              "state_code_connection": "the connection between state and code", "library_code": "library code",
              "concurrency_timeout": "concurrency or a timeout"}


def markdown(diag: dict[str, Any]) -> str:
    out = [f"# Diagnosis of report {diag['report']}", ""]
    if not diag["found"]:
        out += [f"No cause was confirmed: {diag['why_not_found']}.", ""]
    for i, c in enumerate(diag["causes"], 1):
        head = f"## {'Cause' if len(diag['causes']) == 1 else f'Cause {i}'}: {KIND_NAMES.get(c['kind'], c['kind'])}"
        out += [head + (f", `{c['place']}`" if c.get("place") else ""), "", "Evidence:"]
        out += [f"- {e}" for e in c["evidence"]]
        f = c["fix"]
        out += ["", f"What to fix: {f['what']}" + (f" (app builder step {f['step']})" if f.get("step") and
                                                    f"step {f['step']}" not in f["what"] else "")]
        if f.get("rows"):
            out += ["", "Rows to fix as well:"] + [f"- {r['table']} {r['key']} (written by {r.get('writer')} "
                                                     f"version {r.get('version')})" for r in f["rows"]]
        out.append("")
    if diag.get("undecided"):
        out += [f"The process could not choose between these: {diag['undecided']}.", ""]
    if not diag["causes"] and diag.get("developer"):
        out += ["## The developer's answers", ""]
        out += [f"- Step {x['step']} ({x['by']}): {x['question']} Answer: {said(x)}." for x in diag["developer"]]
        out.append("")
    out += ["## Checks", ""]
    for c in diag["checks"]:
        out.append(f"- {c['id']} ({'passed' if c.get('passed') else 'failed'}): {c.get('says') or c.get('cannot')}")
    out += ["", "## Other candidates", ""]
    named = {c.get("candidate") for c in diag["causes"]}
    for c in diag["candidates"]:
        if c["id"] in named:
            continue
        out.append(f"- {', '.join(c['kinds'])} {c.get('place') or ''}: {c.get('verdict')} — {c.get('reason')}")
    return "\n".join(out).rstrip() + "\n"
