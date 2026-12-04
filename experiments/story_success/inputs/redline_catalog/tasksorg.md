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
- `tasksorg_new_remote_id()`: returns a new random id as decimal text: a random non-negative 63-bit integer, drawn again until it is at least 100000000. Called by tasks.T1, tagdata.T1, userActivity.T1, task_attachments.T1, task_list_metadata.T1, accounts.T1, lists.T1 and places.T1.
- `tasksorg_create_due_date(setting, custom_date)`: returns a due date (epoch ms) for a due-date setting, in the time zone: 0 → 0; 1 → the transaction time; 2 → plus 24 hours; 3 → plus 48 hours; 4 → plus 168 hours; 5 → plus 336 hours; 6 → the transaction time with its local month one higher and the same local day of the month and time, a day the next month lacks running over into the month after (31 January gives 3 March, or 2 March in a leap year); 7 and 8 → custom_date. When the result is above 0 its milliseconds are dropped; for setting 8 its seconds become 1 (a due time), otherwise it is moved to 12:00:00 of the local day it falls on (a date only). A result of 0 or below is returned as it is; any other setting is an error. Called by tasks.T1 with the setting `p_def_urg` and custom_date 0.
- `tasksorg_create_hide_until(setting, due_date, custom_date)`: returns a hide-until time (epoch ms) for a hide-until setting, in the time zone: 0 → 0; 1 and 6 → due_date; 2 → due_date minus 24 hours; 3 → due_date minus 168 hours; 4 and 5 → custom_date. A result of 0 or below is returned as it is (so 2 and 3 with due_date 0 give a negative value). Otherwise its milliseconds are dropped; for settings 5 and 6 its seconds become 1, otherwise it is moved to 00:00:00 of the local day it falls on. Any other setting is an error. Called by tasks.T1 with the setting `p_def_hide`, the new task's `dueDate` and custom_date 0.
- `tasksorg_next_due_date(due_date, completed, recurrence)`: returns the next due date (epoch ms) of a repeating task, or −1 when there is none, in the time zone. The rule is recurrence with every `BYDAY=;` and every `FROM=…` part (and the `;` before it) removed, read as an RFC 2445 RRULE; `BYDAY` is ignored unless `FREQ=WEEKLY`; the date counts from completion when recurrence contains `FROM=COMPLETION`. The start is the transaction time when due_date is 0, else completed (counting from completion) or due_date, taking due_date's hour, minute and second when due_date has a due time and the frequency is not hourly or minutely. Then: `HOURLY` / `MINUTELY` → start plus interval hours / minutes, with a due time; `WEEKLY` with `BYDAY` counting from completion → start plus (interval − 1) weeks, then forward to the first listed weekday after that day's weekday (else the first listed weekday, in Sunday-first order), keeping a due time when due_date has one; `MONTHLY` when the start is on the last day of its month (for February, day 28 or later) → the last day of the month interval months later, keeping a due time when due_date has one; otherwise the occurrences of the rule from the start (a date-time when due_date has a due time, else a date), skipping one equal to the start and taking, within ten tries, the first whose due date is later than the start, or −1 when the rule runs out. A date occurrence becomes 12:00 of that local day, date only. A date-time occurrence's date and time fields are read as UTC to give an instant, which then gets the start's local hour and minute on the local day it falls on, with a due time; so when the start's time is earlier than the zone's offset from UTC (before 08:00 in winter, 07:00 in summer) the result lands one local day early (a bug the port follows: a daily repeat with interval 1 still gives the next day, because the early result equals the start and is passed over, while weekly, monthly and every-second-day repeats come out a day early). A rule that cannot be parsed gives −1. Due times and dates are built as by `tasksorg_create_due_date` with setting 8 or 7. Called by tasks.T3.
- `tasksorg_reminder_time(alarm_id)`: returns the moment (epoch ms) at which the reminder of tasksorg.alarms with `_id` alarm_id first rings, in the time zone, or NULL when there is no such reminder or its `type` is `arrive` or `leave` (those ring by place, not by time). The date is the task's `hideUntil` for `start` and `dueDate` for `due`, read from tasksorg.tasks; a date with a time counts as that moment, and a date only (as each column's type says) counts as the `reminder_time` hour (setting of tasksorg.preferences, else 18) at minute 0 of that local day. The result is that date plus `offset_minutes` × 60000. Its later rings, when `repeat_count` is above 0, are that result plus 1, 2, … `repeat_count` times `repeat_minutes` × 60000. It reads state and writes none. Called by the user's statements that read reminders with their times (listing a task's reminders, checking how far ahead they are); no rule calls it.

# The tables
## tasksorg.tasks (stored)
One task: its title, notes and priority, its due date and hide-until (start) date, when it was created, changed, completed and deleted, its repeat rule, its reminder settings and last reminder, its timer, its list, its parent task and its place, and the columns the app kept for Astrid.com sync. A lookup of tasks from outside the app (another app, an assistant, a widget or a shortcut) shows only the open tasks, those whose `completed` is 0 and `deleted` is 0: a search by words in the title or notes, a filtered list and a shortcut's find step alike. It shows completed tasks only when the request asks for them: by completion status or completion date, or by naming a completed task to read or reopen it. An older add-on or widget that reads tasks with no filter chosen gets the open tasks in every list and in the inbox (`list` NULL), not only the inbox or the `default_list`.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | user, app | the task's local id; a new task gets the next number (tasks.T1). An id given when adding is dropped |
| `title` | text | user, app | the task's title; `''` when the adder gives none, and a task whose title is NULL or `''` is deleted at COMMIT (tasks.T7). A statement's title is stored as given; the port does not parse it. The app parses the title typed in its quick-add bar and the subject of a text shared to it (the shared text becomes `notes`) before it adds the task, and an agent adding a task as those screens do applies the same parsing: `#tag` and `@context` words (`#(two words)` with parentheses) are cut out and each links the task to the tag of that name (a tasksorg.metadata `tags-tag` row; an existing tag whose name matches ignoring case is reused, a deleted one too, else a tag is added); a priority marker is cut out and sets `importance`: `!`, `!1`, `bang`, `priority 1`, `low priority` 2; `!!`, `!2`, `bang bang`, `priority 2`, `high priority` 1; `!0`, `priority 0`, `lowest priority`, `least priority` 3; `!!!` and other markers 0 (a priority word typed with a capital letter, such as `High priority`, also gives 0: the app compares the words case-sensitively, a bug the port follows); these marker words are the parser's markup and do not name the levels of `importance`: the parser's `high priority` gives 1 (medium) and `low priority` gives 2, a quirk of the app that the port follows, and it applies only when an agent adds a task through quick-add parsing, not to a request to change a task's priority; when the task has no `dueDate` yet, day names, `today`, `tomorrow`, month-day dates (`oct 23`, with an optional year), `MM/DD` (`10/23`), times (`9am`, `5:30 pm`, `17:00`, `5 o'clock`, `at 5`; a time already past today moves to the next day, or 12 hours on when no am/pm is given) and day-part words (`breakfast` and `morning` 8, `brunch` 10, `lunch` and `noon` 12, `afternoon` 15, `dinner` and `supper` 18, `evening` and `night` 19, `midnight` 0) set `dueDate` (a date only at 12:00, or with a time a moment at:01) and stay in the title unless written in parentheses; when it has no `recurrence` yet, `daily`, `everyday`, `weekly`, `monthly`, `yearly` and `every N days`, `weeks`, `months` or `years` (N a number, `one` to `twelve`, or `other` for 2; also `every morning`, `every monday`) set `recurrence` to `FREQ=…;INTERVAL=N` and stay in the title. The trimmed rest is the title |
| `importance` | bigint | user, app | priority, with the levels as the user names them: 0 high (!!!), 1 medium (!!), 2 low (!), 3 none; a request to set a task's priority to high, medium, low or none means 0, 1, 2 or 3. The app's screens produce 0 to 3. Any integer is accepted: the list shows a larger value as 3, and the app's edit screen fails to open a task whose value is above 5 or below 0 (a bug the port follows). A new task without one gets the setting `p_def_imp` (else 2). The app has no separate flag: a task flagged from another app or a shortcut is given 0 |
| `dueDate` | bigint (the state schema's time (epoch ms; day or moment; none 0; day at 12:00; moment at :01)) | user, app | when the task is due. A value whose seconds and milliseconds are both 0 is a date only (the day it falls on); any other value has a due time. The app's own date pickers store a date at 12:00:00.000 and a due time with seconds 1. A new task without one gets `tasksorg_create_due_date(p_def_urg, 0)`; the repeat trigger moves it. A task is overdue when its `completed` is 0, its `dueDate` is above 0, and the time has passed its due time, or, for a date only, the end of that day in the time zone. Reminders of type `due` in tasksorg.alarms count from it (tasks.T15 removes them when it is cleared) |
| `hideUntil` | bigint (the state schema's time (epoch ms; day or moment; none 0; day at 00:00; moment at :01)) | user, app | the task's start date: the task is hidden from lists until this time; 0 never hidden (no start date). Reminders of type `start` in tasksorg.alarms count from it when it is above 0 (tasks.T16 removes them when it is cleared). A new task without one gets `tasksorg_create_hide_until(p_def_hide, dueDate, 0)` (can be negative when the setting counts back from a due date of 0); the repeat trigger shifts it with the due date |
| `created` | bigint (the state schema's time (epoch ms; moment)) | user, app | when the task was added; the transaction time unless the adder gives it |
| `modified` | bigint (the state schema's time (epoch ms; moment)) | user, app | when the task was last changed in a significant way: always the transaction time on add (even when given), and set by tasks.T2 |
| `completed` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when the task was completed; 0 not completed. Writing a value above 0 completes the task (tasks.T3–T5); the repeat trigger sets it back to 0. Writing 0 reopens the task and the subtasks below it that were completed at the same time (tasks.T18) |
| `deleted` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when the task was deleted; 0 not deleted. The app's screens delete a task by setting this (the row and its metadata stay) and undelete it by setting 0 (tasks.A2), which also undeletes the subtasks below it that were deleted at the same time (tasks.T19); a deleted task gets no reminders |
| `details` | text | user, app | cached detail text drawn by the list screen; NULL means not cached. The app sets it to NULL on every significant change (tasks.T2); the list fills it, with `detailsDate`, for the shown tasks whose cache is stale whenever a list is shown, which the port does not do |
| `detailsDate` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when `details` was cached; 0 on add. The exported `org.tasks.FLUSH_DETAILS` broadcast sets it to 0 on every task (an update of `detailsDate` alone, which leaves `details`) |
| `flags` | bigint | user, app | deprecated bit flags (2 repeat after completion, 4 read-only, 8 public), no longer read; 0 on add |
| `is_public` | bigint | user, app | Astrid.com: shared publicly; 0 on add |
| `is_readonly` | bigint | user, app | Astrid.com: the task belongs to someone else and is read-only; 0 on add. Reminders are scheduled at start-up only for tasks with 0 here |
| `notes` | text | user, app | the task's notes; `''` on add |
| `estimatedSeconds` | bigint | user, app | estimated time, in seconds; 0 on add |
| `elapsedSeconds` | bigint | user, app | time spent, in seconds; 0 on add; the app adds the running timer to it when the timer stops (tasks.T5) |
| `timerStart` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when the running timer started; 0 no timer running. The app sets it to 0 when it stops the timer |
| `postponeCount` | bigint | user, app | how many times the task was postponed; 0 on add |
| `notificationFlags` | bigint | user, app | reminder bits: 2 remind at the due date, 4 remind while overdue, 8 ring until dismissed, 16 ring five times (8 and 16 are exclusive). A new task without it gets `p_def_reminders` (else 6) bitwise-or `rmd_default_reminder_mode` (else 0) |
| `notifications` | bigint | user, app | period of random reminders, in milliseconds; 0 none. A new task without it gets 3600000 × `notif_default_reminder` (else 0) |
| `lastNotified` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when the last reminder was shown; 0 never. The app writes it back when it shows a reminder or alarm on the phone, which the port does not do (Out of scope) |
| `socialReminder` | text | user, app | the kind of the last reminder: `unseen`, `private`, `no_faces` or `faces`; `unseen` on add; the app writes `unseen` when it shows a reminder on the phone, which the port does not do (Out of scope) |
| `snoozeTime` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | the task is snoozed until this time and reminds then; 0 not snoozed |
| `recurrence` | text | user, app | the repeat rule, an iCalendar RRULE without the `RRULE:` prefix (e.g. `FREQ=WEEKLY;INTERVAL=1;BYDAY=MO,WE`), with `;FROM=COMPLETION` when the next date counts from the completion date instead of the due date; `''` does not repeat (on add). The app reads it with every `BYDAY=;` and every `FROM=…` part removed |
| `repeatUntil` | bigint (the state schema's time (epoch ms; day or moment; none 0; day at 12:00; moment at :01)) | user, app | the task stops repeating once its next due date would be at or after this; 0 no end ("forever"). The repeat screen stores it as `dueDate` is stored: a date only at 12:00:00.000 of the day, or a day and time with seconds 1. So a date-only end on day D stops the repeat when the next due date is a date only on D or a time from 12:00 on D |
| `calendarUri` | text | user, app | the uri of the task's event in the phone's calendar; `''` none (on add). The calendar events themselves are out of scope |
| `classification` | text | user, app | Astrid.com classification; `''` on add |
| `remoteId` | text | user, app | the task's uuid: decimal text of a positive integer; the adder may give it, else (also when given as `''` or `'0'`) the app gives a new one from `tasksorg_new_remote_id()`. Tag links (tasksorg.metadata value3), comments and attachments point to the task by it. Unique: the DB rejects a second task with the same value |
| `userId` | text | user, app | who the task is assigned to: `'0'` the phone's user (on add); other values are Astrid.com users. Reminders are scheduled and shown only for `'0'` |
| `user` | text | user, app | deprecated Astrid.com user JSON; `''` on add. `user` is an SQL reserved word |
| `creatorId` | text | user, app | Astrid.com id of who created the task; `'0'` on add |
| `lastSync` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | deprecated last sync time; 0 on add |
| `pushedAt` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | Astrid.com: when last pushed; 0 on add |
| `attachments_pushed_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | Astrid.com; 0 on add |
| `activities_pushed_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | Astrid.com; 0 on add |
| `historyFetch` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | Astrid.com: when the history was fetched; 0 on add |
| `historyHasMore` | bigint | user, app | Astrid.com: whether more history exists; 0 on add |
| `list` | text | user, app | the list the task is in: the `uuid` of a list in tasksorg.lists (across.S1); NULL in no list, the phone's inbox, kept only on the phone and never synced (every task the base app holds). The inbox is in no account: an agenda that shows accounts shows it as the phone's own group. A task added with no `list` and no `parent` gets the `default_list` setting (tasks.T8). A sync app does not add tasks to the inbox; another app that wants a new task in the inbox while `default_list` is set adds the task and then changes its `list` to NULL (tasks.A2). A subtask always has its parent's list (tasks.T9, tasks.T10, tasks.S2). Its list's account in tasksorg.accounts tells which account and sync service the task belongs to |
| `parent` | bigint | user | the task this one is a subtask of: the `_id` of another task in tasksorg.tasks; NULL a top-level task (every task the base app holds). Not itself or one of its own subtasks (tasks.S1). Completing, deleting and moving a task to another list carries its subtasks along (tasks.T10–T13), and reopening or undeleting it brings back the subtasks that were completed or deleted with it (tasks.T18, tasks.T19). It is separate from the indent of a manual order in tasksorg.task_list_metadata, which the app does not change with it |
| `place` | text | user, app | the saved place where the task is to be done: the `uid` of a place in tasksorg.places (across.S2); NULL none (every task the base app holds). A task has at most one place; its location reminders (`arrive`, `leave` in tasksorg.alarms) are for this place, and clearing it removes them (tasks.T17). The app clears it when the place is deleted (places.T2) |

Writes you may make:
- `tasks.A2` The user adds tasks, changes every column but `_id`, and deletes tasks. Deleting a task removes its row and its rows in tasksorg.metadata (tasks.T6); its comments, attachments and tasksorg.task_list_metadata rows stay. The app's screens do these writes as follows. Deleting from the list or the edit screen first stops a running timer (an update of `elapsedSeconds` and `timerStart` as tasks.T5 computes them, not significant by tasks.T2) and then writes `deleted` the transaction time, leaving the row and its metadata (tasks.T2 clears `details` and sets `modified`); undeleting writes `deleted` 0. Purging one task (the list menu, after the same timer stop) and the manage-old-tasks action "purge deleted tasks" (every task whose `deleted` is above 0) remove the rows. The manage-old-tasks action "delete completed tasks" writes `deleted` the transaction time on every task whose `completed` is above 0 and leaves `modified` and `details` (a statement doing it also writes `modified` with its stored value, and tasks.T2 still clears `details`). Duplicating a task (the list menu) adds a task with every column of the original but `_id` and `remoteId` (new ones), with `created` and `modified` the transaction time, `completed` 0, `deleted` 0 and `calendarUri` `''`, and adds a copy of each of the original's rows in tasksorg.metadata with `task` the new `_id` (a `gtasks` copy with `value` `''`); the copied tag links keep the original's `remoteId` in `value3`, so the copy does not appear in the tag's list and the original appears there twice (a bug the port follows).
- `tasks.A3` The writes of tasks.A2 do not reach into the content of the tasks of a list whose `access` in tasksorg.lists is `read_only`: the user does not add a task whose `list` is such a list or whose `parent` is a task in one; does not change the `title`, `notes`, `dueDate`, `hideUntil`, `importance`, `recurrence`, `repeatUntil`, `completed`, `deleted`, `list` (moving it out included), `parent` or `place` of a task that is in such a list, and does not remove its row; and does not give a task such a list or a `parent` that is in one. These are the only writes it refuses: the user still changes the other columns of a task in such a list, among them its phone-only reminder and timer columns `notifications`, `notificationFlags`, `snoozeTime`, `lastNotified`, `socialReminder`, `timerStart` and `elapsedSeconds`, and the user's own rows on the task (its tag links and other apps' details in tasksorg.metadata, its reminders in tasksorg.alarms) are not covered. The user reads `access` to know which lists take tasks. A sync app that brings in the server's changes to the tasks of such a list changes the list's `access` (lists.A2) before those writes and sets it back after them, in the same transaction.

What the app does with a write:
- `tasks.T1` When a task is added, the app gives `_id` the next number: one more than the largest `_id` tasksorg.tasks has ever held (the id of a deleted task is not used again); an `_id` the adder gives is dropped. It fills what the adder does not give (a column given as NULL counts as not given): `remoteId` from `tasksorg_new_remote_id()` (also when given as `''` or `'0'`); `created` the transaction time; `importance` the setting `p_def_imp` of tasksorg.preferences read as an integer (else 2); `dueDate` `tasksorg_create_due_date(p_def_urg (else 0), 0)`; `hideUntil` `tasksorg_create_hide_until(p_def_hide (else 0), the new dueDate, 0)`; `notifications` 3600000 × `notif_default_reminder` (else 0); `notificationFlags` `p_def_reminders` (else 6) bitwise-or `rmd_default_reminder_mode` (else 0); `title` `''`, `completed` 0, `deleted` 0, `calendarUri` `''`, `recurrence` `''`, `repeatUntil` 0, `lastNotified` 0, `socialReminder` `'unseen'`, `snoozeTime` 0, `estimatedSeconds` 0, `elapsedSeconds` 0, `postponeCount` 0, `notes` `''`, `flags` 0, `timerStart` 0, `details` NULL, `detailsDate` 0, `is_public` 0, `is_readonly` 0, `classification` `''`, `historyFetch` 0, `historyHasMore` 0, `lastSync` 0, `userId` `'0'`, `creatorId` `'0'`, `user` `''`, `pushedAt` 0, `attachments_pushed_at` 0, `activities_pushed_at` 0. It sets `modified` to the transaction time even when given. A preference that is missing or not an integer counts as its default.
- `tasks.T2` When an update of a task is significant, the app sets `details` to NULL and sets `modified` to the transaction time unless the update writes `modified`. The columns counted are those whose value the update changes: a column written with the value it already has does not count, as in the app's screens, which read the task before they save it, and an update that changes no column is not significant. An update is significant unless the columns it changes are one of: `detailsDate` with at most one other column; `lastNotified` alone; `snoozeTime` alone; `timerStart` with at most one other column (the timer's start, and its stop, which changes `timerStart` and `elapsedSeconds`); or exactly `lastNotified` and `socialReminder` (the write-back of a shown reminder).
- `tasks.T3` When a write sets `completed` above 0 — an add; an update that changes `completed` to a value above 0 and is significant by tasks.T2 (so an update that changes only `completed` and `detailsDate` does not count, as in the app); or an update that writes only `completed`, with the value above 0 it already has (how the port carries the exported `org.tasks.TASK_COMPLETED` broadcast, whose receivers act on the stored task) — on a task whose `recurrence`, with every `BYDAY=;` and every `FROM=…` part (and the `;` before it) removed, is not empty, the app computes next = `tasksorg_next_due_date(dueDate, completed, recurrence)`. When next is −1, or `repeatUntil` is above 0 and next is at or after `repeatUntil`, the task stays completed. Otherwise the app makes the task repeat: `completed` 0, `dueDate` next, `hideUntil` plus (next − the old `dueDate`) when `hideUntil` and the old `dueDate` are both above 0, `details` NULL and `modified` the transaction time.
- `tasks.T4` When tasks.T3 moves a task's `dueDate` from old (the transaction time when old is 0) to next and next is later than old, and the task has rows in tasksorg.metadata with `key` `'alarm'`, the app moves those alarms by next − old. The moved times are each such row's `value` read as an integer plus next − old (duplicates counted once). For each moved time the app keeps one of the task's `'alarm'` rows that already is that moved alarm (`value` the moved time as decimal text, `value2` `'1'`, `deleted` 0, `value3` to `value7` NULL): the first it reads, which is the one with the smallest `_id` (it reads the rows without an order, and SQLite returns them by `_id`). It deletes every other `'alarm'` row of the task, a second row that is the same moved alarm too, and for each moved time without such a row it adds a row of tasksorg.metadata with `task` the task's `_id`, `key` `'alarm'`, `value` the moved time as decimal text, `value2` `'1'`, `deleted` 0 and `created` the transaction time. The port moves alarms only here; an `org.tasks.TASK_REPEATED` broadcast sent from outside the app is not carried.
- `tasks.T5` When a write sets `completed` above 0 (one of the writes tasks.T3 names) on a task whose `timerStart` is above 0, the app stops the timer: `elapsedSeconds` plus the whole seconds from `timerStart` to the transaction time (rounded down), `timerStart` 0, `details` NULL and `modified` the transaction time. It does this also when tasks.T3 made the task repeat.
- `tasks.T6` When a task's row is deleted, the app deletes every row of tasksorg.metadata whose `task` is the task's `_id`.
- `tasks.T7` At COMMIT, once for each task whose rows in tasksorg.tasks changed, when the task's `title` is NULL or `''`, the app deletes the task (and so its rows in tasksorg.metadata, by tasks.T6). The app does this when a list is next shown and at start-up; the port does it at COMMIT.
- `tasks.T8` When a task is added with no `list` (or `list` NULL) and no `parent`, the app sets `list` to the value of the `default_list` setting in tasksorg.preferences when that setting exists; otherwise `list` stays NULL (the inbox).
- `tasks.T9` When a write sets a task's `parent` to a task (on add, or a change of `parent`), the app sets the task's `list` to that parent's `list`.
- `tasks.T10` When a task's `list` changes, the app sets `list` to the new value on every task whose `parent` is the task's `_id` (and so, by this rule, on their subtasks in turn).
- `tasks.T11` When a write sets `completed` above 0 on a task (one of the writes tasks.T3 names) and tasks.T3 does not make the task repeat, the app sets `completed` to the same time on every task whose `parent` is the task's `_id` and whose `completed` and `deleted` are 0 (and so, by this rule, on their open subtasks in turn). When tasks.T3 makes the task repeat, the app sets `completed` to 0 on every task below it in the tree (its subtasks, theirs, and so on) whose `completed` is above 0, so the next occurrence starts with its steps open.
- `tasks.T12` When a task's `deleted` goes from 0 to a time, the app sets `deleted` to the same time on every task whose `parent` is the task's `_id` and whose `deleted` is 0 (and so, by this rule, on their subtasks in turn).
- `tasks.T13` When a task's row is deleted, the app deletes the rows of every task whose `parent` is the task's `_id` (and so their subtasks, their rows in tasksorg.metadata by tasks.T6, and their reminders in tasksorg.alarms by tasks.T14).
- `tasks.T14` When a task's row is deleted, the app deletes every row of tasksorg.alarms whose `task` is the task's `_id`.
- `tasks.T15` When a task's `dueDate` changes from above 0 to 0 or below, the app deletes the task's rows in tasksorg.alarms whose `type` is `due`.
- `tasks.T16` When a task's `hideUntil` changes from above 0 to 0 or below, the app deletes the task's rows in tasksorg.alarms whose `type` is `start`.
- `tasks.T17` When a task's `place` changes from a place to NULL, the app deletes the task's rows in tasksorg.alarms whose `type` is `arrive` or `leave`.
- `tasks.T18` When a write changes a task's `completed` from a time to 0, other than tasks.T3 making the task repeat, the app sets `completed` to 0 on every task below it in the tree (its subtasks, theirs, and so on) whose `completed` is that same time, so reopening a task also reopens the steps that tasks.T11 completed with it; subtasks completed at other times stay completed.
- `tasks.T19` When a task's `deleted` goes from a time to 0, the app sets `deleted` to 0 on every task below it in the tree (its subtasks, theirs, and so on) whose `deleted` is that same time, so undeleting a task also undeletes the subtasks that tasks.T12 deleted with it; subtasks deleted earlier on their own stay deleted.

Checked at COMMIT:
- `tasks.S1` A task's `parent`, when not NULL, is the `_id` of a task in tasksorg.tasks other than itself, and following `parent` from a task never leads back to that task.
- `tasks.S2` A task with a `parent` has the same `list` as its parent (both NULL counts as the same).
- `tasks.S3` A task whose `deleted` is 0 does not have a parent whose `deleted` is above 0.
- `across.S1` A task's `list` in tasksorg.tasks, when not NULL, is the `uuid` of a list in tasksorg.lists, and a task whose `deleted` is 0 is not in a list whose `deleted` is above 0.
- `across.S2` A task's `place` in tasksorg.tasks, when not NULL, is the `uid` of a place in tasksorg.places.
- `across.S4` Each reminder in tasksorg.alarms is on a task in tasksorg.tasks (its `task` is that task's `_id`); the task of a `due` reminder has `dueDate` above 0, the task of a `start` reminder has `hideUntil` above 0, and the task of an `arrive` or `leave` reminder has a `place`.

## tasksorg.metadata (stored)
One piece of data attached to a task, of a kind named by its key: a tag link, an alarm at a set time, a note, Google Tasks data, or extra details another app stored on the task.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | user, app | the row's id; a new row gets the next number (metadata.T1). An id given when adding is dropped |
| `task` | bigint | user, app | the task it belongs to; links to tasksorg.tasks `_id`. The app does not check that the task exists; deleting the task's row deletes this row (tasks.T6), while deleting the task by writing its `deleted` leaves it |
| `key` | text | user, app | the kind of row: `tags-tag` the task is in a tag; `alarm` an alarm; `note` a note; `gtasks` Google Tasks data (written by the out-of-scope sync); `subtasks`, `file`, `opencrx` rows of older versions and plug-ins, no longer written. Another app keeps its own extra details on a task in rows under a key of its own (any other text, best its package name such as `com.example.app`), in `value` to `value7` as it chooses; the app reads and writes nothing in them and deletes them with the task's row (tasks.T6). An `alarm` row is a reminder at a set time; reminders relative to the start or due date and location reminders are in tasksorg.alarms |
| `value` | text | user, app | for `tags-tag` the tag's name (kept equal to tasksorg.tagdata `name` by tagdata.T2); for `alarm` when the alarm rings, epoch ms as decimal text (0 off); for `note` the note body; for `gtasks` the Google task id |
| `value2` | text | user, app | for `tags-tag` the tag's `remoteId` in tasksorg.tagdata; for `alarm` its kind, `1` single or `2` repeating (the app adds only `1`); for `note` the note's title line; for `gtasks` the Google list id |
| `value3` | text | user | for `tags-tag` the task's `remoteId` in tasksorg.tasks (lists find a tag's tasks through it); for `note` a thumbnail url; for `gtasks` the parent task's `_id` |
| `value4` | text | user | for `note` the external provider; for `gtasks` the indent |
| `value5` | text | user | for `note` the external id; for `gtasks` the order |
| `value6` | text | user | for `note` a comment picture; for `gtasks` the Google order |
| `value7` | text | user | for `gtasks` the last sync time |
| `created` | bigint (the state schema's time (epoch ms; moment)) | user, app | when the row was added; NULL when the adder does not give it (rows the app adds carry the transaction time) |
| `deleted` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when the row was removed while kept; 0 live (on add). The app's screens remove a tag link by setting this; lists and tag views read only rows with 0 |

Writes you may make:
- `metadata.A2` The user adds rows, changes every column but `_id`, and deletes rows; deleting removes the row.

What the app does with a write:
- `metadata.T1` When a row is added, the app gives `_id` the next number: one more than the largest `_id` tasksorg.metadata has ever held (the id of a deleted row is not used again); an `_id` the adder gives is dropped. When the adder does not give `deleted` (or gives it as NULL), the app sets it to 0. The other columns the adder does not give stay NULL.
- `metadata.T2` When a `tags-tag` row whose `deleted` is 0 is added for a task (`task`) and tag (`value2`) that already have a `tags-tag` row whose `deleted` is 0, the app does not add it.
- `metadata.T3` When a `tags-tag` row is added, the app fills `value` with the `name` of the tag in tasksorg.tagdata whose `remoteId` is `value2`, and `value3` with the `remoteId` of the task in tasksorg.tasks whose `_id` is `task`, each when the adder does not give it (or gives NULL).

## tasksorg.tagdata (stored)
One tag, a label on tasks that the app shows with its tasks on a screen of their own; a tag is not one of the lists of tasksorg.lists, which are what a task's list means: its name, description and picture, its color and icon, its flags, when it was deleted, and the columns the app kept for Astrid.com sharing.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the tag's local id |
| `remoteId` | text | app | the tag's uuid, a new `tasksorg_new_remote_id()` on add; tag links (tasksorg.metadata `value2`), comments and manual orders point to the tag by it |
| `name` | text | user | the tag's name, shown as the title of the screen of the tag's tasks; `''` when not given. Two tags may have the same name: neither the DB nor the app stops it. The tag settings screen trims the typed name and replaces it by the spelling of an existing tag whose name matches ignoring case (a deleted tag too), and then saves, so a new tag can get the name of an existing tag and a rename can give a tag another's name. Quick-add and the edit screen link a task to a tag by name: they reuse the first tag whose name matches by `LIKE` (ignoring case for ASCII letters, a deleted tag too, so the link can point at a tag the lists hide, a bug the port follows) and add a tag only when none matches |
| `tagDescription` | text | user | the tag's description; `''` on add |
| `picture` | text | user | the tag's picture: JSON with `path` (an unpushed local picture) or the picture urls by size; `''` none (on add) |
| `flags` | bigint | user | bits: 2 silent (no notifications of the tag's activity), 4 emergent (deprecated), 8 a featured list (hidden from the tag list); 0 on add |
| `isFolder` | bigint | app | whether the tag is a folder (set only by the out-of-scope Astrid.com sync); 0 on add. Tag lists leave out folders |
| `deleted` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the tag was deleted; 0 not deleted (on add) |
| `completed` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | unused completion time; 0 on add |
| `created` | bigint (the state schema's time (epoch ms; moment)) | app | not set by the app: NULL |
| `modified` | bigint (the state schema's time (epoch ms; moment)) | app | not set by the app: NULL |
| `userId` | text | app | Astrid.com owner; `'0'` the phone's user (on add) |
| `user` | text | app | deprecated Astrid.com owner JSON; `''` on add. `user` is an SQL reserved word |
| `members` | text | app | deprecated Astrid.com member JSON; `''` on add |
| `memberCount` | bigint | app | number of Astrid.com members; 0 on add (the screen writes 0) |
| `isTeam` | bigint | app | Astrid.com: the user is in the tag's team; 1 on add |
| `isUnread` | bigint | app | Astrid.com: unread activity; 0 on add |
| `thumb` | text | app | Astrid.com thumbnail; `''` on add |
| `lastActivityDate` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com; 0 on add |
| `taskCount` | bigint | app | Astrid.com task count; 0 on add |
| `tagOrdering` | text | app | deprecated manual order (a JSON tree of local task ids); `'[]'` on add. Read only when the tag has no row in tasksorg.task_list_metadata |
| `pushedAt` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com; 0 on add |
| `tasks_pushed_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com; 0 on add |
| `metadata_pushed_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com; 0 on add |
| `activities_pushed_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com; 0 on add |
| `historyFetch` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com; 0 on add |
| `historyHasMore` | bigint | app | Astrid.com; 0 on add |
| `lastAutosync` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com; 0 on add |
| `color` | text | user | the tag's color, `#` and six hexadecimal digits of red, green and blue (`#d32f2f`; either case); NULL no color (every tag the base app holds, and a tag added without one) |
| `icon` | text | user | the tag's icon, the name of a Material Symbols icon (`label`, `shopping_cart`, `work`); NULL no icon, shown as the default tag icon (every tag the base app holds, and a tag added without one) |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `deleted` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `tagdata.A2` The user adds tags, changes their `name`, `tagDescription`, `picture` and `flags`, and deletes them.
- `tagdata.A3` The user gives `color` and `icon` when adding a tag, and sets, changes and clears (to NULL) the `color` and `icon` of tags.

What the app does with a write:
- `tagdata.T1` When a tag is added, the app gives `_id` the next number: one more than the largest `_id` tasksorg.tagdata has ever held. It sets `remoteId` from `tasksorg_new_remote_id()` and fills what the adder does not give (a column given as NULL counts as not given): `name` `''`, `tagDescription` `''`, `picture` `''`, `flags` 0; and sets `isFolder` 0, `deleted` 0, `completed` 0, `userId` `'0'`, `user` `''`, `members` `''`, `memberCount` 0, `isTeam` 1, `isUnread` 0, `thumb` `''`, `lastActivityDate` 0, `taskCount` 0, `tagOrdering` `'[]'`, `pushedAt` 0, `tasks_pushed_at` 0, `metadata_pushed_at` 0, `activities_pushed_at` 0, `historyFetch` 0, `historyHasMore` 0, `lastAutosync` 0; `created` and `modified` stay NULL.
- `tagdata.T2` When a tag's `name` is written (on add or change), the app writes the new name into `value` of every row of tasksorg.metadata whose `key` is `'tags-tag'` and `value2` is the tag's `remoteId`.
- `tagdata.T3` When a tag's `deleted` goes from 0 to a time, the app sets `deleted` to the transaction time on every row of tasksorg.metadata whose `key` is `'tags-tag'` and `value2` is the tag's `remoteId`, also on rows already marked deleted.

Checked at COMMIT:
- `tagdata.S1` A tag's `color`, when not NULL, is `#` followed by six hexadecimal digits.

## tasksorg.store (stored)
One object that is not a task, of a kind named by its type: a saved custom filter or a Google Tasks list.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | user, app | the row's id; an id given when adding is dropped (store.T1) |
| `type` | text | user | the kind of object: `filter` a saved custom filter; `gtasks-list` a Google Tasks list (written by the out-of-scope sync); `update-message`, `opencrx-creator`, `opencrx-contacts` kinds of older versions and plug-ins |
| `item` | text | user | for `filter` the filter's name (shown in the filter list, sorted by it); for `gtasks-list` the Google list id |
| `value` | text | user | for `filter` the filter's SQL over tasksorg.tasks (the joins and `WHERE` clause appended to a task query), which may hold the app's date placeholders such as `NOW()`, `EOD()`, `NOONT()`, replaced by times when the filter is used; for `gtasks-list` the list name |
| `value2` | text | user | for `filter` the values given to a task added in the filter, serialized by the app (`''` none); for `gtasks-list` the list order |
| `value3` | text | user | for `filter` the serialized criteria the filter was built from, one per line, each line five fields separated by a vertical bar: the criterion id, its value, its text, its type and its SQL; for `gtasks-list` the last sync time |
| `value4` | text | user | unused by the kinds in scope |
| `value5` | text | user | unused by the kinds in scope |

Writes you may make:
- `store.A2` The user adds rows, changes every column but `_id`, and deletes rows; deleting removes the row.

What the app does with a write:
- `store.T1` When a row is added, the app gives `_id` the next number: one more than the largest `_id` tasksorg.store has ever held (the id of a deleted row is not used again); an `_id` the adder gives is dropped.

## tasksorg.userActivity (stored)
One comment: on a task or on a tag, its text and picture, who wrote it and when.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | user, app | the comment's id; an id given when adding is dropped (userActivity.T1) |
| `remoteId` | text | user, app | the comment's uuid; the adder may give it, else (also when given as `''` or `'0'`) a new `tasksorg_new_remote_id()` |
| `pushedAt` | bigint (the state schema's time (epoch ms; moment)) | user | Astrid.com: when last pushed; NULL on add |
| `user_uuid` | text | user, app | who wrote it: `'0'` the phone's user (on add) |
| `action` | text | user, app | `task_comment` a comment on a task, `tag_comment` a comment on a tag; `''` on add. A task shows only its `task_comment` rows |
| `message` | text | user, app | the comment text; `''` on add (the screen stores `' '` for a picture-only comment) |
| `picture` | text | user, app | JSON of the comment's picture (`name`, `type`, `path` of a local file, or urls by size); `''` none (on add) |
| `target_id` | text | user, app | the `remoteId` of the task (in tasksorg.tasks) or tag (in tasksorg.tagdata) commented on; `'0'` on add |
| `target_name` | text | user, app | the task's title or tag's name when the comment was written; `''` on add |
| `created_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when it was written; the transaction time unless the adder gives it. Comments are listed newest first by it |
| `deleted_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when it was removed while kept; 0 live (on add); lists show only rows with 0 |

Writes you may make:
- `userActivity.A2` The user adds comments, changes every column but `_id`, and deletes them; deleting removes the row.

What the app does with a write:
- `userActivity.T1` When a comment is added, the app gives `_id` the next number: one more than the largest `_id` tasksorg.userActivity has ever held (the id of a deleted comment is not used again); an `_id` the adder gives is dropped. It fills what the adder does not give (a column given as NULL counts as not given): `remoteId` from `tasksorg_new_remote_id()` (also when given as `''` or `'0'`), `created_at` the transaction time, `user_uuid` `'0'`, `action` `''`, `message` `''`, `picture` `''`, `target_id` `'0'`, `target_name` `''`, `deleted_at` 0; `pushedAt` stays NULL.

## tasksorg.task_attachments (stored)
One file attached to a task: its name, type and size, where it is on the phone or on the web, and when it was added and removed.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the attachment's id |
| `remoteId` | text | app | the attachment's uuid, a new `tasksorg_new_remote_id()` on add |
| `pushedAt` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com: when last pushed; 0 on add |
| `user_id` | text | app | who added it: `'0'` the phone's user |
| `task_id` | text | user | the `remoteId` of the task in tasksorg.tasks it is attached to; `'0'` when not given |
| `name` | text | user | the file name shown; `''` when not given. Given only on add |
| `url` | text | user | where the file can be downloaded; `''` none (an attachment the screens add has none). Given only on add |
| `path` | text | user | the file's path on the phone; `''` none (not downloaded). The app's edit screen clears it when the local file is gone, which the port does not do |
| `size` | bigint | user | the file size in bytes; 0 when not given (the screens give none). Given only on add |
| `content_type` | text | user | the MIME type (`audio/…`, `image/…`, `application/pdf`, Office types, `application/octet-stream` for other files); `''` when not given. The screen sets it when the user picks how to open an unknown file |
| `created_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when it was added |
| `deleted_at` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when it was removed; 0 live |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `deleted_at` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `task_attachments.A2` The user adds attachments (giving `task_id` and any of `name`, `url`, `path`, `size` and `content_type`), changes their `path` and `content_type`, and deletes them.

What the app does with a write:
- `task_attachments.T1` When an attachment is added, the app gives `_id` the next number: one more than the largest `_id` tasksorg.task_attachments has ever held. It sets `remoteId` from `tasksorg_new_remote_id()`, `user_id` `'0'`, `created_at` the transaction time, `deleted_at` 0, `pushedAt` 0, and fills what the adder does not give (a column given as NULL counts as not given): `task_id` `'0'`, `name` `''`, `url` `''`, `path` `''`, `size` 0, `content_type` `''`.

## tasksorg.task_list_metadata (stored)
The manual order of one list: which tag or built-in filter it is for and the tree of its tasks in the order the user dragged them.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint | app | the row's id |
| `remoteId` | text | app | the row's uuid, a new `tasksorg_new_remote_id()` on add |
| `pushedAt` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | Astrid.com: when last pushed; 0 on add |
| `tag_uuid` | text | user | the `remoteId` of the tag in tasksorg.tagdata whose order this is; `'0'` when the row is for a built-in filter |
| `filter` | text | user | the built-in filter whose order this is: `all` (the inbox) or `today`; `''` when the row is for a tag. The app finds a list's row by `tag_uuid` or `filter` equal to the tag's `remoteId` or the filter name |
| `task_ids` | text | user | the order tree as a JSON array: the first element is the parent's id (`"-1"` for the root), each further element a task `remoteId` (a leaf) or an array of the same shape (a task with subtasks); `'[]'` empty (on add). The app keeps the tree from its screens, and the port applies none of this on writes: when the inbox, Today or a tag's list is first shown the app adds the list's row (`task_ids` from the saved order, `[]` on a fresh install); whenever a list is shown in manual order (on by default) it puts the list's tasks missing from the tree at the top, drops ids that are not in the list and saves the tree; and its manual-order lists add a new task to the tree and drop a deleted one |
| `sort` | text | app | sort setting (`auto`, `manual`, `due`, `created`, `completed`, `updated`, `title`); unused, `''` on add |
| `settings` | text | app | settings hash; unused, `'{}'` on add |
| `child_tags` | text | app | child tags of a folder; unused, `'[]'` on add |
| `is_collapsed` | bigint | app | whether a folder is collapsed; unused, 0 on add |

Writes you may make:
- `task_list_metadata.A2` The user adds rows with `tag_uuid` or `filter`, and changes `task_ids` (dragging or indenting tasks in a manual-order list). The user does not delete rows: the app never does.

What the app does with a write:
- `task_list_metadata.T1` When a row is added, the app gives `_id` the next number: one more than the largest `_id` tasksorg.task_list_metadata has ever held. It sets `remoteId` from `tasksorg_new_remote_id()`, `pushedAt` 0, `sort` `''`, `settings` `'{}'`, `child_tags` `'[]'`, `is_collapsed` 0, and fills what the adder does not give (a column given as NULL counts as not given): `tag_uuid` `'0'`, `filter` `''`, `task_ids` `'[]'`.

## tasksorg.preferences (stored)
One app setting that changes what the app writes or when it reminds: its key and its value as the app stores it.

| column | type | set by | what it holds |
|---|---|---|---|
| `key` | text | user | the setting's name (one of the Keys below) |
| `value` | text | user | the setting's value as the app stores it: an integer setting as decimal text, an on/off setting as `true` or `false` |

Writes you may make:
- `preferences.A2` The user adds, changes and deletes the settings listed in Keys; a deleted setting counts as its default.

Checked at COMMIT:
- `across.S5` The `default_list` setting in tasksorg.preferences, when present, is the `uuid` of a list in tasksorg.lists whose `deleted` is 0 and whose `access` is not `read_only`.

Keys (one row per key):

| key | value form | default | what it does |
|---|---|---|---|
| `p_def_urg` | decimal text: 0 none, 1 today, 2 tomorrow, 3 day after tomorrow, 4 next week, 5 in two weeks, 6 next month, 7 and 8 none (the screen offers 0–5) | `0` | the due date of a task added without one: `tasksorg_create_due_date(this, 0)` (tasks.T1) |
| `p_def_imp` | decimal text 0–3 | `2` | the importance of a task added without one (tasks.T1) |
| `p_def_hide` | decimal text: 0 not hidden, 1 until the due date, 2 until a day before, 3 until a week before, 4 and 5 none, 6 until the due time (the screen offers 0–3) | `0` | the hide-until of a task added without one: `tasksorg_create_hide_until(this, dueDate, 0)` (tasks.T1) |
| `p_def_reminders` | decimal text of reminder bits: 0, 2 at due date, 4 when overdue, 6 both | `6` | the reminder bits of a task added without them (tasks.T1) |
| `rmd_default_reminder_mode` | decimal text: 0 ring once, 16 ring five times, 8 ring until dismissed | none | added to the reminder bits of a task added without them; missing counts as 0 (tasks.T1) |
| `notif_default_reminder` | decimal text, hours: 0 none, 1, 24, 168, 336, 730, 1460 | `0` | the random reminder period (× 3600000 ms) of a task added without one (tasks.T1) |
| `notif_enabled` | `true` or `false` | none | when `false` no reminder or alarm is shown; missing counts as `true`. Only the phone's reminders read it, and the port shows none (Out of scope) |
| `notif_qstart` | decimal text hour 0–23, or `''` off | `22` | start of quiet hours (inclusive): reminders other than due-date reminders and alarms make no sound or vibration then, and a due-date reminder of a task due today is moved out of them. Only the phone's reminders read it (Out of scope) |
| `notif_qend` | decimal text hour 0–23, or `''` off | `10` | end of quiet hours (not inclusive). Only the phone's reminders read it (Out of scope) |
| `reminder_time` | decimal text hour 0–23 | `18` | the hour of the due-date reminder of a task whose due date has no time, which the phone's reminders read (Out of scope). `tasksorg_reminder_time` reads it too: a `start` or `due` reminder of tasksorg.alarms on a date-only start or due date counts from this hour of that day, so changing it changes the times that function gives for those reminders |
| `default_list` | the `uuid` of a list in tasksorg.lists that is not deleted and not `read_only` (across.S5) | none | the list a task added with no `list` and no `parent` goes to (tasks.T8); missing means the inbox (`list` NULL). The app deletes it when that list is deleted or becomes `read_only` (lists.T3) |

## tasksorg.accounts (stored)
One account that holds lists: its name, the sync service it belongs to, and the server address.

| column | type | set by | what it holds |
|---|---|---|---|
| `uuid` | text (the state schema's text, key) | app | the account's id, a new `tasksorg_new_remote_id()` on add (accounts.T1) |
| `name` | text | user | the account's name as shown, such as the e-mail address or `Work`; `''` when not given |
| `type` | text | user | the sync service: `local` (kept only on the phone, no sync), `google_tasks`, `caldav`, `etebase`, `microsoft_todo`, or `opentasks` (synced by another app such as DAVx5 through OpenTasks). Given on add and not changed (accounts.A2); `local` when not given |
| `url` | text | user | the server address for `caldav` and `etebase` accounts; NULL for the others and when not given |

Writes you may make:
- `accounts.A2` The user adds accounts (giving `name`, `type` and `url`), changes their `name` and `url`, and deletes them; deleting removes the row. `type` is not changed after add.

What the app does with a write:
- `accounts.T1` When an account is added, the app sets `uuid` from `tasksorg_new_remote_id()` and fills what the adder does not give (a column given as NULL counts as not given): `name` `''`, `type` `'local'`.
- `accounts.T2` When an account's row is deleted, the app sets `deleted` to the transaction time on every list in tasksorg.lists whose `account` is the account's `uuid` and whose `deleted` is 0 (and so lists.T2 and lists.T3 act on them).

Checked at COMMIT:
- `accounts.S1` An account's `type` is one of `local`, `google_tasks`, `caldav`, `etebase`, `microsoft_todo`, `opentasks`.
- `across.S3` A list in tasksorg.lists whose `deleted` is 0 has as `account` the `uuid` of an account in tasksorg.accounts.

## tasksorg.lists (stored)
One list of tasks in an account: its account, name, color and icon, whether the user may change its tasks, and when it was deleted.

| column | type | set by | what it holds |
|---|---|---|---|
| `uuid` | text (the state schema's text, key) | app | the list's id, a new `tasksorg_new_remote_id()` on add (lists.T1); tasks point to it by `list` in tasksorg.tasks |
| `account` | text | user | the account it belongs to: the `uuid` of an account in tasksorg.accounts (across.S3). Given on add and not changed (lists.A2) |
| `name` | text | user | the list's name as shown; `''` when not given |
| `color` | text | user | the list's color, `#` and six hexadecimal digits (`#1e88e5`; either case); NULL no color |
| `icon` | text | user | the list's icon, the name of a Material Symbols icon; NULL the default list icon |
| `access` | text | user | what the user may do with the list's tasks: `owner` the user's own list, `read_write` a list shared with the user who may change its tasks, `read_only` a list shared with the user who may only read its tasks' content, while the user's own reminders, timer, tags and other apps' details on those tasks stay the user's to change (tasks.A3). `owner` when not given. The sync app of the account writes it from the server |
| `deleted` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the list was deleted; 0 not deleted (on add) |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `deleted` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `lists.A2` The user adds lists (giving `account` and any of `name`, `color`, `icon` and `access`), changes their `name`, `color`, `icon` and `access`, and deletes them. `account` is not changed after add.

What the app does with a write:
- `lists.T1` When a list is added, the app sets `uuid` from `tasksorg_new_remote_id()` and `deleted` 0, and fills what the adder does not give (a column given as NULL counts as not given): `name` `''`, `access` `'owner'`.
- `lists.T2` When a list's `deleted` goes from 0 to a time, the app sets `deleted` to that time on every task in tasksorg.tasks whose `list` is the list's `uuid` and whose `deleted` is 0.
- `lists.T3` When a list's `deleted` goes from 0 to a time or its `access` changes to `read_only`, the app deletes the `default_list` row of tasksorg.preferences when its `value` is the list's `uuid`.

Checked at COMMIT:
- `lists.S1` A list's `color`, when not NULL, is `#` followed by six hexadecimal digits.
- `lists.S2` A list's `access` is one of `owner`, `read_write`, `read_only`.
- `across.S1` A task's `list` in tasksorg.tasks, when not NULL, is the `uuid` of a list in tasksorg.lists, and a task whose `deleted` is 0 is not in a list whose `deleted` is above 0.
- `across.S3` A list in tasksorg.lists whose `deleted` is 0 has as `account` the `uuid` of an account in tasksorg.accounts.
- `across.S5` The `default_list` setting in tasksorg.preferences, when present, is the `uuid` of a list in tasksorg.lists whose `deleted` is 0 and whose `access` is not `read_only`.

## tasksorg.places (stored)
One saved place: its name and address, where it is, and how near counts as being there.

| column | type | set by | what it holds |
|---|---|---|---|
| `uid` | text (the state schema's text, key) | app | the place's id, a new `tasksorg_new_remote_id()` on add (places.T1); tasks point to it by `place` in tasksorg.tasks |
| `name` | text | user | the place's name, such as `Hardware store on 5th`; `''` when not given |
| `address` | text | user | the place's street address; NULL when not known |
| `latitude` | double precision | user | degrees north, −90 to 90 |
| `longitude` | double precision | user | degrees east, −180 to 180 |
| `radius` | bigint | user | how near counts as arriving or leaving, in meters; 250 when not given |

Writes you may make:
- `places.A2` The user adds places (giving `latitude` and `longitude` and any of `name`, `address` and `radius`), changes their `name`, `address`, `latitude`, `longitude` and `radius`, and deletes them; deleting removes the row.

What the app does with a write:
- `places.T1` When a place is added, the app sets `uid` from `tasksorg_new_remote_id()` and fills what the adder does not give (a column given as NULL counts as not given): `name` `''`, `radius` 250.
- `places.T2` When a place's row is deleted, the app sets `place` to NULL on every task in tasksorg.tasks whose `place` is the place's `uid` (and so tasks.T17 removes their location reminders).

Checked at COMMIT:
- `places.S1` A place's `latitude` is from −90 to 90, its `longitude` from −180 to 180, and its `radius` above 0.
- `across.S2` A task's `place` in tasksorg.tasks, when not NULL, is the `uid` of a place in tasksorg.places.

## tasksorg.alarms (stored)
One reminder on a task that counts from the task's start or due date or from arriving at or leaving the task's place: its task, its kind, how far from the date it rings, and how it repeats. Reminders at a set time are the `alarm` rows of tasksorg.metadata; the random reminder, the snooze and the at-due and overdue reminders are the `notifications`, `snoozeTime` and `notificationFlags` columns of tasksorg.tasks.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | bigint (the state schema's integer, key) | app | the reminder's id; a new reminder gets the next number (alarms.T1) |
| `task` | bigint | user | the task it is on: the `_id` of a task in tasksorg.tasks (across.S4). Given on add and not changed (alarms.A2) |
| `type` | text | user | the kind: `start` counts from the task's `hideUntil` (its start date); `due` counts from the task's `dueDate`; `arrive` rings on arriving at the task's `place`; `leave` rings on leaving it. A `start` or `due` reminder moves with its date and is removed when the date is cleared (tasks.T15, tasks.T16); an `arrive` or `leave` reminder follows the task's place and is removed when the place is cleared (tasks.T17) |
| `offset_minutes` | bigint | user | for `start` and `due`, how far from the date it rings, in minutes: negative before (−30 is half an hour before), 0 at it, positive after. For a date-only start or due date the date counts as the `reminder_time` hour of that day (setting of tasksorg.preferences, else 18:00). NULL for `arrive` and `leave`. `tasksorg_reminder_time(_id)` gives the moment it first rings |
| `repeat_count` | bigint | user | how many more times it rings after the first; 0 it does not repeat (when not given) |
| `repeat_minutes` | bigint | user | minutes between repeats; 0 when `repeat_count` is 0 (when not given) |

Writes you may make:
- `alarms.A2` The user adds reminders (giving `task`, `type` and, for `start` and `due`, `offset_minutes`, and any of `repeat_count` and `repeat_minutes`), changes their `type`, `offset_minutes`, `repeat_count` and `repeat_minutes`, and deletes them; deleting removes the row. `task` is not changed after add.

What the app does with a write:
- `alarms.T1` When a reminder is added, the app gives `_id` the next number: one more than the largest `_id` tasksorg.alarms has ever held; an `_id` the adder gives is dropped. It fills what the adder does not give (a column given as NULL counts as not given): `repeat_count` 0, `repeat_minutes` 0.

Checked at COMMIT:
- `alarms.S1` A reminder's `type` is one of `start`, `due`, `arrive`, `leave`; `offset_minutes` is not NULL for `start` and `due` and is NULL for `arrive` and `leave`; `repeat_count` is 0 or more; `repeat_minutes` is above 0 when `repeat_count` is above 0 and is 0 when `repeat_count` is 0.
- `across.S4` Each reminder in tasksorg.alarms is on a task in tasksorg.tasks (its `task` is that task's `_id`); the task of a `due` reminder has `dueDate` above 0, the task of a `start` reminder has `hideUntil` above 0, and the task of an `arrive` or `leave` reminder has a `place`.