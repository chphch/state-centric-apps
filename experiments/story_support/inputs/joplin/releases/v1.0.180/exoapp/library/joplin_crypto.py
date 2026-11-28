"""End-to-end encryption of Joplin v1.0.180, compatible with the SJCL
(Stanford JavaScript Crypto Library) JSON format the app writes.

- ``sjcl_encrypt``/``sjcl_decrypt``: one SJCL JSON ciphertext
  (``{"iv":…,"v":1,"iter":…,"ks":…,"ts":64,"mode":…,"adata":"","cipher":"aes","salt":…,"ct":…}``)
  with a key derived by PBKDF2-HMAC-SHA256 from the password string, AES in
  CCM or OCB2 mode, 64-bit tag.
- ``encrypt_string``/``decrypt_string``: the app's ``JED01`` framing
  (header with method and master key id, then 5000-character chunks each
  encrypted separately and prefixed by its 6-hex-digit length).
- master keys: 256 random bytes as hex, checked by SHA-256.

AES, CCM and OCB2 are implemented here because the Python standard library has
no block cipher. Standard library only.

Basis: ReactNativeClient/lib/services/EncryptionService.js; the sjcl library
(sjcl.json, sjcl.mode.ccm, sjcl.mode.ocb2, sjcl.misc.pbkdf2) bundled by the app.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets

__all__ = [
    "METHOD_SJCL", "METHOD_SJCL_2", "METHOD_SJCL_3", "METHOD_SJCL_4", "CHUNK_SIZE",
    "sjcl_encrypt", "sjcl_decrypt", "generate_master_key", "decrypt_master_key",
    "check_master_key_password", "encode_header", "decode_header", "encrypt_string",
    "decrypt_string", "encrypt_file", "decrypt_file", "serialize_for_sync", "decrypt_item",
    "item_is_encrypted", "is_valid_header_identifier", "MasterKeyNotLoadedError",
]

METHOD_SJCL = 1    # AES-128-OCB2, 1000 iterations (default for items in this release)
METHOD_SJCL_2 = 2  # AES-256-OCB2, 10000 iterations (default for master keys)
METHOD_SJCL_3 = 3  # AES-128-CCM, 1000 iterations
METHOD_SJCL_4 = 4  # AES-256-CCM, 10000 iterations

_METHOD_PARAMS = {
    METHOD_SJCL: dict(iter=1000, ks=128, ts=64, mode="ocb2"),
    METHOD_SJCL_2: dict(iter=10000, ks=256, ts=64, mode="ocb2"),
    METHOD_SJCL_3: dict(iter=1000, ks=128, ts=64, mode="ccm"),
    METHOD_SJCL_4: dict(iter=10000, ks=256, ts=64, mode="ccm"),
}

CHUNK_SIZE = 5000  # EncryptionService.js#constructor (chunkSize_)


class MasterKeyNotLoadedError(Exception):
    """The master key named by a ciphertext header is not loaded (code masterKeyNotLoaded)."""

    def __init__(self, master_key_id):
        super().__init__("Master key is not loaded: %s" % master_key_id)
        self.master_key_id = master_key_id


# ---------------------------------------------------------------------------
# AES block cipher (FIPS-197)
# ---------------------------------------------------------------------------

def _xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11B
    return a & 0xFF


def _gmul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r


def _build_sbox():
    sbox = [0] * 256
    # multiplicative inverse in GF(2^8), then the affine transform
    inv = [0] * 256
    for a in range(1, 256):
        for b in range(1, 256):
            if _gmul(a, b) == 1:
                inv[a] = b
                break
    for a in range(256):
        x = inv[a]
        s = x
        for _ in range(4):
            x = ((x << 1) | (x >> 7)) & 0xFF
            s ^= x
        sbox[a] = s ^ 0x63
    inv_sbox = [0] * 256
    for i, v in enumerate(sbox):
        inv_sbox[v] = i
    return sbox, inv_sbox


_SBOX, _INV_SBOX = _build_sbox()
_M2 = [_gmul(i, 2) for i in range(256)]
_M3 = [_gmul(i, 3) for i in range(256)]
_M9 = [_gmul(i, 9) for i in range(256)]
_M11 = [_gmul(i, 11) for i in range(256)]
_M13 = [_gmul(i, 13) for i in range(256)]
_M14 = [_gmul(i, 14) for i in range(256)]


class _AES:
    def __init__(self, key: bytes):
        if len(key) not in (16, 24, 32):
            raise ValueError("invalid aes key size")
        nk = len(key) // 4
        self.nr = nk + 6
        words = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
        rcon = 1
        for i in range(nk, 4 * (self.nr + 1)):
            t = list(words[i - 1])
            if i % nk == 0:
                t = t[1:] + t[:1]
                t = [_SBOX[b] for b in t]
                t[0] ^= rcon
                rcon = _xtime(rcon)
            elif nk > 6 and i % nk == 4:
                t = [_SBOX[b] for b in t]
            words.append([words[i - nk][j] ^ t[j] for j in range(4)])
        self.round_keys = []
        for r in range(self.nr + 1):
            rk = []
            for c in range(4):
                rk.extend(words[4 * r + c])
            self.round_keys.append(rk)

    def encrypt_block(self, block: bytes) -> bytes:
        s = [b ^ k for b, k in zip(block, self.round_keys[0])]
        for r in range(1, self.nr + 1):
            s = [_SBOX[b] for b in s]
            # ShiftRows (state is column-major: s[row + 4*col])
            s = [s[(i + 4 * (i % 4)) % 16] for i in range(16)]
            if r != self.nr:
                t = []
                for c in range(4):
                    a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                    t.extend([
                        _M2[a0] ^ _M3[a1] ^ a2 ^ a3,
                        a0 ^ _M2[a1] ^ _M3[a2] ^ a3,
                        a0 ^ a1 ^ _M2[a2] ^ _M3[a3],
                        _M3[a0] ^ a1 ^ a2 ^ _M2[a3],
                    ])
                s = t
            s = [b ^ k for b, k in zip(s, self.round_keys[r])]
        return bytes(s)

    def decrypt_block(self, block: bytes) -> bytes:
        s = [b ^ k for b, k in zip(block, self.round_keys[self.nr])]
        for r in range(self.nr - 1, -1, -1):
            # InvShiftRows
            s = [s[(i - 4 * (i % 4)) % 16] for i in range(16)]
            s = [_INV_SBOX[b] for b in s]
            s = [b ^ k for b, k in zip(s, self.round_keys[r])]
            if r != 0:
                t = []
                for c in range(4):
                    a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                    t.extend([
                        _M14[a0] ^ _M11[a1] ^ _M13[a2] ^ _M9[a3],
                        _M9[a0] ^ _M14[a1] ^ _M11[a2] ^ _M13[a3],
                        _M13[a0] ^ _M9[a1] ^ _M14[a2] ^ _M11[a3],
                        _M11[a0] ^ _M13[a1] ^ _M9[a2] ^ _M14[a3],
                    ])
                s = t
        return bytes(s)


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


# ---------------------------------------------------------------------------
# Modes (as sjcl.mode.ccm and sjcl.mode.ocb2, without associated data)
# ---------------------------------------------------------------------------

def _ccm_l(msg_len: int, iv_len: int) -> int:
    L = 2
    while L < 4 and (msg_len >> (8 * L)):
        L += 1
    if L < 15 - iv_len:
        L = 15 - iv_len
    return L


def _ccm_tag(aes: _AES, plaintext: bytes, nonce: bytes, tlen: int, L: int) -> bytes:
    flags = ((tlen - 2) << 2) | (L - 1)
    b0 = bytes([flags]) + nonce + len(plaintext).to_bytes(L, "big")
    mac = aes.encrypt_block(b0)
    for i in range(0, len(plaintext), 16):
        blk = plaintext[i:i + 16].ljust(16, b"\0")
        mac = aes.encrypt_block(_xor(mac, blk))
    return mac[:tlen]


def _ccm_ctr(aes: _AES, data: bytes, nonce: bytes, tag: bytes, tlen: int, L: int):
    def ctr_block(i):
        return bytes([L - 1]) + nonce + i.to_bytes(L, "big")
    s0 = aes.encrypt_block(ctr_block(0))
    enc_tag = _xor(tag, s0[:tlen])
    out = bytearray()
    for n, i in enumerate(range(0, len(data), 16), start=1):
        ks = aes.encrypt_block(ctr_block(n))
        out.extend(_xor(data[i:i + 16], ks))
    return bytes(out), enc_tag


def _ccm_encrypt(aes: _AES, plaintext: bytes, iv: bytes, tbits: int) -> bytes:
    tlen = tbits // 8
    L = _ccm_l(len(plaintext), len(iv))
    nonce = iv[:15 - L]
    tag = _ccm_tag(aes, plaintext, nonce, tlen, L)
    ct, enc_tag = _ccm_ctr(aes, plaintext, nonce, tag, tlen, L)
    return ct + enc_tag


def _ccm_decrypt(aes: _AES, ciphertext: bytes, iv: bytes, tbits: int) -> bytes:
    tlen = tbits // 8
    data, enc_tag = ciphertext[:-tlen], ciphertext[-tlen:]
    L = _ccm_l(len(data), len(iv))
    nonce = iv[:15 - L]
    pt, tag = _ccm_ctr(aes, data, nonce, enc_tag, tlen, L)
    expected = _ccm_tag(aes, pt, nonce, tlen, L)
    if not hmac.compare_digest(expected, tag):
        raise ValueError("ccm: tag doesn't match")
    return pt


def _times2(x: bytes) -> bytes:
    n = int.from_bytes(x, "big")
    carry = n >> 127
    n = (n << 1) & ((1 << 128) - 1)
    if carry:
        n ^= 0x87
    return n.to_bytes(16, "big")


def _ocb2_encrypt(aes: _AES, plaintext: bytes, iv: bytes, tbits: int) -> bytes:
    if len(iv) != 16:
        raise ValueError("ocb iv must be 128 bits")
    checksum = bytes(16)
    delta = _times2(aes.encrypt_block(iv))
    out = bytearray()
    i = 0
    while i + 16 < len(plaintext):
        bi = plaintext[i:i + 16]
        checksum = _xor(checksum, bi)
        out.extend(_xor(delta, aes.encrypt_block(_xor(delta, bi))))
        delta = _times2(delta)
        i += 16
    bi = plaintext[i:]
    bl = len(bi) * 8
    pad = aes.encrypt_block(_xor(delta, bl.to_bytes(16, "big")))
    c_last = _xor(bi, pad[:len(bi)])
    checksum = _xor(checksum, _xor(c_last.ljust(16, b"\0"), pad))
    checksum = aes.encrypt_block(_xor(checksum, _xor(delta, _times2(delta))))
    return bytes(out) + c_last + checksum[:tbits // 8]


def _ocb2_decrypt(aes: _AES, ciphertext: bytes, iv: bytes, tbits: int) -> bytes:
    if len(iv) != 16:
        raise ValueError("ocb iv must be 128 bits")
    tlen = tbits // 8
    body, tag = ciphertext[:-tlen], ciphertext[-tlen:]
    checksum = bytes(16)
    delta = _times2(aes.encrypt_block(iv))
    out = bytearray()
    i = 0
    while i + 16 < len(body):
        bi = _xor(delta, aes.decrypt_block(_xor(delta, body[i:i + 16])))
        checksum = _xor(checksum, bi)
        out.extend(bi)
        delta = _times2(delta)
        i += 16
    c_last = body[i:]
    bl = len(c_last) * 8
    pad = aes.encrypt_block(_xor(delta, bl.to_bytes(16, "big")))
    bi = _xor(pad, c_last.ljust(16, b"\0"))
    checksum = _xor(checksum, bi)
    checksum = aes.encrypt_block(_xor(checksum, _xor(delta, _times2(delta))))
    if not hmac.compare_digest(checksum[:tlen], tag):
        raise ValueError("ocb: tag doesn't match")
    return bytes(out) + bi[:len(c_last)]


# ---------------------------------------------------------------------------
# SJCL JSON
# ---------------------------------------------------------------------------

_PBKDF2_CACHE: dict = {}


def _derive(password: str, salt: bytes, iterations: int, ks_bits: int) -> bytes:
    key = (password, salt, iterations)
    if key not in _PBKDF2_CACHE:
        _PBKDF2_CACHE[key] = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, 32)
    return _PBKDF2_CACHE[key][:ks_bits // 8]


_SALT_BY_PASSWORD: dict = {}


def sjcl_encrypt(method: int, key: str, plain_text: str) -> str:
    """SJCL JSON ciphertext of ``plain_text`` (UTF-8) with password ``key``,
    using the parameters of the encryption method (1–4). As sjcl's
    cachedPbkdf2, one random 8-byte salt is reused per password and iteration
    count; the IV is 16 random bytes.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#encrypt;
    sjcl.json.encrypt / sjcl.json._encrypt / sjcl.misc.cachedPbkdf2.
    """
    if not method:
        raise ValueError("Encryption method is required")
    if not key:
        raise ValueError("Encryption key is required")
    if method not in _METHOD_PARAMS:
        raise ValueError("Unknown encryption method: %s" % method)
    p = _METHOD_PARAMS[method]
    salt = _SALT_BY_PASSWORD.setdefault((key, p["iter"]), secrets.token_bytes(8))
    iv = secrets.token_bytes(16)
    aes = _AES(_derive(key, salt, p["iter"], p["ks"]))
    data = plain_text.encode("utf-8")
    if p["mode"] == "ccm":
        ct = _ccm_encrypt(aes, data, iv, p["ts"])
    else:
        ct = _ocb2_encrypt(aes, data, iv, p["ts"])
    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return ('{"iv":"%s","v":1,"iter":%d,"ks":%d,"ts":%d,"mode":"%s","adata":"","cipher":"aes","salt":"%s","ct":"%s"}'
            % (b64(iv), p["iter"], p["ks"], p["ts"], p["mode"], b64(salt), b64(ct)))


def sjcl_decrypt(method: int, key: str, cipher_json: str) -> str:
    """Plain text of an SJCL JSON ciphertext; the parameters (mode, key
    size, iterations, salt, IV, tag size) come from the JSON. Raises
    ValueError on a wrong key (tag mismatch) or invalid parameters.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#decrypt; sjcl.json.decrypt.
    """
    if not method:
        raise ValueError("Encryption method is required")
    if not key:
        raise ValueError("Encryption key is required")
    if method not in _METHOD_PARAMS:
        raise ValueError("Unknown decryption method: %s" % method)
    p = {"v": 1, "iter": 10000, "ks": 128, "ts": 64, "mode": "ccm", "adata": "", "cipher": "aes"}
    p.update(json.loads(cipher_json))
    iv = base64.b64decode(p["iv"])
    salt = base64.b64decode(p.get("salt", ""))
    if (p["mode"] not in ("ccm", "ocb2") or p["cipher"] != "aes" or p["iter"] <= 100
            or p["ts"] not in (64, 96, 128) or p["ks"] not in (128, 192, 256) or not (8 <= len(iv) <= 16)):
        raise ValueError("json decrypt: invalid parameters")
    if p.get("adata"):
        raise ValueError("associated data is not used by the app")
    aes = _AES(_derive(key, salt, p["iter"], p["ks"]))
    ct = base64.b64decode(p["ct"])
    if p["mode"] == "ccm":
        data = _ccm_decrypt(aes, ct, iv, p["ts"])
    else:
        data = _ocb2_decrypt(aes, ct, iv, p["ts"])
    return data.decode("utf-8")


# ---------------------------------------------------------------------------
# Master keys
# ---------------------------------------------------------------------------

def generate_master_key(password: str, app_id: str, now: int, method: int = METHOD_SJCL_2) -> dict:
    """A new joplin.master_keys row (without id): 256 random bytes as 512 hex
    characters, its SHA-256 hex as checksum, encrypted with the password.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#generateMasterKey;
    EncryptionService.js#generateMasterKeyContent_.
    """
    hexa = secrets.token_bytes(256).hex()
    return {
        "checksum": hashlib.sha256(hexa.encode("utf-8")).hexdigest(),
        "encryption_method": method,
        "content": sjcl_encrypt(method, password, hexa),
        "created_time": now,
        "updated_time": now,
        "source_application": app_id,
    }


def decrypt_master_key(master_key: dict, password: str) -> str:
    """Plaintext (hex) of a master key; raises ValueError when the password is
    wrong or the checksum fails.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#decryptMasterKey_.
    """
    plain = sjcl_decrypt(master_key["encryption_method"], password, master_key["content"])
    if hashlib.sha256(plain.encode("utf-8")).hexdigest() != master_key["checksum"]:
        raise ValueError("Could not decrypt master key (checksum failed)")
    return plain


def check_master_key_password(master_key: dict, password: str) -> bool:
    """Whether the password opens the master key.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#checkMasterKeyPassword.
    """
    try:
        decrypt_master_key(master_key, password)
    except Exception:
        return False
    return True


# ---------------------------------------------------------------------------
# JED01 framing
# ---------------------------------------------------------------------------

def is_valid_header_identifier(identifier: str, ignore_too_long_length: bool = False) -> bool:
    """True for ``JED`` followed by two digits.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#isValidHeaderIdentifier.
    """
    import re
    if not identifier:
        return False
    if not ignore_too_long_length and len(identifier) != 5:
        return False
    return re.search(r"JED\d\d", identifier) is not None


def encode_header(method: int, master_key_id: str) -> str:
    """``JED01`` + 6-hex-digit metadata length + 2-hex-digit method + master key id.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#encodeHeader_.
    """
    if len(master_key_id) != 32:
        raise ValueError("Invalid master key ID size: %s" % master_key_id)
    md = "%02x" % method + master_key_id
    return "JED01" + "%06x" % len(md) + md


def decode_header(cipher_text: str) -> dict:
    """``{"encryptionMethod": int, "masterKeyId": str, "length": header length}``.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#decodeHeaderSource_;
    EncryptionService.js#decodeHeaderBytes_.
    """
    identifier = cipher_text[:5]
    if not is_valid_header_identifier(identifier):
        raise ValueError("Invalid encryption identifier. Data is not actually encrypted? ID was: %s" % identifier)
    size_hex = cipher_text[5:11]
    try:
        size = int(size_hex, 16)
    except ValueError:
        size = 0
    if not size:
        raise ValueError("Invalid header metadata size: %s" % size_hex)
    if identifier[:3] != "JED" or int(identifier[3:5], 16) != 1:
        raise ValueError("Unknown header version: %s" % identifier)
    md = cipher_text[11:11 + size]
    return {"encryptionMethod": int(md[0:2], 16), "masterKeyId": md[2:34], "length": 11 + size}


def encrypt_string(plain_text: str, master_key_id: str, master_key_plaintext: str, method: int = METHOD_SJCL) -> str:
    """Encrypt a string with a loaded master key: header, then each
    5000-character chunk as an SJCL JSON prefixed by its length in 6 hex digits.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#encryptString; EncryptionService.js#encryptAbstract_.
    """
    out = [encode_header(method, master_key_id)]
    for i in range(0, len(plain_text), CHUNK_SIZE):
        enc = sjcl_encrypt(method, master_key_plaintext, plain_text[i:i + CHUNK_SIZE])
        out.append("%06x" % len(enc) + enc)
    return "".join(out)


def _blocks(cipher_text: str, start: int):
    pos = start
    while pos < len(cipher_text):
        length_hex = cipher_text[pos:pos + 6]
        if not length_hex:
            break
        if len(length_hex) != 6:
            raise ValueError("Invalid block size: %s" % length_hex)
        length = int(length_hex, 16)
        pos += 6
        if not length:
            continue
        yield cipher_text[pos:pos + length]
        pos += length


def decrypt_string(cipher_text: str, loaded_master_keys: dict) -> str:
    """Decrypt a ``JED01`` string with the loaded master key it names
    (``loaded_master_keys``: id → plaintext); raises MasterKeyNotLoadedError
    when that key is not loaded.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#decryptString; EncryptionService.js#decryptAbstract_.
    """
    header = decode_header(cipher_text)
    mk = loaded_master_keys.get(header["masterKeyId"])
    if not mk:
        raise MasterKeyNotLoadedError(header["masterKeyId"])
    return "".join(sjcl_decrypt(header["encryptionMethod"], mk, block) for block in _blocks(cipher_text, header["length"]))


def encrypt_file(src_path: str, dest_path: str, master_key_id: str, master_key_plaintext: str, method: int = METHOD_SJCL) -> None:
    """Encrypt a file: each 5000-byte piece is base64-encoded and encrypted
    as a chunk of the JED01 format; the result is ASCII text.

    Basis: ReactNativeClient/lib/services/EncryptionService.js#encryptFile;
    ReactNativeClient/lib/fs-driver-node.js#readFileChunk.
    """
    if os.path.exists(dest_path):
        os.remove(dest_path)
    try:
        with open(src_path, "rb") as src, open(dest_path, "w", encoding="ascii", newline="") as dst:
            dst.write(encode_header(method, master_key_id))
            while True:
                piece = src.read(CHUNK_SIZE)
                if not piece:
                    break
                enc = sjcl_encrypt(method, master_key_plaintext, base64.b64encode(piece).decode("ascii"))
                dst.write("%06x" % len(enc) + enc)
    except Exception:
        if os.path.exists(dest_path):
            os.remove(dest_path)
        raise


def decrypt_file(src_path: str, dest_path: str, loaded_master_keys: dict) -> None:
    """Decrypt a file written by encrypt_file (each chunk's plaintext is
    base64 of the original bytes).

    Basis: ReactNativeClient/lib/services/EncryptionService.js#decryptFile.
    """
    with open(src_path, "r", encoding="ascii", newline="") as f:
        text = f.read()
    if os.path.exists(dest_path):
        os.remove(dest_path)
    try:
        header = decode_header(text)
        mk = loaded_master_keys.get(header["masterKeyId"])
        if not mk:
            raise MasterKeyNotLoadedError(header["masterKeyId"])
        with open(dest_path, "wb") as dst:
            for block in _blocks(text, header["length"]):
                dst.write(base64.b64decode(sjcl_decrypt(header["encryptionMethod"], mk, block)))
    except Exception:
        if os.path.exists(dest_path):
            os.remove(dest_path)
        raise


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------

_KEEP_KEYS = ["id", "note_id", "tag_id", "parent_id", "updated_time", "type_"]


def serialize_for_sync(item: dict, encryption_enabled: bool, active_master_key_id, loaded_master_keys: dict) -> str:
    """Text uploaded to the sync target for an item: its serialized form, or,
    when encryption is enabled, the item is not a master key and not shared,
    a reduced item (id, note_id, tag_id, parent_id, updated_time, type_)
    with encryption_applied 1 and encryption_cipher_text = the encrypted
    serialized form, serialized with every column of its table (the others
    empty).

    Basis: ReactNativeClient/lib/models/BaseItem.js#serializeForSync.
    """
    from joplin_items import ITEM_FIELDS, serialize_item, TYPE_MASTER_KEY
    serialized = serialize_item(item)
    if not encryption_enabled or item.get("type_") == TYPE_MASTER_KEY or item.get("is_shared"):
        if item.get("encryption_applied"):
            raise ValueError("Item is encrypted but encryption is currently disabled")
        return serialized
    if item.get("encryption_applied"):
        raise ValueError("Trying to encrypt item that is already encrypted")
    if not active_master_key_id:
        raise ValueError("No master key is defined as active.")
    mk = loaded_master_keys.get(active_master_key_id)
    if not mk:
        raise MasterKeyNotLoadedError(active_master_key_id)
    cipher = encrypt_string(serialized, active_master_key_id, mk)
    reduced = {k: item[k] for k in _KEEP_KEYS if k in item}
    reduced["encryption_applied"] = 1
    reduced["encryption_cipher_text"] = cipher
    # ItemClass.serialize(reducedItem) lists every column of the table; the
    # columns not kept are written with an empty value.
    keys = [n for n, _ in ITEM_FIELDS[item["type_"]]] + ["type_"]
    return serialize_item(reduced, keys)


def decrypt_item(item: dict, loaded_master_keys: dict) -> dict:
    """The decrypted row of an encrypted item, keeping its updated_time and
    clearing encryption_cipher_text / encryption_applied (to be saved without
    changing timestamps, change source 2).

    Basis: ReactNativeClient/lib/models/BaseItem.js#decrypt.
    """
    from joplin_items import unserialize_item
    if not item.get("encryption_cipher_text"):
        raise ValueError("Item is not encrypted: %s" % item.get("id"))
    plain = unserialize_item(decrypt_string(item["encryption_cipher_text"], loaded_master_keys))
    plain["updated_time"] = item.get("updated_time")
    plain["encryption_cipher_text"] = ""
    plain["encryption_applied"] = 0
    return plain


def item_is_encrypted(item: dict) -> bool:
    """Whether an item is encrypted: encryption_applied and a JED cipher text
    (master keys never are).

    Basis: ReactNativeClient/lib/services/EncryptionService.js#itemIsEncrypted.
    """
    if item.get("type_") == 9:
        return False
    return bool(item.get("encryption_applied")) and is_valid_header_identifier(item.get("encryption_cipher_text") or "", True)
