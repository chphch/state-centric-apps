"""Battery charge schedule of Grocy v4.2.0.

Rows are dicts with the column names of grocy.batteries and
grocy.battery_charge_cycles in stored form. Standard library only.
"""

from datetime import datetime, timedelta

FMT = "%Y-%m-%d %H:%M:%S"


def next_estimated_charge_time(battery, cycles):
    """Next charge time ``YYYY-MM-DD HH:MM:SS`` of an active battery.

    Basis: ``app/migrations/0172.sql#batteries_current``: inactive batteries
    have no row (None); ``charge_interval_days`` 0 gives
    ``2999-12-31 23:59:59``; otherwise the latest not-undone ``tracked_time``
    plus that many days, None when never charged.
    """
    if int(battery.get("active") or 0) != 1:
        return None
    days = int(battery.get("charge_interval_days") or 0)
    if days == 0:
        return "2999-12-31 23:59:59"
    times = [c["tracked_time"] for c in cycles
             if c["battery_id"] == battery["id"] and int(c.get("undone") or 0) == 0 and c.get("tracked_time")]
    if not times:
        return None
    last = max(times)
    dt = datetime.strptime(last[:19], FMT) if len(last) >= 19 else datetime.strptime(last[:10], "%Y-%m-%d")
    return (dt + timedelta(days=days)).strftime(FMT)
