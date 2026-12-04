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
- Your device follows listenbrainz.live_subscription. A COMMIT that changes it waits until the device has applied the change; if the device refuses, the whole transaction is rolled back and you get its reason.

SQL functions you may call in a statement:
- `messybrainz_ids(artist_name, track_name, release_name, artist_mbids, release_mbid, recording_mbid, track_number, spotify_id)`: gives a track's MessyBrainz ids, keeping MessyBrainz's property that the same artist name gets the same artist MSID, the same release name the same release MSID and the same recording data (all its arguments) the same recording MSID, and new data a new one: it computes each MSID, a UUID in text, from its data, so the same data always gives the same MSID. Its MSIDs are therefore other values than the app's, whose MessyBrainz draws new ones at random; the twin test compares MSID columns only for being empty or not. artist_name and track_name are text; artist_mbids is a list of texts; track_number and spotify_id are json values, as the additional_info holds them; any argument after track_name may be NULL, and the lookup then leaves it out, while a given `''`, `[]` or JSON null is data that is sent like any other value. It returns a json object with `artist_msid` and `recording_msid`, with `release_msid` when a release name was given (release_name not NULL, `''` included), and with `artist_mbids`, `release_mbid` and `recording_mbid` when MessyBrainz knows them; it returns NULL when MessyBrainz finds no data, and `listens.A2` and `playing_now.A2` then refuse the statement. It raises an error, which refuses the statement, when MessyBrainz calls the data bad (the app answers 400). `listens.T2` and `playing_now.T2` call it. It reads and writes nothing of this app's state.
- `mbid_lookup(artist_name, recording_name, release_name)`: finds the MusicBrainz recording that a track's names stand for, in the app's copy of MusicBrainz's data (listenbrainz.mb_recording, listenbrainz.mb_recording_artist, listenbrainz.mb_artist and listenbrainz.mb_release), which it only reads. artist_name and recording_name are text; release_name is text or NULL (then the match does not use it). It returns a json object with `recording_mbid`, `recording_name`, `artist_credit_name`, `artist_mbids` (a list, in the order of listenbrainz.mb_recording_artist), `release_name`, `release_mbid` and `match_type` (`exact_match`, `high_quality`, `med_quality` or `low_quality`), or NULL when no row of listenbrainz.mb_recording matches: the names are then missing from MusicBrainz. The same names give the same result while those tables are unchanged, so a recording added to MusicBrainz is found once the app has its entry. Agent statements call it: on many name pairs in one statement (batch matching), and on the user's listens whose recording_mbid is NULL, of which those it gives NULL for are the listens missing from MusicBrainz. `stats_builder` calls it for listens without a recording_mbid. It writes nothing.
- `recording_details(recording_mbid, recording_msid)`: gives the track details of a recording as a json object. When recording_mbid (text, a UUID) is given, from the app's copy of MusicBrainz's data: `recording_name`, `artist_credit_name`, `length_ms`, `first_release_year` and `genres` (a list) from the recording's row of listenbrainz.mb_recording (its name, artist_credit_name, length_ms, first_release_year and genres); `artists` (each with `artist_mbid`, `artist_name` and `country`, an ISO 3166-1 alpha-3 code or NULL), in order, from its rows of listenbrainz.mb_recording_artist and their rows of listenbrainz.mb_artist; and `release_name`, `release_mbid`, `release_group_mbid` and `release_group_name` from the row of listenbrainz.mb_release its release_mbid names; each NULL (or `[]`) when the entry does not have it; NULL when listenbrainz.mb_recording has no such recording. When recording_mbid is NULL and recording_msid (text) is given, from the newest listen in listenbrainz.listens with that recording_msid that the caller can see: `recording_name` (its track_name), `artist_credit_name` (its artist_name) and `release_name`, the other keys NULL; NULL when there is no such listen. Agent statements call it for the track of a pin, a feed event, a playlist track or a listen (a listen without a `duration` or `duration_ms` in its additional_info takes its length from `length_ms`, and a listen counts as skipped when the user's next listen starts before that length has passed); `playlist_xspf` and `stats_builder` call it. It writes nothing.
- `playlist_xspf(playlist_id, with_details)`: gives a playlist as an XSPF document (version 1, XML text) for the client to save as a `.xspf` file, or NULL when the caller cannot see the playlist in listenbrainz.playlist. The document has the playlist's `title` (name), `annotation` (description), `creator` (the creator's musicbrainz_id in listenbrainz.user, or `ListenBrainz` for a playlist the app made), `date` (created) and `identifier` (`https://listenbrainz.org/playlist/<mbid>`), and its tracks from listenbrainz.playlist_recording in position order, each with `identifier` `https://musicbrainz.org/recording/<recording_mbid>` and `title` (the recording_name that `recording_details` gives). When with_details is 1, each track also has `creator`, `album` and `duration` (ms) from `recording_details`, and an `extension` with the MusicBrainz ids of its artists and release, who added it (added_by_id's musicbrainz_id) and when (created); when it is 0, a track has only its identifier and title. Agent statements call it. It writes nothing.

# The tables
## listenbrainz.user (stored)
One ListenBrainz user: the MusicBrainz name they signed in with, when the account was made, the secret token their players submit with, when they last signed in, and the time of the newest listen that their previous imports submitted.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the user; a serial number given when the account is made. Other tables point to it |
| `created` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the account was made: the time of its insert. The Last.fm-compatible `user.getInfo` shows it as `registered` |
| `musicbrainz_id` | character varying | app | the user's MusicBrainz user name, taken from MusicBrainz at the first sign-in; it never changes. Escaped as that column says, it is the user_name of the user's listens (`listenbrainz.listens.user_name`), and it names the user's pages (`/user/<musicbrainz_id>`). It is never empty (NULL), and no two users have the same musicbrainz_id, ignoring case: the database refuses the second |
| `latest_import` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user | the time of the newest listen that the user's previous imports submitted, in whole seconds; importers stop paging back when they reach it. A new user has 1970-01-01 00:00:00 UTC (the epoch), which `/1/latest-import` reports as 0. It is never empty (NULL) |

Writes you may make:
- `user.A2` The user changes the user's own latest_import.

What the app does with a write:
- `user.T1` When a change sets latest_import to a time that is not later than its stored value (compared in whole seconds), the app keeps the stored value.

Checked at COMMIT:
- `across.S3` Each of these names a user in listenbrainz.user: user_1 of listenbrainz.user_relationship, collaborator_id of listenbrainz.playlist_collaborator, target_user_id of listenbrainz.live_subscription when not NULL, and each id in the metadata `users` of a `personal_recording_recommendation` event in listenbrainz.user_timeline_event.

## listenbrainz.listens (stored)
One listen: whose it is, when it was listened to, the track's artist, release and recording names with their MessyBrainz ids (MSIDs) and MusicBrainz ids (MBIDs), its tags, and the other information the player sent. In the app it is a point of the user's measurement in the InfluxDB listen store, and a listen is identified by user_name, time and dedup_tag.

| column | type | set by | what it holds |
|---|---|---|---|
| `time` | bigint (the state schema's time (epoch s; moment)) | user | when the user listened: the submission's `listened_at`, a whole number of seconds since 1970-01-01 00:00:00 UTC. The API returns it as `listened_at` and reads listens newest first by it; its `min_ts`/`max_ts` compare with it and exclude the bound. `time` is an SQL keyword (not reserved in PostgreSQL); quote it as `"time"` |
| `user_name` | text | app | the musicbrainz_id of the user whose listen it is, as `utils.py#escape` writes it: each backslash doubled, a backslash before each double quote, and each newline written as a backslash and `n`. It is stored with that one level of backslashes (InfluxDB undoes only its line protocol's own escaping when it stores the point) and read back as stored, so a name without those characters is the musicbrainz_id itself; it links to the listenbrainz.user row whose musicbrainz_id, escaped so, it is. The app keeps one measurement per user, named by the musicbrainz_id. A listen whose added additional_info has a `user_name` key holds that key's value here instead, also escaped (`listens.T6`) |
| `dedup_tag` | bigint | app | 0 for a listen that was the first the user had at its time; for a listen added at a time at which the user already had listens of other recordings (including one added earlier in the same statement), one more than the largest dedup_tag among them (`listens.T4`), so that a listen added after a deletion never takes a dedup_tag still in use. It lets listens of different recordings share a second |
| `artist_name` | text | user, app | the artist name as the player gave it, stored as sent (it does not go through `utils.py#escape`). `listens.T6` replaces it when the added additional_info has an `artist_name` key |
| `artist_msid` | text | app | the MessyBrainz id of the artist, a UUID in text, from MessyBrainz |
| `artist_mbids` | text | user, app | the MusicBrainz ids of the artists, joined with `,` and no spaces; NULL when there are none (a listen added with `''` holds NULL, `listens.T7`). MessyBrainz may fill it (`listens.T2`) |
| `release_name` | text | user, app | the name of the release the track was played from, stored as sent (it does not go through `utils.py#escape`); NULL when the player gave none or gave `''` (`listens.T7`). `listens.T6` replaces it when the added additional_info has a `release_name` key |
| `release_msid` | text | app | the MessyBrainz id of the release, a UUID in text; NULL when MessyBrainz gives none, which is when the listen was added without a release_name. A listen added with release_name `''` was given one (`listens.T2`), so it may hold a release_msid while its release_name is NULL (`listens.T7`) |
| `release_mbid` | text | user, app | the MusicBrainz id of the release; NULL when there is none (a listen added with `''` holds NULL, `listens.T7`). MessyBrainz may fill it (`listens.T2`) |
| `track_name` | text | user, app | the track name as the player gave it, stored as sent (it does not go through `utils.py#escape`). A non-empty value of another type than text (a JSON number) is accepted, as the app's validation accepts it, and stored as its text (`5` as `5`). `listens.T6` replaces it when the added additional_info has a `track_name` key |
| `recording_msid` | text | app | the MessyBrainz id of the recording, a UUID in text. With user_name and time it tells duplicates apart (`listens.T3`) |
| `recording_mbid` | text | user, app | the MusicBrainz id of the recording; NULL when there is none (a listen added with `''` holds NULL, `listens.T7`). MessyBrainz may fill it (`listens.T2`) |
| `tags` | text | user | the user's tags for the listen, joined with `,`; NULL when there are none (a listen added with `''` holds NULL, `listens.T7`). The API returns them split at the commas |
| `additional_info` | jsonb | user, app | an object holding the other keys the player sent in `track_metadata.additional_info`, each with a text value (the app keeps each as its own field of the point). Keys inside nested objects are joined with `.` (`{"nested": {"info": "x"}}` is kept as `{"nested.info": "x"}`), and each value is the text that Python's `str()` writes for it (`5` → `"5"`, `true` → `"True"`, `null` → `"None"`, `["a"]` → `"['a']"`) as `utils.py#escape` then writes it: each backslash doubled, a backslash before each double quote, and each newline written as a backslash and `n` (`a"b` → `a\"b`). The values are stored with that one level of backslashes (InfluxDB undoes only its line protocol's own escaping) and read back as stored. A key whose text is `''` is not kept (`listens.T7`). Only user_name and these values go through `escape`; the other columns are stored as sent. It never holds the keys that have their own column in this table (a key `user_name`, `artist_name`, `release_name` or `track_name` replaces that column, `listens.T6`), nor `release_group_mbid`, `track_mbid`, `work_mbids`, `tracknumber`, `isrc` or `spotify_id`, which the app does not keep (`listens.T5`). `{}` when there are none. The API returns these keys inside `track_metadata.additional_info`. A scrobble through the Last.fm-compatible `/2.0/` path also gets `choosen_by_user` here (`1` unless the request gives `choosenByUser`), and its `mbid` and `trackNumber` go to keys the listen does not keep; a row cannot show that it came through `/2.0/`, so the port does not add `choosen_by_user` for those listens: a limit of the port |

Writes you may make:
- `listens.A2` The user adds listens; a listen is never changed. In an added listen, artist_name and track_name are not empty. In the added additional_info, `release_group_mbid` and `track_mbid`, when given and not empty, are UUIDs, and `work_mbids`, when given, is a list of UUIDs (a UUID is text that Python's `uuid.UUID` accepts: 32 hex digits in any case, with or without hyphens, braces or a `urn:uuid:` prefix). A listen is added only when `messybrainz_ids`, called with the values `listens.T2` passes, gives MSIDs for it (does not return NULL): a listen cannot be added without them.
- `listens.A3` The user deletes the user's own listens: those whose user_name is the user's musicbrainz_id in listenbrainz.user, escaped as the user_name column says. A deleted listen is gone from everyone's reads, and statistics built after it (`stats_builder`) leave it out.

What the app does with a write:
- `listens.T1` When a listen is added, the app fills user_name with the musicbrainz_id of the user in listenbrainz.user, escaped as the user_name column says.
- `listens.T2` When a listen is added, the app looks up its MessyBrainz ids with `messybrainz_ids(artist_name, track_name, release_name, artist_mbids, release_mbid, recording_mbid, track_number, spotify_id)`, using the values as the statement adds them, before `listens.T7` stores `''` as NULL, so that a value given as `''` is sent and one the statement leaves out (NULL) is not, as the app tests whether the request has the key: release_name, artist_mbids, release_mbid and recording_mbid are given whenever the statement gives them (not NULL), `''` included, artist_mbids as the list of its comma-separated UUIDs (`''` stands for the empty list `[]`); track_number and spotify_id are given whenever the added additional_info has the key `track_number` or `spotify_id`, whatever its value, as that value; an argument the statement leaves out is not given. It fills artist_msid and recording_msid, and release_msid when the result has one. When the statement leaves all three of artist_mbids, release_mbid and recording_mbid out (NULL) and the result has artist MBIDs, a release MBID and a recording MBID, it also fills those three columns from the result; a statement that gives any of the three, `''` included, gets no MBIDs from the result. A key the request sends as JSON null, which the app counts as sent (it passes the value to MessyBrainz, artist_mbids only when it is a list, and it blocks the fill), reaches the statement as NULL, which the port counts as not sent: a limit of the port, and the twin test expects that difference when a case sends a null.
- `listens.T3` When a listen is added with the same user_name, time and recording_msid as a listen already in listenbrainz.listens (including one added earlier in the same statement), the app drops the added listen, so nothing is added.
- `listens.T4` When a listen is added at a time at which the user already has listens in listenbrainz.listens (including one added earlier in the same statement; all of other recordings, after `listens.T3`), the app sets its dedup_tag to one more than the largest dedup_tag among them; otherwise dedup_tag is 0. So two listens of different recordings added together in one statement at one second get dedup_tag 0 and 1.
- `listens.T5` When a listen is added, after `listens.T2`, the app rewrites its additional_info as that column says: it joins the keys of nested objects with `.`, turns every value into the text that Python's `str()` writes for it and escapes that text with `utils.py#escape`, and removes the keys `artist_mbids`, `release_mbid`, `recording_mbid`, `tags`, `artist_msid`, `release_msid`, `recording_msid`, `release_group_mbid`, `track_mbid`, `work_mbids`, `tracknumber`, `isrc` and `spotify_id`.
- `listens.T6` When a listen is added whose additional_info, after `listens.T5`, has a key `user_name`, `artist_name`, `release_name` or `track_name`, the app sets that column to the key's value (the escaped text `listens.T5` made) and removes the key from additional_info, as the app writes the extra keys into the point's fields after its own fields. The rules that compare user_name (`listens.T3`, `listens.T4`, `listens.S4`, `listens.S5`) see the value so replaced, where the app goes by the user's measurement, which a row cannot show: a limit of the port.
- `listens.T7` When a listen is added, after `listens.T6`, the app stores each of artist_name, release_name, artist_mbids, release_mbid, track_name, recording_mbid and tags that is `''` as NULL, and removes from additional_info each key whose text is `''`. `Listen.to_influx` writes `''` for a release name, artist MBIDs, release MBID, recording MBID or tags the listen does not have, the InfluxDB client the app pins (`influxdb == 4.1.0`) leaves a field whose value is empty text out of the point it writes, and a field that is not in the point reads back as NULL (`Listen.from_influx` returns it as null, or as `[]` for artist_mbids and tags).

Checked at COMMIT:
- `listens.S2` artist_mbids, when not NULL, is UUIDs joined with commas, and release_mbid and recording_mbid, when not NULL, are each a UUID (as `listens.A2` says what a UUID is).
- `listens.S3` tags, split at its commas, holds at most 50 tags, and none is longer than 64 characters.
- `listens.S4` No two listens have the same user_name, time and dedup_tag.
- `listens.S5` No two listens have the same user_name, time and recording_msid.
- `listens.S6` time, user_name, artist_msid and recording_msid are never empty (NULL).

## listenbrainz.playing_now (stored)
The track a user is playing now: the track's metadata, its MessyBrainz ids, and when it stops counting as playing.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | bigint | app | the user who is playing it; links to listenbrainz.user. A user has at most one row |
| `track_metadata` | jsonb | user, app | the `track_metadata` object the player sent, kept as sent: `artist_name`, `track_name`, an optional `release_name`, and `additional_info` (an object; `{}` when the player sent none), to which the app adds MBIDs as `playing_now.T2` says. It does not hold the MessyBrainz ids, which have their own columns (in the app's stored value they are the keys `artist_msid` and `release_msid` of its additional_info). A now playing through the Last.fm-compatible `/2.0/` path also gets `choosen_by_user` in its additional_info (the number `1` unless the request gives `choosenByUser`, whose text is kept), and the path puts the request's `trackNumber` in the additional_info as `tracknumber` and its `mbid` at the top of track_metadata as `release_mbid`, both as text; the port keeps track_metadata as the statement writes it. A row cannot show that it came through `/2.0/`, so the port does not add `choosen_by_user` for those rows, and the twin test expects that difference for `/2.0/` now playing: a limit of the port, as for `listenbrainz.listens.additional_info` |
| `artist_msid` | text | app | the MessyBrainz id of the artist, a UUID in text |
| `release_msid` | text | app | the MessyBrainz id of the release, a UUID in text; NULL when MessyBrainz gives none, which is when no release name was given |
| `recording_msid` | text | app | the MessyBrainz id of the recording, a UUID in text |
| `expires_at` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the track stops counting as playing now |
| `submission_client` | text | app | the name of the player that sent the row: the text of `submission_client` in track_metadata's additional_info, as `playing_now.T4` copies it; NULL when the player sent none, and in the rows the table already had. A player that clears the user's playing now only when it sent it deletes the row only where submission_client is its own name |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `playing_now.A2` The user adds playing-now rows; the user does not change them. A row is added only when `messybrainz_ids`, called with the values `playing_now.T2` passes, gives MSIDs for it (does not return NULL).
- `playing_now.A3` The user deletes the user's own row, whether or not it still counts as playing now.

What the app does with a write:
- `playing_now.T1` When the user adds a row while the user already has one, the app removes the old row.
- `playing_now.T2` When a row is added, the app looks up `messybrainz_ids(artist_name, track_name, release_name, artist_mbids, release_mbid, recording_mbid, track_number, spotify_id)` with the values of track_metadata and its additional_info, each given only when present; it sets artist_msid and recording_msid, and release_msid when the result has one. When the additional_info has none of `artist_mbids`, `release_mbid` and `recording_mbid` and the result has artist MBIDs, a release MBID and a recording MBID, it adds those three keys to the additional_info.
- `playing_now.T3` When a row is added, the app sets expires_at to now plus the `duration` in track_metadata's additional_info, in seconds, or now plus 600 seconds when there is no duration.
- `playing_now.T4` When a row is added, the app sets submission_client to the text of `submission_client` in track_metadata's additional_info, or to NULL when the additional_info has no such key.

Checked at COMMIT:
- `playing_now.S1` track_metadata has an `artist_name` that is non-empty text and a non-empty `track_name`.
- `playing_now.S2` In track_metadata's additional_info, `tags`, when present, is a list of at most 50 tags, none longer than 64 characters.
- `playing_now.S3` In track_metadata's additional_info, `release_mbid`, `recording_mbid`, `release_group_mbid` and `track_mbid`, when present and not empty, are UUIDs, and `artist_mbids` and `work_mbids`, when present, are lists of UUIDs (as `listens.A2` says what a UUID is).
- `playing_now.S4` `duration` in track_metadata's additional_info, when present, is a whole number of seconds greater than 0, as a JSON number or as text.

## listenbrainz.user_setting (stored)
One user's settings: the time zone in which the app counts the hours of the user's day.

| column | type | set by | what it holds |
|---|---|---|---|
| `user_id` | bigint (the state schema's integer, key) | app | the user; links to listenbrainz.user. A user has at most one row: the key refuses a second |
| `timezone_name` | text | user | the IANA name of the user's time zone (`Europe/Berlin`); NULL means UTC. `stats_builder` counts the hours of the user's `genre_activity` statistics (listenbrainz.user_stat) in it; it does not change the time zone of any time column |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `user_setting.A2` The user adds the user's own row and changes its timezone_name.

Checked at COMMIT:
- `user_setting.S1` timezone_name, when not NULL, is a time zone name that the IANA time zone database knows.

## listenbrainz.user_relationship (stored)
One follow: the user who follows, the user who is followed, and when the follow began.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the follow; a serial number |
| `user_0` | bigint | app | the user who follows; links to listenbrainz.user |
| `user_1` | bigint | user | the user who is followed; links to listenbrainz.user |
| `relationship_type` | text | user | the kind of relationship: `follow`, the only kind, which a row added without it holds |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the user began to follow: the time of its insert (`user_relationship.T3`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_0` to you (me()); do not give it.

Writes you may make:
- `user_relationship.A2` The user adds rows, following other users; rows are not changed.
- `user_relationship.A3` The user deletes the rows whose user_0 is the user (unfollowing).

What the app does with a write:
- `user_relationship.T1` When a row is added, the app adds to listenbrainz.user_timeline_event a `follow` event whose user_id is user_0 and whose metadata holds `followed_user_id` (user_1) and `relationship_id` (this row's id).
- `user_relationship.T2` When a row is deleted, the app deletes the `follow` event in listenbrainz.user_timeline_event whose metadata `relationship_id` is this row's id.
- `user_relationship.T3` When a row is added without a created, the app sets its created to now.

Checked at COMMIT:
- `user_relationship.S1` relationship_type is `follow`.
- `user_relationship.S2` user_0 and user_1 differ: a user does not follow themselves.
- `user_relationship.S3` No two rows have the same user_0, user_1 and relationship_type.
- `across.S3` Each of these names a user in listenbrainz.user: user_1 of listenbrainz.user_relationship, collaborator_id of listenbrainz.playlist_collaborator, target_user_id of listenbrainz.live_subscription when not NULL, and each id in the metadata `users` of a `personal_recording_recommendation` event in listenbrainz.user_timeline_event.
- `across.S7` Each `recording_pin` event in listenbrainz.user_timeline_event names by `pinned_recording_id` a pin in listenbrainz.pinned_recording with the same user_id, and each pin has exactly one such event; each `follow` event names by `relationship_id` a row of listenbrainz.user_relationship whose user_0 is the event's user_id and whose user_1 is its `followed_user_id`, and each such row has exactly one such event.

## listenbrainz.playlist (stored)
One playlist: its public id, who made it and for whom, its title, description and visibility, the playlist it was copied from, the recommendation that made it, and when it was made and last changed.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the playlist; a serial number |
| `mbid` | text | app | the playlist's public id: a random UUID (version 4) in text, given when the playlist is added. Links to the playlist use it (`/playlist/<mbid>`); a link gives no access by itself (`playlist.A1`) |
| `creator_id` | bigint | app | the user who made it; links to listenbrainz.user. NULL for a playlist the app made (a recommendation playlist), which is shown as made by ListenBrainz |
| `name` | text | user | the title |
| `description` | text | user | the description; NULL when there is none |
| `public` | boolean | user | 1 when everyone can see the playlist, 0 when it is private and seen only by the users `playlist.A1` names. The adding statement gives it: it has no default |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was added: the time of its insert (`playlist.T4`) |
| `last_updated` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it, its tracks or its collaborators last changed (`playlist.T2`); for a new playlist, its created time (`playlist.T4`) |
| `copied_from_id` | bigint | user, app | the playlist this one was copied from, given only when it is added; links to listenbrainz.playlist. NULL for a playlist that is not a copy; the app sets it to NULL when the source is deleted (`playlist.T3`) |
| `created_for_id` | bigint | app | the user the app made this playlist for (a recommendation playlist); links to listenbrainz.user. NULL for the playlists users make |
| `source_patch` | text | app | for a recommendation playlist, the recommendation that made it: `weekly-jams` or `weekly-exploration`; NULL for the playlists users make |

What the app does on every add and delete:
- When you add a row, the app sets `creator_id` to you (me()); do not give it.

Writes you may make:
- `playlist.A2` The user adds playlists, giving name, description and public, and, to make a copy, copied_from_id, which names a playlist the user can see.
- `playlist.A3` The user changes name, description and public of the playlists whose creator_id is the user, and deletes them; no other column is changed.

What the app does with a write:
- `playlist.T1` When a playlist is added with copied_from_id, the app adds to listenbrainz.playlist_recording, for each track of that playlist, a track of the new playlist with the same position, recording_mbid, added_by_id and created.
- `playlist.T2` At COMMIT, once for each playlist whose rows in listenbrainz.playlist, listenbrainz.playlist_recording or listenbrainz.playlist_collaborator changed, the app sets its last_updated to now; it does nothing for a playlist deleted in the transaction.
- `playlist.T3` When a playlist is deleted, the app deletes its tracks in listenbrainz.playlist_recording, its collaborators in listenbrainz.playlist_collaborator and its subscriptions in listenbrainz.live_subscription, and sets copied_from_id to NULL in the playlists copied from it.
- `playlist.T4` When a playlist is added, by a user, as a copy or by `stats_builder`, the app sets its created to now and its last_updated to that same time, before `playlist.T2` runs at COMMIT.

Checked at COMMIT:
- `playlist.S1` name is not empty and not only spaces.
- `playlist.S2` No two playlists have the same mbid.
- `playlist.S3` public is 0 or 1, never NULL.
- `playlist.S4` created_for_id and source_patch are both NULL or both set, and when they are set creator_id is NULL.
- `across.S4` Each playlist_id of listenbrainz.playlist_recording and listenbrainz.playlist_collaborator, each playlist_id of listenbrainz.live_subscription that is not NULL, and each copied_from_id of listenbrainz.playlist that is not NULL names a playlist in listenbrainz.playlist.
- `across.S5` A collaborator in listenbrainz.playlist_collaborator is not the creator (creator_id in listenbrainz.playlist) of its playlist.

## listenbrainz.playlist_collaborator (stored)
One collaborator of a playlist: the playlist and the user who may edit its tracks with its creator.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row; a serial number |
| `playlist_id` | bigint | user | the playlist; links to listenbrainz.playlist |
| `collaborator_id` | bigint | user | the collaborator; links to listenbrainz.user. A collaborator adds, moves and removes the playlist's tracks (`playlist_recording.A2`) and sees the playlist when it is private (`playlist.A1`), but does not change its title, description, visibility or collaborators, nor delete it |

Writes you may make:
- `playlist_collaborator.A2` The user adds and deletes the collaborators of the playlists whose creator_id in listenbrainz.playlist is the user; rows are not changed.

Checked at COMMIT:
- `playlist_collaborator.S1` No two rows have the same playlist_id and collaborator_id.
- `across.S3` Each of these names a user in listenbrainz.user: user_1 of listenbrainz.user_relationship, collaborator_id of listenbrainz.playlist_collaborator, target_user_id of listenbrainz.live_subscription when not NULL, and each id in the metadata `users` of a `personal_recording_recommendation` event in listenbrainz.user_timeline_event.
- `across.S4` Each playlist_id of listenbrainz.playlist_recording and listenbrainz.playlist_collaborator, each playlist_id of listenbrainz.live_subscription that is not NULL, and each copied_from_id of listenbrainz.playlist that is not NULL names a playlist in listenbrainz.playlist.
- `across.S5` A collaborator in listenbrainz.playlist_collaborator is not the creator (creator_id in listenbrainz.playlist) of its playlist.

## listenbrainz.playlist_recording (stored)
One track of a playlist: the playlist, the track's place in it, its MusicBrainz recording, who added it and when.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the track; a serial number |
| `playlist_id` | bigint | user | the playlist; links to listenbrainz.playlist |
| `position` | double precision | user, app | the place of the track in its playlist, from 0. After each transaction the tracks of a playlist are numbered 0, 1, 2, … in order (`playlist_recording.T2`). A statement places a track by giving it any number, fractions included: the track goes where that number falls among the other tracks, and before an unmoved track that has the same number (to move a track from 1 to just after the track at 4, give it 4.5; to move tracks 3–5 to the front, give them -3, -2, -1). A track added without one goes last (`playlist_recording.T1`) |
| `recording_mbid` | text | user | the MusicBrainz id of the recording, a UUID in text |
| `added_by_id` | bigint | app | the user who added the track; links to listenbrainz.user. On a copy (`playlist.T1`), the user who added it to the source; NULL for a track the app put in a recommendation playlist (`stats_builder`) |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the track was added: the time of its insert (`playlist_recording.T3`). On a copy, when it was added to the source, which `playlist.T1` gives it |

What the app does on every add and delete:
- When you add a row, the app sets `added_by_id` to you (me()); do not give it.

Writes you may make:
- `playlist_recording.A2` On the playlists whose creator_id in listenbrainz.playlist is the user, or on which the user is a collaborator in listenbrainz.playlist_collaborator, the user adds tracks, changes their position and deletes them; playlist_id and recording_mbid are not changed.

What the app does with a write:
- `playlist_recording.T1` When a track is added without a position, the app sets its position to one more than the largest position among the other tracks of its playlist, or to 0 when it is the first.
- `playlist_recording.T2` At COMMIT, once for each playlist whose rows in listenbrainz.playlist_recording changed, the app renumbers its tracks 0, 1, 2, … in the order of their positions; where tracks share a position, those added or whose position changed in the transaction come before the others, and tracks that still tie go in the order of id.
- `playlist_recording.T3` When a track is added without a created (by a user, or by `stats_builder` to a recommendation playlist), the app sets its created to now; a track that `playlist.T1` copies is added with its source's created and keeps it.

Checked at COMMIT:
- `playlist_recording.S1` recording_mbid is a UUID (as `listens.A2` says what a UUID is).
- `playlist_recording.S2` In each playlist, the positions of its tracks are 0, 1, … up to one less than the number of its tracks, each once.
- `across.S4` Each playlist_id of listenbrainz.playlist_recording and listenbrainz.playlist_collaborator, each playlist_id of listenbrainz.live_subscription that is not NULL, and each copied_from_id of listenbrainz.playlist that is not NULL names a playlist in listenbrainz.playlist.

## listenbrainz.live_subscription (runtime)
One live subscription held by one of the user's devices: the listens, the playing now or the playlist whose changes the device receives as they are committed.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the subscription; a serial number |
| `user_id` | bigint | app | the user; links to listenbrainz.user |
| `device_id` | text | user | the device (or open connection) that holds it, as the device's app names itself; `live_updates` on that device follows the row |
| `topic` | text | user | what it receives: `listens` (each listen added to or deleted from the target user's listens), `playing_now` (the target user's playing-now row as it is added or removed) or `playlist` (each change to the playlist, its tracks and its collaborators) |
| `target_user_id` | bigint | user | for `listens` and `playing_now`, the user whose listens or playing now it receives; links to listenbrainz.user. NULL for `playlist` |
| `playlist_id` | bigint | user | for `playlist`, the playlist it receives; links to listenbrainz.playlist. NULL otherwise |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was added: the time of its insert (`live_subscription.T1`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `live_subscription.A2` The user adds and deletes the user's own rows; rows are not changed. A `playlist` subscription names a playlist the user can see in listenbrainz.playlist.

What the app does with a write:
- `live_subscription.T1` When a row is added without a created, the app sets its created to now.

Checked at COMMIT:
- `live_subscription.S1` topic is `listens`, `playing_now` or `playlist`; a `listens` or `playing_now` row has a target_user_id and no playlist_id, and a `playlist` row has a playlist_id and no target_user_id.
- `across.S3` Each of these names a user in listenbrainz.user: user_1 of listenbrainz.user_relationship, collaborator_id of listenbrainz.playlist_collaborator, target_user_id of listenbrainz.live_subscription when not NULL, and each id in the metadata `users` of a `personal_recording_recommendation` event in listenbrainz.user_timeline_event.
- `across.S4` Each playlist_id of listenbrainz.playlist_recording and listenbrainz.playlist_collaborator, each playlist_id of listenbrainz.live_subscription that is not NULL, and each copied_from_id of listenbrainz.playlist that is not NULL names a playlist in listenbrainz.playlist.

## listenbrainz.recording_feedback (stored)
One user's love or hate of a recording: the user, the recording by its MusicBrainz id or its MessyBrainz id, the score, and when it was given.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row; a serial number |
| `user_id` | bigint | app | the user who gave it; links to listenbrainz.user |
| `recording_msid` | text | user | the MessyBrainz id of the recording (`listenbrainz.listens.recording_msid`), for a track known only by the names a player sent; NULL when the row names the recording by recording_mbid alone |
| `recording_mbid` | text | user | the MusicBrainz id of the recording, a UUID in text; NULL when the row names it by recording_msid alone |
| `score` | bigint | user | 1 for love, -1 for hate. Having no opinion is having no row |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the user gave this score: the time of the insert (`recording_feedback.T3`), or of the last change of score (`recording_feedback.T2`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `recording_feedback.A2` The user adds rows; a recording_msid given is the recording_msid of a listen in listenbrainz.listens.
- `recording_feedback.A3` The user changes the score of the user's own rows and deletes them (clearing the mark); recording_msid and recording_mbid are not changed.

What the app does with a write:
- `recording_feedback.T1` When the user adds a row, the app deletes every older row of the user in listenbrainz.recording_feedback that names the same recording, by the same recording_mbid or by the same recording_msid, including one added earlier in the same statement, so that a new row that matches one older row by each id removes both.
- `recording_feedback.T2` When the score of a row changes, the app sets its created to now.
- `recording_feedback.T3` When a row is added, the app sets its created to now.

Checked at COMMIT:
- `recording_feedback.S1` score is 1 or -1.
- `recording_feedback.S2` A row has a recording_mbid or a recording_msid, or both; recording_mbid, when not NULL, is a UUID (as `listens.A2` says what a UUID is).
- `recording_feedback.S3` No two rows of one user have the same recording_mbid, and no two have the same recording_msid.

## listenbrainz.recommendation_feedback (stored)
One user's rating of a track recommended to them: the user, the recording, the rating, and when it was given.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row; a serial number |
| `user_id` | bigint | app | the user who rated; links to listenbrainz.user |
| `recording_mbid` | text | user | the MusicBrainz id of the recommended recording, a UUID in text |
| `rating` | text | user | `love`, `like`, `dislike`, `hate` or `bad_recommendation` |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the user gave this rating: the time of the insert (`recommendation_feedback.T3`), or of the last change of rating (`recommendation_feedback.T2`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `recommendation_feedback.A2` The user adds rows, changes their rating and deletes them; recording_mbid is not changed.

What the app does with a write:
- `recommendation_feedback.T1` When the user adds a row for a recording_mbid the user has already rated in listenbrainz.recommendation_feedback, including in a row added earlier in the same statement, the app deletes the older row, so that rating a recording twice in one statement keeps the second rating.
- `recommendation_feedback.T2` When the rating of a row changes, the app sets its created to now.
- `recommendation_feedback.T3` When a row is added, the app sets its created to now.

Checked at COMMIT:
- `recommendation_feedback.S1` rating is `love`, `like`, `dislike`, `hate` or `bad_recommendation`.
- `recommendation_feedback.S2` recording_mbid is a UUID (as `listens.A2` says what a UUID is).
- `recommendation_feedback.S3` No two rows of one user have the same recording_mbid.

## listenbrainz.pinned_recording (stored)
One pin: the user who pinned a recording to their profile, the recording, the user's note, until when it stays pinned, and when it was pinned.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the pin; a serial number |
| `user_id` | bigint | app | the user who pinned it; links to listenbrainz.user |
| `recording_msid` | text | user | the MessyBrainz id of the recording (`listenbrainz.listens.recording_msid`); NULL when the pin names the recording by recording_mbid alone |
| `recording_mbid` | text | user | the MusicBrainz id of the recording, a UUID in text; NULL when the pin names it by recording_msid alone |
| `blurb_content` | text | user | the user's note on the pin; NULL when there is none |
| `pinned_until` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when the pin stops being active. The pin is active while pinned_until is later than now, and then goes away from the profile by itself; it stays in the user's history of pins. Unpinning sets it to now (`pinned_recording.A3`, `pinned_recording.T2`); a pin added without it gets 7 days after its created time (`pinned_recording.T1`) |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was pinned: the time of its insert (`pinned_recording.T5`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `pinned_recording.A2` The user adds pins; a recording_msid given is the recording_msid of a listen in listenbrainz.listens, and a pinned_until given is later than now.
- `pinned_recording.A3` The user changes the blurb_content of the user's own pins, and unpins the user's own active pin by changing its pinned_until to now (to no other value); recording_msid and recording_mbid are not changed.
- `pinned_recording.A4` The user deletes the user's own pins.

What the app does with a write:
- `pinned_recording.T1` When a pin is added without pinned_until, the app sets pinned_until to 7 days after its created time, after `pinned_recording.T5` has set it.
- `pinned_recording.T2` When the user adds a pin, the app sets to now the pinned_until of every other active pin of the user in listenbrainz.pinned_recording, including one added earlier in the same statement, so that only the last pin a statement adds stays active.
- `pinned_recording.T3` When a pin is added, the app adds to listenbrainz.user_timeline_event a `recording_pin` event whose user_id is the pin's user_id and whose metadata holds `pinned_recording_id` (this pin's id).
- `pinned_recording.T4` When a pin is deleted, the app deletes the `recording_pin` event in listenbrainz.user_timeline_event whose metadata `pinned_recording_id` is this pin's id.
- `pinned_recording.T5` When a pin is added, the app sets its created to now, before `pinned_recording.T1`, so that the 7-day default end counts from that time.

Checked at COMMIT:
- `pinned_recording.S1` A pin has a recording_mbid or a recording_msid, or both; recording_mbid, when not NULL, is a UUID (as `listens.A2` says what a UUID is).
- `pinned_recording.S2` blurb_content, when not NULL, is at most 280 characters.
- `pinned_recording.S3` pinned_until is not earlier than created.
- `pinned_recording.S4` A user has at most one active pin (one whose pinned_until is later than now).
- `across.S7` Each `recording_pin` event in listenbrainz.user_timeline_event names by `pinned_recording_id` a pin in listenbrainz.pinned_recording with the same user_id, and each pin has exactly one such event; each `follow` event names by `relationship_id` a row of listenbrainz.user_relationship whose user_0 is the event's user_id and whose user_1 is its `followed_user_id`, and each such row has exactly one such event.

## listenbrainz.user_timeline_event (stored)
One event of the feed: the user it is of, its kind, what it is about, and when it happened. The user's feed is the events `user_timeline_event.A1` shows the user, minus those the user has hidden in listenbrainz.hidden_timeline_event, together with the listens in listenbrainz.listens of the users whom the user follows in listenbrainz.user_relationship and of the users in the user's listenbrainz.similar_user rows (listens are read straight from listenbrainz.listens, not copied into events). The feed is read newest first, events by created and listens by listenbrainz.listens.time, and "since" and "before" a time compare with those columns.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the event; a serial number. A single event is opened by it |
| `user_id` | bigint | app | the user whose event it is: the one who recommended, pinned, followed, reviewed or thanked; for a `notification`, the user it is for. Links to listenbrainz.user |
| `event_type` | text | user | `recording_recommendation` (a track recommended to all the user's followers), `personal_recording_recommendation` (a track recommended to chosen followers), `review`, `thanks`, and, added only by the app, `recording_pin` (`pinned_recording.T3`), `follow` (`user_relationship.T1`) and `notification` (`stats_builder`, `import_runner`) |
| `metadata` | jsonb | user, app | an object whose keys depend on event_type. `recording_recommendation`: `recording_mbid` and/or `recording_msid`, the recommended recording. `personal_recording_recommendation`: those, `users` (the list of the ids of the users it is sent to) and an optional `blurb_content` (the note). `review`: `entity_type` (`recording`, `release_group` or `artist`), `entity_mbid`, `entity_name`, `text` and an optional `rating` (a whole number from 1 to 5). `thanks`: `original_event_id` (the event thanked for), an optional `blurb_content` (the message), and `original_event_type` and `thankee_id`, which the app adds (`user_timeline_event.T1`). `recording_pin`: `pinned_recording_id`; the track, note and dates are read from that pin in listenbrainz.pinned_recording. `follow`: `followed_user_id` and `relationship_id`. `notification`: `message` and `creator` (what sent it: `listenbrainz`). Track details of a recording are read with `recording_details` |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the event happened: the time of its insert (`user_timeline_event.T3`). The feed's events are read newest first by it; "since" and "before" a time compare with it (for the feed's listens, with their time) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `user_timeline_event.A2` The user adds events of type `recording_recommendation`, `personal_recording_recommendation`, `review` and `thanks`; events are not changed. A recording_msid given is the recording_msid of a listen in listenbrainz.listens. Each user in a personal recommendation's `users` follows the user in listenbrainz.user_relationship. A thanks event's `original_event_id` names an event of type `recording_recommendation`, `personal_recording_recommendation` or `recording_pin` that the user can see, whose user_id is not the user and is a user whom the user follows in listenbrainz.user_relationship; the statement does not give `original_event_type` or `thankee_id`.
- `user_timeline_event.A3` The user deletes the user's own `recording_recommendation` and `personal_recording_recommendation` events, and the `notification` events whose user_id is the user.

What the app does with a write:
- `user_timeline_event.T1` When a `thanks` event is added, the app sets its metadata `original_event_type` to the event_type of the event that `original_event_id` names and `thankee_id` to that event's user_id.
- `user_timeline_event.T2` When an event is deleted, the app deletes the rows of listenbrainz.hidden_timeline_event that hide it.
- `user_timeline_event.T3` When an event is added, whether a user adds it (`user_timeline_event.A2`) or the app does (the `recording_pin` event of `pinned_recording.T3`, the `follow` event of `user_relationship.T1`, and the `notification` events of `stats_builder` and `import_runner`), the app sets its created to now.

Checked at COMMIT:
- `user_timeline_event.S1` event_type is `recording_recommendation`, `personal_recording_recommendation`, `review`, `thanks`, `recording_pin`, `follow` or `notification`.
- `user_timeline_event.S2` metadata has the keys its event_type needs, as the metadata column says: a recommendation names its recording by a recording_mbid that is a UUID (as `listens.A2` says what a UUID is) or by a recording_msid, or both; a personal recommendation's `users` is a non-empty list of user ids, each once and none of them the event's user_id; a `blurb_content`, where present, is at most 280 characters; a review's entity_type is `recording`, `release_group` or `artist`, its entity_mbid a UUID, its text not empty, and its rating, when present, a whole number from 1 to 5; a thanks event has an `original_event_id`; a notification's message is not empty.
- `across.S3` Each of these names a user in listenbrainz.user: user_1 of listenbrainz.user_relationship, collaborator_id of listenbrainz.playlist_collaborator, target_user_id of listenbrainz.live_subscription when not NULL, and each id in the metadata `users` of a `personal_recording_recommendation` event in listenbrainz.user_timeline_event.
- `across.S6` The event_id of each row of listenbrainz.hidden_timeline_event names an event in listenbrainz.user_timeline_event.
- `across.S7` Each `recording_pin` event in listenbrainz.user_timeline_event names by `pinned_recording_id` a pin in listenbrainz.pinned_recording with the same user_id, and each pin has exactly one such event; each `follow` event names by `relationship_id` a row of listenbrainz.user_relationship whose user_0 is the event's user_id and whose user_1 is its `followed_user_id`, and each such row has exactly one such event.

## listenbrainz.hidden_timeline_event (stored)
One feed event that a user has hidden from their own feed: the user, the event, and when it was hidden.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row; a serial number |
| `user_id` | bigint | app | the user who hid it; links to listenbrainz.user |
| `event_id` | bigint | user | the hidden event; links to listenbrainz.user_timeline_event. The user's feed leaves out the events the user has hidden; deleting the row shows the event again |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was hidden: the time of its insert (`hidden_timeline_event.T1`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `hidden_timeline_event.A2` The user adds rows that hide events the user can see in listenbrainz.user_timeline_event, and deletes the user's own rows to show the event again; rows are not changed.

What the app does with a write:
- `hidden_timeline_event.T1` When a row is added without a created, the app sets its created to now.

Checked at COMMIT:
- `hidden_timeline_event.S1` No two rows have the same user_id and event_id.
- `across.S6` The event_id of each row of listenbrainz.hidden_timeline_event names an event in listenbrainz.user_timeline_event.

## listenbrainz.user_stat (stored)
One statistic of one user over one time range, as `stats_builder` last built it: the user, the kind of statistic, the range and its bounds, the data, and when it was built.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row; a serial number |
| `user_id` | bigint | app | the user; links to listenbrainz.user |
| `stat_type` | text | app | `artists`: the user's artists by listen count, top first, each with `artist_name`, `artist_mbid` (NULL when unmatched), `listen_count` and `albums`, the artist's release groups the user listened to by listen count, each with `release_group_name`, `release_group_mbid` and `listen_count`. `artist_map`: one entry per country, each with `country` (a code of listenbrainz.country), `artist_count` (how many different artists from that country), `listen_count` (how many listens of them) and `artists` (each with `artist_name`, `artist_mbid` and `listen_count`); a country without artists has no entry, and listens whose artists have no known country are not counted. `era_activity`: one entry per release year, by year, each with `year` and `listen_count`; listens whose release year is unknown are not counted. `genre_activity`: one entry per hour of the day and genre, each with `hour` (0–23, in the user's timezone_name in listenbrainz.user_setting, else UTC), `genre` and `listen_count` |
| `stat_range` | text | app | the time range: `this_week`, `this_month` and `this_year` (the current period so far), `week`, `month`, `quarter`, `half_yearly` and `year` (the last complete period), or `all_time` |
| `from_ts` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | the start of the range: the listens counted have a time not earlier than it |
| `to_ts` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | the end of the range: the listens counted have a time earlier than it |
| `data` | jsonb | app | the statistic, as stat_type says; `[]` when the user has no listens to count in the range |
| `last_updated` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when `stats_builder` built it; listens added or deleted after it are counted at the next build |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `user_stat.S1` No two rows have the same user_id, stat_type and stat_range.
- `user_stat.S2` stat_type is `artists`, `artist_map`, `era_activity` or `genre_activity`, and stat_range is one of the ranges its column names.

## listenbrainz.similar_user (stored)
One pair of users whose listening is similar, as `stats_builder` last found it: the user, the other user, and how similar they are.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row; a serial number |
| `user_id` | bigint | app | the user; links to listenbrainz.user |
| `other_user_id` | bigint | app | a user whose listening is similar to the user's; links to listenbrainz.user |
| `similarity` | double precision | app | how similar, from just above 0 to 1 (the most similar). A user with no row has nobody similar enough |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `similar_user.S1` user_id and other_user_id differ, no two rows have the same user_id and other_user_id, and similarity is greater than 0 and at most 1.

## listenbrainz.year_in_music (stored)
One user's Year in Music review of one year, kept as it was first published: the user, the year, the format it was made in, the review, and when it was published.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the review; a serial number |
| `user_id` | bigint | app | the user; links to listenbrainz.user |
| `year` | bigint | app | the year it reviews |
| `format_version` | bigint | app | the format of data, from 1; a newer format does not rewrite the reviews made in an older one, and a reader shows each review by its own format |
| `data` | jsonb | app | the review, laid out as its format_version says; format 1 holds `total_listen_count`, `top_artists`, `top_recordings`, `top_release_groups`, `listens_per_day`, `artist_map`, `most_listened_year` and `similar_users` |
| `published` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was published: the time of its insert. The row is never changed afterwards (`stats_builder`) |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `year_in_music.S1` No two rows have the same user_id and year.

## listenbrainz.country (stored)
One country of the world map: its code and its name. The rows are the countries ISO 3166-1 lists, which the app keeps.

| column | type | set by | what it holds |
|---|---|---|---|
| `code` | text (the state schema's text, key) | app | the ISO 3166-1 alpha-3 code (`DEU`); `listenbrainz.user_stat`'s artist_map and `listenbrainz.mb_artist.country` name countries by it, and a country that has no entry in a user's artist_map is missing from that user's map |
| `name` | text | app | the country's English short name |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S8` In the MusicBrainz catalogue copy, each recording_mbid of listenbrainz.mb_recording_artist names a recording in listenbrainz.mb_recording, and each artist_mbid of listenbrainz.mb_recording_artist names an artist in listenbrainz.mb_artist; each release_mbid of listenbrainz.mb_recording that is not NULL names a release in listenbrainz.mb_release; and each country of listenbrainz.mb_artist that is not NULL is a code in listenbrainz.country.

## listenbrainz.mb_recording (stored)
One MusicBrainz recording as the app keeps a copy of it: its MusicBrainz id, its name, its artist credit, its length, the year it was first released, its genres, and the release it was matched to. The rows are copies of MusicBrainz entries, which only the app writes: when a listen, pin, love/hate mark, recommendation rating, feed event or playlist track names a recording by recording_mbid, the app has that recording's entry (a recording_mbid that MusicBrainz does not know has none). `mbid_lookup` and `recording_details` read it, and a track's names that match no row are missing from MusicBrainz.

| column | type | set by | what it holds |
|---|---|---|---|
| `recording_mbid` | text (the state schema's text, key) | app | the MusicBrainz id of the recording, a UUID in text; the other tables name a recording by it (the recording_mbid of listenbrainz.listens, listenbrainz.playlist_recording, listenbrainz.recording_feedback, listenbrainz.recommendation_feedback and listenbrainz.pinned_recording, and the metadata `recording_mbid` of listenbrainz.user_timeline_event) |
| `name` | text | app | the recording's title |
| `artist_credit_name` | text | app | the artist credit as MusicBrainz writes it (the names of its artists with their join phrases, `A feat. B`); its artists, in order, are in listenbrainz.mb_recording_artist |
| `length_ms` | bigint | app | the recording's length in milliseconds; NULL when MusicBrainz does not know it |
| `first_release_year` | bigint | app | the year of the recording's earliest release; NULL when MusicBrainz does not know it |
| `genres` | jsonb | app | the recording's genres, a list of genre names (`["rock", "indie rock"]`); `[]` when it has none |
| `release_mbid` | text | app | the release the recording was matched to; links to listenbrainz.mb_release. NULL when it has none |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S8` In the MusicBrainz catalogue copy, each recording_mbid of listenbrainz.mb_recording_artist names a recording in listenbrainz.mb_recording, and each artist_mbid of listenbrainz.mb_recording_artist names an artist in listenbrainz.mb_artist; each release_mbid of listenbrainz.mb_recording that is not NULL names a release in listenbrainz.mb_release; and each country of listenbrainz.mb_artist that is not NULL is a code in listenbrainz.country.

## listenbrainz.mb_artist (stored)
One MusicBrainz artist as the app keeps a copy of it: its MusicBrainz id, its name and its country. The rows are copies of MusicBrainz entries, which only the app writes: the app has the entry of each artist of the recordings in listenbrainz.mb_recording.

| column | type | set by | what it holds |
|---|---|---|---|
| `artist_mbid` | text (the state schema's text, key) | app | the MusicBrainz id of the artist, a UUID in text |
| `name` | text | app | the artist's name |
| `country` | text | app | the artist's country, an ISO 3166-1 alpha-3 code of listenbrainz.country (`DEU`); NULL when MusicBrainz does not know it. `stats_builder` builds the artist_map statistics from it |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S8` In the MusicBrainz catalogue copy, each recording_mbid of listenbrainz.mb_recording_artist names a recording in listenbrainz.mb_recording, and each artist_mbid of listenbrainz.mb_recording_artist names an artist in listenbrainz.mb_artist; each release_mbid of listenbrainz.mb_recording that is not NULL names a release in listenbrainz.mb_release; and each country of listenbrainz.mb_artist that is not NULL is a code in listenbrainz.country.

## listenbrainz.mb_recording_artist (stored)
One artist of one recording in listenbrainz.mb_recording, in the order of the recording's artist credit: the recording, the place of the artist in the credit, and the artist. The rows are copies of MusicBrainz entries, which only the app writes.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row; a serial number |
| `recording_mbid` | text | app | the recording; links to listenbrainz.mb_recording |
| `position` | bigint | app | the place of the artist in the recording's artist credit, from 0 |
| `artist_mbid` | text | app | the artist; links to listenbrainz.mb_artist |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `mb_recording_artist.S1` No two rows have the same recording_mbid and position.
- `across.S8` In the MusicBrainz catalogue copy, each recording_mbid of listenbrainz.mb_recording_artist names a recording in listenbrainz.mb_recording, and each artist_mbid of listenbrainz.mb_recording_artist names an artist in listenbrainz.mb_artist; each release_mbid of listenbrainz.mb_recording that is not NULL names a release in listenbrainz.mb_release; and each country of listenbrainz.mb_artist that is not NULL is a code in listenbrainz.country.

## listenbrainz.mb_release (stored)
One MusicBrainz release as the app keeps a copy of it: its MusicBrainz id, its name, its release group's MusicBrainz id and name, and its year. The rows are copies of MusicBrainz entries, which only the app writes: the app has the entry of each release that a row of listenbrainz.mb_recording was matched to.

| column | type | set by | what it holds |
|---|---|---|---|
| `release_mbid` | text (the state schema's text, key) | app | the MusicBrainz id of the release, a UUID in text |
| `name` | text | app | the release's title |
| `release_group_mbid` | text | app | the MusicBrainz id of the release's release group, a UUID in text |
| `release_group_name` | text | app | the release group's title |
| `year` | bigint | app | the year the release came out; NULL when MusicBrainz does not know it |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S8` In the MusicBrainz catalogue copy, each recording_mbid of listenbrainz.mb_recording_artist names a recording in listenbrainz.mb_recording, and each artist_mbid of listenbrainz.mb_recording_artist names an artist in listenbrainz.mb_artist; each release_mbid of listenbrainz.mb_recording that is not NULL names a release in listenbrainz.mb_release; and each country of listenbrainz.mb_artist that is not NULL is a code in listenbrainz.country.

## listenbrainz.stats_run (stored)
One run of one of the app's periodic jobs, which `stats_builder` follows: the kind of job, when it is due, when it started and finished, and how it ended. The app's install adds one waiting run of each kind.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the run; a serial number |
| `kind` | text | app | `user_stats` (rebuilds listenbrainz.user_stat), `similar_users` (rebuilds listenbrainz.similar_user), `year_in_music` (adds listenbrainz.year_in_music reviews of the year before due_at) or `recommendation_playlists` (adds recommendation playlists to listenbrainz.playlist) |
| `due_at` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the run is to start |
| `started_at` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it started; NULL until then |
| `finished_at` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it ended; NULL until then |
| `status` | text | app | `waiting`, `running`, `done` or `failed`; `waiting` for a new run |
| `error` | text | app | why a failed run failed; NULL otherwise |

Writes you may make: none (you may only read this table).

What the app does with a write:
- `stats_run.T1` When the status of a run changes to `done` or `failed`, the app adds a waiting run of the same kind whose due_at is one period after this run's due_at: one day for `user_stats` and `similar_users`, seven days for `recommendation_playlists`, and the next 1 January at 00:00 UTC for `year_in_music`.

Checked at COMMIT:
- `stats_run.S1` kind is `user_stats`, `similar_users`, `year_in_music` or `recommendation_playlists`, and status is `waiting`, `running`, `done` or `failed`.
- `stats_run.S2` Each kind has exactly one run whose status is `waiting` or `running`.

## listenbrainz.user_data_import (stored)
One import of listening history from a file the user uploaded: the user, the service the file comes from, the file and its settings, and the import's status, progress and count of listens brought in.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the import; a serial number |
| `user_id` | bigint | app | the user whose history it imports; links to listenbrainz.user |
| `service` | text | user | where the file comes from: `spotify` (Spotify's extended streaming history), `listenbrainz` (a ListenBrainz export) or `applemusic` (Apple Music's play activity) |
| `file` | bytea | user, app | the uploaded file. `import_runner` clears it (NULL) when the import ends; deleting the import deletes it with the row |
| `file_name` | text | user | the name of the uploaded file |
| `from_date` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user | only listens at or after it are imported; NULL for no lower bound |
| `to_date` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user | only listens before it are imported; NULL for no upper bound |
| `timezone_name` | text | user | the IANA time zone in which the file's times without a zone are read; NULL means UTC |
| `status` | text | app | `waiting` (not started), `in_progress`, `completed` or `failed`; `waiting` for a new import (`user_data_import.T1`) |
| `progress` | bigint | app | how far along it is, in percent from 0 to 100; 0 for a new import (`user_data_import.T1`) |
| `progress_message` | text | app | what the import is doing, or why it failed; NULL for a new import (`user_data_import.T1`) |
| `listens_imported` | bigint | app | how many listens it has added to listenbrainz.listens so far; 0 for a new import (`user_data_import.T1`) |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was uploaded: the time of its insert (`user_data_import.T1`). Imports are listed newest first by it |
| `finished_at` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it completed or failed; NULL until then (`user_data_import.T1`) |

What the app does on every add and delete:
- When you add a row, the app sets `user_id` to you (me()); do not give it.

Writes you may make:
- `user_data_import.A2` The user adds imports, giving service, file, file_name, from_date, to_date and timezone_name; imports are not changed.
- `user_data_import.A3` The user deletes (cancels) the user's own imports whose status is `waiting`; the uploaded file goes with the row.

What the app does with a write:
- `user_data_import.T1` When an import is added, the app gives it its initial state: status `waiting`, progress 0, listens_imported 0, progress_message and finished_at NULL, and created now.

Checked at COMMIT:
- `user_data_import.S1` service is `spotify`, `listenbrainz` or `applemusic`; status is `waiting`, `in_progress`, `completed` or `failed`; progress is from 0 to 100; listens_imported is not negative.
- `user_data_import.S2` from_date is earlier than to_date when both are given, and timezone_name, when not NULL, is a time zone name that the IANA time zone database knows.
- `user_data_import.S3` An import whose status is `waiting` or `in_progress` has a file.