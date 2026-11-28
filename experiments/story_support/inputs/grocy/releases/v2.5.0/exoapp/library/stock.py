"""Stock bookings, current stock and shopping-list operations of Grocy v2.5.0.

Rows are dicts in stored form (column name -> stored value). The plan_*
functions do not write: they return the rows to add, change and delete, which
is what services/StockService.php writes, in the same order. Refusals raise
ValueError with the app's message (the API answers HTTP 400 with it) or
TypeError where PHP throws a TypeError (HTTP 500).
"""

import math
import random as _random
import time as _time
from datetime import date, datetime, timedelta

from . import phpsem
from . import sqltime

PURCHASE = "purchase"
CONSUME = "consume"
INVENTORY_CORRECTION = "inventory-correction"
PRODUCT_OPENED = "product-opened"
NEVER_DAY = "2999-12-31"


def _n(v):
    num = phpsem.sql_num(v)
    return num if isinstance(num, (int, float)) else 0


def _sum(rows, col="amount"):
    return sum(_n(r.get(col)) for r in rows)


def uniqid(now=None):
    """PHP uniqid(): 8 hex digits of the seconds and 5 of the microseconds (13 characters).

    Basis: services/StockService.php#AddProduct ($stockId = uniqid()).
    """
    t = _time.time() if now is None else now
    sec = int(t)
    usec = int(round((t - sec) * 1000000)) % 1000000
    return "%08x%05x" % (sec, usec)


def default_best_before_date(default_best_before_days, today):
    """Best-before date of a purchase that gives none.

    -1 -> '2999-12-31'; > 0 -> today + that many days; otherwise today.
    Basis: services/StockService.php#AddProduct.
    """
    days = phpsem.php_intval(default_best_before_days)
    if days == -1:
        return NEVER_DAY
    if days > 0:
        return (today + timedelta(days=days)).strftime("%Y-%m-%d")
    return today.strftime("%Y-%m-%d")


def stock_entries_in_use_order(stock_rows, product_id, exclude_opened=False):
    """The product's stock entries in the order the app uses them: best_before_date, then purchased_date, ascending.

    NULLs sort first (SQLite); ties keep row id order.
    Basis: services/StockService.php#GetProductStockEntries.
    """
    rows = [r for r in stock_rows if phpsem.php_loose_eq(r.get("product_id"), product_id)]
    if exclude_opened:
        rows = [r for r in rows if _n(r.get("open")) == 0]

    def key(r):
        bbd, pd = r.get("best_before_date"), r.get("purchased_date")
        return (bbd is not None, str(bbd or ""), pd is not None, str(pd or ""), _n(r.get("id")))

    return sorted(rows, key=key)


def current_stock(products, stock_rows):
    """The view stock_current: one row per product with stock, parents also aggregating their sub products.

    Returns dicts with product_id, amount (the product's own stock), amount_aggregated,
    best_before_date (earliest of the group), amount_opened, amount_opened_aggregated,
    is_aggregated_amount. A parent's group is the parent itself (when it has no parent of its
    own) and every product whose parent_product_id is the parent; the group row exists when the
    group's stock sum is > 0. Every product with a parent also gets its own row when its own sum
    is > 0. Identical rows are merged (UNION).

    is_aggregated_amount comes from a bare column in a GROUP BY, which SQLite takes from an
    unspecified row of the group; here it is 1 when any product of the group has a parent
    (see the questions file).
    Basis: migrations/0081.sql (products_resolved, stock_current).
    """
    by_id = {}
    for p in products:
        by_id[_n(p.get("id"))] = p
    resolved = []  # (parent, sub)
    for p in products:
        pid = _n(p.get("id"))
        if p.get("parent_product_id") is not None:
            resolved.append((_n(p.get("parent_product_id")), pid))
        else:
            resolved.append((pid, pid))

    def own(pid, opened_only=False):
        rows = [s for s in stock_rows if _n(s.get("product_id")) == pid]
        if opened_only:
            rows = [s for s in rows if _n(s.get("open")) == 1]
        return rows

    out = []
    parents = []
    for parent, _sub in resolved:
        if parent not in parents:
            parents.append(parent)
    for parent in parents:
        subs = [sub for par, sub in resolved if par == parent]
        group_stock = [s for s in stock_rows if _n(s.get("product_id")) in subs]
        if not group_stock:
            continue
        agg = _sum(group_stock)
        if not agg > 0:
            continue
        own_rows = own(parent)
        row = {
            "product_id": parent,
            "amount": _sum(own_rows) if own_rows else 0,
            "amount_aggregated": agg,
            "best_before_date": sqltime.min_text(s.get("best_before_date") for s in group_stock),
            "amount_opened": _sum(own(parent, True)) if own(parent, True) else 0,
            "amount_opened_aggregated": _sum([s for s in group_stock if _n(s.get("open")) == 1]),
            "is_aggregated_amount": 1 if any(by_id.get(sub, {}).get("parent_product_id") is not None for sub in subs if own(sub)) else 0,
        }
        out.append(row)
    for parent, sub in resolved:
        if parent == sub:
            continue
        rows = own(sub)
        if not rows:
            continue
        s = _sum(rows)
        if not s > 0:
            continue
        opened = _sum(own(sub, True))
        out.append({
            "product_id": sub,
            "amount": s,
            "amount_aggregated": s,
            "best_before_date": sqltime.min_text(r.get("best_before_date") for r in rows),
            "amount_opened": opened,
            "amount_opened_aggregated": opened,
            "is_aggregated_amount": 0,
        })
    unique = []
    for r in out:
        if r not in unique:
            unique.append(r)
    return unique


def missing_products(products, current_rows, count_opened=True):
    """The views stock_missing_products (count_opened False) and stock_missing_products_including_opened (True).

    A product with min_stock_amount != 0 is missing when the sum of its stock_current amounts
    (minus the opened amounts when count_opened) is below min_stock_amount. Returns id, name,
    amount_missing, is_partly_in_stock.
    The config key FEATURE_SETTING_STOCK_COUNT_OPENED_PRODUCTS_AGAINST_MINIMUM_STOCK_AMOUNT picks
    the view: True (default) uses the including-opened view.
    Basis: migrations/0081.sql; migrations/0086.sql; services/StockService.php#GetMissingProducts.
    """
    out = []
    for p in products:
        min_amount = phpsem.sql_num(p.get("min_stock_amount"))
        if min_amount is None or min_amount == 0:
            continue
        rows = [r for r in current_rows if _n(r.get("product_id")) == _n(p.get("id"))]
        s = _sum(rows) if rows else 0
        o = _sum(rows, "amount_opened") if rows else 0
        have = s - o if count_opened else s
        if have < _n(min_amount):
            out.append({
                "id": _n(p.get("id")),
                "name": p.get("name"),
                "amount_missing": _n(min_amount) - have,
                "is_partly_in_stock": 1 if s > 0 else 0,
            })
    return out


def current_stock_with_missing(current_rows, missing_rows, only_dated=False):
    """StockService::GetCurrentStock: stock_current plus a zero row for each missing product that has no stock row.

    only_dated keeps only stock_current rows with a best_before_date (the variant used for expiring products).
    Basis: services/StockService.php#GetCurrentStock.
    """
    rows = [r for r in current_rows if not only_dated or r.get("best_before_date") is not None]
    ids = {_n(r.get("product_id")) for r in current_rows}
    for m in missing_rows:
        if _n(m.get("id")) not in ids:
            z = {"product_id": _n(m.get("id")), "amount": 0, "amount_aggregated": 0, "best_before_date": None,
                 "amount_opened": 0, "amount_opened_aggregated": 0, "is_aggregated_amount": 0}
            if z not in rows:
                rows.append(z)
    return rows


def product_stock_amount(current_with_missing_rows, product_id):
    """GetProductDetails' stock_amount: the product's first row's amount, else 0.

    Basis: services/StockService.php#GetProductDetails.
    """
    for r in current_with_missing_rows:
        if phpsem.php_loose_eq(r.get("product_id"), product_id):
            return _n(r.get("amount"))
    return 0


def current_stock_locations(products, stock_rows):
    """View stock_current_locations: distinct (product_id, location) with the entry's location or else the product's.

    Basis: migrations/0051.sql.
    """
    by_id = {_n(p.get("id")): p for p in products}
    out = []
    for s in stock_rows:
        p = by_id.get(_n(s.get("product_id")))
        if p is None:
            continue
        loc = s.get("location_id") if s.get("location_id") is not None else p.get("location_id")
        row = {"product_id": _n(s.get("product_id")), "location_id": loc}
        if row not in out:
            out.append(row)
    return out


def current_stock_location_content(products, stock_rows):
    """View stock_current_location_content: amount per (location or product location, product).

    amount_opened counts only open entries whose stored location_id equals the group's
    first entry's stored location_id (the SQL compares location_id = s.location_id, so entries
    without a location are never counted as opened).
    Basis: migrations/0079.sql.
    """
    by_id = {_n(p.get("id")): p for p in products}
    groups = {}
    for s in stock_rows:
        p = by_id.get(_n(s.get("product_id")))
        if p is None:
            continue
        loc = s.get("location_id") if s.get("location_id") is not None else p.get("location_id")
        groups.setdefault((loc, _n(s.get("product_id"))), []).append(s)
    out = []
    for (loc, pid), rows in groups.items():
        first_loc = rows[0].get("location_id")
        opened = [r for r in stock_rows if _n(r.get("product_id")) == pid and first_loc is not None
                  and phpsem.php_loose_eq(r.get("location_id"), first_loc) and _n(r.get("open")) == 1]
        out.append({"location_id": loc, "product_id": pid, "amount": _sum(rows),
                    "best_before_date": sqltime.min_text(r.get("best_before_date") for r in rows),
                    "amount_opened": _sum(opened)})
    return out


def products_current_price(products, stock_log):
    """View products_current_price: price of the newest (highest id) not-undone purchase row, 0 when none or NULL.

    Basis: migrations/0054.sql.
    """
    out = {}
    for p in products:
        pid = _n(p.get("id"))
        rows = [l for l in stock_log if _n(l.get("product_id")) == pid and _n(l.get("undone")) == 0
                and l.get("transaction_type") == PURCHASE]
        if not rows:
            out[pid] = 0
            continue
        newest = max(rows, key=lambda l: _n(l.get("id")))
        price = newest.get("price")
        out[pid] = phpsem.sql_num(price) if price is not None else 0
    return out


def product_last_price(stock_log, product_id):
    """GetProductDetails' last_price: price of the newest not-undone purchase or inventory-correction row.

    Newest by row_created_timestamp (then id); None when there is none or its price is NULL.
    Inventory corrections that took stock count too (their price is copied from the entry).
    Basis: services/StockService.php#GetProductDetails.
    """
    rows = [l for l in stock_log if phpsem.php_loose_eq(l.get("product_id"), product_id) and _n(l.get("undone")) == 0
            and l.get("transaction_type") in (PURCHASE, INVENTORY_CORRECTION)]
    if not rows:
        return None
    newest = max(rows, key=lambda l: (str(l.get("row_created_timestamp") or ""), _n(l.get("id"))))
    return newest.get("price")


def average_shelf_life_days(stock_log, product_id):
    """View stock_average_product_shelf_life as GetProductDetails returns it (intval).

    Average of JULIANDAY(best_before_date) - JULIANDAY(purchased_date) over not-undone purchase rows;
    -1 when the product has no such row; 0 when every difference is NULL.
    Basis: migrations/0090.sql; services/StockService.php#GetProductDetails.
    """
    rows = [l for l in stock_log if phpsem.php_loose_eq(l.get("product_id"), product_id)
            and l.get("transaction_type") == PURCHASE and _n(l.get("undone")) == 0]
    if not rows:
        return -1
    diffs = []
    for l in rows:
        a, b = sqltime.julianday(l.get("best_before_date")), sqltime.julianday(l.get("purchased_date"))
        if a is not None and b is not None:
            diffs.append(a - b)
    if not diffs:
        return 0
    return int(sum(diffs) / len(diffs))


def spoil_rate_percent(stock_log, product_id):
    """GetProductDetails' spoil_rate_percent: spoiled consumed amount * 100 / not-spoiled consumed amount (that divisor is 1 when 0).

    Only not-undone consume rows count; amounts are negative in the journal and are negated.
    Basis: services/StockService.php#GetProductDetails.
    """
    def total(spoiled):
        rows = [l for l in stock_log if phpsem.php_loose_eq(l.get("product_id"), product_id)
                and l.get("transaction_type") == CONSUME and _n(l.get("undone")) == 0
                and phpsem.sql_num(l.get("spoiled")) == spoiled]
        return -_sum(rows) if rows else 0

    consumed = total(0)
    spoiled = total(1)
    if consumed == 0:
        consumed = 1
    return spoiled * 100 / consumed


def product_details(product, products, stock_rows, stock_log, locations, quantity_units, count_opened=True):
    """StockService::GetProductDetails (GET /api/stock/products/{id}).

    Basis: services/StockService.php#GetProductDetails.
    """
    if product is None:
        raise ValueError("Product does not exist")
    pid = _n(product.get("id"))
    cur = current_stock(products, stock_rows)
    rows = current_stock_with_missing(cur, missing_products(products, cur, count_opened))
    row = next((r for r in rows if phpsem.php_loose_eq(r.get("product_id"), pid)), None)
    if row is None:
        row = {"amount": 0, "amount_opened": 0, "amount_aggregated": 0, "amount_opened_aggregated": 0, "is_aggregated_amount": 0}
    mine = [l for l in stock_log if _n(l.get("product_id")) == pid and _n(l.get("undone")) == 0]
    find = lambda rows_, key: next((x for x in rows_ if phpsem.php_loose_eq(x.get("id"), product.get(key))), None)
    return {
        "product": product,
        "last_purchased": sqltime.max_text(l.get("purchased_date") for l in mine if l.get("transaction_type") == PURCHASE),
        "last_used": sqltime.max_text(l.get("used_date") for l in mine if l.get("transaction_type") == CONSUME),
        "stock_amount": row.get("amount"),
        "stock_amount_opened": row.get("amount_opened"),
        "stock_amount_aggregated": row.get("amount_aggregated"),
        "stock_amount_opened_aggregated": row.get("amount_opened_aggregated"),
        "quantity_unit_purchase": find(quantity_units, "qu_id_purchase"),
        "quantity_unit_stock": find(quantity_units, "qu_id_stock"),
        "last_price": product_last_price(stock_log, pid),
        "next_best_before_date": sqltime.min_text(s.get("best_before_date") for s in stock_rows if _n(s.get("product_id")) == pid),
        "location": find(locations, "location_id"),
        "average_shelf_life_days": average_shelf_life_days(stock_log, pid),
        "spoil_rate_percent": spoil_rate_percent(stock_log, pid),
        "is_aggregated_amount": row.get("is_aggregated_amount"),
    }


def product_price_history(stock_log, product_id):
    """GET /api/stock/products/{id}/price-history: {date: purchased_date, price} of not-undone purchase/inventory rows with a price, newest purchase date first.

    Basis: services/StockService.php#GetProductPriceHistory.
    """
    rows = [l for l in stock_log if phpsem.php_loose_eq(l.get("product_id"), product_id) and _n(l.get("undone")) == 0
            and l.get("transaction_type") in (PURCHASE, INVENTORY_CORRECTION) and l.get("price") is not None]
    rows.sort(key=lambda l: str(l.get("purchased_date") or ""), reverse=True)
    return [{"date": l.get("purchased_date"), "price": l.get("price")} for l in rows]


def product_id_from_barcode(products, barcode):
    """The first product (row order) whose comma-separated barcode list contains the code.

    Matching is SQLite LIKE: case-insensitive for ASCII, and '%' or '_' in the code act as wildcards.
    Basis: services/StockService.php#GetProductIdFromBarcode.
    """
    for p in sorted(products, key=lambda r: _n(r.get("id"))):
        bc = p.get("barcode")
        if bc is None or str(bc) == "":
            continue
        if phpsem.sql_like("," + str(bc) + ",", "%," + str(barcode) + ",%"):
            return int(_n(p.get("id")))
    raise ValueError("No product with barcode %s found" % barcode)


def expiring_products(current_with_missing_dated_rows, days, exclude_expired, now):
    """StockService::GetExpiringProducts on GetCurrentStock(true) rows.

    Keeps rows whose best_before_date < (today + days) 23:59:59, and with exclude_expired also
    > today 23:59:59. PHP compares a NULL best-before date as '' (so missing products with no
    stock count as expired, not as expiring).
    Basis: services/StockService.php#GetExpiringProducts; StockApiController.php#CurrentVolatilStock.
    """
    limit = (now + timedelta(days=int(phpsem.php_to_number(days)))).strftime("%Y-%m-%d 23:59:59")
    rows = [r for r in current_with_missing_dated_rows if phpsem.php_lt(r.get("best_before_date"), limit)]
    if exclude_expired:
        today_end = now.strftime("%Y-%m-%d 23:59:59")
        rows = [r for r in rows if phpsem.php_gt(r.get("best_before_date"), today_end)]
    return rows


def plan_purchase(product, amount, best_before_date, transaction_type, purchased_date, price, location_id,
                  stock_amount, today, stock_id=None):
    """StockService::AddProduct: the journal row and the stock row a purchase (or inventory increase) adds.

    amount is in the stock unit. Under tare handling it is the gross weight: it must be greater
    than tare_weight + stock_amount (the product's current stock amount) and the booked amount is
    amount - stock_amount - tare_weight. A missing best_before_date takes default_best_before_date().
    Returns (log_row, stock_row); both get the same new stock_id.
    Basis: services/StockService.php#AddProduct.
    """
    if product is None:
        raise ValueError("Product does not exist")
    amount = phpsem.php_float_param(amount)
    if _n(product.get("enable_tare_weight_handling")) == 1:
        tare = float(_n(product.get("tare_weight")))
        if amount <= tare + float(stock_amount):
            raise ValueError("The amount cannot be lower or equal than the defined tare weight + current stock amount")
        amount = amount - float(stock_amount) - tare
    if best_before_date is None:
        best_before_date = default_best_before_date(product.get("default_best_before_days"), today)
    if transaction_type not in (PURCHASE, INVENTORY_CORRECTION):
        raise ValueError("Transaction type %s is not valid (StockService.AddProduct)" % transaction_type)
    sid = stock_id or uniqid()
    log_row = {"product_id": product.get("id"), "amount": amount, "best_before_date": best_before_date,
               "purchased_date": purchased_date, "stock_id": sid, "transaction_type": transaction_type,
               "price": price, "location_id": location_id}
    stock_row = {"product_id": product.get("id"), "amount": amount, "best_before_date": best_before_date,
                 "purchased_date": purchased_date, "stock_id": sid, "price": price, "location_id": location_id}
    return log_row, stock_row


def plan_consume(product, stock_rows, amount, spoiled, transaction_type, stock_amount, today,
                 specific_stock_entry_id="default", recipe_id=None):
    """StockService::ConsumeProduct: which stock entries a consume takes, and the journal rows.

    Under tare handling amount is the gross weight: it must be >= tare_weight and becomes
    |amount - stock_amount - tare_weight|. The amount must not exceed the sum of the product's
    stock entries. Entries are taken in stock_entries_in_use_order(); with a specific stock id only
    entries with that stock_id are taken (and when they hold less, the rest is silently not taken).
    Returns {'log_rows': [...], 'delete_ids': [...], 'update_amounts': {id: new amount}} in write order.
    Basis: services/StockService.php#ConsumeProduct.
    """
    if product is None:
        raise ValueError("Product does not exist")
    amount = phpsem.php_float_param(amount)
    if _n(product.get("enable_tare_weight_handling")) == 1:
        tare = float(_n(product.get("tare_weight")))
        if amount < tare:
            raise ValueError("The amount cannot be lower than the defined tare weight")
        amount = abs(amount - float(stock_amount) - tare)
    if transaction_type not in (CONSUME, INVENTORY_CORRECTION):
        raise TypeError("Transaction type %s is not valid (StockService.ConsumeProduct)" % transaction_type)
    entries = stock_entries_in_use_order(stock_rows, product.get("id"))
    if amount > _sum(entries):
        raise ValueError("Amount to be consumed cannot be > current stock amount")
    if specific_stock_entry_id != "default":
        entries = [e for e in entries if phpsem.php_loose_eq(e.get("stock_id"), specific_stock_entry_id)]
    plan = {"log_rows": [], "delete_ids": [], "update_amounts": {}}
    used = today.strftime("%Y-%m-%d")
    for e in entries:
        if amount == 0:
            break
        ea = float(_n(e.get("amount")))
        take = ea if amount >= ea else amount
        plan["log_rows"].append({
            "product_id": e.get("product_id"), "amount": take * -1, "best_before_date": e.get("best_before_date"),
            "purchased_date": e.get("purchased_date"), "used_date": used, "spoiled": spoiled,
            "stock_id": e.get("stock_id"), "transaction_type": transaction_type, "price": e.get("price"),
            "opened_date": e.get("opened_date"), "recipe_id": recipe_id})
        if amount >= ea:
            plan["delete_ids"].append(e.get("id"))
            amount -= ea
        else:
            plan["update_amounts"][e.get("id")] = ea - amount
            amount = 0
    return plan


def plan_inventory(product, stock_amount, new_amount, last_price, price=None):
    """StockService::InventoryProduct: whether the inventory adds or consumes, and how much.

    new_amount goes through an `int` parameter (fractions are truncated). With T = tare_weight
    under tare handling (else 0) and S = stock_amount: N == S + T is refused; N > S + T adds
    N - S (tare: N) as inventory-correction with price defaulting to last_price; N < S + T consumes
    S - N (tare: N) as inventory-correction, not spoiled.
    Returns ('add', amount, price) or ('consume', amount, None); feed it to plan_purchase / plan_consume.
    Basis: services/StockService.php#InventoryProduct.
    """
    if product is None:
        raise ValueError("Product does not exist")
    n = phpsem.php_int_param(new_amount)
    if price is None:
        price = last_price
    s = float(stock_amount)
    tare_on = _n(product.get("enable_tare_weight_handling")) == 1
    container = float(_n(product.get("tare_weight"))) if tare_on else 0.0
    if n == s + container:
        raise ValueError("The new amount cannot equal the current stock amount")
    if n > s + container:
        return ("add", n if tare_on else n - s, price)
    return ("consume", n if tare_on else s - n, None)


def plan_open(product, stock_rows, amount, today, specific_stock_entry_id="default"):
    """StockService::OpenProduct: entries marked open, entries split, and the journal rows.

    The amount must not exceed the product's unopened stock. Unopened entries are taken in use
    order (only the given stock_id when one is named). The new best-before date is today +
    default_best_before_days_after_open when that is > 0, else the entry's. A whole entry gets
    open=1, opened_date=today and the new best-before date; a larger entry is split: a new
    unopened row keeps the rest (product, amount, old best-before, purchased_date, stock_id,
    price; no location) and the entry keeps the opened amount.
    Returns {'new_stock_rows', 'log_rows', 'updates': [(id, {col: value})]} in write order.
    Basis: services/StockService.php#OpenProduct.
    """
    if product is None:
        raise ValueError("Product does not exist")
    amount = phpsem.php_float_param(amount)
    entries = stock_entries_in_use_order(stock_rows, product.get("id"), exclude_opened=True)
    if amount > _sum(entries):
        raise ValueError("Amount to be opened cannot be > current unopened stock amount")
    if specific_stock_entry_id != "default":
        entries = [e for e in entries if phpsem.php_loose_eq(e.get("stock_id"), specific_stock_entry_id)]
    t = today.strftime("%Y-%m-%d")
    plan = {"new_stock_rows": [], "log_rows": [], "updates": []}
    days_after_open = phpsem.php_to_number(product.get("default_best_before_days_after_open"))
    for e in entries:
        if amount == 0:
            break
        new_bbd = e.get("best_before_date")
        if days_after_open > 0:
            new_bbd = (today + timedelta(days=int(days_after_open))).strftime("%Y-%m-%d")
        ea = float(_n(e.get("amount")))
        log = {"product_id": e.get("product_id"), "best_before_date": e.get("best_before_date"),
               "purchased_date": e.get("purchased_date"), "stock_id": e.get("stock_id"),
               "transaction_type": PRODUCT_OPENED, "price": e.get("price"), "opened_date": t}
        if amount >= ea:
            log["amount"] = ea
            plan["log_rows"].append(log)
            plan["updates"].append((e.get("id"), {"open": 1, "opened_date": t, "best_before_date": new_bbd}))
            amount -= ea
        else:
            plan["new_stock_rows"].append({"product_id": e.get("product_id"), "amount": ea - amount,
                                           "best_before_date": e.get("best_before_date"),
                                           "purchased_date": e.get("purchased_date"),
                                           "stock_id": e.get("stock_id"), "price": e.get("price")})
            log["amount"] = amount
            plan["log_rows"].append(log)
            plan["updates"].append((e.get("id"), {"amount": amount, "open": 1, "opened_date": t, "best_before_date": new_bbd}))
            amount = 0
    return plan


def plan_undo_booking(booking, stock_log, stock_rows, now):
    """StockService::UndoBooking: what undoing a journal row does to stock.

    Refused when the row does not exist or is undone, when a journal row with a higher id has
    the same stock_id (undone or not), or when the type cannot be undone (inventory correction
    of amount 0, unknown type).
    Returns {'delete_stock_ids': [...], 'add_stock_row': row|None, 'reset_open_ids': [...],
    'booking_update': {...}}. For product-opened rows every matching entry (stock_id, amount,
    purchased_date) is listed; the app's query has limit(1) and may reset only the first
    (see the questions file).
    Basis: services/StockService.php#UndoBooking.
    """
    if booking is None or _n(booking.get("undone")) != 0:
        raise ValueError("Booking does not exist or was already undone")
    bid = _n(booking.get("id"))
    if any(phpsem.php_loose_eq(l.get("stock_id"), booking.get("stock_id")) and _n(l.get("id")) > bid for l in stock_log):
        raise ValueError("Booking has subsequent dependent bookings, undo not possible")
    t = booking.get("transaction_type")
    amt = float(_n(booking.get("amount")))
    plan = {"delete_stock_ids": [], "add_stock_row": None, "reset_open_ids": [],
            "booking_update": {"undone": 1, "undone_timestamp": now.strftime("%Y-%m-%d %H:%M:%S")}}
    if t == PURCHASE or (t == INVENTORY_CORRECTION and amt > 0):
        plan["delete_stock_ids"] = [s.get("id") for s in stock_rows if phpsem.php_loose_eq(s.get("stock_id"), booking.get("stock_id"))]
    elif t == CONSUME or (t == INVENTORY_CORRECTION and amt < 0):
        plan["add_stock_row"] = {"product_id": booking.get("product_id"), "amount": amt * -1,
                                 "best_before_date": booking.get("best_before_date"),
                                 "purchased_date": booking.get("purchased_date"), "stock_id": booking.get("stock_id"),
                                 "price": booking.get("price"), "opened_date": booking.get("opened_date")}
    elif t == PRODUCT_OPENED:
        plan["reset_open_ids"] = [s.get("id") for s in sorted(stock_rows, key=lambda r: _n(r.get("id")))
                                  if phpsem.php_loose_eq(s.get("stock_id"), booking.get("stock_id"))
                                  and float(_n(s.get("amount"))) == amt
                                  and s.get("purchased_date") == booking.get("purchased_date")]
    else:
        raise ValueError("This booking cannot be undone")
    return plan


def api_list_amount(value, default=1):
    """How the shopping-list API reads product_amount and list_id: intval of a non-empty numeric value, else the default.

    Basis: controllers/StockApiController.php#AddItemToShoppingList, #RemoveItemFromShoppingList.
    """
    if value is not None and not phpsem.php_empty(value) and phpsem.php_is_numeric(value):
        return phpsem.php_intval(value)
    return default


def plan_add_missing_products(missing_rows, products, shopping_list, list_id, shopping_lists):
    """StockService::AddMissingProductsToShoppingList.

    For each missing product: K = ceil(amount_missing / qu_factor_purchase_to_stock). The first
    item of that product in any list is raised to K and moved to list_id when its amount is
    below K (else left alone); with no item, a new item (product, K, list_id) is added.
    Returns a list of ('update', item_id, {...}) / ('insert', None, {...}).
    Basis: services/StockService.php#AddMissingProductsToShoppingList.
    """
    if not any(phpsem.php_loose_eq(l.get("id"), list_id) for l in shopping_lists):
        raise ValueError("Shopping list does not exist")
    items = sorted(shopping_list, key=lambda r: _n(r.get("id")))
    actions = []
    for m in missing_rows:
        p = next((x for x in products if phpsem.php_loose_eq(x.get("id"), m.get("id"))), None)
        factor = float(_n(p.get("qu_factor_purchase_to_stock"))) if p else 0.0
        k = phpsem.php_ceil(float(_n(m.get("amount_missing"))) / factor)
        existing = next((i for i in items if phpsem.php_loose_eq(i.get("product_id"), m.get("id"))), None)
        if existing is not None:
            if _n(existing.get("amount")) < k:
                actions.append(("update", existing.get("id"), {"amount": k, "shopping_list_id": list_id}))
        else:
            actions.append(("insert", None, {"product_id": m.get("id"), "amount": k, "shopping_list_id": list_id}))
    return actions


def plan_add_product_to_shopping_list(product_id, amount, list_id, shopping_list, shopping_lists, products):
    """StockService::AddProductToShoppingList.

    The list and the product must exist. An item of the product in that list gets amount + N;
    otherwise a new item is added whose product_id is NULL (the code reads `$productId->id` on an
    int), with amount N in that list.
    Basis: services/StockService.php#AddProductToShoppingList.
    """
    if not any(phpsem.php_loose_eq(l.get("id"), list_id) for l in shopping_lists):
        raise ValueError("Shopping list does not exist")
    if not any(phpsem.php_loose_eq(p.get("id"), product_id) for p in products):
        raise ValueError("Product does not exist")
    for i in sorted(shopping_list, key=lambda r: _n(r.get("id"))):
        if phpsem.php_loose_eq(i.get("product_id"), product_id) and phpsem.php_loose_eq(i.get("shopping_list_id"), list_id):
            return ("update", i.get("id"), {"amount": _n(i.get("amount")) + amount, "shopping_list_id": list_id})
    return ("insert", None, {"product_id": None, "amount": amount, "shopping_list_id": list_id})


def plan_remove_product_from_shopping_list(product_id, amount, list_id, shopping_list, shopping_lists):
    """StockService::RemoveProductFromShoppingList.

    The list must exist, but the item taken is the first item of the product in any list:
    amount - N < 1 deletes it, else it is reduced. No item: nothing happens.
    Basis: services/StockService.php#RemoveProductFromShoppingList.
    """
    if not any(phpsem.php_loose_eq(l.get("id"), list_id) for l in shopping_lists):
        raise ValueError("Shopping list does not exist")
    item = next((i for i in sorted(shopping_list, key=lambda r: _n(r.get("id")))
                 if phpsem.php_loose_eq(i.get("product_id"), product_id)), None)
    if item is None:
        return None
    new_amount = _n(item.get("amount")) - amount
    if new_amount < 1:
        return ("delete", item.get("id"), None)
    return ("update", item.get("id"), {"amount": new_amount})
