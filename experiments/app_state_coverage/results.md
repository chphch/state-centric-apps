# 실제 앱의 agent 함수 — 결과

> 대상·판정 기준·절차는 `README.md` 가 갖는다. 수치의 원본은 `final.tsv`·`results.json`(호출 중에 일어나는 일), `state_split/adjudicated.tsv`(app state 경계), `play_category.tsv` 와 `aggregate_category.py`(Google Play 범주), `play_store_check.tsv`(기록 앱의 Play 등록 범주)다.

## 호출 중에 일어나는 일로 나눈 결과

함수 590개 중 23개는 N 이라 세지 않았고, 남은 567개(앱 68개)를 센다. 함수가 하나도 남지 않은 앱 8개는 서비스를 선언하지 않았거나(TrueHub·al-azan-compose·GloveBox·LittleNoteKotlin), AppFunction 서비스가 아니거나(caravella), 껍데기 서비스이거나(DuoHire-Android), 켜지지 않거나(InferrLM), 받은 값을 되돌려줄 뿐이다(FaceFrame).

- **R·W(저장된 row 를 읽고 바꾸기만 함)는 567개 중 304개, 54% 다.** R 이 174개, W 가 130개다. 나머지는 E 95개(17%)·U 90개(16%)·X 65개(11%)·C 13개(2%)다. U 의 59개는 게시판 앱 futacha 하나에서 나왔다: 어느 함수든 부르면 앱 화면을 띄운다.
- **사용자의 기록을 모아 두는 앱(records) 39개에서는 함수 279개 중 230개, 82% 가 R·W 다.** 이 39개 중 23개는 함수의 80% 이상이 R·W 다.

| 앱 종류 | 앱 | 함수 | R·W 비율 | R·W 가 80% 이상인 앱 |
|---|---|---|---|---|
| records | 39 | 279 | 82% | 23 |
| device | 14 | 93 | 24% | 0 |
| playback | 3 | 44 | 14% | 0 |
| comms | 4 | 96 | 14% | 0 |
| outside | 6 | 26 | 77% | 4 |
| other | 2 | 29 | 45% | 0 |
| 전체 | 68 | 567 | 54% | 27 |

- 앱 하나를 하나로 치면 68개 중 44개가 함수의 절반 이상이 R·W 이고, 앱별 비율의 평균은 58% 다.
- outside 앱이 77% 인 것은 바깥 정보를 앱 개발자의 서버나 자기 캐시에서 읽기 때문이다(판정 규칙 5·9).
- R·W 가운데 66개는 앱이 나중에 스스로 하는 일이 따르고(`side_effect=yes`), 7개는 다른 앱의 기록을 읽거나 쓴다(`cross_app=yes`).

**판정이 얼마나 갈렸나** (`agreement.json`; 둘로 묶은 값은 `run.py` 의 `repro-check` 가 셈한다): 두 갈래는 590개 중 550개(93.2%)에서 같은 기호를 붙였다(Cohen's kappa 0.917). 기호를 R·W, N, 나머지 셋으로 묶으면 93.4%(kappa 0.882)이고, N 을 나머지에 넣어 R·W 인지 아닌지 둘로 묶으면 590개에서 94.4%(kappa 0.888), 센 567개에서 94.2%(kappa 0.884)다. 갈린 40개 중 28개는 서비스는 등록했지만 메타데이터가 어긋난 세 앱(reminder-kotlin 21·Arshiam 5·Remindly 2)을 셀지였고, 규칙 7 대로 셌다. 세 번째 판정은 갈린 40개와, 두 갈래가 모두 N 을 붙였지만 개발자 플래그로 켜지는 logdate-mobile 3개, 앱 종류가 갈린 2개를 코드로 다시 봤다 (`recheck.tsv` → `adjudicated.tsv`). A3 은 판정 도중 README 에 더해진 규칙 7–9 를 보고 따랐다(7행).

**결과가 기준에 얼마나 기대나**: 갈래 하나만 써도 R·W 는 54%(A)·53%(B)다. 메타데이터가 어긋난 세 앱과 플래그로만 켜지는 logdate-mobile 을 빼도 전체 52%, records 83% 다.

## app state 경계로 다시 나눈 결과

- **일치도**: 두 갈래가 따로 판정한 E·X 160개 중 158개(98.8%)가 같았고 Cohen's kappa 는 0.98 이다. 갈린 둘(Soundscape 의 nextWaypoint·previousWaypoint)은 경로 지점을 옮긴 뒤 그 지점을 한 번 말하므로 지시의 규칙대로 OUT 으로 정했다.
- **결과** (`state_split/aggregate_state.py`): 저장된 row 만 건드리는 함수 304개(54%)에 앱 runtime state 만 건드리는 함수 52개를 더하면 567개 중 356개, 63% 다. OS·기기 state 34개까지 더하면 69% 다. records 앱 85%, device 앱 46%(OS 까지 80%), playback 앱 57% 다.
- **`follows` 읽기**: 지시대로 OUT 인 함수 가운데 재생 앱이 소리 파일을 다른 서버(everyayah.com, 팟캐스트 호스트, Audiobookshelf)에서 받아 흘려보내는 함수 11개와 경로 지점을 옮긴 뒤 안내를 말하는 2개, 모두 13개를 AR 로 세면 전체 65%(OS 까지 71%), playback 82% 다. runtime state 로 센 함수는 모두 65개다.
- **앱 종류별** (`follows` 읽기, `python3 state_split/aggregate_state.py` 의 `== follows` 부분):

| 앱 종류 | 앱 | 함수 | 저장된 state 만 | runtime state 까지 |
|---|---|---|---|---|
| records | 39 | 279 | 82% | 85% |
| playback | 3 | 44 | 14% | 82% |
| outside | 6 | 26 | 77% | 77% |
| other | 2 | 29 | 45% | 62% |
| device | 14 | 93 | 24% | 46% |
| comms | 4 | 96 | 14% | 16% |
| 전체 | 68 | 567 | 54% | 65% |

comms 가 낮은 것은 게시판 앱 futacha 의 함수 59개가 모두 앱 화면만 띄우는 U 이기 때문이다. 나머지 세 앱(amethyst·Meshtastic-Android·meshcore-mobile)은 37개 중 15개다. device 의 남은 몫은 대부분 OS·기기 state(손전등·화면 설정 등)이고, 앱 자신의 VPN 연결처럼 앱이 띄운 것은 runtime state 로 셌다.

## Google Play 범주로 나눈 결과

`python3 aggregate_category.py` 의 출력이다.

| 범주 | 앱 | 함수 | state 만 | external tool | special function | screen |
|---|---|---|---|---|---|---|
| Productivity | 18 | 132 | 84.8% | 6.1% | 3.0% | 6.1% |
| Tools | 13 | 99 | 54.5% | 39.4% | 3.0% | 3.0% |
| Social | 2 | 81 | 3.7% | 23.5% | 0.0% | 72.8% |
| Finance | 7 | 81 | 90.1% | 0.0% | 3.7% | 6.2% |
| Music & Audio | 2 | 31 | 74.2% | 12.9% | 0.0% | 12.9% |
| Maps & Navigation | 4 | 23 | 47.8% | 39.1% | 0.0% | 13.0% |
| Education | 3 | 18 | 94.4% | 0.0% | 5.6% | 0.0% |
| Books & Reference | 2 | 17 | 88.2% | 5.9% | 0.0% | 5.9% |
| Health & Fitness | 3 | 16 | 81.2% | 0.0% | 6.2% | 12.5% |
| Communication | 2 | 15 | 80.0% | 20.0% | 0.0% | 0.0% |
| Food & Drink | 3 | 14 | 92.9% | 0.0% | 7.1% | 0.0% |
| Personalization | 2 | 12 | 41.7% | 16.7% | 0.0% | 41.7% |
| Entertainment | 1 | 7 | 14.3% | 85.7% | 0.0% | 0.0% |
| Lifestyle | 2 | 6 | 83.3% | 16.7% | 0.0% | 0.0% |
| Shopping | 1 | 6 | 50.0% | 50.0% | 0.0% | 0.0% |
| Travel & Local | 1 | 4 | 100.0% | 0.0% | 0.0% | 0.0% |
| Weather | 1 | 3 | 100.0% | 0.0% | 0.0% | 0.0% |
| Business | 1 | 2 | 100.0% | 0.0% | 0.0% | 0.0% |
| productivity·finance·education·health & fitness | 31 | 247 | 87.0% | 3.2% | 3.6% | 6.1% |
| 전체 | 68 | 567 | 65.1% | 16.8% | 2.3% | 15.9% |

external tool 95개 중 34개는 운영체제·기기, 61개는 다른 서비스·사람에 닿는다. screen 90개 중 59개는 게시판 앱 futacha 하나에서 나왔다. state 만인 369개 중 174개는 읽기(R)이고, 195개는 앱을 바꾼다: 저장된 state 에 쓰기(W) 130개, runtime state 를 바꾸기 65개. 범주마다 앱이 1–3개인 곳이 많아, 논문은 앱이 많은 범주를 묶은 수와 전체 수를 쓴다.

## Google Play 등록 범주와 맞대기

손으로 붙인 범주를 기록 앱 42개(`final.tsv` 의 `app_kind` 가 records)의 Play 스토어 등록 범주와 맞댔다 (2026-11-02, `play_store_check.tsv`; 방법은 §재현). 42개 가운데 13개만 Play 에 있고, 29개는 어느 나라에서도 Play 에 없다(그 가운데 둘은 같은 application id 를 다른 개발자의 앱이 쓴다). Play 에 있는 13개 가운데 8개는 붙인 범주와 같고, 다섯은 다르다: FlinkLog(운동 기록) Health & Fitness → Sports, BirthdayBuddy Productivity → Lifestyle, habit-diary Lifestyle → Productivity, Cestou Shopping → Tools, 범주를 붙이지 않았던 caravella → Finance. Play 의 범주는 개발자가 고른다.

| 범주 | 붙인 범주 | Play 에 있는 13개의 등록 범주 | Play 에 있으면 등록 범주, 없으면 붙인 범주 |
|---|---|---|---|
| Productivity | 17 | 6 | 17 |
| Finance | 7 | 2 | 8 |
| Health & Fitness | 3 | 1 | 2 |
| Education | 2 | 1 | 2 |
| Lifestyle | 2 | 1 | 2 |
| Food & Drink | 2 | 0 | 2 |
| Sports | 0 | 1 | 1 |
| Tools | 0 | 1 | 1 |
| 그 밖의 범주 | 각 1 이하 | 0 | 각 1 이하 |
| 붙이지 않음 | 3 | — | 2 |

Productivity 와 Finance 는 어느 셈으로도 첫째와 둘째다. Health & Fitness 는 붙인 범주로는 셋째(3, 나머지는 2 이하)이고, 등록 범주를 섞어 세면 Education·Lifestyle·Food & Drink 와 2 로 비긴다. Play 에 있는 13개만 세면 Productivity·Finance 밖은 모두 1 이하다.

## 목적 기준으로 다시 판정한 결과

화면(U) 90개와 앱의 계산(C) 13개를 "agent 가 그 함수의 목적을 앱의 state 로(계산은 스스로) 이룰 수 있나"로 다시 판정한 결과다 (`purpose_split/adjudicated.tsv`).

- **일치도**: 두 갈래는 103개 중 96개(93.2%)에 같은 기호를 붙였다(Cohen's kappa 0.891). cover 하는지(S·A)와 아닌지로만 보면 같은 96개, kappa 0.859 다.
- **갈린 7개의 판정**: kairos `getDailyBriefing` 은 A(시스템 달력, 곧 다른 앱이 기기에 저장한 기록을 읽어 요약하므로, 원래 판정의 규칙 4 대로 state 다). futacha 의 설정 메뉴 둘(`open_catalog_settings`·`open_thread_settings`)은 H(다른 동작을 고르는 메뉴일 뿐 state 결과가 없고, 둘이 맞으면 먼 쪽). futacha 의 낭독 시작·다음·이전 셋은 S(agent 는 낭독 위치를 쓰고 앱이 그것을 따르며 게시글을 읽는다 — 재생 스트리밍과 같은 `follows` 읽기, @user 2026-10-19). audio-reader `runMagpieRequest` 는 X(새 프로그램 찾기처럼 바깥 서비스가 있어야 하는 요청이 섞여 있어 먼 쪽).
- **두 갈래가 같았지만 바꾼 1개**: BirthdayBuddy `addBirthdayToContact` 는 두 갈래 모두 지시의 규칙 3(시스템 주소록은 밖)대로 X 를 붙였지만, 원래 판정의 규칙 4 는 다른 앱이 저장한 기록을 state 로 센다. 판정 사이에서 기준이 같아야 하므로 S 로 정했다.
- **기호**: 103개 중 S 52 · A 11 · X 34 · H 4 · K 2. U 90개는 S 52 · X 34 · H 4, C 13개는 A 11 · K 2 가 됐다. futacha 의 59개 중 31개는 앱의 설정·기록·목록처럼 앱의 state 이고(S), 26개는 게시판의 글을 보이거나 받거나 올리는 것(X), 2개는 다른 동작을 고르는 메뉴(H)다.
- **cover 비율** (`python3 purpose_split/aggregate_purpose.py`): 전체 567개 중 432개, 76.2% 를 agent 가 앱의 state 로 이룰 수 있다 — 읽기 174 · 쓰기 130 · runtime state 바꾸기 65 · 화면을 거치던 것 52 · agent 가 계산하는 것 11. 앱을 바꾸는 함수(쓰기와 runtime)만 195개, 전체의 34.4% 다. 밖에 남는 것은 external tool 129개(22.8%: 운영체제·기기 34, 다른 서비스·사람 61, 화면이 바깥 내용·다른 앱·시스템 화면을 여는 것 34), 앱만의 계산 2개(0.4%), 화면 자체 4개(0.7%)다.
- **GUI 의 state 를 state schema 에 둘 때** (@user 2026-11-18, dataact `REQUIREMENTS.md` §목표): 화면 자체 4개는 앱 자기 화면을 띄우거나 닫기만 한다(magicdesk `startDesktop`·`closeDesktop`, futacha `open_catalog_settings`·`open_thread_settings`). 열린 화면이 state schema 의 runtime state 이면 이 넷은 그 state 를 쓰는 일이 되므로, 논문 §3.1 은 agent 가 state 로 못 하는 함수를 131개(external tool 129 + 앱만의 계산 2)로 쓰고 넷을 따로 적는다. 판정은 다시 하지 않았다: 넷의 기호(H)는 그대로이고, state 의 범위만 넓혔다.

| 범주 | 앱 | 함수 | cover | external tool | 앱만의 계산 | 화면 자체 |
|---|---|---|---|---|---|---|
| Productivity | 18 | 132 | 93.2% | 9 | 0 | 0 |
| Tools | 13 | 99 | 56.6% | 41 | 2 | 0 |
| Social | 2 | 81 | 42.0% | 45 | 0 | 2 |
| Finance | 7 | 81 | 100.0% | 0 | 0 | 0 |
| Music & Audio | 2 | 31 | 83.9% | 5 | 0 | 0 |
| Maps & Navigation | 4 | 23 | 56.5% | 10 | 0 | 0 |
| Education | 3 | 18 | 100.0% | 0 | 0 | 0 |
| Books & Reference | 2 | 17 | 88.2% | 2 | 0 | 0 |
| Health & Fitness | 3 | 16 | 100.0% | 0 | 0 | 0 |
| Communication | 2 | 15 | 80.0% | 3 | 0 | 0 |
| Food & Drink | 3 | 14 | 100.0% | 0 | 0 | 0 |
| Personalization | 2 | 12 | 50.0% | 4 | 0 | 2 |
| Entertainment | 1 | 7 | 14.3% | 6 | 0 | 0 |
| Lifestyle | 2 | 6 | 83.3% | 1 | 0 | 0 |
| Shopping | 1 | 6 | 50.0% | 3 | 0 | 0 |
| Travel & Local | 1 | 4 | 100.0% | 0 | 0 | 0 |
| Weather | 1 | 3 | 100.0% | 0 | 0 | 0 |
| Business | 1 | 2 | 100.0% | 0 | 0 | 0 |
| productivity·finance·education·health & fitness | 31 | 247 | 96.4% | 9 | 0 | 0 |
| 전체 | 68 | 567 | 76.2% | 129 | 2 | 4 |

(external tool·앱만의 계산·화면 자체는 함수 개수다.)

## 한계

- 표본은 GitHub 에서 AppFunctions 를 찾은 오픈소스 앱이라 작은 개인 앱이 많고, 사용자의 기록을 모아 두는 앱이 절반을 넘는다(68개 중 39개). 은행·게임·카메라 앱과 큰 상용 앱은 없다.
- 판정은 LLM subagent 가 코드를 읽고 했고, 사람이 행마다 확인하지 않았다. 일치도와 세 번째 판정이 그 몫을 한다.
- 함수 하나를 하나로 센다. 함수가 많은 앱(futacha 59개, MoneyTalk 45개)이 전체 비율을 크게 움직인다. 앱별 평균(58%)을 같이 적은 까닭이다.
- Google Play 범주는 Claude 세션(`57c22fbf`)이 조사의 앱 설명을 보고 손으로 한 번 붙였고 따로 판정하지 않았다. 기록 앱 42개 가운데 29개는 Play 에 없어 그 범주는 Play 의 범주 이름으로 앱의 쓰임을 적은 것이고, Play 에 있는 13개 가운데 5개는 등록 범주와 다르다 (§Google Play 등록 범주와 맞대기).
- 목적 기준 판정은 화면 확인을 agent 가 대신한다고 본다: 앱이 화면에서 확인받던 쓰기(초안 저장, 앱 안의 돈 옮기기)도 agent 가 사용자의 요청만으로 쓴다. 앱이 그 확인을 안전 장치로 두었다면 그 몫만큼 cover 를 높게 센 것이다.

## 재현

보고하는 수는 아래 저장한 파일에서 `run.py` 의 `repro-check` 가 다시 낸다. LLM 이 한 판정은 다시 돌리면 달라지므로 저장한 판정이 출발점이다.

- **저장한 파일**: `corpus.tsv`·`functions.tsv`, `passes/` 의 여섯, `recheck.tsv`·`adjudicated.tsv`, `state_split/` 과 `purpose_split/` 의 지시·두 갈래·정한 판정, `play_category.tsv`, `prompts/` 의 지시문 열과 README 두 버전, 모두 31개다(`run.py` 의 `FROZEN`). 파일마다 sha256 과 경로를 한 줄로 이은 글의 sha256 은 `0f1a4773a3f793acdf03e13a41fde2ca8a1f16b36ffcf596c7c748476692c77b` 이다.
- **표본의 출처**: 2026-10-13 조사의 앱 표 `experiments/motivation/survey/agent_api_apps/appfunctions_apps.tsv` (dataact 커밋 `f0840e7`, 지금 트리에는 없다). 조사는 GitHub 코드 검색(manifest 의 AppFunctionService, Gradle 의 androidx.appfunctions, `@AppFunction`·`@AppFunctionDeclaration`)과 이슈·PR 검색으로 저장소를 찾고 AOSP·SDK·문서·데모를 뺐다. 색인에서 빠진 저장소가 있어 76개는 최소치다 (그 커밋의 조사 README). 76개 모두 AppFunctions 를 2025-11 과 2026-10 사이에 처음 들였다 (그 표의 `first_appfunctions_commit`). `corpus.tsv`·`functions.tsv` 는 그 표의 앱과 함수를 그 순서대로 옮긴 것이다.
- **판정한 LLM**: 모두 Claude Code 의 general-purpose subagent 이고, 모델은 claude-opus-5-5, effort 는 max 다(대화 기록의 응답마다 적혀 있다). Claude Code 버전은 첫 판정 2.1.299, app state 경계 2.1.302, 목적 판정 2.1.307 이다. 첫 판정의 subagent 는 시간 제한 없이 23–34분씩 걸렸다.
- **원시 기록**: 프롬프트와 판정 과정 전체는 세션 대화 기록 `~/.claude/projects/-Users-chphch-Projects-research-radar-main-ideas-dataact/<세션>.jsonl` 과 그 `subagents/` 에만 남았고, 이 기록은 따로 보관하지 않는다(사용자 결정, 2026-11-03). Claude Code 가 마지막으로 쓴 지 30일 지난 대화 기록을 지우므로, 시험 분류와 첫 판정, 세 번째 판정의 세션 `207edeba` 는 2026-11-16, app state 경계의 `cf9c6f2f` 는 11-19, Google Play 범주와 목적 판정의 `57c22fbf` 는 11-22 무렵 사라진다. 시험 분류와 첫 판정 갈래들, 세 번째 판정의 프롬프트와 그때 읽은 README 두 버전은 이 기록에서 그대로 옮겨 `prompts/` 에 옮겨 두었다. 단계마다 agent 가 읽은 프롬프트·지시·README 버전(두 다시 판정이 읽은 지시와 README 는 커밋)과, 프롬프트에 적힌 경로가 지금 어디 있는지는 `run.py` 가 갖는다.
- **저장소 사본**: 첫 판정은 조사 세션(`d154bf94`)이 받아 둔 사본을 읽었다. blob 없이 받고 Kotlin·Java·Gradle·TOML·XML·SQLDelight·README·마크다운 파일만 꺼낸 사본이고, 앱마다 그 HEAD 가 `corpus.tsv` 의 commit 이다. Dart·TypeScript·JavaScript 파일이 없어, 로직이 그쪽에 있는 앱 셋(heart-of-yours 는 Flutter, Arshiam·harvestschools 는 Capacitor)의 함수 24개는 Kotlin·Java 쪽 연결 코드로 판정했다. heart-of-yours 의 Dart 는 갈래 B2 와 세 번째 판정이 GitHub 에서 commit `31bbe981` 로 받아 읽었고, A1·A3 은 N 을 정하려고 Google Maven 에서 androidx 라이브러리를 받았다. app state 경계는 세션 `cf9c6f2f` 가 같은 commit 으로 다시 받은 사본(tasks__tasks 는 같은 commit 의 로컬 사본)을, 목적 판정은 GitHub 에서 그 commit 의 파일을 받아 읽었다. 목적 판정의 갈래 A 는 commit 에 묶이지 않은 GitHub 코드 검색도 여섯 번 했다. 사본은 모두 세션의 scratchpad 에 있었고 지금은 없다.
- **첫 판정의 지시**: 갈래 subagent 는 README §판정(그때는 규칙 1–6)과 앱 종류 표를 판정 규칙의 원본으로 받고, 맡을 앱(A 는 행 번호 1–26·27–52·53–76, B 는 행 번호를 3으로 나눈 나머지 1·2·0), 출력 열(기호, `side_effect`, `cross_app`, 앱 종류, 확신, 근거 `파일:줄`, 이유), 사본은 읽기만 할 것, 다른 분류를 찾지 말 것을 받았다. "논문에 쓸 두 갈래 가운데 하나" 라는 것 말고 기대하는 수는 받지 않았지만, 그들이 읽은 README 첫머리는 이 결과를 논문의 한 문장이 쓴다고 적었다.
- **규칙 7–9**: 먼저 끝난 갈래 B2·B3 이 보고한 자리(실행 중에 켜지는 `isEnabled = false` 함수, 메타데이터가 빠지거나 어긋난 서비스, 승인을 기다리는 초안, 바깥 데이터의 사본만 읽는 함수)를 보고 세션이 2026-10-17 09:53 에 더했다. 그때 A1·A2·A3·B1 이 돌고 있었고, A3 만 바뀐 README 를 다시 읽어 일곱을 고쳤다: runMagpieRequest U, removeFromWatchlist X, importReceiptForReview U, createReviewDraft U, proposeFoodWorkspaceActions C, createReminder C, searchCaptures R. 세 번째 판정의 프롬프트에는 넓힌 규칙 7(색인되지 않을 수 있어도, 꺼진 채 숨은 개발자 플래그로 켜져도 센다)과 "저장된 데이터의 셈(개수·합계·평균·최대최소·비율·순위)은 R" 을 적었다.
- **판정 지시의 예**: agent 들이 읽은 README §판정 은 기호마다 표본의 함수를 예로 든다. 두 다시 판정이 읽은 버전의 예는 Shelfly.ping N, calino-android.draftEvent U, Soundscape-Android.startRoute U, tasks.listTasks R, tasks.completeTasks W, essentials.toggleFlashlight E, DepartureBoard-Android.getLiveDepartures X, ChronosFlow.reflowRemainingDay C 이고 모두 최종 기호와 같다. 첫 판정의 갈래들이 읽은 버전의 X 예는 your-local-weather.getCurrentWeather 였고(두 갈래 모두 R), C 예는 al-azan-compose 의 getPrayerTimes 였다(최종 N).
- **손 결정**: 사람은 함수마다 보지 않았다. 아래는 subagent 들을 돌린 세션이 갈래들의 이유를 읽고 정했고, 코드는 다시 열지 않았다.
  - 첫 판정에서 다시 볼 함수: 갈린 40개와 앱 종류 둘 말고, 두 갈래가 모두 N 을 붙인 26개 가운데 규칙 7 로 세는 logdate-mobile 의 셋을 세 번째 판정에 보냈다. 같게 붙인 함수 가운데 초안(규칙 8)·사본(규칙 9)에 걸리는 것은 따로 고르지 않았다. 세 번째 판정은 subagent 가 했고 세션은 고치지 않았다. 갈린 40개 가운데 magicdesk 의 getAndroidActivityResult 는 어느 갈래와도 다른 E 로 정해졌다.
  - app state 경계: 갈린 둘은 지시의 규칙(한 번 말하고 끝나는 안내는 OUT)으로 정했다. `follows` 읽기의 13개는 OUT 의 이유를 낱말로 걸러 본 목록에서 골랐고, 다른 서버에서 내려받기, Soundscape 의 따로 하는 안내 여섯, Tasks.org 의 동기화 목록 쓰기 같은 OUT 은 그대로 두었다. 이 읽기는 갈래 A 가 "다른 서버에서 받아 재생은 OUT" 으로 묶어 보고한 것을 보고 세션이 제안했고, 사용자는 두 읽기의 전체 몫(63%, 65%)을 함께 본 뒤 65% 쪽을 골랐다(2026-10-19, 선택지 "65% (재생 스트리밍을 runtime 으로)로 넣기 (추천)"). 선택지를 낸 글은 두 수 모두 OS 상태를 넣지 않았다고, OS 는 앱의 state 가 아니기 때문이라고 적었다. 그래서 OS 를 세지 않는 것은 사용자가 고른 수에 들어 있었고, 사용자는 2026-11-01 에 이것을 따로 확인했다.
  - Google Play 범주: `corpus.tsv` 의 앱 설명(`category`), 앱 종류, 함수 수를 보고 한 번에 붙였고 Play 스토어 페이지는 열지 않았다. 기록 앱의 등록 범주는 2026-11-02 에 general-purpose subagent(claude-opus-5-5)가 찾았다: 앱마다 `corpus.tsv` 의 커밋에서 build 파일의 application id 를 읽고, `https://play.google.com/store/apps/details?id=<id>&hl=en&gl=US` 의 그 앱의 범주(구조화된 데이터, 보이는 범주 칩, 페이지에 담긴 데이터가 모두 같았다)를 적었으며, 없는 id 는 열여섯 나라에서 404 를 보고 README·웹사이트·이름 검색으로 다른 id 가 없는지 본 뒤 Play 에 없다고 적었다. 세 줄은 그 subagent 가 브라우저로, 두 줄(FlinkLog 의 SPORTS, ylih 의 404)은 세션이 curl 로 다시 봤다. 판단이 갈릴 만한 자리는 Quran 낭독 앱(Books & Reference), 할 일·메모를 띄우는 런처(Personalization), 습관 일기(Lifestyle), 헤드폰 사용 시간 기록(Health & Fitness)이다. 사용자가 숫자 문단의 범주로 productivity·finance·education 을 예로 들었고, 세션이 범주별 몫을 출력한 33초 뒤 health & fitness 를 넷째로 더했다(까닭은 적지 않았다). 그때 health & fitness 의 state 몫(81.2%)은 food & drink(92.9%)·books & reference(88.2%)보다 낮았다. 앞의 세 범주만 묶으면 state 몫은 87.4%, 목적 기준의 cover 는 96.1% 이고, 넷을 묶으면 87.0%, 96.4% 다.
  - 목적 판정: 갈린 일곱과 바꾼 하나(§목적 기준으로 다시 판정한 결과)는 두 갈래의 이유를 읽고 정했고, futacha 의 낭독 셋에는 `follows` 읽기를 넓혀 썼다. 기준과 기호는 세션이 썼고, 갈래들은 사용자가 그것을 보기 전에 돌았으며, 사용자는 그 수로 쓴 논문 문단을 받아들였다.
- **시험 분류**: 2026-10-16 에 함수 설명(약 70자)·저장 방식·분야만 보고 나눈 시험 분류는 결과에 쓰지 않는다.
