"""External barcode lookup of Grocy v2.1.0 (commit e69346089472): products.C4.

The app loads data/plugins/<STOCK_BARCODE_LOOKUP_PLUGIN>.php, a class
extending BaseBarcodeLookupPlugin, and calls its Lookup. Here a plugin is a
callable plugin(barcode, locations, quantity_units) returning a dict or None.
Rows are dicts keyed by the state schema's column names. Standard library
only. Paths are relative to the app repository.
"""

import random

NEEDED_PROPERTIES = ('name', 'location_id', 'qu_id_purchase', 'qu_id_stock', 'qu_factor_purchase_to_stock', 'barcode')


def _has_id(rows, row_id):
    for r in rows:
        try:
            if float(r.get('id')) == float(row_id):
                return True
        except (TypeError, ValueError):
            if str(r.get('id')) == str(row_id):
                return True
    return False


def _is_numeric(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    try:
        float(str(value).strip())
        return str(value).strip() != ''
    except ValueError:
        return False


def validate_plugin_output(output, locations: list, quantity_units: list):
    """The checks Lookup makes on a plugin's answer; returns it or raises.

    None passes through (nothing found). Otherwise it must be a dict that is
    not a plain list-like 0..n-1 index ("must be an associative array"), must
    have name, location_id, qu_id_purchase, qu_id_stock,
    qu_factor_purchase_to_stock and barcode, its location_id must be an id
    of grocy.locations and both qu ids ids of grocy.quantity_units, and the
    factor must be non-empty and numeric. The messages are the app's,
    including its "Location ... is not a valid quantity unit id" wording.
    basis: helpers/BaseBarcodeLookupPlugin.php#Lookup.
    """
    if output is None:
        return None
    if not isinstance(output, dict):
        raise ValueError('Plugin output must be an associative array')
    if list(output.keys()) == list(range(len(output))):
        raise ValueError('Plugin output must be an associative array')
    for prop in NEEDED_PROPERTIES:
        if prop not in output:
            raise ValueError('Plugin output does not provide needed property %s' % prop)
    if not _has_id(locations, output['location_id']):
        raise ValueError('Location %s is not a valid location id' % output['location_id'])
    if not _has_id(quantity_units, output['qu_id_purchase']):
        raise ValueError('Location %s is not a valid quantity unit id' % output['qu_id_purchase'])
    if not _has_id(quantity_units, output['qu_id_stock']):
        raise ValueError('Location %s is not a valid quantity unit id' % output['qu_id_stock'])
    factor = output['qu_factor_purchase_to_stock']
    if factor in (None, '', 0, '0', False) or not _is_numeric(factor):
        raise ValueError('Quantity unit factor is empty or not a number')
    return output


def demo_barcode_lookup(barcode, locations: list, quantity_units: list, rnd=None):
    """The shipped DemoBarcodeLookupPlugin (the default plugin).

    'x' finds nothing (None); 'e' fails with the plugin's demo error; any
    other barcode (also None, which is what the API passes) gives a product
    named 'LookedUpProduct_' + 5 random alphanumerics in the first location
    and the first quantity unit, factor 1, with that barcode.
    basis: data/plugins/DemoBarcodeLookupPlugin.php#ExecuteLookup.
    """
    if barcode == 'x':
        return None
    if barcode == 'e':
        raise RuntimeError('This is the error message from the plugin...')
    rnd = rnd or random.Random()
    chars = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
    first_location = locations[0].get('id') if locations else None
    first_unit = quantity_units[0].get('id') if quantity_units else None
    return {'name': 'LookedUpProduct_' + ''.join(rnd.choice(chars) for _ in range(5)),
            'location_id': first_location, 'qu_id_purchase': first_unit, 'qu_id_stock': first_unit,
            'qu_factor_purchase_to_stock': 1, 'barcode': barcode}


def external_barcode_lookup(barcode, add_found_product: bool, plugin, locations: list,
                            quantity_units: list, insert_product):
    """GET /api/stock/barcodes/external-lookup: look up and optionally add (products.C4).

    Runs the plugin, checks its answer (validate_plugin_output) and, when
    something was found and add_found_product is True (query add=true),
    inserts the answer as a grocy.products row through
    insert_product(row) -> new id and returns the answer with 'id' added.
    Errors of the plugin or the checks are the API's 400 message. The app
    passes barcode None (it reads a route argument that does not exist).
    basis: services/StockService.php#ExternalBarcodeLookup; controllers/StockApiController.php#ExternalBarcodeLookup.
    """
    output = validate_plugin_output(plugin(barcode, locations, quantity_units), locations, quantity_units)
    if output is not None and add_found_product is True:
        new_id = insert_product(dict(output))
        output = dict(output, id=new_id)
    return output
