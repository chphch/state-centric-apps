# How the assistant reads and changes zotero
You read and change zotero's state with SQL, one statement per call: `apis.sql.execute(sql)`. A statement that returns rows gives a list of dicts; a write without RETURNING gives {"rows_changed": n}. Only reads, writes, BEGIN, COMMIT and ROLLBACK are accepted.

- The tables are named `zotero.<table>`. Each shows only the rows you may see, without the columns the app keeps from you. `me()` is the id of the user you act for, and `now()` is the current time.
- Where a table shows other users' rows too, a column of the row names the user it belongs to: compare it with `me()` to find your own.
- A write the table's access sentences do not allow is refused with the sentence's id, never silently skipped.
- A statement sent on its own is a transaction of its own. To make a change that spans several statements or tables, send BEGIN, the statements, then COMMIT (or ROLLBACK to undo them).
- The state constraints are checked at COMMIT, so the state may break one in the middle of a transaction. A refused COMMIT rolls the whole transaction back and names the constraint and the rows that broke it.
- If a statement fails inside a transaction, the transaction is aborted: send ROLLBACK and start again. If a COMMIT fails because another transaction ran at the same time, run the whole transaction again.
- Dates and times are in the time zone UTC, which every statement runs in: a time without a zone, a date, and now() cast to either are local times there, and current_setting('TimeZone') names it.
- A column's type is its SQL type in the database: write values of that type (true or false for a boolean).
- Your device follows zotero.openRequests. A COMMIT that changes it waits until the device has applied the change; if the device refuses, the whole transaction is rolled back and you get its reason.

SQL functions you may call in a statement:
- `zotero_random_id(table, column, max)`: returns a random integer from 1 to max−1 that no row of table has in column; after three tries that hit used ids, each further try draws from a range 128 times larger. Used for the app-set ids of zotero.items, zotero.itemDataValues, zotero.tags, zotero.creators, zotero.collections and zotero.savedSearches when the user adds a row.
- `zotero_str_to_multipart(text)`: turns a date as a person wrote it (e.g. `March 5, 2007`, `5/3/2007`, `2007`) into the app's multipart form `YYYY-MM-DD <text>`: the year padded to four digits (`0000` when none), the month and day padded to two (`00` when none), a space, then text unchanged; `''` for empty text. It follows the app's `strToDate` and `strToMultipart` exactly, step by step, with the locale the app runs in, en-US: numeric dates are read month before day, the day suffixes are `st`, `nd`, `rd` and `th`, and month names are matched against the app's list as it is, `Jan Feb Mar Apr May Jun Jul NaN Sep Oct Nov Dec` (a typo in the app, `'Jul',\n + 'Aug'`, turns `Aug` into NaN), so August is never read as a month. Examples: `August 5, 2007` gives `2007-00-05 August 5, 2007`, `Aug 2007` gives `2007-00-00 Aug 2007`, `Sep 2007` gives `2007-09-00 Sep 2007`, `5/3/2007` gives `2007-05-03 5/3/2007`, `1/2` gives `0000-01-02 1/2` and `Summer` gives `0000-00-00 Summer`; a year with an era gives a prefix that is not digits (`500 BC` gives `500 BC-00-00 500 BC`), which across.S1 refuses, as the app's trigger aborts that save. The app's parser is JavaScript regular expressions with mixed greedy and lazy parts and `\b`; PostgreSQL regular expressions take the greediness of the whole expression from its first quantifier and read `\b` as a backspace, so the function implements the steps as code (for example PL/Python following `strToDate` line by line) and is checked against these examples. Called by itemData.T2 and items.T1.
- `zotero_library_readable(libraryID)`: returns true when the user of the statement (`me()`) reads the library and false otherwise, also for a library that does not exist. A NULL libraryID is library 1. The user reads the user's own personal library: the zotero.libraries row of type `user` whose userID is the user. The user also reads a group's library: a row of type `group` whose zotero.groups row has a zotero.groupMembers row for the user, with any role. It reads those three tables whatever the user's access to them. Called by the access sentences that name the libraries the user reads (items.A1, tags.A1, collections.A1, savedSearches.A1, storageTasks.A1, and through items.A1 the tables whose rows belong to items), and by the user's programs.
- `zotero_library_editable(libraryID)`: returns true when the user of the statement (`me()`) can edit the library and false otherwise. A NULL libraryID is library 1. The user can edit the user's own personal library. In a group's library the user can edit when the user's zotero.groupMembers row in the group (through zotero.groups) has role `owner` or `admin`, or role `member` while the group's libraryEditing is `members`. It reads zotero.libraries, zotero.groups and zotero.groupMembers whatever the user's access to them. Called by every access sentence that says "a library the user can edit". The browser connector and the user's programs also call it for the library of the place selected for saving, or of a selected collection (zotero.collections.libraryID), to tell the user before saving that the place cannot be edited.
- `zotero_web_translators_for_url(url)`: returns the translatorIDs of the zotero.translators rows that can save from the page at url, lowest priority first and then by label. These are the rows whose translatorType includes web (4) and whose target, read as a JavaScript regular expression without regard to case, matches url; a web translator whose target is NULL or `''` is tried on every page. Like `zotero_str_to_multipart`, it implements JavaScript regular-expression matching as code, not as PostgreSQL regular expressions. Called by the browser connector, which then runs each translator's detectCode on the page in the browser, in this order, to learn which records the page holds that can be saved (one record, or a list of several).
- `zotero_attachment_file(itemID)`: returns the absolute path of an attachment's file. For linkMode 0 and 1 it is the profile's storage folder `<profile>/zotero/storage/` followed by path (`<itemID>/<file name>`; for a snapshot, its saved HTML page); for linkMode 2 it is path. It returns NULL for linkMode 3, for a NULL path and for an item that is not an attachment the user can see (it reads zotero.itemAttachments with the user's access). It does not check that the file exists. Called by the user's programs to locate and open a file, a group library's included, and by `zotero_open_link`, `zotero_fulltext_index` and `zotero_recognize_document`.
- `zotero_item_link(itemID, page, annotationID, highlightID, cfi)`: returns the link that opens the item: `zotero://open/items/<itemID>`. When one of the location arguments is not NULL, it adds `?page=<page>`, `?annotation=<annotationID>`, `?highlight=<highlightID>` or `?cfi=<cfi, percent-encoded>`. It returns NULL when more than one location is given or page is below 1. It does not read the state, so a link stays the same when its item moves to another library. Called by the user's programs and the note editor to make a link to put in a note or another document.
- `zotero_parse_link(link)`: reads a link of the form `zotero_item_link` makes and returns its itemID, page, annotationID, highlightID and cfi (decoded), the location parts NULL when absent. It returns NULL for text that is not such a link. It does not read the state. Called by openRequests.A2 and by `zotero_open_link`.
- `zotero_search_items(savedSearchID)`: runs a saved search and returns the itemIDs of the items it finds. It follows the app's `Zotero.Search.prototype.search` over the items of the search's library (its libraryID) that the user can see (items.A1), leaving out items in zotero.deletedItems. It applies the conditions in zotero.savedSearchConditions with their joinMode, required, blockStart and blockEnd, and with noChildren, includeParentsAndChildren, includeParents, includeChildren and recursive (subcollections) as the app does. A `collectionID` or `savedSearchID` condition that names a collection or search the user cannot see matches no item. It returns nothing for a saved search the user cannot see. Called by the user's programs to run a library's saved searches, a group library's included.

# The tables
## zotero.libraries (stored)
One library that holds items, tags, collections and saved searches: a user's personal library or a group's library, and whose personal library it is.

| column | type | set by | what it holds |
|---|---|---|---|
| `libraryID` | bigint (the state schema's integer, key) | app | the library: 1 for the first personal library (type `user`) added, which is the personal library of the profile's owner; any other library takes one more than the largest libraryID. The libraryID columns that 1.0.0-redline added to zotero.items, zotero.tags, zotero.collections, zotero.savedSearches and zotero.storageTasks hold NULL in the rows that existed before. NULL there means library 1, wherever a library is compared or looked up |
| `type` | text | user, app | `user` for a personal library, which the user adds; `group` for a group's library, which the app adds with the group (groups.T1) |
| `userID` | text | app | for a personal library, the user whose library it is (the user who added it); NULL for a group's library |

What the app does on every add and delete:
- When you add a row, the app sets `userID` to you (me()); do not give it.

Writes you may make:
- `libraries.A2` The user adds the user's own personal library, with type `user`. Libraries are not changed or deleted by the user; a group's library goes with its group (groups.T2).

What the app does with a write:
- `libraries.T1` When a row is added, the app sets libraryID: to 1 when the row's type is `user` and there is no library 1 yet, else to one more than the largest libraryID, and never 1 (2 when library 1 is the only library or there is none).

Checked at COMMIT:
- `libraries.S1` type is `user` or `group`; userID is not NULL when type is `user` and NULL when type is `group`.
- `libraries.S2` A user has at most one library of type `user`.
- `libraries.S3` Library 1, when it exists, has type `user`.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.
- `across.S8` Every zotero.libraries row of type `group` is the libraryID of exactly one zotero.groups row, and every zotero.groups row has exactly one zotero.groupMembers row with role `owner`.
- `across.S10` An attachment in zotero.itemAttachments with linkMode 2 is an item in zotero.items whose library in zotero.libraries has type `user` (a NULL libraryID counting as library 1). This refuses adding a linked file to a group's library (itemAttachments.A2) and moving a top-level linked file to one (items.A5).

## zotero.groups (stored)
One group of users who share a library: its library, name, description and who may edit the library.

| column | type | set by | what it holds |
|---|---|---|---|
| `groupID` | bigint (the state schema's integer, key) | app | the group; a new unused number |
| `libraryID` | bigint | app | the group's library in zotero.libraries, which the app adds with the group (groups.T1) |
| `name` | text | user | the group's name, never empty |
| `description` | text | user | what the group is for, as plain text; `''` when not given |
| `libraryEditing` | text | user | who may edit the group's library: `members` (every member; the default when not given) or `admins` (only the owner and admins; the other members only read it). Read by `zotero_library_editable` |

Writes you may make:
- `groups.A2` The user adds groups, giving name and, if wanted, description and libraryEditing.
- `groups.A3` The owner and admins of a group (role `owner` or `admin` in zotero.groupMembers) change its name, description and libraryEditing.
- `groups.A4` The owner of a group deletes it.

What the app does with a write:
- `groups.T1` When a group is added, the app adds a zotero.libraries row of type `group` and sets the group's libraryID to it. It also adds a zotero.groupMembers row that makes the user who added the group its owner (role `owner`).
- `groups.T2` When a group is deleted, the app deletes its zotero.groupMembers rows. It also deletes the zotero.items, zotero.collections, zotero.savedSearches and zotero.tags rows whose libraryID is the group's library, and items.T2, items.T4, collections.T1 and savedSearches.T1 run for those rows. Last, it deletes the group's zotero.libraries row.
- `groups.T3` When a group is added, before groups.T1, the app sets groupID to one more than the largest groupID of zotero.groups (1 for the first).

Checked at COMMIT:
- `groups.S1` name is not NULL and not empty, description is not NULL, and libraryEditing is `members` or `admins`.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.
- `across.S8` Every zotero.libraries row of type `group` is the libraryID of exactly one zotero.groups row, and every zotero.groups row has exactly one zotero.groupMembers row with role `owner`.

## zotero.groupMembers (stored)
One member of one group and the member's role in it.

| column | type | set by | what it holds |
|---|---|---|---|
| `groupID` | bigint | user, app | the group; links to zotero.groups |
| `userID` | text | user, app | the member, a user of the app (what `me()` returns for that user). A user is in a group at most once (the DB refuses a second row with the same groupID and userID) |
| `role` | text | user, app | `owner` (the user who made the group, groups.T1), `admin` or `member`. Together with the group's libraryEditing it decides whether the member may edit the group's library (`zotero_library_editable`) |

Writes you may make:
- `groupMembers.A2` The owner and admins of a group add rows to it with role `member` or `admin` and change the role of its rows from `member` to `admin` or back. They also delete its rows whose role is not `owner`. groupID and userID do not change.
- `groupMembers.A3` The user deletes the user's own row when its role is not `owner` (leaving the group).

Checked at COMMIT:
- `groupMembers.S1` role is `owner`, `admin` or `member`.
- `groupMembers.S2` A group has at most one row with role `owner`.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.
- `across.S8` Every zotero.libraries row of type `group` is the libraryID of exactly one zotero.groups row, and every zotero.groups row has exactly one zotero.groupMembers row with role `owner`.

## zotero.items (stored)
One item of the library: a regular item (book, article, web page, …), a note or an attachment, with its type and when it was added and last changed.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | app | the item; a new id from `zotero_random_id('items', 'itemID', 16383)` |
| `itemTypeID` | bigint | user | its type; links to zotero.itemTypes. 1 is a note, 14 an attachment, every other type a regular item |
| `dateAdded` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the item was added, written as `YYYY-MM-DD HH:MM:SS` (a space between date and time, no zone suffix) |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | written as `YYYY-MM-DD HH:MM:SS` (a space between date and time, no zone suffix): when its type, fields, creators, note text or parent last changed (items.T1, itemData.T1, itemCreators.T1, itemNotes.T2, itemAttachments.T1); the time it was added for a new item. Adding or removing tags, related items or collections does not change it |
| `libraryID` | bigint | user, app | the library the item is in; links to zotero.libraries. NULL is library 1, as in every row from before 1.0.0-redline. The user gives it when adding an item and changes it to move a top-level item to another library (items.A5); the app moves the item's child notes and attachments with it, except linked files (linkMode 2), which stay in the old library as top-level attachments (items.T3) |

Writes you may make:
- `items.A2` The user adds items, giving itemTypeID and libraryID, in a library the user can edit (`zotero_library_editable(libraryID)`).
- `items.A3` The user changes the itemTypeID of a regular item in a library the user can edit to another type that is neither note (1) nor attachment (14); the type of a note or an attachment does not change.
- `items.A4` The user deletes items in a library the user can edit, which erases them for good. Moving an item to the trash is a zotero.deletedItems row instead.
- `items.A5` The user changes the libraryID of a top-level item (one that no zotero.itemNotes or zotero.itemAttachments row names by itemID with a sourceItemID) that is not in zotero.deletedItems. Both the old and the new library must be ones the user can edit. Child notes and attachments are not moved on their own: they follow their parent (items.T3), except linked files (linkMode 2), which stay in the old library. A top-level linked file cannot move to a group's library (across.S10).

What the app does with a write:
- `items.T1` When an item's itemTypeID changes, the app goes through the item's zotero.itemData rows whose field zotero.itemTypeFields does not list for the new type: it takes the row's base field (the field itself when zotero.baseFieldMappings has it as a baseFieldID, else the baseFieldID mapped to it for the old type), and when the new type has a field for that base field (the fieldID mapped from it for the new type in zotero.baseFieldMappings, or the base field itself when zotero.itemTypeFields lists it for the new type) and the item has no value in that field yet (when it has one, that existing value wins), adds a row for that field with the row's value; then it deletes the row. Then the app writes every non-empty field of the item again, the converted ones included, with the field's displayed text: for a field that is not a date field this is the stored value, so the row keeps its valueID (and a converted row gets the same valueID as the row it replaces); for a date field (date 14, issueDate 52, dateDecided 96, dateEnacted 100) it is the part of the value after the `YYYY-MM-DD ` prefix, so the row points to the zotero.itemDataValues row whose value is `zotero_str_to_multipart` of that part, adding that row when no row holds it. It also sets creatorTypeID to 2 (contributor) in the item's zotero.itemCreators rows whose creator type zotero.itemTypeCreatorTypes does not list for the new type, and sets dateModified to the current time.
- `items.T2` When an item is deleted, the app deletes its rows in zotero.collectionItems, zotero.itemCreators, zotero.itemNotes, zotero.itemNoteTitles, zotero.itemAttachments, zotero.itemTags and zotero.itemData and the zotero.itemSeeAlso rows that name it as itemID or linkedItemID; when the item is an attachment, also deletes its zotero.fulltextItems, zotero.fulltextItemWords and zotero.epubChapters rows (only attachments have them) and, when its linkMode is not 3, adds a zotero.storageTasks row that removes its storage folder; sets sourceItemID to NULL in the zotero.itemNotes and zotero.itemAttachments rows whose sourceItemID is the item (its child notes and attachments become top-level items and keep their dateModified; the app itself unlinks children only when the deleted item is a regular item, and the port doing it for any item is accepted); and then deletes the zotero.creators rows that no zotero.itemCreators row uses, the zotero.tags rows of the deleted item's library (a NULL libraryID counting as library 1) that no zotero.itemTags row uses and the zotero.fulltextWords rows that no zotero.fulltextItemWords row uses. The app runs this purge only when the item is deleted through `Zotero.Items.erase` (the window's Delete); a deletion through `Item.erase` alone (the item pane's removal of a child note or attachment, `Collection.erase(true)`) leaves those rows until the next purge, and the port purging on every deletion is accepted. The item's zotero.annotations and zotero.highlights rows and the zotero.itemDataValues rows it used stay.
- `items.T3` When an item's libraryID changes, the app does six things. It gives the same libraryID to the item's child notes and attachments, which are the items whose zotero.itemNotes or zotero.itemAttachments row names the item as sourceItemID, except the child attachments whose linkMode in zotero.itemAttachments is 2 (linked files); this trigger runs for the moved children in turn. The linked-file children stay in the old library and become top-level attachments: the app sets their sourceItemID to NULL. It deletes the item's zotero.collectionItems rows, whose collections are in the old library. It deletes the zotero.itemSeeAlso rows that link the item to an item of another library. It replaces each of the item's zotero.itemTags rows by a row for the tag of the new library with the same tag and tagType, adding that tag to zotero.tags when the new library has none; itemTags.T4 then purges the old library's tags that no item uses. When the item has a zotero.fulltextItems row (an indexed attachment, the item itself or, as the trigger runs for them, each moved child), it gives that row a new textVersion from the counter, so that the readers of the new library find the attachment's text as changed. Last, it sets the item's dateModified to the current time.
- `items.T4` When an item is deleted, the app also deletes its zotero.deletedItems row and the zotero.fulltextTasks and zotero.documentRecognitions rows whose itemID is the item. It sets parentItemID to NULL in the zotero.documentRecognitions rows that name the item. When items.T2 adds a zotero.storageTasks row for the item, the app sets that row's libraryID to the item's libraryID.

Checked at COMMIT:
- `across.S2` Every zotero.itemData row has a field that zotero.itemTypeFields lists for the itemTypeID of its item in zotero.items.
- `across.S3` An item in zotero.items of type note (1) has a row in zotero.itemNotes and a row in zotero.itemNoteTitles; an item of type attachment (14) has a row in zotero.itemAttachments; zotero.itemNotes rows belong to notes or attachments, zotero.itemNoteTitles rows to notes and zotero.itemAttachments rows to attachments.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S6` Rows that link items, tags and collections stay within one library, a NULL libraryID counting as library 1. A note's or an attachment's sourceItemID in zotero.itemNotes or zotero.itemAttachments names an item in zotero.items of the same library. The two items of a zotero.itemSeeAlso row are in the same library. The item of a zotero.collectionItems row is in the library of its collection in zotero.collections. The item of a zotero.itemTags row is in the library of its tag in zotero.tags. A collection's parentCollectionID in zotero.collections names a collection of the same library.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.
- `across.S10` An attachment in zotero.itemAttachments with linkMode 2 is an item in zotero.items whose library in zotero.libraries has type `user` (a NULL libraryID counting as library 1). This refuses adding a linked file to a group's library (itemAttachments.A2) and moving a top-level linked file to one (items.A5).

## zotero.itemDataValues (stored)
One distinct field value, shared by every item field that holds it.

| column | type | set by | what it holds |
|---|---|---|---|
| `valueID` | bigint | app | the value; a new id from `zotero_random_id('itemDataValues', 'valueID', 2097152)` |
| `value` | text | user, app | the value as text, never empty, stored as given (1.0.0 does no trimming or newline cleanup); a field set to `false`, `''` or the number 0 is cleared (its zotero.itemData row is deleted) instead of being stored. Values of date fields are multipart dates `YYYY-MM-DD <the date as written>` (itemData.T2), with `00` for an unknown month or day and `0000` for an unknown year; values of accessDate are SQL dates or date-times (`YYYY-MM-DD` or `YYYY-MM-DD HH:MM:SS`, UTC). `value` is an SQL keyword |
| `addedBy` | text | app | the user who added the value; NULL for a value the app added (itemData.T2, items.T1, itemAttachments.T3, zotero_recognize_document) and for the rows from before 1.0.0-redline. It lets the user see a value the user has just added before an item uses it |

What the app does on every add and delete:
- When you add a row, the app sets `addedBy` to you (me()); do not give it.

Writes you may make:
- `itemDataValues.A2` The user adds a value when no row the user can see holds it as text; values are not changed or deleted. (The app adds a second row for a digit-only value changed on a saved item, because it stores that value as an integer and looks values up as text; the port does not reproduce this.)

What the app does with a write:
- `itemDataValues.T1` When a row with the value `CURRENT_TIMESTAMP` is added, the app stores the current time as `YYYY-MM-DD HH:MM:SS` (UTC) in its place.

Checked at COMMIT:
- `itemDataValues.S1` value is not NULL and not empty.
- `across.S1` In zotero.itemData, every row of field date (14), accessDate (27), issueDate (52), dateDecided (96) or dateEnacted (100) points to a zotero.itemDataValues value that begins with a SQL date: four digits read as a year from 0 to 9999, `-`, two digits for a month from 00 to 12, `-`, two digits for a day from 00 to 31.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.

## zotero.itemData (stored)
One field of one item and the value it holds.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the item; links to zotero.items |
| `fieldID` | bigint | user | the field; links to zotero.fields. An item has at most one row per field (the DB refuses a second row with the same itemID and fieldID); a field without a value has no row |
| `valueID` | bigint | user, app | the value; links to zotero.itemDataValues |

Writes you may make:
- `itemData.A2` The user adds rows, changes their valueID and deletes them (clearing the field) for items in a library the user can edit; itemID and fieldID do not change.

What the app does with a write:
- `itemData.T1` When a row is added, its valueID changes or it is deleted, other than by items.T2, the app sets the item's dateModified in zotero.items to the current time.
- `itemData.T2` When a row of a date field — date (14) or a field that zotero.baseFieldMappings maps from date: issueDate (52), dateDecided (96), dateEnacted (100) — is added or its valueID changes, and its value in zotero.itemDataValues does not begin with four digits, `-`, two digits, `-`, two digits and a space, the app points the row to the zotero.itemDataValues row whose value is `zotero_str_to_multipart(value)`, adding that row when no row holds it.

Checked at COMMIT:
- `across.S1` In zotero.itemData, every row of field date (14), accessDate (27), issueDate (52), dateDecided (96) or dateEnacted (100) points to a zotero.itemDataValues value that begins with a SQL date: four digits read as a year from 0 to 9999, `-`, two digits for a month from 00 to 12, `-`, two digits for a day from 00 to 31.
- `across.S2` Every zotero.itemData row has a field that zotero.itemTypeFields lists for the itemTypeID of its item in zotero.items.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.

## zotero.itemNotes (stored)
The text of one note item or the note of one attachment, and the parent of a note item.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the note item or attachment; links to zotero.items |
| `sourceItemID` | bigint | user, app | for a note item, the item it is a child note of; NULL for a top-level note, and NULL in an attachment's row (an attachment's parent is in zotero.itemAttachments). The app sets it to NULL when the parent is deleted (items.T2) |
| `note` | text | user | the text, plain text with newlines; `''` for an empty note. A link to another item made by `zotero_item_link` is plain text in it, and the note editor opens it through zotero.openRequests |

Writes you may make:
- `itemNotes.A2` The user adds, for an item in a library the user can edit, the row of a note item, with sourceItemID NULL or a regular item (not a note or an attachment), and the row of an attachment, with sourceItemID NULL.
- `itemNotes.A3` For items in a library the user can edit, the user changes note. The user also changes the sourceItemID of a note item's row to NULL or to any existing item (a regular item, a note, an attachment or the note itself) of the same library (across.S6). An item that does not exist is refused (across.S4), as the app's `setSource` with the patched existence check does.

What the app does with a write:
- `itemNotes.T1` When the row of a note item is added or its note changes, the app writes the note's title to zotero.itemNoteTitles (adding the item's row when it has none): the first 80 characters of note, cut before the first newline among them; `''` for an empty note.
- `itemNotes.T2` When note changes, or sourceItemID changes other than by items.T2, the app sets the item's dateModified in zotero.items to the current time. (The app's `updateNote` has no change check and also does this, rewriting the note, when it is given the same text; the port stamps only a change.)
- `itemNotes.T3` When the sourceItemID of a top-level note (NULL) is set to an item, the app moves the note's zotero.collectionItems rows to that item: in each of those collections the item takes the note's row with its orderIndex, and the item's own row in that collection, if it had one, is dropped.

Checked at COMMIT:
- `across.S3` An item in zotero.items of type note (1) has a row in zotero.itemNotes and a row in zotero.itemNoteTitles; an item of type attachment (14) has a row in zotero.itemAttachments; zotero.itemNotes rows belong to notes or attachments, zotero.itemNoteTitles rows to notes and zotero.itemAttachments rows to attachments.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S6` Rows that link items, tags and collections stay within one library, a NULL libraryID counting as library 1. A note's or an attachment's sourceItemID in zotero.itemNotes or zotero.itemAttachments names an item in zotero.items of the same library. The two items of a zotero.itemSeeAlso row are in the same library. The item of a zotero.collectionItems row is in the library of its collection in zotero.collections. The item of a zotero.itemTags row is in the library of its tag in zotero.tags. A collection's parentCollectionID in zotero.collections names a collection of the same library.
- `across.S9` A note or an attachment whose parent (its sourceItemID in zotero.itemNotes or zotero.itemAttachments) has a zotero.deletedItems row has one too: the children of an item in the trash are in the trash.

## zotero.itemNoteTitles (stored)
The title of one note item, shown in the item list.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | app | the note item; links to zotero.itemNotes |
| `title` | text | app | the note's first line, at most 80 characters (itemNotes.T1) |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S3` An item in zotero.items of type note (1) has a row in zotero.itemNotes and a row in zotero.itemNoteTitles; an item of type attachment (14) has a row in zotero.itemAttachments; zotero.itemNotes rows belong to notes or attachments, zotero.itemNoteTitles rows to notes and zotero.itemAttachments rows to attachments.

## zotero.itemAttachments (stored)
One attachment: its parent, how its file or link is kept, its MIME type, character set and file path.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the attachment item; links to zotero.items |
| `sourceItemID` | bigint | user, app | the item it is attached to; NULL for a top-level attachment. The app sets it to NULL when the parent is deleted (items.T2) |
| `linkMode` | bigint | user | 0 imported file (a copy in the storage folder), 1 imported URL (a saved snapshot of a page), 2 linked file (a file elsewhere on the computer; only in personal libraries, since its path is on the computer of the user who linked it, across.S10), 3 linked URL (a link only; the URL is the item's url field, fieldID 1, in zotero.itemData) |
| `mimeType` | text | user | the MIME type, e.g. `application/pdf`; NULL when unknown |
| `charsetID` | bigint | user | the character set; links to zotero.charsets; NULL when unknown |
| `path` | text | user | for linkMode 0 and 1, the file's path relative to the storage folder, `<itemID>/<file name>`; for linkMode 2, the file's absolute path on Linux (its persistent descriptor), and NULL when the file did not exist when the attachment was created; NULL for linkMode 3. The file itself is not part of the state; `zotero_attachment_file` gives its absolute path |
| `originalPath` | text | app | unused; NULL |

Writes you may make:
- `itemAttachments.A2` The user adds, for an item in a library the user can edit, the row of an attachment item, with sourceItemID NULL or an item that is not an attachment.
- `itemAttachments.A3` For attachments in a library the user can edit, the user changes sourceItemID and path. sourceItemID may become NULL or any existing item of the same library (across.S6), a note, an attachment or the attachment itself included. An item that does not exist is refused (across.S4), as the app's `setSource` with the patched existence check does.

What the app does with a write:
- `itemAttachments.T1` When sourceItemID changes other than by items.T2, the app sets the attachment's dateModified in zotero.items to the current time.
- `itemAttachments.T2` When the sourceItemID of a top-level attachment (NULL) is set to an item, the app moves the attachment's zotero.collectionItems rows to that item: in each of those collections the item takes the attachment's row with its orderIndex, and the item's own row in that collection, if it had one, is dropped.
- `itemAttachments.T3` When the row of an attachment whose linkMode is 3 (linked URL) is added, the app stamps the attachment's accessDate (field 27) with the current time: the attachment's zotero.itemData row for field 27 (added when it has none, else its valueID changed) points to the zotero.itemDataValues row whose value is the current time as `YYYY-MM-DD HH:MM:SS` (UTC), adding that row when no row holds it. The user gives the attachment's url (field 1) and title (field 110) rows. For linkMode 1 (imported URL) the app does not stamp it on its own, because whether the app sets accessDate depends on the call. `_addToDB` sets accessDate only when it creates the attachment item itself (as for `createMissingAttachment`). `importFromURL` and `importFromDocument` set it to `CURRENT_TIMESTAMP` themselves before they pass the item's id to `_addToDB`. `importSnapshotFromFile` creates the item with only title and url and leaves accessDate out. So for linkMode 1 the user gives the accessDate row (with the value `CURRENT_TIMESTAMP`, itemDataValues.T1) or none.
- `itemAttachments.T4` When the row of an attachment whose linkMode is 0, 1 or 2 is added with a path that is not NULL, or its path changes to another path that is not NULL, the app adds a zotero.fulltextTasks row for the attachment, so that its text is extracted again.

Checked at COMMIT:
- `itemAttachments.S1` linkMode is 0, 1, 2 or 3.
- `itemAttachments.S2` path is NULL when linkMode is 3.
- `across.S3` An item in zotero.items of type note (1) has a row in zotero.itemNotes and a row in zotero.itemNoteTitles; an item of type attachment (14) has a row in zotero.itemAttachments; zotero.itemNotes rows belong to notes or attachments, zotero.itemNoteTitles rows to notes and zotero.itemAttachments rows to attachments.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S6` Rows that link items, tags and collections stay within one library, a NULL libraryID counting as library 1. A note's or an attachment's sourceItemID in zotero.itemNotes or zotero.itemAttachments names an item in zotero.items of the same library. The two items of a zotero.itemSeeAlso row are in the same library. The item of a zotero.collectionItems row is in the library of its collection in zotero.collections. The item of a zotero.itemTags row is in the library of its tag in zotero.tags. A collection's parentCollectionID in zotero.collections names a collection of the same library.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.
- `across.S9` A note or an attachment whose parent (its sourceItemID in zotero.itemNotes or zotero.itemAttachments) has a zotero.deletedItems row has one too: the children of an item in the trash are in the trash.
- `across.S10` An attachment in zotero.itemAttachments with linkMode 2 is an item in zotero.items whose library in zotero.libraries has type `user` (a NULL libraryID counting as library 1). This refuses adding a linked file to a group's library (itemAttachments.A2) and moving a top-level linked file to one (items.A5).

## zotero.deletedItems (stored)
One item in the trash of its library, and when it was moved there. The item stays with all its rows until it is restored (its row here is deleted) or erased (items.A4).

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the item in the trash; links to zotero.items. An item is in the trash at most once (the DB refuses a second row) |
| `dateDeleted` | timestamp(0) with time zone (the state schema's time (ISO 8601 text in UTC; moment)) | app | when the item was moved to the trash (deletedItems.T1), written as `YYYY-MM-DD HH:MM:SS` (a space between date and time, no zone suffix) |

Writes you may make:
- `deletedItems.A2` The user adds rows (moving items to the trash) and deletes them (restoring the items) for items in a library the user can edit. Any number of rows may be written in one statement or transaction.

What the app does with a write:
- `deletedItems.T1` When a row is added, the app sets its dateDeleted to the current time.
- `deletedItems.T2` When a row is added for an item, the app adds rows for the item's child notes and attachments that have none. These children are the items whose zotero.itemNotes or zotero.itemAttachments row names the item as sourceItemID.
- `deletedItems.T3` When a row is deleted other than by items.T4, the app also deletes the rows of the item's child notes and attachments. It also deletes the row of the item's parent, the item that its zotero.itemNotes or zotero.itemAttachments row names as sourceItemID, so the parent is restored with it.

Checked at COMMIT:
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.
- `across.S9` A note or an attachment whose parent (its sourceItemID in zotero.itemNotes or zotero.itemAttachments) has a zotero.deletedItems row has one too: the children of an item in the trash are in the trash.

## zotero.storageTasks (stored)
One removal of a deleted attachment's storage folder from disk, queued by the deletion and run by the server after COMMIT: which attachment and library, and how it went.

| column | type | set by | what it holds |
|---|---|---|---|
| `taskID` | bigint (the state schema's integer, key) | app | the task; a new unused number |
| `itemID` | bigint | app | the deleted attachment (linkMode 0, 1 or 2) whose folder `storage/<itemID>/` in the profile's `zotero/storage` folder is removed with everything in it; the zotero.items row no longer exists |
| `status` | text | app | NULL until the server has run the task; then `done` (the folder was removed, or did not exist, as is usual for a linked file) or `failed` |
| `error` | text | app | why the removal failed; NULL otherwise. The app only reports such an error: the deletion stands |
| `libraryID` | bigint | app | the library the attachment was in (items.T4); NULL is library 1, as in the rows from before 1.0.0-redline |

Writes you may make: none (you may only read this table).

## zotero.tags (stored)
One tag of one library: its text and whether the user or a translator made it.

| column | type | set by | what it holds |
|---|---|---|---|
| `tagID` | bigint | app | the tag; a new id from `zotero_random_id('tags', 'tagID', 16383)` |
| `tag` | text | user | the tag's text. Two tags of the same library may have the same text only with different tagType (the DB refuses a second row with the same library, tag and tagType, a NULL libraryID counting as library 1); tags of different libraries are separate rows even with the same text |
| `tagType` | bigint | user, app | 0 a user tag, 1 an automatic tag (added by a translator saving from a web page or search; an import's tags are 0 unless the file marks them automatic); renaming makes a tag 0 (tags.T1) |
| `libraryID` | bigint | user, app | the library the tag belongs to; links to zotero.libraries; NULL is library 1, as in the rows from before 1.0.0-redline. Only items of that library carry it (across.S6). The app adds tags in a library when an item moves there (items.T3) |

Writes you may make:
- `tags.A2` The user adds tags, giving tag, tagType and libraryID, in a library the user can edit.
- `tags.A3` The user changes the tag (renames it) of tags in a library the user can edit; libraryID does not change.
- `tags.A4` The user deletes tags of a library the user can edit, which removes them from every item of that library (tags.T2). (The app's `Tags.remove` does nothing for a tag that no item uses, so the tag stays until the next purge of its library, itemTags.T4 or items.T2; the port deleting it at once is accepted.)

What the app does with a write:
- `tags.T1` When the tag column is written, even with the same text, the app sets tagType to 0; when another tag of the same library with tagType 0 already has the new text, the app instead moves this tag's zotero.itemTags rows to that tag (an item that already has that tag keeps one row) and deletes this tag.
- `tags.T2` When a tag is deleted, the app deletes its zotero.itemTags rows (in the app, `Tags.remove` does this, and deletes the tag, only for a tag that items use; see tags.A4).

Checked at COMMIT:
- `tags.S1` tag is not NULL and not empty. (Only the app's `Item.addTag` refuses an empty tag; `Tags.add` and `Tags.rename` accept `''`, and the port refusing it there is accepted.)
- `tags.S2` tagType is 0 or 1.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S6` Rows that link items, tags and collections stay within one library, a NULL libraryID counting as library 1. A note's or an attachment's sourceItemID in zotero.itemNotes or zotero.itemAttachments names an item in zotero.items of the same library. The two items of a zotero.itemSeeAlso row are in the same library. The item of a zotero.collectionItems row is in the library of its collection in zotero.collections. The item of a zotero.itemTags row is in the library of its tag in zotero.tags. A collection's parentCollectionID in zotero.collections names a collection of the same library.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.

## zotero.itemTags (stored)
One tag given to one item.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the item; links to zotero.items |
| `tagID` | bigint | user | the tag; links to zotero.tags; a tag of the item's library (across.S6) |

Writes you may make:
- `itemTags.A2` The user adds and deletes rows of items in a library the user can edit.

What the app does with a write:
- `itemTags.T1` When a row is added that already exists, the app does nothing.
- `itemTags.T2` When an item is given a tag with tagType 1 while zotero.tags has a tag of the item's library with tagType 0 and the same text, the app does not add the row, and deletes the tagType 1 tag it was about to link when no zotero.itemTags row uses it (the app skips before creating that tag).
- `itemTags.T3` When an item is given a tag with tagType 0 while zotero.tags has a tag of the item's library with tagType 1 and the same text, the app deletes the item's row for that tagType 1 tag.
- `itemTags.T4` When a row is deleted, other than by items.T2 (which purges on its own) or by the merge of tags.T1, the app deletes the zotero.tags rows of the library of the row's item (a NULL libraryID counting as library 1) that no zotero.itemTags row uses; for a row that items.T3 replaces, that is the library the item moved from. Tags of other libraries stay. In the app, whose database is one library, this purge runs over the whole database for `removeTag`, `removeAllTags`, `Tags.remove` of a tag that items use and `Items.erase`; it does not run for the itemTags rows that `Item.erase` alone deletes, and the merge of tags.T1 deletes only the old tag.

Checked at COMMIT:
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S6` Rows that link items, tags and collections stay within one library, a NULL libraryID counting as library 1. A note's or an attachment's sourceItemID in zotero.itemNotes or zotero.itemAttachments names an item in zotero.items of the same library. The two items of a zotero.itemSeeAlso row are in the same library. The item of a zotero.collectionItems row is in the library of its collection in zotero.collections. The item of a zotero.itemTags row is in the library of its tag in zotero.tags. A collection's parentCollectionID in zotero.collections names a collection of the same library.

## zotero.itemSeeAlso (stored)
One "related" link between two items; the link holds both ways.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | one of the two items; links to zotero.items |
| `linkedItemID` | bigint | user | the other item; links to zotero.items. An item's related items are the other side of every row that names it in either column; both are in the same library (across.S6) |

Writes you may make:
- `itemSeeAlso.A2` The user adds and deletes rows whose two items are in a library the user can edit.

What the app does with a write:
- `itemSeeAlso.T1` When a row is added that links an item to itself, or links two items that a row already links in either direction, the app does nothing.

Checked at COMMIT:
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S6` Rows that link items, tags and collections stay within one library, a NULL libraryID counting as library 1. A note's or an attachment's sourceItemID in zotero.itemNotes or zotero.itemAttachments names an item in zotero.items of the same library. The two items of a zotero.itemSeeAlso row are in the same library. The item of a zotero.collectionItems row is in the library of its collection in zotero.collections. The item of a zotero.itemTags row is in the library of its tag in zotero.tags. A collection's parentCollectionID in zotero.collections names a collection of the same library.

## zotero.creators (stored)
One name of a person or organisation, shared by every item that lists it as a creator.

| column | type | set by | what it holds |
|---|---|---|---|
| `creatorID` | bigint | app | the creator; a new id from `zotero_random_id('creators', 'creatorID', 16383)` |
| `firstName` | text | user | the first name; `''` when none and always `''` when fieldMode is 1 |
| `lastName` | text | user | the last name, or the whole name when fieldMode is 1; `''` when none |
| `fieldMode` | bigint | user | 0 the name has two fields (first and last), 1 one field (e.g. an organisation) |
| `addedBy` | text | app | the user who added the creator; NULL for a creator the app added (zotero_recognize_document) and for the rows from before 1.0.0-redline. It lets the user see a creator the user has just added before an item uses it |

What the app does on every add and delete:
- When you add a row, the app sets `addedBy` to you (me()); do not give it.

Writes you may make:
- `creators.A2` The user adds creators when no row the user can see has the same firstName, lastName and fieldMode; creators are not changed or deleted by the user (the app deletes unused ones when an item is deleted, items.T2; the app itself does so only on `Zotero.Items.erase`, not on `Item.erase` alone, and an edit that replaces an item's creator never deletes the old one, which stays until the next purge).

Checked at COMMIT:
- `creators.S1` fieldMode is 0 or 1, and firstName is `''` when fieldMode is 1.
- `creators.S2` firstName and lastName are not NULL, and at least one of them is not empty.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.

## zotero.itemCreators (stored)
One creator of one item: who, in what role and at which position.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | user | the item; links to zotero.items |
| `creatorID` | bigint | user | the creator; links to zotero.creators |
| `creatorTypeID` | bigint | user, app | the role; links to zotero.creatorTypes; 1 (author) when not given. The app sets it to 2 (contributor) when the item's new type does not have the role (items.T1) |
| `orderIndex` | bigint | user | the creator's position in the item's list, from 0 |

Writes you may make:
- `itemCreators.A2` The user adds rows, changes their creatorID, creatorTypeID and orderIndex, and deletes them, for items in a library the user can edit.

What the app does with a write:
- `itemCreators.T1` When a row is added, changed or deleted, other than by items.T2, the app sets the item's dateModified in zotero.items to the current time.

Checked at COMMIT:
- `itemCreators.S1` The rows of an item have the orderIndex values 0, 1, …, n−1, one row at each position.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.

## zotero.collections (stored)
One collection: its name and the collection it is in.

| column | type | set by | what it holds |
|---|---|---|---|
| `collectionID` | bigint | app | the collection; a new id from `zotero_random_id('collections', 'collectionID', 16383)` |
| `collectionName` | text | user | the name |
| `parentCollectionID` | bigint | user | the collection it is a subcollection of; NULL for a top-level collection |
| `libraryID` | bigint | user | the library the collection belongs to; links to zotero.libraries; NULL is library 1, as in the rows from before 1.0.0-redline. Given when the collection is added and not changed; its subcollections and items are in the same library (across.S6) |

Writes you may make:
- `collections.A2` The user adds collections, giving libraryID, in a library the user can edit.
- `collections.A3` The user changes collectionName and parentCollectionID of collections in a library the user can edit; libraryID does not change.
- `collections.A4` The user deletes collections in a library the user can edit.

What the app does with a write:
- `collections.T1` When a collection is deleted, the app deletes its subcollections, theirs in turn, and the zotero.collectionItems rows of the collection and of all those subcollections; the items themselves stay. This is the app's `Collection.erase()` as the window calls it; the API's `erase(true)` also deletes the items in those collections, each through `Item.erase` (items.T2, without the app's purge), which here is the user deleting those items (items.A4).

Checked at COMMIT:
- `collections.S1` collectionName is not NULL and not empty.
- `collections.S2` parentCollectionID is NULL or another collection's collectionID, and following parentCollectionID from any collection never comes back to it.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S6` Rows that link items, tags and collections stay within one library, a NULL libraryID counting as library 1. A note's or an attachment's sourceItemID in zotero.itemNotes or zotero.itemAttachments names an item in zotero.items of the same library. The two items of a zotero.itemSeeAlso row are in the same library. The item of a zotero.collectionItems row is in the library of its collection in zotero.collections. The item of a zotero.itemTags row is in the library of its tag in zotero.tags. A collection's parentCollectionID in zotero.collections names a collection of the same library.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.

## zotero.collectionItems (stored)
One item in one collection, with its place in the collection.

| column | type | set by | what it holds |
|---|---|---|---|
| `collectionID` | bigint | user | the collection; links to zotero.collections |
| `itemID` | bigint | user | the item; links to zotero.items; an item of the collection's library (across.S6). An item is in a collection at most once (the DB refuses a second row) |
| `orderIndex` | bigint | app | one more than the largest orderIndex in the collection when the row was added, 0 for the collection's first row |

Writes you may make:
- `collectionItems.A2` The user adds and deletes rows of collections in a library the user can edit.

What the app does with a write:
- `collectionItems.T1` When a row is added for an item already in the collection, the app does nothing.

Checked at COMMIT:
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S6` Rows that link items, tags and collections stay within one library, a NULL libraryID counting as library 1. A note's or an attachment's sourceItemID in zotero.itemNotes or zotero.itemAttachments names an item in zotero.items of the same library. The two items of a zotero.itemSeeAlso row are in the same library. The item of a zotero.collectionItems row is in the library of its collection in zotero.collections. The item of a zotero.itemTags row is in the library of its tag in zotero.tags. A collection's parentCollectionID in zotero.collections names a collection of the same library.

## zotero.savedSearches (stored)
One saved search: its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `savedSearchID` | bigint | app | the saved search; a new id from `zotero_random_id('savedSearches', 'savedSearchID', 16383)` |
| `savedSearchName` | text | user | the name |
| `libraryID` | bigint | user | the library the search belongs to and searches (`zotero_search_items`); links to zotero.libraries; NULL is library 1, as in the rows from before 1.0.0-redline. Given when the search is added and not changed |

Writes you may make:
- `savedSearches.A2` The user adds saved searches, giving libraryID, in a library the user can edit. The user also changes the savedSearchName of saved searches in such a library and deletes them; libraryID does not change. Any number of saved searches may be added or changed in one statement or transaction.

What the app does with a write:
- `savedSearches.T1` When a saved search is deleted, the app deletes its zotero.savedSearchConditions rows.

Checked at COMMIT:
- `savedSearches.S1` savedSearchName is not NULL and not empty.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.

## zotero.savedSearchConditions (stored)
One condition of a saved search: what it tests, how and against which value.

| column | type | set by | what it holds |
|---|---|---|---|
| `savedSearchID` | bigint | user | the saved search; links to zotero.savedSearches |
| `searchConditionID` | bigint | user | the condition's number within the search, from 1 |
| `condition` | text | user | what it tests: a condition name, optionally followed by `/` and a mode (e.g. `fulltextWord/...`); see across.S5. `condition` is an SQL keyword |
| `operator` | text | user | how it tests, e.g. `is`, `contains`, `isBefore`; NULL for `blockStart` and `blockEnd`. `operator` is an SQL keyword |
| `value` | text | user | the value tested against (an id for `collectionID`, `savedSearchID`, `itemTypeID`, `fileTypeID`, `tagID`; text otherwise); NULL when empty |
| `required` | bigint | user | 1 when the condition must match even if the search's joinMode is `any`; NULL otherwise |

Writes you may make:
- `savedSearchConditions.A2` The user adds rows, changes their condition, operator, value and required, and deletes them, for saved searches in a library the user can edit.

Checked at COMMIT:
- `savedSearchConditions.S1` searchConditionID is 1 or more, and required is 1 or NULL.
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S5` In zotero.savedSearchConditions, the part of condition before any `/` and the operator go together as follows: `noChildren`, `includeParentsAndChildren`, `includeParents`, `includeChildren` and `recursive` with `true` or `false`; `joinMode` with `any` or `all`; `savedSearchID`, `collectionID`, `itemTypeID`, `fileTypeID` and `tagID` with `is` or `isNot`; `quicksearch`, `tag` and `creator` with `is`, `isNot`, `contains` or `doesNotContain`; `blockStart` and `blockEnd` with a NULL operator; `dateAdded`, `dateModified`, `datefield`, `date` and `accessDate` with `is`, `isNot`, `isBefore`, `isAfter` or `isInTheLast`; `note`, `childNote`, `annotation`, `fulltextWord` and `fulltextContent` with `contains` or `doesNotContain`; `numberfield`, `pages`, `section`, `seriesNumber` and `issue` with `is`, `isNot`, `contains`, `doesNotContain`, `isLessThan` or `isGreaterThan`; and `field` or any other fieldName of zotero.fields with `is`, `isNot`, `contains` or `doesNotContain`.

## zotero.fulltextTasks (stored)
One extraction of one attachment file's text for the full-text index, queued by the app or the user and run by the server after COMMIT: which attachment, and how it went.

| column | type | set by | what it holds |
|---|---|---|---|
| `taskID` | bigint (the state schema's integer, key) | app | the task; a new unused number |
| `itemID` | bigint | user, app | the attachment (linkMode 0, 1 or 2) whose file is read; links to zotero.itemAttachments. The app adds a task when the attachment's file is added or its path changes (itemAttachments.T4) |
| `status` | text | app | NULL until the server has run the task; then `done` (the text was extracted and the index written) or `failed` |
| `error` | text | app | why the extraction failed (e.g. `file not found: <path>`, `file type not indexed: <mimeType>`); NULL otherwise. The attachment's index is then left as it was |

Writes you may make:
- `fulltextTasks.A2` The user adds tasks, giving itemID, for attachments whose linkMode is 0, 1 or 2 that the user can see (items.A1), re-extracting their text. A task only re-derives the index from the file and changes no item data, so the user need not be able to edit the library.

What the app does with a write:
- `fulltextTasks.T1` When a row is added, the app sets taskID to one more than the largest taskID of zotero.fulltextTasks (1 for the first).

Checked at COMMIT:
- `fulltextTasks.S1` status is NULL, `done` or `failed`, and error is NULL unless status is `failed`.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.

## zotero.fulltextItems (stored)
One attachment whose file the app has indexed for full-text search, how much of it, and the text extracted from it.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | app | the attachment; links to zotero.items |
| `version` | bigint | app | the index format, 1 |
| `indexedPages` | bigint | app | for a PDF, how many pages were indexed; NULL otherwise or when unknown |
| `totalPages` | bigint | app | for a PDF, its number of pages; NULL otherwise or when unknown |
| `indexedChars` | bigint | app | for a text or HTML file, how many characters were indexed; NULL otherwise |
| `totalChars` | bigint | app | for a text or HTML file, its number of characters; NULL otherwise |
| `content` | text | app | the text extracted from the file (`zotero_fulltext_index`), plain text with newlines, at most 500000 characters; `''` when the file has no text; NULL in the rows from before 1.0.0-redline, until a zotero.fulltextTasks task for the attachment has run |
| `textVersion` | bigint | app | a number taken from a counter that only grows and never gives the same number twice. `zotero_fulltext_index` gives a new one when it adds the row or when content changes, and keeps the old one when it finds the same text again. The app also gives a new one when the attachment moves to another library (items.T3). A program that keeps the largest textVersion it has read finds the attachments whose text changed, or that moved into a library, since then as the rows with a larger one. NULL in the rows from before 1.0.0-redline |

Writes you may make:
- `fulltextItems.A2` The user deletes the rows of attachments in a library the user can edit (clearing the index: all of them, or only those of attachments that are not linked URLs).

What the app does with a write:
- `fulltextItems.T1` When a row is deleted other than by items.T2 (the user clearing the index, fulltextItems.A2), the app deletes the attachment's zotero.epubChapters rows.

## zotero.fulltextWords (stored)
One distinct word found in indexed attachment files.

| column | type | set by | what it holds |
|---|---|---|---|
| `wordID` | bigint | app | the word; one more than the largest wordID when added |
| `word` | text | app | the word in lower case; each word once (the DB refuses a second row with the same word) |

Writes you may make:
- `fulltextWords.A2` The user deletes the words that no zotero.fulltextItemWords row uses (clearing the unused words of the index); a word that an attachment's index still uses, the user's or another user's, stays.

## zotero.fulltextItemWords (stored)
One word that occurs in one indexed attachment.

| column | type | set by | what it holds |
|---|---|---|---|
| `wordID` | bigint | app | the word; links to zotero.fulltextWords |
| `itemID` | bigint | app | the attachment; links to zotero.items |

Writes you may make:
- `fulltextItemWords.A2` The user deletes the rows of attachments in a library the user can edit (clearing the index: all of them, or only those of attachments that are not linked URLs).

## zotero.epubChapters (stored)
One entry of the table of contents (navigation) of an indexed EPUB attachment: which attachment, its place in reading order, its title and where it starts. Derived from the file by `zotero_fulltext_index`, as the full-text index is.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemID` | bigint | app | the EPUB attachment; links to zotero.itemAttachments |
| `orderIndex` | bigint | app | the entry's place in the EPUB's reading order, from 0. An attachment has one row per orderIndex (the DB refuses a second row with the same itemID and orderIndex) |
| `label` | text | app | the chapter title as the EPUB's navigation gives it, e.g. `Chapter 5: Salt and Iron` |
| `cfi` | text | app | the EPUB CFI of the entry's start, e.g. `epubcfi(/6/14!/4/2)`, as `zotero_item_link` takes it to make a `?cfi=` link that `zotero_open_link` opens at the chapter |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.

## zotero.documentRecognitions (stored)
One request to create an item from a standalone document (a PDF or EPUB) that the user saved, run by the server after COMMIT. A row holds the saved attachment, who asked, how it went and which item the app created.

| column | type | set by | what it holds |
|---|---|---|---|
| `recognitionID` | bigint (the state schema's integer, key) | app | the request; a new unused number |
| `userID` | text | app | the user who asked (the user who added the row), usually through the browser connector right after saving the document |
| `itemID` | bigint | user | the saved document: a top-level attachment with a file, mimeType `application/pdf` or `application/epub+zip`; links to zotero.itemAttachments |
| `status` | text | app | NULL while the app is still recognizing the document; `recognized` when it created an item for it; `failed` when it could not, and the user then enters the item's details by hand |
| `parentItemID` | bigint | app | the regular item the app created from the document's content and made the attachment's parent (`zotero_recognize_document`). Its title is its zotero.itemData row for field 110 and its kind is its itemTypeID (e.g. 4 journalArticle, 2 book). NULL until status is `recognized`, and NULL again when that item is deleted (items.T4) |
| `error` | text | app | why no item was created when status is `failed`: `no metadata found`, `file not found: <path>`, `not a PDF or EPUB`, or `the attachment is no longer a top-level attachment`; NULL otherwise |

What the app does on every add and delete:
- When you add a row, the app sets `userID` to you (me()); do not give it.

Writes you may make:
- `documentRecognitions.A2` The user adds rows, giving itemID, for top-level attachments (sourceItemID NULL) whose linkMode is 0 or 1 and whose mimeType is `application/pdf` or `application/epub+zip`, in a library the user can edit.
- `documentRecognitions.A3` The user deletes the user's own rows.

What the app does with a write:
- `documentRecognitions.T1` When a row is added, the app sets recognitionID to one more than the largest recognitionID of zotero.documentRecognitions (1 for the first).

Checked at COMMIT:
- `documentRecognitions.S1` status is NULL, `recognized` or `failed`; parentItemID is NULL unless status is `recognized`; error is NULL unless status is `failed`.
- `across.S7` The references of 1.0.0-redline name existing rows. zotero.items.libraryID, zotero.tags.libraryID, zotero.collections.libraryID and zotero.savedSearches.libraryID are NULL or a zotero.libraries row. zotero.groups.libraryID is a zotero.libraries row of type `group`. zotero.groupMembers.groupID is a zotero.groups row. zotero.deletedItems.itemID is a zotero.items row. zotero.fulltextTasks.itemID, zotero.documentRecognitions.itemID and zotero.epubChapters.itemID are zotero.itemAttachments rows. zotero.documentRecognitions.parentItemID is NULL or a zotero.items row.

## zotero.openRequests (runtime)
One opening of a Zotero link on the user's computer: the link, who opened it, and whether the app could open what it names.

| column | type | set by | what it holds |
|---|---|---|---|
| `requestID` | bigint (the state schema's integer, key) | app | the request; a new unused number |
| `userID` | text | app | the user who opened the link (the user who added the row) |
| `link` | text | user | the link, as `zotero_item_link` makes it: `zotero://open/items/<itemID>`, optionally followed by one location: `?page=<n>` (a PDF page, from 1), `?annotation=<annotationID>` (a zotero.annotations row), `?highlight=<highlightID>` (a zotero.highlights row) or `?cfi=<EPUB CFI, percent-encoded>`. A link to a regular item opens its best attachment (`zotero_open_link`) |
| `status` | text | app | NULL until the user's computer has acted on the request; then `opened`, or `failed` when it could not open it |
| `error` | text | app | why it could not open it (e.g. `no attachment to open`, `file not found: <path>`, `page 40 is beyond the PDF's 12 pages`, `annotation 7 is not on attachment 1234`); NULL otherwise |

What the app does on every add and delete:
- When you add a row, the app sets `userID` to you (me()); do not give it.

Writes you may make:
- `openRequests.A2` The user adds rows whose link `zotero_parse_link` reads as an item the user can see (items.A1), as when the user clicks a Zotero link in a note, another program or a document.
- `openRequests.A3` The user deletes the user's own rows.

What the app does with a write:
- `openRequests.T1` When a row is added, the app sets requestID to one more than the largest requestID of zotero.openRequests (1 for the first).

Checked at COMMIT:
- `openRequests.S1` status is NULL, `opened` or `failed`, and error is NULL unless status is `failed`.

## zotero.annotations (stored)
One sticky note on a saved page snapshot: where it sits, its size, text and whether it is collapsed.

| column | type | set by | what it holds |
|---|---|---|---|
| `annotationID` | bigint | app | the annotation; one more than the largest annotationID when added |
| `itemID` | bigint | user | the snapshot attachment it is on; links to zotero.itemAttachments |
| `parent` | text | user | XPath of the page element the note is anchored to |
| `textNode` | bigint | user | which text node inside that element the anchor is in; NULL when anchored to the element itself (the page code stores NULL) |
| `offset` | bigint | user | the character offset of the anchor in that text node, stored as given; the page code that walks a page gives NULL instead of 0 when the note is anchored to the element. `offset` is an SQL reserved word |
| `x` | bigint | user | horizontal distance of the note from the anchor, in pixels |
| `y` | bigint | user | vertical distance of the note from the anchor, in pixels |
| `cols` | bigint | user | the note's width in text columns; 30 for a new note |
| `rows` | bigint | user | the note's height in text lines; 5 for a new note. `rows` is an SQL keyword |
| `text` | text | user | the note's text |
| `collapsed` | bigint | user | 1 when the note is collapsed to a pushpin, else 0 |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was last saved, written as `YYYY-MM-DD HH:MM:SS` (a space between date and time, no zone suffix) |

Writes you may make:
- `annotations.A2` The user adds, changes and deletes annotations on attachments in a library the user can edit.

What the app does with a write:
- `annotations.T1` When an annotation is added or changed, the app sets dateModified to the current time of the clock (SQLite's `DATETIME('now')`, not the transaction's time).

## zotero.highlights (stored)
One highlighted range of text on a saved page snapshot, and the text it marks.

| column | type | set by | what it holds |
|---|---|---|---|
| `highlightID` | bigint | app | the highlight; one more than the largest highlightID when added |
| `itemID` | bigint | user | the snapshot attachment; links to zotero.itemAttachments |
| `startParent` | text | user | XPath of the element where the range starts |
| `startTextNode` | bigint | user | which text node inside that element the range starts in |
| `startOffset` | bigint | user | the character offset where the range starts, stored as given; the page code gives NULL instead of 0 |
| `endParent` | text | user | XPath of the element where the range ends |
| `endTextNode` | bigint | user | which text node inside that element the range ends in |
| `endOffset` | bigint | user | the character offset where the range ends, stored as given; the page code gives NULL instead of 0 |
| `text` | text | user | the text the highlight marks, as the browser tab read it from the range when it saved the highlight, written with the range (highlights.A2). It is how the user and the user's programs tell the highlights of a snapshot apart, since the range's XPaths cannot be resolved without the page. NULL in the rows from before 1.0.0-redline |
| `dateModified` | text (the state schema's time (ISO 8601 text in UTC; moment)) | app | when it was last saved, written as `YYYY-MM-DD HH:MM:SS` (a space between date and time, no zone suffix) |

Writes you may make:
- `highlights.A2` The user adds, changes and deletes highlights on attachments in a library the user can edit, writing text, the highlighted text, with the range.

What the app does with a write:
- `highlights.T1` When a highlight is added or changed, the app sets dateModified to the current time of the clock (SQLite's `DATETIME('now')`, not the transaction's time).

## zotero.settings (stored)
One site-specific Quick Copy format: the web site and the format used when copying items while that site is open.

| column | type | set by | what it holds |
|---|---|---|---|
| `setting` | text | app | the kind of setting; always `quickCopySite` |
| `key` | text | app | the site: a host name (e.g. `example.com`), optionally followed by `/` and a path; one row per setting and key (the DB refuses a second). `key` is an SQL keyword |
| `value` | text | app | the format: `bibliography=<cslID>` with a style of zotero.csl, or `export=<translatorID>` with an export translator of zotero.translators. `value` is an SQL keyword |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `settings.S1` setting is `quickCopySite`.

## zotero.translators (stored)
One translator: code that imports, exports, saves from web pages or looks up items, as shipped with the app or fetched from the zotero.org repository.

| column | type | set by | what it holds |
|---|---|---|---|
| `translatorID` | text | app | the translator's id (a UUID) |
| `minVersion` | text | app | the lowest Zotero version it runs on; `''` when any |
| `maxVersion` | text | app | the highest Zotero version it runs on; `''` when any |
| `lastUpdated` | text | app | when the translator was last changed in the repository, as opaque repository text `YYYY-MM-DD HH:MM:SS` copied unchanged from `scrapers.sql` or the repository's XML, not a moment: the repository's time zone is not known and the app never converts or compares it (it only sends it back in a translation failure report) |
| `inRepository` | bigint | app | 1 when it comes from the repository |
| `priority` | bigint | app | which translator is tried first when several fit; lower first |
| `translatorType` | bigint | app | the sum of what it does: 1 import, 2 export, 4 web, 8 search |
| `label` | text | app | the name shown, e.g. `RIS` |
| `creator` | text | app | the author of the translator |
| `target` | text | app | for import and export, the file extension; for web, the regular expression of the URLs it handles; NULL when none |
| `detectCode` | text | app | JavaScript that tells whether the translator fits a page or file; NULL when none |
| `code` | text | app | the translator's JavaScript |

Writes you may make: none (you may only read this table).

## zotero.csl (stored)
One citation style (CSL), used for bibliographies and Quick Copy.

| column | type | set by | what it holds |
|---|---|---|---|
| `cslID` | text | app | the style's URI, e.g. `http://purl.org/net/xbiblio/csl/styles/apa.csl` |
| `updated` | text | app | when the style was last changed in the repository, as opaque repository text `YYYY-MM-DD HH:MM:SS` copied unchanged from `scrapers.sql` or the repository's XML, not a moment: the repository's time zone is not known and the app never converts or compares it |
| `title` | text | app | the style's name, e.g. `American Psychological Association` |
| `csl` | text | app | the style's CSL XML |

Writes you may make: none (you may only read this table).

## zotero.itemTypes (stored)
One item type the app knows, and how prominently the new-item menu shows it.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemTypeID` | bigint | app | the type, e.g. 1 `note`, 2 `book`, 4 `journalArticle`, 13 `webpage`, 14 `attachment` |
| `typeName` | text | app | the type's internal name |
| `templateItemTypeID` | bigint | app | a type this one is modelled on; NULL for most |
| `display` | bigint | app | 0 hidden from the new-item menu (note, webpage, attachment), 1 shown under "More", 2 shown at the top |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.

## zotero.fields (stored)
One item field the app knows.

| column | type | set by | what it holds |
|---|---|---|---|
| `fieldID` | bigint | app | the field, e.g. 1 `url`, 14 `date`, 27 `accessDate`, 90 `abstractNote`, 110 `title`, 116 `shortTitle` |
| `fieldName` | text | app | the field's internal name |
| `fieldFormatID` | bigint | app | unused; NULL |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.
- `across.S5` In zotero.savedSearchConditions, the part of condition before any `/` and the operator go together as follows: `noChildren`, `includeParentsAndChildren`, `includeParents`, `includeChildren` and `recursive` with `true` or `false`; `joinMode` with `any` or `all`; `savedSearchID`, `collectionID`, `itemTypeID`, `fileTypeID` and `tagID` with `is` or `isNot`; `quicksearch`, `tag` and `creator` with `is`, `isNot`, `contains` or `doesNotContain`; `blockStart` and `blockEnd` with a NULL operator; `dateAdded`, `dateModified`, `datefield`, `date` and `accessDate` with `is`, `isNot`, `isBefore`, `isAfter` or `isInTheLast`; `note`, `childNote`, `annotation`, `fulltextWord` and `fulltextContent` with `contains` or `doesNotContain`; `numberfield`, `pages`, `section`, `seriesNumber` and `issue` with `is`, `isNot`, `contains`, `doesNotContain`, `isLessThan` or `isGreaterThan`; and `field` or any other fieldName of zotero.fields with `is`, `isNot`, `contains` or `doesNotContain`.

## zotero.itemTypeFields (stored)
One field that one item type has, with its place in the item pane.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemTypeID` | bigint | app | the item type; links to zotero.itemTypes |
| `fieldID` | bigint | app | the field; links to zotero.fields |
| `hide` | bigint | app | unused; NULL |
| `orderIndex` | bigint | app | the field's place in the item pane, from 1 |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S2` Every zotero.itemData row has a field that zotero.itemTypeFields lists for the itemTypeID of its item in zotero.items.

## zotero.baseFieldMappings (stored)
One type-specific field that stands for a general (base) field in one item type, e.g. `label` for `publisher` in `audioRecording`.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemTypeID` | bigint | app | the item type; links to zotero.itemTypes |
| `baseFieldID` | bigint | app | the base field; links to zotero.fields |
| `fieldID` | bigint | app | the field the type uses for it; links to zotero.fields |

Writes you may make: none (you may only read this table).

## zotero.charsets (stored)
One character set name the app knows.

| column | type | set by | what it holds |
|---|---|---|---|
| `charsetID` | bigint | app | the character set |
| `charset` | text | app | its name in lower case, e.g. `utf-8` |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.

## zotero.fileTypes (stored)
One kind of file used by the file-type search condition (webpage, image, PDF, …).

| column | type | set by | what it holds |
|---|---|---|---|
| `fileTypeID` | bigint | app | the file type |
| `fileType` | text | app | its name, e.g. `webpage`, `pdf` |

Writes you may make: none (you may only read this table).

## zotero.fileTypeMimeTypes (stored)
One MIME type prefix that belongs to a file type.

| column | type | set by | what it holds |
|---|---|---|---|
| `fileTypeID` | bigint | app | the file type; links to zotero.fileTypes |
| `mimeType` | text | app | a MIME type or its beginning, e.g. `image/`; an attachment's mimeType belongs to the file type when it begins with it |

Writes you may make: none (you may only read this table).

## zotero.creatorTypes (stored)
One creator role the app knows.

| column | type | set by | what it holds |
|---|---|---|---|
| `creatorTypeID` | bigint | app | the role, e.g. 1 `author`, 2 `contributor`, 3 `editor`, 16 `recipient` |
| `creatorType` | text | app | the role's internal name |

Writes you may make: none (you may only read this table).

Checked at COMMIT:
- `across.S4` Every reference names an existing row: zotero.items.itemTypeID a zotero.itemTypes row; zotero.itemData.itemID a zotero.items row, its fieldID a zotero.fields row and its valueID a zotero.itemDataValues row; zotero.itemCreators.itemID a zotero.items row, its creatorID a zotero.creators row and its creatorTypeID a zotero.creatorTypes row; zotero.itemTags.itemID a zotero.items row and its tagID a zotero.tags row; both items of a zotero.itemSeeAlso row zotero.items rows; zotero.collectionItems.collectionID a zotero.collections row and its itemID a zotero.items row; zotero.savedSearchConditions.savedSearchID a zotero.savedSearches row; zotero.itemNotes.sourceItemID and zotero.itemAttachments.sourceItemID NULL or a zotero.items row; zotero.itemAttachments.charsetID NULL or a zotero.charsets row. This is the port's own constraint: the app declares these foreign keys, but SQLite does not enforce them and 1.0.0 has no foreign-key triggers, so the app itself never refuses a dangling reference; with the patched `setSource` it makes them only in the child rows of a deleted note or attachment parent (it unlinks children only of a regular item, items.T2) and in zotero.annotations and zotero.highlights, which this constraint does not cover.

## zotero.itemTypeCreatorTypes (stored)
One creator role that one item type has.

| column | type | set by | what it holds |
|---|---|---|---|
| `itemTypeID` | bigint | app | the item type; links to zotero.itemTypes |
| `creatorTypeID` | bigint | app | the role; links to zotero.creatorTypes |
| `primaryField` | bigint | app | 1 for the type's main role (whose names make the item's first creator), else NULL or 0 |

Writes you may make: none (you may only read this table).