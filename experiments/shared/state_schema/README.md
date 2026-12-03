# state spec 쓰는 법

> 새 앱을 만드는 개발자와 기존 앱을 옮기는 LLM 이 같이 지키는 기준이다 (@user 2026-10-28, 옮기기를 LLM 이 쓰는 것은 2026-10-29; `../../../REQUIREMENTS.md` §평가 의 원칙 7). 실험에서 state spec 을 쓰는 agent(새 앱의 개발자 agent, 옮기기의 LLM)에게는 이 문서를 그대로 준다. 이 문서는 형식 전체를 담고, 실험이 그 가운데 어느 부분을 쓸지는 따로 정한다 (`../../../REQUIREMENTS.md` §목표). state spec 을 쓰는 단계와 그 앞뒤 단계(새 앱 만들기와 옮기기)는 `../app_builder/README.md` 가 갖는다.

## state spec 의 구성

자동 처리 규칙(Automation rules)은 데이터가 바뀔 때 앱이 자동으로 수행할 추가 변경을 정한다. 예를 들어 세트를 완료로 표시하면 완료 시각을 기록하고 해당 운동의 휴식을 시작한다. 상태 제약(State constraints)은 변경을 마친 상태가 만족해야 하는 조건을 정한다. 이 문서의 파일 형식에서 `**Triggers**`는 자동 처리 규칙을 담는 기존 표시이고, DB 구현 장치인 trigger와 구분한다. 논문은 조회 범위 규칙(Visibility rules)과 접근 권한 규칙(Access rules)을 나누어 설명하고, 파일의 `**Access**`는 둘을 함께 담는다.

state spec 은 Markdown 문서 하나다. state spec 은 state schema 와 상태 규칙으로 이뤄진다: state schema 는 표마다의 한 줄 설명과 column 의 뜻이고, 상태 규칙은 표마다의 접근 범위(Access)·자동 처리 규칙(Automation rules)·상태 제약(State constraints)과 표 사이 상태 제약이다. minimal code library 와 skill 도 state spec 에 적는다 (`../../../REQUIREMENTS.md` §논문 서술 의 용어 줄). 앱의 state 를 담는 표마다 항목을 하나씩 쓰고, 표 항목들 뒤에 표 사이 상태 제약, minimal code library, skill, 범위 밖을 차례로 둔다. 표는 stored 표와 runtime 표를 다 든다. 둘 다 서버의 같은 DB 에 있고, 값이 바뀌었을 때 일어나는 일로 가른다 (`../../../REQUIREMENTS.md` §논문 서술 의 runtime state 줄). stored 표의 값은 바뀌면 DB 안에서 끝난다. runtime 표의 값은 앱의 돌고 있는 부분(사용자 기기의 앱, 또는 서버에서 계속 도는 코드)이 따르므로, 바뀌면 그 동작도 바뀌어야 한다. 예: `heart.rest` 의 휴식이 끝나는 시각이 바뀌면 기기에 걸린 휴식 끝 알림도 옮겨져야 한다. 그래서 runtime 표에 쓴 것은 그 동작을 맡은 쪽이 반영한 뒤에 COMMIT 된다. 따라 움직이는 동작이 없는 표는 앱이 돌 때만 쓰는 값(방금 체크한 세트)이라도 stored 로 쓰고, 서버 쪽 코드가 COMMIT 뒤에 처리하는 queue 표도 stored 로 쓴다. runtime 표 가운데 화면이 따르는 state(지금 열린 화면 등)를 담는 것은 UI 표다.

| 부분 | 담는 것 | 파일에서 |
|---|---|---|
| 시간대 | 날짜와 시각이 어느 시간대 기준인지: 앱 하나의 시간대, 또는 사용자마다의 시간대를 담은 column | 제목 다음 줄 `**Time zone**` |
| 표 | 이름, stored 인지 runtime 인지(runtime 이면 UI 표인지), row 하나가 담는 정보 | `## <앱 접두어>.<표> · stored`(또는 `· runtime`, `· runtime, ui`)와 그 아래 한 줄 |
| column | column 마다 뜻, 저장 모양, 누가 쓰는지 | column 표 |
| 선언 | 여러 표에 똑같이 붙는 앱 동작 둘: 사용자가 더한 row 의 주인 column 을 앱이 채우는 것, 사용자가 지운 row 를 남기고 지운 시각만 적는 것 | `**Owner**`, `**Delete**` |
| Sync policies | 같은 state 에 여러 쓰기가 만날 때: runtime 변경을 기기가 반영하기를 얼마나 기다릴지(runtime sync policy), 기기에 복사해 offline 에서 쓰게 할지와 다시 연결됐을 때 어느 값을 남길지(offline conflict policy), 다른 transaction 이 바꾸고 아직 COMMIT 하지 않은 row 를 statement 가 얼마나 기다릴지(lock wait policy), 여러 사용자의 동시 transaction 이 부딪혔을 때 어떻게 할지(concurrency policy) (설계만, §Sync policies) | `**Sync**` |
| 접근 범위 | 사용자 쪽이 그 표에서 읽고 쓸 수 있는 것과 쓰기의 조건 | `**Access**` |
| 자동 처리 규칙 | 데이터가 바뀔 때 앱이 자동으로 수행할 추가 변경 | `**Triggers**` |
| 상태 제약 | 변경을 마친 상태가 만족해야 하는 조건 | `**State constraints**` |
| Keys | row 하나가 key 하나인 표(앱 설정 등)의 key | `**Keys**` |
| 표 사이 상태 제약 | 여러 표를 읽는 상태 제약 | `## State constraints across tables` |
| minimal code library | state spec 으로 나타낼 수 없어 코드가 맡는 일. 함수마다 SQL 함수인지, state 를 따르는 코드(서버 쪽·기기 쪽)인지 | `## App code` |
| skill | 사용자의 agent 가 푼 요청에서 저장한 함수나 조작 순서 | `## Skills` |
| 범위 밖 | 앱이 하지 않는 일과 그 이유 | `## Out of scope` |

시간대는 문서에 한 번 쓰고, 표부터 Keys 까지가 표 항목 하나를 이룬다. 선언은 그 동작을 하는 표에만, Keys 는 row 하나가 key 하나인 표에만 둔다. 파일의 정확한 모양은 §파일 모양 에, 다 쓴 항목 하나는 §완성된 항목 하나 에 있다.

## 쓰기가 지나는 차례

사용자 쪽 statement 는 사용자의 agent 나 앱 화면이 보내는 statement 이고, 앱의 쓰기는 자동 처리 규칙의 동작과 minimal code library 의 함수가 하는 쓰기다. 쓰기의 조건은 사용자 쪽 쓰기가 지켜야 하는 조건이다(§접근 범위). ExoApp 은 사용자 쪽 statement 를 받을 때마다 아래 차례로 다룬다.

| 차례 | 언제 | 무엇을 보나 | 결과 |
|---|---|---|---|
| 1. 접근 범위 | statement 가 들어오자마자, 자동 처리 규칙보다 먼저 | 그 사용자가 그 row·column 을 읽거나 쓸 수 있는지, 쓰기가 쓰기의 조건을 지키는지 | 그 사용자가 볼 수 없는 row 는 그 statement 에 없는 것과 같다(읽기에 나오지 않고 쓰기도 닿지 않는다). 볼 수 있는 row 에 접근 범위 밖의 쓰기를 하면 그 statement 를 거절한다. 선언이 있는 표에서는 여기서 선언의 동작도 한다: 더하는 row 의 주인 column 을 채우고(쓰기의 조건은 채운 값을 본다), 지울 수 있는 row 를 지우는 쓰기는 row 를 남기고 지운 시각을 적는 쓰기로 바꾼다(§선언) |
| 2. 자동 처리 규칙 | 접근 범위를 지난 쓰기마다, 같은 statement 안에서 | 그 쓰기가 자동 처리 규칙의 조건에 맞는지 | 조건에 맞으면 앱이 그 동작을 한다 |
| 3. 저장 때 자동 처리 규칙 | transaction 을 COMMIT 할 때, 상태 제약보다 먼저 | 그 transaction 이 바꾼 row 들이 어느 묶음에 드는지 | 바뀐 묶음마다 한 번 앱이 그 동작을 한다. 그 동작의 쓰기도 2번의 자동 처리 규칙을 거친다 |
| 4. 상태 제약 | transaction 을 COMMIT 할 때, 저장 때 자동 처리 규칙 뒤에 | 끝난 state 가 상태 제약을 지키는지 | 상태 제약을 깬 row 가 새로 생겼으면 그 COMMIT 을 거절한다 |

- 읽기는 1번에서 끝난다. ExoApp 은 그 사용자가 볼 수 있는 row 와 column 만 바로 돌려준다.
- 볼 수 있지만 쓸 수 없는 row(남의 공개 글)에 오는 쓰기는 건너뛰지 않고 거절하며, 거절에 그 접근 범위 문장의 id 를 댄다. 이유: 건너뛰면 agent 는 바뀐 row 가 0 개라는 것만 받아 실패한 줄 모른다.
- 앱의 쓰기는 접근 범위로 검사하지 않는다. 그래서 좋아요가 남의 글의 좋아요 수를 올리듯, 앱은 남의 row 에도 쓴다. 상태 제약은 앱의 쓰기까지 포함해, 누가 썼든 검사한다.
- 접근 범위와 자동 처리 규칙이 statement 마다 도는 것은, 읽기가 결과를 바로 돌려주고 같은 transaction 의 다음 statement 가 앞 statement 의 자동 처리 규칙이 남긴 state 를 읽기 때문이다.
- 상태 제약은 끝난 state 만 보므로, 쓰기 전 값과 비교해야 하는 조건(추가한 뒤 바뀌지 않는 column 등)과 누가 썼는지에 달린 조건은 상태 제약으로 검사할 수 없다. 이런 조건은 접근 범위의 쓰기의 조건으로 쓴다.
- 저장 때 자동 처리 규칙이 상태 제약보다 먼저 도는 것은, 그것이 쓴 row 도 상태 제약의 검사를 받게 하려는 것이다. runtime 표의 변경이 있으면 기기가 그것을 반영하는 것은 상태 제약 다음이고, 그 뒤에 COMMIT 된다.

예: set s1 은 barbell exercise 의 set 이고 weight 60, reps 8 이 들어 있다 (§완성된 항목 하나 의 `heart.sets`). 사용자의 agent 가 s1 을 체크하는 쓰기(completed 를 0 에서 1 로)를 보낸다.

1. 접근 범위: s1 은 그 사용자의 workout 에 있는 set 이고(`sets.A1`) 사용자는 set 을 바꿀 수 있으므로(`sets.A2`), ExoApp 은 이 statement 를 받는다.
2. 자동 처리 규칙: 이 쓰기가 `sets.T1` 의 조건에 맞으므로, 앱이 completed_at 을 찍고, s1 을 heart.ticked 의 row 로 하고, workout 이 멈춰 있었으면 이어 가고, s1 의 exercise 에 rest timer 가 있으면 휴식을 시작한다. completed_at 은 사용자 쪽이 쓸 수 없는 column 이지만, 이 쓰기는 앱의 쓰기라 접근 범위로 검사하지 않는다.
3. 상태 제약: COMMIT 할 때 ExoApp 은 끝난 state 로 `sets.S1` 과 `across.S1` 을 검사한다. weight 와 reps 가 있으므로 둘 다 지켜지고, ExoApp 은 COMMIT 을 받는다.

같은 agent 가 그 뒤에 s1 의 weight 를 비우는 쓰기를 보내면, ExoApp 은 접근 범위에서 이 statement 를 받고, 이 쓰기는 `sets.T1` 의 조건에 맞지 않아 자동 처리 규칙은 돌지 않는다. COMMIT 할 때 체크한 barbell set 에 weight 가 없으므로 `across.S1` 을 깨고, ExoApp 은 그 COMMIT 을 거절한다.

## 어디에 쓰나

| 쓰려는 것 | 쓰는 곳 |
|---|---|
| 날짜와 시각이 어느 시간대 기준인지 | 시간대 (§시간대) |
| 표가 담는 것, column 마다의 뜻·저장 모양·누가 쓰는지 | 표와 column |
| 사용자가 row 를 더할 때 앱이 주인 column 을 그 사용자로 채우는 것 | 선언 `**Owner**` (§선언). 자동 처리 규칙 문장으로 따로 쓰지 않는다 |
| 사용자가 row 를 지울 때 앱이 row 를 남기고 지운 시각만 적는 것 | 선언 `**Delete**` (§선언). 자동 처리 규칙 문장으로 따로 쓰지 않는다 |
| 여러 row 가 다 갖춰진 뒤에 한 번 해야 하는 앱 동작(거래 기록과 그 거래 row 들이 다 들어온 뒤의 후처리) | 저장 때 자동 처리 규칙 (§자동 처리 규칙) |
| 화면이 기억하는 state(지금 열린 탭, 지금 보이는 화면) | UI 표 |
| 그 사용자가 볼 수 있는 row | 접근 범위의 읽기 |
| 앱만 쓰고 아무 사용자에게도 보이지 않는 column(비밀번호 hash·토큰) | column 표의 type 끝의 `hidden` (§파일 모양) |
| row 를 보는 사용자 가운데 일부에게만 보여야 하는 column(이메일은 본인만, 생일은 친구만) | 그 column 을 따로 둔 표와, 그 표의 접근 범위의 읽기 (§표와 column) |
| 사용자 쪽이 할 수 있는 쓰기와 그 쓰기를 할 수 있는 row, 바꿀 수 있는 column | 접근 범위의 쓰기 |
| 사용자 쪽의 쓰기에만 거는 조건(누가 썼는지에 달린 조건): 쓰기 전 값과 비교해야 하는 조건, 앱이 state 로 지키지 않는 조건 | 접근 범위의 쓰기의 조건 |
| 자동 처리 규칙 때문에 막아야 하는 사용자 쪽 쓰기 | 접근 범위: 그 자동 처리 규칙을 일으키는 statement 의 조건 |
| 데이터가 바뀔 때 앱이 자동으로 수행할 추가 변경 | 자동 처리 규칙 |
| 쓰기를 마친 state 가 지킬 조건(한 값의 범위, 데이터 사이의 조건) 가운데 그 표만 읽는 것 | 상태 제약 |
| 쓰기를 마친 state 가 지킬 조건 가운데 다른 표도 읽는 것 | 표 사이 상태 제약 |
| row 하나가 key 하나인 표의 key 와 그 값의 모양 | Keys |
| state spec 으로 나타낼 수 없는 계산 가운데 부작용이 없는 것 | minimal code library 의 SQL 함수 |
| 앱 밖으로 나가는 되돌릴 수 없는 일(결제, 메시지 보내기, 파일 내보내기) | 그 일을 담는 queue 표와, 그 표를 따르는 minimal code library 의 서버 쪽 코드 |
| 기기의 OS 기능을 쓰는 일(음악 재생, 알람, 카메라)과 그 결과(곡이 끝남)를 다시 쓰는 일 | runtime 표와, 그 표를 따르는 minimal code library 의 기기 쪽 코드 |
| 시각에 따라 달라지는 state(휴식이 끝났는지 등) | 표와 column: 저장된 시각과 지금 시각으로 나타낸다. 예약 작업을 두지 않는다 |
| 사용자의 agent 가 푼 요청에서 저장한 단계 | skill (사용자의 agent 가 더한다) |
| 앱이 하지 않는 일 | 범위 밖 |

## 시간대

state spec 은 날짜와 시각이 어느 시간대 기준인지 적는다 (`../../../REQUIREMENTS.md` §논문 서술 의 시간대 줄). 파일에서는 제목 바로 다음 줄에 `**Time zone**` 으로 쓰고, 둘 가운데 하나다.

- 앱 하나의 시간대: `**Time zone** America/Los_Angeles` 처럼 IANA 이름 하나. 옮기기에서는 원래 앱이 도는 시간대다(Firefly III 는 설정 `TZ`).
- 사용자마다의 시간대: `` **Time zone** per user: `<앱 접두어>.<표>.<column>` in the row whose `<column>` is the user, else <IANA 이름> ``. 앞의 column 은 그 사용자의 row 에서 시간대의 IANA 이름을 담는 text column 이고, 뒤의 column 은 그 row 가 누구의 것인지 담는 column 이다. else 뒤의 이름은 그 row 가 없거나 값이 비었을 때의 시간대다. 예: `` **Time zone** per user: `listenbrainz.user_setting.timezone_name` in the row whose `user_id` is the user, else UTC ``.

app builder 는 이 값으로 DB 의 시간대(사용자마다의 시간대면 transaction 마다 그 사용자의 것), 2단계 예시가 도는 DB 와 그 프롬프트의 시계, state documentation 의 시간대 줄을 맞춘다. 시간대의 원본은 이 줄이고, 배포 설정에는 시간대를 두지 않는다. 시간대가 없는 시각 column(`time (ISO 8601 text in local time; …)`, 옮기기의 timestamp·date)은 이 시간대의 현지 시각이다.

## 선언

여러 표에 똑같이 붙는 앱 동작 둘은 자동 처리 규칙 문장 대신 표 항목에 선언 한 줄로 적는다 (`../../../REQUIREMENTS.md` §논문 서술 의 state spec 표 항목 줄). 파일에서는 column 표 다음, `**Access**` 앞에 둔다. ExoApp 컴파일러는 선언이 있는 모든 표에 같은 SQL 을 만들고, 선언한 동작은 자동 처리 규칙 문장으로 따로 쓰지 않는다. 이유: 같은 동작을 표마다 자동 처리 규칙 문장으로 쓰면 몇몇 표에서 빠지거나 다르게 쓰인다.

- **Owner** — ``**Owner** `<column>` ``: 사용자 쪽이 row 를 더할 때 앱이 그 column 을 더한 사용자(`me()`)로 채운다. 그 column 의 set by 는 `app` 이다. 그래서 사용자 쪽 INSERT 는 그 column 을 주지 않고, 접근 범위의 쓰기의 조건은 채운 값을 본다. 앱의 쓰기(자동 처리 규칙, minimal code library)가 더하는 row 에는 하지 않는다: 앱이 스스로 채운다. 예: Firefly III 의 `user_id` 는 그 row 를 더한 사용자다. 앱이 채우는 값이 사용자가 아니면(Firefly III 의 `user_group_id` 는 그 사용자의 지금 관리 단위) 자동 처리 규칙 문장으로 쓴다.
- **Delete** — ``**Delete** `<column>` ``: 사용자 쪽이 접근 범위가 지우게 하는 row 를 지우면, 앱은 row 를 남기고 그 column 에 그 transaction 의 시각을 그 column 의 저장 모양으로 적는다. 그 column 의 set by 는 `app` 이고 type 은 `time` 이다. 사용자가 지운 row 를 되살리는 쓰기(그 column 을 비우는 것)가 있으면 set by 는 `user, app` 이고, 누가 어느 row 를 되살리는지는 접근 범위의 쓰기 문장이 정한다(예: Immich v1.105.1 의 휴지통에서 사진 되살리기; agent 기본값 2026-11-27, 사용자 확인 전). 지운 row 도 DELETE 의 결과에 센다(바뀐 row 0 개로 지나가지 않는다). 이미 시각이 적힌 row 는 그 시각을 그대로 둔다. 지운 row 가 그 사용자에게 계속 보이는지는 그 표의 `A1` 이 말한다(예: "…that are not deleted"). 지운 row 에 대해 앱이 함께 하는 일(딸린 row 도 지움 등)은 자동 처리 규칙으로 쓰고, 그 자동 처리 규칙은 이 column 이 비어 있다가 시각이 적히는 쓰기에서 돈다.

선언은 SQL 로 옮기지 않는다: 2단계는 선언마다 그 동작을 보이는 예시(Owner 면 그 column 을 주지 않은 INSERT 뒤에 그 column 에 사용자가 있는 row, Delete 면 지운 뒤에도 남아 그 column 에 시계의 시각이 있는 row)를 자동 처리 규칙의 예시처럼 돌려 시험한다.

## Sync policies

설계로만 둔다: ExoApp 컴파일러와 실험은 이 줄을 읽지 않고, 이 줄을 쓴 state spec 도 없다 (`../../../REQUIREMENTS.md` §논문 서술 의 offline 동기화 줄). Sync policies 는 넷이다 (@user 2026-12-03): runtime sync policy, lock wait policy, concurrency policy, offline conflict policy. 파일에서는 선언 다음, `**Access**` 앞에 ``**Sync** device wait: <시간>; device; conflicts: <정책>; lock wait: <시간>; concurrency: <정책>`` 한 줄로 두고, 쓰지 않는 부분은 뺀다. `device` 가 없는 표는 기기에 복사하지 않는다.

- `device wait:` (runtime sync policy) runtime 표에만 둔다. 이 표의 변경을 기기가 반영했다고 답하기를 서버가 기다리는 시간. 넘으면 transaction 을 되돌린다. lock wait 와 따로 정한다.
- `device`: client app 은 그 표 가운데 그 사용자가 볼 수 있는 row 의 사본을 기기에 두고(감추는 column 은 빼고), 연결이 끊긴 동안 그 사본에 쓰며 그 transaction 을 보관한다. 다시 연결되면 서버가 보관한 transaction 을 지금의 state 위에서 다시 실행해 상태 규칙을 거친다. 받아들여지면 COMMIT 하고, 거절되면 기기는 사본을 서버의 값으로 되돌리고 이유를 보인다. queue 표의 행이 맡긴 바깥 일은 서버가 COMMIT 한 뒤에만 한다.
- `conflicts:` (offline conflict policy) 기기와 서버가 같은 row 를 바꿨을 때 남길 값. `replay`(서버에서 다시 실행한 결과), `device`(기기의 값; runtime 표에 맞는다), `server`(서버의 값), `latest`(column 마다 나중에 쓴 값). column 단위 예외는 `` `<column>`: <정책> `` 으로, 함께 바뀌어야 뜻이 맞는 column 묶음은 `` together (`weight`, `unit`) `` 로 덧붙인다. 묶음은 한쪽 값을 통째로 남긴다.

- `lock wait:` (lock wait policy) 이 표의 row 를 다른 transaction 이 바꾸고 아직 COMMIT 하지 않았을 때(agent 가 아직 statement 를 보내는 중인 transaction 등), 그 row 에 닿은 statement 가 기다리는 시간. 넘으면 그 이유와 함께 실패한다. 서버가 기기의 답을 기다리는 시간(`../../../REQUIREMENTS.md` §논문 서술 의 runtime state 줄)과는 따로 정하는 값이다 (@user 2026-12-03).
- `concurrency:` (concurrency policy) 이 표에 쓴 transaction 이 다른 사용자의 동시 transaction(공유 state 를 함께 바꾸는 것)과 부딪혀 되돌려졌을 때: `single statement`(statement 하나짜리면 framework 가 다시 실행하고, 여럿이면 agent 에게 돌려준다) 또는 `none`(언제나 agent 에게 돌려준다).

예: ``**Sync** device; conflicts: replay; `notes`: latest; together (`weight`, `unit`); lock wait: 0.5 s; concurrency: single statement``.

## 표와 column

- **표**: 이름, stored 인지 runtime 인지, 그리고 한 줄 설명. 한 줄 설명은 그 표의 row 하나가 담는 정보를 나열하고, 모든 표가 같은 방식을 따른다.
  - **UI 표**: 화면이 기억하는 state(지금 열린 탭, 지금 보이는 화면)를 담는 runtime 표. 앱 화면은 이 표를 따라 그려지고, 사용자가 화면을 조작하면 앱 화면이 이 표에 쓴다. 다른 표처럼 column, 접근 범위, 자동 처리 규칙, 상태 제약을 쓴다. 예: 운동 기록 앱의 `heart.screen` 은 지금 열린 탭과, 진행 중인 workout 을 보이고 있는지를 담는다.
- **column**: column 마다
  - 뜻
  - 저장 모양: type, 값 목록, 인코딩, 단위, 쓸 수 있는 이름
  - 없음과 기본값: 무엇이 없음인지, 그것이 읽을 때 보이는 모양, 비교와 정렬에서 오는 자리
  - 누가 쓰는지: 사용자인지, 앱이 채우는지(id·시각·다른 row 에서 옮겨 적는 값)
  - 앱이 그 값으로 하는 일과, 그 값이 효과를 갖는 조건(다른 값이나 설정에 따라)
  - 이름이 SQL 예약어인지
- **보는 사람마다 다른 column**: 한 표의 column 은 그 row 를 볼 수 있는 사용자 모두에게 보이거나, 앱이 감추는 column(비밀번호·토큰, type 의 `hidden`)처럼 아무 사용자에게도 보이지 않는다. row 를 보는 사용자 가운데 일부에게만 보여야 하는 column 은 그 row 를 가리키는 표로 따로 두고, 그 표의 접근 범위의 읽기가 누가 보는지 정한다. 예: SNS 에서 이름은 모두가 보고 이메일은 본인만 보면, 이메일을 `sns.user_contacts` 로 따로 둔다 (§남의 row 도 보이는 표).
  - 이유: 사용자마다 값을 비워 보이면 agent 는 값이 없는 것과 감춘 것을 가리지 못하고(이메일이 없다고 답한다), 표로 나누면 row 를 거르는 같은 장치로 지킨다.

## 접근 범위

사용자 쪽 statement 가 이 표에서 할 수 있는 것을 쓴다. 파일에서는 `**Access**` 아래에 둔다. 첫 문장 `A1` 은 읽기 문장 하나이고, `A2` 부터는 쓰기와 쓰기의 조건이다(§파일 모양). state documentation 은 `A1` 을 빼고 `A2` 부터 남긴다 (`../app_builder/README.md` §state documentation).

- **그 사용자**: 문장의 '그 사용자'는 statement 를 보낸 사용자다. ExoApp 은 statement 를 그 사용자의 연결에서 돌리고, SQL 에서는 `me()` 가 그 사용자를 돌려준다. agent 는 로그인하지 않는다.
- **읽기**: 그 사용자가 볼 수 있는 row. 볼 수 없는 row 는 그 사용자의 statement 에 없는 것과 같다. 다른 표를 보고 정하는 읽기(팔로우하는 사람의 글)는 그 표의 이름을 쓴다. 앱만 쓰고 아무 사용자에게도 보이지 않는 column 은 읽기 문장에 쓰지 않고 column 표에 `hidden` 으로 표시한다(§파일 모양).
- **쓰기**: 할 수 있는 쓰기(추가·바꾸기·지우기), 그 쓰기를 할 수 있는 row, 바꿀 수 있는 column.
  - column 표의 set by 가 `app` 인 column 은 사용자 쪽이 쓰지 못하므로 여기에 다시 적지 않는다.
  - 볼 수 있지만 쓸 수 없는 row 가 있으면(남의 공개 글) 쓸 수 있는 row 를 따로 쓴다. 그 밖의 row 에 오는 쓰기는 거절된다. 예: `posts.A3` 은 "the user's own posts" 만 바꾸고 지운다고 쓴다.
- **쓰기의 조건**: 쓰기가 바꿀 수 있는 것과 쓰는 값의 조건. 접근 범위는 사용자 쪽 statement 에만 걸리므로, 여기 쓴 조건은 앱의 쓰기를 막지 않는다. 누가 썼든 끝난 state 가 지킬 조건(값의 범위 등)은 상태 제약에 쓴다(예: `sets.S1`). 아래 셋은 쓰기의 조건으로 쓴다.
  - 접근 범위는 statement 가 쓰는 row 를 하나씩, 쓰는 차례대로 검사한다. 그래서 표를 읽는 쓰기의 조건은 같은 statement 가 그 row 앞에 쓴 row 를 본다. 예: 저금통 하나에 두 계좌가 돈을 모으고, UPDATE 하나가 그 두 계좌 row 의 금액을 함께 올리면, 둘째 row 의 조건(올린 금액은 목표까지 남은 금액 이하, Firefly III 의 `account_piggy_bank.A2`)은 첫째 row 가 이미 올라간 state 로 검사된다. 조건은 이 차례를 전제로 쓴다.
  - 쓰기 전 값과 비교해야 참인지 아는 조건. 예: 추가한 뒤에는 바뀌지 않는 column, 정해진 값으로만 바꿀 수 있는 column, 더하고 지울 수만 있고 고칠 수는 없는 row.
  - 앱이 state 로 지키지 않는 조건. 예: 목록을 지워도 앱이 마지막으로 본 목록 설정을 고치지 않는다면, 그 설정은 "쓰기는 이 설정을 있는 목록으로만 정한다"로 쓴다.
    - 이유: 상태 제약으로 쓰면 앱이 받아 주는 쓰기(그 목록 지우기)를 ExoApp 이 거절하게 되어, 상태 제약이 앱이 지키는 것보다 많이 말한다.
  - 자동 처리 규칙 때문에 막아야 하는 쓰기. 앱의 쓰기는 접근 범위로 다시 검사하지 않으므로, 그 자동 처리 규칙을 일으키는 statement 의 조건으로 막는다. 예: 하위 항목이 부모를 따라 부모의 목록으로 옮겨지는 앱이라면, 사용자가 바꿀 수 없는 목록의 항목은 부모로 정할 수 없다고 쓴다. 자동 처리 규칙이 남의 row 에 쓰는 것(댓글이 글쓴이에게 알림을 남김)이 앱의 동작이면 막지 않는다. 막아야 할 때만 이렇게 쓴다.

## 자동 처리 규칙

자동 처리 규칙마다 어떤 변경에 반응해 앱이 추가로 무엇을 하는지 쓴다. 파일에서는 `**Triggers**` 아래에 둔다. 조건은 이 표에 오는 쓰기이고, 동작은 앱이 자동으로 수행할 추가 상태 변경이다. 자동 처리 규칙은 도는 때가 둘이다 (`../../../REQUIREMENTS.md` §논문 서술 의 트리거가 도는 때 줄).

- **statement 안에서 도는 자동 처리 규칙**: `When <쓰기의 조건>, <앱이 함께 하는 일>.` 그 쓰기와 같은 statement 안에서 돈다.
- **저장 때 자동 처리 규칙**: `At COMMIT, once for each <묶음> whose rows in <앱 접두어>.<표> (or …) changed, <앱이 하는 일>.` transaction 을 COMMIT 할 때, 그 transaction 이 바꾼 묶음마다 한 번, 상태 제약 검사보다 먼저 돈다. 무엇을 한 묶음으로 보는지(같은 거래 기록에 딸린 row 들)와 어느 표의 row 가 바뀌면 그 묶음이 바뀐 것인지를 문장이 적고, 그 표의 이름을 모두 쓴다. 여러 row 가 다 갖춰진 뒤에 한 번 해야 하는 앱 동작을 이것으로 쓴다. 예: Firefly III 의 "At COMMIT, once for each journal whose rows in fireflyiii.transaction_journals or fireflyiii.transactions changed, the app computes the journal's duplicate-check hash from its two transactions." 이유: statement 마다 도는 자동 처리 규칙으로 쓰면 "두 row 가 처음 다 갖춰졌을 때, 한 statement 에 함께 와도 한 번만" 같은 우회 문장이 든다. 저장 때 자동 처리 규칙이 쓴 row 도 statement 안의 자동 처리 규칙과 상태 제약을 거친다. 같은 transaction 에서 한 묶음은 한 번만 돌고, 그것이 다시 바꾼 묶음이 또 돌지는 않는다.
- 동작이 될 수 있는 것: 새 row 의 기본값, 함께 바뀌는 row(다른 표의 것 포함), 앱이 채우는 값, runtime state 의 변화, 또는 아무것도 하지 않고 넘기기(이미 있는 것을 또 더하는 쓰기).
- 받는 쓰기와 거절은 자동 처리 규칙에 쓰지 않는다. 받는 쓰기는 접근 범위에, 거절은 접근 범위나 상태 제약에 쓴다.
- 시각이나 기기의 사건에 맞춰 앱이 하는 일(쓰기가 오지 않아도 일어나는 일)과 되돌릴 수 없는 앱 밖의 일은 minimal code library 의 함수 설명에 쓴다.

## 상태 제약

쓰기를 마친 state 가 지킬 조건을 쓴다: 한 값의 범위와, 데이터 사이의 조건. 파일에서는 `**State constraints**` 아래에 둔다.

- ExoApp 은 transaction 을 COMMIT 할 때 누가 썼든 검사한다. 여러 statement 가 함께 바꾸는 도중에 조건이 잠깐 깨져도, 끝난 state 가 조건을 지키면 받는다.
- ExoApp 이 거절하는 것은 그 transaction 전에는 없던, 상태 제약을 깬 row 가 생길 때뿐이다. 이미 상태 제약을 깨고 있던 row 가 DB 에 있어도(옮긴 앱의 DB 처럼), 그 row 에 손대지 않는 쓰기는 받는다.
- 상태 제약은 앱이 받아 주는 사용자 쪽 쓰기를 거절하지 않게 쓴다.
- 쓰기 전 값과 비교해야 알 수 있는 조건과 누가 썼는지에 달린 조건은 상태 제약으로 검사할 수 없으므로, 접근 범위의 쓰기의 조건에 쓴다.
- 앱이 그 조건을 스스로 지키면 그 일을 하는 자동 처리 규칙도 쓴다. 예: 마감을 지우면 마감 기준 알림도 지우는 앱이라면, 그 자동 처리 규칙이 "마감 기준 알림은 마감이 있는 항목에만 있다"는 상태 제약을 지킨다.
- 옮기기에서 앱의 DB 정의가 이미 statement 에서 거절하는 조건(column 의 길이·type, unique key, NOT NULL)은 상태 제약으로 쓰지 않고 그 column 의 글에 적는다. 예: "설명은 80자까지", "사용자마다 날짜 하나에 기록 하나(DB 가 두 번째를 거절한다)". 이유: 그런 쓰기는 statement 에서 DB 의 오류로 거절되어 COMMIT 때 검사에 닿지 않으므로, 상태 제약으로 써도 그 SQL 을 시험할 쓰기가 없다. 옮긴 앱은 앱의 column type 과 key 를 그대로 두고, column 의 글은 state documentation 에 남아 agent 가 그 제한을 안다.
- 다른 표를 읽는 상태 제약은 표 사이 상태 제약에 쓴다.

## 표 사이 상태 제약

다른 표를 읽는 상태 제약은 `## State constraints across tables` 에 한 번만 쓰고, 문장에 읽는 표의 이름을 모두 쓴다 (아래 `across.S1` 이 `heart.sets`·`heart.workout_exercises`·`heart.exercises` 를 읽듯이). 두 표를 잇기만 하는 표(`heart.sets` 의 set 을 그 운동으로 잇는 `heart.workout_exercises`)도 읽는 표다.

- ExoApp 은 상태 제약을, 그것을 SQL 로 옮긴 검사가 읽는 모든 표의 쓰기에서 지키고, state documentation 에서도 그 표마다의 설명에 옮겨 적는다. agent 가 한 표의 설명만 보고 statement 를 짜도 그 표의 쓰기를 거절할 수 있는 제약을 모두 보게 하려는 것이다.
  - 그래서 문장이 읽는 표를 빠뜨려도 검사와 설명은 그 표에 걸리지만, agent 는 그 표의 설명에서 그 표 이름이 없는 문장을 읽게 된다. 읽는 표는 모두 문장에 쓴다.
  - 이유: 표마다 반복해 쓰면 사본끼리 어긋나고, 한 표에만 쓰면 다른 표의 쓰기가 그 상태 제약을 깬다.
- 언제 검사하고 무엇을 거절하는지는 §상태 제약 과 같다.

## Keys

row 하나가 key 하나인 표(앱 설정 등)에만 둔다. key 마다 값의 모양, 기본값, 앱이 그 값으로 하는 일을 쓴다. 쓰는 모양은 §파일 모양 의 Keys 줄에 있다. key 와 값은 `key`·`value` column 에 두고, 다른 이름의 column 에 있으면 Keys 줄에 그 이름을 적는다(예: `**Keys** (key `name`, value `data`)`). 옮기기는 앱 DB 의 column 이름을 그대로 쓰므로 이름을 바꾸지 않는다.

## minimal code library

state spec 으로 나타낼 수 없어 코드가 맡는 일을 함수마다 쓴다. 파일에서는 `## App code` 아래에 둔다. agent 와 GUI 는 이 함수들을 따로 부르지 않고 state 만 읽고 쓴다 (`../../../REQUIREMENTS.md` §논문 서술 의 minimal code library 줄).

- 함수마다 갈래, 인자, 하는 일, 무엇이 부르는지를 쓴다: SQL 함수면 그것을 부르는 규칙과 statement, state 를 따르는 코드면 따르는 표와 그 변화(행이 생김·바뀜·지워짐), 그리고 결과를 다시 쓰는 column. state 를 따르는 코드는 따르는 표를 글에서 가장 먼저 `follows <앱 접두어>.<표>` 로 이름 댄다: 서버 쪽은 저장된 queue 표, 기기 쪽은 runtime 표다(형식 검사가 본다). UI 표가 아닌 runtime 표는 모두 그것을 따르는 기기 쪽 함수가 있어야 한다(형식 검사가 본다): 따르는 코드가 없는 표는 runtime 이 아니라 stored 다(§state spec 의 구성).
- **SQL 함수**: state spec 으로 나타낼 수 없는 계산 가운데 부작용이 없는 것(은행이 공개하지 않는 사기 거래 탐지 점수, 사진 속 얼굴 인식). DB 안에서 돌고, 자동 처리 규칙·상태 제약·agent 의 statement 가 부른다. 글에 그 모양 `<이름>(<인자>, …)` 을 보인다.
- **state 를 따르는 코드, 서버 쪽**: 앱 밖으로 나가는 되돌릴 수 없는 일(결제, 메시지 보내기, 파일 내보내기). agent 는 그 일을 queue 표(예: `heart.outbox`)에 행으로 쓰고, 서버 쪽 코드가 그 행이 COMMIT 된 뒤에 따라 실행하며, 결과(보냄, 실패와 그 이유)를 같은 행에 다시 쓴다. 그래서 그 일은 그것을 일으킨 쓰기가 확정될 때만 일어나고, 규칙이 그 행을 검사할 수 있다. 함수마다 전달 보장을 `delivery: <보장>` 으로 덧붙인다 (설계만, 형식 검사와 실험은 읽지 않는다; `../../../REQUIREMENTS.md` §논문 서술 의 minimal code library 줄): `at most once`(바깥 서비스를 부르기 전에 그 행에 보내는 중이라고 COMMIT 해 두고, 결과 없이 멈춘 행은 다시 하지 않고 알 수 없음으로 적는다), `at least once`(결과가 없는 행은 다시 한다; 두 번 일어날 수 있다), `at least once with idempotency key`(다시 하되 매번 행의 id 를 중복 확인 키로 넘긴다). 예: 코치 알림은 `at least once`, 결제는 `at least once with idempotency key`.
- **state 를 따르는 코드, 기기 쪽**: 음악 재생·알람·카메라처럼 기기의 OS 기능을 쓰는 일. 서버의 runtime row 가 바뀌면 그 row 를 따르는 기기의 앱이 부르고, 그 결과(곡이 끝남 등)를 같은 row 에 다시 쓴다.
- 시각에 따라 달라지는 state 는 저장된 시각과 지금 시각으로 나타내고(예: 휴식은 끝 시각 전까지 돌고 있다), 시각에 맞춰 도는 예약 작업은 두지 않는다. 정해진 시각에 할 앱 밖의 일은 queue 행의 시각 column 으로 쓴다. 상태 규칙을 검사할 때 지금 시각은 그 transaction 이 시작한 시각이다 (@user 2026-11-24): 한 transaction 의 statement 와 검사가 모두 같은 시각을 본다.

## skill

사용자의 agent 가 푼 요청의 단계를, 인자를 받는 함수나 조작 순서로 저장한 것이다. agent 는 다음 요청에서 그것을 다시 부른다. 파일에서는 `## Skills` 아래에 둔다.

- state spec 을 쓰는 쪽(개발자, 옮기기의 LLM)은 이 부분을 쓰지 않는다. 사용자의 agent 가 skill 을 저장할 때 더한다.
- skill 마다 이름과 인자, 하는 일, 어느 요청에서 저장했는지를 쓴다. 예: `rest_if_heavier(seconds)` 는 방금 체크한 set 이 지난주의 것보다 무거우면 휴식에 seconds 초를 더한다. "지난주보다 무거우면 휴식을 30초 늘려 줘"라는 요청에서 저장했고, 요청의 30 이 인자 seconds 가 되었다.

## 범위 밖

앱이 하지 않는 일과 그 이유를 쓴다. 파일에서는 `## Out of scope` 아래에 둔다. 새 앱이면 받지 않기로 한 요청이 여기 든다.

## 접근 범위·자동 처리 규칙·상태 제약에 붙이는 것

- **id**: 접근 범위는 `<표>.A<번호>`, 자동 처리 규칙은 `<표>.T<번호>`, 상태 제약은 `<표>.S<번호>`, 표 사이 상태 제약은 `across.S<번호>`. ExoApp 컴파일러가 만든 검사·trigger 의 이름, 시험, 거절 메시지, 확인 기록이 이 id 를 쓴다.
- **SQL 예시**: 접근 범위의 읽기 문장마다 보일 row 와 안 보일 row 를 함께 담은 읽기를, 쓰기에 대한 접근 범위 문장마다 그리고 상태 제약마다 거절될 쓰기와 받을 쓰기를 하나 이상씩, 자동 처리 규칙마다 그 쓰기와 뒤에 남는 state 를 하나 이상, 실제 값으로 둔다. 예시마다 그것을 보내는 사용자를 정하고, 처음 row 에는 다른 사용자의 row 도 넣는다. 남의 row 가 보이는 표면, 볼 수 있지만 쓸 수 없는 row 에 오는 쓰기를 거절 예시로 넣는다.
  - state spec 을 쓰는 쪽은 SQL 예시를 쓰지 않는다. ExoApp 컴파일러가 SQL 을 보지 않고 문장에서 써서 이 파일 옆의 examples 파일(§파일 모양)에 두고, 서버와 같은 DB 와 접근 장치에서, 모든 상태 규칙을 켜고 예시의 사용자의 연결로 돌린다.
  - 실패한 예시마다 SQL 도 예시도 쓰지 않은 호출이 고칠 곳을 찾는다: SQL 이면 다시 옮기고, 예시면 다시 쓴다. 문장이 모호하면 답을 정해 주는 글(옮기기면 앱의 코드, 새 앱이면 acceptance criteria)이 정해 주는 대로 LLM 이 문장을 고치고, 정해 주지 않으면 개발자에게 묻는다.
  - ExoApp 컴파일러는 예시를 모두 통과한 SQL 만 확정한다.
- **근거**: 옮기기에서는 문장마다 그것을 받치는 앱 코드의 자리(파일·함수)를 단다.
- **확인 못 함**: 근거나 요청으로 확인하지 못한 문장에는 `[unverified: 모르는 것]` 을 단다. ExoApp 컴파일러는 표시가 남은 문서로 앱을 만들지 않으므로, 쓰는 쪽이 더 읽어 풀거나 그 일을 범위 밖으로 옮긴다.

agent 가 읽는 설명(state documentation)은 ExoApp 컴파일러가 이 문서에서 만들고, 표·column·자동 처리 규칙·상태 제약의 문장과 id, 접근 범위 가운데 쓰기의 문장, 시간대, 그리고 선언을 말로 푼 것(더한 row 의 그 column 은 앱이 채우니 주지 않는다, 지워도 row 가 남고 그 column 에 시각이 적힌다)을 담는다. 누가 어느 row 를 보는지(접근 범위의 읽기)와 감추는 column 은 담지 않는다: agent 의 표에는 그 사용자가 볼 수 있는 row 와 감추지 않는 column 만 있다. 남의 row 도 보이는 표면 row 의 주인 column 을 적어, agent 가 `me()` 와 견주어 자기 row 를 가린다. 무엇을 남기고 빼는지는 `../../../REQUIREMENTS.md` §논문 서술 의 state documentation 줄이 갖는다. 상태 제약은 그 검사가 읽는 표마다 옮겨 적는다 (§표 사이 상태 제약). SQL 예시, 근거, 확인 못 함 표시는 넣지 않는다 (예시를 빼는 이유도 그 줄이 갖는다).

## 쓰지 않는 것

- 특정 요청의 답이나 푸는 법. 예: 어떤 row 를 빼고 세라는 말 (`../../../REQUIREMENTS.md` §평가 의 원칙 2).
- 표 정의와 SQL. ExoApp 컴파일러가 이 문서에서 만든다.

## 파일 모양

state spec 은 Markdown 파일 하나다. ExoApp 컴파일러가 이 모양으로 읽으므로 제목과 표의 모양을 그대로 지킨다 (컴파일러는 `../exoapp/README.md`). 제목 줄은 아래 모양 그대로, `state schema` 라는 낱말까지 쓴다: 컴파일러가 이 줄로 파일을 알아본다.

````markdown
# <앱> state schema — <버전>

**Time zone** <IANA 이름>               ← 또는 per user: `<앱 접두어>.<표>.<column>` in the row whose `<column>` is the user, else <IANA 이름>

## <앱 접두어>.<표> · stored         ← runtime 표면 · runtime, UI 표면 · runtime, ui
<그 표의 row 가 담는 정보를 나열한 한 줄>

| column | type | set by | what it holds |
|---|---|---|---|
| `<이름>` | <type> | user | <뜻, 저장 모양, 없음·기본값과 그것이 보이는 모양·정렬 자리, 앱이 하는 일과 그 조건, 예약어인지> |

**Owner** `<column>`                   ← 그 동작을 하는 표만
**Delete** `<column>`                  ← 그 동작을 하는 표만

**Access**
- `<표>.A1` <그 사용자가 볼 수 있는 row(다른 표를 보고 정하면 그 표의 이름)>
- `<표>.A2` <사용자 쪽이 할 수 있는 쓰기와 그 row(볼 수 있지만 쓸 수 없는 row 가 있으면 쓸 수 있는 row), 바꿀 수 있는 column, 쓰기의 조건> — basis: `<경로>#<이름>`

**Triggers**
- `<표>.T1` When <쓰기의 조건>, <앱이 함께 하는 일>. — basis: `<경로>#<이름>`
- `<표>.T2` At COMMIT, once for each <묶음> whose rows in <앱 접두어>.<표> changed, <앱이 하는 일>. — basis: `<경로>#<이름>`

**State constraints**
- `<표>.S1` <쓰기를 마친 state 가 지킬 조건> — basis: `<경로>#<이름>`

**Keys** (key `<column>`, value `<column>`)   ← row 하나가 key 하나인 표(앱 설정 등)만; 괄호는 key 와 값이 `key`·`value` column 에 있으면 뺀다
| key | value form | default | what it does |
|---|---|---|---|

## State constraints across tables
- `across.S1` <여러 표를 읽는 조건; 읽는 표의 이름을 모두 쓴다> — basis: `<경로>#<이름>`

## App code
- `<이름>(<인자>, …)` · sql: <하는 일, 부르는 규칙과 statement>
- `<이름>` · server: follows <앱 접두어>.<queue 표>; <그 변화, 하는 일, 결과를 다시 쓰는 column>
- `<이름>` · device: follows <앱 접두어>.<runtime 표>; <그 변화, 하는 일, 다시 쓰는 결과>

## Skills                              ← 사용자의 agent 가 더한다
- `<이름>(<인자>, …)`: <하는 일>. <저장한 요청>

## Out of scope
- <앱이 하지 않는 일>: <이유>
````

- **Time zone**: 제목 다음 줄에 꼭 쓴다(§시간대). IANA 이름은 `America/Los_Angeles`·`Asia/Seoul`·`UTC` 처럼 쓴다.
- **Owner**·**Delete**: column 표 다음, `**Access**` 앞에 한 줄씩, 그 column 이름을 backtick 에 쓴다. 그 column 의 set by 는 `app` 이고(Delete 의 column 은 되살리는 쓰기가 있으면 `user, app`), Delete 의 column 은 `time` 이다(§선언).
- **At COMMIT**: 저장 때 자동 처리 규칙은 `At COMMIT, once for each ` 로 시작하고 ` changed, ` 뒤에 앱이 하는 일을 쓰며, 바뀌면 묶음이 바뀌는 표의 이름을 `<앱 접두어>.<표>` 로 쓴다(§자동 처리 규칙).
- **앱 접두어**: 표 이름 앞에 붙여 그 앱의 표를 묶는 짧은 이름이다(예: `heart.sets` 의 `heart`).
- **여러 schema 의 표**: 옮기는 앱의 DB 가 표를 여러 schema 에 두면, 앱이 기본으로 쓰는 schema 의 표는 그 이름 그대로 쓰고, 다른 schema 의 표는 `<schema>__<표>` 로 이름 짓는다(밑줄 둘). 예: 기본 schema 가 `public` 인 앱의 `stats.daily` 는 `<앱 접두어>.stats__daily` 다. 어느 schema 가 기본이고 어느 것이 더 있는지는 1단계의 DB 검사가 알린다. 이유: 표 이름에는 점을 쓸 수 없고, 여러 schema 에 같은 이름의 표가 있을 수 있다.
- **type** 의 첫 낱말은 `text`·`integer`·`real`·`bool`(0 또는 1)·`time`·`json`·`blob` 가운데 하나다. `time` 은 괄호에 저장 모양과 유형을 쓴다. 예: `time (epoch ms; day or moment)` 는 날짜만이거나 날짜와 시각, `time (epoch ms; moment)` 는 늘 시각까지.
- `time` 의 괄호에는 필요할 때 세 가지를 더 쓴다.
  - 정수로 저장해 날짜만인 값과 시각이 있는 값이 한 column 에 섞이면, 날짜만인 값이 저장되는 시각 `day at HH:MM` 과 시각이 있다는 표시인 초 `moment at :SS` 를 쓴다. 예: Tasks.org 의 마감은 `time (epoch ms; day or moment; day at 12:00; moment at :01)`.
  - 없음이 NULL 이 아니면 그 값을 `none <값>` 으로 쓴다(예: `none 0`).
  - 어떤 row 에서만 시각인 column 은 그 row 의 조건을 `when <column> in (<값>, …)` 으로 쓴다. 예: Tasks.org 의 `alarms.time` 은 `time (epoch ms; moment; none 0; when type in (0, 4))`.
- **key**: 새 앱에서는 row 를 가리키는 column 의 type 끝에 `, key` 를 단다(예: `text, key`). 옮기기에서는 앱 DB 의 primary key 를 쓰므로 달지 않는다.
- **hidden**: 앱만 쓰고 아무 사용자에게도 보이지 않는 column(비밀번호 hash, 토큰)은 type 끝에 `, hidden` 을 단다(예: `text, hidden`; key 와 함께면 `text, key, hidden`). 그 column 은 agent 의 표와 state documentation 에서 빠지므로, 사용자 쪽은 읽지도 쓰지도 못하고 `SELECT *` 도 그 column 없이 돈다. 이유: 그 column 은 누가 묻든 늘 같아, 사용자마다 달라지는 읽기 문장이 아니라 column 의 성질이다 (`../../../REQUIREMENTS.md` §논문 서술 의 네 종류 줄). 옛 형식처럼 `A1` 문장에 적은 감추는 column 도 ExoApp 컴파일러가 그대로 읽는다.
- **Keys** 의 row 하나는 key 하나다: `` `p_sort_mode` `` 처럼 backtick 에 그 이름을 쓰고, 기본값 칸에는 저장 글자를 backtick 에 쓰고(값을 JSON 으로 저장하는 앱이면 글자 값의 저장 글자에는 따옴표까지 든다: `en_US` 라는 글자의 저장 글자는 `"en_US"` 다), 기본값이 없으면 backtick 없이 none 이라고 쓴다. backtick 에 넣은 `` `none` `` 은 저장 글자 none 이다. 다른 표의 row 마다 생기는 key 들은 한 row 에 key family 로 쓴다: key 칸에 `<…>` 자리표를 넣은 모양을 backtick 에 쓰고, 모양이 여럿이면 ` or ` 로 잇는다. 예: `` `filter_sort_list_<caldav_lists.cdl_account>_<caldav_lists.cdl_uuid>_sort_mode` or `filter_sort_tag_<tagdata.remoteId>_sort_mode` or `filter_sort_builtin_<one of my_tasks, today, recently_modified>_sort_mode` ``. 자리표는 셋이다: `<표.column>` 은 그 사용자가 볼 수 있는 그 표의 row 하나의 그 column 글자이고(한 모양 안에서 같은 표의 자리표는 같은 row 에서 온다), `<one of a, b, c>` 는 그 낱말 가운데 하나이며, `<any text>` 는 빈 글자가 아닌 아무 글자다. `<any text>` 는 모양의 맨 끝에만 두고 그것만으로 모양을 이루지 않는다: 앱이 key 끝에 해시처럼 따로 뜻이 없는 글을 붙일 때 쓴다(예: Firefly III 의 `` `bill_overdue_<bills.id>_<any text>` ``; 그런 key 를 앱처럼 그 표에 두려고 더한 자리표, 개발자 답 2026-11-25). family 의 value form 과 what it does 는 모든 member 의 것이고, member 는 쓰기가 더하기 전에는 row 가 없으므로 기본값은 backtick 없는 none 이다. ExoApp 은 자리표가 있는 row 를 가리키는 member 를 보이고, 그런 member 를 더하는 쓰기를 받아 value form 을 검사하며, agent 의 설명에는 family 를 한 번 적는다.
- **ui**: UI 표는 제목 끝을 `· runtime, ui` 로 쓴다.
- **server·device**: App code 의 함수마다 이름 뒤에 `· server` 나 `· device` 를 단다.
- **set by** 는 `user`·`app`·`user, app` 가운데 하나다.
- **id** 는 표마다 A1·A2…, T1·T2…, S1·S2… 로 매기고 표 사이 상태 제약은 문서 전체에서 S1·S2… 로 매기며, 한 번 쓴 번호는 다시 쓰지 않는다.
- **basis** 는 옮기기에서만 쓰고, 경로는 앱 저장소 안의 경로다. 여럿이면 `;` 로 잇는다.
- **[unverified: …]** 는 문장 어디에든 둘 수 있다.
- SQL 예시는 이 파일에 쓰지 않는다. ExoApp 컴파일러가 이 파일 옆에 이 파일의 이름으로 `<이름>.examples.jsonl` 을 쓰고(`15.13.h1.md` 면 `15.13.h1.examples.jsonl`; compiled artifact·근거 판정·프롬프트 기록·시험 보고도 같다), LLM 의 판정과 개발자의 답도 거기 적는다.

## 완성된 항목 하나

Heart of yours(운동 기록 앱)의 `heart.sets` 와 그것을 읽는 표 사이 상태 제약 하나, 위 파일 모양으로. 근거는 kit-g/heart-of-yours 31bbe981 과 heart-api 501a6f1 의 코드다. 아래 SQL 예시는 ExoApp 컴파일러가 쓰고 시험을 통과한 모양을 보이려고 붙인 것이고, 실제로는 `examples.jsonl` 에 있다. 이 앱은 사용자가 자기 row 만 보므로 예시는 모두 그 사용자가 보낸다.

````markdown
## heart.sets · stored
One set of an exercise in a workout: the exercise, the weight and reps, and whether and when the user ticked it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | a new uuid (v7) |
| `exercise_id` | text | user | its exercise in the workout; links to heart.workout_exercises |
| `weight` | real | user | the weight lifted, in kg; NULL until the user enters it |
| `reps` | integer | user | how many times it was lifted; NULL until the user enters it |
| `completed` | bool | user | 1 once the user ticks the set; a new set is 0 |
| `completed_at` | time (ISO 8601 text in UTC; moment) | app | when the user ticked it; NULL until ticked |

**Access**
- `sets.A1` The sets in the user's own workouts.
- `sets.A2` The user adds, changes and deletes them.

**Triggers**
- `sets.T1` When a set is ticked (completed from 0 to 1), the app stamps completed_at, makes it the row of heart.ticked, resumes its workout when the workout is paused, and starts its exercise's rest when the exercise has a rest timer. — basis: `shared/heart_state/lib/src/workouts.dart#markSetAsComplete`; `shared/heart_state/lib/src/workouts.dart#_closePause`; `lib/presentation/widgets/workout/rest.dart#startRest`

**State constraints**
- `sets.S1` weight and reps are not negative. — basis: `shared/heart_db/lib/src/migrations/0011.dart#sets_new`

## State constraints across tables
- `across.S1` A ticked set in heart.sets has a weight and reps when heart.exercises lists its exercise, through heart.workout_exercises, as a barbell lift. — basis: `shared/heart_models/lib/src/models/exercise_set.dart#canBeCompleted`
````

ExoApp 컴파일러가 쓴 SQL 예시(시험을 통과한 것):

- `sets.A2` — accepted: change the reps of s1, a set in the user's workout, to 10. refused: set s1's completed_at, which the app sets.
- `sets.T1` — the workout was paused at 10:05; at 10:12:00 the user ticks set s1, whose exercise has a 90-second rest timer → s1.completed_at is 10:12:00, heart.ticked holds s1, the workout's pauses gain 10:05–10:12:00 and paused_at is empty, and heart.rest holds s1's exercise with ends_at 10:13:30.
- `sets.S1` — refused: set weight to -5. accepted: set weight to 0.
- `across.S1` — accepted: tick a barbell set with weight 60 and reps 8. refused: tick a barbell set with no weight. refused: clear the weight of a ticked barbell set. refused: turn an exercise whose ticked sets have no weight into a barbell lift. accepted: tick a set of a duration exercise that has a duration and no weight.

## 남의 row 도 보이는 표

SNS 처럼 사용자가 남의 row 도 보는 앱에서는 접근 범위의 읽기와 쓰기가 갈린다: 남의 공개 글은 보지만 고치지는 못한다. 아래는 SNS 의 표 셋이다(`sns.follows` 항목은 줄인다).

````markdown
## sns.users · stored
One user: the name that others see.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the user |
| `name` | text | user | the name shown on the user's posts |
| `password_hash` | text, hidden | app | the hash of the password |

**Access**
- `users.A1` All users.
- `users.A2` The user changes the user's own name.

## sns.user_contacts · stored
One user's contact details, which only that user sees.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | text, key | app | the user; links to sns.users |
| `email` | text | user | the user's email address |

**Access**
- `user_contacts.A1` The user's own row.
- `user_contacts.A2` The user changes the email.

## sns.posts · stored
One post: its author, who may see it, its text and how many likes it has.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the post |
| `author_id` | text | app | the user who added it; links to sns.users |
| `visibility` | text | user | who sees it: `public`, `followers` or `private` |
| `body` | text | user | the text |
| `like_count` | integer | app | how many likes it has; 0 for a new post |

**Access**
- `posts.A1` Public posts, followers-only posts of the users whom the user follows in sns.follows, and the user's own posts.
- `posts.A2` The user adds posts.
- `posts.A3` The user changes the visibility and body of the user's own posts and deletes them.
````

ExoApp 컴파일러가 쓴 SQL 예시(시험을 통과한 것). 처음 row: alice 는 bob 을 팔로우한다. bob 은 전체 공개 글 1 과 팔로워 공개 글 2, carol 은 팔로워 공개 글 3 과 나만 보기 글 4, alice 는 나만 보기 글 5 를 썼다.

- `posts.A1` — alice 로 posts 를 읽으면 1, 2, 5 가 나오고 3, 4 는 나오지 않는다.
- `posts.A3` — alice 로: accepted: 글 5 의 body 를 바꾼다. refused: bob 의 글 1 의 body 를 바꾼다(볼 수 있지만 쓸 수 없는 row). 글 3 을 지우는 쓰기는 바뀐 row 가 0 개다(alice 에게 없는 row).
- `users.A1` — alice 로 `SELECT * FROM sns.users` 는 id 와 name 만 돌려준다.
- `user_contacts.A1` — alice 로 읽으면 alice 의 row 만 나온다.

## 한국어로 쓰는 state spec

app.json 이 `"language": "ko"` 인 앱(개발자 대상 실험처럼 개발자가 한국어를 읽는 앱)은 state spec 의 글을 모두 자연스러운 한국어로 쓴다: 표마다의 한 줄 설명, column 의 뜻, 접근 범위·자동 처리 규칙·상태 제약의 문장, minimal code library 함수의 글, 범위 밖의 항목. 다른 앱은 위의 예시처럼 영어로 쓰고, 그런 앱의 1단계가 받는 안내문에는 이 절이 없다.

- **그대로 두는 것**: ExoApp 컴파일러가 읽는 §파일 모양 의 표시는 영어 그대로 쓴다. 제목 줄, 절 제목(`## <앱 접두어>.<표> · stored`, `## State constraints across tables`, `## App code`, `## Skills`, `## Out of scope`), `**Time zone**`, `**Owner**`, `**Delete**`, `**Access**`, `**Triggers**`, `**State constraints**`, `**Keys**`, id, column 표의 머리 줄과 type·set by 칸, `· sql`·`· server`·`· device`, `follows <앱 접두어>.<표>`, `[unverified: …]` 가 그렇다. 표와 column 의 이름, 앱이 저장하는 값(값 목록의 낱말), SQL 도 그대로 쓴다. 표 이름에 조사를 붙일 때는 띄어 쓴다(`nb.meals` 의 row).
- **statement 안에서 도는 자동 처리 규칙**: `<쓰기의 조건> 때, <앱이 함께 하는 일>.` 조건은 "때," 로 끝난다. 예: "사용자가 식사를 더할 때, 날짜가 비어 있으면 앱은 그 사용자의 시간대로 오늘 날짜를 넣는다." 영어의 `When <쓰기의 조건>, <앱이 함께 하는 일>.` 과 같다.
- **저장 때 자동 처리 규칙**: `COMMIT 할 때, <앱 접두어>.<표> (또는 …) 의 row 가 바뀐 <묶음>마다 한 번, <앱이 하는 일>.` 예: "COMMIT 할 때, `nb.meals` 또는 `nb.meal_foods` 의 row 가 바뀐 식사마다 한 번, 앱은 그 식사의 상태를 음식마다의 반응에 맞춘다." 영어의 `At COMMIT, once for each <묶음> whose rows in <표> changed, <앱이 하는 일>.` 과 같다(§자동 처리 규칙).
- 형식 검사(`../exoapp/schema.py`)는 자동 처리 규칙의 영어 꼴과 이 두 꼴을 모두 받는다. 질문 목록, story 마다의 목록, 바뀐 것의 목록도 한국어로 쓴다. 4단계의 acceptance criteria 도 한국어로 쓰이고, 요청의 시각은 "오늘은 2026년 11월 27일 금요일이고, 지금은 저녁 8시입니다." 처럼 쓴다 (`../app_builder/README.md` §단계 의 4단계).
