"""Period arithmetic of Firefly III v6.7.9 (app/Support/Navigation.php, app/Support/Calendar/*).

Dates are passed as 'YYYY-MM-DD' or as the stored 'YYYY-MM-DD HH:MM:SS' text (only the date
part is read) and returned as 'YYYY-MM-DD'; a day column stores the day at 00:00:00 (the app
compares and stores these dates without a time of day, see
app/Repositories/Budget/BudgetLimitRepository.php#store and
app/Repositories/Budget/AvailableBudgetRepository.php#find).

Two kinds of month arithmetic exist in the app and both are reproduced:
- "no overflow" (Carbon addMonthsNoOverflow): Jan 31 + 1 month = Feb 28/29;
  used by addPeriod (app/Support/Calendar/Periodicity/Monthly.php#nextDate).
- "overflow" (Carbon addMonths / subMonths default): Jan 31 + 1 month = Mar 3/2;
  used by endOfPeriod and subtractPeriod (app/Support/Navigation.php).
"""

from __future__ import annotations

import calendar
import datetime as _dt

__all__ = [
    "add_period",
    "start_of_period",
    "end_of_period",
    "subtract_period",
    "diff_in_periods",
    "correct_view_range",
    "PeriodError",
]


class PeriodError(ValueError):
    """Raised where the app throws FireflyException for an unsupported period."""


def _d(value: str) -> _dt.date:
    return _dt.date.fromisoformat(str(value)[:10])


def _days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def _add_months_no_overflow(day: _dt.date, months: int) -> _dt.date:
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    return _dt.date(year, month, min(day.day, _days_in_month(year, month)))


def _add_months_overflow(day: _dt.date, months: int) -> _dt.date:
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    first = _dt.date(year, month, 1)
    return first + _dt.timedelta(days=day.day - 1)


def _add_years_overflow(day: _dt.date, years: int) -> _dt.date:
    return _add_months_overflow(day, 12 * years)


# Periodicity map of Navigation::addPeriod (app/Support/Navigation.php#addPeriod).
_ADD_MAP = {
    "1D": ("day", 1), "daily": ("day", 1),
    "1W": ("week", 1), "weekly": ("week", 1), "week": ("week", 1),
    "1M": ("month", 1), "month": ("month", 1), "monthly": ("month", 1),
    "3M": ("month", 3), "quarter": ("month", 3), "quarterly": ("month", 3),
    "6M": ("month", 6), "half-year": ("month", 6),
    "year": ("year", 1), "yearly": ("year", 1), "1Y": ("year", 1),
    "custom": ("month", 1),
    "last7": ("week", 1), "last30": ("month", 1), "last90": ("month", 3), "last365": ("year", 1),
    "MTD": ("month", 1), "QTD": ("month", 3), "YTD": ("year", 1),
}


def add_period(date: str, freq: str, skip: int = 0) -> str:
    """Return date moved forward by (1 + skip) periods of freq.

    Basis: app/Support/Navigation.php#addPeriod -> app/Support/Calendar/Calculator.php#nextDateByInterval
    (interval = 1 + skip) -> Periodicity classes: Daily addDays, Weekly addWeeks, Monthly
    addMonthsNoOverflow (Quarterly x3, HalfYearly x6), Yearly addYearsNoOverflow.
    An unknown freq (e.g. 'half_year') returns the date unchanged, as the app does.
    """
    day = _d(date)
    if freq not in _ADD_MAP:
        return day.isoformat()
    unit, factor = _ADD_MAP[freq]
    steps = factor * (1 + int(skip))
    if unit == "day":
        return (day + _dt.timedelta(days=steps)).isoformat()
    if unit == "week":
        return (day + _dt.timedelta(weeks=steps)).isoformat()
    if unit == "month":
        return _add_months_no_overflow(day, steps).isoformat()
    return _add_months_no_overflow(day, 12 * steps).isoformat()


def start_of_period(date: str, freq: str) -> str:
    """Return the first day of the period of freq that contains date.

    Basis: app/Support/Navigation.php#startOfPeriod. Weeks start on Monday. 'half-year'/'6M' start on
    Jan 1 or Jul 1 (Jul 1 only when month > 7, as in the code: `$date->month > 7 ? 6 : 0`).
    last7/last30/last90/last365 subtract 7/30/90/365 days. 'custom' and unknown values
    (including 'half_year') return the date unchanged.
    """
    day = _d(date)
    if freq in ("1D", "daily"):
        return day.isoformat()
    if freq in ("1W", "week", "weekly"):
        return (day - _dt.timedelta(days=day.weekday())).isoformat()
    if freq in ("month", "1M", "monthly", "MTD"):
        return day.replace(day=1).isoformat()
    if freq in ("3M", "quarter", "quarterly", "QTD"):
        return _dt.date(day.year, ((day.month - 1) // 3) * 3 + 1, 1).isoformat()
    if freq in ("year", "yearly", "1Y", "YTD"):
        return _dt.date(day.year, 1, 1).isoformat()
    if freq in ("half-year", "6M"):
        return _dt.date(day.year, 7 if day.month > 7 else 1, 1).isoformat()
    if freq in ("last7", "last30", "last90", "last365"):
        return (day - _dt.timedelta(days=int(freq[4:]))).isoformat()
    return day.isoformat()


def end_of_period(date: str, freq: str) -> str:
    """Return the last day of the period of freq that starts at date.

    Basis: app/Support/Navigation.php#endOfPeriod: daily -> same day; week/month/quarter/year ->
    add one unit (Carbon overflow semantics) then subtract one day; half-year/half_year/6M -> add 6
    months then subtract one day; last7/30/90/365 -> add 7/30/90/365 days; unknown values return
    the date. The app's time-of-day part is 23:59:59 and is not part of the stored date.
    'custom', 'MTD', 'QTD', 'YTD' depend on the session or the current day and are not handled here.
    """
    day = _d(date)
    if freq in ("1D", "daily"):
        return day.isoformat()
    if freq in ("1W", "week", "weekly"):
        return (day + _dt.timedelta(weeks=1) - _dt.timedelta(days=1)).isoformat()
    if freq in ("1M", "month", "monthly"):
        return (_add_months_overflow(day, 1) - _dt.timedelta(days=1)).isoformat()
    if freq in ("3M", "quarter", "quarterly"):
        return (_add_months_overflow(day, 3) - _dt.timedelta(days=1)).isoformat()
    if freq in ("6M", "half-year", "half_year"):
        return (_add_months_overflow(day, 6) - _dt.timedelta(days=1)).isoformat()
    if freq in ("year", "yearly", "1Y"):
        return (_add_years_overflow(day, 1) - _dt.timedelta(days=1)).isoformat()
    if freq in ("last7", "last30", "last90", "last365"):
        return (day + _dt.timedelta(days=int(freq[4:]))).isoformat()
    return day.isoformat()


def subtract_period(date: str, freq: str, count: int = 1) -> str:
    """Return date moved back by count periods.

    Basis: app/Support/Navigation.php#subtractPeriod (subDays/subWeeks/subMonths/subYears with Carbon
    overflow; quarter x3, half-year/6M x6 months; last7/30/90/365 subtract days; YTD 1 year,
    QTD 1 quarter, MTD 1 month). Any other value (including 'half_year' used by auto budgets)
    raises PeriodError, as the app throws FireflyException.
    """
    day = _d(date)
    n = int(count)
    if freq in ("1D", "daily"):
        return (day - _dt.timedelta(days=n)).isoformat()
    if freq in ("week", "1W", "weekly"):
        return (day - _dt.timedelta(weeks=n)).isoformat()
    if freq in ("month", "1M", "monthly"):
        return _add_months_overflow(day, -n).isoformat()
    if freq in ("year", "1Y", "yearly"):
        return _add_months_overflow(day, -12 * n).isoformat()
    if freq in ("quarter", "3M", "quarterly"):
        return _add_months_overflow(day, -3 * n).isoformat()
    if freq in ("half-year", "6M"):
        return _add_months_overflow(day, -6 * n).isoformat()
    if freq in ("last7", "last30", "last90", "last365"):
        return (day - _dt.timedelta(days=int(freq[4:]))).isoformat()
    if freq == "YTD":
        return _add_months_overflow(day, -12).isoformat()
    if freq == "QTD":
        return _add_months_overflow(day, -3).isoformat()
    if freq == "MTD":
        return _add_months_overflow(day, -1).isoformat()
    raise PeriodError('Cannot do subtractPeriod for $repeat_freq "%s"' % freq)


def _diff_months(a: _dt.date, b: _dt.date) -> float:
    if a > b:
        a, b = b, a
    months = (b.year - a.year) * 12 + (b.month - a.month)
    anchor = _add_months_overflow(a, months)
    if anchor > b:
        months -= 1
        anchor = _add_months_overflow(a, months)
    nxt = _add_months_overflow(a, months + 1)
    span = (nxt - anchor).days or 1
    return months + (b - anchor).days / span


def diff_in_periods(period: str, skip: int, beginning: str, end: str) -> int:
    """Number of periods between two dates, rounded up, then up to a multiple of skip+1.

    Basis: app/Support/Navigation.php#diffInPeriods (daily diffInDays, weekly diffInWeeks,
    monthly/quarterly/half-year diffInMonths divided by 1/3/6, yearly diffInYears; ceil;
    when skip > 0: ceil(diff/(skip+1))*(skip+1)); unknown period returns 1.
    Carbon's float diffs are reproduced as fractional day/week/month/year counts.
    """
    a, b = sorted((_d(beginning), _d(end)))
    if period == "daily":
        diff = float((b - a).days)
    elif period == "weekly":
        diff = (b - a).days / 7.0
    elif period in ("monthly", "quarterly", "half-year"):
        diff = _diff_months(a, b)
        if period == "quarterly":
            diff /= 3.0
        if period == "half-year":
            diff /= 6.0
    elif period == "yearly":
        diff = _diff_months(a, b) / 12.0
    else:
        return 1
    import math

    result = math.ceil(round(diff, 9))
    if skip > 0:
        parameter = skip + 1
        result = math.ceil(result / parameter) * parameter
    return int(result)


def correct_view_range(view_range: str) -> str:
    """Map a viewRange preference to the period used for available budgets.

    Basis: app/Support/Models/AvailableBudgetCalculator.php#correctViewRange: last7 -> 1W;
    MTD, custom, last30 -> 1M; QTD, last90 -> 3M; YTD, last365 -> 1Y; others unchanged.
    A non-string preference value is treated as '1M' (AvailableBudgetCalculator#setUser).
    """
    if not isinstance(view_range, str):
        return "1M"
    if view_range == "last7":
        return "1W"
    if view_range in ("MTD", "custom", "last30"):
        return "1M"
    if view_range in ("QTD", "last90"):
        return "3M"
    if view_range in ("YTD", "last365"):
        return "1Y"
    return view_range
