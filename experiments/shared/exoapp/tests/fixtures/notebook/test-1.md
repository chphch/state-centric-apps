# Notebook state schema — test-1

## notebook.folders · stored
One folder of notes: its number, its name and the token the app keeps for sharing it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the folder's number, given by the app |
| `name` | text | user | the folder's name |
| `share_token` | text | app | a token the app makes for the folder |

**Changes**
- `folders.C1` Folders are added, renamed and deleted; deleting a folder deletes its notes and their timer.

**Rules**
- `folders.R1` Two folders do not have the same name.

**Access** every folder of the user; the share token is hidden.

## notebook.notes · stored
One note: its number, title and short name, when it is due, whether and when it was done, when it was added, its folder, and whether it is locked or in the trash.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the note's number, given by the app |
| `title` | text | user | the note's title |
| `slug` | text | app | a short name the app makes from the title, in lower case with dashes, and makes again when the title changes |
| `due` | time (epoch ms; day or moment; day at 12:00; moment at :01; none 0) | user | when the note is due: a day, or a day and a time; 0 for none, which a new note has |
| `done` | bool | user | 1 once the note is done; a new note is 0 |
| `done_at` | time (epoch ms; moment; none 0) | app | when the note was done; 0 while it is open |
| `created` | time (epoch ms; moment; none 0) | app | when the note was added |
| `folder` | integer | user | the note's folder; links to notebook.folders |
| `locked` | bool | app | 1 when the app has locked the note |
| `trashed` | bool | user | 1 once the note is put in the trash; a new note is 0 |

**Changes**
- `notes.C1` Notes are added, changed and deleted; a new note is open. — basis: `src/notes.py#add_note`
- `notes.C2` Marking a note done (done from 0 to 1) stamps done_at; opening it again (done to 0) clears done_at. — basis: `src/notes.py#mark_done`; `src/notes.py#reopen`
- `notes.C3` Deleting a note stops its timer.

**Rules**
- `notes.R1` A note has a title. — basis: `src/notes.py#validate`
- `notes.R2` A note's folder is one of the user's folders.

**Access** the user's notes that are not in the trash; a locked note cannot be changed or deleted.

## notebook.settings · stored
One setting of the app: its key and its value as text.

| column | type | set by | what it holds |
|---|---|---|---|
| `key` | text, key | app | the setting's name |
| `value` | text | user | the setting's value as text, in its key's form below |

**Changes**
- `settings.C1` A setting's value is changed; settings are not added or deleted.

**Access** every setting.

**Keys**
| key | value form | default | what it does |
|---|---|---|---|
| `sort` | `title` or `due` | `due` | the order the notes are listed in |
| `show_done` | `true` or `false` | `true` | whether done notes are listed |

## notebook.timer · runtime
The timer running on a note now, if any: the note, when it rings and when it started.

| column | type | set by | what it holds |
|---|---|---|---|
| `note` | integer | user | the note the timer runs on; links to notebook.notes |
| `ends_at` | time (ISO 8601 text in UTC; moment) | user | when the timer rings |
| `started` | time (ISO 8601 text in UTC; moment) | app | when the timer was started |

**Changes**
- `timer.C1` A timer is started (added) and stopped (deleted); starting one stops the one running.

**Rules**
- `timer.R1` A timer rings in the future.

**Access** the user's own timer.

## App code
- `notebook_code.py`: the functions the app's SQL calls
- `note_slug`: a note's short name, made from its title; SQL calls it as `note_slug(title)`
- `timer alarm`: rings when the timer's ends_at passes and stops the timer; follows notebook.timer

## Out of scope
- sharing a folder: the app keeps a share token but does not share folders yet
