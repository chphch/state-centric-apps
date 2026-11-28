"""Schedule computations of wger 2.1 over wger.manager_schedule / wger.manager_schedulestep rows.

Standard library only. Dates are 'YYYY-MM-DD' text. ``durations`` is the list of
wger.manager_schedulestep.duration values (weeks) of one schedule in step order
(ascending ``order``).
"""

import datetime


def _date(value):
    return datetime.date.fromisoformat(str(value)[:10])


def current_step(start_date, durations, is_loop, today):
    """Return the index in ``durations`` of the schedule's current step, or None.

    start_date: wger.manager_schedule.start_date. durations: step durations in
    weeks. is_loop: wger.manager_schedule.is_loop (0/1). today: 'YYYY-MM-DD'.
    Walks the steps from start_date; the current step is the first whose end
    (start + duration weeks) is on or after today. A schedule that has not
    started yet returns its first step. A non-loop schedule past its last step
    returns None; a loop schedule starts over. No steps: None.

    Basis: ``wger/manager/models/schedule.py#Schedule.get_current_scheduled_workout``.
    Called by the app (dashboard, calendar, schedule view, reminders).
    """
    if not durations:
        return None
    start = _date(start_date)
    t = _date(today)
    while True:
        for index, weeks in enumerate(durations):
            limit = start + datetime.timedelta(weeks=int(weeks))
            if limit >= t:
                return index
            start = limit
        if not int(is_loop):
            return None


def end_date(start_date, durations, is_loop):
    """Return the day a non-loop schedule ends ('YYYY-MM-DD'), or None for a loop.

    The end is start_date plus the sum of the step durations in weeks.
    Basis: ``wger/manager/models/schedule.py#Schedule.get_end_date``. Called by the app.
    """
    if int(is_loop):
        return None
    end = _date(start_date)
    for weeks in durations:
        end = end + datetime.timedelta(weeks=int(weeks))
    return end.isoformat()


def step_dates(start_date, durations, index):
    """Return (start, end) of step ``index`` as 'YYYY-MM-DD' texts.

    Basis: ``wger/manager/models/schedule_step.py#ScheduleStep.get_dates``. Called by the app
    (schedule view).
    """
    start = end = _date(start_date)
    previous = 0
    for i, weeks in enumerate(durations):
        start += datetime.timedelta(weeks=previous)
        end += datetime.timedelta(weeks=int(weeks))
        previous = int(weeks)
        if i == index:
            return start.isoformat(), end.isoformat()
    raise IndexError(index)


def current_workout(schedules, workouts, today):
    """Return (workout_id, schedule_id) of the user's current workout.

    schedules: the user's wger.manager_schedule rows as dicts with 'id',
    'is_active', 'start_date', 'is_loop' and 'steps' (list of dicts with
    'workout_id' and 'duration', in step order). workouts: the user's
    wger.manager_workout rows with is_template 0, as dicts with 'id' and
    'creation_date'. today: 'YYYY-MM-DD'.

    When the active schedule has steps and a current step, its step's workout
    and the schedule's id; otherwise the workout with the latest creation_date
    (the highest id among equal dates is taken here; the app's choice among
    equal dates is unspecified) and None; (None, None) when there is no workout.

    Basis: ``wger/manager/managers.py#ScheduleManager.get_current_workout``.
    Called by the app (dashboard, workout overview, calendar, reminders).
    """
    active = [s for s in schedules if int(s.get('is_active', 0))]
    if active:
        schedule = active[0]
        steps = schedule.get('steps') or []
        if steps:
            idx = current_step(schedule['start_date'], [s['duration'] for s in steps],
                               schedule['is_loop'], today)
            if idx is not None:
                return steps[idx]['workout_id'], schedule['id']
    if not workouts:
        return None, None
    latest = max(workouts, key=lambda w: (str(w['creation_date']), w['id']))
    return latest['id'], None
