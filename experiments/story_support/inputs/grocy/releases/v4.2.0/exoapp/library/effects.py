"""Effects outside the database of Grocy v4.2.0: label webhooks, Grocycodes,
the thermal printer and the file storage. Standard library only.
"""

import json
import os
import pprint
import socket
import sys
import urllib.parse
import urllib.request
from datetime import datetime

# ---------------------------------------------------------------------------
# Label printer webhook
# ---------------------------------------------------------------------------


def _form_pairs(args, prefix=None):
    """PHP ``http_build_query`` flattening (``a[b]=…``) used by Guzzle
    ``form_params``; booleans become 1/0 as PHP does."""
    pairs = []
    items = args.items() if isinstance(args, dict) else enumerate(args)
    for k, v in items:
        key = "%s[%s]" % (prefix, k) if prefix is not None else str(k)
        if isinstance(v, (dict, list, tuple)):
            pairs.extend(_form_pairs(v, key))
        elif v is None:
            continue
        elif isinstance(v, bool):
            pairs.append((key, "1" if v else "0"))
        else:
            pairs.append((key, str(v)))
    return pairs


def run_webhook(url: str, args: dict, as_json: bool = False, timeout: float = 2.0) -> None:
    """POST ``args`` to ``url`` (form fields, or JSON when ``as_json``) with a
    2 second timeout, after writing ``Running Webhook: <url>`` and the
    arguments to stderr.

    Basis: ``app/helpers/WebhookRunner.php#run`` called with
    ``LABEL_PRINTER_WEBHOOK``, ``LABEL_PRINTER_HOOK_JSON`` and the label data
    (``product`` or ``chore``/``battery``/``recipe`` name, ``grocycode``,
    optional ``due_date``, merged with ``LABEL_PRINTER_PARAMS``) by
    ``app/services/StockService.php#AddProduct``, ``#OpenProduct``,
    ``#TransferProduct`` and the ``…PrintLabel`` endpoints. The PHP code
    catches ``RequestException`` from a misspelled namespace, so a failed
    request (network error or HTTP error status) propagates to the action;
    this function lets the error propagate too (questions file, item 31).
    """
    sys.stderr.write("Running Webhook: " + url + "\n" + pprint.pformat(args) + "\n")
    if as_json:
        data = json.dumps(args).encode("utf-8")
        headers = {"Content-Type": "application/json"}
    else:
        data = urllib.parse.urlencode(_form_pairs(args)).encode("utf-8")
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp.read()


# ---------------------------------------------------------------------------
# Grocycode
# ---------------------------------------------------------------------------

GROCYCODE_TYPES = ("p", "b", "c", "r")


def grocycode(kind: str, object_id, extra=()) -> str:
    """``grcy:<kind>:<id>[:<extra>…]``; kind ``p`` product, ``b`` battery,
    ``c`` chore, ``r`` recipe (product labels of stock entries add the
    ``stock_id``).

    Basis: ``app/helpers/Grocycode.php#__toString``, ``#setFromData``.
    """
    if kind not in GROCYCODE_TYPES:
        raise ValueError("Unknown Grocycode type")
    return ":".join(["grcy", kind, str(object_id)] + [str(x) for x in extra])


def parse_grocycode(code: str):
    """``{'type', 'id', 'extra'}`` of a Grocycode, or None when ``code`` is
    not one (first part not ``grcy`` or unknown type).

    Basis: ``app/helpers/Grocycode.php#setFromCode``, ``#Validate``; used by
    ``app/services/StockService.php#GetProductIdFromBarcode`` (only type
    ``p`` accepted there; the first extra part is the stock id for consume,
    open and transfer by barcode).
    """
    parts = code.split(":")
    if len(parts) < 2 or parts[0] != "grcy" or parts[1] not in GROCYCODE_TYPES:
        return None
    return {"type": parts[1], "id": parts[2] if len(parts) > 2 else None, "extra": parts[3:]}


# ---------------------------------------------------------------------------
# Thermal printer (ESC/POS)
# ---------------------------------------------------------------------------

ESC = b"\x1b"
GS = b"\x1d"


def _escpos_document(lines, print_header: bool, now: datetime = None) -> bytes:
    out = bytearray(ESC + b"@")  # initialize (Printer constructor)
    if print_header:
        now = now or datetime.now()
        out += ESC + b"a\x01"          # justify center
        out += ESC + b"!\x20"          # print mode double width
        out += GS + b"!\x33"           # text size 4 x 4
        out += GS + b"B\x01"           # reverse colours on
        out += b"Grocy"
        out += ESC + b"a\x00"          # justify left
        out += GS + b"!\x00"           # text size 1 x 1
        out += GS + b"B\x00"           # reverse colours off
        out += ESC + b"d\x02"          # feed 2
        out += now.strftime("%d/%m/%Y %H:%M").encode("utf-8")
        out += ESC + b"!\x00"          # print mode reset
        out += ESC + b"d\x02"          # feed 2
    for line in lines:
        out += line.encode("utf-8", "replace")
        out += b"\n"                   # feed 1
    out += ESC + b"d\x03"              # feed 3
    out += GS + b"VA\x03"              # full cut after 3 lines
    return bytes(out)


def print_thermal(lines, print_header: bool, is_network: bool, ip: str = "127.0.0.1", port: int = 9100,
                  connector: str = "/dev/usb/lp0") -> dict:
    """Print the shopping list lines on an ESC/POS receipt printer, over TCP
    (``TPRINTER_IS_NETWORK_PRINTER``, ``TPRINTER_IP``, ``TPRINTER_PORT``) or by
    writing to a device file (``TPRINTER_CONNECTOR``); returns
    ``{'result': 'OK'}``. Connection errors propagate.

    Basis: ``app/services/PrintService.php#printShoppingList``,
    ``#printHeader`` (header: "Grocy" centred, large, reversed, then the date
    ``d/m/Y H:i``), ``app/controllers/PrintApiController.php`` (lines from
    ``stock.shopping_list_printable_lines``). The byte sequences follow
    mike42/escpos-php commands.
    """
    doc = _escpos_document(lines, print_header)
    if is_network:
        with socket.create_connection((ip, int(port)), timeout=10) as sock:
            sock.sendall(doc)
    else:
        with open(connector, "wb") as fh:
            fh.write(doc)
    return {"result": "OK"}


# ---------------------------------------------------------------------------
# File storage
# ---------------------------------------------------------------------------

FILE_GROUPS = ("equipmentmanuals", "recipepictures", "productpictures", "userfiles", "userpictures")


def file_path(storage_root: str, group: str, file_name: str) -> str:
    """``<storage_root>/<group>/<file_name>``, creating the group folder.

    Basis: ``app/services/FilesService.php#GetFilePath`` (storage root
    ``data/storage``, plus ``/<locale>`` in demo and prerelease mode).
    """
    folder = os.path.join(storage_root, group)
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, file_name)


def store_file(storage_root: str, group: str, file_name: str, data: bytes) -> None:
    """Create the file; FileExistsError when it already exists.

    Basis: ``app/controllers/FilesApiController.php#UploadFile`` (``fopen``
    mode ``xb``, written in 1 MB chunks; ``files.C1``, ``files.R2``). The
    caller checks the group and ``ids.is_valid_file_name`` first.
    """
    if group not in FILE_GROUPS:
        raise ValueError("Invalid file group")
    with open(file_path(storage_root, group, file_name), "xb") as fh:
        for i in range(0, len(data), 1048576):
            fh.write(data[i:i + 1048576])


def _is_image(path: str) -> bool:
    """Stand-in for PHP ``getimagesize() !== false``: recognises the common
    picture signatures (JPEG, PNG, GIF, WebP, BMP, TIFF, ICO)."""
    with open(path, "rb") as fh:
        head = fh.read(16)
    return (head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or head[:6] in (b"GIF87a", b"GIF89a")
            or (head[:4] == b"RIFF" and head[8:12] == b"WEBP") or head[:2] == b"BM"
            or head[:4] in (b"II*\x00", b"MM\x00*") or head[:4] == b"\x00\x00\x01\x00")


def delete_file(storage_root: str, group: str, file_name: str) -> None:
    """Delete the file when it exists; for pictures also every
    ``<name without extension>__downscaledto*`` file of the group.

    Basis: ``app/services/FilesService.php#DeleteFile`` (``files.C2``).
    """
    path = file_path(storage_root, group, file_name)
    if not os.path.exists(path):
        return
    if _is_image(path):
        stem = os.path.splitext(os.path.basename(path))[0]
        folder = os.path.dirname(path)
        for other in os.listdir(folder):
            if other.startswith(stem + "__downscaledto"):
                os.unlink(os.path.join(folder, other))
    os.unlink(path)
