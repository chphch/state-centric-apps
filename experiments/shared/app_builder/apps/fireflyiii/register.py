"""Register the first user of an empty Firefly III database through the app's own sign-up form, on a server run.sh
started with TOKEN=0 (fresh.sh): GET /register for the form's CSRF token and the session cookie, then POST the email
and a random password in the form's own fields. verify_password is not sent, so the app does not ask the
leaked-password service (app/Validation/FireflyValidator.php#validateSecurePassword). The password is kept nowhere:
the API agent signs in with run.sh's token, and nobody signs in with the password.

    python3 register.py <base url> <email>
"""
from __future__ import annotations

import http.cookiejar
import re
import secrets
import sys
import urllib.parse
import urllib.request


def main() -> int:
    base, email = sys.argv[1].rstrip("/"), sys.argv[2]
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    page = opener.open(f"{base}/register", timeout=120).read().decode("utf-8", "replace")
    found = (re.search(r'name="_token"[^>]*value="([^"]+)"', page)
             or re.search(r'value="([^"]+)"[^>]*name="_token"', page))
    if found is None:
        print("register.py: no CSRF token on /register (is registration open?)", file=sys.stderr)
        return 2
    password = secrets.token_urlsafe(24)  # the form asks for at least 16 characters
    form = urllib.parse.urlencode({"_token": found.group(1), "email": email, "password": password,
                                   "password_confirmation": password}).encode()
    reply = opener.open(urllib.request.Request(f"{base}/register", data=form, method="POST"), timeout=300)
    landed = urllib.parse.urlparse(reply.geturl()).path
    if landed.startswith("/register"):
        print(f"register.py: the form came back ({reply.status} {landed}): the app refused it", file=sys.stderr)
        return 2
    print(f"registered {email}; the app redirected to {landed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
