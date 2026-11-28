# Tasks.org state schema — smoke

## tasksorg.tasks · stored
One task: its number, title and importance, its due and start dates, and when it was added, last changed, completed and deleted.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | integer, key | app | the task's number, given by the app |
| `title` | text | user | the task's title |
| `importance` | integer | user | how important the task is: 0 high, 1 medium, 2 low, 3 none |
| `dueDate` | time (epoch ms; day or moment; day at 12:00; moment at :01; none 0) | user | when the task is due: a day, or a day and a time; 0 for none |
| `hideUntil` | time (epoch ms; day or moment; day at 00:00; moment at :01; none 0) | user | when the task starts: a day, or a day and a time; 0 for none |
| `created` | time (epoch ms; moment; none 0) | app | when the task was added |
| `modified` | time (epoch ms; moment; none 0) | app | when the task was last changed |
| `completed` | time (epoch ms; moment; none 0) | user | when the task was completed; 0 while it is open |
| `deleted` | time (epoch ms; moment; none 0) | app | when the task was deleted; 0 for a task that is not |

**Changes**
- `tasks.C1` Tasks are changed: their title, importance, due and start dates, and completion; a change records its time in modified. Tasks are not added or deleted in this test. — basis: `data/src/commonMain/kotlin/org/tasks/data/dao/TaskDao.kt#update`

**Rules**
- `tasks.R1` Importance is 0 to 3. — basis: `data/src/commonMain/kotlin/org/tasks/data/entity/Task.kt#importance`

**Access** the tasks that are not deleted.

## tasksorg.tagdata · stored
One tag: its number and uuid, name, color, icon, place in the drawer, the app's old order of its tasks, and its name as the app compares it.

| column | type | set by | what it holds |
|---|---|---|---|
| `_id` | integer, key | app | the tag's number, given by the app |
| `remoteId` | text | app | the tag's uuid, a decimal number the app makes |
| `name` | text | user | the tag's name |
| `color` | integer | user | the tag's color as a signed 32-bit ARGB number; 0 for none, which a new tag has |
| `tagOrdering` | json | app | the app's old order of the tag's tasks; '[]' for a new tag |
| `td_icon` | text | user | the tag's icon name; NULL for the default icon |
| `td_order` | integer | user | the tag's place in the drawer, smaller first; -1 for none, which a new tag has |
| `normalized_name` | text | app | the name in lower case without spaces at its ends, as the app compares names |

**Changes**
- `tagdata.C1` Tags are added, renamed and deleted; renaming a tag renames it on its tasks, and deleting one takes it off its tasks.

**Rules**
- `tagdata.R1` Two tags do not have the same name, ignoring case and spaces at the ends.

**Access** every tag that has a name.

## App code

## Out of scope
- syncing tags with an account's server: this test reaches no server
