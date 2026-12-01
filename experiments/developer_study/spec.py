"""A state spec read as items, one line each, as the guide's file shape writes them
(../shared/state_schema/README.md, section 파일 모양), what two versions of one state spec differ in, and the
participant's answers file (README.md §세션: the questions step 1 asked, answered by the participant).

This is not the app builder's parser (../shared/exoapp/schema.py checks the format and builds the model the app
compiler reads). It only tells the parts of a state spec apart, so that a participant can read what changed and the
study can count what a participant changed in the draft by kind (README.md §측정: tables and columns, access,
triggers, state constraints, the minimal code library). Standard library only.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Any

# What each kind of item is called in the reports, in the order they are listed. The participant reads these
# words, so they are the Korean words korean_view shows for the same parts (WORDS below).
KIND_WORDS = {
    "time_zone": "시간대",
    "table": "Table",  # @user 2026-12-01: "Table", not 표, on the participant's page
    "column": "column",
    "declaration": "앱이 채우는 column",
    "access": "접근 권한 규칙",
    "trigger": "자동 처리 규칙",
    "constraint": "저장할 때 지켜야 할 조건",
    "keys": "설정값",
    "function": "추가 함수",
    "skill": "AI 비서의 작업 절차",
    "out_of_scope": "앱이 제공하지 않는 기능",
    "other": "그 밖의 줄",
}
RULE_KINDS = {"A": "access", "T": "trigger", "S": "constraint"}

_TABLE = re.compile(r"^## (?P<name>[a-z_][a-z0-9_]*\.(?P<short>[a-z_][a-z0-9_]*)) · (?P<kind>.+?)\s*$")
_SECTIONS = {"## State constraints across tables": "across", "## App code": "functions", "## Skills": "skills",
             "## Out of scope": "out_of_scope"}
_ROW = re.compile(r"^\|\s*`(?P<name>[^`]+)`\s*\|")
_HEADER_ROW = re.compile(r"^\|\s*(column|key)\s*\||^\|[-\s|]+\|?\s*$")
_DECLARATION = re.compile(r"^\*\*(?P<part>Owner|Delete)\*\*\s*(?P<rest>.*)$")
_SUBSECTION = re.compile(r"^\*\*(?P<part>Access|Triggers|State constraints|Keys)\*\*")
_RULE = re.compile(r"^- `(?P<id>[a-z_][a-z0-9_]*\.(?P<kind>[ATS])\d+)`\s*(?P<text>.*)$")
_FUNCTION = re.compile(r"^- `(?P<sig>[^`]+)`(?P<rest>.*)$")
_TIME_ZONE = re.compile(r"^\*\*Time zone\*\*\s*(?P<rest>.*)$")
_TITLE = re.compile(r"^# .*? state schema — .*$", re.MULTILINE)


@dataclass(frozen=True)
class Item:
    """One part of a state spec: its kind (KIND_WORDS), a key unique in the document, what a reader calls it (a
    rule or declaration by its id, a column as <table>.<column>), the table entry it is in (nb.meals; None outside
    one), its text and its line (1-based)."""
    kind: str
    key: str
    label: str
    table: str | None
    text: str
    line: int


@dataclass(frozen=True)
class Change:
    """An item added, removed or changed between two versions: old and new are its texts (None where absent)."""
    status: str  # "added", "removed" or "changed"
    key: str
    kind: str
    label: str
    table: str | None
    old: str | None
    new: str | None


def normalized(text: str) -> str:
    """The text as two versions are compared: line ends unified, trailing spaces dropped, one final newline."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip("\n") + "\n"


def retitled(text: str, title: str, version: str) -> str:
    """The state spec under this version's title, as story_writer.prepare puts a base under an extension's."""
    return _TITLE.sub(f"# {title} state schema — {version}", text, count=1)


def parse(text: str) -> list[Item]:
    """Every part of the state spec in document order. A line this reader does not know becomes an item of kind
    "other", so that a change to it is still seen."""
    items: list[Item] = []
    seen: dict[str, int] = {}
    section, table, short, sub, pending = None, None, None, None, None

    def add(kind: str, key: str, label: str, text_: str, line: int, in_table: str | None) -> None:
        n = seen.get(key, 0) + 1
        seen[key] = n
        items.append(Item(kind, key if n == 1 else f"{key}#{n}", label, in_table, text_, line))

    def close_pending() -> None:
        nonlocal pending
        if pending is not None:
            add(*pending)
            pending = None

    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("# "):
            continue  # the title names the version, which is not a part of the app
        m = _TABLE.match(line)
        if m:
            close_pending()
            section, table, short, sub = "table", m["name"], m["short"], None
            pending = ["table", f"table:{table}", table, line, number, table]
            continue
        if line.startswith("## "):
            close_pending()
            section, table, sub = _SECTIONS.get(line.strip(), "other"), None, None
            if section == "other":
                add("other", f"heading:{line.strip()}", line.strip("# "), line, number, None)
            continue
        m = _TIME_ZONE.match(line)
        if m and section is None:
            add("time_zone", "time_zone", "Time zone", line, number, None)
            continue
        if section == "table":
            if _HEADER_ROW.match(line):
                close_pending()
                continue
            m = _ROW.match(line)
            if m:
                close_pending()
                if sub == "keys":
                    add("keys", f"keys:{table}.{m['name']}", f"{table} · {m['name']}", line, number, table)
                else:
                    add("column", f"column:{table}.{m['name']}", f"{table}.{m['name']}", line, number, table)
                continue
            m = _DECLARATION.match(line)
            if m:
                close_pending()
                add("declaration", f"decl:{short}.{m['part']}", f"{short}.{m['part']}", line, number, table)
                continue
            m = _SUBSECTION.match(line)
            if m:
                close_pending()
                sub = {"Access": "access", "Triggers": "trigger", "State constraints": "constraint",
                       "Keys": "keys"}[m["part"]]
                if sub == "keys" and line.strip() != "**Keys**":  # **Keys** (key `name`, value `data`)
                    add("keys", f"keys:{table}", f"{table} · Keys", line, number, table)
                continue
            m = _RULE.match(line)
            if m:
                close_pending()
                add(RULE_KINDS[m["kind"]], f"rule:{m['id']}", m["id"], line, number, table)
                continue
            if pending is not None and pending[3].startswith("## "):
                pending[3] = f"{pending[3]}\n{line}"  # the table's one-line description, part of the table item
                close_pending()
                continue
            add("other", f"other:{table}:{line.strip()}", f"{table} 의 줄", line, number, table)
            continue
        if section == "across":
            m = _RULE.match(line)
            if m:
                add(RULE_KINDS[m["kind"]], f"rule:{m['id']}", m["id"], line, number, None)
                continue
        if section in ("functions", "skills"):
            m = _FUNCTION.match(line)
            if m:
                name = m["sig"].split("(")[0].strip()
                kind = "function" if section == "functions" else "skill"
                add(kind, f"{kind}:{name}", name, line, number, None)
                continue
        if section == "out_of_scope" and line.startswith("- "):
            add("out_of_scope", f"oos:{line[2:].strip()}", line[2:].split(":")[0].strip(), line, number, None)
            continue
        add("other", f"other:{section}:{line.strip()}", "줄", line, number, None)
    close_pending()
    return items


def diff(old_text: str, new_text: str) -> list[Change]:
    """What the new version adds, changes and removes, item by item, in the order of the two versions merged (a
    removed item where it stood). A renamed column or a renumbered rule is one removal and one addition."""
    old_items, new_items = parse(old_text), parse(new_text)
    old, new = {i.key: i for i in old_items}, {i.key: i for i in new_items}
    a, b = [i.key for i in old_items], [i.key for i in new_items]
    order: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        order += (b[j1:j2] if tag in ("equal", "insert") else a[i1:i2] + (b[j1:j2] if tag == "replace" else []))
    out = []
    for key in dict.fromkeys(order):
        before, after = old.get(key), new.get(key)
        if before is None:
            out.append(Change("added", key, after.kind, after.label, after.table, None, after.text))
        elif after is None:
            out.append(Change("removed", key, before.kind, before.label, before.table, before.text, None))
        elif before.text != after.text:
            out.append(Change("changed", key, after.kind, after.label, after.table, before.text, after.text))
    return out


def counts(changes: list[Change]) -> dict[str, dict[str, int]]:
    """{kind: {"added": n, "changed": n, "removed": n}} for the kinds that changed, in KIND_WORDS order."""
    out: dict[str, dict[str, int]] = {}
    for kind in KIND_WORDS:
        mine = [c for c in changes if c.kind == kind]
        if mine:
            out[kind] = {s: sum(1 for c in mine if c.status == s) for s in ("added", "changed", "removed")}
    return out


def unified(old_text: str, new_text: str, old_name: str, new_name: str) -> str:
    """The line diff, for whoever wants every character."""
    return "".join(difflib.unified_diff(normalized(old_text).splitlines(True), normalized(new_text).splitlines(True),
                                        old_name, new_name, n=1))


# ── the state spec as the participant reads it ─────────────────────────────────────────────────────────────────────
# The app builder reads a state spec in the format's English words (../shared/state_schema/README.md §파일 모양,
# ../shared/exoapp/schema.py); a participant reads and edits it in Korean (../../REQUIREMENTS.md §평가 의 개발자
# 대상 실험 줄). So the study's web page shows korean_view(text) and saves english_form(edited, current): only the
# format's fixed words change (part labels, headings, table heads, the type and set-by cells, App code's sides, the
# time zone line, the title, which names the app and its version), never a sentence, a name or an id. english_form
# undoes korean_view exactly (tests/test_spec.py), and leaves anything it does not know as written, for step 1's
# format check to report.
VIEW_TITLE = "# 앱 명세서"
_LABELS = (("**Access**", "**접근 권한 규칙**"), ("**Triggers**", "**자동 처리 규칙**"),
           ("**State constraints**", "**저장할 때 지켜야 할 조건**"), ("**Keys**", "**설정값**"),
           ("**Owner** ", "**row 를 더한 사용자를 앱이 채우는 column** "),
           ("**Delete** ", "**row 를 남기고 삭제 시각을 적는 column** "), ("**Time zone** ", "**시간대** "))
_HEADINGS = (("## State constraints across tables", "## 여러 Table에 걸쳐 지켜야 할 조건"),
             ("## App code", "## 추가 함수"), ("## Skills", "## AI 비서의 작업 절차"),
             ("## Out of scope", "## 앱이 제공하지 않는 기능"))
# A stored table's heading shows no suffix (@user 2026-11-29); saving gives a heading without one " · stored" back.
_STATES = ((" · runtime, ui", " · 화면 상태를 담는 Table"), (" · runtime", " · 앱 동작에 반영되는 Table"), (" · stored", ""))
_HEADS = (("| column | type | set by | what it holds |", "| column | 자료형 | 입력 주체 | 내용 |"),
          ("| key | value form | default | what it does |", "| 설정 이름 | 값 형식 | 기본값 | 용도 |"))
_SET_BY = (("user, app", "사용자 agent·앱"), ("user", "사용자 agent"), ("app", "앱"))  # @user 2026-11-30
_TYPES = (("text", "문자열"), ("integer", "정수"), ("real", "실수"), ("bool", "참/거짓"), ("json", "JSON"),
          ("blob", "바이너리"), ("time", "날짜·시각"))
_FORMS = (("ISO 8601 text in UTC", "UTC 기준 ISO 8601 문자열"), ("ISO 8601 text in local time", "현지 시간대 기준 ISO 8601 문자열"),
          ("epoch ms", "유닉스 시간(밀리초)"), ("epoch s", "유닉스 시간(초)"))
_KINDS = (("day or moment", "날짜 또는 시각"), ("day", "날짜"), ("moment", "시각"))
# A SQL function shows no side (@user 2026-11-30: "SQL 함수" says nothing to a participant): "- `f(x)`: ..." in the view.
_SIDES = (("sql", ""), ("server", "서버 코드"), ("device", "기기에서 실행되는 코드"))
_ZONE_EN = re.compile(r"^\*\*Time zone\*\* per user: (?P<col>`[^`]+`) in the row whose (?P<who>`[^`]+`) is the user, "
                      r"else (?P<zone>.*)$")
_ZONE_KO = re.compile(r"^\*\*시간대\*\* 사용자별: (?P<who>`[^`]+`) 가 그 사용자를 가리키는 row 의 (?P<col>`[^`]+`), "
                      r"없으면 (?P<zone>.*)$")
_ZONE_IANA = re.compile(r"^\*\*시간대\*\* (UTC|[A-Z][A-Za-z_]+(/[A-Za-z0-9_+\-]+)+)$")  # one zone for the whole app
_SIDE = re.compile(r"^(?P<head>- `[^`]+`) · (?P<side>[^:]+?)(?P<tail>:.*)?$")
_NO_SIDE = re.compile(r"^(?P<head>- `[^`]+`)(?P<tail>:.*)?$")  # a SQL function as the view shows it
_TABLE_LINE = re.compile(r"^## [a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*(?P<state> · .+?)\s*$")
_BARE_TABLE = re.compile(r"^## [a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*(?P<state>)\s*$")  # a stored table, as shown
# a table's heading in the Korean view: its name (with its prefix when shown_names keeps it), " 표" when the prefix
# was left out, then the state's Korean suffix when the table is not stored
_VIEW_TABLE = re.compile(r"^## (?P<name>[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?)(?: 표| Table)?(?: · .+?)?\s*$")


def _swap(value: str, pairs: tuple[tuple[str, str], ...], to_korean: bool) -> str | None:
    for en, ko in pairs:
        if value == (en if to_korean else ko):
            return ko if to_korean else en
    return None


def _type_cell(cell: str, to_korean: bool) -> str:
    """A column's type, e.g. `time (ISO 8601 text in UTC; moment), key`, with its fixed words swapped."""
    key_en, key_ko = ", key", ", 키"
    s, key = cell, ""
    for k in ((key_en, key_ko) if to_korean else (key_ko, key_en)):
        if s.endswith(k):
            s, key = s[:-len(k)], (key_ko if to_korean else key_en)
            break
    words = [en for en, _ in _TYPES] if to_korean else [ko for _, ko in _TYPES]
    first = next((w for w in words if s == w or s.startswith(w + " ")), None)
    if first is None:
        return cell
    rest = s[len(first):]
    new_first = _swap(first, _TYPES, to_korean)
    if first in ("time", "날짜·시각") and rest.startswith(" (") and rest.endswith(")"):
        parts = rest[2:-1].split(";")
        form = _swap(parts[0].strip(), _FORMS, to_korean)
        if form is not None and parts[0] == parts[0].strip():
            parts[0] = form
        if len(parts) > 1:
            kind = _swap(parts[1].strip(), _KINDS, to_korean)
            if kind is not None and parts[1] == " " + parts[1].strip():
                parts[1] = " " + kind
        rest = " (" + ";".join(parts) + ")"
    return new_first + rest + key


def _cell(cell: str, fn) -> str:
    """A table cell with its content changed by fn and its padding kept."""
    inner = cell.strip()
    if not inner:
        return cell
    lead = cell[:len(cell) - len(cell.lstrip())]
    trail = cell[len(cell.rstrip()):]
    return lead + fn(inner) + trail


def _column_row(line: str, to_korean: bool) -> str:
    cells = line.split("|")
    if len(cells) < 6 or cells[0] != "":
        return line
    cells[2] = _cell(cells[2], lambda c: _type_cell(c, to_korean))
    cells[3] = _cell(cells[3], lambda c: _swap(c, _SET_BY, to_korean) or c)
    return "|".join(cells)


def _view_line(line: str, mode: str | None, section: str | None, to_korean: bool) -> str:
    """One line with the format's fixed words swapped; mode is "columns" inside a column table, section is
    "functions" under App code."""
    src, dst = (0, 1) if to_korean else (1, 0)
    if mode == "columns" and line.startswith("| `"):
        return _column_row(line, to_korean)
    for pair in _HEADS:
        if line.rstrip() == pair[src]:
            return pair[dst] + line[len(line.rstrip()):]
    for pair in _HEADINGS:
        if line.rstrip() == pair[src]:
            return pair[dst] + line[len(line.rstrip()):]
    m = _TABLE_LINE.match(line) or (None if to_korean else _BARE_TABLE.match(line))
    if m:
        state = _swap(m["state"], _STATES, to_korean)
        if state is not None:
            return line[:m.start("state")] + state + line[m.end("state"):]
        return line
    zone = (_ZONE_EN if to_korean else _ZONE_KO).match(line)
    if zone:
        if to_korean:
            return f"**시간대** 사용자별: {zone['who']} 가 그 사용자를 가리키는 row 의 {zone['col']}, 없으면 {zone['zone']}"
        return f"**Time zone** per user: {zone['col']} in the row whose {zone['who']} is the user, else {zone['zone']}"
    for pair in _LABELS:
        if line.startswith(pair[src]):
            return pair[dst] + line[len(pair[src]):]
    if section == "functions":
        m = _SIDE.match(line)
        if m:
            side = _swap(m["side"], _SIDES, to_korean)
            if side is not None:
                return f"{m['head']}{f' · {side}' if side else ''}{m['tail'] or ''}"
    return line


def _convert(text: str, to_korean: bool) -> str:
    out, mode, section = [], None, None
    heads = {pair[0 if to_korean else 1]: name for pair, name in zip(_HEADS, ("columns", "keys"))}
    app_code = _HEADINGS[1][0 if to_korean else 1]
    for line in text.split("\n"):
        stripped = line.rstrip()
        if stripped in heads:
            mode = heads[stripped]
        elif not stripped.startswith("|"):
            mode = None
        if stripped.startswith("## "):
            section = "functions" if stripped == app_code else None
        out.append(_view_line(line, mode, section, to_korean))
    return "\n".join(out)


_PREFIXED_TABLE = re.compile(r"^## (?P<pre>[a-z_][a-z0-9_]*)\.(?P<name>[a-z_][a-z0-9_]*)(?= · |\s*$)", re.MULTILINE)


def shown_names(text: str) -> dict[str, str]:
    """{a table's name: its app prefix} for the tables whose prefix the Korean view leaves out (@user 2026-11-30:
    `nb.` means nothing to a participant). A table qualifies when its name appears nowhere in the state spec except
    with its prefix and at the head of a rule id (meals.T1), so english_form puts the prefix back exactly; a name
    two tables share keeps its prefix."""
    found: dict[str, set[str]] = {}
    for m in _PREFIXED_TABLE.finditer(text):
        found.setdefault(m["name"], set()).add(m["pre"])
    out = {}
    for name, prefixes in found.items():
        if len(prefixes) != 1:
            continue
        pre = next(iter(prefixes))
        rest = re.sub(rf"(?<![\w.]){re.escape(pre)}\.{re.escape(name)}(?!\w)", "", text)
        rest = re.sub(rf"(?<![\w.]){re.escape(name)}\.[ATS]\d+", "", rest)
        if not re.search(rf"(?<![\w.]){re.escape(name)}(?!\w)", rest):
            out[name] = pre
    return out


def without_prefixes(text: str, names: dict[str, str]) -> str:
    """text with each table of names written without its prefix (nb.meals -> meals), and a table's heading as
    "## meals Table" (a page drawn before 2026-12-01 said "## meals 표", which saving still reads)."""
    for name, pre in names.items():
        text = re.sub(rf"^## {re.escape(pre)}\.{re.escape(name)}(?= · |\s*$)", f"## {name} Table", text, flags=re.MULTILINE)
        text = re.sub(rf"(?<![\w.]){re.escape(pre)}\.{re.escape(name)}(?!\w)", name, text)
    return text


def _with_prefixes(text: str, names: dict[str, str]) -> str:
    for name, pre in names.items():
        text = re.sub(rf"^## {re.escape(name)} (?:표|Table)(?= · |\s*$)", f"## {pre}.{name}", text, flags=re.MULTILINE)
        text = re.sub(rf"(?<![\w.]){re.escape(name)}(?!\w)(?!\.[ATS]\d)", f"{pre}.{name}", text)
    return text


def korean_view(text: str) -> str:
    """The state spec as the participant reads it: the format's fixed words in Korean, the title without the app's
    name and version, and table names without the app's prefix where that can be undone (shown_names)."""
    return without_prefixes(_convert(_TITLE.sub(VIEW_TITLE, text, count=1), True), shown_names(text))


def english_form(text: str, current: str) -> str:
    """A state spec the participant edited in korean_view, back in the format's words; current is the state spec
    it was shown from, whose title it gets back."""
    title = _TITLE.search(current)
    text = _with_prefixes(text, shown_names(current))
    prefixes = {m["name"].split(".")[0] for m in map(_TABLE.match, current.split("\n")) if m}
    pre = f"{next(iter(prefixes))}." if len(prefixes) == 1 else ""  # a table added on the page: the app's prefix
    text = re.sub(r"^## ([a-z_][a-z0-9_]*) (?:표|Table)(?= · |\s*$)", lambda m: f"## {pre}{m[1]}", text, flags=re.MULTILINE)
    lines = text.split("\n")
    if title is not None:
        lines = [title.group(0) if line.rstrip() == VIEW_TITLE else line for line in lines]
    return _sql_sides(_convert("\n".join(lines), False), current)


def _app_code(text: str) -> list[tuple[int, str]]:
    """(index, line) of each line under App code."""
    out, inside = [], False
    for i, line in enumerate(text.split("\n")):
        if line.startswith("## "):
            inside = line.rstrip() == _HEADINGS[1][0]
        elif inside:
            out.append((i, line))
    return out


def _sql_sides(text: str, current: str) -> str:
    """The view shows a SQL function without its side; a function line without one gets " · sql" back when current
    wrote it with " · sql" or does not have it (added on the page). A line current wrote without a side stays so."""
    sides = {}
    for _, line in _app_code(current):
        m = _SIDE.match(line) or _NO_SIDE.match(line)
        if m:
            sides[m["head"]] = m.groupdict().get("side")
    lines = text.split("\n")
    for i, line in _app_code(text):
        m = None if _SIDE.match(line) else _NO_SIDE.match(line)
        if m and sides.get(m["head"], "sql") == "sql":
            lines[i] = f"{m['head']} · sql{m['tail'] or ''}"
    return "\n".join(lines)


def korean_item(kind: str, text: str) -> str:
    """An item's text (Item.text, Change.old or .new) as korean_view shows it, for the reports."""
    mode = "columns" if kind == "column" else None
    section = "functions" if kind == "function" else None
    return "\n".join(_view_line(line, mode, section, True) for line in text.split("\n"))


# ── editing the Korean view in place ────────────────────────────────────────────────────────────────────────────────
# The study's page lets a participant edit the state spec where it is shown (../../REQUIREMENTS.md §평가 의 개발자 대상
# 실험 줄, 2026-11-30): each line of korean_view is split into fixed parts (labels, ids, table heads) and the parts a
# participant may change, and apply_view_edits rebuilds only the lines that were changed, deleted or added, so every
# other line keeps its bytes and the change counts (README.md §측정) see only what the participant did.
_FIXED_LABELS = {ko for en, ko in _LABELS if not ko.endswith(" ")}  # a part's label on its own line
_DECL_LABELS = [ko for en, ko in _LABELS if ko.endswith(" ") and en != "**Time zone** "]
_RULE_LINE = re.compile(r"^(?P<prefix>- `(?P<id>[a-z_][a-z0-9_]*\.(?P<kind>[ATS])(?P<n>\d+))` ?)(?P<text>.*)$")
_FUNC_LINE = re.compile(r"^(?P<prefix>- `[^`]+`(?: · [^:]+)?: ?)(?P<text>.*)$")
_ROW_LINE = re.compile(r"^\|\s*`(?P<name>[^`]*)`\s*\|(?P<rest>.*)\|\s*$")
_SEP_LINE = re.compile(r"^\|[-\s|:]+\|?\s*$")
_ID = re.compile(r"^[a-z_][a-z0-9_]*$")
_LETTER = {"**접근 권한 규칙**": "A", "**자동 처리 규칙**": "T", "**저장할 때 지켜야 할 조건**": "S"}


def view_lines(view: str) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """([one dict per line of the Korean view: i, kind, text, and for an editable line its prefix, segs and suffix],
    {list key: where a new item goes}). Kinds: blank, title, zone, table, section, head, sep, column, keyrow, label,
    decl, rule, func, bullet, para. A list key names a list a participant may add to: "rules:<table or across>.<A|T|S>"
    (after: the last line of that list, next: the next rule id), "columns:<table>", "out_of_scope", "tables" (after
    the last table) and "functions" (after the last function; missing: the view has no 추가 함수 section yet)."""
    out: list[dict[str, Any]] = []
    lists: dict[str, dict[str, Any]] = {}
    table, short, letter, section, mode = None, None, None, None, None
    seen_ids: dict[str, int] = {}
    oos_at = None
    for line in view.split("\n"):
        m = _RULE_LINE.match(line)
        if m:
            key = m["id"].rsplit(".", 1)[0] + "." + m["kind"]
            seen_ids[key] = max(seen_ids.get(key, 0), int(m["n"]))
    for i, line in enumerate(view.split("\n")):
        row: dict[str, Any] = {"i": i, "kind": "para", "text": line, "prefix": "", "segs": [line], "suffix": ""}
        stripped = line.rstrip()
        if not stripped:
            row.update(kind="blank", segs=[])
            mode = None if mode in ("columns", "keys") else mode
        elif i == 0 and stripped == VIEW_TITLE:
            row.update(kind="title", segs=[])
        elif stripped.startswith("**시간대** "):
            row.update(kind="zone", prefix="**시간대** ", segs=[line[len("**시간대** "):]])
        elif stripped in (ko for _, ko in _HEADINGS):
            row.update(kind="section", segs=[])
            section = {"## 여러 Table에 걸쳐 지켜야 할 조건": "across", "## 추가 함수": "functions",
                       "## AI 비서의 작업 절차": "skills", "## 앱이 제공하지 않는 기능": "out_of_scope"}.get(stripped)
            table, short, letter = None, None, "S" if section == "across" else None
            if section == "out_of_scope":
                lists["out_of_scope"] = {"after": i}
                oos_at = i
            if section == "functions":
                lists["functions"] = {"after": i}
        elif _VIEW_TABLE.match(line):
            row.update(kind="table", segs=[])
            table = _VIEW_TABLE.match(line)["name"]
            short, letter, section = table.split(".")[-1], None, "table"
        elif stripped in (ko for _, ko in _HEADS):
            row.update(kind="head", segs=[])
            mode = "columns" if stripped == _HEADS[0][1] else "keys"
        elif _SEP_LINE.match(line):
            row.update(kind="sep", segs=[])
        elif mode == "columns" and _ROW_LINE.match(line):
            cells = line.strip().strip("|").split("|")
            if len(cells) >= 4:
                name = cells[0].strip().strip("`")
                row.update(kind="column", prefix="", segs=[name, cells[1].strip(), cells[2].strip(),
                                                          "|".join(cells[3:]).strip()], suffix="")
                lists[f"columns:{table}"] = {"after": i}
        elif mode == "keys" and line.startswith("|"):
            row.update(kind="keyrow", segs=[])
        elif stripped in _FIXED_LABELS or stripped.startswith("**설정값**"):
            row.update(kind="label", segs=[])
            letter = _LETTER.get(stripped)
            if letter and table:
                key = f"{short}.{letter}"
                lists[f"rules:{key}"] = {"after": i, "next": f"{key}{seen_ids.get(key, 0) + 1}"}
        elif any(stripped.startswith(d) for d in _DECL_LABELS):
            d = next(x for x in _DECL_LABELS if stripped.startswith(x))
            rest = line[len(d):]
            m = re.fullmatch(r"`([^`]*)`(.*)", rest)
            row.update(kind="decl", prefix=d + "`", segs=[m[1] if m else rest], suffix="`" + (m[2] if m else ""))
        elif _RULE_LINE.match(line):
            m = _RULE_LINE.match(line)
            row.update(kind="rule", prefix=m["prefix"], segs=[m["text"]])
            key = m["id"].rsplit(".", 1)[0] + "." + m["kind"]
            owner = "across" if m["id"].startswith("across.") else key.split(".")[0]
            lists[f"rules:{key}"] = {"after": i, "next": f"{key}{seen_ids.get(key, 0) + 1}", "owner": owner}
        elif section == "functions" and _FUNC_LINE.match(line):
            m = _FUNC_LINE.match(line)
            row.update(kind="func", prefix=m["prefix"], segs=sentences(m["text"]))
            lists["functions"] = {"after": i}
        elif line.startswith("- "):
            row.update(kind="bullet", prefix="- ", segs=[line[2:]])
            if section == "out_of_scope":
                lists["out_of_scope"] = {"after": i}
        if section == "table" and stripped:
            lists["tables"] = {"after": i}
        out.append(row)
    if "functions" not in lists:  # a new function starts the section after the last line before Out of scope
        end = oos_at if oos_at is not None else len(out)
        last = max((r["i"] for r in out[:end] if r["kind"] != "blank"), default=end - 1)
        lists["functions"] = {"after": last, "missing": True}
    return out, lists


# A function's description is one line of the spec; the page shows it one sentence per bullet (@user 2026-11-30) and
# saving joins the sentences with one space, which gives the line back unchanged.
_SENTENCE_GAP = re.compile(r"(?<=[.?!]) (?=\S)")


def sentences(text: str) -> list[str]:
    """A function's description split after each sentence's closing mark; " ".join gives the text back."""
    return _SENTENCE_GAP.split(text)


def _clean(text: str, cell: bool = False) -> str:
    # an editable span stores runs of typed spaces as no-break spaces (U+00A0): back to one plain space, so that a
    # format line (the time zone's) still reads as the format (t1, 2026-12-01: step 2 stopped on such a line)
    text = " ".join(str(text).replace("\r", "\n").split("\n")).replace("\xa0", " ")
    text = re.sub(r" {2,}", " ", text).strip()
    return text.replace("|", "/") if cell else text


def _line(kind: str, prefix: str, segs: list[str], suffix: str) -> str:
    if kind == "column":
        name, ctype, by, holds = (_clean(s, cell=True) for s in (list(segs) + ["", "", "", ""])[:4])
        return f"| `{name}` | {ctype} | {by} | {holds} |"
    if kind == "func":  # one sentence per seg; a sentence emptied on the page goes
        return prefix + " ".join(c for c in map(_clean, segs) if c) + suffix
    return prefix + _clean(segs[0] if segs else "") + suffix


def apply_view_edits(view: str, edits: dict[str, Any]) -> str:
    """The Korean view with the participant's edits: {"set": {line: [segs]}, "delete": [line], "add": [{"after": line,
    "kind": "rule" | "column" | "bullet" | "func" | "table", "id": rule id (a rule), "segs": [...]}]}. Only editable
    lines change; an added rule needs an id no line has; an added item with no text is dropped. A function's segs are
    its name, its side (as _SIDES shows it) and its description; a table's are its name and one-line description, with
    "columns" ([[name, type, set by, what it holds]]) and "rules" ({"A"|"T"|"S": [text]}). Lines are counted in view.
    Raises ValueError, with what to fix, for a new table or function whose name cannot be written."""
    rows, lists = view_lines(view)
    lines = view.split("\n")
    editable = {r["i"]: r for r in rows if r["kind"] in ("zone", "column", "decl", "rule", "func", "bullet", "para")}
    for key, segs in (edits.get("set") or {}).items():
        r = editable.get(int(key))
        if r is not None and isinstance(segs, list):
            new = _line(r["kind"], r["prefix"], [str(s) for s in segs], r["suffix"])
            if r["kind"] == "zone" and new != lines[r["i"]] and not (_ZONE_KO.match(new) or _ZONE_IANA.match(new)):
                raise ValueError("시간대 줄은 'Asia/Seoul' 같은 시간대 이름 하나이거나, '사용자별: `user_id` 가 그 사용자를 "
                                 "가리키는 row 의 `profiles.time_zone`, 없으면 Asia/Seoul' 모양이어야 합니다. "
                                 "`` 안의 이름과 마지막 시간대 이름만 바꿔 주세요.")
            if new != lines[r["i"]]:
                lines[r["i"]] = new
    taken = {m["id"] for m in map(_RULE_LINE.match, lines) if m}
    adds: dict[int, list[str]] = {}
    for a in edits.get("add") or []:
        after, kind, segs = int(a.get("after", -1)), a.get("kind"), [str(s) for s in a.get("segs") or []]
        if not (0 <= after < len(lines)) or not any(_clean(s) for s in segs):
            continue
        if kind == "rule":
            rid = str(a.get("id") or "")
            if not re.fullmatch(r"[a-z_][a-z0-9_]*\.[ATS]\d+", rid) or rid in taken:
                continue
            taken.add(rid)
            adds.setdefault(after, []).append(f"- `{rid}` {_clean(segs[0])}")
        elif kind == "column":
            if not _ID.match(_clean(segs[0])):
                continue
            adds.setdefault(after, []).append(_line("column", "", segs, ""))
        elif kind == "bullet":
            adds.setdefault(after, []).append("- " + _clean(segs[0]))
        elif kind == "func":
            spot = lists.get("functions") or {}
            adds.setdefault(after, []).extend(_new_function(segs, spot, after))
            spot.pop("missing", None)  # the section heading goes in once
        elif kind == "table":
            adds.setdefault(after, []).extend(_new_table(segs, a, rows, taken))
    gone = {int(i) for i in edits.get("delete") or [] if int(i) in editable}
    result = []
    for i, line in enumerate(lines):
        if i not in gone:
            result.append(line)
        result += adds.get(i, [])
    return "\n".join(result)


def _new_function(segs: list[str], spot: dict[str, Any], after: int) -> list[str]:
    name, side, desc = _clean(segs[0]).strip("`"), _clean(segs[1] if len(segs) > 1 else ""), segs[2:]
    if not name or "`" in name:
        raise ValueError("새 함수의 이름을 적어 주세요 (예: count_meals(day)).")
    if side not in (ko for _, ko in _SIDES):
        raise ValueError(f"새 함수 {name} 의 종류를 고르세요.")
    line = f"- `{name}`{f' · {side}' if side else ''}: " + " ".join(c for c in map(_clean, desc) if c)
    head = ["", "## 추가 함수", ""] if spot.get("missing") and spot.get("after") == after else []  # once
    return head + [line.rstrip()]


def _new_table(segs: list[str], a: dict[str, Any], rows: list[dict[str, Any]], taken: set[str]) -> list[str]:
    name = _clean(segs[0] if segs else "")
    if not _ID.match(name):
        raise ValueError("새 Table 의 이름은 영문 소문자, 숫자, _ 로 적어 주세요 (예: meal_notes).")
    have = {_VIEW_TABLE.match(r["text"])["name"].split(".")[-1] for r in rows if r["kind"] == "table"}
    if name in have:
        raise ValueError(f"{name} Table 은 이미 있습니다. 다른 이름을 적어 주세요.")
    desc = _clean(segs[1] if len(segs) > 1 else "")
    out = ["", f"## {name} Table"] + ([desc] if desc else []) + ["", _HEADS[0][1], "|---|---|---|---|"]
    for cells in a.get("columns") or []:
        cells = [str(c) for c in cells]
        if any(_clean(c) for c in cells):
            if not _ID.match(_clean(cells[0])):
                raise ValueError(f"{name} Table 의 column 이름은 영문 소문자, 숫자, _ 로 적어 주세요.")
            out.append(_line("column", "", cells, ""))
    letters = {v: k for k, v in _LETTER.items()}
    for letter in "ATS":
        texts = [c for c in map(_clean, (a.get("rules") or {}).get(letter) or []) if c]
        if texts:
            out += ["", letters[letter]] + [f"- `{name}.{letter}{n}` {t}" for n, t in enumerate(texts, 1)]
    return out


# ── the questions and the participant's answers ────────────────────────────────────────────────────────────────────
_ITEM = re.compile(r"^\s*(?P<n>\d+)\.(?:\s+(?P<text>.*))?$")
_BULLET = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\S")
_COMMENT = re.compile(r"<!--.*?-->\n?", re.DOTALL)


def questions(text: str) -> dict[int, str]:
    """The numbered questions of a questions file: {number: the question's line without its number}."""
    out = {}
    for line in text.splitlines():
        m = _ITEM.match(line)
        if m and m["text"]:
            out[int(m["n"])] = m["text"].strip()
    return out


ANSWERS_GUIDE = """<!-- 이 파일에 쓰는 법 (apply 할 때 이 안내는 빠진다)
Answers: questions.md 의 질문마다 그 번호 뒤에 앱이 따를 답과 그 이유를 쓴다. 질문이 고른 읽기를 그대로 받아도 되고 다른 답을 써도 된다. 아직 답하지 않을 질문은 번호만 남겨 둔다.
Review: state spec 이 story 를 해내지 못하는 곳마다 한 항목씩, story 의 id 와 state spec 이 어떻게 해야 하는지를 쓴다. 없으면 none. 을 그대로 둔다.
다시 apply 할 때는 이 파일에 더하거나 고친다. 1단계는 지난번에 반영한 뒤로 더하거나 고친 줄만 반영한다.
-->"""


def answers_template(title: str, asked: dict[int, str]) -> str:
    """The answers file a participant starts from: one empty item per question, and no review note."""
    items = "\n".join(f"{n}. " for n in sorted(asked))
    return f"# {title} — answers from the developer\n\n{ANSWERS_GUIDE}\n\n## Answers\n\n{items}\n\n## Review\n\nnone.\n"


def _continued(lines: list[str], i: int) -> str:
    """The text that goes on an item whose own line holds only its number: the next non-empty line, when it is
    neither another item nor a heading."""
    nxt = next((x for x in lines[i + 1:] if x.strip()), "")
    return "" if _ITEM.match(nxt) or nxt.lstrip().startswith("#") else nxt.strip()


def cleaned_answers(text: str) -> str:
    """The answers file as step 1 gets it: without the guide's comments and without the items left empty."""
    text = _COMMENT.sub("", text.replace("\r\n", "\n"))
    lines = text.split("\n")
    kept = []
    for i, line in enumerate(lines):
        m = _ITEM.match(line)
        if m and not (m["text"] or "").strip() and not _continued(lines, i):
            continue
        kept.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip("\n") + "\n"


def sections(text: str) -> dict[str, list[str]]:
    """{"## <heading>": its lines} of a Markdown file, the lines before the first heading under ""."""
    out: dict[str, list[str]] = {"": []}
    current = ""
    for line in text.splitlines():
        if line.startswith("## "):
            current = line.strip()
            out.setdefault(current, [])
            continue
        out[current].append(line)
    return out


def answered(text: str) -> list[int]:
    """The question numbers that have an answer (text after the number, or below it) under ## Answers."""
    lines = sections(cleaned_answers(text)).get("## Answers", [])
    out = []
    for i, line in enumerate(lines):
        m = _ITEM.match(line)
        if m and ((m["text"] or "").strip() or _continued(lines, i)):
            out.append(int(m["n"]))
    return sorted(set(out))


def review_notes(text: str) -> int:
    """How many review notes ## Review holds: its list items, or one for prose that is not "none."."""
    lines = [x for x in sections(cleaned_answers(text)).get("## Review", []) if x.strip()]
    lines = [x for x in lines if x.strip().lower().rstrip(".") != "none"]
    top = [x for x in lines if _BULLET.match(x) and not x.startswith((" ", "\t"))]
    return len(top) if top else (1 if lines else 0)


def new_lines(text: str, applied: str | None) -> int:
    """How many non-empty lines of the answers are not in the copy the last answer session applied."""
    old = set((applied or "").splitlines())
    return sum(1 for line in cleaned_answers(text).splitlines() if line.strip() and line not in old)
