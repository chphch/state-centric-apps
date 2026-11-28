"""The to-do category (../users/README.md and ../requests/README.md, 할 일 범주): the 34 virtual users and the
to-do request set of Tasks.org, which hypotheses 1 and 2 use. Every value is the one the recorded steps ran with;
what each slot is and where it is used is in __init__.py (SLOTS).
"""

# Where its virtual users, its request set and its hand-made feature list are, relative to experiments/.
USERS_DATA = "shared/users/data"
REQUESTS_DATA = "shared/requests/data"
APP_FEATURES = "shared/users/data/app_features.json"

# Step 1: 30 regular users and 4 lead users (one per trait below), 16 request types each.
N_REGULAR = 30
CELLS_PER = 16
SEED = 20261019

# Step 1: twelve app-independent to-do needs. Each cites the field studies or logs it comes from; the English
# wording is what the request writer sees. No app, feature or field name appears here.
NEEDS = [
    {"id": "capture", "name": "write it down",
     "desc": "note down something to do the moment it comes up",
     "sources": "GTD capture; capture away from the desk (Bellotti 2004); recording (Haraty 2012)"},
    {"id": "organize", "name": "group and sort",
     "desc": "group things to do into lists, projects or kinds, and move them between groups",
     "sources": "GTD organize; categorizing (Haraty 2012)"},
    {"id": "prioritize", "name": "decide what comes first",
     "desc": "decide which things matter most or come first, and re-rank them",
     "sources": "informal priority lists (Bellotti 2004); prioritisation (Kamsin 2014); "
                "reprioritizing (Haraty 2012)"},
    {"id": "schedule", "name": "decide when",
     "desc": "set or change when to do something: due dates, postponing, blocking time, how long it takes",
     "sources": "time management, deferring to later, grouping by duration (Bellotti 2004); "
                "scheduling (Kamsin 2014); blocked time (Blandford & Green 2001)"},
    {"id": "remind", "name": "be reminded",
     "desc": "be reminded of something at a time or at a place",
     "sources": "remembering (Haraty 2012); reminders (Blandford & Green 2001); "
                "33.0% of Cortana reminders are about going somewhere (Graus 2016)"},
    {"id": "recurring", "name": "regular chores and routines",
     "desc": "keep track of things that come back regularly",
     "sources": "routines and recurring tasks (Bellotti 2004); 23.8% of Cortana reminders are "
                "chores, two thirds of them recurring (Graus 2016)"},
    {"id": "others", "name": "things involving other people",
     "desc": "hand things off, wait on others, share or coordinate things to do with other people",
     "sources": "delegating and waiting on others (Bellotti 2004); coordinating with others' "
                "schedules (Blandford & Green 2001); communicate 21.1% and manage an outside "
                "process 12.9% of Cortana reminders (Graus 2016)"},
    {"id": "breakdown", "name": "break it down",
     "desc": "split a big thing into steps and pick the next thing to do",
     "sources": "GTD clarify / next action; identifying goals and tasks (Kamsin 2014)"},
    {"id": "review", "name": "look over and plan",
     "desc": "look over what is on their plate today or this week and plan it",
     "sources": "overview of all tasks, views by day, week, project, person or duration "
                "(Bellotti 2004); GTD reflect / weekly review; planning (Kamsin 2014)"},
    {"id": "look_back", "name": "look back",
     "desc": "look back at what got done or not, and what last happened with something",
     "sources": "each task's history and state, last action, who acts next (Bellotti 2004); "
                "record of past activities (Blandford & Green 2001)"},
    {"id": "clean_up", "name": "tidy up",
     "desc": "clear out finished or stale things: archive, drop or delete them",
     "sources": "maintaining: cross off, archive, delete (Haraty 2012)"},
    {"id": "context", "name": "by place or situation",
     "desc": "pick or batch things to do by place or situation (errands while out, at the computer)",
     "sources": "batching errands by place (Bellotti 2004); internal and external context "
                "(Kamsin 2014)"},
]

# Step 2: six persona axes, the first (life stage) dealt in turn; the tool habit is Haraty et al., GI 2012.
LIFE = ["university student", "early-career adult", "parent raising young kids",
        "middle-aged adult caring for aging parents", "retired"]
WORK = ["office job", "shift work", "mobile field work", "freelance or self-employed", "studies"]
HOUSE = ["lives alone", "lives with a partner", "lives with kids", "lives in a multi-generation household"]
BUSY = ["relaxed", "moderately busy", "very busy"]
HABIT = {  # Haraty et al., GI 2012
    "adopter": "uses whatever list or reminder features their phone or tools already offer, as they come",
    "make-doer": "gets by with whatever is at hand (scraps of paper, memory, messages to self) without setting up a system",
    "do-it-yourselfer": "has built a personal system of their own, with their own conventions and routines",
}
SHARE = ["keeps to-dos to themselves", "shares some to-dos with family", "shares some to-dos with a team"]
AXES = (
    ("life_stage", "Life stage", LIFE),
    ("work", "Work", WORK),
    ("house", "Household", HOUSE),
    ("busy", "How busy their life is", BUSY),
    ("habit", "How they keep track of things to do", list(HABIT)),
    ("share", "Who they share things to do with", SHARE),
)


def allowed(axis: str, life: str) -> list[str]:
    if axis == "work":
        return ["studies"] if life == "university student" else [w for w in WORK if w != "studies"]
    if axis == "house":
        if life == "parent raising young kids":
            return ["lives with kids", "lives in a multi-generation household"]
        if life == "university student":
            return ["lives alone", "lives with a partner", "lives in a multi-generation household"]
        if life == "retired":
            return ["lives alone", "lives with a partner", "lives in a multi-generation household"]
        return HOUSE
    return {"busy": BUSY, "habit": list(HABIT), "share": SHARE}[axis]


LEAD_TRAITS = [
    "They lead several teams at work and juggle many parallel threads and hand-offs.",
    "They alone keep the whole family's schedule and errands running.",
    "They rely heavily on reminders because they easily lose track of time and tasks.",
    "They follow a strict personal productivity method with contexts, next actions and a weekly review.",
]
LEAD_FIRST = [life for life in LIFE if life != "retired"]
FIRST_TODAY = "2026-10-19"

# Step 2: the profile card.
PROFILE_STUDY = "how people keep track of the things they need to do in their personal lives"
WEEK_ROUTINE = "regular chores"
HOUSEHOLD_SPLIT = "how chores and errands are split"
HABIT_NOTES = ("how they note down and keep track of things they need to do, in their own practical terms, and how "
               "their notes are phrased (terse or detailed, dates in words or exact)")

# Step 3: the four-week log.
APP_EVENTS = "a reminder going off, or a change made by someone they share a list with"
HABIT_USE = ("someone who uses a tool's features as they come uses many of them, someone who makes do uses few, and "
             "someone who builds their own system uses the ones that let them arrange things their own way")
LOG_LINES = (90, 180)
SAID_MIX = ('new things to do (often terse, with dates in words like "next Tuesday" or "end of the month"), changes '
            "(postponing, moving, dropping, splitting up), things they finished, things they handed to someone else "
            "or are waiting on, regular chores, places and people involved, and notes or details they want kept")
LOOSE_ENDS = "some things get postponed more than once, some are forgotten, some are done early"
OPEN_AT_END = "about 40 to 80 things should still be open (neither done nor dropped)"
PLAIN_WORDS = "a timer, a photo, a saved view"

# Step 4: the moments of today.
N_MOMENTS = 15

# Steps 2-6: the words for the study, the app and what people keep in it.
STUDY = "how people keep track of their personal to-dos"
APP = "to-do app"
AN_APP = "a to-do app"
APPS = "to-do apps"
ASSISTANT = "to-do assistant"
THINGS = "to-dos"
ITEMS = "to-dos"
ITEM = "to-do"
AN_ITEM = "a to-do"
TOPIC = "the things they need to do"

# Steps 5-6: examples in the request writer's and the checking calls' instructions.
OPTIONS_EXAMPLE = "recycling or general?"
OVERRIDES = "items get done, moved, handed off or dropped"
EITHER_OR = "Is it due today, or do I have till later?"
EITHER_OR_OPTION = "due today"
PLAIN_OR = "Is anything due Friday or Saturday?"
READ_COVERS = "all of them or some, a parent to-do or its steps too"
READ_RECORDED = "on a line of the title or in a note; in a list, a tag or a section; as a reminder or a due time"
READ_MEANS = '"top of my list" by due date or by the person\'s own order; "my normal night time"; "this week"'
READ_COUNTS = "done late, done by someone else, checked off but kept"
