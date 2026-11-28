"""The personal-finance category (../users/README.md and ../requests/README.md, 개인 재정 관리 범주): the virtual users
and the request set of Firefly III, which hypotheses 1 and 2 use. The usage purposes, the persona axes and the lead
users come from studies that observed, interviewed or kept diaries with people managing their money, with
frequencies from a digital assistant's reminder logs, an expense-tracking app's logs and a national survey; the
budgeting-habit axis takes that survey's types of people; the feature list comes from the official help centers of
Google Play personal finance apps with 10M+ installs, Firefly III not among them. The sources and the passages each
value rests on are recorded in ../users/results.md §개인 재정 관리 범주. What each slot is and where it is used is in
__init__.py (SLOTS).
"""

# Where its virtual users, its request set and its hand-made feature list are, relative to experiments/; under the
# to-do category's folders, as SLOTS says a new category's go, so no file of the to-do category is touched. Steps 1-6
# write the two folders; the feature list is in place.
USERS_DATA = "shared/users/data/finance"
REQUESTS_DATA = "shared/requests/data/finance"
APP_FEATURES = "shared/users/data/finance/app_features.json"

# Step 1: 30 regular users and 4 lead users (one per trait below), 16 request types each, as in the to-do category.
N_REGULAR = 30
CELLS_PER = 16
SEED = 20261102

# Step 1: twelve app-independent purposes people keep track of money for. Each cites the field studies or logs it
# comes from; the English wording is what the request writer sees. No app, feature or field name appears here, and no
# four-word run of a purpose's name or description is in a feature description of APP_FEATURES.
NEEDS = [
    {"id": "record", "name": "write it down",
     "desc": "note down money that went out or came in as it happens, with what it was for",
     "sources": "intricate records of expenses in books, diaries, ledgers or spreadsheets (Vines 2014); a monthly "
                "notebook of expenses, amounts noted after the fact and in advance (Kaye 2014); detailed entries of "
                "expenses in books (Vyas 2016); extensive record keeping (Lewis 2019)"},
    {"id": "sort", "name": "sort by kind",
     "desc": "sort spending and income into kinds or labels of their own, and change how something is sorted",
     "sources": "a wall organizer whose sections are labelled by kind of money matter, relabelled and added to over "
                "time (Vyas 2016); bank cards labelled for personal or business spending, and quitting a tool over "
                "its automatic categories (Kaye 2014); 83 categories 12 diarists made when the study asked them to "
                "sort their transactions (Lewis 2019); over 90% of people who budget track their spending within "
                "categories, in a national survey (Zhang 2022)"},
    {"id": "check", "name": "check where things stand",
     "desc": "check balances and the latest transactions, and spot anything wrong or unexpected",
     "sources": "8 of 14 checked their balance daily or several times a week, looking over the last transactions "
                "for anomalies (Kaye 2014); daily checks that bills went out and wages came in (Vines 2014); "
                "monitoring balances and incomings, and for fraud (Barros Pena 2021)"},
    {"id": "budget", "name": "divide up money ahead",
     "desc": "decide ahead how much money goes to each kind of spending for a while, watch what remains for each, and "
             "shift money from one use to another",
     "sources": "dividing up income into categories to plan spending, and money in jars, piles or a separate account "
                "for each kind of bill (Vines 2014); cash envelopes holding set amounts for labelled uses, reviewed "
                "and moved between (Vyas 2016); pots of money, separated allocations money is added to and taken from "
                "(Kaye 2014); allocating money before spending it (Perry 2018); earmarking in separate accounts "
                "(Barros Pena 2021); in one expense-tracking app's logs, 6% of a sample of 1,643 users set a monthly "
                "budget, and 42% of a separate sample of 1,388 users who had set budgets changed them (Zhang 2024)"},
    {"id": "bills", "name": "pay bills on time",
     "desc": "keep on top of when each bill has to be paid, choose which to pay first and which to put off, and note "
             "when one is settled",
     "sources": "monthly important dates, prioritising and delaying bills (Vines 2014); bills entered in a book with "
                "their due dates and highlighted once paid (Vyas 2016); checking the balance to make sure the bills "
                "can be paid (Kaye 2014); paying rent, bills or a phone bill among recurring chores in a digital "
                "assistant's reminders (Graus 2016)"},
    {"id": "regular", "name": "regular payments and subscriptions",
     "desc": "keep an eye on money that comes in or goes out at set times, like wages, rent, direct debits and "
             "subscriptions, and cancel what is no longer wanted",
     "sources": "keeping track of standing orders and direct debits (Lewis 2019); direct debits and a fortnightly "
                "automatic transfer (Vyas 2016); a cancelled licence saving 12 pounds a month (Vines 2014); checking "
                "direct debit dates (Barros Pena 2021); cancelling streaming services among one-off chores in a "
                "digital assistant's reminders (Graus 2016)"},
    {"id": "save", "name": "save toward something",
     "desc": "put money by for something they want or for hard times, and check how much has built up",
     "sources": "goal-oriented systems, saving for a holiday or a house, a monthly buffer (Vyas 2016); a savings "
                "safety net, saving toward gifts or holidays, records showing how much they were saving (Vines "
                "2014); saving for a rainy day, a property or a child (Lewis 2019); saving for a marriage (Kaye "
                "2014)"},
    {"id": "owe", "name": "what they owe and are owed",
     "desc": "keep tabs on card balances, loans and debts between them and other people, and pay them off",
     "sources": "due date, monthly payment and balance owed, paying off student debt, timing card payments (Kaye "
                "2014); borrowing from and repaying family and friends was commonplace (Lewis 2019); debt repayment "
                "plans (Barros Pena 2021)"},
    {"id": "others", "name": "money with other people",
     "desc": "share costs, accounts or records with a partner, family or housemates, and handle money for someone "
             "else",
     "sources": "nearly everyone managed someone else's money (Kaye 2014); joint accounts and collaborative family "
                "finances (Vyas 2016); one housemate collects and pays the shared rent (Lewis 2019); a ledger kept "
                "for a couple (Vines 2014); a partner taking over the money (Barros Pena 2021)"},
    {"id": "look_back", "name": "look back at spending",
     "desc": "look back at where money went over a period, compare it with before, and find what to cut",
     "sources": "checking whether outgoings grew over time to save more (Vines 2014); looking back at ten days of "
                "diary spending and a breakdown of money in and out, both prompted by the study (Lewis 2019); "
                "comparing projected and actual each month (Vyas 2016)"},
    {"id": "plan", "name": "plan ahead",
     "desc": "work out whether money will last until the next payment comes in, and plan for coming costs and "
             "events",
     "sources": "planning ahead mattered to all participants, wanting to see future scenarios (Vines 2014); what is "
                "coming up in the next week or two, projected spending (Barros Pena 2021); budgeting for coming "
                "birthdays and for forecast income (Vyas 2016); a wedding budget, fear of the future (Kaye 2014)"},
    {"id": "proof", "name": "check records and keep proof",
     "desc": "check their records against statements, and keep receipts and papers for claims or taxes",
     "sources": "receipts kept to tick off against statements, monthly cross-checks (Vines 2014); receipts kept for "
                "tax and for claiming expenses back (Vyas 2016); payments matched to records each month, a year of "
                "business expenses gathered for a tax preparer (Kaye 2014); submitting expenses among chores in a "
                "digital assistant's reminders (Graus 2016)"},
]

# Step 2: six persona axes, the first (life stage) dealt in turn. The budgeting habit is the types of Zhang, Sussman,
# Wang-Ly and Lyu (How Consumers Budget, J. Econ. Behav. Organ. 2022), whose survey of 3,826 US adults sorted each
# person into one type, those who keep a budget (formally, written down or on a website, or informally, in their
# head), those who kept one before but not now, and those who never have; one value per person follows that survey.
# Income, household, how tight money is and who money is handled with follow the field studies: Kaye et al. and
# Vines et al. (CHI 2014), Vyas et al. (CSCW 2016), Lewis and Perry (CHI 2019) and Barros Pena et al. (CHI 2021).
LIFE = ["university student", "early-career adult", "parent raising young kids",
        "middle-aged adult caring for aging parents", "retired"]
INCOME = ["a regular monthly salary", "irregular income from freelance, gig or self-employed work",
          "a pension or state benefits", "student loans, family support or part-time pay"]
HOUSE = ["lives alone", "lives with a partner", "lives with kids", "shares a home with housemates",
         "lives in a multi-generation household"]
SLACK = ["comfortable, with savings to fall back on", "gets by from month to month with little left over",
         "tight, often running short before the next money comes in"]
HABIT = {  # Zhang, Sussman, Wang-Ly and Lyu, J. Econ. Behav. Organ. 2022
    "formal-budgeter": "keeps a budget, and keeps it formally: written down, or on a website or in an app",
    "informal-budgeter": "keeps a budget informally, in their head rather than written down",
    "former-budgeter": "kept a budget in the past but does not keep one now",
    "never-budgeted": "has never kept a budget",
}
SHARE = ["keeps their own money to themselves", "pools some money with a partner or family",
         "splits costs and lends or borrows with housemates, friends or family",
         "also looks after money for someone else, such as a parent, a child or a partner"]
AXES = (
    ("life_stage", "Life stage", LIFE),
    ("income", "How money comes in", INCOME),
    ("house", "Household", HOUSE),
    ("slack", "How tight money is", SLACK),
    ("habit", "Whether and how they keep a budget", list(HABIT)),
    ("share", "Who they handle money with", SHARE),
)


def allowed(axis: str, life: str) -> list[str]:
    if axis == "income":
        if life == "university student":
            return ["student loans, family support or part-time pay"]
        if life == "retired":
            return ["a pension or state benefits", "irregular income from freelance, gig or self-employed work"]
        return [i for i in INCOME if i != "student loans, family support or part-time pay"]
    if axis == "house":
        if life == "university student":
            return ["lives alone", "lives with a partner", "shares a home with housemates",
                    "lives in a multi-generation household"]
        if life == "early-career adult":
            return ["lives alone", "lives with a partner", "shares a home with housemates"]
        if life == "parent raising young kids":
            return ["lives with kids", "lives in a multi-generation household"]
        if life == "retired":
            return ["lives alone", "lives with a partner", "lives in a multi-generation household"]
        return ["lives alone", "lives with a partner", "lives with kids", "lives in a multi-generation household"]
    return {"slack": SLACK, "habit": list(HABIT), "share": SHARE}[axis]


# Lead users: s1_design.py draws a lead user's life stage from LEAD_FIRST and every later axis at random from
# allowed(), and allowed() cannot tell a lead user from a regular one, so each trait is worded to fit every value it
# can be drawn with (each trait against each value: ../users/results.md §개인 재정 관리 범주).
LEAD_TRAITS = [
    ("Money reaches them from several sources on top of any main income, such as side jobs, things they resell or "
     "clients they bill, and they keep the money and costs of that side work apart from their own, ready for their "
     "tax return."),
    ("Other people rely on them to handle money: they look after the accounts and bills of a relative, or collect "
     "and pay the shared costs of the people they live with."),
    ("A sudden change, such as losing work, a partner losing work, the death of a partner or an illness in the "
     "family, or a separation, has just upset their money, and until it settles they decide each week which bills "
     "and costs to pay first, which can wait and how much to take from any savings."),
    ("They have just started keeping strict track of their money: they enter every card payment and cash withdrawal "
     "by hand each day and tick each one off against their bank's records."),
]
LEAD_FIRST = list(LIFE)
FIRST_TODAY = "2026-10-19"

# Step 2: the profile card.
PROFILE_STUDY = "how people in the United States keep track of their money in their personal and household lives"
WEEK_ROUTINE = "when money comes in and goes out (paydays, rent and bill dates, regular shopping)"
HOUSEHOLD_SPLIT = "how money and shared costs are handled among them"
HABIT_NOTES = ("how they budget, if they do, and how they note down and keep track of money, in their own practical "
               "terms, and how their notes are phrased (amounts exact or rounded, dates in words or exact, terse or "
               "detailed)")

# Step 3: the four-week log.
APP_EVENTS = ("a bill coming due, a regular payment being entered on its date, a warning that a spending limit is "
              "nearly used up, or a change made by someone they share accounts with")
HABIT_USE = ("someone who keeps a formal budget keeps limits for kinds of spending written down or in an app and "
             "checks their spending against them, someone who budgets informally keeps such limits in their head, "
             "someone who kept a budget before keeps none now, and someone who has never kept a budget sets no "
             "limits; what else they enter in the app, and how they sort it, follows the rest of their profile")
LOG_LINES = (90, 180)
SAID_MIX = ('spending as it happens (often terse, like "coffee 4.50" or "groceries about 60"), money coming in, bills '
            "and when they are due, money set aside for something, money moved between accounts, costs split with "
            "someone or paid back, corrections to amounts, dates or kinds, and notes they want kept (what a payment "
            "was for, a receipt)")
LOOSE_ENDS = ("some spending is never noted or noted days later, an amount is corrected, a bill is paid late or put "
              "off, and money owed between them and someone else is still outstanding")
OPEN_AT_END = ("a few bills are still to be paid, some money owed between them and others is still outstanding, and "
               "this month's spending limits and any savings goals are only partly used or reached")
PLAIN_WORDS = "a spending limit for a kind of spending, a regular payment, a savings target"

# Step 4: the moments of today.
N_MOMENTS = 15

# Steps 2-6: the words for the study, the app and what people keep in it.
STUDY = "how people in the United States keep track of their personal finances"
APP = "personal finance app"
AN_APP = "a personal finance app"
APPS = "personal finance apps"
ASSISTANT = "finance assistant"
THINGS = "finances"
ITEMS = "entries"
ITEM = "entry"
AN_ITEM = "an entry"
TOPIC = "their money: spending, income, bills, budgets, savings and what they owe or are owed"

# Steps 5-6: examples in the request writer's and the checking calls' instructions.
OPTIONS_EXAMPLE = "groceries or eating out?"
OVERRIDES = ("amounts get corrected, entries get re-sorted, split or deleted, bills get paid or put off, and money "
             "gets moved, paid back or refunded")
EITHER_OR = "Did I already pay the electric bill, or is it still due?"
EITHER_OR_OPTION = "still due"
PLAIN_OR = "Did I spend anything on taxis or parking this week?"
READ_COVERS = ("every account or only one, a split payment as one entry or as its parts, transfers between their own "
               "accounts or not")
READ_RECORDED = ("as a kind of spending, a tag or a note; in one account or another; as a bill, a regular payment or "
                 "a one-off")
READ_MEANS = ('"this month" as the calendar month or since payday; "what I have left" as the account balance or what '
              'is left of a spending limit; "last week"')
READ_COUNTS = "a refund, a transfer between their own accounts, a pending payment, money someone still owes them"
