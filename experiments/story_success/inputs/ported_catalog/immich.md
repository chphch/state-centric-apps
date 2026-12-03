# How the assistant reads and changes immich
You read and change immich's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `immich.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone UTC, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A trigger that begins "At COMMIT" runs when you COMMIT, once for each unit your transaction changed, before the state constraints are checked: what it writes is not there yet in the middle of the transaction.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).

SQL functions you may call in a statement:
- `immich_sanitize_filename(text)`: returns the text with the characters the `sanitize-filename` package removes (control characters, `/ ? < > \: * | "`, reserved names such as `.` and `CON`, trailing dots and spaces) removed, cut to 255 bytes; `users.T3` calls it on a written storageLabel after the dots are removed.
- `immich_import_path_problem(path)`: returns NULL when path is a folder on the server that the server can read and that is not inside the media location, else the reason (`Cannot use media upload folder for external libraries`, `Not a directory`, `Path does not exist (ENOENT)`, `Lacking read permission for folder`, or the error text); it reads the server's file system and writes nothing. `run_library_jobs` calls it for each import path of a library that it refreshes, and skips the paths it does not accept; `libraries.A3` calls it on each path of the importPaths an admin's write gives, and refuses the write when it returns a reason.
- `immich_is_cron(text)`: returns true when the text is a cron expression the `cron` package accepts; `system_config.S4` calls it on `library.scan.cronExpression`.
- `immich_storage_template_problem(template)`: checks a storage template in place of the app's check. The app's check is `onValidateConfig`, which every `PUT /system-config` runs on the new settings: it compiles the template with Handlebars 4.7.8 in strict mode (`#compile`: `handlebar.compile(template, { knownHelpers: undefined, strict: true })`) and renders it once (`#render`) with exactly these values: `filename` is `IMG_123`, `ext` is `jpg`, `filetype` is `IMG`, `filetypefull` is `IMAGE`, `assetId` is `d587e44b-f8c0-4832-9ba3-43268bbf5d4e`, `album` is `album`, and each of the date tokens `y`, `yy`, `M`, `MM`, `MMM`, `MMMM`, `W`, `WW`, `d`, `dd`, `h`, `hh`, `H`, `HH`, `m`, `mm`, `s`, `ss` and `SSS` (`server/src/constants.ts`) is the current time in the server's time zone, the state spec's time zone (UTC), as Luxon formats it with that token (`#render` formats the date tokens in the server process's time zone, `Intl.DateTimeFormat().resolvedOptions().timeZone`, since the check's sample asset has no exifInfo; the original app runs with `TZ=UTC` for the twin test). Every value is a text, so the dates' zone changes no outcome. The app's check is all of Handlebars in strict mode. No JavaScript runs in the port's database, so the port cannot run Handlebars. Instead it checks the part of Handlebars that a storage template uses and refuses any other Handlebars syntax (following ANSWERS.md "`immich_storage_template_problem` checks the Handlebars a storage template uses"). A template is text with mustaches in it. A mustache opens with `{{` and closes with `}}` (or opens with `{{{` and closes with `}}}`). It may have `~` right inside either end and spaces around its words. A backslash right before `{{` makes that `{{` text. The port accepts these mustaches and no others: a comment (`{{! … }}`, or `{{!-- … --}}`, which may hold `}}`); a value, `{{name}}` or `{{{name}}}`, where name is one of the values above; and a block opened by `{{#if word}}` or `{{#unless word}}`. In a block, word is any one name of letters, digits and underscores (the app does not check a helper's argument). A block may hold `{{else}}` once, and before it any number of `{{else if word}}` and `{{else unless word}}`, and it is closed by the matching `{{/if}}` or `{{/unless}}`. Blocks nest, and each closes in the order it opened. Text and values may stand anywhere, inside blocks too. A template with other Handlebars syntax is refused by the port, while the app accepts those of them that Handlebars renders. Such syntax includes other helpers such as `each`, `with`, `lookup` or `log`, a block named by a value, `this` or `..`, a dotted path, literals, sub-expressions, hash arguments, partials and raw blocks. The function returns NULL when the template is made only of the parts above. Otherwise it returns a text that starts with `Invalid storage template: ` and says what is wrong (the app answers 400 with `Invalid storage template: ` and Handlebars' own error, whose wording the port need not repeat). It has no side effect and writes nothing; `system_config.S4` calls it on `storageTemplate.template`.
- `immich_encode_text(query)`: returns the CLIP text embedding of query as a pgvecto.rs `vector(512)`, from the machine-learning service at the setting `machineLearning.url` with the model `machineLearning.clip.modelName` (settings read from immich.system_config, a key without a row as its default), sent as `encodeText` sends it: a POST to `<url>/predict` of a multipart form with `modelName`, `modelType` `clip`, `options` `{"mode":"text"}` and `text` (the query), whose JSON answer is the embedding; it refuses with the app's message `Smart search is not enabled` when `machineLearning.enabled` or `machineLearning.clip.enabled` is false, and with the service's error when the request fails; it writes nothing. A smart search is a statement that orders the assets by `embedding <=> immich_encode_text(<query>)` of immich.smart_search, as that table's embedding column says.
- `immich_is_url(text, require_tld)`: returns true when the text is a URL as class-validator `IsUrl` sees it, with `require_tld` and underscores allowed when `require_tld` is false; `system_config.S1` and `system_config.S2` call it.

# The tables
## immich.users (stored)
One account: its email and name, whether it is an admin, its storage label, quota and quota usage, its status, and when it was deleted.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `name` | character varying | user | the display name; not empty when written by a user-side write; `''` is the column default |
| `avatarColor` | character varying | user | one of `primary`, `pink`, `red`, `yellow`, `blue`, `green`, `purple`, `orange`, `gray`, `amber`; NULL means none chosen, and the app then shows a colour picked from the sum of the email's code points |
| `isAdmin` | boolean | user | 1 for an admin; 0 for a new user; "an admin" in the Access sentences is a user whose isAdmin is 1, who may use the app's admin-only endpoints (`@Authenticated({ admin: true })` in `server/src/middleware/auth.guard.ts#AuthGuard`) |
| `email` | character varying | user | the login email, stored lowercased; unique among all users, deleted ones too |
| `storageLabel` | character varying | user | the folder name used for the user's files by the storage template; NULL when none; unique when set; written without dots and without characters not allowed in file names |
| `oauthId` | character varying | user, app | the OAuth subject the account is linked to; `''` when not linked |
| `profileImagePath` | character varying | user, app | path of the profile image file on the server, `<media location>/profile/<the user's id>/<a new uuid><the uploaded file's extension>` (e.g. `upload/profile/<id>/<uuid>.jpg`); the app sets it when the user uploads a profile image (uploading is Out of scope), and an admin's file-report fix also writes it (Out of scope); `''` when none; a user-side write only clears it (`users.A4`) |
| `shouldChangePassword` | boolean | user | 1 when the user must change the password at next login; 1 for a new user unless given |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the user was added |
| `deletedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when an admin deleted the user; NULL while the user is not deleted; the app sets it when the user is deleted, and a user-side write only empties it, an admin restoring a deleted user (`users.A6`) |
| `status` | character varying | user, app | `active`, `deleted` (deleted, waiting for the delete delay) or `removing` (deleted, removal queued now); `active` for a new user (the column's default, `server/src/entities/user.entity.ts#UserEntity`; an add does not give it) |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the row last changed |
| `memoriesEnabled` | boolean | user | 1 when the user sees "on this day" memories; 1 for a new user unless given |
| `quotaSizeInBytes` | bigint | user | the storage quota in bytes; NULL means no quota; a positive number when set |
| `quotaUsageInBytes` | bigint | app | bytes used by the user's files in upload libraries; 0 for a new user; an upload raises it by the file's size (uploading is Out of scope), `users.T7` recomputes it and `run_asset_deletion` lowers it |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `deletedAt` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `users.A2` An admin adds users, giving email, name, storageLabel, shouldChangePassword, memoriesEnabled and quotaSizeInBytes; the email is a valid email address (a top-level domain is not required) and no user that is not deleted has it; the name is not empty.
- `users.A3` A user changes the name, email, avatarColor, shouldChangePassword, memoriesEnabled and quotaSizeInBytes of the user's own row; an admin changes those columns of any user that is not deleted, and also storageLabel and isAdmin, where isAdmin is set to 1 only on the admin's own row. The name is not empty, the email is a valid email address that no other user that is not deleted has, and a storageLabel that is not empty is not the storage label of another user that is not deleted.
- `users.A4` A user changes the user's own oauthId only to `''` (unlinking OAuth), and the user's own profileImagePath only from a path to `''` (removing the profile image). The app's other writes of these columns take values that no write gives: linking OAuth stores the subject the OAuth provider returns, and uploading a profile image stores the path of the received file; both are Out of scope.
- `users.A5` An admin deletes users that are not admins.
- `users.A6` An admin restores a deleted user by setting deletedAt to empty (the app then sets status to `active`, `users.T6`). An admin changes a user's status from `deleted` to `removing` only in the transaction that deletes the user, that is only when the user's deletedAt is the time of the transaction (deleting with force: the user is removed now instead of after the delete delay). A user deleted in an earlier transaction stays `deleted`, because `DELETE /user/:id` finds only users that are not deleted.

What the app does with a write:
- `users.T1` When a user is added, the app adds an UPLOAD library named `Default Library` owned by the user to immich.libraries, with no import paths and no exclusion patterns.
- `users.T2` When an email is written, the app stores it lowercased.
- `users.T3` When a storageLabel that is not empty is written, the app stores `immich_sanitize_filename` of it with the dots removed; when a change writes an empty storageLabel, the app stores NULL.
- `users.T4` When a user's deletedAt goes from empty to a time, the app sets status to `deleted`. A delete with force then sets status to `removing` in the same transaction (`users.A6`). The app's `DELETE /user/:id` with force stores `removing` in its one update. The app also sets deletedAt of every album the user owns in immich.albums that is not deleted to the time of the deletion. The app stamps those albums with a statement of their own just before it stamps the user, so in the app the album times are a moment earlier than the user's deletedAt.
- `users.T5` When a deleted user's status changes from `deleted` to `removing`, the app adds a `user-deletion` job to immich.jobs with data `{"id": <the user>, "force": true}`.
- `users.T6` When a user's deletedAt goes from a time to empty, the app sets status to `active` and sets deletedAt of every album the user owns in immich.albums to empty.
- `users.T7` When quotaSizeInBytes changes to a number different from before, the app sets quotaUsageInBytes to the sum of fileSizeInByte in immich.exif of the user's assets in immich.assets, trashed ones too, whose library in immich.libraries is an UPLOAD library (0 when there are none).
- `users.T8` When profileImagePath changes from a path to `''`, the app adds a `delete-files` job to immich.jobs with data `{"files": [<the old path>]}`.
- `users.T9` When a row is added, or a write changes a value in it, the app stamps updatedAt (and createdAt when added); a write that leaves every value as it was (unlinking OAuth while oauthId is already `''`) stamps nothing, since the app saves only the columns whose values differ.

Checked at COMMIT:
- `users.S1` No two users have the same email.
- `users.S2` No two users have the same storageLabel when it is set.
- `users.S3` status is `active` when deletedAt is empty, and `deleted` or `removing` when deletedAt is a time.

## immich.api_keys (stored)
One API key of a user: its name and the hash of its secret.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `name` | character varying | user | the key's name; `API Key` when added without a name; not empty when written |
| `userId` | uuid | app | the user the key acts as; links to immich.users |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the key was added |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the row last changed |

What the app does on every add and delete:
- When you add a row, the app sets `userId` to you (me()); do not give it.

Writes you may make:
- `api_keys.A2` The user adds keys, changes the name of the user's own keys and deletes them; a written name is not empty.

What the app does with a write:
- `api_keys.T1` When a key is added, the app makes a new secret (32 random bytes in base64 with non-word characters removed) and stores its base64 SHA-256 in key, and stores `API Key` as the name when none is given.
- `api_keys.T2` When a row is added or changed, the app stamps updatedAt (and createdAt when added).

## immich.sessions (stored)
One login session of a user: the hash of its token, the device it came from, and when it was last used.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `userId` | uuid | app | the user; links to immich.users |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the user logged in |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the session was last used, stamped at most once an hour |
| `deviceType` | character varying | app | the browser or device type from the login request; `''` when unknown |
| `deviceOS` | character varying | app | the operating system from the login request; `''` when unknown |

Writes you may make:
- `sessions.A2` The user deletes the user's own sessions (logging those devices out).

## immich.libraries (stored)
One library that holds assets: its owner, whether it takes uploads or imports files from folders on the server, those folders and the patterns it skips, and when it was last scanned.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `name` | character varying | user | the library's name; `New External Library` or `New Upload Library` (by type) when added without one; not empty when written |
| `ownerId` | uuid | user | the user whose assets the library holds; links to immich.users |
| `type` | character varying | user | `UPLOAD` (assets uploaded by the owner) or `EXTERNAL` (files imported from importPaths) |
| `importPaths` | text[] | user | JSON array of folder paths on the server that an EXTERNAL library imports; unique, not empty strings, at most 128 |
| `exclusionPatterns` | text[] | user | JSON array of glob patterns skipped when importing; unique, not empty strings, at most 128 |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the library was added |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the row last changed |
| `deletedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when an admin deleted the library; the row stays until its assets are removed |
| `refreshedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the library was last scanned; NULL before the first scan |
| `isVisible` | boolean | user | 1 when shown; 1 unless given |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `deletedAt` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `libraries.A2` An admin adds libraries giving ownerId, type, name, isVisible, importPaths and exclusionPatterns; an UPLOAD library is added with no import paths and no exclusion patterns.
- `libraries.A3` An admin changes name, isVisible, importPaths and exclusionPatterns. Each path of the importPaths a write gives is checked before the change is stored: when `immich_import_path_problem` returns a reason for one of them, the whole change is refused with `Invalid import path: <reason>` (the reason of the first such path, in the array's order), and nothing of it is saved. This follows "A library change is checked before it is saved" in ANSWERS.md, the app with its fix: in the release, `update` saves the change first and only then checks each new path, so it answers 400 `Invalid import path: <reason>` with the change already saved, with no transaction around it.
- `libraries.A4` An admin deletes libraries, except an UPLOAD library that is the only UPLOAD library of its owner that is not deleted.

What the app does with a write:
- `libraries.T1` When a library is added without a name, the app names it `New External Library` when it is EXTERNAL and `New Upload Library` when it is UPLOAD.
- `libraries.T2` When a library's deletedAt goes from empty to a time, the app adds a `library-delete` job to immich.jobs with data `{"id": <the library>}`.
- `libraries.T3` When a row is added or changed, the app stamps updatedAt (and createdAt when added).

Checked at COMMIT:
- `libraries.S1` type is `UPLOAD` or `EXTERNAL`.
- `across.S2` An asset's owner in immich.assets is the owner of the asset's library in immich.libraries.

## immich.assets (stored)
One photo or video: its owner and library, its type, the paths of its original file and of the files the app made from it, its checksum, its dates, whether it is a favorite, archived, offline or hidden, its live-photo video, its stack, and when it was trashed.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `deviceAssetId` | character varying | app | the id the uploading device gave the file (for an imported file: its file name without spaces) |
| `ownerId` | uuid | app | the user who owns the asset; links to immich.users |
| `libraryId` | uuid | app | the library it is in; links to immich.libraries |
| `deviceId` | character varying | app | the uploading device's id; `Library Import` for imported files |
| `type` | character varying | app | `IMAGE`, `VIDEO`, `AUDIO` or `OTHER`, from the file extension |
| `originalPath` | character varying | app | path of the original file on the server |
| `previewPath` | character varying | app | path of the large preview image; NULL until made |
| `thumbnailPath` | character varying | app | path of the small thumbnail; `''` or NULL until made |
| `thumbhash` | bytea | app | the thumbhash placeholder; NULL until made |
| `encodedVideoPath` | character varying | app | path of the transcoded video; `''` or NULL when none |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the asset was added |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the row last changed; mobile apps sync on it |
| `deletedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when the asset was put in the trash; NULL when not trashed; the app sets it when the asset is deleted (put in the trash), and a user-side write only empties it, the owner restoring a trashed asset (`assets.A4`) |
| `fileCreatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the photo was taken (from the metadata, else from the file); the timeline sorts on it |
| `localDateTime` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | fileCreatedAt shifted by the photo's time-zone offset, written as if it were UTC; an upload stores the same time as fileCreatedAt, and only metadata extraction (Out of scope) shifts it by the offset it finds; day and month groupings use it |
| `fileModifiedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | the file's modification time |
| `isFavorite` | boolean | user | 1 when the owner marked the asset as a favorite; 0 for a new asset; every user who sees the asset sees it |
| `isArchived` | boolean | user | 1 when archived (hidden from the timeline); 0 for a new asset |
| `isExternal` | boolean | app | 1 for files imported from an EXTERNAL library |
| `isOffline` | boolean | app | 1 when the file of an EXTERNAL library asset is missing on disk (a library scan sets it); an upload stores the isOffline it gives, 0 unless given |
| `checksum` | bytea | app | SHA-1 of the uploaded file (for imported files: SHA-1 of `path:<originalPath>`); unique per owner and library |
| `duration` | character varying | app | the video's duration as `H:MM:SS.SSS`; NULL when none; an upload stores the text it gives as it is (e.g. `0:00:00.000000`; NULL when it gives none or `''`), until metadata extraction (Out of scope) rewrites it |
| `isVisible` | boolean | app | 0 for the hidden video half of a live photo, and for an uploaded asset whose upload gives isVisible false; 1 otherwise |
| `livePhotoVideoId` | uuid | app | the hidden video asset of this live photo; NULL when none; links to immich.assets |
| `originalFileName` | character varying | app | the file name the asset was uploaded or imported with |
| `sidecarPath` | character varying | app | path of the XMP sidecar file; NULL when none |
| `stackId` | uuid | user | the stack the asset is in; NULL when none; links to immich.asset_stack |

What the app does on every add and delete:
- Deleting a row keeps it: the app sets `deletedAt` to the time of the delete instead, and the DELETE counts the row.

Writes you may make:
- `assets.A2` The user changes isArchived and isFavorite of the assets the user owns, trashed ones too.
- `assets.A3` The user changes stackId of the assets the user owns to empty or to a stack of immich.asset_stack whose primary asset the user owns.
- `assets.A4` The user deletes the assets the user owns (putting them in the trash), and restores trashed assets the user owns by setting deletedAt to empty.

What the app does with a write:
- `assets.T1` When an asset's stackId changes from a stack to empty, the app stamps updatedAt of that stack's primary asset in immich.assets.
- `assets.T2` When a row is added or changed, the app stamps updatedAt (and createdAt when added).

Checked at COMMIT:
- `assets.S1` No two assets have the same owner, library and checksum.
- `assets.S2` type is `IMAGE`, `VIDEO`, `AUDIO` or `OTHER`.
- `across.S2` An asset's owner in immich.assets is the owner of the asset's library in immich.libraries.

## immich.exif (stored)
One asset's metadata: its description, image size, file size, dates and time zone, location and place names, camera and lens, and live-photo id.

| column | type | set by | what it holds |
|---|---|---|---|
| `assetId` | uuid | user | the asset; links to immich.assets |
| `description` | text | user, app | the caption; `''` when none |
| `exifImageWidth` | integer | app | width in pixels; NULL when unknown |
| `exifImageHeight` | integer | app | height in pixels; NULL when unknown |
| `fileSizeInByte` | bigint | app | size of the original file; counts toward the owner's quota usage |
| `orientation` | character varying | app | EXIF orientation code (`1`–`8`); NULL when unknown |
| `dateTimeOriginal` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when the photo was taken; NULL when unknown |
| `modifyDate` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | the EXIF modify date |
| `timeZone` | character varying | app | the photo's time zone; NULL when unknown |
| `latitude` | double precision | user, app | degrees, −90 to 90; NULL when unknown |
| `longitude` | double precision | user, app | degrees, −180 to 180; NULL when unknown |
| `projectionType` | character varying | app | `EQUIRECTANGULAR` for panoramas; NULL otherwise |
| `city` | character varying | app | city found by reverse geocoding; NULL when none |
| `livePhotoCID` | character varying | app | the Apple content id that pairs a photo with its live-photo video |
| `autoStackId` | character varying | app | the burst id the camera wrote |
| `state` | character varying | app | region found by reverse geocoding; `state` is a non-reserved SQL keyword |
| `country` | character varying | app | country found by reverse geocoding |
| `make` | character varying | app | camera make |
| `model` | character varying | app | camera model |
| `lensModel` | character varying | app | lens model |
| `fNumber` | double precision | app | aperture |
| `focalLength` | double precision | app | focal length in mm |
| `iso` | integer | app | ISO speed |
| `exposureTime` | character varying | app | exposure time as written in the file (e.g. `1/125`) |
| `profileDescription` | character varying | app | ICC profile name |
| `colorspace` | character varying | app | colour space |
| `bitsPerSample` | integer | app | bits per sample |
| `fps` | double precision | app | frames per second of a video |

Writes you may make:
- `exif.A2` The user adds and changes description, dateTimeOriginal, latitude and longitude of the rows of the assets the user owns (adding the row when the asset has none); a written dateTimeOriginal is a time; a write that changes latitude or longitude leaves both set, latitude from −90 to 90 and longitude from −180 to 180.

What the app does with a write:
- `exif.T1` When a user-side write sets description, dateTimeOriginal, latitude or longitude, the app adds a `sidecar-write` job to immich.jobs with data holding `id` (the asset) and the values written to those columns (`description`, `dateTimeOriginal` as ISO 8601 text, `latitude`, `longitude`), and stamps updatedAt of the asset in immich.assets.

## immich.smart_info (stored)
One asset's machine-learning tags and detected objects, and the full-text search vector of their words.

| column | type | set by | what it holds |
|---|---|---|---|
| `assetId` | uuid | app | the asset; links to immich.assets |
| `tags` | text[] | app | JSON array of tag words; NULL when none |
| `objects` | text[] | app | JSON array of detected object names; NULL when none |
| `smartInfoTextSearchableColumn` | tsvector | app | the English full-text search vector of the tags and objects. The database computes it on every write of the row, as in the app: it is a `GENERATED ALWAYS AS (…) STORED` column of the app's migration (`server/src/migrations/1700714140297-CreateSmartInfoTextSearchIndex.ts`), computed as `TO_TSVECTOR('english', f_concat_ws(' ', COALESCE(tags, array[]::text[]) \|\| COALESCE(objects, array[]::text[])))`, the tags followed by the objects joined with spaces (a NULL array counts as empty), and no statement may set it. It is a PostgreSQL `tsvector` and reads in its text form: the words without English stop words, each stemmed and listed once in sorted order with the positions where it occurs (e.g. `'cat':1 'dog':2,3`); never NULL: `''` when both are NULL or hold no such words; no code of 1.105.1 reads it |

Writes you may make: none (you may only read this table).

## immich.smart_search (stored)
One asset's CLIP embedding, by which smart search ranks the assets.

| column | type | set by | what it holds |
|---|---|---|---|
| `assetId` | uuid | app | the asset; links to immich.assets; an asset without a row here is not found by smart search |
| `embedding` | vector(512) | app | the CLIP vector of the asset's preview, a pgvecto.rs `vector(512)` in the database, the form `immich_encode_text` returns. Smart search (`POST /api/search/smart`) ranks assets by `embedding <=> immich_encode_text(<the query>)` (pgvecto.rs's cosine distance, smallest first), 100 per page (the request may ask 1 to 1000 per page; pages count from 1). It searches the assets that have a row here and whose owner in immich.assets is the user or a partner whose share with the user in immich.partners has inTimeline 1 (`getUserIdsToSearch`); not archived unless the request gives isArchived (then only those with that isArchived) or withArchived; not trashed unless it gives withDeleted or a trashedAfter or trashedBefore bound. The optional filters (`searchAssetBuilder`): createdAt, updatedAt, deletedAt and fileCreatedAt from and to given times (createdAfter/Before, updatedAfter/Before, trashedAfter/Before, takenAfter/Before, bounds included); city, state, country, make, model and lensModel equal to given text in immich.exif; libraryId, deviceId, type, isFavorite, isOffline and isVisible equal to given values; isEncoded (encodedVideoPath set) and isMotion (livePhotoVideoId set) when given true; isNotInAlbum (in no album of immich.albums_assets_assets, and isVisible 1); personIds (the asset has faces in immich.asset_faces of every one of those people) |

Writes you may make: none (you may only read this table).

## immich.asset_job_status (stored)
When the app last detected faces in an asset and extracted its metadata.

| column | type | set by | what it holds |
|---|---|---|---|
| `assetId` | uuid | app | the asset; links to immich.assets |
| `facesRecognizedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when face detection ran; NULL before |
| `metadataExtractedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when metadata extraction ran; NULL before |

Writes you may make: none (you may only read this table).

## immich.asset_stack (stored)
One stack of assets shown as one, and which asset is shown on top.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid; assets join the stack through their stackId in immich.assets |
| `primaryAssetId` | uuid | user | the asset shown on top of the stack; links to immich.assets |

Writes you may make:
- `asset_stack.A2` The user adds stacks whose primary asset the user owns.
- `asset_stack.A3` The user changes primaryAssetId of a stack that holds an asset the user can see in immich.assets, to an asset the user owns. A held asset is one whose stackId is the stack, any member of the stack, not only its primary asset. A primary asset whose stackId is empty does not count.

What the app does with a write:
- `asset_stack.T1` When primaryAssetId changes, the app stamps updatedAt in immich.assets of the old and the new primary asset and of every asset in the stack.
- `asset_stack.T2` At COMMIT, once for each stack whose rows in immich.asset_stack or immich.assets (through stackId) changed, when fewer than two assets in immich.assets are in the stack, the app deletes the stack, and the asset left in it gets an empty stackId.

Checked at COMMIT:
- `asset_stack.S1` No two stacks have the same primary asset.

## immich.asset_faces (stored)
One face the app detected on an asset: where it is, the size of the image it was found in, and the person it belongs to.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `assetId` | uuid | app | the asset; links to immich.assets |
| `personId` | uuid | user, app | the person; NULL when not recognised; links to immich.person |
| `imageWidth` | integer | app | width of the image the box is measured in |
| `imageHeight` | integer | app | height of the image the box is measured in |
| `boundingBoxX1` | integer | app | left edge in pixels |
| `boundingBoxY1` | integer | app | top edge in pixels |
| `boundingBoxX2` | integer | app | right edge in pixels |
| `boundingBoxY2` | integer | app | bottom edge in pixels |

Writes you may make:
- `asset_faces.A2` The user changes personId of faces on the assets the user owns to a person of immich.person that the user owns.

What the app does with a write:
- `asset_faces.T1` When a user-side write changes a face's personId, the app, for the new person when its faceAssetId in immich.person is empty and for the old person when its faceAssetId was this face, sets that person's faceAssetId to the person's face with the lowest id (the app takes whichever face the database returns first; unchanged when the person has none left) and adds a `generate-person-thumbnail` job to immich.jobs with data `{"id": <the person>}`.

## immich.person (stored)
One person recognised in a user's photos: the name and birth date the user gave, whether it is hidden, the face shown for it, and its thumbnail.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the person was added |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the row last changed |
| `ownerId` | uuid | app | the user whose photos the person is in; links to immich.users |
| `name` | character varying | user | the name; `''` when unnamed |
| `birthDate` | date (the state schema's time (ISO 8601 text in local time; day)) | user | the birth date; NULL when unknown |
| `thumbnailPath` | character varying | app | path of the face crop image; `''` until made; people without one are not listed |
| `faceAssetId` | uuid | user, app | the face (in immich.asset_faces) the thumbnail is cropped from; NULL when none |
| `isHidden` | boolean | user | 1 when hidden from the people list; 0 unless given |

What the app does on every add and delete:
- When you add a row, the app sets `ownerId` to you (me()); do not give it.

Writes you may make:
- `person.A2` The user adds people with name, birthDate and isHidden, and changes name, birthDate, isHidden and faceAssetId of the user's own people; faceAssetId is set only to a face of immich.asset_faces that belongs to that person and is on an asset the user can see.
- `person.A3` The user deletes the user's own people that no face of immich.asset_faces belongs to; such people are also what the app's own clean-up (`person-cleanup` in `run_cleanup_jobs`) removes. Merging people into a kept person, as `POST /person/:id/merge` does it, is made of user-side writes, taken for each merged person in the order given: when the kept person's name is `''` and the merged person's is not, the kept person is given the merged person's name, and when the kept person's birthDate is NULL and the merged person's is not, the merged person's birthDate (both under `person.A2`); the merged person's faces are moved to the kept person; then the merged person is deleted. So the kept person ends with its own name and birthDate when it had them, else the first among the merged people that has one, and keeps its own isHidden.

What the app does with a write:
- `person.T1` When a user-side write sets faceAssetId, the app adds a `generate-person-thumbnail` job to immich.jobs with data `{"id": <the person>}`.
- `person.T2` When a person is deleted, the app removes the person's thumbnail file (thumbnailPath) from the server's disk. The app's `delete` removes the file itself, before it deletes the row. In the port the trigger cannot touch the disk, so it adds a `delete-files` job to immich.jobs with data `{"files": [<its thumbnailPath>]}`, and `run_delete_files` removes the file after COMMIT. In the app, a missing file is ignored, and any other error removing the file stops the delete. In the port, a file that cannot be removed does not stop the delete.
- `person.T3` When a row is added or changed, the app stamps updatedAt (and createdAt when added).

Checked at COMMIT:
- `person.S1` birthDate is not after today.

## immich.albums (stored)
One album: its owner, name and description, the asset shown as its cover, whether likes and comments are on, and the order its assets are shown in.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `ownerId` | uuid | app | the user who owns the album; links to immich.users |
| `albumName` | character varying | user | the album's name; `''` is allowed |
| `description` | text | user | the description; `''` when none |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the album was added; albums are listed newest first |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the album or its list of assets last changed |
| `deletedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | set while the album's owner is deleted; such albums are not shown |
| `albumThumbnailAssetId` | uuid | user, app | the asset shown as the cover; NULL when the album has no assets; links to immich.assets. The app repairs a cover that is empty while the album has assets, or that is not an asset of the album, when the album's rows change (`albums.T2`); the app also repairs covers when albums are read (`GET /album`, `GET /album/:id`), but reads in the port do not write, so an album whose cover is already broken stays so until its rows change |
| `isActivityEnabled` | boolean | user | 1 when members may like and comment; 1 for a new album |
| `order` | character varying | user | `desc` (newest first, the default) or `asc`; `order` is a reserved SQL word |

What the app does on every add and delete:
- When you add a row, the app sets `ownerId` to you (me()); do not give it.

Writes you may make:
- `albums.A2` The user adds albums with albumName and description.
- `albums.A3` The user changes albumName, description, albumThumbnailAssetId, isActivityEnabled and order of the albums the user owns, and deletes them; albumThumbnailAssetId is set only to an asset of that album in immich.albums_assets_assets.

What the app does with a write:
- `albums.T1` When an album is deleted, the app adds a row to immich.audit with entityType `ALBUM`, the album's id, action `DELETE` and the album's owner; its rows in immich.albums_shared_users_users, immich.albums_assets_assets, immich.activity and immich.shared_links go with it.
- `albums.T2` At COMMIT, once for each album whose rows in immich.albums or immich.albums_assets_assets changed, when its albumThumbnailAssetId is empty while the album has assets, or is an asset not in the album, the app sets it to the album's asset in immich.albums_assets_assets that is not trashed with the latest fileCreatedAt in immich.assets, or to empty when there is none.
- `albums.T3` When a row is added or changed, the app stamps updatedAt (and createdAt when added).

Checked at COMMIT:
- `albums.S1` order is `asc` or `desc`.
- `across.S1` An album's albumThumbnailAssetId in immich.albums is empty or an asset of that album in immich.albums_assets_assets.

## immich.albums_shared_users_users (stored)
One user an album is shared with, and whether that user may add and remove assets.

| column | type | set by | what it holds |
|---|---|---|---|
| `albumsId` | uuid | user | the album; links to immich.albums |
| `usersId` | uuid | user | the user it is shared with; links to immich.users |
| `role` | character varying | user | `editor` (may add and remove assets) or `viewer`; `editor` unless given |

Writes you may make:
- `albums_shared_users_users.A2` The owner of an album adds rows for users of immich.users that are not deleted and are not the album's owner, changes their role, and deletes them; a user deletes the user's own row (leaving the album).

Checked at COMMIT:
- `albums_shared_users_users.S1` role is `editor` or `viewer`.

## immich.albums_assets_assets (stored)
One asset in one album.

| column | type | set by | what it holds |
|---|---|---|---|
| `albumsId` | uuid | user | the album; links to immich.albums |
| `assetsId` | uuid | user | the asset; links to immich.assets |

Writes you may make:
- `albums_assets_assets.A2` The owner of an album, and a user it is shared with as `editor` in immich.albums_shared_users_users, add rows of that album for assets that the user owns, trashed ones too, or that are not trashed and belong to a user who shares with the user in immich.partners. The owner of an album deletes any of its rows; an editor of the album who is not its owner deletes the rows of that album whose asset the user owns, trashed ones too, or is not trashed and belongs to a user who shares with the user in immich.partners. Deleting follows answer 7 of ANSWERS.md, the app with its fix: in the release, the per-asset check of `ALBUM_REMOVE_ASSET` passes the asset ids to `album.checkOwnerAccess`, which looks them up as album ids, so it never passes for an asset and only the `ASSET_SHARE` check (owned or partner assets) lets a row go.

What the app does with a write:
- `albums_assets_assets.T1` When rows are added to an album, the app stamps the album's updatedAt in immich.albums and, when its albumThumbnailAssetId is empty, sets it to the asset of the first added row.
- `albums_assets_assets.T2` When rows are deleted from an album by a user-side write, the app stamps the album's updatedAt in immich.albums.

Checked at COMMIT:
- `across.S1` An album's albumThumbnailAssetId in immich.albums is empty or an asset of that album in immich.albums_assets_assets.

## immich.activity (stored)
One like or comment by a user in an album, on the album itself or on one of its assets.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was added; activity is listed oldest first |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the row last changed |
| `albumId` | uuid | user | the album; links to immich.albums |
| `userId` | uuid | app | the user who liked or commented; links to immich.users |
| `assetId` | uuid | user | the asset liked or commented on; NULL for the album itself; links to immich.assets |
| `comment` | text | user | the comment's text; NULL for a like |
| `isLiked` | boolean | user | 1 for a like, 0 for a comment |

What the app does on every add and delete:
- When you add a row, the app sets `userId` to you (me()); do not give it.

Writes you may make:
- `activity.A2` The user adds likes and comments in albums whose isActivityEnabled is 1 and that the user owns or that immich.albums_shared_users_users shares with the user in either role; a comment's text is not empty.
- `activity.A3` The user deletes the user's own activity and any activity in the albums the user owns.

What the app does with a write:
- `activity.T1` When a like is added and the same user already has a like in the same album on the same asset (or on the album itself when assetId is empty), on no asset or on an asset that is not trashed, the app keeps the existing like and does not add the new row.
- `activity.T2` When a row is added or changed, the app stamps updatedAt (and createdAt when added).

Checked at COMMIT:
- `activity.S1` A row is either a like (isLiked 1, comment NULL) or a comment (isLiked 0, comment not NULL).
- `activity.S2` No user has two likes in the same album on the same asset.

## immich.partners (stored)
One partner share: a user who shares all of their photos with another user, and whether the other user shows them in their timeline.

| column | type | set by | what it holds |
|---|---|---|---|
| `sharedById` | uuid | app | the user who shares; links to immich.users |
| `sharedWithId` | uuid | user | the user shared with; links to immich.users |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the share was added |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the row last changed |
| `inTimeline` | boolean | user | 1 when the shared-with user shows the partner's photos in their timeline and memories; 0 for a new share |

What the app does on every add and delete:
- When you add a row, the app sets `sharedById` to you (me()); do not give it.

Writes you may make:
- `partners.A2` The user adds shares with any user and deletes the shares the user gives.
- `partners.A3` The user changes inTimeline of the shares the user receives.

What the app does with a write:
- `partners.T1` When a row is added or changed, the app stamps updatedAt (and createdAt when added).

## immich.shared_links (stored)
One public link a user made to an album or to chosen assets: its key, password and expiry, and whether visitors may upload, download and see metadata.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `description` | character varying | user | shown to visitors; NULL when none (an empty description given on add is stored as NULL) |
| `password` | character varying | user | the password visitors must give; NULL when none |
| `userId` | uuid | app | the user who made the link; links to immich.users |
| `key` | bytea | app | 50 random bytes; the link's URL carries them in base64url |
| `type` | character varying | user | `ALBUM` (the link shows an album) or `INDIVIDUAL` (it shows the assets in immich.shared_link__asset) |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the link was made |
| `expiresAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user | after this the link no longer opens; NULL means never |
| `allowUpload` | boolean | user | 1 when visitors may add assets; 1 for a new link unless given (`shared_links.T1`; the database's own column default, false, does not apply) |
| `allowDownload` | boolean | user | 1 when visitors may download originals; 1 for a new link unless given |
| `showExif` | boolean | user | 1 when visitors see metadata; 1 for a new link unless given |
| `albumId` | uuid | user | the album of an ALBUM link; NULL when none; links to immich.albums |

What the app does on every add and delete:
- When you add a row, the app sets `userId` to you (me()); do not give it.

Writes you may make:
- `shared_links.A2` The user adds links giving type, albumId, description, password, expiresAt, allowUpload, allowDownload and showExif; an ALBUM link has an albumId of an album the user owns.
- `shared_links.A3` The user changes description, password, expiresAt, allowUpload, allowDownload and showExif of the user's own links, and deletes them.

What the app does with a write:
- `shared_links.T1` When a link is added, the app fills key with 50 new random bytes and stamps createdAt, stores an empty description as NULL, and stores allowUpload 1 when the write does not give it (`dto.allowUpload ?? true`).

Checked at COMMIT:
- `shared_links.S1` type is `ALBUM` or `INDIVIDUAL`.
- `shared_links.S2` No two links have the same key.

## immich.shared_link__asset (stored)
One asset shown by an INDIVIDUAL shared link.

| column | type | set by | what it holds |
|---|---|---|---|
| `assetsId` | uuid | user | the asset; links to immich.assets |
| `sharedLinksId` | uuid | user | the link; links to immich.shared_links |

Writes you may make:
- `shared_link__asset.A2` The user adds rows to the user's own INDIVIDUAL links for assets the user owns, trashed ones too, or that are not trashed and belong to a user who shares with the user in immich.partners, and deletes rows of the user's own INDIVIDUAL links.

## immich.tags (stored)
One tag of a user: its name and kind.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `type` | character varying | user | `CUSTOM` (made by the user), `OBJECT` or `FACE` |
| `name` | character varying | user | the tag's name; unique per user |
| `userId` | uuid | app | the user who owns the tag; links to immich.users |
| `renameTagId` | uuid | app | not used by 1.105.1; NULL |

What the app does on every add and delete:
- When you add a row, the app sets `userId` to you (me()); do not give it.

Writes you may make:
- `tags.A2` The user adds tags with name and type, changes the name of the user's own tags, and deletes them; a name given on add is not empty.

What the app does with a write:
- `tags.T1` When a tag is deleted, its rows in immich.tag_asset go with it.

Checked at COMMIT:
- `tags.S1` type is `CUSTOM`, `OBJECT` or `FACE`.
- `tags.S2` No user has two tags with the same name.

## immich.tag_asset (stored)
One tag on one asset.

| column | type | set by | what it holds |
|---|---|---|---|
| `assetsId` | uuid | user | the asset; links to immich.assets |
| `tagsId` | uuid | user | the tag; links to immich.tags |

Writes you may make:
- `tag_asset.A2` The user adds and deletes rows joining the user's own tags to the assets the user owns that are not trashed.

## immich.memories (stored)
One "on this day" memory of a user: the year it recalls, its date, and whether the user saved and saw it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the memory was added |
| `updatedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the memory or its assets last changed |
| `deletedAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | not set by 1.105.1; memories with it set are not shown |
| `ownerId` | uuid | app | the user; links to immich.users |
| `type` | character varying | user | `on_this_day` |
| `data` | jsonb | user | for `on_this_day`: `{"year": <a positive integer, a JSON number>}`; the app keeps only `year` of a new memory's data: other keys a write gives are dropped, not refused (`memories.T2`) |
| `isSaved` | boolean | user | 1 when the user saved it; 0 unless given |
| `memoryAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user | the memory's date; memories are listed latest first |
| `seenAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | user | when the user last viewed it; NULL when never |

What the app does on every add and delete:
- When you add a row, the app sets `ownerId` to you (me()); do not give it.

Writes you may make:
- `memories.A2` The user adds memories giving type, data, memoryAt, isSaved and seenAt, changes isSaved, memoryAt and seenAt of the user's own memories, and deletes them; memoryAt is a time.

What the app does with a write:
- `memories.T1` When a row is added or changed, the app stamps updatedAt (and createdAt when added).
- `memories.T2` When a memory is added, the app keeps only the `year` key of its data and drops every other key the write gives.
- `memories.T3` When a memory is deleted, its rows in immich.memories_assets_assets go with it.

Checked at COMMIT:
- `memories.S1` type is `on_this_day` and data holds `year`, a positive integer.

## immich.memories_assets_assets (stored)
One asset in one memory.

| column | type | set by | what it holds |
|---|---|---|---|
| `memoriesId` | uuid | user | the memory; links to immich.memories |
| `assetsId` | uuid | user | the asset; links to immich.assets |

Writes you may make:
- `memories_assets_assets.A2` The user adds and deletes rows of the user's own memories for assets the user owns, trashed ones too, or that are not trashed and belong to a user who shares with the user in immich.partners.

What the app does with a write:
- `memories_assets_assets.T1` When rows of a memory are added or deleted by a user-side write, the app stamps the memory's updatedAt in immich.memories.

## immich.audit (stored)
One record that an asset or an album was removed for good, kept so that mobile apps can drop it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | a new increasing number |
| `entityType` | character varying | app | `ASSET` or `ALBUM` |
| `entityId` | uuid | app | the removed asset or album |
| `action` | character varying | app | `DELETE` |
| `ownerId` | uuid | app | the user who owned it |
| `createdAt` | timestamp with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was removed; rows older than 100 days are removed by the `clean-old-audit-logs` job (nightly in the app; in the port, when an admin adds it) |

Writes you may make: none (you may only read this table).

## immich.move_history (stored)
One file move the app has started (storage template or folder migration), with the old and the new path, kept until the move is done.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | uuid | app | a new uuid |
| `entityId` | character varying | app | the asset, person or user whose file moves |
| `pathType` | character varying | app | which file: `original`, `preview`, `thumbnail`, `encoded_video`, `sidecar`, `face` or `profile` |
| `oldPath` | character varying | app | the path before the move |
| `newPath` | character varying | app | the path after the move; unique |

Writes you may make: none (you may only read this table).

## immich.system_config (stored)
One server setting an admin changed from its default: the setting's dot-separated name and its value as JSON text. A setting with no row has its default.

| column | type | set by | what it holds |
|---|---|---|---|
| `key` | character varying | user | the setting's name (a Keys row below) |
| `value` | character varying | user | the value as JSON text (a JSON string keeps its quotes) |

Writes you may make:
- `system_config.A2` An admin adds, changes and deletes rows; key is one of the Keys and value has that key's value form.

What the app does with a write:
- `system_config.T1` When a row is added or changed to a value that is JSON `null`, `""`, or equal to the key's default, the app deletes the row.

Checked at COMMIT:
- `system_config.S1` When `oauth.enabled` is true, `oauth.clientId`, `oauth.clientSecret` and `oauth.issuerUrl` are not empty; when `oauth.mobileOverrideEnabled` is true, `oauth.mobileRedirectUri` is a URL (`immich_is_url(value, true)`).
- `system_config.S2` When `machineLearning.enabled` is true, `machineLearning.url` is a URL with or without a top-level domain (`immich_is_url(value, false)`).
- `system_config.S3` When `notifications.smtp.enabled` is true, `notifications.smtp.from` and `notifications.smtp.transport.host` are not empty.
- `system_config.S4` `library.scan.cronExpression` is a cron expression (`immich_is_cron`), and `storageTemplate.template` is a template `immich_storage_template_problem` accepts (returns NULL).

Keys (one row per key):

| key | value form | default | what it does |
|---|---|---|---|
| `ffmpeg.crf` | integer 0–51 | `23` | quality factor of transcoded video |
| `ffmpeg.threads` | integer ≥ 0 | `0` | ffmpeg threads; 0 lets ffmpeg choose |
| `ffmpeg.preset` | string | `"ultrafast"` | encoder preset |
| `ffmpeg.targetVideoCodec` | one of `"h264"`, `"hevc"`, `"vp9"`, `"av1"` | `"h264"` | codec videos are transcoded to; always counted as accepted |
| `ffmpeg.acceptedVideoCodecs` | JSON array of the video codecs above | `["h264"]` | video codecs not transcoded under the `required`/`optimal` policies |
| `ffmpeg.targetAudioCodec` | one of `"mp3"`, `"aac"`, `"libopus"` | `"aac"` | codec audio is transcoded to; always counted as accepted |
| `ffmpeg.acceptedAudioCodecs` | JSON array of the audio codecs above | `["aac","mp3","libopus"]` | audio codecs kept as they are |
| `ffmpeg.targetResolution` | string (a height such as `"720"`, or `"original"`) | `"720"` | resolution of transcoded video |
| `ffmpeg.maxBitrate` | string (`"0"` or a bitrate such as `"5M"`) | `"0"` | bitrate cap; `"0"` means none |
| `ffmpeg.bframes` | integer −1–16 | `-1` | B-frames; −1 lets the encoder choose |
| `ffmpeg.refs` | integer 0–6 | `0` | reference frames; 0 lets the encoder choose |
| `ffmpeg.gopSize` | integer ≥ 0 | `0` | GOP size; 0 lets the encoder choose |
| `ffmpeg.npl` | integer ≥ 0 | `0` | nominal peak luminance for tone mapping; 0 for automatic |
| `ffmpeg.temporalAQ` | boolean | `false` | temporal adaptive quantization (NVENC) |
| `ffmpeg.cqMode` | one of `"auto"`, `"cqp"`, `"icq"` | `"auto"` | constant-quality mode for hardware encoders |
| `ffmpeg.twoPass` | boolean | `false` | two-pass encoding |
| `ffmpeg.preferredHwDevice` | string | `"auto"` | hardware device used for acceleration |
| `ffmpeg.transcode` | one of `"all"`, `"optimal"`, `"bitrate"`, `"required"`, `"disabled"` | `"required"` | which videos are transcoded |
| `ffmpeg.accel` | one of `"nvenc"`, `"qsv"`, `"vaapi"`, `"rkmpp"`, `"disabled"` | `"disabled"` | hardware acceleration |
| `ffmpeg.tonemap` | one of `"hable"`, `"mobius"`, `"reinhard"`, `"disabled"` | `"hable"` | HDR tone mapping |
| `job.thumbnailGeneration.concurrency` | positive integer | `5` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.metadataExtraction.concurrency` | positive integer | `5` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.videoConversion.concurrency` | positive integer | `1` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.faceDetection.concurrency` | positive integer | `2` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.smartSearch.concurrency` | positive integer | `2` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.backgroundTask.concurrency` | positive integer | `5` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.search.concurrency` | positive integer | `5` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.sidecar.concurrency` | positive integer | `5` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.library.concurrency` | positive integer | `5` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `job.migration.concurrency` | positive integer | `5` | jobs of that queue the app runs at once; the port does not apply it (Out of scope) |
| `library.scan.enabled` | boolean | `true` | the app scans external libraries on the cron schedule; the port has no timer (Out of scope): an admin adds a `library-queue-all-refresh` job instead |
| `library.scan.cronExpression` | string, a cron expression | `"0 0 * * *"` | when the app scans external libraries; the port has no timer (Out of scope) |
| `library.watch.enabled` | boolean | `false` | the app watches import folders for changes; the port does not watch them (Out of scope) |
| `logging.enabled` | boolean | `true` | server logging on |
| `logging.level` | one of `"verbose"`, `"debug"`, `"log"`, `"warn"`, `"error"`, `"fatal"` | `"log"` | the app's log level; changes no row, and the port does not apply it (Out of scope) |
| `machineLearning.enabled` | boolean | ``true` (`false` when the server runs with `IMMICH_MACHINE_LEARNING_ENABLED=false`)` | machine learning on; while false, `immich_encode_text` refuses (no smart search) |
| `machineLearning.url` | string, a URL | ``"http://immich-machine-learning:3003"` (or the server's `IMMICH_MACHINE_LEARNING_URL`)` | the machine-learning server; `immich_encode_text` asks it |
| `machineLearning.clip.enabled` | boolean | `true` | smart search embeddings are made; while false, `immich_encode_text` refuses (no smart search) |
| `machineLearning.clip.modelName` | string, not empty | `"ViT-B-32__openai"` | CLIP model, which `immich_encode_text` asks for; in the app, changing it rebuilds the search index, emptying immich.smart_search when the new model's embedding has another size; the port does not (Out of scope) |
| `machineLearning.facialRecognition.enabled` | boolean | `true` | faces are detected and recognised |
| `machineLearning.facialRecognition.modelName` | string, not empty | `"buffalo_l"` | face model |
| `machineLearning.facialRecognition.minScore` | number 0–1 | `0.7` | lowest detection score kept |
| `machineLearning.facialRecognition.maxDistance` | number 0–2 | `0.5` | largest distance between faces of one person |
| `machineLearning.facialRecognition.minFaces` | number ≥ 1 | `3` | faces needed before a new person is made; people with fewer faces and no name are not listed |
| `map.enabled` | boolean | `true` | map view on |
| `map.lightStyle` | string (a URL or `""`) | `""` | light map style; `""` uses the bundled style |
| `map.darkStyle` | string (a URL or `""`) | `""` | dark map style; `""` uses the bundled style |
| `notifications.smtp.enabled` | boolean | `false` | email sending on |
| `notifications.smtp.from` | string | `""` | sender address |
| `notifications.smtp.replyTo` | string | `""` | reply-to address; `""` uses the sender |
| `notifications.smtp.transport.ignoreCert` | boolean | `false` | accept any TLS certificate |
| `notifications.smtp.transport.host` | string | `""` | SMTP host |
| `notifications.smtp.transport.port` | number 0–65535 | `587` | SMTP port |
| `notifications.smtp.transport.username` | string | `""` | SMTP user |
| `notifications.smtp.transport.password` | string | `""` | SMTP password |
| `reverseGeocoding.enabled` | boolean | `true` | place names are found for GPS positions |
| `newVersionCheck.enabled` | boolean | `true` | the server checks GitHub for new releases |
| `oauth.autoLaunch` | boolean | `false` | the login page goes straight to OAuth |
| `oauth.autoRegister` | boolean | `true` | unknown OAuth users get an account |
| `oauth.buttonText` | string | `"Login with OAuth"` | label of the OAuth button |
| `oauth.clientId` | string | `""` | OAuth client id |
| `oauth.clientSecret` | string | `""` | OAuth client secret |
| `oauth.defaultStorageQuota` | number ≥ 0 | `0` | quota in GiB for users registered by OAuth; 0 means none |
| `oauth.enabled` | boolean | `false` | OAuth login on |
| `oauth.issuerUrl` | string | `""` | OAuth issuer |
| `oauth.mobileOverrideEnabled` | boolean | `false` | use mobileRedirectUri for the mobile app |
| `oauth.mobileRedirectUri` | string | `""` | redirect URI for the mobile app |
| `oauth.scope` | string | `"openid email profile"` | OAuth scopes |
| `oauth.signingAlgorithm` | string, not empty | `"RS256"` | expected ID-token signing algorithm |
| `oauth.storageLabelClaim` | string | `"preferred_username"` | claim used as storage label for new OAuth users |
| `oauth.storageQuotaClaim` | string | `"immich_quota"` | claim used as quota (GiB) for new OAuth users |
| `passwordLogin.enabled` | boolean | `true` | email and password login on |
| `server.externalDomain` | string | `""` | public address used in shared links and emails |
| `server.loginPageMessage` | string | `""` | message on the login page |
| `storageTemplate.enabled` | boolean | `false` | files are moved to template paths |
| `storageTemplate.hashVerificationEnabled` | boolean | `true` | moved files are checked by checksum |
| `storageTemplate.template` | string, not empty, a template `immich_storage_template_problem` accepts (`system_config.S4`) | `"{{y}}/{{y}}-{{MM}}-{{dd}}/{{filename}}"` | path template of original files |
| `image.thumbnailFormat` | one of `"jpeg"`, `"webp"` | `"webp"` | thumbnail format |
| `image.thumbnailSize` | integer ≥ 1 | `250` | thumbnail size in pixels |
| `image.previewFormat` | one of `"jpeg"`, `"webp"` | `"jpeg"` | preview format |
| `image.previewSize` | integer ≥ 1 | `1440` | preview size in pixels |
| `image.quality` | integer 1–100 | `80` | image quality |
| `image.colorspace` | one of `"srgb"`, `"p3"` | `"p3"` | colour space of generated images |
| `image.extractEmbedded` | boolean | `false` | use the preview embedded in RAW files |
| `trash.enabled` | boolean | `true` | deleting puts assets in the trash; when false the `asset-deletion-check` job (nightly in the app; in the port, when an admin adds it) removes trashed assets at once |
| `trash.days` | integer ≥ 0 | `30` | days trashed assets are kept before removal |
| `theme.customCss` | string | `""` | CSS added to the web pages |
| `user.deleteDelay` | integer ≥ 1 | `7` | days a deleted user is kept before removal |

## immich.system_metadata (stored)
One fact the server keeps about itself: whether the admin finished onboarding, and which geodata it imported.

| column | type | set by | what it holds |
|---|---|---|---|
| `key` | character varying | user | the fact's name (a Keys row below); the write that adds a row gives it, and the database refuses a row without one (the primary key, NOT NULL with no default, `server/src/migrations/1700345818045-SystemMetadata.ts`): the admin's add names `admin-onboarding` (`system_metadata.A2`), and the app's own writes name theirs: its geodata import names `reverse-geocoding-state` (`server/src/repositories/metadata.repository.ts#init`) |
| `value` | jsonb | user, app | the fact, stored as a JSON string that holds the fact's object as JSON text (the Keys rows' value forms): the app writes a fact through `server/src/repositories/system-metadata.repository.ts#set`, a TypeORM upsert whose column transformer (`to: JSON.stringify`, `server/src/entities/system-metadata.entity.ts#SystemMetadataEntity`) encodes the object once more, so the admin's write of `isOnboarded` true stores the JSON string `"{\"isOnboarded\":true}"`, not the object `{"isOnboarded": true}`; this is the app's representation, not a bug. A read of a fact decodes the string once more to the object (`#get`, through the transformer's `from: JSON.parse`), so the API answers `{"isOnboarded": true}`. The app's own row `reverse-geocoding-state`, written by the same `#set`, is stored the same way. `{}` by default (the database's column default) |

Writes you may make:
- `system_metadata.A2` An admin adds and changes the `admin-onboarding` row.

Keys (one row per key):

| key | value form | default | what it does |
|---|---|---|---|
| `admin-onboarding` | the JSON string of `{"isOnboarded":true}` or of `{"isOnboarded":false}`: `"{\"isOnboarded\":true}"` or `"{\"isOnboarded\":false}"`, which a read decodes to the object | none | reads as not onboarded when absent; the web app shows the onboarding steps until it is true |
| `reverse-geocoding-state` | the JSON string of `{"lastUpdate":<ISO 8601 text>,"lastImportFileName":<text>}`, e.g. `"{\"lastUpdate\":\"<ISO 8601 text>\",\"lastImportFileName\":\"cities500.txt\"}"`, which a read decodes to the object | none | written by the app when it imports geodata; reads as never imported when absent |

## immich.geodata_places (stored)
One place of the GeoNames list the server loads: its name, position (also as a point for distance search) and country and region names, used to name photo locations and to search places.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the GeoNames id |
| `name` | character varying(200) | app | the place's name |
| `longitude` | double precision | app | degrees |
| `latitude` | double precision | app | degrees |
| `countryCode` | character(2) | app | ISO 3166 two-letter code |
| `admin1Code` | character varying(20) | app | region code |
| `admin2Code` | character varying(80) | app | sub-region code |
| `admin1Name` | character varying | app | region name |
| `admin2Name` | character varying | app | sub-region name |
| `alternateNames` | character varying | app | other names, comma separated |
| `modificationDate` | date (the state schema's time (ISO 8601 text in local time; day)) | app | when GeoNames last changed it |
| `earthCoord` | earth | app | the place's position as a point in metres from the earth's centre. The database computes it on every write of the row, as in the app: it is a `GENERATED ALWAYS AS (…) STORED` column of the app's migration (`server/src/migrations/1700362016675-Geodata.ts`), computed as `ll_to_earth(latitude, longitude)` of the earthdistance extension, and no statement may set it. It is an earthdistance `earth` point and reads in its text form `(x, y, z)`: the point at those degrees on a sphere of radius 6378168 m centred on the earth's centre, in metres (x toward latitude 0 longitude 0, y toward longitude 90, z toward the north pole). The app's reverse geocoding (part of metadata extraction, which the port does not run) takes the nearest place to a photo's position among those within 25 km by it |

Writes you may make: none (you may only read this table).

## immich.jobs (stored)
One background job waiting for, running in, finished by or failed in the app's job runner: its name, its data, its outcome, and who asked for it. In the app this queue is kept by BullMQ in Redis, which removes finished jobs; in the port the server-side functions of App code write each job's outcome back to its row, so a job they finish stays here with status `done`, and one that fails gets status `failed` and its error (this table is the port's own and is not compared with the app's database). The jobs of the queues thumbnailGeneration, metadataExtraction, videoConversion, faceDetection, facialRecognition, smartSearch, storageTemplateMigration and migration are not run by the port: their rows stay `waiting`, as in the app, whose queues of those jobs are paused (Out of scope).

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | a new uuid |
| `name` | text | user, app | the job (one of the job names in `server/src/interfaces/job.interface.ts#JobName`) |
| `queueName` | text | app | the queue the job runs in, from its name (`server/src/repositories/job.repository.ts#JOBS_TO_QUEUE`) |
| `data` | jsonb | user, app | the job's data, e.g. `{"id": <asset>}` or `{"force": true}`; `{}` when none |
| `ownerId` | text | app | the user whose user-side write added the job; NULL for jobs the app adds |
| `status` | text | app | `waiting`, `active`, `done` (a server-side function finished it; the row stays) or `failed` |
| `error` | text | app | why a failed job failed, as the server-side function that ran it writes it back; NULL otherwise |
| `createdAt` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the job was added |

What the app does on every add and delete:
- When you add a row, the app sets `ownerId` to you (me()); do not give it.

Writes you may make:
- `jobs.A2` The user adds jobs named `asset-deletion` (removing an asset for good, also from the trash), `metadata-extraction`, `generate-preview` or `video-conversion`, each with data `{"id": <asset>}` for an asset the user owns.
- `jobs.A3` An admin adds jobs named `queue-video-conversion`, `queue-smart-search`, `queue-metadata-extraction`, `queue-sidecar`, `queue-generate-thumbnails`, `queue-face-detection`, `queue-facial-recognition` or `library-queue-all-refresh` with data `{"force": true}` or `{"force": false}`; `storage-template-migration` or `queue-migration` with data `{}`; `library-refresh` with data `{"id": <an EXTERNAL library>, "refreshModifiedFiles": <bool>, "refreshAllFiles": <bool>}`; and `library-remove-offline` with data `{"id": <a library>}`; and, in place of the app's nightly timer (Out of scope), the nightly jobs `asset-deletion-check`, `user-delete-check`, `person-cleanup`, `clean-old-audit-logs`, `user-sync-usage` and `clean-old-session-tokens` with data `{}` (`queue-generate-thumbnails`, `queue-facial-recognition` and the scheduled scan's `library-queue-all-refresh`, with force false, are named above).
- `jobs.A4` An admin deletes waiting jobs (emptying a queue) and failed jobs (clearing them).

What the app does with a write:
- `jobs.T1` When a job is added, the app sets queueName from its name, status `waiting` and createdAt.

Checked at COMMIT:
- `jobs.S1` name is one of the job names of `server/src/interfaces/job.interface.ts#JobName`, and status is `waiting`, `active`, `done` or `failed` (the app's BullMQ removes completed jobs and keeps failed ones; the port keeps finished jobs as `done`, following ANSWERS.md "A finished job's row").

## immich.job_queues (stored)
Whether each job queue is paused. In the app this flag is kept by BullMQ in Redis.

| column | type | set by | what it holds |
|---|---|---|---|
| `name` | text | user | the queue (a Keys row below) |
| `isPaused` | boolean | user | 1 while the queue's jobs are not started |

Writes you may make:
- `job_queues.A2` An admin adds rows and changes isPaused (pausing and resuming a queue).

Keys (one row per key):

| key | value form | default | what it does |
|---|---|---|---|
| `*` | 0 or 1 | none | the queue's jobs in immich.jobs are not started while it is 1; a queue without a row runs, except the queues whose jobs the port does not run (thumbnailGeneration, metadataExtraction, videoConversion, faceDetection, facialRecognition, smartSearch, storageTemplateMigration, migration), whose jobs nothing takes whatever this value is |