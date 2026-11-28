"""Date handling of Zotero 1.0.1, over values in their stored form.

Stored forms (see the state schema):
  * multipart date (itemData values of the base field `date`: date, issueDate, dateDecided,
    dateEnacted): ``'YYYY-MM-DD <what the user typed>'``, month/day ``00`` when unknown,
    year ``0000`` when unknown.
  * SQL datetime in UTC (items.dateAdded/dateModified, accessDate, annotations.dateModified):
    ``'YYYY-MM-DD HH:MM:SS'``.

Basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date, xpcom/schema.js#_updateFailsafeSchema,
xpcom/data_access.js#Zotero.Item.prototype.setField, itemPane.js#hideEditor.
Standard library only.
"""

import datetime
import re

# --- regular expressions copied from xpcom/zotero.js#Zotero.Date ---------------------------

# JS \b is ASCII-only, hence re.ASCII.
_SLASH_RE = re.compile(
    r"^(.*?)\b([0-9]{1,4})(?:([\-/.年])([0-9]{1,2}))?(?:([\-/.月])([0-9]{1,4}))?\b(.*?)$",
    re.ASCII,
)
_YEAR_RE = re.compile(
    r"^(.*?)\b((?:circa |around |about |c\.? ?)?[0-9]{1,4}"
    r"(?: ?B\.? ?C\.?(?: ?E\.?)?| ?C\.? ?E\.?| ?A\.? ?D\.?)|[0-9]{3,4})\b(.*?)$",
    re.ASCII | re.IGNORECASE,
)
_MULTIPART_RE = re.compile(r"^[0-9]{4}\-[0-9]{2}\-[0-9]{2} ")
_SQLDATE_RE = re.compile(r"^[0-9]{4}\-[0-9]{2}\-[0-9]{2}")
_SQLDATETIME_RE = re.compile(
    r"^[0-9]{4}\-[0-9]{2}\-[0-9]{2} ([0-1][0-9]|[2][0-3]):([0-5][0-9]):([0-5][0-9])"
)

# The month list in Zotero.Date.strToDate is
#   ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', + 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
# where `+ 'Aug'` is a unary plus that turns 'Aug' into NaN. The regexp therefore contains the
# alternative "NaN" instead of "Aug", and August is never recognised by name.
_MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "NaN", "Sep", "Oct", "Nov", "Dec"]

# zotero.properties (en-US) date.daySuffixes = "st, nd, rd, th"
DAY_SUFFIXES_EN = "st, nd, rd, th"

# Countries whose dates are read month-first (Zotero.Date.strToDate)
_MDY_COUNTRIES = ("US", "FM", "PW", "PH")


def _js_int(s):
    """parseInt(s, 10) for the digit strings the regexps capture."""
    return int(s, 10)


def _truthy(v):
    """JS truthiness for the values strToDate juggles (None, '', 0 are false)."""
    return v not in (None, "", 0)


def _js_mod(a, b):
    """JS % (sign follows the dividend)."""
    return a - b * int(a / b)


def str_to_date(string, locale="en-US", extra_months=None, day_suffixes=DAY_SUFFIXES_EN,
                today_year=None):
    """Split free text into year, month (0-based), day and the remaining part.

    Returns a dict with any of the keys 'year', 'month', 'day', 'part' (missing keys are what
    JS leaves undefined). 'year' may be a string such as '300 BC' or 'circa 1900' when found by
    the year regexp.

    Arguments: `locale` is Zotero.locale (e.g. 'en-US'; the country after the dash decides
    month/day order for numeric dates); `extra_months` are the short month names of the
    bibliography locale, added when that locale is not en-US (Zotero.CSL.Global.getMonthStrings);
    `day_suffixes` is the localized string date.daySuffixes; `today_year` is the current year used
    to expand two-digit years (defaults to today).

    Basis: chrome/content/zotero/xpcom/zotero.js#Zotero.Date.strToDate, reproduced with its
    quirks: only the first run of whitespace is collapsed; 'Aug' is missing from the month names
    (see _MONTHS_EN); a month name at the end of the text leaves the JS value `undefined`
    concatenated into the part ("undefined"); an unknown localized month gives month -1.
    """
    date = {}
    if not string:
        return date
    string = str(string)
    string = re.sub(r"^\s+", "", string)
    string = re.sub(r"\s+$", "", string)
    string = re.sub(r"\s+", " ", string, count=1)

    m = _SLASH_RE.match(string)
    if m and (not m.group(5) or m.group(3) == m.group(5)
              or (m.group(3) == "年" and m.group(5) == "月")) \
            and ((m.group(2) and m.group(4) and m.group(6))
                 or (not m.group(1) and not m.group(7))):
        g2, g3, g4, g6 = m.group(2), m.group(3), m.group(4), m.group(6)
        if len(g2) in (3, 4) or g3 == "年":
            year, month, day = g2, g4, g6
        else:
            year = g6
            country = locale[3:]
            if country in _MDY_COUNTRIES:
                month, day = g2, g4
            else:
                month, day = g4, g2
        if _truthy(year):
            year = _js_int(year)
        if _truthy(day):
            day = _js_int(day)
        if _truthy(month):
            month = _js_int(month)
            if month > 12:
                month, day = day, month
        if (not _truthy(month) or month <= 12) and (not _truthy(day) or day <= 31):
            if _truthy(year) and year < 100:
                if today_year is None:
                    today_year = datetime.date.today().year
                two = today_year % 100
                century = today_year - two
                year = century + year if year <= two else century - 100 + year
            if _truthy(month):
                month -= 1
            if year is not None:
                date["year"] = year
            if month is not None:
                date["month"] = month
            if day is not None:
                date["day"] = day
            date["part"] = (m.group(1) or "") + (m.group(7) or "")
        else:
            date = {"part": string}
    else:
        date["part"] = string

    # YEAR
    if not _truthy(date.get("year")):
        ym = _YEAR_RE.match(date.get("part") or "")
        if ym:
            date["year"] = ym.group(2)
            date["part"] = ym.group(1) + ym.group(3)

    # MONTH
    if not _truthy(date.get("month")):
        months = list(_MONTHS_EN)
        if extra_months:
            months = months + list(extra_months)
        month_re = re.compile(
            r"^(.*)\b(" + "|".join(re.escape(x) for x in months) + r")[^ ]*(?: (.*)$|$)",
            re.IGNORECASE,
        )
        mm = month_re.match(date.get("part") or "")
        if mm:
            name = mm.group(2)
            key = name[0].upper() + name[1:].lower()
            idx = months.index(key) if key in months else -1
            date["month"] = _js_mod(idx, 12)
            tail = mm.group(3) if mm.group(3) is not None else "undefined"
            date["part"] = mm.group(1) + tail

    # DAY
    if not _truthy(date.get("day")):
        suffixes = re.sub(r", ?", "|", day_suffixes)
        day_re = re.compile(r"\b([0-9]{1,2})(?:" + suffixes + r")?\b(.*)", re.IGNORECASE | re.ASCII)
        part = date.get("part") or ""
        dm = day_re.search(part)
        if dm:
            d = _js_int(dm.group(1))
            if d <= 31:
                date["day"] = d
                if dm.start() > 0:
                    newpart = part[:dm.start()]
                    if dm.group(2):
                        newpart += " " + dm.group(2)
                    date["part"] = newpart
                else:
                    date["part"] = dm.group(2)

    if date.get("part"):
        p = re.sub(r"^[^A-Za-z0-9]+", "", date["part"])
        p = re.sub(r"[^A-Za-z0-9]+$", "", p)
        if p:
            date["part"] = p
        else:
            date.pop("part")
    return date


def lpad(value, pad, length):
    """Zotero.Utilities.prototype.lpad: falsy values (None, '', 0) become ''."""
    s = str(value) if _truthy(value) else ""
    while len(s) < length:
        s = pad + s
    return s


def str_to_multipart(s, **kw):
    """Turn typed text into the stored multipart form 'YYYY-MM-DD <text>'.

    Basis: xpcom/zotero.js#Zotero.Date.strToMultipart; called by
    data_access.js#Zotero.Item.prototype.setField for fields of base field `date` whose value is
    not already multipart. Year strings found by the year regexp (e.g. '300 BC') are padded
    as-is, which yields a value the itemData date trigger then refuses (see
    date_trigger_accepts). Keyword arguments go to str_to_date.
    """
    if not s:
        return ""
    parts = str_to_date(s, **kw)
    month = parts["month"] + 1 if "month" in parts else ""
    year = parts.get("year")
    return ((lpad(year, "0", 4) if _truthy(year) else "0000") + "-"
            + lpad(month, "0", 2) + "-"
            + (lpad(parts.get("day"), "0", 2) if _truthy(parts.get("day")) else "00")
            + " " + str(s))


def is_multipart(s):
    """xpcom/zotero.js#Zotero.Date.isMultipart: begins with 'NNNN-NN-NN '."""
    return bool(_MULTIPART_RE.match(s or ""))


def multipart_to_sql(multi):
    """xpcom/zotero.js#Zotero.Date.multipartToSQL: the 'YYYY-MM-DD' head, '0000-00-00' if none."""
    if not multi:
        return ""
    if not is_multipart(multi):
        return "0000-00-00"
    return multi[:10]


def multipart_to_str(multi):
    """xpcom/zotero.js#Zotero.Date.multipartToStr: the user's text after the head.

    This is what Item.getField returns for date fields unless asked for the raw value.
    """
    if not multi:
        return ""
    if not is_multipart(multi):
        return multi
    return multi[11:]


def is_sql_date(s):
    """xpcom/zotero.js#Zotero.Date.isSQLDate: begins with 'NNNN-NN-NN' (prefix test only)."""
    return bool(_SQLDATE_RE.match(s or ""))


def is_sql_datetime(s):
    """xpcom/zotero.js#Zotero.Date.isSQLDateTime: begins with 'NNNN-NN-NN HH:MM:SS'."""
    return bool(_SQLDATETIME_RE.match(s or ""))


def str_to_iso(s, **kw):
    """xpcom/zotero.js#Zotero.Date.strToISO: 'YYYY', 'YYYY-MM' or 'YYYY-MM-DD', or False.

    Reproduces the JS test `if (date.month)`, so January (month 0) drops month and day.
    """
    d = str_to_date(s, **kw)
    if _truthy(d.get("year")):
        out = lpad(d["year"], "0", 4)
        if _truthy(d.get("month")):
            out += "-" + lpad(d["month"] + 1, "0", 2)
            if _truthy(d.get("day")):
                out += "-" + lpad(d["day"], "0", 2)
        return out
    return False


def _sqlite_cast_int(text):
    """CAST(text AS INT) in SQLite: the leading integer, or 0."""
    m = re.match(r"^\s*([+-]?[0-9]+)", text)
    return int(m.group(1)) if m else 0


def date_trigger_accepts(value):
    """True when the itemData triggers insert_date_field / update_date_field let the value in.

    The triggers fire for fieldID 14 (date), 27 (accessDate), 52 (issueDate), 96 (dateDecided)
    and 100 (dateEnacted) and RAISE(ABORT, 'Date field must begin with SQL date') unless
    CAST(SUBSTR(v,1,4) AS INT) is 0..9999, SUBSTR(v,5,1) is '-', CAST(SUBSTR(v,6,2) AS INT) is
    0..12, SUBSTR(v,8,1) is '-' and CAST(SUBSTR(v,9,2) AS INT) is 0..31. A NULL value passes.
    Note that SQLite casts non-digits to 0, so e.g. 'abcd-ef-gh' passes.

    Basis: chrome/content/zotero/xpcom/schema.js#_updateFailsafeSchema.
    """
    if value is None:
        return True
    v = str(value)
    return (0 <= _sqlite_cast_int(v[0:4]) <= 9999 and v[4:5] == "-"
            and 0 <= _sqlite_cast_int(v[5:7]) <= 12 and v[7:8] == "-"
            and 0 <= _sqlite_cast_int(v[8:10]) <= 31)


def access_date_accepts(value):
    """True when Item.setField keeps an accessDate value (empty, SQL date, SQL datetime or
    'CURRENT_TIMESTAMP'); otherwise setField drops the write and the old value stays.

    Basis: data_access.js#Zotero.Item.prototype.setField ("Discarding invalid accessDate").
    """
    if not value:
        return True
    return is_sql_date(value) or is_sql_datetime(value) or value == "CURRENT_TIMESTAMP"


def date_to_sql(dt, to_utc=True):
    """xpcom/zotero.js#Zotero.Date.dateToSQL for an aware datetime: 'YYYY-MM-DD HH:MM:SS'."""
    if to_utc:
        dt = dt.astimezone(datetime.timezone.utc)
    return "%04d-%02d-%02d %02d:%02d:%02d" % (dt.year, dt.month, dt.day,
                                             dt.hour, dt.minute, dt.second)


def sql_now_utc(now=None):
    """The value SQLite's CURRENT_TIMESTAMP / DATETIME('now') writes: UTC 'YYYY-MM-DD HH:MM:SS'."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return date_to_sql(now, True)


def access_date_from_input(text, tz=None, **kw):
    """What the item pane stores for an accessDate typed by the user.

    Returns the UTC 'YYYY-MM-DD HH:MM:SS' string to store, or None when the field is cleared
    (empty text, or text whose year, month and day cannot all be found: the pane passes null to
    setField, which deletes the value). When the parts do not make a valid JS date (e.g. year
    'circa 1900', '2006-01-01x'), JS dateToSQL pads NaN as empty and the pane stores
    '0000-00-00 00:00:00'; that is returned too.

    `tz` is the user's local time zone (tzinfo); default the system's. Typed SQL dates/datetimes
    are taken as local time and converted to UTC; other text goes through str_to_date and becomes
    local midnight of that day, converted to UTC. JS Date maps years 0–99 to 1900–1999.

    Basis: chrome/content/zotero/itemPane.js#hideEditor (fieldName 'accessDate'),
    xpcom/zotero.js#Zotero.Date.sqlToDate, #dateToSQL, #strToDate, Zotero.Utilities#lpad.
    """
    invalid = "0000-00-00 00:00:00"
    if text == "":
        return None
    if tz is None:
        tz = datetime.datetime.now().astimezone().tzinfo
    if is_sql_date(text) or is_sql_datetime(text):
        datepart, _, timepart = text.partition(" ")
        dp = datepart.split("-")
        tp = timepart.split(":") if timepart else ["0", "0", "0"]
        try:
            y, mo, d = int(dp[0]), int(dp[1]), int(dp[2])
            h, mi, s = (int(x) for x in (tp + ["0", "0", "0"])[:3])
            # JS Date(y, m-1, d, h, mi, s) rolls over out-of-range parts
            local = _js_date(y, mo - 1, d, h, mi, s, tz)
        except (ValueError, OverflowError, IndexError):
            return invalid
        return date_to_sql(local, True)
    d = str_to_date(text, **kw)
    if _truthy(d.get("year")) and d.get("month") is not None and _truthy(d.get("day")):
        try:
            y = int(d["year"])
            local = _js_date(y, d["month"], d["day"], 0, 0, 0, tz)
        except (ValueError, OverflowError):
            return invalid
        return date_to_sql(local, True)
    return None


def _js_date(year, month0, day, hour, minute, second, tz):
    """new Date(year, month0, day, hour, minute, second) in `tz`, with JS roll-over."""
    if 0 <= year <= 99:
        year += 1900
    year += month0 // 12
    month0 = month0 % 12
    base = datetime.datetime(year, month0 + 1, 1, tzinfo=tz)
    return base + datetime.timedelta(days=day - 1, hours=hour, minutes=minute, seconds=second)
