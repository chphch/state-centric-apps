"""Date and period arithmetic of Firefly III 5.4.0 (``app/Support/Navigation.php`` and friends).

Dates are ``datetime.date`` / ``datetime.datetime`` values; stored day columns are text
``YYYY-MM-DD`` and can be read with ``date.fromisoformat``.
Month arithmetic follows Carbon 2 with month overflow (Jan 31 + 1 month = Mar 3/2), which the app
relies on; see questions Q4. Weeks start on Monday (Carbon default). Standard library only.
"""
from calendar import monthrange
from datetime import date, datetime, time, timedelta
import re

from money import bc_add, bc_comp


def _dt(value) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, time())


def _add_months_overflow(value: datetime, months: int) -> datetime:
    """Carbon addMonths/subMonths with overflow: keep the day number, let it spill into the next month."""
    month_index = value.year * 12 + (value.month - 1) + months
    year, month = divmod(month_index, 12)
    month += 1
    first = value.replace(year=year, month=month, day=1)
    return first + timedelta(days=value.day - 1)


def _add_years_overflow(value: datetime, years: int) -> datetime:
    return _add_months_overflow(value, years * 12)


def _start_of_week(value: datetime) -> datetime:
    return datetime.combine((value - timedelta(days=value.isoweekday() - 1)).date(), time())


def _end_of_day(value: datetime) -> datetime:
    return datetime.combine(value.date(), time(23, 59, 59, 999999))


def _first_of_quarter(value: datetime) -> datetime:
    month = ((value.month - 1) // 3) * 3 + 1
    return datetime(value.year, month, 1)


def _last_of_quarter(value: datetime) -> datetime:
    first = _first_of_quarter(value)
    last_month = first.month + 2
    return datetime(value.year, last_month, monthrange(value.year, last_month)[1])


def add_period(the_date, repeat_freq: str, skip: int):
    """Navigation::addPeriod: add (skip + 1) periods of repeat_freq to the date.

    daily/1D: days; weekly/week/1W: weeks; monthly/month/1M: months; quarterly/quarter/3M: 3 months;
    half-year/6M: 6 months; yearly/year/1Y: years; custom: months. Unknown frequency returns the date.
    When exactly one month is added (skip 0, monthly) and the month number moved by 2 (overflow),
    the overflow days are subtracted (Jan 31 -> Feb 28/29).
    Basis: ``app/Support/Navigation.php#addPeriod``; used by bills (``app/Repositories/Bill/BillRepository.php#nextDateMatch``).
    """
    start = _dt(the_date)
    add = skip + 1
    function_map = {
        '1D': 'days', 'daily': 'days',
        '1W': 'weeks', 'weekly': 'weeks', 'week': 'weeks',
        '1M': 'months', 'month': 'months', 'monthly': 'months',
        '3M': 'months', 'quarter': 'months', 'quarterly': 'months',
        '6M': 'months', 'half-year': 'months',
        'year': 'years', 'yearly': 'years', '1Y': 'years',
        'custom': 'months',
    }
    modifier = {'quarter': 3, '3M': 3, 'quarterly': 3, '6M': 6, 'half-year': 6}
    if repeat_freq not in function_map:
        return the_date
    if repeat_freq in modifier:
        add *= modifier[repeat_freq]
    unit = function_map[repeat_freq]
    if unit == 'days':
        result = start + timedelta(days=add)
    elif unit == 'weeks':
        result = start + timedelta(weeks=add)
    elif unit == 'months':
        result = _add_months_overflow(start, add)
    else:
        result = _add_years_overflow(start, add)
    difference = result.month - start.month
    if add == 1 and difference == 2 and result.day > 0 and repeat_freq in ('1M', 'month', 'monthly'):
        result = result - timedelta(days=result.day)
    return result.date() if not isinstance(the_date, datetime) else result


def start_of_period(the_date, repeat_freq: str):
    """Navigation::startOfPeriod. daily: start of day; weekly: Monday; monthly: 1st; quarterly: first
    day of the quarter; yearly: 1 Jan; half-year/6M: 1 Jan or 1 Jul; custom and any unknown value
    (including the auto-budget period 'half_year') return the date unchanged.
    Basis: ``app/Support/Navigation.php#startOfPeriod``.
    """
    value = _dt(the_date)
    if repeat_freq in ('1D', 'daily'):
        result = datetime.combine(value.date(), time())
    elif repeat_freq in ('1W', 'week', 'weekly'):
        result = _start_of_week(value)
    elif repeat_freq in ('month', '1M', 'monthly'):
        result = datetime(value.year, value.month, 1)
    elif repeat_freq in ('3M', 'quarter', 'quarterly'):
        result = _first_of_quarter(value)
    elif repeat_freq in ('year', 'yearly', '1Y'):
        result = datetime(value.year, 1, 1)
    elif repeat_freq in ('half-year', '6M'):
        result = datetime(value.year, 7 if value.month >= 7 else 1, 1)
    else:
        return the_date
    return result if isinstance(the_date, datetime) else result.date()


def end_of_period(the_date, repeat_freq: str, session_start=None, session_end=None) -> datetime:
    """Navigation::endOfPeriod: the last moment of the period that starts at the date.

    daily: end of that day; weekly: +1 week, end of day, -1 day; monthly: +1 month (overflow), end of
    day, -1 day; quarterly/half-year/half_year: +3/+6 months, -1 day, end of day; yearly: +1 year, end
    of day, -1 day; custom: + the number of days between the session start and end. Unknown: the date.
    Basis: ``app/Support/Navigation.php#endOfPeriod``.
    """
    value = _dt(the_date)
    sub_day = {'week', 'weekly', '1W', 'month', 'monthly', '1M', '3M', 'quarter', 'quarterly', '6M',
               'half-year', 'half_year', '1Y', 'year', 'yearly'}
    if repeat_freq == 'custom':
        start = _dt(session_start) if session_start else datetime(value.year, value.month, 1)
        end = _dt(session_end) if session_end else _end_of_day(datetime(value.year, value.month, monthrange(value.year, value.month)[1]))
        return value + timedelta(days=(end - start).days)
    modifier = {'quarter': 3, '3M': 3, 'quarterly': 3, 'half-year': 6, 'half_year': 6, '6M': 6}
    if repeat_freq in modifier:
        result = _add_months_overflow(value, modifier[repeat_freq]) - timedelta(days=1)
        return _end_of_day(result)
    if repeat_freq in ('1D', 'daily'):
        return _end_of_day(value)
    if repeat_freq in ('1W', 'week', 'weekly'):
        result = value + timedelta(weeks=1)
    elif repeat_freq in ('1M', 'month', 'monthly'):
        result = _add_months_overflow(value, 1)
    elif repeat_freq in ('year', 'yearly', '1Y'):
        result = _add_years_overflow(value, 1)
    else:
        return value
    result = _end_of_day(result)
    if repeat_freq in sub_day:
        result = result - timedelta(days=1)
    return result


def subtract_period(the_date, repeat_freq: str, count: int = 1, session_start=None, session_end=None):
    """Navigation::subtractPeriod: go back `count` periods (months with overflow); custom goes back
    count * (days between session start and end). Any other value (e.g. 'half_year') raises, as the app does.
    Basis: ``app/Support/Navigation.php#subtractPeriod``.
    """
    value = _dt(the_date)
    if repeat_freq in ('1D', 'daily'):
        result = value - timedelta(days=count)
    elif repeat_freq in ('week', '1W', 'weekly'):
        result = value - timedelta(weeks=count)
    elif repeat_freq in ('month', '1M', 'monthly'):
        result = _add_months_overflow(value, -count)
    elif repeat_freq in ('year', '1Y', 'yearly'):
        result = _add_years_overflow(value, -count)
    elif repeat_freq in ('quarter', '3M', 'quarterly'):
        result = _add_months_overflow(value, -3 * count)
    elif repeat_freq in ('half-year', '6M'):
        result = _add_months_overflow(value, -6 * count)
    elif repeat_freq == 'custom':
        start = _dt(session_start) if session_start else datetime(value.year, value.month, 1)
        end = _dt(session_end) if session_end else datetime(value.year, value.month, monthrange(value.year, value.month)[1], 23, 59, 59)
        result = value - timedelta(days=(end - start).days * count)
    else:
        raise ValueError('Cannot do subtractPeriod for $repeat_freq "%s"' % repeat_freq)
    return result if isinstance(the_date, datetime) else result.date()


def _fiscal_start(value: datetime, custom: bool, fiscal_year_start: str) -> datetime:
    if not custom:
        return datetime(value.year, 1, 1)
    month, day = (int(part) for part in fiscal_year_start.split('-'))
    candidate = value.replace(day=1).replace(month=month)
    candidate = candidate + timedelta(days=day - 1)
    if candidate > value:
        candidate = _add_years_overflow(candidate, -1)
    return candidate


def view_range(view_range: str, today: date, custom_fiscal_year: bool = False, fiscal_year_start: str = '01-01') -> tuple:
    """The session's default (start, end) for the preference viewRange.

    1D: day; 1W: Monday..Sunday; 1M: month; 3M: quarter (end = last day of quarter at 00:00);
    6M: 1 Jan..1 Jul 00:00 for the first half, 1 Jul..31 Dec 23:59:59 for the second;
    1Y: fiscal year (preferences customFiscalYear/fiscalYearStart); custom: start of month for both.
    Basis: ``app/Http/Middleware/Range.php#setRange``; ``app/Support/Navigation.php#updateStartDate/#updateEndDate``;
    ``app/Helpers/Fiscal/FiscalHelper.php``.
    """
    value = _dt(today)
    if view_range == '1D':
        start = datetime.combine(value.date(), time())
        return start, _end_of_day(start)
    if view_range == '1W':
        start = _start_of_week(value)
        return start, _end_of_day(start + timedelta(days=6))
    if view_range == '1M':
        start = datetime(value.year, value.month, 1)
        return start, _end_of_day(datetime(value.year, value.month, monthrange(value.year, value.month)[1]))
    if view_range == '3M':
        start = _first_of_quarter(value)
        return start, _last_of_quarter(start)
    if view_range == 'custom':
        start = datetime(value.year, value.month, 1)
        return start, start
    if view_range == '6M':
        if value.month >= 7:
            start = datetime(value.year, 7, 1)
            return start, _end_of_day(datetime(value.year, 12, 31))
        start = datetime(value.year, 1, 1)
        return start, datetime(value.year, 7, 1)
    if view_range == '1Y':
        start = _fiscal_start(value, custom_fiscal_year, fiscal_year_start)
        if custom_fiscal_year:
            end = _add_years_overflow(start, 1) - timedelta(days=1)
        else:
            end = _end_of_day(datetime(start.year, 12, 31))
        return start, end
    raise ValueError('updateStartDate cannot handle range "%s"' % view_range)


def auto_budget_is_magic_day(period: str, day: date) -> bool:
    """Whether the auto-budget job creates a limit on this day: daily always; weekly on Monday;
    monthly on day 1; quarterly on 01-01, 04-01, 07-01, 10-01; half_year on 01-01 and 07-01;
    yearly on 01-01. Any other period raises (the app throws).
    Basis: ``app/Jobs/CreateAutoBudgetLimits.php#isMagicDay``.
    """
    md = day.strftime('%m-%d')
    if period == 'daily':
        return True
    if period == 'weekly':
        return day.isoweekday() == 1
    if period == 'monthly':
        return day.day == 1
    if period == 'quarterly':
        return md in ('01-01', '04-01', '07-01', '10-01')
    if period == 'half_year':
        return md in ('01-01', '07-01')
    if period == 'yearly':
        return md == '01-01'
    raise ValueError("isMagicDay() can't handle period \"%s\"" % period)


def rollover_amount(previous_limit: str, auto_amount: str, spent_previous: str) -> str:
    """Amount of a rollover auto-budget's new limit: previous limit + auto amount + spent in the
    previous period (spent is negative); when that is not > 0, the auto amount.
    Basis: ``app/Jobs/CreateAutoBudgetLimits.php#createRollover``.
    """
    total = bc_add(bc_add(previous_limit, auto_amount), spent_previous)
    if bc_comp(total, '0') != 1:
        return auto_amount
    return total


def bill_next_date_match(bill_date, repeat_freq: str, skip: int, after):
    """First pay date of the bill not before `after`: step from the bill date by add_period.

    Basis: ``app/Repositories/Bill/BillRepository.php#nextDateMatch``.
    """
    start = _dt(bill_date)
    target = _dt(after)
    while start < target:
        start = _dt(add_period(start, repeat_freq, skip))
    return start.date()


def bill_next_expected_match(bill_date, repeat_freq: str, skip: int, after, paid_journal_dates) -> date:
    """Next expected payment: like bill_next_date_match, but when a journal of the bill falls in
    [that date 00:00, next pay date 00:00] the following pay date is returned.

    Basis: ``app/Repositories/Bill/BillRepository.php#nextExpectedMatch``; ``app/Models/TransactionJournal.php#scopeAfter/#scopeBefore``.
    """
    start = _dt(bill_next_date_match(bill_date, repeat_freq, skip, after))
    end = _dt(add_period(start, repeat_freq, skip))
    paid = [d for d in (_dt(x) for x in paid_journal_dates) if start <= d <= end]
    if paid:
        start = end
    return start.date()


def bill_pay_dates_in_range(bill_date, repeat_freq: str, skip: int, start, end) -> list:
    """Pay dates of the bill between start and end (inclusive), as the bills overview computes them.

    Basis: ``app/Repositories/Bill/BillRepository.php#getPayDatesInRange``.
    """
    result = []
    current = _dt(start)
    stop = _dt(end)
    while current <= stop:
        match = _dt(bill_next_date_match(bill_date, repeat_freq, skip, current))
        if match > stop:
            break
        result.append(match.date())
        current = match + timedelta(days=1)
    return result


_KEYWORDS = ['today', 'yesterday', 'tomorrow', 'start of this week', 'end of this week', 'start of this month',
             'end of this month', 'start of this quarter', 'end of this quarter', 'start of this year', 'end of this year']


def parse_date_string(value: str, today: date):
    """ParseDateString::parseDate: keywords (today, yesterday, tomorrow, start/end of this
    week/month/quarter/year), YYYY-MM-DD with years 19xx/20xx, relative parts like '+3d -1w'
    (d, w, m, q, y; malformed parts skipped), 10-character 'xx' ranges (returns 1984-09-17),
    a bare year 1001..3000 (1 January). Anything else raises ValueError.
    Basis: ``app/Support/ParseDateString.php#parseDate``.
    """
    text = value.lower()
    base = _dt(today)
    if text in _KEYWORDS:
        if text == 'today':
            return base.date()
        if text == 'yesterday':
            return (base - timedelta(days=1)).date()
        if text == 'tomorrow':
            return (base + timedelta(days=1)).date()
        if text == 'start of this week':
            return _start_of_week(base).date()
        if text == 'end of this week':
            return (_start_of_week(base) + timedelta(days=6)).date()
        if text == 'start of this month':
            return base.replace(day=1).date()
        if text == 'end of this month':
            return base.replace(day=monthrange(base.year, base.month)[1]).date()
        if text == 'start of this quarter':
            return _first_of_quarter(base).date()
        if text == 'end of this quarter':
            return _last_of_quarter(base).date()
        if text == 'start of this year':
            return date(base.year, 1, 1)
        return date(base.year, 12, 31)
    if re.match(r'^(19|20)\d\d-(0[1-9]|1[012])-(0[1-9]|[12][\d]|3[01])$', text):
        year, month, day = (int(p) for p in text.split('-'))
        return (datetime(year, month, 1) + timedelta(days=day - 1)).date()
    if text.startswith('+') or text.startswith('-'):
        result = base
        for part in text.split(' '):
            part = part.strip()
            if not re.search(r'[+-]\d+[wqmdy]', part):
                continue
            sign = 1 if part.startswith('+') else -1
            period = part[-1]
            try:
                number = int(part[1:-1])
            except ValueError:
                number = 0
            if period == 'd':
                result = result + timedelta(days=sign * number)
            elif period == 'w':
                result = result + timedelta(weeks=sign * number)
            elif period == 'm':
                result = _add_months_overflow(result, sign * number)
            elif period == 'q':
                result = _add_months_overflow(result, sign * 3 * number)
            elif period == 'y':
                result = _add_years_overflow(result, sign * number)
        return result.date()
    if text == 'xxxx-xx-xx':
        raise ValueError('[a]Not a recognised date format: "%s"' % text)
    count = text[:4].count('x')
    if len(text) == 10 and 0 < count < 4:
        raise ValueError('[b]Not a recognised date format: "%s"' % text)
    if len(text) == 10 and ('xx' in text):
        return date(1984, 9, 17)
    if len(text) == 4 and text.isdigit() and 1000 < int(text) <= 3000:
        return date(int(text), 1, 1)
    raise ValueError('[d]Not a recognised date format: "%s"' % text)


def is_date_range(value: str) -> bool:
    """ParseDateString::isDateRange: 10 characters, not 'xxxx-xx-xx', containing 'xx'.
    Basis: ``app/Support/ParseDateString.php#isDateRange``.
    """
    text = value.lower()
    return len(text) == 10 and text != 'xxxx-xx-xx' and 'xx' in text


def parse_date_range(value: str, journal_date: date) -> tuple:
    """ParseDateString::parseRange: (start, end) for xxxx-xx-DD, xxxx-MM-xx, YYYY-xx-xx, xxxx-MM-DD,
    YYYY-xx-DD, YYYY-MM-xx, filling the x parts from journal_date (the search passes today);
    anything else gives (1984-09-17, 1984-09-17).
    Basis: ``app/Support/ParseDateString.php#parseRange``.
    """
    text = value.lower()
    jd = _dt(journal_date)
    day28 = '%02d' % min(jd.day, 28)
    if re.match(r'^xxxx-xx-(0[1-9]|[12][\d]|3[01])$', text):
        d = datetime.strptime(text.replace('xxxx', str(jd.year)).replace('xx', '%02d' % jd.month), '%Y-%m-%d')
        return d.date(), d.date()
    if re.match(r'^xxxx-(0[1-9]|1[012])-xx$', text):
        d = datetime.strptime(text.replace('xxxx', str(jd.year)).replace('xx', day28), '%Y-%m-%d')
        return date(d.year, d.month, 1), date(d.year, d.month, monthrange(d.year, d.month)[1])
    if re.match(r'^(19|20)\d\d-xx-xx$', text):
        y = int(text[:4])
        return date(y, 1, 1), date(y, 12, 31)
    if re.match(r'^xxxx-(0[1-9]|1[012])-(0[1-9]|[12][\d]|3[01])$', text):
        d = datetime.strptime(text.replace('xxxx', str(jd.year)), '%Y-%m-%d')
        return d.date(), d.date()
    if re.match(r'^(19|20)\d\d-xx-(0[1-9]|[12][\d]|3[01])$', text):
        d = datetime.strptime(text.replace('xx', '%02d' % jd.month), '%Y-%m-%d')
        return d.date(), d.date()
    if re.match(r'^(19|20)\d\d-(0[1-9]|1[012])-xx$', text):
        d = datetime.strptime(text.replace('xx', day28), '%Y-%m-%d')
        return date(d.year, d.month, 1), date(d.year, d.month, monthrange(d.year, d.month)[1])
    return date(1984, 9, 17), date(1984, 9, 17)
