"""Tests of the sizes immich_c3's bodies keep for the files they make (../1.6.0_10-dev-stories/server/: _media.size_of
and scaled_width, _c3.replace_files): each thumbnail, preview, fullsize and encoded_video row of immich.asset_files
holds its file's width and height. The image part needs Pillow (casablanca's Anaconda has it); the rest is standard
library:

    python3 -m unittest discover -s experiments/shared/app_builder/apps/immich/tests -p 'test_c3_files.py' -v
"""
from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / "1.6.0_10-dev-stories" / "server"
SHARED = Path(__file__).resolve().parents[4]
for p in (str(SHARED), str(SERVER)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)
import _c3  # noqa: E402
import _media  # noqa: E402

try:
    import PIL  # noqa: F401
except ImportError:
    PIL = None


class Db:
    base = "public"

    def rel(self, table: str) -> str:
        return f'"public"."{table}"'

    def query(self, sql: str, params=None):
        return [{"now": dt.datetime(2026, 7, 14, 21, 30, tzinfo=dt.timezone.utc)}]


class Sizes(unittest.TestCase):
    def test_a_rendition_has_the_width_ffmpeg_gives_it(self):
        self.assertEqual(_media.scaled_width(1920, 1080, 720), 1280)
        self.assertEqual(_media.scaled_width(1080, 1920, 720), 404)  # 405 rounded, then down to even
        self.assertEqual(_media.scaled_width(640, 480, 480), 640)

    def test_each_file_row_holds_its_width_and_height(self):
        made = [{"type": "preview", "path": "upload/thumbs/u1/a-preview.jpeg", "width": 1440, "height": 1080},
                {"type": "hls_playlist", "path": "upload/encoded-video/u1/a/master.m3u8"}]
        writes = _c3.replace_files(Db(), "a1", ["preview", "hls_playlist"], False, made)
        self.assertIn("DELETE", writes[0][0])
        (sql, preview), (_, playlist) = writes[1], writes[2]
        self.assertIn('"isEdited", width, height, "createdAt"', sql)
        self.assertEqual(preview[5:7], [1440, 1080])
        self.assertEqual(playlist[5:7], [None, None])  # a playlist has no size

    @unittest.skipUnless(PIL, "needs Pillow")
    def test_size_of_reads_the_written_image(self):
        from PIL import Image
        img = Image.new("RGB", (300, 200), (10, 20, 30))
        self.assertEqual(_media.size_of(_media.jpeg(img)), (300, 200))
        self.assertEqual(_media.size_of(_media.jpeg(img, 150)), (150, 100))  # long side
        self.assertEqual(_media.size_of(_media.webp(img, 100)), (150, 100))  # short side


if __name__ == "__main__":
    unittest.main()
