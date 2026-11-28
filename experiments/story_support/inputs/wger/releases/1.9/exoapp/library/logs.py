"""Log grouping, charts and activity of wger 1.9.

Basis: app/wger/weight/helpers.py (process_log_entries, group_log_entries,
get_last_entries), app/wger/gym/helpers.py#get_user_last_activity,
app/wger/manager/views/log.py#WorkoutLogDetailView.get_context_data,
app/wger/manager/helpers.py#WorkoutCalendar.formatday.
Rows are dicts with stored column names; dates 'YYYY-MM-DD', decimals text.
"""
import json
from collections import OrderedDict
from decimal import Decimal


def _d(v):
    return Decimal(str(v))


def process_log_entries(logs):
    """Logs grouped by day and the weight-chart series.

    logs: manager_workoutlog rows in the order the app reads them (date, then
    reps), dicts with 'date', 'reps', 'weight'.
    Returns (entry_log, chart_json): entry_log is an OrderedDict date -> list
    of the logs of that day; chart_json is a JSON list with one series per
    distinct reps value (in order of first appearance), each a list of
    {'date','weight','reps'} holding, per day, only the highest weight logged
    with that reps (once). A weight of 0 never stays the maximum of a day
    because the app resets falsy maxima.
    Basis: wger/weight/helpers.py#process_log_entries. Called by the app
    (exercise page chart, workout log page).
    """
    entry_log = OrderedDict()
    entry_list = OrderedDict()
    max_weight = {}
    for e in logs:
        entry_log.setdefault(e['date'], []).append(e)
        if not max_weight.get(e['date']):
            max_weight[e['date']] = {e['reps']: _d(e['weight'])}
        if not max_weight[e['date']].get(e['reps']):
            max_weight[e['date']][e['reps']] = _d(e['weight'])
        if _d(e['weight']) > max_weight[e['date']][e['reps']]:
            max_weight[e['date']][e['reps']] = _d(e['weight'])
    for e in logs:
        if e['reps'] not in entry_list:
            entry_list[e['reps']] = {'list': [], 'seen': []}
        if _d(e['weight']) != max_weight[e['date']][e['reps']]:
            continue
        key = (e['date'], e['reps'], _d(e['weight']))
        if key in entry_list[e['reps']]['seen']:
            continue
        entry_list[e['reps']]['seen'].append(key)
        entry_list[e['reps']]['list'].append({'date': str(e['date']),
                                              'weight': str(e['weight']),
                                              'reps': e['reps']})
    chart = [v['list'] for v in entry_list.values()]
    return entry_log, json.dumps(chart)


def workout_log_page_logs(logs, workout_id, exercise_id):
    """Logs shown on a workout's log page for one exercise.

    logs: the owner's manager_workoutlog rows. Keeps the rows of that workout
    and exercise whose weight_unit_id is 1 or 2 and whose repetition_unit_id
    is not 2–8, ordered by (date, reps).
    Basis: WorkoutLogDetailView.get_context_data. Called by the app.
    """
    out = [l for l in logs if l['workout_id'] == workout_id and l['exercise_id'] == exercise_id
           and l['weight_unit_id'] in (1, 2) and l['repetition_unit_id'] not in (2, 3, 4, 5, 6, 7, 8)]
    return sorted(out, key=lambda l: (l['date'], l['reps']))


def group_log_entries(logs, sessions):
    """Calendar grouping of one month (or one day) of a user.

    logs: the user's manager_workoutlog rows in that month/day; sessions: the
    user's manager_workoutsession rows in that month/day.
    Returns an OrderedDict date -> {'date', 'workout_id' (of the first log of
    the day, else of the session), 'session' (the session row of that day or
    None), 'logs': OrderedDict exercise_id -> [logs]}; logs are taken in
    (date, id) order, then days that only have a session are added.
    Basis: wger/weight/helpers.py#group_log_entries (the app also caches the
    result). Called by the app (calendar month and day pages).
    """
    by_date = {s['date']: s for s in sessions}
    out = OrderedDict()
    for e in sorted(logs, key=lambda l: (l['date'], l['id'])):
        if e['date'] not in out:
            out[e['date']] = {'date': e['date'], 'workout_id': e['workout_id'],
                              'session': by_date.get(e['date']), 'logs': OrderedDict()}
        out[e['date']]['logs'].setdefault(e['exercise_id'], []).append(e)
    for s in sessions:
        if s['date'] not in out:
            out[s['date']] = {'date': s['date'], 'workout_id': s['workout_id'],
                              'session': s, 'logs': OrderedDict()}
    return out


def calendar_colour(session):
    """Colour of a calendar day that has logs or a session.

    session: the day's manager_workoutsession row or None.
    Returns 'red' for impression '1', 'green' for '3', else 'yellow'.
    Basis: WorkoutCalendar.formatday (btn-danger / btn-success / btn-warning).
    Called by the app.
    """
    if session:
        if session['impression'] == '1':
            return 'red'
        if session['impression'] == '3':
            return 'green'
    return 'yellow'


def last_activity(log_dates, session_dates):
    """core_usercache.last_activity: the latest of all log and session days.

    log_dates, session_dates: lists of 'YYYY-MM-DD' of the user's rows.
    Returns 'YYYY-MM-DD' or None.
    Basis: wger/gym/helpers.py#get_user_last_activity. Called by SQL (changes
    core_usercache.C2) and the app.
    """
    dates = list(log_dates) + list(session_dates)
    return max(dates) if dates else None


def last_weight_entries(entries, amount=5):
    """The latest body weights with the change to the one before.

    entries: the user's weight_weightentry rows. Returns up to 5 tuples
    (entry, weight_diff text or None, day_diff int or None), newest first;
    the oldest of the five has no difference.
    Basis: wger/weight/helpers.py#get_last_entries. Called by the app
    (dashboard, weight overview).
    """
    import datetime
    last = sorted(entries, key=lambda e: e['date'], reverse=True)[:5]
    out = []
    for i, cur in enumerate(last):
        prev = last[i + 1] if i + 1 < len(last) else None
        if prev:
            wd = str(_d(cur['weight']) - _d(prev['weight']))
            dd = (datetime.date.fromisoformat(cur['date']) -
                  datetime.date.fromisoformat(prev['date'])).days
        else:
            wd = dd = None
        out.append((cur, wd, dd))
    return out
