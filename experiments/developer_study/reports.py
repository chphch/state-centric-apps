"""What a participant reads after each command of a session (README.md §세션), rendered from the files the app
builder's steps keep in their run folders (../shared/app_builder/runs.py): what step 1 changed in the state spec,
each state rule's examples as step 2 ran them, each story's acceptance criteria as step 4 ran them with the cause of
each failure, and the agent's work on a request the participant tried. Pure functions over the files' contents, so
that tests run them on samples of a real run. Standard library only.

The reports speak Korean; what the app builder wrote (sentences, examples, reasons, the agent's answer) stays as it
wrote it.
"""
from __future__ import annotations

import json
import re
from typing import Any

import spec as SP

PASS, FAIL = "통과", "통과하지 못함"



# step 4's verdicts as story_tester writes them (English, which its triage call reads), said in Korean for a reader
_WHY_KO = (
    (r"^after the request the check gives (.*), not (.*)$", r"요청 뒤 확인 값이 \2 가 아니라 \1 입니다"),
    (r"^before the request the check gives (.*), not (.*)$", r"요청 전 확인 값이 \2 가 아니라 \1 입니다"),
    (r"^the agent changed the app's data on a request that only asks$", "묻기만 하는 요청인데 AI 비서가 앱의 데이터를 바꿨습니다"),
    (r"^the answer does not give (.*)$", r"답에 기대한 값 \1 이 없습니다"),
    (r"^Given did not run on this copy$", "처음 상태를 만들지 못했습니다"),
    (r"^no usable test$", "쓸 수 있는 시험 코드가 없습니다"),
    (r"^no test written$", "시험 코드를 쓰지 못했습니다"),
    (r"^the check failed after the request: (.*)$", r"요청 뒤 확인이 오류로 끝났습니다: \1"),
    (r"^the run broke: (.*)$", r"실행이 중간에 멈췄습니다: \1"),
)


def why_ko(why: str) -> str:
    for pattern, korean in _WHY_KO:
        if re.match(pattern, why, flags=re.S):
            return re.sub(pattern, korean, why, count=1, flags=re.S)
    return why

def _j(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _code(text: str) -> str:
    """One line as inline code, whatever backticks it holds."""
    text = " ".join(str(text).split())
    fence = "``" if "`" in text else "`"
    return f"{fence}{text}{fence}" if fence == "`" else f"{fence} {text} {fence}"


def _short(value: Any, limit: int = 400) -> str:
    text = value if isinstance(value, str) else _j(value)
    return text if len(text) <= limit else text[:limit] + f"… ({len(text)}자)"


# ── step 1: what an apply changed in the state spec ────────────────────────────────────────────────────────────────
STATUS_WORDS = {"added": "추가", "changed": "수정", "removed": "삭제"}
def run_status(status: str) -> str:
    """session.py's status of a command in Korean: "ok", "nothing to apply", "step N failed (exit K)"."""
    m = re.match(r"^step (\S+)(?: story-examples)? failed(?: \(exit (-?\d+)\))?$", status or "")
    if m:
        return f"{m[1]}단계 실패" + (f" (종료 코드 {m[2]})" if m[2] else "")
    return {"ok": "완료", "nothing to apply": "반영할 내용 없음"}.get(status, status)


def changes_lines(changes: list[SP.Change]) -> list[str]:
    """The changes grouped by table entry (then what is outside one), each with its text before and after."""
    if not changes:
        return ["변경된 내용이 없습니다.", ""]
    groups: dict[str, list[SP.Change]] = {}
    for c in changes:
        groups.setdefault(f"{c.table} Table" if c.table else "Table 밖", []).append(c)
    out: list[str] = []
    for name, mine in groups.items():
        out += [f"### {name}", ""]
        for c in mine:
            out.append(f"- {STATUS_WORDS[c.status]} · {SP.KIND_WORDS[c.kind]} {_code(c.label)}")
            for word, text_ in (("전", c.old), ("후", c.new)):
                lines = (text_ or "").splitlines()
                if c.kind == "table" and c.status == "changed":  # the heading is the label; its description changed
                    lines = [x for x in lines if not x.startswith("## ")] or lines
                if text_ is not None:
                    out += [f"  - {word}: {SP.korean_item(c.kind, line)}" for line in lines]
        out.append("")
    return out


def counts_table(counts: dict[str, dict[str, int]]) -> list[str]:
    if not counts:
        return ["변경된 내용이 없습니다."]
    out = ["| 종류 | 추가 | 수정 | 삭제 |", "|---|---|---|---|"]
    out += [f"| {SP.KIND_WORDS[k]} | {v['added']} | {v['changed']} | {v['removed']} |" for k, v in counts.items()]
    return out


def apply_report(*, title: str, n: int, before: str, after: str, draft: str, edited: str | None,
                 asked_before: dict[int, str], asked_after: dict[int, str], answers: dict[str, Any] | None,
                 runs: list[str], status: str, tail: str = "") -> tuple[str, dict[str, Any]]:
    """The report of the n-th apply, and its numbers for the log. before: the state spec before the apply;
    edited: the participant's own edit of it (None: none); after: the state spec step 1 left; draft: the state
    spec the participant started from."""
    changes = SP.diff(before, after)
    from_draft = SP.counts(SP.diff(draft, after))
    new_q = sorted(set(asked_after) - set(asked_before))
    gone_q = sorted(set(asked_before) - set(asked_after))
    lines = [f"# 1단계 반영 {n} — {title}", ""]
    what = []
    if answers is not None:
        what.append(f"답변 파일 (지난번 반영 이후 추가하거나 수정한 줄 {answers['new_lines']}개; 답한 질문 "
                    f"{len(answers['answered'])}개 / 질문 {len(asked_before)}개; 검토 메모 항목 {answers['review_notes']}개)")
    if edited is not None:
        what.append("직접 수정한 앱 명세서")
    lines += [f"- 반영한 내용: {', '.join(what) or '없음'}",
              f"- 1단계 실행: {', '.join(runs) or '없음'} ({run_status(status)})",
              f"- 앱 명세서 변경 사항: {len(changes)}곳", ""]
    if status != "ok":
        lines += ["1단계를 끝까지 실행하지 못했습니다. 마지막 출력:", "", "```", tail.strip()[-3000:], "```", ""]
    lines += ["## 변경 사항 (이번 반영 전 → 후)", ""] + changes_lines(changes)
    if edited is not None:
        lines += ["## 직접 수정한 앱 명세서에 1단계에서 추가로 변경한 내용",
                  "", "직접 수정한 앱 명세서를 1단계에서 형식에 맞추거나 답변을 반영하면서 추가로 변경한 내용입니다.", ""]
        lines += changes_lines(SP.diff(edited, after))
    lines += ["## 질문", ""]
    if new_q:
        lines += ["1단계에서 추가된 질문입니다 (질문 목록에서도 볼 수 있습니다):", ""] + [f"{q}. {asked_after[q]}" for q in new_q] + [""]
    if gone_q:
        lines += [f"삭제된 질문: {', '.join(map(str, gone_q))}", ""]
    if not new_q and not gone_q:
        lines += ["추가되거나 삭제된 질문이 없습니다.", ""]
    lines += ["## 초안 대비 누적 변경 건수", ""] + counts_table(from_draft) + [""]
    diff = SP.unified(before, after, "이번 반영 전", "이번 반영 뒤")
    if diff:
        lines += ["## 줄 단위 차이", "", "```diff", diff.rstrip("\n"), "```", ""]
    summary = {"changes": SP.counts(changes), "changes_total": len(changes), "from_draft": from_draft,
               "new_questions": new_q, "removed_questions": gone_q}
    if edited is not None:
        summary["changed_after_edit"] = len(SP.diff(edited, after))
    return "\n".join(lines).rstrip("\n") + "\n", summary


# ── step 2: each state rule and its examples ───────────────────────────────────────────────────────────────────────
RULE_KIND_WORDS = {"read": "접근 권한 규칙 · 읽기", "write": "접근 권한 규칙 · 쓰기", "trigger": SP.KIND_WORDS["trigger"],
                   "constraint": SP.KIND_WORDS["constraint"], "function": SP.KIND_WORDS["function"],
                   "declaration": SP.KIND_WORDS["declaration"]}
RULE_STATUS = {"passed": PASS, "failed": FAIL, "not run": "미실행 (Table 을 만들지 못했습니다)",
               "untranslated": "SQL 변환 실패"}
EXAMPLE_KINDS = {"accept": "허용해야 하는 쓰기", "refuse": "거절해야 하는 쓰기", "read": "읽기", "function": "함수 호출",
                 "unviolable": "어떤 쓰기로도 어길 수 없다는 주장", "broken": "제약을 위반한 state"}
# What step 2's judge writes when an example does not come out as expected (rule_checker.judge), in plain words.
VERDICTS = [
    (r"^failed with an error that is not a refusal: (.*)$", "규칙에 따른 거절이 아니라 오류로 끝났습니다"),
    (r"^accepted, not refused$", "거절되어야 하는 쓰기가 받아들여졌습니다"),
    (r"^refused by (.*?), not by (\S+), the rule it tests.*$",
     "이 예시에서 시험하는 규칙 {1} 대신 규칙 {0}에서 거절했습니다 (거절해야 하는 예시는 해당 규칙에서 거절해야 통과합니다)"),
    (r"^refused by (.*?): (.*)$", "받아들여져야 하는 쓰기를 규칙 {0} 이 거절했습니다"),
    (r"^returned (.*), not (.*)$", "반환값이 예상과 다릅니다: {0} (기대: {1})"),
    (r"^after: no row of (\S+) matches (.*)$", "쓰기 후 {0}에 예상한 row가 없습니다: {1}"),
    (r"^gone: (\S+) still has a row matching (.*)$", "삭제되어야 할 row가 {0}에 남아 있습니다: {1}"),
    (r"^the call failed: (.*)$", "함수 호출에 실패했습니다: {0}"),
    (r"^the constraint's check failed: (.*)$", "조건을 검사하는 코드가 오류로 끝났습니다"),
    (r"^the constraint's check found (.*), not (.*)$", "조건을 어긴 row 를 찾는 코드가 예상과 다른 row 를 찾았습니다: {0} (기대: {1})"),
    (r"^the constraint's check did not run$", "조건을 검사하는 코드가 실행되지 않았습니다"),
    (r"^the example cannot run: (.*)$", "예시를 실행할 수 없습니다: {0}"),
]


def plain_verdict(text: str) -> str:
    for pattern, words in VERDICTS:
        m = re.match(pattern, text, re.DOTALL)
        if m:
            return words.format(*m.groups())
    return text


def rule_kind(rid: str) -> str:
    m = re.match(r"^[a-z_][a-z0-9_]*\.(A|T|S)(\d+)$", rid)
    if m:
        return ("read" if m[2] == "1" else "write") if m[1] == "A" else {"T": "trigger", "S": "constraint"}[m[1]]
    if re.match(r"^[a-z_][a-z0-9_]*\.(Owner|Delete)$", rid):
        return "declaration"
    return "function"


def declaration_words(table: str, part: str, column: str) -> str:
    """A declaration line in Korean, with the meaning of step 2's sentence for it (rule_checker.declaration_sentence)."""
    if part == "Owner":
        return f"사용자가 {table} 에 row 를 더할 때, 앱은 그 row 를 더한 사용자를 {column} 에 넣는다."
    return f"사용자가 {table} 의 row 를 지울 때, 앱은 row 를 남기고 {column} 에 지운 시각을 적는다."


def targets(spec_text: str, statuses: dict[str, str]) -> list[tuple[str, str, str]]:
    """(rule id, the part of the state spec it is in, its sentence) of every state rule, SQL function and
    declaration, in the state spec's order; ids step 2 knows that the state spec does not name come last."""
    out: list[tuple[str, str, str]] = []
    for item in SP.parse(spec_text):
        where = f"{item.table} Table" if item.table else "여러 Table에 걸쳐 지켜야 할 조건"
        if item.kind in ("access", "trigger", "constraint"):
            out.append((item.label, where, re.sub(r"^- `[^`]+`\s*", "", item.text)))
        elif item.kind == "declaration":
            m = re.match(r"^\*\*(Owner|Delete)\*\*\s*`([^`]+)`", item.text)
            out.append((item.label, where, declaration_words(item.table or "", m[1], m[2]) if m else item.text))
        elif item.kind == "function" and " · sql" in item.text:
            out.append((item.label, SP.KIND_WORDS["function"],
                        re.sub(r"^- ", "", SP.korean_item("function", item.text))))  # as the spec page shows it
    known = {t[0] for t in out}
    out += [(rid, "앱 명세서에 없는 규칙", "") for rid in statuses if rid not in known]
    return out


def failure_lines(e: dict[str, Any], said: dict[str, Any] | None, verdict: str) -> list[str]:
    """One failed example as the developer reads it: in step 2's words (2e, rule_checker.explain_failures), or, when
    2e has none for it, its kind and what was judged, without its SQL."""
    n = str(e.get("id", "")).rsplit("#", 1)[-1]
    who = f" · {e['as']} 사용자" if e.get("as") not in (None, "") else ""
    lines = [f"- 예시 {n} · {EXAMPLE_KINDS.get(e.get('kind', ''), e.get('kind', ''))}{who}"]
    if said:
        for key, word in (("situation", "상황"), ("write", "한 일"), ("expected", "문장대로라면"),
                          ("actual", "실제로는")):
            if said.get(key):
                lines.append(f"  - {word}: {said[key]}")
        return lines
    # the example writer's own note is not shown: it is written for the checker and may speak SQL
    lines.append(f"  - 실제로는: {plain_verdict(verdict)}")
    lines.append("  - (2단계가 이 예시를 말로 풀어 쓰지 못했습니다. 진행자에게 알려 주세요.)")
    return lines


def coverage_words(problem: str) -> str:
    m = re.match(r"^\S+ has no (\w+) example$", problem)
    return f"{EXAMPLE_KINDS.get(m[1], m[1])} 예시가 없습니다" if m else problem


def step2_report(*, title: str, spec_text: str, compiled: dict[str, Any], examples: list[dict[str, Any]],
                 runs_json: dict[str, Any], fixes: list[dict[str, Any]], run: str,
                 failures: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    """Step 2's report: each rule that did not pass with its sentence and its failed examples told in words (2e's
    <version>.failures.json), then every rule that passed with its sentence. The developer reviews failures without
    reading SQL (../../REQUIREMENTS.md §논문 서술, the two-process line, @user 2026-11-28), so the report shows no
    statement, no translation and no reason 2d found. Returns the report and its numbers for the log. `fixes` is kept
    for the log's callers; the report does not use it."""
    del fixes
    failures = failures or {}
    statuses: dict[str, str] = dict(runs_json.get("rules") or {})
    entries = {**(compiled.get("rules") or {}), **(compiled.get("function_notes") or {}),
               **(compiled.get("declarations") or {})}
    by_rule: dict[str, list[dict[str, Any]]] = {}
    for e in examples:
        by_rule.setdefault(e.get("rule"), []).append(e)
    listed = targets(spec_text, statuses)
    failed = [rid for rid, _, _ in listed if statuses.get(rid, "passed") != "passed"]
    shown = [rid for rid, _, _ in listed if rid in statuses]

    def head(rid: str) -> str:
        return f"`{rid}` · {RULE_KIND_WORDS[rule_kind(rid)]} · {RULE_STATUS.get(statuses.get(rid), statuses.get(rid))}"

    def body(rid: str, sentence: str) -> list[str]:
        entry = entries.get(rid) or {}
        told = failures.get(rid) or {}
        said = {x.get("id"): x for x in told.get("examples") or [] if isinstance(x, dict)}
        out = [f"문장: {entry.get('sentence') or sentence or '(앱 명세서에 없음)'}", ""]
        if told.get("summary"):
            out += [f"요약: {told['summary']}", ""]
        if statuses.get(rid) in ("not run", "untranslated") or entry.get("problems") or entry.get("build_error"):
            out.append("- 이 규칙을 코드로 옮기지 못해 예시를 실행하지 못했습니다")
        for problem in entry.get("coverage") or []:
            out.append(f"- 빠진 예시: {coverage_words(problem)}")
        verdicts = entry.get("examples") or {}
        for e in by_rule.get(rid, []):
            v = verdicts.get(e.get("id"))
            if v and v != "pass" and e.get("kind") != "unviolable":
                out += failure_lines(e, said.get(e.get("id")), v)
        return out + [""]

    passed = sum(1 for rid in shown if statuses.get(rid) == "passed")
    lines = [f"# 2단계 결과 — {title}", "",
             f"- 2단계 실행: {run}",
             f"- 규칙 {len(shown)}개 가운데 {passed}개가 통과했습니다"
             + (f". 통과하지 못한 규칙 {len(failed)}개: " + ", ".join(f"`{r}`" for r in failed) if failed else "."),
             "", ("2단계에서는 각 규칙의 문장만 보고 규칙대로라면 받아들여질 쓰기와 거절될 쓰기를 예시로 만들고, 모든 규칙이 "
                  "적용된 앱에서 예시를 실행해 문장대로 동작하는지 확인합니다. 예상과 다른 예시는 2단계가 정해진 횟수만큼 스스로 "
                  "고쳐 다시 실행합니다. 아래의 통과하지 못한 규칙은 그 뒤에도 예상과 다른 예시가 남은 규칙입니다."),
             "", ("예시마다 '문장대로라면' 이 문장을 쓸 때 뜻한 것과 같은지 보세요. 다르면 문장이 뜻과 다르게 읽히는 것이니 "
                  "문장을 고치세요. 같으면 문장은 맞고 2단계가 만든 코드가 틀린 것이니, 문장을 그대로 두고 다시 만들면 "
                  "2단계가 다시 고칩니다."), ""]
    sentence_of = {rid: s for rid, _, s in listed}
    if failed:
        lines += ["## 통과하지 못한 규칙", ""]
        for rid in failed:
            lines += [f"### {head(rid)}", ""] + body(rid, sentence_of.get(rid, ""))
    lines += ["## 통과한 규칙", ""]
    group = None
    for rid, where, sentence in listed:
        if rid not in statuses or rid in failed:
            continue
        if where != group:
            group = where
            lines += [f"### {where}", ""]
        entry = entries.get(rid) or {}
        lines.append(f"- {head(rid)} — {entry.get('sentence') or sentence}")
    summary = {"rules": len(shown), "passed": passed, "failed": failed,
               "examples": len(examples),
               "examples_not_as_expected": sum(1 for e in examples
                                               if (entries.get(e.get("rule")) or {}).get("examples", {})
                                               .get(e.get("id"), "pass") != "pass"),
               "explained": sorted(r for r in failed if (failures.get(r) or {}).get("examples")
                                   or (failures.get(r) or {}).get("summary"))}
    return "\n".join(lines).rstrip("\n") + "\n", summary


# ── step 4: each story's acceptance criteria ───────────────────────────────────────────────────────────────────────
CAUSES = {
    "run": ("실행 문제", "AI 비서의 모델 호출이 끊겼거나, AI 비서 없이 다시 실행하면 통과합니다",
            "다음 사용자 요구 시험에서 다시 실행합니다"),
    "criterion": ("확인 기준 오류", "확인 기준이 사용자 요구에 적힌 내용을 시험하지 않거나, 처음 상태와 요청에서 기대 결과를 도출할 수 없습니다",
                  "확인 기준은 세션 전에 확정하므로 이번 세션에서는 수정하지 않습니다"),
    "test": ("시험 코드 오류", "시험 코드가 확인 기준의 처음 상태를 구성하지 않거나 해당 질문을 확인하지 않습니다",
             "4단계: 다음 사용자 요구 시험에서 이 확인 기준의 시험 코드를 다시 작성합니다"),
    "agent": ("AI 비서의 계획 오류", "요청과 문서에 수행 방법이 나와 있고 앱에서도 해당 SQL 문을 허용하지만, AI 비서가 계획을 잘못 세웠습니다",
              "앱에서 수정할 내용은 없습니다 (건수를 집계해 보고합니다)"),
    "sentence": ("앱 명세서로 사용자 요구를 수행할 수 없음", ("사용자 요구를 수행하는 데 필요한 데이터가 없거나, 규칙이 사용자 요구 수행에 필요한 작업을 "
                                                   "거절하거나, 문장의 내용이 사용자 요구에 적힌 내용과 다릅니다"),
                 "1단계: 검토 메모(Review)에 수정할 내용을 적거나 앱 명세서를 직접 수정해 반영하세요"),
    "translation": ("규칙의 SQL이 문장과 다르게 동작함", "문장은 사용자 요구에 맞지만 SQL로 변환한 결과가 문장대로 동작하지 않습니다",
                    "2단계: 다음 규칙 시험과 배포에서 이 상황을 해당 규칙의 예시로 추가해 다시 시험합니다"),
    "server_code": ("서버 코드 오류", "서버 코드 함수가 쓴 값이 틀렸습니다",
                    "3단계: 해당 함수의 본문"),
    "device_code": ("기기 코드 오류", "기기에서 실행되는 코드가 쓴 값이 틀렸습니다",
                    "3단계: 해당 함수의 본문"),
}


def kept(criteria: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The criteria step 4 tests: those whose review kept or changed them (story_tester.kept_criteria)."""
    return [c for c in criteria if (c.get("review") or {}).get("verdict") in ("keep", "change")]


def then_words(then: dict[str, Any]) -> str:
    if then.get("kind") == "check":
        return (f"확인 질문 \"{then.get('question')}\"의 답: 요청 전 \"{then.get('before')}\", "
                f"요청 뒤 \"{then.get('after')}\"")
    return f"AI 비서가 답해야 할 값: \"{then.get('value')}\""


def statement_lines(statements: list[dict[str, Any]] | None, indent: str = "  ") -> list[str]:
    if not statements:
        return [f"{indent}- 전송한 SQL 문이 없습니다"]
    out = []
    for i, s in enumerate(statements, 1):
        if s.get("outcome") == "taken":
            got = f"받아들여짐: {_short(s.get('result'), 300)}"
        else:
            got = f"거절됨: {_short(s.get('error'), 600)}"
        out.append(f"{indent}{i}. {_code(s.get('sql', ''))} → {got}")
    return out


def criterion_lines(c: dict[str, Any], test: dict[str, Any] | None, result: dict[str, Any] | None,
                    verdict: dict[str, Any] | None) -> list[str]:
    then = c.get("then") or {}
    passed = bool(result and result.get("passed"))
    state = PASS if passed else ("아직 실행하지 않음" if result is None else FAIL)
    lines = [f"#### {c['id']} · {state}", "", f"- 처음 상태: {c.get('given')}", f"- 요청: {c.get('when')}",
             f"- 기대 결과: {then_words(then)}"]
    if test is not None and test.get("unusable"):
        lines.append(f"- 시험 코드를 작성하지 못했습니다: {_short(test.get('failed'), 800)}")
    if result is None:
        return lines + [""]
    refused = [g for g in result.get("given") or [] if g.get("outcome") == "refused"]
    if refused:
        lines.append(f"- 처음 상태를 구성하지 못했습니다: {_code(refused[0].get('sql', ''))} → {_short(refused[0].get('error'))}")
    if then.get("kind") == "check" and "before" in result:
        expected = ""
        if test and test.get("check"):
            expected = f" (시험 코드의 예상값: {_j(test['check'].get('before'))} → {_j(test['check'].get('after'))})"
        lines.append(f"- 확인 질문의 답: 요청 전 {_j(result.get('before'))}, 요청 뒤 {_j(result.get('after'))}{expected}")
    if result.get("agent_answer") is not None or then.get("kind") == "answer":
        read = result.get("read") or {}
        how = " (모델 호출로 읽은 값: " + str(read.get("read")) + ")" if read.get("by") == "call" else ""
        lines.append(f"- AI 비서의 답: {result.get('agent_answer')}{how}")
    if not passed and result.get("why"):
        lines.append(f"- 실패 이유: {why_ko(str(result['why']))}")
    if not passed:
        if verdict is None:
            lines.append("- 원인: 아직 찾지 않았습니다")
        elif verdict.get("cause") in CAUSES:
            name, meaning, back = CAUSES[verdict["cause"]]
            rules = verdict.get("rules") or []
            lines += [f"- 원인: {name} ({meaning})", f"  - 근거: {verdict.get('why', '')}",
                      f"  - 다시 진행할 단계: {back}"]
            if rules:
                lines.append(f"  - 관련 규칙: {', '.join(f'`{r}`' for r in rules)}")
        else:
            lines.append(f"- 원인: 원인 분석 과정에서 답변을 읽지 못했습니다 ({_short(verdict.get('why'))})")
    if result.get("agent_ended") is not None:
        lines.append(f"- AI 비서: {result.get('agent_turns')}번 주고받은 뒤 종료 ({result.get('agent_ended')}), "
                     f"전송한 SQL 문:")
        lines += statement_lines(result.get("agent_statements"), "  ")
    return lines + [""]


def step4_report(*, title: str, stories: list[tuple[str, str]], criteria: list[dict[str, Any]],
                 tests: list[dict[str, Any]], results: list[dict[str, Any]], triage: list[dict[str, Any]],
                 runs: list[str]) -> tuple[str, dict[str, Any]]:
    """Step 4's report: per story its criteria, pass or fail, and for a failure its cause and the step it goes back
    to. A story passes when every criterion step 4 tests passed (story_tester.summarize). A cause is shown only for a
    criterion that fails now: the triage file keeps the verdicts of earlier rounds too."""
    crit = kept(criteria)
    tests_by, results_by = {t["id"]: t for t in tests}, {r["id"]: r for r in results}
    triage_by = {t["id"]: t for t in triage}
    by_story: dict[str, list[dict[str, Any]]] = {}
    for c in crit:
        by_story.setdefault(c["story"], []).append(c)

    def passed(c: dict[str, Any]) -> bool:
        return bool((results_by.get(c["id"]) or {}).get("passed"))

    done = [sid for sid, _ in stories if by_story.get(sid) and all(passed(c) for c in by_story[sid])]
    failing = [c for c in crit if c["id"] in results_by and not passed(c)]
    causes = {c["id"]: (triage_by.get(c["id"]) or {}).get("cause") for c in failing}
    lines = [f"# 4단계 결과 — {title}", "",
             f"- 4단계 실행: {', '.join(runs) or '없음'}",
             (f"- 사용자 요구 {len(stories)}개 가운데 {len(done)}개를 완료했습니다 (해당 사용자 요구의 확인 기준이 모두 통과했습니다). "
              f"확인 기준 {len(crit)}개 가운데 {sum(1 for c in crit if passed(c))}개가 통과했습니다."), "",
             ("확인 기준은 사용자 요구만 보고 세션 전에 작성해 확정했습니다. 각 시험에서는 앱의 사본에 처음 상태를 구성합니다. 사용자의 AI 비서"
              "가 앱에서 요청을 처리하면 기대 결과를 확인합니다."), "",
             "| 사용자 요구 | 완료 여부 | 통과한 확인 기준 |", "|---|---|---|"]
    for sid, _ in stories:
        mine = by_story.get(sid, [])
        ok = sum(1 for c in mine if passed(c))
        lines.append(f"| {sid} | {'해냄' if sid in done else '못함'} | {ok}/{len(mine)} |")
    lines.append("")
    if failing:
        lines += ["## 실패한 확인 기준의 원인", "", "| 확인 기준 | 원인 | 다시 진행할 단계 |", "|---|---|---|"]
        for c in failing:
            cause = causes.get(c["id"])
            name, _, back = CAUSES.get(cause, ("아직 찾지 않음" if cause is None else str(cause), "", ""))
            lines.append(f"| {c['id']} | {name} | {back} |")
        lines.append("")
    lines += ["## 사용자 요구별 결과", ""]
    for sid, text in stories:
        lines += [f"### {sid} · {'해냄' if sid in done else '못함'}", "", f"> {text}", ""]
        for c in by_story.get(sid, []):
            verdict = triage_by.get(c["id"]) if c in failing else None
            lines += criterion_lines(c, tests_by.get(c["id"]), results_by.get(c["id"]), verdict)
        if not by_story.get(sid):
            lines += ["이 사용자 요구에는 시험할 확인 기준이 없습니다.", ""]
    summary = {"stories": len(stories), "stories_passed": len(done), "criteria": len(crit),
               "criteria_passed": sum(1 for c in crit if passed(c)),
               "criteria_run": sum(1 for c in crit if c["id"] in results_by), "failed": causes}
    return "\n".join(lines).rstrip("\n") + "\n", summary


# ── a request the participant tried on the app ─────────────────────────────────────────────────────────────────────
def ask_report(n: int, result: dict[str, Any]) -> str:
    lines = [f"# 요청 {n} — {result.get('title', '')}", "",
             f"- 요청 ({result.get('user')}): {result.get('request')}",
             f"- AI 비서의 답: {result.get('answer')}",
             (f"- AI 비서: {result.get('turns')}번 주고받은 뒤 종료 ({result.get('ended')}), "
              f"{result.get('seconds')}초, 모델 호출 비용 {result.get('cost_usd')} USD"),
             f"- 앱: 3단계에서 배포한 서버 ({result.get('step3_run')})", "",
             "## AI 비서가 전송한 SQL 문 (전송 순서)", ""]
    lines += statement_lines(result.get("statements"), "")
    writes = [s for s in result.get("committed") or [] if is_write(s)]
    lines += ["", "## 앱에 저장된 쓰기 (COMMIT된 쓰기 SQL 문)", ""]
    lines += [f"- {_code(s)}" for s in writes] or ["- 없습니다: 읽기만 했거나 쓰기가 COMMIT되지 않았습니다"]
    return "\n".join(lines).rstrip("\n") + "\n"


def is_write(statement: str) -> bool:
    """Whether a statement changes rows (as test_agent.wrote reads one): INSERT, UPDATE, DELETE, MERGE, or a WITH
    that holds one of them."""
    head = (statement.strip().split() or [""])[0].upper()
    return head in ("INSERT", "UPDATE", "DELETE", "MERGE") or (
        head == "WITH" and re.search(r"\b(INSERT|UPDATE|DELETE|MERGE)\b", statement, re.IGNORECASE) is not None)
