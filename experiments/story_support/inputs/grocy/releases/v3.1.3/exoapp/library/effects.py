"""Effects outside the state that Grocy v3.1.3 performs, and value formats they use.

Label printer webhook (helpers/WebhookRunner.php), grocycodes
(helpers/Grocycode.php), the ESC/POS thermal printer (services/PrintService.php),
stored files (services/FilesService.php, controllers/FilesApiController.php)
and the barcode lookup plugin contract (helpers/BaseBarcodeLookupPlugin.php,
data/plugins/DemoBarcodeLookupPlugin.php). Standard library only.
"""

from __future__ import annotations

import datetime as _dt
import json as _json
import os as _os
import re as _re
import secrets as _secrets
import socket as _socket
import sys as _sys
import urllib.parse as _parse
import urllib.request as _request

try:
    from .state import GrocyError, cfg
except ImportError:
    from state import GrocyError, cfg

FILE_GROUPS = ("equipmentmanuals", "recipepictures", "productpictures", "userfiles", "userpictures")
GROCYCODE_TYPES = ("p", "b", "c")   # product, battery, chore


# ---------------------------------------------------------------- webhook

def _form_pairs(data, prefix=None):
    pairs = []
    for k, v in data.items():
        key = k if prefix is None else "%s[%s]" % (prefix, k)
        if isinstance(v, dict):
            pairs.extend(_form_pairs(v, key))
        elif isinstance(v, (list, tuple)):
            pairs.extend(_form_pairs({str(i): x for i, x in enumerate(v)}, key))
        elif isinstance(v, bool):
            pairs.append((key, "1" if v else "0"))
        else:
            pairs.append((key, "" if v is None else str(v)))
    return pairs


def run_webhook(url, data, as_json=False, timeout=2.0) -> None:
    """POST `data` to the label printer webhook, as JSON or as form fields, with a 2 s timeout.

    Basis: helpers/WebhookRunner.php#run (Guzzle, `json` or `form_params`).
    It logs "Running Webhook: <url>" to stderr first. Its catch names a
    class that does not exist (`GuzzleHttp\\ExceptionRequestException`), so a
    failing request is not caught: the error propagates and the booking that
    called it fails after its rows were written; this function raises too.
    """
    print("Running Webhook: %s\n%s" % (url, data), file=_sys.stderr)
    if as_json:
        body = _json.dumps(data).encode("utf-8")
        headers = {"Content-Type": "application/json"}
    else:
        body = _parse.urlencode(_form_pairs(data)).encode("utf-8")
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
    req = _request.Request(url, data=body, headers=headers, method="POST")
    with _request.urlopen(req, timeout=timeout) as resp:
        resp.read()


# ---------------------------------------------------------------- grocycode / labels

def grocycode(type_code, object_id, extra_data=()) -> str:
    """`grcy:<type>:<id>[:<extra>…]`. Basis: helpers/Grocycode.php#__toString, #setFromData."""
    if type_code not in GROCYCODE_TYPES:
        raise ValueError("Unknown grocycode type")
    return ":".join(["grcy", type_code, str(object_id)] + [str(x) for x in extra_data])


def parse_grocycode(code):
    """(type, id, extra list) of a grocycode; ValueError when not one.

    Basis: helpers/Grocycode.php#setFromCode, #Validate — the first part
    must be `grcy` and the second one of p, b, c; the id may be missing.
    """
    parts = str(code).split(":")
    if parts[0] != "grcy":
        raise ValueError("Not a grocycode")
    if len(parts) < 2 or parts[1] not in GROCYCODE_TYPES:
        raise ValueError("Unknown grocycode type")
    return parts[1], (parts[2] if len(parts) > 2 else None), parts[3:]


def label_webhook_data(name, object_id, stock_id=None, due_date=None, *, params=None, kind="product",
                       due_date_label="DD") -> dict:
    """Fields sent to the label printer for a product, stock entry, chore or battery.

    Basis: services/StockService.php#AddProduct lines 222–236;
    controllers/StockApiController.php#ProductPrintLabel, #StockEntryPrintLabel;
    ChoresApiController.php#ChorePrintLabel; BatteriesApiController.php#BatteryPrintLabel —
    {kind: name, grocycode: …} merged with LABEL_PRINTER_PARAMS (params win
    on equal keys), plus due_date "DD: <date>" (localized label) when given.
    """
    type_code = {"product": "p", "chore": "c", "battery": "b"}[kind]
    data = {kind: name, "grocycode": grocycode(type_code, object_id, [stock_id] if stock_id else [])}
    data.update(params or {})
    if due_date is not None:
        data["due_date"] = "%s: %s" % (due_date_label, due_date)
    return data


# ---------------------------------------------------------------- thermal printer

ESC, GS = b"\x1b", b"\x1d"


def thermal_bytes(lines, print_header, now: _dt.datetime) -> bytes:
    """ESC/POS bytes of a shopping list print.

    Basis: services/PrintService.php#printShoppingList, #printHeader with
    mike42/escpos-php: initialize; optional header "grocy" centred, double
    width, 4×4 size, reversed, then two feeds, "d/m/Y H:i", two feeds; each
    line followed by a feed; three feeds; full cut.
    """
    out = bytearray(ESC + b"@")
    if print_header:
        out += ESC + b"a\x01" + ESC + b"!\x20" + GS + b"!\x33" + GS + b"B\x01" + b"grocy"
        out += ESC + b"a\x00" + GS + b"!\x00" + GS + b"B\x00" + ESC + b"d\x02"
        out += now.strftime("%d/%m/%Y %H:%M").encode("ascii") + ESC + b"!\x00" + ESC + b"d\x02"
    for line in lines:
        out += str(line).encode("utf-8", "replace") + b"\n"
    out += ESC + b"d\x03" + GS + b"VA\x03"
    return bytes(out)


def print_thermal(lines, print_header=True, *, config=None, now=None) -> dict:
    """Send a shopping list to the thermal printer (network or local device).

    Basis: services/PrintService.php#printShoppingList, #getPrinterHandle
    (TPRINTER_IS_NETWORK_PRINTER, TPRINTER_IP, TPRINTER_PORT, TPRINTER_CONNECTOR);
    returns {"result": "OK"}; connection errors raise "Unable to connect to printer".
    """
    data = thermal_bytes(lines, print_header, now or _dt.datetime.now())
    try:
        if cfg(config, "TPRINTER_IS_NETWORK_PRINTER"):
            with _socket.create_connection((cfg(config, "TPRINTER_IP"), int(cfg(config, "TPRINTER_PORT")))) as s:
                s.sendall(data)
        else:
            with open(cfg(config, "TPRINTER_CONNECTOR"), "wb") as f:
                f.write(data)
    except OSError as ex:
        raise GrocyError("Unable to connect to printer") from ex
    return {"result": "OK"}


# ---------------------------------------------------------------- files

_FILE_NAME = _re.compile(r"^[^/?*;:{}\\]+\.[^/?*;:{}\\]+$")


def is_valid_file_name(file_name) -> bool:
    """Basis: helpers/extensions.php#IsValidFileName."""
    return isinstance(file_name, str) and _FILE_NAME.match(file_name) is not None


def random_file_name(original_name) -> str:
    """Name the edit screens give an uploaded picture or manual: random letters + cleaned name.

    Basis: public/viewjs/productform.js line 98, recipeform.js, userform.js,
    equipmentform.js (Math.random().toString(36) twice + CleanFileName).
    """
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyz"
    rnd = "".join(_secrets.choice(alphabet) for _ in range(20))
    return rnd + _re.sub(r"[^a-zA-Z0-9.\-_]", "_", str(original_name))


def _path(storage_root, group, file_name):
    if group not in FILE_GROUPS:
        raise GrocyError("Invalid file group")
    if not is_valid_file_name(file_name):
        raise GrocyError("Invalid filename")
    folder = _os.path.join(storage_root, group)
    _os.makedirs(folder, exist_ok=True)
    return folder, _os.path.join(folder, file_name)


def store_file(storage_root, group, file_name, data: bytes) -> None:
    """Write an uploaded file to `<storage>/<group>/<name>`, replacing one with that name (files.C1).

    Basis: controllers/FilesApiController.php#UploadFile; services/FilesService.php#GetFilePath.
    """
    _folder, path = _path(storage_root, group, file_name)
    with open(path, "wb") as f:
        f.write(data)


_IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM", b"II*\x00", b"MM\x00*", b"\x00\x00\x01\x00")


def _is_image(path) -> bool:
    with open(path, "rb") as f:
        head = f.read(16)
    return head.startswith(_IMAGE_MAGIC) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")


def delete_file(storage_root, group, file_name) -> None:
    """Delete a stored file and, for an image, its `<name>__downscaledto*` thumbnails (files.C2).

    Basis: services/FilesService.php#DeleteFile (image = getimagesize succeeds;
    here: a known image signature); a missing file is ignored.
    """
    folder, path = _path(storage_root, group, file_name)
    if not _os.path.exists(path):
        return
    if _is_image(path):
        stem = _os.path.splitext(file_name)[0]
        for other in _os.listdir(folder):
            if other.startswith(stem + "__downscaledto"):
                _os.remove(_os.path.join(folder, other))
    _os.remove(path)


# ---------------------------------------------------------------- barcode lookup

def validate_lookup_output(output, locations, quantity_units):
    """Check a lookup plugin's result as the base class does; None passes through.

    Basis: helpers/BaseBarcodeLookupPlugin.php#Lookup — a dict with name,
    location_id, qu_id_purchase, qu_id_stock, qu_factor_purchase_to_stock and
    barcode; ids must exist; the factor must be a non-empty number.
    """
    if output is None:
        return None
    if not isinstance(output, dict):
        raise GrocyError("Plugin output must be an associative array")
    for prop in ("name", "location_id", "qu_id_purchase", "qu_id_stock", "qu_factor_purchase_to_stock", "barcode"):
        if prop not in output:
            raise GrocyError("Plugin output does not provide needed property %s" % prop)
    if not any(str(l["id"]) == str(output["location_id"]) for l in locations):
        raise GrocyError("Location %s is not a valid location id" % output["location_id"])
    for key in ("qu_id_purchase", "qu_id_stock"):
        if not any(str(q["id"]) == str(output[key]) for q in quantity_units):
            raise GrocyError("Location %s is not a valid quantity unit id" % output[key])
    f = output["qu_factor_purchase_to_stock"]
    try:
        ok = f not in (None, "", 0, "0") and float(f) == float(f)
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise GrocyError("Quantity unit factor is empty or not a number")
    return output


def demo_barcode_lookup(barcode, locations, quantity_units):
    """The demo plugin: `x` → nothing found, `e` → error, else a product named LookedUpProduct_<5 random chars>.

    Basis: data/plugins/DemoBarcodeLookupPlugin.php#ExecuteLookup (first
    location, first quantity unit, factor 1).
    """
    if barcode == "x":
        return None
    if barcode == "e":
        raise GrocyError("This is the error message from the plugin...")
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    out = {"name": "LookedUpProduct_" + "".join(_secrets.choice(alphabet) for _ in range(5)),
           "location_id": locations[0]["id"], "qu_id_purchase": quantity_units[0]["id"],
           "qu_id_stock": quantity_units[0]["id"], "qu_factor_purchase_to_stock": 1, "barcode": barcode}
    return validate_lookup_output(out, locations, quantity_units)


def external_barcode_lookup(state, barcode, add_found_product, lookup=demo_barcode_lookup, *, now=None):
    """Look a barcode up and, with add, create the product and its barcode (products.C7).

    Basis: services/StockService.php#ExternalBarcodeLookup.
    """
    try:
        from .state import rows, insert
    except ImportError:
        from state import rows, insert
    result = lookup(barcode, rows(state, "locations"), rows(state, "quantity_units"))
    if result is not None and add_found_product:
        product = {k: v for k, v in result.items() if k != "barcode"}
        new = insert(state, "products", product, now)
        insert(state, "product_barcodes", {"product_id": new["id"], "barcode": result["barcode"]}, now)
        result = dict(result, id=new["id"])
    return result
