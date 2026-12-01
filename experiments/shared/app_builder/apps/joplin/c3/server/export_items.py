"""`export_items` · server: follows joplin.exports (Joplin v0.10.65, CliClient/app/command-export.js#action,
ReactNativeClient/lib/services/exporter.js#export).

A pending row of the app's own format (format NULL; a row with a format is `export_with_plugin`'s): dest_dir (a path
on the device, _common.device) and dest_dir/resources are made; the notebooks (those in
folder_ids, else all) are written unless note_ids is given, and each of their notes whose is_conflict is 0 (only those
in note_ids when given) as dest_dir/<id>.md in the app's item text form (_joplin_items.serialize_item); then each
resource a written note links, with its file copied from resources/ (_common.resources_dir) to dest_dir/resources/,
then the links in note_tags of those notes and the tags of those links. An item it cannot find is a warning. The row's
state is `done` with the warnings, or `failed` with the error. No other row changes.
"""
from __future__ import annotations

import json
from typing import Any

from _common import device, failed as _failed, resources_dir
from _joplin_export import export_to_directory

PENDING = "t.state = 'pending' AND t.format IS NULL"  # a row with a format is `export_with_plugin`'s


def _ids(value: Any) -> list[str]:
    if isinstance(value, str):
        value = json.loads(value or "null")
    return [str(x) for x in value or []]


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    def rows(table: str) -> list[dict[str, Any]]:
        return db.query(f"SELECT * FROM {db.base}.{table} ORDER BY id")
    dest = str(device(row["dest_dir"]))
    result = export_to_directory(dest, rows("folders"), rows("notes"), rows("resources"), rows("note_tags"),
                                 rows("tags"), str(resources_dir()), source_folder_ids=_ids(row.get("folder_ids")),
                                 source_note_ids=_ids(row.get("note_ids")))
    return {"columns": {"state": "done", "warnings": json.dumps(result["warnings"]), "error": None}}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
