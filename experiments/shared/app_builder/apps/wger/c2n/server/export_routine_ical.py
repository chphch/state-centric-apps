"""export_routine_ical · server (the state spec's App code): follows wger.exports; a pending `routine_ical` row becomes
an iCalendar (RFC 5545) file of the workout target_id: one all-day event for each date of
`wger_routine_dates(target_id)` that has a training day that is not a rest day, with the summary `<routine name, else
its comment, else Workout>: <day description>` and the UID `<target_id>-<date>-<day_id>@wger`, written back to the row
as `calendar-<target_id>.ics`; a workout with no such date fails with that reason. The calendar imports the file;
nothing leaves the server. DTSTAMP is the app's clock, exoapp.now() read through the database (the moment a test or an
experiment froze it), not the machine's. Adapted from wger_c3's body of the same name, whose state spec read the dates
from wger_routine_plan."""
from __future__ import annotations

import datetime as dt

from exoapp.server_worker import Permanent

PENDING = "kind = 'routine_ical' AND status = 'pending'"


def escape(text: str) -> str:
    """A TEXT value (RFC 5545 3.3.11)."""
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n")
            .replace("\n", "\\n"))


def fold(line: str) -> str:
    """A content line folded at 75 octets (RFC 5545 3.1)."""
    raw, out = line.encode("utf-8"), []
    while len(raw) > 75:
        cut = 75 if not out else 74
        while cut > 0 and (raw[cut] & 0xC0) == 0x80:  # never inside a UTF-8 sequence
            cut -= 1
        out.append(raw[:cut])
        raw = raw[cut:]
    out.append(raw)
    return "\r\n ".join(part.decode("utf-8") for part in out)


def run(row: dict, db) -> dict:
    found = db.query(f"SELECT id, name, comment FROM {db.rel('manager_trainingschedule')} WHERE id = %s",
                     [row["target_id"]])
    if not found:
        raise Permanent(f"no routine {row['target_id']}")
    routine = found[0]
    dates = db.query("SELECT date, day_id, is_rest FROM wger.wger_routine_dates(%s) ORDER BY date, day_id",
                     [routine["id"]])
    days = {d["id"]: d["description"] for d in db.query(
        f"SELECT id, description FROM {db.rel('manager_day')} WHERE training_id = %s", [routine["id"]])}
    title = routine["name"] or routine["comment"] or "Workout"
    made = db.query("SELECT exoapp.now() AS now")[0]["now"]  # the app's clock
    stamp = made.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//wger//routine calendar//EN", "CALSCALE:GREGORIAN"]
    events = 0
    for element in dates:
        date, day = element.get("date"), element.get("day_id")
        if not date or day is None or element.get("is_rest") in (1, True):
            continue
        start = dt.date.fromisoformat(str(date)[:10])
        summary = escape(f"{title}: {days.get(day, '')}")
        lines += ["BEGIN:VEVENT", f"UID:{routine['id']}-{start.isoformat()}-{day}@wger", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{start + dt.timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{summary}", "TRANSP:TRANSPARENT", "END:VEVENT"]
        events += 1
    if not events:
        raise Permanent(f"the workout {routine['id']} has no training dates")
    lines.append("END:VCALENDAR")
    text = "".join(fold(line) + "\r\n" for line in lines)
    return {"file": text.encode("utf-8"), "file_name": f"calendar-{routine['id']}.ics", "status": "done",
            "error": None}


def failed(reason: str, row: dict) -> dict:
    return {"status": "failed", "error": reason[:500]}
