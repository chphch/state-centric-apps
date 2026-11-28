"""Files wger 1.7 reads in or hands out: weight CSV import/export, gym member CSV, iCal.

Basis: wger/weight/helpers.py#parse_weight_csv, wger/weight/views.py#export_csv,
wger/gym/views/export.py#users, wger/gym/views/gym.py#gym_new_user_info_export,
wger/manager/views/ical.py, wger/utils/helpers.py#next_weekday.
Standard library only.
"""

import csv
import datetime
import decimal
import io
import random
import string

APP_VERSION = '1.7'   # wger/__init__.py#get_version for VERSION (1, 7, 0, 'final', 1)
MAX_ROW_COUNT = 1000


def parse_weight_csv(text, date_format, existing_dates):
    """Parse pasted CSV text of body weights.

    Basis: wger/weight/helpers.py#parse_weight_csv.
    text: the pasted text; the dialect is sniffed (csv.Sniffer), 'excel' when that fails.
    date_format: one of '%d.%m.%Y', '%d.%m.%y', '%Y-%m-%d', '%y-%m-%d', '%m/%d/%Y', '%m/%d/%y'.
    existing_dates: set of dates the user already has an entry for.
    Each row is (date, weight); a decimal comma is accepted. A row goes to the errors when the
    date or the number does not parse, a column is missing, its date is already in the database
    or appeared in an earlier accepted row. Processing stops after 1001 rows.
    Returns (entries, error_rows): entries a list of (date, Decimal weight) to add;
    weights are not range-checked (weight_weightentry.R2 does not apply).
    Called by the app (weight_weightentry.C3: once for the preview, once to save).
    """
    try:
        dialect = csv.Sniffer().sniff(text)
    except csv.Error:
        dialect = 'excel'
    reader = csv.reader(io.StringIO(text), dialect)
    seen = set()
    entries, errors = [], []
    row_count = 0
    for row in reader:
        try:
            parsed_date = datetime.datetime.strptime(row[0], date_format).date()
            parsed_weight = decimal.Decimal(row[1].replace(',', '.'))
            if parsed_date not in seen and parsed_date not in existing_dates:
                entries.append((parsed_date, parsed_weight))
                seen.add(parsed_date)
            else:
                errors.append(row)
        except (ValueError, IndexError, decimal.InvalidOperation):
            errors.append(row)
        row_count += 1
        if row_count > MAX_ROW_COUNT:
            break
    return entries, errors


def weight_csv(entries, header=('Weight', 'Date')):
    """CSV export of a user's body weight entries.

    Basis: wger/weight/views.py#export_csv (header translated into the page language by the app;
    file name Weightdata.csv).
    entries: list of (weight, date) in date order.
    Returns the CSV text (excel dialect).
    Called by the app.
    """
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(list(header))
    for weight, date in entries:
        writer.writerow([weight, date])
    return buf.getvalue()


def gym_members_csv(gym_name, members):
    """Export of the members of a gym.

    Basis: wger/gym/views/export.py#users: tab separated, every field quoted; one row per
    account of the gym without staff permission.
    members: list of dicts with 'id', 'username', 'email', 'first_name', 'last_name', 'gender'
    ('1', '2' or None), 'age', and the address 'zip_code', 'city', 'street', 'phone' taken from
    the member's contract the app's `contract_member.last()` returns (empty strings without
    contract).
    Returns the text (file name User-data-gym-<gym id>-<YYYY>-<MM>-<DD>.csv).
    Called by the app.
    """
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter='\t', quoting=csv.QUOTE_ALL)
    writer.writerow(['Nr.', 'Gym', 'Username', 'Email', 'First name', 'Last name', 'Gender',
                     'Age', 'ZIP code', 'City', 'Street', 'Phone'])
    gender_name = {'1': 'Male', '2': 'Female'}
    for m in members:
        writer.writerow([m['id'], gym_name, m['username'], m['email'], m['first_name'],
                         m['last_name'], gender_name.get(m.get('gender'), m.get('gender') or ''),
                         m.get('age'), m.get('zip_code', ''), m.get('city', ''),
                         m.get('street', ''), m.get('phone', '')])
    return buf.getvalue()


def new_member_csv(username, first_name, last_name, gym_name, password):
    """CSV with the login data of a member just added by gym staff.

    Basis: wger/gym/views/gym.py#gym_new_user_info_export (file name
    User-data-<YYYY>-<MM>-<DD>-<username>.csv).
    Returns the CSV text.
    Called by the app (from session.new_member_id / new_member_password).
    """
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['Username', 'First name', 'Last name', 'Gym', 'Password'])
    writer.writerow([username, first_name, last_name, gym_name, password])
    return buf.getvalue()


def next_weekday(date, weekday):
    """First date strictly after `date` falling on `weekday` (0 Monday … 6 Sunday).

    Basis: wger/utils/helpers.py#next_weekday.
    Called by the app (iCal events).
    """
    days_ahead = weekday - date.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    return date + datetime.timedelta(days_ahead)


def _uid(domain, now):
    chars = string.ascii_letters + string.digits
    unique = ''.join(random.choice(chars) for _ in range(16))
    return '%s-%s@%s' % (now.strftime('%Y%m%dT%H%M%S'), unique, domain)


def _escape(text):
    return (text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
            .replace('\n', '\\n'))


def _events(days, start_date, weeks, domain, now):
    end_date = start_date + datetime.timedelta(weeks=weeks)
    lines = []
    for day in days:
        description = ', '.join(day['exercise_names']) if day['exercise_names'] else day['description']
        for weekday_id in day['weekday_ids']:
            d = next_weekday(start_date, weekday_id - 1).strftime('%Y%m%d')
            lines += ['BEGIN:VEVENT',
                      'SUMMARY:%s' % _escape(day['description']),
                      'DESCRIPTION:%s' % _escape(description),
                      'DTSTART;VALUE=DATE:%s' % d,
                      'DTEND;VALUE=DATE:%s' % d,
                      'RRULE:FREQ=WEEKLY;UNTIL=%s' % end_date.strftime('%Y%m%d'),
                      'UID:%s' % _uid(domain, now),
                      'PRIORITY:5',
                      'END:VEVENT']
    return lines


def _calendar(event_lines):
    lines = ['BEGIN:VCALENDAR', 'PRODID:-//wger Workout Manager//wger.de//',
             'VERSION:%s' % APP_VERSION] + event_lines + ['END:VCALENDAR']
    return '\r\n'.join(lines) + '\r\n'


def workout_ical(days, start_date, weeks, domain, now=None):
    """iCalendar file of a workout.

    Basis: wger/manager/views/ical.py#export and #get_events_workout: one weekly event per
    training day and weekday, first on the next such weekday strictly after the start date,
    repeating until start + weeks; summary = day description; description = the day's exercise
    names joined by ', ' (the description when none); priority 5; UID '<time>-<random>@<domain>'.
    days: list of {'description', 'weekday_ids', 'exercise_names'} in canonical order.
    start_date: the workout's creation_date; weeks: the owner's workout_duration.
    domain: the django_site domain (site_settings site_domain).
    Returns the text (file name Calendar-workout-<id>.ics; the app puts its version '1.7' in
    VERSION as it does).
    Called by the app (owner, or anyone with a valid share token).
    """
    now = now or datetime.datetime.utcnow()
    return _calendar(_events(days, start_date, weeks, domain, now))


def schedule_ical(steps, today, domain, now=None):
    """iCalendar file of a schedule.

    Basis: wger/manager/views/ical.py#export_schedule: the steps in order, the first starting
    today (not at the schedule's start_date), each lasting its duration in weeks.
    steps: list of (days, duration) with days as in workout_ical.
    Returns the text (file name Calendar-schedule-<id>.ics).
    Called by the app.
    """
    now = now or datetime.datetime.utcnow()
    lines = []
    start = today
    for days, duration in steps:
        lines += _events(days, start, duration, domain, now)
        start = start + datetime.timedelta(weeks=duration)
    return _calendar(lines)
