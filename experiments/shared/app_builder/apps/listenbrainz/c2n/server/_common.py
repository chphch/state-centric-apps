"""What the server-side bodies of ListenBrainz c2n share (server_worker.load_bodies imports a module whose name starts
with _ as a helper, not a body). Neither body calls a service outside the app: an import reads the uploaded file, and
the statistics jobs read the app's own tables and its SQL functions.
"""
from __future__ import annotations

import datetime as dt
from typing import Any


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


def escaped(name_sql: str) -> str:
    """SQL for a musicbrainz_id as listens.user_name holds it (utils.py#escape: each backslash doubled, a backslash
    before each double quote, a newline as a backslash and n)."""
    return (f"replace(replace(replace({name_sql}, E'\\\\', E'\\\\\\\\'), '\"', E'\\\\\"'), chr(10), E'\\\\n')")


def notification(db: Any, user_sql: str, message_sql: str) -> str:
    """An INSERT of a `notification` event (listenbrainz.user_timeline_event) for the users a FROM item gives: user_sql
    is that item, aliased x, with a column uid (and any the message reads). Its parameters come after the message's,
    as the text places them."""
    return (f"INSERT INTO {db.rel('user_timeline_event')} (user_id, event_type, metadata) "
            f"SELECT x.uid, 'notification', jsonb_build_object('message', {message_sql}, 'creator', 'listenbrainz') "
            f"FROM {user_sql}")
