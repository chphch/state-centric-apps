"""Network effects of Zotero 10.0.7: feed fetching and the retraction service.

Standard library only.
"""

import hashlib
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "atom03": "http://purl.org/atom/ns#",
    "rss1": "http://purl.org/rss/1.0/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "content": "http://purl.org/rss/1.0/modules/content/",
}
PRISM_NS = [
    "http://prismstandard.org/namespaces/basic/2.0/",
    "http://prismstandard.org/namespaces/basic/2.1/",
    "http://prismstandard.org/namespaces/basic/3.0/",
    "http://prismstandard.org/namespaces/1.2/basic/",
    "http://purl.org/rss/1.0/modules/prism/",
]


# ---------------------------------------------------------------------------
# Feeds
# ---------------------------------------------------------------------------

def _qnames(name):
    """Expand 'prefix:local' (or a bare RSS 2.0 name) into ElementTree tags."""
    if ":" not in name:
        return [name]
    prefix, local = name.split(":", 1)
    if prefix == "prism":
        return ["{%s}%s" % (u, local) for u in PRISM_NS]
    return ["{%s}%s" % (NS[prefix], local)] if prefix in NS else []


def _text(el):
    return "".join(el.itertext()).strip() if el is not None else ""


def _first(el, names):
    for name in names:
        for q in _qnames(name):
            found = el.find(q)
            if found is not None:
                return found
    return None


def _plain(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


def _clean_author(name, use_comma):
    # Zotero.Utilities.cleanAuthor is in the absent utilities submodule;
    # approximation: "Last, First" when use_comma, else the last word is the
    # last name
    name = name.strip()
    if use_comma and "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
    else:
        parts = name.split(" ")
        last, first = parts[-1], " ".join(parts[:-1])
    return {"firstName": first, "lastName": last}


def _process_creators(person_names, role):
    names = []
    name_str = None
    for raw in person_names:
        name = _plain(raw)
        if not name:
            continue
        commas = name.count(",")
        other = len(re.split(r"\s(?:and|&)\s|;", name)) - 1
        if len(person_names) == 1 and (other or commas > 1 or (
                commas == 1 and " " in re.split(r"\s*,", name)[0])):
            name_str = name
            break
        names.append(name)
    if name_str:
        names = re.split(r"\s(?:and|&)\s|\s*[,;]\s*", name_str)
    creators = []
    for n in names:
        c = _clean_author(n, len(n.split(",")) == 2)
        c["creatorType"] = role
        if not c["firstName"]:
            c["fieldMode"] = 1
        if not c["firstName"] and not c["lastName"]:
            continue
        creators.append(c)
    return creators


def _persons(el, tags):
    out = []
    for name in tags:
        for q in _qnames(name):
            for p in el.findall(q):
                n = _first(p, ["atom:name", "atom03:name"])
                out.append(_text(n) if n is not None else _text(p))
    return out


def feed_date_to_sql(value):
    """Stored form of a feed entry's date, or None to drop it.

    SQL date-times are kept; ISO 8601 and HTTP (RFC 822) dates become
    `YYYY-MM-DD HH:MM:SS` (UTC); other text with a recognizable year/month/day
    becomes `YYYY-MM-DD`; anything else is dropped. The item then stores the
    date in multipart form like any date field.

    Basis: `chrome/content/zotero/xpcom/data/feedItem.js#fromJSON` ("Spaghetti
    to handle weird date formats in feedItems"). `Zotero.Date.strToDate` (absent
    `utilities` submodule) is approximated by a year-month-day search.
    """
    if not value:
        return None
    v = value.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2}:\d{2})?$", v):
        return v
    try:
        d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        pass
    try:
        d = parsedate_to_datetime(v)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, IndexError):
        pass
    m = re.search(r"(\d{4})\D(\d{1,2})\D(\d{1,2})", v)
    if m:
        return "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
    return None


def _guess_item_type(item):
    item["itemType"] = "journalArticle"
    if item.get("ISSN"):
        return
    if item.get("ISBN"):
        item["itemType"] = "bookSection"
        return
    t = (item.get("publicationType") or "").lower()
    if "conference" in t:
        item["itemType"] = "conferencePaper"
    elif "journal" in t:
        item["itemType"] = "journalArticle"
    elif "book" in t:
        item["itemType"] = "bookSection"


def parse_feed(xml_bytes: bytes, base_url: str = "") -> dict:
    """Parse RSS 2.0, RSS 1.0 or Atom into the feed info and entry items.

    Each entry gives an item dict in Zotero JSON field names: `guid` (entry id,
    RSS guid, rdf:about or atom:id; else the link), `title` (plain text; else
    the summary cut at the last space before 50 characters plus "..."),
    `abstractNote` (content or summary markup), `url`, `rights`, `creators`
    (entry authors, else the feed's authors, then contributors), `date`
    (updated, else published), `publicationTitle`, `pages`, `ISSN`, `ISBN`,
    `DOI` from an identifier, `publisher`, `language`, `volume`, `issue`,
    `section`, missing publicationTitle/ISSN/publisher/rights/language taken
    from the feed, `itemType` (journalArticle unless ISBN → bookSection or a
    publication type naming a conference/book), and `enclosedItems`
    [{url, contentType}] — one per enclosure, each a copy of the first
    enclosure, as the app does. Entries without id and link are dropped.

    Basis: `chrome/content/zotero/xpcom/feedReader.js#_getFeedItem`,
    `#_processCreators`, `#_guessItemType`, `#_getEnclosedItems`;
    `resource/feeds/FeedProcessor.mjs` (`searchLists`).
    """
    root = ElementTree.fromstring(xml_bytes)
    if root.tag == "rss":
        channel = root.find("channel")
        entries = channel.findall("item") if channel is not None else []
        feed_el = channel
    elif root.tag == "{%s}RDF" % NS["rdf"]:
        feed_el = root.find("{%s}channel" % NS["rss1"])
        entries = root.findall("{%s}item" % NS["rss1"])
    else:
        feed_el = root
        entries = root.findall("{%s}entry" % NS["atom"]) + root.findall("{%s}entry" % NS["atom03"])

    info = {"creators": []}
    if feed_el is not None:
        info["title"] = _text(_first(feed_el, ["title", "rss1:title", "atom03:title", "atom:title", "dc:title"]))
        info["creators"] = _process_creators(
            _persons(feed_el, ["managingEditor", "dc:creator", "dc:author", "atom:author", "atom03:author"]),
            "author")
        for key, names in (("publicationTitle", ["pubTitle", "dc:source", "prism:publicationName"]),
                           ("rights", ["dc:rights", "atom03:rights", "atom:rights", "copyright"]),
                           ("ISSN", ["prism:issn"]),
                           ("language", ["language", "dc:language"]),
                           ("publisher", ["dc:publisher"])):
            v = _text(_first(feed_el, names))
            if v:
                info[key] = v

    items = []
    for e in entries:
        guid_el = _first(e, ["guid", "atom03:id", "atom:id"])
        guid = _text(guid_el) if guid_el is not None else e.get("{%s}about" % NS["rdf"])
        link = None
        lk = _first(e, ["link", "rss1:link"])
        if lk is not None and _text(lk):
            link = _text(lk)
        for al in e.findall("{%s}link" % NS["atom"]):
            if al.get("rel", "alternate") == "alternate" and al.get("href"):
                link = al.get("href")
                break
        if not link and guid_el is not None and guid_el.tag == "guid" \
                and (guid_el.get("isPermaLink") or "true").lower() != "false":
            link = _text(guid_el)
        if not guid and not link:
            continue
        item = {"guid": guid or link}
        title = _text(_first(e, ["title", "rss1:title", "atom03:title", "atom:title", "dc:title"]))
        if title:
            item["title"] = _plain(title)
        content = _first(e, ["content:encoded", "atom03:content", "atom:content"])
        summary = _first(e, ["description", "rss1:description", "dc:description", "atom03:summary", "atom:summary"])
        body = content if content is not None else summary
        if body is not None:
            inner = (body.text or "") + "".join(ElementTree.tostring(c, encoding="unicode") for c in body)
            item["abstractNote"] = inner.strip()
        if summary is not None and not item.get("title"):
            t = _plain(_text(summary))
            split_at = t.rfind(" ", 0, 51)
            if split_at == -1:
                split_at = 50
            item["title"] = t[:split_at]
            if split_at <= len(t):
                item["title"] += "..."
        url = link or _text(_first(e, ["prism:url"]))
        if url:
            item["url"] = url
        rights = _text(_first(e, ["prism:copyright", "dc:rights", "atom03:rights", "atom:rights", "copyright"]))
        if rights:
            item["rights"] = _plain(rights)
        item["creators"] = _process_creators(
            _persons(e, ["author", "dc:creator", "dc:author", "atom:author", "atom03:author"]), "author")
        if not item["creators"]:
            item["creators"] = [c for c in info["creators"] if c["creatorType"] == "author"]
        item["creators"] += _process_creators(
            _persons(e, ["dc:contributor", "atom:contributor", "atom03:contributor"]), "contributor")
        date = _text(_first(e, ["pubDate", "atom03:modified", "dc:date", "dcterms:modified", "atom:updated"])) \
            or _text(_first(e, ["dc:date", "pubDate", "atom03:issued", "dcterms:issued", "atom:published"]))
        if date:
            item["date"] = date
        for key, names in (("publicationTitle", ["pubTitle", "dc:source", "prism:publicationName"]),
                           ("publicationType", ["pubType"]),
                           ("ISSN", ["prism:issn"]), ("ISBN", ["isbn", "prism:isbn"]),
                           ("publisher", ["dc:publisher"]), ("language", ["language", "dc:language"]),
                           ("volume", ["prism:volume"]), ("issue", ["prism:number"]),
                           ("section", ["prism:section"])):
            v = _text(_first(e, names))
            if v:
                item[key] = v
        sp, ep = _text(_first(e, ["startPage", "prism:startingPage"])), _text(_first(e, ["endPage", "prism:endingPage"]))
        if sp or ep:
            item["pages"] = (sp or "") + ("–" if sp and ep else "") + (ep or "")
        else:
            pr = _text(_first(e, ["prism:pageRange"]))
            if pr:
                item["pages"] = pr
        ident = _text(_first(e, ["dc:identifier", "prism:doi"]))
        if ident:
            m = re.search(r"10\.\d{4,9}/\S+", ident)
            if m and not item.get("DOI"):
                item["DOI"] = m.group(0)
        for f in ("publicationTitle", "ISSN", "publisher", "rights", "language"):
            if not item.get(f) and info.get(f):
                item[f] = info[f]
        _guess_item_type(item)
        enclosures = []
        for enc in e.findall("enclosure"):
            if enc.get("url"):
                enclosures.append({"url": enc.get("url"), "contentType": enc.get("type") or ""})
        for al in e.findall("{%s}link" % NS["atom"]):
            if al.get("rel") == "enclosure" and al.get("href"):
                enclosures.append({"url": al.get("href"), "contentType": al.get("type") or ""})
        item["enclosedItems"] = [dict(enclosures[0]) for _ in enclosures] if enclosures else []
        items.append(item)
    return {"info": info, "items": items}


def fetch_feed(url: str, timeout: float = 60) -> dict:
    """Fetch a feed URL without cache and parse it (parse_feed).

    Raises on a network or parse error; the caller stores the error message in
    zotero.feeds `lastCheckError` (feeds.C4).

    Basis: `chrome/content/zotero/xpcom/feedReader.js#Zotero.FeedReader` (fetch
    with `cache: "no-store"`, then `FeedProcessor`);
    `chrome/content/zotero/xpcom/data/feed.js#_updateFeed`.
    """
    req = urllib.request.Request(url, headers={"Cache-Control": "no-store"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    return parse_feed(data, url)


# ---------------------------------------------------------------------------
# Retractions
# ---------------------------------------------------------------------------

def clean_doi(value: str):
    """The DOI `10.<digits>/<suffix>` found in `value`, or None.

    Basis: `Zotero.Utilities.cleanDOI` (absent `utilities` submodule), used by
    `chrome/content/zotero/xpcom/retractions.js#_getItemDOI`; approximation.
    """
    m = re.search(r"10\.\d{4,9}/[^\s]*[^\s.,]", value or "")
    return m.group(0) if m else None


def retraction_key(kind: str, value: str) -> str:
    """Lookup key: sha1 hex of the lower-cased DOI (kind 'd'), or the PMID ('p').

    Basis: `chrome/content/zotero/xpcom/retractions.js#_valueToKey`.
    """
    if kind == "d":
        return hashlib.sha1(value.lower().encode("utf-8")).hexdigest()
    return value


def retraction_prefix(kind: str, value: str, length: int) -> str:
    """Prefix string sent to the service: kind letter + first `length` chars of the key.

    Basis: `chrome/content/zotero/xpcom/retractions.js#_getPrefixString`.
    """
    return kind + retraction_key(kind, value)[:length]


def retraction_list(api_url: str = "https://api.zotero.org/", etag: str = None, timeout: float = 60):
    """Download the retraction prefix list: (rows, etag) or None when unchanged.

    Each row is `<kind><prefix> <date>`; the prefix lengths for DOIs and PMIDs
    are taken from the rows.

    Basis: `chrome/content/zotero/xpcom/retractions.js#updateFromServer`,
    `#_getURLPrefix` (zotero.prefs `api.url` or `https://api.zotero.org/`).
    """
    url = api_url.rstrip("/") + "/retractions/list"
    headers = {"Cache-Control": "no-cache"}
    if etag:
        headers["If-None-Match"] = etag
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return [r for r in body.split("\n") if r], resp.headers.get("ETag")
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None
        raise


def retraction_matches(prefix_strings: list, api_url: str = "https://api.zotero.org/",
                       timeout: float = 60) -> list:
    """Ask the retraction service which records match the given prefixes.

    POSTs the JSON array of prefix strings to `<api>/retractions/search` and
    returns its JSON array of records ({doi, pmid, retractionDOI,
    retractionPMID, date, reasons, urls, …}). The caller stores, for each local
    item whose DOI key or PMID equals a record's `doi`/`pmid`, the record with
    `retractionDOI`/`retractionPMID` moved into `doi`/`pmid` as
    zotero.retractedItems `data`.

    Basis: `chrome/content/zotero/xpcom/retractions.js#_downloadPossibleMatches`,
    `#_addPossibleMatches`, `#_addEntry`.
    """
    url = api_url.rstrip("/") + "/retractions/search"
    req = urllib.request.Request(url, data=json.dumps(prefix_strings).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))
