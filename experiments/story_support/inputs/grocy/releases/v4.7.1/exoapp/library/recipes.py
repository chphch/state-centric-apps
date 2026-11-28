"""Recipe and meal-plan logic of Grocy v4.7.1 that the state schema cannot express.

Standard library only. Rows are dicts with the stored column names.
"""

from datetime import date
import math


def nestings_resolved(recipes, nestings):
    """Every (recipe_id, includes_recipe_id, includes_servings) a recipe includes, directly
    or through other nestings, plus (id, id, 1) for each recipe itself; servings multiply
    along the chain.

    Basis: migrations/0243.sql#recipes_nestings_resolved.
    """
    out = [{'recipe_id': r['id'], 'includes_recipe_id': r['id'], 'includes_servings': 1, 'level': 0} for r in recipes]
    frontier = list(out)
    seen = 0
    while frontier:
        nxt = []
        for r1 in frontier:
            for rn in nestings:
                if rn['includes_recipe_id'] == r1['recipe_id']:
                    nxt.append({'recipe_id': rn['recipe_id'], 'includes_recipe_id': r1['includes_recipe_id'],
                                'includes_servings': (rn.get('servings') or 1) * r1['includes_servings'],
                                'level': r1['level'] + 1})
        seen += len(nxt)
        if seen > 100000:
            raise ValueError('Recursive nested recipe detected')
        out.extend(nxt)
        frontier = nxt
    return out


def nesting_creates_cycle(recipes, nestings, recipe_id, includes_recipe_id):
    """True when inserting or updating a nesting 'recipe_id includes includes_recipe_id'
    is refused: when recipe_id = includes_recipe_id and the nestings table is not empty,
    or when the resolved nestings already show includes_recipe_id including recipe_id
    (which also holds for recipe_id = includes_recipe_id when that recipe exists).

    Basis: migrations/0254.sql#prevent_self_nested_recipes_INS, #prevent_infinite_nested_recipes_INS
    (and their _UPD twins).
    """
    if recipe_id == includes_recipe_id and len(nestings) > 0:
        return True
    for r in nestings_resolved(recipes, nestings):
        if r['includes_recipe_id'] == recipe_id and r['recipe_id'] == includes_recipe_id:
            return True
    return False


def recipe_positions_resolved(recipe_id, recipes, nestings, positions, current, shopping_list,
                              prices=None, factors=None):
    """Ingredients of a recipe with nested recipes resolved, as the view recipes_pos_resolved.

    For each recipe X included by the recipe (itself included) and each ingredient of X:
    recipe_amount = amount x desired/base servings of the recipe, and for nested X also
    x includes_servings / X.base_servings; rounded up when round_up. stock_amount = the
    product's amount_aggregated in `current` (stock_current rows). Needed amount for
    the check is 0.00000001 when only_check_single_unit_in_stock, else recipe_amount.
    need_fulfilled = stock >= needed; missing_amount = |stock - recipe_amount| when
    stock - needed < 0, else 0; amount_on_shopping_list = the product's total over all
    lists; need_fulfilled_with_shopping_list compares round(stock + list amount (0 when
    the recipe has not_check_shoppinglist), 2) with round(needed, 2). Ingredients with
    not_check_stock_fulfillment are always fulfilled with nothing missing.
    costs = desired/base x (includes_servings / X.base when nested) x amount x price x
    price_factor (x factor when only_check_single_unit_in_stock), with prices a map
    product_id -> current price and factors product_id -> ingredient unit -> stock unit
    factor (sub-product substitution of the view is not applied here).

    Basis: migrations/0249.sql#recipes_pos_resolved; migrations/0247.sql#recipes_resolved.
    """
    prices = prices or {}
    factors = factors or {}
    by_id = {r['id']: r for r in recipes}
    r = by_id[recipe_id]
    cur = {c['product_id']: c for c in current}
    on_list = {}
    for s in shopping_list:
        if s.get('product_id') is not None:
            on_list[s['product_id']] = on_list.get(s['product_id'], 0) + (s.get('amount') or 0)
    out = []
    ratio = (r.get('desired_servings') or 0) * 1.0 / (r.get('base_servings') or 1)
    for rn in nestings_resolved(recipes, nestings):
        if rn['recipe_id'] != recipe_id:
            continue
        x = by_id.get(rn['includes_recipe_id'])
        if x is None:
            continue
        nested = rn['includes_recipe_id'] != recipe_id
        for rp in positions:
            if rp['recipe_id'] != x['id']:
                continue
            amount = rp['amount'] * ratio
            if nested:
                amount = amount * rn['includes_servings'] / (x.get('base_servings') or 1)
            if int(rp.get('round_up') or 0) == 1:
                amount = math.ceil(amount)
            stock = cur.get(rp['product_id'], {}).get('amount_aggregated', 0) or 0
            listed = on_list.get(rp['product_id'], 0)
            only_any = int(rp.get('only_check_single_unit_in_stock') or 0) == 1
            f = factors.get(rp['product_id'], 1.0) if only_any else 1.0
            costs = ratio * f * (rn['includes_servings'] / ((x.get('base_servings') or 1) if nested else 1)) \
                * rp['amount'] * (prices.get(rp['product_id']) or 0) * (rp.get('price_factor') or 1)
            if int(rp.get('not_check_stock_fulfillment') or 0) == 1:
                fulfilled, missing, fulfilled_list = 1, 0, 1
            else:
                needed = 0.00000001 if only_any else amount
                fulfilled = 1 if stock >= needed else 0
                missing = abs(stock - amount) if stock - needed < 0 else 0
                extra = 0 if int(r.get('not_check_shoppinglist') or 0) == 1 else listed
                fulfilled_list = 1 if round(stock + extra, 2) >= round(needed, 2) else 0
            out.append({'recipe_id': recipe_id, 'recipe_pos_id': rp['id'], 'product_id': rp['product_id'],
                        'recipe_amount': amount, 'stock_amount': stock, 'need_fulfilled': fulfilled,
                        'missing_amount': missing, 'amount_on_shopping_list': listed,
                        'need_fulfilled_with_shopping_list': fulfilled_list, 'qu_id': rp.get('qu_id'),
                        'costs': costs, 'is_nested_recipe_pos': 1 if nested else 0,
                        'only_check_single_unit_in_stock': 1 if only_any else 0,
                        'child_recipe_id': x['id']})
    return out


def costs_per_serving(resolved_positions, recipe):
    """Total ingredient costs divided by desired servings (by 1 when 0/NULL); the price of
    a recipe's self-produced product.

    Basis: migrations/0247.sql#recipes_resolved; services/RecipesService.php#ConsumeRecipe.
    """
    total = sum(p['costs'] for p in resolved_positions)
    servings = recipe.get('desired_servings') or 0
    return total / (servings if servings else 1)


def week_name(day):
    """Name of the meal-plan week recipe: SQLite STRFTIME('%Y-%W', day) with leading
    zeros stripped (LTRIM(..., '0')); %W counts weeks from the first Monday (00-53).

    Basis: migrations/0139.sql#create_internal_recipe.
    """
    return date.fromisoformat(day[:10]).strftime('%Y-%W').lstrip('0')


def rebuild_meal_plan_internal_recipes(day, meal_plan):
    """What the meal-plan triggers write for one day: the names of the day and week
    recipes, the nestings (included recipe -> summed recipe_servings) of each, and the
    ingredients ((product_id, product_qu_id) -> summed product_amount) of each, from the
    meal-plan rows of that day / of the same %Y-%W week (type 'recipe' with a recipe,
    type 'product' with a product). The caller deletes and re-inserts the two recipes with
    id = smallest recipe id - 1 each, deletes their nestings and inserts these.

    Basis: migrations/0139.sql#create_internal_recipe, #update_internal_recipe,
    #remove_internal_recipe.
    """
    week = date.fromisoformat(day[:10]).strftime('%Y-%W')

    def same_week(d):
        return date.fromisoformat(d[:10]).strftime('%Y-%W') == week

    def collect(rows):
        nest, pos = {}, {}
        for m in rows:
            if m.get('type') == 'recipe' and m.get('recipe_id') not in (None, ''):
                nest[m['recipe_id']] = nest.get(m['recipe_id'], 0) + (m.get('recipe_servings') or 0)
            if m.get('type') == 'product' and m.get('product_id') not in (None, ''):
                k = (m['product_id'], m.get('product_qu_id'))
                pos[k] = pos.get(k, 0) + (m.get('product_amount') or 0)
        return nest, pos

    day_nest, day_pos = collect([m for m in meal_plan if m['day'] == day])
    week_nest, week_pos = collect([m for m in meal_plan if same_week(m['day'])])
    return {'day_recipe_name': day, 'week_recipe_name': week_name(day),
            'day_nestings': day_nest, 'day_positions': day_pos,
            'week_nestings': week_nest, 'week_positions': week_pos}


def shadow_recipe_name(meal_plan_row):
    """Name of the internal recipe of one planned recipe: '<day>#<meal_plan.id>'.

    Basis: migrations/0139.sql#create_internal_recipe; services/RecipesService.php#ConsumeRecipe.
    """
    return f"{meal_plan_row['day']}#{meal_plan_row['id']}"
