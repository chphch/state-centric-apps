# How the assistant reads and changes wger
You read and change wger's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `wger.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone Europe/Berlin, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).

SQL functions you may call in a statement:
- `user_last_activity(user_id)`: returns the latest date among the `date` of the user's rows in wger.manager_workoutlog and wger.manager_workoutsession, or NULL when the user has neither. Called by `manager_workoutlog.T1` and `manager_workoutsession.T1`, which write the result to wger.core_usercache.last_activity.
- `item_nutritional_values(ingredient_id, weight_unit_id, amount, use_metric)`: returns a json object with energy, protein, carbohydrates, carbohydrates_sugar, fat, fat_saturated, fibres, sodium and energy_kilojoule of an amount of an ingredient. The weight is amount grams when weight_unit_id is NULL, else amount × amount × gram of that wger.nutrition_ingredientweightunit row; each value is the wger.nutrition_ingredient value per 100 g × weight / 100 (an empty sugar, saturated fat, fibres or sodium counts as 0), read from the ingredient's row whatever its status, as a meal item or diary entry may name a pending or declined ingredient; when use_metric is 0 every value but energy is converted from grams to ounces; energy_kilojoule is energy × 4.184; every value is rounded to 2 decimal places. It reads no meal item or diary entry itself: agent statements call it with the ingredient_id, weight_unit_id and amount of a meal item the caller sees in wger.nutrition_mealitem or a diary entry the caller sees in wger.nutrition_logitem, so it computes only for rows the caller sees (another user's item gives no values), and with those of an ingredient the caller sees in wger.nutrition_ingredient (the API's `nutritional_values` of an item and `get_values` of an ingredient use use_metric 1); `meal_nutritional_values` and `plan_log_summary` call it.
- `meal_nutritional_values(meal_id, use_metric)`: returns NULL when the caller does not see the meal in wger.nutrition_meal (a meal of another user's plan); else the same json keys summed over the meal's items in wger.nutrition_mealitem by `item_nutritional_values`, with energy_kilojoule recomputed from the summed energy and every value rounded to 2 decimal places. Agent statements call it for a meal's values (the API's meal `nutritional_values` uses use_metric 1); `plan_nutritional_values` calls it with the plan owner's unit.
- `plan_nutritional_values(plan_id)`: returns NULL when the caller does not see the plan in wger.nutrition_nutritionplan (another user's plan); else a json object with `total` (the sums of `meal_nutritional_values` over the plan's meals in wger.nutrition_meal, use_metric 1 when the owner's weight_unit in wger.core_userprofile is `kg`, plus energy_kilojoule = energy × 4.184), `percent` (protein, carbohydrates and fat × 4, 4 and 9 per gram, or 113, 113 and 225 per ounce, / energy × 100; 0 when energy is 0) and `per_kg` (protein, carbohydrates and fat / the weight of the owner's entry in wger.weight_weightentry closest to the plan's creation_date, the earlier one on a tie; 0 when there is none), every value rounded to 2 decimal places. Agent statements call it for a plan's values.
- `plan_log_summary(plan_id, day)`: returns a json object with energy, protein, carbohydrates, carbohydrates_sugar, fat, fat_saturated, fibres and sodium summed by `item_nutritional_values` over the plan's entries in wger.nutrition_logitem whose datetime falls on day in the app's time zone, with the owner's unit as above. Agent statements call it for a day's diary summary (the API's `log_summary`, today when no day is given, and each day of `get_log_overview`).
- `set_computed_settings(set_id)`: returns the ids of the settings to do in a set, in order: for each exercise of the set (in the order its first setting comes in wger.manager_setting by order, then id) the list of its settings, or its only setting repeated `sets` times of wger.manager_set; the lists are interleaved one entry at a time and cut to the shortest list. Agent statements call it for the API's `computed_settings` of a set.
- `set_reps_smart_text(set_id, exercise_id)`: returns the human text of the exercise's settings in the set, e.g. `4 × 10 (50 kg)` for one setting or `10 – 8 – ∞` for several: reps with the wger.core_repetitionunit name unless the unit is 1 or 2, `∞` for unit 2, the weight without trailing zeros and the wger.core_weightunit name of the first setting when there is a weight, and `<rir> RiR` when rir is set; empty text when the exercise has no setting in the set. Agent statements call it for the API's `smart_text` of a set.

# The tables
## wger.auth_user (stored)
One account: its username, names, e-mail address, Django flags and when it joined.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the user; `me()` is this id |
| `last_login` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the user last signed in on the web; NULL if never |
| `is_superuser` | boolean | app | 1 for an installation administrator |
| `username` | character varying(150) | app | the login name, unique, at most 150 characters |
| `first_name` | character varying(150) | app | first name; empty text when not given |
| `last_name` | character varying(150) | app | last name; empty text when not given |
| `email` | character varying(254) | app | e-mail address; empty text when not given; reminder e-mails go here |
| `is_staff` | boolean | app | 1 for staff accounts |
| `is_active` | boolean | app | 0 when an administrator deactivated the account |
| `date_joined` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the account was created |

Writes you may make: none (you may only read this table).

## wger.core_userprofile (stored)
One user's profile: display and reminder preferences, body and activity data for the calculators, preferred weight unit, sharing flag and the gym the user belongs to.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the profile |
| `user_id` | integer | app | the user; links to wger.auth_user; a user has at most one profile (the database's unique key on user_id refuses a second one) |
| `gym_id` | integer | app | the gym the user belongs to (gym administration is out of scope); NULL when none |
| `is_temporary` | boolean | app | 1 for a guest (demo) account; default 0 |
| `show_comments` | boolean | user | show exercise comments on the workout view; default 1 |
| `show_english_ingredients` | boolean | user | also offer English ingredients in the ingredient search when the user's language is not English; default 1 |
| `workout_reminder_active` | boolean | user | send workout-expiry reminder e-mails; default 0 |
| `workout_reminder` | integer | user | days before a workout expires to remind; default 14 |
| `workout_duration` | integer | user | default length in weeks of a workout that is not in a schedule; used for reminders; default 12 |
| `last_workout_notification` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the day the last workout reminder e-mail went out; NULL if never |
| `notification_language_id` | integer | user | language of e-mail notifications; links to wger.core_language; default 2 (en) |
| `timer_active` | boolean | user | use pauses in the gym-mode timer; default 1 |
| `timer_pause` | integer | app | default pause in seconds of the gym-mode timer, 10–400; default 90; the API does not expose it (edited on the web settings page only) |
| `age` | integer | user, app | the user's age in years; NULL when not given; the app fills it from birthdate (`core_userprofile.T1`) |
| `birthdate` | date (the state schema's time (ISO 8601 text in local time; day)) | user | date of birth; NULL when not given |
| `height` | integer | user | height in cm; NULL when not given |
| `gender` | character varying(1) | user | `1` male, `2` female; default `1`; NULL allowed; the basal metabolic rate uses +5 for `1`, −161 otherwise |
| `sleep_hours` | integer | user | average hours of sleep per day; default 7; NULL allowed |
| `work_hours` | integer | user | average hours at work per day; default 8; NULL allowed |
| `work_intensity` | character varying(1) | user | `1` low, `2` medium, `3` high; default `1`; NULL allowed |
| `sport_hours` | integer | user | average hours of sport per week; default 3; NULL allowed |
| `sport_intensity` | character varying(1) | user | `1` low, `2` medium, `3` high; default `2`; NULL allowed |
| `freetime_hours` | integer | user | average hours of free time per day; default 8; NULL allowed |
| `freetime_intensity` | character varying(1) | user | `1` low, `2` medium, `3` high; default `1`; NULL allowed |
| `calories` | integer | user | total daily calories goal; default 2500; NULL allowed |
| `weight_unit` | character varying(2) | user | `kg` (metric) or `lb` (imperial); default `kg`; nutritional values are in grams for `kg` and ounces for `lb` |
| `ro_access` | boolean | user | the user allows read-only sharing of workouts, logs and plans on the web pages; default 0; rows are not shared with other users here (out of scope) |
| `num_days_weight_reminder` | integer | user | days after the last weight entry to send a reminder e-mail; 0 turns it off; default 0 |
| `added_by_id` | integer | app | the app user that registered this user through the API; links to wger.auth_user; NULL otherwise |
| `can_add_user` | boolean | app | 1 when this (app) user may register other users through the API; default 0 |

Writes you may make:
- `core_userprofile.A2` The user changes show_comments, show_english_ingredients, workout_reminder_active, workout_reminder, workout_duration, notification_language_id, timer_active, age, birthdate, height, gender, sleep_hours, work_hours, work_intensity, sport_hours, sport_intensity, freetime_hours, freetime_intensity, calories, weight_unit, ro_access and num_days_weight_reminder of the own profile; changing is the user's only write to this table (the profile comes with the account, whose creation is out of scope). A write that sets birthdate gives a date on which the user is at least 10 and at most 100 years old today, the transaction's day (the birthdate plus 10 years is not after today and the birthdate plus 100 years is not before today; a birthdate of 29 February plus 10 or 100 years is 28 February when that year has no 29 February).

What the app does with a write:
- `core_userprofile.T1` When a profile is written and afterwards its age is empty while its birthdate is set, the app sets age to the user's age in whole years on today's date (the years between birthdate and today, one less when this year's birthday has not come yet).

Checked at COMMIT:
- `core_userprofile.S2` workout_reminder and workout_duration are between 1 and 30; num_days_weight_reminder is between 0 and 30.
- `core_userprofile.S3` When set, age is between 10 and 100, height between 140 and 230, sleep_hours between 4 and 10, work_hours and freetime_hours between 1 and 15, sport_hours between 1 and 30, and calories between 1500 and 5000.
- `core_userprofile.S4` When set, gender is `1` or `2`, and work_intensity, sport_intensity and freetime_intensity are each `1`, `2` or `3`; weight_unit is `kg` or `lb`.

## wger.core_usercache (stored)
One user's cached last activity: the latest day the user logged an exercise or a workout session.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row |
| `user_id` | integer | app | the user; links to wger.auth_user; a user has at most one row (the database's unique key on user_id refuses a second one) |
| `last_activity` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the latest date of the user's workout logs and sessions when one of them was last added or changed; NULL when none; deleting a log or session does not update it |

Writes you may make: none (you may only read this table).

## wger.core_language (stored)
One language that exercises, ingredients and plans are written in: its short code and full name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the language; 1 is German (`de`), 2 is English (`en`) |
| `short_name` | character varying(2) | app | two-letter code, e.g. `en` |
| `full_name` | character varying(30) | app | the name, e.g. `English` |

Writes you may make: none (you may only read this table).

## wger.core_daysofweek (stored)
One day of the week that a training day can fall on.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | 1 Monday, 2 Tuesday, 3 Wednesday, 4 Thursday, 5 Friday, 6 Saturday, 7 Sunday |
| `day_of_week` | character varying(9) | app | the English name of the day |

Writes you may make: none (you may only read this table).

## wger.core_license (stored)
One license for exercises, images and ingredients: its full and short name and a link.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the license; 2 is the default license of new catalog rows |
| `full_name` | character varying(60) | app | full name |
| `short_name` | character varying(15) | app | short name, e.g. `CC-BY-SA 3` |
| `url` | character varying(200) | app | link to the license text; NULL when none |

Writes you may make: none (you may only read this table).

## wger.core_repetitionunit (stored)
One unit for the repetitions of a setting or log: repetitions, until failure, seconds, minutes, distances.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | 1 Repetitions, 2 Until Failure, 3 Seconds, 4 Minutes, 5 Miles, 6 Kilometers (more may be added); the smart reps text shows no unit name for 1 and 2 and shows `∞` for 2 |
| `name` | character varying(100) | app | the unit's name |

Writes you may make: none (you may only read this table).

## wger.core_weightunit (stored)
One unit for the weight of a setting or log: kg, lb, body weight, plates, speeds.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | 1 kg, 2 lb, 3 Body Weight, 4 Plates, 5 Kilometers Per Hour, 6 Miles Per Hour (more may be added); 1 and 2 are weights proper |
| `name` | character varying(100) | app | the unit's name |

Writes you may make: none (you may only read this table).

## wger.exercises_exercisecategory (stored)
One exercise category (e.g. Arms, Legs): its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the category |
| `name` | character varying(100) | app | the name |

Writes you may make: none (you may only read this table).

## wger.exercises_equipment (stored)
One piece of equipment an exercise needs: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the equipment |
| `name` | character varying(50) | app | the name |

Writes you may make: none (you may only read this table).

## wger.exercises_muscle (stored)
One muscle that exercises train: its Latin name and whether it is drawn on the front or back body image.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the muscle; its images are `images/muscles/main/muscle-<id>.svg` and `images/muscles/secondary/muscle-<id>.svg` |
| `name` | character varying(50) | app | the name, in Latin |
| `is_front` | boolean | app | 1 when the muscle is on the front image |

Writes you may make: none (you may only read this table).

## wger.exercises_variation (stored)
One group of exercise bases that are variations of each other; the row holds only its id.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the variation group; bases with the same variations_id in wger.exercises_exercisebase are variations of each other |

Writes you may make: none (you may only read this table).

## wger.exercises_exercisebase (stored)
One exercise independent of language: its category, variation group, license and submission status; its muscles and equipment are in the three tables that follow.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the base |
| `uuid` | uuid | app | a uuid identifying the base across installations |
| `category_id` | integer | app | its category; links to wger.exercises_exercisecategory |
| `variations_id` | integer | app | its variation group; links to wger.exercises_variation; NULL when none |
| `status` | character varying(2) | app | `1` pending, `2` accepted, `3` declined |
| `license_id` | integer | app | links to wger.core_license |
| `license_author` | character varying(50) | app | author or source; NULL when none |

Writes you may make: none (you may only read this table).

## wger.exercises_exercisebase_muscles (stored)
One primary muscle of an exercise base.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row |
| `exercisebase_id` | integer | app | links to wger.exercises_exercisebase |
| `muscle_id` | integer | app | links to wger.exercises_muscle |

Writes you may make: none (you may only read this table).

## wger.exercises_exercisebase_muscles_secondary (stored)
One secondary muscle of an exercise base.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row |
| `exercisebase_id` | integer | app | links to wger.exercises_exercisebase |
| `muscle_id` | integer | app | links to wger.exercises_muscle |

Writes you may make: none (you may only read this table).

## wger.exercises_exercisebase_equipment (stored)
One piece of equipment an exercise base needs.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row |
| `exercisebase_id` | integer | app | links to wger.exercises_exercisebase |
| `equipment_id` | integer | app | links to wger.exercises_equipment |

Writes you may make: none (you may only read this table).

## wger.exercises_exercise (stored)
One exercise in one language: its name, description, language, base, license and submission status.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the exercise; settings and logs point to it |
| `description` | text | app | how to do it (HTML), 40 to 2000 characters |
| `name` | character varying(200) | app | the name as shown: name_original with each word longer than two letters capitalized |
| `name_original` | character varying(200) | app | the name as entered |
| `creation_date` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the submission day; NULL for old rows |
| `language_id` | integer | app | links to wger.core_language |
| `uuid` | uuid | app | a uuid identifying the exercise across installations |
| `exercise_base_id` | integer | app | its base (category, muscles, equipment, images, variations); links to wger.exercises_exercisebase |
| `status` | character varying(2) | app | `1` pending, `2` accepted, `3` declined |
| `license_id` | integer | app | links to wger.core_license |
| `license_author` | character varying(50) | app | author or source; NULL when none |

Writes you may make: none (you may only read this table).

## wger.exercises_exerciseimage (stored)
One image of an exercise base: the stored file's path, whether it is the main image, license and status.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the image |
| `uuid` | uuid | app | a uuid identifying the image across installations |
| `exercise_id` | integer | app | its base; links to wger.exercises_exercisebase (not wger.exercises_exercise) |
| `image` | character varying(100) | app | path of the file under the media folder, `exercise-images/<base id>/<file name>` |
| `is_main` | boolean | app | 1 for the base's main image |
| `status` | character varying(2) | app | `1` pending, `2` accepted, `3` declined |
| `license_id` | integer | app | links to wger.core_license |
| `license_author` | character varying(50) | app | author or source; NULL when none |

Writes you may make: none (you may only read this table).

## wger.exercises_exercisecomment (stored)
One comment on how to do an exercise correctly.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the comment |
| `exercise_id` | integer | app | links to wger.exercises_exercise |
| `comment` | character varying(200) | app | the text, at most 200 characters |

Writes you may make: none (you may only read this table).

## wger.nutrition_ingredientcategory (stored)
One ingredient category: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the category |
| `name` | character varying(100) | app | the name |

Writes you may make: none (you may only read this table).

## wger.nutrition_ingredient (stored)
One ingredient with its nutritional values per 100 g, language, source, license and submission status.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the ingredient; meal items and diary entries point to it |
| `license_id` | integer | app | links to wger.core_license |
| `license_author` | character varying(50) | app | author or source; NULL when none |
| `status` | character varying(2) | app | `1` pending, `2` accepted, `3` declined |
| `language_id` | integer | app | links to wger.core_language |
| `creation_date` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the day it was added |
| `update_date` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the day it was last changed |
| `name` | character varying(200) | app | the name, at least 3 characters |
| `energy` | integer | app | kcal per 100 g |
| `protein` | numeric(6,3) (the state schema's real (numeric, 3 decimal places)) | app | g per 100 g, 0–100 |
| `carbohydrates` | numeric(6,3) (the state schema's real (numeric, 3 decimal places)) | app | g per 100 g, 0–100 |
| `carbohydrates_sugar` | numeric(6,3) (the state schema's real (numeric, 3 decimal places)) | app | g of sugar per 100 g, 0–100; NULL when unknown (counts as 0) |
| `fat` | numeric(6,3) (the state schema's real (numeric, 3 decimal places)) | app | g per 100 g, 0–100 |
| `fat_saturated` | numeric(6,3) (the state schema's real (numeric, 3 decimal places)) | app | g of saturated fat per 100 g, 0–100; NULL when unknown (counts as 0) |
| `fibres` | numeric(6,3) (the state schema's real (numeric, 3 decimal places)) | app | g per 100 g, 0–100; NULL when unknown (counts as 0) |
| `sodium` | numeric(6,3) (the state schema's real (numeric, 3 decimal places)) | app | g per 100 g, 0–100; NULL when unknown (counts as 0) |
| `code` | character varying(200) | app | id in the source database, e.g. a barcode; NULL when none |
| `source_name` | character varying(200) | app | the source, e.g. Open Food Facts; NULL when none |
| `source_url` | character varying(200) | app | link to the product at the source; NULL when none |
| `last_imported` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was imported; NULL when not imported |
| `common_name` | character varying(200) | app | common name; NULL when none |
| `category_id` | integer | app | links to wger.nutrition_ingredientcategory; NULL when none |
| `brand` | character varying(200) | app | brand of the product; NULL when none |

Writes you may make: none (you may only read this table).

## wger.nutrition_weightunit (stored)
One human-usable unit for ingredients (cup, slice, spoon) in a language.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the unit |
| `language_id` | integer | app | links to wger.core_language |
| `name` | character varying(200) | app | the name |

Writes you may make: none (you may only read this table).

## wger.nutrition_ingredientweightunit (stored)
One unit for one ingredient: how many grams an amount of that unit weighs.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the ingredient unit; meal items and diary entries point to it |
| `ingredient_id` | integer | app | links to wger.nutrition_ingredient |
| `unit_id` | integer | app | links to wger.nutrition_weightunit |
| `gram` | integer | app | grams of one unit amount |
| `amount` | numeric(5,2) (the state schema's real (numeric, 2 decimal places)) | app | the unit amount, e.g. 0.5 for "1/2 cup"; default 1 |

Writes you may make: none (you may only read this table).

## wger.manager_workout (stored)
One workout (training plan) of a user: its description and the day it was created; its days, sets and settings are in the tables that follow.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the workout |
| `creation_date` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the day it was added (`manager_workout.T1`); the newest workout is the current one when no schedule is active |
| `comment` | character varying(100) | user | a short description or goal, e.g. "Focus on back"; empty text when not given; at most 100 characters (the database column is `character varying(100)` and refuses a longer one) |
| `user_id` | integer | app | the owner; links to wger.auth_user |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `manager_workout.A2` The user adds, changes and deletes them and writes comment.

What the app does with a write:
- `manager_workout.T1` When a workout is added, the app sets creation_date to today's date.
- `manager_workout.T2` When a workout is deleted, the app deletes its days in wger.manager_day, its logs in wger.manager_workoutlog, its sessions in wger.manager_workoutsession and its steps in wger.manager_schedulestep.

## wger.manager_day (stored)
One training day of a workout: its description; the weekdays it falls on are in wger.manager_day_day.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the day |
| `training_id` | integer | user | its workout; links to wger.manager_workout |
| `description` | character varying(100) | user | what is done that day, e.g. "Pull day"; at most 100 characters (the database column is `character varying(100)` and refuses a longer one) |

Writes you may make:
- `manager_day.A2` The user adds, changes and deletes them and writes training_id and description; training_id is one of the user's own workouts in wger.manager_workout.

What the app does with a write:
- `manager_day.T1` When a day is deleted, the app deletes its weekday rows in wger.manager_day_day and its sets in wger.manager_set.

Checked at COMMIT:
- `manager_day.S1` description is not empty.
- `across.S1` Every training day in wger.manager_day has at least one weekday row in wger.manager_day_day.

## wger.manager_day_day (stored)
One weekday a training day falls on.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row |
| `day_id` | integer | user | the training day; links to wger.manager_day |
| `daysofweek_id` | integer | user | the weekday; links to wger.core_daysofweek; a day lists each weekday at most once (the database's unique key on day_id and daysofweek_id refuses a second row) |

Writes you may make:
- `manager_day_day.A2` The user adds and deletes rows of the user's own days in wger.manager_day; rows are not changed (a new weekday is a new row and a dropped weekday is a deleted row).

Checked at COMMIT:
- `across.S1` Every training day in wger.manager_day has at least one weekday row in wger.manager_day_day.

## wger.manager_set (stored)
One set group of a training day: its position and how many times it is done; its exercises and their reps are in wger.manager_setting.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the set |
| `exerciseday_id` | integer | user | its training day; links to wger.manager_day |
| `order` | integer | user | position in the day (sets are listed by it); NULL when not given; SQL reserved word |
| `sets` | integer | user, app | number of sets; 4 when the statement gives none (`manager_set.T2`); a setting that is the only one of its exercise in the set is repeated this many times |

Writes you may make:
- `manager_set.A2` The user adds, changes and deletes them and writes exerciseday_id, order and sets; exerciseday_id is a day of one of the user's own workouts in wger.manager_day.

What the app does with a write:
- `manager_set.T1` When a set is deleted, the app deletes its settings in wger.manager_setting.
- `manager_set.T2` When a set is added and the statement gives no sets, the app sets sets to 4.

Checked at COMMIT:
- `manager_set.S1` sets is between 0 and 10.

## wger.manager_setting (stored)
One planned entry of an exercise in a set: the exercise, reps and their unit, weight and its unit, reps in reserve, position and a comment.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the setting |
| `set_id` | integer | user | its set; links to wger.manager_set |
| `exercise_id` | integer | user | the exercise; links to wger.exercises_exercise; the exercises of a set are those of its settings |
| `repetition_unit_id` | integer | user, app | unit of reps; links to wger.core_repetitionunit; 1 (Repetitions) when the statement gives none (`manager_setting.T4`) |
| `reps` | integer | user, app | amount of repetitions, seconds, minutes etc.; 1 when repetition_unit_id is 2 (`manager_setting.T2`) |
| `weight` | numeric(6,2) (the state schema's real (numeric, 2 decimal places)) | user | planned weight; NULL when none |
| `weight_unit_id` | integer | user, app | unit of weight; links to wger.core_weightunit; 1 (kg) when the statement gives none (`manager_setting.T3`) |
| `rir` | character varying(3) | user | reps in reserve: `0`, `0.5`, `1`, `1.5`, `2`, `2.5`, `3`, `3.5`, `4`, empty text or NULL (none) |
| `order` | integer | user, app | position among the set's settings (listed by order, then id); 1 for a new setting (`manager_setting.T1`); SQL reserved word |
| `comment` | character varying(100) | user | a comment; empty text when not given; at most 100 characters (the database column is `character varying(100)` and refuses a longer one) |

Writes you may make:
- `manager_setting.A2` The user adds, changes and deletes them and writes set_id, exercise_id, repetition_unit_id, reps, weight, weight_unit_id, rir, order and comment; set_id is a set of one of the user's own workouts in wger.manager_set; exercise_id may be any exercise of wger.exercises_exercise, pending and declined ones included, which the user does not see.

What the app does with a write:
- `manager_setting.T1` When a setting is added, the app sets its order to 1, in place of any order the statement gives.
- `manager_setting.T2` When a setting is added or changed and afterwards its repetition_unit_id is 2 (Until Failure), the app sets its reps to 1.
- `manager_setting.T3` When a setting is added and the statement gives no weight_unit_id, the app sets weight_unit_id to 1 (kg).
- `manager_setting.T4` When a setting is added and the statement gives no repetition_unit_id, the app sets repetition_unit_id to 1 (Repetitions).

Checked at COMMIT:
- `manager_setting.S1` reps is between 0 and 600.
- `manager_setting.S2` When set, weight is between 0 and 1500 with at most 2 decimal places.
- `manager_setting.S3` rir is NULL, empty text or one of `0`, `0.5`, `1`, `1.5`, `2`, `2.5`, `3`, `3.5`, `4`.

## wger.manager_workoutlog (stored)
One logged execution of an exercise: the user, workout, exercise, reps and their unit, weight and its unit, reps in reserve and the day.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the log |
| `user_id` | integer | app | the owner; links to wger.auth_user |
| `exercise_id` | integer | user | the exercise; links to wger.exercises_exercise |
| `workout_id` | integer | user | the workout it was done in; links to wger.manager_workout |
| `repetition_unit_id` | integer | user, app | unit of reps; links to wger.core_repetitionunit; 1 (Repetitions) when the statement gives none (`manager_workoutlog.T4`) |
| `reps` | integer | user, app | repetitions, seconds, minutes etc.; 1 when repetition_unit_id is 2 (`manager_workoutlog.T2`) |
| `weight` | numeric(5,2) (the state schema's real (numeric, 2 decimal places)) | user | the weight; below 1000 (the database column is `numeric(5,2)` and refuses 1000 or more) |
| `weight_unit_id` | integer | user, app | unit of weight; links to wger.core_weightunit; 1 (kg) when the statement gives none (`manager_workoutlog.T3`) |
| `date` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the day it was done |
| `rir` | character varying(3) | user | reps in reserve: `0`, `0.5`, `1`, `1.5`, `2`, `2.5`, `3`, `3.5`, `4`, empty text or NULL (none) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `manager_workoutlog.A2` The user adds, changes and deletes them and writes exercise_id, workout_id, repetition_unit_id, reps, weight, weight_unit_id, date and rir; workout_id is one of the user's own workouts in wger.manager_workout; exercise_id may be any exercise of wger.exercises_exercise, pending and declined ones included, which the user does not see.

What the app does with a write:
- `manager_workoutlog.T1` When a log is added or changed, the app sets last_activity in the log user's row of wger.core_usercache to `user_last_activity(user_id)`, the latest date among that user's rows in wger.manager_workoutlog and wger.manager_workoutsession.
- `manager_workoutlog.T2` When a log is added or changed and afterwards its repetition_unit_id is 2 (Until Failure), the app sets its reps to 1.
- `manager_workoutlog.T3` When a log is added and the statement gives no weight_unit_id, the app sets weight_unit_id to 1 (kg).
- `manager_workoutlog.T4` When a log is added and the statement gives no repetition_unit_id, the app sets repetition_unit_id to 1 (Repetitions).

Checked at COMMIT:
- `manager_workoutlog.S1` reps is not negative.
- `manager_workoutlog.S2` weight is not negative and has at most 2 decimal places.
- `manager_workoutlog.S3` rir is NULL, empty text or one of `0`, `0.5`, `1`, `1.5`, `2`, `2.5`, `3`, `3.5`, `4`.

## wger.manager_workoutsession (stored)
One workout session of a user on a day: the workout, notes, general impression and start and end time.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the session |
| `user_id` | integer | app | the owner; links to wger.auth_user |
| `workout_id` | integer | user | the workout; links to wger.manager_workout |
| `date` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the day of the session; a user has at most one session per date (the database's unique key on date and user_id refuses a second one) |
| `notes` | text | user | notes; NULL when none |
| `impression` | character varying(2) | user, app | `1` bad, `2` neutral, `3` good; `2` when the statement gives none (`manager_workoutsession.T2`) |
| `time_start` | time without time zone | user | the local clock time it started, `HH:MM:SS` (24-hour, fractions of a second after a `.` when given), with no date; NULL when not given |
| `time_end` | time without time zone | user | the local clock time it ended, `HH:MM:SS` (24-hour, fractions of a second after a `.` when given), with no date; NULL when not given |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `manager_workoutsession.A2` The user adds, changes and deletes them and writes workout_id, date, notes, impression, time_start and time_end; workout_id is one of the user's own workouts in wger.manager_workout.

What the app does with a write:
- `manager_workoutsession.T1` When a session is added or changed, the app sets last_activity in the session user's row of wger.core_usercache to `user_last_activity(user_id)`, the latest date among that user's rows in wger.manager_workoutlog and wger.manager_workoutsession.
- `manager_workoutsession.T2` When a session is added and the statement gives no impression, the app sets impression to `2` (neutral).

Checked at COMMIT:
- `manager_workoutsession.S1` impression is `1`, `2` or `3`.
- `manager_workoutsession.S3` When set, time_start and time_end are each a clock time `HH:MM:SS` with hours 00–23 and minutes and seconds 00–59, optionally followed by `.` and fractions of a second.

## wger.manager_schedule (stored)
One schedule of a user: a named sequence of workouts from a start date, whether it is the active one and whether it repeats; its steps are in wger.manager_schedulestep.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the schedule |
| `user_id` | integer | app | the owner; links to wger.auth_user |
| `name` | character varying(100) | user | the name, e.g. "Program XYZ"; at most 100 characters (the database column is `character varying(100)` and refuses a longer one) |
| `start_date` | date (the state schema's time (ISO 8601 text in local time; day)) | user, app | the day the first step starts; today's date when the statement gives none (`manager_schedule.T3`) |
| `is_active` | boolean | user, app | 1 for the user's active schedule, whose current step gives the current workout; 1 when the statement gives none (`manager_schedule.T3`); when a schedule's is_active becomes 1, the user's other schedules get 0 (`manager_schedule.T1`) |
| `is_loop` | boolean | user, app | 1 when the steps repeat after the last one; 0 when the statement gives none (`manager_schedule.T3`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `manager_schedule.A2` The user adds, changes and deletes them and writes name, start_date, is_active and is_loop.

What the app does with a write:
- `manager_schedule.T1` When a schedule is added or changed and afterwards its is_active is 1 (including the 1 that `manager_schedule.T3` gives a new schedule whose statement gives no is_active), the app sets is_active to 0 on the user's other schedules.
- `manager_schedule.T2` When a schedule is deleted, the app deletes its steps in wger.manager_schedulestep.
- `manager_schedule.T3` When a schedule is added, the app sets start_date to today's date when the statement gives no start_date, is_active to 1 when the statement gives no is_active, and is_loop to 0 when the statement gives no is_loop.

Checked at COMMIT:
- `manager_schedule.S1` name is not empty.
- `manager_schedule.S2` A user has at most one schedule whose is_active is 1.

## wger.manager_schedulestep (stored)
One step of a schedule: the workout done in it, for how many weeks, and its position.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the step |
| `schedule_id` | integer | user | its schedule; links to wger.manager_schedule |
| `workout_id` | integer | user | the workout of the step; links to wger.manager_workout |
| `duration` | integer | user, app | weeks the step lasts; 4 when the statement gives none (`manager_schedulestep.T2`) |
| `order` | integer | app | position in the schedule (steps run by order); 1 for every new step (`manager_schedulestep.T1`); SQL reserved word |

Writes you may make:
- `manager_schedulestep.A2` The user adds, changes and deletes them and writes schedule_id, workout_id and duration; schedule_id is one of the user's own schedules in wger.manager_schedule and workout_id is one of the user's own workouts in wger.manager_workout.

What the app does with a write:
- `manager_schedulestep.T1` When a step is added, the app sets its order to 1.
- `manager_schedulestep.T2` When a step is added and the statement gives no duration, the app sets duration to 4.

Checked at COMMIT:
- `manager_schedulestep.S1` duration is between 1 and 25.

## wger.nutrition_nutritionplan (stored)
One nutrition plan of a user: its description, language, creation day and whether it has a calorie goal; its meals are in wger.nutrition_meal and its diary in wger.nutrition_logitem.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the plan |
| `user_id` | integer | app | the owner; links to wger.auth_user |
| `language_id` | integer | app | the plan's language; links to wger.core_language (`nutrition_nutritionplan.T1`) |
| `creation_date` | date (the state schema's time (ISO 8601 text in local time; day)) | app | the day it was added; the plan's per-body-weight values use the weight entry closest to this day |
| `description` | character varying(80) | user | the goal, e.g. "Gain mass"; empty text when not given; at most 80 characters (the database column is `character varying(80)` and refuses a longer one) |
| `has_goal_calories` | boolean | user, app | 1 when the plan has a goal amount of daily calories; 0 when the statement gives none (`nutrition_nutritionplan.T3`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `nutrition_nutritionplan.A2` The user adds, changes and deletes them and writes description and has_goal_calories.

What the app does with a write:
- `nutrition_nutritionplan.T1` When a plan is added, the app sets creation_date to today's date and language_id to the row of wger.core_language whose short_name is `en`.
- `nutrition_nutritionplan.T2` When a plan is deleted, the app deletes its meals in wger.nutrition_meal and its diary entries in wger.nutrition_logitem.
- `nutrition_nutritionplan.T3` When a plan is added and the statement gives no has_goal_calories, the app sets has_goal_calories to 0.

## wger.nutrition_meal (stored)
One meal of a nutrition plan: its approximate time and position; its items are in wger.nutrition_mealitem.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the meal |
| `plan_id` | integer | user | its plan; links to wger.nutrition_nutritionplan |
| `order` | integer | app | position; 1 for every new meal (`nutrition_meal.T1`); SQL reserved word |
| `time` | time without time zone | user | approximate local clock time of the meal, `HH:MM:SS` (24-hour, fractions of a second after a `.` when given), with no date (meals are listed by it); NULL when not given |

Writes you may make:
- `nutrition_meal.A2` The user adds, changes and deletes them and writes plan_id and time; plan_id is one of the user's own plans in wger.nutrition_nutritionplan.

What the app does with a write:
- `nutrition_meal.T1` When a meal is added, the app sets its order to 1.
- `nutrition_meal.T2` When a meal is deleted, the app deletes its items in wger.nutrition_mealitem.

Checked at COMMIT:
- `nutrition_meal.S1` When set, time is a clock time `HH:MM:SS` with hours 00–23 and minutes and seconds 00–59, optionally followed by `.` and fractions of a second.

## wger.nutrition_mealitem (stored)
One item of a meal: the ingredient, the amount and the unit it is measured in, and its position.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the item |
| `meal_id` | integer | user | its meal; links to wger.nutrition_meal |
| `ingredient_id` | integer | user | the ingredient; links to wger.nutrition_ingredient |
| `weight_unit_id` | integer | user | the unit; links to wger.nutrition_ingredientweightunit; NULL means amount is in grams; the app does not check that the unit belongs to the ingredient |
| `order` | integer | app | position; 1 for every new item (`nutrition_mealitem.T1`); SQL reserved word |
| `amount` | numeric(6,2) (the state schema's real (numeric, 2 decimal places)) | user | grams, or the number of units when weight_unit_id is set |

Writes you may make:
- `nutrition_mealitem.A2` The user adds, changes and deletes them and writes meal_id, ingredient_id, weight_unit_id and amount; meal_id is a meal of one of the user's own plans in wger.nutrition_meal; ingredient_id may be any ingredient of wger.nutrition_ingredient, pending and declined ones included, which the user does not see.

What the app does with a write:
- `nutrition_mealitem.T1` When an item is added, the app sets its order to 1.

Checked at COMMIT:
- `nutrition_mealitem.S1` amount is between 1 and 1000 with at most 2 decimal places.

## wger.nutrition_logitem (stored)
One nutrition diary entry of a plan: when it was eaten, the ingredient, the amount and its unit, and a comment.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the entry |
| `plan_id` | integer | user | its plan; links to wger.nutrition_nutritionplan |
| `datetime` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it was eaten; the transaction's time when the statement gives none (`nutrition_logitem.T1`) |
| `comment` | text | app | additional information; the API does not write it (NULL for entries added here) |
| `ingredient_id` | integer | user | the ingredient; links to wger.nutrition_ingredient |
| `weight_unit_id` | integer | user | the unit; links to wger.nutrition_ingredientweightunit; NULL means amount is in grams; the app does not check that the unit belongs to the ingredient |
| `amount` | numeric(6,2) (the state schema's real (numeric, 2 decimal places)) | user | grams, or the number of units when weight_unit_id is set |

Writes you may make:
- `nutrition_logitem.A2` The user adds, changes and deletes them and writes plan_id, datetime, ingredient_id, weight_unit_id and amount; plan_id is one of the user's own plans in wger.nutrition_nutritionplan; ingredient_id may be any ingredient of wger.nutrition_ingredient, pending and declined ones included, which the user does not see.

What the app does with a write:
- `nutrition_logitem.T1` When a diary entry is added and the statement gives no datetime, the app sets datetime to the transaction's time.

Checked at COMMIT:
- `nutrition_logitem.S1` amount is between 1 and 1000 with at most 2 decimal places.

## wger.weight_weightentry (stored)
One body weight of a user on a day.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the entry |
| `date` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the day; a user has at most one weight entry per date (the database's unique key on date and user_id refuses a second one) |
| `weight` | numeric(5,2) (the state schema's real (numeric, 2 decimal places)) | user | the body weight, in the user's weight_unit of wger.core_userprofile |
| `user_id` | integer | app | the owner; links to wger.auth_user |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `weight_weightentry.A2` The user adds, changes and deletes them and writes date and weight.

Checked at COMMIT:
- `weight_weightentry.S1` weight is between 30 and 600 with at most 2 decimal places.