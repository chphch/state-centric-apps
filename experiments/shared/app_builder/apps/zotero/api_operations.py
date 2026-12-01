"""Zotero's interfaces, for step 4's cases (../../case_writer.py), step 1's runs of the original app (../../api_writes.py) and
the API agent of the first experiment: the writes the release lets an outside extension make with the internal objects
Zotero hands to extensions, and (3.0.8) the connector HTTP server's, each with the release's code. It is a run of step 4
(../../runs.py) that writes three files:

    <version>.operations.json   the writes; case_writer.py writes one case for each
    <version>.reads.json        the reads
    <version>.not_headless.json what cannot run headless, each with the reason

    python3 -I api_operations.py 3.0.8 | 1.0.0 [--out DIR]      (on casablanca; --out writes there, not as a run)

What counts as the API: what a program other than the app's own screens can call. Zotero's own API is JavaScript objects, not
routes: its XPCOM service hands the `Zotero` object (its items, collections, tags, searches, database) to any extension
(experiments/story_support/inputs/zotero/releases/<tag>/api/interfaces.json, "hands_app_objects"). The environment runs the
release with a bridge extension (zotero_env.py) that is such an extension: it runs a JavaScript body on that object
(adapter.py), so a write is a body of JavaScript. The routes here name FAMILIES of that JavaScript, one operation each ("POST
/bridge/items": making and changing items; "POST /bridge/collections"; ...), because a case is written for one operation and
the writes of an object API are not a fixed list of routes. Every family is the same call (adapter.py: {"code", "args"}); what
differs is the code a writer is shown for it: the release's own source of the functions the family's JavaScript calls
(`FAMILIES`: file under the release's xpcom folder, and the line where each function starts). A family a release does not have
(the trash and the saved connector routes of 1.0.0) is left out; the connector HTTP server is 3.0.8's only.

What does not run headless is listed with its reason (not_headless.json): the word processor integration, the browser's
page events and its zotero:// pages (they need a window, a document or a plug-in this environment does not have), the
translators that read the web (the container reaches no network), and the other routes the interfaces list hands to the
JavaScript above.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

IFACE = "Zotero object handed to extensions (bridge)"
CONNECTOR = "Connector HTTP server"
# family id: (route, what it is, writes, {release: [(file under chrome/content/zotero/xpcom, regex of the line a function starts at)]})
D = {"1.0.0": "data_access.js", "3.0.8": "data/item.js"}
FAMILIES: dict[str, dict[str, Any]] = {
    "items": {
        "route": "POST /bridge/items",
        "what": "Make an item, change its fields and creators, move it under another item, or erase it: new Zotero.Item(type), "
                "setField, setCreator, setSource, save, erase.",
        "code": {
            "1.0.0": [("data_access.js", r"^Zotero\.Item\.prototype\.setCreator ="), ("data_access.js", r"^Zotero\.Item\.prototype\.setField ="),
                      ("data_access.js", r"^Zotero\.Item\.prototype\.save ="), ("data_access.js", r"^Zotero\.Item\.prototype\.setSource ="),
                      ("data_access.js", r"^Zotero\.Item\.prototype\.erase =")],
            "3.0.8": [("data/item.js", r"^Zotero\.Item\.prototype\.setCreator ="), ("data/item.js", r"^Zotero\.Item\.prototype\.setField ="),
                      ("data/item.js", r"^Zotero\.Item\.prototype\.save ="), ("data/item.js", r"^Zotero\.Item\.prototype\.setSource ="),
                      ("data/item.js", r"^Zotero\.Item\.prototype\.erase =")]}},
    "notes": {
        "route": "POST /bridge/notes",
        "what": "Make a note (an item of type note, alone or under an item) or change its text: new Zotero.Item('note'), setNote, "
                "setSource, save.",
        "code": {"1.0.0": [("data_access.js", r"^Zotero\.Notes = new function"), ("data_access.js", r"^Zotero\.Item\.prototype\.setNote =")],
                 "3.0.8": [("data/notes.js", r"^Zotero\.Notes = new function"), ("data/item.js", r"^Zotero\.Item\.prototype\.setNote =")]}},
    "collections": {
        "route": "POST /bridge/collections",
        "what": "Make, rename, move or erase a collection, and put items in it or take them out: new Zotero.Collection, save, "
                "rename, addItem, removeItem, erase.",
        "code": {"1.0.0": [("data_access.js", r"^Zotero\.Collection\.prototype\.rename ="), ("data_access.js", r"^Zotero\.Collection\.prototype\.addItem ="),
                           ("data_access.js", r"^Zotero\.Collection\.prototype\.removeItem ="), ("data_access.js", r"^Zotero\.Collection\.prototype\.erase ="),
                           ("data_access.js", r"^Zotero\.Collections = new function")],
                 "3.0.8": [("data/collection.js", r"^Zotero\.Collection\.prototype\.save ="), ("data/collection.js", r"^Zotero\.Collection\.prototype\.addItem ="),
                           ("data/collection.js", r"^Zotero\.Collection\.prototype\.removeItem ="), ("data/collection.js", r"^Zotero\.Collection\.prototype\.erase =")]}},
    "tags": {
        "route": "POST /bridge/tags",
        "what": "Tag an item, take a tag off it, rename or erase a tag everywhere: Item.addTag, Item.removeTag, Zotero.Tags.rename, "
                "Zotero.Tags.erase.",
        "code": {"1.0.0": [("data_access.js", r"^Zotero\.Item\.prototype\.addTag ="), ("data_access.js", r"^Zotero\.Item\.prototype\.removeTag ="),
                           ("data_access.js", r"^Zotero\.Tags = new function")],
                 "3.0.8": [("data/item.js", r"^Zotero\.Item\.prototype\.addTag ="), ("data/item.js", r"^Zotero\.Item\.prototype\.removeTag ="),
                           ("data/tags.js", r"^Zotero\.Tags = new function")]}},
    "relations": {
        "route": "POST /bridge/relations",
        "what": "Relate two items: Item.addRelatedItem and removeRelatedItem (3.0.8), addSeeAlso and removeSeeAlso (1.0.0).",
        "code": {"1.0.0": [("data_access.js", r"^Zotero\.Item\.prototype\.addSeeAlso ="), ("data_access.js", r"^Zotero\.Item\.prototype\.removeSeeAlso =")],
                 "3.0.8": [("data/item.js", r"^Zotero\.Item\.prototype\.addRelatedItem ="), ("data/item.js", r"^Zotero\.Item\.prototype\.removeRelatedItem =")]}},
    "searches": {
        "route": "POST /bridge/searches",
        "what": "Make, change or erase a saved search: new Zotero.Search, setName, addCondition, save, Zotero.Searches.erase.",
        "code": {"1.0.0": [("search.js", r"^Zotero\.Search\.prototype\.setName ="), ("search.js", r"^Zotero\.Search\.prototype\.addCondition ="),
                           ("search.js", r"^Zotero\.Search\.prototype\.save =")],
                 "3.0.8": [("search.js", r"^Zotero\.Search\.prototype\.setName ="), ("search.js", r"^Zotero\.Search\.prototype\.addCondition ="),
                           ("search.js", r"^Zotero\.Search\.prototype\.save =")]}},
    "attachments": {
        "route": "POST /bridge/attachments",
        "what": "Add an attachment item to an item: a link to a web address, or a file copied into the library's storage folder "
                "(Zotero.Attachments).",
        "code": {"1.0.0": [("attachments.js", r"^Zotero\.Attachments = new function")], "3.0.8": [("attachments.js", r"^Zotero\.Attachments = new function")]}},
    "annotations": {
        "route": "POST /bridge/annotations",
        "what": "Annotate and highlight a saved web page snapshot (Zotero.Annotations, Zotero.Highlight).",
        "code": {"1.0.0": [("annotate.js", r"^Zotero\.Annotations\.prototype\.save ="), ("annotate.js", r"^Zotero\.Highlight\.prototype\.save =")],
                 "3.0.8": [("annotate.js", r"^Zotero\.Annotations\.prototype\.save ="), ("annotate.js", r"^Zotero\.Highlight\.prototype\.save =")]}},
    "trash": {
        "route": "POST /bridge/trash",
        "what": "Move items to the trash, restore them, or empty the trash: Zotero.Items.trash, Item.deleted, Zotero.Items.emptyTrash.",
        "code": {"3.0.8": [("data/items.js", r"^\s*this\.trash = function"), ("data/items.js", r"^\s*this\.emptyTrash = function")]}},
    "import": {
        "route": "POST /bridge/import",
        "what": "Import items from text (RIS, BibTeX) with the release's import translators: Zotero.Translate.Import, setString, "
                "setTranslator, translate.",
        "code": {"1.0.0": [("translate.js", r"^Zotero\.Translate\.init =")], "3.0.8": [("translation/translate.js", r"^Zotero\.Translate\.Import =")]}},
}
READS = {
    "route": "GET /bridge/read",
    "what": "Read anything the Zotero object holds: items and their fields, creators, tags, notes, collections, saved searches, the "
            "database (Zotero.DB.query).",
}
CONNECTOR_WRITES = [  # 3.0.8's connector HTTP server (server_connector.js): the routes that write
    ("saveItems", "Save items sent as JSON into the library, as the browser connector does (pref extensions.zotero.httpServer.enabled)."),
    ("saveSnapshot", "Save a web page's address and title as a snapshot item."),
]
NOT_HEADLESS = [
    ("Word processor integration", "the commands need a word processor plug-in installed in the browser; none is here"),
    ("zotero:// protocol pages (report, timeline, attachment, select, fullscreen)", "they are pages of the browser; a call reads the same data through the JavaScript above"),
    ("Translators that read the web (savePage, web translators)", "the container reaches no network, so a page cannot be fetched"),
    ("Instance IPC pipes and command-line flags", "they pass messages between browser processes; no data is read or written through them"),
    ("Autocomplete search component", "it answers a text box of the browser's window; the same rows are read with Zotero.DB.query"),
]


def excerpt(source: Path, file: str, pattern: str, lines: int = 140) -> dict[str, str] | None:
    path = source / "chrome" / "content" / "zotero" / "xpcom" / file
    text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, line in enumerate(text):
        if re.search(pattern, line):
            return {"label": f"{file}:{line.strip()[:70]}", "lang": "javascript", "text": "\n".join(text[i:i + lines])}
    return None


def operations(tag: str, source: Path) -> dict[str, Any]:
    writes, reads, skipped = [], [], []
    for name, fam in FAMILIES.items():
        parts_for = fam["code"].get(tag)
        if not parts_for:
            skipped.append(name)
            continue
        parts = [e for f, pat in parts_for if (e := excerpt(source, f, pat))]
        writes.append({"id": f"bridge.{name}", "op": fam["route"], "interface": IFACE, "parameters": [], "action": "POST",
                       "fields": ["code", "args"], "writes": True, "what": fam["what"], "code": parts})
    if tag == "3.0.8":
        for name, what in CONNECTOR_WRITES:
            parts = [e for e in [excerpt(source, "server_connector.js", rf"^Zotero\.Server\.Connector\.{name[0].upper()}{name[1:]}\b", 80)] if e]
            writes.append({"id": f"connector.{name}", "op": f"POST /connector/{name}", "interface": CONNECTOR, "parameters": [],
                           "action": "POST", "fields": [], "writes": True, "what": what, "code": parts})
    reads.append({"id": "bridge.read", "op": READS["route"], "interface": IFACE, "parameters": [], "action": "GET",
                  "fields": ["code", "args"], "writes": False, "what": READS["what"], "code": []})
    not_headless = [{"op": op, "interface": "other", "reason": why} for op, why in NOT_HEADLESS]
    return {"writes": writes, "reads": reads, "not_headless": not_headless, "skipped_families": skipped}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("release", choices=("1.0.0", "3.0.8"))
    ap.add_argument("--out", type=Path, help="write the files here instead of as a run of step 4")
    a = ap.parse_args(argv)
    from port import Config  # noqa: PLC0415
    cfg = Config.load(HERE / a.release / "app.json")
    got = operations(a.release, Path(cfg.source))
    files = {f"{cfg.version}.operations.json": got["writes"], f"{cfg.version}.reads.json": got["reads"],
             f"{cfg.version}.not_headless.json": got["not_headless"]}

    def write(folder: Path) -> None:
        for name, items in files.items():
            (folder / name).write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        write(a.out)
        where = a.out
    else:
        with cfg.open_run("step4", "operations") as run:
            write(run.folder)
            where = run.folder
    print(f"Zotero {a.release}: {len(got['writes'])} write operations, {len(got['reads'])} reads, "
          f"{len(got['not_headless'])} not runnable headless -> {where}")
    for o in got["writes"]:
        print(f"  write {o['id']}: {o['op']} ({len(o['code'])} code parts)")
    print("families the release lacks:", got["skipped_families"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
