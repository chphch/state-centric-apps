"""Proxy checks of Zotero 4.0.29.19 (`proxies`, `proxyHosts`).

Standard library only. Rewriting browser URLs through proxies is out of scope.
"""

import re

_PARAM_RE = {p: re.compile(r"([^%])" + p) for p in ("%p", "%d", "%f", "%h", "%a")}


def validate_proxy(scheme, multi_host, hosts, hosts_of_other_proxies):
    """Error code refusing a proxy save, or None: 'scheme.noHTTP',
    'host.invalid', 'scheme.noHost', 'scheme.noPath', 'scheme.invalid',
    'host.proxyExists'. `hosts_of_other_proxies` are the hostnames saved for
    other proxies.

    basis: chrome/content/zotero/xpcom/proxy.js Zotero.Proxy#validate, #save
    """
    if len(scheme) < 8 or (scheme[:7] != "http://" and scheme[:8] != "https://"):
        return "scheme.noHTTP"
    if not multi_host and (not hosts or not hosts[0]):
        return "host.invalid"
    if multi_host and not _PARAM_RE["%h"].search(scheme):
        return "scheme.noHost"
    if not _PARAM_RE["%p"].search(scheme) and (not _PARAM_RE["%d"].search(scheme)
                                                or not _PARAM_RE["%f"].search(scheme)):
        return "scheme.noPath"
    if scheme[:10] == "http://%h/" or scheme[:11] == "https://%h/":
        return "scheme.invalid"
    for h in hosts:
        if h in hosts_of_other_proxies:
            return "host.proxyExists"
    return None


def stored_proxy(multi_host, auto_associate, hosts):
    """(multiHost, autoAssociate, hostnames) as saved: autoAssociate only for
    multi-host proxies; hostnames sorted then lower-cased.

    basis: chrome/content/zotero/xpcom/proxy.js Zotero.Proxy#save
    """
    return (1 if multi_host else 0, 1 if (multi_host and auto_associate) else 0,
            [h.lower() for h in sorted(hosts)])
