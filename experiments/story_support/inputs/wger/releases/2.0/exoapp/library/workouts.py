"""wger 2.0 — workout logic the state schema cannot express.

Values are taken in their stored form: rows are dicts keyed by the column
names of the wger.* tables, decimals are ``decimal.Decimal`` or their text,
dates are ``datetime.date``.  Standard library only.
"""

import datetime
import json
from collections import OrderedDict
from decimal import Decimal

REPETITION_UNIT_REPETITIONS = 1
REPETITION_UNIT_UNTIL_FAILURE = 2


def _dec(value):
    if value is None or isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def normalize_decimal(value):
    """Write a decimal the way a person writes a weight: '15' not '15.00' or '1.5E+1'.

    basis: wger/utils/helpers.py#normalize_decimal
    """
    d = _dec(value)
    normalized = d.normalize()
    sign, digits, exponent = normalized.as_tuple()
    if exponent > 0:
        return Decimal((sign, digits + (0,) * exponent, 0))
    return normalized


def _setting_sort_key(setting):
    # Setting.Meta.ordering = ["order", "id"]
    return (setting.get("order") if setting.get("order") is not None else 0, setting["id"])


def exercises_of_set(settings):
    """Exercise ids of a set, in the order their first setting appears.

    `settings` are the wger.settings rows of one set.  A set has no exercise
    column of its own: its exercises are those of its settings.

    basis: wger/manager/models.py#Set.exercises (dict.fromkeys over setting_set.all())
    """
    out = []
    for s in sorted(settings, key=_setting_sort_key):
        if s["exercise"] not in out:
            out.append(s["exercise"])
    return out


def computed_settings(set_row, settings):
    """The settings the user performs, in order, as a list of wger.settings rows.

    For each exercise of the set: no setting gives nothing, one setting is
    repeated `set_row['sets']` times, several settings are taken as they are.
    The per-exercise lists are then interleaved (zip, so the shortest list
    bounds the result), which gives the superset order
    ex1, ex2, ex1, ex2, …

    basis: wger/manager/models.py#Set.compute_settings; #Set.computed_settings_exercise
    """
    lists = []
    for exercise in exercises_of_set(settings):
        own = sorted([s for s in settings if s["exercise"] == exercise], key=_setting_sort_key)
        if not own:
            lists.append([])
        elif len(own) == 1:
            lists.append([own[0]] * int(set_row["sets"]))
        else:
            lists.append(own)
    return [val for tup in zip(*lists) for val in tup]


def reps_smart_text(set_row, settings, exercise_id, repetition_unit_names, weight_unit_names):
    """The "smart" text of an exercise in a set, e.g. '4 × 10 (50 kg, 2 RiR)' or '10 – 8 – ∞'.

    `settings` are the wger.settings rows of the set; `repetition_unit_names`
    and `weight_unit_names` map unit ids to names (wger.repetition_units,
    wger.weight_units).  Rules, as in the app:
    - repetition unit 2 (Until Failure) shows '∞'; units 1 and 2 show no unit
      name, other units append their name to the reps;
    - the weight unit name is always the one of the exercise's first setting;
    - a weight that is NULL or 0 is not shown; rir shows as '<rir> RiR';
    - one setting: '<sets> × <reps>' plus '(<weight> <unit>[, <rir>])' or '(<rir>)';
      several settings: their texts without the '<sets> ×' part joined by ' – ';
      no setting: ''.
    The app translates the repetition unit name; this returns the stored name.

    basis: wger/manager/models.py#Set.reps_smart_text
    """
    own = sorted([s for s in settings if s["exercise"] == exercise_id], key=_setting_sort_key)
    if not own:
        return ""
    weight_unit = weight_unit_names[own[0]["weight_unit"]]

    def text(s, multi=False):
        if s["repetition_unit"] not in (REPETITION_UNIT_REPETITIONS, REPETITION_UNIT_UNTIL_FAILURE):
            rep_unit = repetition_unit_names[s["repetition_unit"]]
        else:
            rep_unit = ""
        if s["repetition_unit"] != REPETITION_UNIT_UNTIL_FAILURE:
            reps = "{0} {1}".format(s["reps"], rep_unit).strip()
        else:
            reps = "∞"
        weight = _dec(s.get("weight"))
        weight = normalize_decimal(weight) if weight else weight
        rir = "{0} RiR".format(s["rir"]) if s.get("rir") else ""
        out = "{0} × {1}".format(set_row["sets"], reps).strip() if not multi else reps
        if weight:
            rir_text = ", {0}".format(rir) if rir else ""
            out += " ({0} {1}{2})".format(weight, weight_unit, rir_text)
        else:
            out += " ({0})".format(rir) if rir else ""
        return out

    if len(own) == 1:
        return text(own[0])
    return " – ".join(text(s, multi=True) for s in own)


def days_in_display_order(days, day_weekdays):
    """Order the days of a workout as every workout view does: by their lowest weekday id.

    `days` are wger.days rows, `day_weekdays` wger.day_weekdays rows
    ({'day', 'daysofweek'}).  A day without weekdays makes the app fail
    (IndexError); here it raises the same.

    basis: wger/manager/models.py#Workout.canonical_representation; #Day.get_first_day_id
    """
    def first(day):
        ids = sorted(w["daysofweek"] for w in day_weekdays if w["day"] == day["id"])
        return ids[0]
    return sorted(days, key=first)


def _steps_in_order(steps):
    # ScheduleStep.Meta.ordering = ["order"]; ties fall back to id here.
    return sorted(steps, key=lambda s: (s.get("order", 1), s["id"]))


def current_schedule_step(schedule, steps, today):
    """The step of a schedule that is current on `today`, or None.

    Walking the steps in order from start_date, the first step whose end
    (start + duration weeks) is on or after today is current.  A loop starts
    over after the last step; a schedule that is not a loop and is over has
    no current step.  A start date in the future makes the first step current.

    basis: wger/manager/models.py#Schedule.get_current_scheduled_workout
    """
    steps = _steps_in_order(steps)
    if not steps:
        return None
    if schedule["is_loop"] and all(int(s["duration"]) <= 0 for s in steps):
        return None  # the app would loop forever; durations are 1–25
    start = schedule["start_date"]
    while True:
        for step in steps:
            limit = start + datetime.timedelta(weeks=int(step["duration"]))
            if limit >= today:
                return step
            start = limit
        if not schedule["is_loop"]:
            return None


def schedule_end_date(schedule, steps):
    """The day a schedule is over: start_date plus all step durations; None for a loop.

    basis: wger/manager/models.py#Schedule.get_end_date
    """
    if schedule["is_loop"]:
        return None
    end = schedule["start_date"]
    for step in _steps_in_order(steps):
        end = end + datetime.timedelta(weeks=int(step["duration"]))
    return end


def step_dates(schedule, steps, step_id):
    """(start, end) dates of one step in the first pass through its schedule.

    basis: wger/manager/models.py#ScheduleStep.get_dates
    """
    steps = _steps_in_order(steps)
    if not steps:
        return None
    start = end = schedule["start_date"]
    previous = 0
    for step in steps:
        start += datetime.timedelta(weeks=previous)
        end += datetime.timedelta(weeks=int(step["duration"]))
        previous = int(step["duration"])
        if step["id"] == step_id:
            return start, end
    return None


def current_workout(schedules, steps, workouts, today):
    """(workout id or None, schedule id or None) that the app treats as the user's current workout.

    If the user's active schedule has a current step, that step's workout and
    the schedule; otherwise the workout with the latest creation_date (ties:
    highest id here; the app takes whichever the database returns first) and
    no schedule.  The app fails if more than one schedule is active, which
    wger.schedules.C2 prevents.

    basis: wger/manager/models.py#ScheduleManager.get_current_workout
    """
    active = [s for s in schedules if s["is_active"]]
    if len(active) > 1:
        raise ValueError("more than one active schedule")
    if active:
        sched = active[0]
        own = [s for s in steps if s["schedule"] == sched["id"]]
        step = current_schedule_step(sched, own, today) if own else None
        if step is not None:
            return step["workout"], sched["id"]
    if not workouts:
        return None, None
    latest = max(workouts, key=lambda w: (w["creation_date"], w["id"]))
    return latest["id"], None


def log_chart_data(logs):
    """Group workout logs by date and build the chart series, as the log pages do.

    `logs` are wger.workout_logs rows in the app's order (date, reps).  Returns
    (by_date, chart_json): by_date maps each date to its log rows; chart_json
    is a JSON list with one series per reps value, each holding
    {'date', 'weight', 'reps'} for the highest weight of that reps on that date
    (once per date/reps/weight).  The callers pass only logs with weight unit 1
    or 2 and repetition unit 1.

    basis: wger/weight/helpers.py#process_log_entries; wger/manager/views/log.py#WorkoutLogDetailView
    """
    by_date = OrderedDict()
    max_weight = {}
    for e in logs:
        by_date.setdefault(e["date"], []).append(e)
        w = _dec(e["weight"])
        if not max_weight.get(e["date"]):
            max_weight[e["date"]] = {e["reps"]: w}
        if not max_weight[e["date"]].get(e["reps"]):
            max_weight[e["date"]][e["reps"]] = w
        if w > max_weight[e["date"]][e["reps"]]:
            max_weight[e["date"]][e["reps"]] = w
    series = {}
    for e in logs:
        entry = series.setdefault(e["reps"], {"list": [], "seen": []})
        w = _dec(e["weight"])
        if w != max_weight[e["date"]][e["reps"]]:
            continue
        if (e["date"], e["reps"], w) in entry["seen"]:
            continue
        entry["seen"].append((e["date"], e["reps"], w))
        entry["list"].append({"date": str(e["date"]), "weight": str(w), "reps": e["reps"]})
    return by_date, json.dumps([series[r]["list"] for r in series])


def last_logged_weight(logs, user_id, exercise_id, reps, default_weight):
    """Weight prefilled in gym mode: the latest log of that exercise and reps, else the planned weight ('' if none).

    basis: wger/manager/views/workout.py#LastWeightHelper.get_last_weight
    """
    own = [l for l in logs if l["user"] == user_id and l["exercise"] == exercise_id and l["reps"] == reps]
    if own:
        return max(own, key=lambda l: l["date"])["weight"]
    return "" if default_weight is None else default_weight


def copy_workout(workout, days, day_weekdays, sets, settings, new_user_id, new_comment, today, next_id):
    """Rows a workout copy adds: a new workout with its days, weekdays, sets and settings.

    The copy belongs to `new_user_id`, has `new_comment` and creation_date
    `today`; every other value is copied.  `next_id(table)` returns a fresh id.

    basis: wger/manager/views/workout.py#copy_workout
    """
    out = {"workouts": [], "days": [], "day_weekdays": [], "sets": [], "settings": []}
    w = dict(workout, id=next_id("workouts"), user=new_user_id, comment=new_comment, creation_date=today)
    out["workouts"].append(w)
    for d in [d for d in days if d["training"] == workout["id"]]:
        nd = dict(d, id=next_id("days"), training=w["id"])
        out["days"].append(nd)
        for wd in [x for x in day_weekdays if x["day"] == d["id"]]:
            out["day_weekdays"].append({"day": nd["id"], "daysofweek": wd["daysofweek"]})
        for s in [s for s in sets if s["exerciseday"] == d["id"]]:
            ns = dict(s, id=next_id("sets"), exerciseday=nd["id"])
            out["sets"].append(ns)
            for st in [x for x in settings if x["set"] == s["id"]]:
                out["settings"].append(dict(st, id=next_id("settings"), set=ns["id"]))
    return out


def next_order(rows):
    """Max order + 1 (1 when there is none), as the web views number new sets and schedule steps.

    basis: wger/manager/views/set.py#create; wger/manager/views/schedule_step.py#StepCreateView.form_valid
    """
    orders = [r["order"] for r in rows if r.get("order") is not None]
    return (max(orders) if orders else 0) + 1
