"""Joplin v0.10.65's encryption format, in the standard library (a helper of `run_encryption_request`).

The app encrypts with SJCL (AES in CCM mode, the key made from a password by PBKDF2-HMAC-SHA256) and wraps the cipher
in its own `JED01` text: `JED01`, six hex digits for the length of the metadata, the metadata (two hex digits for the
encryption method, 32 hex characters for the master key's id), then the chunks, each six hex digits for its length and
the SJCL JSON text. A master key's own content is the SJCL JSON text of 256 random bytes written as hex, encrypted with
the master password. Only the forward AES is needed (CCM runs the cipher forward both ways).

    encrypt_sjcl(method, password, plain) -> str        the SJCL JSON text
    decrypt_sjcl(password, text) -> str                 raises DecryptError when the tag does not match
    encrypt_jed(method, key_id, key, plain) -> str      text -> JED01 text
    decrypt_jed(text, key_of) -> str                    key_of(key_id) -> the master key's plain text, or None
    decrypt_jed_bytes(text, key_of) -> bytes            the chunks of an encrypted file: base64 inside each chunk
    jed_key_id(text) -> str | None                      the master key's id in the header
    METHODS                                             method number -> SJCL parameters
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re

CHUNK = 65536
HEADER_RE = re.compile(r"^JED01([0-9a-f]{6})")

# The app's methods (EncryptionService.METHOD_SJCL = 1 is its default for the keys and the items it makes here).
METHODS: dict[int, dict] = {
    1: {"iter": 5000, "ks": 128, "ts": 64, "mode": "ccm", "cipher": "aes"},
    2: {"iter": 10000, "ks": 256, "ts": 64, "mode": "ccm", "cipher": "aes"},
}
DEFAULT_METHOD = 1


class DecryptError(Exception):
    pass


# ── AES (encryption only) ───────────────────────────────────────────────────────────────────────────────────────────
def _gmul(a: int, b: int) -> int:
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = ((a << 1) ^ 0x11B) if a & 0x80 else a << 1
        b >>= 1
    return r & 0xFF


def _make_sbox() -> list[int]:
    inv = [0] * 256
    for x in range(1, 256):
        for y in range(1, 256):
            if _gmul(x, y) == 1:
                inv[x] = y
                break
    sbox = []
    for x in range(256):
        b = inv[x]
        r = b ^ 0x63
        for k in (1, 2, 3, 4):
            r ^= ((b << k) | (b >> (8 - k))) & 0xFF
        sbox.append(r)
    return sbox


SBOX = _make_sbox()
XT = [((x << 1) ^ 0x1B) & 0xFF if x & 0x80 else x << 1 for x in range(256)]


def _expand_key(key: bytes) -> list[list[int]]:
    nk = len(key) // 4
    if len(key) not in (16, 24, 32):
        raise ValueError("AES key of 16, 24 or 32 bytes")
    rounds = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (rounds + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = [SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = XT[rcon]
        elif nk > 6 and i % nk == 4:
            t = [SBOX[b] for b in t]
        w.append([a ^ b for a, b in zip(w[i - nk], t)])
    return [sum((w[4 * r + c] for c in range(4)), []) for r in range(rounds + 1)]


class AES:
    def __init__(self, key: bytes):
        self.rk = _expand_key(key)

    def encrypt_block(self, block: bytes) -> bytes:
        rk, s = self.rk, [b ^ k for b, k in zip(block, self.rk[0])]
        for r in range(1, len(rk)):
            s = [SBOX[b] for b in s]
            # shift rows (state is column-major: index = 4 * column + row)
            s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3], s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
            if r < len(rk) - 1:
                out = []
                for c in range(0, 16, 4):
                    a0, a1, a2, a3 = s[c:c + 4]
                    t = a0 ^ a1 ^ a2 ^ a3
                    out += [a0 ^ t ^ XT[a0 ^ a1], a1 ^ t ^ XT[a1 ^ a2], a2 ^ t ^ XT[a2 ^ a3], a3 ^ t ^ XT[a3 ^ a0]]
                s = out
            s = [b ^ k for b, k in zip(s, rk[r])]
        return bytes(s)


# ── CCM (RFC 3610) ──────────────────────────────────────────────────────────────────────────────────────────────────
def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _ccm_tag_and_stream(aes: AES, nonce: bytes, adata: bytes, text: bytes, tlen: int, decrypting: bool, tag_in: bytes):
    L = 15 - len(nonce)
    flags = (64 if adata else 0) | (((tlen - 2) // 2) << 3) | (L - 1)

    def ctr(i: int) -> bytes:
        return aes.encrypt_block(bytes([L - 1]) + nonce + i.to_bytes(L, "big"))

    # the stream first: a decrypting call needs the plain text for the tag
    out = bytearray()
    for i in range(0, len(text), 16):
        out += _xor(text[i:i + 16], ctr(i // 16 + 1))
    plain = bytes(out) if decrypting else text
    mac_in = bytes([flags]) + nonce + len(plain).to_bytes(L, "big")
    if adata:
        if len(adata) < 0xFF00:
            head = len(adata).to_bytes(2, "big")
        else:
            head = b"\xff\xfe" + len(adata).to_bytes(4, "big")
        a = head + adata
        mac_in += a + b"\0" * (-len(a) % 16)
    mac_in += plain + b"\0" * (-len(plain) % 16)
    x = bytes(16)
    for i in range(0, len(mac_in), 16):
        x = aes.encrypt_block(_xor(x, mac_in[i:i + 16]))
    tag = _xor(x[:tlen], ctr(0)[:tlen])
    return bytes(out), tag


def ccm_encrypt(key: bytes, nonce: bytes, adata: bytes, plain: bytes, tlen: int) -> bytes:
    ct, tag = _ccm_tag_and_stream(AES(key), nonce, adata, plain, tlen, False, b"")
    return ct + tag


def ccm_decrypt(key: bytes, nonce: bytes, adata: bytes, data: bytes, tlen: int) -> bytes:
    ct, tag_in = data[:-tlen], data[-tlen:]
    plain, tag = _ccm_tag_and_stream(AES(key), nonce, adata, ct, tlen, True, tag_in)
    if tag != tag_in:
        raise DecryptError("the tag does not match: wrong password or damaged text")
    return plain


def _sjcl_nonce(iv: bytes, length: int) -> bytes:
    """SJCL's CCM: L is 2 bytes, more when the text is longer; the iv is cut to 15 - L bytes."""
    L = 2
    while L < 4 and length >> (8 * L):
        L += 1
    return iv[:15 - L]


# ── SJCL's JSON text ────────────────────────────────────────────────────────────────────────────────────────────────
def encrypt_sjcl(method: int, password: str, plain: str) -> str:
    p = METHODS[method]
    salt, iv = os.urandom(8), os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, p["iter"], p["ks"] // 8)
    data = plain.encode()
    ct = ccm_encrypt(key, _sjcl_nonce(iv, len(data)), b"", data, p["ts"] // 8)
    return json.dumps({"iv": base64.b64encode(iv).decode(), "v": 1, "iter": p["iter"], "ks": p["ks"], "ts": p["ts"],
                       "mode": "ccm", "adata": "", "cipher": "aes", "salt": base64.b64encode(salt).decode(),
                       "ct": base64.b64encode(ct).decode()}, separators=(",", ":"))


def _b64(s: str) -> bytes:
    return base64.b64decode(s + "=" * (-len(s) % 4))


def decrypt_sjcl(password: str, text: str) -> str:
    try:
        j = json.loads(text)
        iv, salt, ct = _b64(j["iv"]), _b64(j["salt"]), _b64(j["ct"])
        tlen = int(j.get("ts", 64)) // 8
        key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(j["iter"]), int(j["ks"]) // 8)
        adata = _b64(j["adata"]) if j.get("adata") else b""
    except (ValueError, KeyError, TypeError) as e:
        raise DecryptError(f"not an SJCL text: {e}") from None
    if j.get("mode", "ccm") != "ccm" or j.get("cipher", "aes") != "aes":
        raise DecryptError("an SJCL mode this app does not use")
    plain = ccm_decrypt(key, _sjcl_nonce(iv, len(ct) - tlen), adata, ct, tlen)
    return plain.decode()


# ── JED01 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _hex6(n: int) -> str:
    return format(n, "06x")


def encrypt_jed(method: int, key_id: str, key: str, plain: str) -> str:
    meta = format(method, "02x") + key_id
    out = ["JED01", _hex6(len(meta)), meta]
    for i in range(0, max(len(plain), 1), CHUNK):
        c = encrypt_sjcl(method, key, plain[i:i + CHUNK])
        out += [_hex6(len(c)), c]
    return "".join(out)


def _parse_jed(text: str):
    m = HEADER_RE.match(text or "")
    if not m:
        raise DecryptError("not an encrypted text")
    n = int(m.group(1), 16)
    meta = text[11:11 + n]
    if len(meta) != n or n < 34:
        raise DecryptError("damaged header")
    pos, chunks = 11 + n, []
    while pos < len(text):
        size = int(text[pos:pos + 6], 16)
        chunks.append(text[pos + 6:pos + 6 + size])
        pos += 6 + size
    return int(meta[:2], 16), meta[2:34], chunks


def jed_key_id(text: str) -> str | None:
    try:
        return _parse_jed(text)[1]
    except (DecryptError, ValueError):
        return None


def _chunks(text: str, key_of) -> list[str]:
    _method, key_id, chunks = _parse_jed(text)
    key = key_of(key_id)
    if key is None:
        raise DecryptError(f"master key {key_id} is missing")
    return [decrypt_sjcl(key, c) for c in chunks]


def decrypt_jed(text: str, key_of) -> str:
    return "".join(_chunks(text, key_of))


def decrypt_jed_bytes(text: str, key_of) -> bytes:
    return b"".join(base64.b64decode(c) for c in _chunks(text, key_of))
