"""Passwords, session keys and API keys of Grocy v2.5.0.

PHP's password_hash(PASSWORD_DEFAULT) is bcrypt with cost 10 ('$2y$10$...',
60 characters). The standard library has no bcrypt, so this module carries a
pure-Python bcrypt; its Blowfish tables are the hexadecimal digits of pi, which
are computed here (Machin's formula) instead of being typed in. It is slow
(seconds per hash at cost 10) but gives the same hashes PHP gives.
"""

import base64
import hmac
import os
import random as _random
import re
import time as _time

_M = 0xFFFFFFFF
_STD_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_BCRYPT_B64 = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_TO_BCRYPT = str.maketrans(_STD_B64, _BCRYPT_B64)
_FROM_BCRYPT = str.maketrans(_BCRYPT_B64, _STD_B64)
_TABLES = None

RANDOM_STRING_CHARS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
SESSION_SECONDS = 2592000  # 30 days
PERMANENT_SESSION_EPOCH = 2147483647  # PHP_INT_MAX >> 32 on 64-bit PHP (PHP_INT_MAX on 32-bit)


def _pi_hex_digits(count):
    """The first `count` hexadecimal digits of pi after the point."""
    guard = 12
    unity = 1 << (4 * (count + guard))

    def arccot(x):
        total = term = unity // x
        x2 = x * x
        k = 3
        sign = -1
        while True:
            term //= x2
            t = term // k
            if t == 0:
                break
            total += sign * t
            sign = -sign
            k += 2
        return total

    pi = 4 * (4 * arccot(5) - arccot(239))
    pi >>= 4 * guard
    digits = format(pi, "x")  # '3' followed by the fraction digits
    return digits[1:1 + count]


def _tables():
    global _TABLES
    if _TABLES is None:
        hexd = _pi_hex_digits(8 * (18 + 4 * 256))
        words = [int(hexd[i * 8:(i + 1) * 8], 16) for i in range(18 + 4 * 256)]
        p = words[:18]
        s = [words[18 + 256 * k:18 + 256 * (k + 1)] for k in range(4)]
        if p[0] != 0x243F6A88 or p[17] != 0x8979FB1B or s[0][0] != 0xD1310BA6:
            raise RuntimeError("Blowfish tables are wrong")
        _TABLES = (p, s)
    return _TABLES


def _f(s, x):
    return ((((s[0][x >> 24] + s[1][(x >> 16) & 0xFF]) & _M) ^ s[2][(x >> 8) & 0xFF]) + s[3][x & 0xFF]) & _M


def _encrypt(p, s, left, right):
    for i in range(16):
        left ^= p[i]
        right ^= _f(s, left)
        left, right = right, left
    left, right = right, left
    right ^= p[16]
    left ^= p[17]
    return left, right


def _stream2word(data, pos):
    w = 0
    for _ in range(4):
        w = ((w << 8) | data[pos]) & _M
        pos = (pos + 1) % len(data)
    return w, pos


def _expand(p, s, key, salt):
    pos = 0
    for i in range(18):
        w, pos = _stream2word(key, pos)
        p[i] ^= w
    left = right = 0
    spos = 0
    for i in range(0, 18, 2):
        if salt is not None:
            w, spos = _stream2word(salt, spos)
            left ^= w
            w, spos = _stream2word(salt, spos)
            right ^= w
        left, right = _encrypt(p, s, left, right)
        p[i], p[i + 1] = left, right
    for box in s:
        for k in range(0, 256, 2):
            if salt is not None:
                w, spos = _stream2word(salt, spos)
                left ^= w
                w, spos = _stream2word(salt, spos)
                right ^= w
            left, right = _encrypt(p, s, left, right)
            box[k], box[k + 1] = left, right


def _bcrypt_raw(password, salt, cost):
    p0, s0 = _tables()
    p = list(p0)
    s = [list(b) for b in s0]
    key = (password + b"\x00")[:72]
    _expand(p, s, key, salt)
    for _ in range(1 << cost):
        _expand(p, s, key, None)
        _expand(p, s, salt, None)
    magic = b"OrpheanBeholderScryDoubt"
    ctext = [int.from_bytes(magic[i:i + 4], "big") for i in range(0, 24, 4)]
    for _ in range(64):
        for j in range(0, 6, 2):
            ctext[j], ctext[j + 1] = _encrypt(p, s, ctext[j], ctext[j + 1])
    raw = b"".join(w.to_bytes(4, "big") for w in ctext)
    return raw[:23]


def _b64_encode(data):
    return base64.b64encode(data).decode("ascii").rstrip("=").translate(_TO_BCRYPT)


def _b64_decode(text):
    std = text.translate(_FROM_BCRYPT)
    return base64.b64decode(std + "=" * (-len(std) % 4))


def password_hash(password, cost=10, salt=None):
    """PHP password_hash($password, PASSWORD_DEFAULT): '$2y$10$' + 22-char salt + 31-char hash.

    Basis: services/UsersService.php#CreateUser, #EditUser; migrations/0027.php; controllers/LoginController.php#ProcessLogin.
    """
    if salt is None:
        salt = os.urandom(16)
    pw = password.encode("utf-8") if isinstance(password, str) else bytes(password)
    return "$2y$%02d$%s%s" % (cost, _b64_encode(salt)[:22], _b64_encode(_bcrypt_raw(pw, salt, cost)))


def password_verify(password, stored_hash):
    """PHP password_verify() for bcrypt hashes ($2a$, $2b$, $2y$); other hash kinds give False here.

    Basis: controllers/LoginController.php#ProcessLogin.
    """
    m = re.match(r"^\$2[aby]\$(\d\d)\$([./A-Za-z0-9]{22})([./A-Za-z0-9]{31})$", stored_hash or "")
    if not m:
        return False
    cost = int(m.group(1))
    salt = _b64_decode(m.group(2))[:16]
    pw = password.encode("utf-8") if isinstance(password, str) else bytes(password)
    computed = _b64_encode(_bcrypt_raw(pw, salt, cost))
    return hmac.compare_digest(computed, m.group(3))


def password_needs_rehash(stored_hash, cost=10):
    """PHP password_needs_rehash($hash, PASSWORD_DEFAULT): False only for a 60-character '$2y$' hash of cost 10.

    Basis: controllers/LoginController.php#ProcessLogin.
    """
    if stored_hash is None or len(stored_hash) != 60 or not stored_hash.startswith("$2y$"):
        return True
    m = re.match(r"^\$2y\$(\d\d)\$", stored_hash)
    return not m or int(m.group(1)) != cost


def random_string(length=50, rng=_random, chars=RANDOM_STRING_CHARS):
    """RandomString(): `length` characters drawn from 0-9a-zA-Z (PHP rand(), not a secure source).

    Session keys and API keys are RandomString(50).
    Basis: helpers/extensions.php#RandomString; services/SessionService.php; services/ApiKeyService.php.
    """
    return "".join(chars[rng.randint(0, len(chars) - 1)] for _ in range(length))


def session_expires(permanent, now_ts=None):
    """expires of a new session in server local time: now + 30 days, or 2038-01-19 03:14:07 UTC for "stay logged in".

    Basis: services/SessionService.php#CreateSession.
    """
    ts = PERMANENT_SESSION_EPOCH if permanent else int((_time.time() if now_ts is None else now_ts) + SESSION_SECONDS)
    return _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(ts))


def check_login(users, username, password):
    """The login check: the user with that username (exact match) whose password hash verifies; None otherwise.

    Basis: controllers/LoginController.php#ProcessLogin.
    """
    user = next((u for u in users if u.get("username") == username), None)
    if user is not None and password_verify(password, user.get("password")):
        return user
    return None
