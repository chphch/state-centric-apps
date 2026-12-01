"""The study page's view of the state spec (spec.korean_view, view_lines, apply_view_edits): App code is shown as
"추가 함수", each function's description one sentence per bullet, and saving gives back the same line."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import spec as SP  # noqa: E402

DESC = ("그 사용자의 식사를 찾는다. 대소문자는 무시한다(`a` 와 `A` 는 맞는다). "
        "query 가 비어 있으면 아무 줄도 돌려주지 않는다.")
SPEC = ("# nb state schema — v1\n\n## App code\n"
        f"- `search_meals(query)` · sql: {DESC}\n- `notify(id)` · server: 보낸다.\n")


def _func_rows(view):
    rows, _ = SP.view_lines(view)
    return [r for r in rows if r["kind"] == "func"]


def test_heading_and_sentences():
    view = SP.korean_view(SPEC)
    assert "## 추가 함수" in view.split("\n")
    assert "- `search_meals(query)`: 그 사용자의 식사를 찾는다." in view and "- `notify(id)` · 서버 코드: 보낸다." in view
    first = _func_rows(view)[0]
    assert first["segs"] == ["그 사용자의 식사를 찾는다.", "대소문자는 무시한다(`a` 와 `A` 는 맞는다).",
                             "query 가 비어 있으면 아무 줄도 돌려주지 않는다."]
    assert " ".join(first["segs"]) == DESC
    assert SP.english_form(view, SPEC) == SPEC


def test_saving_unchanged_sentences_keeps_the_line():
    view = SP.korean_view(SPEC)
    r = _func_rows(view)[0]
    assert SP.apply_view_edits(view, {"set": {str(r["i"]): r["segs"]}}) == view


def test_one_sentence_edited_or_emptied():
    view = SP.korean_view(SPEC)
    r = _func_rows(view)[0]
    segs = list(r["segs"])
    segs[1] = "대소문자와 띄어쓰기는 무시한다."
    out = SP.english_form(SP.apply_view_edits(view, {"set": {str(r["i"]): segs}}), SPEC)
    assert ("- `search_meals(query)` · sql: 그 사용자의 식사를 찾는다. 대소문자와 띄어쓰기는 무시한다. "
            "query 가 비어 있으면 아무 줄도 돌려주지 않는다.") in out.split("\n")
    segs = list(r["segs"])
    segs[0] = " "
    out = SP.apply_view_edits(view, {"set": {str(r["i"]): segs}})
    assert out.split("\n")[r["i"]].endswith(": 대소문자는 무시한다(`a` 와 `A` 는 맞는다). "
                                             "query 가 비어 있으면 아무 줄도 돌려주지 않는다.")


def test_sentences_round_trip_on_odd_spacing():
    for text in ("한 문장.", "끝에 마침표 없음", "두 칸  띄움. 그대로.", "", "a.b 는 나뉘지 않는다. 끝."):
        assert " ".join(SP.sentences(text)) == text


TABLES = ("# nb state schema — v1\n\n## nb.meals · stored\n하루의 식사 하나.\n\n"
          "| column | type | set by | what it holds |\n|---|---|---|---|\n| `id` | text, key | app | 새 uuid |\n\n"
          "**Access**\n- `meals.A1` 그 사용자의 row.\n\n## Out of scope\n- 공유.\n")


def test_new_table_and_function():
    view = SP.korean_view(TABLES)
    rows, lists = SP.view_lines(view)
    assert lists["functions"].get("missing")
    adds = [{"after": lists["tables"]["after"], "kind": "table", "segs": ["meal_notes", "식사에 붙이는 메모 하나."],
             "columns": [["id", "문자열, key", "앱", "새 uuid"], ["note", "문자열", "사용자 agent", "메모 글"]],
             "rules": {"A": ["그 사용자의 row.", ""], "S": ["note 는 비어 있지 않다."]}},
            {"after": lists["functions"]["after"], "kind": "func", "segs": ["f(x)", "서버 코드", "보낸다."]},
            {"after": lists["functions"]["after"], "kind": "func", "segs": ["g()", "", "센다.", " "]}]
    out = SP.english_form(SP.apply_view_edits(view, {"add": adds}), TABLES)
    assert out == ("# nb state schema — v1\n\n## nb.meals · stored\n하루의 식사 하나.\n\n"
                   "| column | type | set by | what it holds |\n|---|---|---|---|\n| `id` | text, key | app | 새 uuid |\n\n"
                   "**Access**\n- `meals.A1` 그 사용자의 row.\n\n"
                   "## nb.meal_notes · stored\n식사에 붙이는 메모 하나.\n\n"
                   "| column | type | set by | what it holds |\n|---|---|---|---|\n| `id` | text, key | app | 새 uuid |\n"
                   "| `note` | text | user | 메모 글 |\n\n**Access**\n- `meal_notes.A1` 그 사용자의 row.\n\n"
                   "**State constraints**\n- `meal_notes.S1` note 는 비어 있지 않다.\n\n"
                   "## App code\n\n- `f(x)` · server: 보낸다.\n- `g()` · sql: 센다.\n\n## Out of scope\n- 공유.\n")
    assert SP.english_form(SP.korean_view(out), out) == out


def test_new_table_or_function_that_cannot_be_written():
    view = SP.korean_view(TABLES)
    _, lists = SP.view_lines(view)
    for add, words in (({"kind": "table", "segs": ["Meal Notes"]}, "영문 소문자"),
                       ({"kind": "table", "segs": ["meals"]}, "이미 있습니다"),
                       ({"kind": "func", "segs": ["", "", "센다."]}, "이름"),
                       ({"kind": "func", "segs": ["f()", "다른 것", "센다."]}, "종류")):
        add["after"] = lists["tables"]["after"]
        try:
            SP.apply_view_edits(view, {"add": [add]})
        except ValueError as e:
            assert words in str(e)
        else:
            raise AssertionError(add)


ZONED = ("# nb state schema — v1\n\n**Time zone** per user: `nb.profiles.time_zone` in the row whose `user_id` is the user, "
         "else Asia/Seoul\n\n## nb.profiles · stored\n보호자.\n\n| column | type | set by | what it holds |\n|---|---|---|---|\n"
         "| `user_id` | text, key | app | 보호자 |\n| `time_zone` | text | user | 시간대 |\n")


def test_typed_spaces_keep_the_time_zone_line():
    """t1 (2026-12-01): spaces typed into the time zone line came back as no-break spaces and step 2 stopped."""
    view = SP.korean_view(ZONED)
    r = next(r for r in SP.view_lines(view)[0] if r["kind"] == "zone")
    seg = r["segs"][0].replace("그 사용자를 가리키는", "그 사용자를\xa0 \xa0 \xa0가리키는")
    assert SP.english_form(SP.apply_view_edits(view, {"set": {str(r["i"]): [seg]}}), ZONED) == ZONED
    seg = r["segs"][0].replace("Asia/Seoul", "Asia/Tokyo")
    assert "else Asia/Tokyo" in SP.english_form(SP.apply_view_edits(view, {"set": {str(r["i"]): [seg]}}), ZONED)
    assert "**Time zone** UTC" in SP.english_form(SP.apply_view_edits(view, {"set": {str(r["i"]): ["UTC"]}}), ZONED)


def test_a_time_zone_line_out_of_its_form_is_refused():
    view = SP.korean_view(ZONED)
    r = next(r for r in SP.view_lines(view)[0] if r["kind"] == "zone")
    try:
        SP.apply_view_edits(view, {"set": {str(r["i"]): ["보호자마다 다른 시간대"]}})
    except ValueError as e:
        assert "시간대 줄은" in str(e)
    else:
        raise AssertionError("not refused")


def test_a_heading_from_an_older_page_still_saves():
    """A page drawn before 2026-12-01 showed "## meals 표"; saving its view gives the same spec."""
    view = SP.korean_view(TABLES)
    assert "## meals Table" in view.split("\n")
    old = view.replace("## meals Table", "## meals 표")
    assert SP.english_form(old, TABLES) == TABLES
