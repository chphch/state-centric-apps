"""Workout sessions and logs in wger 2.7: which session a log joins, the day a
session gets from its logs, the session length rule, and the pre-2.7 date/time
fields.

Sessions are dicts {'id', 'routine_id', 'day_id', 'datetime_start',
'datetime_end'} with aware datetimes; logs carry 'date' (aware datetime),
'routine_id', 'slot_entry_id'.
"""

import datetime
from zoneinfo import ZoneInfo

MAX_SESSION_HOURS = 5


def session_for_log(log_date: datetime.datetime, routine_id, sessions: list[dict],
                    max_hours: int = MAX_SESSION_HOURS) -> dict | None:
    """The existing session a log without one joins, or None for "add a new one".

    ``sessions`` are the user's sessions. First a session of the same routine
    (None matches None) whose start <= log_date <= end; else the open session
    (no end) of that routine with the latest start in [log_date - 5 h, log_date].
    Basis: wger/manager/models/log.py#WorkoutLog.assign_session.
    """
    same = [s for s in sessions if s['routine_id'] == routine_id]
    for s in same:
        if s['datetime_end'] is not None and s['datetime_start'] <= log_date <= s['datetime_end']:
            return s
    window = log_date - datetime.timedelta(hours=max_hours)
    open_ones = [s for s in same if s['datetime_end'] is None
                 and window <= s['datetime_start'] <= log_date]
    return max(open_ones, key=lambda s: s['datetime_start'], default=None)


def new_session_for_log(log_date: datetime.datetime, routine_id, slot_entry_day: dict | None) -> dict:
    """The session added for a log that found none: start = the log's date, the
    log's routine, day = the slot entry's day when that day belongs to the same
    routine, else None. ``slot_entry_day`` is {'id', 'routine_id'} or None.
    Basis: wger/manager/models/log.py#WorkoutLog.assign_session."""
    day_id = None
    if slot_entry_day is not None and slot_entry_day['routine_id'] == routine_id:
        day_id = slot_entry_day['id']
    return {'datetime_start': log_date, 'datetime_end': None, 'routine_id': routine_id,
            'day_id': day_id, 'impression': '2', 'notes': None}


def day_from_logs(session: dict, logs_days: list[tuple]) -> int | None:
    """The day a session with day_id NULL gets after a log with a slot entry is
    saved: ``logs_days`` are the distinct (day_id, day_routine_id) of the slot
    entries of the session's logs; exactly one, and of the session's routine,
    gives that day; otherwise None (unchanged).
    Basis: wger/manager/models/log.py#WorkoutLog.save."""
    if session.get('day_id') is not None:
        return None
    distinct = list(dict.fromkeys(logs_days))
    if len(distinct) == 1 and distinct[0][1] == session['routine_id']:
        return distinct[0][0]
    return None


def session_length_ok(start: datetime.datetime, end: datetime.datetime | None,
                      max_hours: int = MAX_SESSION_HOURS) -> bool:
    """Rules manager_workoutsession.R2/R3: no end, or end >= start and at most 5 h later.
    Basis: wger/manager/models/session.py#WorkoutSession.clean."""
    if end is None:
        return True
    return start <= end and end - start <= datetime.timedelta(hours=max_hours)


def local_day(start: datetime.datetime, tz: ZoneInfo) -> datetime.date:
    """The calendar day a session counts for: its start in the owner's zone.
    Basis: wger/manager/models/session.py#WorkoutSession.local_day_in."""
    return start.astimezone(tz).date()


def zone(time_zone: str, instance_zone: str = 'UTC') -> ZoneInfo:
    """The user's zone: profile time_zone, or the instance zone when '' or
    unknown. Basis: wger/core/models/profile.py#UserProfile.zone_info."""
    try:
        return ZoneInfo(time_zone) if time_zone else ZoneInfo(instance_zone)
    except Exception:
        return ZoneInfo(instance_zone)


def compose_legacy(data: dict, stored: dict | None, tz: ZoneInfo,
                   now: datetime.datetime) -> dict:
    """datetime_start/datetime_end from the pre-2.7 fields date (YYYY-MM-DD),
    time_start, time_end (HH:MM[:SS]).

    Missing parts come from the stored session (``stored``, may be None), the
    start time defaults to midnight, an end earlier than the start moves to the
    next day; explicit datetime_start/datetime_end in ``data`` win. Returns the
    two values to store. Basis: wger/manager/api/serializers.py#WorkoutSessionSerializer._translate_legacy_input.
    """
    def parse_date(v):
        return datetime.date.fromisoformat(v) if v else None

    def parse_time(v):
        return datetime.time.fromisoformat(v) if v else None

    local_start = stored['datetime_start'].astimezone(tz) if stored and stored.get('datetime_start') else None
    d = parse_date(data.get('date')) or (local_start.date() if local_start else now.astimezone(tz).date())
    ts = parse_time(data.get('time_start')) if 'time_start' in data else (
        local_start.time() if local_start else datetime.time())
    if 'time_end' in data:
        te = parse_time(data.get('time_end'))
    elif stored and stored.get('datetime_end'):
        te = stored['datetime_end'].astimezone(tz).time()
    else:
        te = None
    out = {}
    out['datetime_start'] = data.get('datetime_start') or datetime.datetime.combine(
        d, ts or datetime.time(), tzinfo=tz)
    if 'datetime_end' in data:
        out['datetime_end'] = data['datetime_end']
    else:
        end = None
        if te:
            end = datetime.datetime.combine(d, te, tzinfo=tz)
            if ts and te < ts:
                end += datetime.timedelta(days=1)
        out['datetime_end'] = end
    return out


def log_values_ok(log: dict) -> bool:
    """Rule manager_workoutlog.R2: repetitions and weight not both NULL; a unit
    for each one given. Basis: wger/manager/models/log.py#WorkoutLog.clean."""
    if log.get('repetitions') is None and log.get('weight') is None:
        return False
    if log.get('repetitions') is not None and log.get('repetitions_unit_id') is None:
        return False
    if log.get('weight') is not None and log.get('weight_unit_id') is None:
        return False
    return True
