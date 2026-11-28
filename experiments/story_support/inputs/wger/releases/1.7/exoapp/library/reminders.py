"""Selections made by the scheduled jobs of wger 1.7.

Basis: wger/manager/management/commands/email-reminders.py,
wger/weight/management/commands/email-weight-reminder.py,
wger/core/management/commands/delete-temp-users.py,
wger/gym/management/commands/inactive-members.py.
The jobs run whenever the deployment's cron calls them; the code sets no time.
Standard library only.
"""

import datetime

from workouts import current_scheduled_step, schedule_end_date


def workout_reminder_due(workout_reminder, workout_duration, last_notification,
                         current_creation_date, schedule, today=None):
    """Whether a workout expiry reminder is due for one profile.

    Basis: wger/manager/management/commands/email-reminders.py#Command.handle.
    The caller has already kept only profiles with workout_reminder_active 1 and a non-empty
    account email.
    workout_reminder, workout_duration, last_notification: the profile's values.
    current_creation_date: creation_date of the current workout when it does not come from a
    schedule (see workouts.current_workout), else None.
    schedule: None, or {'start_date', 'is_loop', 'durations'} of the active schedule whose
    current step exists (steps in order).
    Returns None when nothing is sent, else (days, expired) where days = |delta| in days and
    expired = delta < 0; delta is the expiry date minus today:
    - no schedule: creation_date + workout_duration weeks;
    - non-loop schedule whose current step is its last step: the schedule's end date.
    A reminder is due when delta < workout_reminder days. Nothing is sent when the last
    reminder is less than 7 days old, or for loop schedules.
    The caller then sets last_workout_notification = today and sends the email
    (outside.send_workout_reminder).
    Called by the app (core_userprofile.C8).
    """
    today = today or datetime.date.today()
    if last_notification and today - last_notification < datetime.timedelta(weeks=1):
        return None
    delta = None
    if schedule is None and current_creation_date is not None:
        delta = current_creation_date + datetime.timedelta(weeks=workout_duration) - today
    elif schedule is not None and not schedule['is_loop']:
        idx = current_scheduled_step(schedule['start_date'], schedule['durations'],
                                     schedule['is_loop'], today)
        if idx is not None and idx == len(schedule['durations']) - 1:
            delta = schedule_end_date(schedule['start_date'], schedule['durations'], False) - today
    if delta is None:
        return None
    if datetime.timedelta(days=workout_reminder) > delta:
        return abs(delta.days), delta.days < 0
    return None


def weight_reminder_due(num_days, last_entry_date, today=None):
    """Whether a body weight reminder is due for one profile.

    Basis: wger/weight/management/commands/email-weight-reminder.py#Command.handle.
    num_days: num_days_weight_reminder (the job only looks at profiles with > 0 and an email).
    last_entry_date: date of the latest weight entry, or None (then nothing is sent).
    Returns the number of days since that entry when it is >= num_days, else None.
    Nothing is recorded: the email goes out at every run while due.
    Called by the app (core_userprofile.C9).
    """
    today = today or datetime.date.today()
    if not num_days or num_days <= 0 or last_entry_date is None:
        return None
    days = (today - last_entry_date).days
    return days if days >= num_days else None


def temporary_users_to_delete(users, now=None):
    """Guest accounts the cleanup job deletes.

    Basis: wger/core/management/commands/delete-temp-users.py#Command.handle.
    users: list of (user_id, date_joined) of accounts whose profile has is_temporary 1;
    date_joined an aware or naive datetime matching `now`.
    Returns the ids whose date_joined is at least 7 days before now.
    Called by the app (auth_user.C11).
    """
    now = now or datetime.datetime.utcnow()
    return [uid for (uid, joined) in users if now - joined >= datetime.timedelta(7)]


def inactive_members(members, weeks, today=None):
    """Members listed in a gym's inactive-members email.

    Basis: wger/gym/management/commands/inactive-members.py#Command.handle.
    members: list of (user_id, last_activity) of the gym's accounts that are active, have no
    staff permission and whose gym_gymuserconfig.include_inactive is 1; last_activity from
    core_usercache (date or None).
    weeks: the gym's weeks_inactive; 0 means the gym is skipped.
    Returns (inactive, never_active): inactive the (user_id, last_activity) with
    today - last_activity > weeks weeks, sorted by last_activity; never_active the user ids
    with last_activity None. Both empty when weeks is 0.
    Called by the app (gym_gymconfig.C2); when either list is non-empty each trainer of the
    gym with an email and overview_inactive 1 gets outside.send_inactive_members.
    """
    today = today or datetime.date.today()
    if not weeks:
        return [], []
    inactive, never = [], []
    for uid, last in members:
        if not last:
            never.append(uid)
        elif today - last > datetime.timedelta(weeks=weeks):
            inactive.append((uid, last))
    inactive.sort(key=lambda m: m[1])
    return inactive, never
