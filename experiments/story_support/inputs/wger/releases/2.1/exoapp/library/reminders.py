"""Daily reminder decisions of wger 2.1 (operator cron commands). Standard library only.

Dates are 'YYYY-MM-DD' text as stored.
"""

import datetime


def _date(value):
    return datetime.date.fromisoformat(str(value)[:10])


def _current_step(start_date, durations, is_loop, today):
    # Same walk as schedules.current_step (kept here so this file stands alone).
    if not durations:
        return None
    start = _date(start_date)
    while True:
        for index, weeks in enumerate(durations):
            limit = start + datetime.timedelta(weeks=int(weeks))
            if limit >= today:
                return index
            start = limit
        if not int(is_loop):
            return None


def workout_reminder_due(today, reminder_days, workout_duration_weeks, last_notification,
                         workout_creation_date, schedule):
    """Return (due, delta_days) for the workout-expiry reminder of one user.

    today: 'YYYY-MM-DD'. reminder_days: wger.core_userprofile.workout_reminder.
    workout_duration_weeks: wger.core_userprofile.workout_duration.
    last_notification: wger.core_userprofile.last_workout_notification or None.
    workout_creation_date: creation_date of the user's newest non-template
    workout, or None when the user has none. schedule: the user's active
    schedule as ``{'start_date', 'is_loop', 'durations': [weeks, ...]}`` when it
    has steps, else None.

    Not due when the last reminder is less than 7 days old. When the active
    schedule has a current step, that schedule decides: a loop schedule never
    reminds; a non-loop one reminds only in its last step, when its end date is
    less than reminder_days away (or past). Otherwise the newest workout
    decides: it expires workout_duration weeks after its creation_date and
    reminds when that is less than reminder_days away (or past). delta_days is
    the signed number of days to expiry (negative: expired), None when not computed.
    The caller checks workout_reminder_active and a non-empty email first.

    Basis: ``wger/manager/management/commands/email-reminders.py#Command.handle``;
    ``wger/manager/managers.py#ScheduleManager.get_current_workout``.
    Called by the app (core_userprofile.C6).
    """
    t = _date(today)
    if last_notification and (t - _date(last_notification)) < datetime.timedelta(weeks=1):
        return False, None
    use_schedule = False
    step = None
    if schedule and schedule.get('durations'):
        step = _current_step(schedule['start_date'], schedule['durations'], schedule['is_loop'], t)
        use_schedule = step is not None
    if not use_schedule:
        if workout_creation_date is None:
            return False, None
        delta = _date(workout_creation_date) + datetime.timedelta(weeks=int(workout_duration_weeks)) - t
        return datetime.timedelta(days=int(reminder_days)) > delta, delta.days
    if int(schedule['is_loop']):
        return False, None
    if step != len(schedule['durations']) - 1:
        return False, None
    end = _date(schedule['start_date'])
    for weeks in schedule['durations']:
        end = end + datetime.timedelta(weeks=int(weeks))
    delta = end - t
    return datetime.timedelta(days=int(reminder_days)) > delta, delta.days


def weight_reminder_due(today, num_days, last_entry_date):
    """Return (due, days_since_last_entry) for the weight reminder of one user.

    today: 'YYYY-MM-DD'. num_days: wger.core_userprofile.num_days_weight_reminder.
    last_entry_date: date of the user's latest wger.weight_weightentry, or None.
    Due when num_days > 0, there is an entry, and it is num_days or more days old.
    The caller checks a non-empty email first. No state changes, so the mail
    repeats every run while due.

    Basis: ``wger/weight/management/commands/email-weight-reminder.py#Command.handle``.
    Called by the app (core_userprofile.C7).
    """
    if int(num_days) <= 0 or not last_entry_date:
        return False, None
    days = (_date(today) - _date(last_entry_date)).days
    return days >= int(num_days), days
