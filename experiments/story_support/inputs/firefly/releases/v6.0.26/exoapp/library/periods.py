"""Period and date arithmetic of Firefly III v6.0.26.

Mirrors ``app/Support/Navigation.php`` (addPeriod, startOfPeriod, endOfPeriod,
subtractPeriod, updateStartDate, updateEndDate), ``app/Support/Calendar``
(nextDateByInterval) and ``app/Support/ParseDateString.php``, with Carbon 2's
month arithmetic: ``addMonth``/``subMonths``/``addYear`` overflow into the next
month (Jan 31 + 1 month = Mar 3), the ``*NoOverflow`` variants clamp to the last
day of the month.

Dates are passed and returned as ``'YYYY-MM-DD'`` text (a ``'YYYY-MM-DD HH:MM:SS'``
input is accepted; its time is dropped). Where the app works with a moment the
docstring says which time of day applies.

Standard library only.
"""

import calendar
import datetime as _dt
import re

# --------------------------------------------------------------------------- helpers


def _parse(value) -> _dt.date:
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    return _dt.date.fromisoformat(str(value)[:10])


def _fmt(d: _dt.date) -> str:
    return d.isoformat()


def _add_months_overflow(d: _dt.date, months: int) -> _dt.date:
    """Carbon addMonths/subMonths with overflow: keep the day number, roll extra days into the next month."""
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    if d.day <= last:
        return _dt.date(year, month, d.day)
    return _dt.date(year, month, last) + _dt.timedelta(days=d.day - last)


def _add_months_no_overflow(d: _dt.date, months: int) -> _dt.date:
    """Carbon addMonthsNoOverflow: clamp the day to the target month's length."""
    total = d.year * 12 + (d.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    return _dt.date(year, month, min(d.day, last))


def _add_years_overflow(d: _dt.date, years: int) -> _dt.date:
    return _add_months_overflow(d, 12 * years)


def _add_years_no_overflow(d: _dt.date, years: int) -> _dt.date:
    return _add_months_no_overflow(d, 12 * years)


def _start_of_week(d: _dt.date) -> _dt.date:
    return d - _dt.timedelta(days=d.weekday())  # Carbon weeks start on Monday


def _end_of_week(d: _dt.date) -> _dt.date:
    return _start_of_week(d) + _dt.timedelta(days=6)


def _first_of_quarter(d: _dt.date) -> _dt.date:
    return _dt.date(d.year, ((d.month - 1) // 3) * 3 + 1, 1)


def _last_of_quarter(d: _dt.date) -> _dt.date:
    first = _first_of_quarter(d)
    end_month = first.month + 2
    return _dt.date(d.year, end_month, calendar.monthrange(d.year, end_month)[1])


def _end_of_month(d: _dt.date) -> _dt.date:
    return _dt.date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


# --------------------------------------------------------------------------- addPeriod

_PERIODICITY = {
    "1D": ("days", 1), "daily": ("days", 1),
    "1W": ("weeks", 1), "weekly": ("weeks", 1), "week": ("weeks", 1),
    "1M": ("months", 1), "month": ("months", 1), "monthly": ("months", 1),
    "3M": ("months", 3), "quarter": ("months", 3), "quarterly": ("months", 3),
    "6M": ("months", 6), "half-year": ("months", 6),
    "year": ("years", 1), "yearly": ("years", 1), "1Y": ("years", 1),
    "custom": ("months", 1),
    "last7": ("weeks", 1), "last30": ("months", 1), "last90": ("months", 3), "last365": ("years", 1),
    "MTD": ("months", 1), "QTD": ("months", 3), "YTD": ("years", 1),
}


def add_period(date: str, repeat_freq: str, skip: int = 0) -> str:
    """Next date after ``date`` for a repeat frequency, as ``Navigation::addPeriod``.

    The step is (1 + skip) intervals: days, weeks, months without overflow
    (×3 for quarterly, ×6 for half-year) or years without overflow. ``custom``
    and ``MTD``/``last30`` step one month, ``last7`` a week, ``QTD``/``last90`` a
    quarter, ``YTD``/``last365`` a year. An unknown frequency (e.g. ``half_year``)
    returns the date unchanged (the app logs an error).
    Basis: ``app/Support/Navigation.php#addPeriod``; ``app/Support/Calendar/Calculator.php#nextDateByInterval``;
    ``app/Support/Calendar/Periodicity/*.php#nextDate``.
    """
    d = _parse(date)
    if repeat_freq not in _PERIODICITY:
        return _fmt(d)
    unit, factor = _PERIODICITY[repeat_freq]
    steps = 1 + int(skip)
    if unit == "days":
        return _fmt(d + _dt.timedelta(days=steps))
    if unit == "weeks":
        return _fmt(d + _dt.timedelta(weeks=steps))
    if unit == "months":
        return _fmt(_add_months_no_overflow(d, factor * steps))
    return _fmt(_add_years_no_overflow(d, steps))


# --------------------------------------------------------------------------- start/end of period


def start_of_period(date: str, repeat_freq: str) -> str:
    """First day of the period containing ``date``, as ``Navigation::startOfPeriod`` (time 00:00:00).

    Weeks start on Monday. ``half-year``/``6M``: months after July start in July,
    all others (July included, as the code compares ``month > 7``) in January.
    ``last7``/``last30``/``last90``/``last365`` go back that many days, ``MTD``/``QTD``/``YTD``
    to the start of the month/quarter/year, ``custom`` keeps the date; any other
    name (e.g. ``half_year``) keeps the date (the app logs an error).
    Basis: ``app/Support/Navigation.php#startOfPeriod``.
    """
    d = _parse(date)
    if repeat_freq in ("1D", "daily"):
        return _fmt(d)
    if repeat_freq in ("1W", "week", "weekly"):
        return _fmt(_start_of_week(d))
    if repeat_freq in ("month", "1M", "monthly", "MTD"):
        return _fmt(d.replace(day=1))
    if repeat_freq in ("3M", "quarter", "quarterly", "QTD"):
        return _fmt(_first_of_quarter(d))
    if repeat_freq in ("year", "yearly", "1Y", "YTD"):
        return _fmt(_dt.date(d.year, 1, 1))
    if repeat_freq in ("half-year", "6M"):
        return _fmt(_dt.date(d.year, 7 if d.month > 7 else 1, 1))
    lastn = {"last7": 7, "last30": 30, "last90": 90, "last365": 365}
    if repeat_freq in lastn:
        return _fmt(d - _dt.timedelta(days=lastn[repeat_freq]))
    return _fmt(d)


def end_of_period(date: str, repeat_freq: str, session_start: str = None, session_end: str = None) -> str:
    """Last day of the period that starts at ``date``, as ``Navigation::endOfPeriod`` (time 23:59:59).

    ``daily``: the same day. Week/month/quarter/half-year/year: add 1 week /
    1 month / 3 / 6 months / 1 year with Carbon overflow, then go back one day
    (``half_year`` with underscore is accepted here). ``custom``: add the number
    of days between the session start and end. ``last7`` etc.: date + N days;
    ``MTD``/``QTD``/``YTD``: start of month/quarter/year of the date (as coded).
    Unknown names return the date. Basis: ``app/Support/Navigation.php#endOfPeriod``.
    """
    d = _parse(date)
    if repeat_freq == "custom":
        s = _parse(session_start) if session_start else d.replace(day=1)
        e = _parse(session_end) if session_end else _end_of_month(d)
        return _fmt(d + _dt.timedelta(days=abs((e - s).days)))
    lastn = {"last7": 7, "last30": 30, "last90": 90, "last365": 365}
    if repeat_freq in lastn:
        return _fmt(d + _dt.timedelta(days=lastn[repeat_freq]))
    if repeat_freq == "MTD":
        return _fmt(d.replace(day=1))
    if repeat_freq == "QTD":
        return _fmt(_first_of_quarter(d))
    if repeat_freq == "YTD":
        return _fmt(_dt.date(d.year, 1, 1))
    if repeat_freq in ("1D", "daily"):
        return _fmt(d)
    if repeat_freq in ("1W", "week", "weekly"):
        return _fmt(d + _dt.timedelta(days=6))
    if repeat_freq in ("1M", "month", "monthly"):
        return _fmt(_add_months_overflow(d, 1) - _dt.timedelta(days=1))
    if repeat_freq in ("3M", "quarter", "quarterly"):
        return _fmt(_add_months_overflow(d, 3) - _dt.timedelta(days=1))
    if repeat_freq in ("6M", "half-year", "half_year"):
        return _fmt(_add_months_overflow(d, 6) - _dt.timedelta(days=1))
    if repeat_freq in ("year", "yearly", "1Y"):
        return _fmt(_add_years_overflow(d, 1) - _dt.timedelta(days=1))
    return _fmt(d)


def subtract_period(date: str, repeat_freq: str, subtract: int = 1) -> str:
    """Go back ``subtract`` periods, as ``Navigation::subtractPeriod`` (Carbon overflow on months/years).

    Raises ``ValueError`` for a frequency the app cannot handle (e.g. ``half_year``),
    which makes the auto-budget rollover/adjusted run fail as in the app.
    Basis: ``app/Support/Navigation.php#subtractPeriod``.
    """
    d = _parse(date)
    n = int(subtract)
    if repeat_freq in ("1D", "daily"):
        return _fmt(d - _dt.timedelta(days=n))
    if repeat_freq in ("week", "1W", "weekly"):
        return _fmt(d - _dt.timedelta(weeks=n))
    if repeat_freq in ("month", "1M", "monthly"):
        return _fmt(_add_months_overflow(d, -n))
    if repeat_freq in ("year", "1Y", "yearly"):
        return _fmt(_add_years_overflow(d, -n))
    if repeat_freq in ("quarter", "3M", "quarterly"):
        return _fmt(_add_months_overflow(d, -3 * n))
    if repeat_freq in ("half-year", "6M"):
        return _fmt(_add_months_overflow(d, -6 * n))
    if repeat_freq in ("last7", "last30", "last90", "last365"):
        return _fmt(d - _dt.timedelta(days=int(repeat_freq[4:])))
    if repeat_freq == "YTD":
        return _fmt(_add_years_overflow(d, -1))
    if repeat_freq == "QTD":
        return _fmt(_add_months_overflow(d, -3))
    if repeat_freq == "MTD":
        return _fmt(_add_months_overflow(d, -1))
    raise ValueError(f'Cannot do subtractPeriod for $repeat_freq "{repeat_freq}"')


# --------------------------------------------------------------------------- session view range


def _fiscal_start(d: _dt.date, custom: bool, fiscal_year_start: str) -> _dt.date:
    if not custom:
        return _dt.date(d.year, 1, 1)
    month, day = (int(x) for x in fiscal_year_start.split("-"))
    start = _dt.date(d.year, month, min(day, calendar.monthrange(d.year, month)[1]))
    if start > d:
        start = _add_years_overflow(start, -1)
    return start


def view_range_start(view_range: str, today: str, custom_fiscal_year: bool = False, fiscal_year_start: str = "01-01") -> str:
    """Session ``start`` for a ``viewRange`` preference, as ``Navigation::updateStartDate`` (time 00:00:00).

    1D: today; 1W: Monday; 1M/custom: first of month; 3M: first of quarter;
    6M: 1 July when the month is ≥ 7 else 1 January; 1Y: start of the (fiscal)
    year; last7/30/90/365: today minus N days; YTD/QTD/MTD: start of year/quarter/month.
    Raises ``ValueError`` for other ranges. Basis: ``app/Support/Navigation.php#updateStartDate``;
    ``app/Helpers/Fiscal/FiscalHelper.php#startOfFiscalYear``; ``app/Http/Middleware/Range.php#setRange``.
    """
    d = _parse(today)
    if view_range == "1D":
        return _fmt(d)
    if view_range == "1W":
        return _fmt(_start_of_week(d))
    if view_range in ("1M", "custom", "MTD"):
        return _fmt(d.replace(day=1))
    if view_range in ("3M", "QTD"):
        return _fmt(_first_of_quarter(d))
    if view_range == "6M":
        return _fmt(_dt.date(d.year, 7, 1) if d.month >= 7 else _dt.date(d.year, 1, 1))
    if view_range == "1Y":
        return _fmt(_fiscal_start(d, custom_fiscal_year, fiscal_year_start))
    if view_range in ("last7", "last30", "last90", "last365"):
        return _fmt(d - _dt.timedelta(days=int(view_range[4:])))
    if view_range == "YTD":
        return _fmt(_dt.date(d.year, 1, 1))
    raise ValueError(f'updateStartDate cannot handle range "{view_range}"')


def view_range_end(view_range: str, start: str, today: str, custom_fiscal_year: bool = False, fiscal_year_start: str = "01-01") -> str:
    """Session ``end`` for a ``viewRange`` and a start, as ``Navigation::updateEndDate`` (time 23:59:59).

    1D: start; 1W: Sunday of that week; 1M: end of month; 3M: last day of the
    quarter; custom: first of the month (as coded); 6M: 31 Dec when month ≥ 7,
    else 1 July (start of year + 6 months, as coded); 1Y: end of the (fiscal)
    year; last*/YTD/QTD/MTD: today. Basis: ``app/Support/Navigation.php#updateEndDate``;
    ``app/Helpers/Fiscal/FiscalHelper.php#endOfFiscalYear``.
    """
    s = _parse(start)
    if view_range == "1D":
        return _fmt(s)
    if view_range == "1W":
        return _fmt(_end_of_week(s))
    if view_range == "1M":
        return _fmt(_end_of_month(s))
    if view_range == "3M":
        return _fmt(_last_of_quarter(s))
    if view_range == "custom":
        return _fmt(s.replace(day=1))
    if view_range == "6M":
        return _fmt(_dt.date(s.year, 12, 31) if s.month >= 7 else _dt.date(s.year, 7, 1))
    if view_range == "1Y":
        fs = _fiscal_start(s, custom_fiscal_year, fiscal_year_start)
        if custom_fiscal_year:
            return _fmt(_add_years_overflow(fs, 1) - _dt.timedelta(days=1))
        return _fmt(_dt.date(fs.year, 12, 31))
    if view_range in ("last7", "last30", "last90", "last365", "YTD", "QTD", "MTD"):
        return _fmt(_parse(today))
    raise ValueError(f'updateEndDate cannot handle range "{view_range}"')


# --------------------------------------------------------------------------- ParseDateString

_KEYWORDS = (
    "today", "yesterday", "tomorrow", "start of this week", "end of this week",
    "start of this month", "end of this month", "start of this quarter",
    "end of this quarter", "start of this year", "end of this year",
)


def parse_date_string(value: str, today: str) -> dict:
    """Parse a rule/search date value, as ``ParseDateString``.

    Returns ``{'exact': 'YYYY-MM-DD'}`` for keywords (today, yesterday, tomorrow,
    start/end of this week/month/quarter/year), ``YYYY-MM-DD``, relative values
    (``+3d -1m`` with d/w/m/q/y parts applied in order to today; Carbon month
    overflow) and a bare year (``2023`` → 1 January); or a partial range
    ``{'year': 'YYYY'}``, ``{'month': 'MM'}``, ``{'day': 'DD'}`` or a pair of them for
    ``YYYY-xx-xx``, ``xxxx-MM-xx``, ``xxxx-xx-DD``, ``xxxx-MM-DD``, ``YYYY-xx-DD``,
    ``YYYY-MM-xx``. Raises ``ValueError`` when not recognised.
    Basis: ``app/Support/ParseDateString.php#parseDate``; ``#parseRange``; ``#isDateRange``.
    """
    v = str(value).strip().lower()
    t = _parse(today)
    patterns = [
        (r"^xxxx-xx-(0[1-9]|[12]\d|3[01])$", lambda m: {"day": m.group(1)}),
        (r"^xxxx-(0[1-9]|1[012])-xx$", lambda m: {"month": m.group(1)}),
        (r"^((?:19|20)\d\d)-xx-xx$", lambda m: {"year": m.group(1)}),
        (r"^xxxx-(0[1-9]|1[012])-(0[1-9]|[12]\d|3[01])$", lambda m: {"month": m.group(1), "day": m.group(2)}),
        (r"^((?:19|20)\d\d)-xx-(0[1-9]|[12]\d|3[01])$", lambda m: {"year": m.group(1), "day": m.group(2)}),
        (r"^((?:19|20)\d\d)-(0[1-9]|1[012])-xx$", lambda m: {"year": m.group(1), "month": m.group(2)}),
    ]
    if "xx" in v and v != "xxxx-xx-xx":
        for pattern, build in patterns:
            m = re.match(pattern, v)
            if m:
                return build(m)
    if v in _KEYWORDS:
        mapping = {
            "today": t,
            "yesterday": t - _dt.timedelta(days=1),
            "tomorrow": t + _dt.timedelta(days=1),
            "start of this week": _start_of_week(t),
            "end of this week": _end_of_week(t),
            "start of this month": t.replace(day=1),
            "end of this month": _end_of_month(t),
            "start of this quarter": _first_of_quarter(t),
            "end of this quarter": _last_of_quarter(t),
            "start of this year": _dt.date(t.year, 1, 1),
            "end of this year": _dt.date(t.year, 12, 31),
        }
        return {"exact": _fmt(mapping[v])}
    if re.match(r"^(19|20)\d\d-(0[1-9]|1[012])-(0[1-9]|[12]\d|3[01])$", v):
        return {"exact": _fmt(_dt.date.fromisoformat(v))}
    if v.startswith("+") or v.startswith("-"):
        d = t
        for part in v.split(" "):
            part = part.strip()
            if not re.search(r"[+-]\d+[wqmdy]", part):
                continue
            sign = 1 if part.startswith("+") else -1
            period = part[-1]
            number = int(part[1:-1])
            if period == "d":
                d = d + _dt.timedelta(days=sign * number)
            elif period == "w":
                d = d + _dt.timedelta(weeks=sign * number)
            elif period == "m":
                d = _add_months_overflow(d, sign * number)
            elif period == "q":
                d = _add_months_overflow(d, sign * 3 * number)
            elif period == "y":
                d = _add_years_overflow(d, sign * number)
        return {"exact": _fmt(d)}
    if len(v) == 4 and v.isdigit() and 1000 < int(v) <= 3000:
        return {"exact": f"{int(v):04d}-01-01"}
    raise ValueError(f'Not a recognised date format: "{value}"')
