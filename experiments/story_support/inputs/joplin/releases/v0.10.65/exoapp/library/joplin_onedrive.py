"""OneDrive (Microsoft Graph) client of Joplin v0.10.65 — an effect outside the app.

Basis: ReactNativeClient/lib/onedrive-api.js, lib/parameters.js,
lib/shim-init-node.js (fetch retries), CliClient/app/onedrive-api-node-utils.js
(CLI login), lib/components/screens/onedrive-login.js (mobile login),
lib/registry.js#oneDriveApi (auth kept in setting `sync.3.auth`).
"""

import http.server
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

TOKEN_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
AUTHORIZE_URL = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
GRAPH_URL = "https://graph.microsoft.com/v1.0"
MOBILE_REDIRECT_URL = "https://login.microsoftonline.com/common/oauth2/nativeclient"
OAUTH_PORTS = [9967, 8967, 8867]

# Client registrations as written in the app. Basis: lib/parameters.js
_PARAMETERS = {
    "dev": {"oneDrive": {"id": "cbabb902-d276-4ea4-aa88-062a5889d6dc", "secret": "YSvrgQMqw9NzVqgiLfuEky1"}},
    "prod": {"oneDrive": {"id": "e09fc0de-c958-424f-83a2-e56a721d331b", "secret": "JA3cwsqSGHFtjMwd5XoF5L5"}},
}
_DEMO = {"id": "606fd4d7-4dfb-4310-b8b7-a47d96aa22b6", "secret": "qabchuPYL7931$ePDEQ3~_$"}


class OneDriveError(Exception):
    def __init__(self, message, code=None, headers=None, request=None):
        super().__init__(message)
        self.code = code
        self.headers = headers or {}
        self.request = request


def client_parameters(env, is_demo):
    """OneDrive client id and secret for the build.

    Basis: lib/parameters.js#parameters — `env` 'dev' or 'prod'; the demo
    registration replaces it when the CLI runs with `--is-demo`.
    """
    p = dict(_PARAMETERS[env]["oneDrive"])
    if is_demo:
        p = dict(_DEMO)
    return p


def _stringify(query):
    """npm query-string 4 `stringify`: keys sorted, strict URI encoding."""
    return "&".join(urllib.parse.quote(str(k), safe="") + "=" + urllib.parse.quote(str(query[k]), safe="")
                    for k in sorted(query))


def auth_code_url(client_id, redirect_uri):
    """Login page URL. Basis: lib/onedrive-api.js#authCodeUrl (scope 'files.readwrite offline_access')."""
    return AUTHORIZE_URL + "?" + _stringify({
        "client_id": client_id,
        "scope": "files.readwrite offline_access",
        "response_type": "code",
        "redirect_uri": redirect_uri,
    })


def _multipart(fields):
    boundary = "----joplin" + uuid.uuid4().hex
    parts = []
    for k, v in fields:
        parts.append("--" + boundary + "\r\n" + 'Content-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (k, v))
    parts.append("--" + boundary + "--\r\n")
    return "".join(parts).encode("utf-8"), "multipart/form-data; boundary=" + boundary


def _retryable(error):
    """Basis: lib/shim-init-node.js#fetchRequestCanBeRetried (reset, DNS, timeout)."""
    if isinstance(error, (ConnectionResetError, socket.timeout, TimeoutError)):
        return True
    if isinstance(error, urllib.error.URLError) and not isinstance(error, urllib.error.HTTPError):
        reason = error.reason
        if isinstance(reason, (socket.gaierror, ConnectionResetError, socket.timeout, TimeoutError)):
            return True
    return False


class _Response:
    def __init__(self, status, reason, headers, body):
        self.status, self.reason, self.headers, self.body = status, reason, headers, body
        self.ok = status < 400

    def text(self):
        return self.body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.body.decode("utf-8"))


def fetch(url, method="GET", headers=None, body=None, timeout=120, max_retry=5):
    """HTTP request with the app's network retries.

    Basis: lib/shim-init-node.js#shimInit (shim.fetch) — retryable network
    errors are retried up to 5 times after 3, 6, 9… seconds; HTTP error
    statuses are returned, not raised.
    """
    retry = 0
    while True:
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return _Response(r.status, r.reason, dict(r.headers), r.read())
        except urllib.error.HTTPError as e:
            return _Response(e.code, e.reason, dict(e.headers or {}), e.read())
        except Exception as e:
            if _retryable(e):
                retry += 1
                if retry > max_retry:
                    raise
                time.sleep(retry * 3)
                continue
            raise


def exec_token_request(client_id, client_secret, is_public, code, redirect_uri):
    """Exchange a login code for tokens; returns the token response (auth).

    Basis: lib/onedrive-api.js#execTokenRequest — form fields client_id,
    client_secret (only when not public, i.e. the CLI), code, redirect_uri,
    grant_type=authorization_code. Raises "Could not retrieve auth code: …".
    """
    fields = [("client_id", client_id)]
    if not is_public:
        fields.append(("client_secret", client_secret))
    fields += [("code", code), ("redirect_uri", redirect_uri), ("grant_type", "authorization_code")]
    body, ctype = _multipart(fields)
    r = fetch(TOKEN_URL, "POST", {"Content-Type": ctype}, body)
    if not r.ok:
        raise OneDriveError("Could not retrieve auth code: %s: %s: %s" % (r.status, r.reason, r.text()))
    return r.json()


class OneDriveApi:
    """Graph client holding the auth (mirror of setting `sync.3.auth`).

    Basis: lib/onedrive-api.js#OneDriveApi. `on_auth_refreshed(auth or None)`
    is where the app writes `sync.3.auth` (JSON text, or NULL) —
    lib/registry.js#oneDriveApi.
    """

    def __init__(self, client_id, client_secret, is_public, auth=None, on_auth_refreshed=None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.is_public = is_public
        self.on_auth_refreshed = on_auth_refreshed
        self.auth = auth

    @classmethod
    def from_setting(cls, client_id, client_secret, app_type, stored_auth, on_auth_refreshed=None):
        """Basis: lib/registry.js#oneDriveApi — public unless the CLI; unparsable auth -> none."""
        auth = None
        if stored_auth:
            try:
                auth = json.loads(stored_auth)
            except ValueError:
                auth = None
        api = cls(client_id, client_secret, app_type != "cli", None, on_auth_refreshed)
        if stored_auth:
            api.set_auth(auth)
        return api

    def set_auth(self, auth):
        self.auth = auth
        if self.on_auth_refreshed:
            self.on_auth_refreshed(auth)

    def token(self):
        return self.auth.get("access_token") if self.auth else None

    def login_with_code(self, code, redirect_uri):
        """Basis: lib/onedrive-api.js#execTokenRequest (auth set, or cleared when the body is not JSON)."""
        try:
            self.set_auth(exec_token_request(self.client_id, self.client_secret, self.is_public, code, redirect_uri))
        except ValueError:
            self.set_auth(None)
            raise

    def refresh_access_token(self):
        """Basis: lib/onedrive-api.js#refreshAccessToken — auth cleared on failure."""
        if not self.auth or not self.auth.get("refresh_token"):
            self.set_auth(None)
            raise OneDriveError("Cannot refresh token: authentication data is missing. "
                                "Starting the synchronisation again may fix the problem.")
        fields = [("client_id", self.client_id)]
        if not self.is_public:
            fields.append(("client_secret", self.client_secret))
        fields += [("refresh_token", self.auth["refresh_token"]), ("redirect_uri", "http://localhost:1917"),
                   ("grant_type", "refresh_token")]
        body, ctype = _multipart(fields)
        r = fetch(TOKEN_URL, "POST", {"Content-Type": ctype}, body)
        if not r.ok:
            self.set_auth(None)
            raise OneDriveError(r.text() + ": TOKEN: " + str(self.auth))
        self.set_auth(r.json())

    def exec(self, method, path, query=None, data=None, headers=None):
        """One Graph request with the app's retries.

        Basis: lib/onedrive-api.js#exec — relative paths go under
        https://graph.microsoft.com/v1.0; JSON body for PATCH/POST; up to 5
        attempts: expired token -> refresh and retry, generalException/EAGAIN
        -> wait 3·n s and retry, itemNotFound on DELETE -> done; other errors
        raise with the Graph error code.
        """
        if not path:
            raise OneDriveError("Path is required")
        method = method.upper()
        headers = dict(headers or {})
        body = data
        if method in ("PATCH", "POST"):
            headers["Content-Type"] = "application/json"
            if data:
                body = json.dumps(data)
        if isinstance(body, str):
            body = body.encode("utf-8")
        url = path if path.startswith("https://") else GRAPH_URL + path
        if query:
            url += ("?" if "?" not in url else "&") + _stringify(query)
        for i in range(5):
            headers["Authorization"] = "bearer " + str(self.token())
            r = fetch(url, method, headers, body, timeout=300)
            if not r.ok:
                try:
                    err = r.json()
                except ValueError:
                    err = None
                e = err.get("error") if isinstance(err, dict) else None
                code = e.get("code") if isinstance(e, dict) else None
                msg = e.get("message") if isinstance(e, dict) else json.dumps(err) if err else "Undefined error"
                if code in ("InvalidAuthenticationToken", "unauthenticated"):
                    self.refresh_access_token()
                    continue
                if code in ("generalException", "EAGAIN"):
                    time.sleep((i + 1) * 3)
                    continue
                if code == "itemNotFound" and method == "DELETE":
                    return None
                raise OneDriveError(msg, code, r.headers, method + " " + url)
            return r
        raise OneDriveError("Could not execute request after multiple attempts: " + method + " " + url)

    def exec_json(self, method, path, query=None, data=None):
        return self.exec(method, path, query, data).json()

    def exec_text(self, method, path, query=None, data=None):
        return self.exec(method, path, query, data).text()

    def exec_bytes(self, method, path, query=None, data=None):
        return self.exec(method, path, query, data).body

    def app_directory(self):
        """Path of the app folder. Basis: lib/onedrive-api.js#appDirectory."""
        r = self.exec_json("GET", "/drive/special/approot")
        return r["parentReference"]["path"] + "/" + r["name"]


def _port_in_use(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def oauth_dance(api, log=print):
    """CLI OneDrive login; returns the auth (or None when not completed).

    Basis: CliClient/app/onedrive-api-node-utils.js#oauthDance — clears the
    auth, serves http://127.0.0.1:<port>/auth (first free of 9967, 8967, 8867)
    redirecting to the login page with redirect http://localhost:<port>; the
    `code` query parameter is exchanged for tokens; the server closes about 1 s
    after answering. The caller stores the result in `sync.3.auth`.
    """
    api.set_auth(None)
    port = next((p for p in OAUTH_PORTS if not _port_in_use(p)), None)
    if not port:
        raise OneDriveError("All potential ports are in use - please report the issue at https://github.com/laurent22/joplin")
    redirect = "http://localhost:%d" % port
    login_url = auth_code_url(api.client_id, redirect)
    page = '<!doctype html><html><head><meta charset="utf-8"></head><body>%s</body></html>'

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _write(self, code, message):
            self.send_response(code)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write((page % message).encode("utf-8"))

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == "/auth":
                self.send_response(302)
                self.send_header("Location", login_url)
                self.end_headers()
                return
            code = urllib.parse.parse_qs(u.query).get("code", [None])[0]
            if not code:
                self._write(400, '"code" query parameter is missing')
                return
            try:
                api.login_with_code(code, redirect)
                self._write(200, "The application has been authorised - you may now close this browser tab.")
                log("")
                log("The application has been successfully authorised.")
            except Exception as e:
                self._write(400, str(e))
                log("")
                log(str(e))
            threading.Timer(1.0, server.shutdown).start()

    server = http.server.HTTPServer(("", port), Handler)
    log('Please open the following URL in your browser to authenticate the application. The application will '
        'create a directory in "Apps/Joplin" and will only read and write files in this directory. It will have no '
        'access to any files outside this directory nor to any other personal data. No data will be shared with any third party.')
    log("")
    log("http://127.0.0.1:%d/auth" % port)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return api.auth


def mobile_login_code(url):
    """Code in the mobile login web view's redirect, or None.

    Basis: lib/components/screens/onedrive-login.js#webview_load (redirect
    https://login.microsoftonline.com/common/oauth2/nativeclient?code=…; the
    app then calls the token request as a public client and schedules a sync).
    """
    prefix = MOBILE_REDIRECT_URL + "?code="
    if url.startswith(prefix):
        return url.split("?code=")[1]
    return None
