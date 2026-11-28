"""The need grid (README.md, 단계 1): the app category's needs (usage purposes) x action x time x people.

The needs are the category's (../../categories/, the one DATAACT_CATEGORY names, default todo: 12 app-independent
to-do needs): each cites the field studies or logs it comes from, and its English wording is what the request
writer sees. The three axes below are the procedure's, the same for every category. No app, feature or field name
appears here.
"""
import importlib.util
from pathlib import Path

# Loaded by file path, not by module name: this file is also loaded by path from folders whose own modules share
# names with its neighbours (../../../archived/feature_expansion/scripts/common.py). common.py takes CATEGORY from here.
_spec = importlib.util.spec_from_file_location("dataact_categories",
                                               Path(__file__).resolve().parents[2] / "categories" / "__init__.py")
_categories = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_categories)
CATEGORY = _categories.load()

NEEDS = CATEGORY.NEEDS

ACTIONS = {
    "ask": "only find something out, with no change",
    "change_one": "change one thing",
    "change_many": "change several things at once that match some condition",
}
TIMES = {
    "today": "today or right now",
    "upcoming": "the days or weeks ahead",
    "past": "the past (what happened, what got done or not)",
    "timeless": "no particular time",
}
PEOPLE = {
    "me": "only themselves",
    "others": "other people are involved (handed off, shared, waiting on someone, someone else's schedule)",
}

NEED_BY_ID = {n["id"]: n for n in NEEDS}
