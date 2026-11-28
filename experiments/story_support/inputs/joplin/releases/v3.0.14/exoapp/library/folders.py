"""Notebook (folder) logic of Joplin v3.0.14 that the state schema cannot express.

Values are in their stored form: rows of joplin.folders / joplin.notes as dicts.
"""

import json

from ids import CONFLICT_FOLDER_ID, TRASH_FOLDER_ID

CONFLICT_FOLDER_TITLE_EN = 'Conflicts'


def strip_title_slashes(title: str) -> str:
    """Folder title with every leading ``/`` and ``\\`` removed.

    Applied when a folder is saved from the notebook dialog, the mobile notebook
    screen or the API (``userSideValidation`` turns on ``stripLeftSlashes``).

    Basis: packages/lib/models/Folder.ts#save.
    """
    while title and title[0] in ('/', '\\'):
        title = title[1:]
    return title


def is_reserved_title(title: str, conflict_title: str = CONFLICT_FOLDER_TITLE_EN) -> bool:
    """True when ``title`` is the reserved title of the Conflicts folder
    (``_('Conflicts')`` in the current locale; English ``Conflicts`` by default).

    Basis: packages/lib/models/Folder.ts#save (``reservedTitleCheck``),
    #conflictFolderTitle.
    """
    return bool(title) and title == conflict_title


def is_root_shared_folder(folder: dict) -> bool:
    """A folder shared through Joplin Cloud at the top of its share: it has a
    ``share_id`` and no ``parent_id``.

    Basis: packages/lib/services/share/reducer.ts#isRootSharedFolder.
    """
    return bool(folder.get('share_id')) and not folder.get('parent_id')


def can_nest_under(folders: list, folder_id: str, target_folder_id: str) -> bool:
    """Whether the app lets a notebook move under ``target_folder_id`` ('' = top).

    Not under itself; a root shared folder cannot move; neither may be the
    Conflicts folder; any target is fine at the top level; otherwise the
    folder must not be an ancestor of the target.

    Basis: packages/lib/models/Folder.ts#canNestUnder (used by
    Folder.moveToFolder, the mobile notebook screen and the CLI ``mv``).
    """
    if folder_id == target_folder_id:
        return False
    by_id = {f['id']: f for f in folders}
    folder = by_id.get(folder_id)
    if folder and is_root_shared_folder(folder):
        return False
    if folder_id == CONFLICT_FOLDER_ID or target_folder_id == CONFLICT_FOLDER_ID:
        return False
    if not target_folder_id:
        return True
    seen = set()
    while True:
        f = by_id.get(target_folder_id)
        if f is None:
            raise KeyError(f'No such folder: {target_folder_id}')
        if not f.get('parent_id'):
            break
        if f['parent_id'] == folder_id:
            return False
        if target_folder_id in seen:
            break
        seen.add(target_folder_id)
        target_folder_id = f['parent_id']
    return True


def children_ids(folders: list, folder_id: str, include_deleted: bool = False) -> list:
    """Ids of all descendant folders, depth first, skipping deleted ones unless
    ``include_deleted``.

    Basis: packages/lib/models/Folder.ts#childrenIds.
    """
    out = []
    for f in folders:
        if f.get('parent_id') == folder_id and (include_deleted or not f.get('deleted_time')):
            out.append(f['id'])
            out.extend(children_ids(folders, f['id'], include_deleted))
    return out


def note_counts(folders: list, notes: list, include_completed_todos: bool = True) -> dict:
    """Note count shown next to each notebook: its own non-conflict,
    non-deleted notes plus those of all its descendants.

    Basis: packages/lib/models/Folder.ts#addNoteCounts (setting
    ``showNoteCounts``; completed to-dos excluded when ``showCompletedTodos`` is
    off).
    """
    by_id = {f['id']: f for f in folders}
    counts = {f['id']: 0 for f in folders}
    own = {}
    for n in notes:
        if n.get('is_conflict') or n.get('deleted_time'):
            continue
        if not include_completed_todos and n.get('is_todo') and n.get('todo_completed'):
            continue
        if n.get('parent_id') in by_id:
            own[n['parent_id']] = own.get(n['parent_id'], 0) + 1
    for fid, c in own.items():
        pid = fid
        while pid:
            f = by_id.get(pid)
            if not f:
                break
            counts[f['id']] = counts.get(f['id'], 0) + c
            if f['id'] == f.get('parent_id'):
                break
            pid = f.get('parent_id')
    return counts


def serialize_icon(icon) -> str:
    """Stored form of a notebook icon: JSON of ``{type, emoji, name, dataUrl}``
    (type 1 emoji, 2 data URL, 3 Font Awesome) or '' for no icon.

    Basis: packages/lib/models/Folder.ts#serializeIcon;
    packages/lib/services/database/types.ts#FolderIcon.
    """
    return json.dumps(icon, separators=(',', ':'), ensure_ascii=False) if icon else ''


def unserialize_icon(icon: str):
    """Icon dict from its stored form, defaults filled in; None for ''.

    Basis: packages/lib/models/Folder.ts#unserializeIcon, types.ts#defaultFolderIcon.
    """
    if not icon:
        return None
    out = {'type': 1, 'emoji': '', 'name': '', 'dataUrl': ''}
    out.update(json.loads(icon))
    return out


def trash_items_older_than(notes: list, folders: list, ttl_ms: int, now_ms: int) -> dict:
    """Ids of trashed notes and folders whose ``deleted_time`` is older than
    ``ttl_ms``; folders are then only deleted when no remaining non-conflict
    note (deleted or not) has them as ``parent_id`` (Folder.noteIds with
    includeDeleted leaves conflicts out).

    Basis: packages/lib/models/Folder.ts#trashItemsOlderThan;
    packages/lib/services/trash/permanentlyDeleteOldItems.ts.
    """
    cut = now_ms - ttl_ms
    note_ids = [n['id'] for n in notes if 0 < (n.get('deleted_time') or 0) < cut]
    folder_ids = [f['id'] for f in folders if 0 < (f.get('deleted_time') or 0) < cut]
    remaining = [n for n in notes if n['id'] not in note_ids and not n.get('is_conflict')]
    deletable = [fid for fid in folder_ids if not any(n.get('parent_id') == fid for n in remaining)]
    return {'noteIds': note_ids, 'folderIds': deletable}


def restore_parent_id(item: dict, folders: list, use_restore_folder_id: str = None) -> str:
    """Parent a trashed note or folder gets back on restore: its ``parent_id``
    when that folder exists and is not deleted; otherwise '' (top level), or
    the id of the "Restored items" folder when the CLI asks for it.

    Basis: packages/lib/services/trash/restoreItems.ts.
    """
    by_id = {f['id']: f for f in folders}
    parent = by_id.get(item.get('parent_id'))
    if parent is None or parent.get('deleted_time'):
        return use_restore_folder_id or ''
    return item.get('parent_id')


__all__ = [
    'strip_title_slashes', 'is_reserved_title', 'is_root_shared_folder', 'can_nest_under',
    'children_ids', 'note_counts', 'serialize_icon', 'unserialize_icon',
    'trash_items_older_than', 'restore_parent_id', 'TRASH_FOLDER_ID',
]
