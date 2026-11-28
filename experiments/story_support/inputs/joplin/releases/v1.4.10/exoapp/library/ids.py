"""Identifiers used by Joplin v1.4.10 rows.

Standard library only.
"""

import re
import secrets
import uuid

_ID_RE = re.compile(r"^[a-f0-9]{32}$")


def new_id() -> str:
    """Return a new item id: 32 lowercase hexadecimal characters.

    Basis: packages/lib/uuid.ts#create (uuid v4 with the dashes removed), used by
    packages/lib/BaseModel.ts#saveQuery for every BaseItem table (notes, folders,
    tags, note_tags, resources, master_keys, revisions) when a new row has no id.
    """
    return uuid.uuid4().hex


def is_valid_user_id(value: str) -> bool:
    """Tell whether an id supplied by a validated write is acceptable.

    Basis: packages/lib/BaseModel.ts#userSideValidation - "ID must a 32-characters
    lowercase hexadecimal string" (regex ^[a-f0-9]{32}$). Only checked when the
    write gives an id.
    """
    return bool(_ID_RE.match(value or ""))


def random_hex(byte_count: int = 64) -> str:
    """Return `byte_count` random bytes as lowercase hex (2 characters per byte).

    Basis: packages/lib/BaseApplication.ts#start sets setting `api.token` to
    EncryptionService.randomHexString(64) when it is empty; randomHexString
    (packages/lib/services/EncryptionService.js#randomHexString) draws
    `byteCount` random bytes and hex-pads each to 2 characters, so the token is
    128 hexadecimal characters.
    """
    return secrets.token_bytes(byte_count).hex()
