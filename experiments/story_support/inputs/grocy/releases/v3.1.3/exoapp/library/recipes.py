"""Recipes, recipe resolution and meal plan internal recipes of Grocy v3.1.3.

Mirrors services/RecipesService.php, the views recipes_nestings_resolved
(migrations/0093.sql), recipes_pos_resolved (0148), recipes_resolved (0095)
and the meal plan triggers create_internal_recipe / update_internal_recipe /
remove_internal_recipe (0139), remove_recipe_from_meal_plans (0089) and
prevent_*_nested_recipes (0093, 0107).
"""

from __future__ import annotations

import datetime as _dt

try:
    from .state import GrocyError, rows, insert, delete_where, by_id, num, truthy, loose_eq, php_empty, sql_round
    from . import stock, units, shopping
except ImportError:
    from state import GrocyError, rows, insert, delete_where, by_id, num, truthy, loose_eq, php_empty, sql_round
    import stock
    import units
    import shopping

NORMAL = "normal"
MEALPLAN_DAY = "mealplan-day"
MEALPLAN_WEEK = "mealplan-week"
MEALPLAN_SHADOW = "mealplan-shadow"


def _sid(v):
    return None if v is None else str(v)


# ---------------------------------------------------------------- resolution

def recipes_nestings_resolved(state, max_depth=100) -> list:
    """(recipe_id, includes_recipe_id, includes_servings) for every recipe and what it includes.

    Basis: migrations/0093.sql#recipes_nestings_resolved — each recipe
    includes itself with servings 1; when A includes B (servings s) and B
    resolves to X, A resolves to X with servings s (the servings of the
    direct nesting, not multiplied); duplicates are kept (UNION ALL).
    `max_depth` only guards against cycles, which the triggers prevent.
    """
    out = [{"recipe_id": r["id"], "includes_recipe_id": r["id"], "includes_servings": 1}
           for r in rows(state, "recipes")]
    frontier = list(out)
    depth = 0
    while frontier and depth < max_depth:
        nxt = []
        for r1 in frontier:
            for rn in rows(state, "recipes_nestings"):
                if _sid(rn.get("includes_recipe_id")) == _sid(r1["recipe_id"]):
                    nxt.append({"recipe_id": rn["recipe_id"], "includes_recipe_id": r1["includes_recipe_id"],
                                "includes_servings": rn.get("servings")})
        out.extend(nxt)
        frontier = nxt
        depth += 1
    return out


def nesting_creates_cycle(state, recipe_id, includes_recipe_id) -> bool:
    """True when nesting includes_recipe_id into recipe_id is refused (recipes_nestings.R2).

    Basis: migrations/0107.sql#prevent_infinite_nested_recipes_INS/_UPD —
    refused when recipes_nestings_resolved has (includes_recipe_id,
    recipe_id), i.e. the included recipe already includes the including one
    (or they are the same recipe).
    """
    return any(_sid(r["recipe_id"]) == _sid(includes_recipe_id) and _sid(r["includes_recipe_id"]) == _sid(recipe_id)
               for r in recipes_nestings_resolved(state))


def recipes_pos_resolved(state) -> list:
    """Every ingredient of every recipe (with nested recipes) with need, stock, list and cost figures.

    Basis: migrations/0148.sql#recipes_pos_resolved. For recipe r, resolved
    nesting rnr (included recipe c with base_servings bc) and ingredient rp
    of c with product p:
    scale = desired_servings / base_servings of r, × includes_servings / bc
    when c ≠ r; recipe_amount = rp.amount × scale; need = 0.00000001 when
    only_check_single_unit_in_stock, else recipe_amount; stock_amount =
    amount_aggregated of p (stock.stock_current, 0 when none);
    need_fulfilled = stock ≥ need; missing_amount = |stock − (1 or
    recipe_amount)| when stock − need < 0, else 0; amount_on_shopping_list =
    Σ shopping_list.amount of p × p.qu_factor_purchase_to_stock;
    need_fulfilled_with_shopping_list = stock + (list amount × factor, 0
    when r.not_check_shoppinglist) ≥ need; costs = scale' × rp.amount ×
    (oldest stock unit price of p or 0) × price_factor × (conversion factor
    rp.qu_id → stock unit when only_check, else 1), scale' using bc only
    when nested; calories likewise with p.calories and amount/base_servings.
    Ingredients with not_check_stock_fulfillment = 1 are always fulfilled
    and missing 0.
    """
    recipes = {_sid(r["id"]): r for r in rows(state, "recipes")}
    products = {_sid(p["id"]): p for p in rows(state, "products")}
    groups = {_sid(g["id"]): g for g in rows(state, "product_groups")}
    cur = {_sid(r["product_id"]): r for r in stock.stock_current(state)}
    resolved_qu = units.quantity_unit_conversions_resolved(state)
    on_list = {}
    for i in rows(state, "shopping_list"):
        if i.get("product_id") is not None:
            on_list[_sid(i["product_id"])] = on_list.get(_sid(i["product_id"]), 0.0) + num(i.get("amount"))
    out = []
    for rnr in recipes_nestings_resolved(state):
        r, c = recipes.get(_sid(rnr["recipe_id"])), recipes.get(_sid(rnr["includes_recipe_id"]))
        if r is None or c is None:
            continue
        nested = _sid(rnr["recipe_id"]) != _sid(rnr["includes_recipe_id"])
        base = num(r.get("desired_servings")) / num(r.get("base_servings")) if num(r.get("base_servings")) else None
        inc = num(rnr.get("includes_servings"))
        for rp in rows(state, "recipes_pos"):
            if _sid(rp.get("recipe_id")) != _sid(c["id"]):
                continue
            p = products.get(_sid(rp.get("product_id")))
            if p is None or base is None:
                continue
            amount = num(rp.get("amount"))
            scale = base * (inc / num(c.get("base_servings"))) if nested else base
            recipe_amount = amount * scale
            only_check = truthy(rp.get("only_check_single_unit_in_stock"))
            need = 0.00000001 if only_check else recipe_amount
            s = cur.get(_sid(p["id"]))
            stock_amount = num(s["amount_aggregated"]) if s else 0.0
            sl = on_list.get(_sid(p["id"]), 0.0)
            factor = num(p.get("qu_factor_purchase_to_stock"))
            check = not truthy(rp.get("not_check_stock_fulfillment"))
            cost_scale = base * (inc / (num(c.get("base_servings")) if nested else 1))
            price = stock.oldest_stock_unit_price(state, p["id"])
            matches = [m for m in resolved_qu if _sid(m["product_id"]) == _sid(p["id"])
                       and _sid(m["from_qu_id"]) == _sid(rp.get("qu_id"))
                       and _sid(m["to_qu_id"]) == _sid(p.get("qu_id_stock"))] or [None]
            for m in matches:
                qf = 1.0 if m is None or m["factor"] is None else float(m["factor"])
                unit_factor = qf if only_check else 1.0
                if check:
                    fulfilled = 1 if stock_amount >= need else 0
                    missing = abs(stock_amount - (1 if only_check else recipe_amount)) if stock_amount - need < 0 else 0
                    with_list = 1 if stock_amount + (0 if truthy(r.get("not_check_shoppinglist")) else sl) * factor >= need else 0
                else:
                    fulfilled, missing, with_list = 1, 0, 1
                pg = groups.get(_sid(p.get("product_group_id")))
                out.append({
                    "recipe_id": r["id"], "recipe_pos_id": rp["id"], "product_id": p["id"],
                    "recipe_amount": recipe_amount, "stock_amount": stock_amount,
                    "need_fulfilled": fulfilled, "missing_amount": missing,
                    "amount_on_shopping_list": sl * factor, "need_fulfilled_with_shopping_list": with_list,
                    "qu_id": rp.get("qu_id"),
                    "costs": cost_scale * amount * num(price) * num(rp.get("price_factor"), 1) * unit_factor,
                    "is_nested_recipe_pos": 1 if nested else 0, "ingredient_group": rp.get("ingredient_group"),
                    "product_group": pg.get("name") if pg else None, "id": rp["id"], "recipe_type": r.get("type"),
                    "child_recipe_id": rnr["includes_recipe_id"], "note": rp.get("note"),
                    "recipe_variable_amount": rp.get("variable_amount"),
                    "only_check_single_unit_in_stock": rp.get("only_check_single_unit_in_stock"),
                    "calories": (amount / num(r.get("base_servings"))) * (inc / (num(c.get("base_servings")) if nested else 1))
                                * num(p.get("calories")) * unit_factor,
                    "product_active": p.get("active"),
                })
    return out


def recipes_resolved(state) -> list:
    """Per recipe: need_fulfilled, need_fulfilled_with_shopping_list, missing_products_count, costs, calories.

    Basis: migrations/0095.sql#recipes_resolved — MIN of the flags (1
    without ingredients), count of ingredients not fulfilled, Σ costs and
    Σ calories (0 without ingredients).
    """
    pos = recipes_pos_resolved(state)
    out = []
    for r in rows(state, "recipes"):
        mine = [p for p in pos if _sid(p["recipe_id"]) == _sid(r["id"])]
        out.append({
            "id": 1, "recipe_id": r["id"],
            "need_fulfilled": min([p["need_fulfilled"] for p in mine], default=1),
            "need_fulfilled_with_shopping_list": min([p["need_fulfilled_with_shopping_list"] for p in mine], default=1),
            "missing_products_count": sum(1 for p in mine if p["need_fulfilled"] == 0),
            "costs": sum(p["costs"] for p in mine), "calories": sum(p["calories"] for p in mine),
        })
    return out


# ---------------------------------------------------------------- writes

def consume_recipe(state, recipe_id, *, user_id, today, now, config=None) -> str:
    """Consume a recipe's ingredients and produce its product (recipes.C4).

    Basis: services/RecipesService.php#ConsumeRecipe — one transaction id;
    each resolved ingredient with only_check_single_unit_in_stock = 0 is
    consumed (recipe_amount, not spoiled, recipe_id set, sub-product
    substitution and exact amount on); a failing consume stops the loop and
    earlier consumes stay (no DB transaction). With a product_id, desired
    servings of it are added as self-production priced at the recipe's
    resolved costs, with exact amount on.
    """
    if by_id(state, "recipes", recipe_id) is None:
        raise GrocyError("Recipe does not exist")
    transaction_id = stock.uniqid()
    for pos in [p for p in recipes_pos_resolved(state) if loose_eq(p["recipe_id"], recipe_id)]:
        if not truthy(pos["only_check_single_unit_in_stock"]):
            stock.consume_product(state, pos["product_id"], pos["recipe_amount"], False, stock.CONSUME, "default",
                                  recipe_id, None, transaction_id, True, True,
                                  user_id=user_id, today=today, now=now)
    recipe = by_id(state, "recipes", recipe_id)
    if not php_empty(recipe.get("product_id")):
        resolved = next(r for r in recipes_resolved(state) if loose_eq(r["recipe_id"], recipe_id))
        stock.add_product(state, recipe["product_id"], num(recipe.get("desired_servings")), None,
                          stock.SELF_PRODUCTION, today.strftime("%Y-%m-%d"), float(resolved["costs"]),
                          None, None, None, 0, True, user_id=user_id, today=today, now=now, config=config)
    return transaction_id


def add_not_fulfilled_products_to_shopping_list(state, recipe_id, excluded_product_ids=None, *,
                                                translate=None, now=None) -> None:
    """Put a recipe's missing ingredients on shopping list 1 (shopping_list.C7).

    Basis: services/RecipesService.php#AddNotFulfilledProductsToShoppingList;
    the note text is translated by `translate` (English when None, Q-5).
    """
    tr = translate or (lambda s: s)
    recipe = by_id(state, "recipes", recipe_id)
    excluded = excluded_product_ids or []
    for pos in recipes_pos_resolved(state):
        if not loose_eq(pos["recipe_id"], recipe_id) or any(loose_eq(pos["product_id"], e) for e in excluded):
            continue
        to_order = sql_round(pos["missing_amount"] - pos["amount_on_shopping_list"], 2)
        if truthy(recipe.get("not_check_shoppinglist")):
            to_order = sql_round(pos["missing_amount"], 2)
        if to_order > 0:
            note = tr("Added for recipe %s") % recipe.get("name")
            if not php_empty(pos.get("note")):
                note += "\n" + pos["note"]
            shopping.insert_item(state, {"product_id": pos["product_id"], "amount": to_order, "note": note}, now)


def copy_recipe(state, recipe_id, *, translate=None, now=None) -> int:
    """Copy a recipe with its ingredients and nestings (recipes.C3); return the new id.

    Basis: services/RecipesService.php#CopyRecipe. The app splices the new
    name into SQL between single quotes, so a name containing `'` fails;
    this raises then too.
    """
    src = by_id(state, "recipes", recipe_id)
    if src is None:
        raise GrocyError("Recipe does not exist")
    tr = translate or (lambda s: s)
    name = tr("Copy of %s") % src.get("name")
    if "'" in name:
        raise GrocyError("SQL error: unescaped quote in recipe name")
    new = insert(state, "recipes", {k: src.get(k) for k in ("description", "picture_file_name", "base_servings",
                                                             "desired_servings", "not_check_shoppinglist", "type",
                                                             "product_id")} | {"name": name}, now)
    for rp in [p for p in rows(state, "recipes_pos") if loose_eq(p.get("recipe_id"), recipe_id)]:
        insert(state, "recipes_pos", {k: rp.get(k) for k in ("product_id", "amount", "note", "qu_id",
                                                             "only_check_single_unit_in_stock", "ingredient_group",
                                                             "not_check_stock_fulfillment", "variable_amount",
                                                             "price_factor")} | {"recipe_id": new["id"]}, now)
    for rn in [n for n in rows(state, "recipes_nestings") if loose_eq(n.get("recipe_id"), recipe_id)]:
        insert(state, "recipes_nestings", {"recipe_id": new["id"], "includes_recipe_id": rn.get("includes_recipe_id"),
                                           "servings": rn.get("servings")}, now)
    return new["id"]


def delete_recipe(state, recipe_id) -> None:
    """Delete a recipe and the meal plan entries using it (recipes.C2).

    Basis: migrations/0089.sql#remove_recipe_from_meal_plans; each deleted
    meal plan entry fires remove_internal_recipe. Ingredients and nestings
    of the recipe are not deleted (no cascade in the code).
    """
    delete_where(state, "recipes", lambda r: loose_eq(r["id"], recipe_id))
    for mp in delete_where(state, "meal_plan", lambda m: m.get("recipe_id") is not None
                           and loose_eq(m["recipe_id"], recipe_id)):
        on_meal_plan_delete(state, mp)


# ---------------------------------------------------------------- meal plan triggers

def meal_plan_week_name(day) -> str:
    """Name of a meal plan week recipe: LTRIM(STRFTIME('%Y-%W', day), '0').

    Basis: migrations/0139.sql (%W = week of the year, Monday first, 00–53).
    """
    d = _dt.date.fromisoformat(str(day)[:10])
    return d.strftime("%Y-%W").lstrip("0")


def _week_key(day):
    return _dt.date.fromisoformat(str(day)[:10]).strftime("%Y-%W")


def _min_id_minus_one(state):
    ids = [int(r["id"]) for r in rows(state, "recipes")]
    return (min(ids) - 1) if ids else None


def _replace_internal(state, name, rtype):
    delete_where(state, "recipes", lambda r: str(r.get("name")) == name and r.get("type") == rtype)
    new_id = _min_id_minus_one(state)
    delete_where(state, "recipes", lambda r: new_id is not None and int(r["id"]) == new_id)  # INSERT OR REPLACE
    return insert(state, "recipes", {"id": new_id, "name": name, "type": rtype})


def _rebuild_day_and_week(state, day):
    day = str(day)
    week = meal_plan_week_name(day)
    _replace_internal(state, day, MEALPLAN_DAY)
    _replace_internal(state, week, MEALPLAN_WEEK)
    day_ids = [r["id"] for r in rows(state, "recipes") if str(r.get("name")) == day and r.get("type") == MEALPLAN_DAY]
    week_ids = [r["id"] for r in rows(state, "recipes") if str(r.get("name")) == week and r.get("type") == MEALPLAN_WEEK]
    # The trigger deletes nestings of the (new) internal recipes; the old ones' rows stay.
    delete_where(state, "recipes_nestings", lambda n: n.get("recipe_id") in day_ids + week_ids)
    plan = rows(state, "meal_plan")
    for rid_list, same in ((day_ids, lambda m: str(m.get("day")) == day),
                           (week_ids, lambda m: _week_key(m.get("day")) == _week_key(day))):
        target = rid_list[0] if rid_list else None
        servings, order = {}, []
        for m in plan:
            if same(m) and m.get("type") == "recipe" and m.get("recipe_id") is not None:
                k = _sid(m["recipe_id"])
                if k not in servings:
                    servings[k] = [m["recipe_id"], 0.0]
                    order.append(k)
                servings[k][1] += num(m.get("recipe_servings"))
        for k in order:
            insert(state, "recipes_nestings", {"recipe_id": target, "includes_recipe_id": servings[k][0],
                                               "servings": servings[k][1]})
        amounts, order = {}, []
        for m in plan:
            if same(m) and m.get("type") == "product" and m.get("product_id") is not None:
                k = (_sid(m["product_id"]), _sid(m.get("product_qu_id")))
                if k not in amounts:
                    amounts[k] = [m["product_id"], m.get("product_qu_id"), 0.0]
                    order.append(k)
                amounts[k][2] += num(m.get("product_amount"))
        for k in order:
            pos = insert(state, "recipes_pos", {"recipe_id": target, "product_id": amounts[k][0],
                                                "amount": amounts[k][2], "qu_id": amounts[k][1]})
            if pos.get("qu_id") is None:   # trigger recipes_pos_qu_id_default
                p = by_id(state, "products", pos["product_id"])
                pos["qu_id"] = p.get("qu_id_stock") if p else None


def _add_shadow(state, row):
    if row.get("type") == "recipe" and row.get("recipe_id") is not None:
        shadow = insert(state, "recipes", {"id": _min_id_minus_one(state), "name": "%s#%s" % (row["day"], row["id"]),
                                           "type": MEALPLAN_SHADOW})
        insert(state, "recipes_nestings", {"recipe_id": shadow["id"], "includes_recipe_id": row["recipe_id"],
                                           "servings": row.get("recipe_servings")})


def _normalize(row):
    for col in ("recipe_id", "product_id", "product_qu_id"):
        if row.get(col) in (None, ""):
            row[col] = None


def _update_logic(state, row):
    _rebuild_day_and_week(state, row["day"])
    name = "%s#%s" % (row["day"], row["id"])
    shadow_ids = [r["id"] for r in rows(state, "recipes") if r.get("type") == MEALPLAN_SHADOW and str(r.get("name")) == name]
    delete_where(state, "recipes_nestings", lambda n: n.get("recipe_id") in shadow_ids)
    delete_where(state, "recipes", lambda r: r.get("type") == MEALPLAN_SHADOW and str(r.get("name")) == name)
    _add_shadow(state, row)
    _normalize(row)


def on_meal_plan_insert(state, row) -> None:
    """Rebuild internal recipes after a meal plan entry was inserted (meal_plan.C2, C3).

    Basis: migrations/0139.sql#create_internal_recipe. Its "empty → NULL"
    UPDATEs fire update_internal_recipe once for each of recipe_id,
    product_id, product_qu_id that is NULL or empty (nested triggers fire;
    a trigger does not fire itself again).
    """
    _rebuild_day_and_week(state, row["day"])
    _add_shadow(state, row)
    for col in ("recipe_id", "product_id", "product_qu_id"):
        if row.get(col) in (None, ""):
            row[col] = None
            _update_logic(state, row)


def on_meal_plan_update(state, row) -> None:
    """Rebuild internal recipes after a meal plan entry was changed (meal_plan.C2, C3).

    Basis: migrations/0139.sql#update_internal_recipe (only the new day and
    week are rebuilt; the shadow recipe of the entry is replaced).
    """
    _update_logic(state, row)


def on_meal_plan_delete(state, old_row) -> None:
    """Rebuild internal recipes after a meal plan entry was deleted (meal_plan.C2).

    Basis: migrations/0139.sql#remove_internal_recipe — rebuilds the day and
    week of the entry and deletes shadow recipes whose `day#id` no longer
    names a `recipe` entry (their nestings stay).
    """
    _rebuild_day_and_week(state, old_row["day"])
    live = {"%s#%s" % (m.get("day"), m.get("id")) for m in rows(state, "meal_plan") if m.get("type") == "recipe"}
    delete_where(state, "recipes", lambda r: r.get("type") == MEALPLAN_SHADOW and str(r.get("name")) not in live)
