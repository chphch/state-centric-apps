"""Date handling of Zotero 3.0.8, over values in their stored form.

Stored forms used by the app:
* SQL datetime in UTC: ``YYYY-MM-DD HH:MM:SS`` (items/collections/tags/... dateAdded,
  dateModified, clientDateModified; deletedItems.dateDeleted; accessDate when it has a time).
* Multipart date: ``YYYY-MM-DD <what the user typed>`` (itemData values of date fields).
* Unix timestamp in seconds (syncDeleteLog, storageDeleteLog, version rows).

Standard library only.
"""
import datetime as _dt
import re as _re
import time as _time

# basis: app/chrome/content/zotero/xpcom/date.js#_slashRe
_SLASH_RE = _re.compile(
    r"^(.*?)\b([0-9]{1,4})(?:([\-\/\.年])([0-9]{1,2}))?(?:([\-\/\.月])([0-9]{1,4}))?((?:\b|[^0-9]).*?)$"
)
# basis: app/chrome/content/zotero/xpcom/date.js#_yearRe
_YEAR_RE = _re.compile(
    r"^(.*?)\b((?:circa |around |about |c\.? ?)?[0-9]{1,4}(?: ?B\.? ?C\.?(?: ?E\.?)?| ?C\.? ?E\.?| ?A\.? ?D\.?)|[0-9]{3,4})\b(.*?)$",
    _re.I,
)
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
# basis: app/chrome/locale/en-US/zotero/zotero.properties#date.daySuffixes
_DAY_SUFFIXES_EN = "st|nd|rd|th"

# basis: app/chrome/content/zotero/xpcom/date.js (_multipartRE, _sqldateRE, _sqldateWithZeroesRE, _sqldatetimeRE)
_MULTIPART_RE = _re.compile(r"^[0-9]{4}\-(0[0-9]|10|11|12)\-(0[0-9]|[1-2][0-9]|30|31) ")
_SQLDATE_RE = _re.compile(r"^\-?[0-9]{4}\-(0[1-9]|10|11|12)\-(0[1-9]|[1-2][0-9]|30|31)$")
_SQLDATE_ZEROES_RE = _re.compile(r"^\-?[0-9]{4}\-(0[0-9]|10|11|12)\-(0[0-9]|[1-2][0-9]|30|31)$")
_SQLDATETIME_RE = _re.compile(
    r"^\-?[0-9]{4}\-(0[1-9]|10|11|12)\-(0[1-9]|[1-2][0-9]|30|31) ([0-1][0-9]|[2][0-3]):([0-5][0-9]):([0-5][0-9])$"
)

# Item fields whose values must begin with an SQL date (trigger insert_date_field / update_date_field):
# date (14), accessDate (27), issueDate (52), dateDecided (96), dateEnacted (100).
DATE_TRIGGER_FIELD_IDS = (14, 27, 52, 96, 100)
# Fields stored as multipart dates: the base field 'date' and the fields mapped to it, plus filingDate.
# basis: item.js#setField ("isFieldOfBase(fieldID, 'date') || field == 'filingDate'"), system.sql baseFieldMappings
MULTIPART_FIELD_IDS = (14, 52, 96, 100, 121)
ACCESS_DATE_FIELD_ID = 27


def str_to_date(string, locale="en-US", today=None, extra_month_names=None):
    """Parse free text into {'year','month'(0-11),'day','part'} like Zotero.Date.strToDate.

    `locale` is the app locale (e.g. 'en-US'); its country decides day/month order of
    numeric dates. `extra_month_names` is the platform month name list used when the
    locale is not en-US (short then long names), which this code reads from the
    platform's dateFormat bundle. `today` is a datetime.date for 'yesterday/today/tomorrow'.

    basis: app/chrome/content/zotero/xpcom/date.js#strToDate
    """
    today = today or _dt.date.today()
    lc = ("" if string is None else str(string)).lower()
    if lc == "yesterday":
        string = (today - _dt.timedelta(days=1)).isoformat()
    elif lc == "today":
        string = today.isoformat()
    elif lc == "tomorrow":
        string = (today + _dt.timedelta(days=1)).isoformat()

    date = {}
    if not string:
        return date

    # JS: replace(/^\s+/,'').replace(/\s+$/,'').replace(/\s+/, ' ')  (first run only)
    string = _re.sub(r"\s+", " ", str(string).strip(), count=1)

    m = _SLASH_RE.match(string)
    if m and ((not m.group(5) or not m.group(3)) or m.group(3) == m.group(5)
              or (m.group(3) == "年" and m.group(5) == "月")) and \
            ((m.group(2) and m.group(4) and m.group(6)) or (not m.group(1) and not m.group(7))):
        g2, g4, g6 = m.group(2), m.group(4), m.group(6)
        if len(g2) in (3, 4) or m.group(3) == "年":
            date["year"], date["month"], date["day"] = g2, g4, g6
        elif g2 and not g4 and g6:
            date["month"], date["year"] = g2, g6
        else:
            date["year"] = g6
            country = locale[3:] if len(locale) > 3 else ""
            if country in ("US", "FM", "PW", "PH"):
                date["month"], date["day"] = g2, g4
            else:
                date["month"], date["day"] = g4, g2
        for k in ("year", "day", "month"):
            if date.get(k):
                date[k] = int(date[k])
            else:
                date.pop(k, None)
        if date.get("month") and date["month"] > 12:
            date["day"], date["month"] = date["month"], date.get("day")
            if date["month"] is None:
                del date["month"]
        if (not date.get("month") or date["month"] <= 12) and (not date.get("day") or date["day"] <= 31):
            if date.get("year") and date["year"] < 100:
                year = today.year
                two = year % 100
                century = year - two
                date["year"] = century + date["year"] if date["year"] <= two else century - 100 + date["year"]
            if date.get("month"):
                date["month"] -= 1
            date["part"] = (m.group(1) or "") + (m.group(7) or "")
        else:
            date = {"part": string}
    else:
        date["part"] = string

    if not date.get("year"):
        ym = _YEAR_RE.match(date.get("part", ""))
        if ym:
            date["year"] = ym.group(2)
            date["part"] = ym.group(1) + ym.group(3)

    if not date.get("month"):  # JS `!date.month`: also retried when the numeric month is January (0)
        months = list(_MONTHS)
        if locale != "en-US" and extra_month_names:
            months = months + [x.lower() for x in extra_month_names]
        mre = _re.compile(r"^(.*)\b(" + "|".join(_re.escape(x) for x in months) + r")[^ ]*(?: (.*)$|$)", _re.I)
        mm = mre.match(date.get("part", ""))
        if mm:
            date["month"] = months.index(mm.group(2).lower()) % 12
            date["part"] = mm.group(1) + (mm.group(3) or "")

    if not date.get("day"):
        dre = _re.compile(r"\b([0-9]{1,2})(?:" + _DAY_SUFFIXES_EN + r")?\b(.*)", _re.I)
        dm = dre.search(date.get("part", ""))
        if dm:
            day = int(dm.group(1))
            if day <= 31:
                date["day"] = day
                if dm.start() > 0:
                    date["part"] = date["part"][: dm.start()]
                    if dm.group(2):
                        date["part"] += " " + dm.group(2)
                else:
                    date["part"] = dm.group(2)

    if date.get("part"):
        date["part"] = _re.sub(r"[^A-Za-z0-9]+$", "", _re.sub(r"^[^A-Za-z0-9]+", "", date["part"]))
    if date.get("part") in ("", None):
        date.pop("part", None)
    return date


def _lpad(value, ch, length):
    s = str(value)
    while len(s) < length:
        s = ch + s
    return s


def str_to_multipart(value, locale="en-US", today=None):
    """Turn what the user typed in a date field into the stored multipart form.

    '' stays ''. A year that is not 1-4 digits is dropped (BCE etc.).
    Example: 'November 3, 2006' -> '2006-11-03 November 3, 2006'; 'Summer 1999' -> '1999-00-00 Summer 1999'.

    basis: app/chrome/content/zotero/xpcom/date.js#strToMultipart; xpcom/data/item.js#setField
    """
    if not value:
        return ""
    parts = str_to_date(value, locale, today)
    if "year" in parts and not _re.match(r"^[0-9]{1,4}$", str(parts["year"])):
        del parts["year"]
    month = parts["month"] + 1 if "month" in parts and parts["month"] is not None else ""
    return ((_lpad(parts["year"], "0", 4) if parts.get("year") else "0000") + "-"
            + _lpad(month, "0", 2) + "-"
            + (_lpad(parts["day"], "0", 2) if parts.get("day") else "00")
            + " " + value)


def is_sql_date(value, allow_zeroes=False):
    """basis: app/chrome/content/zotero/xpcom/date.js#isSQLDate"""
    return bool((_SQLDATE_ZEROES_RE if allow_zeroes else _SQLDATE_RE).match(value or ""))


def is_sql_datetime(value):
    """basis: app/chrome/content/zotero/xpcom/date.js#isSQLDateTime"""
    return bool(_SQLDATETIME_RE.match(value or ""))


def is_multipart(value):
    """basis: app/chrome/content/zotero/xpcom/date.js#isMultipart"""
    if is_sql_datetime(value):
        return False
    return bool(_MULTIPART_RE.match(value or ""))


def multipart_to_sql(value):
    """'2006-11-03 November 3rd, 2006' -> '2006-11-03'; non-multipart -> '0000-00-00'; '' -> ''.

    basis: app/chrome/content/zotero/xpcom/date.js#multipartToSQL
    """
    if not value:
        return ""
    if not is_multipart(value):
        return "0000-00-00"
    return value[:10]


def multipart_to_str(value):
    """What the user sees: the part after the SQL date. basis: xpcom/date.js#multipartToStr"""
    if not value:
        return ""
    if not is_multipart(value):
        return value
    return value[11:]


def date_trigger_ok(value):
    """True when a value may be stored in a date-checked field (14, 27, 52, 96, 100).

    The trigger casts SUBSTR(value,1,4) to INT between 0 and 9999, requires '-' at 5 and 8,
    month 0-12 and day 0-31 (SQLite CAST of a non-number is 0, so letters pass as 0).

    basis: app/triggers.sql#insert_date_field, #update_date_field
    """
    v = "" if value is None else str(value)

    def cast_int(s):
        m = _re.match(r"^\s*([+-]?[0-9]+)", s)
        return int(m.group(1)) if m else 0

    return (0 <= cast_int(v[0:4]) <= 9999 and v[4:5] == "-" and 0 <= cast_int(v[5:7]) <= 12
            and v[7:8] == "-" and 0 <= cast_int(v[8:10]) <= 31)


def access_date_accepted(value):
    """Item.setField keeps an accessDate only if it is '' , an SQL date, an SQL datetime or
    'CURRENT_TIMESTAMP'; anything else is discarded (the write is ignored).

    basis: app/chrome/content/zotero/xpcom/data/item.js#setField (Validate access date)
    """
    return (not value) or is_sql_date(value) or is_sql_datetime(value) or value == "CURRENT_TIMESTAMP"


def sql_utc_now(now=None):
    """Transaction time as stored: UTC 'YYYY-MM-DD HH:MM:SS', second granularity.

    basis: app/chrome/content/zotero/xpcom/db.js#transactionDate, #transactionDateTime; date.js#dateToSQL(d, true)
    """
    now = now or _dt.datetime.now(_dt.timezone.utc)
    return now.astimezone(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def unix_timestamp(now=None):
    """basis: app/chrome/content/zotero/xpcom/date.js#getUnixTimestamp (Math.round(Date.now()/1000))"""
    return int(round(now if now is not None else _time.time()))


def access_date_from_input(value, utc_offset_minutes=0, today=None):
    """What the item pane stores when the user types an accessDate.

    * SQL date -> kept as the local date 'YYYY-MM-DD'
    * SQL datetime (local) -> converted to UTC 'YYYY-MM-DD HH:MM:SS'
    * other text -> parsed; if year, month and day are found -> 'YYYY-MM-DD', else None (field cleared)
    `utc_offset_minutes` is the local offset east of UTC.

    basis: app/chrome/content/zotero/bindings/itembox.xml#hideEditor (case 'accessDate')
    """
    if value == "":
        return ""
    if is_sql_date(value):
        return value
    if is_sql_datetime(value):
        local = _dt.datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        return (local - _dt.timedelta(minutes=utc_offset_minutes)).strftime("%Y-%m-%d %H:%M:%S")
    d = str_to_date(value, today=today)
    if d.get("year") and d.get("month") is not None and d.get("day"):
        return "%s-%02d-%02d" % (_lpad(d["year"], "0", 4), d["month"] + 1, d["day"])
    return None


def relative_day_word(value, today=None):
    """In date fields the item pane replaces 'yesterday', 'today', 'tomorrow' by the SQL date.

    basis: app/chrome/content/zotero/bindings/itembox.xml#hideEditor (default case)
    """
    today = today or _dt.date.today()
    lc = (value or "").lower()
    if lc == "yesterday":
        return (today - _dt.timedelta(days=1)).isoformat()
    if lc == "today":
        return today.isoformat()
    if lc == "tomorrow":
        return (today + _dt.timedelta(days=1)).isoformat()
    return value
