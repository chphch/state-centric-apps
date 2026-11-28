"""SQLite date/time functions as Grocy's views use them.

All Grocy times are text in server local time: 'YYYY-MM-DD' or
'YYYY-MM-DD HH:MM:SS'. The views call DATETIME(), STRFTIME() and JULIANDAY()
with the modifiers '+N day', '+1 month', 'start of month', 'weekday N' and
'1 days'; these functions do the same on Python datetimes.
"""

from datetime import date, datetime, timedelta

FMT = "%Y-%m-%d %H:%M:%S"
NEVER = "2999-12-31 23:59:59"

_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d")


def parse(text):
    """Read a stored time the way SQLite's date functions do; None when SQLite would give NULL."""
    if text is None:
        return None
    if isinstance(text, datetime):
        return text
    if isinstance(text, date):
        return datetime(text.year, text.month, text.day)
    t = str(text).strip()
    for f in _FORMATS:
        try:
            return datetime.strptime(t, f)
        except ValueError:
            continue
    return None


def fmt(dt):
    """DATETIME() output form: 'YYYY-MM-DD HH:MM:SS' (None stays None)."""
    return dt.strftime(FMT) if dt is not None else None


def now_text(now):
    """DATETIME('now', 'localtime') for a given local datetime."""
    return fmt(now)


def add_days(dt, days):
    """Modifier '+N day' (N may be fractional)."""
    if dt is None or days is None:
        return None
    return dt + timedelta(days=float(days))


def add_months(dt, months):
    """Modifier '+N month': SQLite keeps the day number and lets it overflow into the next month.

    Example: 2019-01-31 '+1 month' is 2019-03-03.
    """
    if dt is None:
        return None
    m0 = dt.month - 1 + int(months)
    y = dt.year + m0 // 12
    m = m0 % 12 + 1
    first = datetime(y, m, 1, dt.hour, dt.minute, dt.second)
    return first + timedelta(days=dt.day - 1)


def start_of_month(dt):
    """Modifier 'start of month': first day of the month at 00:00:00."""
    if dt is None:
        return None
    return datetime(dt.year, dt.month, 1)


def weekday(dt, n):
    """Modifier 'weekday N': move forward 0-6 days to the next day whose weekday is N (Sunday = 0)."""
    if dt is None:
        return None
    sqlite_w = (dt.weekday() + 1) % 7
    return dt + timedelta(days=(int(n) - sqlite_w) % 7)


def julianday(text):
    """JULIANDAY() of a stored time (fractional days); None when unreadable."""
    dt = parse(text)
    if dt is None:
        return None
    epoch = datetime(2000, 1, 1, 12, 0, 0)  # JD 2451545.0
    delta = dt - epoch
    return 2451545.0 + delta.days + delta.seconds / 86400.0


def strftime_week(text):
    """STRFTIME('%Y-%W', day): year and Monday-based week number 00-53; None when unreadable."""
    dt = parse(text)
    if dt is None:
        return None
    return dt.strftime("%Y-%W")


def max_text(values):
    """SQLite MAX() over text values (NULLs ignored); None when there are none."""
    vals = [str(v) for v in values if v is not None]
    return max(vals) if vals else None


def min_text(values):
    """SQLite MIN() over text values (NULLs ignored); None when there are none."""
    vals = [str(v) for v in values if v is not None]
    return min(vals) if vals else None
