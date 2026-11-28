"""Notebook tree computations of Joplin v2.8.6.

Standard library only. Folders are dicts with the stored columns of
joplin.folders (``id``, ``parent_id``).
"""


def descendant_folder_ids(folders: list, folder_id: str) -> list:
    """Return the ids of all notebooks below ``folder_id`` (children first, depth-first).

    A notebook's sub-notebooks are those whose ``parent_id`` is its id. Used to
    delete a notebook with all its sub-notebooks: each is deleted with its
    non-conflict notes, deepest last in the app's recursion.

    Basis: packages/lib/models/Folder.ts#delete (recursive on #subFolderIds),
    #childrenIds.
    """
    by_parent = {}
    for f in folders:
        by_parent.setdefault(f.get('parent_id') or '', []).append(f['id'])
    out = []
    seen = set()

    def walk(fid):
        for child in by_parent.get(fid, []):
            if child in seen:  # guards against a cycle (possible through the API, see questions Q2)
                continue
            seen.add(child)
            out.append(child)
            walk(child)

    walk(folder_id)
    return out
