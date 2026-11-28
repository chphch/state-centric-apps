"""Nutritional calculations of wger 1.9.

Basis: app/wger/nutrition/models.py (MealItem.get_nutritional_values,
Meal.get_nutritional_values, NutritionPlan.get_nutritional_values,
NutritionPlan.get_closest_weight_entry, NutritionPlan.get_calories_approximation,
Ingredient.clean). Values are taken in their stored form: decimals as text or
numbers, dates as 'YYYY-MM-DD' text.
"""
import datetime
from decimal import Decimal

from units import convert_weight

TWOPLACES = Decimal('0.01')
KEYS = ('energy', 'protein', 'carbohydrates', 'carbohydrates_sugar',
        'fat', 'fat_saturated', 'fibres', 'sodium')

# kcal per gram ('kg' column) or per ounce ('lb' column), as in the app
ENERGY_FACTOR = {'protein': {'kg': 4, 'lb': 113},
                 'carbohydrates': {'kg': 4, 'lb': 113},
                 'fat': {'kg': 9, 'lb': 225}}
ENERGY_APPROXIMATION = 15


def _d(value):
    return Decimal(str(value))


def meal_item_values(amount, ingredient, unit=None, use_metric=True):
    """Nutritional values of one meal item.

    amount: nutrition_mealitem.amount (decimal text).
    ingredient: dict with the nutrition_ingredient columns energy, protein,
      carbohydrates, carbohydrates_sugar, fat, fat_saturated, fibres, sodium
      (decimal text, None for NULL).
    unit: None when the item is in grams (weight_unit_id NULL), else a dict
      {'amount': nutrition_ingredientweightunit.amount, 'gram': ...gram}.
    use_metric: True when core_userprofile.weight_unit is 'kg'; when False all
      values except energy are converted from grams to ounces.
    Returns a dict of the eight KEYS to decimal text with 2 places.

    The item's weight is amount (grams) or amount * unit.amount * unit.gram,
    exactly as MealItem.get_nutritional_values multiplies them.
    Called by the app (plan page, PDF, REST API nutritional_values and
    ingredient get_values).
    """
    amount = _d(amount)
    if unit is None:
        item_weight = amount
    else:
        item_weight = amount * _d(unit['amount']) * _d(unit['gram'])
    out = dict.fromkeys(KEYS, Decimal(0))
    out['energy'] += _d(ingredient['energy']) * item_weight / 100
    out['protein'] += _d(ingredient['protein']) * item_weight / 100
    out['carbohydrates'] += _d(ingredient['carbohydrates']) * item_weight / 100
    for key in ('carbohydrates_sugar', 'fat_saturated', 'fibres', 'sodium'):
        if ingredient.get(key) not in (None, '') and _d(ingredient[key]):
            out[key] += _d(ingredient[key]) * item_weight / 100
    out['fat'] += _d(ingredient['fat']) * item_weight / 100
    if not use_metric:
        for key in KEYS:
            if key != 'energy':
                out[key] = _d(convert_weight(out[key], 'g', 'oz'))
    return {k: str(Decimal(v).quantize(TWOPLACES)) for k, v in out.items()}


def meal_values(items, use_metric=True):
    """Sum of the values of a meal's items.

    items: list of dicts {'amount', 'ingredient', 'unit'} as for
      meal_item_values.
    Returns a dict of KEYS to decimal text with 2 places.
    Basis: Meal.get_nutritional_values. Called by the app.
    """
    out = dict.fromkeys(KEYS, Decimal(0))
    for item in items:
        values = meal_item_values(item['amount'], item['ingredient'],
                                  item.get('unit'), use_metric)
        for key in KEYS:
            out[key] += _d(values[key])
    return {k: str(Decimal(v).quantize(TWOPLACES)) for k, v in out.items()}


def plan_values(meals, use_metric=True, body_weight=None):
    """Totals, energy percentages and grams per body kg of a plan.

    meals: list of meals, each a list of items as for meal_values.
    use_metric: as above; picks the 'kg' or 'lb' energy factors.
    body_weight: weight_weightentry.weight of closest_weight_entry (decimal
      text) or None when the user has no entry; per_kg stays 0 then.
    Returns {'total': {...8 keys}, 'percent': {protein, carbohydrates, fat},
      'per_kg': {protein, carbohydrates, fat}}, all decimal text with 2 places.
    Basis: NutritionPlan.get_nutritional_values. Called by the app (dashboard,
    plan page, PDF, REST API).
    """
    unit = 'kg' if use_metric else 'lb'
    total = dict.fromkeys(KEYS, Decimal(0))
    for meal in meals:
        values = meal_values(meal, use_metric)
        for key in KEYS:
            total[key] += _d(values[key])
    percent = dict.fromkeys(('protein', 'carbohydrates', 'fat'), Decimal(0))
    per_kg = dict.fromkeys(('protein', 'carbohydrates', 'fat'), Decimal(0))
    energy = total['energy']
    if energy:
        for key in percent:
            percent[key] = total[key] * ENERGY_FACTOR[key][unit] / energy * 100
    if body_weight is not None:
        for key in per_kg:
            per_kg[key] = total[key] / _d(body_weight)

    def q(d):
        return {k: str(Decimal(v).quantize(TWOPLACES)) for k, v in d.items()}
    return {'total': q(total), 'percent': q(percent), 'per_kg': q(per_kg)}


def closest_weight_entry(entries, target_date):
    """The body weight entry closest to a day.

    entries: list of dicts {'id', 'date' ('YYYY-MM-DD'), 'weight'} of the
      plan owner's weight_weightentry rows.
    target_date: nutrition_nutritionplan.creation_date ('YYYY-MM-DD').
    Returns the chosen entry dict or None. On equal distance the earlier entry
    (on or before the day) wins, as in get_closest_weight_entry.
    Called by the app (plan page, PDF).
    """
    target = datetime.date.fromisoformat(target_date)
    dated = [(datetime.date.fromisoformat(e['date']), e) for e in entries]
    gte = sorted((x for x in dated if x[0] >= target), key=lambda x: x[0])
    lte = sorted((x for x in dated if x[0] <= target), key=lambda x: x[0], reverse=True)
    gte = gte[0] if gte else None
    lte = lte[0] if lte else None
    if gte is None or lte is None:
        chosen = gte or lte
        return chosen[1] if chosen else None
    if abs(gte[0] - target) < abs(lte[0] - target):
        return gte[1]
    return lte[1]


def calories_approximation(goal_calories, actual_energy):
    """How close a plan's energy is to the user's daily calories.

    goal_calories: core_userprofile.calories (integer).
    actual_energy: plan_values(...)['total']['energy'] (decimal text).
    Returns 1 (within 3 %), 2 (within 7 %), 3 (within 10 %) or 4 (more).
    Basis: NutritionPlan.get_calories_approximation. Called by the app when
    nutrition_nutritionplan.has_goal_calories is 1.
    """
    goal = _d(goal_calories)
    actual = _d(actual_energy)
    if goal * _d('1.03') > actual > goal * _d('0.97'):
        return 1
    if goal * _d('1.07') > actual > goal * _d('0.93'):
        return 2
    if goal * _d('1.10') > actual > goal * _d('0.9'):
        return 3
    return 4


def ingredient_energy_ok(energy, protein, carbohydrates, fat):
    """Check of nutrition_ingredient.R3.

    energy: integer kcal per 100 g; protein, carbohydrates, fat: decimal text
    (None or 0 counts as 0).
    Returns True when energy is 0/None, or when the energy computed as
    4*protein + 4*carbohydrates + 9*fat lies strictly between energy*0.85 and
    energy*1.15; False otherwise.
    Basis: Ingredient.clean. Called by SQL (rule check) and the app.
    """
    def part(value, factor):
        return _d(value) * factor if value not in (None, '') and _d(value) else Decimal(0)
    calculated = part(protein, 4) + part(carbohydrates, 4) + part(fat, 9)
    if not energy:
        return True
    energy = _d(energy)
    upper = energy * (1 + Decimal(ENERGY_APPROXIMATION) / Decimal(100))
    lower = energy * (1 - Decimal(ENERGY_APPROXIMATION) / Decimal(100))
    return upper > calculated > lower
