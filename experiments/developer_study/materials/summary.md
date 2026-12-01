# state spec 한 쪽 요약

앱 명세서(state spec)는 앱의 표와 그 규칙을 문장으로 적은 문서다. 표와 column 의 뜻이 state schema이고, 접근 권한 규칙·자동 처리 규칙·상태 제약이 상태 규칙이다. app builder 는 이 문서로 표, 규칙 검사, agent(사용자의 말을 받아 앱을 대신 쓰는 AI 프로그램)가 읽는 설명서를 만든다. 이 세션에서는 SQL, 예시, `## Skills` 절, UI 표(화면이 따르는 표)를 쓰지 않는다.

## 문서의 부분

| 파일에 쓰는 모양 | 담는 것 |
|---|---|
| `**Time zone** Asia/Seoul` | 날짜와 시각의 시간대. 제목 다음 줄에 한 번 쓴다 |
| `## heart.sets · stored` | 표 하나에 항목 하나. 아래 한 줄에 row 하나가 담는 것을 적는다. stored 는 값이 바뀌면 DB 안에서 끝나는 표, runtime 은 앱의 돌고 있는 부분(기기의 알림 등)이 따르는 표다 |
| column 표 | column 마다 type, set by(누가 쓰는지: `user`, `app`, `user, app`), what it holds(뜻, 단위, 없을 때의 값) |
| ``**Owner** `user_id` `` | 사용자가 row 를 더하면 앱이 이 column 을 그 사용자로 채운다 |
| ``**Delete** `deleted_at` `` | 사용자가 row 를 지우면 앱이 row 를 남기고 이 column 에 지운 시각을 적는다 |
| `**Access**` | 접근 권한 규칙. `<표>.A1` 은 그 사용자가 볼 수 있는 row, `A2` 부터는 보이는 데이터 가운데 무엇을 어떤 조건에서 추가·수정·삭제할 수 있는지 정한다. 쓰기 전 값과 비교하는 조건(더한 뒤 바뀌지 않는 column 등)과 누가 썼는지에 달린 조건도 여기 적는다 |
| `**Triggers**` | 자동 처리 규칙(`<표>.T1`, …). 데이터를 추가·수정·삭제했을 때 앱이 함께 처리할 일을 정한다. 예를 들어 세트를 완료로 표시하면 완료 시각을 기록하고 해당 운동의 휴식을 시작한다. `When <쓰기>, <앱이 함께 하는 일>.` 은 그 statement 안에서, `At COMMIT, once for each <묶음> whose rows in <표> changed, <앱이 하는 일>.` 은 저장할 때 바뀐 묶음마다 한 번 돈다 |
| `**State constraints**` | 상태 제약(`<표>.S1`, …). 변경을 마친 상태가 만족해야 하는 조건을 정한다. 화면에서는 “저장할 때 지켜야 할 조건”으로 표시한다 |
| `**Keys**` | row 하나가 key 하나인 표(앱 설정 등)만 쓴다. key 마다 값의 모양, 기본값, 앱이 하는 일 |
| `## State constraints across tables` | 여러 표를 읽는 상태 제약(`across.S1`, …). 한 번만 쓰고, 읽는 표의 이름을 모두 적는다 |
| `## App code` | minimal code library: state 로 나타낼 수 없는 일. 함수마다 이름과 인자, 하는 일, 무엇이 부르거나 따르는지, 결과를 쓰는 column 을 적는다. `· sql` 은 부작용 없는 계산, `· server` 는 앱 밖의 일, `· device` 는 기기의 OS 기능이고, 뒤의 둘은 따르는 표를 `follows <표>` 로 먼저 적는다 |
| `## Out of scope` | 앱이 하지 않는 일과 그 이유 |

- type 의 첫 낱말은 `text`, `integer`, `real`, `bool`(0 또는 1), `time`(괄호에 저장 모양), `json`, `blob` 가운데 하나다. row 를 가리키는 column 은 type 끝에 `, key` 를 단다.
- id 는 표마다 A1, T1, S1 부터 매기고 다시 쓰지 않는다. 거절 메시지와 시험 결과가 이 id 로 규칙을 가리킨다.
- 시각에 따라 달라지는 state(휴식이 끝났는지 등)는 저장한 시각과 지금 시각으로 나타내고, 예약 작업은 두지 않는다.

```
운동 기록 앱의 예:
- `sets.A1` The sets in the user's own workouts.
- `across.S1` A ticked set in heart.sets has a weight and reps when heart.exercises lists its exercise, through heart.workout_exercises, as a barbell lift.
```

## 쓰기가 지나는 차례

| 차례 | 언제, 하는 일 |
|---|---|
| 1. 접근 권한 규칙 | statement 가 오자마자. 볼 수 없는 row 는 없는 것과 같다. 볼 수 있지만 쓸 수 없는 row 에 오는 쓰기는 그 문장의 id 와 함께 거절한다 |
| 2. 자동 처리 규칙 | 같은 statement 안에서. 조건에 맞으면 앱이 추가 변경을 자동으로 수행한다. 앱의 쓰기는 접근 권한 규칙으로 검사하지 않는다 |
| 3. 저장 때의 자동 처리 규칙 | COMMIT 할 때. 바뀐 묶음마다 한 번 앱이 추가 변경을 자동으로 수행한다 |
| 4. 상태 제약 | COMMIT 할 때. 누가 썼든 끝난 state 를 보고, 깬 row 가 새로 생기면 거절한다. 도중의 state 는 깨져도 된다 |

## 검토할 때 묻는 셋

(1) story 마다 필요한 state 와 쓰기가 있는가. (2) 규칙이 story 가 바라는 쓰기를 거절하지 않는가. (3) 어느 story 도, 앱의 목적도 바라지 않는 규칙이 있는가.
