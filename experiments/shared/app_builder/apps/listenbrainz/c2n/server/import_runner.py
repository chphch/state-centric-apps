"""`import_runner` · server: follows listenbrainz.user_data_import (the state spec's App code). For an import still
`waiting` (a cancelled one is deleted while waiting, so it never starts), it reads the uploaded file as its service's
export, keeps the listens whose times fall at or after from_date and before to_date, and adds them to
listenbrainz.listens as listens of the import's user, where the listens triggers apply as to any listen (`listens.T3`
drops the ones the user already has). listens_imported counts only the listens added. At the end it sets the status,
progress 100, a progress message, finished_at, clears the file, and adds a `notification` event for the user.

The formats, as this body reads them (a file may be a zip of members, or one member on its own):
- `listenbrainz`: .json or .jsonl members holding listens, objects with `listened_at` (epoch seconds, or an ISO time)
  and `track_metadata` (`artist_name`, `track_name`, `release_name`, `additional_info`); a member may be one JSON
  array or one object per line.
- `spotify`: the extended streaming history, JSON arrays of plays with `ts` (when the play ended), `ms_played`,
  `master_metadata_track_name`, `master_metadata_album_artist_name`, `master_metadata_album_album_name` and
  `spotify_track_uri`; a play of 30 seconds or more is a listen at its start (ts less ms_played).
- `applemusic`: the play activity, a .csv member with a header row: the track (`Song Name` or `Track Name`), the artist
  (`Artist Name` or `Container Artist Name`), the album (`Album Name` or `Container Album Name`), when the play started
  (`Event Start Timestamp`, else `Event End Timestamp` less `Play Duration Milliseconds`) and how long it played
  (`Play Duration Milliseconds`); a play of 30 seconds or more is a listen.
A time written without a zone is read in the import's timezone_name (UTC when NULL).

How it differs from the interface, and why. The worker writes a body's outcome in one transaction at the end, so the
`in_progress` status and the progress between batches are not written: the import goes from `waiting` to its end in
one write, with the listens it adds. The listens are written as the app (the worker runs as the tables' owner): the
body gives user_name, the import's user's musicbrainz_id escaped as the column says.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import zipfile
from typing import Any
from zoneinfo import ZoneInfo

import _common as C

from exoapp.server_worker import Permanent

PENDING = "status = 'waiting'"
MIN_PLAY_MS = 30_000  # a play shorter than this is not a listen


def _members(data: bytes) -> list[tuple[str, str]]:
    """(name, text) of each member: the zip's members, or the file itself when it is not a zip."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return [("file", data.decode("utf-8-sig", errors="replace"))]
    return [(n, z.read(n).decode("utf-8-sig", errors="replace")) for n in sorted(z.namelist()) if not n.endswith("/")]


def _json_objects(members: list[tuple[str, str]]) -> list[dict[str, Any]]:
    out: list[Any] = []
    for name, text in members:
        text = text.strip()
        if not text or name.lower().endswith(".csv"):
            continue
        try:
            got = json.loads(text)
            out += got if isinstance(got, list) else [got]
        except json.JSONDecodeError:
            for line in text.splitlines():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return [o for o in out if isinstance(o, dict)]


def _epoch(value: Any, zone: ZoneInfo) -> int | None:
    """Epoch seconds of a number or an ISO time; a time without a zone is read in `zone`."""
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        t = value
    else:
        try:
            return int(float(value))
        except (TypeError, ValueError):
            try:
                t = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00").replace(" UTC", "+00:00"))
            except ValueError:
                return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=zone)
    return int(t.timestamp())


def _from_listenbrainz(objs: list[dict[str, Any]], zone: ZoneInfo) -> list[dict]:
    listens = []
    for o in objs:
        tm = o.get("track_metadata")
        if isinstance(tm, dict) and o.get("listened_at") is not None:
            listens.append({"time": _epoch(o.get("listened_at"), zone), "artist_name": tm.get("artist_name"),
                            "track_name": tm.get("track_name"), "release_name": tm.get("release_name"),
                            "additional_info": tm.get("additional_info") or {}})
    return listens


def _from_spotify(objs: list[dict[str, Any]], zone: ZoneInfo) -> list[dict]:
    listens = []
    for o in objs:
        ended, played = _epoch(o.get("ts"), zone), o.get("ms_played") or 0
        if ended is None or played < MIN_PLAY_MS:
            continue
        info = {"music_service": "spotify.com"}
        if o.get("spotify_track_uri"):
            info["spotify_id"] = "https://open.spotify.com/track/" + str(o["spotify_track_uri"]).rsplit(":", 1)[-1]
        listens.append({"time": ended - int(played) // 1000, "artist_name": o.get("master_metadata_album_artist_name"),
                        "track_name": o.get("master_metadata_track_name"),
                        "release_name": o.get("master_metadata_album_album_name"), "additional_info": info})
    return listens


def _first(row: dict[str, str], *names: str) -> str | None:
    for n in names:
        if (row.get(n) or "").strip():
            return row[n].strip()
    return None


def _from_applemusic(members: list[tuple[str, str]], zone: ZoneInfo) -> list[dict]:
    listens = []
    for name, text in members:
        if not (name.lower().endswith(".csv") or name == "file"):
            continue
        for r in csv.DictReader(io.StringIO(text)):
            try:
                played = int(float(_first(r, "Play Duration Milliseconds") or 0))
            except ValueError:
                played = 0
            start = _epoch(_first(r, "Event Start Timestamp"), zone)
            if start is None:
                end = _epoch(_first(r, "Event End Timestamp"), zone)
                start = end - played // 1000 if end is not None else None
            if start is None or played < MIN_PLAY_MS:
                continue
            listens.append({"time": start, "artist_name": _first(r, "Artist Name", "Container Artist Name"),
                            "track_name": _first(r, "Song Name", "Track Name"),
                            "release_name": _first(r, "Album Name", "Container Album Name"),
                            "additional_info": {"music_service": "music.apple.com"}})
    return listens


def _in_period(listens: list[dict], row: dict[str, Any], zone: ZoneInfo) -> list[dict]:
    lo, hi = _epoch(row.get("from_date"), zone), _epoch(row.get("to_date"), zone)
    return [x for x in listens
            if x["time"] is not None and str(x.get("artist_name") or "").strip()
            and str(x.get("track_name") or "").strip()
            and (lo is None or x["time"] >= lo) and (hi is None or x["time"] < hi)]


def _outcome(db: Any, row: dict[str, Any], listens: list[dict]) -> dict[str, Any]:
    imports, user = db.rel("user_data_import"), db.rel("user")
    name = f"(SELECT {C.escaped('u.musicbrainz_id')} FROM {user} u WHERE u.id = %s)"
    added = f"""
        WITH data AS (SELECT * FROM jsonb_to_recordset(%s::jsonb)
                      AS d("time" bigint, artist_name text, track_name text, release_name text, additional_info jsonb)),
             ins AS (INSERT INTO {db.rel('listens')} ("time", user_name, artist_name, track_name, release_name,
                                                      additional_info)
                     SELECT d."time", {name}, d.artist_name, d.track_name, d.release_name,
                            coalesce(d.additional_info, '{{}}'::jsonb)
                       FROM data d ORDER BY d."time"
                     RETURNING 1),
             n AS (SELECT count(*) AS n FROM ins),
             up AS (UPDATE {imports} SET listens_imported = (SELECT n FROM n),
                           progress_message = 'Imported ' || (SELECT n FROM n) || ' listens.' WHERE id = %s)
        {C.notification(db, "(SELECT %s::bigint AS uid, (SELECT n FROM n) AS n) x",
                        "'Your ' || %s || ' import finished: ' || x.n || ' listens were imported.'")}"""
    also = [(added, [C.jsonb(listens), row["user_id"], row["id"], _label(row["service"]), row["user_id"]])]
    columns = {"status": "completed", "progress": 100, "finished_at": C.now(db), "file": None}
    return {"columns": columns, "also": also, "did": f"read {len(listens)} listens in the period from the file"}


def _label(service: str) -> str:
    return {"spotify": "Spotify", "listenbrainz": "ListenBrainz", "applemusic": "Apple Music"}.get(service, service)


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    data = row.get("file")
    if data is None:
        raise Permanent(f"the {row['service']} import has no file")
    try:
        zone = ZoneInfo(row.get("timezone_name") or "UTC")
    except Exception:  # noqa: BLE001 - user_data_import.S2 keeps a known zone; a stray name reads as UTC
        zone = ZoneInfo("UTC")
    members = _members(bytes(data))
    if row["service"] == "listenbrainz":
        listens = _from_listenbrainz(_json_objects(members), zone)
    elif row["service"] == "spotify":
        listens = _from_spotify(_json_objects(members), zone)
    elif row["service"] == "applemusic":
        listens = _from_applemusic(members, zone)
    else:
        raise Permanent(f"no import from {row['service']!r}")
    return _outcome(db, row, _in_period(listens, row, zone))


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    note = C.notification(db, "(SELECT %s::bigint AS uid) x",
                          "'Your ' || %s || ' import failed: ' || %s")
    return {"columns": {"status": "failed", "progress_message": reason, "finished_at": C.now(db), "file": None},
            "also": [(note, [_label(row["service"]), reason, row["user_id"]])]}
