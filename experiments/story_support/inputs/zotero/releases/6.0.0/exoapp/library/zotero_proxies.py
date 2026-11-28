"""Institutional proxies of Zotero 6.0.0: validation before save and URL
rewriting with a proxy scheme (`%h` host, `%p` path, `%d` directory, `%f`
file, `%a` anything; `%%` escapes).

Standard library only.
"""

import re
import urllib.parse

_PARAMS = {"%p": "(.*?)", "%d": "(.*?)", "%f": "(.*?)", "%a": "(.*?)"}
_PARAM_RE = {
    "%p": re.compile(r"([^%])%p"),
    "%d": re.compile(r"([^%])%d"),
    "%f": re.compile(r"([^%])%f"),
    "%h": re.compile(r"([^%])%h"),
    "%a": re.compile(r"([^%])%a"),
}


def validate_proxy(scheme, multi_host, hosts, hosts_of_other_proxies):
    """Return None when a proxy may be saved, else the app's error as a list
    (`["scheme.noHTTP"]`, `["host.invalid"]`, `["scheme.noHost"]`,
    `["scheme.noPath"]`, `["scheme.invalid"]`, `["host.proxyExists", host]`).
    Basis: chrome/content/zotero/xpcom/proxy.js#Zotero.Proxy.prototype.validate.
    """
    if len(scheme) < 8 or (not scheme.startswith("http://") and not scheme.startswith("https://")):
        return ["scheme.noHTTP"]
    if not multi_host and (not hosts or not hosts[0]):
        return ["host.invalid"]
    if multi_host and not _PARAM_RE["%h"].search(scheme):
        return ["scheme.noHost"]
    if not _PARAM_RE["%p"].search(scheme) and (not _PARAM_RE["%d"].search(scheme) or not _PARAM_RE["%f"].search(scheme)):
        return ["scheme.noPath"]
    if scheme.startswith("http://%h/") or scheme.startswith("https://%h/"):
        return ["scheme.invalid"]
    for host in hosts:
        if host in hosts_of_other_proxies:
            return ["host.proxyExists", host]
    return None


def _compile(scheme, multi_host):
    params = dict(_PARAMS)
    if multi_host:
        params["%h"] = r"([a-zA-Z0-9]+[.\-][a-zA-Z0-9.\-]+)"
    indices = {}
    for param in params:
        index = scheme.find(param)
        while index > 0 and scheme[index - 1] == "%":
            scheme = scheme[:index - 1] + scheme[index:]
            index = scheme.find(param, index + 1)
        if index != -1:
            indices[param] = index
    order = sorted(indices, key=lambda p: indices[p])
    if "://" in scheme:
        pattern = "^" + re.escape(scheme) + "$"
    else:
        pattern = "^https?" + re.escape("://" + scheme) + "$"
    for param in reversed(order):
        pattern = _replace_param(pattern, param, params[param])
    return scheme, indices, order, re.compile(pattern)


def _replace_param(pattern, param, fragment):
    escaped = re.escape(param)
    m = re.search(r"([^%])" + escaped, pattern)
    if not m:
        return pattern
    return pattern[:m.start()] + m.group(1) + fragment + pattern[m.end():]


def proxy_to_proper(url, scheme, multi_host, hosts, dots_to_hyphens=False):
    """Unproxied URL for a proxied one (unchanged when it does not match).
    Basis: chrome/content/zotero/xpcom/proxy.js#Zotero.Proxy.prototype.toProper, #compileRegexp."""
    scheme, indices, order, regexp = _compile(scheme, multi_host)
    m = regexp.match(url)
    if not m:
        return url
    groups = m.groups()
    prefix = "http://" if "https" not in scheme else "https://"
    if multi_host:
        proper = prefix + groups[order.index("%h")] + "/"
    else:
        proper = prefix + hosts[0] + "/"
    if dots_to_hyphens:
        proper = proper.replace("-", ".")
    if indices.get("%p"):
        proper += groups[order.index("%p")]
    else:
        d = groups[order.index("%d")]
        f = groups[order.index("%f")]
        if d != "":
            proper += d + "/"
        proper += f
    return proper


def proxy_to_proxy(url, scheme, multi_host, dots_to_hyphens=False):
    """Proxied URL for an unproxied one (returned as is when already proxied).
    Basis: chrome/content/zotero/xpcom/proxy.js#Zotero.Proxy.prototype.toProxy."""
    scheme, indices, order, regexp = _compile(scheme, multi_host)
    if regexp.match(url):
        return url
    u = urllib.parse.urlsplit(url)
    host_port = u.netloc
    path_query = (u.path or "/") + (("?" + u.query) if u.query else "") + (("#" + u.fragment) if u.fragment else "")
    out = scheme
    for param in reversed(order):
        if param == "%h":
            value = host_port.replace("-", ".") if dots_to_hyphens else host_port
        elif param == "%p":
            value = path_query[1:]
        elif param == "%d":
            value = path_query[:path_query.rfind("/")]
        elif param == "%f":
            value = path_query[path_query.rfind("/") + 1:]
        else:
            value = ""
        i = indices[param]
        out = out[:i] + value + out[i + 2:]
    return out
