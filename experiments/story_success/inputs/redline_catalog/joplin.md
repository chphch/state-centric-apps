# How the assistant reads and changes joplin
You read and change joplin's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `joplin.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone UTC, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A trigger that begins "At COMMIT" runs when you COMMIT, once for each unit your transaction changed, before the state constraints are checked: what it writes is not there yet in the middle of the transaction.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).
- Your device follows joplin.alarms, joplin.note_watches, joplin.open_requests, joplin.resource_watches, joplin.selection_requests. A COMMIT that changes one of them waits until the device has applied the change; if the device refuses, the whole transaction is rolled back and you get its reason.

SQL functions you may call in a statement:
- `resource_path(resource_id)`: returns the full path of the file that holds the bytes of the attachment resource_id in joplin.resources: the server's own `resources/` directory and the name `<id>.<extension of the MIME type>`, where `attach_file` and `import_enex` write it; NULL when resource_id is not the id of a row of joplin.resources. It reads no file. A plugin or the user's agent calls it in a statement to find where an attachment's stored file is; the user's access cannot open that path, and a request in joplin.resource_reads gets the file's bytes (`read_resource`). `render_preview`, `watch_resource`, `read_resource` and `write_resource` read or write the file at the same path.
- `search_notes(query, folder_id, tag_id)`: returns the rows (note_id, rank) of the notes in joplin.notes whose is_conflict is 0 and whose deleted_time is 0 or NULL and whose title or body holds every word of query (letter case and accents ignored; a word ending in `*` matches the words it begins), best first by rank (more and closer matches score higher, and matches in the title more than in the body). When folder_id is not NULL it keeps only the notes whose notebook is that notebook of joplin.folders or one of its sub-notebooks at any depth (by parent_id); when tag_id is not NULL it keeps only the notes linked to that tag in joplin.note_tags; with both it keeps the notes that pass both. The user's agent calls it in a statement (`SELECT * FROM joplin.search_notes(…)`) to search, limited to one notebook or one tag when the user asks.
- `note_link(note_id)`: returns `joplin://x-callback-url/openNote?id=<note_id>`, the link with which another app opens the note in the app (the device hands such a link to the app's screen, which adds a row to joplin.open_requests); it returns the link for any id, since a link to a note deleted later fails only when it is opened. Called by a statement after it adds a note, to give the new note's link back, and by `answer_selection_request`.
- `text_diff(old_text, new_text)`: returns a json array of the parts of a line-by-line comparison of two texts, in order, each an object `{"op": "equal" | "insert" | "delete", "text": <the lines>}`, where `insert` holds lines only new_text has and `delete` lines only old_text has; a NULL text counts as empty. The user's agent calls it on the bodies (or titles) of two consecutive versions of a note in joplin.revisions, or of its newest version and the note in joplin.notes, to see what each version added and removed.
- `generate_master_key(password)`: returns a json object `{"content": …, "checksum": …, "encryption_method": 4}` for a new random 256-byte key: content is the key encrypted with password by method 4 (SJCL 4), checksum the SHA-256 of the plain key in lowercase hex; NULL when password is NULL or empty. It writes nothing, and each call returns a different key. Called by `settings.T2`.
- `master_key_unlocks(master_key_id, password)`: returns true when password decrypts the content of the key master_key_id in joplin.master_keys by the method of its encryption_method and the SHA-256 of the plain key, in lowercase hex, equals its checksum (any plain key passes when checksum is `''`), false otherwise, and NULL when master_key_id is not the id of a row of joplin.master_keys. It writes nothing. The user's agent calls it in a statement to check whether a password unlocks a key, for example whether a key is the one that items which will not decrypt need, or before changing a key's password (`reencrypt_master_key`). No rule calls it: the rules do not check a key against a password (`master_keys.S1`).
- `reencrypt_master_key(master_key_id, old_password, new_password)`: returns a json object `{"content": …, "checksum": …, "encryption_method": 4}` for the key master_key_id in joplin.master_keys with its password changed: content is the same plain key, decrypted with old_password, encrypted with new_password by method 4 (SJCL 4), and checksum is the key's checksum unchanged; NULL when old_password does not unlock the key (`master_key_unlocks(master_key_id, old_password)` is not true, also when master_key_id names no key) or new_password is NULL or empty. It writes nothing. The user's agent calls it in a statement and writes the returned content and encryption_method to the key by `master_keys.A3` (`master_keys.T2` stamps updated_time); the same statement should also write new_password to the setting `encryption.masterPassword`, since sync decrypts the keys with it. No rule calls it.

# The tables
## joplin.folders (stored)
One notebook: its title, the notebook it sits in, when it was created and last changed, and when it was moved to the trash.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | a new v4 uuid written as 32 lowercase hex characters without dashes |
| `title` | text | user | the notebook's name; `''` by default; NOT NULL. Titles need not be unique (renaming and restoring do not check them, and a new notebook may take the title of one in the trash, `folders.A2`) |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the notebook was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the notebook was last written; sync compares it with the last sync time |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | app | the creation time shown to the user; equals created_time for a new notebook |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | the change time shown to the user; stamped with updated_time |
| `parent_id` | text | user | the notebook this one sits in; links to joplin.folders. `''` for a top-level notebook, which a new notebook gets when the adding write leaves it out (`folders.T5`); NULL in the notebooks added before this version, which are top-level too. A notebook's sub-notebooks are the notebooks whose parent_id is its id, and its branch is it with its sub-notebooks at every depth |
| `deleted_time` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when the notebook was moved to the trash; 0 while it is not in the trash (a new notebook gets 0, `folders.T5`); NULL in the notebooks added before this version, which are not in the trash either. A notebook in the trash is still a row, kept until it is deleted. The user writes this column to move a notebook to the trash and back (`folders.A5`); deleting the row instead removes the notebook for good (`folders.A3`) |

Writes you may make:
- `folders.A2` The user adds notebooks, giving the title. The title, without its leading `/` and `\` characters, must not be the title of another notebook in joplin.folders whose deleted_time is 0 or NULL (notebooks in the trash do not count, and restoring a notebook does not check its title) and must not be the title of the Conflicts notebook in the current locale (`Conflicts` when the setting `locale` is `en_GB`, `Conflits` when it is `fr_FR`); an empty title is not checked.
- `folders.A3` The user changes the title of notebooks, to any text (renaming checks neither duplicates nor the reserved title), and deletes notebooks.
- `folders.A4` The user gives parent_id when adding notebooks and changes the parent_id of notebooks: `''` puts the notebook at the top level, and the id of another notebook in joplin.folders puts it inside that one.
- `folders.A5` The user moves notebooks to the trash, writing deleted_time from 0 or NULL to any other value (the app puts the current time in its place, `folders.T7`), and restores notebooks from the trash, writing deleted_time from a time to 0; no other change of deleted_time is accepted.

What the app does with a write:
- `folders.T1` When the user adds a notebook, the app sets id when the adding write leaves it out (NULL), keeping an id the write gives otherwise, stamps created_time, updated_time, user_created_time and user_updated_time with the current time, and removes the leading `/` and `\` characters of its title.
- `folders.T2` When the user writes a notebook's title, the app stamps updated_time and user_updated_time with the current time (also when the title is the same).
- `folders.T3` When a notebook is deleted, the app first deletes its notes in joplin.notes whose is_conflict is 0 (each with `notes.T5`), keeping its conflict notes, and then adds three rows to joplin.deleted_items for the notebook, one for each sync_target 1, 2 and 3, with item_type 2, item_id the notebook's id and deleted_time the current time.
- `folders.T4` When a notebook is deleted, the app first deletes the notebooks in joplin.folders whose parent_id is its id (each with `folders.T3`, this rule and `folders.T9`), so that its whole branch goes with it, also the parts of the branch that are in the trash.
- `folders.T5` When a notebook is added (by the user, or by the app as `import_enex` adds one), the app sets parent_id to `''` when the adding write leaves it out (NULL) and sets deleted_time to 0.
- `folders.T6` When a notebook's parent_id is written (the notebook is moved, also to where it is), the app stamps updated_time with the current time; user_updated_time is kept unless the same write is also one of `folders.T2`.
- `folders.T7` When a notebook's deleted_time changes from 0 or NULL to another value, the app sets it to the current time, stamps updated_time with the current time, and sets deleted_time to the current time on the notes in joplin.notes whose parent_id is the notebook, whose is_conflict is 0 and whose deleted_time is 0 or NULL (each with `notes.T8`), and on the notebooks in joplin.folders whose parent_id is the notebook and whose deleted_time is 0 or NULL (each with this rule); notes and notebooks of the branch that were already in the trash keep their time.
- `folders.T8` When a notebook's deleted_time changes from a time to 0, the app stamps updated_time with the current time and sets deleted_time to 0 on those notes in joplin.notes whose parent_id is the notebook, and those notebooks in joplin.folders whose parent_id is the notebook, whose deleted_time equals the notebook's deleted_time before the write, that is, those that went to the trash with it (each note with `notes.T8`, each notebook with this rule); notes and notebooks moved to the trash before it stay there.
- `folders.T9` When a notebook is deleted, the app deletes its rows in joplin.plugin_data (item_type 2 and item_id the notebook's id).

Checked at COMMIT:
- `folders.S1` parent_id is NULL, `''` or the id of another notebook in joplin.folders.
- `folders.S2` No notebook is inside itself: following parent_id from a notebook, notebook by notebook, never comes back to that notebook.
- `folders.S3` A notebook whose deleted_time is 0 or NULL is top-level (parent_id NULL or `''`) or sits in a notebook whose deleted_time is 0 or NULL.
- `across.S1` Every note in joplin.notes whose is_conflict is 0 has a parent_id that is the id of a notebook in joplin.folders.
- `across.S2` Every note in joplin.notes whose is_conflict is 0 and whose deleted_time is 0 or NULL sits in a notebook in joplin.folders whose deleted_time is 0 or NULL; so a note whose notebook is in the trash is restored together with a move to a notebook that is not, or after its notebook.
- `across.S6` Every row of joplin.plugin_data names an item of its item_type: a notebook in joplin.folders for 2, a resource in joplin.resources for 4, a tag in joplin.tags for 5.

## joplin.notes (stored)
One note or to-do: its notebook, title and Markdown body, when it was created and changed, whether it is a sync conflict copy, where it was written, for a to-do whether and when it was completed, and when it was moved to the trash.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | a new v4 uuid written as 32 lowercase hex characters without dashes |
| `parent_id` | text | user | the notebook; links to joplin.folders. A conflict note keeps the notebook of the note it copies, which may no longer exist. NOT NULL, `''` by default |
| `title` | text | user | the title; `''` by default; NOT NULL |
| `body` | text | user | the Markdown body; `''` by default; NOT NULL. A link `(:/<resource id>)` points to a row of joplin.resources (`![alt](:/id)` shows an image); an Evernote import links a resource that the file gives no id as `(:/undefined)`, which points to no row (`import_enex`) |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | user, app | when the note was added; NOT NULL with no database default: the app stamps the current time when the adding write leaves it out, gives 0 or gives nothing (`notes.T1`; a copy keeps the copied note's) |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the note was last written, including moves; sync compares it with the last sync time |
| `is_conflict` | bigint | app | 1 for a copy that sync made of a local note that changed on both sides; such notes make up the virtual Conflicts notebook (id `c04f1c7c04f1c7c04f1c7c04f1c7c04f`, not a row of joplin.folders). 0 for a new note |
| `latitude` | double precision | user, app | where the note was written, in degrees; 0 when unknown (the app writes 8 decimals) |
| `longitude` | double precision | user, app | as latitude |
| `altitude` | double precision | user, app | in metres; 0 when unknown (4 decimals) |
| `author` | text | user, app | the author, from an Evernote import; `''` by default |
| `source_url` | text | user, app | the web page the note came from; `''` by default |
| `is_todo` | bigint | user | 1 for a to-do, 0 for a plain note; 0 by default |
| `todo_due` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when the to-do is due; 0 when not set |
| `todo_completed` | bigint (the state schema's time (epoch ms; moment; none 0)) | user | when the to-do was completed; 0 while not completed. Marking a to-do done writes the current time; marking it not done writes 0. Kept when a to-do is turned back into a plain note |
| `source` | text | user, app | the app that made the note: `joplin` for notes made in the app, `evernote` or `evernote.<source>` for imported ones |
| `source_application` | text | user, app | the application id that made the note: `net.cozic.joplin-cli` for the terminal client |
| `application_data` | text | user, app | data an application keeps with the note; `''` by default |
| `order` | bigint | user, app | the Evernote reminder order of an imported to-do; 0 by default. `order` is an SQL reserved word |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | user, app | the creation time shown to the user; takes created_time when the adding write leaves it out or gives 0 (`notes.T1`) |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | the change time shown to the user and the default sort of note lists (newest first); not changed by a move |
| `deleted_time` | bigint (the state schema's time (epoch ms; moment; none 0)) | user, app | when the note was moved to the trash; 0 while it is not in the trash (a new note gets 0, `notes.T7`); NULL in the notes added before this version, which are not in the trash either. A note in the trash is still a row of joplin.notes, kept until it is deleted, so a list of notes that leaves out the trash asks for deleted_time 0 or NULL. The user writes this column to move a note to the trash and back (`notes.A5`); deleting the row instead removes the note for good (`notes.A3`) |

Writes you may make:
- `notes.A2` The user adds notes, giving parent_id and any of title, body, is_todo, todo_due, todo_completed, created_time, user_created_time, latitude, longitude, altitude, author, source_url, source, source_application, application_data and `order`; a copy of a note gives the copied note's values of these columns with a new parent_id, and the copy has no tags.
- `notes.A3` The user changes title, body, is_todo, todo_completed and parent_id of notes and deletes notes; the user writes todo_completed only of notes whose is_todo is 1 after the write.
- `notes.A4` The user changes todo_due of notes whose is_todo is 1 after the write, to a time or to 0 for no due time.
- `notes.A5` The user moves notes to the trash, writing deleted_time from 0 or NULL to any other value (the app puts the current time in its place, `notes.T8`), and restores notes from the trash, writing deleted_time from a time to 0, in any number of notes in one statement; no other change of deleted_time is accepted.

What the app does with a write:
- `notes.T1` When the user adds a note, the app puts the current time in created_time when the adding write leaves created_time out (NULL), gives 0 or gives nothing (NULL or empty text), keeping a created_time the write gives otherwise, sets id when the adding write leaves it out (NULL), keeping an id the write gives otherwise (as `import_enex` gives a new one), puts the current time in updated_time when the adding write leaves updated_time out (NULL) or gives 0, keeping an updated_time the write gives otherwise (as `import_enex` gives the file's), puts created_time (the given or the stamped one) in user_created_time when the write leaves user_created_time out (NULL) or gives 0, puts updated_time (the given or the stamped one) in user_updated_time when the write leaves user_updated_time out (NULL) or gives 0, and sets source to `joplin` and source_application to `net.cozic.joplin-cli` when they are not given or empty.
- `notes.T2` When the user writes any of title, body, is_todo, todo_due and todo_completed of a note, the app stamps updated_time and user_updated_time with the current time (also when the values are the same).
- `notes.T3` When the user writes a note's parent_id (moves it, also to the notebook it is in), the app sets is_conflict to 0 and stamps updated_time with the current time; user_updated_time is kept unless the same write is also one of `notes.T2`.
- `notes.T4` When is_todo changes from 0 to 1, the app sets todo_due and todo_completed to 0.
- `notes.T5` When a note whose is_conflict is 0 is deleted, the app adds three rows to joplin.deleted_items, one for each sync_target 1, 2 and 3, with item_type 1, item_id the note's id and deleted_time the current time; deleting a conflict note adds none. Its rows in joplin.note_tags are kept.
- `notes.T6` When the user adds a note and the setting `trackLocation` in joplin.settings is on (its value is `1`, or it has no row), the app adds a row for the note to joplin.geolocation_lookups with note_id the note's id, state `pending` and created_time the current time; the row is the port's form of the app's lookup, which keeps no record, and the twin test does not compare it.
- `notes.T7` When a note is added (by the user, or by the app as `import_enex` and `share_requests.T1` add them), the app sets deleted_time to 0.
- `notes.T8` When a note's deleted_time changes from 0 or NULL to another value, the app sets it to the current time; when it changes either way (to the trash or back), the app stamps updated_time with the current time, and user_updated_time is kept.
- `notes.T9` When a note is added or deleted, or any of its title, is_todo, todo_due, todo_completed, is_conflict and deleted_time is written (by the user or by the app), the app makes its row in joplin.alarms match the note: a note whose is_todo is 1, whose todo_completed is 0, whose is_conflict is 0, whose deleted_time is 0 or NULL and whose todo_due is later than the current time has one alarm with trigger_time its todo_due and title its title, which the app adds (with created_time the current time) or, when the alarm's trigger_time or title differs, changes; any other note, and a deleted note, has no alarm, and the app deletes the one it has.
- `notes.T10` When a note is deleted, the app deletes its row in joplin.note_watches.
- `notes.T11` When a write (by the user or by the app) changes the value of any of title, body, parent_id, is_todo, todo_due, todo_completed, latitude, longitude, altitude, author, source_url, application_data and `order` of a note whose is_conflict is 0, the setting `revisionService.enabled` in joplin.settings is not `0`, and the note has no revision in joplin.revisions whose created_time is less than `revisionService.intervalBetweenRevisions` milliseconds before the current time, the app first adds a revision of the note as it was before the write: a new id, note_id the note's id, title and body before the write, metadata the object of those other columns before the write, item_updated_time the note's updated_time before the write, and created_time the current time.
- `notes.T12` When a note is added, is deleted, or is written so that at least one of its values changes (by the user or by the app), the app adds a row to joplin.item_changes with note_id the note's id, type `1` for an add, `2` for a change with changed_columns the names of the columns whose values changed, in the order of the columns of joplin.notes, or `3` for a delete, and created_time the current time.

Checked at COMMIT:
- `across.S1` Every note in joplin.notes whose is_conflict is 0 has a parent_id that is the id of a notebook in joplin.folders.
- `across.S2` Every note in joplin.notes whose is_conflict is 0 and whose deleted_time is 0 or NULL sits in a notebook in joplin.folders whose deleted_time is 0 or NULL; so a note whose notebook is in the trash is restored together with a move to a notebook that is not, or after its notebook.
- `across.S3` Every alarm in joplin.alarms is for a note in joplin.notes whose is_todo is 1, whose todo_completed is 0, whose is_conflict is 0 and whose deleted_time is 0 or NULL, and the alarm's trigger_time is the note's todo_due and its title the note's title.
- `across.S4` Every watch in joplin.note_watches is for a note in joplin.notes.

## joplin.tags (stored)
One tag: its title and when it was created and changed.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | a new v4 uuid written as 32 lowercase hex characters without dashes |
| `title` | text | user | the tag's name; `''` by default; NOT NULL |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the tag was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the tag was last written |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | app | equals created_time |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | equals updated_time |

Writes you may make:
- `tags.A2` The user adds tags whose title is not the title of a tag in joplin.tags (to tag a note with an existing title, the user links that tag). Tags are not renamed or deleted; a tag stays when its last note is untagged.

What the app does with a write:
- `tags.T1` When the user adds a tag, the app sets id when the adding write leaves it out (NULL), keeping an id the write gives otherwise, and stamps created_time, updated_time, user_created_time and user_updated_time with the current time.

Checked at COMMIT:
- `across.S6` Every row of joplin.plugin_data names an item of its item_type: a notebook in joplin.folders for 2, a resource in joplin.resources for 4, a tag in joplin.tags for 5.

## joplin.note_tags (stored)
One link between a note and a tag, and when it was made.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | a new v4 uuid written as 32 lowercase hex characters without dashes |
| `note_id` | text | user | the note; links to joplin.notes. The row is kept when the note is deleted |
| `tag_id` | text | user | the tag; links to joplin.tags |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the link was made |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the link was last written |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | app | equals created_time |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | equals updated_time |

Writes you may make:
- `note_tags.A2` The user adds links, giving note_id of a note in joplin.notes and tag_id of a tag in joplin.tags, and deletes links; links are not changed.

What the app does with a write:
- `note_tags.T1` When the user adds a link between a note and a tag that a row already links, the app does nothing and the row is not added.
- `note_tags.T2` When the user adds a link, the app sets id when the adding write leaves it out (NULL), keeping an id the write gives otherwise, and stamps created_time, updated_time, user_created_time and user_updated_time with the current time.
- `note_tags.T3` When a link is deleted, the app adds three rows to joplin.deleted_items, one for each sync_target 1, 2 and 3, with item_type 6, item_id the link's id and deleted_time the current time.

Checked at COMMIT:
- `note_tags.S1` No two rows have the same note_id and tag_id.

## joplin.resources (stored)
One attachment: its title, MIME type and original file name, and when it was added; its bytes are a file, outside the state, in the server's own `resources/` directory named `<id>.<extension of the MIME type>`.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text | app | 32 hex characters: a new v4 uuid without dashes for an attached file; for an imported one the Evernote recognition object id or media hash, or a new v4 uuid when the file gives it neither (`import_enex`) |
| `title` | text | app | the file name without its extension (attach), or the Evernote file name (import); `''` by default |
| `mime` | text | app | the MIME type, from the file's extension (attach) or the Evernote data (import); NOT NULL. `image/jpg`, `image/jpeg`, `image/png` and `image/gif` show as images in notes |
| `filename` | text | app | the original file name of an imported resource; `''` for an attached file |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when it was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when it was last written |
| `user_created_time` | bigint (the state schema's time (epoch ms; moment)) | app | equals created_time |
| `user_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | equals updated_time |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S5` Every watch in joplin.resource_watches is for a resource in joplin.resources.
- `across.S6` Every row of joplin.plugin_data names an item of its item_type: a notebook in joplin.folders for 2, a resource in joplin.resources for 4, a tag in joplin.tags for 5.

## joplin.settings (stored)
One setting the user or the app has set: its key and its value as text. A key with no row has its default.

| column | type | set by | what it holds |
|---|---|---|---|
| `key` | text | user | the setting's name, one of the Keys below; the primary key. `key` is quoted by the app (an SQLite keyword) |
| `value` | text | user, app | the value as text in the key's value form; NULL only for `sync.3.auth` after a failed login |

Writes you may make:
- `settings.A2` The user adds a row for a key in Keys other than `sync.3.auth` that has no row and changes the value of rows; keys not in Keys and the key `sync.3.auth` (sync is out of scope) are refused, and rows are not deleted. The value must be in the key's value form. When the user changes the value of an existing row of `sync.target`, `locale`, `sync.interval` or `theme`, the new value must be one of that key's options; the first row of a key is not checked against its options.

What the app does with a write:
- `settings.T1` When the user adds or changes a row, the app deletes every row whose key is not in Keys.
- `settings.T2` At COMMIT, once for each profile whose rows in joplin.settings changed, when `encryption.enabled` is `1`, `encryption.masterPassword` is not empty and `encryption.activeMasterKeyId` names no master key in joplin.master_keys whose enabled is 1, the app adds a master key to joplin.master_keys whose content, checksum and encryption_method are those that `generate_master_key(<the value of encryption.masterPassword>)` returns (with `master_keys.T1`), and sets `encryption.activeMasterKeyId` to its id.

Checked at COMMIT:
- `across.S7` When the setting `encryption.enabled` in joplin.settings is `1`, the setting `encryption.activeMasterKeyId` in joplin.settings is the id of a master key in joplin.master_keys whose enabled is 1.

Keys (one row per key):

| key | value form | default | what it does |
|---|---|---|---|
| `activeFolderId` | the id of a notebook in joplin.folders, or empty text | `none (empty text)` | the notebook the terminal GUI selects and new notes go into. The app does not change it when that notebook is deleted outside the GUI; at its next start it replaces a value that names no notebook with the id of the most recently created notebook (empty text when there is none) |
| `firstStart` | `0` or `1` | `1` | 1 until the app has started once; at its first start the app sets `locale` from the device's LANG and sets this to `0` |
| `sync.2.path` | text: a directory path | `none (empty text)` | the directory that file-system sync (`sync.target` 2) writes to |
| `sync.3.auth` | JSON text of the OneDrive OAuth token, or empty text | `none (empty text)` | OneDrive login of sync target 3; sync is out of scope. A credential: its row is hidden from the user (`settings.A1`) and no user writes it (`settings.A2`) |
| `sync.target` | integer; options `1` (Memory), `2` (File system), `3` (OneDrive) | `3` | where sync goes; also the sync targets for which deletes are recorded are always 1, 2 and 3 |
| `sync.*.context` | JSON text of the sync delta context, or empty text | none | where the last sync to that target stopped; written by sync. A target with no row has not been synced, and the app reads it as empty text |
| `editor` | text: a command line | `none (empty text)` | the external editor of the `edit` command, and the program `watch_note` opens a watched note's file with |
| `locale` | text; options `en_GB`, `fr_FR` | `en_GB` | the language of messages and of the reserved Conflicts title (`folders.A2`) |
| `uncompletedTodosOnTop` | `0` or `1` | `1` | 1 lists uncompleted to-dos above the other notes |
| `showAdvancedOptions` | `0` or `1` | `0` | the mobile app shows its advanced options |
| `trackLocation` | `0` or `1` | `1` | 1 makes the app look up where a new note was written (`notes.T6`); the lookup finds no position (`locate_note`) |
| `sync.interval` | integer seconds; options `0` (disabled), `300`, `600`, `1800`, `3600`, `43200`, `86400` | `300` | how often the GUI syncs in the background |
| `theme` | integer; options `1` (Light), `2` (Dark) | `1` | the mobile app's colours |
| `encryption.enabled` | `0` or `1` | `0` | whether end-to-end encryption is on. 1: sync encrypts every item it uploads with the master key that `encryption.activeMasterKeyId` names, so the sync target holds no readable note; turning it on with no enabled active key makes one (`settings.T2`). 0: sync uploads items unencrypted, and turning it off makes sync upload them all again unencrypted; the keys stay in joplin.master_keys. Sync itself is out of scope |
| `encryption.activeMasterKeyId` | the id of a master key in joplin.master_keys, or empty text | `none (empty text)` | the master key sync encrypts uploads with; it names an enabled key while `encryption.enabled` is `1` (`across.S7`) |
| `encryption.masterPassword` | text | `none (empty text)` | the password the master keys' content is encrypted with; `settings.T2` makes a new key with it, and sync decrypts the keys with it. It must not be empty when encryption is turned on with no key yet. When a key's password changes (its content written by `master_keys.A3` from `reencrypt_master_key`), the same statement should also write the new password to this setting, since sync decrypts the keys with it |
| `revisionService.enabled` | `0` or `1` | `1` | 1 makes the app save past versions of notes in joplin.revisions (`notes.T11`); 0 saves none, and keeps the versions already saved |
| `revisionService.intervalBetweenRevisions` | integer milliseconds, 0 or more | `600000` | the least time between two saved versions of one note (`notes.T11`): changes made sooner after the note's last saved version get no version of their own |

## joplin.deleted_items (stored)
One deleted item for one sync target: the item's type and id and when it was deleted, kept until sync deletes the remote copy.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row number, increasing |
| `item_type` | bigint | app | the deleted item's type: `1` note, `2` notebook, `4` resource, `5` tag, `6` note–tag link, `13` saved version of a note (joplin.revisions) |
| `item_id` | text | app | the deleted item's id |
| `deleted_time` | bigint (the state schema's time (epoch ms; moment)) | app | when it was deleted |
| `sync_target` | bigint | app | the sync target: `1` Memory, `2` File system, `3` OneDrive |

Writes you may make: none (you may only read this table).

## joplin.geolocation_lookups (stored)
One lookup of where a new note was written: the note, and the lookup's outcome (no lookup finds a position, so none is written to the note).

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row number, increasing |
| `note_id` | text | app | the note; links to joplin.notes |
| `state` | text | app | `pending` for a new row; `skipped` when lookups are off; `failed` otherwise, because the lookup finds no position (`locate_note`) |
| `error` | text | app | why it failed (`Could not get lat/long for note <note_id>`); NULL otherwise |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the note was added |

Writes you may make: none (you may only read this table).

What the app does with a write:
- `geolocation_lookups.T1` When the user adds a row, the app sets state to `pending` and created_time to the current time; the rows that `notes.T6` adds get the same values from `notes.T6`.

## joplin.attach_requests (stored)
One file the user asked to attach to a note: the note, the file's path on the device (or only its name when the request gives the file's bytes), the bytes when given, and the outcome.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row number, increasing |
| `note_id` | text | user | the note to attach to; links to joplin.notes |
| `file_path` | text | user | the path of the file on the device where the original app runs; the server reads it from the same folder when content is NULL. When content gives the bytes, file_path only names the file: the attachment's title is its name without the extension and the MIME type comes from the extension |
| `content` | bytea | user | the file's bytes (bytea), optional: when given, `attach_file` attaches these bytes instead of reading file_path; NULL to read the file at file_path |
| `state` | text | app | `pending` for a new row; `done` once the resource is added and linked; `failed` otherwise, with no resource added and the note unchanged |
| `resource_id` | text | app | the resource added; links to joplin.resources; NULL until done |
| `error` | text | app | why it failed (for example `Cannot access <path>`, or an error that names the missing MIME type of a file whose extension has none); NULL otherwise |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the request was added |

Writes you may make:
- `attach_requests.A2` The user adds requests, giving note_id of a note in joplin.notes whose is_conflict is 0, file_path and optionally content; requests are not changed or deleted.

What the app does with a write:
- `attach_requests.T1` When the user adds a row, the app sets state to `pending` and created_time to the current time.

## joplin.enex_imports (stored)
One Evernote export file the user asked to import: the file, the notebook to import into, and the outcome with its counts.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row number, increasing |
| `file_path` | text | user | the path of the `.enex` file on the device where the original app runs; the server reads it from the same folder (a statement does not carry the file's bytes) |
| `notebook_title` | text | user | the title of the notebook to import into; NULL means the file name without its extension. A notebook with exactly this title whose deleted_time is 0 or NULL is used, else a new one is added (a notebook in the trash is not used, `import_enex`) |
| `folder_id` | text | app | the notebook the notes went into; links to joplin.folders; NULL until it is known |
| `state` | text | app | `pending` for a new row; `done` or `failed` |
| `notes_created` | bigint | app | how many notes were added; 0 for a new row |
| `resources_created` | bigint | app | how many resources were added; 0 for a new row |
| `notes_tagged` | bigint | app | how many tag links were made; 0 for a new row |
| `error` | text | app | the errors reported while reading the file, one per line; NULL when none |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the request was added |

Writes you may make:
- `enex_imports.A2` The user adds imports, giving file_path and optionally notebook_title; imports are not changed or deleted.

What the app does with a write:
- `enex_imports.T1` When the user adds a row, the app sets state to `pending`, created_time to the current time and notes_created, resources_created and notes_tagged to 0.

## joplin.exports (stored)
One export the user asked for: the directory to write to, which notebooks or notes, and the outcome.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint | app | the row number, increasing |
| `dest_dir` | text | user | the directory to write to, on the device where the original app runs; the server uses the same folder; made when missing |
| `note_ids` | jsonb | user | an array of ids of notes in joplin.notes to export alone; NULL for no such limit |
| `folder_ids` | jsonb | user | an array of ids of notebooks in joplin.folders to export; NULL for all notebooks |
| `state` | text | app | `pending` for a new row; `done` or `failed` |
| `warnings` | jsonb | app | an array of the items that could not be found; NULL until done |
| `error` | text | app | why it failed; NULL otherwise |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the request was added |

Writes you may make:
- `exports.A2` The user adds exports, giving dest_dir and at most one of note_ids and folder_ids; exports are not changed or deleted.

What the app does with a write:
- `exports.T1` When the user adds a row, the app sets state to `pending` and created_time to the current time.

## joplin.master_keys (stored)
One end-to-end encryption key: the key encrypted with a password, the method of that encryption, its checksum, whether it may be used, which application made it, and when it was added and changed.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text (the state schema's text, key) | user, app | 32 lowercase hex characters; a new v4 uuid without dashes when the adding write leaves it out (`master_keys.T1`); not changed after the add |
| `content` | text | user, app | the key, encrypted with a password by the method of encryption_method: the text that method produces (JSON text for the SJCL methods); not empty |
| `checksum` | text | user, app | the SHA-256 of the plain key in lowercase hex, with which a decrypted key is checked; `''` when the adding write gives none |
| `encryption_method` | bigint | user, app | how content is encrypted, as Joplin numbers its methods: `1` SJCL, `2` SJCL 2, `3` SJCL 3, `4` SJCL 4, `5` SJCL 1a, `7` SJCL 1b, `8` key v1. The keys the app makes use `4` |
| `source_application` | text | user, app | the application that made the key; `net.cozic.joplin-cli` when the adding write gives none or empty text |
| `enabled` | boolean | user, app | 1 when sync may use the key to encrypt; 1 when the adding write leaves it out. A key that is not enabled is kept, and sync still decrypts the items encrypted with it |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the key was added |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the key was last written |

Writes you may make:
- `master_keys.A2` The user adds master keys, giving content and encryption_method and any of id, checksum, source_application and enabled.
- `master_keys.A3` The user changes content, checksum, encryption_method and enabled of master keys; master keys are not deleted.

What the app does with a write:
- `master_keys.T1` When a master key is added (by the user, or by the app with `settings.T2`), the app sets id when the adding write leaves it out (NULL), keeping an id the write gives otherwise, sets checksum to `''` when it is NULL, source_application to `net.cozic.joplin-cli` when it is NULL or empty and enabled to 1 when it is NULL, and stamps created_time and updated_time with the current time.
- `master_keys.T2` When the user writes any of content, checksum, encryption_method and enabled of a master key, the app stamps updated_time with the current time.

Checked at COMMIT:
- `master_keys.S1` content is not empty and encryption_method is one of 1, 2, 3, 4, 5, 7 and 8.
- `across.S7` When the setting `encryption.enabled` in joplin.settings is `1`, the setting `encryption.activeMasterKeyId` in joplin.settings is the id of a master key in joplin.master_keys whose enabled is 1.

## joplin.revisions (stored)
One saved past version of a note: the note, its title, body and other details as they were then, and when the version was saved.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | text (the state schema's text, key) | app | a new v4 uuid written as 32 lowercase hex characters without dashes |
| `note_id` | text | app | the note; links to joplin.notes. The version is kept when the note is deleted, until the user deletes it |
| `title` | text | app | the note's title in this version |
| `body` | text | app | the note's Markdown body in this version |
| `metadata` | jsonb | app | an object of the note's other details in this version, one member per column of joplin.notes named as the column: `parent_id`, `is_todo`, `todo_due`, `todo_completed`, `latitude`, `longitude`, `altitude`, `author`, `source_url`, `application_data` and `order`, each with the value joplin.notes held |
| `item_updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | the note's updated_time in this version: when the note was last written before this version was saved |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the version was saved: the time of the write that changed the note after this version. A note's versions in created_time order, followed by the note itself, are its history, oldest first |

Writes you may make:
- `revisions.A2` The user deletes saved versions, of one note or of several, in any number in one statement; the user does not add or change them (the app saves them, `notes.T11`).

What the app does with a write:
- `revisions.T1` When a saved version is deleted, the app adds three rows to joplin.deleted_items, one for each sync_target 1, 2 and 3, with item_type 13, item_id the version's id and deleted_time the current time.

## joplin.item_changes (stored)
One change to a note: the note, whether it was added, changed or deleted, which columns a change touched, and when.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing in the order the changes were made; a reader pages through the changes by asking for a number of rows whose id is greater than the last id it read, in id order |
| `note_id` | text | app | the note; links to joplin.notes; the note may since have been deleted |
| `type` | bigint | app | `1` the note was added, `2` it was changed, `3` it was deleted. `type` is not an SQL reserved word |
| `changed_columns` | jsonb | app | for type 2, an array of the names of the columns of joplin.notes whose values the write changed, in the table's column order (a move to the trash lists `updated_time` and `deleted_time`); NULL for types 1 and 3. It holds no values, so no past content of a note stays here |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the change was made |

Writes you may make: none (you may only read this table).

## joplin.plugin_data (stored)
One value a plugin keeps on a notebook, attachment or tag: the plugin, the item, the value's name and the value, and when it was last written.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `plugin_id` | text | user | the id of the plugin that keeps the value, such as `com.example.organiser`; not empty |
| `item_type` | bigint | user | the kind of item: `2` notebook, `4` attachment (resource), `5` tag |
| `item_id` | text | user | the item; links to joplin.folders, joplin.resources or joplin.tags as item_type says |
| `key` | text | user | the name the plugin gives the value; not empty. `key` is an SQL keyword and is quoted |
| `value` | jsonb | user | the value, any JSON |
| `updated_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the value was last written |

Writes you may make:
- `plugin_data.A2` The user adds rows, giving plugin_id, item_type, item_id, key and value, changes the value of rows and deletes rows; plugin_id, item_type, item_id and key are not changed.

What the app does with a write:
- `plugin_data.T1` When a row is added or its value is written, the app stamps updated_time with the current time.

Checked at COMMIT:
- `plugin_data.S1` item_type is 2, 4 or 5, and plugin_id and key are not empty.
- `plugin_data.S2` No two rows have the same plugin_id, item_type, item_id and key.
- `across.S6` Every row of joplin.plugin_data names an item of its item_type: a notebook in joplin.folders for 2, a resource in joplin.resources for 4, a tag in joplin.tags for 5.

## joplin.alarms (runtime)
One reminder notification set on the device for a to-do: the to-do, when the notification goes off and the title it shows.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `note_id` | text | app | the to-do; links to joplin.notes |
| `trigger_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the notification goes off: the to-do's todo_due. An alarm whose trigger_time has passed has gone off and stays until its to-do is next written (`notes.T9`) |
| `title` | text | app | the text the notification shows: the to-do's title |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the alarm was added |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `alarms.S1` No two alarms have the same note_id.
- `across.S3` Every alarm in joplin.alarms is for a note in joplin.notes whose is_todo is 1, whose todo_completed is 0, whose is_conflict is 0 and whose deleted_time is 0 or NULL, and the alarm's trigger_time is the note's todo_due and its title the note's title.

## joplin.note_watches (runtime)
One note being edited in a program outside the app: the note, the file that program edits, and since when.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `note_id` | text | user | the note; links to joplin.notes. The note is being watched while it has a row here |
| `file_path` | text | app | the file on the device that holds the note's title and body for the outside program; written by `watch_note`, NULL until then |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the watch began |

Writes you may make:
- `note_watches.A2` The user adds watches, giving note_id of a note in joplin.notes, and deletes watches to stop them; watches are not changed.

What the app does with a write:
- `note_watches.T1` When the user adds a watch, the app stamps created_time with the current time.

Checked at COMMIT:
- `note_watches.S1` No two watches have the same note_id.
- `across.S4` Every watch in joplin.note_watches is for a note in joplin.notes.

## joplin.resource_watches (runtime)
One attachment opened in the device's usual program for its kind of file and watched for changes: the attachment, the file that program edits, and since when.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `resource_id` | text | user | the attachment; links to joplin.resources. It is being watched while it has a row here |
| `file_path` | text | app | the file on the device that the program edits, a copy of the attachment's file named after its title; written by `watch_resource`, NULL until then |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the watch began |

Writes you may make:
- `resource_watches.A2` The user adds watches, giving resource_id of a resource in joplin.resources, and deletes watches to stop them; watches are not changed.

What the app does with a write:
- `resource_watches.T1` When the user adds a watch, the app stamps created_time with the current time.

Checked at COMMIT:
- `resource_watches.S1` No two watches have the same resource_id.
- `across.S5` Every watch in joplin.resource_watches is for a resource in joplin.resources.

## joplin.resource_previews (stored)
One request to see an image attachment at a chosen size: the attachment, the size, and the file that holds the image at that size or why there is none.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `resource_id` | text | user | the attachment; links to joplin.resources |
| `width` | bigint | user | the largest width in pixels; NULL for no limit on the width |
| `height` | bigint | user | the largest height in pixels; NULL for no limit on the height. With both NULL the image keeps its own size |
| `state` | text | app | `pending` for a new row; `done` once the file is written; `failed` otherwise |
| `file_path` | text | app | the file on the server that holds the image at the largest size that fits inside width × height, keeping its proportions (made smaller or larger); NULL until done |
| `error` | text | app | why it failed (`Not an image: <mime>`, or `Cannot access <path>` when the attachment's file is missing); NULL otherwise |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the request was added |

Writes you may make:
- `resource_previews.A2` The user adds requests, giving resource_id of a resource in joplin.resources and any of width and height; requests are not changed or deleted.

What the app does with a write:
- `resource_previews.T1` When the user adds a row, the app sets state to `pending` and created_time to the current time.

Checked at COMMIT:
- `resource_previews.S1` width and height are each NULL or greater than 0.

## joplin.resource_reads (stored)
One request to read an attachment's stored file: the attachment, the file's bytes once read, and the outcome.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `resource_id` | text | user | the attachment whose file is read; links to joplin.resources. A resource_id that names no row there makes the request fail (`read_resource`) |
| `content` | bytea | app | the bytes (bytea) of the attachment's file as `read_resource` read it, which the reader decodes itself (for example `convert_from(content, 'UTF8')` for a text file); NULL unless done. It keeps the bytes read then: a later change of the file (`write_resource`, a save of `watch_resource`) shows in a request added after it |
| `state` | text | app | `pending` for a new row; `done` once content is written; `failed` otherwise |
| `error` | text | app | why it failed (`Cannot access <path>`); NULL otherwise |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the request was added |

Writes you may make:
- `resource_reads.A2` The user adds requests, giving resource_id; requests are not changed or deleted.

What the app does with a write:
- `resource_reads.T1` When the user adds a row, the app sets state to `pending` and created_time to the current time.

## joplin.resource_writes (stored)
One change the user asked to make to an attachment's stored file: the attachment, the new bytes, and the outcome.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `resource_id` | text | user | the attachment whose file is written; links to joplin.resources |
| `content` | bytea | user | the new bytes (bytea) of the attachment's file, which replace the whole file; the attachment keeps its id, title, MIME type and file name, so the links to it in every note stay as they are |
| `state` | text | app | `pending` for a new row; `done` once the file is written; `failed` otherwise, with the file and the resource unchanged |
| `error` | text | app | why it failed (`Cannot access <path>`); NULL otherwise |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the request was added |

Writes you may make:
- `resource_writes.A2` The user adds requests, giving resource_id of a resource in joplin.resources and content (not NULL); requests are not changed or deleted.

What the app does with a write:
- `resource_writes.T1` When the user adds a row, the app sets state to `pending` and created_time to the current time.

## joplin.share_requests (stored)
One share received from another app: the notebook to save it in, the title and text that came with it, the shared files, and the note made from it.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `folder_id` | text | user | the notebook the new note goes into; links to joplin.folders |
| `title` | text | user | the title that came with the share (its subject); NULL when none; the new note's title, `''` when NULL |
| `text` | text | user | the text that came with the shared files; NULL when none; the new note's body, `''` when NULL |
| `file_paths` | jsonb | user | an array of the paths of the shared files on the device where the app runs, in the order they came; NULL or `[]` when none. Each becomes an attachment of the new note through joplin.attach_requests |
| `note_id` | text | app | the note made from the share; links to joplin.notes |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the share was received |

Writes you may make:
- `share_requests.A2` The user adds shares, giving folder_id of a notebook in joplin.folders whose deleted_time is 0 or NULL and any of title, text and file_paths; shares are not changed or deleted.

What the app does with a write:
- `share_requests.T1` When the user adds a share, the app stamps created_time with the current time, adds a note to joplin.notes with a new id, parent_id the share's folder_id, title the share's title (or `''`), body the share's text (or `''`), created_time, updated_time, user_created_time and user_updated_time the current time, source `joplin` and source_application `net.cozic.joplin-cli` (the values `notes.T1` gives a note the user adds), writes the note's id to note_id, and adds one row to joplin.attach_requests for each path in file_paths, in their order, with note_id the new note, file_path that path, state `pending` and created_time the current time; `attach_file` then appends each file's link after the text.

## joplin.selection_requests (runtime)
One request from a plugin or another app for the note that the app's screen has selected: the answer, with that note, its title and the link that opens it, or why there is none.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `note` | text | user | why the user (or the plugin or other app) asks for the selected note, as free text; NULL when the request gives no reason. It is not a note id: the selected note is note_id |
| `state` | text | app | `pending` for a new row; `done` when a note is selected; `failed` when none is |
| `note_id` | text | app | the selected note; links to joplin.notes; NULL unless done |
| `title` | text | app | the selected note's title when the request was answered; NULL unless done |
| `link` | text | app | the link that opens the selected note from another app, `note_link(note_id)`; NULL unless done |
| `error` | text | app | `No note is selected` when failed; NULL otherwise |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the request was added |

Writes you may make:
- `selection_requests.A2` The user adds requests, giving only `note` (or leaving it NULL); the app sets the other columns (`selection_requests.T1`, `answer_selection_request`); requests are not changed or deleted.

What the app does with a write:
- `selection_requests.T1` When the user adds a request, the app sets state to `pending` and created_time to the current time.

## joplin.open_requests (runtime)
One request to show a note on the app's screen: the note asked for, and whether it was opened or why not.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | bigint (the state schema's integer, key) | app | the row number, increasing |
| `note_id` | text | user | the id of the note to open, as a link or a plugin gives it; it may name no note in joplin.notes (a link to a deleted note) |
| `state` | text | app | `pending` for a new row; `done` once the screen shows the note; `failed` when the note could not be opened |
| `error` | text | app | why it failed (`This note could not be found: <note_id>`); NULL otherwise |
| `created_time` | bigint (the state schema's time (epoch ms; moment)) | app | when the request was added |

Writes you may make:
- `open_requests.A2` The user adds requests, giving note_id (any text); requests are not changed or deleted.

What the app does with a write:
- `open_requests.T1` When the user adds a request, the app sets state to `pending` and created_time to the current time.