"""Firefly III's side of a twin run (../../runtime_tester.py, AppAPI): the app's own REST API on casablanca.

    api = FireflyAPI()
    api.start(db, now)                     serve database `db` with the app (pg_env.serve) and read the token
    api.call("POST /api/v1/tags", {...})   one request: "<METHOD> <path>" and the JSON body (or the query for a GET)
    api.reset()                            after the served database was made again (an isolated run): clear its cache
    api.stop()

The app runs on casablanca and listens on 127.0.0.1 there (pg_env.py), so the caller needs a tunnel to port 18080
(`ssh -fN -L 18080:127.0.0.1:18080 casablanca`; twin_smoke.py opens and closes it). The token is the personal access
token pg_env.py up made, kept in ~/.cache/ffpg/token on casablanca and read from there at each start; it is never
written here. call raises RuntimeError with the response when the app answers 4xx or 5xx: a refusal the twin run
compares with the port's. The app's clock cannot be stopped (pg_env.py), so `now` is not used.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import pg_env

BASE = f"http://127.0.0.1:{pg_env.APP_PORT}"


class FireflyAPI:
    def __init__(self, base: str = BASE):
        self.base, self.token = base, None

    def start(self, db: str, now: Any = None) -> None:
        pg_env.serve(db)
        self.token = pg_env.ssh("cat ~/.cache/ffpg/token").strip()

    def call(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        method, path = operation.split(" ", 1)
        url, body = self.base + path, None
        if method == "GET" and arguments:
            url += "?" + urllib.parse.urlencode(arguments)
        elif arguments is not None:
            body = json.dumps(arguments).encode()
        req = urllib.request.Request(url, data=body, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.api+json",
            "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                text = r.read().decode()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path}: HTTP {e.code} {e.read().decode()[:500]}") from None
        return json.loads(text) if text else None

    def reset(self) -> None:
        """The served database was just made again from the template (an isolated twin run): the app forgets what its
        file cache kept of the previous one (preferences, the user's administration). The app opens a connection per
        request, so it reaches the new database without a restart."""
        pg_env.ssh("docker exec ffpg-app sh -c 'cd /var/www/html && php artisan cache:clear >/dev/null'")

    def stop(self) -> None:
        self.token = None
