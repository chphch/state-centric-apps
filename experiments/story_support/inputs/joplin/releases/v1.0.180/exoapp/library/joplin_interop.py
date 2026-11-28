"""Import and export files of Joplin v1.0.180 (JEX, RAW, JSON, Markdown).

Export functions take rows (dicts with ``type_``) already chosen by the caller
as InteropService.export chooses them (the notebooks, their non-conflict
notes, the resources those notes link, the taggings of those notes and their
tags) and write files. Import functions read files and return the rows to
insert into joplin.folders, notes, resources, tags and note_tags (the caller
inserts them, which applies notes.C3), copying attachment files into the
resource directory. Standard library only.

Basis: ReactNativeClient/lib/services/InteropService.js and InteropService_*.js.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tarfile
import tempfile
import urllib.parse

import joplin_items as items
from joplin_resources import (basename, filename, file_extension, friendly_safe_filename,
                              create_resource_from_path, resource_filename)

__all__ = ["export_raw", "export_jex", "export_json", "export_markdown",
           "import_raw", "import_jex", "import_markdown", "export_selection"]


def _check_not_encrypted(item: dict) -> None:
    if item.get("encryption_applied") or item.get("encryption_blob_encrypted"):
        name = {1: "note", 2: "folder", 4: "resource", 5: "tag", 6: "note_tag"}.get(item.get("type_"), "item")
        raise ValueError('This item is currently encrypted: %s "%s". Please wait for all items to be decrypted and try again.'
                         % (name, item.get("title") or item.get("id")))


def export_selection(folders: list, notes: list, note_tags: list, tags: list, resources: list,
                     source_folder_ids: list | None = None, source_note_ids: list | None = None) -> list:
    """The rows an export writes, in the app's order (folders, resources,
    notes, tags, note_tags): the chosen notebooks with their sub-notebooks
    (all when none chosen; no notebooks when notes are chosen), their
    non-conflict notes (only the chosen ones when given), the resources
    linked from those notes, their taggings and those taggings' tags.

    Basis: ReactNativeClient/lib/services/InteropService.js#export.
    """
    source_folder_ids = list(source_folder_ids or [])
    source_note_ids = list(source_note_ids or [])
    children = {}
    for f in folders:
        children.setdefault(f.get("parent_id") or "", []).append(f["id"])

    def descendants(fid):
        out = []
        for c in children.get(fid, []):
            out.append(c)
            out.extend(descendants(c))
        return out

    full = list(source_folder_ids)
    for fid in source_folder_ids:
        full.extend(descendants(fid))
    out_folders, out_notes, resource_ids = [], [], []
    for f in folders:
        if full and f["id"] not in full:
            continue
        if not source_note_ids:
            out_folders.append(dict(f, type_=items.TYPE_FOLDER))
        for n in notes:
            if n.get("is_conflict") or n.get("parent_id") != f["id"]:
                continue
            if source_note_ids and n["id"] not in source_note_ids:
                continue
            out_notes.append(dict(n, type_=items.TYPE_NOTE))
            for rid in items.linked_item_ids(n.get("body") or ""):
                if rid not in resource_ids:
                    resource_ids.append(rid)
    res_by_id = {r["id"]: r for r in resources}
    out_resources = [dict(res_by_id[r], type_=items.TYPE_RESOURCE) for r in resource_ids if r in res_by_id]
    exported_note_ids = {n["id"] for n in out_notes}
    out_note_tags, tag_ids = [], []
    for nt in note_tags:
        if nt["note_id"] in exported_note_ids:
            out_note_tags.append(dict(nt, type_=items.TYPE_NOTE_TAG))
            tag_ids.append(nt["tag_id"])
    tags_by_id = {t["id"]: t for t in tags}
    out_tags = []
    seen = set()
    for tid in tag_ids:
        if tid in tags_by_id and tid not in seen:
            seen.add(tid)
            out_tags.append(dict(tags_by_id[tid], type_=items.TYPE_TAG))
    return out_folders + out_resources + out_notes + out_tags + out_note_tags


def export_raw(rows: list, resource_paths: dict, dest_dir: str) -> list:
    """Write each row as ``<id>.md`` (serialized form) and copy resource files
    to ``resources/``. ``resource_paths`` maps resource ids to their file
    paths. Refuses encrypted rows. Returns warnings.

    Basis: ReactNativeClient/lib/services/InteropService_Exporter_Raw.js.
    """
    os.makedirs(os.path.join(dest_dir, "resources"), exist_ok=True)
    warnings = []
    for row in rows:
        _check_not_encrypted(row)
        try:
            if row["type_"] == items.TYPE_RESOURCE:
                src = resource_paths[row["id"]]
                shutil.copyfile(src, os.path.join(dest_dir, "resources", basename(src)))
            with open(os.path.join(dest_dir, items.system_path(row)), "w", encoding="utf-8", newline="") as f:
                f.write(items.serialize_item(row))
        except Exception as e:  # the app records the error as a warning and goes on
            warnings.append(str(e))
    return warnings


def export_jex(rows: list, resource_paths: dict, dest_path: str) -> list:
    """RAW export packed as a tar archive (``.jex``).

    Basis: ReactNativeClient/lib/services/InteropService_Exporter_Jex.js.
    """
    if os.path.isdir(dest_path):
        raise ValueError("Path is a directory: %s" % dest_path)
    tmp = tempfile.mkdtemp()
    try:
        warnings = export_raw(rows, resource_paths, tmp)
        files = []
        for root, _dirs, fs in os.walk(tmp):
            for name in fs:
                files.append(os.path.relpath(os.path.join(root, name), tmp).replace(os.sep, "/"))
        if not files:
            raise ValueError("There is no data to export.")
        with tarfile.open(dest_path, "w", format=tarfile.USTAR_FORMAT) as tar:
            for rel in sorted(files):
                info = tar.gettarinfo(os.path.join(tmp, rel), arcname=rel)
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                with open(os.path.join(tmp, rel), "rb") as f:
                    tar.addfile(info, f)
        return warnings
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def export_json(rows: list, resource_paths: dict, dest_dir: str) -> list:
    """Write each row as ``<id>.json`` (the loaded row as JSON, with
    ``type_``) and copy resource files to ``resources/``.

    Basis: ReactNativeClient/lib/services/InteropService_Exporter_Json.js.
    """
    os.makedirs(os.path.join(dest_dir, "resources"), exist_ok=True)
    warnings = []
    for row in rows:
        _check_not_encrypted(row)
        try:
            if row["type_"] == items.TYPE_RESOURCE:
                src = resource_paths[row["id"]]
                shutil.copyfile(src, os.path.join(dest_dir, "resources", basename(src)))
            data = items.filter_item(row)
            with open(os.path.join(dest_dir, items.system_path(row, "json")), "w", encoding="utf-8", newline="") as f:
                f.write(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
        except Exception as e:
            warnings.append(str(e))
    return warnings


def _encode_uri(s: str) -> str:
    return urllib.parse.quote(s, safe=";,/?:@&=+$-_.!~*'()#")


def export_markdown(folders: list, notes: list, resource_paths: dict, dest_dir: str) -> list:
    """Markdown export: one directory per notebook (friendly-safe titles, nested
    as in the app), one ``<title>.md`` per note (``title``, blank line, body;
    names made unique with `` (1)``…), resource files in ``_resources/``,
    links ``:/id`` rewritten to relative paths (resources) or URL-encoded
    relative paths (notes). ``folders`` are all notebooks (for the paths);
    ``notes`` the notes to export.

    Basis: ReactNativeClient/lib/services/InteropService_Exporter_Md.js;
    ReactNativeClient/lib/fs-driver-base.js#findUniqueFilename.
    """
    by_id = {f["id"]: f for f in folders}
    os.makedirs(os.path.join(dest_dir, "_resources"), exist_ok=True)
    warnings = []

    def dir_path(item, part=None):
        # makeDirPath_: the item's notebook chain (the item itself when it is a
        # notebook), each level as its friendly title, or as `part` ("..").
        out = ""
        cur = item
        for _ in range(len(folders) + 2):
            if cur.get("type_") == items.TYPE_FOLDER:
                out = (part if part else friendly_safe_filename(cur.get("title") or "")) + "/" + out
            pid = cur.get("parent_id")
            if not pid or pid not in by_id:
                return out
            cur = dict(by_id[pid], type_=items.TYPE_FOLDER)
        return out

    for f in folders:
        os.makedirs(os.path.join(dest_dir, dir_path(dict(f, type_=items.TYPE_FOLDER))), exist_ok=True)

    note_paths = {}
    for n in notes:
        n = dict(n, type_=items.TYPE_NOTE)
        rel = dir_path(n) + friendly_safe_filename(n.get("title") or "") + ".md"
        full = os.path.join(dest_dir, rel).replace(os.sep, "/")
        no_ext, ext = full[:-3], ".md"
        candidate, counter = full, 1
        taken = set(os.path.join(dest_dir, p).replace(os.sep, "/") for p in note_paths.values())
        while os.path.exists(candidate) or candidate in taken:
            candidate = "%s (%d)%s" % (no_ext, counter, ext)
            counter += 1
        note_paths[n["id"]] = candidate[len(dest_dir.replace(os.sep, "/")) + 1:]

    for rid, path in resource_paths.items():
        try:
            shutil.copyfile(path, os.path.join(dest_dir, "_resources", basename(path)))
        except Exception as e:
            warnings.append(str(e))

    for n in notes:
        n = dict(n, type_=items.TYPE_NOTE)
        _check_not_encrypted(n)
        to_root = dir_path(n, "..")
        body = n.get("body") or ""
        for lid in items.linked_item_ids(body):
            if lid in resource_paths:
                body = body.replace(":/" + lid, "%s_resources/%s" % (to_root, basename(resource_paths[lid])))
            elif lid in note_paths:
                body = body.replace(":/" + lid, _encode_uri((to_root + note_paths[lid]).strip()))
        content = n.get("title") or ""
        if body:
            content += "\n\n" + body
        target = os.path.join(dest_dir, note_paths[n["id"]])
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="") as f:
            f.write(content)
    return warnings


def _new_row_defaults(row: dict, now: int) -> dict:
    if not row.get("created_time"):
        row["created_time"] = now
    if not row.get("user_created_time"):
        row["user_created_time"] = row["created_time"]
    if not row.get("updated_time"):
        row["updated_time"] = now
    if not row.get("user_updated_time"):
        row["user_updated_time"] = row["updated_time"]
    return row


def import_raw(src_dir: str, resource_dir: str, existing_folder_titles: set, tag_id_by_title: dict,
               destination_folder_id: str | None = None, default_folder_title: str = "Imported",
               now: int | None = None, mime_table: list | None = None) -> dict:
    """Rows to insert for a RAW directory: every item gets a new id (links in
    note bodies remapped), notebooks get unique titles, a note whose notebook
    is not in the archive goes to ``destination_folder_id`` or to a new
    notebook titled ``default_folder_title`` (made unique), tags are reused by
    title (case-insensitive ``tag_id_by_title`` keys lowercased), taggings are
    recreated, attachment files copied. Returns
    ``{"folders", "notes", "resources", "tags", "note_tags", "warnings"}``.

    Basis: ReactNativeClient/lib/services/InteropService_Importer_Raw.js.
    """
    now = now if now is not None else items.now_ms()
    titles = set(existing_folder_titles)
    out = {"folders": [], "notes": [], "resources": [], "tags": [], "note_tags": [], "warnings": []}
    id_map = {}
    created_resources = {}
    note_tags = []
    names = sorted(n for n in os.listdir(src_dir) if not os.path.isdir(os.path.join(src_dir, n)))
    stat_ids = {items.path_to_id(n).lower() for n in os.listdir(src_dir)}
    default_folder = {}

    def get_default_folder():
        if "row" not in default_folder:
            title = items.find_unique_title(default_folder_title, titles, now)
            titles.add(title)
            row = _new_row_defaults({"id": items.new_id(), "title": title, "parent_id": ""}, now)
            out["folders"].append(row)
            default_folder["row"] = row
        return default_folder["row"]

    def set_folder(parent_id):
        if parent_id not in id_map:
            if destination_folder_id:
                id_map[parent_id] = destination_folder_id
            elif (parent_id or "").lower() not in stat_ids:
                id_map[parent_id] = get_default_folder()["id"]
            else:
                id_map[parent_id] = items.new_id()

    def replace_links(body):
        for lid in items.linked_item_ids(body):
            if lid not in id_map:
                id_map[lid] = items.new_id()
            body = re.sub(re.escape(lid), id_map[lid], body, flags=re.I)
        return body

    for name in names:
        if file_extension(name).lower() != "md":
            continue
        with open(os.path.join(src_dir, name), "r", encoding="utf-8", newline="") as f:
            row = items.unserialize_item(f.read())
        t = row.pop("type_")
        if t == items.TYPE_NOTE:
            set_folder(row.get("parent_id"))
            id_map.setdefault(row["id"], items.new_id())
            row["id"] = id_map[row["id"]]
            row["parent_id"] = id_map[row.get("parent_id")]
            row["body"] = replace_links(row.get("body") or "")
            out["notes"].append(_new_row_defaults(row, now))
        elif t == items.TYPE_FOLDER:
            if destination_folder_id:
                continue
            id_map.setdefault(row["id"], items.new_id())
            row["id"] = id_map[row["id"]]
            row["title"] = items.find_unique_title(row.get("title") or "", titles, now)
            titles.add(row["title"])
            if row.get("parent_id"):
                set_folder(row["parent_id"])
                row["parent_id"] = id_map[row["parent_id"]]
            out["folders"].append(_new_row_defaults(row, now))
        elif t == items.TYPE_RESOURCE:
            id_map.setdefault(row["id"], items.new_id())
            row["id"] = id_map[row["id"]]
            created_resources[row["id"]] = row
            out["resources"].append(_new_row_defaults(row, now))
        elif t == items.TYPE_TAG:
            existing = tag_id_by_title.get((row.get("title") or "").lower())
            if existing:
                id_map[row["id"]] = existing
                continue
            new = items.new_id()
            id_map[row["id"]] = new
            row["id"] = new
            tag_id_by_title[(row.get("title") or "").lower()] = new
            out["tags"].append(_new_row_defaults(row, now))
        elif t == items.TYPE_NOTE_TAG:
            note_tags.append(row)
    for nt in note_tags:
        new_note = id_map.get(nt.get("note_id"))
        new_tag = id_map.get(nt.get("tag_id"))
        if not new_note:
            out["warnings"].append("Non-existent note %s referenced in tag %s" % (nt.get("note_id"), nt.get("tag_id")))
            continue
        if not new_tag:
            out["warnings"].append("Non-existent tag %s for note %s" % (nt.get("tag_id"), nt.get("note_id")))
            continue
        nt = dict(nt, id=items.new_id(), note_id=new_note, tag_id=new_tag)
        out["note_tags"].append(_new_row_defaults(nt, now))
    res_dir = os.path.join(src_dir, "resources")
    if os.path.isdir(res_dir):
        for name in sorted(os.listdir(res_dir)):
            old_id = filename(name)
            new_id = id_map.get(old_id)
            if not new_id:
                out["warnings"].append("Resource file is not referenced in any note and so was not imported: %s" % old_id)
                continue
            res = created_resources.get(new_id)
            if res is None:
                continue
            shutil.copyfile(os.path.join(res_dir, name), os.path.join(resource_dir, resource_filename(res, mime_table or [])))
    return out


def import_jex(path: str, resource_dir: str, existing_folder_titles: set, tag_id_by_title: dict,
               destination_folder_id: str | None = None, now: int | None = None, mime_table: list | None = None) -> dict:
    """Unpack a ``.jex`` tar archive and import it as RAW; notes without a
    notebook go to a notebook named after the file.

    Basis: ReactNativeClient/lib/services/InteropService_Importer_Jex.js.
    """
    tmp = tempfile.mkdtemp()
    try:
        try:
            with tarfile.open(path, "r") as tar:
                for m in tar.getmembers():
                    target = os.path.realpath(os.path.join(tmp, m.name))
                    if not target.startswith(os.path.realpath(tmp) + os.sep):
                        raise ValueError("Unsafe path in archive: %s" % m.name)
                tar.extractall(tmp)
        except Exception as e:
            raise ValueError("Cannot untar file %s: %s" % (path, e))
        return import_raw(tmp, resource_dir, existing_folder_titles, tag_id_by_title, destination_folder_id,
                          filename(path), now, mime_table)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^\"']*[\"'])?\s*\)")


def import_markdown(path: str, resource_dir: str, mime_table: list, existing_folder_titles: set,
                    destination_folder_id: str | None = None, now: int | None = None) -> dict:
    """Import a Markdown file (into ``destination_folder_id``, required) or a
    directory (into a new notebook titled with the directory name made
    unique, or into ``destination_folder_id``; sub-directories become
    sub-notebooks). Files with extension md, markdown or txt become notes:
    title = file name without extension, body = text, times from the file;
    local images linked as ``![](path)`` become resources. Returns the rows
    to insert.

    Basis: ReactNativeClient/lib/services/InteropService_Importer_Md.js.
    """
    now = now if now is not None else items.now_ms()
    titles = set(existing_folder_titles)
    out = {"folders": [], "notes": [], "resources": [], "tags": [], "note_tags": [], "warnings": []}
    exts = ("md", "markdown", "txt")

    def import_file(file_path, parent_id):
        st = os.stat(file_path)
        with open(file_path, "r", encoding="utf-8", newline="") as f:
            body = f.read()
        updated = body
        try:
            for link in dict.fromkeys(_MD_IMAGE_RE.findall(body)):
                attachment = filename(os.path.dirname(file_path) + "/" + link, True)
                with_ext = "%s.%s" % (attachment, file_extension(link))
                if os.path.isfile(with_ext):
                    res = create_resource_from_path(with_ext, resource_dir, mime_table, now=now)
                    out["resources"].append(res)
                    updated = updated.replace("](%s)" % link, "](:/%s)" % res["id"])
        except Exception:
            updated = None
        mtime = int(st.st_mtime * 1000)
        birth = int(getattr(st, "st_birthtime", st.st_ctime) * 1000)
        out["notes"].append({
            "id": items.new_id(), "parent_id": parent_id, "title": filename(file_path),
            "body": updated if updated is not None else body,
            "updated_time": mtime, "created_time": birth, "user_updated_time": mtime, "user_created_time": birth,
        })

    def import_directory(dir_path, parent_id):
        for name in sorted(os.listdir(dir_path)):
            full = os.path.join(dir_path, name)
            if os.path.isdir(full):
                title = items.find_unique_title(basename(name), titles, now)
                titles.add(title)
                folder = _new_row_defaults({"id": items.new_id(), "title": title, "parent_id": parent_id}, now)
                out["folders"].append(folder)
                import_directory(full, folder["id"])
            elif file_extension(name).lower() in exts:
                import_file(full, parent_id)

    source = path.rstrip("/\\")
    if os.path.isdir(source):
        if not destination_folder_id:
            title = items.find_unique_title(basename(source), titles, now)
            titles.add(title)
            folder = _new_row_defaults({"id": items.new_id(), "title": title, "parent_id": ""}, now)
            out["folders"].append(folder)
            parent = folder["id"]
        else:
            parent = destination_folder_id
        import_directory(source, parent)
    else:
        if not destination_folder_id:
            raise ValueError("Please specify the notebook where the notes should be imported to.")
        import_file(source, destination_folder_id)
    return out
