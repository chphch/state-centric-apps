# Journal test state schema — pg-1

**Time zone** Asia/Seoul

## journal.entries · stored
One journal entry: its owner, its title, whether it is pinned, how many lines it has, their total and when it was deleted.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | user | the entry |
| `owner_id` | text | app | the user who added it |
| `title` | text | user | the title |
| `pinned` | bool | user | 1 when the user pinned it; a new entry is 0 |
| `line_count` | integer | app | how many lines the entry has; 0 for a new entry |
| `total` | integer | app | the sum of the amounts of the entry's lines; 0 for a new entry |
| `deleted_at` | time (ISO 8601 text in local time; moment) | app | when the user deleted it; NULL until then |

**Owner** `owner_id`
**Delete** `deleted_at`

**Access**
- `entries.A1` The user's own entries that are not deleted.
- `entries.A2` The user adds entries and changes their titles and whether they are pinned.
- `entries.A3` The user deletes the user's own entries that are not pinned.

**Triggers**
- `entries.T1` At COMMIT, once for each entry whose rows in journal.entries or journal.lines changed, the app sets the entry's line_count to the number of its lines and its total to the sum of their amounts.
- `entries.T2` When an entry is deleted, the app deletes its lines.

**State constraints**
- `entries.S1` An entry's total is at most 100.

## journal.lines · stored
One line of an entry: its entry and its amount.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | user | the line |
| `entry_id` | text | user | its entry; links to journal.entries |
| `amount` | integer | user | the amount |

**Access**
- `lines.A1` The lines of the user's own entries.
- `lines.A2` The user adds, changes and deletes lines of the user's own entries that are not deleted.

**Triggers**
- `lines.T1` At COMMIT, once for each entry whose rows in journal.lines were added or changed, the app points the journal.focus row of the entry's owner at that entry.

## journal.focus · runtime
The entry a user's device shows: the user and the entry.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | text, key | app | the user |
| `entry_id` | text | app | the entry the device shows; links to journal.entries |

**Access**
- `focus.A1` The user's own row.

## App code
- `show_entry` · device: follows journal.focus; when the user's row is added or changes, the device shows that entry.

## Out of scope
- sharing entries: the app has no sharing
