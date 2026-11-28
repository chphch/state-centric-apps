"""The one person an Immich environment serves (immich_env.py up), made through the app's own API, and the credential
its API takes, kept in a file (mode 600) for the adapter. Standard library only; run on casablanca, where the app
listens on 127.0.0.1 and the database container answers `docker exec`.

    python3 client.py 1.105.1 BASE SECRETS DB_CONTAINER PERSON_ID
        sign the person up as the admin (/api/auth/admin-sign-up), the first account: step 1's writes check and
        step 4's cases run as the person, and some of the API's writes (libraries, jobs, users, settings) only an
        admin may make, and this release has one admin at most; set the person's id to PERSON_ID; log the person in
        and make an API key (/api/api-key), which goes to SECRETS/api_key (the API takes it as "x-api-key"); then
        the person makes a second, ordinary user, OTHER_EMAIL (who need not change the password), for the writes
        that share with someone.
    python3 client.py 1.6.0_10-dev BASE SECRETS DB_CONTAINER PERSON_ID
        sign the person up (/auth/signUp; this release has no admin), set the person's id to PERSON_ID, and log in
        (/auth/login). The JWT goes to SECRETS/token; the API takes it as "Authorization: Bearer".

The id is set right after the person is made, before any row refers to them: Immich draws a random uuid, and the
port's users (app.json's deploy.users) name the person by id. The passwords are drawn here and kept in SECRETS, so the
person (and the other user) can log in again. Nothing is printed but what was made and where it went.
"""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import urllib.request
from pathlib import Path

PERSON_EMAIL, OTHER_EMAIL, DATABASE = "user@example.invalid", "other@example.invalid", "immich"


def keep(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def call(base: str, method: str, path: str, body: dict | None = None, headers: dict | None = None):
    data = json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          **(headers or {})})
    with urllib.request.urlopen(req, timeout=120) as r:
        text = r.read().decode("utf-8", "replace")
    return json.loads(text) if text else None


def set_id(container: str, old: str, new: str) -> None:
    """The person's id becomes `new`; refused (and so reported) if a row already refers to the old one."""
    sql = f"UPDATE users SET id = '{new}' WHERE id = '{old}'"
    done = subprocess.run(["docker", "exec", container, "psql", "-U", "postgres", "-d", DATABASE, "-v",
                           "ON_ERROR_STOP=1", "-tAc", sql], capture_output=True, text=True)
    if done.returncode != 0 or done.stdout.strip() != "UPDATE 1":
        raise SystemExit(f"client.py: setting the person's id failed: {done.stdout.strip()} {done.stderr.strip()}")


def release_1_105_1(base: str, out: Path, container: str, person_id: str) -> None:
    password, other_password = secrets.token_urlsafe(18), secrets.token_urlsafe(18)
    made = call(base, "POST", "/api/auth/admin-sign-up", {"email": PERSON_EMAIL, "password": password, "name": "User"})
    keep(out / "password", password)
    set_id(container, made["id"], person_id)
    login = call(base, "POST", "/api/auth/login", {"email": PERSON_EMAIL, "password": password})
    key = call(base, "POST", "/api/api-key", {"name": "app-builder"},
               {"Authorization": f"Bearer {login['accessToken']}"})
    keep(out / "api_key", key["secret"])
    me = call(base, "GET", "/api/user/me", headers={"x-api-key": key["secret"]})
    if me["id"] != person_id or not me["isAdmin"]:
        raise SystemExit(f"client.py: the key belongs to {me['id']} (admin: {me['isAdmin']}), not the admin "
                         f"{person_id}")
    call(base, "POST", "/api/user", {"email": OTHER_EMAIL, "password": other_password, "name": "Other",
                                     "shouldChangePassword": False}, {"x-api-key": key["secret"]})
    keep(out / "other_password", other_password)
    print(f"signed up {PERSON_EMAIL} as the admin (user {person_id}), who made {OTHER_EMAIL}; "
          f"the person's API key in {out / 'api_key'}")


def release_1_6_0(base: str, out: Path, container: str, person_id: str) -> None:
    password = secrets.token_urlsafe(18)
    made = call(base, "POST", "/auth/signUp", {"email": PERSON_EMAIL, "password": password})
    keep(out / "password", password)
    set_id(container, made["id"], person_id)
    login = call(base, "POST", "/auth/login", {"email": PERSON_EMAIL, "password": password})
    if login["userId"] != person_id:
        raise SystemExit(f"client.py: the login is {login['userId']}, not {person_id}")
    keep(out / "token", login["accessToken"])
    call(base, "POST", "/auth/validateToken", headers={"Authorization": f"Bearer {login['accessToken']}"})
    print(f"signed up {PERSON_EMAIL} (user {person_id}) and logged in; the JWT in {out / 'token'}")


def main(argv: list[str]) -> int:
    if len(argv) != 6 or argv[1] not in ("1.105.1", "1.6.0_10-dev"):
        print(__doc__)
        return 2
    release, base, out, container, person_id = argv[1], argv[2].rstrip("/"), Path(argv[3]).expanduser(), argv[4], argv[5]
    if release == "1.105.1":
        release_1_105_1(base, out, container, person_id)
    else:
        release_1_6_0(base, out, container, person_id)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
