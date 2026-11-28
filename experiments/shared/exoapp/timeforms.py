"""Times as the agent reads and writes them (the user's local wall-clock text) and as the app stores them (a time
column's stored form, schema.TimeSpec), and the clock the layer runs on.

The agent's tables show each time as text in the user's zone, the zone the layer is built for, never the zone of
the machine it runs on (../../../REQUIREMENTS.md, section 평가, the line on dates and times):

    a day alone        'YYYY-MM-DD'
    a day and a time   'YYYY-MM-DD HH:MM'       (kind 'day or moment')
    a moment           'YYYY-MM-DD HH:MM:SS'    (kind 'moment'; when written, the seconds may be left out)
    none               the stored none value itself (0 or NULL)

and take a write in the same forms ('' and 0 also mean none). These are the forms of Tasks.org's hand-written
layer (../../conversion/tasksorg/exoapp_tasksorg.py, local_text and stored_ms): a day alone in epoch
milliseconds is stored at the column's `day at` time, a day and a time at HH:MM plus the `moment at` seconds that
mark it, and a time in a summer-time gap moves forward by the gap while a repeated hour takes its first offset,
as the app's own conversion does (tasksorg_dates._at). The same text reads the same, so check SQL written over
those tables (substr(dueDate, 1, 10), date(time), dueDate != '0') reads these tables as it did.

The layer's SQL calls these through functions every connection registers (register): exoapp_local,
exoapp_stored and exoapp_time_ok with a column's spec as JSON, exoapp_now(<stored form>) for "now" in a stored
form, and exoapp_uuid('v4' | 'v7'). SQL's own date functions read a frozen 'now' (freeze_time), in local time
on the agent's connections.
"""
from __future__ import annotations

import atexit
import json
import re
import secrets
import sqlite3
import threading
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

UTC = timezone.utc  # noqa: UP017 - casablanca's system Python is 3.10
EPOCH_FORMS = {"epoch ms": 1000, "epoch s": 1}
UTC_TEXT = "ISO 8601 text in UTC"
LOCAL_TEXT = "ISO 8601 text in local time"
FORMS = (*EPOCH_FORMS, UTC_TEXT, LOCAL_TEXT)
_LOCAL_INPUT = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?")
_DAY_TEXT = re.compile(r"\d{4}-\d{2}-\d{2}")
# How the agent's docs name each kind's local text (exoapp_tasksorg._FORMS).
AGENT_FORMS = {"day": "'YYYY-MM-DD'",
               "day or moment": "'YYYY-MM-DD' for a day, 'YYYY-MM-DD HH:MM' for a day and a time",
               "moment": "'YYYY-MM-DD HH:MM:SS' (the seconds may be left out)"}


@lru_cache(maxsize=None)
def spec_of(text: str) -> dict[str, Any]:
    """A column's spec from its JSON (schema.TimeSpec.json)."""
    return json.loads(text)


def spec_problems(spec: dict[str, Any]) -> list[str]:
    """What keeps the layer from storing a time column's values: an integer form holding a day alone needs the
    local time a day is stored at, which the guide's type has no place for (README.md, the proposed `day at`)."""
    if spec["form"] in EPOCH_FORMS and spec["kind"] in ("day", "day or moment") and spec.get("day_at") is None:
        return [f"a day alone in {spec['form']} needs the local time the app stores it at: write `day at HH:MM`"
                + (" and `moment at :SS` (the seconds that mark a time)" if spec["kind"] == "day or moment" else "")
                + " in the type (a proposed addition; parse with extensions)"]
    return []


def _at(zone: ZoneInfo, on: date, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    """A wall-clock time in `zone`: in a summer-time gap it moves forward by the gap, and a repeated hour takes its
    first, earlier offset (fold 0), as kotlinx's LocalDateTime.toInstant does (tasksorg_dates._at)."""
    instant = int(datetime(on.year, on.month, on.day, hour, minute, second, tzinfo=zone).timestamp())
    return datetime.fromtimestamp(instant, zone)


def _parse_iso(text: str, utc: bool, zone: ZoneInfo) -> datetime | None:
    try:
        dt = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC if utc else zone)
    return dt


def to_local(value: Any, spec: dict[str, Any], zone: ZoneInfo) -> Any:
    """A stored time as the agent's tables show it; none, NULL and anything that is not a stored time stay as
    they are."""
    if value is None or isinstance(value, bool):
        return value
    form, kind = spec["form"], spec["kind"]
    if form in EPOCH_FORMS:
        if not isinstance(value, int) or value <= 0:
            return value
        unit = EPOCH_FORMS[form]
        when = datetime.fromtimestamp(value // unit, zone)
        if kind == "moment":
            return when.strftime("%Y-%m-%d %H:%M:%S")
        if kind == "day":
            return when.strftime("%Y-%m-%d")
        if spec.get("mark") is not None:  # a time of day is marked by a seconds part
            timed = value % (60 * unit) != 0
        else:
            timed = (when.hour, when.minute, when.second) != tuple(spec.get("day_at") or (0, 0, 0)) \
                or value % unit != 0
        return when.strftime("%Y-%m-%d %H:%M" if timed else "%Y-%m-%d")
    if not isinstance(value, str):
        return value
    text = value.strip()
    if _DAY_TEXT.fullmatch(text):  # a day alone is kept as the day
        return text
    when = _parse_iso(text, form == UTC_TEXT, zone)
    if when is None:
        return value
    local = when.astimezone(zone)
    return local.strftime({"day": "%Y-%m-%d", "moment": "%Y-%m-%d %H:%M:%S"}.get(kind, "%Y-%m-%d %H:%M"))


def _from_local(text: str, spec: dict[str, Any], zone: ZoneInfo) -> Any:
    """Local text in the stored form, or None when it is not a local time the column takes."""
    match = _LOCAL_INPUT.fullmatch(text)
    if not match:
        return None
    year, month, day, hour, minute, second = (int(g) if g is not None else None for g in match.groups())
    form, kind = spec["form"], spec["kind"]
    if kind == "day" and hour is not None:
        return None
    try:
        on = date(year, month, day)
        if form in EPOCH_FORMS:
            if hour is None:  # a day; for a moment, its start (as Tasks.org's layer takes it)
                at = _at(zone, on, *(spec.get("day_at") or (0, 0, 0))) if kind != "moment" else _at(zone, on)
            elif kind == "day or moment":
                at = _at(zone, on, hour, minute, spec.get("mark") or 0)
            else:
                at = _at(zone, on, hour, minute, second or 0)
            return int(at.timestamp()) * EPOCH_FORMS[form]
        if hour is None and kind != "moment":
            return on.isoformat()
        at = _at(zone, on, hour or 0, minute or 0, second or 0)
        if form == UTC_TEXT:
            return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return at.strftime("%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def time_ok(value: Any, spec: dict[str, Any], zone: ZoneInfo) -> bool:
    """Whether a value written to the agent's tables is a time the column takes: local text in its kind's form,
    or none ('', '0', 0, NULL)."""
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return value == 0
    if not isinstance(value, str):
        return False
    text = value.strip()
    return text in ("", "0") or _from_local(text, spec, zone) is not None


def to_stored(value: Any, spec: dict[str, Any], zone: ZoneInfo, update: bool) -> Any:
    """A value written to the agent's tables in the stored form. NULL stays NULL in a new row (the column is left
    out, so its default applies) and is none in a change; '', '0' and 0 are none."""
    none = spec.get("none")
    if value is None:
        return none if update else None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    if isinstance(value, (int, float)):
        return none if value == 0 else None
    text = value.strip()
    if text in ("", "0"):
        return none
    return _from_local(text, spec, zone)


def now_value(form: str, now_utc: str, zone: ZoneInfo) -> Any:
    """'now' (SQLite's UTC text) in a stored form."""
    at = datetime.fromisoformat(now_utc).replace(tzinfo=UTC)
    if form == "epoch ms":
        return round(at.timestamp() * 1000)
    if form == "epoch s":
        return int(at.timestamp())
    if form == UTC_TEXT:
        return at.strftime("%Y-%m-%dT%H:%M:%S.") + f"{at.microsecond // 1000:03d}Z"
    if form == LOCAL_TEXT:
        return at.astimezone(zone).strftime("%Y-%m-%dT%H:%M:%S")
    raise ValueError(f"exoapp_now: no stored form {form!r}; one of {', '.join(FORMS)}")


_TIME_OF_DAY = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?")


def day_value(form: str, at: Any, days: Any, now_utc: str, zone: ZoneInfo) -> Any:
    """exoapp_day(form, at, days): the user's local day `days` days from today (0 today, 1 tomorrow, -1 yesterday)
    at the local time of day `at` ('HH:MM' or 'HH:MM:SS'; NULL for the day's start), in the stored form `form`.
    A time in a summer-time gap moves forward by the gap, as _at does."""
    if form not in FORMS:
        raise ValueError(f"exoapp_day: no stored form {form!r}; one of {', '.join(FORMS)}")
    hour = minute = second = 0
    if at is not None:
        m = _TIME_OF_DAY.fullmatch(str(at).strip())
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59 or int(m.group(3) or 0) > 59:
            raise ValueError(f"exoapp_day: the time of day is 'HH:MM' or 'HH:MM:SS', not {at!r}")
        hour, minute, second = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if isinstance(days, bool) or not isinstance(days, int):
        raise ValueError(f"exoapp_day: the days from today are a whole number, not {days!r}")
    today = datetime.fromisoformat(now_utc).replace(tzinfo=UTC).astimezone(zone).date()
    when = _at(zone, today + timedelta(days=days), hour, minute, second)
    if form in EPOCH_FORMS:
        return int(when.timestamp()) * EPOCH_FORMS[form]
    if form == UTC_TEXT:
        return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return when.strftime("%Y-%m-%dT%H:%M:%S")


def local_now(now_utc: str, zone: ZoneInfo) -> str:
    """SQLite's UTC 'now' text as the user's local wall-clock time, in the same form."""
    return datetime.fromisoformat(now_utc).replace(tzinfo=UTC).astimezone(zone).strftime("%Y-%m-%d %H:%M:%S")


def utc_text(local: datetime, zone: ZoneInfo) -> str:
    """A wall-clock time where the user lives as SQLite's UTC 'now' text."""
    if local.tzinfo is None:
        local = local.replace(tzinfo=zone)
    return local.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _uuid7(now_ms: int) -> str:
    raw = bytearray(now_ms.to_bytes(6, "big") + secrets.token_bytes(10))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


_TIME_FUNCTIONS = ("date", "time", "datetime", "julianday", "unixepoch", "strftime")
_CURRENT = {"current_date": "date", "current_time": "time", "current_timestamp": "datetime"}
_ZONE_MODIFIERS = ("localtime", "utc")
_HELPERS = threading.local()
_OPEN: list[sqlite3.Connection] = []


def _helper() -> sqlite3.Connection:
    """An in-memory connection that runs SQLite's own date functions, one per thread, kept for the thread's life
    rather than opened for every connection of the layer, and closed when Python exits."""
    con = getattr(_HELPERS, "con", None)
    if con is None:
        con = _HELPERS.con = sqlite3.connect(":memory:", check_same_thread=False)
        _OPEN.append(con)
    return con


atexit.register(lambda: [c.close() for c in _OPEN])


def freeze_time(con: sqlite3.Connection, now_utc: str, zone: ZoneInfo, local: bool) -> None:
    """Every 'now' on `con` is `now_utc`; the rest is SQLite's own function (exoapp_tasksorg.freeze_time). With
    `local`, as on the agent's connections, SQL's 'now' is that moment in the user's local time and the
    'localtime' and 'utc' modifiers change nothing, since every time in the agent's tables is local already."""
    shown = local_now(now_utc, zone) if local else now_utc

    def with_frozen_now(name: str) -> Callable[..., Any]:
        def fn(*args: Any) -> Any:
            values = [shown if isinstance(a, str) and a.strip().lower() == "now" else a for a in args
                      if not (local and isinstance(a, str) and a.strip().lower() in _ZONE_MODIFIERS)]
            if not values and name != "strftime":  # date() with no argument means now
                values = [shown]
            return _helper().execute(f"SELECT {name}({', '.join('?' * len(values))})", values).fetchone()[0]

        return fn

    for name in _TIME_FUNCTIONS:
        con.create_function(name, -1, with_frozen_now(name))
    for name, base in _CURRENT.items():
        con.create_function(name, 0, lambda base=base: _helper().execute(f"SELECT {base}(?)", (shown,)).fetchone()[0])


def register(con: sqlite3.Connection, *, zone: ZoneInfo, now_utc: str, local: bool) -> None:
    """The layer's SQL functions on `con`, at the frozen `now_utc` in `zone`."""
    con.create_function("exoapp_local", 2, lambda v, s: to_local(v, spec_of(s), zone), deterministic=True)
    con.create_function("exoapp_stored", 3, lambda v, s, u: to_stored(v, spec_of(s), zone, bool(u)),
                        deterministic=True)
    con.create_function("exoapp_time_ok", 2, lambda v, s: int(time_ok(v, spec_of(s), zone)), deterministic=True)
    con.create_function("exoapp_now", 1, lambda form: now_value(str(form), now_utc, zone))
    con.create_function("exoapp_day", 3, lambda form, at, days: day_value(str(form), at, days, now_utc, zone))

    def new_uuid(version: Any) -> str:
        if version == "v4":
            return str(uuid.uuid4())
        if version == "v7":
            return _uuid7(now_value("epoch ms", now_utc, zone))
        raise ValueError(f"exoapp_uuid takes 'v4' or 'v7', not {version!r}")

    con.create_function("exoapp_uuid", 1, new_uuid)
    freeze_time(con, now_utc, zone, local)


# The layer's own functions: compiled SQL may call these, plain SQL readers do not have them.
FUNCTIONS = ("exoapp_local", "exoapp_stored", "exoapp_time_ok", "exoapp_now", "exoapp_day", "exoapp_uuid")
