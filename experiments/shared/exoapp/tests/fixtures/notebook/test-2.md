# Notebook state schema — test-2

**Time zone** UTC

## notebook.folders · stored
One folder of notes: its number, its name and the token the app keeps for sharing it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the folder's number, given by the app |
| `name` | text | user | the folder's name |
| `share_token` | text | app | a token the app makes for the folder |

**Access**
- `folders.A1` The user's folders; share_token is hidden.
- `folders.A2` The user adds, renames and deletes them.

**Triggers**
- `folders.T1` When a folder is deleted, the app deletes its notes.

**State constraints**
- `folders.S1` Two folders of a user do not have the same name.

## notebook.notes · stored
One note: its number, title and short name, when it is due, whether and when it was done, when it was added, its folder, and whether it is locked or in the trash.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the note's number, given by the app |
| `title` | text | user | the note's title |
| `slug` | text | app | a short name the app makes from the title with note_slug(title), and makes again when the title changes |
| `due` | time (epoch ms; day or moment; day at 12:00; moment at :01; none 0) | user | when the note is due: a day, or a day and a time; 0 for none, which a new note has |
| `done` | bool | user | 1 once the note is done; a new note is 0 |
| `done_at` | time (epoch ms; moment; none 0) | app | when the note was done; 0 while it is open |
| `created` | time (epoch ms; moment; none 0) | app | when the note was added |
| `folder` | integer | user | the note's folder; links to notebook.folders |
| `locked` | bool | app | 1 when the app has locked the note |
| `trashed` | bool | user | 1 once the note is put in the trash; a new note is 0 |

**Access**
- `notes.A1` The user's notes that are not in the trash.
- `notes.A2` The user adds notes, and changes and deletes the notes that are not locked; a note's folder is one of the user's folders in notebook.folders. — basis: `src/notes.py#add_note`

**Triggers**
- `notes.T1` When a note is marked done (done from 0 to 1), the app stamps done_at. — basis: `src/notes.py#mark_done`
- `notes.T2` When a note is opened again (done from 1 to 0), the app clears done_at. — basis: `src/notes.py#reopen`
- `notes.T3` When a note is deleted, the app stops its timer in notebook.timer.

**State constraints**
- `notes.S1` A note has a title. — basis: `src/notes.py#validate`

## notebook.settings · stored
One setting of the app: its key and its value as text.

| column | type | set by | what it holds |
|---|---|---|---|
| `key` | text, key | app | the setting's name |
| `value` | text | user | the setting's value as text, in its key's form below |

**Access**
- `settings.A1` Every setting.
- `settings.A2` The user changes a setting's value and adds a folder's sort order; settings are not deleted.

**Keys**
| key | value form | default | what it does |
|---|---|---|---|
| `sort` | `title` or `due` | `due` | the order the notes are listed in |
| `show_done` | `true` or `false` | `true` | whether done notes are listed |
| `folder_<folders.id>_sort` | `title` or `due` | none | the order one folder's notes are listed in |

## notebook.timer · runtime
The timer running on a note now, if any: the note, when it rings and when it started.

| column | type | set by | what it holds |
|---|---|---|---|
| `note` | integer | user | the note the timer runs on; links to notebook.notes |
| `ends_at` | time (ISO 8601 text in UTC; moment) | user | when the timer rings |
| `started` | time (ISO 8601 text in UTC; moment) | app | when the timer was started |

**Access**
- `timer.A1` The user's own timer.
- `timer.A2` The user starts (adds) and stops (deletes) it.

**Triggers**
- `timer.T1` When a timer is started, the app stops the one running and stamps started.

**State constraints**
- `timer.S1` A timer rings after it started.

## notebook.screen · runtime, ui
What the screen shows now: the open tab and the note in view.

| column | type | set by | what it holds |
|---|---|---|---|
| `tab` | text | user | the open tab: `notes`, `folders` or `settings` |
| `note` | integer | user | the note in view; NULL when none; links to notebook.notes |

**Access**
- `screen.A1` The user's own screen.
- `screen.A2` The user changes the tab and the note in view.

## notebook.outbox · stored
One note to send by mail: the note, the address, and whether it was sent.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the message's number, given by the app |
| `note` | integer | user | the note to send; links to notebook.notes |
| `to` | text | user | the address to send it to; `to` is an SQL reserved word |
| `status` | text | app | `queued` for a new row, then `sent` or `failed` |
| `reason` | text | app | why sending failed; NULL otherwise |

**Access**
- `outbox.A1` The user's own messages.
- `outbox.A2` The user adds them.

## State constraints across tables
- `across.S1` A timer in notebook.timer runs on a note of notebook.notes that is not done.

## App code
- `note_slug(title)` · sql: a note's short name, made from its title; the trigger that fills notebook.notes' slug calls it
- `send_note` · server: follows new rows of notebook.outbox, mails the note to the address, and writes status and reason back to the row
- `timer_alarm` · device: follows notebook.timer; rings when ends_at passes and deletes the row

## Skills
- `due_count(day)`: counts the user's open notes due on a day. Saved from "how many notes are due tomorrow?", where tomorrow became day.

## Out of scope
- sharing a folder: the app keeps a share token but does not share folders yet
