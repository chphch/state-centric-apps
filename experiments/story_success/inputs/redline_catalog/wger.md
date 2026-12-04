# How the assistant reads and changes wger
You read and change wger's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `wger.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone Europe/Berlin, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A trigger that begins "At COMMIT" runs when you COMMIT, once for each unit your transaction changed, before the state constraints are checked: what it writes is not there yet in the middle of the transaction.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).

SQL functions you may call in a statement:
- `wger_has_perm(user_id, perm)`: true when the user holds the permission `perm`, written `<app_label>.<codename>` (e.g. `exercises.change_exercise`), and false otherwise. It reads wger.auth_user, wger.auth_user_user_permissions, wger.auth_user_groups, wger.auth_group_permissions, wger.auth_permission and wger.django_content_type: an inactive user (is_active 0) holds nothing; an active superuser holds every name, even one that no permission row has; any other active user holds the permissions granted directly in wger.auth_user_user_permissions and those granted to the user's groups, each named by its content type's app_label and its codename. Called by the access rules `exercises_exercisecategory.A2`, `exercises_exercisecategory.A3`, `exercises_exercise.A2`, `exercises_exercise.A3`, `exercises_exercise_muscles.A2`, `exercises_exercise_muscles_secondary.A2`, `exercises_exercise_equipment.A2`, `exercises_exercisecomment.A2`, `exercises_exercisecomment.A3`, `nutrition_ingredient.A2`, `nutrition_ingredient.A3`, `nutrition_weightunit.A2`, `nutrition_weightunit.A3`, `nutrition_ingredientweightunit.A2` and `nutrition_image.A2` with `me()`; agent statements may call it too.
- `wger_nutritional_values(plan_id)`: the plan's nutritional totals as json with the keys energy, protein, carbohydrates, carbohydrates_sugar, fat, fat_saturated, fibres and sodium. It reads wger.nutrition_meal, wger.nutrition_mealitem and wger.nutrition_ingredient: every item of the plan's meals whose amount_gramm is not 0 adds its ingredient's value × amount_gramm / 100 to each key, and an ingredient's NULL value adds nothing; energy is computed in whole numbers as the app does (integer kcal × integer grams, divided by 100 and rounded down for each item), the others as real numbers; a plan with no items gives 0 for every key. Called by agent statements that read a plan's or the current plan's totals.
- `wger_amount_nutrition(ingredient_id, amount, weight_unit_id)`: the energy and nutrients of an amount of an ingredient, as json with the keys grams, energy, protein, carbohydrates, carbohydrates_sugar, fat, fat_saturated, fibres and sodium. It reads wger.nutrition_ingredient and wger.nutrition_ingredientweightunit: grams is amount when weight_unit_id is NULL and amount × the gram of that row of wger.nutrition_ingredientweightunit otherwise (NULL when that row is not a unit of the ingredient); each other key is the ingredient's value per 100 g × grams / 100 as a real number (kcal for energy, g for the rest), and NULL when the ingredient's value is NULL (not known). Called by agent statements that read the nutrition of a number of serving units, of a diary entry in wger.nutrition_logitem (with its ingredient_id, amount and weight_unit_id) or of a meal item.
- `wger_bmr(user_id)`: the user's basal metabolic rate in kcal per day by the Mifflin–St Jeor formula, 10 × weight + 6.25 × height − 5 × age + 5 for `male` and − 161 for `female`, rounded to a whole number. It reads age, height and gender of the user's row in wger.manager_userprofile and the weight of the user's newest entry in wger.weight_weightentry (latest creation_date, then latest time); NULL when any of them is missing. Called by `wger_daily_calories` and by agent statements.
- `wger_daily_calories(user_id)`: the user's daily calorie need in kcal, `wger_bmr(user_id)` × the activity_factor of the user's row in wger.manager_userprofile (1.2 when it is NULL), rounded to a whole number; NULL when `wger_bmr` is NULL. Called by agent statements, including the update that saves it to wger.manager_userprofile.calories.
- `wger_routine_dates(routine_id)`: the calendar of a workout of wger.manager_trainingschedule, one row for each date from start to end and each training day on it, with the columns date, day_id (NULL for a date with no training day), is_rest (the day's is_rest, read as 0 when NULL), iteration (the cycle, 1 first) and week (1 + the whole weeks since start). It reads wger.manager_trainingschedule, wger.manager_day and wger.manager_day_day. When fit_in_week is 1 or NULL, a date has a row for each day of the workout that falls on its day of the week in wger.manager_day_day (one row with day_id NULL when none does), and iteration is the week. When fit_in_week is 0, the days in their order (order, then id; NULL order last) take one date each from start, and after the last day the next cycle starts again with the first, so iteration is the number of the pass through the days. No rows when start or end is NULL or the workout has no days. Called by `manager_workoutlog.T1`, `manager_workoutlog.T2`, `wger_routine_plan`, `wger_routine_stats`, `export_routine_ical` and agent statements.
- `wger_set_exercise_targets(set_exercise_id, iteration)`: the targets of a planned exercise in a cycle, one row for each set, with the columns set_number (1 first), type, repetitions, max_repetitions, repetition_unit_id, weight, max_weight, weight_unit_id, rir and sets. It reads wger.manager_set_exercises, wger.manager_set, wger.manager_setting, wger.manager_progression, wger.manager_day, wger.manager_trainingschedule and wger.manager_workoutlog. For each kind of wger.manager_progression, the value in cycle 1 is that of the row of iteration 1 (applied to the base value), else the base value: for `sets` the set's sets in wger.manager_set, for `repetitions` the reps of the exercise's settings in wger.manager_setting (the n-th setting by order for set n, the only one for all sets when there is one; 99 stays 99, as many as the user can do), for the other kinds none. In a later cycle n the value is that of cycle n − 1 changed by the row of iteration n, or, when there is none, by the latest earlier row whose repeat is 1; with no such row it stays. A change is `replace` (the value), `add` or `subtract` (by value with step `abs`, by value percent of the previous value with step `percent`); a row whose requires_logs is 1 changes nothing unless the workout owner's logs in wger.manager_workoutlog with this set_exercise_id and iteration n − 1 number at least the sets planned in n − 1, and each of them has repetitions at least its repetitions_target and weight at least its weight_target where those targets are set. Then sets is at most max_sets, weight at most max_weight and repetitions at most max_repetitions where those are set; no value goes below 0; weight and max_weight are rounded to the nearest multiple of the planned exercise's weight_rounding and repetitions and max_repetitions to its repetition_rounding, where set. Called by `manager_workoutlog.T1`, `manager_workoutlog.T2`, `wger_routine_plan` and agent statements.
- `wger_routine_plan(routine_id)`: the gym list of a workout, one row for each date of `wger_routine_dates(routine_id)` that has a training day that is not a rest day, each planned exercise of that day's sets (sets by order, then id) and each of its sets, with the columns date, iteration, week, day_id, set_id, set_exercise_id, exercise_id and the columns of `wger_set_exercise_targets(set_exercise_id, iteration)`. It reads wger.manager_set and wger.manager_set_exercises besides what those two functions read. Called by agent statements that show a date's targets or review the planned repetitions, weights and reps in reserve across the weeks.
- `wger_routine_stats(routine_id)`: the training figures of the calling user's logs in wger.manager_workoutlog whose routine_id is the workout, as json with the keys total, days (one entry per date), weeks and iterations (one entry per week and cycle of `wger_routine_dates`; logs on dates outside it count only in total and days), counting every log except those whose planned exercise in wger.manager_set_exercises has type `warmup` (warm-up sets are not training load; logs with no set_exercise_id, and those whose planned exercise's type is NULL, count), each giving sets (the number of those logs), repetitions (the sum of repetitions of logs whose repetition unit in wger.core_repetitionunit has unit_type `repetitions`), volume (the sum of repetitions × weight of those logs whose weight unit in wger.core_weightunit is `kg`, or `lb` converted at 0.45359237 kg, in kg) and intensity (volume / those repetitions, the average kg per repetition; NULL when there are none). Called by agent statements.
- `wger_streaks(user_id)`: the user's training streaks as json with the keys current, longest, weekend_current and weekend_longest. A training date is a date of the user's sessions in wger.manager_workoutsession or logs in wger.manager_workoutlog. current is the number of consecutive training dates ending today, or yesterday when today is not yet a training date (0 otherwise); longest is the longest such run ever; weekend_current is the number of consecutive weekends (Saturday and Sunday) with at least one training date, ending with this weekend, or the last one when this weekend has none yet; weekend_longest is the longest such run. Dates are in the app's time zone. Called by agent statements.
- `wger_measurement_periods(category_id, period)`: the readings of a category of wger.measurements_measurement grouped by `day`, `week` (Monday first) or `month` in the time zone of the category's owner (wger.manager_userprofile.timezone, Europe/Berlin when NULL), one row per period that has readings, oldest first, with the columns period_start (the period's first date), entries, total, average, minimum, maximum and last (the value of the period's latest reading). It reads wger.measurements_category, wger.measurements_measurement and wger.manager_userprofile. Called by agent statements that chart or summarize long histories.
- `wger_measurement_frequencies(category_id, basis)`: how often each value of a category occurs, one row per value, most frequent first, with the columns value, times and last_recorded. With basis `entries` each reading of wger.measurements_measurement counts once and last_recorded is the latest date of a reading with that value; with basis `daily_totals` the readings are summed per day in the owner's time zone (as in `wger_measurement_periods`), each day's total counts once and last_recorded is the latest day with that total. Called by agent statements.

# The tables
## wger.auth_user (stored)
One account: its username, names, email, hashed password, whether it is active, staff or superuser, and when it joined and last logged in.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the user; `me()` is this id |
| `last_login` | timestamp with time zone (the state schema's time (ISO 8601 text in local time; moment)) | app | when the user last logged in |
| `is_superuser` | boolean | app | 1 when the user holds every permission (see `wger_has_perm`) |
| `username` | character varying(30) | app | the login name, unique, at most 30 characters |
| `first_name` | character varying(30) | app | first name; '' when none |
| `last_name` | character varying(30) | app | last name; '' when none |
| `email` | character varying(75) | app | email address; '' when none (registration stores ''); `send_workout_reminder` sends reminders to it |
| `is_staff` | boolean | app | 1 when the user may enter the admin site |
| `is_active` | boolean | app | 0 for a disabled account; an inactive user holds no permission |
| `date_joined` | timestamp with time zone (the state schema's time (ISO 8601 text in local time; moment)) | app | when the account was made |

Writes you may make: none (you may only read this table).

## wger.auth_group (stored)
One permission group: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the group |
| `name` | character varying(80) | app | the group's name, unique, e.g. `editor` |

Writes you may make: none (you may only read this table).

## wger.auth_user_groups (stored)
One membership: a user and a group the user belongs to.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the membership |
| `user_id` | integer | app | the user; links to wger.auth_user |
| `group_id` | integer | app | the group; links to wger.auth_group; a user is in a group at most once: (user_id, group_id) is a unique key of the table |

Writes you may make: none (you may only read this table).

## wger.django_content_type (stored)
One model of the app that permissions name: its app label and model name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the content type |
| `name` | character varying(100) | app | the model's verbose name, e.g. `exercise comment` |
| `app_label` | character varying(100) | app | the Django app, e.g. `exercises`, `nutrition`, `manager` |
| `model` | character varying(100) | app | the model name in lower case, e.g. `exercisecomment` |

Writes you may make: none (you may only read this table).

## wger.auth_permission (stored)
One permission: its codename and the model it is about.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the permission |
| `name` | character varying(50) | app | a readable name, e.g. `Can change exercise` |
| `content_type_id` | integer | app | the model; links to wger.django_content_type |
| `codename` | character varying(100) | app | `add_<model>`, `change_<model>` or `delete_<model>`; a permission is named `<app_label>.<codename>`, e.g. `exercises.change_exercise` |

Writes you may make: none (you may only read this table).

## wger.auth_group_permissions (stored)
One grant: a group and a permission that its members hold.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the grant |
| `group_id` | integer | app | the group; links to wger.auth_group |
| `permission_id` | integer | app | the permission; links to wger.auth_permission; a group holds a permission at most once: (group_id, permission_id) is a unique key of the table |

Writes you may make: none (you may only read this table).

## wger.auth_user_user_permissions (stored)
One grant: a user and a permission the user holds directly.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the grant |
| `user_id` | integer | app | the user; links to wger.auth_user |
| `permission_id` | integer | app | the permission; links to wger.auth_permission; a user holds a permission directly at most once: (user_id, permission_id) is a unique key of the table |

Writes you may make: none (you may only read this table).

## wger.manager_userprofile (stored)
One user's preferences and body data: whether exercise comments are shown on the workout view and whether English ingredients are also offered; age, height, gender, activity level and saved daily calorie need; the user's time zone; the default rounding of planned weights and repetitions; and the workout reminder settings.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the profile |
| `user_id` | integer | app | the user; links to wger.auth_user; one profile per user: user_id is a unique key of the table |
| `show_comments` | boolean | user | 1 to show the comments of wger.exercises_exercisecomment under each exercise on the workout view; 0 by default |
| `show_english_ingredients` | boolean | user | 1 to also list the English ingredients (wger.exercises_language id 2) when the app's language is not English; 0 by default; the app's language is English (`en`), so it has no effect |
| `age` | bigint | user | the user's age in whole years; NULL when not given; `wger_bmr` reads it |
| `height` | bigint | user | the user's height in cm; NULL when not given; `wger_bmr` reads it |
| `gender` | text | user | `male` or `female`, which picks the constant of the basal metabolic rate formula; NULL when not given |
| `activity_factor` | double precision | user | the physical activity level that turns the basal metabolic rate into the daily calorie need, from 1.2 (mostly sitting) to 2.5 (hard physical work and daily sport); NULL when not given, which `wger_daily_calories` reads as 1.2 |
| `calories` | bigint | user | the daily calorie need in kcal that the user saved, usually the value of `wger_daily_calories(me())` at the time of saving; NULL when none is saved; the app does not change it by itself when the weight or the other columns change |
| `timezone` | text | user | the user's time zone as an IANA name, e.g. `America/New_York`; NULL means Europe/Berlin, the app's time zone; `wger_measurement_periods` and `wger_measurement_frequencies` group the user's measurements by day, week and month in it; the rest of the app keeps Europe/Berlin |
| `weight_rounding` | double precision | user | the step that planned weights are rounded to by default, e.g. 2.5 (kg or lb, in the planned exercise's unit); the app copies it into each new planned exercise in wger.manager_set_exercises that does not give its own (`manager_set_exercises.T1`); NULL means no rounding |
| `repetitions_rounding` | double precision | user | the step that planned repetitions are rounded to by default, e.g. 1; copied like weight_rounding; NULL means no rounding |
| `workout_reminder_active` | boolean | user | 1 to get an email reminder before each of the user's routines that is not a template and has an end date ends (wger.reminders); NULL or 0 for none |
| `workout_reminder` | bigint | user | how many days before a routine's end the reminder comes; NULL means 14 |

Writes you may make:
- `manager_userprofile.A2` The user changes show_comments, show_english_ingredients, age, height, gender, activity_factor, calories, timezone, weight_rounding, repetitions_rounding, workout_reminder_active and workout_reminder of the user's own row.

Checked at COMMIT:
- `manager_userprofile.S1` When set, age is between 10 and 100, height is between 100 and 250, gender is `male` or `female`, activity_factor is between 1.2 and 2.5, calories is between 0 and 10000, weight_rounding and repetitions_rounding are greater than 0, workout_reminder is between 1 and 30, and timezone is a time zone name that the database knows.

## wger.manager_trainingschedule (stored)
One workout (routine) of a user: when it was made, its name and description, the dates it runs, whether its days fit in a week, and whether it is a template and a public one.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the workout |
| `creation_date` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the day the workout was added, a date in Europe/Berlin; workouts are listed newest first and the newest is the user's current workout |
| `comment` | text | user | a short description or goal, e.g. `Focus on back`; '' when none (a new workout has ''); the model's max_length 100 is not enforced; this is the routine's description |
| `user_id` | integer | app | the owner; links to wger.auth_user |
| `name` | text | user | the routine's name, e.g. `Strength block 2`; at most 50 characters; NULL for workouts made before 1.0-redline, which are known by their comment |
| `start` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the first date the routine runs; NULL when the routine has no dates (as workouts made before 1.0-redline), and then `wger_routine_dates` gives it no dates |
| `end` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the last date the routine runs, at most 120 days after start; NULL when start is NULL; reserved word in SQL |
| `fit_in_week` | boolean | user, app | 1 when the routine fits in a single week: each training day falls on its days of the week in wger.manager_day_day and the routine repeats every calendar week, one week being one cycle; 0 when the training days follow one another in their order, one per date from start, and a cycle is one pass through them; NULL in workouts made before 1.0-redline, read as 1; a new workout gets 0 when it is not given (`manager_trainingschedule.T3`) |
| `is_template` | boolean | user, app | 1 for a template the user keeps to start other routines from, rather than one the user follows; templates get no reminders; a new workout gets 0 when it is not given |
| `is_public` | boolean | user, app | 1 for a template that every user sees with its days, sets and progression, so that others can base their training on it; only a template is public (`manager_trainingschedule.S2`); a new workout gets 0 when it is not given |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `manager_trainingschedule.A2` The user adds workouts.
- `manager_trainingschedule.A3` The user changes the comment, name, start, end, fit_in_week, is_template and is_public of the user's own workouts and deletes them.

What the app does with a write:
- `manager_trainingschedule.T1` When a workout is added, the app sets creation_date to the current date in the app's time zone.
- `manager_trainingschedule.T2` When a workout is deleted, the app deletes its days in wger.manager_day.
- `manager_trainingschedule.T3` When a workout is added, the app sets fit_in_week, is_template and is_public to 0 when they are not given.
- `manager_trainingschedule.T4` When a workout is deleted, the app keeps its sessions in wger.manager_workoutsession and its logs in wger.manager_workoutlog and clears their routine_id (and the logs' iteration), and clears routine_id of its reminders in wger.reminders.

Checked at COMMIT:
- `manager_trainingschedule.S1` name has at most 50 characters; start and end are both set or both empty; when set, end is not before start and is at most 120 days after it.
- `manager_trainingschedule.S2` A workout whose is_public is 1 has is_template 1.
- `across.S2` Every training day in wger.manager_day of a workout in wger.manager_trainingschedule whose fit_in_week is 1 or empty has at least one row in wger.manager_day_day.

## wger.manager_coach (stored)
One coach that a trainee names: the trainee and the coach, who then sees the trainee's routines with their days, sets and progression and adds, changes and deletes their progression rows.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row |
| `user_id` | bigint | app | the trainee, who added the row; links to wger.auth_user |
| `coach_id` | bigint | user | the coach; links to wger.auth_user; a trainee names a coach at most once: (user_id, coach_id) is a unique key of the table |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `manager_coach.A2` The user adds rows and deletes the rows where the user is the trainee; the user does not change a row.

## wger.manager_daysofweek (stored)
One day of the week: its English name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | 1 Monday, 2 Tuesday, 3 Wednesday, 4 Thursday, 5 Friday, 6 Saturday, 7 Sunday |
| `day_of_week` | character varying(9) | app | the English name, e.g. `Monday`; the screens translate it |

Writes you may make: none (you may only read this table).

## wger.manager_day (stored)
One training day of a workout: its description, its place in the workout and whether it is a rest day; the week days it falls on are in wger.manager_day_day.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the training day |
| `training_id` | integer | user | its workout; links to wger.manager_trainingschedule |
| `description` | character varying(100) | user | what is trained, e.g. `Arms` or `Pull Day`; required |
| `order` | bigint | user | its place among the days of its workout, 1 first; days are taken by order, then id, and days whose order is NULL (days made before 1.0-redline) come after the numbered ones; in a workout whose fit_in_week is 0 this is the order in which the days follow one another; reserved word in SQL |
| `is_rest` | boolean | user, app | 1 for a rest day, on which the plan is to recover; a rest day has no sets (`across.S10`); a new day gets 0 when it is not given; NULL in days made before 1.0-redline, read as 0 |

Writes you may make:
- `manager_day.A2` The user adds days to the user's own workouts, changes their description, order and is_rest and deletes them; training_id does not change after the day is added.

What the app does with a write:
- `manager_day.T1` When a day is deleted, the app deletes its rows in wger.manager_day_day and its sets in wger.manager_set.
- `manager_day.T2` When a day is deleted, the app clears day_id of the sessions in wger.manager_workoutsession that name it.
- `manager_day.T3` When a day is added without is_rest, the app sets is_rest to 0.

Checked at COMMIT:
- `manager_day.S1` description is not empty and has at most 100 characters.
- `across.S2` Every training day in wger.manager_day of a workout in wger.manager_trainingschedule whose fit_in_week is 1 or empty has at least one row in wger.manager_day_day.
- `across.S8` A session in wger.manager_workoutsession whose day_id and routine_id are both set names a day of wger.manager_day whose training_id is the session's routine_id.
- `across.S10` A rest day in wger.manager_day (is_rest 1) has no sets in wger.manager_set.
- `across.S11` A log in wger.manager_workoutlog whose set_exercise_id and routine_id are both set names a planned exercise of that workout: the row of wger.manager_set_exercises is in a set of wger.manager_set whose day in wger.manager_day has the log's routine_id as training_id.

## wger.manager_day_day (stored)
One week day on which a training day falls: the training day and the day of the week.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the link |
| `day_id` | integer | user | the training day; links to wger.manager_day |
| `daysofweek_id` | integer | user | the day of the week; links to wger.manager_daysofweek; any day of the week, also one that another training day of the same workout already falls on: the day form lists only the days that the workout's other days do not have, but the app checks a written day against all seven and saves it; a training day falls on a day of the week at most once: (day_id, daysofweek_id) is a unique key of the table; it places the day in the calendar only in a workout whose fit_in_week is 1 or NULL |

Writes you may make:
- `manager_day_day.A2` The user adds and deletes rows of the days of the user's own workouts; the user does not change a row.

Checked at COMMIT:
- `across.S2` Every training day in wger.manager_day of a workout in wger.manager_trainingschedule whose fit_in_week is 1 or empty has at least one row in wger.manager_day_day.

## wger.manager_set (stored)
One set group of a training day: its place in the day and how many sets are done; its exercises are in wger.manager_set_exercises.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the set |
| `exerciseday_id` | integer | user | its training day; links to wger.manager_day |
| `order` | integer | user | its place in the day, 1 first; NULL for a set added through the set form until the user reorders the day; sets are shown by order, and sets whose order is NULL come after the numbered ones; reserved word in SQL |
| `sets` | integer | user | how many times the exercises are done (the `N` in `N × 10`); required; an exercise of the set with a `sets` row in wger.manager_progression takes its set count from there instead |

Writes you may make:
- `manager_set.A2` The user adds sets to the days of the user's own workouts, changes their order and sets, and deletes them; exerciseday_id does not change after the set is added.

What the app does with a write:
- `manager_set.T1` When a set is deleted, the app deletes its rows in wger.manager_set_exercises and its settings in wger.manager_setting.

Checked at COMMIT:
- `manager_set.S1` sets is at most 6.
- `across.S10` A rest day in wger.manager_day (is_rest 1) has no sets in wger.manager_set.
- `across.S11` A log in wger.manager_workoutlog whose set_exercise_id and routine_id are both set names a planned exercise of that workout: the row of wger.manager_set_exercises is in a set of wger.manager_set whose day in wger.manager_day has the log's routine_id as training_id.

## wger.manager_set_exercises (stored)
One exercise in a set (a planned exercise): the set, the exercise, what type of set it is, and the units and rounding of its repetitions and weight.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the link |
| `set_id` | integer | user | the set; links to wger.manager_set |
| `exercise_id` | integer | user | the exercise; links to wger.exercises_exercise; any exercise; an exercise is in a set at most once: (set_id, exercise_id) is a unique key of the table |
| `type` | text | user, app | how the sets are performed: `normal`, `warmup` (a warm-up set), `dropset`, `myo` (myo-reps), `partial`, `forced` (forced repetitions), `tut` (time under tension), `iso` (isometric hold) or `jump`; a new row gets `normal` when it is not given; NULL in rows made before 1.0-redline, read as `normal` |
| `repetition_unit_id` | bigint | user, app | what the repetitions count; links to wger.core_repetitionunit (e.g. 1 Repetitions, 3 Seconds); a new row gets 1 when it is not given; NULL in rows made before 1.0-redline, read as 1 |
| `repetition_rounding` | double precision | user, app | planned repetitions are rounded to the nearest multiple of it, e.g. 1 or 5; a new row gets the repetitions_rounding of the workout owner's profile when it is not given; NULL means no rounding |
| `weight_unit_id` | bigint | user, app | the unit of the weight; links to wger.core_weightunit (e.g. 1 kg, 2 lb, 4 Plates); a new row gets 1 when it is not given; NULL in rows made before 1.0-redline, read as 1 |
| `weight_rounding` | double precision | user, app | planned weights are rounded to the nearest multiple of it, e.g. 2.5 for the smallest plate pair; a new row gets the weight_rounding of the workout owner's profile when it is not given; NULL means no rounding |

Writes you may make:
- `manager_set_exercises.A2` The user adds and deletes rows of the sets of the user's own workouts and changes their type, repetition_unit_id, repetition_rounding, weight_unit_id and weight_rounding; set_id and exercise_id do not change after the row is added.

What the app does with a write:
- `manager_set_exercises.T1` When a row is added, the app sets type to `normal`, repetition_unit_id to 1 and weight_unit_id to 1 when they are not given, and repetition_rounding and weight_rounding to the repetitions_rounding and weight_rounding of the workout owner's row in wger.manager_userprofile when they are not given.
- `manager_set_exercises.T2` When a row is deleted, the app deletes its rows in wger.manager_progression and clears set_exercise_id of the logs in wger.manager_workoutlog that name it (the logs keep their targets).

Checked at COMMIT:
- `manager_set_exercises.S1` type is empty or one of `normal`, `warmup`, `dropset`, `myo`, `partial`, `forced`, `tut`, `iso` and `jump`; repetition_rounding and weight_rounding are greater than 0 when set.
- `across.S9` A log in wger.manager_workoutlog whose set_exercise_id is set has the exercise_id of that row of wger.manager_set_exercises.
- `across.S11` A log in wger.manager_workoutlog whose set_exercise_id and routine_id are both set names a planned exercise of that workout: the row of wger.manager_set_exercises is in a set of wger.manager_set whose day in wger.manager_day has the log's routine_id as training_id.

## wger.manager_setting (stored)
One repetition entry of an exercise in a set: how many repetitions, its place among the exercise's entries in the set, and a comment.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the setting |
| `set_id` | integer | user | its set; links to wger.manager_set |
| `exercise_id` | integer | user | its exercise; links to wger.exercises_exercise; replacing an exercise in a set moves its settings to the new exercise by changing this column |
| `reps` | integer | user | repetitions, any integer with no upper limit (as the AJAX `edit_set` stores it; the settings form's limit of 40 is not kept); 99 means as many as the user can do (shown as ∞); when an exercise has one setting in a set it is shown as `<sets> × <reps>`, otherwise the reps are listed in order; an exercise with a `repetitions` row in wger.manager_progression takes its planned repetitions from there instead |
| `order` | integer | user, app | its place among the settings of the same exercise in the same set, 1 first; settings are shown by order, then id; never NULL: when a write adds a setting without it, the app puts the setting at the end (`manager_setting.T1`); reserved word in SQL |
| `comment` | character varying(100) | user | a comment of at most 100 characters (a `character varying(100)` column); '' when none |

Writes you may make:
- `manager_setting.A2` The user adds settings to the sets of the user's own workouts, changes their reps, order, comment and exercise_id, and deletes them; set_id does not change after the setting is added.

What the app does with a write:
- `manager_setting.T1` When a setting is added without order, the app sets order to 1 + the largest order among the settings of the same set and the same exercise, or to 1 when there are none.

## wger.manager_progression (stored)
One step of a planned exercise's progression: which value it sets (sets, weight, repetitions, reps in reserve or their upper limits), from which cycle of the routine, how it changes the value, whether it repeats each cycle after, and whether it waits for the earlier logs.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row |
| `set_exercise_id` | bigint | user | the planned exercise; links to wger.manager_set_exercises |
| `kind` | text | user | the value it sets: `sets` (how many sets), `max_sets` (the most sets the progression may reach), `weight`, `max_weight` (the most weight the progression may reach), `repetitions`, `max_repetitions` (the top of a repetition range such as 8–12; repetitions do not go above it either) or `rir` (repetitions in reserve: how many repetitions short of failure each set ends) |
| `iteration` | bigint | user | the cycle of the routine from which it applies, 1 first (a cycle is one week in a routine that fits in a week, otherwise one pass through its days; see `wger_routine_dates`); a planned exercise has at most one row of a kind for a cycle: (set_exercise_id, kind, iteration) is a unique key of the table |
| `value` | double precision | user | the value: with operation `replace` the new value (sets, kg or lb in the planned exercise's weight unit, repetitions in its repetition unit, or reps in reserve); with `add` or `subtract` the amount of the change, in the same unit when step is `abs` and in percent of the previous cycle's value when step is `percent` |
| `operation` | text | user, app | `replace` (the value becomes value), `add` (the previous cycle's value goes up by it) or `subtract` (it goes down by it); `replace` when not given |
| `step` | text | user, app | `abs` (value is an amount) or `percent` (value is a percentage); only `add` and `subtract` read it; `abs` when not given |
| `repeat` | boolean | user, app | 1 when the change applies again in every later cycle until the next row of the same kind, so that e.g. +2.5 kg is added each cycle; 0 when it applies in its cycle only; 0 when not given |
| `requires_logs` | boolean | user, app | 1 when the change applies in a cycle only if the routine owner's logs of the previous cycle for the planned exercise reached their targets (see `wger_set_exercise_targets`), so that sets or weight go up only after the earlier sessions were completed; otherwise the value stays at the previous cycle's; 0 when not given |

Writes you may make:
- `manager_progression.A2` The user adds rows to the planned exercises of the user's own workouts and of the workouts of the trainees who name the user as their coach in wger.manager_coach, changes their iteration, value, operation, step, repeat and requires_logs, and deletes them; set_exercise_id and kind do not change after the row is added.

What the app does with a write:
- `manager_progression.T1` When a row is added, the app sets operation to `replace`, step to `abs`, repeat to 0 and requires_logs to 0 when they are not given.

Checked at COMMIT:
- `manager_progression.S1` kind is one of `sets`, `max_sets`, `weight`, `max_weight`, `repetitions`, `max_repetitions` and `rir`; operation is `replace`, `add` or `subtract`; step is `abs` or `percent`.
- `manager_progression.S2` iteration is at least 1 and value is not negative.

## wger.manager_workoutsession (stored)
One training session of a user: the date, the routine and training day it was for, when it started and ended, how it went and notes about it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the session |
| `user_id` | bigint | app | the owner; links to wger.auth_user |
| `routine_id` | bigint | user, app | the routine it was for; links to wger.manager_trainingschedule; NULL when none (or when the routine was deleted); filled from day_id when only the day is given |
| `day_id` | bigint | user | the training day it was for; links to wger.manager_day; a day of routine_id (`across.S8`); NULL when none |
| `date` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the day of the session; required |
| `notes` | text | user | notes about the session, e.g. a nagging joint or a busy gym; NULL when none |
| `impression` | bigint | user | how it went: 1 bad, 2 neutral, 3 good; NULL when not rated; sorts best or worst first by this column |
| `time_start` | text | user | when it started, a time of day written `HH:MM:SS`, stored as a time of day (a `time without time zone` column); NULL when not recorded |
| `time_end` | text | user | when it ended, written and stored like time_start; an end earlier than time_start means the session ended the next day (e.g. 23:00–00:30), so its length is time_end − time_start + 24 h; NULL when not recorded |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `manager_workoutsession.A2` The user adds sessions; routine_id is empty or one of the user's own workouts, and day_id is empty or a day of the user's own workouts.
- `manager_workoutsession.A3` The user changes routine_id, day_id, date, notes, impression, time_start and time_end of the user's own sessions and deletes them; a changed routine_id or day_id meets the condition of `manager_workoutsession.A2`.

What the app does with a write:
- `manager_workoutsession.T1` When a session is added or its day_id changes, and day_id is set and routine_id is empty, the app sets routine_id to the day's workout in wger.manager_day.
- `manager_workoutsession.T2` When a session is deleted, the app deletes its logs in wger.manager_workoutlog.
- `manager_workoutsession.T3` When a session's date changes, the app sets the date of its logs in wger.manager_workoutlog to the new date.

Checked at COMMIT:
- `manager_workoutsession.S1` impression is 1, 2 or 3 when set.
- `across.S8` A session in wger.manager_workoutsession whose day_id and routine_id are both set names a day of wger.manager_day whose training_id is the session's routine_id.

## wger.manager_workoutlog (stored)
One logged set of a user: the exercise, the session, routine and planned exercise it belongs to, the date and the routine's cycle, which set it was, the repetitions, weight and reps in reserve done with their units, and the targets the plan called for.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the log |
| `user_id` | bigint | app | the owner; links to wger.auth_user |
| `session_id` | bigint | user | its session; links to wger.manager_workoutsession; NULL when the set was logged outside a session |
| `routine_id` | bigint | user, app | the routine it was done for; links to wger.manager_trainingschedule; NULL when none; filled from the planned exercise or the session when not given |
| `set_exercise_id` | bigint | user | the planned exercise it carries out; links to wger.manager_set_exercises; NULL for a set not in the plan, or after the planned exercise was deleted |
| `exercise_id` | bigint | user, app | the exercise; links to wger.exercises_exercise; required: filled from set_exercise_id when not given |
| `date` | date (the state schema's time (ISO 8601 text in local time; day)) | user, app | the day it was done; filled from the session, or with the current date, when not given |
| `iteration` | bigint | app | the cycle of the routine that the date falls in, as `wger_routine_dates(routine_id)` gives it; NULL when there is no routine or the date is outside its dates |
| `set_number` | bigint | user, app | which set of the planned exercise on that date it was, 1 first; filled with 1 + the number of the user's earlier logs of the same planned exercise on the same date when not given |
| `repetitions` | double precision | user | the repetitions done, in repetitions_unit_id; NULL when not recorded |
| `repetitions_unit_id` | bigint | user, app | links to wger.core_repetitionunit; filled from the planned exercise, or 1 (Repetitions), when not given |
| `weight` | double precision | user | the weight used, in weight_unit_id; NULL when not recorded |
| `weight_unit_id` | bigint | user, app | links to wger.core_weightunit; filled from the planned exercise, or 1 (kg), when not given |
| `rir` | double precision | user | the repetitions left in reserve; NULL when not recorded |
| `repetitions_target` | double precision | app | the repetitions the plan called for in this set; NULL when there is no plan for it |
| `max_repetitions_target` | double precision | app | the top of the planned repetition range; NULL when none |
| `weight_target` | double precision | app | the weight the plan called for; NULL when none |
| `max_weight_target` | double precision | app | the planned upper limit of the weight; NULL when none |
| `rir_target` | double precision | app | the reps in reserve the plan called for; NULL when none |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `manager_workoutlog.A2` The user adds logs; session_id is empty or one of the user's own sessions, routine_id is empty or one of the user's own workouts, and set_exercise_id is empty or a planned exercise of the user's own workouts.
- `manager_workoutlog.A3` The user changes session_id, routine_id, set_exercise_id, exercise_id, date, set_number, repetitions, repetitions_unit_id, weight, weight_unit_id and rir of the user's own logs and deletes them; changed values meet the condition of `manager_workoutlog.A2`.

What the app does with a write:
- `manager_workoutlog.T1` When a log is added, the app fills what is not given: date from its session in wger.manager_workoutsession, else the current date; routine_id from the workout of set_exercise_id (through wger.manager_set_exercises, wger.manager_set and wger.manager_day), else from the session's routine_id; exercise_id from set_exercise_id; repetitions_unit_id and weight_unit_id from the planned exercise, else 1; and set_number. It then sets iteration from the row of `wger_routine_dates(routine_id)` for the log's date, and repetitions_target, max_repetitions_target, weight_target, max_weight_target and rir_target from the row of `wger_set_exercise_targets(set_exercise_id, iteration)` for the log's set_number, each NULL when there is no such row.
- `manager_workoutlog.T2` When set_exercise_id, routine_id, date or set_number of a log changes, the app sets iteration and the five targets again as `manager_workoutlog.T1` does.

Checked at COMMIT:
- `manager_workoutlog.S1` repetitions, weight and rir are not negative when set; set_number is at least 1 when set.
- `across.S9` A log in wger.manager_workoutlog whose set_exercise_id is set has the exercise_id of that row of wger.manager_set_exercises.
- `across.S11` A log in wger.manager_workoutlog whose set_exercise_id and routine_id are both set names a planned exercise of that workout: the row of wger.manager_set_exercises is in a set of wger.manager_set whose day in wger.manager_day has the log's routine_id as training_id.

## wger.exercises_language (stored)
One language of exercises, categories, ingredients and plans: its short and full name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the language; 1 is German, 2 is English |
| `short_name` | character varying(2) | app | the two-letter code, e.g. `de`, `en` |
| `full_name` | character varying(30) | app | the name, e.g. `Deutsch`, `English` |

Writes you may make: none (you may only read this table).

## wger.exercises_muscle (stored)
One muscle: its latin name and whether it is drawn on the front or back silhouette.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the muscle; also picks its image `images/muscles/main/muscle-<id>.svg` |
| `name` | character varying(50) | app | the latin name, e.g. `Pectoralis major`; muscles are listed by name |
| `is_front` | boolean | app | 1 when it is on the front image, 0 for the back |

Writes you may make: none (you may only read this table).

## wger.exercises_exercisecategory (stored)
One exercise category: its name and language.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the category |
| `name` | character varying(100) | user | the name, e.g. `Arms`; categories are listed by name |
| `language_id` | integer | app | the category's language; links to wger.exercises_language; a new category gets the `en` row, the app's language, and an edit keeps it; the exercise overview and search show only the categories (and their exercises) of the app's language, `en` |

Writes you may make:
- `exercises_exercisecategory.A2` Users for whom `wger_has_perm(me(), 'exercises.change_exercisecategory')` is true add categories and change their name.
- `exercises_exercisecategory.A3` Users for whom `wger_has_perm(me(), 'exercises.delete_exercisecategory')` is true delete categories.

What the app does with a write:
- `exercises_exercisecategory.T1` When a category is added, the app sets language_id to the wger.exercises_language row whose short_name is `en`, the app's language.
- `exercises_exercisecategory.T2` When a category is deleted, the app deletes its exercises in wger.exercises_exercise.

Checked at COMMIT:
- `exercises_exercisecategory.S1` name is not empty and has at most 100 characters.
- `across.S7` A translation in wger.exercises_translation is not in the language of its exercise, which is the language_id of the exercise's category in wger.exercises_exercisecategory, through wger.exercises_exercise.

## wger.exercises_exercise (stored)
One exercise: its category, name and description in its category's language, its license and author, and its variation group; the muscles it works are in wger.exercises_exercise_muscles (main) and wger.exercises_exercise_muscles_secondary, its equipment in wger.exercises_exercise_equipment, its names in other languages in wger.exercises_translation and its images in wger.exercises_exerciseimage.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the exercise |
| `category_id` | integer | user | its category; links to wger.exercises_exercisecategory; its language is the exercise's language; an added or changed exercise has one of the `en` categories, and the exercise search finds only exercises whose category is `en` |
| `description` | text | user | how to do it, as HTML (shown unescaped); '' when none; the model's max_length 2000 is not enforced |
| `name` | character varying(200) | user | the name; exercises are listed by name |
| `license_id` | bigint | user | the license the exercise's name and description are published under; links to wger.core_license; NULL when not known |
| `license_author` | text | user | whom to credit for the name and description, e.g. a user name or a real name; NULL or '' when not known |
| `variations_id` | bigint | user | its group of variations, the exercises that can stand in for one another; links to wger.exercises_variation; NULL when it is in no group; the other exercises with the same variations_id are its variations |

Writes you may make:
- `exercises_exercise.A2` Users for whom `wger_has_perm(me(), 'exercises.change_exercise')` is true add exercises and change their category_id, description, name, license_id and license_author; the category_id of an exercise they add or change is a category of wger.exercises_exercisecategory whose language_id is the wger.exercises_language row whose short_name is `en`.
- `exercises_exercise.A3` Users for whom `wger_has_perm(me(), 'exercises.delete_exercise')` is true delete exercises.
- `exercises_exercise.A4` Every user changes variations_id of any exercise, to a group of wger.exercises_variation or to empty.
- `exercises_exercise.A5` Every user changes the description of any exercise.

What the app does with a write:
- `exercises_exercise.T1` When an exercise is deleted, the app deletes its comments in wger.exercises_exercisecomment, its settings in wger.manager_setting, and its rows in wger.manager_set_exercises and wger.exercises_exercise_muscles, in every user's workouts.
- `exercises_exercise.T2` When an exercise is deleted, the app deletes its rows in wger.exercises_translation, wger.exercises_exerciseimage, wger.exercises_exercise_equipment and wger.exercises_exercise_muscles_secondary, and its logs in wger.manager_workoutlog in every user's history.

Checked at COMMIT:
- `exercises_exercise.S1` name is not empty and has at most 200 characters.
- `across.S3` Every exercise in wger.exercises_exercise has at least one row in wger.exercises_exercise_muscles.
- `across.S7` A translation in wger.exercises_translation is not in the language of its exercise, which is the language_id of the exercise's category in wger.exercises_exercisecategory, through wger.exercises_exercise.

## wger.exercises_exercise_muscles (stored)
One main muscle that an exercise works: the exercise and the muscle.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the link |
| `exercise_id` | integer | user | the exercise; links to wger.exercises_exercise |
| `muscle_id` | integer | user | the muscle; links to wger.exercises_muscle; an exercise works a muscle at most once: (exercise_id, muscle_id) is a unique key of the table |

Writes you may make:
- `exercises_exercise_muscles.A2` Users for whom `wger_has_perm(me(), 'exercises.change_exercise')` is true add and delete rows; they do not change a row.

Checked at COMMIT:
- `across.S3` Every exercise in wger.exercises_exercise has at least one row in wger.exercises_exercise_muscles.

## wger.exercises_exercise_muscles_secondary (stored)
One secondary muscle that an exercise also works: the exercise and the muscle.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the link |
| `exercise_id` | bigint | user | the exercise; links to wger.exercises_exercise |
| `muscle_id` | bigint | user | the muscle; links to wger.exercises_muscle; an exercise has a secondary muscle at most once: (exercise_id, muscle_id) is a unique key of the table |

Writes you may make:
- `exercises_exercise_muscles_secondary.A2` Users for whom `wger_has_perm(me(), 'exercises.change_exercise')` is true add and delete rows; they do not change a row.

## wger.exercises_equipment (stored)
One piece of equipment that exercises can need: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the equipment |
| `name` | text | app | the name, e.g. `Barbell`, `Dumbbell`, `Kettlebell`, `Pull-up bar`, `Bench`, `Gym mat`, `none (bodyweight exercise)`; listed by name; the rows come with the app's data |

Writes you may make: none (you may only read this table).

## wger.exercises_exercise_equipment (stored)
One piece of equipment that an exercise needs: the exercise and the equipment.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the link |
| `exercise_id` | bigint | user | the exercise; links to wger.exercises_exercise |
| `equipment_id` | bigint | user | the equipment; links to wger.exercises_equipment; an exercise needs a piece of equipment at most once: (exercise_id, equipment_id) is a unique key of the table |

Writes you may make:
- `exercises_exercise_equipment.A2` Users for whom `wger_has_perm(me(), 'exercises.change_exercise')` is true add and delete rows; they do not change a row.

## wger.exercises_variation (stored)
One group of exercises that are variations of one another; its exercises are those of wger.exercises_exercise whose variations_id is it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the group |

Writes you may make:
- `exercises_variation.A2` Every user adds groups.

## wger.exercises_translation (stored)
One exercise's name and description in another language than its own: the exercise, the language, the name, the description and who added it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the translation |
| `exercise_id` | bigint | user | the exercise; links to wger.exercises_exercise |
| `language_id` | bigint | user | the language; links to wger.exercises_language; not the exercise's own language, which is its category's (`across.S7`); an exercise has at most one translation in a language: (exercise_id, language_id) is a unique key of the table |
| `name` | text | user | the exercise's name in that language |
| `description` | text | user | how to do it in that language, as HTML like the exercise's description; '' when none |
| `author_id` | bigint | app | who added it; links to wger.auth_user |

What the app does on every add and delete:
- When you add a row, the app sets `author_id` to you (me()); do not give it.

Writes you may make:
- `exercises_translation.A2` Every user adds translations and changes the name and description of any translation; exercise_id and language_id do not change after the translation is added.
- `exercises_translation.A3` Every user deletes any translation.

Checked at COMMIT:
- `exercises_translation.S1` name is not empty and has at most 200 characters.
- `across.S7` A translation in wger.exercises_translation is not in the language of its exercise, which is the language_id of the exercise's category in wger.exercises_exercisecategory, through wger.exercises_exercise.

## wger.exercises_exerciseimage (stored)
One image of an exercise: the exercise, the image, its small and medium thumbnails or why they could not be made, who uploaded it, and its license and attribution.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the image |
| `exercise_id` | bigint | user | the exercise; links to wger.exercises_exercise |
| `user_id` | bigint | app | who uploaded it; links to wger.auth_user |
| `file_name` | text | user | the file's name, e.g. `bench-press.png`; its extension gives the format (`jpg`, `png` or `webp`) |
| `image` | bytea | user | the full-size image |
| `thumbnail_small` | bytea | app | the image scaled to fit 100 × 100 pixels, keeping its proportions and format and never enlarged; NULL until the server side (`make_exercise_thumbnails`) has made it, shortly after the image is added or its file changes (`exercises_exerciseimage.T2`); stays NULL when thumbnail_error is set |
| `thumbnail_medium` | bytea | app | the image scaled to fit 400 × 400 pixels, keeping its proportions and format and never enlarged; NULL until the server side (`make_exercise_thumbnails`) has made it, shortly after the image is added or its file changes (`exercises_exerciseimage.T2`); stays NULL when thumbnail_error is set |
| `thumbnail_error` | text | app | why `make_exercise_thumbnails` made no thumbnails, e.g. the file cannot be read as a picture; NULL otherwise |
| `license_id` | bigint | user | the license the image is published under; links to wger.core_license; NULL when not known |
| `license_title` | text | user | the title of the work, for the attribution; NULL when none |
| `license_author` | text | user | whom to credit; NULL when not known |
| `license_author_url` | text | user | a link to the author; NULL when none |
| `license_object_url` | text | user | a link to the original work; NULL when none |
| `license_derivative_source_url` | text | user | a link to the work this image is derived from, when it is a derivative; NULL when not |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `exercises_exerciseimage.A2` Every user adds images, and changes license_id, license_title, license_author, license_author_url, license_object_url and license_derivative_source_url of the images the user uploaded; exercise_id, file_name and image do not change after the image is added.
- `exercises_exerciseimage.A3` Every user deletes any image.

What the app does with a write:
- `exercises_exerciseimage.T2` When the image or file_name of an image changes, the app sets thumbnail_small, thumbnail_medium and thumbnail_error to NULL, so that `make_exercise_thumbnails` makes the thumbnails again.

## wger.exercises_exercisecomment (stored)
One comment on how to do an exercise correctly: the exercise and the text.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the comment |
| `exercise_id` | integer | user | the exercise; links to wger.exercises_exercise |
| `comment` | character varying(200) | user | the text |

Writes you may make:
- `exercises_exercisecomment.A2` Users for whom `wger_has_perm(me(), 'exercises.add_exercisecomment')` is true add comments and change their comment; exercise_id does not change after the comment is added.
- `exercises_exercisecomment.A3` Users for whom `wger_has_perm(me(), 'manager.add_exercisecomment')` is true delete comments; no permission row has that name, so only active superusers pass.

Checked at COMMIT:
- `exercises_exercisecomment.S1` comment is not empty and has at most 200 characters.

## wger.core_license (stored)
One license that content can be published under: its full and short name and a link to its text.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the license |
| `full_name` | text | app | the full name, e.g. `Creative Commons Attribution Share Alike 4.0 International` |
| `short_name` | text | app | the short name, e.g. `CC-BY-SA 4`; licenses are listed by it |
| `url` | text | app | a link to the license's text, which says what may be done with content under it; '' when none; the rows come with the app's data |

Writes you may make: none (you may only read this table).

## wger.core_repetitionunit (stored)
One unit that planned and logged repetitions can be counted in: its name and what kind of measure it is.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the unit; the app's data has 1 `Repetitions`, 2 `Until Failure`, 3 `Seconds`, 4 `Minutes`, 5 `Miles` and 6 `Kilometers` |
| `name` | text | app | the name shown next to the number |
| `unit_type` | text | app | `repetitions`, `time` (Seconds, Minutes), `distance` (Miles, Kilometers) or `other` (Until Failure) |

Writes you may make: none (you may only read this table).

## wger.core_weightunit (stored)
One unit that planned and logged weights can be given in: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the unit; the app's data has 1 `kg`, 2 `lb`, 3 `Body Weight` and 4 `Plates` (the plate number shown on a stacked machine) |
| `name` | text | app | the name shown next to the number |

Writes you may make: none (you may only read this table).

## wger.nutrition_nutritionplan (stored)
One nutrition plan of a user: its language, when it was made, its description, the dates it runs, whether it is only for logging, and its daily goals; its meals are in wger.nutrition_meal and its diary in wger.nutrition_logitem.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the plan |
| `user_id` | integer | app | the owner; links to wger.auth_user |
| `language_id` | integer | app | the plan's language; links to wger.exercises_language; a new plan gets the `en` row, the app's language, and it does not change after |
| `creation_date` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the day the plan was added, a date in Europe/Berlin; plans are listed newest first and the newest is the user's current plan |
| `description` | text | user | the goal, e.g. `Gain mass`; '' when none (a new plan has ''); the model's max_length 2000 is not enforced |
| `start` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the first day of the plan's phase; NULL when not given |
| `end` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the last day of the plan's phase; NULL when open-ended or not given; reserved word in SQL |
| `only_logging` | boolean | user, app | 1 when the plan is only for recording what the user eats in wger.nutrition_logitem, with no meal schedule to build first; 0 for a plan with meals; a new plan gets 0 when it is not given; NULL in plans made before 1.0-redline, read as 0 |
| `goal_energy` | bigint | user | the daily energy goal in kcal; NULL when none |
| `goal_protein` | double precision | user | the daily protein goal in g; NULL when none |
| `goal_carbohydrates` | double precision | user | the daily carbohydrate goal in g; NULL when none |
| `goal_fat` | double precision | user | the daily fat goal in g; NULL when none |
| `goal_fiber` | double precision | user | the daily fibre goal in g; NULL when none |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `nutrition_nutritionplan.A2` The user adds plans.
- `nutrition_nutritionplan.A3` The user changes the description, start, end, only_logging, goal_energy, goal_protein, goal_carbohydrates, goal_fat and goal_fiber of the user's own plans and deletes them.

What the app does with a write:
- `nutrition_nutritionplan.T1` When a plan is added, the app sets creation_date to the current date in the app's time zone and language_id to the wger.exercises_language row whose short_name is `en`, the app's language.
- `nutrition_nutritionplan.T2` When a plan is deleted, the app deletes its meals in wger.nutrition_meal.
- `nutrition_nutritionplan.T3` When a plan is added without only_logging, the app sets only_logging to 0.
- `nutrition_nutritionplan.T4` When a plan is deleted, the app deletes its diary entries in wger.nutrition_logitem.

Checked at COMMIT:
- `nutrition_nutritionplan.S1` end is not before start when both are set; goal_energy, goal_protein, goal_carbohydrates, goal_fat and goal_fiber are not negative when set.

## wger.nutrition_ingredient (stored)
One ingredient: its language, name, energy and nutrients per 100 g, whether it is vegan or vegetarian, its Nutri-Score, and the license of its data; its serving units are in wger.nutrition_ingredientweightunit and its picture in wger.nutrition_image.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the ingredient |
| `language_id` | integer | app | the ingredient's language; links to wger.exercises_language; a new ingredient gets the `en` row, the app's language, and an edit keeps it; lists and searches show the ingredients of the app's language, `en` (wger.manager_userprofile.show_english_ingredients adds nothing, since that language is English) |
| `name` | character varying(200) | user | the name; ingredients are listed by name |
| `energy` | integer | user | kcal per 100 g; required |
| `protein` | double precision | user | g per 100 g; required |
| `carbohydrates` | double precision | user | g per 100 g; required |
| `carbohydrates_sugar` | double precision | user | sugar within the carbohydrates, g per 100 g; NULL when not known |
| `fat` | double precision | user | g per 100 g; required (the form lets it be empty, but the column does not, so an empty fat fails) |
| `fat_saturated` | double precision | user | saturated fat within the fat, g per 100 g; NULL when not known |
| `fibres` | double precision | user | g per 100 g; NULL when not known |
| `sodium` | double precision | user | g per 100 g; NULL when not known |
| `is_vegan` | boolean | user | 1 when vegan, 0 when not; NULL when not known (searches for vegan foods leave it out) |
| `is_vegetarian` | boolean | user | 1 when vegetarian, 0 when not; NULL when not known |
| `nutriscore` | text | user | the Nutri-Score, one letter from `a` (best) to `e`; NULL when not known |
| `license_id` | bigint | user | the license the ingredient's data is published under; links to wger.core_license; NULL when not known |
| `license_author` | text | user | whom to credit for the data, e.g. `Open Food Facts`; NULL when not known |

Writes you may make:
- `nutrition_ingredient.A2` Users for whom `wger_has_perm(me(), 'nutrition.change_ingredient')` is true add ingredients and change every column but id and language_id.
- `nutrition_ingredient.A3` Users for whom `wger_has_perm(me(), 'nutrition.delete_ingredient')` is true delete ingredients.

What the app does with a write:
- `nutrition_ingredient.T1` When an ingredient is added, the app sets language_id to the wger.exercises_language row whose short_name is `en`, the app's language.
- `nutrition_ingredient.T2` When an ingredient is deleted, the app deletes the meal items that use it in wger.nutrition_mealitem, in every user's plans.
- `nutrition_ingredient.T3` When an ingredient is deleted, the app deletes the diary entries that use it in wger.nutrition_logitem in every user's plans, its serving units in wger.nutrition_ingredientweightunit and its picture in wger.nutrition_image.

Checked at COMMIT:
- `nutrition_ingredient.S1` name is not empty and has at most 200 characters.
- `nutrition_ingredient.S2` nutriscore is one of `a`, `b`, `c`, `d` and `e` when set; an ingredient whose is_vegan is 1 does not have is_vegetarian 0.

## wger.nutrition_weightunit (stored)
One serving unit that ingredients can be measured in: its language and name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the unit |
| `language_id` | bigint | app | the unit's language; links to wger.exercises_language; a new unit gets the `en` row, the app's language |
| `name` | text | user | the name, e.g. `slice`, `piece`, `cup`, `tablespoon` |

Writes you may make:
- `nutrition_weightunit.A2` Users for whom `wger_has_perm(me(), 'nutrition.change_ingredient')` is true add units and change their name.
- `nutrition_weightunit.A3` Users for whom `wger_has_perm(me(), 'nutrition.delete_ingredient')` is true delete units.

What the app does with a write:
- `nutrition_weightunit.T1` When a unit is added, the app sets language_id to the wger.exercises_language row whose short_name is `en`.
- `nutrition_weightunit.T2` When a unit is deleted, the app deletes its rows in wger.nutrition_ingredientweightunit.

Checked at COMMIT:
- `nutrition_weightunit.S1` name is not empty and has at most 200 characters.

## wger.nutrition_ingredientweightunit (stored)
One serving unit that an ingredient comes in: the ingredient, the unit and how many grams one unit weighs.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the ingredient's unit |
| `ingredient_id` | bigint | user | the ingredient; links to wger.nutrition_ingredient |
| `unit_id` | bigint | user | the unit; links to wger.nutrition_weightunit; an ingredient has a unit at most once: (ingredient_id, unit_id) is a unique key of the table |
| `gram` | double precision | user | how many grams one unit of this ingredient weighs, e.g. 30 for a slice of bread |

Writes you may make:
- `nutrition_ingredientweightunit.A2` Users for whom `wger_has_perm(me(), 'nutrition.change_ingredient')` is true add rows, change their gram and delete them; ingredient_id and unit_id do not change after the row is added.

What the app does with a write:
- `nutrition_ingredientweightunit.T1` When a row is deleted, the app turns the amounts that use it into grams: in wger.nutrition_mealitem it clears weight_unit_id and unit_amount and keeps amount_gramm; in wger.nutrition_logitem it sets amount to amount × gram and clears weight_unit_id.
- `nutrition_ingredientweightunit.T2` When gram of a row changes, the app sets amount_gramm of the meal items in wger.nutrition_mealitem that use it again as `nutrition_mealitem.T2` does.

Checked at COMMIT:
- `nutrition_ingredientweightunit.S1` gram is greater than 0.
- `across.S4` A meal item in wger.nutrition_mealitem whose weight_unit_id is set names a row of wger.nutrition_ingredientweightunit whose ingredient_id is the item's ingredient_id.
- `across.S5` A diary entry in wger.nutrition_logitem whose weight_unit_id is set names a row of wger.nutrition_ingredientweightunit whose ingredient_id is the entry's ingredient_id.

## wger.nutrition_image (stored)
One picture of an ingredient: the ingredient, the image, who uploaded it and its license.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the picture |
| `ingredient_id` | bigint | user | the ingredient; links to wger.nutrition_ingredient; an ingredient has at most one picture: ingredient_id is a unique key of the table |
| `user_id` | bigint | app | who uploaded it; links to wger.auth_user |
| `file_name` | text | user | the file's name, e.g. `oat-flakes.jpg`; its extension gives the format |
| `image` | bytea | user | the picture |
| `license_id` | bigint | user | the license the picture is published under; links to wger.core_license; NULL when not known |
| `license_author` | text | user | whom to credit; NULL when not known |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `nutrition_image.A2` Users for whom `wger_has_perm(me(), 'nutrition.change_ingredient')` is true add pictures, change their license_id and license_author, and delete them; ingredient_id, file_name and image do not change after the picture is added.

## wger.nutrition_meal (stored)
One meal of a nutrition plan: its name and approximate time; its items are in wger.nutrition_mealitem.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the meal; meals are shown in id order and numbered 1, 2, … on screen |
| `plan_id` | integer | user | its plan; links to wger.nutrition_nutritionplan |
| `order` | integer | app | always 1; reserved word in SQL |
| `time` | time without time zone | user | the approximate time of the meal, a time of day with no date written `HH:MM:SS` (e.g. `08:30:00`); the database stores it as a time of day (a `time without time zone` column); NULL when not set (a new meal has none) |
| `name` | text | user | the meal's name, e.g. `Breakfast` or `Pre-workout`; NULL when none (meals made before 1.0-redline), and then the screen shows its number |

Writes you may make:
- `nutrition_meal.A2` The user adds meals to the user's own plans, changes their time and name and deletes them; plan_id does not change after the meal is added.

What the app does with a write:
- `nutrition_meal.T1` When a meal is added or changed, the app sets its order to 1.
- `nutrition_meal.T2` When a meal is deleted, the app deletes its items in wger.nutrition_mealitem.
- `nutrition_meal.T3` When a meal is deleted, the app keeps the diary entries in wger.nutrition_logitem that name it and clears their meal_id.

Checked at COMMIT:
- `nutrition_meal.S1` name has at most 25 characters when set.
- `across.S6` A diary entry in wger.nutrition_logitem whose meal_id is set names a meal of wger.nutrition_meal whose plan_id is the entry's plan_id.

## wger.nutrition_mealitem (stored)
One item of a meal: the ingredient and how much of it, in grams or in a serving unit.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the item; items are shown in id order |
| `meal_id` | integer | user | its meal; links to wger.nutrition_meal |
| `order` | integer | app | always 1; reserved word in SQL |
| `amount_gramm` | integer | user, app | the amount in grams; required; an amount of 0 is left out of the plan's nutritional values; when weight_unit_id is set the app fills it from unit_amount (`nutrition_mealitem.T2`) |
| `ingredient_id` | integer | user | the ingredient; links to wger.nutrition_ingredient; any ingredient |
| `weight_unit_id` | bigint | user | the serving unit the amount is given in; links to wger.nutrition_ingredientweightunit, a unit of the item's ingredient (`across.S4`); NULL when the amount is given in grams (all items made before 1.0-redline) |
| `unit_amount` | double precision | user | how many of the serving unit, e.g. 2 for two slices; NULL when the amount is given in grams |

Writes you may make:
- `nutrition_mealitem.A2` The user adds items to the meals of the user's own plans, changes their amount_gramm, ingredient_id, meal_id, weight_unit_id and unit_amount, and deletes them; a changed meal_id is a meal of the user's own plans; an item is given either amount_gramm or weight_unit_id and unit_amount.

What the app does with a write:
- `nutrition_mealitem.T1` When an item is added or changed, the app sets its order to 1.
- `nutrition_mealitem.T2` When an item is added or changed and its weight_unit_id is set, the app sets amount_gramm to unit_amount × the gram of that row of wger.nutrition_ingredientweightunit, rounded to the nearest whole gram.

Checked at COMMIT:
- `nutrition_mealitem.S1` amount_gramm is at most 1000.
- `nutrition_mealitem.S2` weight_unit_id and unit_amount are both set or both empty; unit_amount is greater than 0 when set.
- `across.S4` A meal item in wger.nutrition_mealitem whose weight_unit_id is set names a row of wger.nutrition_ingredientweightunit whose ingredient_id is the item's ingredient_id.

## wger.nutrition_logitem (stored)
One diary entry of a nutrition plan: a food the user ate, how much of it in grams or a serving unit, when, and the meal of the plan it belongs to.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the entry |
| `plan_id` | bigint | user | the plan it is recorded against; links to wger.nutrition_nutritionplan |
| `meal_id` | bigint | user | the meal of the plan it belongs to; links to wger.nutrition_meal, a meal of plan_id (`across.S6`); NULL when it belongs to no meal |
| `ingredient_id` | bigint | user | the food; links to wger.nutrition_ingredient |
| `weight_unit_id` | bigint | user | the serving unit the amount is given in; links to wger.nutrition_ingredientweightunit, a unit of the entry's ingredient (`across.S5`); NULL when the amount is in grams |
| `amount` | double precision | user | how much: grams when weight_unit_id is empty, otherwise the number of serving units; required; `wger_amount_nutrition(ingredient_id, amount, weight_unit_id)` gives its energy and nutrients |
| `datetime` | timestamp(0) without time zone (the state schema's time (ISO 8601 text in local time; moment)) | user, app | when it was eaten; the current time when not given, so a food logged later is given the time it was actually eaten; entries are listed by it |

Writes you may make:
- `nutrition_logitem.A2` The user adds entries to the user's own plans, changes their meal_id, ingredient_id, weight_unit_id, amount and datetime, and deletes them; plan_id does not change after the entry is added.

What the app does with a write:
- `nutrition_logitem.T1` When an entry is added without datetime, the app sets datetime to the current time.

Checked at COMMIT:
- `nutrition_logitem.S1` amount is greater than 0.
- `across.S5` A diary entry in wger.nutrition_logitem whose weight_unit_id is set names a row of wger.nutrition_ingredientweightunit whose ingredient_id is the entry's ingredient_id.
- `across.S6` A diary entry in wger.nutrition_logitem whose meal_id is set names a meal of wger.nutrition_meal whose plan_id is the entry's plan_id.

## wger.weight_weightentry (stored)
One weigh-in of a user: the day, the time of day and the weight.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the entry |
| `creation_date` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the day of the weigh-in; required; entries are listed and charted oldest first |
| `weight` | double precision | user | the body weight in kg; required |
| `user_id` | integer | app | the owner; links to wger.auth_user |
| `time` | text | user | the time of day of the weigh-in, written `HH:MM:SS` and stored as a time of day (a `time without time zone` column); NULL when not recorded (entries made before 1.0-redline); entries of the same day are ordered by it, NULL first |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `weight_weightentry.A2` The user adds entries, changes the creation_date, time and weight of the user's own entries, and deletes them.

## wger.measurements_category (stored)
One kind of body measurement a user records: its name and unit.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the category |
| `user_id` | bigint | app | the owner; links to wger.auth_user |
| `name` | text | user | the name, e.g. `Biceps` or `Body fat` |
| `unit` | text | user | the unit of its values, e.g. `cm` or `%`; '' when none |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `measurements_category.A2` The user adds categories.
- `measurements_category.A3` The user changes the name and unit of the user's own categories and deletes them.

What the app does with a write:
- `measurements_category.T1` When a category is deleted, the app deletes its measurements in wger.measurements_measurement.

Checked at COMMIT:
- `measurements_category.S1` name is not empty and has at most 100 characters; unit has at most 30 characters.

## wger.measurements_measurement (stored)
One reading of a measurement category: when it was taken, the value and notes.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the reading |
| `category_id` | bigint | user | its category; links to wger.measurements_category |
| `date` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user | when it was taken; required; `wger_measurement_periods` and `wger_measurement_frequencies` place it in a day, week or month of the owner's time zone |
| `value` | double precision | user | the value, in the category's unit; required |
| `notes` | text | user | notes; NULL when none |

Writes you may make:
- `measurements_measurement.A2` The user adds readings to the user's own categories, changes their date, value and notes, and deletes them; category_id does not change after the reading is added.

## wger.exports (stored)
One file the user asked the app to make: what kind, of which workout or plan, and how far the app got.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the export |
| `user_id` | bigint | app | who asked; links to wger.auth_user |
| `kind` | text | user | `workout_pdf` (a workout as a PDF log sheet), `nutrition_plan_pdf` (a nutrition plan as a PDF), `weight_csv` (all the user's weight entries as CSV) or `routine_ical` (a routine's training dates as an iCalendar file to add to a calendar) |
| `target_id` | bigint | user | for `workout_pdf` and `routine_ical` the workout (wger.manager_trainingschedule), for `nutrition_plan_pdf` the plan (wger.nutrition_nutritionplan); NULL for `weight_csv` |
| `requested_at` | timestamp(0) without time zone (the state schema's time (ISO 8601 text in local time; moment)) | app | when the row was added |
| `status` | text | app | `pending` when added, then `done` or `failed` |
| `file_name` | text | app | the file's name once made, e.g. `Workout.pdf`, `nutritional-plan.pdf`, `weightdata-<username>.csv`, `calendar-<workout id>.ics`; NULL before |
| `file` | bytea | app | the file once made; NULL before |
| `error` | text | app | why it failed; NULL otherwise |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `exports.A2` The user adds exports; target_id is one of the user's own workouts when kind is `workout_pdf` or `routine_ical`, one of the user's own plans when kind is `nutrition_plan_pdf`, and empty when kind is `weight_csv`.

What the app does with a write:
- `exports.T1` When an export is added, the app sets requested_at to the current time and status to `pending`.

Checked at COMMIT:
- `exports.S1` kind is `workout_pdf`, `nutrition_plan_pdf`, `weight_csv` or `routine_ical`, and status is `pending`, `done` or `failed`.

## wger.reminders (stored)
One email reminder that a routine of a user is about to end: the user, the routine, the day it is due, and whether it was sent.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the reminder |
| `user_id` | bigint | app | whom it goes to; links to wger.auth_user |
| `routine_id` | bigint | app | the routine that ends; links to wger.manager_trainingschedule; NULL once the routine is deleted |
| `due_on` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the day it is sent: the routine's end minus the user's workout_reminder days |
| `status` | text | app | `pending` until `send_workout_reminder` handles it, then `sent` or `failed` |
| `sent_at` | timestamp(0) without time zone (the state schema's time (ISO 8601 text in local time; moment)) | app | when it was sent; NULL before |
| `error` | text | app | why it failed, e.g. the user has no email address; NULL otherwise |

Writes you may make: none (you may only read this table).

What the app does with a write:
- `reminders.T1` At COMMIT, once for each user whose rows in wger.manager_userprofile or wger.manager_trainingschedule changed, the app deletes the user's `pending` reminders and, when the user's workout_reminder_active is 1, adds a `pending` reminder for each of the user's own workouts whose is_template is not 1 and whose end is set, due on end minus workout_reminder days (14 when workout_reminder is empty), when that day is not before the current date and the user has no `sent` reminder for that workout and day.

Checked at COMMIT:
- `reminders.S1` status is `pending`, `sent` or `failed`.