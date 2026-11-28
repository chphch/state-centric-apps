"""Grocy v0.1.0 read computations the screens show (dashboard, product overview).

Values are in their stored form (rows of grocy.stock, grocy.consumptions,
grocy.products, grocy.quantity_units as dicts). Standard library only.
"""


def _sqlite_min(values):
    vals = [v for v in values if v is not None]
    return min(vals) if vals else None


def _sqlite_max(values):
    vals = [v for v in values if v is not None]
    return max(vals) if vals else None


def _sqlite_sum(values):
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    s = sum(vals)
    if all(isinstance(v, int) for v in vals):
        return int(s)
    return float(s)


def current_stock(stock_rows):
    """The dashboard's "Current stock": one entry per product with stock rows.

    Returns a list of {"product_id", "amount", "best_before_date"} where
    amount is SUM(stock.amount) and best_before_date is MIN(best_before_date)
    (NULLs ignored; NULL when all are NULL; text order, so '' comes before
    any date). The list is ordered by that MIN descending, the latest
    "next best before date" first. SQLite sorts NULL lowest, so NULLs come
    last. Ties are not ordered by the SQL; first-seen product order is kept
    here (see the questions file). A product only appears while it has stock
    rows.

    Basis: grocy.php#GetCurrentStock (`SELECT product_id, SUM(amount) AS
    amount, MIN(best_before_date) AS best_before_date FROM stock GROUP BY
    product_id ORDER BY MIN(best_before_date) DESC`); views/dashboard.php.
    """
    groups = {}
    order = []
    for r in stock_rows:
        pid = r["product_id"]
        if pid not in groups:
            groups[pid] = []
            order.append(pid)
        groups[pid].append(r)
    out = [{
        "product_id": pid,
        "amount": _sqlite_sum([r["amount"] for r in groups[pid]]),
        "best_before_date": _sqlite_min([r.get("best_before_date") for r in groups[pid]]),
    } for pid in order]
    nonnull = [e for e in out if e["best_before_date"] is not None]
    nulls = [e for e in out if e["best_before_date"] is None]
    nonnull.sort(key=lambda e: str(e["best_before_date"]), reverse=True)
    # Python's sort is stable, but reverse=True keeps equal keys in their
    # original order too, so ties stay in first-seen order.
    return nonnull + nulls


def product_statistics(product, stock_rows, consumption_rows, quantity_units):
    """The product overview of the purchase and consumption screens.

    Returns {"product", "last_purchased", "last_used", "stock_amount",
    "quantity_unit_purchase", "quantity_unit_stock"}:
    stock_amount = SUM(stock.amount) of the product (None when no rows; the
    screens show '0'); last_purchased = MAX(stock.purchased_date) and
    last_used = MAX(consumptions.used_date) (None when none; the screens show
    'never'); the two units are the grocy.quantity_units rows of the
    product's qu_id_purchase and qu_id_stock (None when missing). The
    consumption screen also uses stock_amount as the amount input's max.
    last_purchased only sees stock rows that are left, so a fully consumed
    purchase no longer counts.

    Basis: index.php#/api/get-product-statistics/{productId};
    views/purchase.js; views/consumption.js.
    """
    pid = product["id"]
    stock = [r for r in stock_rows if r["product_id"] == pid]
    used = [c for c in consumption_rows if c["product_id"] == pid]
    units = {q["id"]: q for q in quantity_units}
    return {
        "product": product,
        "last_purchased": _sqlite_max([r.get("purchased_date") for r in stock]),
        "last_used": _sqlite_max([c.get("used_date") for c in used]),
        "stock_amount": _sqlite_sum([r["amount"] for r in stock]),
        "quantity_unit_purchase": units.get(product.get("qu_id_purchase")),
        "quantity_unit_stock": units.get(product.get("qu_id_stock")),
    }
