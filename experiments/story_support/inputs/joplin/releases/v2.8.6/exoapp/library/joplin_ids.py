"""Identifiers Joplin v2.8.6 creates and checks.

Standard library only. Values are in their stored form (text ids).
"""

import re
import secrets
import uuid

_ITEM_ID_RE = re.compile(r'^[a-f0-9]{32}$')


def new_item_id() -> str:
    """Return a new item id: a random uuid v4 written as 32 lowercase hex characters.

    Basis: packages/lib/uuid.ts#create (``createUuidV4().replace(/-/g, '')``),
    used by packages/lib/BaseModel.ts#saveQuery for every BaseItem (notes,
    folders, tags, note_tags, resources, revisions) and by
    packages/lib/services/SettingUtils.ts for the ``clientId`` setting.
    """
    return uuid.uuid4().hex


def is_valid_item_id(value: str) -> bool:
    """True when ``value`` is 32 lowercase hexadecimal characters.

    Basis: packages/lib/BaseModel.ts#userSideValidation, which refuses a user
    write whose ``id`` does not match ``/^[a-f0-9]{32}$/`` ("ID must a
    32-characters lowercase hexadecimal string"). The check only applies when
    the write gives an id.
    """
    return isinstance(value, str) and bool(_ITEM_ID_RE.match(value))


def new_api_token() -> str:
    """Return a new Web Clipper API token: 64 random bytes as 128 lowercase hex characters.

    Basis: packages/lib/services/e2ee/EncryptionService.ts#generateApiToken
    (``randomHexString(64)``, each byte hex-padded to 2 chars), called from
    packages/lib/BaseApplication.ts#start when the ``api.token`` setting is empty.
    """
    return secrets.token_bytes(64).hex()
