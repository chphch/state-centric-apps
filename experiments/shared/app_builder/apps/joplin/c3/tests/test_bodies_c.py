"""Offline tests of Joplin c3's server-side bodies process_image, pdf_page_count and extract_archive (../server/), and of
the claim filters of export_items and import_enex. No database: a fake answers the bodies' reads and the files are
made in a temporary folder that stands for the device.

    python3 -m unittest experiments/shared/app_builder/apps/joplin/c3/tests/test_bodies_c.py
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[4]
sys.path.insert(0, str(SHARED))
from exoapp.server_worker import Permanent, load_bodies  # noqa: E402

BODIES = load_bodies(HERE.parent / "server")
IMG = sys.modules["_jpc_image"]


class FakeDB:
    base = "joplin"

    def __init__(self, tables: dict[str, Any] | None = None):
        self.tables = tables or {}

    def query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        if "exoapp.now()" in sql:
            return [{"ms": 1_700_000_000_000}]
        for name, fn in self.tables.items():
            if f"joplin.{name} " in sql + " ":
                return fn(params or [])
        return []


def png(w: int, h: int, color: tuple[int, int, int, int] = (200, 30, 30, 255), alpha: bool = True) -> bytes:
    px = bytearray(color * (w * h))
    return IMG.encode_png(IMG.Img(w, h, px, alpha))


def gradient(w: int, h: int) -> bytes:
    px = bytearray()
    for y in range(h):
        for x in range(w):
            px += bytes((x * 255 // max(1, w - 1), y * 255 // max(1, h - 1), 90, 255))
    return IMG.encode_png(IMG.Img(w, h, px, False))


def pdf(pages: int) -> bytes:
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % (3 + i) for i in range(pages)) + b"] /Count %d >>" % pages]
    objs += [b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>" for _ in range(pages)]
    out = b"%PDF-1.4\n"
    for i, o in enumerate(objs, 1):
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    return out + b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / "device").mkdir()
        (root / "resources").mkdir()
        self.device, self.res = root / "device", root / "resources"
        os.environ["JOPLIN_PORT_DEVICE"] = str(self.device)
        os.environ["JOPLIN_PORT_RESOURCES"] = str(self.res)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ("JOPLIN_PORT_DEVICE", "JOPLIN_PORT_RESOURCES")])

    def put(self, path: str, data: bytes) -> None:
        p = self.device / path.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def failure(self, body: str, row: dict[str, Any], db: FakeDB) -> dict[str, Any]:
        with self.assertRaises(Permanent) as cm:
            BODIES[body].run(row, db)
        return BODIES[body].failed(str(cm.exception), row)


JOB = {"id": 1, "source_path": "/in/a.png", "source_resource_id": None, "pdf_pages": None, "crop": None,
       "resize": None, "output": "file", "output_format": "png", "output_path": "/out/a.png", "note_id": None,
       "state": "pending"}


class Codecs(unittest.TestCase):
    def test_png_roundtrip_and_jpeg_roundtrip(self) -> None:
        data = gradient(20, 12)
        img = IMG.decode(data)
        self.assertEqual((img.width, img.height), (20, 12))
        self.assertEqual(bytes(img.px[:4]), bytes((0, 0, 90, 255)))
        jpg = IMG.decode(IMG.encode_jpeg(img))
        self.assertEqual((jpg.width, jpg.height), (20, 12))
        self.assertLess(abs(jpg.px[(11 * 20 + 19) * 4] - 255), 25)  # the red channel at the right edge

    def test_resize_keeps_the_ratio(self) -> None:
        self.assertEqual(IMG.target_size(200, 100, {"width": 50}), (50, 25))
        self.assertEqual(IMG.target_size(200, 100, {"height": 10}), (20, 10))
        self.assertEqual(IMG.target_size(200, 100, {"width": 30, "height": 30}), (30, 30))


class ProcessImage(Base):
    def test_crop_resize_to_file(self) -> None:
        self.put("/in/a.png", gradient(40, 20))
        row = {**JOB, "crop": json.dumps({"x": 10, "y": 0, "width": 20, "height": 20}), "resize": {"width": 10}}
        out = BODIES["process_image"].run(row, FakeDB())
        self.assertEqual(out["columns"]["state"], "done")
        self.assertEqual(json.loads(out["columns"]["results"]), ["/out/a.png"])
        img = IMG.decode((self.device / "out/a.png").read_bytes())
        self.assertEqual((img.width, img.height), (10, 10))
        self.assertEqual(out["also"], [])

    def test_jpg_output_and_data_url(self) -> None:
        self.put("/in/a.png", png(8, 8))
        out = BODIES["process_image"].run({**JOB, "output": "data_url", "output_format": "jpg", "output_path": None},
                                          FakeDB())
        (url,) = json.loads(out["columns"]["results"])
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        self.assertEqual(IMG.sniff(base64.b64decode(url.split(",", 1)[1])), "jpeg")
        self.assertFalse((self.device / "out").exists())

    def test_resource_output_adds_a_resource_and_links_it(self) -> None:
        self.put("/in/photo.png", png(8, 8))
        db = FakeDB({"notes": lambda p: [{"body": "hello"}]})
        row = {**JOB, "source_path": "/in/photo.png", "output": "resource", "output_path": None, "note_id": "n1"}
        out = BODIES["process_image"].run(row, db)
        (rid,) = json.loads(out["columns"]["results"])
        insert, update = out["also"]
        self.assertIn("INSERT INTO joplin.resources", insert[0])
        values = dict(zip(re.findall(r'"(\w+)"', insert[0]), insert[1]))
        self.assertEqual((values["id"], values["title"], values["mime"]), (rid, "photo", "image/png"))
        self.assertEqual(values["created_time"], 1_700_000_000_000)
        self.assertEqual(update[1][0], f"hello\n\n![photo](:/{rid})")
        self.assertTrue((self.res / f"{rid}.png").exists())

    def test_resource_source_and_no_note(self) -> None:
        (self.res / ("r" * 32 + ".png")).write_bytes(png(6, 6))
        db = FakeDB({"resources": lambda p: [{"title": "scan", "mime": "image/png"}]})
        row = {**JOB, "source_path": None, "source_resource_id": "r" * 32, "output": "resource", "output_path": None}
        out = BODIES["process_image"].run(row, db)
        self.assertEqual(len(out["also"]), 1)
        self.assertIn('"title"', out["also"][0][0])
        self.assertIn("scan", out["also"][0][1])

    def test_crop_outside_fails_and_writes_nothing(self) -> None:
        self.put("/in/a.png", png(10, 10))
        row = {**JOB, "crop": {"x": 5, "y": 5, "width": 10, "height": 10}}
        out = self.failure("process_image", row, FakeDB())
        self.assertEqual(out["state"], "failed")
        self.assertIn("outside", out["error"])
        self.assertFalse((self.device / "out").exists())

    def test_missing_source_and_unreadable_source_fail(self) -> None:
        out = self.failure("process_image", dict(JOB), FakeDB())
        self.assertEqual((out["state"], out["error"]), ("failed", "Cannot read /in/a.png"))
        self.put("/in/a.png", b"not an image")
        self.assertEqual(self.failure("process_image", dict(JOB), FakeDB())["state"], "failed")

    def test_pdf_page_not_in_the_pdf_fails(self) -> None:
        self.put("/in/a.pdf", pdf(2))
        out = self.failure("process_image", {**JOB, "source_path": "/in/a.pdf", "pdf_pages": [1, 3]}, FakeDB())
        self.assertIn("Page 3 is not in the PDF", out["error"])

    def test_pdf_pages_cannot_be_rendered_here(self) -> None:
        self.put("/in/a.pdf", pdf(2))
        out = self.failure("process_image", {**JOB, "source_path": "/in/a.pdf"}, FakeDB())
        self.assertIn("no PDF renderer", out["error"])
        self.assertFalse((self.device / "out").exists())


class PdfPageCount(Base):
    def test_counts_pages_not_page_trees(self) -> None:
        self.put("/docs/a.pdf", pdf(3))
        out = BODIES["pdf_page_count"].run({"id": 1, "file_path": "/docs/a.pdf", "state": "pending"}, FakeDB())
        self.assertEqual(out["columns"], {"state": "done", "page_count": 3, "error": None})

    def test_counts_pages_in_an_object_stream(self) -> None:
        objs = [b"<< /Type /Pages /Kids [4 0 R 5 0 R] /Count 2 >>", b"<< /Type /Page /Parent 3 0 R >>",
                b"<< /Type /Page /Parent 3 0 R >>"]
        o2 = len(objs[0]) + 1
        head = b"3 0 4 %d 5 %d " % (o2, o2 + len(objs[1]) + 1)
        stream = zlib.compress(head + b"\n".join(objs))
        data = (b"%PDF-1.5\n6 0 obj\n<< /Type /ObjStm /N 3 /First " + str(len(head)).encode()
                + b" /Filter /FlateDecode >>\nstream\n" + stream + b"\nendstream\nendobj\n%%EOF")
        self.put("/docs/b.pdf", data)
        out = BODIES["pdf_page_count"].run({"id": 1, "file_path": "/docs/b.pdf"}, FakeDB())
        self.assertEqual(out["columns"]["page_count"], 2)

    def test_missing_and_not_a_pdf_fail_with_the_stated_error(self) -> None:
        row = {"id": 1, "file_path": "/docs/none.pdf", "state": "pending"}
        self.assertEqual(self.failure("pdf_page_count", row, FakeDB()),
                         {"state": "failed", "error": "Not a readable PDF: /docs/none.pdf"})
        self.put("/docs/x.pdf", b"hello")
        row["file_path"] = "/docs/x.pdf"
        self.assertEqual(self.failure("pdf_page_count", row, FakeDB())["error"], "Not a readable PDF: /docs/x.pdf")

    def test_a_resource_path_outside_the_device_is_read_where_it_is(self) -> None:
        path = self.res / "abc.pdf"
        path.write_bytes(pdf(4))
        out = BODIES["pdf_page_count"].run({"id": 1, "file_path": str(path)}, FakeDB())
        self.assertEqual(out["columns"]["page_count"], 4)


def make_zip(path: Path, entries: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)


class ExtractArchive(Base):
    def row(self, **kw: Any) -> dict[str, Any]:
        return {"id": 1, "archive_path": "/in/a.zip", "resource_id": None, "dest_dir": "/out/x", "state": "pending",
                **kw}

    def test_extracts_keeping_folders_and_replacing_files(self) -> None:
        (self.device / "in").mkdir()
        make_zip(self.device / "in/a.zip", {"a.txt": b"new", "d/b.txt": b"deep", "d/": b""})
        (self.device / "out/x").mkdir(parents=True)
        (self.device / "out/x/a.txt").write_text("old")
        out = BODIES["extract_archive"].run(self.row(), FakeDB())
        self.assertEqual(out["columns"]["state"], "done")
        self.assertEqual(json.loads(out["columns"]["files"]), ["a.txt", "d/b.txt"])
        self.assertIsNone(out["columns"]["error"])
        self.assertEqual((self.device / "out/x/a.txt").read_text(), "new")
        self.assertEqual((self.device / "out/x/d/b.txt").read_text(), "deep")

    def test_an_entry_leaving_dest_dir_is_skipped_and_named(self) -> None:
        (self.device / "in").mkdir()
        make_zip(self.device / "in/a.zip", {"../evil.txt": b"x", "/abs.txt": b"x", "ok/../fine.txt": b"y"})
        out = BODIES["extract_archive"].run(self.row(), FakeDB())
        self.assertEqual(json.loads(out["columns"]["files"]), ["fine.txt"])
        self.assertEqual(out["columns"]["error"].count("\n"), 1)
        self.assertIn("../evil.txt", out["columns"]["error"])
        self.assertIn("/abs.txt", out["columns"]["error"])
        self.assertFalse((self.device / "out/evil.txt").exists())

    def test_attachment_source(self) -> None:
        make_zip(self.res / ("z" * 32 + ".zip"), {"n.txt": b"1"})
        db = FakeDB({"resources": lambda p: [{"mime": "application/zip"}]})
        out = BODIES["extract_archive"].run(self.row(archive_path=None, resource_id="z" * 32), db)
        self.assertEqual(json.loads(out["columns"]["files"]), ["n.txt"])

    def test_not_a_zip_and_missing_fail(self) -> None:
        (self.device / "in").mkdir()
        (self.device / "in/a.zip").write_bytes(b"plain text")
        out = self.failure("extract_archive", self.row(), FakeDB())
        self.assertEqual(out, {"state": "failed", "error": "Not a readable ZIP archive: /in/a.zip"})
        out = self.failure("extract_archive", self.row(archive_path="/in/none.zip"), FakeDB())
        self.assertEqual(out["state"], "failed")


class ClaimFilters(unittest.TestCase):
    def test_exports_are_claimed_by_format(self) -> None:
        rows = [{"id": 1, "state": "pending", "format": None}, {"id": 2, "state": "pending", "format": "html"}]

        def claims(pending: str) -> list[int]:  # the two filters over the rows, as the worker's SQL reads them
            fmt_null = "t.format IS NULL" in pending
            fmt_set = "t.format IS NOT NULL" in pending
            return [r["id"] for r in rows if "t.state = 'pending'" in pending
                    and (not fmt_null or r["format"] is None) and (not fmt_set or r["format"] is not None)]

        self.assertEqual(claims(BODIES["export_items"].PENDING), [1])
        self.assertEqual(claims("t.state = 'pending' AND t.format IS NOT NULL"), [2])
        self.assertEqual(BODIES["export_items"].PENDING, "t.state = 'pending' AND t.format IS NULL")

    def test_import_enex_ignores_a_notebook_in_the_trash(self) -> None:
        self.put_enex = None
        seen: list[str] = []

        class DB(FakeDB):
            def query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
                seen.append(sql)
                return super().query(sql, params)

        with tempfile.TemporaryDirectory() as d:
            enex = Path(d) / "n.enex"
            enex.write_text('<?xml version="1.0"?><en-export></en-export>')
            os.environ["JOPLIN_PORT_DEVICE"] = ""
            try:
                BODIES["import_enex"].run({"file_path": str(enex), "notebook_title": "Work"}, DB())
            finally:
                os.environ.pop("JOPLIN_PORT_DEVICE", None)
        self.assertTrue(any("joplin.folders" in s and "deleted_time IS NULL" in s for s in seen))


if __name__ == "__main__":
    unittest.main()
