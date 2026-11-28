"""Quick Copy format choice of Zotero 3.0.8 (settings rows 'quickCopySite' and pref
export.quickCopy.setting).

Standard library only.
"""
import re as _re
from urllib.parse import urlsplit as _urlsplit


def content_type(setting):
    """'bibliography/html=…' -> 'html'; '' when none. basis: xpcom/quickCopy.js#getContentType"""
    m = _re.search(r"(?:bibliography|export)/([^=]+)=.+$", setting or "")
    return m.group(1) if m else ""


def strip_content_type(setting):
    """basis: xpcom/quickCopy.js#stripContentType"""
    return _re.sub(r"(bibliography|export)(?:/[^=]+)?=(.+)$", r"\1=\2", setting or "")


def is_valid_setting(setting):
    """A format setting is 'bibliography[/html]=<style URI>' or 'export=<translator id>'.

    basis: xpcom/quickCopy.js#getContentFromItems (mode split), preferences.js#showQuickCopySiteEditor
    """
    return bool(_re.match(r"^(bibliography(/html)?|export)=.+$", setting or ""))


def format_from_url(url, site_rows, default_setting):
    """Format for copying while the browser shows `url`.

    `site_rows`: [(domainPath, format)] from settings where setting='quickCopySite'. A row matches
    when the URL's host:port ends with its domain and the URL path starts with its '/path'; the
    longest domain wins, then the longest path. No URL or no match -> `default_setting`
    (pref export.quickCopy.setting).

    basis: xpcom/quickCopy.js#getFormatFromURL
    """
    if not url:
        return default_setting
    try:
        parts = _urlsplit(url)
        host_port = parts.netloc.split("@")[-1]
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
    except ValueError:
        return default_setting
    m = _re.search(r"[^.]+\.[^.]+$", host_port)
    url_domain = m.group(0) if m else str(None)
    matches = []
    for domain_path, fmt in site_rows:
        if not (url_domain.lower() in domain_path.lower() or domain_path.startswith("/")):
            continue
        bits = domain_path.split("/")
        domain = bits[0]
        p = "/" + (bits[1] if len(bits) > 1 and bits[1] else "")
        if _re.search(domain + "$", host_port) and path.find(p) == 0:
            matches.append((fmt, len(domain), len(p)))
    if not matches:
        return default_setting
    matches.sort(key=lambda m: (-m[1], -m[2]))
    return matches[0][0]
