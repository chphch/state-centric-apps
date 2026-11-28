"""Recurring-transaction computations of Firefly III v6.0.26 over stored rows.

Dates are ``'YYYY-MM-DD'`` text. Standard library only.
"""

import calendar
import datetime as _dt
import json

WEEKEND_DO_NOTHING = 1
WEEKEND_SKIP_CREATION = 2
WEEKEND_TO_FRIDAY = 3
WEEKEND_TO_MONDAY = 4


def _d(value) -> _dt.date:
    return _dt.date.fromisoformat(str(value)[:10])


def _add_month_overflow(d: _dt.date, months: int) -> _dt.date:
    total = d.year * 12 + d.month - 1 + months
    y, m = divmod(total, 12)
    m += 1
    last = calendar.monthrange(y, m)[1]
    if d.day <= last:
        return _dt.date(y, m, d.day)
    return _dt.date(y, m, last) + _dt.timedelta(days=d.day - last)


def _daily(start, end, skip_mod):
    out, attempts = [], 0
    while start <= end:
        if attempts % skip_mod == 0:
            out.append(start)
        start += _dt.timedelta(days=1)
        attempts += 1
    return out


def _weekly(start, end, skip_mod, moment):
    out, attempts = [], 0
    dow = int(moment or 0)
    iso = start.isoweekday()
    if iso > dow:
        start += _dt.timedelta(weeks=1)
    start += _dt.timedelta(days=dow - start.isoweekday())
    while start <= end:
        if attempts % skip_mod == 0 and end >= start:
            out.append(start)
        attempts += 1
        start += _dt.timedelta(weeks=1)
    return out


def _monthly(start, end, skip_mod, moment):
    out, attempts = [], 0
    dom = int(moment or 0)
    if start.day > dom:
        start = _add_month_overflow(start, 1)
    while start < end:
        last = calendar.monthrange(start.year, start.month)[1]
        start = start.replace(day=min(dom, last)) if dom >= 1 else start
        if attempts % skip_mod == 0 and end >= start:
            out.append(start)
        attempts += 1
        start = _dt.date(start.year, start.month, last) + _dt.timedelta(days=1)
    return out


def _ndom(start, end, skip_mod, moment):
    out, attempts = [], 0
    start = start.replace(day=1)
    nth, dow = (int(x) for x in str(moment).split(","))
    while start <= end:
        # "<nth> <weekday> of <Month> <Year>"
        first = start.replace(day=1)
        offset = (dow - first.isoweekday()) % 7
        day = first + _dt.timedelta(days=offset + 7 * (nth - 1))
        if attempts % skip_mod == 0:
            out.append(day)
        attempts += 1
        last = calendar.monthrange(start.year, start.month)[1]
        start = _dt.date(start.year, start.month, last) + _dt.timedelta(days=1)
    return out


def _yearly(start, end, skip_mod, moment):
    out, attempts, count = [], 0, 0
    m = _d(moment)
    try:
        date = m.replace(year=start.year)
    except ValueError:  # 29 Feb in a non-leap year overflows like Carbon
        date = _dt.date(start.year, 3, 1)
    if start > date:
        date = _add_month_overflow(date, 12)
    obj = date
    while obj <= end and obj >= start and count < 10:
        if attempts % skip_mod == 0:
            out.append(obj)
        obj = _add_month_overflow(obj, 12)
        count += 1
        attempts += 1
    return out


def filter_weekends(weekend: int, dates: list) -> list:
    """Apply the repetition's weekend setting, as ``FiltersWeekends::filterWeekends``.

    1: unchanged. Otherwise weekday dates stay; weekend dates are moved to the
    Friday before (3) or the Monday after (4) or dropped (2); duplicates removed,
    first occurrence kept. Basis: ``app/Support/Repositories/Recurring/FiltersWeekends.php#filterWeekends``.
    """
    if int(weekend) == WEEKEND_DO_NOTHING:
        return [str(x) for x in dates]
    out = []
    for x in dates:
        d = _d(x)
        if d.isoweekday() < 6:
            out.append(d)
            continue
        if int(weekend) == WEEKEND_TO_FRIDAY:
            out.append(d + _dt.timedelta(days=5 - d.isoweekday()))
            continue
        if int(weekend) == WEEKEND_TO_MONDAY:
            out.append(d + _dt.timedelta(days=8 - d.isoweekday()))
            continue
    seen, unique = set(), []
    for d in out:
        if d not in seen:
            seen.add(d)
            unique.append(d.isoformat())
    return unique


def occurrences_in_range(repetition: dict, start: str, end: str) -> list:
    """Dates a repetition fires between start and end, as ``RecurringRepository::getOccurrencesInRange``.

    ``repetition``: ``{'repetition_type', 'repetition_moment', 'repetition_skip', 'weekend'}``.
    Every (skip+1)-th candidate is kept: daily — each day; weekly — the weekday
    ``moment`` (1 = Monday) from the first such day on/after start; monthly — day
    ``moment`` clamped to the month length, starting next month when start's day
    is past it, while the date is before end; ndom — the n-th weekday of each month
    from the start's month; yearly — the ``moment`` month/day each year from start's
    year (next year when already past), at most 10, while within [start, end].
    Then ``filter_weekends``. Basis: ``app/Repositories/Recurring/RecurringRepository.php#getOccurrencesInRange``;
    ``app/Support/Repositories/Recurring/CalculateRangeOccurrences.php``.
    """
    s, e = _d(start), _d(end)
    skip_mod = int(repetition.get("repetition_skip") or 0) + 1
    rtype = repetition["repetition_type"]
    moment = repetition.get("repetition_moment") or ""
    if rtype == "daily":
        dates = _daily(s, e, skip_mod)
    elif rtype == "weekly":
        dates = _weekly(s, e, skip_mod, moment)
    elif rtype == "monthly":
        dates = _monthly(s, e, skip_mod, moment)
    elif rtype == "ndom":
        dates = _ndom(s, e, skip_mod, moment)
    elif rtype == "yearly":
        dates = _yearly(s, e, skip_mod, moment)
    else:
        dates = []
    return filter_weekends(int(repetition.get("weekend") or 1), [x.isoformat() for x in dates])


def total_transactions(recurrence: dict, repetition: dict) -> int:
    """``recurrence_total`` meta: 0 (no end), the count, or the number of occurrences until ``repeat_until``.

    Basis: ``app/Repositories/Recurring/RecurringRepository.php#totalTransactions``.
    """
    reps = int(recurrence.get("repetitions") or 0)
    until = recurrence.get("repeat_until")
    if until is None and reps == 0:
        return 0
    if until is None and reps != 0:
        return reps
    if until is not None and reps == 0:
        return len(occurrences_in_range(repetition, recurrence.get("first_date"), until))
    return 0


def recurrence_due(recurrence: dict, date: str, journal_count: int, force: bool = False) -> bool:
    """Whether the cron considers a recurrence on ``date``, as ``CreateRecurringTransactions::validRecurrence``.

    It must be active; when it has a count, fewer live journals than the count
    (unless forced); ``repeat_until`` not before the date; its start (``latest_date``
    when ≥ ``first_date``, else ``first_date``) not after the date; and not already
    fired today (``latest_date`` = date) unless forced.
    Basis: ``app/Jobs/CreateRecurringTransactions.php#validRecurrence``.
    """
    d = _d(date)
    if not recurrence.get("active"):
        return False
    reps = int(recurrence.get("repetitions") or 0)
    if reps != 0 and journal_count >= reps and not force:
        return False
    if recurrence.get("repeat_until") and _d(recurrence["repeat_until"]) < d:
        return False
    start = _d(recurrence["first_date"])
    latest = recurrence.get("latest_date")
    if latest and _d(latest) >= start:
        start = _d(latest)
    if start > d:
        return False
    if not force and latest and _d(latest) == d:
        return False
    return True


def occurrence_needed(occurrence: str, run_date: str, journals_on_date: int, created_previously: bool, force: bool = False) -> bool:
    """Whether an occurrence makes a group: it is the run date and (unless forced) no journal exists for it.

    ``journals_on_date``: live journals with meta ``recurrence_id`` of this recurrence
    dated that day; ``created_previously``: some journal of it has meta
    ``recurrence_date`` equal to ``"<date> 00:00:00"``.
    Basis: ``app/Jobs/CreateRecurringTransactions.php#handleOccurrence``; ``app/Repositories/Recurring/RecurringRepository.php#createdPreviously``; ``#getJournalCount``.
    """
    if _d(occurrence) != _d(run_date):
        return False
    if journals_on_date > 0 and not force:
        return False
    if created_previously and not force:
        return False
    return True


def recurrence_split(recurrence: dict, first: dict, rt: dict, rt_meta: dict, index: int, date: str,
                     total: int, count: int, rule_text: str) -> dict:
    """One split the cron sends to the group factory, as ``CreateRecurringTransactions::getTransactionData``.

    ``first``: the recurrence's first transaction (its description is used for every
    split); ``rt``: this recurrence transaction; ``rt_meta``: its meta by name;
    ``rule_text``: the translated note ``Created from recurring transaction "<title>" (#<id>)``.
    Type = the first transaction's type when set, else the recurrence's type (lower case).
    Basis: ``app/Jobs/CreateRecurringTransactions.php#getTransactionData``; ``app/Repositories/Recurring/RecurringRepository.php#getBudget``;
    ``#getCategoryId``; ``#getCategoryName``; ``#getTags``; ``#getPiggyBank``; ``#getBillId``.
    """
    budget = int(rt_meta.get("budget_id") or 0) or None
    category_id = int(rt_meta["category_id"]) if rt_meta.get("category_id") not in (None, "") else None
    tags = json.loads(rt_meta["tags"]) if rt_meta.get("tags") else []
    return {
        "type": (first.get("type") or recurrence["type"]).lower(),
        "date": date, "currency_id": int(rt["transaction_currency_id"]), "currency_code": None,
        "description": first["description"], "amount": rt["amount"],
        "budget_id": budget, "budget_name": None,
        "category_id": category_id, "category_name": rt_meta.get("category_name") or None,
        "source_id": rt["source_id"], "source_name": None,
        "destination_id": rt["destination_id"], "destination_name": None,
        "foreign_currency_id": rt.get("foreign_currency_id"), "foreign_currency_code": None,
        "foreign_amount": rt.get("foreign_amount"), "reconciled": False, "identifier": index,
        "recurrence_id": int(recurrence["id"]), "order": index, "notes": rule_text, "tags": tags,
        "piggy_bank_id": int(rt_meta["piggy_bank_id"]) if rt_meta.get("piggy_bank_id") else None,
        "piggy_bank_name": None,
        "bill_id": int(rt_meta["bill_id"]) if rt_meta.get("bill_id") else None, "bill_name": None,
        "recurrence_total": total, "recurrence_count": count, "recurrence_date": date,
    }
