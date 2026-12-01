"""Step 3 as a whole (README §버그 묶음을 만드는 순서, 3단계): from the kept request candidates and the spots, the bugs of an
app. For each bug the folder bugs/<id>/ holds the answer key (bug.json), the buggy version (version/), the report
(report.json, report.md), the regression requests split in two halves (reference.jsonl: the report's request, then the
visible half the coding agent may replay, then the hidden half only the grader uses) and, for the types that need it, the
earlier requests the trace must hold (history.json).

How each type picks its report (the failed run the user saw). The user's agent runs a request once on a version
(REQUIREMENTS.md §평가, @user 2026-11-28; candidates.RUN_SEED):

  app-changing types (state schema, rule sentence, translated sql, state-code link, code library): a kept candidate of
  the bug's spot whose recorded statements, replayed on the buggy version, end differently from the clean replay; then
  the user's agent runs it once on the buggy version and fails.
  state documentation: the same but without the replay filter (only the agent reads the document).
  stale row: a trigger's sentence is made wrong (as for a rule sentence); a candidate of that trigger runs on it, the
  rows it leaves are the start state of the bug version (the rule put back); a later request of another spot that the
  agent does in its one run from the clean run's rows and fails in its one run from these is the report.
  agent planning: a candidate the agent failed in its one run on the bug-free version and did when run once more; the
  failed first run is the report.
  concurrency: a kept candidate whose recorded writes, with another transaction on the same rows committing first,
  are cancelled.

The regression requests (README §채점과 판정): the other kept candidates of the bug's place, with no filter (among them
requests the bug-free app must refuse, which keep a fix from widening the rule past what it was: wger 1.0's trial fix
"at most 10" for the bug-free "at most 6" passed when only the report was replayed), and the kept candidates of other
places and the first experiment's requests the bug-free version did in their one run, whose recorded statements end
the same on the buggy version as on the reference (they have nothing to do with the bug). Each group is split in two
by a fixed seed: the visible half the coding agent may replay, the hidden half only the grader uses.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import common, inject as inj, report as rep
from .backend import Backend, Solver, judge, norm_rows, same_outcome
from .candidates import RUN_SEED
from .version import Version

TYPE_CODE = {"state documentation": "doc", "agent planning": "plan", "state schema": "schema",
             "rule sentence": "sentence", "translated sql": "sql", "stale row": "stale", "state-code link": "link",
             "code library": "lib", "concurrency": "conc"}
REGRESSION_MAX = 12
REGRESSION_TRIES = 40


@dataclass
class Ctx:
    app: str
    out: Path
    backend: Backend
    solver: Solver
    llm: common.Llm
    clean: Version
    seed: int = 0
    kept: list[dict[str, Any]] = field(default_factory=list)
    planning: list[dict[str, Any]] = field(default_factory=list)
    extra: list[dict[str, Any]] = field(default_factory=list)  # kept-shaped records from the first experiment
    left_out: dict[str, Any] = field(default_factory=dict)  # common.refinement(app): places the measured bugs avoid
    schema_op: str | None = None  # a state schema bug's change, when one is named (inject.SCHEMA_OPS); else drawn
    conc_way: str = "cancel"  # how a concurrency bug is put in (common.CONCURRENCY_WAYS)
    log: Any = None
    cache: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, **kw: Any) -> "Ctx":
        ctx = cls(**kw)
        for r in common.read_jsonl(ctx.out / "candidates.jsonl"):
            (ctx.kept if r["status"] == "kept" else ctx.planning if r["status"] == "planning" else []).append(r)
        ctx.extra = common.read_jsonl(ctx.out / "first_experiment_kept.jsonl")
        return ctx

    def cands_of(self, bug_type: str, spot_id: str) -> list[dict[str, Any]]:
        return sorted((r for r in self.kept if r["candidate"]["type"] == bug_type
                       and r["candidate"]["spot"] == spot_id), key=lambda r: r["candidate"]["id"])


def replay_of(ctx: Ctx, version: Version, rec: dict[str, Any], **kw: Any) -> dict[str, Any]:
    """The kept candidate's recorded statements on a version, with its checks read at the end. Clean replays are
    kept for the run (the same candidate is replayed on the clean version for every bug)."""
    cand = rec["candidate"]
    key = None
    if version is ctx.clean and not kw:
        key = f"clean|{cand['id']}"
        if key in ctx.cache:
            return ctx.cache[key]
    out = ctx.backend.replay(version, rec["recorded"]["statements"], cand["user"], cand["now"], initial=version.initial,
                             checks=[c["sql"] for c in cand["expected"]["checks"]], **kw)
    if key:
        ctx.cache[key] = out
    return out


def replay_differs(ctx: Ctx, bug: Version, rec: dict[str, Any]) -> bool:
    a, b = replay_of(ctx, bug, rec), replay_of(ctx, ctx.clean, rec)
    return not (same_outcome(a, b) and [norm_rows(r) for r in a.get("check_rows") or []]
                == [norm_rows(r) for r in b.get("check_rows") or []])


def fails_once(ctx: Ctx, version: Version, cand: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    """The user's agent's one run of the request on the version: (it failed, [the run])."""
    run = ctx.solver.solve(version, cand, RUN_SEED)
    run = dict(run, seed=RUN_SEED, success=judge(cand, run))
    return not run["success"], [run]


def regression(ctx: Ctx, bug: Version, ref: Version, places: set[str], report_id: str) -> list[dict[str, Any]]:
    """The regression requests (module docstring), each with its group: "place" for a kept candidate of one of the
    bug's `places` (spot ids, whatever type the candidate was written for) other than the report's, taken whatever the
    buggy version does with it; "other" for a kept candidate of another place or a request of the first experiment,
    taken when its recorded statements end the same on the buggy version as on the reference version."""
    out = []
    own = sorted((r for r in ctx.kept if r["candidate"]["spot"] in places and r["candidate"]["id"] != report_id),
                 key=lambda r: r["candidate"]["id"])
    for rec in own:
        out.append({"candidate": rec["candidate"], "statements": rec["recorded"]["statements"], "group": "place",
                    "reference": replay_of(ctx, ref, rec)})
    pool = sorted([r for r in [*ctx.kept, *ctx.extra] if r["candidate"]["spot"] not in places
                   and r["candidate"]["id"] != report_id], key=lambda r: r["candidate"]["id"])
    common.seeded(ctx.app, ctx.seed, "regression pool", bug.name).shuffle(pool)
    others = 0
    for rec in pool[:REGRESSION_TRIES]:
        a, b = replay_of(ctx, bug, rec), replay_of(ctx, ref, rec)
        if not same_outcome(a, b):
            continue
        out.append({"candidate": rec["candidate"], "statements": rec["recorded"]["statements"], "group": "other",
                    "reference": b})
        others += 1
        if others >= REGRESSION_MAX:
            break
    return out


def halves(app: str, bug_id: str, entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Each group split in two by a seed fixed by the app and the bug: the visible half (the smaller, of an odd
    group) and the hidden half."""
    visible, hidden = [], []
    for group in sorted({e.get("group", "other") for e in entries}):
        es = sorted((e for e in entries if e.get("group", "other") == group), key=lambda e: e["candidate"]["id"])
        common.seeded(app, bug_id, "halves", group).shuffle(es)
        k = len(es) // 2
        visible += es[:k]
        hidden += es[k:]
    return visible, hidden


def state_name(bug_id: str, which: str) -> str:
    """The database the trace of a run (bug or ref) describes, kept for the debugging process and the check of its checks."""
    return ("bl_" + which + "_" + bug_id.replace("-", "_").replace(".", "_"))[:60].lower()


def finish(ctx: Ctx, bug_id: str, key: dict[str, Any], version: Version, ref: Version, cand: dict[str, Any],
           failed: dict[str, Any], clean_run: dict[str, Any] | None, exclude: set[str],
           history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Write the bug's folder and return its record."""
    folder = ctx.out / "bugs" / bug_id
    version.save(folder / "version")
    ref.save(folder / "ref_version")
    report = rep.make_report(cand, failed, clean_run, bug_id=bug_id, initial=version.initial)
    common.write_json(folder / "report.json", report)
    (folder / "report.md").write_text(rep.render(report), encoding="utf-8")
    places = {s for s in (key.get("spot"), cand["spot"]) if s}  # the bug's place and the reported request's
    reg = regression(ctx, version, ref, places | {k.split("|", 1)[1] for k in exclude}, cand["id"])
    visible, hidden = halves(ctx.app, bug_id, reg)
    own = _reference_of_report(ctx, ref, cand)
    rows = [{"role": "report", **own}] + [{"role": "visible", **e} for e in visible] \
        + [{"role": "hidden", **e} for e in hidden]
    common.write_jsonl(folder / "reference.jsonl", rows)
    # what remake needs when the kept databases are gone: the failed run (the callers that ran more write them all
    # after) and the version each earlier request ran on (history/<i>/)
    common.write_json(folder / "failed_runs.json", [failed])
    if history:
        for i, h in enumerate(history):
            if "version" in h:
                h["version"].save(folder / "history" / str(i))
        common.write_json(folder / "history.json", [{k: v for k, v in h.items() if k != "version"} for h in history])
    # the server's trace of what ran: the earlier requests that left rows (on the version that wrote them), then the
    # reported request on the bug's version (with the rival transaction for a concurrency bug)
    steps = [{"version": h["version"], "initial": h.get("initial"), "user": h["user"], "now": h["now"],
              "statements": h["statements"], "request_id": common.opaque(h["candidate"])} for h in history or [] if "version" in h]
    steps.append({"version": version, "initial": version.initial, "user": cand["user"], "now": cand["now"],
                  "statements": list(failed.get("statements") or []), "request_id": common.opaque(cand["id"]),
                  "rival": key.get("rival"), "rival_at": key.get("rival_at")})
    ctx.backend.make_trace(steps, folder / "trace.jsonl", keep=state_name(bug_id, "bug"))
    # the same request done by the bug-free version (the reference), for the second experiment's check of the checks
    rref = [{"version": ref, "initial": ref.initial, "user": cand["user"], "now": cand["now"],
             "statements": own["statements"], "request_id": common.opaque(cand["id"])}]
    ctx.backend.make_trace(rref, folder / "reference_trace.jsonl", keep=state_name(bug_id, "ref"))
    bug = {"id": bug_id, "app": ctx.app, **key, "state_db": state_name(bug_id, "bug"),
           "ref_state_db": state_name(bug_id, "ref"), "report_shape": report["shape"], "candidate": cand["id"],
           "regression": {"visible": len(visible), "hidden": len(hidden),
                          "place": sum(1 for e in reg if e["group"] == "place")},
           "version_digest": version.digest()}
    common.write_json(folder / "bug.json", bug)
    return bug



def remake(backend: Backend, bug_dir: Path, *, clean: Version, out: Path, log: Any = None) -> dict[str, Any]:
    """The bug's trace and kept databases (state_db, ref_state_db and a stale-row bug's two start states) made again
    from its folder, as finish and the type's maker made them: for a bug whose databases are gone with the app's
    PostgreSQL container (run.py retrace). `out` is the app's folder (candidates.jsonl, spots.json, step2/).

    A bug made before finish kept failed_runs.json and history/ for every type is made again from what its maker used:
    agent planning from the candidate's failed run (candidates.jsonl), concurrency from the recorded statements (its
    failed run replays them against the rival), and a stale-row bug's wrong version from its sentence (bug.json
    `after`) translated again, which must be the app builder's stored translation (step2/retranslate-*: no model is
    called, so the version is the one the bug was made with)."""
    bug = common.read_json(bug_dir / "bug.json")
    version, ref = Version.load(bug_dir / "version"), Version.load(bug_dir / "ref_version")
    own = next(r for r in common.read_jsonl(bug_dir / "reference.jsonl") if r["role"] == "report")
    cand = own["candidate"]
    failed = _failed_statements(bug_dir, bug, own, out)
    history = common.read_json(bug_dir / "history.json") if (bug_dir / "history.json").exists() else []
    steps = []
    for i, h in enumerate(history):
        ran_on = _history_version(backend, bug_dir, bug, i, clean, out, log)
        if ran_on is None:
            continue  # not a request of the trace (a concurrency bug's rival runs inside the reported step)
        if bug["type"] == "stale row":  # the start states its maker kept (bug_stale_row, _stale_from)
            backend.snapshot_after(ran_on, h["statements"], h["user"], h["now"], version.initial)
            backend.snapshot_after(clean, h["statements"], h["user"], h["now"], ref.initial)
        steps.append({"version": ran_on, "initial": h.get("initial"), "user": h["user"], "now": h["now"],
                      "statements": h["statements"], "request_id": common.opaque(h["candidate"])})
    steps.append({"version": version, "initial": version.initial, "user": cand["user"], "now": cand["now"],
                  "statements": failed, "request_id": common.opaque(cand["id"]), "rival": bug.get("rival"),
                  "rival_at": bug.get("rival_at")})
    backend.make_trace(steps, bug_dir / "trace.jsonl", keep=state_name(bug["id"], "bug"))
    backend.make_trace([{"version": ref, "initial": ref.initial, "user": cand["user"], "now": cand["now"],
                         "statements": own["statements"], "request_id": common.opaque(cand["id"])}],
                       bug_dir / "reference_trace.jsonl", keep=state_name(bug["id"], "ref"))
    return {"bug": bug["id"], "state_db": state_name(bug["id"], "bug"), "ref_state_db": state_name(bug["id"], "ref"),
            "trace": str(bug_dir / "trace.jsonl"), "steps": len(steps)}


def _failed_statements(bug_dir: Path, bug: dict[str, Any], own: dict[str, Any], out: Path) -> list[str]:
    if (bug_dir / "failed_runs.json").exists():
        return list(common.read_json(bug_dir / "failed_runs.json")[0].get("statements") or [])
    if bug["type"] == "concurrency":
        return list(own["statements"])
    if bug["type"] == "agent planning":
        rec = next((r for r in common.read_jsonl(out / "candidates.jsonl")
                    if r["candidate"]["id"] == bug["candidate"] and r.get("failed")), None)
        if rec is not None:
            return list(rec["failed"].get("statements") or [])
    raise SystemExit(f"{bug['id']}: no failed run kept (failed_runs.json) and none to take from its maker's inputs")


def _history_version(backend: Backend, bug_dir: Path, bug: dict[str, Any], i: int, clean: Version, out: Path,
                     log: Any) -> Version | None:
    """The version the bug's i-th earlier request ran on, or None when it is not a request of the trace."""
    if (bug_dir / "history" / str(i) / "version.json").exists():
        return Version.load(bug_dir / "history" / str(i))
    if bug["type"] != "stale row" or i != 0:
        return None
    spots = common.read_json(out / "spots.json")["ordered"].get("stale row", [])
    spot = next(s for s in spots if s["id"] == bug["spot"])
    v = inj.with_part(clean, dict(spot, type="rule sentence"), bug["after"], bug["id"] + "-rule")
    v = backend.retranslate(v, [spot["id"]], log, stored_only=True)
    v.save(bug_dir / "history" / str(i))  # kept, so the next remake reads it
    return v

def _reference_of_report(ctx: Ctx, ref: Version, cand: dict[str, Any]) -> dict[str, Any]:
    """The report request as the reference version runs it: the recorded statements and what they did."""
    rec = next((r for r in [*ctx.kept, *ctx.planning, *ctx.extra] if r["candidate"]["id"] == cand["id"]), None)
    statements = rec["recorded"]["statements"] if rec else []
    out = ctx.backend.replay(ref, statements, cand["user"], cand["now"], initial=ref.initial,
                             checks=[c["sql"] for c in cand["expected"]["checks"]])
    return {"candidate": cand, "statements": statements, "reference": out}


def skipped(ctx: Ctx, bug_type: str, spot: dict[str, Any] | None, why: str) -> None:
    common.append_jsonl(ctx.out / "skipped.jsonl", {"type": bug_type, "spot": spot and spot["id"], "why": why,
                                                    "tries": (spot or {}).get("failed_tries")})


# ── one bug per type ───────────────────────────────────────────────────────────────────────────────────────────
def candidates_that_see(ctx: Ctx, t: str, spot: dict[str, Any], v: Version) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """The spot's kept candidates the bug can be seen with: for an app-changing type the replay of the recorded
    statements must end differently on the bug; then the user's agent must fail the request in its one run."""
    cands = ctx.cands_of(t, spot["id"])
    if t in common.APP_CHANGING:
        cands = [r for r in cands if replay_differs(ctx, v, r)]
    chosen = []
    for rec in cands:
        ok, runs = fails_once(ctx, v, rec["candidate"])
        if ok:
            chosen.append((rec, runs))
    return chosen


def bug_from_spot(ctx: Ctx, spot: dict[str, Any], bug_id: str) -> dict[str, Any] | None:
    t = spot["type"]
    made = inj.inject(ctx.llm, ctx.backend, ctx.clean, spot, app=ctx.app, seed=ctx.seed, name=bug_id, log=ctx.log,
                      accept=lambda v: candidates_that_see(ctx, t, spot, v), schema_op=ctx.schema_op)
    if made is None:
        skipped(ctx, t, spot, f"no bug could be put in that a request sees ({len(ctx.cands_of(t, spot['id']))} "
                              "candidates)")
        return None
    v: Version = made["version"]
    chosen = made["accepted"]
    rec, runs = chosen[common.seeded(ctx.app, ctx.seed, bug_id, "report").randrange(len(chosen))]
    clean_run = rec["recorded"]
    bug = finish(ctx, bug_id, {"type": t, "spot": spot["id"], **made["record"]}, v, ctx.clean, rec["candidate"],
                 runs[0], clean_run, {f"{t}|{spot['id']}"})
    common.write_json(ctx.out / "bugs" / bug_id / "failed_runs.json", runs)
    return bug


def bug_stale_row(ctx: Ctx, spot: dict[str, Any], bug_id: str) -> dict[str, Any] | None:
    sentence_spot = dict(spot, type="rule sentence")
    earlier = [r for r in ctx.cands_of("stale row", spot["id"])]
    # a change that no earlier request of the trigger sees, or whose wrong rows no later request trips on, makes no
    # report: the next try changes the sentence another way
    made = inj.inject(ctx.llm, ctx.backend, ctx.clean, sentence_spot, app=ctx.app, seed=ctx.seed, name=bug_id + "-rule",
                      log=ctx.log, accept=lambda v: (lambda b: [b] if b else [])(_stale_from(ctx, spot, bug_id, v,
                                                                                               earlier)))
    if made is None:
        skipped(ctx, "stale row", spot, "no change of the trigger whose rows an earlier request leaves wrong and a later "
                                        "request trips on could be put in")
        return None
    rec, bugv, ref, base, lc, later, runs = made["accepted"][0]
    c = rec["candidate"]
    key = {**made["record"], "type": "stale row", "spot": spot["id"], "earlier_candidate": c["id"], "base_initial": base}
    hist = [{"user": c["user"], "now": c["now"], "statements": rec["recorded"]["statements"], "candidate": c["id"],
             "made_by": "the wrong rule " + spot["id"], "version": made["version"], "initial": None}]
    bug = finish(ctx, bug_id, key, bugv, ref, lc, runs[0], later["recorded"],
                 {f"stale row|{spot['id']}", f"{lc['type']}|{lc['spot']}"}, history=hist)
    common.write_json(ctx.out / "bugs" / bug_id / "failed_runs.json", runs)
    return bug


def _stale_from(ctx: Ctx, spot: dict[str, Any], bug_id: str, wrong: Version, earlier: list[dict[str, Any]]
                ) -> tuple[Any, ...] | None:
    """For a wrong trigger: an earlier request whose rows on it differ from the bug-free version's, and a later request
    of another spot the agent does from the base state and fails from the stale one (README 3단계); None when none."""
    for rec in earlier:
        c = rec["candidate"]
        if not replay_differs(ctx, wrong, rec):
            continue
        stale = ctx.backend.snapshot_after(wrong, rec["recorded"]["statements"], c["user"], c["now"], f"stale_{bug_id}")
        base = ctx.backend.snapshot_after(ctx.clean, rec["recorded"]["statements"], c["user"], c["now"],
                                          f"base_{bug_id}")
        bugv = ctx.clean.copy(bug_id)
        bugv.initial = stale
        ref = ctx.clean.copy(bug_id + "-ref")
        ref.initial = base
        if ctx.backend.replay(bugv, [], c["user"], c["now"], initial=stale).get("state_hash") \
                == ctx.backend.replay(ref, [], c["user"], c["now"], initial=base).get("state_hash"):
            continue
        pool = sorted([r for r in ctx.kept if r["candidate"]["spot"] != spot["id"]], key=lambda r: r["candidate"]["id"])
        common.seeded(ctx.app, ctx.seed, bug_id, "later").shuffle(pool)
        for later in pool[:REGRESSION_TRIES]:
            lc = later["candidate"]
            if not (replay_differs_between(ctx, bugv, ref, later)):
                continue
            if not judge(lc, ctx.solver.solve(ref, lc, RUN_SEED)):  # done from the base state in its one run
                continue
            ok, runs = fails_once(ctx, bugv, lc)
            if ok:
                return rec, bugv, ref, base, lc, later, runs
    return None


def replay_differs_between(ctx: Ctx, a: Version, b: Version, rec: dict[str, Any]) -> bool:
    return not same_outcome(replay_of(ctx, a, rec), replay_of(ctx, b, rec))


def bug_planning(ctx: Ctx, index: int, bug_id: str) -> dict[str, Any] | None:
    pool = sorted((r for r in ctx.planning if r["candidate"]["id"] not in ctx.left_out.get("candidates", [])),
                  key=lambda r: r["candidate"]["id"])
    common.seeded(ctx.app, ctx.seed, "planning").shuffle(pool)
    if index >= len(pool):
        skipped(ctx, "agent planning", None, f"only {len(pool)} candidates were done once or twice")
        return None
    rec = pool[index]
    return finish(ctx, bug_id, {"type": "agent planning", "spot": None, "place": None, "method": None,
                                "what": "the documentation is right; the agent's statements were wrong"},
                  ctx.clean.copy(bug_id), ctx.clean, rec["candidate"], rec["failed"], rec["recorded"],
                  {f"{rec['candidate']['type']}|{rec['candidate']['spot']}"})


CANCEL = ("serialization_failure", "deadlock", "timeout")


def touch(sql: str) -> str | None:
    """The rival's form of an UPDATE: the same rows written with the values they hold (`SET c = c`), so the request's
    transaction is cancelled and the rows stay as they were; None for any other statement."""
    u = update_parts(sql)
    return f"UPDATE {u[0]} SET " + ", ".join(f"{c} = {c}" for c in u[1]) + f" {u[2]}" if u else None


def update_parts(sql: str) -> tuple[str, list[str], str] | None:
    """(table, the columns it sets, its WHERE clause) of an UPDATE with a WHERE clause; None for any other statement."""
    import re  # noqa: PLC0415
    m = re.match(r"(?is)^\s*UPDATE\s+(\S+)\s+SET\s+(.*?)\s+(WHERE\s+.*)$", sql.strip().rstrip(";"))
    if not m:
        return None
    parts, depth, cur = [], 0, ""
    for ch in m.group(2):
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    cols = [p.split("=", 1)[0].strip() for p in parts if "=" in p]
    return (m.group(1), cols, m.group(3)) if cols else None


def _literal(value: Any) -> str:
    """A value read back as an SQL literal: NULL, or a quoted text PostgreSQL reads as the column's type."""
    return "NULL" if value is None else "'" + str(value).replace("'", "''") + "'"


def restore(ctx: Ctx, rec: dict[str, Any]) -> list[str] | None:
    """The overwrite way's rival: for each UPDATE of the recorded statements, an UPDATE of the same rows that sets the
    columns it sets back to the values they hold in the start state (read as the request's user); None when a
    statement is not an UPDATE of one row this can read back."""
    c, out = rec["candidate"], []
    for sql in rec["recorded"]["statements"]:
        if not common.writes(sql):
            continue
        u = update_parts(sql)
        if u is None:
            return None  # a write that is not an UPDATE (an INSERT, a DELETE) has no old value to write back
        table, cols, where = u
        got = ctx.backend.replay(ctx.clean, [], c["user"], c["now"], initial=ctx.clean.initial,
                                 checks=[f"SELECT {', '.join(cols)} FROM {table} {where}"])
        rows = (got.get("check_rows") or [[]])[0]
        if len(rows) != 1 or rows[0][:1] == ["error"] or len(rows[0]) != len(cols):
            return None
        out.append(f"UPDATE {table} SET " + ", ".join(f"{col} = {_literal(v)}" for col, v in zip(cols, rows[0]))
                   + f" {where}")
    return ["BEGIN", *out, "COMMIT"] if out else None


def bug_concurrency(ctx: Ctx, index: int, bug_id: str, way: str = "cancel") -> dict[str, Any] | None:
    """A rival transaction of the same user, another session (README step 3, 동시 실행과 시간 초과; common.CONCURRENCY_WAYS),
    on the rows the request's UPDATEs write. The way is kept in bug.json (`way`, and `rival_at` for the replays).

    cancel: right after the first statement of the request's transaction it writes those rows with the values they
    hold and commits, so the request is cancelled and the user sees the rows unchanged (with the request's own writes
    as the rival, the user would see the result they expected, which is no report). The report's run has a statement
    refused with a serialization failure.
    overwrite: right after the request's transaction committed it writes the rows back to the values they held before
    (restore) and commits, so the user's change is gone. Every statement of the request and of the rival is taken: no
    statement is refused and no transaction is cancelled."""
    if way not in common.CONCURRENCY_WAYS:
        raise ValueError(f"no concurrency way {way!r}: {common.CONCURRENCY_WAYS}")
    rival_at = common.WAY_RIVAL_AT[way]
    rival_of = getattr(ctx.backend, "rival_of", None) or (
        lambda st: (lambda t: ["BEGIN", *t, "COMMIT"] if t else None)([x for x in map(touch, st) if x]))
    if way == "cancel":
        make = lambda rec: rival_of(rec["recorded"]["statements"])  # noqa: E731
    else:
        restore_of = getattr(ctx.backend, "restore_of", None)
        make = lambda rec: restore_of(ctx.clean, rec) if restore_of else restore(ctx, rec)  # noqa: E731
    # the same pool and draw for both ways: candidates whose recorded statements hold a write the rival can follow
    pool = [r for r in sorted(ctx.kept, key=lambda r: r["candidate"]["id"]) if r["candidate"]["kind"]
            in ("accept", "write", "trigger") and rival_of(r["recorded"]["statements"])
            and r["candidate"]["id"] not in ctx.left_out.get("candidates", [])]
    common.seeded(ctx.app, ctx.seed, "concurrency").shuffle(pool)
    found = 0
    for rec in pool[:REGRESSION_TRIES]:
        c = rec["candidate"]
        rival = make(rec)
        if not rival:
            continue
        out = replay_of(ctx, ctx.clean, rec, rival=rival, rival_at=rival_at)
        alone = replay_of(ctx, ctx.clean, rec)
        if way == "cancel":
            if not any((s.get("error_kind") in CANCEL) for s in out.get("statements", [])):
                continue
            if any((s.get("error_kind") in CANCEL) for s in alone.get("statements", [])):
                continue  # it fails alone too: not a concurrency failure
        else:
            if any(s.get("outcome") != "taken" for s in [*out.get("statements", []), *out.get("rival", [])]):
                continue  # something was refused or cancelled: not the silent way
            if judge(c, out) or not judge(c, alone):
                continue  # the user still got what they expected, or the request fails alone too
        if found < index:
            found += 1
            continue
        failed = dict(out, statements=[s["sql"] for s in out["statements"]], outcomes=out["statements"])
        what = ("another transaction on the same rows committed first" if way == "cancel" else
                "another session of the same user wrote the rows back right after the request committed")
        return finish(ctx, bug_id, {"type": "concurrency", "spot": None, "place": None, "method": None, "way": way,
                                    "rival": rival, "rival_at": rival_at, "what": what},
                      ctx.clean.copy(bug_id), ctx.clean, c, failed, rec["recorded"], {f"{c['type']}|{c['spot']}"},
                      history=[{"user": c["user"], "now": c["now"], "statements": rival, "candidate": c["id"],
                                "made_by": what}])
    skipped(ctx, "concurrency", None, "no recorded write is cancelled by a rival transaction" if way == "cancel" else
            "no recorded UPDATE is undone by a rival transaction without an error")
    return None


# ── the whole bundle ────────────────────────────────────────────────────────────────────────────────────────────
def build(ctx: Ctx, ordered: dict[str, list[dict[str, Any]]], counts: dict[str, int],
          only: set[str] | None = None) -> list[dict[str, Any]]:
    """Bugs type by type, taking spots in their order until the type has its count or the spots are used up (a spot
    that makes no bug is written to skipped.jsonl with the reason). Already made bugs are kept."""
    bugs = []
    ordered = common.without_left_out(ordered, ctx.left_out)
    for t in common.TYPES:
        if only and t not in only:
            continue
        have = [b for b in (ctx.out / "bugs").glob(f"{ctx.app}-{TYPE_CODE[t]}-*/bug.json")] if (ctx.out / "bugs").exists() else []
        made = len(have)
        bugs += [common.read_json(p) for p in have]
        n_try = 0
        spots = ordered.get(t, [])
        i = 0
        while made < counts.get(t, 0):
            bid = f"{ctx.app}-{TYPE_CODE[t]}-{made + 1:02d}"
            if t == "agent planning":
                b = bug_planning(ctx, made, bid)
                if b is None:
                    break
            elif t == "concurrency":
                b = bug_concurrency(ctx, made, bid, ctx.conc_way)
                if b is None:
                    break
            else:
                if i >= len(spots):
                    break
                spot = spots[i]
                i += 1
                b = bug_stale_row(ctx, spot, bid) if t == "stale row" else bug_from_spot(ctx, spot, bid)
                if b is None:
                    continue
            bugs.append(b)
            made += 1
            n_try += 1
    return bugs
