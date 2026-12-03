"""Offline tests of Joplin c2n's new server bodies render_preview, read_resource and write_resource, and attach_file's
bytes from the row (../server/). No database: a fake answers the bodies' reads.

    python3 -m unittest experiments/shared/app_builder/apps/joplin/c2n/tests/test_bodies.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[4]
sys.path.insert(0, str(SHARED))
from exoapp.server_worker import load_bodies  # noqa: E402

BODIES = load_bodies(HERE.parent / "server")
IMG = sys.modules["_jpc_image"]


class FakeDB:
    base = "app"

    def __init__(self, rows: list[dict[str, Any]]):
        self.rows, self.sql = rows, []

    def query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        self.sql.append(sql)
        if "exoapp.now()" in sql:
            return [{"ms": 1_000}]
        return [r for r in self.rows if not params or r.get("id") == params[0]]


def body(name: str) -> Any:
    b = BODIES[name]
    return b.run if hasattr(b, "run") else b["run"]


class RenderPreview(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["JOPLIN_PORT_RESOURCES"] = str(Path(self.tmp.name) / "resources")

    def tearDown(self) -> None:
        self.tmp.cleanup()
        os.environ.pop("JOPLIN_PORT_RESOURCES")

    def test_scales_into_the_box_keeping_proportions(self) -> None:
        img = IMG.Img(40, 20, bytearray([200, 10, 10, 255] * 800), False)
        res = Path(self.tmp.name) / "resources"
        res.mkdir()
        (res / "r1.png").write_bytes(IMG.encode_png(img))
        out = body("render_preview")({"id": 7, "resource_id": "r1", "width": 10, "height": None},
                                     FakeDB([{"id": "r1", "mime": "image/png"}]))
        self.assertEqual(out["columns"]["state"], "done")
        made = IMG.decode(Path(out["columns"]["file_path"]).read_bytes())
        self.assertEqual((made.width, made.height), (10, 5))
        big = body("render_preview")({"id": 8, "resource_id": "r1", "width": 100, "height": 100},
                                     FakeDB([{"id": "r1", "mime": "image/png"}]))
        made = IMG.decode(Path(big["columns"]["file_path"]).read_bytes())
        self.assertEqual((made.width, made.height), (100, 50))

    def test_not_an_image_and_missing_file(self) -> None:
        with self.assertRaisesRegex(Exception, "Not an image: application/pdf"):
            body("render_preview")({"id": 1, "resource_id": "r2", "width": 5, "height": 5},
                                   FakeDB([{"id": "r2", "mime": "application/pdf"}]))
        with self.assertRaisesRegex(Exception, "Cannot access"):
            body("render_preview")({"id": 1, "resource_id": "r3", "width": 5, "height": 5},
                                   FakeDB([{"id": "r3", "mime": "image/jpeg"}]))


class ReadWriteAttach(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.res = Path(self.tmp.name) / "resources"
        os.environ["JOPLIN_PORT_RESOURCES"] = str(self.res)

    def tearDown(self) -> None:
        self.tmp.cleanup()
        os.environ.pop("JOPLIN_PORT_RESOURCES")

    def test_write_then_read(self) -> None:
        self.res.mkdir()
        (self.res / "r1.txt").write_bytes(b"old")
        db = FakeDB([{"id": "r1", "mime": "text/plain"}])
        out = body("write_resource")({"resource_id": "r1", "content": b"Hotel: 120"}, db)
        self.assertEqual(out["columns"]["state"], "done")
        self.assertIn("UPDATE app.resources", out["also"][0][0])
        got = body("read_resource")({"resource_id": "r1"}, db)
        self.assertEqual(got["columns"]["content"], b"Hotel: 120")
        with self.assertRaisesRegex(Exception, "Cannot access r9"):
            body("read_resource")({"resource_id": "r9"}, FakeDB([]))

    def test_attach_from_content(self) -> None:
        db = FakeDB([{"id": "n1", "body": "hi"}])
        out = body("attach_file")({"file_path": "budget.txt", "content": b"Hotel: 120", "note_id": "n1"}, db)
        self.assertEqual(out["columns"]["state"], "done")
        rid = out["columns"]["resource_id"]
        self.assertEqual((self.res / f"{rid}.txt").read_bytes(), b"Hotel: 120")
        self.assertIn(f"[budget](:/{rid})", out["also"][1][1][0])


if __name__ == "__main__":
    unittest.main()
