"""The day sequence of a routine in wger 2.7: which training day falls on which
date, and in which iteration (pass through the cycle of days).
"""

import datetime


def date_sequence(start: datetime.date, end: datetime.date, days: list[dict],
                  session_days: dict[int, set], today: datetime.date,
                  fit_in_week: bool) -> list[dict]:
    """The sequence the routine shows in its calendar, display and gym views.

    ``days`` are the routine's days ordered by ``order``, each a dict with
    'id' and 'need_logs_to_advance'. ``session_days`` maps a day id to the set
    of local calendar days (in the owner's time zone) of the owner's sessions
    that name that day. ``today`` is the owner's local today.

    Walks from ``start`` to ``end``: the first date shows the first day; on
    each following date the cycle advances one day unless the current day needs
    logs to advance, has no session on the previous date, and the date is not
    after today. When ``fit_in_week`` is set, the number of days is not a
    multiple of 7 and the cycle just wrapped to the first day, the rest of the
    week up to Sunday is filled with empty entries (day None) before the cycle
    restarts on Monday. Returns a list of {'date', 'day_id', 'iteration'}; the
    iteration of a day counts how often the cycle reached it (starting at 1).

    Basis: wger/manager/models/routine.py#Routine.date_sequence.
    """
    if not days:
        return []
    nr = len(days)
    counter = {d['id']: 1 for d in days}
    sequence = []
    is_first = True
    idx = 0
    current = start
    while current <= end:
        day = days[idx]
        previous = current - datetime.timedelta(days=1)
        has_session = previous in session_days.get(day['id'], set())
        can_proceed = (not day['need_logs_to_advance']) or has_session or current > today
        wrapped = False
        if can_proceed and not is_first:
            counter[day['id']] += 1
            idx = (idx + 1) % nr
            wrapped = idx == 0
            day = days[idx]
        if fit_in_week and nr % 7 != 0 and wrapped:
            days_to_monday = 7 - current.weekday()
            for i in range(days_to_monday):
                placeholder = current + datetime.timedelta(days=i)
                if placeholder > end:
                    break
                sequence.append({'date': placeholder, 'day_id': None,
                                 'iteration': counter[day['id']] - 1})
            current += datetime.timedelta(days=days_to_monday)
            if current > end:
                continue
        sequence.append({'date': current, 'day_id': day['id'], 'iteration': counter[day['id']]})
        current += datetime.timedelta(days=1)
        is_first = False
    return sequence


def entry_for_date(sequence: list[dict], date: datetime.date) -> dict | None:
    """The sequence entry of ``date`` or None. Basis: wger/manager/models/routine.py#Routine.data_for_day."""
    for item in sequence:
        if item['date'] == date:
            return item
    return None


def entries_for_iteration(sequence: list[dict], iteration: int | None,
                          today: datetime.date) -> list[dict]:
    """The entries of one iteration: the given one, else today's, else 1 (used
    by the PDF exports). Basis: wger/manager/models/routine.py#Routine.data_for_iteration."""
    if iteration is None:
        for item in sequence:
            if item['date'] == today:
                iteration = item['iteration']
                break
    if iteration is None:
        iteration = 1
    return [item for item in sequence if item['iteration'] == iteration]


def copy_dates(original_start: datetime.date, original_end: datetime.date,
               today: datetime.date) -> tuple[datetime.date, datetime.date]:
    """Start and end of a copied routine: today and today + (end - start).
    Basis: wger/manager/views/routine.py#copy_routine."""
    return today, today + (original_end - original_start)


def routine_dates_ok(start: datetime.date, end: datetime.date, max_days: int = 120) -> bool:
    """Rule manager_routine.R2: start not after end, span at most 120 days.
    Basis: wger/manager/api/serializers.py#RoutineSerializer.validate."""
    return start <= end and (end - start).days <= max_days
