"""Nutritional sums of a nutrition plan in wger 1.0.

Standard library only.
"""

KEYS = ("energy", "protein", "carbohydrates", "carbohydrates_sugar",
        "fat", "fat_saturated", "fibres", "sodium")


def _py2_div(numerator, denominator):
    """Python 2 `/`: whole-number (floor) division when both are integers."""
    if isinstance(numerator, int) and isinstance(denominator, int):
        return numerator // denominator
    return numerator / denominator


def nutritional_values(items):
    """Return the plan's sums of the eight nutrients.

    items: every meal item of the plan (all its meals), each a dict with
      amount_gramm: integer grams (nutrition_mealitem.amount_gramm),
      energy: integer kcal per 100 g, protein, carbohydrates, fat: real g per 100 g,
      carbohydrates_sugar, fat_saturated, fibres, sodium: real g per 100 g or None
      (the item's nutrition_ingredient values), and optionally ingredient_id.
    Returns {'energy', 'protein', 'carbohydrates', 'carbohydrates_sugar', 'fat',
    'fat_saturated', 'fibres', 'sodium'}, each starting at 0 and adding
    value * amount_gramm / 100 per item.  Items with amount_gramm 0 (or no
    ingredient) are skipped.  The four optional nutrients are added only when
    set and not 0.  Energy is an integer column and amount_gramm too, so the
    release's Python 2 code divides each item's energy * amount by 100 with
    whole-number (floor) division; this is kept.

    Basis: `nutrition/models.py#NutritionPlan.get_nutritional_values`, shown by
    `manager/views.py#index` (energy, protein, carbohydrates, fat) and
    `nutrition/views.py#view` (also fibres and sodium).  Called by the app and
    the agent.
    """
    totals = {key: 0 for key in KEYS}
    for item in items:
        amount = item.get("amount_gramm")
        if item.get("ingredient_id", True) is None or not amount:
            continue
        amount = int(amount)
        # energy is an IntegerField: Python 2 floor division
        totals["energy"] += _py2_div(int(item["energy"]) * amount, 100)
        # the others are FloatFields: Django returns floats, so true division
        totals["protein"] += float(item["protein"]) * amount / 100
        totals["carbohydrates"] += float(item["carbohydrates"]) * amount / 100
        if item.get("carbohydrates_sugar"):
            totals["carbohydrates_sugar"] += float(item["carbohydrates_sugar"]) * amount / 100
        totals["fat"] += float(item["fat"]) * amount / 100
        if item.get("fat_saturated"):
            totals["fat_saturated"] += float(item["fat_saturated"]) * amount / 100
        if item.get("fibres"):
            totals["fibres"] += float(item["fibres"]) * amount / 100
        if item.get("sodium"):
            totals["sodium"] += float(item["sodium"]) * amount / 100
    return totals
