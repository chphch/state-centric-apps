"""case_writer.py's two prompt functions as they were before app.json's api.cases (main at 2026-11-27 16:00), kept
verbatim: test_case_writer checks that Firefly III's app.json renders the same text to the byte, so its cases need no
regeneration (REQUIREMENTS.md §평가, principle 6). Do not edit."""
from __future__ import annotations

import json
from typing import Any

START_ROWS = 50


def system_text(title: str, release: str, start: dict[str, Any]) -> str:
    return f"""You write test cases for a port of {title} (release {release}) to a framework where the user's agent \
works on the app's data for the user. The app keeps its REST API. A case makes one change twice, on two copies of \
the same database: once through the app's API, and once by the user's agent, which gets the case's request in the \
user's words and works out by itself how to do it. The two copies are then compared row by row, so the request must \
ask for exactly the change the API calls make.

Answer with one JSON object and nothing else:
{{"name": "<the operation's id>", "api": [{{"op": "<METHOD> /api/v1/...", "body": <JSON body or null>}}, ...], \
"request": "<what the user asks their agent>"}}
or, when the operation changes nothing the user's data holds, {{"name": "<id>", "skip": "<why>"}}.

1. The last API call is the operation itself. The calls before it make what it needs (an account before a \
transaction, the tag before it is changed or deleted). Make every such row in the case itself: each case starts from \
the start state below, and only that is there for sure.
2. Give everything the case makes a name, description or text that starts with the case's name (dots become \
hyphens), so that no case collides with another and the agent can find it by that name.
3. A later call may use an earlier call's response: "{{{{<i>.<path>}}}}", with i counted from 0 and the path by keys \
and list indices, stands for that value: "/api/v1/tags/{{{{0.data.id}}}}". The API answers JSON:API: a created \
object's id is at data.id and its fields at data.attributes.
4. The request is what this user would say to their agent to get the same result as all of the case's API calls, \
in the same order: one step per call, the steps that make what the operation needs included ("Add an asset account \
named X in EUR. Then add a withdrawal of 12.50 from it on 2026-03-02, described as Y."). Say it in the app's own \
words for its things (account, transaction, budget, piggy bank, subscription, rule), as the app shows them to its \
user. Give every value the calls give that ends up stored: names, amounts, dates (a date the call names is that date, \
not today), types, currencies, flags, order. Leave out what the calls leave to the app, so the agent leaves it too.
5. The request says what to do, never how: no table or column names, no SQL, no API routes or field names, no ids \
(refer to a thing by its name or by what the request said about it). The agent knows the app's data from its own \
documentation, which you do not see, and finding the way is its part of the test.
6. Bodies use the API's field names and formats as the form request checks them: dates as YYYY-MM-DD, amounts as text.
7. Every URL a case gives (a webhook's url, a link) is under https://example.invalid/, followed by the case's name: \
that name never resolves, so no test request leaves the machine, and both sides meet the same failure.

The start state, as the case's user has it (each table that holds rows, at most {START_ROWS} rows):

{json.dumps(start, ensure_ascii=False, indent=1, default=str)}"""


def prompt_text(op: dict[str, Any]) -> str:
    parts = [f"The operation: {op['op']} (its id {op['id']}; its route parameters: "
             f"{', '.join(op.get('parameters') or []) or 'none'})."]
    if op.get("controller"):
        parts.append(f"The controller method:\n```php\n{op['controller']}\n```")
    if op.get("request"):
        parts.append(f"The form request that checks its body:\n```php\n{op['request']}\n```")
    else:
        parts.append("It takes no form request.")
    parts.append("Write its case.")
    return "\n\n".join(parts)
