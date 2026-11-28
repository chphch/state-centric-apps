"""Weight-entry and workout-log computations of wger 2.1. Standard library only.

Dates are 'YYYY-MM-DD' text, weights decimal text, as stored in
wger.weight_weightentry and wger.manager_workoutlog.
"""

import csv
import datetime
import decimal
import io
import json
from collections import OrderedDict

MAX_ROW_COUNT = 1000

DATE_FORMATS = ('%d.%m.%Y', '%d.%m.%y', '%Y-%m-%d', '%y-%m-%d', '%m/%d/%Y', '%m/%d/%y')


def parse_weight_csv(csv_text, date_format, existing_dates):
    """Return (rows_to_add, rejected_rows) for the weight CSV import.

    csv_text: the pasted text, one "date<sep>weight" per line (dialect sniffed,
    else excel). date_format: one of DATE_FORMATS (the form's choice).
    existing_dates: the dates ('YYYY-MM-DD') the user already has entries for.
    A row is added as (date, weight) when its date parses, its weight parses
    (comma accepted as decimal point) and is not 0, and the date is neither
    already the user's nor earlier in the text; other rows are rejected. After
    each row the count goes up and parsing stops once it passes 1000, so at
    most 1001 rows are read. The weight range 30-600 is not checked here.

    Basis: ``wger/weight/helpers.py#parse_weight_csv``; ``wger/weight/forms.py#CSV_DATE_FORMAT``.
    Called by the app (weight_weightentry.C2).
    """
    try:
        dialect = csv.Sniffer().sniff(csv_text)
    except csv.Error:
        dialect = 'excel'
    reader = csv.reader(io.StringIO(csv_text), dialect)
    seen = set()
    added = []
    rejected = []
    count = 0
    for row in reader:
        try:
            parsed_date = datetime.datetime.strptime(row[0], date_format).date()
            parsed_weight = decimal.Decimal(row[1].replace(',', '.'))
            day = parsed_date.isoformat()
            if day not in seen and day not in existing_dates and parsed_weight:
                added.append((day, str(parsed_weight)))
                seen.add(day)
            else:
                rejected.append(row)
        except (ValueError, IndexError, decimal.InvalidOperation):
            rejected.append(row)
        count += 1
        if count > MAX_ROW_COUNT:
            break
    return added, rejected


def export_csv(entries):
    """Return the CSV text of the weight export: header "Date,Weight" then one row per entry.

    entries: the user's (date, weight) rows in date order.
    Basis: ``wger/weight/views.py#export_csv`` (header translated by the app). Called by the app.
    """
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['Date', 'Weight'])
    for date, weight in entries:
        writer.writerow([date, weight])
    return out.getvalue()


def last_entries(entries, amount=5):
    """Return the newest entries with their change: [(date, weight, weight_diff, day_diff)].

    entries: the user's (date, weight) rows. The newest five by date, newest
    first; weight_diff and day_diff are against the next older of those five,
    None for the last one. (The app always takes 5, whatever ``amount``.)
    Basis: ``wger/weight/helpers.py#get_last_entries``. Called by the app (dashboard).
    """
    newest = sorted(entries, key=lambda e: e[0], reverse=True)[:5]
    out = []
    for i, (date, weight) in enumerate(newest):
        if i + 1 < len(newest):
            prev = newest[i + 1]
            wd = str(decimal.Decimal(weight) - decimal.Decimal(prev[1]))
            dd = (datetime.date.fromisoformat(date) - datetime.date.fromisoformat(prev[0])).days
        else:
            wd = dd = None
        out.append((date, weight, wd, dd))
    return out


def log_chart_data(logs):
    """Return (logs_by_date, chart_json) for one exercise's workout logs.

    logs: wger.manager_workoutlog rows (dicts with 'date', 'reps', 'weight'),
    already limited to one workout and exercise, weight units 1 and 2 and
    repetition unit 1, in (date, reps) order. logs_by_date maps each date to
    its rows. chart_json is a JSON list with one list per reps value of
    {'date', 'weight', 'reps'} points, keeping per date and reps only the
    heaviest weight once. (A stored maximum of 0 is replaced by the next weight
    seen, as in the app.)

    Basis: ``wger/weight/helpers.py#process_log_entries``; used by
    ``wger/manager/views/log.py#WorkoutLogDetailView`` and ``wger/manager/api/views.py#WorkoutViewSet.log_data``.
    Called by the app.
    """
    by_date = OrderedDict()
    max_weight = {}
    for e in logs:
        by_date.setdefault(e['date'], []).append(e)
        w = decimal.Decimal(str(e['weight']))
        if not max_weight.get(e['date']):
            max_weight[e['date']] = {e['reps']: w}
        if not max_weight[e['date']].get(e['reps']):
            max_weight[e['date']][e['reps']] = w
        if w > max_weight[e['date']][e['reps']]:
            max_weight[e['date']][e['reps']] = w
    per_reps = {}
    for e in logs:
        w = decimal.Decimal(str(e['weight']))
        entry = per_reps.setdefault(e['reps'], {'list': [], 'seen': []})
        if w != max_weight[e['date']][e['reps']]:
            continue
        key = (e['date'], e['reps'], w)
        if key in entry['seen']:
            continue
        entry['seen'].append(key)
        entry['list'].append({'date': str(e['date']), 'weight': str(w), 'reps': e['reps']})
    chart = [per_reps[r]['list'] for r in per_reps]
    return by_date, json.dumps(chart)
