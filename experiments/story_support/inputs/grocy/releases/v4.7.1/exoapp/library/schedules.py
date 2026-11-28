"""Chore and battery schedules of Grocy v4.7.1 that the state schema cannot express.

Standard library only. Times are the stored text 'YYYY-MM-DD HH:MM:SS' (server local).
"""

import calendar
from datetime import datetime, timedelta
import random as _random

FMT = '%Y-%m-%d %H:%M:%S'
NEVER = '2999-12-31 23:59:59'
WEEKDAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday']  # SQLite weekday N


def _dt(text):
    text = text.strip()
    if len(text) == 10:
        text += ' 00:00:00'
    return datetime.strptime(text[:19], FMT)


def _s(dt):
    return dt.strftime(FMT)


def _add_months_sqlite(dt, months):
    """SQLite '+N month': add to the month field, then normalise an overflowing day."""
    y, m = divmod(dt.month - 1 + months, 12)
    y += dt.year
    m += 1
    last = calendar.monthrange(y, m)[1]
    base = dt.replace(year=y, month=m, day=1)
    return base + timedelta(days=dt.day - 1) if dt.day > last else dt.replace(year=y, month=m)


def _add_years_sqlite(dt, years):
    return _add_months_sqlite(dt, 12 * years)


def normalize_tracked_time(chore, tracked_time):
    """Execution time as stored: for date-only chores, and for a date given without a time,
    the first 10 characters + ' 00:00:00'; otherwise the given value as is. (The app keeps
    a date without a time as the bare 'YYYY-MM-DD' for chores that are not date-only; the
    port stores one text form, see the state schema's Out of scope and the questions file.)

    Basis: services/ChoresService.php#TrackChore; controllers/Api/ChoresApiController.php#TrackChoreExecution.
    """
    if int(chore.get('track_date_only') or 0) == 1 or len(tracked_time.strip()) == 10:
        return tracked_time[:10] + ' 00:00:00'
    return tracked_time


def average_frequency_hours(log):
    """Average of whole hours between consecutive not-undone executions of a chore
    (each execution against the latest earlier one; truncated to int); None when fewer
    than two.

    Basis: migrations/0167.sql#chores_execution_timeline, #chores_execution_average_frequency.
    """
    times = sorted(_dt(r['tracked_time']) for r in log if int(r.get('undone') or 0) == 0 and r.get('tracked_time'))
    gaps = []
    for i, t in enumerate(times):
        earlier = [x for x in times[:i] if x < t]
        if earlier:
            gaps.append(int((t - earlier[-1]).total_seconds() / 3600))
    return sum(gaps) / len(gaps) if gaps else None


def next_estimated_execution_time(chore, log, now):
    """Next due time of a chore, as the view chores_current; None for inactive or manual
    chores (or when the inputs give no time).

    rescheduled_date wins; a never-tracked non-manual chore is due at start_date; else by
    period_type from the last not-undone execution L: hourly L + interval h; daily the day
    of L + interval days at start_date's time; weekly the earliest of the configured
    weekdays on or after L + 1 day + (interval - 1) weeks (L here is the latest execution
    including undone ones, as the view's subquery does); monthly start of L's month +
    interval months + (period_days - 1) days at 00:00:00; yearly year of L + interval with
    start_date's month-day and L's time; adaptive L + average frequency hours (0 when
    unknown). Then: rollover and now past it -> today at its time (23:59:59 for date-only);
    date-only -> its day at 23:59:59.

    Basis: migrations/0185.sql#chores_current.
    """
    if int(chore.get('active') if chore.get('active') is not None else 1) != 1:
        return None
    done = [r for r in log if int(r.get('undone') or 0) == 0 and r.get('tracked_time')]
    last = max((r['tracked_time'] for r in done), default=None)
    ptype = chore['period_type']
    interval = int(chore.get('period_interval') or 1)
    nxt = None
    if chore.get('rescheduled_date'):
        nxt = _dt(chore['rescheduled_date'])
    elif last is None and ptype != 'manually':
        nxt = _dt(chore['start_date']) if chore.get('start_date') else None
    elif ptype == 'manually':
        nxt = None
    elif ptype == 'hourly':
        nxt = _dt(last) + timedelta(hours=interval)
    elif ptype == 'daily':
        d = _dt(last) + timedelta(days=interval)
        start_time = _dt(chore['start_date']).strftime('%H:%M:%S') if chore.get('start_date') else '00:00:00'
        nxt = _dt(d.strftime('%Y-%m-%d') + ' ' + start_time)
    elif ptype == 'weekly':
        any_last = max((r['tracked_time'] for r in log if r.get('tracked_time')), default=None)
        if any_last is not None:
            base = _dt(any_last) + timedelta(days=1 + (interval - 1) * 7)
            cands = []
            for n, name in enumerate(WEEKDAYS):
                if name in (chore.get('period_config') or ''):
                    py_n = (n - 1) % 7  # SQLite 0 = Sunday, Python 0 = Monday
                    cands.append(base + timedelta(days=(py_n - base.weekday()) % 7))
            nxt = min(cands) if cands else None
    elif ptype == 'monthly':
        som = _dt(last).replace(day=1, hour=0, minute=0, second=0)
        nxt = _add_months_sqlite(som, interval) + timedelta(days=int(chore.get('period_days') or 0) - 1)
    elif ptype == 'yearly':
        y = _add_years_sqlite(_dt(last), interval)
        md = (chore.get('start_date') or '')[4:10]
        nxt = _dt(str(y.year).zfill(4) + md + ' ' + y.strftime('%H:%M:%S'))
    elif ptype == 'adaptive':
        nxt = _dt(last) + timedelta(hours=average_frequency_hours(log) or 0)
    if nxt is None:
        return None
    now_dt = _dt(now)
    date_only = int(chore.get('track_date_only') or 0) == 1
    if int(chore.get('rollover') or 0) == 1 and now_dt > nxt:
        return now_dt.strftime('%Y-%m-%d') + (' 23:59:59' if date_only else nxt.strftime(' %H:%M:%S'))
    if date_only:
        return nxt.strftime('%Y-%m-%d') + ' 23:59:59'
    return _s(nxt)


def _display_name(u):
    first, last = u.get('first_name') or '', u.get('last_name') or ''
    if not first and last:
        return last
    if not last and first:
        return first
    if first and last:
        return f'{first} {last}'
    return u['username']


def next_execution_assignee(chore, users, log, rng=None):
    """User id the next execution of a chore is assigned to.

    rescheduled_next_execution_assigned_to_user_id wins. Otherwise the members are the
    users (in id order) whose id is in the comma list assignment_config: random -> the
    only member, or a random one (raises ValueError when there is none, as PHP's
    array_rand on an empty array); in-alphabetical-order -> the member after the one who
    did the latest not-undone execution, by display name in byte order, wrapping to the
    first (None when there is no member); who-least-did-first -> the member with the
    fewest not-undone executions (ties: smallest id); other types -> None.

    Basis: services/ChoresService.php#CalculateNextExecutionAssignment;
    migrations/0083.sql#chores_execution_users_statistics.
    """
    if chore.get('rescheduled_next_execution_assigned_to_user_id'):
        return chore['rescheduled_next_execution_assigned_to_user_id']
    rng = rng or _random
    config = [x for x in (chore.get('assignment_config') or '').split(',') if x != '']
    members = [u for u in sorted(users, key=lambda u: u['id']) if str(u['id']) in config]
    done = [r for r in log if int(r.get('undone') or 0) == 0]
    last_by = None
    if done:
        last_time = max(r['tracked_time'] for r in done)
        same = sorted([r for r in done if r['tracked_time'] == last_time],
                      key=lambda r: r.get('row_created_timestamp') or '', reverse=True)
        last_by = same[0].get('done_by_user_id')
    t = chore.get('assignment_type')
    if t == 'random':
        if len(members) == 1:
            return members[0]['id']
        if not members:
            raise ValueError('array_rand(): Argument #1 ($array) cannot be empty')
        return rng.choice(members)['id']
    if t == 'in-alphabetical-order':
        ordered = sorted(members, key=lambda u: _display_name(u).encode('utf-8'))
        for i, u in enumerate(ordered):
            if u['id'] == last_by and i + 1 < len(ordered):
                return ordered[i + 1]['id']
        return ordered[0]['id'] if ordered else None
    if t == 'who-least-did-first':
        if not members:
            return None
        counts = {u['id']: sum(1 for r in done if r.get('done_by_user_id') == u['id']) for u in members}
        return min(members, key=lambda u: (counts[u['id']], u['id']))['id']
    return None


def next_estimated_charge_time(battery, cycles):
    """Next charge due time of a battery, as the view batteries_current: None for an
    inactive battery; '2999-12-31 23:59:59' when charge_interval_days is 0; else the
    latest not-undone charge + interval days (None when never charged).

    Basis: migrations/0172.sql#batteries_current.
    """
    if int(battery.get('active') if battery.get('active') is not None else 1) != 1:
        return None
    days = int(battery.get('charge_interval_days') or 0)
    if days == 0:
        return NEVER
    done = [c['tracked_time'] for c in cycles if int(c.get('undone') or 0) == 0 and c.get('tracked_time')]
    if not done:
        return None
    return _s(_dt(max(done)) + timedelta(days=days))
