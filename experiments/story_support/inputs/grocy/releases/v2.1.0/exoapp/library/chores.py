"""Chores, batteries and tasks: derived values of Grocy v2.1.0 (commit e69346089472).

Re-implements the views chores_current, batteries_current and tasks_current,
the detail endpoints, and the due/overdue marks. Rows are dicts keyed by the
state schema's column names, values in their stored form (moments as text
'YYYY-MM-DD HH:MM:SS'). Standard library only. Paths are relative to the app
repository.
"""

from datetime import date, datetime, timedelta

NEVER = '2999-12-31 23:59:59'


def _same_id(a, b):
    if a is None or b is None:
        return False
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def _is_zero(value):
    if value is None or value == '':
        return True
    try:
        return float(value) == 0.0
    except (TypeError, ValueError):
        return True


def _parse_moment(text):
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(str(text), fmt)
        except ValueError:
            continue
    return None


def _max(values):
    values = [v for v in values if v is not None]
    return max(values) if values else None


def sqlite_add_days(moment, days):
    """SQLite `datetime(moment, '+' || CAST(days AS TEXT) || ' day')`.

    None when moment or days is NULL, when the moment does not parse, or when
    days is negative ('+-3 day' is not a valid modifier). The result is text
    'YYYY-MM-DD HH:MM:SS'.
    basis: migrations/0033.sql; migrations/0035.sql.
    """
    if moment is None or days is None:
        return None
    try:
        n = int(float(days))
    except (TypeError, ValueError):
        return None
    if n < 0:
        return None
    parsed = _parse_moment(moment)
    if parsed is None:
        return None
    return (parsed + timedelta(days=n)).strftime('%Y-%m-%d %H:%M:%S')


def chores_current(chores: list, chores_log: list) -> list:
    """Each chore's last and next execution (view chores_current).

    last_tracked_time = the latest tracked_time over all the chore's log
    rows, undone ones included. next_estimated_execution_time =
    '2999-12-31 23:59:59' for period_type manually, last + period_days days
    for dynamic-regular (None without executions), None for other types.
    basis: migrations/0035.sql; services/ChoresService.php#GetCurrent.
    """
    result = []
    for h in chores:
        last = _max(l.get('tracked_time') for l in chores_log if _same_id(l.get('chore_id'), h.get('id')))
        kind = h.get('period_type')
        if kind == 'manually':
            nxt = NEVER
        elif kind == 'dynamic-regular':
            nxt = sqlite_add_days(last, h.get('period_days'))
        else:
            nxt = None
        result.append({'chore_id': h.get('id'), 'last_tracked_time': last,
                       'next_estimated_execution_time': nxt})
    return result


def chore_details(chore_id: int, chores: list, chores_log: list, users: list) -> dict:
    """What GET /api/chores/{id} answers (the chore card).

    ValueError('Chore does not exist') for an unknown chore. tracked_count
    and last_tracked count only non-undone executions;
    next_estimated_execution_time comes from chores_current (which counts
    undone ones too). last_done_by is the user (without password, with
    display_name) of the non-undone execution at last_tracked.
    basis: services/ChoresService.php#GetChoreDetails.
    """
    chore = next((c for c in chores if _same_id(c.get('id'), chore_id)), None)
    if chore is None:
        raise ValueError('Chore does not exist')
    logs = [l for l in chores_log if _same_id(l.get('chore_id'), chore_id) and _is_zero(l.get('undone'))]
    last = _max(l.get('tracked_time') for l in logs)
    current = next((c for c in chores_current(chores, chores_log) if _same_id(c['chore_id'], chore_id)), None)
    last_row = next((l for l in sorted(logs, key=lambda l: float(l.get('id') or 0))
                     if l.get('tracked_time') == last), None) if last is not None else None
    last_by = None
    if last_row is not None:
        user = next((u for u in users if _same_id(u.get('id'), last_row.get('done_by_user_id'))), None)
        if user is not None:
            last_by = {k: v for k, v in user.items() if k != 'password'}
            last_by['display_name'] = _display_name(user)
    return {'chore': chore, 'last_tracked': last, 'tracked_count': len(logs),
            'last_done_by': last_by,
            'next_estimated_execution_time': current['next_estimated_execution_time'] if current else None}


def _display_name(user):
    def empty(v):
        return v is None or v == '' or v == '0'
    first, last = user.get('first_name'), user.get('last_name')
    if empty(first) and not empty(last):
        return last
    if empty(last) and not empty(first):
        return first
    if not empty(first) and not empty(last):
        return '%s %s' % (first, last)
    return user.get('username')


def batteries_current(batteries: list, cycles: list) -> list:
    """Each battery's last and next charge (view batteries_current).

    last_tracked_time = the latest tracked_time over all its charge cycles,
    undone ones included (battery_id is text and compared numerically).
    next_estimated_charge_time = '2999-12-31 23:59:59' when
    charge_interval_days is 0, else last + charge_interval_days days.
    basis: migrations/0033.sql; services/BatteriesService.php#GetCurrent.
    """
    result = []
    for b in batteries:
        last = _max(c.get('tracked_time') for c in cycles if _same_id(c.get('battery_id'), b.get('id')))
        interval = b.get('charge_interval_days')
        try:
            is_zero = float(interval) == 0.0
        except (TypeError, ValueError):
            is_zero = False
        nxt = NEVER if is_zero else sqlite_add_days(last, interval)
        result.append({'battery_id': b.get('id'), 'last_tracked_time': last,
                       'next_estimated_charge_time': nxt})
    return result


def battery_details(battery_id: int, batteries: list, cycles: list) -> dict:
    """What GET /api/batteries/{id} answers (the battery card).

    ValueError('Battery does not exist') for an unknown battery;
    charge_cycles_count and last_charged count only non-undone cycles;
    next_estimated_charge_time comes from batteries_current.
    basis: services/BatteriesService.php#GetBatteryDetails.
    """
    battery = next((b for b in batteries if _same_id(b.get('id'), battery_id)), None)
    if battery is None:
        raise ValueError('Battery does not exist')
    rows = [c for c in cycles if _same_id(c.get('battery_id'), battery_id) and _is_zero(c.get('undone'))]
    current = next((c for c in batteries_current(batteries, cycles) if _same_id(c['battery_id'], battery_id)), None)
    return {'battery': battery, 'last_charged': _max(c.get('tracked_time') for c in rows),
            'charge_cycles_count': len(rows),
            'next_estimated_charge_time': current['next_estimated_charge_time'] if current else None}


def tasks_current(tasks: list) -> list:
    """The open tasks (view tasks_current): rows with done = 0.

    basis: migrations/0037.sql; services/TasksService.php#GetCurrent.
    """
    return [t for t in tasks if t.get('done') is not None and _is_zero(t.get('done'))]


def due_status(moment, now: datetime, next_x_days: int = 5) -> str:
    """The overview statistics' mark of a next-due time: 'overdue', 'due' or ''.

    'overdue' when the time is before now, 'due' when before now +
    next_x_days days, else '' (also for a missing or unparsable time, which
    moment.js treats as invalid). Used for chores, batteries and the tasks
    counters, with the browser's clock.
    basis: public/viewjs/choresoverview.js#RefreshStatistics; public/viewjs/batteriesoverview.js#RefreshStatistics; public/viewjs/tasks.js#RefreshStatistics.
    """
    if moment is None or moment == '':
        return ''
    parsed = _parse_moment(moment)
    if parsed is None:
        return ''
    if parsed < now:
        return 'overdue'
    if parsed < now + timedelta(days=int(next_x_days)):
        return 'due'
    return ''


def task_status(task: dict, today: date, next_x_days: int = 5) -> str:
    """The tasks list's mark of a task: 'overdue', 'duesoon' or ''.

    With a non-empty due_date: 'overdue' when due_date < today (text
    comparison with YYYY-MM-DD), else 'duesoon' when due_date < today +
    next_x_days, else ''.
    basis: views/tasks.blade.php.
    """
    due = task.get('due_date')
    if due is None or due == '' or due == '0':
        return ''
    if str(due) < today.isoformat():
        return 'overdue'
    if str(due) < (today + timedelta(days=int(next_x_days))).isoformat():
        return 'duesoon'
    return ''
