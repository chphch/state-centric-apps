"""Chore scheduling and assignment of Grocy v4.2.0.

Rows are dicts with the column names of grocy.chores, grocy.chores_log and
the users (``id``, ``username``, ``first_name``, ``last_name``), in stored
form: moments as ``YYYY-MM-DD HH:MM:SS`` text in server local time.
Standard library only.
"""

import random as _random
from datetime import datetime, timedelta

FMT = "%Y-%m-%d %H:%M:%S"
WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]


def _parse(moment: str) -> datetime:
    return datetime.strptime(moment[:19], FMT) if len(moment) >= 19 else datetime.strptime(moment[:10], "%Y-%m-%d")


def _fmt(dt: datetime) -> str:
    return dt.strftime(FMT)


def _add_months(dt: datetime, months: int) -> datetime:
    """SQLite '+N months': shift the month, then let an overflowing day run
    into the next month (2023-01-31 +1 month = 2023-03-03)."""
    total = dt.year * 12 + (dt.month - 1) + months
    y, m = divmod(total, 12)
    first = dt.replace(year=y, month=m + 1, day=1)
    return first + timedelta(days=dt.day - 1)


def _from_ymd(y: int, m: int, d: int, rest: str) -> datetime:
    """SQLite normalises an out-of-range day (e.g. 2023-02-29) forward."""
    base = datetime(y, m, 1)
    t = datetime.strptime(rest, "%H:%M:%S") if rest else datetime(1900, 1, 1)
    return base + timedelta(days=d - 1, hours=t.hour, minutes=t.minute, seconds=t.second)


def _not_undone(log_rows, chore_id):
    return [r for r in log_rows if r["chore_id"] == chore_id and int(r.get("undone") or 0) == 0]


def average_frequency_hours(log_rows, chore_id):
    """Average hours between consecutive not-undone executions (skipped ones
    included), or None when there are fewer than two.

    Basis: ``app/migrations/0167.sql#chores_execution_timeline`` (each gap
    truncated to whole hours with ``CAST(... AS INT)``) and
    ``#chores_execution_average_frequency`` (``AVG``).
    """
    rows = sorted(r["tracked_time"] for r in _not_undone(log_rows, chore_id) if r.get("tracked_time"))
    gaps = []
    for t in rows:
        before = [x for x in rows if x < t]
        if before:
            gaps.append(int((_parse(t) - _parse(max(before))).total_seconds() / 3600.0))
    return sum(gaps) / len(gaps) if gaps else None


def next_estimated_execution_time(chore, log_rows, now: str):
    """Next due time of a chore (``YYYY-MM-DD HH:MM:SS``) or None.

    Basis: ``app/migrations/0185.sql#chores_current`` (only active chores):
    ``rescheduled_date`` when set; else ``start_date`` when never executed
    (not for ``manually``); else from the last not-undone execution L:
    manually -> None; hourly L + n h; daily -> the date of L + n days at the
    time of ``start_date``; weekly -> the earliest of, for each weekday named
    in ``period_config``, the next such weekday on or after (last execution
    *including undone ones*) + 1 day + (n - 1) weeks; monthly -> day
    ``period_days`` of the month n months after L's (00:00:00); yearly -> the
    year of L + n years with ``start_date``'s month and day and L's time;
    adaptive -> L + average gap hours. Then with ``rollover`` and a past due
    time: today at that time (23:59:59 for date-only chores); else date-only
    chores are due at 23:59:59 of the due day.
    """
    if int(chore.get("active") or 0) != 1:
        return None
    rows = _not_undone(log_rows, chore["id"])
    last = max((r["tracked_time"] for r in rows if r.get("tracked_time")), default=None)
    n = int(chore.get("period_interval") or 1)
    ptype = chore.get("period_type")
    start = chore.get("start_date")
    if chore.get("rescheduled_date"):
        nxt = chore["rescheduled_date"]
    elif last is None and ptype != "manually":
        nxt = start
    elif ptype == "manually" or last is None:
        nxt = None
    elif ptype == "hourly":
        nxt = _fmt(_parse(last) + timedelta(hours=n))
    elif ptype == "daily":
        d = _parse(last) + timedelta(days=n)
        nxt = _fmt(_parse(d.strftime("%Y-%m-%d") + " " + (start or "")[-8:])) if start else None
    elif ptype == "weekly":
        all_rows = [r for r in log_rows if r["chore_id"] == chore["id"] and r.get("tracked_time")]
        base = max(r["tracked_time"] for r in all_rows) if all_rows else None
        config = chore.get("period_config") or ""
        candidates = []
        if base is not None:
            b = _parse(base) + timedelta(days=1) + timedelta(days=(n - 1) * 7)
            for idx, name in enumerate(WEEKDAYS):
                if name in config:
                    # SQLite 'weekday N': forward to the next day with weekday N (Sunday = 0), same day if already N
                    cur = (b.weekday() + 1) % 7
                    candidates.append(_fmt(b + timedelta(days=(idx - cur) % 7)))
        nxt = min(candidates) if candidates else None
    elif ptype == "monthly":
        start_of_month = _parse(last).replace(day=1, hour=0, minute=0, second=0)
        d = _add_months(start_of_month, n) + timedelta(days=int(chore.get("period_days") or 0) - 1)
        nxt = _fmt(d)
    elif ptype == "yearly":
        moved = _parse(last)
        moved = _from_ymd(moved.year + n, moved.month, moved.day, moved.strftime("%H:%M:%S"))
        if start:
            nxt = _fmt(_from_ymd(moved.year, int(start[5:7]), int(start[8:10]), moved.strftime("%H:%M:%S")))
        else:
            nxt = None
    elif ptype == "adaptive":
        hours = average_frequency_hours(log_rows, chore["id"]) or 0
        nxt = _fmt(_parse(last) + timedelta(hours=hours))
    else:
        nxt = None

    date_only = int(chore.get("track_date_only") or 0) == 1
    if nxt is not None and int(chore.get("rollover") or 0) == 1 and now > nxt:
        today = now[:10]
        return today + " 23:59:59" if date_only else today + " " + nxt[11:19]
    if nxt is None:
        return None
    return nxt[:10] + " 23:59:59" if date_only else nxt


def display_name(user) -> str:
    """Display name: "first last", the one that is set, else the username.

    Basis: ``app/migrations/0125.sql#users_dto``.
    """
    first = user.get("first_name") or ""
    last = user.get("last_name") or ""
    if first == "" and last != "":
        return last
    if last == "" and first != "":
        return first
    if last != "" and first != "":
        return first + " " + last
    return user["username"]


def next_assignee(chore, users, log_rows, rng=None):
    """User id written to ``next_execution_assigned_to_user_id``.

    Basis: ``app/services/ChoresService.php#CalculateNextExecutionAssignment``:
    the rescheduled assignee when set; else among the existing users whose
    id is in ``assignment_config`` (comma-separated): ``random`` -> a random
    one (the only one when there is one; an empty set fails as in PHP);
    ``in-alphabetical-order`` -> the one after the last executor (the
    executor of the latest not-undone execution, newest added first on equal
    times) when sorted by display name, else the first; ``who-least-did-first``
    -> the one with the fewest not-undone executions of this chore (ties:
    lowest user id); any other type -> None. ``users`` are in id order.
    """
    if chore.get("rescheduled_next_execution_assigned_to_user_id") not in (None, "", 0):
        return chore["rescheduled_next_execution_assigned_to_user_id"]
    rows = _not_undone(log_rows, chore["id"])
    last_time = max((r["tracked_time"] for r in rows if r.get("tracked_time")), default=None)
    last_rows = sorted((r for r in rows if r.get("tracked_time") == last_time), key=lambda r: r.get("row_created_timestamp") or "", reverse=True)
    last_done_by = last_rows[0].get("done_by_user_id") if last_rows else None
    config = [x for x in (chore.get("assignment_config") or "").split(",") if x != ""]
    assigned = [u for u in users if str(u["id"]) in config] if chore.get("assignment_config") else []
    atype = chore.get("assignment_type")
    if atype == "random":
        if len(assigned) == 1:
            return assigned[0]["id"]
        if not assigned:
            raise ValueError("array_rand(): Argument #1 ($array) cannot be empty")
        return (rng or _random).choice(assigned)["id"]
    if atype == "in-alphabetical-order":
        ordered = sorted(assigned, key=lambda u: display_name(u).encode("utf-8"))
        nxt = None
        match = False
        for u in ordered:
            if match:
                nxt = u["id"]
                break
            if u["id"] == last_done_by:
                match = True
        if nxt is None:
            nxt = ordered[0]["id"] if ordered else None
        return nxt
    if atype == "who-least-did-first":
        resolved = [u for u in users if ("," + (chore.get("assignment_config") or "") + ",").find("," + str(u["id"]) + ",") >= 0]
        if not resolved:
            return None
        counts = [(sum(1 for r in rows if r.get("done_by_user_id") == u["id"]), u["id"]) for u in resolved]
        return min(counts)[1]
    return None
