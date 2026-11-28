"""The one person a wger environment serves (wger_env.py up), made through the app's own pages, and the credential
its API takes, kept in a file (mode 600) for the adapter. Standard library only; run on casablanca, where the app
listens on 127.0.0.1.

    python3 client.py 2.0 BASE USERNAME EMAIL SECRETS   sign up (/en/user/registration, the form without the captcha,
                                                        as USE_RECAPTCHA is off by default), then make the API key on
                                                        the app's own page (/en/user/api-key?new_key=1); the key goes
                                                        to SECRETS/token. The API takes it as "Authorization: Token".
    python3 client.py 1.0 BASE USERNAME - SECRETS       sign up (/user/registration, Django's UserCreationForm), then
                                                        log in through /login; the session's cookies (sessionid,
                                                        csrftoken) go to SECRETS/session.json. 1.0 has no API key: its
                                                        AJAX endpoints take the session, and a POST the CSRF token.

The password is drawn here and kept in SECRETS/password, so the person can log in again. Nothing is printed but what
was made and where it went.
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import re
import secrets
import sys
import urllib.parse
import urllib.request
from pathlib import Path


def keep(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def csrf_of(page: str) -> str:
    found = re.search(r"name=['\"]csrfmiddlewaretoken['\"][^>]*value=['\"]([^'\"]+)", page) or \
        re.search(r"value=['\"]([^'\"]+)['\"][^>]*name=['\"]csrfmiddlewaretoken['\"]", page)
    if found is None:
        raise SystemExit("client.py: the page has no CSRF token")
    return found.group(1)


def post_form(opener, url: str, fields: dict[str, str]) -> tuple[int, str, str]:
    page = opener.open(url, timeout=120).read().decode("utf-8", "replace")
    form = urllib.parse.urlencode({"csrfmiddlewaretoken": csrf_of(page), **fields}).encode()
    reply = opener.open(urllib.request.Request(url, data=form, method="POST", headers={"Referer": url}), timeout=300)
    return reply.status, urllib.parse.urlparse(reply.geturl()).path, reply.read().decode("utf-8", "replace")


def release_2_0(base: str, username: str, email: str, out: Path) -> None:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    password = secrets.token_urlsafe(18)
    status, landed, _ = post_form(opener, f"{base}/en/user/registration",
                                  {"username": username, "email": email, "password1": password,
                                   "password2": password})
    if landed.endswith("/registration"):
        raise SystemExit(f"client.py: the sign-up form came back ({status} {landed}): the app refused it")
    keep(out / "password", password)
    page = opener.open(f"{base}/en/user/api-key?new_key=1", timeout=120).read().decode("utf-8", "replace")
    keys = sorted(set(re.findall(r"\b([0-9a-f]{40})\b", page)))
    if len(keys) != 1:
        raise SystemExit(f"client.py: the API key page shows {len(keys)} keys, not one")
    keep(out / "token", keys[0])
    check = urllib.request.Request(f"{base}/api/v2/userprofile/", headers={
        "Authorization": f"Token {keys[0]}", "Accept": "application/json"})
    with urllib.request.urlopen(check, timeout=120) as r:
        profile = json.loads(r.read())["results"][0]
    print(f"signed up {username} (user {profile['user']}); API key in {out / 'token'}")


def release_1_0(base: str, username: str, out: Path) -> None:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    password = secrets.token_urlsafe(18)
    status, landed, _ = post_form(opener, f"{base}/user/registration",
                                  {"username": username, "password1": password, "password2": password})
    if landed.endswith("/registration"):
        raise SystemExit(f"client.py: the sign-up form came back ({status} {landed}): the app refused it")
    keep(out / "password", password)
    jar.clear()  # a session of its own, made by the login form as the AJAX endpoints' callers make it
    status, landed, _ = post_form(opener, f"{base}/login", {"username": username, "password": password})
    cookies = {c.name: c.value for c in jar}
    if landed.endswith("/login") or "sessionid" not in cookies or "csrftoken" not in cookies:
        raise SystemExit(f"client.py: the login form came back ({status} {landed}, cookies {sorted(cookies)})")
    keep(out / "session.json", json.dumps({"sessionid": cookies["sessionid"], "csrftoken": cookies["csrftoken"]}))
    check = urllib.request.Request(f"{base}/weight/api/get_weight_data/", headers={
        "X-Requested-With": "XMLHttpRequest", "Cookie": f"sessionid={cookies['sessionid']}"})
    with urllib.request.urlopen(check, timeout=120) as r:
        json.loads(r.read())
    print(f"signed up {username} and logged in; the session's cookies in {out / 'session.json'}")


def main(argv: list[str]) -> int:
    if len(argv) != 6 or argv[1] not in ("2.0", "1.0"):
        print(__doc__)
        return 2
    release, base, username, email, out = argv[1], argv[2].rstrip("/"), argv[3], argv[4], Path(argv[5]).expanduser()
    if release == "2.0":
        release_2_0(base, username, email, out)
    else:
        release_1_0(base, username, out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
