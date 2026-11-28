"""A version of the app: everything that makes it behave, as plain data (README §이 문서에서 쓰는 말, 버그 없는 버전 and
버그가 든 버전). A bug is made by changing one part of a clean version; the coding agent edits the parts in its work
folder and the grader reads them back into a Version.

    schema      the state spec (state schema and state rules), one markdown text
    rules       the translated rules (format exoapp-compiled/2) as a dict: the SQL of each rule and the SQL functions
    doc         the state documentation the agent reads: {"usage": str, "tables": [{"name", "summary", "doc"}]}
    library     the server- and device-side code of the minimal code library, by name (text)
    initial     the start state's name (a database the backend can copy); a stale-row bug has its own
    meta        what the backend needs to build it and nothing this experiment reads (the app's folder, ...)
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import common

FILES = {"schema": "state_spec.md", "rules": "translated_rules.json", "doc": "state_documentation.json"}


@dataclass
class Version:
    name: str
    schema: str
    rules: dict[str, Any]
    doc: dict[str, Any]
    library: dict[str, str] = field(default_factory=dict)
    initial: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def copy(self, name: str) -> "Version":
        return Version(name, self.schema, copy.deepcopy(self.rules), copy.deepcopy(self.doc), dict(self.library),
                       self.initial, copy.deepcopy(self.meta))

    def digest(self) -> str:
        """What makes two versions the same app, whatever they are called."""
        return common.sha256_text(common.canonical({"schema": self.schema, "rules": self.rules, "doc": self.doc,
                                                    "library": self.library, "initial": self.initial}))

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / FILES["schema"]).write_text(self.schema, encoding="utf-8")
        common.write_json(folder / FILES["rules"], self.rules)
        common.write_json(folder / FILES["doc"], self.doc)
        for name, text in self.library.items():
            (folder / "library").mkdir(exist_ok=True)
            (folder / "library" / name).write_text(text, encoding="utf-8")
        common.write_json(folder / "version.json", {"name": self.name, "initial": self.initial, "meta": self.meta,
                                                    "digest": self.digest()})

    @classmethod
    def load(cls, folder: Path) -> "Version":
        info = common.read_json(folder / "version.json") if (folder / "version.json").exists() else {}
        library = {p.name: p.read_text(encoding="utf-8") for p in sorted((folder / "library").glob("*"))
                   if p.is_file()} if (folder / "library").is_dir() else {}
        return cls(info.get("name") or folder.name, (folder / FILES["schema"]).read_text(encoding="utf-8"),
                   common.read_json(folder / FILES["rules"]), common.read_json(folder / FILES["doc"]), library,
                   info.get("initial"), info.get("meta") or {})


_BASIS = re.compile(r" — basis: [^\n]*")
_LINE_ID = re.compile(r"^\s*- `([^`]+)`")


def without_basis(text: str) -> str:
    """The state spec without the basis of its sentences (` — basis: <path>#<name>`, the places in the original app's
    code that a port read each sentence from; ../shared/state_schema/README.md). The coding agent and the
    developer-role LLM read this copy (README §정할 것, @user 2026-11-28): the apps are open source, so a cited file
    leads the model to its memory of that code, which the experiment does not hand over."""
    return _BASIS.sub("", text)


def with_basis(edited: str, original: str) -> str:
    """`edited` (a copy that without_basis made, perhaps edited since) with the basis of `original` put back: a line
    left as it was gets its original line back, an edited line that starts with a sentence's id gets that sentence's
    basis, and a line that has a basis keeps it. A copy nobody edited comes back as `original`, byte for byte."""
    if edited == without_basis(original):
        return original
    full: dict[str, str] = {}
    by_id: dict[str, str] = {}
    for line in original.splitlines():
        m = _BASIS.search(line)
        if not m:
            continue
        full.setdefault(without_basis(line), line)
        i = _LINE_ID.match(line)
        if i:
            by_id.setdefault(i.group(1), m.group(0))
    out = []
    for line in edited.splitlines(keepends=True):
        body = line.rstrip("\n")
        end = line[len(body):]
        i = _LINE_ID.match(body)
        if _BASIS.search(body):
            out.append(line)
        elif body in full:
            out.append(full[body] + end)
        elif i and i.group(1) in by_id:
            out.append(body.rstrip() + by_id[i.group(1)] + end)
        else:
            out.append(line)
    return "".join(out)


def restamp(part: Any, old: str, new: str) -> Any:
    """`part` (the rules or the documentation) with a recorded schema_sha256 of the text `old` changed to that of
    `new`, so the files stay one app (exoapp/pg.py refuses rules translated from another text)."""
    if isinstance(part, dict) and part.get("schema_sha256") == common.sha256_text(old):
        part = dict(part, schema_sha256=common.sha256_text(new))
    return part


def for_agent(v: "Version") -> "Version":
    """The version as the coding agent and the developer-role LLM get it: the state spec without its basis."""
    out = v.copy(v.name)
    out.schema = without_basis(v.schema)
    out.rules, out.doc = restamp(out.rules, v.schema, out.schema), restamp(out.doc, v.schema, out.schema)
    return out


def doc_items(doc: dict[str, Any]) -> list[dict[str, str]]:
    """The items of the state documentation a bug can sit in: each line of a table's section that describes a column,
    a permitted write or a rule (a table row or a bullet). Their ids are `<table>#<line number in the section>`."""
    out = []
    for t in doc.get("tables", []):
        for i, line in enumerate(str(t.get("doc", "")).splitlines()):
            s = line.strip()
            if s.startswith("|") and not set(s) <= set("|-: ") or s.startswith(("- ", "* ")):
                out.append({"id": f"{t['name']}#{i}", "table": t["name"], "line": i, "text": line})
    return out


def set_doc_item(doc: dict[str, Any], item_id: str, text: str | None) -> dict[str, Any]:
    """The documentation with one item replaced by `text` (None removes it)."""
    new = copy.deepcopy(doc)
    table, _, n = item_id.rpartition("#")
    for t in new["tables"]:
        if t["name"] == table:
            lines = str(t["doc"]).splitlines()
            if text is None:
                del lines[int(n)]
            else:
                lines[int(n)] = text
            old_block, t["doc"] = t["doc"], "\n".join(lines)
            if isinstance(new.get("markdown"), str):  # the same text as the one document the process reads
                new["markdown"] = new["markdown"].replace(old_block, t["doc"], 1)
            return new
    raise KeyError(item_id)


def doc_place(item: dict[str, str]) -> str:
    """The place the debugging process names for a documentation item (../shared/debugging/README.md, §신고와 진단서의 형식):
    what the item explains: `<app>.<table>.<column>` for a column's row, the rule's name for a line about a rule, else
    `<app>.<table>`. `item` is one of doc_items."""
    import re
    table = item["table"]
    m = re.match(r"\s*\|\s*`(\w+)`", item["text"])
    if m:
        return f"{table}.{m.group(1)}"
    r = re.search(r"`(\w+\.[ATS]\d+)`", item["text"])
    return r.group(1) if r else table


def place_of(spot: dict[str, Any], version: "Version") -> str | None:
    """The name of a bug's place as the debugging process and the coding agent give it (a rule's name, a library code's
    name, `<app>.<table>.<column>`)."""
    import re
    t = spot["type"]
    if t == "state documentation":
        item = next(d for d in doc_items(version.doc) if d["id"] == spot["id"])
        return doc_place(item)
    if t == "state schema":
        app = (re.search(r"(?m)^## (\w+)\.", version.schema) or [0, ""])[1]
        return f"{app}.{spot['id']}" if app else spot["id"]
    return spot["id"]


def doc_text(doc: dict[str, Any]) -> str:
    """The state documentation as one text, the way the coding agent reads it."""
    if isinstance(doc.get("markdown"), str):
        return doc["markdown"]
    parts = [str(doc.get("usage", "")).rstrip()]
    for t in doc.get("tables", []):
        parts.append(str(t.get("doc", "")).rstrip())
    return "\n\n".join(p for p in parts if p) + "\n"


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True, default=str)
