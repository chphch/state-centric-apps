"""Sample entries wger 2.1 creates for a guest account. Standard library only.

Rows refer to each other through '_ref' names; a value ``{'ref': name}``
means "the id of the row with that '_ref'". Exercise bases are given by uuid
(``{'exercise_base_uuid': ...}``) and ingredients and their units by the ids the
app uses; the caller resolves them to ids.
"""

import datetime
import random

UUID_SQUATS = 'a2f5b6ef-b780-49c0-8d96-fdaff23e27ce'
UUID_CURLS = '1ae6a28d-10e7-4ecf-af4f-905f8193e2c6'
UUID_FRENCH_PRESS = '95a7e546-e8f8-4521-a76b-983d94161b25'
UUID_CRUNCHES = 'b186f1f8-4957-44dc-bf30-d0b00064ce6f'
UUID_LEG_RAISES = 'c2078aac-e4e2-4103-a845-6252a3eb795e'


def demo_entries(user_id, today, language_short_name, existing_weight_dates=(), seed=None):
    """Return {table: [row, ...]} with the sample rows for a guest account.

    user_id: the guest's wger.auth_user.id. today: 'YYYY-MM-DD'.
    language_short_name: wger.session.language (German picks other ingredient
    ids and gram amounts). existing_weight_dates: dates the user already has
    weight entries for (skipped). seed: for repeatable random weights.

    Rows: workout "Sample workout" with days "Sample day" (Monday) and "Another
    sample day" (Wednesday, empty); on the first day sets for curls (order 2),
    French press (order 2), squats (order 3) and a crunches/leg-raises superset
    (order 4) with their settings; workout logs for curls, French press and squats
    for each of the last 7 weeks; weight entries for each of the last 19 days;
    nutrition plan "Sample nutritional plan" with meals at 07:30 (3 items), 11:00
    (4 items) and 13:00 (empty); three placeholder workouts; schedule "My cool
    workout schedule" (active, loop, started 4 weeks ago, 4 steps) and two
    inactive "Empty placeholder schedule" schedules (started 15 and 30 weeks
    ago, 1 step each). Texts are the English source strings; the app translates
    them into the UI language.

    Basis: ``wger/core/demo.py#create_demo_entries``. Called by the app (auth_user.C6).
    """
    rnd = random.Random(seed)
    t = datetime.date.fromisoformat(today)
    de = language_short_name == 'de'
    rows = {k: [] for k in (
        'manager_workout', 'manager_day', 'manager_day_day', 'manager_set', 'manager_setting',
        'manager_workoutlog', 'weight_weightentry', 'nutrition_nutritionplan', 'nutrition_meal',
        'nutrition_mealitem', 'manager_schedule', 'manager_schedulestep')}

    def workout(ref, name):
        rows['manager_workout'].append({'_ref': ref, 'user_id': user_id, 'name': name, 'description': '',
                                        'creation_date': today, 'is_template': 0, 'is_public': 0})

    workout('w1', 'Sample workout')
    rows['manager_day'] += [{'_ref': 'd1', 'training_id': {'ref': 'w1'}, 'description': 'Sample day'},
                            {'_ref': 'd2', 'training_id': {'ref': 'w1'}, 'description': 'Another sample day'}]
    rows['manager_day_day'] += [{'day_id': {'ref': 'd1'}, 'daysofweek_id': 1},
                                {'day_id': {'ref': 'd2'}, 'daysofweek_id': 3}]

    def add_set(ref, order):
        rows['manager_set'].append({'_ref': ref, 'exerciseday_id': {'ref': 'd1'}, 'sets': 4,
                                    'order': order, 'comment': ''})

    def setting(set_ref, base_uuid, reps, order):
        rows['manager_setting'].append({'set_id': {'ref': set_ref}, 'exercise_base_id': {'exercise_base_uuid': base_uuid},
                                        'reps': reps, 'order': order, 'repetition_unit_id': 1,
                                        'weight': None, 'weight_unit_id': 1, 'rir': None, 'comment': ''})

    def logs(base_uuid, reps_list, base_weight, spread):
        for reps in reps_list:
            for i in range(1, 8):
                rows['manager_workoutlog'].append({
                    'user_id': user_id, 'exercise_base_id': {'exercise_base_uuid': base_uuid},
                    'workout_id': {'ref': 'w1'}, 'reps': reps,
                    'weight': str(base_weight - reps + rnd.randint(1, spread)),
                    'repetition_unit_id': 1, 'weight_unit_id': 1, 'rir': None,
                    'date': (t - datetime.timedelta(weeks=i)).isoformat()})

    add_set('s1', 2)
    setting('s1', UUID_CURLS, 8, 1)
    logs(UUID_CURLS, (8, 10, 12), 18, 4)
    add_set('s2', 2)
    setting('s2', UUID_FRENCH_PRESS, 8, 1)
    logs(UUID_FRENCH_PRESS, (7, 10), 30, 4)
    add_set('s3', 3)
    setting('s3', UUID_SQUATS, 10, 1)
    logs(UUID_SQUATS, (5, 10, 12), 110, 10)
    add_set('s4', 4)
    for reps, order in ((30, 1), (99, 2), (35, 3)):
        setting('s4', UUID_CRUNCHES, reps, order)
    for reps, order in ((30, 1), (40, 2), (99, 3)):
        setting('s4', UUID_LEG_RAISES, reps, order)

    existing = set(existing_weight_dates)
    for i in range(1, 20):
        day = (t - datetime.timedelta(days=i)).isoformat()
        if day not in existing:
            rows['weight_weightentry'].append({'user_id': user_id, 'date': day,
                                               'weight': str(80 + 0.5 * i + rnd.randint(1, 3))})

    rows['nutrition_nutritionplan'].append({'_ref': 'p1', 'user_id': user_id,
                                            'language_short_name': language_short_name,
                                            'description': 'Sample nutritional plan',
                                            'has_goal_calories': 0, 'creation_date': today})
    rows['nutrition_meal'] += [{'_ref': 'm1', 'plan_id': {'ref': 'p1'}, 'order': 1, 'time': '07:30:00', 'name': ''},
                               {'_ref': 'm2', 'plan_id': {'ref': 'p1'}, 'order': 2, 'time': '11:00:00', 'name': ''},
                               {'_ref': 'm3', 'plan_id': {'ref': 'p1'}, 'order': 3, 'time': '13:00:00', 'name': ''}]

    def item(meal, ingredient_id, order, amount, unit_id=None):
        rows['nutrition_mealitem'].append({'meal_id': {'ref': meal}, 'ingredient_id': ingredient_id,
                                           'weight_unit_id': unit_id, 'order': order, 'amount': str(amount)})

    item('m1', 8197 if de else 2126, 1, 100)        # oatmeal
    item('m1', 8198 if de else 154, 2, 100)         # milk
    item('m1', 8244 if de else 196, 3, 30)          # protein powder
    if de:
        item('m2', 8225, 1, 80)                     # bread
    else:
        item('m2', 5370, 1, 2, 9874)
    item('m2', 8201 if de else 1643, 2, 100)        # turkey
    item('m2', 8222 if de else 17, 3, 50)           # cottage cheese
    if de:
        item('m2', 8217, 4, 120)                    # tomato
    else:
        item('m2', 3208, 4, 1, 5950)

    for n in (1, 2, 3):
        workout('w%d' % (n + 1), 'Placeholder workout nr %d for schedule' % n)

    def schedule(ref, name, weeks_ago, active, loop):
        rows['manager_schedule'].append({'_ref': ref, 'user_id': user_id, 'name': name,
                                         'start_date': (t - datetime.timedelta(weeks=weeks_ago)).isoformat(),
                                         'is_active': active, 'is_loop': loop})

    def step(sched, workout_ref, duration, order):
        rows['manager_schedulestep'].append({'schedule_id': {'ref': sched}, 'workout_id': {'ref': workout_ref},
                                             'duration': duration, 'order': order})

    schedule('sc1', 'My cool workout schedule', 4, 1, 1)
    step('sc1', 'w2', 2, 1)
    step('sc1', 'w1', 4, 2)
    step('sc1', 'w3', 1, 3)
    step('sc1', 'w4', 6, 4)
    schedule('sc2', 'Empty placeholder schedule', 15, 0, 0)
    step('sc2', 'w2', 2, 1)
    schedule('sc3', 'Empty placeholder schedule', 30, 0, 0)
    step('sc3', 'w4', 2, 1)
    return rows
