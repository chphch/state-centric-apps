"""Proxy (EZProxy-style) validation of Zotero 3.0.8 (zotero.proxies / zotero.proxyHosts).

Standard library only.
"""
import re as _re

_PARAM_RE = {p: _re.compile(r"([^%])" + p) for p in ("%p", "%d", "%f", "%h", "%a")}


def validate_proxy(proxy_id, scheme, hosts, other_proxy_hosts):
    """Error the app reports when saving a proxy, or None.

    `other_proxy_hosts`: {hostname: proxyID} of saved proxies. Errors (localized keys):
    'scheme.noHTTP' (shorter than 8 or not starting http:// / https://), 'host.invalid' (no first
    host — checked for every proxy because the code tests the never-set `multiSite`),
    'scheme.noPath' (no %p and not both %d and %f), 'scheme.invalid' (starts http://%h/ or
    https://%h/), ('host.proxyExists', host) when a host belongs to another saved proxy.

    basis: xpcom/proxy.js#Proxy.validate
    """
    if len(scheme) < 8 or (scheme[:7] != "http://" and scheme[:8] != "https://"):
        return ("scheme.noHTTP",)
    if not hosts or not hosts[0]:
        return ("host.invalid",)
    if not _PARAM_RE["%p"].search(scheme) and (not _PARAM_RE["%d"].search(scheme)
                                                or not _PARAM_RE["%f"].search(scheme)):
        return ("scheme.noPath",)
    if scheme[:10] == "http://%h/" or scheme[:11] == "https://%h/":
        return ("scheme.invalid",)
    for h in hosts:
        owner = other_proxy_hosts.get(h)
        if owner is not None and owner != proxy_id:
            return ("host.proxyExists", h)
    return None


def hosts_to_store(hosts):
    """Hosts as stored in proxyHosts: sorted (as given), each lower-cased.

    basis: xpcom/proxy.js#Proxy.save
    """
    return [h.lower() for h in sorted(hosts)]


def auto_associate_to_store(multi_host, auto_associate):
    """basis: xpcom/proxy.js#Proxy.save (autoAssociate only with multiHost)"""
    return 1 if (multi_host and auto_associate) else 0
