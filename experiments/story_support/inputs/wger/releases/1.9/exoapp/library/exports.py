"""Files wger 1.9 lets users download: CSV, iCalendar and PDF.

Basis: app/wger/weight/views.py#export_csv, app/wger/gym/views/export.py#users,
app/wger/gym/views/gym.py#gym_new_user_info_export,
app/wger/manager/views/ical.py, app/wger/utils/helpers.py#next_weekday,
app/wger/manager/views/pdf.py, app/wger/manager/views/schedule.py
(export_pdf_log, export_pdf_table), app/wger/manager/helpers.py#render_workout_day,
app/wger/nutrition/views/plan.py#export_pdf, app/wger/utils/pdf.py#render_footer.
"""
import csv
import datetime
import io
import random
import string

from pdf import render_pdf

VERSION = '1.9'   # wger/__init__.py#get_version


# ----------------------------------------------------------------- CSV ---

def weight_csv(entries):
    """CSV of the user's body weights.

    entries: the user's weight_weightentry rows ordered by date.
    Returns text: header 'Weight,Date' then one 'weight,date' line per entry
    (CRLF line ends). File name 'Weightdata.csv'. Called by the app.
    """
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Weight', 'Date'])
    for e in entries:
        w.writerow([e['weight'], e['date']])
    return buf.getvalue()


def gym_members_csv(gym_name, members):
    """Tab-separated, fully quoted list of a gym's members.

    members: dicts with 'id', 'username', 'email', 'first_name', 'last_name',
    'gender' ('1'/'2'/None), 'age', and the address of the member's latest
    gym_contract ('zip_code','city','street','phone'; '' when no contract).
    File name 'User-data-gym-<gym id>-<YYYY>-<MM>-<DD>.csv'.
    Returns text. Called by the app (gym managers).
    """
    buf = io.StringIO()
    w = csv.writer(buf, delimiter='\t', quoting=csv.QUOTE_ALL)
    w.writerow(['Nr.', 'Gym', 'Username', 'Email', 'First name', 'Last name', 'Gender',
                'Age', 'ZIP code', 'City', 'Street', 'Phone'])
    for m in members:
        gender = {'1': 'Male', '2': 'Female'}.get(m.get('gender'), '')
        w.writerow([m['id'], gym_name, m['username'], m['email'], m['first_name'],
                    m['last_name'], gender, m.get('age') or '', m.get('zip_code') or '',
                    m.get('city') or '', m.get('street') or '', m.get('phone') or ''])
    return buf.getvalue()


def new_user_csv(username, first_name, last_name, gym_name, password):
    """CSV with the data of a member just added by a gym manager.

    password: the plain password kept in session 'gym.user'.
    File name 'User-data-<YYYY>-<MM>-<DD>-<username>.csv'. Returns text.
    Called by the app.
    """
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Username', 'First name', 'Last name', 'Gym', 'Password'])
    w.writerow([username, first_name, last_name, gym_name, password])
    return buf.getvalue()


# ------------------------------------------------------------- iCal ---

def next_weekday(date, weekday):
    """First date after `date` that falls on weekday (0 Monday … 6 Sunday);
    never `date` itself. Basis: wger/utils/helpers.py#next_weekday."""
    days_ahead = weekday - date.weekday()
    if days_ahead <= 0:
        days_ahead += 7
    return date + datetime.timedelta(days_ahead)


def _uid(host):
    now = datetime.datetime.utcnow().strftime('%Y%m%dT%H%M%S')
    unique = ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(16))
    return '{0}-{1}@{2}'.format(now, unique, host)


def _events(days, start, weeks, host):
    out = []
    end = start + datetime.timedelta(weeks=weeks)
    for day in days:
        names = [ex['name'] for s in day['set_list'] for ex in s['exercise_list']]
        description = ', '.join(names) if names else day['description']
        for weekday_id in day['weekday_ids']:
            d = next_weekday(start, weekday_id - 1).strftime('%Y%m%d')
            out += ['BEGIN:VEVENT', 'SUMMARY:' + day['description'],
                    'DESCRIPTION:' + description, 'DTSTART;VALUE=DATE:' + d,
                    'DTEND;VALUE=DATE:' + d,
                    'RRULE:FREQ=WEEKLY;UNTIL=' + end.strftime('%Y%m%d'),
                    'UID:' + _uid(host), 'PRIORITY:5', 'END:VEVENT']
    return out


def _calendar(events):
    return '\r\n'.join(['BEGIN:VCALENDAR', 'PRODID:-//wger Workout Manager//wger.de//',
                        'VERSION:' + VERSION] + events + ['END:VCALENDAR']) + '\r\n'


def workout_ical(canonical_days, creation_date, workout_duration, site_domain):
    """iCalendar file of a workout.

    canonical_days: workouts.canonical_day results (with exercise names) in
    day order; creation_date: manager_workout.creation_date; workout_duration:
    the owner's core_userprofile.workout_duration (weeks); site_domain: for
    event UIDs. One weekly event per day and weekday, from the first such
    weekday after creation_date until creation_date + duration weeks; summary
    the day's description, description the day's exercise names.
    File name 'Calendar-workout-<id>.ics'. Returns text. Called by the app.
    """
    start = datetime.date.fromisoformat(creation_date)
    return _calendar(_events(canonical_days, start, workout_duration, site_domain))


def schedule_ical(steps, today, site_domain):
    """iCalendar file of a schedule.

    steps: the schedule's steps in order, each {'duration', 'canonical_days'};
    the first step starts today (not the schedule's start_date), each next one
    when the previous ends. File name 'Calendar-schedule-<id>.ics'.
    Returns text. Called by the app.
    """
    start = datetime.date.fromisoformat(today)
    events = []
    for step in steps:
        events += _events(step['canonical_days'], start, step['duration'], site_domain)
        start += datetime.timedelta(weeks=step['duration'])
    return _calendar(events)


# -------------------------------------------------------------- PDF ---

def _footer(url, today):
    d = datetime.date.fromisoformat(today).strftime('%d.%m.%Y')
    return ('{0} - {1} - wger Workout Manager {2}'.format(d, url, VERSION), 'small')


def _day_lines(day, weekday_names, comments, with_log_columns):
    lines = [('{0}: {1}'.format(', '.join(weekday_names[i] for i in day['weekday_ids']),
                                day['description']), 'bold')]
    if with_log_columns:
        lines.append(('Date' + ' |' * 7, 'small'))
        lines.append(('Nr. | Exercise | Reps' + ' | Weight' * 7, 'small'))
    else:
        lines.append(('Nr. | Exercise | Reps', 'small'))
    for nr, s in enumerate(day['set_list'], start=1):
        for ex in s['exercise_list']:
            text = ex['setting_text']
            if ex['has_weight']:
                text = ' / '.join(part.strip() for part in text.split('–'))
            lines.append(('{0} | {1} | {2}'.format(nr, ex['name'], text), 'small'))
            if comments:
                for c in ex['comment_list']:
                    lines.append(('    - ' + c, 'small'))
    lines.append(('', 'normal'))
    return lines


WEEKDAYS = {1: 'Monday', 2: 'Tuesday', 3: 'Wednesday', 4: 'Thursday', 5: 'Friday',
            6: 'Saturday', 7: 'Sunday'}


def workout_pdf(title, canonical_days, url, today, comments=False, log_columns=True, username=''):
    """PDF of a workout: with 7 empty weight columns per exercise (log) or
    only the table.

    title: the workout's display name; canonical_days: in day order; url:
    absolute workout link for the footer; comments: include exercise comments.
    The app can also add each exercise's main image; this writer leaves images
    out. File names 'Workout-<id>-log.pdf' / 'Workout-<id>-table.pdf'.
    Returns bytes. Called by the app.
    """
    lines = [(str(title), 'header'), ('', 'normal')]
    for day in canonical_days:
        lines += _day_lines(day, WEEKDAYS, comments, log_columns)
    lines.append(_footer(url, today))
    return render_pdf(lines, title='Workout', subject='Workout for %s' % username)


def schedule_pdf(name, steps, url, today, comments=False, log_columns=True, username=''):
    """PDF of a schedule: per step '<duration> Weeks' then its workout's days.

    steps: list of {'duration', 'canonical_days'}. File names
    'Schedule-<id>-log.pdf' / 'Schedule-<id>-table.pdf'. Returns bytes.
    Called by the app.
    """
    lines = [(str(name), 'header'), ('', 'normal')]
    for step in steps:
        lines.append(('{0} Weeks'.format(step['duration']), 'header'))
        for day in step['canonical_days']:
            lines += _day_lines(day, WEEKDAYS, comments, log_columns)
    lines.append(_footer(url, today))
    return render_pdf(lines, title='Workout', subject='Schedule for {0}'.format(username))


def nutrition_plan_pdf(description, meals, values, url, today, username=''):
    """PDF of a nutrition plan.

    meals: meals ordered by time, each {'time': 'HH:MM:SS' or None, 'items':
    [{'amount', 'unit_name' (None = grams), 'ingredient_name'}]};
    values: nutrition.plan_values result. Lists 'Nr. <n> - <HH:MM>' per meal
    with '<amount>g' or '<amount> <unit>' and the ingredient, then the
    nutritional table, then 'Created on the <dd.mm.yyyy> - <url> -
    wger Workout Manager 1.9'. An empty plan prints a notice instead of the
    meal table. File name 'nutritional-plan.pdf'. Returns bytes.
    Called by the app.
    """
    lines = []
    if description:
        lines += [(description, 'bold'), ('', 'normal')]
    if not meals or not any(True for m in meals):
        lines.append(('This is an empty plan, what did you expect on the PDF?', 'normal'))
    for nr, meal in enumerate(meals, start=1):
        head = 'Nr. {0}'.format(nr)
        if meal.get('time'):
            head += ' - ' + meal['time'][:5]
        lines.append((head, 'bold'))
        for item in meal['items']:
            unit = 'g' if not item.get('unit_name') else ' ' + item['unit_name']
            lines.append(('{0}{1}  {2}'.format(item['amount'], unit, item['ingredient_name']), 'normal'))
    t, p, k = values['total'], values['percent'], values['per_kg']
    lines += [('', 'normal'), ('Nutritional data', 'bold'),
              ('Macronutrients | Total | Percent of energy | g per body kg', 'small'),
              ('Energy | {0}'.format(t['energy']), 'small'),
              ('Protein | {0} | {1} | {2}'.format(t['protein'], p['protein'], k['protein']), 'small'),
              ('Carbohydrates | {0} | {1} | {2}'.format(t['carbohydrates'], p['carbohydrates'],
                                                       k['carbohydrates']), 'small'),
              ('Sugar content in carbohydrates | {0}'.format(t['carbohydrates_sugar']), 'small'),
              ('Fat | {0} | {1} | {2}'.format(t['fat'], p['fat'], k['fat']), 'small'),
              ('Saturated fat content in fats | {0}'.format(t['fat_saturated']), 'small'),
              ('Fibres | {0}'.format(t['fibres']), 'small'),
              ('Sodium | {0}'.format(t['sodium']), 'small'), ('', 'normal')]
    d = datetime.date.fromisoformat(today).strftime('%d.%m.%Y')
    lines.append(('Created on the {0} - {1} - wger Workout Manager {2}'.format(d, url, VERSION), 'small'))
    return render_pdf(lines, title='Nutrition plan', subject='Nutritional plan %s' % username)
