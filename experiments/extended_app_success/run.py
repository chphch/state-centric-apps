"""user story 로 확장한 ExoApp 에서 agent 의 성공률 (README.md): every stage, in README.md's order, for one app.

README.md says what must hold; this file says how it runs, stage by stage, with the commands, the host, what each
reads and writes and whether it calls a model (../shared/stages.py). The stages, by README.md's steps:
  - the facts table and the requests (§초기 상태와 요청; scripts/facts.py, scripts/requests.py: notes/track_a.md);
  - step 1, the first version (§앱을 만드는 순서 (how) 1단계; scripts/first.py: notes/track_b1.md);
  - steps 2–3, the guide, the extension and the story checks (scripts/guide.py, extend.py, check_stories.py:
    notes/track_b2.md);
  - the preparation of step 4 on the version the agent runs on (§초기 상태와 요청, 버전에 넣기 / 정답 SQL 과 확인
    SELECT / X story 의 기대 호출; §agent 실행, the prompt): its manifest, the initial state, the answer SQL and check
    SELECTs, the expected calls, the prompt, the request set the runs take (scripts/materials.py, insert.py, calls.py,
    prompts.py: notes/track_d.md), with the version fixed where the initial state shows it does not do what its
    state schema says (버전에 넣기, @user 2026-11-16; scripts/version_fix.py: notes/track_e.md), then the
    pre-registration (freeze.py);
  - steps 4–5, the runs on b200, grading and aggregation (§agent 실행, §채점, §결과; scripts/launch.py, grade.py,
    aggregate.py: notes/track_c.md).
Each experiment-wide stage names APP; another app runs the same commands with its name (README.md §앱: Tasks.org
first, then the other eight). The version the agent runs on is VERSION.

    python3 run.py                  # the stages in order, with their host and whether they call a model
    python3 run.py show STAGE       # its commands, what it reads and writes, and its notes
    python3 run.py run STAGE        # run it here when this machine is its host; otherwise print what to run where
    python3 run.py repro-check      # recompute each runs/<app>-<date>/summary.json from its grades.jsonl

Paths are relative to this folder. Standard library only.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(EXP / "shared"))
from stages import Stage, main  # noqa: E402

APP = "tasksorg"
A = f"apps/{APP}"
VERSION = f"{A}/extended"  # the version the agent runs on (README.md §agent 실행)
TAG = f"{APP}-1"  # the run tag of the measured runs (launch.py; a new tag for a new run)
PY = "python3 -I"

STAGES = [
    # ── the facts table and the requests (track A) ────────────────────────────────────────────────────────────────
    Stage("facts", "macmini", (f"{PY} scripts/facts.py {APP}",),
          reads=(f"{A}/stories.jsonl", "../story_support/inputs/apps.json"),
          writes=(f"{A}/facts/table.json", f"{A}/facts/table.txt", f"{A}/facts/excluded.jsonl"), llm=True,
          notes="사실의 표 쓰기, 사실의 표 검사 (claude-opus-5-5 · high)."),
    Stage("requests-draft", "macmini", (f"{PY} scripts/requests.py {APP} draft",),
          reads=(f"{A}/stories.jsonl", f"{A}/facts/table.json"), writes=(f"{A}/requests/s6/requests.jsonl",),
          llm=True, notes="요청 초안 쓰기 (medium), 요청과 story 대조 (high)."),
    Stage("requests-expected", "macmini", (f"{PY} scripts/requests.py {APP} expected",),
          reads=(f"{A}/requests/s6/requests.jsonl",), writes=(f"{A}/requests/s6/request_set.jsonl",), llm=True,
          notes="기대 결과 따로 쓰기·정하기·검토 (medium); hand decisions in requests/s6/check/fixed.jsonl."),
    Stage("requests-answer-forms", "macmini",
          (f"DATAACT_CATEGORY=todo python3 ../shared/requests/scripts/answer_forms.py scan --data {A}/requests/s6",
           f"DATAACT_CATEGORY=todo python3 ../shared/requests/scripts/answer_forms.py confirm --data {A}/requests/s6",
           f"DATAACT_CATEGORY=todo python3 ../shared/requests/scripts/answer_forms.py apply --data {A}/requests/s6"),
          reads=(f"{A}/requests/s6/request_set.jsonl", f"{A}/requests/s6/check/answer_forms.jsonl"),
          writes=(f"{A}/requests/s6/check/either_or_read.jsonl", f"{A}/requests/s6/request_set.jsonl"), llm=True,
          notes="둘 중 하나 질문 읽기 (high), after every requests-expected (notes/track_a.md, "
                "../shared/requests/README.md step 7); apply needs the hand decisions in "
                "requests/s6/check/answer_forms.jsonl."),
    Stage("requests-outside", "macmini", (f"{PY} scripts/requests.py {APP} outside",),
          reads=(f"{A}/requests/tries.jsonl",), writes=(f"{A}/requests/outside_review.jsonl",), llm=True,
          notes="앱 밖의 일 검토 (high); hand decisions in requests/outside_fixed.jsonl."),
    Stage("requests-assemble", "macmini", (f"{PY} scripts/requests.py {APP} assemble",),
          writes=(f"{A}/requests/request_set.jsonl", f"{A}/requests/judge/request_set.jsonl")),
    Stage("requests-gradable", "macmini",
          (f"DATAACT_CATEGORY=todo python3 ../shared/requests/scripts/gradable.py judge --data {A}/requests/judge",
           f"DATAACT_CATEGORY=todo python3 ../shared/requests/scripts/gradable.py apply --data {A}/requests/judge "
           f"--exclude {A}/requests/judge/excluded.jsonl"),
          writes=(f"{A}/requests/judge/check/gradable.jsonl", f"{A}/requests/judge/excluded.jsonl"), llm=True,
          notes="채점 가능 판정 (high); split verdicts decided in requests/judge/check/gradable_decisions.jsonl."),
    Stage("requests-readings", "macmini",
          (f"DATAACT_CATEGORY=todo python3 ../shared/requests/scripts/readings.py --data {A}/requests/judge",),
          writes=(f"{A}/requests/judge/check/readings.jsonl",), llm=True,
          notes="두 가지 읽기 (high); then requests-regrade and assemble again (notes/track_a.md)."),
    Stage("requests-regrade", "macmini", (f"{PY} scripts/requests.py {APP} regrade",),
          writes=(f"{A}/requests/feedback.jsonl",),
          notes="then draft → expected → answer-forms → outside → assemble → gradable → readings → assemble once more."),
    # ── step 1: the first version (track B1) ─────────────────────────────────────────────────────────────────────
    Stage("first", "macmini", (f"{PY} scripts/first.py run {APP}",),
          reads=("inputs/ports/ (the port as commit b38424f6 holds it)", "~/Projects/tasks-org"),
          writes=(f"{A}/first/",), llm=True,
          notes="extract, layout, smoke, answer, generate ×3 (test on casablanca), review ×2, final: "
                "notes/track_b1.md. Each step alone: first.py <step> tasksorg [--round R]."),
    # ── steps 2–3: the guide, the extension and the story checks (track B2) ──────────────────────────────────────
    Stage("guide", "macmini", (f"{PY} scripts/guide.py schema", f"{PY} scripts/guide.py check {APP}"),
          writes=("guides/state_schema.md", f"guides/check.{APP}.json"), llm=True,
          notes="안내문 쓰기·검사 (high); the decision on the check's item 5 is in notes/track_b2.md."),
    Stage("extend", "macmini", (f"{PY} scripts/check_stories.py run {APP}",),
          reads=(f"{A}/first/", f"{A}/stories.jsonl", "guides/state_schema.md"), writes=(f"{VERSION}/",), llm=True,
          notes="개발자 agent, ExoApp 컴파일러, 예시 쓰기 판정, story 확인 (high); develop → (generate → fixes → "
                "story check → developer fixes) ×2 → final generate → last story check."),
    # ── step 4's preparation on the version the agent runs on (track D) ──────────────────────────────────────────
    Stage("version-frame", "macmini", (f"{PY} scripts/materials.py frame {VERSION}",),
          reads=(f"{VERSION}/state_schema/",), writes=(f"{VERSION}/version.json", f"{VERSION}/frame.json"), llm=True,
          notes="The items the grader counts (claude-opus-5-5 · high), and the version's manifest."),
    Stage("initial-state", "macmini", (f"{PY} scripts/insert.py {VERSION}",),
          reads=(f"{A}/facts/table.json", f"{VERSION}/version.json"),
          writes=(f"{VERSION}/insert/", f"{VERSION}/userdb/U1.db"), llm=True,
          notes="초기 상태 넣는 코드 쓰기, 넣은 결과 대조 (medium); at most two fixes."),
    Stage("version-fix", "macmini", (f"{PY} scripts/version_fix.py {VERSION}",),
          reads=(f"{VERSION}/insert/", f"{A}/facts/table.json", f"{VERSION}/state_schema/"),
          writes=(f"{VERSION}/version_fix/", f"{VERSION}/state_schema/", f"{VERSION}/insert/",
                  f"{VERSION}/userdb/U1.db"), llm=True,
          notes="README 버전에 넣기 (@user 2026-11-16): the rows the insertion check still finds not ok, each given "
                "a cause by 원인 가르기 and its check (claude-opus-5-5 · high); a wrong compiled SQL goes to the "
                "compiler (예시 쓰기, 예시 쓰기 판정, SQL 쓰기, test on casablanca), a missing or wrong sentence to "
                "the developer agent; then rebuild, insert.py again; at most two rounds. What remains: "
                "version_fix/summary.json (notes/track_e.md)."),
    Stage("answer-sql", "macmini", (f"uv run scripts/materials.py checks {VERSION} --workers 6",),
          reads=(f"{A}/requests/request_set.jsonl", f"{VERSION}/userdb/U1.db"),
          writes=(f"{VERSION}/materials/",), llm=True,
          notes="정답 SQL 쓰기 (xhigh), a second blind call before 'no place'; end states written and labelled "
                "(high). Rows in materials/review.jsonl need a decision in materials/review_decisions.jsonl."),
    Stage("expected-calls", "macmini", (f"{PY} scripts/calls.py write {VERSION}",),
          reads=(f"{A}/requests/request_set.jsonl", f"{VERSION}/userdb/U1.db", f"{VERSION}/library/"),
          writes=(f"{VERSION}/calls/expected.jsonl",), llm=True,
          notes="함수 호출 옮기기 (xhigh), 함수 호출 옮기기 검사 (high). Rows in calls/review.jsonl need a "
                "decision in calls/review_decisions.jsonl."),
    Stage("prompt", "macmini",
          (f"{PY} scripts/insert.py {VERSION} --facts {A}/demo/table.json --pid demo --out {VERSION}/prompts/demo",
           f"{PY} scripts/prompts.py write {VERSION}", f"{PY} scripts/prompts.py check {VERSION}"),
          reads=(f"{A}/demo/table.json", "../conversion/tasksorg/make_prompts.py"),
          writes=(f"{VERSION}/prompts/exoapp.txt", f"{VERSION}/prompts/demo_steps.json"), llm=True,
          notes="The demo person through 초기 상태 넣는 코드 쓰기 (medium), then 프롬프트 예시 쓰기 (medium)."),
    Stage("request-set", "macmini", (f"{PY} scripts/materials.py assemble {VERSION}",),
          reads=(f"{VERSION}/materials/", f"{VERSION}/calls/"), writes=(f"{VERSION}/request_set.jsonl",),
          notes="Refuses while a review row has no decision or a request has no materials."),
    Stage("version-check", "macmini", (f"{PY} scripts/libapp.py check {VERSION}",),
          notes="The agent's library functions load from the frozen sources."),
    Stage("tests", "casablanca", ("uv run scripts/test_libapp.py", f"{PY} test_aggregate.py"),
          notes="Model-free; before the pre-registration."),
    Stage("freeze", "macmini", (f"python3 freeze.py write {APP}", f"python3 freeze.py check {APP}"),
          writes=(f"{A}/prereg.sha256", f"{A}/prereg.frozen.sha256"),
          notes="Commit everything listed first (prereg.py refuses uncommitted or untracked files), then commit "
                "the list."),
    # ── steps 4–5: runs, grading, aggregation (track C) ──────────────────────────────────────────────────────────
    Stage("spec", "macmini",
          (f"{PY} scripts/launch.py spec {APP} --version {VERSION} --requests {VERSION}/request_set.jsonl "
           f"--prereg {A}/prereg.sha256",),
          writes=(f"{A}/run.json",), notes="Commit run.json before staging."),
    Stage("smoke", "macmini", (f"{PY} scripts/launch.py smoke {APP} --tag {TAG}-smoke --fake <folder with "
                               "exoapp.json> --only <cid> --seeds 100",),
          notes="Runs on casablanca without a model (launch.py stages there over ssh)."),
    Stage("agent-runs", "macmini", (f"{PY} scripts/launch.py run {APP} --tag {TAG}",),
          writes=(f"~/work/extended-app-success/runs/{TAG}/",),
          notes="Queues one b200 job (Gemma-4 31B, thinking, temperature 0; seeds of analysis.json); the "
                "workload checks the staged files against the pre-registration."),
    Stage("grade", "macmini", (f"{PY} scripts/launch.py grade {APP} --tag {TAG}",),
          writes=(f"runs/{APP}-<date>/grades.jsonl", f"runs/{APP}-<date>/grades_judge_calls.jsonl"), llm=True,
          notes="답 읽기 (high) for answers code cannot read."),
    Stage("aggregate", "macmini", (f"{PY} scripts/launch.py aggregate {APP} --tag {TAG}",),
          writes=(f"runs/{APP}-<date>/summary.json",), notes="results.md's table row comes from summary.json."),
]

PATHS = ("runs", "plan")  # summary.json fields that name where it was made, not what it says


def repro() -> bool:
    """Each runs/<app>-<date>/summary.json recomputed from its grades.jsonl and COMMIT by aggregate.py in a scratch
    folder, and compared field by field (all but PATHS)."""
    found = sorted(p for p in (HERE / "runs").glob("*/summary.json")) if (HERE / "runs").exists() else []
    if not found:
        print("SKIP: no runs/<app>-<date>/summary.json yet")
        return True
    ok = True
    for summary in found:
        folder = summary.parent
        spec_rel = json.loads((folder / "runs.json").read_text())["spec"]
        requests = EXP / json.loads((EXP / spec_rel).read_text())["requests"]
        app = folder.name.rsplit("-", 1)[0]
        with tempfile.TemporaryDirectory(prefix="se_repro_") as tmp:
            for name in ("grades.jsonl", "COMMIT"):
                if (folder / name).exists():
                    shutil.copy(folder / name, Path(tmp) / name)
            subprocess.run([sys.executable, "-I", str(HERE / "aggregate.py"), "--runs", tmp, "--requests",
                            str(requests), "--app", app], check=True, capture_output=True, text=True)
            again = json.loads((Path(tmp) / "summary.json").read_text())
        kept = json.loads(summary.read_text())
        differ = sorted(k for k in set(kept) | set(again) if k not in PATHS and kept.get(k) != again.get(k))
        print(f"{'ok' if not differ else 'DIFFERS'}: {folder.relative_to(HERE)}" + (f" ({differ})" if differ else ""))
        ok = ok and not differ
    return ok


if __name__ == "__main__":
    main(STAGES, HERE, repro)
