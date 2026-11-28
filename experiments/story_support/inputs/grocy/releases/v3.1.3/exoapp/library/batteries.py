"""Batteries of Grocy v3.1.3: next charge time and charge cycle tracking.

Mirrors services/BatteriesService.php and the view batteries_current
(migrations/0124.sql).
"""

from __future__ import annotations

import datetime as _dt

try:
    from .state import GrocyError, rows, insert, delete_where, by_id, num, truthy, loose_eq, text_max, now_text
    from .chores import parse_sqlite_time
except ImportError:
    from state import GrocyError, rows, insert, delete_where, by_id, num, truthy, loose_eq, text_max, now_text
    from chores import parse_sqlite_time

NEVER = "2999-12-31 23:59:59"


def next_estimated_charge_time(state, battery):
    """When a battery is next due for charging (text or None).

    Basis: migrations/0124.sql#batteries_current — charge_interval_days 0 →
    2999-12-31 23:59:59; else the newest charge cycle (undone ones included,
    Q-2) + interval days; None without cycles.
    """
    if int(num(battery.get("charge_interval_days"))) == 0:
        return NEVER
    last = parse_sqlite_time(text_max(c.get("tracked_time") for c in rows(state, "battery_charge_cycles")
                                      if loose_eq(c.get("battery_id"), battery["id"])))
    if last is None:
        return None
    return (last + _dt.timedelta(days=int(num(battery["charge_interval_days"])))).strftime("%Y-%m-%d %H:%M:%S")


def batteries_current(state) -> list:
    """Active batteries with last and next charge time (batteries_current).

    Basis: migrations/0124.sql#batteries_current (last_tracked_time counts undone cycles too).
    """
    out = []
    for b in rows(state, "batteries"):
        if not truthy(b.get("active")):
            continue
        last = text_max(c.get("tracked_time") for c in rows(state, "battery_charge_cycles")
                        if loose_eq(c.get("battery_id"), b["id"]))
        out.append({"id": b["id"], "battery_id": b["id"], "last_tracked_time": last,
                    "next_estimated_charge_time": next_estimated_charge_time(state, b)})
    return out


def track_charge_cycle(state, battery_id, tracked_time, *, now=None) -> int:
    """Add a charge cycle; return its id (battery_charge_cycles.C1).

    Basis: services/BatteriesService.php#TrackChargeCycle; the API passes a
    valid `YYYY-MM-DD HH:MM:SS` or now (BatteriesApiController.php#TrackChargeCycle).
    """
    if by_id(state, "batteries", battery_id) is None:
        raise GrocyError("Battery does not exist")
    return insert(state, "battery_charge_cycles", {"battery_id": battery_id, "tracked_time": tracked_time}, now)["id"]


def undo_charge_cycle(state, charge_cycle_id, *, now) -> None:
    """Mark a charge cycle undone (battery_charge_cycles.C2). Basis: BatteriesService.php#UndoChargeCycle."""
    row = next((c for c in rows(state, "battery_charge_cycles") if loose_eq(c["id"], charge_cycle_id)
                and not truthy(c.get("undone"))), None)
    if row is None:
        raise GrocyError("Charge cycle does not exist or was already undone")
    row.update({"undone": 1, "undone_timestamp": now_text(now)})


def delete_battery(state, battery_id) -> None:
    """Delete a battery and its cycles (batteries.C2). Basis: migrations/0124.sql#cascade_battery_removal."""
    delete_where(state, "batteries", lambda b: loose_eq(b["id"], battery_id))
    delete_where(state, "battery_charge_cycles", lambda c: loose_eq(c.get("battery_id"), battery_id))
