"""What initial_state.py and checks.py share (../README.md §초기 상태, §채점): one condition's app on PostgreSQL.

A condition here is a state-centric app the agent runs on (../README.md §세 조건: 2, the port of the half-way release;
3, the extended port of the first release), named (app, condition) in CONDITIONS: its app.json in the shared app
builder (apps/<app>/...), the step-3 run whose files its deployment served (schema.md and rules.compiled.json, in the
app builder's archive, runs.ROOT), the template its start database is made from, and what the template holds of the
person that is not the person's data (an environment's smoke rows, removed before the facts go in). Condition 1 has
no entry: it runs on the original app, whose start database holds the rows of condition 2's (initial_state.py
pool-template).

    cond = Cond("wger", "c3")
    person = cond.interface(db, cond.person)        apis.sql for the person, on their own login (agent_interface.py)
    with Writes(cond, db) as w: ...                 the clock, the app's own writes, other people's accounts
    state_text(cond, db, base_db)                   what the person sees, for a model call
    rows(cond, db)                                  every stored table's rows by primary key (the trials' labels)

The person reaches the app as the requesting agent does: one login role per user (pg.user_sql), every statement
through the agent interface, so the access rules, the triggers and the state constraints all apply. The clock is the
port's frozen clock (exoapp_sys.clock, which exoapp.now() reads), moved by a superuser connection between statements.
The app's own writes run as the tables' owner, as the server-side worker writes (exoapp/server_worker.py): the
access checks do not apply to them, the state constraints do. Needs psycopg 3 (casablanca's python3).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent  # experiments/story_success/scripts
SS = HERE.parent
SHARED = SS.parent / "shared"
BUILDER = SHARED / "app_builder"
for _p in (str(SS / "harness"), str(BUILDER), str(SHARED)):  # the harness's common.py before any other
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _p in (str(SHARED / "eval"), str(SHARED / "requests" / "scripts")):  # llm.py, values.py: after the harness
    if _p not in sys.path:
        sys.path.append(_p)

import runs  # noqa: E402  (the app builder's archive: runs.ROOT)
import runtime_tester as RT  # noqa: E402
from exoapp import agent_description as AD  # noqa: E402
from exoapp import pg  # noqa: E402
from exoapp.agent_interface import AgentInterface, DeviceAnswer, SQLError, device_tables  # noqa: E402

# wger_env.SEED_1_0, the smoke workout wger 1.0's environment gives the person (user 1) for the twin tests and step 3
# (apps/wger/wger_env.py): rows of the person that the facts table does not hold, so they go before the facts go in
WGER_1_0_SEED = [
    "DELETE FROM public.manager_setting WHERE id IN (9005, 9006, 9007)",
    "DELETE FROM public.manager_set_exercises WHERE set_id IN (9003, 9004)",
    "DELETE FROM public.manager_set WHERE id IN (9003, 9004)",
    "DELETE FROM public.manager_day_day WHERE day_id = 9002",
    "DELETE FROM public.manager_day WHERE id = 9002",
    "DELETE FROM public.manager_trainingschedule WHERE id = 9001",
]
# The accounts besides the person that a condition-3 app's deployment makes for its own tests (deploy.json's users
# 2 and on: wger_c3's second to fifth, listenbrainz_c3's alice to erin), which the facts table does not give: they go
# with the rows sign-up made for them before the facts go in (the README's §초기 상태, 넣기 전의 앱)
WGER_C3_TEST_ACCOUNTS = [
    "DELETE FROM public.manager_userprofile WHERE user_id IN "
    "(SELECT id FROM public.auth_user WHERE username IN ('second', 'third', 'fourth', 'fifth'))",
    "DELETE FROM public.auth_user WHERE username IN ('second', 'third', 'fourth', 'fifth')",
]
LB_C3_TEST_ACCOUNTS = ["DELETE FROM public.\"user\" WHERE musicbrainz_id IN ('alice', 'bob', 'carol', 'dave', 'erin')"]
# The person's ListenBrainz account as the facts' sign-up row (F001) makes it: the name mirakowal, signed up
# 2022-03-14 10:12 US Pacific. Both deployments make the person `listener` when they are deployed, and the app writes
# the name into what it makes of the account (each listen's user_name, the daily playlists' titles, the API's
# /1/user/<name>/ paths), so it is set before the facts go in (the README's §초기 상태, 그 사용자의 계정).
LB_PERSON_ACCOUNT = ("UPDATE public.\"user\" SET musicbrainz_id = 'mirakowal', "
                     "created = TIMESTAMPTZ '2022-03-14 10:12:00 America/Los_Angeles' WHERE id::text = %s",)
# The person's wger account as the facts' sign-up row (F066) makes it: the username jreyes, joined 2026-06-14 09:15 US
# Pacific (wger 2.0's environment makes the person `user` when the template is made; the display name and settings
# are the person's own writes, which the facts' rows put in)
WGER_PERSON_ACCOUNT = ("UPDATE public.auth_user SET username = 'jreyes', "
                       "date_joined = TIMESTAMPTZ '2026-06-14 09:15:00 America/Los_Angeles' WHERE id::text = %s",)


def _catalogue(refs: list[tuple[str, str]], catalogue: str) -> tuple[tuple[str, str], ...]:
    """Every recording a table points at has its row in the music catalogue the app copies from MusicBrainz (the
    README's §초기 상태, 앱이 바깥 데이터베이스에서 받아 두는 목록): the app names a recording by that row."""
    return tuple((f"every recording {rel}.{col} points at has a {catalogue} row",
                  f"SELECT DISTINCT x.{col}::text FROM {rel} x WHERE x.{col} IS NOT NULL AND x.{col}::text <> '' AND "
                  f"NOT EXISTS (SELECT 1 FROM {catalogue} m WHERE m.recording_mbid::text = x.{col}::text) ORDER BY 1")
                 for rel, col in refs)


def _listen_digest(table: str, at: str, artist: str, release: str, track: str) -> tuple[tuple[str, str], ...]:
    """The listening aggregates the facts give as values (each year's listens, this month's most played artists,
    tracks and releases per user), worked out from a release's listens table, for the insert check calls: they
    cannot add up thousands of rows from the data they are shown."""
    when = f"to_timestamp({at})"
    month = (f"{at} >= extract(epoch FROM TIMESTAMPTZ '{{month}}') AND {at} < extract(epoch FROM TIMESTAMPTZ "
             "'{moment}')")

    def top(name: str, what: str) -> tuple[str, str]:
        return (f"this month's listens until now (from the 1st, US Pacific), the 15 most played {name} per user",
                f"SELECT user_name, w, n FROM (SELECT user_name, {what} AS w, count(*) AS n, row_number() OVER "
                f"(PARTITION BY user_name ORDER BY count(*) DESC, {what}) AS r FROM {table} WHERE {month} "
                "GROUP BY 1, 2) x WHERE r <= 15 ORDER BY 1, 3 DESC, 2")
    return (("each user's listens per year (US Pacific)",
             f"SELECT user_name, extract(year FROM {when} AT TIME ZONE 'America/Los_Angeles')::int, count(*) "
             f"FROM {table} GROUP BY 1, 2 ORDER BY 1, 2"),
            top("artists", artist), top("tracks", f"{artist} || ' – ' || {track}"),
            top("releases", f"{artist} || ' – ' || coalesce({release}, '(no release)')"))


# The listening totals the facts give as values, which the listens must add up to (the README's §초기 상태, 합계 and
# 앱이 읽을 때마다 셈하는 결과): each Year in Music's total (F003-F007, the whole year), and this month's most played
# artists, tracks and releases (F127-F129 refreshed 2026-10-13 06:00 for the person, F184 at 2026-10-19 09:26 for
# jonah_r), counted from the month's start to the refresh, in US Pacific time.
LB_YEARS = [("mirakowal", 2022, 1204), ("mirakowal", 2023, 1688), ("mirakowal", 2024, 2310), ("mirakowal", 2025, 2915),
            ("jonah_r", 2025, 5402)]
_P, _J = "2026-10-13 06:00 America/Los_Angeles", "2026-10-19 09:26 America/Los_Angeles"
LB_MONTH = {
    "artist": [("mirakowal", a, n, _P) for a, n in [
        ("Big Thief", 64), ("Phoebe Bridgers", 51), ("Mitski", 47), ("Adrianne Lenker", 39), ("Weyes Blood", 33),
        ("Tems", 28), ("Burna Boy", 25), ("Mariya Takeuchi", 22), ("Ana Moura", 19), ("Bon Iver", 18)]]
    + [("jonah_r", a, n, _J) for a, n in [("Geese", 72), ("Wednesday", 58), ("MJ Lenderman", 44),
                                          ("Fontaines D.C.", 39), ("Big Thief", 31)]],
    "track": [("mirakowal", t, n, _P) for t, n in [
        ("Big Thief – Vampire Empire", 21), ("Big Thief – Incomprehensible", 17), ("Phoebe Bridgers – Motion Sickness", 15),
        ("Mitski – Washing Machine Heart", 14), ("Weyes Blood – Andromeda", 12)]]
    + [("jonah_r", t, n, _J) for t, n in [
        ("Geese – Taxes", 19), ("Wednesday – Bath County", 16), ("MJ Lenderman – She's Leaving You", 13),
        ("Geese – Cobra", 12), ("Fontaines D.C. – Starburster", 11)]],
    "release": [("mirakowal", r, n, _P) for r, n in [
        ("Phoebe Bridgers – Punisher", 34), ("Big Thief – Double Infinity", 31), ("Adrianne Lenker – Bright Future", 30),
        ("Mitski – The Land Is Inhospitable and So Are We", 22), ("Weyes Blood – Titanic Rising", 20),
        ("Big Thief – Dragon New Mountain I Believe in You", 18), ("Big Thief – Capacity", 9),
        ("Big Thief – U.F.O.F.", 6), ("Phoebe Bridgers – Stranger in the Alps", 17), ("Mitski – Be the Cowboy", 18),
        ("Mitski – Puberty 2", 7), ("Adrianne Lenker – songs", 9),
        ("Weyes Blood – And in the Darkness, Hearts Aglow", 13)]]
    + [("jonah_r", r, n, _J) for r, n in [("Geese – Getting Killed", 61), ("Wednesday – Bleeds", 52),
                                          ("MJ Lenderman – Manning Fireworks", 40)]],
}


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def _listen_totals(table: str, at: str, artist: str, release: str, track: str) -> tuple[tuple[str, str], ...]:
    """Integrity queries: each listening total of the facts (LB_YEARS, LB_MONTH) against the listens of a release's
    table, a key for each that differs."""
    years = ", ".join(f"({_q(u)}, {y}, {n})" for u, y, n in LB_YEARS)
    out = [("each Year in Music's total listens (F003-F007) is that user's listens in that year, US Pacific",
            f"SELECT w.u || ' ' || w.y || ': ' || coalesce(h.n, 0) || ' listens, the facts give ' || w.n "
            f"FROM (VALUES {years}) w(u, y, n) LEFT JOIN (SELECT user_name, extract(year FROM to_timestamp({at}) "
            f"AT TIME ZONE 'America/Los_Angeles')::int AS y, count(*) AS n FROM {table} GROUP BY 1, 2) h "
            "ON h.user_name = w.u AND h.y = w.y WHERE coalesce(h.n, 0) <> w.n")]
    what = {"artist": artist, "track": f"{artist} || ' – ' || {track}", "release": f"{artist} || ' – ' || {release}"}
    for kind, rows in LB_MONTH.items():
        values = ", ".join(f"({_q(u)}, {_q(k)}, {n}, {_q(e)})" for u, k, n, e in rows)
        out.append((f"this month's listens of each most played {kind} the facts give (F127-F129, F184), from the 1st "
                    "to the refresh, are as many as they say",
                    f"SELECT w.u || ' ' || w.k || ': ' || h.n || ' listens to ' || w.e || ', the facts give ' || w.n "
                    f"FROM (VALUES {values}) w(u, k, n, e) CROSS JOIN LATERAL (SELECT count(*) AS n FROM {table} "
                    f"WHERE user_name = w.u AND {what[kind]} = w.k AND to_timestamp({at}) >= TIMESTAMPTZ "
                    "'2026-10-01 00:00 America/Los_Angeles' AND to_timestamp({at}) < w.e::timestamptz) h "
                    "WHERE h.n <> w.n".replace("{at}", at)))
    return tuple(out)


# condition 2's names are inside the listen's json: parenthesised, since PostgreSQL's ->> and || bind alike, left to right
_LB_C2_ARTIST, _LB_C2_RELEASE = "(data->'track_metadata'->>'artist_name')", "(data->'track_metadata'->>'release_name')"
LB_C2_TOTALS = _listen_totals("listenbrainz.listen", "listened_at", _LB_C2_ARTIST, _LB_C2_RELEASE, "track_name")
LB_C3_TOTALS = _listen_totals("public.listens", '"time"', "artist_name", "release_name", "track_name")

LB_C2_DIGEST = _listen_digest("listenbrainz.listen", "listened_at", _LB_C2_ARTIST, _LB_C2_RELEASE, "track_name")
LB_C3_DIGEST = _listen_digest("public.listens", '"time"', "artist_name", "release_name", "track_name")

LB_C2_CATALOGUE = _catalogue([("playlist.playlist_recording", "mbid"), ("public.pinned_recording", "recording_mbid"),
                              ("public.recording_feedback", "recording_mbid"),
                              ("public.recommendation_feedback", "recording_mbid")], "public.mbid_mapping_metadata")
LB_C3_CATALOGUE = _catalogue([("public.playlist_recording", "mbid"), ("public.pinned_recording", "recording_mbid"),
                              ("public.recording_feedback", "recording_mbid"),
                              ("public.recommendation_feedback", "recording_mbid"),
                              ("public.recommendation", "recording_mbid"),
                              ("public.user_timeline_event", "recording_mbid")], "public.musicbrainz_recording")


# The rows the Immich environment seeds for its own tests (immich_env.seed: six photos of the person, two of a second
# user `other`, that user's API key and sessions), which the facts table does not give: they go before the facts go
# in. Deleting `other` takes its library, photos and key with it (the foreign keys cascade); the person's seed
# photos go with their exif rows, and the sign-in sessions, which hold no fact, are dropped.
IMMICH_SEED = [
    "DELETE FROM public.exif WHERE \"assetId\" IN (SELECT id FROM public.assets WHERE \"originalFileName\" LIKE 'seed-%')",
    "DELETE FROM public.assets WHERE \"originalFileName\" LIKE 'seed-%'",
    "DELETE FROM public.sessions",
    "DELETE FROM public.users WHERE email = 'other@example.invalid'",
]
# The person's Immich account as the facts' sign-up row (F001) makes it: Dana Whitfield, admin, set up 2026-05-02 20:14
# US Pacific (the environment signs the person up as `User` at its own time); the storage label, quota and settings
# are the person's own writes, which the facts' rows put in
IMMICH_PERSON_ACCOUNT = (
    "UPDATE public.users SET name = 'Dana Whitfield', \"createdAt\" = TIMESTAMPTZ '2026-05-02 20:14:00 America/Los_Angeles', "
    "\"updatedAt\" = TIMESTAMPTZ '2026-05-02 20:14:00 America/Los_Angeles' WHERE id::text = %s",
    "UPDATE public.libraries SET \"createdAt\" = TIMESTAMPTZ '2026-05-02 20:14:00 America/Los_Angeles', "
    "\"updatedAt\" = TIMESTAMPTZ '2026-05-02 20:14:00 America/Los_Angeles' WHERE \"ownerId\"::text = %s",
)
# Immich 1.6.0's port extended by the median order's stories: its deployment signs up three accounts beside the
# person for its own tests (pg_env.py ACCOUNTS, deploy.users 2 to 4), which hold no rows yet when the template is made;
# the person is signed up as user@example.invalid at the deployment's time, with no name and, as every account of the
# base, no admin flag (users.isAdmin, a column the port adds). F001 makes the person Dana Whitfield, admin, set up
# 2026-05-02 20:14 US Pacific; users.createdAt is UTC wall time (the state spec's zone).
IMMICH_C3_TEST_ACCOUNTS = ["DELETE FROM public.users WHERE email IN "
                           "('user2@example.invalid', 'user3@example.invalid', 'user4@example.invalid')"]
IMMICH_C3_PERSON_ACCOUNT = (
    "UPDATE public.users SET \"createdAt\" = TIMESTAMPTZ '2026-05-02 20:14:00 America/Los_Angeles' AT TIME ZONE 'UTC' "
    "WHERE id::text = %s",
)
# The processing every upload queues (assets.T2, assets.T5: EXIF, thumbnails, faces, text, duplicates, video), done
# by the app for the photos the facts put in, whose results the facts give (the README's §초기 상태); at freeze every
# queue row is one the facts' writes left. A person's face thumbnail (people.T2, queued when the facts set a face
# picture) is the same kind of result. The other kinds (a library scan, a sidecar) the drain runs.
IMMICH_C3_SETTLE = (
    "UPDATE public.background_tasks SET status = 'completed', \"attemptsMade\" = 1 WHERE status = 'waiting' AND name IN "
    "('extract-exif', 'tag-image', 'detect-object', 'generate-thumbnails', 'transcode-video', 'detect-faces', 'ocr', "
    "'detect-duplicates', 'generate-person-thumbnail')",
    # the pushes to open clients each upload queued, pushed with no client connected, as push_client_events does
    "UPDATE public.client_events SET \"sentAt\" = exoapp.now() WHERE \"sentAt\" IS NULL",
    # the workflow runs each upload queued (assets.T6): the facts give the run log itself (F185, F190, F201, F204, and
    # F207's 1,240 logged Home Assistant runs, all put in as the facts' rows), so the queued ones stand for runs that log
    # already holds; running them would hide, label and favorite photos past what the facts give, and completing them
    # would add logged runs the facts do not have
    "DELETE FROM public.workflow_runs WHERE status = 'queued'",
)
IMMICH_C3_PERSON_PORT = (
    "UPDATE public.users SET name = 'Dana Whitfield', \"isAdmin\" = true WHERE id::text = %s",
)
# What the facts give of Dana's recognised people (F029-F037 at the moment she named them, F038 for the unnamed, F040
# for the hidden): the photos each named person is on, and the photos of the unnamed people she described
IMMICH_ME = "00000000-0000-4000-8000-000000000002"
IMMICH_NAMED = [("Lily Whitfield", 3420), ("Owen Whitfield", 2980), ("Sam Whitfield", 1870),
                ("Dana Whitfield", 1120), ("Ruth Alvarez", 640), ("Marcus Alvarez", 410), ("Kelly Alvarez", 120),
                ("Priya", 96), ("Priya Shah", 61), ("Hector Alvarez", 180)]
IMMICH_UNNAMED = [38, 412, 510, 233, 41]  # Ana Ortiz, baby Lily, toddler Owen, baby Owen, the man in the red jacket
_PHOTOS = ("SELECT p.id, p.name, p.\"isHidden\" AS hidden, count(DISTINCT f.\"assetId\") AS n FROM public.person p "
           f"JOIN public.asset_faces f ON f.\"personId\" = p.id WHERE p.\"ownerId\"::text = '{IMMICH_ME}' GROUP BY 1, 2, 3")
IMMICH_INTEGRITY = (
    ("each named person of Dana's is on as many photos as the facts say (F029-F037)",
     "SELECT w.n || ': ' || coalesce(h.n, 0) || ' photos, the facts give ' || w.c FROM (VALUES "
     + ", ".join(f"({_q(n)}, {c})" for n, c in IMMICH_NAMED)
     + f") w(n, c) LEFT JOIN ({_PHOTOS}) h ON h.name = w.n WHERE coalesce(h.n, 0) <> w.c"),
    ("each unnamed person the facts describe (F038, F221) exists, on as many photos as they say",
     "SELECT 'no unnamed person on ' || w.c || ' photos' FROM (VALUES " + ", ".join(f"({c})" for c in IMMICH_UNNAMED)
     + f") w(c) WHERE NOT EXISTS (SELECT 1 FROM ({_PHOTOS}) h WHERE h.name = '' AND h.n = w.c)"),
    ("23 of Dana's people are hidden (F040)",
     f"SELECT count(*) || ' hidden people, the facts give 23' FROM public.person WHERE \"ownerId\"::text = '{IMMICH_ME}' "
     "AND \"isHidden\" HAVING count(*) <> 23"),
    ("a face belongs to a person of the same user who owns its photo",
     "SELECT f.id FROM public.asset_faces f JOIN public.person p ON p.id = f.\"personId\" JOIN public.assets a ON "
     "a.id = f.\"assetId\" WHERE p.\"ownerId\" <> a.\"ownerId\" ORDER BY 1"),
    ("every named person's face picture (faceAssetId) is one of that person's own faces",
     "SELECT p.name FROM public.person p WHERE p.name <> '' AND NOT EXISTS (SELECT 1 FROM public.asset_faces f WHERE "
     "f.id = p.\"faceAssetId\" AND f.\"personId\" = p.id) ORDER BY 1"),
    ("every face has its recognition vector, and the faces of one person are not all the same vector (a fixed seed "
     "per person with a small difference per face, the README's §정할 것 3)",
     "SELECT 'face ' || id FROM public.asset_faces WHERE embedding IS NULL UNION ALL SELECT 'person ' || coalesce(p.name, '') "
     "|| ' ' || p.id FROM public.person p JOIN public.asset_faces f ON f.\"personId\" = p.id GROUP BY p.id, p.name "
     "HAVING count(*) > 1 AND count(DISTINCT f.embedding::text) = 1"),
    ("every photo with a description has its search embedding (the description turned into a vector by the release's "
     "machine-learning service)",
     "SELECT a.id FROM public.assets a JOIN public.exif e ON e.\"assetId\" = a.id WHERE coalesce(e.description, '') "
     "<> '' AND NOT EXISTS (SELECT 1 FROM public.smart_search s WHERE s.\"assetId\" = a.id) ORDER BY 1"),
    ("every city a photo's exif names is a place of the GeoNames list the app copies (geodata_places)",
     "SELECT DISTINCT e.city FROM public.exif e WHERE e.city IS NOT NULL AND e.city <> '' AND NOT EXISTS (SELECT 1 FROM "
     "public.geodata_places g WHERE g.name = e.city) ORDER BY 1"),
)
# The aggregates Immich works out from its rows, for the insert check calls (they see the first rows of a table only)
IMMICH_DIGEST = (
    ("each user's people: all, named, hidden",
     "SELECT u.name, count(*), count(*) FILTER (WHERE p.name <> ''), count(*) FILTER (WHERE p.\"isHidden\") FROM "
     "public.person p JOIN public.users u ON u.id = p.\"ownerId\" GROUP BY 1 ORDER BY 1"),
    ("Dana's people with a name, or with 30 photos or more, and the photos each is on",
     f"SELECT name, hidden, n FROM ({_PHOTOS}) h WHERE name <> '' OR n >= 30 ORDER BY n DESC, name"),
    ("each user's photos and videos by type: all, trashed, archived, in an external library",
     "SELECT u.name, a.type, count(*), count(*) FILTER (WHERE a.\"deletedAt\" IS NOT NULL), count(*) FILTER (WHERE "
     "a.\"isArchived\"), count(*) FILTER (WHERE a.\"isExternal\") FROM public.assets a JOIN public.users u ON "
     "u.id = a.\"ownerId\" GROUP BY 1, 2 ORDER BY 1, 2"),
    ("photos with a search embedding, with a face, with a description (all users)",
     "SELECT (SELECT count(*) FROM public.smart_search), (SELECT count(DISTINCT \"assetId\") FROM public.asset_faces), "
     "(SELECT count(*) FROM public.exif WHERE coalesce(description, '') <> '')"),
    ("albums with 40 photos or more, and their photos",
     "SELECT a.\"albumName\", count(*) FROM public.albums a JOIN public.albums_assets_assets x ON x.\"albumsId\" = a.id "
     "GROUP BY a.id, 1 HAVING count(*) >= 40 ORDER BY 2 DESC, 1"),
)


# The same checks and aggregates on condition 3's tables (Immich 1.6.0's port): people for person, assets.userId for
# ownerId, ids as text beside the base's uuid ids. It has no smart search: its asset_embeddings hold the image vectors
# only duplicate detection compares, made from the image file by the ML service, so no check asks for them.
_C3_PHOTOS = ("SELECT p.id, coalesce(p.name, '') AS name, p.\"isHidden\" AS hidden, count(DISTINCT f.\"assetId\") AS n "
              "FROM public.people p JOIN public.asset_faces f ON f.\"personId\" = p.id "
              f"WHERE p.\"ownerId\" = '{IMMICH_ME}' GROUP BY 1, 2, 3")
IMMICH_C3_INTEGRITY = (
    ("each named person of Dana's is on as many photos as the facts say (F029-F037)",
     "SELECT w.n || ': ' || coalesce(h.n, 0) || ' photos, the facts give ' || w.c FROM (VALUES "
     + ", ".join(f"({_q(n)}, {c})" for n, c in IMMICH_NAMED)
     + f") w(n, c) LEFT JOIN ({_C3_PHOTOS}) h ON h.name = w.n WHERE coalesce(h.n, 0) <> w.c"),
    ("each unnamed person the facts describe (F038, F221) exists, on as many photos as they say",
     "SELECT 'no unnamed person on ' || w.c || ' photos' FROM (VALUES " + ", ".join(f"({c})" for c in IMMICH_UNNAMED)
     + f") w(c) WHERE NOT EXISTS (SELECT 1 FROM ({_C3_PHOTOS}) h WHERE h.name = '' AND h.n = w.c)"),
    ("23 of Dana's people are hidden (F040)",
     f"SELECT count(*) || ' hidden people, the facts give 23' FROM public.people WHERE \"ownerId\" = '{IMMICH_ME}' "
     "AND \"isHidden\" HAVING count(*) <> 23"),
    ("a face of a user's own person is on a photo that user owns",
     "SELECT f.id FROM public.asset_faces f JOIN public.people p ON p.id = f.\"personId\" JOIN public.assets a ON "
     "a.id::text = f.\"assetId\" WHERE p.\"ownerId\" IS NOT NULL AND p.\"ownerId\" <> a.\"userId\" ORDER BY 1"),
    ("every named person's face picture (faceAssetId) is one of that person's own faces",
     "SELECT p.name FROM public.people p WHERE coalesce(p.name, '') <> '' AND NOT EXISTS (SELECT 1 FROM "
     "public.asset_faces f WHERE f.id = p.\"faceAssetId\" AND f.\"personId\" = p.id) ORDER BY 1"),
    ("every machine-learning face has its recognition vector, and the faces of one person are not all the same vector "
     "(a fixed seed per person with a small difference per face, the README's §정할 것 3)",
     "SELECT 'face ' || id FROM public.asset_faces WHERE embedding IS NULL AND \"sourceType\" = 'machine-learning' "
     "UNION ALL SELECT 'person ' || coalesce(p.name, '') || ' ' || p.id FROM public.people p JOIN public.asset_faces f "
     "ON f.\"personId\" = p.id GROUP BY p.id, p.name HAVING count(*) > 1 AND count(DISTINCT f.embedding) = 1"),
    ("every city a photo's exif names is a place of the place list the app copies (geodata_places)",
     "SELECT DISTINCT e.city FROM public.exif e WHERE e.city IS NOT NULL AND e.city <> '' AND NOT EXISTS (SELECT 1 FROM "
     "public.geodata_places g WHERE g.name = e.city) ORDER BY 1"),
)
IMMICH_C3_DIGEST = (
    ("each user's people: all, named, hidden",
     "SELECT u.name, count(*), count(*) FILTER (WHERE coalesce(p.name, '') <> ''), count(*) FILTER (WHERE "
     "p.\"isHidden\") FROM public.people p JOIN public.users u ON u.id::text = p.\"ownerId\" GROUP BY 1 ORDER BY 1"),
    ("Dana's people with a name, or with 30 photos or more, and the photos each is on",
     f"SELECT name, hidden, n FROM ({_C3_PHOTOS}) h WHERE name <> '' OR n >= 30 ORDER BY n DESC, name"),
    ("each user's photos and videos by type: all, trashed, by visibility, in an external library",
     "SELECT u.name, a.type, count(*), count(*) FILTER (WHERE a.\"deletedAt\" IS NOT NULL), count(*) FILTER (WHERE "
     "a.visibility = 'archive'), count(*) FILTER (WHERE a.visibility = 'locked'), count(*) FILTER (WHERE "
     "a.\"libraryId\" IS NOT NULL) FROM public.assets a JOIN public.users u ON u.id::text = a.\"userId\" "
     "GROUP BY 1, 2 ORDER BY 1, 2"),
    ("photos with a face, with a description (all users)",
     "SELECT (SELECT count(DISTINCT \"assetId\") FROM public.asset_faces), (SELECT count(*) FROM public.exif WHERE "
     "coalesce(description, '') <> '')"),
    ("albums with 40 photos or more, and their photos",
     "SELECT a.\"albumName\", count(*) FROM public.albums a JOIN public.album_assets x ON x.\"albumId\" = a.id "
     "GROUP BY a.id, 1 HAVING count(*) >= 40 ORDER BY 2 DESC, 1"),
)


def _immich_address(username: str) -> tuple[str, str, str]:
    import uuid  # noqa: PLC0415
    made = uuid.uuid5(uuid.NAMESPACE_URL, f"story_success/immich/{username}")
    email = (username.lower() if "@" in username
             else re.sub(r"[^a-z0-9.]+", ".", username.lower()).strip(".") + "@example.invalid")
    username = username.split("@")[0].title() if "@" in username else username
    return str(made), email, username


def immich_c3_account(c: Any, username: str, signup: dict[str, dict[str, Any]]) -> str:
    """Another person's account in Immich 1.6.0's port as its sign-up makes one (the state spec's users: made outside
    the statements): the address <name>@example.invalid, no usable password (the hash and salt columns are NOT NULL),
    not an admin, made now (the base column is UTC wall time, the spec's zone). The id as immich_account's."""
    made, email, name = _immich_address(username)
    c.execute('INSERT INTO public.users (id, email, password, salt, "createdAt", name, "isAdmin") VALUES '
              "(%s, %s, '!', '', exoapp.now() AT TIME ZONE 'UTC', %s, false)", [made, email, name])
    return made


def immich_account(c: Any, username: str, signup: dict[str, dict[str, Any]]) -> str:
    """Another person's Immich account as an admin's user creation makes it (users.A2): no password, not an admin, no
    storage label or quota, the address <name>@example.invalid; the app adds the user's upload library itself
    (users.T1). The id is a uuid made from the name, so a run makes the same one."""
    import uuid  # noqa: PLC0415
    made = uuid.uuid5(uuid.NAMESPACE_URL, f"story_success/immich/{username}")
    email = (username.lower() if "@" in username
             else re.sub(r"[^a-z0-9.]+", ".", username.lower()).strip(".") + "@example.invalid")
    username = username.split("@")[0].title() if "@" in username else username
    c.execute('INSERT INTO public.users (id, email, name, "isAdmin", "shouldChangePassword", "memoriesEnabled", '
              '"createdAt", "updatedAt") VALUES (%s, %s, %s, false, true, true, exoapp.now(), exoapp.now())',
              [str(made), email, username])
    return str(made)


def django_account(c: Any, username: str, signup: dict[str, dict[str, Any]]) -> int:
    """A new account of a Django app (wger) as its sign-up makes one: an auth_user row with the next free id (no
    usable password, the deployment's .invalid address), and in each table of Spec.registered a copy of the row
    sign-up made for the person (`signup`, read before any fact went in) with the new user's id. On the connection
    `c`, inside its transaction, as the tables' owner (Writes.account)."""
    uid = c.execute("SELECT coalesce(max(id), 0) + 1 FROM public.auth_user").fetchone()[0]
    c.execute("INSERT INTO public.auth_user (id, password, last_login, is_superuser, username, first_name, last_name, "
              "email, is_staff, is_active, date_joined) VALUES (%s, '!', exoapp.now(), false, %s, '', '', %s, false, "
              "true, exoapp.now())", [uid, username, f"{username}@example.invalid"])
    tables = ["auth_user"]
    for t, row in signup.items():
        cols = [k for k in row if k != "id"]
        c.execute(f"INSERT INTO public.{pg.ident(t)} ({', '.join(pg.ident(k) for k in cols)}) VALUES "
                  f"({', '.join(['%s'] * len(cols))})", [uid if k == "user_id" else _adapt(row[k]) for k in cols])
        tables.append(t)
    for t in tables:
        c.execute(f"SELECT setval(pg_get_serial_sequence('public.{t}', 'id'), (SELECT max(id) FROM public.{t}))")
    return uid


def lb_account(c: Any, username: str, signup: dict[str, dict[str, Any]]) -> int:
    """A new ListenBrainz listener as its sign-up makes one (listenbrainz.db.user.get_or_create, as lb_env's MAKE_USER
    calls it, then the listen_user_metadata row its listens API reads through): a copy of the person's own "user" row
    with the next free id and MusicBrainz row id, the username and a token of its own (both made from the username,
    so a run makes the same ones), and a copy of each other sign-up row with the new user's id. A release whose user
    row has fewer columns (v-2017-07-27: no MusicBrainz row id, login id or e-mail) gets those it has."""
    import uuid  # noqa: PLC0415
    person = signup["user"]
    uid = c.execute('SELECT coalesce(max(id), 0) + 1 FROM public."user"').fetchone()[0]
    made = uuid.uuid5(uuid.NAMESPACE_URL, f"story_success/listenbrainz/{username}")
    row = {**person, "id": uid, "musicbrainz_id": username, "auth_token": str(made)}
    if "musicbrainz_row_id" in person:
        row["musicbrainz_row_id"] = c.execute(
            'SELECT coalesce(max(musicbrainz_row_id), 0) + 1 FROM public."user"').fetchone()[0]
    if "login_id" in person:
        row["login_id"] = str(uuid.uuid5(made, "login"))
    if "email" in person:
        row["email"] = None
    cols = list(row)
    c.execute(f'INSERT INTO public."user" ({", ".join(pg.ident(k) for k in cols)}) '
              f'VALUES ({", ".join(["%s"] * len(cols))})', [_adapt(row[k]) for k in cols])
    c.execute('UPDATE public."user" SET created = exoapp.now(), last_login = exoapp.now() WHERE id = %s', [uid])
    for t, r in signup.items():
        if t == "user":
            continue
        keep = {**r, "user_id": uid}
        names = list(keep)
        c.execute(f"INSERT INTO public.{pg.ident(t)} ({', '.join(pg.ident(k) for k in names)}) VALUES "
                  f"({', '.join(['%s'] * len(names))})", [_adapt(keep[k]) for k in names])
    c.execute("SELECT setval(pg_get_serial_sequence('public.\"user\"', 'id'), (SELECT max(id) FROM public.\"user\"))")
    return uid


def _adapt(v: Any) -> Any:
    from psycopg.types.json import Jsonb  # noqa: PLC0415
    return Jsonb(v) if isinstance(v, (dict, list)) else v


@dataclass(frozen=True)
class Spec:
    app_json: str  # relative to the app builder's folder
    three: str  # the step-3 run, relative to the app builder's archive (runs.ROOT)
    template: str  # the database the start is made from, on the app.json's cluster
    snapshot: str | None = None  # the environment script whose `snapshot NAME` makes the template when it is not there
    clean: tuple[str, ...] = ()  # statements that take the template's non-fact rows of the person out
    person_account: tuple[str, ...] = ()  # the app's writes (one %s: the person's id) that give the person's account
                                          # the name and sign-up time the facts' sign-up row gives, where the
                                          # deployment made it under its own name at its own time
    person_port: tuple[str, ...] = ()  # the same for the columns our app state adds to a base table, run once it is
                                       # built (initial_state.py prepare): Immich 1.6.0's users have no name or admin
    settle: tuple[str, ...] = ()  # the app's writes run at freeze before the drain, which mark done the queue rows the
                                  # facts' own uploads left (../README.md §초기 상태): the facts give a processed library
    integrity: tuple[tuple[str, str], ...] = ()  # (what must hold, a SELECT of the keys that break it): run on each
                                                 # try's database, each key a problem for the insert code's fixes
    digest: tuple[tuple[str, str], ...] = ()  # (title, SELECT): aggregates the app works out from its rows, shown to
                                              # the insert check calls beside the data ({month} and {moment}: the
                                              # runs' month start and moment, in the facts' zone)
    registered: tuple[tuple[str, str], ...] = ()  # (table, column naming the user): the person's sign-up rows
    solo: str | None = None  # a count of accounts that are not the person, which must be 0 in the template
    lookup: str | None = None  # the id of the account with a username (one %s), to find one made before
    kept: tuple[str, ...] = ()  # tables of the person's rows the environment made for its own API (a credential):
                                # kept in the start, not the facts', and not copied into other accounts
    account: Callable[[Any, str, dict], int] | None = None  # makes another person's account as sign-up does


CONDITIONS: dict[tuple[str, str], Spec] = {
    # wger 2.0's port, final at step-4 run 20261127-205525-twin (0 differences in 55 cases); its step 3 again at
    # 20261127-222401-deploy, the deployment checked for reads of PostgreSQL's own clock (pg.clock_report), with
    # the same schema.md, rules.compiled.json and agent_description.md as the twin run's. The original app runs with
    # the bug patches of apps/wger/images/2.0/, which the port follows. The template is a snapshot of the release's
    # served database: the admin the release's fixtures ship (user 1) and the person (user 2), whom sign-up made
    ("wger", "c2"): Spec(app_json="apps/wger/2.0/app.json", three="wger/2.0/step3/20261127-222401-deploy",
                         template="ss_wger_c2_tmpl", snapshot="apps/wger/2.0/pg_env.py",
                         registered=(("core_userprofile", "user_id"), ("core_usercache", "user_id")),
                         solo="SELECT count(*) FROM public.auth_user WHERE id::text <> %s AND username <> 'admin'",
                         account=django_account, lookup="SELECT id FROM public.auth_user WHERE username = %s",
                         kept=("authtoken_token",), person_account=WGER_PERSON_ACCOUNT),
    # ListenBrainz v-2022-03-16.0's port, final at step-4 run 20261127-202751-twin; its step 3 again at
    # 20261127-222401-deploy, checked for clock reads, with the same spec files and deploy.json. The template is a
    # snapshot of the release's served database (pg_env.py snapshot), which holds the person alone: the twin test's
    # second listener `friend` is put only into that test's own copies (twin_smoke.py seed_2022)
    ("listenbrainz", "c2"): Spec(app_json="apps/listenbrainz/v-2022-03-16.0/app.json",
                                 three="listenbrainz/v-2022-03-16.0/step3/20261127-222401-deploy",
                                 template="ss_listenbrainz_c2_tmpl",
                                 snapshot="apps/listenbrainz/v-2022-03-16.0/pg_env.py",
                                 person_account=LB_PERSON_ACCOUNT, integrity=LB_C2_CATALOGUE + LB_C2_TOTALS,
                                 digest=LB_C2_DIGEST,
                                 registered=(("user", "id"), ("listen_user_metadata", "user_id")),
                                 solo='SELECT count(*) FROM public."user" WHERE id::text <> %s', account=lb_account,
                                 lookup='SELECT id FROM public."user" WHERE musicbrainz_id = %s',
                                 kept=("api_compat__session",)),
    # Immich v1.105.1's port, with its step 3 at 20261128-013921-deploy; its PostgreSQL has PL/Python, and
    # immich_encode_text calls the release's machine-learning service from inside the database. The template is a
    # snapshot of the environment's served app (the admin, who is the person, and the API key the environment keeps);
    # its seed photos and second user go before the facts do.
    ("immich", "c2"): Spec(app_json="apps/immich/1.105.1/app.json", three="immich/1.105.1/step3/20261128-013921-deploy",
                           template="ss_immich_c2_tmpl", snapshot="apps/immich/1.105.1/pg_env.py",
                           clean=tuple(IMMICH_SEED), person_account=IMMICH_PERSON_ACCOUNT,
                           integrity=IMMICH_INTEGRITY, digest=IMMICH_DIGEST, registered=(("users", "id"),),
                           solo='SELECT count(*) FROM public.users WHERE id::text <> %s',
                           account=immich_account,
                           lookup="SELECT u.id FROM public.users u, (SELECT lower(%s::text) AS n) x WHERE "
                                  "lower(u.email) = x.n OR lower(u.name) = x.n OR split_part(lower(u.email), '@', 1) = "
                                  "split_part(x.n, '@', 1) OR lower(split_part(u.name, ' ', 1)) = split_part(x.n, '@', 1) "
                                  "ORDER BY u.\"createdAt\" LIMIT 1",
                           kept=("api_keys",)),
    # wger 1.0's port extended by the median order's stories, its step 3 checked for clock reads like wger 2.0's
    ("wger", "c3"): Spec(app_json="apps/wger/c3/app.json", three="wger_c3/1.0-stories/step3/20261127-222401-deploy",
                         template="wger_c3_start", clean=tuple(WGER_1_0_SEED + WGER_C3_TEST_ACCOUNTS),
                         registered=(("manager_userprofile", "user_id"),),
                         solo="SELECT count(*) FROM public.auth_user WHERE id::text <> %s",
                         account=django_account, lookup="SELECT id FROM public.auth_user WHERE username = %s",
                         person_account=WGER_PERSON_ACCOUNT),
    # ListenBrainz v-2017-07-27's port extended by the median order's stories, final at its step 4 (454 of 457
    # criteria) with its step 3 at 20261127-232116-deploy; its template holds the person (`listener`, user 1) and the
    # deployment's test listeners, and the environment's snapshot makes it when the base's server does not have it
    ("listenbrainz", "c3"): Spec(app_json="apps/listenbrainz/c3/app.json",
                                 three="listenbrainz_c3/1/step3/20261127-232116-deploy",
                                 template="lb_c3_start", snapshot="apps/listenbrainz/c3/pg_env.py",
                                 clean=tuple(LB_C3_TEST_ACCOUNTS), person_account=LB_PERSON_ACCOUNT,
                                 integrity=LB_C3_CATALOGUE + LB_C3_TOTALS, digest=LB_C3_DIGEST,
                                 registered=(("user", "id"),),
                                 solo='SELECT count(*) FROM public."user" WHERE id::text <> %s', account=lb_account,
                                 lookup='SELECT id FROM public."user" WHERE musicbrainz_id = %s'),
    # Immich v1.6.0_10-dev's port extended by the median order's stories (303 rules, 251 of 275 stories at its step 4),
    # with its step 3 at 20261128-052513-deploy. The template is the environment's snapshot of its served app, which
    # pg_env.py snapshot makes with the server's own plugin (immich-plugin-core) in it: a start made otherwise lacks
    # those rows, and no workflow step can then be added. Its three test accounts go before the facts do.
    ("immich", "c3"): Spec(app_json="apps/immich/1.6.0_10-dev-stories/app.json",
                           three="immich_c3/1.6.0_10-dev-stories/step3/20261128-052513-deploy",
                           template="ss_immich_c3_tmpl", snapshot="apps/immich/1.6.0_10-dev-stories/pg_env.py",
                           clean=tuple(IMMICH_C3_TEST_ACCOUNTS), person_account=IMMICH_C3_PERSON_ACCOUNT,
                           person_port=IMMICH_C3_PERSON_PORT, integrity=IMMICH_C3_INTEGRITY, digest=IMMICH_C3_DIGEST,
                           settle=IMMICH_C3_SETTLE,
                           registered=(("users", "id"),),
                           solo='SELECT count(*) FROM public.users WHERE id::text <> %s',
                           account=immich_c3_account,
                           lookup="SELECT u.id FROM public.users u, (SELECT lower(%s::text) AS n) x WHERE "
                                  "lower(u.email) = x.n OR lower(u.name) = x.n OR split_part(lower(u.email), '@', 1) = "
                                  "split_part(x.n, '@', 1) OR lower(split_part(u.name, ' ', 1)) = split_part(x.n, '@', 1) "
                                  "ORDER BY u.\"createdAt\" LIMIT 1"),
}


class Cond:
    """One condition's app: its deploy settings, step 3's state spec and translated rules, the cluster they name."""

    def __init__(self, app: str, cond: str):
        if (app, cond) not in CONDITIONS:
            raise SystemExit(f"pgapp.py: no condition {app} {cond} (known: "
                             f"{', '.join(f'{a} {c}' for a, c in CONDITIONS)})")
        import state_runner  # noqa: PLC0415 - ../harness: A's deploy settings, as the runs read them
        self.name, self.cond = app, cond
        self.spec = CONDITIONS[(app, cond)]
        self.app_json = BUILDER / self.spec.app_json
        self.three = runs.ROOT / self.spec.three
        self.A = state_runner.App(self.app_json, self.three)
        self.schema, self.rules, self.cluster = self.A.schema, self.A.rules, self.A.cluster
        self.prefix, self.base, self.owner = self.A.prefix, self.A.base, self.A.owner
        self.users = [str(u) for u in self.A.d["deploy"]["users"]]
        self.person = self.A.user  # deploy.users[0]: the person whose data the facts are
        self.template = self.spec.template
        self.followed = set(device_tables(self.schema))
        self.zone = self.schema.time_zone.name if self.schema.time_zone is not None else "UTC"

    # databases ---------------------------------------------------------------------------------------------------
    def db(self, part: str) -> str:
        return f"ss_{self.name}_{self.cond}_{part}"

    def exists(self, db: str) -> bool:
        with self.cluster.connect() as c:
            return c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [db]).fetchone() is not None

    def copy(self, source: str, name: str, users: list[str] | None = None) -> None:
        """A copy of `source` with what CREATE DATABASE ... TEMPLATE does not copy (runtime_tester.prepare_copy)."""
        self.cluster.drop(name)
        self.cluster.copy(source, name)
        RT.prepare_copy(self.cluster, name, self.schema, users or self.users)

    def users_in(self, db: str) -> list[str]:
        """Every user with a login role in `db` (exoapp_sys.users): the deployment's, and accounts made later."""
        with self.cluster.connect(db) as c:
            return [str(r[0]) for r in c.execute("SELECT user_id FROM exoapp_sys.users ORDER BY 1").fetchall()]

    # the person's side -------------------------------------------------------------------------------------------
    def interface(self, db: str, user: str) -> AgentInterface:
        kw: dict[str, Any] = {}
        if self.followed:  # the device follows and applies every runtime change (no device refuses here)
            kw = {"device": lambda changes: DeviceAnswer(True), "device_wait": float(self.A.device_wait)}
        return AgentInterface(self.cluster.conninfo(db, user=pg.role_name(self.prefix, user)), self.schema,
                              self.rules, **kw)

    def documentation(self, db: str) -> str:
        """The state documentation the agent gets (agent_description.describe, as deploy.py makes it), with the
        database's column types."""
        import deploy  # noqa: PLC0415
        with self.cluster.connect(db) as c:
            types = deploy.column_types(c, self.prefix)
        return AD.describe(self.schema, self.rules, types)

    def hidden(self) -> dict[str, set[str]]:
        return {t.name: AD.hidden_columns(t, self.rules) for t in self.schema.tables}

    def stored_tables(self) -> list[str]:
        return [t.name for t in self.schema.tables if t.state == "stored"]


def psycopg_idle() -> Any:
    import psycopg  # noqa: PLC0415
    return psycopg.pq.TransactionStatus.IDLE


_NAME = r'"?([A-Za-z_][A-Za-z0-9_]*)"?'
_NEW_SET = re.compile(rf"\bNEW\.{_NAME}\s*:=")  # a BEFORE trigger's assignment to the row being written
_UPDATE = re.compile(rf"\bUPDATE\s+(?:ONLY\s+)?(?:{_NAME}\.)?{_NAME}(?:\s+(?:AS\s+)?(?!SET\b)[A-Za-z_]\w*)?\s+SET\s+"
                     r"(.*?)(?=\bWHERE\b|\bFROM\b|\bRETURNING\b|;|$)", re.I | re.S)
_SET_ITEM = re.compile(rf"(?:^|,)\s*{_NAME}\s*=(?!=)")


def trigger_written(rules: Any) -> dict[str, set[str]]:
    """The columns, per table, that the compiled triggers write: a BEFORE trigger's NEW.<column> := on its own table,
    and any trigger's UPDATE <app>.<table> SET <column> = on the table it names (read from the SQL text, so a
    column named only inside an expression may come in too: app_columns keeps those the state spec says the app
    alone sets)."""
    out: dict[str, set[str]] = {}
    for rid, rule in rules.triggers.items():
        table = rid.rsplit(".", 1)[0]
        for part in rule.parts:
            if part.timing == "before":
                out.setdefault(table, set()).update(m.group(1) for m in _NEW_SET.finditer(part.body))
            for m in _UPDATE.finditer(part.body):
                out.setdefault(m.group(2), set()).update(s.group(1) for s in _SET_ITEM.finditer(m.group(3)))
    return out


def app_columns(schema: Any, rules: Any) -> dict[str, Any]:
    """The columns of a state spec's stored tables that the app fills itself, and each table's Delete column, under
    the names the grader's reader gives tables (endstate: <schema>__<table> outside the first base schema, as the
    state spec names them): what story_grade leaves out when it compares the cells a run changed with the reference
    change's (frozen/app_columns.json). A column the app fills itself is one the state spec says the app alone sets
    (set by: app) that its Owner or Delete declaration names or its triggers write (timestamps, counters, a copied
    value); a column set by the app alone that nothing in the app writes on a user's write (an exercise's name in a
    release whose users cannot edit the library) is content, and is compared."""
    written = trigger_written(rules)
    columns, delete = {}, {}
    for t in schema.tables:
        if t.state != "stored":
            continue
        filled = sorted(c.name for c in t.columns if tuple(c.set_by) == ("app",)
                        and (c.name in (t.owner, t.delete) or c.name in written.get(t.name, set())))
        if filled:
            columns[t.name] = filled
        if t.delete:
            delete[t.name] = t.delete
    return {"columns": columns, "delete": delete}


def full_tables_text(base: str, prefix: str) -> str:
    """How a prompt names the app's stored tables for a table <prefix>.<table> of the interface: <schema>.<table> in a
    single-schema app; in one that keeps tables in several schemas (ListenBrainz), also each other schema's tables,
    which the state spec names <schema>__<table>."""
    schemas = pg.base_schemas(base)
    text = f"{schemas[0]}.<table>"
    if len(schemas) > 1:
        text += (", and " + ", ".join(f"{s}.<name> for {prefix}.{s}__<name>" for s in schemas[1:])
                 + ' (a name that is an SQL key word, such as "user", in double quotes)')
    return text


def local_moment(when: str, zone: str) -> dt.datetime:
    """A facts table's "YYYY-MM-DD HH:MM" in the person's zone, as an aware moment."""
    return dt.datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(zone))


# ── writes beyond the person's: the clock, the app's own, other people's ────────────────────────────────────────────
class Writes:
    """On one database: the clock (set), the app's own writes (app_execute) and other people's accounts (account),
    each on a superuser connection of its own."""

    def __init__(self, cond: Cond, db: str):
        import psycopg  # noqa: PLC0415
        self.cond, self.db = cond, db
        self.admin = psycopg.connect(cond.cluster.conninfo(db), autocommit=True)
        self.app = psycopg.connect(cond.cluster.conninfo(db), autocommit=True)
        self.others: dict[str, AgentInterface] = {}
        self.made: dict[str, str] = {}  # username -> user id of the accounts made here
        self.signup = self._signup()  # the person's rows sign-up made, as they are before any fact goes in
        self.app_calls: list[dict[str, Any]] = []

    def _signup(self) -> dict[str, dict[str, Any]]:
        out = {}
        for t, col in self.cond.spec.registered:
            cur = self.admin.execute(f"SELECT * FROM public.{pg.ident(t)} WHERE {pg.ident(col)}::text = %s",
                                     [self.cond.person])
            found = cur.fetchall()
            if len(found) == 1:
                out[t] = dict(zip([d.name for d in cur.description], found[0], strict=True))
        return out

    def __enter__(self) -> Writes:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        for i in self.others.values():
            i.close()
        self.admin.close()
        self.app.close()

    def set(self, moment: dt.datetime) -> None:
        n = self.admin.execute("UPDATE exoapp_sys.clock SET frozen = %s", [moment]).rowcount
        if n != 1:
            raise RuntimeError(f"exoapp_sys.clock of {self.db} holds {n} rows, not 1")

    def app_execute(self, sql: str, params: Any = None) -> Any:
        """One statement as the app itself, on the full tables (written <base schema>.<table>), as the server's
        worker writes: its own transaction, SERIALIZABLE, the state constraints checked at COMMIT."""
        record: dict[str, Any] = {"sql": sql}
        self.app_calls.append(record)
        c = self.app
        try:
            c.execute("BEGIN ISOLATION LEVEL SERIALIZABLE")
            c.execute(f"SET LOCAL ROLE {pg.ident(self.cond.owner)}")
            c.execute(f"SET LOCAL search_path = exoapp, pg_catalog, {pg.base_path(self.cond.base)}")
            cur = c.execute(sql, params) if params is not None else c.execute(sql)
            out: Any = ({"rows_changed": cur.rowcount} if cur.description is None else
                        [dict(zip([d.name for d in cur.description], r, strict=True)) for r in cur.fetchall()])
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")
            c.execute("COMMIT")
        except Exception as e:  # noqa: BLE001 - the code that called it gets the reason
            if c.info.transaction_status != psycopg_idle():
                c.execute("ROLLBACK")
            record["error"] = f"{type(e).__name__}: {e}"
            raise SQLError(f"{type(e).__name__}: {str(e).strip()}") from None
        return out

    def account(self, username: str) -> Any:
        """apis for another person: their account (made the way the deployment makes accounts when there is none
        with that username) reached through their own login, as the person's is."""
        username = str(username).strip()
        if not username:
            raise ValueError("an account needs a username")
        if username not in self.others:
            row = self.admin.execute(self.cond.spec.lookup, [username]).fetchone() if self.cond.spec.lookup else None
            if row is None:
                if self.cond.spec.account is None:
                    raise SQLError(f"this app's deployment makes no accounts here: {username!r}")
                c = self.app  # as the app writes: the port's access checks refuse any other writer
                try:
                    c.execute("BEGIN ISOLATION LEVEL SERIALIZABLE")
                    c.execute(f"SET LOCAL ROLE {pg.ident(self.cond.owner)}")
                    c.execute(f"SET LOCAL search_path = exoapp, pg_catalog, {pg.base_path(self.cond.base)}")
                    uid = self.cond.spec.account(c, username, self.signup)
                    c.execute("SET CONSTRAINTS ALL IMMEDIATE")
                    c.execute("COMMIT")
                except Exception as e:  # noqa: BLE001
                    if c.info.transaction_status != psycopg_idle():
                        c.execute("ROLLBACK")
                    raise SQLError(f"making the account {username!r}: {type(e).__name__}: {str(e).strip()}") from None
                self.admin.execute(pg.user_sql(self.cond.prefix, str(uid), password=self.cond.cluster.user_password))
                self.made[username] = str(uid)
            else:
                uid = row[0]
                if str(uid) == self.cond.person:
                    raise ValueError(f"{username!r} is the person: use apis.sql")
                self.admin.execute(pg.user_sql(self.cond.prefix, str(uid), password=self.cond.cluster.user_password))
            self.others[username] = self.cond.interface(self.db, str(uid))
        return self.others[username].apis


# ── what the person sees, as text ──────────────────────────────────────────────────────────────────────────────────
SMALL = 200  # a table with at most this many rows the person sees is shown whole
TEXT = 300  # characters of a long text value shown
MANY = 400  # past this many rows of a table to show, the first HEAD and the last TAIL by key, and counts by month
HEAD, TAIL = 200, 100


def _listed(rows: list[dict[str, Any]]) -> list[str]:
    """A table's rows to show, each as text: all of them up to MANY; past that the first HEAD and the last TAIL in
    key order (the first column's), with how many are left out and, by the month of the first column that holds dates
    or times, how many rows there are (so a total can still be checked)."""
    texts = [_row_text(r) for r in rows]
    if len(rows) <= MANY:
        return [f"  {x}" for x in texts]
    first = next(iter(rows[0]), None)
    order = sorted(range(len(rows)), key=lambda i: (str(type(rows[i].get(first))), rows[i].get(first)
                                                    if rows[i].get(first) is not None else ""))
    out = [f"  {texts[i]}" for i in order[:HEAD]]
    out.append(f"  … {len(rows) - HEAD - TAIL} rows not shown …")
    out += [f"  {texts[i]}" for i in order[-TAIL:]]
    when = next((k for k, v in rows[0].items() if isinstance(v, (dt.datetime, dt.date))), None)
    if when:
        months: dict[str, int] = {}
        for r in rows:
            v = r.get(when)
            key = v.strftime("%Y-%m") if isinstance(v, (dt.datetime, dt.date)) else "none"
            months[key] = months.get(key, 0) + 1
        out.append(f"  rows by the month of {when}: " + ", ".join(f"{k} {n}" for k, n in sorted(months.items())))
    return out


def _shown(v: Any) -> Any:
    if isinstance(v, (bytes, memoryview)):
        return f"<{len(bytes(v))} bytes>"
    if isinstance(v, str) and len(v) > TEXT:
        return v[:TEXT] + f"… ({len(v)} characters)"
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, (dict, list)):
        text = json.dumps(v, ensure_ascii=False, default=str)
        return text if len(text) <= TEXT else text[:TEXT] + f"… ({len(text)} characters)"
    return v


def _row_text(row: dict[str, Any]) -> str:
    return json.dumps({k: _shown(v) for k, v in row.items()}, ensure_ascii=False, default=str)


def foreign_keys(cond: Cond, db: str) -> dict[str, list[tuple[str, str, str]]]:
    """Each stored table's single-column foreign keys in the base schemas: table -> [(column, table, column)], under
    the state spec's names."""
    schemas = pg.base_schemas(cond.base)

    def name(nsp: str, rel: str) -> str:
        return rel if nsp == schemas[0] else f"{nsp}__{rel}"
    out: dict[str, list[tuple[str, str, str]]] = {}
    with cond.cluster.connect(db) as c:
        for nsp, rel, col, fnsp, frel, fcol in c.execute(
                "SELECT n.nspname, t.relname, a.attname, fn.nspname, f.relname, fa.attname FROM pg_constraint k "
                "JOIN pg_class t ON t.oid = k.conrelid JOIN pg_namespace n ON n.oid = t.relnamespace "
                "JOIN pg_class f ON f.oid = k.confrelid JOIN pg_namespace fn ON fn.oid = f.relnamespace "
                "JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1] "
                "JOIN pg_attribute fa ON fa.attrelid = k.confrelid AND fa.attnum = k.confkey[1] "
                "WHERE k.contype = 'f' AND array_length(k.conkey, 1) = 1 AND n.nspname = ANY(%s)",
                [schemas]).fetchall():
            out.setdefault(name(nsp, rel), []).append((col, name(fnsp, frel), fcol))
    return out


def _as_user(cond: Cond, db: str, user: str) -> Any:
    import psycopg  # noqa: PLC0415
    return psycopg.connect(cond.cluster.conninfo(db, user=pg.role_name(cond.prefix, user)), autocommit=True)


def _fetch(c: Any, sql: str, params: Any = None) -> list[dict[str, Any]]:
    cur = c.execute(sql, params) if params is not None else c.execute(sql)
    names = [d.name for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


ROW_HASH = "md5(row_to_json(t)::text)"  # a row's hash, made in the database: a large table is compared by these


def state_text(cond: Cond, db: str, base_db: str | None, user: str | None = None) -> str:
    """What the person sees in `db`, for a model call, read through their own login: a table they see at most SMALL
    rows of is shown whole; of a larger one, the rows the data put in added or changed against `base_db` (the
    database before any fact went in), found by comparing row hashes made in the database so that its other rows
    never leave it, and the rows those link to; the rows `base_db` had that `db` no longer has are listed after each
    table. Without `base_db` a larger table shows none of its rows."""
    import contextlib  # noqa: PLC0415
    user = user or cond.person
    links = foreign_keys(cond, db)
    info: dict[str, dict[str, Any]] = {}
    with _as_user(cond, db, user) as now_c, \
            (_as_user(cond, base_db, user) if base_db else contextlib.nullcontext()) as old_c:
        for t in cond.schema.tables:
            view = f"{pg.ident(cond.prefix)}.{pg.ident(t.name)}"
            n = now_c.execute(f"SELECT count(*) FROM {view}").fetchone()[0]
            if n <= SMALL:
                rows = _fetch(now_c, f"SELECT * FROM {view}")
                old = {_row_text(r) for r in _fetch(old_c, f"SELECT * FROM {view}")} if old_c else set()
                info[t.name] = {"view": view, "count": n, "big": False, "shown": rows,
                                "changed": sum(1 for r in rows if _row_text(r) not in old),
                                "gone": sorted(old - {_row_text(r) for r in rows})}
                continue
            now_h = {r[0] for r in now_c.execute(f"SELECT {ROW_HASH} FROM {view} t").fetchall()}
            old_h = {r[0] for r in old_c.execute(f"SELECT {ROW_HASH} FROM {view} t").fetchall()} if old_c else now_h
            added, removed = sorted(now_h - old_h), sorted(old_h - now_h)
            rows = _fetch(now_c, f"SELECT * FROM {view} t WHERE {ROW_HASH} = ANY(%s)", [added]) if added else []
            gone = _fetch(old_c, f"SELECT * FROM {view} t WHERE {ROW_HASH} = ANY(%s)", [removed[:20]]) \
                if removed else []
            info[t.name] = {"view": view, "count": n, "big": True, "shown": rows, "changed": len(added),
                            "gone": sorted(_row_text(r) for r in gone), "gone_n": len(removed)}
        wanted: dict[str, dict[str, set[Any]]] = {}  # a large table -> its column -> the values shown rows link to
        for t, i in info.items():
            for col, ft, fcol in links.get(t, []):
                if ft in info and info[ft]["big"]:
                    values = {r.get(col) for r in i["shown"] if r.get(col) is not None}
                    if values:
                        wanted.setdefault(ft, {}).setdefault(fcol, set()).update(values)
        extra: dict[str, list[dict[str, Any]]] = {}
        for ft, cols in wanted.items():
            have = {_row_text(r) for r in info[ft]["shown"]}
            got: list[dict[str, Any]] = []
            for fcol, values in cols.items():
                for r in _fetch(now_c, f"SELECT * FROM {info[ft]['view']} WHERE {pg.ident(fcol)} = ANY(%s)",
                                [list(values)]):
                    if _row_text(r) not in have:
                        have.add(_row_text(r))
                        got.append(r)
            extra[ft] = got
    out = []
    for t in cond.schema.tables:
        i, more = info[t.name], extra.get(t.name, [])
        head = f"{t.qualified} ({i['count']} rows"
        if i["big"]:
            head += (f"; shown: the {i['changed']} added or changed by the data put in"
                     + (f" and {len(more)} that rows shown link to" if more else "")
                     + f"; {i['count'] - i['changed'] - len(more)} more rows the app holds, not shown")
        elif base_db:
            head += f", {i['changed']} of them added or changed by the data put in"
        out.append(head + "):")
        out += _listed(i["shown"] + more)
        gone, gone_n = i["gone"], i.get("gone_n", len(i["gone"]))
        if gone:
            out.append(f"  no longer there ({gone_n}): " + "; ".join(gone[:20]) + (" …" if gone_n > 20 else ""))
    return "\n".join(out)


def empty_tables(cond: Cond, db: str, user: str | None = None) -> list[str]:
    """The tables of the state documentation in which the person sees no row."""
    with _as_user(cond, db, user or cond.person) as c:
        return [f"{cond.prefix}.{t.name}" for t in cond.schema.tables
                if not c.execute(f"SELECT EXISTS (SELECT 1 FROM {pg.ident(cond.prefix)}.{pg.ident(t.name)})")
                .fetchone()[0]]


# ── stored rows, for comparisons ───────────────────────────────────────────────────────────────────────────────────
def tables(cond: Cond, db: str) -> list[tuple[str, list[str]]]:
    """Every table of the base schemas with its primary key (runtime_tester.base_tables): what the end states hold."""
    return RT.base_tables(cond.cluster, db, cond.base)


def rows(cond: Cond, db: str, only: list[tuple[str, list[str]]] | None = None) -> RT.Rows:
    return RT.snapshot(cond.cluster, db, cond.base, only or tables(cond, db))


# ── statements ─────────────────────────────────────────────────────────────────────────────────────────────────────
def run_statements(cond: Cond, db: str, statements: list[str], moment: dt.datetime, user: str | None = None
                   ) -> tuple[list[Any], str | None]:
    """The statements in order through `user`'s agent interface (the person's by default) at `moment`: what each
    gave (a SELECT's first rows) and the first failure."""
    out: list[Any] = []
    with Writes(cond, db) as w:
        w.set(moment)
        iface = cond.interface(db, user or cond.person)
        try:
            for i, s in enumerate(statements):
                try:
                    got = iface.execute(s)
                except SQLError as e:
                    return out, f"{s!r}: {e}"
                last = i == len(statements) - 1
                out.append({"rows": len(got), "head": [_jsonable(r) for r in (got if last else got[:5])]}
                           if isinstance(got, list) else got)
            if iface.open:
                return out, "the statements leave a transaction open: end it with COMMIT"
        finally:
            iface.close()
    return out, None


def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
    return {k: (str(v) if isinstance(v, (dt.datetime, dt.date, dt.time)) or not isinstance(
        v, (str, int, float, bool, type(None), list, dict)) else v) for k, v in row.items()}


def select_rows(cond: Cond, db: str, sql: str) -> list[list[Any]]:
    """One check SELECT on the stored tables, read-only, as the database's superuser in the state spec's zone:
    rows as lists of values (what values.from_rows reads)."""
    with cond.cluster.connect(db) as c:
        c.execute("BEGIN READ ONLY")
        try:
            c.execute(f"SET LOCAL TIME ZONE {pg.literal(cond.zone)}")
            c.execute(f"SET LOCAL search_path = {pg.base_path(cond.base)}, pg_catalog")
            cur = c.execute(sql)
            if cur.description is None:
                raise ValueError("the check is not a SELECT")
            return [[_plain_value(v) for v in r] for r in cur.fetchall()]
        finally:
            c.execute("ROLLBACK")


def _plain_value(v: Any) -> Any:
    import decimal  # noqa: PLC0415
    if isinstance(v, decimal.Decimal):
        return float(v) if v != v.to_integral_value() else int(v)
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    return v


def drain(cond: Cond, db: str, moment: dt.datetime) -> list[dict[str, Any]]:
    """The server side of the minimal code library on `db` at `moment`, as state_runner.py runs it after every run
    (runtime_tester.drain_queues with the app's bodies); nothing when the app has no bodies."""
    if not cond.A.bodies:
        return []
    from exoapp import server_worker  # noqa: PLC0415
    with Writes(cond, db) as w:
        w.set(moment)
    os.environ.setdefault("EXOAPP_RUN_DIR", str(Path("/tmp") / f"ss-drain-{os.getpid()}"))
    Path(os.environ["EXOAPP_RUN_DIR"]).mkdir(parents=True, exist_ok=True)
    bindings = server_worker.bind(cond.schema, server_worker.load_bodies(cond.A.bodies))
    return RT.drain_queues(cond.cluster, db, cond.schema, bindings, base=cond.base, owner=cond.owner)
