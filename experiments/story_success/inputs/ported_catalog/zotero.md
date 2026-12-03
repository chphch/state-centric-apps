# How the assistant reads and changes zotero
You read and change zotero's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `zotero.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone UTC, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A trigger that begins "At COMMIT" runs when you COMMIT, once for each unit your transaction changed, before the state constraints are checked: what it writes is not there yet in the middle of the transaction.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).

SQL functions you may call in a statement:
- `zotero_note_to_title(note)`: the title of a note: first trims `note` as HTML (JavaScript `\s` removed at both ends, before any unescaping, so whitespace that unescaping later exposes stays), then, when it contains a `<` or a `&`, unescapes it to plain text, then takes its first 80 characters (`MAX_TITLE_LENGTH`) and cuts them before the first line feed. In Firefox 12 and later the unescaping is the `textContent` of the HTML parsed into a `<div>`: tags removed and entities decoded, with a line feed only where the HTML text itself has one (`<br>` and paragraph ends add none), and every run of two or more spaces made one space; before Firefox 12 it is Firefox's `nsIScriptableUnescapeHTML.unescape`, whose output the repository does not show. Called by `itemNotes.T1`.
- `zotero_str_to_multipart(text)`: the stored form of a date field: parses the date the user wrote (`Zotero.Date.strToDate`, e.g. `March 5, 2004`, `2004-03-05`, `5/3/04`, `Spring 2004`) and returns `YYYY-MM-DD ` + the text, with 0000, 00 and 00 for a year, month or day it does not find; `''` for empty text. Agent statements use it to write a date field so that it meets `across.S3`.
- `zotero_search_condition_ok(condition, operator)`: true when the part of `condition` before any `/` is a search condition 3.0.8 knows (the special and standard conditions and every field name of zotero.fields as a `field`, `datefield` or `numberfield` alias) and `operator` is one that condition takes, or the condition takes no operators and `operator` is NULL. Called by `savedSearchConditions.S2`.

# The tables
## zotero.items (stored)
One item of a library — a regular item (book, journal article, web page, …), a note or an attachment: its type, its library, its key, and when it was added and last modified.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | app | the item; a new item gets an id no item uses (not necessarily the lowest one; rows are told apart by their natural keys, not by id) |
| `itemTypeID` | bigint | user | its item type; links to zotero.itemTypes. 1 is a note, 14 an attachment, every other type a regular item |
| `dateAdded` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it was added, as `YYYY-MM-DD HH:MM:SS`; the app fills the transaction's time when the insert leaves it empty |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it was last changed, as `YYYY-MM-DD HH:MM:SS`; the app stamps it (`items.T1`, `items.T4`, `creators.T2`, `creatorData.T1`) unless the user's statement sets it |
| `clientDateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when this profile last changed the item, as `YYYY-MM-DD HH:MM:SS`; the app stamps it whenever it stamps dateModified, also when the user set dateModified |
| `libraryID` | bigint | user | its library: NULL is the user's own library ("My Library"); otherwise a group library, and then it links to zotero.libraries. It does not change after the item is added |
| `key` | text | app | 8 random characters from `23456789ABCDEFGHIJKMNPQRSTUVWXTZ`; unique within a library (the DB rejects a second item with the same libraryID and key; in the user's library, where libraryID is NULL, the DB does not check). The item's URI is `http://zotero.org/` + its library path + `/items/` + key, where the library path is `users/<value of the settings row ('account','userID')>` for the user's library when that row exists, else `users/local/<value of ('account','localUserKey')>`, and `groups/<zotero.groups.groupID>` for a group library. `key` is an SQL keyword |

Writes you may make:
- `items.A2` The user adds items to an editable library: the user's library, or a group library whose zotero.groups row has editable 1.
- `items.A3` The user changes itemTypeID, dateAdded and dateModified of items in an editable library; itemTypeID changes only from one regular type to another (never to or from 1 or 14). libraryID and key are fixed once the item is added.
- `items.A4` The user deletes items of any library, a read-only group library included (deleting is not a save, so it needs no editable library); this erases them for good (putting an item in the trash is adding its zotero.deletedItems row).

What the app does with a write:
- `items.T1` When an item is added, the app gives it its key and sets dateAdded and dateModified to the transaction's time where the insert left them empty, and clientDateModified to the transaction's time.
- `items.T2` When an item's itemTypeID changes, the app moves its fields to the new type: each zotero.itemData row whose field zotero.itemTypeFields does not list for the new type is deleted, and when zotero.baseFieldMappings maps that field and the new type to the same base field, the value goes to the new type's field instead (for example `publisher` ↔ `label`); going from book (2) to bookSection (3) the title moves to bookTitle and shortTitle is deleted, going from bookSection to book bookTitle becomes the title when there is no title and shortTitle is deleted. Each zotero.itemCreators row whose creatorTypeID zotero.itemTypeCreatorTypes does not list for the new type gets the new type's primary creator type when it had the old type's primary creator type, and contributor (2) otherwise.
- `items.T3` When an item is deleted, the app also deletes: its child notes and attachments (the zotero.itemNotes and zotero.itemAttachments rows whose sourceItemID is the item, trashed or not), each as an item deletion; its zotero.collectionItems rows, stamping dateModified and clientDateModified of each of those collections with the transaction's time; its zotero.itemData, zotero.itemCreators, zotero.itemTags, zotero.itemNotes, zotero.itemAttachments, zotero.deletedItems, zotero.annotations, zotero.highlights and zotero.groupItems rows; the zotero.itemSeeAlso rows from it and to it; for an attachment its zotero.fulltextItems and zotero.fulltextItemWords rows; and every zotero.relations row whose subject or object begins with the item's URI, except rows whose predicate is `dc:isReplacedBy`. It adds the syncDeleteLog row of `syncDeleteLog.T1` for the item and for each relation it deleted, and for an attachment whose linkMode is not 3 it adds a zotero.file_tasks row of kind `delete` with the item's key. The item's tags, creators and field values stay (zotero.tags, zotero.creators, zotero.itemDataValues rows).
- `items.T4` At COMMIT, once for each item whose rows in zotero.items (a column other than dateModified and clientDateModified), zotero.itemData, zotero.itemCreators, zotero.itemNotes, zotero.itemAttachments (a column other than syncState, storageModTime and storageHash), zotero.deletedItems or zotero.itemSeeAlso (rows whose itemID is the item) changed, when the item still exists, was not added in this transaction and the change was not made by `items.T3`, the app sets its clientDateModified to the transaction's time, and its dateModified too unless a statement of this transaction set that item's dateModified. Tags and collection membership do not change these times.
- `items.T5` When an item whose libraryID is empty (the user's library) is deleted, and settings has neither ('account','userID') nor ('account','localUserKey'), the app first adds ('account','localUserKey', 8 random characters from `0123456789ABCDEFGHIJKLMNOPQRSTUVWXTZabcdefghiklmnopqrstuvwxyz`) to zotero.settings.

Checked at COMMIT:
- `across.S1` Every zotero.itemData row's fieldID is a field that zotero.itemTypeFields lists for the itemTypeID of its item in zotero.items.
- `across.S4` Every zotero.items row of type 1 (note) has a zotero.itemNotes row, and every row of type 14 (attachment) has a zotero.itemAttachments row; a zotero.itemNotes row belongs to an item of type 1 or 14 and a zotero.itemAttachments row to an item of type 14.
- `across.S5` A zotero.itemNotes sourceItemID is set only for a note item (zotero.items type 1), and the parent named by a zotero.itemNotes or zotero.itemAttachments sourceItemID is a regular item (zotero.items type neither 1 nor 14) of the same library as the child.
- `across.S7` A zotero.itemCreators row joins a regular item (zotero.items type neither 1 nor 14) and a zotero.creators row of the same library.
- `across.S8` A zotero.itemTags row joins a zotero.items row and a zotero.tags row of the same library, and a zotero.itemSeeAlso row joins two zotero.items rows of the same library.
- `across.S9` A zotero.collectionItems row joins a zotero.collections row and a zotero.items row of the same library, and that item is not a child (it has no zotero.itemNotes or zotero.itemAttachments row with a sourceItemID).

## zotero.itemDataValues (stored)
One distinct field value, shared by every zotero.itemData row that has that value.

| column | type | set by | what it holds |
|---|---|---|---|
| `valueID` | bigint | app | the value; a new value gets an id no value uses (not necessarily the lowest one) |
| `value` | text | user | the value text; unique (the DB rejects a second row with the same value, so a statement reuses the existing row). It is text in the port: a statement writes and compares `'745'`, not `745`. The app itself stores a value as an SQLite integer exactly when the text matches `^[1-9][0-9]*$` and is below 2^53 (so `'0'`, `'007'`, `'1.5'` and `'-3'` stay text), and the mirror restores that on push. `value` is an SQL keyword |

Writes you may make:
- `itemDataValues.A2` The user adds values and deletes values that no zotero.itemData row uses; values are never changed.

Checked at COMMIT:
- `across.S2` The zotero.itemDataValues value of every zotero.itemData row is not empty and has no surrounding whitespace, and contains no line break unless the zotero.itemData fieldID is 90 (abstractNote) or 22 (extra). Whitespace here is the set that ECMAScript's `trim()` removes: space, tab, vertical tab, form feed, the line terminators (line feed, carriage return, U+2028, U+2029), no-break space, the byte order mark U+FEFF and the other Unicode space separators; not PostgreSQL's `\s`.
- `across.S3` For a zotero.itemData row with fieldID 14 (date), 52 (issueDate), 96 (dateDecided), 100 (dateEnacted) or 121 (filingDate), its zotero.itemDataValues value begins with an SQL date `YYYY-MM-DD` (year 0000–9999, month 00–12, day 00–31, zero meaning unknown) followed by a space and the date as the user wrote it (`zotero_str_to_multipart` makes this form; for filingDate the app's `setField` makes it when the field is given by name, and SQLite has no trigger for it); for fieldID 27 (accessDate) the value is `YYYY-MM-DD` or `YYYY-MM-DD HH:MM:SS` in UTC, with an optional `-` before the year, month 01–12, day 01–31 (no `00`), hours 00–23, minutes and seconds 00–59.

## zotero.itemData (stored)
One field value of one item: the item, the field and the value.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the item; links to zotero.items |
| `fieldID` | bigint | user | the field; links to zotero.fields. (itemID, fieldID) is the key: an item has at most one value per field (the DB rejects a second) |
| `valueID` | bigint | user | the value; links to zotero.itemDataValues. An empty field has no row: setting a field to empty deletes its row |

Writes you may make:
- `itemData.A2` The user adds, changes (valueID) and deletes field values of items in an editable library (see `items.A2`).

Checked at COMMIT:
- `across.S1` Every zotero.itemData row's fieldID is a field that zotero.itemTypeFields lists for the itemTypeID of its item in zotero.items.
- `across.S2` The zotero.itemDataValues value of every zotero.itemData row is not empty and has no surrounding whitespace, and contains no line break unless the zotero.itemData fieldID is 90 (abstractNote) or 22 (extra). Whitespace here is the set that ECMAScript's `trim()` removes: space, tab, vertical tab, form feed, the line terminators (line feed, carriage return, U+2028, U+2029), no-break space, the byte order mark U+FEFF and the other Unicode space separators; not PostgreSQL's `\s`.
- `across.S3` For a zotero.itemData row with fieldID 14 (date), 52 (issueDate), 96 (dateDecided), 100 (dateEnacted) or 121 (filingDate), its zotero.itemDataValues value begins with an SQL date `YYYY-MM-DD` (year 0000–9999, month 00–12, day 00–31, zero meaning unknown) followed by a space and the date as the user wrote it (`zotero_str_to_multipart` makes this form; for filingDate the app's `setField` makes it when the field is given by name, and SQLite has no trigger for it); for fieldID 27 (accessDate) the value is `YYYY-MM-DD` or `YYYY-MM-DD HH:MM:SS` in UTC, with an optional `-` before the year, month 01–12, day 01–31 (no `00`), hours 00–23, minutes and seconds 00–59.

## zotero.itemNotes (stored)
The note of a note item, or the embedded note of an attachment item: its HTML text, its title, and for a note its parent item.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the note or attachment item; links to zotero.items |
| `sourceItemID` | bigint | user | for a child note, its parent item; links to zotero.items. NULL for a standalone note and always NULL in an attachment's row (an attachment's parent is in zotero.itemAttachments) |
| `note` | text | user, app | the note as HTML, wrapped in `<div class="zotero-note znv1">…</div>` or kept in a wrapper `<div class="zotero-note znv` + a number + `">` it already has (`itemNotes.T1`); an empty note is the bare wrapper |
| `title` | text | app | the note's title: `zotero_note_to_title` of the note; `''` for an empty note |

Writes you may make:
- `itemNotes.A2` The user adds the itemNotes row of a note item, and of an attachment item to give it an embedded note, in an editable library (see `items.A2`); changes note, and for a note item sourceItemID; does not delete rows (they go with their item).

What the app does with a write:
- `itemNotes.T1` When a note is written, the app trims surrounding whitespace and sets title to `zotero_note_to_title` of the note as written; it wraps the note in `<div class="zotero-note znv1">` … `</div>` unless the note is already wrapped, and the test differs by path: the itemNotes row added together with a new item (a new note, or a new attachment with an embedded note) is left unwrapped when it only starts with `<div class="zotero-note znv` + a number + `">`, while a note written to an existing item (a changed note, or the row added to give an existing attachment an embedded note) is left unwrapped only when the whole note matches `^<div class="zotero-note znv[0-9]+">[\s\S]*</div>$`.
- `itemNotes.T2` When a note's sourceItemID changes from NULL to an item and the same statement does not change the note text, the app moves the note's zotero.collectionItems rows to the new parent (a row of a collection that already holds the parent replaces the parent's row, keeping the moved row's orderIndex) and stamps dateModified and clientDateModified of those collections with the current time of the clock (SQLite's `CURRENT_TIMESTAMP`, not the transaction's time); when the same statement also changes the note text, the app deletes the note's zotero.collectionItems rows instead, without stamping the collections, and the parent joins none of them.

Checked at COMMIT:
- `across.S4` Every zotero.items row of type 1 (note) has a zotero.itemNotes row, and every row of type 14 (attachment) has a zotero.itemAttachments row; a zotero.itemNotes row belongs to an item of type 1 or 14 and a zotero.itemAttachments row to an item of type 14.
- `across.S5` A zotero.itemNotes sourceItemID is set only for a note item (zotero.items type 1), and the parent named by a zotero.itemNotes or zotero.itemAttachments sourceItemID is a regular item (zotero.items type neither 1 nor 14) of the same library as the child.
- `across.S9` A zotero.collectionItems row joins a zotero.collections row and a zotero.items row of the same library, and that item is not a child (it has no zotero.itemNotes or zotero.itemAttachments row with a sourceItemID).

## zotero.itemAttachments (stored)
The attachment data of an attachment item: its parent, how its file or link is kept, its MIME type, charset and path, and the state of its file on the sync server.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the attachment item; links to zotero.items |
| `sourceItemID` | bigint | user | the parent item; links to zotero.items. NULL for a standalone attachment |
| `linkMode` | bigint | user | 0 imported file, 1 imported URL (snapshot), 2 linked file, 3 linked URL |
| `mimeType` | text | user, app | the MIME type, e.g. `application/pdf`; NULL when unknown (`itemAttachments.T1`); an `import` file task fills it from the file when it is NULL |
| `charsetID` | bigint | user, app | the text charset; links to zotero.charsets; NULL when unknown. No file task writes it (the app detects a text file's charset only while indexing it in the background, which the port does not do) |
| `path` | text | user, app | for linkMode 0 and 1 `storage:` + the file name inside the item's directory `storage/<key>/` of the Zotero data directory; for linkMode 2 the file's absolute path; NULL for linkMode 3 and when no file is kept. `import` and `rename` file tasks write it |
| `originalPath` | text | app | not written by 3.0.8; NULL |
| `syncState` | bigint | user, app | state of the file on the file-sync server: 0 to upload (a new attachment), 1 to download, 2 in sync, 3 force upload, 4 force download. A `rename` file task sets 0 |
| `storageModTime` | bigint (the state schema's time (epoch ms; moment)) | app | modification time of the file last synced; NULL until file sync sets it |
| `storageHash` | text | app | MD5 (32 hex characters) of the file last synced; NULL until file sync sets it; a `rename` file task clears it |

Writes you may make:
- `itemAttachments.A2` The user adds the itemAttachments row of an attachment item in an editable library (see `items.A2`); in a group library linkMode 0 and 1 also need filesEditable 1 in its zotero.groups row, and linkMode 2 is not allowed.
- `itemAttachments.A3` For attachments the user may add (`itemAttachments.A2`), the user changes sourceItemID, linkMode, mimeType, charsetID and path (path only when linkMode is not 3), and syncState only of linkMode 0 and 1 and only to 0, 1 or 2; rows are not deleted (they go with their item).

What the app does with a write:
- `itemAttachments.T1` When mimeType or path is written as `''`, the app stores NULL; a new row without syncState gets 0.
- `itemAttachments.T2` When an attachment's sourceItemID changes from NULL to an item and the same statement does not change its linkMode, mimeType, charsetID, path or syncState, the app moves the attachment's zotero.collectionItems rows to the new parent (a row of a collection that already holds the parent replaces the parent's row, keeping the moved row's orderIndex) and stamps dateModified and clientDateModified of those collections with the current time of the clock (SQLite's `CURRENT_TIMESTAMP`, not the transaction's time); when the same statement also changes one of those columns, the app deletes the attachment's zotero.collectionItems rows instead, without stamping the collections, and the parent joins none of them.
- `itemAttachments.T3` At COMMIT, once for each attachment whose rows in zotero.itemAttachments changed, when this transaction added it with linkMode 1 (imported URL) or 3 (linked URL) and it has no accessDate (fieldID 27) row in zotero.itemData, the app adds that row, holding the time of the transaction as `YYYY-MM-DD HH:MM:SS` (the app's `CURRENT_TIMESTAMP`; it uses the zotero.itemDataValues row that holds that text, or adds one).

Checked at COMMIT:
- `itemAttachments.S1` linkMode is 0, 1, 2 or 3 and syncState is 0 to 4.
- `itemAttachments.S2` A linkMode 3 attachment has no path, and the path of a linkMode 0 or 1 attachment, when it has one, starts with `storage:`.
- `across.S4` Every zotero.items row of type 1 (note) has a zotero.itemNotes row, and every row of type 14 (attachment) has a zotero.itemAttachments row; a zotero.itemNotes row belongs to an item of type 1 or 14 and a zotero.itemAttachments row to an item of type 14.
- `across.S5` A zotero.itemNotes sourceItemID is set only for a note item (zotero.items type 1), and the parent named by a zotero.itemNotes or zotero.itemAttachments sourceItemID is a regular item (zotero.items type neither 1 nor 14) of the same library as the child.
- `across.S6` A zotero.itemAttachments charsetID is NULL or a zotero.charsets row.
- `across.S9` A zotero.collectionItems row joins a zotero.collections row and a zotero.items row of the same library, and that item is not a child (it has no zotero.itemNotes or zotero.itemAttachments row with a sourceItemID).

## zotero.creatorData (stored)
One set of name data that creators point to: first name, last name, short name, whether the name is one field, and birth year.

| column | type | set by | what it holds |
|---|---|---|---|
| `creatorDataID` | bigint | app | the name data; a new row gets an id no row uses (not necessarily the lowest one) |
| `firstName` | text | user | the first name; `''` when none |
| `lastName` | text | user | the last name, or the whole name when fieldMode is 1; `''` when none |
| `shortName` | text | user | a short form; `''` when none (3.0.8 shows it nowhere) |
| `fieldMode` | bigint | user | 0 for a two-field name, 1 for a single-field name (an institution) |
| `birthYear` | bigint | user | the birth year; NULL when unknown |

Writes you may make:
- `creatorData.A2` The user adds name data; changes a row only while exactly one zotero.creators row uses it (to rename one of several creators sharing a row, the user adds a new row and points that creator to it); deletes rows that no creator uses.

What the app does with a write:
- `creatorData.T1` When a name data row changes, the app stamps dateModified and clientDateModified of the creators that use it, and of every item linked to those creators through zotero.itemCreators, with the transaction's time.

Checked at COMMIT:
- `creatorData.S1` firstName and lastName are not both empty, neither has surrounding whitespace, fieldMode is 0 or 1, and a single-field name (fieldMode 1) has an empty firstName.

## zotero.creators (stored)
One creator of a library: its name data, times and key.

| column | type | set by | what it holds |
|---|---|---|---|
| `creatorID` | bigint | app | the creator; a new creator gets an id no creator uses (not necessarily the lowest one) |
| `creatorDataID` | bigint | user | its name data; links to zotero.creatorData |
| `dateAdded` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it was added, as `YYYY-MM-DD HH:MM:SS`; the app fills the transaction's time when empty |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it was last changed, as `YYYY-MM-DD HH:MM:SS`; the app stamps it (`creators.T1`, `creators.T2`, `creatorData.T1`) unless the statement sets it |
| `clientDateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when this profile last changed it, as `YYYY-MM-DD HH:MM:SS` |
| `libraryID` | bigint | user | its library: NULL for the user's library, else links to zotero.libraries; fixed once added |
| `key` | text | app | 8 random characters from `23456789ABCDEFGHIJKMNPQRSTUVWXTZ`; unique within a group library (the DB rejects a duplicate). `key` is an SQL keyword |

Writes you may make:
- `creators.A2` The user adds creators to an editable library (see `items.A2`), changes their creatorDataID, dateAdded and dateModified, and deletes them; libraryID and key are fixed once added.

What the app does with a write:
- `creators.T1` When a creator is added, the app gives it its key and sets dateAdded and dateModified to the transaction's time where the insert left them empty, and clientDateModified to the transaction's time.
- `creators.T2` When a creator's creatorDataID changes, the app stamps its clientDateModified, and its dateModified unless the statement sets it, with the transaction's time, stamps dateModified and clientDateModified of every item linked to it through zotero.itemCreators, and deletes the old zotero.creatorData row when no creator uses it any more.
- `creators.T3` When a creator is deleted, the app deletes its zotero.itemCreators rows, moving each such item's later creators down by one position (this is the app with the source patch that makes `Item.removeCreator` take the position as a number; unpatched 3.0.8 drops every second creator after the removed one when two or more follow it), and then purges the whole database, every library: it also deletes every zotero.creators row that no zotero.itemCreators row uses and every zotero.creatorData row that no creator uses. No syncDeleteLog row is added.

Checked at COMMIT:
- `across.S7` A zotero.itemCreators row joins a regular item (zotero.items type neither 1 nor 14) and a zotero.creators row of the same library.

## zotero.itemCreators (stored)
One creator at one position of an item, with the creator's role there.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the item; links to zotero.items |
| `creatorID` | bigint | user | the creator; links to zotero.creators |
| `creatorTypeID` | bigint | user, app | the role (author, editor, …); links to zotero.creatorTypes; 1 (author) when the insert leaves it empty; the app corrects a role the item's type does not have (`itemCreators.T1`) |
| `orderIndex` | bigint | user | the position among the item's creators, from 0 |

Writes you may make:
- `itemCreators.A2` The user adds, changes and deletes the creators of items in an editable library (see `items.A2`).

What the app does with a write:
- `itemCreators.T1` When a row is written with a creatorTypeID that zotero.itemTypeCreatorTypes does not list for the item's type, the app sets it to the item type's primary creator type (the row with primaryField 1).

Checked at COMMIT:
- `itemCreators.S1` The orderIndex values of an item's creators are 0, 1, …, n−1, each once.
- `across.S7` A zotero.itemCreators row joins a regular item (zotero.items type neither 1 nor 14) and a zotero.creators row of the same library.

## zotero.tags (stored)
One tag of a library: its name, whether it is a manual or automatic tag, times and key.

| column | type | set by | what it holds |
|---|---|---|---|
| `tagID` | bigint | app | the tag; a new tag gets an id no tag uses (not necessarily the lowest one) |
| `name` | text | user | the tag text, compared without regard to ASCII case only, as SQLite's COLLATE NOCASE does: `A`–`Z` match `a`–`z`, while `Ä` and `ä` differ (fold with `translate(name, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')`, not `lower()`). In a group library the DB rejects a second tag with exactly the same name and type, and `tags.S2` refuses one whose name differs only in ASCII case; in the user's library (libraryID NULL) neither applies |
| `type` | bigint | user, app | 0 a manual tag, 1 an automatic tag; 0 when the insert leaves it empty; renaming makes it 0 (`tags.T2`). `type` is an SQL keyword |
| `dateAdded` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it was added, as `YYYY-MM-DD HH:MM:SS`; the app fills the transaction's time when empty |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it or its item links last changed, as `YYYY-MM-DD HH:MM:SS`; the app stamps it (`tags.T1`, `tags.T2`, `itemTags.T3`) unless the statement sets it |
| `clientDateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when this profile last changed it, as `YYYY-MM-DD HH:MM:SS` |
| `libraryID` | bigint | user | its library: NULL for the user's library, else links to zotero.libraries; fixed once added |
| `key` | text | app | 8 random characters from `23456789ABCDEFGHIJKMNPQRSTUVWXTZ`. `key` is an SQL keyword |

Writes you may make:
- `tags.A2` The user adds tags to an editable library (see `items.A2`) and renames tags (name) of an editable library; a rename that merges the tag into another tag (`tags.T2`) and deleting tags need no editable library (they are not saves), so they are allowed in a read-only group library too; libraryID and key are fixed once added.

What the app does with a write:
- `tags.T1` When a tag is added, the app gives it its key, type 0 when empty, dateAdded and dateModified the transaction's time where the insert left them empty, and clientDateModified the transaction's time.
- `tags.T2` When a tag's name changes, the app sets its type to 0 and stamps its dateModified and clientDateModified with the transaction's time. In any library (the user's library included), when another manual tag of the same library has the new name (ignoring ASCII case only), the app instead keeps that other tag: it sets the other tag's name to the new name and stamps its dateModified and clientDateModified with the current time of the clock (SQLite's `CURRENT_TIMESTAMP`, not the transaction's time) unless the other tag's name already equals the new name exactly while the renamed tag's old name differs from it by more than case; it moves the renamed tag's zotero.itemTags rows to the other tag (an item that has both keeps one row), deletes the renamed tag and adds its `syncDeleteLog.T1` row.
- `tags.T3` When a tag is deleted, the app deletes its zotero.itemTags rows and adds its `syncDeleteLog.T1` row.

Checked at COMMIT:
- `tags.S1` name is not empty, not only whitespace and has no surrounding whitespace, and type is 0 or 1.
- `tags.S2` In a group library (libraryID not NULL), no two tags of the same library and type have names that are equal ignoring ASCII case only (`A`–`Z` against `a`–`z`).
- `across.S8` A zotero.itemTags row joins a zotero.items row and a zotero.tags row of the same library, and a zotero.itemSeeAlso row joins two zotero.items rows of the same library.

## zotero.itemTags (stored)
One tag on one item.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the item; links to zotero.items |
| `tagID` | bigint | user | the tag; links to zotero.tags. (itemID, tagID) is the key: adding a pair that already exists is skipped, not refused (`itemTags.T4`). An item can carry a manual tag (type 0) and an automatic tag (type 1) with the same name: adding either one leaves the other on the item and is not skipped (3.0.8's `Item.addTag` means to drop the automatic tag or skip the new automatic one, but its check looks for tag ids in a list of tag objects and never matches) |

Writes you may make:
- `itemTags.A2` The user adds tags on items in an editable library (see `items.A2`), and deletes tags on items of any library, a read-only group library included (removing all of an item's tags or a tag's links is not a save); rows are not changed.

What the app does with a write:
- `itemTags.T3` When an item tag is added or deleted, other than by `items.T3`, `tags.T2` or `tags.T3`, the app stamps the tag's dateModified and clientDateModified with the transaction's time; only a row actually added counts, not one that `itemTags.T4` skips.
- `itemTags.T4` When an item tag is added that the item already has (the same itemID and tagID), the app skips it: the existing row stays, the tag is not stamped and the statement is not refused.

Checked at COMMIT:
- `across.S8` A zotero.itemTags row joins a zotero.items row and a zotero.tags row of the same library, and a zotero.itemSeeAlso row joins two zotero.items rows of the same library.

## zotero.itemSeeAlso (stored)
One "related" link from an item to another item.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the item whose related list holds the link; links to zotero.items |
| `linkedItemID` | bigint | user | the related item; links to zotero.items. (itemID, linkedItemID) is the key (the DB rejects a second row) |

Writes you may make:
- `itemSeeAlso.A2` The user adds and deletes related links of items in an editable library (see `items.A2`); rows are not changed.

Checked at COMMIT:
- `itemSeeAlso.S1` An item is not related to itself (itemID differs from linkedItemID).
- `across.S8` A zotero.itemTags row joins a zotero.items row and a zotero.tags row of the same library, and a zotero.itemSeeAlso row joins two zotero.items rows of the same library.

## zotero.collections (stored)
One collection: its name, parent collection, library, times and key.

| column | type | set by | what it holds |
|---|---|---|---|
| `collectionID` | bigint | app | the collection; a new collection gets an id no collection uses (not necessarily the lowest one) |
| `collectionName` | text | user | the name |
| `parentCollectionID` | bigint | user | the parent collection; links to zotero.collections; NULL for a top-level collection |
| `dateAdded` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it was added, as `YYYY-MM-DD HH:MM:SS`; the app fills the transaction's time when empty |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it or its items last changed, as `YYYY-MM-DD HH:MM:SS`; the app stamps it (`collections.T1`, `collections.T2`, `collectionItems.T1`, `collectionItems.T2`, `itemNotes.T2`, `itemAttachments.T2`, `items.T3`) |
| `clientDateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when this profile last changed it, as `YYYY-MM-DD HH:MM:SS` |
| `libraryID` | bigint | user | its library: NULL for the user's library, else links to zotero.libraries; fixed once added |
| `key` | text | app | 8 random characters from `23456789ABCDEFGHIJKMNPQRSTUVWXTZ`. A collection's URI is built like an item's (`items.key`) with `/collections/` in place of `/items/`. `key` is an SQL keyword |

Writes you may make:
- `collections.A2` The user adds collections to an editable library (see `items.A2`) and changes collectionName, parentCollectionID, dateAdded and dateModified of collections of an editable library, and deletes collections of any library, a read-only group library included (deleting is not a save); libraryID and key are fixed once added.

What the app does with a write:
- `collections.T1` When a collection is added, the app gives it its key, dateAdded and dateModified the transaction's time where the insert left them empty, and clientDateModified the transaction's time.
- `collections.T2` When a collection's collectionName, parentCollectionID or dateAdded changes, the app stamps its clientDateModified, and its dateModified unless the statement sets it, with the transaction's time.
- `collections.T3` When a collection is deleted, the app also deletes all its descendant collections, the zotero.collectionItems rows of it and of its descendants, and the zotero.relations rows whose subject or object begins with the deleted collection's URI; it adds the `syncDeleteLog.T1` row for the collection, for each descendant and for each deleted relation. The items in those collections stay: the app's `Collection.erase` deletes them too only when it is called with `deleteItems` true, which no caller in 3.0.8 does (the collection tree's delete and `Collections.erase` call it without an argument), and such a call is in the port the user deleting those zotero.items rows as well (`items.A4`, `items.T3`).
- `collections.T4` When a collection whose libraryID is empty (the user's library) is deleted, and settings has neither ('account','userID') nor ('account','localUserKey'), the app first adds ('account','localUserKey', 8 random characters from `0123456789ABCDEFGHIJKLMNOPQRSTUVWXTZabcdefghiklmnopqrstuvwxyz`) to zotero.settings.

Checked at COMMIT:
- `collections.S1` collectionName is not empty and has no surrounding whitespace.
- `collections.S2` Following parentCollectionID from a collection never comes back to it, and a parent collection is in the same library as its child.
- `across.S9` A zotero.collectionItems row joins a zotero.collections row and a zotero.items row of the same library, and that item is not a child (it has no zotero.itemNotes or zotero.itemAttachments row with a sourceItemID).

## zotero.collectionItems (stored)
One top-level item in one collection, with its place in the collection.

| column | type | set by | what it holds |
|---|---|---|---|
| `collectionID` | bigint | user | the collection; links to zotero.collections |
| `itemID` | bigint | user | the item; links to zotero.items. (collectionID, itemID) is the key: adding an item a collection already holds is skipped, not refused (`collectionItems.T3`) |
| `orderIndex` | bigint | app | the item's place: one more than the collection's highest orderIndex, 0 for the first item |

Writes you may make:
- `collectionItems.A2` The user adds items to and removes items from collections of any library, a read-only group library included (changing a collection's members is not a save, so it needs no editable library); rows are not changed.

What the app does with a write:
- `collectionItems.T1` When an item is added to a collection, the app sets orderIndex to one more than the collection's highest orderIndex (0 when it has none) and stamps the collection's dateModified and clientDateModified with the transaction's time; only a row actually added counts, not one that `collectionItems.T3` skips.
- `collectionItems.T2` When an item is removed from a collection, other than by `collections.T3`, the app stamps the collection's dateModified and clientDateModified with the transaction's time.
- `collectionItems.T3` When an item is added to a collection that already holds it, the app skips it: the existing row and its orderIndex stay, the collection is not stamped and the statement is not refused.

Checked at COMMIT:
- `across.S9` A zotero.collectionItems row joins a zotero.collections row and a zotero.items row of the same library, and that item is not a child (it has no zotero.itemNotes or zotero.itemAttachments row with a sourceItemID).

## zotero.savedSearches (stored)
One saved search: its name, library, times and key.

| column | type | set by | what it holds |
|---|---|---|---|
| `savedSearchID` | bigint | app | the search; a new search gets an id no search uses (not necessarily the lowest one) |
| `savedSearchName` | text | user | the name |
| `dateAdded` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it was added, as `YYYY-MM-DD HH:MM:SS`; the app fills the transaction's time when empty |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | user, app | when it or its conditions last changed, as `YYYY-MM-DD HH:MM:SS`; the app stamps it (`savedSearches.T1`, `savedSearches.T2`) |
| `clientDateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when this profile last changed it, as `YYYY-MM-DD HH:MM:SS` |
| `libraryID` | bigint | user | its library: NULL for the user's library, else links to zotero.libraries; fixed once added |
| `key` | text | app | 8 random characters from `23456789ABCDEFGHIJKMNPQRSTUVWXTZ`. `key` is an SQL keyword |

Writes you may make:
- `savedSearches.A2` The user adds saved searches to an editable library (see `items.A2`) and changes savedSearchName, dateAdded and dateModified of saved searches of an editable library, and deletes saved searches of any library, a read-only group library included (deleting is not a save); libraryID and key are fixed once added.

What the app does with a write:
- `savedSearches.T1` When a saved search is added, the app gives it its key, dateAdded and dateModified the transaction's time where the insert left them empty, and clientDateModified the transaction's time.
- `savedSearches.T2` At COMMIT, once for each saved search whose rows in zotero.savedSearches or zotero.savedSearchConditions changed, when the saved search still exists and was not added in this transaction, the app sets its clientDateModified to the transaction's time, and its dateModified too unless a statement of this transaction set it.
- `savedSearches.T3` When a saved search is deleted, the app deletes its zotero.savedSearchConditions rows and adds its `syncDeleteLog.T1` row.

Checked at COMMIT:
- `savedSearches.S1` savedSearchName is not empty and has no surrounding whitespace.

## zotero.savedSearchConditions (stored)
One condition of a saved search: what it tests, how, and against what value.

| column | type | set by | what it holds |
|---|---|---|---|
| `savedSearchID` | bigint | user | the search; links to zotero.savedSearches |
| `searchConditionID` | bigint | user | the condition's number within the search, from 1 |
| `condition` | text | user | the condition name, optionally `/` and a mode: a field name (e.g. `title`, `date`, `pages`), or one of `collection`, `savedSearch`, `dateAdded`, `dateModified`, `itemType`, `fileTypeID`, `tag`, `note`, `childNote`, `creator`, `field`, `datefield`, `numberfield`, `year`, `annotation`, `fulltextWord`, `fulltextContent`, `deleted`, `noChildren`, `unfiled`, `includeParentsAndChildren`, `includeParents`, `includeChildren`, `recursive`, `joinMode`, `blockStart`, `blockEnd`, … (`zotero_search_condition_ok`). For `collection` and `savedSearch` the value is `<libraryID, 0 for the user's library>_<key>` of that collection or search. `condition` is an SQL keyword |
| `operator` | text | user | `is`, `isNot`, `beginsWith`, `contains`, `doesNotContain`, `isLessThan`, `isGreaterThan`, `isBefore`, `isAfter`, `isInTheLast`, `any`, `all`, `true` or `false`; NULL when the condition takes none |
| `value` | text | user | the value tested; NULL when empty. `value` is an SQL keyword |
| `required` | bigint | user | 1 when the condition must match in an "any" search; NULL otherwise |

Writes you may make:
- `savedSearchConditions.A2` The user adds, changes and deletes the conditions of saved searches in an editable library (see `items.A2`).

Checked at COMMIT:
- `savedSearchConditions.S1` The searchConditionIDs of a search are 1, 2, …, n, each once.
- `savedSearchConditions.S2` `zotero_search_condition_ok(condition, operator)` is true, operator and value are NULL rather than `''`, and required is 1 or NULL.

## zotero.deletedItems (stored)
One item in the trash and when it was put there.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the trashed item; links to zotero.items |
| `dateDeleted` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was put in the trash, as `YYYY-MM-DD HH:MM:SS` |

Writes you may make:
- `deletedItems.A2` The user puts items of an editable library (see `items.A2`) in the trash (adds rows) and restores them (deletes rows); rows are not changed.

What the app does with a write:
- `deletedItems.T1` When an item is put in the trash, the app sets dateDeleted to the current time of the clock (the column's default `CURRENT_TIMESTAMP`, not the transaction's time).
- `deletedItems.T2` When an item is restored from the trash, other than by `items.T3`, the app deletes the zotero.relations rows whose subject is the item's URI and whose predicate is `dc:isReplacedBy`, adding their `syncDeleteLog.T1` rows.
- `deletedItems.T3` When an item whose libraryID is empty (the user's library) is restored from the trash (its deletedItems row is deleted), and settings has neither ('account','userID') nor ('account','localUserKey'), the app first adds ('account','localUserKey', 8 random characters from `0123456789ABCDEFGHIJKLMNOPQRSTUVWXTZabcdefghiklmnopqrstuvwxyz`) to zotero.settings.

## zotero.relations (stored)
One relation between two objects, as subject URI, predicate and object URI: an object linked to its copy in another library (`owl:sameAs`), or a merged duplicate pointing to the item that replaced it (`dc:isReplacedBy`).

| column | type | set by | what it holds |
|---|---|---|---|
| `libraryID` | text | user, app | the library the relation belongs to: a group's libraryID, or for the user's library the value of settings ('account','libraryID'), else `local/` + the value of ('account','localUserKey'); filled by the app when the insert leaves it empty (`relations.T1`). It is text in the port, so a statement writes and compares a group's libraryID as text (`'3'`). The SQLite column is declared INT and holds this text; a numeric value turns back into an integer there and `local/…` stays text |
| `subject` | text | user | the subject's URI, e.g. an item URI (`items.key`) |
| `predicate` | text | user | `prefix:name` with prefix `dc` or `owl`; the app uses `owl:sameAs` and `dc:isReplacedBy` |
| `object` | text | user | the object's URI. (subject, predicate, object) is the key. `object` is an SQL keyword |
| `clientDateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was added, as `YYYY-MM-DD HH:MM:SS` |

Writes you may make:
- `relations.A2` The user adds and deletes relations; existing relations are not changed.

What the app does with a write:
- `relations.T1` When a relation is added, the app sets clientDateModified to the transaction's time and, when libraryID is empty, sets it to the value of settings ('account','libraryID'), or when that row is missing to `local/` + the value of ('account','localUserKey') (`relations.T4` adds that row first when it is missing).
- `relations.T2` When a relation is added with the subject, predicate and object of an existing row, the app deletes the existing row first, so the new row (with its libraryID) replaces it.
- `relations.T3` At COMMIT, once for each relation (subject, predicate and object) whose rows in zotero.relations changed, when no row of zotero.relations has that subject, predicate and object any more, the app adds its `syncDeleteLog.T1` row (a relation that `relations.T2` replaced is still there at COMMIT, so it gets none).
- `relations.T4` When a relation is added with an empty libraryID, and settings has none of ('account','libraryID'), ('account','userID') and ('account','localUserKey'), the app first adds ('account','localUserKey', 8 random characters from `0123456789ABCDEFGHIJKLMNOPQRSTUVWXTZabcdefghiklmnopqrstuvwxyz`) to zotero.settings.

Checked at COMMIT:
- `relations.S1` subject and object are not empty, and predicate is `dc:` or `owl:` followed by a name.

## zotero.annotations (stored)
One sticky-note annotation on a snapshot page: its attachment, where it sits in the page, its size, text and whether it is collapsed.

| column | type | set by | what it holds |
|---|---|---|---|
| `annotationID` | bigint | app | the annotation |
| `itemID` | bigint | user | the attachment; links to zotero.itemAttachments |
| `parent` | text | user | XPath of the page element the annotation is anchored to |
| `textNode` | bigint | user | the text node within that element, or NULL when anchored to the element |
| `offset` | bigint | user | character offset within the text node. `offset` is an SQL reserved word |
| `x` | bigint | user | horizontal position in pixels from the anchor |
| `y` | bigint | user | vertical position in pixels from the anchor |
| `cols` | bigint | user | width of the text box in characters; 30 for a new annotation |
| `rows` | bigint | user | height of the text box in lines; 5 for a new annotation. `rows` is an SQL keyword |
| `text` | text | user | the annotation text. `text` is an SQL keyword |
| `collapsed` | bigint | user | 1 when collapsed to a marker |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was last saved, as `YYYY-MM-DD HH:MM:SS` |

Writes you may make:
- `annotations.A2` The user adds, changes and deletes annotations.

What the app does with a write:
- `annotations.T1` When an annotation is added or changed, the app sets dateModified to the current time of the clock (SQLite's `DATETIME('now')`, not the transaction's time).

## zotero.highlights (stored)
One highlighted range on a snapshot page: its attachment and the start and end of the range.

| column | type | set by | what it holds |
|---|---|---|---|
| `highlightID` | bigint | app | the highlight. Saving a page's highlights replaces all of them, so ids change |
| `itemID` | bigint | user | the attachment; links to zotero.itemAttachments |
| `startParent` | text | user | XPath of the element where the range starts |
| `startTextNode` | bigint | user | text node within it, or NULL |
| `startOffset` | bigint | user | character offset where it starts |
| `endParent` | text | user | XPath of the element where the range ends |
| `endTextNode` | bigint | user | text node within it, or NULL |
| `endOffset` | bigint | user | character offset where it ends |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was saved, as `YYYY-MM-DD HH:MM:SS` |

Writes you may make:
- `highlights.A2` The user adds, changes and deletes highlights.

What the app does with a write:
- `highlights.T1` When a highlight is added or changed, the app sets dateModified to the current time of the clock (SQLite's `DATETIME('now')`, not the transaction's time).

## zotero.fulltextItems (stored)
The full-text indexing state of one attachment: index version and how many pages and characters were indexed out of the total.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | app | the attachment; links to zotero.items |
| `version` | bigint | app | the index format version (`FULLTEXT_VERSION`). `version` is an SQL keyword |
| `indexedPages` | bigint | app | PDF pages indexed; NULL for non-PDF files |
| `totalPages` | bigint | app | PDF pages in the file; NULL when unknown |
| `indexedChars` | bigint | app | characters indexed of a text or HTML file |
| `totalChars` | bigint | app | characters in that file |

Writes you may make:
- `fulltextItems.A2` The user deletes rows (clearing an item's index); the port does not build the index (see Out of scope), so rows come only from the initial database.

## zotero.fulltextWords (stored)
One distinct word of the full-text index.

| column | type | set by | what it holds |
|---|---|---|---|
| `wordID` | bigint | app | the word |
| `word` | text | app | the word, as split by the indexer; unique (the DB rejects a duplicate) |

Writes you may make:
- `fulltextWords.A2` The user deletes words that no zotero.fulltextItemWords row uses.

## zotero.fulltextItemWords (stored)
One word occurring in one attachment's file.

| column | type | set by | what it holds |
|---|---|---|---|
| `wordID` | bigint | app | the word; links to zotero.fulltextWords |
| `itemID` | bigint | app | the attachment; links to zotero.items |

Writes you may make:
- `fulltextItemWords.A2` The user deletes rows (clearing an item's index).

## zotero.syncDeleteLog (stored)
One deleted object remembered for the next sync with zotero.org: its object type, library and key, and when it was deleted.

| column | type | set by | what it holds |
|---|---|---|---|
| `syncObjectTypeID` | bigint | app | the object type; links to zotero.syncObjectTypes: 1 collection, 2 creator, 3 item, 4 search, 5 tag, 6 relation |
| `libraryID` | bigint | app | the object's library; 0 for the user's library and for a relation whose libraryID is not a number |
| `key` | text | app | the object's key; for a relation the MD5 hex digest of `subject + "_" + predicate + "_" + object`. (syncObjectTypeID, libraryID, key) is unique. `key` is an SQL keyword |
| `timestamp` | bigint (the state schema's time (epoch s; moment)) | app | when it was deleted. `timestamp` is an SQL keyword |

Writes you may make: none (you may only read this table).

What the app does with a write:
- `syncDeleteLog.T1` When a collection, item, saved search, tag or relation is deleted (by the user's statement or by a trigger that says so), the app adds the row (its type, its libraryID or 0, its key, the current time), replacing an existing row with the same type, library and key.

## zotero.settings (stored)
One stored setting: the account the profile syncs as, the profile's local user key, and the Quick Copy format chosen for a web site.

| column | type | set by | what it holds |
|---|---|---|---|
| `setting` | text | user | the group: `account` or `quickCopySite` (and `storage` for file-sync bookkeeping) |
| `key` | text | user | in `account`: `userID`, `libraryID`, `username` (written by sync) or `localUserKey`; in `quickCopySite`: a domain or domain/path, e.g. `books.google.com`. (setting, key) is the key. `key` is an SQL keyword |
| `value` | text | user, app | `account`/`localUserKey`: 8 characters naming this profile's user in local URIs; `account`/`userID` and `libraryID`: whole numbers; the column is text in the port, so a statement writes and compares `'12345'`, not `12345`, while the app stores these two as SQLite integers (the column has no declared type) and every other value, `localUserKey` included, as text; `quickCopySite`: the Quick Copy format, `bibliography=<style ID>` or `export=<translator ID>`. `value` is an SQL keyword |

Writes you may make:
- `settings.A2` The user adds, changes and deletes `quickCopySite` rows.
- `settings.A3` The user adds the ('account','localUserKey') row when neither it nor ('account','userID') exists, with 8 characters from `0123456789ABCDEFGHIJKLMNOPQRSTUVWXTZabcdefghiklmnopqrstuvwxyz`.

## zotero.libraries (stored)
One group library on this profile and its type.

| column | type | set by | what it holds |
|---|---|---|---|
| `libraryID` | bigint | app | the library (set by sync from zotero.org) |
| `libraryType` | text | app | always `group` in 3.0.8 (the user's own library has no row) |

Writes you may make: none (you may only read this table).

## zotero.groups (stored)
One zotero.org group the user belongs to: its library, name, description, and whether the user may edit it and its files.

| column | type | set by | what it holds |
|---|---|---|---|
| `groupID` | bigint | app | the group's id on zotero.org |
| `libraryID` | bigint | app | its library; links to zotero.libraries |
| `name` | text | app | the group name |
| `description` | text | app | the group description |
| `editable` | bigint | app | 1 when the user may add and change (save) the group's items, collections, searches, tags and creators; deleting items, collections, searches and tags, removing tags from items and changing collection members are allowed also when it is 0 |
| `filesEditable` | bigint | app | 1 when the user may also add and change imported files and snapshots |

Writes you may make: none (you may only read this table).

## zotero.groupItems (stored)
Who created and who last modified one item of a group library.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | app | the item; links to zotero.items |
| `createdByUserID` | bigint | app | the zotero.org user who created it |
| `lastModifiedByUserID` | bigint | app | the zotero.org user who last changed it |

Writes you may make: none (you may only read this table).

## zotero.file_tasks (stored)
One operation on an attachment's files that the app runs after COMMIT: copying a file into the item's storage directory (and filling its MIME type from the file), renaming the file, or deleting a deleted item's storage directory; with its state and result.

| column | type | set by | what it holds |
|---|---|---|---|
| `taskID` | bigint (the state schema's integer, key) | app | the task |
| `kind` | text | user, app | `import`, `rename` (added by the user) or `delete` (added by `items.T3`) |
| `itemID` | bigint | user | for `import` and `rename`, the itemID of the attachment item in zotero.items when the task is added; it stays when the item is deleted later, so it is not a link that keeps the item from being deleted; NULL for `delete` |
| `itemKey` | text | app | for `delete`, the deleted item's key (its directory `storage/<key>/`); NULL otherwise |
| `source` | text | user | for `import`, the absolute path of the file to copy in; for `rename`, the new file name; NULL otherwise |
| `state` | text | app | `queued` when added, then `done` or `failed` |
| `error` | text | app | why it failed; NULL otherwise |
| `created` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was added, as `YYYY-MM-DD HH:MM:SS` |

Writes you may make:
- `file_tasks.A2` The user adds tasks of kind `import` and `rename` for attachments of linkMode 0 or 1 of an editable library (see `itemAttachments.A2`); tasks are not changed or deleted.

What the app does with a write:
- `file_tasks.T1` When a task is added, the app sets state to `queued` and created to the transaction's time.

## zotero.itemTypes (stored)
One item type: its name and how prominently the new-item menu shows it.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemTypeID` | bigint | app | the type: 1 note, 2 book, 3 bookSection, 4 journalArticle, … 14 attachment, … 36 dictionaryEntry |
| `typeName` | text | app | the internal name, e.g. `journalArticle` |
| `templateItemTypeID` | bigint | app | the type it is modeled on (bookSection on book); NULL otherwise |
| `display` | bigint | app | 0 hidden, 1 shown, 2 primary in the new-item menu |

Writes you may make: none (you may only read this table).

## zotero.fields (stored)
One item field: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `fieldID` | bigint | app | the field, e.g. 1 url, 14 date, 22 extra, 27 accessDate, 90 abstractNote, 110 title, 116 shortTitle |
| `fieldName` | text | app | the internal name |
| `fieldFormatID` | bigint | app | unused; NULL |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `savedSearchConditions.S2` `zotero_search_condition_ok(condition, operator)` is true, operator and value are NULL rather than `''`, and required is 1 or NULL.

## zotero.itemTypeFields (stored)
One field an item type has, with its place in the item pane.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemTypeID` | bigint | app | the item type; links to zotero.itemTypes |
| `fieldID` | bigint | app | the field; links to zotero.fields |
| `hide` | bigint | app | 1 when hidden by default |
| `orderIndex` | bigint | app | the field's place in the item pane |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S1` Every zotero.itemData row's fieldID is a field that zotero.itemTypeFields lists for the itemTypeID of its item in zotero.items.

## zotero.baseFieldMappings (stored)
One type-specific field that stands for a base field in an item type (e.g. `label` for `publisher` in audioRecording).

| column | type | set by | what it holds |
|---|---|---|---|
| `itemTypeID` | bigint | app | the item type; links to zotero.itemTypes |
| `baseFieldID` | bigint | app | the base field; links to zotero.fields |
| `fieldID` | bigint | app | the type's field for it; links to zotero.fields |

Writes you may make: none (you may only read this table).

## zotero.creatorTypes (stored)
One creator role: author, editor, translator, ….

| column | type | set by | what it holds |
|---|---|---|---|
| `creatorTypeID` | bigint | app | the role: 1 author, 2 contributor, 3 editor, … 29 bookAuthor |
| `creatorType` | text | app | the internal name |

Writes you may make: none (you may only read this table).

## zotero.itemTypeCreatorTypes (stored)
One creator role an item type has, and whether it is the type's primary role.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemTypeID` | bigint | app | the item type; links to zotero.itemTypes |
| `creatorTypeID` | bigint | app | the role; links to zotero.creatorTypes |
| `primaryField` | bigint | app | 1 for the type's primary role (one per type), else 0 or NULL |

Writes you may make: none (you may only read this table).

## zotero.charsets (stored)
One character set name an attachment can have.

| column | type | set by | what it holds |
|---|---|---|---|
| `charsetID` | bigint | app | the charset |
| `charset` | text | app | its name, e.g. `utf-8`, compared without regard to case |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S6` A zotero.itemAttachments charsetID is NULL or a zotero.charsets row.

## zotero.fileTypes (stored)
One kind of file used by the "Attachment File Type" search condition.

| column | type | set by | what it holds |
|---|---|---|---|
| `fileTypeID` | bigint | app | the file type |
| `fileType` | text | app | its name, e.g. `webpage`, `image`, `pdf` |

Writes you may make: none (you may only read this table).

## zotero.fileTypeMimeTypes (stored)
One MIME type, or MIME type prefix, belonging to a file type.

| column | type | set by | what it holds |
|---|---|---|---|
| `fileTypeID` | bigint | app | the file type; links to zotero.fileTypes |
| `mimeType` | text | app | the MIME type or prefix, e.g. `image/` |

Writes you may make: none (you may only read this table).

## zotero.syncObjectTypes (stored)
One kind of object the sync delete log records.

| column | type | set by | what it holds |
|---|---|---|---|
| `syncObjectTypeID` | bigint | app | 1 collection, 2 creator, 3 item, 4 search, 5 tag, 6 relation |
| `name` | text | app | the name |

Writes you may make: none (you may only read this table).