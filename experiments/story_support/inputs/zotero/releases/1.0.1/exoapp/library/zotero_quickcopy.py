"""Quick Copy format choice of Zotero 1.0.1 (zotero.settings rows with setting 'quickCopySite').

Basis: chrome/content/zotero/xpcom/quickCopy.js#getFormatFromURL,
preferences/preferences.js#showQuickCopySiteEditor, #buildQuickCopyFormatDropDown.
Standard library only.
"""

import re
import urllib.parse

# RDF export translators left out of the Quick Copy menus
RDF_TRANSLATOR_IDS = ("6e372642-ed9d-4934-b5d1-c11ac758ebb7",
                      "14763d24-8ba0-45df-8f52-b8d1108e7ac9")


def format_choices(csl_ids, export_translator_ids):
    """The values the Quick Copy format menus offer: 'bibliography=<cslID>' for every style in
    zotero.csl and 'export=<translatorID>' for every export translator except the two RDF ones.
    Basis: preferences.js#buildQuickCopyFormatDropDown."""
    return (["bibliography=" + c for c in csl_ids]
            + ["export=" + t for t in export_translator_ids if t not in RDF_TRANSLATOR_IDS])


def format_for_url(url, site_rows, default_format):
    """The Quick Copy format used for the page at `url`.

    `site_rows`: iterable of (key, value) of settings rows with setting 'quickCopySite'
    (key 'domain[/path]'); `default_format`: pref export.quickCopy.setting. Rows whose key
    contains the URL's last two host labels are candidates; a candidate matches when the host
    ends with its domain (as a regular expression, unescaped, as in the code) and the URL path
    starts with '/' + its path; the longest domain, then the longest path wins.
    Basis: quickCopy.js#getFormatFromURL.
    """
    if not url:
        return default_format
    try:
        u = urllib.parse.urlsplit(url)
        host_port = u.netloc.rsplit("@", 1)[-1]
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
    except ValueError:
        return default_format
    if not host_port:
        return default_format
    m = re.search(r"[^\.]+\.[^\.]+$", host_port)
    url_domain = m.group(0) if m else "null"
    matches = []
    for key, value in site_rows:
        if url_domain.lower() not in key.lower():   # SQL LIKE '%…%' is case-insensitive
            continue
        domain, _, rest = key.partition("/")
        p = "/" + (rest.split("/")[0] if rest else "")
        try:
            ok = re.search(domain + "$", host_port) is not None
        except re.error:
            ok = False
        if ok and path.startswith(p):
            matches.append((len(domain), len(p), value))
    if matches:
        matches.sort(key=lambda t: (-t[0], -t[1]))
        return matches[0][2]
    return default_format
