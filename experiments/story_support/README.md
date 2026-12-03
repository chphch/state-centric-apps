# user story 와 app state 의 관계 — story–state 행렬

> 이 실험의 설계다. 가설 2 를 대신한다 (@user 2026-11-13). 실험 원칙은 `../../REQUIREMENTS.md` §평가, 단계와 명령은 `run.py`(과 `scripts/` 의 머리말), 잰 수와 재현 확인은 `results.md` 가 갖는다.

## 한눈에

- 앱마다 표 하나를 그린다 (@user 2026-11-13). 행은 user story, 열은 최종 버전의 app state, 셀은 그 story 를 수행하는 데 필요한 app state 에 표시한다.
- 개발자 agent 가 앱을 고치거나 확장하는 일은 하지 않는다 (@user 2026-11-13).
- 아래 §지원되는 story 의 궤적 이 논문 §2.2 의 그림(여덟 앱 모두)과 숫자 문단이 된다 (@user 2026-11-15, `../../REQUIREMENTS.md` §논문 서술). 앱마다의 그림은 `scripts/plot_api_set.py` 가 `trajectory.json` 으로 만든다: 가로축은 구현한 story 의 몫, 세로축은 지원되는 story 의 몫이고, 주된 선은 ExoApp 의 가장 이른 순서·가장 늦은 순서·무작위 순서(중앙값과 95% 띠) 셋, 함께 그리는 선은 ExoApp 을 API 순서(story 를 API 로 처음 할 수 있게 된 순서, @user 2026-11-19)대로 확장하며 측정 릴리스마다 그 릴리스가 가진 state 를 더한 선(@user 2026-11-24)과 실제 API 선이다 (@user 2026-11-18). API 선은 (0, 0) 에서 시작해 마지막 측정 릴리스에서 모든 story 에 닿는다. 측정 릴리스에는 하나를 더한다(아래 측정 릴리스 더하기).
- 가장 중요한 수는 state 하나가 되게 하는 story 수의 평균이다 (@user 2026-11-13): story 의 표시(§feasible 한 trajectory 로 판정 의 표시)와, 자리 없는 story 가르기가 state 가 담는다고 가른 story 에 댄 항목마다 그 항목을 쓰는 story 의 수를 세어 평균한다. 그 수가 클수록 state 하나로 여러 story 가 되고, API 는 story 마다 함수가 따로 든다. 첫 버전에 있던 state 도 넣는다: 그 위의 story 는 state 가 이미 있었는데도 API 는 함수를 새로 짜야 했다. 표시는 S story 와 X story 모두의 것이고, 궤적에 들지 않는 story 의 표시도 센다 (agent 가 정함, 사용자 확인 전).
- 예 (할 일 앱을 가정해 지은 예):

| user story | 할 일의 제목 | 할 일의 마감일 | 할 일의 우선순위 | 태그 | 할 일에 단 태그 |
|---|---|---|---|---|---|
| 태그로 할 일을 묶어 보고 싶다 | ● | | | ● | ● |
| 할 일에 우선순위를 매기고 싶다 | ● | | ● | | |
| 이번 주 마감인 업무 태그 할 일을 우선순위 순으로 보고 싶다 | ● | ● | ● | ● | ● |

## 앱

§2.2 의 여덟 앱(`inputs/apps.json`: Tasks.org, Immich, Firefly III, wger, ListenBrainz, Joplin, Zotero, Grocy)이다. 앞선 버전 비교 실험이 예상 결과를 보지 않고 범주가 겹치지 않게 고른 기록 앱(태그가 붙은 릴리스가 3년 넘게 이어지고, 사용자의 기록을 저장하는 것이 주된 기능이며, 최신 버전이 외부 프로그램에 공개한 interface 가 있고, 데이터 모델과 interface 가 버전마다 저장소의 코드에 있는 앱) 가운데, API 로 연 기능이 앱 안의 기능에 비해 턱없이 적은 앱은 넣지 않는다: story 묶음이 마지막 측정 릴리스의 API 기능에서 나와, 그런 앱에서는 앱 기능의 작은 일부만 재게 된다 (`../../REQUIREMENTS.md` §평가). 이 실험이 자기 출력 밖에서 읽는 것(앱 목록, 측정 릴리스, 릴리스마다의 API 설명, ExoApp 으로 옮긴 state schema 와 minimal library)은 모두 `inputs/` 에 있고, 그것이 무엇이고 어떻게 만들어졌는지는 `inputs/README.md` 가 갖는다.

## 행: user story

- **기능 목록**: 마지막 측정 릴리스의 API 로 할 수 있는 기능이다 (@user 2026-11-18). 그래야 마지막 릴리스에서 API 도 story 묶음 전부를 지원해, 두 쪽이 같은 묶음에서 끝난다. 앱의 기능 가운데 API 가 끝내 열지 않은 것은 이 묶음에 들지 않는다.
  - 처음 들어온 릴리스: 마지막 측정 릴리스 API 의 operation 마다, 측정 릴리스를 하나씩 거슬러 앞 릴리스의 같은 operation 으로 잇는다. 이름이 같으면(경로 변수 이름은 보지 않는다) 바로 잇고, 다르면 operation 짝짓기 호출이 앞 릴리스의 operation 가운데 사용자에게 같은 일(같은 종류의 데이터에 같은 동작)을 하는 것을 고르거나 없다고 답한다. 경로·이름·API 버전이 바뀐 operation 이 마지막 릴리스에 새로 들어온 것처럼 잡히지 않게 하려는 것이다. 짝짓지 않은 짝짓기 검사 호출이 짝마다 검사하고, 걸린 것은 이유와 함께 한 번 더 짝짓고 검사한다. 그래도 걸리면 앞 릴리스에 없는 것으로 센다 (원칙 5). 이어진 것 가운데 가장 앞 측정 릴리스가 그 operation 이 처음 들어온 릴리스다.
  - 기능 묶기: 처음 들어온 릴리스가 같은 operation 들을 기능 묶기 호출이 사용자 기능(로그인한 사용자가 그 operation 들로 자기 데이터에 새로 할 수 있게 된 일)으로 묶는다. 서버를 돌리는 데만 쓰는 operation(설치·업그레이드, 인증과 토큰, 상태 확인, 예약 작업, 앱 버전·설정)은 뺀다. 기능의 릴리스와 날짜는 그 operation 들이 처음 들어온 측정 릴리스다.
  - 첫 측정 릴리스에 들어온 operation 의 기능은 묶지 않는다: API 의 첫 버전을 만드는 데 든 story 는 묶음에 들지 않는다 (@user 2026-11-18).
  - 측정 릴리스는 API 설명이 있는 릴리스(`inputs/<앱>/versions.json`)뿐이라, 그 사이 릴리스에서 들어온 operation 은 다음 측정 릴리스에 들어온 것으로 센다.
  - story 묶음과 그 뒤 모든 단계의 출력은 `apps/<앱>/api_set/` 에 있다.
- **story 쓰기**: 기능마다 Connextra 양식 story(As a <role>, I want <capability>, so that <benefit>)를 다섯 개 쓴다 (@user 2026-11-13). 다섯 story 는 그 기능이 주는 것 가운데 서로 다른 부분, 서로 다른 상황이나 데이터, 또는 서로 다른 이유를 가진 서로 다른 사용자를 바라고, 같은 것을 말만 바꿔 바라지 않는다. 다섯이 함께 그 기능이 주는 것을 모두 덮는다. story 쓰기 호출은 기능과 그 기능의 operation 이름만 보고 앱의 표와 state schema 는 보지 않으며, 화면·필드·operation 같은 코드 이름을 쓰지 않고 기능을 사용자가 하려는 일로 쓴다 (원칙 2). story 를 쓰지 않은 story 검사 호출이 story 와 근거만 보고 같은 기능인지 판정한다 (원칙 5).
- **나누기**: story 를 셋으로 나누고 S story 만 표의 행으로 쓴다. X story 는 궤적에만 넣고 (아래), U story 는 수와 비율만 보고한다.
  - S story: 앱이 가진 정보(기록, 사용자 사이의 관계, 설정과 화면 상태, 실행 중인 상태)를 읽고 바꿔서 된다. 단순 계산과, 앱이 그 정보를 따라 정해진 대로 하는 바깥 일(고른 곡 재생, 정한 알림 보내기)도 든다. 앱이 오프라인에서 쓴 기록을 자기 서버와 맞추는 일(wger 의 오프라인 sync)도 S 다 (@user 2026-11-20).
  - X story: 그 정보로 정해지지 않는 것(그 자리의 AI 출력, 다른 서비스, 기기 센서, 실시간 음성·영상, 단순 계산을 넘는 로직)이 있어야 된다.
  - U story: 계정, 화면 이동, 고정된 안내, 그리고 겉모양과 앱 언어만 바꾸는 설정뿐이다.
  - 실험과 ExoApp 을 모르는 나누기 호출 셋이 같은 지시문으로 따로 나누고, 둘 이상이 같은 분류를 따른다. 셋이 다 갈리면 S 로 세지 않는다 (원칙 5).

## 열: app state

- 최종 버전을 ExoApp 으로 옮긴 state schema(git tag `exoapp-v1` 의 `experiments/conversion/README.md` §옮기기 절차 (how))의 state 항목이다: 표의 column, 설정 키, runtime state. 열은 표마다 묶어 놓는다.
- minimal library 의 함수와 앱 밖의 일은 state 가 아니므로 열로 두지 않는다.

## 셀

- 그 story 를 수행하는 데 읽거나 바꿔야 하는 app state 에 표시한다. 그 state 없이는 그 story 를 할 수 없을 때만 표시한다: 필터 조건을 고르는 story 에 그 필터가 메뉴에서 놓이는 순서는 표시하지 않는다.
- 셀 표시 호출은 story 와 최종 버전의 state schema 를 보고 표시하고, 표시하지 않은 셀 검사 호출이 빠진 표시와 필요 없는 표시를 검사한다 (원칙 5).
- 이 표시가 하는 일은 처음 API 판정에 넣을 story 를 고른 것뿐이다: 표시가 하나도 없는 S story 는 처음 API 판정에 넣지 않았고, 나중에 따로 같은 판정을 받았다(§feasible 한 trajectory 로 판정 의 표시가 없던 story 의 판정). 궤적과 위 평균은 §feasible 한 trajectory 로 판정 의 표시를 쓴다.

## feasible 한 trajectory 로 판정

> 어느 지점에서 story 가 지원되는지는 그 지점의 agent 가 쓸 수 있는 행동만으로 그 story 를 해내는 feasible 한 agent action trajectory 를 만들어 낼 수 있는지로 판정한다 (@user 2026-11-29, `../../REQUIREMENTS.md` 의 가설 2 를 대신하는 실험 줄). 아래 방법은 agent 가 정했다 (사용자 확인 전). 코드는 `scripts/feasible.py`, 출력은 `apps/<앱>/api_set/feasible/` 다.

- **표시**: story 마다 최신 버전의 state spec 위에서 그 story 를 해내는 SQL statement 를 쓰게 한다. agent 는 사용자로 로그인해 Access 문장이 허락하는 것만 보고 바꾸며, story 가 쓰는 column 만 읽는다. 그 statement 가 읽고 바꾸는 항목이 그 story 의 표시이고, §셀 의 표시를 대신한다. statement 와, 앱이 저장된 값을 따라 스스로 하는 일로 안 되는 것이 있으면(App code 함수를 돌려야 하는 일, 다른 서비스, 앱이 만들어야 하는 파일이나 그림, 기기 센서, AI 출력, 단순 계산을 넘는 로직) 그 story 만의 함수가 든다(§지원되는 story 의 궤적 의 X story 와 같다). 최신 버전에도 그 story 가 쓰는 정보를 둘 자리가 없다고 보면, 아래 자리 없는 story 가르기가 그 story 를 다시 본다. 쓰지 않은 호출이 statement 와 표시를 검사하고, 코드는 표시한 항목의 표를 statement 가 쓰는지 본다. 걸린 story 는 한 번 더 쓰고 검사한다.
- **릴리스가 가진 state**: 측정 릴리스마다, 최신 버전의 항목 하나하나를 그 릴리스가 같은 뜻으로, 같은 기록에 대해, 같은 값의 범위로 담는지 판정한다(그 릴리스를 옮긴 state schema 로). 일부만 담으면 담지 않은 것으로 센다. 쓰지 않은 호출이 검사하고, 검사에 걸린 판정은 한 번 더 하며, 그래도 걸리면 담지 않은 것으로 센다. 옮긴 state schema 가 없는 측정 릴리스는 바로 앞 측정 릴리스가 담는 것을 담는다고 보고, 그 릴리스에서는 직접 판정하지 않는다(Tasks.org 4.6.9: 옮기기가 사용 한도에 걸려 멈췄고, 4.6.8 의 11일 뒤 릴리스다). wger 2.0 이 담는 최신 버전 항목은 90개로 1.9 의 114개보다 적다. 2.0 은 더한 측정 릴리스라 커밋 149ba466 의 옮기기 코드(`scripts/describe_added.py`)로 옮겼고, 날짜로 고른 릴리스는 앞선 버전 비교 실험(커밋 04b3a811)이 옮겼다. 149ba466 의 옮기기는 사용자들이 함께 쓰는 운동·재료 목록(이미지, 근육, 장비, 댓글, 라이선스)과 체육관 관리를 범위 밖에 두어, 2.0 의 state schema 는 표가 26개다(1.9 는 55개). 이 옮긴 것은 그대로 둔다 (agent 가 정함, 사용자 확인 전).
- **된다는 판정 다시 보기**: API 판정, 첫 측정 릴리스의 state 판정, 측정 릴리스마다의 state 판정 가운데 된다고 본 것마다, 그 릴리스의 행동만으로 된 구체 trajectory(부르는 도구와 인자, 인자가 어디서 오는지, 돌려받아 쓰는 것)를 쓰게 한다. 도구 이름이 그 릴리스의 API 설명에 있는지(state 쪽은 `apis.sql.execute` 와 그 state schema 의 App code 함수인지) 코드로 보고, 쓰지 않은 호출이 trajectory 를 검사한다. 이름이 없거나 검사에 걸리면 한 번 더 쓰게 하고, 그래도 trajectory 가 없으면 지원되지 않는 것으로 바꾼다. 안 된다는 판정은 다시 보지 않는다: 판정을 엄격하게 하는 것이라 안 되던 story 가 되지는 않는다. API 쪽 행동은 그 릴리스의 API 설명에 든 interface 가운데 사용자를 대신하는 agent 가 부를 수 있는 것의 operation 이고, 서버 운영자의 도구(관리 명령, 콘솔 script, 예약 작업 trigger, 앱의 코드와 DB 로 들어가는 shell)와 서버에 설치해야 하는 plug-in 은 뺀다 (@user 2026-11-29 23:35; 가르는 규칙은 `scripts/feasible.py` 의 `operator_interface`, 앱마다 뺀 것은 `results.md` §API 쪽에서 뺀 운영자 도구). 다시 보는 호출은 뺀 interface 가 없는 API 설명을 받는다.
- **세기**: 시작 state 는 첫 측정 릴리스가 담는 최신 버전의 항목이다. 첫 릴리스가 그대로 지원하는 story(다시 본 첫 릴리스 state 판정)는 처음부터 지원된다고 세되, 그 story 의 표시를 state 에 더하지 않는다. 첫 릴리스가 다른 모양의 state 로 그 story 를 지원해도, 그 표시가 가리키는 최신 버전의 column 까지 가진 것은 아니기 때문이다. API 순서 선은 측정 릴리스마다 그때까지 받은 story 의 표시에 그 릴리스가 담는 항목을 더한 state 로 세고, 그 릴리스가 그대로 지원하는 story 를 더한다. 그 릴리스가 그대로 지원하는지는, 첫 릴리스의 직접 판정과 그 state 로 지원되지 않는 story 만 그 릴리스를 옮긴 state schema 로 판정한다(이미 판정한 story 는 그 판정을 쓴다).
- **자리 없는 story 가르기** (@user 2026-11-30): 표시하는 호출이 최신 버전에도 그 story 가 쓰는 정보를 둘 자리가 없다고 본 story 를, 표시하지 않은 호출이 셋으로 가른다. 옮기기가 state 밖에 둔 부분(Out of scope 절이 적은 것이나 그와 같은 것: 기계 학습 서비스, 썸네일·변환·저장 파일 같은 미디어 처리, 지명 사전이나 음악 목록 같은 바깥 참고 데이터, 앱이 부르는 다른 서비스, 관리자에게만 준 권한)이 있어야 되는 story 는 그 story 만의 함수가 드는 X story 로 센다. 앱 자체가 담지 않는 정보가 있어야 되는 story 는 마지막 측정 릴리스의 API 로 그 정보까지 되는지 다시 판정하고(trajectory 를 쓰고 다른 호출이 검사한다), API 로도 안 된다고 판정과 검사가 함께 보면 묶음에서 뺀다. 권한이 걸린 story 는 두 쪽에서 같은 사용자와 같은 권한으로 판정한다. 앞의 표시가 틀려 state 가 그 정보를 실제로 담는 story(예: 사용자가 못 바꾼다고 본 것을 앱의 트리거가 이미 바꾼다, 놓친 column 이 그 값을 담는다)는 셋째 갈래로 가른다 (@user 2026-11-30). 가르는 호출이 그 정보를 담는 최신 버전 항목을 대고, 코드는 그 항목이 최신 버전에 있는지 본다. 그 story 는 제 표시에 그 항목을 더한 것이 있어야 지원된다. 가르기도 다른 호출이 검사하고, 걸리거나 최신 버전에 없는 항목을 대면 한 번 더 가르고 검사한다. 그래도 걸리면 그 story 를 그대로 둔다: 끝까지 지원되지 않는다. 다시 가르기와 검사, 항목을 대게 한 것은 agent 가 정했다 (사용자 확인 전).
- **표시가 없던 story 의 판정** (@user 2026-11-30): §셀 의 표시가 하나도 없던 S story 는 처음 API 판정에 넣지 않았다. 이 story 들도 다른 story 와 같은 단계로 판정한다: 측정 릴리스마다의 API 판정, 첫 측정 릴리스의 state 판정과 그것을 state 만 쓰는 agent 로 다시 한 판정, 그리고 이 절의 다시 보기·가르기·측정 릴리스마다의 state 판정이다. 다른 story 의 판정 묶음과 저장한 답이 그대로 남도록 따로 판정해 따로 둔다(`scripts/api_support.py --cls N`, `api_support_n.json`, `start_support_n.json`). 판정이 없는 story 는 묶음에 넣지 않고(`trajectory.json` 의 `dropped.not_judged`), 마지막 API 로 안 되는 story 로 세지 않는다 (agent 가 정함, 사용자 확인 전).
- **앱에 남기는 코드** (@user 2026-12-02): API 쪽 행동은 agent 가 요청을 처리하는 동안 부르는 호출뿐이다. 앱에 플러그인·확장·script 를 설치하거나, 앱이 나중에 돌리는 코드(이벤트 처리, observer, socket 리스너, 폴더 감시, 예약 작업)를 등록해 두는 trajectory 는 세지 않는다. 지금 부르는 호출은 확장 interface 를 거쳐도 센다(Zotero 의 내부 객체). 앞으로 무엇이 일어나기를 바라는 story 는 앱이 저장된 값을 따라 스스로 그 일을 할 때만 된다. 이 규칙은 행동을 줄이기만 하므로, 된다고 본 API 판정 가운데 그런 코드에 기댈 수 있는 것만 다시 본다: 판정의 trajectory 에 그런 코드를 가리키는 말이 있는 것과, 나머지에서 무작위로 고른 10%(파일마다 60개까지)를, 한 호출이 그런 코드에 기대는지 가르고 가르지 않은 호출이 따로 가르며, 둘이 갈리면 셋째 호출이 정한다. 기댄다고 정한 판정은 이 규칙을 덧붙인 API 설명으로 trajectory 를 다시 쓰고 검사한다(`scripts/feasible.py` 의 `installed`). 첫째 고르기의 표본에서 놓친 것(socket 리스너, 폴더 감시)이 나와 말을 넓혀 한 번 더 골랐다; 고른 수와 표본에서 나온 수는 `results.md` 에 적는다.
- **첫째 실험과 같은 story** (@user 2026-12-02): Figure 2 와 Figure 7 은 같은 story 를 센다. 첫째 실험의 여섯 앱에서는 첫째 실험이 등록한 story 목록(`../story_success/apps/<앱>/stories.jsonl`)에 있고, 그 요청이 규칙(우리 framework 가 지원하지 않는 것, 어느 조건에서도 채점할 수 없는 것)이나 요청을 쓸 수 없었다는 이유로 빠지지 않았으며, 처음 state 가 사실의 표와 어긋나는 사실에 기대지 않는(`../story_success/analysis.json` 의 `without_load_mismatch`) story 만 센다. 요청이 없는 Firefly III 와 Grocy 는 그 규칙 가운데 story 문장만으로 가를 수 있는 것(사용자 기기에만 있는 것, 앱 밖 프로그램의 결과, 실제 파일, 앱 밖 참고 데이터, 다른 사용자 여럿의 기록에서 셈한 결과)을 한 호출이 가르고 가르지 않은 호출이 따로 가르며 둘이 갈리면 셋째 호출이 정한다. 확인 SELECT 를 쓸 수 없는 것과 조건마다 다른 목록은 요청과 처음 state 에서 생기는 이유라 이 두 앱에는 적용하지 않는다. 빼는 story 와 이유는 `inputs/aligned_stories.json`, 두 그림이 같이 쓰는 목록은 `../story_success/inputs/shared_stories.json` 이다(`scripts/aligned.py`). 이 목록은 story 묶음(§행: user story)을 줄이기만 하고, 판정은 바꾸지 않는다.
- **필요한 항목 고치기** (@user 2026-12-03, `../../REQUIREMENTS.md` §평가 그날 줄의 (2)·(3)): 표시가 story 에 필요 없는 항목을 넣거나, state 쓰기만으로 되는 story 에 그 story 만의 함수를 붙인 것을 고친다. 모든 S·X story 를 audit 호출이 보고 뺄 항목과 함수가 정말 드는지 제안하고, 제안하지 않은 호출이 항목마다 필요한지와 code 가 드는지 스스로 판정해 둘이 같을 때만 고친다. story 의 사용자는 그 변경을 허락받은 계정(관리자 포함)으로 판정한다: API 쪽과 같은 사용자와 권한이다. 고침은 `inputs/need_corrections.json` 이 갖고 `trajectory.setup_feasible` 과 `feasible.py` 의 `per_item` 이 적용한다(`scripts/need_audit.py`).
- **완전성으로 뒤집힌 API 판정** (같은 줄의 (4)): story 가 묻지 않은 행(숨긴 행, 한 번에 돌려받는 수를 넘는 행)을 못 읽는다는 이유로는 지원을 뒤집지 않는다(`scripts/api_support.py` 의 `COMPLETE_RULE`, 판정 검사와 trajectory 쓰기·검사에 붙는다). 검사가 뒤집은 판정만 이 규칙으로 다시 쓰고 검사했다(`feasible.py complete`).
- `trajectory.py` 는 `feasible/marks.json` 과 `feasible/map.json` 이 있는 앱을 이 셈으로 센다. 여덟 앱 모두 그렇고, 그래서 Figure 2 의 입력인 `trajectory.json` 이 이 셈이다.

## 지원되는 story 의 궤적

- 앱마다 그래프 하나를 더 그린다 (@user 2026-11-13). 가로축은 구현한 user story 의 수, 세로축은 지원되는 story 의 수다. story 는 S story 와 X story 가운데, 마지막 측정 릴리스의 API 가 지원하고 첫 측정 릴리스의 API 는 지원하지 않는 것이다 (X 는 @user 2026-11-14, API 로 거르는 것은 @user 2026-11-18). 지원하는지는 §feasible 한 trajectory 로 판정 대로 다시 본 판정으로 정하고, 그 절의 자리 없는 story 가르기와 표시가 없던 story 의 판정도 묶음을 정한다. 마지막 API 로 안 되는 story 는 기능을 API 에서 뽑았는데도 판정이 못 한다고 본 것이라 수를 보고한다.
- **X story**: state 로 정해지지 않는 일(그 자리의 AI 출력, 다른 서비스, 단순 계산을 넘는 로직 등)을 ExoApp 은 minimal library 의 함수로 맡는다. 그래서 X story 는 그 story 가 읽거나 바꾸는 state 와 함께, 그 story 만을 위한 함수 하나를 열로 더 쓴다. 이 함수는 그 story 가 들어올 때만 생기므로 다른 story 를 지원하지 않는다. §셀 의 state 표시는 S story 와 같은 지시문과 검사로 하되, 그 함수 밖의 state 만 표시하라는 문장을 앞에 붙인다. 첫 측정 릴리스와 릴리스마다의 API 로 되는지도 S story 와 같은 판정으로 한다. 궤적에서 story 가 제 함수를 쓰는지는 나누기가 아니라 §feasible 한 trajectory 로 판정 의 표시와 자리 없는 story 가르기가 정한다. 그래서 궤적의 S·X 수는 나누기의 수와 다르다.
- **ExoApp**: story 를 하나씩 받고, 받은 story 가 표시한 state 를 더한다. 앱은 첫 측정 릴리스가 이미 가진 state 에서 시작한다 (@user 2026-11-13). 실제 API 가 첫 측정 릴리스의 API 로 시작하는 것과 맞춘 것이다. 표시한 state 가 다 더해진 story 는 아직 받지 않았어도 지원된다고 센다. story 가 오는 순서에 따라 선이 달라지므로 세 순서를 그린다.
  - 가장 이른 순서: 매번 지원되는 story 를 가장 많이 늘리는 story 를 받는다.
  - 가장 늦은 순서: 매번 가장 적게 늘리는 story 를 받는다.
  - 무작위 순서 (@user 2026-11-13): 같은 시작 state 에서 story 를 무작위 순서로 하나씩 받기를 10,000번 해, 받은 story 수마다 지원되는 story 수의 가운데 95% (2.5–97.5 백분위)를 띠로, 중앙값을 선으로 그린다. 실제 순서가 가장 빠른 길에 가까운지 무작위에 가까운지 보려는 것이다. 이 띠는 무작위로 구현할 때 95% 의 경우가 드는 범위이고, 평균의 신뢰구간이 아니다(평균의 신뢰구간은 10,000번이면 거의 선이 된다). API 순서(아래)를 하나씩 받아 낸 넓이가 무작위 순서의 넓이 가운데 몇 백분위인지도 센다.
  - API 순서 (@user 2026-11-18): story 를 API 로 처음 할 수 있게 된 순서다 (@user 2026-11-19). story 는 그 릴리스의 API 판정이 지원한다고 본 첫 측정 릴리스에 들어오고, 측정 릴리스마다 그 릴리스에 들어온 story 를 한꺼번에 받으며, 한 릴리스 안의 순서는 따지지 않는다. 측정 릴리스마다 ExoApp 은 그때까지 받은 story 들의 state 에 그 릴리스가 가진 state 를 더한 만큼 지원한다 (@user 2026-11-24, 아래 측정 릴리스마다 가진 state): 앱에 들어 있지만 그때까지 받은 story 들이 쓰지 않는 state 까지 센다. 그래서 이 선은 그 버전의 state 를 그대로 열어 쓰는 쪽(Gu et al.)과 같은 조건에서 실제 API 와 같은 자리에 그려지고, 측정 릴리스마다 실제 API 이상이다. 예외는 최신 버전에 자리가 없는데 마지막 API 로는 된다고 판정된 story 다(§feasible 한 trajectory 로 판정 의 자리 없는 story 가르기에서 그대로 둔 것). 이 선은 그런 story 를 끝까지 지원하지 않으므로, 그런 story 가 있는 앱에서는 마지막 측정 릴리스에서 이 선이 그 수만큼 실제 API 아래에 놓인다. 그 릴리스가 가진 state 를 더하지 않은 수도 남긴다(`trajectory.json` 의 `steps[].exoapp_api_order`). 세 순서가 주된 선이다. API 개발자가 고른 순서가 많은 story 를 빨리 지원하는 순서인지는, 이 순서로 story 를 하나씩 받은 넓이가 무작위 순서의 넓이 가운데 몇 백분위인지(위 무작위 순서)가 보인다.
  - story 를 그 기능의 operation 이름이 처음 나온 릴리스로 매기지 않는 것은, 매기는 때와 API 로 되는 때가 두 방향으로 어긋나서다. 옛 API 가 넓게 열린 앱(Zotero 3.0.8 은 다른 확장 프로그램에 내부 객체 전체를 연다)에서는 API 가 아직 들어오지 않은 story 를 지원해, 같은 순서로 구현한 ExoApp 이 실제 API 아래로 내려간다. 이름만 먼저 있던 기능의 story 는 API 가 하기 전에 들어온다. 앱마다 어긋난 수는 `results.md` §기능이 매겨진 릴리스와 API 로 처음 되는 릴리스 에 있다.
  - 가장 이른·늦은 순서는 매번 그 순간의 최선(최악)을 고르는 탐색으로 찾은 것이라, 모든 순서 가운데 최선·최악임이 보장되지는 않는다.
- **실제 API**: 측정 릴리스마다, 그 릴리스가 바깥 프로그램에 연 API 로 지원되는 story 의 수다. API 순서로 그때까지 들어온 story 수 자리에서 오른다. 그래서 측정 릴리스에서 실제 API 는 대각선(그때까지 들어온 story 수) 위에 놓이고, 앞 릴리스에서 되던 story 가 그 릴리스에서 안 되면 그만큼 아래에 놓인다. 첫 측정 릴리스의 API 가 지원하는 story 는 묶음에서 뺐으므로 (0, 0) 에서 시작하고, 마지막 측정 릴리스에서 모든 story 에 닿는다. 측정 릴리스 사이의 릴리스는 재지 않아, 그림의 직선은 두 측정점을 이은 것이다.
- **측정 릴리스 더하기** (@user 2026-11-19, `../../REQUIREMENTS.md` §평가 의 가설 2 를 대신하는 실험 줄): 측정 릴리스는 날짜로 골라 한 구간에 story 가 몰리기도 해서, story 가 가장 많이 들어오는 구간 (a, b] 에 릴리스 하나를 측정 릴리스로 더한다. 있던 측정 릴리스는 빼지 않는다. 더하는 릴리스는 a 와 b 사이 태그 가운데 그 구간 story 의 절반에 가장 가깝게 들어와 있는 것이다(`scripts/add_release.py`, `apps/<앱>/api_set/added.json`).
  - 이 기준은 앱마다 같고, Claude 로 잰 점이 그 구간을 가르지 못해도 다시 고르지 않는다 (@user 2026-11-20, 이유는 `../../REQUIREMENTS.md` 가설 2 를 대신하는 실험 줄).
  - 이것을 고를 때만 코드로 센다: b 에서 지원된 story 는 b 의 판정이 쓴 도구가 모두 그 태그의 코드에 있으면 거기서도 지원된다고 본다. 도구가 코드에 있는지는 앱마다 정한 규칙으로 git 이력에서 읽는다: Firefly III·Grocy 는 경로 파일의 경로, 나머지 여섯 앱은 API 설명이 그 operation 을 선언한다고 적은 파일에 operation 이름의 문자열이 있는지다. 판정이 interface 하나를 도구로 적었으면 그 interface 의 operation 가운데 하나라도 있을 때 있다고 보고, 규칙이 읽지 못하는 이름은 있다고 친다.
  - 더한 릴리스는 다른 측정 릴리스와 똑같이 잰다: API 설명과, 앱의 객체를 바깥 코드에 넘기는 interface 가 있으면 minimal library 도 다른 측정 릴리스의 것을 만든 절차와 코드 그대로 만들고(`inputs/README.md`), API 판정도 같은 호출로 한다(아래). 점과 이름표도 다른 측정 릴리스와 똑같이 그린다 (@user 2026-11-19).
- **첫 측정 릴리스가 가진 state**: 첫 측정 릴리스를 ExoApp 으로 옮긴 state schema(`inputs/<앱>/releases/<태그>/exoapp/state_schema/`)로, 아래 API 판정과 같은 지시문·검사·다시 판정으로 story 마다 그 state 만으로 되는지 판정한다. 셈은 이 판정을 §feasible 한 trajectory 로 판정 대로 다시 보고, 된다는 story 를 처음부터 지원된다고 센다. 시작 state 는 그 절의 릴리스가 가진 state 다. 첫 판정의 도구는 App code 함수를 tool 로 부를 수 있다고 두었다. agent 가 state 만 읽고 쓰는 설계(`../../REQUIREMENTS.md` §논문 서술 의 minimal code library 줄, @user 2026-11-23)에서 답이 바뀔 수 있는 것은 App code 함수를 도구로 써서 된다고 판정된 story 뿐이다: 그 함수를 쓰지 않고 된다고 판정된 story 는 같은 도구로 되고, 되지 않는다고 판정된 story 는 이 설계가 도구를 더 주지 않는다. 그 story 들을 짝지어 두 번 더 판정한다 (@user 2026-11-23): 한 번은 첫 판정과 같은 문서로(대조군), 한 번은 둘째 도구 줄만 이 설계로 바꾼 문서로 판정한다. 바꾼 줄은 App code 함수에 `apis.sql.execute` 를 거쳐 닿는다고 쓴다: 부작용이 없으면 statement 안에서 SQL 함수로 부르고, 앱 밖에 영향을 주면 그 함수의 인자를 담는 제 표에 행을 쓰면 돌고 결과를 그 행에 다시 쓴다. 옮긴 첫 릴리스의 state schema 는 그 표를 적지 않은 형식이라, 그런 함수마다 그 표가 하나 있다고 두고 판정한다(지금 형식으로 옮기면 생기는 표다). 두 판정은 같은 때 같은 절차로 하고, 둘 다 캐시가 아니라 새로 판정되도록 지시문 끝에 같은 한 줄을 붙인다. 두 새 판정이 갈린 story 만 설계 때문에 바뀐 것으로 보아 이 설계의 판정을 쓰고, 나머지는 첫 판정을 둔다: 첫 판정과 대조군이 갈리는 것은 판정이 돌릴 때마다 흔들리는 것이라서다. 이 규칙은 짝지은 판정을 돌리기 전에 정했다.
- **측정 릴리스마다 가진 state** (@user 2026-11-24): 첫 측정 릴리스 뒤의 측정 릴리스마다, 그 릴리스를 ExoApp 으로 옮긴 state schema(`inputs/<앱>/releases/<태그>/exoapp/state_schema/`)로 첫 측정 릴리스와 같은 지시문·검사·다시 판정을 한다. 도구는 agent 가 state 만 읽고 쓰는 설계의 것(`scripts/api_support.py` 의 `STATE_ONLY_TOOLS`)으로, 첫 측정 릴리스의 판정을 다시 본 설계와 같다. 판정하는 story 는 그 릴리스에서 API 순서로 받은 state 로 아직 지원되지 않는 궤적의 story 다: 이미 지원되는 story 는 판정해 되더라도 더해지는 state 가 없다. 셈은 이 판정을 §feasible 한 trajectory 로 판정 대로 다시 보고, 된다는 story 를 그 릴리스에서 그대로 지원되는 story 로 더한다. 그 릴리스가 가진 state 는 그 절의 릴리스가 가진 state 다. 옮긴 state schema 는 날짜로 고른 측정 릴리스는 앞선 버전 비교 실험이 옮긴 것이고, 더한 릴리스는 같은 코드로 옮긴 것이다(`inputs/README.md`).
- **API 로 지원되는지의 판정**: 릴리스마다 API 판정 호출이 그 릴리스의 API 설명(코드에서 쓴 operation 설명, `inputs/<앱>/releases/<태그>/api/`; 앱의 객체를 바깥 코드에 넘기는 interface 가 있으면 그 릴리스의 minimal library 함수도 그 interface 의 도구로 든다; 만든 방법은 `inputs/README.md`)과 story 만 보고, story 마다 사용자로 로그인한 assistant 가 그 도구만으로 story 가 바라는 읽기와 바꾸기를 모두 할 수 있는지와 쓰는 도구를 답한다.
  - 앱이 저장된 값을 따라 스스로 하는 일(정한 시각의 알림, 고른 곡 재생)은 도구가 필요 없고, 그 값을 읽고 바꾸는 도구만 있으면 된다. ExoApp 쪽에서 이런 일을 minimal library 가 맡는 것과 같은 기준이다.
  - 판정하지 않은 API 판정 검사 호출이 같은 설명으로 각 판정을 검사하고, 걸린 story 는 이유와 함께 한 번 더 판정하고 검사한다. 그래도 걸리면 지원되지 않는 것으로 센다 (원칙 5).
  - 두 호출은 ExoApp 의 state schema 와 셀의 표시를 보지 않는다 (원칙 2).
- 곡선 아래 넓이는 받은 story 수 1–n 에서 지원되는 story 수의 평균을 n 으로 나눈 값이다. API 순서 선과 실제 API 는 측정 릴리스에서만 값이 바뀐다: k 번째 story 를 받은 뒤의 값은 그때까지 닿은 마지막 측정 릴리스의 값이다. 같은 수의 story 가 들어온 측정 릴리스가 둘이면 뒤의 것을 쓴다: 그 뒤의 story 가 올 때까지 이어지는 것은 뒤 릴리스의 값이다 (agent 가 정함, 사용자 확인 전).

## 모델 호출

이 실험에서 모델을 부르는 일은 아래 표가 전부다. 모두 `claude -p` 로 부르는 claude-opus-5-5 이고(`../shared/eval/llm.py`, 격리와 기록의 규칙은 `../shared/eval/README.md` §`claude -p` 호출), effort 는 한도 확인(low)만 빼고 모두 high 다(`scripts/stories.py` 의 `EFFORT`). 지시문 칸은 그 호출의 지시문이 있는 자리다. 지시문은 Tasks.org 를 두고 처음 썼고, 다른 앱에서는 앱 이름과 설명만 그 앱의 것으로 바꾼다. 같은 지시문으로 걸린 것을 다시 부르는 호출(검사의 지적을 붙여 다시 표시하거나 판정하는 호출)은 같은 행에 든다.

| 호출 | 하는 일 (자리) | 모델 · effort | 지시문 |
|---|---|---|---|
| operation 짝짓기 | 이름이 다른 operation 마다 앞 측정 릴리스에서 같은 일을 하는 operation 을 고른다 (§행: user story 의 기능 목록) | claude-opus-5-5 · high | `scripts/api_features.py` 의 `LINK_SYSTEM` |
| 짝짓기 검사 | 짝을 검사한다 (§행: user story 의 기능 목록) | claude-opus-5-5 · high | `scripts/api_features.py` 의 `LINK_CHECK_SYSTEM` |
| 기능 묶기 | 처음 들어온 릴리스가 같은 operation 을 사용자 기능으로 묶는다 (§행: user story 의 기능 목록) | claude-opus-5-5 · high | `scripts/api_features.py` 의 `GROUP_SYSTEM` |
| story 쓰기 | 기능마다 story 다섯을 쓴다 (§행: user story 의 story 쓰기) | claude-opus-5-5 · high | `scripts/stories.py` 의 `WRITE_SYSTEM` |
| story 검사 | story 가 그 기능의 것인지 판정한다 (§행: user story 의 story 쓰기) | claude-opus-5-5 · high | `scripts/stories.py` 의 `CHECK_SYSTEM` |
| 나누기 | story 를 S·X·U 로 나눈다. 셋이 story 를 서로 다른 순서로 받는다 (§행: user story 의 나누기) | claude-opus-5-5 · high | `scripts/stories.py` 의 `CLASSIFY_SYSTEM` |
| 셀 표시 | story 마다 필요한 state 에 표시한다. X story 는 `X_NOTE` 를 앞에 붙인다 (§셀, §지원되는 story 의 궤적) | claude-opus-5-5 · high | `scripts/matrix.py` 의 `MARK_SYSTEM` |
| 셀 검사 | 표시를 검사한다 (§셀) | claude-opus-5-5 · high | `scripts/matrix.py` 의 `CHECK_SYSTEM` |
| 더한 릴리스의 API 설명 | 더한 릴리스의 코드에서 바깥 프로그램에 연 interface 와 operation 을 쓰고(읽기), 동작마다 코드와 대조하고(대조), 다른 측정 릴리스에서 찾은 interface 가 이 릴리스에도 열려 있는지 본다(교차 확인). 다른 측정 릴리스의 설명을 만든 커밋 그대로 돌린다 (§지원되는 story 의 궤적 의 측정 릴리스 더하기, `inputs/README.md`) | claude-opus-5-5 · high | 커밋 149ba466 의 `experiments/release_coverage/api_docs.py` 의 `READ_PROMPT`·`VERIFY_PROMPT`·`CROSS_PROMPT` |
| 더한 릴리스의 state schema 와 minimal library | 앱의 객체를 바깥 코드에 넘기는 interface 가 더한 릴리스에도 있으면 `scripts/describe_added.py` 가, 없으면 `scripts/release_states.py` 가 같은 코드를 돌려, 그 릴리스의 코드에서 state schema 와 minimal library 를 쓰고(쓰기), 작성 규칙 검사에 걸린 곳을 고치고(고치기), 근거 코드를 단 문장마다 새로 부른 호출이 그 문장이 코드와 맞는지 판정하고(근거 판정), 틀렸다고 판정된 문장을 고친다. 다른 측정 릴리스의 library 를 만든 커밋 그대로 돌린다 (§지원되는 story 의 궤적 의 측정 릴리스 더하기, `inputs/README.md`) | claude-opus-5-5 · high | 커밋 149ba466 의 `experiments/release_coverage/exoapp_port.py` 의 `SYSTEM`·`write_prompt`·`fix_prompt`·`refuted_prompt`, 근거 판정은 같은 커밋의 `experiments/shared/exoapp/prompts.py` 의 `BASIS_SYSTEM` |
| API 판정 | 릴리스마다 그 릴리스의 API 설명만 보고 story 마다 되는지 판정한다 (§지원되는 story 의 궤적) | claude-opus-5-5 · high | `scripts/api_support.py` 의 `JUDGE_SYSTEM` |
| API 판정 검사 | API 판정을 같은 설명으로 검사한다 (§지원되는 story 의 궤적) | claude-opus-5-5 · high | `scripts/api_support.py` 의 `CHECK_SYSTEM` |
| 첫 릴리스 state 판정, 검사 | 첫 측정 릴리스를 옮긴 state schema 만으로 story 마다 되는지 판정하고 검사한다 (§지원되는 story 의 궤적 의 첫 측정 릴리스가 가진 state) | claude-opus-5-5 · high | 바꿔 쓴다: `scripts/api_support.py` 의 `JUDGE_SYSTEM`·`CHECK_SYSTEM` (API 라는 말을 뺀다, `exoapp_prompt`; `--way exoapp-first`) |
| 첫 릴리스 state 짝지은 판정, 검사 | App code 함수를 도구로 써서 된다고 판정된 story 를 대조군(첫 판정의 문서)과 state 만 쓰는 agent 의 도구로 한 번씩 더 판정하고 검사한다 (§지원되는 story 의 궤적 의 첫 측정 릴리스가 가진 state) | claude-opus-5-5 · high | 위 행과 같은 지시문. state 만 쓰는 쪽은 도구 설명의 둘째 줄을 `scripts/api_support.py` 의 `STATE_ONLY_TOOLS` 로 바꾸고, 둘 다 끝에 `PAIRED_RUN` 한 줄을 붙인다 (`--way exoapp-first --state-only`) |
| 릴리스 state 판정, 검사 | 첫 측정 릴리스 뒤의 측정 릴리스마다 그 릴리스를 옮긴 state schema 로, API 순서로 받은 state 로 아직 지원되지 않는 story 가 되는지 판정하고 검사한다 (§지원되는 story 의 궤적 의 측정 릴리스마다 가진 state) | claude-opus-5-5 · high | 첫 릴리스 state 판정과 같은 지시문. 도구 설명은 `scripts/api_support.py` 의 `STATE_ONLY_TOOLS` (`--way exoapp-release`) |
| trajectory 표시, 검사 | story 마다 최신 버전의 state spec 위에서 그 story 를 해내는 SQL statement 와 그것이 쓰는 항목을 쓰고, 쓰지 않은 호출이 검사한다 (§feasible 한 trajectory 로 판정 의 표시) | claude-opus-5-5 · high | `scripts/feasible.py` 의 `MARK_SYSTEM`·`MARK_CHECK_SYSTEM` |
| 릴리스 항목 대응, 검사 | 측정 릴리스마다 최신 버전의 항목을 그 릴리스가 담는지 판정하고 검사한다 (§feasible 한 trajectory 로 판정 의 릴리스가 가진 state) | claude-opus-5-5 · high | `scripts/feasible.py` 의 `MAP_SYSTEM`·`MAP_CHECK_SYSTEM` |
| trajectory 다시 보기, 검사 | 된다고 본 판정마다 그 릴리스의 행동만으로 된 trajectory 를 쓰고 검사한다 (§feasible 한 trajectory 로 판정 의 된다는 판정 다시 보기) | claude-opus-5-5 · high | `scripts/feasible.py` 의 `TRAJ_SYSTEM`·`TRAJ_CHECK_SYSTEM` |
| 새 셈의 릴리스 state 판정, 검사 | 새 셈이 그 릴리스에서 지원하지 않는 story 가운데 아직 판정하지 않은 것을 그 릴리스의 state schema 로 판정하고 검사한다 (§feasible 한 trajectory 로 판정 의 세기) | claude-opus-5-5 · high | 릴리스 state 판정과 같은 지시문 (`scripts/feasible.py` 의 `judge`) |
| 자리 없는 story 가르기, 검사 | 최신 버전에 자리가 없다고 본 story 를 옮기기가 state 밖에 둔 부분, 앱이 담지 않는 정보, 앞의 표시가 놓쳤지만 state 가 담는 정보로 가르고 검사한다. 앱이 담지 않는다고 가른 story 는 마지막 측정 릴리스의 API 로 되는지 trajectory 를 쓰고 검사한다 (§feasible 한 trajectory 로 판정 의 자리 없는 story 가르기) | claude-opus-5-5 · high | `scripts/feasible.py` 의 `NEVER_SYSTEM`·`NEVER_CHECK_SYSTEM`, API 쪽은 `TRAJ_SYSTEM` 과 `NEVER_API_TAIL`, 그 검사는 `TRAJ_CHECK_SYSTEM` 과 `TRAJ_CHECK_TAIL` |
| 필요한 항목 audit, 검사 | story 다섯씩, 뺄 항목과 함수가 드는지 제안하고 검사한다 (§feasible 한 trajectory 로 판정 의 필요한 항목 고치기) | claude-opus-5-5 · high | `scripts/need_audit.py` 의 `AUDIT_SYSTEM`·`CHECK_SYSTEM` |
| 완전성 규칙으로 다시 쓰기, 검사 | 검사가 뒤집은 API 판정을 trajectory 로 다시 쓰고 검사한다 (같은 절의 완전성으로 뒤집힌 API 판정) | claude-opus-5-5 · high | `TRAJ_SYSTEM`·`TRAJ_CHECK_SYSTEM` 에 `INSTALL_RULE` 을 붙인 문서 (`scripts/feasible.py` 의 `complete`) |
| 한도 확인 | 계정이 사용 한도에 닿아 멈춘 단계를 다시 돌리기 전에, 호출이 다시 통하는지 본다. 답은 어디에도 쓰지 않아 `calls.jsonl` 에 남기지 않고, 부른 때와 결과는 진행 로그에 남는다 (`scripts/run_api_set.py`) | claude-opus-5-5 · low | `scripts/run_api_set.py` 의 `PROBE` |

## Figure 2·7의 공통 집합을 다시 만들 때

`scripts/feasible.py installed <app>`은 완료한 두 차례의 설치 코드 검사를 다시 호출하지 않는다. 중단된 앱은 같은 명령으로 재개하고, 한 차례만 끝난 파일이 있으면 한 번 더 실행한다. `scripts/aligned.py shared`는 여섯 앱의 세 API 판정 파일이 모두 두 차례를 끝내기 전에는 공통 목록을 쓰지 않는다.

Joplin의 두 번째 표본이 CLI 앱 디렉터리에 새 명령 모듈을 넣는 표현도 찾아, 그 표현을 후보 규칙에 더했다. `installed <app> --extend-installed`는 앞선 검사에서 가르지 않은 후보만 추가로 검사하며, 무작위 표본을 더 뽑지 않는다. 검사의 기록은 `installed_rule.passes`와 `sorted`에 누적한다.

공통 목록은 평가 대상을 줄인다. 이미 얼린 Built 앱에 들어간 story의 state·함수는 평가에서 그 story를 빼더라도 남는다. `trajectory.setup_feasible`의 `implemented_brings`가 원래 구현한 story의 기여를 보존하고, `feasible.py bound`가 조건 3의 등록된 전체 순서에 적용한다. Figure 2의 무작위 순서 중앙값과 얼린 Built 앱의 지원 집합은 별개의 값이다.

재생성 순서는 `aligned.py build --src <Figure 7 입력 사본>` → `feasible.py release all` → `trajectory.py all` → `aligned.py shared` → `aligned.py report`다. `build`가 읽는 네 JSONL 파일의 위치는 `aligned.py` 머리말에 있다. `shared_stories.json`의 `apps.<app>.stories`는 SID→CID 사전이며, 각 앱의 `trajectory_sha256`과 `api_support_sha256`가 셈의 출처를 고정한다. 이전 결과는 `results.md`에 날짜를 붙여 남긴다. 원본 셈 파일을 커밋한 뒤 `feasible.py bound`와 `bound check`를 실행하면 Figure 2의 참조 수, 전체 story ID 목록과 고정 Built 앱의 지원 집합을 검증한다. Figure 7의 요청별 지원 추정은 별도 판정이며 이 참조 수로 덮지 않는다.

