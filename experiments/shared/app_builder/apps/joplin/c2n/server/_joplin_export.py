"""CLI `export <directory>` of Joplin v0.10.65 — writes item files outside the app.

Basis: ReactNativeClient/lib/services/exporter.js#export;
CliClient/app/command-export.js#action.
"""

import os
import shutil

from _joplin_items import (
    TYPE_FOLDER, TYPE_NOTE, TYPE_NOTE_TAG, TYPE_RESOURCE, TYPE_TAG,
    linked_resource_ids, resource_file_name, serialize_item,
)


def export_to_directory(dest_dir, folders, notes, resources, note_tags, tags, resource_dir,
                        source_folder_ids=None, source_note_ids=None):
    """Write `<id>.md` files of the chosen items and copy their resource files.

    Basis: lib/services/exporter.js#export. Rows are the stored rows of
    joplin.folders, notes, resources, note_tags and tags (lists of dicts).
    - Folders: every folder (or those in source_folder_ids); a folder file is
      written only when no note ids were chosen.
    - Notes: the non-conflict notes of those folders (or those in
      source_note_ids).
    - Resources: every resource the exported notes link to (`(:/<id>)`), each
      as `<id>.md` plus its file copied to `<dest>/resources/<file name>`; a
      missing one is reported in `warnings`.
    - Links and tags: every note_tags row of an exported note, then its tag
      (a tag used by several exported notes is written several times).
    Returns {"warnings": [...]}.
    """
    source_folder_ids = source_folder_ids or []
    source_note_ids = source_note_ids or []
    out_res_dir = dest_dir + "/resources"
    os.makedirs(dest_dir, exist_ok=True)
    os.makedirs(out_res_dir, exist_ok=True)
    result = {"warnings": []}

    by_id = {
        TYPE_FOLDER: {r["id"]: r for r in folders},
        TYPE_NOTE: {r["id"]: r for r in notes},
        TYPE_RESOURCE: {r["id"]: r for r in resources},
        TYPE_NOTE_TAG: {r["id"]: r for r in note_tags},
        TYPE_TAG: {r["id"]: r for r in tags},
    }

    def export_item(item_type, item_id):
        item = by_id[item_type].get(item_id)
        if not item:
            result["warnings"].append("Cannot find item with type %d and ID %s" % (item_type, '"%s"' % item_id))
            return
        with open(dest_dir + "/" + item["id"] + ".md", "w", encoding="utf-8") as f:
            f.write(serialize_item(item, item_type))
        if item_type == TYPE_RESOURCE:
            name = resource_file_name(item["id"], item["mime"])
            shutil.copyfile(os.path.join(resource_dir, name), out_res_dir + "/" + name)

    exported_note_ids, resource_ids = [], []
    for folder in folders:
        fid = folder["id"]
        if source_folder_ids and fid not in source_folder_ids:
            continue
        if not source_note_ids:
            export_item(TYPE_FOLDER, fid)
        for note in notes:
            if note.get("is_conflict") or note.get("parent_id") != fid:
                continue
            if source_note_ids and note["id"] not in source_note_ids:
                continue
            export_item(TYPE_NOTE, note["id"])
            exported_note_ids.append(note["id"])
            resource_ids += linked_resource_ids(note.get("body"))

    for rid in resource_ids:
        export_item(TYPE_RESOURCE, rid)

    exported_tag_ids = []
    for nt in note_tags:
        if nt["note_id"] not in exported_note_ids:
            continue
        export_item(TYPE_NOTE_TAG, nt["id"])
        exported_tag_ids.append(nt["tag_id"])
    for tid in exported_tag_ids:
        export_item(TYPE_TAG, tid)
    return result
