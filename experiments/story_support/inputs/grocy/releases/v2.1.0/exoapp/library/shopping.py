"""Shopping-list computations of Grocy v2.1.0 (commit e69346089472).

Rows are dicts keyed by the state schema's column names, values in their
stored form. Standard library only. Paths are relative to the app repository.
"""

import math


def _num(value, default=0.0):
    if value is None or value == '':
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _same_id(a, b):
    if a is None or b is None:
        return False
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


def missing_products_to_shopping_list(missing: list, products: list, shopping_list: list) -> list:
    """The writes of "Add products below min. stock" (shopping_list.C2).

    For each row of stock_missing_products (see stock.stock_missing_products)
    the wanted amount is ceil(amount_missing / qu_factor_purchase_to_stock),
    i.e. in purchase units. If the shopping list has a line for the product,
    the first one (lowest id) is raised to that amount when its amount is
    lower: ('update', line_id, amount). Otherwise a line is added:
    ('insert', product_id, amount). Notes are left as they are.
    basis: services/StockService.php#AddMissingProductsToShoppingList.
    """
    ops = []
    for m in missing:
        product = next((p for p in products if _same_id(p.get('id'), m.get('id'))), None)
        factor = _num(product.get('qu_factor_purchase_to_stock')) if product else 0.0
        amount = math.ceil(_num(m.get('amount_missing')) / factor)
        lines = sorted((l for l in shopping_list if _same_id(l.get('product_id'), m.get('id'))),
                       key=lambda l: _num(l.get('id')))
        if lines:
            if _num(lines[0].get('amount')) < amount:
                ops.append(('update', lines[0].get('id'), amount))
        else:
            ops.append(('insert', m.get('id'), amount))
    return ops


def recipe_missing_to_shopping_list(recipe, positions_resolved: list, products: list,
                                    excluded_product_ids, note: str) -> list:
    """The lines "Put missing products on shopping list" adds (shopping_list.C4).

    For each recipes_pos_resolved row of the recipe (nested positions
    included; see recipes.recipes_pos_resolved) whose product_id is not in
    excluded_product_ids (None excludes nothing):
    amount = ceil((missing_amount - amount_on_shopping_list) /
    qu_factor_purchase_to_stock), or ceil(missing_amount / factor) when the
    recipe's not_check_shoppinglist is 1. A line {'product_id', 'amount',
    'note'} is added when amount > 0; existing lines are never merged. note is
    the localized 'Added for recipe #1' with the recipe's name
    (text.localize). A recipe that does not exist (None) adds nothing.
    basis: services/RecipesService.php#AddNotFulfilledProductsToShoppingList.
    """
    if recipe is None:
        return []
    excluded = {str(x) for x in (excluded_product_ids or [])}
    lines = []
    for pos in positions_resolved:
        if not _same_id(pos.get('recipe_id'), recipe.get('id')):
            continue
        if str(pos.get('product_id')) in excluded:
            continue
        product = next((p for p in products if _same_id(p.get('id'), pos.get('product_id'))), None)
        factor = _num(product.get('qu_factor_purchase_to_stock')) if product else 0.0
        missing = _num(pos.get('missing_amount'))
        if _num(recipe.get('not_check_shoppinglist')) == 1:
            amount = math.ceil(missing / factor)
        else:
            amount = math.ceil((missing - _num(pos.get('amount_on_shopping_list'))) / factor)
        if amount > 0:
            lines.append({'product_id': pos.get('product_id'), 'amount': amount, 'note': note})
    return lines
