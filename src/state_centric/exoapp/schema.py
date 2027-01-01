"""The state spec parser: one state spec Markdown file (../state_schema/README.md, section "파일 모양") read
into the model that the app compiler builds on.

parse(text) and load(path) return a StateSchema, or raise SchemaError listing every format violation with its
line number. The title is followed by the **Time zone** line: the IANA name of the zone the state spec's dates and
times are in, or a column holding each user's zone. A table entry holds its columns, the app behaviour it declares
in one line each (**Owner**: the column the app fills with the user who adds a row; **Delete**: the column a user's
delete sets instead of removing the row), and its state rules: **Access** (ids <table>.A<n>), **Triggers**
(<table>.T<n>; a trigger is `When <the write>, …` or, run once per changed unit at COMMIT, `At COMMIT, once for each
<unit> whose rows in <tables> changed, …`; in a state spec written in Korean, `<the write> 때, …` and `COMMIT 할 때,
<tables> 의 row 가 바뀐 <unit>마다 한 번, …`) and **State constraints** (<table>.S<n>), and **Keys** for a table whose
rows are keys. The table entries are followed by `## State constraints across tables` (across.S<n>), `## App code`
(each function marked sql, server or device), `## Skills` and `## Out of scope`, in that order. fragment=True reads
table entries and the list of state constraints across tables with no title, no time zone and no closing lists, as
the guide writes its worked examples; the tables a fragment's constraints name need not be in it. A time column's
type takes the guide's options (where a day alone sits and how a time is marked, a none value other than NULL, a
condition on the row), and a new app's key column ends its type with `, key`. `, default <value>` names what a new row
gets where the write leaves the column out (a literal, `now` or `uuid`). A **Keys** table holds a key and its value in the columns `key` and `value`, or
in the columns its **Keys** line names: **Keys** (key `name`, value `data`).

The parser reads the shape of the document. What the sentences mean (which rows the user sees, what a trigger
does, what a constraint forbids) is not read here: the app compiler translates it into SQL. layer.py, compiled.py,
compiling.py, describe.py, examples.py and basis.py were written for the format before this one (git tag
exoapp-v1) and do not read this model yet.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .timeforms import EPOCH_FORMS, FORMS  # the stored forms the generator reads and writes

TYPES = ("text", "integer", "real", "bool", "time", "json", "blob")
SET_BY = {"user": ("user",), "app": ("app",), "user, app": ("user", "app")}
# A **Delete** column whose deleted rows a user's write restores, by emptying it as an access sentence allows (Immich
# v1.105.1's trash and deleted users): the app sets it on a delete, and the user may set it too.
RESTORED = SET_BY["user, app"]
KINDS = ("day", "moment", "day or moment")
# A table entry's parts, in this order: the two declarations, one line each, then the three that hold its state
# rules, each with its id letter, then Keys.
DECLARATIONS = ("Owner", "Delete")
PARTS = (*DECLARATIONS, "Access", "Triggers", "State constraints", "Keys")
LETTERS = {"Access": "A", "Triggers": "T", "State constraints": "S"}
AT_COMMIT = "At COMMIT, once for each "  # how a trigger run once per changed unit at COMMIT begins
# The same two trigger forms in a state spec whose prose is Korean (../state_schema/README.md §한국어로 쓰는 state
# spec): `<쓰기의 조건> 때, <앱이 함께 하는 일>.` and `COMMIT 할 때, <표> 의 row 가 바뀐 <묶음>마다 한 번, <앱이 하는 일>.`
AT_COMMIT_KO, EACH_KO = "COMMIT 할 때, ", "마다 한 번, "
_WHEN_KO = re.compile(r"때, \S")
_HANGUL = re.compile(r"[\uac00-\ud7a3]")
RULE_NAMES = {"A": "an access sentence", "T": "a trigger", "S": "a state constraint"}
OLD_PARTS = ("Changes", "Rules")  # the format before this one (git tag exoapp-v1)
# The lists after the table entries, in this order.
ACROSS, APP_CODE, SKILLS, OUT_OF_SCOPE = "State constraints across tables", "App code", "Skills", "Out of scope"
SECTIONS = (ACROSS, APP_CODE, SKILLS, OUT_OF_SCOPE)
SIDES = ("sql", "server", "device")  # an App code function: an SQL function, or code that follows the state
COLUMN_HEADER = ["column", "type", "set by", "what it holds"]
KEYS_HEADER = ["key", "value form", "default", "what it does"]
KEYS_COLUMNS = re.compile(r"\(key `(\w+)`, value `(\w+)`\)")  # **Keys** (key `name`, value `data`)

_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_TITLE = re.compile(r"^# (?P<app>\S.*?) state schema — (?P<version>\S.*?)\s*$")
_HEADING = re.compile(rf"^## (?P<schema>{_NAME})\.(?P<table>{_NAME}) · (?P<state>stored|runtime)(?P<ui>, ui)?\s*$")
_ID_ITEM = re.compile(rf"^- `(?P<table>{_NAME})\.(?P<kind>[A-Z])(?P<n>[1-9][0-9]*)` (?P<text>\S.*)$")
_ACROSS_ITEM = re.compile(r"^- `across\.S(?P<n>[1-9][0-9]*)` (?P<text>\S.*)$")
_CODE_ITEM = re.compile(rf"^- `(?P<name>{_NAME})(?:\((?P<args>[^`()]*)\))?` · (?P<side>[A-Za-z]+): (?P<text>\S.*)$")
_SKILL_ITEM = re.compile(rf"^- `(?P<name>{_NAME})\((?P<args>[^`()]*)\)`: (?P<text>\S.*)$")
_OUT_ITEM = re.compile(r"^- (?P<thing>\S.*?): (?P<why>\S.*)$")
_COLUMN_NAME = re.compile(rf"^`(?P<name>{_NAME})`$")
# what the type cell may end with, each after a comma: `key`, `hidden`, `default 1`, `default 'text'`, `default now` or `default uuid`
_MARK = re.compile(r"^(?P<rest>.*?),\s*(?:(?P<mark>key|hidden)|default\s+(?P<default>'(?:[^']|'')*'|-?\d+(?:\.\d+)?|now|uuid))$")
# A key may hold spaces where the app's own key does (Tasks.org 13.4: `Hide check button`); ids use KeyRow.ident.
_KEY_NAME = re.compile(r"^`(?P<key>[^`\s](?:[^`]*[^`\s])?)`$")
# a key family's patterns: one or more backticked names with <…> placeholders, joined by " or "
_KEY_PATTERNS = re.compile(r"^`[^`]*<[^`]*`(?:\s+or\s+`[^`]*<[^`]*`)*$")
_PLACEHOLDER = re.compile(r"<([^<>]*)>")
_WORDS = re.compile(r"^one of\s+(?P<words>[A-Za-z0-9_.\-]+(?:\s*,\s*[A-Za-z0-9_.\-]+)*)$")
_KEY_COLUMN = re.compile(rf"^(?:(?P<app>{_NAME})\.)?(?P<table>{_NAME})\.(?P<column>{_NAME})$")
_PART = re.compile(r"^\*\*(?P<part>[A-Za-z ]+)\*\*(?P<rest>.*)$")
_UNVERIFIED = re.compile(r"\[unverified: (?P<what>[^\[\]]*?\S)\]")
_BASIS_SEP = " — basis: "
_BASIS_ITEM = re.compile(r"^`(?P<path>[^`#\s][^`#]*)#(?P<name>[^`#\s][^`#]*)`$")
_SEPARATOR_CELL = re.compile(r"^:?-{3,}:?$")
# A time column's options (the guide's 파일 모양: day at, moment at, none, when).
_DAY_AT = re.compile(r"^day at (?P<h>\d{1,2}):(?P<m>\d{2})(?::(?P<s>\d{2}))?$")
_MOMENT_AT = re.compile(r"^moment at :(?P<s>\d{2})$")
_NONE = re.compile(r"^none (?P<v>-?\d+|NULL)$")
_WHEN = re.compile(rf"^when (?P<col>{_NAME}) in \((?P<vals>[^()]*)\)$")
_DECLARED = re.compile(rf"^`(?P<column>{_NAME})`$")  # **Owner** `user_id`, **Delete** `deleted_at`
_TIME_ZONE = re.compile(r"^\*\*Time zone\*\*\s+(?P<rest>\S.*?)\s*$")
_ZONE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+)*$")
_ZONE_PER_USER = re.compile(rf"^per user: `(?P<schema>{_NAME})\.(?P<table>{_NAME})\.(?P<column>{_NAME})` in the row "
                            rf"whose `(?P<user>{_NAME})` is the user, else (?P<name>\S+)$")


@dataclass(frozen=True)
class Problem:
    line: int  # 1-based; 0 when the problem is the whole document's
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.message}" if self.line else self.message


class SchemaError(Exception):
    """A state spec that does not follow the file format: every violation found, with its line number."""

    def __init__(self, problems: list[Problem], path: Path | None = None):
        self.problems = sorted(problems, key=lambda p: (p.line, p.message))
        self.path = path
        where = f"{path}: " if path else ""
        super().__init__(f"{where}{len(self.problems)} format violation(s)\n" + "\n".join(map(str, self.problems)))


@dataclass
class Text:
    """A sentence of the document: as written (raw, with its [unverified] marks, without its basis), the text the
    agent reads (clean: marks removed), the code places that back it (basis) and what is not yet known."""
    raw: str
    clean: str
    basis: list[str]
    unverified: list[str]
    line: int

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.clean.encode()).hexdigest()


@dataclass(frozen=True)
class TimeSpec:
    """How a time column is stored and read (timeforms.py). day_at is the local time a day alone is stored at,
    mark the seconds that mark a time of day (an integer form's 'day or moment'), none the value stored for no
    time, and when a condition (column, values) under which the column holds a time at all."""
    form: str
    kind: str
    day_at: tuple[int, int, int] | None = None
    mark: int | None = None
    none: int | None = None
    when: tuple[str, tuple[Any, ...]] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"form": self.form, "kind": self.kind, "day_at": list(self.day_at) if self.day_at else None,
                "mark": self.mark, "none": self.none, "when": [self.when[0], list(self.when[1])] if self.when else None}

    def json(self) -> str:
        """The spec as compact JSON: the argument the layer's SQL time functions take."""
        return json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"))


@dataclass
class Column:
    name: str
    line: int
    type: str  # the first word: one of TYPES
    type_text: str  # the type cell as written
    note: str  # what follows a non-time type in its cell, unread
    time: TimeSpec | None
    key: bool  # marked as (part of) the table's key (proposed addition)
    set_by: tuple[str, ...]
    holds: Text
    hidden: bool = False  # marked `hidden`: a column only the app uses, which no user sees (README.md, 감추는 column)
    default: str | None = None  # what a new row gets where the write leaves the column out: an SQL literal, `now` or `uuid`

    @property
    def by_user(self) -> bool:
        return "user" in self.set_by

    @property
    def by_app(self) -> bool:
        return "app" in self.set_by


@dataclass
class Statement:
    """A state rule with its id: an access sentence (kind A), a trigger (T) or a state constraint (S) of a table,
    or a state constraint across tables (table "across", kind S), whose tables are the ones its sentence names as
    <app prefix>.<table>: the tables it reads. A trigger run at COMMIT (at_commit) names the tables whose changed rows
    make its units, and they are its tables too."""
    id: str
    table: str
    kind: str
    number: int
    text: Text
    tables: list[str] = field(default_factory=list)

    @property
    def at_commit(self) -> bool:
        """A trigger that runs at COMMIT, once for each unit whose rows changed in the transaction, before the state
        constraints are checked (`At COMMIT, once for each <unit> whose rows in <tables> changed, …`)."""
        return self.kind == "T" and is_at_commit(self.text.clean)


def is_at_commit(text: str) -> bool:
    """Whether a trigger sentence is one run at COMMIT: `At COMMIT, once for each …`, or in Korean `COMMIT 할 때, …
    마다 한 번, …`."""
    return text.startswith(AT_COMMIT) or (text.startswith(AT_COMMIT_KO) and EACH_KO in text)


def trigger_form_problem(sid: str, text: str) -> str | None:
    """What is wrong with a trigger sentence's form, or None: `When <the write>, …` or `At COMMIT, once for each …
    changed, …`, or their Korean forms (`… 때, …` and `COMMIT 할 때, … 마다 한 번, …`)."""
    if text.startswith("At COMMIT"):
        if not text.startswith(AT_COMMIT) or " changed, " not in text:
            return (f"{sid}: a trigger run at COMMIT is written `At COMMIT, once for each <unit> whose rows in <app "
                    "prefix>.<table> (or …) changed, <what the app does>.`")
        return None
    if text.startswith("COMMIT") and _HANGUL.search(text):
        if not is_at_commit(text):
            return (f"{sid}: COMMIT 할 때 도는 트리거는 `COMMIT 할 때, <앱 접두어>.<표> (또는 …) 의 row 가 바뀐 <묶음>마다 "
                    "한 번, <앱이 하는 일>.` 로 쓴다")
        return None
    if text.startswith("When ") or (_HANGUL.search(text) and _WHEN_KO.search(text)):
        return None
    if _HANGUL.search(text):
        return (f"{sid}: 트리거는 `<쓰기의 조건> 때, <앱이 함께 하는 일>.` 로, COMMIT 할 때 도는 것은 `COMMIT 할 때, "
                "<앱 접두어>.<표> 의 row 가 바뀐 <묶음>마다 한 번, <앱이 하는 일>.` 로 쓴다")
    return (f"{sid}: a trigger is written `When <the write>, <what the app does>.`, or, run once per changed unit at "
            "COMMIT, `At COMMIT, once for each <unit> whose rows in <app prefix>.<table> changed, <what the app does>.`")


@dataclass(frozen=True)
class TimeZone:
    """The time zone the state spec's dates and times are in (**Time zone**): one IANA name for the whole app, or
    per user the column of the user's own row that holds that user's zone (table, column, and the column that names
    the row's user), with `name` the zone of a user whose row has none."""
    name: str
    table: str | None = None
    column: str | None = None
    user_column: str | None = None
    line: int = 0

    @property
    def per_user(self) -> bool:
        return self.table is not None


@dataclass
class KeyRow:
    """A row of a table's **Keys**: one key, or a family of keys (patterns with placeholders, every member taking
    the row's value form; its members have no row until a write adds one, so its default is none)."""
    key: str  # a family's name: its first pattern with each placeholder written *
    value_form: Text
    default: str | None  # the stored text; None for none
    does: Text
    line: int
    patterns: list[str] = field(default_factory=list)  # a family's patterns as written; [] for one key

    @property
    def family(self) -> bool:
        return bool(self.patterns)

    @property
    def ident(self) -> str:
        """The key as it appears in item ids (<table>.key.<ident>): whitespace becomes _, so an id ends at a space."""
        return re.sub(r"\s+", "_", self.key)


def stem(schema: StateSchema) -> str:
    """What every file of a schema is named from: the schema file's name without .md (15.13.h1.md gives
    15.13.h1.compiled.json, .examples.jsonl, .basis.jsonl, .prompts.jsonl, .test.json, .twin.json), or, for a schema
    read from text, its version or name. Never the title's version, which may hold spaces and commas
    ("15.13, hypothesis 1")."""
    if schema.path is not None:
        return Path(schema.path).name.removesuffix(".md")
    return schema.version or schema.name


def key_pattern_parts(pattern: str) -> list[str | tuple[str, ...]]:
    """A family pattern's parts in order: literal text, ("column", table, column) for <table.column> (or
    <app.table.column>), ("words", w1, w2, ...) for <one of w1, w2, ...>, and ("any",) for <any text>, which only
    ends a pattern (the check says so); ("bad", text) for a placeholder that is none of them."""
    out: list[str | tuple[str, ...]] = []
    at = 0
    for m in _PLACEHOLDER.finditer(pattern):
        if m.start() > at:
            out.append(pattern[at:m.start()])
        inner = m.group(1).strip()
        cm, wm = _KEY_COLUMN.match(inner), _WORDS.match(inner)
        if cm:
            out.append(("column", cm["table"], cm["column"]))
        elif wm:
            out.append(("words", *[w.strip() for w in wm["words"].split(",")]))
        elif inner == "any text":
            out.append(("any",))
        else:
            out.append(("bad", inner))
        at = m.end()
    if at < len(pattern):
        out.append(pattern[at:])
    return out


def spec_table_name(name: str) -> str:
    """The state spec's name of a table of the app's database when porting: `schema.table`, a table of another
    schema than the app's default one, is `schema__table`; a bare name (the default schema's) stays
    (../state_schema/README.md §파일 모양, 여러 schema 의 표)."""
    schema, dot, table = name.partition(".")
    return f"{schema}__{table}" if dot and schema and table else name


def app_table(name: str, schemas: list[str]) -> tuple[str, str]:
    """The (schema, table) of the app's database that the state spec's table `name` is over when porting: for
    `schema__table` whose schema is one of `schemas` after the first, that schema's table; else the first schema's
    table of the same name. A name with __ whose prefix is not one of them stays in the first schema."""
    s, sep, t = name.partition("__")
    if sep and t and s in schemas[1:]:
        return s, t
    return schemas[0], name


def named_tables(text: str, prefix: str) -> list[str]:
    """The tables a sentence names as <prefix>.<table>, each once, in the order they first appear."""
    if not prefix:
        return []
    out: list[str] = []
    for m in re.finditer(rf"(?<![A-Za-z0-9_.]){re.escape(prefix)}\.({_NAME})", text):
        name = f"{prefix}.{m.group(1)}"
        if name not in out:
            out.append(name)
    return out


def _args(text: str) -> list[str]:
    return [a.strip() for a in text.split(",")] if text.strip() else []


@dataclass
class Table:
    schema: str
    name: str
    state: str  # stored | runtime
    line: int
    ui: bool = False  # a runtime table of what the screen remembers (`· runtime, ui`)
    one_line: Text | None = None
    columns: list[Column] = field(default_factory=list)
    access: list[Statement] = field(default_factory=list)
    triggers: list[Statement] = field(default_factory=list)
    constraints: list[Statement] = field(default_factory=list)
    keys: list[KeyRow] = field(default_factory=list)
    has_keys: bool = False
    keys_columns: tuple[str, str] = ("key", "value")  # the columns holding a key and its value (the **Keys** line)
    owner: str | None = None  # **Owner**: the column the app fills with the user who adds a row
    delete: str | None = None  # **Delete**: the column a user's delete sets to the time instead of removing the row
    declared_at: dict[str, int] = field(default_factory=dict)  # each declaration's line

    @property
    def qualified(self) -> str:
        return f"{self.schema}.{self.name}"

    def declarations(self) -> list[tuple[str, str]]:
        """(declaration, column) for each one the table makes, Owner before Delete."""
        return [(d, c) for d, c in (("Owner", self.owner), ("Delete", self.delete)) if c]

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)

    @property
    def key_columns(self) -> list[str]:
        return [c.name for c in self.columns if c.key]

    def state_rules(self) -> list[Statement]:
        """The table's access sentences, triggers and state constraints, in that order."""
        return [*self.access, *self.triggers, *self.constraints]

    @property
    def access_read(self) -> Statement | None:
        """The read sentence, <table>.A1: which rows the user sees and which columns the app hides. The agent
        description leaves it out (../state_schema/README.md, section 접근 범위)."""
        return next((s for s in self.access if s.kind == "A" and s.number == 1), None)

    @property
    def access_writes(self) -> list[Statement]:
        """The write sentences, <table>.A2 on: the writes the user may make, their rows, columns and conditions."""
        return [s for s in self.access if s.kind == "A" and s.number != 1]


@dataclass
class AppCodeItem:
    """A function of the minimal code library: an SQL function (side sql, with its arguments), or code that follows
    the state on the server (side server: a queue table) or on the device (side device: a runtime table)."""
    name: str
    side: str
    args: list[str] | None  # an SQL function's arguments as written; None for code that follows a table
    text: Text
    line: int
    follows: str | None = None  # server/device code: the table it follows (the first its text names)

    @property
    def sql_function(self) -> tuple[str, int] | None:
        """(name, number of arguments, -1 for any) for an SQL function; None for code that follows a table."""
        if self.side != "sql" or self.args is None:
            return None
        return self.name, -1 if any(a in ("...", "…") for a in self.args) else len(self.args)


@dataclass
class SkillItem:
    """A skill the user's agent saved: its name and arguments, what it does and the request it was saved from."""
    name: str
    args: list[str]
    text: Text
    line: int


@dataclass
class OutItem:
    thing: str
    why: Text
    line: int


@dataclass
class StateSchema:
    path: Path | None
    sha256: str
    app: str | None
    version: str | None
    tables: list[Table]
    across: list[Statement]
    app_code: list[AppCodeItem]
    skills: list[SkillItem]
    out_of_scope: list[OutItem]
    fragment: bool
    time_zone: TimeZone | None = None  # None only in a fragment

    @property
    def name(self) -> str:
        """The app prefix every table is written under (heart in heart.sets): the name the agent's SQL gives the
        app."""
        return self.tables[0].schema if self.tables else ""

    def table(self, name: str) -> Table | None:
        bare = name.split(".", 1)[1] if "." in name else name
        return next((t for t in self.tables if t.name == bare), None)

    def statements(self) -> list[Statement]:
        """Every state rule: each table's access sentences, triggers and state constraints, then the state
        constraints across tables."""
        return [s for t in self.tables for s in t.state_rules()] + list(self.across)

    def across_reading(self, table: str) -> list[Statement]:
        """The state constraints across tables that read a table (their sentence names it): the agent description
        copies them to each table they read."""
        name = table if "." in table else f"{self.name}.{table}"
        return [s for s in self.across if name in s.tables]

    def texts(self) -> list[Text]:
        out: list[Text] = []
        for t in self.tables:
            out += [t.one_line] if t.one_line is not None else []
            out += [c.holds for c in t.columns]
            out += [s.text for s in t.state_rules()]
            out += [x for k in t.keys for x in (k.value_form, k.does)]
        out += [s.text for s in self.across]
        out += [i.text for i in self.app_code] + [k.text for k in self.skills] + [o.why for o in self.out_of_scope]
        return out

    def unverified(self) -> list[tuple[int, str]]:
        """Every [unverified: ...] mark left, with its line: ExoApp is not built while any is left."""
        return sorted((t.line, what) for t in self.texts() for what in t.unverified)


# ── reading ──────────────────────────────────────────────────────────────────────────────────────────────────
def load(path: Path | str, *, fragment: bool = False) -> StateSchema:
    path = Path(path)
    return parse(path.read_text(encoding="utf-8"), path=path, fragment=fragment)


def parse(text: str, *, path: Path | None = None, fragment: bool = False) -> StateSchema:
    reader = _Reader(text.splitlines(), fragment)
    schema = reader.read()
    schema.path = Path(path) if path else None
    schema.sha256 = hashlib.sha256(text.encode()).hexdigest()
    reader.cross_check(schema)
    if reader.problems:
        raise SchemaError(reader.problems, schema.path)
    return schema


def _known_zone(name: str) -> bool:
    """Whether the zone database knows `name`; True when this Python has no zone database to ask."""
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError  # noqa: PLC0415
    except ImportError:
        return True
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return False
    except (ValueError, OSError):
        return False
    return True


def _cells(line: str) -> list[str] | None:
    """A Markdown table row's cells, split on '|' that is not escaped, with '\\|' read as '|'."""
    s = line.strip()
    if len(s) < 2 or not (s.startswith("|") and s.endswith("|")):
        return None
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s[1:-1])]


class _Reader:
    def __init__(self, lines: list[str], fragment: bool):
        self.lines = lines
        self.fragment = fragment
        self.problems: list[Problem] = []
        self.i = 0

    # helpers
    def problem(self, line: int, message: str) -> None:
        self.problems.append(Problem(line, message))

    def at_end(self) -> bool:
        return self.i >= len(self.lines)

    def line(self) -> str:
        return self.lines[self.i]

    def skip_blank(self) -> None:
        while not self.at_end() and not self.line().strip():
            self.i += 1

    def text(self, raw: str, line: int, where: str) -> Text:
        """A sentence with its basis split off and its [unverified] marks read."""
        body, basis = raw, []
        cut = raw.rfind(_BASIS_SEP)
        if cut >= 0:
            body, tail = raw[:cut], raw[cut + len(_BASIS_SEP):]
            for part in tail.split(";"):
                m = _BASIS_ITEM.match(part.strip())
                if m:
                    basis.append(f"{m['path']}#{m['name']}")
                else:
                    self.problem(line, f"{where}: a basis is `<path>#<name>`, several joined by ';' — not "
                                       f"{part.strip()!r}")
        elif re.search(r"\bbasis:", raw):
            self.problem(line, f"{where}: the basis goes at the end of the sentence, after ' — basis: ' (an em "
                               "dash between spaces)")
        marks = [m["what"] for m in _UNVERIFIED.finditer(body)]
        rest = _UNVERIFIED.sub(" ", body)
        if "[unverified" in rest:
            self.problem(line, f"{where}: a mark of what is not yet known is written [unverified: <what>]")
        clean = re.sub(r"\s+", " ", rest).strip()
        clean = re.sub(r"\s+([.,;:)])", r"\1", clean)
        clean = re.sub(r"\(\s+", "(", clean)
        if not clean:
            self.problem(line, f"{where} is empty")
        return Text(raw=body.strip(), clean=clean, basis=basis, unverified=marks, line=line)

    def list_lines(self):
        """The lines of a list after the table entries, up to the next heading: (line number, line), blank lines
        skipped."""
        while True:
            self.skip_blank()
            if self.at_end() or self.line().startswith("#"):
                return
            line, n = self.line(), self.i + 1
            self.i += 1
            yield n, line

    # the document
    def read(self) -> StateSchema:
        app = version = None
        self.skip_blank()
        if not self.fragment:
            if self.at_end():
                self.problem(0, "the document is empty: it starts with `# <app> state schema — <version>`")
            else:
                m = _TITLE.match(self.line())
                if m:
                    app, version = m["app"], m["version"]
                    self.i += 1
                else:
                    self.problem(self.i + 1, "the document starts with its title, `# <app> state schema — "
                                             "<version>`")
                    if self.line().startswith("# "):
                        self.i += 1
        zone = None if self.fragment else self.time_zone()
        tables: list[Table] = []
        across: list[Statement] = []
        code: list[AppCodeItem] = []
        skills: list[SkillItem] = []
        out: list[OutItem] = []
        seen: dict[str, int] = {}  # each list after the table entries, by the line of its heading
        while True:
            self.skip_blank()
            if self.at_end():
                break
            line, n = self.line(), self.i + 1
            if line.startswith("## "):
                heading = line[3:].strip()
                if heading in SECTIONS:
                    if heading in seen:
                        self.problem(n, f"`## {heading}` comes once")
                    later = [s for s in SECTIONS[SECTIONS.index(heading) + 1:] if s in seen]
                    if later:
                        self.problem(n, f"`## {heading}` comes before `## {later[0]}`")
                    seen.setdefault(heading, n)
                    self.i += 1
                    if heading == ACROSS:
                        across += self.across_items(n)
                    elif heading == APP_CODE:
                        code += self.code_items()
                    elif heading == SKILLS:
                        skills += self.skill_items()
                    else:
                        out += self.out_items()
                else:
                    if seen:
                        self.problem(n, "table entries come before the lists `## State constraints across tables`, "
                                        "`## App code`, `## Skills` and `## Out of scope`")
                    table = self.table()
                    if table is not None:
                        tables.append(table)
                continue
            if line.startswith("# "):
                self.problem(n, "a document has one title, at its start")
            else:
                self.problem(n, f"unexpected line outside a table entry: {line.strip()[:60]!r}")
            self.i += 1
        if not self.fragment:
            for need in (APP_CODE, OUT_OF_SCOPE):
                if need not in seen:
                    self.problem(0, f"the document ends with the list `## {need}` (it may be empty)")
        if not tables:
            self.problem(0, "the document has no table entry (`## <app prefix>.<table> · stored`)")
        return StateSchema(path=None, sha256="", app=app, version=version, tables=tables, across=across,
                           app_code=code, skills=skills, out_of_scope=out, fragment=self.fragment, time_zone=zone)

    def time_zone(self) -> TimeZone | None:
        """The **Time zone** line after the title: `**Time zone** <IANA name>`, or `**Time zone** per user:
        `<prefix>.<table>.<column>` in the row whose `<column>` is the user, else <IANA name>`."""
        self.skip_blank()
        n = self.i + 1
        m = _TIME_ZONE.match(self.line()) if not self.at_end() else None
        if m is None:
            self.problem(n if not self.at_end() else 0,
                         "the title is followed by the time zone of the state spec's dates and times: `**Time zone** "
                         "<IANA name>` (for example America/Los_Angeles), or `**Time zone** per user: "
                         "`<app prefix>.<table>.<column>` in the row whose `<column>` is the user, else <IANA name>`")
            return None
        self.i += 1
        rest = m["rest"]
        if (pm := _ZONE_PER_USER.match(rest)) is not None:
            zone = TimeZone(name=pm["name"], table=pm["table"], column=pm["column"], user_column=pm["user"], line=n)
        elif _ZONE_NAME.match(rest) and " " not in rest:
            zone = TimeZone(name=rest, line=n)
        else:
            self.problem(n, "**Time zone** is an IANA name, or `per user: `<app prefix>.<table>.<column>` in the row "
                            f"whose `<column>` is the user, else <IANA name>` — not {rest[:60]!r}")
            return None
        if not _known_zone(zone.name):
            self.problem(n, f"**Time zone**: {zone.name!r} is not an IANA time zone name")
        return zone

    def across_items(self, heading_line: int) -> list[Statement]:
        items: list[Statement] = []
        count = 0
        for n, line in self.list_lines():
            count += 1
            m = _ACROSS_ITEM.match(line)
            if not m:
                self.problem(n, "a state constraint across tables is `- `across.S<n>` <a sentence that names every "
                                "table it reads>`")
                continue
            sid = f"across.S{m['n']}"
            items.append(Statement(id=sid, table="across", kind="S", number=int(m["n"]),
                                   text=self.text(m["text"], n, sid)))
        if count == 0:
            self.problem(heading_line, f"`## {ACROSS}` has no items; leave it out when there are none")
        return items

    def code_items(self) -> list[AppCodeItem]:
        items = []
        for n, line in self.list_lines():
            m = _CODE_ITEM.match(line)
            if not m:
                self.problem(n, "an App code item is `- `<name>(<arguments>)` · sql: <what it computes and what calls "
                                "it>`, `- `<name>` · server: <the queue table it follows, what it does, the columns "
                                "it writes back>` or `- `<name>` · device: <the runtime table it follows, what it "
                                "does, what it writes back>`")
                continue
            name, side = m["name"], m["side"]
            args = _args(m["args"]) if m["args"] is not None else None
            where = f"App code `{name}`"
            if side not in SIDES:
                self.problem(n, f"{where}: a function is marked sql, server or device, not {side!r}")
            elif side == "sql" and args is None:
                self.problem(n, f"{where}: an SQL function shows its shape, `{name}(<arguments>)`")
            elif side != "sql" and args is not None:
                self.problem(n, f"{where}: {side} code is named without arguments: it follows a table")
            items.append(AppCodeItem(name, side, args, self.text(m["text"], n, where), n))
        return items

    def skill_items(self) -> list[SkillItem]:
        items = []
        for n, line in self.list_lines():
            m = _SKILL_ITEM.match(line)
            if not m:
                self.problem(n, "a skill is `- `<name>(<arguments>)`: <what it does>. <the request it was saved "
                                "from>`")
                continue
            items.append(SkillItem(m["name"], _args(m["args"]), self.text(m["text"], n, f"skill `{m['name']}`"), n))
        return items

    def out_items(self) -> list[OutItem]:
        items = []
        for n, line in self.list_lines():
            m = _OUT_ITEM.match(line)
            if m:
                items.append(OutItem(m["thing"], self.text(m["why"], n, f"Out of scope {m['thing']!r}"), n))
            else:
                self.problem(n, "an Out of scope item is `- <what the app does not do>: <why>`")
        return items

    # one table entry
    def table(self) -> Table | None:
        n = self.i + 1
        heading = self.line()[3:].strip()
        m = _HEADING.match(self.line())
        self.i += 1
        if not m:  # the entry's own lines are still read, so their violations are reported too
            self.problem(n, "a table heading is `## <app prefix>.<table> · stored`, `· runtime` or `· runtime, ui`")
            t = Table(schema="", name=heading.split(" ")[0] or "?", state="stored", line=n)
        else:
            t = Table(schema=m["schema"], name=m["table"], state=m["state"], line=n, ui=bool(m["ui"]))
            if t.ui and t.state != "runtime":
                self.problem(n, f"{t.qualified}: only a runtime table is a UI table: `· runtime, ui`")
        where = t.qualified if m else repr(heading)
        # the one-line description
        self.skip_blank()
        if self.at_end() or self.line().lstrip().startswith(("|", "**", "- ", "#")):
            self.problem(n, f"{where}: a one-line description of what a row holds comes right after the heading")
        else:
            t.one_line = self.text(self.line().strip(), self.i + 1, f"{where}'s one-line description")
            self.i += 1
            if not self.at_end() and self.line().strip() and not self.line().lstrip().startswith("|"):
                self.problem(self.i + 1, f"{where}: the description is one line, followed by the column table")
                while not self.at_end() and self.line().strip() and not self.line().lstrip().startswith("|"):
                    self.i += 1
        # the column table
        self.skip_blank()
        if not self.at_end() and self.line().lstrip().startswith("|"):
            self.columns(t)
        else:
            self.problem(self.i + 1 if not self.at_end() else n,
                         f"{where}: the column table `| column | type | set by | what it holds |` comes after "
                         "the description")
        # the parts
        seen: set[str] = set()
        last = -1
        while True:
            self.skip_blank()
            if self.at_end() or self.line().startswith("#"):
                break
            line, ln = self.line(), self.i + 1
            pm = _PART.match(line)
            if not pm or pm["part"] not in PARTS:
                old = pm is not None and pm["part"] in OLD_PARTS
                self.problem(ln, f"{where}: unexpected line; after the column table come **Owner** and **Delete** "
                                 "(when the table declares them), **Access**, **Triggers**, **State constraints** and "
                                 "**Keys**"
                                 + (" (**Changes** and **Rules** are the format before it)" if old else "")
                                 + f": {line.strip()[:60]!r}")
                self.i += 1
                if old:  # its items belong to it: one violation for the part, not one per item
                    while not self.at_end() and self.line().startswith("- "):
                        self.i += 1
                continue
            part, rest = pm["part"], pm["rest"]
            order = PARTS.index(part)
            if part in seen:
                self.problem(ln, f"{where}: **{part}** comes once")
            elif order < last:
                self.problem(ln, f"{where}: **{part}** is out of order; the parts are Owner, Delete, Access, "
                                 "Triggers, State constraints, Keys")
            seen.add(part)
            last = max(last, order)
            self.i += 1
            if part in DECLARATIONS:  # one line: **Owner** `<column>`, **Delete** `<column>`
                dm = _DECLARED.match(rest.strip())
                if dm is None:
                    self.problem(ln, f"{where}: **{part}** names one column on its line, **{part}** `<column>`")
                else:
                    setattr(t, part.lower(), dm["column"])
                    t.declared_at[part] = ln
                continue
            if part in LETTERS:
                if rest.strip():
                    self.problem(ln, f"{where}: **{part}** stands alone on its line, with its items below it")
                self.statements(t, part, ln, report_empty=not rest.strip())
            else:
                t.has_keys = True
                if named := KEYS_COLUMNS.fullmatch(rest.strip()):
                    t.keys_columns = (named[1], named[2])
                elif rest.strip():
                    self.problem(ln, f"{where}: **Keys** stands alone on its line, or names the columns holding the "
                                     "key and the value: **Keys** (key `<column>`, value `<column>`)")
                self.keys(t, ln)
        if "Access" not in seen:
            self.problem(n, f"{where}: the entry has no **Access**: which rows the user sees and what the user "
                            "writes")
        return t if m else None

    def columns(self, t: Table) -> None:
        where = t.qualified
        header, hn = _cells(self.line()), self.i + 1
        if header != COLUMN_HEADER:
            self.problem(hn, f"{where}: the column table's header is `| column | type | set by | what it holds |`")
        self.i += 1
        if self.at_end() or not (sep := _cells(self.line())) or len(sep) != 4 \
                or not all(_SEPARATOR_CELL.match(c) for c in sep):
            self.problem(self.i + 1 if not self.at_end() else hn,
                         f"{where}: the header is followed by the separator `|---|---|---|---|`")
        else:
            self.i += 1
        seen: set[str] = set()
        while not self.at_end() and self.line().lstrip().startswith("|"):
            n, cells = self.i + 1, _cells(self.line())
            self.i += 1
            if cells is None or len(cells) != 4:
                self.problem(n, f"{where}: a column row has four cells: column, type, set by, what it holds")
                continue
            name_cell, type_cell, by_cell, holds_cell = cells
            m = _COLUMN_NAME.match(name_cell)
            if not m:
                self.problem(n, f"{where}: a column's name is written in backticks, `<name>` (letters, digits, _)")
                continue
            name = m["name"]
            if name in seen:
                self.problem(n, f"{where}.{name}: the column comes twice")
            seen.add(name)
            ctype, time, key, hidden, default, note = self.type_cell(type_cell, n, f"{where}.{name}")
            if by_cell not in SET_BY:
                self.problem(n, f"{where}.{name}: set by is `user`, `app` or `user, app`, not {by_cell!r}")
            elif default is not None and by_cell == "app":
                self.problem(n, f"{where}.{name}: a default is what a user's write may leave out, and only the app sets this column")
            t.columns.append(Column(name=name, line=n, type=ctype, type_text=type_cell, note=note, time=time,
                                    key=key, hidden=hidden, default=default, set_by=SET_BY.get(by_cell, ()),
                                    holds=self.text(holds_cell, n, f"{where}.{name}'s what it holds")))
        if not t.columns:
            self.problem(hn, f"{where}: the column table has no rows")

    def type_cell(self, cell: str, n: int, where: str) -> tuple[str, TimeSpec | None, bool, bool, str | None, str]:
        """The type, its time spec, whether the cell marks the column `key` and `hidden`, its default (these three in any
        order, after the type), and the rest of a non-time type's cell."""
        s, key, hidden, default = cell.strip(), False, False, None
        while (km := _MARK.match(s)) is not None:
            s = km["rest"].strip()
            if km["mark"] == "key":
                key = True
            elif km["mark"] == "hidden":
                hidden = True
            else:
                default = km["default"]
        if default is not None and not self.default_fits(s, default):
            self.problem(n, f"{where}: {default} is not a default of this type: a number for integer and real, 0 or 1 for bool, `now` for "
                            "time, `uuid` for text, or a text in single quotes (JSON in it for json)")
        if default not in (None, "uuid") and key:
            self.problem(n, f"{where}: the only default of a key column is `uuid`")
        m = re.match(r"^(?P<first>[A-Za-z0-9_]+)(?P<rest>.*)$", s)
        first = m["first"] if m else s
        if first not in TYPES:
            self.problem(n, f"{where}: the type's first word is one of {', '.join(TYPES)}, not {first!r}")
            return first, None, key, hidden, default, ""
        rest = m["rest"] if m else ""
        if rest and not rest[0].isspace() and rest[0] != "(":
            self.problem(n, f"{where}: the type's first word is one of {', '.join(TYPES)}, not {s.split()[0]!r}")
        if first != "time":
            return first, None, key, hidden, default, rest.strip()
        pm = re.fullmatch(r"\s*\((?P<inner>.*)\)\s*", rest)
        if not pm:
            self.problem(n, f"{where}: a time column's type is `time (<stored form>; <kind>)`, e.g. "
                            "`time (epoch ms; day or moment)`")
            return first, None, key, hidden, default, ""
        parts = [p.strip() for p in pm["inner"].split(";")]
        form = next((f for f in FORMS if f.lower() == parts[0].lower()), None)
        if form is None:
            self.problem(n, f"{where}: the stored form {parts[0]!r} is not one the generator reads "
                            f"({'; '.join(FORMS)})")
        kind = parts[1] if len(parts) > 1 else ""
        if kind not in KINDS:
            self.problem(n, f"{where}: a time's kind is `day`, `moment` or `day or moment`, not {kind!r}")
        day_at = mark = none = when = None
        for part in parts[2:]:
            if (dm := _DAY_AT.match(part)) is not None:
                h, mi, se = int(dm["h"]), int(dm["m"]), int(dm["s"] or 0)
                if h > 23 or mi > 59 or se > 59:
                    self.problem(n, f"{where}: {part!r} is not a time of day")
                day_at = (h, mi, se)
            elif (mm := _MOMENT_AT.match(part)) is not None:
                mark = int(mm["s"])
                if not 1 <= mark <= 59:
                    self.problem(n, f"{where}: the seconds that mark a time are 01 to 59")
            elif (nm := _NONE.match(part)) is not None:
                none = None if nm["v"] == "NULL" else int(nm["v"])
            elif (wm := _WHEN.match(part)) is not None:
                values = []
                for v in (x.strip() for x in wm["vals"].split(",")):
                    if re.fullmatch(r"-?\d+", v):
                        values.append(int(v))
                    elif re.fullmatch(r"'(?:[^']|'')*'", v):
                        values.append(v[1:-1].replace("''", "'"))
                    else:
                        self.problem(n, f"{where}: {part!r}: the values are numbers or 'quoted' text")
                when = (wm["col"], tuple(values))
            else:
                self.problem(n, f"{where}: {part!r} is not a time option (day at HH:MM, moment at :SS, none 0, "
                                "when <column> in (<values>))")
        if form is not None and kind in KINDS:
            if form in EPOCH_FORMS:
                if day_at is not None and kind == "moment":
                    self.problem(n, f"{where}: `day at` is for a kind that holds a day alone")
                if mark is not None and kind != "day or moment":
                    self.problem(n, f"{where}: `moment at` is for the kind `day or moment`")
                if mark is not None and day_at is not None and day_at[2] != 0:
                    self.problem(n, f"{where}: a day stored at {day_at} would read as a time: `moment at` marks a "
                                    "time by its seconds, so a day is stored on a whole minute")
            elif day_at is not None or mark is not None:
                self.problem(n, f"{where}: `day at` and `moment at` are for epoch forms; text keeps a day as "
                                "'YYYY-MM-DD'")
        spec = TimeSpec(form=form or parts[0], kind=kind, day_at=day_at, mark=mark, none=none, when=when) \
            if form is not None and kind in KINDS else None
        return first, spec, key, hidden, default, ""

    @staticmethod
    def default_fits(type_text: str, default: str) -> bool:
        kind = (type_text.split() or [""])[0]
        if default in ("now", "uuid"):
            return kind == {"now": "time", "uuid": "text"}[default]
        if kind == "bool":
            return default in ("0", "1")
        if kind == "integer" or (kind == "time" and any(f"({f.lower()}" in type_text.lower() for f in EPOCH_FORMS)):
            return re.fullmatch(r"-?\d+", default) is not None
        if kind == "real":
            return not default.startswith("'")
        if kind == "json" and default.startswith("'"):
            try:
                json.loads(default[1:-1].replace("''", "'"))
            except ValueError:
                return False
        return default.startswith("'")

    def statements(self, t: Table, part: str, part_line: int, *, report_empty: bool = True) -> None:
        where, letter = t.qualified, LETTERS[part]
        target = {"Access": t.access, "Triggers": t.triggers, "State constraints": t.constraints}[part]
        count = 0
        while not self.at_end():
            line, n = self.line(), self.i + 1
            if not line.startswith("- "):
                break
            self.i += 1
            count += 1
            m = _ID_ITEM.match(line)
            if not m:
                self.problem(n, f"{where}: {RULE_NAMES[letter]} is `- `{t.name}.{letter}<n>` <sentence>`")
                continue
            kind = m["kind"]
            if kind not in RULE_NAMES:
                self.problem(n, f"{where}: {m['table']}.{kind}{m['n']}: ids are <table>.A<n> under **Access**, "
                                "<table>.T<n> under **Triggers** and <table>.S<n> under **State constraints**"
                                + ("; C and R ids are the format before it" if kind in "CR" else ""))
                continue
            if kind != letter:
                self.problem(n, f"{where}: {m['table']}.{kind}{m['n']} is {RULE_NAMES[kind]}, under **{part}**")
            if m["table"] != t.name and t.schema:  # (a table whose heading is broken has no name to check)
                self.problem(n, f"{where}: an id starts with its table's name, {t.name}., not {m['table']}.")
            sid = f"{t.name}.{kind}{m['n']}"
            text = self.text(m["text"], n, sid)
            if kind == "T" and part == "Triggers" and text.clean:
                found = trigger_form_problem(sid, text.clean)
                if found:
                    self.problem(n, found)
            target.append(Statement(id=sid, table=t.name, kind=kind, number=int(m["n"]), text=text))
        if count == 0 and report_empty:
            self.problem(part_line, f"{where}: **{part}** has no items; "
                         + ("the entry says which rows the user sees and what the user writes" if part == "Access"
                            else "leave it out when there are none"))

    def keys(self, t: Table, part_line: int) -> None:
        where = t.qualified
        self.skip_blank()
        if self.at_end() or not self.line().lstrip().startswith("|"):
            self.problem(part_line, f"{where}: **Keys** is followed by its table `| key | value form | default | "
                                    "what it does |`")
            return
        hn = self.i + 1
        if _cells(self.line()) != KEYS_HEADER:
            self.problem(hn, f"{where}: the keys table's header is `| key | value form | default | what it does |`")
        self.i += 1
        if self.at_end() or not (sep := _cells(self.line())) or len(sep) != 4 \
                or not all(_SEPARATOR_CELL.match(c) for c in sep):
            self.problem(self.i + 1 if not self.at_end() else hn,
                         f"{where}: the keys header is followed by the separator `|---|---|---|---|`")
        else:
            self.i += 1
        seen: set[str] = set()
        while not self.at_end() and self.line().lstrip().startswith("|"):
            n, cells = self.i + 1, _cells(self.line())
            self.i += 1
            if cells is None or len(cells) != 4:
                self.problem(n, f"{where}: a key row has four cells: key, value form, default, what it does")
                continue
            km = _KEY_NAME.match(cells[0])
            patterns: list[str] = []
            if km and "<" not in km["key"]:
                key = km["key"]
            elif _KEY_PATTERNS.match(cells[0]):  # a family: `<pattern>` or `<pattern>` ...
                patterns = re.findall(r"`([^`]*)`", cells[0])
                key = _PLACEHOLDER.sub("*", patterns[0])
                for pattern in patterns:
                    parts = key_pattern_parts(pattern)
                    for i, part in enumerate(parts):
                        if isinstance(part, tuple) and part[0] == "bad":
                            self.problem(n, f"{where}: <{part[1]}> in the key family {pattern} is none of "
                                            "<table.column>, <one of a, b, ...> and <any text>")
                        elif part == ("any",) and i != len(parts) - 1:
                            self.problem(n, f"{where}: <any text> ends a pattern of the key family {pattern}: "
                                            "it stands for whatever text the app puts last")
                    if not any(isinstance(part, tuple) for part in parts):
                        self.problem(n, f"{where}: the family pattern {pattern} has no placeholder")
                    elif parts == [("any",)]:
                        self.problem(n, f"{where}: the family pattern {pattern} is <any text> alone, which "
                                        "every key matches")
            else:
                self.problem(n, f"{where}: a key is written in backticks, `<key>`; a family of keys as one or more "
                                "patterns with <table.column>, <one of a, b> or a last <any text> placeholder, "
                                "`<pattern>` or `<pattern>`")
                continue
            if key in seen or re.sub(r"\s+", "_", key) in seen:
                self.problem(n, f"{where}: the key {key} comes twice")
            seen.add(key)
            seen.add(re.sub(r"\s+", "_", key))
            default = cells[2]
            dm = re.fullmatch(r"`([^`]*)`", default)
            value = dm[1] if dm else (None if default == "none" else default)
            if not default:
                self.problem(n, f"{where}.{key}: the default is the stored text in backticks, or none written "
                                "without backticks")
            elif patterns and value is not None:
                self.problem(n, f"{where}.{key}: a family's members have no row until a write adds one, so its "
                                "default is none, written without backticks (`none` in backticks is the stored "
                                "text none)")
            t.keys.append(KeyRow(key=key, value_form=self.text(cells[1], n, f"{where}.{key}'s value form"),
                                 default=value, does=self.text(cells[3], n, f"{where}.{key}'s what it does"),
                                 line=n, patterns=patterns))
        if not t.keys:
            self.problem(hn, f"{where}: the keys table has no rows")

    # across the document
    def cross_check(self, schema: StateSchema) -> None:
        names: dict[str, int] = {}
        schemas = {t.schema for t in schema.tables}
        if len(schemas) > 1:
            self.problem(0, f"every table is written under the app's one prefix (one schema name), not "
                            f"{sorted(schemas)}")
        prefix = schema.name
        for t in schema.tables:
            if t.name in names:
                self.problem(t.line, f"{t.qualified}: the table comes twice (first at line {names[t.name]})")
            names.setdefault(t.name, t.line)
            ids: dict[str, int] = {}
            for s in t.state_rules():
                if s.id in ids:
                    self.problem(s.text.line, f"{s.id} comes twice (first at line {ids[s.id]})")
                ids.setdefault(s.id, s.text.line)
            if t.access and t.access_read is None:  # A1 is the read sentence, A2 on the writes
                self.problem(t.access[0].text.line, f"{t.qualified}: **Access** has `{t.name}.A1`, the read sentence "
                                                    "(the rows the user sees); the writes "
                                                    "are A2 on")
            for s in t.constraints:  # a constraint that reads another table is one across tables
                others = [q for q in named_tables(s.text.clean, prefix) if q != t.qualified]
                if others:
                    self.problem(s.text.line, f"{s.id} reads {', '.join(others)}: a state constraint that reads "
                                              f"another table goes under `## {ACROSS}`")
            for s in t.triggers:  # a trigger run at COMMIT names the tables whose changed rows make its units
                if not s.at_commit:
                    continue
                s.tables = named_tables(s.text.clean, prefix)
                if not s.tables:
                    self.problem(s.text.line, f"{s.id}: a trigger run at COMMIT names the tables whose changed rows "
                                              f"make its units, as `{prefix or '<app prefix>'}.<table>`")
                for q in s.tables:
                    if not schema.fragment and schema.table(q) is None:
                        self.problem(s.text.line, f"{s.id} names {q}, which is not a table of the state spec")
            for part, name in t.declarations():  # the app fills the declared column: set by app, and a time for Delete
                c, at = t.column(name), t.declared_at.get(part, t.line)
                if c is None:
                    self.problem(at, f"{t.qualified}: **{part}** names `{name}`, which is not a column of the table")
                elif c.set_by != ("app",) and not (part == "Delete" and c.set_by == RESTORED):
                    self.problem(at, f"{t.qualified}: **{part}** `{name}`: the app sets the column it declares, so its "
                                     "set by is `app`" + (" (`user, app` when a user's write empties it, restoring "
                                                          "the row)" if part == "Delete" else ""))
                elif part == "Delete" and c.type != "time":
                    self.problem(at, f"{t.qualified}: **Delete** `{name}`: a delete sets the column to the time it "
                                     "happened, so it is a time column")
            if t.has_keys:
                key_col, value_col = t.keys_columns
                if any(t.column(need) is None for need in t.keys_columns):
                    self.problem(t.line, f"{t.qualified}: a table with **Keys** holds a key and its value in the "
                                         f"columns `{key_col}` and `{value_col}`; when they are named otherwise "
                                         "(as a port keeps the app's names), name them on the **Keys** line: "
                                         "**Keys** (key `<column>`, value `<column>`)")
            for k in t.keys:  # a family's <table.column> names a column of another table of the schema
                for pattern in k.patterns:
                    for part in key_pattern_parts(pattern):
                        if isinstance(part, tuple) and part[0] == "column":
                            other = next((x for x in schema.tables if x.name == part[1]), None)
                            if other is None or other.column(part[2]) is None or other is t:
                                self.problem(k.line, f"{t.qualified}: <{part[1]}.{part[2]}> in the key family "
                                                     f"{pattern} names no column of another table of the state spec")
            for c in t.columns:
                if c.time is not None and c.time.when is not None:
                    other = t.column(c.time.when[0])
                    if other is None or other.time is not None:
                        self.problem(c.line, f"{t.qualified}.{c.name}: `when` names a column of the table that is "
                                             "not a time")
        zone = schema.time_zone
        if zone is not None and zone.per_user:  # each user's zone: a text column of that user's row
            zt = next((x for x in schema.tables if x.name == zone.table), None)
            if zt is None or zt.schema != prefix:
                self.problem(zone.line, f"**Time zone**: {prefix or '<app prefix>'}.{zone.table} is not a table of "
                                        "the state spec")
            else:
                for col, role in ((zone.column, "holds the zone"), (zone.user_column, "names the row's user")):
                    c = zt.column(col)
                    if c is None:
                        self.problem(zone.line, f"**Time zone**: {zt.qualified}.{col}, the column that {role}, is not "
                                                "a column of the table")
                    elif col == zone.column and c.type != "text":
                        self.problem(zone.line, f"**Time zone**: {zt.qualified}.{col} holds an IANA name, so its type "
                                                "is text")
        across_ids: dict[str, int] = {}
        for s in schema.across:
            if s.id in across_ids:
                self.problem(s.text.line, f"{s.id} comes twice (first at line {across_ids[s.id]})")
            across_ids.setdefault(s.id, s.text.line)
            s.tables = named_tables(s.text.clean, prefix)
            if len(s.tables) < 2:
                self.problem(s.text.line, f"{s.id}: a state constraint across tables names every table it reads, "
                                          f"as `{prefix or '<app prefix>'}.<table>`, and "
                                          + ("it names one: a state constraint that reads one table goes under that "
                                             "table's **State constraints**" if s.tables else "it names none"))
            if not schema.fragment:  # a fragment's constraint may name a table the fragment leaves out
                for q in s.tables:
                    if schema.table(q) is None:
                        self.problem(s.text.line, f"{s.id} names {q}, which is not a table of the state spec")
        for what, items in (("App code", schema.app_code), ("skill", schema.skills)):
            seen_names: dict[str, int] = {}
            for item in items:
                if item.name in seen_names:
                    self.problem(item.line, f"{what} `{item.name}` comes twice")
                seen_names.setdefault(item.name, item.line)
        for item in schema.app_code:  # server code follows a queue table, device code a runtime table
            if item.side not in ("server", "device") or item.args is not None:
                continue
            want = "stored" if item.side == "server" else "runtime"
            known = [q for q in named_tables(item.text.clean, prefix) if schema.table(q) is not None]
            if not known:
                self.problem(item.line, f"App code `{item.name}`: {item.side} code names the {want} table it follows "
                                        f"first, as `follows {prefix or '<app prefix>'}.<table>`")
                continue
            followed = schema.table(known[0])
            item.follows = followed.name
            if followed.state != want:
                role = "its queue" if item.side == "server" else "the state the device applies"
                self.problem(item.line, f"App code `{item.name}`: {item.side} code follows a {want} table ({role}), "
                                        f"and {followed.qualified} is {followed.state}")
        # A runtime table is state a running part of the app keeps in effect, so something must follow it: device
        # code, or the screen for a UI table (../state_schema/README.md, section "state spec 의 구성"). A table nothing follows is stored. A fragment leaves
        # App code out.
        if not schema.fragment:
            on_device = {i.follows for i in schema.app_code if i.side == "device" and i.follows}
            for t in schema.tables:
                if t.state == "runtime" and not t.ui and t.name not in on_device:
                    self.problem(t.line, f"{t.qualified} is runtime, and no device code in App code follows it: a "
                                         f"runtime table holds state that the running app keeps in effect, so name "
                                         f"the `· device` function that follows it, or make the table stored")
