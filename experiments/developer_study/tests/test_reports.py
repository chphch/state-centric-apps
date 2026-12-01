"""The session tool's readers and reports on samples of a real run: NurtureBites v1 of 2026-11-27 on casablanca
(runs.ROOT/nurturebites/v1). samples/ holds, cut to a few rules and criteria:

    step1.v1.md, step1.v1.questions.md   step 1's state spec and questions (step1/20261127-195802-all)
    step2.*                              step 2's first run (step2/20261127-200858-all), where food_ingredients.A2,
                                         family_foods.Owner and familiar_foods.Owner did not pass; seven of its rules.
                                         step2.failures.json is written by hand for this test (that run had no 2e):
                                         food_ingredients.A2 told in words, family_foods.Owner left without
    step4.*                              step 4's latest run (step4/20261127-203357-run), whose triage still holds the
                                         verdict of s8.c3, which passes now; s9.c3 is the criterion the review dropped
    stories.md                           the nine stories

    python3 -m unittest discover -s experiments/developer_study/tests
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import reports  # noqa: E402
import session  # noqa: E402
import spec as SP  # noqa: E402

SAMPLES = HERE / "samples"


def text(name: str) -> str:
    return (SAMPLES / name).read_text(encoding="utf-8")


def jsonl(name: str) -> list[dict]:
    return [json.loads(x) for x in text(name).splitlines() if x.strip()]


class SpecItems(unittest.TestCase):
    def test_every_line_of_a_real_state_spec_is_a_known_part(self):
        items = SP.parse(text("step1.v1.md"))
        kinds = {i.kind for i in items}
        self.assertNotIn("other", kinds)
        self.assertEqual([i.label for i in items if i.kind == "table"],
                         ["nb.profiles", "nb.family_foods", "nb.familiar_foods", "nb.meals", "nb.meal_foods",
                          "nb.food_ingredients", "nb.difficulty_reasons"])
        labels = {i.label: i for i in items}
        self.assertEqual(labels["profiles.A1"].kind, "access")
        self.assertEqual(labels["meals.T3"].kind, "trigger")
        self.assertEqual(labels["across.S4"].kind, "constraint")
        self.assertIsNone(labels["across.S4"].table)
        self.assertEqual(labels["meals.Owner"].kind, "declaration")
        self.assertEqual(labels["nb.meals.status"].kind, "column")
        self.assertEqual(labels["nb_suggest_foods"].kind, "function")
        self.assertEqual(sum(1 for i in items if i.kind == "column"), 41)

    def test_the_table_item_holds_its_description(self):
        table = next(i for i in SP.parse(text("step1.v1.md")) if i.label == "nb.meals")
        self.assertIn("One meal served to the child", table.text)

    def test_a_version_against_itself_differs_in_nothing(self):
        self.assertEqual(SP.diff(text("step1.v1.md"), text("step1.v1.md")), [])
        retitled = SP.retitled(text("step1.v1.md"), "NurtureBites", "study-p1")
        self.assertTrue(retitled.startswith("# NurtureBites state schema — study-p1\n"))
        self.assertEqual(SP.diff(text("step1.v1.md"), retitled), [])

    def test_changes_are_told_by_kind_in_the_state_specs_order(self):
        before = text("step1.v1.md")
        after = before.replace("has a meal_type.", "has a meal_type and a setting.")
        after = after.replace("- `family_foods.S1` name is not empty or only spaces.\n", "")
        after = after.replace("| `time_zone` | text | user |",
                              "| `child_name` | text | user | the child's first name |\n| `time_zone` | text | user |")
        changes = SP.diff(before, after)
        self.assertEqual([(c.status, c.label) for c in changes],
                         [("added", "nb.profiles.child_name"), ("removed", "family_foods.S1"),
                          ("changed", "meals.S2")])
        self.assertEqual(SP.counts(changes), {"column": {"added": 1, "changed": 0, "removed": 0},
                                              "constraint": {"added": 0, "changed": 1, "removed": 1}})
        self.assertEqual(changes[1].table, "nb.family_foods")


class Answers(unittest.TestCase):
    def setUp(self):
        self.asked = SP.questions(text("step1.v1.questions.md"))
        self.template = SP.answers_template("NurtureBites", self.asked)

    def test_the_template_answers_nothing(self):
        self.assertEqual(len(self.asked), 17)
        self.assertEqual(SP.answered(self.template), [])
        self.assertEqual(SP.review_notes(self.template), 0)
        cleaned = SP.cleaned_answers(self.template)
        self.assertNotIn("<!--", cleaned)
        self.assertEqual(cleaned, "# NurtureBites — answers from the developer\n\n## Answers\n\n## Review\n\nnone.\n")

    def test_answers_and_review_notes_are_counted_and_empty_items_left_out(self):
        filled = re.sub(r"(?m)^1\. $", "1. Keep the chosen reading: one child per account.", self.template)
        filled = re.sub(r"(?m)^4\. $", "4.\n   Only past and today's dates; a future date is refused.", filled)
        filled = filled.replace("none.\n", "- s7: a draft keeps a food without a name.\n- s9: keep the child's name.\n")
        self.assertEqual(SP.answered(filled), [1, 4])
        self.assertEqual(SP.review_notes(filled), 2)
        cleaned = SP.cleaned_answers(filled)
        self.assertIn("1. Keep the chosen reading", cleaned)
        self.assertIn("4.\n   Only past", cleaned)
        self.assertNotRegex(cleaned, r"(?m)^2\.")
        self.assertEqual(SP.new_lines(cleaned, None), len([x for x in cleaned.splitlines() if x.strip()]))
        self.assertEqual(SP.new_lines(cleaned, cleaned), 0)


class Step2Report(unittest.TestCase):
    def setUp(self):
        self.text, self.summary = reports.step2_report(
            title="NurtureBites", spec_text=text("step1.v1.md"), compiled=json.loads(text("step2.compiled.json")),
            examples=jsonl("step2.examples.jsonl"), runs_json=json.loads(text("step2.runs.json")),
            fixes=jsonl("step2.fixes.jsonl"), run="step2/20261127-200858-all",
            failures=json.loads(text("step2.failures.json")))

    def test_the_numbers(self):
        self.assertEqual(self.summary, {"rules": 7, "passed": 5, "failed": ["family_foods.Owner", "food_ingredients.A2"],
                                        "examples": 21, "examples_not_as_expected": 2,
                                        "explained": ["food_ingredients.A2"]})

    def test_a_failed_rule_shows_its_sentence_and_its_failed_example_in_words(self):
        failed = self.text.split("## 통과하지 못한 규칙")[1].split("## 통과한 규칙")[0]
        self.assertIn("### `food_ingredients.A2` · 접근 권한 규칙 · 쓰기 · 통과하지 못함", failed)
        self.assertIn("문장: The user adds ingredients to those foods", failed)
        self.assertIn("요약: 자기 식사의 음식에 재료를 더하는 쓰기가", failed)
        self.assertIn("- 예시 3 · 허용해야 하는 쓰기 · u1 사용자", failed)
        self.assertIn("  - 문장대로라면: 받아들여져야 합니다", failed)
        self.assertIn("  - 실제로는: 어떤 규칙도 거절하지 않았지만", failed)
        # the developer reads no SQL, no table identifier from the example, no error code and no reason 2d found
        for word in ("INSERT", "nb.food_ingredients", "23502", "2단계의 마지막 검토", "The example follows"):
            self.assertNotIn(word, failed)

    def test_a_failure_with_no_words_from_step_2_shows_what_was_judged_without_sql(self):
        failed = self.text.split("### `family_foods.Owner`")[1].split("###")[0]
        self.assertIn("사용자가 nb.family_foods 에 row 를 더할 때, 앱은 그 row 를 더한 사용자를 user_id 에 넣는다.", failed)
        self.assertIn("  - 실제로는: 규칙에 따른 거절이 아니라 오류로 끝났습니다", failed)
        self.assertNotIn("23502", failed)
        self.assertNotIn("INSERT", failed)

    def test_every_passed_rule_is_listed_under_its_table_with_its_sentence_only(self):
        listing = self.text.split("## 통과한 규칙")[1]
        self.assertEqual(listing.splitlines()[2], "### nb.profiles Table")
        self.assertEqual([line.split("`")[1] for line in listing.splitlines() if line.startswith("- `")],
                         ["profiles.A1", "profiles.A2", "profiles.T1", "across.S1", "nb_food_key"])
        self.assertIn("### 여러 Table에 걸쳐 지켜야 할 조건", listing)
        self.assertNotIn("예시", listing)

    def test_plain_words_for_what_step_2_judged(self):
        self.assertEqual(reports.plain_verdict("accepted, not refused"), "거절되어야 하는 쓰기가 받아들여졌습니다")
        self.assertEqual(reports.plain_verdict("refused by meals.A2: permission denied for table meals"),
                         "받아들여져야 하는 쓰기를 규칙 meals.A2 이 거절했습니다")
        self.assertTrue(reports.plain_verdict("refused by meals.S1, not by meals.A2, the rule it tests: a refused "
                                              "example passes only when its own rule refuses it")
                        .startswith("이 예시에서 시험하는 규칙 meals.A2 대신 규칙 meals.S1에서 거절했습니다"))
        self.assertEqual(reports.plain_verdict("something new"), "something new")


class Step4Report(unittest.TestCase):
    def setUp(self):
        self.text, self.summary = reports.step4_report(
            title="NurtureBites", stories=session.stories_of(text("stories.md")),
            criteria=jsonl("step4.criteria.jsonl"), tests=jsonl("step4.tests.jsonl"),
            results=jsonl("step4.story_results.jsonl"), triage=jsonl("step4.story_triage.jsonl"),
            runs=["step4/20261127-203357-run"])

    def test_the_numbers(self):
        self.assertEqual(self.summary, {"stories": 9, "stories_passed": 2, "criteria": 4, "criteria_passed": 2,
                                        "criteria_run": 4, "failed": {"s3.c3": "test", "s5.c2": "criterion"}})

    def test_a_failure_shows_its_cause_and_where_it_goes_back(self):
        part = self.text.split("#### s3.c3")[1].split("####")[0]
        self.assertIn("· 통과하지 못함", part)
        self.assertIn("- 실패 이유: 요청 뒤 확인 값이 '100 grams' 가 아니라 'about 100 grams' 입니다", part)
        self.assertIn("- 원인: 시험 코드 오류", part)
        self.assertIn("다시 진행할 단계: 4단계: 다음 사용자 요구 시험에서 이 확인 기준의 시험 코드를 다시 작성합니다", part)
        self.assertIn("| s5.c2 | 확인 기준 오류 |", self.text)

    def test_a_criterion_that_passes_now_shows_no_earlier_cause_and_a_dropped_one_is_not_tested(self):
        part = self.text.split("#### s8.c3")[1].split("####")[0]
        self.assertIn("· 통과", part)
        self.assertNotIn("원인", part)
        self.assertNotIn("s9.c3", self.text)
        self.assertIn("| s9 | 못함 | 0/0 |", self.text)
        self.assertIn("| s8 | 해냄 | 1/1 |", self.text)


class ApplyAndAsk(unittest.TestCase):
    def test_the_apply_report(self):
        before = text("step1.v1.md")
        edited = before.replace("has a meal_type.", "has a meal_type and a setting.")
        after = edited.replace("- `meals.T2` When a meal is deleted, the app deletes its foods in nb.meal_foods.\n",
                               "")
        asked = SP.questions(text("step1.v1.questions.md"))
        report, summary = reports.apply_report(
            title="NurtureBites", n=2, before=before, after=after, draft=before, edited=edited, asked_before=asked,
            asked_after={**asked, 18: "Should a meal keep its setting? Chosen: yes. (s2)"},
            answers=None, runs=["step1/20261128-101000-add", "step1/20261128-101005-fix"], status="ok")
        self.assertEqual(summary["changes"], {"trigger": {"added": 0, "changed": 0, "removed": 1},
                                              "constraint": {"added": 0, "changed": 1, "removed": 0}})
        self.assertEqual(summary["changed_after_edit"], 1)
        self.assertEqual(summary["new_questions"], [18])
        self.assertIn("- 반영한 내용: 직접 수정한 앱 명세서", report)
        self.assertIn("  - 전: - `meals.S2` A meal whose status is `served` or `reviewed` has a meal_type.", report)
        self.assertIn("18. Should a meal keep its setting?", report)
        edit_part = report.split("## 직접 수정한 앱 명세서에 1단계에서 추가로 변경한 내용")[1].split("## 질문")[0]
        self.assertIn("삭제 · 자동 처리 규칙 `meals.T2`", edit_part)
        self.assertNotIn("meals.S2", edit_part)

    def test_the_ask_report(self):
        row = jsonl("step4.story_results.jsonl")[0]
        result = {"title": "NurtureBites", "request": "Rice porridge is one of Leo's familiar foods.", "user": "alice",
                  "answer": row["agent_answer"], "ended": row["agent_ended"], "turns": row["agent_turns"],
                  "statements": row["agent_statements"], "committed": row["agent_committed"], "seconds": 30.0,
                  "cost_usd": row["agent_cost_usd"], "step3_run": "20261128-101500-deploy"}
        report = reports.ask_report(1, result)
        self.assertIn("- 요청 (alice): Rice porridge is one of Leo's familiar foods.", report)
        self.assertIn("2. `INSERT INTO nb.familiar_foods (name) VALUES ('rice porridge') RETURNING id, name, form, "
                      "note` → 받아들여짐", report)
        saved = report.split("## 앱에 저장된 쓰기")[1]
        self.assertIn("INSERT INTO nb.familiar_foods", saved)
        self.assertNotIn("SELECT", saved)  # a read the agent ran outside a transaction is committed, not saved


class SessionPieces(unittest.TestCase):
    def test_a_free_port_is_the_lowest_one_nothing_holds(self):
        self.assertEqual(session.choose_port(range(18600, 18605), {18600, 18601, 18603}), 18602)
        with self.assertRaises(SystemExit):
            session.choose_port(range(18600, 18602), {18600, 18601})

    def test_the_ports_every_app_names_are_taken(self):
        taken = session.app_ports()
        self.assertIn(18201, taken)  # NurtureBites' server
        self.assertIn(55461, taken)  # and its PostgreSQL
        self.assertFalse(taken & set(session.SERVER_PORTS) or taken & set(session.DB_PORTS))

    def test_failing_criteria_are_the_kept_ones_that_did_not_pass(self):
        self.assertEqual(session.failing(jsonl("step4.story_results.jsonl"), jsonl("step4.criteria.jsonl")),
                         {"s3.c3", "s5.c2"})


class KoreanView(unittest.TestCase):
    """The state spec as the study's web page shows it (spec.korean_view) and saves it back (spec.english_form)."""

    def test_every_state_spec_in_the_repo_comes_back_unchanged(self):
        root = HERE.parents[2]
        specs = [p for p in root.rglob("*.md") if ".git" not in p.parts and "worktrees" not in p.parts
                 and re.search(r"^# .*? state schema — ", p.read_text(encoding="utf-8", errors="replace"), re.M)]
        self.assertGreater(len(specs), 10)
        for p in specs:
            text = p.read_text(encoding="utf-8")
            with self.subTest(spec=str(p.relative_to(root))):
                self.assertEqual(SP.english_form(SP.korean_view(text), text), text)

    def test_the_draft_shows_no_fixed_english_word_and_no_app_name(self):
        draft = (HERE.parent / "inputs" / "draft.md").read_text(encoding="utf-8")
        view = SP.korean_view(draft)
        self.assertTrue(view.startswith(SP.VIEW_TITLE + "\n"))
        self.assertNotIn("NurtureBites", view)
        for word in ("**Access**", "**Triggers**", "**State constraints**", "**Owner**", "**Time zone**", "· stored",
                     "| type |", "set by", "## App code", "## Out of scope", "across tables", "ISO 8601 text", " · sql"):
            self.assertNotIn(word, view)
        for line in view.splitlines():
            if line.startswith("| `"):
                cells = line.split("|")
                self.assertNotIn(cells[3].strip(), ("user", "app", "user, app"))

    def test_an_edit_made_in_korean_is_saved_in_the_formats_words(self):
        draft = (HERE.parent / "inputs" / "draft.md").read_text(encoding="utf-8")
        view = SP.korean_view(draft).replace("| `time_zone` | 문자열 | 사용자 agent |", "| `time_zone` | 문자열 | 사용자 agent·앱 |")
        saved = SP.english_form(view, draft)
        self.assertIn("| `time_zone` | text | user, app |", saved)
        self.assertEqual(saved.splitlines()[0], draft.splitlines()[0])
        self.assertEqual(sum(a != b for a, b in zip(saved.splitlines(), draft.splitlines())), 1)

    def test_a_report_quotes_a_column_in_korean(self):
        line = "| `updated_at` | time (ISO 8601 text in UTC; moment) | app | 바뀐 시각 |"
        self.assertEqual(SP.korean_item("column", line), "| `updated_at` | 날짜·시각 (UTC 기준 ISO 8601 문자열; 시각) | 앱 | 바뀐 시각 |")


class InPlaceEdits(unittest.TestCase):
    """spec.view_lines and spec.apply_view_edits: what the study page lets a participant edit where it is shown."""

    def setUp(self):
        self.draft = (HERE.parent / "inputs" / "draft.md").read_text(encoding="utf-8")
        self.view = SP.korean_view(self.draft)
        self.rows, self.lists = SP.view_lines(self.view)

    def test_no_edit_changes_nothing_in_any_state_spec(self):
        root = HERE.parents[2]
        for p in root.rglob("*.md"):
            if ".git" in p.parts or "worktrees" in p.parts:
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            if re.search(r"^# .*? state schema — ", text, re.M):
                view = SP.korean_view(text)
                with self.subTest(spec=str(p.relative_to(root))):
                    self.assertEqual(SP.apply_view_edits(view, {}), view)

    def test_an_edited_sentence_changes_its_line_only(self):
        rule = next(r for r in self.rows if r["kind"] == "rule")
        new = SP.apply_view_edits(self.view, {"set": {str(rule["i"]): ["바뀐 문장"]}})
        changed = [(a, b) for a, b in zip(self.view.split("\n"), new.split("\n")) if a != b]
        self.assertEqual(changed, [(rule["text"], rule["prefix"] + "바뀐 문장")])
        self.assertTrue(rule["prefix"].startswith("- `"))  # the id is fixed

    def test_fixed_lines_cannot_be_set(self):
        fixed = [r for r in self.rows if r["kind"] in ("label", "table", "head", "sep", "section", "title")]
        edits = {"set": {str(r["i"]): ["x"] for r in fixed}, "delete": [r["i"] for r in fixed]}
        self.assertEqual(SP.apply_view_edits(self.view, edits), self.view)

    def test_an_added_rule_takes_the_next_id_after_its_list(self):
        spot = self.lists["rules:profiles.A"]
        new = SP.apply_view_edits(self.view, {"add": [{"after": spot["after"], "kind": "rule", "id": spot["next"],
                                                        "segs": ["사용자는 자기 row 를 지운다."]}]})
        lines = new.split("\n")
        self.assertEqual(lines[spot["after"] + 1], f"- `{spot['next']}` 사용자는 자기 row 를 지운다.")
        taken = SP.apply_view_edits(self.view, {"add": [{"after": spot["after"], "kind": "rule", "id": "profiles.A1",
                                                          "segs": ["x"]}]})
        self.assertEqual(taken, self.view)  # an id that is already there is not added again
        self.assertIn(spot["next"], SP.english_form(new, self.draft))

    def test_table_names_show_without_the_app_prefix_and_get_it_back(self):
        self.assertNotIn("nb.", self.view)
        self.assertIn("## profiles Table", self.view.split("\n"))
        rule = next(r for r in self.rows if r["kind"] == "rule" and r["prefix"].startswith("- `meals."))
        new = SP.apply_view_edits(self.view, {"set": {str(rule["i"]): ["`meals` 의 row 는 `meal_foods` 가 하나 이상이다."]}})
        english = SP.english_form(new, self.draft)
        self.assertIn(rule["prefix"] + "`nb.meals` 의 row 는 `nb.meal_foods` 가 하나 이상이다.",
                      english.split("\n"))
        self.assertIn(rule["prefix"].split("`")[1], english)  # the rule id keeps its form (meals.A1, not nb.meals.A1)

    def test_a_deleted_column_and_an_added_one(self):
        col = next(r for r in self.rows if r["kind"] == "column")
        spot = self.lists["columns:profiles"]
        new = SP.apply_view_edits(self.view, {"delete": [col["i"]], "add": [
            {"after": spot["after"], "kind": "column", "segs": ["nickname", "문자열", "사용자 agent", "보호자가 부르는 이름 | 별명"]}]})
        self.assertNotIn(col["text"], new.split("\n"))
        self.assertIn("| `nickname` | 문자열 | 사용자 agent | 보호자가 부르는 이름 / 별명 |", new.split("\n"))
        english = SP.english_form(new, self.draft)
        self.assertIn("| `nickname` | text | user | 보호자가 부르는 이름 / 별명 |", english)


if __name__ == "__main__":
    unittest.main()
