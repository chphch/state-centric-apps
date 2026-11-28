"""`export_playlist` · server: follows listenbrainz.playlist_export (the state spec's App code). For a request still
`waiting`, it builds the playlist the request asks for on the service: the playlist's name and description, public
there when is_public is 1, and in order the first track that the app's catalogue copy (listenbrainz.streaming_track)
holds for each of the playlist's tracks in listenbrainz.playlist_recording, by the recording the mapping links or by
one of the recording's ISRCs in listenbrainz.musicbrainz_recording, mapped tracks first, as `streaming_tracks` finds
them; a recording with no track is left out.

How it differs from the interface, and why. The request goes to the service through `_common.outside`, as
outside.py's `<service>.create_playlist`: account (the connection's external_user_id), name, public, description, and
tracks, each "Artist – Title" from the app's copy of MusicBrainz (the recording's artist credit and name), or from the
service track's own names when the copy does not hold the recording. That vocabulary names tracks and has no field for
their ids on the service, so the request carries the names of the tracks found and no ids. The body records the
request in `sent` and writes status `done` with external_playlist_url the `url` of the service's answer, NULL when no
answer comes back (a process without the stand-in gets none: _common). The service's refusal (outside.Refused) is the
request's failure, kept with the request. It writes the outcome once, at the end: the worker writes a body's outcome
in one transaction, so the `in_progress` the interface names between the two is not written. A request whose playlist
has been deleted, or whose service the user is no longer connected to, fails at once (Permanent: retrying cannot help).
"""
from __future__ import annotations

from typing import Any

import _common as C

from exoapp.server_worker import Permanent

PENDING = "status = 'waiting'"


def _track(db: Any, service: str, mbid: str) -> dict[str, Any] | None:
    return C.one(db, f"""
        SELECT s.track_id, s.url, s.track_name, s.artist_names
          FROM {db.rel('streaming_track')} s
         WHERE s.service = %s
           AND (s.recording_mbid = %s
                OR s.isrc IN (SELECT jsonb_array_elements_text(r.isrcs::jsonb)
                                FROM {db.rel('musicbrainz_recording')} r WHERE r.recording_mbid = %s))
         ORDER BY (s.recording_mbid IS NOT DISTINCT FROM %s) DESC, s.id
         LIMIT 1""", [service, mbid, mbid, mbid])


def _name(db: Any, mbid: str, found: dict[str, Any]) -> str | None:
    """The track as the vocabulary writes it: the recording's artist credit and name in the app's copy of MusicBrainz,
    else the service track's artists (joined with commas) and name."""
    r = C.one(db, f"SELECT artist_credit_name, name FROM {db.rel('musicbrainz_recording')} WHERE recording_mbid = %s",
              [mbid])
    if r and r["artist_credit_name"] and r["name"]:
        return C.track(r["artist_credit_name"], r["name"])
    artists = found.get("artist_names")
    artists = ", ".join(str(a) for a in artists) if isinstance(artists, list) else artists
    return C.track(artists, found.get("track_name"))


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    playlist = C.one(db, f"SELECT name, description FROM {db.rel('playlist')} WHERE id = %s", [row["playlist_id"]])
    if playlist is None:
        raise Permanent("the playlist has been deleted")
    account = C.connected(db, row["user_id"], row["service"])
    if account is None:
        raise Permanent(f"{row['service']} is no longer connected")
    tracks = []
    for t in db.query(f"SELECT mbid FROM {db.rel('playlist_recording')} WHERE playlist_id = %s "
                      "ORDER BY position, id", [row["playlist_id"]]):
        found = _track(db, row["service"], t["mbid"])
        name = _name(db, t["mbid"], found) if found is not None else None
        if name:
            tracks.append(name)
    try:
        sent, answer = C.outside(row["service"], "create_playlist", account=account.get("external_user_id"),
                                 name=playlist["name"], public=bool(row["is_public"]),
                                 description=playlist["description"], tracks=tracks)
    except C.Refused as e:  # sent and refused: the request is kept with the refusal
        return {"status": "failed", "error": str(e), "sent": C.jsonb(e.sent), "finished_at": C.now(db)}
    return {"status": "done", "sent": C.jsonb(sent),
            "external_playlist_url": answer.get("url") if isinstance(answer, dict) else None,
            "finished_at": C.now(db)}


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    return {"status": "failed", "error": reason, "finished_at": C.now(db)}  # the app's clock, frozen in a test
