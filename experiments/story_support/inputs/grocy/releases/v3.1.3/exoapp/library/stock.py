"""Stock bookings and stock computations of Grocy v3.1.3.

Mirrors services/StockService.php and the stock views of the migrations
(stock_current 0108, stock_missing_products* 0150, products_resolved 0106,
products_view 0092, products_last_purchased / products_average_price /
products_oldest_stock_unit_price 0104, product_price_history 0109,
stock_average_product_shelf_life 0090, stock_splits 0156) and the stock
triggers (0095, 0155). `state` holds the stored tables (see state.py).
"""

from __future__ import annotations

import copy
import datetime as _dt

try:
    from .state import (GrocyError, rows, insert, delete_where, find, by_id, now_text, day_text,
                        add_days, num, truthy, loose_eq, php_bool, sql_round, text_min, text_max,
                        cfg, uniqid)
    from . import units, effects
except ImportError:  # loaded as plain modules from the library folder
    from state import (GrocyError, rows, insert, delete_where, find, by_id, now_text, day_text,
                       add_days, num, truthy, loose_eq, php_bool, sql_round, text_min, text_max,
                       cfg, uniqid)
    import units
    import effects

PURCHASE = "purchase"
CONSUME = "consume"
INVENTORY_CORRECTION = "inventory-correction"
PRODUCT_OPENED = "product-opened"
SELF_PRODUCTION = "self-production"
STOCK_EDIT_NEW = "stock-edit-new"
STOCK_EDIT_OLD = "stock-edit-old"
TRANSFER_FROM = "transfer_from"
TRANSFER_TO = "transfer_to"
NEVER = "2999-12-31"


# ---------------------------------------------------------------- lookups

def _sid(v):
    return None if v is None else str(v)


def product_exists(state, product_id) -> bool:
    """An active product with this id exists. Basis: StockService.php#ProductExists."""
    p = by_id(state, "products", product_id)
    return p is not None and truthy(p.get("active"))


def location_exists(state, location_id) -> bool:
    """Basis: StockService.php#LocationExists."""
    return by_id(state, "locations", location_id) is not None


def products_resolved(state) -> list:
    """(parent_product_id, sub_product_id) for every active product.

    Basis: migrations/0106.sql#products_resolved — a product without parent
    is its own parent.
    """
    out = []
    for p in rows(state, "products"):
        if not truthy(p.get("active")):
            continue
        parent = p["id"] if p.get("parent_product_id") is None else p["parent_product_id"]
        out.append((parent, p["id"]))
    return out


def _stock_of(state, product_id, open_only=False):
    return [s for s in rows(state, "stock") if _sid(s.get("product_id")) == _sid(product_id)
            and (not open_only or truthy(s.get("open")))]


# ---------------------------------------------------------------- current stock

def stock_current(state) -> list:
    """Current stock per product, as the view stock_current.

    Basis: migrations/0108.sql#stock_current. Part 1 groups by parent product
    (a product without parent is its own parent) over the stock of its active
    sub products joined with the resolved conversion from the sub product's
    stock unit to the parent's stock unit (rows multiply when several
    conversions match, as the LEFT JOIN does): amount = the parent's own
    stock, amount_aggregated = Σ amount × factor (1 without conversion),
    value = round(Σ price × amount of own stock, 2), best_before_date = MIN,
    amount_opened = own opened stock, amount_opened_aggregated = opened stock
    of all its subs × the factor of one joined row (SQLite takes a bare
    column from one row of the group; this takes the last), is_aggregated_amount
    = 1 when a joined row belongs to a product with a parent; kept when the
    joined Σ amount > 0. Part 2 adds each sub product on its own (no
    conversion). Fields: product_id, amount, amount_aggregated, value,
    best_before_date, amount_opened, amount_opened_aggregated,
    is_aggregated_amount, due_type.
    """
    products = {_sid(p["id"]): p for p in rows(state, "products")}
    pr = products_resolved(state)
    resolved = units.quantity_unit_conversions_resolved(state)
    stock = rows(state, "stock")
    out = []

    groups, order = {}, []
    for parent, sub in pr:
        pp, ps = products.get(_sid(parent)), products.get(_sid(sub))
        if pp is None or ps is None or not truthy(pp.get("active")) or not truthy(ps.get("active")):
            continue
        matches = [r for r in resolved if _sid(r["product_id"]) == _sid(sub)
                   and _sid(r["from_qu_id"]) == _sid(ps.get("qu_id_stock"))
                   and _sid(r["to_qu_id"]) == _sid(pp.get("qu_id_stock"))] or [None]
        for s in stock:
            if _sid(s.get("product_id")) != _sid(sub):
                continue
            for m in matches:
                key = _sid(parent)
                if key not in groups:
                    groups[key] = []
                    order.append(key)
                groups[key].append((s, ps, pp, m))

    def fac(m, default=1.0):
        return default if m is None or m.get("factor") is None else float(m["factor"])

    for key in order:
        joined = groups[key]
        if not sum(num(s.get("amount")) for s, _, _, _ in joined) > 0:
            continue
        pp = joined[0][2]
        own = _stock_of(state, key)
        subs = {_sid(sub) for parent, sub in pr if _sid(parent) == key}
        opened_subs = sum(num(s.get("amount")) for s in stock
                          if _sid(s.get("product_id")) in subs and truthy(s.get("open")))
        out.append({
            "product_id": pp["id"],
            "amount": sum(num(s.get("amount")) for s in own),
            "amount_aggregated": sum(num(s.get("amount")) * fac(m) for s, _, _, m in joined),
            "value": sql_round(sum(num(s.get("price")) * num(s.get("amount")) for s in own), 2) if own else 0,
            "best_before_date": text_min(s.get("best_before_date") for s, _, _, _ in joined),
            "amount_opened": sum(num(s.get("amount")) for s in own if truthy(s.get("open"))),
            "amount_opened_aggregated": opened_subs * fac(joined[-1][3], 1),
            "is_aggregated_amount": 1 if any(ps.get("parent_product_id") is not None for _, ps, _, _ in joined) else 0,
            "due_type": max(int(num(x[2].get("due_type"), 1)) for x in joined),
        })

    seen_sub = []
    for parent, sub in pr:
        if _sid(parent) == _sid(sub) or _sid(sub) in seen_sub:
            continue
        ps = products.get(_sid(sub))
        if ps is None or not truthy(ps.get("active")):
            continue
        own = _stock_of(state, sub)
        if not sum(num(s.get("amount")) for s in own) > 0:
            continue
        seen_sub.append(_sid(sub))
        amount = sum(num(s.get("amount")) for s in own)
        opened = sum(num(s.get("amount")) for s in own if truthy(s.get("open")))
        out.append({
            "product_id": ps["id"], "amount": amount, "amount_aggregated": amount,
            "value": sql_round(sum(num(s.get("price")) * num(s.get("amount")) for s in own), 2),
            "best_before_date": text_min(s.get("best_before_date") for s in own),
            "amount_opened": opened, "amount_opened_aggregated": opened,
            "is_aggregated_amount": 0, "due_type": int(num(ps.get("due_type"), 1)),
        })
    return out


def _stock_current_row(state, product_id, current=None):
    current = current if current is not None else stock_current(state)
    for r in current:
        if loose_eq(r["product_id"], product_id):
            return r
    return None


def missing_products(state, count_opened=True) -> list:
    """Products below their minimum stock amount (rows id, name, amount_missing, is_partly_in_stock).

    Basis: migrations/0150.sql#stock_missing_products (count_opened False) and
    #stock_missing_products_including_opened (count_opened True, opened
    amounts count as missing); chosen by config
    FEATURE_SETTING_STOCK_COUNT_OPENED_PRODUCTS_AGAINST_MINIMUM_STOCK_AMOUNT
    (StockService.php#GetMissingProducts). Three parts, de-duplicated:
    1. active top-level products without sub products and without
       cumulation whose stock is below min_stock_amount;
    2. active parents with cumulation: Σ of the subs' (and its own)
       min_stock_amount against Σ of their aggregated stock;
    3. for active parents without cumulation: each (active) sub product,
       including the parent itself, below its own minimum.
    """
    current = stock_current(state)
    cur = {_sid(r["product_id"]): r for r in current}
    products = rows(state, "products")
    pmap = {_sid(p["id"]): p for p in products}
    pr = products_resolved(state)
    has_subs = {_sid(p.get("parent_product_id")) for p in products if p.get("parent_product_id") is not None}
    out, seen = [], set()

    def avail(rs, agg=False):
        a = sum(num(r.get("amount_aggregated" if agg else "amount")) for r in rs if r)
        o = sum(num(r.get("amount_opened_aggregated" if agg else "amount_opened")) for r in rs if r)
        return a - o if count_opened else a

    def add(pid, name, missing, partly):
        key = (_sid(pid), name, missing, partly)
        if key not in seen:
            seen.add(key)
            out.append({"id": pid, "name": name, "amount_missing": missing, "is_partly_in_stock": partly})

    for p in products:
        if (num(p.get("min_stock_amount")) != 0 and _is0(p.get("cumulate_min_stock_amount_of_sub_products"))
                and _sid(p["id"]) not in has_subs and p.get("parent_product_id") is None
                and truthy(p.get("active"))):
            s = cur.get(_sid(p["id"]))
            have = avail([s])
            if have < num(p.get("min_stock_amount")):
                add(p["id"], p.get("name"), num(p.get("min_stock_amount")) - have,
                    1 if (num(s.get("amount")) if s else 0) > 0 else 0)

    for p in products:
        if not (_is1(p.get("cumulate_min_stock_amount_of_sub_products")) and truthy(p.get("active"))):
            continue
        subs = [pmap.get(_sid(sub)) for parent, sub in pr if _sid(parent) == _sid(p["id"])]
        subs = [sp for sp in subs if sp is not None and num(sp.get("min_stock_amount")) != 0]
        if not subs:
            continue
        srows = [cur.get(_sid(sp["id"])) for sp in subs]
        need = sum(num(sp.get("min_stock_amount")) for sp in subs)
        have = avail(srows, agg=True)
        if have < need:
            add(p["id"], p.get("name"), need - have,
                1 if sum(num(r.get("amount")) for r in srows if r) > 0 else 0)

    for p in products:
        if not (_is0(p.get("cumulate_min_stock_amount_of_sub_products")) and truthy(p.get("active"))):
            continue
        for parent, sub in pr:
            if _sid(parent) != _sid(p["id"]):
                continue
            sp = pmap.get(_sid(sub))
            if sp is None or num(sp.get("min_stock_amount")) == 0:
                continue
            s = cur.get(_sid(sp["id"]))
            have = avail([s])
            if have < num(sp.get("min_stock_amount")):
                add(sp["id"], sp.get("name"), num(sp.get("min_stock_amount")) - have,
                    1 if (num(s.get("amount")) if s else 0) > 0 else 0)
    return out


def _is0(v):
    return v is not None and v != "" and num(v) == 0


def _is1(v):
    return v is not None and v != "" and num(v) == 1


def current_stock(state, include_missing=False, *, config=None) -> list:
    """Current stock rows with their product row attached (`product`).

    Basis: StockService.php#GetCurrentStock. With include_missing, rows
    without due date are dropped and missing products not in stock are
    added as (id, 0, 0, 0, 0, NULL, 0, 0, 0) in the column order of
    stock_current, as the SQL UNION does.
    """
    current = stock_current(state)
    if include_missing:
        count_opened = bool(cfg(config, "FEATURE_SETTING_STOCK_COUNT_OPENED_PRODUCTS_AGAINST_MINIMUM_STOCK_AMOUNT"))
        ids = {_sid(r["product_id"]) for r in current}
        result = [dict(r) for r in current if r["best_before_date"] is not None]
        for m in missing_products(state, count_opened):
            if _sid(m["id"]) not in ids:
                result.append({"product_id": m["id"], "amount": 0, "amount_aggregated": 0, "value": 0,
                               "best_before_date": 0, "amount_opened": None,
                               "amount_opened_aggregated": 0, "is_aggregated_amount": 0, "due_type": 0})
        current = result
    else:
        current = [dict(r) for r in current]
    for r in current:
        r["product"] = by_id(state, "products", r["product_id"])
    return current


def _date_lt(value, limit):
    # PHP 8 string comparison; NULL compares as ''.
    return ("" if value is None else str(value)) < limit


def due_products(state, days, today, exclude_overdue=False) -> list:
    """Stock rows due within `days` days (overdue ones too unless excluded).

    Basis: StockService.php#GetDueProducts — best_before_date < (today + days)
    " 23:59:59"; with exclude_overdue also > (today − 1) " 23:59:59".
    days = -1 gives the overdue products.
    """
    cur = current_stock(state)
    limit = (today + _dt.timedelta(days=int(days))).strftime("%Y-%m-%d") + " 23:59:59"
    res = [r for r in cur if _date_lt(r["best_before_date"], limit)]
    if exclude_overdue:
        low = (today - _dt.timedelta(days=1)).strftime("%Y-%m-%d") + " 23:59:59"
        res = [r for r in res if not _date_lt(r["best_before_date"], low) and str(r["best_before_date"]) != low]
    return res


def expired_products(state, today) -> list:
    """Overdue stock rows of products with due_type 2. Basis: StockService.php#GetExpiredProducts."""
    low = (today - _dt.timedelta(days=1)).strftime("%Y-%m-%d") + " 23:59:59"
    return [r for r in current_stock(state) if _date_lt(r["best_before_date"], low)
            and loose_eq(r.get("due_type"), 2)]


# ---------------------------------------------------------------- entries

def stock_entries_in_use_order(state, product_id, exclude_opened=False, include_sub_products=False,
                               location_id=None) -> list:
    """Stock rows of a product in the order the app uses them.

    Basis: StockService.php#GetProductStockEntries / #GetProductStockEntriesForLocation:
    the product's rows (with include_sub_products also those of its active
    sub products), unopened only with exclude_opened, ordered by open
    descending, then best_before_date, then purchased_date ascending (NULL
    first); with location_id only the rows at that location. Returns the
    row dicts of `state` themselves.
    """
    ids = {_sid(product_id)}
    if include_sub_products:
        ids |= {_sid(sub) for parent, sub in products_resolved(state) if _sid(parent) == _sid(product_id)}
    entries = [s for s in rows(state, "stock") if _sid(s.get("product_id")) in ids
               and (not exclude_opened or not truthy(s.get("open")))]
    entries.sort(key=lambda s: (-int(num(s.get("open"))),
                                "" if s.get("best_before_date") is None else str(s["best_before_date"]),
                                "" if s.get("purchased_date") is None else str(s["purchased_date"])))
    if location_id is not None:
        entries = [s for s in entries if loose_eq(s.get("location_id"), location_id)]
    return entries


def default_best_before_date(product, location, today, freezing_enabled) -> str:
    """Due date of a purchase that gave none.

    Basis: StockService.php#AddProduct lines 144–179: into a freezer (with
    FEATURE_FLAG_STOCK_PRODUCT_FREEZING) and after_freezing ≥ −1: −1 → never
    (2999-12-31), else today + after_freezing; otherwise
    default_best_before_days −1 → never, > 0 → today + n, else today.
    """
    if (freezing_enabled and location is not None and int(num(location.get("is_freezer"))) == 1
            and int(num(product.get("default_best_before_days_after_freezing"))) >= -1):
        n = int(num(product.get("default_best_before_days_after_freezing")))
        return NEVER if n == -1 else add_days(today, n)
    n = int(num(product.get("default_best_before_days")))
    if n == -1:
        return NEVER
    if n > 0:
        return add_days(today, n)
    return day_text(today)


def _log(state, row, now):
    if row.get("location_id") is None:
        p = by_id(state, "products", row.get("product_id"))
        row["location_id"] = p.get("location_id") if p else None   # trigger 0095
    return insert(state, "stock_log", row, now)


def _new_stock(state, row, now):
    if row.get("location_id") is None:
        p = by_id(state, "products", row.get("product_id"))
        row["location_id"] = p.get("location_id") if p else None   # trigger 0095
    return insert(state, "stock", row, now)


def _label(state, config, product, product_id, stock_id, best_before_date, run_webhook):
    if cfg(config, "FEATURE_FLAG_LABEL_PRINTER") and cfg(config, "LABEL_PRINTER_RUN_SERVER"):
        data = effects.label_webhook_data(
            product.get("name"), product_id, stock_id,
            best_before_date if cfg(config, "FEATURE_FLAG_STOCK_BEST_BEFORE_DATE_TRACKING") else None,
            params=cfg(config, "LABEL_PRINTER_PARAMS") or {})
        (run_webhook or effects.run_webhook)(cfg(config, "LABEL_PRINTER_WEBHOOK"), data,
                                             bool(cfg(config, "LABEL_PRINTER_HOOK_JSON")))


# ---------------------------------------------------------------- bookings

def add_product(state, product_id, amount, best_before_date, transaction_type, purchased_date, price,
                location_id=None, shopping_location_id=None, transaction_id=None, stock_label_type=0,
                add_exact_amount=False, *, user_id, today, now, config=None, run_webhook=None) -> str:
    """Book a purchase, inventory-correction addition or self-production; return the transaction id.

    Basis: services/StockService.php#AddProduct (see stock_log.C1).
    """
    if not product_exists(state, product_id):
        raise GrocyError("Product does not exist or is inactive")
    details = product_details(state, product_id)
    product = details["product"]
    amount = float(amount)
    if truthy(product.get("enable_tare_weight_handling")):
        tare, stock_amount = num(product.get("tare_weight")), num(details["stock_amount"])
        if add_exact_amount:
            amount = stock_amount + tare + amount
        if amount <= tare + stock_amount:
            raise GrocyError("The amount cannot be lower or equal than the defined tare weight + current stock amount")
        amount = amount - stock_amount - tare
    if best_before_date is None or best_before_date == "":
        location = None
        if location_id is not None:
            if not location_exists(state, location_id):
                raise GrocyError("Location does not exist")
            location = by_id(state, "locations", location_id)
        best_before_date = default_best_before_date(
            product, location, today, bool(cfg(config, "FEATURE_FLAG_STOCK_PRODUCT_FREEZING")))
    if transaction_type not in (PURCHASE, INVENTORY_CORRECTION, SELF_PRODUCTION):
        raise GrocyError("Transaction type %s is not valid (StockService.AddProduct)" % transaction_type)
    if transaction_id is None:
        transaction_id = uniqid()

    def book(stock_id, booked):
        _log(state, {"product_id": product_id, "amount": booked, "best_before_date": best_before_date,
                     "purchased_date": purchased_date, "stock_id": stock_id,
                     "transaction_type": transaction_type, "price": price, "location_id": location_id,
                     "transaction_id": transaction_id, "shopping_location_id": shopping_location_id,
                     "user_id": user_id}, now)
        _new_stock(state, {"product_id": product_id, "amount": booked, "best_before_date": best_before_date,
                           "purchased_date": purchased_date, "stock_id": stock_id, "price": price,
                           "location_id": location_id, "shopping_location_id": shopping_location_id}, now)
        _label(state, config, product, product_id, stock_id, best_before_date, run_webhook)

    if int(num(stock_label_type)) == 2:
        i = 1
        while i <= amount:
            book(uniqid("x"), 1)
            i += 1
    else:
        book(uniqid(), amount)
    compact_stock_entries(state, product_id)
    return transaction_id


def consume_product(state, product_id, amount, spoiled, transaction_type, specific_stock_entry_id="default",
                    recipe_id=None, location_id=None, transaction_id=None,
                    allow_subproduct_substitution=False, consume_exact_amount=False, *,
                    user_id, today, now) -> str:
    """Book a consume or inventory-correction removal; return the transaction id.

    Basis: services/StockService.php#ConsumeProduct (see stock_log.C2).
    """
    if not product_exists(state, product_id):
        raise GrocyError("Product does not exist or is inactive")
    if location_id is not None and not location_exists(state, location_id):
        raise GrocyError("Location does not exist")
    details = product_details(state, product_id)
    product = details["product"]
    amount = float(amount)
    if truthy(product.get("enable_tare_weight_handling")):
        tare, stock_amount = num(product.get("tare_weight")), num(details["stock_amount"])
        if consume_exact_amount:
            amount = stock_amount + tare - amount
        if amount < tare:
            raise GrocyError("The amount cannot be lower than the defined tare weight")
        amount = abs(amount - stock_amount - tare)
    if transaction_type not in (CONSUME, INVENTORY_CORRECTION):
        raise GrocyError("Transaction type %s is not valid (StockService.ConsumeProduct)" % transaction_type)
    entries = stock_entries_in_use_order(state, product_id, False, bool(allow_subproduct_substitution),
                                         location_id)
    if specific_stock_entry_id != "default":
        entries = [e for e in entries if loose_eq(e.get("stock_id"), specific_stock_entry_id)]
    if amount > num(product_details(state, product_id)["stock_amount_aggregated"]):
        raise GrocyError("Amount to be consumed cannot be > current stock amount "
                         "(if supplied, at the desired location)")
    if transaction_id is None:
        transaction_id = uniqid()
    resolved = units.quantity_unit_conversions_resolved(state) if allow_subproduct_substitution else None
    for entry in list(entries):
        if amount == 0:
            break
        if allow_subproduct_substitution and not loose_eq(entry.get("product_id"), product_id):
            sub = by_id(state, "products", entry["product_id"])
            f = units.conversion_factor(state, entry["product_id"], product.get("qu_id_stock"),
                                        sub.get("qu_id_stock"), resolved)
            if f is not None:
                amount = amount * f
        entry_amount = num(entry.get("amount"))
        base = {"product_id": entry["product_id"], "best_before_date": entry.get("best_before_date"),
                "purchased_date": entry.get("purchased_date"), "used_date": day_text(today),
                "spoiled": 1 if php_bool(spoiled) else 0, "stock_id": entry.get("stock_id"),
                "transaction_type": transaction_type, "price": entry.get("price"),
                "opened_date": entry.get("opened_date"), "recipe_id": recipe_id,
                "transaction_id": transaction_id, "user_id": user_id, "location_id": entry.get("location_id")}
        if amount >= entry_amount:
            _log(state, dict(base, amount=entry_amount * -1), now)
            delete_where(state, "stock", lambda s, e=entry: s is e)
            amount -= entry_amount
        else:
            _log(state, dict(base, amount=amount * -1), now)
            entry["amount"] = entry_amount - amount
            amount = 0
    compact_stock_entries(state, product_id)
    return transaction_id


def open_product(state, product_id, amount, specific_stock_entry_id="default", transaction_id=None,
                 allow_subproduct_substitution=False, *, user_id, today, now) -> str:
    """Mark an amount of a product opened; return the transaction id.

    Basis: services/StockService.php#OpenProduct (see stock_log.C3). No compaction.
    """
    if not product_exists(state, product_id):
        raise GrocyError("Product does not exist or is inactive")
    details = product_details(state, product_id)
    unopened = num(details["stock_amount_aggregated"]) - num(details["stock_amount_opened_aggregated"])
    entries = stock_entries_in_use_order(state, product_id, True, bool(allow_subproduct_substitution))
    product = by_id(state, "products", product_id)
    if truthy(product.get("enable_tare_weight_handling")):
        raise GrocyError("Opening tare weight handling enabled products is not supported")
    amount = float(amount)
    if amount > unopened:
        raise GrocyError("Amount to be opened cannot be > current unopened stock amount")
    if specific_stock_entry_id != "default":
        entries = [e for e in entries if loose_eq(e.get("stock_id"), specific_stock_entry_id)]
    if transaction_id is None:
        transaction_id = uniqid()
    resolved = units.quantity_unit_conversions_resolved(state) if allow_subproduct_substitution else None
    today_text = day_text(today)
    for entry in list(entries):
        if amount == 0:
            break
        new_bbd = entry.get("best_before_date")
        after_open = int(num(product.get("default_best_before_days_after_open")))
        if after_open > 0:
            new_bbd = add_days(today, after_open)
            if entry.get("best_before_date") is None or new_bbd > str(entry["best_before_date"]):
                new_bbd = entry.get("best_before_date")
        if allow_subproduct_substitution and not loose_eq(entry.get("product_id"), product_id):
            sub = by_id(state, "products", entry["product_id"])
            f = units.conversion_factor(state, entry["product_id"], product.get("qu_id_stock"),
                                        sub.get("qu_id_stock"), resolved)
            if f is not None:
                amount = amount * f
        entry_amount = num(entry.get("amount"))
        base = {"product_id": entry["product_id"], "best_before_date": entry.get("best_before_date"),
                "purchased_date": entry.get("purchased_date"), "stock_id": entry.get("stock_id"),
                "location_id": entry.get("location_id"), "shopping_location_id": entry.get("shopping_location_id"),
                "transaction_type": PRODUCT_OPENED, "price": entry.get("price"), "opened_date": today_text,
                "transaction_id": transaction_id, "user_id": user_id}
        if amount >= entry_amount:
            _log(state, dict(base, amount=entry_amount), now)
            entry.update({"open": 1, "opened_date": today_text, "best_before_date": new_bbd})
            amount -= entry_amount
        else:
            _new_stock(state, {"product_id": entry["product_id"], "amount": entry_amount - amount,
                               "best_before_date": entry.get("best_before_date"),
                               "purchased_date": entry.get("purchased_date"),
                               "location_id": entry.get("location_id"),
                               "shopping_location_id": entry.get("shopping_location_id"),
                               "stock_id": entry.get("stock_id"), "price": entry.get("price")}, now)
            _log(state, dict(base, amount=amount), now)
            entry.update({"amount": amount, "open": 1, "opened_date": today_text, "best_before_date": new_bbd})
            amount = 0
    return transaction_id


def transfer_product(state, product_id, amount, location_id_from, location_id_to,
                     specific_stock_entry_id="default", transaction_id=None, *,
                     user_id, today, now, config=None) -> str:
    """Move an amount of a product between locations; return the transaction id.

    Basis: services/StockService.php#TransferProduct (see stock_log.C4). No compaction.
    """
    if not product_exists(state, product_id):
        raise GrocyError("Product does not exist or is inactive")
    if not location_exists(state, location_id_from):
        raise GrocyError("Source location does not exist")
    if not location_exists(state, location_id_to):
        raise GrocyError("Destination location does not exist")
    product = product_details(state, product_id)["product"]
    if truthy(product.get("enable_tare_weight_handling")):
        raise GrocyError("Transferring tare weight enabled products is not yet possible")
    amount = float(amount)
    at_from = sum(num(s.get("amount")) for s in rows(state, "stock")
                  if loose_eq(s.get("product_id"), product_id) and loose_eq(s.get("location_id"), location_id_from))
    entries = stock_entries_in_use_order(state, product_id, location_id=location_id_from)
    if amount > at_from:
        raise GrocyError("Amount to be transferred cannot be > current stock amount at the source location")
    if specific_stock_entry_id != "default":
        entries = [e for e in entries if loose_eq(e.get("stock_id"), specific_stock_entry_id)]
    if transaction_id is None:
        transaction_id = uniqid()
    for entry in list(entries):
        if amount == 0:
            break
        new_bbd = entry.get("best_before_date")
        if cfg(config, "FEATURE_FLAG_STOCK_PRODUCT_FREEZING"):
            lf, lt = by_id(state, "locations", location_id_from), by_id(state, "locations", location_id_to)
            after_freezing = int(num(product.get("default_best_before_days_after_freezing")))
            after_thawing = int(num(product.get("default_best_before_days_after_thawing")))
            if int(num(lf.get("is_freezer"))) == 0 and int(num(lt.get("is_freezer"))) == 1 and after_freezing >= -1:
                new_bbd = NEVER if after_freezing == -1 else add_days(today, after_freezing)
            if int(num(lf.get("is_freezer"))) == 1 and int(num(lt.get("is_freezer"))) == 0 and after_thawing > 0:
                new_bbd = add_days(today, after_thawing)
        correlation_id = uniqid()
        entry_amount = num(entry.get("amount"))
        moved = entry_amount if amount >= entry_amount else amount
        base = {"product_id": entry["product_id"], "purchased_date": entry.get("purchased_date"),
                "stock_id": entry.get("stock_id"), "price": entry.get("price"),
                "opened_date": entry.get("opened_date"), "shopping_location_id": entry.get("shopping_location_id"),
                "correlation_id": correlation_id, "transaction_id": transaction_id, "user_id": user_id}
        _log(state, dict(base, amount=moved * -1, best_before_date=entry.get("best_before_date"),
                         transaction_type=TRANSFER_FROM, location_id=entry.get("location_id")), now)
        _log(state, dict(base, amount=moved, best_before_date=new_bbd, transaction_type=TRANSFER_TO,
                         location_id=location_id_to), now)
        if amount >= entry_amount:
            entry.update({"location_id": location_id_to, "best_before_date": new_bbd})
            amount -= entry_amount
        else:
            entry["amount"] = entry_amount - amount
            _new_stock(state, {"product_id": entry["product_id"], "amount": amount, "best_before_date": new_bbd,
                               "purchased_date": entry.get("purchased_date"), "stock_id": entry.get("stock_id"),
                               "price": entry.get("price"), "location_id": location_id_to,
                               "shopping_location_id": entry.get("shopping_location_id"),
                               "open": entry.get("open"), "opened_date": entry.get("opened_date")}, now)
            amount = 0
    return transaction_id


def inventory_product(state, product_id, new_amount, best_before_date, location_id=None, price=None,
                      shopping_location_id=None, purchased_date=None, *, user_id, today, now,
                      config=None, run_webhook=None):
    """Set the stock amount of a product by an inventory correction; return the transaction id.

    Basis: services/StockService.php#InventoryProduct (see stock_log.C5).
    """
    if not product_exists(state, product_id):
        raise GrocyError("Product does not exist or is inactive")
    details = product_details(state, product_id)
    if price is None:
        price = details["last_price"]
    if shopping_location_id is None:
        shopping_location_id = details["last_shopping_location_id"]
    if purchased_date is None or purchased_date == "":
        purchased_date = day_text(today)
    product = details["product"]
    tare_handling = truthy(product.get("enable_tare_weight_handling"))
    container = num(product.get("tare_weight")) if tare_handling else 0
    stock_amount = num(details["stock_amount"])
    new_amount = float(new_amount)
    if new_amount == stock_amount + container:
        raise GrocyError("The new amount cannot equal the current stock amount")
    if new_amount > stock_amount + container:
        booking = new_amount if tare_handling else new_amount - stock_amount
        return add_product(state, product_id, booking, best_before_date, INVENTORY_CORRECTION, purchased_date,
                           price, location_id, shopping_location_id, user_id=user_id, today=today, now=now,
                           config=config, run_webhook=run_webhook)
    booking = new_amount if tare_handling else stock_amount - new_amount
    return consume_product(state, product_id, booking, False, INVENTORY_CORRECTION,
                           user_id=user_id, today=today, now=now)


def edit_stock_entry(state, stock_row_id, amount, best_before_date, location_id, shopping_location_id, price,
                     open, purchased_date, *, user_id, today, now) -> str:
    """Edit one stock entry, journaling old and new values; return the transaction id.

    Basis: services/StockService.php#EditStockEntry (see stock_log.C6).
    """
    row = by_id(state, "stock", stock_row_id)
    if row is None:
        raise GrocyError("Stock does not exist")
    correlation_id, transaction_id = uniqid(), uniqid()
    _log(state, {"product_id": row["product_id"], "amount": row.get("amount"),
                 "best_before_date": row.get("best_before_date"), "purchased_date": row.get("purchased_date"),
                 "stock_id": row.get("stock_id"), "transaction_type": STOCK_EDIT_OLD, "price": row.get("price"),
                 "opened_date": row.get("opened_date"), "location_id": row.get("location_id"),
                 "shopping_location_id": row.get("shopping_location_id"), "correlation_id": correlation_id,
                 "transaction_id": transaction_id, "stock_row_id": row["id"], "user_id": user_id}, now)
    opened_date = row.get("opened_date")
    if php_bool(open) and opened_date is None:
        opened_date = day_text(today)
    elif not php_bool(open):
        opened_date = None
    row.update({"amount": float(amount), "price": price, "best_before_date": best_before_date,
                "location_id": location_id, "shopping_location_id": shopping_location_id,
                "opened_date": opened_date, "open": 1 if php_bool(open) else 0, "purchased_date": purchased_date})
    _log(state, {"product_id": row["product_id"], "amount": float(amount), "best_before_date": best_before_date,
                 "purchased_date": row.get("purchased_date"), "stock_id": row.get("stock_id"),
                 "transaction_type": STOCK_EDIT_NEW, "price": price, "opened_date": row.get("opened_date"),
                 "location_id": location_id, "shopping_location_id": shopping_location_id,
                 "correlation_id": correlation_id, "transaction_id": transaction_id, "stock_row_id": row["id"],
                 "user_id": user_id}, now)
    compact_stock_entries(state, row["product_id"])
    return transaction_id


def undo_booking(state, booking_id, skip_correlated_bookings=False, *, now) -> None:
    """Undo one stock booking (and its correlated bookings).

    Basis: services/StockService.php#UndoBooking (see stock_log.C7, R7). The
    "later booking" check is the app's SQL `stock_id = S AND id != B AND
    (correlation_id IS NOT NULL OR correlation_id != C) AND id > B AND
    undone = 0`, which matches later rows whose correlation_id is not NULL.
    """
    log = next((r for r in rows(state, "stock_log") if loose_eq(r["id"], booking_id)
                and not truthy(r.get("undone"))), None)
    if log is None:
        raise GrocyError("Booking does not exist or was already undone")
    if not skip_correlated_bookings and log.get("correlation_id") not in (None, ""):
        correlated = sorted((r for r in rows(state, "stock_log") if not truthy(r.get("undone"))
                             and loose_eq(r.get("correlation_id"), log["correlation_id"])),
                            key=lambda r: -int(r["id"]))
        for r in correlated:
            undo_booking(state, r["id"], True, now=now)
        return
    later = [r for r in rows(state, "stock_log") if loose_eq(r.get("stock_id"), log.get("stock_id"))
             and int(r["id"]) > int(log["id"]) and r.get("correlation_id") is not None
             and not truthy(r.get("undone"))]
    if later:
        raise GrocyError("Booking has subsequent dependent bookings, undo not possible")

    def mark():
        log.update({"undone": 1, "undone_timestamp": now_text(now)})

    t, amt = log.get("transaction_type"), num(log.get("amount"))
    if t == PURCHASE or (t == INVENTORY_CORRECTION and amt > 0):
        delete_where(state, "stock", lambda s: loose_eq(s.get("stock_id"), log.get("stock_id")))
        mark()
    elif t == CONSUME or (t == INVENTORY_CORRECTION and amt < 0):
        _new_stock(state, {"product_id": log["product_id"], "amount": amt * -1,
                           "best_before_date": log.get("best_before_date"),
                           "purchased_date": log.get("purchased_date"), "stock_id": log.get("stock_id"),
                           "price": log.get("price"), "opened_date": log.get("opened_date"),
                           "open": 1 if log.get("opened_date") is not None else 0,
                           "location_id": log.get("location_id")}, now)
        mark()
    elif t == TRANSFER_TO:
        s = next((s for s in rows(state, "stock") if loose_eq(s.get("stock_id"), log.get("stock_id"))
                  and loose_eq(s.get("location_id"), log.get("location_id"))), None)
        if s is None:
            raise GrocyError("Booking does not exist or was already undone")
        new_amount = num(s.get("amount")) - amt
        if new_amount == 0:
            delete_where(state, "stock", lambda x: x is s)
        else:
            s["amount"] = new_amount
        mark()
    elif t == TRANSFER_FROM:
        s = next((s for s in rows(state, "stock") if loose_eq(s.get("stock_id"), log.get("stock_id"))
                  and loose_eq(s.get("location_id"), log.get("location_id"))), None)
        if s is None:
            _new_stock(state, {"product_id": log["product_id"], "amount": amt * -1,
                               "best_before_date": log.get("best_before_date"),
                               "purchased_date": log.get("purchased_date"), "stock_id": log.get("stock_id"),
                               "price": log.get("price"), "opened_date": log.get("opened_date")}, now)
        else:
            s["amount"] = num(s.get("amount")) - amt
        mark()
    elif t == PRODUCT_OPENED:
        s = next((s for s in rows(state, "stock") if loose_eq(s.get("stock_id"), log.get("stock_id"))
                  and loose_eq(s.get("amount"), log.get("amount"))
                  and loose_eq(s.get("purchased_date"), log.get("purchased_date"))), None)
        if s is not None:
            s.update({"open": 0, "opened_date": None, "best_before_date": log.get("best_before_date")})
        mark()
    elif t == STOCK_EDIT_NEW:
        mark()
    elif t == STOCK_EDIT_OLD:
        s = by_id(state, "stock", log.get("stock_row_id"))
        if s is None:
            raise GrocyError("Booking does not exist or was already undone")
        s.update({"amount": log.get("amount"), "best_before_date": log.get("best_before_date"),
                  "purchased_date": log.get("purchased_date"), "price": log.get("price"),
                  "location_id": log.get("location_id"),
                  "open": 1 if log.get("opened_date") is not None else 0,
                  "opened_date": log.get("opened_date")})
        mark()
    else:
        raise GrocyError("This booking cannot be undone")


def undo_transaction(state, transaction_id, *, now) -> None:
    """Undo all not-undone bookings of a transaction, newest first.

    Basis: services/StockService.php#UndoTransaction (see stock_log.C8).
    """
    bookings = sorted((r for r in rows(state, "stock_log") if not truthy(r.get("undone"))
                       and loose_eq(r.get("transaction_id"), transaction_id)), key=lambda r: -int(r["id"]))
    if not bookings:
        raise GrocyError("This transaction was not found or already undone")
    for r in bookings:
        undo_booking(state, r["id"], True, now=now)


def _group_key(v):
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


def compact_stock_entries(state, product_id=None) -> None:
    """Merge stock rows that differ only by stock id and amount.

    Basis: services/StockService.php#CompactStockEntries over
    migrations/0156.sql#stock_splits (see stock_log.C10). The splits are
    computed once, then for each: all stock and stock_log rows carrying one
    of the group's stock ids get the smallest stock id, the group's rows
    except the highest id are deleted and that row gets the summed amount.
    """
    groups, order = {}, []
    for s in rows(state, "stock"):
        if str(s.get("stock_id") or "").lower().startswith("x"):
            continue
        if product_id is not None and not loose_eq(s.get("product_id"), product_id):
            continue
        key = tuple(_group_key(s.get(c)) for c in ("product_id", "best_before_date", "purchased_date", "price",
                                                  "open", "opened_date", "location_id", "shopping_location_id"))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(s)
    splits = []
    for key in order:
        g = groups[key]
        if len(g) > 1:
            splits.append({"total_amount": sum(num(s.get("amount")) for s in g),
                           "stock_id_to_keep": text_min(s.get("stock_id") for s in g),
                           "id_to_keep": max(int(s["id"]) for s in g),
                           "ids": [int(s["id"]) for s in g],
                           "stock_ids": [s.get("stock_id") for s in g]})
    for sp in splits:
        for sid in sp["stock_ids"]:
            if sid != sp["stock_id_to_keep"]:
                for table in ("stock", "stock_log"):
                    for r in rows(state, table):
                        if r.get("stock_id") == sid:
                            r["stock_id"] = sp["stock_id_to_keep"]
        for rid in sp["ids"]:
            if rid != sp["id_to_keep"]:
                delete_where(state, "stock", lambda s, rid=rid: int(s["id"]) == rid)
            else:
                keep = by_id(state, "stock", rid)
                if keep is not None:
                    keep["amount"] = sp["total_amount"]


def delete_product(state, product_id) -> None:
    """Delete a product and its dependent rows.

    Basis: migrations/0155.sql#cascade_product_removal (see products.C5);
    deleting its meal plan rows fires the meal plan triggers.
    """
    try:
        from . import recipes as _recipes
    except ImportError:
        import recipes as _recipes
    delete_where(state, "products", lambda p: loose_eq(p["id"], product_id))
    for t in ("stock", "stock_log", "product_barcodes", "recipes_pos", "shopping_list"):
        delete_where(state, t, lambda r: loose_eq(r.get("product_id"), product_id))
    delete_where(state, "quantity_unit_conversions",
                 lambda r: r.get("product_id") is not None and loose_eq(r["product_id"], product_id))
    for r in rows(state, "recipes"):
        if loose_eq(r.get("product_id"), product_id) and r.get("product_id") is not None:
            r["product_id"] = None
    for mp in delete_where(state, "meal_plan", lambda m: loose_eq(m.get("product_id"), product_id)
                           and m.get("product_id") is not None and m.get("type") == "product"):
        _recipes.on_meal_plan_delete(state, mp)


def merge_products(state, product_id_to_keep, product_id_to_remove) -> None:
    """Merge one product into another (see products.C6).

    Basis: services/StockService.php#MergeProducts; runs in one DB
    transaction, so a refused conversion move (unique trigger of 0082)
    leaves everything unchanged.
    """
    try:
        from . import recipes as _recipes
    except ImportError:
        import recipes as _recipes
    if not product_exists(state, product_id_to_keep):
        raise GrocyError("$productIdToKeep does not exist or is inactive")
    if not product_exists(state, product_id_to_remove):
        raise GrocyError("$productIdToRemove does not exist or is inactive")
    if loose_eq(product_id_to_keep, product_id_to_remove):
        raise GrocyError("$productIdToKeep cannot equal $productIdToRemove")
    snapshot = copy.deepcopy(state)
    try:
        keep = by_id(state, "products", product_id_to_keep)
        remove = by_id(state, "products", product_id_to_remove)
        f = units.conversion_factor(state, remove["id"], remove.get("qu_id_stock"), keep.get("qu_id_stock"))
        factor = 1.0 if f is None else f

        def move(table, amount_col=None):
            for r in rows(state, table):
                if loose_eq(r.get("product_id"), product_id_to_remove) and r.get("product_id") is not None:
                    r["product_id"] = keep["id"]
                    if amount_col:
                        r[amount_col] = num(r.get(amount_col)) * factor
                    yield r

        list(move("stock", "amount"))
        list(move("stock_log", "amount"))
        list(move("product_barcodes"))
        for c in list(move("quantity_unit_conversions")):
            dup = any(o is not c and loose_eq(o.get("from_qu_id"), c.get("from_qu_id"))
                      and loose_eq(o.get("to_qu_id"), c.get("to_qu_id"))
                      and str(o.get("product_id") or 0) == str(c.get("product_id") or 0)
                      for o in rows(state, "quantity_unit_conversions"))
            own = (loose_eq(keep.get("qu_id_purchase"), c.get("from_qu_id"))
                   and loose_eq(keep.get("qu_id_stock"), c.get("to_qu_id")))
            if dup or own:
                raise GrocyError("Unique constraint violation")
        list(move("recipes_pos", "amount"))
        list(move("recipes"))
        for mp in list(move("meal_plan", "product_amount")):
            _recipes.on_meal_plan_update(state, mp)
        list(move("shopping_list", "amount"))
        delete_product(state, remove["id"])
    except Exception:
        state.clear()
        state.update(snapshot)
        raise


# ---------------------------------------------------------------- product details

def _purchase_like(r):
    return not truthy(r.get("undone")) and r.get("transaction_type") in (PURCHASE, STOCK_EDIT_NEW, INVENTORY_CORRECTION)


def last_purchased(state, product_id):
    """The newest purchase-like booking of the product (products_last_purchased), else None.

    Basis: migrations/0104.sql#products_last_purchased — among not-undone
    purchase, stock-edit-new and inventory-correction rows, those with the
    latest purchased_date, the highest id.
    """
    cand = [r for r in rows(state, "stock_log") if loose_eq(r.get("product_id"), product_id) and _purchase_like(r)]
    latest = text_max(r.get("purchased_date") for r in cand)
    if latest is None:
        return None
    cand = [r for r in cand if str(r.get("purchased_date")) == latest]
    return max(cand, key=lambda r: int(r["id"]))


def average_price(state, product_id):
    """round(Σ amount × price / Σ amount, 2) over the product's stock rows (products_average_price).

    Basis: migrations/0104.sql#products_average_price; NULL prices are left
    out of the numerator only; None without stock or when undefined.
    """
    st = _stock_of(state, product_id)
    if not st:
        return None
    priced = [num(s.get("amount")) * float(s["price"]) for s in st if s.get("price") not in (None, "")]
    total = sum(num(s.get("amount")) for s in st)
    if not priced or total == 0:
        return None
    return sql_round(sum(priced) / total, 2)


def _oldest_stock_unit_row(state, product_id):
    st = _stock_of(state, product_id)
    oldest = text_min(s.get("best_before_date") for s in st)
    if oldest is None:
        return None
    st = [s for s in st if str(s.get("best_before_date")) == oldest]
    first = text_min(s.get("purchased_date") for s in st)
    st = [s for s in st if first is not None and str(s.get("purchased_date")) == first]
    return min(st, key=lambda s: int(s["id"])) if st else None


def oldest_stock_unit_price(state, product_id):
    """Price of the stock row due first, purchased first, lowest id (products_oldest_stock_unit_price).

    Basis: migrations/0104.sql#products_oldest_stock_unit_price.
    """
    row = _oldest_stock_unit_row(state, product_id)
    return None if row is None else row.get("price")


def average_shelf_life_days(state, product_id) -> int:
    """intval of the average days from purchase to due date of not-undone purchases; −1 without any.

    Basis: migrations/0090.sql#stock_average_product_shelf_life;
    StockService.php#GetProductDetails (intval).
    """
    purchases = [r for r in rows(state, "stock_log") if loose_eq(r.get("product_id"), product_id)
                 and r.get("transaction_type") == PURCHASE and not truthy(r.get("undone"))]
    if not purchases:
        return -1
    days = []
    for r in purchases:
        try:
            b = _dt.date.fromisoformat(str(r.get("best_before_date"))[:10])
            p = _dt.date.fromisoformat(str(r.get("purchased_date"))[:10])
            days.append((b - p).days)
        except (TypeError, ValueError):
            pass
    return int(sum(days) / len(days)) if days else 0


def product_details(state, product_id) -> dict:
    """What `/api/stock/products/{id}` returns.

    Basis: services/StockService.php#GetProductDetails (oldest_price repeats
    the average price as the code does, Q-12; spoil rate = spoiled consumed ×
    100 / consumed, with consumed taken as 1 when 0).
    """
    if not product_exists(state, product_id):
        raise GrocyError("Product does not exist or is inactive")
    cur = _stock_current_row(state, product_id) or {
        "amount": 0, "value": 0, "amount_opened": 0, "amount_aggregated": 0,
        "amount_opened_aggregated": 0, "is_aggregated_amount": 0}
    product = by_id(state, "products", product_id)
    lp = last_purchased(state, product_id)
    last_date = last_price = last_store = avg = oldest = None
    if lp is not None:
        last_date, last_price, last_store = lp.get("purchased_date"), lp.get("price"), lp.get("shopping_location_id")
        avg = average_price(state, product_id)
        if _oldest_stock_unit_row(state, product_id) is not None:
            oldest = avg
    consumes = [r for r in rows(state, "stock_log") if loose_eq(r.get("product_id"), product_id)
                and r.get("transaction_type") == CONSUME and not truthy(r.get("undone"))]
    consumed = sum(num(r.get("amount")) for r in consumes) * -1
    spoiled = sum(num(r.get("amount")) for r in consumes if truthy(r.get("spoiled"))) * -1
    if consumed == 0:
        consumed = 1
    return {
        "product": product,
        "product_barcodes": [b for b in rows(state, "product_barcodes") if loose_eq(b.get("product_id"), product_id)],
        "last_purchased": last_date,
        "last_used": text_max(r.get("used_date") for r in consumes),
        "stock_amount": cur["amount"], "stock_value": cur["value"],
        "stock_amount_opened": cur["amount_opened"], "stock_amount_aggregated": cur["amount_aggregated"],
        "stock_amount_opened_aggregated": cur["amount_opened_aggregated"],
        "default_quantity_unit_purchase": by_id(state, "quantity_units", product.get("qu_id_purchase")),
        "quantity_unit_stock": by_id(state, "quantity_units", product.get("qu_id_stock")),
        "last_price": last_price, "avg_price": avg, "oldest_price": oldest,
        "last_shopping_location_id": last_store,
        "default_shopping_location_id": product.get("shopping_location_id"),
        "next_due_date": text_min(s.get("best_before_date") for s in _stock_of(state, product_id)),
        "location": by_id(state, "locations", product.get("location_id")),
        "average_shelf_life_days": average_shelf_life_days(state, product_id),
        "spoil_rate_percent": spoiled * 100.0 / consumed,
        "is_aggregated_amount": cur["is_aggregated_amount"],
        "has_childs": any(loose_eq(p.get("parent_product_id"), product["id"]) and p.get("parent_product_id") is not None
                          for p in rows(state, "products")),
    }


def product_price_history(state, product_id) -> list:
    """Prices paid for a product, newest purchase date first.

    Basis: services/StockService.php#GetProductPriceHistory over
    migrations/0109.sql#product_price_history: not-undone purchase,
    inventory-correction and stock-edit-new rows with a price, without
    purchase/inventory rows that a later stock-edit-new of the same stock id
    replaced.
    """
    if not product_exists(state, product_id):
        raise GrocyError("Product does not exist or is inactive")
    log = rows(state, "stock_log")
    edited = {r["id"] for r in log if r.get("transaction_type") in (PURCHASE, INVENTORY_CORRECTION)
              and any(e.get("transaction_type") == STOCK_EDIT_NEW and e.get("stock_id") == r.get("stock_id")
                      and int(e["id"]) > int(r["id"]) for e in log)}
    hist = [r for r in log if loose_eq(r.get("product_id"), product_id)
            and r.get("transaction_type") in (PURCHASE, INVENTORY_CORRECTION, STOCK_EDIT_NEW)
            and not truthy(r.get("undone")) and r.get("price") is not None and r["id"] not in edited]
    hist.sort(key=lambda r: "" if r.get("purchased_date") is None else str(r["purchased_date"]), reverse=True)
    return [{"date": r.get("purchased_date"), "price": r.get("price"),
             "shopping_location": by_id(state, "shopping_locations", r.get("shopping_location_id"))} for r in hist]


def product_id_from_barcode(state, barcode) -> int:
    """Product id for a scanned barcode or product grocycode.

    Basis: services/StockService.php#GetProductIdFromBarcode;
    helpers/Grocycode.php#Validate.
    """
    try:
        gtype, gid, _extra = effects.parse_grocycode(barcode)
    except ValueError:
        gtype = None
    if gtype is not None:
        if gtype != "p":
            raise GrocyError("Invalid grocycode")
        return int(num(gid))
    b = find(state, "product_barcodes", barcode=barcode)
    if b is None:
        raise GrocyError("No product with barcode %s found" % barcode)
    return int(b["product_id"])
