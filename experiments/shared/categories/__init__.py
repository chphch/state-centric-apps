"""App categories: what differs between the app categories whose virtual users (../users/README.md, steps 1-4) and
request sets (../requests/README.md, steps 5-6) are made by the same procedure. The steps, their checks, the output
formats and every instruction that does not mention the domain stay in the scripts; a category gives its folders,
feature list, usage purposes, persona axes, lead users, counts and the words and examples the prompts use.

A category is one module in this folder. The environment variable DATAACT_CATEGORY names it (default todo, the
to-do category of Tasks.org's request set); every step reads it when its modules are imported, so set it for the
whole run:

    DATAACT_CATEGORY=<name> python3 ../users/scripts/s1_design.py

TODOLIST_DATA, when set, still points the users and the request set of whichever category at one trial folder,
which then also holds the feature list (../requests/scripts/common.py).

A prompt names a category's value as a ${NAME} slot (common.fill puts it in when the script is imported); the
{fields} a prompt is filled with per call, and its {{ }}, stay as they are for str.format. So a slot's text holds
no { or }, and a value that is not a sentence part (a list, a number, a function) is used by code.

To add a category, copy todo.py to <name>.py and give every slot in SLOTS a value; load() stops on a missing slot. A
category that does not run a step gives None for the text slots only that step uses (a category without NEEDS does
not run step 5, so APPS and OPTIONS_EXAMPLE); a prompt that needs a slot left None or "" stops its script at import.

The feature list (APP_FEATURES) is a JSON object whose "features" is a list of {"id": "<short id, unique in the
list>", "plain": "<what the app lets people do, in plain words, as the log and request writers see it>"}; step 3
shows every "plain", step 5 draws one feature per request and records its "id". Other keys are kept for people and
ignored (the to-do list also names the apps and help-center pages each feature was found in). Standard library only.
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
ENV = "DATAACT_CATEGORY"
DEFAULT = "todo"

# Every slot a category fills: what it is, and where the procedure uses it. The to-do values are in todo.py.
SLOTS = {
    # Where the category's files are, relative to experiments/ (an absolute path also works).
    "USERS_DATA": "its virtual users' folder (design.json, personas, logs, moments); a new category's goes under "
                  "shared/users/data/<name>",
    "REQUESTS_DATA": "its request set's folder (steps 5-6); a new category's goes under "
                     "shared/requests/data/<name>",
    "APP_FEATURES": "its feature list, a JSON file (shape above): by hand from apps' help centers (to-do), or built "
                    "elsewhere",
    # Step 1: usage purposes and counts.
    "NEEDS": "the usage purposes, each {id, name, desc, sources}: name and desc are what the request writer sees, "
             "sources the studies or logs it comes from. s1_design.py gives every purpose the same share of the "
             "regular users' request types and stops when the counts do not allow it. [] for a category whose "
             "requests are written another way (per user story): step 1 then deals no request types",
    "N_REGULAR": "how many regular users (ids P01, P02, ...)",
    "CELLS_PER": "how many request types each user gets in step 1 (used only with NEEDS)",
    "SEED": "the seed of step 1's draw (design.json keeps it)",
    # Step 2: persona axes, lead users, the request days.
    "AXES": "the persona axes in order, each (key in design.json, label the profile writer sees, values). The first "
            "is dealt in turn over the regular users, each later one balanced given it. The tool-habit axis is one "
            "of them, under the key \"habit\", with HABIT's keys as its values",
    "HABIT": "the tool-habit types (from a study that observed or surveyed the category's people and gave each "
             "one type), each with the description the profile and log writers see",
    "allowed": "a function allowed(axis, first_value) -> the values of a later axis that go with that value of the "
               "first axis",
    "LEAD_TRAITS": "one sentence per lead user (ids L01, L02, ...): what makes them feel new needs first; [] for none",
    "LEAD_FIRST": "the values of the first axis a lead user is drawn from (unused without lead users)",
    "FIRST_TODAY": "the first user's request day, YYYY-MM-DD; the users' days go round the week from it",
    "PROFILE_STUDY": ("what the study is about and the country its people live in, as the profile writer is told "
                      "(s2_personas.PROMPT)"),
    "WEEK_ROUTINE": "what a normal week holds besides work or study hours and fixed commitments (the card's week)",
    "HOUSEHOLD_SPLIT": "what the card's household says is split among the people they live with",
    "HABIT_NOTES": "what the card's habit describes",
    # Step 3: the four-week logs.
    "APP_EVENTS": "examples of what the app does by itself (an app line of the log)",
    "HABIT_USE": "how each tool-habit type uses the app's screen features",
    "LOG_LINES": "(fewest, most) lines of a four-week log; a log outside them is written again",
    "SAID_MIX": "the mix of what people tell such an assistant",
    "LOOSE_ENDS": "the ordinary loose ends a log includes",
    "OPEN_AT_END": "what is still open when the four weeks end, with roughly how many",
    "PLAIN_WORDS": "examples of saying what the app has in plain words",
    # Step 4: the moments.
    "N_MOMENTS": "how many moments of today each user gets",
    # Steps 2-6: the words for the study, the app and what people keep in it.
    "STUDY": ("what the study is about and the country its people live in, in the system prompt of every step 2-6 "
              "call (common.SYSTEM)"),
    "APP": "the app, as in \"their APP\"",
    "AN_APP": "the app with its article, as in \"keeps them in AN_APP\"",
    "APPS": "the apps of the category, as in \"something APPS let people do\" (step 5)",
    "ASSISTANT": "the assistant as people would name it, as in \"their ASSISTANT\" (checks 7 and 8)",
    "THINGS": "what a person keeps in the app, as a whole, as in \"this person's THINGS\"",
    "ITEMS": "single things kept in it, plural, as in \"how many ITEMS\"",
    "ITEM": "one of them, as in \"every ITEM it changes\"",
    "AN_ITEM": "one of them with its article, as in \"AN_ITEM that does not exist yet\"",
    "TOPIC": "what a person talks to the assistant about (s4_scenes.PROMPT)",
    # Steps 5-6: examples in the request writer's and the checking calls' instructions.
    "OPTIONS_EXAMPLE": "a question that names its options, the example of an options answer (step 5)",
    "OVERRIDES": "how later log lines override earlier ones (step 6's calls)",
    "EITHER_OR": "a question that asks which of two options holds (check 7)",
    "EITHER_OR_OPTION": "one option of EITHER_OR in its words, as an answer that names it",
    "PLAIN_OR": "a yes-or-no question whose \"or\" only joins words inside what is asked (check 7)",
    "READ_COVERS": "examples of which things a request covers (check 8)",
    "READ_RECORDED": "examples of where or how a thing is recorded (check 8)",
    "READ_MEANS": "examples of what an order, a time or a day means (check 8)",
    "READ_COUNTS": "examples of whether something counts (check 8)",
}


def load(name: str | None = None) -> ModuleType:
    """The category module named by DATAACT_CATEGORY (default todo), loaded once per process by file path, so it
    loads the same from scripts whose folders have modules of the same names. Stops when the module is not here,
    misses a slot, or has a { or } in a slot's text."""
    name = name or os.environ.get(ENV) or DEFAULT
    key = f"dataact_category_{name}"
    if key in sys.modules:
        return sys.modules[key]
    path = HERE / f"{name}.py"
    if not name.isidentifier() or name.startswith("_") or not path.is_file():
        raise SystemExit(f"{ENV}={name}: no category module {path}")
    spec = importlib.util.spec_from_file_location(key, path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"{ENV}={name}: cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    missing = [slot for slot in SLOTS if not hasattr(module, slot)]
    braced = [slot for slot in SLOTS if isinstance(getattr(module, slot, None), str)
              and ("{" in getattr(module, slot) or "}" in getattr(module, slot))]
    if missing or braced:
        raise SystemExit(f"category {name} ({path}): " + "; ".join(
            ([f"missing slots {missing}"] if missing else []) + ([f"{{ or }} in {braced}"] if braced else [])))
    sys.modules[key] = module
    return module
