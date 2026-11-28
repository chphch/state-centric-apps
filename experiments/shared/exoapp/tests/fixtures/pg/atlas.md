# Atlas test state schema — pg-1

**Time zone** UTC

## atlas.notes · stored
One note: its owner and its text.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | user | the note |
| `owner_id` | text | user | the user who wrote it |
| `body` | text | user | the text |

**Access**
- `notes.A1` The user's own notes.
- `notes.A2` The user adds the user's own notes.

**Triggers**
- `notes.T1` When a note is added, the app adds one to its owner's count in atlas.stats__daily.

## atlas.counts · stored
One label of the default schema's counts table.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | the row |
| `label` | text | app | the label |

**Access**
- `counts.A1` Every row.

## atlas.stats__daily · stored
One user's note count, which the app keeps.

| column | type | set by | what it holds |
|---|---|---|---|
| `owner_id` | text | app | the user |
| `n` | integer | app | how many notes the user has |

**Access**
- `stats__daily.A1` The user's own count.

## atlas.stats__counts · stored
One label of the other schema's counts table, which has the same name as the default schema's.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | the row |
| `label` | text | app | the label |

**Access**
- `stats__counts.A1` Every row.

## State constraints across tables
- `across.S1` A user's count in atlas.stats__daily is at most the number of the user's notes in atlas.notes.

## App code

## Out of scope
- editing notes: the app has no such write
