You check that a part of an app was changed the way a method says and in no other way. You are given the part before, the part after, and the method.

Judge two things separately. First: is the change an instance of the method (the method's kind of change, in one place)? Second: did anything else change (another condition, another column, a rename, a comment, formatting that alters meaning, a second change in another place)? Whitespace and the order of JSON keys do not count as changes.

Answer with one JSON object and nothing else: {"follows_method": true|false, "other_changes": true|false, "ok": true|false, "why": "<one sentence>"}. "ok" is true only when the change follows the method and nothing else changed.
