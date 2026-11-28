"""Repository updates and other network calls of Zotero 1.0.1.

Basis: chrome/content/zotero/xpcom/schema.js (updateScrapersRemote, _updateScrapersRemoteCallback,
_translatorXMLToDB, _styleXMLToDB, _setRepositoryTimer), xpcom/zotero.js#ZOTERO_CONFIG,
xpcom/translate.js#_reportTranslationFailure, preferences/preferences.js (PDF tools).
Standard library only.
"""

import os
import urllib.parse
import urllib.request
import xml.dom.minidom

REPOSITORY_URL = "http://www.zotero.org/repo"
REPOSITORY_CHECK_INTERVAL = 86400   # s
REPOSITORY_RETRY_INTERVAL = 3600    # s
TRANSACTION_DELAY = 600             # s, when a DB transaction is open
TIMER_FUDGE = 2                     # s added to every interval
PDF_TOOLS_BASE_URL = "http://www.zotero.org/download/xpdf/"


def repository_check_url(last_repository_time, zotero_version, force=None):
    """URL of the repository check: <repo>/updated?[last=<version.repository>&]version=<v>,
    plus &m=1 for "Update now" (force True) and &m=2 after an upgrade/rebuild (force 2).
    Basis: schema.js#updateScrapersRemote."""
    url = REPOSITORY_URL + "/updated?" + \
        ("last=" + str(last_repository_time) + "&" if last_repository_time else "") + \
        "version=" + str(zotero_version)
    if force is True:
        url += "&m=1"
    elif force == 2:
        url += "&m=2"
    return url


def seconds_until_next_check(lastcheck_epoch_s, now_epoch_s):
    """0 when a scheduled check is due, else the seconds left (the timer is then set to that
    plus 2 s). A missing lastcheck is due at once (parseInt(NaN) comparisons are false).
    Basis: schema.js#updateScrapersRemote, #_setRepositoryTimer."""
    if lastcheck_epoch_s in (None, ""):
        return 0
    due = int(lastcheck_epoch_s) + REPOSITORY_CHECK_INTERVAL
    return max(0, due - int(now_epoch_s))


def fetch_url(url, timeout=60, offline=False):
    """Outside effect: HTTP GET; returns (status, body bytes), or (None, None) when the request
    fails (no answer, as when the app gets no responseXML).
    offline: the browser's offline mode (nsIIOService.offline). When True nothing is sent and
    (None, None) is returned, as doGet returns false; the repository check then keeps inProgress
    set (repository_check.C1), unlike a failed request.
    Basis: xpcom/utilities.js#Zotero.Utilities.HTTP.doGet, #browserIsOffline."""
    if offline:
        return None, None
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, resp.read()
    except OSError:
        return None, None


def _text(node, tag):
    els = node.getElementsByTagName(tag)
    if not els or not els[0].firstChild:
        return None
    return "".join(c.nodeValue for c in els[0].childNodes if c.nodeValue is not None)


def parse_repository_response(body):
    """Rows the repository response writes, or None for an invalid response.

    Returns {'currentTime': str, 'delete_translator_ids': [...],
    'translators': [row dicts for REPLACE INTO translators], 'styles': [row dicts for REPLACE
    INTO csl]}. A translator with priority 0 deletes the local translator; target/detectCode
    are NULL when absent or empty; inRepository is 1.
    Basis: schema.js#_updateScrapersRemoteCallback, #_translatorXMLToDB, #_styleXMLToDB.
    """
    try:
        doc = xml.dom.minidom.parseString(body)
    except Exception:
        return None
    ct = doc.getElementsByTagName("currentTime")
    if not ct or not ct[0].firstChild:
        return None
    out = {"currentTime": ct[0].firstChild.nodeValue, "delete_translator_ids": [],
           "translators": [], "styles": []}
    for t in doc.getElementsByTagName("translator"):
        t.normalize()
        if _text(t, "priority") == "0":
            out["delete_translator_ids"].append(t.getAttribute("id"))
            continue
        out["translators"].append({
            "translatorID": t.getAttribute("id"),
            "minVersion": t.getAttribute("minVersion"),
            "maxVersion": t.getAttribute("maxVersion"),
            "lastUpdated": t.getAttribute("lastUpdated"),
            "inRepository": 1,
            "priority": int(_text(t, "priority")),
            "translatorType": int(t.getAttribute("type")),
            "label": _text(t, "label"),
            "creator": _text(t, "creator"),
            "target": _text(t, "target") or None,
            "detectCode": _text(t, "detectCode") or None,
            "code": _text(t, "code"),
        })
    for s in doc.getElementsByTagName("style"):
        s.normalize()
        out["styles"].append({
            "cslID": s.getAttribute("id"),
            "updated": s.getAttribute("updated"),
            "title": _text(s, "title"),
            "csl": _text(s, "csl"),
        })
    return out


def report_translation_failure(translator_id, last_updated, zotero_version, error_data,
                               timeout=30):
    """Outside effect: POST a failed translation to http://www.zotero.org/repo/report, sent only
    for repository translators (inRepository) when pref reportTranslationFailure is on.
    Basis: translate.js#_reportTranslationFailure."""
    body = ("ids[]=" + urllib.parse.quote(translator_id)
            + "&lastUpdated=" + urllib.parse.quote(str(last_updated))
            + "&extVersion=" + urllib.parse.quote(str(zotero_version))
            + "&errorData=" + urllib.parse.quote(str(error_data)))
    req = urllib.request.Request(REPOSITORY_URL + "/report", data=body.encode("utf-8"),
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except OSError:
        return None


def pdf_tools_latest_versions(platform):
    """Outside effect: GET <base>/<platform>.latest → (converterVersion, infoVersion) or None.
    Basis: preferences.js#checkPDFToolsDownloadVersion."""
    status, body = fetch_url(PDF_TOOLS_BASE_URL + platform.replace(" ", "-", 1) + ".latest")
    if status != 200 or body is None:
        return None
    parts = body.decode("utf-8", errors="replace").split()
    return (parts[0] if parts else None, parts[1] if len(parts) > 1 else None)


def download_pdf_tool(data_dir, tool_file_name, version, is_mac=False, is_linux=False):
    """Outside effect: download <base>/<toolFileName>-<version> into the data directory, make it
    executable (0755 on Mac/Linux) and write '<toolFileName>.version'. The tool is then
    registered (zotero_fulltext.registered_pdf_tool). Basis: preferences.js#downloadPDFTool."""
    status, body = fetch_url(PDF_TOOLS_BASE_URL + tool_file_name + "-" + str(version))
    if status != 200 or body is None:
        return False
    path = os.path.join(data_dir, tool_file_name)
    with open(path, "wb") as f:
        f.write(body)
    if is_mac or is_linux:
        os.chmod(path, 0o755)
    with open(path + ".version", "w", encoding="utf-8") as f:
        f.write(str(version))
    return True


def discover_openurl_resolvers(timeout=30):
    """Outside effect: query OCLC's registry (http://worldcatlibraries.org/registry/lookup?IP=requestor)
    for OpenURL resolvers: list of {'name', 'url', 'version' ('1.0' or '0.1')}.
    Basis: xpcom/ingester.js#Zotero.OpenURL.discoverResolvers."""
    status, body = fetch_url("http://worldcatlibraries.org/registry/lookup?IP=requestor", timeout)
    if body is None:
        raise RuntimeError("Could not access resolver registry")
    doc = xml.dom.minidom.parseString(body)
    out = []
    for r in doc.getElementsByTagName("resolver"):
        names = r.parentNode.getElementsByTagName("institutionName")
        urls = r.getElementsByTagName("baseURL")
        if not names or not urls:
            continue
        if r.getElementsByTagName("Z39.88-2004"):
            version = "1.0"
        elif r.getElementsByTagName("OpenUrl 0.1"):
            version = "0.1"
        else:
            continue
        out.append({"name": names[0].firstChild.nodeValue if names[0].firstChild else "",
                    "url": urls[0].firstChild.nodeValue if urls[0].firstChild else "",
                    "version": version})
    return out
