"""Selections the app makes on its own over stored rows (Zotero 10.0.7).

Inputs are rows in their stored form: ISO 8601 date-times in UTC, which the
app writes `YYYY-MM-DD HH:MM:SS`; the `T` separator, fractional seconds and a
`Z` or `+00:00` designator are accepted too. Standard library only.
"""

from datetime import datetime, timedelta, timezone


def _parse(iso_dt: str) -> datetime:
    """Naive UTC datetime of an ISO 8601 UTC date or date-time text."""
    v = iso_dt.strip()
    if v.endswith(("Z", "z")):
        v = v[:-1] + "+00:00"
    d = datetime.fromisoformat(v)
    if d.tzinfo is not None:
        d = d.astimezone(timezone.utc).replace(tzinfo=None)
    return d


def expired_feed_item_ids(entries: list, cleanup_read_after: int, cleanup_unread_after: int,
                          in_feed: set, now: str) -> list:
    """Feed entries a refresh erases.

    `entries` are the feed's rows {itemID, readTime, dateModified} (readTime
    from zotero.feedItems, dateModified from zotero.items); an entry expires
    when it is read and `now − readTime` exceeds `cleanup_read_after` days, or
    unread and `now − dateModified` exceeds `cleanup_unread_after` days; expired
    entries whose itemID is in `in_feed` (entries present in the fetched feed)
    are kept. When `in_feed` is empty, every expired entry is erased.

    Basis: `chrome/content/zotero/xpcom/data/feed.js#getExpiredFeedItemIDs`,
    `#clearExpiredItems`.
    """
    n = _parse(now)
    out = []
    for e in entries:
        if e.get("readTime"):
            expired = n - _parse(e["readTime"]) > timedelta(days=cleanup_read_after)
        else:
            expired = n - _parse(e["dateModified"]) > timedelta(days=cleanup_unread_after)
        if expired and (not in_feed or e["itemID"] not in in_feed):
            out.append(e["itemID"])
    return out


def trash_items_to_empty(deleted_rows: list, days: int, today: str, limit: int = 50) -> list:
    """Items of the user library the idle trash cleanup erases in one pass.

    `deleted_rows` are {itemID, dateDeleted, isTopLevel} for the user library's
    zotero.deletedItems rows; an item qualifies when `dateDeleted` sorts on or
    before the date `days` days before `today` (as SQLite compares
    `dateDeleted <= DATE('NOW', '-<days> DAYS')`, i.e. trashed before that date
    began); at most `limit` rows are taken (in the given order), then erased
    top-level items first. `days` 0 or less returns [].

    Basis: `chrome/content/zotero/xpcom/data/items.js#startEmptyTrashTimer`,
    `#emptyTrash`; `chrome/content/zotero/xpcom/data/dataObjects.js#getDeleted`.
    """
    if not days or days <= 0:
        return []
    cutoff = datetime.strptime(today[:10], "%Y-%m-%d") - timedelta(days=days)
    picked = [r for r in deleted_rows if _parse(r["dateDeleted"]) < cutoff][:limit]
    return [r["itemID"] for r in picked if r.get("isTopLevel")] + \
        [r["itemID"] for r in picked if not r.get("isTopLevel")]


def best_attachment(attachments: list, parent_url: str):
    """The attachment the app opens, renames and shows for a regular item.

    `attachments` are the item's child attachments {itemID, linkMode,
    contentType, url (the attachment's `url` field or None), dateAdded,
    deleted}; linked URLs (linkMode 3) and trashed ones are skipped; order:
    PDFs first, then those whose URL equals the parent's URL (a missing URL
    sorts last), then oldest `dateAdded`.

    Basis: `chrome/content/zotero/xpcom/data/item.js#getBestAttachments`
    (`ORDER BY contentType='application/pdf' DESC, value=? DESC, dateAdded ASC`).
    """
    cands = [a for a in attachments if a.get("linkMode") != 3 and not a.get("deleted")]
    if not cands:
        return None

    def url_rank(a):
        if a.get("url") is None or parent_url is None:
            return -1
        return 1 if a["url"] == parent_url else 0

    cands.sort(key=lambda a: (-(1 if a.get("contentType") == "application/pdf" else 0),
                              -url_rank(a), a.get("dateAdded") or ""))
    return cands[0]
