"""The child-meals category (../../archived/new_app/README.md, user story 와 요청): the virtual caregivers of NurtureBites,
hypothesis 3's drawn app, where caregivers record a young child's meals and how the child took each food. Its
requests are written per user story (../../archived/new_app/scripts/requests.py), so it has no usage purposes and does not run
step 5. The axes and the facts the records follow come from studies of how caregivers feed young children and keep
track of it (../../archived/new_app/results.md, 가상 사용자의 축 (조사)). What each slot is: __init__.py (SLOTS).
"""

# Copies of hypothesis 3's app folder (../../archived/new_app/apps/snuhcs-course_swpp-2026-project-team-08/users and
# requests), byte-identical, so that no live code reads the archived experiment (@user 2026-11-18).
USERS_DATA = "shared/users/data/child_meals"
REQUESTS_DATA = "shared/requests/data/child_meals"
APP_FEATURES = "shared/users/data/child_meals/app_features.json"  # the app's S and X stories (../../archived/new_app/scripts/app_features.py)

# Step 1: no usage purposes; 20 users.
NEEDS = []
N_REGULAR = 20
CELLS_PER = 0
SEED = 20261102

# Step 2: seven axes, the first (the child's age) dealt in turn; the record-keeping habit is the tool-habit axis.
AGE = ["6-11 months, milk feeds plus first solid foods", "12-23 months, three meals plus snacks", "2-3 years",
       "4-6 years"]
EATING = ["accepts most foods offered", "picky right now, refusing many new foods, a phase many children outgrow",
          "has eaten only a narrow set of foods for a long time"]
DIET = ["no allergies and no required diet", "allergic to one food", "allergic to several foods",
        "the family keeps a vegetarian diet"]
FEEDERS = ["only the parents", "a grandparent or another relative on some days", "a childcare center on weekdays",
           "a paid carer at home on some days"]
STYLE = ["sets clear expectations and follows the child's cues",
         "sets firm rules and expects the child to eat what is served",
         "follows the child's wishes and rarely pushes", "leaves the child to it and does not structure meals much"]
TIME = ["unhurried", "often short of time and wants meals done quickly",
        "has stressful days when meals turn into pressure to eat and less home-made food"]
HABIT = {  # Rooksby et al., CHI 2014; Epstein et al., UbiComp 2015
    "directive": "records toward a goal, such as getting the child to eat vegetables",
    "documentary": "keeps a record of what happened for its own sake",
    "diagnostic": "records to find the cause of a problem, such as a rash or refusals",
    "lapsing": "means to record but often forgets or skips entries",
}
AXES = (
    ("child_age", "The child's age and feeding stage", AGE),
    ("eating", "How the child eats", EATING),
    ("diet", "Allergies or a required diet", DIET),
    ("feeders", "Who else feeds the child", FEEDERS),
    ("style", "How they feed the child", STYLE),
    ("time", "Time pressure around meals", TIME),
    ("habit", "How they keep records of the child's eating", list(HABIT)),
)


def allowed(axis: str, age: str) -> list[str]:
    if axis == "eating" and age == AGE[0]:
        return EATING[:2]  # a long-standing narrow diet is not a stage of a baby starting solid foods
    return {"eating": EATING, "diet": DIET, "feeders": FEEDERS, "style": STYLE, "time": TIME,
            "habit": list(HABIT)}[axis]


LEAD_TRAITS = []
LEAD_FIRST = []
FIRST_TODAY = "2026-10-19"

# Step 2: the profile card.
PROFILE_STUDY = ("how caregivers in the United States keep track of a young child's meals and of how the child takes "
                 "to foods")
WEEK_ROUTINE = "the child's meal and snack times and who feeds the child when"
HOUSEHOLD_SPLIT = "who else feeds the child"
HABIT_NOTES = ("how they note down what the child ate and how it went, in their own practical terms, and how their "
               "notes are phrased (terse or detailed, exact or approximate)")

# Step 3: the four-week log. Toddlers and preschoolers eat three meals and two or three snacks a day; caregivers
# often stop offering a new food after three to five tries; real food records have gaps, mostly from forgetting.
APP_EVENTS = ("suggesting a food to offer next, checked against the child's allergies and required diet, or showing "
              "whether a meal record was saved")
HABIT_USE = ("someone who records toward a goal records the foods that matter to it closely, someone who keeps a "
             "record logs many meals plainly, someone looking for a cause records reactions and possible reasons in "
             "detail, and someone who often forgets leaves gaps of days and fills some in later")
LOG_LINES = (90, 180)
SAID_MIX = ("setting up the child's basics, allergies and required diet, the family's food choices and the foods the "
            "child already accepts in the first days; then meals to record (what was served at which meal and where, "
            "how the child took each food or part of it, and sometimes why a food was hard); corrections; and what to "
            "do with the app's suggestions (keep, drop, look at again, plan for a meal, note that it was tried)")
LOOSE_ENDS = ("many meals and snacks are never recorded, a meal is left as an unfinished draft and finished later or "
              "never, an entry is corrected later, a record is deleted, a detail of the child's profile is updated")
OPEN_AT_END = "a few meals are still unfinished drafts and several kept suggestions have not been tried yet"
PLAIN_WORDS = "a draft meal, a saved suggestion, a meal photo"

# Step 4: the moments of today.
N_MOMENTS = 15

# Steps 2-6: the words for the study, the app and what people keep in it.
STUDY = "how caregivers in the United States keep track of a young child's meals and of how the child takes to foods"
APP = "child-feeding app"
AN_APP = "a child-feeding app"
APPS = None  # step 5 does not run for this category
ASSISTANT = "assistant in their child-feeding app"
THINGS = "child's meal records"
ITEMS = "records"
ITEM = "record"
AN_ITEM = "a record"
TOPIC = "the child's meals and foods and what the app holds about them"

# Steps 5-6: examples in the checking calls' instructions.
OPTIONS_EXAMPLE = None  # step 5 does not run for this category
OVERRIDES = ("a meal is edited, finished from a draft or deleted, the child's details change, and a suggestion is "
             "kept, dismissed or tried")
EITHER_OR = "Did she eat the carrots, or only taste them?"
EITHER_OR_OPTION = "only tasted"
PLAIN_OR = "Has he had egg or peanut this week?"
READ_COVERS = "every meal or only some, a dish or its ingredients too, snacks as meals or not"
READ_RECORDED = ("as a food of a meal or as one of its ingredients; as how the child took it or in a note; as an allergy "
                 "or as a family food choice; as a draft or as a saved meal")
READ_MEANS = ('"last week" as the last seven days or the calendar week; "dinner" as the meal type or the evening; '
              '"a new food" as never offered before or never yet accepted')
READ_COUNTS = "tasted but spat out, a draft never finished, a suggestion kept but never tried"
