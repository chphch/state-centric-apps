# How the assistant reads and changes tasksorg
You read and change tasksorg's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `tasksorg.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone America/Los_Angeles, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A trigger that begins "At COMMIT" runs when you COMMIT, once for each unit your transaction changed, before the state constraints are checked: what it writes is not there yet in the middle of the transaction.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).

SQL functions you may call in a statement:
- `tasksorg_parse_title(title, now)`: returns the title with tags removed, and priority words too unless the date step fails (below), and up to four parsed values; parsing is done in the time zone. It finds the tags: words that start with `#` or `@`, or `#(…)` and `@(…)` for names with spaces. Each tag is named like an existing tasksorg.tagdata name that matches ignoring case, is returned once, and is removed from the title. It finds a repeat: "every [n|other] day/night/morning/evening/afternoon/week/<weekday>/month/year", "daily", "everyday", "weekly", "monthly" or "yearly". It returns that repeat as `RRULE:FREQ=…;INTERVAL=n` and leaves those words in the title. It finds a date: today, tomorrow, a weekday, a month name and day with an optional year, or MM/DD with an optional year. A date in parentheses is removed from the title and any other date stays in it. It finds a time: breakfast, lunch, noon and the like, "h[:mm] am/pm", "HH:MM", "n o'clock" or "at n". When a time is found, the due date gets that time; otherwise it is a day at 12:00. It finds a priority: `!` to `!!!`, `!0` to `!3`, "bang"s, "priority n", "high/low/top/least priority". It returns `3` for 0 or least, `2` for 1, `!` or low, `1` for 2, `!!` or high, and `0` otherwise, and removes those words from the title. The app reads the repeat first, then the tags, then the date and time, then the priority. When the title has the word `tomorrow`, the date step fails, as it did when the app ran on the test phone. The function then returns no date, no time and no priority, but still returns the repeat and the tags. The title it returns has only the tags removed, so the date, time and priority words stay in it. For example, `intent-auto_send voice task #intent-auto_send-tag @intent-auto_send-context every 2 weeks tomorrow at 9 am !!` gives the title `intent-auto_send voice task every 2 weeks tomorrow at 9 am !!`, the repeat `RRULE:FREQ=WEEKLY;INTERVAL=2`, the two tags, and no date or priority. The trimmed title is returned. `tasks.T2` calls it on each added task with a title.
- `tasksorg_next_due_date(dueDate, completed, recurrence, now)`: returns the next due date of a repeating task in the dueDate form, or -1 when the rule cannot be read or runs out of dates as below. The rule is `recurrence` without `FROM=…` and empty `BYDAY=`. The start is the due date (now when there is none); with `FROM=COMPLETION` it is the completed time, keeping the due date's time when the task has a due time and the rule is not MINUTELY or HOURLY. MINUTELY and HOURLY add the interval to the start and always give a date with a time (that minute with 1 second), also to a task that had no due time. WEEKLY with BYDAY from completion moves to the next listed weekday after skipping (interval − 1) weeks. MONTHLY without BYDAY from the last day of a month goes to the last day of the month interval months later. Every other rule takes the first date of the rule after the start, computed in the time zone and keeping the hour and minute of the start, also across a change of daylight saving time. It looks at no more than ten dates of the rule from the start, and a date equal to the start is skipped but still counts. It returns -1 when the rule has no more dates before one later than the start is found. When none of the ten dates is later than the start, it returns the last date it built, which is not later than the start. Except for MINUTELY and HOURLY, a task with a due time keeps having one and a task without keeps having none. `tasks.T6` calls it.

# The tables
## tasksorg.tasks (stored)
One task: its title, notes and priority, its due date and hide-until date, when it was created, changed, completed and deleted, its timer, its reminder settings and the last reminder and snooze, its repeat rule, and its parent task.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the task; a new row takes the next number, one more than the largest `_id` the table has ever held (`tasks.T1`) |
| `title` | text | user | the title; `''` when the insert gives none. On insert the app takes tags, a priority and a date out of it as `tasksorg_parse_title` reads them; a title with the word `tomorrow` gives no priority and no date (`tasks.T2`) |
| `importance` | bigint | user | the priority: `0` high, `1` medium, `2` low, `3` none; lower numbers sort first. An insert that gives none takes `p_def_imp` from tasksorg.preferences (stored default `2`) or the priority words of the title; an insert that gives a number below 0 or above 3 gets 0 or 3 (`tasks.T1`) |
| `dueDate` | bigint (the state schema's time (epoch ms; day or moment; day at 12:00; moment at :01; none 0)) | user | when the task is due. A date without a time is stored at 12:00:00.000 that day in the time zone (20:00 UTC in winter, 19:00 UTC in summer); a date with a time is stored at that minute with 1 second (a value whose remainder by 60000 is not 0 has a time). A due time given without a date is on today's date, as the app's Tasker path does. `0` is no due date and sorts after every date in the app's lists. An insert that gives none takes the default of `p_def_urg` or the date in the title (`tasks.T1`, `tasks.T2`) |
| `hideUntil` | bigint (the state schema's time (epoch ms; day or moment; day at 00:00; moment at :01; none 0)) | user | the task is left out of the lists until this time; a date without a time is stored at 00:00:00.000 of that day in the time zone, a date with a time at that minute with 1 second; `0` is not hidden. After a repeat across a change of daylight saving time it may be an hour off 00:00 (`tasks.T6`). Reminders of the random kind do not fire while the task is hidden |
| `created` | bigint (the state schema's time (epoch ms; moment)) | app | when the task was added |
| `modified` | bigint (the state schema's time (epoch ms; moment)) | app | when the task, its tags, alarms, location or list last changed (`tasks.T3`) |
| `completed` | bigint (the state schema's time (epoch ms; moment; none 0)) | user | when the task was completed; `0` is not completed. Completing a repeating task moves it to its next date and sets this back to `0` (`tasks.T6`) |
| `deleted` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the task was deleted; `0` is not deleted. Deleted tasks stay as rows and are seen by no one |
| `notes` | text | user | the description; `''` when the insert gives none |
| `estimatedSeconds` | bigint | user | the estimated time in seconds; `0` none |
| `elapsedSeconds` | bigint | user | the time spent in seconds; the app adds the timer's time when the timer stops (`tasks.T7`) |
| `timerStart` | bigint (the state schema's time (epoch ms; moment; none 0)) | user | when the running timer was started; `0` when no timer runs. Starting and stopping it adds a comment (`tasks.T13`); deleting the task leaves it as it is (`tasks.T4`) |
| `notificationFlags` | bigint | user | the reminder settings as a sum of bits: `2` remind when due, `4` remind when overdue (once a day from one day after the due date), `8` ring nonstop, `16` ring five times (8 and 16 are not set together). An insert that gives none takes `p_def_reminders` plus `rmd_default_reminder_mode` |
| `notifications` | bigint | user | the period of random reminders in milliseconds; `0` no random reminders. An insert that gives none takes `notif_default_reminder` hours |
| `lastNotified` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | the last second of the minute in which the last reminder of the task was shown; reminders and alarms at or before it do not fire again. The app writes it on the phone when a reminder fires; the ported app fires no reminders (Out of scope), so it keeps the value it has (`0` for a task it adds) |
| `snoozeTime` | bigint (the state schema's time (epoch ms; moment; none 0)) | user | the task is snoozed until this time: a reminder fires then if it is later than `lastNotified`; `0` not snoozed |
| `recurrence` | text | user | the repeat rule: `''` does not repeat; otherwise an iCalendar RRULE such as `RRULE:FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE`, with `;FROM=COMPLETION` at the end when the next date counts from the completion instead of the due date. FREQ is one of MINUTELY, HOURLY, DAILY, WEEKLY, MONTHLY, YEARLY; COUNT is how many times are left. UNTIL is not kept here but in `repeatUntil` |
| `repeatUntil` | bigint (the state schema's time (epoch ms; day; none 0)) | user | the last day on which the task repeats, stored at 00:00 of that day in the time zone; `0` repeats forever |
| `calendarUri` | text | app | the URI of the Android calendar event made for the task; `''` none. The ported app never makes events and writes `''` for the tasks it adds |
| `remoteId` | text | app | the task's uuid: the decimal text of a random number of at least 100000000. Rows in other tables name the task by it. No two tasks have the same one (the DB refuses the second) |
| `collapsed` | bigint | user | 1 when the list shows the task with its subtasks folded; `0` for a new task |
| `parent` | bigint | user | the parent task (`_id`) of a task that is in no list or in a CalDAV list; `0` is top level. Tasks in a Google Tasks list keep `0` here and have their parent in tasksorg.google_tasks |
| `parent_uuid` | text | app | the `remoteId` of the parent; NULL when `parent` is 0 |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `deleted` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `tasks.A2` The user adds tasks, giving any of title, importance, dueDate, hideUntil, completed, notes, estimatedSeconds, elapsedSeconds, notificationFlags, notifications, recurrence, repeatUntil, collapsed and parent.
- `tasks.A3` The user changes those columns and timerStart and snoozeTime, and deletes tasks.
- `tasks.A4` A parent the user writes is `0` or another task the user sees that is not one of the task's own subtasks (at any depth); it is not a task in a Google Tasks list, and it is in the same CalDAV list as the task, or both are in no list. The user does not give a parent to a task in a Google Tasks list.

What the app does with a write:
- `tasks.T1` When a task is added, the app sets an importance the insert gives below 0 to 0 and above 3 to 3, and fills the columns the insert leaves out: importance from `p_def_imp`; dueDate from `p_def_urg` (`0` none, `1` today, `2` tomorrow, `3` the day after tomorrow, `4` in a week, `5` in two weeks, each at 12:00 of that day); hideUntil from `p_def_hide` applied to that default due date (`0` not hidden or no due date, `1` the due day, `2` the day before, `3` the week before, each at 00:00); notificationFlags from `p_def_reminders` plus `rmd_default_reminder_mode`; notifications from `notif_default_reminder` × 3600000; title, notes and recurrence `''`; completed, estimatedSeconds, elapsedSeconds, timerStart, lastNotified, snoozeTime, repeatUntil and parent `0`; collapsed `0`; calendarUri `''`. It sets _id to one more than the largest _id the table has ever held (`1` for the first task), so an _id is not used again after its row is removed; it sets created and modified to now and remoteId to a new uuid.
- `tasks.T2` When a task is added with a title, the app reads the title with `tasksorg_parse_title(title, now)` and stores the title it returns. It puts the parsed date in dueDate, the parsed priority in importance and the parsed repeat in recurrence, but not into a column the insert gives. It leaves hideUntil as `tasks.T1` computed it from the default due date, also when the parsed date or the inserted one replaces that date (a bug of the app, followed). For each parsed tag name it adds two identical tasksorg.tags rows for the task (two `_id`s), naming the tag in tasksorg.tagdata whose name matches ignoring case, and it adds one tasksorg.tagdata row when no tag has that name; the app's Tasker path adds each title tag twice (a bug of the app, followed).
- `tasks.T3` When a write changes any column of a task other than timerStart, lastNotified, snoozeTime, collapsed and modified, the app sets modified to now. A user's own change of a task's parent counts; the changes of parent and parent_uuid that the app makes when a task moves between lists (`google_tasks.T2`, `google_tasks.T4`, `caldav_tasks.T2`, `caldav_tasks.T3`) do not: those triggers set the moved task's modified themselves, and the subtasks they re-parent keep their modified (a bug of the app, followed). So starting a timer changes only timerStart and does not set modified, and stopping it sets modified when it adds seconds to elapsedSeconds (`tasks.T7`).
- `tasks.T4` When a task is deleted (deleted from 0 to a time), the app also deletes its subtasks: the tasks whose parent is it, at any depth, and the tasks of the tasksorg.google_tasks rows whose gt_parent is it; it sets their deleted and modified to now. For each deleted task it deletes its tasksorg.geofences rows, its tasksorg.task_attachments rows and its tasksorg.userActivity rows, and its tasksorg.notification row. Its tasksorg.alarms, tasksorg.tags, tasksorg.google_tasks and tasksorg.caldav_tasks rows stay; the app removes them only when the deleted tasks are purged, which the ported app does not do (Out of scope). It leaves timerStart and elapsedSeconds as they are: a running timer is not stopped.
- `tasks.T5` When an existing task is completed (completed from 0 to a time), the app gives the same completed time to its subtasks that are not completed: the tasks whose parent is it, at any depth, and the tasks of the tasksorg.google_tasks rows whose gt_parent is it. When an existing task is made not completed again (completed from a time to 0) in a write that does not change its dueDate, the app sets completed to 0 on those subtasks that are completed. Each subtask's change goes through `tasks.T6` as its own completion does.
- `tasks.T6` When a task's completed becomes a time different from what it was (an added task counts as having had 0; a change from one completed time to another counts too, a bug of the app, followed), the app removes the task's tasksorg.notification row and stops its timer as in `tasks.T7` when timerStart is not 0. Then, when recurrence is not empty and the task is not in a tasksorg.caldav_lists list whose account in tasksorg.caldav_accounts has cda_repeat 1, the app repeats the task: it takes `tasksorg_next_due_date(dueDate, completed, recurrence, now)`. When that is not -1, its day is not after the day of repeatUntil (or repeatUntil is 0), and the rule's COUNT is not 1, the app lowers COUNT by 1 when it is more than 1, sets snoozeTime and completed to 0, sets dueDate to the new date, moves hideUntil by the same number of milliseconds when both the old dueDate and hideUntil were not 0 (so across a change of daylight saving time it may no longer be at 00:00) (and sets it to 0 when the new date is 0), and, when the new date is later than the old one, replaces each tasksorg.alarms row of the task by one whose time is later by the same amount.
- `tasks.T7` When timerStart goes from 0 to another value, the app sets it to now. When it goes from a time to 0, the app adds the whole seconds from that time to now to elapsedSeconds.
- `tasks.T8` When parent changes, the app sets parent_uuid to the parent's remoteId (NULL when parent is 0), and, when the task has a tasksorg.caldav_tasks row that is not deleted, sets that row's cd_remote_parent to the cd_remote_id of the parent's row in the same list (`''` when parent is 0).
- `tasks.T9` When dueDate changes in a write that does not set snoozeTime, the app sets snoozeTime to 0.
- `tasks.T10` When snoozeTime is set to a time later than now, the app removes the task's tasksorg.notification row.
- `tasks.T12` At COMMIT, once for each task added in the transaction whose rows in tasksorg.tasks, tasksorg.google_tasks or tasksorg.caldav_tasks changed, when the task's parent is 0 and it has no row in tasksorg.google_tasks or tasksorg.caldav_tasks that is not deleted, the app puts it in the list that `default_remote_list` in tasksorg.preferences names, adding its row as a user's add to that table would (`google_tasks.T2`, `caldav_tasks.T2`); nothing when the key is absent or names no list, as it is in the fresh install's settings that tasksorg.preferences holds.
- `tasks.T13` When a write other than the one `tasks.T6` makes sets a task's timerStart from 0 to a time (the timer starts), the app adds a tasksorg.userActivity comment on the task with the message `started this task: <time>`. When such a write sets timerStart from a time to 0 (the timer stops), the app adds, after `tasks.T7`, a comment with the message `stopped doing this task: <time>`, a line break, and `Time spent: <elapsed>`. `<time>` is now in the time zone on the 12-hour clock: `h:mm AM` or `h:mm PM` (`3:07 PM`), or `h AM` or `h PM` when the minute is 0 (`3 PM`). `<elapsed>` is the task's whole elapsedSeconds after the stop, not only the last run, as `MM:SS` under an hour and `H:MM:SS` from an hour on. The comment's target_id is the task's remoteId, and `userActivity.T1` fills the rest (created_at now, picture `''`, a new remoteId); it does not change the task's modified. The stop that `tasks.T6` makes when a task is completed adds no comment.

Checked at COMMIT:
- `tasks.S1` importance is 0, 1, 2 or 3.
- `tasks.S2` notificationFlags does not have both the 8 bit and the 16 bit.
- `across.S2` A task that has a row in tasksorg.google_tasks that is not deleted has parent 0 in tasksorg.tasks.

## tasksorg.alarms (stored)
One reminder at a fixed time for a task: the task and the time.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the alarm; a new row takes the next number, one more than the largest `_id` the table has ever held (`alarms.T2`) |
| `task` | bigint | user | the task (`_id` in tasksorg.tasks) |
| `time` | bigint (the state schema's time (epoch ms; moment)) | user | when the reminder fires; it fires only when it is later than the task's lastNotified and the task is neither completed nor deleted. `time` is an SQL type name |

Writes you may make:
- `alarms.A2` The user adds alarms to the tasks the user sees and deletes alarms; an alarm is not changed after it is added.

What the app does with a write:
- `alarms.T1` When an alarm is added or deleted, the app sets its task's modified to now.
- `alarms.T2` When an alarm is added, the app sets _id to one more than the largest _id the table has ever held (`1` for the first alarm), so an _id is not used again after its row is deleted.

Checked at COMMIT:
- `alarms.S1` A task has at most one alarm at each time.

## tasksorg.tagdata (stored)
One tag: its uuid, name, color and icon.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the tag; a new row takes the next number, one more than the largest `_id` the table has ever held (`tagdata.T1`) |
| `remoteId` | text | app | the tag's uuid (as `tasks.remoteId`); tasksorg.tags rows name the tag by it |
| `name` | text | user | the name shown for the tag |
| `color` | bigint | user | the tag's color as a 32-bit ARGB integer from the app's palette; `0` no color |
| `tagOrdering` | text | app | an old order field, `[]`; the app does not use it |
| `td_icon` | bigint | user | the index of the tag's icon in the app's icon set; `-1` the default label icon |

Writes you may make:
- `tagdata.A2` The user adds tags, changes their name, color and td_icon, and deletes them.

What the app does with a write:
- `tagdata.T1` When a tag is added, the app sets _id to one more than the largest _id the table has ever held (`1` for the first tag), so an _id is not used again after its row is deleted, sets remoteId to a new uuid and fills color `0`, td_icon `-1` and tagOrdering `[]` when the insert leaves them out.
- `tagdata.T2` When a tag's name changes, the app writes the new name into the name of its tasksorg.tags rows.
- `tagdata.T3` When a tag is deleted, the app deletes its tasksorg.tags rows.

Checked at COMMIT:
- `tagdata.S1` name is not empty.
- `tagdata.S2` No two tags have names that are equal ignoring case.

## tasksorg.tags (stored)
One tag on a task: the task, the tag, and copies of the tag's name and the task's uuid.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the row; a new row takes the next number, one more than the largest `_id` the table has ever held (`tags.T1`) |
| `task` | bigint | user | the task (`_id` in tasksorg.tasks) |
| `name` | text | app | the tag's name, copied from tasksorg.tagdata |
| `tag_uid` | text | user | the tag (`remoteId` in tasksorg.tagdata) |
| `task_uid` | text | app | the task's `remoteId` |

Writes you may make:
- `tags.A2` The user adds tags to the tasks the user sees, naming a tag in tasksorg.tagdata, and deletes them; a row is not changed after it is added.

What the app does with a write:
- `tags.T1` When a row is added, the app sets _id to one more than the largest _id the table has ever held (`1` for the first row), so an _id is not used again after its row is deleted, fills name from the tag and task_uid from the task, and sets the task's modified to now; when a row is deleted, the app sets the task's modified to now.
- `tags.T2` When a row is added for a task that already has a row of that tag, the app does not add it, except for the second row of each title tag that `tasks.T2` adds; so a task may have two rows of a tag only from its title.

## tasksorg.places (stored)
One saved place: its uid, name, address, phone, web address, coordinates, color and icon.

| column | type | set by | what it holds |
|---|---|---|---|
| `place_id` | bigint | app | the place; a new row takes the next number, one more than the largest `place_id` the table has ever held (`places.T1`) |
| `uid` | text | app | the place's uuid (as `tasks.remoteId`); tasksorg.geofences rows name the place by it; no two places have the same one (the DB refuses the second) |
| `name` | text | user | the name; NULL or a coordinate text when the place was picked on the map, and then the address or the coordinates are shown instead |
| `address` | text | user | the address; NULL when unknown |
| `phone` | text | user | the phone number; NULL when unknown |
| `url` | text | user | the web address; NULL when unknown |
| `latitude` | double precision | user | the latitude in degrees |
| `longitude` | double precision | user | the longitude in degrees |
| `place_color` | bigint | user | the color as a 32-bit ARGB integer; `0` no color |
| `place_icon` | bigint | user | the index of the icon; `-1` the default place icon |

Writes you may make:
- `places.A2` The user adds places, changes their name, place_color and place_icon, and deletes them; a name the user changes to is not empty.

What the app does with a write:
- `places.T1` When a place is added, the app sets place_id to one more than the largest place_id the table has ever held (`1` for the first place), so a place_id is not used again after its row is deleted, sets uid to a new uuid and fills place_color `0` and place_icon `-1` when the insert leaves them out.
- `places.T2` When a place is deleted, the app deletes the tasksorg.geofences rows at it.

Checked at COMMIT:
- `places.S1` No two places have the same latitude and the same longitude when both are cut to four decimal places.

## tasksorg.geofences (stored)
One location reminder of a task: the task, the place, the radius, and whether it reminds on arriving and on leaving.

| column | type | set by | what it holds |
|---|---|---|---|
| `geofence_id` | bigint | app | the row; a new row takes the next number, one more than the largest `geofence_id` the table has ever held (`geofences.T1`) |
| `task` | bigint | user | the task (`_id` in tasksorg.tasks) |
| `place` | text | user | the place (`uid` in tasksorg.places) |
| `radius` | bigint | user | the radius around the place in meters; an insert that gives none takes `p_def_location_radius` (`250`) |
| `arrival` | bigint | user | 1 to remind when the phone arrives at the place; an insert that gives none takes it from `p_def_location_reminders` (`0`, so `0`) |
| `departure` | bigint | user | 1 to remind when the phone leaves the place; an insert that gives none takes it from `p_def_location_reminders` (`0`, so `0`) |

Writes you may make:
- `geofences.A2` The user adds location reminders to the tasks the user sees, at a place in tasksorg.places, changes their radius, arrival and departure, and deletes them; the task and the place of a row are not changed after it is added (a reminder at another place is a new row).

What the app does with a write:
- `geofences.T1` When a row is added, the app sets geofence_id to one more than the largest geofence_id the table has ever held (`1` for the first row), so a geofence_id is not used again after its row is deleted, and fills radius from `p_def_location_radius`, and arrival and departure from `p_def_location_reminders` (`1` arrival, `2` departure, `3` both, else neither), for the ones the insert leaves out.
- `geofences.T2` When a row is added, changed or deleted, the app sets its task's modified to now.

## tasksorg.filters (stored)
One saved custom filter: its title, the condition that picks its tasks, the values for tasks added in it, its criteria, color and icon.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the filter; a new row takes the next number, one more than the largest `_id` the table has ever held (`filters.T1`) |
| `title` | text | user | the name shown for the filter; two filters may have the same title, since renaming a filter does not check the others (`filters.T1` checks only adds) |
| `sql` | text | user | the SQL text after `WHERE` that picks the filter's tasks from the app's tasks table, with the app's placeholders for the current time (e.g. `NOW()`, `EOD()`), as the criteria editor builds it; a rename writes `1` for each `tasks.userId=0` in it (`filters.T2`) |
| `values` | text | user | the values a task added in the filter takes, as the app's serialized map (keys such as `dueDate`, `importance`, `tags-tag`); `''` or NULL none: `''` after an add, NULL after a rename of a filter that has none (`filters.T2`). `values` is an SQL reserved word |
| `criterion` | text | user | the criteria the filter was built from, in the app's serialized form, for editing it again |
| `f_color` | bigint | user | the color as a 32-bit ARGB integer; `0` no color |
| `f_icon` | bigint | user | the index of the icon; `-1` the default filter icon |

Writes you may make:
- `filters.A2` The user adds filters, changes them and deletes them.

What the app does with a write:
- `filters.T1` When a filter is added whose title equals an existing filter's title ignoring case, the app writes the new title (with its own capitalization), sql, values and criterion into the existing filter, keeping its _id, f_color and f_icon, and does not add the row. Otherwise it sets _id to one more than the largest _id the table has ever held (`1` for the first filter), so an _id is not used again after its row is deleted, and fills f_color `0`, f_icon `-1` and values `''` when the insert leaves them out.
- `filters.T2` When a filter's title, f_color or f_icon changes (the filter's settings are saved), the app sets its values to NULL when it is `''` and replaces each `tasks.userId=0` in its sql by `1`, and it does not look at the other filters' titles (a bug of the app, followed).

Checked at COMMIT:
- `filters.S1` title is not empty.

## tasksorg.userActivity (stored)
One comment on a task: its uuid, the text, a picture, the task and when it was written.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the comment; a new row takes the next number, one more than the largest `_id` the table has ever held (`userActivity.T1`) |
| `remoteId` | text | app | the comment's uuid (as `tasks.remoteId`) |
| `message` | text | user | the text, stored as typed (not trimmed); the edit screen's timer button also adds comments (`tasks.T13`) |
| `picture` | text | app | the URI of a picture file kept with the comment; `''` none. The ported app adds no pictures |
| `target_id` | text | user | the task (`remoteId` in tasksorg.tasks) |
| `created_at` | bigint (the state schema's time (epoch ms; moment)) | app | when the comment was added; comments are shown newest first, on the edit screen only when the setting `p_show_task_edit_comments` is on (off on a fresh install) |

Writes you may make:
- `userActivity.A2` The user adds comments to the tasks the user sees, with a message that is not empty; a comment is not changed or deleted after it is added. Adding one does not change the task's modified.

What the app does with a write:
- `userActivity.T1` When a comment is added, the app sets _id to one more than the largest _id the table has ever held (`1` for the first comment), so an _id is not used again after its row is removed, and sets created_at to now, remoteId to a new uuid, and picture to `''`.

## tasksorg.task_attachments (stored)
One file attached to a task: its uuid, the task, the file's name, where the file is and its content type.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the attachment; a new row takes the next number, one more than the largest `_id` the table has ever held (`task_attachments.T1`) |
| `remoteId` | text | app | the attachment's uuid (as `tasks.remoteId`) |
| `task_id` | text | user | the task (`remoteId` in tasksorg.tasks) |
| `name` | text | user | the file name shown |
| `path` | text | user | the URI of the file on the phone; the file's bytes are not in the state |
| `content_type` | text | user | the MIME type; `''` unknown |

Writes you may make:
- `task_attachments.A2` The user adds attachments to the tasks the user sees, giving the URI of the file, and deletes them; adding or deleting one does not change the task's modified.

What the app does with a write:
- `task_attachments.T1` When an attachment is added, the app sets _id to one more than the largest _id the table has ever held (`1` for the first attachment), so an _id is not used again after its row is deleted, sets remoteId to a new uuid and fills content_type `''` when the insert leaves it out.

## tasksorg.task_list_metadata (stored)
The manual order of the tasks of one tag or of the My Tasks or Today list: which list, and the order as a tree of task uuids. The ported app keeps this table empty and read-only: only the manual-order list screen writes it, and that needs the setting `p_manual_sort`, which is off on a fresh install and is not in the state (Out of scope).

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the row |
| `remoteId` | text | app | `0`; not used |
| `tag_uuid` | text | app | the tag (`remoteId` in tasksorg.tagdata) whose list this orders; `0` when it orders a built-in list |
| `filter` | text | app | the built-in list it orders: `all` (My Tasks) or `today`; `''` when it orders a tag. `filter` is an SQL keyword |
| `task_ids` | text | app | the order as a JSON array: the first element is the root's id `"-1"`, then each task as its `remoteId` text, or as an array whose first element is the task's `remoteId` followed by its indented tasks in the same form. Used when the setting to sort manually is on |

Writes you may make: none (you may only read this table).

## tasksorg.google_task_accounts (stored)
One Google Tasks account on the phone: the account name, its sync error and state, and whether the drawer folds its lists.

| column | type | set by | what it holds |
|---|---|---|---|
| `gta_id` | bigint | app | the account |
| `gta_account` | text | app | the Google account name (an email address); tasksorg.google_task_lists rows name the account by it |
| `gta_error` | text | app | the last sync error; `''` none |
| `gta_etag` | text | app | the sync state of the account's lists |
| `gta_collapsed` | bigint | user | 1 when the drawer folds the account's lists |

Writes you may make:
- `google_task_accounts.A2` The user changes gta_collapsed.
- `google_task_accounts.A3` The user signs out of accounts by deleting them; nothing is sent to Google.

What the app does with a write:
- `google_task_accounts.T1` When an account is deleted, the app removes its tasksorg.google_task_lists rows. For each list it also removes the tasks of the list's tasksorg.google_tasks rows that are not deleted, with their tasksorg.alarms, tasksorg.geofences, tasksorg.tags, tasksorg.google_tasks, tasksorg.caldav_tasks and tasksorg.notification rows. These rows are removed from the tables, not marked deleted, and the tasks' comments and attachments stay, because the app looks for them through the task rows it has already removed (a bug of the app, followed).

## tasksorg.google_task_lists (stored)
One Google Tasks list: its account, its id on Google, its title, its sync state, its color and icon.

| column | type | set by | what it holds |
|---|---|---|---|
| `gtl_id` | bigint | app | the list |
| `gtl_account` | text | app | the account (`gta_account` in tasksorg.google_task_accounts) |
| `gtl_remote_id` | text | app | the list's id on Google; tasksorg.google_tasks rows name the list by it |
| `gtl_title` | text | app | the list's title |
| `gtl_remote_order` | bigint | app | the list's position on Google |
| `gtl_last_sync` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the list was last synced |
| `gtl_color` | bigint | user | the color as a 32-bit ARGB integer; `0` or NULL no color. Kept only on the phone |
| `gtl_icon` | bigint | user | the index of the icon; `-1` the default list icon. Kept only on the phone |

Writes you may make:
- `google_task_lists.A2` The user changes gtl_color and gtl_icon.

## tasksorg.google_tasks (stored)
One task's place in a Google Tasks list: the task, the list, its parent and position there, and its sync state.

| column | type | set by | what it holds |
|---|---|---|---|
| `gt_id` | bigint | app | the row; a new row takes the next number |
| `gt_task` | bigint | user | the task (`_id` in tasksorg.tasks) |
| `gt_remote_id` | text | app | the task's id on Google; `''` until it is synced |
| `gt_list_id` | text | user | the list (`gtl_remote_id` in tasksorg.google_task_lists) |
| `gt_parent` | bigint | user | the parent task (`_id` in tasksorg.tasks) in this list; `0` top level. Google Tasks has one level of subtasks |
| `gt_remote_parent` | text | app | the parent's id on Google, from sync |
| `gt_moved` | bigint | app | 1 when the row was moved on the phone and the move is not yet synced |
| `gt_order` | bigint | user | the position among the rows of the same list and parent, from 0; the app keeps them consecutive |
| `gt_remote_order` | bigint | app | the position on Google, from sync |
| `gt_last_sync` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the row was last synced |
| `gt_deleted` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the task was taken out of this list; `0` it is in it. A later move of the task, or of its parent, out of a Google Tasks list into another list writes the time of that move here again (`google_tasks.T2`, `caldav_tasks.T2`) |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `gt_deleted` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `google_tasks.A2` The user puts a task the user sees into a list of tasksorg.google_task_lists by adding a row (gt_task, gt_list_id, and gt_parent for a subtask), changes gt_parent and gt_order, and takes tasks out of lists by deleting their rows.
- `google_tasks.A3` A gt_parent the user writes is `0` or a task, other than the row's own, that has a row in the same list with gt_parent `0` and has no subtasks itself if the row's task has subtasks.

What the app does with a write:
- `google_tasks.T1` When a row is added for a task that already has a row in that list that is not deleted, the app does not add it.
- `google_tasks.T2` When any other row is added, the app sets gt_remote_id `''`, gt_remote_parent NULL, gt_remote_order, gt_last_sync and gt_deleted `0`, gt_parent `0` when the insert leaves it out, gt_moved `1` when gt_parent is not 0 and else `0`, and gt_order: `0`, moving the rows of the same list and parent down by one, when `google_tasks_add_to_top` is `true` (the default), else one more than the largest gt_order of those rows (`0` when there are none). When gt_parent is 0 it also moves the task, in this order. First it sets parent `0` and parent_uuid NULL on the task. Then it deletes the task's old rows, also those that were already deleted, whose deleted time becomes now again. When the task was in a Google Tasks list (it had a tasksorg.google_tasks row that was not deleted), it sets gt_deleted to now on all of the task's other rows in tasksorg.google_tasks and on all the rows whose gt_parent is the task. When it was in a CalDAV list instead (it had a tasksorg.caldav_tasks row that was not deleted), it sets cd_deleted to now on all the tasksorg.caldav_tasks rows of the task and of its subtasks (tasks.parent, at any depth). When it was in no list, it deletes no rows. Then it takes the task's subtasks along into the new list as rows with gt_parent the task. When the task was in a Google Tasks list, these are the tasks of the rows whose gt_parent was the task there and that were not deleted before this move, with their gt_order. Otherwise they are all its subtasks (tasks.parent, at any depth), which it first gives parent `0` and parent_uuid NULL, with gt_order 0, 1, 2 … in breadth-first order: first the task's direct subtasks by ascending _id, then their subtasks in that order, and so on. Last it sets the task's modified to now cut to the whole second; the subtasks keep their modified (`tasks.T3`).
- `google_tasks.T3` When gt_order or gt_parent of a row changes, the app moves the other rows of the list so the orders stay consecutive: under the same parent, rows between the old and the new position move up or down by one; moved to another parent, the old parent's rows after the old position move up by one and the new parent's rows at or after the new position move down by one. It sets gt_moved to 1 and the task's modified to now.
- `google_tasks.T4` When a row is deleted (gt_deleted from 0 to a time) and its task then has no row that is not deleted in tasksorg.google_tasks or tasksorg.caldav_tasks (the task leaves its list for no list), the app also deletes the rows whose gt_parent is the task and makes those tasks subtasks of the task (parent the task's `_id`, parent_uuid its remoteId), without changing their modified (`tasks.T3`). It also sets the task's modified to now cut to the whole second.

Checked at COMMIT:
- `across.S1` A task has at most one row that is not deleted in tasksorg.google_tasks and tasksorg.caldav_tasks together.
- `across.S2` A task that has a row in tasksorg.google_tasks that is not deleted has parent 0 in tasksorg.tasks.

## tasksorg.caldav_accounts (stored)
One CalDAV or EteSync account on the phone: its uuid, name, server and user, its secrets, its sync error, whether the server repeats tasks, and whether the drawer folds its lists.

| column | type | set by | what it holds |
|---|---|---|---|
| `cda_id` | bigint | app | the account |
| `cda_uuid` | text | app | the account's uuid; tasksorg.caldav_lists rows name the account by it |
| `cda_name` | text | app | the account's name |
| `cda_url` | text | app | the server address |
| `cda_username` | text | app | the user name on the server |
| `cda_error` | text | app | the last sync error; `''` none |
| `cda_repeat` | bigint | app | 1 when the server repeats repeating tasks, so that completing one on the phone does not move it to its next date |
| `cda_account_type` | bigint | app | `0` CalDAV, `1` EteSync |
| `cda_collapsed` | bigint | user | 1 when the drawer folds the account's lists |

Writes you may make:
- `caldav_accounts.A2` The user changes cda_collapsed.
- `caldav_accounts.A3` The user removes accounts by deleting them; nothing is sent to the server.

What the app does with a write:
- `caldav_accounts.T1` When an account is deleted, the app removes its tasksorg.caldav_lists rows. For each list it also removes the tasks of the list's tasksorg.caldav_tasks rows that are not deleted, with their tasksorg.alarms, tasksorg.geofences, tasksorg.tags, tasksorg.google_tasks, tasksorg.caldav_tasks and tasksorg.notification rows. These rows are removed from the tables, not marked deleted, and the tasks' comments and attachments stay, because the app looks for them through the task rows it has already removed (a bug of the app, followed).

## tasksorg.caldav_lists (stored)
One CalDAV or EteSync list: its account, uuid, name, color, server address, sync state and icon.

| column | type | set by | what it holds |
|---|---|---|---|
| `cdl_id` | bigint | app | the list |
| `cdl_account` | text | app | the account (`cda_uuid` in tasksorg.caldav_accounts) |
| `cdl_uuid` | text | app | the list's uuid; tasksorg.caldav_tasks rows name the list by it |
| `cdl_name` | text | app | the list's name |
| `cdl_color` | bigint | app | the list's color as a 32-bit ARGB integer, as on the server; `0` no color |
| `cdl_ctag` | text | app | the server's change tag of the list, from sync |
| `cdl_url` | text | app | the list's address on the server |
| `cdl_icon` | bigint | user | the index of the icon; `-1` the default list icon. Kept only on the phone |

Writes you may make:
- `caldav_lists.A2` The user changes cdl_icon.

## tasksorg.caldav_tasks (stored)
One task's place in a CalDAV or EteSync list: the task, the list, its object and ids on the server, its parent there and its sync state.

| column | type | set by | what it holds |
|---|---|---|---|
| `cd_id` | bigint | app | the row; a new row takes the next number |
| `cd_task` | bigint | user | the task (`_id` in tasksorg.tasks) |
| `cd_calendar` | text | user | the list (`cdl_uuid` in tasksorg.caldav_lists) |
| `cd_object` | text | app | the name of the task's object on the server: `cd_remote_id` followed by `.ics` |
| `cd_remote_id` | text | app | the task's UID on the server: a new uuid (as `tasks.remoteId`), kept when the task moves between CalDAV lists |
| `cd_etag` | text | app | the server's version tag of the object; NULL until synced |
| `cd_last_sync` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the row was last synced |
| `cd_deleted` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the task was taken out of this list; `0` it is in it. A later move of the task, or of a task it is a subtask of (at any depth), out of a CalDAV list into another list writes the time of that move here again (`google_tasks.T2`, `caldav_tasks.T2`) |
| `cd_vtodo` | text | app | the task's iCalendar VTODO as last synced; NULL until synced, kept when the task moves between CalDAV lists |
| `cd_remote_parent` | text | app | the parent's `cd_remote_id` in the same list; `''` or NULL top level. tasks.parent follows it |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `cd_deleted` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `caldav_tasks.A2` The user puts a task the user sees into a list of tasksorg.caldav_lists by adding a row (cd_task, cd_calendar), and takes tasks out of lists by deleting their rows.

What the app does with a write:
- `caldav_tasks.T1` When a row is added for a task that already has a row in that list that is not deleted, the app does not add it.
- `caldav_tasks.T2` When any other row is added, the app sets cd_last_sync and cd_deleted `0` and cd_etag NULL. When the task leaves another CalDAV list, the new row keeps the old row's cd_remote_id, cd_object and cd_vtodo, and has no cd_remote_parent (top level). Otherwise the app sets cd_remote_id to a new uuid, cd_object to cd_remote_id followed by `.ics` and cd_vtodo NULL. When the task was added in the same transaction with a parent that has a row in the new list (a new subtask), cd_remote_parent is that row's cd_remote_id, parent stays, and the app does not move the task. Otherwise it moves the task, in this order. First it sets the task's parent to 0 and parent_uuid to NULL. Then it deletes the old rows: when the task leaves another CalDAV list, cd_deleted to now on the other tasksorg.caldav_tasks rows of the task and of its subtasks (tasks.parent, at any depth); when it leaves a Google Tasks list, gt_deleted to now on all the task's tasksorg.google_tasks rows and all the rows whose gt_parent is it, also on those that were already deleted. Then it adds rows in the new list for the task's subtasks. When the task left another CalDAV list, these are its subtasks at any depth that had a row in tasksorg.caldav_tasks that was not deleted, each new row keeping its old row's cd_remote_id, cd_object, cd_vtodo and cd_remote_parent. When it left a Google Tasks list, they are the tasks of the rows whose gt_parent was it there and that were not deleted before this move. When it was in no list, they are its subtasks at any depth. Each new subtask row that does not keep an old one has cd_remote_parent set to the cd_remote_id of its parent's row in the new list. Last it sets tasks.parent of the list's tasks from their cd_remote_parent, without changing their modified (`tasks.T3`), and the task's modified to now cut to the whole second.
- `caldav_tasks.T3` When a row is deleted (cd_deleted from 0 to a time) and its task then has no row that is not deleted in tasksorg.caldav_tasks or tasksorg.google_tasks (the task leaves its list for no list), the app also deletes the rows of the task's subtasks (tasks.parent, at any depth). It sets parent_uuid of the task and of those subtasks to their parent's remoteId (NULL when parent is 0), so they stay subtasks in no list, without changing the subtasks' modified (`tasks.T3`), and sets the task's modified to now cut to the whole second.

Checked at COMMIT:
- `across.S1` A task has at most one row that is not deleted in tasksorg.google_tasks and tasksorg.caldav_tasks together.

## tasksorg.notification (stored)
One reminder notification now shown for a task: the task, when it fired, what kind it is and the place for a location reminder.

| column | type | set by | what it holds |
|---|---|---|---|
| `uid` | bigint | app | the row; a new row takes the next number |
| `task` | bigint | app | the task (`_id` in tasksorg.tasks); a task has one notification at most (the DB refuses a second; a new one replaces the old) |
| `timestamp` | bigint (the state schema's time (epoch ms; moment)) | app | when the reminder fired; the notification shows it. `timestamp` is an SQL type name |
| `type` | bigint | app | the kind: `0` due, `1` overdue, `2` random, `3` snoozed, `4` alarm, `5` arrived at the place, `6` left the place. The app adds a row on the phone when a reminder fires, and types 5 and 6 only when the phone crosses a place; the ported app neither fires reminders nor watches places (Out of scope), so it adds no rows of any type and only removes them (`tasks.T4`, `tasks.T6`, `tasks.T10`, `google_task_accounts.T1`, `caldav_accounts.T1`, `notification.A2`). `type` is an SQL keyword |
| `location` | bigint | app | the place (`place_id` in tasksorg.places) for types 5 and 6; NULL otherwise |

Writes you may make:
- `notification.A2` The user dismisses notifications by deleting their rows.

## tasksorg.notification_queue (stored)
One reminder the phone will fire: the task, the alarm it comes from, its kind and when. The app holds these in memory, rebuilds them after each save and arms the phone's alarm for the earliest; that scheduling is done on the phone and the ported app leaves it out (Out of scope), so it keeps this table empty and read-only.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row; a new row takes the next number |
| `task` | bigint | app | the task (`_id` in tasksorg.tasks) |
| `alarm` | bigint | app | the alarm (`_id` in tasksorg.alarms) for type 4; NULL for the task's own reminder |
| `type` | bigint | app | the kind: `0` due, `1` overdue, `2` random, `3` snoozed, `4` alarm. `type` is an SQL keyword |
| `time` | bigint (the state schema's time (epoch ms; moment)) | app | when it fires, before quiet hours move it; it may be in the past, and then it fires at once. Every time depends on now, and the time of a random reminder (type 2) is also chosen at random. `time` is an SQL type name |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `notification_queue.S1` A task has at most one row whose alarm is NULL.

## tasksorg.preferences (stored)
One setting of the app: its key and its value as text. The table is read-only and holds the settings of a fresh install, which the test harness resets the phone to; the app's settings are not in the state.

| column | type | set by | what it holds |
|---|---|---|---|
| `key` | text | app | the setting's name |
| `value` | text | app | the setting's value as text (numbers in decimal, booleans `true` or `false`), the default below |

Writes you may make: none (you may only read this table).

Keys (one row per key):

| key | value form | default | what it does |
|---|---|---|---|
| `p_def_imp` | `0`, `1`, `2` or `3` | `2` | the priority of a new task (`tasks.T1`) |
| `p_def_urg` | `0` none, `1` today, `2` tomorrow, `3` the day after tomorrow, `4` in a week, `5` in two weeks | `0` | the due date of a new task, at 12:00 of that day (`tasks.T1`) |
| `p_def_hide` | `0` not hidden, `1` the due day, `2` the day before, `3` the week before | `0` | the hide-until date of a new task, from its default due date (`tasks.T1`) |
| `p_def_reminders` | `0`, `2` (when due), `4` (when overdue) or `6` (both) | `6` | the reminder bits of a new task (`tasks.T1`) |
| `rmd_default_reminder_mode` | `0` ring once, `16` five times, `8` nonstop | `0` | added to the reminder bits of a new task (`tasks.T1`) |
| `notif_default_reminder` | hours: `0`, `1`, `24`, `168`, `336`, `730` or `1460` | `0` | the random reminder period of a new task (`tasks.T1`) |
| `p_def_location_reminders` | `0` neither, `1` arriving, `2` leaving, `3` both | `0` | arrival and departure of a new location reminder (`geofences.T1`) |
| `p_def_location_radius` | meters from 75 to 1000 | `250` | the radius of a new location reminder (`geofences.T1`) |
| `default_remote_list` | `3:<google_task_lists.gtl_id>` or `4:<caldav_lists.cdl_uuid>` | none | the list a new task goes into (`tasks.T12`); absent: no list |
| `google_tasks_add_to_top` | `true` or `false` | `true` | whether a task put into a Google Tasks list goes to the top (`google_tasks.T2`) |
| `reminder_time_new` | milliseconds after midnight | `64800000` | the time of day of the due and overdue reminders of a task whose due date has no time; used only by the reminder scheduling that the ported app leaves out (Out of scope) |
| `notif_enabled` | `true` or `false` | `true` | whether reminders are shown on the phone; the ported app shows none (Out of scope) |
| `enable_qhours` | `true` or `false` | `false` | whether reminders wait for the end of quiet hours; used only by the reminder scheduling that the ported app leaves out (Out of scope) |
| `notif_qstart_new` | milliseconds after midnight | `79200000` | when quiet hours start (as `enable_qhours`) |
| `notif_qend_new` | milliseconds after midnight | `36000000` | when quiet hours end (as `enable_qhours`) |