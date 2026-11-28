"""Tag logic of Zotero 4.0.29.19: adding a tag to an item and the tag-color
list (`syncedSettings` setting 'tagColors').

Standard library only.
"""

MAX_COLORED_TAGS = 6
MANUAL, AUTOMATIC = 0, 1

#: Marker for "nothing is written".
UNCHANGED = object()


def add_tag_plan(name, tag_type, item_tags, existing_tags):
    """What Item.addTag does: returns None (nothing written) or a dict
    {'remove_tag_ids': [...], 'tag': (name, type), 'create': bool}.

    `name` is trimmed; empty names are ignored; type defaults to 0 (manual).
    `item_tags` are the item's tags [(tagID, name, type)]; `existing_tags`
    the library's tags [(tagID, name, type)] (name compared exactly, as the
    SQL `name=?`; COLLATE NOCASE on tags.name makes it case-insensitive for
    ASCII). Adding a manual tag when the item has the same name as automatic
    removes the automatic one; adding an automatic tag when the item has the
    manual one does nothing.

    basis: chrome/content/zotero/xpcom/data/item.js#addTag; xpcom/data/tags.js#getID, #getIDs
    """
    name = (name or "").strip()
    if not name:
        return None
    tag_type = tag_type or MANUAL
    same = lambda n: n.lower() == name.lower()
    remove = []
    for tid, n, t in item_tags:
        if same(n):
            if tag_type == MANUAL and t == AUTOMATIC:
                remove.append(tid)
                break
            if tag_type == AUTOMATIC and t == MANUAL:
                return None
    exists = any(same(n) and t == tag_type for _, n, t in existing_tags)
    return {"remove_tag_ids": remove, "tag": (name, tag_type), "create": not exists}


def set_tag_color(tag_colors, name, color, position=None):
    """New 'tagColors' list (list of {'name', 'color'}) after giving `name`
    a color, or removing it when `color` is falsy. Returns UNCHANGED when
    removing a color the name does not have, None when the list becomes
    empty (the setting row is deleted). A colored name keeps its position
    unless `position` (0-based) is given; past the end means at the end.

    basis: chrome/content/zotero/xpcom/data/tags.js#setColor
    """
    colors = [dict(c) for c in (tag_colors or [])]
    if not color:
        if not any(c["name"] == name for c in colors):
            return UNCHANGED
        colors = [c for c in colors if c["name"] != name]
    else:
        cur = next((i for i, c in enumerate(colors) if c["name"] == name), -1)
        if cur != -1:
            if position is None:
                position = cur
            colors.pop(cur)
        new = {"name": name, "color": color}
        if position is None or position >= len(colors):
            colors.append(new)
        else:
            colors.insert(position, new)
    return colors or None


def can_add_color(tag_colors, name):
    """False when the tag selector refuses a color for a new name because 6
    names already have one.

    basis: chrome/content/zotero/bindings/tagselector.xml (MAX_COLORED_TAGS check)
    """
    names = [c["name"] for c in (tag_colors or [])]
    return name in names or len(names) < MAX_COLORED_TAGS


def rename_plan(tag_id, new_name, tags_in_library):
    """What Tags.rename does: None when the trimmed name is unchanged;
    {'merge_into': existingTagID, 'update_existing': bool} when another manual
    tag already has the new name (items move to it, the old tag row is
    deleted); 'update_existing' is True when the existing tag is set to the
    new spelling and its dateModified and clientDateModified are set to now,
    which happens when the old and new names differ only in case or the
    existing tag's name is not exactly the new name, and False when it is left
    unchanged. Otherwise {'rename': tagID} (name changed, type set to 0).
    `tags_in_library` are [(tagID, name, type)] of the tag's library.

    basis: chrome/content/zotero/xpcom/data/tags.js#rename
    """
    new_name = new_name.strip()
    old = next(t for t in tags_in_library if t[0] == tag_id)
    if old[1] == new_name:
        return None
    for tid, n, t in tags_in_library:
        if t == MANUAL and n.lower() == new_name.lower() and tid != tag_id:
            update = old[1].lower() == new_name.lower() or n != new_name
            return {"merge_into": tid, "name": new_name,
                    "update_existing": update}
    return {"rename": tag_id, "name": new_name}
