"""Preferences, Quick Copy site matching and folder ids of Zotero 1.0.0.

Standard library only.  Paths in the docstrings are relative to app/.
"""

import re
import urllib.parse

PREF_DEFAULTS = {
    'firstRun': ('bool', True),
    'useDataDir': ('bool', False),
    'dataDir': ('text', ''),
    'lastDataDir': ('text', ''),
    'debug.log': ('bool', False),
    'debug.level': ('integer', 5),
    'debug.time': ('bool', False),
    'automaticScraperUpdates': ('bool', True),
    'cacheTranslatorData': ('bool', True),
    'zoteroPaneOnTop': ('bool', False),
    'statusBarIcon': ('integer', 2),
    'browserContentContextMenu': ('bool', True),
    'openURL.resolver': ('text', 'http://athene.gmu.edu:8888/lfp/LinkFinderPlus/Display'),
    'openURL.version': ('text', '0.1'),
    'parseEndNoteMIMETypes': ('bool', True),
    'automaticSnapshots': ('bool', True),
    'downloadAssociatedFiles': ('bool', False),
    'reportTranslationFailure': ('bool', True),
    'automaticTags': ('bool', True),
    'fontSize': ('text', '1.0'),
    'recursiveCollections': ('bool', False),
    'attachmentRenameFormatString': ('text', '{%c - }{%y - }{%t{50}}'),
    'capitalizeTitles': ('bool', True),
    'launchNonNativeFiles': ('bool', False),
    'lastCreatorFieldMode': ('integer', 0),
    'lastAbstractExpand': ('integer', 0),
    'lastRenameAssociatedFile': ('bool', False),
    'lastViewedFolder': ('text', 'L'),
    'keys.overrideGlobal': ('bool', False),
    'keys.openZotero': ('text', 'Z'),
    'keys.toggleFullscreen': ('text', 'F'),
    'keys.library': ('text', 'L'),
    'keys.quicksearch': ('text', 'K'),
    'keys.newItem': ('text', 'N'),
    'keys.newNote': ('text', 'O'),
    'keys.toggleTagSelector': ('text', 'T'),
    'keys.copySelectedItemCitationsToClipboard': ('text', 'A'),
    'keys.copySelectedItemsToClipboard': ('text', 'C'),
    'fulltext.textMaxLength': ('integer', 500000),
    'fulltext.pdfMaxPages': ('integer', 100),
    'search.useLeftBound': ('bool', True),
    'report.includeAllChildItems': ('bool', True),
    'report.combineChildItems': ('bool', True),
    'export.lastTranslator': ('text', '14763d24-8ba0-45df-8f52-b8d1108e7ac9'),
    'export.translatorSettings': ('text', 'true,false'),
    'export.lastStyle': ('text', 'http://purl.org/net/xbiblio/csl/styles/chicago-note.csl'),
    'export.bibliographySettings': ('text', 'save-as-rtf'),
    'export.bibliographyLocale': ('text', ''),
    'export.quickCopy.setting': ('text', 'bibliography=http://purl.org/net/xbiblio/csl/styles/chicago-note.csl'),
    'integration.autoRegenerate': ('integer', -1),
    'annotations.warnOnClose': ('bool', True),
}
"""name -> (value form, default).  basis: defaults/preferences/zotero.js"""

_ENUMS = {
    'fontSize': {'1.0', '1.25', '1.5'},
    'statusBarIcon': {'0', '1', '2'},
    'openURL.version': {'0.1', '1.0'},
    'export.bibliographySettings': {'save-as-rtf', 'save-as-html', 'copy-to-clipboard', 'print'},
    'integration.autoRegenerate': {'-1', '0', '1'},
    'lastCreatorFieldMode': {'0', '1'},
    'lastAbstractExpand': {'0', '1'},
}


def pref_value_ok(name, value):
    """prefs.R1 and prefs.R2 for one stored (text) value.

    basis: defaults/preferences/zotero.js (types);
    chrome/content/zotero/preferences/preferences.xul (menus, radio values,
    one-character key boxes); chrome/content/zotero/bibliography.xul;
    chrome/content/zotero/itemPane.js#switchCreatorMode (0/1)
    """
    if name not in PREF_DEFAULTS:
        return False
    kind = PREF_DEFAULTS[name][0]
    value = '' if value is None else str(value)
    if kind == 'bool' and value not in ('true', 'false'):
        return False
    if kind == 'integer' and not re.fullmatch(r'-?[0-9]+', value):
        return False
    if name in _ENUMS and value not in _ENUMS[name]:
        return False
    if name.startswith('keys.') and name != 'keys.overrideGlobal' and len(value) != 1:
        return False
    if name == 'lastViewedFolder' and parse_folder(value) is None:
        return False
    return True


def parse_folder(value):
    """'L' -> ('L', None); 'C123' -> ('C', 123); 'S45' -> ('S', 45); else None.
    basis: chrome/content/zotero/xpcom/collectionTreeView.js#setTree
    (/^(?:(C|S)([0-9]+)|L)$/)"""
    m = re.match(r'^(?:(C|S)([0-9]+)|L)$', value or '')
    if not m:
        return None
    if m.group(1):
        return m.group(1), int(m.group(2))
    return 'L', None


def quick_copy_format(conn, url, default_setting):
    """Quick Copy format for the page being shown.

    basis: chrome/content/zotero/xpcom/quickCopy.js#getFormatFromURL -- rows
    of settings('quickCopySite') whose key contains the host's last two labels
    (with port) are tried: the part before the first '/' is used as a regular
    expression that must match the end of host[:port], and '/' + the second
    '/'-separated part must begin the page path (with query); the longest
    domain, then longest path wins; otherwise default_setting (prefs
    export.quickCopy.setting).
    """
    if not url:
        return default_setting
    parts = urllib.parse.urlsplit(url)
    if not parts.hostname:
        return default_setting
    host_port = parts.netloc.rsplit('@', 1)[-1]
    url_path = (parts.path or '/') + (('?' + parts.query) if parts.query else '') + \
        (('#' + parts.fragment) if parts.fragment else '')
    m = re.search(r'[^.]+\.[^.]+$', host_port)
    url_domain = m.group(0) if m else 'null'
    rows = conn.execute("SELECT key, value FROM settings WHERE setting='quickCopySite' "
                        "AND key LIKE ?", ('%' + url_domain + '%',)).fetchall()
    matches = []
    for key, fmt in rows:
        pieces = key.split('/')
        domain = pieces[0]
        path = '/' + (pieces[1] if len(pieces) > 1 and pieces[1] else '')
        try:
            ok = re.search(domain + '$', host_port) is not None
        except re.error:
            ok = False
        if ok and url_path.startswith(path):
            matches.append((len(domain), len(path), fmt))
    if matches:
        matches.sort(key=lambda t: (-t[0], -t[1]))
        return matches[0][2]
    return default_setting
