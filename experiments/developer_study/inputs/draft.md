# NurtureBites state schema — study-draft-ko

**Time zone** per user: `nb.profiles.time_zone` in the row whose `user_id` is the user, else Asia/Seoul

## nb.profiles · stored
보호자 한 사람의 프로필: 그 사람의 시간대와, 프로필 답(가족의 음식 선택과 받아들이는 음식)을 마지막으로 바꾼 시각.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | text, key | app | 이 프로필의 보호자. 보호자마다 row 는 하나뿐이다(DB 가 두 번째 row 를 거절한다) |
| `time_zone` | text | user | 보호자의 시간대 IANA 이름(예: `Asia/Seoul`). 비어 있으면(NULL) 앱은 `Asia/Seoul` 을 쓴다. 식사 날짜의 기본값인 오늘은 이 시간대로 정한다 |
| `updated_at` | time (ISO 8601 text in UTC; moment) | app | 이 row 나 그 보호자의 `nb.family_food_choices`·`nb.accepted_foods` 가 마지막으로 바뀐 시각. 아무것도 바꾸지 않았으면 NULL |

**Owner** `user_id`

**Access**
- `profiles.A1` 그 사용자의 row.
- `profiles.A2` 사용자는 자기 row 를 더하고 그 row 의 time_zone 을 바꾼다. row 를 지우지는 못한다.

**Triggers**
- `profiles.T1` COMMIT 할 때, `nb.profiles` 또는 `nb.family_food_choices` 또는 `nb.accepted_foods` 의 row 가 바뀐 보호자마다 한 번, 앱은 그 보호자의 `nb.profiles` row 의 updated_at 에 지금 시각을 적는다. 그 보호자의 row 가 없으면 time_zone 이 빈 row 를 만들어 적는다.

**State constraints**
- `profiles.S1` time_zone 은 비어 있거나 DB 가 아는 IANA 시간대 이름이다.

## nb.family_food_choices · stored
보호자가 답한 가족의 음식 선택 하나: 가족이 피하는 것인지, 자주 먹는 것인지, 그 밖의 원칙인지와 그 음식이나 원칙.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | 새 uuid (v7) |
| `user_id` | text | app | 이 답을 적은 보호자; `nb.profiles` 의 `user_id` 와 같은 사용자 |
| `kind` | text | user | 선택의 갈래: `avoid`(가족이 먹지 않거나 피하는 음식·재료, 예: 돼지고기), `regular`(가족이 자주 먹는 음식·요리, 예: 된장국), `other`(그 밖의 원칙, 예: 저녁은 다 같이 같은 음식을 먹는다). `suggest_foods` 는 `avoid` 와 `regular` 만 계산에 쓰고, `other` 는 글 그대로 보호자와 agent 가 읽는다 |
| `item` | text | user | 그 음식·재료의 이름이나 원칙의 글. `avoid`·`regular` 에서는 음식이나 재료 이름 하나를 적는다 |
| `note` | text | user | 덧붙이는 말(예: 명절에만). 없으면 NULL |

**Owner** `user_id`

**Access**
- `family_food_choices.A1` 그 사용자의 row.
- `family_food_choices.A2` 사용자는 row 를 더하고, 자기 row 의 kind·item·note 를 바꾸고, 지운다.

**State constraints**
- `family_food_choices.S1` kind 는 `avoid`, `regular`, `other` 가운데 하나다.
- `family_food_choices.S2` item 은 앞뒤 공백을 뺀 뒤 빈 글자가 아니다.

## nb.accepted_foods · stored
아이가 익숙하게 받아들이는 음식 하나: 그 이름과, 받아들이는 모양, 덧붙이는 말.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | 새 uuid (v7) |
| `user_id` | text | app | 이 음식을 적은 보호자 |
| `name` | text | user | 음식 이름(예: 바나나, 계란말이) |
| `form` | text | user | 아이가 받아들이는 모양이나 조리법(예: 잘게 썬, 차갑게, 소스 없이). 없으면 NULL 이고 어떤 모양이든 받아들인다는 뜻은 아니다 |
| `note` | text | user | 덧붙이는 말. 없으면 NULL |

**Owner** `user_id`

**Access**
- `accepted_foods.A1` 그 사용자의 row.
- `accepted_foods.A2` 사용자는 row 를 더하고, 자기 row 의 name·form·note 를 바꾸고, 지운다.

**State constraints**
- `accepted_foods.S1` name 은 앞뒤 공백을 뺀 뒤 빈 글자가 아니다.

## nb.meals · stored
보호자가 아이에게 차린 식사 하나: 날짜, 식사 종류, 장소·상황, 음식 목록이 완성됐는지, 반응이 어디까지 적혔는지, 마지막 저장의 결과와 시각.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | 새 uuid (v7) |
| `user_id` | text | app | 이 식사를 적은 보호자 |
| `meal_date` | time (ISO 8601 text in local time; day) | user, app | 식사한 날짜(보호자의 시간대). 더할 때 비어 있으면 앱이 오늘 날짜를 넣는다(`meals.T1`). 둘러보기는 이 날짜의 최신순으로 정렬한다 |
| `meal_type` | text | user | 식사 종류: `breakfast`, `lunch`, `dinner`, `snack`. 초안에서는 비어 있을(NULL) 수 있다. 같은 날짜 안에서는 이 차례로 정렬하고 빈 것은 맨 뒤다 |
| `setting` | text | user | 선택 사항인 장소·상황을 적은 글(예: 집, 어린이집, 외식, 할머니 댁, 동생과 함께). 없으면 NULL |
| `list_status` | text | user, app | 음식 목록의 상태: `draft`(끝나지 않은 초안) 또는 `complete`(완성된 음식 목록). 새 식사는 사용자가 주지 않으면 `draft` 다. 사용자가 `complete` 로 저장했는데 완성 조건이 모자라면 앱이 `draft` 로 되돌린다(`meals.T3`) |
| `outcome_status` | text | app | 음식마다의 반응이 어디까지 적혔는지: `none`(반응이 적힌 음식이 없음, 음식이 없을 때도), `partial`(일부 음식만), `done`(모든 음식). 새 식사는 `none` 이다. 둘러보기에서 끝내지 못한 기록을 찾을 때 쓴다 |
| `save_result` | text | app | 이 식사를 마지막으로 저장한 결과: `saved`(사용자가 정한 list_status 그대로 저장됨) 또는 `kept_as_draft`(`complete` 로 저장하려 했으나 모자라 초안으로 남김). 아직 저장 때 트리거가 돌지 않았으면 NULL |
| `save_issue` | text | app | save_result 가 `kept_as_draft` 일 때 모자란 것을 이 차례로 쉼표로 이은 글: `meal_type`(식사 종류가 없음), `foods`(음식이 없음). 예: `meal_type,foods`. save_result 가 `saved` 이면 NULL |
| `saved_at` | time (ISO 8601 text in UTC; moment) | app | 이 식사나 그 음식·재료·이유가 마지막으로 저장된 시각 |

**Owner** `user_id`

**Access**
- `meals.A1` 그 사용자의 식사.
- `meals.A2` 사용자는 식사를 더하고, 자기 식사의 meal_date·meal_type·setting·list_status 를 바꾸고, 지운다.

**Triggers**
- `meals.T1` 사용자가 식사를 더할 때, meal_date 가 비어 있으면 앱은 그 사용자의 시간대로 오늘 날짜를 넣고, list_status 가 비어 있으면 `draft` 를, outcome_status 에 `none` 을 넣는다.
- `meals.T2` 식사가 지워질 때, 앱은 그 식사의 `nb.meal_foods` 의 음식을 모두 지운다(그 음식의 재료와 이유는 `meal_foods.T1` 이 지운다).
- `meals.T3` COMMIT 할 때, `nb.meals` 또는 `nb.meal_foods` 또는 `nb.food_ingredients` 또는 `nb.difficulty_reasons` 의 row 가 바뀐 식사마다 한 번, 앱은 그 식사가 남아 있으면 저장 결과를 맞춘다: list_status 가 `complete` 인데 meal_type 이 비었거나 `nb.meal_foods` 에 그 식사의 음식이 없으면 list_status 를 `draft` 로 되돌리고 save_result 를 `kept_as_draft` 로, save_issue 에 모자란 것을 적는다. 그렇지 않으면 save_result 를 `saved` 로 하고 save_issue 를 비운다. 그리고 `nb.meal_foods` 의 outcome 이 있는 음식의 수로 outcome_status 를 `none`·`partial`·`done` 으로 맞추고, saved_at 에 지금 시각을 적는다.

**State constraints**
- `meals.S1` meal_date 가 있다.
- `meals.S2` meal_type 은 비어 있거나 `breakfast`, `lunch`, `dinner`, `snack` 가운데 하나다.
- `meals.S3` list_status 는 `draft` 또는 `complete` 다.
- `meals.S4` list_status 가 `complete` 이면 meal_type 이 있다.

## nb.meal_foods · stored
한 식사에 차린 음식 하나: 그 이름과 모양·자세한 내용, 그리고 그 음식 전체에 일어난 일.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | 새 uuid (v7). 한 식사 안에서 음식은 이 id 의 차례(더한 차례)로 보인다 |
| `meal_id` | text | user | 이 음식을 차린 식사; `nb.meals` 의 `id`. 더한 뒤에는 바뀌지 않는다 |
| `name` | text | user | 음식 이름(예: 브로콜리, 김치볶음밥) |
| `form` | text | user | 선택 사항인 모양이나 조리법(예: 데친, 잘게 썬, 퓌레, 통째로). 없으면 NULL. 고치면 이 음식에 적힌 반응과 이유는 고친 음식과 모양을 가리킨다 |
| `detail` | text | user | 선택 사항인 그 밖의 자세한 내용(예: 양, 간, 함께 낸 소스). 없으면 NULL |
| `outcome` | text | user | 이 음식 전체에 일어난 일: `ate_well`(잘 먹음), `ate_some`(조금 먹음), `tasted`(맛만 봄), `touched`(만지거나 냄새만 맡음), `picked_out`(골라냄), `refused`(거부함), `not_served`(결국 내지 않음). 아직 적지 않았으면 NULL. `ate_some`·`tasted`·`touched`·`picked_out`·`refused` 는 어려움이 있었다는 뜻이고, 이때만 이 음식에 가능한 이유를 적을 수 있다(`across.S3`) |
| `outcome_note` | text | user | 일어난 일에 덧붙이는 말(예: 두 입 먹고 뱉음). 없으면 NULL |

**Access**
- `meal_foods.A1` `nb.meals` 에서 그 사용자의 식사에 있는 음식.
- `meal_foods.A2` 사용자는 자기 식사에 음식을 더하고, 그 음식의 name·form·detail·outcome·outcome_note 를 바꾸고, 지운다. meal_id 는 더할 때 그 사용자의 식사로만 정하고, 더한 뒤에는 바꾸지 않는다.

**Triggers**
- `meal_foods.T1` 음식이 지워질 때, 앱은 그 음식의 `nb.food_ingredients` 의 재료와 `nb.difficulty_reasons` 의 이유를 모두 지운다.

**State constraints**
- `meal_foods.S1` name 은 앞뒤 공백을 뺀 뒤 빈 글자가 아니다.
- `meal_foods.S2` outcome 은 비어 있거나 `ate_well`, `ate_some`, `tasted`, `touched`, `picked_out`, `refused`, `not_served` 가운데 하나다.

## nb.food_ingredients · stored
한 음식의 재료 하나: 그 이름과, 보호자가 골라 적은 그 재료에 일어난 일.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | 새 uuid (v7). 한 음식 안에서 재료는 이 id 의 차례로 보인다 |
| `food_id` | text | user | 이 재료가 든 음식; `nb.meal_foods` 의 `id`. 더한 뒤에는 바뀌지 않는다 |
| `name` | text | user | 재료 이름(예: 양파, 당근) |
| `outcome` | text | user | 이 재료에 일어난 일. 값은 `nb.meal_foods.outcome` 과 같은 목록이고 어려움의 뜻도 같다. 보호자가 반응을 적기로 고른 재료만 값이 있고, 나머지는 NULL(재료로 적어 두기만 함) |
| `note` | text | user | 덧붙이는 말(예: 양파만 골라냄). 없으면 NULL |

**Access**
- `food_ingredients.A1` `nb.meal_foods` 와 `nb.meals` 에서 그 사용자의 식사에 있는 음식의 재료.
- `food_ingredients.A2` 사용자는 자기 음식에 재료를 더하고, 그 재료의 name·outcome·note 를 바꾸고, 지운다. food_id 는 더할 때 그 사용자의 음식으로만 정하고, 더한 뒤에는 바꾸지 않는다.

**Triggers**
- `food_ingredients.T1` 재료가 지워질 때, 앱은 그 재료를 가리키는 `nb.difficulty_reasons` 의 이유를 지운다.

**State constraints**
- `food_ingredients.S1` name 은 앞뒤 공백을 뺀 뒤 빈 글자가 아니다.
- `food_ingredients.S2` outcome 은 비어 있거나 `ate_well`, `ate_some`, `tasted`, `touched`, `picked_out`, `refused`, `not_served` 가운데 하나다.

## nb.difficulty_reasons · stored
한 음식이 어려웠던 가능한 이유 하나: 그 음식, 이유가 가리키는 재료(있으면), 이유의 갈래와 덧붙이는 말. 보호자가 관찰한 가능성이고, 앱은 이것을 확정된 원인으로 다루지 않는다.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | 새 uuid (v7) |
| `food_id` | text | user | 이 이유를 적은 음식; `nb.meal_foods` 의 `id`. 더한 뒤에는 바뀌지 않는다 |
| `ingredient_id` | text | user | 이 이유가 그 음식의 어느 재료에 대한 것인지; `nb.food_ingredients` 의 `id`. 음식 전체에 대한 이유면 NULL |
| `reason` | text | user | 가능한 이유의 갈래: `texture`(식감), `taste`(맛), `smell`(냄새), `temperature`(온도), `appearance`(모양·색), `unfamiliar`(낯선 음식), `mixed`(다른 음식과 섞임), `portion`(양), `not_hungry`(배고프지 않음), `tired_or_unwell`(피곤하거나 몸이 안 좋음), `distracted`(주의가 흩어짐), `other`(그 밖의 이유; note 에 적는다) |
| `note` | text | user | 덧붙이는 말(예: 덩어리가 있으면 뱉는 것 같음). 없으면 NULL. reason 이 `other` 이면 꼭 있다 |

**Access**
- `difficulty_reasons.A1` `nb.meal_foods` 와 `nb.meals` 에서 그 사용자의 식사에 있는 음식의 이유.
- `difficulty_reasons.A2` 사용자는 자기 음식에 이유를 더하고, 그 이유의 ingredient_id·reason·note 를 바꾸고, 지운다. food_id 는 더할 때 그 사용자의 음식으로만 정하고, 더한 뒤에는 바꾸지 않는다.

**State constraints**
- `difficulty_reasons.S1` reason 은 `texture`, `taste`, `smell`, `temperature`, `appearance`, `unfamiliar`, `mixed`, `portion`, `not_hungry`, `tired_or_unwell`, `distracted`, `other` 가운데 하나다.
- `difficulty_reasons.S2` reason 이 `other` 이면 note 가 앞뒤 공백을 뺀 뒤 빈 글자가 아니다.
- `difficulty_reasons.S3` 같은 음식에서 같은 재료(또는 둘 다 재료 없음)와 같은 reason 을 가진 이유는 하나뿐이다.

## State constraints across tables
- `across.S1` `nb.meals` 에서 list_status 가 `complete` 인 식사에는 `nb.meal_foods` 의 음식이 하나 이상 있다.
- `across.S2` `nb.difficulty_reasons` 의 이유가 ingredient_id 로 재료를 가리키면, 그 재료는 `nb.food_ingredients` 에서 그 이유와 같은 food_id 를 가진 재료다.
- `across.S3` `nb.difficulty_reasons` 의 이유는, 그 음식의 `nb.meal_foods` 의 outcome 이 어려움(`ate_some`, `tasted`, `touched`, `picked_out`, `refused`)이거나, 그 이유가 가리키는 `nb.food_ingredients` 의 재료의 outcome 이 어려움일 때만 있다.

## App code
- `search_meals(query)` · sql: 그 사용자가 볼 수 있는 식사 가운데, query 가 `nb.meals` 의 setting, `nb.meal_foods` 의 name·form·detail·outcome_note, `nb.food_ingredients` 의 name·note, `nb.difficulty_reasons` 의 note 에 들어 있는 식사를 찾는다. 대소문자, 앞뒤 공백, 띄어쓰기의 차이는 무시한다(`고구마 맛탕` 과 `고구마맛탕` 은 맞는다). 맞은 곳마다 한 줄씩 meal_id, 맞은 곳의 갈래(`setting`, `food`, `ingredient`, `reason`), 맞은 음식의 id(setting 이면 NULL)를 돌려주고, 식사의 meal_date 최신순, 같은 날짜에서는 meal_type 의 차례로 정렬한다. query 가 비어 있으면 아무 줄도 돌려주지 않는다. 앱 화면의 기록 찾기와 agent 의 SELECT statement 가 부르고, 아무것도 쓰지 않는다. 날짜·종류·상태로 둘러보는 것은 이 함수 없이 `nb.meals` 를 읽는다.
- `suggest_foods(meal_type, how_many)` · sql: 그 사용자의 지금 `nb.accepted_foods`, `nb.family_food_choices` 와 `nb.meals`·`nb.meal_foods`·`nb.food_ingredients`·`nb.difficulty_reasons` 의 기록을 읽어, 다음 식사에 내볼 음식 제안을 많아야 how_many 개 돌려준다. 줄마다 name, form, source(`accepted_food`, `regular_family_food`, `ate_well_before`, `retry_with_change`)와 basis(제안의 근거를 적은 한국어 글)를 돌려준다. 출발점은 받아들이는 음식, kind 가 `regular` 인 가족 음식, 전에 `ate_well` 로 적힌 음식이다. kind 가 `avoid` 인 item 과 이름이 맞는 음식(음식 이름이나 재료 이름이 맞는 것)은 빼고, 이름은 대소문자·앞뒤 공백·띄어쓰기를 무시하고 견준다. 어려움이 적힌 음식은 한 번의 기록으로 빼지 않고, 적힌 가능한 이유를 피하는 다른 form 으로 다시 내보자는 `retry_with_change` 제안이 될 수 있으며, 그 basis 는 이유를 "~때문일 수 있다"처럼 가능성으로만 적고 원인으로 단정하지 않는다. meal_type 이 주어지면 그 종류의 식사 기록을 더 무겁게 보고, 비어 있으면 모든 식사를 같게 본다. 늘 지금의 row 를 읽으므로 프로필을 고치면 다음 호출부터 바로 쓰인다. 앱 화면의 제안 보기와 agent 의 SELECT statement 가 부르고, 아무것도 쓰지 않는다.

## Out of scope
- 다른 보호자와 기록을 함께 보거나 나누기: 공유를 말하는 story 가 없어, 보호자마다 자기 기록만 보고 쓴다.
- 한 계정에서 여러 아이를 따로 기록하기: story 가 한 아이를 말하므로 계정 하나가 아이 하나다.
- 연결이 끊겨 서버에 닿지 못한 쓰기를 기기에 두었다가 다시 보내기: 서버에 닿지 않은 statement 는 state 에 남지 않으므로 state spec 이 다룰 수 없고, 이 앱은 UI 표를 두지 않는다. 저장이 완성 조건 때문에 실패하지 않게 하는 것은 `meals.T3` 가 맡는다.
- 가능한 이유를 확정된 원인으로 판정하기: 보호자의 관찰은 가능성으로만 남기고 쓴다(s6).
- 알레르기 진단, 영양 분석, 의학적 조언: story 가 요청하지 않았고, 앱은 `avoid` 로 적힌 것을 제안에서 뺄 뿐 의학적 판단을 하지 않는다.
- 음식 사진 저장: story 가 요청하지 않았다.
- 지운 식사·음식 되살리기: story 가 요청하지 않아, 지우면 row 를 남기지 않는다.
