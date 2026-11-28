"""Calendar events and the iCal feed of Grocy v4.2.0. Standard library only.

Inputs are rows in stored form; the "current" rows are what the views
``stock_current``, ``tasks_current``, ``chores_current`` and
``batteries_current`` give (see ``stock.stock_current``,
``chores.next_estimated_execution_time``,
``batteries.next_estimated_charge_time``).
"""

import uuid
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None


def _url(base_url: str, path: str) -> str:
    """``UrlManager::ConstructUrl``: the base URL without its trailing slash,
    then the path."""
    return (base_url or "/").rstrip("/") + path


def _display_name(user) -> str:
    first = user.get("first_name") or ""
    last = user.get("last_name") or ""
    if first and last:
        return first + " " + last
    return first or last or user["username"]


def calendar_events(products_current, product_names, tasks, chores_current, chores, users, batteries_current,
                    batteries, meal_plan, sections, recipes, settings, flags, base_url="/"):
    """Events ``{title, start, date_format, link, color[, allDay, description]}``
    shown by the calendar page and the iCal feed, in the order stock, tasks,
    chores, batteries, meal plan recipes, notes, products.

    Basis: ``app/services/CalendarService.php#GetEvents``:
    - feature flag STOCK_BEST_BEFORE_DATE_TRACKING: per current-stock row with
      amount > 0, "Product due: <name>" at its due date;
    - TASKS: per current task (``done`` 0) "Task due: <name>" at ``due_date``;
    - CHORES: per current chore "Chore due: <name>" (+ " (assigned to <display
      name>)") at its next time, all-day for date-only chores;
    - BATTERIES: "Battery charge cycle due: <name>" at the next charge time;
    - RECIPES_MEALPLAN: per meal plan entry of type recipe, note and product,
      "Meal plan recipe|note|product: [<section name>: ]<name>" on its day, at
      the section's ``time_info`` when set;
    each coloured by the user's ``calendar_color_*`` setting. ``chores``,
    ``batteries`` (active only), ``recipes`` (type ``normal`` only),
    ``product_names``, ``sections`` map ids to rows/names; ``users`` is a list;
    ``flags`` maps feature flag names (without ``FEATURE_FLAG_``) to booleans.
    Texts are the English templates (translations out of scope).
    """
    events = []
    if flags.get("STOCK_BEST_BEFORE_DATE_TRACKING", True):
        for r in products_current:
            if (r.get("amount") or 0) > 0:
                events.append({"title": "Product due: " + str(product_names.get(r["product_id"])), "start": r.get("best_before_date"),
                               "date_format": "date", "link": _url(base_url, "/stockoverview"), "color": settings.get("calendar_color_products")})
    if flags.get("TASKS", True):
        for t in tasks:
            if int(t.get("done") or 0) == 0:
                events.append({"title": "Task due: " + t["name"], "start": t.get("due_date"), "date_format": "date",
                               "link": _url(base_url, "/tasks"), "color": settings.get("calendar_color_tasks")})
    if flags.get("CHORES", True):
        by_user = {u["id"]: u for u in users}
        for c in chores_current:
            chore = chores.get(c["chore_id"])
            if chore is None:
                continue
            assigned = ""
            uid = c.get("next_execution_assigned_to_user_id")
            if uid:
                assigned = " (assigned to %s)" % (_display_name(by_user[uid]) if uid in by_user else "")
            events.append({"title": "Chore due: " + chore["name"] + assigned, "start": c.get("next_estimated_execution_time"),
                           "date_format": "datetime", "link": _url(base_url, "/choresoverview"),
                           "allDay": int(chore.get("track_date_only") or 0) == 1, "color": settings.get("calendar_color_chores")})
    if flags.get("BATTERIES", True):
        for b in batteries_current:
            battery = batteries.get(b["battery_id"])
            events.append({"title": "Battery charge cycle due: " + (battery["name"] if battery else ""),
                           "start": b.get("next_estimated_charge_time"), "date_format": "datetime",
                           "link": _url(base_url, "/batteriesoverview"), "color": settings.get("calendar_color_batteries")})
    if flags.get("RECIPES_MEALPLAN", True):
        def placed(entry):
            section = sections.get(entry.get("section_id")) or {}
            start, fmt = entry["day"], "date"
            if section.get("time_info"):
                start, fmt = entry["day"] + " " + section["time_info"] + ":00", "datetime"
            prefix2 = section["name"] + ": " if section.get("name") else ""
            return start, fmt, prefix2
        colour = settings.get("calendar_color_meal_plan")
        for e in (m for m in meal_plan if m.get("type") == "recipe"):
            start, fmt, p2 = placed(e)
            recipe = recipes.get(e.get("recipe_id"))
            events.append({"title": "Meal plan recipe: " + p2 + (recipe["name"] if recipe else ""), "start": start, "date_format": fmt,
                           "description": _url(base_url, "/mealplan?week=" + e["day"]),
                           "link": _url(base_url, "/recipes?recipe=%s#fullscreen" % e.get("recipe_id")), "color": colour})
        for e in (m for m in meal_plan if m.get("type") == "note"):
            start, fmt, p2 = placed(e)
            events.append({"title": "Meal plan note: " + p2 + (e.get("note") or ""), "start": start, "date_format": fmt,
                           "link": _url(base_url, "/mealplan?start=" + start), "color": colour})
        for e in (m for m in meal_plan if m.get("type") == "product"):
            start, fmt, p2 = placed(e)
            events.append({"title": "Meal plan product: " + p2 + str(product_names.get(e.get("product_id")) or ""), "start": start,
                           "date_format": fmt, "link": _url(base_url, "/mealplan?start=" + start), "color": colour})
    return events


def _escape(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545 line folding at 75 octets without splitting a UTF-8 character."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts = []
    while raw:
        cut = 75 if not parts else 74
        chunk = raw[:cut]
        while len(chunk) < len(raw) and chunk and (raw[len(chunk)] & 0xC0) == 0x80:
            chunk = chunk[:-1]
        parts.append(chunk.decode("utf-8"))
        raw = raw[len(chunk):]
    return "\r\n ".join(parts)


def ical(events, tz_name: str) -> str:
    """The iCal document of ``GET /api/calendar/ical``: one VEVENT per event
    that has a start; date events and all-day chores as a single day
    (``DTSTART;VALUE=DATE``), others as a zero-length span in the server time
    zone (``TZID=<tz_name>``), summary = title, description = the event's
    description or empty; product id ``Grocy``; a VTIMEZONE for ``tz_name``
    when there is at least one event.

    Basis: ``app/controllers/CalendarApiController.php#Ical`` (eluceo/ical).
    The VTIMEZONE here carries one STANDARD block with the zone's offset at
    the first event, where eluceo lists the zone's transitions between the
    first and last event; UID and DTSTAMP are generated per event as eluceo
    does.
    """
    lines = ["BEGIN:VCALENDAR", "PRODID:Grocy", "VERSION:2.0", "CALSCALE:GREGORIAN"]
    body = []
    first = None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for ev in events:
        start = ev.get("start")
        if not start:
            continue
        body += ["BEGIN:VEVENT", "UID:" + uuid.uuid4().hex, "DTSTAMP:" + stamp]
        if ev.get("date_format") == "date" or ev.get("allDay"):
            d = datetime.strptime(start[:10], "%Y-%m-%d")
            body.append("DTSTART;VALUE=DATE:" + d.strftime("%Y%m%d"))
        else:
            d = datetime.strptime(start, "%Y-%m-%d %H:%M:%S")
            body.append("DTSTART;TZID=%s:%s" % (tz_name, d.strftime("%Y%m%dT%H%M%S")))
            body.append("DTEND;TZID=%s:%s" % (tz_name, d.strftime("%Y%m%dT%H%M%S")))
        body.append("SUMMARY:" + _escape(ev.get("title")))
        body.append("DESCRIPTION:" + _escape(ev.get("description") or ""))
        body.append("END:VEVENT")
        first = d if first is None or d < first else first
    if first is not None and ZoneInfo is not None:
        offset = first.replace(tzinfo=ZoneInfo(tz_name)).utcoffset()
        minutes = int(offset.total_seconds() // 60)
        sign = "+" if minutes >= 0 else "-"
        off = "%s%02d%02d" % (sign, abs(minutes) // 60, abs(minutes) % 60)
        lines += ["BEGIN:VTIMEZONE", "TZID:" + tz_name, "BEGIN:STANDARD", "DTSTART:" + first.strftime("%Y%m%dT%H%M%S"),
                  "TZOFFSETFROM:" + off, "TZOFFSETTO:" + off, "END:STANDARD", "END:VTIMEZONE"]
    lines += body + ["END:VCALENDAR"]
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
