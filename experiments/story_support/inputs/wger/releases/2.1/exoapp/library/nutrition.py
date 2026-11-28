"""Nutrition and body computations of wger 2.1. Standard library only.

Values are decimals as text (or numbers) as stored. An ingredient is a dict of
wger.nutrition_ingredient columns 'energy', 'protein', 'carbohydrates',
'carbohydrates_sugar', 'fat', 'fat_saturated', 'fibres', 'sodium'.
Results are quantized to two places like the app (Decimal default rounding,
ROUND_HALF_EVEN).
"""

import datetime
from decimal import Decimal

TWOPLACES = Decimal('0.01')
FOURPLACES = Decimal('0.0001')
KG_IN_LBS = Decimal(2.20462262)  # wger/utils/units.py, a float turned into Decimal
LB_IN_KG = Decimal(0.45359237)
ENERGY_FACTOR = {
    'protein': {'kg': 4, 'lb': 113},
    'carbohydrates': {'kg': 4, 'lb': 113},
    'fat': {'kg': 9, 'lb': 225},
}
KEYS = ('energy', 'protein', 'carbohydrates', 'carbohydrates_sugar', 'fat',
        'fat_saturated', 'fibres', 'sodium')


def _d(value):
    return Decimal(str(value))


def _g_to_oz(value):
    """AbstractWeight(value, 'g').oz of wger/utils/units.py."""
    kg = Decimal(value).quantize(FOURPLACES) / Decimal(1000)
    lb = (kg * KG_IN_LBS).quantize(FOURPLACES)
    return (lb * 16).quantize(FOURPLACES)


def _lb_to_kg(value):
    """AbstractWeight(value, 'lb').kg of wger/utils/units.py."""
    return (Decimal(value).quantize(FOURPLACES) * LB_IN_KG).quantize(FOURPLACES)


def item_values(amount, ingredient, unit=None, use_metric=True):
    """Return the nutritional values of a meal item or diary entry as decimal texts.

    amount: wger.nutrition_mealitem.amount (or logitem). ingredient: the
    wger.nutrition_ingredient columns. unit: ``{'amount', 'gram'}`` of the
    item's wger.nutrition_ingredientweightunit, or None for grams.
    use_metric: wger.core_userprofile.weight_unit == 'kg'.
    The item weighs amount g, or amount × unit amount × unit gram; each value is
    per-100 g value × weight / 100 (NULL nutrients count 0); without metric all
    but energy become ounces. Adds energy_kilojoule = energy × 4.184.

    Basis: ``wger/nutrition/helpers.py#BaseMealItem.get_nutritional_values``.
    Called by the app (plan view, diary, API nutritional_values).
    """
    if unit is None:
        weight = _d(amount)
    else:
        weight = _d(amount) * _d(unit['amount']) * _d(unit['gram'])
    out = {k: Decimal(0) for k in KEYS}
    for key in ('energy', 'protein', 'carbohydrates', 'fat'):
        out[key] += _d(ingredient[key]) * weight / 100
    for key in ('carbohydrates_sugar', 'fat_saturated', 'fibres', 'sodium'):
        if ingredient.get(key):
            out[key] += _d(ingredient[key]) * weight / 100
    if not use_metric:
        for key in KEYS:
            if key != 'energy':
                out[key] = _g_to_oz(out[key])
    out['energy_kilojoule'] = Decimal(out['energy']) * Decimal(4.184)
    return {k: str(Decimal(v).quantize(TWOPLACES)) for k, v in out.items()}


def sum_values(values):
    """Return the sum of item (or meal) values, with energy_kilojoule recomputed.

    values: list of dicts from ``item_values``. Basis:
    ``wger/nutrition/models/meal.py#Meal.get_nutritional_values`` and
    ``wger/nutrition/models/plan.py#NutritionPlan.get_log_summary`` (the diary
    summary sums without energy_kilojoule and without rounding).
    Called by the app.
    """
    out = {k: Decimal(0) for k in KEYS}
    for v in values:
        for k in KEYS:
            out[k] += _d(v[k])
    out['energy_kilojoule'] = Decimal(out['energy']) * Decimal(4.184)
    return {k: str(Decimal(v).quantize(TWOPLACES)) for k, v in out.items()}


def plan_values(meal_values, weight=None, use_metric=True):
    """Return a plan's {'total', 'percent', 'per_kg'} values as decimal texts.

    meal_values: list of dicts from ``sum_values`` per meal. weight: the weight
    of ``closest_weight_entry`` (or None). use_metric: profile weight_unit == 'kg'.
    percent of protein, carbohydrates, fat = total × energy factor (4/4/9 per g,
    113/113/225 per oz) / energy × 100 when energy is not 0; per_kg = total /
    weight when there is a non-zero weight.

    Basis: ``wger/nutrition/models/plan.py#NutritionPlan.get_nutritional_values``. Called by the app.
    """
    unit = 'kg' if use_metric else 'lb'
    total = {k: Decimal(0) for k in KEYS}
    for v in meal_values:
        for k in KEYS:
            total[k] += _d(v[k])
    total['energy_kilojoule'] = total['energy'] * Decimal(4.184)
    percent = {'protein': Decimal(0), 'carbohydrates': Decimal(0), 'fat': Decimal(0)}
    per_kg = {'protein': Decimal(0), 'carbohydrates': Decimal(0), 'fat': Decimal(0)}
    energy = total['energy']
    if energy:
        for k in percent:
            percent[k] = total[k] * ENERGY_FACTOR[k][unit] / energy * 100
    if weight not in (None, '') and _d(weight):
        for k in per_kg:
            per_kg[k] = total[k] / _d(weight)
    result = {'total': total, 'percent': percent, 'per_kg': per_kg}
    return {g: {k: str(Decimal(v).quantize(TWOPLACES)) for k, v in d.items()} for g, d in result.items()}


def closest_weight_entry(entries, target):
    """Return the (date, weight) entry closest to ``target`` or None.

    entries: the user's wger.weight_weightentry rows as (date, weight).
    target: the plan's creation_date. Takes the first entry on or after and the
    last on or before target; the later one wins only when strictly closer.

    Basis: ``wger/nutrition/models/plan.py#NutritionPlan.get_closest_weight_entry``. Called by the app.
    """
    t = datetime.date.fromisoformat(target)
    after = sorted((e for e in entries if datetime.date.fromisoformat(e[0]) >= t), key=lambda e: e[0])
    before = sorted((e for e in entries if datetime.date.fromisoformat(e[0]) <= t), key=lambda e: e[0], reverse=True)
    gte = after[0] if after else None
    lte = before[0] if before else None
    if gte is None or lte is None:
        return gte or lte
    if abs(datetime.date.fromisoformat(gte[0]) - t) < abs(datetime.date.fromisoformat(lte[0]) - t):
        return gte
    return lte


def calories_approximation(goal, actual):
    """Return 1 (within 3 %), 2 (7 %), 3 (10 %) or 4 for a plan's energy vs the goal.

    goal: wger.core_userprofile.calories. actual: the plan's total energy.
    Basis: ``wger/nutrition/models/plan.py#NutritionPlan.get_calories_approximation``. Called by the app.
    """
    g = float(goal)
    a = float(actual)
    if g * 0.97 < a < g * 1.03:
        return 1
    if g * 0.93 < a < g * 1.07:
        return 2
    if g * 0.9 < a < g * 1.10:
        return 3
    return 4


def bmi(weight, height_cm, use_metric=True):
    """Return the body-mass index as text with two decimals ('0.00' when data is missing).

    weight: the latest weight entry (in lb when not metric). height_cm: profile height.
    Basis: ``wger/core/models/profile.py#UserProfile.calculate_bmi``; ``wger/nutrition/views/bmi.py#calculate``.
    Called by the app.
    """
    if not weight or not height_cm or not _d(weight):
        return '0.00'
    w = _d(weight) if use_metric else _lb_to_kg(weight)
    return '{0:.2f}'.format(w / pow(Decimal(height_cm) / Decimal(100), 2))


def bmr(weight, height_cm, age, gender, use_metric=True):
    """Return the basal metabolic rate (Mifflin-St Jeor) as decimal text, '0.00' when data is missing.

    10·kg + 6.25·cm − 5·age + (5 for gender '1', −161 otherwise).
    Basis: ``wger/core/models/profile.py#UserProfile.calculate_basal_metabolic_rate``. Called by the app.
    """
    if weight is None or height_cm is None or age is None:
        return '0.00'
    w = _d(weight) if use_metric else _lb_to_kg(weight)
    factor = 5 if gender == '1' else -161
    rate = 10 * w + Decimal(6.25) * int(height_cm) - 5 * int(age) + factor
    return str(Decimal(str(rate)).quantize(TWOPLACES))


def activities_factor(profile):
    """Return the physical activity factor as text with two decimals.

    profile: dict with sleep_hours, work_hours, work_intensity, sport_hours,
    sport_intensity, freetime_hours, freetime_intensity (wger.core_userprofile).
    (sleep·0.95 + work·{1.5,1.8,2.2} + sport/7·{4,6,10} + free·{1.3,1.9,2.4}) / 24
    for intensity '1', '2', other. Total calories = bmr × factor.
    Basis: ``wger/core/models/profile.py#UserProfile.calculate_activities``. Called by the app.
    """
    sleep = profile['sleep_hours'] * 0.95
    work = profile['work_hours'] * {'1': 1.5, '2': 1.8}.get(profile['work_intensity'], 2.2)
    sport = (profile['sport_hours'] / 7.0) * {'1': 4, '2': 6}.get(profile['sport_intensity'], 10)
    free = profile['freetime_hours'] * {'1': 1.3, '2': 1.9}.get(profile['freetime_intensity'], 2.4)
    total = (sleep + work + sport + free) / 24.0
    return str(Decimal(str(total)).quantize(TWOPLACES))


def bodyweight_write(entries, today):
    """Return 'add' or 'update' for a weight given in the BMR or BMI calculator.

    entries: the user's wger.weight_weightentry rows as (date, weight). today: 'YYYY-MM-DD'.
    'add' (a new entry dated today) when there is none or the latest is more
    than 3 days old; otherwise 'update' (set the latest entry's weight).
    Basis: ``wger/core/models/profile.py#UserProfile.user_bodyweight``. Called by the app
    (weight_weightentry.C3).
    """
    if not entries:
        return 'add'
    latest = max(datetime.date.fromisoformat(e[0]) for e in entries)
    if datetime.date.fromisoformat(today) - latest > datetime.timedelta(days=3):
        return 'add'
    return 'update'
