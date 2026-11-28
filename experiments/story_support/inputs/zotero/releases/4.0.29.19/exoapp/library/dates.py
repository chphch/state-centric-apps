"""Date parsing and stored date forms of Zotero 4.0.29.19.

Standard library only. JavaScript regular expressions are ported with
re.ASCII so that \\b, \\s and \\d behave as in the app (ASCII word
boundaries). JavaScript's habit of turning an undefined regex group into the
text "undefined" when concatenated is kept where the app relies on it.
"""

import datetime
import re

_EN_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul",
              "aug", "sep", "oct", "nov", "dec"]
#: en-US value of the locale string date.daySuffixes ("st, nd, rd, th").
_EN_DAY_SUFFIXES = ["st", "nd", "rd", "th"]
#: Countries whose all-number dates are read month first.
_MONTH_FIRST = ("US", "FM", "PW", "PH")

_SLASH_RE = re.compile(
    "^(.*?)\\b([0-9]{1,4})(?:([\\-\\/\\.年])([0-9]{1,2}))?"
    "(?:([\\-\\/\\.月])([0-9]{1,4}))?((?:\\b|[^0-9]).*?)$", re.ASCII)
_YEAR_RE = re.compile(
    r"^(.*?)\b((?:circa |around |about |c\.? ?)?[0-9]{1,4}"
    r"(?: ?B\.? ?C\.?(?: ?E\.?)?| ?C\.? ?E\.?| ?A\.? ?D\.?)|[0-9]{3,4})\b(.*?)$",
    re.ASCII | re.IGNORECASE)

_MULTIPART_RE = re.compile(r"^[0-9]{4}\-(0[0-9]|10|11|12)\-(0[0-9]|[1-2][0-9]|30|31) ")
_SQLDATE_RE = re.compile(r"^\-?[0-9]{4}\-(0[1-9]|10|11|12)\-(0[1-9]|[1-2][0-9]|30|31)$")
_SQLDATE_Z_RE = re.compile(r"^\-?[0-9]{4}\-(0[0-9]|10|11|12)\-(0[0-9]|[1-2][0-9]|30|31)$")
_SQLDATETIME_RE = re.compile(
    r"^\-?[0-9]{4}\-(0[1-9]|10|11|12)\-(0[1-9]|[1-2][0-9]|30|31) "
    r"([0-1][0-9]|[2][0-3]):([0-5][0-9]):([0-5][0-9])$")


def _js_str(v):
    """String conversion as in JS concatenation ('undefined' for a missing group)."""
    return "undefined" if v is None else v


def lpad(value, pad, length):
    """basis: chrome/content/zotero/xpcom/utilities.js "lpad" (falsy value → '')"""
    s = str(value) if value else ""
    while len(s) < length:
        s = pad + s
    return s


def _insert_order(order, part, part_order):
    """basis: chrome/content/zotero/xpcom/date.js#_insertDateOrderPart"""
    if not order:
        return part
    before, after = part_order.get("before"), part_order.get("after")
    if before is True:
        return part + order
    if after is True:
        return order + part
    if before:
        if before not in order:
            return order
        return order.replace(before, part + before, 1)
    if after:
        if after not in order:
            return order + part
        return order.replace(after, after + part, 1)
    return order + part


def str_to_date(string, today=None, locale="en-US", local_months=None,
                day_suffixes=None, relative_words=None):
    """Parse free text into {'order', 'year' (text), 'month' (0-11), 'day',
    'part'} as the app does for date fields.

    `today` (datetime.date) resolves 'yesterday'/'today'/'tomorrow' and
    two-digit years. `locale` is the UI locale: its country part decides
    month-first (US, FM, PW, PH) or day-first all-number dates; for a locale
    other than en-US, `local_months` (short then long names) are tried after
    the English three-letter month names. `day_suffixes` and
    `relative_words` ({'yesterday': .., 'today': .., 'tomorrow': ..}) are the
    locale strings.

    basis: chrome/content/zotero/xpcom/date.js#strToDate
    """
    if today is None:
        today = datetime.date.today()
    date = {"order": ""}
    if not string:
        return date
    parts = []
    lc = str(string).lower()
    rel = relative_words or {}
    if lc == "yesterday" or lc == rel.get("yesterday"):
        string = (today - datetime.timedelta(days=1)).isoformat()
    elif lc == "today" or lc == rel.get("today"):
        string = today.isoformat()
    elif lc == "tomorrow" or lc == rel.get("tomorrow"):
        string = (today + datetime.timedelta(days=1)).isoformat()
    else:
        string = re.sub(r"^\s+|\s+$", "", str(string))
        string = re.sub(r"\s+", " ", string, count=1)

    m = _SLASH_RE.match(string)
    ok = False
    if m:
        g = [m.group(0)] + [m.group(i) for i in range(1, 8)]
        ok = (((not g[5] or not g[3]) or g[3] == g[5] or (g[3] == "年" and g[5] == "月"))
              and ((g[2] and g[4] and g[6]) or (not g[1] and not g[7])))
    if ok:
        if len(g[2]) in (3, 4) or g[3] == "年":
            date["year"], date["month"], date["day"] = g[2], g[4], g[6]
            date["order"] += ("y" if g[2] else "") + ("m" if g[4] else "") + ("d" if g[6] else "")
        elif g[2] and not g[4] and g[6]:
            date["month"], date["year"] = g[2], g[6]
            date["order"] += ("m" if g[2] else "") + ("y" if g[6] else "")
        else:
            country = locale[3:] if locale else "US"
            if country in _MONTH_FIRST:
                date["month"], date["day"] = g[2], g[4]
                date["order"] += ("m" if g[2] else "") + ("d" if g[4] else "")
            else:
                date["month"], date["day"] = g[4], g[2]
                date["order"] += ("d" if g[2] else "") + ("m" if g[4] else "")
            date["year"] = g[6]
            date["order"] += "y"
        for k in ("year", "day", "month"):
            if date.get(k):
                date[k] = int(date[k])
            else:
                date.pop(k, None)
        if date.get("month") and date["month"] > 12:
            tmp = date.get("day")
            date["day"] = date["month"]
            if tmp is None:
                date.pop("month")
            else:
                date["month"] = tmp
            date["order"] = (date["order"].replace("m", "D", 1).replace("d", "M", 1)
                             .replace("D", "d", 1).replace("M", "m", 1))
        if (not date.get("month") or date["month"] <= 12) and (not date.get("day") or date["day"] <= 31):
            if date.get("year") and date["year"] < 100:
                two = today.year % 100
                century = today.year - two
                date["year"] = century + date["year"] if date["year"] <= two else century - 100 + date["year"]
            if date.get("month"):
                date["month"] -= 1
            else:
                date.pop("month", None)
            parts += [{"part": g[1], "before": True}, {"part": g[7]}]
        else:
            date = {"order": ""}
            parts.append({"part": string})
    else:
        parts.append({"part": string})

    if not date.get("year"):
        for i, p in enumerate(parts):
            ym = _YEAR_RE.match(_js_str(p["part"]))
            if ym:
                date["year"] = ym.group(2)
                date["order"] = _insert_order(date["order"], "y", p)
                parts[i:i + 1] = [{"part": ym.group(1), "before": True}, {"part": ym.group(3)}]
                break

    if "month" not in date:
        months = list(_EN_MONTHS)
        if locale != "en-US" and local_months:
            months += [x.lower() for x in local_months]
        month_re = re.compile("^(.*)\\b(" + "|".join(months) + ")[^ ]*(?: (.*)$|$)",
                              re.IGNORECASE | re.ASCII)
        for i, p in enumerate(parts):
            mm = month_re.match(_js_str(p["part"]))
            if mm:
                date["month"] = months.index(mm.group(2).lower()) % 12
                date["order"] = _insert_order(date["order"], "m", p)
                parts[i:i + 1] = [{"part": mm.group(1), "before": "m"},
                                  {"part": mm.group(3), "after": "m"}]
                break

    if not date.get("day"):
        suffixes = _EN_DAY_SUFFIXES if day_suffixes is None else day_suffixes
        day_re = re.compile("\\b([0-9]{1,2})(?:" + "|".join(suffixes) + ")?\\b(.*)",
                            re.IGNORECASE | re.ASCII)
        for i, p in enumerate(parts):
            text = _js_str(p["part"])
            dm = day_re.search(text)
            if dm and int(dm.group(1)) <= 31:
                date["day"] = int(dm.group(1))
                date["order"] = _insert_order(date["order"], "d", p)
                if dm.start() > 0:
                    part = text[:dm.start()] + ((" " + dm.group(2)) if dm.group(2) else "")
                else:
                    part = dm.group(2)
                parts[i:i + 1] = [{"part": part}]
                break

    joined = "".join(_js_str(p["part"]) + " " for p in parts)
    joined = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", joined)
    if joined:
        date["part"] = joined
    if date.get("year") or date.get("year") == 0:
        date["year"] = str(date["year"])
    return date


def str_to_multipart(value, today=None, locale="en-US", local_months=None):
    """Stored multipart form "YYYY-MM-DD <value>" of a date-field value; an
    unknown part is 0000/00/00 and a year that is not 1-4 digits is dropped;
    '' for an empty value.

    basis: chrome/content/zotero/xpcom/date.js#strToMultipart;
    chrome/content/zotero/xpcom/data/item.js#setField (date base fields, filingDate)
    """
    if not value:
        return ""
    p = str_to_date(value, today=today, locale=locale, local_months=local_months)
    year = p.get("year")
    if year and not re.match(r"^[0-9]{1,4}$", str(year)):
        year = None
    month = p["month"] + 1 if "month" in p else ""
    return ((lpad(year, "0", 4) if year else "0000") + "-" + lpad(month, "0", 2) + "-"
            + (lpad(p.get("day"), "0", 2) if p.get("day") else "00") + " " + value)


def is_sql_date(s, allow_zeroes=False):
    """basis: chrome/content/zotero/xpcom/date.js#isSQLDate"""
    return isinstance(s, str) and bool((_SQLDATE_Z_RE if allow_zeroes else _SQLDATE_RE).match(s))


def is_sql_datetime(s):
    """basis: chrome/content/zotero/xpcom/date.js#isSQLDateTime"""
    return isinstance(s, str) and bool(_SQLDATETIME_RE.match(s))


def is_multipart(s):
    """True for 'YYYY-MM-DD <text>' that is not an SQL datetime.

    basis: chrome/content/zotero/xpcom/date.js#isMultipart
    """
    return isinstance(s, str) and not is_sql_datetime(s) and bool(_MULTIPART_RE.match(s))


def multipart_to_sql(s):
    """basis: chrome/content/zotero/xpcom/date.js#multipartToSQL"""
    if not s:
        return ""
    return s[:10] if is_multipart(s) else "0000-00-00"


def multipart_to_str(s):
    """User part shown for a stored date value.

    basis: chrome/content/zotero/xpcom/date.js#multipartToStr; xpcom/data/item.js#getField
    """
    if not s:
        return ""
    return s[11:] if is_multipart(s) else s


def passes_date_trigger(stored_value):
    """True when a value may be stored in fields 14, 27, 52, 96, 100 (date,
    accessDate, issueDate, dateDecided, dateEnacted): it begins with
    'YYYY-MM-DD' where the year is 0-9999, the month 0-12 and the day 0-31
    (SQLite CAST rules: a non-number part reads as 0).

    basis: resource/schema/triggers.sql insert_date_field, update_date_field
    """
    v = str(stored_value)

    def cast_int(t):
        mm = re.match(r"^\s*([+-]?[0-9]+)", t)
        return int(mm.group(1)) if mm else 0
    return (0 <= cast_int(v[0:4]) <= 9999 and v[4:5] == "-"
            and 0 <= cast_int(v[5:7]) <= 12 and v[7:8] == "-"
            and 0 <= cast_int(v[8:10]) <= 31)


def utc_now_sql(now=None):
    """Transaction time text 'YYYY-MM-DD HH:MM:SS' in UTC, as stored in
    dateAdded/dateModified/clientDateModified.

    basis: chrome/content/zotero/xpcom/db.js transactionDateTime;
    chrome/content/zotero/xpcom/date.js#dateToSQL(date, true)
    """
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    elif now.tzinfo is not None:
        now = now.astimezone(datetime.timezone.utc)
    return now.strftime("%Y-%m-%d %H:%M:%S")


def unix_timestamp(now=None):
    """Seconds since 1970 (syncDeleteLog.timestamp, storageDeleteLog.timestamp).

    basis: chrome/content/zotero/xpcom/date.js#getUnixTimestamp
    """
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    return int(round(now.timestamp()))


def access_date_input(value, today=None, local_tz=None):
    """Stored accessDate for what the user typed in the item pane, or None
    when nothing valid can be stored. An SQL date stays; an SQL datetime is
    local time converted to UTC; other text is parsed and kept as
    'YYYY-MM-DD' only when it has year, month and day.

    basis: chrome/content/zotero/bindings/itembox.xml#hideEditor (case 'accessDate')
    """
    if value == "":
        return ""
    if is_sql_date(value):
        return value
    if is_sql_datetime(value):
        naive = datetime.datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        aware = naive.astimezone() if local_tz is None else naive.replace(tzinfo=local_tz)
        return utc_now_sql(aware)
    d = str_to_date(value, today=today)
    if d.get("year") and d.get("month") is not None and d.get("day"):
        try:
            return datetime.date(int(d["year"]), d["month"] + 1, d["day"]).isoformat()
        except ValueError:
            return None
    return None
