"""The coding agent's inputs, the trace cut, the grading and the statistics (no database, no model)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))

import test_pipeline as T  # noqa: E402
from bl import agent as ag, analyze, bundle, candidates, common, grade, sandbox_mcp, trace as tr  # noqa: E402
from bl.version import Version  # noqa: E402


class Instructions(unittest.TestCase):
    def test_the_two_conditions_differ_only_in_the_input_paragraph(self):
        a, b = ag.render_task("trace"), ag.render_task("process")
        self.assertNotEqual(a, b)
        ia, ib = common.prompt_file("input_trace.md").rstrip("\n"), common.prompt_file("input_process.md").rstrip("\n")
        self.assertEqual(a.replace(ia, "{{INPUT}}"), b.replace(ib, "{{INPUT}}"))
        self.assertNotIn("{{INPUT}}", a)

    def test_the_sandbox_has_no_network_and_mounts_only_the_work_and_socket_folders(self):
        cmd = sandbox_mcp.bwrap_command("/w", "/s", "/py", "echo hi")
        self.assertIn("--unshare-all", cmd)
        self.assertNotIn("--share-net", cmd)
        binds = [cmd[i + 1] for i, c in enumerate(cmd) if c == "--bind"]
        self.assertEqual(binds, ["/w", "/s"])

    def test_session_command_names_model_effort_and_only_our_tool(self):
        cmd = ag.session_command(Path("/s"), Path("/m"))
        self.assertEqual(cmd[cmd.index("--model") + 1], common.MODEL)
        self.assertEqual(cmd[cmd.index("--effort") + 1], "high")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertEqual(cmd[cmd.index("--allowedTools") + 1], "mcp__sandbox__shell")

    def test_session_effort_is_high_by_default_and_a_run_can_name_another(self):
        cmd = ag.session_command(Path("/s"), Path("/m"), "medium")
        self.assertEqual(cmd[cmd.index("--effort") + 1], "medium")
        self.assertEqual(common.CODING_EFFORT, "high")
        with self.assertRaises(ValueError):
            ag.session_command(Path("/s"), Path("/m"), "")


class Work(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        self.ctx = T.make(self.out)
        sp = [T.spot("rule sentence", "t.S1", "sets is at most 6."), T.spot("rule sentence", "t.S2", "x")]
        candidates.stage2(self.ctx.llm, self.ctx.backend, self.ctx.solver, self.ctx.clean, T.Schema(), sp, self.out)
        self.ctx = bundle.Ctx.load(app="fake", out=self.out, backend=self.ctx.backend, solver=self.ctx.solver,
                                   llm=self.ctx.llm, clean=self.ctx.clean, seed=1)
        self.bug = bundle.bug_from_spot(self.ctx, T.spot("translated sql", "t.S1", "sets is at most 6."), "fake-sql-01") \
            or bundle.bug_from_spot(self.ctx, T.spot("rule sentence", "t.S1", "sets is at most 6."), "fake-sql-01")
        self.dir = self.out / "bugs" / "fake-sql-01"

    def tearDown(self):
        self.tmp.cleanup()

    def test_trace_is_cut_at_the_reported_request(self):
        report = common.read_json(self.dir / "report.json")
        lines = (self.dir / "trace.jsonl").read_text().splitlines()
        text, scope = tr.trace_for(self.dir / "trace.jsonl", report)
        self.assertEqual(text.splitlines(), lines[:scope["last"]])
        self.assertTrue(all(json.loads(lines[i - 1])["session"] == common.opaque(report["candidate"])
                            for i in range(scope["first"], scope["last"] + 1)))

    def test_work_folders_differ_only_in_input(self):
        report = common.read_json(self.dir / "report.json")
        diag = self.out / "d.md"
        tr.fake_diagnosis(diag, report, common.read_json(self.dir / "bug.json"))
        wa, wb = self.out / "wa", self.out / "wb"
        ag.prepare(wa, self.dir, "trace", trace_file=self.dir / "trace.jsonl")
        ag.prepare(wb, self.dir, "process", diagnosis_file=diag)
        files = lambda w: sorted(str(p.relative_to(w)) for p in w.rglob("*") if p.is_file() and "input" not in p.parts)  # noqa: E731
        self.assertEqual(files(wa), files(wb))
        for f in files(wa):
            self.assertEqual((wa / f).read_bytes(), (wb / f).read_bytes(), f)
        self.assertNotIn("t.S1", (wa / "report.md").read_text())
        key = common.read_json(self.dir / "bug.json")
        for w in (wa, wb):  # nothing the agent can read names the bug's type or spot
            for p in (w / "report.md", w / "input" / "trace.jsonl", w / "regression" / "visible.jsonl"):
                if p.exists():
                    self.assertNotIn(key["spot"], p.read_text(), p)
                    self.assertNotIn(key["type"].replace(" ", "-"), p.read_text(), p)

    def test_found_and_fixed(self):
        bug = common.read_json(self.dir / "bug.json")
        ident = tr.TYPE_ID[bug["type"]]
        self.assertEqual(grade.found(bug, {"type": ident, "place": "`t.S1`"})[0], True)
        self.assertEqual(grade.found(bug, {"type": ident, "place": "t.S2"})[0], False)
        self.assertEqual(grade.found(bug, {"type": "agent_planning", "place": None})[0], False)
        self.assertEqual(grade.found(bug, {"type": "nonsense"})[1]["invalid_type"], True)
        self.assertEqual(grade.found(bug, None)[0], False)
        rows = common.read_jsonl(self.dir / "reference.jsonl")
        clean_fixed = grade.replay_all(self.ctx.backend, self.ctx.clean, rows)
        self.assertEqual(clean_fixed["differs"], [])
        bugv = Version.load(self.dir / "version")
        self.assertNotEqual(grade.replay_all(self.ctx.backend, bugv, rows)["differs"], [])

    def test_norm_spot(self):
        self.assertEqual(grade.norm_spot("wger.manager_set.S1"), "manager_set.s1")
        self.assertEqual(grade.norm_spot("`wger.manager_set#4`"), "manager_set#4")
        self.assertEqual(grade.norm_spot(None), "")

    def test_report_for_process_has_the_format_and_no_bug(self):
        report = common.read_json(self.dir / "report.json")
        r = tr.report_for_process(report, self.dir / "trace.jsonl")
        self.assertEqual(r["format"], "exoapp-report/1")
        self.assertEqual(r["session"], common.opaque(report["candidate"]))
        for k in ("id", "user", "at", "until", "request", "actual", "expected"):
            self.assertTrue(r[k], k)
        self.assertNotIn("t.S1", json.dumps(r))

    def test_diagnosis_read_back(self):
        report = common.read_json(self.dir / "report.json")
        bug = common.read_json(self.dir / "bug.json")
        f = self.out / "d.md"
        tr.fake_diagnosis(f, report, bug)
        got = tr.read_diagnosis(f)
        self.assertEqual((got["found"], got["type"], got["place"]), (True, bug["type"], bug.get("place")))
        self.assertEqual(json.loads(f.read_text())["causes"][0]["kind"], tr.TYPE_ID[bug["type"]])
        self.assertEqual(len(set(tr.TYPE_ID.values())), 9)


class Statistics(unittest.TestCase):
    def test_exact_tests_and_intervals(self):
        self.assertAlmostEqual(analyze.mcnemar_exact(10, 0), 2 * 0.5 ** 10)
        self.assertEqual(analyze.mcnemar_exact(0, 0), 1.0)
        self.assertAlmostEqual(analyze.mcnemar_exact(3, 3), 1.0)
        lo, hi = analyze.wilson(0, 10)
        self.assertEqual(lo, 0.0)
        self.assertGreater(hi, 0.2)
        med, lo, hi = analyze.bootstrap_median([1, 2, 3, 4, 100], "x", n=500)
        self.assertEqual(med, 3)
        self.assertLessEqual(lo, med)

    def test_summary_and_text(self):
        rows = []
        for i in range(6):
            for cond, found in (("trace", i < 2), ("process", i < 5)):
                rows.append({"bug": f"b{i}", "app": "a", "type": "rule sentence", "shape": "wrong value",
                             "condition": cond, "rep": 0, "found": found, "fixed": found, "timed_out": False,
                             "no_answer": False, "tool_result_tokens": 1000 + i, "elapsed_seconds": 60.0 + i})
        s = analyze.summarize(rows)
        allv = s["apps"]["all"]
        self.assertEqual(allv["pairs"], 6)
        self.assertEqual(allv["found_test"]["only_process"], 3)
        self.assertAlmostEqual(allv["found_test"]["p"], 0.25)
        self.assertIn("rule sentence", analyze.render(s))


class RowFix(unittest.TestCase):
    """A leftover-row fix runs as the developer (the owner), and a refusal is the reason it failed, never passed over."""

    def test_a_refused_row_fix_says_why(self):
        class Refusing:
            def snapshot_after_owner(self, *a, **k):
                return None, [{"sql": "UPDATE t SET x = 1", "error": "InsufficientPrivilege: no"}]
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / "row_fix.sql").write_text("UPDATE t SET x = 1;\n")
            v = Version("v", "", {}, {})
            out = grade._grade_row_fix(Refusing(), {"id": "b"}, v, v, {"user": "2", "when": "2026-10-19T09:30:00"},
                                       [], run)
        self.assertFalse(out["fixed"])
        self.assertIn("InsufficientPrivilege", out["why"])


class Params(unittest.TestCase):
    """A statement the agent sent with params replays with the values written in (the b200 smoke of 2026-11-28)."""

    def test_committed_writes_the_params_in(self):
        from bl.solver import committed
        calls = [{"sql": "UPDATE wger.weight_weightentry SET weight = %s WHERE date = %s AND user_id = me()",
                  "params": [83.5, "2026-10-16"], "outcome": "taken"},
                 {"sql": "INSERT INTO t (note) VALUES (%(n)s)", "params": {"n": "it's 5%"}, "outcome": "taken"},
                 {"sql": "SELECT 100 % 7", "params": None, "outcome": "taken"}]
        self.assertEqual(committed(calls), [
            "UPDATE wger.weight_weightentry SET weight = 83.5 WHERE date = '2026-10-16' AND user_id = me()",
            "INSERT INTO t (note) VALUES ('it''s 5%')",
            "SELECT 100 % 7"])


class Basis(unittest.TestCase):
    """The coding agent and the developer-role LLM read the state spec without its basis; the grader puts it back."""
    SPEC = ("# fake state schema — 1.0\n\n## fake.t\n\n**State constraints**\n"
            "- `t.S1` sets is at most 6. — basis: `manager/models.py#Set`; `manager/views.py#SetForm`\n"
            "- `t.S2` reps is not negative.\n"
            "- Web-only charts are left out. — basis: `web/charts.js#draw`\n")

    def version(self) -> Version:
        return Version("bug", self.SPEC, {"schema_sha256": common.sha256_text(self.SPEC), "rules": {}},
                       {"usage": "", "tables": []})

    def test_the_copy_has_no_basis_and_its_rules_match_it(self):
        from bl.version import for_agent
        given = for_agent(self.version())
        self.assertNotIn("basis", given.schema)
        self.assertIn("- `t.S1` sets is at most 6.\n", given.schema)
        self.assertEqual(given.rules["schema_sha256"], common.sha256_text(given.schema))

    def test_an_unedited_copy_reads_back_as_the_bug_version(self):
        from bl.version import for_agent
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            for_agent(self.version()).save(work / "app")
            back = ag.version_from_work(work, self.version())
            self.assertEqual(back.schema, self.SPEC)
            self.assertEqual(back.digest(), self.version().digest())

    def test_an_edited_sentence_gets_its_basis_back(self):
        from bl.version import for_agent
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            given = for_agent(self.version())
            given.schema = given.schema.replace("sets is at most 6.", "sets is from 1 to 6.")
            given.rules = dict(given.rules, schema_sha256=common.sha256_text(given.schema))  # the agent restamped
            given.save(work / "app")
            back = ag.version_from_work(work, self.version())
            self.assertIn("- `t.S1` sets is from 1 to 6. — basis: `manager/models.py#Set`; `manager/views.py#SetForm`\n",
                          back.schema)
            self.assertIn("- Web-only charts are left out. — basis: `web/charts.js#draw`\n", back.schema)
            self.assertEqual(back.rules["schema_sha256"], common.sha256_text(back.schema))


if __name__ == "__main__":
    unittest.main()
