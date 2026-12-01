"""`process_image` · server: follows joplin.image_jobs (the state spec's App code).

A pending row: the source is the file at source_path (_jpc_files.locate) or the file of the attachment
source_resource_id (resources/<id>.<extension of the MIME type>, as `resource_path` gives it). What it is comes from
its first bytes: a PDF, or a PNG, JPEG or GIF image (_jpc_image, the standard library's codecs; a GIF is its first
frame). For a PDF the pages are those of pdf_pages (every page when NULL), in page order; a page the PDF does not have
fails the row. Rendering a PDF page needs a PDF renderer, which this server does not have: after the pages are
checked, a PDF source fails with an error that says so, writing nothing. To each image the crop is applied, then the
resize (one of width and height keeps the aspect ratio), and then by output: `file` writes output_path (several images:
`<name>-<page>.<extension>` beside it, the extension `png` or `jpg`), `resource` adds a resource per image and, with
note_id, appends the links to the note's body, `data_url` makes `data:` URLs. Everything is made before anything is
written, so a failed row has written no file and added no row. results holds, one per image in page order, the path
(as the row gave it), the resource id or the URL; the row is `done`, or `failed` with the error.

Choices where the entry is silent: the title of a resource made from an attachment is the attachment's title (its
file name without the extension), from a file the file's name without the extension, and `-<page>` follows for a PDF
page; a single image is written to output_path itself; the page numbers are taken sorted and without repeats.
"""
from __future__ import annotations

import json
import os
from typing import Any

from _common import Permanent, device, failed as _failed, insert, new_id, now_ms, resources_dir
from _jpc_files import locate
from _jpc_image import ImageError, Img, crop, data_url, decode, encode, resize, sniff, target_size
from _jpc_pdf import PdfError, page_numbers
from _joplin_items import resource_file_name, resource_markdown_tag

PENDING = "t.state = 'pending'"
MIME = {"png": "image/png", "jpg": "image/jpeg"}


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _source(row: dict[str, Any], db: Any) -> tuple[bytes, str]:
    """The source's bytes and the name (without extension) the made resources are titled after."""
    if row.get("source_path") is not None:
        path = str(row["source_path"])
        try:
            data = locate(path).read_bytes()
        except OSError as e:
            raise Permanent(f"Cannot read {path}") from e
        return data, os.path.splitext(os.path.basename(path))[0]
    rid = str(row["source_resource_id"])
    rows = db.query(f"SELECT title, mime FROM {db.base}.resources WHERE id = %s", [rid])
    if not rows:
        raise Permanent(f"Cannot find resource {rid}")
    path = resources_dir() / resource_file_name(rid, rows[0]["mime"])
    try:
        return path.read_bytes(), rows[0]["title"] or rid
    except OSError as e:
        raise Permanent(f"Cannot read the file of resource {rid}") from e


def _make(img: Img, crop_spec: Any, resize_spec: Any) -> Img:
    if crop_spec:
        try:
            img = crop(img, int(crop_spec["x"]), int(crop_spec["y"]), int(crop_spec["width"]), int(crop_spec["height"]))
        except (KeyError, TypeError, ValueError) as e:
            raise Permanent(f"The crop is not {{x, y, width, height}}: {crop_spec}") from e
    if resize_spec:
        w, h = target_size(img.width, img.height, resize_spec)
        img = resize(img, w, h)
    return img


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    data, name = _source(row, db)
    fmt = row.get("output_format") or "png"
    crop_spec, resize_spec = _json(row.get("crop")), _json(row.get("resize"))
    pages: list[int | None]
    try:
        if data[:5] == b"%PDF-" or b"%PDF-" in data[:1024]:
            count = page_numbers(data)
            wanted = _json(row.get("pdf_pages"))
            pages = sorted({int(p) for p in wanted}) if wanted is not None else list(range(1, count + 1))
            missing = [p for p in pages if p < 1 or p > count]
            if missing:
                raise Permanent(f"Page {missing[0]} is not in the PDF, which has {count} pages")
            raise Permanent("Cannot render the pages of a PDF: this server has no PDF renderer")
        if sniff(data) is None:
            raise Permanent("The source is not a PNG, JPEG or GIF image or a PDF file")
        pages = [None]
        images = [_make(decode(data), crop_spec, resize_spec)]
    except (ImageError, PdfError, ValueError, TypeError) as e:
        raise Permanent(f"Cannot read the source: {e}") from e

    encoded = [encode(img, fmt) for img in images]
    output = row["output"]
    results: list[str] = []
    also: list[tuple[str, list[Any]]] = []
    writes: list[tuple[Any, bytes]] = []
    if output == "file":
        base, _ext = os.path.splitext(str(row["output_path"]))
        for page, blob in zip(pages, encoded):
            path = str(row["output_path"]) if len(pages) == 1 else f"{base}-{page}.{fmt}"
            results.append(path)
            writes.append((device(path), blob))
    elif output == "data_url":
        results = [data_url(blob, fmt) for blob in encoded]
    else:
        now = now_ms(db)
        links = []
        for page, blob in zip(pages, encoded):
            rid, title = new_id(), name if page is None else f"{name}-{page}"
            mime = MIME[fmt]
            writes.append((resources_dir() / resource_file_name(rid, mime), blob))
            also.append(insert(db, "resources", {"id": rid, "title": title, "mime": mime, "filename": "",
                                                 "created_time": now, "updated_time": now, "user_created_time": now,
                                                 "user_updated_time": now}))
            links.append(resource_markdown_tag(rid, mime, title))
            results.append(rid)
        if row.get("note_id") is not None:
            notes = db.query(f"SELECT body FROM {db.base}.notes WHERE id = %s", [row["note_id"]])
            if not notes:
                raise Permanent(f"Cannot find note {row['note_id']}")
            body = (notes[0]["body"] or "") + "".join("\n\n" + link for link in links)
            also.append((f"UPDATE {db.base}.notes SET body = %s, updated_time = %s, user_updated_time = %s "
                         "WHERE id = %s", [body, now, now, row["note_id"]]))
    for path, blob in writes:
        os.makedirs(os.path.dirname(str(path)) or ".", exist_ok=True)
        path.write_bytes(blob)
    return {"columns": {"state": "done", "results": json.dumps(results), "error": None}, "also": also}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
