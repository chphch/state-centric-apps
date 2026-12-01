"""Confirm the four fixes of ../images/1.105.1/patches.js on the original app (README.md here): the writes run on a
copy of the served database, and the database is served again at the end. Run from the deployed code's app_builder
folder on casablanca, before and after the image is rebuilt with the fixes:

    python3 -I apps/immich/patches/probe_patches.py

Unfixed, the album's owner gets no_permission for the member's asset, the deleted user's row is still there (the
deletion job failed), and a library change refused for its import path is saved anyway; fixed, the asset leaves the
album, the row is gone, and the refused change leaves the library's import paths as they were. Unfixed, listing
the memories of a person who has one answers HTTP 500; fixed, it answers 200 with the memory and its asset.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import adapter as A  # noqa: E402
import immich_env as E  # noqa: E402

R = E.release("1.105.1")
NOW = dt.datetime(2026, 11, 20, 10, 0, tzinfo=dt.timezone.utc)
PHOTO = {"deviceId": "probe", "fileCreatedAt": "2026-11-19T10:00:00.000Z", "fileModifiedAt": "2026-11-19T10:00:00.000Z"}


def raw(method: str, path: str, body: dict | None = None, token: str | None = None):
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(R.base_url + path, data=data, method=method, headers=headers),
                                timeout=60) as resp:
        text = resp.read()
        return json.loads(text) if text else None


def psql(db: str, sql: str) -> str:
    return E.ssh(["docker", "exec", f"{R.key}-db", "psql", "-U", "postgres", "-d", db, "-tAc", sql]).strip()


def main() -> int:
    db = f"im1105_patch_{uuid.uuid4().hex[:6]}"
    E.snapshot(R, db)
    person = A.ImmichAPI("1.105.1")
    try:
        person.start(db, NOW)
        password = E.ssh(f"cat {R.secrets}/other_password").strip()
        token = raw("POST", "/api/auth/login", {"email": E.OTHER_EMAIL, "password": password})["accessToken"]
        other_id = raw("GET", "/api/user/me", token=token)["id"]
        other = A.ImmichAPI("1.105.1")  # the same app, with an API key of the other user's
        other.credential = raw("POST", "/api/api-key", {"name": "probe"}, token=token)["secret"]

        album = person.call("POST /api/album", {"albumName": "Shared"})
        person.call(f"PUT /api/album/{album['id']}/users", {"albumUsers": [{"userId": other_id, "role": "editor"}]})
        theirs = other.call("POST /api/asset/upload", {"assetData": {"$jpeg": "probe-member"}, "deviceAssetId": "m1",
                                                       **PHOTO})
        other.call(f"PUT /api/album/{album['id']}/assets", {"ids": [theirs["id"]]})
        print("1. the owner removes the member's asset:",
              person.call(f"DELETE /api/album/{album['id']}/assets", {"ids": [theirs["id"]]}))

        secret = "probe-" + uuid.uuid4().hex[:12]  # the person is the admin, who adds and deletes users
        user = person.call("POST /api/user", {"email": "tagger@example.invalid", "password": secret, "name": "Tagger"})
        theirs_token = raw("POST", "/api/auth/login", {"email": "tagger@example.invalid", "password": secret})["accessToken"]
        raw("POST", "/api/tag", {"name": "Mine", "type": "CUSTOM"}, token=theirs_token)
        person.call(f"DELETE /api/user/{user['id']}", {"force": True})
        person.settle()
        print("2. rows of the deleted user after its deletion job:",
              psql(db, f"SELECT count(*) FROM users WHERE id = '{user['id']}'"))

        lib = person.call("POST /api/library", {"type": "EXTERNAL", "ownerId": E.PERSON_ID, "name": "Probe",
                                                 "importPaths": [], "exclusionPatterns": []})
        try:
            person.call(f"PUT /api/library/{lib['id']}", {"importPaths": ["/probe/does-not-exist"]})
            answer = "taken"
        except RuntimeError as e:
            answer = str(e)[:90]
        print("3. a library change with a path that does not exist:", answer, "| stored importPaths:",
              psql(db, f"SELECT \"importPaths\" FROM libraries WHERE id = '{lib['id']}'"))

        photo = person.call("POST /api/asset/upload", {"assetData": {"$jpeg": "probe-memory"}, "deviceAssetId": "mem1",
                                                       **PHOTO})
        memory = person.call("POST /api/memories", {"type": "on_this_day", "data": {"year": 2025},
                                                     "memoryAt": "2026-11-19T00:00:00.000Z", "assetIds": [photo["id"]]})
        try:
            listed = person.call("GET /api/memories")
            mine = [m for m in listed if m["id"] == memory["id"]]
            answer = (f"HTTP 200, {len(listed)} memories; the new one's assets: "
                      f"{[a['id'] == photo['id'] for a in mine[0]['assets']] if mine else 'missing'}")
        except RuntimeError as e:
            answer = str(e)[:90]
        print("4. listing the memories:", answer)
    finally:
        person.stop()
        E.serve(R, E.DATABASE)
        E.ssh(["docker", "exec", f"{R.key}-db", "psql", "-U", "postgres", "-q", "-c",
               f"DROP DATABASE IF EXISTS {db} WITH (FORCE)"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
