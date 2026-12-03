"""`stats_builder` · server: follows listenbrainz.stats_run (the state spec's App code). For a `waiting` run whose
due_at has been reached, it does the run's kind and ends the run `done` (or `failed` with the error); `stats_run.T1`
then queues the next run of that kind.

- `user_stats`: replaces every row of listenbrainz.user_stat with ones built from listenbrainz.listens as they are now,
  for every user, every stat_range and every stat_type (data `[]` when the user has no listens in the range). A
  listen's recording is its recording_mbid, else the one `mbid_lookup` finds for its names; the artists, their
  countries, the release group, the first release year and the genres come from `recording_details` of that
  recording. `artists` groups by the listen's artist name, with the MBID of the recording's first artist; `artist_map`,
  `era_activity` and `genre_activity` count only the listens whose recording has a country, a year or genres.
  `genre_activity`'s hours are in the user's timezone_name (listenbrainz.user_setting), else UTC.
- `similar_users`: replaces every row of listenbrainz.similar_user with, for each user, the up to 10 other users whose
  listens of the last 365 days are most alike by artist (the cosine of the two users' listen counts per artist name).
- `year_in_music`: for the year before due_at, adds a format-1 review for each user who has listens in that year and no
  review of it; reviews already there are not touched.
- `recommendation_playlists`: for each user with listens in the last 30 days, adds a private `weekly-jams` playlist
  (recordings the user listened to in those 30 days and loves, or played at least twice; most played first, at most
  50) and a private `weekly-exploration` playlist (recordings that the user's similar users listened to in those 30
  days and the user never listened to or hated, weighted by similarity; at most 50), with creator_id NULL,
  created_for_id the user, and a `notification` event for the user. A playlist with no track is not added.

The ranges, in UTC at the run's moment n: this_week, this_month, this_year from the start of the current period to n;
week, month, quarter, half_yearly and year the last complete period; all_time from 1970 to n. Weeks start on Monday.

How it differs from the interface, and why. The worker writes a body's outcome in one transaction at the end, so the
`running` status between the claim and the end is not written; started_at is written with the outcome. Every job is
built in that transaction, so a run that fails leaves no half-built statistics. A run is due again when the worker
runs it a second time without a result (delivery: at least once): rebuilding gives the same rows, a review is added
only where none is, and a recommendation playlist is not added for a user who already got one of that kind in the 7
days before the run, which also keeps a backlog of overdue runs (a deployment whose clock jumped ahead) from adding
one per overdue week.
"""
from __future__ import annotations

from typing import Any

import _common as C

PENDING = "status = 'waiting' AND due_at <= now()"
F = "listenbrainz"  # the schema of the app's SQL functions


def _listens(db: Any, since: str = "0") -> str:
    """A FROM item `l` of the listens with their user (uid), recording (mbid) and details (d), from epoch `since`."""
    return f"""(
        WITH u AS (SELECT id AS uid, {C.escaped('musicbrainz_id')} AS name FROM {db.rel('user')}),
             base AS (SELECT u.uid, l."time" AS t, l.artist_name, l.track_name, l.release_name, l.recording_mbid,
                             l.recording_msid
                        FROM {db.rel('listens')} l JOIN u ON u.name = l.user_name
                       WHERE l."time" >= {since}),
             names AS MATERIALIZED (
                 SELECT k.artist_name, k.track_name, k.release_name,
                        {F}.mbid_lookup(k.artist_name, k.track_name, k.release_name) ->> 'recording_mbid' AS mbid
                   FROM (SELECT DISTINCT artist_name, track_name, release_name FROM base
                          WHERE recording_mbid IS NULL) k),
             withid AS (SELECT b.*, coalesce(b.recording_mbid, n.mbid) AS mbid
                          FROM base b LEFT JOIN names n ON b.recording_mbid IS NULL
                               AND n.artist_name IS NOT DISTINCT FROM b.artist_name
                               AND n.track_name IS NOT DISTINCT FROM b.track_name
                               AND n.release_name IS NOT DISTINCT FROM b.release_name),
             det AS MATERIALIZED (SELECT m.mbid, {F}.recording_details(m.mbid, NULL) AS d
                                    FROM (SELECT DISTINCT mbid FROM withid WHERE mbid IS NOT NULL) m)
        SELECT w.*, coalesce(det.d, '{{}}'::jsonb) AS d FROM withid w LEFT JOIN det ON det.mbid = w.mbid) l"""


RANGES = """(
    SELECT r.name, extract(epoch FROM r.lo)::bigint AS lo, extract(epoch FROM r.hi)::bigint AS hi,
           r.lo AS from_ts, r.hi AS to_ts
      FROM (SELECT now() AS n, (now() AT TIME ZONE 'UTC') AS l) c,
           LATERAL (VALUES
             ('this_week', date_trunc('week', c.l) AT TIME ZONE 'UTC', c.n),
             ('this_month', date_trunc('month', c.l) AT TIME ZONE 'UTC', c.n),
             ('this_year', date_trunc('year', c.l) AT TIME ZONE 'UTC', c.n),
             ('week', (date_trunc('week', c.l) - interval '7 days') AT TIME ZONE 'UTC',
                      date_trunc('week', c.l) AT TIME ZONE 'UTC'),
             ('month', (date_trunc('month', c.l) - interval '1 month') AT TIME ZONE 'UTC',
                       date_trunc('month', c.l) AT TIME ZONE 'UTC'),
             ('quarter', (date_trunc('quarter', c.l) - interval '3 months') AT TIME ZONE 'UTC',
                         date_trunc('quarter', c.l) AT TIME ZONE 'UTC'),
             ('half_yearly', (date_trunc('year', c.l) + CASE WHEN extract(month FROM c.l) >= 7
                                 THEN interval '0 months' ELSE interval '-6 months' END) AT TIME ZONE 'UTC',
                             (date_trunc('year', c.l) + CASE WHEN extract(month FROM c.l) >= 7
                                 THEN interval '6 months' ELSE interval '0 months' END) AT TIME ZONE 'UTC'),
             ('year', (date_trunc('year', c.l) - interval '1 year') AT TIME ZONE 'UTC',
                      date_trunc('year', c.l) AT TIME ZONE 'UTC'),
             ('all_time', TIMESTAMPTZ '1970-01-01 00:00 UTC', c.n)) r(name, lo, hi)) rg"""


def _user_stats(db: Any) -> list[tuple[str, list]]:
    stat = db.rel("user_stat")
    build = f"""
        WITH l AS MATERIALIZED (SELECT * FROM {_listens(db)}),
             rg AS (SELECT * FROM {RANGES}),
             lr AS MATERIALIZED (SELECT l.*, rg.name AS rng FROM l JOIN rg ON l.t >= rg.lo AND l.t < rg.hi),
             -- artists: by the listen's artist name, with its albums (release groups)
             a1 AS (SELECT uid, rng, artist_name, count(*) AS n,
                           min(d -> 'artists' -> 0 ->> 'artist_mbid') AS artist_mbid
                      FROM lr WHERE artist_name IS NOT NULL GROUP BY 1, 2, 3),
             a2 AS (SELECT uid, rng, artist_name, d ->> 'release_group_name' AS rgn, d ->> 'release_group_mbid' AS rgm,
                           count(*) AS n
                      FROM lr WHERE artist_name IS NOT NULL AND d ->> 'release_group_mbid' IS NOT NULL
                     GROUP BY 1, 2, 3, 4, 5),
             artists AS (SELECT a1.uid, a1.rng, 'artists' AS kind,
                                jsonb_agg(jsonb_build_object('artist_name', a1.artist_name,
                                    'artist_mbid', a1.artist_mbid, 'listen_count', a1.n,
                                    'albums', coalesce((SELECT jsonb_agg(jsonb_build_object('release_group_name', a2.rgn,
                                        'release_group_mbid', a2.rgm, 'listen_count', a2.n)
                                        ORDER BY a2.n DESC, a2.rgn) FROM a2 WHERE a2.uid = a1.uid AND a2.rng = a1.rng
                                        AND a2.artist_name = a1.artist_name), '[]'::jsonb))
                                    ORDER BY a1.n DESC, a1.artist_name) AS data
                           FROM a1 GROUP BY 1, 2),
             -- artist_map: each listen counts for each of its recording's artists that has a country
             la AS (SELECT lr.uid, lr.rng, x ->> 'country' AS country, x ->> 'artist_name' AS artist_name,
                           x ->> 'artist_mbid' AS artist_mbid
                      FROM lr, jsonb_array_elements(CASE WHEN jsonb_typeof(lr.d -> 'artists') = 'array'
                                                         THEN lr.d -> 'artists' ELSE '[]'::jsonb END) x
                     WHERE x ->> 'country' IS NOT NULL),
             lac AS (SELECT uid, rng, country, artist_name, artist_mbid, count(*) AS n FROM la GROUP BY 1, 2, 3, 4, 5),
             cty AS (SELECT uid, rng, country, count(*) AS artists, sum(n) AS n,
                            jsonb_agg(jsonb_build_object('artist_name', artist_name, 'artist_mbid', artist_mbid,
                                      'listen_count', n) ORDER BY n DESC, artist_name) AS list
                       FROM lac GROUP BY 1, 2, 3),
             amap AS (SELECT uid, rng, 'artist_map' AS kind,
                             jsonb_agg(jsonb_build_object('country', country, 'artist_count', artists,
                                       'listen_count', n, 'artists', list) ORDER BY n DESC, country) AS data
                        FROM cty GROUP BY 1, 2),
             era AS (SELECT uid, rng, 'era_activity' AS kind,
                            jsonb_agg(jsonb_build_object('year', y, 'listen_count', n) ORDER BY y) AS data
                       FROM (SELECT uid, rng, (d ->> 'first_release_year')::int AS y, count(*) AS n FROM lr
                              WHERE d ->> 'first_release_year' IS NOT NULL GROUP BY 1, 2, 3) e GROUP BY 1, 2),
             gen AS (SELECT uid, rng, 'genre_activity' AS kind,
                            jsonb_agg(jsonb_build_object('hour', h, 'genre', g, 'listen_count', n)
                                      ORDER BY h, n DESC, g) AS data
                       FROM (SELECT lr.uid, lr.rng,
                                    extract(hour FROM to_timestamp(lr.t) AT TIME ZONE
                                            coalesce(s.timezone_name, 'UTC'))::int AS h,
                                    g AS g, count(*) AS n
                               FROM lr LEFT JOIN {db.rel('user_setting')} s ON s.user_id = lr.uid,
                                    jsonb_array_elements_text(CASE WHEN jsonb_typeof(lr.d -> 'genres') = 'array'
                                                                   THEN lr.d -> 'genres' ELSE '[]'::jsonb END) g
                              GROUP BY 1, 2, 3, 4) x GROUP BY 1, 2),
             built AS (SELECT * FROM artists UNION ALL SELECT * FROM amap UNION ALL SELECT * FROM era
                       UNION ALL SELECT * FROM gen)
        INSERT INTO {stat} (user_id, stat_type, stat_range, from_ts, to_ts, data, last_updated)
        SELECT u.id, k.kind, rg.name, rg.from_ts, rg.to_ts, coalesce(b.data, '[]'::jsonb), now()
          FROM {db.rel('user')} u
         CROSS JOIN rg
         CROSS JOIN (VALUES ('artists'), ('artist_map'), ('era_activity'), ('genre_activity')) k(kind)
          LEFT JOIN built b ON b.uid = u.id AND b.rng = rg.name AND b.kind = k.kind"""
    return [(f"DELETE FROM {stat}", []), (build, [])]


def _vectors(db: Any) -> str:
    """Each user's listen count per artist name over the last 365 days, as a FROM item v(uid, artist, n)."""
    return f"""(SELECT u.id AS uid, l.artist_name AS artist, count(*)::float8 AS n
                  FROM {db.rel('listens')} l JOIN {db.rel('user')} u ON {C.escaped('u.musicbrainz_id')} = l.user_name
                 WHERE l."time" >= extract(epoch FROM now() - interval '365 days') AND l.artist_name IS NOT NULL
                 GROUP BY 1, 2) v"""


def _similar_users(db: Any) -> list[tuple[str, list]]:
    sim = db.rel("similar_user")
    return [(f"DELETE FROM {sim}", []), (f"""
        WITH v AS MATERIALIZED (SELECT * FROM {_vectors(db)}),
             norm AS (SELECT uid, sqrt(sum(n * n)) AS len FROM v GROUP BY 1),
             dot AS (SELECT a.uid AS u1, b.uid AS u2, sum(a.n * b.n) AS dot
                       FROM v a JOIN v b ON a.artist = b.artist AND a.uid <> b.uid GROUP BY 1, 2),
             s AS (SELECT d.u1, d.u2, least(1.0, d.dot / (n1.len * n2.len)) AS sim
                     FROM dot d JOIN norm n1 ON n1.uid = d.u1 JOIN norm n2 ON n2.uid = d.u2
                    WHERE n1.len > 0 AND n2.len > 0),
             ranked AS (SELECT *, row_number() OVER (PARTITION BY u1 ORDER BY sim DESC, u2) AS r FROM s WHERE sim > 0)
        INSERT INTO {sim} (user_id, other_user_id, similarity)
        SELECT u1, u2, sim FROM ranked WHERE r <= 10""", [])]


def _year_in_music(db: Any, row: dict[str, Any]) -> list[tuple[str, list]]:
    yim = db.rel("year_in_music")
    year = int(C.one(db, "SELECT extract(year FROM %s::timestamptz AT TIME ZONE 'UTC')::int AS y",
                     [row["due_at"]])["y"]) - 1
    lo, hi = (f"extract(epoch FROM TIMESTAMPTZ '{year}-01-01 00:00 UTC')::bigint",
              f"extract(epoch FROM TIMESTAMPTZ '{year + 1}-01-01 00:00 UTC')::bigint")
    return [(f"""
        WITH l AS MATERIALIZED (SELECT * FROM {_listens(db, lo)} WHERE l.t < {hi}),
             who AS (SELECT DISTINCT uid FROM l
                      WHERE NOT EXISTS (SELECT 1 FROM {yim} y WHERE y.user_id = l.uid AND y."year" = {year})),
             ta AS (SELECT uid, jsonb_agg(jsonb_build_object('artist_name', artist_name, 'listen_count', n)
                                          ORDER BY n DESC, artist_name) FILTER (WHERE r <= 50) AS j
                      FROM (SELECT uid, artist_name, count(*) AS n,
                                   row_number() OVER (PARTITION BY uid ORDER BY count(*) DESC, artist_name) AS r
                              FROM l WHERE artist_name IS NOT NULL GROUP BY 1, 2) x GROUP BY 1),
             tr AS (SELECT uid, jsonb_agg(jsonb_build_object('track_name', track_name, 'artist_name', artist_name,
                                          'recording_mbid', mbid, 'listen_count', n)
                                          ORDER BY n DESC, track_name) FILTER (WHERE r <= 50) AS j
                      FROM (SELECT uid, track_name, artist_name, min(mbid) AS mbid, count(*) AS n,
                                   row_number() OVER (PARTITION BY uid ORDER BY count(*) DESC, track_name, artist_name)
                                       AS r
                              FROM l GROUP BY 1, 2, 3) x GROUP BY 1),
             trg AS (SELECT uid, jsonb_agg(jsonb_build_object('release_group_name', g, 'release_group_mbid', m,
                                           'listen_count', n) ORDER BY n DESC, g) FILTER (WHERE r <= 50) AS j
                       FROM (SELECT uid, d ->> 'release_group_name' AS g, d ->> 'release_group_mbid' AS m,
                                    count(*) AS n,
                                    row_number() OVER (PARTITION BY uid ORDER BY count(*) DESC,
                                                       d ->> 'release_group_name') AS r
                               FROM l WHERE d ->> 'release_group_mbid' IS NOT NULL GROUP BY 1, 2, 3) x GROUP BY 1),
             perday AS (SELECT uid, jsonb_agg(jsonb_build_object('date', day, 'listen_count', n) ORDER BY day) AS j
                          FROM (SELECT uid, to_char(to_timestamp(t) AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS day,
                                       count(*) AS n FROM l GROUP BY 1, 2) x GROUP BY 1),
             la AS (SELECT l.uid, x ->> 'country' AS country, x ->> 'artist_name' AS artist_name,
                           x ->> 'artist_mbid' AS artist_mbid
                      FROM l, jsonb_array_elements(CASE WHEN jsonb_typeof(l.d -> 'artists') = 'array'
                                                        THEN l.d -> 'artists' ELSE '[]'::jsonb END) x
                     WHERE x ->> 'country' IS NOT NULL),
             cty AS (SELECT uid, country, count(DISTINCT artist_name) AS artists, count(*) AS n FROM la GROUP BY 1, 2),
             amap AS (SELECT uid, jsonb_agg(jsonb_build_object('country', country, 'artist_count', artists,
                                            'listen_count', n) ORDER BY n DESC, country) AS j FROM cty GROUP BY 1),
             yr AS (SELECT uid, jsonb_object_agg(y::text, n) AS j
                      FROM (SELECT uid, (d ->> 'first_release_year')::int AS y, count(*) AS n FROM l
                             WHERE d ->> 'first_release_year' IS NOT NULL GROUP BY 1, 2) x GROUP BY 1),
             su AS (SELECT s.user_id AS uid, jsonb_object_agg(o.musicbrainz_id, s.similarity) AS j
                      FROM {db.rel('similar_user')} s JOIN {db.rel('user')} o ON o.id = s.other_user_id GROUP BY 1)
        INSERT INTO {yim} (user_id, "year", format_version, data, published)
        SELECT w.uid, {year}, 1,
               jsonb_build_object('total_listen_count', (SELECT count(*) FROM l WHERE l.uid = w.uid),
                                  'top_artists', coalesce(ta.j, '[]'), 'top_recordings', coalesce(tr.j, '[]'),
                                  'top_release_groups', coalesce(trg.j, '[]'), 'listens_per_day', coalesce(perday.j, '[]'),
                                  'artist_map', coalesce(amap.j, '[]'), 'most_listened_year', coalesce(yr.j, '{{}}'),
                                  'similar_users', coalesce(su.j, '{{}}')),
               now()
          FROM who w LEFT JOIN ta USING (uid) LEFT JOIN tr USING (uid) LEFT JOIN trg USING (uid)
               LEFT JOIN perday USING (uid) LEFT JOIN amap USING (uid) LEFT JOIN yr USING (uid) LEFT JOIN su USING (uid)""",
             [])]


def _recommendation_playlists(db: Any) -> list[tuple[str, list]]:
    pl, tracks, fb = db.rel("playlist"), db.rel("playlist_recording"), db.rel("recording_feedback")
    since = "extract(epoch FROM now() - interval '30 days')::bigint"
    return [(f"""
        WITH l AS MATERIALIZED (SELECT uid, t, mbid FROM {_listens(db)}),
             recent AS (SELECT * FROM l WHERE t >= {since}),
             who AS (SELECT DISTINCT r.uid FROM recent r),
             jams AS (SELECT r.uid, r.mbid, count(*) AS n FROM recent r WHERE r.mbid IS NOT NULL GROUP BY 1, 2
                      HAVING count(*) >= 2 OR EXISTS (SELECT 1 FROM {fb} f WHERE f.user_id = r.uid
                                                        AND f.recording_mbid = r.mbid AND f.score = 1)),
             explore AS (SELECT w.uid, r.mbid, sum(s.similarity * 1.0) AS n
                           FROM who w JOIN {db.rel('similar_user')} s ON s.user_id = w.uid
                           JOIN recent r ON r.uid = s.other_user_id AND r.mbid IS NOT NULL
                          WHERE NOT EXISTS (SELECT 1 FROM l m WHERE m.uid = w.uid AND m.mbid = r.mbid)
                            AND NOT EXISTS (SELECT 1 FROM {fb} f WHERE f.user_id = w.uid AND f.recording_mbid = r.mbid
                                              AND f.score = -1)
                          GROUP BY 1, 2),
             cand AS (SELECT uid, patch, mbid, row_number() OVER (PARTITION BY uid, patch ORDER BY n DESC, mbid) - 1 AS pos
                        FROM (SELECT uid, 'weekly-jams' AS patch, mbid, n::float8 AS n FROM jams
                              UNION ALL SELECT uid, 'weekly-exploration', mbid, n::float8 FROM explore) c),
             todo AS (SELECT DISTINCT c.uid, c.patch FROM cand c
                       WHERE c.pos < 50 AND NOT EXISTS (SELECT 1 FROM {pl} p WHERE p.created_for_id = c.uid
                                     AND p.source_patch = c.patch AND p.created > now() - interval '7 days')),
             made AS (INSERT INTO {pl} (mbid, creator_id, name, description, public, created, last_updated,
                                        created_for_id, source_patch)
                      SELECT gen_random_uuid()::text, NULL,
                             CASE t.patch WHEN 'weekly-jams' THEN 'Weekly Jams' ELSE 'Weekly Exploration' END
                               || ' for ' || u.musicbrainz_id || ', week of '
                               || to_char(date_trunc('week', now() AT TIME ZONE 'UTC'), 'YYYY-MM-DD Dy'),
                             CASE t.patch WHEN 'weekly-jams'
                               THEN 'Tracks you listened to and loved, or played often, in the last 30 days.'
                               ELSE 'Tracks that listeners like you played in the last 30 days, new to you.' END,
                             false, now(), now(), t.uid, t.patch
                        FROM todo t JOIN {db.rel('user')} u ON u.id = t.uid
                      RETURNING id, created_for_id, source_patch),
             put AS (INSERT INTO {tracks} (playlist_id, position, recording_mbid, added_by_id, created)
                     SELECT m.id, c.pos, c.mbid, NULL, now()
                       FROM made m JOIN cand c ON c.uid = m.created_for_id AND c.patch = m.source_patch AND c.pos < 50)
        {C.notification(db, "(SELECT DISTINCT created_for_id AS uid FROM made) x",
                        "'Your weekly recommendation playlists are ready.'")}""", [])]


JOBS = {"user_stats": _user_stats, "similar_users": _similar_users, "recommendation_playlists": _recommendation_playlists}


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    kind = row["kind"]
    if kind == "year_in_music":
        also = _year_in_music(db, row)
    elif kind in JOBS:
        also = JOBS[kind](db)
    else:
        raise ValueError(f"no job of kind {kind!r}")
    at = C.now(db)
    return {"columns": {"status": "done", "started_at": at, "finished_at": at, "error": None}, "also": also,
            "did": f"ran the {kind} job"}


def failed(reason: str, row: dict[str, Any], db: Any) -> dict[str, Any]:
    at = C.now(db)
    return {"status": "failed", "error": reason, "started_at": at, "finished_at": at}
