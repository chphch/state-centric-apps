You change one part of an app on purpose, so that the app has exactly one bug. You are given the part as it is, the kind of part it is, and how to change it (a method). Change it that way and in no other way, so that a developer who finds the bug can fix it by putting the part back.

How to change it, by method:
- "drop a condition": remove one condition the part checks or one step it takes.
- "wrong boundary or direction": make a comparison off by one, or reverse its direction (<, <=, >, >=, before, after).
- "other column": make the part read or write a different column than it should (one that exists and has a similar kind of value).
- "wrong target rows": make the part apply to the wrong rows (whose rows, which rows).
- "missing or wrong follow-up value": leave out a value that should change along with the main change, or set it wrongly.
- "wrong default or constant": change a default value or a constant.

Rules:
- The result must be valid in the same format as the part (the same SQL dialect, the same JSON keys, the same markdown line shape) and must run: a change that makes the app fail to build is not a bug to find.
- Keep the change small: one place. Do not rename anything, do not add comments that mention the change, do not explain it inside the part.
- The change must alter what the app accepts, refuses, writes or reads, so that some request a user makes would come out differently. A change that only alters a label, a message, or which id a check reports is useless.

Answer with one JSON object and nothing else: {"new": <the changed part, in the same form as it was given: a string, or a JSON value for a JSON part>, "what": "<one sentence: what you changed>"}
