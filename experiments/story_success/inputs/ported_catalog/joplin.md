# How the assistant reads and changes joplin
You read and change joplin's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `joplin.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone UTC, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).

SQL functions you may call in a statement:
- `joplin_note_json(note)`: takes a row of joplin.notes and returns the text of the JSON object the app's `Note.load` gives for it, with no spaces: every column of joplin.notes in table order (id, parent_id, title, body, created_time, updated_time, is_conflict, latitude, longitude, altitude, author, source_url, is_todo, todo_due, todo_completed, source, source_application, application_data, order, user_created_time, user_updated_time, encryption_cipher_text, encryption_applied, markup_language, is_shared), with integer and bool columns as JSON numbers, text columns as JSON strings, latitude and longitude as JSON strings with 8 decimals and altitude with 4 (e.g. `"0.00000000"`), order as a JSON number, followed by `"type_":1`. `notes.T5` and `notes.T6` call it for item_changes.before_change_item.
- `joplin_html_to_markdown(html, base_url, anchor_names)`: takes HTML text, a base URL (empty text for none) and a JSON array of anchor names, and returns the Markdown the app makes from the HTML wrapped in a `<div>`: Turndown with ATX headings, fenced code blocks, `-` bullets, `*` emphasis, `**` strong, the GFM plugin, script and style removed, the anchor names trimmed and lower-cased, and relative links made absolute against the base URL. The agent's statements call it when the user gives a note's content as HTML to store as Markdown; the result goes to joplin.notes.body with markup_language 1.
- `joplin_clean_html(html, base_url, stylesheets)`: takes HTML text, a base URL (empty text for none) and a JSON array of the CSS texts the user gives as the note's stylesheets (`[]` for none), and returns the HTML the app keeps for a note stored as HTML: when the array is not empty, a `<style>` element holding the CSS texts joined by new lines and minified with uglifycss (lines up to 200 characters), then a new line; then the HTML minified with html-minifier (white space collapsed, CSS minified, attribute white space removed, lines up to 300 characters; the HTML as given if minifying fails); and in the whole result, relative link targets (`href` of `<a>`) made absolute against the base URL. The agent's statements call it when the user gives a note's content as HTML to keep as HTML; the result goes to joplin.notes.body with markup_language 2.

# The tables
## joplin.folders (stored)
One notebook: its title, the notebook it sits in, when it was created and changed, whether it is encrypted, and whether it is shared.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | user, app | the notebook: 32 lowercase hexadecimal characters; given by the user when adding it, else computed from the notebook's other columns by `folders.T1`; the DB refuses a second notebook with the same id, so of two notebooks added with no id and all other columns equal (times included) the second is refused |
| `title` | text | user | the notebook's name; empty text by default; leading `/` and `\` are removed (`folders.T2`); `Conflicts` is reserved for the app's virtual notebook of conflict notes (id `c04f1c7c04f1c7c04f1c7c04f1c7c04f`, which has no row) |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the notebook was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the notebook last changed; sync sends notebooks changed since their last sync |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | user, app | the creation time shown to the user; the user may set it when adding the notebook or later, else it is created_time |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | the change time shown to the user and used to sort notebooks; set to the time of every add and change, whatever the write gives |
| `encryption_cipher_text` | text | app | the encrypted notebook when encryption_applied is 1, else empty text; written by sync and decryption |
| `encryption_applied` | bigint | app | 1 while the notebook is still encrypted (received through sync and not yet decrypted); such a notebook cannot be changed |
| `parent_id` | text | user | the notebook it sits in; links to joplin.folders; empty text for a top-level notebook; the app does not check that the notebook exists and shows a notebook whose parent is missing at the top level |
| `is_shared` | bigint | user | 1 when the notebook is shared; shared items are never encrypted for sync; 0 by default |

Writes you may make:
- `folders.A2` The user adds notebooks, giving any of id, title, parent_id, user_created_time and is_shared; an id the user gives is 32 lowercase hexadecimal characters, user_created_time is not negative, the title (after `folders.T2`) is not `Conflicts`, and parent_id is not the notebook's own id.
- `folders.A3` The user changes the title, parent_id, user_created_time and is_shared of notebooks whose encryption_applied is 0, under the same conditions on user_created_time, title and parent_id as `folders.A2`; the id does not change.
- `folders.A4` The user deletes notebooks.

What the app does with a write:
- `folders.T1` When a notebook is added, the app sets created_time, updated_time and user_updated_time to the current time, sets user_created_time to created_time when it is 0, and, when the notebook has no id, gives it the 32 lowercase hexadecimal characters of the md5 over the table's name and the notebook's other columns as they are stored (after `folders.T2` and the times set here); the app itself draws a random UUID v4, which the port does not (see Out of scope).
- `folders.T2` When a notebook is added or changed, the app removes every `/` and `\` at the start of its title.
- `folders.T3` When a notebook changes, the app sets updated_time and user_updated_time to the current time.
- `folders.T4` When a notebook is deleted, the app deletes the notes in joplin.notes whose parent_id is that notebook and whose is_conflict is 0, and the notebooks in joplin.folders whose parent_id is that notebook (each of these deletions also runs `notes.T6`, `notes.T7`, `folders.T4` and `folders.T5`), in this order: first those notes, then each of those notebooks with everything in it, and last the notebook's own rows of `folders.T5`, so the rows these deletions add to joplin.deleted_items and joplin.item_changes are numbered in that order; conflict notes in the notebook and the links in joplin.note_tags of the deleted notes are kept.
- `folders.T5` When a notebook is deleted, the app adds to joplin.deleted_items one row for each of the sync targets 2, 3, 5, 6, 7 and 8 (in sync_target), with item_type 2, item_id the notebook's id and deleted_time the current time, after the rows that the deletions of `folders.T4` add.

## joplin.notes (stored)
One note or to-do: its notebook, title and body, its markup language, its to-do due and completion times, where and from what it was made, its custom order, whether it is a sync conflict copy, whether it is encrypted, and whether it is shared.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | user, app | the note: 32 lowercase hexadecimal characters; given by the user when adding it, else computed from the note's other columns by `notes.T1`; the DB refuses a second note with the same id, so of two notes added with no id and all other columns equal (times included) the second is refused |
| `parent_id` | text | user, app | the notebook that holds the note; links to joplin.folders; a note added with empty text gets a notebook from `notes.T2`; the app does not check that the notebook exists |
| `title` | text | user | the note's title; empty text by default; the app does not derive it from the body |
| `body` | text | user | the note's content, in Markdown or HTML (markup_language); empty text by default; links to attachments as `:/<joplin.resources.id>` and to other notes as `:/<joplin.notes.id>` |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the note was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the note last changed; sync sends notes changed since their last sync |
| `is_conflict` | bigint | user | 1 for a copy that sync kept when the note changed on both sides; conflict notes are listed only in the virtual notebook `Conflicts`, are not synced, and are not deleted with their notebook; 0 by default |
| `latitude` | double precision | user | where the note was made, in degrees; 0 when unknown; the app reads it rounded to 8 decimals |
| `longitude` | double precision | user | where the note was made, in degrees; 0 when unknown; the app reads it rounded to 8 decimals |
| `altitude` | double precision | user | where the note was made, in metres; 0 when unknown; the app reads it rounded to 4 decimals |
| `author` | text | user | the author's name; empty text by default |
| `source_url` | text | user | the URL the note comes from (the web clipper's page); empty text by default |
| `is_todo` | bigint | user | 1 for a to-do, 0 for a plain note; changing it does not change todo_due or todo_completed |
| `todo_due` | bigint (the state schema's time (epoch ms; moment; none 0)) | user | when the to-do is due; 0 when it has no due time; only used when is_todo is 1 |
| `todo_completed` | bigint (the state schema's time (epoch ms; moment; none 0)) | user | when the to-do was completed; 0 while it is not completed |
| `source` | text | user, app | the name of the app that made the note: `joplin` for notes added here (`notes.T1`) |
| `source_application` | text | user, app | the id of the app that made the note: `net.cozic.joplin-cli` for notes added here (`notes.T1`) |
| `application_data` | text | user | free data of the app that made the note; empty text by default |
| `order` | double precision | user, app | the note's place when notes are sorted in custom order: higher first, ties by user_created_time, higher first; a new note gets the current time in epoch ms (`notes.T1`); `order` is an SQL reserved word |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | user, app | the creation time shown to the user and used for sorting; the user may set it, else it is created_time |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | user, app | the change time shown to the user and used for sorting (newest first by default); the user may set it, else the app sets it to the time of the add or change (`notes.T1`, `notes.T4`) |
| `encryption_cipher_text` | text | app | the encrypted note when encryption_applied is 1, else empty text; written by sync and decryption |
| `encryption_applied` | bigint | app | 1 while the note is still encrypted (received through sync and not yet decrypted); such a note cannot be changed |
| `markup_language` | bigint | user | 1 for Markdown (the default), 2 for HTML |
| `is_shared` | bigint | user | 1 when the note is shared; shared items are never encrypted for sync; 0 by default |

Writes you may make:
- `notes.A2` The user adds notes, giving any column whose set by includes user; an id the user gives is 32 lowercase hexadecimal characters, user_created_time and user_updated_time are not negative, and a note added with an empty parent_id is added only when joplin.folders has at least one notebook.
- `notes.A3` The user changes every column whose set by includes user, except id, of notes whose encryption_applied is 0; user_created_time and user_updated_time are not negative.
- `notes.A4` The user deletes notes.

What the app does with a write:
- `notes.T1` When a note is added, the app sets created_time and updated_time to the current time, sets user_created_time to created_time when it is 0 and user_updated_time to the current time when it is 0, sets order to the current time in epoch ms when it is 0, sets source to `joplin` when it is empty, sets source_application to `net.cozic.joplin-cli` when it is empty, and, when the note has no id, gives it the 32 lowercase hexadecimal characters of the md5 over the table's name and the note's other columns as they are stored (after `notes.T2` and the values set here); the app itself draws a random UUID v4, which the port does not (see Out of scope).
- `notes.T2` When a note is added with an empty parent_id, the app sets parent_id to the id of the notebook in joplin.folders with the latest created_time.
- `notes.T3` When a note is added, the app deletes the rows of joplin.item_changes whose item_id is the note's id and adds one row with item_type 1, item_id the note's id, type 1, source 1, created_time the current time and before_change_item empty text.
- `notes.T4` When a note changes, the app sets updated_time to the current time, and sets user_updated_time to the current time unless the write changes user_updated_time.
- `notes.T5` When a note changes, the app deletes the rows of joplin.item_changes whose item_id is the note's id and adds one row with item_type 1, item_id the note's id, type 2, source 1, created_time the current time and before_change_item `joplin_note_json` of the note as it was before the write.
- `notes.T6` When a note is deleted, the app deletes the rows of joplin.item_changes whose item_id is the note's id and adds one row with item_type 1, item_id the note's id, type 3, source 1, created_time the current time and before_change_item `joplin_note_json` of the deleted note; the note's links in joplin.note_tags are kept.
- `notes.T7` When a note whose is_conflict is 0 is deleted, the app adds to joplin.deleted_items one row for each of the sync targets 2, 3, 5, 6, 7 and 8 (in sync_target), with item_type 1, item_id the note's id and deleted_time the current time.

## joplin.tags (stored)
One tag: its lower-case title, when it was created and changed, whether it is encrypted, and whether it is shared.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | user, app | the tag: 32 lowercase hexadecimal characters; given by the user when adding it, else computed from the tag's other columns by `tags.T1`; the DB refuses a second tag with the same id, so of two tags added with no id and all other columns equal (times included) the second is refused |
| `title` | text | user | the tag's name, trimmed and in lower case (`tags.T2`); empty text by default; the user does not give two tags the same title (`tags.A2`) |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the tag was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the tag last changed; sync sends tags changed since their last sync |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | user, app | the creation time shown to the user; the user may set it, else it is created_time |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | the change time shown to the user; set to the time of every add and change |
| `encryption_cipher_text` | text | app | the encrypted tag when encryption_applied is 1, else empty text; written by sync and decryption |
| `encryption_applied` | bigint | app | 1 while the tag is still encrypted (received through sync and not yet decrypted); such a tag cannot be changed |
| `is_shared` | bigint | user | 1 when the tag is shared; 0 by default |
| `parent_id` | text | user | left from a reverted feature of nested tags; the app does not use it; empty text by default |

Writes you may make:
- `tags.A2` The user adds tags, giving any of id, title, user_created_time, is_shared and parent_id; an id the user gives is 32 lowercase hexadecimal characters, user_created_time is not negative, and when the title is not empty no other tag in joplin.tags has the same title after `tags.T2`, comparing ASCII letters without case.
- `tags.A3` The user changes the title, user_created_time, is_shared and parent_id of tags whose encryption_applied is 0; user_created_time is not negative, and no other tag in joplin.tags has the same title after `tags.T2`, comparing ASCII letters without case.
- `tags.A4` The user deletes tags.

What the app does with a write:
- `tags.T1` When a tag is added, the app sets created_time, updated_time and user_updated_time to the current time, sets user_created_time to created_time when it is 0, and, when the tag has no id, gives it the 32 lowercase hexadecimal characters of the md5 over the table's name and the tag's other columns as they are stored (after `tags.T2` and the times set here); the app itself draws a random UUID v4, which the port does not (see Out of scope).
- `tags.T2` When a tag is added or changed, the app removes the white space around its title and writes it in lower case.
- `tags.T3` When a tag changes, the app sets updated_time and user_updated_time to the current time.
- `tags.T4` When a tag is deleted, the app adds to joplin.deleted_items one row for each of the sync targets 2, 3, 5, 6, 7 and 8 (in sync_target), with item_type 5, item_id the tag's id and deleted_time the current time; the tag's links in joplin.note_tags are kept.

## joplin.note_tags (stored)
One link of a tag to a note, with when it was made.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | the link: 32 lowercase hexadecimal characters computed from the link's other columns by `note_tags.T1` |
| `note_id` | text | user | the tagged note; links to joplin.notes; the app does not check that the note exists |
| `tag_id` | text | user | the tag; links to joplin.tags |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the link was made |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the link was made; sync sends links changed since their last sync |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the link was made |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the link was made |
| `encryption_cipher_text` | text | app | the encrypted link when encryption_applied is 1, else empty text; written by sync and decryption |
| `encryption_applied` | bigint | app | 1 while the link is still encrypted (received through sync and not yet decrypted) |
| `is_shared` | bigint | app | 1 when the link is shared; 0 for links made here |

Writes you may make:
- `note_tags.A2` The user adds links, giving note_id and tag_id; tag_id is the id of a tag in joplin.tags and note_id is not empty.
- `note_tags.A3` The user deletes links whose tag_id is the id of a tag in joplin.tags.

What the app does with a write:
- `note_tags.T1` When a link is added, the app sets created_time, updated_time, user_created_time and user_updated_time to the current time and gives it as id the 32 lowercase hexadecimal characters of the md5 over the table's name and the link's other columns as they are stored (the times set here included); the app itself draws a random UUID v4, which the port does not (see Out of scope).
- `note_tags.T2` When a link is added for a tag and a note that joplin.note_tags already links, the app adds nothing.
- `note_tags.T3` When a link is deleted, the app adds to joplin.deleted_items one row for each of the sync targets 2, 3, 5, 6, 7 and 8 (in sync_target), with item_type 6, item_id the link's id and deleted_time the current time.

## joplin.resources (stored)
One attachment: its title, MIME type, file extension and size, when it was created and changed, whether it or its file is encrypted, and whether it is shared; the file itself is `<profile>/resources/<id>.<extension>` and is not state.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | the attachment: 32 lowercase hexadecimal characters; notes link it as `:/<id>` |
| `title` | text | user | the attachment's name, by default the attached file's name; empty text when unknown |
| `mime` | text | user | the MIME type, e.g. `image/png`; `application/octet-stream` when the app could not tell |
| `filename` | text | user | a file name kept for older clients; empty text by default; the app does not use it |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the attachment was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the attachment last changed; sync sends attachments changed since their last sync |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | user, app | the creation time shown to the user; the user may set it, else it is created_time |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | the change time shown to the user; set to the time of every add and change |
| `file_extension` | text | user | the extension of the file, without the dot; empty text when none, in which case the app takes the extension from mime; the app finds the file by this name, and changing it does not rename the file |
| `encryption_cipher_text` | text | app | the encrypted attachment when encryption_applied is 1, else empty text; written by sync and decryption |
| `encryption_applied` | bigint | app | 1 while the attachment's metadata is still encrypted; such an attachment cannot be changed |
| `encryption_blob_encrypted` | bigint | app | 1 while the attachment's file is still encrypted |
| `size` | bigint | user | the file's size in bytes; -1 when unknown |
| `is_shared` | bigint | user | 1 when the attachment is shared; 0 by default |

Writes you may make:
- `resources.A2` The user changes the title, mime, filename, file_extension, size, user_created_time and is_shared of attachments whose encryption_applied is 0; user_created_time is not negative.
- `resources.A3` The user deletes attachments.

What the app does with a write:
- `resources.T1` When an attachment changes, the app sets updated_time and user_updated_time to the current time.
- `resources.T2` When an attachment is deleted, the app deletes the rows of joplin.note_resources and joplin.resource_local_states whose resource_id is its id, and adds to joplin.deleted_items one row for each of the sync targets 2, 3, 5, 6, 7 and 8 (in sync_target), with item_type 4, item_id its id and deleted_time the current time; the app also removes the attachment's file, which is not state, and the port does not (see Out of scope).

Checked at COMMIT:
- `across.S1` Every row of joplin.note_resources and joplin.resource_local_states has a resource_id that is the id of an attachment in joplin.resources.

## joplin.resource_local_states (stored)
One attachment's download state on this device: whether its file has been fetched from the sync target and the error of the last try.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row |
| `resource_id` | text | app | the attachment; links to joplin.resources |
| `fetch_status` | bigint | app | 0 not downloaded, 1 downloading, 2 downloaded, 3 error; an attachment with no row counts as 2 (its file is here) |
| `fetch_error` | text | app | the error of the last failed download; empty text otherwise |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S1` Every row of joplin.note_resources and joplin.resource_local_states has a resource_id that is the id of an attachment in joplin.resources.

## joplin.note_resources (stored)
One pairing of a note and an attachment it links or linked: whether the note still links it and when it last did.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row |
| `note_id` | text | app | the note; links to joplin.notes; empty text for an attachment no note has linked |
| `resource_id` | text | app | the attachment; links to joplin.resources |
| `is_associated` | bigint | app | 1 while the note's body links the attachment, 0 after it stopped |
| `last_seen_time` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the note was last seen linking the attachment; 0 for an attachment no note has linked |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S1` Every row of joplin.note_resources and joplin.resource_local_states has a resource_id that is the id of an attachment in joplin.resources.

## joplin.master_keys (stored)
One end-to-end encryption master key: the key material encrypted with the master password, its encryption method and checksum, and the app that made it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | user, app | the key: 32 lowercase hexadecimal characters; given by the user when adding it, else computed from the key's other columns by `master_keys.T1`; the DB refuses a second key with the same id, so of two keys added with no id and all other columns equal (times included) the second is refused |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the key was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the key last changed |
| `source_application` | text | user | the id of the app that made the key, e.g. `net.cozic.joplin-cli`; required (the DB refuses a key without it) |
| `encryption_method` | bigint | user | how content is encrypted with it: 1 SJCL, 2 SJCL 2, 3 SJCL 3, 4 SJCL 4, 5 SJCL 1a; required (the DB refuses a key without it) |
| `checksum` | text | user | for a key whose encryption_method is 2 (SJCL 2), the SHA-256 checksum of the decrypted key, which decryption checks; empty text for the other methods, whose decryption fails by itself on a wrong password (the keys the app makes, method 4, have empty text); required (the DB refuses a key without it, but empty text is a value) |
| `content` | text | user | the key, encrypted with the master password; required (the DB refuses a key without it) |

Writes you may make:
- `master_keys.A2` The user adds keys, giving source_application, encryption_method, checksum and content and optionally id; an id the user gives is 32 lowercase hexadecimal characters.
- `master_keys.A3` The user changes the source_application, encryption_method, checksum and content of keys, and deletes keys.

What the app does with a write:
- `master_keys.T1` When a key is added, the app sets created_time and updated_time to the current time and, when the key has no id, gives it the 32 lowercase hexadecimal characters of the md5 over the table's name and the key's other columns as they are stored (the times set here included); the app itself draws a random UUID v4, which the port does not (see Out of scope).
- `master_keys.T2` When a key changes, the app sets updated_time to the current time.
- `master_keys.T3` When a key is deleted, the app adds to joplin.deleted_items one row for each of the sync targets 2, 3, 5, 6, 7 and 8 (in sync_target), with item_type 9, item_id the key's id and deleted_time the current time.

## joplin.item_changes (stored)
The last change of one note: whether it was added, changed or deleted, by whom, when, and the note as it was before.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the change; each new change gets a higher id than any before |
| `item_type` | bigint | app | the kind of item: 1 (note) for every change written here |
| `item_id` | text | app | the note; links to joplin.notes (the note may be gone); one row per note, since each change replaces the earlier one |
| `type` | bigint | app | 1 added, 2 changed, 3 deleted |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the change happened |
| `source` | bigint | app | 1 for changes made here, 2 for changes made by sync or decryption |
| `before_change_item` | text | app | for types 2 and 3, the note as it was before the change, as the text from `joplin_note_json`; empty text for type 1 |

Writes you may make: none (you may only read this table).

## joplin.deleted_items (stored)
One deleted item still to be deleted on one sync target: the kind and id of the item, when it was deleted, and the target.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row: one more than the highest id in the table (1 when it is empty), so rows are numbered in the order the app adds them; the rows of one deleted item come in the order of their sync_target 2, 3, 5, 6, 7, 8 |
| `item_type` | bigint | app | the kind of item: 1 note, 2 notebook, 4 attachment, 5 tag, 6 note–tag link, 9 master key, 13 revision |
| `item_id` | text | app | the deleted item's id (no longer in its table) |
| `deleted_time` | bigint (the state schema's time (epoch ms; moment)) | app | when it was deleted |
| `sync_target` | bigint | app | the sync target the deletion is still to reach: 2 filesystem, 3 OneDrive, 5 Nextcloud, 6 WebDAV, 7 Dropbox, 8 AWS S3; sync removes the row once the target has deleted the item |

Writes you may make: none (you may only read this table).

## joplin.settings (stored)
One setting: its key and its value as text.

| column | type | set by | what it holds |
|---|---|---|---|
| `key` | text | user | the setting's key, one of Keys; `key` is an SQL keyword (not reserved in PostgreSQL) |
| `value` | text | user | the value, in the key's value form as `settings.T1` stores it (an integer key given text that is not a number holds `NaN`); a key with no row has its default |

Writes you may make:
- `settings.A2` The user adds rows for keys in Keys and changes their values; the user does not delete rows; when the key's row already exists and Keys lists the values the key takes, the new value is one of them (a key's first row is not checked).

What the app does with a write:
- `settings.T1` When a row is added or its value changes, the app stores the value in the key's form: integer keys as the number rounded down to a whole number, written without decimals (`0` for empty text, and the text `NaN` for text that is not a number), bool keys as `1` or `0` (`true` and `false` in any case are read as 1 and 0; other text is read as a number and stored as `1` when it is a number other than 0, else `0`), array and object keys as JSON (`[]` or `{}` for empty text), text keys as given; for `sync.2.path` and `sync.8.path`, the two keys whose metadata has a filter, it also removes every `/` and `\` at the end.
- `settings.T2` When an existing row's value changes to a number below the key's minimum or above its maximum, the app stores the minimum or the maximum instead (`sync.maxConcurrentConnections` 1 to 20, `revisionService.ttlDays` 1 to 730, `style.editor.fontSize` 4 to 50).

Keys (one row per key):

| key | value form | default | what it does |
|---|---|---|---|
| `clientId` | text: 32 lowercase hexadecimal characters | none | this device's id, used to name keychain entries; the app sets it when the profile is first opened |
| `firstStart` | bool | `1` | 1 until the app has started once with this profile; the app sets it to 0 at the first start |
| `locale` | text: one of the locale codes in `packages/lib/locales/index.js` (e.g. `en_GB`, `en_US`, `fr_FR`, `de_DE`, `zh_CN`) | `en_GB` | the language of the app's texts; the environment runs the app with en_GB, whose reserved notebook title is `Conflicts`, and `folders.A2` refuses only `Conflicts` whatever this value is (the app would refuse the title translated into this language) |
| `dateFormat` | text: one of `DD/MM/YYYY`, `DD/MM/YY`, `MM/DD/YYYY`, `MM/DD/YY`, `YYYY-MM-DD`, `DD.MM.YYYY`, `YYYY.MM.DD` | `DD/MM/YYYY` | how dates are shown |
| `timeFormat` | text: one of `HH:mm`, `h:mm A` | `HH:mm` | how times are shown |
| `theme` | integer: one of 1 light, 2 dark, 3 Solarised light, 4 Solarised dark, 5 Dracula, 6 Nord, 7 Aritim dark, 22 OLED dark | `1` | the colour theme of the desktop and mobile apps, used when themeAutoDetect is 0 |
| `themeAutoDetect` | bool | `0` | 1 to follow the system's light or dark mode (desktop) |
| `preferredLightTheme` | integer: as theme | `1` | the theme used in light mode when themeAutoDetect is 1 |
| `preferredDarkTheme` | integer: as theme | `2` | the theme used in dark mode when themeAutoDetect is 1 |
| `showNoteCounts` | bool | `1` | 1 to show how many notes each notebook has (desktop) |
| `layoutButtonSequence` | integer: one of 0 (editor, viewer, split), 1 (editor, viewer), 2 (editor, split), 3 (viewer, split) | `0` | the layouts the desktop layout button cycles through |
| `uncompletedTodosOnTop` | bool | `1` | 1 to list to-dos that are not completed above other notes |
| `showCompletedTodos` | bool | `1` | 1 to list completed to-dos |
| `notes.sortOrder.field` | text: one of `user_updated_time`, `user_created_time`, `title`, `order` | `user_updated_time` | the column notes are sorted by |
| `notes.sortOrder.reverse` | bool | `1` | 1 to sort notes in descending order |
| `folders.sortOrder.field` | text: one of `title`, `last_note_user_updated_time` | `title` | how notebooks are sorted: by title, or by the newest user_updated_time of their notes |
| `folders.sortOrder.reverse` | bool | `0` | 1 to sort notebooks in descending order |
| `editor.autoMatchingBraces` | bool | `1` | 1 for the desktop editor to close braces and quotes |
| `trackLocation` | bool | `1` | 1 to store the device's location in notes made in the apps |
| `editor.beta` | bool | `0` | 1 to use the beta editor (mobile) |
| `newTodoFocus` | text: one of `title`, `body` | `title` | where the desktop editor puts the cursor for a new to-do |
| `newNoteFocus` | text: one of `title`, `body` | `body` | where the desktop editor puts the cursor for a new note |
| `plugins.devPluginPaths` | text: paths separated by commas | none | desktop development plugins to load; empty text when not set |
| `markdown.softbreaks` | bool | `1` | deprecated; replaced by markdown.plugin.softbreaks |
| `markdown.typographer` | bool | `0` | deprecated; replaced by markdown.plugin.typographer |
| `markdown.plugin.softbreaks` | bool | `1` | 1 to render single line breaks as line breaks |
| `markdown.plugin.typographer` | bool | `0` | 1 to render typographic quotes and dashes |
| `markdown.plugin.katex` | bool | `1` | 1 to render math expressions |
| `markdown.plugin.fountain` | bool | `0` | 1 to render Fountain screenplay blocks |
| `markdown.plugin.mermaid` | bool | `1` | 1 to render Mermaid diagrams |
| `markdown.plugin.mark` | bool | `1` | 1 to render `==mark==` |
| `markdown.plugin.footnote` | bool | `1` | 1 to render footnotes |
| `markdown.plugin.toc` | bool | `1` | 1 to render a table of contents |
| `markdown.plugin.sub` | bool | `0` | 1 to render `~sub~` |
| `markdown.plugin.sup` | bool | `0` | 1 to render `^sup^` |
| `markdown.plugin.deflist` | bool | `0` | 1 to render definition lists |
| `markdown.plugin.abbr` | bool | `0` | 1 to render abbreviations |
| `markdown.plugin.emoji` | bool | `0` | 1 to render emoji codes |
| `markdown.plugin.insert` | bool | `0` | 1 to render `++insert++` |
| `markdown.plugin.multitable` | bool | `0` | 1 to render MultiMarkdown tables |
| `showTrayIcon` | bool | `0` | 1 to show the desktop tray icon; the default is 0 on Linux and 1 elsewhere |
| `startMinimized` | bool | `0` | 1 to start the desktop app minimised in the tray |
| `keychain.supported` | integer: -1 not checked, 0 no, 1 yes | `-1` | whether secure settings go to the system keychain; the app checks at start when it is -1 and sets 0 on Linux, so secure values stay in this table |
| `db.ftsEnabled` | integer: -1, 0 or 1 | `-1` | whether full-text search is available |
| `db.fuzzySearchEnabled` | integer: -1, 0 or 1 | `-1` | whether fuzzy search is used; the app sets it to 0 at every start |
| `encryption.enabled` | bool | `0` | 1 when sync encrypts items end to end |
| `encryption.activeMasterKeyId` | text: an id of joplin.master_keys | none | the master key used to encrypt; empty text when none |
| `encryption.passwordCache` | object: JSON from master key id to master password | `{}` | the master passwords the user entered; secure (kept in this table on Linux) |
| `encryption.shouldReencrypt` | integer: -1 not decided, 0 no, 1 yes, 2 yes and the user was told | `-1` | whether the user should re-encrypt the data; the app decides at start when it is -1 |
| `style.editor.fontSize` | integer: 4 to 50 | `13` | the desktop editor's font size |
| `style.editor.fontFamily` | text | none | the desktop editor's font; empty text for a generic monospace font |
| `autoUpdateEnabled` | bool | `0` | 1 for the desktop app to update itself |
| `autoUpdate.includePreReleases` | bool | `0` | 1 to include pre-releases in updates |
| `clipperServer.autoStart` | bool | `0` | 1 for the desktop app to start the web clipper service at start |
| `editor` | text: a command with arguments | none | the external editor that opens notes; empty text to detect the default editor |
| `export.pdfPageSize` | text: one of `A4`, `Letter`, `A3`, `A5`, `Tabloid`, `Legal` | `A4` | the page size of PDF exports |
| `export.pdfPageOrientation` | text: one of `portrait`, `landscape` | `portrait` | the page orientation of PDF exports |
| `editor.keyboardMode` | text: empty text, `emacs` or `vim` | none | the desktop editor's key bindings; empty text for the default |
| `api.token` | text: 64 lowercase hexadecimal characters | none | the token REST requests must carry; the app sets a random one at start when it is empty |
| `api.port` | integer | none | the port of the REST server; when not set, the server takes the first free port from 41184 up |
| `resourceService.lastProcessedChangeId` | integer: an id of joplin.item_changes | `0` | the last change the attachment indexer processed |
| `revisionService.lastProcessedChangeId` | integer: an id of joplin.item_changes | `0` | the last change the note history service processed |
| `revisionService.enabled` | bool | `1` | 1 to keep note history |
| `revisionService.ttlDays` | integer: days, 1 to 730 | `90` | how long note history is kept |
| `revisionService.intervalBetweenRevisions` | integer: ms | `600000` | the shortest time between two revisions of a note |
| `revisionService.oldNoteInterval` | integer: ms | `604800000` | how old a note must be for its first change to also save the old version |
| `welcome.wasBuilt` | bool | `0` | 1 once the welcome notes were made |
| `welcome.enabled` | bool | `1` | 1 to make the welcome notes at first start (desktop and mobile) |
| `spellChecker.enabled` | bool | `1` | 1 to check spelling in the desktop editor |
| `spellChecker.language` | text: a language code | none | the spelling language; empty text for the system's |
| `layout.folderList.factor` | integer | `1` | the width share of the notebook list in the terminal app |
| `layout.noteList.factor` | integer | `1` | the width share of the note list in the terminal app |
| `layout.note.factor` | integer | `2` | the width share of the note in the terminal app |
| `sync.target` | integer: one of 2 filesystem, 3 OneDrive, 5 Nextcloud, 6 WebDAV, 7 Dropbox, 8 AWS S3 | `7` | the sync target that sync uses |
| `sync.upgradeState` | integer: 0 none, 1 should upgrade, 2 must upgrade | `0` | whether the sync target's format needs an upgrade |
| `sync.interval` | integer: seconds, one of 0 (never), 300, 600, 1800, 3600, 43200, 86400 | `300` | how often the apps sync |
| `sync.maxConcurrentConnections` | integer: 1 to 20 | `5` | how many connections sync opens at once |
| `sync.resourceDownloadMode` | text: one of `always`, `manual`, `auto` | `always` | when the apps download attachments' files |
| `sync.wipeOutFailSafe` | bool | `1` | 1 to refuse to delete local data when the sync target is empty |
| `sync.2.path` | text: an absolute directory path, without `/` or `\` at the end | none | the directory of filesystem sync |
| `sync.5.path` | text: a URL | none | the Nextcloud WebDAV URL |
| `sync.5.username` | text | none | the Nextcloud user name |
| `sync.5.password` | text | none | the Nextcloud password; secure (kept in this table on Linux) |
| `sync.5.syncTargets` | object: JSON | `{}` | what sync knows about Nextcloud targets |
| `sync.6.path` | text: a URL | none | the WebDAV URL |
| `sync.6.username` | text | none | the WebDAV user name |
| `sync.6.password` | text | none | the WebDAV password; secure (kept in this table on Linux) |
| `sync.8.path` | text: a bucket name, without `/` or `\` at the end | none | the AWS S3 bucket |
| `sync.8.url` | text: a URL | `https://s3.amazonaws.com/` | the AWS S3 URL |
| `sync.8.username` | text | none | the AWS key |
| `sync.8.password` | text | none | the AWS secret; secure (kept in this table on Linux) |
| `sync.3.auth` | text: JSON | none | the OneDrive login that sync keeps |
| `sync.4.auth` | text: JSON | none | the OneDrive (development) login that sync keeps |
| `sync.7.auth` | text: JSON | none | the Dropbox login that sync keeps |
| `sync.*.context` | text: JSON | none | where sync to that target stopped last time |
| `net.customCertificates` | text: paths separated by commas | none | extra TLS certificates for Nextcloud and WebDAV sync |
| `net.ignoreTlsErrors` | bool | `0` | 1 to ignore TLS errors in Nextcloud and WebDAV sync |

## joplin.revisions (stored)
One saved version of a note: the note and its previous revision, and the differences of the title, body and other columns from that revision.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | the revision |
| `parent_id` | text | app | the previous revision of the same note; links to joplin.revisions; empty text for the first |
| `item_type` | bigint | app | 1 (note) |
| `item_id` | text | app | the note; links to joplin.notes (the note may be gone; deleting a note keeps its revisions) |
| `item_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | the note's updated_time in this version |
| `title_diff` | text | app | the patch from the previous revision's title to this one's |
| `body_diff` | text | app | the patch from the previous revision's body to this one's |
| `metadata_diff` | text | app | JSON of the other columns added, changed and removed since the previous revision |
| `encryption_cipher_text` | text | app | the encrypted revision when encryption_applied is 1, else empty text |
| `encryption_applied` | bigint | app | 1 while the revision is still encrypted |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the revision last changed |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the revision was saved |

Writes you may make: none (you may only read this table).

## joplin.alarms (stored)
One scheduled notification of a to-do: the note and when it rings.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the alarm |
| `note_id` | text | app | the to-do; links to joplin.notes |
| `trigger_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the notification rings |

Writes you may make: none (you may only read this table).

## joplin.sync_items (stored)
One item's sync state with one sync target: when it was last synced, whether it is held back and why, and where it lives.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row |
| `sync_target` | bigint | app | the sync target, as in joplin.deleted_items |
| `sync_time` | bigint (the state schema's time (epoch ms; moment; none 0)) | app | when the item was last synced to that target; an item whose updated_time is later is sent again |
| `item_type` | bigint | app | the kind of item, as in joplin.deleted_items |
| `item_id` | text | app | the item's id |
| `sync_disabled` | bigint | app | 1 when sync stopped trying this item |
| `sync_disabled_reason` | text | app | why sync stopped trying it; empty text otherwise |
| `force_sync` | bigint | app | 1 to send the item at the next sync even if unchanged |
| `item_location` | bigint | app | 1 the item is here, 2 it is only on the target |

Writes you may make: none (you may only read this table).

## joplin.resources_to_download (stored)
One attachment whose file sync is to download.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row |
| `resource_id` | text | app | the attachment; links to joplin.resources |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when it was queued |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when it was queued |

Writes you may make: none (you may only read this table).

## joplin.key_values (stored)
One value the app's services keep: its key, its value, whether it is a number or text, and when it changed.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row |
| `key` | text | app | the key; the DB refuses a second row with the same key |
| `value` | text | app | the value |
| `type` | bigint | app | 1 number, 2 text |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the value last changed |

Writes you may make: none (you may only read this table).

## joplin.migrations (stored)
One data migration still to run when the app starts.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row |
| `number` | bigint | app | the migration's number (20, 27 or 33) |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when it was queued |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when it was queued |

Writes you may make: none (you may only read this table).