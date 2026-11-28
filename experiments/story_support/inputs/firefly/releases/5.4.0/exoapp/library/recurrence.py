"""Recurring-transaction schedule of Firefly III 5.4.0.

Values are in stored form: repetition_type text, repetition_moment text, repetition_skip int,
weekend int (1 keep, 2 drop, 3 to Friday, 4 to Monday), dates as ``datetime.date``.
Basis: ``app/Repositories/Recurring/RecurringRepository.php``, ``app/Support/Repositories/Recurring/*``,
``app/Jobs/CreateRecurringTransactions.php``. Standard library only.
"""
from calendar import monthrange
from datetime import date, datetime, time, timedelta

from periods import _add_months_overflow, _add_years_overflow


def _dt(value) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, time())


def _daily(start: datetime, end: datetime, skip_mod: int) -> list:
    result, attempts = [], 0
    while start <= end:
        if attempts % skip_mod == 0:
            result.append(start)
        start = start + timedelta(days=1)
        attempts += 1
    return result


def _weekly(start: datetime, end: datetime, skip_mod: int, moment: str) -> list:
    result, attempts = [], 0
    day_of_week = int(moment or 0)
    if start.isoweekday() > day_of_week:
        start = start + timedelta(weeks=1)
    start = start + timedelta(days=day_of_week - start.isoweekday())
    while start <= end:
        if attempts % skip_mod == 0 and end >= start:
            result.append(start)
        attempts += 1
        start = start + timedelta(weeks=1)
    return result


def _monthly(start: datetime, end: datetime, skip_mod: int, moment: str) -> list:
    result, attempts = [], 0
    day_of_month = int(moment or 0)
    if start.day > day_of_month:
        start = _add_months_overflow(start, 1)
    while start < end:
        corrected = min(day_of_month, monthrange(start.year, start.month)[1])
        start = start.replace(day=corrected)
        if attempts % skip_mod == 0 and end >= start:
            result.append(start)
        attempts += 1
        last = monthrange(start.year, start.month)[1]
        start = datetime(start.year, start.month, last) + timedelta(days=1)
    return result


def _nth_weekday(year: int, month: int, nth: int, weekday: int) -> datetime:
    """PHP relative format '<nth> <weekday> of <Month> <Year>': may run past the month end."""
    first = datetime(year, month, 1)
    offset = (weekday - first.isoweekday()) % 7
    return first + timedelta(days=offset + 7 * (nth - 1))


def _ndom(start: datetime, end: datetime, skip_mod: int, moment: str) -> list:
    result, attempts = [], 0
    start = datetime(start.year, start.month, 1)
    parts = moment.split(',')
    nth, weekday = int(parts[0]), int(parts[1])
    first_round = True
    while start <= end:
        occurrence = _nth_weekday(start.year, start.month, nth, weekday)
        if attempts % skip_mod == 0:
            result.append(occurrence)
        attempts += 1
        # endOfMonth()->addDay(): the mutator becomes the 1st of next month at 23:59:59.999999
        last = monthrange(start.year, start.month)[1]
        start = datetime(start.year, start.month, last, 23, 59, 59, 999999) + timedelta(days=1)
        first_round = False
    return result


def _set_year_overflow(value: datetime, year: int) -> datetime:
    first = value.replace(year=year, day=1)
    return first + timedelta(days=value.day - 1)


def _yearly(start: datetime, end: datetime, skip_mod: int, moment: str) -> list:
    result, attempts = [], 0
    moment_date = datetime.strptime(moment, '%Y-%m-%d')
    target = _set_year_overflow(moment_date, start.year)
    if start > target:
        target = _add_years_overflow(target, 1)
    current, count = target, 0
    while start <= current <= end and count < 10:
        if attempts % skip_mod == 0:
            result.append(current)
        current = _add_years_overflow(current, 1)
        count += 1
        attempts += 1
    return result


def filter_weekends(weekend: int, dates: list) -> list:
    """Weekend handling: 1 keeps every date; otherwise weekday dates stay, Saturday/Sunday dates move
    to the Friday before (3) or the Monday after (4), or are dropped (2 or any other value);
    duplicates are then removed keeping the first.
    Basis: ``app/Support/Repositories/Recurring/FiltersWeekends.php#filterWeekends``.
    """
    if int(weekend) == 1:
        return list(dates)
    result = []
    for value in dates:
        iso = value.isoweekday()
        if iso < 6:
            result.append(value)
            continue
        if int(weekend) == 3:
            result.append(value + timedelta(days=5 - iso))
            continue
        if int(weekend) == 4:
            result.append(value + timedelta(days=8 - iso))
            continue
    unique = []
    for value in result:
        if value not in unique:
            unique.append(value)
    return unique


def occurrences_in_range(repetition_type: str, moment: str, skip: int, weekend: int, start, end) -> list:
    """Occurrence dates of one repetition between start (made start of day) and end, after weekend handling.

    daily: every (skip+1)-th day from start to end inclusive; weekly: ISO weekday `moment`, first
    one on/after start, every (skip+1)-th week up to end; monthly: day `moment` clamped to the month's
    last day, from start's month (next month when start's day is past it) while the date < end;
    ndom 'n,d': the n-th ISO weekday d of each month from start's month (not range-checked, may fall
    in the next month); yearly 'YYYY-MM-DD': month/day from start's year (next year when before start),
    up to 10 years while within [start, end]. Returns ``date`` values.
    Basis: ``app/Repositories/Recurring/RecurringRepository.php#getOccurrencesInRange``;
    ``app/Support/Repositories/Recurring/CalculateRangeOccurrences.php``.
    """
    mutator = datetime.combine(_dt(start).date(), time())
    stop = _dt(end)
    skip_mod = int(skip) + 1
    if repetition_type == 'daily':
        found = _daily(mutator, stop, skip_mod)
    elif repetition_type == 'weekly':
        found = _weekly(mutator, stop, skip_mod, moment)
    elif repetition_type == 'monthly':
        found = _monthly(mutator, stop, skip_mod, moment)
    elif repetition_type == 'ndom':
        found = _ndom(mutator, stop, skip_mod, moment)
    elif repetition_type == 'yearly':
        found = _yearly(mutator, stop, skip_mod, moment)
    else:
        found = []
    return [value.date() for value in filter_weekends(weekend, found)]


def total_transactions(repeat_until, repetitions: int, first_date, repetition: dict, today) -> int:
    """How many journals the recurrence will make (meta recurrence_total): 0 when unlimited;
    `repetitions` when counted; else the number of occurrences of `repetition`
    ({'repetition_type','repetition_moment','repetition_skip','weekend'}) from first_date (today when
    NULL) to repeat_until.
    Basis: ``app/Repositories/Recurring/RecurringRepository.php#totalTransactions``.
    """
    if repeat_until is None and int(repetitions) == 0:
        return 0
    if repeat_until is None and int(repetitions) != 0:
        return int(repetitions)
    if repeat_until is not None and int(repetitions) == 0:
        return len(occurrences_in_range(repetition['repetition_type'], repetition['repetition_moment'],
                                        repetition['repetition_skip'], repetition['weekend'],
                                        first_date or today, repeat_until))
    return 0


def recurrence_should_fire(recurrence: dict, journal_count: int, today, force: bool = False) -> bool:
    """Whether the recurring job looks at this recurrence on `today`.

    recurrence: {'active', 'repetitions', 'repeat_until', 'first_date', 'latest_date'} (dates or None);
    journal_count: non-deleted journals of the user with meta recurrence_id = this id.
    False when inactive; when repetitions ≠ 0 and journal_count ≥ repetitions (unless forced); when
    repeat_until < today; when the start (latest_date if ≥ first_date, else first_date) > today; when
    latest_date == today (unless forced).
    Basis: ``app/Jobs/CreateRecurringTransactions.php#validRecurrence/#getStartDate/#hasFiredToday``.
    """
    if not recurrence.get('active'):
        return False
    repetitions = int(recurrence.get('repetitions') or 0)
    if repetitions != 0 and journal_count >= repetitions and not force:
        return False
    repeat_until = recurrence.get('repeat_until')
    if repeat_until is not None and repeat_until < today:
        return False
    start = recurrence['first_date']
    latest = recurrence.get('latest_date')
    if latest is not None and latest >= start:
        start = latest
    if start > today:
        return False
    if not force and latest is not None and latest == today:
        return False
    return True


def due_occurrences(recurrence: dict, repetitions: list, journals_today: int, today, force: bool = False) -> list:
    """For each repetition, the occurrences from first_date to today+2 days that equal today and may
    be created (no journal of this recurrence dated today, unless forced). Returns a list of
    (repetition, date) pairs; each pair makes one transaction group.
    Basis: ``app/Jobs/CreateRecurringTransactions.php#handleRepetitions/#handleOccurrence``.
    """
    result = []
    created_today = journals_today
    for repetition in repetitions:
        dates = occurrences_in_range(repetition['repetition_type'], repetition['repetition_moment'],
                                     repetition['repetition_skip'], repetition['weekend'],
                                     recurrence['first_date'], today + timedelta(days=2))
        for value in dates:
            if value != today:
                continue
            if created_today > 0 and not force:
                continue
            result.append((repetition, value))
            created_today += 1
    return result


def repetition_value_valid(repetition_type: str, moment: str) -> bool:
    """API check of a repetition's moment: daily → ''; monthly → 1..31; ndom → 'n,d' with n 1..5,
    d 1..7; weekly → 1..7; yearly → a Y-m-d date; any other type is invalid.
    Basis: ``app/Validation/RecurrenceValidation.php#validateRepetitionMoment``.
    """
    moment = '' if moment is None else str(moment)
    if repetition_type == 'daily':
        return moment == ''
    if repetition_type == 'monthly':
        return 1 <= _php_int(moment) <= 31
    if repetition_type == 'ndom':
        parts = moment.split(',')
        if len(parts) != 2:
            return False
        return 1 <= _php_int(parts[0]) <= 5 and 1 <= _php_int(parts[1]) <= 7
    if repetition_type == 'weekly':
        return 1 <= _php_int(moment) <= 7
    if repetition_type == 'yearly':
        try:
            datetime.strptime(moment, '%Y-%m-%d')
        except ValueError:
            return False
        return True
    return False


def web_repetition_value_valid(value: str) -> bool:
    """Web form check of 'daily', 'monthly,D', 'ndom,N,D', 'weekly,D', 'yearly,YYYY-MM-DD'.

    Basis: ``app/Rules/ValidRecurrenceRepetitionValue.php#passes``.
    """
    value = str(value)
    if value == 'daily':
        return True
    if value.startswith('monthly'):
        return 0 < _php_int(value[8:]) < 32
    if value.startswith('ndom'):
        parts = value[5:].split(',')
        if len(parts) != 2:
            return False
        nth, dow = _php_int(parts[0]), _php_int(parts[1])
        if nth < 1 or nth > 5:
            return False
        return 0 < dow < 8
    if value.startswith('weekly'):
        return 0 < _php_int(value[7:]) < 8
    if value.startswith('yearly'):
        try:
            datetime.strptime(value[7:], '%Y-%m-%d')
        except ValueError:
            return False
        return True
    return False


def _php_int(text: str) -> int:
    """PHP (int) cast of a string: leading digits (with sign), else 0."""
    text = str(text).strip()
    digits = ''
    for index, char in enumerate(text):
        if char.isdigit() or (index == 0 and char in '+-'):
            digits += char
        else:
            break
    try:
        return int(digits)
    except ValueError:
        return 0
