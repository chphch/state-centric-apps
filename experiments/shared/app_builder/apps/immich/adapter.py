"""Immich's side of a twin run (../../runtime_tester.py, AppAPI): the app's own API on casablanca, for release v1.105.1
(its REST API under /api, with the person's API key) or v1.6.0_10-dev (its routes at the root, with the person's JWT).

    api = ImmichAPI("1.105.1")
    api.start(db, now)          serve database `db` with the app, its clock and the database's stopped at `now`
    api.call("POST /api/album", {"albumName": "Trip"})
    api.call("POST /api/asset/upload", {"assetData": {"$jpeg": "beach"}, "deviceAssetId": "a1", "deviceId": "d1",
                                        "fileCreatedAt": "2026-11-19T10:00:00.000Z", ...})
    api.settle()                after a case's calls, before its rows are read: wait for the background jobs they queued
    api.reset()                 after the served database was made again (an isolated run): restart the app
    api.stop()

An operation is "<METHOD> <path>". A GET's arguments are its query. A write's are its JSON body, except the uploads
(MULTIPART: an asset, a profile image), whose arguments are form fields as the app's clients send them: a field whose
value is {"$jpeg": "<label>"} is an image file made from the label (media.py; a label of its own per asset, as Immich
refuses a second upload of the same bytes), with "exif": {"make", "model", "taken"} the camera fields a photo carries,
and {"$file": "<name>", "$base64": "..."} is any other file. A DELETE may
carry a JSON body (Immich takes the ids to delete that way).

The app runs on casablanca and listens on 127.0.0.1 there (immich_env.py), so a caller elsewhere needs a tunnel to its
port (twin_smoke.py opens one). The credential is read from casablanca at each start and never written here: v1.105.1's
API key ("x-api-key"; its row in api_keys is hashed and in every copy of the database), v1.6.0_10-dev's JWT
("Authorization: Bearer"; signed with the environment's secret, valid 36,500 days). call raises RuntimeError with the
response when the app answers 4xx or 5xx: a refusal the twin run compares with the port's. It returns the JSON the
app answers, or its text, or None for an empty answer. A download's bytes come back as {"$bytes": <count>, "sha1": ...}.
"""
from __future__ import annotations

import base64
import hashlib
import json
import shlex
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import immich_env  # noqa: E402
import media  # noqa: E402

MULTIPART = {"1.105.1": {"POST /api/asset/upload", "POST /api/user/profile-image"},
             "1.6.0_10-dev": {"POST /asset/upload"}}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, D102 - urllib's signature
        return None  # the 3xx comes back as an HTTPError


def form_data(fields: dict[str, Any], boundary: str, bare_names: bool = False) -> bytes:
    """multipart/form-data: a plain value is a field (a list, the field once per item); {"$jpeg": label} and
    {"$file": name, "$base64": data} are files. A $jpeg file is named `<label>.jpg`, or `<label>` with bare_names:
    v1.6.0_10-dev's own client, the mobile app, sends an asset's name up to its first dot
    (mobile/lib/shared/services/backup.service.dart#backupAsset), and the app stores that name as exif.imageName.
    The plain fields go before the files whatever order `fields` has, as the app's clients send them: v1.6.0_10-dev's
    upload builds a file's folder and name from the deviceId and fileExtension fields while it reads the file part
    (config/multer-option.config.ts#multerOption), so a field sent after the file is read as undefined."""
    parts, files = [], []
    for name, value in fields.items():
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and "$jpeg" in item:
                filename, kind = (str(item["$jpeg"]) if bare_names else f"{item['$jpeg']}.jpg"), "image/jpeg"
                data = media.jpeg(str(item["$jpeg"]), item.get("exif"))
            elif isinstance(item, dict) and "$file" in item:
                filename, data = str(item["$file"]), base64.b64decode(item.get("$base64", ""))
                kind = item.get("$type", "application/octet-stream")
            else:
                text = json.dumps(item) if isinstance(item, (dict, list)) else (
                    str(item).lower() if isinstance(item, bool) else str(item))
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
                             + text.encode() + b"\r\n")
                continue
            files.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                         f"Content-Type: {kind}\r\n\r\n".encode() + data + b"\r\n")
    return b"".join(parts + files) + f"--{boundary}--\r\n".encode()


class ImmichAPI:
    def __init__(self, release: str, base: str | None = None, env: Any = None):
        """`env` is the stack the app runs in when it is not the release's own environment (a pool's stack under
        its own key and port: its URL, secrets and Redis); None is the release's own."""
        self.env = env or immich_env.release(release)
        self.base = base or self.env.base_url
        self.credential: str | None = None
        self.opener = urllib.request.build_opener(_NoRedirect())

    def start(self, db: str, now: Any = None) -> None:
        immich_env.serve(self.env, db, now)
        name = "api_key" if self.env.tag == "1.105.1" else "token"
        self.credential = immich_env.ssh(f"cat {self.env.secrets}/{name}").strip()

    def headers(self) -> dict[str, str]:
        if self.credential is None:
            raise RuntimeError("ImmichAPI: start() first")
        if self.env.tag == "1.105.1":
            return {"x-api-key": self.credential, "Accept": "application/json"}
        return {"Authorization": f"Bearer {self.credential}", "Accept": "application/json"}

    def call(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        method, path = operation.split(" ", 1)
        route, _, own_query = path.partition("?")
        query = urllib.parse.parse_qsl(own_query, keep_blank_values=True)
        headers, body = self.headers(), None
        if method == "GET":
            query += [(k, str(v).lower() if isinstance(v, bool) else v) for k, vs in (arguments or {}).items()
                      for v in (vs if isinstance(vs, list) else [vs])]
        elif f"{method} {route}" in MULTIPART[self.env.tag]:
            boundary = f"----immich-env-{uuid.uuid4().hex}"
            body = form_data(arguments or {}, boundary, bare_names=self.env.tag == "1.6.0_10-dev")
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif arguments is not None:
            body = json.dumps(arguments).encode()
            headers["Content-Type"] = "application/json"
        url = self.base + route + ("?" + urllib.parse.urlencode(query) if query else "")
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with self.opener.open(req, timeout=120) as r:
                kind, raw = r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as e:
            where = f" to {e.headers.get('Location')}" if 300 <= e.code < 400 else ""
            raise RuntimeError(f"{method} {path}: HTTP {e.code}{where} {e.read().decode('utf-8', 'replace')[:500]}") \
                from None
        if not raw:
            return None
        if "json" in kind or kind.startswith("text/"):
            text = raw.decode("utf-8", "replace")
            try:
                return json.loads(text)
            except ValueError:
                return text
        return {"$bytes": len(raw), "sha1": hashlib.sha1(raw).hexdigest(), "type": kind}

    # Jobs waiting or running in every Bull queue (Bull v4 keeps both as lists, bull:<queue>:wait and :active)
    BULL_JOBS = ("local n = 0 for _, s in ipairs({'wait', 'active'}) do for _, k in ipairs(redis.call('KEYS', "
                 "'bull:*:' .. s)) do n = n + redis.call('LLEN', k) end end return n")
    # v1.105.1's BullMQ queues (prefix immich_bull): the jobs waiting or running in the queues that are not paused
    # (a paused queue's meta has paused = 1; immich_env.PAUSED_QUEUES are paused at every start)
    BULLMQ_JOBS = ("local n = 0 for _, s in ipairs({'wait', 'active', 'prioritized'}) do "
                   "for _, k in ipairs(redis.call('KEYS', 'immich_bull:*:' .. s)) do "
                   "local q = string.sub(k, 1, -(string.len(s) + 2)) "
                   "if redis.call('HGET', q .. ':meta', 'paused') ~= '1' then "
                   "if s == 'prioritized' then n = n + redis.call('ZCARD', k) else n = n + redis.call('LLEN', k) end "
                   "end end end return n")

    def settle(self, timeout: float = 120.0) -> None:
        """Wait until the app has run the background jobs that the calls just queued, so that a twin run reads the
        rows those jobs write. v1.6.0_10-dev runs its thumbnail and EXIF jobs inside the server through Bull queues in
        Redis after the call has answered (an upload's exif row comes a second or two later), so this waits until no
        Bull queue has a job waiting or running. v1.105.1 runs its job worker inside the app with its media and
        machine-learning queues paused (immich_env.PAUSED_QUEUES), so this waits until the other BullMQ queues have no
        job waiting or running: the jobs that change rows after the call (emptying the trash, deleting a user) have
        run. Raises RuntimeError when jobs are still there after `timeout` seconds. runtime_tester.py and step 1's
        writes check call it after a case's or a write's API calls and before they read the app's rows."""
        script = self.BULLMQ_JOBS if self.env.tag == "1.105.1" else self.BULL_JOBS
        deadline = time.monotonic() + timeout
        while True:
            left = int(immich_env.ssh(f"docker exec {self.env.key}-redis redis-cli EVAL "
                                      f"{shlex.quote(script)} 0").strip() or 0)
            if left == 0:
                return
            if time.monotonic() > deadline:
                raise RuntimeError(f"ImmichAPI.settle: {left} background jobs still queued after {timeout:.0f} s")
            time.sleep(0.5)

    def reset(self) -> None:
        """The served database was just made again from the template (an isolated twin run): the app's connection
        pool still holds connections to the database that was dropped, so the app is restarted, with the same clock,
        and Redis's queues of the previous copy's jobs are emptied; emptying Redis also drops the media queues' pause,
        so it is made again (immich_env's pause_media)."""
        r = self.env
        immich_env.ssh(["bash", "-s"], stdin=f"set -euo pipefail\n{immich_env.functions(r)}\n"
                       f"docker exec {r.key}-redis redis-cli FLUSHALL >/dev/null\ndocker restart {r.key}-app >/dev/null\n"
                       f"timeout 600 bash -c 'until curl -sf -o /dev/null {r.base_url}{r.health}; do sleep 1; done'\n"
                       f"pause_media\n")

    def stop(self) -> None:
        self.credential = None
