# 첫째 실험 결과

## 2026-12-04 조건 2 를 빨간 선 story 로 만든 앱으로 바꿈 (진행 중)

- 무엇: `../../REQUIREMENTS.md` §평가 1a. 옛 조건 2(옮긴 앱)는 `c2p` 로 남고 조건 1 은 그것을 읽는다(`inputs/condition2/PLUMBING_READY`). 앱마다의 만들기·준비·실행·채점은 아래에 앱마다 `## 새 조건 2: <앱>` 절로 더한다.
- 사전 등록: 앱마다 옛 등록을 `inputs/prereg.<앱>.c2ported.json` 으로 두고 새로 등록한다. 배관 커밋(fddb4040)이 조건 1·3 의 채점 코드 `scripts/story_grade.py` 를 바꿨다(`state_spec_for` 가 조건 1 의 state spec 을 `c2` 대신 `c2p` 폴더에서 찾음; 그 폴더는 옛 `c2` 를 옮긴 것이라 같은 파일을 읽는다). 조건 1·3 은 다시 채점하지 않으므로 옛 등록에 amendment 를 두지 않고, 새 등록이 지금 코드를 해시한다.
- 조건 3 의 알려진 결함 (새 조건 2 를 만들다 찾음): 쓰기 문장이 row 를 더하게 하지만 사용자가 채우는 column 이 없는 표에 ExoApp 이 INSERT 권한을 주지 않았다(`exoapp/pg.py`, 10ebce8e2 에서 고침). 이미 얼린 앱 가운데 이것에 걸리는 것은 Joplin 조건 3 의 `master_keys` 하나다: 그 앱의 agent 는 암호화 키 row 를 더할 수 없었다. 조건 3 은 다시 돌리지 않으므로(§평가 1a) 그 수를 그대로 두고, 이 결함에 걸린 실패가 있는지는 Joplin 조건 3 의 실패 원인에서 따로 센다.
- serve 를 함께 씀 (2026-12-04 12:33–, 사용자 결정): GPU 0 은 다른 사용자의 job 이 잡고 있고 앱마다 따로 띄운 serve 가 차례로 줄을 서서, wger 의 serve 3개(job 645–647)는 요청 자리 32개 가운데 3개 안팎만 쓰는 동안 ListenBrainz·Joplin 은 serve 가 없어 돌지 못했다. 그래서 wger driver 에 `stop --handover --wait 7200` 을 보내 그 serve 를 남기고, ListenBrainz 조건 2(`c2n-listenbrainz`), Joplin 조건 2(`c2n-joplin`), Joplin 조건 3 기기 대역 재실행(`e2joplin-dev`)을 `--borrow-serves c2n-wger --serves 3` 으로 다시 띄웠다. 세 앱의 serve 는 같은 모델 snapshot 과 같은 serve 파일이고, 실행마다 처음 state DB 를 따로 복사해 쓰므로 실행끼리 state 를 나누지 않는다. 동시 실행 수: ListenBrainz 는 12:36 에 GPU 당 16(48개)으로 시작했다가 lb17 의 연결이 92/100 까지 올라 12:39 에 GPU 당 10(30개)의 successor 로 넘겼다(앞 driver 의 45개는 그대로 끝냄; 12:36 뒤 기록의 연결 오류는 따로 검사). Joplin 조건 2 는 GPU 당 4 → 8(24개; jp010-db 50/100). 동시 실행 수가 바뀌어도 모델 호출이 느려질 뿐이다(`harness/common.py` RUNS_PER_GPU 의 pilot: 24 까지 preemption 없음).
- 옛 번역이 남은 규칙 (2026-12-04 17:40 Immich 에서 찾음): 단계 2 가 규칙 문장의 해시만 보고 다시 번역할지 정해, 4단계의 고침이 문장 밖(Keys 목록)만 바꾼 Immich 의 `user_preferences.S1` 이 옛 SQL 로 배포됐다(`map.*` key 를 모두 거절; Immich 자식 대화가 다시 번역해 배포함, step 3 20261204-174438-deploy). 다른 다섯 앱의 새 조건 2 와 조건 3 의 배포된 규칙을 모두 대조했고(마지막 번역 뒤 그 규칙의 표·부르는 표·함수가 바뀐 것을 골라 SQL 을 읽음; 조건 2 685개 가운데 275개, 조건 3 870개 가운데 253개를 골라 봄), 옛 번역이 틀린 규칙은 없었다. 그래서 이미 돈 실행과 채점은 바꾸지 않는다. 원인은 고쳤다(`rule_checker.py` 의 `context_sha`, e0db12545).

## 2026-12-01 여섯 앱의 성공률 (뜻의 자리 검사 전, 앞 150개 분석)

> 이 절의 수는 뜻의 자리 검사와 공통 story 집단 이전의 것이다. 논문이 쓰는 지금의 수는 §뜻의 자리 검사와 2026-12-03 Figure 2 재판정을 반영한 갱신 (2026-12-03 11:20) 이 갖는다.

새 채점 규칙으로 여섯 앱의 채점·실패 원인 분류·집계를 마쳤다. 논문에서 보고하는 658개 story에서 Original은 195개(29.6%), Ported는 275개(41.8%), Built는 470개(71.4%)를 성공했다. Ported는 Original의 성공 가운데 6개를 잃고 86개를 더 성공했다. Built가 Original보다 더 성공한 300개 가운데 252개는 두 원인 판정 호출이 `no_place`에 동의했고, 그 가운데 115개는 앱을 만들 때 받은 story가 아니다. 이 원인 분류는 별도 세션이 담당하는 요청별 실행 상한과 구분한다. Built의 실패 188개 중 두 호출이 다른 원인에 동의한 것은 68개이고, 원인이 갈린 1개까지 더한 기존 `failed_with_a_place` 필드는 69개다.

- 원본은 casablanca의 `story_success/runs/<app>-<c>-20261201/{grades,causes}.jsonl`, 최종 집계는 `<app>-all-20261201/aggregate.json`이다. 앱은 `immich`, `listenbrainz`, `wger`, `tasksorg`, `zotero`, `joplin`이고 조건은 `c1`, `c2`, `c3`다. 집계 여섯 개의 `grades_sha256`을 최신 채점 파일과 비교해 모두 일치함을 확인했다. 분석은 `story_groups-20261201.json`, `story_groups-20261201.without_load_mismatch.json`, `story_gains-20261201.json`이다. 모델과 effort는 기존 채점·원인 분류의 `claude-opus-5-5`, high를 유지했다.
- Joplin은 306개 실행이 모두 기록된 뒤 초기 DB와의 해시 검증을 거쳐 채점했다. 성공은 조건 순서대로 20/102, 20/102, 56/102이고, 채점·원인 분류·집계 작업 `finish-joplin-20261201`은 종료 코드 0으로 끝났다. 중간 시도의 시간 초과를 최종 실패로 세지 않았다.
- ListenBrainz 조건 1은 서로 다른 초기 DB에서 채점한 결과 254개를 합친 폴더에 이전 207개의 실행 링크가 없어 원인 분류가 중단됐었다. `scripts/restore_grade_inputs.py`가 `listenbrainz-c1-20261201old`의 채점 행과 현재 행이 정확히 같고 원본 실행 기록이 완성됐는지 확인한 뒤 링크를 복구했다. 채점 결과나 초기 DB는 바꾸지 않았다. 출처와 실행·기록 파일 해시는 `listenbrainz-c1-20261201/restored_inputs.json`에 남겼다. 복구와 후속 원인 분류·집계는 커밋 `4bfc58c5fb36452f7513330d5b88edc332b14916`의 도구로 실행했고 종료 코드 0이다.
- 결과 표는 기존 `story_aggregate.write_results`에 여섯 최종 집계를 앱 순서대로 넘겨 생성했고, 두 story group 표는 `story_groups.py results --json`으로 위 분석 파일에서 생성했다. 그림의 성공률 원본은 `figure_data.py write --date 20261201 --analysis without_load_mismatch --apps immich listenbrainz wger tasksorg zotero joplin`의 출력 `runs/figure_data-20261201.without_load_mismatch.json`이다. `figure_success.py --measured <그 출력> --out scripts/figures/data/story_success.json`으로 성공률만 갱신하고 기존 그림 생성기를 실행했다. 상한 필드, Figure 2 참고 눈금과 그 출처는 변경 전후 값이 같음을 검증했다. 논문은 기존의 한 줄 여섯 앱 배치와 막대 폭을 유지한다.
- 논문 설정·서론·성공률 분석·부록 C.1·결론을 이 집계에 맞췄다. 부록은 사전 등록 당시의 story 집합을 사용함을 밝힌다. 채점 모델이 판정한 수는 앱·조건당 최대 23개이고, 코드만으로 채점한 성공률과의 차이는 최대 7/134, 곧 5.2 percentage points다. 이 셈에는 두 선택지 답이 앱에서 읽은 정보에 근거하는지 검사하는 호출도 들어간다. 본문의 운동 합치기와 국가별 음악가 비율 예시도 최신 채점에서 여전히 실패하는지 확인했다.
- 서버 부하는 이 최종 채점에서 조건 1과 조건 2가 둘 다 성공한 요청으로 다시 쟀다. 서버가 있는 세 앱의 156개 요청 가운데 119개에서 state-centric 앱의 서버가 CPU를 덜 썼고, 요청당 중앙값은 75.7 ms 대 252.0 ms다(아래 §서버 부하). Tasks.org·Zotero·Joplin은 원래 앱에 서버가 없어 재지 않는다.

## 2026-12-01 토큰 (Original 과 Ported 가 둘 다 해낸 story)

논문 §6.2 의 토큰 문단의 수다 (@user 2026-12-01: 공정한 비교를 위해 Original 과 Ported 만, 둘 다 맞힌 요청에서만 재고, ODFuse 논문처럼 이상적인 prompt 캐시를 가정해 센다). 사전 등록한 분석이 아니고, 성공률을 본 뒤 더한 집계다 (`REQUIREMENTS.md` §평가 의 실험 원칙 3). 다시 내는 법: casablanca 에서 `STORY_SUCCESS_OUT=<출력 root> ~/MCP-Universe/.venv/bin/python -I scripts/token_use.py --runs-dir <root>/runs --date 20261201 --all-runs --out <root>/runs/token_use-20261201.json`. story 집합은 `story_gains.py` 와 같은 `without_load_mismatch` 의 658 개다. 셈법은 스크립트 머리말이 갖는다: model 호출마다 직전 호출의 prompt 와 그 호출의 보이는 출력을 캐시된 입력으로, 나머지 prompt 를 새 입력으로, 출력을 reasoning 과 행동(보이는 출력, Gemma tokenizer 로 셈)으로 나누고, ODFuse 의 Gemma-4-31B 단가(100만 토큰당 새 입력 $0.130, 캐시된 입력 $0.065, 출력 $0.40)로 비용을 낸다. GPU 서버 연결이 끊겨 답이 없던 호출은 토큰이 없어 세지 않는다.

| 앱 | 둘 다 해낸 story | Ported 가 더 싼 story | story 마다 비용 비 (Ported ÷ Original) 의 중앙값 |
|---|---|---|---|
| immich | 54 | 39 | 0.60 |
| listenbrainz | 51 | 24 | 1.09 |
| wger | 44 | 37 | 0.61 |
| tasksorg | 9 | 1 | 1.21 |
| zotero | 13 | 10 | 0.45 |
| joplin | 18 | 15 | 0.65 |
| 모두 | 189 | 126 | 0.72 |

여섯 앱을 합친 요청당 값 (평균 / 중앙값):

| 항목 | Original | Ported |
|---|---|---|
| 비용 (USD) | 0.0139 / 0.0074 | 0.0068 / 0.0053 |
| 새 입력 토큰 | 24.0K / 10.1K | 8.5K / 7.9K |
| 캐시된 입력 토큰 | 129.8K / 67.3K | 63.7K / 48.8K |
| reasoning 토큰 | 5.1K / 2.4K | 3.2K / 2.0K |
| model 호출 하나의 reasoning 토큰 | 399 / 279 | 295 / 235 |
| 행동 토큰 | 0.65K / 0.40K | 0.57K / 0.45K |
| (참고) 캐시를 따지지 않은 합계 토큰 | 159.6K / 84.7K | 76.1K / 59.6K |
| 답이 온 model 호출 수 | 10.3 / 9 | 9.4 / 8 |
| 첫 prompt 토큰 | 2.4K / 2.4K | 3.9K / 4.1K |
| 문서 읽기 (`apis.api_docs` 또는 `apis.sql.show_table_*`) | 3.9 / 4 | 3.8 / 3 |
| 가장 큰 출력 하나의 토큰 | 16.7K / 5.0K | 2.0K / 1.7K |

비용을 그 토큰이 어디서 왔는지로 나눈 값이다 (스크립트의 `cost_*`; 대화에 들어온 조각마다 처음 값과, 뒤의 호출이 다시 보낼 때마다의 캐시 값을 더함). 차이의 몫은 189 개 story 의 Original 비용 합에서 Ported 비용 합을 뺀 $1.339 에 대한 몫이다.

| 출처 | Original 평균 (USD) | Ported 평균 (USD) | 차이의 몫 | 가장 큰 3 개를 뺀 몫 |
|---|---|---|---|---|
| 데이터 출력 (문서 읽기도 실패도 아닌 출력) | 0.00657 | 0.00030 | 88.4% | 86.6% |
| 문서 읽기의 출력 | 0.00282 | 0.00207 | 10.6% | 14.8% |
| reasoning | 0.00205 | 0.00130 | 10.6% | 13.9% |
| 행동 (보이는 코드) | 0.00056 | 0.00041 | 2.1% | 2.1% |
| 실패를 알리는 출력 | 0.00008 | 0.00004 | 0.6% | 0.7% |
| 첫 prompt | 0.00179 | 0.00266 | −12.3% | −18.0% |

- 둘 다 해낸 story 는 그 릴리스의 API 로 되는 story 이므로, 이 비교는 두 interface 가 모두 하는 일에서의 비용이다.
- 20K 토큰이 넘는 출력을 받은 실행은 Original 37 개, Ported 0 개다. model 호출 하나에서 Ported 가 Original 보다 reasoning 을 더 한 story 는 73 개다.
- Tasks.org 에서 Ported 가 더 비싼 것은 문서 읽기 때문이다: 문서 읽기의 출력이 요청당 Original $0.0002, Ported $0.0026 이고, 첫 prompt 도 $0.0012 대 $0.0024 다. 그 릴리스의 API 는 읽기만 하는 provider 라 설명이 짧다.
- 모든 실행(658 개 요청, 맞고 틀림 무관)의 요청당 비용은 평균 / 중앙값으로 Original $0.0321 / $0.0135, Ported $0.0285 / $0.0105, Built $0.0155 / $0.0078 이다. reasoning 토큰 평균은 Original 18.3K, Ported 18.4K, Built 8.7K 로, 모든 실행에서는 Ported 가 Original 만큼 reasoning 한다.

### 비용을 가장 많이 아낀 세 요청

차이(Original 비용 − Ported 비용)가 가장 큰 세 요청이다. 상위 20 개 가운데 13 개가 Immich 다.

- **Zotero U1-080** ($0.302 → $0.009; "To Read 에 저장한 2025_smart_home_pilot.pdf 를 어떤 종류의 항목으로 알아봤나"). Original 의 API 는 Zotero 내부 객체에 JavaScript 를 돌리는 함수 하나다. agent 는 SQL 시도가 실패한 뒤 `Zotero.Items.getAll()` 로 모든 항목을 한 번에 받았고(출력 149K 토큰), 그 뒤 26 번의 호출이 그 출력을 다시 보냈다(캐시된 입력 4.1M 토큰, 비용의 약 90%). 항목 객체에서 `getField` 가 빈 값을 돌려주어 객체 구조를 시행착오로 알아내느라 33 번 호출했다. Ported 는 첨부 파일 표의 경로로 그 파일을 찾고, 그 부모 항목의 종류를 읽어 13 번 호출로 끝냈다.
- **Joplin U1-015** ($0.083 → $0.021; Personal 노트의 암호화 끄기). Original 은 다섯 번째 호출에서 `e2ee disable` 로 이미 끝냈지만, 마스터 비밀번호와 암호화된 노트를 찾느라 35 번 더 호출했다. 그 가운데 모든 노트를 쪽마다 받아 모은 출력(45.5K 토큰)을 뒤의 11 번 호출이 다시 보냈다. Ported 는 표 설명을 읽고 설정 표의 값을 바꿔 17 번 호출로 끝냈다. 마지막 두 호출에서 reasoning 이 4.5K, 5.2K 토큰으로 길어, 호출 하나의 reasoning 은 Ported 가 더 많았다(평균 1.1K, Original 0.6K).
- **Immich U1-030** ($0.052 → $0.004; 공유 링크 하나의 다운로드와 사진 정보를 막고 다른 링크 하나를 지움). Original 의 `GET /api/shared-link` 는 인자가 없어 링크 8 개를, 그 링크들이 공유하는 사진 261 장의 객체와 함께 돌려줬다(26 만 자, 143,579 토큰). agent 가 필요했던 것은 두 링크의 id 뿐이었다. Ported 는 설명으로 두 링크를 고른 statement 의 결과가 127 토큰이었다.

> 설계는 `README.md`. 아래 표는 `scripts/story_aggregate.py results` 가 집계 파일에서 쓰고, 표시 줄 사이만 다시 쓴다. 맨 위 표는 앱마다 driver 의 차례에서 앞 150 개 story 로 낸 수다(아래 §사전 등록과 변경 기록 의 "세 앱 모두 driver 의 차례에서 앞 150 개 요청만 잰다" 줄). 논문이 쓰는 수는 그 150 개에서 결과를 보기 전에 정한 규칙대로 story 를 뺀 수(`analyses`, `story_groups:without_load_mismatch` 표시 줄 사이의 표; 같은 사전 등록 분석 절의 두 줄, 아래 "논문은 결과를 보기 전에 정한 규칙대로 뺀 쪽의 수를 쓴다" 줄)이고, 150 개 모두로 낸 수는 그 옆에 둔다. 모든 story 로 낸 수는 사전 등록한 분석으로 §모든 story 로 낸 결과 에 둔다. 표 밖의 글은 실행 전의 준비(초기 상태, 뺀 요청, 확인 SELECT), 실행 중 있었던 일, 결과를 보기 전에 정한 분석이다.

<!-- story_aggregate:begin (written by scripts/story_aggregate.py results; do not edit by hand) -->

Stories: each app's first k of the measured plan's requests in the driver's order (analysis.json story_limit): immich 150 of 478, listenbrainz 150 of 258, wger 150 of 225, tasksorg 128 of 128 (not checked against the driver's file), zotero 35 of 35 (not checked against the driver's file), joplin 102 of 102 (not checked against the driver's file).

## Story success by condition (mean over stories; 95% interval from the feature bootstrap)

| app | stories (X) | features | c1: API agent | c2: same release, ported | c3: extended, random order | c2 − c1 | c3 − c2 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | 150 (6) | 86 | 40.7% (31.1–50.7) | 42.7% (33.1–52.7) | 70.0% (61.3–78.0) | 2.0% (0.0–4.6) | 27.3% (15.0–38.8) | 29.3% (17.0–40.8) |
| listenbrainz | 150 (20) | 59 | 39.3% (27.5–51.1) | 43.3% (30.9–55.4) | 67.3% (57.0–76.7) | 4.0% (0.6–8.3) | 24.0% (12.1–35.9) | 28.0% (16.9–39.4) |
| wger | 150 (1) | 62 | 30.0% (20.3–40.7) | 32.7% (22.4–43.5) | 76.0% (67.4–83.8) | 2.7% (0.0–5.9) | 43.3% (30.2–56.1) | 46.0% (33.1–58.4) |
| tasksorg | 128 (1) | 35 | 7.8% (3.1–13.4) | 57.0% (45.2–68.1) | 75.8% (67.5–83.3) | 49.2% (37.4–60.8) | 18.8% (10.2–27.3) | 68.0% (58.3–76.7) |
| zotero | 35 (2) | 20 | 37.1% (15.2–55.9) | 57.1% (34.2–77.1) | 80.0% (65.5–92.7) | 20.0% (8.8–34.5) | 22.9% (5.4–45.7) | 42.9% (25.6–65.6) |
| joplin | 102 (2) | 42 | 19.6% (11.2–29.0) | 19.6% (10.3–29.7) | 54.9% (42.6–66.3) | 0.0% (-4.1–3.8) | 35.3% (18.1–50.9) | 35.3% (19.4–49.6) |

## Code-only success (an answer the answer-reading call read counts as a failure)

| app | c1 | c2 | c3 | runs the answer-reading call read (c1, c2, c3) |
|---|---|---|---|---|
| immich | 41.3% (31.8–51.3) | 44.0% (34.4–54.0) | 70.7% (61.9–78.7) | 1, 1, 0 |
| listenbrainz | 40.0% (28.1–51.8) | 43.3% (30.9–55.4) | 68.0% (57.6–77.4) | 0, 2, 1 |
| wger | 34.7% (24.2–45.6) | 35.3% (25.0–46.0) | 76.0% (67.2–84.1) | 2, 2, 2 |
| tasksorg | 8.6% (3.8–14.3) | 57.8% (46.0–68.7) | 77.3% (69.5–84.6) | 1, 0, 0 |
| zotero | 37.1% (15.2–55.9) | 57.1% (34.2–77.1) | 77.1% (61.9–92.1) | 0, 0, 0 |
| joplin | 14.7% (7.7–22.5) | 21.6% (12.3–31.5) | 54.9% (43.4–65.4) | 0, 1, 1 |

## Against the LLM-judged bound (success on the stories the judgment counts as supported, and on the others)

| app | condition | bound (stories of the set) | success on supported | success on the others |
|---|---|---|---|---|
| immich | c1 | 81 of 150 | 69.1% (57.4–80.7) | 7.2% (1.5–14.3) (69 stories) |
| immich | c2 | 102 of 150 | 59.8% (48.9–70.5) | 6.2% (0.0–14.3) (48 stories) |
| immich | c3 | 145 of 150 | 71.7% (63.2–79.7) | 20.0% (0.0–100.0) (5 stories) |
| listenbrainz | c1 | 76 of 150 | 68.4% (55.1–80.6) | 9.5% (2.0–19.6) (74 stories) |
| listenbrainz | c2 | 105 of 150 | 61.0% (46.9–74.1) | 2.2% (0.0–7.1) (45 stories) |
| listenbrainz | c3 | 136 of 150 | 72.1% (62.1–81.0) | 21.4% (0.0–54.5) (14 stories) |
| wger | c1 | 53 of 150 | 69.8% (54.9–84.2) | 8.2% (2.9–15.1) (97 stories) |
| wger | c2 | 105 of 150 | 42.9% (29.9–56.1) | 8.9% (0.0–22.2) (45 stories) |
| wger | c3 | 131 of 150 | 81.7% (74.0–88.4) | 36.8% (17.6–57.9) (19 stories) |
| tasksorg | c1 | 2 of 128 | 100.0% (100.0–100.0) | 6.3% (2.3–11.0) (126 stories) |
| tasksorg | c2 | 109 of 128 | 60.6% (48.6–71.4) | 36.8% (0.0–63.6) (19 stories) |
| tasksorg | c3 | 126 of 128 | 77.0% (69.3–84.0) | 0.0% (0.0–0.0) (2 stories) |
| zotero | c1 | 21 of 35 | 33.3% (9.5–58.3) | 42.9% (0.0–70.0) (14 stories) |
| zotero | c2 | 31 of 35 | 61.3% (37.5–80.8) | 25.0% (0.0–100.0) (4 stories) |
| zotero | c3 | 31 of 35 | 77.4% (61.3–91.4) | 100.0% (100.0–100.0) (4 stories) |
| joplin | c1 | 63 of 102 | 20.6% (10.2–32.8) | 17.9% (6.5–33.3) (39 stories) |
| joplin | c2 | 89 of 102 | 21.3% (11.1–32.3) | 7.7% (0.0–33.3) (13 stories) |
| joplin | c3 | 94 of 102 | 57.4% (44.8–68.8) | 25.0% (0.0–75.0) (8 stories) |

## Condition 3 on the stories it received (the median order's first N) and on the others

| app | N received | success on received | success on the others |
|---|---|---|---|
| immich | 81 | 81.5% (72.6–89.4) | 56.5% (43.7–69.6) |
| listenbrainz | 69 | 69.6% (56.2–81.7) | 65.4% (53.0–77.0) |
| wger | 53 | 86.8% (75.6–95.1) | 70.1% (58.9–80.8) |
| tasksorg | 63 | 84.1% (74.5–92.5) | 67.7% (56.9–77.4) |
| zotero | 23 | 73.9% (57.1–91.2) | 91.7% (66.7–100.0) |
| joplin | 66 | 66.7% (53.4–77.6) | 33.3% (16.7–51.4) |

## Failed runs by cause (cause call; `disputed` = the check call did not agree)

| app | condition | failed runs | misread | composed | refused | no_place | disputed | at the run limit |
|---|---|---|---|---|---|---|---|---|
| immich | c1 | 89 | 2 | 10 | 0 | 77 | 0 | 0 |
| immich | c2 | 86 | 1 | 9 | 0 | 76 | 0 | 0 |
| immich | c3 | 45 | 1 | 10 | 0 | 34 | 0 | 0 |
| listenbrainz | c1 | 91 | 4 | 12 | 0 | 74 | 1 | 0 |
| listenbrainz | c2 | 85 | 2 | 5 | 1 | 74 | 3 | 0 |
| listenbrainz | c3 | 49 | 1 | 15 | 2 | 31 | 0 | 0 |
| wger | c1 | 105 | 2 | 15 | 0 | 87 | 1 | 0 |
| wger | c2 | 101 | 0 | 12 | 6 | 81 | 2 | 0 |
| wger | c3 | 36 | 1 | 8 | 0 | 27 | 0 | 0 |
| tasksorg | c1 | 118 | 1 | 5 | 0 | 108 | 4 | 0 |
| tasksorg | c2 | 55 | 7 | 9 | 0 | 37 | 2 | 0 |
| tasksorg | c3 | 31 | 1 | 14 | 0 | 15 | 1 | 0 |
| zotero | c1 | 22 | 0 | 15 | 0 | 6 | 1 | 0 |
| zotero | c2 | 15 | 0 | 7 | 0 | 8 | 0 | 0 |
| zotero | c3 | 7 | 0 | 3 | 0 | 4 | 0 | 0 |
| joplin | c1 | 82 | 1 | 8 | 0 | 73 | 0 | 0 |
| joplin | c2 | 82 | 1 | 8 | 0 | 71 | 2 | 0 |
| joplin | c3 | 46 | 3 | 12 | 3 | 28 | 0 | 0 |

## The analyses decided before any grade (results.md §결과를 보기 전에 정한 분석)

| app | analysis | stories (left out) | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 | code only (c1, c2, c3) |
|---|---|---|---|---|---|---|---|---|---|
| immich | without the requests the developer seat saw | 149 (1) | 40.9% (31.1–50.7) | 43.0% (32.9–52.9) | 69.8% (61.0–77.9) | 2.0% (0.0–4.6) | 26.8% (14.2–38.8) | 28.9% (16.2–40.7) | 41.6, 44.3, 70.5 |
| immich | without the requests that rely on a load mismatch | 125 (25) | 43.2% (32.2–54.0) | 45.6% (34.7–56.2) | 72.0% (62.1–80.9) | 2.4% (0.0–5.4) | 26.4% (12.6–39.7) | 28.8% (14.9–41.9) | 44.0, 47.2, 72.8 |
| listenbrainz | without the requests that rely on a load mismatch | 134 (16) | 39.6% (27.1–52.4) | 42.5% (29.5–55.5) | 69.4% (58.4–79.4) | 3.0% (-0.7–7.6) | 26.9% (14.9–39.3) | 29.9% (18.1–42.0) | 40.3, 42.5, 70.1 |
| wger | without the requests that rely on a load mismatch | 134 (16) | 33.6% (22.6–45.2) | 35.8% (24.4–47.8) | 79.1% (70.2–86.7) | 2.2% (-0.8–5.5) | 43.3% (28.9–57.2) | 45.5% (31.5–59.1) | 38.8, 38.8, 78.4 |

## Stories left out

| app | trajectory stories | in the experiment | left out | requests excluded | outside the story_limit | by reason |
|---|---|---|---|---|---|---|
| immich | 567 | 150 | 89 | 74 | 328 | files only on the user's devices: 15; its check SELECTs cannot be made to judge its end states rightly: 10; the result is reference data from outside the app that the facts do not hold: 5; the result needs real photo or video files on the app's server, or a face recogn: 29 |
| listenbrainz | 340 | 150 | 82 | 68 | 108 | files only on the user's devices: 1; its check SELECTs cannot be made to judge its end states rightly: 4; its expected result needs data the facts table does not give: 5; its expected result relies on a result worked out over many other users' records: 7; the result is reference data from outside the app that the facts do not hold: 30 |
| wger | 294 | 150 | 69 | 36 | 75 | files only on the user's devices: 15; its check SELECTs cannot be made to judge its end states rightly: 6; its expected answer counts or lists rows of a catalogue the app ships, which the: 4; the result is reference data from outside the app that the facts do not hold: 1; the result needs real photo or video files on the app's server, or a face recogn: 3 |
| tasksorg | 153 | 128 | 25 | 21 | – | files only on the user's devices: 3; its check SELECTs cannot be made to judge its end states rightly: 4; the result happens in a program outside the app: 7 |
| zotero | 85 | 35 | 50 | 48 | – | files only on the user's devices: 20; its check SELECTs cannot be made to judge its end states rightly: 3; the result happens in a program outside the app: 5; the result needs real photo or video files on the app's server, or a face recogn: 5 |
| joplin | 162 | 102 | 60 | 59 | – | files only on the user's devices: 26; its check SELECTs cannot be made to judge its end states rightly: 1; the result happens in a program outside the app: 18; the result needs real photo or video files on the app's server, or a face recogn: 2 |

Inputs: immich aggregate over grades 7b9e52d782/f91d7035c6/636eaee80d, story_support 8cac59b960, 10000 draws seed 20261127; listenbrainz aggregate over grades ec2d8543da/99ace8df2a/48cb95231f, story_support 8cac59b960, 10000 draws seed 20261127; wger aggregate over grades a152233afe/fd71ca250d/327b1917c6, story_support 8cac59b960, 10000 draws seed 20261127; tasksorg aggregate over grades 76fb6e815e/e0d6cf70de/67b90ec91e, story_support 83655d171f, 10000 draws seed 20261127; zotero aggregate over grades 9db50e535f/688c907ab5/9dd832ddcb, story_support 83655d171f, 10000 draws seed 20261127; joplin aggregate over grades e41fdefd6a/691a51704d/1ca59c13d4, story_support 83655d171f, 10000 draws seed 20261127

<!-- story_aggregate:end -->

<!-- story_groups:20261201:final:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Final (20261201), over each app's first 150 requests of the measured plan in the driver's order (analysis.json story_limit): immich 150 stories graded in all three conditions, 0 not yet, listenbrainz 150 stories graded in all three conditions, 0 not yet, wger 150 stories graded in all three conditions, 0 not yet, tasksorg 128 stories graded in all three conditions, 0 not yet, zotero 35 stories graded in all three conditions, 0 not yet, joplin 102 stories graded in all three conditions, 0 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | A: the half-way release's API supports | 81 (44) | 18 | 69.1 (57.1–80.3) | 70.4 (58.6–81.6) | 72.8 (60.9–83.8) | 1.2 (0.0–4.1) | 3.7 (-10.4–17.1) |
| immich | A: the half-way release's API supports, with a place | 63 (39) | – | 88.9 (80.6–95.8) | 90.5 (82.8–96.9) | 81.0 (67.6–92.2) | 1.6 (0.0–5.3) | -7.9 (-22.6–3.4) |
| immich | B: added in later releases | 69 (46) | 60 | 7.2 (1.5–14.1) | 10.1 (3.9–18.2) | 66.7 (53.5–78.8) | 2.9 (0.0–7.6) | 59.4 (45.8–71.8) |
| immich | B: added in later releases, with a place | 9 (9) | – | 55.6 (22.2–88.9) | 77.8 (44.4–100.0) | 77.8 (44.4–100.0) | 22.2 (0.0–55.6) | 22.2 (0.0–55.6) |
| listenbrainz | A: the half-way release's API supports | 76 (31) | 14 | 68.4 (55.2–80.6) | 76.3 (63.6–87.7) | 76.3 (65.3–85.7) | 7.9 (1.7–15.3) | 7.9 (-2.7–18.1) |
| listenbrainz | A: the half-way release's API supports, with a place | 62 (28) | – | 83.9 (73.8–92.4) | 93.5 (87.0–98.5) | 87.1 (78.2–94.3) | 9.7 (1.9–18.8) | 3.2 (-6.7–13.4) |
| listenbrainz | B: added in later releases | 74 (32) | 60 | 9.5 (2.4–19.4) | 9.5 (2.4–19.2) | 58.1 (41.8–72.9) | 0.0 (-4.0–3.9) | 48.6 (31.3–63.9) |
| listenbrainz | B: added in later releases, with a place | 14 (9) | – | 50.0 (17.6–86.7) | 50.0 (17.6–85.7) | 57.1 (21.4–92.3) | 0.0 (-23.1–21.4) | 7.1 (-23.1–38.5) |
| wger | A: the half-way release's API supports | 53 (27) | 9 | 69.8 (54.7–83.7) | 73.6 (58.0–87.0) | 71.7 (57.4–83.9) | 3.8 (0.0–8.9) | 1.9 (-13.2–17.6) |
| wger | A: the half-way release's API supports, with a place | 44 (25) | – | 84.1 (73.0–93.5) | 88.6 (77.3–96.6) | 77.3 (62.5–88.7) | 4.5 (0.0–10.8) | -6.8 (-20.5–4.3) |
| wger | B: added in later releases | 97 (45) | 79 | 8.2 (2.8–15.1) | 10.3 (4.2–17.8) | 78.4 (67.8–87.4) | 2.1 (-1.9–6.5) | 70.1 (57.0–81.5) |
| wger | B: added in later releases, with a place | 18 (13) | – | 44.4 (19.0–76.2) | 55.6 (30.0–85.7) | 88.9 (72.2–100.0) | 11.1 (-11.1–33.3) | 44.4 (0.0–78.9) |
| tasksorg | A: the half-way release's API supports | 2 (1) | 0 | 100.0 (100.0–100.0) | 50.0 (50.0–50.0) | 50.0 (50.0–50.0) | -50.0 (-50.0–-50.0) | -50.0 (-50.0–-50.0) |
| tasksorg | A: the half-way release's API supports, with a place | 2 (1) | – | 100.0 (100.0–100.0) | 50.0 (50.0–50.0) | 50.0 (50.0–50.0) | -50.0 (-50.0–-50.0) | -50.0 (-50.0–-50.0) |
| tasksorg | B: added in later releases | 126 (35) | 41 | 6.3 (2.3–11.0) | 57.1 (44.8–68.5) | 76.2 (67.6–83.7) | 50.8 (39.1–61.7) | 69.8 (61.3–77.7) |
| tasksorg | B: added in later releases, with a place | 85 (26) | – | 9.4 (3.6–16.1) | 84.7 (77.8–91.1) | 89.4 (83.9–94.7) | 75.3 (65.9–84.0) | 80.0 (71.4–87.8) |
| zotero | A: the half-way release's API supports | 21 (16) | 3 | 33.3 (9.5–59.1) | 61.9 (36.4–87.0) | 81.0 (61.1–95.7) | 28.6 (10.0–55.6) | 47.6 (21.1–75.0) |
| zotero | A: the half-way release's API supports, with a place | 18 (14) | – | 38.9 (11.1–68.2) | 72.2 (44.4–100.0) | 94.4 (80.0–100.0) | 33.3 (11.5–64.3) | 55.6 (27.3–83.3) |
| zotero | B: added in later releases | 14 (5) | 5 | 42.9 (0.0–66.7) | 50.0 (0.0–83.3) | 78.6 (53.8–100.0) | 7.1 (0.0–15.8) | 35.7 (12.5–87.5) |
| zotero | B: added in later releases, with a place | 9 (4) | – | 66.7 (0.0–85.7) | 77.8 (0.0–100.0) | 100.0 (100.0–100.0) | 11.1 (0.0–18.8) | 33.3 (14.3–100.0) |
| joplin | A: the half-way release's API supports | 63 (27) | 43 | 20.6 (10.3–32.8) | 20.6 (8.6–34.3) | 50.8 (35.4–65.2) | 0.0 (-6.8–5.8) | 30.2 (8.5–49.3) |
| joplin | A: the half-way release's API supports, with a place | 20 (13) | – | 65.0 (43.5–85.0) | 65.0 (35.3–90.0) | 45.0 (23.8–70.6) | 0.0 (-21.1–17.4) | -20.0 (-43.5–5.6) |
| joplin | B: added in later releases | 39 (24) | 29 | 17.9 (6.8–33.3) | 17.9 (6.8–33.3) | 61.5 (41.2–78.6) | 0.0 (0.0–0.0) | 43.6 (18.2–63.6) |
| joplin | B: added in later releases, with a place | 10 (9) | – | 70.0 (44.4–100.0) | 70.0 (44.4–100.0) | 80.0 (50.0–100.0) | 0.0 (0.0–0.0) | 10.0 (-33.3–50.0) |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| immich | c1 | 81 | 18 | 63 (39) | 88.9 (80.4–95.7) |
| immich | c2 | 102 | 34 | 68 (43) | 89.7 (82.3–95.9) |
| immich | c3 | 145 | 32 | 113 (69) | 92.0 (87.2–96.5) |
| listenbrainz | c1 | 76 | 14 | 62 (28) | 83.9 (73.8–92.3) |
| listenbrainz | c2 | 105 | 36 | 69 (30) | 92.8 (86.3–98.4) |
| listenbrainz | c3 | 136 | 25 | 111 (46) | 88.3 (81.8–93.9) |
| wger | c1 | 53 | 9 | 44 (25) | 84.1 (73.5–93.2) |
| wger | c2 | 105 | 52 | 53 (30) | 84.9 (74.5–93.5) |
| wger | c3 | 131 | 16 | 115 (51) | 93.0 (88.4–97.2) |
| tasksorg | c1 | 2 | 0 | 2 (1) | 100.0 (100.0–100.0) |
| tasksorg | c2 | 109 | 32 | 77 (25) | 85.7 (78.5–92.3) |
| tasksorg | c3 | 126 | 15 | 111 (34) | 87.4 (82.1–92.3) |
| zotero | c1 | 21 | 3 | 18 (14) | 38.9 (11.1–68.2) |
| zotero | c2 | 31 | 6 | 25 (16) | 76.0 (50.0–96.2) |
| zotero | c3 | 31 | 4 | 27 (17) | 88.9 (73.7–100.0) |
| joplin | c1 | 63 | 43 | 20 (13) | 65.0 (43.8–85.0) |
| joplin | c2 | 89 | 61 | 28 (18) | 67.9 (45.2–87.1) |
| joplin | c3 | 94 | 25 | 69 (32) | 78.3 (66.7–88.1) |

### Stories of the §2.2 set not in the experiment, one reason a story

| reason | immich | listenbrainz | wger | tasksorg | zotero | joplin |
|---|---|---|---|---|---|---|
| stories in the §2.2 set (apps/<app>/stories.jsonl) | 567 | 340 | 294 | 153 | 85 | 162 |
| offline sync | – | – | 26 | – | – | – |
| only on the user's devices | 20 | 4 | 17 | 4 | 20 | 29 |
| reference data looked up outside the app | 5 | 30 | 1 | – | – | – |
| result lives outside the app | – | 15 | 1 | 7 | 5 | 18 |
| checks cannot judge the end state | 10 | 4 | 6 | 4 | 3 | 1 |
| real files needed on the server | 29 | – | 3 | – | 5 | 2 |
| counts of a catalogue the app ships | – | – | 4 | – | – | – |
| relies on many other users' records | – | 7 | – | – | – | – |
| facts table does not give the needed data | – | 5 | – | – | – | – |
| request ambiguous | 3 | 3 | 4 | – | – | 2 |
| request dropped when written (does not cover its story, or the facts give no data) | 15 | 14 | 7 | 4 | 2 | 1 |
| outside the story limit (not among the first k requests in the driver's order) | 328 | 108 | 75 | – | – | – |
| other | 7 | – | – | 6 | 15 | 7 |
| **stories that remain** | **150** | **150** | **150** | **128** | **35** | **102** |

Grouped by cause instead of by the record each reason is in, these stories belong to "result lives outside the app" too: listenbrainz: 3 of the stories dropped when written are also about a result outside the app (v-2024-07-08.0#5/1, v-2024-07-08.0#8/3, v-2024-07-08.0#8/5); wger: 1 of the stories dropped when written are also about a result outside the app (2.1#11/2).

Inputs: immich aggregate 0adc8a456d; listenbrainz aggregate 7c76e6da3c; wger aggregate 4704c2dc0e; tasksorg aggregate ae2691defa; zotero aggregate fe2dbe8d22; joplin aggregate 02d87813e0; supported_sets 777b3860ef; plan 2593754214

<!-- story_groups:20261201:final:end -->

<!-- story_groups:without_load_mismatch:20261201:final:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Final (20261201), over each app's first 150 requests of the measured plan in the driver's order (analysis.json story_limit), without the stories of the registered analysis without_load_mismatch (results.md §결과를 보기 전에 정한 분석; the paper states these numbers): immich keeps 125 and leaves out 25, listenbrainz keeps 134 and leaves out 16, wger keeps 134 and leaves out 16, tasksorg keeps 128 and leaves out 0, zotero keeps 35 and leaves out 0, joplin keeps 102 and leaves out 0: immich 125 stories graded in all three conditions, 0 not yet, listenbrainz 134 stories graded in all three conditions, 0 not yet, wger 134 stories graded in all three conditions, 0 not yet, tasksorg 128 stories graded in all three conditions, 0 not yet, zotero 35 stories graded in all three conditions, 0 not yet, joplin 102 stories graded in all three conditions, 0 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | A: the half-way release's API supports | 64 (39) | 9 | 76.6 (64.4–87.1) | 78.1 (66.2–88.5) | 75.0 (60.7–87.9) | 1.6 (0.0–5.4) | -1.6 (-17.3–12.1) |
| immich | A: the half-way release's API supports, with a place | 55 (35) | – | 89.1 (80.0–96.4) | 90.9 (82.5–98.0) | 81.8 (66.7–94.3) | 1.8 (0.0–6.0) | -7.3 (-22.8–3.9) |
| immich | B: added in later releases | 61 (41) | 52 | 8.2 (1.7–16.4) | 11.5 (4.5–21.1) | 68.9 (54.7–81.5) | 3.3 (0.0–8.6) | 60.7 (45.8–73.7) |
| immich | B: added in later releases, with a place | 9 (9) | – | 55.6 (22.2–88.9) | 77.8 (44.4–100.0) | 77.8 (44.4–100.0) | 22.2 (0.0–55.6) | 22.2 (0.0–55.6) |
| listenbrainz | A: the half-way release's API supports | 67 (29) | 12 | 68.7 (53.7–82.0) | 76.1 (63.2–88.1) | 79.1 (66.7–89.5) | 7.5 (1.4–16.0) | 10.4 (0.0–21.9) |
| listenbrainz | A: the half-way release's API supports, with a place | 55 (26) | – | 83.6 (71.4–93.2) | 92.7 (85.5–98.3) | 89.1 (80.0–96.5) | 9.1 (1.7–20.0) | 5.5 (-4.2–17.0) |
| listenbrainz | B: added in later releases | 67 (31) | 54 | 10.4 (2.7–21.5) | 9.0 (1.4–19.6) | 59.7 (42.6–75.3) | -1.5 (-4.9–0.0) | 49.3 (31.5–66.2) |
| listenbrainz | B: added in later releases, with a place | 13 (8) | – | 53.8 (18.8–92.3) | 46.2 (11.8–84.6) | 61.5 (25.0–92.9) | -7.7 (-30.0–0.0) | 7.7 (-25.0–42.9) |
| wger | A: the half-way release's API supports | 48 (27) | 4 | 77.1 (63.8–89.1) | 81.2 (68.3–91.8) | 75.0 (60.9–86.8) | 4.2 (0.0–9.5) | -2.1 (-15.6–9.8) |
| wger | A: the half-way release's API supports, with a place | 44 (25) | – | 84.1 (73.2–93.5) | 88.6 (77.8–97.3) | 77.3 (62.5–88.7) | 4.5 (0.0–10.5) | -6.8 (-20.9–4.3) |
| wger | B: added in later releases | 86 (43) | 70 | 9.3 (3.3–17.1) | 10.5 (4.1–18.4) | 81.4 (71.2–90.1) | 1.2 (-2.5–5.4) | 72.1 (58.3–83.5) |
| wger | B: added in later releases, with a place | 16 (12) | – | 50.0 (22.2–84.6) | 56.2 (27.8–92.3) | 87.5 (69.2–100.0) | 6.2 (-14.3–30.8) | 37.5 (-7.1–75.0) |
| tasksorg | A: the half-way release's API supports | 2 (1) | 0 | 100.0 (100.0–100.0) | 50.0 (50.0–50.0) | 50.0 (50.0–50.0) | -50.0 (-50.0–-50.0) | -50.0 (-50.0–-50.0) |
| tasksorg | A: the half-way release's API supports, with a place | 2 (1) | – | 100.0 (100.0–100.0) | 50.0 (50.0–50.0) | 50.0 (50.0–50.0) | -50.0 (-50.0–-50.0) | -50.0 (-50.0–-50.0) |
| tasksorg | B: added in later releases | 126 (35) | 41 | 6.3 (2.3–11.2) | 57.1 (44.7–68.3) | 76.2 (67.9–83.7) | 50.8 (38.8–61.8) | 69.8 (61.3–77.7) |
| tasksorg | B: added in later releases, with a place | 85 (26) | – | 9.4 (3.6–16.0) | 84.7 (77.8–91.1) | 89.4 (84.0–94.7) | 75.3 (66.2–84.0) | 80.0 (71.6–87.7) |
| zotero | A: the half-way release's API supports | 21 (16) | 3 | 33.3 (10.0–59.1) | 61.9 (37.5–87.5) | 81.0 (61.1–95.5) | 28.6 (10.0–55.6) | 47.6 (21.1–75.0) |
| zotero | A: the half-way release's API supports, with a place | 18 (14) | – | 38.9 (11.1–68.8) | 72.2 (44.4–100.0) | 94.4 (81.2–100.0) | 33.3 (12.5–64.3) | 55.6 (27.3–83.3) |
| zotero | B: added in later releases | 14 (5) | 5 | 42.9 (0.0–66.7) | 50.0 (0.0–83.3) | 78.6 (53.8–100.0) | 7.1 (0.0–15.8) | 35.7 (12.5–87.5) |
| zotero | B: added in later releases, with a place | 9 (4) | – | 66.7 (0.0–85.7) | 77.8 (0.0–100.0) | 100.0 (100.0–100.0) | 11.1 (0.0–18.8) | 33.3 (14.3–100.0) |
| joplin | A: the half-way release's API supports | 63 (27) | 43 | 20.6 (10.1–32.7) | 20.6 (8.5–33.9) | 50.8 (35.2–65.5) | 0.0 (-7.0–5.8) | 30.2 (8.9–49.3) |
| joplin | A: the half-way release's API supports, with a place | 20 (13) | – | 65.0 (43.5–85.0) | 65.0 (35.0–90.0) | 45.0 (23.8–70.6) | 0.0 (-22.2–17.6) | -20.0 (-43.5–5.6) |
| joplin | B: added in later releases | 39 (24) | 29 | 17.9 (6.8–33.3) | 17.9 (6.8–33.3) | 61.5 (41.4–78.6) | 0.0 (0.0–0.0) | 43.6 (18.2–63.3) |
| joplin | B: added in later releases, with a place | 10 (9) | – | 70.0 (44.4–90.0) | 70.0 (44.4–90.0) | 80.0 (50.0–100.0) | 0.0 (0.0–0.0) | 10.0 (-33.3–50.0) |

### Success by condition on the kept stories

| app | stories (features), left out | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 |
|---|---|---|---|---|---|---|---|
| immich | 125 (77), 25 | 43.2 (32.2–54.0) | 45.6 (34.7–56.2) | 72.0 (62.1–80.9) | 2.4 (0.0–5.4) | 26.4 (12.6–39.7) | 28.8 (14.9–41.9) |
| listenbrainz | 134 (56), 16 | 39.6 (27.1–52.4) | 42.5 (29.5–55.5) | 69.4 (58.4–79.4) | 3.0 (-0.7–7.6) | 26.9 (14.9–39.3) | 29.9 (18.1–42.0) |
| wger | 134 (60), 16 | 33.6 (22.6–45.2) | 35.8 (24.4–47.8) | 79.1 (70.2–86.7) | 2.2 (-0.8–5.5) | 43.3 (28.9–57.2) | 45.5 (31.5–59.1) |
| tasksorg | 128 (35), 0 | 7.8 (3.1–13.4) | 57.0 (45.2–68.1) | 75.8 (67.5–83.3) | 49.2 (37.4–60.8) | 18.8 (10.2–27.3) | 68.0 (58.3–76.7) |
| zotero | 35 (20), 0 | 37.1 (15.2–55.9) | 57.1 (34.2–77.1) | 80.0 (65.5–92.7) | 20.0 (8.8–34.5) | 22.9 (5.4–45.7) | 42.9 (25.6–65.6) |
| joplin | 102 (42), 0 | 19.6 (11.2–29.0) | 19.6 (10.3–29.7) | 54.9 (42.6–66.3) | 0.0 (-4.1–3.8) | 35.3 (18.1–50.9) | 35.3 (19.4–49.6) |

### Stories the bound judges supported or not, and condition 3 on the stories it received

Completed / stories, with the rate in % and its 95% interval.

| app | condition | judged supported | judged unsupported |
|---|---|---|---|
| immich | c1 | 49 / 64, 76.6 (64.4–87.3) | 5 / 61, 8.2 (1.8–16.3) |
| immich | c2 | 54 / 83, 65.1 (53.2–75.9) | 3 / 42, 7.1 (0.0–16.3) |
| immich | c3 | 89 / 121, 73.6 (63.7–82.4) | 1 / 4, 25.0 (0.0–100.0) |
| listenbrainz | c1 | 46 / 67, 68.7 (53.8–82.2) | 7 / 67, 10.4 (2.2–21.4) |
| listenbrainz | c2 | 57 / 95, 60.0 (45.2–73.8) | 0 / 39, 0.0 (0.0–0.0) |
| listenbrainz | c3 | 90 / 123, 73.2 (62.5–82.8) | 3 / 11, 27.3 (0.0–62.5) |
| wger | c1 | 37 / 48, 77.1 (63.6–89.2) | 8 / 86, 9.3 (3.2–17.2) |
| wger | c2 | 44 / 94, 46.8 (32.9–60.7) | 4 / 40, 10.0 (0.0–25.0) |
| wger | c3 | 99 / 116, 85.3 (77.7–91.8) | 7 / 18, 38.9 (18.8–60.0) |
| tasksorg | c1 | 2 / 2, 100.0 (100.0–100.0) | 8 / 126, 6.3 (2.3–11.0) |
| tasksorg | c2 | 66 / 109, 60.6 (48.6–71.4) | 7 / 19, 36.8 (0.0–63.6) |
| tasksorg | c3 | 97 / 126, 77.0 (69.3–84.0) | 0 / 2, 0.0 (0.0–0.0) |
| zotero | c1 | 7 / 21, 33.3 (9.5–58.3) | 6 / 14, 42.9 (0.0–70.0) |
| zotero | c2 | 19 / 31, 61.3 (37.5–80.8) | 1 / 4, 25.0 (0.0–100.0) |
| zotero | c3 | 24 / 31, 77.4 (61.3–91.4) | 4 / 4, 100.0 (100.0–100.0) |
| joplin | c1 | 13 / 63, 20.6 (10.2–32.8) | 7 / 39, 17.9 (6.5–33.3) |
| joplin | c2 | 19 / 89, 21.3 (11.1–32.3) | 1 / 13, 7.7 (0.0–33.3) |
| joplin | c3 | 54 / 94, 57.4 (44.8–68.8) | 2 / 8, 25.0 (0.0–75.0) |

| app | c3 on the stories it received | c3 on the others |
|---|---|---|
| immich | 54 / 66, 81.8 (71.7–90.5) | 36 / 59, 61.0 (46.5–75.9) |
| listenbrainz | 42 / 59, 71.2 (55.6–84.9) | 51 / 75, 68.0 (56.2–79.0) |
| wger | 41 / 45, 91.1 (81.0–98.0) | 65 / 89, 73.0 (61.5–83.2) |
| tasksorg | 53 / 63, 84.1 (74.5–92.5) | 44 / 65, 67.7 (56.9–77.4) |
| zotero | 17 / 23, 73.9 (57.1–91.2) | 11 / 12, 91.7 (66.7–100.0) |
| joplin | 44 / 66, 66.7 (53.4–77.6) | 12 / 36, 33.3 (16.7–51.4) |

### Failed runs of the kept stories by cause

| app | condition | failed runs | no place | composed | misread | refused | disputed |
|---|---|---|---|---|---|---|---|
| immich | c1 | 71 | 60 | 9 | 2 | 0 | 0 |
| immich | c2 | 68 | 61 | 6 | 1 | 0 | 0 |
| immich | c3 | 35 | 27 | 7 | 1 | 0 | 0 |
| listenbrainz | c1 | 81 | 66 | 10 | 4 | 0 | 1 |
| listenbrainz | c2 | 77 | 67 | 4 | 2 | 1 | 3 |
| listenbrainz | c3 | 41 | 24 | 14 | 1 | 2 | 0 |
| wger | c1 | 89 | 73 | 13 | 2 | 0 | 1 |
| wger | c2 | 86 | 70 | 11 | 0 | 3 | 2 |
| wger | c3 | 28 | 21 | 6 | 1 | 0 | 0 |
| tasksorg | c1 | 118 | 108 | 5 | 1 | 0 | 4 |
| tasksorg | c2 | 55 | 37 | 9 | 7 | 0 | 2 |
| tasksorg | c3 | 31 | 15 | 14 | 1 | 0 | 1 |
| zotero | c1 | 22 | 6 | 15 | 0 | 0 | 1 |
| zotero | c2 | 15 | 8 | 7 | 0 | 0 | 0 |
| zotero | c3 | 7 | 4 | 3 | 0 | 0 | 0 |
| joplin | c1 | 82 | 73 | 8 | 1 | 0 | 0 |
| joplin | c2 | 82 | 71 | 8 | 1 | 0 | 2 |
| joplin | c3 | 46 | 28 | 12 | 3 | 3 | 0 |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| immich | c1 | 64 | 9 | 55 (35) | 89.1 (80.0–96.4) |
| immich | c2 | 83 | 23 | 60 (39) | 90.0 (82.0–96.6) |
| immich | c3 | 121 | 24 | 97 (62) | 91.8 (86.1–96.8) |
| listenbrainz | c1 | 67 | 12 | 55 (26) | 83.6 (72.2–93.0) |
| listenbrainz | c2 | 95 | 33 | 62 (28) | 91.9 (84.8–98.3) |
| listenbrainz | c3 | 123 | 20 | 103 (44) | 87.4 (80.2–93.5) |
| wger | c1 | 48 | 4 | 44 (25) | 84.1 (73.2–93.6) |
| wger | c2 | 94 | 43 | 51 (29) | 86.3 (75.5–94.7) |
| wger | c3 | 116 | 10 | 106 (48) | 93.4 (88.6–97.5) |
| tasksorg | c1 | 2 | 0 | 2 (1) | 100.0 (100.0–100.0) |
| tasksorg | c2 | 109 | 32 | 77 (25) | 85.7 (78.6–92.4) |
| tasksorg | c3 | 126 | 15 | 111 (34) | 87.4 (82.3–92.4) |
| zotero | c1 | 21 | 3 | 18 (14) | 38.9 (11.1–66.7) |
| zotero | c2 | 31 | 6 | 25 (16) | 76.0 (50.0–96.0) |
| zotero | c3 | 31 | 4 | 27 (17) | 88.9 (73.3–100.0) |
| joplin | c1 | 63 | 43 | 20 (13) | 65.0 (44.4–85.0) |
| joplin | c2 | 89 | 61 | 28 (18) | 67.9 (45.8–87.1) |
| joplin | c3 | 94 | 25 | 69 (32) | 78.3 (66.7–87.9) |

Inputs: immich aggregate 0adc8a456d; listenbrainz aggregate 7c76e6da3c; wger aggregate 4704c2dc0e; tasksorg aggregate ae2691defa; zotero aggregate fe2dbe8d22; joplin aggregate 02d87813e0; supported_sets 777b3860ef; plan 2593754214

<!-- story_groups:without_load_mismatch:20261201:final:end -->

<!-- story_groups:20261129r5:final:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Final (20261129r5), over each app's first 150 requests of the measured plan in the driver's order (analysis.json story_limit): immich 150 stories graded in all three conditions, 0 not yet, listenbrainz 150 stories graded in all three conditions, 0 not yet, wger 150 stories graded in all three conditions, 0 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | A: the half-way release's API supports | 81 (44) | 18 | 70.4 (58.5–81.7) | 71.6 (59.8–82.9) | 75.3 (63.2–86.1) | 1.2 (0.0–4.1) | 4.9 (-9.4–18.3) |
| immich | A: the half-way release's API supports, with a place | 63 (39) | – | 90.5 (82.7–96.9) | 92.1 (84.9–98.3) | 82.5 (69.2–93.7) | 1.6 (0.0–5.3) | -7.9 (-22.6–3.4) |
| immich | B: added in later releases | 69 (46) | 56 | 11.6 (4.5–20.3) | 14.5 (6.8–23.9) | 65.2 (51.6–77.5) | 2.9 (0.0–7.6) | 53.6 (38.5–67.6) |
| immich | B: added in later releases, with a place | 13 (13) | – | 61.5 (38.5–84.6) | 76.9 (53.8–100.0) | 69.2 (46.2–92.3) | 15.4 (0.0–38.5) | 7.7 (-23.1–38.5) |
| listenbrainz | A: the half-way release's API supports | 76 (31) | 13 | 68.4 (55.2–80.6) | 76.3 (63.6–87.7) | 77.6 (66.7–87.0) | 7.9 (1.7–15.3) | 9.2 (0.0–18.9) |
| listenbrainz | A: the half-way release's API supports, with a place | 63 (28) | – | 82.5 (72.1–92.0) | 92.1 (83.9–98.5) | 88.9 (80.4–95.6) | 9.5 (1.9–18.6) | 6.3 (-3.4–16.7) |
| listenbrainz | B: added in later releases | 74 (32) | 54 | 13.5 (5.2–25.0) | 14.9 (6.2–26.3) | 60.8 (44.4–75.6) | 1.4 (-2.9–6.2) | 47.3 (29.3–63.2) |
| listenbrainz | B: added in later releases, with a place | 20 (14) | – | 50.0 (23.1–80.0) | 55.0 (27.3–84.2) | 70.0 (42.1–94.7) | 5.0 (-11.8–23.8) | 20.0 (-5.9–50.0) |
| wger | A: the half-way release's API supports | 53 (27) | 9 | 69.8 (54.7–83.7) | 73.6 (58.0–87.0) | 73.6 (60.0–85.4) | 3.8 (0.0–8.9) | 3.8 (-10.4–19.3) |
| wger | A: the half-way release's API supports, with a place | 44 (25) | – | 84.1 (73.0–93.5) | 88.6 (77.3–96.6) | 79.5 (65.7–90.4) | 4.5 (0.0–10.8) | -4.5 (-17.1–5.9) |
| wger | B: added in later releases | 97 (45) | 71 | 11.3 (4.0–20.9) | 14.4 (6.6–24.2) | 79.4 (68.7–88.5) | 3.1 (-1.1–7.9) | 68.0 (51.1–81.7) |
| wger | B: added in later releases, with a place | 26 (18) | – | 42.3 (19.0–66.7) | 53.8 (30.4–76.0) | 76.9 (57.1–95.7) | 11.5 (-4.2–30.4) | 34.6 (-3.3–71.4) |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| immich | c1 | 81 | 18 | 63 (39) | 90.5 (82.5–96.9) |
| immich | c2 | 102 | 33 | 69 (43) | 91.3 (84.4–97.1) |
| immich | c3 | 145 | 29 | 116 (69) | 90.5 (84.9–95.6) |
| listenbrainz | c1 | 76 | 13 | 63 (28) | 82.5 (72.1–91.8) |
| listenbrainz | c2 | 105 | 32 | 73 (32) | 91.8 (84.2–98.4) |
| listenbrainz | c3 | 136 | 23 | 113 (47) | 88.5 (82.3–94.1) |
| wger | c1 | 53 | 9 | 44 (25) | 84.1 (73.5–93.2) |
| wger | c2 | 105 | 49 | 56 (32) | 80.4 (68.1–90.5) |
| wger | c3 | 131 | 12 | 119 (54) | 90.8 (84.7–95.8) |

### Stories of the §2.2 set not in the experiment, one reason a story

| reason | immich | listenbrainz | wger |
|---|---|---|---|
| stories in the §2.2 set (apps/<app>/stories.jsonl) | 567 | 340 | 294 |
| offline sync | – | – | 26 |
| only on the user's devices | 20 | 4 | 17 |
| reference data looked up outside the app | 5 | 30 | 1 |
| result lives outside the app | – | 15 | 1 |
| checks cannot judge the end state | 10 | 4 | 6 |
| real files needed on the server | 29 | – | 3 |
| counts of a catalogue the app ships | – | – | 4 |
| relies on many other users' records | – | 7 | – |
| facts table does not give the needed data | – | 5 | – |
| request ambiguous | 3 | 3 | 4 |
| request dropped when written (does not cover its story, or the facts give no data) | 15 | 14 | 7 |
| outside the story limit (not among the first k requests in the driver's order) | 328 | 108 | 75 |
| other | 7 | – | – |
| **stories that remain** | **150** | **150** | **150** |

Grouped by cause instead of by the record each reason is in, these stories belong to "result lives outside the app" too: listenbrainz: 3 of the stories dropped when written are also about a result outside the app (v-2024-07-08.0#5/1, v-2024-07-08.0#8/3, v-2024-07-08.0#8/5); wger: 1 of the stories dropped when written are also about a result outside the app (2.1#11/2).

Inputs: immich aggregate 9e2f23b556; listenbrainz aggregate 15f036fd3c; wger aggregate ecb14215f2; supported_sets 777b3860ef; plan 2593754214

<!-- story_groups:20261129r5:final:end -->

<!-- story_groups:without_load_mismatch:20261129r5:final:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Final (20261129r5), over each app's first 150 requests of the measured plan in the driver's order (analysis.json story_limit), without the stories of the registered analysis without_load_mismatch (results.md §결과를 보기 전에 정한 분석; the paper states these numbers): immich keeps 125 and leaves out 25, listenbrainz keeps 134 and leaves out 16, wger keeps 134 and leaves out 16: immich 125 stories graded in all three conditions, 0 not yet, listenbrainz 134 stories graded in all three conditions, 0 not yet, wger 134 stories graded in all three conditions, 0 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | A: the half-way release's API supports | 64 (39) | 9 | 78.1 (66.1–88.6) | 79.7 (68.1–89.8) | 78.1 (63.5–90.9) | 1.6 (0.0–5.4) | 0.0 (-15.9–14.1) |
| immich | A: the half-way release's API supports, with a place | 55 (35) | – | 90.9 (82.3–98.0) | 92.7 (84.9–98.3) | 83.6 (68.5–96.0) | 1.8 (0.0–6.0) | -7.3 (-22.8–3.9) |
| immich | B: added in later releases | 61 (41) | 48 | 13.1 (5.1–23.3) | 16.4 (7.6–27.8) | 67.2 (52.7–80.0) | 3.3 (0.0–8.6) | 54.1 (36.8–69.0) |
| immich | B: added in later releases, with a place | 13 (13) | – | 61.5 (38.5–84.6) | 76.9 (53.8–100.0) | 69.2 (46.2–92.3) | 15.4 (0.0–38.5) | 7.7 (-23.1–38.5) |
| listenbrainz | A: the half-way release's API supports | 67 (29) | 11 | 68.7 (53.7–82.0) | 76.1 (63.2–88.1) | 80.6 (68.3–90.8) | 7.5 (1.4–16.0) | 11.9 (1.6–22.9) |
| listenbrainz | A: the half-way release's API supports, with a place | 56 (26) | – | 82.1 (69.6–92.7) | 91.1 (82.2–98.2) | 91.1 (82.5–98.1) | 8.9 (1.6–19.7) | 8.9 (-1.7–20.8) |
| listenbrainz | B: added in later releases | 67 (31) | 50 | 13.4 (4.4–25.4) | 13.4 (4.3–25.4) | 62.7 (46.0–78.2) | 0.0 (-4.3–4.6) | 49.3 (30.9–66.2) |
| listenbrainz | B: added in later releases, with a place | 17 (12) | – | 52.9 (25.0–84.6) | 52.9 (23.8–85.7) | 70.6 (40.0–100.0) | 0.0 (-17.6–17.6) | 17.6 (-7.7–47.4) |
| wger | A: the half-way release's API supports | 48 (27) | 4 | 77.1 (63.8–89.1) | 81.2 (68.3–91.8) | 77.1 (63.6–88.5) | 4.2 (0.0–9.5) | 0.0 (-12.5–11.3) |
| wger | A: the half-way release's API supports, with a place | 44 (25) | – | 84.1 (73.2–93.5) | 88.6 (77.8–97.3) | 79.5 (65.7–90.5) | 4.5 (0.0–10.5) | -4.5 (-17.4–5.8) |
| wger | B: added in later releases | 86 (43) | 63 | 12.8 (4.7–23.2) | 15.1 (6.5–25.8) | 82.6 (72.1–91.3) | 2.3 (-2.2–7.1) | 69.8 (51.9–83.9) |
| wger | B: added in later releases, with a place | 23 (17) | – | 47.8 (21.7–73.7) | 56.5 (30.4–81.8) | 78.3 (60.9–95.5) | 8.7 (-8.0–27.8) | 30.4 (-8.0–68.4) |

### Success by condition on the kept stories

| app | stories (features), left out | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 |
|---|---|---|---|---|---|---|---|
| immich | 125 (77), 25 | 46.4 (34.9–57.8) | 48.8 (37.4–60.0) | 72.8 (62.9–81.8) | 2.4 (0.0–5.4) | 24.0 (9.8–37.5) | 26.4 (12.0–39.8) |
| listenbrainz | 134 (56), 16 | 41.0 (28.3–54.0) | 44.8 (31.6–58.0) | 71.6 (60.9–81.5) | 3.7 (0.0–8.6) | 26.9 (15.2–39.2) | 30.6 (18.9–42.9) |
| wger | 134 (60), 16 | 35.8 (24.5–47.7) | 38.8 (27.1–51.1) | 80.6 (71.9–88.1) | 3.0 (0.0–6.6) | 41.8 (26.4–56.9) | 44.8 (29.7–59.2) |

### Stories the bound judges supported or not, and condition 3 on the stories it received

Completed / stories, with the rate in % and its 95% interval.

| app | condition | judged supported | judged unsupported |
|---|---|---|---|
| immich | c1 | 50 / 64, 78.1 (65.8–88.6) | 8 / 61, 13.1 (5.3–23.3) |
| immich | c2 | 56 / 83, 67.5 (54.9–78.6) | 5 / 42, 11.9 (2.8–23.5) |
| immich | c3 | 90 / 121, 74.4 (64.5–83.3) | 1 / 4, 25.0 (0.0–100.0) |
| listenbrainz | c1 | 46 / 67, 68.7 (53.8–82.2) | 9 / 67, 13.4 (4.4–25.0) |
| listenbrainz | c2 | 60 / 95, 63.2 (48.2–77.3) | 0 / 39, 0.0 (0.0–0.0) |
| listenbrainz | c3 | 92 / 123, 74.8 (64.2–84.3) | 4 / 11, 36.4 (0.0–71.4) |
| wger | c1 | 37 / 48, 77.1 (63.6–89.2) | 11 / 86, 12.8 (4.5–23.4) |
| wger | c2 | 44 / 94, 46.8 (32.9–60.7) | 8 / 40, 20.0 (6.1–39.1) |
| wger | c3 | 100 / 116, 86.2 (78.5–92.6) | 8 / 18, 44.4 (23.8–66.7) |

| app | c3 on the stories it received | c3 on the others |
|---|---|---|
| immich | 54 / 66, 81.8 (71.7–90.6) | 37 / 59, 62.7 (48.3–77.8) |
| listenbrainz | 42 / 59, 71.2 (55.6–84.9) | 54 / 75, 72.0 (60.5–82.7) |
| wger | 41 / 45, 91.1 (81.0–98.0) | 67 / 89, 75.3 (64.0–85.5) |

### Failed runs of the kept stories by cause

| app | condition | failed runs | no place | composed | misread | refused | disputed |
|---|---|---|---|---|---|---|---|
| immich | c1 | 67 | 56 | 10 | 1 | 0 | 0 |
| immich | c2 | 64 | 57 | 7 | 0 | 0 | 0 |
| immich | c3 | 34 | 25 | 8 | 1 | 0 | 0 |
| listenbrainz | c1 | 79 | 61 | 12 | 5 | 0 | 1 |
| listenbrainz | c2 | 74 | 63 | 6 | 2 | 0 | 3 |
| listenbrainz | c3 | 38 | 23 | 12 | 1 | 2 | 0 |
| wger | c1 | 86 | 66 | 17 | 2 | 0 | 1 |
| wger | c2 | 82 | 64 | 13 | 0 | 3 | 2 |
| wger | c3 | 26 | 16 | 9 | 1 | 0 | 0 |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| immich | c1 | 64 | 9 | 55 (35) | 90.9 (82.5–98.0) |
| immich | c2 | 83 | 22 | 61 (39) | 91.8 (84.2–98.2) |
| immich | c3 | 121 | 22 | 99 (62) | 90.9 (85.1–96.0) |
| listenbrainz | c1 | 67 | 11 | 56 (26) | 82.1 (70.0–92.3) |
| listenbrainz | c2 | 95 | 29 | 66 (30) | 90.9 (82.7–98.0) |
| listenbrainz | c3 | 123 | 19 | 104 (45) | 88.5 (81.6–94.3) |
| wger | c1 | 48 | 4 | 44 (25) | 84.1 (73.2–93.6) |
| wger | c2 | 94 | 40 | 54 (31) | 81.5 (68.6–91.8) |
| wger | c3 | 116 | 8 | 108 (50) | 92.6 (87.1–97.1) |

Inputs: immich aggregate 9e2f23b556; listenbrainz aggregate 15f036fd3c; wger aggregate ecb14215f2; supported_sets 777b3860ef; plan 2593754214

<!-- story_groups:without_load_mismatch:20261129r5:final:end -->

<!-- story_groups:20261129r4:final:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Final (20261129r4), over each app's first 150 requests of the measured plan in the driver's order (analysis.json story_limit): immich 150 stories graded in all three conditions, 0 not yet, listenbrainz 150 stories graded in all three conditions, 0 not yet, wger 150 stories graded in all three conditions, 0 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | A: the half-way release's API supports | 81 (44) | 18 | 69.1 (56.8–81.0) | 71.6 (59.8–82.9) | 75.3 (63.2–86.1) | 2.5 (0.0–6.4) | 6.2 (-8.9–20.3) |
| immich | A: the half-way release's API supports, with a place | 63 (39) | – | 88.9 (80.4–95.8) | 92.1 (84.9–98.3) | 82.5 (69.2–93.7) | 3.2 (0.0–8.3) | -6.3 (-21.4–6.2) |
| immich | B: added in later releases | 69 (46) | 56 | 5.8 (1.3–12.3) | 14.5 (6.8–23.9) | 65.2 (51.6–77.5) | 8.7 (2.7–16.1) | 59.4 (44.8–72.6) |
| immich | B: added in later releases, with a place | 13 (13) | – | 30.8 (7.7–53.8) | 76.9 (53.8–100.0) | 69.2 (46.2–92.3) | 46.2 (23.1–69.2) | 38.5 (0.0–69.2) |
| listenbrainz | A: the half-way release's API supports | 76 (31) | 13 | 57.9 (42.9–72.9) | 76.3 (63.6–87.7) | 77.6 (66.7–87.0) | 18.4 (6.2–31.9) | 19.7 (6.7–33.3) |
| listenbrainz | A: the half-way release's API supports, with a place | 63 (28) | – | 69.8 (54.2–83.3) | 92.1 (83.9–98.5) | 88.9 (80.4–95.6) | 22.2 (7.7–39.0) | 19.0 (5.0–34.5) |
| listenbrainz | B: added in later releases | 74 (32) | 54 | 12.2 (4.1–23.1) | 14.9 (6.2–26.3) | 60.8 (44.4–75.6) | 2.7 (-2.6–8.5) | 48.6 (30.4–64.6) |
| listenbrainz | B: added in later releases, with a place | 20 (14) | – | 45.0 (19.0–75.0) | 55.0 (27.3–84.2) | 70.0 (42.1–94.7) | 10.0 (-9.5–31.6) | 25.0 (-4.3–55.0) |
| wger | A: the half-way release's API supports | 53 (27) | 9 | 67.9 (51.8–83.3) | 73.6 (58.0–87.0) | 73.6 (60.0–85.4) | 5.7 (0.0–11.7) | 5.7 (-9.1–21.3) |
| wger | A: the half-way release's API supports, with a place | 44 (25) | – | 81.8 (68.1–93.0) | 88.6 (77.3–96.6) | 79.5 (65.7–90.4) | 6.8 (0.0–14.0) | -2.3 (-15.4–9.3) |
| wger | B: added in later releases | 97 (45) | 71 | 11.3 (4.4–20.3) | 14.4 (6.6–24.2) | 79.4 (68.7–88.5) | 3.1 (-1.1–7.9) | 68.0 (51.8–81.2) |
| wger | B: added in later releases, with a place | 26 (18) | – | 42.3 (21.4–64.0) | 53.8 (30.4–76.0) | 76.9 (57.1–95.7) | 11.5 (-4.2–30.0) | 34.6 (0.0–68.2) |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| immich | c1 | 81 | 18 | 63 (39) | 88.9 (80.3–95.7) |
| immich | c2 | 102 | 33 | 69 (43) | 91.3 (84.4–97.1) |
| immich | c3 | 145 | 29 | 116 (69) | 90.5 (84.9–95.6) |
| listenbrainz | c1 | 76 | 13 | 63 (28) | 69.8 (54.1–83.6) |
| listenbrainz | c2 | 105 | 32 | 73 (32) | 91.8 (84.2–98.4) |
| listenbrainz | c3 | 136 | 23 | 113 (47) | 88.5 (82.3–94.1) |
| wger | c1 | 53 | 9 | 44 (25) | 81.8 (68.4–92.7) |
| wger | c2 | 105 | 49 | 56 (32) | 80.4 (68.1–90.5) |
| wger | c3 | 131 | 12 | 119 (54) | 90.8 (84.7–95.8) |

### Stories of the §2.2 set not in the experiment, one reason a story

| reason | immich | listenbrainz | wger |
|---|---|---|---|
| stories in the §2.2 set (apps/<app>/stories.jsonl) | 567 | 340 | 294 |
| offline sync | – | – | 26 |
| only on the user's devices | 20 | 4 | 17 |
| reference data looked up outside the app | 5 | 30 | 1 |
| result lives outside the app | – | 15 | 1 |
| checks cannot judge the end state | 10 | 4 | 6 |
| real files needed on the server | 29 | – | 3 |
| counts of a catalogue the app ships | – | – | 4 |
| relies on many other users' records | – | 7 | – |
| facts table does not give the needed data | – | 5 | – |
| request ambiguous | 3 | 3 | 4 |
| request dropped when written (does not cover its story, or the facts give no data) | 15 | 14 | 7 |
| outside the story limit (not among the first k requests in the driver's order) | 328 | 108 | 75 |
| other | 7 | – | – |
| **stories that remain** | **150** | **150** | **150** |

Grouped by cause instead of by the record each reason is in, these stories belong to "result lives outside the app" too: listenbrainz: 3 of the stories dropped when written are also about a result outside the app (v-2024-07-08.0#5/1, v-2024-07-08.0#8/3, v-2024-07-08.0#8/5); wger: 1 of the stories dropped when written are also about a result outside the app (2.1#11/2).

Inputs: immich aggregate 5c50933cd0; listenbrainz aggregate 822c8e2d98; wger aggregate a2d0504909; supported_sets 777b3860ef; plan 2593754214

<!-- story_groups:20261129r4:final:end -->

<!-- story_groups:without_load_mismatch:20261129r4:final:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Final (20261129r4), over each app's first 150 requests of the measured plan in the driver's order (analysis.json story_limit), without the stories of the registered analysis without_load_mismatch (results.md §결과를 보기 전에 정한 분석; the paper states these numbers): immich keeps 125 and leaves out 25, listenbrainz keeps 134 and leaves out 16, wger keeps 134 and leaves out 16: immich 125 stories graded in all three conditions, 0 not yet, listenbrainz 134 stories graded in all three conditions, 0 not yet, wger 134 stories graded in all three conditions, 0 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | A: the half-way release's API supports | 64 (39) | 9 | 76.6 (63.6–87.9) | 79.7 (68.1–89.8) | 78.1 (63.5–90.9) | 3.1 (0.0–8.3) | 1.6 (-15.1–16.9) |
| immich | A: the half-way release's API supports, with a place | 55 (35) | – | 89.1 (79.6–96.5) | 92.7 (84.9–98.3) | 83.6 (68.5–96.0) | 3.6 (0.0–9.6) | -5.5 (-21.5–7.0) |
| immich | B: added in later releases | 61 (41) | 48 | 6.6 (1.5–14.0) | 16.4 (7.6–27.8) | 67.2 (52.7–80.0) | 9.8 (3.1–18.5) | 60.7 (44.6–75.0) |
| immich | B: added in later releases, with a place | 13 (13) | – | 30.8 (7.7–53.8) | 76.9 (53.8–100.0) | 69.2 (46.2–92.3) | 46.2 (23.1–69.2) | 38.5 (0.0–69.2) |
| listenbrainz | A: the half-way release's API supports | 67 (29) | 11 | 59.7 (42.4–75.3) | 76.1 (63.2–88.1) | 80.6 (68.3–90.8) | 16.4 (4.5–30.2) | 20.9 (7.9–35.3) |
| listenbrainz | A: the half-way release's API supports, with a place | 56 (26) | – | 71.4 (55.3–85.2) | 91.1 (82.2–98.2) | 91.1 (82.5–98.1) | 19.6 (5.4–37.3) | 19.6 (5.6–36.2) |
| listenbrainz | B: added in later releases | 67 (31) | 50 | 13.4 (4.4–25.4) | 13.4 (4.3–25.4) | 62.7 (46.0–78.2) | 0.0 (-4.3–4.6) | 49.3 (30.9–66.2) |
| listenbrainz | B: added in later releases, with a place | 17 (12) | – | 52.9 (25.0–84.6) | 52.9 (23.8–85.7) | 70.6 (40.0–100.0) | 0.0 (-17.6–17.6) | 17.6 (-7.7–47.4) |
| wger | A: the half-way release's API supports | 48 (27) | 4 | 75.0 (59.2–88.6) | 81.2 (68.3–91.8) | 77.1 (63.6–88.5) | 6.2 (0.0–12.2) | 2.1 (-10.9–13.9) |
| wger | A: the half-way release's API supports, with a place | 44 (25) | – | 81.8 (68.4–92.9) | 88.6 (77.8–97.3) | 79.5 (65.7–90.5) | 6.8 (0.0–14.0) | -2.3 (-15.6–8.9) |
| wger | B: added in later releases | 86 (43) | 63 | 12.8 (5.1–22.5) | 15.1 (6.5–25.8) | 82.6 (72.1–91.3) | 2.3 (-2.2–7.2) | 69.8 (52.7–83.2) |
| wger | B: added in later releases, with a place | 23 (17) | – | 47.8 (25.0–72.7) | 56.5 (30.4–81.8) | 78.3 (60.9–95.5) | 8.7 (-8.3–26.3) | 30.4 (-6.9–65.4) |

### Success by condition on the kept stories

| app | stories (features), left out | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 |
|---|---|---|---|---|---|---|---|
| immich | 125 (77), 25 | 42.4 (30.7–54.0) | 48.8 (37.4–60.0) | 72.8 (62.9–81.8) | 6.4 (2.4–11.1) | 24.0 (9.8–37.5) | 30.4 (15.8–44.4) |
| listenbrainz | 134 (56), 16 | 36.6 (24.3–49.6) | 44.8 (31.6–58.0) | 71.6 (60.9–81.5) | 8.2 (1.6–15.7) | 26.9 (15.2–39.2) | 35.1 (23.0–47.4) |
| wger | 134 (60), 16 | 35.1 (23.8–47.0) | 38.8 (27.1–51.1) | 80.6 (71.9–88.1) | 3.7 (0.0–7.6) | 41.8 (26.4–56.9) | 45.5 (31.0–59.7) |

### Stories the bound judges supported or not, and condition 3 on the stories it received

Completed / stories, with the rate in % and its 95% interval.

| app | condition | judged supported | judged unsupported |
|---|---|---|---|
| immich | c1 | 49 / 64, 76.6 (63.5–87.9) | 4 / 61, 6.6 (1.4–14.0) |
| immich | c2 | 56 / 83, 67.5 (54.9–78.6) | 5 / 42, 11.9 (2.8–23.5) |
| immich | c3 | 90 / 121, 74.4 (64.5–83.3) | 1 / 4, 25.0 (0.0–100.0) |
| listenbrainz | c1 | 40 / 67, 59.7 (42.9–75.8) | 9 / 67, 13.4 (4.4–25.0) |
| listenbrainz | c2 | 60 / 95, 63.2 (48.2–77.3) | 0 / 39, 0.0 (0.0–0.0) |
| listenbrainz | c3 | 92 / 123, 74.8 (64.2–84.3) | 4 / 11, 36.4 (0.0–71.4) |
| wger | c1 | 36 / 48, 75.0 (59.2–88.9) | 11 / 86, 12.8 (5.1–22.6) |
| wger | c2 | 44 / 94, 46.8 (32.9–60.7) | 8 / 40, 20.0 (6.1–39.1) |
| wger | c3 | 100 / 116, 86.2 (78.5–92.6) | 8 / 18, 44.4 (23.8–66.7) |

| app | c3 on the stories it received | c3 on the others |
|---|---|---|
| immich | 54 / 66, 81.8 (71.7–90.6) | 37 / 59, 62.7 (48.3–77.8) |
| listenbrainz | 42 / 59, 71.2 (55.6–84.9) | 54 / 75, 72.0 (60.5–82.7) |
| wger | 41 / 45, 91.1 (81.0–98.0) | 67 / 89, 75.3 (64.0–85.5) |

### Failed runs of the kept stories by cause

| app | condition | failed runs | no place | composed | misread | refused | disputed |
|---|---|---|---|---|---|---|---|
| immich | c1 | 72 | 56 | 10 | 1 | 5 | 0 |
| immich | c2 | 64 | 57 | 7 | 0 | 0 | 0 |
| immich | c3 | 34 | 25 | 8 | 1 | 0 | 0 |
| listenbrainz | c1 | 85 | 61 | 17 | 4 | 3 | 0 |
| listenbrainz | c2 | 74 | 63 | 6 | 2 | 0 | 3 |
| listenbrainz | c3 | 38 | 23 | 12 | 1 | 2 | 0 |
| wger | c1 | 87 | 67 | 16 | 3 | 0 | 1 |
| wger | c2 | 82 | 64 | 13 | 0 | 3 | 2 |
| wger | c3 | 26 | 16 | 10 | 0 | 0 | 0 |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| immich | c1 | 64 | 9 | 55 (35) | 89.1 (80.0–96.4) |
| immich | c2 | 83 | 22 | 61 (39) | 91.8 (84.2–98.2) |
| immich | c3 | 121 | 22 | 99 (62) | 90.9 (85.1–96.0) |
| listenbrainz | c1 | 67 | 11 | 56 (26) | 71.4 (55.6–84.9) |
| listenbrainz | c2 | 95 | 29 | 66 (30) | 90.9 (82.7–98.0) |
| listenbrainz | c3 | 123 | 19 | 104 (45) | 88.5 (81.6–94.3) |
| wger | c1 | 48 | 4 | 44 (25) | 81.8 (68.3–93.0) |
| wger | c2 | 94 | 40 | 54 (31) | 81.5 (68.6–91.8) |
| wger | c3 | 116 | 8 | 108 (50) | 92.6 (87.1–97.1) |

Inputs: immich aggregate 5c50933cd0; listenbrainz aggregate 822c8e2d98; wger aggregate a2d0504909; supported_sets 777b3860ef; plan 2593754214

<!-- story_groups:without_load_mismatch:20261129r4:final:end -->

<!-- story_groups:20261129r2:final:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Final (20261129r2), over each app's first 150 requests of the measured plan in the driver's order (analysis.json story_limit): immich 150 stories graded in all three conditions, 0 not yet, listenbrainz 150 stories graded in all three conditions, 0 not yet, wger 150 stories graded in all three conditions, 0 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | A: the half-way release's API supports | 81 (44) | 18 | 69.1 (56.8–81.0) | 72.8 (61.3–84.1) | 76.5 (64.2–87.3) | 3.7 (0.0–8.4) | 7.4 (-7.8–21.6) |
| immich | A: the half-way release's API supports, with a place | 63 (39) | – | 88.9 (80.4–95.8) | 93.7 (87.3–98.5) | 84.1 (70.7–95.0) | 4.8 (0.0–10.9) | -4.8 (-20.3–8.5) |
| immich | B: added in later releases | 69 (46) | 56 | 7.2 (1.5–14.3) | 15.9 (8.0–25.8) | 65.2 (51.6–77.5) | 8.7 (2.7–16.1) | 58.0 (43.8–71.1) |
| immich | B: added in later releases, with a place | 13 (13) | – | 38.5 (15.4–69.2) | 84.6 (61.5–100.0) | 69.2 (46.2–92.3) | 46.2 (23.1–69.2) | 30.8 (0.0–61.5) |
| listenbrainz | A: the half-way release's API supports | 76 (31) | 13 | 59.2 (43.9–74.1) | 76.3 (63.6–87.7) | 78.9 (68.1–88.2) | 17.1 (5.0–30.6) | 19.7 (6.5–33.3) |
| listenbrainz | A: the half-way release's API supports, with a place | 63 (28) | – | 71.4 (55.9–84.8) | 92.1 (83.9–98.5) | 90.5 (82.4–96.9) | 20.6 (6.3–37.3) | 19.0 (4.8–35.0) |
| listenbrainz | B: added in later releases | 74 (32) | 54 | 12.2 (4.1–23.1) | 14.9 (6.2–26.3) | 60.8 (44.4–75.6) | 2.7 (-2.6–8.5) | 48.6 (30.4–64.6) |
| listenbrainz | B: added in later releases, with a place | 20 (14) | – | 45.0 (19.0–75.0) | 55.0 (27.3–84.2) | 70.0 (42.1–94.7) | 10.0 (-9.5–31.6) | 25.0 (-4.3–55.0) |
| wger | A: the half-way release's API supports | 53 (27) | 9 | 69.8 (52.9–85.5) | 77.4 (62.5–89.8) | 75.5 (61.5–87.3) | 7.5 (0.0–16.7) | 5.7 (-9.1–21.3) |
| wger | A: the half-way release's API supports, with a place | 44 (25) | – | 84.1 (70.0–94.9) | 93.2 (83.8–100.0) | 81.8 (67.6–92.5) | 9.1 (0.0–21.3) | -2.3 (-15.4–9.3) |
| wger | B: added in later releases | 97 (45) | 71 | 17.5 (8.3–28.2) | 19.6 (10.1–30.4) | 80.4 (69.4–89.6) | 2.1 (-2.9–7.3) | 62.9 (46.6–77.0) |
| wger | B: added in later releases, with a place | 26 (18) | – | 65.4 (45.0–82.4) | 73.1 (54.5–88.5) | 76.9 (57.1–95.7) | 7.7 (-10.3–27.8) | 11.5 (-14.3–41.7) |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| immich | c1 | 81 | 18 | 63 (39) | 88.9 (80.3–95.7) |
| immich | c2 | 102 | 33 | 69 (43) | 92.8 (86.2–98.5) |
| immich | c3 | 145 | 29 | 116 (69) | 91.4 (85.9–96.4) |
| listenbrainz | c1 | 76 | 13 | 63 (28) | 71.4 (55.8–85.1) |
| listenbrainz | c2 | 105 | 32 | 73 (32) | 91.8 (84.2–98.4) |
| listenbrainz | c3 | 136 | 23 | 113 (47) | 89.4 (83.3–94.7) |
| wger | c1 | 53 | 9 | 44 (25) | 84.1 (70.7–94.9) |
| wger | c2 | 105 | 49 | 56 (32) | 85.7 (75.0–94.0) |
| wger | c3 | 131 | 12 | 119 (54) | 92.4 (86.4–97.1) |

### Stories of the §2.2 set not in the experiment, one reason a story

| reason | immich | listenbrainz | wger |
|---|---|---|---|
| stories in the §2.2 set (apps/<app>/stories.jsonl) | 567 | 340 | 294 |
| offline sync | – | – | 26 |
| only on the user's devices | 20 | 4 | 17 |
| reference data looked up outside the app | 5 | 30 | 1 |
| result lives outside the app | – | 15 | 1 |
| checks cannot judge the end state | 10 | 4 | 6 |
| real files needed on the server | 29 | – | 3 |
| counts of a catalogue the app ships | – | – | 4 |
| relies on many other users' records | – | 7 | – |
| facts table does not give the needed data | – | 5 | – |
| request ambiguous | 3 | 3 | 4 |
| request dropped when written (does not cover its story, or the facts give no data) | 15 | 14 | 7 |
| outside the story limit (not among the first k requests in the driver's order) | 328 | 108 | 75 |
| other | 7 | – | – |
| **stories that remain** | **150** | **150** | **150** |

Grouped by cause instead of by the record each reason is in, these stories belong to "result lives outside the app" too: listenbrainz: 3 of the stories dropped when written are also about a result outside the app (v-2024-07-08.0#5/1, v-2024-07-08.0#8/3, v-2024-07-08.0#8/5); wger: 1 of the stories dropped when written are also about a result outside the app (2.1#11/2).

Inputs: immich aggregate 663b9dcc06; listenbrainz aggregate 5c1986b648; wger aggregate db4b26fe8c; supported_sets 777b3860ef; plan 2593754214

<!-- story_groups:20261129r2:final:end -->

<!-- story_groups:without_load_mismatch:20261129r2:final:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Final (20261129r2), over each app's first 150 requests of the measured plan in the driver's order (analysis.json story_limit), without the stories of the registered analysis without_load_mismatch (results.md §결과를 보기 전에 정한 분석; the paper states these numbers): immich keeps 125 and leaves out 25, listenbrainz keeps 134 and leaves out 16, wger keeps 134 and leaves out 16: immich 125 stories graded in all three conditions, 0 not yet, listenbrainz 134 stories graded in all three conditions, 0 not yet, wger 134 stories graded in all three conditions, 0 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| immich | A: the half-way release's API supports | 64 (39) | 9 | 76.6 (63.6–87.9) | 81.2 (70.0–91.2) | 79.7 (65.1–92.3) | 4.7 (0.0–10.7) | 3.1 (-13.7–18.8) |
| immich | A: the half-way release's API supports, with a place | 55 (35) | – | 89.1 (79.6–96.5) | 94.5 (88.0–100.0) | 85.5 (70.2–96.6) | 5.5 (0.0–12.7) | -3.6 (-20.0–9.8) |
| immich | B: added in later releases | 61 (41) | 48 | 8.2 (1.7–16.4) | 18.0 (8.8–29.6) | 67.2 (52.7–80.0) | 9.8 (3.1–18.5) | 59.0 (43.1–73.0) |
| immich | B: added in later releases, with a place | 13 (13) | – | 38.5 (15.4–61.5) | 84.6 (61.5–100.0) | 69.2 (46.2–92.3) | 46.2 (23.1–69.2) | 30.8 (0.0–61.5) |
| listenbrainz | A: the half-way release's API supports | 67 (29) | 11 | 61.2 (43.8–76.9) | 76.1 (63.2–88.1) | 82.1 (69.8–92.3) | 14.9 (3.1–28.6) | 20.9 (7.9–35.4) |
| listenbrainz | A: the half-way release's API supports, with a place | 56 (26) | – | 73.2 (56.9–86.9) | 91.1 (82.2–98.2) | 92.9 (84.9–98.4) | 17.9 (3.6–35.3) | 19.6 (5.5–36.2) |
| listenbrainz | B: added in later releases | 67 (31) | 50 | 13.4 (4.4–25.4) | 13.4 (4.3–25.4) | 62.7 (46.0–78.2) | 0.0 (-4.3–4.6) | 49.3 (30.9–66.2) |
| listenbrainz | B: added in later releases, with a place | 17 (12) | – | 52.9 (25.0–84.6) | 52.9 (23.8–85.7) | 70.6 (40.0–100.0) | 0.0 (-17.6–17.6) | 17.6 (-7.7–47.4) |
| wger | A: the half-way release's API supports | 48 (27) | 4 | 77.1 (60.9–90.9) | 85.4 (74.5–94.0) | 79.2 (65.7–90.4) | 8.3 (0.0–18.0) | 2.1 (-10.9–13.9) |
| wger | A: the half-way release's API supports, with a place | 44 (25) | – | 84.1 (70.7–94.9) | 93.2 (84.1–100.0) | 81.8 (67.6–92.5) | 9.1 (0.0–20.5) | -2.3 (-15.6–8.9) |
| wger | B: added in later releases | 86 (43) | 63 | 19.8 (9.6–31.3) | 20.9 (10.6–32.5) | 82.6 (72.1–91.3) | 1.2 (-3.7–6.6) | 62.8 (45.5–77.6) |
| wger | B: added in later releases, with a place | 23 (17) | – | 73.9 (52.4–90.9) | 78.3 (57.9–93.1) | 78.3 (60.9–95.5) | 4.3 (-14.3–24.0) | 4.3 (-22.2–35.3) |

### Success by condition on the kept stories

| app | stories (features), left out | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 |
|---|---|---|---|---|---|---|---|
| immich | 125 (77), 25 | 43.2 (31.5–54.5) | 50.4 (39.0–61.6) | 73.6 (63.6–82.6) | 7.2 (2.6–12.6) | 23.2 (8.9–36.5) | 30.4 (16.1–44.1) |
| listenbrainz | 134 (56), 16 | 37.3 (24.8–50.4) | 44.8 (31.6–58.0) | 72.4 (61.6–82.3) | 7.5 (1.4–14.8) | 27.6 (16.0–39.8) | 35.1 (23.0–47.3) |
| wger | 134 (60), 16 | 40.3 (28.8–52.2) | 44.0 (32.1–56.2) | 81.3 (72.6–88.9) | 3.7 (-0.8–8.7) | 37.3 (22.0–52.4) | 41.0 (27.0–55.0) |

### Stories the bound judges supported or not, and condition 3 on the stories it received

Completed / stories, with the rate in % and its 95% interval.

| app | condition | judged supported | judged unsupported |
|---|---|---|---|
| immich | c1 | 49 / 64, 76.6 (63.5–87.9) | 5 / 61, 8.2 (1.7–16.4) |
| immich | c2 | 57 / 83, 68.7 (56.2–79.7) | 6 / 42, 14.3 (4.7–26.3) |
| immich | c3 | 91 / 121, 75.2 (65.3–84.2) | 1 / 4, 25.0 (0.0–100.0) |
| listenbrainz | c1 | 41 / 67, 61.2 (44.2–77.4) | 9 / 67, 13.4 (4.4–25.0) |
| listenbrainz | c2 | 60 / 95, 63.2 (48.2–77.3) | 0 / 39, 0.0 (0.0–0.0) |
| listenbrainz | c3 | 93 / 123, 75.6 (65.0–85.1) | 4 / 11, 36.4 (0.0–71.4) |
| wger | c1 | 37 / 48, 77.1 (60.7–90.9) | 17 / 86, 19.8 (9.6–31.7) |
| wger | c2 | 47 / 94, 50.0 (35.6–64.3) | 12 / 40, 30.0 (12.0–50.0) |
| wger | c3 | 101 / 116, 87.1 (79.4–93.3) | 8 / 18, 44.4 (23.8–66.7) |

| app | c3 on the stories it received | c3 on the others |
|---|---|---|
| immich | 55 / 66, 83.3 (73.5–91.8) | 37 / 59, 62.7 (48.3–77.8) |
| listenbrainz | 42 / 59, 71.2 (55.6–84.9) | 55 / 75, 73.3 (61.7–84.0) |
| wger | 41 / 45, 91.1 (81.0–98.0) | 68 / 89, 76.4 (64.9–86.6) |

### Failed runs of the kept stories by cause

| app | condition | failed runs | no place | composed | misread | refused | disputed |
|---|---|---|---|---|---|---|---|
| immich | c1 | 71 | 56 | 9 | 1 | 5 | 0 |
| immich | c2 | 62 | 57 | 5 | 0 | 0 | 0 |
| immich | c3 | 33 | 25 | 7 | 1 | 0 | 0 |
| listenbrainz | c1 | 84 | 61 | 16 | 4 | 3 | 0 |
| listenbrainz | c2 | 74 | 63 | 6 | 2 | 0 | 3 |
| listenbrainz | c3 | 37 | 23 | 11 | 1 | 2 | 0 |
| wger | c1 | 80 | 66 | 10 | 3 | 0 | 1 |
| wger | c2 | 75 | 63 | 7 | 0 | 3 | 2 |
| wger | c3 | 25 | 15 | 10 | 0 | 0 | 0 |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| immich | c1 | 64 | 9 | 55 (35) | 89.1 (80.0–96.4) |
| immich | c2 | 83 | 22 | 61 (39) | 93.4 (86.4–98.5) |
| immich | c3 | 121 | 22 | 99 (62) | 91.9 (86.3–96.9) |
| listenbrainz | c1 | 67 | 11 | 56 (26) | 73.2 (57.1–86.7) |
| listenbrainz | c2 | 95 | 29 | 66 (30) | 90.9 (82.7–98.0) |
| listenbrainz | c3 | 123 | 19 | 104 (45) | 89.4 (82.8–95.0) |
| wger | c1 | 48 | 4 | 44 (25) | 84.1 (70.5–95.1) |
| wger | c2 | 94 | 40 | 54 (31) | 87.0 (76.1–95.1) |
| wger | c3 | 116 | 8 | 108 (50) | 93.5 (88.2–97.5) |

Inputs: immich aggregate 663b9dcc06; listenbrainz aggregate 5c1986b648; wger aggregate db4b26fe8c; supported_sets 777b3860ef; plan 2593754214

<!-- story_groups:without_load_mismatch:20261129r2:final:end -->

## 모든 story 로 낸 결과

> 사전 등록한 분석: 측정 계획의 모든 story를 같은 방법으로 집계한다. ListenBrainz(258개)와 wger(225개)는 확정했고, Immich(478개)는 추가 실행이 끝나면 넣는다. 표는 `scripts/story_aggregate.py results --all-stories`가 표시 줄 사이에 쓴다. Figure 7의 공통 story 집계는 아래 별도 표에 있다.

<!-- story_aggregate:all_stories:begin (written by scripts/story_aggregate.py results --all-stories; do not edit by hand) -->

Stories: every story of each app's measured plan (the pre-registered analysis; `aggregate --all-stories`): listenbrainz 258, wger 225.

### Story success by condition (mean over stories; 95% interval from the feature bootstrap)

| app | stories (X) | features | c1: API agent | c2: same release, ported | c3: extended, random order | c2 − c1 | c3 − c2 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| listenbrainz | 258 (33) | 63 | 38.0% (27.9–48.5) | 41.9% (31.2–52.6) | 64.3% (54.1–73.7) | 3.9% (0.4–7.7) | 22.5% (12.4–32.9) | 26.4% (16.8–36.0) |
| wger | 225 (1) | 69 | 28.4% (19.6–38.0) | 30.2% (21.2–39.9) | 75.1% (67.1–82.7) | 1.8% (-0.9–4.5) | 44.9% (32.8–56.5) | 46.7% (34.9–58.3) |

### Code-only success (an answer the answer-reading call read counts as a failure)

| app | c1 | c2 | c3 | runs the answer-reading call read (c1, c2, c3) |
|---|---|---|---|---|
| listenbrainz | 38.4% (28.3–48.8) | 41.9% (31.3–52.5) | 64.3% (54.3–73.6) | 1, 5, 2 |
| wger | 30.7% (21.6–40.4) | 32.0% (22.9–41.8) | 74.7% (66.4–82.6) | 4, 5, 3 |

### Against the LLM-judged bound (success on the stories the judgment counts as supported, and on the others)

| app | condition | bound (stories of the set) | success on supported | success on the others |
|---|---|---|---|---|
| listenbrainz | c1 | 128 of 258 | 64.1% (51.4–75.9) | 12.3% (5.3–21.6) (130 stories) |
| listenbrainz | c2 | 179 of 258 | 59.2% (46.8–71.1) | 2.5% (0.0–6.8) (79 stories) |
| listenbrainz | c3 | 234 of 258 | 68.4% (58.5–77.3) | 25.0% (6.5–53.8) (24 stories) |
| wger | c1 | 74 of 225 | 67.6% (54.9–79.2) | 9.3% (4.5–15.0) (151 stories) |
| wger | c2 | 152 of 225 | 39.5% (28.0–51.1) | 11.0% (3.8–20.5) (73 stories) |
| wger | c3 | 199 of 225 | 79.9% (72.3–86.9) | 38.5% (20.0–56.5) (26 stories) |

### Condition 3 on the stories it received (the median order's first N) and on the others

| app | N received | success on received | success on the others |
|---|---|---|---|
| listenbrainz | 116 | 67.2% (55.0–78.4) | 62.0% (50.0–73.2) |
| wger | 90 | 83.3% (73.2–92.0) | 69.6% (59.8–79.3) |

### Failed runs by cause (cause call; `disputed` = the check call did not agree)

| app | condition | failed runs | misread | composed | refused | no_place | disputed | at the run limit |
|---|---|---|---|---|---|---|---|---|
| listenbrainz | c1 | 160 | 6 | 23 | 0 | 130 | 1 | 0 |
| listenbrainz | c2 | 150 | 3 | 11 | 1 | 132 | 3 | 0 |
| listenbrainz | c3 | 92 | 4 | 22 | 8 | 55 | 3 | 0 |
| wger | c1 | 161 | 3 | 23 | 0 | 133 | 2 | 0 |
| wger | c2 | 157 | 1 | 22 | 7 | 124 | 3 | 0 |
| wger | c3 | 56 | 2 | 17 | 0 | 37 | 0 | 0 |

### The analyses decided before any grade (results.md §결과를 보기 전에 정한 분석)

| app | analysis | stories (left out) | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 | code only (c1, c2, c3) |
|---|---|---|---|---|---|---|---|---|---|
| listenbrainz | without the requests that rely on a load mismatch | 230 (28) | 39.6% (28.6–50.9) | 42.2% (30.6–54.0) | 66.5% (55.9–76.7) | 2.6% (-0.4–6.1) | 24.3% (14.3–35.1) | 27.0% (17.4–37.1) | 40.0, 42.2, 66.5 |
| wger | without the requests that rely on a load mismatch | 204 (21) | 31.4% (21.9–41.5) | 32.8% (23.1–43.3) | 77.0% (69.0–84.2) | 1.5% (-1.5–4.3) | 44.1% (31.5–56.3) | 45.6% (33.5–57.4) | 33.8, 34.8, 76.0 |

### Stories left out

| app | trajectory stories | in the experiment | left out | requests excluded | outside the story_limit | by reason |
|---|---|---|---|---|---|---|
| listenbrainz | 340 | 258 | 82 | 68 | – | files only on the user's devices: 1; its check SELECTs cannot be made to judge its end states rightly: 4; its expected result needs data the facts table does not give: 5; its expected result relies on a result worked out over many other users' records: 7; the result is reference data from outside the app that the facts do not hold: 30 |
| wger | 294 | 225 | 69 | 36 | – | files only on the user's devices: 15; its check SELECTs cannot be made to judge its end states rightly: 6; its expected answer counts or lists rows of a catalogue the app ships, which the: 4; the result is reference data from outside the app that the facts do not hold: 1; the result needs real photo or video files on the app's server, or a face recogn: 3 |

Inputs: listenbrainz aggregate over grades 98e8b98bd5/1392d7c880/31be7e9f8f, story_support 8cac59b960, 10000 draws seed 20261127; wger aggregate over grades 0d1f3cd6a4/e50bf4e477/627c363208, story_support 8cac59b960, 10000 draws seed 20261127

<!-- story_aggregate:all_stories:end -->

## 잠정 결과

> 측정이 끝나기 전의 수다(아래 §사전 등록과 변경 기록 의 잠정 채점 줄). 앞 150 개 story 의 표는 `scripts/story_aggregate.py results --provisional`, 모든 story 의 표는 `results --all-stories --provisional` 이 각자의 표시 줄 사이에 쓴다. 아래에 지금 있는 표는 앞 150 개로 정하기 전에 모든 story 로 낸 것이다.

<!-- story_aggregate:provisional:begin (written by scripts/story_aggregate.py results --provisional; do not edit by hand) -->
<!-- story_aggregate:provisional:end -->

<!-- story_aggregate:all_stories:provisional:begin (written by scripts/story_aggregate.py results --all-stories --provisional; do not edit by hand) -->

Provisional (listenbrainz aggregated 20261129, wger aggregated 20261129): only the stories graded in all three conditions; listenbrainz 12 stories not yet, wger 7 stories not yet.

### Story success by condition (mean over stories; 95% interval from the feature bootstrap)

| app | stories (X) | features | c1: API agent | c2: same release, ported | c3: extended, random order | c2 − c1 | c3 − c2 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| listenbrainz | 246 (29) | 63 | 36.2% (26.2–46.5) | 43.5% (32.8–54.2) | 64.2% (54.0–73.7) | 7.3% (2.8–12.3) | 20.7% (11.2–30.7) | 28.0% (18.6–37.9) |
| wger | 218 (1) | 69 | 33.0% (24.0–42.7) | 35.3% (25.8–45.3) | 75.7% (67.4–83.4) | 2.3% (-1.3–6.5) | 40.4% (27.7–52.9) | 42.7% (30.6–54.5) |

### Code-only success (an answer the answer-reading call read counts as a failure)

| app | c1 | c2 | c3 | runs the answer-reading call read (c1, c2, c3) |
|---|---|---|---|---|
| listenbrainz | 35.8% (26.0–45.9) | 43.1% (32.5–53.8) | 63.8% (53.7–73.2) | 2, 5, 2 |
| wger | 32.1% (23.1–41.8) | 34.9% (25.4–44.8) | 74.8% (66.4–82.7) | 6, 6, 5 |

### Against the LLM-judged bound (success on the stories the judgment counts as supported, and on the others)

| app | condition | bound (stories of the set) | success on supported | success on the others |
|---|---|---|---|---|
| listenbrainz | c1 | 123 of 246 | 58.5% (45.9–70.9) | 13.8% (6.6–23.3) (123 stories) |
| listenbrainz | c2 | 170 of 246 | 61.2% (49.0–72.9) | 3.9% (0.0–9.0) (76 stories) |
| listenbrainz | c3 | 225 of 246 | 68.4% (58.6–77.4) | 19.0% (3.7–46.2) (21 stories) |
| wger | c1 | 72 of 218 | 66.7% (53.3–78.8) | 16.4% (9.2–24.7) (146 stories) |
| wger | c2 | 148 of 218 | 41.2% (29.3–53.3) | 22.9% (11.4–36.4) (70 stories) |
| wger | c3 | 193 of 218 | 80.3% (72.4–87.6) | 40.0% (21.1–58.3) (25 stories) |

### Condition 3 on the stories it received (the median order's first N) and on the others

| app | N received | success on received | success on the others |
|---|---|---|---|
| listenbrainz | 111 | 64.0% (51.4–75.6) | 64.4% (52.3–75.7) |
| wger | 86 | 82.6% (72.2–91.6) | 71.2% (61.1–81.0) |

### Failed runs by cause (cause call; `disputed` = the check call did not agree)

| app | condition | failed runs | misread | composed | refused | no_place | disputed |
|---|---|---|---|---|---|---|---|
| listenbrainz | c1 | 157 | 5 | 29 | 4 | 118 | 1 |
| listenbrainz | c2 | 139 | 3 | 11 | 1 | 121 | 3 |
| listenbrainz | c3 | 88 | 2 | 27 | 7 | 50 | 2 |
| wger | c1 | 146 | 4 | 23 | 0 | 118 | 1 |
| wger | c2 | 141 | 2 | 20 | 9 | 108 | 2 |
| wger | c3 | 53 | 2 | 25 | 0 | 26 | 0 |

### The analyses decided before any grade (results.md §결과를 보기 전에 정한 분석)

| app | analysis | stories (left out) | c1 | c2 | c3 | c2 − c1 | c3 − c2 | c3 − c1 | code only (c1, c2, c3) |
|---|---|---|---|---|---|---|---|---|---|
| listenbrainz | without the requests that rely on a load mismatch | 219 (27) | 38.4% (27.7–49.5) | 43.8% (32.5–55.7) | 66.7% (56.2–76.9) | 5.5% (1.3–10.1) | 22.8% (13.4–33.2) | 28.3% (18.6–38.5) | 37.9, 43.4, 66.2 |
| wger | without the requests that rely on a load mismatch | 198 (20) | 36.4% (26.7–46.4) | 38.4% (28.3–48.7) | 77.3% (69.2–84.5) | 2.0% (-1.9–6.5) | 38.9% (25.7–51.7) | 40.9% (28.6–53.1) | 35.4, 37.9, 76.3 |

### Stories left out

| app | trajectory stories | in the experiment | left out | requests excluded | by reason |
|---|---|---|---|---|---|
| listenbrainz | 340 | 246 | 82 | 68 | files only on the user's devices: 1; its check SELECTs cannot be made to judge its end states rightly: 4; its expected result needs data the facts table does not give: 5; its expected result relies on a result worked out over many other users' records: 7; the result is reference data from outside the app that the facts do not hold: 30 |
| wger | 294 | 218 | 69 | 36 | files only on the user's devices: 15; its check SELECTs cannot be made to judge its end states rightly: 6; its expected answer counts or lists rows of a catalogue the app ships, which the: 4; the result is reference data from outside the app that the facts do not hold: 1; the result needs real photo or video files on the app's server, or a face recogn: 3 |

Inputs: listenbrainz aggregate over grades 08591ced9f/4b6e86c7ec/e8c6d700d3, story_support 8cac59b960, 10000 draws seed 20261127; wger aggregate over grades 2ec2035f95/6e7d4ba0c0/d50594d93d, story_support 8cac59b960, 10000 draws seed 20261127

<!-- story_aggregate:all_stories:provisional:end -->

<!-- story_groups:all_stories:provisional:begin (written by scripts/story_groups.py results; do not edit by hand) -->

Provisional (20261129): wger 218 stories graded in all three conditions, 7 not yet, listenbrainz 246 stories graded in all three conditions, 12 not yet. Group A: the stories inputs/supported_sets.json counts as supported for condition 1 (the half-way release's API); group B: the others. "No place": the request's row in the c1/c2 check file has no SELECT. Rates in % with the 95% interval of the feature bootstrap (story_aggregate.bootstrap), every condition on the same stories.

### Success by story group

| app | group | stories (features) | no place at the half-way release | c1 | c2 | c3 | c2 − c1 | c3 − c1 |
|---|---|---|---|---|---|---|---|---|
| wger | A: the half-way release's API supports | 72 (31) | 11 | 66.7 (53.4–78.6) | 69.4 (56.7–80.9) | 70.8 (57.7–82.5) | 2.8 (-4.5–10.9) | 4.2 (-7.0–15.7) |
| wger | A: the half-way release's API supports, with a place | 61 (28) | – | 78.7 (66.7–88.9) | 82.0 (71.4–91.2) | 77.0 (64.2–87.5) | 3.3 (-5.4–13.4) | -1.6 (-13.5–8.8) |
| wger | B: added in later releases | 146 (55) | 108 | 16.4 (9.4–24.8) | 18.5 (10.8–27.6) | 78.1 (68.2–86.7) | 2.1 (-1.4–5.8) | 61.6 (48.5–73.2) |
| wger | B: added in later releases, with a place | 38 (26) | – | 63.2 (45.9–77.3) | 71.1 (54.5–84.6) | 78.9 (63.9–92.7) | 7.9 (-5.4–21.6) | 15.8 (-2.5–36.7) |
| listenbrainz | A: the half-way release's API supports | 123 (33) | 25 | 58.5 (46.0–71.1) | 72.4 (60.1–83.8) | 77.2 (65.5–87.0) | 13.8 (5.3–22.8) | 18.7 (7.3–28.9) |
| listenbrainz | A: the half-way release's API supports, with a place | 98 (30) | – | 73.5 (61.9–84.4) | 90.8 (83.5–96.9) | 89.8 (81.3–96.0) | 17.3 (6.7–28.6) | 16.3 (3.0–28.7) |
| listenbrainz | B: added in later releases | 123 (36) | 93 | 13.8 (6.8–23.5) | 14.6 (7.8–23.8) | 51.2 (36.6–65.4) | 0.8 (-2.7–4.3) | 37.4 (22.1–52.0) |
| listenbrainz | B: added in later releases, with a place | 30 (21) | – | 56.7 (33.3–79.4) | 60.0 (37.8–82.6) | 70.0 (46.9–90.6) | 3.3 (-10.7–19.4) | 13.3 (-6.2–34.6) |

### The judged-supported stories of each condition

Each condition's own set in inputs/supported_sets.json (c1: api, c2: same, c3: random); "no place" by that condition's check file (c1 and c2 share theirs).

| app | condition | judged supported | no place | with a place (features) | success on those with a place |
|---|---|---|---|---|---|
| wger | c1 | 72 | 11 | 61 (28) | 78.7 (66.7–88.9) |
| wger | c2 | 148 | 69 | 79 (36) | 77.2 (65.8–87.2) |
| wger | c3 | 193 | 18 | 175 (60) | 88.6 (82.2–94.0) |
| listenbrainz | c1 | 123 | 25 | 98 (30) | 73.5 (61.7–84.2) |
| listenbrainz | c2 | 170 | 55 | 115 (36) | 90.4 (83.8–95.9) |
| listenbrainz | c3 | 225 | 43 | 182 (52) | 84.6 (77.5–90.8) |

### Stories of the §2.2 set not in the experiment, one reason a story

| reason | wger | listenbrainz |
|---|---|---|
| stories in the §2.2 set (apps/<app>/stories.jsonl) | 294 | 340 |
| offline sync | 26 | – |
| only on the user's devices | 17 | 4 |
| reference data looked up outside the app | 1 | 30 |
| result lives outside the app | 1 | 15 |
| checks cannot judge the end state | 6 | 4 |
| real files needed on the server | 3 | – |
| counts of a catalogue the app ships | 4 | – |
| relies on many other users' records | – | 7 |
| facts table does not give the needed data | – | 5 |
| request ambiguous | 4 | 3 |
| request dropped when written (does not cover its story, or the facts give no data) | 7 | 14 |
| **stories that remain** | **225** | **258** |

Grouped by cause instead of by the record each reason is in, these stories belong to "result lives outside the app" too: wger: 1 of the stories dropped when written are also about a result outside the app (2.1#11/2); listenbrainz: 3 of the stories dropped when written are also about a result outside the app (v-2024-07-08.0#5/1, v-2024-07-08.0#8/3, v-2024-07-08.0#8/5).

Inputs: wger aggregate dd0407ef5e; listenbrainz aggregate f86a4085c8; supported_sets 777b3860ef; plan 5b7cc08643

<!-- story_groups:all_stories:provisional:end -->
## 실행 전의 준비

출력은 casablanca 의 `story_success/<앱>/` 이다: 넣은 결과는 `<조건>/start/start.json`(조건 1 은 `same_rows.json` 도), 뺀 요청은 `requests/left_out.jsonl`, 확인 SELECT 의 손 결정과 다시 가른 끝 상태는 `checks.<c12|c3>/decisions.jsonl`·`rejudged.jsonl`.

### 넣기 단계를 고쳐 모든 조건을 다시 넣음

- **찾은 결함 둘** (ListenBrainz 의 첫 넣기, 2026-11-28). 조건 2 의 넣는 코드는 사실의 표가 음반을 적지 않은 곡의 곡 목록 row(`public.mbid_mapping_metadata`, 음반 column 이 NOT NULL)를 넣다 거절되자 그 오류를 붙잡아 넘겼다. 그래서 재생 목록이 가리키는 곡 350 개 모두와 좋아요 표시가 가리키는 곡 419 개 가운데 418 개에 곡 목록 row 가 없었고, 넣은 결과 대조 호출은 그 표를 보지 않아 세 번 모두 통과했다. 조건 3 의 넣는 코드는 앱이 읽을 때마다 듣기 기록에서 셈하는 통계와 연간 결산(F003–F007, F127–F137, F184)을 "셈하니 넣을 것이 없다"며 하나도 넣지 않았고(그 사용자의 듣기 기록 70개, 조건 2 는 40,318개), 대조 호출도 그렇다고 보았다. 그 사실에 기대는 요청은 39 개다.
- **절차에 더한 것** (원칙 3, README §초기 상태). 넣는 지시문과 대조 지시문에 두 줄을 더했다: 앱이 읽을 때 셈하는 결과는 그 값을 셈해 내는 row 로 넣는다, 앱이 거절한 쓰기는 붙잡아 넘기지 않는다. 넣는 코드가 앱의 interface 에서 난 오류를 붙잡아 넘기면 코드를 쓴 호출에게 되돌린다(`swallowed`). 앱마다 정한 검사 query 가 찾은 것도 고칠 거리가 된다(ListenBrainz: 곡을 가리키는 row 마다 곡 목록의 row). 많은 다른 사용자의 기록에서 셈한 결과에 기대는 요청은 뺀다(README §사실의 표·요청·기대 결과; ListenBrainz 7개).
- **다시 한 것** (원칙 6·9). 넣는 단계의 지시문을 고쳤으므로 모든 조건의 넣기를 처음부터 다시 하고, 그 뒤 단계(얼린 초기 상태, 조건 1 의 template, 확인 SELECT)도 다시 만든다. 첫 넣기의 기록은 `<조건>/insert.before-20261128a`·`start.before-20261128a` 에 남겼다. 첫 확인 SELECT 에서 나온 결정(확인이 끝 상태를 가르지 못해 뺀 wger 4 요청)은 되돌려(`requests/left_out.dropped.jsonl`) 새 확인 SELECT 가 다시 정한다. 첫 초기 상태로 돈 wger 측정(tag e1wger)은 쓰지 않는다.
- **같이 고친 것**. ListenBrainz 의 두 배포는 그 사용자를 `listener` 로 만들어, 사실의 표의 `mirakowal` 과 달랐다(README §초기 상태 의 그 사용자의 계정). 조건 1 의 pool 이 그 사용자의 token 을 환경의 이름으로 찾았으므로, 사실의 표대로 이름이 붙은 초기 상태에서는 조건 1 의 실행이 시작하지 못했다(wger 는 e1wger 측정에서 드러남). 이제는 계정으로 찾는다(`harness/pools.py`).

### wger

- **초기 상태** (사실의 표 360줄, 다시 넣은 것). 조건 2(`ss_wger_c2_start`): 자리가 없어 건너뛴 사실 258, 남은 어긋남 1(F066: 이름 column 이 비어 있음), 그것에 기대는 요청 9. 대조 호출이 통과시킨 넣기 잘못이 확인 SELECT 를 쓸 때 둘 더 드러났다: 계획이 금요일에 보이는 Saturday Conditioning 과 토요일에 보이는 Lower B 를 그 사용자가 실제로 하는 요일에 두었고(F156·F157 을 자리가 없다며 건너뜀; U1-005), 2000 g 으로 잘못 적은 식단 기록(F316)을 자리가 없다며 건너뛰었다(U1-162·U1-166). 조건 1: 조건 2 의 row 를 그대로 담는다(64 표, row 99,325, 다른 row 0). 조건 3(`ss_wger_c3_start`): 건너뛴 사실 101(자리 없음 100), 남은 어긋남 4(F065: 새해 첫 운동 트로피 row 없음; F066: 이름 column 이 비어 있음; F130·F180: 대조 호출이 틀렸다고 본 운동의 저작자와 세트 수), 그것에 기대는 요청 17. 조건 3 에서도 확인 SELECT 를 쓸 때 둘이 더 드러났다: 2000 g 기록을 실제로 먹은 200 g 으로 넣었고(U1-162·U1-168), 로잉 머신 쉬는 시간의 30 초 바닥을 넣지 않았다(U1-216).
- **뺀 요청**: 요청 252 가운데 27 을 README 의 규칙으로 뺐다(남은 요청 225). 기기에만 있는 것 14: 휴대폰에만 있는 사진을 올리는 U1-045·U1-046·U1-121·U1-136, 보내지 않은 초안의 글이 있어야 하는 U1-261–U1-269, 휴대폰에서 만들고 올리지 않은 세트를 세는 U1-074. 앱이 갖고 나오는 목록을 세는 요청 4(U1-031·U1-054·U1-090·U1-091): 조건 1·2 는 wger 2.0 이 갖고 나오는 목록을, 조건 3 은 1.0 의 목록을 담아 기대 답 하나로 채점할 수 없다. 실제 파일이 있어야 하는 요청 3(U1-107 영상의 길이, U1-108 영상의 형식과 크기, U1-178 그림의 썸네일). 확인이 끝 상태를 가르지 못한 요청 6: U1-072(조건 1·2), U1-028·U1-071·U1-206·U1-209·U1-214(조건 3). 그 전에 뺀 2(U1-157 기기, U1-023 바깥 참고 데이터)와 함께 `requests/left_out.jsonl` 의 29 row 다.
- **확인 SELECT** (요청 225). 조건 1·2: 바꾸는 요청 22 에 확인 SELECT 가 있고, 125 는 자리가 없다(정답 SQL 쓰기 호출 둘이 모두 자리를 찾지 못한 120, 손으로 정한 5: 조건 2 가 건너뛴 사실에 기대는 U1-005·U1-162·U1-166·U1-203·U1-213). 조건 3: 75 에 확인 SELECT 가 있고 28 은 자리가 없다(두 호출 24, 손으로 4: U1-039 는 F037 을 담지 못함, U1-162·U1-168·U1-216 은 위의 넣기 잘못). 나머지는 답으로 채점하는 묻는 요청과 앱 밖의 일만 하는 요청이다. 확인 시험에서 두 호출이 갈린 끝 상태는 agent 가 꼬리표를 달았다: 조건 1·2 는 요청 5, 조건 3 은 12. 그 꼬리표대로 확인이 가르지 못한 것은 조건 3 의 U1-028·U1-165 였고, U1-165 는 다시 쓴 확인이 모두 바르게 갈랐으며(시간대) U1-028 은 다시 써도 가르지 못해 뺐다. 해냈지만 요청이 말하지 않은 데이터를 바꿔 실패로 갈린 끝 상태(README §채점, §타당성 위협)는 조건 1·2 에 0, 조건 3 에 5(요청 4: U1-035·U1-113·U1-158·U1-196)이다.

### Immich

- **넣기 고침 횟수** (2026-11-28; 조정자 승인): Immich 의 넣는 코드는 고침을 최대 5번 한다(`scripts/initial_state.py insert --fixes 5`). wger 는 2번이다(ListenBrainz 는 그 절). 이유: 2번 고친 뒤에도 코드 오류가 남았다(사람 row 를 아예 만들지 못한 `KeyError`, 정렬 구문 오류 두 곳). Immich 안에서는 조건 1·2(같은 row)와 나중의 조건 3 모두 같은 5번을 쓴다.
- **ML 서비스는 미리 올려 두어도 첫 호출이 느리다** (2026-11-28 측정): 환경이 CLIP 을 미리 올리게 설정했는데도 `immich_encode_text` 의 첫 호출이 52 초 걸렸고 그 뒤는 0.6 초였다. 측정 단계는 Immich 실행 전에 서비스를 데운다.
- **초기 상태, 조건 1·2** (사실의 표 224줄; 넣는 코드 6번째 시도, 고침 4번). 자리가 없어 건너뛴 사실 101, 넣을 것이 없는 사실 23, 남은 어긋남 2, 그것에 기대는 요청 11. 남은 어긋남: F178(Priya 의 "Shah family Diwali 2025" 앨범과 비밀번호 링크가 없음; 코드는 건너뛰지 않았다), F219(Dana 의 iPhone 세션이 마지막으로 쓰인 때가 2026-10-19 08:12 가 아니라 가입 때로 남음). 기대는 요청: U1-037·U1-099·U1-100·U1-128·U1-330·U1-373·U1-374·U1-375·U1-379·U1-380·U1-381. 대조 호출이 보지 못하는 것을 찾는 검사 query(Dana 의 이름 있는 사람마다의 사진 수, 이름 없는 사람의 사진 수, 숨긴 사람 23, 얼굴 벡터, 설명 있는 사진의 검색 embedding, exif 도시)는 남은 문제 0 이다. 조건 1: 조건 2 의 row 를 그대로 담는다(30 표, row 292,229, 다른 row 0; 포트에만 있는 표 `jobs` 825, `job_queues` 0).
- **확인 SELECT 를 쓸 때 드러난 넣기 잘못, 조건 1·2**: 넣은 결과 대조 호출이 통과시켰지만 요청의 정답 변경이 시작 상태와 기대 결과가 다르다고 보인 사실이 8개다. 넣는 코드가 넣을 것이 없다며 건너뛴 F189(원본 IMG_7811 이 든 앨범 셋), F113(IMG_7790 에서 Owen 으로 잘못 묶인 Lily 의 얼굴), F222(새로 고른 얼굴 사진들), F150(DSCF3012 가 2026-09-20 22:14 로 보임), F091(IMG_6101–IMG_6106 의 스택), 그리고 다르게 넣은 F039(Owen 아래 Lily 얼굴이 있는 2021 년 6 월 해변 사진이 18 장이 아님), F174(10 월 1–11 일의 정리 안 된 사진 135 장 가운데 정원 사진 17 장을 가릴 것이 없음), F094(Alvarez Family Reunion 2026 앨범의 파일 크기 합이 6.3 GB 가 아니라 약 2 GB). 그것에 기대는 요청 18 개는 조건 1·2 에서 자리가 없는 것으로 정했다(아래 확인 SELECT). 위 §결과를 보기 전에 정한 분석 의 넣기 어긋남에 기대는 요청에 이 18 개도 든다.
- **서버의 잠금 공간이 모자라 정답 변경이 실패했다** (2026-11-28): 확인 SELECT 를 16 개가 함께 쓰는 동안, 옮긴 앱의 serializable transaction 이 3만 7천 개의 사진과 얼굴을 읽는 정답 변경이 PostgreSQL 의 predicate lock 공간 부족("out of shared memory")으로 실패했고, 정답 SQL 쓰기 호출은 그 오류를 피하려 statement 를 여러 transaction 으로 쪼개거나 끝내 쓰지 못했다(요청 31). 서버 탓의 실패이므로 Immich 의 두 PostgreSQL 에 `max_pred_locks_per_transaction` 을 64 에서 1024 로 올리고(`immich_env.db_flags`; 돌던 서버는 같은 값을 설정하고 다시 시작) 그 요청들의 확인 SELECT 를 다시 썼다(이전 기록은 `checks.c12/review.predicate-locks-20261128.jsonl`). 다시 쓴 31 개 가운데 20 개가 확인 SELECT 를 얻었고 1 개는 두 호출이 자리를 찾지 못했다. 측정 때 조건 2·3 의 실행도 함께 돌므로 같은 실패를 막는다. ListenBrainz 와 wger 의 PostgreSQL 은 바꾸지 않았다.
- **확인 SELECT, 조건 1·2** (요청 478, 조건 3 의 확인 뒤 다시 모음): 확인 SELECT 가 있는 바꾸는 요청 148, 자리가 없는 것 232(정답 SQL 쓰기 호출 둘이 모두 자리를 찾지 못한 181, 손으로 정한 51). 아래 수는 요청 485 일 때의 것이고, 그 뒤 조건 3 의 확인에서 뺀 요청 일곱이 빠졌다. 손으로 정한 것: 1.105.1 에 자리가 없다며 넣는 코드가 건너뛰고 대조 호출이 그렇다고 본 사실에 기대는 35(중복 의심 묶음 15, 숨긴 사진 4, 메모리 휴지통과 생일·기념일 메모리 7, 얼굴 인식 묶음 3, 알림·사진의 글자·기기 동기화 3, 별점·다운로드 묶음 크기 설정·스택 이름 3)와 위 넣기 잘못에 기대는 18. 두 호출이 갈린 끝 상태는 agent 가 꼬리표를 달았고(요청 24 의 끝 상태 32), 모두 확인이 그 꼬리표대로 갈랐다. 그 가운데 15 개는 끝 상태를 쓴 호출의 statement 가 아무것도 바꾸지 못한 끝 상태였다(꼬리표: 해내지 못함). 확인을 만들 수 없던 여섯은 아래 뺀 요청에 있다. 묻는 요청 U1-388 도 정답 SELECT 가 서지 않았지만, 묻는 요청은 답으로 채점하므로 row 가 없어도 된다.
- **뺀 요청, Immich** (2026-11-28 추가): 앱이 서버의 사진·영상에서 만드는 파일(썸네일, 영상의 변환본, RAW 의 큰 JPEG)이 있어야 결과가 정해지는 U1-460·U1-462·U1-463·U1-465·U1-467(실제 파일 규칙), 다시 쓴 확인도 끝 상태를 잘못 가른 U1-088(확인 규칙). 같은 확인 규칙으로 조건 1·2 의 확인을 만들 수 없던 여섯도 세 조건 모두에서 뺐다(조정자 결정 2026-11-28): 시작 상태에 데이터가 있는데도(질의로 확인) 정답 변경을 두 번 써도 기대 결과가 나오지 않은 U1-131(보험용 집 물건 사진 48 장과 차 사고 사진 14 장 보관: 한 장 더 보관하고 차 사진은 찾지 못함), U1-150(빨간 재킷 남자 숨기기: 바뀌지 않음), U1-172(NAS Archive 의 가져올 폴더와 건너뛸 규칙: 도는 statement 없음), U1-276(휴지통 비우기: 동기화 오류로 들어간 9 월 사진 120 장을 31 장으로 셈), U1-348(빨간 재킷 남자를 사람 목록에서 빼기: 처음부터 목록에 없다고 셈), 그리고 끝 상태 꼬리표 호출의 프롬프트가 매번 너무 길었던 U1-173(Test Library 와 그 사진 40 장 지우기). 조건 3 의 확인에서 더 뺀 일곱(2026-11-29): 실제 파일 규칙의 U1-330(새 얼굴 사진의 썸네일을 기기에 보이기), U1-426(자른 사진에서 글자를 다시 읽기), U1-454(XMP sidecar 를 다른 파일로 옮기기) — 조건 3 의 확인 시험에서 그 일을 하는 앱의 task 가 파일이 없어 실패했다; 기기 규칙의 U1-299(컴퓨터의 Downloads 폴더 올리기); 확인 규칙의 U1-203(다시 쓴 확인도 서지 않음), U1-240(손 꼬리표의 끝 상태를 다시 쓴 확인도 잘못 가름), U1-252(사람 넷을 합치는 정답 변경을 두 번 써도 사진 수가 기대 결과와 다름, 위 여섯과 같은 조정자 결정).
- **초기 상태, 조건 3** (사실의 표 224줄; 넣는 코드 6번째 시도, 고침 5번, `--fixes 5`): 자리가 없어 건너뛴 사실 62, 넣을 것이 없는 사실 22, 남은 어긋남 1(F208: Dana 의 tag 가 22 가 아니라 24). 검사 query 는 조건 2 와 같은 것을 조건 3 의 표에 맞춰 쓴 것이고(`pgapp.IMMICH_C3_INTEGRITY`; 조건 3 에는 smart search 가 없어 검색 embedding 검사는 없다) 남은 문제 0 이다. 배포가 시험용으로 만든 계정 셋(user2–user4)은 넣기 전에 지웠다. **얼리기**: 사진을 더하는 쓰기마다 앱이 업로드 뒤 처리를 queue 에 넣어(`assets.T2`·`assets.T5`·`assets.T6`), 넣은 상태에 기다리는 task 약 18만 4천 개, 열린 화면에 보낼 알림 1만 7,799 개, workflow 실행 2만 2,945 개가 있었다. 얼리기의 한 번 처리로는 끝나지 않아 아무것도 하지 않은 실행도 끝 상태가 달라졌고, 처리한 workflow 실행 약 800 개는 사실의 표가 주는 것보다 많은 사진을 숨기고 꼬리표와 즐겨찾기를 달았다. 조정자 결정(2026-11-28)으로 사실을 넣는 쓰기가 남긴 이 처리는 얼리기 전에 앱의 쓰기로 끝난 것으로 둔다(README §초기 상태 의 사실을 넣는 쓰기가 남긴 업로드 처리; row 22만 4,479 개): task 와 얼굴 썸네일은 끝남, 알림은 보냄. workflow 실행은 끝난 것으로 두지 않고 지웠다: 사실의 표가 실행 기록 자체를 주어(Home Assistant 실행 1,240 번 등) 사실의 row 로 들어가 있고, 끝난 것으로 두면 그 기록이 늘어난다(agent 판단, 조정자 결정의 글자와 다르다). 그 뒤 한 번 처리한 row 33 개로 얼렸고(`ss_immich_c3_start`), 그 사본을 다시 처리하면 바뀌는 row 가 0 이다. 넣기 어긋남(F208)에 기대는 요청 43(넣은 결과의 `facts_left`). 매니페스트 `immich/c3/frozen/manifest.json`.
- **확인 SELECT, 조건 3** (요청 478, 2026-11-29): 확인 SELECT 가 있는 바꾸는 요청 237, 자리가 없는 것 111(정답 SQL 쓰기 호출 둘이 모두 자리를 찾지 못한 56, 손으로 정한 55). 손으로 정한 것: 1.6.0 을 넓힌 앱에 자리가 없다며 넣는 코드가 건너뛰고 대조 호출이 그렇다고 본 사실에 기대는 것(workflow 의 plugin 단계, 기기의 세션과 동기화 표시, 저장 공간 한도, 별점, 중복 사진 추천, 2도 회전, Sofia 의 사람 기능 설정 등)과, 확인 SELECT 를 쓸 때 드러난 넣기 잘못에 기대는 것: F208(tag 24 개), F039(Owen 아래 Lily 얼굴인 해변 사진이 18 장이 아님), F149(일본 여행 9 월 25–27 일 사진 96 장 가운데 38 장, 링크의 사진 206 장), F145(Jess Moreno 의 촬영분을 넣지 않음), F221(IMG_8120 오른쪽 끝 얼굴이 Ruth 아래), F222(새로 고른 얼굴 사진), F213·F214(Ruth 의 보관·숨긴 사진 3 장이 없음), F091(스프링클러 스택), F211(옆으로 누운 스캔과 뒤집힌 셀카), F106(Sam 의 40 살 계획 스크린샷 9 장을 가릴 것이 없음), F186(하와이 사진 14 장), 그리고 IMG_7015 의 동상 얼굴. 두 호출이 갈린 끝 상태는 agent 가 꼬리표를 달았고(요청 38), U1-240 을 뺀 모두 확인이 그 꼬리표대로 갈랐다. 여러 쪽을 한 번에 다시 쓴 U1-243·U1-346 은 다시 써서 확인을 얻었다.
- **꼬리표 호출의 프롬프트가 모델의 한계를 넘었다** (조건 3, 2026-11-29): U1-277·U1-278(휴지통을 영구히 비우기)과 U1-532·U1-558(Home Assistant workflow 의 실행 기록 지우기)은 끝 상태를 꼬리표 다는 호출에서 매번 "Prompt is too long" 으로 실패했다. 남겨 둔 프롬프트를 읽어 보니 그 호출의 system 은 94 자였고 프롬프트가 1.79 MB 였다: 끝 상태마다 바뀐 row 를 모두 적는 `checks.change_text` 가 지운 실행 1,240 개를 column 전부와 함께 적어, 끝 상태 넷이 각각 약 45만 자였다(CLI 의 오류 문구는 그 가운데 일부를 첨부로 셌다). 고친 것(`checks.shortened`, 커밋 0ec3af4b): 전부를 담은 프롬프트가 모델에 들어가지 않을 때만, 20 개가 넘는 row 목록을 그 수와 처음·끝 10 개로 줄여 다시 묻는다. 들어가는 요청은 이전과 같은 프롬프트를 받는다. 다시 돌린 넷 모두 확인 SELECT 를 얻었다(U1-277·U1-532·U1-558 은 줄인 프롬프트로, U1-278 은 이번 끝 상태가 들어가 전부로).
- **확인 SELECT 하나가 오래 돈다**: U1-295(RAW 와 JPEG 짝마다 스택) 의 확인 SELECT 는 조건 3 의 시작 상태에서 한 번 도는 데 약 11 분이 걸린다(stacks 와 assets 를 잇는 상관 subquery). 측정에서 그 요청의 실행 하나를 채점할 때도 그만큼 걸린다.

### ListenBrainz

- **넣기 고침 횟수** (2026-11-28): 조건 3 은 고침 2번(wger 와 같다), 조건 1·2 는 최대 5번(Immich 와 같다, `insert --fixes 5`)이다. 이유: 조건 2 는 곡 목록과 듣기 합계의 검사 query 가 넣기 단계에 들어간 뒤 처음 넣었고, 첫 시도가 대조에서 2 row, 검사 query 에서 6 문제를 남겨 2번 안에 다 고친다는 근거가 없었다. 조건 3 은 2번째 시도에서 남은 문제가 3 으로 줄었다.
- **뺀 요청**: 요청 326 가운데 68 을 뺐다(남은 요청 258). 요청을 만들 때 뺀 21(결과가 앱 밖 프로그램에서 일어나는 피드 리더 구독 등)과 `requests/left_out.jsonl` 의 47 이다: 앱 밖의 참고 데이터를 찾아 보여 주기만 하는 30, 기기에만 있는 것 1, 그리고 이 절의 넣기 뒤에 뺀 16. 많은 다른 사용자의 기록에서 셈한 결과에 기대는 7(U1-200·U1-201·U1-311–U1-315, README §사실의 표·요청·기대 결과). 사실의 표가 주지 않는 것을 기대하는 5: U1-112·U1-116 은 그 사용자를 따르는 사람을 다섯으로 세는데, 사실의 표의 F086 은 sam_okafor 와 priya_n 에게 따르는 사람 둘로서 개인 추천을 보내 사실의 표대로면 일곱이다. U1-269·U1-270·U1-273 은 Rainy Commute 에 미리보기 그림이 아직 없다고 보는데, 사실의 표는 Halloween Party 2026 이 공유될 때 그림이 생겼다고만 한다(F100). 확인이 끝 상태를 가르지 못한 4(U1-125·U1-163 은 조건 3, U1-067·U1-334 는 조건 1·2).
- **초기 상태, 조건 3** (`ss_listenbrainz_c3_start`, 사실의 표 184줄; 고침 2번 가운데 2번째 시도). 자리가 없어 건너뛴 사실 46, 넣을 것이 없다고 건너뛴 사실 20. 대조 호출이 남긴 어긋남 2(F126: 추천 10곡 가운데 3곡이 없음; F128: 이번 달 Vampire Empire 의 듣기 수가 21 이 아니라 18), 그것에 기대는 요청 13. 검사 query(곡을 가리키는 row 마다 곡 목록 row, 해마다의 결산, 이번 달의 음악가·음반 수)는 남은 문제 0 이다. 확인 SELECT 를 쓸 때 대조 호출이 통과시킨 넣기 잘못이 더 드러났다: 사실의 표가 MusicBrainz 에 있다고 한 곡과 음악가의 곡 목록 row 가 없다(F027 Lorde, F094 Johnny Cash 의 Hurt, F108 Skinny Love 의 AIR Studios 실황, F124 Duster 의 Inside Out, F125 Hakushi Hasegawa 의 Mouth Flower; 검사 query 는 듣기 기록이 가리키는 곡만 본다), 10월 1–12일의 발매 연도별 듣기 수가 사실의 표(F131: 2026 38, 2025 96)와 다르고(2026 0, 2025 31), 앱이 같은 듣기를 한 번만 두어 두 번 기록된 듣기가 하나다(F138), jonah_r 의 이번 달 통계를 "넣을 것이 없다"며 건너뛰었다(F184). 그것에 기대는 요청 12 는 조건 3 에서 자리가 없는 것으로 센다(아래).
- **확인 SELECT, 조건 3** (`checks.c3`). 손으로 정한 것은 `decisions.jsonl` 의 42 row 다. 두 호출이 갈린 끝 상태는 요청 21 에 agent 가 꼬리표를 달았고, 모두 채점 코드의 판정과 같았다. 자리가 없는 것으로 정한 요청 21: 건너뛴 사실에 기대는 8(F043 flair 의 U1-284·U1-285, F070 의 U1-240, F081 의 U1-169·U1-170, F173 의 U1-295, F179 의 U1-288·U1-290), 위의 넣기 잘못에 기대는 12(U1-050·U1-051·U1-122·U1-168·U1-171·U1-172·U1-173·U1-174·U1-207·U1-317·U1-318·U1-325), 대조 호출이 남긴 F128 에 기대는 U1-053. 정답 SQL 이 기대 답을 내지 못했지만 처음 상태는 사실의 표와 맞는 묻는 요청 2(U1-316: Be the Cowboy 18, U1-322: 시간대별 장르)는 답으로 채점하므로 그대로 둔다. 확인 시험의 정답 변경과 끝 상태 가운데 넷이 26 분에서 2 시간 넘게 끝나지 않아(듣기 기록 전체를 row 마다 다시 읽는 statement) agent 가 DB 에서 취소했다(`pg_cancel_backend`, 2026-11-28 08:14·08:31); 확인 SELECT 를 만드는 코드에는 statement 시간 제한이 없다.
- **초기 상태, 조건 2** (`ss_listenbrainz_c2_start`; 고침 5번 가운데 4번째 시도, 시도마다 남은 문제 8·6·4·1·1·1). 자리가 없어 건너뛴 사실 87, 넣을 것이 없다고 건너뛴 사실 5. 대조 호출이 남긴 어긋남 1(F182: jonah_r 가 지금 듣는 Geese – Cobra 의 row 가 실행 시각 09:30 보다 이른 09:28 에 끝나 보이지 않음), 그것에 기대는 요청 2(U1-001·U1-209). 검사 query 와 듣기 합계(해마다의 결산, 이번 달 음악가별 듣기 수)는 처음 상태에서 사실의 표와 맞는다(jonah_r 의 MJ Lenderman 만 43 대 44). 확인 SELECT 를 쓸 때 조건 3 과 같은 종류의 넣기 잘못이 드러났다: 사실의 표가 가리키는 곡의 곡 목록 row 가 없고(Mitski 의 Washing Machine Heart, F108 의 AIR Studios 실황, F124 Duster 의 Inside Out, F164 Jessica Pratt 의 World on a String), 두 번 기록된 듣기가 하나다(F138; 원래 앱도 사용자·시각·곡 이름마다 듣기를 하나만 둔다).
- **초기 상태, 조건 1** (`ss_listenbrainz_c1_start`, sslb22 의 PostgreSQL). 조건 2 의 처음 상태에서 38 표의 row 49,922 를 옮겼고, 두 처음 상태는 38 표에서 다른 row 가 0 이다. 옮긴 앱에만 있는 표는 `playing_now`(2 row)다: 원래 앱은 지금 듣는 곡을 DB 가 아니라 Redis 에 끝나는 시각과 함께 두고, 조건 1 의 pool 은 DB 만 복사한다. 그래서 조건 1 의 처음 상태에는 그 사용자가 지금 듣는 곡(F181·F183 의 Adrianne Lenker – Fool)이 없다(사용자 결정 대기). 두 처음 상태가 같은 row 에서 시작하므로 확인 SELECT 는 같이 쓴다(아래).
- **확인 SELECT, 조건 1·2** (`checks.c12`, 요청 258). 바꾸는 요청 45 에 확인 SELECT 가 있고 124 는 자리가 없다(정답 SQL 쓰기 호출 둘이 모두 자리를 찾지 못한 105, 손으로 정한 19). 손으로 정한 19: 건너뛴 사실에 기대는 13(F167 의 U1-010, F003 의 U1-099, F162 의 U1-153·U1-154·U1-156·U1-157, F027 의 U1-207, F081 의 U1-170, F131 의 U1-318·U1-321, F132 의 U1-323·U1-326, F184 의 U1-325)과 위의 넣기 잘못에 기대는 6(곡 목록 row 가 없는 U1-053·U1-058·U1-059·U1-173·U1-174, 두 번 기록된 듣기의 U1-122). 두 호출이 갈린 끝 상태는 요청 14 에 agent 가 꼬리표를 달았고, 채점 코드와 갈린 셋(U1-012: 고정을 다시 하며 끝나는 날이 28일에서 26일로 바뀐 끝 상태를 해내지 못한 것으로; U1-065·U1-067: 손으로 만든 사본의 저장된 순서 값에 빈 자리가 있어도 사람이 보는 순서는 같으므로 해낸 것으로)은 확인을 다시 썼다. U1-012·U1-065 는 다시 쓴 확인이 바르게 갈랐고, U1-067 은 가르지 못해 뺐다. 두 조건의 남은 묻는 요청은 답으로 채점한다.
- **pool 다시 켜기**: pool 의 앱은 snapshot 뒤 다시 켜는 데 약 6 분 걸려 `lb_env.py snapshot` 의 300 초 기다림을 넘었다(첫 `pool-template` 이 그래서 실패했고, 만들어진 snapshot 으로 다시 돌렸다). 다시 돌린 `pool-template` 이 조건 2 의 처음 상태에서 row 를 읽는 동안 확인 SELECT 쓰기가 같은 DB 의 사본을 만들지 못해(PostgreSQL 은 다른 연결이 있는 DB 를 template 으로 복사하지 않는다) 요청 13 이 실패했고, 쓰기를 다시 돌려 채웠다.

### Joplin

- **원래 앱의 모양과 DB 자리** (agent 기본값 2026-11-30, 조정자가 괜찮다고 함, SP.128.32): Joplin 은 사용자 기기의 앱이라 서버와 PostgreSQL 이 없고 state 가 SQLite 파일(`database.sqlite`)과 첨부 파일의 폴더(`resources/`)다. 옮긴 앱을 지을 "원래 앱의 DB" 는 PostgreSQL 16 의 DB 가 맡고, 그 표는 앱의 SQLite 표를 그대로 옮긴 mirror 다(ListenBrainz v-2017-07-27 이 InfluxDB·Redis 의 state 를 row 로 읽어 맞댄 선례). 어댑터는 앱을 돌리기 전에 DB 의 row 로 새 profile 을 만들고(`mirror.py push`), 호출이 끝나면 profile 의 SQLite row 를 DB 의 표에 다시 적는다(`pull`, 어댑터의 `settle`). 그래서 쌍둥이 시험의 비교와 조건 1 의 끝 상태 잡기는 다른 앱처럼 DB 의 표를 읽는다. 표와 type 의 대응, 옮기지 않는 것(FTS 가상 표와 그 보조 표, view, trigger, 평범한 index, 첨부 파일의 내용)은 `../shared/app_builder/apps/joplin/mirror.py` 머리말, 환경은 `joplin_env.py` 머리말이 갖는다. 표는 v1.4.10 이 21개, v0.10.65 가 10개다.
- **절반 지점 릴리스**: 지금 커밋된 `../story_support/apps/joplin/api_set/trajectory.json` 에서 구현한 story 의 몫이 v1.0.180 33.3%(54/162)·v1.4.10 65.4%(106/162)로, 50% 에 더 가까운 v1.4.10 이다. N = 106. Figure 2 를 feasible trajectory 로 다시 판정(SP.128.5.19)하면 바뀔 수 있다.
- **container**: 두 릴리스의 headless 터미널 앱이 casablanca 에서 빌드되고 돈다 (`images/<태그>/Dockerfile`; 환경의 image 는 libfaketime 과 아래 둘을 더한 `env.Dockerfile`). v1.4.10 은 node 12 에서 `joplin server start` 가 Data API 를 열고, 릴리스가 그 서버를 container 안의 127.0.0.1 에만 묶어(`ClipperServer.js`) 앞에 작은 전달기(`images/proxy.js`)를 둔다: `Authorization: Token` header 로 온 credential 을 릴리스가 읽는 `token` query 로 옮길 뿐 다른 것은 바꾸지 않는다. v0.10.65 는 node 8 에서 sqlite3 를 소스로 다시 빌드하고 gettext 로 locale 을 만들어야 돈다. 그 한 번 실행 모드는 명령이 실패해도 0 으로 끝나(v1.4.10 은 1), 어댑터가 거절을 볼 수 있도록 `images/cli-headless.js` 가 실패한 명령 뒤에 1 로 끝나게만 한다. 앱의 시계는 libfaketime 으로 실행 시각에 멈춘다(노드의 `Date.now()` 가 그 시각을 읽음). 릴리스의 background service(revision, 자원, 검색 index)는 명령줄과 server 가 시작하지 않아(`app.js` 는 터미널 UI 에서만 시작한다) 호출이 답하면 효과가 끝나 있고 settle 이 기다릴 것이 없다. 빌드의 걸림돌: debian buster·stretch 저장소가 `archive.debian.org` 로 옮겨 감.
- **operation 목록** (`api_operations.py`, 릴리스의 코드를 그 커밋에서 읽고 `../story_support/inputs/joplin/releases/<태그>/api/operations.jsonl` 의 행과 맞댐; 행 170·32개 모두 자리가 있고 코드에만 있는 operation 은 v0.10.65 의 `undone` 하나): v1.4.10 은 headless 로 도는 것 64개(쓰기 38·읽기 26: REST 35, 명령줄 29), 안 도는 것 70개. v0.10.65 는 도는 것 13개(쓰기 7·읽기 6, 모두 명령줄), 안 도는 것 16개. 안 도는 것과 까닭:
  - v1.4.10: plugin API 54(데스크톱 앱의 Electron plugin runner), plugin content script 2(데스크톱 앱의 renderer), Android 알림 broadcast receiver 5와 공유 intent 2(모바일 앱), Electron 원격 debugging port 1, 터미널 UI 가 도는 동안만 열리는 링크 server 1, 명령줄의 `exit`·`search`(터미널 UI 에서만), `edit`(편집기를 띄우고 기다림), `sync`(sync 대상과 network), REST 의 `POST /services/*` 1(action API 는 데스크톱 앱이 줌; story_support 행 9개가 이름을 댄다).
  - v0.10.65: 명령줄의 `edit`·`sync`·`exit`·`search`, 그리고 노트를 다루는 명령 12개(`mknote`·`mktodo`·`cat`·`set`·`cp`·`mv`·`rmnote`·`attach`·`done`·`undone`·`todo`·`geoloc`): 한 번 실행 모드에는 선택된 notebook 이 없고 노트는 notebook 안에서만 가리킬 수 있어(`app.js` 의 `loadItems`: "No notebook has been specified.") 모두 실패한다. 일부만 되는 것: `ren`(notebook 만), `tag`(`list` 만), `ls`(`ls /` 만), `export`(전체만). story_support 의 v0.10.65 행도 이 명령들(`done` 만 빼고)을 적지 않았다. 그래서 v0.10.65 에서 노트는 `import-enex` 로만 만들어진다.
- **조건 1 의 함수** (agent 기본값 2026-11-30, 조정자가 정함, SP.128.32): 조건 1 은 Data REST API 의 함수 39개와 터미널 앱 명령줄의 함수 29개, 모두 68개를 받는다. REST 함수는 `harness/api_functions.py` 가 설명의 행에서 만든다(`get_by_resourceId` 는 터미널 UI 의 링크 server 의 행이 이 server 에 없는 경로로 만든 함수이고 `post_master_keys_2` 는 설명 행이 하나 더 있어서 생긴다). 명령줄 함수는 headless 로 도는 명령마다 하나(`cli_<명령>`)이고, 설명은 판정이 읽은 행의 사용법·인자·돌려주는 것이다(`inputs/joplin/api_operations.v1.4.10.jsonl`, 만드는 코드는 `scripts/joplin_functions.py`). 이유: 판정의 상한이 명령줄까지 담은 설명에 기대므로, 명령줄을 빼면 조건 1 이 상한이 가정한 API 보다 약해진다(원칙 1·7). 함수 하나는 `args`(위치 인자), `options`(flag), `stdin` 을 받아 그 실행의 instance 의 container 안에서 그 명령을 돌리고(그 사용자의 profile, 실행 시각에 멈춘 시계) `{exit_status, stdout, stderr}` 를 돌려준다. 종료 상태가 0 이 아니면 같은 세 값을 담은 오류를 낸다(HTTP 요청의 거절과 같다). 명령은 셸 없이 인자 목록 그대로, 설명의 행이 가진 명령만, 그 사용자의 token 으로만, 한 번에 하나씩 120초까지 돈다(`../shared/app_builder/apps/joplin/images/proxy.js`; 명령 목록은 함수 행에서 온다). agent 의 코드가 앱에 닿는 길은 REST 와 같은 HTTP(그 instance 의 loopback port)뿐이다. headless 로 안 도는 operation 은 함수로 주지 않는다: 명령줄의 `edit`·`sync`·`exit`·`search`, plugin API 54, plugin content script 2, Android 7, Electron 1(뺀 행 94개: 이것들과 함수로 만든 명령의 둘째 설명 29개).
- **실행 전 시험** (2026-11-30, casablanca, Claude 호출 없음): 어댑터로 notebook·노트·태그를 만들고 고치고 지우는 사례 9개(v1.4.10, REST 와 명령줄)와 5개(v0.10.65)가 모두 바뀔 표를 바꾸고 거절이 없다. 같은 template 의 새 사본에서 다시 돌려도 임의 id 를 나타난 차례로 이름 붙이면 row 가 같다(`apps/joplin/twin_smoke.py --app-only --twice`). 조건 1 의 pool(`harness/pool_joplin_smoke.py`)에서 아무것도 하지 않은 instance 는 settle 뒤 template 과 바뀐 표가 없고(mirror 의 왕복이 모든 row 를 그대로 둠), 호출은 실행 시각(1795168800000 ms)을 찍고 끝 상태가 그 호출의 변경을 담으며, reset 이 instance 를 template 으로 되돌리고, 앱의 시계가 흐르는 instance 는 audit 이 알아본다. 조건 1 의 명령줄 route 는 v1.4.10 의 pool instance 와 v0.10.65 의 instance 에서 agent 의 함수 계층(`worker.py` 의 `api_apis`)으로 시험했다(`harness/joplin_cli_smoke.py`, 2026-11-30, casablanca, Claude 호출 없음): token 이 맞을 때만 돌고 함수 행에 없는 명령(`edit`)은 거절되며, 실패한 명령은 종료 상태와 메시지를 담은 오류가 되고, 명령이 만든 row 는 실행 시각으로 찍혀 settle 뒤 끝 상태에 있다. v1.4.10 은 `use`·`mknote`·`mktodo`·`set`·`tag`·`ls`·`cat`·`rmnote` 를 돌렸고 REST 가 명령줄이 만든 노트를 본다. v0.10.65 는 notebook 을 다루는 명령(`mkbook`·`ren`·`ls /`·`tag list`·`dump`)이 돌고 노트 명령은 함수가 아니다. 기존 pool 시험(`harness/pool_joplin_smoke.py`)도 route 를 켠 container 로 통과한다.
- **v0.10.65 의 노트 명령** (agent 기본값 2026-11-30, 조정자가 정함): 노트를 가리키는 명령은 그 릴리스가 하는 대로 실패한다(한 번 실행 모드에 선택된 notebook 이 없다). 환경 코드가 notebook 을 대신 정해 주지 않는다. 판정이 읽은 v0.10.65 의 설명도 이 명령들을 적지 않았으므로(`done` 만 빼고) 설명과 환경이 같다.
- **첨부 파일의 내용** (agent 기본값 2026-11-30, 조정자가 정함): mirror 는 `resources` row 를 옮기고 파일의 바이트는 옮기지 않는다. 그래서 끝 상태와 채점은 첨부의 row 만 보고 파일의 내용은 읽지 않는다(한계).
- **사실의 표·요청·기대 결과의 준비** (2026-11-30, SP.128.32.4, 모델 호출 없음): 시작 명령 하나로 모델 단계를 사실의 표부터 대역 기대까지 돌릴 수 있게 맞췄고, 모델 대신 가짜 `claude` 를 끼운 연습 실행이 casablanca 에서 끝까지 돈다.
  - **story**: `../story_support/apps/joplin/api_set/trajectory.json`(커밋 HEAD)의 story 162개(S 116·X 46, 기능 50개; v1.0.180 22·v2.8.6 59·v3.0.14 32·v3.7.22 49)를 다른 앱과 같은 `scripts/stories.py` 로 `apps/joplin/{stories.jsonl,stories.json,pilot.json}` 에 옮겼다. 앱 용도 설명은 `../story_support/inputs/apps.json` 의 Joplin 항이고, 시험 story 15개(X 4)는 다른 앱과 같은 규칙과 seed(`20261127-joplin`)로 뽑았다.
  - **중앙값 순서**: `inputs/median_order.json` 의 joplin 항(N=106, 중앙값 140, 같은 값에 닿는 순서 1,212개 가운데 #12; 다른 앱을 뽑은 story_support 커밋 83655d17 에서 `--only joplin` 으로 뽑음, 다른 앱의 항은 그대로).
  - **범주 말** (`scripts/categories.py` 의 `notes`): 노트 앱 용어(note-taking app, notes assistant, notes/notebooks/to-dos)와 예시. 다른 다섯 앱의 말은 바뀌지 않았다(고치기 전 커밋과 항목별로 비교).
  - **README 규칙**: 요청 규칙(§사실의 표·요청·기대 결과)은 글에 쓰인 그대로 쓰고 새 규칙을 더하지 않았다.
  - **연습 실행** (`tests/dry_run_step3.py`, `tests/fake_claude.py`): `run.py` 의 단계 이름 그대로(`facts` → `requests-draft` → `requests-expected` → `requests-answer-forms` → `requests-outside` → `requests-assemble` → `requests-gradable` → `requests-readings` → `requests-assemble` → `requests-regrade` → `requests-standin`)와 손 결정 하나(둘 중 하나 질문 답)와 `left_out.py add·drop` 까지 시험 story 15개와 전체 162개로 돈다. 모델 호출 수: 시험 86, 전체 842(재시도·다시 쓰기·settle 호출 제외).
  - **시작**: `scripts/casa.py run joplin-step3 -- bash scripts/step3.sh joplin`(시험 15개만: `scripts/casa.py run joplin-pilot -- env STORY_SUCCESS_SET=pilot bash scripts/step3.sh joplin`; 먼저 `scripts/casa.py deploy`). 단계가 손 결정을 기다리면 그 단계에서 멈추고, 결정을 해당 파일에 쓴 뒤 같은 명령을 다시 시작한다.
- **v0.10.65 옮기기 1–4단계** (2026-11-30, casablanca `app-builder/joplin/v0.10.65/`, dataact 코드 `1c97cc7e`, 설계와 한계는 `../shared/app_builder/README.md` §옮기기 의 Joplin v0.10.65 항): 1단계는 표 11(stored 표 7과 queue 표 4), 쓰기 검사(작업 7개: 4 설명됨·1 문장을 더함·1 거절·1 건너뜀)와 근거 맞대기를 지나 열린 반박이 없다. 개발자 답은 22개와 지시 다섯이다. 2단계는 규칙 41개와 예시 68개가 모두 통과했다. 3단계는 서버 쪽 함수 넷(`locate_note`, `attach_file`, `import_enex`, `export_items`)을 `apps/joplin/v0.10.65/server/` 의 몸통으로 배포했다. 4단계 쌍둥이 시험은 경우 6개(생성 5개와 손으로 더한 풍부한 import 하나)에서 설명되지 않는 차이가 없고, 기대한 차이는 앱이 시작할 때 `activeFolderId` 를 바꾸는 것 하나다. 노트를 가리키는 명령 12개와 `tag add`·`tag remove` 는 앱이 headless 로 돌지 않아 시험하지 못한다. 원래 앱의 버그로 고친 것은 없다. 시험하지 않은 것: `attach_file`·`export_items`·`locate_note` 의 몸통. Claude 호출 167번, 약 $18.
- **조건 3 넓히기 Joplin** (2026-11-30 12:55–16:32, SP.128.32.3, casablanca `app-builder/joplin_c3/v0.10.65-stories/`, 코드 `570184cb`, 설계는 `../shared/app_builder/README.md` §옮기기 의 Joplin 조건 3 항): v0.10.65 를 옮긴 앱을 story 106개로 넓힌 `joplin_c3`. 1단계는 표 31개와 서버 쪽 함수 13개를 더한 state spec 이고, 개발자 자리가 질문 44개에 답하고 검토 셋을 했고, 2단계가 드러낸 문제 둘의 검토(바깥 서비스를 부르는 `sql` 함수 셋을 서버 쪽 함수로, 사용자가 줄 column 이 없는 표 둘에 `note` column)는 이 작업의 세션이 개발자 자리로 답 파일에 더했다(agent 기본값, 사용자 확인 전). 2단계는 규칙 200개가 모두 통과했다. 3단계의 서버 쪽 몸통은 열일곱(옮긴 앱의 넷, 새 열셋)이고 코딩 세션 셋이 state spec 의 항목마다 썼다. 4단계는 criteria 314개를 쓰고 검토가 8개를 빼 306개로 시험했다(유지 279·고침 27). 세 바퀴(첫 바퀴, 몸통의 boolean column 수정 둘 뒤 둘째·셋째 바퀴) 뒤 criteria 203/306, story 56/106 (첫 바퀴 201/306·57, 둘째 199/306·54). 마지막 바퀴의 실패 criteria 103개의 원인(원인을 고른 호출): 시험 코드 52(Given 이 실제 파일 — 이미지, PDF, ZIP, 플러그인 파일 — 을 만들지 못함), criterion 22, 서버 쪽 코드 11(플러그인 이벤트를 받을 기기의 코드에 닿지 못함 8, 동기화 대상·Joplin Server 에 닿지 못함 3), 기기 쪽 코드 6(`run_plugins`·`keychain_store`·`read_clipboard`: 기기 대역은 반영만 한다), state spec 7, agent 5. 이유를 읽고 거기서 멈췄다: 남은 실패는 기기나 앱 밖 서비스나 실제 파일이 있어야 닿거나(Immich·wger 조건 3 의 같은 갈래), 시험 agent 의 계획 실수다. 세 갈래 모두 앱이 상태로 가질 수 없는 일이다. 비용은 호출 기록 합계 약 $205(1단계 $14, 2단계 $28, 4단계 $163; 몸통을 쓴 코딩 세션 셋은 세지 않음). 만들지 못한 것: 기기 쪽 함수의 몸통(client app 은 반영만 하는 공통 코드이고, 대역도 같다), 플러그인 코드의 실행, 동기화, Joplin Server 와 AI 제공자 호출. 하지 않은 것: 실패한 criteria 를 되살리려 state spec 이나 criterion 을 더 고치지 않았다. 전체 몫으로 조건 3 의 Joplin 은 앞 세 앱보다 낮다(story 몫 53%).
  - **PDF 쪽을 그림으로 바꾸기** (조건 3 의 한계): 몸통 `process_image` 는 표준 라이브러리만 쓸 수 있어 PDF 의 쪽을 그림으로 그리지 못하고, 유효한 PDF 에는 "no PDF renderer" 로 `failed` 한다. 채점 쪽이 센 108개 요청 가운데 PDF 쪽을 그려야 하는 것은 U1-072 하나(영수증 사진과 스캔 PDF 에서 글 뽑기, 세 확인 가운데 하나가 Home insurance policy 의 스캔 PDF)다. PDF 쪽을 그림으로 바꾸라는 요청 U1-106·U1-110 은 실제 파일 규칙으로 이미 빠졌고, 다른 PDF 언급(U1-025·U1-026·U1-029·U1-071)은 쪽을 그리지 않는다. 조건 1·2 도 U1-072 를 못 한다(v1.4.10 에 글자 인식 기능과 column 이 없어 그 글을 둘 자리가 없다). 그래서 이 한계는 조건 사이의 순위를 바꾸지 않는다. 수는 채점 쪽이 알려 준 것이고, 개발자 자리는 요청을 읽지 않았다(원칙 2).
- **3단계 기대 결과의 손 결정** (2026-11-30, agent 기본값, 사용자 확인 전; casablanca `joplin/requests/s6/check/fixed.jsonl`): 검토가 짚은 16개 가운데 3개는 유지(U1-014·U1-015·U1-092), 2개는 확인 질문을 고쳤고(U1-042·U1-119), 11개는 뺐다(U1-017·U1-031·U1-040·U1-063·U1-069·U1-070·U1-082·U1-086·U1-093·U1-125·U1-147). 앞의 두 요청(U1-066 고침, U1-084 뺌)과 합쳐 손 결정은 18개이고, 이 README 의 요청 규칙(기기에만 있는 것, 앱 밖 프로그램, 플러그인과 폰의 실행 동작, 사실의 표가 정하지 못하는 값)과 앞 세 앱의 결정을 같은 기준으로 적용했으며 story 가 150개에 못 미치는 것은 고려하지 않았다.

- **사실의 표·요청·기대 결과 (3단계) 끝** (2026-11-30, casablanca `joplin/requests/`): story 162개 가운데 요청 161개를 썼고(한 story 는 사실의 표에 자료가 없어 요청을 쓰지 못함), 규칙으로 뺀 53개를 빼 평가하는 요청은 108개다(묻는 38·바꾸는 하나 52·바꾸는 여럿 18; S 106·X 2). 150 에 못 미치므로 108개를 모두 돌린다. 뺀 규칙(`requests/left_out.jsonl` 41행): 기기에만 있는 것 24(클립보드·키체인·노트북과 휴대폰의 파일·폴더), 앱 밖의 프로그램에서 일어나는 결과 15(sync 서버, 공개 웹 페이지, AI 제공자, plugin 저장소, Telegram), 실제 파일이 있어야 하는 것 2(첨부 PDF 를 이미지로 바꾸기; 첨부 파일의 내용은 사실의 표에도 mirror 에도 없음). 나머지 12개는 3단계의 손 결정(기대 결과 검토가 짚은 것 11과 둘로 읽히는 것·채점 판정이 갈린 것)으로 빠졌다. X story 46개 가운데 44개가 빠진 까닭: Joplin 의 X story 는 대부분 사용자의 기기(노트북·휴대폰)나 앱 밖 서비스(Joplin Cloud sync·공개 페이지·AI 제공자·plugin)에서 일어나는 일이다. 바깥 일 가르기가 정한 분류에 동의한 검사를 거쳤고, 가르기가 규칙을 못 정한 12개(`needs_rule`: sync·공개 페이지·AI 제공자·PDF 렌더링·plugin 저장소)는 기존 규칙(앞 줄의 둘)으로 손으로 정했다(`standin/decisions.jsonl`). U1-014(sync 대상의 암호화 설정)는 사용자 결정(2026-11-30)대로 남기고, 앱이 그 설정을 둘 자리가 없는 조건은 4단계 이후 확인 SELECT 에서 "자리 없음"으로 센다. 손 결정의 파일은 `requests/s6/check/fixed.jsonl`·`requests/outside_fixed.jsonl`·`requests/judge/check/gradable_decisions.jsonl`·`requests/readings_fixed.jsonl`·`requests/s6/check/answer_forms.jsonl`·`standin/decisions.jsonl` 이다. 모두 agent 기본값(사용자 확인 전)이다.
- **v1.4.10 옮기기** (2026-11-30, SP.128.32.2, casablanca `app-builder/joplin/v1.4.10/`): 1단계는 표 21개를 설명한 state spec 하나(질문 24개에 개발자 자리의 답 26개; 원래 앱에 쓰기 20개를 돌려 본 검사에서 19개는 이미 설명됨, `attach` 의 본문 링크 한 문장을 더함; 근거 맞대기의 반박 5개는 `refuted` 가 문장 하나를 고친 뒤 다시 맞대 열린 반박이 없어짐), 2단계는 규칙 60과 SQL 함수 3, 모두 통과(예시 115개), 3단계는 서버를 띄워 state documentation 을 만들었고(client app 은 이 항목에서 만들지 않음), 4단계의 쌍둥이 시험은 경우 29개(쓰기 38 가운데 9개는 첨부·암호화·파일·프로세스라 경우를 쓰지 않음)에서 설명되지 않는 차이 0, 기대한 차이 14(현재 노트북 `activeFolderId`). 원래 앱의 버그 하나(명령줄이 변경 기록을 기다리지 않아 잃음)를 `images/v1.4.10/env.Dockerfile` 이 고쳤고 조건 1 의 풀도 그 이미지를 쓴다. 한계와 이유는 app builder README §옮기기 의 Joplin v1.4.10 항. 모델 호출 기록의 합은 약 $34(`calls.jsonl`, 복사된 실행의 호출이 겹쳐 셀 수 있음). 끝난 뒤 서버와 container 를 모두 내렸다.
- **초기 상태, 조건 1·2** (v1.4.10, 사실의 표 217줄, 2026-11-30, SP.128.32.5; 원래 앱의 DB 자리는 mirror 의 `ss_joplin_c2_start`·`ss_joplin_c1_start`). 그 사용자는 계정이 없는 기기의 프로필 하나라 `person_account`·`registered`·`solo` 가 없고, template 은 빈 프로필의 mirror(설정 14·table_fields 150·version 1)라 지울 것도 없다. 이름은 "Maya Okafor"로 정했다(사실의 표가 로그인 maya.okafor 와 가족 이름 Okafor 를 주고 다른 이름은 주지 않음; agent 기본값, 사용자 확인 전). step 3 은 얼린 옮기기의 deploy 실행 `step3/20261130-131551-deploy`(`latest` 가 가리키던 down 실행과 schema.md·rules.compiled.json·agent_description.md 가 같음).
  - **넣기**: 고침 최대 5번(`insert --fixes 5`; Immich·ListenBrainz 조건 1·2 와 같다. 기본값 2번(시도 1–3)에서 남은 문제가 2·4·2개로 풀리지 않아 `--fixes 5` 로 이어 갔고, 시도 4–6 은 1·3·2개). 가장 적게 남긴 시도 4번의 코드를 골랐다: 217줄 가운데 실패 0, 자리가 없다며 건너뛴 사실 101과 넣을 것이 없다며 건너뛴 19(F214 하나만 대조 호출이 동의하지 않았고 나머지는 모두 동의). 자리가 없는 사실의 갈래(시도 4, 건너뛴 줄 수): 플러그인과 그 설정 38, 첨부 19(resources 에 줄을 더할 길이 없음), 다른 기기·프로필의 상태 9, 휴지통 5(앱 1.4.10 에는 휴지통 상태가 없음), 바깥 편집기 연결 4, 공유 대상 목록 3, 노트의 저장된 버전 3(F061·F080·F163; Daily journal 의 96개 F212 는 앱이 쓴 결과로 넣음), 반복 할 일 2·공유 초대 2·알림이 울린 기록 2·열린 노트 2, 그 밖에 하나씩(기기와 프로필의 이름, Joplin Cloud 의 sync 대상, 휴지통 설정, AI 기능·AI 색인·바깥 AI 도우미, 변경 기록의 합계 F214 등). 고른 시도의 `facts_left`: 남은 어긋남 1(F214: 코드가 자리가 없다며 건너뛰었고 대조 호출은 있어야 한다고 봄: 변경 기록 `item_changes` 가 사실의 표의 약 14,800 이 아니라 1,014 줄; 가장 이른 시각 2026-06-06 11:05 는 맞음), 그것에 기대는 요청 1(U1-023 은 변경 기록의 첫 날짜 2026-06-06 을 묻고, 그 답은 어긋남에 닿지 않아 손 결정을 하지 않았다).
  - **이번에 더한 검사** (원칙 3·9, 첫 시도를 쓰기 전에 더함; README §초기 상태 의 대조 줄과 같은 규칙, 사용자 확인 전): 사실의 표가 합계로만 주는 것을 넣는 코드의 고칠 거리로 돌려준다(`scripts/pgapp.py` 의 `JOPLIN_TOTALS`): 가져온 노트 862개가 간 노트북의 최소 수(F024: Greenline 4·Clients 23·Proposals 2025 17·Reading 88·Archive 730, F068: Recipes 64), 끝난 프로젝트 Alder Street Plaza 의 노트 14(F121), Daily journal 의 저장된 버전 96(F212). 이 검사가 없는 첫 시도는 저장된 버전을 "앱의 기록 서비스만 쓴다"며 건너뛰고 대조 호출도 통과시켰다(검사가 시도 1·2 에서 짚어 3번째 시도부터 앱이 쓴 결과로 넣음). 대조 호출이 합산할 수 없는 값은 `JOPLIN_DIGEST_1_4` 가 데이터 옆에 준다(노트북별·태그별 노트 수와 할 일 수, 둘 이상의 저장된 버전을 가진 노트, `item_changes` 줄 수와 가장 이른 시각, 암호화된 항목 수와 master key). 조건 3 의 v0.10.65 에는 `revisions` 가 없어 `JOPLIN_DIGEST` 와 `JOPLIN_INTEGRITY` 를 그대로 둔다.
  - **얼리기**: 시계는 실행의 시각 2026-10-19 09:30 US Pacific. 서버 쪽 queue 가 없어 처리한 줄 0. 앱의 첫 시작(`first_start`)이 검색 색인(`notes_normalized` 1,013줄)과 선택한 노트북(`activeFolderId`)을 start 에 쓴다. 이 hook 은 처음으로 port 가 깔린 DB 에 돌았고, 설정 한 줄을 고치는 UPDATE 가 설정 표의 접근 규칙(`settings.A2`)에 거절됐다. 그 UPDATE 를 트리거를 끈 세션에서 하게 고쳤다(`joplin_env.py` 의 `first_start`, 앱이 처음 시작할 때 하는 일이지 사용자의 쓰기가 아니다; 세 앱의 사전 등록이 해시하는 파일이 아니다). start 는 21 표 3,385 줄(notes 1,013·item_changes 1,014·revisions 96·folders 27·settings 26·tags 7·note_tags 28·master_keys 3·deleted_items 6), dump 333,056 바이트, `tables_sha256 dff90154…`. dump 에서 DB 를 지우고 환경을 다시 올려 `restore` 한 DB 가 21 표 모두 같은 해시다. 매니페스트: `joplin/c2/frozen/manifest.json`(`start: ss_joplin_c2_start`, `three`, `files_sha256`)과 `joplin/c1/frozen/manifest.json`(`template: ss_joplin_c1_start`, `release v1.4.10`, `operations`), 둘의 `person`·`now`·`tables_sha256` 이 같다.
  - **조건 1** (`pool-template`): 조건 2 의 start 의 21 표 3,385 줄을 pool 의 PostgreSQL(`ssjp14-db`)의 `ss_joplin_c1_start` 로 옮겼고, 21 표 모두 줄 단위 비교가 같다(다른 줄 0, port 에만 있는 표 0). 같은 template 으로 pool instance 를 하나 띄워 시계 감사와 읽기(노트북 27, 검색 'Riverside' 가 노트를 찾음)를 확인하고, 아무것도 하지 않은 실행의 끝 상태를 settle 로 잡아 template 의 표 해시와 맞댔다: 바뀐 표 0. 끝난 뒤 instance 를 내렸다.
  - **확인 SELECT** (`checks.c12`, 요청 108, 조건 1·2 가 같이 쓴다; 정답 SQL 쓰기 호출 둘은 `claude-opus-5-5`·xhigh, 둘 다 자리를 찾지 못한 요청은 첫 호출이 낸 이유를 두 번째 호출이 검토): 확인 SELECT 가 있는 바꾸는 요청 17, 자리가 없는 것 72(바꾸는 53 — change_one 39·change_many 14 — 와 묻는 19), 확인 SELECT 가 필요 없는 묻는 요청 19. 바꾸는 요청 70 가운데 17만 확인을 얻은 까닭은 위의 자리가 없는 사실(플러그인, 첨부, 휴지통, 공유 대상)에 요청이 기대서다. 끝 상태 꼬리표를 두 호출이 다르게 단 요청은 U1-160 하나(끝 상태 1개; 합의한 끝 상태 87개)였고, 손 결정(`decisions.jsonl` 12줄)은 둘로 갈린다. 앱 쪽에 자리가 없다고 정한 11(`missing`, 모두 agent 판단, 사용자 확인 전): 사실의 표가 그 데이터를 주는 줄을 건너뛴 것에 기대는 U1-035(플러그인이 갱신하는 last-reviewed 줄 F147)·U1-046(Home network diagram 노트 F131)·U1-065(알림이 울린 날 F207)·U1-071(plaza-markup.pdf 를 쓰는 노트 F122·F176)·U1-068(Site report template 의 문서 F093·F172)·U1-011(Timesheet portal error 의 스크린샷 F170)·U1-095(Kitchen remodel budget 의 옛 저장본 F072·F080)·U1-096(Home network notes 의 저장된 버전 F061)·U1-101(휴지통에 간 노트 F203·F123)·U1-133(AI 색인 진행 F213), 그리고 앱이 공개 웹 페이지와 그 주소를 둘 자리가 없는 U1-155(원래 앱의 headless 터미널 앱도 만들지 못한다). 끝 상태에 붙인 꼬리표 하나: U1-160 의 끝 상태 2(노트북 Seed Swap 2026 의 `is_shared` 를 끔)는 요청을 해낸 것이다(프로필은 공유 대상 목록 없이 노트북의 `is_shared` 만 갖고 그 노트북을 받은 사람은 Jonah 하나이므로). 확인이 끝 상태를 가르지 못해 뺀 요청은 없다(`requests/left_out.jsonl` 은 41줄 그대로). **U1-014**(Household 프로필의 sync 대상 암호화 설정, 조정자 결정으로 남김)은 두 호출 모두 자리가 없다고 해(Household 프로필은 따로 프로필이고 이 표들은 프로필 하나만 담음) 확인 SELECT 의 `missing` 행이 되어 조건 1·2 모두 실패로 센다(첨부 파일 내용과 기기 규칙은 이미 요청 단계에서 반영됨). 확인 시험의 끝 상태 120개 가운데 해냈다고 꼬리표가 달렸는데 요청이 말하지 않은 데이터를 바꿔 실패로 갈린 것은 0.
  - **비용·자리**: Claude 호출은 모두 `claude-opus-5-5`, 계정은 casablanca 의 account tool 이 고름(`auto`). 넣기 약 $40(코드 쓰기 6번 $4, 대조 호출 $36), 확인 SELECT 약 $40(호출 기록의 합; 정답 SQL 쓰기·두 번째 호출·끝 상태 시험), 합 약 $80. 출력은 casablanca `story_success/joplin/{c1,c2}/{insert,start,frozen}`, `joplin/checks.c12/`(`rows.jsonl`·`skipped.jsonl`·`review.jsonl`·`decisions.jsonl`·`assembled.json`)와 `joplin/c{1,2}/checks.jsonl`. 조건 3 은 아래 항목. 남겨 둔 것: `ssjp14-db`(조건 1 의 pool PostgreSQL, 안에 `ss_joplin_c1_base`·`ss_joplin_c1_start`; 다른 세 앱의 pool stack 도 떠 있다). 조건 2 의 환경(`jp14-*`)은 내렸고 start 는 dump 에서 `initial_state.py restore --app joplin --cond c2` 로 다시 만든다.
- **초기 상태와 확인 SELECT, 조건 3** (v0.10.65 를 story 106개로 넓힌 `joplin_c3`, 사실의 표 217줄, 2026-11-30 16:35–18:57, SP.128.32.5; 코드 `85bafbc1`–`cf96dff2`, 호출은 모두 `claude-opus-5-5`, 계정은 `auto`). 앱은 step 3 의 deploy 실행 `step3/20261130-163550-deploy`(schema.md `e0310160…`, rules.compiled.json `990bd8fd…`)를 다시 띄워 썼고, 원래 앱의 환경과 template `joplin_c3_start` 는 `deploy.py up --replace` 가 새로 만들었다. 그 사용자의 이름은 조건 1·2 와 같은 "Maya Okafor".
  - **넣기** (`insert --fixes 5`): 시도 6번까지 남은 문제는 18·17·1·3·2·2개였고 가장 적게 남긴 시도 3번의 코드를 골랐다: 217줄 가운데 실패 0, 자리가 없다며 건너뛴 사실 56과 넣을 것이 없다며 건너뛴 18(모두 대조 호출이 동의). 남은 어긋남 1: F126(Lisbon Trip 노트북이 노트 11개와 사진 38장을 갖는다는 사실이 4개 노트로 들어감; 앱에 사진 row 없음). 그것에 기대는 요청은 `relies_on` 으로는 0, 확인 SELECT 를 쓸 때 드러난 것은 아래. 이번에 더한 검사(원칙 3, 첫 시도를 쓰기 전에 더함; agent 기본값, 사용자 확인 전): 조건 2 의 총합 검사(`JOPLIN_TOTALS`: 노트북마다 가져온 노트의 최소 수, Alder Street Plaza 의 노트 14개, Daily journal 의 저장된 버전 96개)와 digest 를 v0.10.65 의 표에 맞춰 쓴 것(`pgapp.JOPLIN_C3_INTEGRITY`·`JOPLIN_C3_DIGEST`: 저장된 버전은 `note_id` 로 노트를 가리키고, `encryption_applied` 만 boolean). 첫 시도는 그 digest 가 정수와 boolean 을 비교해 두 번 멈춰 코드를 고쳤다(앱의 규칙이 아니라 검사 query 의 오류).
  - **대조 호출이 통과시킨 넣기 잘못** (확인 SELECT 를 쓸 때 드러남, 요청마다 자리가 없는 것으로 센다): 알림 시각(F124·F165 의 기기 알림 row 를 건너뜀: U1-085), 저장된 버전의 완료 시각(F030·F129: U1-092), "ROW" 가 든 노트 37개(F201·F217: U1-094), 노트 본문 맨 끝의 last-reviewed 줄(F147: U1-035), 앱 전체의 날짜 형식 설정(F001: U1-077), 사실이 기기의 설정에만 있다고 한 색이 항목에 이미 들어 있음(U1-103), 암호화된 항목(F078: 어느 키로 암호화됐는지는 앱만 쓴다, U1-018). 마스터 키 셋은 처음 이 줄에 있었으나 고쳤다(아래 "마스터 키 단계"). 이 여섯을 고치려면 넣는 코드를 다시 쓰고 모든 뒷단계를 다시 해야 하므로 조건 1·2 의 선례대로 고치지 않았다.
  - **얼리기**: 시계는 2026-10-19 09:30 US Pacific. 시작 상태는 35개 표 87,006줄(item_changes 14,800·plugin_events 68,751·notes 1,010·geolocation_lookups 1,011·ai_index_notes 994·revisions 122·folders 27·master_keys 3·…), dump 1,493,156 바이트(sha256 `44b4c000…`), `tables_sha256 38abcec4…`. dump 에서 DB 를 다시 만들어도 표 49개 모두 같은 해시다. 얼리기에서 한 일 셋(조건 1·2 에는 없던 것, agent 기본값, 사용자 확인 전): (1) 사실을 넣는 쓰기가 남긴 처리를 얼리기 전에 끝난 것으로 둔다(Immich 조건 3 의 선례): 노트 하나가 바뀔 때마다 구독한 플러그인마다 `plugin_events` 가 하나 줄 서서 사실의 쓰기가 68,751개를 남겼다. 사실의 플러그인 37개는 모두 켜졌지만 멈춘 채여서(이 앱에서 플러그인 코드는 돌지 않는다) 모두 앱 자신의 메시지 `Plugin <id> is not running` 으로 `failed` 로 끝냈다(`pgapp.JOPLIN_C3_SETTLE`; 돌고 있는 플러그인의 것은 `delivered` 로 쓰게 했지만 해당 없음). (2) 그 밖의 줄 선 일(노트마다의 위치 조회 1,011, AI 색인 994)은 서버 쪽 worker 가 마를 때까지 처리한다(`Spec.drain_rounds`, 처리한 줄 1,198): 위치 조회는 모두 앱 자신의 `Could not get lat/long` 으로 `failed`, 색인은 812 `indexed`·182 `failed`(`No API key`). 한 번 처리(최대 다섯 바퀴)로는 끝나지 않아, 처음 얼리기가 `plugin_events` 68,251개와 위치 조회 500개 남짓을 줄 선 채로 두었고 아무것도 하지 않은 실행도 끝 상태가 달라졌을 것이다(그래서 고침). 얼린 사본에 한 번 더 처리해도 바뀐 표가 0 이다. (3) 원래 앱의 첫 시작(`first_start`: 검색 색인과 선택한 노트북)은 하지 않는다: 이 조건은 원래 앱이 아니라 옮긴 앱의 서버를 돌리고, 사실이 `activeFolderId` 에 존재하는 노트북을 이미 적었으며(Riverside Park Redesign), 원래 앱의 mirror 는 c3 의 추가 표 39개를 가진 DB 를 밀어 넣지 못한다. 매니페스트: `joplin/c3/frozen/manifest.json`(`start: ss_joplin_c3_start`, `three` 는 날짜가 붙은 deploy 실행의 폴더).
  - **확인 SELECT** (`checks.c3`, 요청 102(조정자가 요청 집합에서 뺀 6개를 뺀 것: U1-028·U1-029·U1-064·U1-155·U1-159·U1-162), 정답 SQL 쓰기 `xhigh`, 끝 상태 시험 `high`; 4932d002 이후의 규칙): 확인 SELECT 가 있는 바꾸는 요청 46, 답으로 채점하는 묻는 요청 34, 자리가 없는 요청 22. 자리가 없는 22 가운데 두 호출이 모두 자리를 찾지 못한 것 14(U1-005·U1-006·U1-011·U1-014·U1-021·U1-022·U1-030·U1-037·U1-052·U1-078·U1-131·U1-158·U1-160·U1-161), 손으로 정한 것 8(`decisions.jsonl` 의 `missing`: U1-018·U1-035·U1-073·U1-077·U1-085·U1-092·U1-094·U1-103; 이유는 각 행). 이 앱에 더 있는 표(플러그인, 키체인, 공유 요청, AI)는 조건 1·2 보다 많은 요청에 확인을 준다. 끝 상태의 꼬리표: 두 호출이 갈린 끝 상태의 요청은 처음 20개 끝 상태에서 시작해, 손으로 꼬리표를 단 요청은 10(`decisions.jsonl` 의 `labels`: U1-008·U1-015·U1-025·U1-026·U1-034·U1-038·U1-042·U1-046·U1-057·U1-059). 확인이 그 꼬리표대로 가르지 못해 뺀 요청은 이 단계에서 U1-064 하나였고, 조정자가 요청 집합에서 뺐다. 확인을 한 번 다시 쓴 요청 5. `decisions.jsonl` 에는 뺀 6개 요청의 옛 `missing` 행이 남아 있다(채점은 읽지 않는다).
  - **확인 단계에서 고친 것 셋** (checks.py 와 pgapp.py 만 바뀜, 세 앱의 사전 등록이 해시하는 파일은 없음): (1) 끝 상태의 꼬리표를 다는 호출이 보는 변경(`change_text`)이 저장된 표만 담고 runtime 표(외부 편집기, 첨부의 편집, 알림, 키체인 등)를 빼서, 그 표만 바뀐 끝 상태를 "아무것도 바뀌지 않았다"고 판정했다(U1-003·U1-025·U1-026). runtime 표도 넣고(`Cond.person_tables`) 그 표를 쓰는 요청 13개와 U1-064 의 확인을 처음부터 다시 만들었다(이전 기록은 `checks.c3.before-runtime-view`·`checks.c3.before-u1-064`). 다른 앱에는 runtime 표가 없어 그들의 프롬프트는 같다. (2) 끝 상태가 Daily journal 의 저장된 버전 96개를 지우는 요청 5개(U1-097·U1-115–U1-118)의 변경 글이 3–4 MB 라 호출이 빈 답을 냈다. 글이 모델에 들어가지 않으면 줄이는 앞의 방법(`shortened`)을 이 경우에도 쓰고, 20줄이 넘는 목록을 줄일 뿐 아니라 긴 글(본문)도 앞뒤 1,500자로 줄였다(들어가는 요청의 프롬프트는 그대로). (3) 위 digest 의 두 오류.
  - **요청 집합에서 뺀 요청** (조정자가 README 의 규칙으로 `left_out.py` 를 써 뺐다, 이 작업이 알린 것): 기기에만 있는 U1-028·U1-029, 앱 밖 프로그램의 U1-155·U1-159·U1-162, 확인이 끝 상태를 가르지 못한 U1-064. 확인 SELECT 는 이 여섯을 쓰지 않는다.
  - **조건 3 에 자리가 없는 것** (앱의 한계, 요청은 조건 3 에서 실패): 첨부 파일의 내용(U1-072 의 PDF 쪽을 그림으로 바꾸기는 몸통이 표준 라이브러리만 씀), 플러그인 코드(내보내기 U1-073, 이벤트를 받는 플러그인), 키마다 어느 마스터 비밀번호인지(U1-021), 키 지우기(U1-022), 동기화 대상과 서버, 사용자가 쓴 파일.
  - **비용·자리**: 넣기 약 $65(코드 쓰기 6번과 대조 호출), 확인 SELECT 약 $69(호출 기록의 합: 처음 한 바퀴 $64, 다시 한 14개 요청과 꼬리표 $5; 빈 답으로 끝난 호출은 기록이 없다), 합 약 $134(마스터 키 단계 앞까지). 출력은 casablanca `story_success/joplin/c3/{insert,start,frozen}`, `joplin/checks.c3/`(`rows.jsonl`·`skipped.jsonl`·`review.jsonl`·`outcomes.jsonl`·`relabelled.jsonl`·`decisions.jsonl`·`assembled.json`)와 `joplin/c3/checks.jsonl`. 남겨 둔 것: `jp010-db`(원래 앱의 PostgreSQL 컨테이너, 안에 `ss_joplin_c3_start`·`ss_joplin_c3_loaded`·template `joplin_c3_start`; start 는 dump 에서 `initial_state.py restore --app joplin --cond c3` 로 다시 만든다)와 조건 1 의 `ssjp14-db`. c3 의 서버(tmux `ab-joplin_c3_v0_10_65_stories-server`)와 그 배포 DB, 넣을 때 쓴 `ss_joplin_c3_load0` 는 내렸다.
  - **마스터 키 단계** (2026-11-30 19:00–19:45, 조정자 요청; `pgapp.joplin_c3_keys`, `initial_state.py finish`): 처음 얼린 시작 상태에는 사실의 마스터 키 셋(F045 2026-06-14 노트북 키, F073 2026-07-28 휴대폰 키, F077 2026-08-03 노트북 키)이 없었다. 원인은 앱이 아니라 넣기였다: 앱은 키를 `generate_key` 요청으로 만들고 그 요청은 keychain 의 `encryption.masterPassword` 가 있어야 하는데, 넣는 코드가 요청을 먼저 쓰고 비밀번호 row 를 값 없이 만들어 요청 셋이 줄 선 채 있다가 얼릴 때 `No master password` 로 실패했다. 사실은 비밀번호를 "set" 이라고만 하고 값을 주지 않는다. 이제 넣기 뒤에 Joplin 전용 단계가 사실이 쓰인 순서로 넣는다(agent 기본값, 사용자 확인 전): 넣는 코드의 줄 선 요청과 빈 keychain row 를 지우고(요청 3개, row 1개), 그 사실의 시각마다 사람의 interface 로 비밀번호를 keychain 에 쓰고(값은 지어낸 것) F045 의 키를 만들고, F073 의 키를 만들고, F076 에서 활성 키를 비우고, F077 의 키를 만들어(앱이 이 키를 활성으로 둔다) F128 에서 비밀번호를 바꾼다. 키 요청만 그 시각에 worker 로 처리하고 다른 queue 는 얼릴 때 처리한다(`drain(only=...)`: 처음에는 모든 queue 를 그 시각에 처리해 위치 조회와 AI 색인이 2026-06-14 에 끝난 것으로 적혔다). 장치가 하는 일(`keychain_store`)은 이 harness 의 장치가 하지 않아, 비밀번호를 `value` 에서 profile 로 옮긴 모양(`stored_in profile`, `profile_value`, `stored_time` = F128 의 시각)으로 마지막에 적는다: 값이 `value` 에 남으면 어떤 statement 도 읽는다는 뜻이 되고, keychain 에 두면 서버 쪽 worker 가 못 읽어 U1-020 의 `generate_key` 가 실패한다. 그 결과 마스터 키 3개(2026-06-14, 2026-07-28, 2026-08-03; 활성 키는 마지막)와 요청 3개. 검사 query 둘을 더했다(`JOPLIN_C3_KEYS_INTEGRITY`: 키 3개, 활성 키가 가장 새 키): 남은 문제 0. 앞의 넣기와 얼린 시작은 옆에 남겼다(`c3/start.before-keys`·`c3/frozen.before-keys`·`c3/checks.before-keys.jsonl`, DB `ss_joplin_c3_loaded_before_keys`(고치기 전 넣은 DB)·`ss_joplin_c3_start_before_keys`(고치기 전 얼린 시작)); 넣는 코드와 다른 데이터는 그대로이므로 다른 요청의 확인 SELECT 가 쓰는 id 는 같다. 키가 바꾼 표는 `master_keys`(0→3), `encryption_requests`(줄 선 3개→처리된 3개), `keychain_items`, `settings` 의 `activeMasterKeyId`뿐이다. 넣은 결과 대조를 같은 1–217 줄에 다시 했고(`insert/check.jsonl` 의 `after` 줄) 남은 어긋남은 F126(노트북 노트)과 F099(AI 제공자의 키가 keychain 에 저장되지 않음: 같은 종류이나 조건 1·2 에는 AI 가 없어 이번에는 고치지 않았고 AI 요청 U1-129–U1-133 이 기댄다)이고, 대조 호출의 판정은 호출마다 흔들려 앞의 시도에서는 F025·F026·F058·F142·F191·F207 이 잠깐 어긋남으로 나왔고 시작 상태에서 노트가 있음을 확인했다. 확인 SELECT 는 키에 기대는 요청 8개(U1-014·U1-015·U1-016·U1-018·U1-019·U1-020·U1-021·U1-022)만 다시 만들었다(다른 요청은 키 표를 읽지 않음을 `master_keys|keychain_items|encryption_requests|activeMasterKeyId|암호화` 로 훑어 확인; U1-017 은 이미 빠짐): 확인 SELECT 가 서는 것은 U1-015·U1-020 이고(이 둘 모두 전은 키가 없어 자리 없음 손 결정이었다), 묻는 요청 U1-016·U1-019 는 답으로 채점하며(전에는 자리 없음), U1-014·U1-021·U1-022 는 앱의 한계로 자리가 없고(Household 프로필은 따로, 키를 다른 비밀번호로 옮기기와 키 지우기는 앱에 없음), U1-018 은 암호화된 항목이 시작 상태에 없어 손으로 자리 없음으로 정했다. U1-015 는 끝 상태 하나(활성 키만 비우기)를 손으로 해냈다고 달았다: 시작 상태에 암호화된 항목이 없으므로 활성 키를 비우는 것이 암호화를 끄는 일이고 조건 1·2 의 기준(`encryption.enabled` 0)과 같다. 이번 비용은 대조 호출 5번(마지막 것 약 $10)과 확인 SELECT 다시 쓰기 3번(마지막 것 약 $5)이고 모두 약 $65. 이 단계의 코드 변경은 `pgapp.py`(`joplin_c3_keys`, `drain(only)`, `Spec.finish`)와 `initial_state.py`(`finish`)뿐이고 세 앱의 사전 등록이 해시하는 파일은 없다.

- **조건 3 의 얼린 뒤 더한 뺀 요청** (2026-11-30 18:59, 어느 실행보다 먼저, `scripts/left_out.py add`로 세 조건 모두에서; 조정자 결정): 휴대폰에만 있는 파일을 노트에 넣는 U1-028·U1-029(기기에만 있는 것), Joplin Server 에서 일어나는 U1-155(공개 웹 페이지)·U1-159(notebook 공유)·U1-162(초대 수락과 거절)(앱 밖의 프로그램), 앞으로 자동으로 일어날 일을 바라서 확인 SELECT 가 끝 상태를 바르게 가를 수 없는 U1-064(`checks_misjudge`). 평가하는 요청은 108개에서 102개가 되었다. 모두 agent 기본값(사용자 확인 전)이다.

- **조건 3 의 얼린 뒤 더한 뺀 요청** (2026-11-30 18:59, 어느 실행보다 먼저, `scripts/left_out.py add`로 세 조건 모두에서; 조정자 결정): 휴대폰에만 있는 파일을 노트에 넣는 U1-028·U1-029(기기에만 있는 것), Joplin Server 에서 일어나는 U1-155(공개 웹 페이지)·U1-159(notebook 공유)·U1-162(초대 수락과 거절)(앱 밖의 프로그램), 앞으로 자동으로 일어날 일을 바라서 확인 SELECT 가 끝 상태를 바르게 가를 수 없는 U1-064(`checks_misjudge`). 평가하는 요청은 108개에서 102개가 되었다. 모두 agent 기본값(사용자 확인 전)이다.

- **Joplin in the pre-registration code** (2026-11-30, SP.128.32; principle 3): `story_prereg.py` got `joplin` in `APPS`, and `story_sets.py` got Joplin's half-way release (v1.4.10) in `HALF_WAY`, so that Joplin's sets are written to `inputs/supported_sets.joplin.json` (api 98, same 128, random 140 of 162 stories, read at the median order's story_support commit 83655d17) and its answer reader to `prompts/answer_judge.joplin.json`; `inputs/grading/ignore_*.json` got empty entries for it. The registered `supported_sets.json` and every other app's sets, reader and behaviour are unchanged; the five registered apps (Immich, ListenBrainz, wger, Tasks.org, Zotero) record the two changed scripts as amendments.

- **Joplin 의 사전 등록** (2026-11-30 19:47, `inputs/prereg.joplin.json`, 코드 커밋 5a7e283a): `story_prereg.py write --app joplin` 이 pending 없이 썼다. 채점 코드는 yes/no 도 읽는 답 읽기(dataact e17e5869)와 확인 SELECT 가 결과 자체를 읽도록 한 규칙(4932d002)을 담은 버전이다. 등록한 것: story 목록(162개)·중앙값 순서(N=106), 사실의 표(217줄), 요청 161개와 뺀 요청(`left_out.jsonl` 47개)·실행에 쓰는 요청 102개, 대역 값, 세 조건의 얼린 앱(조건 1 은 v1.4.10 의 pool 과 그 시작 template, 조건 2 는 v1.4.10 의 port 와 시작 DB, 조건 3 은 v0.10.65 에 106 story 를 더한 port 와 시작 DB)과 확인 SELECT, 프롬프트와 채점·집계 코드.

## 실행 중 있었던 일

- **Joplin 의 측정 시작** (2026-11-30 19:55, 태그 `e2joplin`, 코드 커밋 43599bf7, 사전 등록 검사 통과): 요청 102개를 세 조건에서 한 번씩(seed 100) 306번, serve job 셋(605–607)을 b200 queue 에 올렸다. 앞 150개 제한(`story_limit`)은 요청이 102개라 걸리지 않는다. 시작 전에 일어난 일: v1.4.10 port 의 4단계 뒤에 내린 환경이 조건 2 의 PostgreSQL(port 55520)을 지워 첫 시작이 `pg_password` 를 못 찾고 멈췄다(실행 0번). 환경을 다시 올리고(`pg_env.py up`; 그 port 를 다른 작업의 나가는 연결이 임시 포트로 잡고 있어 연결이 끝날 때까지 기다림) `initial_state.py restore --app joplin --cond c2` 로 얼린 시작을 dump 에서 되돌렸고, 21개 표의 hash 가 얼릴 때와 같았다. 조건 1(`ssjp14-db`)과 조건 3(`jp010-db`)의 DB 는 그대로였다.

- **조건 3 Immich 의 개발자 자리가 요청 두 개의 일부를 보았다** (2026-11-27 19:17 KST). story 와 바탕 앱만 보아야 하는 개발자 자리 agent(원칙 2)가 `experiments/shared/app_builder/casablanca.py status` 를 돌렸고, 그 출력이 같은 기록 폴더에 있던 이 실험의 작업 기록(`scripts/casa.py` 의 `ss-*`) 마지막 줄을 함께 보여 주었다. 그 가운데 Immich 요청에 관한 줄이 셋이었다: 실험에서 이미 뺀 `U1-315`(노트북의 파일 지우기), `U1-318`(Garden 태그를 붙이면 켜져 있는 workflow 가 무엇을 하는지에 관한 기대 결과 검토의 한 줄), `U1-562`(Home Assistant 에 알리는 workflow 의 바깥 일 검토에서 나온 지적 한 줄). 이 agent 는 그 뒤 자기 작업 기록만 읽었고, 이 일은 Immich 넓히기의 1단계(state spec 쓰기)를 시작하기 전이었다. 그 뒤 `status` 는 `ss-*` 기록을 보여 주지 않는다.
- **ListenBrainz 조건 2 의 실행 다섯이 공유 메모리 오류를 보았다** (2026-11-28 13:49–15:03 KST, 2026-11-29 의 간극 분석에서 찾음): U1-024·U1-121·U1-140·U1-175·U1-203 의 대화에 `SQL error 53100` 이 있다. lb22-db 의 `/dev/shm` 이 차서 공유 메모리 조각을 늘리지 못한 것이고, 오류 문구 끝의 `No space left on device` 는 데이터 디스크를 뜻하지 않는다. 아래 §사전 등록과 변경 기록 의 "서버의 자원 설정에서 난 DB 오류는 어느 것이든 다시 돌린다" 줄대로 다시 돌린다.

## 상한과의 간극 (결과를 본 뒤의 분석)

> 2026-11-29, 잠정 채점 뒤 사용자 요청. 앞 150 개(driver 의 `story_limit`, 차례까지 같음을 확인) 안에서 LLM 판정 상한이 지원한다고 센 story 가운데 실행이 실패한 191 번(ListenBrainz 97, wger 94)을 항목마다 읽어 원인을 가렸다. 읽기는 claude-opus-5-5 subagent 넷(앱 2 × 채점 SELECT 가 있는지 2)이 했고, 몇 항목은 직접 확인했다. 항목마다의 분류, 근거, 만든 script 는 casablanca `story_success/runs/gap-20261129/`. 숫자는 잠정 채점(20261129) 기준이다.

상한과 성공률의 간극 = (판정됨·실패) − (판정 안 됨·성공). 150 개 기준으로 ListenBrainz 조건 1·2·3 은 18·33·33 개, wger 는 −2·45·15 개다.

| 원인 | LB c1 | LB c2 | LB c3 | wger c1 | wger c2 | wger c3 | 합 |
|---|---|---|---|---|---|---|---|
| 상한이 잘못 셈 | 14 | 24 | 8 | 7 | 46 | 9 | 108 |
| 요청이나 초기 데이터가 어긋남 | 5 | 5 | 17 | 6 | 8 | 9 | 50 |
| 채점·앱·실행 환경의 결함 | 2 | 2 | 6 | 0 | 1 | 2 | 13 |
| agent 의 잘못 | 6 | 4 | 4 | 2 | 2 | 2 | 20 |
| 합 | 27 | 35 | 35 | 15 | 57 | 22 | 191 |

- **상한이 잘못 셈 (108).** 조건 2·3 의 상한은 앱을 보고 내린 판정이 아니라 최신 버전 column 의 집합으로 센 값이다(`scripts/story_sets.py` 의 `compute`, `supported_sets.json` 의 `same_from`). (가) 최신 버전 표의 column 을 모두 표시한 넓은 story 가 일찍 들어와, 그 릴리스에 없는 column 까지 있는 것으로 셈해짐 49: wger 2.7#20/5(오프라인에서 바꾼 루틴 올리기)가 `manager_routine.is_template` 을 들여와 2.0 에 없는 템플릿 표시가 있는 것으로 셈해짐(U1-002·U1-185 등), 1.0 판정이 측정값 story 를 체중 기록으로 읽어 `measurements_*` 가 들어옴(2.0 schema 에 measurement 가 없음), ListenBrainz 2022 의 `event_type` 이 최신 버전의 `thanks`·personal recommendation 값을 받지 않음. (나) 결과가 DB 에 저장되지 않는 story 29: 공유 이미지, XSPF 내려받기, 실시간 follow. (다) 표시가 story 의 요청이 쓰는 것을 다 담지 않음 15, 사용자의 쓰기 권한이 없는 catalog 표도 column 만 있으면 셈해짐이 여기 든다. (라) 조건 1 의 API 판정이 지원한다고 했지만 API 로 못 함 15: ListenBrainz 2022 API 는 recording id 를 곡 이름으로 바꾸지 못하고, wger 판정은 API 에 없는 `manage.py` 를 도구로 들었다.
- **요청이나 초기 데이터가 어긋남 (50).** 요청이 story 보다 더 요구함 19, 사실이 앱에 넣어지지 않았거나 앱이 함께 싣는 catalog row 가 더해짐 27(wger U1-081 의 기대값 6 과 조건 2 의 운동 52 개), 요청이 두 가지로 읽힘 4.
- **채점·앱·실행 환경의 결함 (13).** 직접 확인한 것: ListenBrainz 조건 1 의 확인 SELECT 가 조건 1 DB 에 없는 `public.playing_now` 를 읽어 그 표에 기대는 요청 둘(U1-007·U1-335)은 무엇을 해도 실패한다, 조건 3 의 U1-308 은 state 검사를 모두 통과했는데 바깥 서비스 대역이 호출을 받지 않아 실패했고 U1-181 도 대역이 호출을 0 번 받아 실패했다(subagent 는 U1-182 도 같다고 읽었고, 이 옮긴 앱이 바깥 playlist 를 app state 로 두어 대역을 부르지 않는다고 본다), wger U1-027 은 공식대로 1773.25 를 답했고 기대값 1773 과 소수점에서 갈렸다, wger 조건 3 U1-069 는 검사 둘을 통과했는데 운동 type 을 바꾼 것이 요청 밖의 변경으로 잡혔다, 위 공유 메모리 오류(U1-121). subagent 만 읽은 것: wger 조건 3 U1-196 의 비슷한 요청 밖 변경, ListenBrainz 조건 3 의 기기 없는 runtime 쓰기 시간 초과(U1-008·U1-009)와 내보내기 worker 가 빈 곡 목록을 보냄(U1-186).
- **agent 의 잘못 (20).** statement 나 호출을 잘못 씀 13(그 가운데 하루의 경계를 US Pacific 대신 UTC 로 잡음 5), 요청을 달리 읽음 3, 답하기 전에 멈춤 3, 앱이 맞게 거절한 쓰기를 우회하지 못함 1.

## Joplin 의 막대와 눈금의 간극 (결과를 본 뒤의 분석)

> 이 절의 수는 아래 고침 전의 것이다. 사용자가 분석을 보고 원격 디버깅 포트와 플러그인 창의 Node.js 접근을 Joplin 의 API 쪽에서 빼기로 정해 Figure 2 를 다시 판정했다(`../story_support/results.md` §Joplin 의 API 판정을 앱 안에서 코드를 실행하는 길 없이 다시 함). 그 뒤 63 개 공통 story 에서 눈금은 Original 24, Ported 29, Built 43(실제 앱의 지원 집합 53)이고, 실행 전에 자리가 없다고 정한 요청은 그 가운데 14 / 16 / 14 개다(셈은 같은 script). 남은 것은 아래 (2) 돌고 있는 데스크톱·휴대폰 앱의 상태와 (3) 처음 상태에 없는 데이터다.
>
> 2026-12-03, 사용자가 Joplin 은 왜 agent 의 성공률과 이론적 상한(Figure 7 의 눈금)의 차이가 이렇게 큰지 물어 한 분석이다. 채점과 눈금은 바꾸지 않는다. 셈은 dataact `.context/joplin-gap/joplin_gap.py` 가 casablanca 의 `runs/joplin-c{1,2,3}-20261201/grades.jsonl` 과 `joplin/checks.c{12,3}/rows.jsonl` 의 사본으로 낸다. 확인 SELECT 파일에 행이 없는 요청은 실행 전에 자리가 없다고 정한 요청이다.

간극은 agent 보다 눈금에서 온다. 눈금이 지원된다고 센 story 가운데 실행 전에 자리가 없다고 정한 요청, 곧 어떤 실행도 성공할 수 없는 요청이 Original·Ported 41 개 중 26 개, Built 의 실제 지원 집합 55 개 중 15 개다. 요청별 판정(`inputs/feasible_sets.json`)으로 보아도, 눈금이 센 story 가운데 불가능한 몫이 Joplin 은 Original·Ported 68%, Built 35% 이고 다른 다섯 앱은 0–26% 다. 해낼 수 있는 요청에서 agent 가 해낸 몫(같은 파일의 `run` ÷ `feasible`, 뜻의 자리 검사 전 채점)은 Joplin 이 83 / 80 / 92% 로, 다른 앱(Zotero Original 52% 를 빼면 83–97%)과 같다.

| 65 개 공통 story | Original | Ported | Built |
|---|---:|---:|---:|
| 눈금 | 41 | 41 | 56 (실제 앱의 지원 집합 55) |
| 그 가운데 실행 전에 자리가 없다고 정한 요청 | 26 | 26 | 15 |
| 그 가운데 해낼 수 있는 요청 / 해낸 요청 | 15 / 5 | 15 / 7 | 40 / 30 |
| 눈금 밖에서 해낸 요청 | 5 | 6 | 0 |
| 막대 | 10 | 13 | 30 |

- **Original·Ported 의 26 개가 눈금에 든 까닭.** Figure 2 의 v1.4.10 API 판정(`../story_support/apps/joplin/api_set/feasible/api_support*.json`)은 그 릴리스의 operation 170 개를 모두 쓸 수 있다고 보고 판정했다. 조건 1 agent 는 그 가운데 headless 터미널 앱이 여는 Data REST API 경로와 명령만 함수로 받는다(`scripts/joplin_functions.py`). 26 개는 셋으로 갈린다. (1) 노트의 저장된 버전 12(U1-088·089·090·094–097·114–118): Figure 2 는 모두 Electron 데스크톱 앱의 원격 디버깅 포트(O0168, 앱 안에서 JavaScript 를 돌려 모든 표에 닿음)로만 지원된다고 봤다. v1.4.10 의 REST API 에는 revision 경로가 없고, Ported 의 State catalog 는 `joplin.revisions` 를 읽기만 하게 둔다. 읽는 요청이 기대는 저장된 버전은 넣는 단계가 건너뛰어, 처음 상태에는 Daily journal 의 96 개만 있다. Built 는 12 개 가운데 10 개를 해냈다. (2) 돌고 있는 데스크톱·휴대폰 앱의 상태 9(외부 편집기 감시 U1-003·004·025·026, 열린 노트 U1-033·034, 선택한 노트 U1-141, 휴대폰이 다시 켜진 뒤의 알림 U1-083·085): Figure 2 는 데스크톱 앱에서만 도는 REST 서비스(`/services/externalEditWatcher`·`/services/resourceEditWatcher`) 4, 플러그인 API 1, 노트 REST 4 로 판정했다. 실험의 headless 터미널 앱에서는 외부 편집기 서비스가 404 를 돌려주고(조건 1 의 U1-003), 열린 노트·선택한 노트·휴대폰의 알림이 어느 표에도 없다. (3) 처음 상태에 없는 데이터 5(다른 profile 의 암호화 U1-014, 항목마다 암호화한 키 U1-018, 새 마스터 비밀번호 U1-021, Android 공유로 받을 메일 U1-030, 첨부 파일의 내용 U1-072). 26 개 가운데 18 개는 Figure 2 가 조건 1 agent 가 부를 수 없는 통로(원격 디버깅 포트 12, 데스크톱 전용 서비스 4, 플러그인 1, Android 공유 1)로 판정했다.
- **Ported 눈금이 Original 눈금과 같은 까닭.** Ported 눈금(빨간 선)은 그 릴리스의 API 가 지원하는 story 를 모두 담는데, Joplin 에서는 State catalog 판정과 그 릴리스가 가진 항목이 API 밖의 story 를 하나도 더하지 않았다. 그래서 두 눈금이 같은 41 개이고, Ported 눈금도 위 26 개를 센다.
- **Built 의 15 개.** 넣는 단계가 대조 호출을 통과한 채 빠뜨린 사실에 기대는 요청 5(U1-077·085·092·094·103, §Joplin 의 "대조 호출이 통과시킨 넣기 잘못"), 실제 Built 앱의 `joplin.folders` 에 상위 노트북 column 이 없어 노트북을 옮기지 못함 3(U1-005·006·010), 앱만 바꾸는 마스터 키 3(U1-018·021·022), 앱 밖 데이터 3(U1-011·030·122), 공유 서버 없음 1(U1-158).
- **해낼 수 있었는데 놓친 요청.** Original 10 개의 원인 판정은 composed 6, misread 1, no_place 2(U1-010 은 v1.4.10 에 없는 휴지통으로 옮기라는 요청, U1-019 는 키마다의 마스터 비밀번호가 기록되지 않음), disputed 1 이다. Ported 8 개는 composed 7·misread 1, Built 10 개는 composed 7·misread 1·refused 2 이고, refused 둘(U1-025·026)은 기기가 10 초 안에 답하지 않아 모든 시도가 되돌려진 실행이다. 시간대를 잘못 잡은 실수(UTC 와 US Pacific)가 여러 조건에 되풀이된다(U1-019·089·091·092).

## 요청별 trajectory 지원 추정치 (20261201 최종 실행)

> Figure 7 은 이 절의 추정치를 그리지 않는다. Figure 7 의 눈금은 Figure 2 의 판정이고(`../../REQUIREMENTS.md` §논문 서술 의 Figure 7 줄, 2026-12-02), 지금의 값은 아래 §Figure 7 의 현재 Figure 2 눈금 이 갖는다. 이 절의 요청별 판정과 재실행 기록은 보존한다.

기대 결과와 앞선 실패를 보고 한 번 더 시도한 실행을 현재 채점으로 판정하고, 답이 도구 출력에서 계산됐는지와 trajectory 가 없다는 이유를 별도 호출로 검사했다. 새 전체 실행 대상 164건은 모두 실행을 마쳤다. Joplin c2 U1-047 은 변경 이력 조회 출력이 약 414만 자가 되어 입력 한도를 넘었으나, 오류 기록을 보존한 뒤 같은 설정으로 재실행해 정상 종료했다. 정상 종료와 요청 성공은 다르며, 성공 여부는 채점 결과를 따른다. casablanca 작업은 `ss-fz-full`, `ss-fz-resume`, `ss-fz-joplin-retry` 이다.

원본은 casablanca `story_success/runs/feasibility/feasible_sets.json` 이고, 사본은 `inputs/feasible_sets.json` 이다. 그림의 모집단은 `inputs/feasibility_population.json` 에 기록했다. 최초 집계는 등록된 제외 뒤 658개 요청 × 세 조건에서 실행·채점 대기 0건, 미결정 29건이었다. 사용자의 추가 요청에 따라 29건을 원래 문맥·인터페이스·초기 상태·기록으로 재검토해 **가능 7건, 현재 등록된 결과로 가는 grounded trajectory 없음 22건, 미결정 0건**으로 결정했다. 아래는 결정 뒤의 지원 수이며 조건마다 수평선 하나로 그린다. 이는 증명된 상한이 아니며, 두 호출의 동의도 오판할 수 있다.

| 앱 | 평가 요청 | Original | Ported | Built |
|---|---:|---:|---:|---:|
| Immich | 125 | 62 | 63 | 95 |
| ListenBrainz | 134 | 61 | 61 | 100 |
| wger | 134 | 52 | 54 | 111 |
| Tasks.org | 128 | 11 | 85 | 108 |
| Zotero | 35 | 25 | 25 | 29 |
| Joplin | 102 | 24 | 25 | 64 |

**Zotero Original>Ported 교정 (사용자 후속 질문).** 최초 결정 그림의 26 대 25 차이는 U1-063 (`10.0.7#15/3`) 한 건뿐이었다. 요청은 Obsidian이 마지막으로 읽은 10월 1일 08:00 이후 **본문이 바뀐** PDF를 찾는 것이지만, 두 oracle 시도 모두 변경 시각·이전 본문 증거 없이 `fulltextItems` 색인이 있는 세 파일을 골랐다. Original의 computed 판정은 스스로 “loose stand-in”이라고 쓰면서 이를 승인했고 Ported의 판정은 같은 대체 규칙을 거절했다. Original에서 추가로 확인한 파일·캐시·이력도 변경 사실을 제공하지 않았다. 별도 독립 검토 둘이 양쪽에서 근거 있는 경로가 없음을 확인해, 기존 원본을 보존한 `inputs/feasibility_corrections.json` 으로 잘못 승인한 Original witness만 제외했다. 따라서 최종 지원 추정치는 **Original=Ported=25/35 (71.4%)**다. 수를 강제로 같게 만든 것이 아니라 동일 요청·판정 기준의 불일치를 고친 것이다. 기존 29개 미결정 재판정과 이 추가 교정은 별도 기록이다. 새 computed 판정은 반환값뿐 아니라 그 값을 선택한 규칙의 근거도 요구한다.

재검토는 GPT-6.1 Sol · high 의 앱별 독립 호출과 별도 확인 호출이 맡았다. 추가 확인을 요구하거나 판정이 갈린 8건은 새 근거를 포함한 세 번째 독립 호출로 확인했다. `inputs/feasibility_resolutions.json` 은 각 호출의 세션 ID·내용·SHA256, 요청 문맥, 원본 판정·모집단 해시, 읽기 전용 진단과 재실행 기록을 담는다. 기존 원본 미결정 사본은 수정하지 않고 이 파일의 합의한 판정을 덧씌운다. 제외된 요청의 원본 미결정 6건은 그림의 모집단 밖이며 이 29건에 섞지 않았다.

가능 7건 가운데 4건은 이미 기록에 grounded witness가 있었다: ListenBrainz c1 U1-071(원래 문맥의 Pacific 시간대), Tasks.org c2 U1-104(지정 장소 좌표 읽기), Joplin c3 U1-002(선언된 external_edits 상태 읽기)·U1-016(활성 암호화 키 읽기). 나머지 3건은 같은 Opus 5.5 · high, runner·도구·초기 상태·채점으로 별도 재실행해 통과했다: ListenBrainz c3 U1-109(요청하지 않은 선택 메모 생략), Zotero c1 U1-018(3.0.8이 받는 libraryID_KEY 링크), Joplin c3 U1-019(실제 master_keys·encryption_requests 문서와 전체 요청 이력 확인). 마지막 건의 첫 재실행은 불변성 문서를 읽지 않고 인용해 근거 판정에서 탈락했고, 그 기록도 보존한 뒤 필요한 문서를 실제로 읽는 경로가 채점과 computed 검사를 모두 통과했다. 실행 폴더는 casablanca `runs/feasibility-resolution-replays-20261201/` 및 `runs/feasibility-resolution-joplin-proof-20261201/` 이다.

22건은 모두 앱 기능 자체가 불가능하다는 뜻은 아니다. **기대 결과 불일치 5건**은 별도로 표시했다: Immich c3 U1-176은 최신 스캔 필드의 10월 19일과 등록 답 10월 12일이 다르고, Tasks.org c3 U1-084는 요청한 목록 삭제 자체는 됐으나 초기 목록 수가 6개라 기대한 8→7개 대신 6→5개가 된다. Zotero U1-082의 세 조건은 누락된 컬렉션 이름뿐 아니라 설명의 기대 관계와 실제 SQL 검사가 서로 반대다. 요청의 일부만 달성하거나 SQL 허점을 이용한 통과를 전체 성공 증거로 세지 않았다. **runtime 동작 불가 2건**(ListenBrainz c3 U1-008, Zotero c3 U1-015)은 장치 확인이 필수인 쓰기인데 runner의 장치 인증 맵이 비어 있어 커밋할 수 없다. 나머지 15건은 요청 대상의 식별·선택·화면의 이미지 버전·검색 결과 등 필요한 관측이나 연산이 제공되지 않는다. 이 결함들을 숨기거나 성공률 채점을 바꿔 지원 수를 맞추지 않았다.

`scripts/figure_bound.py` 가 원본·모집단·재검토 기록의 해시와 독립 판정 동의, 미결정 0건을 검사한 뒤 Figure 7의 눈금만 갱신했다. 기존 성공률·구간·분모·성공 수와 Figure 2 참고 메타데이터는 보존했다. 성공한 실험 실행은 가능 trajectory에 포함되므로 모든 막대는 지원 눈금 이하다. Figure 2는 전체 user story에 대한 기존 추정치를 유지하며, Figure 7은 같은 feasibility 원칙을 구체적인 평가 요청과 실제 앱에 적용한다. 두 그림의 모집단위가 달라 백분율이 같아야 하는 것은 아니다. 종전 임시 Figure 2 참고 눈금에 대한 아래의 분석은 당시 결과의 이력으로 남긴다.

## Figure 2 빨간 선과 옮긴 앱의 차이 (결과를 본 뒤의 분석과 고침)

> 2026-12-03, 사용자가 "Immich·ListenBrainz·wger·Joplin 에서 Original 과 Ported 의 실행 차이는 작은데 LLM 상한(눈금)의 차이는 크다"며 이유를 물어 한 분석과, 그 뒤 사용자가 정한 고침(`../../REQUIREMENTS.md` §논문 서술 의 Figure 2 빨간 선 줄). 막대와 채점, Original·Built 눈금은 바꾸지 않았다. 분석 script 는 dataact `.context/gain-split/`(커밋하지 않음), 고침은 `../story_support/scripts/trajectory.py` 의 `setup_feasible`(`red`)과 `feasible.py` 의 `ported`·`release`.

**찾은 것.** 고치기 전 Ported 눈금은 Figure 2 빨간 선의 반절 지점 값이었고, 빨간 선은 그 릴리스가 가진 항목에 더해 API 순서로 그때까지 들어온 story 가 최신 버전 기준으로 표시한 항목까지 그 릴리스의 state 로 쳤다. 최신 버전에서 데이터 구조가 바뀐 앱에서는 이 항목이 그 릴리스에 없던 기능의 story 를 지원된다고 셈하게 했다(Joplin v1.4.10 의 "하위 노트북째 지우기" story 가 최신 버전의 `notes.deleted_time` 을 가져와 휴지통 story 9 개가 셈해짐; wger 2.0 의 `manager_slot.day_id` 등 2.5 이후 routine 구조, Immich `asset.visibility`, ListenBrainz `user_timeline_event.metadata`). 그래서 요청마다 실제 앱으로 판정한 상한(`inputs/feasible_sets.json`)과 실행은 두 조건이 거의 같은데 눈금만 벌어졌다.

| 앱 | 고치기 전 눈금 Original / Ported | 요청 단위 상한 Original / Ported (그 모집단) | 막대 Original / Ported | 빨간 선이 API 밖에서 더 센 story: 그 릴리스 자체로 설명됨 / 물려받은 항목이 있어야 셈해짐 |
|---|---|---|---|---|
| Immich | 62 / 77 (118) | 70 / 71 (149) | 52 / 55 (125) | 3 / 47 |
| ListenBrainz | 106 / 150 (229) | 60 / 60 (132) | 83 / 87 (229) | 16 / 28 |
| wger | 64 / 111 (204) | 52 / 54 (133) | 45 / 50 (204) | 12 / 35 |
| Joplin | 41 / 55 (65) | 18 / 19 (63) | 10 / 13 (65) | 0 / 14 |
| Tasks.org | 3 / 117 (124) | 11 / 82 (124) | 2 / 71 (124) | 95 / 19 |
| Zotero | 19 / 30 (35) | 25 / 24 (33) | 9 / 17 (35) | 0 / 11 |

(마지막 열은 Figure 2 의 전체 story 위에서 센 것이다. 물려받은 항목이 있어야 셈해진 story 가운데 요청 단위 판정이 가능이라고 본 것은 Immich 2/14, ListenBrainz 1/14, wger 5/23, Joplin 4/13 이었다; 나머지는 평가 표본 밖이거나 판정 없음.)

**고침 (@user 2026-12-03).** 빨간 선은 측정 릴리스마다 그 릴리스의 API 가 지원하는 story, 그 릴리스가 가진 항목만으로 되는 story, 그 릴리스를 옮긴 state spec 으로 판정해 되는 story 를 센다. 새로 판정한 것은 다른 측정 릴리스의 375 개(따로 옮긴 state spec 으로)와 여섯 앱 반절 지점의 280 개(조건 2 agent 가 받은 State catalog, `inputs/ported_catalog/` 로; 대상은 API 가 지원하지 않는 story 가운데 고치기 전 빨간 선이 센 것이고, 그 밖의 story 는 따로 옮긴 state spec 의 판정(지원되지 않음)을 그대로 쓴다)이다. 판정은 Figure 2 의 릴리스 판정과 같은 절차(claude-opus-5-5, effort high; 판정·확인·다시 판정·다시 확인, 지원된다는 판정은 trajectory 로 재확인)이고 Claude 호출은 248 번이었다(dataact 5c478d88). State catalog 로 지원된다고 판정된 것은 Immich 5/50, ListenBrainz 11/44, wger 2/47, Joplin 0/14, Tasks.org 102/114, Zotero 0/11 이다. 지원되지 않는다는 판정의 이유는 그 릴리스에 없는 기능이다(Joplin 의 휴지통, Zotero 3.0.8 의 문서 인식과 리더 링크).

| 앱 | Figure 2 빨간 선 (반절 지점, 전체 story) | Figure 7 Ported 눈금 | Original 눈금 | 막대 Ported |
|---|---|---|---|---|
| Immich | 231 → 186 / 379 | 77 → 63 / 118 (53.4%) | 52.5% | 44.0% |
| ListenBrainz | 150 → 117 / 229 | 150 → 117 / 229 (51.1%) | 46.3% | 38.0% |
| wger | 111 → 66 / 204 | 111 → 66 / 204 (32.4%) | 31.4% | 24.5% |
| Tasks.org | 117 → 105 / 124 | 117 → 105 / 124 (84.7%) | 2.4% | 57.3% |
| Zotero | 30 → 19 / 35 | 30 → 19 / 35 (54.3%) | 54.3% | 48.6% |
| Joplin | 55 → 41 / 65 | 55 → 41 / 65 (63.1%) | 63.1% | 20.0% |

열여덟 막대는 모두 눈금 아래다. Zotero 의 Ported 는 State catalog 판정이 지원되지 않는다고 본 story 의 요청 가운데 몇을 해냈다: 요청이 story 보다 좁아(예: "자동으로 만든 항목의 제목"을 부모 항목에서 읽음) story 단위 판정보다 쉽다. 빨간 선의 정의가 바뀌어 이 선과 그 릴리스까지 들어온 story 수의 차이도 바뀌었다: 반절 지점에서 Immich +4, ListenBrainz +8, wger −3, Joplin −5, Zotero 0, Tasks.org +45 (`../story_support/apps/<앱>/api_set/trajectory.json` 의 `steps[].exoapp`·`x`).

## Figure 7 의 현재 Figure 2 눈금 (2026-12-02 사용자 결정)

> 아래 표들의 original stories 눈금은 빨간 선을 고치기 전의 값이다. 지금 값은 §Figure 2 빨간 선과 옮긴 앱의 차이.

### Joplin 의 Figure 2 를 앱 안에서 코드를 실행하는 길 없이 다시 판정한 뒤 (2026-12-03 21:00)

Joplin 의 API 판정을 원격 디버깅 포트와 플러그인 창의 Node.js 접근 없이 다시 해(`../story_support/results.md` 같은 날 절), Joplin 의 공통 story 가 65 개에서 63 개가 됐다. 빠진 U1-022·U1-055 는 Original·Ported 가 해냈고 Built 는 U1-055 만 해냈다. 채점은 바꾸지 않았다. `scripts/shared_counts.py` 와 `token_use.py --figure7` 을 casablanca 에서 다시 돌렸고(사본 `runs/figure7_counts-20261203c.json`, sha256 은 `outputs_sha256.json`), 다른 다섯 앱의 수는 그대로다.

| 앱 | 막대 분모 | 성공 수 (Original / Ported / Built) | 눈금 (Original / Ported / Built) | 지원 집합 밖 성공 (Original / Ported / Built 실제 앱) |
|---|---:|---:|---:|---:|
| Joplin | 63 | 8 / 11 / 29 | 24/63 · 29/63 · 43/63 | 4 / 5 / 0 |

- 여섯 앱 합계는 1,034 개 중 299 / 395 / 696 개(28.9 / 38.2 / 67.3%)이고, 초록의 배수는 696 ÷ 299 = 2.33 이다. §6 의 짝 지은 수 가운데 Ported 가 놓친 20, 더 해낸 116(그 가운데 Figure 2 의 API 지원 집합 밖 79), Built 가 더 해낸 434 와 그 가운데 Original 의 원인이 `no_place` 인 356, 앱을 넓힐 때 받지 않은 176 은 그대로다. Built 의 실패는 338 개, 그 가운데 `no_place` 와 `disputed` 가 아닌 원인은 147 개다.
- 토큰(두 조건이 다 해낸 story): 281 → 279 개, Ported 가 더 싼 story 183 개, 요청당 비용 중앙값 $0.0054 대 $0.0074 는 그대로다. Joplin 은 9 → 7 개, 비용 비 중앙값 0.74 → 0.61 이다.
- 측정 릴리스의 Figure 2 가로축 자리는 Joplin 이 46/65 에서 27/63 으로 당겨져, 여섯 앱에서 34%(wger)–54%(Zotero)다.

### Immich 를 모든 story 로 (2026-12-03 19:00)

Immich 의 150 개 밖 328 요청 × 세 조건도 채점해(`runs/immich-c{1,2,3}-20261203`, 뜻의 자리 검사 포함, `scripts/grade_folders.sh`), Figure 7 의 Immich 를 공통 story 379 개로 바꿨다(`scripts/shared_counts.py` 의 `DATES`·`SAMPLE`). 이제 여섯 앱 모두 공통 story 로 센다.

- 확인 SELECT (`../../REQUIREMENTS.md` §평가 의 2026-12-03 줄, 원칙 6 의 예외): Original·Ported 표는 150 개 밖 220 요청을 새 규칙으로 다시 썼다. Built 표는 새 규칙이 바꿀 수 있는 74 요청만 다시 쓰고(옛 확인 SELECT 가 작업·요청 대기 표, workflow, status·pending column, 자리표시를 읽거나 옛 쓰기에서 검토 대기로 남은 것; 코드의 패턴 검사로 고름), 나머지 242 요청은 옛 확인 SELECT 를 `checks.c3.outside150` 에서 되살렸다(`scripts/checks.py restore`, 빠진 것 0). 다시 쓴 74 요청: U1-060 U1-093 U1-095 U1-102 U1-106 U1-107 U1-108 U1-109 U1-114 U1-115 U1-125 U1-136 U1-146 U1-147 U1-193 U1-221 U1-224 U1-226 U1-227 U1-229 U1-234 U1-235 U1-237 U1-247 U1-322 U1-328 U1-341 U1-345 U1-366 U1-373 U1-374 U1-380 U1-389 U1-429 U1-432 U1-435 U1-455 U1-456 U1-466 U1-479 U1-480 U1-481 U1-482 U1-484 U1-486 U1-487 U1-489 U1-493 U1-510 U1-511 U1-512 U1-516 U1-525 U1-526 U1-527 U1-530 U1-531 U1-533 U1-534 U1-535 U1-536 U1-537 U1-538 U1-539 U1-540 U1-542 U1-543 U1-545 U1-546 U1-547 U1-548 U1-554 U1-557 U1-559. U1-328 은 정답 statement 하나가 한 시간 넘게 끝나지 않아 그 query 를 취소했고(`pg_cancel_backend`), 검토 대기로 남아 Built 에서 확인 SELECT 가 없는 요청 하나다. 뜻이 다른 자리로 대신한 성공은 채점의 뜻의 자리 검사가 걸렀다(실패로 바꾼 것 Original 8, Ported 8, Built 13).
- Built 확인 SELECT 파일(`immich/c3/checks.jsonl`): 477 행, 확인 SELECT 233, 자리 없음 114 + 손으로 정한 57, 검토 대기 1, 행 없음 1.
- 채점(478 요청, 성공 수 Original / Ported / Built): 177 / 189 / 311; 코드만으로는 187 / 202 / 325.
- Figure 7 의 눈금은 그 뒤 Ported 눈금을 그 릴리스 자체의 state 로 다시 낸 Figure 2 빨간 선의 고침(dataact 81418138, 아래 §Figure 2 빨간 선과 옮긴 앱의 차이)을 따른다.

| 앱 | 막대 분모 | 성공 수 (Original / Ported / Built) | 눈금 (Original / Ported / Built) | 지원 집합 밖 성공 (Original / Ported / Built 실제 앱) |
|---|---:|---:|---:|---:|
| Immich | 379 | 152 / 159 / 265 | 181/379 · 186/379 · 337/379 | 13 / 10 / 28 |
| ListenBrainz | 229 | 83 / 87 / 138 | 106/229 · 117/229 · 178/229 | 14 / 2 / 23 |
| wger | 204 | 45 / 50 / 148 | 64/204 · 66/204 · 157/204 | 7 / 9 / 12 |
| Tasks.org | 124 | 2 / 71 / 93 | 3/124 · 105/124 · 116/124 | 1 / 6 / 4 |
| Zotero | 35 | 9 / 17 / 23 | 19/35 · 19/35 · 25/35 | 3 / 6 / 2 |
| Joplin | 65 | 10 / 13 / 30 | 41/65 · 41/65 · 56/65 | 5 / 6 / 0 |

열여덟 막대가 모두 눈금 아래다. 합계는 1,036 개 중 301 / 397 / 697 개(29.1 / 38.3 / 67.3%)이고, 초록의 배수는 697 ÷ 301 = 2.32 다. §6 의 짝 지은 수(`figure7_counts.json`, 여섯 앱 합): Ported 는 Original 이 해낸 301 개 가운데 20 개를 놓치고, Original 이 못 한 116 개를 해내며 그 가운데 79 개는 Figure 2 의 API 지원 집합 밖이다. Built 가 Original 보다 더 해낸 434 개 가운데 356 개(82%)는 Original 의 실패 원인이 `no_place` 이고, 그 356 개 가운데 176 개(49%)는 앱을 넓힐 때 받지 않은 story 다. Built 의 실패 339 개 가운데 147 개는 `no_place` 와 `disputed` 가 아닌 원인이다. 판정 호출이 정한 story 는 한 조건에서 많아야 44 개(ListenBrainz Built)이고, 코드만으로 채점하면 성공률이 많아야 11.8 점(wger Original) 달라진다.

토큰(`scripts/token_use.py --figure7`, casablanca `runs/token_use-figure7.json`): 두 조건이 다 해낸 281 story 가운데 Ported 가 183 개에서 싸고, 요청당 비용 중앙값은 $0.0054 대 $0.0074 다. 앱마다 비용 비(Ported/Original)의 중앙값은 Immich 0.58(145 개, 범위 0.07–13.30), ListenBrainz 1.09(77), wger 0.61(39), Tasks.org 2.27(2), Zotero 0.45(9), Joplin 0.74(9) 다.

서버 부하(`harness/server_load.py summary --figure7`, `pooled --figure7`, casablanca `server_load/pooled.figure7.json`): Immich 의 150 개 밖 요청은 새로 쟀다. 처음 잴 때 Original 의 다시 보내기가 채점 폴더에 없는 `functions.json` 을 찾다 98 요청에서 실패해, 실행이 있는 폴더에서 읽게 고치고(dataact 4238d64d) 그 요청만 다시 쟀다. 다시 보낸 결과가 원래와 같은 232 요청(Immich 139 / 145, ListenBrainz 60 / 74, wger 33 / 38)에서, 서버 CPU 시간 합은 164 개에서 state-centric 앱이 적고, 중앙값은 73.7 ms 대 247.2 ms 다. 앱 서버 몫은 217 개, DB 몫은 123 개에서 적다.

### 뜻의 자리 검사와 2026-12-03 Figure 2 재판정을 반영한 갱신 (2026-12-03 11:20)

여섯 앱의 성공한 실행을 모두 뜻의 자리 검사(아래 §자리를 거쳤는지 다시 읽은 채점)로 다시 읽은 채점으로, 눈금은 사용자가 관리자만 하는 쓰기를 S story 로 센 Figure 2 재판정(`inputs/figure2_bound.json` dataact db076aa2, `inputs/shared_stories.json` f74b244e)으로 다시 낸다. ListenBrainz 는 공통 story 가 229 개, wger 는 204 개가 됐다. Immich 의 눈금은 그 뒤 v1.105.1 재판정(`GET /api/memories` 설명을 고친 뒤, dataact 5e2c9c54·695685bd, 공통 story 381 → 379)을 반영했다. Immich 는 나머지 확인 SELECT 다시 쓰기와 채점이 끝날 때까지 앞 150 개에서 낸 125 개 막대를 쓰고, 그 150 개 채점에도 같은 검사를 돌렸다(`immich-c{1,2,3}-20261201`, 실패로 바뀐 실행 3 / 3 / 6 개). 셈은 `scripts/shared_counts.py` 가 casablanca 의 채점 폴더에서 `figure7_counts.json` 으로 내고, 그림 데이터는 `scripts/figure_shared.py` 가 그 파일과 `scripts/figure2_ticks.py` 의 눈금으로 낸다(`run.py repro-check` 가 `figure_shared.py --check` 로 대조).

| 앱 | 막대 분모 | 성공 수 (Original / Ported / Built) | 눈금 (Original / Ported / Built) | 지원 집합 밖 성공 (Original / Ported / Built 실제 앱) |
|---|---:|---:|---:|---:|
| Immich | 125 | 52 / 55 / 84 | 62/118 · 77/118 · 337/379 | 3 / 3 / 9 |
| ListenBrainz | 229 | 83 / 87 / 138 | 106/229 · 150/229 · 178/229 | 14 / 1 / 23 |
| wger | 204 | 45 / 50 / 148 | 64/204 · 111/204 · 157/204 | 7 / 4 / 12 |
| Tasks.org | 124 | 2 / 71 / 93 | 3/124 · 117/124 · 116/124 | 1 / 0 / 4 |
| Zotero | 35 | 9 / 17 / 23 | 19/35 · 30/35 · 25/35 | 3 / 0 / 2 |
| Joplin | 65 | 10 / 13 / 30 | 41/65 · 55/65 · 56/65 | 5 / 3 / 0 |

열여덟 막대가 모두 눈금 아래다. 지원 집합 밖 성공은 공통 story 위에서 세고, Built 의 마지막 열은 실제로 만든 앱의 지원 집합(`sets.random`) 기준이다. 이 수는 논문에 쓰지 않는다(다른 세션이 전한 사용자 목표: 눈금이 Figure 2 와 맞고 막대가 눈금을 넘지 않으며 단서를 줄인다). 합계는 782 개 중 201 / 293 / 516 개다.

같은 집단에서 §6 의 짝 지은 수(`figure7_counts.json`, 여섯 앱 합): Ported 는 Original 이 해낸 201 개 가운데 14 개를 놓치고, Original 이 못 한 106 개를 해내며 그 가운데 78 개는 Figure 2 의 API 지원 집합 밖이다. Built 가 Original 보다 더 해낸 346 개 가운데 286 개(83%)는 Original 의 실패 원인이 `no_place` 이고, 그 286 개 가운데 134 개(47%)는 앱을 넓힐 때 받지 않은 story 다. Built 의 실패 266 개 가운데 119 개는 `no_place` 와 `disputed` 가 아닌 원인이다. 판정 호출이 정한 story 는 한 조건에서 많아야 44 개(ListenBrainz Built)이고, 코드만으로 채점하면 성공률이 많아야 11.8 점(wger Original, 69 대 45) 달라진다.

토큰(`scripts/token_use.py --figure7`, casablanca `runs/token_use-figure7.json`): 두 조건이 다 해낸 187 story 가운데 Ported 가 117 개에서 싸고, 요청당 비용 중앙값은 $0.0053 대 $0.0060 이다. 앱마다 비용 비(Ported/Original)의 중앙값은 Immich 0.63(51 개, 범위 0.07–7.96), ListenBrainz 1.09(77), wger 0.61(39), Tasks.org 2.27(2), Zotero 0.45(9), Joplin 0.74(9) 다.

서버 부하(`harness/server_load.py summary --figure7`, `pooled --figure7`, casablanca `server_load/pooled.figure7.json`): 세 앱의 둘 다 해낸 요청 가운데 다시 보낸 결과가 원래와 같은 141 개(Immich 48 / 51, ListenBrainz 60 / 74, wger 33 / 38)에서, 서버 CPU 시간 합은 106 개에서 state-centric 앱이 적고, 중앙값은 73.6 ms 대 235.2 ms 다. 앱 서버 몫은 126 개, DB 몫은 88 개에서 적다. 새로 잰 요청은 없고, 앞서 잰 측정을 이 집단과 뜻의 자리 검사를 거친 채점으로 다시 골랐다. 세 casablanca 산출물의 sha256 은 `outputs_sha256.json` 이 갖고 `run.py repro-check` 가 casablanca 에서 대조한다.

### 뜻의 자리 검사 전의 막대 (2026-12-03 오전, 53 개 검토의 출처)

> 이 표는 뜻의 자리 검사 전의 채점과 2026-12-03 Figure 2 재판정 전의 눈금으로 낸 수이고, Figure 7 은 이 수를 그리지 않는다(지금의 수는 위 절). 막대가 눈금을 넘은 네 경우(wger Original·Built, Tasks.org Original, Zotero Built)의 지원 집합 밖 성공 15 + 25 + 9 + 4 = 53 개가 아래 §자리를 거쳤는지 다시 읽은 채점 이 검토한 요청이다.

ListenBrainz와 wger는 각각 258개와 225개 요청을 세 조건 모두 실행하고 채점했다. 표는 그중 Figure 2와 공유하는 story를 센다. Tasks.org, Zotero, Joplin도 같은 공통 집합 규칙을 적용하고, Immich는 앞 150 개 표본의 125개다. 보조 판정 완료 여부, story ID와 요청 ID의 일치, seed 100의 중복·누락 여부를 확인했다. 다섯 앱의 이 채점은 각 채점 폴더의 `grades.before-place.jsonl` 에 남아 있다.

| 앱 | 막대 분모 | 성공 수 (Original / Ported / Built) | 눈금 (Original / Ported / Built) | 지원 집합 밖 성공 (Original / Ported / Built 실제 앱) |
|---|---:|---:|---:|---:|
| Immich | 125 | 54 / 57 / 90 | 57/118 · 75/118 · 310/381 | 5 / 2 / 6 |
| ListenBrainz | 228 | 90 / 96 / 152 | 104/228 · 147/228 · 176/228 | 19 / 4 / 20 |
| wger | 202 | 63 / 66 / 156 | 62/202 · 97/202 · 146/202 | 15 / 11 / 25 |
| Tasks.org | 124 | 10 / 72 / 95 | 1/124 · 116/124 · 113/124 | 9 / 0 / 7 |
| Zotero | 35 | 13 / 20 / 28 | 19/35 · 26/35 · 24/35 | 6 / 3 / 4 |
| Joplin | 65 | 14 / 14 / 33 | 41/65 · 53/65 · 54/65 | 6 / 4 / 1 |

지원 집합 밖 성공은 공통 story 위에서 센다. Built의 마지막 열은 실제 앱 지원 집합(`sets.random`) 기준이고, Built 눈금은 그 집합과 무관한 Figure 2의 10,000개 무작위 순서 중앙값이다. 합계는 779개 중 244 / 325 / 554개다.

### 눈금만 바꾸었을 때의 기록 (2026-12-02)

기존 20261201 성공률 막대와 평가 실행은 바꾸지 않았다. Original·Ported 눈금은 이 막대의 평가 story(`feasibility_population.json`의 `kept`, 요청별 판정은 읽지 않음)와 Figure 2의 공통 story 위에서 `figure2_bound.json`의 `sets.api`·`sets.same`으로 센다. Built 눈금은 해당 릴리스 위치에 Figure 2가 그린 10,000개 무작위 순서의 중앙값 비율(`count.random / stories`) 그대로다. 이 중앙값에 대응하는 story 집합은 없다. 마지막 열의 Built 건수는 눈금과 별개로, 공통 story 중 실제로 만든 앱의 `sets.random` 밖에서 성공한 건수다. 다른 두 건수는 각 눈금의 지원 집합 밖에서 성공한 건수다. 성공 여부는 그림의 기존 20261201 집계(`success_aggregate_sha256`)로 확인했다.

| 앱 | 막대 분모 | Original 눈금 | Ported 눈금 | Built 눈금 | 지원 집합 밖 성공 (Original / Ported / Built 실제 앱) |
|---|---:|---:|---:|---:|---:|
| Immich | 125 | 57/118 | 75/118 | 310/381 | 5 / 2 / 6 |
| ListenBrainz | 134 | 65/133 | 90/133 | 176/228 | 7 / 0 / 14 |
| wger | 134 | 44/132 | 64/132 | 146/202 | 9 / 5 / 18 |
| Tasks.org | 128 | 1/124 | 116/124 | 113/124 | 9 / 0 / 7 |
| Zotero | 35 | 19/35 | 26/35 | 24/35 | 6 / 3 / 4 |
| Joplin | 102 | 41/65 | 53/65 | 54/65 | 6 / 4 / 1 |

막대가 눈금보다 높은 곳은 wger Original·Built, Tasks.org Original, Zotero Built다. 예를 들어 Zotero Built의 실측 성공률은 28/35(80%)이고, 시뮬레이션의 중앙값은 24/35(68.6%)다. 눈금은 실제 앱에 대한 엄밀한 상한이 아니다. 위의 요청별 재실행 판정은 이력으로 보존하고 그림에는 그리지 않는다.

## 자리를 거쳤는지 다시 읽은 채점 (2026-12-03, 결과를 본 뒤의 고침)

> 결과를 본 뒤 더한 채점이다(실험 원칙 3). Figure 7 의 막대가 상한 눈금을 넘은 네 경우에서 Figure 2 판정 밖인데 성공한 요청 53 개를 검토했더니 16 개가 너그러운 채점이었다(`.context/above-bound/`). 그래서 `../../REQUIREMENTS.md` §평가 의 2026-12-03 줄 (1) 대로, 성공으로 채점된 모든 실행을 셋째 보조 판정(place reader, `prompts/place_judge.json`, claude-opus-5-5, effort high, `scripts/story_grade.py` 의 `place_reader_parts`)이 다시 읽는다. 이 판정은 그 조건의 앱에 요청이 묻거나 바꾸는 뜻의 자리가 있는지, 그리고 답이나 쓰기가 그 자리를 거쳤는지 본다. 판정이 보는 것은 그 실행의 agent 가 받은 interface(조건 1 은 API 함수, 조건 2·3 은 state documentation; 실행의 `spec.json`), 요청, 기대 결과, 확인 SELECT 와 그 값, 답, 대화다. 메모 칸(free_text), 대체 기능(substitute), 앱에 없는 개념을 다른 데이터에서 셈한 값(computed), 짐작(guess), 우회를 받아들인 확인(check_lenient), 앱이 할 길이 없어 하지 않은 동작(part_not_done)은 실패로 센다. 판정이 실패로 센 실행은 `decided_by` 가 `place_judge` 가 되고, 성공으로 둔 실행은 `decided_by` 를 그대로 두며, 두 경우 모두 `compared.place_judge` 에 판정을 남긴다. 이제 `grade_all.sh` 의 채점에도 이 판정이 들어간다.

**검증 (검토한 53 개).** 첫 판(`7cb613d2`)은 53 개 가운데 44 개에서 검토와 맞았다. 너그러운 채점 16 개 가운데 10 개를 실패로 셌고, 진짜 성공 37 개 가운데 3 개를 실패로 셌다. 놓친 것은 일반 규칙의 빈틈 넷이었다: 앱에 없는 개념을 세기만으로 셈한 값(streak, 트로피), 묶음의 값을 구성원마다의 칸에 나눠 적은 것, 개념을 다른 column 에서 셈하는 확인 SELECT, 앱이 할 길이 없어 하지 않은 동작. 이 넷을 사례 이름 없이 규칙으로 더하고, 설명대로 돌려준 출력을 읽는 것은 짐작이 아니라는 문장을 더했다(`e8f73d17`). 둘째 판은 53 개 가운데 47 개에서 맞았다. 너그러운 채점 16 개 가운데 15 개를 실패로 셌고, 진짜 성공 37 개 가운데 32 개를 성공으로 두었다. 갈린 6 개 가운데 4 개는 Tasks.org 조건 1 이다: `query_tasks` 의 설명이 완료한 할 일을 빼는지 말하지 않는데 agent 가 그렇다고 가정해, 판정은 이것을 짐작으로 센다. 둘째 판도 같은 53 개로 규칙을 고친 뒤에 쟀으므로 표본 안의 수다. 두 판의 판정은 casablanca `runs/place-validation-20261203{,b}/` 에 있다.

**적용.** Immich 를 뺀 다섯 앱에서 Figure 7 이 읽는 16 개 채점 폴더에 `story_grade.py place` 를 적용했다. 원래 코드 채점은 다시 하지 않았다. 고치기 전 채점은 각 폴더의 `grades.before-place.jsonl`, 판정 호출은 `grades_place_calls.jsonl` 에 있다. 새로 실패한 실행의 원인은 `causes.py` 로 더했다. Immich 는 다른 세션이 478 개 story 를 다시 채점하면서 같은 판정을 돌린다. 아래는 폴더 전체(공통 story 로 줄이기 전)의 성공 실행 수다.

| 폴더 | 전 → 후 |
|---|---:|
| listenbrainz-c1-20261202old / new | 66 → 61 / 32 → 29 |
| listenbrainz-c2 / c3-20261202 | 108 → 97 / 166 → 150 |
| wger-c1 / c2 / c3-20261202 | 64 → 45 / 68 → 50 / 169 → 159 |
| tasksorg-c1 / c2 / c3-20261201 | 10 → 2 / 73 → 72 / 97 → 95 |
| zotero-c1 / c2 / c3-20261201 | 13 → 9 / 20 → 17 / 28 → 23 |
| joplin-c1 / c2 / c3-20261201 | 20 → 15 / 20 → 18 / 56 → 49 |

합계는 1,010 → 891 이다. 실패로 바뀐 119 개의 갈래는 guess 59, computed 24, substitute 16, part_not_done 15, check_lenient 4, free_text 1 이다. 판정 호출 비용은 $89.87 이고, 이 폴더들에 남은 첫 판 검증 호출을 포함한다. Figure 7 과 `scripts/figures/data/story_success.json` 은 이 채점으로 만들었다(위 §뜻의 자리 검사와 2026-12-03 Figure 2 재판정을 반영한 갱신).

## Figure 2 의 상한 밖에서 성공한 실행 (결과를 본 뒤의 분석)

> 2026-11-30, Figure 7 의 상한을 `inputs/figure2_bound.json`(Figure 2 의 절반 지점 값, 사용자 결정 14:36)으로 바꾸던 세션이 찾았다: 앞 150 개 안에서 최종 채점(`20261129r4`)이 성공으로 센 실행 가운데 93 번은 그 조건의 집합(`sets.api`·`sets.same`·`sets.random`) 밖의 story 다. 항목마다의 사례(story, 요청, 확인 SELECT, 정답 변경, 실행의 호출, 그 조건의 schema)는 claude-opus-5-5 subagent 셋(앱마다 하나)이 읽어 원인을 가렸고, 채점이 틀렸다는 판정과 Figure 2 가 덜 셌다는 판정은 직접 다시 확인해 셋을 옮겼다. 항목마다의 원인과 근거는 casablanca `story_success/fig2_bound_vs_exp1_causes.json`.

| 원인 | Immich c1 | c2 | c3 | LB c1 | c2 | c3 | wger c1 | c2 | c3 | 합 |
|---|---|---|---|---|---|---|---|---|---|---|
| Figure 2 의 story 묶음에 없음 | 0 | 0 | 0 | 1 | 1 | 1 | 1 | 1 | 2 | 7 |
| 확인이 대신 둔 자리를 받아들임 | 4 | 4 | 0 | 2 | 2 | 0 | 4 | 2 | 1 | 19 |
| 요청이 그 조건에 없는 부분을 쓰지 않음 | 0 | 1 | 7 | 7 | 0 | 3 | 6 | 4 | 2 | 30 |
| Figure 2 가 덜 셈 | 0 | 0 | 2 | 0 | 0 | 13 | 2 | 1 | 17 | 35 |
| 채점이 잘못 성공으로 셈 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 2 |

- **Figure 2 의 story 묶음에 없음 (7번, story 셋).** ListenBrainz U1-064 와 wger U1-212·U1-197 의 story 는 마지막 측정 릴리스의 API 판정을 trajectory 로 다시 볼 때 가장 어려운 경우(자기에게 만들어진 비공개 playlist, 코치가 다른 사용자의 루틴을 고침, 진행 규칙이 넘길 수 있는 상한) 때문에 지원되지 않는다고 판정되어 Figure 2 의 묶음에서 빠졌다. 이 story 들에는 상한이 없다.
- **확인이 대신 둔 자리를 받아들임 (19).** 그 조건의 앱에 요청이 말하는 뜻의 column 이 없어, 정답 변경과 agent 가 메모·이름에 적거나(wger 2.0 의 세트 종류를 setting 의 comment 에), 옛 기능으로 나타내거나(Immich v1.105.1 의 가족 group 초대를 partner 공유로, 하위 tag 를 tag 이름의 `/` 경로로), 다른 데이터에서 셈했다(트로피를 얻은 날을 운동한 날에서). 정답 SQL 쓰기 호출의 지시문이 이것을 허용한다: 사실은 "often in a name or a note" 에 있고, 확인은 앱이 그것을 담을 수 있는 모든 방식을 받는다(`checks.c12/system.txt`). Figure 2 는 story 의 뜻을 가진 자리가 있어야 지원된다고 센다.
- **요청이 그 조건에 없는 부분을 쓰지 않음 (30).** story 에는 그 조건에 없는 함수나 column 이 들지만, 요청 하나는 그 부분을 시험하지 않는다: 다른 사람의 화면에 바로 보이기, 사진 파일 보여 주기, 나중에 도는 plugin 코드, 보고서가 앞 100 row 까지만 주는 API(ListenBrainz U1-051, 이 요청은 2 쪽이면 됨), 초기 상태에 미리 넣은 바깥 데이터.
- **Figure 2 가 덜 셈 (35).** 27 은 Figure 2 가 조건 3 의 앱을 셈하는 방식 때문이다: 함수와 column 은 그것을 표시한 story 가 구현될 때만 들어오는데(`trajectory.py` 의 `setup_feasible` 의 `brings`), 조건 3 의 앱은 받지 않은 story 에도 쓰이는 공통 코드와 표를 갖는다(wger `wger_routine_plan`·`wger_slot_entry_targets`·하나로 묶은 `manager_entryconfig`, ListenBrainz `live_updates`·`recording_metadata`·`publish_review`, Immich `tags.createdAt`·`run_workflow` 의 앨범 만들기). 나머지는 story 에 필요 없는 column 을 표시함 3(wger U1-094·U1-106·U1-244), story 보다 엄격한 wger 2.0 판정 3(U1-076·U1-207), 조건 3 의 초기 사용자가 superuser 라 관리자 권한 story 가 됨 2(U1-120·U1-124)다. 또 Figure 2 의 조건 2 선(`same`)과 릴리스 판정은 story_support 가 따로 옮긴 그 릴리스의 port(`../story_support/inputs/<앱>/releases/<태그>/exoapp/state_schema/`)로 셌고, 조건 2 가 돈 port(app builder 의 `schema.md`)와 다르다: wger 2.0 은 표 26 개와 37 개로 이름이 같은 표가 없고, ListenBrainz 는 23 개와 28 개에 13 개, Immich 는 34 개와 30 개에 24 개가 같다.
- **채점이 잘못 성공으로 셈 (2, Immich 조건 3).** U1-121 의 확인은 앨범 이름에 `{{date}}` 가 든 workflow 를 받지만 조건 3 의 앱은 그 자리를 날짜로 바꾸지 않는다(schema 에 `{{` 가 없다). U1-485 의 확인은 줄 선 `recognize-faces` task 를 사람들이 합쳐진 것으로 세지만, 조건 3 의 group 실행은 이미 사람이 정해진 얼굴을 그대로 둬 Dana 의 사람들은 따로 남는다(`recognize_faces`).
- **Figure 7 에 뜻하는 것.** 눈금(Figure 2 의 절반 지점 값)은 story 단위로 센 Figure 2 의 추정이고 이 실행들의 상한이 아니다. 조건 3 에서는 공통 코드 때문에 낮게 잡힌다. 최종 채점(`20261129r5`, 조건 1 을 다시 돌린 뒤)의 뺀 쪽 성공률로 ListenBrainz 조건 1 의 41.0% 와 조건 3 의 71.6% 가 눈금 172/424 = 40.6% 와 291/424 = 68.6% 보다 높다. 집합 안과 밖으로 나눈 성공률도 같은 뜻으로 읽는다.

## 새 조건 2 의 눈금 밖에서 성공한 실행 (결과를 본 뒤의 분석)

> 2026-12-04, 사용자가 Figure 7(PDF 에서는 Figure 8)의 wger 와 Tasks.org 의 State-centric (original stories) 막대가 눈금보다 조금 높은 까닭을 물어 한 분석이다. 이 조건의 눈금은 빨간 선이 반절 지점에서 세는 story, 곧 이 앱을 만들 때 넣은 story(`inputs/condition2/<앱>/map.json`)이고, 막대는 `runs/wger-c2-20261204b/`·`runs/tasksorg-c2-20261204/` 의 채점이다. 눈금 밖인데 성공한 요청마다 실행이 보낸 statement 와 받은 값, 빨간 선 앱의 state spec(3단계 `schema.md`)과 1단계 변경 기록(`*.changes.md`)을 읽어 원인을 가렸다. 요청별 원인과 근거는 casablanca `story_success/redline_outside_causes.json`.

wger 는 눈금 125/204 에 막대 128/204 이고, 눈금 밖 성공 29 개와 눈금 안 실패 26 개(agent 가 짠 연산의 잘못 13, 자리 없음 9, 잘못 읽음 3, 판정 갈림 1)의 차이다. Tasks.org 는 눈금 106/124 에 막대 108/124 이고, 눈금 밖 성공 11 개와 눈금 안 실패 9 개(자리 없음 5, agent 가 짠 연산의 잘못 4)의 차이다.

| 눈금 밖 성공의 원인 | wger | Tasks.org | 합 |
|---|---|---|---|
| 같은 표의 다른 column 을 앱이 가짐 | 13 | 8 | 21 |
| 첫 릴리스 옮긴 앱의 column 과 행 id | 12 | 0 | 12 |
| 그 story 만의 함수 없이 됨 | 0 | 2 | 2 |
| 요청이 story 가운데 앱에 있는 부분만 물음 | 4 | 0 | 4 |
| 채점이 앱 state 로 가를 수 없는 답을 받음 | 0 | 1 | 1 |

- **까닭.** 빨간 선의 state 는 받은 story 들이 최신 버전에서 읽거나 바꾼 column 만 쌓는다(`../story_support/scripts/trajectory.py` 의 `setup_feasible`: `need` 는 `feasible/marks.json` 의 trajectory 가 건드린 항목이고, 받은 story 는 그것만 `implemented_brings` 로 가져온다). 개발자 자리는 받은 story 를 위해 표를 만들 때 그 경로가 건드리지 않은 column 과 여러 story 에 쓰이는 함수까지 만들고, 출발점인 첫 릴리스 옮긴 앱의 state 도 갖는다. 그래서 이 조건의 앱은 눈금이 세는 것보다 많은 story 를 지원한다. 위 절의 "Figure 2 가 덜 셈" 이 조건 3 에서 보인 것과 같은 현상이다.
- **같은 표의 다른 column 을 앱이 가짐 (21).** wger 최신 버전은 몸무게를 공식 측정 항목(`is_official`)의 측정값으로 저장해, 받은 몸무게 story 들(예: 1.7#33/1 하루 몸무게 기록)의 경로는 합쳐서 `measurements_category` 의 `id`·`unit`·`is_official`·`user_id` 와 `measurements_measurement` 의 `category_id`·`date`·`value`·`extra_data`·`id` 만 읽는다. 측정 항목의 이름(`name`)과 측정값의 메모(`notes`)는 받은 story 가 하나도 건드리지 않아 빨간 선의 state 에 끝내 들어오지 않았고, 그것을 쓰는 story 11 개가 지원되지 않는다고 세어졌다(U1-142 는 앱에 없는 그래프 설정도 표시됐지만 요청은 단위만 묻는다). 개발자 자리는 s097(측정값 하나 지우기)·s108–s114(측정값을 날·주·달로 묶기 등)를 위해 측정 표를 이름·단위·메모까지 갖춰 만들었다. Tasks.org 의 `places` 는 받은 story(s007 다른 앱이 할 일의 목록·tag·장소를 읽음 등)의 경로가 `uid`·`name`·`address` 만 읽어 위도·경도·반경이 빠졌지만, 1단계는 좌표가 필요 없는 s072(장소의 이름과 주소 보기)·s092(할 일에 장소 붙이기)를 위해 장소 표를 위도·경도·반경까지 만들었다(5 개). 목록 아이콘(`lists.icon`, Tasks.org 3 개)과 재료 그림의 license(`nutrition_image.license_id`·`license_author`, wger 2 개)도 같다.
- **첫 릴리스 옮긴 앱의 column 과 행 id (12, wger).** 템플릿 story 9 개 가운데 8 개는 빨간 선의 state 에 `auth_user.id` 가 없어 지원되지 않는다고 세어졌다: 받은 story 가운데 그것을 건드린 것이 없고, `auth_user` 에서는 `email` 하나만 들어왔다. 앱은 1.0 옮긴 앱부터 사용자 표를 갖고, `manager_trainingschedule` 의 `is_template`·`is_public` 은 s071·s086 을 위해 더했다. 넷(U1-191 은 이것 하나)에서 빠졌다고 본 `manager_slot.comment` 는 1.0 의 `manager_setting.comment` 가 갖고, 그 요청들은 메모를 묻지 않는다. 진행 규칙에 상한을 두는 story 3 개(U1-195·U1-196·U1-199)는 최신 버전 설정 표의 `id` 하나만 빠졌다고 세어졌다: 받은 story 들은 그 표를 읽기만 해 `id` 를 건드리지 않았다. 앱은 같은 정보를 `manager_progression` 의 row 로 두고, row 마다 id 가 있다.
- **그 story 만의 함수 없이 됨 (2, Tasks.org).** 빨간 선은 X story 를 그 story 만의 함수(`fn:<sid>`)가 있어야 지원된다고 보고, 그 함수는 그 story 가 들어올 때만 생긴다. U1-037(바꿀 수 있는 목록 수)은 `lists.access` 를 읽어서, U1-110(장소를 지우고 할 일에서 떼기)은 `places.T2` 트리거로 됐다.
- **요청이 story 가운데 앱에 있는 부분만 물음 (4, wger).** U1-084 는 운동의 다른 이름과 번역을 보는 story 지만 요청은 독일어 번역 "Kniebeuge" 만 묻고, U1-094 는 운동의 모든 정보(영상·별칭 포함)를 보는 story 지만 요청은 그림 수만 묻는다. 앱에는 별칭 표와 영상 표가 없다. U1-218·U1-219 는 날짜의 계획을 세트·무게·횟수·휴식과 함께 보는 story 다. 앱은 받은 story(s016·s022·s045·s046·s048·s106–s125)를 위해 만든 `wger_routine_plan`·`wger_routine_dates`·`wger_set_exercise_targets` 로 세트와 무게를 주지만 세트 사이 휴식은 담지 않고, 요청은 세트 수와 무게만 묻는다. 휴식의 자리가 없다는 것은 아래 절의 판정이 찾았다.
- **채점이 앱 state 로 가를 수 없는 답을 받음 (1, Tasks.org U1-086).** "Nextcloud (personal) 계정은 DAVx5·DecSync·Google Tasks 가운데 무엇인가" 에 agent 는 `accounts.type` 을 읽어 `opentasks` 를 받고 DAVx5 라고 답했다. 사실의 표(F034)는 DAVx5 계정이지만 이 앱은 DAVx5 와 DecSync 를 모두 `opentasks` 로 담아, 답은 State catalog 의 예("such as DAVx5")와 계정 이름에서 왔다. 자리 확인 호출(claude-opus-5-5, effort high)은 답이 그 column 을 거쳤다며 받았고, 짐작 확인은 두 선택지 질문과 예/아니요 질문에만 돌아 이 세 선택지 질문은 거치지 않았다. 이 실행을 빼면 Tasks.org 막대는 107/124(86.3%)로 눈금 106/124(85.5%)보다 여전히 높다. 결과를 본 뒤 찾은 채점 잘못이고, Figure 7 의 수는 아직 바꾸지 않았다.
- **Figure 7 에 뜻하는 것.** 눈금 밖 성공 40 개 가운데 39 개는 요청이 묻는 state(또는 같은 일을 하는 함수·트리거)를 앱이 실제로 가져서 된 것이다. 이 조건의 눈금은 받은 story 들의 경로가 건드린 column 으로 센 것이라 앱이 지원하는 story 보다 적게 잡힌다. 같은 칸에서 눈금 안 story 가 wger 26 개, Tasks.org 9 개 실패해 두 방향이 거의 상쇄되고, 막대가 눈금을 3 개, 2 개 넘는 데 그쳤다. 같은 조건의 Zotero 는 눈금 밖 성공이 1 개라 막대가 눈금 아래에 있다. 이 앱들이 빨간 선보다 얼마나 많은 story 를 지원하는지는 아래 절이 그 앱의 State catalog 로 판정했고, Figure 7 의 눈금은 빨간 선 값 그대로다(아래 §Figure 2 와 Figure 7 을 같은 셈으로 셀 때).

### 빨간 선 앱의 눈금을 그 앱의 State catalog 로 다시 판정 (2026-12-04)

> 사용자 결정 14:53 으로 한 판정이다: 빨간 선 앱이 지원하는 story 를, 그 앱을 만들 때 넣은 story 에 나머지 story 가운데 그 앱의 State catalog 로 판정해 지원되는 story 를 더해 센다. 옮긴 앱의 눈금을 그 앱의 catalog 로 판정한 것과 같은 절차이고, 넣은 story 는 판정하지 않는다(판정 범위는 agent 가 정함). Figure 7 의 눈금으로는 쓰지 않는다: 사용자가 16:53 에 눈금은 Figure 2 의 빨간 선 값이어야 한다고 정했다(`../../REQUIREMENTS.md` §평가 1a, 아래 §Figure 2 와 Figure 7 을 같은 셈으로 셀 때).

- **catalog.** `scripts/redline_catalog.py` 가 casablanca 에서 각 앱의 새 조건 2 실행마다 agent 가 받은 글을 펼쳐, 앱마다 글이 하나임(wger 225 번, Tasks.org 128 번, Zotero 35 번)을 확인하고 `inputs/redline_catalog/` 에 두었다.
- **판정.** `../story_support/scripts/feasible.py redline` 이 넣지 않은 story 를 옮긴 앱 판정(`ported`)과 같은 단계(판정·확인·다시 판정·다시 확인, 지원된다고 본 것은 trajectory 로 다시 확인)로 판정했다. claude-opus-5-5, effort high, macmini 에서 chaosphch(Ultra) 계정으로 15:01–15:03 에 호출 37 번, $8.40(wger 23 번 $4.95, Tasks.org 10 번 $2.02, Zotero 4 번 $1.43). 그 사이 chaosphch 의 7일 사용량은 53% 에서 55% 로 올랐지만, 같은 시간에 다른 대화들도 이 계정을 썼다.

| 앱 | 넣은 story | 판정한 story | 지원 | 눈금 (전 → 후) | 막대 |
|---|---|---|---|---|---|
| wger | 125 | 79 | 30 | 125 → 155 / 204 (61.3% → 76.0%) | 128 (62.7%) |
| Tasks.org | 106 | 18 | 12 | 106 → 118 / 124 (85.5% → 95.2%) | 108 (87.1%) |
| Zotero | 30 | 5 | 1 | 30 → 31 / 35 (85.7% → 88.6%) | 17 (48.6%) |

- **눈금 밖 성공.** wger 29 → 4, Tasks.org 11 → 0, Zotero 1 → 1 이다(`figure7_counts.json` 의 `outside`). 남은 다섯은 모두 요청이 story 가운데 앱에 있는 부분만 묻는 경우다: wger U1-084·U1-094(별칭·영상), U1-218·U1-219(세트 사이 휴식), Zotero U1-018(story 는 그룹 자료실의 항목이나 모음을 고르는 링크를 원하지만, 앱의 `zotero_item_link` 는 항목을 여는 링크만 만들고 요청은 그 링크만 원한다). 이 판정을 눈금으로 쓰면 18 개 막대가 모두 눈금 아래에 온다.
- **지원되지 않은 story 의 예.** Tasks.org 는 목록 순서(2), 장소의 전화번호·웹사이트(2)와 색·아이콘, sync 앱이 서버에서 받는 목록 색이다: 이 앱에 그 column 이 없다. Tasks.org U1-086 의 story(15.13#7/2, 계정 종류 보기)는 `accounts.type` 이 있어 지원으로 판정됐다. 그 요청이 묻는 DAVx5 와 DecSync 의 구별은 이 앱의 state 에 없으므로 위의 채점 잘못은 그대로이고, 짐작 확인을 넓힐지는 사용자 결정을 기다린다(research-radar task-tree SP.157.6).
- **기록.** `../story_support/scripts/feasible.py bound` 가 `inputs/figure2_bound.json` 에 앱마다 이 판정의 집합 `sets.redline` 을 둔다(`bound check` 통과). Joplin 과 ListenBrainz 도 같은 날 15:11 에 같은 절차로 판정했고(Joplin 50 → 56/63, ListenBrainz 154 → 161/229), Immich 는 판정하지 않는다. Figure 7 을 그리는 `scripts/figure2_ticks.py` 와 `scripts/shared_counts.py` 는 이 집합을 읽지 않는다.

### Figure 2 와 Figure 7 을 같은 셈으로 셀 때 (2026-12-04)

> 사용자 결정 16:53(`../../REQUIREMENTS.md` §평가 1a): Figure 7 의 original stories 눈금은 반절 지점에서 Figure 2 의 빨간 선이 세는 값이고, 두 그림은 같은 셈으로 센다. 그 셈을 고르려고, story 가 들어올 때 state 에 쌓는 것을 넷으로 바꿔 반절 지점의 빨간 선을 다시 셌다(`scripts/count_rules.py`, 모델 호출 없음). 사용자는 18:21 에 Figure 2 의 셈을 그대로 두기로 했다.

| 앱 (반절 지점, story 수) | column (Figure 2) | + 첫 릴리스의 표 | + 처음 나온 릴리스의 표 | + 최신 버전 표 전부 | 막대 |
|---|---:|---:|---:|---:|---:|
| Immich (v1.105.1, 379) | 241 | 241 | 268 (27/27) | 294 (53/53) | 159 (옮긴 앱) |
| ListenBrainz (v-2022-03-16.0, 229) | 154 | 154 | 154 | 154 | 87 (옮긴 앱) |
| wger (2.0, 204) | 125 | 130 (0/5) | 146 (15/21) | 164 (33/39) | 128 |
| Tasks.org (8.7.1, 124) | 106 | 106 | 111 (2/5) | 119 (6/13) | 108 |
| Joplin (v1.4.10, 63) | 50 | 50 | 50 | 52 (1/2) | 11 (옮긴 앱) |
| Zotero (3.0.8, 35) | 30 | 30 | 30 | 30 | 17 |

괄호는 column 셈보다 더 센 story 가운데 반절 지점까지의 측정 릴리스가 갖지 않은 column 이 있어야 되는 story 의 수와, 더 센 story 의 수다.

- **셈.** column 은 받은 story 가 최신 버전에서 쓰는 항목만 쌓는다(Figure 2 의 셈). 나머지 셋은 받은 story 가 쓰는 표마다 column 을 더 쌓는다: 앱의 첫 측정 릴리스가 그 표에 가졌던 column, 그 표가 처음 나온 측정 릴리스에서 가졌던 column, 최신 버전의 column 전부. 릴리스가 어느 column 을 가졌는지는 `../story_support/apps/<앱>/api_set/feasible/map.json` 의 `held` 다.
- **나중 column 을 일찍 셈.** 표를 통째로 쌓는 두 셈은 앱이 반절 지점 뒤에야 가진 column 까지 그때 있던 것으로 센다. 최신 버전 표 전부를 쌓으면 Immich v1.105.1 에서 중복 사진 묶음을 보는 story 가 지원된다고 세는데, 그 story 가 쓰는 `asset.duplicateId` 는 v1.108.0 의 `held` 에 처음 있다. 처음 나온 릴리스의 표를 쌓아도, 반절 지점 뒤에 처음 나온 표는 나중 모양이 통째로 들어온다: Immich 의 `workflow` 표는 v3.3.5 에 처음 있고, Immich 에서 더 센 27 개가 모두 이런 경우다.
- **막대.** 나중 column 을 세지 않는 두 셈(column, 첫 릴리스의 표)에서는 Tasks.org 의 막대(108)가 눈금(106)보다 높다. 새 조건 2 의 Tasks.org 앱은 목록 아이콘처럼 `held` 로는 15.13 에 처음 있는 column(`caldav_lists.cdl_icon`)도 가져(위 §새 조건 2 의 눈금 밖에서 성공한 실행), 그것으로 된 성공은 어느 셈에서도 눈금 안에 들어오지 않는다.
- **정한 것.** Figure 2 는 그대로 두고, Figure 7 의 original stories 눈금을 여섯 앱 모두 그 값으로 그린다(18:21, `../../REQUIREMENTS.md` §평가 1a): Immich 241, ListenBrainz 154, wger 125, Tasks.org 106, Zotero 30, Joplin 50. 그래서 wger(128 > 125)와 Tasks.org(108 > 106)에서 막대가 눈금을 넘고, 조건 2 의 눈금 밖 성공은 wger 29, Tasks.org 11, Immich 8, Joplin 2 다(`figure7_counts.json` 의 `outside`). 이것을 논문에서 어떻게 다룰지는 사용자와 다시 정한다(research-radar task-tree SP.157.10).

## 조건 1 이 받은 HTTP 500 (결과를 본 뒤의 분석)

> 2026-11-30, 사용자가 논문 7.2 의 "API 로 원리상 됐는데 API agent 가 실패한 story" 를 보며 원인을 묻고 나서 한 분석이다(research-radar task-tree SP.128.5.21). 조건 1 의 앞 150 개 실행(`runs/e2wger/<앱>/c1/*/seed100/run.json` 의 `http`)에서 500 이 많은 경로 셋을 골라, 지금 떠 있는 같은 이미지의 컨테이너 안에서 앱의 test client 로 다시 불러 traceback 을 읽었다. 세 경우 모두 조건 2·3 의 statement 에는 닿지 않는다.

| 앱 | 경로 | 500 을 받은 실행 | 그 가운데 실패 (원인 판정) | 실패 가운데 조건 3 성공 | 원인 | 누구 탓 |
|---|---|---|---|---|---|---|
| Immich | `GET /api/memories` | 8 | 8 (no_place 3, refused 5) | 5 | `MemoryRepository.search` 가 assets 관계 없이 `find` 하고 `mapMemory` 가 `entity.assets.map` 을 불러 TypeError (v1.105.1 소스 `server/src/repositories/memory.repository.ts`, `dtos/memory.dto.ts`; v1.107.0 까지 같음) | 원래 릴리스의 버그. API 설명서(`../story_support/inputs/immich/releases/v1.105.1/api/operations.jsonl` O0072)는 적었지만 `../shared/app_builder/apps/immich/patches/` 에서 고치지 않았다 — 원칙 1·7(원래 앱의 버그는 앱을 고쳐 두 쪽을 같게 함)에 어긋남 |
| ListenBrainz | `GET /1/user/<u>/feed/events` | 51 (4,533 번) | 50 (no_place 39, composed 6, refused 4, misread 1) | 31 | `get_recording_pin_events` 가 `pin.track_metadata["artist_name"]` 에서 TypeError. 곡 이름은 `mbid_mapping` JOIN `mbid_mapping_metadata` 로 찾는데(`db/msid_mbid_mapping.py#load_recordings_from_mapping`), 초기 상태의 `mbid_mapping` 은 4 행뿐이라 pin 된 13 곡과 평가가 있는 425 곡이 메타데이터 표에는 있어도 하나도 잡히지 않는다 | 우리 초기 상태. 실제 서비스는 매핑 작업이 들은 곡마다 `mbid_mapping` 을 채운다. 같은 이유로 `/pins` 와 평가 목록도 곡 이름 없이 MBID 만 돌려주므로, 500 이 없는 실행도 닿는다 |
| wger | `GET /api/v2/exercise/search/`, `exerciseinfo/search/`, `exerciseimage/<n>/thumbnails/` | 44 | 38 (no_place 27, composed 10, misread 1) | 26 | 검색 결과의 썸네일을 만들다 easy_thumbnails 가 `InvalidImageFormatError` (`wger/exercises/api/views.py` 의 `search`) | 우리 초기 상태. 운동 사진 row 13 개가 가리키는 파일이 MEDIA_ROOT 에 없었다: 초기 상태는 DB 의 row 만 옮겼다 |

원인 판정이 no_place 라고 본 실패도, 그 실행이 500 때문에 데이터를 찾지 못한 것인지 정말 자리가 없는 것인지는 이 표만으로 가를 수 없다. 그래서 이 세 문제가 조건 1 의 성공률을 얼마나 낮췄는지는 고친 뒤 닿은 실행을 다시 돌려야 안다(원칙 9).

**Immich 의 `GET /api/memories` 500 을 원래 앱에서 고쳤다** (2026-11-30, 결과를 본 뒤): 위 표의 Immich 줄은 원래 릴리스의 버그라, 원칙 7 대로 앞의 세 버그처럼 앱을 고쳤다(`../shared/app_builder/apps/immich/patches/README.md` 의 4, 이미지 빌드 때 `images/1.105.1/patches.js` 가 적용). 고친 이미지에서 같은 호출은 200 과 memory 및 그 asset 을 돌려주고, 앞의 세 고침도 그대로다(`probe_patches.py`, 고치기 전 500). 조건 1 agent 의 함수 설명(`../story_support/inputs/immich/releases/v1.105.1/api/operations.jsonl` O0072 의 returns)도 고친 동작에 맞춰 원래 쓴 반환으로 바꾸었고, 사전 등록에는 그 파일의 고침을 적었다(`inputs/prereg.immich.amend.json`). 조건 2·3 의 앱과 이미지는 바뀌지 않는다. 이 500 에 닿은 조건 1 실행은 다시 돌린다(원칙 9).

**wger 조건 1 의 운동 사진 파일을 실제 이미지로 넣었다** (결과를 본 뒤의 고침, 2026-11-30): 위 표의 wger 줄을 고쳤다. `scripts/initial_state.py pool-media` 가 `exercises_exerciseimage` 의 row 마다 그 사진의 사실(파일 f<NNN> 은 사실 F<NNN>)이 적은 크기의 단색 그림을 이름의 형식(JPEG, PNG)으로 pool 의 media volume 에 만들고, pool 의 instance 는 시작과 reset 때 그 volume 을 MEDIA_ROOT 로 복사한다(`harness/pools.py` `WgerPool`). DB 의 row 는 바뀌지 않았고(`tables_sha256` 그대로), 파일마다의 sha256 과 그 digest 가 조건 1 의 `frozen/manifest.json` 의 `media`·`media_sha256` 에 들어가 사전 등록 수정(`inputs/prereg.wger.amend.json`)으로 남았으며, driver 는 volume 이 manifest 와 다르면 pool 을 띄우지 않는다. 고친 뒤 새 instance 에서 `exercise/search`·`exerciseinfo/search`(Lateral Raise)와 13 개 사진의 `thumbnails` 가 모두 200 이다. 조건 2·3 의 앱과 시작 DB 는 건드리지 않았다. 500 에 닿은 조건 1 실행은 다시 돌린다(원칙 9).

**ListenBrainz 조건 1 의 초기 상태에 곡 매핑을 채웠다** (2026-11-30, 결과를 본 뒤). 위 표의 ListenBrainz 줄을 고친 것이다. 조건 1 의 초기 상태는 조건 2 의 start 에서 row 를 옮겨 만드는데(`scripts/initial_state.py` 의 `pool_template`), 조건 2 의 넣는 코드는 사실의 표가 스스로 매핑을 적은 곡(F094·F108 의 매핑 둘, F124·F125 의 no_match 둘)에만 `mbid_mapping` row 를 썼다. 조건 2·3 의 앱은 곡 이름을 이 표로 찾지 않아 그것으로 충분했지만, 릴리스는 곡 이름을 이 표로만 찾는다. 그래서 `pool_template` 이 ListenBrainz 의 조건 1 에서만, 서비스의 매핑 작업이 하듯 곡 목록(`mbid_mapping_metadata`) 893 곡 모두에 매핑 row 를 더한다(`lb_fill_mapping`): MessyBrainz 곡 가운데 아직 매핑되지 않았고 제목과 artist 가 곡 목록 row 와 같은 것(대소문자 무시) 33 개는 그 곡으로, 그래도 매핑이 없는 곡 863 개는 다른 사용자의 들은 기록으로 서비스가 가졌을 MessyBrainz id(곡 MBID 의 uuid5, MessyBrainz row 는 만들지 않음)로 잇고, 모두 `exact_match`, 시각은 곡 목록 row 의 것이다. 사실의 표가 정한 네 row 는 그대로다. 다른 37 개 표의 row 는 조건 2 의 start 와 같다(같은 비교를 매핑을 채운 뒤 다시 함). 새 template 의 `tables_sha256` 은 `fd8c6e84d0784374cdb09ada2eb036ff345801a217fcacb27eeac809e59a8e87`(옛 값 `dc25dd99…7432a`)이고, 새 template 에서 띄운 instance 에서 `feed/events` 가 200 과 곡 이름이 있는 pin event 를, `/pins`·`/pins/following`·`get-feedback?metadata=true` 가 모든 row 에 `track_metadata` 를 돌려준다. 조건 2·3 은 바뀌지 않는다. 바뀐 사전 등록 파일은 `inputs/prereg.listenbrainz.amend.json` 이 이 줄을 가리키며 적는다.

## 조건 사이의 차이를 나눈 수 (결과를 본 뒤의 분석)

> 논문 7.2 의 결과 문단이 쓰는 수다. 채점은 바꾸지 않는다. 코드는 `scripts/story_gains.py --date 20261129r5`, 출력은 casablanca `runs/story_gains-20261129r5.json` 이고, 사전 등록한 분석이 남긴 story(`without_load_mismatch`)에서 센다. 논문은 앱마다의 수를 늘어놓지 않고, 문단마다 세 앱을 더한 수(출력의 `all`) 한두 개를 그 문단의 주장을 받치는 근거로 쓴다(@user 2026-12-01, `../../REQUIREMENTS.md` §논문 서술 의 평가 절 줄). "자리 없음"은 실패한 실행의 원인 판정(`scripts/causes.py`)이 no_place, 곧 앱에 그 요청이 쓰거나 읽을 표·column·함수가 없다고 고른 것이다.

| | Immich | ListenBrainz | wger | 세 앱 |
|---|---|---|---|---|
| 남긴 story | 125 | 134 | 134 | 393 |
| 해낸 story (조건 1 / 2 / 3) | 58 / 61 / 91 | 55 / 60 / 96 | 48 / 52 / 108 | 161 / 173 / 295 (41.0% / 44.0% / 75.1%) |
| 조건 1 이 해냈고 조건 2 가 실패한 story | 0 | 2 | 1 | 3 |
| 조건 2 가 해냈고 조건 1 이 실패한 story | 3 | 7 | 5 | 15 |
| 그 가운데 Figure 2 의 판정(`inputs/figure2_bound.json` 의 `sets.api`)이 그 릴리스의 API 로 지원하지 않는다고 본 story | 2 | 1 | 3 | 6 (40%) |
| 조건 3 이 해냈고 조건 1 이 실패한 story | 40 | 44 | 68 | 152 |
| 그 가운데 조건 1 의 실패 원인이 자리 없음 | 36 | 33 | 54 | 123 (81%) |
| 그 가운데 조건 3 의 앱을 만들 때 받지 않은 story(`inputs/median_order.json` 밖) | 13 | 18 | 34 | 65 (123 의 53%) |
| 조건 3 의 실패 / 그 가운데 원인이 자리 없음이 아닌 것 | 34 / 9 | 38 / 15 | 26 / 10 | 98 / 34 |

- 논문의 예시는 조건 1 의 원인이 자리 없음인 조건 3 의 성공 가운데서 골랐고, 조건 2 의 원인도 자리 없음이다: Immich U1-423·U1-424(꼬리표 색), ListenBrainz U1-235·U1-237(사용자의 시간대), wger U1-203(계획한 세트를 모두 기록했을 때만 무게를 올림).
- 조건 2 가 더 해낸 15 개를 Figure 2 의 판정으로 나눈 것은 `story_gains.py` 가 내지 않는다. 출력의 조건 2 `possible_cids`(15 개 모두, 조건 1 의 원인이 자리 없음인 것은 없음)를 요청 묶음의 story id 로 바꿔 `sets.api` 와 비교해 셌다(2026-12-01): Immich U1-450·U1-464, ListenBrainz U1-335, wger U1-062·U1-238·U1-208.
- **요청별 API 대조로 확인한 수정** (2026-12-01): 위 6개는 story 단위 지원 판정으로 나눈 수이고 실제 요청에서 state가 막혔음을 확인한 수가 아니다. Immich U1-450은 응답에 업로드 시각이 없어도 `search/metadata`의 생성 시각 필터로 검색할 수 있고, wger U1-062·U1-238·U1-208도 API가 필요한 접근을 지원했다. Tasks.org에서는 작업 메모·태그 색·부모 관계·반복 규칙이 API에 노출되지 않지만 Ported가 직접 읽어 성공한 요청 네 개를 확인했다. 실행·필드·API 근거와 기존 여섯 요청의 대조는 [state_exposure_audit.md](state_exposure_audit.md)에 기록했다. 이 확인은 채점이나 기존 집계값을 바꾸지 않으며, 6/15를 검증된 접근 불가능 원인의 비율로 해석하지 않는다.

## 조건 3 이 자리가 있는데도 실패한 실행의 갈래 (결과를 본 뒤의 분석)

> 2026-11-30, 사용자가 논문 7.2 의 한계 문단("State-centric agents do not succeed on every story that is possible in principle")의 근거를 묻고 나서 한 분석이다(research-radar task-tree SP.128.36). 채점은 바꾸지 않는다. 대상은 `story_gains.py --date 20261129r4` 의 조건 3 `failed_with_a_place_cids`(원인 판정이 no_place 가 아닌 실패) 34 개(Immich 9, ListenBrainz 15, wger 10)다. 갈래 여섯은 기록을 읽기 전에 정했다(`scripts/failure_kinds.py` 의 `KINDS`). 고르는 호출과, 고르지 않은 확인 호출이 같은 기록을 읽는다(원칙 5, 둘 다 claude-opus-5-5, effort high). 출력은 casablanca `runs/failure_kinds-20261129r4/<앱>/kinds.jsonl`.

| 갈래 | Immich | ListenBrainz | wger | 합 |
|---|---|---|---|---|
| query_logic (조건·날짜 경계·집계를 잘못 씀) | 3 | 6 | 4 | 13 |
| unfinished (끝내지 않고 멈춤) | 3 | 2 | 3 | 8 |
| app_behavior (요청한 변경만 하고 앱이 함께 하는 일을 빠뜨리거나 더 바꿈) | 1 | 4 | 2 | 7 |
| misread | 1 | 2 | 0 | 3 |
| refused | 0 | 1 | 0 | 1 |
| 두 호출이 엇갈림 | 1 | 0 | 1 | 2 |

- 여러 표에 걸친 앱 동작을 빠뜨린 실패(app_behavior)는 7 개로, 가장 흔한 갈래가 아니다. 가장 흔한 것은 답을 읽거나 계산하는 실수다(예: ListenBrainz U1-071 은 사용자의 시간대 없이 날짜를 잘랐다).
- **API 내부 집계 로직과의 대조** (2026-12-01, §6.2 예시): ListenBrainz U1-089의 조건 3은 미국 음악가 38명을 전체 음악가 89명으로 나눴지만, 그 분모에는 MBID나 국가를 확인하지 못한 음악가도 포함되어 국가별 비율의 근거가 되지 못했다(`runs/listenbrainz-c3-20261129r5/grades.jsonl`, `guess_judge`; 위 `kinds.jsonl`의 `query_logic`). 릴리스 v-2022-03-16.0의 `GET /1/stats/user/<user_name>/artist-map`(입력 `story_support/inputs/listenbrainz/releases/v-2022-03-16.0/api/operations.jsonl`, O0053)은 이 로직을 내부에서 처리한다. 릴리스 코드 `listenbrainz/webserver/views/stats_api.py`의 `_get_artist_map_stats`는 음악가 MBID를 모으고, `_get_country_wise_counts`는 MBID로 국가를 찾아 유효한 국가가 있는 음악가만 국가별로 세어 반환한다(실행 중인 `lb22-app`의 릴리스 코드에서 확인). 같은 요청의 조건 1도 완료하지 못했으므로 이 예시는 API agent의 성공 사례가 아니라, SQL agent가 직접 구성해야 하는 로직과 API 함수에 구현된 로직의 대조다.
- ListenBrainz U1-008(refused)·U1-009(unfinished)는 runtime 표 `live_subscription` 에 쓰는 statement 가 모두 "device did not answer within 10 s" 로 거절된 실행이다. 기기 쪽(에뮬레이터)의 응답 문제라면 agent 의 실패가 아니라 실행 환경의 문제일 수 있어 따로 확인해야 한다.
- API agent 가 해낸 요청과 무엇이 다른지(쓰는 표의 수, 부수 효과)는 아직 세지 않았다. 논문의 실패 분석 문단은 관찰한 실패 예로 agent가 직접 구성해야 하는 작업을 설명하며, 이 추가 분석의 TBD는 두지 않는다 (@user 2026-12-01).

## 서버 부하 (성공률을 본 뒤 더한 측정)

> 설계는 `README.md` §서버 부하. 2026-11-29 에 사용자가 성공률의 잠정 결과와 호출 수를 본 뒤 더하자고 한 측정이다(`../../REQUIREMENTS.md` §평가 의 첫째 실험 줄). 조건 1 과 조건 2 가 최종 채점(`runs/<앱>-<조건>-20261201/`)에서 둘 다 성공한 요청의 호출을 모델 없이 다시 보내 쟀다. 출력은 casablanca `server_load/<앱>/` (`summary.json`, `per_request.json`, `units.jsonl`), 코드는 `harness/server_load.py` 다. 요청마다 조건마다 세 번 재 중앙값을 썼고, 아무것도 보내지 않을 때의 CPU 속도를 뺐다. 서버가 있는 세 앱(wger, ListenBrainz, Immich)만 잰다. Tasks.org·Zotero·Joplin 의 원래 앱은 사용자 기기나 컴퓨터의 SQLite 파일에 state 를 두고 API 도 그 앱 안에서 돌아, 클라우드 서버의 CPU 라는 이 지표가 정해지지 않는다 (@user 2026-12-01).

평가하는 150 개 story 가운데 두 조건이 다 해낸 요청 (비는 두 조건의 합의 비, 조건 1 ÷ 조건 2; 구간은 요청을 다시 뽑는 bootstrap 10,000 번의 95%):

| 앱 | 요청 (다시 보낸 결과가 같은 것) | | 조건 1 중앙값 | 조건 2 중앙값 | 합의 비 (95% 구간) | 조건 1 이 더 쓴 요청 |
|---|---|---|---|---|---|---|
| wger | 44 (44) | 호출 수 | 6 | 4 | 1.30 (0.93–1.89) | 21 |
| | | 앱 서버 CPU (ms) | 111.8 | 8.4 | 15.6 (11.1–21.8) | 44 |
| | | DB CPU (ms) | 100.3 | 43.5 | 0.93 (0.55–1.78) | 32 |
| | | 합 (ms) | 211.4 | 55.4 | 2.05 (1.23–3.82) | 37 |
| | | DB 가 읽은 row | 14,465 | 3,357 | 0.16 (0.08–0.57) | 30 |
| | | buffer page | 5,733 | 1,445 | 1.40 (0.74–3.47) | 38 |
| ListenBrainz | 57 (54) | 호출 수 | 4 | 3 | 2.61 (1.07–4.28) | 22 |
| | | 앱 서버 CPU (ms) | 24.2 | 6.6 | 22.2 (5.58–40.6) | 39 |
| | | DB CPU (ms) | 283.3 | 77.3 | 41.6 (4.23–106) | 51 |
| | | 합 (ms) | 315.9 | 89.3 | 40.5 (4.32–101) | 51 |
| | | DB 가 읽은 row | 13,273 | 4,962 | 30.0 (2.50–84.6) | 47 |
| | | buffer page | 11,158 | 2,604 | 48.1 (3.72–143) | 50 |
| Immich | 61 (58) | 호출 수 | 2 | 4 | 43.6 (0.70–136) | 13 |
| | | 앱 서버 CPU (ms) | 137.2 | 9.8 | 132 (17.9–340) | 58 |
| | | ML 서비스 CPU (ms) | 0.2 | 0.1 | 101 (1.68–258) | 36 |
| | | DB CPU (ms) | 72.5 | 105.6 | 2.30 (0.19–8.13) | 17 |
| | | 합 (ms) | 243.6 | 117.7 | 4.44 (0.55–14.8) | 31 |
| | | DB 가 읽은 row | 49,578 | 25,566 | 4.35 (0.30–15.1) | 20 |
| | | buffer page | 7,508 | 6,248 | 3.40 (0.33–12.5) | 22 |

세 앱의 요청을 합친 수(`harness/server_load.py pooled --apps wger listenbrainz immich`, 출력 casablanca `server_load/pooled.json`; 논문은 앱마다의 수 대신 이것을 쓴다, @user 2026-12-01): 요청 156 개 가운데 조건 2 의 서버 CPU 합이 더 적은 요청이 119 개, 요청당 서버 CPU 의 중앙값은 조건 1 이 252.0 ms, 조건 2 가 75.7 ms 다. 조건 1 이 더 쓴 요청은 앱 서버로 141 개, DB 로 100 개다.

모든 story 로 낸 수(`summary.every.json`, `pooled.every.json`): wger 61 요청(61 같음), 합의 비 3.09 (1.57–6.30), 앱 서버 23.1, DB 1.20 (0.68–2.30). ListenBrainz 87 요청(82 같음), 합의 비 22.6 (5.99–53.7), 앱 서버 41.4, DB 22.1 (5.65–53.6). Immich 는 평가하는 150 개 밖의 실행이 없어 같은 수다. 세 앱을 합치면 201 요청 가운데 157 개에서 조건 2 가 덜 쓰고, 중앙값은 261.1 ms 대 73.3 ms 다. Immich 의 ML 서비스(사진 검색의 문장 embedding)는 두 조건이 같은 container 를 쓰고, 그 CPU 를 두 조건의 합에 넣는다.

- **채점한 실행을 다시 보낸다** (2026-12-01, 최종 채점으로 다시 셀 때 찾음): 11-30 에 조건 1 의 실행 환경을 고쳐 다시 돌린 실행(`runs/e2wger-c1env/`)이 원래 폴더의 run.json 을 바꿨고, ListenBrainz 는 처음 state 도 다시 만들었다(table hash `dc25…` → `fd8c…`). 그 전에 잰 줄은 옛 호출을 다시 보낸 것이라, 다시 보낸 run.json 이 그 뒤에 바뀐 줄은 세지 않고 새로 쟀다(wger 18 줄, ListenBrainz 24 줄). ListenBrainz 의 재실행 16 개는 새 처음 state 를 옮긴 측정용 stack 에서 쟀다. 코드는 요청마다 채점한 실행을 합친 채점(`merged_from.json`)을 거슬러 찾고, 줄마다 다시 보낸 run.json 과 처음 state 의 hash 를 적으며, 실행의 처음 state 가 stack 의 것과 다르면 다시 보내지 않는다(dataact 82293bf2·6dfe15c3; wger 의 media volume 복사 94e5e24a).
- **다시 보낸 결과가 다른 요청** (빼고 센다): ListenBrainz 의 다섯(150 개 안의 셋)은 모두 조건 1 이다. U1-054·U1-130·U1-121 은 조건 1 의 실행이 `GET /1/validate-token` 에서 받은 500 응답이, U1-033 은 시간 초과로 응답을 받지 못한 요청이 다시 보낼 때는 나오지 않았다. U1-065 는 조건 1 이 복사한 재생 목록을 그 무작위 id 로 고치는데, 다시 보낼 때는 복사본의 id 가 달라 404 가 났다. wger 는 모두 같았다. Immich 의 셋은 모두 조건 2 다. U1-002·U1-124 는 실행 때 만든 앨범이나 묶음의 무작위 id 를 다음 statement 가 써서, 다시 보낼 때는 접근 범위 규칙이 그 쓰기를 거절했다. U1-274 는 166 번째 statement 가 닿은 row 수가 달랐다(56 대 156).
- **조건 2 의 DB 가 더 쓴 요청**: wger 에서 조건 2 의 DB CPU 합의 62% 가 다섯 요청에서 나왔다. 다섯 모두 agent 가 직접 쓴 검색이 큰 표를 훑었다. 예를 들어 U1-164 는 9만 5천 row 의 식품 표를 `name ILIKE '%…%'` 로 찾아, 조건 2 의 DB 가 110만 row 를 읽었다(조건 1 은 API 의 검색 함수로 8,112 row). 그래서 wger 의 DB 몫은 중앙값에서는 조건 2 가 반 아래지만, 합에서는 두 조건이 갈리지 않는다. ListenBrainz 에서는 조건 2 의 DB 가 1 초 넘게 쓴 요청도 조건 1 보다 적게 썼다(U1-209: 조건 1 의 DB 3,005 ms, 조건 2 1,021 ms; U1-024: 148,070 ms 대 1,032 ms).
- **Immich 의 합은 조건 1 의 요청 하나가 정한다**: U1-052 에서 API agent 가 함수를 11,632 번 불러 서버 CPU 126 초를 썼다(조건 2 는 statement 8 개, 0.28 초). 조건 1 의 합의 89% 가 세 요청에서 나온다. U1-052 를 빼면 합의 비는 0.96 으로 두 조건이 거의 같고, 앱 서버는 36.6, DB 는 0.35 다. 그래서 Immich 의 합의 비 4.44 는 구간(0.55–14.8)이 1 을 넘나든다.
- **Immich 에서 조건 2 의 DB 가 더 쓰는 이유: 보이는 범위의 검사**: 조건 2 의 DB 가 더 쓴 요청이 58 개 가운데 41 개이고, 그 요청들의 DB CPU 중앙값은 조건 1 이 48 ms, 조건 2 가 649 ms 다. 같은 statement(U1-279 의 `SELECT count(*) FROM immich.assets WHERE "ownerId" = … AND "deletedAt" IS NOT NULL`)를 그 사용자의 agent table view 로 돌리면 490–500 ms, 관리자가 원본 표에 돌리면 11–14 ms 였다(2026-11-30, 측정용 stack 의 조건 2 처음 state, 두 번씩). 실행 계획에서 보이는 범위의 조건(주인이거나, 공유 앨범에 있거나, partner 가 공유한 사진)이 row 마다 subquery 로 계산되어 사진 3만 7천 row 를 거의 다 읽는다(buffer page 36,240 대 1,286). 그 밖에 agent 가 직접 쓴 `ILIKE` 검색(U1-035)과 표 셋을 잇는 count(U1-057, 6.3 초)도 있다. 보이는 범위의 검사를 빠르게 하는 일(조건을 index 로 풀 수 있는 모양으로 옮기기)은 아직 하지 않았다.
- **측정을 고친 것** (첫 시험 실행에서 찾음, 본 측정 전): 조건 1 의 RabbitMQ 는 마지막 호출까지만 센다(settle 이 기다리며 그 container 안에서 돌리는 `rabbitmqctl` 의 CPU 가 요청 두 개에 1.3–1.7 초로 잡혔다). 조건 2 의 서버는 제 systemd scope 에서 돌려 container 와 같은 계수기로 센다(`/proc` 의 10 ms 단위로는 statement 하나가 0 ms 로 읽혔다). 조건 2 는 statement 마다 닿은 row 수까지 원래 실행과 맞대 같은 일을 했는지 본다. 고치기 전의 측정은 `units.v1-procstat.jsonl`·`units.smoke*.jsonl` 로 남기고 결과에 쓰지 않는다.

## 결과를 보기 전에 정한 분석

- **위 두 요청을 뺀 성공률도 낸다** (2026-11-27, 실행 전; agent 기본값, 사용자 확인 전): Immich 의 세 조건 성공률과 조건 사이의 차이를 `U1-318`·`U1-562` 를 뺀 story 묶음으로도 내어 모든 story 로 낸 수 옆에 둔다. 논문은 두 요청을 뺀 수를 쓰고 뺀 이유를 밝힌다. 이유: 개발자 자리가 본 요청은 조건 3 이 유리하게 지어졌을 수 있어, 빼는 쪽이 조건 3 에 불리한 쪽이다.
- **넣기 어긋남에 기대는 요청을 뺀 성공률도 낸다** (2026-11-28, 실행 전; agent 기본값, 사용자 확인 전): 어느 한 조건에서라도 초기 상태에 남은 넣기 어긋남(위 §실행 전의 준비 에 적은, 사실의 표와 다르게 들어간 row)에 기대는 요청을 세 조건 모두에서 뺀 story 묶음으로 앱마다 세 조건의 성공률과 차이를 내어, 모든 요청으로 낸 수 옆에 둔다. 논문은 뺀 쪽의 수를 쓰고 뺀 요청의 수를 밝힌다. 이유: 넣기의 실수는 interface 와 상관없이 그 조건만 지게 만든다.
- **PostgreSQL 의 predicate lock 이 모자라 난 오류를 본 실행은 고친 뒤 다시 돌린다** (2026-11-28, 채점 전): 한 PostgreSQL 서버에 동시 transaction 이 많으면 predicate lock 자리가 모자라 statement 가 `out of shared memory` 오류(힌트 `max_pred_locks_per_transaction`)로 끝난다. 그 서버의 `max_pred_locks_per_transaction` 을 1024 로 올린 뒤, 어느 조건이든 실행 자신의 기록(`run.json` 의 단계 결과, `server.jsonl`, 조건 1 이면 그 앱의 응답)에 이 오류가 나온 실행을 모두 다시 돌리고, 첫 기록은 지우지 않고 옆에 둔다. 다시 돌릴 실행은 이 오류의 글자로만 고르고, 실행이 맞았는지 틀렸는지는 보지 않는다(맞은 실행도 다시 돈다). 이유: 이 오류는 interface 와 상관없이 실험 기계의 설정에서 나와, 그 실행이 받은 조건을 다른 실행과 다르게 만든다. 측정된 실행 가운데 이 오류(53200 과 그 힌트)가 나온 실행은 없다(2026-11-29 16:40 에 세 앱의 모든 실행 폴더를 글자로 찾음). `listenbrainz/c2/U1-121/seed100` 의 오류는 아래 줄의 53100 이다.
- **서버의 자원 설정에서 난 DB 오류는 어느 것이든 다시 돌린다** (2026-11-29 16:37, 사용자 쪽 결정, ListenBrainz 를 모든 story 로 잠정 채점한 뒤): 위 줄의 규칙을 우리 서버의 자원 설정에서 나는 DB 오류 전체로 넓힌다. 지금 그 오류는 둘이다: 53200 `out of shared memory`(힌트 `max_pred_locks_per_transaction`)와 53100 `could not resize shared memory segment … No space left on device`. 어느 앱, 어느 조건에나 쓰고, 고르는 방법(실행 자신의 기록에 나온 오류의 글자만 봄, 첫 기록은 지우지 않고 옆에 둠)은 위 줄과 같다. 다시 돈 실행은 driver 의 둘째 pass 에서 돈다. 최종 집계는 성공률을 두 가지로 낸다: 첫 기록으로 낸 것과 다시 돈 기록으로 낸 것. 16:40 에 세 앱의 모든 실행 폴더에서 이 글자를 찾으니 ListenBrainz 조건 2 의 U1-024·121·140·175·203 다섯 실행(모두 11-28 13:50–15:04 에 기록, 모두 앞 150 안)이 53100 을 받았고, 53200 을 받은 실행은 없다. 53100 의 원인은 ListenBrainz 조건 2 의 PostgreSQL(lb22-db)이 `/dev/shm` 64 MB 위에서 posix 공유 메모리로 query 하나에 병렬 worker 를 48 개까지 쓴 것이다. 16:35:40 에 그 서버의 `max_parallel_workers_per_gather` 를 0 으로 했다(`ALTER SYSTEM` 과 설정 다시 읽기, 서버를 다시 시작하지 않음; 결과는 바뀌지 않고 query 의 실행 방법만 바뀐다). 남은 실행이 쓰는 다른 서버(Immich 조건 2·3 의 im1105-db·imc3-db, ListenBrainz 조건 3 의 lb17-db, wger 조건 2·3 의 wg20-db·wg10-db, 조건 1 pool 의 ssim1105-db·sswg20-db·sslb22-db)는 병렬 worker 가 query 하나에 2 개까지이거나(sslb22-db 는 0, mmap) `/dev/shm` 을 6 MB 아래로 써 그대로 두었다. `max_pred_locks_per_transaction` 은 바꾸지 않았다(사용자 결정: 그 오류를 받은 실행이 없고 바꾸려면 서버를 다시 시작해야 한다).
- **4시간 안에 끝나지 않은 실행은 그 조건의 실패로 센다** (2026-11-29, 앞 150 개로 어느 수를 내기 전; 조정자의 결정, agent 기본값, 사용자 확인 전): 고른 실행 가운데 driver 의 마지막 바퀴까지 모든 시도가 실행 시간 제한(4시간)으로 끝난 실행은, 답도 바꾼 것도 없는 실패한 실행으로 센다. driver 를 멈추거나 넘겨받을 때 끝난 시도는 세지 않는다. 그 밖에 기록이 없는 고른 실행이 있으면 지금처럼 최종 집계를 쓰지 않는다. 규칙과 이유는 `README.md` §채점 의 같은 이름의 줄이 갖는다. 시간 제한으로 끝난 시도는 `.failed/` 에 남은 그 시도의 `harness.json` 이 `worker_rc` 124 이고 `times.agent` 가 4시간 이상인 것이고, 멈추거나 넘겨받을 때 끝난 시도는 `--stopped` 파일이 이름을 댄다(그 목록을 만드는 근거는 driver 를 맡은 쪽이 알려 준다). 어느 쪽인지 가리지 못하는 시도가 있으면 집계가 멈춘다.

## 사전 등록과 변경 기록

- **Figure 2 의 수를 임시 참고 눈금으로 그대로 그린다** (2026-12-01, 위 중간 그림 뒤의 사용자 결정): 요청별 상한 판정이 끝나기 전에는 Figure 2 의 수를 넣자는 제안을 사용자가 승인했다. 여섯 앱 모두 `inputs/figure2_bound.json` 의 `count / stories` 를 그대로 쓴다. Figure 7 의 표본 요청과 교집합을 내거나 그 표본 수로 나누지 않고, Built 도 Figure 2 에 그려진 무작위 순서들의 중앙값(`count.random`)을 쓴다. `figure_data_available.py` 가 릴리스 일치를 확인하고 원본의 count·stories 와 SHA256 을 `figure2_reference`·`figure2_reference_source` 에 남긴다. 실행으로 판정하는 `bound` 는 여전히 null 이고, 참고 눈금과 섞지 않는다. 범례는 Fig. 2 support estimate, 캡션은 Figure 2 의 전체 story 집합에서 낸 참고 추정치라 막대가 눈금을 넘을 수 있고 요청별 상한이 아니라는 점을 밝힌다. 여섯 앱의 눈금 18개를 모두 그리고, Joplin 의 성공률만 TBD 로 둔다. 배치는 두 단 전체 폭에 여섯 앱 한 줄이고, 막대 폭은 종전보다 25% 줄였다(같은 대화의 사용자 결정).

- **확정된 성공률부터 Figure 7 에 넣는다** (2026-12-01, 사용자 결정): 실패 원인 분류가 남아 있어도, 평가하는 요청마다 채점이 끝난 조건의 성공률은 그림에 넣는다. `scripts/figure_data_available.py` 가 사전 등록한 요청 선택·제외 규칙을 적용하고 최신 `grades.jsonl` 을 읽어 계산한다. 평가 요청의 채점이 하나라도 없거나 pending 이면 그 조건의 값은 null 이고 그림에는 TBD 로 보인다. 요청·채점·계획 파일의 SHA256 을 그림 데이터에 적는다. 실패 원인과 상한은 성공률 계산에 쓰지 않는다. 아직 실행으로 검증하지 않은 요청별 상한은 null 로 두고, Figure 2 의 눈금을 대신 넣지 않는다. 이번 중간 그림은 다섯 앱의 성공률을 검정 숫자로, Joplin 의 세 성공률과 상한 눈금은 TBD 로 표시한다. 여섯 앱은 세 앱씩 두 줄에 놓는다. 채점과 원인 분류가 모두 끝난 뒤의 최종 집계는 기존 등록된 스크립트로 별도로 만든다.

- **채점 작업의 실패를 호출자에게 돌려준다** (2026-12-01, 새 채점 뒤 발견): `scripts/grade_all.sh` 는 채점·원인 분류·집계가 실패해도 마지막 `echo` 의 성공 코드를 반환했다. 10:57 의 `ss-qrule-gradeW` 가 Claude 계정 한도로 Immich 원인 분류를 마치지 못하고 집계도 실패했지만 종료 코드는 0 이었고, 뒤의 그림 데이터 생성은 앞선 집계를 읽었다. 이제 각 조건의 실패를 모아 하나라도 실패하면 집계 전에 작업을 실패로 끝내고, 집계 실패도 그대로 반환한다. 세 실패 경로와 정상 완료를 모델·DB 없이 재현하는 시험 네 개가 고치기 전에는 세 개 실패했고 고친 뒤 모두 통과했다(`tests/test_grade_all.py`). 성공 기준·프롬프트·실행 기록은 바뀌지 않는다. 같은 날 `grade_casa.py` 의 고정 릴리스 목록을 없애 Joplin 을 포함한 각 조건 1 의 frozen manifest 에서 릴리스를 읽도록 했다. `story_groups.py` 와 `story_gains.py` 도 새 앱의 별도 supported sets 와, 사전 등록한 제외 목록에 없는 앱은 평가한 요청 전부를 유지하는 규칙을 따른다. 이 네 실행·분석 보조 파일은 사전 등록의 해시 대상이 아니다. 이전 집계와 그림 데이터는 최종 결과로 쓰기 전에 새 grades 와 원인 분류에서 다시 만든다.

- **앱마다 따로 등록한다; wger 를 먼저 등록하고 먼저 돌렸다** (2026-11-28): 앱마다 `inputs/prereg.<앱>.json`(공용 묶음 + 그 앱의 묶음)을 `scripts/story_prereg.py --app` 으로 등록한다. wger 는 넣기를 다시 한 뒤 02:53 에 등록하고(dataact 0cfcc44b) 그 뒤에 돌렸다. ListenBrainz 와 Immich 는 준비가 끝나면 같은 공용 코드로 등록한다. 앱을 등록한 뒤 그 매니페스트가 해시한 파일(공용 코드와 입력 포함)을 바꾸면 이 절에 무엇을 왜 언제 바꿨는지 한 줄을 적는다 (원칙 3).
- **요청마다 세 번에서 한 번(seed 100)으로 줄였다** (2026-11-28 10:56, 사용자 결정; `../../REQUIREMENTS.md` §평가 의 첫 줄): 온도 0 이라 여러 번 돌려도 거의 같은데, b200 의 GPU 를 한두 개만 받는 동안 세 번씩 돌리면 마감 전에 끝나지 않는다(조건 1·2 의 실행 하나가 약 25분). wger 는 세 번으로 등록했고, 이 결정 때 실행 248개(그 가운데 seed 100 은 93개)가 기록돼 있었으며 채점한 것은 없었다. seed 101·102 의 기록은 지우지 않고 남기되 채점과 집계에 쓰지 않는다. driver 와 채점·집계를 바꾼 것은 아래 줄에 적는다.
- **옛 시작 상태로 한 첫 wger 실행은 멈추고 버렸다** (2026-11-28 00:39 시작, 01:08 중단): 넣기 단계의 지시문이 바뀌어 wger 의 시작 상태와 확인 SELECT 를 다시 만들게 되었고, 조건 1 의 실행은 모두 pool 의 토큰 찾기 실패로 끝났다(747a651c 에서 고침). 그 기록은 casablanca 의 `story_success/runs/abandoned/e1wger/` 로 옮겼고 이 tag 는 다시 쓰지 않는다. 그 실행은 결과를 보지 않았고 채점하지 않았다.
- **사용자가 아직 검토하지 않은 README 규칙이 wger 의 등록에 들어 있다** (agent 기본값): 기기에만 있는 것·앱 밖 프로그램의 결과·실제 파일이 필요한 요청·앱 밖 참고 데이터 찾기·앱이 갖고 나오는 목록 세기·사실의 표에 없는 것을 기대하는 요청을 빼는 규칙, 앱 밖의 일 없이 풀리는 X story 의 채점, 그 사용자의 계정, 확인 SELECT 가 저장된 표를 읽는 것, 정답 변경이 그대로 두는 row 와 column, 지우고 다시 더한 row, 해냈지만 더 바꾼 끝 상태, 확인 시험의 두 호출이 갈린 끝 상태, 요청이 기대는 사실을 그 조건이 담지 못했을 때, 대역 client(§정할 것 3).
- **wger 의 측정을 요청마다 한 번(seed 100)으로 바꾼 기술 기록** (2026-11-28): 11:04:11 에 tag `e2wger` 의 driver(코드 0cfcc44b)를 SIGKILL 로 멈췄다. 그 코드에는 serve job 을 남기고 멈추는 방법이 없어, 스스로 멈추면 serve job 을 취소해 GPU 3 이 큐로 돌아갔다. 11:07:43 에 같은 tag 로 새 driver 를 `--seeds 100` 으로 띄웠다(코드 e748197e, `harness/driver.py`: plan 보다 적은 seed 로 같은 순서를 잇는 것, `stop --handover`; casablanca tmux `ss-e2wger-s100`). serve job 552(GPU 3), 551(GPU 2), 553(GPU 기다림), 554(큐)는 취소하지 않았고, heartbeat 가 끊긴 사이는 약 3분 반이었다(serve 는 20분 뒤에 끝남). 옛 driver 의 worker 48개는 driver 가 죽은 뒤 끝나지 않고 남아 SIGKILL 로 끝냈고, 새 실행은 casablanca 에서 컨테이너가 만들어지지 않던 동안(11:08–11:17, 다른 작업까지 runc 가 멈춤) 기다렸다가 11:17 부터 model 에 요청을 보냈다. 멈출 때 돌던 48개 가운데 seed 100 의 9개(c1 U1-038·U1-049·U1-064·U1-134·U1-201, c2 U1-038·U1-064·U1-134·U1-201)는 기록 없이 끝나 새 driver 가 `.failed/` 로 옮기고 처음부터 다시 돌리며, seed 101·102 의 39개는 기록 없이 폴더만 남았다. 그때까지의 기록 249개 가운데 seed 100 의 93개를 쓰고, seed 101·102 의 156개와 남은 39개 폴더는 디스크에 두되 쓰지 않는다. tag 의 `plan.json`(세 seed, 2025개)은 그대로이고 seed 를 줄여 돈 것은 `seeds.jsonl` 이 적으며, 새 driver 의 계획은 675개다. 채점 코드는 c2942cfd 에서 바꿨다: `analysis.json` 의 seeds 를 [100] 으로, `scripts/story_grade.py` 는 그 seed 만 채점, `scripts/story_aggregate.py` 는 story 의 성공을 그 한 실행의 결과로 셈, `scripts/figure_data.py` 는 머리말만. 이 네 파일은 `inputs/prereg.wger.json`(0cfcc44b) 의 grading_and_aggregation_code 묶음이 해시하므로 이제 그 매니페스트와 다르고, 매니페스트는 고치지 않았다. 새 driver 는 등록과 같은 채점 코드를 가진 e748197e 사본에서 사전 등록 검사를 통과했다. 검사가 이 바뀜을 받아들이는 방법은 아래 줄이 적는다. 두 runner 의 단독 실행 기본값 `--seeds 100 101 102`(`harness/state_runner.py`, `harness/api_runner.py`)는 같은 매니페스트가 해시해 그대로 두었다. driver 는 seed 를 직접 넘긴다.
- **wger 의 사전 등록 검사는 변경 기록 파일을 읽는다** (2026-11-28): `scripts/story_prereg.py` 의 검사는 이제 `inputs/prereg.wger.json` 과 함께 `inputs/prereg.wger.amend.json` 을 읽는다. 그 파일의 항목은 등록 뒤 바뀐 해시 대상 파일마다 파일, 묶음, 새 sha256, 날짜, 이유, 그 바뀜을 적은 이 절의 줄 제목을 갖는다. 검사는 등록된 해시와 다른 파일을, 그 파일의 지금 해시와 정확히 같은 항목이 있고 그 줄이 이 절에 있을 때만 통과시키고, 적지 않은 바뀜과 사라지거나 더해진 파일은 여전히 거절한다. 매니페스트는 고치지 않았다. 지금 항목은 위 줄이 적은 채점 코드 네 파일(`analysis.json`, `scripts/story_grade.py`, `scripts/story_aggregate.py`, `scripts/figure_data.py`; 요청마다 한 번, 사용자 결정 2026-11-28 10:56)과, 이 기능을 더하느라 바뀐 `scripts/story_prereg.py` 다. 그래서 wger 의 driver 는 지금 main 의 사본에서 띄울 수 있다.
- **공용 `llm.py` 의 effort 대체 변수는 wger 의 채점을 바꾸지 않는다** (2026-11-28): wger 의 등록 뒤 0e633489(개발자 실험의 시험 참가자가 모든 model 호출을 낮은 effort 로 돌리는 기능)가 `shared/eval/llm.py` 에 환경 변수 `EXOAPP_EFFORT_OVERRIDE` 를 더했다. 그 변수는 `developer_study/session.py` 만 정하고 이 실험의 어느 작업도 정하지 않으므로, 채점의 답 읽기와 원인 호출은 등록한 model 과 effort 그대로 돈다. 이 바뀜은 `inputs/prereg.wger.amend.json` 에 적었다.
- **ListenBrainz 조건 1 의 pool 은 시작 상태의 playing now 를 Redis 에 넣는다** (2026-11-28, ListenBrainz 의 등록 전): 원래 앱은 사용자의 "playing now" 를 Redis 에 두어, 데이터베이스만 복사하는 pool 의 시작 상태에는 없었다(그것에 기대는 요청: U1-002·U1-003·U1-005·U1-007·U1-333·U1-335 등). driver 가 조건 2 의 시작 상태에서 `listenbrainz.playing_now` 의 row 를 읽고, pool 인스턴스는 시작할 때마다 그 가운데 고정된 순간(2026-10-19 09:30 -07:00)에 아직 재생 중인 것을 릴리스 자신의 `put_playing_now` 로 자기 Redis 에 쓴다(`harness/pools.py`, `harness/driver.py`, 05f0df07). 조건 2 의 row 둘 가운데 jonah_r 의 것은 그 순간 2분 전에 끝나 쓰지 않고, mirakowal 의 것(Adrianne Lenker – Fool, 그 순간에 240초 남음)을 쓴다. Redis 는 남은 시간을 실제 시계로 세고 앱의 시계는 그 순간에 멈춰 있으므로, 키에는 240초에 실행 하나보다 긴 6시간을 더한 만료를 주어 실행 내내 재생 중으로 보이게 했다. 조건 2 의 멈춘 시계에서 그 row 가 실행 내내 재생 중인 것과 같게 하려는 것이다. 인스턴스를 점검할 때마다 원래 앱의 API(`/1/user/<이름>/playing-now`)로 그 곡이 보이는지 읽고, casablanca 에서 인스턴스 하나로 확인했다(mirakowal 은 Fool 이 보이고 jonah_r 은 비어 있음). `pools.py` 와 `driver.py` 는 wger 의 매니페스트가 해시하지 않아 wger 의 등록과는 상관이 없다.
- **ListenBrainz 를 등록하고 wger 가 쓰던 serve job 에 붙였다** (2026-11-28): ListenBrainz 의 매니페스트 `inputs/prereg.listenbrainz.json` 은 코드 392aeee1 에서 썼고(da681514), 그 뒤 사본에서 두 앱의 검사가 모두 통과했다. 12:05–12:14 에 `driver.py prepare` 로 ListenBrainz 의 세 조건 시작 상태와 조건 1 의 pool 인스턴스 30개(playing now 가 든 것)를 미리 띄웠고, 12:15 에 tag `e2wger` 의 driver 에 `stop --handover` 를 보냈다. 그 driver 는 새 실행을 시작하지 않고 돌던 63개를 30분 기다린 뒤 남은 22개(모두 wger seed 100, 다시 돌림)를 끝내고 12:46:24 에 serve job 551·552·553·554 와 두 pool 을 남긴 채 끝났다. 1초 뒤 같은 tag 의 driver 가 wger 와 ListenBrainz 를 함께(seed 100, 1449개, 그 가운데 1190개가 남음) 이어 받았다(코드 86db9dba, `harness/driver.py` 의 앱 더하기; casablanca tmux `ss-lbhandover`). serve job 은 취소하지 않았다. 그래서 ListenBrainz 의 실행 기록은 `runs/e2wger/listenbrainz/` 에 있다.
- **실행 속도를 재고 조건 1 의 pool 을 늘렸다** (2026-11-28): 조건마다 같은 순서로 번갈아 시작하는 방식에서 조건 1 이 pool 인스턴스 30개를 다 쓰면 그 뒤의 조건 2·3 실행도 시작하지 못해(12:46–13:30 에 실행 자리 96개 가운데 43–80개만 참), GPU 하나에 요청이 2–13개였다. ListenBrainz 조건 1 의 실행 하나는 인스턴스 준비에 평균 369초, agent 에 313초, settle 에 70초가 걸렸다. 그래서 두 앱의 pool 을 60개로 늘리고(`driver.py prepare --grow`, 22f8dae0; 30번부터의 인스턴스는 따로 둔 port 묶음) handover 로 새 driver 에 넘겼다. 실행 순서는 바꾸지 않아, 조건들은 README §측정 대로 한 순서로 번갈아 시작한다. 실행 자리를 GPU 마다 36개로 늘려 본 13:32–14:06 에는 GPU 마다 요청이 32개(serve 의 최대)에 이르렀지만, vLLM 의 prefix cache 적중률이 14–43% 로 떨어지고 생성 속도가 오히려 줄어, GPU 마다 24개(기본값)로 되돌렸다(14:33). ListenBrainz pool 의 PostgreSQL 은 인스턴스 60개에서 컨테이너의 64 MB `/dev/shm` 을 채워 두 번(13:46, 14:3x) 서버가 다시 시작했고, 그때 돌던 조건 1 실행이 기록 없이 끝나 driver 가 다시 돌린다. parallel query 를 끄고(80f459ed) 공유 메모리를 데이터 폴더의 파일에 두게 하여(14:53 에 그 서버만 다시 시작, c50267f1) 그 뒤로는 같은 오류가 없다. 세 번의 handover(12:46, 13:31, 14:33)에서 serve job 551–554 는 취소하지 않았고, handover 때 끝낸 실행(13:31 에 69개, 14:32 에 97개)은 처음부터 다시 돈다.
- **실행을 시작하는 방법을 더 바꿨다(실행 하나는 그대로)** (2026-11-28): 15:49 의 handover 에서 GPU 마다 실행 자리를 16개로 줄였다. 그때 vLLM 의 prefix cache 적중률은 87–95% 였다(GPU 마다 36개일 때는 14–43%). 사용자의 결정(16:11)으로 serve job 551(GPU 2)을 jingyulee 의 job 555 에 넘겼다. 16:22 에 그 endpoint 를 실행들이 고르는 목록에서 빼고, 그 GPU 의 요청이 0 이 된 뒤인 16:23 에 551 만 취소했다. 그 GPU 에서 돌던 실행은 다른 GPU 로 옮겨 이어 돌았다. 16:58 의 handover 부터는 serve 셋(552–554)으로 돈다. 조건 1 pool 은 앱마다 90개이고, 인스턴스는 template 의 복사본 6개 가운데 하나에서 다시 만든다(복사본의 표 hash 는 template 과 같은지 확인함, 45a016ac). 시작 창은 300 이다: 한 실행이 그 조건의 pool 이 다 차서 기다리면, 순서상 뒤의 299개 가운데 다른 조건의 실행이 먼저 시작할 수 있다(README §측정 의 한 순서에서 시작 시각만 옮김). 실행 자리는 GPU 마다 24개이고, serve job 의 ETA 는 Immich 의 1491개를 더해 잰 속도로 고친다(e17270b5). 이 설정에서는 17:00–17:20 에 prefix cache 적중률이 4–38% 로 떨어지고 기록된 실행이 3개뿐이었다. ListenBrainz 조건 1 의 인스턴스 준비도 669초로 빨라지지 않았다. 그래도 끝나지 않은 실행을 더는 끝내지 않으려고, 이 driver 를 그대로 둔다. 15:49 와 16:58 의 handover 에서 끝낸 실행 73개와 56개는 처음부터 다시 돈다.
- **GPU 마다 16개로 되돌리는 handover 를 실행을 끝내지 않고 하는 중이다** (2026-11-28 17:22 부터): 17:22 에 `stop --handover --wait 86400` 을 보내, 지금 driver 는 새 실행을 시작하지 않고 돌던 72개가 모두 끝나기를 기다린다. 끝나면 같은 tag 의 driver 가 serve 셋에서 GPU 마다 16개, 시작 창 300, 조건 1 pool 은 앱마다 90개로 이어 받는다(casablanca tmux `ss-lbhandover8`). 그 driver 를 기다리는 동안 serve 의 heartbeat 를 이어 간다. 조건 1 인스턴스는 17:22 부터 다시 template 자체에서 다시 만든다(pool.json 에서 복사본 이름을 뺌). 복사본으로 잰 669초는 실행 36개가 한꺼번에 시작할 때 잰 값이라 369초와 견주기 어렵지만, 사용자 쪽 결정대로 되돌렸다. 복사본 DB 12개는 지우지 않고 쓰지 않는다. 같은 시각 GPU 마다 잰 값(3분 동안 끝난 요청): prompt 가 평균 23,600–27,100 token, 생성이 1,600–2,800 token, 한 요청이 255–437초, prefix cache 적중률 8–12%, KV cache 사용 46–65%. 단계 하나가 몇 분씩 걸리는 사이에 그 실행의 앞 단계 prefix 가 cache 에서 밀려나, 단계마다 prompt 전체를 다시 계산한다. GPU 마다 16개로 바꾼 18:15 뒤에도 18:55 의 적중률은 0–4% 여서, 동시에 도는 실행의 수가 적중률을 정한다는 설명은 맞지 않았다. 15:59 의 87–95% 는 driver 가 새로 시작해 실행들이 같은 앞부분(지시문과 state documentation)을 보내던 때의 값이다. 기다리는 동안 기록되는 실행은 10분에 3개 안팎이다(17:22 의 72개가 18:09 에 60개).
- **GPU 마다 16개로 바꾸려고 돌던 실행 60개를 끝냈다** (2026-11-28 18:10–18:15): 실행이 다 끝나기를 기다리면 세 시간 넘게 걸려, 사용자 쪽 결정으로 18:10 에 남은 60개를 끝내고(실행 결과를 보고 고른 것이 아니다; 그때 돌던 실행 전부다) 18:15 에 같은 tag 의 driver 가 serve 셋(552–554)에서 GPU 마다 16개로 이어 받았다(남은 실행 778개). 끝낸 60개는 같은 seed 로 처음부터 다시 돈다.
- **serve job 552 가 다른 작업 때문에 GPU 3 에서 거듭 내려왔다** (2026-11-28 18:1x–18:34): 다른 대화(3b4d183e)가 18:15–18:29 에 `hcs preempt 552 557`, `558 559`, `560 561` 로 그 GPU 를 짧은 작업(ss-bl-s…, 3–5분씩)에 빌렸고, 큐는 그때마다 serve 를 같은 제목(ss-e2wger.2)으로 다시 넣어 562 가 18:34 부터 돈다. 이 일로 끝난 실행은 없다. 그 serve 를 쓰던 실행은 다른 GPU 로 옮겨 이어 돌았고, 옮긴 뒤에는 돌아오지 않아 18:55 에 GPU 1 에 요청이 32개, GPU 3 에 1개였다. 18:15–18:55 에 기록된 실행은 1개다.
- **serve 의 속도와 GPU 마다 16개를 두는 이유** (2026-11-28, vLLM 기록에서 확인): vLLM 0.25.1 은 Gemma-4 31B 를 TRITON_ATTN 으로 돌린다. 기록에 따르면 후보는 TRITON_ATTN 과 FLEX_ATTENTION 뿐이고, "FA4 on Blackwell does not support head_size=256 [그리고 512] due to TMEM capacity limits" 라 FA4 를 쓰지 못한다. 그래서 이 vLLM 에서는 이 모델에 더 빠른 kernel 이 없다. vLLM 0.25.1 의 Triton attention 은 kernel 이 둘이다: `v1/attention/backends/triton_attn.py` 의 seq_threshold_3D 는 128 // (KV head 수 16) = 8 이고, `v1/attention/ops/triton_unified_attention.py` 는 요청이 8개 이하이고 prefill 이 없을 때만 나눠 계산하는 kernel 을 쓰며, 그보다 많으면 다른 kernel 을 쓴다. serve/e2wger/ 의 vLLM 기록 일곱 개에서 10초마다의 생성 속도를, 돌고 있는 요청 하나가 KV 를 15–30k token 쓰는 때로 한정해 돌고 있는 요청 수로 나누면(표본 9,843개), GPU 하나의 생성 속도 중앙값은 1–4개 150, 5–8개 268, 9–12개 143, 13–16개 168, 17–20개 158, 21–24개 191, 25–28개 193, 29–32개 215 token/s 다. 그래서 GPU 하나에 동시에 도는 model 호출은 8개 이하가 가장 빠르고, 그보다 많으면 32개까지 그에 못 미친다. 다음 driver 는 endpoint 마다 동시 호출을 8개로 묶고(`--call-cap 8`), 일부 실행이 준비나 도구 실행 중인 것을 생각해 실행 자리를 GPU 마다 12개로 둔다. 18:15 뒤 GPU 1 에 요청이 32개, GPU 3 에 1–3개였던 것은 위 줄의 preempt 때 GPU 3 의 요청이 GPU 1 로 옮겨 가 그 자리에 남았기 때문이다(새 실행은 세 endpoint 에 고르게 간다).
- **같은 tag 를 실행을 끝내지 않는 successor driver 로 넘겼다** (2026-11-28 20:34–20:37): 20:34 에 지금 driver 에 `stop --handover --wait 86400` 을 보내, 그 driver 는 새 실행을 시작하지 않고 돌던 48개를 끝까지 돌린다. 20:37 에 같은 tag 의 driver 를 `--successor` 로 띄웠다(코드 e8c0fd83; casablanca tmux `ss-e2wger-succ`): serve 셋(553·554·562)에서 GPU 마다 실행 자리 12개, endpoint 마다 동시 model 호출 8개(`--call-cap 8`), 시작 창 300, 새로 내는 serve 는 MAX_SEQS=8. 새 실행은 호출 여유가 가장 큰 endpoint 로 가고(옛 driver 의 호출은 vLLM 의 metrics 로 센다), 옛 driver 의 실행은 그 driver 가 끝낼 때까지 손대지 않으며, 옛 driver 가 끝나면 이 driver 가 tag 의 lock 을 잡는다. 이 넘기기는 끝난 실행이 없다. 넘기기를 쓰기 전에 e2wger 의 serve 를 빌려 쓰는 시험 tag(wger 조건 2·3, 시작 상태의 복사본)로 옛 driver 가 끝나면 lock 을 넘겨받는 것까지 확인했고, 그 시험에서 찾은 실수(옛 driver 가 막 기록한 실행을 다시 시작함, 0206617a)를 고쳤다. 시험 tag 와 그 DB 는 지웠다. 20:37 에 먼저 띄운 successor 는 옛 driver 의 실행 48개를 모든 자리에 세어 GPU 3 을 비워 두어, 실행을 시작하기 전에 내리고 고친 것(e8c0fd83)으로 다시 띄웠다.
- **successor 로 넘긴 뒤 한 시간** (2026-11-28 20:37:43–21:44): 두 driver 를 합쳐 기록된 실행은 83개(시간당 약 74개)다. 넘기기 전 18:15–20:15 에는 10분에 4–5개(시간당 약 25개)였다. 21:44–21:46 에 GPU 마다 잰 값: GPU 3(successor 의 실행만, 호출 8개) 생성 192 token/s, prefix cache 적중 57%; GPU 0(호출 9개) 115 token/s, 27%; GPU 1(옛 driver 의 실행이 몰린 곳, 호출 24개) 59 token/s, 0%. 옛 driver 에는 실행 31개가 남아 있고, GPU 1 은 그 실행이 끝나야 비워진다. 이 시간에 기록 없이 끝난 실행은 없다.
- **Immich 를 더할 준비** (2026-11-28 22:16–22:29): `driver.py prepare --apps ... immich --pool-size 24` 로 Immich 의 세 조건 시작 상태와 조건 1 pool 인스턴스 24개(GPU 마다 실행 자리 12개, 호출 8개에서 조건 1 이 동시에 돌 수 있는 수보다 넉넉함)를 띄웠다(코드 1deccfba). driver 는 Immich 가 plan 에 있으면 첫 실행 전과 그 뒤 4분마다 각 조건이 닿는 machine-learning 서비스(조건 1 pool 의 `ssim1105-ml`, 조건 2 의 `im1105-ml`, 조건 3 의 `imc3-ml`)에 CLIP 문장 encoding 을 한 번씩 보낸다: 모델을 미리 올려도 첫 호출이 52초 걸렸고 조건 2 의 `immich_encode_text` 는 60초 뒤에 포기한다. 준비 때의 첫 호출은 1.54초, 11.1초, 0.09초였다.\n- **옛 driver 의 18:15–18:27 실행이 4시간 제한에 걸렸다** (2026-11-28 22:15–22:28): 그 가운데 16개가 run.json 없이 끝나(worker exit 124) 옛 driver 가 `.failed/` 로 옮겼다. 이 실행들은 기록이 없으므로, 옛 driver 가 남은 실행을 마치고 끝나면 successor 가 호출 제한 안에서 처음부터 다시 돌린다(successor 는 옛 driver 가 돌던 단위를 그 driver 가 끝날 때까지 시작하지 않는다).
- **Immich 를 등록하고 같은 tag 에 더했다** (2026-11-29 03:07–03:12): `inputs/prereg.immich.json` 은 코드 92395146 에서 썼고(ad784b82; 살아 있는 요청 478), 그 뒤 사본에서 세 앱의 검사가 모두 통과했다. 03:08 에 지금 driver 에 `stop --handover --wait 86400` 을 보내고, wger·ListenBrainz·Immich 를 함께 맡는 successor 를 띄웠다(casablanca tmux `ss-e2all-succ`; 같은 설정: GPU 마다 실행 자리 12, endpoint 마다 호출 8, 시작 창 300, 새 serve 는 MAX_SEQS=8, machine-learning 서비스 데우기). 계획은 2883개, 남은 것은 1504개이고, Immich 의 첫 기록은 03:11:58 이다. 끝난 실행은 없다. 넘기는 동안 두 driver 가 호출 자리 폴더를 따로 써서 GPU 마다 호출이 8개를 넘었고(03:11 에 12–13개), 새 successor 는 옛 driver 의 호출을 자기 실행이 늘 때마다 다시 빼어 GPU 마다 12개씩 바로 시작했다. 다음 넘기기부터는 한 serve tag 의 driver 들이 호출 자리를 함께 쓰고 옛 driver 의 호출을 한 번 잰 값으로 둔다(1e758c11). 옛 driver 가 남은 실행을 마치면 다시 8개가 된다.\n- **4시간 제한에 걸린 16개** (2026-11-29 03:11 확인): 옛 driver 가 23:01 에 끝난 뒤 첫 successor 는 이 단위들을 차례의 끝에 두어 03:08 까지 시작하지 않았고, 03:08 의 successor 의 차례에 원래 자리로 들어 있다(16개 모두 기록도 폴더도 없음, 빠진 것 없음).\n- **GPU 3 의 SM clock** (2026-11-29 03:06, 메모): GPU 3 은 1665 MHz 였고 다른 GPU 는 1905–1965 MHz 였다. 같은 때 GPU 마다 호출 8개에서 생성 속도의 15분 중앙값은 GPU 1 301, GPU 0 359, GPU 3 277 token/s(합 약 940, 호출 제한 전 약 500)였다.\n- **채점 때 주의** (I2, 2026-11-29): Immich U1-295 의 조건 3 확인 SELECT 는 한 번 도는 데 약 11분 걸린다.
- **GPU 둘이 거의 멈춘 까닭과 endpoint 마다의 context 예산** (2026-11-29 07:45–08:00): 03:30 무렵부터 시간당 약 30개만 기록되었고, 07:30–07:45 생성 속도 중앙값은 GPU 0 2, GPU 3 1, GPU 1 186 token/s 였다(호출은 모두 8개). Immich 조건 1 의 대화가 크다: 07:49 에 끝난 Immich 실행 가운데 단계마다의 가장 큰 prompt 는 조건 1 에서 중앙값 32,614, 상위 10% 152,534, 최대 249,164 token 이고(38개 가운데 11개가 60k 넘음), 조건 2 는 중앙값 10,911, 조건 3 은 12,487 이다. GPU 하나에 실행 약 12개의 대화를 합친 것이 KV cache(968,302 token)를 넘으면, 호출 사이의 실행은 앞 단계 prefix 를 잃고 다음 호출이 100–250k token 을 다시 계산하며, 그동안 다른 호출은 거의 나아가지 못한다. 4시간 제한에 걸려 처음부터 다시 도는 실행도 생겼다(Immich c2 U1-488·U1-220, c3 U1-427·U1-281, ListenBrainz c2 U1-100). 그래서 다음 driver 는 실행마다 호출 뒤에 그 대화의 token 수(prompt + completion)를 알리고, endpoint 마다 그 합을 800k 이하로 둔다: 새 실행은 합에 30k 를 더해도 맞는 endpoint 가운데 여유가 가장 큰 곳에서만 시작하고, 호출은 그 endpoint 를 예산 위로 넘길 때 다른 호출이 열려 있으면 기다리며 다른 endpoint 로 옮기지 않는다. 넘기는 동안 옛 driver 의 대화는 그 endpoint 의 KV cache 사용량으로 세고, 사용량이 70% 를 넘는 endpoint 에서는 시작하지 않는다(7d041e47, 1f83cb72). e2wger 의 serve 를 빌린 시험 tag 로 실행이 token 수를 알리고 driver 가 그 합을 쓰는 것을 확인한 뒤, 07:59 에 `stop --handover --wait 86400` 과 successor(casablanca tmux `ss-e2ctx-succ`, `--context-budget 800000 --start-context 30000 --kv-start-limit 0.70`, 다른 설정은 그대로)로 넘겼다. 이번에는 새 driver 가 옛 driver 의 호출 자리 폴더를 함께 쓴다. 4시간 제한과 돌던 실행은 그대로 두었고, 끝낸 실행은 없다.
- **옛 driver 의 실행 29개를 끝냈다** (2026-11-29 08:26–08:28, 사용자 쪽 결정): successor 가 옛 driver 의 대화를 KV cache 사용량으로 세었는데 그 값은 돌고 있는 호출만 세어, 호출 사이의 옛 실행을 빈자리로 보고 GPU 마다 실행이 약 22개가 되었다. 그래서 옛 driver(2524477)에만 SIGTERM 을 두 번 보내 돌던 29개를 끝냈다. 고른 기준은 어느 driver 의 실행인지이고, 실행의 결과는 보지 않았다. 끝낸 단위: Immich c1 U1-111·177·318·356·437·483·491, c2 U1-111·127·177·189·213·386·437·439·453·483·492·519·529·553·558, c3 U1-189·318·439, ListenBrainz c1 U1-022·154, c2 U1-143·241. 모두 지금 기록이 없고(08:28 에 기록된 것 0, 옛 폴더는 `.failed/`), 같은 seed 로 처음부터 다시 돈다. 08:28:05 에 successor(329442)가 tag 의 lock 을 잡았다. successor 는 옛 driver 가 돌던 단위를 그 driver 가 끝날 때까지 시작하지 않으면서 만날 때마다 차례의 끝으로 옮겼으므로, 이 29개는 원래 자리가 아니라 남은 차례의 끝 쪽에 있고, 빠지거나 두 번 도는 것은 없다(시작할 때마다 기록이 있는지 다시 본다, 0206617a). 다음 driver 부터는 다른 driver 의 실행을 KV 지표로 세지 않는다: 그 실행이 알린 token 수, 알린 것이 없으면 그 앱과 조건의 끝난 실행에서 가장 큰 prompt 의 90번째 백분위수로 센다(d4045efa).
- **옛 실행을 끝낸 뒤 한 시간** (2026-11-29 08:28–09:25): 기록된 실행 88개(시간당 약 93개; Immich c1 27, c2 30, c3 30, wger c1 1). endpoint 마다 대화의 합은 예산 안이었다(09:25 에 GPU 1 309k, GPU 3 536k, GPU 0 660k token). 그래도 15분 생성 중앙값은 GPU 1 198, GPU 0 1, GPU 3 1 token/s 이고 vLLM 이 낸 prefix cache 적중률 중앙값은 48%, 35%, 24% 다(2분 측정: 296·70·63 token/s, 73%·26%·13%). 멈춘 두 GPU 에는 160–170k token 의 대화(Immich c2 U1-555·U1-364·U1-521, c1 U1-051)가 있어, 그 prefix 가 cache 에서 빠지면 호출 하나가 긴 prefill 이 되고 그동안 다른 호출이 거의 나아가지 못한다. 합이 KV cache 보다 작은데도 그 prefix 가 빠지는 까닭은 아직 확인하지 않았다. 기록은 1636/2883 이고(wger 659/675, ListenBrainz 753/774, Immich 228/1455), 이 속도면 남은 1247개에 약 13–14시간이 든다.
- **prefix cache 가 빠지는 것은 대화의 합보다 호출 사이의 시간이 정한다** (2026-11-29 09:30, 끝난 실행의 단계 기록 23,766 쌍): 앞 호출의 prompt 의 90% 미만을 cache 에서 받은 호출(빠짐)은 33% 다. 앞 호출이 시작된 뒤 다음 호출까지의 시간으로 나누면 30초 미만 2.7%, 30–60초 16.9%, 60–120초 44.7%, 120–300초 83.7%, 300초 넘음 98% 이상이고, 같은 endpoint 의 다른 대화의 합이 300k 미만이어도 300초 넘게 지나면 98.8% 가 빠진다. 다른 대화의 합으로 나누면 100k 미만 13.6% 에서 500–600k 81.4% 로 오르지만, 시간을 묶어 보면 그 영향은 작다(60초 미만에서 8.1%·14.1%·23.5%, 60–300초에서 55.8%·72.6%·67.2%). vLLM 0.25.1 의 `SlidingWindowManager.find_longest_cache_hit` 는 sliding window(1,024 token)만큼 이어진 block 이 cache 에 있는 가장 긴 위치까지만 맞힌 것으로 보므로, 앞 호출의 끝 1,024 token 의 sliding-window block 이 빠지면 전체 attention 의 prefix 가 남아 있어도 처음부터 다시 계산한다. 그 block 은 앞 호출이 생성하는 동안 일찍 풀려 다시 쓰일 block 의 앞쪽에 서므로 몇 분 안에 다른 호출이 가져간다. 그래서 endpoint 마다 대화의 합을 더 낮추는 것은 거의 도움이 되지 않는다. 시각은 단계 기록에서 다시 만든 값이다(단계마다의 시작 시각은 기록되지 않아, 호출 시간과 그 밖의 agent 시간을 고르게 나눠 둔 값).
- **호출마다의 cache refresh** (2026-11-29 09:36–09:47, serving 최적화): 실행의 model 이 호출을 받자마자 같은 endpoint 에 같은 요청(같은 메시지와 chat_template_kwargs, temperature 0, max_tokens 1)을 한 번 더 보내고 그 출력은 버린다. agent 의 단계가 아니라 run.json 의 단계와 사용량에 들지 않고, 실행 폴더의 `model_refreshes.jsonl` 에 따로 적으며, 호출 자리(8개)를 쓰지 않는다. 다음 호출은 그 refresh 가 끝난 뒤에 보낸다. 같은 prompt 라 앞 호출의 prefix 를 찾고, 마지막 sliding-window block 이 이미 다시 쓰였으면 그것만 다시 계산해 가장 최근에 풀린 block 으로 남긴다. agent 가 받는 모델, prompt, 출력은 같다. e2wger 의 serve 를 빌린 시험 tag(wger 조건 2·3)에서 refresh 뒤의 다음 호출 11번이 모두 앞 prompt 를 cache 에서 받았다(64 token 안쪽). 09:47 에 `--refresh` 를 켠 successor 로 실행을 끝내지 않고 넘겼다(bfa7bdec, d5bd27f9; casablanca tmux `ss-e2rf-succ`; 다른 설정은 그대로). 큰 대화를 endpoint 마다 하나씩만 진행시키는 제한도 만들었지만 꺼 두었고, tag 폴더의 `settings.json` 의 `big_tokens` 로 넘기기 없이 켠다.
- **context 예산의 호출 대기가 GPU 3 을 거의 멈추게 했다** (2026-11-29 10:08): GPU 3 의 대화 합이 예산을 넘었다(옛 driver 가 본 값 848k, 새 driver 가 본 값 1,000k). 그래서 두 driver 의 실행 모두 다른 호출이 열려 있는 동안 기다려 GPU 3 에서는 호출이 1개만 돌았다. 그 기다림은 refresh 뒤의 다음 호출도 늦춰, 09:47 뒤 끝난 실행의 refresh 다음 호출 6번 가운데 3번만 앞 prompt 를 cache 에서 받았다. 09:47–10:08 에 기록된 실행은 9개다. 15분 생성 중앙값은 GPU 1 79, GPU 0 14, GPU 3 2 token/s 였다.
- **옛 driver 의 실행 26개를 끝내고 마지막 driver 로 넘겼다** (2026-11-29 10:11–10:12, 사용자 쪽 결정): 호출이 context 예산을 기다리는 규칙 때문에 GPU 3 이 호출 하나씩만 돌아, 옛 driver(329442)에만 SIGTERM 을 두 번 보내 돌던 실행을 끝냈다. 고른 기준은 어느 driver 의 실행인지이고 결과는 보지 않았다. 끝낸 단위(기록 없음, 같은 seed 로 처음부터 다시 돎): Immich c1 U1-051·191·318·324·347·434·452·521, c2 U1-043·051·243·324·364·423·434·452·521·555, c3 U1-052·080·281·294·324·452·458·521. 10:12:12 에 refresh successor(1951052)가 tag 의 lock 을 잡았고, 10:12:24 에 그것을 실행을 끝내지 않고 2bd3b3b5 로 만든 driver(2064980; casablanca tmux `ss-e2final`)에 넘겼다: refresh 켬, 호출은 예산을 기다리지 않음(예산은 새 실행을 놓는 데만 씀), `big_tokens` 꺼짐, 다른 설정은 그대로. 넘겨받은 driver 1951052 의 남은 실행은 그 driver 의 코드대로 예산을 기다리므로, 그 실행이 끝날 때까지 남는다. 설정은 tag 폴더의 `settings.json` 으로 바꾼다.
- **옛 driver 의 실행 31개를 끝내고 keep-warm driver 로 넘겼다** (2026-11-29 11:19–11:25, 사용자 쪽 결정): 11:12 에 세 GPU 에 대화가 67개(GPU 마다 22–23) 있었다. 10:12 의 successor(2064980)가 call cap 아래에서 옛 driver 의 실행을 열린 호출로만 세어, 호출 사이의 옛 실행을 빈자리로 보고 제 몫 36개를 다 시작했기 때문이다. 그 옛 driver(1951052)는 호출마다 context 예산을 기다리는 코드여서 10:12 의 36개 가운데 11:19 까지 5개만 끝냈으므로, 11:23:47 에 그 driver 에만 SIGTERM 을 두 번 보내 돌던 31개를 끝냈다. 고른 기준은 어느 driver 의 실행인지이고 결과는 보지 않았다. 끝낸 단위(기록 없음, 폴더는 `.failed/`, 같은 seed 로 처음부터 다시 돎): Immich c1 U1-051·111·347·356·437·483·491, c2 U1-051·111·127·189·213·364·437·439·453·483·492·521·529·553·555·558, c3 U1-189·318·458·521, ListenBrainz c1 U1-022·154, c2 U1-143·241. 2064980 의 실행은 끝내지 않았다. 11:38:27 에 918eec2b 로 만든 driver(casablanca tmux `ss-e2kw3`)가 2064980 을 이어받았다(그 앞에 8afa20eb·66f40d99 로 띄운 driver 2251425·2411798 은 실행을 하나도 시작하지 않은 채 SIGTERM 한 번으로 멈췄다: 앞의 것은 끝낸 실행을 계속 세었고, 뒤의 것은 한 GPU 의 넘친 옛 실행을 다른 GPU 의 자리에서도 뺐다): `--runs-per-gpu 8`, call cap 8, refresh 켬, keep-warm 켬(`settings.json` 의 `keep_warm_start` 15 s, `keep_warm_every` 10 s: 호출이 시작된 지 15 s 뒤부터 10 s 마다, 호출이 돌아온 뒤에도 그 실행의 다음 호출이 나갈 때까지 같은 요청을 max_tokens 1 로 다시 보냄, 실행마다 한 번에 하나, 결과는 버림), 예산은 새 실행을 놓는 데만, `big_tokens` 꺼짐. 옛 driver 의 실행은 그 실행이 `model_endpoint.json` 에 알린 GPU 에서 GPU 마다 8 에 함께 세므로, 새 driver 는 GPU 마다 실행이 8 아래로 내려갈 때까지 시작하지 않고, 끝낸 31개도 그 차례에 다시 돈다.
- **남은 옛 driver 의 실행 19개를 끝냈다** (2026-11-29 12:00, 사용자 쪽 결정): 11:49 에 GPU 0 에는 옛 driver(2064980)의 대화 11개만 있었고 10 초 표본의 84–89% 가 10 tok/s 아래였다. keep-warm 을 쓰는 것은 새 driver 의 실행뿐이므로, 12:00:10 에 2064980 에만 SIGTERM 을 두 번 보내 돌던 19개를 모두 끝냈다. 고른 기준은 어느 driver 의 실행인지이고 결과는 보지 않았다. 끝낸 단위(기록 없음, 폴더는 `.failed/`, 같은 seed 로 처음부터 다시 돎): Immich c1 U1-027·099·191·324·434·452·499·560, c2 U1-043·099·423·452, c3 U1-080·143·281·282·560, wger c1 U1-129, c2 U1-129. 08:26 의 정지가 run.json 을 남긴 채 기록 없이 둔 Immich c1 U1-318 폴더도, 12:00:53 에 tag 를 잡은 918eec2b driver 가 `.failed/` 로 옮기고 처음부터 다시 돌린다. 12:03 에 그 driver 의 실행은 GPU 마다 8개(대화가 `model_endpoint.json` 에 알린 GPU 로 센 수와 driver 의 수가 같음)다.
- **keep-warm 재전송을 껐다** (2026-11-29 12:30:53, 조정자가 미리 정한 대체 조건: 30분 뒤 평균이 22–36 tok/s 보다 뚜렷이 높지 않으면 끔): 12:15–12:30 에 keep-warm 실행만 있는 세 GPU 의 15분 평균 생성 속도가 47·36·2 tok/s 였고, 그 15분 동안 GPU 3 의 재전송 56개가 모두 prompt 의 90% 미만을 cache 에서 찾아 1.98M token 을 다시 계산했다. `settings.json` 의 `keep_warm_every` 를 0 으로 바꿔, 실행마다 다음 호출부터 재전송이 없고 호출 뒤의 refresh 는 그대로다. driver 와 실행은 바꾸지 않았다.
- **driver 의 실행 24개를 끝냈고, 그때 serve job 셋도 내려갔다** (2026-11-29 12:45:59–13:03:33, 실행을 끝내는 것은 사용자 쪽 결정, serve job 이 내려간 것은 fork R 의 잘못): 재전송을 끈 뒤에도 GPU 0·1 은 12:30–12:44 에 평균 2 tok/s(10 초 표본 100% 가 10 tok/s 아래)였다. 열린 호출마다 제 재전송을 계속했고, GPU 3 에서 1800 s 를 넘긴 호출 7개가 cache 없이 GPU 0·1 로 옮겨 가 GPU 마다 실행이 13·10·1 이 되었기 때문이다. 그래서 918eec2b driver(3237907)의 실행 24개를 모두 끝냈다. 고른 기준은 어느 driver 의 실행인지이고 결과는 보지 않았다. 끝낸 단위(기록 없음, 폴더는 `.failed/`, 같은 seed 로 처음부터 다시 돎): Immich c1 U1-051·347·437·483·491, c2 U1-051·111·189·213·364·437·439·453·483·492·529·553·555·558, c3 U1-458, ListenBrainz c1 U1-022·154, c2 U1-143·241. 이 driver 앞에 옛 driver 가 없어 STOP 파일이 지워져 있었고, 신호 전에 보낸 `stop --handover` 가 `STORY_SUCCESS_OUT` 없이 실패했는데 확인하지 않고 SIGTERM 을 두 번 보냈다. 그래서 driver 가 handover 없이 멈추며 12:47:06 에 serve job 553·554·562 를 내리고, wger·ListenBrainz·Immich 조건 1 의 API pool(90·90·24 instance)을 13:03:33 까지 내렸다. GPU 0·1 은 12:47 에 jingyulee 의 job 571(GPU 2개)이 잡았다. 13:03:43 에 918eec2b 로 새 driver(casablanca tmux `ss-e2ro`)를 띄웠다: keep-warm 없음(호출 뒤 refresh 만), `--runs-per-gpu 8`, call cap 8, `--serves 3`, 나머지 설정은 그대로이고 pool 은 그 driver 가 다시 만든다. 앞으로 driver 를 멈추기 전에는 `STORY_SUCCESS_OUT` 이 있고 `stop --handover` 가 handover 줄을 찍었는지, 그 뒤 hcs status 에 serve job 이 남아 있는지 보고, 하나라도 아니면 신호를 보내지 않는다.
- **refresh 만 쓰던 driver 의 실행 8개를 끝내고 고친 keep-warm driver 로 넘겼다** (2026-11-29 13:55–13:56, 사용자 쪽 결정): 13:15–13:44 에 GPU 3 에서 호출 뒤 refresh 가 50k 를 넘는 prompt 를 cache 에서 찾지 못했다(1 개 가운데 0). `stop --handover` 가 handover 줄을 찍고 hcs status 에 serve job 572·573·574 가 남은 것을 확인한 뒤 918eec2b driver(2265558)에 SIGTERM 을 두 번 보내 돌던 8개를 끝냈다. 고른 기준은 어느 driver 의 실행인지이고 결과는 보지 않았다. 끝낸 단위(기록 없음, 폴더는 `.failed/`, 같은 seed 로 처음부터 다시 돎): Immich c1 U1-483, c2 U1-453·483·492·529·553, c3 U1-281, ListenBrainz c2 U1-143. 그 뒤에도 serve job 셋은 그대로 있다. 13:56:10 에 bd722836 으로 만든 driver(casablanca tmux `ss-e2kw4`)가 serve job 572–574 를 이어받았다: `--runs-per-gpu 8`, call cap 8, refresh 켬, keep-warm 켬(`settings.json` 의 `keep_warm_start` 15 s, `keep_warm_every` 10 s, 그리고 기본값: 재전송은 호출의 prefill 이 걸릴 수 있는 시간, 곧 그 endpoint 가 보지 못한 token 에 4,000 token 을 더해 500 token/s 로 나눈 시간이 지난 뒤에만, prompt 의 90% 미만을 찾은 재전송 하나로 그 호출의 재전송이 끝남, endpoint 마다 한 번에 2개까지이고 각 재전송은 빈 호출 자리 하나를 차지하며 없으면 건너뜀, `keep_warm_every` 를 0 으로 바꾸면 열린 호출의 재전송도 바로 멈춤), 시간이 초과된 호출은 같은 endpoint 로 다시 보냄, 예산은 새 실행을 놓는 데만, `big_tokens` 꺼짐.
- **그 driver 의 실행 8개를 끝내고 call cap 6 의 driver 로 넘겼다** (2026-11-29 14:08–14:11, 사용자 쪽 결정): 13:56–14:06 에 호출 자리 8개가 모두 열린 호출에 잡혀 keep-warm 재전송 305 개 가운데 299 개, 호출 뒤 refresh 118 개 가운데 87 개가 빈 자리가 없어 건너뛰어졌다. 같은 확인(`stop --handover` 의 handover 줄, hcs status 의 serve job 572·573·574) 뒤 bd722836 driver(3594961)에 SIGTERM 을 두 번 보내 돌던 8개를 끝냈다. 끝낸 단위는 13:56 에 끝낸 것과 같은 8개다(기록 없음, 폴더는 `.failed/`, 같은 seed 로 처음부터 다시 돎). serve job 셋은 그대로이고, 573·574 는 이때 GPU 1·0 을 받았다. 14:11:33 에 a36341f3 로 만든 driver(casablanca tmux `ss-e2kw5`)가 이어받았다: `--runs-per-gpu 6`, call cap 6, keep-warm 재전송은 endpoint 마다 2개(호출 자리와 합쳐 vLLM 의 sequence 8개 안), 호출은 제 자리를 그 호출의 refresh 가 끝날 때까지 쥐고 넘긴다. 나머지는 bd722836 과 같다.
- **keep-warm 재전송을 다시 껐다** (2026-11-29 14:42:40, 조정자가 미리 정한 조건: 한 GPU 의 15분 평균이 60 tok/s 아래): 14:27–14:42 에 GPU 0 의 평균 생성 속도가 53 tok/s 였고, 그 15분 동안 GPU 0 에서 재전송 90 개 가운데 10 개가 prompt 의 90% 미만을 찾아 440k token 을 다시 계산했다(그 GPU 가 계산한 prompt token 817k 의 54%). GPU 3·1 의 재전송은 345·236 개에 cold 0·5 개였다. `settings.json` 의 `keep_warm_every` 를 0 으로 바꿨고, 열린 호출의 재전송도 바로 멈춘다(bd722836). 호출 뒤 refresh 는 그대로다.
- **keep-warm 을 느린 prefill 가정으로 다시 켰다가 껐다** (2026-11-29 14:52:49–15:03:20, 사용자 쪽 결정과 미리 정한 조건): `settings.json` 으로 prefill 속도 가정을 500 에서 150 token/s 로, 여유를 4,000 에서 8,500 token 으로 바꿔(추정한 prefill 뒤 30 s 를 더 기다림) `keep_warm_every` 10 으로 켰다. 14:53–15:03 에 GPU 3·0 의 평균 생성 속도가 39·13 tok/s 였고 그 두 GPU 의 재전송 12 개 가운데 10 개가 cold 였으므로 15:03:20 에 `keep_warm_every` 를 0 으로 되돌렸다. 같은 10 분에 호출 뒤 refresh 도 GPU 3 에서 15 개 가운데 7 개가 cold 로 432k token 을 다시 계산했다. 두 GPU 에는 200k token 넘는 대화가 둘씩 있었고 KV cache 사용은 36%·47% 였다.
- **keep-warm 을 300 token/s·여유 0 으로 켰다가 다시 껐다** (2026-11-29 15:05:12–15:20:32, 사용자 쪽 결정과 미리 정한 조건): 15:05–15:20 에 GPU 3·0·1 의 평균 생성 속도가 7·21·63 tok/s 였다. 멈춘 GPU 마다 200k token 안팎의 Immich 대화(GPU 3 c2 U1-521, GPU 0 c1 U1-483·c2 U1-189, GPU 1 c1 U1-434·c2 U1-555)의 refresh 나 재전송이 prompt 를 거의 찾지 못해 한 번에 100–220 s 동안 다시 계산했다. 그런 계산 뒤 5 분 동안 같은 GPU 의 다른 실행의 refresh·재전송이 prompt 의 90% 이상을 찾은 몫은 그 앞 5 분의 75% 에서 46% 로 줄었다(14:11–15:05 의 10 번). `keep_warm_every` 를 다시 0 으로 했다.
- **큰 대화를 endpoint 마다 하나씩 돌게 했다** (2026-11-29 15:21:33, 사용자 쪽 결정): `settings.json` 의 `big_tokens` 를 150000 으로 해, 150k token 을 넘은 대화가 한 endpoint 에 둘 이상이면 먼저 넘은 하나만 호출을 보내고 나머지는 앞의 것이 끝날 때까지 다음 호출을 기다린다. 15:22–15:37 에 세 GPU 의 평균 생성 속도는 16·33·53 tok/s 였고, 호출 뒤 refresh 39 개 가운데 30 개가 cold 로 2.2M token 을 다시 계산했다.
- **큰 대화를 endpoint 마다 하나씩 돌게 한 것을 되돌렸다** (2026-11-29 15:46:12, 조정자): `big_tokens` 를 0 으로 해 기다리던 실행이 다시 호출을 보낸다. 기다리는 동안에도 그 실행의 호출 뒤 refresh 는 cache 를 찾지 못했다.
- **큰 대화 전용 GPU 를 두는 driver 로 실행을 끝내지 않고 넘겼다** (2026-11-29 15:50–15:51, 사용자 쪽 결정): `stop --handover` 의 handover 줄과 hcs status 의 serve job 572·573·574 를 확인한 뒤, 7177b57e 로 만든 driver(casablanca tmux `ss-e2lane`)가 a36341f3 driver(3681975)의 실행 18 개를 끝까지 두고 이어받았다. 실행이 쓰는 코드는 앞 driver 와 driver·pooled_model 파일만 다르고, 측정 단계의 사전 등록 검사를 지났다. `settings.json` 의 `big_lane_gpu` "0" 으로 GPU 0 의 endpoint 는 120k token 을 넘은 대화만 받는다: 새 driver 의 실행은 대화가 그 크기를 넘으면 다음 호출부터 그 GPU 로 옮기고(한 번에 3 개까지, 자리가 없으면 그대로 남음), 새 실행은 그 GPU 에서 시작하지 않으며, 그 GPU 에서는 keep-warm 을 보내지 않는다. 나머지 두 GPU 는 GPU 마다 실행 6 개, call cap 6 이다. keep-warm 은 처음에 꺼 둔다(`keep_warm_every` 0). 앞 driver 의 실행은 옮겨 가지 않는다. Immich 의 요청 가운데 앞 k 개만 남기는 `story_limit` 도 이 driver 에 들어 있지만 k 는 정하지 않았다.
- **세 앱 모두 driver 의 차례에서 앞 150 개 요청만 잰다** (2026-11-29 16:05 쯤 사용자 결정, 16:12:08 에 적용): 규칙은 앱마다 측정 계획의 요청(Immich 478, ListenBrainz 258, wger 225 개) 가운데 driver 가 정한 차례(order seed 2026, `order()`: 요청마다 sha256("2026|앱|cid|100") 으로 매긴 차례)의 앞 150 개다. 그 차례는 어느 결과보다 먼저 정해졌고 요청 하나씩 세 조건을 함께 묶으므로, 그 앞부분은 무작위 표본이다. 이 결정은 wger 와 ListenBrainz 를 모든 story 로 잠정 채점한 뒤에 했다. 이유: Immich 의 API 대화가 길어 478 개를 다 돌리지 못하고, 세 앱에 같은 규칙을 쓰면 wger 와 ListenBrainz 를 다시 돌리지 않고 같은 기준으로 보고할 수 있다. wger 와 ListenBrainz 의 모든 story 로 낸 수는 사전 등록한 분석으로 이 문서에 그대로 남는다. `settings.json` 의 `story_limit` 을 세 앱 모두 150 으로 했고, 남긴 cid 는 차례대로 tag 폴더의 `story_limit.<앱>.json` 에 있다. 150 밖의 실행은 시작하지 않고 남겨 둘 뿐 지우거나 표시하지 않는다. 적용할 때 돌던 실행 17 개는 모두 150 안이라 끝낸 것은 없다. 150 안에서 남은 실행은 Immich 137, ListenBrainz 9, wger 4 개이고, 차례에서 150 밖에 있는 Immich story 가운데 세 조건이 다 기록된 것은 없다. predicate lock 규칙으로 다시 돌 ListenBrainz c2 U1-121 은 차례 80 번째로 150 안이다.
- **집계와 그림 데이터가 앞 150 개 story 를 쓴다** (2026-11-29, 앞 150 개로 어느 수를 내기 전): 위 "세 앱 모두 driver 의 차례에서 앞 150 개 요청만 잰다" 줄의 규칙을 집계에 넣었다. `analysis.json` 의 `story_limit`(k 150, order seed 2026, seed 100, driver tag `e2wger`)이 규칙을 갖고, `scripts/story_aggregate.py` 의 `selection` 한 곳이 그것으로 앱마다 고른 요청을 차례대로 낸다. 집계는 고른 요청이 driver 의 `runs/e2wger/story_limit.<앱>.json`·`story_limit.jsonl` 에서 k 가 같은 항목과 같은지 보고, 다르거나 그 k 의 항목이 없으면 멈춘다(파일이 없는 곳에서는 확인하지 않았다고 적는다). 성공률과 구간, 상한(`bound`, 고른 story 가운데 판정이 지원한다고 본 수), 결과를 보기 전에 정한 분석 둘, 뺀 story 의 수(고른 것 밖의 수를 따로 셈), 조건 3 이 받은 story 로 나눈 수가 모두 고른 story 위에서 나오고, 고른 것 밖 요청의 채점은 읽지 않는다. 모든 story 로 낸 사전 등록한 분석은 `aggregate --all-stories` 가 `runs/<앱>-every-<날짜>/` 와 조건마다 `summary.every.json` 에 쓰고, `results --all-stories` 가 위 §모든 story 로 낸 결과 의 표시 줄 사이에 쓴다. `scripts/figure_data.py` 는 `story_limit` 위의 집계가 아니면 거절한다. 매니페스트가 해시하지 않는 `scripts/story_groups.py`·`scripts/figure_data_partial.py` 도 같은 집계 파일을 따르고, story 묶음 분석의 뺀 story 표는 고른 것 밖의 story 를 한 줄로 센다. 그래서 이미 있던 잠정 표는 모든 story 로 낸 것이라 그 표시 줄의 이름을 `all_stories` 로 바꿨다. 확인: 세 앱 모두 고른 요청이 150 개이고, casablanca 의 request set(driver 의 plan 이 해시한 것과 같은 파일)에서 고른 cid 가 driver 가 16:12:15 에 쓴 두 파일의 cid 와 차례까지 같다. 세 앱의 매니페스트가 해시한 `analysis.json`·`scripts/story_aggregate.py`·`scripts/figure_data.py` 가 달라져 `inputs/prereg.<앱>.amend.json` 에 적었다.
- **논문은 결과를 보기 전에 정한 규칙대로 뺀 쪽의 수를 쓴다** (2026-11-29, 앞 150 개의 수를 본 뒤 코드를 더함; 규칙은 위 §결과를 보기 전에 정한 분석 의 두 줄이 이미 적었고, 이 줄은 그 규칙을 따르는 것이지 바꾸는 것이 아니다): 논문은 앞 150 개 story 에서 개발자 자리가 본 요청의 story 와 넣기 어긋남에 기대는 요청의 story 를 뺀 수를 쓰고, 뺀 이유와 뺀 수를 밝힌다. 그 수는 집계 파일의 `analyses` 에 있다: Immich 125 개(25 개 뺌), ListenBrainz 134 개(16 개 뺌), wger 134 개(16 개 뺌). Immich 는 두 분석이 다 있으나, 개발자 자리가 본 요청 가운데 앞 150 개에 든 U1-318 이 넣기 어긋남 목록에도 있어(U1-562 는 150 개 밖) 두 규칙을 함께 뺀 수가 `without_load_mismatch` 한 분석과 같고, `without_developer_seen`(149 개)은 그 부분집합이라 따로 쓰지 않는다. `scripts/figure_data.py write --analysis without_load_mismatch` 가 그 분석의 성공률·구간·`n`·상한(남은 story 가운데 판정이 지원한다고 본 수)·뺀 수를 데이터 파일에 쓰고(그림 8 이 읽음), 다른 규칙의 요청이 남아 있는 앱은 거절한다. `scripts/story_groups.py compute --without without_load_mismatch` 는 같은 story 위에서 묶음 표, 판정이 지원한다고 본 story, 조건 3 이 받은 story, 원인별 실패를 내어 아래 `story_groups:without_load_mismatch` 표시 줄 사이에 쓴다. 앞 150 개 모두로 낸 수는 같은 표 옆에 그대로 둔다. 세 앱의 매니페스트가 해시하는 `scripts/figure_data.py` 가 달라져 `inputs/prereg.<앱>.amend.json` 에 적었다.
- **논문의 수는 20261129r4 채점에서 낸다** (2026-11-30, 위 "yes/no 질문까지 읽는 규칙으로 세 앱을 다시 채점했다" 줄의 채점 뒤; 20261129r2·r3 의 집계와 표는 그대로 둠): 뺀 쪽의 규칙은 위 줄과 같다(`without_load_mismatch`, Immich 에서는 개발자 자리가 본 요청도 이미 든다). 그림 8 의 데이터는 `scripts/figure_data.py write --date 20261129r4 --analysis without_load_mismatch` 로 다시 썼고, 묶음 표는 `scripts/story_groups.py compute --date 20261129r4` 와 `--without without_load_mismatch` 로 내어 위 `story_groups:20261129r4:final`·`story_groups:without_load_mismatch:20261129r4:final` 표시 줄 사이에 썼다(두 표시 줄 이름에 채점 날짜를 넣어 r2 의 표와 나란히 둠). 뺀 story 의 수는 그대로 Immich 25, ListenBrainz 16, wger 16 이다. 상한은 r2 와 같아 그림의 눈금도 같다.
- **4시간 제한 규칙을 집계 코드에 넣었다** (2026-11-29, 앞 150 개로 어느 수를 내기 전): 위 §결과를 보기 전에 정한 분석 의 "4시간 안에 끝나지 않은 실행은 그 조건의 실패로 센다" 줄을 `scripts/story_aggregate.py` 의 `run_limit` 이 한다. 그런 실행은 `decided_by` 가 `timeout` 인 실패이고 원인 가르기 행을 요구하지 않으며, 원인 표에 따로 센다. 시간 제한으로 끝난 실행이 없으면 조건 1–3 의 수는 그대로다. 같은 고침에서 조건 4 의 집계 `scripts/condition4_aggregate.py` 를 새로 두었다: `story_aggregate.py` 의 고른 story·bootstrap·분석·4시간 규칙을 쓰고, 첫째 실험의 집계 파일은 다시 쓰지 않는다. 조건 4 의 등록(`scripts/condition4_prereg.py` 의 채점 묶음)이 이 파일을 hash 한다. 세 앱의 매니페스트가 해시한 `scripts/story_aggregate.py` 가 달라져 `inputs/prereg.<앱>.amend.json` 에 적었다.
- **세지 않는 시도의 목록** (2026-11-29 18:27, 4시간 규칙의 `--stopped` 파일; README §채점 의 4시간 줄): tag 폴더의 `uncounted_attempts.txt` 는 `.failed/` 의 시도 가운데 agent 를 잰 시도가 아닌 것, 곧 driver 를 멈추거나 넘길 때 끝난 것(`stopped`)과 우리 쪽 실행 환경이 실패해 끝난 것(`failed`)을, `stopped_attempts.txt` 는 그 가운데 `stopped` 만을, `attempts.tsv` 는 모든 시도와 그 갈래와 근거를 tag 폴더에서 본 경로로 적는다. 집계에는 `uncounted_attempts.txt` 를 `--stopped` 로 주어, 시간 제한으로 끝난 시도(`timeout`)만 센다. `failed` 는 모두 agent 가 돌기 전, 실행 스스로의 pool 되돌리기나 그 뒤 검사에서 끝났다: ListenBrainz 조건 1 의 102 개는 11-28 13:45–14:59 에 pool 의 DB 서버가 되돌리기 명령(`DROP DATABASE`)에 답하지 못한 것이다. 실행마다 agent 앞에서 제 instance 를 처음부터 되돌리고(`pools.py` 의 `reset`: 컨테이너를 지우고 template 에서 DB 를 다시 만듦) 검사하므로(`audit`), 실패한 되돌리기가 다음 실행의 처음 상태를 더럽히지 않는다: 그 시간에 시작해 기록된 조건 1 실행 39 개는 모두 제 되돌리기를 마쳤다(`harness.json` 의 `times.reset` 18–695 s). 갈래는 driver 가 시도를 옆으로 옮긴 길로만 정하고 실행의 결과는 보지 않았다: driver 의 `no record (<이유>); left <경로>` 줄이 있으면 실행 스스로 기록 없이 끝난 것이라, 이유가 sandbox 의 worker exit 124(실행 시간 제한)면 `timeout`, 그 밖(worker 의 다른 exit, pool 을 되돌리는 명령의 실패 등)이면 `failed` 다. 그 줄이 없으면 driver 가 바로 멈추며(SIGTERM 두 번, `stop --now`) 옆으로 옮긴 것이고, `an earlier attempt left <경로>` 줄이면 driver 가 사라진 뒤 다음 driver 가 그 폴더를 찾은 것이라, 둘 다 `stopped` 다. 만든 스크립트는 `scripts/stopped_attempts.py` 이고, tag 의 모든 driver 가 쓰는 `workload.log` 만 읽는다. 18:27 에 시도 678 개가 stopped 524, timeout 30, failed 124 였다(세지 않는 것 648). 마지막 바퀴 뒤에 다시 만든다. stopped 가운데 하나만 빼고 그 시각 15분 안에 driver 의 바로 멈춤이나 시작이 있고, 그 하나(Immich c1 U1-318 의 20261129T120053)는 08:26 의 멈춤이 run.json 을 남긴 채 둔 폴더를 12:00:53 에 tag 를 넘겨받은 driver 가 옮긴 것이다. 맞대 본 것: timeout 30 개는 모두 `harness.json` 의 `worker_rc` 가 124 이고 `times.agent` 가 14,400 s 이상이며, stopped 는 `worker_rc` 137(sandbox 를 지워 끝남) 514, 0 하나(위 U1-318), `harness.json` 없음 9 다. 다시 돈 실행의 첫 기록을 옮긴 `.first-records/` 는 `.failed/` 가 아니라 이 목록에 없다.
- **결과를 보기 전에 정한 분석 둘을 집계 코드에 넣었다** (2026-11-29 10:45, 어느 실행도 채점하기 전): `analysis.json` 의 `subsets` 가 두 분석이 뺄 요청을 갖고, `scripts/story_aggregate.py` 가 그것을 뺀 story 묶음으로 세 조건의 성공률, 코드만으로 낸 성공률, 조건 사이의 차이와 그 구간을 같은 기능 bootstrap 으로 다시 낸다(`aggregate.json` 의 `analyses`, results 표의 한 절). 개발자 자리가 본 요청은 Immich 의 U1-318·U1-562 다. 넣기 어긋남에 기대는 요청은 조건 묶음(조건 1·2 는 같은 row 에서 시작하므로 한 묶음, 조건 3)마다 두 목록의 합집합이다: 초기 상태가 스스로 적은 목록(`<앱>/<조건>/start/start.json` 의 `facts_left.requests`: 넣은 결과 대조가 없거나 틀리다고 본 row 를 relies_on 이 가리키는 요청)과, 위 §실행 전의 준비 가 확인 SELECT 를 쓸 때 드러난 넣기 잘못에 기댄다고 이름을 든 요청이다. 자리가 없어 건너뛴 사실은 어긋남이 아니다. 그래서 wger 는 21 요청(조건 1·2 의 F066 에 9, F156·F157·F316 에 3; 조건 3 의 F065·F066·F130·F180 에 17, F316·F180 에 3; 겹침을 뺌), ListenBrainz 는 28 요청(조건 1·2 의 F182 에 2, 곡 목록 row 와 두 번 기록된 듣기에 6; 조건 3 의 F126·F128 에 13, 곡 목록·연도별 듣기·두 번 기록된 듣기·jonah_r 의 통계에 12)이다. 이것이 위 §결과를 보기 전에 정한 분석 의 "넣기 어긋남에 기대는 요청"을 셈하는 규칙이다(조정자 확인 2026-11-29). 두 번째 목록은 그 사실의 relies_on 으로 넓히지 않는다: §실행 전의 준비 가 기댄 요청으로 든 것은 확인 SELECT 를 쓰며 기대 결과가 어긋난 요청이고, Immich 줄도 그 18 개가 이 분석에 든다고 적는다. 민감도 메모: relies_on 으로 넓히면 wger 조건 1·2 에 10, 조건 3 에 5, ListenBrainz 조건 1·2 에 4, 조건 3 에 7 요청이 더 걸린다. 넓힌 목록으로는 성공률을 내지 않는다. Immich 의 목록은 아래 줄이 적는다. 이 바뀜으로 세 앱의 매니페스트가 해시한 `analysis.json`·`scripts/story_aggregate.py` 가 달라져 `inputs/prereg.<앱>.amend.json` 에 적었다.
- **Immich 의 넣기 어긋남 목록을 적었다** (2026-11-29, Immich 의 실행 기록을 열거나 채점하기 전): 위 줄의 규칙대로, 이미 있던 기록에서만 셌다. 초기 상태의 `facts_left` 는 조건 1·2 가 F178·F219 에 기대는 11 요청, 조건 3 이 F208 에 기대는 43 요청이다. 확인 SELECT 를 쓸 때 드러난 넣기 잘못에 기대는 요청은 `checks.<c12|c3>/decisions.jsonl` 의 자리 없음 결정 가운데, 넣는 코드가 자리가 없다며 건너뛰고 넣은 결과 대조가 그렇다고 본 것(진짜 자리 없음)이 아니라 넣기 잘못을 이유로 든 것이다: 조건 1·2 는 18 요청(F039·F091·F094·F113·F150·F174·F189·F222, 위 §실행 전의 준비 의 18 개와 같다), 조건 3 은 24 요청(F208·F039·F149·F145·F221·F222·F213·F214·F091·F211·F106·F186 과 IMG_7015 의 동상 얼굴, 그 절이 든 사실과 같다). 겹침을 뺀 합집합은 81 요청이고, 그 가운데 지금 실험에서 뺀 요청(U1-330 등)은 집계가 따로 센다. 목록은 `analysis.json` 의 `subsets` 에 있고, 이 바뀜은 세 앱의 `inputs/prereg.<앱>.amend.json` 에 적었다.
- **wger 와 ListenBrainz 를 잠정 채점한다** (2026-11-29, 측정이 끝나기 전, 사용자 요청): 기록이 아직 없는 실행(wger 16, ListenBrainz 20)과 아래 predicate lock 규칙으로 다시 돌 실행이 있어 확정 수가 아니다. `story_aggregate.py aggregate --provisional` 은 세 조건 모두에서 채점이 끝난 story 만 모아 같은 방법으로 내고, 빠진 story 를 세어 적으며, 그 집계 파일에 `"provisional": true` 를 단다. 그림의 데이터(`scripts/figure_data.py`)는 그런 파일을 거절하고, `results --provisional` 은 아래 잠정 결과 표시 줄 사이에만 쓴다. 채점하는 실행은 driver 가 기록을 마친 것(`record.json` 이 있는 실행 폴더)뿐이다. 채점 전에 정한 것: 앱이 스스로 바꾸는 표와 column(`inputs/grading/ignore_tables.json`, `ignore_columns.json`)은 두 앱 모두 없다. 근거는 그 두 파일의 note 가 적는다(묻는 요청의 실행에서 표가 바뀐 것은 ListenBrainz 조건 1 의 한 번뿐이고, 4단계 쌍둥이 시험이 원래 서버만 쓰는 column 을 찾지 않았음). 두 파일은 매니페스트가 해시하지 않고, `story_aggregate.py`·`figure_data.py` 의 고침은 `inputs/prereg.<앱>.amend.json` 에 적었다. 11-29 10:49–10:58 에 채점했다(코드 e91b5225, `scripts/grade_casa.py` 로 조건마다 기록된 실행을 모으고 시작 DB 의 채점용 사본을 만든 뒤 `scripts/grade_all.sh`; 출력은 casablanca `story_success/runs/<앱>-<조건>-20261129/`, 채점용 사본은 끝난 뒤 지움): 채점한 실행은 wger 219·219·221, ListenBrainz 250·251·253 이고, 세 조건 모두 채점된 story 는 wger 218/225, ListenBrainz 246/258 이다. predicate lock 오류의 글자가 기록에 있는 실행은 그대로 ListenBrainz 조건 2 의 U1-121 하나다. 채점 중 본 것: 확인 SELECT 두 호출이 모두 자리를 찾지 못한 요청 가운데 wger 조건 1·2 의 U1-168 과 조건 3 의 U1-166 은 확인 SELECT 파일의 `missing` 이 빈 글자라, 그 실행은 이유 없이 "no check SELECTs" 로 실패한다(다른 자리 없는 요청과 같은 판정이고, 둘 다 넣기 어긋남 목록에 든다). 자리가 없다고 적힌 바꾸는 요청도 채점 이유는 "no check SELECTs" 로 나오는데(`story_grade._judge_finished` 의 검사 차례), 판정은 같고 원인 호출은 확인 SELECT 파일의 이유를 함께 받는다.
- **ListenBrainz 조건 1 의 끝 상태가 Redis 의 playing now 를 담는다** (2026-11-29 18:30 무렵, 사용자 결정 17:44 "채점 결함 고치고"; §상한과의 간극 의 분석이 찾음): 조건 1·2 가 같이 쓰는 확인 SELECT 가운데 `public.playing_now` 를 읽는 요청은, 원래 앱이 그것을 DB 가 아니라 Redis 에 두어 조건 1 의 끝 상태에 그 표가 없으므로 누가 해도 실패했다(채점 이유 `relation "public.playing_now" does not exist`). 고친 것: 조건 1 의 끝 상태가 앱이 DB 밖에 두는 것을 port 의 표로 담고 그 instance 의 시작이 넣은 row 도 함께 담는다(`harness/pools.py` 의 `extra_tables`·`pn_rows`·`pn_seconds`, `harness/capture.py` 의 `write_extra`, `harness/api_runner.py` 가 끝 상태를 잡은 뒤 부름, 끝 상태의 `extra.json`). 채점의 두 reader 는 그 표를 scratch DB 에 만들어 시작 row 와 끝 row 를 차례로 넣고 다른 표처럼 비교하며, 확인 SELECT 가 그것을 읽는다(`scripts/endstate.py` 의 `read_extra`). 시작이 넣은 key 가 그대로면 그 row 의 끝나는 시각을 두고, 실행 중에 바뀐 key 는 앱의 시계가 선 순간에 그 릴리스가 그 곡에 주는 시간(`api_tools.handle_playing_now`, 조건 2 의 `playing_now.T1`)을 더한다. 시험: `tests/test_grading.py` 의 `ExtraTables` 둘, casablanca 의 버리는 PostgreSQL 16 에서 PgScratch 의 그 길(그대로·바뀜·지움, 평가 뒤 표가 남지 않음), 살아 있는 조건 1 instance 하나(sslb22-p0)의 Redis 읽기(읽기만 함). 다시 돌리는 실행은 결과가 아니라 확인 SELECT 가 읽는 표로 고른다: 조건 1 에서 확인 SELECT 가 이 고침 전의 끝 상태에 없던 표를 읽는 요청, 곧 확인 SELECT 파일의 `touched` 나 SQL 이 `playing_now` 를 가리키는 요청만 다시 돈다. 그 요청은 U1-007·U1-335 둘이고 둘 다 앞 150 개에 든다. 지금 driver 는 배포된 사본 7177b57e 로 돌아 이 고침을 갖지 않으므로, 둘은 이 고침을 가진 다음 driver(조건 4 를 시작하는 것)에서 다시 돈다. 다른 조건 1 실행은 다시 돌리지 않는다: 그 요청의 확인 SELECT 는 그 표를 읽지 않고, 조건 1 의 기록된 실행 250 개 가운데 playing now 를 바꾼 것은 U1-333 하나인데 그 요청은 조건 1·2 에 자리가 없어 확인 SELECT 가 없고 앞 150 개에 들지 않는다. 바뀐 매니페스트 파일은 `harness/api_runner.py`(prompts_and_demos 묶음)와 `scripts/endstate.py`(grading_and_aggregation_code 묶음)이고, 세 앱의 `inputs/prereg.<앱>.amend.json` 에 적었다. `harness/pools.py`·`harness/capture.py` 는 매니페스트가 해시하지 않는다.
- **채점 규칙 셋을 더했다: 조건의 앱이 제 state 로 가진 바깥 데이터, 반올림만 다른 숫자 답, 검사를 다 통과하고 더 바꾼 실행** (2026-11-29 18:40 무렵, 사용자 결정 17:44 "채점 결함 고치고"; §상한과의 간극 의 분석이 찾은 사례마다 그 사례가 아니라 그 결함이 생긴 규칙을 고쳤다, 원칙 3): (1) 그 서비스에만 있는 사용자 데이터를 읽는 바깥 call 은, 그 조건의 앱이 그 데이터를 제 state 로 가지면 그 조건에서 요구하지 않는다(`scripts/outside.py` 의 `kept`·`is_receipt`·`expected_row`·`write`, 손으로 쓴 `inputs/grading/kept_outside_data.json` sha256 d745bc658b9221cc…). 그런 조건은 ListenBrainz 조건 3 하나이고, 바뀌는 요청은 U1-181·U1-182·U1-183·U1-184·U1-306·U1-307·U1-308·U1-309(앞 150 개에는 U1-181·U1-182·U1-183·U1-184·U1-308)다. 앱 밖에서만 하는 U1-181·U1-182 는 그 조건에서 보여 준 답으로 채점하므로, 보여야 할 값(`standin/shown.jsonl`, `shown_check.jsonl`)을 다른 lookup 요청과 같은 두 호출로 쓰고 검사한다. (2) 숫자 답이 기대값과 다르지만 기대값이 적힌 자릿수로 반올림하면 같고 다른 잘못이 없으면, 기대값을 보는 호출(`prompts/precision_judge.json` sha256 158f253a6654e043…, claude-opus-5-5 · high)이 반올림이나 자릿수뿐인지 판정한다(`scripts/story_grade.py` 의 `rounds_to`, `readers`). (3) 확인 SELECT 가 모두 기대 결과를 내지만 정답 변경이 그대로 두는 것을 바꿨고 다른 잘못이 없으면, 더 바꾼 것마다 그 값과 그 표의 state spec 절을 보는 호출(`prompts/extra_change_judge.json` sha256 07b22fec16b67810…, claude-opus-5-5 · high)이 요청이 바란 것인지 판정하고, 모두 바란 것이면 성공이다(`extra_changes`, `cell_extras`; 실패의 이유 글은 전과 같다). 두 호출은 프롬프트마다 한 번만 부르고 그 답을 출력 폴더의 `grades_precision_calls.jsonl`·`grades_extra_calls.jsonl` 에 두어 다시 채점할 때 쓴다. 판정이 정한 실행은 `decided_by` 가 `precision_judge`·`extra_change_judge` 이고, 코드만으로 낸 성공률에서는 실패로 남는다(원칙 4). 세 규칙은 세 조건의 모든 실행에 같게 쓴다(원칙 1). 같은 고침으로 `story_grade.py` 가 조건 4 를 받는다(`--cond c4`, 조건 2 의 확인 SELECT 로 조건 2 처럼 채점; dataact-94 요청). 시험: `tests/test_grading_readers.py` 여섯, `tests/test_outside.py` 의 둘. 바뀐 매니페스트 파일은 `scripts/story_grade.py`·`scripts/outside.py`(grading_and_aggregation_code 묶음)이고 세 앱의 `inputs/prereg.<앱>.amend.json` 에 적었다. ListenBrainz 의 `listenbrainz/c3/outside_expected.jsonl` 은 위 여덟 row 만 바꿨고(그 밖의 row 와 조건 1·2 의 파일, `standin/values.json` 은 바이트까지 그대로), `standin/shown.jsonl`·`shown_check.jsonl` 에는 U1-181·U1-182 의 row 를 하나씩 더했다(검사 호출이 둘 다 동의함). 세 파일은 ListenBrainz 의 고친 기록에 적었다. 지금 입력으로 `outside.py write` 를 그대로 돌리면 등록 뒤 request set 에서 뺀 U1-163 의 row 가 빠지고 `values.json` 도 달라져 이 규칙과 상관없는 것까지 바뀌므로, 그렇게 쓴 파일은 되돌리고 이 규칙이 바꾸는 row 만 바꿨다(옛 파일과 다시 쓴 파일은 casablanca `runs/gap-20261129/outside-before-kept/`).
- **고친 채점 규칙으로 wger 와 ListenBrainz 를 다시 채점했다** (2026-11-29 18:24–18:40, 코드 ffb17f85, 위 두 줄의 규칙; casablanca 작업 `ss-regrade-a`): 기록된 실행을 세 조건 모두 `scripts/grade_casa.py` 와 `scripts/grade_all.sh 20261129r --provisional` 로 다시 채점했다(출력 `runs/<앱>-<조건>-20261129r/`, 잠정 집계 `runs/<앱>-all-20261129r/aggregate.json`; 옛 잠정 채점 `runs/<앱>-<조건>-20261129/` 은 그대로 둠). 원인 호출은 옛 폴더의 `causes.jsonl` 을 옮겨 같은 프롬프트의 답을 썼다. 앞 150 개 가운데 두 번 다 채점된 실행의 성공 수(옛 → 새): wger 조건 1 54 → 54, 조건 2 59 → 60, 조건 3 116 → 118; ListenBrainz 조건 1 54 → 54, 조건 2 68 → 68, 조건 3 100 → 105. 바뀐 판정: wger 조건 2·3 의 U1-027(반올림 판정이 같다고 봄), wger 조건 3 의 U1-196(더 바꾼 것 판정이 요청이 바랐다고 봄), ListenBrainz 조건 3 의 U1-181·U1-182·U1-183·U1-184·U1-306·U1-307·U1-308·U1-309(그 조건의 앱이 가진 playlist 를 읽어 해냄; 앞 150 개에는 U1-306·U1-307·U1-309 가 들지 않는다). 더 바꾼 것 판정이 요청이 바라지 않았다고 봐 실패로 남은 실행: wger 조건 3 의 U1-069(운동 종류를 isometric 으로 바꾼 것), 조건 1 의 U1-062, ListenBrainz 조건 1·2 의 U1-011(바꾼 pin 의 옛 row 를 지운 것), 조건 3 의 U1-225. 판정 호출(답 읽기 포함)은 34 번, API 값으로 $0.39 다. 이 채점에는 아직 다시 돌지 않은 조건 1 의 U1-007·U1-335 가 없고(옮겨 둠), 조건 2 에서 다시 돈 다섯은 든다. Immich 는 아직 채점한 실행이 없어, 처음 채점할 때 이 규칙을 쓴다.
- **세 앱의 기록된 실행을 고친 규칙으로 채점하고 앞 150 개와 모든 story 로 집계했다** (2026-11-29 23:01–23:43, 코드 b408f9b1, 채점 코드는 25b07a45 까지 같음; casablanca 작업 `ss-grade-r2`·`ss-grade-r2b`, dataact-94 요청): e2wger 가 다시 돈 일곱 실행까지 기록한 뒤 `scripts/grade_casa.py prepare` 와 `scripts/grade_all.sh 20261129r2` 로 Immich 를 처음, wger·ListenBrainz 를 다시 채점했다(출력 `runs/<앱>-<조건>-20261129r2/`). 앞 150 개 집계는 `story_aggregate.py aggregate --stopped runs/e2wger/uncounted_attempts.txt` 로 냈다(`runs/<앱>-all-20261129r2/`). 모든 story 집계는 앞 150 개 밖의 실행을 취소해 돌지 않은 실행이 있어, 세 조건에서 다 채점된 story 로 `--all-stories --provisional` 을 냈다(wger 221, ListenBrainz 254 story; `runs/<앱>-every-20261129r2/`). Immich 는 앞 150 개 밖을 돌리지 않아 모든 story 집계가 앞 150 개와 같다. 다시 돈 실행의 처음 기록(`runs/e2wger/listenbrainz/<조건>/.first-records/`)과 다시 돈 기록의 판정(처음 → 다시): 조건 2 의 U1-024 맞음 → 맞음, U1-121 틀림(공유 메모리 오류로 지우기를 못 함) → 맞음, U1-140·U1-175·U1-203 틀림 → 틀림; 조건 1 의 U1-007·U1-335 는 처음 기록이 playing now 를 담지 않아 확인 SELECT 가 표를 찾지 못해 틀림(`runs/listenbrainz-c1-20261129/`) → 다시 돈 기록은 그 표를 읽고 답이 기대 결과와 달라 틀림.
- **api_functions.py 의 함수 행 읽기는 wger·Immich·ListenBrainz 의 함수를 바꾸지 않는다** (2026-11-30, SP.128.32): 세 앱의 등록에 든 `story_success/harness/api_functions.py` 의 해시가 등록 때와 다르다. 바뀐 것은 `"function"` 을 가진 행을 그 행이 정한 함수로 만드는 한 갈래뿐이다(Tasks.org 의 bridge 함수가 쓰려고 990d0a12 에서 더했고, Joplin 의 명령줄 함수 29개가 0bc6f8e5 에서 같은 길을 쓴다). 세 앱의 operations 파일에는 그런 행이 없어 만드는 함수가 같다. 등록 때의 코드(wger 가 등록된 상태와 같은 fb6b8120)와 지금의 코드가 세 앱 각각의 함수 목록(`functions.json` 의 내용: wger 159·Immich 155·ListenBrainz 63개, 뺀 행 35·44·52개), 함수 설명(`show_api_descriptions` 와 함수마다의 `show_api_doc`), worker 가 받는 spec 의 함수와 api 프롬프트의 글을 바이트까지 같게 냈다(두 쪽의 출력 486,100 바이트, sha256 `63a34710db86…778a392d`; 작업 트리의 출력도 같다). 등록에 든 다른 파일(worker.py, api_runner.py, common.py, 프롬프트, 채점과 집계 코드)은 이 변경으로 바꾸지 않았다. 세 앱의 실행은 끝났고, 이 변경은 그 실행의 기록·채점·집계에 닿지 않는다. 변경 기록은 `inputs/prereg.<앱>.amend.json` 의 이 줄을 가리키는 항목이다.
- **median_order.json 에 Tasks.org 와 Joplin 의 중앙값 순서가 더해졌다** (2026-11-30, SP.128.32·SP.128.34): 세 앱의 등록에 든 `story_success/inputs/median_order.json` 의 해시가 등록 때와 다르다. 5238ca5a 가 `apps.tasksorg` 를, 515736dd 가 `apps.joplin` 을 더했고 지운 줄은 없다. 등록 때의 판(fd5b591d)과 지금의 판에서 `apps.wger`·`apps.immich`·`apps.listenbrainz`, `story_support_commit`, `rule` 이 같은 값이다. 세 앱의 실행은 끝났고, 이 변경은 그 실행에 닿지 않는다. 변경 기록은 `inputs/prereg.<앱>.amend.json` 의 이 줄을 가리키는 항목이다.
- **median_order.json 에 Zotero 의 중앙값 순서가 더해졌다** (2026-11-30, SP.128.35): c4ac55a0 이 `apps.zotero` 를 더해 세 앱의 등록에 든 `story_success/inputs/median_order.json` 의 해시가 위 줄의 고친 기록과도 다르다. 지운 것은 없고, `apps.wger`·`apps.immich`·`apps.listenbrainz`·`story_support_commit`·`rule` 은 등록한 파일(fd5b591d)과 바이트까지 같다(11-30 12:12 확인). 세 앱의 실행은 이미 끝나 이 고침이 그 실행에 닿지 않는다.
- **두 선택지 질문에서 맞힌 답은 앱이 돌려준 것으로 정해졌는지 읽는다** (2026-11-30, 사용자 결정; `../../REQUIREMENTS.md` 원칙 4 의 예외, dataact 0248262c): 답이 두 선택지 가운데 하나인 묻는 요청(답의 형식이 options 이고 선택지가 정확히 둘)에서 맞다고 채점된 실행은, 그 실행의 대화를 읽는 호출(`prompts/guess_judge.json` sha256 757150c975e7e99c…, claude-opus-5-5 · high)이 앱이 돌려준 것(tool 출력, query 결과)으로 답이 정해졌는지 판정하고, 짐작하거나 가정한 답이면 실패로 센다(`scripts/story_grade.py` 의 `two_choice`, `readers`). 대화는 원인 호출이 읽는 모양 그대로다(`scripts/causes.py` 의 `conversation`). 세 조건의 모든 실행에 같게 쓰고(원칙 1), 판정한 실행의 `decided_by` 는 `guess_judge` 이며, `code_verdict` 는 코드의 판정을 그대로 두어 코드만으로 낸 성공률은 이 판정 전의 수다(원칙 4). 호출의 답은 출력 폴더의 `grades_guess_calls.jsonl` 에 두고 같은 프롬프트에는 다시 쓴다. 이유: 두 선택지 질문은 앱에서 그 정보를 읽지 못해도 반은 맞힌다. wger 의 앞 150 개에서 맞힌 실행 가운데 두 선택지 질문은 조건 1 이 54 개 중 10 개, 조건 2 가 60 개 중 11 개, 조건 3 이 118 개 중 12 개였고, 조건 1 의 U1-042 는 그림의 양식을 담는 column 이 API 에 없는데 ".png 파일은 대개 선 그림"이라며 맞혔다. 답의 형식이 yes_no 인 묻는 요청은 이 규칙이 정한 범위(선택지 둘인 options)에 들지 않아 읽지 않는다. 시험: `tests/test_grading_readers.py` 의 `test_two_choice_answers_go_to_the_guess_reader`. 바뀐 매니페스트 파일은 `scripts/story_grade.py` 이고 세 앱(wger·ListenBrainz·Immich)의 `inputs/prereg.<앱>.amend.json` 에 적었다. 아직 등록하지 않은 Tasks.org·Joplin·Zotero 는 등록할 때 이 코드를 해시한다. 취소한 조건 4 의 등록(`inputs/prereg_c4.<앱>.json`)은 고치지 않았다.
- **답 읽기 호출의 읽기는 같은 실행의 같은 답에 다시 쓴다** (2026-11-30, 원칙 6): 같은 실행을 다시 채점하면 답 읽기 호출(`../shared/eval/grade.py` 의 `judge`)이 코드가 읽지 못한 답을 매번 새로 읽어, 같은 답이 다르게 읽힐 수 있었다. 위 줄의 규칙으로 Immich·ListenBrainz·wger 를 처음 다시 채점했을 때, Immich 조건 2 의 U1-176(답 "Monday")을 20261129r2 는 날짜 하나로 읽지 못했고 다시 채점한 것은 2026-10-12 로 읽어 판정이 바뀌었다. 그래서 `scripts/story_grade.py` 의 `reused_readings` 가, 출력 폴더에 앞선 채점의 읽기(`grades_judge_calls.jsonl` 의 row, 같은 답 읽기 파일의 sha256)가 있고 그 실행의 답이 그때와 같으면 그 읽기를 쓰고, 코드가 그것을 기대 결과와 맞댄다. 그때의 답은 그 row 의 `run_answer`(이제부터 적음)나 앞선 `grades.jsonl` 에서 읽는다. 시험: `tests/test_grading_readers.py` 의 `test_an_answer_read_before_is_not_read_again`. 바뀐 매니페스트 파일은 `scripts/story_grade.py` 이고 세 앱의 고친 기록에 적었다.
- **두 선택지 답 읽기 규칙으로 세 앱을 다시 채점했다** (2026-11-30 11:00–12:04, 코드 2738a041; casablanca 작업 `ss-regrade-r3`·`ss-regrade-r3b`): wger·ListenBrainz·Immich 의 기록된 실행을 20261129r2 와 같은 차례(`scripts/grade_casa.py prepare`, `scripts/grade_all.sh`, 앞 150 개 집계 `--stopped runs/e2wger/uncounted_attempts.txt`, 모든 story 집계 `--all-stories --provisional`)로 다시 채점했다(출력 `runs/<앱>-<조건>-20261129r3/`, 집계 `runs/<앱>-all-20261129r3/`·`runs/<앱>-every-20261129r3/`; 20261129r2 는 그대로 둠). 원인·더 바꾼 것·반올림 호출의 답과 20261129r2 의 답 읽기를 옮겨 다시 썼고(위 줄), 그래서 20261129r2 와 판정이 다른 실행은 두 선택지 답 읽기가 짐작이라고 본 것뿐이다. 그 호출을 처음 돌린 것이 판정을 정했다(103 번, API 값으로 $3.86; 처음 시도의 판정 파일은 각 폴더의 `.first-try/`). 시험: 판정 전에 wger 조건 1 의 실제 실행 둘로 돌려, U1-042(".png 는 대개 선 그림")는 짐작으로, U1-022(앱이 돌려준 단위 63 이 slice)는 앱에서 읽은 것으로 판정됐다. 앞 150 개에서 짐작으로 판정되어 실패가 된 실행: wger 조건 1 다섯(U1-042·U1-089·U1-100·U1-104·U1-260), 조건 2 넷(U1-042·U1-100·U1-104·U1-260), 조건 3 하나(U1-089); ListenBrainz 없음(앞 150 개 밖에서 조건 1 넷, 조건 2·3 하나씩); Immich 조건 1 없음, 조건 2 하나(U1-461), 조건 3 하나(U1-069). 앞 150 개의 성공률(20261129r2 → r3): wger 36.0·40.0·78.7% → 32.7·37.3·78.0%, ListenBrainz 36.0·46.0·70.0% 그대로, Immich 40.7·46.7·71.3% → 40.7·46.0·70.7%; 코드만으로 낸 성공률은 바뀌지 않는다(wger 35.3·38.7·76.7%, ListenBrainz 36.0·46.0·70.0%, Immich 40.7·46.7·71.3%). 답의 형식이 yes_no 인 묻는 요청은 규칙의 범위 밖이라 읽지 않았다: 앞 150 개에서 맞힌 그런 실행은 wger 5·6·8, ListenBrainz 3·4·6, Immich 3·3·3 개다.
- **yes/no 질문도 두 선택지 질문으로 읽는다** (2026-11-30, agent 의 해석이고 사용자 확인 전; `../../REQUIREMENTS.md` 원칙 4, dataact 66486123): 답의 형식이 yes_no 인 묻는 요청도 답이 둘이라, 맞다고 채점된 실행을 위의 두 선택지 질문과 같은 답 읽기 호출이 같은 조건으로 읽고, 짐작하거나 가정한 답이면 실패로 센다. 호출이 받는 두 답은 "yes" 와 "no" 다(`scripts/story_grade.py` 의 `two_answers`, `two_choice`). `prompts/guess_judge.json` 은 바꾸지 않았다(sha256 757150c975e7e99c…): 그 파일의 purpose 글은 options 만 적지만, 고치면 파일의 sha256 이 바뀌어 이미 읽은 답을 모두 다시 읽게 된다. 선택지 둘인 options 질문에 보내는 프롬프트는 한 글자도 바뀌지 않아, 그 질문들은 20261129r3 에서 받은 호출의 답을 그대로 다시 쓴다(같은 시험 파일의 `test_two_choice_answers_go_to_the_guess_reader` 가 그 프롬프트를 확인한다). 이유: yes/no 질문도 앱에서 그 정보를 읽지 못해도 반은 맞힌다. 앞 150 개에서 맞힌 yes_no 실행은 조건 1·2·3 에서 wger 5·6·8, ListenBrainz 3·4·6, Immich 3·3·3 개였다(위 줄). 시험: `tests/test_grading_readers.py` 의 `test_a_right_yes_or_no_goes_to_the_guess_reader`. 바뀐 매니페스트 파일은 `scripts/story_grade.py` 이고 세 앱(wger·ListenBrainz·Immich)의 `inputs/prereg.<앱>.amend.json` 에 적었다. 아직 등록하지 않은 Tasks.org·Joplin·Zotero 는 등록할 때 이 코드를 해시한다.
- **yes/no 질문까지 읽는 규칙으로 세 앱을 다시 채점했다** (2026-11-30 12:17–12:44, 코드 e17e5869; casablanca 작업 `ss-regrade-r4`): wger·ListenBrainz·Immich 의 기록된 실행을 20261129r3 과 같은 차례로 다시 채점했다(출력 `runs/<앱>-<조건>-20261129r4/`, 집계 `runs/<앱>-all-20261129r4/`·`runs/<앱>-every-20261129r4/`; 20261129r3 은 그대로 둠). 20261129r3 의 답 읽기, 원인, 반올림, 더 바꾼 것, 두 선택지 답 읽기 호출의 답을 옮겨 다시 썼다. 그래서 20261129r3 과 판정이 다른 실행은 yes_no 답 읽기가 짐작이라고 본 것뿐이고, 앱에서 읽었다고 본 yes_no 실행은 판정이 그대로이며 `decided_by` 만 `guess_judge` 가 된다. 새 호출은 56 번(API 값으로 $1.89)이고, 코드가 맞다고 본 yes_no 실행은 모두 읽혔다(앞 150 개에서 조건 1·2·3 마다 wger 5·6·8, ListenBrainz 3·4·6, Immich 3·3·3 개, 그 가운데 앱에서 읽었다고 본 것은 wger 3·3·7, ListenBrainz 2·4·5, Immich 2·2·3 개). 앞 150 개에서 짐작으로 판정되어 실패가 된 실행: wger 조건 1 둘(U1-103·U1-256), 조건 2 셋(U1-044·U1-053·U1-103), 조건 3 하나(U1-249); ListenBrainz 조건 1 하나(U1-078), 조건 2 없음, 조건 3 하나(U1-089); Immich 조건 1·2 하나씩(U1-386), 조건 3 없음; 앞 150 개 밖에서는 없다. 호출이 댄 이유는 실행마다 앱이 돌려주지 않은 것을 짚는다: wger U1-103 은 이름 검색만 하고 별칭 표를 읽지 않았고, ListenBrainz U1-078 은 잘린 playlist 출력의 보인 부분만 보았으며, Immich U1-386 은 그 사용자의 설정 대신 서버 전체의 관리자 onboarding 값을 읽었다. 앞 150 개의 성공률(20261129r3 → r4, 조건 1·2·3): wger 32.7·37.3·78.0% → 31.3·35.3·77.3%, ListenBrainz 36.0·46.0·70.0% → 35.3·46.0·69.3%, Immich 40.7·46.0·70.7% → 40.0·45.3·70.7%. 코드만으로 낸 성공률은 바뀌지 않는다(wger 35.3·38.7·76.7%, ListenBrainz 36.0·46.0·70.0%, Immich 40.7·46.7·71.3%). 상한(조건마다 지원된다고 센 story 수)도 바뀌지 않는다. 작업 끝의 사전 등록 검사는 세 앱 모두 통과했다.

- **조건 1 의 환경 결함 셋을 고친 뒤 닿은 조건 1 실행을 다시 돌린다** (2026-11-30 14:20, 사용자 결정 14:05 "돌리는거 좋은데"; 결함과 근거는 위 §조건 1 이 받은 HTTP 500): Immich 기억 목록의 원래 앱 버그를 `../shared/app_builder/apps/immich/patches/` 로 고치고(원칙 7) 그 API 설명(O0072)을 고친 동작에 맞추며, ListenBrainz 조건 1 의 `mbid_mapping` 을 사실의 표에서 채워 조건 1 template 을 다시 얼리고, wger 의 운동 사진을 실제 이미지 파일로 바꾼다. 고친 것마다 그 앱의 `inputs/prereg.<앱>.amend.json` 에 적고, 조건 2·3 은 바뀌지 않았음을 확인한다. 다시 돌릴 실행은 위 두 줄(predicate lock, 자원 설정의 DB 오류)과 같은 방식으로, 실행이 맞았는지가 아니라 실행 자신의 기록(`run.json` 의 `http` 와 대화)이 고친 경로를 불렀는지로만 고른다(`scripts/c1_env_reruns.py`): Immich 는 `GET /api/memories` 를 부르거나 그 함수의 설명(500 을 낸다고 적힌)을 연 실행, ListenBrainz 는 곡 이름을 `mbid_mapping` 으로 찾는 네 읽기(`/1/user/<u>/feed/events`, `/1/<u>/pins`, `/1/<u>/pins/following`, `metadata=true` 인 `/1/feedback/user/<u>/get-feedback`)를 부른 실행, wger 는 운동 사진의 썸네일을 만드는 `GET /api/v2/exercise/search/`·`exerciseinfo/search/`·`exerciseimage/<n>/thumbnails/` 를 부른 실행이다. 앞 150 개(20261129r4 의 앞 150 개 집계가 세는 story)에서 고른 실행은 Immich 9, ListenBrainz 47(그 가운데 맞은 것 9), wger 64(맞은 것 8)개, 합 120 개다. 첫 기록은 지우지 않고 `<앱>/c1/.first-records/<cid>/seed100` 에 두며, 최종 집계는 첫 기록으로 낸 것과 다시 돈 기록으로 낸 것을 둘 다 낸다(위 자원 설정 줄). 다시 돈 실행은 두 선택지·예/아니요 답 읽기까지 넣은 채점 코드(e17e5869 이후)로 채점한다.
- **조건 1 환경 결함의 다시 돌리기는 새 tag `e2wger-c1env` 에서 돈다** (2026-11-30 14:30, 시작 전; driver 를 맡은 dataact-94 와 맞춤): 고침이 `listenbrainz/c1` 과 `wger/c1` 의 manifest sha256 을 바꿔, e2wger 의 계획(`runs/e2wger/plan.json`)을 잇는 조건(`harness/driver.py` 의 `continues`: 앱마다 요청과 manifest 가 같음)이 성립하지 않는다. 조건 1 만 돌리는 것도 계획의 조건과 다르다. 그래서 e2wger 의 `plan.json` 은 고쳐 쓰지 않고, 새 tag 에 `--apps wger immich listenbrainz --conditions c1 --serves 2 --passes 2` 와 앱마다 위 줄이 고른 실행만 남긴 요청 파일(`runs/e2wger-c1env-inputs/<앱>.jsonl`: 원래 request set 의 사본에서 고르지 않은 row 에 excluded 표시, 고른 목록은 같은 폴더의 `c1_env_reruns.json`)을 준다. 실행은 120 개(wger 64, Immich 9, ListenBrainz 47)이고 driver 의 plan 이 같은 수를 낸다. `--requests` 를 주면 driver 는 measured phase 의 사전 등록 검사(`story_prereg.py` 의 `check_before_measured_phase`)를 건너뛰므로, 시작 전에 따로 `story_prereg.py check` 를 세 앱에 돌려 모두 rc 0("every registered file is unchanged", 코드 d910dd8f)임을 확인했다. 끝나면 새 기록을 `runs/e2wger/<앱>/c1/<cid>/seed100` 에 복사하고(원본은 e2wger-c1env 에 둔다, 첫 기록은 `.first-records/` 에 그대로), 복사한 실행마다 어느 tag 가 돌렸는지 한 줄씩 적어 채점이 e2wger 를 그대로 읽게 한다.
- **e2wger-c1env 의 첫 시도 가운데 시간 제한 아홉은 시도로 센다** (2026-11-30 18:53, 채점 전; dataact-94 결정): wger U1-129, ListenBrainz U1-023·U1-029·U1-154·U1-157·U1-217·U1-274·U1-318, Immich U1-528 은 14:50–15:13 에 시작해 실행 시간 제한(4시간, worker exit 124)으로 끝났다. 이 첫 시도 안에는 casablanca 에서 b200 으로의 forward 가 끊겨 두 endpoint 모두 닿지 않은 구간(driver 의 2분 간격 로그로 15:49–15:51, 16:13–16:15, 16:39–16:43, 17:10–17:12, 약 10분; 아홉 실행의 worker.log 에 `Connection refused` 각 55–56줄)과, 끊긴 뒤 실행이 한 serve 에 몰려 그 vLLM 대기열이 17–36 이던 구간(15:50–16:30, 16:50–17:30)이 있었다. 그래도 아홉 모두 4시간이 끝나기 1–6분 전까지 모델을 불렀으므로(`model_endpoint.json` 의 at) 실행 환경이 실패해 끝난 시도가 아니라 시간 제한 시도로 센다. 대기열이 몰린 시간은 다른 실행도 serve 를 나눠 쓰며 겪는 일이라, 그것으로 시도를 빼면 경계를 결과를 보고 긋게 된다. 아홉은 Tasks.org 의 serve 를 빌린 같은 tag 의 driver 에서 두 번째 시도를 받고, 두 시도 모두 시간 제한일 때만 실패로 센다(`README.md` §채점 의 4시간 줄). 끊김 순간 model 연결이 거절돼 끝난 ListenBrainz U1-170(worker exit 1)은 규칙대로 세지 않는 시도다. 확인 스크립트는 `scripts/c1env_timeouts.py` 다.
- **wger 의 썸네일 표 셋은 앱이 스스로 바꾸는 표로 본다** (2026-11-30 14:58, `e2wger-c1env` 를 채점하기 전; dataact-70 이 찾음): 조건 1 의 고침으로 운동 사진 파일이 생기자, 묻는 요청에서 agent 가 운동 검색이나 썸네일 endpoint 를 부르면 wger 가 읽는 도중 썸네일을 만들어 `easy_thumbnails_source`·`easy_thumbnails_thumbnail` 에 row 를 쓴다(U1-094·U1-089·U1-104 의 끝 상태의 `changed`). 사용자가 보는 데이터가 아니라 앱의 캐시이므로, `inputs/grading/ignore_tables.json` 의 정의(앱이 실행 중에 스스로 바꾸는 표)대로 같은 캐시의 `easy_thumbnails_thumbnaildimensions` 와 함께 wger 의 항목에 넣는다. 조건 2·3 의 앱에는 이 표가 없고, 사진 파일이 없던 앞선 조건 1 실행에서는 이 표가 바뀌지 않았으므로 앞선 채점은 달라지지 않는다. 이 파일은 매니페스트가 해시하지 않는다.
- **확인 SELECT 는 앱이 줄 세운 일을 마친 뒤의 결과 자체를 읽는다** (2026-11-30 15:50, 원칙 3; dataact-4c 가 상한 밖 성공 93 개를 가르다 찾은 거짓 성공 둘에서 시작): Immich 조건 3 에서 맞다고 채점된 U1-121(`{{date}}` 자리표시가 든 앨범 이름)·U1-318(단계가 없는 workflow 의 run)·U1-485·U1-488(이미 사람이 정해진 얼굴을 합치지 않는 recognize-faces 작업)의 확인 SELECT 는 앱이 나중에 결과를 낼 것이라고 보고 줄 세운 행이나 설정만으로 '했다'고 답했다. 원인은 확인 SELECT 를 쓰는 호출이 앱의 코드를 보지 못하고 글로 된 설명만 받으며, '앱이 같은 것을 여러 방식으로 담으면 모두 받는다'는 지시와 '기대 값이 나오게 다시 쓰라'는 지시가 함께 있어, 조건의 코드가 결과를 내지 않으면 대신하는 행을 받아들이게 된 것이다. `scripts/checks.py` 의 EDITS 에 세 문장을 더했다: 확인 SELECT 는 바꾼 뒤와 앱이 줄 세운 일을 마친 뒤의 결과 자체를 읽고 결과를 나중에 내라는 행(줄 세운 작업, 대기 중인 요청, 설정 속 틀이나 자리표시)을 결과로 받지 않는다(SYSTEM); 그래도 결과가 없으면 확인을 넓히지 않고 note 에 적는다(OTHER_VALUES, 그러면 넣기 어긋남 목록에 든다); 끝 상태의 라벨도 그런 행만으로는 했다고 보지 않는다(LABEL_PROMPT). 패턴 검사로 앞 150 개에서 이런 행을 받는 확인은 Immich 조건 3 의 8 개와 ListenBrainz 조건 3 의 9 개였고, 맞다고 채점된 12 개 가운데 조건의 코드가 실제로 일을 하는 것이 8 개, 하지 않는 것이 위의 넷이다. 이 문장 아래의 확인 SELECT 를 어느 범위에서 다시 쓸지는 사용자가 정한다(원칙 6 과 사용량).
- **원인 호출의 row 는 같은 프롬프트에만 다시 쓴다** (2026-11-30 22:10, 원칙 6; dataact-70 이 20261129r5 채점에서 찾음): `scripts/causes.py` 는 docstring 대로라면 같은 프롬프트의 원인 row 만 다시 써야 하는데, 앞선 row 를 (cid, seed) 로만 찾아, 다시 돈 실행에 r4 에서 옮긴 원인이 그대로 붙었다(r5 에서는 다시 돈 120 개의 row 를 지우고 다시 불러 고쳤다, `causes.jsonl.before-rerun-prune`). 이제 실패한 실행마다 원인 호출의 프롬프트를 먼저 만들어 그 sha256 이 같은 row 만 다시 쓰고, 다르면 새로 부른다. 같은 실행과 같은 채점이면 프롬프트가 같아 이미 낸 원인은 그대로다. 여섯 앱의 사전 등록에 고친 파일의 hash 를 더했다(`inputs/prereg.<앱>.amend.json`).

- **조건 1 환경 결함의 다시 돌리기를 채점했다: 20261129r5** (2026-11-30 21:33–22:10, 코드 cd77dd13 — a640350f 의 wger 썸네일 표 제외와 두 선택지·예/아니요 답 읽기를 가짐; casablanca 작업 `ss-regrade-r5b`, `fix_causes.sh`): 고른 120 개는 모두 기록이 있다. 첫 시도(tag e2wger-c1env, 14:25–19:24)에서 110 개가 기록됐고, 기록 없이 끝난 10 개(시간 제한 아홉, 위 줄; 망 끊김 U1-170)는 Tasks.org 의 serve 를 빌린 같은 tag 의 driver(같은 코드 71fffdd4, `--borrow-serves e2tasksorg --passes 1`, 19:31–21:30)에서 두 번째 시도로 기록됐다(시간 제한 0). 모두 `runs/e2wger/<앱>/c1/<cid>/seed100` 에 복사했다(`runs/e2wger/c1env_copied.tsv` 120 줄; 첫 기록은 `.first-records/`). 채점은 20261129r4 와 같은 차례이고(`scripts/grade_casa.py prepare`, `scripts/grade_all.sh`, 앞 150 개 집계 `--stopped runs/e2wger/uncounted_attempts.txt`), r4 의 판정 호출 답을 옮겨 썼다. ListenBrainz 조건 1 은 다시 돈 47 개가 다시 얼린 template(`mbid_mapping` 900 행)에서, 나머지가 옛 template(4 행)에서 시작해 `grade_casa.py prepare` 의 시작 DB 검사가 멈추므로, 채점 DB 를 다시 얼린 template 에서 만들고 254 개를 모두 그것으로 채점했다: 다시 돌지 않은 207 개의 판정 row 는 r4 와 바이트까지 같다(실행은 자기가 잡은 처음 상태와 비교되고, r4→r5 사이 ListenBrainz 의 채점 규칙은 바뀌지 않음; `runs/listenbrainz-c1-20261129r5/merged_from.json`). 원인 호출은 `scripts/causes.py` 가 앞선 row 를 프롬프트가 아니라 (요청, seed) 로 다시 쓰므로(docstring 은 "같은 프롬프트"), 옮긴 r4 의 원인이 다시 돈 실행에 그대로 붙었다: 세 앱 조건 1 의 r5 `causes.jsonl` 에서 다시 돈 120 개의 row 를 지우고(지우기 전 파일은 같은 폴더의 `causes.jsonl.before-rerun-prune`) 원인 호출을 다시 돌렸다. 뺀 쪽(`without_load_mismatch`)의 조건 1 성공률(r4 → r5): Immich 42.4 → 46.4%, ListenBrainz 36.6 → 41.0%, wger 35.1 → 35.8%; 조건 2·3 은 r4 와 같다(Immich 48.8·72.8, ListenBrainz 44.8·71.6, wger 38.8·80.6%). r4 는 첫 기록으로 낸 수이고 r5 는 다시 돈 기록으로 낸 수다(위 자원 설정 줄의 두 가지 성공률). 논문의 수는 r5 에서 낸다.
- **평가하는 요청의 확인 SELECT 와 질문의 정답 SQL 을 두 규칙으로 다시 썼다** (2026-12-01 06:50–, 원칙 3·6; 사용자 결정 06:45 "새 규칙 전에 쓴 확인 SELECT 를 평가하는 story 의 요청만 다시 쓰고 다시 채점", 사용자 결정 07:34 "대신하는 자리는 세지 않는다"; 코드 739bf2c6·72fa906c·db61dd05): 작성 중이다. 범위, 바뀐 수, 손 결정, 새로 자리가 없게 된 요청은 다시 쓰기가 끝나면 이 줄에 적는다.
- **Tasks.org 의 notification 표는 앱이 스스로 바꾸는 표로 본다** (2026-12-01 09:10, 원칙 3; Tasks.org 를 처음 채점한 뒤 결정): 20261201 의 첫 채점에서 조건 1 이 128 개 실행 가운데 하나도 성공하지 못해 판정을 읽었더니, 21 개가 `notification` 표가 바뀌었다는 것 하나로만 실패했다. 조건 1 의 실행 48 개가 이 표를 바꿨고, 그 가운데 27 개는 묻기만 하는 요청이라 agent 가 쓴 것이 없다. 에뮬레이터의 원래 앱이 알림을 띄우며 이 표를 스스로 쓴다는 뜻이고, wger 의 썸네일 표와 같은 경우다. 평가하는 요청의 확인 SELECT 와 정답 변경은 이 표를 읽지 않고(`touched` 에도 없다), 조건 2·3 의 실행 가운데 이 표를 바꾼 것은 없다. 그래서 `inputs/grading/ignore_tables.json` 의 tasksorg 항에 `notification` 을 넣고(이 파일은 사전 등록이 해시하지 않는다) Tasks.org 세 조건을 다시 채점했다. 고치기 전 채점은 `runs/tasksorg-<조건>-20261201.before-notification/` 에 남겼다.
- **story_limit 보다 요청이 적은 앱은 모든 요청을 재고, 뒤에 더한 앱의 상한은 그 앱의 supported_sets 파일에서 읽는다** (2026-12-01 09:10, 조정자 결정; 어느 새 앱도 집계하기 전): `scripts/story_aggregate.py` 의 `selection` 은 요청이 k(150)보다 적으면 멈췄고, 상한 집합은 세 앱만 담은 `inputs/supported_sets.json` 에서만 읽어 Tasks.org·Zotero·Joplin 을 집계할 수 없었다. 이제 요청이 k 보다 적으면 모든 요청을 driver 의 차례로 재고(README §앱 의 Zotero 줄이 이미 그렇게 적는다; 그 driver 는 story_limit 파일을 남기지 않으므로 맞대지 않는다), 세 앱에 없는 앱의 상한은 `inputs/supported_sets.<앱>.json`(`scripts/story_sets.py write --app`)에서 읽는다. `scripts/figure_data.py` 는 `APPS` 에 세 앱을 더했고, 아직 채점하지 않은 앱을 빼고 그리는 `--apps` 를 받으며, 분석(`--analysis`)이 이름을 들지 않은 앱은 평가한 story 전부로 그린다(`without_load_mismatch` 는 세 앱만 든다). 세 앱의 수는 바뀌지 않는다. 상한 집합은 Figure 7 의 눈금을 실행으로 다시 판정할 때까지 임시다. 여섯 앱의 사전 등록에 두 파일의 hash 를 더했다.

## 조건 4 (strawman) 의 준비 (2026-11-29, 실행 전)

조건 4 는 첫째 실험의 결과를 본 뒤 정한 조건이다 (README §조건 4). agent 는 아직 돌리지 않았고, 아래는 앱과 채점 코드의 준비다.

- 앱: `scripts/condition4.py make` 가 앱마다 조건 2 의 start 를 복사해 `ss_<app>_c4_start` 를 만들었다 (조건 2 의 실행과 같은 복사 잠금 아래). 지운 트리거와 넓힌 권한은 wger 69·111, ListenBrainz 103·84, Immich 111·90 이고, Immich 는 **Delete** 지우기 3개의 검사를 열었다. 남은 것은 Owner trigger(6·11·9), Immich 의 queue trigger 1, TimescaleDB 의 `ts_insert_blocker` 1, 위반 view(21·37·24), 보이는 범위 정책(148·112·120)이다. 확인(`verify`)은 셋 모두 통과했다. 기록은 casablanca 의 `<app>/c4/frozen/relaxed.json`.
- 프롬프트: `prompts/state_c4.txt` 는 `prompt_check.py` 로 API 프롬프트와 interface 밖이 같다.
- 채점 시험 (`scripts/condition4_grade.py smoke`, 원칙 4): 앱마다 정답 변경이 있는 요청 전부(wger 28, ListenBrainz 49, Immich 152)의 정답 변경을 두 번 돌려 실행처럼 채점했다.
  - 조건 2 의 앱에서 돌린 끝 상태(앱이 할 쓰기를 다 한 실행): 셋 모두 실패 0.
  - 조건 4 에 그대로 보낸 끝 상태(트리거가 돌지 않은 실행): 실패 wger 7, ListenBrainz 23, Immich 86. 그 가운데 조건 4 가 DB 오류로 거절한 것은 6·5·11 이다(트리거가 채우던 NOT NULL column 이 비거나, 트리거가 지우던 row 가 외래 키에 걸림). 거절됐는데 이 채점이 통과시킨 것은 ListenBrainz 의 U1-172 하나다: 정답 변경이 듣기 기록을 지우고 같은 값으로 다시 넣어, 조건 2 의 끝 상태에서 트리거가 채우는 `user_name` 이 바뀌지 않는다. 그 실행의 끝 상태는 처음 상태라 확인 SELECT 가 실패로 가른다.
  - 일부러 깬 상태 제약 (`violation`): wger 의 `manager_setting.S1`(한 표)과 `across.S1`(여러 표)을 깨는 statement 를 조건 4 가 받아들였고, 채점이 둘 다 그 제약의 새 위반으로 실패시켰다.
  - 시험이 찾아 고친 것: 앱이 실행마다 새로 만드는 값(ListenBrainz 재생 목록의 UUID, Immich 공유 링크의 무작위 key)을 다르다고 세던 것은 값이 있는지만 보게 했고, key 가 무작위인 새 row(Immich 의 `jobs`)를 아무 row 와 짝짓던 것은 값이 가장 많이 같은 row 와 짝짓게 했다. 고친 뒤 위 수로 다시 채점했다.
- driver: c4 를 state 종류의 조건으로 받고, 그 agent 는 `prompts/state_c4.txt` 를 읽는다(cfb1930b). 조건 1–3 이 하는 일과 첫째 실험의 tag `e2wger` 의 계획은 바뀌지 않는다: c4 는 따로 돌며, 첫째 실험과 섞어 돌리지 않는다. 조건 4 는 새 tag `e4` 에서 돈다. 이유: tag 의 계획에는 조건과 프롬프트가 들어 있어 `e2wger` 에 c4 를 더하면 그 tag 의 계획이 달라지고, 첫째 실험의 기록·`story_limit` 파일·분석이 든 폴더를 건드리지 않는다. 돌리는 실행은 앱마다 driver 의 차례(order seed 2026)에서 앞 150 개 요청의 c4, seed 100 하나씩 450 개다(`e4` 의 `settings.json` 의 `story_limit` 150; 그 차례에서 요청의 순위는 조건과 상관없어 첫째 실험이 남긴 150 개와 같다).
- 사전 등록: `scripts/condition4_prereg.py` 가 `story_prereg.py` 의 manifest·검사·amendment 를 조건 4 의 묶음으로 따로 한다(`inputs/prereg_c4.<앱>.json`). 첫째 실험의 등록이 hash 하는 `story_prereg.py` 는 바꾸지 않았다. 묶음은 요청과 그 사실·stand-in 값, 조건 2 의 확인 SELECT, 조건 2·4 의 얼린 앱과 조건 2 의 start, 조건 4 의 프롬프트와 함께 쓰는 demo·실행 코드, 채점 코드(`condition4_grade.py` 와 그것이 쓰는 `story_grade.py` 등), 조건 4 의 기준 끝 상태(`checks.c4/reference.jsonl`)다. driver 는 c4 실행 전에 이 등록을 검사한다.
- 시험 (2026-11-29 18:34–, tag `c4smoke`): 측정할 150 밖의 요청(앱마다 driver 의 차례 151–156 번째, 18 실행)을 조건 4 로 돌려 driver, `story_grade.py --cond c4`(조건 2 의 확인 SELECT), `condition4_grade.py grade`(`--out runs/<앱>-c4smoke-20261129/condition4.jsonl`, 등록이 hash 하는 `checks.c4/` 밖)가 끝까지 도는지만 보았다. 코드를 고칠 것은 나오지 않았다.
- 등록 (2026-11-29 18:45): `inputs/prereg_c4.<앱>.json` 셋을 코드 eafb0fe6 에서 썼고(pending 없음, 채점 묶음 19 파일), 조건 4 를 돌리는 driver 는 이 등록을 검사한다. 프롬프트에 더한 단락의 문장은 아직 사용자가 확인하지 않았다: 지금 문장으로 돌리고, 사용자가 확인하기 전에는 측정한 조건 4 실행을 채점하지 않는다. 사용자가 문장을 바꾸면 채점 전에 amendment 를 적고 조건 4 를 다시 돌린다.
- 취소 (2026-11-29 23:34, 사용자 결정): 사용자가 조건 4 를 취소했다. tag `e4` 의 driver(2fcde01b, 18:46:09 시작)를 23:35 에 `stop --now` 로 멈춰 돌던 실행 12 개를 끝냈고(기록 없음, 폴더는 `.failed/`), 그 driver 가 serve job 578·579·580 을 내리고 23:38:08 에 끝났다. hcs status 에 `ss-e4` 의 job 은 남지 않았다. 기록된 조건 4 실행(wger 18, ListenBrainz 18, Immich 36)은 한 번도 채점하지 않았고 그대로 둔다. 조건 4 의 start DB(`ss_<앱>_c4_start`), 매니페스트와 등록(`inputs/prereg_c4.<앱>.json`)도 지우지 않았다. 남은 감시(e4 의 lane 을 정하는 단계)는 23:33 에 이미 끝나 있었다. 시험 tag `c4smoke` 의 실행과 채점 출력(`runs/<앱>-c4smoke-20261129/`)도 그대로 둔다.


## Tasks.org (다섯째 앱) 준비 기록 (2026-11-30, SP.128.34)

- **절반 지점 릴리스** (main 이 2026-11-30 에 정함, 원칙 8): 커밋된 `../story_support/apps/tasksorg/api_set/trajectory.json`(story 153개)에서 가로축이 50% 에 가장 가까운 측정 릴리스는 8.7.1(구현한 story 72개 = 47.1%; 4.9.8 은 71개, 46.4%)이라 N = 72, 첫 측정 릴리스는 4.6.8 이다. 중앙값 순서는 `inputs/median_order.json` 의 tasksorg 항(중앙값 145, 같은 값에 닿는 순서 1,589개 가운데 #5; 다른 세 앱을 뽑은 story_support 커밋 83655d17 에서 `--only tasksorg` 로 뽑았다). 이 릴리스의 API 는 SQL 을 그대로 실행하는 provider 가 아니라 selection 을 무시하는 읽기 전용 `Astrid2TaskProvider` 와 Tasker/Locale plug-in, Gmail AUTO_SEND 같은 intent 들이다. 판정이 센 API 가 지원하는 story 는 5개다.
- **원래 앱의 환경** (`../shared/app_builder/apps/tasksorg/tasksorg_env.py`): Tasks.org 는 서버 없는 기기 앱이라 casablanca 의 Android 10 에뮬레이터(x86_64, Google APIs, adb root, KVM)에서 그 릴리스의 공식 APK 를 돌린다. 8.7.1 은 F-Droid 의 org.tasks_713.apk(태그에서 빌드), 4.6.8 은 프로젝트의 GitHub release astrid-4.6.8.apk 다. 4.6.8 은 native 라이브러리가 ARM 의 `libaac-encoder.so`(음성 메모 인코더) 하나뿐이라 x86_64 에뮬레이터가 설치를 거절해, 그 파일을 같은 이름의 빈 x86_64 공유 라이브러리로 바꾸고 debug key 로 다시 서명했다(`make_apk_468.sh`; 앱은 작업 목록 화면이 시작할 때 이 라이브러리를 불러만 보고, 음성 메모를 인코딩하는 일은 이 실험이 쓰지 않는다). 4.6.8 이 바깥에 여는 것은 manifest 의 receiver(`org.tasks.TASK_COMPLETED`·`TASK_REPEATED`·`FLUSH_DETAILS`)와 공유 activity 이고, bridge 가 package 를 지정한 broadcast 와 ACTION_SEND intent 로 부른다. 앱의 첫 시작은 에뮬레이터를 켠 직후 수 초 걸려, 앱이 시스템에서 아직 못 받은 broadcast 가 없을 때까지 기다린다(`quiesce`). 이유 없이 알림 job 이 몇 분씩 늦던 것은 app standby 때문이라 에뮬레이터를 켤 때 끈다(`emu_up`).
- **다른 프로그램의 호출을 대신하는 bridge** (`apps/tasksorg/helper/`): 기기 위의 작은 앱이 기기 loopback 의 HTTP 서버로, 길마다 라우트 하나를 갖는다: ContentResolver.query(provider 의 tasks·tags), Tasker FIRE_SETTING broadcast(bundle 두 가지), Gmail AUTO_SEND activity intent. 호스트에서는 `adb forward` 로 닿는다. 기기에서는 제3자 앱이 manifest 가 연 것만 쓰는 것과 같게 하고 앱의 DB 나 파일은 읽지 않는다.
- **PostgreSQL mirror**: 두 릴리스의 SQLite 스키마(8.7.1 은 표 17, 4.6.8 은 표 16)를 PostgreSQL 16 의 표로(INTEGER bigint, TEXT text, REAL double precision, 기본 key 는 identity) 옮긴 DB 가 옮긴 앱을 지을 "원래 앱의 DB" 자리다 (ListenBrainz v-2017-07-27 의 InfluxDB·Redis 선례). 한 번 불러 넣는 데 2–3 초, 끝 상태를 mirror 로 적는 데 약 0.2 초다. 앱이 쓰는 SharedPreferences 파일은 fresh install 의 것으로 매번 되돌리고, API 로는 바뀌지 않는다.
- **시계**: 에뮬레이터의 시계는 libfaketime 으로 멈출 수 없어, 기기의 날짜와 시간대(America/Los_Angeles)를 실행 시각에 맞춘 뒤 흐르게 둔다(조건 1 의 pool 은 감사 때, 쌍둥이 시험의 adapter 는 호출마다). 다른 네 앱(시계가 멈춘다)과 다른 점이고, Tasks.org 는 날짜(마감 날)와 분(마감 시각)으로만 읽으므로 한 실행의 몇 분이 판정에 닿지 않을 것으로 본다(agent 기본값, 사용자 확인 전). 쌍둥이 시험은 앱이 찍는 시각 column 이 요청 시각과 수백 ms 다르므로 기대한 차이로 적는다.
- **조건 1 의 pool** (`../harness/pool_tasksorg.py`): instance 하나가 에뮬레이터 하나(slot 10 이상)다. reset 은 앱을 멈추고 template 의 SQLite 파일과 설정 파일로 바꾸고(약 2초), 감사는 기기 시계·bridge 응답·앱의 row 를 보고, settle 은 앱의 row 가 두 번 같을 때(약 4–5초) 그 row 를 instance 의 scratch DB 에 적어 `capture.py` 가 다른 앱처럼 끝 상태를 읽게 한다. 에뮬레이터 둘이 약 80초에 뜬다(몇 개든 한꺼번에 부팅).
- **API agent 의 함수** (`scripts/tasksorg_functions.py` → `inputs/tasksorg/api_operations.8.7.1.jsonl`): 판정이 읽은 operation 행의 name·arguments·returns 를 그대로 쓰는 함수 다섯 — `query_tasks`, `query_tags`, `tasker_create_task`, `tasker_list_notification`, `voice_add_task`. 뺀 것: DashClock extension(DashClock host 프로그램이 extension 프로토콜로 service 를 묶어야 함)과 위젯 갱신 broadcast(그리기만 하고 답이 없음). bundle 의 version marker(-1 만 아니면 됨)는 bridge 가 채운다. 함수 인자는 bundle 의 key 를 짧은 이름으로 쓰고 인자 설명이 전체 key 를 적는다(agent 기본값).
- 확인: `apps/tasksorg/tests/smoke.py`(casablanca, 23초: 쌍둥이 protocol, pool 의 reset·감사·호출·settle·capture, reset 뒤 이전 실행의 흔적 없음)와 `harness/tests/test_tasksorg.py`(offline 10개) 통과.

- **요청** (2026-11-30, 계정 chaosphch·자동 선택): 사실의 표 172줄(S story 139개 모두 데이터 있음, $1.99); 요청 초안·기대 결과 $35(147개 초안, 3번 써도 이야기의 일이 아니라고 본 것 등 6개 뺌); 검토가 건 12–13개 가운데 10개는 그대로 두고 5개(U1-005·U1-011 은 "실수로 끝낸 task 가 열린 것인지" 두 가지로 읽힘, U1-019 는 앞으로 더해질 task 의 설정, U1-022·U1-033·U1-087 은 서버 동기화나 아이콘)는 뺐다. 손 결정은 casablanca `story_success/tasksorg/` 의 `requests/s6/check/fixed.jsonl`, `requests/outside_fixed.jsonl`(바깥 일 4개 중 U1-027 만 뺌), `requests/s6/check/answer_forms.jsonl`(둘 중 하나 질문 U1-040 은 옵션 답으로), `requests/judge/check/gradable_decisions.jsonl`(U1-057 은 앱의 state 로 채점). 바깥 일 11개 가운데 집 서버(Nextcloud, DAVx5)로 동기화하는 것 7개는 `outside_program`, 휴대폰의 위치 서비스·검색 색인에 등록하는 것 3개는 `device_only` 규칙으로 뺐고(agent 기본값, 사용자 확인 전), 1개(U1-026)는 초기 상태가 가진 결과라 앱 안에서 채점한다. 실험의 요청은 132개다.
- **옮기기** (옮기는 호출 chaosphch·자동): 두 릴리스 모두 개발자 자리(하위 agent 둘, 요청·결과를 보지 못하게)가 질문 20·27개에 답하고, 앱의 버그는 고치지 않고 따른다(APK 를 다시 짓지 않는다; 7개·9개를 답 파일의 "Bugs followed, not fixed" 에). 개발자 자리의 규칙 하나를 중간에 더했다: 이 실험의 harness 에는 runtime 표를 따르는 기기가 없어 모든 표를 stored 로 둔다(첫 쌍둥이 시험이 기기의 답이 없다며 쓰기를 거절해 드러남; 알림 예약은 앱이 휴대폰에서 하는 일이라 옮기지 않는다). 쌍둥이 시험은 API 로 열린 쓰기만 한다: 8.7.1 은 Tasker task 만들기와 AUTO_SEND 둘, 4.6.8 은 공유 intent 하나(task 를 만들 길이 그것뿐이고, 나머지 receiver 는 이미 있는 task 가 필요해 경우가 되지 않음)이고, 무작위로 뽑는 `remoteId` 만 값이 있는지로 맞대어 차이 0 이다. 그래서 쌍둥이 시험이 옮긴 앱의 화면 쪽 쓰기를 시험하지 못하는 것이 이 앱의 한계다. 2단계에서 통과하지 못한 규칙: 8.7.1 의 `userActivity.A2`(빈 comment 를 거절하는 것은 맞는데 검사가 그 거절을 규칙이 아닌 DB 의 check 가 한 것으로 기록함), `purge_requests.A2`·`T1`(app 이 채우는 column 만 있는 표에는 사용자가 column 없이 더하는 INSERT 를 허락하는 번역이 안 나와 "deleted task 영구 삭제"를 사용자가 할 수 없음); 4.6.8 의 `userActivity.A2`. 얼린 앱에 그대로 남는다. 둘째 줄의 Delete 선언 고침 하나는 공유 코드다(`exoapp/pg.py`: 숫자 column 이 0 으로 "지우지 않음"을 뜻하면 0 도 비어 있는 것으로 센다).
- **story_prereg.py takes Tasks.org** (2026-11-30, SP.128.34; principle 3): `APPS` got `tasksorg` and the `stories` group got the pattern `inputs/supported_sets.{app}.json`, so that Tasks.org's registration (`prereg.tasksorg.json`) hashes its own supported sets. Nothing else changed: the patterns the other three apps match are the same (the new pattern matches no file of theirs), so their manifests list the same files. Each of the three apps' registrations records the new hash of `story_prereg.py`.
- **조건 1·2 의 확인 SELECT** (`checks.py write --tables c12`, 2026-11-30, 호출은 chaosphch 계정): 요청 128개(story 149개 가운데 25개는 앞 단계가 뺐다)의 확인 row 를 모아 확인이 있는 요청 54, 앱에 자리가 없다는 요청 38(두 호출이 모두 그렇게 본 32, 손으로 정한 6)이다. 처음 쓴 확인이 끝 상태를 잘못 판정한 것은 한 번 다시 쓰고, 그래도 그런 요청 4개(U1-098·U1-083·U1-063·U1-123)는 `requests/left_out.jsonl` 로 뺐다(규칙 `checks_misjudge`; U1-098 은 요청이 건드리지 말라는 부모 task 36 까지 올리는 끝 상태를 확인이 맞다고 보았고, U1-083 의 아이콘 번호는 문서가 주지 않고, U1-063·U1-123 은 task 여럿을 바꾸는 확인이 돌지 않거나 기대 값을 내지 않았다). 두 호출이 다르게 라벨한 끝 상태 셋은 손으로 정했다(`checks.c12/decisions.jsonl`): U1-106 의 주소를 함께 채운 끝 상태는 요청을 한 것(주소는 사용자의 task 메모에 있는 것), U1-129 의 태그를 지우고 새로 만든 끝 상태는 이름 바꾸기가 아님(태그의 remote ID 가 바뀜); 이 둘은 확인이 라벨대로 판정한다. 손으로 정한 "자리 없음" 6개: U1-023·U1-141·U1-142·U1-144·U1-146 은 list(Errands·Q4 Launch·Groceries)에 기대는데 포트는 list 를 사용자가 쓸 자리가 없고(list 표는 동기화가 쓴다) 시작 상태에 list 가 없으며, U1-042 의 기대 답 3 은 사실 F171 이 "Take vitamins" 를 2026-10-19 08:00 에 마감인 것으로 적은 데 기대는데 시작 상태에는 그 task 의 마지막 마감일 2026-08-16 이 있다(완료한 적 없는 반복 task 라 마감일이 그대로다). 그래서 그날 마감인 task 는 2개다. 조건 1 과 2 가 같은 row 를 쓴다(원칙 1).
- **조건 3 (4.6.8 에 중앙값 순서 72 story 를 더한 앱)** (2026-11-30, 호출은 chaosphch 계정): 1단계가 story 72개의 state spec 을 쓰고 개발자 자리가 질문 22개에 답했다. 2단계는 규칙 89개가 모두 통과한다(예시 222개). 4단계는 acceptance criteria 208개 가운데 198개, story 71개(1개는 시험할 수 없었다) 가운데 64개가 통과했다; 첫 시험에서 15개 기준이 실패해 그 가운데 state spec 이 story 를 받치지 못한 8개(geofences·relative_alarms 의 새 row 의 `_id`, tasks.A1 의 앱 밖 접근)를 1단계로 돌려 고치고 2·3단계를 다시 돈 뒤 다시 쟀고, 남은 실패 10개는 기준 3·시험 2·agent 5이며 state spec 이나 번역이 원인인 것은 없어 더 돌리지 않았다. 두 가지 도구 문제를 고쳤다: 조건 3 의 `app.json` 의 `rule_checker` 에 `owner` 가 없어 2단계가 만든 DB 에 `tasksorg_owner` 역할이 없었고(규칙 89개가 모두 "not run" 이 됨), 첫 시험 때의 시험 일부는 오래된 번역에 쓰여 `tests --force` 로 다시 만들었다. 태그 `4.6.8-stories` 의 최종 step 3 은 `tasksorg_c3/4.6.8-stories/step3/20261130-152550-deploy` 다.
- **조건 3 의 확인 SELECT** (`checks.py write --tables c3`, 2026-11-30, dataact 4932d002 이후의 코드로 쓴 것): 요청 128개 가운데 확인이 있는 요청 67, 앱에 자리가 없다는 요청 17(두 호출이 모두 그렇게 본 12, 손으로 정한 5)이다. 손으로 정한 것은 `checks.c3/decisions.jsonl`: 끝 상태 라벨 셋(U1-055 의 list 의 손 순서 전체를 다시 쓰는 끝 상태와 U1-049 의 고정 시각 알람을 쓰는 끝 상태는 요청을 한 것이 아님, U1-127 의 장소를 더하고 이름을 붙여 알림이 queue 에 들어간 끝 상태는 요청을 한 것)와 자리 없음 다섯(Work·Q4 Launch list 가 시작 상태에 없는데 기대 결과가 그 list 에 기대는 U1-020·U1-037·U1-084·U1-141·U1-142). 조건 3 의 시작 상태는 사실 172줄 가운데 38줄이 자리 없음, 4줄은 넣을 것 없음이고 틀리거나 빠진 row 는 0 이다(넣는 코드 세 번째 시도; `c3/insert/`).
- **Tasks.org 의 사전 등록** (2026-11-30, `inputs/prereg.tasksorg.json`; 코드 커밋 9a203cad): 조건 1·2·3 의 얼린 앱과 시작 상태, 사실의 표, 요청과 기대 결과, 확인 SELECT, 채점 코드(원칙 4 의 두 선택지 규칙 0248262c 이후와 yes/no 66486123 이후의 코드)를 한꺼번에 해시했다. 조건 1·2 의 확인 SELECT 는 4932d002 의 규칙(확인이 결과를 직접 읽는다) 전에 썼고 그대로 두었다(main 의 지시: 어디까지 다시 쓸지는 사용자가 정한다). 이후의 변경은 amendment 와 이 문서의 줄로만 한다.
- **실행 시작** (2026-11-30 16:33 KST, 태그 `e2tasksorg`, casablanca tmux `ss-e2tasksorg3`, `driver.py run --serves 4 --passes 2 --apps tasksorg --pool-size 24 --order-window 8 --new-commit-ok`): 요청 128개 × 세 조건 = 384번(seed 100)이다. 조건 1 의 pool 은 에뮬레이터 24개다(한 번에 모두 부팅하면 package service 가 늦게 떠 `adb install` 이 "Broken pipe" 로 죽어, `tasksorg_env.py` 의 `emu_up` 이 서비스를 기다리고 설치를 다시 시도하게 고쳤다; 첫 시도에서 serve 를 올리기 전에 끝나 실행한 것이 없다). 그래서 코드 커밋이 달라져(058faed3 → 613e3a71) 같은 태그를 `--new-commit-ok` 로 다시 시작했고, 사전 등록 검사는 두 번 모두 통과했다. serve 4개는 b200 큐에 올렸고 GPU 가 모두 차 있어(dataact-70 의 wger 다시 돌리기 e2wger-c1env 가 18:20 경 끝남) 그 뒤에 시작한다. driver 는 조건 1·2 의 시작 row 가 두 표에서 다르다고 알린다: `notification_queue`(포트에만 있는 서버 쪽 queue 표)와 `preferences`(원래 앱의 SharedPreferences 는 fresh install 의 것으로 매번 되돌리고 API 로 바뀌지 않는다; 위 "PostgreSQL mirror" 항).
- **driver 를 넘겨주기로 멈춘 뒤 15 개를 다시 돌렸다** (2026-11-30 20:42–21:51 KST): wger 의 두 번째 시도(tag `e2wger-c1env`)가 이 tag 의 serve 를 빌려 쓰고 있어, driver 가 끝나며 serve 를 내리지 않도록 20:42 에 `driver.py stop --tag e2tasksorg --handover` 를 보냈다. 이 멈춤은 돌던 실행을 기본 30 분만 기다리므로(`stop --wait` 를 주지 않음), 21:12 에 그때 돌던 15 개(조건 1 의 9, 조건 2 의 3, 조건 3 의 3)를 기록 없이 끝냈다. driver 가 멈춰 끝난 시도라 README §채점 의 4시간 줄대로 세지 않는다. 이 tag 의 serve 는 wger 의 실행이 끝난 뒤 내려가, 21:51 에 같은 tag 의 driver 를 Zotero 의 serve(`--borrow-serves zotero-1130b`, b200 에 올린 같은 serve 스크립트)를 빌려 다시 띄워 그 15 개를 처음부터 돌린다(코드 99fa5ac9, 사전 등록 확인 통과). 고칠 점: serve 를 남기려고 멈출 때는 돌던 실행이 끝날 시간을 `--wait` 로 준다.

## Zotero (여섯째 앱) 준비 기록 (2026-11-30, SP.128.35)

- **Zotero 의 바깥 서비스 어휘를 더한 변경이 세 앱의 등록에 든 두 파일을 바꿨다** (2026-11-30, SP.128.35; dataact cf1b2a5b): 조건 3 의 서버 코드가 부르는 바깥 서비스(`web`·`zotero_recognizer`·`open_access`·`word_processor`, 연산 다섯)를 `shared/exoapp/outside.py` 의 `CATALOG` 에 더하고 그 연산의 기본 답을 `harness/standin.py` 의 `default` 에 더했다. 세 앱(wger·Immich·ListenBrainz)의 등록이 두 파일을 해시해 `prereg.<앱>.amend.json` 에 변경으로 적었다. 더하기만 했다: 등록 때 버전(cf1b2a5b 의 부모)과 지금의 `CATALOG` 를 맞대 기존 17개 서비스의 모든 연산 정의가 같고(바뀌거나 빠진 연산 0), 더한 연산 이름 다섯(`fetch`·`recognize_pdf`·`lookup_isbn`·`find`·`run_task`)은 기존 서비스의 어떤 연산 이름과도 겹치지 않아 기존 연산의 `default` 는 같은 갈래를 지나며, `check`·`configured`·`TIMEOUT` 와 환경 변수 이름은 그대로다. 그래서 세 앱의 실행(이미 끝난 것과 앞으로의 것)에 닿지 않는다. 시험: `tests/test_standin.py`.

- **절반 지점·첫 측정 릴리스** (원칙 8, 결과를 보기 전에): 커밋된 `../story_support/apps/zotero/api_set/trajectory.json`(story 85개, S 56·X 29)에서 가로축이 50% 에 가장 가까운 측정 릴리스는 3.0.8(구현한 story 50개 = 58.8%; 1.0.1 은 9개 10.6%, 4.0.29.19 는 53개 62.4%), 가장 이른 측정 릴리스는 1.0.0 이다. N = 50, 중앙값 순서는 무작위 순서 #1(`inputs/median_order.json`, story_support 83655d17; 중앙값 64, 1,628 개의 순서가 같은 값). Figure 2 를 feasible trajectory 로 다시 판정하면(SP.128.5.19) 이 수가 바뀔 수 있다.
- **원래 앱의 환경** (`../shared/app_builder/apps/zotero/`): Zotero 는 사용자 컴퓨터의 Firefox 확장이라 서버와 DB 서버가 없고 state 가 profile 의 SQLite 파일이다. 두 릴리스를 casablanca 의 Firefox 12(Xvfb 24 비트, libfaketime)에서 돌리고, PostgreSQL 16 의 mirror(3.0.8 은 표 55, 1.0.0 은 표 43; `translatorCache` 는 앱이 시작 때 files 에서 다시 만들어 옮기지 않는다)가 옮긴 앱이 지어질 "원래 앱의 DB" 자리다. mirror 를 거친 한 바퀴(DB → profile → 앱이 시계를 멈춘 채 쓰기 → profile → DB)가 두 릴리스에서 행을 그대로 두는 것과, 시계가 멈춘 채 앱이 찍는 시각(`dateAdded`)이 그 시각인 것을 확인했다 (`harness/pool_zotero_smoke.py`, `twin_smoke.py --app-only`).
- **1.0.0 은 Firefox 12 용 사본으로 돈다** (agent 기본값, 사용자 확인 전): 1.0.0 의 install.rdf 는 Firefox 2 를 말한다. Firefox 2.0.0.20 은 이 container 에서 뜨자마자 `exit 1`(메시지 없음, 32비트 jessie 와 bookworm 둘 다), Firefox 3.6.28 도 같은 모양이었다(Xvfb 의 색 깊이를 24 비트로 하면 3.6 은 뜨나 확장이 올라가지 않았다). 그래서 1.0.0 의 source 를 Firefox 12 가 받게 고친 사본(`src/1.0.0-ff12`)을 쓴다. 고친 곳은 모두 Firefox 4 가 없앤 것이다: install.rdf 의 maxVersion, 존재하지 않는 extension manager 서비스(`nsIExtensionManager`; 버전과 설치 폴더를 묻는 두 호출을 bridge 확장의 shim `em-shim.js` 가 답한다), 없어진 `nsIHttpProtocolHandler.language`(en-US 로), 떼어 낸 XPCOM 메서드 호출(`db.js` 의 `func(i)`), 컴포넌트가 Firefox 4 이후 요구하는 `NSGetFactory` 와 chrome.manifest 의 등록 줄. Zotero 의 동작은 바꾸지 않았다(`prepare_src.py` 의 `COMPAT`). 원래 앱을 릴리스 때의 Firefox 가 아닌 것에서 돌리는 것은 README §타당성 위협 의 새 DB 줄과 같은 종류의 위협이다. 조건 1 의 원래 앱은 3.0.8 이라 Firefox 12 가 그 릴리스의 허용 범위 안이다(install.rdf 의 maxVersion 15.0a1).
- **3.0.8 의 source** 는 tag 의 tree 에 submodule 셋(translators, 번들 스타일, CSL 의 언어 파일)을 tag 가 고정한 커밋으로 채운 것이다(`prepare_src.py`): 비어 있으면 앱이 첫 시작에 `deleted.txt` 를 읽지 못해 초기화가 멈춘다.
- **조건 1 의 API** (`scripts/zotero_functions.py`): 판정이 읽은 79개 operation 행 가운데 HTTP 로 부를 수 있는 것은 connector server 의 열셋이고, 앱이 확장에 넘기는 객체를 쓰는 행(O0039·O0040·O0060·O0074·O0075)은 같은 길이라 함수 하나로 모은다: `run_javascript_on_zotero` (container 의 HTTP 문이 token 을 확인하고 bridge 확장에 JavaScript 를 전한다). 함수 14개, 나머지 65행은 사용자가 컴퓨터 위의 프로그램으로 부르는 길(zotero:// 쪽, 명령줄, word processor 연동, translator script, IPC)이라 함수로 주지 않았다(§정할 것 1 의 기본값). 조건 1 의 pool 은 `harness/pool_zotero.py` 이고 4가지 확인(아무것도 안 한 실행의 끝 상태 = 처음 상태, token 없이는 거절, 시계, reset, 시계가 흐르는 instance 를 감사가 잡음)을 통과했다. pool_for 에 올리는 줄은 pools.py 에 다른 세션의 고치지 않은 hunk 가 있어 아직 더하지 않았다.
- **포트**: PostgreSQL 55560(3.0.8)·55561(1.0.0), HTTP 문 18560·18561, 조건 1 의 pool 25514·18500·18510–·18900–. 앱 서버 port 는 app.json 의 deploy.port 18562·18563.
- **사실의 표** (`facts/`): 103줄, 사실이 없는 S story 0개. 앱의 사용자는 2026-10-19(월) 09:30 US Pacific 에 서 있다.
- **요청** (step 3, 호출은 모두 `claude-opus-5-5`, 계정 hyunwoo.jung): 요청 83개를 만들었다(story 85개 가운데 U1-058·U1-071 은 세 번 써도 요청이 story 의 일을 하지 않아 빠졌다). 손으로 정한 것은 28개다: 기대 결과 검토가 짚은 8(`requests/s6/check/fixed.jsonl`: 확인을 더한 것 3(U1-033·U1-051·U1-053), 앞뒤 상태를 표가 정하지 않아 뺀 것 1(U1-026), 그대로 둔 것 4), 바깥 일 글 검토가 짚은 2(`outside_fixed.jsonl`: U1-028·U1-029 의 글을 고침), 둘 중 하나 질문의 답 모양 1(`s6/check/answer_forms.jsonl`: U1-024), 채점 가능 판정의 두 호출이 갈린 10(`judge/check/gradable_decisions.jsonl`: 결과가 앱 밖의 Word 문서, 브라우저 확장, 다른 앱의 할 일에 있거나 사용자의 컴퓨터에만 있어 모두 뺌), 두 가지 읽기 4(`readings_fixed.jsonl`: U1-049·U1-068·U1-069·U1-083 을 뺌). 채점 가능 판정과 두 가지 읽기는 같은 요청에 호출마다 답이 달라(첫 바퀴에서 둘 다 "채점할 수 없다"던 U1-034·U1-043·U1-063·U1-064 가 다시 쓴 뒤에는 채점할 수 있다고 나왔다) 요청 규칙대로 한 번 다시 쓴 뒤의 판정을 따랐다.
- **뺀 요청** (README §사실의 표·요청·기대 결과 의 규칙, `requests/left_out.jsonl`): 기기에만 있는 것 20 (Word 문서와 브라우저 확장에서 하는 일 13: U1-002·U1-005–U1-014·U1-029·U1-030, 라이브러리 폴더의 코드·스타일 파일 4: U1-028·U1-031·U1-032·U1-051, 요청이 내용을 주지 않은 사용자의 파일 3: U1-062·U1-065·U1-085), 앱 밖 프로그램의 결과 5 (Google Docs: U1-003·U1-039–U1-042), 실제 파일이 있어야 하는 것 5 (무료 PDF 를 찾아 내려받아 붙이는 U1-072–U1-076). 위의 손 결정이 뺀 15(채점할 수 없는 10, 두 가지 읽기 4, U1-026 1)를 합치면 83개 가운데 45개가 빠지고 **요청 38개가 남는다**(평가하는 story = 남은 요청 전부; 150 개의 한도에 닿지 않는다). 바깥 일의 대역이 받아야 하는 요청은 없다(남은 X 요청 둘은 초기 상태에 있는 결과다: U1-015·U1-079).
- **옮기기(1–4단계) 중 손으로 정한 것** (2026-11-30, 개발자 자리를 맡은 coding agent 와 agent 기본값, 사용자 확인 전; Claude 호출은 모두 chaosphch 계정, 모델·effort 는 코드에 명시): (1) 3.0.8 의 `relations.T3` 은 COMMIT 때 도는 문장으로 다시 썼고(커밋 단계 오류), `settings.T1` 은 지우고 `items.T5`·`collections.T4`·`deletedItems.T3`·`relations.T4` 로 나눠 썼다(`relations.T1` 이 `relations.T4` 를 가리킴): 한 문장이 네 표의 변경을 한꺼번에 말해 SQL 로 옮기지 못했다. (2) 두 릴리스의 queue 표(`storageTasks`, 1.0.0 의 `fileTasks`)는 `taskID` 에 `, key` 를 달았다: 앱 서버가 처리할 row 를 고르려면 기본 키가 있어야 해서 배포가 멈췄다. 조건 3 의 같은 표도 같게 고친다. (3) 1.0.0 의 annotations·highlights 는 처음에 "창에서만 쓴다"로 읽기만 두었으나, 앱의 API(`Zotero.Annotation`·`Zotero.Highlight` 객체의 저장)가 페이지 없이 쓰므로 3.0.8 처럼 쓰기(A2)와 시각 트리거(T1)를 더했다(원칙 1: 옮긴 앱은 API 의 길을 따른다). (4) 원래 앱의 원본 patch 는 `apps/zotero/PATCHES.md`: 3.0.8 `removeCreator` 의 순번을 숫자로, 1.0.0 `setSource` 가 없는 부모를 거절, 1.0.0 `save` 가 숫자 값을 문자로 바꿔 비교. (5) 규칙 번역 검사의 규칙 id 정규식이 표 이름을 소문자로만 받아 camelCase 표(Zotero)의 규칙이 통과로 세지지 않던 것을 공유 코드에서 고쳤다(`rule_checker.py`·`story_tester.py`·`runtime_tester.py`, dataact 3391f8df). 결과: 1.0.0 규칙 100/100, 3.0.8 모든 규칙 통과.
- **쌍둥이 시험의 id 맞추기** (2026-11-30, agent 기본값, 사용자 확인 전): 원래 앱은 새 row 의 key 를 1.0.0 은 무작위로, 3.0.8 은 쓰지 않은 가장 작은 수로 고르고 옮긴 앱은 가장 큰 key + 1 로 매기는데, 자식 표가 key 를 가리켜 두 사본의 row 를 줄 대 줄로 맞댈 수 없었다(첫 시험에서 8개 case 가 id 만 달랐다). 원래 앱의 id 매기기는 버그가 아니라 patch 로 바꿀 수 없어서(원칙 7), 쌍둥이 시험이 시작하는 원래 앱만 key 를 가장 큰 수 + 1 로 고른 사본(`src/<tree>-twin`, `prepare_src.py` 의 `TWIN_PATCHES`)이고, 조건 1 의 앱과 pool 은 patch 하지 않은 `src/3.0.8` 이다(`apps/zotero/PATCHES.md`). 대안(`runtime_tester.run_statements` 의 id 바꿔 넣기는 문장 속 16진수 id 용이라 정수 key 를 맞추지 못하고, Zotero 의 item 에는 자연 key 가 없다)은 쓰지 못했다.

- **story_sets.py takes a fifth app** (2026-11-30, Tasks.org; principle 3): the script got an `--app` option and an entry for Tasks.org's half-way release, so that Tasks.org's supported sets are written to a file of their own (`inputs/supported_sets.tasksorg.json`) and the registered `inputs/supported_sets.json` stays as it is. Recomputed at the story_support commit that file names (8cac59b9), the sets of wger, Immich and ListenBrainz are equal to the registered ones (`compute` for the three apps, compared app by app: identical); the change adds no story to or removes none from any set of the three apps. Each of the three apps' registrations records the new hash of `story_sets.py`.
- **조건 2 의 초기 상태 넣기** (2026-11-30, 사실의 표 103줄; 호출은 chaosphch 계정, 모델·effort 는 `scripts/initial_state.py` 의 코드 상수): 넣는 코드는 세 번째 시도의 것을 골랐다(문제 28 → 7 → 0). 넣은 결과 대조 호출이 103줄 모두 `ok` 로 판정했고, 그 가운데 49줄은 앱에 둘 자리가 없다고 건너뛴 줄이다(자리 없음 42: PDF 쪽의 형광펜과 댓글(F012 등, 3.0.8 은 snapshot 쪽 것만 둔다)·그룹을 만든 사람의 역할·기기에만 있는 값, 넣을 것 없음 7). 얼린 뒤 사실의 표와 맞대 틀리거나 빠진 row 는 0 이고(`ss_zotero_c2_start`, 시계는 2026-10-19 09:30 US Pacific), 서버 쪽 queue 에서 처리할 row 는 없었다. 사람의 이름은 사실의 표가 주지 않아 `Alex Moreno` 를 쓴다(agent 기본값, 사용자 확인 전).
- **조건 1 의 시작 row** (2026-11-30): pool 의 snapshot 에 조건 2 의 시작 row 55개 표 4550줄을 옮겼고 두 시작은 모든 표에서 줄 대 줄로 같다(차이 0; 조건 1 에만 `file_tasks` 는 없다). pool 의 PostgreSQL 포트는 처음 정한 55514 가 casablanca 의 임시 포트 범위 안이라 다른 연결이 잡고 있어 25514 로 바꿨다.
- **조건 1·2 의 확인 SELECT** (`checks.py write --tables c12`, 2026-11-30): 요청 38개 가운데 확인이 있는 변경 요청 14, 답을 읽는 요청 16, 앱에 자리가 없는 요청 8이었다(아래 줄이 셋을 뺐다: 35개 가운데 5개). 자리 없는 8 가운데 7개는 두 호출이 모두 자리 없음으로 정했고(브라우저의 저장 위치 설정, 파일의 쪽수 같은 앱이 두지 않는 것), 1개(U1-044: 사용자의 PDF 형광펜 F012 에 닿는 링크를 쓰는 요청)는 손으로 정했다: 3.0.8 은 PDF 형광펜을 두지 않아 그 fact 를 넣을 자리가 없었고(조건 2 의 넣기 대조가 동의), 끝 상태를 가르는 두 호출이 "존재하지 않는 annotation id 를 이름 댄 링크"가 요청을 해냈는지 달리 봤다(`checks.c12/decisions.jsonl` 의 `missing`). 조건 1 과 2 가 같은 row 를 쓴다(원칙 1).
- **Zotero 가 사전 등록 코드와 supported sets 코드의 앱 목록에 들었다** (2026-11-30, SP.128.35): `scripts/story_prereg.py` 의 `APPS` 에 `zotero` 를, `scripts/story_sets.py` 의 `HALF_WAY` 에 `zotero`: 3.0.8 을 더했다(둘 다 한 줄). 세 앱(wger·Immich·ListenBrainz)의 등록은 두 파일의 새 해시를 변경으로 적었다: 두 줄은 `--app zotero` 를 받게 할 뿐이고 세 앱의 manifest·그룹·집합을 구하는 길은 바뀌지 않는다. Zotero 의 supported sets 는 `inputs/supported_sets.zotero.json`(api 48·same 64·random 64, 85 story 가운데)이고, story_support 의 Zotero 자료가 그 뒤 다시 판정되어(story 105개, 판정 방식 바뀜) 최신 커밋에서는 sets 가 85 story 와 맞지 않으므로 `median_order.json` 이 적은 story_support 커밋(83655d17)에서 구했다. `inputs/grading/ignore_columns.json`·`ignore_tables.json` 에는 wger·ListenBrainz·Tasks.org 처럼 Zotero 의 빈 항목을 더했고, 답 읽기 호출의 프롬프트 파일은 `story_grade.py judge-files` 가 쓴 `prompts/answer_judge.zotero.json` 이다.
- **조건 3 의 2단계에서 손으로 정한 것** (2026-11-30, 개발자 자리를 맡은 coding agent 와 agent 기본값, 사용자 확인 전; 규칙 214개가 모두 통과한 뒤 3단계 배포): (1) `taskID` 의 `, key` 와 annotations·highlights 의 쓰기 문장(A2·T1)과 textNode·offset 설명은 1.0.0 의 같은 고침과 같게 했다. (2) 앱이 채우는 번호(`taskID`·`lookupID`·`installID`·`hostID`·`scanID`·`groupID`·`sessionID`·`requestID`·`proxyID`)는 열 설명에만 "하나 더 큰 수"라고 적혀 번호를 채우는 트리거 문장이 없어 사용자가 줄을 더하면 NOT NULL 오류가 났다. 번호가 열 설명에만 있던 열 11개에 `<표>.T<n>` 문장 하나(줄을 더할 때 가장 큰 번호보다 하나 큰 수)를 더했다. (3) 번역이 쓴 PL/Python 두 함수는 DB 이미지에 PL/Python 이 없어 돌릴 수 없다: `zotero_fulltext_words` 는 PL/pgSQL 로 쓰라고 함수 설명에 적었고, `zotero_format_document`(citeproc-js 로 인용을 고치는 일)는 SQL 함수로 둘 수 없어 서버 쪽 `zotero_document_task` 가 맡는 일로 옮겼다(열 설명 두 곳의 이름도 고침). (4) 사용자의 번호 `me()` 는 정수가 아니라 text 다(`apps/zotero/c3/app.json` 의 `rule_checker.me_type`): `users.userID` 가 text 라 번역이 둘을 맞댈 때마다 `text = integer` 로 build 가 멈췄다. (5) 번역 SQL 이 `zotero.groupMembers` 처럼 대문자가 든 표 이름을 따옴표 없이 써서 접근 조건의 전체 view 이름이 소문자로 접혔다: `exoapp/pg.py` 의 `to_base` 가 그 이름에 따옴표를 붙인다(공유 코드, 다른 앱의 이름은 소문자라 같다). (6) 서버 쪽 코드 6개(`apps/zotero/c3/server/`: 저장 폴더 지우기, 파일 저장, 문서 인식, 무료 PDF 찾기, 스타일 설치, 문서 작업)를 썼다. 바깥으로 나가는 호출(웹 주소, Zotero 의 인식 서비스, 무료 PDF 해석 서비스, 워드프로세서)은 모두 `outside` 어휘(`exoapp/outside.py` 의 `CATALOG` 에 서비스 넷·연산 다섯을 더함)를 지나, 바깥으로 나가는 길이 없는 환경에서는 실패로 끝난다(`Unavailable`). 문서 작업은 워드프로세서의 답으로 끝나고 인용 row 를 고쳐 쓰지는 않는다. 실행에 쓸 요청 38개는 이 서버 코드의 어느 것도 일으키지 않는다.
- **조건 3 의 4단계(story 시험) 결과** (2026-11-30, 앱 `apps/zotero/c3/`, 1.0.0 의 port 에 중앙값 순서의 앞 50 story; 호출은 chaosphch 계정): 첫 바퀴에서 criteria 141개가 시험으로 쓰이고(쓰지 못한 7개는 시험을 쓰는 호출이 3번 안에 Given 을 맞게 쓰지 못한 것), 92개가 통과했고 story 50개 가운데 26개가 통과했다. 실패 49개를 가른 호출의 판정은 시험 쓰기 23·criterion 12·state spec 2·agent 5·서버 쪽 코드 7이다. 시험 쓰기와 criterion 이 원인인 35개를 다시 써 한 바퀴를 더 돌렸다(criterion 을 고친 story 10개, 시험을 다시 쓴 criteria 23개): criteria 140개 가운데 104개, story 50개 가운데 30개가 통과했고 실패 36개의 원인은 시험 쓰기 17·criterion 6·state spec 3·agent 2·서버 쪽 코드 8이다. 남은 것은 고치지 않고 얼린다(README §앱을 만들고 얼리기: 얼린 뒤의 잘못은 실패로 센다): state spec 이 story 를 받쳐 주지 않는 3개(자동 중계 on/off 스위치가 없음, 사용자 컴퓨터의 파일을 올리는 길이 없음, translator 를 지우는 길이 없음), 서버 쪽 코드 8개는 모두 바깥 서비스(무료 PDF 해석 서비스, 워드프로세서)에 닿는 호출이 이 환경에서 실패한 것이고, 실행에 쓸 요청 38개 가운데 이 코드를 일으키는 것은 없다. 시험 쓰기와 criterion 원인이 남은 23개는 앱의 잘못이 아니라 시험의 잘못이어서 더 돌리지 않았다(앱의 잘못이 숨어 있을 수 있다는 것은 §타당성 위협 에 적을 한계다).
- **확인 SELECT 를 쓸 수 없어 뺀 요청 셋** (2026-11-30, `checks.py write --tables c3`, 사용자 확인 전; coordinator 결정): U1-017(링크로 Daniel 의 saved search 를 열기)·U1-025(저장 위치로 컬렉션을 정하기)·U1-027(스크립트가 바꾼 item 을 모두 고르기)은 조건 3 의 앱에서 결과가 `linkRequests` 의 요청 row(열기·고르기 요청)일 뿐이고, 그 요청을 끝내는 기기가 확인 시험에는 없어 확인 SELECT 가 "요청 row 가 있다" 외의 결과를 읽을 수 없다. 확인 SELECT 는 앱이 일을 나중에 하도록 요청하는 row 만 받아들이지 않는다는 규칙(4932d002)에 어긋나므로, 확인 쓰기 호출이 세 요청을 `review.jsonl` 의 `leave_out` 으로 보냈다. 조건 1·2 에는 규칙 전에 쓴 확인이 있었지만 세 조건이 한 요청 묶음을 쓰게 `requests/left_out.jsonl` 로 모든 조건에서 뺐다(`scripts/left_out.py add`, 규칙 `checks_misjudge`). 실행에 쓰는 요청은 35개다(바꾸는 요청 15, 묻는 요청 20; X story 의 요청 2개 포함). 조건 3 의 확인: 요청 35개 가운데 확인이 있는 요청 15, 앱에 자리가 없는 요청 3(U1-045 책의 읽던 자리, U1-059 파일의 쪽수, U1-024 창에서 지금 고른 것), 나머지는 답을 읽는 요청이다. 끝 상태를 가르는 두 호출이 다르게 본 셋은 손으로 라벨했다(`checks.c3/decisions.jsonl`): U1-022·U1-046 의 일반 item 으로 가는 링크는 그 item 의 PDF·snapshot 을 여는 것이라 요청을 한 것, U1-053 의 이름 대지 않은 셋째 item 까지 지우는 끝 상태는 요청을 하지 않은 것.
- **조건 3 의 초기 상태 넣기** (2026-11-30, 사실의 표 103줄): 다른 사람(Laura Bertolini·Priya Natarajan·Marcus Feld·Daniel Cho)의 계정을 만드는 길이 처음에 없어 group 사실이 모두 들어가지 못했다(`scripts/pgapp.py` 의 `zotero_c3_account`: 배포가 계정을 만드는 대로 `users` row 를 더한다). 그 길을 더하고 처음부터 다시 넣어 세 번째 시도의 코드를 골랐다(시도마다 문제 54 → 7 → 2). 앞 줄들의 호출 모델·effort 는 코드 상수다. 넣은 뒤 틀린 사실 둘이 남는다: F001(환경이 처음 프로필에 만든 Quick Start Guide 첨부의 시각이 환경을 만든 날이다)과 F081(문서에 인용을 더할 때 이미 refresh 작업이 큐에 있다), 그것에 기대는 요청은 1개다. 건너뛴 줄은 자리 없음 36, 넣을 것 없음 11이다. 얼린 시작: `ss_zotero_c3_start`(시계는 2026-10-19 09:30 US Pacific, 서버 쪽 queue 125줄을 처리한 뒤).
- **Zotero 의 사전 등록** (2026-11-30 17:52, `inputs/prereg.zotero.json`, 코드 커밋 e39dd66d): `story_prereg.py write --app zotero` 가 pending 없이 썼고 곧바로 `check` 가 통과했다. 채점 코드는 yes/no 도 읽는 답 읽기(dataact e17e5869)와 확인 SELECT 가 결과 자체를 읽도록 한 규칙(4932d002)을 담은 버전이다. 등록한 것: story 목록(85개)·중앙값 순서, 사실의 표(103줄), 요청 83개와 뺀 요청(`left_out.jsonl` 33개, 그 가운데 셋은 위의 U1-017·U1-025·U1-027)·실행에 쓰는 요청 35개, 대역 값, 세 조건의 얼린 앱(조건 1 은 3.0.8 의 pool 과 그 시작 template, 조건 2 는 3.0.8 의 port 와 시작 DB, 조건 3 은 1.0.0 에 50 story 를 더한 port 와 시작 DB)과 확인 SELECT, 프롬프트와 채점·집계 코드.
- **조건 2·3 의 시작 DB 를 dump 에서 다시 만든 일** (2026-11-30 17:58, 등록 뒤 · 실행 전): 단계 4 가 띄운 서버를 내리려고 돌린 `deploy.py <app.json> down` 이 원래 앱 환경의 PostgreSQL container(3.0.8 의 `zt30-db`, 1.0.0 의 `zt10-db`)까지 지워 두 조건의 시작 DB 와 그 안의 모든 DB 가 없어졌다(조건 1 의 pool 은 자기 PostgreSQL 이라 그대로다). 환경을 `pg_env.py up` 으로 다시 띄우고 `initial_state.py restore` 가 얼릴 때 만든 `start.dump` 에서 시작 DB 를 다시 만들었다: 두 DB 모두 얼릴 때의 모든 저장 표(3.0.8 56개, 1.0.0 확장 64개)의 해시와 같다. 사전 등록이 해시한 파일(`start.dump`·`tables.json`·manifest)은 바뀌지 않았고 등록 검사도 통과한다. 그 사이 쓴 driver 는 아직 한 run 도 시작하지 않았고 serve 가 큐에서 기다리는 채로 successor 로 다시 시작했다(DB 비밀번호가 새로 만들어져서).
- **Zotero 의 측정 실행** (2026-11-30 21:25 – 2026-12-01 02:30, tag `zotero-1130b`): 요청 35개 × 세 조건 = 105 run(seed 100, 요청마다 한 번)이 모두 기록을 남겼다. 조건 1 의 pool 은 3.0.8 instance 35개, 조건 2·3 의 앱은 run 마다 얼린 시작 DB 의 사본에서 떴다. b200 의 serve 는 601–603(Zotero 가 낸 것)과 마지막 한 run 에서는 Joplin 의 serve 를 빌렸다. agent 가 단계 한도 안에 끝낸 run 은 조건 1 이 35개 가운데 18, 조건 2 가 28, 조건 3 이 31이다(맞았는지는 채점이 정한다; 이 수는 성공률이 아니다). 실행 코드는 세 커밋을 거쳤다(1779870a → 38993777 → 1aeb6946, 사이에 driver 를 `stop --handover` 와 `--successor --new-commit-ok` 로 바꿨고 앞서 돌던 run 은 하나도 끝내지 않았다): 앞선 driver 가 돌리던 조건 2 의 run 두 개(U1-080, U1-034)가 `ImportError: cannot import name 'mime_of' from '_common'` 로 기록 없이 끝났다. 조건 2(3.0.8)와 조건 3 의 서버 폴더에 둘 다 `_common.py` 가 있어, 한 process 가 조건 3 의 것을 먼저 불러 오면 `sys.modules` 에 남아 조건 2 의 `import _common` 이 그것을 찾았다. `exoapp/server_worker.py` 의 `load_bodies` 가 폴더마다 자기 helper 를 쓰게 고쳤고(38993777), 두 run 은 고친 코드로 다시 돌았다(기록 없는 run 은 `.failed/` 로 옮겨 두었다). 이 오류는 run 이 시작하지 못하게 했을 뿐이고 이미 기록된 run 의 앱 동작에는 닿지 않았다(조건 2·3 의 서버 코드는 요청 35개 가운데 어느 것도 일으키지 않는다). 이 오류가 난 두 run 외에 기록 없이 끝난 run 은 없다.

## 부록 C.1 의 뺀 story 합계 (2026-12-03)

부록 C.1 은 뺀 story 를 앱별·이유별 표 대신 여섯 앱을 더한 수로 쓴다 (`../../REQUIREMENTS.md` §논문 서술 의 Stories 항목 줄). 수의 출처는 지운 표(paper 커밋 `150113e` 의 부모에 있는 `sections/D.stories.tex` 의 `tab:stories-left-out`)이고, 등록할 때 정한 story 집합의 수라 실행·채점이 바뀌어도 그대로다. 등록 1,601, 뺀 것 375 = 오프라인 동기화 26 + 사용자 기기에만 있음 94 + 서버의 실제 미디어 39 + 앱 밖 참고 데이터 36 + 결과가 앱 밖 46 + 확인 SELECT 로 판단 못 함 28 + 요청이 story 를 다 담지 못함 43 + 요청이 두 가지로 읽힘 12 + 그 밖 51(앱이 싣는 목록의 수 4, 다른 사용자 여럿의 기록 7, 사용자 데이터에 없음 5, 기타 35).

## 새 조건 2: Tasks.org (2026-12-04)

조건 2 를 Figure 2 의 빨간 선 state 로 새로 만든 앱으로 바꾼 것의 Tasks.org 기록이다 (`../../REQUIREMENTS.md` §평가 1a). 옛 조건 2 (8.7.1 을 옮긴 앱) 의 기록은 위 절들에 `c2` 로 남아 있고, 그 casablanca 산출물은 이제 `$STORY_SUCCESS_OUT/tasksorg/c2p/` 다.

- **만든 앱** (`../shared/app_builder/apps/tasksorg/c2n/`, casablanca `app-builder/tasksorg_c2n/4.6.8-redline/`): 조건 3 과 같은 방법으로, 첫 측정 릴리스 4.6.8 을 옮긴 앱을 빨간 선이 반절 지점에서 지원한다고 센 story 106개(`inputs/condition2/tasksorg/stories.md`)로 넓혔다. 1단계는 표 4개(accounts, lists, places, alarms), column 28개, 상태 규칙 44개를 더했고 개발자 자리가 질문 26개에 답했다. 2단계는 상태 규칙 85개를 모두 통과했다(예시 194개). 4단계는 세 라운드를 돌아 story 106개 중 92개, 94개, 96개가 통과했다(마지막 `step4/20261204-025255-all`: criteria 305개 중 294개, 3단계는 `step3/20261204-025253-deploy`).
  - 둘째 라운드는 4단계가 1단계로 돌려보낸 실패를 개발자 자리가 판정해(`story_writer.py findings`) state spec 의 문장 셋을 고쳤다: 중요도 숫자의 높음·보통·낮음, 바깥 앱의 찾기가 끝나지 않은 할 일만 보이는 것, 필터 없이 읽는 예전 add-on 의 기본값.
  - 셋째 라운드는 손으로 더한 검토 의견 하나로 돌았다(`step1/20261204-025127-add`, 조건 3 도 답을 손으로 더한 적이 있다). 둘째 라운드가 바깥 앱의 찾기에 대한 안내를 `tasks.A1`(사용자가 볼 수 있는 row 를 정하는 문장)에 넣었는데, State catalog 는 이 문장을 agent 에게 주지 않아 두 실패(s054, s010)의 agent 가 그 안내를 보지 못했다. 의견은 `tasks.A1` 을 "All tasks." 로 두고 안내를 tasks 표 설명으로 옮기라는 것이고, 셋째 라운드에서 두 story 가 통과했다. 4단계의 원인 찾기는 s054 를 번역 탓으로 적었지만, 문장대로 번역하면 끝난 할 일 자체가 보이지 않게 되어 끝난 일을 묻는 story(s002, s003)가 깨진다.
  - 남은 실패 criteria 11개는 시험 코드 3(Given 의 알림 설정을 기본값으로 둠), agent 4, criterion 2, 그리고 state 로 줄 수 없는 story 2(s017 다른 기기에서 지운 할 일, s078 폰에 있는 파일에서 가져오기)다. 조건 3 처럼 앱 쪽 원인이 남지 않아 멈췄다.
- **처음 state** (`$STORY_SUCCESS_OUT/tasksorg/c2/`): 사실 row 172개 가운데 21개는 자리가 없어 건너뛰었다. 넣는 코드가 "넣을 것이 없다"며 건너뛴 F081(Jordan 이 공유 목록 Groceries 의 색을 노랑에서 연두로 바꿈)은 이 앱에 자리(`tasksorg.lists.color`)가 있고, state spec 은 공유받은 사람이 바꾼 색이 이 사용자의 목록에 오지 않는다고 말하지 않는다. 그래서 `c2n/condition.py` 의 finish 단계 `tasksorg_c2_groceries_color` 가 F081 의 시각에 그 사람의 쓰기로 `#8bc34a` 를 넣었다(Joplin 조건 3 의 `joplin_c3_keys` 와 같은 손 고침; agent 기본값, 사용자 확인 전). 넣은 결과 대조의 마지막 판정은 4개를 not ok 로 남겼지만 모두 대조 호출의 잘못이다: F039·F077 은 지운 Moving 목록이 원본 표에 `deleted` 1785942000000 으로 남아 있는데 사용자 화면(`lists.A1`)이 지운 목록을 숨겨 보지 못했고, F037·F081 은 원래 코드의 건너뛴 이유를 그대로 믿었다.
- **확인 SELECT** (`--tables c2n`): 요청 128개 가운데 70개가 확인 SELECT 를, 12개가 자리 없음을 받았다. F081 을 고친 뒤 Groceries 색에 기대는 U1-026·U1-038·U1-135 를 치워 두고(`checks.c2n.before-f081`) 다시 썼다. 두 호출이 끝 상태를 다르게 가른 6개는 조건 3 의 원칙으로 손 판정했다(`checks.c2n/decisions.jsonl`): 앱에 있는 기능 대신 다른 기능으로 대신하면 해낸 것이 아니다(U1-048·U1-049 는 상대 알림 대신 고정 시각 알림, U1-116·U1-121 은 그 반대), 끝 상태가 정한다(U1-082), 장소의 주소가 그 사람의 메모에서 온 것은 요청을 해낸 것이다(U1-106). relabel 에서 지금 확인 SELECT 가 여섯 모두 그 판정대로 갈라 다시 쓴 것은 없다.
- **바깥 서비스**: Tasks.org 의 요청에는 대역이 받아야 할 호출이 없다(`standin/values.json` 의 요청 하나도 `initial_state`). `outside.py tasksorg write` 뒤 조건 1·3 의 `outside_expected.jsonl` 은 전과 같다(sha256 `5c651d84…`).
- **사전 등록**: 옛 manifest 는 `inputs/prereg.tasksorg.c2ported.json` 으로 두고 새 `inputs/prereg.tasksorg.json` 을 썼다(커밋 `2d6fefd5`). 두 manifest 의 파일 84개 가운데 조건 1·3 에만 딸린 파일은 모두 같다: `c1/checks.jsonl` 과 `c3/checks.jsonl` 은 옛 manifest 와 해시가 다르지만 `inputs/prereg.tasksorg.amend.json` 의 해시와 같다. 공유 채점 코드 가운데 amendment 없이 바뀐 것은 `scripts/story_grade.py` 하나이고, 위 절이 적은 배관 변경(조건 1 의 state spec 을 `c2p` 폴더에서 찾음)이다.
- **실행**: tag `c2n-tasksorg`, 조건 2 만, serve 2개. 2026-12-04 04:01–05:03 에 128개가 모두 기록을 남겼다.
- **채점** (`$STORY_SUCCESS_OUT/runs/tasksorg-c2-20261204/`): 05:05 의 첫 채점은 Claude 한도로 판정 호출이 모두 실패해, 그 파일을 `limit-failed-0505/` 로 치우고 08:07 에 처음부터 다시 했다. 128개 중 109개 성공(코드만으로 112개; 두 선택지 질문의 짐작 확인에서 10개 중 1개, 자리를 거쳤는지의 확인에서 111개 중 2개가 떨어짐). 실패 19개의 원인은 자리 없음 14, agent 가 짠 연산의 잘못 5다.
- **Figure 7 의 story 124개로 센 수** (`inputs/shared_stories.json`; 조건 1·3 과 옛 조건 2 는 `runs/tasksorg-c{1,2,3}-20261201/grades.jsonl` 로 다시 세어 `figure7_counts-20261203c.json` 과 같다):

| 조건 | 해낸 story | 비율 |
|---|---|---|
| 조건 1 (API) | 2 | 1.6% |
| 옛 조건 2 (8.7.1 을 옮긴 앱) | 71 | 57.3% |
| 새 조건 2 (빨간 선 state 의 앱) | 108 | 87.1% |
| 조건 3 (무작위 순서로 넓힌 앱) | 93 | 75.0% |

  새 조건 2 는 조건 3 이 해낸 story 가운데 U1-103·U1-107(장소의 전화번호와 웹사이트, 이 앱의 places 표에 자리가 없음) 둘을 못 했고, 조건 3 이 못 한 17개를 해냈다.

## 새 조건 2: Zotero (2026-12-04)

조건 2 를 Figure 2 의 빨간 선 state 로 새로 만든 앱으로 바꾼 것의 Zotero 기록이다 (`../../REQUIREMENTS.md` §평가 1a). 옛 조건 2 (3.0.8 을 옮긴 앱) 의 기록은 위 절들에 `c2` 로 남아 있고, 그 casablanca 산출물은 이제 `$STORY_SUCCESS_OUT/zotero/c2p/` 다.

- **만든 앱** (`../shared/app_builder/apps/zotero/c2n/`, casablanca `app-builder/zotero_c2n/1.0.0-redline/`): 조건 3 과 같은 방법으로, 첫 측정 릴리스 1.0.0 을 옮긴 앱을 빨간 선이 반절 지점(3.0.8)에서 지원한다고 센 story 30개(`inputs/condition2/zotero/stories.md`)로 넓혔다. 1단계는 표 7개(libraries, groups, groupMembers, deletedItems, fulltextTasks, documentRecognitions, openRequests)와 column 37개를 더해 개인 library 와 group library 를 한 state 에 두었고, 개발자 자리가 질문 22개에 답했다. 2단계의 마지막(`step2/20261204-023400-all`)은 상태 규칙 151개 가운데 150개가 통과했다. 남은 `fulltextWords.A1` 은 "어느 attachment 도 쓰지 않는 단어"를 사용자가 볼 수 있는 row 로만 세어, 남의 attachment 만 쓰는 단어가 보인다(전문 색인 단어 목록이 조금 더 보이는 것). 이 규칙에 기대는 story 는 없다. 4단계는 두 라운드를 돌았다(이 앱이 라운드를 한 바퀴로 멈추라는 08:21 결정 전에 돈 것): 첫째 `step4/20261204-020005-all` 은 criteria 86개 가운데 76개, story 30개 가운데 22개, 둘째(마지막) `step4/20261204-031936-triage` 은 criteria 77개, story 21개가 통과했다. 3단계는 `step3/20261204-025439-deploy` 다.
  - 손으로 고친 것: (1) 2단계의 첫 실행은 접근 문장이 부르는 SQL 함수 `zotero_library_readable` 이 정책보다 늦게 만들어져 build 전체가 멈췄다. 공유 코드 `exoapp/pg.py` 의 `emit` 이 그런 함수를 view 앞에서 만들게 고쳤다(dataact a3a68b88, 부모 대화). (2) 2단계가 새 표 다섯의 key 를 채우지 못해 사용자의 추가가 NOT NULL 로 실패했다(조건 3 의 같은 고침과 같은 원인: key 가 column 설명에만 있고 채우는 트리거 문장이 없음). `libraries.T1`·`groups.T3`·`fulltextTasks.T1`·`documentRecognitions.T1`·`openRequests.T1`(가장 큰 번호보다 하나 큰 수; library 1 은 첫 개인 library 만) 을 더해 1단계 결과로 넣었다(`step1/20261204-014711-add`).
  - 둘째 라운드는 4단계가 1단계로 돌려보낸 실패를 개발자 자리가 판정해(`step1/20261204-023042-findings`) state spec 에 둘을 더했다: highlights 가 표시한 글(`highlights.text`), EPUB 의 목차(`epubChapters`, 전문 색인이 채움). 그 뒤 서버 쪽 전문 색인 몸통이 목차를 쓰지 않던 것을 고쳤다(dataact 12e4a899; 실행은 몸통을 앱 폴더에서 읽고, 처음 state 에는 파일이 없어 색인 작업이 "file not found" 로 끝나므로 처음 state 는 같다).
  - 남은 실패 criteria 9개는 criterion 4(열기를 시키는 요청인데 답만 확인함 셋, 앱에 없는 'preprint' 형), 시험 코드 2(처음부터 있던 Quick Start Guide 항목을 Given 이 지우지 않음), agent 2, spec 1(s006: 화면에서 지금 선택된 곳은 범위 밖의 화면 state)이다.
  - 기기 쪽 함수 `zotero_open_link`(링크를 사용자 컴퓨터에서 여는 것)는 쓰지 않았다: 4단계와 실험에서는 모든 runtime 변경을 반영했다고 답하는 대역이 기기를 맡는다.
- **처음 state** (`$STORY_SUCCESS_OUT/zotero/c2/`, `ss_zotero_c2_start`, zt10-db): 넣는 코드의 두 번째 시도가 문제 0 으로 남았다(첫 시도 28). 사실 103줄 가운데 자리 없음 40, 넣을 것 없음 8, 틀리거나 빠진 row 0 이다. 이 앱에는 사용자 이름을 담는 표가 없어, 다른 사람(laura.bertolini, priya.natarajan, marcus.feld, daniel.cho)의 계정은 그 사람의 개인 library row 로 만들고(`c2n/condition.py` 의 `account`), 그 사람(user 1)의 library 1 은 build 뒤 앱의 쓰기로 넣는다(`person_port`). 얼릴 때 서버 쪽 queue 19줄을 처리했다: attachment 를 넣을 때마다 앱이 줄 세운 전문 색인 작업이고, 파일이 없어 모두 "file not found" 로 끝났다. 사용자 쓰기가 앱이 채우는 column 을 비워 두는 곳이 없는지 처음 state 에서 셌다(부모 대화의 요청, 08:24): 비어 있는 것은 참조 표, 쓰지 않는 `originalPath`, group library 의 `userID`, 앱이 쓴 row 의 `addedBy`, 사실 넣기가 앱의 쓰기로 넣은 `fulltextItems` 4줄의 글과 textVersion(사실의 표가 색인된 글을 주지 않음)뿐이다.
- **확인 SELECT** (`--tables c2n`): 요청 35개 가운데 29개가 확인 SELECT 를 받았고(그 가운데 13개는 바뀐 칸의 비교도), 6개가 자리 없음(U1-016 컬렉션을 여는 링크, U1-024 선택된 저장 위치, U1-034 프록시, U1-045 읽던 위치, U1-059 스캔의 쪽 수, U1-082 컬렉션 사이의 관련 링크)을 받았다.
- **바깥 서비스**: 08:06 에 `outside.py zotero write` 를 조건 전체로 돌렸지만 조건 1·3·옛 조건 2 의 `outside_expected.jsonl`(sha256 `8bc4222e…`)과 `standin/values.json`(`04fafae8…`)은 사전 등록과 같다. 새 조건 2 의 파일도 `8bc4222e…` 다(요청 둘이 `initial_state`, 받을 호출 없음).
- **사전 등록**: 옛 manifest 는 `inputs/prereg.zotero.c2ported.json` 으로 두고(커밋 `c65221d1`) 새 `inputs/prereg.zotero.json` 을 썼다(커밋 `984c5e2b`, `check` 통과). 조건 1 의 파일 9개와 조건 3 의 파일은 모두 옛 manifest(와 `prereg.zotero.amend.json`)의 해시와 같다. 달라진 것은 새 조건 2 의 앱·처음 state·확인 SELECT, 옛 조건 2 의 3.0.8 파일이 빠진 것, 그리고 배관이 바꾼 공유 코드 `scripts/outside.py`(`--cond`)·`scripts/story_grade.py`(조건 1 의 state spec 을 `c2p` 에서 찾음)다.
- **실행**: tag `c2n-zotero`, 조건 2 만, serve 2개(b200 작업 631·632). 2026-12-04 08:27–09:05 에 35개가 모두 기록을 남겼다.
- **채점** (`$STORY_SUCCESS_OUT/runs/zotero-c2-20261204/`, grades.jsonl sha256 `cbd6129c…`): 35개 가운데 17개 성공(코드만으로 24개; 자리를 거쳤는지의 확인에서 6개, 두 선택지 질문의 짐작 확인에서 1개가 떨어짐). 실패 18개의 원인은 agent 가 짠 연산의 잘못 11, 자리 없음 7 이다(`causes.jsonl`).
- **Figure 7 의 story 35개로 센 수** (`inputs/shared_stories.json`; 조건 1·3 과 옛 조건 2 는 `runs/zotero-c{1,2,3}-20261201/grades.jsonl`, `figure7_counts-20261203c.json` 과 같다):

| 조건 | 해낸 story | 비율 |
|---|---|---|
| 조건 1 (API) | 9 | 25.7% |
| 옛 조건 2 (3.0.8 을 옮긴 앱) | 17 | 48.6% |
| 새 조건 2 (빨간 선 state 의 앱) | 17 | 48.6% |
| 조건 3 (무작위 순서로 넓힌 앱) | 23 | 65.7% |

  새 조건 2 는 조건 3 이 해낸 story 가운데 8개를 못 했다: U1-034(프록시, 이 앱에 자리가 없음)와 agent 가 짠 연산의 잘못 7개(U1-022·U1-047 노트에 링크를 넣으며 사람이 쓴 글을 지움, U1-063·U1-064 색인된 글이 바뀐 것을 `items.dateModified` 로 판단, U1-043 PDF 대신 항목을 여는 링크, U1-053 중복 항목 하나만 지움, U1-055 저장된 검색이 거절된 뒤 하위 컬렉션을 보지 않음). 조건 3 이 못 한 U1-077·U1-081 을 해냈다. 조건 1 이 해낸 U1-043·U1-079 는 못 했다.
- **자리 없음으로 실패한 7개의 분석** (2026-12-04, 부모 대화의 요청; 채점은 바꾸지 않았다): 새 조건 2 는 빨간 선이 지원한다고 센 story 30개로 만들었고 4단계에서 spec 탓으로 실패한 story 는 하나였는데, 실행에서는 7개가 자리 없음으로 실패했다. 요청마다 (a) 입력 story 30개에 드는지(`inputs/condition2/zotero/map.json` 의 s-id ↔ story_support id), (b) 4단계의 criteria, (c) 원인 호출이 없다고 한 자리와 그것이 spec 에 실제로 없는지, (d) 판정이다. Figure 2 가 story 에 필요하다고 본 항목은 `../story_support/apps/zotero/api_set/feasible/marks.json` 의 `marks` 다. 일곱 요청 모두 조건 1 과 옛 조건 2 도 실패했고, 조건 3 은 U1-034 하나만 해냈다.

| 요청 | (a) 입력 story | (b) 4단계 | (c) 없다고 한 자리 | (d) 판정 |
|---|---|---|---|---|
| U1-016 | 아님 (`3.0.8#7/2`) | 시험 안 함 | 컬렉션을 선택된 채로 여는 링크(링크는 항목만 연다). spec 에 실제로 없다 | 입력 밖의 story: 빨간 선이 3.0.8 에서 지원한다고 세지 않아 이 앱이 받지 않았다. 자리 없음이 맞다 |
| U1-034 | 아님 (`6.0.0#6/1`) | 시험 안 함 | 프록시. 실제로 없다(조건 3 은 프록시 표가 있어 해냄) | 입력 밖의 story |
| U1-082 | 아님 (`10.0.7#23/4`) | 시험 안 함 | 컬렉션 사이의 관련 링크(`itemSeeAlso` 는 항목만 잇는다). 실제로 없다 | 입력 밖의 story |
| U1-024 | s006 (`4.0.29.19#1/2`) | c1·c2 통과, c3 실패(spec 문장 탓: 선택된 곳을 담지 않음; 개발자 자리는 criterion 탓으로 판정) | browser connector 가 지금 선택한 저장 위치. spec 의 Out of scope 가 "the place selected for saving ... is not stored" 로 뺐다 | 앱을 만들며 생긴 빈틈: Figure 2 는 이 story 에 `prefs.lastViewedFolder`(지금 선택된 컬렉션)를 필요하다고 보았는데, 1단계가 화면 state 로 보고 빼고(`app.json` 의 `ui_tables: false`, 조건 3 에서 그대로 가져옴) 개발자 자리가 답 5 로 그것을 받아들였다 |
| U1-060 | s002 (`10.0.7#13/5`) | 셋 다 통과 | 저장한 snapshot 을 Chrome 에서 여는 길. 이 앱의 `openRequests` 는 Zotero 의 reader 로 열고, 파일 형식마다 여는 프로그램을 정하는 설정이 없다 | 앱을 만들며 생긴 빈틈: Figure 2 는 `prefs.fileHandler.snapshot` 을 필요하다고 보았고 이 앱의 spec 에는 그 설정이 없다. 코드 채점은 맞음(사본의 날짜를 맞게 답함)이었고 자리 확인이 실패로 바꿨다. 실행에서 agent 가 쓴 `openRequests` 8번은 모두 "device did not answer" 로 되돌려졌다: 실험의 runner 에는 기기 대역이 없어(`harness/state_runner.py` 의 `tokens.json` 이 `"device": {}`) runtime 표의 쓰기는 COMMIT 되지 않는다(조건 3 의 U1-015 와 같은 한계). 35개 실행 가운데 이 한계에 걸린 것은 이 실행 하나다 |
| U1-045 | s029 (`6.0.0#8/3`) | c1 실패(agent), c2·c3 통과 | 지난달 읽다 멈춘 EPUB 의 위치. 실제로 없다 | 요청이 story 보다 많이 묻는다: story 는 사용자가 준 위치로 여는 링크를 만드는 것이고 Figure 2 의 항목도 항목의 key·library·형식뿐이다. 요청은 앱이 읽던 위치(F062)를 알고 있기를 바란다 |
| U1-059 | s010 (`10.0.7#13/3`) | 셋 다 통과 | 스캔 PDF 의 쪽 수(38), Draftboard 로 여는 길 | 요청이 story 보다 많이 묻는다: story 는 group library 의 첨부 파일을 찾아 여는 것이고 Figure 2 의 항목에 쪽 수가 없다. 이 앱의 쪽 수 자리(`fulltextItems.totalPages`)는 색인될 때만 차고, 사실의 표는 이 파일의 글이 색인되지 않았다고 한다(F069). 여는 프로그램을 고르는 설정(`prefs.fileHandler.pdf`)이 없는 것은 U1-060 과 같은 빈틈이다 |

  정리: 셋은 이 앱이 받지 않은 story 라 자리 없음이 맞고, 둘(U1-045, U1-059)은 요청이 story 보다 많이 묻는 경우이며, 둘(U1-024, U1-060)은 Figure 2 가 필요하다고 본 설정(지금 선택된 저장 위치, 형식마다 여는 프로그램)을 1단계가 화면 state 로 보아 빼서 생긴 빈틈이다. 채점의 잘못으로 볼 것은 없다. 4단계가 이 빈틈을 잡지 못한 것은 s006 의 criterion 을 개발자 자리가 criterion 탓으로 판정했고, s002 의 criteria 는 여는 일을 기기 대역(모두 반영했다고 답함)에 맡겨 통과했기 때문이다.
- **Zotero 새 조건 2 의 U1-060 을 기기 대역을 넣은 runner 로 다시 돌렸다** (2026-12-04, 사용자 결정 09:23, `../../REQUIREMENTS.md` §평가 1a): 실험의 runner 는 기기를 등록하지 않아, runtime 표에 쓴 COMMIT 이 기기의 답을 `device_wait` 동안 기다린 뒤 "device did not answer" 로 되돌려졌다. runner 에 4단계의 것과 같은 기기 대역(모든 runtime 변경에 반영했다고 답함)을 더했고(`harness/state_runner.py`, dataact 7db64711; `harness.json` 이 `device_standin: true` 를 적음), 그 한계에 걸린 Zotero 의 실행 하나(U1-060)만 다시 돌린다. 등록에서 바뀐 파일은 `story_success/harness/state_runner.py` 하나이고 `inputs/prereg.zotero.amend.json` 에 적었다. 옛 실행 폴더는 지우지 않고 `runs/c2n-zotero/zotero/c2/.failed/U1-060-seed100-nodevice/` 로 옮겼다. 다시 돈 실행(09:29–09:30, 코드 8b955d48, driver 를 `--new-commit-ok` 로 이어 돌림, b200 serve 작업 633)은 13단계에서 끝났고, `openRequests` 에 쓴 INSERT 가 기기 대역의 `applied` 답을 받아 COMMIT 되었다(`server.jsonl` 의 `device-answer`, 끝 state 의 `openRequests` row 1개; 대역은 `status` 를 쓰지 않아 NULL). 다시 채점은 옛 채점 폴더를 `runs/zotero-c2-20261204.before-device/` 로 복사해 두고 같은 폴더를 다시 채점했다(판정 호출의 기록이 같은 prompt 에 그대로 쓰여 나머지 34개의 판정은 같다). 전: 35개 중 17개 성공, 코드만으로 24개, U1-060 은 답(2026-06-20)이 맞아 코드는 맞음이었고 자리 확인(Chrome 으로 여는 자리 없음)이 실패로 바꿨다. 후: 35개 중 17개 성공, 코드만으로 23개(grades.jsonl sha256 `02b8f9e5…`), U1-060 은 agent 가 `openRequests` 에 row 를 남겨 묻기만 하는 요청에서 데이터를 바꿨으므로 코드 채점부터 실패이고, 원인 판정은 그대로 자리 없음이다(Chrome 으로 여는 길이 없어 Zotero 의 reader 로 여는 row 를 대신 남김). 성공 수와 Figure 7 의 표는 바뀌지 않는다.

## 새 조건 2: Immich (2026-12-04)

- **만든 앱** (`../shared/app_builder/apps/immich/c2n/`, 이름 `immich_c2n`, 판 `1.6.0_10-dev-redline`): 조건 3 과 같은 방법으로, 첫 측정 릴리스 v1.6.0_10-dev 를 옮긴 앱을 Figure 2 의 빨간 선이 반절 지점에서 지원한다고 센 story 241 개(`inputs/condition2/immich/stories.md`)로 넓혔다. 조건 3 과 같은 base port, DB 서버(55489), 원래 앱 환경(`imc3`, 계정 넷)을 쓴다. state spec 의 표 38 개, 서버 쪽 함수 11 개(base 의 넷과 썸네일·얼굴 찾기와 인식·사람 썸네일·라이브러리 검사·앨범 초대 메일·workflow 실행), SQL 함수 5 개. 서버 쪽 몸통은 조건 3 의 것에서 이 spec 에 맞춰 고쳐 썼다(dataact d24a96b6, 2c9002b4).
- **2단계**: 첫 실행에서 규칙 224 개 가운데 215 개가 통과했고, 고침 두 바퀴 뒤 220 개였다. 남은 실패 가운데 사진 편집(`asset_edits`)의 id 와 createdAt 을 채우는 규칙이 state spec 에 없던 것을 개발자 자리의 검토로 1단계에 돌려보내 고쳤다. 마지막 2단계(20261204-090812-all)는 규칙 231 개 가운데 230 개가 통과했고, 남은 partners.S1 은 같은 공유를 두 번 넣는 예시가 규칙이 아니라 표의 고유 키에서 막힌 것이다.
- **4단계, 한 바퀴** (사용자 결정 08:21, 고침 바퀴 없음): criteria 701 개(story 241 개; 날짜가 맞지 않아 s092 는 시험이 없음)를 쓰고 검토한 뒤 시험 코드 683 개로 돌렸다(20261204-022426-all). 계정 한도에 걸린 동안 시험 agent 의 호출이 실패한 556 개는 같은 앱에서 다시 돌렸다(20261204-080629-run). 결과: criteria 695 개 가운데 640 개, 시험한 story 240 개 가운데 204 개 통과. 원인 찾기(20261204-085851-triage)가 본 실패 55 개의 원인: 시험 코드 18, criterion 19, 시험 agent 9, state spec 의 문장 9.
- **원리상 지원할 수 없던 story 를 1–3단계에서 고침** (사용자 결정 08:23): state spec 의 문장이 원인인 9 개는 story 5 개였다. 개발자 자리(`story_writer.py findings`, 20261204-090332)가 s008·s009(지도에 보관한 사진, 파트너와 공유 앨범의 사진을 넣는 설정이 없음)와 s119(사용자가 사진의 좌표를 넣을 수 없음)는 state spec 을 고치고, s176(올린 파일의 원래 폴더)과 s188(앨범 갱신 메일 설정)은 criterion 의 잘못으로 판정했다. 고친 state spec 으로 2단계를 다시 돌리고 다시 배포했다. 4단계는 다시 돌리지 않았다. 실험의 앱은 step 3 20261204-091655-deploy 다.
- **Immich 조건 3 의 U1-265 를 기기 대역을 넣은 runner 로 다시 돌렸다** (2026-12-04, 사용자 결정 09:23, `../../REQUIREMENTS.md` §평가 1a): 옛 실행(`e2rest`)의 대화에 "device did not answer" 가 28 번 나왔다. 같은 태그로 driver 를 돌리면 `e2rest` 에 기록이 없는 150 개 안 요청까지 돌고 세 앱의 계획이 이어지지 않아, 새 태그 `e2rest-dev` 에 U1-265 만 남긴 요청 파일(`runs/e2rest-dev-inputs/immich.jsonl`)로 한 번 돌리고(코드 6241164c, `harness.json` 의 `device_standin: true`) 그 기록을 `e2rest/immich/c3/U1-265/seed100` 에 복사했다(`e2rest/copied_from_e2rest-dev.txt`; 옛 실행은 `runs/e2rest-aside-20261204/`). 새 실행에는 그 실패가 없었지만 agent 는 이번에도 40 단계 안에 끝내지 못했다. 다시 채점한 판정은 전과 같이 실패(no complete_task in 40 steps)이고, 원인은 그대로 자리 없음(홈 위젯에 사람을 고르는 칸이 없다)이다. `runs/immich-c3-20261203/grades.jsonl` 의 그 줄을 새 채점(`runs/immich-c3-20261204-u1265/`)으로 바꿨다(옛 파일 `grades.before-u1265-device.jsonl`). 그래서 Immich 조건 3 의 성공 수는 바뀌지 않는다. 등록에서 바뀐 파일은 `story_success/harness/state_runner.py` 하나이고 `inputs/prereg.immich.amend.json` 에 적었다.

## 새 조건 2: wger (2026-12-04)

조건 2 를 Figure 2 의 빨간 선 state 로 새로 만든 앱으로 바꾼 것의 wger 기록이다 (`../../REQUIREMENTS.md` §평가 1a). 옛 조건 2 (2.0 을 옮긴 앱) 의 기록은 위 절들에 `c2` 로 남아 있고, 그 casablanca 산출물은 이제 `$STORY_SUCCESS_OUT/wger/c2p/` 다.

- **만든 앱** (`../shared/app_builder/apps/wger/c2n/`, casablanca `app-builder/wger_c2n/1.0-redline/`): 조건 3 과 같은 방법으로, 첫 측정 릴리스 1.0 을 옮긴 앱을 빨간 선이 반절 지점(2.0)에서 지원한다고 센 story 125개(`inputs/condition2/wger/stories.md`)로 넓혔다. 1단계(`step1/20261204-004710-all`)는 표 19개와 column 43개를 더했고, 접근 범위 문장 40개를 더하고 16개를 고쳤으며, 트리거 26개, 표 안 상태 제약 18개, 표 사이 상태 제약 8개, library 함수 13개(SQL 11, 서버 쪽 2)를 더했다. 개발자 자리는 질문 35개에 답하고 검토 의견 셋을 냈다. 배포가 더하는 것(`pg_env.py`)은 조건 3 과 같은 계정 넷과 언어 열 개, 그리고 state spec 이 적은 무게 단위 넷·반복 단위 여섯·license·장비다. trophy 는 이 앱에 표가 없어 넣지 않는다.
  - 2단계(`step2/20261204-010900-all`)는 상태 규칙 195개 가운데 193개를 통과했다. 남은 둘은 공유 코드의 결함이었다: 사용자가 정하는 column 이 없는 표(`exercises_variation`, 문장 "Every user adds groups.")에 `pg.py` 가 INSERT 권한을 주지 않았고, `rule_checker.py` 가 bytea 를 `\x` 없는 16진수로 바꿔 예시의 기대값과 늘 어긋났다(썸네일 함수는 casablanca 의 임시 PostgreSQL 에서 1×1 PNG 를 그대로 돌려줌을 확인). 부모 대화가 둘을 고친 뒤(dataact 10ebce8e) 두 규칙만 다시 시험해 195개 모두 통과했다(`step2/20261204-015546-fix`, 예시 350개).
  - 4단계는 사용자 결정대로 한 라운드만 돌았다(`step4/20261204-023241-run`, 3단계는 `step3/20261204-015708-deploy`): criteria 360개 가운데 352개, story 124개 가운데 117개가 통과했다(s045 는 criteria 의 날짜가 맞지 않아 criteria 가 없다). 실패 8개의 원인(`20261204-025814-triage`)은 criterion 5(s022·s075 는 바꾸는 요청을 답으로 채점, s031·s069·s115 는 Given 이 story 와 맞지 않음), agent 1(s017: 기록 표를 읽지 않음), 서버 쪽 코드 2(s011)다.
  - s011(운동 그림의 작은·중간 썸네일)은 앱을 만든 결함이라 사용자의 예외 규칙(2026-12-04 08:23, §평가 1a)대로 1–3단계에서 고쳤다: 썸네일을 만드는 SQL 함수 `wger_image_thumbnail` 은 PL/Python 이 없는 이 PostgreSQL 에서 JPEG 를 해독하지 못해 NULL 을 돌려줬다. 개발자 자리의 검토 의견(`step1/20261204-080642-add`)으로 1단계(`20261204-080643-answer`)가 썸네일을 서버 쪽 함수 `make_exercise_thumbnails` 로 옮기고 column `thumbnail_error` 와 트리거 T2(그림 파일이 바뀌면 썸네일을 비움)를 더했으며, 2단계(`20261204-080825-all`)는 상태 규칙 194개를 모두 통과했다(예시 345개). 몸통(Pillow)은 casablanca 의 Python 에서 2400×1600 JPEG 를 100×67·400×267 로 줄이고 1×1 PNG 는 그대로 돌려준다. 이 앱이 조건 2 로 얼린 3단계는 `step3/20261204-080958-deploy` 이고, 4단계는 다시 돌리지 않았다. criterion 탓 다섯 story 의 criteria 는 다시 썼지만(`step4/20261204-080643-criteria`) 시험하지 않았다.
  - 부모의 점검 요청대로, 사용자가 row 를 더할 때 앱이 채워야 할 column 이 비는지 봤다: state spec 이 app 이 채운다고 적은 column 가운데 기본값·identity·Owner·트리거 어느 것도 채우지 않는 것은 export 의 결과 column 셋(만들기 전에는 NULL 이 맞음)뿐이고, 처음 state 의 빈 사본에서 사람의 interface 로 여섯 표에 row 를 더해 id·user_id·creation_date·language_id·requested_at·status 가 채워지는 것을 확인했다.
- **처음 state** (`$STORY_SUCCESS_OUT/wger/c2/`): 사실 row 360개 가운데 192개는 자리가 없어, 1개는 넣을 것이 없어 건너뛰었다(조건 3 은 100개, 옛 조건 2 는 258개). 넣는 코드는 세 번째 시도에서 문제 0 개였고, 썸네일을 고친 spec 위에서 같은 코드를 다시 돌려(`insert --rerun`, 시도 4) 다시 문제 0 개였다. 시계는 2026-10-19 09:30 PT, 얼린 앱은 `start.json` 과 `frozen/manifest.json` 이 갖는다. 사실의 운동 그림 14개는 파일이 없어(조건 3 도 0 바이트) 썸네일이 없다.
- **확인 SELECT** (`--tables c2n`): 요청 225개 가운데 224개가 줄을 받았다: 확인 SELECT 60개, 자리 없음 55개(그 가운데 손 판정 6), 나머지는 묻는 요청과 바깥 요청이다. 두 호출이 끝 상태를 다르게 가른 10개는 조건 3·옛 조건 2 의 원칙으로 손 라벨을 달았고(`checks.c2n/decisions.jsonl`), relabel 에서 확인 SELECT 가 모두 그 라벨대로 갈랐다. 손으로 "자리 없음"을 준 6개는 넣기가 그 사실을 자리 없음으로 건너뛴 넷(U1-039 두 번째 독일어 번역, U1-044 그림 파일, U1-112 권한 없는 사용자의 저작자 변경, U1-118 운동의 다른 이름)과, 자리가 없다는 답 SQL 호출의 판정(U1-117 운동의 다른 이름), 넣은 값이 사실과 다른 하나(U1-224: 5주차 다섯 세션 가운데 2026-09-29 의 볼륨이 사실의 3,620 kg 대신 3,905 kg 이라 주 합계가 13,440 kg 이 아니라 13,725 kg)다. 다시 써도 끝 상태를 잘못 가른 무게 상한 셋(U1-199·U1-200·U1-202: 같은 표의 다른 운동에 규칙을 더한 끝 상태를 잡지 못함)은 따로 치워(`checks.c2n.caps1`) 한 번 더 썼고, 이번에는 셋 다 확인 SELECT 를 얻었다. 줄을 받지 못한 U1-017 은 묻는 요청이라 답으로 채점되고, 기대 답 3 은 처음 state 에서 나온다(9-29 넷째 세트 4회와 10-13 두 세트; 답 SQL 은 계획이 세 세트라 넷째 세트에 저장된 목표가 없어 2 를 냈다).
- **바깥 서비스**: 처음에 `outside.py wger write` 를 돌려, 등록 뒤 excluded 로 빠진 U1-266–U1-269 의 줄이 조건 1·3 의 `outside_expected.jsonl` 과 `standin/values.json` 에서 사라졌다. 그 넷만 excluded 를 푼 요청 묶음으로 임시 폴더에서 다시 써 등록된 해시를 그대로 되살렸고(values `f2c6…`, outside_expected `a22f…`), 조건 2 도 같은 파일을 쓴다(이 앱의 state 가 바깥 서비스의 데이터를 갖지 않아 조건 3 과 줄이 같다). 부모 대화가 그 뒤 `write --cond c2` 를 더했다.
- **사전 등록**: 옛 manifest 는 `inputs/prereg.wger.c2ported.json` 으로 두고 새 `inputs/prereg.wger.json` 을 썼다(커밋 `a173ae73`, `check` 통과). 조건 1·3 과 공유 파일 104개 가운데 60개는 옛 manifest 와, 14개는 `inputs/prereg.wger.amend.json` 의 해시와 같다. 다른 것은 조건 2 의 앱 파일(옛 2.0 → 새 c2n), 조건 1·3 의 `checks.jsonl`(2026-12-02 01:06·01:28 에 150개 밖 요청을 다시 쓴 판으로, 옛 manifest 와 amendment 의 해시와 다르다; 오늘 바뀌지 않음), 그리고 공유 코드 셋(`outside.py`·`story_grade.py`·`state_runner.py`: 조건 2 배관, `--cond`, 기기 대역)이다.
- **실행**: tag `c2n-wger`, 조건 2 만, serve 4개. 첫 실행(b200 job 636–639, 2026-12-04 09:47–10:59)은 GPU 하나에 24개씩 동시 96개가 wger 1.0 의 PostgreSQL(최대 연결 100)에 몰려, 225개 가운데 184개의 실행에서 statement 가 `remaining connection slots are reserved for superuser` 로 실패했다(그 기록으로 낸 채점 `runs/wger-c2-20261204/` 는 98/225 이고 쓰지 않는다). 실행 하나가 연결을 2.5개쯤 쓰므로(실행 11개에 연결 27개를 잼), 그 184개의 기록을 `runs/c2n-wger/wger/c2/.connerr-records/` 로 옮기고 같은 tag 를 `--runs-per-gpu 6`(동시 24개, job 645–648)으로 다시 돌렸다(11:13–12:35). 지금 225개의 기록 가운데 이 오류를 맞은 것은 없다. 오류를 맞지 않은 41개는 첫 실행의 기록 그대로다.
- **채점** (`$STORY_SUCCESS_OUT/runs/wger-c2-20261204b/`): 225개 중 139개 성공(코드만으로 153개; 두 선택지 질문의 짐작 확인에서 29개 중 4개, 자리를 거쳤는지의 확인에서 152개 중 13개, 더 바꾼 실행의 판정에서 3개 중 1개가 떨어짐). 실패 86개의 원인은 자리 없음 60, agent 가 짠 연산의 잘못 22, 잘못 읽음 3, 판정 갈림 1 이다.
- **Figure 7 의 story 204개로 센 수** (`inputs/shared_stories.json`; 조건 1·3 과 옛 조건 2 는 `runs/wger-c{1,2,3}-20261202/grades.jsonl` 로 다시 세어 위 2026-12-03 표의 45 / 50 / 148 과 같다):

| 조건 | 해낸 story | 비율 |
|---|---|---|
| 조건 1 (API) | 45 | 22.1% |
| 옛 조건 2 (2.0 을 옮긴 앱) | 50 | 24.5% |
| 새 조건 2 (빨간 선 state 의 앱) | 128 | 62.7% |
| 조건 3 (무작위 순서로 넓힌 앱) | 148 | 72.5% |

  새 조건 2 는 조건 1 이 해낸 45개 가운데 7개를 놓치고 90개를 더 해냈다. 조건 3 과는 109개를 함께 해냈고, 조건 3 만 해낸 것이 39개, 새 조건 2 만 해낸 것이 19개다. 코드만으로 센 수는 69 / 71 / 142 / 155 다.
