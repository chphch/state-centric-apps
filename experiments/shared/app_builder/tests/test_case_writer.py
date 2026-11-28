"""Tests of step 4's case writer (../case_writer.py) without a model: what a case must be, and the write command with a
stand-in call, in a temporary run store. Standard library only:

    python3 -m unittest discover -s experiments/shared/app_builder/tests -p 'test_case_writer.py' -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1]))
import case_writer as CW  # noqa: E402
import runs  # noqa: E402

OP = {"id": "api.v1.tags.update", "op": "PUT /api/v1/tags/{tag}", "parameters": ["tag"],
      "controller": "public function update(UpdateRequest $request, Tag $tag) { ... }", "request": "rules() ..."}
GOOD = {"name": "api.v1.tags.update",
        "api": [{"op": "POST /api/v1/tags", "body": {"tag": "api-v1-tags-update"}},
                {"op": "PUT /api/v1/tags/{{0.data.id}}", "body": {"tag": "api-v1-tags-update renamed"}}],
        "request": "Add a tag called api-v1-tags-update. Then rename it to api-v1-tags-update renamed."}


class Shape(unittest.TestCase):
    def test_the_last_call_is_the_operation_and_parameters_take_a_reference(self):
        p = CW.route_pattern(OP["op"])
        self.assertTrue(p.match("PUT /api/v1/tags/12"))
        self.assertTrue(p.match("PUT /api/v1/tags/{{0.data.id}}"))
        self.assertFalse(p.match("PUT /api/v1/tags/12/more"))
        self.assertFalse(p.match("DELETE /api/v1/tags/12"))
        optional = CW.route_pattern("PUT /api/v1/currencies/{currency_code?}")
        self.assertTrue(optional.match("PUT /api/v1/currencies/{{0.data.attributes.code}}"))
        self.assertTrue(optional.match("PUT /api/v1/currencies/EUR"))
        self.assertTrue(optional.match("PUT /api/v1/currencies"))
        self.assertFalse(optional.match("PUT /api/v1/currencies/EUR/more"))

    def test_a_good_case_and_a_skip_pass(self):
        self.assertEqual(CW.problems(GOOD, OP), [])
        self.assertEqual(CW.problems({"name": OP["id"], "skip": "the port keeps no such state"}, OP), [])

    def test_what_is_wrong_is_named(self):
        bad = {**GOOD, "name": "tags", "api": [{"op": "PUT /api/v1/tags/1", "body": "x"}],
               "request": ""}
        found = "\n".join(CW.problems(bad, OP))
        for part in ("not the operation's id", "api[0].body", "request does not say"):
            self.assertIn(part, found)
        for how in ("Run UPDATE fireflyiii.tags SET tag = 'x' WHERE id = 3.", "Call PUT /api/v1/tags/3 with tag x."):
            self.assertIn("says how", "\n".join(CW.problems({**GOOD, "request": how}, OP)))
        routes = [CW.route_pattern("POST /api/v1/tags"), CW.route_pattern(OP["op"])]
        self.assertEqual(CW.problems(GOOD, OP, routes), [])
        wrong = {**GOOD, "api": [{"op": "POST /api/v1/tag_list", "body": {}}, {"op": "GET /api/v1/tags", "body": None},
                                 GOOD["api"][1]]}
        found = CW.problems(wrong, OP, routes)
        self.assertEqual(len(found), 1)  # the read is not checked
        self.assertIn("none of the app's write routes", found[0])
        self.assertIn("gives no reason", "\n".join(CW.problems({"name": OP["id"], "skip": ""}, OP)))
        self.assertEqual(CW.problems([], OP), ["the answer is not a JSON object"])


class PerApp(unittest.TestCase):
    """The case writer's prompts take each app's own words (app.json's api.cases and api.notes) and either shape of an
    operation; Firefly III's renders the text it was first written with, to the byte."""

    START = {"fireflyiii.accounts": [{"id": 1, "name": "Checking", "virtual_balance": None, "active": True}],
             "fireflyiii.tags": [{"id": 3, "tag": "trip – ü", "date": "2026-03-02"}]}

    def firefly_api(self):
        return json.loads((HERE.parent / "apps" / "fireflyiii" / "app.json").read_text(encoding="utf-8"))["api"]

    def test_firefly_prompts_are_byte_identical_with_its_app_json(self):
        import frozen_case_prompts as OLD  # noqa: PLC0415 - case_writer's prompts before api.cases, verbatim
        api = self.firefly_api()
        for start in (self.START, {}):
            self.assertEqual(CW.system_text("Firefly III", "v6.7.9", start, api["cases"], api["notes"]),
                             OLD.system_text("Firefly III", "v6.7.9", start))
        ops = [OP, {**OP, "request": None}, {"id": "api.v1.about", "op": "POST /api/v1/x", "parameters": []}]
        for op in ops:
            self.assertEqual(CW.prompt_text(op), OLD.prompt_text(op))
        # Firefly III's operations carry no field lists, so passing them adds nothing either
        self.assertEqual(CW.system_text("Firefly III", "v6.7.9", self.START, api["cases"], api["notes"], ops),
                         OLD.system_text("Firefly III", "v6.7.9", self.START))

    def test_the_fields_each_create_call_accepts_go_with_the_instructions(self):
        ops = [{"id": "workout.create", "op": "POST /api/v2/workout/", "parameters": [], "code": [],
                "fields": [{"name": "id", "read_only": True}, {"name": "creation_date", "read_only": True},
                           {"name": "comment", "required": False, "read_only": False}]},
               {"id": "day.create", "op": "POST /api/v2/day/", "parameters": [], "code": [],
                "fields": [{"name": "training", "required": True}, {"name": "day", "required": True}]},
               {"id": "day.destroy", "op": "DELETE /api/v2/day/{pk}/", "parameters": ["pk"], "code": [],
                "fields": [{"name": "training", "required": True}]}]
        text = CW.system_text("wger", "2.0", {}, None, None, ops)
        self.assertIn("- POST /api/v2/workout/: comment\n- POST /api/v2/day/: training (required), day (required)",
                      text)
        self.assertNotIn("creation_date", text)  # read-only: no body sets it
        self.assertNotIn("DELETE", text)
        self.assertNotIn("create call", CW.system_text("wger", "2.0", {}, None, None, None))

    def test_an_app_without_its_words_gets_plain_ones_and_its_notes(self):
        notes = "The REST API (Django REST framework): a write answers the saved object as JSON, with its id at `id`."
        text = CW.system_text("wger", "2.0", {}, None, notes)
        self.assertIn('"op": "<METHOD> <path>"', text)
        self.assertIn(f"stands for that value. {notes}", text)
        self.assertNotIn("JSON:API", text)
        self.assertNotIn("account", text)
        self.assertIn("formats as its code checks them.", text)

    def test_an_operation_given_as_code_parts_and_fields(self):
        op = {"id": "weightentry.create", "op": "POST /api/v2/weightentry/", "parameters": [],
              "code": [{"label": "The view set", "lang": "python", "text": "class WeightEntryViewSet: ..."}],
              "fields": {"date": "date", "weight": "decimal"}}
        p = CW.prompt_text(op)
        self.assertIn("The view set:\n```python\nclass WeightEntryViewSet: ...\n```", p)
        self.assertIn('"weight": "decimal"', p)
        self.assertNotIn("form request", p)

    def test_any_path_is_a_call_and_a_request_may_not_name_a_route(self):
        op = {"id": "workout.prefs.comments", "op": "POST /workout/api/user-preferences?do=set_show-comments",
              "parameters": []}
        case = {"name": op["id"], "api": [{"op": op["op"], "body": {"show": 1}}],
                "request": "Show the comments on my workouts."}
        self.assertEqual(CW.problems(case, op, [CW.route_pattern(op["op"])], [op["op"]]), [])
        named = {**case, "request": "Post show=1 to /workout/api/user-preferences."}
        self.assertIn("says how", "\n".join(CW.problems(named, op, None, [op["op"]])))
        self.assertIn('"<METHOD> <path>"', "\n".join(CW.problems({**case, "api": [{"op": "show it"}]}, op)))
        self.assertIn('"<METHOD> /api/..."', "\n".join(CW.problems({**GOOD, "api": [{"op": "x"}]}, OP)))


class Write(unittest.TestCase):
    def test_cases_are_written_and_a_wrong_shape_is_asked_again(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runs, "ROOT", Path(tmp) / "store"):
            root = Path(tmp)
            raw = {"name": "fireflyiii", "version": "6.7.9", "title": "Firefly III", "release": "v6.7.9",
                   "prefix": "fireflyiii", "deploy": {"users": ["1"]}}
            (root / "app.json").write_text(json.dumps(raw), encoding="utf-8")
            # the tag store is another write of the app: GOOD makes its tag with it, and its own case is a skip here
            other = {**OP, "id": "api.v1.tags.store", "op": "POST /api/v1/tags", "parameters": []}
            for step, name, body in (
                    ("step4", "6.7.9.operations.json", json.dumps([OP, other])),
                    ("step4", "6.7.9.start.json", json.dumps({"user": "1", "tables": {"fireflyiii.users": [{"id": 1}]}}))):
                (root / name).write_text(body, encoding="utf-8")
                runs.add("fireflyiii", "6.7.9", step, str(root / name), None)
            seen: list[tuple[str, str]] = []

            def call(prompt, system, effort):
                seen.append((prompt, system))
                if "api.v1.tags.store" in prompt:
                    return json.dumps({"name": "api.v1.tags.store", "skip": "covered by the update"}), {"cost_usd": 0.01}
                if "Your earlier answer" in prompt:
                    return json.dumps(GOOD), {"cost_usd": 0.02}
                return json.dumps({**GOOD, "request": ""}), {"cost_usd": 0.02}

            summary = CW.write(root / "app.json", None, False, 1, call=call)
            self.assertEqual((summary["written"], summary["skipped"], summary["failed"]), (1, 1, {}))
            # the case writer sees the start state and nothing of the port's documentation
            self.assertTrue(all('"fireflyiii.users"' in s and "documentation, which you do not see" in s
                                for _, s in seen))
            self.assertTrue(any("request does not say" in p for p, _ in seen))
            four = runs.latest("fireflyiii", "6.7.9", "step4")
            lines = [json.loads(x) for x in (four / "6.7.9.cases.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([c["name"] for c in lines], ["api.v1.tags.update", "api.v1.tags.store"])
            self.assertEqual(lines[0]["api"][1][0], "PUT /api/v1/tags/{{0.data.id}}")
            self.assertEqual(len([x for x in (four / "calls.jsonl").read_text(encoding="utf-8").splitlines()]), 3)
            cases = CW.load_cases(four / "6.7.9.cases.jsonl", "1")
            self.assertEqual([(c.name, c.user, len(c.api), c.sql, c.request) for c in cases],
                             [("api.v1.tags.update", "1", 2, [], GOOD["request"])])

            # a twin run sends the update's case back to the case (wger 2.0's nutritionplaninfo.create, 2026-11-27):
            # --again writes only that case again, told what the app answered to its calls and nothing of the port
            report = {"cases": [{"case": "api.v1.tags.update", "agent": {"request": GOOD["request"]},
                                 "api": [{"operation": "POST /api/v1/tags", "arguments": {"tag": "a"},
                                          "outcome": "taken"},
                                         {"operation": "PUT /api/v1/tags/7", "arguments": {"tag": "b"},
                                          "outcome": "refused", "error": "HTTP 500 Server Error"}]}]}
            triage = {"api.v1.tags.update": {"cause": "statements", "rules": ["tags.A2"], "why": "the port's tags.A2"},
                      "api.v1.tags.store": {"cause": "agent", "why": "planning"}}
            for name, body in (("report.json", report), ("triage.json", triage)):
                (root / name).write_text(json.dumps(body), encoding="utf-8")
                runs.add("fireflyiii", "6.7.9", "step4", str(root / name), None)
            seen.clear()
            summary = CW.write(root / "app.json", None, False, 1, call=call, again=True)
            self.assertEqual(summary["again"], ["api.v1.tags.update"])
            # only the update's case is written again (the fake answers a wrong shape first, so twice)
            self.assertTrue(seen and all("api.v1.tags.store" not in prompt for prompt, _ in seen))
            told = seen[0][0]
            self.assertIn("refused: HTTP 500 Server Error", told)
            self.assertIn(GOOD["request"], told)
            self.assertNotIn("tags.A2", told)  # the finding names the port's rule: it stays out
            four = runs.latest("fireflyiii", "6.7.9", "step4")
            names = [json.loads(x)["name"] for x in (four / "6.7.9.cases.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(names, ["api.v1.tags.update", "api.v1.tags.store"])  # the skip is kept as it was


if __name__ == "__main__":
    unittest.main()
