# 둘째 실험 결과

설계는 [README.md](README.md) 가 갖는다. 이 문서는 잰 수만 적는다.

## 미리보기: wger 2.0 의 다듬기용 버그 6개 (2026-11-28)

- 앱: 옮긴 wger 2.0 (`wger_2_0_trial`, 첫째 실험 조건 2 의 앱과 초기 상태).
- 버그: 여섯 유형에 하나씩. 과정을 다듬는 데 쓴 버그다 (`refinement/wger_2_0.json`).
- 요청을 푸는 agent: 대본(`trial/wger_2_0.json`). b200 의 Gemma 가 아니다.
- coding agent: Claude Code, `claude-opus-5-5`, effort high. 버그마다 조건마다 한 세션.
- 개발자 역할 LLM: 켬. 실행한 코드는 dataact eff43a5a 이고, 남은 row 두 세션은 377b7746 으로 다시 채점했다(개발자의 데이터 고침을 앱 주인 권한으로 돌림).
- 산출물: casablanca `/data/users/hyunwoojung/efficient-agent/2-traces/dataact/bug_locating/wger_2_0_trial/preview-1128/`.

| 버그 | 조건 | 찾음 | 고침 | 세션 초 | 과정 초 / USD | agent USD |
|---|---|---|---|---|---|---|
| doc-01 (문서) | trace | 아니오 (agent 의 planning 이라 답함) | 아니오 | 73.5 | – | 0.414 |
| doc-01 | process | 예 | 예 | 113.3 | 122.0 / 0.860 | 0.310 |
| schema-01 (표 구조) | trace | 예 | 예 | 104.3 | – | 0.224 |
| schema-01 | process | 예 | 예 | 125.5 | 39.5 / 0.860 | 0.307 |
| lib-01 (code library) | trace | 예 | 예 | 68.0 | – | 0.090 |
| lib-01 | process | 예 | 예 | 45.7 | 83.9 / 0.878 | 0.189 |
| stale-01 (남은 row) | trace | 예 | 예 | 70.3 | – | 0.167 |
| stale-01 | process | 예 | 예 | 80.3 | 42.0 / 0.865 | 0.251 |
| plan-01 (agent 의 planning) | trace | 예 | 예 | 56.7 | – | 0.352 |
| plan-01 | process | 예 | 예 | 48.6 | 33.9 / 0.268 | 0.214 |
| conc-01 (동시 실행) | trace | 예 | 예 | 31.9 | – | 0.099 |
| conc-01 | process | 예 | 예 | 59.5 | 25.3 / 0.137 | 0.188 |

| 조건 | 찾음 | 고침 | 세션 초 합 | 과정 초 합 | agent USD 합 | 과정 USD 합 |
|---|---|---|---|---|---|---|
| trace | 5/6 | 5/6 | 404.7 | – | 1.347 | – |
| process | 6/6 | 6/6 | 472.9 | 346.6 | 1.458 | 3.867 |

- 진단서는 6/6 맞았고, 1단계의 확인은 5/6 맞았다(stale-01 에서 틀림).
- 문서 버그의 고침은 대본이 고친 문서로 신고된 요청을 다시 풀어 판정했다. 대본은 넣은 틀린 문장이 문서에 남아 있지 않으면 맞는 statement 를 돌려주므로, 그 문장을 지웠는지를 본 것이다.
- 남은 row 두 세션은 처음 채점에서 둘 다 "못 고침"이었다. 채점이 데이터 고침을 사용자 권한으로 돌려 접근 범위에 거절됐고, 그 거절을 넘겨 버렸기 때문이다. 고친 채점(377b7746)으로 둘 다 고침이다.

### 더한 유형 둘: 상태 규칙의 문장, 옮긴 SQL (2026-11-28)

- 같은 앱과 같은 설정이다. 버그는 상태 규칙의 문장 하나와 옮긴 SQL 하나이고, 과정을 다듬는 데 쓰지 않은 채 돌렸다. 이 둘의 자리도 `refinement/wger_2_0.json` 에 넣어 측정 묶음에서 뺀다.
  - sentence-01: `manager_schedulestep.S1` 의 문장 "duration is between 1 and 25." 를 "… for steps whose status is active." 로 바꿈(대상 범위가 틀림). 신고: 0주로 바꾸는 쓰기가 받아들여짐.
  - sql-01: `core_userprofile.S2` 의 옮긴 SQL 에서 `workout_duration` 을 `workout_reminder` 로 바꿈(다른 column 을 봄, 규칙의 예시는 모두 통과). 신고: 31주로 바꾸는 쓰기가 받아들여짐.
- 실행한 코드: dataact 7083cc2b 까지. 산출물: casablanca `…/wger_2_0_trial/preview-1128b/`.

| 버그 | 조건 | 찾음 | 고침 | 세션 초 | 과정 초 / USD | agent USD |
|---|---|---|---|---|---|---|
| sentence-01 (규칙 문장) | trace | 예 | 예 | 102.3 | – | 0.220 |
| sentence-01 | process | 예 | 예 | 100.4 | 50.4 / 0.911 | 0.277 |
| sql-01 (옮긴 SQL) | trace | 예 | 예 | 53.7 | – | 0.100 |
| sql-01 | process | 예 | 예 | 46.6 | 50.8 / 0.914 | 0.175 |

- sql-01 의 진단서는 틀렸다: 첫 원인으로 접근 범위 `core_userprofile.A2` 를, 둘째로 `core_userprofile.S2` 를 적었고, coding agent 는 S2 를 답했다. sentence-01 의 진단서는 맞았다.
- state 와 코드의 연결은 넣지 못했다: wger 2.0 에는 state 를 따르는 코드가 없고, Immich 1.105.1 에서는 버그 넣기가 네 번 모두 앱의 동작을 바꾸지 않는 문장을 만들었다 (README §정할 것).

### 여덟 버그 합계

| 조건 | 찾음 | 고침 | 버그당 세션 분 | 버그당 과정 분 | 버그당 agent USD | 버그당 과정 USD |
|---|---|---|---|---|---|---|
| trace | 7/8 | 7/8 | 1.2 | – | 0.21 | – |
| process | 8/8 | 8/8 | 1.3 | 0.9 | 0.24 | 0.71 |

- 진단서가 맞은 것은 7/8 이다.

## 미리보기: 오류 없이 결과만 틀리는 버그 (2026-11-29)

- 같은 앱과 같은 설정이다. 실행한 코드는 dataact 9f9e55c7 이다 (debugging process 의 2단계를 고친 8c258a11 위). 산출물: casablanca `…/wger_2_0_trial/preview-1129/`.
- 앞의 여덟 가운데 trace 에 오류가 남은 둘(schema-01 은 `42703 column "weight" does not exist`, conc-01 은 취소된 transaction)을 오류 없이 틀리는 버그로 바꿔 보려 했다.
  - conc-02 (동시 실행, 덮어쓰기): 신고된 요청은 "Shorten the step of my Summer Hypertrophy Block schedule to 1 week." (`UPDATE wger.manager_schedulestep SET duration = 1 WHERE id = 1`). 그 transaction 이 COMMIT 한 바로 뒤에 같은 사용자의 다른 session 이 `duration = '9'` 로 되돌려 쓰고 COMMIT 했다. 사용자는 9 를 읽었다(차이의 모양: wrong value). trace 의 7줄 가운데 `"ok": false` 인 줄과 "refused" 를 담은 줄은 0 이다(요청 3줄, 다른 session 3줄).
  - state schema 는 넣지 못했다: `core_usercache.last_activity` 와 `manager_schedulestep.order` 에서 누가 채우는지를 app 에서 user 로 바꾼 시도가 네 번씩 모두 어느 요청 후보에도 보이지 않았다(`skipped.jsonl`). 이유는 README §버그 묶음을 만드는 순서 의 3단계.

| 버그 | 조건 | 찾음 | 고침 | 세션 초 | 과정 초 / USD | agent USD |
|---|---|---|---|---|---|---|
| conc-02 (동시 실행, 덮어쓰기) | trace | 예 | 예 | 39.9 | – | 0.106 |
| conc-02 | process | 예 | 예 | 79.2 | 16.0 / 0.694 | 0.203 |

- conc-02 의 trace 조건은 trace 에서 요청 뒤에 같은 row 를 9 로 쓴 다른 session(`rival-req-…`)을 보고 답했다. 그 session 이름이 답을 알려 줄 수 있다.
- conc-02 의 진단서는 틀렸다: `found: false`, "every check passed: the trace shows no difference from the expected result". 과정은 신고된 요청의 transaction 만 보고, 그 transaction 은 1 을 맞게 썼다. 그래서 1단계의 확인도 틀린 것으로 판정됐다. coding agent 는 그래도 다른 transaction 이 되돌려 썼다고 답했다.

### 앞의 여덟 버그의 과정 조건을 새 코드로 다시 (2026-11-29)

- 9f9e55c7 에서 과정 조건만 한 번씩 다시 돌렸다(세션 `<버그>.process.1`). 옛 줄은 위 두 표의 것이다(eff43a5a, sentence-01·sql-01 은 1dd1a3b7).

| 버그 | 찾음 옛→새 | 고침 옛→새 | 진단서 맞음 옛→새 | 세션 초 | 과정 초 / USD | agent USD |
|---|---|---|---|---|---|---|
| doc-01 | 예→아니오 (agent 의 planning 이라 답함) | 예→아니오 | 예→예 | 55.5 | 44.4 / 0.861 | 0.182 |
| schema-01 | 예→예 | 예→예 | 예→예 | 75.1 | 42.4 / 0.882 | 0.282 |
| lib-01 | 예→예 | 예→예 | 예→예 | 38.7 | 49.5 / 0.880 | 0.181 |
| stale-01 | 예→예 | 예→예 | 예→예 | 52.8 | 38.5 / 0.282 | 0.247 |
| plan-01 | 예→예 | 예→예 | 예→예 | 59.0 | 37.6 / 0.268 | 0.207 |
| conc-01 | 예→예 | 예→예 | 예→예 | 42.4 | 16.6 / 0.109 | 0.084 |
| sentence-01 | 예→예 | 예→예 | 예→예 | 74.1 | 46.8 / 0.910 | 0.221 |
| sql-01 | 예→예 | 예→예 | 아니오→아니오 | 41.9 | 48.5 / 0.924 | 0.176 |

- doc-01: 진단서는 state documentation 을 맞게 적었는데, coding agent 는 문서가 맞고 agent 의 statement 가 틀렸다고 답했다.
- 1단계의 확인은 stale-01 에서만 틀렸다(옛 코드와 같다).

## 미리보기: coding agent 의 effort 를 medium 으로 (2026-11-29)

- 묻는 것: coding agent 가 약하면 진단서가 더 도움이 되는가. coding agent 의 effort 만 high 에서 medium 으로 바꾸고, 나머지는 앞의 미리보기와 같다: 같은 앱, 같은 대본(`trial/wger_2_0.json`), 같은 버그 9개(앞의 여덟과 conc-02), 버그마다 조건마다 한 세션. 버그 폴더는 preview-1129 의 것을 복사했고, 앞의 폴더들과 파일이 모두 같다.
- trace 조건은 앞의 trace 세션과 같은 입력을 받았다: `input/trace.jsonl` 과 지시문(`system.md`)이 바이트 단위로 같다. 과정 조건은 진단서를 새로 만들지 않고, 위 9f9e55c7 의 진단서(여덟은 `<버그>.process.1`, conc-02 는 `.process.0`)를 `run.py code --diagnosis` 로 그대로 주었다. 그래서 과정 조건의 과정 시간과 비용은 위 표의 것이다.
- coding agent: Claude Code, `claude-opus-5-5`, effort medium (`run.py code --effort medium`; `session.json` 과 `grade.json` 의 `effort`). 실행한 코드는 dataact f0d60546 이다. 이 커밋은 rebase 하기 전의 3fc538ad 이고, 실험 코드는 둘이 같다(다른 곳은 `REQUIREMENTS.md` 의 첫째 실험 한 줄).
- 산출물: casablanca `…/wger_2_0_trial/preview-1129m/` (진단서 사본은 `diagnoses/`).
- high 쪽 수는 위 표의 세션이다: trace 는 preview-1128·1128b·1129 의 `.trace.0`, 과정은 preview-1129 의 `.process.1`(conc-02 는 `.process.0`).

| 버그 | 조건 | 찾음 high→medium | 고침 high→medium | 세션 초 high→medium | agent USD high→medium |
|---|---|---|---|---|---|
| doc-01 † | trace | 아니오→아니오 | 아니오→아니오 | 73.5→40.2 | 0.414→0.180 |
| doc-01 † | process | 아니오→예 | 아니오→예 | 55.5→51.7 | 0.182→0.255 |
| schema-01 | trace | 예→예 | 예→예 | 104.3→76.1 | 0.224→0.355 |
| schema-01 | process | 예→예 | 예→예 | 75.1→62.6 | 0.282→0.252 |
| lib-01 | trace | 예→예 | 예→예 | 68.0→29.4 | 0.090→0.074 |
| lib-01 | process | 예→예 | 예→예 | 38.7→32.4 | 0.181→0.071 |
| stale-01 | trace | 예→예 | 예→예 | 70.3→39.4 | 0.167→0.169 |
| stale-01 | process | 예→예 | 예→예 | 52.8→53.8 | 0.247→0.138 |
| plan-01 | trace | 예→예 | 예→예 | 56.7→27.5 | 0.352→0.113 |
| plan-01 | process | 예→예 | 예→예 | 59.0→46.6 | 0.207→0.306 |
| conc-01 | trace | 예→예 | 예→예 | 31.9→21.1 | 0.099→0.068 |
| conc-01 | process | 예→예 | 예→예 | 42.4→26.3 | 0.084→0.058 |
| sentence-01 | trace | 예→예 | 예→예 | 102.3→78.7 | 0.220→0.340 |
| sentence-01 | process | 예→예 | 예→예 | 74.1→58.2 | 0.221→0.195 |
| sql-01 | trace | 예→예 | 예→예 | 53.7→34.0 | 0.100→0.088 |
| sql-01 | process | 예→예 | 예→예 | 41.9→38.5 | 0.176→0.086 |
| conc-02 | trace | 예→예 | 예→예 | 39.9→36.7 | 0.106→0.074 |
| conc-02 | process | 예→예 | 예→예 | 79.2→56.6 | 0.203→0.093 |

| 조건 | 버그 | 찾음 high / medium | 고침 high / medium | 세션 초 합 high / medium | agent USD 합 high / medium |
|---|---|---|---|---|---|
| trace | 9개 | 8/9 / 8/9 | 8/9 / 8/9 | 600.6 / 383.1 | 1.773 / 1.461 |
| process | 9개 | 8/9 / 9/9 | 8/9 / 9/9 | 518.7 / 426.7 | 1.782 / 1.454 |
| trace | doc-01 을 뺀 8개 | 8/8 / 8/8 | 8/8 / 8/8 | 527.1 / 342.9 | 1.359 / 1.281 |
| process | doc-01 을 뺀 8개 | 8/8 / 8/8 | 8/8 / 8/8 | 463.2 / 375.0 | 1.600 / 1.198 |

- 두 effort 에서 결과가 갈린 세션은 doc-01 의 과정 조건 하나다. doc-01 을 빼면 두 effort 의 두 조건이 모두 8/8 이다. 그래서 이 아홉 버그로는, coding agent 의 effort 를 낮추면 진단서가 더 도움이 된다는 차이가 보이지 않는다. medium 세션은 대체로 짧았다: 세션 초의 합이 trace 조건에서 36%, 과정 조건에서 18% 줄었다.
- † doc-01 의 버그에는 흠이 있다. 신고의 사용자(User 2)는 weight_unit 이 kg 이라, 맞는 문서("in the user's weight_unit")와 넣은 문서("always in kilograms")가 모두 83.91 을 저장하라고 한다. 그래서 넣은 변경으로는 신고된 실패(185 를 바꾸지 않고 저장)가 설명되지 않고, 그 실패는 대본이 만든 것이다. agent 의 planning 이라는 답도 맞게 읽은 것일 수 있다. 같은 진단서를 받고 high 는 agent 의 planning, medium 은 state documentation 이라 답했고, eff43a5a 의 진단서를 받은 high 는 state documentation 이라 답했다. 그래서 이 칸의 차이는 effort 의 효과가 아니라, 이 흠 때문에 어느 쪽으로든 답이 갈리는 것으로 읽는다.
- 진단서가 틀린 두 버그(sql-01, conc-02)도 medium 은 high 처럼 찾고 고쳤다.
