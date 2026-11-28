"""Calendar events and the iCal feed of Grocy v3.1.3.

Mirrors services/CalendarService.php#GetEvents and
controllers/CalendarApiController.php#Ical (eluceo/ical). Standard library only.
"""

from __future__ import annotations

import datetime as _dt
import importlib.util as _ilu
import os as _os
import sysconfig as _sysconfig
import uuid as _uuid


def _load_stdlib_calendar():
    path = _os.path.join(_sysconfig.get_paths()["stdlib"], "calendar.py")
    spec = _ilu.spec_from_file_location("_stdlib_calendar", path)
    module = _ilu.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# This file shares its name with the standard library module `calendar`. When the
# library folder is on sys.path it is found first (also by stdlib modules such as
# email._parseaddr), so it re-exports the standard module's names before its own.
_stdlib_calendar = _load_stdlib_calendar()
for _name in dir(_stdlib_calendar):
    if not _name.startswith("__"):
        globals()[_name] = getattr(_stdlib_calendar, _name)

try:
    from .state import rows, by_id, num, truthy, loose_eq, php_empty, cfg
    from . import stock, chores, batteries, recipes
    from .auth import display_name
except ImportError:
    from state import rows, by_id, num, truthy, loose_eq, php_empty, cfg
    import stock
    import chores
    import batteries
    import recipes
    from auth import display_name


def calendar_events(state, *, config=None, now=None, translate=None, base_url="/") -> list:
    """Events shown in the calendar and the iCal feed.

    Basis: services/CalendarService.php#GetEvents — with the matching
    feature flags: products in stock with amount > 0 at their due date;
    current tasks at their due date; active chores at their next time
    ("(assigned to <name>)", all-day when date-only); active batteries at
    their next charge; meal plan recipes per day recipe, notes and products
    at their day. Titles are translated by `translate` (English when None).
    """
    tr = translate or (lambda s, *a: (s % a) if a else s)
    now = now or _dt.datetime.now()
    url = lambda p: base_url.rstrip("/") + p
    events = []
    if cfg(config, "FEATURE_FLAG_STOCK_BEST_BEFORE_DATE_TRACKING"):
        for r in stock.current_stock(state):
            if num(r["amount"]) > 0:
                p = by_id(state, "products", r["product_id"])
                events.append({"title": tr("Product due") + ": " + (p.get("name") if p else ""),
                               "start": r["best_before_date"], "date_format": "date", "link": url("/stockoverview")})
    if cfg(config, "FEATURE_FLAG_TASKS"):
        for t in rows(state, "tasks"):
            if not truthy(t.get("done")):
                events.append({"title": tr("Task due") + ": " + str(t.get("name")), "start": t.get("due_date"),
                               "date_format": "date", "link": url("/tasks")})
    if cfg(config, "FEATURE_FLAG_CHORES"):
        for c in chores.chores_current(state, now):
            chore = by_id(state, "chores", c["chore_id"])
            assigned = ""
            if not php_empty(c.get("next_execution_assigned_to_user_id")):
                u = by_id(state, "users", c["next_execution_assigned_to_user_id"])
                assigned = " (" + tr("assigned to %s", display_name(u) if u else "") + ")"
            events.append({"title": tr("Chore due") + ": " + str(chore.get("name")) + assigned,
                           "start": c["next_estimated_execution_time"], "date_format": "datetime",
                           "link": url("/choresoverview"), "allDay": int(num(chore.get("track_date_only"))) == 1})
    if cfg(config, "FEATURE_FLAG_BATTERIES"):
        for b in batteries.batteries_current(state):
            battery = by_id(state, "batteries", b["battery_id"])
            events.append({"title": tr("Battery charge cycle due") + ": " + str(battery.get("name")),
                           "start": b["next_estimated_charge_time"], "date_format": "datetime",
                           "link": url("/batteriesoverview")})
    if cfg(config, "FEATURE_FLAG_RECIPES"):
        resolved = recipes.recipes_nestings_resolved(state)
        for day in [r for r in rows(state, "recipes") if r.get("type") == recipes.MEALPLAN_DAY]:
            for n in resolved:
                if loose_eq(n["recipe_id"], day["id"]) and not loose_eq(n["includes_recipe_id"], day["id"]):
                    inc = by_id(state, "recipes", n["includes_recipe_id"])
                    events.append({"title": tr("Meal plan recipe") + ": " + str(inc.get("name") if inc else ""),
                                   "start": day.get("name"), "date_format": "date",
                                   "description": url("/mealplan?week=" + str(day.get("name"))),
                                   "link": url("/recipes?recipe=%s#fullscreen" % n["includes_recipe_id"])})
        for m in rows(state, "meal_plan"):
            if m.get("type") == "note":
                events.append({"title": tr("Meal plan note") + ": " + str(m.get("note")), "start": m.get("day"),
                               "date_format": "date"})
        for m in rows(state, "meal_plan"):
            if m.get("type") == "product":
                p = by_id(state, "products", m.get("product_id"))
                events.append({"title": tr("Meal plan product") + ": " + str(p.get("name") if p else ""),
                               "start": m.get("day"), "date_format": "date"})
    return events


def _esc(text):
    return str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def to_ical(events, tz_name="UTC", *, now=None) -> str:
    """The iCal file of the events (`grocy.ics`).

    Basis: controllers/CalendarApiController.php#Ical — events without a
    start are skipped; date events and all-day events are single days
    (first 10 characters of the start); others are a zero-length time span
    at the start in local time; summary = title, description = description;
    a time zone section covers the events. UID and DTSTAMP are generated
    here, as eluceo/ical does, so they differ from the app's.
    """
    now = now or _dt.datetime.utcnow()
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:grocy", "CALSCALE:GREGORIAN"]
    for e in events:
        if e.get("start") is None:
            continue
        lines += ["BEGIN:VEVENT", "UID:%s" % _uuid.uuid4().hex, "DTSTAMP:%s" % now.strftime("%Y%m%dT%H%M%SZ")]
        start = str(e["start"])
        if e.get("date_format") == "date" or e.get("allDay"):
            d = start[:10].replace("-", "")
            lines.append("DTSTART;VALUE=DATE:%s" % d)
        else:
            t = _dt.datetime.strptime(start[:19], "%Y-%m-%d %H:%M:%S").strftime("%Y%m%dT%H%M%S")
            lines += ["DTSTART;TZID=%s:%s" % (tz_name, t), "DTEND;TZID=%s:%s" % (tz_name, t)]
        lines.append("SUMMARY:%s" % _esc(e.get("title", "")))
        lines.append("DESCRIPTION:%s" % _esc(e.get("description", "")))
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
