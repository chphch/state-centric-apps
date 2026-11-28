"""Recipe and meal plan logic of Grocy v4.2.0 that the state schema cannot express.

Rows are dicts with the column names of grocy.recipes, grocy.recipes_pos,
grocy.recipes_nestings, grocy.meal_plan and grocy.products, in stored form.
Standard library only.
"""

from datetime import date


def nestings_resolved(recipes, nestings, max_depth: int = 100):
    """Rows ``(recipe_id, includes_recipe_id, includes_servings)`` of the view
    ``recipes_nestings_resolved``: every recipe includes itself with
    servings 1, and a nesting R -> I adds (R, X, R->I servings) for every X
    that I resolves to.

    Basis: ``app/migrations/0093.sql#recipes_nestings_resolved`` (recursive
    ``UNION ALL`` over grocy.recipes_nestings). The SQL has no cycle guard
    (the nesting triggers prevent cycles); this raises ValueError past
    ``max_depth`` levels instead of looping.
    """
    rows = [(r["id"], r["id"], 1) for r in recipes]
    frontier = list(rows)
    depth = 0
    while frontier:
        depth += 1
        if depth > max_depth:
            raise ValueError("Recursive nested recipe detected")
        nxt = []
        for (rid, inc, _) in frontier:
            for n in nestings:
                if n["includes_recipe_id"] == rid:
                    nxt.append((n["recipe_id"], inc, n.get("servings") if n.get("servings") is not None else 1))
        rows.extend(nxt)
        frontier = nxt
    return rows


def nesting_refused(recipes, nestings, recipe_id, includes_recipe_id) -> bool:
    """True when adding or changing a nesting to (recipe_id, includes_recipe_id)
    is refused ("Recursive nested recipe detected").

    Basis: ``app/migrations/0107.sql#prevent_infinite_nested_recipes_INS``
    (refused when the resolved nestings contain (includes_recipe_id,
    recipe_id), which also covers a recipe including itself when it exists)
    and ``app/migrations/0093.sql#prevent_self_nested_recipes_INS`` (refused
    when recipe_id = includes_recipe_id and grocy.recipes_nestings already
    has a row). ``nestings`` is the table before the write.
    """
    for (rid, inc, _) in nestings_resolved(recipes, nestings):
        if rid == includes_recipe_id and inc == recipe_id:
            return True
    return recipe_id == includes_recipe_id and len(nestings) > 0


def meal_plan_week_name(day: str) -> str:
    """Name of the internal week recipe of a meal plan day:
    ``LTRIM(STRFTIME('%Y-%W', day), '0')`` (week number with Monday as first
    day, weeks before the first Monday are 00).

    Basis: ``app/migrations/0139.sql#create_internal_recipe``.
    """
    return date.fromisoformat(day[:10]).strftime("%Y-%W").lstrip("0")


def meal_plan_shadow_name(day: str, meal_plan_id: int) -> str:
    """Name ``<day>#<meal_plan.id>`` of the shadow recipe of a recipe entry.

    Basis: ``app/migrations/0139.sql#create_internal_recipe``;
    ``app/services/RecipesService.php#ConsumeRecipe`` (splits it on ``#``).
    """
    return "%s#%s" % (day, meal_plan_id)


def meal_plan_internal_recipes(meal_plan, day: str):
    """What the meal plan triggers write for ``day`` after an entry of that
    day is added, changed or deleted.

    Returns ``{'day_recipe': name, 'week_recipe': name,
    'day_nestings': [(recipe_id, servings)], 'week_nestings': [...],
    'day_positions': [(product_id, qu_id, amount)], 'week_positions': [...]}``:
    the day (week) recipe nests every recipe of recipe entries of the day
    (of entries whose ``%Y-%W`` equals the day's) with the summed
    ``recipe_servings`` per recipe, and has one ingredient per (product,
    unit) of product entries with the summed ``product_amount``. The trigger
    first deletes and re-adds both recipes (new ids below the smallest id)
    and deletes their old nestings.

    Basis: ``app/migrations/0139.sql#create_internal_recipe``,
    ``#update_internal_recipe``, ``#remove_internal_recipe``.
    """
    week = date.fromisoformat(day[:10]).strftime("%Y-%W")

    def collect(entries):
        nest = {}
        pos = {}
        for e in entries:
            if e.get("type") == "recipe" and e.get("recipe_id") is not None:
                nest[e["recipe_id"]] = nest.get(e["recipe_id"], 0) + (e.get("recipe_servings") or 0)
            if e.get("type") == "product" and e.get("product_id") is not None:
                k = (e["product_id"], e.get("product_qu_id"))
                pos[k] = pos.get(k, 0) + (e.get("product_amount") or 0)
        return [(k, v) for k, v in nest.items()], [(k[0], k[1], v) for k, v in pos.items()]

    day_entries = [e for e in meal_plan if e["day"] == day]
    week_entries = [e for e in meal_plan if date.fromisoformat(e["day"][:10]).strftime("%Y-%W") == week]
    dn, dp = collect(day_entries)
    wn, wp = collect(week_entries)
    return {"day_recipe": day, "week_recipe": meal_plan_week_name(day),
            "day_nestings": dn, "week_nestings": wn, "day_positions": dp, "week_positions": wp}


def recipe_positions_resolved(recipe_id, recipes, recipes_pos, nestings, products, stock_amounts,
                              shopping_amounts, current_prices, factor_for, substitutions=None):
    """Resolved ingredients of a recipe (its own and those of included
    recipes), as the view ``recipes_pos_resolved`` gives them.

    Arguments: ``recipes``, ``products`` map ids to rows; ``recipes_pos`` and
    ``nestings`` are lists; ``stock_amounts`` maps product id to
    ``stock_current.amount_aggregated``; ``shopping_amounts`` maps product id
    to the summed grocy.shopping_list amount; ``current_prices`` maps product
    id to its current price (next-use entry's price, else last price);
    ``factor_for(product_id, from_qu_id, to_qu_id)`` returns the cached
    factor or None; ``substitutions`` maps a parent product id to the product
    used instead when the parent has no stock (view
    ``products_current_substitutions``).

    Each row has ``recipe_id``, ``recipe_pos_id``, ``product_id``,
    ``recipe_amount``, ``stock_amount``, ``need_fulfilled``,
    ``missing_amount``, ``amount_on_shopping_list``,
    ``need_fulfilled_with_shopping_list``, ``qu_id``, ``costs``,
    ``calories``, ``is_nested_recipe_pos``, ``child_recipe_id``, ``note``,
    ``only_check_single_unit_in_stock``, ``product_id_effective``.

    Basis: ``app/migrations/0229.sql`` / ``0225.sql#recipes_pos_resolved``:
    amounts scale by desired/base servings of the recipe, and for included
    recipes also by nesting servings / the included recipe's base servings;
    a position with ``not_check_stock_fulfillment`` is always fulfilled; with
    ``only_check_single_unit_in_stock`` the needed amount is 0.00000001;
    ``not_check_shoppinglist`` ignores the shopping list.
    """
    substitutions = substitutions or {}
    r = recipes[recipe_id]
    out = []
    for (rid, inc, inc_serv) in nestings_resolved(list(recipes.values()), nestings):
        if rid != recipe_id or inc not in recipes:
            continue
        rnrr = recipes[inc]
        base = float(r.get("base_servings") or 0)
        desired = float(r.get("desired_servings") or 0)
        scale_r = desired / base
        nested = rid != inc
        nest_scale = (float(inc_serv) / float(rnrr.get("base_servings") or 0)) if nested else 1.0
        for rp in recipes_pos:
            if rp["recipe_id"] != inc or rp["product_id"] not in products:
                continue
            p = products[rp["product_id"]]
            amount = rp.get("amount") or 0
            recipe_amount = amount * scale_r * nest_scale
            stock = stock_amounts.get(rp["product_id"], 0) or 0
            on_list = shopping_amounts.get(rp["product_id"], 0) or 0
            if int(rp.get("not_check_stock_fulfillment") or 0) == 0:
                need = 0.00000001 if int(rp.get("only_check_single_unit_in_stock") or 0) == 1 else recipe_amount
                need_fulfilled = 1 if stock >= need else 0
                missing = abs(stock - recipe_amount) if stock - need < 0 else 0
                with_list = stock + (0 if int(r.get("not_check_shoppinglist") or 0) == 1 else on_list)
                fulfilled_with_list = 1 if round(with_list, 2) >= round(need, 2) else 0
            else:
                need_fulfilled, missing, fulfilled_with_list = 1, 0, 1
            effective = substitutions.get(rp["product_id"], rp["product_id"])
            p_eff = products.get(effective, p)
            from_qu = p["qu_id_stock"] if rp["product_id"] != p_eff["id"] else rp.get("qu_id")
            factor = factor_for(effective, from_qu, p_eff.get("qu_id_stock", p["qu_id_stock"]))
            factor = 1.0 if factor is None else factor
            price = current_prices.get(effective) or 0
            costs = scale_r * nest_scale * amount * price * float(rp.get("price_factor") or 0) * factor
            calories = amount / base * nest_scale * float(p_eff.get("calories") or 0) * factor
            out.append({
                "recipe_id": recipe_id, "recipe_pos_id": rp["id"], "product_id": rp["product_id"],
                "recipe_amount": recipe_amount, "stock_amount": stock, "need_fulfilled": need_fulfilled,
                "missing_amount": missing, "amount_on_shopping_list": on_list,
                "need_fulfilled_with_shopping_list": fulfilled_with_list, "qu_id": rp.get("qu_id"),
                "costs": costs, "calories": calories, "is_nested_recipe_pos": 1 if nested else 0,
                "child_recipe_id": inc, "note": rp.get("note"),
                "only_check_single_unit_in_stock": int(rp.get("only_check_single_unit_in_stock") or 0),
                "product_id_effective": effective,
            })
    return out


def recipe_resolved(recipe, positions):
    """The recipe's row of the view ``recipes_resolved``: ``need_fulfilled``
    and ``need_fulfilled_with_shopping_list`` (minimum over positions, 1 when
    none), ``costs`` (sum), ``costs_per_serving`` (costs / desired servings,
    / 1 when that is 0 or NULL), ``calories`` (sum).

    Basis: ``app/migrations/0181.sql#recipes_resolved``; used by
    ``app/services/RecipesService.php#ConsumeRecipe`` (refuses when
    ``need_fulfilled`` is 0; self-production price ``costs_per_serving``).
    """
    need = min([p["need_fulfilled"] for p in positions], default=1)
    need_sl = min([p["need_fulfilled_with_shopping_list"] for p in positions], default=1)
    costs = sum(p["costs"] for p in positions)
    desired = recipe.get("desired_servings") or 0
    return {"recipe_id": recipe["id"], "need_fulfilled": need, "need_fulfilled_with_shopping_list": need_sl,
            "costs": costs, "costs_per_serving": costs / (desired if desired else 1),
            "calories": sum(p["calories"] for p in positions)}
