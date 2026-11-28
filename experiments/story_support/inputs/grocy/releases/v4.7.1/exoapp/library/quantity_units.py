"""Quantity unit conversion resolution of Grocy v4.7.1.

Standard library only. Rows are dicts with the stored column names.
"""


def _closure(base_rows, key_fn, direct_keys):
    """Breadth-first closure of conversion rows.

    base_rows: dicts with product_id, from_qu_id, to_qu_id, factor.
    Returns every (depth, row with path) like the recursive CTEs: a row is extended
    by a base row of the same product whose from equals its to, when the new to is
    not yet on the path and no base row already converts directly from the start
    to the new to.
    """
    level = []
    for r in base_rows:
        level.append(dict(r, depth=1, path=f"/{r['from_qu_id']}/{r['to_qu_id']}/"))
    out = list(level)
    by_from = {}
    for r in base_rows:
        by_from.setdefault((r.get('product_id'), r['from_qu_id']), []).append(r)
    while level:
        nxt = []
        for c in level:
            for s in by_from.get((c.get('product_id'), c['to_qu_id']), []):
                if f"/{s['to_qu_id']}/" in c['path']:
                    continue
                if key_fn(c.get('product_id'), c['from_qu_id'], s['to_qu_id']) in direct_keys:
                    continue
                nxt.append({
                    'product_id': c.get('product_id'),
                    'from_qu_id': c['from_qu_id'],
                    'to_qu_id': s['to_qu_id'],
                    'factor': c['factor'] * s['factor'],
                    'path': c['path'] + f"{s['to_qu_id']}/",
                    'depth': c['depth'] + 1,
                })
        out.extend(nxt)
        level = nxt
    return out


def _distinct_shallowest(rows):
    best = {}
    for r in rows:
        k = (r.get('product_id'), r['from_qu_id'], r['to_qu_id'])
        if k not in best or r.get('depth', 1) < best[k].get('depth', 1):
            best[k] = r
    return best


def resolve_conversions(conversions, products, quantity_units):
    """All conversions usable for each product, as the view quantity_unit_conversions_resolved.

    conversions: grocy.quantity_unit_conversions rows; products: grocy.products rows
    (id, qu_id_stock); quantity_units: grocy.quantity_units rows (id, name, name_plural).
    Returns dicts product_id, from_qu_id, from_qu_name, from_qu_name_plural, to_qu_id,
    to_qu_name, to_qu_name_plural, factor, path. Product-specific conversions (and the
    1:1 stock-unit-to-itself conversion of every product) win over default ones
    (product_id NULL); chains are followed without cycles; for each (product, from, to)
    the shortest chain is used. Rows whose units do not exist are dropped.

    Basis: migrations/0232.sql#quantity_unit_conversions_resolved (CTEs default_closure,
    product_closure, product_reachable, closure_final); also the cache fill of
    migrations/0225.sql.
    """
    units = {u['id']: u for u in quantity_units}

    default_base = [dict(c, product_id=None) for c in conversions if c.get('product_id') is None]
    default_keys = {(None, c['from_qu_id'], c['to_qu_id']) for c in default_base}
    default_closure = _distinct_shallowest(
        _closure(default_base, lambda p, f, t: (None, f, t), default_keys))

    product_base = [dict(c) for c in conversions if c.get('product_id') is not None]
    product_base += [{'product_id': p['id'], 'from_qu_id': p['qu_id_stock'],
                      'to_qu_id': p['qu_id_stock'], 'factor': 1.0} for p in products]
    product_keys = {(c['product_id'], c['from_qu_id'], c['to_qu_id']) for c in product_base}
    product_closure = _distinct_shallowest(
        _closure(product_base, lambda p, f, t: (p, f, t), product_keys))

    reachable = dict(product_closure)
    for (pid, _f, cd_to), _cd in product_closure.items():
        for (_n, d_from, d_to), d in default_closure.items():
            if cd_to == d_from or cd_to == d_to:
                k = (pid, d_from, d_to)
                if k not in product_closure and k not in reachable:
                    reachable[k] = {'product_id': pid, 'from_qu_id': d_from, 'to_qu_id': d_to,
                                    'factor': d['factor'], 'path': f'/{d_from}/{d_to}/', 'depth': 1}
    reach_rows = [dict(r, depth=1) for r in reachable.values()]
    reach_keys = set(reachable.keys())
    final = _distinct_shallowest(_closure_from(reach_rows, reach_keys))

    out = []
    for (pid, f, t), r in sorted(final.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        if f not in units or t not in units:
            continue
        out.append({
            'product_id': pid,
            'from_qu_id': f, 'from_qu_name': units[f].get('name'),
            'from_qu_name_plural': units[f].get('name_plural'),
            'to_qu_id': t, 'to_qu_name': units[t].get('name'),
            'to_qu_name_plural': units[t].get('name_plural'),
            'factor': r['factor'], 'path': r['path'],
        })
    return out


def _closure_from(rows, keys):
    """closure_final: extend reachable rows by reachable rows of the same product."""
    by_from = {}
    for r in rows:
        by_from.setdefault((r['product_id'], r['from_qu_id']), []).append(r)
    out = list(rows)
    level = list(rows)
    while level:
        nxt = []
        for c in level:
            for s in by_from.get((c['product_id'], c['to_qu_id']), []):
                if f"/{s['to_qu_id']}/" in c['path']:
                    continue
                if (c['product_id'], c['from_qu_id'], s['to_qu_id']) in keys:
                    continue
                nxt.append({'product_id': c['product_id'], 'from_qu_id': c['from_qu_id'],
                            'to_qu_id': s['to_qu_id'], 'factor': c['factor'] * s['factor'],
                            'path': c['path'] + f"{s['to_qu_id']}/", 'depth': c['depth'] + 1})
        out.extend(nxt)
        level = nxt
    return out


def conversion_factor(resolved, product_id, from_qu_id, to_qu_id):
    """Factor of the resolved conversion of a product, or None when there is none.

    Used with the cache table grocy.cache__quantity_unit_conversions_resolved (factor
    stored as text, returned as float). Basis: services/StockService.php#MergeProducts,
    #ConsumeProduct, #OpenProduct, #GetShoppinglistInPrintableStrings;
    services/RecipesService.php#AddNotFulfilledProductsToShoppingList.
    """
    for r in resolved:
        if r['product_id'] == product_id and r['from_qu_id'] == from_qu_id and r['to_qu_id'] == to_qu_id:
            return float(r['factor'])
    return None


def inverse_conversion(row):
    """The inverse row the app inserts after a conversion insert: units swapped,
    factor 1/factor (factor NULL counts as 1); factor 0 gives None (SQL NULL),
    which the NOT NULL column refuses.

    Basis: migrations/0225.sql#quantity_unit_conversions_INS.
    """
    factor = row.get('factor')
    factor = 1 if factor is None else factor
    return {'from_qu_id': row['to_qu_id'], 'to_qu_id': row['from_qu_id'],
            'factor': None if factor == 0 else 1 / factor, 'product_id': row.get('product_id')}
