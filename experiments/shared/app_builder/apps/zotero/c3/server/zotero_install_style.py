"""`zotero_install_style` · server: follows zotero.styleInstalls. For a row with no outcome it downloads url (`web.fetch`) and
checks that it is a CSL style: XML in the CSL namespace whose `<info>` has an id and a title. A dependent style also needs its
parent style (the `<link rel="independent-parent">`) in zotero.csl. It then adds the zotero.csl row (cslID the style's id, title,
updated the style's `<updated>` text, csl the XML) or replaces the row that has the same cslID, and writes cslID and status
`installed`. A check or a download that fails writes `failed` and the reason.
"""
from __future__ import annotations

import base64
from typing import Any
from xml.etree import ElementTree as ET

import _common as C

PENDING = "t.status IS NULL"
NS = "http://purl.org/net/xbiblio/csl"


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    return C.failed_row(reason)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    answer = C.outside("web", "fetch", url=row["url"])
    if int(answer.get("status") or 0) >= 400 or answer.get("content") is None:
        raise C.Refused(f"the address answered {answer.get('status') or 'nothing'}, not a file")
    xml = base64.b64decode(answer["content"]).decode("utf-8", "replace")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise C.Refused(f"the file is not a CSL style: {e}") from None
    info = root.find(f"{{{NS}}}info")
    if root.tag != f"{{{NS}}}style" or info is None:
        raise C.Refused("the file is not a CSL style")
    text = lambda tag: (info.findtext(f"{{{NS}}}{tag}") or "").strip()  # noqa: E731
    csl_id, title = text("id"), text("title")
    if not csl_id or not title:
        raise C.Refused("the file is not a CSL style: its info has no id or title")
    for link in info.findall(f"{{{NS}}}link"):
        if link.get("rel") == "independent-parent":
            parent = link.get("href")
            if C.one(db, f'SELECT 1 AS n FROM {db.base}.csl WHERE "cslID" = %s', [parent]) is None:
                raise C.Refused(f"its parent style {parent} is not installed")
    also = [(f'DELETE FROM {db.base}.csl WHERE "cslID" = %s', [csl_id]),
            (f'INSERT INTO {db.base}.csl ("cslID", "updated", "title", "csl") VALUES (%s, %s, %s, %s)',
             [csl_id, text("updated"), title, xml])]
    return C.done(also, cslID=csl_id, status="installed")
