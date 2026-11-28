"""External barcode lookup of Grocy v2.5.0 (the configured plugin in data/plugins)."""

import random as _random

from . import auth
from . import phpsem

REQUIRED = ("name", "location_id", "qu_id_purchase", "qu_id_stock", "qu_factor_purchase_to_stock", "barcode")


def validate_plugin_output(output, locations, quantity_units):
    """BaseBarcodeLookupPlugin::Lookup's checks of a plugin's answer.

    None passes through (nothing found). Otherwise the answer must be a dict holding name,
    location_id, qu_id_purchase, qu_id_stock, qu_factor_purchase_to_stock and barcode; location_id
    must be an existing location, both unit ids existing quantity units, and the factor non-empty
    and numeric. Raises ValueError with the app's message.
    Basis: helpers/BaseBarcodeLookupPlugin.php#Lookup.
    """
    if output is None:
        return None
    if not isinstance(output, dict):
        raise ValueError("Plugin output must be an associative array")
    for prop in REQUIRED:
        if prop not in output:
            raise ValueError("Plugin output does not provide needed property %s" % prop)
    if not any(phpsem.php_loose_eq(l.get("id"), output["location_id"]) for l in locations):
        raise ValueError("Location %s is not a valid location id" % output["location_id"])
    for key in ("qu_id_purchase", "qu_id_stock"):
        if not any(phpsem.php_loose_eq(q.get("id"), output[key]) for q in quantity_units):
            raise ValueError("Location %s is not a valid quantity unit id" % output[key])
    factor = output["qu_factor_purchase_to_stock"]
    if phpsem.php_empty(factor) or not phpsem.php_is_numeric(factor):
        raise ValueError("Quantity unit factor is empty or not a number")
    return output


def demo_lookup(barcode, locations, quantity_units, rng=_random):
    """DemoBarcodeLookupPlugin (the default plugin): 'x' finds nothing, 'e' fails, anything else returns a made-up product.

    The made-up product: name 'LookedUpProduct_' + 5 random characters, the first location and the
    first quantity unit (for both units), factor 1, the barcode itself.
    Basis: data/plugins/DemoBarcodeLookupPlugin.php#ExecuteLookup; config-dist.php (STOCK_BARCODE_LOOKUP_PLUGIN).
    """
    if barcode == "x":
        return None
    if barcode == "e":
        raise ValueError("This is the error message from the plugin...")
    return {
        "name": "LookedUpProduct_" + auth.random_string(5, rng),
        "location_id": locations[0].get("id"),
        "qu_id_purchase": quantity_units[0].get("id"),
        "qu_id_stock": quantity_units[0].get("id"),
        "qu_factor_purchase_to_stock": 1,
        "barcode": barcode,
    }


def external_lookup(barcode, add_found_product, plugin, locations, quantity_units):
    """GET /api/stock/barcodes/external-lookup: run the plugin, check its answer, and with add=true return the product row to insert.

    `plugin` is a callable(barcode, locations, quantity_units) -> dict|None (demo_lookup for the
    default config). Returns (answer, row_to_insert_or_None); the app inserts the row as-is into
    products and adds the new id to the answer.
    Basis: services/StockService.php#ExternalBarcodeLookup; controllers/StockApiController.php#ExternalBarcodeLookup.
    """
    answer = validate_plugin_output(plugin(barcode, locations, quantity_units), locations, quantity_units)
    if answer is not None and add_found_product:
        return answer, dict(answer)
    return answer, None
