"""The two things this experiment leans on that other work makes or that need a database (README §이 문서에서 쓰는 말):
the Backend (build a version of the app, run statements on it) and the Solver (the user's agent that solves a request).
Everything else in this package is plain code over them, so a test runs it all with fakes (fake.py) and a real run
binds the same calls to casablanca's PostgreSQL (real.py) and to first experiment's agent (solver.py).

An outcome is what a run of statements left: each statement's result and the end state. A request's expected result is
checked the same way for every run, whoever made it (judge)."""
from __future__ import annotations

from typing import Any, Protocol

from .version import Version


class Backend(Protocol):
    """An app and its start state, as the experiment builds and runs versions of it."""

    app: str
    user: str

    def clean(self) -> Version:
        """The bug-free version the experiment starts from."""

    def facts(self, version: Version, user: str) -> str:
        """A text of what the user's start state holds, for the request writer."""

    def render_doc(self, version: Version) -> dict[str, Any]:
        """The state documentation the framework makes from the version's state spec and translated rules."""

    def replay(self, version: Version, statements: list[str], user: str, now: str, *, initial: str | None = None,
               rival: list[str] | None = None, checks: list[str] | None = None) -> dict[str, Any]:
        """The statements in order as `user` through the agent interface on a fresh copy of the start state (`initial`
        names another one) with the clock stopped at `now`. `rival`: statements of another transaction on the same
        rows, run (and committed) right after the first statement of the request's transaction, so its later writes of
        those rows are cancelled; on PostgreSQL the rival gives up on a row lock the transaction already holds
        (real.RIVAL_LOCK_TIMEOUT). `checks`: SELECTs read as the user at the end. Returns
        {"statements": [{"sql", "outcome": "taken"|"refused", "result", "error", "error_kind"}], "state_hash",
        "start_hash", "check_rows": [[row, ...], ...]}."""

    def examples_pass(self, version: Version, rule_id: str) -> dict[str, Any]:
        """Whether the rule's examples (the ones the app builder wrote for it) all pass on this version:
        {"passed": bool, "detail": str}."""

    def stamp(self, version: Version) -> dict[str, Any]:
        """The version's translated rules marked as translated from its state spec (the app builder's step 2 when no
        sentence changed: ../../shared/app_builder/rule_checker.py translate), for a spec changed outside the rules'
        sentences; the app refuses rules stamped for another spec."""

    def retranslate(self, version: Version, rule_ids: list[str], log: Any, stored_only: bool = False) -> Version:
        """The version with the translated rules of `rule_ids` made again from its state spec (the app builder's
        steps 2a-2d for those rules), and its documentation made again."""

    def snapshot_after(self, version: Version, statements: list[str], user: str, now: str, name: str, *,
                       initial: str | None = None) -> str:
        """The state after running the statements, kept as a start state called `name` (what a stale-row bug starts
        from); returns the name."""

    def snapshot_after_owner(self, version: Version, statements: list[str], now: str, name: str, *,
                             initial: str | None = None) -> tuple[str | None, list[dict[str, Any]]]:
        """A developer's correction of rows (README §채점과 판정, 앞선 버그가 남긴 row): the statements run as the
        database's owner in one transaction, with the app's triggers and state constraints, and the state after them is
        kept as a start state called `name`. Returns (name, []), or (None, the errors) when a statement or the COMMIT
        failed: then nothing is kept."""

    def make_trace(self, steps: list[dict[str, Any]], path: Any, keep: str | None = None) -> Any:
        """The server's trace of the steps (each {"version", "initial", "user", "now", "statements", "request_id",
        "rival"}) run in turn with the trace on, in one file; the events' `session` is the step's request id. The last
        step's database is kept as `keep` (the state the trace describes)."""

    def close(self) -> None: ...


class Solver(Protocol):
    """The user's agent (first experiment's state-centric agent) solving one request on a version."""

    def solve(self, version: Version, candidate: dict[str, Any], seed: int) -> dict[str, Any]:
        """{"statements": [sql, ...] the statements it committed, "answer": text or None, "check_rows", "state_hash",
        "start_hash", "outcomes": [...]} for one run of the candidate's request (the candidate's `expected.checks` are
        read at the end). A run that broke is a run with no statements and "ended" naming why."""


def norm_rows(rows: Any) -> list[list[str]]:
    """Rows as sorted lists of texts, so two runs' answers compare as a user reads them (order free)."""
    out = [[("" if v is None else str(v).strip()) for v in (r if isinstance(r, (list, tuple)) else [r])]
           for r in (rows or [])]
    return sorted(out)


def judge(candidate: dict[str, Any], run: dict[str, Any]) -> bool:
    """Whether a run did what the request's expected result says (REQUIREMENTS.md principle 4: by the end state and the
    answer, in code). All of: each check's rows are the expected rows, the answer is the expected one, and for a
    request the app must refuse the state did not change."""
    exp = candidate.get("expected") or {}
    checks = exp.get("checks") or []
    got = run.get("check_rows") or []
    if len(got) < len(checks):
        return False
    for want, rows in zip(checks, got):
        if norm_rows(want.get("rows")) != norm_rows(rows):
            return False
    if exp.get("answer") is not None:
        if str(run.get("answer") or "").strip().lower() != str(exp["answer"]).strip().lower():
            return False
    if exp.get("unchanged") and run.get("state_hash") != run.get("start_hash"):
        return False
    return not run.get("ended") or str(run.get("ended")).startswith("done")


def step_key(s: dict[str, Any]) -> tuple[Any, ...]:
    """What a statement did, as a user sees it: taken or refused, and the rows it gave back."""
    return (s.get("outcome"), s.get("result") if s.get("outcome") == "taken" else None)


def same_outcome(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two runs of the same statements ended alike: every statement did the same thing (taken or refused, the rows it
    returned) and the end state is the same (README §채점과 판정, 다시 실행 기준)."""
    sa, sb = a.get("statements") or [], b.get("statements") or []
    return (len(sa) == len(sb) and all(step_key(x) == step_key(y) for x, y in zip(sa, sb))
            and a.get("state_hash") == b.get("state_hash"))


def unchanged_by(bug_run: dict[str, Any], clean_run: dict[str, Any]) -> bool:
    return same_outcome(bug_run, clean_run)
