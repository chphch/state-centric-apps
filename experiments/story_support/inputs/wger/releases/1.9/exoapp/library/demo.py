"""Demo entries for guest accounts in wger 1.9.

Basis: app/wger/core/demo.py#create_demo_entries. The exercise, ingredient
and ingredient-unit ids are those of the shipped catalogue data.
"""
import datetime
import random as _random

# (German id, other id) of the shipped catalogue rows the demo uses
EXERCISES = {'curls': (26, 81), 'french_press': (25, 84), 'squats': (6, 111),
             'crunches': (4, 91), 'leg_raises': (35, 126)}
INGREDIENTS = {'oatmeal': (8197, 2126), 'milk': (8198, 154), 'protein': (8244, 196),
               'bread': (8225, 5370), 'turkey': (8201, 1643), 'cottage': (8222, 17),
               'tomato': (8217, 3208)}


def demo_entries(user_id, language_id, language_short_name, today, existing_weight_dates,
                 rng=None):
    """The rows the app adds for a guest who asks for demo entries.

    user_id: the guest's auth_user.id; language_id / language_short_name: the
    UI language (German 'de' picks the German catalogue ids, any other code
    the English ones); today: 'YYYY-MM-DD'; existing_weight_dates: set of the
    user's weight entry dates; rng: random.Random for the random weights.
    Returns a dict table name -> list of rows (dicts). Rows that point at other
    new rows use keys of the form {'ref': '<name>'} and each new row carries a
    '_ref' name, so the caller can insert them in order and fill the ids:
    manager_workout (4), manager_day (2) and manager_day_day (2), manager_set
    (4) with manager_set_exercises (5), manager_setting (9), manager_workoutlog
    (56, weekly over the 7 weeks before today), weight_weightentry (up to 19,
    the days 1–19 before today that have none), nutrition_nutritionplan (1),
    nutrition_meal (3, at 07:30, 11:00, 13:00), nutrition_mealitem (7),
    manager_schedule (3) and manager_schedulestep (6). Texts are the English
    source the app translates. Called by the app (core_userprofile.C8).
    """
    rng = rng or _random.Random()
    de = language_short_name == 'de'
    t = datetime.date.fromisoformat(today)

    def ex(key):
        return EXERCISES[key][0] if de else EXERCISES[key][1]

    def ing(key):
        return INGREDIENTS[key][0] if de else INGREDIENTS[key][1]

    rows = {k: [] for k in ('manager_workout', 'manager_day', 'manager_day_day', 'manager_set',
                            'manager_set_exercises', 'manager_setting', 'manager_workoutlog',
                            'weight_weightentry', 'nutrition_nutritionplan', 'nutrition_meal',
                            'nutrition_mealitem', 'manager_schedule', 'manager_schedulestep')}
    W = rows['manager_workout']
    W.append({'_ref': 'w1', 'user_id': user_id, 'comment': 'Sample workout', 'creation_date': today})
    rows['manager_day'] += [{'_ref': 'd1', 'training_id': {'ref': 'w1'}, 'description': 'Sample day'},
                            {'_ref': 'd2', 'training_id': {'ref': 'w1'}, 'description': 'Another sample day'}]
    rows['manager_day_day'] += [{'day_id': {'ref': 'd1'}, 'daysofweek_id': 1},
                                {'day_id': {'ref': 'd2'}, 'daysofweek_id': 3}]

    def add_set(ref, order, exercises):
        rows['manager_set'].append({'_ref': ref, 'exerciseday_id': {'ref': 'd1'}, 'sets': 4,
                                    'order': order})
        for i, e in enumerate(exercises):
            rows['manager_set_exercises'].append({'set_id': {'ref': ref}, 'exercise_id': e,
                                                  'sort_value': i})

    def settings(ref, exercise, reps_list):
        for i, reps in enumerate(reps_list, start=1):
            rows['manager_setting'].append({'set_id': {'ref': ref}, 'exercise_id': exercise,
                                            'reps': reps, 'order': i, 'repetition_unit_id': 1,
                                            'weight': None, 'weight_unit_id': 1, 'comment': ''})

    def logs(exercise, reps_values, base, spread):
        for reps in reps_values:
            for i in range(1, 8):
                rows['manager_workoutlog'].append({
                    'user_id': user_id, 'exercise_id': exercise, 'workout_id': {'ref': 'w1'},
                    'reps': reps, 'weight': str(base - reps + rng.randint(1, spread)),
                    'repetition_unit_id': 1, 'weight_unit_id': 1,
                    'date': (t - datetime.timedelta(weeks=i)).isoformat()})

    add_set('s1', 2, [ex('curls')])
    settings('s1', ex('curls'), [8])
    logs(ex('curls'), (8, 10, 12), 18, 4)
    add_set('s2', 2, [ex('french_press')])
    settings('s2', ex('french_press'), [8])
    logs(ex('french_press'), (7, 10), 30, 4)
    add_set('s3', 3, [ex('squats')])
    settings('s3', ex('squats'), [10])
    logs(ex('squats'), (5, 10, 12), 110, 10)
    add_set('s4', 4, [ex('crunches'), ex('leg_raises')])
    settings('s4', ex('crunches'), [30, 99, 35])
    settings('s4', ex('leg_raises'), [30, 40, 99])

    for i in range(1, 20):
        d = (t - datetime.timedelta(days=i)).isoformat()
        if d not in existing_weight_dates:
            rows['weight_weightentry'].append({'user_id': user_id, 'date': d,
                                               'weight': str(80 + 0.5 * i + rng.randint(1, 3))})

    rows['nutrition_nutritionplan'].append({'_ref': 'p1', 'user_id': user_id,
                                            'language_id': language_id,
                                            'description': 'Sample nutrional plan',
                                            'has_goal_calories': 0, 'creation_date': today})
    for ref, order, time in (('m1', 1, '07:30:00'), ('m2', 2, '11:00:00'), ('m3', 3, '13:00:00')):
        rows['nutrition_meal'].append({'_ref': ref, 'plan_id': {'ref': 'p1'}, 'order': order,
                                       'time': time})
    items = [('m1', 1, ing('oatmeal'), None, 100), ('m1', 2, ing('milk'), None, 100),
             ('m1', 3, ing('protein'), None, 30),
             ('m2', 1, ing('bread'), None if de else 9874, 80 if de else 2),
             ('m2', 2, ing('turkey'), None, 100), ('m2', 3, ing('cottage'), None, 50),
             ('m2', 4, ing('tomato'), None if de else 5950, 120 if de else 1)]
    for meal, order, ingredient, unit, amount in items:
        rows['nutrition_mealitem'].append({'meal_id': {'ref': meal}, 'order': order,
                                           'ingredient_id': ingredient, 'weight_unit_id': unit,
                                           'amount': str(amount)})

    for ref, n in (('w2', 1), ('w3', 2), ('w4', 3)):
        W.append({'_ref': ref, 'user_id': user_id, 'creation_date': today,
                  'comment': 'Placeholder workout nr {0} for schedule'.format(n)})
    sch = rows['manager_schedule']
    sch.append({'_ref': 'sc1', 'user_id': user_id, 'name': 'My cool workout schedule',
                'start_date': (t - datetime.timedelta(weeks=4)).isoformat(),
                'is_active': 1, 'is_loop': 1})
    sch.append({'_ref': 'sc2', 'user_id': user_id, 'name': 'Empty placeholder schedule',
                'start_date': (t - datetime.timedelta(weeks=15)).isoformat(),
                'is_active': 0, 'is_loop': 0})
    sch.append({'_ref': 'sc3', 'user_id': user_id, 'name': 'Empty placeholder schedule',
                'start_date': (t - datetime.timedelta(weeks=30)).isoformat(),
                'is_active': 0, 'is_loop': 0})
    for schedule, workout, duration, order in (('sc1', 'w2', 2, 1), ('sc1', 'w1', 4, 2),
                                               ('sc1', 'w3', 1, 3), ('sc1', 'w4', 6, 4),
                                               ('sc2', 'w2', 2, 1), ('sc3', 'w4', 2, 1)):
        rows['manager_schedulestep'].append({'schedule_id': {'ref': schedule},
                                             'workout_id': {'ref': workout},
                                             'duration': duration, 'order': order})
    return rows
