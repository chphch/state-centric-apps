# 튜토리얼: 진행자 대본과 참가자 화면

세션의 10–35분(25분)에 쓰는 대본이다. 앞 10분은 개념을, 뒤 15분은 운동 기록 앱의 user story 둘로 따라 하기를 한다. 세션 전체의 시간표와 규칙은 설계 문서 `../README.md` §세션 이 갖는다.

## 읽기 전에

- `진행자:` 뒤의 글은 진행자가 소리 내어 하는 말이다. `참가자 화면:` 뒤의 블록은 그때 참가자가 보는 것이고, `참가자가 쓰는 것:` 뒤의 블록은 참가자가 직접 적는 것이다. 제목 옆의 시각은 세션을 시작한 뒤 지난 분이다.
- `{{명령}}` 은 진행자가 명령을 치는 자리다. 명령은 모두 진행자가 친다. 명령의 이름은 세션 도구가 정한다 (research-radar `.claude/plans/SP.133.md` §단계 의 "참가자의 작업 흐름").
- 예시 앱은 운동 기록 앱 Heart of yours 이고, 논문의 예시 앱과 같다. 과제 앱은 이 대본에서 보이지도 말하지도 않는다. 이유: 실험 원칙 2(답을 흘리지 않음, `../../../REQUIREMENTS.md` §평가).
- 진행자는 도구를 쓰는 법만 답한다. 무엇을 고칠지처럼 설계를 정하는 질문에는 이렇게 답한다: "그건 참가자님이 정하실 일입니다. 생각하신 대로 하시면 됩니다."
- 아래 참가자 화면의 내용은 형식을 보이려고 쓴 것이다. 보고서의 한국어 이름표는 지금 세션 도구(`../reports.py`)의 것을 따랐다. 파일럿 전에 아래 준비에서 미리 돌린 실제 산출물로 바꾼다.

## 준비 (세션 전)

- 운동 기록 앱의 story 둘(B0)과 앱 정의로 app builder 의 앱 하나를 만든다. 그 앱으로 세션 도구의 흐름을 한 번 끝까지 돌려 둔다: 1단계 초안과 질문 목록, B1 의 답을 반영한 1단계 반영 보고서, 2단계 결과 보고서, 4단계 결과 보고서. {{명령}}
  - 이유: 2단계와 4단계는 기계 시간으로 몇 분씩 걸려(NurtureBites 를 개발자 없이 돌린 실행에서 2단계 8분, 4단계 6분) 15분 안에 돌릴 수 없다.
  - 실제 4단계 결과에 실패한 criterion 이 없으면, B3 은 아래 화면 예시를 인쇄한 한 장으로 보인다.
- 그 앱의 서버를 띄워 두고, 튜토리얼 사용자의 운동 기록 몇 줄을 넣어 둔다. B4 에서 이 앱에 요청을 보낸다. {{명령}}
- 종이로 준비할 것: 한 쪽 요약(`summary.md`) 한 장, 논문의 Figure 1(`../../../paper/figures/fig_shared_state.tex`) 한 장. 한 쪽 요약은 본문 글자 9.5pt, 여백 12mm 로 출력하면 A4 한 장에 들어간다.
- 참가자의 작업 폴더를 만들어 둔다. 과제의 초안은 B5 에서 처음 연다. {{명령}}

## A. 개념 (10분)

진행자가 튜토리얼의 시작을 기록한다. {{명령}}

### A1. 이 방식으로 앱을 만든다는 것 (2분, 10–12분)

참가자 손에 있는 것: Figure 1 한 장.

진행자: "오늘은 앱을 만드는 새 방식을 써 보십니다. 보통은 앱이 할 일을 기능마다 함수로 짭니다. 이 방식에서는 앱이 기억하는 데이터와 그 데이터가 지킬 규칙을 문서로 적습니다. 이 문서를 state spec 이라고 부릅니다."

진행자: "앱이 기억하는 데이터 전체를 app state 라고 부릅니다. 운동 기록 앱이면 세트 기록, 방금 체크한 세트, 지금 돌고 있는 휴식이 app state 입니다."

진행자: "사용자는 이 앱을 AI agent 로 씁니다. agent 는 사용자의 말을 받아 앱을 대신 쓰는 AI 프로그램입니다. agent 는 app state 를 담은 표에 SQL statement 를 보내 읽고 씁니다. 앱의 서버는 statement 마다 state spec 의 규칙으로 검사합니다."

진행자: "그림의 위쪽 (a) 는 기능마다 함수를 만든 앱입니다. 함수가 둘이면 agent 는 그 두 가지만 할 수 있습니다. 아래쪽 (b) 는 같은 두 기능을 위해 state 와 규칙을 정의한 앱입니다. '방금 체크한 세트 취소'나 '지난주보다 무거우면 휴식 30초 늘리기'처럼 맞는 함수가 없는 요청도, 그 state 위에서 agent 가 해낼 수 있습니다."

### A2. state spec 의 부분 (4분, 12–16분)

참가자 손에 있는 것: 한 쪽 요약.

진행자: "요약의 첫 표를 봐 주세요. state spec 은 영어로 쓴 Markdown 문서 하나이고, 앱의 표마다 항목이 하나씩 있습니다."

진행자: "항목은 표의 이름과 종류로 시작합니다. stored 표는 값이 바뀌면 DB 안에서 일이 끝납니다. runtime 표는 앱의 돌고 있는 부분이 그 값을 따릅니다. 예를 들어 휴식이 끝나는 시각이 바뀌면 휴대폰에 걸린 알림도 옮겨져야 합니다."

진행자: "그 아래에 row 하나가 무엇을 담는지 한 줄로 적고, column 마다 type, 누가 쓰는지(set by), 뜻을 적습니다. set by 가 app 이면 앱이 채우고, 사용자는 그 column 을 쓰지 못합니다. 표와 column 을 적은 이 부분을 state schema 라고 부릅니다."

진행자: "그다음이 상태 규칙이고, 세 종류입니다. 접근 권한 규칙은 사용자가 어떤 데이터를 볼 수 있고, 무엇을 어떤 조건에서 추가·수정·삭제할 수 있는지 정합니다. 자동 처리 규칙은 데이터를 추가·수정·삭제했을 때 앱이 함께 처리할 일을 정합니다. 상태 제약은 변경을 마친 상태가 만족해야 하는 조건을 정하며, 화면에서는 '저장할 때 지켜야 할 조건'이라고 표시합니다. 파일에는 각각 Access, Triggers, State constraints 라는 표시로 저장됩니다."

진행자: "요약의 예시를 봐 주세요. sets.A1 은 그 사용자가 자기 운동의 세트만 본다는 문장입니다. across.S1 은 바벨 운동의 체크한 세트에는 무게와 횟수가 있어야 한다는 문장입니다. 이 문장은 세 표를 읽으므로, 문서 뒤쪽의 State constraints across tables 에 한 번만 적습니다. 자동 처리 규칙의 예는 '세트를 완료로 표시하면 완료 시각을 기록하고 해당 운동의 휴식을 시작한다'입니다."

진행자: "데이터 변경은 요약의 '쓰기가 지나는 차례'대로 처리됩니다. 접근 권한 규칙으로 변경을 허용하는지 확인하고, 자동 처리 규칙에 따라 앱이 추가 변경을 수행합니다. 저장할 때(COMMIT 할 때)는 상태 제약으로 처리가 끝난 상태를 검사합니다."

진행자: "두 가지를 더 말씀드립니다. Owner 와 Delete 는 여러 표에 똑같이 붙는 동작을 한 줄로 적는 선언입니다. Owner 는 사용자가 더한 row 의 주인을 앱이 채운다는 뜻이고, Delete 는 지워도 row 를 남기고 지운 시각만 적는다는 뜻입니다. 문서 맨 위의 Time zone 줄은 날짜와 시각의 시간대를 정합니다."

진행자: "state 로 나타낼 수 없는 일은 App code 절에 함수마다 적습니다. 이것을 minimal code library 라고 부릅니다. 이름과 인자, 하는 일, 무엇이 부르거나 따르는지만 적고, 함수의 코드는 오늘 쓰지 않습니다. 앱이 하지 않는 일은 Out of scope 에 이유와 함께 적습니다. SQL 은 어디에도 적지 않습니다. 도구가 문장을 SQL 로 옮깁니다."

### A3. 네 단계와 개발자가 하는 일 (3분, 16–19분)

진행자: "앱은 app builder 라는 도구가 네 단계로 만듭니다. 단계마다 도구가 일을 하고, 개발자는 그 결과를 검토합니다."

진행자: "1단계는 State spec writer 입니다. 도구가 user story 로 state spec 초안을 씁니다. user story 는 사용자가 바라는 기능을 'As a 역할, I want 기능, so that 이득' 꼴의 영어 한 문장으로 쓴 것입니다."

진행자: "story 가 정해 주지 않는 것이 있으면, 도구는 한쪽으로 정해 초안에 쓰고 질문 목록에 그 선택을 적습니다. 개발자는 질문마다 그 선택을 받거나 바꾸고 이유를 적습니다. 그다음 state spec 이 story 를 모두 해내는지 검토합니다. 고칠 곳은 답 파일에 적어 도구가 고치게 하거나, state spec 파일을 직접 고칩니다."

진행자: "2단계는 Translation checker 입니다. 도구가 상태 규칙을 하나씩 SQL 로 옮기고, 규칙마다 그 규칙을 지키는 예시와 어기는 예시를 써서 시험합니다. 지키는 예시는 받아들여져야 하고, 어기는 예시는 거절되어야 합니다. 이 단계는 혼자 돕니다. 끝나면 개발자는 예시가 뜻한 대로인지, 끝까지 통과하지 못한 규칙이 있는지 봅니다. 규칙의 문장을 고치려면 1단계로 돌아갑니다."

진행자: "3단계는 App generator 입니다. 도구가 서버와 state documentation 을 만듭니다. state documentation 은 agent 가 읽는 설명서입니다. 이 단계에서 개발자가 할 일은 없습니다."

진행자: "4단계는 Runtime tester 입니다. 도구가 story 마다 acceptance criteria 를 앱에서 돌립니다. acceptance criteria 는 story 가 되는지 보는 시험입니다. Given 은 처음 상태, When 은 agent 가 받는 요청, Then 은 기대 결과입니다. story 는 그 criteria 가 모두 통과해야 해낸 것입니다."

진행자: "오늘의 criteria 는 세션 전에 story 만 보고 써서 고정해 두었습니다. criteria 는 4단계 결과에서 처음 보시고, 오늘은 바꾸지 않습니다. 실패한 criterion 마다 도구가 원인과 돌아갈 곳을 적습니다. 개발자는 그것을 보고 고칠 곳을 정합니다. 오늘은 한 번 고쳐 다시 돌립니다."

### A4. 오늘 일하는 법 (1분, 19–20분)

진행자: "코드는 쓰지 않으십니다. 질문에 답하고, 나온 것을 검토하고, 고칠 곳을 정하시면 됩니다."

진행자: "일하시면서 생각을 소리 내어 말해 주세요. 무엇을 보고 계신지, 무엇이 헷갈리는지, 왜 그렇게 정하시는지요. 저는 그것을 적습니다. 녹음은 하지 않습니다."

진행자: "도구를 쓰는 법은 언제든 물어 주세요. 무엇을 고칠지는 제가 답하지 않습니다. 참가자님이 정하실 일이라서입니다. 단계를 돌리거나 다시 돌리고 싶으시면 말씀해 주세요. 명령은 제가 칩니다."

## B. 따라 하기 (15분)

### B0. 예시 앱과 story 둘 (1분, 20–21분)

진행자: "운동 기록 앱을 story 둘로 만들어 보겠습니다. 시간이 짧아서 각 단계는 미리 돌려 둔 결과를 봅니다. 참가자님은 개발자가 하는 일만 직접 해 보십니다." {{명령}}

참가자 화면 (앱의 목적과 story):

```
Heart of yours: a workout log: a user's exercises, workouts and the sets lifted in them, with a rest timer that the user's device follows.

- s1: As a lifter, I want to tick a set with the weight and reps I lifted, so that my workout history shows what I did.
- s2: As a lifter, I want a rest to start when I tick a set, so that I know when to lift next.
```

### B1. 1단계: 질문에 답하고 검토하기 (5분, 21–26분)

진행자: "1단계가 낸 것은 state spec 초안과 질문 목록입니다. 질문 목록부터 보겠습니다. 질문 1을 소리 내어 읽고, 어떻게 생각하시는지 말씀해 주세요." {{명령}}

참가자 화면 (질문 목록):

```
1. Must a ticked set have a weight and reps? I chose yes: every ticked set has both (sets.S2). (s1)
2. Does ticking a set start a rest when its exercise has no rest timer? I chose no: a rest starts only for an exercise with a rest timer (sets.T1). (s2)
```

진행자: "질문마다 도구가 고른 답과 그 답이 들어간 문장이 적혀 있습니다. 초안의 그 문장을 열어 보겠습니다." {{명령}}

참가자 화면 (state spec 초안의 일부):

```
## heart.sets · stored
One set of an exercise in a workout: the exercise, the weight and reps, and whether and when the user ticked it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | a new uuid (v7) |
| `exercise_id` | text | user | its exercise in the workout; links to heart.workout_exercises |
| `weight` | real | user | the weight lifted, in kg; NULL until the user enters it |
| `reps` | integer | user | how many times it was lifted; NULL until the user enters it |
| `completed` | bool | user | 1 once the user ticks the set; a new set is 0 |
| `completed_at` | time (ISO 8601 text in UTC; moment) | app | when the user ticked it; NULL until ticked |

**Access**
- `sets.A1` The sets in the user's own workouts.
- `sets.A2` The user adds, changes and deletes them.

**Triggers**
- `sets.T1` When a set is ticked (completed from 0 to 1), the app stamps completed_at, makes it the row of heart.ticked, and starts its exercise's rest when the exercise has a rest timer.

**State constraints**
- `sets.S1` weight and reps are not negative.
- `sets.S2` A ticked set has a weight and reps.
```

진행자: "튜토리얼에서는 답을 정해 드리겠습니다. 이 앱의 개발자는 바벨 운동만 무게와 횟수가 있어야 한다고 정했습니다. 맨몸에 무게를 더하는 운동(weighted bodyweight)은 횟수만 있으면 됩니다. 질문 2는 도구의 선택을 그대로 받습니다. 답 파일에 이렇게 적어 보세요." {{명령}}

참가자가 쓰는 것 (답 파일):

```
## Answers
1. Only a barbell lift needs a weight and reps; a weighted bodyweight exercise needs reps only. Why: a bodyweight set may have no weight to enter.
2. The chosen reading. Why: s2 is about exercises that have a rest timer.

## Review
none.
```

진행자: "Answers 에는 질문 번호마다 앱이 따를 답과 그 이유를 적습니다. Review 에는 state spec 이 story 를 해내지 못하는 곳마다 story 의 id 와 어떻게 해야 하는지를 적습니다. 없으면 none 이라고 적습니다. 답과 의견은 한국어나 영어 가운데 편한 쪽으로 쓰시면 됩니다."

진행자: "이 답을 넣으면 1단계가 state spec 을 고칩니다. 몇 분 걸리므로, 미리 반영해 둔 보고서를 보겠습니다." {{명령}}

참가자 화면 (1단계 반영 보고서의 일부):

```
# 1단계 반영 1 · Heart of yours

## 바뀐 곳
### 표 heart.sets
- 뺌 `sets.S2`: A ticked set has a weight and reps.
### 표 밖
- 더함 `across.S1`: A ticked set in heart.sets has a weight and reps when heart.exercises lists its exercise, through heart.workout_exercises, as a barbell lift.
```

진행자: "sets.S2 가 빠지고 across.S1 이 생겼습니다. state spec 파일을 직접 고치셔도 됩니다. 고치신 것을 제가 반영하면, 1단계가 형식을 검사하고 형식에 맞게 다듬은 곳을 보고서에 보입니다." {{명령}}

진행자: "검토하실 때는 요약 맨 아래의 '검토할 때 묻는 셋'을 보세요. story 마다 필요한 state 와 쓰기가 있는지, 규칙이 story 가 바라는 쓰기를 거절하지 않는지, 어느 story 도 바라지 않는 규칙이 있는지입니다."

### B2. 2·3단계: 기다린 뒤 규칙의 예시를 검토하기 (3분, 26–29분)

진행자: "2단계와 3단계는 혼자 돕니다. 과제에서는 10분쯤 걸리고, 그동안 하실 일은 없습니다. 지금은 미리 돌려 둔 2단계 결과 보고서를 보겠습니다." {{명령}}

참가자 화면 (2단계 결과 보고서의 일부):

```
# 2단계 결과 · Heart of yours
- 상태 규칙 9개 가운데 8개가 통과했다. 통과하지 못한 규칙 1개: `sets.T1`

## 통과하지 못한 규칙
### `sets.T1` · 트리거 · 통과하지 못함
문장: When a set is ticked (completed from 0 to 1), the app stamps completed_at, makes it the row of heart.ticked, and starts its exercise's rest when the exercise has a rest timer.
- 예시 1 · 받아야 하는 쓰기 · u1 이 보냄 → 예상대로
  - 무엇을 보나: at 10:12:00 u1 ticks set s1, whose exercise has a 90-second rest timer; its rest ends at 10:13:30
- 예시 2 · 받아야 하는 쓰기 · u1 이 보냄 → 예상과 다름
  - 무엇을 보나: at 10:12:40 u1 ticks set s2 of the same exercise while its rest runs; the rest now ends at 10:14:10
  - 실제: 받아들여졌지만, 휴식은 그대로 10:13:30 에 끝난다
2단계가 마지막으로 찾은 이유 (3회째 검토): The sentence does not say what a tick does while the exercise's rest is running. The example restarts the rest; the SQL keeps the rest that is running.

## 규칙마다의 예시
#### `across.S1` · 상태 제약 · 통과
- 예시 1 · 받아야 하는 쓰기 · u1 이 보냄 → 예상대로
  - 무엇을 보나: ticking a barbell set at 60 kg for 5 reps commits
- 예시 2 · 거절되어야 하는 쓰기 · u1 이 보냄 → 예상대로
  - 무엇을 보나: ticking a barbell set with no weight is refused
  - 기대: across.S1 가 거절한다
- 예시 3 · 거절되어야 하는 쓰기 · u1 이 보냄 → 예상대로
  - 무엇을 보나: turning an exercise whose ticked sets have no weight into a barbell lift is refused
  - 기대: across.S1 가 거절한다
```

진행자: "규칙마다 문장과 예시가 있습니다. 받아야 하는 쓰기는 규칙을 지키는 예시이고, 거절되어야 하는 쓰기는 규칙을 어기는 예시입니다. 예시를 읽고, 받아들여진 것과 거절된 것이 뜻하신 대로인지 보세요."

진행자: "across.S1 의 예시 3을 보세요. 무게가 없는 세트를 가진 운동을 바벨 운동으로 바꾸는 쓰기입니다. 이 쓰기는 세트 표를 건드리지 않지만, 규칙이 세 표를 읽으므로 COMMIT 때 거절됩니다."

진행자: "sets.T1 은 정한 횟수를 다 고쳐 돌려도 통과하지 못했습니다. 이유를 보면 문장이 정하지 않은 것이 있습니다. 휴식이 도는 중에 같은 운동의 세트를 체크하면 어떻게 되는지입니다. 이럴 때 개발자가 뜻을 정하고, 1단계에서 그 뜻이 드러나게 문장을 고칩니다. 문장이 바뀌면 2단계를 다시 돌립니다."

진행자: "3단계는 서버와 state documentation 을 만듭니다. agent 가 읽는 것은 이 설명서입니다. across.S1 같은 상태 제약은 그 제약이 읽는 표마다 설명서에 적힙니다."

### B3. 4단계: 결과와 원인을 보고 고칠 곳 정하기 (4분, 29–33분)

진행자: "4단계 결과 보고서입니다." {{명령}}

참가자 화면 (4단계 결과 보고서의 일부):

```
# 4단계 결과 · Heart of yours
- story 2개 가운데 1개를 해냈다 (그 story 의 criteria 가 모두 통과). criteria 3개 가운데 2개가 통과했다.

| story | 해냈나 | 통과한 criteria |
|---|---|---|
| s1 | 해냄 | 1/1 |
| s2 | 못함 | 1/2 |

#### s2.c2 · 통과하지 못함
- Given: An unticked set of an exercise that has no rest timer.
- When: Tick this set.
- Then: 확인 질문 "Is a rest running?" 의 답이 요청 전 "no", 요청 뒤 "yes"
- 확인 질문의 값: 요청 전 "no", 요청 뒤 "no"
- 원인: state spec 이 story 를 받치지 못함 (story 에 필요한 state 가 없거나, 규칙이 story 가 할 일을 거절하거나, 문장이 story 가 바라지 않는 것을 말한다)
  - 근거: sets.T1 starts a rest only for an exercise with a rest timer, and s2 asks for a rest whenever a set is ticked.
  - 돌아갈 곳: 1단계: 답 파일의 Review 에 고칠 곳을 쓰거나 state spec 파일을 고친다
  - 관련 규칙: `sets.T1`
```

진행자: "s2 는 criterion 하나가 실패해 해내지 못했습니다. 도구는 먼저 agent 가 보낸 statement 를 agent 없이 다시 돌려, 실패가 agent 때문인지 앱 때문인지 가립니다. 그다음 원인을 하나로 정하고 돌아갈 곳을 적습니다."

진행자: "원인은 이런 것들입니다. criterion 의 잘못, 시험 코드의 잘못, agent 의 계획 잘못, state spec 이 story 를 받치지 못함(1단계), 규칙의 SQL 이 문장대로 하지 않음(2단계), minimal code library 의 코드 잘못(3단계). 앞의 셋이면 state spec 에서 고칠 것은 없습니다. 2단계로 가는 것은 도구가 다음에 2단계를 돌릴 때 그 상황을 예시로 더해 다시 시험합니다. 3단계로 가는 것은 코드의 잘못이고, 오늘은 코드를 쓰지 않으므로 고치지 않습니다."

진행자: "1단계로 돌아온 실패는 참가자님이 정하십니다. 질문 2에서 받은 선택이 여기서 다시 나왔습니다. state spec 을 바꿔야 한다고 보시면 Review 에 적거나 state spec 파일을 고치십니다. criterion 이 story 보다 많이 묻는다고 보시면 그렇게 말씀해 주세요. criteria 는 오늘 바꾸지 않으므로, 그 criterion 은 실패로 남습니다."

참가자가 쓰는 것 (답 파일, state spec 을 바꾸기로 한 경우):

```
## Review
- s2: every exercise has a rest timer, 90 seconds unless the user sets another, so ticking any set starts a rest.
```

진행자: "이것을 반영하면 1단계가 state spec 을 고치고, 2단계부터 4단계까지 다시 돕니다. 과제에서는 이것을 한 번 합니다."

### B4. 앱에 요청 보내 보기 (1분, 33–34분)

진행자: "과제의 마지막 5분에는 만드신 앱에 요청을 보내 보십니다. 운동 기록 앱으로 한 번 해 보겠습니다. 이 앱의 사용자로서 agent 에게 할 말을 말씀해 주세요. 제가 그대로 보내겠습니다." {{명령}}

참가자가 하는 일: 요청 하나를 말한다. 예: "Tick my unticked bench press set at 60 kg for 5 reps."

참가자 화면: agent 가 보낸 SQL statement 마다 받아들여졌는지 거절됐는지와 그 결과, 그리고 agent 의 답.

진행자: "agent 가 보낸 statement 와 그 결과가 차례로 보입니다. 규칙이 거절한 statement 에는 그 규칙의 id 가 함께 나옵니다."

### B5. 과제로 넘어가기 (1분, 34–35분)

진행자: "이제 과제입니다. 만드실 앱의 목적과 user story 8개, 그리고 1단계의 초안과 질문 목록을 드리겠습니다." {{명령}}

진행자: "시간은 75분입니다. 1단계에 40분, 2·3단계를 기다리고 결과를 검토하는 데 15분, 4단계에 20분을 씁니다. 4단계의 마지막 5분에는 앱에 요청 둘을 보내 보십니다. 75분이 되면 그때의 state spec 이 마지막 state spec 입니다."

진행자: "생각을 소리 내어 말씀해 주시는 것, 부탁드립니다."

진행자가 과제의 시작을 기록한다. {{명령}}

진행자 메모: 마지막 5분의 요청 둘은 참가자가 정한다(설계 문서 §세션 의 "자기 앱에 요청 둘을 직접 해 본다"). 생각나지 않으면 "앱에 들어 있는 것 가운데 궁금한 것을 물어보세요"라고만 말하고, 예를 들지 않는다. 이유: 진행자가 든 예가 참가자의 요청을 정한다.

## 시간이 모자랄 때

- B4 를 빼고, 과제의 마지막 5분에 처음 해 보게 한다.
- B2 의 3단계 설명을 한 문장으로 줄인다.
- A1 은 줄이지 않는다. 이유: 참가자가 이 방식이 무엇을 바꾸는지 모르면 나머지 설명을 따라가기 어렵다.

## 튜토리얼이 끝나면

- 운동 기록 앱의 서버를 내린다. {{명령}}
