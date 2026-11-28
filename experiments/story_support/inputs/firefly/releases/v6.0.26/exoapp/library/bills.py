"""Bill (subscription) date logic of Firefly III v6.0.26.

Dates are ``'YYYY-MM-DD'`` text. Standard library only.
"""

import datetime as _dt

from periods import add_period

REMINDER_PERIODS = [90, 30, 14, 7, 0]  # config/firefly.php#bill_reminder_periods


def next_date_match(bill_date: str, repeat_freq: str, skip: int, date: str) -> str:
    """First expected date of the bill on or after ``date``: step from the bill's date with ``add_period``.

    Basis: ``app/Repositories/Bill/BillRepository.php#nextDateMatch``.
    """
    start = bill_date[:10]
    target = date[:10]
    guard = 0
    while start < target and guard < 100000:
        nxt = add_period(start, repeat_freq, skip)
        if nxt == start:  # unknown frequency: the app would loop; stop here
            break
        start = nxt
        guard += 1
    return start


def pay_dates_in_range(bill_date: str, repeat_freq: str, skip: int, start: str, end: str) -> list:
    """Expected pay dates between start and end, as ``BillRepository::getPayDatesInRange``.

    Basis: ``app/Repositories/Bill/BillRepository.php#getPayDatesInRange``.
    """
    out = []
    current = start[:10]
    end = end[:10]
    while current <= end:
        nxt = next_date_match(bill_date, repeat_freq, skip, current)
        if nxt > end:
            break
        out.append(nxt)
        current = (_dt.date.fromisoformat(nxt) + _dt.timedelta(days=1)).isoformat()
    return out


def bill_warnings_due(bill: dict, today: str) -> list:
    """Warnings the bill-warning cron sends for one bill on ``today``.

    Only active bills with an ``end_date`` or ``extension_date``; for each of those
    fields the signed day difference from today to the date is computed and a
    warning ``(field, diff)`` is due when it is 90, 30, 14, 7 or 0.
    Basis: ``app/Jobs/WarnAboutBills.php#handle``; ``#hasDateFields``; ``#needsWarning``; ``#getDiff``.
    """
    if not bill.get("active"):
        return []
    out = []
    t = _dt.date.fromisoformat(today[:10])
    for field in ("end_date", "extension_date"):
        value = bill.get(field)
        if not value:
            continue
        diff = (_dt.date.fromisoformat(str(value)[:10]) - t).days
        if diff in REMINDER_PERIODS:
            out.append((field, diff))
    return out
