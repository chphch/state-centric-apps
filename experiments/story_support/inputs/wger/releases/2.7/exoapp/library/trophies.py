"""Trophy statistics and checks of wger 2.7.

Statistics are a dict with the columns of trophies_userstatistics. Logs are
{'weight', 'weight_unit_id', 'repetitions'}; sessions are
{'datetime_start', 'datetime_end'} (aware datetimes); ``tz`` is the user's zone.
"""

import datetime
from decimal import Decimal

from units import log_weight_kg

INACTIVE_USER_DAYS = 30


def calculate_streaks(dates: list[datetime.date], today: datetime.date) -> tuple[int, int]:
    """(current, longest) runs of consecutive days; current is the last run when
    the last day is today or yesterday, else 0.
    Basis: wger/trophies/services/statistics.py#UserStatisticsService._calculate_streaks."""
    if not dates:
        return 0, 0
    days = sorted(set(dates))
    longest = streak = 1
    for i in range(1, len(days)):
        streak = streak + 1 if (days[i] - days[i - 1]).days == 1 else 1
        longest = max(longest, streak)
    current = streak if (today - days[-1]).days <= 1 else 0
    return current, longest


def calculate_weekend_streak(dates: list[datetime.date], today: datetime.date) -> tuple:
    """(streak, last complete weekend's Saturday): weekends with a session on
    both Saturday and Sunday, counted while consecutive (7 days apart); the
    streak is 0 when the last complete weekend is more than 7 days before the
    most recent Saturday. Basis: wger/trophies/services/statistics.py#UserStatisticsService._calculate_weekend_streak."""
    if not dates:
        return 0, None
    s = set(dates)
    weekends = sorted({d if d.weekday() == 5 else d - datetime.timedelta(days=1)
                       for d in s if (d.weekday() == 5 and d + datetime.timedelta(days=1) in s)
                       or (d.weekday() == 6 and d - datetime.timedelta(days=1) in s)})
    if not weekends:
        return 0, None
    streak = 1
    for i in range(1, len(weekends)):
        streak = streak + 1 if (weekends[i] - weekends[i - 1]).days == 7 else 1
    last = weekends[-1]
    last_saturday = today - datetime.timedelta(days=(today.weekday() - 5) % 7)
    return (streak if (last_saturday - last).days <= 7 else 0), last


def last_inactive_date(dates: list[datetime.date]) -> datetime.date | None:
    """The last session day before a gap of 30 days or more, or None.
    Basis: wger/trophies/services/statistics.py#UserStatisticsService._calculate_last_inactive_date."""
    days = sorted(set(dates))
    out = None
    for i in range(1, len(days)):
        if (days[i] - days[i - 1]).days >= 30:
            out = days[i - 1]
    return out


def recalculate(logs: list[dict], sessions: list[dict], tz, today: datetime.date,
                has_time_zone: bool) -> dict:
    """Full recalculation of the statistics row.

    total_weight_lifted = Σ kg × repetitions over logs having both; total
    workouts = number of sessions; streaks, last workout day, weekend streak,
    1 January flag and last inactive day from the sessions' local days;
    earliest/latest local start times of sessions with an end, only when the
    profile has a time_zone. Basis: wger/trophies/services/statistics.py#UserStatisticsService.update_statistics."""
    total = Decimal('0')
    for log in logs:
        if log.get('weight') is not None and log.get('repetitions') is not None:
            total += log_weight_kg(log['weight'], log.get('weight_unit_id')) * Decimal(log['repetitions'])
    days = sorted({s['datetime_start'].astimezone(tz).date() for s in sessions if s.get('datetime_start')})
    current, longest = calculate_streaks(days, today)
    weekend, last_weekend = calculate_weekend_streak(days, today)
    times = [s['datetime_start'].astimezone(tz).time() for s in sessions if s.get('datetime_end')]
    return {
        'total_weight_lifted': total, 'total_workouts': len(sessions),
        'current_streak': current, 'longest_streak': longest,
        'last_workout_date': days[-1] if days else None,
        'earliest_workout_time': min(times) if has_time_zone and times else None,
        'latest_workout_time': max(times) if has_time_zone and times else None,
        'weekend_workout_streak': weekend, 'last_complete_weekend_date': last_weekend,
        'worked_out_jan_1': any(d.month == 1 and d.day == 1 for d in days),
        'last_inactive_date': last_inactive_date(days),
    }


def increment(stats: dict, session_count: int, tz, has_time_zone: bool, log: dict | None = None,
              session: dict | None = None, log_session: dict | None = None,
              weekend_days_with_sessions: set | None = None) -> dict:
    """Incremental update after a new log (``log``, with its session
    ``log_session``) or a new/changed session (``session``).

    A log with weight adds kg × (repetitions or 1). A session day later than
    last_workout_date extends or restarts the streak (gap of 1 day extends,
    larger restarts at 1 and, from 30 days, sets last_inactive_date to the old
    last day), updates longest, last day, the 1 January flag and the weekend
    streak (``weekend_days_with_sessions``: the local days with sessions, used to
    see whether both days of that weekend have one). A session with an end
    widens earliest/latest start time when the profile has a time_zone.
    total_workouts becomes ``session_count``.
    Basis: wger/trophies/services/statistics.py#UserStatisticsService.increment_workout.
    """
    s = dict(stats)
    if log and log.get('weight') is not None:
        reps = Decimal(log['repetitions']) if log.get('repetitions') else Decimal('1')
        s['total_weight_lifted'] = Decimal(s['total_weight_lifted']) + log_weight_kg(
            log['weight'], log.get('weight_unit_id')) * reps
    src = session or log_session
    day = src['datetime_start'].astimezone(tz).date() if src else None
    if day and (s['last_workout_date'] is None or day > s['last_workout_date']):
        if s['last_workout_date']:
            gap = (day - s['last_workout_date']).days
            if gap == 1:
                s['current_streak'] += 1
            elif gap > 1:
                if gap >= 30:
                    s['last_inactive_date'] = s['last_workout_date']
                s['current_streak'] = 1
        else:
            s['current_streak'] = 1
        s['longest_streak'] = max(s['longest_streak'], s['current_streak'])
        s['last_workout_date'] = day
        if day.month == 1 and day.day == 1:
            s['worked_out_jan_1'] = True
        if day.weekday() in (5, 6):
            sat = day if day.weekday() == 5 else day - datetime.timedelta(days=1)
            have = weekend_days_with_sessions or set()
            if sat in have and sat + datetime.timedelta(days=1) in have:
                last = s.get('last_complete_weekend_date')
                if last:
                    since = (sat - last).days
                    if since == 7:
                        s['weekend_workout_streak'] += 1
                    elif since > 7:
                        s['weekend_workout_streak'] = 1
                else:
                    s['weekend_workout_streak'] = 1
                s['last_complete_weekend_date'] = sat
    if session and session.get('datetime_end') and has_time_zone:
        t = session['datetime_start'].astimezone(tz).time()
        if s['earliest_workout_time'] is None or t < s['earliest_workout_time']:
            s['earliest_workout_time'] = t
        if s['latest_workout_time'] is None or t > s['latest_workout_time']:
            s['latest_workout_time'] = t
    s['total_workouts'] = session_count
    return s


def _parse_hhmm(value):
    try:
        parts = value.split(':')
        return datetime.time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    except (ValueError, IndexError, AttributeError):
        return None


def trophy_earned(checker_class: str, params: dict, stats: dict) -> bool:
    """Whether a non-PR trophy's check passes on the statistics.
    Basis: wger/trophies/checkers/*.py#*.check."""
    def pos_int(key):
        v = params.get(key)
        return isinstance(v, int) and v > 0
    if checker_class == 'workout_count_based':
        return pos_int('count') and stats['total_workouts'] >= params['count']
    if checker_class == 'streak':
        return pos_int('days') and max(stats['current_streak'], stats['longest_streak']) >= params['days']
    if checker_class == 'weekend_warrior':
        return pos_int('weekends') and stats['weekend_workout_streak'] >= params['weekends']
    if checker_class == 'volume':
        kg = params.get('kg')
        return isinstance(kg, (int, float)) and kg > 0 and Decimal(stats['total_weight_lifted']) >= Decimal(kg)
    if checker_class == 'time_based':
        before, after = params.get('before'), params.get('after')
        if before is None and after is None:
            return False
        if before is not None:
            t = _parse_hhmm(before)
            if t and stats['earliest_workout_time'] is not None and stats['earliest_workout_time'] < t:
                return True
        if after is not None:
            t = _parse_hhmm(after)
            if t and stats['latest_workout_time'] is not None and stats['latest_workout_time'] > t:
                return True
        return False
    if checker_class == 'date_based':
        return params.get('month') == 1 and params.get('day') == 1 and bool(stats['worked_out_jan_1'])
    if checker_class == 'inactivity_return':
        return (pos_int('inactive_days') and stats['last_inactive_date'] is not None
                and stats['last_workout_date'] is not None
                and stats['last_workout_date'] > stats['last_inactive_date'])
    return False


def one_rep_max_estimate(weight, repetitions, rir) -> float | None:
    """weight × 36 / (37 − (repetitions + RiR)), two decimals; None when weight
    or repetitions is missing or the denominator is 0.
    Basis: wger/trophies/checkers/personal_record.py#PersonalRecordChecker._estimate_one_rep_max."""
    if weight is None or repetitions is None:
        return None
    reps = Decimal(repetitions) + (Decimal(rir) if rir is not None else 0)
    if reps == 37:
        return None
    return round(float(Decimal(weight) * (Decimal(36) / (Decimal(37) - reps))), 2)


def personal_record(log: dict, latest_pr_estimate_known: bool, latest_pr_estimate) -> bool:
    """Whether a new log earns a Personal Record. ``latest_pr_estimate_known``
    is False when the user has no Personal Record of the log's exercise.
    Basis: wger/trophies/checkers/personal_record.py#PersonalRecordChecker.check."""
    if not latest_pr_estimate_known:
        return True
    current = one_rep_max_estimate(log.get('weight'), log.get('repetitions'), log.get('rir'))
    if current is None:
        return False
    return not (latest_pr_estimate is not None and latest_pr_estimate >= current)


def skip_user(trophies_enabled_instance: bool, trophies_enabled_profile: bool,
              last_login: datetime.datetime | None, now: datetime.datetime) -> bool:
    """No trophy evaluation when the instance or the profile disables trophies,
    or the last login is more than 30 days ago.
    Basis: wger/trophies/services/trophy.py#TrophyService.should_skip_user."""
    if not trophies_enabled_instance or not trophies_enabled_profile:
        return True
    return last_login is not None and last_login < now - datetime.timedelta(days=INACTIVE_USER_DAYS)
