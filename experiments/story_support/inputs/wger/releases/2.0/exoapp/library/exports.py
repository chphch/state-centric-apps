"""wger 2.0 — files the app produces from the state: iCalendar and PDF.

Rows are dicts keyed by the wger.* column names; dates are datetime.date.
Standard library only, so the PDF writer below lays out the same cell
contents the app builds, as plain text lines; reportlab's styling (logo,
colours, borders, cell spans, exercise images) is not reproduced.
"""

import datetime
import random
import string

from workouts import days_in_display_order, exercises_of_set, reps_smart_text

APP_VERSION = "2.0"  # wger/__init__.py#get_version for VERSION (2, 0, 0, 'final', 1)


def next_weekday(date, weekday):
    """The first date strictly after `date` that falls on `weekday` (0 = Monday).

    basis: wger/utils/helpers.py#next_weekday
    """
    days_ahead = weekday - date.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    return date + datetime.timedelta(days_ahead)


def workout_title(workout):
    """How a workout is named in PDFs and mails: its comment, else 'Workout (<creation_date>)'.

    basis: wger/manager/models.py#Workout.__str__
    """
    return workout["comment"] if workout["comment"] else "Workout ({0})".format(workout["creation_date"])


def _ical_escape(text):
    return (str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\n", "\\n"))


def _uid(host_name, now):
    # icalendar.tools.UIDGenerator.uid: '<now as iCal datetime>-<16 random chars>@<host>'
    rnd = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(16))
    return "{0}-{1}@{2}".format(now.strftime("%Y%m%dT%H%M%S"), rnd, host_name)


def workout_events(workout, days, day_weekdays, sets, settings, exercise_names, duration_weeks,
                   start_date=None, site_domain="example.com", now=None):
    """VEVENT blocks for one workout: one weekly event per day and weekday.

    start_date defaults to the workout's creation_date; events start on the
    next such weekday after it (weekday id − 1) and repeat weekly until
    start_date + duration_weeks.  Summary = day description; description =
    the day's exercise names joined by ', ', or the description when none.

    basis: wger/manager/views/ical.py#get_events_workout
    """
    now = now or datetime.datetime.now()
    start = start_date if start_date else workout["creation_date"]
    end = start + datetime.timedelta(weeks=duration_weeks)
    own_days = [d for d in days if d["training"] == workout["id"]]
    out = []
    for day in days_in_display_order(own_days, day_weekdays):
        names = []
        for s in sorted([s for s in sets if s["exerciseday"] == day["id"]],
                        key=lambda s: (s["order"] is None, s["order"] or 0, s["id"])):
            own = [x for x in settings if x["set"] == s["id"]]
            for ex in exercises_of_set(own):
                names.append(exercise_names[ex])
        description = ", ".join(names) if names else day["description"]
        for wd in sorted(w["daysofweek"] for w in day_weekdays if w["day"] == day["id"]):
            d = next_weekday(start, wd - 1).strftime("%Y%m%d")
            out.append("\r\n".join([
                "BEGIN:VEVENT",
                "SUMMARY:" + _ical_escape(day["description"]),
                "DTSTART;VALUE=DATE:" + d,
                "DTEND;VALUE=DATE:" + d,
                "UID:" + _uid(site_domain, now),
                "DESCRIPTION:" + _ical_escape(description),
                "PRIORITY:5",
                "RRULE:FREQ=WEEKLY;UNTIL=" + end.strftime("%Y%m%d"),
                "END:VEVENT"]))
    return out


def calendar_file(events):
    """Wrap VEVENT blocks into the .ics file the app sends (PRODID wger, VERSION = app version).

    basis: wger/manager/views/ical.py#get_calendar; #export; #export_schedule
    """
    lines = ["BEGIN:VCALENDAR", "VERSION:" + APP_VERSION, "PRODID:-//wger Workout Manager//wger.de//"]
    body = "\r\n".join(lines + events + ["END:VCALENDAR"]) + "\r\n"
    return body.encode("utf-8")


def schedule_events(schedule, steps, workouts, days, day_weekdays, sets, settings, exercise_names,
                    today, site_domain="example.com"):
    """VEVENTs for a schedule: its steps in order, the first starting today, each lasting its duration.

    basis: wger/manager/views/ical.py#export_schedule
    """
    out = []
    start = today
    for step in sorted([s for s in steps if s["schedule"] == schedule["id"]],
                       key=lambda s: (s.get("order", 1), s["id"])):
        w = next(w for w in workouts if w["id"] == step["workout"])
        out += workout_events(w, days, day_weekdays, sets, settings, exercise_names, int(step["duration"]),
                              start, site_domain)
        start = start + datetime.timedelta(weeks=int(step["duration"]))
    return out


def workout_day_rows(day, weekday_names, sets, settings, exercise_names, repetition_unit_names,
                     weight_unit_names, nr_of_weeks=7, only_table=False):
    """The cells of one day's table in the workout PDF.

    Header '<weekday names>: <description>', a 'Date' row, a header row
    'Nr., Exercise, Reps' + 'Weight' per week (no week columns when
    only_table), then one row per exercise: '#<set number>', exercise name,
    smart reps text, empty week cells.

    basis: wger/manager/helpers.py#render_workout_day
    """
    if only_table:
        nr_of_weeks = 0
    rows = [["{0}: {1}".format(", ".join(weekday_names), day["description"])],
            ["Date ", "", ""] + [""] * nr_of_weeks,
            ["Nr.", "Exercise", "Reps"] + ["Weight"] * nr_of_weeks]
    count = 1
    for s in sorted([s for s in sets if s["exerciseday"] == day["id"]],
                    key=lambda s: (s["order"] is None, s["order"] or 0, s["id"])):
        own = [x for x in settings if x["set"] == s["id"]]
        for ex in exercises_of_set(own):
            rows.append(["#{0}".format(count), exercise_names[ex],
                         reps_smart_text(s, own, ex, repetition_unit_names, weight_unit_names)]
                        + [""] * nr_of_weeks)
        count += 1
    return rows


def nutrition_plan_rows(plan, meals, items_by_meal, ingredient_names, unit_names, plan_values):
    """The cells of the nutrition plan PDF: meals (numbered by position, with HH:MM) and their items, then the totals.

    Items show '<amount, 0 decimals>g' or '<amount> × <unit name>' and the
    ingredient name; totals list energy, protein, carbohydrates, sugar, fat,
    saturated fat, fibres and sodium with percent and per-kg where the app
    shows them.

    basis: wger/nutrition/views/plan.py#export_pdf
    """
    rows = []
    for i, meal in enumerate(sorted(meals, key=lambda m: (m["time"] is None, m["time"] or datetime.time(), m["id"])), 1):
        rows.append(["Nr. {0}".format(i) + (" - " + meal["time"].strftime("%H:%M") if meal["time"] else "")])
        for item in items_by_meal.get(meal["id"], []):
            unit = "g" if item["weight_unit"] is None else " × " + unit_names[item["weight_unit"]]
            rows.append(["{0:.0f}{1}".format(item["amount"], unit), ingredient_names[item["ingredient"]]])
    if plan["description"]:
        rows.insert(0, [plan["description"]])
    t, p, k = plan_values["total"], plan_values["percent"], plan_values["per_kg"]
    rows += [["Nutritional data"], ["Macronutrients", "Total", "Percent of energy", "g per body kg"],
             ["Energy", str(t["energy"])],
             ["Protein", str(t["protein"]), str(p["protein"]), str(k["protein"])],
             ["Carbohydrates", str(t["carbohydrates"]), str(p["carbohydrates"]), str(k["carbohydrates"])],
             ["    Sugar content in carbohydrates", str(t["carbohydrates_sugar"])],
             ["Fat", str(t["fat"]), str(p["fat"]), str(k["fat"])],
             ["Saturated fat content in fats", str(t["fat_saturated"])],
             ["Fibres", str(t["fibres"])], ["Sodium", str(t["sodium"])]]
    return rows


def _pdf_text(s):
    # WinAnsi (cp1252) covers '×' and '–'; other characters become '?'
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("cp1252", "replace").decode("cp1252")


def simple_pdf(title, rows, footer):
    """A4 PDF with the title, the rows (cells joined by ' | ') and the footer line, as text.

    The app's footer is '<dd.mm.YYYY> - <URL> - wger Workout Manager <version>'.

    basis: wger/manager/views/pdf.py#workout_log; #workout_view; wger/utils/pdf.py#render_footer
    """
    lines = [title, ""] + [" | ".join(str(c) for c in r) for r in rows] + ["", footer]
    per_page = 60
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[]]
    objs = []
    font_id = 3
    page_ids = []
    next_id = 4
    contents = []
    for pg in pages:
        stream = "BT /F1 9 Tf 40 800 Td 12 TL " + " ".join("({0}) '".format(_pdf_text(l)) for l in pg) + " ET"
        contents.append((next_id, next_id + 1, stream))
        page_ids.append(next_id)
        next_id += 2
    objs.append((1, "<< /Type /Catalog /Pages 2 0 R >>"))
    objs.append((2, "<< /Type /Pages /Kids [{0}] /Count {1} >>".format(
        " ".join("{0} 0 R".format(p) for p in page_ids), len(page_ids))))
    objs.append((font_id, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"))
    for page_id, content_id, stream in contents:
        objs.append((page_id, "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                              "/Resources << /Font << /F1 3 0 R >> >> /Contents {0} 0 R >>".format(content_id)))
        data = stream.encode("cp1252")
        objs.append((content_id, "<< /Length {0} >>\nstream\n".format(len(data)) + stream + "\nendstream"))
    objs.sort()
    out = b"%PDF-1.4\n"
    offsets = []
    for num, body in objs:
        offsets.append(len(out))
        out += "{0} 0 obj\n{1}\nendobj\n".format(num, body).encode("cp1252")
    xref = len(out)
    out += "xref\n0 {0}\n0000000000 65535 f \n".format(len(objs) + 1).encode()
    for off in offsets:
        out += "{0:010d} 00000 n \n".format(off).encode()
    out += "trailer\n<< /Size {0} /Root 1 0 R >>\nstartxref\n{1}\n%%EOF\n".format(len(objs) + 1, xref).encode()
    return out


def pdf_footer(url, today):
    """The PDF footer line.

    basis: wger/utils/pdf.py#render_footer
    """
    return "{0} - {1} - wger Workout Manager {2}".format(today.strftime("%d.%m.%Y"), url, APP_VERSION)
