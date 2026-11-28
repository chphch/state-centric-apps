"""Nutrition values and item-language lists of wger 1.7.

Basis: wger/nutrition/models.py (MealItem, Meal, NutritionPlan, Ingredient.clean, ENERGY_FACTOR),
wger/utils/language.py (load_item_languages, load_ingredient_languages).
Values are taken in their stored form (decimals as Decimal or decimal text, NULL as None).
Standard library only.
"""

from decimal import Decimal

from units import convert_weight

TWOPLACES = Decimal('0.01')

KEYS = ('energy', 'protein', 'carbohydrates', 'carbohydrates_sugar',
        'fat', 'fat_saturated', 'fibres', 'sodium')

# kcal per gram ('kg' users) or per ounce ('lb' users)
ENERGY_FACTOR = {'protein': {'kg': 4, 'lb': 113},
                 'carbohydrates': {'kg': 4, 'lb': 113},
                 'fat': {'kg': 9, 'lb': 225}}

ENERGY_APPROXIMATION = 15


def _d(value):
    return value if isinstance(value, Decimal) else Decimal(str(value))


def meal_item_values(amount, ingredient, unit_gram=None, unit_amount=None, use_metric=True):
    """Nutritional values of one meal item.

    Basis: wger/nutrition/models.py#MealItem.get_nutritional_values.
    amount: the item's amount (grams when it has no unit, else number of units).
    ingredient: dict with the eight KEYS of wger.nutrition_ingredient (optional ones may be None).
    unit_gram, unit_amount: the item's wger.nutrition_ingredientweightunit gram and amount, or
    None when the item is in grams. The base weight is amount * unit_amount * unit_gram.
    use_metric: False when the owner's weight_unit is 'lb'; then every value except energy is
    converted from grams to ounces.
    Returns a dict of the eight KEYS as Decimal quantized to two places (energy in kcal).
    Called by the app (plan page, PDF, REST API nutritional_values, ingredient get_values).
    """
    if unit_gram is None:
        item_weight = _d(amount)
    else:
        item_weight = _d(amount) * _d(unit_amount) * _d(unit_gram)
    out = dict((k, Decimal(0)) for k in KEYS)
    out['energy'] += _d(ingredient['energy']) * item_weight / 100
    out['protein'] += _d(ingredient['protein']) * item_weight / 100
    out['carbohydrates'] += _d(ingredient['carbohydrates']) * item_weight / 100
    out['fat'] += _d(ingredient['fat']) * item_weight / 100
    for key in ('carbohydrates_sugar', 'fat_saturated', 'fibres', 'sodium'):
        if ingredient.get(key):
            out[key] += _d(ingredient[key]) * item_weight / 100
    if not use_metric:
        for key in KEYS:
            if key != 'energy':
                out[key] = convert_weight(out[key], 'g', 'oz')
    return dict((k, Decimal(v).quantize(TWOPLACES)) for k, v in out.items())


def meal_values(item_values):
    """Sum of the values of a meal's items, quantized to two places.

    Basis: wger/nutrition/models.py#Meal.get_nutritional_values.
    item_values: list of dicts as returned by meal_item_values.
    Returns a dict of the eight KEYS.
    Called by the app.
    """
    out = dict((k, Decimal(0)) for k in KEYS)
    for values in item_values:
        for k in KEYS:
            out[k] += values[k]
    return dict((k, Decimal(v).quantize(TWOPLACES)) for k, v in out.items())


def plan_values(meal_value_list, body_weight, use_metric=True):
    """Totals, percent of energy and grams per body weight unit of a plan.

    Basis: wger/nutrition/models.py#NutritionPlan.get_nutritional_values.
    meal_value_list: list of dicts as returned by meal_values.
    body_weight: weight of the entry returned by closest_weight_entry, or None.
    use_metric: False for 'lb' users (percent then uses kcal per ounce).
    Returns {'total': {...8 keys}, 'percent': {protein, carbohydrates, fat},
    'per_kg': {protein, carbohydrates, fat}}, every value quantized to two places;
    percent is 0 when total energy is 0; per_kg is 0 when there is no weight entry.
    Called by the app (plan page, dashboard, PDF, REST API).
    """
    unit = 'kg' if use_metric else 'lb'
    result = {'total': dict((k, Decimal(0)) for k in KEYS),
              'percent': {'protein': 0, 'carbohydrates': 0, 'fat': 0},
              'per_kg': {'protein': 0, 'carbohydrates': 0, 'fat': 0}}
    for values in meal_value_list:
        for k in KEYS:
            result['total'][k] += values[k]
    energy = result['total']['energy']
    if energy:
        for k in result['percent']:
            result['percent'][k] = result['total'][k] * ENERGY_FACTOR[k][unit] / energy * 100
    if body_weight:
        for k in result['per_kg']:
            result['per_kg'][k] = result['total'][k] / _d(body_weight)
    for group in result.values():
        for k in group:
            group[k] = Decimal(group[k]).quantize(TWOPLACES)
    return result


def closest_weight_entry(entries, target):
    """The body weight entry closest to a plan's creation date.

    Basis: wger/nutrition/models.py#NutritionPlan.get_closest_weight_entry.
    entries: list of (date, weight) of the plan owner.
    target: the plan's creation_date.
    Returns the (date, weight) nearest to target; on a tie the one on or before target;
    None when there are no entries.
    Called by the app.
    """
    after = sorted([e for e in entries if e[0] >= target], key=lambda e: e[0])
    before = sorted([e for e in entries if e[0] <= target], key=lambda e: e[0], reverse=True)
    gte = after[0] if after else None
    lte = before[0] if before else None
    if gte is None or lte is None:
        return gte or lte
    if abs(gte[0] - target) < abs(lte[0] - target):
        return gte
    return lte


def calories_approximation(goal_calories, actual_calories):
    """How close a plan's energy is to the owner's goal calories.

    Basis: wger/nutrition/models.py#NutritionPlan.get_calories_approximation.
    Returns 1 (strictly within 3 %), 2 (7 %), 3 (10 %) or 4 (further).
    Called by the app (plan page when has_goal_calories is 1).
    """
    goal = _d(goal_calories)
    actual = _d(actual_calories)
    for level, pct in ((1, Decimal('0.03')), (2, Decimal('0.07')), (3, Decimal('0.10'))):
        if goal * (1 - pct) < actual < goal * (1 + pct):
            return level
    return 4


def ingredient_energy_plausible(energy, protein, carbohydrates, fat):
    """Check of nutrition_ingredient.R2.

    Basis: wger/nutrition/models.py#Ingredient.clean: 4*protein + 4*carbohydrates + 9*fat
    (per 100 g) must lie strictly between energy*0.85 and energy*1.15; missing or 0 nutrients
    count as 0; no check when energy is None or 0.
    Returns True when the write is acceptable.
    Called by SQL (rule check on ingredient writes).
    """
    if not energy:
        return True
    calc = (_d(protein or 0) * 4 + _d(carbohydrates or 0) * 4 + _d(fat or 0) * 9)
    upper = _d(energy) * (1 + Decimal(ENERGY_APPROXIMATION) / Decimal(100))
    lower = _d(energy) * (1 - Decimal(ENERGY_APPROXIMATION) / Decimal(100))
    return upper > calc > lower


def item_languages(page_language_id, item, configs, english_id=2):
    """Languages whose exercises ('1') or ingredients ('2') a page shows.

    Basis: wger/utils/language.py#load_item_languages.
    page_language_id: id of the wger.core_language of the page language.
    item: '1' or '2'.
    configs: list of (language_id, language_target_id, item, show) of wger.config_languageconfig.
    Returns the list of language_target_id with show true for that page language and item;
    [english_id] when there is none.
    Called by the app (lists, search, set form on mobile).
    """
    targets = [t for (src, t, it, show) in configs if src == page_language_id and it == item and show]
    return targets if targets else [english_id]


def ingredient_languages(page_language_id, page_short_name, configs, show_english, english_id=2):
    """Languages of the ingredients a user sees.

    Basis: wger/utils/language.py#load_ingredient_languages.
    show_english: the logged-in user's show_english_ingredients, or False when anonymous.
    Returns item_languages(…, '2', …) plus english_id when show_english is true and the page
    language is not 'en' (without duplicates).
    Called by the app (ingredient list and search).
    """
    langs = item_languages(page_language_id, '2', configs, english_id)
    if show_english and page_short_name != 'en' and english_id not in langs:
        langs = langs + [english_id]
    return langs
