"""Identifiers, secrets, password hashes and input formats of Grocy v4.2.0.

Standard library only. Every function names the Grocy code it reproduces.
"""

import re
import secrets
import threading
import time
from datetime import datetime

# ---------------------------------------------------------------------------
# uniqid()
# ---------------------------------------------------------------------------

_uniqid_lock = threading.Lock()
_uniqid_last = 0


def uniqid(prefix: str = "") -> str:
    """Return PHP ``uniqid($prefix)``: the prefix, then 8 hex digits of the
    Unix seconds and 5 hex digits of the microseconds (13 hex digits).

    Basis: ``app/services/StockService.php#AddProduct`` (``uniqid()`` for
    stock ids and transaction ids, ``uniqid('x')`` for one-label-per-unit
    stock ids), ``#ConsumeProduct``, ``#OpenProduct``, ``#TransferProduct``
    (correlation ids), ``#EditStockEntry``, ``app/services/ChoresService.php
    #TrackChore``. PHP waits one microsecond inside ``uniqid()`` so that two
    calls in one process differ; this function keeps the same guarantee by
    never returning the same microsecond twice.
    """
    global _uniqid_last
    with _uniqid_lock:
        now_us = int(time.time() * 1_000_000)
        if now_us <= _uniqid_last:
            now_us = _uniqid_last + 1
        _uniqid_last = now_us
    sec, usec = divmod(now_us, 1_000_000)
    return "%s%08x%05x" % (prefix, sec, usec)


# ---------------------------------------------------------------------------
# RandomString()
# ---------------------------------------------------------------------------

RANDOM_STRING_CHARS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def random_string(length: int = 50) -> str:
    """Return ``length`` characters drawn from ``0-9a-zA-Z``.

    Basis: ``app/helpers/extensions.php#RandomString`` as called by
    ``app/services/SessionService.php#GenerateSessionKey`` and
    ``app/services/ApiKeyService.php#GenerateApiKey`` (length 50). PHP uses
    ``rand()``; this uses ``secrets`` (questions file, item 12), with the
    same alphabet and length.
    """
    return "".join(secrets.choice(RANDOM_STRING_CHARS) for _ in range(length))


# ---------------------------------------------------------------------------
# Input formats
# ---------------------------------------------------------------------------

def is_iso_date(value) -> bool:
    """True when ``value`` is a valid ``YYYY-MM-DD`` date written exactly so.

    Basis: ``app/helpers/extensions.php#IsIsoDate`` (``createFromFormat('Y-m-d')``
    and the formatted value equal to the input); used for ``best_before_date``,
    ``purchased_date`` of the stock actions and ``tracked_time`` of chores.
    """
    if not isinstance(value, str):
        return False
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d") == value
    except ValueError:
        return False


def is_iso_datetime(value) -> bool:
    """True when ``value`` is a valid ``YYYY-MM-DD HH:MM:SS`` written exactly so.

    Basis: ``app/helpers/extensions.php#IsIsoDateTime``; used for
    ``tracked_time`` (chores, batteries) and ``done_time`` (tasks).
    """
    if not isinstance(value, str):
        return False
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S") == value
    except ValueError:
        return False


_FILE_NAME_RE = re.compile(r"^[^/?*;:{}\\]+\.[^/?*;:{}\\]+$")


def is_valid_file_name(name: str) -> bool:
    """True when ``name`` matches ``^[^/?*;:{}\\\\]+\\.[^/?*;:{}\\\\]+$``.

    Basis: ``app/helpers/extensions.php#IsValidFileName`` used by
    ``app/controllers/FilesApiController.php#checkFileName`` (``files.R1``).
    PHP ``preg_match`` without ``D`` lets ``$`` also match before a final
    newline; this keeps that by using ``re`` ``$`` semantics.
    """
    return bool(_FILE_NAME_RE.match(name or ""))


# ---------------------------------------------------------------------------
# bcrypt (PHP password_hash / password_verify with PASSWORD_DEFAULT)
# ---------------------------------------------------------------------------

def _pi_words(count: int):
    """First ``count`` 32-bit words of the fractional hex digits of pi.

    Blowfish's initial P-array and S-boxes are exactly these words
    (P = words 0..17, S0..S3 = the next 4 x 256). Computed with Machin's
    formula in integer arithmetic so no constant table is needed.
    """
    bits = 32 * count + 64
    one = 1 << bits

    def arctan_inv(x: int) -> int:
        total = term = one // x
        x2 = x * x
        n = 1
        sign = -1
        while term:
            term //= x2
            total += sign * (term // (2 * n + 1))
            sign = -sign
            n += 1
        return total

    pi = 16 * arctan_inv(5) - 4 * arctan_inv(239)
    frac = (pi - (3 << bits)) >> 64
    total_bits = 32 * count
    return [(frac >> (total_bits - 32 * (i + 1))) & 0xFFFFFFFF for i in range(count)]


_BF_INIT = None


def _bf_init():
    global _BF_INIT
    if _BF_INIT is None:
        words = _pi_words(18 + 4 * 256)
        p = words[:18]
        s = [words[18 + 256 * k: 18 + 256 * (k + 1)] for k in range(4)]
        _BF_INIT = (p, s)
    p, s = _BF_INIT
    return list(p), [list(box) for box in s]


def _bf_encrypt(p, s, left, right):
    s0, s1, s2, s3 = s
    for i in range(16):
        left ^= p[i]
        right ^= ((((s0[left >> 24] + s1[(left >> 16) & 0xFF]) & 0xFFFFFFFF) ^ s2[(left >> 8) & 0xFF]) + s3[left & 0xFF]) & 0xFFFFFFFF
        left, right = right, left
    left, right = right, left
    right ^= p[16]
    left ^= p[17]
    return left, right


class _Stream:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def word(self) -> int:
        w = 0
        for _ in range(4):
            w = ((w << 8) | self.data[self.pos]) & 0xFFFFFFFF
            self.pos = (self.pos + 1) % len(self.data)
        return w


def _bf_expand(p, s, key: bytes, salt: bytes = None):
    ks = _Stream(key)
    for i in range(18):
        p[i] ^= ks.word()
    ss = _Stream(salt) if salt else None
    left = right = 0
    for i in range(0, 18, 2):
        if ss:
            left ^= ss.word()
            right ^= ss.word()
        left, right = _bf_encrypt(p, s, left, right)
        p[i], p[i + 1] = left, right
    for box in s:
        for j in range(0, 256, 2):
            if ss:
                left ^= ss.word()
                right ^= ss.word()
            left, right = _bf_encrypt(p, s, left, right)
            box[j], box[j + 1] = left, right


_BCRYPT_ALPHABET = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"


def _bcrypt_b64_encode(data: bytes) -> str:
    out = []
    i = 0
    n = len(data)
    while i < n:
        c1 = data[i]
        i += 1
        out.append(_BCRYPT_ALPHABET[c1 >> 2])
        c1 = (c1 & 0x03) << 4
        if i >= n:
            out.append(_BCRYPT_ALPHABET[c1])
            break
        c2 = data[i]
        i += 1
        c1 |= c2 >> 4
        out.append(_BCRYPT_ALPHABET[c1])
        c1 = (c2 & 0x0F) << 2
        if i >= n:
            out.append(_BCRYPT_ALPHABET[c1])
            break
        c2 = data[i]
        i += 1
        c1 |= c2 >> 6
        out.append(_BCRYPT_ALPHABET[c1])
        out.append(_BCRYPT_ALPHABET[c2 & 0x3F])
    return "".join(out)


def _bcrypt_b64_decode(text: str, length: int) -> bytes:
    vals = [_BCRYPT_ALPHABET.index(ch) for ch in text]
    out = bytearray()
    i = 0
    while len(out) < length and i + 1 < len(vals):
        c1, c2 = vals[i], vals[i + 1]
        out.append(((c1 << 2) | ((c2 & 0x30) >> 4)) & 0xFF)
        if len(out) >= length or i + 2 >= len(vals):
            break
        c3 = vals[i + 2]
        out.append((((c2 & 0x0F) << 4) | ((c3 & 0x3C) >> 2)) & 0xFF)
        if len(out) >= length or i + 3 >= len(vals):
            break
        c4 = vals[i + 3]
        out.append((((c3 & 0x03) << 6) | c4) & 0xFF)
        i += 4
    return bytes(out)


def _bcrypt_raw(password: bytes, salt: bytes, cost: int) -> bytes:
    key = (password + b"\x00")[:72]
    p, s = _bf_init()
    _bf_expand(p, s, key, salt)
    for _ in range(1 << cost):
        _bf_expand(p, s, key)
        _bf_expand(p, s, salt)
    ctext = b"OrpheanBeholderScryDoubt"
    words = [int.from_bytes(ctext[i:i + 4], "big") for i in range(0, 24, 4)]
    for _ in range(64):
        for j in range(0, 6, 2):
            words[j], words[j + 1] = _bf_encrypt(p, s, words[j], words[j + 1])
    return b"".join(w.to_bytes(4, "big") for w in words)[:23]


def _bcrypt_with_salt(password: str, cost: int, salt22: str, prefix: str = "2y") -> str:
    salt = _bcrypt_b64_decode(salt22, 16)
    raw = _bcrypt_raw(password.encode("utf-8"), salt, cost)
    # The 22nd salt character carries only 2 significant bits; re-encode it as PHP prints it.
    return "$%s$%02d$%s%s" % (prefix, cost, _bcrypt_b64_encode(salt)[:22], _bcrypt_b64_encode(raw))


def password_hash(password: str, cost: int = 10) -> str:
    """Return a bcrypt hash ``$2y$<cost>$<22 salt chars><31 hash chars>``.

    Basis: PHP ``password_hash($password, PASSWORD_DEFAULT)`` (bcrypt, cost
    10, 16 random salt bytes) in ``app/services/UsersService.php#CreateUser``,
    ``#EditUser``, ``app/middleware/DefaultAuthMiddleware.php#ProcessLogin``
    (rehash) and ``app/migrations/0027.php`` (first user). Pure Python, so
    one hash at cost 10 takes seconds.
    """
    salt = secrets.token_bytes(16)
    return _bcrypt_with_salt(password, cost, _bcrypt_b64_encode(salt)[:22])


_BCRYPT_RE = re.compile(r"^\$(2[abxy])\$(\d\d)\$([./A-Za-z0-9]{22})([./A-Za-z0-9]{31})$")


def password_verify(password: str, hashed: str) -> bool:
    """True when ``password`` matches the bcrypt hash ``hashed``.

    Basis: PHP ``password_verify`` in ``app/middleware/DefaultAuthMiddleware.php
    #ProcessLogin``. Accepts the ``$2y$``, ``$2b$`` and ``$2a$`` prefixes
    (the same algorithm for these inputs); any other format is False.
    """
    m = _BCRYPT_RE.match(hashed or "")
    if not m:
        return False
    prefix, cost, salt22, _ = m.groups()
    candidate = _bcrypt_with_salt(password, int(cost), salt22, prefix)
    return secrets.compare_digest(candidate, hashed)


def password_needs_rehash(hashed: str, cost: int = 10) -> bool:
    """True when ``hashed`` is not a ``$2y$`` bcrypt hash of the given cost.

    Basis: PHP ``password_needs_rehash($hash, PASSWORD_DEFAULT)`` in
    ``app/middleware/DefaultAuthMiddleware.php#ProcessLogin``.
    """
    m = _BCRYPT_RE.match(hashed or "")
    return not (m and m.group(1) == "2y" and int(m.group(2)) == cost)
