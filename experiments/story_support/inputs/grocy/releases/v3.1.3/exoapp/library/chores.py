"""Chores of Grocy v3.1.3: due times, assignment and tracking.

Mirrors services/ChoresService.php and the views chores_current
(migrations/0154.sql), chores_assigned_users_resolved (0124) and
chores_execution_users_statistics (0083), using SQLite's DATETIME
arithmetic.
"""

from __future__ import annotations

import datetime as _dt
import random as _random

try:
    from .state import GrocyError, rows, insert, delete_where, by_id, num, truthy, loose_eq, php_empty, text_max, now_text
    from . import stock
    from .auth import display_name
except ImportError:
    from state import GrocyError, rows, insert, delete_where, by_id, num, truthy, loose_eq, php_empty, text_max, now_text
    import stock
    from auth import display_name

NEVER = "2999-12-31 23:59:59"
WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]  # SQLite weekday 0..6


def _sid(v):
    return None if v is None else str(v)


def parse_sqlite_time(text):
    """Parse a stored time the way SQLite DATETIME() reads it; None when not a time."""
    if text is None:
        return None
    s = str(text).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(s[:19] if fmt.endswith("%S") else s, fmt)
        except ValueError:
            continue
    return None


def _fmt(t):
    return None if t is None else t.strftime("%Y-%m-%d %H:%M:%S")


def _days_in_month(year, month):
    nxt = _dt.date(year + (month == 12), month % 12 + 1, 1)
    return (nxt - _dt.timedelta(days=1)).day


def add_months_sqlite(t, months):
    """SQLite '+N months': keep the day number and let an overflow run into the next month."""
    y, m = divmod(t.month - 1 + int(months), 12)
    year, month = t.year + y, m + 1
    last = _days_in_month(year, month)
    base = t.replace(year=year, month=month, day=min(t.day, last))
    return base + _dt.timedelta(days=max(0, t.day - last))


def add_years_sqlite(t, years):
    """SQLite '+N years' (Feb 29 into a common year becomes Mar 1)."""
    return add_months_sqlite(t, 12 * int(years))


def _weekday_mod(t, n):
    """SQLite 'weekday N': move forward (0–6 days) to weekday N (0 = Sunday)."""
    cur = (t.weekday() + 1) % 7
    return t + _dt.timedelta(days=(n - cur) % 7)


def _raw_next(state, chore, now):
    logs = [l for l in rows(state, "chores_log") if _sid(l.get("chore_id")) == _sid(chore["id"])]
    done = [l for l in logs if not truthy(l.get("undone"))]
    last = text_max(l.get("tracked_time") for l in done)
    last_t = parse_sqlite_time(last)
    base = last_t or now.replace(microsecond=0)
    ptype = chore.get("period_type")
    interval = int(num(chore.get("period_interval"), 1))
    if ptype == "manually":
        return last, NEVER
    no_days = chore.get("period_days") in (None, "")   # '+' || NULL is a NULL modifier → NULL
    if ptype == "dynamic-regular":
        if last_t is None or no_days:
            return last, None
        return last, _fmt(last_t + _dt.timedelta(days=int(num(chore.get("period_days")))))
    if ptype == "daily":
        return last, _fmt(base + _dt.timedelta(days=interval))
    if ptype == "weekly":
        newest_any = text_max(l.get("tracked_time") for l in logs)   # includes undone rows (Q-3)
        start = parse_sqlite_time(newest_any) or now.replace(microsecond=0)
        start = start + _dt.timedelta(days=1) + _dt.timedelta(days=(interval - 1) * 7)
        config = chore.get("period_config")
        cands = [_fmt(_weekday_mod(start, i)) for i, d in enumerate(WEEKDAYS)
                 if config is not None and d in str(config)]
        return last, (min(cands) if cands else None)
    if ptype == "monthly":
        if no_days:
            return last, None
        t = add_months_sqlite(base, interval)
        t = t.replace(day=1, hour=0, minute=0, second=0)
        return last, _fmt(t + _dt.timedelta(days=int(num(chore.get("period_days"))) - 1))
    if ptype == "yearly":
        return last, _fmt(add_years_sqlite(base, interval))
    return last, None


def next_estimated_execution_time(state, chore, now):
    """When a chore is next due, as chores_current computes it (text or None).

    Basis: migrations/0154.sql#chores_current — from the newest not-undone
    execution (or now): manually → 2999-12-31 23:59:59; dynamic-regular →
    + period_days days (None without executions); daily → + interval days;
    weekly → the earliest selected weekday on or after newest execution
    (including undone ones, Q-3) + 1 day + (interval − 1) weeks; monthly →
    + interval months, start of month, + (period_days − 1) days; yearly →
    + interval years. With rollover and now after the due time: today at the
    due time (23:59:59 for date-only chores); else date-only chores are due
    at 23:59:59 of their due day.
    """
    _last, nxt = _raw_next(state, chore, now)
    now_t = now.strftime("%Y-%m-%d %H:%M:%S")
    date_only = int(num(chore.get("track_date_only"))) == 1
    if truthy(chore.get("rollover")) and nxt is not None and now_t > nxt:
        if date_only:
            return now.strftime("%Y-%m-%d") + " 23:59:59"
        return now.strftime("%Y-%m-%d") + " " + nxt[11:19]
    if date_only:
        return None if nxt is None else nxt[:10] + " 23:59:59"
    return nxt


def chores_current(state, now) -> list:
    """Active chores with last and next execution and next assignee (chores_current + GetCurrent).

    Basis: migrations/0154.sql#chores_current; services/ChoresService.php#GetCurrent.
    """
    out = []
    for c in rows(state, "chores"):
        if not truthy(c.get("active")):
            continue
        last, _ = _raw_next(state, c, now)
        assignee = c.get("next_execution_assigned_to_user_id")
        out.append({"id": c["id"], "chore_id": c["id"], "chore_name": c.get("name"), "last_tracked_time": last,
                    "next_estimated_execution_time": next_estimated_execution_time(state, c, now),
                    "track_date_only": c.get("track_date_only"),
                    "next_execution_assigned_to_user_id": assignee,
                    "next_execution_assigned_user": None if php_empty(assignee) else by_id(state, "users", assignee)})
    return out


def assigned_user_ids(chore) -> list:
    """User ids listed in assignment_config (comma separated). Basis: ChoresService.php line 43."""
    cfg = chore.get("assignment_config")
    return [] if cfg is None else [p for p in str(cfg).split(",")]


def execution_users_statistics(state, chore_id) -> list:
    """Assigned users of an active chore with their count of not-undone executions.

    Basis: migrations/0124.sql#chores_assigned_users_resolved (users whose id
    appears in ',' || assignment_config || ',') and
    migrations/0083.sql#chores_execution_users_statistics.
    """
    c = by_id(state, "chores", chore_id)
    if c is None or not truthy(c.get("active")):
        return []
    cfg = "," + str(c.get("assignment_config") or "") + ","
    out = []
    for u in rows(state, "users"):
        if ("," + str(u["id"]) + ",") in cfg:
            n = sum(1 for l in rows(state, "chores_log") if loose_eq(l.get("chore_id"), chore_id)
                    and loose_eq(l.get("done_by_user_id"), u["id"]) and not truthy(l.get("undone")))
            out.append({"chore_id": c["id"], "user_id": u["id"], "execution_count": n})
    return out


def calculate_next_execution_assignment(state, chore_id, rng=None) -> None:
    """Set the chore's next_execution_assigned_to_user_id (chores.C3).

    Basis: services/ChoresService.php#CalculateNextExecutionAssignment —
    random: one assigned user at random (PHP array_rand fails on none);
    in-alphabetical-order: the assigned user after the last executor by
    display name (strcmp), else the first; who-least-did-first: the user
    with the fewest executions (first on ties); otherwise NULL.
    """
    chore = by_id(state, "chores", chore_id)
    if chore is None:
        raise GrocyError("Chore does not exist")
    done = [l for l in rows(state, "chores_log") if loose_eq(l.get("chore_id"), chore_id) and not truthy(l.get("undone"))]
    last_time = text_max(l.get("tracked_time") for l in done)
    last_rows = sorted((l for l in done if str(l.get("tracked_time")) == last_time),
                       key=lambda l: str(l.get("row_created_timestamp") or ""), reverse=True)
    last_by = last_rows[0].get("done_by_user_id") if last_rows else None
    ids = assigned_user_ids(chore)
    assigned = [u for u in rows(state, "users") if any(loose_eq(u["id"], i) for i in ids)]
    nxt = None
    atype = chore.get("assignment_type")
    if atype == "random":
        if not assigned:
            raise GrocyError("array_rand(): Argument #1 ($array) cannot be empty")
        nxt = assigned[0]["id"] if len(assigned) == 1 else (rng or _random).choice(assigned)["id"]
    elif atype == "in-alphabetical-order":
        ordered = sorted(assigned, key=lambda u: display_name(u).encode("utf-8"))
        match = False
        for u in ordered:
            if match:
                nxt = u["id"]
                break
            if loose_eq(u["id"], last_by) and last_by is not None:
                match = True
        if nxt is None:
            nxt = ordered[0]["id"] if ordered else None
    elif atype == "who-least-did-first":
        stats = execution_users_statistics(state, chore_id)
        if stats:
            nxt = sorted(stats, key=lambda s: s["execution_count"])[0]["user_id"]
    chore["next_execution_assigned_to_user_id"] = nxt


def track_chore(state, chore_id, tracked_time, done_by=None, *, user_id, today, now, rng=None) -> int:
    """Track an execution of a chore; return the new chores_log id (chores_log.C1).

    Basis: services/ChoresService.php#TrackChore. The API passes a valid
    `YYYY-MM-DD HH:MM:SS` or `YYYY-MM-DD` tracked_time or now, and the
    writer as done_by by default (ChoresApiController.php#TrackChoreExecution).
    """
    chore = by_id(state, "chores", chore_id)
    if chore is None:
        raise GrocyError("Chore does not exist")
    done_by = user_id if done_by is None else done_by
    if by_id(state, "users", done_by) is None:
        raise GrocyError("User does not exist")
    if int(num(chore.get("track_date_only"))) == 1:
        tracked_time = str(tracked_time)[:10] + " 00:00:00"
    row = insert(state, "chores_log", {"chore_id": chore_id, "tracked_time": tracked_time,
                                       "done_by_user_id": done_by}, now)
    calculate_next_execution_assignment(state, chore_id, rng)
    if int(num(chore.get("consume_product_on_execution"))) == 1 and not php_empty(chore.get("product_id")):
        stock.consume_product(state, chore["product_id"], num(chore.get("product_amount")), False, stock.CONSUME,
                              user_id=user_id, today=today, now=now)
    return row["id"]


def undo_chore_execution(state, execution_id, *, now) -> None:
    """Mark an execution undone (chores_log.C2). Basis: ChoresService.php#UndoChoreExecution."""
    row = next((l for l in rows(state, "chores_log") if loose_eq(l["id"], execution_id)
                and not truthy(l.get("undone"))), None)
    if row is None:
        raise GrocyError("Execution does not exist or was already undone")
    row.update({"undone": 1, "undone_timestamp": now_text(now)})


def delete_chore(state, chore_id) -> None:
    """Delete a chore and its executions (chores.C2). Basis: migrations/0124.sql#cascade_chore_removal."""
    delete_where(state, "chores", lambda c: loose_eq(c["id"], chore_id))
    delete_where(state, "chores_log", lambda l: loose_eq(l.get("chore_id"), chore_id))


def merge_chores(state, chore_id_to_keep, chore_id_to_remove) -> None:
    """Move one chore's executions to another and delete it (chores.C4).

    Basis: services/ChoresService.php#MergeChores.
    """
    if by_id(state, "chores", chore_id_to_keep) is None:
        raise GrocyError("$choreIdToKeep does not exist or is inactive")
    if by_id(state, "chores", chore_id_to_remove) is None:
        raise GrocyError("$choreIdToRemove does not exist or is inactive")
    if loose_eq(chore_id_to_keep, chore_id_to_remove):
        raise GrocyError("$choreIdToKeep cannot equal $choreIdToRemove")
    for l in rows(state, "chores_log"):
        if loose_eq(l.get("chore_id"), chore_id_to_remove):
            l["chore_id"] = int(chore_id_to_keep)
    delete_chore(state, chore_id_to_remove)
