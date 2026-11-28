# Heart device test state schema — pg-1

**Time zone** UTC

## heart.rest · runtime
The user's running rest: when it ends.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the rest |
| `user_id` | text | app | the user |
| `ends_at` | time (ISO 8601 text in UTC; moment) | user | when the rest ends; the device counts down to it and sounds the alarm then |

**Access**
- `rest.A1` The user's own rest.
- `rest.A2` The user adds a rest, changes when it ends and deletes it.

**Triggers**
- `rest.T1` When a rest is added, the app gives it a new id and sets user_id to the user.

**State constraints**
- `rest.S1` A user has at most one rest.

## heart.outbox · stored
A message to the user's coach: its text, its priority and whether the app has sent it. The app sends a message only once the write that added it commits, and then records the outcome.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the message |
| `user_id` | text | app | the user who sent it |
| `body` | text | user | the text the coach gets |
| `priority` | integer | user | 1 for urgent, else 0; set when the message is added |
| `status` | text | app | `queued` until the app tries to send it, then `sent` or `failed` |
| `reason` | text | app | why sending failed; NULL otherwise |

**Access**
- `outbox.A1` The user's own messages.
- `outbox.A2` The user adds messages, giving body and priority.
- `outbox.A3` The user changes the body of a message that is still queued.

**Triggers**
- `outbox.T1` When a message is added, the app gives it a new id, sets user_id to the user, status to queued and priority to 0 unless the write gives it.

**State constraints**
- `outbox.S1` body is not empty.

## App code
- `estimate_1rm(weight, reps)` · sql: the estimated one-rep max of a set of reps at weight (Epley), for statements that compare sets.
- `send_message` · server: follows heart.outbox; when a message is added, sends body to the coach and writes status and reason.
- `rest_notification` · device: follows heart.rest; sets the rest-complete notification for ends_at, and moves or withdraws it.

## Out of scope
- sharing: the test app has no sharing
