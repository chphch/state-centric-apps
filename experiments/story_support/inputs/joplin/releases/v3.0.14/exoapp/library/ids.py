"""Item ids and the fixed ids of Joplin v3.0.14.

Values are in their stored form: ids are 32-character lowercase hexadecimal
text, the same as the ``id`` columns of joplin.notes, joplin.folders,
joplin.tags, joplin.note_tags, joplin.resources and joplin.revisions.
"""

import re
import uuid

TRASH_FOLDER_ID = 'de1e7ede1e7ede1e7ede1e7ede1e7ede'
CONFLICT_FOLDER_ID = 'c04f1c7c04f1c7c04f1c7c04f1c7c04f'
ALL_NOTES_FILTER_ID = 'c3176726992c11e9ac940492261af972'

_ITEM_ID_RE = re.compile(r'^[a-f0-9]{32}$')


def new_item_id() -> str:
    """Return a new item id: a random UUID v4 with its dashes removed.

    Basis: packages/lib/uuid.ts#create (``uuidv4().replace(/-/g, '')``), used by
    packages/lib/BaseModel.ts#saveQuery for every new item when no id is given.
    """
    return uuid.uuid4().hex


def is_valid_item_id(value: str) -> bool:
    """True when ``value`` is a 32-character lowercase hexadecimal id.

    Basis: packages/lib/BaseModel.ts#userSideValidation, which refuses
    ``Validation error: ID must a 32-characters lowercase hexadecimal string``.
    """
    return isinstance(value, str) and bool(_ITEM_ID_RE.match(value))


def trash_folder_id() -> str:
    """Id of the virtual Trash folder (never a row of joplin.folders).

    Basis: packages/lib/services/trash/getTrashFolderId.ts.
    """
    return TRASH_FOLDER_ID


def conflict_folder_id() -> str:
    """Id of the virtual Conflicts folder (never a row of joplin.folders).

    Basis: packages/lib/models/utils/getConflictFolderId.ts.
    """
    return CONFLICT_FOLDER_ID
