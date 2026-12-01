"""Zotero's sources for the two measured releases, on casablanca under $ZOTERO_ROOT (default
/data/users/hyunwoojung/app-builder/zotero):

    python3 -I prepare_src.py

    src/zotero/    a clone of github.com/zotero/zotero
    src/3.0.8/     the tag's tree (commit 6586d309) with its three submodules (translators, bundled styles, CSL locales)
                   at the commits the tag pins, and PATCHES applied; the tree is a source checkout Firefox loads as an extension
    src/1.0.0/     the tag's tree (commit 5abb2614), as it is
    src/repo-<tag>/ a clone of src/zotero checked out at the tag's commit, which is what app.json's `source` names: port.py
                   (step 1) clones its source and takes the clone's HEAD, and src/zotero's own HEAD (the project's main)
                   does not check out
    src/1.0.0-ff12/ 1.0.0 as Firefox 12 can run it: the release was written for Firefox 2 and Firefox 4 removed some of
                   what it calls. The changes are listed in COMPAT below; no behaviour of Zotero is changed, and the
                   copy is made from the pristine tree by this script alone.

The tags' commits are those of story_support/inputs/zotero/versions.json.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("ZOTERO_ROOT", "/data/users/hyunwoojung/app-builder/zotero"))
SRC = ROOT / "src"
COMMITS = {"1.0.0": "5abb2614e8d28da1ed6dbfd2092a1d750ea98b97", "3.0.8": "6586d309444fd7661d9e7693884a87cbeeb31344"}
SUBMODULES = {  # path in the 3.0.8 tree: (repository, commit pinned by the tag)
    "translators": ("zotero/translators", "cda5ac5ef0f6c59d359e49d61fb8846c859ef6c0"),
    "styles": ("zotero/bundled-styles", "1e8b58267ae7e6025e2f3bd5c0d55f73a37f30f3"),
    "chrome/content/zotero/locale/csl": ("citation-style-language/locales", "1e4594c2bf0af2b716d7279b8619de961ad832e1"),
}

# What Firefox 12 needs of 1.0.0 (file, what is replaced, with what). Each is a call to something Firefox 4 removed or
# changed, or the registration Firefox 4 requires of a component.
COMPAT = [
    ("install.rdf", "<em:maxVersion>2.0.0.*</em:maxVersion>", "<em:maxVersion>15.*</em:maxVersion>"),  # the Firefox versions it installs in
    # nsIExtensionManager (the Extension Manager service) is gone: apps/zotero/bridge/components/em-shim.js answers
    # the two calls Zotero 1.0.0 makes of it (its own version and install folder), through wrappedJSObject.
    ("chrome/content/zotero/xpcom/zotero.js", "getService(Components.interfaces.nsIExtensionManager)", "getService(Components.interfaces.nsISupports).wrappedJSObject"),
    ("chrome/content/zotero/xpcom/schema.js", "getService(Components.interfaces.nsIExtensionManager)", "getService(Components.interfaces.nsISupports).wrappedJSObject"),
    # nsIHttpProtocolHandler.language is gone: the locale is en-US, as on the measuring browser.
    ("chrome/content/zotero/xpcom/zotero.js", "ph.language", '"en-US"'),
    # A method of an XPCOM object cannot be called detached from it any more.
    ("chrome/content/zotero/xpcom/db.js", "return func(i);", "return func.call(statement, i);"),
]
# A bug of the original app that step 1's developer answers decided to fix (README §옮기기: the app is fixed and the port
# follows the fixed app; apps/zotero/PATCHES.md says what and why). (release, file, old, new)
PATCHES = [  # (tree under src/, file, old, new): 1.0.0 is patched in its Firefox-12 copy
    ("3.0.8", "chrome/content/zotero/xpcom/data/item.js",
     "Zotero.Item.prototype.removeCreator = function(orderIndex) {\n",
     "Zotero.Item.prototype.removeCreator = function(orderIndex) {\n\torderIndex = parseInt(orderIndex);  // patch: Creator.erase passes the position as a string\n"),
    ("1.0.0-ff12", "chrome/content/zotero/xpcom/data_access.js",
     "\t// FK check\n\tif (newItem) {\n",
     "\t// FK check\n\tif (sourceItemID && !newItem) {  // patch: a missing parent was not refused\n\t\tZotero.DB.rollbackTransaction();\n\t\tthrow (\"Cannot set \" + type + \" source to invalid item \" + sourceItemID);\n\t}\n\tif (newItem) {\n"),
    ("1.0.0-ff12", "chrome/content/zotero/xpcom/data_access.js",
     "if (value.match(/^[1-9]+[0-9]*$/)) {",
     "if ((value + '').match(/^[1-9]+[0-9]*$/)) {  // patch: a value that is a number threw"),
]
# Only the twin run's copy of the original app (src/<tree>-twin) has these. Condition 1's app and the pool use the trees above,
# which assign ids as Zotero does (1.0.0 at random, 3.0.8 the lowest unused). The port numbers a new row as the highest key plus
# one, and a child table refers to the key, so a twin run cannot line up the two copies' rows unless the original draws the same
# keys. Which key a row gets is not behaviour any rule or request depends on; the twin copy draws the next number.
TWIN_PATCHES = [
    ("3.0.8-twin", "chrome/content/zotero/xpcom/id.js",
     "\t\ttable = this.getTableName(table);\n\t\t\n\t\tswitch (table) {\n\t\t\t// Autoincrement tables",
     "\t\ttable = this.getTableName(table);\n\t\t\n\t\tif (table in {items:1, creators:1, creatorData:1, collections:1, savedSearches:1, tags:1, customItemTypes:1, customFields:1, itemDataValues:1}) {\n\t\t\treturn _getNext(table) || 1;  // patch: ids are the next number, as the port numbers them\n\t\t}\n\t\t\n\t\tswitch (table) {\n\t\t\t// Autoincrement tables"),
    ("1.0.0-ff12-twin", "chrome/content/zotero/xpcom/zotero.js",
     "\t\tvar sql = 'SELECT COUNT(*) FROM ' + table + ' WHERE ' + column + '=';\n",
     "\t\treturn (Zotero.DB.valueQuery('SELECT MAX(' + column + ') FROM ' + table) || 0) + 1;  // patch: ids are the next number, as the port numbers them\n\t\tvar sql = 'SELECT COUNT(*) FROM ' + table + ' WHERE ' + column + '=';\n"),
]
COMPONENTS = [  # Firefox 4+ loads a component's factory with NSGetFactory; 1.0.0 only has NSGetModule
    ("components/zotero-service.js", "ZoteroModule"),
    ("components/zotero-autocomplete.js", "ZoteroAutoCompleteModule"),
    ("components/zotero-protocol-handler.js", "ChromeExtensionModule"),
]
MANIFEST = """
component	{e4c61080-ec2d-11da-8ad9-0800200c9a66}			components/zotero-service.js
contract	@zotero.org/Zotero;1 							{e4c61080-ec2d-11da-8ad9-0800200c9a66}
component	{06a2ed11-d0a4-4ff0-a56f-a44545eee6ea}			components/zotero-autocomplete.js
contract	@mozilla.org/autocomplete/search;1?name=zotero 	{06a2ed11-d0a4-4ff0-a56f-a44545eee6ea}
component	{9BC3D762-9038-486A-9D70-C997AF848A7C}			components/zotero-protocol-handler.js
contract	@mozilla.org/network/protocol;1?name=zotero 	{9BC3D762-9038-486A-9D70-C997AF848A7C}
"""


def run(*cmd: str, cwd: Path | None = None) -> None:
    subprocess.run(cmd, cwd=cwd, check=True)


def export(tag: str) -> Path:
    dest = SRC / tag
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    arch = subprocess.run(["git", "-C", str(SRC / "zotero"), "archive", COMMITS[tag]], check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(dest)], input=arch, check=True)
    return dest


def patch(tag: str, rel: str, old: str, new: str) -> None:
    p = SRC / tag / rel
    text = p.read_text()
    if text.count(old) != 1:
        raise SystemExit(f"prepare_src.py: {tag}/{rel} has {text.count(old)} of the patch's text")
    p.write_text(text.replace(old, new))


def make_repo(tag: str) -> None:
    """src/repo-<tag>: a clone of src/zotero with the tag's commit checked out (detached)."""
    dest = SRC / f"repo-{tag}"
    if dest.exists():
        shutil.rmtree(dest)
    run("git", "clone", "--quiet", "--no-checkout", str(SRC / "zotero"), str(dest))
    run("git", "-c", "advice.detachedHead=false", "checkout", "--quiet", COMMITS[tag], cwd=dest)


def main() -> None:
    SRC.mkdir(parents=True, exist_ok=True)
    if not (SRC / "zotero" / ".git").exists():
        run("git", "clone", "-q", "--no-checkout", "https://github.com/zotero/zotero.git", str(SRC / "zotero"))
    tree = export("3.0.8")
    for path, (repo, commit) in SUBMODULES.items():
        work = SRC / ("sub_" + path.replace("/", "_"))
        if work.exists():
            shutil.rmtree(work)
        work.mkdir()
        run("git", "init", "-q", cwd=work)
        run("git", "remote", "add", "o", f"https://github.com/{repo}.git", cwd=work)
        run("git", "fetch", "-q", "--depth", "1", "o", commit, cwd=work)
        run("git", "checkout", "-q", "FETCH_HEAD", cwd=work)
        shutil.rmtree(work / ".git")
        target = tree / path
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(work, target)
        shutil.rmtree(work)
    for tag, rel, old, new in PATCHES:
        if tag == "3.0.8":
            patch(tag, rel, old, new)
    pristine = export("1.0.0")
    compat = SRC / "1.0.0-ff12"
    if compat.exists():
        shutil.rmtree(compat)
    shutil.copytree(pristine, compat)
    for rel, old, new in COMPAT:
        p = compat / rel
        text = p.read_text()
        if old not in text:
            raise SystemExit(f"prepare_src.py: {rel} has no {old!r}")
        p.write_text(text.replace(old, new))
    for rel, module in COMPONENTS:
        p = compat / rel
        p.write_text(p.read_text() + f"\nfunction NSGetFactory(cid) {{ return {module}.getClassObject(null, cid, Components.interfaces.nsIFactory); }}\n")
    with open(compat / "chrome.manifest", "a") as f:
        f.write(MANIFEST)
    for tag, rel, old, new in PATCHES:
        if tag == "3.0.8":
            continue
        patch(tag, rel, old, new)
    for tree in ("3.0.8", "1.0.0-ff12"):
        twin = SRC / f"{tree}-twin"
        if twin.exists():
            shutil.rmtree(twin)
        shutil.copytree(SRC / tree, twin)
    for tree, rel, old, new in TWIN_PATCHES:
        patch(tree, rel, old, new)
    for tag in COMMITS:
        make_repo(tag)
    print("ok:", ", ".join(sorted(p.name for p in SRC.iterdir())))


if __name__ == "__main__":
    sys.exit(main())
