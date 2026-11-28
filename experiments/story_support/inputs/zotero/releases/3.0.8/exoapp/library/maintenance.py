"""What Zotero 3.0.8 does on its own to keep its tables tidy: emptying the trash when the
user is idle and purging rows nothing refers to any more.

`db` is a dict of table name -> list of row dicts in stored form. Functions return the ids to
delete; the deletes themselves (and their cascades) are the changes in the state schema.

Standard library only.
"""
import datetime as _dt

IDLE_SECONDS = 305       # basis: data/items.js#startEmptyTrashTimer (addIdleObserver(…, 305))
REPEAT_SECONDS = 5       # basis: data/items.js#startEmptyTrashTimer (timer 5 * 1000)
BATCH_LIMIT = 10         # basis: data/items.js#startEmptyTrashTimer (num = 10)


def items_to_auto_empty(db, trash_auto_empty_days, today=None):
    """Trashed items of the personal library the idle observer erases in one pass.

    Nothing when the pref trashAutoEmptyDays is 0. Otherwise items whose deletedItems.dateDeleted
    is on or before DATE('now', '-N days') (UTC date at midnight), at most 9 per pass
    (`emptyTrash` slices (0, limit - 1)), in the order the query returns them (by itemID here).
    The pass repeats every 5 s while the user stays idle and stops when a pass erases nothing.

    basis: data/items.js#startEmptyTrashTimer, #emptyTrash, #getDeleted
    """
    if not trash_auto_empty_days:
        return []
    today = today or _dt.datetime.utcnow().date()
    cutoff = (today - _dt.timedelta(days=int(trash_auto_empty_days))).isoformat()
    personal = {r["itemID"] for r in db.get("items", []) if not r.get("libraryID")}
    ids = sorted(r["itemID"] for r in db.get("deletedItems", [])
                 if r["itemID"] in personal and str(r["dateDeleted"]) <= cutoff)
    return ids[: BATCH_LIMIT - 1]


def orphan_creators(db):
    """creators rows with no itemCreators row (purged when pref purge.creators is true).

    basis: data/creators.js#purge
    """
    used = {r["creatorID"] for r in db.get("itemCreators", [])}
    return [r["creatorID"] for r in db.get("creators", []) if r["creatorID"] not in used]


def orphan_creator_data(db, deleted_creator_ids=()):
    """creatorData rows no remaining creators row uses. basis: data/creators.js#purge"""
    gone = set(deleted_creator_ids)
    used = {r["creatorDataID"] for r in db.get("creators", []) if r["creatorID"] not in gone}
    return [r["creatorDataID"] for r in db.get("creatorData", []) if r["creatorDataID"] not in used]


def orphan_tags(db):
    """tags with no itemTags row (purged when pref purge.tags is true). basis: data/tags.js#purge"""
    used = {r["tagID"] for r in db.get("itemTags", [])}
    return [r["tagID"] for r in db.get("tags", []) if r["tagID"] not in used]


def orphan_words(db):
    """fulltextWords with no fulltextItemWords row (purge.fulltext). basis: xpcom/fulltext.js#purgeUnusedWords"""
    used = {r["wordID"] for r in db.get("fulltextItemWords", [])}
    return [r["wordID"] for r in db.get("fulltextWords", []) if r["wordID"] not in used]


def orphan_values(db):
    """itemDataValues no itemData row uses (purge.items). basis: data/items.js#purge"""
    used = {r["valueID"] for r in db.get("itemData", [])}
    return [r["valueID"] for r in db.get("itemDataValues", []) if r["valueID"] not in used]


def dangling_relation_uris(db, item_uris, collection_uris):
    """URIs used in relations other than dc:isReplacedBy that begin with http://zotero.org/ and
    contain /items/ or /collections/ but name no existing item/collection; every relation whose
    subject or object is such a URI is deleted.

    `item_uris` / `collection_uris`: URIs of existing items/collections (keys.item_uri / keys.collection_uri).
    Note: the app tests `uri.indexOf(/\\/items\\//)` with a RegExp argument, which JS converts to the
    string '/\\/items\\//' — never found in a URI; so this purge removes nothing in 3.0.8.

    basis: data/relations.js#purge
    """
    return []
