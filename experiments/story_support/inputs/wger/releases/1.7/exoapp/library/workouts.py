"""Workout structure, schedules and gym mode of wger 1.7.

Basis: wger/manager/helpers.py#reps_smart_text, wger/manager/models.py (Day, Schedule,
ScheduleStep, ScheduleManager), wger/manager/views/workout.py (timer, LastWeightHelper),
wger/gym/helpers.py#get_user_last_activity, wger/weight/helpers.py#process_log_entries.
Values are in their stored form. Standard library only.
"""

import datetime
import json
from collections import OrderedDict
from decimal import Decimal

from units import normalize_decimal


def _unit(weight_unit):
    return 'kg' if weight_unit in (None, 'kg') else 'lb'


def reps_smart_text(settings, sets, weight_unit):
    """Human text of the planned lines of one exercise in a set.

    Basis: wger/manager/helpers.py#reps_smart_text.
    settings: list of (reps, weight) of the exercise's wger.manager_setting rows in the set,
    ordered by (order, id); weight None when not set.
    sets: the set's `sets` value.
    weight_unit: the workout owner's 'kg' or 'lb' (label only).
    Returns (setting_text, setting_list, weight_list, reps_list):
    - no line: ('', [], [], [])
    - one line: '<sets> × <reps>' (+ ' (<weight><unit>)' when weight is set and not 0), the
      line repeated `sets` times in the three lists; reps 99 is written '∞';
    - several lines: the lines joined with ' – ', e.g. '8 – 8 – 10 (20kg)'.
    Called by the app (workout page, PDF, gym mode, REST canonical form).
    """
    unit = _unit(weight_unit)
    if len(settings) == 0:
        return '', [], [], []
    if len(settings) == 1:
        reps, weight = settings[0]
        shown = reps if reps != 99 else u'∞'
        text = u'{0} × {1}'.format(sets, shown)
        line = u'{0}'.format(shown)
        if weight:
            weight = normalize_decimal(weight)
        if weight:
            text += u' ({0}{1})'.format(weight, unit)
            line += u' ({0}{1})'.format(weight, unit)
        return text, [line] * sets, [weight] * sets, [reps] * sets
    texts, reps_list, weights = [], [], []
    for reps, weight in settings:
        shown = str(reps) if reps != 99 else u'∞'
        if weight:
            weight = normalize_decimal(weight)
            shown += u' ({0}{1})'.format(weight, unit)
        texts.append(shown)
        reps_list.append(reps)
        weights.append(weight)
    return u' – '.join(texts), texts, weights, reps_list


def trim_superset(exercises, sets, weight_unit):
    """Superset alignment of the canonical form.

    Basis: wger/manager/models.py#Day.get_canonical_representation: when a set has more than
    one exercise, the smallest number of lines (start value 100) is found and every exercise
    with more lines loses exactly one last line (one pop, not down to the minimum); only its
    text is recomputed, its reps and weight lists stay as before.
    exercises: list, one per exercise of the set in order, of its settings list as for
    reps_smart_text.
    Returns a list of dicts {'settings', 'setting_text', 'setting_list', 'weight_list',
    'reps_list'}.
    Called by the app (canonical form used by the workout page, PDF, gym mode).
    """
    out = []
    for settings in exercises:
        text, lines, weights, reps = reps_smart_text(list(settings), sets, weight_unit)
        out.append({'settings': list(settings), 'setting_text': text, 'setting_list': lines,
                    'weight_list': weights, 'reps_list': reps})
    if len(out) > 1:
        common = 100
        for ex in out:
            if len(ex['setting_list']) < common:
                common = len(ex['setting_list'])
        for ex in out:
            if len(ex['setting_list']) > common:
                ex['setting_list'].pop(-1)
                ex['settings'].pop(-1)
                ex['setting_text'] = reps_smart_text(ex['settings'], sets, weight_unit)[0]
    return out


def day_order_key(weekday_ids):
    """Sort key of a training day: its smallest weekday id (1 Monday … 7 Sunday).

    Basis: wger/manager/models.py#Day.get_first_day_id (day.all()[0] with DaysOfWeek ordered by pk).
    Raises IndexError for a day without weekday, as the app does.
    Called by the app (order of days in the canonical form).
    """
    return sorted(weekday_ids)[0]


def current_scheduled_step(start_date, durations, is_loop, today=None):
    """Index of the schedule step running today.

    Basis: wger/manager/models.py#Schedule.get_current_scheduled_workout: walking the steps in
    order, a step's limit is the previous limit plus its duration in weeks; the first step whose
    limit is on or after today is current. A non-loop schedule past its end gives None; a loop
    schedule starts over.
    durations: the steps' durations in order (integers ≥ 1).
    Returns the index or None (also None without steps).
    Called by the app (schedule page, current workout, reminders).
    """
    today = today or datetime.date.today()
    if not durations:
        return None
    start = start_date
    while True:
        for i, weeks in enumerate(durations):
            limit = start + datetime.timedelta(weeks=weeks)
            if limit >= today:
                return i
            start = limit
        if not is_loop:
            return None


def schedule_end_date(start_date, durations, is_loop):
    """End date of a schedule: start plus all durations; None for a loop.

    Basis: wger/manager/models.py#Schedule.get_end_date.
    Called by the app (schedule page, reminders).
    """
    if is_loop:
        return None
    end = start_date
    for weeks in durations:
        end = end + datetime.timedelta(weeks=weeks)
    return end


def step_dates(start_date, durations, index):
    """(start, end) dates of the step at `index` in a schedule.

    Basis: wger/manager/models.py#ScheduleStep.get_dates.
    Returns False when there are no steps.
    Called by the app (schedule page).
    """
    if not durations:
        return False
    start = end = start_date
    previous = 0
    for i, weeks in enumerate(durations):
        start += datetime.timedelta(weeks=previous)
        end += datetime.timedelta(weeks=weeks)
        previous = weeks
        if i == index:
            return start, end
    return None


def current_workout(active_schedule, workouts, today=None):
    """The user's current workout and the schedule it comes from.

    Basis: wger/manager/models.py#ScheduleManager.get_current_workout: the active schedule
    with steps whose current step exists gives that step's workout; otherwise the latest
    workout by creation_date, without schedule.
    active_schedule: None or {'id', 'start_date', 'is_loop', 'steps': [(workout_id, duration), …]}
    with the steps in `order`.
    workouts: list of (id, creation_date) of the user (ties on the latest date are resolved by
    the database in the app; here the highest id wins).
    Returns (workout_id or None, schedule_id or None).
    Called by the app (dashboard, workout overview, calendar, reminders).
    """
    if active_schedule and active_schedule.get('steps'):
        durations = [d for (_w, d) in active_schedule['steps']]
        idx = current_scheduled_step(active_schedule['start_date'], durations,
                                     active_schedule['is_loop'], today)
        if idx is not None:
            return active_schedule['steps'][idx][0], active_schedule['id']
    if not workouts:
        return None, None
    latest = max(workouts, key=lambda w: (w[1], w[0]))
    return latest[0], None


def last_activity(log_dates, session_dates):
    """Last activity date of a user: the later of the latest log date and latest session date.

    Basis: wger/gym/helpers.py#get_user_last_activity.
    Returns a date or None.
    Called by the app (core_usercache.C2).
    """
    dates = [d for d in list(log_dates) + list(session_dates) if d is not None]
    return max(dates) if dates else None


def last_weight(logs, exercise_id, reps, planned_weight):
    """Weight prefilled in a gym-mode exercise step.

    Basis: wger/manager/views/workout.py#LastWeightHelper.get_last_weight.
    logs: list of (exercise_id, reps, date, weight) of the user's wger.manager_workoutlog.
    Returns the weight of the latest log (by date) of that exercise with exactly those reps;
    else the planned weight; else '' when there is no planned weight.
    Called by the app (gym_last_weight.C1; the app keeps the result for the process lifetime).
    """
    matching = [l for l in logs if l[0] == exercise_id and l[1] == reps]
    if matching:
        return max(matching, key=lambda l: l[2])[3]
    return '' if planned_weight is None else planned_weight


def gym_mode_steps(set_list, timer_active, timer_pause, weight_for):
    """Step list of the gym mode page of a training day.

    Basis: wger/manager/views/workout.py#timer.
    set_list: the day's sets in order; each a list of exercises
    {'exercise_id', 'reps_list', 'weight_list'} (from reps_smart_text / trim_superset).
    timer_active, timer_pause: the user's profile values.
    weight_for(exercise_id, reps, planned_weight): returns the prefilled weight (last_weight).
    Returns a list of {'type': 'exercise', 'exercise_id', 'reps', 'weight'} and
    {'type': 'pause', 'seconds'}:
    - one exercise: one step per line, each followed by a pause of timer_pause seconds when
      timer_active;
    - superset: rounds over the first exercise's number of lines, one step per exercise per
      round, a 90-second pause after each round when timer_active (an exercise with fewer lines
      raises IndexError, as in the app);
    - the very last step is removed (meant to drop the final pause; when timer_active is off
      the app removes the last exercise step instead).
    Called by the app (gym_mode.C1).
    """
    steps = []
    for exercises in set_list:
        if len(exercises) == 1:
            ex = exercises[0]
            for key, reps in enumerate(ex['reps_list']):
                steps.append({'type': 'exercise', 'exercise_id': ex['exercise_id'], 'reps': reps,
                              'weight': weight_for(ex['exercise_id'], reps, ex['weight_list'][key])})
                if timer_active:
                    steps.append({'type': 'pause', 'seconds': timer_pause})
        else:
            total = len(exercises[0]['reps_list'])
            for i in range(total):
                for ex in exercises:
                    reps = ex['reps_list'][i]
                    steps.append({'type': 'exercise', 'exercise_id': ex['exercise_id'],
                                  'reps': reps,
                                  'weight': weight_for(ex['exercise_id'], reps, ex['weight_list'][i])})
                if timer_active:
                    steps.append({'type': 'pause', 'seconds': 90})
    if steps:
        steps.pop()
    return steps


def next_order(orders):
    """Order of a new set in a day or a new step in a schedule: highest existing + 1, or 1.

    Basis: wger/manager/views/set.py#create; wger/manager/views/schedule_step.py#StepCreateView.form_valid
    (aggregate Max('order'), None or 0 counts as 0).
    orders: the existing order values (None allowed).
    Called by the app.
    """
    values = [o for o in orders if o is not None]
    return ((max(values) if values else None) or 0) + 1


def log_chart(logs):
    """Group logs by date and build the chart series of the log pages.

    Basis: wger/weight/helpers.py#process_log_entries.
    logs: list of (id, date, reps, weight) in the app's order (date, reps).
    Returns (by_date, chart_json): by_date an OrderedDict date -> list of the rows; chart_json
    a JSON list with, per distinct (date, reps, weight) whose weight is the highest of that date
    and reps, {'date': 'YYYY-MM-DD', 'id': 'manager:workout:log-<id>', <reps>: weight or 'n.a', …}
    for every reps value seen.
    Called by the app (workout log page, exercise page).
    """
    reps_seen = []
    by_date = OrderedDict()
    max_weight = {}
    for row in logs:
        _id, date, reps, weight = row
        if reps not in reps_seen:
            reps_seen.append(reps)
        by_date.setdefault(date, []).append(row)
        if not max_weight.get(date):
            max_weight[date] = {reps: weight}
        if not max_weight[date].get(reps):
            max_weight[date][reps] = weight
        if weight > max_weight[date][reps]:
            max_weight[date][reps] = weight
    seen = {}
    chart = []
    for _id, date, reps, weight in logs:
        entry = {'date': '%s' % date, 'id': 'manager:workout:log-%s' % _id}
        if seen.get((date, reps, weight)):
            continue
        seen[(date, reps, weight)] = True
        if weight != max_weight[date][reps]:
            continue
        for r in reps_seen:
            entry[r] = str(weight) if (r == reps and isinstance(weight, Decimal)) else (
                weight if r == reps else 'n.a')
        chart.append(entry)
    return by_date, json.dumps(chart)
