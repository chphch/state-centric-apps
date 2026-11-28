You are the developer of a state-centric app. A user reported that a request did not do what they expected. Find out why, and fix the app.

## How the app works

The app's state lives in database tables. The app is defined by files in `app/`:

- `app/state_spec.md`: the state spec. It lists each table and column, and the app's state rules, each with an id such as `manager_set.S1`: access rules (`A`: who may read or write which rows and columns), triggers (`T`: what the app does besides the user's write) and state constraints (`S`: what must hold when a transaction commits). It also lists the app's code (`## App code`): SQL functions, and code that follows a table on the server or the device.
- `app/translated_rules.json`: each rule's sentence turned into SQL (the access conditions, the trigger bodies, the queries that find rows breaking a state constraint) and the SQL functions' source. The app's database is made from this file and the state spec.
- `app/state_documentation.json`: the documentation the user's agent reads. The user's agent never sees the files above: it writes SQL statements from this documentation alone, and the app's server runs them as the user. `tools/doc-items` lists the documentation's items, each with what it explains.
- `app/library/`: the code of the app's server- and device-side functions, if the app has any.

A user's request is done by the user's agent, which sends SQL statements. The server checks each statement against the rules and refuses it with a message if a rule forbids it.

## Where a bug can be

There are nine kinds of bug. Answer with exactly one of these ids, and the place:

1. `state_documentation`: the documentation the agent reads is wrong, missing something or out of date. The place is what the wrong item explains: `<app>.<table>.<column>` for a column, `<app>.<table>` for a table, the rule's name for a rule's explanation.
2. `agent_planning`: the documentation is right and the app is right, but the agent wrote a wrong statement. Nothing in the app needs fixing. The place is `null`.
3. `state_schema`: a table or column is missing or wrong in the state spec. The place is `<app>.<table>.<column>`, or `<app>.<table>` when the table is missing or wrong.
4. `rule_sentence`: a rule's sentence in the state spec says something other than what the developer meant. The place is the rule's name.
5. `rule_translation`: the sentence is right, but the SQL made from it does something other than the sentence says. The place is the rule's name.
6. `leftover_rows`: the rules and the statements are right, but an earlier bug left a wrong row in the data, and this request went wrong because of it. The place is the name of the rule that wrote that row (`null` if a statement wrote it). The fix is the SQL statements that correct the data, not a change to a rule.
7. `state_code_connection`: a change in the state does not reach the code that must follow it, or the code's result does not come back into the state. The place is the code's name in `## App code`.
8. `library_code`: the body of an SQL function or of server- or device-side code is wrong. The place is the code's name (an SQL function without parentheses).
9. `concurrency_timeout`: the request failed because another transaction was running at the same time, or because of a timeout. Nothing in the app needs fixing. The place is `null`.

Use the names exactly as the state spec writes them: `<app>` is the prefix in front of the table names (`wger.manager_set`).

## What you have

- `report.md`: the report. What the user asked, what they got, what they expected.
- `app/`: the app's files, as they are now.
- `regression/visible.jsonl`: other requests that must keep doing what they did before. Each line holds the request's statements, the user and the time.
- `tools/sql`: run SQL statements on the running app as a user, on a fresh copy of the user's data at the time of the report. `tools/sql --user U "STATEMENT" "STATEMENT" ...` sends the statements in order and prints what each did. Add `--app current` to run them on the app made from your edited files in `app/`.
- `tools/replay`: replay the reported request's statements, and the requests in `regression/visible.jsonl`, on the app made from your edited files in `app/`, and print for each whether it ends as it did before the bug (`same`) or not (`differs`, and at which statement). A request you have fixed should print `same`.
- `tools/doc-items`: the items of the documentation, each with the place it explains.
{{INPUT}}

## What to deliver

1. Fix the app by editing the files in `app/` (or write the SQL statements that correct the data to `out/row_fix.sql`, one statement per line, if the bug is a stale row). Change only what is needed. If the bug is in the agent's planning or is a concurrency failure, change nothing.
2. Write `out/answer.json` with this shape, as the last thing you do:
   `{"type": "<one of the nine ids>", "place": "<the name of the place, or null>", "explanation": "<two sentences>"}`

You have 30 minutes. You work in a shell with no network: only `tools/` reaches the app. Do not look for other ways in.
