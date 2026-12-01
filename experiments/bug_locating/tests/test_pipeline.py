"""Steps 1-3 of the bundle on the made-up app (bl/fake.py): spots and counts, request candidates and their one run (and
the second run of a failed one), putting each type of bug in, the replay and failed-run filters, the report and the
regression halves. No database and no model: the model calls are scripted. Run: python3 -m unittest discover -s experiments/bug_locating/tests."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from bl import bundle, candidates, common, fake, inject, report, spots  # noqa: E402
from bl.backend import judge, same_outcome  # noqa: E402
from bl.version import Version, doc_items  # noqa: E402

REQ = {
    "accept sets": {"kind": "accept", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Set my sets to 5",
                    "expected": {"checks": [{"sql": "SELECT sets", "rows": [[5]]}], "answer": None, "unchanged": False}},
    "refuse sets": {"kind": "refuse", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Set my sets to 7",
                    "expected": {"checks": [{"sql": "SELECT sets", "rows": [[3]]}], "answer": None, "unchanged": True}},
    "trigger": {"kind": "trigger", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Set my sets to 4",
                "expected": {"checks": [{"sql": "SELECT reps", "rows": [[9]]}], "answer": None, "unchanged": False}},
    "later": {"kind": "write", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Raise my reps by 5",
              "expected": {"checks": [{"sql": "SELECT reps", "rows": [[13]]}], "answer": None, "unchanged": False}},
    "doc": {"kind": "write", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Set my weight to 60",
            "expected": {"checks": [{"sql": "SELECT weight", "rows": [[60]]}], "answer": None, "unchanged": False}},
    "refuse sets 9": {"kind": "refuse", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Set my sets to 9",
                      "expected": {"checks": [{"sql": "SELECT sets", "rows": [[3]]}], "answer": None, "unchanged": True}},
    "never": {"kind": "write", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Set my reps to 30",
              "expected": {"checks": [{"sql": "SELECT reps", "rows": [[30]]}], "answer": None, "unchanged": False}},
    "flaky": {"kind": "write", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Set my reps to 10",
              "expected": {"checks": [{"sql": "SELECT reps", "rows": [[10]]}], "answer": None, "unchanged": False}},
    "bonus": {"kind": "write", "user": "u1", "now": "2026-01-05T10:00:00", "request": "Set my weight with the bonus to 10",
              "expected": {"checks": [{"sql": "SELECT weight", "rows": [[20]]}], "answer": None, "unchanged": False}},
}
SCRIPTS = {
    "Set my sets to 5": {"statements": ["SET sets 5"]},
    "Set my sets to 7": {"statements": ["SET sets 7"]},
    "Set my sets to 4": {"statements": ["SET sets 4"]},
    "Raise my reps by 5": {"statements": ["ADD reps 5"]},
    "Set my weight to 60": {"statements": ["SET weight 60"], "needs_doc": True,
                            "doc_text": "- You may set sets, weight and reps."},
    "Set my reps to 10": {"statements": ["SET reps 10"], "fail_seeds": [candidates.RUN_SEED]},
    "Set my sets to 9": {"statements": ["SET sets 9"]},
    "Set my reps to 30": {"statements": ["SET reps 30"], "fail_seeds": [candidates.RUN_SEED, candidates.AGAIN_SEED]},
    "Set my weight with the bonus to 10": {"statements": ["BEGIN", "SETBONUS weight 10", "COMMIT"]},
}
WRITER = {"t.S1": ["accept sets", "refuse sets", "refuse sets 9"], "t.T1": ["trigger"], "t.S2": ["later"],
          "doc": ["doc"], "flaky": ["flaky", "never"], "bonus": ["bonus"]}


def llm_call(name: str, prompt: str, system: str):
    meta = {"fake": True}
    if name == "request writer":
        for key, reqs in WRITER.items():
            if f"id {key}" in prompt or (key == "doc" and "state documentation spot" in prompt and "id fake.t#" in prompt):
                return json.dumps({"requests": [REQ[r] for r in reqs]}), meta
        return json.dumps({"requests": []}), meta
    if name == "bug injector":
        if "Kind of part: translated sql" in prompt:
            return json.dumps({"new": {"violations": "SELECT s.id::text AS ident FROM fake.t s WHERE s.sets > 7"},
                               "what": "limit 7"}), meta
        if "Kind of part: rule sentence" in prompt:
            if "t.T1" in prompt:
                return json.dumps({"new": "When sets is set, the app adds 12 to reps.", "what": "12"}), meta
            return json.dumps({"new": "sets is at most 8.", "what": "8"}), meta
        if "Kind of part: state documentation" in prompt:
            return json.dumps({"new": "- You may set sets and reps.", "what": "weight removed"}), meta
        if "Kind of part: code library" in prompt:
            return json.dumps({"new": "CREATE FUNCTION fake.bonus(k text, n int) RETURNS int AS 'factor=3'",
                               "what": "factor 3"}), meta
    if name == "injection check":
        return json.dumps({"ok": True, "follows_method": True, "other_changes": False, "why": "ok"}), meta
    raise AssertionError(f"unscripted call {name}: {prompt[:80]}")


def make(tmp: Path) -> bundle.Ctx:
    backend = fake.FakeBackend()
    solver = fake.FakeSolver(backend, SCRIPTS)
    llm = common.Llm(tmp / "calls.jsonl", call=llm_call)
    return bundle.Ctx(app="fake", out=tmp, backend=backend, solver=solver, llm=llm, clean=backend.clean(), seed=1)


class Schema:
    """What spots.py reads from exoapp's parsed state spec, for the made-up app: just the table of the spot."""

    def table(self, name):
        class T:
            name = "t"
            qualified = "fake.t"
            one_line = type("X", (), {"clean": "One row."})()
            columns = [type("C", (), {"name": c, "type": "integer", "holds": type("H", (), {"clean": f"the {c}"})()})()
                       for c in fake.START]
        return T() if name.split(".")[-1] == "t" else None


def spot(t, i, text="", kind="constraint", table="t"):
    return {"type": t, "id": i, "kind": kind, "table": table, "text": text}


class Stage2(unittest.TestCase):
    def test_one_run_kept_again_planning_and_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = make(Path(d))
            sp = [spot("rule sentence", "t.S1", "sets is at most 6."), spot("rule sentence", "flaky", "x")]
            recs = candidates.stage2(ctx.llm, ctx.backend, ctx.solver, ctx.clean, Schema(), sp, ctx.out)
            by = {r["candidate"]["request"]: r for r in recs}
            self.assertEqual(by["Set my sets to 5"]["status"], "kept")
            self.assertEqual(by["Set my sets to 7"]["status"], "kept")
            self.assertEqual([r["seed"] for r in by["Set my sets to 7"]["runs"]], [candidates.RUN_SEED])
            flaky = by["Set my reps to 10"]  # failed its one run, done when run once more: a planning report
            self.assertEqual(flaky["status"], "planning")
            self.assertEqual((flaky["failed"]["seed"], flaky["recorded"]["seed"]),
                             (candidates.RUN_SEED, candidates.AGAIN_SEED))
            self.assertEqual(by["Set my reps to 30"]["status"], "dropped")  # failed both
            self.assertEqual(ctx.solver.calls, 3 + 2 + 2)  # one run each, a second for each failed one
            again = candidates.stage2(ctx.llm, ctx.backend, ctx.solver, ctx.clean, Schema(), sp, ctx.out)
            self.assertEqual(again, [])  # a spot already done is not done again

    def test_a_check_that_writes_is_refused(self):
        bad = {"requests": [dict(REQ["accept sets"], expected={"checks": [{"sql": "UPDATE t SET a=1", "rows": []}]})]}
        self.assertEqual(candidates.parse_requests(bad, spot("rule sentence", "t.S1"), "u1"), [])


class Bundle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = make(Path(self.tmp.name))
        sp = [spot("rule sentence", "t.S1", "sets is at most 6."), spot("translated sql", "t.S1", "sets is at most 6."),
              spot("stale row", "t.T1", "adds", kind="trigger"), spot("rule sentence", "t.S2", "reps is at most 20."),
              spot("state documentation", "fake.t#4", "- You may set sets, weight and reps."),
              spot("rule sentence", "flaky", "x"), spot("code library", "bonus", "bonus fn", kind="sql")]
        candidates.stage2(self.ctx.llm, self.ctx.backend, self.ctx.solver, self.ctx.clean, Schema(), sp, self.ctx.out)
        loaded = bundle.Ctx.load(app="fake", out=self.ctx.out, backend=self.ctx.backend, solver=self.ctx.solver,
                                 llm=self.ctx.llm, clean=self.ctx.clean, seed=1)
        self.ctx = loaded

    def tearDown(self):
        self.tmp.cleanup()

    def test_regression_holds_the_places_other_candidates(self):
        """The bug's place keeps its other candidates, the ones the bug-free app refuses among them, so a fix that
        moves the rule past where it was does not pass (wger 1.0's trial: "at most 10" for "at most 6")."""
        from bl import grade  # noqa: PLC0415
        b = bundle.bug_from_spot(self.ctx, spot("rule sentence", "t.S1", "sets is at most 6."), "fake-sentence-02")
        self.assertIsNotNone(b)
        folder = self.ctx.out / "bugs" / "fake-sentence-02"
        rows = common.read_jsonl(folder / "reference.jsonl")
        place = sorted(r["candidate"]["id"] for r in rows if r.get("group") == "place")
        self.assertIn("rule-sentence:t.S1:1", place)  # sets to 5, done
        self.assertIn("rule-sentence:t.S1:3", place)  # sets to 9, refused
        self.assertNotIn(b["candidate"], place)  # the report is its own row
        self.assertEqual(sorted(r["role"] for r in rows if r.get("group") == "place"),
                         sorted(["visible"] * (len(place) // 2) + ["hidden"] * (len(place) - len(place) // 2)))
        bug = Version.load(folder / "version")
        for limit, ok in ((10, False), (4, False), (6, True)):
            v = bug.copy("fix")
            v.schema = v.schema.replace("sets is at most 8.", f"sets is at most {limit}.")
            v = self.ctx.backend.retranslate(v, ["t.S1"], None)
            differs = grade.replay_all(self.ctx.backend, v, rows)["differs"]
            self.assertEqual(not differs, ok, (limit, differs))

    def test_translated_sql_bug_is_found_by_replay_and_a_failed_run(self):
        b = bundle.bug_from_spot(self.ctx, spot("translated sql", "t.S1", "sets is at most 6."), "fake-sql-01")
        self.assertIsNotNone(b)
        folder = self.ctx.out / "bugs" / "fake-sql-01"
        rep = common.read_json(folder / "report.json")
        self.assertEqual(rep["request"], "Set my sets to 7")  # the only request a limit of 8 changes
        self.assertEqual(rep["shape"], "accept-refuse reversed")
        md = (folder / "report.md").read_text()
        self.assertNotIn("t.S1", md)
        self.assertNotIn("translated", md)
        self.assertTrue((folder / "reference.jsonl").exists())
        key = common.read_json(folder / "bug.json")
        self.assertEqual((key["type"], key["spot"]), ("translated sql", "t.S1"))
        self.assertIn(key["method"], common.METHODS)

    def test_rule_sentence_bug_goes_through_retranslation(self):
        b = bundle.bug_from_spot(self.ctx, spot("rule sentence", "t.S1", "sets is at most 6."), "fake-sentence-01")
        self.assertIsNotNone(b)
        v = Version.load(self.ctx.out / "bugs" / "fake-sentence-01" / "version")
        self.assertIn("sets is at most 8.", v.schema)
        self.assertIn("> 8", json.dumps(v.rules))

    def test_document_bug_needs_only_the_three_failures(self):
        b = bundle.bug_from_spot(self.ctx, spot("state documentation", "fake.t#4", "- You may set sets, weight and reps."),
                                 "fake-doc-01")
        self.assertIsNotNone(b, common.read_jsonl(self.ctx.out / "skipped.jsonl"))
        folder = self.ctx.out / "bugs" / "fake-doc-01"
        self.assertEqual(common.read_json(folder / "report.json")["request"], "Set my weight to 60")
        v = Version.load(folder / "version")
        self.assertIn("- You may set sets and reps.", json.dumps(v.doc))

    def test_stale_row_bug(self):
        b = bundle.bug_stale_row(self.ctx, spot("stale row", "t.T1", "adds", kind="trigger"), "fake-stale-01")
        self.assertIsNotNone(b, common.read_jsonl(self.ctx.out / "skipped.jsonl"))
        folder = self.ctx.out / "bugs" / "fake-stale-01"
        v = Version.load(folder / "version")
        self.assertEqual(v.initial, "stale_fake-stale-01")
        self.assertEqual(common.read_json(folder / "report.json")["request"], "Set my sets to 5")
        hist = common.read_json(folder / "history.json")
        self.assertEqual(hist[0]["statements"], ["SET sets 4"])
        self.assertEqual(common.read_json(folder / "bug.json")["type"], "stale row")

    def test_planning_and_concurrency_bugs(self):
        b = bundle.bug_planning(self.ctx, 0, "fake-plan-01")
        self.assertEqual(common.read_json(self.ctx.out / "bugs" / "fake-plan-01" / "report.json")["request"],
                         "Set my reps to 10")
        self.assertEqual(b["type"], "agent planning")
        c = bundle.bug_concurrency(self.ctx, 0, "fake-conc-01")
        self.assertIsNotNone(c, common.read_jsonl(self.ctx.out / "skipped.jsonl"))
        self.assertTrue((self.ctx.out / "bugs" / "fake-conc-01" / "history.json").exists())

    def test_concurrency_overwrite_way_is_silent(self):
        # README step 3, 동시 실행과 시간 초과: the rival writes the row back right after the request committed, so the
        # user's change is gone and nothing is refused
        c = bundle.bug_concurrency(self.ctx, 0, "fake-conc-02", way="overwrite")
        self.assertIsNotNone(c, common.read_jsonl(self.ctx.out / "skipped.jsonl"))
        folder = self.ctx.out / "bugs" / "fake-conc-02"
        bug = common.read_json(folder / "bug.json")
        self.assertEqual((bug["way"], bug["rival_at"]), ("overwrite", "after commit"))
        failed = common.read_json(folder / "failed_runs.json")[0]
        self.assertTrue(all(s["outcome"] == "taken" for s in failed["outcomes"]))
        self.assertEqual(common.read_json(folder / "report.json")["shape"], "wrong value")
        self.assertTrue(all(json.loads(x)["ok"] for x in (folder / "trace.jsonl").read_text().splitlines()))
        cancel = bundle.bug_concurrency(self.ctx, 0, "fake-conc-01")
        self.assertEqual(common.read_json(self.ctx.out / "bugs" / cancel["id"] / "bug.json")["way"], "cancel")

    def test_trace_until_keeps_the_rival_after_the_request(self):
        from bl import trace as tr
        req = common.opaque("cand-1")
        rows = [{"session": req, "kind": "statement"}, {"session": common.rival_session(req), "kind": "statement"},
                {"session": "req-other", "kind": "statement"}]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "trace.jsonl"
            p.write_text("".join(json.dumps(r) + "\n" for r in rows))
            lines = tr.trace_until(p, {"candidate": "cand-1"})
        self.assertEqual(len(lines), 2)
        self.assertEqual(tr.request_range(lines, {"candidate": "cand-1"}), {"first": 1, "last": 1})

    def test_remake_makes_the_trace_and_start_states_again(self):
        # run.py retrace: the trace and kept start states of a bug made again from its folder, also for a bug made
        # before finish kept failed_runs.json and history/ (made from what its maker used)
        st = spot("stale row", "t.T1", "adds", kind="trigger")
        common.write_json(self.ctx.out / "spots.json", {"ordered": {"stale row": [st]}})
        made = [bundle.bug_stale_row(self.ctx, st, "fake-stale-01"), bundle.bug_planning(self.ctx, 0, "fake-plan-01"),
                bundle.bug_concurrency(self.ctx, 0, "fake-conc-01")]
        self.assertTrue(all(made))
        be = self.ctx.backend
        for b in made:
            folder = self.ctx.out / "bugs" / b["id"]
            want = {f: (folder / f).read_text() for f in ("trace.jsonl", "reference_trace.jsonl")}
            starts = {n: be.initials.pop(n) for n in ("stale_fake-stale-01", "base_fake-stale-01")} \
                if b["type"] == "stale row" else {}
            if b["type"] != "stale row":
                (folder / "failed_runs.json").unlink()
            import shutil
            shutil.rmtree(folder / "history", ignore_errors=True)
            for f in want:
                (folder / f).unlink()
            bundle.remake(be, folder, clean=self.ctx.clean, out=self.ctx.out)
            self.assertEqual({f: (folder / f).read_text() for f in want}, want, b["id"])
            self.assertEqual({n: be.initials.get(n) for n in starts}, starts, b["id"])

    def test_places_that_refined_the_process_are_left_out(self):
        # refinement/<app>.json: the spots and request candidates the measured bugs avoid
        ordered = {"rule sentence": [spot("rule sentence", "t.S1"), spot("rule sentence", "t.S2")],
                   "code library": [spot("code library", "bonus", kind="sql")]}
        left = {"spots": {"rule sentence": ["t.S1"], "stale row": ["x"]}, "candidates": []}
        got = common.without_left_out(ordered, left)
        self.assertEqual([s["id"] for s in got["rule sentence"]], ["t.S2"])
        self.assertEqual([s["id"] for s in got["code library"]], ["bonus"])
        self.assertEqual(common.refinement("an app without a file"), {"spots": {}, "candidates": []})
        shipped = common.refinement("wger_2_0")  # the nine bugs of the wger 2.0 previews
        self.assertEqual(sorted(shipped["spots"]), ["code library", "rule sentence", "stale row", "state documentation",
                                                    "state schema", "translated sql"])
        self.assertEqual(len(shipped["candidates"]), 3)  # agent planning, and the two concurrency bugs
        planning = sorted(r["candidate"]["id"] for r in self.ctx.planning)
        self.assertTrue(planning)
        self.ctx.left_out = {"candidates": planning}
        self.assertIsNone(bundle.bug_planning(self.ctx, 0, "fake-plan-01"))  # the only candidate is left out

    def test_counts_and_spot_order(self):
        avail = {t: 10 for t in common.SPOT_TYPES}
        self.assertEqual(sum(spots.alloc(avail).values()), sum(common.COUNTS.values()))
        avail["state-code link"] = 0
        got = spots.alloc(avail)
        self.assertEqual(got["state-code link"], 0)
        self.assertTrue(all(3 <= got[t] <= 4 for t in got if t != "state-code link"), got)
        self.assertEqual(sum(got.values()), sum(common.COUNTS.values()))
        avail["code library"] = 1  # two types short: only four types have 3 to give one more, so one bug is lost
        got = spots.alloc(avail)
        self.assertEqual((got["state-code link"], got["code library"]), (0, 1))
        self.assertEqual(sum(got.values()), sum(common.COUNTS.values()) - 1)
        s = [{"id": f"r{i}"} for i in range(10)]
        self.assertEqual(spots.order(s, "a", "x", 1), spots.order(list(reversed(s)), "a", "x", 1))
        self.assertNotEqual(spots.order(s, "a", "x", 1), spots.order(s, "a", "x", 2))


class Rival(unittest.TestCase):
    def test_touch_writes_the_same_rows_without_changing_them(self):
        self.assertEqual(bundle.touch('UPDATE wger.manager_set SET sets = 4, "order" = coalesce(x, 1) WHERE id = 6'),
                         'UPDATE wger.manager_set SET sets = sets, "order" = "order" WHERE id = 6')
        self.assertIsNone(bundle.touch("INSERT INTO wger.manager_set (sets) VALUES (4)"))
        self.assertIsNone(bundle.touch("UPDATE wger.manager_set SET sets = 4"))  # no WHERE: not the request's rows


class Shapes(unittest.TestCase):
    def test_shapes(self):
        cand = {"kind": "write", "expected": {"checks": [{"sql": "q", "rows": [[1], [2]]}], "answer": None}}
        base = {"state_hash": "a", "start_hash": "b", "outcomes": []}
        self.assertEqual(report.shape(cand, dict(base, check_rows=[[[1]]]), None), "missing change")
        self.assertEqual(report.shape(cand, dict(base, check_rows=[[[1], [2], [3]]]), None), "unexpected change")
        self.assertEqual(report.shape(cand, dict(base, check_rows=[[[1], [9]]]), None), "wrong value")
        q = {"kind": "read", "expected": {"checks": [], "answer": "5"}}
        self.assertEqual(report.shape(q, dict(base, check_rows=[], answer="6"), None), "wrong answer")
        ref = {"kind": "refuse", "expected": {"checks": [], "unchanged": True}}
        clean = {"outcomes": [{"outcome": "refused"}]}
        self.assertEqual(report.shape(ref, dict(base, outcomes=[{"outcome": "taken"}]), clean), "accept-refuse reversed")


if __name__ == "__main__":
    unittest.main()
