"""Users, passwords, permissions, sessions and settings of Grocy v3.1.3.

Passwords: PHP password_hash($pw, PASSWORD_DEFAULT) is bcrypt with cost 10
and prefix `$2y$` (services/UsersService.php#CreateUser, #EditUser;
middleware/DefaultAuthMiddleware.php#ProcessLogin). The standard library has
no bcrypt, so it is implemented here in pure Python (Blowfish whose
constants are the hexadecimal digits of pi, computed below). It is slow
(about 2^cost × 1042 Blowfish encryptions) and was not run during this
conversion (questions file, Q-21).
"""

from __future__ import annotations

import base64 as _b64
import datetime as _dt
import hmac as _hmac
import os as _os
import secrets as _secrets

try:
    from .state import GrocyError, rows, insert, delete_where, find, by_id, loose_eq, php_empty, cfg
except ImportError:
    from state import GrocyError, rows, insert, delete_where, find, by_id, loose_eq, php_empty, cfg

_M32 = 0xFFFFFFFF


# ---------------------------------------------------------------- Blowfish constants

def _pi_hex_fraction(n_digits: int) -> str:
    """The first `n_digits` hexadecimal digits of the fractional part of pi (Machin's formula)."""
    guard = 16
    one = 1 << (4 * (n_digits + guard))

    def arctan_inv(x):
        term = one // x
        total = term
        x2, k, sign = x * x, 3, -1
        while term:
            term //= x2
            total += sign * (term // k)
            sign, k = -sign, k + 2
        return total

    pi = 4 * (4 * arctan_inv(5) - arctan_inv(239))
    frac = pi - 3 * one
    return format(frac >> (4 * guard), "0%dx" % n_digits)


_INIT = None


def _initial_state():
    """Blowfish's initial P-array (18 words) and S-boxes (4 × 256 words): pi's hex digits in order."""
    global _INIT
    if _INIT is None:
        digits = _pi_hex_fraction(8 * (18 + 4 * 256))
        words = [int(digits[i:i + 8], 16) for i in range(0, len(digits), 8)]
        _INIT = (words[:18], [words[18 + 256 * k: 18 + 256 * (k + 1)] for k in range(4)])
    p, s = _INIT
    return list(p), [list(box) for box in s]


def _encipher(P, S, L, R):
    s0, s1, s2, s3 = S
    for i in range(16):
        L ^= P[i]
        R ^= ((((s0[L >> 24] + s1[(L >> 16) & 0xFF]) & _M32) ^ s2[(L >> 8) & 0xFF]) + s3[L & 0xFF]) & _M32
        L, R = R, L
    L, R = R, L
    R ^= P[16]
    L ^= P[17]
    return L, R


def _stream2word(data, j):
    w = 0
    for _ in range(4):
        w = ((w << 8) | data[j]) & _M32
        j = (j + 1) % len(data)
    return w, j


def _expand_state(P, S, salt, key):
    j = 0
    for i in range(18):
        w, j = _stream2word(key, j)
        P[i] ^= w
    j, L, R = 0, 0, 0
    for i in range(0, 18, 2):
        w, j = _stream2word(salt, j); L ^= w
        w, j = _stream2word(salt, j); R ^= w
        L, R = _encipher(P, S, L, R)
        P[i], P[i + 1] = L, R
    for box in S:
        for i in range(0, 256, 2):
            w, j = _stream2word(salt, j); L ^= w
            w, j = _stream2word(salt, j); R ^= w
            L, R = _encipher(P, S, L, R)
            box[i], box[i + 1] = L, R


def _expand0(P, S, key):
    j = 0
    for i in range(18):
        w, j = _stream2word(key, j)
        P[i] ^= w
    L = R = 0
    for i in range(0, 18, 2):
        L, R = _encipher(P, S, L, R)
        P[i], P[i + 1] = L, R
    for box in S:
        for i in range(0, 256, 2):
            L, R = _encipher(P, S, L, R)
            box[i], box[i + 1] = L, R


_STD = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_BCR = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_TO_BCRYPT = str.maketrans(_STD, _BCR)
_FROM_BCRYPT = str.maketrans(_BCR, _STD)


def _b64_bcrypt(data: bytes) -> str:
    return _b64.b64encode(data).decode("ascii").rstrip("=").translate(_TO_BCRYPT)


def _unb64_bcrypt(text: str, n: int) -> bytes:
    std = text.translate(_FROM_BCRYPT)
    return _b64.b64decode(std + "=" * (-len(std) % 4))[:n]


def _bcrypt_raw(password: bytes, salt: bytes, cost: int) -> bytes:
    key = (password + b"\x00")[:72]
    P, S = _initial_state()
    _expand_state(P, S, salt, key)
    for _ in range(1 << cost):
        _expand0(P, S, key)
        _expand0(P, S, salt)
    ctext = b"OrpheanBeholderScryDoubt"
    words = [int.from_bytes(ctext[i:i + 4], "big") for i in range(0, 24, 4)]
    for _ in range(64):
        for i in range(0, 6, 2):
            words[i], words[i + 1] = _encipher(P, S, words[i], words[i + 1])
    return b"".join(w.to_bytes(4, "big") for w in words)[:23]


def password_hash(password: str, cost: int = 10, salt: bytes | None = None) -> str:
    """PHP password_hash(password, PASSWORD_DEFAULT): `$2y$10$` + 22 salt chars + 31 hash chars.

    Basis: services/UsersService.php#CreateUser, #EditUser; migrations/0027.php.
    """
    salt = salt if salt is not None else _os.urandom(16)
    raw = _bcrypt_raw(password.encode("utf-8"), salt, cost)
    return "$2y$%02d$%s%s" % (cost, _b64_bcrypt(salt)[:22], _b64_bcrypt(raw))


def password_verify(password: str, hashed: str) -> bool:
    """PHP password_verify() for bcrypt hashes ($2a$, $2b$, $2y$).

    Basis: middleware/DefaultAuthMiddleware.php#ProcessLogin.
    """
    try:
        prefix, cost, rest = hashed[1:3], int(hashed[4:6]), hashed[7:]
    except (TypeError, ValueError, IndexError):
        return False
    if prefix not in ("2a", "2b", "2y") or len(rest) != 53:
        return False
    salt = _unb64_bcrypt(rest[:22], 16)
    raw = _bcrypt_raw(password.encode("utf-8"), salt, cost)
    expected = "$%s$%02d$%s%s" % (prefix, cost, _b64_bcrypt(salt)[:22], _b64_bcrypt(raw))
    return _hmac.compare_digest(expected, hashed)


def password_needs_rehash(hashed: str) -> bool:
    """PHP password_needs_rehash(hash, PASSWORD_DEFAULT): true unless bcrypt cost 10.

    Basis: middleware/DefaultAuthMiddleware.php#ProcessLogin (users.C4).
    """
    return not (isinstance(hashed, str) and hashed[:4] in ("$2y$",) and hashed[4:7] == "10$" and len(hashed) == 60)


# ---------------------------------------------------------------- keys, sessions, users

def random_string(length: int,
                  allowed_chars: str = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ") -> str:
    """Session and API keys: `length` random characters of the alphabet.

    Basis: helpers/extensions.php#RandomString (PHP rand()); sessions and
    API keys use length 50 (SessionService.php#GenerateSessionKey,
    ApiKeyService.php#GenerateApiKey).
    """
    return "".join(_secrets.choice(allowed_chars) for _ in range(length))


def session_expiry(now: _dt.datetime, stay_logged_in: bool) -> str:
    """Expiry of a new session: now + 30 days, or PHP_INT_MAX >> 32 seconds (2038-01-19 03:14:07 UTC) as local time.

    Basis: services/SessionService.php#CreateSession.
    """
    if stay_logged_in:
        return _dt.datetime.fromtimestamp(2147483647).strftime("%Y-%m-%d %H:%M:%S")
    return (now + _dt.timedelta(seconds=2592000)).strftime("%Y-%m-%d %H:%M:%S")


def create_session(state, user_id, stay_logged_in=False, *, now) -> str:
    """Add a session for a user and return its key (sessions.C1). Basis: SessionService.php#CreateSession."""
    key = random_string(50)
    insert(state, "sessions", {"user_id": user_id, "session_key": key,
                               "expires": session_expiry(now, stay_logged_in)}, now)
    return key


def login(state, username, password, stay_logged_in=False, *, now):
    """Check credentials, create a session and rehash an outdated hash; return the session key or None.

    Basis: middleware/DefaultAuthMiddleware.php#ProcessLogin.
    """
    user = find(state, "users", username=username)
    if user is None or not password_verify(password, user.get("password") or ""):
        return None
    key = create_session(state, user["id"], stay_logged_in, now=now)
    if password_needs_rehash(user["password"]):
        user["password"] = password_hash(password)
    return key


def display_name(user) -> str:
    """"first last", or the one that is set, else the username.

    Basis: migrations/0125.sql#users_dto; helpers/extensions.php#GetUserDisplayName.
    """
    first, last = user.get("first_name") or "", user.get("last_name") or ""
    if first == "" and last != "":
        return last
    if last == "" and first != "":
        return first
    if first != "" and last != "":
        return first + " " + last
    return user.get("username")


def create_user(state, username, first_name, last_name, password, picture_file_name=None, *, config=None, now=None):
    """Create a user with the default permissions (users.C1).

    Basis: services/UsersService.php#CreateUser; the username is unique
    (migrations/0026.sql).
    """
    if find(state, "users", username=username) is not None:
        raise GrocyError("UNIQUE constraint failed: users.username")
    user = insert(state, "users", {"username": username, "first_name": first_name, "last_name": last_name,
                                   "password": password_hash(password), "picture_file_name": picture_file_name}, now)
    names = cfg(config, "DEFAULT_PERMISSIONS") or []
    for perm in rows(state, "permission_hierarchy"):
        if perm.get("name") in names:
            insert(state, "user_permissions", {"user_id": user["id"], "permission_id": perm["id"]})
    return user


def edit_user(state, user_id, username, first_name, last_name, password, picture_file_name=None) -> None:
    """Rewrite a user's names, picture and password hash (users.C2). Basis: UsersService.php#EditUser."""
    user = by_id(state, "users", user_id)
    if user is None:
        raise GrocyError("User does not exist")
    if password is None:
        raise GrocyError("EditUser(): Argument #5 ($password) must be of type string, null given")
    user.update({"username": username, "first_name": first_name, "last_name": last_name,
                 "password": password_hash(password), "picture_file_name": picture_file_name})


def set_permissions(state, user_id, permission_ids, *, config=None) -> None:
    """Replace a user's permissions (user_permissions.C1).

    Basis: controllers/UsersApiController.php#SetPermissions — deletes all,
    then inserts the list (only permission 1 in MODE demo/prerelease); a
    duplicate id fails after the delete (no transaction).
    """
    delete_where(state, "user_permissions", lambda r: loose_eq(r.get("user_id"), user_id))
    ids = [1] if cfg(config, "MODE") in ("demo", "prerelease") else list(permission_ids)
    if len({str(i) for i in ids}) != len(ids):
        raise GrocyError("UNIQUE constraint failed: user_permissions.user_id, user_permissions.permission_id")
    for pid in ids:
        insert(state, "user_permissions", {"user_id": user_id, "permission_id": pid})


def permission_names(state, user_id) -> set:
    """Names of the permissions a user holds, including all descendants of granted ones.

    Basis: migrations/0110.sql#permission_tree, #user_permissions_resolved;
    controllers/Users/User.php#hasPermission.
    """
    hierarchy = rows(state, "permission_hierarchy")
    granted = [str(r.get("permission_id")) for r in rows(state, "user_permissions") if loose_eq(r.get("user_id"), user_id)]
    names, todo = set(), list(granted)
    seen = set()
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        for p in hierarchy:
            if str(p["id"]) == pid:
                names.add(p.get("name"))
            if p.get("parent") is not None and str(p["parent"]) == pid:
                todo.append(str(p["id"]))
    return names


def has_permission(state, user_id, name) -> bool:
    """Basis: controllers/Users/User.php#checkPermission."""
    return name in permission_names(state, user_id)


# ---------------------------------------------------------------- user settings

def get_user_setting(state, user_id, key, *, defaults=None):
    """A user's setting value, else the default of config-dist.php, else None.

    Basis: services/UsersService.php#GetUserSetting.
    """
    row = next((r for r in rows(state, "user_settings") if loose_eq(r.get("user_id"), user_id) and r.get("key") == key), None)
    if row is not None:
        return row.get("value")
    return (defaults or {}).get(key)


def set_user_setting(state, user_id, key, value, *, now=None) -> None:
    """Insert or replace one of a user's settings (user_settings.C1). Basis: UsersService.php#SetUserSetting."""
    if isinstance(value, bool):
        value = "1" if value else "0"
    row = next((r for r in rows(state, "user_settings") if loose_eq(r.get("user_id"), user_id) and r.get("key") == key), None)
    if row is not None:
        row["value"] = value
    else:
        insert(state, "user_settings", {"user_id": user_id, "key": key, "value": value}, now)


def delete_user_setting(state, user_id, key) -> None:
    """Basis: services/UsersService.php#DeleteUserSetting."""
    delete_where(state, "user_settings", lambda r: loose_eq(r.get("user_id"), user_id) and r.get("key") == key)


def _bool_setting(v):
    return str(v).strip().lower() in ("1", "true") if v is not None else False


def inside_night_mode_range(settings: dict, now: _dt.datetime):
    """Whether the browser clock is inside the user's auto night mode range; None when off or invalid.

    Basis: public/js/grocy_nightmode.js#CheckNightMode — start and end are
    today at the HH:mm settings, end + 1 day when the range goes over
    midnight, inside when start < now < end (moment isBetween).
    """
    if not _bool_setting(settings.get("auto_night_mode_enabled")):
        return None
    try:
        f = _dt.datetime.strptime(str(settings.get("auto_night_mode_time_range_from")), "%H:%M")
        t = _dt.datetime.strptime(str(settings.get("auto_night_mode_time_range_to")), "%H:%M")
    except ValueError:
        return None
    start = now.replace(hour=f.hour, minute=f.minute, second=0, microsecond=0)
    end = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
    if _bool_setting(settings.get("auto_night_mode_time_range_goes_over_midnight")):
        end += _dt.timedelta(days=1)
    return start < now < end
