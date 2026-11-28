"""Calendar events and the iCal feed of Grocy v2.5.0."""

import uuid
from datetime import datetime

from . import chores as _chores
from . import phpsem
from . import sqltime


def calendar_events(products, current_with_missing_rows, tasks, chores, chores_log, users, batteries, cycles, now, t=lambda s, *a: s):
    """CalendarService::GetEvents: product expiry, task due, chore due and battery charge events.

    - every GetCurrentStock row with amount > 0: 'Product expires: <name>' at best_before_date (date)
    - every task with done = 0: 'Task due: <name>' at due_date (date)
    - every chore: 'Chore due: <name>' + ' (assigned to <display name>)' when assigned, at its
      next estimated execution time (date-time)
    - every battery: 'Battery charge cycle due: <name>' at its next estimated charge time (date-time)
    `t` translates the prefixes (localization.translate with the culture's catalog).
    Basis: services/CalendarService.php#GetEvents.
    """
    events = []
    for row in current_with_missing_rows:
        if phpsem.php_to_number(row.get("amount")) > 0:
            p = next((x for x in products if phpsem.php_loose_eq(x.get("id"), row.get("product_id"))), {})
            events.append({"title": t("Product expires") + ": " + str(p.get("name")), "start": row.get("best_before_date"), "date_format": "date"})
    for task in tasks:
        if phpsem.php_to_number(task.get("done")) == 0:
            events.append({"title": t("Task due") + ": " + str(task.get("name")), "start": task.get("due_date"), "date_format": "date"})
    for chore in chores:
        assigned = ""
        uid = chore.get("next_execution_assigned_to_user_id")
        if not phpsem.php_empty(uid):
            user = next((u for u in users if phpsem.php_loose_eq(u.get("id"), uid)), None)
            name = _chores.user_display_name(user) if user else ""
            assigned = " (" + t("assigned to %s", name).replace("%s", name) + ")"
        events.append({"title": t("Chore due") + ": " + str(chore.get("name")) + assigned,
                       "start": _chores.next_estimated_execution_time(chore, chores_log, now), "date_format": "datetime"})
    for b in batteries:
        events.append({"title": t("Battery charge cycle due") + ": " + str(b.get("name")),
                       "start": _chores.battery_next_charge_time(b, cycles), "date_format": "datetime"})
    return events


def _escape(text):
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def render_ical(events, now):
    """GET /api/calendar/ical: a VCALENDAR (PRODID grocy) with one VEVENT per event, start = end.

    Date events are all-day (VALUE=DATE); date-time events are floating local times (no UTC).
    A missing start becomes now (PHP `new DateTime(null)`). The app renders with eluceo/ical
    0.15.1, which is not in the repository; this follows RFC 5545 and that library's settings
    (setNoTime, setUseUtc(false)), not its exact property order (see the questions file).
    Basis: controllers/CalendarApiController.php#Ical.
    """
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:grocy"]
    stamp = now.strftime("%Y%m%dT%H%M%S")
    for e in events:
        start = sqltime.parse(e.get("start")) if e.get("start") not in (None, "") else now
        if start is None:
            start = now
        lines.append("BEGIN:VEVENT")
        lines.append("UID:" + uuid.uuid4().hex)
        lines.append("DTSTAMP:" + stamp)
        if e.get("date_format") == "date":
            lines.append("DTSTART;VALUE=DATE:" + start.strftime("%Y%m%d"))
            lines.append("DTEND;VALUE=DATE:" + start.strftime("%Y%m%d"))
        else:
            lines.append("DTSTART:" + start.strftime("%Y%m%dT%H%M%S"))
            lines.append("DTEND:" + start.strftime("%Y%m%dT%H%M%S"))
        lines.append("SUMMARY:" + _escape(e.get("title")))
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
