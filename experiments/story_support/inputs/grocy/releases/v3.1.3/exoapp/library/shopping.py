"""Shopping list operations of Grocy v3.1.3.

Mirrors the shopping list part of services/StockService.php and the
shopping list triggers (migrations/0107.sql, 0117.sql).
"""

from __future__ import annotations

try:
    from .state import GrocyError, rows, insert, delete_where, find, by_id, num, loose_eq, sql_round, min_amount, cfg
    from . import stock, units
except ImportError:
    from state import GrocyError, rows, insert, delete_where, find, by_id, num, loose_eq, sql_round, min_amount, cfg
    import stock
    import units


def _list_exists(state, list_id) -> bool:
    """Basis: StockService.php#ShoppingListExists."""
    return by_id(state, "shopping_lists", list_id) is not None


def insert_item(state, row, now=None) -> dict:
    """Insert a shopping list item, filling qu_id with the product's stock unit when missing.

    Basis: migrations/0117.sql#shopping_list_qu_id_default (shopping_list.C2).
    """
    new = insert(state, "shopping_list", row, now)
    if new.get("qu_id") is None:
        p = by_id(state, "products", new.get("product_id"))
        new["qu_id"] = p.get("qu_id_stock") if p else None
    return new


def add_product_to_shopping_list(state, product_id, amount=1, qu_id=-1, note=None, list_id=1, *, now=None):
    """Add an amount of a product to a list (shopping_list.C3).

    Basis: services/StockService.php#AddProductToShoppingList — the list must
    exist and the product be active; qu_id −1 means the product's purchase
    unit; an existing item of the product in that list gets amount + A, the
    list id and the given note (also NULL); else a new item is inserted.
    """
    if not _list_exists(state, list_id):
        raise GrocyError("Shopping list does not exist")
    if not stock.product_exists(state, product_id):
        raise GrocyError("Product does not exist or is inactive")
    if loose_eq(qu_id, -1):
        qu_id = by_id(state, "products", product_id).get("qu_id_purchase")
    item = next((r for r in rows(state, "shopping_list") if loose_eq(r.get("product_id"), product_id)
                 and r.get("product_id") is not None and loose_eq(r.get("shopping_list_id"), list_id)), None)
    if item is not None:
        item.update({"amount": num(item.get("amount")) + num(amount), "shopping_list_id": list_id, "note": note})
    else:
        insert_item(state, {"product_id": product_id, "amount": amount, "qu_id": qu_id,
                            "shopping_list_id": list_id, "note": note}, now)


def remove_product_from_shopping_list(state, product_id, amount=1, list_id=1, *, decimals=4) -> None:
    """Lower (or delete) the first item of a product, in any list (shopping_list.C4).

    Basis: services/StockService.php#RemoveProductFromShoppingList — the
    list must exist; the first item with the product is lowered by the
    amount and deleted when the rest is below the minimum amount for the
    writer's stock_decimal_places_amounts (`decimals`).
    """
    if not _list_exists(state, list_id):
        raise GrocyError("Shopping list does not exist")
    item = next((r for r in rows(state, "shopping_list") if loose_eq(r.get("product_id"), product_id)
                 and r.get("product_id") is not None), None)
    if item is None:
        return
    new_amount = num(item.get("amount")) - num(amount)
    if new_amount < min_amount(decimals):
        delete_where(state, "shopping_list", lambda r: r is item)
    else:
        item["amount"] = new_amount


def add_missing_products_to_shopping_list(state, list_id=1, *, config=None, now=None) -> None:
    """Put products below their minimum stock amount on a list (shopping_list.C5).

    Basis: services/StockService.php#AddMissingProductsToShoppingList — for
    each missing product, amount = round(amount_missing, 2); an existing item
    of the product (any list) with a smaller amount gets that amount and is
    moved to the list; otherwise a new item is inserted.
    """
    if not _list_exists(state, list_id):
        raise GrocyError("Shopping list does not exist")
    count_opened = bool(cfg(config, "FEATURE_SETTING_STOCK_COUNT_OPENED_PRODUCTS_AGAINST_MINIMUM_STOCK_AMOUNT"))
    for m in stock.missing_products(state, count_opened):
        to_add = sql_round(num(m["amount_missing"]), 2)
        item = next((r for r in rows(state, "shopping_list") if loose_eq(r.get("product_id"), m["id"])
                     and r.get("product_id") is not None), None)
        if item is not None:
            if num(item.get("amount")) < to_add:
                item.update({"amount": to_add, "shopping_list_id": list_id})
        else:
            insert_item(state, {"product_id": m["id"], "amount": to_add, "shopping_list_id": list_id}, now)


def _add_once(state, product_rows, list_id, now):
    for r in product_rows:
        exists = any(loose_eq(i.get("product_id"), r["product_id"]) and i.get("product_id") is not None
                     for i in rows(state, "shopping_list"))
        if not exists:
            insert_item(state, {"product_id": r["product_id"], "amount": 1, "shopping_list_id": list_id}, now)


def add_overdue_products_to_shopping_list(state, list_id=1, *, today, now=None) -> None:
    """Put each overdue product without an item (any list) on the list with amount 1 (shopping_list.C5).

    Basis: services/StockService.php#AddOverdueProductsToShoppingList (GetDueProducts(-1)).
    """
    if not _list_exists(state, list_id):
        raise GrocyError("Shopping list does not exist")
    _add_once(state, stock.due_products(state, -1, today), list_id, now)


def add_expired_products_to_shopping_list(state, list_id=1, *, today, now=None) -> None:
    """Put each expired product without an item (any list) on the list with amount 1 (shopping_list.C5).

    Basis: services/StockService.php#AddExpiredProductsToShoppingList.
    """
    if not _list_exists(state, list_id):
        raise GrocyError("Shopping list does not exist")
    _add_once(state, stock.expired_products(state, today), list_id, now)


def clear_shopping_list(state, list_id=1) -> None:
    """Delete all items of a list (shopping_list.C6). Basis: StockService.php#ClearShoppingList."""
    if not _list_exists(state, list_id):
        raise GrocyError("Shopping list does not exist")
    delete_where(state, "shopping_list", lambda r: loose_eq(r.get("shopping_list_id"), list_id))


def delete_shopping_list(state, list_id) -> None:
    """Delete a list and its items (shopping_lists.C2).

    Basis: migrations/0107.sql#remove_items_from_deleted_shopping_list.
    """
    delete_where(state, "shopping_lists", lambda r: loose_eq(r["id"], list_id))
    delete_where(state, "shopping_list", lambda r: loose_eq(r.get("shopping_list_id"), list_id))


def _php_round0(x):
    # PHP round(): halves away from zero, returns float
    return float(int(abs(x) + 0.5)) * (1 if x >= 0 else -1)


def _fmt(x):
    # PHP string conversion of a float (e.g. 2.0 -> "2")
    return str(int(x)) if float(x).is_integer() else repr(float(x))


def shopping_list_printable_lines(state, list_id=1, *, print_quantity_name=True, print_notes=True) -> list:
    """Lines "<amount> <unit>  <product> (<note>)" for the thermal printer.

    Basis: services/StockService.php#GetShoppinglistInPrintableStrings: for a
    product item, amount = round(item amount × the resolved factor from the
    product's stock unit to the item's unit (1 when none)), unit = singular
    or plural (above 1) name of the item's unit when TPRINTER_PRINT_QUANTITY_NAME,
    note in brackets when TPRINTER_PRINT_NOTES; a note-only item prints
    round(amount) and the note; amounts are left-aligned to the longest.
    """
    if not _list_exists(state, list_id):
        raise GrocyError("Shopping list does not exist")
    resolved = units.quantity_unit_conversions_resolved(state)
    quantities, products = [], []
    for row in rows(state, "shopping_list"):
        if not loose_eq(row.get("shopping_list_id"), list_id):
            continue
        valid = row.get("product_id") not in (None, "")
        if valid:
            product = by_id(state, "products", row["product_id"])
            f = units.conversion_factor(state, product["id"], product.get("qu_id_stock"), row.get("qu_id"), resolved)
            amount = _php_round0(num(row.get("amount")) * (1.0 if f is None else f))
            note = " (%s)" % row["note"] if print_notes and row.get("note") not in (None, "") else ""
            qu = by_id(state, "quantity_units", row.get("qu_id")) or {}
            if print_quantity_name:
                name = qu.get("name_plural") if amount > 1 else qu.get("name")
                quantities.append("%s %s" % (_fmt(amount), name if name is not None else ""))
            else:
                quantities.append(_fmt(amount))
            products.append((product.get("name") or "") + note)
        else:
            quantities.append(_fmt(_php_round0(num(row.get("amount")))))
            products.append(row.get("note") or "")
    width = max([1] + [len(q) for q in quantities])
    return [q.ljust(width) + "  " + p for q, p in zip(quantities, products)]
