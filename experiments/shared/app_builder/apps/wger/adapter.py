"""wger's side of a twin run (../../runtime_tester.py, AppAPI): the app's own API on casablanca, for release 2.0 (its
REST API, with the person's API key) or 1.0 (its AJAX endpoints, with the person's logged-in session).

    api = WgerAPI("2.0")
    api.start(db, now)          serve database `db` with the app, its clock stopped at `now` (wger_env.serve)
    api.call("POST /api/v2/weightentry/", {"date": "2026-11-19", "weight": "80.5"})
    api.call("GET /workout/api/user-preferences?do=set_show-comments", {"show": 1})
    api.reset()                 after the served database was made again (an isolated run): clear 2.0's cache
    api.stop()

An operation is "<METHOD> <path>", and its path may carry a query of its own: 1.0's endpoints take what to do as
`do=...` (api_operations.py names each such variant as an operation of its own), and those arguments go with the
call's. A GET's arguments are its query; a 2.0 write's are its JSON body; a 1.0 POST's are a form, as the app's pages
send it (a list is a field given more than once), with the session's CSRF token.

The app runs on casablanca and listens on 127.0.0.1 there (wger_env.py), so a caller elsewhere needs a tunnel to its
port (twin_smoke.py opens one). The credential is read from casablanca at each start and never written here: 2.0's
API key ("Authorization: Token"), 1.0's session cookies, whose row is in every copy of the database. A 1.0 session
lasts Django's two weeks from `up`; `down` and `up` make a new one. call raises RuntimeError with the response when
the app answers 4xx or 5xx, or redirects (1.0 sends a call without a session to its login page): a refusal the twin
run compares with the port's. It returns the JSON the app answers, or its text (1.0 answers "Success" or an HTML
fragment), or None for an empty answer.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import wger_env  # noqa: E402


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, D102 - urllib's signature
        return None  # the 3xx comes back as an HTTPError


class WgerAPI:
    def __init__(self, release: str, base: str | None = None):
        self.env = wger_env.release(release)
        self.base = base or self.env.base_url
        self.credential: dict[str, str] | None = None
        self.opener = urllib.request.build_opener(_NoRedirect())

    def start(self, db: str, now: Any = None) -> None:
        wger_env.serve(self.env, db, now)
        if self.env.tag == "2.0":
            self.credential = {"token": wger_env.ssh(f"cat {self.env.secrets}/token").strip()}
        else:
            self.credential = json.loads(wger_env.ssh(f"cat {self.env.secrets}/session.json"))

    def headers(self, method: str) -> dict[str, str]:
        if self.credential is None:
            raise RuntimeError("WgerAPI: start() first")
        if self.env.tag == "2.0":
            return {"Authorization": f"Token {self.credential['token']}", "Accept": "application/json",
                    "Content-Type": "application/json"}
        h = {"X-Requested-With": "XMLHttpRequest",
             "Cookie": f"sessionid={self.credential['sessionid']}; csrftoken={self.credential['csrftoken']}"}
        if method != "GET":
            h.update({"X-CSRFToken": self.credential["csrftoken"],
                      "Content-Type": "application/x-www-form-urlencoded"})
        return h

    def call(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        method, path = operation.split(" ", 1)
        route, _, own_query = path.partition("?")
        query = urllib.parse.parse_qsl(own_query, keep_blank_values=True)
        body = None
        if method == "GET":
            query += [(k, v) for k, vs in (arguments or {}).items() for v in (vs if isinstance(vs, list) else [vs])]
        elif arguments is not None:
            body = (json.dumps(arguments).encode() if self.env.tag == "2.0"
                    else urllib.parse.urlencode(arguments, doseq=True).encode())
        url = self.base + route + ("?" + urllib.parse.urlencode(query) if query else "")
        req = urllib.request.Request(url, data=body, method=method, headers=self.headers(method))
        try:
            with self.opener.open(req, timeout=120) as r:
                text = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            where = f" to {e.headers.get('Location')}" if 300 <= e.code < 400 else ""
            raise RuntimeError(f"{method} {path}: HTTP {e.code}{where} {e.read().decode('utf-8', 'replace')[:500]}") \
                from None
        if not text:
            return None
        try:
            return json.loads(text)
        except ValueError:
            return text

    def reset(self) -> None:
        """The served database was just made again from the template (an isolated twin run): 2.0 forgets what its
        file cache kept of the previous one (wger caches, among others, a workout's canonical form); the app opens a
        connection per request, so it reaches the new database without a restart. 1.0 keeps no cache."""
        if self.env.tag == "2.0":
            wger_env.ssh(f"docker exec {self.env.key}-app sh -c 'rm -rf /tmp/wger-cache/*'")

    def stop(self) -> None:
        self.credential = None
