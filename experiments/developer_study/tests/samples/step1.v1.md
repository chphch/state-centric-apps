# NurtureBites state schema — v1

**Time zone** per user: `nb.profiles.time_zone` in the row whose `user_id` is the user, else UTC

## nb.profiles · stored
One caregiver's profile: the profile answers about the child's family (the family's diet and a note on it), the caregiver's time zone, and when the answers last changed.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | text, key | app | the caregiver; one row per user (a second row for the same user is refused as a duplicate key) |
| `diet` | text | user | the family's food choice as a diet: `no_restriction`, `vegetarian`, `vegan`, `pescatarian`, `halal`, `kosher` or `other`; NULL until answered. nb_suggest_foods keeps its suggestions within this diet |
| `diet_note` | text | user | the family's own words on its food choices (for example what `other` means, or "no pork, otherwise anything"); NULL when not given |
| `time_zone` | text | user | the IANA name of the caregiver's time zone (for example `Asia/Seoul`), which the device's app fills from the device; NULL means UTC. Meal dates, "today" and saved times are read in this zone. It is a device setting, not a profile answer, so changing it does not move answers_updated_at |
| `answers_updated_at` | time (ISO 8601 text in UTC; moment) | app | when the caregiver last changed a profile answer: diet or diet_note here, or the caregiver's rows in nb.family_foods or nb.familiar_foods (`profiles.T1`); a write that changes only time_zone leaves it as it is; NULL until then |

**Owner** `user_id`

**Access**
- `profiles.A1` The user's own row.
- `profiles.A2` The user adds the user's own row and changes its diet, diet_note and time_zone.

**Triggers**
- `profiles.T1` At COMMIT, once for each user whose rows in nb.family_foods or nb.familiar_foods, or whose diet or diet_note in nb.profiles, changed, the app sets answers_updated_at of that user's row in nb.profiles to now, first adding the row (with every answer empty) when the user has none. A row added to nb.profiles with a diet or diet_note counts as a change of them; a write to nb.profiles that changes only time_zone does not, and leaves answers_updated_at as it is.

## nb.family_foods · stored
One food that the child's family chooses: its name, whether the family eats it or avoids it, and a note.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | a new uuid (v7) |
| `user_id` | text | app | the caregiver who added it |
| `kind` | text | user | `eats` when the family usually eats or cooks this food, `avoids` when the family does not serve it (allergy, belief or choice). nb_suggest_foods starts from `eats` foods and never suggests `avoids` foods |
| `name` | text | user | the food as the caregiver names it (for example "rice", "lentil dal") |
| `note` | text | user | why or how (for example "allergy", "cooked with lots of garlic"); NULL when not given |

**Owner** `user_id`

**Access**
- `family_foods.A1` The user's own family foods.
- `family_foods.A2` The user adds family foods, changes their kind, name and note, and deletes them.

**State constraints**
- `family_foods.S1` name is not empty or only spaces.
- `family_foods.S2` A user has no two family foods of the same kind whose names have the same nb_food_key(name).

## nb.familiar_foods · stored
One food the child already knows and accepts: its name, the form in which the child accepts it, and a note.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | a new uuid (v7) |
| `user_id` | text | app | the caregiver who added it |
| `name` | text | user | the food as the caregiver names it (for example "banana") |
| `form` | text | user | the form in which the child accepts it (for example "mashed", "plain, no sauce", "cut in strips"); NULL means the caregiver did not limit it to a form |
| `note` | text | user | anything else about how the child takes it; NULL when not given |

**Owner** `user_id`

**Access**
- `familiar_foods.A1` The user's own familiar foods.
- `familiar_foods.A2` The user adds familiar foods, changes their name, form and note, and deletes them.

**State constraints**
- `familiar_foods.S1` name is not empty or only spaces.
- `familiar_foods.S2` A user has no two familiar foods whose names have the same nb_food_key(name) and whose forms are the same, with an empty form the same as another empty form.

## nb.meals · stored
One meal served to the child: its date, type and optional setting, how far its record has got (draft, served or reviewed), and when it was last saved.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | a new uuid (v7) |
| `user_id` | text | app | the caregiver who added it |
| `meal_date` | time (ISO 8601 text in local time; day) | user, app | the day the meal was served, as a date in the user's time zone; today when the caregiver does not give one (`meals.T1`) |
| `meal_type` | text | user | `breakfast`, `lunch`, `dinner` or `snack`; NULL is allowed only in a draft |
| `setting` | text | user | where or with whom the child ate: `home`, `childcare` (daycare, preschool or school), `relatives_or_friends`, `restaurant`, `on_the_go` or `other`; NULL when not given (it is optional) |
| `status` | text | user | how far the record has got. `draft`: unfinished. A draft is saved with whatever it has, and the rules for complete records (`meals.S2`, `across.S1`, `across.S2`, `across.S4`, `across.S5` and `across.S6`) do not apply to it, so a save that is refused as `served` or `reviewed` can always be kept by saving it as `draft`. `served`: the food list is complete and outcomes may still be missing. `reviewed`: what happened to each food has been recorded after eating. A new meal is `draft` unless the caregiver gives another value |
| `saved_at` | time (ISO 8601 text in UTC; moment) | app | when the meal or any of its foods, ingredients or reasons was last saved (`meals.T3`); a meal shows this once its first save commits. It is the save result the caregiver sees |

**Owner** `user_id`

**Access**
- `meals.A1` The user's own meals.
- `meals.A2` The user adds meals, changes their meal_date, meal_type, setting and status (to any of the three values, in any order), and deletes them.

**Triggers**
- `meals.T1` When a meal is added without a meal_date, the app sets meal_date to today in the user's time zone.
- `meals.T2` When a meal is deleted, the app deletes its foods in nb.meal_foods.
- `meals.T3` At COMMIT, once for each meal whose rows in nb.meals, nb.meal_foods, nb.food_ingredients or nb.difficulty_reasons changed, the app sets the meal's saved_at to now when the meal still exists.

**State constraints**
- `meals.S1` meal_date is set.
- `meals.S2` A meal whose status is `served` or `reviewed` has a meal_type.

## nb.meal_foods · stored
One food served in a meal: its place in the meal's list, its name, form, portion and note, and what happened to it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | a new uuid (v7) |
| `meal_id` | text | user | the meal it was served in; links to nb.meals; set when the food is added and not changed |
| `position` | integer | user, app | its place in the meal's food list, 1 first; the next place after the meal's last food when the caregiver does not give one (`meal_foods.T1`); foods with the same position are listed in the order they were added |
| `name` | text | user | the food as the caregiver names it (for example "chicken stew") |
| `form` | text | user | how it was prepared or served: texture, cut, temperature or recipe (for example "mashed", "finger strips", "warm"); NULL when not given |
| `portion` | text | user | how much was served, in the caregiver's words (for example "3 spoons", "half a slice"); NULL when not given |
| `note` | text | user | any other detail of the food as served (brand, sauce, served together with); NULL when not given |
| `outcome` | text | user | what happened to the whole food: `ate_all`, `ate_most`, `ate_some`, `tasted` (put it in the mouth but ate little or none), `touched` (touched, smelled or played with it without tasting), `picked_out` (took it or parts of it out and left them), `refused` (would not take it), `spat_out` or `gagged` (gagged or vomited). NULL until recorded. `ate_all` and `ate_most` count as eaten well; every other outcome counts as a difficulty, for which reasons may be recorded |
| `outcome_note` | text | user | what happened, in the caregiver's words; NULL when not given |

**Access**
- `meal_foods.A1` The foods of the user's own meals in nb.meals.
- `meal_foods.A2` The user adds foods to the user's own meals, changes their position, name, form, portion, note, outcome and outcome_note, and deletes them; meal_id is given when a food is added and is not changed afterwards.

**Triggers**
- `meal_foods.T1` When a food is added without a position, the app sets position to one more than the highest position among the other foods of its meal, or 1 when it is the meal's first food.
- `meal_foods.T2` When a food is deleted, the app deletes its ingredients in nb.food_ingredients and its reasons in nb.difficulty_reasons.

## nb.food_ingredients · stored
One ingredient of a served food that the caregiver chose to list: its name and, when the caregiver recorded it, what happened to that ingredient.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | a new uuid (v7) |
| `food_id` | text | user | the food it is part of; links to nb.meal_foods; set when the ingredient is added and not changed |
| `name` | text | user | the ingredient as the caregiver names it (for example "carrot") |
| `outcome` | text | user | what happened to this ingredient, from the same values as nb.meal_foods.outcome (`picked_out` is the usual one for an ingredient left aside); NULL means the caregiver listed the ingredient as detail and did not record a response for it. An ingredient with an outcome is a selected ingredient |
| `outcome_note` | text | user | what happened to it, in the caregiver's words; NULL when not given |

**Access**
- `food_ingredients.A1` The ingredients of foods in nb.meal_foods that belong to the user's own meals in nb.meals.
- `food_ingredients.A2` The user adds ingredients to those foods, changes their name, outcome and outcome_note, and deletes them; food_id is given when an ingredient is added and is not changed afterwards.

**Triggers**
- `food_ingredients.T1` When an ingredient is deleted, the app deletes the reasons in nb.difficulty_reasons whose ingredient_id is that ingredient.

## nb.difficulty_reasons · stored
One possible reason, noted by the caregiver, why a served food, or one of its ingredients, was difficult for the child: the food, the ingredient if the reason is about one, the kind of reason, and a note. It records the caregiver's observation, not a known cause.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | a new uuid (v7) |
| `food_id` | text | user | the food whose difficulty this may explain; links to nb.meal_foods; set when the reason is added and not changed |
| `ingredient_id` | text | user | the ingredient of that food whose difficulty this may explain; links to nb.food_ingredients; NULL means the reason is about the whole food |
| `reason` | text | user | the kind of possible reason: `texture`, `taste`, `smell`, `temperature`, `appearance` (look or colour), `new_or_unfamiliar`, `mixed_or_touching` (mixed with or touching other foods), `portion_size`, `not_hungry`, `tired`, `unwell_or_teething`, `distracted`, `setting_or_routine` or `other` (the note says what) |
| `note` | text | user | the caregiver's observation in their own words (for example "pushed away the lumps"); NULL when not given |

**Access**
- `difficulty_reasons.A1` The reasons on foods in nb.meal_foods that belong to the user's own meals in nb.meals.
- `difficulty_reasons.A2` The user adds reasons to those foods, changes their ingredient_id, reason and note, and deletes them; food_id is given when a reason is added and is not changed afterwards.

**Triggers**
- `difficulty_reasons.T1` When a reason is added whose food_id, ingredient_id (an empty one counting as the same as another empty one) and reason are the same as those of a reason already there, the app does not add it and keeps the one already there.

**State constraints**
- `difficulty_reasons.S1` No two reasons have the same food_id, the same ingredient_id (an empty one counting as the same as another empty one) and the same reason.

## State constraints across tables
- `across.S1` A meal in nb.meals whose status is `served` or `reviewed` has at least one food in nb.meal_foods.
- `across.S2` In a meal in nb.meals whose status is `reviewed`, every food of the meal in nb.meal_foods has an outcome.
- `across.S3` A reason in nb.difficulty_reasons that has an ingredient_id names an ingredient in nb.food_ingredients whose food_id is the reason's food_id.
- `across.S4` In a meal in nb.meals whose status is `served` or `reviewed`, no reason in nb.difficulty_reasons is on something recorded as eaten well. A reason without an ingredient_id is on a food in nb.meal_foods whose outcome is not `ate_all` or `ate_most`. A reason with an ingredient_id is on an ingredient in nb.food_ingredients whose outcome is not `ate_all` or `ate_most`. An empty outcome is allowed.
- `across.S5` A food in nb.meal_foods of a meal in nb.meals whose status is `served` or `reviewed` has a name that is not empty or only spaces.
- `across.S6` An ingredient in nb.food_ingredients of a food in nb.meal_foods whose meal in nb.meals has status `served` or `reviewed` has a name that is not empty or only spaces.

## App code
- `nb_food_key(name)` · sql: turns a food or ingredient name into the key the app uses to tell when two names mean the same food. It lowercases the name, strips accents, punctuation and extra spaces, and reduces a plural to its singular (so "Carrots ", "carrot" and "CARROT" have the same key). It returns NULL for an empty name. `family_foods.S2` and `familiar_foods.S2` call it. nb_suggest_foods and the agent's statements call it to match names across nb.meal_foods, nb.food_ingredients, nb.family_foods and nb.familiar_foods, for example in a history search for one food. It has no side effects.
- `nb_suggest_foods(meal_type, how_many)` · sql: returns at most how_many practical food suggestions for the calling user's child, as rows of (name, form, basis, note). meal_type is one of nb.meals.meal_type's values, or NULL for any meal. It reads only what the caller sees, and only the current rows (so an updated profile takes effect at once): nb.profiles, nb.family_foods, nb.familiar_foods, and the meals in nb.meals with their nb.meal_foods, nb.food_ingredients and nb.difficulty_reasons. It matches names with nb_food_key. Its starting points are familiar foods, in their accepted form, and family `eats` foods; basis says which one, or that the food was eaten well in earlier meals of that meal type. It never suggests a family `avoids` food, and it keeps within the profile's diet as far as its own food knowledge can tell. Recorded outcomes raise foods eaten well and lower foods with difficulties. Reasons are possible reasons, never causes, and a reason alone never removes a food from the suggestions: a reason about the food (`texture`, `taste`, `smell`, `temperature`, `appearance`, `mixed_or_touching`, `portion_size`) may turn the suggestion into the same food in another form, for example served apart or in a smaller portion, with note naming that reason as possible; a reason about the child or the moment (`not_hungry`, `tired`, `unwell_or_teething`, `distracted`, `setting_or_routine`) lessens how much that difficulty counts against the food; `new_or_unfamiliar` and `other` are only named in note. Drafts count like other meals, for the outcomes they have. The agent's statements call it (SELECT). It has no side effects.

## Out of scope
- Sharing a child's log with another caregiver or a professional: no story asks for it, so each caregiver sees only their own rows.
- Logging several children in one account: the stories speak of one child. An account is one child's log.
- Telling the cause of a difficulty, or giving medical, allergy or nutrition advice: reasons are kept as the caregiver's possible reasons (s6), and the app draws no conclusions from them.
- Nutrient, calorie or growth tracking: no story asks for it.
- Keeping input that has not reached the server on the device while the server cannot be reached: the screen's memory is UI state, which this app does not keep. The recovery path is saving the record as a draft (s7).
- Photos of meals: no story asks for them.
