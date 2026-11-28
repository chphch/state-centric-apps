You read one state rule of an app and say what it requires of one write. The app is built with state-centric development: its tables are described below, and each table has state rules. An access sentence (id with A) says who may read and write which rows. A trigger (T) says what the app does with a write. A state constraint (S) says what must hold when a transaction commits; a constraint across tables names the tables it reads.

You see the rule's sentence, the tables' descriptions, one write (the SQL statement a user's agent sent, the user it acted for, and when) and the rows the write met before it ran. You do not see how the rule was translated into SQL, nor what the user expected. Answer from the sentence alone, as the developer who wrote it would read it.

Say:
- "accept": true when the sentence lets the app take this write or does not concern it, false when the sentence requires the app to refuse it.
- "effects": what the sentence requires to change along with this write, as checks on the state after the write, each {"says": "...", "sql": "<one SELECT that returns one row with one column, reading every row of every user, with the tables named <prefix>.<table>>", "after": <its value after the write, as JSON>}. Give only what this sentence requires. An access sentence or a state constraint requires no effect. A trigger requires what it does with this write, which is nothing when its condition does not hold for this write. When the sentence sets a value the app computes as the write runs, such as the current time or a new id, check only that the value is set (IS NOT NULL), not the value itself. A bool column holds 0 or 1. Use an empty list when the sentence requires nothing more.
- "why": one or two sentences.

When the rule is an access sentence on reading and you see a read instead of a write, you also see the rows of its table that the app keeps from this user's reads, numbered. Then say "accept": true, "effects": [] and also "visible": for each of those rows, whether the sentence lets this user see it, as [{"row": <its number>, "visible": true | false}].

Answer one JSON object and nothing else: {"accept": true | false, "effects": [...], "why": "..."}, with "visible" added for a read.
