"""Exports of wger 2.1: iCalendar files of workouts and schedules, and PDF documents.

Standard library only. Dates are 'YYYY-MM-DD' text.
"""

import datetime
import random
import string

WGER_VERSION = '2.1'  # wger/__init__.py#get_version for VERSION (2, 1, 0, 'final', 1)


def _date(value):
    return datetime.date.fromisoformat(str(value)[:10])


def next_weekday(date, weekday):
    """Return the first date strictly after ``date`` that falls on ``weekday`` (0 Monday … 6 Sunday).

    Basis: ``wger/utils/helpers.py#next_weekday``. Called by the app.
    """
    days_ahead = weekday - date.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    return date + datetime.timedelta(days_ahead)


def _uid(site):
    # icalendar UIDGenerator.uid: '<YYYYMMDDTHHMMSS>-<16 random chars>@<host>'
    stamp = datetime.datetime.now().strftime('%Y%m%dT%H%M%S')
    rnd = ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(16))
    return '%s-%s@%s' % (stamp, rnd, site)


def _escape(text):
    return text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def _events(days, duration_weeks, start_date, site):
    start = _date(start_date)
    end = start + datetime.timedelta(weeks=int(duration_weeks))
    lines = []
    for day in days:
        names = day.get('exercise_names') or []
        description = ', '.join(names) if names else day['description']
        for weekday_id in day['weekday_ids']:
            on = next_weekday(start, weekday_id - 1).strftime('%Y%m%d')
            lines += ['BEGIN:VEVENT',
                      'SUMMARY:' + _escape(day['description']),
                      'DESCRIPTION:' + _escape(description),
                      'DTSTART;VALUE=DATE:' + on,
                      'DTEND;VALUE=DATE:' + on,
                      'RRULE:FREQ=WEEKLY;UNTIL=' + end.strftime('%Y%m%d'),
                      'UID:' + _uid(site),
                      'PRIORITY:5',
                      'END:VEVENT']
    return lines


def _calendar(lines):
    return '\r\n'.join(['BEGIN:VCALENDAR', 'PRODID:-//wger Workout Manager//wger.de//',
                        'VERSION:' + WGER_VERSION] + lines + ['END:VCALENDAR']) + '\r\n'


def workout_ical(days, duration_weeks, start_date, site):
    """Return the iCalendar text of a workout.

    days: the workout's wger.manager_day rows as dicts with 'description',
    'weekday_ids' (wger.manager_day_day.daysofweek_id, 1 Monday … 7 Sunday) and
    'exercise_names' (names of the exercises of its sets, in set order).
    duration_weeks: wger.core_userprofile.workout_duration of the owner.
    start_date: the workout's creation_date. site: the domain used in UIDs.
    One weekly event per day and weekday, from the first such weekday after
    start_date until start_date + duration weeks; summary the day's description,
    description its exercises (or the day's description when it has none).
    The app puts the wger version (2.1) in the VERSION property.

    Basis: ``wger/manager/views/ical.py#export``; ``#get_events_workout``; ``#get_calendar``.
    Called by the app.
    """
    return _calendar(_events(days, duration_weeks, start_date, site))


def schedule_ical(steps, today, site):
    """Return the iCalendar text of a schedule.

    steps: the schedule's steps in order, as dicts with 'duration' (weeks) and
    'days' (as in ``workout_ical``). The first step starts today (not the
    schedule's start_date), each next one after the previous one's weeks.
    Basis: ``wger/manager/views/ical.py#export_schedule``. Called by the app.
    """
    lines = []
    start = _date(today)
    for step in steps:
        lines += _events(step['days'], step['duration'], start.isoformat(), site)
        start = start + datetime.timedelta(weeks=int(step['duration']))
    return _calendar(lines)


def _pdf_text(s):
    s = s.encode('latin-1', 'replace').decode('latin-1')
    return s.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def text_pdf(title, lines):
    """Return a PDF (bytes) of A4 pages with a title and one text line per entry.

    title: the document title (e.g. the schedule's name, "Nutritional plan").
    lines: the text lines in order (e.g. per training day its exercises and
    "<sets> × <reps>" texts and empty log columns; per meal its time and items
    "<amount>g <ingredient>" or "<amount> × <unit> <ingredient>", then the plan's
    nutritional values; a footer line with the page URL and date).
    The app lays these out with reportlab tables, logos and images
    (``wger/manager/helpers.py#render_workout_day``, ``wger/utils/pdf.py``);
    this keeps the same content in a plain one-column layout.

    Basis: ``wger/manager/views/pdf.py``; ``wger/manager/views/schedule.py#export_pdf_log``,
    ``#export_pdf_table``; ``wger/nutrition/views/plan.py#export_pdf``. Called by the app.
    """
    per_page = 60
    pages = [lines[i:i + per_page] for i in range(0, max(len(lines), 1), per_page)] or [[]]
    objects = []
    kids = []
    font_id = 3
    objects.append(None)  # 1 catalog
    objects.append(None)  # 2 pages
    objects.append(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
    for n, page in enumerate(pages):
        ops = ['BT', '/F1 14 Tf', '50 800 Td', '(%s) Tj' % _pdf_text(title) if n == 0 else '', 'ET',
               'BT', '/F1 10 Tf', '50 770 Td', '12 TL']
        for line in page:
            ops.append('(%s) Tj T*' % _pdf_text(line))
        ops.append('ET')
        stream = '\n'.join(o for o in ops if o).encode('latin-1')
        objects.append(b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream')
        content_id = len(objects)
        objects.append(('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] '
                        '/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>'
                        % (font_id, content_id)).encode())
        kids.append(len(objects))
    objects[0] = b'<< /Type /Catalog /Pages 2 0 R >>'
    objects[1] = ('<< /Type /Pages /Kids [%s] /Count %d >>'
                  % (' '.join('%d 0 R' % k for k in kids), len(kids))).encode()
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % i + obj + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    for off in offsets:
        out += b'%010d 00000 n \n' % off
    out += b'trailer\n<< /Size %d /Root 1 0 R /Info << /Title (%s) /Author (wger Workout Manager) >> >>\nstartxref\n%d\n%%%%EOF\n' % (
        len(objects) + 1, _pdf_text(title).encode('latin-1'), xref)
    return bytes(out)
