# Heart test state schema — pg-1

**Time zone** UTC

## heart.exercises · stored
One exercise of a user: its name and whether it is a barbell lift or a timed one.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the exercise |
| `user_id` | text | app | the user it belongs to |
| `name` | text | user | the name |
| `kind` | text | user | `barbell` or `duration` |

**Access**
- `exercises.A1` The user's own exercises.
- `exercises.A2` The user adds exercises and changes their name and kind.

**Triggers**
- `exercises.T1` When an exercise is added, the app gives it a new id and sets user_id to the user.

## heart.workouts · stored
One workout of a user: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the workout |
| `user_id` | text | app | the user it belongs to |
| `name` | text | user | the name |

**Access**
- `workouts.A1` The user's own workouts.
- `workouts.A2` The user adds workouts.

**Triggers**
- `workouts.T1` When a workout is added, the app gives it a new id and sets user_id to the user.

## heart.workout_exercises · stored
One exercise in a workout: the workout and the exercise.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the exercise in the workout |
| `workout_id` | text | user | links to heart.workouts |
| `exercise_id` | text | user | links to heart.exercises |

**Access**
- `workout_exercises.A1` Those in the user's own workouts.
- `workout_exercises.A2` The user adds the user's own exercises to the user's own workouts.

**Triggers**
- `workout_exercises.T1` When one is added, the app gives it a new id.

## heart.sets · stored
One set of an exercise in a workout: the exercise, the weight and reps, and whether and when the user ticked it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the set |
| `exercise_id` | text | user | its exercise in the workout; links to heart.workout_exercises |
| `weight` | real | user | the weight lifted, in kg; NULL until the user enters it |
| `reps` | integer | user | how many times it was lifted; NULL until the user enters it |
| `completed` | bool | user | 1 once the user ticks the set; a new set is 0 |
| `completed_at` | time (ISO 8601 text in UTC; moment) | app | when the user ticked it; NULL until ticked |

**Access**
- `sets.A1` The sets in the user's own workouts.
- `sets.A2` The user adds, changes and deletes them, keeping each in the user's own workouts.

**Triggers**
- `sets.T1` When a set is ticked (completed from 0 to 1), the app stamps completed_at.
- `sets.T2` When a set is added, the app gives it a new id, and completed is 0 unless the write gives it.

**State constraints**
- `sets.S1` weight and reps are not negative.

## heart.rest · runtime
The user's running rest: when it ends.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text, key | app | the rest |
| `user_id` | text | app | the user |
| `ends_at` | time (ISO 8601 text in UTC; moment) | user | when the rest ends |

**Access**
- `rest.A1` The user's own rest.
- `rest.A2` The user adds a rest and deletes it.

**Triggers**
- `rest.T1` When a rest is added, the app gives it a new id and sets user_id to the user.

**State constraints**
- `rest.S1` A user has at most one rest.

## State constraints across tables
- `across.S1` A ticked set in heart.sets has a weight and reps when heart.exercises lists its exercise, through heart.workout_exercises, as a barbell lift.

## App code
- `rest_notification` · device: follows heart.rest; sets the rest-complete notification for ends_at, and moves or withdraws it.

## Out of scope
- sharing: the test app has no sharing
