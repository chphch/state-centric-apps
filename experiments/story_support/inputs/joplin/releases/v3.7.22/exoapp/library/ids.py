"""Item ids of Joplin v3.7.22.

Every synced item (note, notebook, tag, note-tag link, attachment, revision)
and every chat conversation/message gets a 32-character id. The functions here
make and check ids in their stored form (plain text, no dashes).
"""

import re
import uuid

TRASH_FOLDER_ID = "de1e7ede1e7ede1e7ede1e7ede1e7ede"
"""Id of the virtual Trash notebook. It is never a row in `folders`.

Basis: lib/services/trash/getTrashFolderId.ts
"""

CONFLICT_FOLDER_ID = "c04f1c7c04f1c7c04f1c7c04f1c7c04f"
"""Id of the virtual Conflicts notebook. It is never a row in `folders`.

Basis: lib/models/utils/getConflictFolderId.ts
"""

ALL_NOTES_FILTER_ID = "c3176726992c11e9ac940492261af972"
"""Id of the "All notes" smart filter used as a notes parent in the UI.

Basis: lib/reserved-ids.ts (ALL_NOTES_FILTER_ID)
"""

_SAVE_ID_RE = re.compile(r"^[a-f0-9]{32}$")
_ITEM_ID_RE = re.compile(r"^[0-9a-zA-Z]{32}$")


def new_item_id() -> str:
    """Return a new id: a random UUID v4 written as 32 lowercase hex digits.

    Basis: lib/uuid.ts#create (uuidv4().replace(/-/g, '')), used by
    lib/BaseModel.ts#saveQuery for every new item whose model uses uuids.
    """
    return uuid.uuid4().hex


def is_valid_given_id(item_id: str) -> bool:
    """True when an id given by the user in a validated write is acceptable.

    A write checked by the app (edit screens, REST API) may give its own id
    only if it is exactly 32 lowercase hexadecimal characters.

    Basis: lib/BaseModel.ts#userSideValidation
    ('ID must a 32-characters lowercase hexadecimal string').
    """
    return isinstance(item_id, str) and bool(_SAVE_ID_RE.match(item_id))


def is_item_id(value: str) -> bool:
    """True when `value` looks like an item id (32 ASCII letters or digits).

    Used when reading ids out of note text, e.g. `extracted_resource_ids`.

    Basis: lib/models/utils/isItemId.ts
    """
    return isinstance(value, str) and bool(_ITEM_ID_RE.match(value))


def ids_equal(id1, id2) -> bool:
    """Compare two ids treating NULL and '' as the same (no id).

    Basis: lib/BaseModel.ts#idsEqual
    """
    if not id1 and not id2:
        return True
    if not id1 or not id2:
        return False
    return id1 == id2
