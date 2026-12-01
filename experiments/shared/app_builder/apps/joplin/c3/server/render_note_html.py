"""`render_note_html` · server: follows joplin.note_renders.

A pending row reads the note's body and writes its HTML (`_jpb_markdown.render`, the small renderer of this port, not
markdown-it: its header lists what it renders and what it leaves out). A link or image to `:/<resource id>` shows the
resource's file (`file://` and the file under the server's resources folder, named as `attach_file` names it) when the
resource has a row. The CSS of the `stylesheet` scripts of the enabled plugins whose media is `all` or the row's media
goes first, one `<style>` element each, read from the script's file on the device. `done` with the html, or `failed`
with the error when the note is not in notes, or a script cannot be loaded: a stylesheet whose file cannot be read, or
a `markdown_it` script of an enabled plugin (this server has no JavaScript runtime to run it; the error says which).
No other row changes.
"""
from __future__ import annotations

from typing import Any

import _jpb_markdown as md
from _common import Permanent, device, failed as _failed, resources_dir
from _joplin_items import resource_file_name

PENDING = "t.state = 'pending'"


def run(row: dict[str, Any], db: Any) -> dict[str, Any]:
    notes = db.query(f"SELECT body FROM {db.base}.notes WHERE id = %s", [row["note_id"]])
    if not notes:
        raise Permanent(f"Cannot find note {row['note_id']}")
    media = row.get("media") or "screen"
    scripts = db.query(
        f"SELECT s.plugin_id, s.name, s.kind, s.path, s.media FROM {db.base}.plugin_content_scripts s "
        f"JOIN {db.base}.plugins p ON p.id = s.plugin_id WHERE p.enabled = true AND s.kind IN ('markdown_it', 'stylesheet') "
        "ORDER BY s.id")
    styles: list[str] = []
    for s in scripts:
        where = f"{s['name']} of plugin {s['plugin_id']}"
        if s["kind"] == "markdown_it":
            raise Permanent(f"Could not load the markdown-it script {where}: this server cannot run JavaScript")
        if (s["media"] or "all") not in ("all", media):
            continue
        try:
            styles.append(device(s["path"]).read_text("utf-8"))
        except (OSError, UnicodeDecodeError) as e:
            raise Permanent(f"Could not load the style sheet {where}: {e}")
    mimes = {r["id"]: r["mime"] for r in db.query(f"SELECT id, mime FROM {db.base}.resources")}

    def resource_url(resource_id: str) -> str | None:
        if resource_id not in mimes:
            return None
        return "file://" + str(resources_dir() / resource_file_name(resource_id, mimes[resource_id]))

    body = md.render(notes[0]["body"] or "", resource_url)
    html = "".join(f"<style>{css}</style>\n" for css in styles) + body
    return {"state": "done", "html": html, "error": None}


def failed(reason: str, row: dict[str, Any]) -> dict[str, Any]:
    return _failed(reason, row)
