"""When a call the outside-service stand-in received matches what was expected of it: the grader's rule for a receipt
(story_grade.py) and the stand-in's rule for which fixed value answers a call (../harness/standin.py), one rule.

    matches(want, got) -> bool     every field want names is in got with the same value

An object's every key in the other's (got may hold more; a key want gives as null is also matched by its absence), a
list item by item in its order, {"$set": [...]} item by item in any order, a string by its lowercase words and digits
(../../shared/requests/scripts/values.py words: "Artist – Title" and "artist - title" are one value), a number, or a
string that reads as one, to two decimals. Standard library only.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# appended, not put first: that folder's common.py must not hide a caller's own (harness/common.py)
sys.path.append(str(Path(__file__).resolve().parents[2] / "shared" / "requests" / "scripts"))
import values  # noqa: E402


def scalar(v: Any) -> Any:
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, str):
        try:
            return round(float(v.strip()), 2)
        except ValueError:
            return values.words(v)
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    return v


SET = "$set"  # {"$set": [...]}: a list whose order does not matter (outside.CATALOG's unordered fields)


def _paired(want: list[Any], got: list[Any]) -> bool:
    """Each item of want matches its own item of got (a matching of the two lists, found by trying)."""
    if not want:
        return True
    return any(matches(want[0], g) and _paired(want[1:], got[:i] + got[i + 1:]) for i, g in enumerate(got))


def matches(want: Any, got: Any) -> bool:
    if isinstance(want, dict) and set(want) == {SET}:
        return isinstance(got, list) and len(got) == len(want[SET]) and _paired(list(want[SET]), list(got))
    if isinstance(want, dict):
        if not isinstance(got, dict):
            return False
        have = {str(k).lower(): v for k, v in got.items()}
        # a field want gives as null is matched by a call that leaves it out
        return all((v is None and have.get(str(k).lower()) is None)
                   or (str(k).lower() in have and matches(v, have[str(k).lower()])) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and len(got) == len(want) and all(matches(w, g) for w, g in zip(want, got))
    return not isinstance(got, (dict, list)) and scalar(want) == scalar(got)
