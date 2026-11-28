# Notebook state schema — demo

**Time zone** Europe/Berlin

## notebook.folders · stored
One folder of notes: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the folder |
| `name` | text | user | the folder's name, shown in the list of folders |

**Access**
- `folders.A1` The user's folders.
- `folders.A2` The user adds, renames and deletes folders.

## notebook.notes · stored
One note: its folder, its title and text, and when it was last changed.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer, key | app | the note |
| `folder_id` | integer | user | its folder; links to notebook.folders |
| `title` | text | user | the title shown in the folder's list |
| `body` | text | user | the note's text; empty for a new note |
| `changed_at` | time (ISO 8601 text in UTC; moment) | app | when the note was last added or changed |

**Access**
- `notes.A1` The notes in the user's folders.
- `notes.A2` The user adds, changes and deletes notes in the user's folders.

**Triggers**
- `notes.T1` When a note is added or changed, the app stamps changed_at with the time of the change.

## App code

## Out of scope
- Sharing a note with another user: the app keeps each user's notes to that user.
