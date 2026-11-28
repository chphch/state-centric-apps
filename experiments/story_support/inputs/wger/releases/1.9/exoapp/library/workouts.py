"""Workout, schedule and gym-mode logic of wger 1.9.

Basis: app/wger/manager/models.py (Workout.canonical_representation,
Day.get_canonical_representation, Day.get_first_day_id,
ScheduleManager.get_current_workout, Schedule.get_current_scheduled_workout,
Schedule.get_end_date, ScheduleStep.get_dates), app/wger/manager/helpers.py
(reps_smart_text), app/wger/manager/views/workout.py (timer, LastWeightHelper),
app/wger/utils/helpers.py (smart_capitalize, normalize_decimal).
Rows are passed as dicts with their stored column names; dates are
'YYYY-MM-DD' text and decimals text.
"""
import datetime
import uuid
from decimal import Decimal


# ---------------------------------------------------------------- names ---

def smart_capitalize(text):
    """Shown exercise name from the entered one.

    text: exercises_exercise.name_original. Each space-separated word longer
    than 2 characters that does not start with 'ß' gets its first character
    upper-cased; other words are kept. Returns the new exercises_exercise.name.
    Basis: wger/utils/helpers.py#smart_capitalize, Exercise.save. Called by SQL
    (every write of an exercise) and the app.
    """
    out = []
    for word in text.split(' '):
        if len(word) > 2 and word[0] != 'ß':
            out.append(word[:1].upper() + word[1:])
        else:
            out.append(word)
    return ' '.join(out)


def normalize_decimal(value):
    """'15.00' -> '15', '12.50' -> '12.5', '100' -> '100' (never '1E+2').

    Basis: wger/utils/helpers.py#normalize_decimal. Called by the app.
    """
    d = Decimal(str(value)).normalize()
    sign, digits, exponent = d.as_tuple()
    if exponent > 0:
        d = Decimal((sign, digits + (0,) * exponent, 0))
    return str(d)


# ------------------------------------------------------ settings text ---

def reps_smart_text(settings, sets):
    """Human text of the settings of one exercise in a set.

    settings: the exercise's manager_setting rows of this set, ordered by
      (order, id), each a dict with 'reps', 'repetition_unit_id',
      'repetition_unit_name', 'weight' (text or None), 'weight_unit_id',
      'weight_unit_name'.
    sets: manager_set.sets.
    Returns a dict with 'setting_text' (e.g. '4 × 10 (50 kg)' or
      '10 – 8 – ∞'), 'setting_list', 'weight_list', 'reps_list',
      'repetition_units' and 'weight_units' (unit ids), one element per set
      when there is one setting, one per setting otherwise.
    Unit 2 (Until Failure) shows '∞'; units 1 and 2 show no unit name. With one
    setting the list text repeats the unit name, exactly as the app does.
    Basis: wger/manager/helpers.py#reps_smart_text. Called by the app.
    """
    def unit_name(s):
        return s['repetition_unit_name'] if s['repetition_unit_id'] not in (1, 2) else ''

    def reps_text(s, rep_unit):
        if s['repetition_unit_id'] != 2:
            return '{0} {1}'.format(s['reps'], rep_unit).strip()
        return '∞'

    def weight_of(s):
        w = s.get('weight')
        if w not in (None, '') and Decimal(str(w)):
            return normalize_decimal(w)
        return w

    if len(settings) == 0:
        return {'setting_text': '', 'setting_list': [], 'weight_list': [],
                'reps_list': [], 'repetition_units': [], 'weight_units': []}
    if len(settings) == 1:
        s = settings[0]
        rep_unit = unit_name(s)
        reps = reps_text(s, rep_unit)
        weight = weight_of(s)
        text = '{0} × {1}'.format(sets, reps).strip()
        list_text = '{0} {1}'.format(reps, rep_unit).strip()
        if weight not in (None, '') and Decimal(str(weight)):
            text += ' ({0} {1})'.format(weight, s['weight_unit_name'])
            list_text += ' ({0} {1})'.format(weight, s['weight_unit_name'])
        return {'setting_text': text,
                'setting_list': [list_text] * sets,
                'reps_list': [s['reps']] * sets,
                'weight_list': [weight] * sets,
                'repetition_units': [s['repetition_unit_id']] * sets,
                'weight_units': [s['weight_unit_id']] * sets}
    texts, reps_l, weights, runits, wunits = [], [], [], [], []
    for s in settings:
        rep_unit = unit_name(s)
        reps = reps_text(s, rep_unit)
        weight = weight_of(s)
        if weight not in (None, '') and Decimal(str(weight)):
            reps += ' ({0} {1})'.format(weight, s['weight_unit_name'])
        texts.append(reps)
        reps_l.append(s['reps'])
        weights.append(weight)
        runits.append(s['repetition_unit_id'])
        wunits.append(s['weight_unit_id'])
    return {'setting_text': ' – '.join(texts), 'setting_list': texts,
            'weight_list': weights, 'reps_list': reps_l,
            'repetition_units': runits, 'weight_units': wunits}


# ------------------------------------------------------ canonical form ---

def day_sort_key(weekday_ids):
    """Sort key of a training day in its workout: its lowest weekday id.

    weekday_ids: the daysofweek_id values of the day's manager_day_day rows.
    Basis: Day.get_first_day_id, Workout.canonical_representation. Called by
    the app.
    """
    return min(weekday_ids)


def canonical_day(day_id, description, weekday_ids, sets):
    """The structure the app shows for a training day.

    day_id, description: the manager_day row; weekday_ids: its weekdays.
    sets: the day's manager_set rows ordered by `order`, each a dict
      {'id', 'sets', 'exercises': [ordered by sort_value: {'id', 'name',
      'muscles': [{'id','is_front'}], 'muscles_secondary': [...],
      'comments': [text], 'settings': [as for reps_smart_text]}]}.
    Returns {'day_id', 'description', 'weekday_ids', 'set_list': [{'set_id',
      'is_superset', 'has_settings', 'exercise_list': [...]}], 'muscles':
      {'front','back','frontsecondary','backsecondary'}}.
    Supersets keep only as many settings per exercise as the shortest list by
    dropping one trailing setting of each longer exercise (setting_text and
    repetition_units are recomputed, the other lists are not), and
    'backsecondary' repeats 'frontsecondary', both exactly as the app does.
    Basis: Day.get_canonical_representation. Called by the app (workout page,
    gym mode, PDFs, iCal, REST API canonical_representation).
    """
    front, back, front_sec, back_sec = [], [], [], []
    set_list = []
    for s in sets:
        exercise_tmp = []
        has_settings = True
        for ex in s['exercises']:
            for m in ex.get('muscles', []):
                if m['is_front'] and m['id'] not in front:
                    front.append(m['id'])
                elif not m['is_front'] and m['id'] not in back:
                    back.append(m['id'])
            for m in ex.get('muscles_secondary', []):
                if m['is_front'] and m['id'] not in front:
                    front_sec.append(m['id'])
                elif not m['is_front'] and m['id'] not in back:
                    back_sec.append(m['id'])
            settings = list(ex.get('settings', []))
            text = reps_smart_text(settings, s['sets'])
            has_settings = len(settings) > 0
            has_weight = any(st.get('weight') not in (None, '') and Decimal(str(st['weight']))
                             for st in settings)
            entry = {'exercise_id': ex['id'], 'name': ex.get('name'),
                     'settings': settings, 'has_weight': has_weight,
                     'comment_list': list(ex.get('comments', []))}
            entry.update(text)
            exercise_tmp.append(entry)
        if len(exercise_tmp) > 1:
            common = 100
            for e in exercise_tmp:
                if len(e['setting_list']) < common:
                    common = len(e['setting_list'])
            for e in exercise_tmp:
                if len(e['setting_list']) > common:
                    e['setting_list'].pop(-1)
                    e['settings'].pop(-1)
                    again = reps_smart_text(e['settings'], s['sets'])
                    e['setting_text'] = again['setting_text']
                    e['repetition_units'] = again['repetition_units']
        set_list.append({'set_id': s['id'], 'sets': s['sets'],
                         'exercise_list': exercise_tmp,
                         'is_superset': len(exercise_tmp) > 1,
                         'has_settings': has_settings})
    return {'day_id': day_id, 'description': description,
            'weekday_ids': sorted(weekday_ids), 'set_list': set_list,
            'muscles': {'front': front, 'back': back,
                        'frontsecondary': front_sec, 'backsecondary': front_sec}}


def workout_muscles(canonical_days):
    """Muscles of a whole workout, without repeats, in day order.

    canonical_days: canonical_day results sorted by day_sort_key.
    Returns {'front','back','frontsecondary','backsecondary'} lists of muscle
    ids; the workout page draws main muscles and secondary ones not already
    main. Basis: Workout.canonical_representation, wger/manager/views/workout.py#view.
    Called by the app.
    """
    out = {'front': [], 'back': [], 'frontsecondary': [], 'backsecondary': []}
    for d in canonical_days:
        for key in out:
            for i in d['muscles'][key]:
                if i not in out[key]:
                    out[key].append(i)
    return out


# ------------------------------------------------------------ schedules ---

def _date(text):
    return datetime.date.fromisoformat(text)


def current_scheduled_step(start_date, is_loop, steps, today):
    """The step of a schedule that is current today.

    start_date: manager_schedule.start_date; is_loop: 0/1; steps: its
    manager_schedulestep rows ordered by `order`, dicts with 'id', 'workout_id',
    'duration' (weeks); today: 'YYYY-MM-DD'.
    Returns the step dict whose end (start + its weeks, counted from the end of
    the previous step) is today or later; for loops the steps repeat; None when
    there are no steps or a non-loop schedule is over.
    Basis: Schedule.get_current_scheduled_workout. Called by the app.
    """
    if not steps:
        return None
    start = _date(start_date)
    t = _date(today)
    while True:
        for step in steps:
            limit = start + datetime.timedelta(weeks=step['duration'])
            if limit >= t:
                return step
            start = limit
        if not is_loop:
            return None


def schedule_end_date(start_date, is_loop, steps):
    """Day a schedule ends: start + all step weeks; None for loops.

    Basis: Schedule.get_end_date. Returns 'YYYY-MM-DD' or None. Called by the
    app (schedule page, workout reminder).
    """
    if is_loop:
        return None
    end = _date(start_date)
    for step in steps:
        end += datetime.timedelta(weeks=step['duration'])
    return end.isoformat()


def step_dates(start_date, steps, step_id):
    """Start and end day of one step.

    Returns ('YYYY-MM-DD', 'YYYY-MM-DD') or None when the step is not in the
    list. Basis: ScheduleStep.get_dates. Called by the app (schedule page).
    """
    start = end = _date(start_date)
    previous = 0
    for step in steps:
        start += datetime.timedelta(weeks=previous)
        end += datetime.timedelta(weeks=step['duration'])
        previous = step['duration']
        if step['id'] == step_id:
            return (start.isoformat(), end.isoformat())
    return None


def current_workout(active_schedule, steps, workouts, today):
    """The user's current workout and, when it comes from it, the schedule.

    active_schedule: the user's manager_schedule row with is_active 1 (dict
      with 'id', 'start_date', 'is_loop') or None.
    steps: that schedule's steps ordered by `order` (see
      current_scheduled_step).
    workouts: the user's manager_workout rows (dicts with 'id',
      'creation_date').
    Returns (workout_id or None, schedule_id or None): the current step's
    workout when the active schedule has a current step, else the workout with
    the latest creation_date (ties: the highest id is taken here; the app
    leaves ties to the database) and no schedule.
    Basis: ScheduleManager.get_current_workout. Called by the app (dashboard,
    calendar, workout overview, workout reminder).
    """
    if active_schedule and steps:
        step = current_scheduled_step(active_schedule['start_date'],
                                      active_schedule['is_loop'], steps, today)
        if step:
            return (step['workout_id'], active_schedule['id'])
    if not workouts:
        return (None, None)
    latest = max(workouts, key=lambda w: (w['creation_date'], w['id']))
    return (latest['id'], None)


# ------------------------------------------------------------ gym mode ---

def last_weight(logs, exercise_id, reps, default_weight):
    """Weight pre-filled in a gym-mode step.

    logs: the user's manager_workoutlog rows (dicts with 'exercise_id',
    'reps', 'date', 'weight', 'id'); default_weight: the planned weight or None.
    Returns the weight of the newest log (by date) of that exercise with the
    same reps, else the planned weight, else ''.
    The app also keeps the first answer per (user, exercise, reps, default) in
    process memory until restart (LastWeightHelper.last_weight_list); this
    function returns the fresh value.
    Basis: wger/manager/views/workout.py#LastWeightHelper.get_last_weight.
    Called by the app.
    """
    matching = [l for l in logs if l['exercise_id'] == exercise_id and l['reps'] == reps]
    if matching:
        return max(matching, key=lambda l: (l['date'], l.get('id', 0)))['weight']
    return '' if default_weight is None else default_weight


def gym_mode_steps(canonical, timer_active, timer_pause, logs):
    """Steps of the gym-mode page for a training day.

    canonical: canonical_day(...) of the day; timer_active, timer_pause:
    core_userprofile columns; logs: the user's workout logs (see last_weight).
    Returns the list of steps: {'current_step': hex id, 'step_nr',
    'step_percent', 'type': 'exercise', 'exercise_id', 'reps',
    'repetition_unit_id', 'weight_unit_id', 'weight'} and
    {'type': 'pause', 'time': seconds}. Single exercises get one step per
    entry of reps_list, each followed by a pause of timer_pause seconds when
    timer_active; supersets go round by round over their exercises with a
    90-second pause after each round when timer_active. The very last step is
    dropped, whatever its type.
    Basis: wger/manager/views/workout.py#timer. Called by the app.
    """
    steps = []

    def add(step):
        step['current_step'] = uuid.uuid4().hex
        step['step_percent'] = 0
        step['step_nr'] = len(steps) + 1
        steps.append(step)

    for s in canonical['set_list']:
        if not s['is_superset']:
            for ex in s['exercise_list']:
                for key, reps in enumerate(ex['reps_list']):
                    add({'type': 'exercise', 'exercise_id': ex['exercise_id'], 'reps': reps,
                         'repetition_unit_id': ex['repetition_units'][key],
                         'weight_unit_id': ex['weight_units'][key],
                         'weight': last_weight(logs, ex['exercise_id'], reps,
                                               ex['weight_list'][key])})
                    if timer_active:
                        add({'type': 'pause', 'time': timer_pause})
        else:
            total = len(s['exercise_list'][0]['reps_list'])
            for i in range(total):
                for ex in s['exercise_list']:
                    reps = ex['reps_list'][i]
                    add({'type': 'exercise', 'exercise_id': ex['exercise_id'], 'reps': reps,
                         'repetition_unit_id': ex['repetition_units'][i],
                         'weight_unit_id': ex['weight_units'][i],
                         'weight': last_weight(logs, ex['exercise_id'], reps,
                                               ex['weight_list'][i])})
                if timer_active:
                    add({'type': 'pause', 'time': 90})
    if steps:
        steps.pop()
    for i, step in enumerate(steps):
        step['step_percent'] = (i + 1) * 100.0 / len(steps)
    return steps
