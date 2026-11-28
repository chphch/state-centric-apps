"""Bill (subscription) schedule of Firefly III v6.7.9. Dates 'YYYY-MM-DD'."""

from __future__ import annotations

import calendar
import datetime as _dt
from typing import List, Optional

from firefly_periods import add_period, diff_in_periods

__all__ = ["bill_pay_dates", "bill_needs_warning", "bill_is_overdue", "BILL_REMINDER_PERIODS"]

# config/firefly.php#bill_reminder_periods
BILL_REMINDER_PERIODS = (90, 30, 14, 7, 0)


def _d(value: str) -> _dt.date:
    return _dt.date.fromisoformat(str(value)[:10])


def _days_until_eom(day: _dt.date) -> int:
    return calendar.monthrange(day.year, day.month)[1] - day.day


def bill_pay_dates(earliest: str, latest: str, bill_start: str, period: str, skip: int,
                   last_paid: Optional[str]) -> List[str]:
    """Dates a bill expects to be paid between earliest and latest.

    Basis: app/Support/Models/BillDateCalculator.php#getPayDates/nextDateMatch: loop from earliest - 1 day;
    next match = bill start when before it, else bill start + n periods (n from diffInPeriods, bumped by
    one when equal to the previous n); a match after latest ends the loop (but is kept when nothing was
    found yet); a match >= earliest and after last_paid is kept; month-end correction when the bill
    starts within 4 days of a month end; at most 32 iterations.
    """
    start = _d(earliest)
    end = _d(latest)
    bill = _d(bill_start)
    paid = _d(last_paid) if last_paid else None
    days_eom = _days_until_eom(bill)
    found: List[_dt.date] = []
    current = start - _dt.timedelta(days=1)
    previous_steps = 0
    loop = 0
    while current <= end:
        if current < bill:
            match = bill
        else:
            steps = diff_in_periods(period, int(skip), current.isoformat(), bill.isoformat())
            if steps == previous_steps:
                steps += 1
            previous_steps = steps
            match = bill
            if steps > 0:
                match = _d(add_period(bill.isoformat(), period, steps - 1))
        if match > end:
            if found:
                break
            found.append(match)
            continue
        if match >= start and (paid is None or match > paid):
            found.append(match)
        if days_eom < 4:
            diff = days_eom - _days_until_eom(match)
            if diff > 0:
                match -= _dt.timedelta(days=1)
        current = match + _dt.timedelta(days=1)
        loop += 1
        if loop > 31:
            break
    return [d.isoformat() for d in found]


def bill_needs_warning(today: str, field_date: Optional[str]) -> Optional[int]:
    """Days until end_date/extension_date when a warning is sent, else None.

    Basis: app/Jobs/WarnAboutBills.php#needsWarning/getDiff: diffInDays(today, date) (absolute, whole
    days) in config bill_reminder_periods. Only for active bills with one of the dates set.
    """
    if not field_date:
        return None
    diff = abs((_d(field_date) - _d(today)).days)
    return diff if diff in BILL_REMINDER_PERIODS else None


def bill_is_overdue(pay_dates: List[str], paid_dates: List[str], today: str) -> bool:
    """Basis: app/Jobs/WarnAboutBills.php#needsOverdueAlert: more pay dates than paid dates in the current
    period and the first pay date at least 6 days before today."""
    if len(pay_dates) - len(paid_dates) == 0 or len(pay_dates) == 0:
        return False
    return (_d(today) - _d(pay_dates[0])).days >= 6
