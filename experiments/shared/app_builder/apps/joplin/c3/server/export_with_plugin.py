"""`export_with_plugin` · server: follows joplin.exports for a row with a format (the state spec's App code).

A pending row with a format picks its items as `export_items` does (the notebooks of folder_ids or all, their notes
whose is_conflict is 0, or only those in note_ids; the note_tags rows of those notes and their tags; the resources
their bodies link to), and hands their ids, the paths of the linked resources' files (resources_dir, the same as
`resource_path`) and dest_dir (a path on the device) to the export handler of the plugin of joplin.plugin_export_formats
that provides the format, through _jpa_outside.reach (kind `plugin_export`). Items it cannot find go to warnings, as
`export_items` words them (`Cannot find item with type <n> and ID "<id>"`). State `done`; or `failed` with error when
no plugin provides the format, the plugin is not running (not in joplin.plugins, enabled not 1 or state not
`running`), the handler throws, or its running code cannot be reached from the server (nothing registered: the error
carries the hand-over it would have made). warnings are written in both cases. Nothing else changes.
"""
from __future__ import annotations

import json
from typing import Any

from _common import device, failed as _failed, resources_dir
from _jpa_outside import Unreachable, describe, reach
from _joplin_items import (TYPE_FOLDER, TYPE_NOTE, TYPE_NOTE_TAG, TYPE_RESOURCE, TYPE_TAG, linked_resource_ids,
                           resource_file_name)

PENDING = "t.state = 'pending' AND t.format IS NOT NULL"


def _ids(value: Any) -> list[str]:
    if isinstance(value, str):
        value = json.loads(value or "null")
    return [str(x) for x in value or []]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    def rows(table: str) -> list[dict[str, Any]]:
        return db.query(f"SELECT * FROM {db.base}.{table} ORDER BY id")

    fmt = row["format"]
    warnings: list[str] = []

    def out(state: str, error: str | None) -> dict[str, Any]:
        return {"columns": {"state": state, "warnings": json.dumps(warnings), "error": error}}

    found = db.query(f"SELECT plugin_id FROM {db.base}.plugin_export_formats WHERE format = %s", [fmt])
    if not found:
        return out("failed", f"No plugin provides the export format {fmt}")
    pid = found[0]["plugin_id"]
    plugins = db.query(f"SELECT enabled, state FROM {db.base}.plugins WHERE id = %s", [pid])
    if not plugins or str(plugins[0]["enabled"]) not in ("1", "True", "true") or plugins[0]["state"] != "running":
        return out("failed", f"Plugin {pid} is not running")

    folders, notes, resources = rows("folders"), rows("notes"), {r["id"]: r for r in rows("resources")}
    note_tags, tags = rows("note_tags"), {r["id"]: r for r in rows("tags")}
    folder_ids, note_ids = _ids(row.get("folder_ids")), _ids(row.get("note_ids"))

    def missing(item_type: int, item_id: str) -> None:
        warnings.append('Cannot find item with type %d and ID "%s"' % (item_type, item_id))

    for fid in folder_ids:
        if fid not in {f["id"] for f in folders}:
            missing(TYPE_FOLDER, fid)
    picked_folders = [f["id"] for f in folders if not folder_ids or f["id"] in folder_ids]
    picked_notes: list[dict[str, Any]] = []
    for fid in picked_folders:
        for n in notes:
            if n.get("is_conflict") or n.get("parent_id") != fid or (note_ids and n["id"] not in note_ids):
                continue
            picked_notes.append(n)
    for nid in note_ids:
        if nid not in {n["id"] for n in picked_notes} and nid not in {n["id"] for n in notes}:
            missing(TYPE_NOTE, nid)
    picked_note_ids = [n["id"] for n in picked_notes]
    resource_ids: list[str] = []
    for n in picked_notes:
        resource_ids += linked_resource_ids(n.get("body"))
    resource_paths = []
    for rid in resource_ids:
        res = resources.get(rid)
        if res is None:
            missing(TYPE_RESOURCE, rid)
        else:
            resource_paths.append(str(resources_dir() / resource_file_name(rid, res["mime"])))
    links = [nt for nt in note_tags if nt["note_id"] in picked_note_ids]
    tag_ids: list[str] = []
    for nt in links:
        if nt["tag_id"] in tags:
            tag_ids.append(nt["tag_id"])
        else:
            missing(TYPE_TAG, nt["tag_id"])
    payload = {"format": fmt, "dest_dir": str(device(row["dest_dir"])),
               "folder_ids": [] if note_ids else picked_folders, "note_ids": picked_note_ids,
               "note_tag_ids": [nt["id"] for nt in links], "tag_ids": tag_ids, "resource_paths": resource_paths}
    try:
        reach("plugin_export", pid, payload)
    except Unreachable:
        return out("failed", f"Plugin {pid} did not write the {fmt} export: its running code cannot be reached from "
                             f"the server; handed over: {describe(payload)}")
    except Exception as e:  # the handler threw  # noqa: BLE001
        return out("failed", f"Plugin {pid} export handler for {fmt} threw: {e}")
    return out("done", None)


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
