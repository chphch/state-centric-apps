"""Nutrition computations of wger 2.7: values of meal items, meals and plans, the
body weight a plan uses for per-kg values, the calorie calculator, and the
sanity checks of imported ingredients.

Ingredients are dicts with energy (kcal/100 g), protein, carbohydrates,
carbohydrates_sugar, fat, fat_saturated, fiber, sodium (g/100 g, None when unknown).
"""

import datetime
from decimal import Decimal

ENERGY_FACTOR = {'protein': 4, 'carbohydrates': 4, 'fat': 9, 'fiber': 2}
ENERGY_CHECK_MIN_KCAL = 13
ENERGY_CHECK_TOLERANCE_RELATIVE = 0.3
ENERGY_CHECK_TOLERANCE_ABSOLUTE_KCAL = 5
TWOPLACES = Decimal('0.01')
OPTIONAL = ('carbohydrates_sugar', 'fat_saturated', 'fiber', 'sodium')


def item_values(amount, unit_gram: int | None, ingredient: dict) -> dict:
    """Nutrients of a meal item or diary entry: grams = amount × unit grams (or
    amount when no unit), each value × grams / 100; optional nutrients stay None
    when the ingredient has none (or 0).
    Basis: wger/nutrition/helpers.py#BaseMealItem.get_nutritional_values."""
    grams = Decimal(amount) * Decimal(unit_gram) if unit_gram else Decimal(amount)
    out = {k: Decimal(ingredient[k]) * grams / 100 for k in ('energy', 'protein', 'carbohydrates', 'fat')}
    for k in OPTIONAL:
        out[k] = Decimal(ingredient[k]) * grams / 100 if ingredient.get(k) else None
    return out


def add_values(a: dict, b: dict) -> dict:
    """Sum of two value dicts; an optional nutrient present on one side only
    keeps that side's value. Basis: wger/nutrition/helpers.py#NutritionalValues.__add__."""
    out = {k: a[k] + b[k] for k in ('energy', 'protein', 'carbohydrates', 'fat')}
    for k in OPTIONAL:
        out[k] = a[k] + b[k] if a.get(k) and b.get(k) else (a.get(k) or b.get(k))
    return out


def zero_values() -> dict:
    return {'energy': 0, 'protein': 0, 'carbohydrates': 0, 'fat': 0,
            'carbohydrates_sugar': None, 'fat_saturated': None, 'fiber': None, 'sodium': None}


def plan_values(items: list[dict], weight_kg) -> dict:
    """{'total', 'percent', 'per_kg'} of a plan: total over item_values of all
    meal items; percent of energy of protein (×4), carbohydrates (×4) and fat
    (×9) when energy > 0; per kg of ``weight_kg`` (the closest body weight
    entry, None or 0 for none). Each item is {'amount', 'unit_gram', 'ingredient'}.
    Basis: wger/nutrition/models/plan.py#NutritionPlan.get_nutritional_values."""
    total = zero_values()
    for it in items:
        total = add_values(total, item_values(it['amount'], it.get('unit_gram'), it['ingredient']))
    percent = {'protein': 0, 'carbohydrates': 0, 'fat': 0}
    per_kg = {'protein': 0, 'carbohydrates': 0, 'fat': 0}
    if total['energy']:
        for k in percent:
            percent[k] = total[k] * ENERGY_FACTOR[k] / total['energy'] * 100
    if weight_kg:
        for k in per_kg:
            per_kg[k] = total[k] / Decimal(weight_kg)
    return {'total': total, 'percent': percent, 'per_kg': per_kg}


def closest_weight_entry(entries: list[dict], day: datetime.date, tz) -> dict | None:
    """The body weight entry closest to ``day`` (the plan's creation_date):
    the first at or after day start and the last at or before it; the later
    one wins only when strictly closer by calendar days.
    Basis: wger/nutrition/models/plan.py#NutritionPlan.get_closest_weight_entry."""
    target = datetime.datetime.combine(day, datetime.time(), tzinfo=tz)
    after = sorted([e for e in entries if e['date'] >= target], key=lambda e: e['date'])
    before = sorted([e for e in entries if e['date'] <= target], key=lambda e: e['date'], reverse=True)
    gte = after[0] if after else None
    lte = before[0] if before else None
    if gte is None or lte is None:
        return gte or lte
    if abs(gte['date'].date() - day) < abs(lte['date'].date() - day):
        return gte
    return lte


def basal_metabolic_rate(weight_kg, height_cm, age, gender: str | None) -> Decimal:
    """Mifflin-St Jeor: 10·kg + 6.25·cm − 5·age + (5 male '1', −161 otherwise),
    two decimals; 0 when any input is missing.
    Basis: wger/core/models/profile.py#UserProfile.calculate_basal_metabolic_rate."""
    if weight_kg is None or height_cm is None or age is None:
        return Decimal('0.00')
    factor = 5 if gender == '1' else -161
    rate = 10 * Decimal(weight_kg) + Decimal(6.25) * height_cm - 5 * age + factor
    return Decimal(str(rate)).quantize(TWOPLACES)


def activity_factor(sleep_hours, work_hours, work_intensity, sport_hours, sport_intensity,
                    freetime_hours, freetime_intensity) -> Decimal:
    """Physical activity level: (sleep·0.95 + work·{1.5,1.8,2.2} +
    sport/7·{4,6,10} + free·{1.3,1.9,2.4}) / 24, two decimals; intensities '1'
    low, '2' medium, anything else high.
    Basis: wger/core/models/profile.py#UserProfile.calculate_activities."""
    def pick(level, low, med, high):
        return low if level == '1' else med if level == '2' else high
    total = (sleep_hours * 0.95 + work_hours * pick(work_intensity, 1.5, 1.8, 2.2)
             + (sport_hours / 7.0) * pick(sport_intensity, 4, 6, 10)
             + freetime_hours * pick(freetime_intensity, 1.3, 1.9, 2.4)) / 24.0
    return Decimal(str(total)).quantize(TWOPLACES)


def hours_sum_ok(sleep_hours, freetime_hours, work_hours) -> bool:
    """The web forms' check: when all three are set their sum is at most 24.
    Basis: wger/core/models/profile.py#UserProfile.clean."""
    if sleep_hours and freetime_hours and work_hours:
        return sleep_hours + freetime_hours + work_hours <= 24
    return True


def ingredient_sanity_error(data: dict) -> str | None:
    """Rule nutrition_ingredient.R1 for an ingredient the app adds; returns the
    refusal or None. Basis: wger/nutrition/dataclasses.py#IngredientData.sanity_checks."""
    if not data.get('name'):
        return 'Name is empty!'
    macros = ['protein', 'fat', 'fat_saturated', 'carbohydrates', 'carbohydrates_sugar',
              'sodium', 'fiber']
    for f in ['energy'] + macros:
        v = data.get(f)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float, Decimal))):
            return f'Value for {f} is not a number: {v!r}'
    for m in macros:
        v = data.get(m)
        if v and v > 100:
            return f'Value for {m} is greater than 100: {v}'
    if data.get('fat_saturated') and data['fat_saturated'] > data['fat']:
        return 'Saturated fat is greater than fat'
    if data.get('carbohydrates_sugar') and data['carbohydrates_sugar'] > data['carbohydrates']:
        return 'Sugar is greater than carbohydrates'
    if data['carbohydrates'] + data['protein'] + data['fat'] > 105:
        return 'Total of carbohydrates, protein and fat is greater than 105!'
    if data.get('nutriscore') is not None and data['nutriscore'] not in ('a', 'b', 'c', 'd', 'e'):
        return 'Invalid nutriscore value'
    computed = (data['protein'] * 4 + data['carbohydrates'] * 4 + data['fat'] * 9
                + (data.get('fiber') or 0) * 2)
    energy = data['energy']
    if energy > ENERGY_CHECK_MIN_KCAL or computed > ENERGY_CHECK_MIN_KCAL:
        lo = energy * (1 - ENERGY_CHECK_TOLERANCE_RELATIVE) - ENERGY_CHECK_TOLERANCE_ABSOLUTE_KCAL
        hi = energy * (1 + ENERGY_CHECK_TOLERANCE_RELATIVE) + ENERGY_CHECK_TOLERANCE_ABSOLUTE_KCAL
        if not lo <= computed <= hi:
            return 'Energy computed from the macronutrients does not match the declared energy'
    return None
