"""Local sync bookkeeping and timers of Zotero 6.0.0 that do not talk to the
server: the retry schedule of the sync queue, which items enter the delete log,
and which trashed items the automatic trash emptying removes.

Standard library only.
"""

import datetime

SYNC_QUEUE_INTERVALS_HOURS = [0.5, 1, 4, 16, 16, 16, 16, 16, 16, 16, 64]
TRASH_AUTO_EMPTY_BATCH = 50
TRASH_IDLE_SECONDS = 305
TRASH_BATCH_DELAY_SECONDS = 2.5


def sync_queue_due(tries, last_check, now):
    """True when an object in zotero.syncQueue should be tried again: `last_check`
    plus the interval for `tries` (0.5, 1, 4, 16 … 64 hours; the last for more
    tries) has passed. Times are epoch seconds.
    Basis: chrome/content/zotero/xpcom/sync/syncLocal.js#_syncQueueIntervals,
    #hasObjectsToTryInSyncQueue."""
    if tries is None or last_check is None:
        return True
    hours = SYNC_QUEUE_INTERVALS_HOURS[tries] if tries < len(SYNC_QUEUE_INTERVALS_HOURS) \
        else SYNC_QUEUE_INTERVALS_HOURS[-1]
    return last_check + hours * 3600 <= now


def is_sync_item(item_type, annotation_is_external):
    """False for external (PDF-embedded) annotations, which are never synced and
    never enter zotero.syncDeleteLog. Basis: chrome/content/zotero/xpcom/sync/syncLocal.js#isSyncItem;
    chrome/content/zotero/xpcom/data/item.js#_eraseData."""
    return not (item_type == "annotation" and annotation_is_external)


def trash_auto_empty_candidates(deleted, days, now_utc, limit=TRASH_AUTO_EMPTY_BATCH):
    """Item ids the automatic trash emptying deletes in one pass: user-library
    items whose zotero.deletedItems `dateDeleted` text is <= the UTC date `days`
    days before `now_utc` (SQL `dateDeleted <= DATE('NOW', '-N DAYS')`, so items
    deleted on that day itself are kept), at most `limit`, in table order; none
    when days is 0. `deleted` rows: {itemID, dateDeleted (ISO 8601 text in UTC; the
    app writes `YYYY-MM-DD HH:MM:SS`, and a `T` in place of the space compares the
    same against the date)}. The app
    runs a pass after 305 s of user idle and repeats every 2.5 s while items remain.
    Basis: chrome/content/zotero/xpcom/data/items.js#startEmptyTrashTimer, #emptyTrash;
    chrome/content/zotero/xpcom/data/dataObjects.js#getDeleted."""
    if not days:
        return []
    cutoff = (now_utc.date() - datetime.timedelta(days=int(days))).isoformat()
    out = []
    for row in deleted:
        if row["dateDeleted"] <= cutoff:
            out.append(row["itemID"])
            if len(out) >= limit:
                break
    return out
