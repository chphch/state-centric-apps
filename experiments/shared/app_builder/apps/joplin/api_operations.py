"""Joplin's interfaces, for step 4's cases (../../case_writer.py), step 1's runs of the original app and the API agent of
the first experiment: every operation the release opens to other programs that runs headless, read from the release's
own code at its commit (the clone app.json names), and cross-checked against the operation lists the API judgments read
(experiments/story_support/inputs/joplin/releases/<tag>/api/operations.jsonl). It is a run of step 4 (../../runs.py)
that writes three files:

    <version>.operations.json   the writes; case_writer.py writes one case for each
    <version>.reads.json        the reads
    <version>.not_headless.json what cannot run headless, each with the reason

    [{"id": "rest.notes.post", "op": "POST /notes", "interface": "Data REST API", "parameters": [], "action": "POST",
      "fields": [...], "story_support": ["O0004"], "code": [{"label": "...", "lang": "typescript", "text": "<source>"}]},
     {"id": "cli.mkbook", "op": "CLI mkbook", "interface": "joplin command line", "usage": "mkbook <new-notebook>",
      "parameters": ["new-notebook"], "options": [...], "action": "CLI", ...}, ...]

    python3 -I api_operations.py v1.4.10 | v0.10.65 [--out DIR]      (on casablanca; --out writes there, not as a run)

What counts as the API: what a program other than the app's own screens can call on a device. Two interfaces run headless
here (the environment's container, joplin_env.py):
  - the Data REST API (v1.4.10: `joplin server start`, services/rest/Api.ts and routes/*.ts). Its routes are a fixed
    table here (REST), each checked against the source (the route's file holds the marker that shows the route is
    handled), because the routes are `if (method && id && link)` branches rather than a table the code can list. The
    fields of a write are the model's columns (the mirror's db_columns.json) without the properties the route refuses
    (utils/readonlyProperties.ts), plus the extra fields notes.ts reads.
  - the terminal app's command line (`joplin <command>`, app-cli/app/command-*.js; v0.10.65: CliClient/app). Each
    command file is read statically (usage(), description(), options(), compatibleUis(), enabled()); a command writes
    when its code saves, deletes or sets (WRITE_MARKERS). A command's call is {"args": [...], "options": [...]}
    (adapter.py).
What does not run headless is listed with its reason (not_headless.json), not dropped: the plugin API, the plugin content
scripts, the Android share target and alarm receivers, the Electron debugging port and the terminal UI's link server
belong to the desktop and mobile apps or to the interactive terminal UI; of the command line, the commands the release
allows only in its terminal UI, `edit` (it waits for an editor), `sync` (a sync target and the network), and, at
v0.10.65, every command that takes a note (the release's one-shot mode has no selected notebook, and a note can be named
only inside one: app.js loadItems throws "No notebook has been specified.").

The story_support rows (the operations the API judgments read) are matched to what is found here by the REST route or
the command name; a row that matches neither a runnable operation nor an interface above, and an operation here that no
row names, are printed, so a gap between the judged description and the code shows.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
for p in (str(HERE), str(HERE.parent.parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

STORY_SUPPORT = HERE.parents[3] / "story_support" / "inputs" / "joplin" / "releases"
CLI_DIR = {"v0.10.65": "CliClient/app", "v1.4.10": "packages/app-cli/app"}
REST_DIR = "packages/lib/services/rest"
REST_IFACE, CLI_IFACE = "Data REST API (Web Clipper service)", "joplin command line"
WRITE_MARKERS = re.compile(r"\.save\(|\.delete\(|\.batchDelete\(|\.addNote\(|\.removeNote\(|setValue\(|"
                           r"\.setNoteTagsByTitles\(|\.moveToFolder\(|\.updateGeolocation\(|createResourceFromPath|"
                           r"\.setEnabled|\.deleteFile|fsDriver\(\)\.(?:write|remove|copy|move)|attachFileToNote|\.import\(|"
                           r"CommandDone|switchCurrentFolder|writeFileSync")

# The routes of the Data REST API: (method, path, writes, [(file under REST_DIR, text that shows the route is handled)]).
READONLY = ["created_time", "updated_time", "encryption_blob_encrypted", "encryption_applied", "encryption_cipher_text"]
DEFAULT = "utils/defaultAction.ts"


def _model(resource: str, **own: tuple[str, str]) -> list[tuple[str, str, bool, list[tuple[str, str]]]]:
    """The five routes of a model, handled by utils/defaultAction.ts unless `own` names the route's own file and
    marker (keys: list, post, put)."""
    base = f"/{resource}"
    return [("GET", base, False, [own.get("list", (DEFAULT, "paginatedResults(modelType, request)"))]),
            ("POST", base, True, [own.get("post", (DEFAULT, "RequestMethod.POST"))]),
            ("GET", base + "/{id}", False, [(DEFAULT, "getOneModel({")]),
            ("PUT", base + "/{id}", True, [own.get("put", (DEFAULT, "request.method === 'PUT' && id"))]),
            ("DELETE", base + "/{id}", True, [(DEFAULT, "request.method === 'DELETE' && id")])]


REST: list[tuple[str, str, bool, list[tuple[str, str]]]] = [
    ("GET", "/ping", False, [("routes/ping.ts", "JoplinClipperServer")]),
    *_model("folders", list=("routes/folders.ts", "request.method === 'GET' && !id")),
    ("GET", "/folders/{id}/notes", False, [("routes/folders.ts", "link === 'notes'")]),
    *_model("notes", post=("routes/notes.ts", "request.method === RequestMethod.POST"),
            put=("routes/notes.ts", "request.method === 'PUT'")),
    ("GET", "/notes/{id}/tags", False, [("routes/notes.ts", "link === 'tags'")]),
    ("GET", "/notes/{id}/resources", False, [("routes/notes.ts", "link === 'resources'")]),
    *_model("tags"),
    ("GET", "/tags/{id}/notes", False, [("routes/tags.ts", "request.method === 'GET'")]),
    ("POST", "/tags/{id}/notes", True, [("routes/tags.ts", "Tag.addNote(tag.id, note.id)")]),
    ("DELETE", "/tags/{id}/notes/{noteId}", True, [("routes/tags.ts", "Tag.removeNote(tag.id, noteId)")]),
    *_model("resources", post=("routes/resources.ts", "Resource cannot be created without a file")),
    ("GET", "/resources/{id}/file", False, [("routes/resources.ts", "link === 'file'")]),
    ("GET", "/resources/{id}/notes", False, [("routes/resources.ts", "link === 'notes'")]),
    *_model("master_keys"),
    ("GET", "/search", False, [("routes/search.ts", "Missing \"query\" parameter")]),
]
RESOURCE_FILES = {"folders": "routes/folders.ts", "notes": "routes/notes.ts", "tags": "routes/tags.ts",
                  "resources": "routes/resources.ts", "master_keys": "routes/master_keys.ts"}
TABLE = {"folders": "folders", "notes": "notes", "tags": "tags", "resources": "resources", "master_keys": "master_keys"}
# fields notes.ts reads from a POST/PUT body beyond the model's columns (requestNoteToNote and the PUT/POST branches)
NOTE_EXTRAS = ["body_html", "base_url", "convert_to", "stylesheets", "anchor_names", "image_data_url", "crop_rect", "tags"]
# the columns requestNoteToNote copies from a POST /notes body (notes.ts); a body's other columns are dropped
NOTE_POST_FIELDS = ["id", "title", "body", "parent_id", "source_url", "author", "user_updated_time", "user_created_time",
                    "is_todo", "markup_language", "longitude", "latitude", "altitude"]
NOT_HEADLESS_REST = [
    ("POST", "/services/{name}", "no: the action API (`Api.action_services`) is given by the desktop app "
                                 "(actionApi.desktop.ts); the command line's server has none and answers 404 "
                                 "\"No action API has been setup!\""),
]

# Per command, how it is called headless when the generic reading above is not enough: (release or "*", command) ->
# ("no" | "partly" | "environment", reason).
NOTES: dict[tuple[str, str], tuple[str, str]] = {
    ("*", "edit"): ("no", "starts the editor of the `editor` setting or $EDITOR on a temporary file and waits for the "
                          "editor to end: no editor program runs in the container"),
    ("*", "sync"): ("no", "needs a sync target and the network; the environment's containers resolve no name"),
    ("*", "server"): ("environment", "`server start` is what joplin_env.py runs to give the REST API; `stop` and "
                                     "`status` change nothing of the app's state"),
    ("*", "exit"): ("no", "closes the terminal UI"),
    ("*", "search"): ("no", "searches inside the terminal UI"),
    ("v0.10.65", "tag"): ("partly", "`tag list` runs; `tag add` and `tag remove` load a note, which the one-shot "
                                    "mode cannot name without a notebook"),
    ("v0.10.65", "ren"): ("partly", "a notebook can be renamed; a note cannot (no notebook)"),
    ("v0.10.65", "ls"): ("partly", "`ls /` lists the notebooks; a note listing needs a notebook"),
    ("v0.10.65", "export"): ("partly", "the whole database exports; `--note` and `--notebook` name items, a note only "
                                       "inside a notebook"),
}
# At v0.10.65 these commands load a note through app().loadItem(TYPE_NOTE, ...), which throws without a notebook
NOTE_LOADERS = re.compile(r"loadItem\(\s*BaseModel\.TYPE_NOTE|guessTypeAndLoadItem|loadItems\(\s*BaseModel\.TYPE_NOTE|"
                          r"currentFolder\(\)|CommandDone")


def git_show(source: Path, commit: str, path: str) -> str:
    return subprocess.run(["git", "-C", str(source), "show", f"{commit}:{path}"], capture_output=True, text=True,
                          check=True).stdout


def git_list(source: Path, commit: str, folder: str) -> list[str]:
    out = subprocess.run(["git", "-C", str(source), "ls-tree", "--name-only", commit, folder + "/"],
                         capture_output=True, text=True, check=True).stdout
    return [line.rsplit("/", 1)[1] for line in out.splitlines()]


def string_of(text: str, name: str) -> str | None:
    """The string a method `name() { return ...; }` returns: a literal, optionally wrapped by _(...), joined when it
    is a concatenation."""
    m = re.search(rf"\b{name}\(\)\s*\{{\s*return\s+(.*?);\s*\}}", text, re.S)
    if not m:
        return None
    parts = re.findall(r"(['\"`])((?:\\.|(?!\1).)*)\1", m.group(1), re.S)
    return "".join(p[1] for p in parts) if parts else m.group(1).strip()


def cli_command(name: str, text: str) -> dict[str, Any]:
    usage = string_of(text, "usage") or name
    options = []
    m = re.search(r"\boptions\(\)\s*\{\s*return\s*\[(.*?)\];\s*\}", text, re.S)
    if m:
        options = [{"flags": a, "description": b} for a, b in
                   re.findall(r"\[\s*['\"`]([^'\"`]+)['\"`]\s*,\s*(?:_\()?\s*['\"`]([^'\"`]*)['\"`]", m.group(1))]
    uis = re.search(r"\bcompatibleUis\(\)\s*\{\s*return\s*\[(.*?)\]", text, re.S)
    return {"name": name, "usage": usage, "description": string_of(text, "description") or "",
            "options": options, "parameters": re.findall(r"[<\[]([a-z-]+)[>\]]", usage),
            "compatible_uis": re.findall(r"['\"](\w+)['\"]", uis.group(1)) if uis else None,
            "enabled": not re.search(r"\benabled\(\)\s*\{\s*return\s+false", text),
            "writes": bool(WRITE_MARKERS.search(text)), "loads_note": bool(NOTE_LOADERS.search(text))}


def rest_operations(source: Path, commit: str, columns: dict[str, list[str]]) -> tuple[list, list]:
    """(runnable operations, not runnable) of the Data REST API, each route checked against its file."""
    runnable, not_headless = [], []
    router = git_show(source, commit, f"{REST_DIR}/Api.ts")
    for resource in RESOURCE_FILES:
        if not re.search(rf"\b{resource}: route_{resource}\b", router):
            raise SystemExit(f"api_operations.py: Api.ts at {commit} does not route /{resource}")
    files: dict[str, str] = {}
    for method, path, writes, needs in REST:
        for f, marker in needs:
            files.setdefault(f, git_show(source, commit, f"{REST_DIR}/{f}"))
            if marker not in files[f]:
                raise SystemExit(f"api_operations.py: {f} at {commit} no longer holds {marker!r} ({method} {path})")
        resource = path.strip("/").split("/")[0]
        params = re.findall(r"\{(\w+)\}", path)
        entry = {"id": "rest." + re.sub(r"\W+", "_", path.strip("/").replace("{", "").replace("}", "")) + "."
                 + method.lower(), "op": f"{method} {path}", "interface": REST_IFACE, "parameters": params,
                 "action": method, "writes": writes}
        if resource in TABLE and writes and method in ("POST", "PUT") and len(params) == len(path.split("/")) - 2 \
                and path.count("/") <= 2:
            readonly = [x for x in READONLY + (["id"] if method == "PUT" else [])]
            entry["fields"] = [c for c in columns.get(TABLE[resource], []) if c not in readonly] + \
                (NOTE_EXTRAS if resource == "notes" else [])
            if (method, path) == ("POST", "/notes"):  # requestNoteToNote copies only these; the others are dropped
                entry["fields"] = [f for f in entry["fields"] if f in NOTE_POST_FIELDS or f in NOTE_EXTRAS]
        if resource == "resources" and method == "POST" and path == "/resources":
            entry["fields"] = ["data (the file, multipart/form-data field `data`)", "props (JSON of the resource's fields)"]
        entry["code"] = [{"label": f"{REST_DIR}/{f}", "lang": "typescript", "text": files[f]} for f, _ in needs]
        runnable.append(entry)
    for method, path, reason in NOT_HEADLESS_REST:
        not_headless.append({"op": f"{method} {path}", "interface": REST_IFACE, "reason": reason})
    return runnable, not_headless


def cli_operations(tag: str, source: Path, commit: str) -> tuple[list, list, list]:
    """(runnable operations, not runnable, the commands as read) of the command line."""
    folder = CLI_DIR[tag]
    commands = []
    for f in sorted(git_list(source, commit, folder)):
        m = re.fullmatch(r"command-(.+)\.js", f)
        if m:
            commands.append(cli_command(m.group(1), git_show(source, commit, f"{folder}/{f}")))
    runnable, not_headless = [], []
    for c in commands:
        name = c["name"]
        note = NOTES.get((tag, name)) or NOTES.get(("*", name))
        verdict, reason = (note or ("yes", ""))
        if c["compatible_uis"] is not None and "cli" not in c["compatible_uis"]:
            verdict, reason = "no", f"the release allows it only in the terminal UI (compatibleUis: {c['compatible_uis']})"
        elif tag == "v0.10.65" and c["loads_note"] and verdict == "yes":
            verdict, reason = "no", ("it works on a note or the current notebook, which the one-shot mode has none of "
                                     "(app.js loadItems: \"No notebook has been specified.\")")
        entry = {"id": f"cli.{name}", "op": f"CLI {name}", "interface": CLI_IFACE, "usage": c["usage"],
                 "description": c["description"], "parameters": c["parameters"], "options": c["options"],
                 "action": "CLI", "writes": c["writes"], "headless": verdict}
        if (tag, name) == ("v0.10.65", "tag"):  # only `tag list` runs there, and it reads: no write case can be made
            entry["writes"] = False
        if verdict == "no":
            not_headless.append({"op": entry["op"], "interface": CLI_IFACE, "reason": reason})
            continue
        if reason:
            entry["headless_note"] = reason
        entry["code"] = [{"label": f"{folder}/command-{name}.js", "lang": "javascript",
                          "text": git_show(source, commit, f"{folder}/command-{name}.js")}]
        runnable.append(entry)
    return runnable, not_headless, commands


# What the story_support rows name, by interface: an interface that does not run headless, by its name's start
NOT_HEADLESS_INTERFACES = [
    ("Plugin API", "desktop plugins: the plugin runner is an Electron window of the desktop app (PluginRunner.ts); "
                   "the command line and the server load no plugins"),
    ("Plugin content scripts", "run inside the desktop app's renderer"),
    ("Android share target", "an Android intent of the mobile app"),
    ("Android alarm-notification", "Android broadcast receivers of the mobile app"),
    ("Alarm-notification broadcast", "Android broadcast receivers of the mobile app"),
    ("Electron remote debugging", "the desktop app's Electron debugging port"),
    ("CLI terminal-UI link/resource", "the interactive terminal UI's own link server (app-gui.js setupResourceServer), "
                                      "started only while the UI runs"),
]


def match_rows(tag: str, runnable: list[dict[str, Any]], not_headless: list[dict[str, Any]]) -> dict[str, Any]:
    """Match the story_support rows to the operations above. A runnable operation gets the ids of the rows that name
    it; a row of an interface that does not run headless goes to the not-runnable list; the rest is reported."""
    rows = [json.loads(x) for x in (STORY_SUPPORT / tag / "api" / "operations.jsonl").read_text(encoding="utf-8").splitlines()
            if x.strip()]
    by_op = {e["op"]: e for e in runnable}
    cli_by_name = {e["op"][4:]: e for e in runnable if e["op"].startswith("CLI ")}
    refused_cli = {e["op"][4:] for e in not_headless if e["op"].startswith("CLI ")}
    unmatched, gone = [], []
    for r in rows:
        iface, name = r.get("interface", ""), r.get("name", "")
        ident = r.get("id")
        skip = next((why for prefix, why in NOT_HEADLESS_INTERFACES if iface.startswith(prefix)), None)
        if skip:
            not_headless.append({"op": f"{ident}: {name}", "interface": iface, "reason": skip, "story_support": ident})
            continue
        if name.startswith("POST /services/"):  # the action API's calls: one entry, with the rows that name them
            service = next(e for e in not_headless if e["op"] == "POST /services/{name}")
            service.setdefault("story_support", []).append(ident)
            continue
        m = re.match(r"^(GET|POST|PUT|PATCH|DELETE)\s+(/\S*)", name)
        if m:
            op = f"{m.group(1)} " + re.sub(r":(\w+)", r"{\1}", m.group(2)).rstrip(",")
            if op in by_op:
                by_op[op].setdefault("story_support", []).append(ident)
            else:
                unmatched.append({"story_support": ident, "interface": iface, "name": name})
            continue
        word = re.split(r"[\s(<\[]", name.strip(), 1)[0] if name.strip() else ""
        cmd = word if word in cli_by_name or word in refused_cli else None
        if cmd is None:
            cmd = next((w for w in re.findall(r"\bjoplin(?:\s+\[[^\]]*\])*\s+(?:\[[^\]]*\]\s+)*([a-z][a-z0-9-]*)", r.get("how", ""))
                        if w in cli_by_name or w in refused_cli), None)
        if cmd in cli_by_name:
            cli_by_name[cmd].setdefault("story_support", []).append(ident)
        elif cmd in refused_cli:
            pass  # listed already with its reason
        else:
            unmatched.append({"story_support": ident, "interface": iface, "name": name})
    for e in runnable:
        if "story_support" not in e:
            gone.append(e["op"])
    return {"rows": len(rows), "unmatched_rows": unmatched, "operations_no_row_names": gone}


def operations(tag: str, source: Path, commit: str, columns: dict[str, list[str]]) -> dict[str, Any]:
    runnable, not_headless = [], []
    if tag == "v1.4.10":
        r, n = rest_operations(source, commit, columns)
        runnable += r
        not_headless += n
    r, n, _commands = cli_operations(tag, source, commit)
    runnable += r
    not_headless += n
    ids = [o["id"] for o in runnable]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise SystemExit(f"api_operations.py: ids that are not unique: {dup}")
    check = match_rows(tag, runnable, not_headless)
    writes = [o for o in runnable if o["writes"]]
    reads = [o for o in runnable if not o["writes"]]
    return {"writes": writes, "reads": reads, "not_headless": not_headless, "check": check}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("release", choices=sorted(CLI_DIR))
    ap.add_argument("--out", type=Path, help="write the files here instead of as a run of step 4")
    a = ap.parse_args(argv)
    from port import Config  # noqa: PLC0415
    cfg = Config.load(HERE / a.release / "app.json")
    columns = json.loads((HERE / a.release / "db_columns.json").read_text(encoding="utf-8"))
    got = operations(a.release, cfg.source, cfg.commit, columns)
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
    print(f"Joplin {a.release}: {len(got['writes'])} write operations, {len(got['reads'])} reads, "
          f"{len(got['not_headless'])} not runnable headless -> {where}")
    for o in got["writes"]:
        print(f"  write {o['id']}: {o['op']}")
    for o in got["not_headless"]:
        print(f"  not headless {o['op']} ({o['interface'][:40]}): {o['reason'][:110]}")
    print("story_support rows:", got["check"]["rows"], "; rows matching no operation:",
          json.dumps(got["check"]["unmatched_rows"], ensure_ascii=False)[:1500])
    print("operations here that no row names:", got["check"]["operations_no_row_names"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
