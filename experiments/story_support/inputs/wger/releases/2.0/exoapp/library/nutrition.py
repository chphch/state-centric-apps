"""wger 2.0 — nutrition computations the state schema cannot express.

Rows are dicts keyed by the wger.* column names; decimals are Decimal or
their text; dates are datetime.date (days in local time, the installation's
TIME_ZONE), datetimes are aware datetime.datetime (stored in UTC); the day of
a datetime is its date in local time.  Standard library only.
"""

from decimal import Decimal

from body import convert_weight

TWOPLACES = Decimal("0.01")
KJ_PER_KCAL = Decimal(4.184)  # the app builds it from the float, as here

ENERGY_FACTOR = {"protein": {"kg": 4, "lb": 113},
                 "carbohydrates": {"kg": 4, "lb": 113},
                 "fat": {"kg": 9, "lb": 225}}

KEYS = ("energy", "protein", "carbohydrates", "carbohydrates_sugar",
        "fat", "fat_saturated", "fibres", "sodium")


def _dec(v):
    if v is None or isinstance(v, Decimal):
        return v
    return Decimal(str(v))


def item_grams(item, ingredient_weight_unit=None):
    """Grams of a meal item or diary item: amount, or amount × unit amount × unit grams.

    basis: wger/nutrition/models.py#BaseMealItem.get_unit_type; #BaseMealItem.get_nutritional_values
    """
    if item.get("weight_unit") is None:
        return _dec(item["amount"])
    return _dec(item["amount"]) * _dec(ingredient_weight_unit["amount"]) * _dec(ingredient_weight_unit["gram"])


def item_nutritional_values(item, ingredient, ingredient_weight_unit=None, use_metric=True):
    """Nutritional values of one wger.meal_items or wger.log_items row.

    Ingredient values are per 100 g.  Optional values that are NULL or 0 add
    nothing.  When not metric, every value except energy is converted from
    grams to ounces.  energy_kilojoule = energy × 4.184.  All values are
    rounded to 2 places (half-even).

    basis: wger/nutrition/models.py#BaseMealItem.get_nutritional_values; wger/utils/units.py#AbstractWeight
    """
    grams = item_grams(item, ingredient_weight_unit)
    out = {k: Decimal(0) for k in KEYS}
    out["energy"] += Decimal(ingredient["energy"]) * grams / 100
    for k in ("protein", "carbohydrates", "fat"):
        out[k] += _dec(ingredient[k]) * grams / 100
    for k in ("carbohydrates_sugar", "fat_saturated", "fibres", "sodium"):
        if ingredient.get(k):
            out[k] += _dec(ingredient[k]) * grams / 100
    if not use_metric:
        for k in KEYS:
            if k != "energy":
                out[k] = convert_weight(out[k], "g", "oz")
    out["energy_kilojoule"] = Decimal(out["energy"]) * KJ_PER_KCAL
    return {k: Decimal(v).quantize(TWOPLACES) for k, v in out.items()}


def meal_nutritional_values(item_values):
    """Sum of the item values of a meal (each already rounded), with energy_kilojoule, rounded.

    basis: wger/nutrition/models.py#Meal.get_nutritional_values
    """
    out = {k: Decimal(0) for k in KEYS}
    for v in item_values:
        for k in KEYS:
            out[k] += v[k]
    out["energy_kilojoule"] = Decimal(out["energy"]) * KJ_PER_KCAL
    return {k: Decimal(v).quantize(TWOPLACES) for k, v in out.items()}


def closest_weight_entry(weight_entries, target_date):
    """The user's weight entry closest to `target_date`; on a tie the earlier one; None if none.

    basis: wger/nutrition/models.py#NutritionPlan.get_closest_weight_entry
    """
    gte = sorted([e for e in weight_entries if e["date"] >= target_date], key=lambda e: e["date"])
    lte = sorted([e for e in weight_entries if e["date"] <= target_date], key=lambda e: e["date"], reverse=True)
    g = gte[0] if gte else None
    l = lte[0] if lte else None
    if g is None or l is None:
        return g or l
    if abs(g["date"] - target_date) < abs(l["date"] - target_date):
        return g
    return l


def plan_nutritional_values(meal_values, use_metric, weight_entry=None):
    """Totals, percent of energy and grams per body weight unit of a nutrition plan.

    `meal_values` are meal_nutritional_values results; `weight_entry` is the
    closest_weight_entry to the plan's creation_date.  percent = total ×
    factor / energy × 100 with factors 4/4/9 (metric) or 113/113/225
    (imperial), only when energy is not 0; per_kg = total / entry weight.
    Everything rounded to 2 places.

    basis: wger/nutrition/models.py#NutritionPlan.get_nutritional_values
    """
    unit = "kg" if use_metric else "lb"
    total = {k: Decimal(0) for k in KEYS}
    for v in meal_values:
        for k in KEYS:
            total[k] += v[k]
    energy = total["energy"]
    total["energy_kilojoule"] = total["energy"] * KJ_PER_KCAL
    percent = {"protein": Decimal(0), "carbohydrates": Decimal(0), "fat": Decimal(0)}
    per_kg = {"protein": Decimal(0), "carbohydrates": Decimal(0), "fat": Decimal(0)}
    if energy:
        for k in percent:
            percent[k] = total[k] * ENERGY_FACTOR[k][unit] / energy * 100
    if weight_entry:
        for k in per_kg:
            per_kg[k] = total[k] / _dec(weight_entry["weight"])
    result = {"total": total, "percent": percent, "per_kg": per_kg}
    return {part: {k: Decimal(v).quantize(TWOPLACES) for k, v in vals.items()} for part, vals in result.items()}


def calories_approximation(goal_calories, actual_energy):
    """1 within 3 %, 2 within 7 %, 3 within 10 % of the profile's calories, else 4 (open bounds).

    basis: wger/nutrition/models.py#NutritionPlan.get_calories_approximation
    """
    a, g = float(actual_energy), float(goal_calories)
    if g * 0.97 < a < g * 1.03:
        return 1
    if g * 0.93 < a < g * 1.07:
        return 2
    if g * 0.9 < a < g * 1.10:
        return 3
    return 4


def diary_summary(item_values):
    """Sum of the diary items of one day (each from item_nutritional_values), not rounded again.

    The day of a diary item is the date of its datetime in local time.

    basis: wger/nutrition/models.py#NutritionPlan.get_log_summary; #NutritionPlan.get_log_entries
    """
    out = {k: Decimal(0) for k in KEYS}
    for v in item_values:
        for k in KEYS:
            out[k] += v[k]
    return out


def diary_days(log_items):
    """The distinct dates in local time that have diary items, newest first.

    basis: wger/nutrition/models.py#NutritionPlan.get_log_overview
    """
    return sorted({li["datetime"].astimezone().date() for li in log_items}, reverse=True)


def log_items_from_meals(meals, meal_items, plan_id, now, next_id):
    """Diary rows that 'log this meal' / 'log this plan' add: one per meal item, at `now`.

    Each copies ingredient, weight_unit and amount; plan is the meal's plan.

    basis: wger/nutrition/views/log.py#_logMealPlan
    """
    out = []
    meal_ids = [m["id"] for m in meals]
    for mi in meal_items:
        if mi["meal"] in meal_ids:
            out.append({"id": next_id("log_items"), "plan": plan_id, "datetime": now,
                        "ingredient": mi["ingredient"], "weight_unit": mi["weight_unit"],
                        "amount": mi["amount"]})
    return out


def copy_plan(plan, meals, meal_items, today, next_id):
    """Rows a nutrition plan copy adds: the plan (creation_date today) with its meals and items.

    Diary items are not copied.

    basis: wger/nutrition/views/plan.py#copy
    """
    out = {"nutrition_plans": [], "meals": [], "meal_items": []}
    p = dict(plan, id=next_id("nutrition_plans"), creation_date=today)
    out["nutrition_plans"].append(p)
    for m in [m for m in meals if m["plan"] == plan["id"]]:
        nm = dict(m, id=next_id("meals"), plan=p["id"])
        out["meals"].append(nm)
        for mi in [x for x in meal_items if x["meal"] == m["id"]]:
            out["meal_items"].append(dict(mi, id=next_id("meal_items"), meal=nm["id"]))
    return out
