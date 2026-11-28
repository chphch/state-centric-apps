"""Quick Copy format selection of Zotero 4.0.29.19 (pref
export.quickCopy.setting and `settings` rows setting='quickCopySite').

Standard library only. Formatting the copied citation itself is out of scope.
"""

import json
import re
from urllib.parse import urlsplit


def unserialize_setting(setting):
    """Setting object {'mode', 'contentType', 'id', 'locale'} from JSON text
    or a string like 'bibliography/html=<style id>' / 'export=<translator id>';
    {} when neither; non-strings returned as given.

    basis: chrome/content/zotero/xpcom/quickCopy.js#unserializeSetting
    """
    if not isinstance(setting, str):
        return setting
    try:
        return json.loads(setting)
    except ValueError:
        m = re.search(r"(bibliography|export)(?:/([^=]+))?=(.+)$", setting)
        if not m:
            return {}
        return {"mode": m.group(1), "contentType": m.group(2) or "", "id": m.group(3), "locale": ""}


def site_value(format_string, locale):
    """`settings.value` written for a quickCopySite row: the setting object
    of the chosen format with the chosen locale, as JSON.

    basis: chrome/content/zotero/preferences/preferences_export.js (REPLACE INTO settings 'quickCopySite')
    """
    obj = unserialize_setting(format_string)
    obj["locale"] = locale
    return json.dumps(obj, separators=(",", ":"))


def format_from_url(url, default_setting, site_rows):
    """JSON text of the Quick Copy format used for a page: for http(s) URLs
    the matching `quickCopySite` row whose domain is the host or a parent
    domain and whose path is a prefix of the URL path (longest domain, then
    longest path wins); otherwise the pref export.quickCopy.setting.
    `site_rows` are (key, value) of settings rows with setting='quickCopySite'.

    basis: chrome/content/zotero/xpcom/quickCopy.js#getFormatFromURL
    """
    default = json.dumps(unserialize_setting(default_setting), separators=(",", ":"))
    if not url:
        return default
    try:
        u = urlsplit(url)
    except ValueError:
        return default
    if u.scheme not in ("http", "https") or not u.netloc:
        return default
    host_port = u.netloc.rsplit("@", 1)[-1]
    path = (u.path or "/") + (("?" + u.query) if u.query else "") + (("#" + u.fragment) if u.fragment else "")
    dm = re.search(r"(?:[^.]+\.)?[^.]+(?=\.?$)", host_port)
    if not dm:
        return default
    matches = []
    for key, value in site_rows:
        if dm.group(0).lower() not in key.lower() and not key.startswith("/"):
            continue  # SQL: key LIKE '%<domain>%' OR key LIKE '/%'
        domain = key.split("/", 1)[0]
        row_path = key[len(domain):] or "/"
        if re.search("(^|[./])" + re.escape(domain) + "$", host_port, re.I) and path.startswith(row_path):
            matches.append((len(domain), len(row_path),
                            json.dumps(unserialize_setting(value), separators=(",", ":"))))
    if not matches:
        return default
    matches.sort(key=lambda m: (-m[0], -m[1]))
    return matches[0][2]
