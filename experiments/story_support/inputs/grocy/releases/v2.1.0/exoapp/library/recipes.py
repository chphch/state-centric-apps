"""Recipe resolution of Grocy v2.1.0 (commit e69346089472).

Re-implements the SQLite views recipes_nestings_resolved, recipes_pos_resolved
and recipes_resolved, and the choice of what a recipe consume books. Rows are
dicts keyed by the state schema's column names, values in their stored form;
NULL is None and SQL arithmetic with NULL gives None. Standard library only.
Paths are relative to the app repository.
"""

from collections import deque


def _num(value):
    """SQL numeric value of a stored value, None for NULL."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0  # SQLite reads non-numeric text as 0 in arithmetic


def _same_id(a, b):
    if a is None or b is None:
        return False
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def _mul(*values):
    result = 1.0
    for v in values:
        if v is None:
            return None
        result *= v
    return result


def _div(a, b):
    if a is None or b is None or b == 0:
        return None  # SQLite: division by zero is NULL
    return a / b


def recipes_nestings_resolved(recipes: list, nestings: list, limit: int = 100) -> list:
    """Every recipe with the recipes it includes, directly or deeper.

    Emulates the recursive CTE of view recipes_nestings_resolved: it starts
    with (recipe_id = id, includes_recipe_id = id, includes_servings = 1) for
    every recipe in id order, then takes queued rows one at a time and, for
    each grocy.recipes_nestings row rn (id order) with rn.includes_recipe_id
    = the row's recipe_id, queues (rn.recipe_id, the row's
    includes_recipe_id, rn.servings). So deeper levels carry only the direct
    nesting's servings. The CTE has LIMIT 100 over all its rows, base rows
    included, which also stops cycles; rows past the limit are lost.
    basis: migrations/0058.sql.
    """
    queue = deque({'recipe_id': r.get('id'), 'includes_recipe_id': r.get('id'), 'includes_servings': 1}
                  for r in sorted(recipes, key=lambda r: _num(r.get('id')) or 0))
    ordered_nestings = sorted(nestings, key=lambda n: _num(n.get('id')) or 0)
    result = []
    while queue and len(result) < limit:
        row = queue.popleft()
        result.append(row)
        for rn in ordered_nestings:
            if _same_id(rn.get('includes_recipe_id'), row['recipe_id']):
                queue.append({'recipe_id': rn.get('recipe_id'),
                              'includes_recipe_id': row['includes_recipe_id'],
                              'includes_servings': rn.get('servings')})
    return result


def recipes_pos_resolved(recipes: list, recipes_pos: list, nestings: list, products: list,
                         current_stock: list, shopping_list: list, current_prices: list) -> list:
    """Each recipe's ingredients with nesting, scaling and fulfilment.

    Emulates view recipes_pos_resolved. current_stock is stock.stock_current,
    current_prices is stock.products_current_price. For each resolved nesting
    row (recipe r, included recipe c, servings s), each grocy.recipes_pos row
    of c whose product exists gives:
      recipe_amount = amount * (r.desired_servings / r.base_servings) * s
      need = 1 when only_check_single_unit_in_stock = 1, else recipe_amount
      stock_amount = the product's current stock (0 when none)
      amount_on_shopping_list = summed shopping_list amount of the product
        (0 when none) * qu_factor_purchase_to_stock
      costs = need / qu_factor_purchase_to_stock * last_price
    and, when not_check_stock_fulfillment = 0:
      need_fulfilled = 1 if stock_amount >= need else 0
      missing_amount = need - stock_amount when positive, else 0
      need_fulfilled_with_shopping_list = 1 if stock_amount + (0 when
        r.not_check_shoppinglist = 1, else the shopping list sum) * factor
        >= need, else 0
    or, when not_check_stock_fulfillment = 1, need_fulfilled = 1,
    missing_amount = 0, need_fulfilled_with_shopping_list = 1. Positions with
    any other value are left out (the view's two WHERE branches). A NULL in
    the scaling gives NULL amounts, which count as not fulfilled.
    is_nested_recipe_pos is 1 for positions of an included recipe;
    child_recipe_id is c. Identical rows are merged (UNION); SQL gives no
    order.
    basis: migrations/0060.sql; migrations/0058.sql.
    """
    recipe_by_id = {str(r.get('id')): r for r in recipes}
    product_by_id = {str(p.get('id')): p for p in products}
    stock_by_product = {str(s.get('product_id')): s.get('amount') for s in current_stock}
    price_by_product = {str(c.get('product_id')): c.get('last_price') for c in current_prices}
    list_sum = {}
    for line in shopping_list:
        key = str(line.get('product_id'))
        list_sum[key] = (list_sum.get(key) or 0.0) + (_num(line.get('amount')) or 0.0)

    rows, seen = [], set()
    for rnr in recipes_nestings_resolved(recipes, nestings):
        r = recipe_by_id.get(str(rnr['recipe_id']))
        if r is None:
            continue
        scale = _div(_num(r.get('desired_servings')), _num(r.get('base_servings')))
        servings = _num(rnr['includes_servings'])
        for rp in sorted(recipes_pos, key=lambda x: _num(x.get('id')) or 0):
            if not _same_id(rp.get('recipe_id'), rnr['includes_recipe_id']):
                continue
            p = product_by_id.get(str(rp.get('product_id')))
            if p is None:
                continue
            check_flag = _num(rp.get('not_check_stock_fulfillment'))
            if check_flag not in (0.0, 1.0):
                continue
            factor = _num(p.get('qu_factor_purchase_to_stock'))
            recipe_amount = _mul(_num(rp.get('amount')), scale, servings)
            need = 1.0 if _num(rp.get('only_check_single_unit_in_stock')) == 1 else recipe_amount
            stock = _num(stock_by_product.get(str(rp.get('product_id')))) or 0.0
            sl = list_sum.get(str(rp.get('product_id'))) or 0.0
            on_list = _mul(sl, factor)
            last_price = _num(price_by_product.get(str(rp.get('product_id'))))
            costs = _mul(_div(need, factor), last_price)
            if check_flag == 0.0:
                fulfilled = 1 if need is not None and stock >= need else 0
                diff = None if need is None else stock - need
                missing = abs(diff) if diff is not None and diff < 0 else 0
                counted = 0.0 if _num(r.get('not_check_shoppinglist')) == 1 else sl
                with_list_total = None if factor is None else stock + counted * factor
                with_list = 1 if need is not None and with_list_total is not None and with_list_total >= need else 0
            else:
                fulfilled, missing, with_list = 1, 0, 1
            row = {
                'recipe_id': r.get('id'),
                'recipe_pos_id': rp.get('id'),
                'product_id': rp.get('product_id'),
                'recipe_amount': recipe_amount,
                'stock_amount': stock,
                'need_fulfilled': fulfilled,
                'missing_amount': missing,
                'amount_on_shopping_list': on_list,
                'need_fulfilled_with_shopping_list': with_list,
                'qu_id': rp.get('qu_id'),
                'costs': costs,
                'is_nested_recipe_pos': 0 if _same_id(rnr['recipe_id'], rnr['includes_recipe_id']) else 1,
                'ingredient_group': rp.get('ingredient_group'),
                'id': rp.get('id'),
                'child_recipe_id': rnr['includes_recipe_id'],
                'note': rp.get('note'),
            }
            key = tuple(sorted((k, repr(v)) for k, v in row.items()))
            if key not in seen:
                seen.add(key)
                rows.append(row)
    return rows


def recipes_resolved(recipes: list, positions_resolved: list) -> list:
    """Each recipe's fulfilment summary (view recipes_resolved).

    need_fulfilled and need_fulfilled_with_shopping_list = the smallest over
    the recipe's resolved positions (1 when it has none);
    missing_products_count = how many of them have need_fulfilled = 0;
    costs = the sum of their non-NULL costs (0 when none).
    basis: migrations/0059.sql.
    """
    result = []
    for r in recipes:
        rows = [p for p in positions_resolved if _same_id(p.get('recipe_id'), r.get('id'))]
        costs = [p['costs'] for p in rows if p.get('costs') is not None]
        result.append({
            'recipe_id': r.get('id'),
            'need_fulfilled': min((p['need_fulfilled'] for p in rows), default=1),
            'need_fulfilled_with_shopping_list': min((p['need_fulfilled_with_shopping_list'] for p in rows), default=1),
            'missing_products_count': sum(1 for p in rows if p['need_fulfilled'] == 0),
            'costs': sum(costs) if costs else 0,
        })
    return result


def consume_recipe_plan(recipe_id: int, recipes_pos: list) -> list:
    """What consuming a recipe books: [(product_id, amount), ...] in id order.

    The recipe's own grocy.recipes_pos rows (nested recipes not included)
    whose only_check_single_unit_in_stock is 0 (PHP loose == 0, so NULL and
    empty text count), each with its raw amount (desired_servings and
    not_check_stock_fulfillment are ignored). Each pair is a consume
    (stock.plan_consume) with recipe_id; one without enough stock writes
    nothing and the others still go through.
    basis: services/RecipesService.php#ConsumeRecipe.
    """
    plan = []
    for rp in sorted(recipes_pos, key=lambda x: _num(x.get('id')) or 0):
        if not _same_id(rp.get('recipe_id'), recipe_id):
            continue
        flag = rp.get('only_check_single_unit_in_stock')
        if flag is None or flag == '' or (_num(flag) or 0.0) == 0.0:
            plan.append((rp.get('product_id'), rp.get('amount')))
    return plan
