"""절반 지점 릴리스에서의 user story 성공률 (README.md): the stages, in README.md's order, of the part built so far —
the stories and the request materials (§사실의 표·요청·기대 결과), which never look at an app, then the initial states
and the check SELECTs (§초기 상태, §채점), which do.

README.md says what must hold; this file says how it runs (../shared/stages.py). The steps are those of
../extended_app_success/run.py's track A, for each of the three apps: the facts table (scripts/facts.py, which runs
the reference's facts.py), the requests (scripts/requests.py, the reference's with the app's words) and the shared
checks (scripts/step.py); then, per condition, the initial state (scripts/initial_state.py) and the check SELECTs
(scripts/checks.py). Each stage names the app; the app-building stages and the agent runs come later.

    python3 run.py                  # the stages in order, with their host and whether they call a model
    python3 run.py show STAGE       # its commands, what it reads and writes, and its notes
    python3 run.py run STAGE        # run it here when this machine is its host; otherwise print what to run where

The casablanca stages run from a copy of one commit that scripts/casa.py sends there (casa.py deploy, then
casa.py run NAME -- python3 run.py run STAGE); their outputs stay in $STORY_SUCCESS_OUT/<app>/ across deploys
(scripts/env.py). STORY_SUCCESS_SET=pilot keeps the request stages to the pilot's stories (apps/<app>/pilot.json).
Hand decisions go in the files the notes name, in the output folder. Paths are relative to this folder. Standard
library only.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "shared"))
from stages import Stage, main  # noqa: E402

APPS = ("immich", "listenbrainz", "wger", "joplin", "zotero")
PY = "python3 -I"
O = "$STORY_SUCCESS_OUT"


def app_stages(app: str) -> list[Stage]:
    a, o = f"apps/{app}", f"{O}/{app}"
    step = f"{PY} scripts/step.py {app}"
    return [
        Stage(f"facts-{app}", "casablanca", (f"{PY} scripts/facts.py {app}",),
              reads=(f"{a}/stories.jsonl", f"{a}/stories.json"),
              writes=(f"{o}/facts/table.json", f"{o}/facts/table.txt", f"{o}/facts/excluded.jsonl"), llm=True,
              notes="사실의 표 쓰기, 사실의 표 검사 (claude-opus-5-5 · high), as ../extended_app_success/ does."),
        Stage(f"requests-draft-{app}", "casablanca", (f"{PY} scripts/requests.py {app} draft",),
              reads=(f"{a}/stories.jsonl", f"{o}/facts/table.json"), writes=(f"{o}/requests/s6/requests.jsonl",),
              llm=True, notes="요청 초안 쓰기 (medium), 요청과 story 대조 (high)."),
        Stage(f"requests-expected-{app}", "casablanca", (f"{PY} scripts/requests.py {app} expected",),
              reads=(f"{o}/requests/s6/requests.jsonl",), writes=(f"{o}/requests/s6/request_set.jsonl",),
              llm=True, notes="기대 결과 따로 쓰기·정하기·검토 (medium); hand decisions in requests/s6/check/fixed.jsonl."),
        Stage(f"requests-answer-forms-{app}", "casablanca",
              (f"{step} answer_forms scan --data OUT/requests/s6",
               f"{step} answer_forms confirm --data OUT/requests/s6",
               f"{step} answer_forms apply --data OUT/requests/s6"),
              reads=(f"{o}/requests/s6/request_set.jsonl", f"{o}/requests/s6/check/answer_forms.jsonl"),
              writes=(f"{o}/requests/s6/check/either_or_read.jsonl", f"{o}/requests/s6/request_set.jsonl"),
              llm=True, notes="둘 중 하나 질문 읽기 (high); apply needs the hand decisions in "
                              "requests/s6/check/answer_forms.jsonl."),
        Stage(f"requests-outside-{app}", "casablanca", (f"{PY} scripts/requests.py {app} outside",),
              reads=(f"{o}/requests/tries.jsonl",), writes=(f"{o}/requests/outside_review.jsonl",), llm=True,
              notes="앱 밖의 일 검토 (high); hand decisions in requests/outside_fixed.jsonl."),
        Stage(f"requests-assemble-{app}", "casablanca", (f"{PY} scripts/requests.py {app} assemble",),
              writes=(f"{o}/requests/request_set.jsonl", f"{o}/requests/judge/request_set.jsonl")),
        Stage(f"requests-gradable-{app}", "casablanca",
              (f"{step} gradable judge --data OUT/requests/judge",
               f"{step} gradable apply --data OUT/requests/judge --exclude OUT/requests/judge/excluded.jsonl"),
              writes=(f"{o}/requests/judge/check/gradable.jsonl", f"{o}/requests/judge/excluded.jsonl"), llm=True,
              notes="채점 가능 판정 (high); split verdicts decided in requests/judge/check/gradable_decisions.jsonl."),
        Stage(f"requests-readings-{app}", "casablanca", (f"{step} readings --data OUT/requests/judge",),
              writes=(f"{o}/requests/judge/check/readings.jsonl",), llm=True,
              notes="두 가지 읽기 (high); decisions in requests/readings_fixed.jsonl; then regrade and assemble again."),
        Stage(f"requests-regrade-{app}", "casablanca", (f"{PY} scripts/requests.py {app} regrade",),
              writes=(f"{o}/requests/feedback.jsonl",),
              notes="then draft → expected → answer-forms → outside → assemble → gradable → readings → assemble."),
        Stage(f"requests-standin-{app}", "casablanca",
              tuple(f"{PY} scripts/outside.py {app} {x}" for x in ("classify", "check", "redo", "check", "shown",
                                                                    "shown-check", "write")),
              reads=(f"{o}/requests/request_set.jsonl",),
              writes=(f"{o}/standin/values.json", f"{o}/c1/outside_expected.jsonl", f"{o}/c2/outside_expected.jsonl",
                      f"{o}/c3/outside_expected.jsonl"), llm=True,
              notes="바깥 일 가르기, 검사, 보일 값 (claude-opus-5-5 · high); run after the last assemble; a request "
                    "the check disputes after the redo needs a hand decision in standin/decisions.jsonl; "
                    "standin/left_out.jsonl and findings.jsonl wait for a hand review (scripts/left_out.py add)."),
    ]


def start_stages(app: str) -> list[Stage]:
    """The initial states (README.md §초기 상태) and the check SELECTs (§채점) of an app's three conditions. Each needs
    its condition's frozen app (scripts/pgapp.py CONDITIONS) and that app's environment up; condition 1 also needs the
    API pool's stack up (harness/api_runner.py stack-up), whose stack-down takes its template away again."""
    o = f"{O}/{app}"
    init = f"{PY} scripts/initial_state.py"
    out: list[Stage] = []
    for cond in ("c2", "c3"):
        out.append(Stage(
            f"initial-{app}-{cond}", "casablanca",
            tuple(f"{init} {step} --app {app} --cond {cond}" for step in ("prepare", "insert", "freeze")),
            reads=(f"{o}/facts/table.json",),
            writes=(f"{o}/{cond}/insert/", f"{o}/{cond}/start/", f"{o}/{cond}/frozen/manifest.json"), llm=True,
            notes="초기 상태 넣는 코드 쓰기, 넣은 결과 대조 (claude-opus-5-5 · medium); a mismatch from the frozen app "
                  "not doing what its sentence says goes to that app's builder."))
    out.append(Stage(f"initial-{app}-c1", "casablanca", (f"{init} pool-template --app {app}",),
                     reads=(f"{o}/c2/start/start.json",), writes=(f"{o}/c1/start/", f"{o}/c1/frozen/manifest.json"),
                     notes="condition 2's start rows into the API pool's own PostgreSQL; run again after every "
                           "stack-up of the pool."))
    for tables, cond in (("c12", "c2"), ("c3", "c3")):
        out.append(Stage(
            f"checks-{app}-{tables}", "casablanca",
            (f"{PY} scripts/checks.py write --app {app} --tables {tables}",
             f"{PY} scripts/checks.py confirm --app {app} --tables {tables}",
             f"{PY} scripts/checks.py assemble --app {app} --tables {tables}"),
            reads=(f"{o}/requests/request_set.jsonl", f"{o}/{cond}/start/start.json"),
            writes=(f"{o}/checks.{tables}/", f"{o}/{cond}/checks.jsonl"),
            llm=True, notes="정답 SQL 쓰기 (xhigh) and the end states' two calls (high); review.jsonl's rows wait "
                            "for a decision."))
    return out


STAGES = [Stage("stories", "macmini", tuple(f"{PY} scripts/stories.py {app}" for app in APPS),
                reads=("../story_support/apps/<app>/api_set/{stories.jsonl,features.jsonl,trajectory.json} at HEAD",
                       "../story_support/inputs/apps.json at HEAD"),
                writes=tuple(f"apps/{app}/{f}" for app in APPS for f in ("stories.jsonl", "stories.json",
                                                                          "pilot.json")),
                notes="The trajectory's stories and the pilot's draw (no model).")]
for _app in APPS:
    STAGES += app_stages(_app)
for _app in APPS:
    STAGES += start_stages(_app)


def grading_stages() -> list[Stage]:
    """Registration, grading, aggregation and the figure's data (the part after the agent runs; README.md §채점, §결과).
    The grading stages run on casablanca, where the runs' end states and the start databases are; the cause and the
    answer-reading calls need the claude CLI there (EXOAPP_CLAUDE, as casa.py sets it)."""
    o = O
    out = [Stage("sets", "macmini", (f"{PY} scripts/story_sets.py write --commit HEAD",),
                 reads=("../story_support/apps/<app>/api_set/{trajectory,matrix,api_support,start_support,release_support}.json "
                        "at --commit", "inputs/median_order.json"),
                 writes=("inputs/supported_sets.json",),
                 notes="The stories each condition's LLM-judged bound counts as supported. Run again with SP.103's "
                       "story_support commit once release_support.json is committed (--commit SHA)."),
           Stage("answer-judge-files", "macmini", (f"{PY} scripts/story_grade.py judge-files",),
                 writes=("prompts/answer_judge.<app>.json",), notes="The frozen answer judge with each app's assistant name."),
           Stage("prereg", "casablanca", (f"{PY} scripts/story_prereg.py status", f"{PY} scripts/story_prereg.py write",),
                 reads=("everything README.md §측정 names, in the repo and in $STORY_SUCCESS_OUT",),
                 writes=("inputs/prereg.json",),
                 notes="Commit inputs/prereg.json before the first measured run. The driver calls "
                       "story_prereg.check_before_measured_phase() and stops on any difference or pending group.")]
    for app in APPS:
        for cond in ("c1", "c2", "c3"):
            out.append(Stage(
                f"grade-{app}-{cond}", "casablanca",
                (f"{PY} scripts/story_grade.py grade --app {app} --cond {cond} --runs {o}/{app}/runs/{cond} "
                 f"--requests {o}/{app}/requests/request_set.jsonl --checks {o}/{app}/{cond}/checks.jsonl "
                 f"--outside-expected {o}/{app}/{cond}/outside_expected.jsonl --out runs/{app}-{cond}-$DATE --judge "
                 "--admin $PG_ADMIN_FILE --start-db $START_DB --base $BASE_SCHEMAS",
                 f"{PY} scripts/causes.py run --app {app} --cond {cond} --out runs/{app}-{cond}-$DATE "
                 f"--runs {o}/{app}/runs/{cond} --requests {o}/{app}/requests/request_set.jsonl "
                 f"--checks {o}/{app}/{cond}/checks.jsonl"),
                reads=(f"{o}/{app}/runs/{cond}/<cid>/seed<n>/{{run.json,end/}}", f"{o}/{app}/{cond}/checks.jsonl"),
                writes=(f"runs/{app}-{cond}-$DATE/grades.jsonl", f"runs/{app}-{cond}-$DATE/grades_judge_calls.jsonl",
                        f"runs/{app}-{cond}-$DATE/causes.jsonl"), llm=True,
                notes="Conditions 1 and 2 share the checks file of their tables. START_DB and BASE_SCHEMAS: the "
                      "condition's start database and the app's schemas (app.json deploy.base)."))
        out.append(Stage(
            f"aggregate-{app}", "macmini",
            (f"{PY} scripts/story_aggregate.py aggregate --app {app} --date $DATE "
             f"--requests {o}/{app}/requests/request_set.jsonl --left-out {o}/{app}/requests/left_out.jsonl "
             f"--driver-folder {o}/runs/e2wger",
             f"{PY} scripts/story_aggregate.py aggregate --app {app} --date $DATE --all-stories "
             f"--requests {o}/{app}/requests/request_set.jsonl --left-out {o}/{app}/requests/left_out.jsonl"),
            reads=(f"runs/{app}-c1|c2|c3-$DATE/grades.jsonl", "analysis.json", "inputs/supported_sets.json",
                   f"{o}/runs/e2wger/story_limit.{app}.json"),
            writes=(f"runs/{app}-all-$DATE/aggregate.json", f"runs/{app}-c1|c2|c3-$DATE/summary.json",
                    f"runs/{app}-every-$DATE/aggregate.json", f"runs/{app}-c1|c2|c3-$DATE/summary.every.json"),
            notes="The first: the paper's numbers, over analysis.json's story_limit (the first 150 requests in the "
                  "driver's order, checked against the driver's story_limit files). The second: the pre-registered "
                  "analysis over every story of the plan."))
    out.append(Stage("results", "macmini", (f"{PY} scripts/story_aggregate.py results --date $DATE",
                                            f"{PY} scripts/story_aggregate.py results --date $DATE --all-stories"),
                     reads=("runs/<app>-all-$DATE/aggregate.json", "runs/<app>-every-$DATE/aggregate.json"),
                     writes=("results.md",),
                     notes="The tables of results.md are written by this code between its markers."))
    out.append(Stage("figure-data", "macmini", (f"{PY} scripts/figure_data.py write --date $DATE --redraw",),
                     reads=("runs/<app>-all-$DATE/aggregate.json",),
                     writes=("../../scripts/figures/data/story_success.json", "../../paper/figures/fig_eval_stories.tex"),
                     notes="Last stage: measured true, the aggregate files' sha256; then `uv run "
                           "scripts/figures/fig_eval_stories.py` (--redraw does both)."))
    return out


STAGES += grading_stages()

if __name__ == "__main__":
    main(STAGES, HERE)
