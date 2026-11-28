"""`import_listens` · server: follows listenbrainz.user_data_import (the state spec's App code). For an import still
`waiting` (a cancelled one is never pending, so it never starts), it reads the history and adds it for the import's
user: the listens from from_date to before to_date go to listenbrainz.listens, where `listens.T1` to `listens.T7`
apply as to any listen (`listens.T3` drops the ones the user already has), and the loved tracks (from a ListenBrainz
export also the hated ones) go to listenbrainz.recording_feedback, leaving out recordings the user already has
feedback for. listens_imported and loves_imported count only the rows that were added.

The sources, as this body reads them:
- `listenbrainz`: a zip whose .json or .jsonl members hold listens, objects with `listened_at` and `track_metadata`
  (`artist_name`, `track_name`, `release_name`, `additional_info`), and feedback, objects with `score` (1 loved, -1
  hated) and `recording_mbid` or `recording_msid`; a member may be one JSON array or one object per line.
- `spotify`: a zip of the extended streaming history, JSON arrays of plays with `ts` (when the play ended),
  `ms_played`, `master_metadata_track_name`, `master_metadata_album_artist_name`, `master_metadata_album_album_name`
  and `spotify_track_uri`; a play of 30 seconds or more is a listen at its start (ts less ms_played).
- `lastfm`: the account through `_common.outside`, as outside.py's `lastfm.get_loved_tracks` (user: the import's
  external_user_name): the body records the call in `sent` and reads the answer's tracks, each "Artist – Title" with
  when it was loved; a loved track, which comes with no MBID, is marked by the recording MSID that `messybrainz_ids`
  gives its names. A call no answer comes back to (a process without the stand-in gets none: _common) adds nothing,
  and the import still completes; a refusal (outside.Refused) fails the import, kept with the call.

How it differs from the interface, and why. The vocabulary of outside.py has no operation for an account's listening
history, so a Last.fm import brings in the account's loved tracks and no scrobbles. The worker writes a body's outcome
in one transaction at the end, so the `in_progress` between the two is not written, and the counts are written once,
with the outcome, not as it goes.
The listens are written as the app (the worker runs as the tables' owner): the body gives user_name, the import's
user's musicbrainz_id escaped as the column says, which `listens.T1` keeps (it fills user_name only when a statement
leaves it out), and leaves out a play with no artist or track name, which `messybrainz_ids` could not look up.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import zipfile
from typing import Any

import _common as C

from exoapp.server_worker import Permanent

PENDING = "status = 'waiting'"
MIN_PLAY_MS = 30_000  # a Spotify play shorter than this is not a listen


def _objects(data: bytes) -> list[Any]:
    """Every JSON object of the zip's .json and .jsonl members, in member order."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise Permanent(f"the file is not a zip: {e}") from None
    out: list[Any] = []
    for name in sorted(z.namelist()):
        if not name.lower().endswith((".json", ".jsonl")):
            continue
        text = z.read(name).decode("utf-8", errors="replace").strip()
        if not text:
            continue
        try:
            got = json.loads(text)
            out += got if isinstance(got, list) else [got]
        except json.JSONDecodeError:
            for line in text.splitlines():
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    return [o for o in out if isinstance(o, dict)]


def _epoch(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        return int(value.timestamp())
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp())
        except ValueError:
            return None


def _from_listenbrainz(objs: list[dict[str, Any]]) -> tuple[list[dict], list[dict]]:
    listens, feedback = [], []
    for o in objs:
        tm = o.get("track_metadata")
        if isinstance(tm, dict) and o.get("listened_at") is not None:
            listens.append({"time": _epoch(o.get("listened_at")), "artist_name": tm.get("artist_name"),
                            "track_name": tm.get("track_name"), "release_name": tm.get("release_name"),
                            "additional_info": tm.get("additional_info") or {}})
        elif o.get("score") in (1, -1) and (o.get("recording_mbid") or o.get("recording_msid")):
            feedback.append({"recording_mbid": o.get("recording_mbid") or None,
                             "recording_msid": o.get("recording_msid") or None, "score": o["score"]})
    return listens, feedback


def _from_spotify(objs: list[dict[str, Any]]) -> list[dict]:
    listens = []
    for o in objs:
        ended, played = _epoch(o.get("ts")), o.get("ms_played") or 0
        if ended is None or played < MIN_PLAY_MS:
            continue
        info = {"music_service": "spotify.com"}
        if o.get("spotify_track_uri"):
            info["spotify_id"] = "https://open.spotify.com/track/" + str(o["spotify_track_uri"]).rsplit(":", 1)[-1]
        listens.append({"time": ended - int(played) // 1000, "artist_name": o.get("master_metadata_album_artist_name"),
                        "track_name": o.get("master_metadata_track_name"),
                        "release_name": o.get("master_metadata_album_album_name"), "additional_info": info})
    return listens


def _from_lastfm(loved: Any) -> list[dict]:
    """The loved tracks of a `lastfm.get_loved_tracks` answer, {"tracks": [{"track": "Artist – Title", ...}]}, as
    feedback rows known by their names."""
    tracks = loved.get("tracks") if isinstance(loved, dict) else None
    feedback = []
    for t in tracks if isinstance(tracks, list) else []:
        name = t.get("track") if isinstance(t, dict) else t
        artist, sep, title = str(name or "").partition(" – ")
        if sep and artist.strip() and title.strip():
            feedback.append({"recording_mbid": None, "recording_msid": None, "score": 1,
                             "artist_name": artist.strip(), "track_name": title.strip()})
    return feedback


def _in_period(listens: list[dict], row: dict[str, Any]) -> list[dict]:
    lo, hi = _epoch(row.get("from_date")), _epoch(row.get("to_date"))
    return [x for x in listens
            if x["time"] is not None and str(x.get("artist_name") or "").strip()
            and str(x.get("track_name") or "").strip()
            and (lo is None or x["time"] >= lo) and (hi is None or x["time"] < hi)]


def _unique_feedback(feedback: list[dict]) -> list[dict]:
    seen, out = set(), []
    for f in feedback:
        key = (f["recording_mbid"], f["recording_msid"], f.get("artist_name"), f.get("track_name"))
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def _writes(db: Any, row: dict[str, Any], listens: list[dict], feedback: list[dict]) -> list[tuple[str, list]]:
    imports, user = db.rel("user_data_import"), db.rel("user")
    escaped = (f"(SELECT replace(replace(replace(u.musicbrainz_id, E'\\\\', E'\\\\\\\\'), '\"', E'\\\\\"'), "
               f"chr(10), E'\\\\n') FROM {user} u WHERE u.id = %s)")
    also = []
    if listens:
        also.append((f"""
            WITH data AS (SELECT * FROM jsonb_to_recordset(%s::jsonb)
                          AS d("time" bigint, artist_name text, track_name text, release_name text,
                               additional_info jsonb)),
                 ins AS (INSERT INTO {db.rel('listens')} ("time", user_name, artist_name, track_name, release_name,
                                                          additional_info)
                         SELECT d."time", {escaped}, d.artist_name, d.track_name, d.release_name,
                                coalesce(d.additional_info, '{{}}'::jsonb)
                           FROM data d ORDER BY d."time"
                         RETURNING 1)
            UPDATE {imports} SET listens_imported = (SELECT count(*) FROM ins) WHERE id = %s""",
                     [C.jsonb(listens), row["user_id"], row["id"]]))
    if feedback:
        fb = db.rel("recording_feedback")
        # a loved track known only by its names (Last.fm gives no MBID for it) is marked by its recording MSID
        also.append((f"""
            WITH given AS (SELECT * FROM jsonb_to_recordset(%s::jsonb)
                           AS g(recording_mbid text, recording_msid text, score integer, artist_name text,
                                track_name text)),
                 data AS (SELECT g.recording_mbid, g.score,
                                 coalesce(g.recording_msid, CASE WHEN g.recording_mbid IS NULL THEN
                                     listenbrainz.messybrainz_ids(g.artist_name, g.track_name) ->> 'recording_msid'
                                 END) AS recording_msid
                            FROM given g),
                 ins AS (INSERT INTO {fb} (user_id, recording_mbid, recording_msid, score)
                         SELECT %s, d.recording_mbid, d.recording_msid, d.score FROM data d
                          WHERE (d.recording_mbid IS NOT NULL OR d.recording_msid IS NOT NULL)
                            AND NOT EXISTS (SELECT 1 FROM {fb} f WHERE f.user_id = %s
                                 AND ((d.recording_mbid IS NOT NULL AND f.recording_mbid = d.recording_mbid)
                                   OR (d.recording_msid IS NOT NULL AND f.recording_msid = d.recording_msid)))
                         RETURNING score)
            UPDATE {imports} SET loves_imported = (SELECT count(*) FROM ins WHERE score = 1) WHERE id = %s""",
                     [C.jsonb(feedback), row["user_id"], row["user_id"], row["id"]]))
    return also


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    done = {"status": "completed", "finished_at": C.now(db)}
    if row["service"] == "lastfm":
        try:
            sent, loved = C.outside("lastfm", "get_loved_tracks", user=row["external_user_name"])
        except C.Refused as e:  # sent and refused: the import fails, kept with the call
            return {"status": "failed", "error": str(e), "sent": C.jsonb(e.sent), "finished_at": C.now(db)}
        done["sent"] = C.jsonb(sent)
        also = _writes(db, row, [], _unique_feedback(_from_lastfm(loved)))
        return {"columns": done, "also": also} if also else done
    data = row.get("file")
    if data is None:
        raise Permanent(f"a {row['service']} import has no file")
    objs = _objects(bytes(data))
    if row["service"] == "listenbrainz":
        listens, feedback = _from_listenbrainz(objs)
    elif row["service"] == "spotify":
        listens, feedback = _from_spotify(objs), []
    else:
        raise Permanent(f"no import from {row['service']!r}")
    also = _writes(db, row, _in_period(listens, row), _unique_feedback(feedback))
    return {"columns": done, "also": also} if also else done


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    return {"status": "failed", "error": reason, "finished_at": C.now(db)}  # the app's clock, frozen in a test
