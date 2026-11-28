"""OpenURL link of Zotero 1.0.1 (item pane "Locate" button for books, book sections, journal
articles and theses).

Basis: chrome/content/zotero/xpcom/ingester.js#Zotero.OpenURL.resolve, #createContextObject,
#_mapTag; itemPane.js#loadPane, #onOpenURLClick. Standard library only.
"""

import urllib.parse

from zotero_dates import str_to_iso


def _escape(s):
    """JS escape() for the identifier values."""
    return urllib.parse.quote(s, safe="@*_+-./")


def _map(data, tag, version):
    if not data:
        return ""
    v = urllib.parse.quote(str(data), safe="-_.!~*'()")   # encodeURIComponent
    return ("&" + tag + "=" + v) if version == "0.1" else ("&rft." + tag + "=" + v)


def create_context_object(item, version):
    """OpenURL ContextObject for an item in toArray() form (dict with itemType, field names →
    stored values, creators list of {firstName, lastName}), or False for other item types.
    Dates are passed through str_to_iso of the stored (multipart) value, as the code does.
    Basis: ingester.js#createContextObject."""
    ids = []
    if item.get("DOI"):
        ids.append("info:doi/" + item["DOI"])
    if item.get("ISBN"):
        ids.append("urn:isbn:" + item["ISBN"])
    if version == "0.1":
        co = "".join("&id=" + _escape(i) for i in ids)
    else:
        co = "url_ver=Z39.88-2004&ctx_ver=Z39.88-2004" + \
            "".join("&rft_id=" + _escape(i) for i in ids)
    t = item.get("itemType")
    if t == "journalArticle":
        co += "&genre=article" if version == "0.1" else \
            "&rft_val_fmt=info%3Aofi%2Ffmt%3Akev%3Amtx%3Ajournal&rft.genre=article"
        co += _map(item.get("title"), "atitle", version)
        co += _map(item.get("publicationTitle"), "title" if version == "0.1" else "jtitle", version)
        co += _map(item.get("journalAbbreviation"), "stitle", version)
        co += _map(item.get("volume"), "volume", version)
        co += _map(item.get("issue"), "issue", version)
    elif t in ("book", "bookitem"):
        co += "&genre=book" if version == "0.1" else \
            "&rft_val_fmt=info%3Aofi%2Ffmt%3Akev%3Amtx%3Abook&rft.genre=book"
        if t == "book":
            co += "&rft.genre=book"
            co += _map(item.get("title"), "title" if version == "0.1" else "btitle", version)
        else:
            co += "&rft.genre=bookitem"
            co += _map(item.get("title"), "atitle", version)
            co += _map(item.get("publicationTitle"), "title" if version == "0.1" else "btitle",
                       version)
        for f in ("place", "publisher", "edition", "series"):
            co += _map(item.get(f), f, version)
    elif t == "thesis" and version == "1.0":
        co += "&rft_val_fmt=info%3Aofi%2Ffmt%3Akev%3Amtx%3Adissertation"
        co += _map(item.get("title"), "title", version)
        co += _map(item.get("publisher"), "inst", version)
        co += _map(item.get("type"), "degree", version)
    elif t == "patent" and version == "1.0":
        co += "&rft_val_fmt=info%3Aofi%2Ffmt%3Akev%3Amtx%3Apatent"
        co += _map(item.get("title"), "title", version)
        co += _map(item.get("assignee"), "assignee", version)
        co += _map(item.get("patentNumber"), "number", version)
        if item.get("issueDate"):
            co += _map(str_to_iso(item["issueDate"]), "date", version)
    else:
        return False
    creators = item.get("creators") or []
    if creators:
        first = creators[0]
        if t == "patent":
            co += _map(first.get("firstName"), "invfirst", version)
            co += _map(first.get("lastName"), "invlast", version)
        else:
            co += _map(first.get("firstName"), "aufirst", version)
            co += _map(first.get("lastName"), "aulast", version)
        for c in creators:
            name = (c.get("firstName") + " " if c.get("firstName") else "") + (c.get("lastName") or "")
            co += _map(name, "inventor" if t == "patent" else "au", version)
    if item.get("date"):
        co += _map(str_to_iso(item["date"]), "appldate" if t == "patent" else "date", version)
    for f, tag in (("pages", "pages"), ("ISBN", "isbn"), ("ISSN", "issn")):
        co += _map(item.get(f), tag, version)
    if version == "0.1":
        co = co[1:]
    return co


def resolve(item, resolver, version):
    """'<pref openURL.resolver>?<context object>' or False. Basis: ingester.js#resolve."""
    co = create_context_object(item, version)
    return resolver + "?" + co if co else False
