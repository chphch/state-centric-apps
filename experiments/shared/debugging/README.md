# debugging framework

> state-centric 앱에서 사용자가 기대한 대로 되지 않은 요청이 신고됐을 때, 무엇이 틀렸는지 찾아 고치는 과정의 설계다. 다른 것은 아래 문서가 갖는다.
> - 요구사항과 사용자의 결정: `../../../REQUIREMENTS.md` §논문 서술 의 Debugging State-Centric Apps 줄, §평가 의 첫 줄(둘째 실험)
> - 논문: `paper/sections/3.architecture.tex` 의 Debugging State-Centric Apps 절이 이 문서를 따른다.
> - 이 과정의 효과를 측정하는 실험: `../../bug_locating/README.md`
> - 과정의 그림: `process.json` 을 research-radar `webapp/app_builder/build.py` 가 그려 `(an internal web page)` 에 올린다. 이 문서의 과정이 바뀌면 `process.json` 도 함께 고친다.
> - 그림 파일: `paper/figures/fig_debugging.tex` 가 이 과정을 세 단계로 줄여 보인다. 논문에는 이 과정과 그림을 싣지 않는다 (dataact `REQUIREMENTS.md` §평가 의 첫 줄). 그 이름표는 `process.json` 의 `fig` 이름표와 맞아야 하고, `scripts/check_paper.py` 가 본다.
> - 앱을 만드는 과정(고친 것이 돌아가는 단계): `../app_builder/README.md`
>
> **사용자가 정한 것은 넷이다 (@user 2026-11-27): 버그의 유형 아홉, 후보를 확인하는 시험은 framework 가 미리 하고 coding agent 는 진단서를 받는다는 것, 서버가 운영 중에 규칙이 몇 row 를 살펴봤고 몇 row 에서 일했는지도 trace 에 남긴다는 것, 1·2단계에도 개발자가 검토하는 자리를 둔다는 것.** 그 밖의 과정과 trace, 검토하는 자리는 agent 가 제안한 것이고 사용자 확인 전이다. 아직 정하지 않은 선택은 §정할 것 에 있다. prototype 에는 1·2단계와 3단계의 진단서 쓰기가 있고, 개발자의 검토와 3단계의 고치기는 없다 (§구현 상태).

## 무엇을 하나

- 입력은 신고 하나다: 누가 언제 한 요청인지, 사용자의 요청, 사용자가 본 실제 결과, 기대 결과.
- 출력은 진단서다: 버그의 유형, 틀린 자리, 그렇게 본 증거, 고칠 것. coding agent 가 진단서를 받아 고치고, 고친 것은 app builder 의 해당 단계를 다시 거친다.
- 개발자는 세 단계를 모두 검토한다. 1단계에서는 기대 결과로 쓴 확인을, 2단계에서는 시험으로 가를 수 없는 것을, 3단계에서는 고친 것을 본다 (§과정).
- 방법은 한 문장이다: 요청의 실행을 네 구간으로 보고, 서버가 구간마다 남긴 trace 에서 실제와 기대가 처음 달라지는 구간을 찾은 뒤, 그 구간의 유형마다 정해진 시험으로 확인한다.
- state-centric 앱에는 요청마다 따라가 볼 함수가 없다. 연산은 agent 가 그때 만든 것이고, 결과는 statement 마다 실행된 규칙에서 나온다. 그래서 무엇이 실행됐는지를 서버가 남겨야 한다.

## 이 문서에서 쓰는 말

- **자동 처리 규칙(Automation rules)**: 데이터가 바뀔 때 앱이 자동으로 수행할 추가 변경을 정한다 (`../state_schema/README.md` §state spec 의 구성). 이 문서의 실행 기록에서 트리거는 이 규칙을 구현한 DB trigger를 가리킨다. 규칙의 id와 코드·기록의 `trigger` 키는 유지한다.
- **신고**: 사용자가 기대한 대로 되지 않은 요청 하나(누가 언제 했는지 포함)와 그 실제 결과, 기대 결과다.
- **확인**: 기대 결과를 trace 와 신고에 대어 참인지 거짓인지 가릴 수 있게 적은 문장이다. 대어 보는 것은 state 의 변화, statement 가 받아들여졌는지와 돌려준 row, 코드가 답에 적은 "한 일", 사용자가 받은 답이다. 예: "이 요청으로 시작된 휴식이 없다."
- **차이**: 통과하지 못한 확인과 그 확인이 가리키는 것(row, statement, 코드의 답)이다. 모양은 여섯이다: 있으면 안 되는 변화, 값이 틀린 변화, 있어야 하는데 없는 변화, 받아들임과 거절이 기대와 반대인 statement, 묻는 요청의 틀린 답, state 는 기대대로인데 앱 밖의 결과가 다른 경우. 기대 결과가 말하지 않은 변화는 차이로 치지 않는다.
- **구간**: 요청의 실행을 나눈 네 부분이다.
  - 짜기: agent 가 state documentation 을 읽고 statement 를 짠다.
  - 적용: 서버가 statement 를 state schema 와 상태 규칙에 따라 app state 에 적용한다.
  - 전달: 바뀐 state 가 그것을 따르는 코드(기기 쪽, 서버 쪽)에 전해지고, 코드의 답이 돌아온다.
  - 코드 실행: minimal code library 의 코드가 계산하거나 앱 밖의 일을 한다.
- **trace**: 서버가 운영 중에 구간마다 남기는 기록이다 (§trace).
- **출처**: state 의 값 하나를 쓴 statement 나 트리거다. trace 가 바뀐 값마다 남긴다.
- **후보**: 1단계가 낸, 버그의 유형과 틀린 자리의 추정이다. 2단계가 확인한다.
- **자리**: 그 유형 안에서 틀린 것 하나다. 유형마다 무엇을 자리로 적는지는 §버그의 유형 의 셋째 표가 갖는다.
- **진단서**: 확인된 유형, 자리, 증거, 고칠 것을 묶은 것이다.

## 버그의 유형

버그가 생길 수 있는 곳은 아홉이다 (@user 2026-11-27). 구간의 차례로 적는다. 예시는 Heart of yours 다.

| 구간 | 유형 | 무엇이 틀렸나 | 예 |
|---|---|---|---|
| 짜기 | state documentation | agent 가 읽는 문서가 틀리거나 모자라거나 옛 것이다 | 문서에 "휴식을 늘리려면 `heart.rest` 의 `ends_at` 을 바꾼다"가 없어, agent 가 사용자가 쓸 수 없는 `length` 를 바꾸려다 거절된다 |
| 짜기 | agent 의 planning | 문서는 맞는데 agent 가 statement 를 잘못 짰다 | "지난주보다 무거우면 휴식을 늘려 줘"라는 요청에 조건 없는 UPDATE 를 보낸다 |
| 적용 | state schema | 표나 column 이 빠지거나 틀렸다 | `heart.sets` 의 `weight` 가 정수라서 62.5 가 62 로 저장된다 |
| 적용 | 상태 규칙의 문장 | 규칙의 문장이 개발자가 뜻한 것과 다르다 | 트리거 `sets.T1` 의 문장에 "그 운동에 휴식 타이머가 있을 때"가 빠져, 플랭크 세트를 체크해도 휴식이 시작된다 |
| 적용 | 옮긴 SQL | 문장은 맞는데 app builder 가 옮긴 SQL 이 문장과 다르게 동작한다 | 문장에는 그 조건이 있는데 옮긴 SQL 에 없다 |
| 적용 | 앞선 버그가 남긴 row | 규칙도 statement 도 맞는데, 앞선 버그가 써 둔 row 때문에 결과가 틀린다 | 예전에 잘못 시작된 휴식 row 가 남아 있어, 다음 세트를 체크하면 "사용자의 휴식은 하나"(`rest.S1`)에 걸려 거절된다 |
| 전달 | state 와 코드의 연결 | 바뀐 state 가 그것을 따라야 하는 코드에 전해지지 않거나, 코드의 결과가 state 로 돌아오지 않는다 | `heart.rest` 의 `ends_at` 이 바뀌었는데 기기 쪽 코드가 그 변경을 받지 않는다. `heart.outbox` 의 row 가 COMMIT 됐는데 서버 쪽 코드가 처리하지 않는다 |
| 코드 실행 | code library | minimal code library 의 코드가 틀렸다. state 를 따르는 코드(서버 쪽, 기기 쪽)와, 규칙과 statement 가 부르는 SQL 함수가 있다. SQL 함수는 적용 구간 안에서 돈다 | 기기 쪽 코드가 알림 시각을 `ends_at` 이 아니라 시작 시각과 `length` 로 계산한다. SQL 함수가 틀린 값을 돌려준다 |
| 적용, 전달 | 동시 실행과 시간 초과 | 같은 때 돈 다른 transaction 이나 시간 초과 때문에 실패했다. 앱을 이루는 것은 틀리지 않았을 수 있다 | 사용자가 폰에서 세트를 체크하는 순간 agent 의 transaction 이 같은 표를 바꿔 한쪽이 취소된다. 기기가 정해진 시간 안에 답하지 않아 휴식 연장이 되돌려진다 |

유형마다 trace 에서 무엇이 그 유형을 가리키고, 무엇으로 확인하며, 무엇을 고치는지는 아래와 같다 (agent 제안).

| 유형 | trace 에서 가리키는 것 | 확인하는 시험 (2단계) | 고치는 것과 돌아가는 곳 |
|---|---|---|---|
| state documentation | statement 가 요청과 다르게 짜였다: state 가 그 statement 대로 바뀌었거나, 규칙이 그 statement 를 문장대로 거절했다 | 요청 때 등록돼 있던 문서의 버전을 지금 state spec 과 대조한다. 문서만 주고 같은 요청을 여러 번 다시 짜게 하면 대부분 같은 실패가 난다 | 문서를 다시 만들어 등록한다 (app builder 3단계). 문서에 빠진 설명은 state spec 에 더한다 (1단계) |
| agent 의 planning | 위와 같다 | 다시 짜게 하면 대부분 성공한다 | 앱은 고치지 않는다. 같은 실패가 반복되면 문서를 보강한다 |
| state schema | 기대 결과의 사실을 담을 column 이 없어 확인을 쓸 수 없다. statement 가 준 값과 저장된 값이 다른데 그 값을 쓴 트리거가 없다. 규칙이 아니라 DB 가 statement 를 거절했다 | 기대 결과의 사실을 state schema 와 대조한다 | state schema 를 고친다 (1단계). 이미 있는 row 는 옮긴다 |
| 상태 규칙의 문장 | 차이가 난 값을 이 요청의 트리거가 썼다. 이 요청의 statement 를 그 규칙이 거절했다. 거절돼야 할 statement 를 규칙들이 통과시켰다 | 문장만 본 호출이 답한 "문장이 요구하는 것"이 옮긴 SQL 이 한 일과 같고, 기대 결과와는 어긋난다. 끌 수 있는 규칙이면, 끄고 다시 실행했을 때 차이가 사라진다 | 문장을 고친다 (1단계). 2단계가 다시 옮긴다 |
| 옮긴 SQL | 위와 같다 | 문장만 본 호출이 답한 것이 옮긴 SQL 이 한 일과 다르다 | 실패한 쓰기를 그 규칙의 예시로 더해 다시 옮긴다 (2단계) |
| 앞선 버그가 남긴 row | 차이나 거절을 만든 값의 출처가 이 요청이 아니라 앞선 transaction 이다. 또는 후보 규칙이 읽는 표에 고쳐지기 전의 규칙이 쓴 row 가 있다 | 지금 규칙으로 기존 row 를 훑어 위반을 찾는다. trace 에서 그 값을 쓴 규칙의 버전을 보고, 그 뒤에 고쳐진 규칙이면 같은 버전이 쓴 row 를 모두 찾는다 | row 를 고치는 statement 를 쓴다. 규칙은 그대로다 |
| state 와 코드의 연결 | state 는 기대대로 바뀌었는데, 그 변경을 받은 코드가 trace 에 없거나 코드의 답이 없다. 코드가 결과를 써야 하는 column 이 비어 있다 | state spec 의 library interface(어느 표의 어떤 변화를 따르는지, 결과를 어느 column 에 쓰는지)와 trace 의 전달 기록을 대조한다 | interface 의 선언을 고치거나 (1단계), 코드를 표에 잇는 부분을 고친다 (3단계) |
| code library | 변경이 전달됐고 코드가 반영했다고 답했는데, 코드가 답에 적은 "한 일"이 기대와 다르다. 차이가 난 값을 쓴 규칙의 옮긴 SQL 이 library 의 SQL 함수를 부른다 | state 를 따르는 코드는 trace 에 남은 입력(그 변경)으로 다시 부른다. SQL 함수는 같은 입력으로 다시 부르고, interface 의 설명만 본 호출이 답한 기대 출력과 비교한다 | 코드를 고친다. state 를 따르는 코드는 3단계, SQL 함수는 2단계다 |
| 동시 실행과 시간 초과 | 오류의 종류가 동시 실행으로 인한 취소이거나 기기의 무응답이다 | 같은 statement 를 혼자 다시 실행하면 성공한다. trace 에서 같은 실패의 빈도를 센다 | 드물면 다시 시도한다. 잦으면 검사가 읽는 범위나 기다리는 시간을 고친다 (framework) |

진단서는 유형마다 아래를 자리로 적는다 (agent 제안).

| 유형 | 자리 | 그 자리를 찾는 시험 |
|---|---|---|
| state documentation | 빠지거나 틀리거나 옛 것인 문서의 항목 (column 의 설명, 허용된 쓰기, 규칙의 설명) | 문서와 schema 대조 |
| agent 의 planning | 없다. 잘못 짠 statement 를 증거로 적는다 | 다시 짜 보기 |
| state schema | 표와 column | 문서와 schema 대조 |
| 상태 규칙의 문장, 옮긴 SQL | 규칙 이름 | 문장이 요구하는 것 묻기 |
| 앞선 버그가 남긴 row | 그 row 를 쓴 규칙의 이름. 남은 row 를 함께 적는다 | 남은 row 찾기 |
| state 와 코드의 연결, code library | library 코드의 이름 | 전달 기록 대조, 코드 다시 부르기 |
| 동시 실행과 시간 초과 | 없다. 겹친 transaction 이나 답하지 않은 기기, 같은 실패의 빈도를 증거로 적는다 | 혼자 다시 실행하고 빈도 세기 |

버그가 아닌 결론도 있다 (agent 제안). 개발자가 1·2단계의 검토에서 내리고, 그런 신고는 3단계에서 고치지 않는다 (§과정).

- 기대가 앱이 약속하지 않은 것이다: 어느 story 에도 없는 동작을 기대했다. 새 story 로 다룬다. 1단계 검토에서 개발자가 그 결과를 앱이 약속하지 않는다고 보거나, 2단계 검토에서 후보로 남은 규칙의 문장이나 state schema 가 뜻한 대로라고 답할 때다. 진단서는 원인 없이 이 결론을 적는다 (§진단서 의 `not_a_bug`).

동시 실행과 시간 초과로 확인된 실패는 개발자에게 묻지 않는다 (@user 2026-11-29). 2단계가 그 실패를 혼자 다시 실행해 확인하고 trace 에서 같은 실패의 빈도를 세므로, 진단서가 원인과 빈도를 적고 3단계의 coding agent 가 그 빈도를 보고 요청을 다시 할지 framework 를 고칠지 정한다.

## trace

서버가 운영 중에 남긴다 (@user 2026-11-26: 모든 state 변화를 처음부터 저장하면, 신고 뒤에 다시 실행해 기록을 만드는 단계가 필요 없다). 구간마다 남기는 것은 아래와 같다 (agent 제안).

| 구간 | 남기는 것 | 이것으로 가려내는 유형 |
|---|---|---|
| 짜기 | 요청 때 agent 에 등록돼 있던 state documentation 의 버전 | state documentation |
| 짜기에서 적용으로 | statement 마다 누가 언제 보냈는지, 원문과 인자, 결과(돌려준 row, 바뀐 row 수), 거절이나 취소면 그 문구와 오류의 종류, transaction 의 시작과 끝, 같은 때 열려 있던 다른 transaction | agent 의 planning, 동시 실행과 시간 초과 |
| 적용 | statement 마다 규칙의 이름과, 그 규칙이 몇 row 를 살펴봤고 몇 row 에서 일했는지(접근 범위는 허용과 거절, 트리거는 실행, 상태 제약은 통과와 거절). 살펴보기만 하고 일하지 않은 것도 남긴다 (@user 2026-11-27). transaction 마다 바뀐 row 의 전·후 값, 그 값의 출처, 그때의 규칙 버전. 거절돼 되돌려진 transaction 은 하려던 변화와 규칙을 어긴 row 를 남긴다 | state schema, 상태 규칙의 문장, 옮긴 SQL, 앞선 버그가 남긴 row |
| 전달 | 어느 변경을 어느 코드에 언제 보냈는지, 코드의 답(반영, 거절과 그 이유, 무응답)과 걸린 시간 | state 와 코드의 연결, 동시 실행과 시간 초과 |
| 코드 실행 | 코드가 답에 적은 "한 일"(예: 알림을 18:42:40 으로 옮김)과 결과(보냄, 실패와 그 이유) | code library |

- 서버가 이것을 남길 수 있는 이유: 규칙을 하나씩 직접 실행하고, 코드에 변경을 전하는 일도 서버가 한다.
- 일하지 않은 규칙까지 남기는 이유: 일어나지 않은 일(돌지 않은 트리거)은 state 변화로 남지 않는다. 신고가 온 뒤에 다시 실행해 알아내는 방식은 쓰지 않는다 (@user 2026-11-27). 예: "`sets.T1`: 1 row 를 살펴봤고 0 row 에서 일했다"가 남아 있으면, 휴식이 시작되지 않은 신고에서 다시 실행하지 않고 그 트리거가 후보가 된다.
- 접근 범위가 가린 row 의 수는 운영 중에 남기지 않고, 신고가 온 뒤에 요청 전 state 의 사본에서 센다. 이유: 운영 중에 세려면 쓰기마다 query 를 한 번 더 돌려야 한다. 묻는 요청의 읽기마다, 그 읽기가 이름을 댄 표의 접근 범위(A1)를 하나씩 끄고 그 사용자로 다시 보내, 돌려주는 것이 달라지는 표만 센다. 세는 것은 그 표에서 그 사용자가 볼 수 없는 row 의 수(superuser 가 읽은 row 의 수에서 그 사용자가 읽은 수를 뺀 것)다. 돌려주는 것을 바꾸지 않는 표는 세지 않는다: 다른 사용자의 row 는 어느 읽기에서나 가려진다.
- 신고와 trace 는 사용자와 시각으로 잇는다 (`trace.find_transaction`).
- 규칙의 버전은 규칙의 문장과 번역된 항목(SQL)의 sha256 앞 12자리다. 둘 가운데 하나가 바뀌면 달라진다. 고쳐지기 전의 규칙이 쓴 row 는 trace 가 그 row 에 남긴 버전과 지금의 버전을 맞대어 찾는다.
- 쓴 것(출처)은 column 마다 적는다: agent 의 statement, 트리거 part, 저장 때 트리거 part, `Owner`·`Delete` 선언, 서버 쪽 코드.
- SQL 함수의 호출은 따로 남기지 않는다. 요청 전 state 의 사본에서 그 규칙을 다시 실행하면 같은 입력으로 다시 불린다.
- 서버가 볼 수 없는 것: 코드가 앱 밖에서 실제로 한 일이다. 코드가 답에 적어 준 것만 남는다.
- 요청을 푼 agent 의 추론과 코드는 남지 않는다. agent 는 앱의 신뢰 경계 밖(agent provider)에서 돈다.
- 비밀값(token, 비밀번호)은 남기지 않는다.

## 과정 (how)

사용자가 버그의 유형을 반영해 설계를 개선하라고 했고 (@user 2026-11-27), 아래 단계는 agent 가 정한 것이다 (사용자 확인 전). 2단계의 시험을 framework 가 미리 하고 coding agent 는 진단서를 받는다는 것은 사용자가 정했다 (@user 2026-11-27). 1·2단계에도 개발자가 검토하는 자리를 두라는 것도 사용자가 정했고 (@user 2026-11-27), 그 자리는 agent 가 정했다. 예시는 "플랭크 3세트째를 체크했더니 휴식이 시작됐다"는 신고다. 실제 버그는 `sets.T1` 의 문장에 조건이 빠진 것이다.

개발자는 시험으로 알 수 없는 것만 본다: 앱이 무엇을 약속하는지와 규칙의 문장이 무엇을 뜻했는지다. 시험은 앱을 이루는 것끼리(옮긴 SQL 과 문장, 문서와 state spec, 전달 기록과 library interface) 대조할 수 있지만, 그것을 개발자의 뜻과 대조할 수는 없다. 개발자의 답은 coding agent 를 부르기 전에 받으므로, coding agent 는 정해진 진단서를 받는다. 과정은 검토 자리마다 질문과 그 질문에 대해 모은 증거를 개발자에게 넘기고 답을 받는다 (`developer.py`). 둘째 실험에서는 개발자 역할을 하는 LLM 이 답하고 (@user 2026-11-28), 그 LLM 이 보는 것과 보지 않는 것은 `../../../REQUIREMENTS.md` §평가 의 둘째 실험 줄과 `../../bug_locating/README.md` §debugging process 가 갖는다. 답이 없거나 질문의 모양에 맞지 않으면 아래의 기본값이 선다 (§정할 것).

| 단계 | 하는 일 | 담당 |
|---|---|---|
| 1 | 어디서 틀어졌는지 찾는다: 차이를 구하고, trace 를 거꾸로 따라가 후보를 낸다 | framework (코드), 확인을 쓰는 호출, 개발자 (확인 검토) |
| 2 | 후보를 확인한다: 후보의 유형마다 정해진 시험을 한다 | framework (코드), 문장만 본 호출, 요청을 푸는 agent, 개발자 (시험으로 가를 수 없는 것) |
| 3 | 진단서를 쓰고 고친다 | framework (코드), coding agent, app builder, 개발자 (고친 것 검토) |

### 1단계. 어디서 틀어졌는지 찾기

- input: 신고, trace, 앱을 이루는 것(state spec 의 규칙과 library interface 를 읽는다)
- what:
  - 차이 구하기: 확인을 쓰는 호출이 신고의 기대 결과를 확인 몇 개로 바꾼다. 코드가 신고의 사용자와 시각으로 trace 에서 그 요청의 실행을 찾고, 확인마다 거기에 대어 본다. 통과하지 못한 확인이 차이다. 요청을 다시 실행하지 않는다.
    - 확인을 쓸 수 없으면(기대 결과의 사실을 담을 column 이 없으면) state schema 를 후보로 둔다.
  - 개발자 검토: 개발자가 확인과 그 결과를 보고, 확인이 이 요청에서 앱이 했어야 하는 것을 맞게 적었는지와 그것이 앱이 약속한 결과인지 정한다 (agent 제안).
    - 틀린 확인은 개발자가 고치고, 코드가 trace 에 다시 대어 본다.
    - 약속하지 않은 결과면 버그가 아니다 (§버그의 유형 의 버그가 아닌 결론). 과정은 여기서 멈추고, 신고는 새 story 가 된다.
    - 확인을 쓸 수 없어 state schema 를 후보로 둔 경우는, 그 사실을 앱이 담아야 하는지 정한다. 담지 않아도 되면 약속하지 않은 결과다.
    - 약속한 결과인지 물을 때는 확인과 함께, statement 가 이름을 댄 표에서 고쳐지기 전의 규칙이 쓴 row(쓴 값과 그 규칙의 그때 버전과 지금 버전)도 보인다 (`checks.py` 의 `earlier_rule_rows`). 이유: 규칙이 채워 둔 캐시 값이 틀려 신고가 올 때, 그 값이 고쳐지기 전의 규칙이 쓴 것임을 모르면 앱이 약속한 값으로 읽혀 약속하지 않은 결과라는 답이 나온다 (wger 2.0 시험의 stale row 를 개발자 역할 LLM 이 세 번 가운데 한 번 그렇게 답했다).
    - 이유: 뒤의 단계는 모두 확인에서 나온 차이에서 출발하고, 앱이 무엇을 약속했는지는 개발자만 안다. 확인은 몇 줄이라 검토가 짧다.
  - 처음 틀어진 자리 찾기: 코드가 차이마다 trace 를 거꾸로 따라가, 실제와 기대가 처음 달라진 자리를 후보로 낸다. 차이의 모양마다 trace 에서 보는 것은 아래 표와 같다.
    - 실행 차례가 가장 이른 차이부터 본다. statement 가 직접 쓴 값이 이미 차이면, 그 statement 가 일으킨 트리거의 쓰기는 따로 후보로 내지 않는다.
    - state 의 확인이 가리키는 변화는 그 확인의 SELECT 가 이름을 댄 표의 변화이고, SELECT 가 row 의 key 를 글자로 대면 그 row 의 변화만이다. 그 값의 출처는 SELECT 가 돌려주는 column 을 쓴 것이다. 그런 column 이 없으면(row 의 수를 세는 확인) row 를 더하거나 지운 것이 출처다.
    - 한 차이에 후보가 둘 이상일 수 있다. 2단계가 가린다.
- output: 개발자가 검토한 확인, 차이, 후보(유형과 자리)
- 예: 차이는 `heart.rest` 에 있으면 안 되는 row 하나다. 개발자는 확인이 맞다고 본다: 플랭크에는 휴식 타이머가 없으니 휴식이 시작되지 않아야 한다. 그 row 의 출처는 이 요청의 트리거 `sets.T1` 이다. 후보는 `sets.T1` (상태 규칙의 문장, 옮긴 SQL)이다.

| 차이의 모양 | trace 에서 보는 것 | 후보 |
|---|---|---|
| 받아들임과 거절이 기대와 반대 | 오류의 종류가 동시 실행으로 인한 취소다 | 동시 실행과 시간 초과 |
| | 오류의 종류가 기기의 무응답이다 | 동시 실행과 시간 초과, 그 변경을 받을 코드 (state 와 코드의 연결) |
| | 규칙이 statement 를 거절했고, 거절을 만든 값의 출처가 이 요청이다 | 그 규칙 (상태 규칙의 문장, 옮긴 SQL), statement (state documentation, agent 의 planning) |
| | 규칙이 statement 를 거절했고, 거절을 만든 값의 출처가 앞선 transaction 이다 | 그 row (앞선 버그가 남긴 row), 그 규칙 |
| | 상태 제약이 거절했고, 그 제약을 깬 row 의 값을 이 요청의 트리거가 썼다 | 그 트리거 (상태 규칙의 문장, 옮긴 SQL) |
| | 규칙이 아니라 DB 가 statement 를 거절했다 (표의 제약, type) | state schema, statement (state documentation, agent 의 planning) |
| | 기기 쪽 코드가 runtime 변경을 거절했다 | 그 코드 (code library), statement (state documentation, agent 의 planning) |
| | statement 가 받아들여졌는데 기대는 거절이다 | 그 statement 에 실행돼 통과시킨 접근 범위와 상태 제약 (상태 규칙의 문장, 옮긴 SQL) |
| 있으면 안 되는 변화, 값이 틀린 변화 | 그 값의 출처가 이 요청의 트리거다 | 그 규칙 (상태 규칙의 문장, 옮긴 SQL). 그 규칙의 옮긴 SQL 이 library 의 SQL 함수를 부르면 그 함수도 (code library) |
| | 그 값의 출처가 이 요청의 트리거이고, 그 트리거가 읽는 표에 고쳐지기 전의 규칙이 쓴 row 가 있다 | 그 row (앞선 버그가 남긴 row), 그 규칙 |
| | 그 값의 출처가 statement 자체다 | statement (state documentation, agent 의 planning) |
| | statement 가 준 값과 저장된 값이 다르고, 그 값을 바꾼 트리거가 없다 | state schema |
| | 이 요청이 확인이 읽는 column 에 아무것도 쓰지 않았고(확인이 읽는 표의 다른 column 만 바뀌었다), 그 column 을 SQL 에 쓰는 트리거가 일했다 | 그 트리거 (상태 규칙의 문장, 옮긴 SQL). 그 규칙의 옮긴 SQL 이 library 의 SQL 함수를 부르면 그 함수도 (code library) |
| | 그 값의 출처가 앞선 transaction 이다 | 그 row (앞선 버그가 남긴 row) |
| | 그 값의 출처가 코드가 state 에 돌려 쓴 결과다 | 그 코드 (state 와 코드의 연결, code library) |
| | library interface 가 그 column 을 코드의 결과를 쓰는 column 으로 적었는데, 이 요청에서 그 코드가 쓰지 않았다 | 그 코드 (state 와 코드의 연결, code library) |
| 있어야 하는데 없는 변화 | 그 변화를 하려던 statement 나 그 transaction 이 거절되거나 취소됐다 | 그 거절을 받아들임과 거절이 기대와 반대인 경우처럼 본다 |
| | 그 column 을 채우는 트리거가 row 를 살펴봤는데 일하지 않았다 | 그 트리거 (상태 규칙의 문장, 옮긴 SQL), statement (state documentation, agent 의 planning) |
| | 그 column 을 SQL 에 쓰는 트리거가 row 에서 일했는데 확인이 읽는 row 가 바뀌지 않았다: 이미 있던 값이나 다른 값을 썼다 | 그 트리거 (상태 규칙의 문장, 옮긴 SQL). 그 규칙의 옮긴 SQL 이 library 의 SQL 함수를 부르면 그 함수도 (code library) |
| | 그 column 을 채우는 트리거가 state spec 에 있는데 살펴본 row 가 없다 | statement (state documentation, agent 의 planning) |
| | 그 변화를 하려던 statement 가 없고, 그 column 을 채우는 트리거도 없다 | statement (state documentation, agent 의 planning). 그 사실을 담을 column 이 없으면 state schema |
| | 그 변화를 하려던 statement 가 있었는데 바뀐 row 가 0개다 | row 를 가린 접근 범위 (상태 규칙의 문장, 옮긴 SQL), statement |
| | 그 column 이 library interface 가 코드의 결과를 쓰는 column 으로 적은 것이다 | 그 코드 (state 와 코드의 연결, code library) |
| 묻는 요청의 답이 틀리다 | 읽기 statement 가 돌려준 값은 기대와 맞는데 답이 다르다: 돌려준 값 가운데 하나가 기대한 값이거나, 기대한 값이 돌려준 row 의 수다 | statement 뒤의 계산 (agent 의 planning. 문서와 schema 대조가 문서의 잘못을 찾으면 state documentation). 다른 후보는 내지 않는다 |
| | 읽기 statement 가 돌려준 row 에 기대한 row 가 빠졌고, 그 row 가 표에는 있다: 요청 전 state 의 사본에서 그 표의 접근 범위(A1)만 끄고 그 읽기를 다시 보내면 돌려주는 것이 달라진다 (§trace 의 가린 row 세기) | row 를 가린 접근 범위 (상태 규칙의 문장, 옮긴 SQL), statement |
| | 읽기 statement 가 library 의 SQL 함수를 부르고, 돌려준 값이 기대와 맞지 않는다 | 그 함수 (code library), statement |
| | 읽기 statement 가 돌려준 값이 틀렸고, 그 읽기가 이름을 댄 표(확인의 SELECT 가 이름을 댄 표도)에 고쳐지기 전의 규칙이 쓴 row 가 있다. 확인의 SELECT 가 요청 전 state 에서 기대한 값을 내는지는 가르지 않는다: 그 SELECT 는 기대한 값을 원본 column 에서 셀 수 있고, agent 의 읽기는 규칙이 그 값을 채워 둔 표(캐시 column)를 읽는다 | 그 row (앞선 버그가 남긴 row), statement |
| state 는 기대대로인데 앱 밖의 결과가 다르다 | 그 변경의 전달 기록이 없거나 코드의 답이 없다 | state 와 코드의 연결 |
| | 그 변경이 전달됐고 코드가 반영했다고 답했다 | 그 코드 (code library) |

### 2단계. 후보 확인하기

- input: 후보, 차이, 신고, trace, 앱을 이루는 것(state spec, 옮긴 SQL, state documentation, minimal code library)
- what: framework 가 coding agent 를 부르기 전에 미리 한다 (@user 2026-11-27). 후보의 유형에 해당하는 시험만 한다. 시험의 모양은 둘이다. 하나는 구간 하나를 trace 에 남은 그 구간의 입력으로 다시 실행하는 것이고(규칙 끄고 다시 실행, 다시 짜 보기, 코드 다시 부르기, 혼자 다시 실행), 다른 하나는 trace 의 기록을 state spec 이 적은 것과 대조하는 것이다(나머지). 다시 실행하는 시험은 trace 에 저장된 변화를 거꾸로 적용해 되살린 요청 전 state 의 사본에서 한다. statement 를 다시 보낼 때는 trace 의 transaction 마다 그것이 시작한 시각에 시계를 멈추고, 기기에는 trace 에 남은 그 transaction 의 답을 다시 준다. 답하지 않았던 기기는 반영했다고 답한다: 혼자 다시 실행이 보려는 것이 기기가 답했을 때의 결과다. transaction 은 agent 가 하려던 대로 끝낸다: 서버가 statement 의 실패(거절, 동시 실행으로 인한 취소, 시간 초과) 때문에 되돌린 것도 COMMIT 까지 보내고, agent 가 스스로 ROLLBACK 한 것만 되돌린다. 되돌려진 채로 다시 실행하면 규칙을 끈 실행도 혼자 다시 실행도 실패를 그대로 되풀이해 차이가 사라지는지 볼 수 없다. 다시 실행에서는 기기 쪽과 서버 쪽 코드가 돌지 않으므로, 코드의 확인은 다시 실행에 대어 보지 않는다.
  - 규칙 끄고 다시 실행: 코드가 후보 규칙을 끄고 trace 의 statement 를 다시 보내, 차이가 사라지는지 본다. 거절돼야 할 statement 를 통과시킨 경우는 끌 규칙이 없어 이 시험을 하지 않는다. 다시 실행에는 사용자에게 답하는 agent 가 없으므로, 묻는 요청의 확인은 다시 보낸 읽기가 기대한 값을 돌려주는지로 대어 본다(1단계 표의 돌려준 값이 기대와 맞는 경우와 같은 셈).
  - 문장이 요구하는 것 묻기: 문장만 본 호출이 실패한 쓰기에서 그 문장이 무엇을 요구하는지 답한다(받아들임인지 거절인지, 함께 바뀌어야 하는 값). 통과시킨 규칙이 후보이면 규칙마다 묻는다. 묻는 요청의 읽기를 가린 접근 범위(A1)이면, 호출은 그 읽기와 그 사용자에게서 가려진 그 표의 row 를 보고 row 마다 문장이 그 사용자에게 보이게 하는지 답한다. 하나라도 보이게 하면 옮긴 SQL 이 한 일과 다르고, 하나도 보이게 하지 않으면 같다. 답은 셋으로 갈린다.
    - 옮긴 SQL 이 한 일과 다르다: 옮긴 SQL 이다.
    - 옮긴 SQL 이 한 일과 같고, 기대 결과와 어긋난다: 상태 규칙의 문장이 후보로 남는다. statement 도 후보이면(거절된 경우) 다시 짜 보기가 가른다. 규칙이 허용하는 다른 statement 로 기대 결과가 이뤄지면 statement 쪽이고, 이뤄지지 않으면 상태 규칙의 문장이다. 문서와 schema 대조가 문서나 state schema 의 문제를 찾았을 때도 statement 쪽이다: 틀린 문서로 짠 statement 를 규칙이 맞게 거절했다. 그 문장이 개발자가 뜻한 것인지는 아래 개발자 검토가 가린다.
    - 옮긴 SQL 이 한 일과 같고, 기대 결과와도 맞는다: 그 규칙은 틀리지 않았다. 예: 규칙이 잘못 짠 statement 를 맞게 거절했다.
  - 문서와 schema 대조: 코드가 요청 때 등록돼 있던 문서의 버전을 지금 state spec 과 대조한다. 별도 호출이 기대 결과의 사실과 statement 가 쓴 표를 state schema 와 문서에 대조해, 빠지거나 틀린 column 이나 문서의 항목을 적는다.
  - 다시 짜 보기: 요청을 푸는 agent 가 문서만 받고 같은 요청을 여러 번 다시 푼다. 대부분 같은 실패가 나면 state documentation 이고, 대부분 성공하면 agent 의 planning 이다.
  - 남은 row 찾기: 코드가 지금 규칙으로 기존 row 를 훑어 위반을 찾고, trace 에서 그 값을 쓴 규칙의 이름과 버전을 본다. 그 뒤에 고쳐진 규칙이면 같은 버전이 쓴 row 를 모두 찾는다. 후보가 규칙이면 그 규칙이 읽는 표도 같은 방법으로 본다: 맞는 규칙도 틀린 row 를 읽으면 틀린 값을 쓴다.
  - 전달 기록 대조: 코드가 state spec 의 library interface 와 trace 의 전달 기록을 대조한다. 따라야 할 코드에 변경이 가지 않았거나 코드의 답이 state 로 돌아오지 않았으면 state 와 코드의 연결이다.
  - 코드 다시 부르기: state 를 따르는 코드는 코드가 trace 에 남은 입력으로 다시 불러, 코드가 답에 적은 "한 일"을 기대와 비교한다. SQL 함수는 요청 전 state 의 사본에서 그 규칙을 다시 실행해 같은 입력으로 부르고, interface 의 설명만 본 호출이 답한 기대 출력과 비교한다. 다르면 code library 다. SQL 함수의 입력은, 사본에서 그 함수를 감싸 부를 때마다 인자와 결과를 남기게 한 뒤 요청의 statement 를 다시 보내 얻는다. 서버 쪽 코드를 다시 부르면 그 코드가 앱 밖에서 한 일(메시지 보내기)이 되풀이되므로 실행이 허락할 때만 부르고(§정할 것), 그렇지 않으면 코드가 trace 에 남긴 한 일과 쓴 값을 기대와 비교한다.
  - 혼자 다시 실행하고 빈도 세기: 코드가 같은 statement 를 다른 transaction 없이, 끝까지 다시 실행한다. statement 가 실패해 서버가 되돌린 transaction 도 agent 가 하려던 대로 COMMIT 까지 보내고, agent 가 스스로 ROLLBACK 한 transaction 만 되돌린다(다시 실행 모두의 규칙). 성공하면 동시 실행과 시간 초과다. trace 에서 같은 실패의 빈도를 세어 함께 적는다.
  - 개발자 검토: 시험으로 가를 수 없는 것만 개발자에게 간다 (agent 제안).
    - 시험을 마친 뒤 후보로 남은 것이 상태 규칙의 문장이면, 그 문장이 개발자가 뜻한 것인지 개발자가 답한다. 뜻한 것과 다르면 상태 규칙의 문장이다. 뜻한 대로면 기대가 앱이 약속하지 않은 것이다.
    - 시험을 마친 뒤 후보로 남은 것이 state schema 이면, 그 표나 column 이 개발자가 뜻한 것인지 개발자가 답한다 (@user 2026-11-29). 뜻한 것과 다르면 state schema 다. 뜻한 대로면 기대가 앱이 약속하지 않은 것이다. 이유: 문서와 schema 대조는 기대 결과와 schema 가 어긋난다는 것까지만 보이고, schema 는 규칙의 문장처럼 개발자의 뜻을 적은 state spec 의 일부라 어느 쪽이 맞는지는 시험으로 가를 수 없다. 예: `heart.sets.weight` 가 정수라 62.5 가 62 로 저장됐을 때, 무게에 소수를 허용하려 했는지는 개발자만 안다.
    - 거절돼야 할 쓰기를 받았는데 어느 문장도 거절을 요구하지 않으면, 어느 문장을 고칠지나 새 규칙을 쓸지 개발자가 정한다 (§정할 것 의 받으면 안 되는 쓰기).
    - 개발자에게 보내지 않는 것: 다시 짜 보기의 결과가 갈린 경우(다섯 번 가운데 두세 번 성공)는 진단서가 횟수와 두 유형을 함께 적고, coding agent 가 문서를 읽고 가린다. 문서를 읽으면 답이 나오는 일이다. state documentation 과 agent 의 planning 도 보내지 않는다: 문서는 state spec 에서 모델 없이 만들어 spec 과 대조하면 가려지고, planning 은 다시 짜 보기가 가린다. 동시 실행과 시간 초과도 보내지 않는다 (@user 2026-11-29): 혼자 다시 실행이 확인하고, 빈도는 진단서가 적는다.
  - 시험을 지난 후보가 여럿일 때 (agent 제안): 아래 차례에서 앞선 유형이 진단서의 답이고, 뒤의 것은 앞의 것으로 설명된 것으로 적는다. 차례는 동시 실행과 시간 초과, 앞선 버그가 남긴 row, state 와 코드의 연결, code library, state schema, 옮긴 SQL, 상태 규칙의 문장, state documentation, agent 의 planning 이다. 이유: 취소되거나 시간이 초과된 transaction 은 다시 실행에서 보이는 다른 일까지 설명하고, 옛 버전의 규칙이 남긴 row 는 그 row 를 읽고 거절한 맞는 규칙을 설명하며, 문서와 agent 의 planning 은 앱의 다른 것이 틀리지 않았을 때 남는 것이다. 같은 차례의 후보가 둘 이상이면 진단서가 모두 적고, `undecided` 가 까닭을 적는다.
- output: 후보마다 확인한 결과(유형, 자리, 증거)와 개발자의 답
- framework 가 미리 하는 이유: coding agent 가 실행마다 같은 진단서를 받으므로, 과정이 도운 양을 가려낼 수 있다. coding agent 가 시험을 스스로 골라 부르면 실행마다 과정이 달라진다. 진단서가 틀리면 coding agent 가 그대로 따를 수 있으므로, 실험은 진단서가 맞았는지를 버그마다 따로 적는다.
- 예: `sets.T1` 을 끄고 다시 실행하면 그 row 가 생기지 않는다. 문장만 본 호출은 "세트를 체크하면 휴식을 시작한다"고 답하고, 옮긴 SQL 도 그렇게 했다. 이것은 기대 결과와 어긋나, 후보로 남는 것은 문장이다. 개발자는 그 문장이 뜻한 것과 다르다고 답한다: 휴식 타이머가 있는 운동에서만 휴식을 시작하려 했다. 그래서 틀린 것은 문장이다.

### 3단계. 진단서와 고치기

- input: 차이, 후보마다 확인한 결과, 신고, 앱을 이루는 것
- what:
  - 진단서 쓰기: 코드가 확인된 유형, 자리, 증거, 고칠 것을 진단서 하나로 묶는다. 고칠 것은 그 유형이 돌아가는 app builder 의 단계와, 고쳐진 규칙의 옛 버전이 쓴 row 가 남아 있으면 그 row 다. 확인된 후보가 없으면 그렇게 적는다. 1·2단계에서 개발자가 답한 것은 증거에 함께 적는다. 버그가 아닌 결론이 나면 진단서는 원인 없이 그 결론을 적고, 고치기는 하지 않는다 (§버그의 유형).
  - 고치기: coding agent 가 진단서를 받아 무엇이 틀렸는지 답하고 고친다. 2단계의 시험을 부르는 명령은 받지 않는다 (@user 2026-11-27). 앞선 버그가 남긴 row 는 row 를 고치는 statement 를 쓴다.
  - 다시 시험하고 반영: 고친 것이 app builder 의 해당 단계를 다시 거친다. 문장과 schema 는 1단계, 옮긴 SQL 과 SQL 함수는 2단계, 문서와 state 를 따르는 코드는 3단계다. 4단계가 story 의 acceptance criteria 를 신고된 경우와 함께 다시 돌린다.
  - 개발자 검토: 고친 것은 app builder 를 다시 거치며 그 단계의 검토를 받는다. 진단서 쓰기와 고치기에는 개발자의 검토를 두지 않는다 (@user 2026-11-29): row 를 고치는 statement 도 개발자의 검토 없이 실행하고, 4단계가 acceptance criteria 를 신고된 경우와 함께 다시 돌려 고친 결과를 본다.
- output: 진단서, 고친 앱
- 예: 진단서는 "상태 규칙의 문장, `sets.T1`. 그 row 를 썼고 끄면 생기지 않으며 옮긴 SQL 은 문장대로 했다. 개발자는 그 문장이 뜻한 것과 다르다고 답했다. 고칠 것은 그 문장이다"이다. 고치기 전의 `sets.T1` 이 휴식 타이머가 없는 운동에 시작한 휴식 row 가 남아 있으면 진단서가 함께 적는다. coding agent 가 문장에 조건을 더하고, 그 row 를 지우는 statement 를 낸다.

## 신고와 진단서의 형식

이 절은 이 과정과 둘째 실험(`../../bug_locating/README.md`)의 실행 틀이 함께 기대는 약속이다 (agent 제안, 사용자 확인 전). 신고와 진단서는 둘 다 UTF-8 JSON 객체 하나인 파일이다. 아래 표에 없는 key 는 읽는 쪽이 무시하므로, 실험이 제 것을 더해도 된다. 시각은 모두 시간대가 붙은 ISO 8601 글자다.

### 유형과 자리의 이름

유형은 아래 id 로 적는다. 영문 id 는 논문이 쓰는 이름(`paper/sections/3.architecture.tex` 의 Debugging State-Centric Apps 절)을 따랐다.

| 유형 | id | 자리 (`place`) |
|---|---|---|
| state documentation | `state_documentation` | 틀린 문서 항목이 설명하는 것: column 이면 `<앱>.<표>.<column>`, 표면 `<앱>.<표>`, 허용된 쓰기나 규칙의 설명이면 그 규칙 이름 |
| agent 의 planning | `agent_planning` | `null` |
| state schema | `state_schema` | column `<앱>.<표>.<column>`. 표가 빠졌거나 틀렸으면 `<앱>.<표>` |
| 상태 규칙의 문장 | `rule_sentence` | 규칙 이름 (`sets.T1`, `across.S1`) |
| 옮긴 SQL | `rule_translation` | 규칙 이름 |
| 앞선 버그가 남긴 row | `leftover_rows` | 그 row 를 쓴 규칙의 이름. statement 가 쓴 row 면 `null`. 남은 row 는 `fix.rows` 에 적는다 |
| state 와 코드의 연결 | `state_code_connection` | library 코드의 이름 (state spec 의 App code 절에 적힌 이름, 예: `send_message`) |
| code library | `library_code` | library 코드의 이름 (`rest_notification`. SQL 함수는 괄호 없이 `estimate_1rm`) |
| 동시 실행과 시간 초과 | `concurrency_timeout` | `null` |

- `<앱>` 은 state spec 이 표 이름 앞에 붙인 접두어다 (`heart.sets` 의 `heart`). 이름은 state spec 에 적힌 글자 그대로 쓰고, 대소문자와 따옴표를 바꾸지 않는다. 두 자리가 같은지는 이 글자가 같은지로 본다.

차이의 모양도 id 로 적는다.

| 차이의 모양 | id |
|---|---|
| 있으면 안 되는 변화 | `unwanted_change` |
| 값이 틀린 변화 | `wrong_value` |
| 있어야 하는데 없는 변화 | `missing_change` |
| 받아들임과 거절이 기대와 반대인 statement | `acceptance_reversed` |
| 묻는 요청의 틀린 답 | `wrong_answer` |
| state 는 기대대로인데 앱 밖의 결과가 다른 경우 | `outside_effect` |

2단계의 시험도 id 로 적는다: `disable_and_replay`(규칙 끄고 다시 실행), `ask_sentence`(문장이 요구하는 것 묻기), `compare_documentation`(문서와 schema 대조), `recompose`(다시 짜 보기), `find_leftover_rows`(남은 row 찾기), `compare_delivery`(전달 기록 대조), `rerun_code`(코드 다시 부르기), `replay_alone`(혼자 다시 실행하고 빈도 세기).

### 신고

```json
{"format": "exoapp-report/1", "id": "heart-07", "user": "alice", "session": "default",
 "at": "2026-11-27T18:42:05+00:00", "until": "2026-11-27T18:42:31+00:00",
 "request": "Change the reps of my first bench press set to 9.",
 "answer": "Done: the first bench press set now has 9 reps.",
 "actual": "The reps are 9, and the set now has a tick time though I did not tick it.",
 "expected": "The reps are 9, and the set stays unticked with no tick time."}
```

| key | 꼭 있나 | 담는 것 |
|---|---|---|
| `format` | 있다 | `exoapp-report/1` |
| `id` | 있다 | 신고의 이름. 진단서가 이것으로 신고를 가리킨다 |
| `user` | 있다 | 요청한 앱 사용자의 id (trace 의 `user`) |
| `session` | 없어도 된다 | 서버의 session 이름 (trace 의 `session`). 있으면 그 session 의 transaction 만 본다 |
| `at` | 있다 | 사용자가 agent 에게 요청을 준 시각 |
| `until` | 없어도 된다 | agent 가 답한 시각 |
| `request` | 있다 | 사용자가 agent 에게 한 말 |
| `answer` | 없어도 된다 | 사용자가 받은 agent 의 답. 묻는 요청에는 있어야 한다: trace 는 agent 의 답을 남기지 않는다 |
| `actual` | 있다 | 사용자가 본 실제 결과 |
| `expected` | 있다 | 기대 결과 |

- 신고가 가리키는 요청의 실행은, trace 에서 그 사용자(와 `session`)의 transaction 가운데 `at` 과 `until` 사이에 시작한 것 모두와, 그 transaction 이 queue 표에 더한 row 를 서버 쪽 코드가 처리한 `code` 줄이다. `until` 이 없으면 `trace.find_transaction(events, user, at)` 이 찾는 transaction 하나이고, 그때 `at` 은 요청이 도는 동안의 시각이어야 한다.

### 진단서

```json
{"format": "exoapp-diagnosis/1", "report": "heart-07", "found": true,
 "causes": [{"kind": "rule_sentence", "place": "sets.T1",
             "evidence": ["The difference: completed_at of heart.sets s_bench1 changed from null; the expected result keeps it.", "…"],
             "fix": {"step": 1, "artifact": "state spec", "what": "The sentence of sets.T1.", "rows": []}}],
 "undecided": null, "why_not_found": null,
 "execution": {"…": "…"}, "checks": ["…"], "differences": ["…"], "candidates": ["…"], "developer": ["…"],
 "calls": ["…"], "code": {"…": "…"}}
```

| key | 담는 것 |
|---|---|
| `format` | `exoapp-diagnosis/1` |
| `report` | 신고의 `id` |
| `found` | 확인된 원인이 있으면 `true` |
| `causes` | 확인된 원인의 목록. 보통 하나이고, 첫 항목이 과정의 답이다. 둘 이상이면 과정이 가르지 못한 것이고, `undecided` 가 까닭을 적는다 (예: 다시 짜 보기가 다섯 번 가운데 두세 번 성공했다) |
| `causes[].kind`, `causes[].place` | 유형의 id 와 자리 (위의 표) |
| `causes[].evidence` | 그렇게 본 증거, 한 문장씩. 1·2단계에서 개발자가 답한 것도 여기 적는다 |
| `causes[].fix` | 고칠 것. `step` 은 고친 것이 돌아가는 app builder 의 단계(1–3, 돌아갈 단계가 없으면 `null`), `artifact` 는 고칠 것의 갈래(`state spec`, `translated rules`, `state documentation`, `library code`, `rows`, `framework`, `nothing`), `what` 은 무엇을 고칠지 한 문장, `rows` 는 고쳐진 규칙의 옛 버전이 쓴 row 가운데 남은 것(`table`, `key`, `writer`, `version`) |
| `undecided` | 원인이 둘 이상일 때 그 까닭, 아니면 `null` |
| `why_not_found` | `found` 가 `false` 일 때 그 까닭 (차이가 없었다, 후보가 모두 시험에서 빠졌다), 아니면 `null` |
| `execution` | 신고가 가리킨 실행: `user`, `transactions`(trace 의 `txn` 목록), `code_runs`, trace 의 줄 범위(`lines`) |
| `checks` | 1단계의 확인과 그 결과 (아래 §확인) |
| `differences` | 차이마다 그 확인의 id, 모양의 id, 가리키는 것(row, statement, 코드의 답) |
| `candidates` | 1단계의 후보마다 id, 유형의 id 목록(`kinds`), 자리, 그렇게 본 이유, 2단계의 시험과 그 결과(`tests`), 판정(`verdict`: 확인된 유형의 id, `ruled_out`, `undecided` 가운데 하나) |
| `developer` | 개발자가 답하는 자리마다 단계(`step`), 질문의 갈래(`kind`: `checks_right`, `promised`, `must_hold`, `meant`, `schema_meant`, `which_rule`), 물은 것(`question`), 답(`answer`), 누가 답했나(`by`: 개발자 역할 LLM 이면 `llm`, 함수로 준 개발자면 `developer` 나 그 함수가 적은 이름, 답이 없어 기본값이 섰으면 `default`) |
| `not_a_bug` | 개발자가 버그가 아닌 결론을 내렸을 때 그 결론(`not_promised`)과 까닭, 아니면 `null` |
| `calls` | 과정이 부른 모델 호출마다 호출의 이름, 모델, effort, 프롬프트의 sha256, 비용 |
| `code` | 진단서를 쓴 코드의 커밋 |

- 확인된 원인이 없으면 `found` 는 `false`, `causes` 는 빈 목록이고, `why_not_found` 가 까닭을 적는다. 그때도 `checks`, `differences`, `candidates` 는 있다.
- 개발자가 1·2단계의 검토에서 기대 결과를 앱이 약속하지 않는다고 답하면(약속하지 않은 결과, 담지 않아도 되는 사실, 뜻한 대로인 문장이나 state schema; §버그의 유형), 진단서는 `found: false`, 빈 `causes` 이고, `not_a_bug` 가 그 결론과 까닭을, `why_not_found` 가 같은 까닭을 적는다.

### 확인

확인 쓰기 호출이 쓰고, 코드가 trace 에 대어 본다. 둘째 실험은 같은 확인을 버그 없는 버전의 실행에도 대어 본다 (`../../bug_locating/README.md` §채점과 판정). 모양은 app builder 4단계의 acceptance criteria 가 쓰는 Then(`../app_builder/story_tester.py` 의 4a·4t)을 따랐고, 확인 하나는 아래 네 갈래 가운데 하나다.

| `kind` | 담는 것 | 대어 보는 것 |
|---|---|---|
| `state` | `sql`: 한 row 한 column 을 돌려주는 SELECT 하나(표는 agent 가 쓰는 이름 `<앱>.<표>`. 접근 범위를 넘어 모든 row 를 읽고, 사용자는 `me()` 대신 그 id 를 글자로 쓴다), `after`: 요청 뒤에 그 SELECT 가 돌려줄 값, 또는 그 대신 `unchanged: true`: 요청이 그 값을 바꾸지 않아야 한다. `before`(없어도 된다): 요청 전의 값. 신고가 그 값을 말할 때만 쓴다 | trace 의 변화로 되살린 요청 전과 요청 뒤의 state |
| `accepted` | `value`: 요청의 쓰기가 받아들여져야 하면 `true`, 거절돼야 하면 `false` | 요청의 마지막 쓰기가 COMMIT 됐는지 거절됐는지 |
| `answer` | `value`: agent 가 답해야 하는 짧은 값. `sql`(없어도 된다): 요청 전 state 에서 그 값을 내는 SELECT | 신고의 `answer` |
| `code` | `function`: library 코드의 이름, `did`: 그 코드가 답에 적은 한 일에 들어 있어야 하는 글 | trace 의 전달 기록과 `code` 줄의 `did` |

- 확인은 모두 `id`(`c1` 부터)와 `says`(그 확인을 말로 쓴 것)를 갖는다. 대어 본 뒤 `passed` 와 `actual` 이 붙는다.
- 기대 결과의 사실을 담을 column 이 없어 확인을 쓸 수 없으면, 그 확인 대신 `{"id": …, "cannot": "<그 사실>", "why": "…"}` 를 쓴다. 1단계는 그것을 state schema 의 후보로 둔다.
- 요청 뒤의 state 는 trace 의 변화로 되살린다: 지금 DB 의 사본에서, 요청이 시작한 뒤에 COMMIT 된 변화 가운데 요청 자신의 transaction 과 그 transaction 이 queue 표에 더한 row 를 처리한 서버 쪽 코드의 변화만 남기고 되돌린다 (`../exoapp/rewind.py` 의 `keep`).

## 쓰는 법

코드는 이 폴더에 있다. 단계마다의 파일과 함수는 각 파일의 머리말이 갖는다: 신고와 trace 에서 요청의 실행 찾기(`model.py`), 확인 쓰기와 대어 보기와 차이와 1단계의 검토(`checks.py`), 후보(`trace_back.py`), 2단계의 시험과 판정과 검토(`confirm.py`), 개발자의 자리와 개발자 역할 LLM(`developer.py`), 진단서(`diagnosis.py`), 요청 전과 뒤의 사본과 다시 실행(`db.py`), 모델 호출(`calls.py`, 지시문은 `prompts/`).

```sh
python3 -I experiments/shared/debugging/diagnose.py REPORT.json --trace TRACE.jsonl --schema SCHEMA.md \
    --rules RULES.compiled.json --dsn ADMIN_DSN --db DATABASE [--documentation DOC.md] [--bodies FOLDER] \
    [--agent FILE.py:FUNCTION] [--developer llm | FILE.py:FUNCTION] [--rerun-server-code] \
    [--out DIAGNOSIS.json] [--keep-copies]
```

- `--developer` 는 1·2단계의 검토 질문에 답하는 쪽이다. `llm` 이면 개발자 역할 LLM(`developer.py` 의 `llm`, 지시문 `prompts/developer.md`)이 질문마다 한 번 불려 답하고, `FILE.py:FUNCTION` 이면 그 함수가 `developer(question, context)` 로 답한다(질문과 답의 모양은 `developer.py` 의 머리말). 주지 않으면 §정할 것 의 기본값이 선다. Python 에서는 `diagnose(..., developer=, texts=)` 이고, `texts` 는 개발자에게 줄 앱의 파일(state spec, 옮긴 SQL, 문서의 글)이다: 주지 않으면 state spec 파일과 translated rules 에서 만든다.

- 들어가는 것: 신고(§신고), 서버의 trace 파일, 그 앱의 지금 state spec 과 translated rules, 앱의 PostgreSQL 에 superuser 로 닿는 연결과 앱의 DB 이름. 배포 폴더(`../app_builder/deploy.py`)에는 `schema.md`, `rules.compiled.json`, `agent_description.md`, `server/trace.jsonl` 이 있다. 요청 때 등록돼 있던 문서는 trace 가 그 파일과 sha256 을 남기므로, 파일이 옮겨졌을 때만 `--documentation` 을 준다. 서버 쪽 코드의 몸통 폴더는 `--bodies` 로 준다.
- 과정은 앱의 DB 를 `CREATE DATABASE … TEMPLATE` 로 베끼므로, 그 DB 에 다른 연결이 없어야 한다: 서버를 멈추거나, pg_dump 로 만든 사본을 DB 로 준다. 사본은 끝나면 모두 지운다(`--keep-copies` 면 남긴다).
- `--agent` 는 다시 짜 보기에서 요청을 푸는 agent 다(`confirm.Agent`: 요청, 문서, 사본에서 그 사용자로 statement 를 보내는 `execute` 를 받고 사용자에게 줄 답을 돌려주는 함수). 주지 않으면 그 시험은 하지 않는다.
- `--rerun-server-code` 를 주면 서버 쪽 코드를 trace 에 남은 입력으로 다시 부른다(§정할 것).
- 나오는 것: 진단서(§진단서, 기본은 신고 옆의 `<신고>.diagnosis.json`), 사람이 읽는 Markdown(`.md`), 모델 호출의 프롬프트와 답(`.prompts.jsonl`). 표준 출력에는 유형과 자리 한 줄을 낸다.
- Python 에서는 `diagnose.diagnose(report, events=, schema=, rules=, admin_dsn=, db=)` 가 진단서를 dict 로 돌려준다. 진단서의 확인을 다른 실행에 대어 보는 것(둘째 실험이 버그 없는 버전의 실행에 대어 보는 것)은 `checks.evaluate_run(checks, report, events, schema=, rules=, admin_dsn=, db=)` 이다. 여기서 `report` 는 그 실행의 요청을 가리키는 신고다(사용자와 시각).
- 시험: `tests/test_debugging.py`(머리말에 돌리는 명령). Heart 시험 앱 확인(아홉 유형과, 그 아홉이 지나지 않는 경로)은 `heart_check.py --dsn ADMIN_DSN --out DIR` 이고, 그 앱과 버그는 `heart_scenarios.py` 가 갖는다.

## 구현 상태

- 있는 것:
  - statement 마다의 간단한 로그(원문, 성공 여부, 거절 문구, row 수; `../exoapp/server.py` 의 `record`), 거절 문구에 든 규칙 이름(`../exoapp/agent_interface.py` 의 `message`), agent 없이 다시 실행하기(`../app_builder/runtime_tester.py` 의 `replay`), 고른 규칙만 다시 옮기기(`../app_builder/rule_checker.py` 의 `among`).
  - §trace 의 기록 전부: 적용 구간(statement, 규칙마다 살펴본 row 와 일한 row, 바뀐 row 의 전·후 값과 쓴 것과 규칙 버전, 되돌려진 transaction 이 하려던 변화와 규칙을 어긴 row, 겹친 transaction), 짜기 구간의 문서 버전, 전달 구간(기기에 보낸 변경과 답과 걸린 시간, 서버 쪽 코드의 처리), 코드가 답에 적은 한 일. 켜는 법, 파일의 자리와 모양, 한계는 `../exoapp/README.md` §trace 가 쓴다 (`../exoapp/trace.py`; 기본은 꺼짐).
  - 요청 전과 뒤의 state 의 사본(`../exoapp/rewind.py` 의 `restore_before`, 요청 뒤는 `keep`): 지금 DB 의 사본에서 그 요청이 시작한 뒤에 COMMIT 된 변화를 최신 것부터 거꾸로 되돌린다.
  - 1·2단계와 3단계의 진단서 쓰기(§쓰는 법). 개발자의 검토 자리는 `developer` 입구로 두었다: 과정이 검토 질문마다 증거와 함께 개발자에게 묻고 답을 받는다. 둘째 실험에서는 개발자 역할 LLM 이 답한다(`../../bug_locating/README.md` §debugging process). 입구에 아무것도 주지 않으면 기본값이 대신한다: 확인은 확인 쓰기 호출이 쓴 그대로, 기대 결과는 앱이 약속한 것, 시험을 마친 뒤 남은 상태 규칙의 문장은 틀린 것. 답한 쪽은 진단서의 `developer` 와 증거에 `by` 로 적힌다.
  - 모델 호출은 `calls.py` 의 다섯이고, 모두 `claude -p` 로 부르는 claude-opus-5-5, effort high 다. 확인 쓰기, 문장이 요구하는 것 묻기, 문서와 schema 대조, 기대 출력 묻기(코드 다시 부르기에서 SQL 함수의 interface 의 설명만 보고 주어진 인자의 출력을 답한다), 개발자 역할 LLM(검토 질문마다 한 번)이고, 모두 `../../bug_locating/README.md` 의 LLM 호출 표에 있다.
  - Heart 시험 앱 확인 (`heart_check.py`, 2026-11-27): 시험 fixture `heart` 와 `heart_device`(`../exoapp/tests/fixtures/pg/`)에 유형마다 버그 하나를 넣고, 그 버그를 드러내는 요청의 statement 를 agent 없이 사용자 alice 로 보내 trace 를 만든 뒤 신고에서 진단서까지 돌렸다. 모델 호출은 실제로 불렀고, 다시 짜 보기의 agent 는 시나리오마다 정해 둔 statement 를 보내는 대역이다. casablanca 의 PostgreSQL 16 에서 main 의 593f5f60 으로 아홉 모두 진단서의 첫 원인이 넣은 버그의 유형과 자리였다(호출 21번). 진단의 코드가 같은 앞의 두 번(d680fda3, a4a8facb)도 아홉 모두 맞았다. 그보다 앞의 첫 번(6014a462)에서는 일곱이 맞았고, 그 실행을 본 뒤 두 곳을 고쳤다: 확인을 쓸 수 없다는 확인에서 비롯한 state schema 의 후보가 문서와 schema 대조가 찾은 자리를 받게 했고, 문장이 요구하는 것 묻기에는 앱이 쓰기 때 계산하는 값(지금 시각)을 정확한 값이 아니라 채워졌는지로 보라고 하고 시각은 2초 안이면 같다고 보게 했다. 시나리오와 과정을 같은 agent 가 만들었으므로, 이것은 기능 확인이고 효과의 측정이 아니다(측정은 둘째 실험). 결과는 casablanca 의 `/data/users/hyunwoojung/work/sp128-proc/heart-check-<커밋>/` 에 시나리오마다의 trace, 신고, 진단서와 `results.json` 으로 있다.

    | 유형 | 넣은 버그 | 진단서의 첫 원인 |
    |---|---|---|
    | state documentation | 등록한 문서가 사용자가 휴식이 끝나는 시각을 바꿀 수 있다고 한다(state spec 은 더하고 지우기만 허락한다) | state documentation, `rest.A2` |
    | agent 의 planning | 없음: agent 가 다른 세트의 reps 를 바꿨다 | agent 의 planning |
    | state schema | `heart.sets.weight` 가 정수다 | state schema, `heart.sets.weight` |
    | 상태 규칙의 문장 | `sets.T1` 의 문장이 세트가 바뀔 때마다 `completed_at` 을 찍는다 | 상태 규칙의 문장, `sets.T1` |
    | 옮긴 SQL | `sets.S1` 의 옮긴 SQL 이 weight 만 보고 reps 를 보지 않는다 | 옮긴 SQL, `sets.S1` |
    | 앞선 버그가 남긴 row | 고치기 전의 `sets.T2` 가 새 세트를 모두 체크했고, 그 세트가 남아 있다 | 앞선 버그가 남긴 row, `sets.T2` |
    | state 와 코드의 연결 | `send_message` 의 몸통이 status 가 `pending` 인 row 를 찾는데 앱은 `queued` 로 넣는다 | state 와 코드의 연결, `send_message` |
    | code library | 기기 쪽 코드가 휴식 알림을 옛 끝 시각에 건다 | code library, `rest_notification` |
    | 동시 실행과 시간 초과 | 없음: bob 의 transaction 이 alice 의 것이 열려 있는 동안 COMMIT 됐다 | 동시 실행과 시간 초과 |

  - 개발자 역할 LLM 을 켠 Heart 확인 (`heart_check.py --developer llm`, 2026-11-28, e20029ec, `heart-check-dev-e20029ec1195/`): 아홉 시나리오에, 거절됐어야 할 쓰기를 규칙 셋(`sets.A2`, `sets.S1`, `across.S1`)이 통과시키고 어느 문장도 거절을 요구하지 않는 시나리오(`rule_sentence_lets_through`, 버그는 `sets.S1` 의 문장에서 "reps 가 음수가 아니다"를 지운 것)를 더해 열을 돌렸다. 열 모두 진단서의 첫 원인이 넣은 버그였다(호출 50번). 더한 시나리오에서 개발자 역할 LLM 은 고칠 문장으로 `sets.S1` 을 골랐다. 정해 둔 답으로 도는 시험(`tests/test_debugging.py`)에서는 개발자가 없으면 그 시나리오의 진단서가 세 규칙을 모두 원인으로 적고 첫째가 `sets.A2` 라 틀린다: wger 1.0 의 trial 이 틀린 모양이다.
  - wger 1.0 의 trial 버그(`manager_set.S1` 의 "at most 6" 을 지운 문장 버그)를 개발자 역할 LLM 을 켜고 둘째 실험의 과정 조건으로 다시 돌렸다(2026-11-28, `../../bug_locating/run.py retrace`, `code … process --under rerun --trial-scripts`, `grade`; 0bf6a8c9). 진단서의 첫 원인이 `manager_set.S1`(상태 규칙의 문장)이었고(과정의 호출 7번, 58초), 개발자 역할 LLM 은 통과시킨 두 규칙 가운데 `manager_set.S1` 을 골랐다. coding agent 도 같은 유형과 자리를 답하고 고쳐, 채점은 찾음·고침·진단서 맞음·확인 맞음이었다. 기본값으로 돈 trial 의 진단서는 `manager_set.A2` 를 첫 원인으로 적어 틀렸다. 개발자 역할 LLM 과 coding agent 는 둘 다 지워진 상한을 state spec 의 근거 표시(basis)와 wger 의 공개 코드에 대한 지식에서 짐작했다 (`../../bug_locating/README.md` §타당성 위협).
  - 아홉 시나리오가 지나지 않는 경로의 Heart 확인 (`heart_check.py --developer llm`, 2026-11-28, main 의 d208a2cd 와 `experiments/shared` 가 같은 35d657ae, `heart-check-35d657ae/` 는 casablanca 의 `/data/users/hyunwoojung/work/sp128-d26/` 에 있다): `heart` fixture 에 library 의 SQL 함수 `estimate_1rm` 을 더한 두 시나리오와 묻는 요청의 틀린 답 세 경로의 시나리오다. 다섯 모두 진단서의 첫 원인이 넣은 버그였다(호출 23번). 앞의 열 시나리오처럼 기능 확인이고 효과의 측정이 아니다.

    | 시나리오 | 넣은 버그 | 진단서의 첫 원인 |
    |---|---|---|
    | `library_code_sql` | `estimate_1rm` 이 reps 를 30 으로 정수 나눗셈해, 트리거 `sets.T3` 가 채우는 `e1rm` 이 무게 그대로다 | code library, `estimate_1rm` (`sets.T3` 는 끄고 다시 실행해도 차이가 남아 빠졌다) |
    | `library_code_sql_read` | 같은 함수를 agent 의 읽기가 부른다 | code library, `estimate_1rm` |
    | `wrong_answer_hidden` | `sets.A1` 의 옮긴 SQL 이 체크한 세트만 보인다 | 옮긴 SQL, `sets.A1` (가린 row 3개 가운데 문장이 보이게 하는 것이 2개) |
    | `wrong_answer_leftover` | 고치기 전의 `sets.T2` 가 체크해 둔 세트를 사용자가 센다 | 앞선 버그가 남긴 row, `sets.T2` |
    | `wrong_answer_planning` | 없음: agent 가 8 을 읽고 9 라고 답했다 | agent 의 planning |

    이 시나리오들을 정해 둔 답으로 돌리는 시험을 처음 만들었을 때, 고치기 전의 코드는 둘에서 틀렸다. 접근 범위가 가린 row 는 읽기가 돌려준 row 의 수로 쟀기 때문에 count 하나를 돌려주는 읽기에서는 늘 0개였고, 거꾸로 거르지 않는 읽기에서는 다른 사용자의 row 때문에 그 표의 A1 이 늘 후보가 됐다. 그 후보도 규칙 끄고 다시 실행에서 늘 빠졌다: 다시 실행에는 답이 없어 묻는 요청의 확인을 대어 볼 수 없었고, 문장이 요구하는 것 묻기는 쓰기만 물었다. 읽기가 부르는 SQL 함수는 후보가 되지 않았다. 이 셋을 고쳤고(§과정 의 1단계 표와 2단계), 돌려준 값이 기대와 맞는 읽기에서는 다른 후보를 내지 않게 했다. 실제 호출의 실행에서, `wrong_answer_leftover` 의 문서와 schema 대조는 `heart.sets` 의 문서에 다른 사용자의 세트가 보인다는 설명이 없다고 적었다. agent 의 표에는 그 사용자의 세트만 있으므로 틀린 지적이고, state documentation 도 확인된 원인이 됐지만 앞선 버그가 남긴 row 가 차례에서 앞서 진단서의 답은 맞았다.
  - 옮긴 wger 2.0 의 시험(`../../bug_locating/run.py trial`, 2026-11-28)에서 드러난 과정의 결함 셋과 고친 것 (진단서 여섯 가운데 셋이 틀렸다; 원인은 과정의 코드였다):
    - `lib-01`(code library; `user_last_activity` 가 `user_id` 대신 `workout_id` 를 봄): 트리거 `manager_workoutsession.T1` 은 row 에서 일했지만 이미 있던 값을 다시 써서 확인이 읽는 row 가 바뀌지 않았다. 1단계는 row 를 살펴보고 일하지 않은 트리거만 후보로 냈으므로 그 트리거와 그것이 부르는 함수가 후보에 없었고, statement 만 따진 진단서가 state documentation 이라 했다. 고친 것: 그 column 을 SQL 에 쓰는 트리거는 일했어도 후보다(`trace_back.py` 의 `quiet_triggers`; 확인이 읽는 표의 다른 column 만 바뀐 경우도 같다). 그러자 함수 다시 부르기가 막혔다: wger 의 SQL 함수는 매개변수를 함수 이름으로 부르는데(`user_last_activity.user_id`) 호출을 기록하려고 함수 이름을 바꾸면 그 이름이 없는 표가 되어 다시 실행한 요청이 실패했다. 이름을 바꾼 함수를 원래 정의에서 새 이름으로 제자리에서 다시 만든다(`confirm.py` 의 `rerun_sql_function`).
    - `stale-01`(앞선 버그가 남긴 row; 옛 `manager_workoutlog.T1` 이 캐시 column 에 `CURRENT_DATE` 를 씀): 확인을 쓰는 호출이 기대한 값을 원본 column 에서 셈하는 SELECT 를 써서 그 SELECT 가 요청 전 state 에서도 기대한 값을 냈고, 1단계는 "데이터가 이미 답을 준다"고 보아 앞선 버그가 남긴 row 를 후보로 내지 않았다(그 SELECT 는 agent 가 읽은 캐시 column 을 읽지 않는다). 고친 것: 읽기가 이름을 댄 표도 늘 본다(`trace_back.py` 의 `candidates`, 묻는 요청의 틀린 답). 고친 코드로 다시 진단하자 한 번은 개발자 역할 LLM 이 캐시를 앱이 약속한 값으로 읽었다(spec 이 지우기가 캐시를 안 고친다고 적는다): 약속한 결과인지 물을 때 그 표들의 고쳐지기 전의 규칙이 쓴 row 도 보인다(`checks.py` 의 `earlier_rule_rows`).
    - `conc-01`(동시 실행): 서버가 statement 의 실패(여기서는 동시 실행으로 인한 취소)로 되돌린 transaction 을 다시 실행이 ROLLBACK 으로 끝내, 혼자 다시 실행해도 요청이 실패했다. agent 가 스스로 ROLLBACK 한 transaction 만 되돌린다(`db.py` 의 `replay`, `agent_rolled_back`). 규칙 끄고 다시 실행도 같은 다시 실행을 쓰므로, 거절된 transaction 이 규칙을 끄면 통과하는지도 이제 본다.
    - Heart 시나리오를 셋 더했다(`library_code_sql_unchanged`, `wrong_answer_leftover_cache`, `concurrency_timeout_at_statement`; 시험은 `tests/test_debugging.py`, 고치기 전 코드로는 셋 모두 실패한다). 시나리오의 규칙과 함수는 wger 와 같은 모양으로 만들었다: 다른 표를 쓰는 트리거, 매개변수를 함수 이름으로 부르는 SQL 함수, 같은 사용자의 둘째 session(`alice~rival`; 신고가 자기 session 을 가리킨다).
    - 고친 과정(b52d54c9; 돌린 것은 main 에 올리기 전의 같은 코드)으로 그 여섯을 같은 trace 로 개발자 역할 LLM 을 켜고 다시 진단했다(`run.py code … process --no-session --scripts trial/wger_2_0.json`, 요청을 푸는 agent 는 시험의 대본): 여섯 모두 진단서의 첫 원인이 넣은 버그의 유형과 자리였다(진단 여섯 번 27회 호출; 맞았던 셋도 그대로 맞았다). 과정의 코드를 고치는 중간 판(b87e1e49 와 746f4fd9, 올리기 전의 같은 코드)으로 돈 같은 진단에서는 `stale-01` 이 한 번 약속하지 않은 결과로 끝났고(위), 증거를 더한 뒤 `stale-01` 은 세 번 모두 맞았다. Heart 확인은 18 시나리오(이전 열다섯과 이 셋) 모두 맞았다(호출 87번, 개발자 역할 LLM 을 켬). 이 여섯은 과정을 고치는 데 썼으므로 다듬기용이고 측정에서 뺀다(`../../bug_locating/refinement/wger_2_0.json`). 개발자 역할 LLM 의 답은 실행마다 다를 수 있으므로, 여섯의 맞음은 몇 번의 실행에서 본 것이다.
- 없는 것:
  - 사람 개발자가 1·2단계의 검토 질문에 답하는 화면: 지금은 함수(`--developer`)로만 답을 받는다.
  - 3단계의 고치기와 다시 시험하기: coding agent 를 부르는 일과, 고친 것을 app builder 의 해당 단계에 다시 넣는 일.
  - 다시 짜 보기에서 요청을 푸는 agent: 과정은 그 agent 를 함수로 받기만 한다(`--agent`). 첫째 실험의 agent 를 잇는 일은 둘째 실험의 실행 틀이 한다.
  - 기기 쪽 코드를 서버에서 다시 부르는 것(§정할 것 의 기본값).
  - trace 가 남기지 못하는 것: 한 문장 안에서 DB 가 실패한 경우(트리거 몸통의 오류, 표의 제약)의 규칙 수와 변화(그 문장의 오류만 남고, 접근 범위의 거절과 COMMIT 때 상태 제약의 거절은 거절이 수와 변화를 싣는다), 접근 범위(A1)가 가린 row 의 수(신고 뒤에 사본에서 센다), 서버를 거치지 않고 DB 에 쓴 것, library interface 가 코드마다 답에 적을 것을 정하는 선언(답의 선택 항목 `did` 만 있다).
- 진행은 research-radar task-tree `SP.128.9`.

## 정할 것

아래 기본값은 사용자가 검토하기 전에 agent 가 낸 제안이다.

- **다시 짜 보기를 몇 번, 어느 agent 로 하나**
  - (기본) 신고된 요청을 푼 것과 같은 agent 로 다섯 번. "대부분"은 다섯 가운데 넷 이상이다.
  - 개발자가 정한 기준 agent 로 한다. 사용자의 agent 를 개발자가 다시 돌릴 수 없는 경우다.
- **받으면 안 되는 쓰기를 받은 경우에 어느 규칙을 가리키나**
  - (기본) 그 statement 를 통과시킨 규칙을 모두 후보로 두고, 문장만 본 호출이 규칙마다 답한다. 어느 문장도 거절을 요구하지 않으면, 어느 문장을 고칠지나 새 규칙을 쓸지는 개발자가 2단계 검토에서 정한다: 개발자가 고른 규칙 하나(또는 새 규칙)가 진단서의 원인이 된다. 답이 없으면 진단서는 통과시킨 규칙을 모두 적고 `undecided` 가 그 까닭을 적는다.
- **기기 쪽 코드를 어디서 다시 부르나**
  - (기본) 서버에서는 다시 부를 수 없다. 기기 쪽 코드의 버그는 코드가 답에 적은 "한 일"로만 가리킨다.
  - 기기의 앱이 받은 변경을 기기에서 다시 실행해 결과를 보내는 기능을 둔다.
- **서버 쪽 코드를 다시 부르나**
  - (기본) 실행이 허락할 때만 부른다(`--rerun-server-code`). 다시 부르면 그 코드가 앱 밖에서 한 일(메시지 보내기, 결제)이 되풀이된다. 부르지 않으면 코드가 trace 에 남긴 한 일과 쓴 값을 기대와 비교하는 것으로만 가린다.
  - 늘 부른다. 앱 밖의 일이 실제로 일어나지 않는 환경에서만 그럴 수 있다(둘째 실험의 casablanca 안 받는 프로그램).
- **코드가 답에 적는 "한 일"의 모양**
  - (기본) library interface 가 코드마다 답에 적을 것을 정한다(예: 알림을 옮긴 시각). 코드가 그것을 적지 않으면 code library 의 버그는 trace 에서 보이지 않는다.
  - (지금 prototype) 답에 선택 항목 `did`(글이나 JSON 하나)를 더했고, 코드가 적지 않으면 비어 있다. interface 가 코드마다 `did` 의 모양을 정하는 선언은 아직 없다.
  - 적지 않는다. code library 는 "state 는 맞고 전달도 됐다"는 것으로만 가리킨다.
- **state 변화를 얼마 동안 저장하나**
  - (기본) 정하지 않았다. 저장한 기간보다 오래된 요청은 요청 전 state 를 되살릴 수 없고, 앞선 버그가 남긴 row 의 출처도 찾을 수 없다.
  - (지금 prototype) trace 파일은 줄지도 지워지지도 않는다. 요청 전 state 의 사본은 파일에 든 변화 가운데 그 요청 뒤의 것을 되돌려 만든다.
- **기대 결과를 확인으로 바꾸는 방법**
  - (기본) app builder 4단계가 acceptance criteria 의 기대 결과를 확인으로 바꾸는 방법을 쓴다. 묻는 요청은 차이가 답의 값까지만 구해지고, 어느 row 가 빠지거나 더 들어갔는지는 1단계가 읽기 statement 가 돌려준 row 에서 찾는다.
- **1·2단계에서 개발자가 검토하는 자리**
  - (기본) 1단계는 확인과 그 결과(확인이 기대 결과를 맞게 적었는지, 틀리면 고친 확인; 약속한 결과인지; 확인을 쓸 수 없을 때 그 사실을 앱이 담아야 하는지), 2단계는 후보로 남은 규칙의 문장이나 state schema 가 뜻한 것인지, 거절을 요구하는 문장이 없을 때 어느 규칙의 문장을 고칠지다 (동시 실행·시간 초과의 빈도는 묻지 않는다, @user 2026-11-29). 버그가 아닌 결론은 이 검토에서 개발자가 내린다. 개발자가 답하지 않으면 그 자리마다 기본값이 선다: 확인은 쓴 그대로, 기대 결과는 앱이 약속한 것, 남은 문장이나 state schema 는 뜻한 것과 다른 것, 거절을 요구하는 문장이 없으면 통과시킨 규칙을 모두 적음.
  - (지금 prototype) 과정이 질문마다 증거와 함께 `developer` 함수에 묻는다(`developer.py`). 둘째 실험에서는 개발자 역할 LLM 이 답한다 (@user 2026-11-28).
  - 다시 짜 보기의 결과가 갈린 경우도 개발자에게 보낸다.
  - 2단계에는 검토를 두지 않는다. 규칙의 문장이 뜻한 것인지는 3단계에서 개발자가 고친 문장을 검토할 때 가린다. 대가: 문장이 뜻한 대로였으면, coding agent 가 맞는 문장을 고친 뒤에야 버그가 아닌 결론이 난다.
- **trace 의 비용**
  - (기본) 측정하지 않았다. 쓰기마다 바뀐 row 의 전·후 값을 한 번 더 쓰고, statement 마다 규칙의 결과를 남긴다.
  - (잰 것) casablanca 의 PostgreSQL 16, `heart` fixture 의 UPDATE 한 번이 입구를 거쳐 2.0 ms 에서 3.2 ms 가 되었다(2026-11-27, 300번씩 두 번). 쓰기마다 입구가 설정을 한 번 더 읽는 왕복이 든다.
