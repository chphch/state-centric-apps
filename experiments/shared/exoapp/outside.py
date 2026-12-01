"""The minimal code library's way to a service outside the app (../state_schema/README.md, the minimal code library's
server-side code; ../../../REQUIREMENTS.md §논문 서술, the minimal code library line): a server-side body that must ask
an outside service for something, or make it do something, calls it here.

    outside.call(service, op, **fields) -> value     one call; the service's answer
    outside.configured() -> bool                     whether the process has a way out (EXOAPP_OUTSIDE_URL)

Where a call goes. Nothing the experiments run leaves casablanca (../../../REQUIREMENTS.md §평가, the run environment
line): the deployment names the outside-service stand-in (../../story_success/harness/standin.py) in the environment
of the process that runs the bodies, and every call goes to it:
    EXOAPP_OUTSIDE_URL   http://<address>:<port> of the stand-in, on its private Docker network
    EXOAPP_OUTSIDE_RUN   the key of the run the call belongs to, which the run registered with the stand-in
A process without EXOAPP_OUTSIDE_URL has no way out: call() raises Unavailable at once, so the body fails as with a
service that cannot be reached (it fails closed). The stand-in records the call for its run and gives back the value
fixed in advance for the run's request, or the operation's fixed default.

What a call carries: a service and an operation of CATALOG, and as keyword arguments the fields that operation names,
with the values the app holds or the request gives. A field the body does not know is left out; a field CATALOG does
not name is refused here (BadCall), so the bodies and the experiment's expected receipts (story_success/scripts/
outside.py) use one vocabulary. Conventions: a track is "Artist – Title" (an en dash between spaces), an album
"Artist – Album", a date YYYY-MM-DD, a list in its order; account is the person's name on that service, user their
name in the app.

What comes back: the value in the shape CATALOG gives for the operation (`returns`), a JSON value. Refused when the
service answers that it will not do it, Unavailable when the stand-in cannot be reached or does not answer in TIMEOUT
seconds. Standard library only.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

TIMEOUT = 20  # seconds for one call
URL_ENV, RUN_ENV = "EXOAPP_OUTSIDE_URL", "EXOAPP_OUTSIDE_RUN"
RUN_HEADER = "X-Standin-Run"


def _op(fields: list[str], returns: str, effect: bool = False, personal: bool = False,
        unordered: tuple[str, ...] = (), takes: str = "") -> dict[str, Any]:
    return {"fields": fields, "returns": returns, "effect": effect, "personal": personal,
            "unordered": list(unordered), "takes": takes}


TRACKS = '["Artist – Title", ...]'
LOVED = '{"tracks": [{"track": "Artist – Title", "loved_at": "YYYY-MM-DD"}]}'
_STREAMING = {
    "list_playlists": _op(["account"], '{"playlists": [{"name": "...", "tracks": <how many>, "id": "..."}]}',
                          personal=True),
    "get_playlist_tracks": _op(["account", "playlist"], f'{{"name": "...", "tracks": {TRACKS}}}', personal=True),
    "create_playlist": _op(["account", "name", "public", "description", "tracks"], '{"id": "...", "url": "..."}',
                           effect=True, takes='public true or false; tracks ["Artist – Title", ...] in order'),
    "search_tracks": _op(["artist", "title", "album", "recording_mbid"],
                         '{"tracks": [{"track": "Artist – Title", "album": "...", "id": "...", "url": "..."}]}'),
}

# service -> operation -> the fields a call carries; the shape of what it gives back; whether it makes the service do or
# keep something (effect) rather than only read from it; whether what a read gives back is the person's own data that
# only that service keeps (personal: their playlists on a streaming service, their loved tracks), where any other read
# gives back reference data (a music database's recording, a place's name) that an app may also hold or an assistant
# may know; the list fields whose order does not matter (unordered: the events added to a calendar); and the form a
# field's value takes where it needs one (takes). Taken from
# what the experiment's requests ask of outside services (story_success's request sets, their "outside" texts), one
# vocabulary for every app.
CATALOG: dict[str, dict[str, dict[str, Any]]] = {
    # music: ListenBrainz's requests
    "musicbrainz": {
        "lookup_recording": _op(["artist", "title", "album"],
                                '{"recordings": [{"recording_mbid": "...", "track": "Artist – Title", "artists": '
                                '["..."], "album": "...", "release_mbid": "..."}]} (best match first; [] for none)'),
        "cover_colour": _op(["colour", "count"], takes='colour "#RRGGBB"', returns=
                            '{"releases": [{"album": "Artist – Album", "release_mbid": "...", "colour": "#RRGGBB", '
                            '"cover_url": "..."}]} (closest first)'),
        "cover_art": _op(["albums"], '{"covers": [{"album": "Artist – Album", "cover_url": "..."}]}',
                         unordered=("albums",), takes='albums ["Artist – Album", ...]')},
    "recommendation_engine": {
        "recommended_tracks": _op(["user"], '{"tracks": [{"track": "Artist – Title", "score": 0.0, '
                                            '"last_heard": "YYYY-MM-DD or null"}]} (best first)'),
        "similar_users": _op(["user"], '{"users": [{"user": "...", "similarity": 0.0}]} (most similar first)'),
        "fresh_releases": _op(["user"], '{"releases": [{"album": "Artist – Album", "score": 0.0, '
                                        '"release_date": "YYYY-MM-DD"}]} (best fit first)'),
        "radio": _op(["prompt", "mode", "count"], f'{{"tracks": {TRACKS}}}',
                     takes='prompt in the radio\'s own words (artist:(Big Thief), playlist:(Rainy Commute)); mode '
                           '"easy", "medium" or "hard"; count how many tracks'),
        "similar_artists": _op(["artists", "similar_artists", "tracks_per_artist"],
                               f'{{"artists": [{{"artist": "...", "similarity": 0.0}}], "tracks": {TRACKS}}}',
                               unordered=("artists",), takes='artists the seed artists\' names; similar_artists how '
                                                             'many similar artists; tracks_per_artist at most how many '
                                                             'tracks of each')},
    "spotify": _STREAMING,
    "apple_music": _STREAMING,
    "soundcloud": _STREAMING,
    "critiquebrainz": {"post_review": _op(["entity_type", "entity", "rating", "text"],
                                          '{"review_id": "...", "url": "..."}', effect=True,
                                          takes='entity_type "recording" (a track), "release" (an album) or "artist"; '
                                                'entity "Artist – Title", "Artist – Album" or the artist; rating 1 to '
                                                '5')},
    "lastfm": {"get_loved_tracks": _op(["user"], LOVED, personal=True)},
    "librefm": {"get_loved_tracks": _op(["user"], LOVED, personal=True)},
    "internet_archive": {"search_tracks": _op(["artist", "title", "album"],
                                              '{"tracks": [{"track": "Artist – Title", "album": "...", "url": "...", '
                                              '"artwork_url": "..."}]}')},
    # photos: Immich's requests
    "geocoding": {"reverse": _op(["lat", "lon"], '{"city": "...", "state": "...", "country": "..."}',
                                 takes="lat and lon as numbers"),
                  "search": _op(["name"], '{"places": [{"name": "...", "lat": 0.0, "lon": 0.0, "region": "...", '
                                          '"country": "..."}]}')},
    "home_assistant": {"webhook": _op(["url", "file_name", "date"], '{"status": 200, "reply": <what Home Assistant '
                                                                    'answers, JSON>}', effect=True,
                                      takes="file_name the photo's or video's file name; date YYYY-MM-DD")},
    "translation": {"translate": _op(["text", "target_language"], '{"text": "..."}',
                                     takes="target_language an ISO 639-1 code")},
    "text_recognition": {"read_text": _op(["photo"], '{"texts": [{"text": "...", "confidence": 0.0}]}')},
    # fitness: wger's requests
    "open_food_facts": {"product": _op(["barcode"], '{"found": true, "barcode": "...", "name": "...", "brand": "...", '
                                                    '"per_100g": {"energy_kcal": 0, "protein_g": 0, '
                                                    '"carbohydrates_g": 0, "sugar_g": 0, "fat_g": 0, '
                                                    '"saturated_fat_g": 0, "fibre_g": 0, "sodium_g": 0}}')},
    "language_detection": {"detect": _op(["text", "claimed_language"],
                                         '{"language": "<ISO 639-1 code>", "confidence": 0.0}',
                                         takes="claimed_language an ISO 639-1 code")},
    "calendar": {"add_events": _op(["calendar", "events"], '{"added": <how many events>}', effect=True,
                                   unordered=("events",),
                                   takes='calendar its name; events [{"date": "YYYY-MM-DD", "title": "..."}, ...], '
                                         'an all-day event each, a timed one with "time": "HH:MM" too')},
    # references: Zotero's requests (the app's server asks the web, Zotero's recognizer, the open-access resolver and a word processor)
    "web": {"fetch": _op(["url"], '{"status": 200, "content_type": "...", "file_name": "...", "content": "<the file, base64>"}')},
    "zotero_recognizer": {
        "recognize_pdf": _op(["text"], '{"match": {"itemType": "journalArticle", "title": "...", "creators": [{"firstName": "...", '
                                       '"lastName": "..."}], "date": "YYYY-MM-DD", "doi": "...", "publication": "..."} or null}'),
        "lookup_isbn": _op(["isbn"], '{"match": {"itemType": "book", "title": "...", "creators": [{"firstName": "...", "lastName": '
                                     '"..."}], "publisher": "...", "date": "YYYY-MM-DD", "isbn": "..."} or null}')},
    "open_access": {"find": _op(["doi", "url"], '{"copies": [{"url": "...", "version": "publishedVersion" or "acceptedVersion" or '
                                                '"submittedVersion"}]}')},
    "word_processor": {"run_task": _op(["processor", "document", "kind", "citation", "note", "style", "locale"],
                                       '{"ok": true} or {"ok": false, "error": "..."}', effect=True,
                                       takes="kind insertCitation, removeCitation, refresh, insertBibliography, removeBibliography, "
                                             "insertNote, unlink or export")},
    # any app
    "email": {"send": _op(["to", "subject", "text"], '{"accepted": true}', effect=True,
                          takes="to the address")},
}


class Unavailable(RuntimeError):
    """No way out: no stand-in configured, or it did not answer."""


class Refused(RuntimeError):
    """The service answered that it will not do it."""


class BadCall(ValueError):
    """A service, operation or field CATALOG does not have."""


def configured() -> bool:
    return bool(os.environ.get(URL_ENV))


def check(service: str, op: str, fields: dict[str, Any]) -> None:
    ops = CATALOG.get(service)
    if ops is None:
        raise BadCall(f"no outside service {service!r} (outside.CATALOG)")
    spec = ops.get(op)
    if spec is None:
        raise BadCall(f"{service} has no operation {op!r}: {sorted(ops)}")
    extra = sorted(set(fields) - set(spec["fields"]))
    if extra:
        raise BadCall(f"{service}.{op} takes {spec['fields']}, not {extra}")


def call(service: str, op: str, **fields: Any) -> Any:
    check(service, op, fields)
    url = os.environ.get(URL_ENV)
    if not url:
        raise Unavailable(f"{service} cannot be reached from here (no {URL_ENV})")
    body = json.dumps({"service": service, "op": op, "fields": fields}, ensure_ascii=False, default=str).encode()
    req = urllib.request.Request(f"{url.rstrip('/')}/call", data=body, method="POST",
                                 headers={"Content-Type": "application/json",
                                          RUN_HEADER: os.environ.get(RUN_ENV, "")})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            out = json.loads(res.read().decode() or "null")
    except urllib.error.HTTPError as e:
        try:
            out = json.loads(e.read().decode() or "null")
        except ValueError:
            out = None
        if isinstance(out, dict) and out.get("refused"):
            raise Refused(f"{service} refused: {out.get('error')}") from None
        raise Unavailable(f"{service}: the stand-in answered HTTP {e.code}: "
                          f"{(out or {}).get('error') if isinstance(out, dict) else ''}") from None
    except (OSError, ValueError) as e:
        raise Unavailable(f"{service} did not answer: {e}") from None
    if isinstance(out, dict) and out.get("refused"):
        raise Refused(f"{service} refused: {out.get('error')}")
    return out.get("value") if isinstance(out, dict) else out


def answer_keys(service: str, op: str) -> set[str]:
    """The top-level keys of the operation's answer, read from its shape in CATALOG."""
    text, depth, keys, i = CATALOG[service][op]["returns"], 0, set(), 0
    while i < len(text):
        ch = text[i]
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
        elif ch == '"':
            j = text.index('"', i + 1)
            if depth == 1 and text[j + 1:j + 2] == ":":
                keys.add(text[i + 1:j])
            i = j
        i += 1
    return keys


def catalog_text() -> str:
    """CATALOG as the experiment's prompts list it: each service's operations, fields and answers."""
    lines = []
    for service, ops in CATALOG.items():
        lines.append(f"- {service}:")
        for op, spec in ops.items():
            lines.append(f"    {op}({', '.join(spec['fields'])}) -> {spec['returns']}"
                         f"{'   [makes the service do or keep something]' if spec['effect'] else ''}"
                         + (f"\n        takes: {spec['takes']}" if spec["takes"] else ""))
    return "\n".join(lines)
