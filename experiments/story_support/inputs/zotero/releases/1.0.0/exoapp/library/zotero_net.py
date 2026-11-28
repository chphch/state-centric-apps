"""Network effects of Zotero 1.0.0: HTTP HEAD for MIME types, downloads,
the zotero.org translator/style repository check and the PDF tools download.

`fetch` arguments take a function url -> bytes or None (no answer); by
default urllib is used.  Standard library only.  Paths in the docstrings are
relative to app/.
"""

import os
import time
import urllib.request
import xml.etree.ElementTree as ET

REPOSITORY_URL = 'http://www.zotero.org/repo'
REPOSITORY_CHECK_INTERVAL = 86400      # seconds
REPOSITORY_RETRY_INTERVAL = 3600       # seconds
TIMER_FUDGE = 2                        # seconds added to every timer
PDF_TOOLS_BASE_URL = 'http://www.zotero.org/download/xpdf/'


def _default_fetch(url, timeout=60):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.read()
    except Exception:
        return None


def http_head_mime_type(url, timeout=30):
    """MIME type (without parameters) an HTTP HEAD request reports, or None.

    basis: chrome/content/zotero/xpcom/attachments.js#linkFromURL and
    #importFromURL (Zotero.Utilities.HTTP.doHead, channel.contentType)
    """
    try:
        req = urllib.request.Request(url, method='HEAD')
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get('Content-Type')
    except Exception:
        return None
    if not ctype:
        return None
    return ctype.split(';')[0].strip().lower() or None


def download_to_file(url, dest_path, timeout=60):
    """Save a URL's body to a file; False when nothing could be fetched.

    basis: chrome/content/zotero/xpcom/attachments.js#importFromURL
    (nsIWebBrowserPersist.saveURI)
    """
    data = _default_fetch(url, timeout)
    if data is None:
        return False
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    with open(dest_path, 'wb') as fh:
        fh.write(data)
    return True


# ---------------------------------------------------------------------------
# repository
# ---------------------------------------------------------------------------

def _version(conn, key):
    # zotero.version holds its stamps in the columns key and value (the
    # app's own columns are schema and version).
    row = conn.execute('SELECT value FROM version WHERE key=?', (key,)).fetchone()
    return row[0] if row else None


def _set_version(conn, key, value):
    conn.execute('REPLACE INTO version (key, value) VALUES (?,?)', (key, value))


def next_check_delay(conn, auto_updates, now=None):
    """Seconds until the next automatic repository check (0 = now), or None
    when automatic updates are off.

    basis: chrome/content/zotero/xpcom/schema.js#updateScrapersRemote and
    #_setRepositoryTimer -- due REPOSITORY_CHECK_INTERVAL after
    version.lastcheck (a missing lastcheck is due now); a timer gets 2 s more.
    """
    if not auto_updates:
        return None
    now = time.time() if now is None else now
    last = _version(conn, 'lastcheck')
    if last is None:
        return 0
    due = int(last) + REPOSITORY_CHECK_INTERVAL
    if now < due:
        return round(due - now) + TIMER_FUDGE
    return 0


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def _child_text(node, name):
    for child in node:
        if _local(child.tag) == name:
            return child.text
    return None


def check_repository(conn, app_version, manual=False, repository_url=REPOSITORY_URL,
                     now=None, fetch=None):
    """One repository check; returns {'result': True (updated) | -1 (up to
    date) | False (error), 'next_check_in': seconds or None}.

    manual: False for the automatic check, True for "Update Now" (m=1; does
    not touch lastcheck or the timer), 2 for the check after a schema upgrade
    (m=2; automatic otherwise).

    basis: chrome/content/zotero/xpcom/schema.js#updateScrapersRemote,
    #_updateScrapersRemoteCallback, #_translatorXMLToDB, #_styleXMLToDB --
    GET <repo>/updated?last=<version.repository>&version=<app version>; store
    currentTime as version.repository and (automatic) now as
    version.lastcheck; REPLACE translators (priority 0 deletes) and csl rows.
    """
    fetch = fetch or _default_fetch
    now = time.time() if now is None else now
    is_manual = manual is True
    last = _version(conn, 'repository')
    url = repository_url + '/updated?' + ('last=%s&' % last if last else '') + \
        'version=' + app_version
    if manual is True:
        url += '&m=1'
    elif manual == 2:
        url += '&m=2'
    body = fetch(url)
    retry = None if is_manual else REPOSITORY_RETRY_INTERVAL + TIMER_FUDGE
    if not body:
        return {'result': False, 'next_check_in': retry}
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return {'result': False, 'next_check_in': retry}
    nodes = list(root.iter())
    current = [n for n in nodes if _local(n.tag) == 'currentTime']
    if not current:
        return {'result': False, 'next_check_in': retry}
    translators = [n for n in nodes if _local(n.tag) == 'translator']
    styles = [n for n in nodes if _local(n.tag) == 'style']
    ok_next = None if is_manual else REPOSITORY_CHECK_INTERVAL + TIMER_FUDGE
    try:
        conn.execute('SAVEPOINT repo')
        _set_version(conn, 'repository', int(current[0].text))
        if not is_manual:
            _set_version(conn, 'lastcheck', int(round(now)))
        if not translators and not styles:
            conn.execute('RELEASE repo')
            return {'result': -1, 'next_check_in': ok_next}
        for t in translators:
            if (_child_text(t, 'priority') or '').strip() == '0':
                conn.execute('DELETE FROM translators WHERE translatorID=?', (t.get('id'),))
                continue
            conn.execute(
                'REPLACE INTO translators VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                (t.get('id'), t.get('minVersion'), t.get('maxVersion'), t.get('lastUpdated'),
                 1, int(_child_text(t, 'priority')), int(t.get('type')),
                 _child_text(t, 'label'), _child_text(t, 'creator'),
                 _child_text(t, 'target') or None, _child_text(t, 'detectCode') or None,
                 _child_text(t, 'code')))
        for s in styles:
            conn.execute('REPLACE INTO csl VALUES (?,?,?,?)',
                         (s.get('id'), s.get('updated'), _child_text(s, 'title'),
                          _child_text(s, 'csl')))
        conn.execute('RELEASE repo')
    except Exception:
        conn.execute('ROLLBACK TO repo')
        conn.execute('RELEASE repo')
        return {'result': False, 'next_check_in': retry}
    return {'result': True, 'next_check_in': ok_next}


# ---------------------------------------------------------------------------
# PDF tools
# ---------------------------------------------------------------------------

def _tool_file_name(tool, platform):
    name = ('pdftotext-' if tool == 'converter' else 'pdfinfo-') + platform.replace(' ', '-', 1)
    if platform.startswith('Win'):
        name += '.exe'
    return name


def pdf_tools_latest(platform, fetch=None):
    """(converter version, info version) offered for the platform, or None.

    basis: chrome/content/zotero/preferences/preferences.js#checkPDFToolsDownloadVersion
    (<base>/<platform>.latest holds two whitespace-separated versions)
    """
    fetch = fetch or _default_fetch
    body = fetch(PDF_TOOLS_BASE_URL + platform.replace(' ', '-', 1) + '.latest')
    if not body:
        return None
    words = body.decode('utf-8', 'replace').split()
    return (words[0] if words else None, words[1] if len(words) > 1 else None)


def install_pdf_tool(data_dir, tool, version, platform, fetch=None):
    """Download pdftotext ('converter') or pdfinfo ('info') into the data
    directory, make it executable (Mac, Linux) and write <file>.version.

    basis: chrome/content/zotero/preferences/preferences.js#downloadPDFTool and
    #installPDFTools; chrome/content/zotero/xpcom/fulltext.js#registerPDFTool
    """
    fetch = fetch or _default_fetch
    name = _tool_file_name(tool, platform)
    body = fetch(PDF_TOOLS_BASE_URL + name + '-' + str(version))
    if not body:
        return False
    path = os.path.join(data_dir, name)
    with open(path, 'wb') as fh:
        fh.write(body)
    if platform.startswith('Mac') or platform.startswith('Linux'):
        os.chmod(path, 0o755)
    with open(path + '.version', 'w') as fh:
        fh.write(str(version))
    return True


def registered_pdf_tool(data_dir, tool, platform):
    """(fileName, version) of an installed tool, or None.
    basis: chrome/content/zotero/xpcom/fulltext.js#registerPDFTool ('UNKNOWN'
    when the .version file is missing or empty)"""
    name = _tool_file_name(tool, platform)
    path = os.path.join(data_dir, name)
    if not os.path.exists(path):
        return None
    version = None
    if os.path.exists(path + '.version'):
        with open(path + '.version', 'r', errors='replace') as fh:
            words = fh.read(128).split()
            version = words[0] if words else None
    return name, version or 'UNKNOWN'
