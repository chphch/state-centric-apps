"""Recurring-transaction schedule of Firefly III v6.7.9.

Dates are 'YYYY-MM-DD': the date part of recurrences.first_date / repeat_until / latest_date
(stored as 'YYYY-MM-DD HH:MM:SS' text at 00:00:00; the stored text may be passed, only its date
part is read) and recurrences_repetitions.repetition_moment text.
"""

from __future__ import annotations

import calendar
import datetime as _dt
from typing import Iterable, List, Mapping, Optional

__all__ = [
    "occurrences_in_range",
    "filter_weekends",
    "total_transactions",
    "recurrence_runs_today",
    "occurrence_is_due",
]

WEEKEND_DO_NOTHING, WEEKEND_SKIP_CREATION, WEEKEND_TO_FRIDAY, WEEKEND_TO_MONDAY = 1, 2, 3, 4


def _d(value: str) -> _dt.date:
    return _dt.date.fromisoformat(str(value)[:10])


def _add_month_overflow(day: _dt.date) -> _dt.date:
    year, month = (day.year + (day.month // 12), day.month % 12 + 1)
    return _dt.date(year, month, 1) + _dt.timedelta(days=day.day - 1)


def _nth_weekday(year: int, month: int, nth: int, weekday_iso: int) -> _dt.date:
    # PHP strtotime("<nth> <Weekday> of <Month> <Year>"): the nth such weekday counted from the 1st;
    # a 'fifth' that does not exist rolls into the next month.
    first = _dt.date(year, month, 1)
    offset = (weekday_iso - first.isoweekday()) % 7
    return first + _dt.timedelta(days=offset + 7 * (nth - 1))


def occurrences_in_range(repetition_type: str, moment: str, skip: int, weekend: int,
                         start: str, end: str) -> List[str]:
    """Dates a repetition fires between start and end (inclusive), after the weekend filter.

    Basis: app/Repositories/Recurring/RecurringRepository.php#getOccurrencesInRange and
    app/Support/Repositories/Recurring/CalculateRangeOccurrences.php (skipMod = skip + 1, every
    skipMod-th candidate is kept):
    - daily: every day from start.
    - weekly: moment = ISO weekday 1..7; when start's weekday is past it, jump a week; then move to
      that weekday; weekly steps while <= end.
    - monthly: moment = day 1..31; when start.day > moment, Carbon addMonth (overflow); while < end,
      set day = min(moment, days in month), step to the 1st of the next month.
    - ndom: moment 'n,d'; from the start of start's month while <= end: the n-th weekday d of the month.
    - yearly: moment 'Y-m-d', moved into start's year (+1 year when before start); while <= end and
      >= start, at most 10 years.
    Then filter_weekends.
    """
    begin = _d(start)
    stop = _d(end)
    skip_mod = int(skip) + 1
    found: List[_dt.date] = []
    attempts = 0
    if repetition_type == "daily":
        cur = begin
        while cur <= stop:
            if attempts % skip_mod == 0:
                found.append(cur)
            cur += _dt.timedelta(days=1)
            attempts += 1
    elif repetition_type == "weekly":
        dow = int(moment)
        cur = begin
        if cur.isoweekday() > dow:
            cur += _dt.timedelta(weeks=1)
        cur += _dt.timedelta(days=dow - cur.isoweekday())
        while cur <= stop:
            if attempts % skip_mod == 0:
                found.append(cur)
            attempts += 1
            cur += _dt.timedelta(weeks=1)
    elif repetition_type == "monthly":
        dom = int(moment)
        cur = begin
        if cur.day > dom:
            cur = _add_month_overflow(cur)
        while cur < stop:
            dim = calendar.monthrange(cur.year, cur.month)[1]
            cur = cur.replace(day=min(dom, dim))
            if attempts % skip_mod == 0 and stop >= cur:
                found.append(cur)
            attempts += 1
            last = calendar.monthrange(cur.year, cur.month)[1]
            cur = cur.replace(day=last) + _dt.timedelta(days=1)
    elif repetition_type == "ndom":
        nth, dow = (int(p) for p in moment.split(",")[:2])
        cur = begin.replace(day=1)
        while cur <= stop:
            candidate = _nth_weekday(cur.year, cur.month, nth, dow)
            if attempts % skip_mod == 0:
                found.append(candidate)
            attempts += 1
            last = calendar.monthrange(cur.year, cur.month)[1]
            cur = cur.replace(day=last) + _dt.timedelta(days=1)
    elif repetition_type == "yearly":
        base = _d(moment)
        try:
            date = base.replace(year=begin.year)
        except ValueError:  # Feb 29 in a non-leap year: Carbon overflows to Mar 1
            date = _dt.date(begin.year, 3, 1)
        if begin > date:
            try:
                date = date.replace(year=date.year + 1)
            except ValueError:
                date = _dt.date(date.year + 1, 3, 1)
        count = 0
        while begin <= date <= stop and count < 10:
            if attempts % skip_mod == 0:
                found.append(date)
            try:
                date = date.replace(year=date.year + 1)
            except ValueError:
                date = _dt.date(date.year + 1, 3, 1)
            count += 1
            attempts += 1
    return filter_weekends(int(weekend), [d.isoformat() for d in found])


def filter_weekends(weekend: int, dates: Iterable[str]) -> List[str]:
    """Apply the repetition's weekend setting.

    Basis: app/Support/Repositories/Recurring/FiltersWeekends.php: 1 keep all; otherwise weekday dates
    are kept, weekend dates are dropped (2), moved back to Friday (3) or forward to Monday (4);
    duplicates removed keeping the first.
    """
    dates = list(dates)
    if weekend == WEEKEND_DO_NOTHING:
        return dates
    out: List[str] = []
    for text in dates:
        day = _d(text)
        if day.isoweekday() < 6:
            out.append(day.isoformat())
            continue
        if weekend == WEEKEND_TO_FRIDAY:
            out.append((day + _dt.timedelta(days=5 - day.isoweekday())).isoformat())
            continue
        if weekend == WEEKEND_TO_MONDAY:
            out.append((day + _dt.timedelta(days=8 - day.isoweekday())).isoformat())
    unique: List[str] = []
    for text in out:
        if text not in unique:
            unique.append(text)
    return unique


def total_transactions(recurrence: Mapping, repetition: Mapping) -> int:
    """Expected number of transactions (journal meta recurrence_total).

    Basis: app/Repositories/Recurring/RecurringRepository.php#totalTransactions: no repeat_until and
    repetitions 0 -> 0; repetitions > 0 -> repetitions; repeat_until and repetitions 0 -> number of
    occurrences from first_date to repeat_until.
    """
    until = recurrence.get("repeat_until")
    reps = int(recurrence.get("repetitions") or 0)
    if until is None and reps == 0:
        return 0
    if until is None:
        return reps
    if reps == 0:
        return len(occurrences_in_range(repetition["repetition_type"], repetition["repetition_moment"],
                                        int(repetition["repetition_skip"]), int(repetition["weekend"]),
                                        recurrence["first_date"], until))
    return 0


def recurrence_runs_today(recurrence: Mapping, created_count: int, today: str, force: bool = False) -> bool:
    """Whether the daily job considers a recurrence at all.

    Basis: app/Jobs/CreateRecurringTransactions.php#validRecurrence: active; when repetitions > 0, fewer
    journals with meta recurrence_id than repetitions (unless forced); repeat_until not before today;
    start (latest_date when >= first_date, else first_date) not after today; latest_date not today
    (unless forced). Soft-deleted recurrences are not considered.
    """
    if recurrence.get("deleted_at") or not recurrence.get("active"):
        return False
    reps = int(recurrence.get("repetitions") or 0)
    if reps != 0 and created_count >= reps and not force:
        return False
    day = _d(today)
    if recurrence.get("repeat_until") and _d(recurrence["repeat_until"]) < day:
        return False
    first = _d(recurrence["first_date"])
    latest: Optional[_dt.date] = _d(recurrence["latest_date"]) if recurrence.get("latest_date") else None
    start = latest if latest is not None and latest >= first else first
    if start > day:
        return False
    if not force and latest is not None and latest == day:
        return False
    return True


def occurrence_is_due(occurrence: str, today: str, journals_today: int, created_previously: bool,
                      force: bool = False) -> bool:
    """Whether a group is created for one occurrence.

    Basis: app/Jobs/CreateRecurringTransactions.php#handleOccurrence: the occurrence equals today; no
    journal of the recurrence dated today (unless forced); no journal with meta recurrence_date equal to
    this date (unless forced). Occurrences come from occurrences_in_range(first_date, today + 2 days).
    """
    if _d(occurrence) != _d(today):
        return False
    if journals_today > 0 and not force:
        return False
    if created_previously and not force:
        return False
    return True
