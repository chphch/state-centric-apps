"""Feeds of Zotero 6.0.0: fetching and parsing a feed (a network effect),
the feed-item JSON the app saves, the check schedule, item expiry, the synced
`feeds` setting and OPML import.

Standard library only.
"""

import datetime
import email.utils
import html
import re
import urllib.request
import xml.etree.ElementTree as ET

from zotero_items import _str_to_date_parts

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "rss1": "http://purl.org/rss/1.0/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "dc": "http://purl.org/dc/elements/1.1/",
    "prism": "http://prismstandard.org/namespaces/basic/2.0/",
    "content": "http://purl.org/rss/1.0/modules/content/",
}
MIN_SECONDS_BETWEEN_AUTO_CHECKS = 60


def _trim_internal(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _plain(s):
    """Text content of possibly HTML-escaped feed text (Zotero.FeedReader._getRichText)."""
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]*>", "", s)
    return _trim_internal(html.unescape(s))


def _clean_author(name, creator_type):
    """Split a name into first/last (approximates Zotero.Utilities.cleanAuthor, absent)."""
    name = _trim_internal(name)
    if "," in name and name.count(",") == 1:
        last, first = [p.strip() for p in name.split(",")]
    else:
        parts = name.split(" ")
        last = parts[-1]
        first = " ".join(parts[:-1])
    creator = {"firstName": first, "lastName": last, "creatorType": creator_type}
    if not first:
        creator["fieldMode"] = 1
    return creator


def _process_creators(names, creator_type):
    """Turn author name strings into creators; a single field holding several names
    (separated by `and`, `&`, `;` or several commas) is split.
    Basis: chrome/content/zotero/xpcom/feedReader.js#_processCreators."""
    cleaned = [_plain(n) for n in names if n and _plain(n)]
    if len(cleaned) == 1:
        name = cleaned[0]
        commas = name.count(",")
        other = len(re.split(r"\s(?:and|&)\s|;", name)) - 1
        if other or commas > 1 or (commas == 1 and " " in re.split(r"\s*,", name)[0]):
            cleaned = [n for n in re.split(r"\s(?:and|&)\s|\s*[,;]\s*", name) if n]
    out = []
    for n in cleaned:
        c = _clean_author(n, creator_type)
        if c["firstName"] or c["lastName"]:
            out.append(c)
    return out


def _text(el, path):
    found = el.find(path, NS)
    return found.text.strip() if found is not None and found.text else None


def _guess_item_type(item):
    """journalArticle by default; ISBN → bookSection; publicationType containing
    conference/journal/book. Basis: chrome/content/zotero/xpcom/feedReader.js#_guessItemType."""
    item["itemType"] = "journalArticle"
    if item.get("ISSN"):
        return
    if item.get("ISBN"):
        item["itemType"] = "bookSection"
        return
    pt = (item.get("publicationType") or "").lower()
    if "conference" in pt:
        item["itemType"] = "conferencePaper"
    elif "journal" in pt:
        item["itemType"] = "journalArticle"
    elif "book" in pt:
        item["itemType"] = "bookSection"


def _entry_to_item(entry, feed_info, kind):
    if kind == "atom":
        guid = _text(entry, "atom:id")
        link_el = entry.find("atom:link[@rel='alternate']", NS)
        if link_el is None:
            link_el = entry.find("atom:link", NS)
        link = link_el.get("href") if link_el is not None else None
        title = _text(entry, "atom:title")
        summary = _text(entry, "atom:summary") or _text(entry, "atom:content")
        authors = [a.findtext("atom:name", default="", namespaces=NS) for a in entry.findall("atom:author", NS)]
        contributors = [a.findtext("atom:name", default="", namespaces=NS)
                        for a in entry.findall("atom:contributor", NS)]
        rights = _text(entry, "atom:rights")
        enclosures = [{"url": e.get("href"), "contentType": e.get("type") or ""}
                      for e in entry.findall("atom:link[@rel='enclosure']", NS) if e.get("href")]
        date = _text(entry, "prism:publicationDate") or _text(entry, "dc:date") or _text(entry, "atom:updated") \
            or _text(entry, "atom:published")
    else:
        prefix = "rss1:" if kind == "rss1" else ""
        guid = _text(entry, "guid") if kind == "rss2" else entry.get("{%s}about" % NS["rdf"])
        link = _text(entry, prefix + "link")
        title = _text(entry, prefix + "title")
        summary = _text(entry, prefix + "description") or _text(entry, "content:encoded")
        authors = [a.text or "" for a in entry.findall("author")] + [a.text or "" for a in entry.findall("dc:creator", NS)]
        contributors = [a.text or "" for a in entry.findall("dc:contributor", NS)]
        rights = None
        enclosures = [{"url": e.get("url"), "contentType": e.get("type") or ""}
                      for e in entry.findall("enclosure") if e.get("url")]
        date = _text(entry, "prism:publicationDate") or _text(entry, "dc:date") or _text(entry, "pubDate")
    if not guid and not link:
        return None
    item = {"guid": guid or link}
    if title:
        item["title"] = _plain(title)
    if summary:
        item["abstractNote"] = _plain(summary)
        if not item.get("title"):
            t = _plain(summary)
            split_at = t.rfind(" ", 0, 51)
            if split_at == -1:
                split_at = 50
            item["title"] = t[:split_at] + ("..." if split_at <= len(t) else "")
    if link:
        item["url"] = link
    if rights:
        item["rights"] = _plain(rights)
    creators = _process_creators(authors, "author")
    if not creators:
        creators = [c for c in feed_info.get("creators", []) if c["creatorType"] == "author"]
    creators += _process_creators(contributors, "contributor")
    item["creators"] = creators
    if date:
        item["date"] = date
    pub = _text(entry, "prism:publicationName") or _text(entry, "dc:source")
    if pub:
        item["publicationTitle"] = pub
    for field, path in (("ISSN", "prism:issn"), ("ISBN", "prism:isbn"), ("publisher", "dc:publisher"),
                        ("language", "dc:language")):
        v = _text(entry, path)
        if v:
            item[field] = v
    start, end = _text(entry, "prism:startingPage"), _text(entry, "prism:endingPage")
    if start or end:
        item["pages"] = (start or "") + ("–" if start and end else "") + (end or "")
    r = _text(entry, "prism:copyright") or _text(entry, "dc:rights")
    if r:
        item["rights"] = r
    for field in ("publicationTitle", "ISSN", "publisher", "rights", "language"):
        if not item.get(field) and feed_info.get(field):
            item[field] = feed_info[field]
    _guess_item_type(item)
    item.pop("publicationType", None)
    # The app's loop reads enclosures[0] on every pass, so every enclosed item is
    # the first enclosure (feedReader.js#_getEnclosedItems).
    item["enclosedItems"] = enclosures[:1] * len(enclosures)
    return item


def parse_feed(xml_bytes):
    """Parse RSS 2.0, RSS 1.0 (RDF) or Atom into feed-item JSON dicts with `guid`,
    title, abstractNote, url, creators, date, publicationTitle, ISSN, ISBN,
    publisher, rights, language, pages, itemType and `enclosedItems`.
    Basis: chrome/content/zotero/xpcom/feedReader.js#_getFeedItem; the app uses
    Mozilla's feed processor (resource/feeds/FeedProcessor.js), which this subset
    approximates (questions Q11)."""
    root = ET.fromstring(xml_bytes)
    feed_info = {}
    items = []
    if root.tag == "{%s}feed" % NS["atom"]:
        feed_info["creators"] = _process_creators(
            [a.findtext("atom:name", default="", namespaces=NS) for a in root.findall("atom:author", NS)], "author")
        r = _text(root, "atom:rights")
        if r:
            feed_info["rights"] = _plain(r)
        entries, kind = root.findall("atom:entry", NS), "atom"
    elif root.tag == "{%s}RDF" % NS["rdf"]:
        channel = root.find("rss1:channel", NS)
        if channel is not None:
            feed_info["publicationTitle"] = _text(channel, "prism:publicationName")
        entries, kind = root.findall("rss1:item", NS), "rss1"
    else:
        channel = root.find("channel")
        if channel is None:
            raise ValueError("Unsupported feed format")
        feed_info["creators"] = _process_creators(
            [e.text or "" for e in channel.findall("managingEditor")], "author")
        for field, tag in (("rights", "copyright"), ("language", "language")):
            v = _text(channel, tag)
            if v:
                feed_info[field] = v
        entries, kind = channel.findall("item"), "rss2"
    for entry in entries:
        item = _entry_to_item(entry, feed_info, kind)
        if item:
            items.append(item)
    return items


def fetch_feed(url, timeout=60.0):
    """Download a feed (HTTP GET) and parse it; duplicate guids keep the first.
    This is the network effect of a feed check (`feeds.C4`); errors propagate as
    exceptions whose message the caller stores in `lastCheckError`.
    Basis: chrome/content/zotero/xpcom/data/feed.js#_updateFeed;
    chrome/content/zotero/xpcom/feedReader.js#process."""
    req = urllib.request.Request(url, headers={"User-Agent": "Zotero/6.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    seen = set()
    out = []
    for item in parse_feed(data):
        if item["guid"] in seen:
            continue
        seen.add(item["guid"])
        out.append(item)
    return out


def normalize_feed_date(value):
    """Stored `date` of a feed item: a SQL/ISO/HTTP date becomes UTC
    `YYYY-MM-DD HH:MM:SS`; another parsable date `YYYY-MM-DD`; else None (dropped).
    Basis: chrome/content/zotero/xpcom/data/feedItem.js#fromJSON."""
    if not value:
        return None
    v = value.strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:?\d{2})?", v)
    if m:
        y, mo, d, h, mi, s, tz = m.groups()
        dt = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
        if tz and tz != "Z":
            sign = 1 if tz[0] == "+" else -1
            tz = tz[1:].replace(":", "")
            dt -= sign * datetime.timedelta(hours=int(tz[:2]), minutes=int(tz[2:]))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    try:
        dt = email.utils.parsedate_to_datetime(v)
        if dt.tzinfo:
            dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        pass
    year, month, day = _str_to_date_parts(v)
    if year:
        return "%04d-%02d-%02d" % (year, month or 0, day or 0)
    return None


_UTC_TIME_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?$")


def _parse_sql(ts):
    """A stored UTC time column (`lastCheck`, `readTime`, `dateModified`; ISO 8601
    text in UTC) as a naive UTC datetime. The app writes `YYYY-MM-DD HH:MM:SS`;
    the `T` separator, fractional seconds and a `Z` or offset suffix are read too.
    Basis: chrome/content/zotero/xpcom/data/feeds.js#updateFeeds and
    feed.js#getExpiredFeedItemIDs compare these columns with SQLite date functions,
    which read both separators."""
    m = _UTC_TIME_RE.match(ts.strip())
    if not m:
        raise ValueError("not an ISO 8601 date-time: %r" % (ts,))
    y, mo, d, h, mi, s, tz = m.groups()
    dt = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0))
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1
        tz = tz[1:].replace(":", "")
        dt -= sign * datetime.timedelta(hours=int(tz[:2]), minutes=int(tz[2:]))
    return dt


def feeds_due(feeds, now_utc):
    """Library ids of feeds to check now: refreshInterval set and lastCheck NULL or
    lastCheck + refreshInterval minutes ≤ now. `feeds` rows: {libraryID, lastCheck,
    refreshInterval}. Basis: chrome/content/zotero/xpcom/data/feeds.js#updateFeeds."""
    out = []
    for f in feeds:
        if f.get("refreshInterval") is None:
            continue
        if not f.get("lastCheck") or _parse_sql(f["lastCheck"]) + datetime.timedelta(minutes=f["refreshInterval"]) <= now_utc:
            out.append(f["libraryID"])
    return out


def next_check_seconds(feeds, now_utc):
    """Seconds until the next automatic check (0 when one is due), or None when no
    feed has a refreshInterval. Basis: chrome/content/zotero/xpcom/data/feeds.js#scheduleNextFeedCheck."""
    best = None
    for f in feeds:
        if f.get("refreshInterval") is None:
            continue
        if not f.get("lastCheck"):
            secs = 0
        else:
            due = _parse_sql(f["lastCheck"]) + datetime.timedelta(minutes=f["refreshInterval"])
            secs = (due - now_utc).total_seconds()
        best = secs if best is None or secs < best else best
    if best is None:
        return None
    return max(best, 0)


def expired_feed_item_ids(items, cleanup_read_after, cleanup_unread_after, now_utc, in_feed_ids=()):
    """Feed items to delete after a check: read more than cleanupReadAfter days ago,
    or unread with dateModified more than cleanupUnreadAfter days ago — except
    items still present in the fetched feed (`in_feed_ids`). `items` rows:
    {itemID, readTime, dateModified}.
    Basis: chrome/content/zotero/xpcom/data/feed.js#getExpiredFeedItemIDs, #clearExpiredItems."""
    keep = set(in_feed_ids)
    out = []
    for it in items:
        if it["itemID"] in keep:
            continue
        if it.get("readTime"):
            if now_utc - _parse_sql(it["readTime"]) > datetime.timedelta(days=cleanup_read_after):
                out.append(it["itemID"])
        elif now_utc - _parse_sql(it["dateModified"]) > datetime.timedelta(days=cleanup_unread_after):
            out.append(it["itemID"])
    return out


def feed_setting_entry(feed):
    """Entry of a feed in the synced `feeds` setting:
    [name, cleanupReadAfter, cleanupUnreadAfter, refreshInterval].
    Basis: chrome/content/zotero/xpcom/data/feed.js#storeSyncedSettings."""
    return [feed["name"], feed.get("cleanupReadAfter"), feed.get("cleanupUnreadAfter"), feed.get("refreshInterval")]


def compactify_feed_json(value):
    """Turn object entries {name, cleanupReadAfter, cleanupUnreadAfter, refreshInterval}
    of an old `feeds` setting into the array form.
    Basis: chrome/content/zotero/xpcom/data/feeds.js#_compactifyFeedJSON."""
    out = {}
    for url, v in value.items():
        out[url] = v if isinstance(v, list) else [v.get("name"), v.get("cleanupReadAfter"),
                                                   v.get("cleanupUnreadAfter"), v.get("refreshInterval")]
    return out


def feed_from_setting_entry(url, entry):
    """Feed fields from a `feeds` setting entry; 3-element entries (before
    cleanupUnreadAfter existed) have no cleanupUnreadAfter.
    Basis: chrome/content/zotero/xpcom/data/feeds.js#restoreFromJSON."""
    out = {"url": url, "name": entry[0], "cleanupReadAfter": entry[1], "refreshInterval": entry[-1]}
    if len(entry) == 4:
        out["cleanupUnreadAfter"] = entry[2]
    return out


def parse_opml(text):
    """(url, name) pairs of an OPML file: outlines with `xmlUrl` (or `type=rss`
    and `url`), named by `title` or `text`; duplicates dropped; None when the XML
    does not parse. Basis: chrome/content/zotero/xpcom/data/feeds.js#importFromOPML."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    out = []
    seen = set()
    for el in root.iter():
        url = el.get("xmlUrl") or (el.get("url") if el.get("type") == "rss" else None)
        if not url or url in seen:
            continue
        seen.add(url)
        out.append((url, el.get("title") or el.get("text")))
    return out
