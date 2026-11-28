"""What the server-side bodies of ListenBrainz c3 share (server_worker.load_bodies imports a module whose name starts
with _ as a helper, not a body).

Every call to another service goes through `outside` (Spotify, Apple Music, SoundCloud, CritiqueBrainz, Last.fm), in
the vocabulary of the minimal code library's way out, exoapp/outside.py: a service, one of its operations, and the
fields that operation takes (a track as "Artist – Title"). A body records the call in the queue row's `sent` column, as
it sent it, and reads what the service gives back from the answer. A process with a way out (outside.configured(): the
deployment names the outside-service stand-in in EXOAPP_OUTSIDE_URL) sends the call there. One without it, as the
step-3 deployment and step 4's copies on casablanca are, sends nothing and gets no answer (None): the body then
reports the call made, and what the service would give back (a URL, an id, loved tracks) stays out of its outcome, as
the state spec allows for a service that gives none back. A service that refuses raises outside.Refused, which the
body keeps as the request's failure; one that cannot be reached raises outside.Unavailable, which the worker tries
again.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from exoapp import outside as O


class Refused(Exception):
    """The service answered that it will not do it (outside.Refused); `sent` is the call it refused."""

    def __init__(self, message: str, sent: dict[str, Any]):
        super().__init__(message)
        self.sent = sent


def outside(service: str, op: str, **fields: Any) -> tuple[dict[str, Any], Any]:
    """The call as `sent` records it, and the service's answer (None when this process has no way out). A field with
    no value is left out, as outside.py asks for a field the body does not know; a field its vocabulary does not have
    is refused (outside.BadCall) whether or not the call goes out, so a body that runs without the stand-in still
    speaks its vocabulary. A refusal raises Refused with the call; outside.Unavailable passes on to the worker."""
    given = {k: v for k, v in fields.items() if v is not None}
    O.check(service, op, given)
    sent = {"service": service, "op": op, "fields": given}
    try:
        return sent, (O.call(service, op, **given) if O.configured() else None)
    except O.Refused as e:
        raise Refused(str(e), sent) from None


def now(db: Any) -> dt.datetime:
    """The app's clock (exoapp.now(): the transaction's start, or the moment a test froze it)."""
    return db.query("SELECT exoapp.now() AS now")[0]["now"]


def jsonb(value: Any) -> Any:
    """A Python value as a jsonb parameter (psycopg does not send a dict as JSON on its own)."""
    from psycopg.types.json import Jsonb  # noqa: PLC0415 - the server process has psycopg; the bodies load there

    return Jsonb(value)


def one(db: Any, sql: str, params: list[Any]) -> dict[str, Any] | None:
    rows = db.query(sql, params)
    return rows[0] if rows else None


def connected(db: Any, user_id: Any, service: str) -> dict[str, Any] | None:
    """The user's connection to the service (its row of external_service_oauth), or None."""
    return one(db, f"SELECT external_user_id FROM {db.rel('external_service_oauth')} WHERE user_id = %s "
                   "AND service = %s", [user_id, service])


def track(artist: Any, title: Any) -> str | None:
    """A track as outside.py's vocabulary writes it, "Artist – Title" (an en dash between spaces)."""
    artist, title = str(artist or "").strip(), str(title or "").strip()
    return f"{artist} – {title}" if artist and title else (title or None)
