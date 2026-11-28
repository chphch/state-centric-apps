"""`publish_review` · server: follows listenbrainz.review (the state spec's App code). For a review still `pending`, it
posts the review to CritiqueBrainz with the user's `critiquebrainz` connection: what it reviews, its text, and its
rating when it has one.

How it differs from the interface, and why. The post goes to CritiqueBrainz through `_common.outside`, as
outside.py's `critiquebrainz.post_review`: entity_type `recording`, `release` (the review's `release_group`, an album)
or `artist`; entity "Artist – Title" or "Artist – Album" from the app's copy of MusicBrainz, or the review's
entity_name when the copy does not hold it (and for an artist); rating; text. That vocabulary has no field for the
MBID, the language or the licence, so the post carries none of them. The body records the post in `sent` and writes
status `published` and published_at, with critiquebrainz_review_id the `review_id` of the answer, NULL when no answer
comes back (a process without the stand-in gets none: _common). CritiqueBrainz's refusal (outside.Refused) is the
review's failure, kept with the post. The connection's tokens are not renewed: the stand-in for the service takes
none. A review whose user is no longer connected to CritiqueBrainz fails at once.
"""
from __future__ import annotations

from typing import Any

import _common as C

from exoapp.server_worker import Permanent

PENDING = "status = 'pending'"
ENTITY_TYPE = {"recording": "recording", "release_group": "release", "artist": "artist"}  # the review's -> the post's


def _entity(db: Any, row: dict[str, Any]) -> str | None:
    """What the review is of, as the vocabulary names it."""
    kind, mbid, name = row["entity_type"], row["entity_mbid"], row.get("entity_name")
    found = None
    if kind == "recording":
        r = C.one(db, f"SELECT artist_credit_name, name FROM {db.rel('musicbrainz_recording')} "
                      "WHERE recording_mbid = %s", [mbid])
        found = C.track(r["artist_credit_name"], r["name"]) if r else None
    elif kind == "release_group":
        r = C.one(db, f"SELECT artist_credit_name, release_group_name FROM {db.rel('musicbrainz_release')} "
                      "WHERE release_group_mbid = %s ORDER BY release_mbid LIMIT 1", [mbid])
        found = C.track(r["artist_credit_name"], r["release_group_name"]) if r else None
    return found or name or mbid


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    if not C.connected(db, row["user_id"], "critiquebrainz"):
        raise Permanent("CritiqueBrainz is no longer connected")
    try:
        post, answer = C.outside("critiquebrainz", "post_review",
                                 entity_type=ENTITY_TYPE.get(row["entity_type"], row["entity_type"]),
                                 entity=_entity(db, row), rating=row.get("rating"), text=row["review_text"])
    except C.Refused as e:  # sent and refused: the post is kept with the refusal
        return {"status": "failed", "error": str(e), "sent": C.jsonb(e.sent)}
    return {"status": "published", "sent": C.jsonb(post),
            "critiquebrainz_review_id": (answer or {}).get("review_id") if isinstance(answer, dict) else None,
            "published_at": C.now(db)}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"status": "failed", "error": reason}
