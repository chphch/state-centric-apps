"""Recipe resolution, meal-plan internal recipes and recipe actions of Grocy v2.5.0.

Rows are dicts in stored form. The resolution functions compute the SQL views
recipes_nestings_resolved, recipes_pos_resolved and recipes_resolved.
"""

from collections import deque

from . import phpsem
from . import sqltime


def _n(v):
    num = phpsem.sql_num(v)
    return num if isinstance(num, (int, float)) else None


def _id(v):
    num = phpsem.sql_num(v)
    return num


def nestings_resolved(recipes, nestings, limit=100):
    """View recipes_nestings_resolved: (recipe_id, includes_recipe_id, includes_servings) rows.

    Recursive CTE as SQLite runs it: the queue starts with (id, id, 1) for every recipe in id
    order; each row taken from the queue is output, and for every nesting (in id order) whose
    includes_recipe_id is the row's recipe_id, (nesting.recipe_id, row.includes_recipe_id,
    nesting.servings) joins the end of the queue. Output stops after `limit` (100) rows in
    total, base rows included, so with 100 or more recipes nested recipes are not resolved
    and recipes past the 100th lose even their own row. includes_servings is the servings of
    the outermost nesting only (not multiplied along the chain).
    Basis: migrations/0058.sql (LIMIT 100).
    """
    queue = deque((_id(r.get("id")), _id(r.get("id")), 1) for r in sorted(recipes, key=lambda r: _id(r.get("id"))))
    nest_sorted = sorted(nestings, key=lambda n: _id(n.get("id")))
    out = []
    while queue and len(out) < limit:
        row = queue.popleft()
        out.append(row)
        for n in nest_sorted:
            if _id(n.get("includes_recipe_id")) == row[0]:
                queue.append((_id(n.get("recipe_id")), row[1], n.get("servings")))
    return out


def recipe_positions_resolved(recipes, nestings, positions, products, current_stock_rows, shopping_list, last_prices):
    """View recipes_pos_resolved: each ingredient of each recipe, its nested recipes included, with fulfillment and costs.

    For every resolved nesting row (r, inc, servings) and every ingredient rp of recipe inc whose
    product exists:
      recipe_amount = rp.amount * (r.desired_servings / r.base_servings)
                      * (servings / (inc.base_servings when r != inc, else 1))
      needed = 1 when rp.only_check_single_unit_in_stock = 1, else recipe_amount
      stock_amount = the product's stock_current amount_aggregated (0 when none)
      amount_on_shopping_list = sum of the product's items in all lists * qu_factor_purchase_to_stock
      with not_check_stock_fulfillment = 0: need_fulfilled = stock >= needed;
        missing_amount = needed - stock when positive, else 0;
        need_fulfilled_with_shopping_list = stock + (0 when r.not_check_shoppinglist = 1, else the
        list sum) * qu_factor >= needed
      with not_check_stock_fulfillment = 1: 1, 0, 1
      costs = needed / qu_factor * last purchase price * rp.price_factor
      calories = recipe_amount * (product calories or 0)
    NULL operands and division by zero give NULL (None), which counts as not fulfilled.
    Identical rows are merged and rows come out sorted by their columns (SQLite UNION).
    last_prices: products_current_price() result.
    Basis: migrations/0088.sql (recipes_pos_resolved); migrations/0054.sql.
    """
    rec = {_id(r.get("id")): r for r in recipes}
    prod = {_id(p.get("id")): p for p in products}
    sc = {}
    for row in current_stock_rows:
        sc.setdefault(_id(row.get("product_id")), row)
    sl = {}
    for item in shopping_list:
        pid = _id(item.get("product_id"))
        if pid is None:
            continue
        sl.setdefault(pid, []).append(item.get("amount"))
    sl_sum = {k: phpsem.sql_sum(v) for k, v in sl.items()}
    rows = []
    for rid, inc, inc_serv in nestings_resolved(recipes, nestings):
        r, rr = rec.get(rid), rec.get(inc)
        if r is None or rr is None:
            continue
        f1 = phpsem.sql_mul(phpsem.sql_div(phpsem.sql_mul(r.get("desired_servings"), 1.0), r.get("base_servings")), 1.0)
        divisor = phpsem.sql_mul(rr.get("base_servings"), 1.0) if rid != inc else 1
        f2 = phpsem.sql_div(phpsem.sql_mul(inc_serv, 1.0), divisor)
        for rp in sorted((p for p in positions if _id(p.get("recipe_id")) == inc), key=lambda p: _id(p.get("id"))):
            p = prod.get(_id(rp.get("product_id")))
            if p is None:
                continue
            ncsf = _n(rp.get("not_check_stock_fulfillment"))
            if ncsf not in (0, 1):
                continue
            factor = p.get("qu_factor_purchase_to_stock")
            recipe_amount = phpsem.sql_mul(rp.get("amount"), f1, f2)
            needed = 1 if _n(rp.get("only_check_single_unit_in_stock")) == 1 else recipe_amount
            stock_row = sc.get(_id(rp.get("product_id")))
            stock_amount = _n(stock_row.get("amount_aggregated")) if stock_row and stock_row.get("amount_aggregated") is not None else 0
            on_list = sl_sum.get(_id(rp.get("product_id")))
            on_list = on_list if on_list is not None else 0
            amount_on_list = phpsem.sql_mul(on_list, factor)
            if ncsf == 0:
                need_fulfilled = 1 if needed is not None and stock_amount >= needed else 0
                diff = None if needed is None else stock_amount - needed
                missing = abs(diff) if diff is not None and diff < 0 else 0
                list_part = 0 if _n(r.get("not_check_shoppinglist")) == 1 else on_list
                with_list = phpsem.sql_mul(list_part, factor)
                nfwsl = 1 if needed is not None and with_list is not None and stock_amount + with_list >= needed else 0
            else:
                need_fulfilled, missing, nfwsl = 1, 0, 1
            price = last_prices.get(_id(rp.get("product_id")))
            costs = phpsem.sql_mul(phpsem.sql_div(needed, factor), price, rp.get("price_factor"))
            calories = phpsem.sql_mul(recipe_amount, p.get("calories") if p.get("calories") is not None else 0)
            rows.append({
                "recipe_id": rid, "recipe_pos_id": _id(rp.get("id")), "product_id": _id(rp.get("product_id")),
                "recipe_amount": recipe_amount, "stock_amount": stock_amount, "need_fulfilled": need_fulfilled,
                "missing_amount": missing, "amount_on_shopping_list": amount_on_list,
                "need_fulfilled_with_shopping_list": nfwsl, "qu_id": rp.get("qu_id"), "costs": costs,
                "is_nested_recipe_pos": 0 if rid == inc else 1, "ingredient_group": rp.get("ingredient_group"),
                "id": _id(rp.get("id")), "child_recipe_id": inc, "note": rp.get("note"),
                "recipe_variable_amount": rp.get("variable_amount"),
                "only_check_single_unit_in_stock": rp.get("only_check_single_unit_in_stock"), "calories": calories})
    unique = []
    for row in rows:
        if row not in unique:
            unique.append(row)

    def sort_key(row):
        # SQLite order: NULL, then numbers, then text
        key = []
        for v in row.values():
            if v is None:
                key.append((0, 0, ""))
            elif isinstance(v, (int, float)):
                key.append((1, v, ""))
            else:
                key.append((2, 0, str(v)))
        return tuple(key)

    unique.sort(key=sort_key)
    return unique


def recipes_resolved(recipes, resolved_positions):
    """View recipes_resolved: per recipe need_fulfilled (MIN, 1 when no rows), need_fulfilled_with_shopping_list,
    missing_products_count (rows with need_fulfilled = 0), costs and calories (SUM, 0 when NULL).

    Basis: migrations/0088.sql (recipes_resolved).
    """
    out = []
    for r in sorted(recipes, key=lambda r: _id(r.get("id"))):
        rid = _id(r.get("id"))
        rows = [x for x in resolved_positions if x.get("recipe_id") == rid]
        nf = [x["need_fulfilled"] for x in rows if x["need_fulfilled"] is not None]
        nfl = [x["need_fulfilled_with_shopping_list"] for x in rows if x["need_fulfilled_with_shopping_list"] is not None]
        costs = phpsem.sql_sum(x["costs"] for x in rows)
        cal = phpsem.sql_sum(x["calories"] for x in rows)
        out.append({"recipe_id": rid, "need_fulfilled": min(nf) if nf else 1,
                    "need_fulfilled_with_shopping_list": min(nfl) if nfl else 1,
                    "missing_products_count": sum(1 for x in rows if x["need_fulfilled"] == 0),
                    "costs": costs if costs is not None else 0, "calories": cal if cal is not None else 0})
    return out


def plan_not_fulfilled_to_shopping_list(recipe_id, recipe, resolved_positions, products, excluded_product_ids, note):
    """RecipesService::AddNotFulfilledProductsToShoppingList: the shopping-list items it inserts.

    For each resolved position of the recipe whose product is not excluded:
    K = ceil((missing_amount - amount_on_shopping_list) / qu_factor_purchase_to_stock), or
    ceil(missing_amount / qu_factor) when the recipe's not_check_shoppinglist = 1; K > 0 inserts
    {product_id, amount K, note}. No shopping_list_id is given, so the column default (list 1)
    applies. `note` is the translation of "Added for recipe %s" with the recipe name
    (localization.translate). A None exclusion list excludes nothing.
    Basis: services/RecipesService.php#AddNotFulfilledProductsToShoppingList.
    """
    excluded = excluded_product_ids or []
    inserts = []
    for pos in resolved_positions:
        if not phpsem.php_loose_eq(pos.get("recipe_id"), recipe_id):
            continue
        if any(phpsem.php_loose_eq(pos.get("product_id"), e) for e in excluded):
            continue
        p = next((x for x in products if phpsem.php_loose_eq(x.get("id"), pos.get("product_id"))), None)
        factor = float(phpsem.php_to_number(p.get("qu_factor_purchase_to_stock"))) if p else 0.0
        missing = float(pos.get("missing_amount") or 0)
        on_list = float(pos.get("amount_on_shopping_list") or 0)
        if recipe is not None and _n(recipe.get("not_check_shoppinglist")) == 1:
            k = phpsem.php_ceil(missing / factor)
        else:
            k = phpsem.php_ceil((missing - on_list) / factor)
        if k > 0:
            inserts.append({"product_id": pos.get("product_id"), "amount": k, "note": note})
    return inserts


def plan_consume_recipe(recipe_id, resolved_positions):
    """RecipesService::ConsumeRecipe: (product_id, recipe_amount) to consume, in the order the app does.

    Every resolved position of the recipe (its nested recipes included, and positions whose stock
    check is disabled) with only_check_single_unit_in_stock = 0 is consumed with
    stock.plan_consume(type consume, not spoiled, recipe_id). There is no transaction: when one
    consume is refused, the ones before it stay done and the rest are not done.
    Basis: services/RecipesService.php#ConsumeRecipe.
    """
    return [(pos.get("product_id"), pos.get("recipe_amount")) for pos in resolved_positions
            if phpsem.php_loose_eq(pos.get("recipe_id"), recipe_id)
            and _n(pos.get("only_check_single_unit_in_stock")) == 0]


def week_recipe_name(day):
    """Name of a meal-plan week recipe: LTRIM(STRFTIME('%Y-%W', day), '0'); None when the day is unreadable.

    Basis: migrations/0073.sql.
    """
    w = sqltime.strftime_week(day)
    return w.lstrip("0") if w is not None else None


def rebuild_internal_recipes(day, recipes, meal_plan, nestings, next_autoincrement):
    """The triggers create_internal_recipe / remove_internal_recipe for a meal-plan entry of `day`.

    meal_plan must already hold the state after the insert or delete. Steps:
    1. delete the recipe(s) named `day` with type mealplan-day; add a recipe (id = smallest recipe
       id - 1, or next_autoincrement when there are no recipes, name = day, type mealplan-day);
    2. the same for the week recipe (name = week_recipe_name(day), type mealplan-week);
    3. the day recipe includes every recipe planned on `day` with the sum of its servings, the
       week recipe every recipe planned in the same %Y-%W week, grouped by recipe_id.
    Nestings of the deleted internal recipes are left in place. Raises ValueError when the week
    name is NULL (the NOT NULL name check aborts the meal-plan write).
    Returns (recipes, nestings, deleted_recipe_ids).
    Basis: migrations/0073.sql; migrations/0089.sql (remove_recipe_from_meal_plans).
    """
    recipes = [dict(r) for r in recipes]
    nestings = [dict(n) for n in nestings]
    deleted = []
    week = week_recipe_name(day)
    if week is None:
        raise ValueError("NOT NULL constraint failed: recipes.name")

    def replace(name, rtype):
        for r in [r for r in recipes if r.get("name") == name and r.get("type") == rtype]:
            deleted.append(r.get("id"))
            recipes.remove(r)
        ids = [_id(r.get("id")) for r in recipes]
        new_id = (min(ids) - 1) if ids else next_autoincrement
        new = {"id": new_id, "name": name, "description": None, "picture_file_name": None, "base_servings": 1,
               "desired_servings": 1, "not_check_shoppinglist": 0, "type": rtype}
        recipes.append(new)
        return new_id

    day_id = replace(day, "mealplan-day")
    week_id = replace(week, "mealplan-week")
    next_nest = max([_id(n.get("id")) for n in nestings] + [0]) + 1

    def add(recipe_id, rows):
        nonlocal next_nest
        sums = {}
        for m in rows:
            sums.setdefault(_id(m.get("recipe_id")), []).append(m.get("servings"))
        for rid in sorted(sums):
            nestings.append({"id": next_nest, "recipe_id": recipe_id, "includes_recipe_id": rid,
                             "servings": phpsem.sql_sum(sums[rid])})
            next_nest += 1

    add(day_id, [m for m in meal_plan if m.get("day") == day])
    wk = sqltime.strftime_week(day)
    add(week_id, [m for m in meal_plan if sqltime.strftime_week(m.get("day")) == wk])
    return recipes, nestings, deleted
