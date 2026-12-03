"""Condition 2 of experiment 1 for Tasks.org (../../../../../REQUIREMENTS.md §평가 1a): the port of Tasks.org 4.6.8
extended by the user stories Figure 2's red line counts at the half-way release (this folder's app.json), built as
condition 3's app is. pgapp._load_condition2 calls spec() with condition 3's entry: the two apps extend the same base
port on the same cluster and environment (pg_env.py). Condition 3's entry names no table (one local account, user 1,
and nothing to register, look up or clean; the template is the mirror of a fresh install), so the app, its step-3 run,
its template and a finish step change.

Final at step-4 run 20261204-025255-all (96 of 106 stories; the 11 failed criteria are tests, criteria and the agent,
and two stories no state can serve: deletions made on another device, and an import from a file on the phone), all
85 rules passing, its step 3 at 20261204-025253-deploy.
"""
from __future__ import annotations

import dataclasses

THREE = "tasksorg_c2n/4.6.8-redline/step3/20261204-025253-deploy"

# F081 (Jordan changed the shared Groceries list's color from yellow to light green) has a place in this app,
# tasksorg.lists.color, which the account's sync app writes as the person. The insert code skipped it as "nothing to put
# in: a sharee's color change is Jordan's own view", a reading the state spec does not give (its lists.color and access
# texts say nothing of the kind), and the insert check agreed, so the start held yellow while the facts end at light
# green (README §초기 상태: every condition starts from the same facts). tasksorg_c2_groceries_color makes that write at
# F081's moment. Light green is Material's #8bc34a, the hex the check SELECT writer took for it (checks.c2n, U1-038).
# Agent default 2026-12-04, 사용자 확인 전.
GROCERIES_LIGHT_GREEN = "#8bc34a"


def tasksorg_c2_groceries_color(c, db, moment_of):
    """The color change of F081 as the person's write at its moment. Returns what it did."""
    from pgapp import Writes  # noqa: PLC0415 - pgapp imports this file after it is built
    with Writes(c, db) as w:
        person = c.interface(db, c.person)
        try:
            w.set(moment_of("F081"))
            person.execute("UPDATE tasksorg.lists SET color = '%s' WHERE name = 'Groceries' AND deleted = 0"
                           % GROCERIES_LIGHT_GREEN)
        finally:
            person.close()
    return {"facts": ["F081"], "color": GROCERIES_LIGHT_GREEN}


def spec(c3):
    return dataclasses.replace(
        c3,
        app_json="apps/tasksorg/c2n/app.json",
        three=THREE,
        template="ss_tasksorg_c2_tmpl",
        snapshot="apps/tasksorg/c2n/pg_env.py",
        finish=tasksorg_c2_groceries_color,
    )
