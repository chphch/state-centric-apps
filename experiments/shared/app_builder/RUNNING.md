# app builder 를 직접 돌려 보기

이 문서는 동료가 자기 컴퓨터에서, 자기 coding agent 로 app builder 를 돌려 보는 법이다. app builder 는 논문 Figure 5 의 네 단계로, user story 에서 state-centric 앱을 만든다. agent 가 이 문서 하나만 읽고 시작할 수 있게 썼다.

- 단계가 왜 그렇게 도는지는 같은 폴더의 `README.md`(설계 문서)에 있다.
- state spec(앱의 표와 상태 규칙을 자연어로 쓴 문서)의 형식은 `../state_schema/README.md` 에 있다. 1단계가 쓴 state spec 을 검토할 때 기준이 된다.
- 저장소 맨 위의 `REQUIREMENTS.md` 는 논문을 쓰며 정한 것의 기록이라, 돌려 보는 데는 읽지 않아도 된다. Claude Code 를 이 저장소 안에서 띄우면 저장소의 `CLAUDE.md` 가 그 문서(약 145KB)를 자동으로 읽어 들이므로, 맥락을 아끼려면 저장소 밖의 폴더에서 띄워 이 폴더를 가리키게 한다.

## 지킬 것

- 이 저장소(snuhcs/dataact)에 commit 하거나 push 하지 않는다. 자기 clone 에서 돌리고, 코드는 고치지 않는다.
- 문제를 찾으면 고치지 말고 알린다: 어느 단계의 어느 명령이, 무엇을 입력으로 받아, 어떻게 실패했는지와 그 실행 폴더.
- 실행 기록과 작업 폴더는 저장소 밖에 둔다 (아래 환경 변수, app.json 의 `work`).
- 모델 호출은 자기 Claude 계정으로 한다. 우리 서버(casablanca)와 우리 계정 도구는 쓰지 않는다.

## 준비

- docker: 단계마다 PostgreSQL 16 을 container 로 띄운다. `docker run` 을 sudo 없이 쓸 수 있어야 한다.
- Python 3.10 이상과 `uv`: 코드는 표준 라이브러리와 `psycopg` 만 쓴다.
- tmux: 3단계가 앱 서버를 tmux 세션으로 띄운다.
- `claude` CLI: 2.1.331 이상(우리가 돌린 판)으로, `claude-opus-5-5` 를 쓸 수 있는 계정으로 로그인해 둔다. 단계 안의 모델 호출이 모두 `claude -p` 다.
- Android SDK 는 필요 없다. 기기 쪽 코드가 있는 앱만 client app 을 만들고, 4단계는 기기를 흉내 내는 것으로 시험한다.

```bash
git clone git@github.com:snuhcs/dataact.git    # submodule(논문)은 받지 않는다
mkdir -p ~/app-builder && cat > ~/app-builder/env.sh <<'EOF'
export APP_BUILDER_HOST=$(hostname)          # 이 컴퓨터의 docker 로 돌린다 (기본은 우리 서버 이름)
export APP_BUILDER_ROOT=~/app-builder/runs   # 단계마다의 실행 기록
export APP_BUILDER_WORK=~/app-builder/work   # 3단계의 작업 폴더
py() { uv run --no-project --with 'psycopg[binary]' python3 -I "$@"; }
EOF
```

## 앱 정하기

앱 하나는 `apps/<앱>/app.json` 과 user story 파일 하나다. 예시는 `apps/nurturebites/`(보호자가 아이의 식사를 기록하는 앱, story 9개)다. 자기 앱을 만들려면 그 폴더를 저장소 밖으로 복사해 고치고, 명령에 그 app.json 의 경로를 준다.

- `stories.md`: 한 줄에 story 하나, `- <id>: As a <role>, I want <capability>, so that <benefit>.` 꼴이다.
- `app.json`:
  - `name`: 소문자, 숫자, 밑줄만. DB 와 tmux 세션의 이름이 된다.
  - `title`, `what`: 앱의 이름과, 앱이 무엇을 위한 것인지 한 문장.
  - `prefix`: 표 이름 앞에 붙는 짧은 이름(예: `nb.meals`).
  - `version`: 이 시도의 이름. 실행 기록이 이 이름으로 묶인다.
  - `work`: 1단계의 작업 폴더. 저장소 밖의 경로로 바꾼다. 1단계의 모델 세션은 이 폴더 안의 파일(안내문, story)만 본다.
  - `deploy.port`, `deploy.cluster.own`: 앱 서버와 그 PostgreSQL 이 쓸 포트 둘. 이 컴퓨터에서 비어 있는 번호로 정한다.
  - `deploy.users`: 앱의 사용자 이름들. 사용자마다 로그인과 agent 의 token 이 생긴다.
  - `deploy.device_wait`: runtime 변경에 기기의 답을 기다리는 초. 10 이면 된다.
  - `criteria_now`: 4단계의 criteria 가 모든 요청을 하는 시각(ISO 8601, 예: `2026-11-27T20:00:00+09:00`). 없으면 criteria 를 쓰는 때의 정시다. 시험마다 앱의 시계가 이 시각에 멈춘다.
  - `language`: 없거나 `"en"` 이면 state spec 과 4단계의 criteria 를 영어로 쓴다. `"ko"` 면 모두 한국어로 쓰고, 1단계는 안내문의 §한국어로 쓰는 state spec 을 더 받는다(개발자 대상 실험이 쓴다).
  - `base` 는 쓰지 않는다. 없으면 아무 state 없이 story 만으로 새 앱을 만든다.

## 네 단계

명령마다 `source ~/app-builder/env.sh` 를 먼저 하고, 이 폴더(`experiments/shared/app_builder`)에서 돌린다. agent 의 shell 이 명령마다 새로 뜨면 환경 변수가 남지 않으므로, `cd <이 폴더> && source ~/app-builder/env.sh && py story_writer.py ...` 처럼 한 줄로 쓴다. 아래에서 `$APP` 은 app.json 의 경로다(예: `apps/nurturebites/app.json`).

| 단계 | 명령 | 하는 일 | 낸 것 |
|---|---|---|---|
| 1 State spec writer | `py story_writer.py $APP all` | story 에서 state spec 과 질문 목록을 쓰고, 형식을 검사해 고치고, 개발자 자리가 질문에 답하고 검토한 뒤, 그 답대로 고친다 | `<version>.md`(state spec), `.questions.md`, `.answers.md` |
| 2 Translation checker | `py rule_checker.py $APP all --casablanca --workers 4 --rounds 3` | 상태 규칙마다 SQL 로 옮기고, 지키는 예시와 어기는 예시로 시험하고, 실패한 것을 고쳐 다시 시험한다 | `<version>.compiled.json`(translated rules)과 규칙마다의 통과 여부 |
| 3 App generator | `py deploy.py $APP up` | 표와 규칙을 PostgreSQL 에 만들고, 앱 서버를 띄우고, agent 가 읽을 state documentation 을 만든다 | 도는 서버, `agent_description.md` |
| 4 Runtime tester | `py story_tester.py $APP all --deployed` | story 마다 acceptance criteria 를 Given–When–Then 으로 쓰고, 개발자 자리가 검토하고, 시험으로 바꿔, agent 가 그 요청을 앱에서 풀게 한 뒤 결과를 확인한다. 실패하면 원인과 돌아갈 단계를 적는다 | story 마다 통과 여부, 실패의 원인 |

- `--casablanca` 는 이름과 달리 "이 컴퓨터에 버리는 PostgreSQL container 를 띄운다"는 뜻이다 (`APP_BUILDER_HOST` 를 이 컴퓨터로 정했기 때문). 직접 띄운 PostgreSQL 16 이 있으면 그 대신 `--dsn postgresql://...` 를 준다. 그 서버는 `max_prepared_transactions` 가 0 보다 커야 한다: runtime 표에 쓰는 COMMIT 이 기기의 답을 기다리며 `PREPARE TRANSACTION` 을 쓴다.
- 4단계의 `--deployed` 는 3단계가 띄운 앱의 DB 서버에서 사본을 떠 시험한다.
- 3단계가 띄운 앱에 agent 가 하는 것처럼 SQL 한 줄을 보내 보려면 `py deploy.py $APP sql alice "SELECT ..."` 를 쓴다.
- 다 쓴 뒤에는 `py deploy.py $APP down` 으로 서버와 DB 를 내린다.
- 실행 기록은 `py runs.py $APP show` 가 보인다. 실행마다 `$APP_BUILDER_ROOT/<앱>/<version>/step<N>/<시각>-<명령>/` 에 그 단계가 낸 파일, 출력(`run.log`), 모델 호출 기록(`calls.jsonl`, 호출마다 비용과 시간)이 남는다.
- 각 명령은 하위 명령으로 나눠 돌릴 수도 있다: 1단계는 `prepare`, `write`, `fix`, `develop`, `answer`, 4단계는 `criteria`, `review`, `tests`, `run`, `triage`. 쓰는 법은 각 파일의 머리말에 있다.

## 개발자 자리

Figure 5 에서 사람이 하는 일은 두 곳이다. 기본으로는 명령이 Claude 세션에게 개발자 역할을 시킨다. 직접 하려면 1단계를 이렇게 나눠 돌린다.

1. `py story_writer.py $APP prepare`, `write`, `fix` 를 차례로 돌린다.
2. 실행 기록의 `<version>.questions.md`(story 가 정해 주지 않아 물은 것)와 `<version>.md`(state spec)를 읽는다.
3. 답 파일을 두 절로 쓴다. `## Answers` 에는 질문마다 번호와 앱이 따를 답과 그 이유를 쓰고, `## Review` 에는 state spec 이 story 를 하지 못하는 곳마다 story 의 id 와 어떻게 해야 하는지를 쓴다. 없으면 `none.` 이라고 쓴다.
4. `py runs.py $APP add step1 - --as <version>.answers.md < 답파일` 로 넣고, `py story_writer.py $APP answer` 를 돌린다.

4단계의 criteria 검토(`review`)는 지금은 명령이 돌리는 개발자 세션만 있다.

## 걸리는 시간과 사용량

- 우리 쪽에서 운동 기록 시험 앱에 story 3개를 더한 것은 네 단계 전체가 API 요금으로 환산해 약 3.7달러였다.
- `apps/nurturebites`(story 9개)를 기존 state spec 없이 새로 만든 첫 실행은 네 단계가 기계 시간으로 약 24분, API 요금 환산 약 10달러였다 (2026-11-27). 1단계 10분(표 7개), 2단계 8분(상태 규칙 41개), 3단계 몇 초, 4단계 6분이고, 4단계의 criteria 26개 가운데 24개가 통과했다. 실패한 둘은 앱이 아니라 criterion 의 날짜 오류와 시험 코드의 글자 그대로 비교였고, 지금의 4단계는 둘 다 막는다 (요일이 날짜와 맞는지 코드가 확인하고, 사람이 쓴 말은 뜻으로 맞댄다).
- 모델 호출이 사용량 한도에 걸리면 그 단계가 멈추거나, 4단계의 agent 가 중간에 멈춘다. 그 criterion 은 원인 찾기가 "run"(다시 돌린다)으로 적으니, `py story_tester.py $APP run --deployed --only <criterion id>` 로 다시 돌린다.
