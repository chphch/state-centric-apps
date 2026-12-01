"""A small made-up app for tests and for the parts of a run that do not need a database (README §정할 것: the
pipeline is tested with fakes and run for real on casablanca). The app has numbers by name; a statement is one of

    SET k n | ADD k n | GET k | SETBONUS k n | BEGIN | COMMIT | ROLLBACK

and the version's parts decide what happens: a state constraint `<id>.S1` refuses a commit whose state has k above N
(its SQL reads `WHERE s.k > N`), a column missing from the state spec refuses a statement on it, the code library's
`bonus` function sets the factor SETBONUS multiplies by, and the documentation holds a line per column. A "rival"
transaction (another session that wrote the same name first) makes the commit fail with a serialization failure; a
rival run "after commit" (the overwrite way, common.CONCURRENCY_WAYS) runs its SETs right after the request's commit."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from . import common
from .version import Version

START = {"sets": 3, "weight": 50, "reps": 8}


def h(state: dict[str, int]) -> str:
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()[:16]


def columns(schema: str) -> list[str]:
    return re.findall(r"(?m)^\| `(\w+)` \|", schema)


def make_clean() -> Version:
    schema = "# fake state schema\n\n## fake.t · stored\nOne row.\n\n| column | type | set by | what it holds |\n|---|---|---|---|\n" \
             + "".join(f"| `{c}` | integer | user | the {c} |\n" for c in START) \
             + "\n**State constraints**\n- `t.S1` sets is at most 6. — basis: `x.py#a`\n" \
               "- `t.S2` reps is at most 20. — basis: `x.py#b`\n\n**Triggers**\n- `t.T1` When sets is set, the app " \
               "adds one to reps. — basis: `x.py#c`\n\n## App code\n- `bonus(k, n)` · sql: n times the factor. — " \
               "basis: `x.py#d`\n- `follow_sets` · server: follows fake.t; when sets changes it logs it. — basis: `x.py#e`\n"
    rules = {"format": "exoapp-compiled/2", "rules": {
        "t.S1": {"constraint": {"violations": "SELECT s.id::text AS ident FROM fake.t s WHERE s.sets > 6"},
                 "sentence": "sets is at most 6.", "examples": {"t.S1#1": "pass"}},
        "t.S2": {"constraint": {"violations": "SELECT s.id::text AS ident FROM fake.t s WHERE s.reps > 20"},
                 "sentence": "reps is at most 20.", "examples": {"t.S2#1": "pass"}},
        "t.T1": {"trigger": [{"timing": "before", "events": ["update"], "body": "NEW.reps := OLD.reps + 1;"}],
                 "sentence": "When sets is set, the app adds one to reps.", "examples": {"t.T1#1": "pass"}}},
        "functions": {"bonus": "CREATE FUNCTION fake.bonus(k text, n int) RETURNS int AS 'factor=2'"}}
    v = Version("clean", schema, rules, {}, {"follow_sets.py": "logs=1"}, "start", {})
    v.doc = render_doc(v)
    return v


def render_doc(v: Version) -> dict[str, Any]:
    cols = columns(v.schema)
    return {"usage": "Send SET, ADD, GET statements.", "tables": [{
        "name": "fake.t", "summary": "One row.",
        "doc": "fake.t: One row.\n" + "\n".join(f"| `{c}` | integer | the {c} |" for c in cols)
               + "\n- You may set sets, weight and reps."}]}


def limit(v: Version, rid: str) -> tuple[str, int] | None:
    e = v.rules["rules"].get(rid)
    m = re.search(r"WHERE s\.(\w+) > (\d+)", json.dumps(e)) if e else None
    return (m.group(1), int(m.group(2))) if m else None


class FakeBackend:
    app = "fake"
    user = "u1"

    def __init__(self) -> None:
        self.initials: dict[str, dict[str, int]] = {"start": dict(START)}
        self.calls = 0

    def clean(self) -> Version:
        return make_clean()

    def facts(self, version: Version, user: str) -> str:
        return f"User {user} has sets 3, weight 50, reps 8 at 2026-01-05T10:00:00."

    def render_doc(self, version: Version) -> dict[str, Any]:
        return render_doc(version)

    def run_state(self, version: Version, statements: list[str], initial: str | None, rival: list[str] | None,
                  rival_at: str | None = None) -> tuple[list[dict[str, Any]], dict[str, int], dict[str, int]]:
        state = dict(self.initials[initial or version.initial or "start"])
        start = dict(state)
        known = columns(version.schema)
        factor = int((re.search(r"factor=(\d+)", version.rules["functions"].get("bonus", "")) or [0, 1])[1])
        out, in_tx, pending, rival_done = [], False, dict(state), False
        after_commit = rival_at == "after commit"
        for sql in statements:
            if after_commit and rival and not rival_done and out and out[-1]["outcome"] == "taken" and not in_tx \
                    and out[-1]["sql"].split()[0].upper() in ("COMMIT", "SET", "ADD", "SETBONUS"):
                rival_done = True  # the rival writes its values right after the request's commit
                state = self._overwrite(state, rival)
            parts = sql.split()
            op = parts[0].upper() if parts else ""
            rec: dict[str, Any] = {"sql": sql, "outcome": "taken", "result": None, "error": None, "error_kind": None}
            if op == "BEGIN":
                in_tx, pending = True, dict(state)
            elif op in ("COMMIT", "ROLLBACK"):
                if op == "COMMIT":
                    if rival and not rival_done and not after_commit:
                        rival_done = True
                        for r in rival:
                            rp = r.split()
                            if rp[0].upper() in ("SET", "ADD", "SETBONUS") and rp[1] in state:
                                state[rp[1]] = state[rp[1]] + 1
                        if any(pending.get(k) != start.get(k) and state.get(k) != start.get(k) for k in state):
                            rec.update(outcome="refused", error="could not serialize access", error_kind="serialization_failure")
                            out.append(rec)
                            in_tx = False
                            continue
                    bad = self.violated(version, pending)
                    if bad:
                        rec.update(outcome="refused", error=f"state constraint {bad}")
                    else:
                        state = dict(pending)
                in_tx = False
            elif op in ("SET", "ADD", "SETBONUS") and len(parts) == 3:
                k, n = parts[1], int(parts[2])
                if k not in known:
                    rec.update(outcome="refused", error=f"column {k} does not exist")
                else:
                    target = pending if in_tx else dict(state)
                    new = {"SET": n, "ADD": target[k] + n, "SETBONUS": n * factor}[op]
                    target[k] = new
                    t1 = version.rules["rules"].get("t.T1")
                    if k == "sets" and t1 and "reps" in target:
                        target["reps"] += int((re.search(r"OLD\.reps \+ (\d+)", json.dumps(t1)) or [0, 0])[1])
                    if not in_tx:
                        bad = self.violated(version, target)
                        if bad:
                            rec.update(outcome="refused", error=f"state constraint {bad}")
                        else:
                            state = target
            elif op == "GET" and len(parts) == 2:
                src = pending if in_tx else state
                rec["result"] = str(src.get(parts[1]))
            else:
                rec.update(outcome="refused", error="syntax error")
            out.append(rec)
        if after_commit and rival and not rival_done and out and out[-1]["outcome"] == "taken" and not in_tx \
                and out[-1]["sql"].split()[0].upper() in ("COMMIT", "SET", "ADD", "SETBONUS"):
            state = self._overwrite(state, rival)
        return out, start, state

    @staticmethod
    def _overwrite(state: dict[str, int], rival: list[str]) -> dict[str, int]:
        state = dict(state)
        for r in rival:
            rp = r.split()
            if len(rp) == 3 and rp[0].upper() == "SET" and rp[1] in state:
                state[rp[1]] = int(rp[2])
        return state

    @staticmethod
    def violated(version: Version, state: dict[str, int]) -> str | None:
        for rid in version.rules["rules"]:
            lim = limit(version, rid)
            if lim and lim[0] in state and state[lim[0]] > lim[1]:
                return rid
        return None

    def replay(self, version: Version, statements: list[str], user: str, now: str, *, initial: str | None = None,
               rival: list[str] | None = None, rival_at: str | None = None, checks: list[str] | None = None
               ) -> dict[str, Any]:
        self.calls += 1
        out, start, end = self.run_state(version, statements, initial, rival, rival_at)
        rows = []
        for c in checks or []:
            m = re.match(r"(?i)select (\w+)", c)
            rows.append([[end.get(m.group(1))]] if m else [])
        got = {"statements": out, "state_hash": h(end), "start_hash": h(start), "check_rows": rows}
        if rival:
            got["rival"] = [{"sql": r, "outcome": "taken", "error": None} for r in rival]
        return got

    def examples_pass(self, version: Version, rule_id: str) -> dict[str, Any]:
        lim = limit(version, rule_id)
        want = {"t.S1": ("sets", 6), "t.S2": ("reps", 20)}.get(rule_id)
        ok = lim is None or want is None or abs(lim[1] - want[1]) <= 1  # the example sits at the limit +- 1
        return {"passed": ok, "detail": "" if ok else f"{rule_id}: an example at the limit fails"}

    @staticmethod
    def rival_of(statements: list[str]) -> list[str] | None:
        """The made-up app's rival (bundle.bug_concurrency): its writes of the same names (run_state adds one)."""
        writes = [s for s in statements if s.split()[:1] and s.split()[0].upper() in ("SET", "ADD", "SETBONUS")]
        return ["BEGIN", *writes, "COMMIT"] if writes else None

    def restore_of(self, version: Version, rec: dict[str, Any]) -> list[str] | None:
        """The overwrite way's rival (bundle.bug_concurrency): each name the request SETs, set back to its start value."""
        start = self.initials[version.initial or "start"]
        names = [s.split()[1] for s in rec["recorded"]["statements"] if s.split()[:1] == ["SET"]]
        return ["BEGIN", *[f"SET {k} {start[k]}" for k in names], "COMMIT"] if names else None

    def stamp(self, version: Version) -> dict[str, Any]:
        return version.rules  # the made-up app does not check which spec its rules came from

    def retranslate(self, version: Version, rule_ids: list[str], log: Any, stored_only: bool = False) -> Version:
        v = version.copy(version.name)
        for rid in rule_ids:
            m = re.search(rf"`{re.escape(rid)}` (\w+) is at most (\d+)", v.schema)
            if m:
                v.rules["rules"][rid]["constraint"]["violations"] = \
                    f"SELECT s.id::text AS ident FROM fake.t s WHERE s.{m.group(1)} > {m.group(2)}"
            m = re.search(rf"`{re.escape(rid)}` When sets is set, the app adds (\d+) to reps", v.schema)
            if m:
                v.rules["rules"][rid]["trigger"][0]["body"] = f"NEW.reps := OLD.reps + {m.group(1)};"
        v.doc = render_doc(v)
        return v

    def snapshot_after(self, version: Version, statements: list[str], user: str, now: str, name: str, *,
                       initial: str | None = None) -> str:
        _, _, end = self.run_state(version, statements, initial, None)
        self.initials[name] = end
        return name

    def snapshot_after_owner(self, version: Version, statements: list[str], now: str, name: str, *,
                             initial: str | None = None) -> tuple[str | None, list[dict[str, Any]]]:
        return self.snapshot_after(version, statements, "owner", now, name, initial=initial), []

    def make_trace(self, steps: list[dict[str, Any]], path: Any, keep: str | None = None) -> Any:
        from pathlib import Path
        p = Path(path)
        p.unlink(missing_ok=True)
        for st in steps:
            out = self.run_state(st["version"], st["statements"], st.get("initial"), st.get("rival"),
                                 st.get("rival_at"))[0]
            with open(p, "a", encoding="utf-8") as f:
                for i, rec in enumerate(out):
                    f.write(json.dumps({"kind": "statement", "txn": f"{st['request_id']}-{i}", "user": st["user"],
                                        "session": st["request_id"], "sql": rec["sql"], "ok": rec["outcome"] == "taken",
                                        "t": st["now"]}) + "\n")
        return p

    def close(self) -> None:
        pass


class FakeSolver:
    """The user's agent for the made-up app. scripts[request text] = {"statements": [...], "needs_doc": id or None,
    "doc_text": text the item must keep, "fail_seeds": [seed, ...] (the runs it fails; default none)}."""

    def __init__(self, backend: FakeBackend, scripts: dict[str, dict[str, Any]]):
        self.backend, self.scripts, self.calls = backend, scripts, 0

    def solve(self, version: Version, candidate: dict[str, Any], seed: int) -> dict[str, Any]:
        self.calls += 1
        s = self.scripts.get(candidate["request"], {"statements": []})
        statements = list(s["statements"])
        if s.get("needs_doc"):
            from .version import doc_items
            items = {d["id"]: d["text"] for d in doc_items(version.doc)}
            if s.get("doc_text") not in items.values():
                statements = ["GET nothing"]
        if seed in s.get("fail_seeds", ()):
            statements = ["GET nothing"]
        checks = [c["sql"] for c in candidate["expected"]["checks"]]
        out = self.backend.replay(version, statements, candidate["user"], candidate["now"],
                                  initial=version.initial, checks=checks)
        answer = next((x["result"] for x in reversed(out["statements"]) if x.get("result") is not None), None)
        return {"statements": statements, "outcomes": out["statements"], "answer": answer,
                "check_rows": out["check_rows"], "state_hash": out["state_hash"], "start_hash": out["start_hash"],
                "ended": "done"}
