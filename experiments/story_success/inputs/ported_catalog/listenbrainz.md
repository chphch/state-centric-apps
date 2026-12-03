# How the assistant reads and changes listenbrainz
You read and change listenbrainz's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `listenbrainz.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone UTC, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A trigger that begins "At COMMIT" runs when you COMMIT, once for each unit your transaction changed, before the state constraints are checked: what it writes is not there yet in the middle of the transaction.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).

SQL functions you may call in a statement:
- `filter_description_html(html text)`: returns text: cleans HTML as bleach does with strip on: keeps the tags a, strong, b, em, i, u, ul, li, p and br, removes every other tag but keeps its text, keeps on `a` only rel and an href that has no host or whose host is acousticbrainz.org, critiquebrainz.org, listenbrainz.org, metabrainz.org or musicbrainz.org, and drops all other attributes. Called by `playlist__playlist.T1`, `playlist__playlist.T3` and `user_timeline_event.T2`.
- `is_approved_bot(user_id integer)`: returns a bool: true when the musicbrainz_id of that row of listenbrainz.user is, exactly, one of the names of the fixed list `['troi-bot']`, the deployment's APPROVED_PLAYLIST_BOTS (the sample configuration's value, which the environment's configuration does not change); the list is part of the function, not a table. Called by `playlist__playlist.A2`, `playlist__playlist.T1` and `user_timeline_event.A3`.
- `messybrainz_sha256(recording json)`: returns text: the lowercase hex SHA-256 of the recording serialized as Python's `json.dumps(recording, sort_keys=True, separators=(',', ':'))` does (keys sorted, no spaces, non-ASCII characters escaped as `\uXXXX`) and then lowercased. Called by `listen.T2` for data_sha256, meta_sha256 and the lookup of an existing listenbrainz.recording_json row.
- `flatten_additional_info(info json)`: returns json: info with every value that is an object replaced by its members under the keys `<key>.<member key>`, repeated for nested objects; values that are not objects stay under their key. Called by `listen.T1`.

# The tables
## listenbrainz.user (stored)
One ListenBrainz account: its MusicBrainz user name and ids, its API token and when it signed up. The table name `user` is an SQL reserved word.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the account's row id; the `user_id` columns of the other tables refer to it |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the account signed up |
| `musicbrainz_id` | character varying | app | the MusicBrainz user name; the app finds users by it ignoring case and writes it into listens, playlists' views and feeds |
| `latest_import` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | legacy import time; the epoch (1970-01-01 00:00:00 UTC) for every account; the import time now lives in listenbrainz.listens_importer |
| `musicbrainz_row_id` | integer | app | the account's numeric id in MusicBrainz |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `user.S1` musicbrainz_id is unique ignoring case; musicbrainz_row_id, auth_token and login_id are each unique.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.reported_users (stored)
One report a user made against another user: who reported whom, when and why.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the report's row id |
| `reporter_user_id` | integer | app | the user who reported; links to listenbrainz.user |
| `reported_user_id` | integer | user | the user who was reported; links to listenbrainz.user |
| `reported_at` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the report was added |
| `reason` | text | user | why, as the reporter wrote it; NULL when none was given |

What the app does on every add and delete:
- When you add a row, the app sets `reporter_user_id` to you (me()); do not give it.

Writes you may make:
- `reported_users.A2` The user adds reports of another user: reported_user_id is not the user.

What the app does with a write:
- `reported_users.T1` When the user adds a report of a user the user has already reported, the app adds nothing and keeps the earlier report.

Checked at COMMIT:
- `reported_users.S1` A user reports another user at most once: no two rows have the same reporter_user_id and reported_user_id.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.listen (stored)
One listen: when a user listened to which track, with the metadata the user's player sent and the MessyBrainz ids the app gave the track.

| column | type | set by | what it holds |
|---|---|---|---|
| `listened_at` | bigint (the state schema's time (epoch s; moment)) | user | when the user listened |
| `track_name` | text | user | the track's name; the app trims the whitespace around it |
| `user_name` | text | app | the musicbrainz_id of the user when the listen was added |
| `user_id` | integer | app | the user who listened; links to listenbrainz.user |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the listen was stored |
| `data` | jsonb | user, app | `{"user_id": <user_id>, "track_metadata": {...}}`. track_metadata holds `artist_name` (required), `release_name` (optional) and `additional_info` (an object, `{}` when the player sent none); the track name is not in it. additional_info keeps what the player sent (for example `artist_mbids` and `work_mbids` lists of MBIDs, `recording_mbid`, `release_mbid`, `release_group_mbid`, `track_mbid`, `tracknumber`, `isrc`, `spotify_id`, `tags`, `duration`, `duration_ms`), with nested objects flattened into keys joined by `.`; the app adds `artist_msid`, `release_msid` (null when the listen has no release) and `recording_msid`, the MessyBrainz ids of listenbrainz.recording |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `listen.A2` The user adds listens. listened_at is at least 1033430400 (2002-10-01 00:00:00 UTC) and earlier than one hour after now; track_name and data.track_metadata.artist_name are text with a character that is not whitespace; data holds nothing but track_metadata, and track_metadata holds no track_name; in additional_info each of release_mbid, recording_mbid, release_group_mbid and track_mbid is empty or a UUID, each item of artist_mbids and work_mbids is empty or a UUID, and tags has at most 50 items of at most 64 characters each; no text in data contains the NUL character.
- `listen.A3` The user deletes the user's own listens, any number of them.

What the app does with a write:
- `listen.T1` When a listen is added, the app trims the whitespace around track_name and data.track_metadata.artist_name, drops from additional_info each of release_mbid, recording_mbid, release_group_mbid and track_mbid that is empty and each of artist_mbids and work_mbids that is an empty list, removes the empty items from the artist_mbids and work_mbids lists that remain, flattens additional_info with flatten_additional_info, sets user_name to the user's musicbrainz_id, sets data.user_id to user_id and stamps created.
- `listen.T2` When a listen is added, the app finds or adds its MessyBrainz recording. The recording is the object of `artist` (artist_name), `title` (track_name) and, when track_metadata or additional_info has them, `release` (release_name; a release_name of null counts as not given, so the recording has no release), `artist_mbids` (sorted), `release_mbid`, `recording_mbid`, `track_number` and `spotify_id`. When listenbrainz.recording_json has a row whose data_sha256 is messybrainz_sha256 of the recording, the app uses the listenbrainz.recording row linked to it; otherwise it finds the listenbrainz.artist_credit row whose name is exactly the artist (adding one with a new UUID gid when there is none), finds the same way the listenbrainz.release row whose title is exactly the release when the recording has one, adds a listenbrainz.recording_json row with the recording as data, messybrainz_sha256 of it as data_sha256 and messybrainz_sha256 of the object of artist and title as meta_sha256, and adds a listenbrainz.recording row with a new UUID gid linking that row, the artist credit and the release. The app then writes the recording's gid as additional_info.recording_msid, its artist as artist_msid and its release (null when none) as release_msid.
- `listen.T3` When a listen is added with the same listened_at, trimmed track_name and user_id as a stored listen, the app adds nothing and the stored listen stays as it was; the MessyBrainz rows of `listen.T2` are still added.
- `listen.T6` At COMMIT, once for each user whose rows in listenbrainz.listen changed, the app sets the user's row in listenbrainz.listen_user_metadata to count the number of the user's listens, min_listened_at and max_listened_at the earliest and the latest listened_at among them (both empty when the user has none), and created to now.

Checked at COMMIT:
- `listen.S1` No two listens have the same listened_at, track_name and user_id.

## listenbrainz.listen_delete_metadata (stored)
One listen a user asks to delete: whose listen, its time and its MessyBrainz recording id. The app deletes the listen and removes the request row as the row is added (`listen_delete_metadata.T1`), so the table keeps no rows.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the request's row id, in the order requests came |
| `user_id` | integer | app | the user who asked; links to listenbrainz.user |
| `listened_at` | bigint (the state schema's time (epoch s; moment)) | user | the listened_at of the listen to delete |
| `recording_msid` | uuid | user | the additional_info.recording_msid of the listen to delete (a UUID) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `listen_delete_metadata.A2` The user adds rows; recording_msid is a UUID. The app does not check that the user has such a listen or has already asked.

What the app does with a write:
- `listen_delete_metadata.T1` When the user adds a row, the app deletes the user's listens in listenbrainz.listen whose listened_at is that listened_at and whose data.track_metadata.additional_info.recording_msid is that recording_msid (none when there is no such listen), and removes the row.

## listenbrainz.listen_user_metadata (stored)
One user's listen totals: how many listens the user has and the earliest and latest listened_at among them.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `count` | bigint | app | how many listens the user has in listenbrainz.listen (`listen.T6`) |
| `min_listened_at` | bigint (the state schema's time (epoch s; moment)) | app | the earliest listened_at among the user's listens; NULL when the user has none |
| `max_listened_at` | bigint (the state schema's time (epoch s; moment)) | app | the latest listened_at among the user's listens; NULL when the user has none |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the app last set the row (`listen.T6`); the epoch for a user whose row it has not set since sign-up |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `listen_user_metadata.S1` One row per user.

## listenbrainz.playing_now (stored)
The track a user is playing now, as the user's player sent it, and when that stops being so. The app keeps this in Redis under `pn.<user id>` with an expiry; the port keeps it in this table.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | bigint | app | the user; links to listenbrainz.user |
| `user_name` | text | app | the musicbrainz_id of the user |
| `track_metadata` | jsonb | user, app | `{"track_name":..., "artist_name":..., "release_name":... (optional), "additional_info": {...} (optional)}` as the player sent it, trimmed and with empty MBID fields dropped |
| `expires_at` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the track stops being the user's playing-now track |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `playing_now.A2` The user adds rows. track_metadata.track_name and track_metadata.artist_name are text with a character that is not whitespace; in additional_info each of release_mbid, recording_mbid, release_group_mbid and track_mbid is empty or a UUID, each item of artist_mbids and work_mbids is empty or a UUID, and tags has at most 50 items of at most 64 characters each; no text in track_metadata contains the NUL character.

What the app does with a write:
- `playing_now.T1` When the user adds a row and the user's row that has not expired has the same trimmed track_name and artist_name, `playing_now.T2` applies instead; otherwise the app trims the whitespace around track_name and artist_name, drops the empty MBID fields of additional_info as `listen.T1` does, sets user_name, sets expires_at to now plus additional_info.duration in whole seconds when duration is given and that is above zero, else (with no duration) plus additional_info.duration_ms divided by 1000 and rounded down when that is above zero, else plus 600 seconds (a duration counts as its whole seconds when it is a number or a text of digits, and as unavailable otherwise), and the new row replaces the user's earlier row.
- `playing_now.T2` When the user adds a row whose trimmed track_name and artist_name are those of the user's row that has not expired, the app adds nothing and that row keeps its expires_at.

Checked at COMMIT:
- `playing_now.S1` One row per user.

## listenbrainz.listens_importer (stored)
One user's import of listens from one service: the newest listen imported so far and the importer's status.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `external_service_oauth_id` | integer | app | the user's connection to the service in the out-of-scope table external_service_oauth; NULL when the service is not connected |
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `service` | external_service_oauth_type | user | `spotify`, `youtube`, `critiquebrainz`, `lastfm` or `librefm` |
| `last_updated` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the row was last written |
| `latest_listened_at` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user | the listened_at of the newest listen imported from the service; the epoch after a reset; NULL is read as never imported (0) |
| `error_message` | text | app | the importer's error shown to the user; NULL when none |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `listens_importer.A2` The user adds rows and changes latest_listened_at of the user's own rows.

What the app does with a write:
- `listens_importer.T1` When the user adds a row, or changes latest_listened_at to a time later than the stored one or to the epoch, the app stamps last_updated.
- `listens_importer.T2` When the user changes latest_listened_at to a time that is not later than the stored one (a NULL counts as the epoch) and is not the epoch, the app keeps the stored latest_listened_at and last_updated.

Checked at COMMIT:
- `listens_importer.S1` One row per user and service.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.recording_feedback (stored)
One user's love or hate of one recording, named by its MessyBrainz id, its MusicBrainz id or both.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `recording_msid` | uuid | user | the recording's MessyBrainz id (a UUID); NULL when only the MBID is given |
| `recording_mbid` | uuid | user | the recording's MusicBrainz id (a UUID); NULL when only the MSID is given |
| `score` | smallint | user | 1 for love, -1 for hate |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the feedback was given or last changed; the app lists a user's feedback newest first by it |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `recording_feedback.A2` The user adds feedback, changes the score of the user's own feedback and deletes it; recording_msid and recording_mbid, when given, are UUIDs.

What the app does with a write:
- `recording_feedback.T1` When the user adds feedback with a recording_mbid and the user already has feedback with that recording_mbid, the app adds nothing and instead sets that row's score to the new score and its created to now, and also its recording_msid to the new one when the new feedback has both ids.
- `recording_feedback.T2` When the user adds feedback with only a recording_msid and the user already has feedback with that recording_msid, the app adds nothing and instead sets that row's score to the new score and its created to now.
- `recording_feedback.T3` When the user changes a score, the app sets created to now.

Checked at COMMIT:
- `recording_feedback.S1` score is 1 or -1.
- `recording_feedback.S2` A row has a recording_msid, a recording_mbid or both.
- `recording_feedback.S3` A user has at most one row with a given recording_msid and at most one with a given recording_mbid.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.recommendation_feedback (stored)
One user's rating of a recording the app recommended.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `recording_mbid` | uuid | user | the recording's MusicBrainz id (a UUID) |
| `rating` | recommendation_feedback_type_enum | user | `like`, `love`, `dislike`, `hate` or `bad_recommendation` |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the rating was given or last changed; the app lists a user's ratings newest first by it |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `recommendation_feedback.A2` The user adds ratings, changes the rating of the user's own rows and deletes them; recording_mbid is a UUID.

What the app does with a write:
- `recommendation_feedback.T1` When the user adds a rating for a recording_mbid the user has already rated, the app adds nothing and instead sets that row's rating to the new rating and its created to now.
- `recommendation_feedback.T2` When the user changes a rating, the app sets created to now.

Checked at COMMIT:
- `recommendation_feedback.S1` rating is one of like, love, dislike, hate and bad_recommendation.
- `recommendation_feedback.S2` One row per user and recording_mbid.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.user_relationship (stored)
One user following another: who follows whom and since when.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_0` | integer | app | the follower; links to listenbrainz.user |
| `user_1` | integer | user | the user followed; links to listenbrainz.user |
| `relationship_type` | user_relationship_enum | user | `follow` |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the user started following; follow events in feeds are dated by it |

What the app does on every add and delete:
- When you add a row, the app sets `user_0` to you (me()); do not give it.

Writes you may make:
- `user_relationship.A2` The user adds follows of another user (user_1 is not the user) and deletes the user's own follows.

Checked at COMMIT:
- `user_relationship.S1` relationship_type is follow.
- `user_relationship.S2` No two rows have the same user_0, user_1 and relationship_type.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.pinned_recording (stored)
One recording a user pinned on the user's profile: the recording, the user's note on it, when it was pinned and until when it stays pinned.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the pin's row id |
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `recording_msid` | uuid | user | the recording's MessyBrainz id (a UUID); NULL when only the MBID is given |
| `recording_mbid` | uuid | user | the recording's MusicBrainz id (a UUID); NULL when only the MSID is given |
| `blurb_content` | text | user | the user's note on the recording; NULL when none |
| `pinned_until` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | until when the recording stays pinned; the pin is the user's active pin while pinned_until is not earlier than now |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the recording was pinned; pins are listed newest first by it |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `pinned_recording.A2` The user adds pins: recording_msid and recording_mbid, when given, are UUIDs; blurb_content has at most 280 characters; pinned_until, when given, is later than now.
- `pinned_recording.A3` The user changes pinned_until of the user's own pins whose pinned_until is not earlier than now, only to now (unpinning them), and deletes the user's own pins.

What the app does with a write:
- `pinned_recording.T1` When the user adds a pin, the app first sets pinned_until to now on the user's other pins whose pinned_until is not earlier than now, stamps created, and sets pinned_until to created plus 7 days when it is not given.

Checked at COMMIT:
- `pinned_recording.S1` A pin has a recording_msid, a recording_mbid or both.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.user_timeline_event (stored)
One event on a user's timeline: a recording the user recommended to the user's followers, or a notification an approved bot posted to the user.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the event's row id |
| `user_id` | integer | user | for a recording_recommendation, the user who recommended; for a notification, the user it is posted to; links to listenbrainz.user |
| `event_type` | user_timeline_event_type_enum | user | `recording_recommendation` or `notification` |
| `metadata` | jsonb | user, app | for a recording_recommendation, `{"artist_name", "track_name", "release_name", "recording_mbid", "recording_msid"}` with null for release_name and recording_mbid when not given; for a notification, `{"creator": <the bot's musicbrainz_id>, "message": <HTML>}` |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the event was added; feeds are ordered by it |

Writes you may make:
- `user_timeline_event.A2` The user adds recording_recommendation events whose user_id is the user; metadata.artist_name, metadata.track_name and metadata.recording_msid are non-empty, recording_msid is a UUID, and recording_mbid is empty or a UUID.
- `user_timeline_event.A3` A user for whom is_approved_bot is true adds notification events for any user; metadata.message is non-empty text.
- `user_timeline_event.A4` The user deletes the events whose user_id is the user.

What the app does with a write:
- `user_timeline_event.T1` When a recording_recommendation event is added, the app keeps only artist_name, track_name, release_name, recording_mbid and recording_msid in metadata, writes null for release_name and recording_mbid when they are not given, writes recording_msid and recording_mbid in lowercase hyphenated UUID form, and stamps created.
- `user_timeline_event.T2` When a notification event is added, the app sets metadata to the object of creator, the adding user's musicbrainz_id, and message, the given message passed through filter_description_html, and stamps created.

Checked at COMMIT:
- `user_timeline_event.S1` event_type is recording_recommendation or notification.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.playlist__playlist (stored)
One playlist: its name, description, creator, whether it is public, and where it came from (copied from another playlist, or made by a bot for a user).

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the playlist's row id |
| `mbid` | uuid | app | the playlist's public id, a new UUID; its page is `https://listenbrainz.org/playlist/<mbid>` |
| `creator_id` | integer | app | the user who created it; links to listenbrainz.user (not enforced: the app keeps it after the account is deleted) |
| `name` | text | user | the playlist's title |
| `description` | text | user, app | the description as limited HTML; NULL when none |
| `public` | boolean | user | 1 when everyone may see it; 0 when only its creator and collaborators may |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was created; playlists are listed newest first by it |
| `last_updated` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it or its recordings or collaborators last changed |
| `copied_from_id` | integer | user | the id of the playlist it was copied from; NULL when not a copy; kept after that playlist is deleted |
| `created_for_id` | integer | user | the user for whom a bot made it; NULL when none; links to listenbrainz.user |
| `algorithm_metadata` | jsonb | user, app | free-form data a bot attached; `{}` when none |

What the app does on every add and delete:
- When you add a row, the app sets `creator_id` to you (me()); do not give it.

Writes you may make:
- `playlist__playlist.A2` The user adds playlists. name is not empty; created_for_id is set only when is_approved_bot is true for the user, and then names a user in listenbrainz.user; copied_from_id, when set, is a playlist the user can see.
- `playlist__playlist.A3` The user changes the name, description and public of the user's own playlists and deletes them; name stays non-empty.

What the app does with a write:
- `playlist__playlist.T1` When the user adds a playlist, the app gives it a new mbid, stamps created and last_updated, passes a given description through filter_description_html, and, unless the playlist is a copy (`playlist__playlist.T2`), sets algorithm_metadata to `{}` when it is not given or is_approved_bot is false for the user.
- `playlist__playlist.T2` When the user adds a playlist with a copied_from_id, the app makes it a copy of that playlist: its name is "Copy of " followed by the source's name, its description, public and algorithm_metadata are the source's, its created_for_id is empty, and the app adds to listenbrainz.playlist__playlist_recording one row for each of the source's recordings in position order, numbered from 0, with that recording's mbid, added_by_id and created; no collaborators are copied.
- `playlist__playlist.T3` When the user changes a playlist's description, the app passes it through filter_description_html, and stores an empty description as NULL.
- `playlist__playlist.T4` When the user changes a playlist's name, description or public, the app stamps last_updated.
- `playlist__playlist.T5` When a playlist is deleted, the app deletes its rows in listenbrainz.playlist__playlist_recording and listenbrainz.playlist__playlist_collaborator; playlists copied from it keep their copied_from_id.

Checked at COMMIT:
- `playlist__playlist.S1` name is not empty.
- `playlist__playlist.S2` No two playlists have the same mbid.
- `across.S2` playlist_id of listenbrainz.playlist__playlist_recording and of listenbrainz.playlist__playlist_collaborator refers to a row of listenbrainz.playlist__playlist.

## listenbrainz.playlist__playlist_recording (stored)
One recording in a playlist: its place in the playlist, its MusicBrainz id, who added it and when.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `playlist_id` | integer | user | the playlist; links to listenbrainz.playlist__playlist |
| `position` | integer | user, app | its place in the playlist, 0 for the first; the playlist is read in position order; `position` is an SQL keyword |
| `mbid` | uuid | user | the recording's MusicBrainz id (a UUID) |
| `added_by_id` | integer | app | the user who added it; links to listenbrainz.user |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was added |

What the app does on every add and delete:
- When you add a row, the app sets `added_by_id` to you (me()); do not give it.

Writes you may make:
- `playlist__playlist_recording.A2` The user adds recordings to, changes the position of recordings in, and deletes recordings from the playlists the user created in listenbrainz.playlist__playlist or collaborates on in listenbrainz.playlist__playlist_collaborator; mbid is a UUID.

What the app does with a write:
- `playlist__playlist_recording.T1` When the user adds a recording without a position, or at a position greater than the number of recordings the playlist has (beyond the playlist's end), the app sets its position to the number of recordings the playlist has, appending it.
- `playlist__playlist_recording.T2` When the user adds a recording at a position, the app adds one to the position of the playlist's other recordings at that position or later, and stamps created.
- `playlist__playlist_recording.T3` When a recording is deleted, the app subtracts one from the position of the playlist's recordings that come after it.
- `playlist__playlist_recording.T4` When the user changes a recording's position from p to q, the app moves each of the playlist's other recordings from p to q, not counting p, one place toward p, so their order is kept.
- `playlist__playlist_recording.T5` When recordings of a playlist are added, deleted or moved by the user, the app stamps that playlist's last_updated in listenbrainz.playlist__playlist.

Checked at COMMIT:
- `playlist__playlist_recording.S1` position is not negative.
- `across.S2` playlist_id of listenbrainz.playlist__playlist_recording and of listenbrainz.playlist__playlist_collaborator refers to a row of listenbrainz.playlist__playlist.

## listenbrainz.playlist__playlist_collaborator (stored)
One user who may change the recordings of a playlist and may see it when it is private.

| column | type | set by | what it holds |
|---|---|---|---|
| `playlist_id` | integer | user | the playlist; links to listenbrainz.playlist__playlist |
| `collaborator_id` | integer | user | the collaborator; links to listenbrainz.user (not enforced: the app keeps it after the account is deleted) |

Writes you may make:
- `playlist__playlist_collaborator.A2` The user adds and deletes the collaborators of the playlists the user created in listenbrainz.playlist__playlist; an added collaborator_id names a user in listenbrainz.user.

What the app does with a write:
- `playlist__playlist_collaborator.T1` When the user adds a collaborator the playlist already has, the app adds nothing.
- `playlist__playlist_collaborator.T2` When the user adds or deletes collaborators of a playlist, the app stamps that playlist's last_updated in listenbrainz.playlist__playlist.
- `playlist__playlist_collaborator.T3` When the user adds a collaborator whose collaborator_id is the playlist's creator_id in listenbrainz.playlist__playlist, the app does not keep the row: the creator is never a collaborator of the creator's own playlist.

Checked at COMMIT:
- `playlist__playlist_collaborator.S1` A user is a collaborator of a playlist at most once.
- `across.S2` playlist_id of listenbrainz.playlist__playlist_recording and of listenbrainz.playlist__playlist_collaborator refers to a row of listenbrainz.playlist__playlist.

## listenbrainz.statistics__user (stored)
One statistic the app computed of one user's listens, or of all listens on the site, for one time range: the statistic and the span it covers.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `user_id` | integer | app | the user; 15753 for statistics of the whole site; links to listenbrainz.user |
| `stats_type` | user_stats_type | app | `artists`, `releases`, `recordings`, `daily_activity`, `listening_activity` or `artist_map` |
| `stats_range` | stats_range_type | app | `week`, `month`, `quarter`, `half_yearly`, `year`, `all_time`, `this_week`, `this_month` or `this_year` |
| `data` | jsonb | app | a JSON array of records: the top artists, releases or recordings with their names, MBIDs and listen counts; listen counts per time span for listening_activity; listen counts per weekday and hour for daily_activity; artist counts per country for artist_map |
| `count` | integer | app | how many distinct artists, releases or recordings the range has; 0 for the activity statistics |
| `from_ts` | bigint (the state schema's time (epoch s; moment)) | app | the start of the span |
| `to_ts` | bigint (the state schema's time (epoch s; moment)) | app | the end of the span |
| `last_updated` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the statistic was computed |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `statistics__user.S1` One row per user_id, stats_type and stats_range.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.statistics__year_in_music (stored)
One user's year-in-music report as the app computed it.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `data` | jsonb | app | an object of the report's parts: `new_releases_of_top_artists`, `most_prominent_color`, `similar_users`, `day_of_week`, `most_listened_year`, `top_<entity>` for artists, releases and recordings, `top_releases_coverart`, `listens_per_day`, `total_listen_count`, and the year's playlists |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `statistics__year_in_music.S1` One row per user.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.recommendation__cf_recording (stored)
The recordings the app recommends to one user, with their scores.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `recording_mbid` | jsonb | app | `{"top_artist": [{"recording_mbid", "score"}, …], "similar_artist": [{"recording_mbid", "score"}, …]}`: recordings by the user's top artists and by similar artists |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the recommendations were computed |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `recommendation__cf_recording.S1` One row per user.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.recommendation__similar_user (stored)
The users whose listening is similar to one user's, with how similar.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `similar_users` | jsonb | app | an object from the other user's id (as text) to `[similarity, global similarity]`; the API shows the first |
| `last_updated` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the similarities were computed |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `recommendation__similar_user.S1` One row per user.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.missing_musicbrainz_data (stored)
The listened tracks of one user that the app could not find in MusicBrainz.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `user_id` | integer | app | the user; links to listenbrainz.user |
| `data` | jsonb | app | `{"missing_musicbrainz_data": [{"artist_name", "listened_at" (text), "release_name", "recording_name"}, …]}` |
| `source` | mb_missing_data_source_enum | app | how it was found: `cf` or `artist_map` |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was computed |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `missing_musicbrainz_data.S1` One row per user.
- `across.S1` Each of these refers to a row of listenbrainz.user by id: reporter_user_id and reported_user_id of listenbrainz.reported_users; user_id of listenbrainz.listens_importer, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback, listenbrainz.pinned_recording, listenbrainz.user_timeline_event (when present), listenbrainz.statistics__user, listenbrainz.statistics__year_in_music, listenbrainz.recommendation__cf_recording, listenbrainz.recommendation__similar_user and listenbrainz.missing_musicbrainz_data; user_0 and user_1 of listenbrainz.user_relationship.

## listenbrainz.mbid_mapping (stored)
The MusicBrainz recording the app matched to one MessyBrainz recording, and how well it matched.

| column | type | set by | what it holds |
|---|---|---|---|
| `recording_msid` | uuid | app | the MessyBrainz recording id (a UUID); links to listenbrainz.recording by gid |
| `recording_mbid` | uuid | app | the matched MusicBrainz recording id; NULL when nothing matched; links to listenbrainz.mbid_mapping_metadata |
| `match_type` | mbid_mapping_match_type_enum | app | `no_match`, `low_quality`, `med_quality`, `high_quality` or `exact_match` |
| `last_updated` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was matched |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `mbid_mapping.S1` recording_mbid is empty exactly when match_type is no_match.
- `mbid_mapping.S2` One row per recording_msid.
- `across.S3` recording_mbid of listenbrainz.mbid_mapping, when present, refers to a row of listenbrainz.mbid_mapping_metadata.

## listenbrainz.mbid_mapping_metadata (stored)
One MusicBrainz recording's names and ids as the app copied them for matched listens.

| column | type | set by | what it holds |
|---|---|---|---|
| `artist_credit_id` | integer | app | the MusicBrainz artist credit id |
| `recording_mbid` | uuid | app | the MusicBrainz recording id (a UUID) |
| `release_mbid` | uuid | app | the MusicBrainz release id (a UUID) |
| `release_name` | text | app | the release's name |
| `artist_mbids` | uuid[] | app | the list of the artists' MusicBrainz ids (a PostgreSQL uuid array) |
| `artist_credit_name` | text | app | the artist credit as shown |
| `recording_name` | text | app | the recording's name |
| `last_updated` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was copied |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `mbid_mapping_metadata.S1` artist_mbids is a flat list.
- `mbid_mapping_metadata.S2` One row per recording_mbid.
- `across.S3` recording_mbid of listenbrainz.mbid_mapping, when present, refers to a row of listenbrainz.mbid_mapping_metadata.

## listenbrainz.artist_credit (stored)
One artist name as listens spelled it, with the MessyBrainz id the app gave it.

| column | type | set by | what it holds |
|---|---|---|---|
| `gid` | uuid | app | the MessyBrainz artist id (a new UUID); listens carry it as artist_msid |
| `name` | text | app | the artist name exactly as first submitted |
| `submitted` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was first submitted |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `artist_credit.S1` No two rows have the same gid.

## listenbrainz.release (stored)
One release title as listens spelled it, with the MessyBrainz id the app gave it.

| column | type | set by | what it holds |
|---|---|---|---|
| `gid` | uuid | app | the MessyBrainz release id (a new UUID); listens carry it as release_msid |
| `title` | text | app | the release title exactly as first submitted |
| `submitted` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was first submitted |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `release.S1` No two rows have the same gid.

## listenbrainz.recording_json (stored)
One distinct recording description that listens submitted, and its hashes.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `data` | jsonb | app | the recording as built in `listen.T2`: `artist`, `title` and the optional `release`, `artist_mbids`, `release_mbid`, `recording_mbid`, `track_number`, `spotify_id` |
| `data_sha256` | character(64) | app | messybrainz_sha256 of data |
| `meta_sha256` | character(64) | app | messybrainz_sha256 of the object of data's artist and title |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `recording_json.S1` No two rows have the same data_sha256.
- `across.S4` data of listenbrainz.recording refers to a row of listenbrainz.recording_json.

## listenbrainz.recording (stored)
One MessyBrainz recording: its MessyBrainz id and the description, artist and release it stands for.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `gid` | uuid | app | the MessyBrainz recording id (a new UUID); listens, feedback and pins carry it as recording_msid |
| `data` | integer | app | its description; links to listenbrainz.recording_json |
| `artist` | uuid | app | the gid of its listenbrainz.artist_credit |
| `release` | uuid | app | the gid of its listenbrainz.release; NULL when it has no release |
| `submitted` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was first submitted |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `recording.S1` No two rows have the same gid.
- `across.S4` data of listenbrainz.recording refers to a row of listenbrainz.recording_json.

## listenbrainz.release_color (stored)
The most prominent colour of one release's cover art image.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the row id |
| `caa_id` | bigint | app | the Cover Art Archive image id |
| `release_mbid` | uuid | app | the release's MusicBrainz id (a UUID) |
| `red` | smallint | app | the colour's red component |
| `green` | smallint | app | the colour's green component |
| `blue` | smallint | app | the colour's blue component |
| `color` | cube | app | the colour as a PostgreSQL cube of (red, green, blue), used to find releases of a near colour |
| `last_updated` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was computed |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `release_color.S1` No two rows have the same caa_id.

## listenbrainz.data_dump (stored)
One data dump the app made: its number and when.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the dump's number |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the dump was made |

Writes you may make: none (you may only read this table).