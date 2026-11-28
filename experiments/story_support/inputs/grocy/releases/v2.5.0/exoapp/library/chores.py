"""Chores, batteries and tasks logic of Grocy v2.5.0 (due times, assignment).

Rows are dicts in stored form; times are SQLite text in server local time.
`now` is a local datetime.
"""

import random as _random

from . import phpsem
from . import sqltime

PERIOD_TYPES = ("manually", "dynamic-regular", "daily", "weekly", "monthly")
ASSIGNMENT_TYPES = ("no-assignment", "who-least-did-first", "random", "in-alphabetical-order")
WEEKDAYS = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")


def _n(v):
    num = phpsem.sql_num(v)
    return num if isinstance(num, (int, float)) else None


def _valid_logs(chore_id, chores_log):
    return [l for l in chores_log if _n(l.get("chore_id")) == _n(chore_id) and _n(l.get("undone")) == 0]


def last_tracked_time(chore_id, chores_log):
    """MAX(tracked_time) over the chore's not-undone executions (text order); None when there are none.

    Basis: migrations/0083.sql (chores_current); services/ChoresService.php#GetChoreDetails.
    """
    return sqltime.max_text(l.get("tracked_time") for l in _valid_logs(chore_id, chores_log))


def next_estimated_execution_time(chore, chores_log, now):
    """View chores_current.next_estimated_execution_time for one chore.

    From the last not-undone execution L (or now when there is none, except dynamic-regular):
      manually        -> '2999-12-31 23:59:59'
      dynamic-regular -> L + period_days days (None without an execution)
      daily           -> L + 1 day
      weekly          -> L + 1 day, then forward to the first weekday found in period_config
                         checked in the order sunday..saturday (SQL LIKE, case-insensitive);
                         None when none is listed
      monthly         -> start of the month of (L + 1 month, day overflow as SQLite), 00:00:00,
                         + (period_days - 1) days
      other           -> None
    With rollover = 1, a time earlier than now becomes today's date with that time of day.
    Basis: migrations/0083.sql (chores_current, with 0077 '1 days' and 0078 rollover).
    """
    last = last_tracked_time(chore.get("id"), chores_log)
    base = sqltime.parse(last) if last is not None else now
    pt = chore.get("period_type")
    days = _n(chore.get("period_days"))
    result = None
    if pt == "manually":
        result = sqltime.NEVER
    elif pt == "dynamic-regular":
        if last is not None and days is not None and base is not None:
            result = sqltime.fmt(sqltime.add_days(base, days))
    elif pt == "daily":
        result = sqltime.fmt(sqltime.add_days(base, 1)) if base is not None else None
    elif pt == "weekly":
        cfg = chore.get("period_config")
        if cfg is not None and base is not None:
            for idx, name in enumerate(WEEKDAYS):
                if phpsem.sql_like(str(cfg), "%" + name + "%"):
                    result = sqltime.fmt(sqltime.weekday(sqltime.add_days(base, 1), idx))
                    break
    elif pt == "monthly":
        if days is not None and base is not None:
            start = sqltime.start_of_month(sqltime.add_months(base, 1))
            result = sqltime.fmt(sqltime.add_days(start, days - 1))
    if result is not None and _n(chore.get("rollover")) == 1 and sqltime.now_text(now) > result:
        result = now.strftime("%Y-%m-%d") + " " + result[11:19]
    return result


def chore_track_time(chore, given_time, now):
    """The tracked_time an execution gets.

    The API takes `tracked_time` only when it is 'YYYY-MM-DD HH:MM:SS' or 'YYYY-MM-DD' (else now);
    for a chore with track_date_only = 1 it becomes 'YYYY-MM-DD 00:00:00'.
    A bare 'YYYY-MM-DD' for any other chore is stored as given (a day in the schema's
    'day or moment' text form for chores_log.tracked_time); it sorts before that day's
    00:00:00 executions.
    Basis: controllers/ChoresApiController.php#TrackChoreExecution; services/ChoresService.php#TrackChore.
    """
    t = now.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(given_time, str) and (_is_iso_datetime(given_time) or _is_iso_date(given_time)):
        t = given_time
    if _n(chore.get("track_date_only")) == 1:
        t = t[0:10] + " 00:00:00"
    return t


def _is_iso_date(text):
    """helpers/extensions.php#IsIsoDate."""
    d = sqltime.parse(text)
    return d is not None and d.strftime("%Y-%m-%d") == text


def _is_iso_datetime(text):
    """helpers/extensions.php#IsIsoDateTime."""
    d = sqltime.parse(text)
    return d is not None and d.strftime("%Y-%m-%d %H:%M:%S") == text


def user_display_name(user):
    """GetUserDisplayName: 'first last', or the one that is set, or the username (PHP empty(): '' and '0' count as unset).

    Basis: helpers/extensions.php#GetUserDisplayName.
    """
    first, last = user.get("first_name"), user.get("last_name")
    if phpsem.php_empty(first) and not phpsem.php_empty(last):
        return last
    if phpsem.php_empty(last) and not phpsem.php_empty(first):
        return first
    if not phpsem.php_empty(last) and not phpsem.php_empty(first):
        return "%s %s" % (first, last)
    return user.get("username")


def next_assignment(chore, users, chores_log, rng=_random):
    """ChoresService::CalculateNextExecutionAssignment: the user id for next_execution_assigned_to_user_id.

    The last executor is done_by_user_id of the first not-undone execution (by id) at the latest
    tracked_time. Assigned users are the users (in id order) whose id is loosely equal (PHP 7
    in_array) to an item of assignment_config split at ','.
      random                -> the only assigned user, else a random assigned user other than the
                               last executor; with no assigned user the app loops forever
                               (RuntimeError here; the request dies and nothing is written)
      in-alphabetical-order -> the user after the last executor in display-name byte order,
                               else the first; None when nobody is assigned
      who-least-did-first   -> the user of view chores_execution_users_statistics with the fewest
                               not-undone executions (users matched by ',config,' LIKE '%,id,%');
                               ties go to the lowest user id here (SQLite does not fix the order)
      other                 -> None
    Basis: services/ChoresService.php#CalculateNextExecutionAssignment; migrations/0083.sql.
    """
    logs = sorted(_valid_logs(chore.get("id"), chores_log), key=lambda l: _n(l.get("id")) or 0)
    last_time = sqltime.max_text(l.get("tracked_time") for l in logs)
    last_row = next((l for l in logs if l.get("tracked_time") is not None and str(l.get("tracked_time")) == last_time), None)
    last_by = last_row.get("done_by_user_id") if last_row else None
    users_sorted = sorted(users, key=lambda u: _n(u.get("id")) or 0)
    config_items = ("" if chore.get("assignment_config") is None else str(chore.get("assignment_config"))).split(",")
    assigned = [u for u in users_sorted if any(phpsem.php_loose_eq(u.get("id"), item) for item in config_items)]
    at = chore.get("assignment_type")
    if at == "random":
        if len(assigned) == 1:
            return assigned[0].get("id")
        candidates = [u for u in assigned if not phpsem.php_loose_eq(u.get("id"), last_by)]
        if not candidates:
            raise RuntimeError("random assignment without a possible user never finishes")
        return rng.choice(candidates).get("id")
    if at == "in-alphabetical-order":
        ordered = sorted(assigned, key=lambda u: str(user_display_name(u)).encode("utf-8"))
        nxt = None
        matched = False
        for u in ordered:
            if matched:
                nxt = u.get("id")
                break
            if phpsem.php_loose_eq(u.get("id"), last_by):
                matched = True
        if nxt is None and ordered:
            nxt = ordered[0].get("id")
        return nxt
    if at == "who-least-did-first":
        cfg = "," + ("" if chore.get("assignment_config") is None else str(chore.get("assignment_config"))) + ","
        stats = []
        for u in users_sorted:
            if phpsem.sql_like(cfg, "%," + str(u.get("id")) + ",%"):
                count = sum(1 for l in logs if phpsem.php_loose_eq(l.get("done_by_user_id"), u.get("id")))
                stats.append((count, _n(u.get("id")) or 0, u.get("id")))
        if not stats:
            return None
        stats.sort()
        return stats[0][2]
    return None


def battery_next_charge_time(battery, battery_charge_cycles):
    """View batteries_current.next_estimated_charge_time.

    '2999-12-31 23:59:59' when charge_interval_days = 0; else the latest tracked_time of ALL the
    battery's charge cycles (undone ones included) + charge_interval_days days; None without cycles.
    Basis: migrations/0033.sql (batteries_current).
    """
    if _n(battery.get("charge_interval_days")) == 0:
        return sqltime.NEVER
    cycles = [c for c in battery_charge_cycles if phpsem.php_loose_eq(c.get("battery_id"), battery.get("id"))]
    last = sqltime.max_text(c.get("tracked_time") for c in cycles)
    if last is None:
        return None
    return sqltime.fmt(sqltime.add_days(sqltime.parse(last), _n(battery.get("charge_interval_days"))))


def battery_last_charged(battery_id, battery_charge_cycles):
    """GetBatteryDetails' last_charged and charge_cycles_count: over not-undone cycles only.

    Basis: services/BatteriesService.php#GetBatteryDetails.
    """
    cycles = [c for c in battery_charge_cycles if phpsem.php_loose_eq(c.get("battery_id"), battery_id) and _n(c.get("undone")) == 0]
    return sqltime.max_text(c.get("tracked_time") for c in cycles), len(cycles)


def battery_track_time(given_time, now):
    """tracked_time of a charge cycle: the given 'YYYY-MM-DD HH:MM:SS', else now.

    Basis: controllers/BatteriesApiController.php#TrackChargeCycle.
    """
    if isinstance(given_time, str) and _is_iso_datetime(given_time):
        return given_time
    return now.strftime("%Y-%m-%d %H:%M:%S")


def task_done_time(given_time, now):
    """done_timestamp of a completed task: the given 'YYYY-MM-DD HH:MM:SS', else now.

    Basis: controllers/TasksApiController.php#MarkTaskAsCompleted.
    """
    return battery_track_time(given_time, now)
