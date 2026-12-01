# Original과 Ported에서 실제로 접근 가능한 state 대조

2026-12-01, 사용자가 §6.2의 state 노출 설명을 뒷받침할 실제 사례를 요청해 확인했다. 채점이나 기존 집계는 바꾸지 않는다.

## 확인한 사례: Tasks.org 8.7.1

아래 네 요청은 `runs/tasksorg-c1-20261201/grades.jsonl`에서 Original이 실패하고 `runs/tasksorg-c2-20261201/grades.jsonl`에서 Ported가 성공했다. 요청은 `tasksorg/requests/request_set.jsonl`에 있다. 이 경로들은 casablanca의 story_success 출력 폴더 기준이다. 이 앱은 기존 세 앱의 r5 추가 성공 15개에 포함되지 않는다.

API 제약은 릴리스 원문 [Astrid2TaskProvider.java](https://github.com/tasks/tasks/blob/8.7.1/app/src/main/java/com/todoroo/astrid/provider/Astrid2TaskProvider.java)와 실험 입력 `../story_support/inputs/tasksorg/releases/8.7.1/api/operations.jsonl`의 O0001·O0002에서 확인했다. `getTasks()`는 제목·우선순위 색·기한 두 칸·우선순위·ID·태그 이름의 고정된 일곱 칸만 반환한다. `getTags()`는 ID와 이름만 반환한다. `query()`는 요청한 projection과 selection을 `getTasks()`나 `getTags()`에 전달하지 않는다. 실험 bridge는 이 provider를 호출한다(`../shared/app_builder/apps/tasksorg/helper/src/com/dataact/bridge/BridgeService.java`).

| 요청 | Original에서 빠진 state | Ported의 실제 접근 | 결과 |
|---|---|---|---|
| U1-006: 헬스장 회원권 해지 작업의 메모에 적힌 사전 통보 기간은 며칠인가? | 작업의 `notes` | `tasks.notes` 조회 | 30일 |
| U1-015: Q4 launch 태그의 색은 deep orange인가 dark orange인가? | 태그의 `color`; API의 `importance_color`는 작업 우선순위 색으로 다른 속성 | `tagdata.color` 조회 | deep orange |
| U1-010: 수도꼭지 수리 작업 아래의 미완료 하위 작업은 몇 개인가? | `parent` 관계와 `completed` 상태 | `tasks`에서 부모 ID와 미완료 조건으로 집계 | 1개 |
| U1-115: Water plants 작업의 반복 간격은 며칠인가? | 작업의 `recurrence` | `tasks.recurrence` 조회 후 반복 규칙 해석 | 4일 |

실제로 실행된 SQL의 핵심은 다음과 같다. 문자열 값은 실행의 바인딩 인자다.

```sql
-- U1-006, 인자: 'Cancel Hilltop membership'
SELECT notes FROM tasksorg.tasks WHERE title = %s AND deleted = 0;

-- U1-015, 인자: 'Q4 launch'
SELECT color FROM tasksorg.tagdata WHERE name = %s;

-- U1-010, 먼저 부모 작업 ID 28을 찾은 뒤
SELECT count(*) AS n FROM tasksorg.tasks
WHERE parent = %s AND completed = 0 AND deleted = 0;

-- U1-115, 인자: '%Water plants%'
SELECT recurrence FROM tasksorg.tasks
WHERE title ILIKE %s AND deleted = 0;
```

본문용 예시 문장:

> Tasks.org's API lists tasks but omits their notes and recurrence rules, and lists tags without their colours. The state-centric agent reads these fields to answer questions such as how much notice a gym cancellation requires or how often a watering task repeats. It also joins a task to its unfinished subtasks, a relationship absent from the API's results.

## 기존 세 앱의 “6개” 분류를 그대로 원인 증거로 쓰면 안 되는 이유

기존 6개는 Original 실패·Ported 성공 15개를 Figure 2의 story 단위 지원 판정과 대조한 수다. 실제 요청의 모든 API 경로를 확인해 입증한 접근 불가능 사례의 수가 아니다. 여섯 요청의 r5 실행과 API 정의를 대조한 결과는 다음과 같다.

| 요청 | 확인 결과 |
|---|---|
| Immich U1-450, 업로드가 없던 날짜 수 | `AssetResponse`에 `assets.createdAt`은 없지만 `POST /api/search/metadata`의 `createdAfter`·`createdBefore`로 생성 시각을 조건에 쓸 수 있다(O0088). Original은 이 경로 대신 `updatedAfter`·`updatedBefore`로 검색해 오답을 냈다. “API가 업로드 시각에 접근할 방법이 없다”는 기존 본문 예시는 부정확하다. |
| Immich U1-464, sidecar 파일의 확장자 | Ported는 `assets.sidecarPath`를 읽어 `.xmp`라고 답했다. 일반 asset 응답에는 `sidecarPath`가 없고, 기록된 다운로드 API는 원본 파일만 반환한다(O0030·O0044·O0045). 파일 경로 비노출 사례로는 후보가 되지만, 요청의 파일 다운로드 자체가 Ported에서 수행됐다는 증거는 아니다. 채점은 확장자 답을 확인했다. |
| ListenBrainz U1-335, 특정 플레이어의 playing-now 지우기 | Original은 재생 기록을 삭제했고, Ported는 직접 삭제·수정이 거절된 뒤 재생 상태를 1초 길이의 다른 곡으로 대체했다. API도 `submit-listens`의 `playing_now`와 `duration`으로 상태를 대체할 수 있고, 읽기 응답은 `additional_info`를 포함한다(O0001·O0004). 이를 비공개 state의 증거로 쓰기 어렵다. |
| wger U1-062, 다음 운동 루틴 만들기 | API는 `is_active`를 인자로 받는다(O0033). Original은 기본값 true를 그대로 써 기존 스케줄을 비활성화했고, Ported는 false를 명시했다. state 비노출 사례가 아니다. |
| wger U1-238, Centurion까지 남은 운동 수 | Ported는 `manager_workoutsession`을 세어 답했다. Original도 API로 63회를 확인하고 100−63을 계산했지만 완료 응답을 내지 못했다. “지난 야간 집계”의 별도 cache state를 Ported가 읽은 것도 아니다. |
| wger U1-208, RIR을 1에서 3으로 변경 | API의 `PATCH /api/v2/setting/{id}/`는 `rir`을 받는다(O0057). Original도 마지막에 해당 변경을 했지만 완료 응답 전에 단계 제한에 닿았다. state 비노출 사례가 아니다. |

따라서 기존 6/15를 실제 요청의 접근 불가능 원인이 검증된 비율로 해석하거나, 그 비율로 “대부분”이라고 쓰면 안 된다. Tasks.org의 네 사례는 필드·관계의 비노출을 확인한 독립적인 예시다. 전체 요청의 실제 지원 여부와 새로운 비율은 요청별 대조가 끝난 뒤에 계산해야 한다.

## 근거 위치

- casablanca 출력 루트: `/data/users/hyunwoojung/efficient-agent/2-traces/dataact/story_success/`.
- 기존 여섯 요청: `runs/<app>-<c1|c2>-20261129r5/{grades,causes}.jsonl`와 `<app>/requests/request_set.jsonl`.
- Tasks.org 네 요청: `runs/tasksorg-<c1|c2>-20261201/{grades,causes}.jsonl`와 `tasksorg/requests/request_set.jsonl`.
- API 정의: `../story_support/inputs/<app>/releases/<release>/api/operations.jsonl`.
- 조사 때 읽은 실행의 사본은 `.context/ported-state-evidence-r5.json`, `.context/tasksorg-ported-gains.json`; 릴리스 provider 원문 사본은 `.context/Tasksorg-Astrid2TaskProvider-8.7.1.java`에 있다. `.context` 파일은 커밋하지 않는다.