"""`transcode_video` · server: follows immich.background_tasks. A waiting `transcode-video` task transcodes the video
with ffmpeg (on casablanca, _media.hls) into H.264 renditions 1080, 720 and 480 pixels high, none higher than the
original (one at the original's height when it is lower than all three), each a single-file HLS stream, and a master
playlist listing them, written under upload/encoded-video/<userId>/<asset>-<n>/; the asset's encoded_video rows (with
each rendition's width and height in pixels) and its hls_playlist row (with neither) in immich.asset_files are
replaced by the new files' (asset_files.T1 deletes the old files). A file that is not a video fails the attempt with
ffprobe's reason.
"""
from __future__ import annotations

from typing import Any

import _ext
import _media
import _release

PENDING = "t.status = 'waiting' AND t.name = 'transcode-video'"
HEIGHTS = (1080, 720, 480)


def attempt(row: dict[str, Any], db: Any) -> list[Any]:
    a = _ext.asset(db, row["assetId"])
    data = _release.read_file(a["originalPath"])
    tall = _media.probe(data)["height"]
    heights = [h for h in HEIGHTS if h <= tall] or [tall - tall % 2]
    made_files = _media.hls(data, heights)
    folder = f"upload/encoded-video/{a['userId']}/{a['id']}-{_ext.new_id()[:8]}"
    made = []
    for h, r in made_files["renditions"].items():
        _release.write_file(f"{folder}/{h}.m3u8", r["m3u8"])
        names = sorted(r["files"])
        for name in names:
            _release.write_file(f"{folder}/{name}", r["files"][name])
        made.append({"type": "encoded_video", "path": f"{folder}/{names[0]}", "width": r["width"], "height": h})
    _release.write_file(f"{folder}/master.m3u8", made_files["master"])
    made.append({"type": "hls_playlist", "path": f"{folder}/master.m3u8"})
    return _ext.replace_files(db, a["id"], ["encoded_video", "hls_playlist"], False, made)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    return _release.tries(row, db, attempt)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _release.failed(reason, row)
