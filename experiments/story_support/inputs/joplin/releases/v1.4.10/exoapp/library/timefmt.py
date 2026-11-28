"""Date formatting of Joplin v1.4.10 (moment.js formats) and note templates.

Standard library only. Month and weekday names are English; the app uses the
moment locale of the setting `locale`.
"""

import datetime as _dt
import re
from typing import Optional

_TOKENS = re.compile(r"\[[^\]]*\]|YYYY|YY|MMMM|MMM|MM|M|DDDD|Do|DD|D|dddd|ddd|HH|H|hh|h|mm|m|ss|s|SSS|A|a|x|X|ZZ|Z")


def format_moment(ms: int, fmt: str, tz: Optional[_dt.tzinfo] = None) -> str:
    """Format epoch ms with a moment.js format string in local time.

    Basis: packages/lib/time.ts#formatMsToLocal (moment(ms).format(format));
    the app's date formats are setting `dateFormat` (DD/MM/YYYY, DD/MM/YY,
    MM/DD/YYYY, MM/DD/YY, YYYY-MM-DD, DD.MM.YYYY, YYYY.MM.DD) and `timeFormat`
    (HH:mm, h:mm A); dateTimeFormat is "<dateFormat> <timeFormat>".
    """
    d = _dt.datetime.fromtimestamp(ms / 1000, tz) if tz else _dt.datetime.fromtimestamp(ms / 1000)

    def rep(m):
        t = m.group(0)
        if t.startswith("["):
            return t[1:-1]
        h12 = d.hour % 12 or 12
        return {
            "YYYY": f"{d.year:04d}", "YY": f"{d.year % 100:02d}", "MMMM": d.strftime("%B"), "MMM": d.strftime("%b"),
            "MM": f"{d.month:02d}", "M": str(d.month), "DDDD": f"{d.timetuple().tm_yday:03d}",
            "Do": f"{d.day}{_ordinal(d.day)}", "DD": f"{d.day:02d}", "D": str(d.day),
            "dddd": d.strftime("%A"), "ddd": d.strftime("%a"), "HH": f"{d.hour:02d}", "H": str(d.hour),
            "hh": f"{h12:02d}", "h": str(h12), "mm": f"{d.minute:02d}", "m": str(d.minute),
            "ss": f"{d.second:02d}", "s": str(d.second), "SSS": f"{d.microsecond // 1000:03d}",
            "A": "AM" if d.hour < 12 else "PM", "a": "am" if d.hour < 12 else "pm",
            "x": str(int(ms)), "X": str(int(ms // 1000)), "ZZ": d.astimezone().strftime("%z"),
            "Z": d.astimezone().strftime("%z")[:3] + ":" + d.astimezone().strftime("%z")[3:],
        }[t]

    return _TOKENS.sub(rep, fmt)


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def parse_local_to_ms(text: str, fmt: str) -> int:
    """Parse a local date written with a moment format into epoch ms.

    Basis: packages/lib/time.ts#formatLocalToMs (moment(text, format); throws
    "Invalid input for formatLocalToMs" when invalid). Supports the numeric
    tokens of the app's date/time formats plus A.
    """
    mapping = {"YYYY": "%Y", "YY": "%y", "MM": "%m", "DD": "%d", "HH": "%H", "h": "%I", "hh": "%I",
               "mm": "%M", "ss": "%S", "A": "%p"}
    py = re.sub(r"YYYY|YY|MM|DD|HH|hh|h|mm|ss|A", lambda m: mapping[m.group(0)], fmt)
    try:
        return int(_dt.datetime.strptime(text.strip(), py).timestamp() * 1000)
    except ValueError:
        raise ValueError(f"Invalid input for formatLocalToMs: {text}")


def render_template(template: str, now_ms: int, date_format: str, time_format: str) -> str:
    """Render a note template (Mustache, no HTML escaping).

    Basis: packages/lib/TemplateUtils.js#render - variables {{date}},
    {{time}}, {{datetime}}, {{bowm}} (Monday of this week), {{bows}} (Sunday of
    this week) and the section {{#custom_datetime}}FORMAT{{/custom_datetime}}.
    Other tags render as empty strings, as Mustache does for unknown names.
    Note the app's beginningOfWeek: diff = day - index when day >= index, else
    6 - day.
    """
    now = _dt.datetime.fromtimestamp(now_ms / 1000)

    def bow(index: int) -> int:
        day = (now.weekday() + 1) % 7  # JavaScript getDay: Sunday = 0
        diff = day - index if day >= index else 6 - day
        return int((now - _dt.timedelta(days=diff)).timestamp() * 1000)

    view = {
        "date": format_moment(now_ms, date_format),
        "time": format_moment(now_ms, time_format),
        "datetime": format_moment(now_ms, f"{date_format} {time_format}"),
        "bowm": format_moment(bow(1), date_format),
        "bows": format_moment(bow(0), date_format),
    }
    out = re.sub(r"\{\{#\s*custom_datetime\s*\}\}(.*?)\{\{/\s*custom_datetime\s*\}\}",
                 lambda m: format_moment(now_ms, m.group(1)), template, flags=re.S)
    out = re.sub(r"\{\{\{?\s*&?\s*([\w.]+)\s*\}?\}\}", lambda m: view.get(m.group(1), ""), out)
    return out
