"""ListenBrainz's API, for step 4's cases (../../case_writer.py), step 1's runs of the original app and the API agent of
the first experiment: every operation the release opens to other programs, read from the release's own Flask URL
map and view code, in its container (the release's pg_env.py up first). It is a run of step 4 (../../runs.py) that
writes two files:

    <version>.operations.json   the writes; case_writer.py writes one case for each
    <version>.reads.json        the reads

    [{"id": "api.submit_listen", "op": "POST /1/submit-listens", "interface": "ListenBrainz API v1",
      "parameters": [], "view": "listenbrainz.webserver.views.api.submit_listen", "action": "POST",
      "fields": [{"name": "listen_type", "in": "body", ...}, ...],
      "code": [{"label": "...", "lang": "python", "text": "<the source>"}, ...]}, ...]

    python3 -I api_operations.py v-2022-03-16.0 | v-2017-07-27      (on casablanca)

What counts as the API: the routes under /1/ (the REST API, "Authorization: Token"), and the Last.fm-compatible
/2.0/ endpoint, which takes what to do as `method=...`, so each method its view handles is an operation of its own
with `method` in its op's query (COMPAT_METHODS, checked here against the view's source; adapter.py sends it). The
pages (the website's own routes, which take a web login made through MusicBrainz's OAuth) are not: /api/auth/, the
page where a logged-in user approves a Last.fm-style token, is one of them. v-2022-03-16.0 also has a separate app for
older scrobblers (create_api_compat_app: the AudioScrobbler 1.2 handshake and submissions); its routes are read too and
listed with the interface "AudioScrobbler 1.2", but this environment does not serve that app (lb_env.py), so their
cases cannot run here.

A write is a POST under /1/ (the REST API writes only with POST), a /2.0/ method that stores something (a listen,
now-playing, a token, a session), and every AudioScrobbler route but none. The fields of an operation are what its view
reads from the call (request.args, request.form, the JSON body), found in the view's source; the source itself goes
with them, as the API has no schema to read them from.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)
import lb_env  # noqa: E402
from port import Config  # noqa: E402

WRITES = {"POST", "PUT", "PATCH", "DELETE"}

INTROSPECT = r'''
import inspect, json, sys
sys.path.insert(0, "/code/listenbrainz")
from listenbrainz import webserver
apps = []
if hasattr(webserver, "create_web_app"):
    apps.append(("web", webserver.create_web_app()))
    apps.append(("compat", webserver.create_api_compat_app()))
else:
    apps.append(("web", webserver.create_app()))
out = []
for name, app in apps:
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        view = inspect.unwrap(app.view_functions[rule.endpoint])
        try:
            source = inspect.getsource(view)
        except (OSError, TypeError):
            source = None
        helpers = {}
        module = sys.modules.get(view.__module__)
        if source and module is not None:  # the module's own functions the view calls by name
            for called in sorted(set(__import__("re").findall(r"\b([a-z_][a-z0-9_]*)\(", source))):
                f = getattr(module, called, None)
                if inspect.isfunction(f) and f.__module__ == view.__module__ and f is not view:
                    try:
                        helpers[called] = inspect.getsource(f)
                    except (OSError, TypeError):
                        pass
        out.append({"app": name, "route": rule.rule, "endpoint": rule.endpoint,
                    "methods": sorted(m for m in rule.methods if m not in ("HEAD", "OPTIONS")),
                    "view": view.__module__ + "." + view.__qualname__, "source": source, "helpers": helpers})
print(json.dumps(out))
'''

# /2.0/'s methods (views/api_compat.py, api_methods): (method, write, what it does)
COMPAT_METHODS = [
    ("auth.gettoken", True, "makes a token a user can approve on the website (a row of api_compat.token)"),
    ("auth.getsession", True, "turns an approved token into a session key (a row of api_compat.session)"),
    ("auth.getsessioninfo", False, "reads the session's user"),
    ("user.getinfo", False, "reads a user's listen count and name"),
    ("track.scrobble", True, "stores listens, as POST /1/submit-listens does"),
    ("track.updatenowplaying", True, "sets what the user is playing now, as POST /1/submit-listens with "
                                     "listen_type playing_now does"),
]

FIELD_PATTERNS = [
    ("query", r"request\.args\.get\(\s*['\"]([\w.\[\]]+)['\"]"),
    ("query", r"request\.args\[\s*['\"]([\w.\[\]]+)['\"]\s*\]"),
    ("form", r"request\.form\.get\(\s*['\"]([\w.\[\]]+)['\"]"),
    ("form", r"request\.form\[\s*['\"]([\w.\[\]]+)['\"]\s*\]"),
    ("body", r"\bdata\.get\(\s*['\"]([\w]+)['\"]"),
    ("body", r"\bdata\[\s*['\"]([\w]+)['\"]\s*\]"),
]


def introspect(r: lb_env.Release) -> list[dict[str, Any]]:
    out = lb_env.ssh(["docker", "exec", "-i", "-w", "/code/listenbrainz", f"{r.key}-app", "python3", "-"],
                     stdin=INTROSPECT)
    return json.loads(out.strip().splitlines()[-1])


def fields_of(text: str) -> list[dict[str, Any]]:
    seen, out = set(), []
    for where, pattern in FIELD_PATTERNS:
        for m in re.finditer(pattern, text):
            key = (where, m.group(1))
            if key not in seen:
                seen.add(key)
                out.append({"name": m.group(1), "in": where})
    return out


def interface_of(e: dict[str, Any]) -> str | None:
    if e["route"].startswith("/1/"):
        return "ListenBrainz API v1"
    if e["route"] == "/2.0/":
        return "Last.fm-compatible API 2.0"
    if e["app"] == "compat":
        return "AudioScrobbler 1.2"
    return None


def code_of(e: dict[str, Any], label: str) -> list[dict[str, Any]]:
    code = [{"label": label, "lang": "python", "text": e["source"]}]
    for name, text in e["helpers"].items():
        code.append({"label": f"{name}, which the view calls (the same module)", "lang": "python", "text": text})
    return code


def operations(found: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """(writes, reads, the routes left out as pages). A view the web app and v-2022-03-16.0's compat app both serve
    (/2.0/'s, the same endpoint in both) is read once, from the web app, which this environment serves (the compat
    app's own "/" is the AudioScrobbler handshake, not the web app's index page, so routes alone do not tell); an
    endpoint mounted on several routes (playlist item add, with and without <offset>) gets the route's own
    parameters in its id."""
    writes, reads, pages = [], [], []
    web_views = {(e["endpoint"], e["route"]) for e in found if e["app"] == "web"}
    per_endpoint: dict[str, int] = {}
    for e in found:
        if e["app"] == "web" or (e["endpoint"], e["route"]) not in web_views:
            per_endpoint[e["endpoint"]] = per_endpoint.get(e["endpoint"], 0) + 1
    for e in found:
        if e["app"] == "compat" and (e["endpoint"], e["route"]) in web_views:
            continue
        iface = interface_of(e)
        if iface is None:
            pages.append(f"{','.join(e['methods'])} {e['route']}")
            continue
        if not e["source"]:
            raise SystemExit(f"api_operations.py: {e['route']}: the source of {e['view']} was not found")
        params = re.findall(r"<(?:\w+:)?(\w+)>", e["route"])
        path = re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", e["route"])
        text = e["source"] + "\n".join(e["helpers"].values())
        if iface == "Last.fm-compatible API 2.0":
            for method, write, what in COMPAT_METHODS:
                if f"'{method}'" not in e["source"] and f'"{method}"' not in e["source"]:
                    raise SystemExit(f"api_operations.py: {e['view']} does not handle method {method!r}")
                verb = "POST" if write else "GET"
                if verb not in e["methods"]:
                    raise SystemExit(f"api_operations.py: {e['route']} does not take {verb}")
                entry = {"id": f"compat.{method}", "op": f"{verb} {path}?method={method}", "interface": iface,
                         "parameters": params, "view": e["view"], "action": method, "fields": fields_of(text),
                         "what": what,
                         "code": code_of(e, "The view that answers it (it dispatches on `method`; a session key, "
                                            "`sk`, comes from auth.getsession, adapter.py sends the person's)")}
                (writes if write else reads).append(entry)
            continue
        for verb in e["methods"]:
            # the REST API writes only with POST; every AudioScrobbler route stores something (the handshake makes a
            # session, the submissions store now-playing and listens)
            write = verb in WRITES if iface == "ListenBrainz API v1" else True
            name = e["endpoint"].split(".")[-1]
            ident = f"{e['endpoint'].split('.')[0]}.{name}" + ("" if len(e["methods"]) == 1 else f".{verb}")
            if per_endpoint[e["endpoint"]] > 1:  # the route's own parameters tell its mounts apart
                ident += "." + ("_".join(params) if params else "plain")
            entry = {"id": ident,
                     "op": f"{verb} {path}", "interface": iface, "parameters": params, "view": e["view"],
                     "action": verb, "fields": fields_of(text),
                     "code": code_of(e, "The view that answers it (Flask; the REST API takes the user's token in "
                                        "Authorization: Token <uuid>)" if iface == "ListenBrainz API v1" else
                                     "The view that answers it (Flask)")}
            (writes if write else reads).append(entry)
    for group in (writes, reads):
        ids = [o["id"] for o in group]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise SystemExit(f"api_operations.py: ids that are not unique: {dup}")
    return writes, reads, sorted(pages)


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in lb_env.RELEASES:
        print(__doc__)
        return 2
    r = lb_env.release(argv[1])
    cfg = Config.load(HERE / r.tag / "app.json")
    writes, reads, pages = operations(introspect(r))
    with cfg.open_run("step4", "operations") as run:
        for name, items in ((f"{cfg.version}.operations.json", writes), (f"{cfg.version}.reads.json", reads)):
            run.file(name).write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"ListenBrainz {r.tag}: {len(writes)} write operations, {len(reads)} reads, {len(pages)} page routes "
              f"left out -> {run.folder}")
        for o in writes:
            print(f"  write {o['id']}: {o['op']} ({o['interface']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
