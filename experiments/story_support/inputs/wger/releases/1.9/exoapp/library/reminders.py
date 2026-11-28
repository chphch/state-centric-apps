"""Decisions of the scheduled reminder jobs of wger 1.9.

Basis: app/wger/manager/management/commands/email-reminders.py,
app/wger/weight/management/commands/email-weight-reminder.py,
app/wger/gym/management/commands/inactive-members.py. The jobs run when the
operator's cron starts them; the frequency is not in the code.
"""
import datetime

from workouts import current_scheduled_step, schedule_end_date, current_workout


def _date(t):
    return datetime.date.fromisoformat(t)


def workout_reminder(profile, email, today, active_schedule, steps, workouts):
    """Whether the workout-expiry e-mail is due for one account.

    profile: core_userprofile row (dict) with 'workout_reminder_active',
      'workout_reminder', 'workout_duration', 'last_workout_notification'.
    email: auth_user.email ('' when none).
    today: 'YYYY-MM-DD'.
    active_schedule, steps, workouts: as for workouts.current_workout.
    Returns None when nothing is sent, else {'workout_id', 'expired' (bool),
    'days' (absolute days)}; the caller then sets last_workout_notification
    to today and sends mail.workout_reminder_message in the notification
    language.
    Rules: needs workout_reminder_active and an e-mail; nothing within 7 days
    of the last notification; outside a schedule the workout expires
    workout_duration weeks after its creation_date; in a non-loop schedule only
    while its current step is its last step, and it expires at the schedule's
    end; a loop never sends. Sent when workout_reminder days > days left.
    Basis: email-reminders.py#Command.handle. Called by the app (job).
    """
    if not profile['workout_reminder_active'] or not email:
        return None
    t = _date(today)
    last = profile.get('last_workout_notification')
    if last and t - _date(last) < datetime.timedelta(weeks=1):
        return None
    workout_id, schedule_id = current_workout(active_schedule, steps, workouts, today)
    if not schedule_id and workout_id:
        w = next(w for w in workouts if w['id'] == workout_id)
        delta = _date(w['creation_date']) + datetime.timedelta(weeks=profile['workout_duration']) - t
    elif schedule_id and not active_schedule['is_loop']:
        step = current_scheduled_step(active_schedule['start_date'], active_schedule['is_loop'],
                                      steps, today)
        if not steps or step is not steps[-1]:
            return None
        delta = _date(schedule_end_date(active_schedule['start_date'], 0, steps)) - t
    else:
        return None
    if datetime.timedelta(days=profile['workout_reminder']) > delta:
        return {'workout_id': workout_id, 'expired': delta.days < 0, 'days': abs(delta.days)}
    return None


def weight_reminder(num_days_weight_reminder, email, entries, today):
    """Whether the weight reminder e-mail is due for one account.

    num_days_weight_reminder: core_userprofile column; email: auth_user.email;
    entries: the user's weight_weightentry rows; today: 'YYYY-MM-DD'.
    Returns None or {'date': latest entry date, 'days': days since it}; it is
    due when the setting is above 0, there is an e-mail and an entry, and the
    latest entry is at least that many days old. Nothing is stored, so every
    run sends it again. Basis: email-weight-reminder.py#Command.handle.
    Called by the app (job).
    """
    if not num_days_weight_reminder or num_days_weight_reminder <= 0 or not email or not entries:
        return None
    latest = max(e['date'] for e in entries)
    diff = (_date(today) - _date(latest)).days
    if diff >= num_days_weight_reminder:
        return {'date': latest, 'days': diff}
    return None


def inactive_members(weeks_inactive, accounts, today):
    """The inactive-member mails of one gym.

    weeks_inactive: gym_gymconfig.weeks_inactive (0 = no mail).
    accounts: the gym's accounts (profiles with gym_id = this gym), dicts with
      'user_id', 'is_active', 'email', 'is_trainer' (holds gym.gym_trainer),
      'is_any_admin' (permissions.is_any_gym_admin), 'include_inactive'
      (gym_gymuserconfig column; the app fails when a member has no row),
      'overview_inactive' (gym_gymadminconfig column for trainers),
      'last_activity' (core_usercache), 'notification_language'.
    Returns a list of {'to': trainer dict, 'inactive': [(account, date)],
    'never_active': [account]}; empty when weeks_inactive is 0 or nobody is
    inactive. Inactive = last_activity more than weeks_inactive weeks before
    today; never active = last_activity NULL.
    Basis: inactive-members.py#Command.handle. Called by the app (job).
    """
    if not weeks_inactive:
        return []
    t = _date(today)
    trainers, inactive, never = [], [], []
    for a in accounts:
        if not a['is_active']:
            continue
        if a['is_trainer']:
            trainers.append(a)
        if a['is_any_admin']:
            continue
        if not a['include_inactive']:
            continue
        if not a['last_activity']:
            never.append(a)
        elif t - _date(a['last_activity']) > datetime.timedelta(weeks=weeks_inactive):
            inactive.append((a, a['last_activity']))
    if not (inactive or never):
        return []
    out = []
    for tr in trainers:
        if not tr['email'] or not tr.get('overview_inactive'):
            continue
        out.append({'to': tr, 'inactive': inactive, 'never_active': never})
    return out
