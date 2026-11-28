"""Sample data wger 2.7 generates for a guest account ("demo entries").

Each function returns rows to add, in stored form, using ``random`` like the
app's generators. Called by the app for change auth_user.C3, in the order
routines, workout diary, body weight, nutrition, measurement categories,
measurements. Basis: wger/core/demo.py#create_demo_entries.
"""

import datetime
import random
import uuid

RIR_OPTIONS = [None, 0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5]
CATEGORIES = [
    ('Biceps', 'cm'), ('Quads', 'cm'), ('Body fat', '%'), ('Smartness', 'IQ'),
    ('Hotness', '°C'), ('Strength', 'KN'), ('Height', 'cm'), ('Facebook friends', ''),
    ('Tonnes moved', 'T'), ('Weight of my dog', 'lb'),
]


def routines(today: datetime.date, exercise_ids: list[int], count: int = 4) -> list[dict]:
    """``count`` routines named 'Dummy routine - <hex>', start today minus 0–100
    days, end start + 6 weeks, fit_in_week 1; each with 2–5 days 'Dummy day -
    <hex>' (order 0..), each day with 3–6 slots of one random exercise (slot
    order 1.., entry order slot order + 1, weight_rounding 2.5) and, at
    iteration 1 with operation 'r': sets 2–4 (90 %; max sets +1–3 in 30 % of
    those), repetitions one of 1,3,5,8,10,12,15 (80 %; max +1–3 in 30 %),
    weight 20–100 (80 %; max +1–5 in 30 %), RiR from the options (30 %, when
    not None/0), rest 100–200 by 10 (30 %).
    Basis: wger/manager/management/commands/dummy-generator-routines.py#Command.handle."""
    out = []
    for _ in range(count):
        start = today - datetime.timedelta(days=random.randint(0, 100))
        routine = {'name': f'Dummy routine - {str(uuid.uuid4()).split("-")[0]}', 'start': start,
                   'end': start + datetime.timedelta(weeks=6), 'fit_in_week': True, 'days': []}
        for i in range(random.randint(2, 5)):
            day = {'name': f'Dummy day - {str(uuid.uuid4()).split("-")[0]}', 'order': i, 'slots': []}
            for n, ex in enumerate(random.choices(exercise_ids, k=random.randint(3, 6)), start=1):
                configs = {}
                reps, sets = random.choice([1, 3, 5, 8, 10, 12, 15]), random.randint(2, 4)
                weight, rest = random.randint(20, 100), random.choice(range(100, 201, 10))
                rir = random.choice(RIR_OPTIONS)
                if random.random() < 0.9:
                    configs['sets'] = sets
                    if random.random() < 0.3:
                        configs['maxsets'] = sets + random.randint(1, 3)
                if random.random() < 0.8:
                    configs['repetitions'] = reps
                    if random.random() < 0.3:
                        configs['maxrepetitions'] = reps + random.randint(1, 3)
                if random.random() < 0.8:
                    configs['weight'] = weight
                    if random.random() < 0.3:
                        configs['maxweight'] = weight + random.randint(1, 5)
                if random.random() < 0.3 and rir:
                    configs['rir'] = rir
                if random.random() < 0.3:
                    configs['rest'] = rest
                day['slots'].append({'order': n, 'entry': {'exercise_id': ex, 'order': n + 1,
                                     'weight_rounding': 2.5, 'configs_iteration_1': configs}})
            routine['days'].append(day)
        out.append(routine)
    return out


def workout_diary(sequence_sets: list[dict], tz) -> tuple[list[dict], list[dict]]:
    """(sessions, logs) for one routine. ``sequence_sets`` lists, per date of the
    routine's day sequence that has a day, {'date', 'iteration', 'sets'} where
    sets are the gym-mode prescriptions (dicts with slot_entry_id, exercise,
    repetitions, repetitions_unit, weight, weight_unit, rir, rest). Per set: a
    log dated midnight of that date with repetitions target −1…+2 (else 3–12),
    weight target −4…+10 (else 30–50), RiR target +0…1 (else a random option),
    rest target −10…+40 (else 120–180); the first set of a date also adds a
    session starting 08:00–20:59 and lasting 1–3 h 59 min with a random
    impression. Basis: wger/manager/management/commands/dummy-generator-workout-diary.py#Command.handle."""
    sessions, logs = [], []
    for item in sequence_sets:
        midnight = datetime.datetime.combine(item['date'], datetime.time(), tzinfo=tz)
        session = None
        for s in item['sets']:
            if session is None:
                start = datetime.datetime.combine(item['date'], datetime.time(
                    random.randint(8, 20), random.randint(0, 59), random.randint(0, 59)), tzinfo=tz)
                session = {'datetime_start': start, 'datetime_end': start + datetime.timedelta(
                    hours=random.randint(1, 3), minutes=random.randint(0, 59), seconds=random.randint(0, 59)),
                    'impression': random.choice(['3', '1', '2'])}
                sessions.append(session)
            logs.append({
                'session': session, 'slot_entry_id': s['slot_entry_id'], 'iteration': item['iteration'],
                'exercise_id': s['exercise'], 'date': midnight,
                'repetitions': s['repetitions'] + random.randint(-1, 2) if s['repetitions'] else random.randint(3, 12),
                'repetitions_target': s['repetitions'], 'repetitions_unit_id': s['repetitions_unit'],
                'weight': s['weight'] + random.randint(-4, 10) if s['weight'] else random.randint(30, 50),
                'weight_target': s['weight'], 'weight_unit_id': s['weight_unit'],
                'rir': s['rir'] + random.randint(0, 1) if s['rir'] else random.choice(RIR_OPTIONS),
                'rir_target': s['rir'],
                'rest': s['rest'] + random.randint(-10, 40) if s['rest'] else random.randint(120, 180),
                'rest_target': s['rest'],
            })
    return sessions, logs


def body_weight(now: datetime.datetime, existing_dates: set, nr: int = 40) -> list[dict]:
    """``nr`` entries for the official category: date now − i days, value
    80 + 0.5·i + 1–3, skipping dates already present; no extra_data unit.
    Basis: wger/measurements/management/commands/dummy-generator-body-weight.py#Command.handle."""
    rows = []
    for i in range(nr):
        when = now - datetime.timedelta(days=i)
        if when not in existing_dates:
            rows.append({'date': when, 'value': 80 + 0.5 * i + random.randint(1, 3), 'extra_data': {}})
    return rows


def nutrition_plans(today: datetime.date, now: datetime.datetime, ingredient_ids: list[int],
                    count: int = 5, diary_dates: int = 30, diary_entries: int = 20) -> list[dict]:
    """``count`` plans 'Dummy nutritional plan - <hex>' created today − 0–100
    days; 4 meals 'Dummy meal <i>' at a random time with 1–5 items of random
    ingredients (amount 10–250 g); diary: ``diary_dates`` random moments in the
    last 100 days, each with ``diary_entries`` entries of 10–300 g.
    Basis: wger/nutrition/management/commands/dummy-generator-nutrition.py#Command.handle."""
    plans = []
    for _ in range(count):
        plan = {'description': f'Dummy nutritional plan - {str(uuid.uuid4()).split("-")[1]}',
                'creation_date': today - datetime.timedelta(days=random.randint(0, 100)),
                'meals': [], 'diary': []}
        for i in range(4):
            meal = {'order': 1, 'name': f'Dummy meal {i}',
                    'time': datetime.time(random.randint(0, 23), random.randint(0, 59)), 'items': []}
            for k in range(random.randint(1, 5)):
                meal['items'].append({'ingredient_id': random.choice(ingredient_ids),
                                      'order': k + 1, 'amount': random.randint(10, 250)})
            plan['meals'].append(meal)
        for _ in range(diary_dates):
            when = now - datetime.timedelta(days=random.randint(0, 100), hours=random.randint(0, 12),
                                            minutes=random.randint(0, 59))
            for _ in range(diary_entries):
                plan['diary'].append({'datetime': when, 'ingredient_id': random.choice(ingredient_ids),
                                      'amount': random.randint(10, 300)})
        plans.append(plan)
    return plans


def measurement_categories(count: int = 4) -> list[dict]:
    """``count`` custom categories drawn with repetition from a fixed list of
    names and units. Basis: wger/measurements/management/commands/dummy-generator-measurement-categories.py."""
    return [{'name': n, 'unit': u, 'metric_type': 'custom'} for n, u in random.choices(CATEGORIES, k=count)]


def measurements(today: datetime.date, nr: int = 10) -> list[dict]:
    """``nr`` entries for one non-official category: every second day back from
    today, value base(10–100) + 0.5·i + (−20…10). Basis:
    wger/measurements/management/commands/dummy-generator-measurements.py#Command.handle."""
    base = random.randint(10, 100)
    return [{'date': today - datetime.timedelta(days=2 * i),
             'value': base + 0.5 * i + random.randint(-20, 10)} for i in range(nr)]
