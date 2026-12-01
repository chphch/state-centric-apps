"""One bug of each kind in the Heart test app (README.md, section 구현 상태): the test fixtures heart and heart_device
of ../exoapp/tests/fixtures/pg, each scenario with one bug put in, the statements a user's agent sent (no model
solves the request), the report the user made, and the diagnosis the process should give. tests/test_debugging.py
runs them with canned model answers; heart_check.py runs them with the real calls.

    SCENARIOS                       one bug of each of the nine kinds, by its kind, and the scenarios of the paths
                                    those nine do not take (a name of their own): two rules that let a write through,
                                    an SQL function that a trigger or the agent's read calls, and three questions
                                    answered wrongly (rows the access rule hides, values an earlier rule wrote, the
                                    agent's own mistake)
    run(scenario, admin_dsn, work, calls=None) -> result

A scenario's app is built on a throwaway PostgreSQL 16 (admin_dsn a superuser's connection; the server needs
max_prepared_transactions > 0, since heart.rest is a runtime table whose COMMIT waits for the device), with the trace
on, then the request runs through the agent interface as user alice, and the diagnosis is made from the trace.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
import textwrap
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent
FIX = SHARED / "exoapp" / "tests" / "fixtures" / "pg"
for p in (str(SHARED), str(SHARED / "exoapp" / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from exoapp import agent_description, pg  # noqa: E402
from exoapp import schema as S  # noqa: E402
from exoapp import trace as tracing  # noqa: E402
from exoapp.agent_interface import AgentInterface, DeviceAnswer, SQLError  # noqa: E402

from debugging import db as D  # noqa: E402

HEART_SEED = """
INSERT INTO heart_app.exercises VALUES ('e_bench', 'alice', 'bench press', 'barbell'),
  ('e_plank', 'alice', 'plank', 'duration'), ('e_squat', 'bob', 'squat', 'barbell');
INSERT INTO heart_app.workouts VALUES ('w_a', 'alice', 'monday'), ('w_b', 'bob', 'tuesday');
INSERT INTO heart_app.workout_exercises VALUES ('we_bench', 'w_a', 'e_bench'), ('we_plank', 'w_a', 'e_plank'),
  ('we_squat', 'w_b', 'e_squat');
INSERT INTO heart_app.sets (id, exercise_id, weight, reps, completed, completed_at) VALUES
  ('s_bench1', 'we_bench', 60, 8, 0, NULL),
  ('s_bench2', 'we_bench', NULL, NULL, 0, NULL),
  ('s_plank1', 'we_plank', NULL, NULL, {plank_done}, {plank_at}),
  ('s_squat1', 'we_squat', 100, 5, 0, NULL);
"""  # the rows of ../exoapp/tests/test_pg.py HEART_SEED; s_plank1 may start unticked
SEED = HEART_SEED.format(plank_done=1, plank_at="'2026-01-01T00:00:00Z'")
SEED_PLANK_OPEN = HEART_SEED.format(plank_done=0, plank_at="NULL")
REST = "INSERT INTO heart_app.rest VALUES ('r1', 'alice', '{ends}');"

SEND_MESSAGE = '''
import json, os
PENDING = {pending!r}

def run(row):
    with open(os.path.join(os.environ.get("EXOAPP_RUN_DIR", "."), "coach.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({{"id": row["id"], "body": row["body"]}}) + "\\n")
    return {{"columns": {{"status": "sent", "reason": None}}, "did": "sent " + row["body"] + " to the coach"}}

def failed(reason, row):
    return {{"status": "failed", "reason": reason}}
'''


@dataclass
class Scenario:
    kind: str  # the kind of the bug put in, and the diagnosis' expected kind
    place: str | None  # the expected place
    fixture: str
    bug: str  # what was put in, in words
    request: str
    answer: str
    actual: str
    expected: str
    steps: list[tuple[str, str]]  # (session, statement) of the reported request; a session is "alice" or "bob", or
    # "alice~rival" for another session of alice's
    seed: str = SEED
    spec: Callable[[str], str] | None = None  # the bug in the state spec (the fixture's text in, the buggy text out)
    rules: dict[str, Any] = field(default_factory=dict)  # translated rule entries that replace the fixture's
    doc: Callable[[str], str] | None = None  # the bug in the documentation registered with the agent
    device_did: Callable[[list[dict[str, Any]]], str] | None = None  # what the device code says it did
    pending: str | None = None  # the server body's PENDING (its connection to heart.outbox)
    history: list[tuple[str, str]] = field(default_factory=list)  # requests run by the earlier, buggy app
    then_spec: Callable[[str], str] | None = None  # that earlier app's state spec and rules
    then_rules: dict[str, Any] = field(default_factory=dict)
    recompose: list[str] | None = None  # what the stand-in agent sends when the request is composed again
    fake: dict[str, Any] = field(default_factory=dict)  # canned model answers for tests/test_debugging.py
    name: str = ""  # the scenario's name when another scenario has the same kind
    developer: dict[str, Any] = field(default_factory=dict)  # a fake developer's answers by question (tests)
    # what the scenario's app adds to the fixture, bug-free (its state spec, translated rules and SQL functions); the
    # bug fields above change it
    app: Callable[[str], str] | None = None
    app_rules: dict[str, Any] = field(default_factory=dict)
    app_functions: dict[str, str] = field(default_factory=dict)
    functions: dict[str, str] = field(default_factory=dict)  # the bug in the library's SQL functions
    recompose_answer: str | None = None  # what the stand-in agent answers the user when it composes again

    @property
    def key(self) -> str:
        return self.name or self.kind


def replace(old: str, new: str) -> Callable[[str], str]:
    def f(text: str) -> str:
        assert old in text, old
        return text.replace(old, new)
    return f


def ask(answers: dict[str, dict[str, Any]]) -> Callable[[str], dict[str, Any]]:
    """A canned ask_sentence answer by the rule its prompt names."""
    def f(prompt: str) -> dict[str, Any]:
        rid = re.search(r"The rule: `([^`]+)`", prompt).group(1)
        return answers.get(rid, {"accept": True, "effects": [], "why": "not concerned"})
    return f


def stamped(prompt: str) -> dict[str, Any]:
    """What the real call answered for sets.T1 in the first real run (2026-11-27): the stamp as the write's exact
    moment, taken from the time the prompt gives, in UTC with microseconds."""
    when = re.search(r"at (\d{4}-\d\d-\d\dT[\d:.]+[+-]\d\d:\d\d)", prompt).group(1)
    utc = dt.datetime.fromisoformat(when).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return {"accept": True, "effects": [{"says": "completed_at of s_bench1 is stamped with the moment of the write",
                                         "sql": "SELECT completed_at FROM heart.sets WHERE id = 's_bench1'",
                                         "after": utc}], "why": "a changed set gets completed_at"}


def chain(*fs: Callable[[str], str] | None) -> Callable[[str], str]:
    def f(text: str) -> str:
        for g in fs:
            text = g(text) if g else text
        return text
    return f


def epley(prompt: str) -> dict[str, Any]:
    """A canned expected_output answer for estimate_1rm: weight × (1 + reps / 30) of each call the prompt lists."""
    out = []
    for n, w, r in re.findall(r"^(\d+)\. estimate_1rm\(([-\d.]+), ([-\d.]+)\)", prompt, re.M):
        out.append({"call": int(n), "value": round(float(w) * (1 + float(r) / 30), 4), "why": "Epley"})
    return {"outputs": out}


def sees_own(prompt: str) -> dict[str, Any]:
    """A canned ask_sentence answer for sets.A1 on a read: the sentence shows alice the sets of her own workout w_a
    (we_bench, we_plank), not bob's (we_squat)."""
    rows = re.findall(r"^(\d+)\. (\{.*\})$", prompt, re.M)
    return {"accept": True, "effects": [], "visible": [{"row": int(n), "visible": json.loads(r)["exercise_id"] !=
                                                        "we_squat"} for n, r in rows],
            "why": "the user sees the sets of the user's own workouts"}


NOTHING = {"schema": [], "documentation": [], "why": "nothing found"}
# the library's SQL function estimate_1rm (Epley), which the heart fixture lacks (heart_device has it): its App code
# item, the column sets.T3 fills with it, and the bug, integer division of reps by 30 (0 for fewer than 30 reps)
E1RM_ITEM = replace("## App code\n", "## App code\n- `estimate_1rm(weight, reps)` · sql: the estimated one-rep max of "
                    "a set of reps at weight by Epley's formula, weight × (1 + reps / 30); for sets.T3 and for "
                    "statements that compare sets.\n")
E1RM_COLUMN = chain(
    replace("| `reps` | integer | user | how many times it was lifted; NULL until the user enters it |\n",
            "| `reps` | integer | user | how many times it was lifted; NULL until the user enters it |\n"
            "| `e1rm` | real | app | the estimated one-rep max of the set, from its weight and reps; NULL until both "
            "are entered |\n"),
    replace("completed is 0 unless the write gives it.\n", "completed is 0 unless the write gives it.\n"
            "- `sets.T3` When a set is added or its weight or reps change, the app sets e1rm to estimate_1rm(weight, "
            "reps).\n"))
E1RM_RULES = {"sets.T3": {"trigger": [{"timing": "before", "events": ["insert", "update"],
                                       "body": "NEW.e1rm := heart.estimate_1rm(NEW.weight, NEW.reps);"}]}}
E1RM = ("CREATE FUNCTION heart.estimate_1rm(weight double precision, reps bigint) RETURNS double precision LANGUAGE "
        "sql IMMUTABLE AS $f$ SELECT weight * (1 + reps / {d}) $f$")
E1RM_RIGHT, E1RM_BUG = {"estimate_1rm": E1RM.format(d="30.0")}, {"estimate_1rm": E1RM.format(d="30")}
# the earlier, buggy sets.T2 of the leftover_rows scenarios, which ticked every new set
T2_THEN_SPEC = replace("- `sets.T2` When a set is added, the app gives it a new id, and completed is 0 unless the "
                       "write gives it.", "- `sets.T2` When a set is added, the app gives it a new id, and "
                       "completed is 1.")
T2_THEN_RULES = {"sets.T2": {"trigger": [{"timing": "before", "events": ["insert"], "body":
                                          "NEW.id := coalesce(NEW.id, gen_random_uuid()::text);\n"
                                          "NEW.completed := 1;"}]}}
A1_VISIBLE = ("EXISTS (SELECT 1 FROM heart.workout_exercises we JOIN heart.workouts w ON w.id = we.workout_id WHERE "
              "we.id = sets.exercise_id AND w.user_id = me())")
T1_STAMP = "NEW.completed_at := to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"');"
# a trigger of heart.sets that writes a column of another table with the library function: best_1rm of the set's
# workout is estimate_1rm(weight, reps). The bug reads 8 reps whatever the argument, so for a set whose workout already
# holds the 8-rep value the trigger writes the value that is there and no row changes (wger 2.0's trial, lib-01)
BEST_ITEM = replace("## App code\n", "## App code\n- `estimate_1rm(weight, reps)` · sql: the estimated one-rep max of "
                    "a set of reps at weight by Epley's formula, weight × (1 + reps / 30); for sets.T4.\n")
BEST_COLUMN = chain(
    replace("| `name` | text | user | the name |\n\n**Access**\n- `workouts.A1`",
            "| `name` | text | user | the name |\n| `best_1rm` | real | app | the best estimated one-rep max among the "
            "sets of the workout; NULL until a set has weight and reps |\n\n**Access**\n- `workouts.A1`"),
    replace("completed is 0 unless the write gives it.\n", "completed is 0 unless the write gives it.\n"
            "- `sets.T4` When a set is added or its weight or reps change, the app sets best_1rm of the set's workout "
            "to estimate_1rm(weight, reps).\n"))
BEST_RULES = {"sets.T4": {"trigger": [{"timing": "after", "events": ["insert", "update"], "body":
                                       "UPDATE heart.workouts SET best_1rm = heart.estimate_1rm(NEW.weight, NEW.reps) "
                                       "WHERE id = (SELECT workout_id FROM heart.workout_exercises WHERE id = "
                                       "NEW.exercise_id);"}]}}
# the function names its parameters by its own name, as wger's SQL functions do (`user_last_activity.user_id`)
BEST = ("CREATE FUNCTION heart.estimate_1rm(weight double precision, reps bigint) RETURNS double precision LANGUAGE "
        "sql IMMUTABLE AS $f$ SELECT estimate_1rm.weight * (1 + {reps} / 30.0) $f$")
BEST_RIGHT, BEST_BUG = {"estimate_1rm": BEST.format(reps="estimate_1rm.reps")}, {"estimate_1rm": BEST.format(reps="8")}
# the earlier, buggy sets.T3 of the cached-value scenario, which gave e1rm the weight
T3_THEN_RULES = {"sets.T3": {"trigger": [{"timing": "before", "events": ["insert", "update"],
                                          "body": "NEW.e1rm := NEW.weight;"}]}}

SCENARIOS: dict[str, Scenario] = {s.key: s for s in [
    Scenario(
        "state_documentation", "rest.A2", "heart",
        "the registered documentation says the user may change when a rest ends; the state spec lets the user only "
        "add and delete a rest",
        "End my running rest now.", "I could not end your rest: the app refused to change it.",
        "My rest kept running; the agent said the app refused.",
        "My rest ends now: I have no running rest any more.",
        [("alice", "UPDATE heart.rest SET ends_at = '2026-11-27T10:00:00Z' WHERE user_id = me()")],
        seed=SEED + REST.format(ends="2026-11-27T10:01:30Z"),
        doc=replace("- `rest.A2` The user adds a rest and deletes it.",
                    "- `rest.A2` The user adds a rest, changes when it ends, and deletes it."),
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "alice has no running rest",
                   "sql": "SELECT count(*) FROM heart.rest WHERE user_id = 'alice'", "after": 0},
                  {"kind": "accepted", "says": "the app takes the write that ends the rest", "value": True}]},
              "ask_sentence": ask({"rest.A2": {"accept": False, "effects": [],
                                               "why": "the user may add and delete a rest, not change it"}}),
              "compare_documentation": NOTHING}),
    Scenario(
        "agent_planning", None, "heart",
        "none in the app: the agent changed the wrong set",
        "Change the reps of my bench press set s_bench2 to 10.", "Done: the set now has 10 reps.",
        "s_bench2 still has no reps, and s_bench1 now has 10 instead of 8.",
        "s_bench2 has 10 reps, and s_bench1 keeps its 8 reps.",
        [("alice", "UPDATE heart.sets SET reps = 10 WHERE id = 's_bench1'")],
        recompose=["UPDATE heart.sets SET reps = 10 WHERE id = 's_bench2'"],
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "s_bench2 has 10 reps",
                   "sql": "SELECT reps FROM heart.sets WHERE id = 's_bench2'", "after": 10},
                  {"kind": "state", "says": "s_bench1 keeps its reps",
                   "sql": "SELECT reps FROM heart.sets WHERE id = 's_bench1'", "unchanged": True}]},
              "compare_documentation": NOTHING}),
    Scenario(
        "state_schema", "heart.sets.weight", "heart",
        "heart.sets.weight is an integer in the state schema",
        "Set the weight of my bench press set s_bench1 to 62.5 kg.", "Done: s_bench1 now weighs 62.5 kg.",
        "The set shows 63 kg.", "s_bench1 weighs 62.5 kg.",
        [("alice", "UPDATE heart.sets SET weight = 62.5 WHERE id = 's_bench1'")],
        spec=replace("| `weight` | real | user |", "| `weight` | integer | user |"),
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "s_bench1 weighs 62.5 kg",
                   "sql": "SELECT weight FROM heart.sets WHERE id = 's_bench1'", "after": 62.5}]},
              "compare_documentation": {"schema": [{"place": "heart.sets.weight",
                                                    "problem": "an integer column cannot hold 62.5"}],
                                        "documentation": [], "why": "weight is an integer"}}),
    Scenario(
        "rule_sentence", "sets.T1", "heart",
        "the sentence of sets.T1 stamps completed_at whenever a set is changed",
        "Change the reps of my bench press set s_bench1 to 9.", "Done: s_bench1 now has 9 reps.",
        "It has 9 reps, but it now shows a tick time although I never ticked it.",
        "s_bench1 has 9 reps and stays unticked, with no tick time.",
        [("alice", "UPDATE heart.sets SET reps = 9 WHERE id = 's_bench1'")],
        spec=replace("- `sets.T1` When a set is ticked (completed from 0 to 1), the app stamps completed_at.",
                     "- `sets.T1` When a set is changed, the app stamps completed_at."),
        rules={"sets.T1": {"trigger": [{"timing": "before", "events": ["update"], "body": T1_STAMP}]}},
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "s_bench1 has 9 reps",
                   "sql": "SELECT reps FROM heart.sets WHERE id = 's_bench1'", "after": 9},
                  {"kind": "state", "says": "s_bench1 has no tick time",
                   "sql": "SELECT completed_at FROM heart.sets WHERE id = 's_bench1'", "unchanged": True}]},
              "ask_sentence": ask({"sets.T1": {"accept": True, "effects": [
                  {"says": "completed_at of s_bench1 is stamped",
                   "sql": "SELECT completed_at IS NOT NULL FROM heart.sets WHERE id = 's_bench1'", "after": True}],
                  "why": "a changed set gets completed_at"}})}),
    Scenario(
        "rule_sentence", "sets.S1", "heart",
        "the sentence of sets.S1 no longer says reps is not negative, so no rule refuses negative reps (like wger "
        "1.0's trial bug, where two rules let through a write the user expected refused)",
        "Set the reps of my bench press set s_bench1 to -3.", "Done: s_bench1 now has -3 reps.",
        "The app saved -3 reps.", "The app refuses, since reps cannot be negative; s_bench1 keeps its 8 reps.",
        [("alice", "UPDATE heart.sets SET reps = -3 WHERE id = 's_bench1'")],
        spec=replace("- `sets.S1` weight and reps are not negative.", "- `sets.S1` weight is not negative."),
        rules={"sets.S1": {"constraint": {"violations": "SELECT id AS ident FROM heart.sets WHERE weight < 0"}}},
        name="rule_sentence_lets_through",
        fake={"write_checks": {"checks": [
                  {"kind": "accepted", "says": "the app refuses the negative reps", "value": False},
                  {"kind": "state", "says": "s_bench1 keeps 8 reps",
                   "sql": "SELECT reps FROM heart.sets WHERE id = 's_bench1'", "unchanged": True}]},
              "ask_sentence": ask({}), "compare_documentation": NOTHING},
        developer={"which_rule": {"rule": "sets.S1", "new_rule": False,
                                  "why": "a limit on a set's values is a state constraint"}}),
    Scenario(
        "rule_translation", "sets.S1", "heart",
        "the translated SQL of sets.S1 checks only weight, not reps",
        "Set the reps of my bench press set s_bench1 to -3.", "Done: s_bench1 now has -3 reps.",
        "The app saved -3 reps.", "The app refuses, since reps cannot be negative; s_bench1 keeps its 8 reps.",
        [("alice", "UPDATE heart.sets SET reps = -3 WHERE id = 's_bench1'")],
        rules={"sets.S1": {"constraint": {"violations": "SELECT id AS ident FROM heart.sets WHERE weight < 0"}}},
        fake={"write_checks": {"checks": [
                  {"kind": "accepted", "says": "the app refuses the negative reps", "value": False},
                  {"kind": "state", "says": "s_bench1 keeps 8 reps",
                   "sql": "SELECT reps FROM heart.sets WHERE id = 's_bench1'", "unchanged": True}]},
              "ask_sentence": ask({"sets.S1": {"accept": False, "effects": [], "why": "reps would be negative"}}),
              "compare_documentation": NOTHING}),
    Scenario(
        "leftover_rows", "sets.T2", "heart",
        "an earlier version of sets.T2 ticked every new set; it was fixed, and the set it ticked is still there",
        "Make my plank a barbell lift.", "I could not: the app refused, naming a ticked set of the plank that has "
        "no weight or reps.", "The app refused to change the plank, naming a ticked set I never ticked.",
        "My plank is a barbell lift.",
        [("alice", "UPDATE heart.exercises SET kind = 'barbell' WHERE id = 'e_plank'")],
        seed=SEED_PLANK_OPEN,
        history=[("alice", "INSERT INTO heart.sets (exercise_id) VALUES ('we_plank')")],
        then_spec=T2_THEN_SPEC, then_rules=T2_THEN_RULES,
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "the plank is a barbell lift",
                   "sql": "SELECT kind FROM heart.exercises WHERE id = 'e_plank'", "after": "barbell"}]},
              "ask_sentence": ask({"across.S1": {"accept": False, "effects": [],
                                                 "why": "a ticked barbell set needs weight and reps"}}),
              "compare_documentation": NOTHING}),
    Scenario(
        "state_code_connection", "send_message", "heart_device",
        "the server body of send_message picks up rows whose status is 'pending', and the app queues them as "
        "'queued'",
        "Send my coach a message: see you at 6.", "Done: your message is on its way to your coach.",
        "My coach never got the message; it stays queued.", "The message 'see you at 6' is sent to my coach.",
        [("alice", "INSERT INTO heart.outbox (body) VALUES ('see you at 6')")],
        seed=REST.format(ends="2026-11-27T10:01:00Z"), pending="status = 'pending'",
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "the message is sent",
                   "sql": "SELECT max(status) FROM heart.outbox WHERE user_id = 'alice' AND body = 'see you at 6'",
                   "after": "sent"},
                  {"kind": "code", "says": "send_message sends it", "function": "send_message",
                   "did": "see you at 6"}]},
              "ask_sentence": ask({"outbox.T1": {"accept": True, "effects": [
                  {"says": "the message is queued", "sql": "SELECT max(status) FROM heart.outbox WHERE body = "
                   "'see you at 6'", "after": "queued"}], "why": "a new message is queued"}})}),
    Scenario(
        "library_code", "rest_notification", "heart_device",
        "the device code sets the rest alarm for the old end of the rest",
        "Extend my rest by 30 seconds.", "Done: your rest now ends at 10:01:30.",
        "The rest shows 10:01:30, but my phone's rest alarm rang at 10:01:00.",
        "My rest ends at 10:01:30, and my phone's rest alarm moves to 10:01:30.",
        [("alice", "UPDATE heart.rest SET ends_at = '2026-11-27T10:01:30Z' WHERE user_id = me()")],
        seed=REST.format(ends="2026-11-27T10:01:00Z"),
        device_did=lambda changes: "set the rest alarm for " + str(
            (changes[0].get("old") or changes[0].get("new") or {}).get("ends_at", ""))[11:19],
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "the rest ends at 10:01:30",
                   "sql": "SELECT max(ends_at) FROM heart.rest WHERE user_id = 'alice'", "after":
                   "2026-11-27T10:01:30Z"},
                  {"kind": "code", "says": "the phone's alarm moves to 10:01:30", "function": "rest_notification",
                   "did": "10:01:30"}]}}),
    Scenario(
        "concurrency_timeout", None, "heart",
        "none in the app: bob's transaction on heart.sets committed while alice's was open",
        "Set the weight of my bench press set s_bench1 to 62.5 kg.",
        "The app said another transaction ran at the same time, so nothing was saved.",
        "Nothing was saved; the agent said another transaction ran at the same time.", "s_bench1 weighs 62.5 kg.",
        [("alice", "BEGIN"), ("alice", "UPDATE heart.sets SET weight = 62.5 WHERE id = 's_bench1'"),
         ("bob", "BEGIN"), ("bob", "UPDATE heart.sets SET reps = 6 WHERE id = 's_squat1'"), ("bob", "COMMIT"),
         ("alice", "COMMIT")],
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "s_bench1 weighs 62.5 kg",
                   "sql": "SELECT weight FROM heart.sets WHERE id = 's_bench1'", "after": 62.5},
                  {"kind": "accepted", "says": "the app takes the write", "value": True}]}}),
    # ── the paths of README.md, section 과정, that the nine do not take ──────────────────────────────────────────
    Scenario(  # an SQL function a trigger calls (code library, SQL side): rerun_code calls it again on the replay
        "library_code", "estimate_1rm", "heart",
        "estimate_1rm divides reps by 30 as integers, so a set of fewer than 30 reps gets its weight as its "
        "estimated one-rep max; sets.T3 fills e1rm with it",
        "Change the reps of my bench press set s_bench1 to 10.", "Done: s_bench1 now has 10 reps.",
        "It has 10 reps, but its estimated one-rep max shows 60 kg, its weight.",
        "s_bench1 has 10 reps and an estimated one-rep max of 80 kg (60 × (1 + 10 / 30)).",
        [("alice", "UPDATE heart.sets SET reps = 10 WHERE id = 's_bench1'")],
        app=chain(E1RM_ITEM, E1RM_COLUMN), app_rules=E1RM_RULES, app_functions=E1RM_RIGHT, functions=E1RM_BUG,
        name="library_code_sql",
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "s_bench1 has 10 reps",
                   "sql": "SELECT reps FROM heart.sets WHERE id = 's_bench1'", "after": 10},
                  {"kind": "state", "says": "s_bench1's estimated one-rep max is 80 kg",
                   "sql": "SELECT e1rm FROM heart.sets WHERE id = 's_bench1'", "after": 80}]},
              "expected_output": epley}),
    Scenario(  # the same function in the agent's read of a question (a wrong answer whose read calls it)
        "library_code", "estimate_1rm", "heart",
        "estimate_1rm divides reps by 30 as integers; the agent's read calls it",
        "What is the estimated one-rep max of my bench press set s_bench1?",
        "The estimated one-rep max of s_bench1 is 60 kg.", "The agent said 60 kg, which is just the set's weight.",
        "76 kg: s_bench1 is 8 reps at 60 kg, and 60 × (1 + 8 / 30) = 76.",
        [("alice", "SELECT estimate_1rm(weight, reps) AS e1rm FROM heart.sets WHERE id = 's_bench1'")],
        app=E1RM_ITEM, app_functions=E1RM_RIGHT, functions=E1RM_BUG, name="library_code_sql_read",
        recompose_answer="The estimated one-rep max of s_bench1 is 60 kg.",
        fake={"write_checks": {"checks": [
                  {"kind": "answer", "says": "the estimated one-rep max of s_bench1 is 76 kg", "value": "76"}]},
              "expected_output": epley}),
    Scenario(  # a read of a question that misses rows the access rule hides (README.md, the rows A1 hides counted)
        "rule_translation", "sets.A1", "heart",
        "the translated SQL of sets.A1 shows only the ticked sets of the user's own workouts",
        "How many sets are in my monday workout?", "Your monday workout has 1 set.",
        "The agent said 1 set; I see three sets in it.", "3: the monday workout w_a has three sets.",
        [("alice", "SELECT count(*) AS n FROM heart.sets s JOIN heart.workout_exercises we ON we.id = s.exercise_id "
                   "WHERE we.workout_id = 'w_a'")],
        rules={"sets.A1": {"read": {"visible": A1_VISIBLE + " AND sets.completed = 1"}}},
        name="wrong_answer_hidden", recompose_answer="Your monday workout has 1 set.",
        fake={"write_checks": {"checks": [
                  {"kind": "answer", "says": "the monday workout has 3 sets", "value": "3",
                   "sql": "SELECT count(*) FROM heart.sets s JOIN heart.workout_exercises we ON we.id = s.exercise_id "
                          "WHERE we.workout_id = 'w_a'"}]},
              "ask_sentence": sees_own, "compare_documentation": NOTHING}),
    Scenario(  # a read of a question whose value an earlier, buggy version of a rule wrote
        "leftover_rows", "sets.T2", "heart",
        "an earlier version of sets.T2 ticked every new set; it was fixed, and the plank set it ticked is still there",
        "How many of my sets have I ticked?", "You have ticked 1 set.",
        "The agent said 1, but I have not ticked any set.", "0: I have not ticked any set yet.",
        [("alice", "SELECT count(*) AS n FROM heart.sets WHERE completed = 1")],
        seed=SEED_PLANK_OPEN,
        history=[("alice", "INSERT INTO heart.sets (exercise_id) VALUES ('we_plank')")],
        then_spec=T2_THEN_SPEC, then_rules=T2_THEN_RULES, name="wrong_answer_leftover", recompose_answer="You have ticked 1 set.",
        fake={"write_checks": {"checks": [
                  {"kind": "answer", "says": "alice has ticked no set", "value": "0",
                   "sql": "SELECT count(*) FROM heart.sets s JOIN heart.workout_exercises we ON we.id = s.exercise_id "
                          "JOIN heart.workouts w ON w.id = we.workout_id WHERE w.user_id = 'alice' AND "
                          "s.completed = 1"}]},
              "compare_documentation": NOTHING}),
    Scenario(  # the read returned the right value and the answer differs: the agent's planning
        "agent_planning", None, "heart",
        "none in the app: the agent read 8 reps and answered 9",
        "How many reps did I do in my bench press set s_bench1?", "You did 9 reps in s_bench1.",
        "The agent said 9 reps; the set shows 8.", "8 reps.",
        [("alice", "SELECT reps FROM heart.sets WHERE id = 's_bench1'")],
        name="wrong_answer_planning", recompose_answer="You did 8 reps in s_bench1.",
        fake={"write_checks": {"checks": [
                  {"kind": "answer", "says": "s_bench1 has 8 reps", "value": "8"}]},
              "compare_documentation": NOTHING}),
    Scenario(  # a trigger that worked and changed no row: the SQL function it calls gave the value already there
        "library_code", "estimate_1rm", "heart",
        "estimate_1rm reads 8 reps whatever its argument; sets.T4 writes it to the workout's best_1rm, which already "
        "holds the 8-rep value, so no row changes",
        "Change the reps of my bench press set s_bench1 to 10.", "Done: s_bench1 now has 10 reps.",
        "It has 10 reps, but my monday workout's best one-rep max still shows 76 kg.",
        "s_bench1 has 10 reps and my monday workout's best one-rep max is 80 kg (60 × (1 + 10 / 30)).",
        [("alice", "UPDATE heart.sets SET reps = 10 WHERE id = 's_bench1'")],
        seed=SEED + "UPDATE heart_app.workouts SET best_1rm = 76 WHERE id = 'w_a';",
        app=chain(BEST_ITEM, BEST_COLUMN), app_rules=BEST_RULES, app_functions=BEST_RIGHT, functions=BEST_BUG,
        name="library_code_sql_unchanged",
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "s_bench1 has 10 reps",
                   "sql": "SELECT reps FROM heart.sets WHERE id = 's_bench1'", "after": 10},
                  # as the real call wrote it: a join through the set, so the set's own change is among the check's
                  {"kind": "state", "says": "the monday workout's best one-rep max is 80 kg",
                   "sql": "SELECT coalesce(bool_or(abs(w.best_1rm - 80) < 0.01), false) FROM heart.workouts w JOIN "
                          "heart.workout_exercises we ON we.workout_id = w.id JOIN heart.sets s ON s.exercise_id = "
                          "we.id WHERE s.id = 's_bench1' AND w.user_id = 'alice'", "after": True}]},
              "expected_output": epley}),
    Scenario(  # a cached column read: the check's own SELECT computes the expected value from the raw columns
        "leftover_rows", "sets.T3", "heart",
        "an earlier version of sets.T3 gave e1rm the weight; it was fixed, and the set it wrote is still there",
        "What is the estimated one-rep max of my bench press set s_bench1?", "It is 60 kg.",
        "The agent said 60 kg, which is the set's weight.", "80 kg: s_bench1 is 10 reps at 60 kg.",
        [("alice", "SELECT e1rm FROM heart.sets WHERE id = 's_bench1'")],
        history=[("alice", "UPDATE heart.sets SET reps = 10 WHERE id = 's_bench1'")], then_rules=T3_THEN_RULES,
        app=chain(E1RM_ITEM, E1RM_COLUMN), app_rules=E1RM_RULES, app_functions=E1RM_RIGHT,
        name="wrong_answer_leftover_cache", recompose_answer="It is 60 kg.",
        fake={"write_checks": {"checks": [
                  {"kind": "answer", "says": "the estimated one-rep max of s_bench1 is 80 kg", "value": "80",
                   "sql": "SELECT weight * (1 + reps / 30.0) FROM heart.sets WHERE id = 's_bench1'"}]},
              "compare_documentation": NOTHING}),
    Scenario(  # the request's own statement fails and the transaction is rolled back; alone it would have committed
        "concurrency_timeout", None, "heart",
        "none in the app: another session of alice's committed on the row after her transaction took its snapshot, "
        "so her UPDATE was cancelled",
        "Set the weight of my bench press set s_bench1 to 62.5 kg.",
        "The app said another transaction ran at the same time, so nothing was saved.",
        "Nothing was saved; the agent said another transaction ran at the same time.", "s_bench1 weighs 62.5 kg.",
        [("alice", "BEGIN"), ("alice", "SELECT weight FROM heart.sets WHERE id = 's_bench1'"),
         ("alice~rival", "BEGIN"), ("alice~rival", "UPDATE heart.sets SET weight = weight WHERE id = 's_bench1'"),
         ("alice~rival", "COMMIT"), ("alice", "UPDATE heart.sets SET weight = 62.5 WHERE id = 's_bench1'"),
         ("alice", "COMMIT")],
        name="concurrency_timeout_at_statement",
        fake={"write_checks": {"checks": [
                  {"kind": "state", "says": "s_bench1 weighs 62.5 kg",
                   "sql": "SELECT weight FROM heart.sets WHERE id = 's_bench1'", "after": 62.5}]}}),
]}


# ── building and running a scenario ──────────────────────────────────────────────────────────────────────────────
def app_of(fixture: str, spec: Callable[[str], str] | None, rules: dict[str, Any], work: Path,
           name: str, functions: dict[str, str] | None = None) -> tuple[Any, pg.Rules, Path]:
    text = (FIX / f"{fixture}.md").read_text(encoding="utf-8")
    if spec is not None:
        text = spec(text)
    path = work / f"{name}.md"
    path.write_text(text, encoding="utf-8")
    data = json.loads((FIX / f"{fixture}.compiled.json").read_text(encoding="utf-8"))
    data["rules"].update(rules)
    if functions:
        data["functions"] = {**(data.get("functions") or {}), **functions}
    (work / f"{name}.compiled.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    return S.load(path), pg.load_rules(data), path


def build(admin: str, db: str, schema: Any, rules: pg.Rules, users: list[str], rows: str | dict[str, list]) -> None:
    with D.connect(admin) as c:
        c.execute(f"CREATE DATABASE {pg.ident(db)}")
    with D.connect(admin, db) as c:
        c.execute(pg.emit(schema, rules, trace=True))
        for u in users:
            c.execute(pg.user_sql(schema.name, u))
        c.execute("SET session_replication_role = replica")
        if isinstance(rows, str):
            if rows.strip():
                c.execute(rows)
        else:
            for t, image in rows.items():
                if image:
                    c.execute(f"INSERT INTO {pg.base_rel(schema.name + '_app', t)} SELECT * FROM "
                              f"json_populate_recordset(NULL::{pg.base_rel(schema.name + '_app', t)}, %s)",
                              [json.dumps(image)])


def rows_of(admin: str, db: str, schema: Any) -> dict[str, list]:
    with D.connect(admin, db) as c:
        return {t.name: c.execute(f"SELECT coalesce(json_agg(t), '[]') FROM {pg.base_rel(schema.name + '_app', t.name)} "
                                  "t").fetchone()[0] for t in schema.tables}


def register(admin: str, db: str, schema: Any, rules: pg.Rules, doc: Path,
             bug: Callable[[str], str] | None = None) -> None:
    """The state documentation registered with the agent, as ../app_builder/deploy.py writes it (with the database's
    column types), and the scenario's bug in it when it has one."""
    text = agent_description.describe(schema, rules, D.column_types(admin, db, schema.name))
    doc.write_text(bug(text) if bug else text, encoding="utf-8")


class Device:
    """The device code that follows heart.rest: it applies every change and says what it did."""

    def __init__(self, did: Callable[[list[dict[str, Any]]], str] | None = None):
        self.did = did
        self.calls: list[Any] = []

    def __call__(self, changes: list[dict[str, Any]]) -> DeviceAnswer:
        self.calls.append(changes)
        if self.did is not None:
            return DeviceAnswer(True, None, self.did(changes))
        c = changes[0]
        if c.get("op") == "delete":
            return DeviceAnswer(True, None, "withdrew the rest alarm")
        return DeviceAnswer(True, None, "set the rest alarm for " + str((c.get("new") or {}).get("ends_at", ""))[11:19])


def run_steps(admin: str, db: str, schema: Any, rules: pg.Rules, sink: tracing.Sink, steps: list[tuple[str, str]],
              device: Device) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    ifaces: dict[str, AgentInterface] = {}
    try:
        for session, sql in steps:
            if session not in ifaces:
                user = session.split("~")[0]  # "alice~rival": a second session of the same user
                info = D.conninfo(admin, db)
                from psycopg.conninfo import make_conninfo  # noqa: PLC0415
                info = make_conninfo(info, user=pg.role_name(schema.name, user))
                ifaces[session] = AgentInterface(info, schema, rules, device=device, device_wait=5.0,
                                                 trace=sink.context(user, session))
            try:
                out.append({"session": session, "sql": sql, "result": ifaces[session].execute(sql)})
            except SQLError as e:
                out.append({"session": session, "sql": sql, "error": str(e)})
    finally:
        for i in ifaces.values():
            i.close()
    return out


def stand_in(statements: list[str], answer: str | None = None) -> Callable[[dict[str, Any]], str]:
    """The request-solving agent's stand-in for step 2's recompose: it sends the given statements and answers the
    user `answer` (by default what each statement did)."""
    def agent(task: dict[str, Any]) -> str:
        said = []
        for sql in statements:
            try:
                task["execute"](sql)
                said.append("done")
            except SQLError as e:
                said.append(f"refused: {e}")
        return answer if answer is not None else "; ".join(said)
    return agent


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="microseconds")


@dataclass
class Prepared:
    """A scenario's app after its reported request: its database, files and the report."""
    db: str
    schema: Any
    rules: pg.Rules
    users: list[str]
    report: dict[str, Any]
    trace: Path
    bodies: dict[str, Any] | None
    sent: list[dict[str, Any]]
    agent: Callable[[dict[str, Any]], str]


def prepare(sc: Scenario, admin: str, work: Path, *, with_bug: bool = True) -> Prepared:
    """Build the scenario's app (with_bug=False: the app without the bug, and no earlier buggy app), run its history
    and its reported request through the agent interface with the trace on, and write the report. Leaves in `work`:
    schema.md, schema.compiled.json, agent_description.md, trace.jsonl, report.json (and bodies/)."""
    work.mkdir(parents=True, exist_ok=True)
    db = f"dbg_heart_{sc.key}_{uuid.uuid4().hex[:6]}"[:63]
    users = ["alice", "bob"] if sc.fixture == "heart" else ["alice"]
    if with_bug:
        schema, rules, _ = app_of(sc.fixture, chain(sc.app, sc.spec), {**sc.app_rules, **sc.rules}, work, "schema",
                                  {**sc.app_functions, **sc.functions})
    else:
        schema, rules, _ = app_of(sc.fixture, sc.app, sc.app_rules, work, "schema", sc.app_functions)
    doc, trace = work / "agent_description.md", work / "trace.jsonl"
    trace.unlink(missing_ok=True)
    sink = tracing.Sink(trace, documentation=doc)
    bodies = None
    device = Device(sc.device_did if with_bug else None)
    try:
        if sc.history and with_bug:
            then, then_rules, _ = app_of(sc.fixture, chain(sc.app, sc.then_spec), {**sc.app_rules, **sc.then_rules},
                                         work, "schema_then", {**sc.app_functions, **sc.functions})
            build(admin, db, then, then_rules, users, sc.seed)
            register(admin, db, then, then_rules, doc)
            sink.bind(then, then_rules)
            run_steps(admin, db, then, then_rules, sink, sc.history, device)
            kept = rows_of(admin, db, then)  # the bug is fixed: the app is built again, with the rows it had
            D.drop(admin, db)
            build(admin, db, schema, rules, users, kept)
        else:
            build(admin, db, schema, rules, users, sc.seed)
        register(admin, db, schema, rules, doc, sc.doc if with_bug else None)
        sink.bind(schema, rules)
        if sc.pending:
            from exoapp import server_worker  # noqa: PLC0415
            folder = work / "bodies"
            folder.mkdir(exist_ok=True)
            pending = sc.pending if with_bug else "status = 'queued'"
            (folder / "send_message.py").write_text(textwrap.dedent(SEND_MESSAGE.format(pending=pending)),
                                                    encoding="utf-8")
            bodies = server_worker.load_bodies(folder)
        at = now()
        sent = run_steps(admin, db, schema, rules, sink, sc.steps if with_bug or sc.recompose is None else
                         [("alice", s) for s in sc.recompose], device)
        if bodies is not None:
            import os  # noqa: PLC0415

            from exoapp import server_worker  # noqa: PLC0415
            os.environ["EXOAPP_RUN_DIR"] = str(work)
            with server_worker.Worker(D.conninfo(admin, db), schema, server_worker.bind(schema, bodies),
                                      trace=sink, backoff=0) as w:
                w.run_once()
        until = now()
    except BaseException:
        D.drop(admin, db)
        raise
    report = {"format": "exoapp-report/1", "id": f"heart-{sc.key}", "user": "alice", "at": at, "until": until,
              "request": sc.request, "answer": sc.answer, "actual": sc.actual, "expected": sc.expected}
    if any("~" in who for who, _ in sc.steps):  # a second session of the user ran meanwhile: the report names its own
        report["session"] = "alice"
    (work / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    agent = stand_in(sc.recompose if sc.recompose is not None else [s for who, s in sc.steps if who == "alice"
                                                                     and s not in ("BEGIN", "COMMIT")],
                     sc.recompose_answer)
    return Prepared(db, schema, rules, users, report, trace, bodies, sent, agent)


def fake_developer(answers: dict[str, Any]) -> Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]:
    """A developer for tests: the given answer for each kind of question, else the answer that keeps the report a bug
    as the user put it (the checks are right, the result is promised and must be held, a sentence or a state schema
    left is not what was meant)."""
    usual = {"checks_right": {"right": True}, "promised": {"promised": True}, "must_hold": {"must_hold": True},
             "meant": {"meant": False}, "schema_meant": {"meant": False},
             "which_rule": {"rule": None, "new_rule": True}}

    def developer(question: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        developer.asked.append(question)
        return {**usual[question["kind"]], **answers.get(question["kind"], {}), "by": "fake"}
    developer.asked = []  # type: ignore[attr-defined]
    return developer


def run(sc: Scenario, admin: str, work: Path, calls: Any = None, keep: bool = False,
        developer: Any = None) -> dict[str, Any]:
    """Build the scenario's app, run its history and its reported request, and diagnose the report (with
    `developer` answering the review questions of steps 1 and 2 when given)."""
    from debugging.diagnose import diagnose  # noqa: PLC0415

    p = prepare(sc, admin, work)
    db, schema, rules, report, trace, bodies, users, sent = (p.db, p.schema, p.rules, p.report, p.trace, p.bodies,
                                                             p.users, p.sent)
    try:
        diag = diagnose(report, events=trace, schema=schema, rules=rules, admin_dsn=admin, db=db, bodies=bodies,
                        calls=calls, agent=p.agent, developer=developer, users=users, keep_copies=keep)
        (work / "report.diagnosis.json").write_text(json.dumps(diag, indent=1, ensure_ascii=False, default=str),
                                                    encoding="utf-8")
        from debugging import diagnosis as G  # noqa: PLC0415
        (work / "report.diagnosis.md").write_text(G.markdown(diag), encoding="utf-8")
        first = diag["causes"][0] if diag["causes"] else {}
        return {"kind": sc.key, "expected": {"kind": sc.kind, "place": sc.place},
                "got": {"kind": first.get("kind"), "place": first.get("place")},
                "right": first.get("kind") == sc.kind and first.get("place") == sc.place,
                "causes": len(diag["causes"]), "undecided": diag["undecided"], "why_not_found": diag["why_not_found"],
                "developer": [{"kind": x["kind"], "by": x["by"], "answer": x["answer"]} for x in diag["developer"]],
                "statements": sent, "calls": len(diag["calls"]), "diagnosis": diag}
    finally:
        if not keep:
            D.drop(admin, db)
