"""Quantity unit conversion resolution of Grocy v4.2.0.

Values are in their stored form: rows are dicts with the column names of
``grocy.products``, ``grocy.quantity_unit_conversions``,
``grocy.quantity_units`` and ``grocy.cache__quantity_unit_conversions_resolved``.
Standard library only.
"""


def _has_unit(path: str, unit_id) -> bool:
    """SQL ``path LIKE '%/' || unit || '/%'``."""
    return ("/%s/" % unit_id) in path


def _closure(base_rows, steps_for, prune):
    """Run a recursive ``UNION`` CTE: rows are tuples
    (depth, product_id, from, to, factor, path). ``steps_for(row)`` yields
    candidate step rows (product_id, from, to, factor); ``prune(row, step)``
    returns True when the step must not extend the row."""
    seen = set()
    ordered = []
    frontier = []
    for row in base_rows:
        if row not in seen:
            seen.add(row)
            ordered.append(row)
            frontier.append(row)
    while frontier:
        nxt = []
        for c in frontier:
            for s in steps_for(c):
                if _has_unit(c[5], s[2]) or prune(c, s):
                    continue
                row = (c[0] + 1, c[1], c[2], s[2], c[4] * s[3], c[5] + "%s/" % s[2])
                if row not in seen:
                    seen.add(row)
                    ordered.append(row)
                    nxt.append(row)
        frontier = nxt
    return ordered


def _first_by_depth(rows, key):
    """``FIRST_VALUE(...) OVER (PARTITION BY key ORDER BY depth)`` with one
    row per key; ties keep the first row found."""
    best = {}
    for row in rows:
        k = key(row)
        if k not in best or row[0] < best[k][0]:
            best[k] = row
    return best


def resolve_conversions(products, conversions, quantity_units):
    """Return the rows of the view ``quantity_unit_conversions_resolved``:
    for every product, every unit pair it can convert between, with the
    factor and path of the shortest chain.

    Each returned dict has ``product_id``, ``from_qu_id``, ``from_qu_name``,
    ``from_qu_name_plural``, ``to_qu_id``, ``to_qu_name``,
    ``to_qu_name_plural``, ``factor`` (float) and ``path`` (``/a/b/…/``),
    sorted by product, from, to.

    Basis: ``app/migrations/0232.sql`` (the last definition of the view):
    1. the closure of general conversions (``product_id`` NULL), pruned when a
       direct general conversion of the same pair exists, shortest kept;
    2. the closure of product conversions plus a 1.0 stock-unit-to-itself
       conversion per product, pruned likewise, shortest kept;
    3. general closure pairs whose ``from`` or ``to`` equals the ``to`` unit of
       a product pair are added to that product (path ``/from/to/``) unless the
       product already has the pair;
    4. the closure of that set per product, shortest kept, joined to existing
       units (pairs with a missing unit are dropped).
    Read by the triggers ``products_default_qu_conversions`` (0231),
    ``cascade_change_qu_id_stock`` (0207) and ``recipes_pos_qu_id_default``
    (0202), and copied into the cache table by the triggers of 0225.
    """
    units = {u["id"]: u for u in quantity_units}

    # 1. general conversions
    defaults = [(c["from_qu_id"], c["to_qu_id"], float(c["factor"])) for c in conversions if c.get("product_id") is None]
    default_pairs = {(f, t) for f, t, _ in defaults}
    by_from = {}
    for f, t, x in defaults:
        by_from.setdefault(f, []).append((None, f, t, x))
    base = [(1, None, f, t, x, "/%s/%s/" % (f, t)) for f, t, x in defaults]
    dc = _closure(
        base,
        lambda c: by_from.get(c[3], []),
        lambda c, s: (c[2], s[2]) in default_pairs,
    )
    default_closure = _first_by_depth(dc, lambda r: (r[2], r[3]))

    # 2. product conversions and the stock unit identity
    pconv = []
    seen = set()
    for c in conversions:
        if c.get("product_id") is not None:
            row = (c["product_id"], c["from_qu_id"], c["to_qu_id"], float(c["factor"]))
            if row not in seen:
                seen.add(row)
                pconv.append(row)
    for p in products:
        row = (p["id"], p["qu_id_stock"], p["qu_id_stock"], 1.0)
        if row not in seen:
            seen.add(row)
            pconv.append(row)
    pconv_pairs = {(pid, f, t) for pid, f, t, _ in pconv}
    pconv_by = {}
    for pid, f, t, x in pconv:
        pconv_by.setdefault((pid, f), []).append((pid, f, t, x))
    base = [(1, pid, f, t, x, "/%s/%s/" % (f, t)) for pid, f, t, x in pconv]
    pc = _closure(
        base,
        lambda c: pconv_by.get((c[1], c[3]), []),
        lambda c, s: (c[1], c[2], s[2]) in pconv_pairs,
    )
    product_closure = _first_by_depth(pc, lambda r: (r[1], r[2], r[3]))

    # 3. reachable general conversions
    reachable = []
    for k, cd in product_closure.items():
        reachable.append((cd[1], cd[2], cd[3], cd[4], cd[5]))
    product_pairs = set(product_closure.keys())
    for k, cd in product_closure.items():
        for (df, dt), dcd in default_closure.items():
            if cd[3] == df or cd[3] == dt:
                if (cd[1], df, dt) not in product_pairs:
                    reachable.append((cd[1], df, dt, dcd[4], "/%s/%s/" % (df, dt)))
    reachable_distinct = {}
    for row in reachable:
        reachable_distinct.setdefault((row[0], row[1], row[2]), row)
    rd_pairs = set(reachable_distinct.keys())
    rd_by = {}
    for (pid, f, t), row in reachable_distinct.items():
        rd_by.setdefault((pid, f), []).append((pid, f, t, row[3]))

    # 4. final closure
    base = [(1, pid, f, t, row[3], row[4]) for (pid, f, t), row in reachable_distinct.items()]
    fc = _closure(
        base,
        lambda c: rd_by.get((c[1], c[3]), []),
        lambda c, s: (c[1], c[2], s[2]) in rd_pairs,
    )
    final = _first_by_depth(fc, lambda r: (r[1], r[2], r[3]))

    out = []
    for (pid, f, t), row in final.items():
        if f not in units or t not in units:
            continue
        out.append({
            "product_id": pid,
            "from_qu_id": f,
            "from_qu_name": units[f].get("name"),
            "from_qu_name_plural": units[f].get("name_plural"),
            "to_qu_id": t,
            "to_qu_name": units[t].get("name"),
            "to_qu_name_plural": units[t].get("name_plural"),
            "factor": row[4],
            "path": row[5],
        })
    out.sort(key=lambda r: (r["product_id"], r["from_qu_id"], r["to_qu_id"]))
    return out


def has_resolved(resolved_rows, product_id, from_qu_id=None, to_qu_id=None) -> bool:
    """True when ``resolved_rows`` (from ``resolve_conversions``) has a row of
    the product with the given units (``None`` = any).

    Basis: the ``EXISTS``/``ISNULL`` tests of ``app/migrations/0231.sql``,
    ``0207.sql#cascade_change_qu_id_stock`` and ``0202.sql#recipes_pos_qu_id_default``.
    """
    for r in resolved_rows:
        if r["product_id"] == product_id and (from_qu_id is None or r["from_qu_id"] == from_qu_id) and (to_qu_id is None or r["to_qu_id"] == to_qu_id):
            return True
    return False


def refresh_cache_for_units(cache_rows, resolved_rows, unit_ids):
    """Return the cache after the refresh the conversion triggers do: delete
    the cache rows whose path contains any of ``unit_ids`` and insert the
    resolved rows whose path contains any of them (new rows have no ``id``;
    the caller numbers them).

    Basis: ``app/migrations/0225.sql#quantity_unit_conversions_INS``,
    ``#quantity_unit_conversions_UPD`` (units NEW.from, NEW.to),
    ``#quantity_unit_conversions_DEL`` (OLD.from, OLD.to).
    """
    keep = [r for r in cache_rows if not any(_has_unit(r["path"], u) for u in unit_ids)]
    add = [dict(r) for r in resolved_rows if any(_has_unit(r["path"], u) for u in unit_ids)]
    return keep + add


def refresh_cache_for_product(cache_rows, resolved_rows, product_id, deleted: bool = False):
    """Return the cache after a product add/change (replace the product's rows
    by its resolved rows) or delete (``deleted=True``: only remove them).

    Basis: ``app/migrations/0225.sql#products_INS``, ``#products_UPD``,
    ``#products_DELETE``.
    """
    keep = [r for r in cache_rows if r["product_id"] != product_id]
    if deleted:
        return keep
    return keep + [dict(r) for r in resolved_rows if r["product_id"] == product_id]


def cached_factor(cache_rows, product_id, from_qu_id, to_qu_id):
    """Return the cached factor (float) for the product and unit pair, or
    None when the cache has no such row.

    Basis: the lookups ``cache__quantity_unit_conversions_resolved()->where(
    'product_id = :1 AND from_qu_id = :2 AND to_qu_id = :3')`` in
    ``app/services/StockService.php#ConsumeProduct``, ``#OpenProduct``,
    ``#MergeProducts``, ``#GetShoppinglistInPrintableStrings`` and
    ``app/services/RecipesService.php#AddNotFulfilledProductsToShoppingList``.
    """
    for r in cache_rows:
        if r["product_id"] == product_id and r["from_qu_id"] == from_qu_id and r["to_qu_id"] == to_qu_id:
            return float(r["factor"])
    return None
