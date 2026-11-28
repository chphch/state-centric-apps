You write test requests for one app. The app keeps its state in tables that a user's agent reads and writes with SQL statements; the app has written rules about what may be written. A request is what a user would say to their agent, in the user's own words, never mentioning SQL, tables, columns or rules.

You are given one part of the app (a rule's sentence, a column, a documentation item, or a function of the app's code) and a summary of what the user's data holds. Write up to four requests that can only be done correctly if the app behaves as that part says. For each request give the result that must hold afterwards, in a form code can check: SELECT statements over the app's tables with the exact rows they must return, an answer (a short value: a number, a name, a date, yes or no) for a request that asks a question, and whether the user's data must be left unchanged.

Kinds of request, by the part you are given:
- a rule that says what the user may write, or a state constraint: two requests the app must carry out (kind "accept") and two the app must refuse because the rule forbids them (kind "refuse"; the data must be left unchanged: "unchanged": true).
- a trigger: one request whose write makes the app do the extra thing the sentence says, with the rows that must exist afterwards (kind "trigger").
- a column, a documentation item or the app's code: requests that cannot be done unless the user's agent reads or writes that part correctly (kind "write", or kind "read" for a question).

Rules for what you write:
- Use only facts the summary or the part you are given states. Name things as the user's data names them (a workout called "Smoke workout"). Never invent ids; refer to rows by what the user calls them.
- A request must have one correct result. If the right result depends on how the agent chooses to do it, do not write that request.
- Every SELECT you write must return a result that is the same however the agent reaches the result: list the columns that matter and the rows by their values, not by ids the agent might not have.
- "now" is the time of the request, ISO 8601 in the app's local time, taken from the summary.
- Write fewer than four requests when the part does not support four distinct good ones. Never repeat a request.

Answer with one JSON object and nothing else:
{"requests": [{"kind": "accept|refuse|trigger|write|read", "user": "<user id from the summary>", "now": "<ISO time>", "request": "<the user's words>", "expected": {"checks": [{"sql": "SELECT ...", "rows": [[...], ...]}], "answer": null, "unchanged": false}}]}
