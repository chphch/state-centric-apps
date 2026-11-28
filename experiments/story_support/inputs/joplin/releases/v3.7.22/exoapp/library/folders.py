"""Notebook (`folders`) helpers of Joplin v3.7.22."""

import json

from ids import CONFLICT_FOLDER_ID


def strip_leading_slashes(title: str) -> str:
    """Title with leading '/' and '\\' removed (validated notebook saves).

    Basis: lib/models/Folder.ts#save (stripLeftSlashes).
    """
    while title and title[0] in "/\\":
        title = title[1:]
    return title


def can_nest_under(folders: dict, folder_id: str, target_id: str) -> bool:
    """Whether the move command may put notebook `folder_id` under `target_id` ('' = top level).

    Refused onto itself, for a root shared notebook (share_id set, no
    parent), to or from the Conflicts notebook, and under one of its own
    descendants. `folders`: {id: {"parent_id", "share_id"}}.

    Basis: lib/models/Folder.ts#canNestUnder; lib/services/share/reducer.ts#isRootSharedFolder.
    """
    if folder_id == target_id:
        return False
    folder = folders.get(folder_id)
    if folder and folder.get("share_id") and not folder.get("parent_id"):
        return False
    if CONFLICT_FOLDER_ID in (folder_id, target_id):
        return False
    if not target_id:
        return True
    seen = set()
    while True:
        f = folders.get(target_id)
        if f is None or not f.get("parent_id"):
            break
        if f["parent_id"] == folder_id:
            return False
        if target_id in seen:
            break
        seen.add(target_id)
        target_id = f["parent_id"]
    return True


def default_folder_icon() -> dict:
    """Basis: lib/services/database/types.ts#defaultFolderIcon"""
    return {"type": 1, "emoji": "", "name": "", "dataUrl": ""}


def serialize_icon(icon) -> str:
    """Stored form of `folders.icon`: JSON of {type, emoji, name, dataUrl} or '' for none.

    type 1 = emoji, 2 = image data URL, 3 = Font Awesome name.

    Basis: lib/models/Folder.ts#serializeIcon; lib/services/database/types.ts#FolderIconType.
    """
    return json.dumps(icon, ensure_ascii=False, separators=(",", ":")) if icon else ""


def unserialize_icon(icon: str):
    """Basis: lib/models/Folder.ts#unserializeIcon"""
    if not icon:
        return None
    out = default_folder_icon()
    out.update(json.loads(icon))
    return out


def display_parent_id(item_parent_id: str, item_deleted_time: int, parent_exists: bool, parent_deleted_time: int,
                      trash_folder_id: str = "de1e7ede1e7ede1e7ede1e7ede1e7ede") -> str:
    """Where a note or notebook shows: its parent, or the Trash when it is deleted and its parent is not.

    Basis: lib/services/trash/index.ts#getDisplayParentId.
    """
    if not item_deleted_time:
        return item_parent_id
    if not parent_exists or not parent_deleted_time:
        return trash_folder_id
    return item_parent_id


def restore_parent_id(parent_exists: bool, parent_deleted_time: int, parent_id: str, restore_folder_id: str = None) -> str:
    """Parent a restored note/notebook gets: its old parent when that exists and is not deleted,
    else the "Restored items" notebook when the caller asks for it, else '' (top level).

    Basis: lib/services/trash/restoreItems.ts.
    """
    if parent_exists and not parent_deleted_time:
        return parent_id
    return restore_folder_id if restore_folder_id else ""
