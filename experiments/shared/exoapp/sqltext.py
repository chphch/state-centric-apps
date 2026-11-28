"""Text helpers for the SQL the generator writes and the SQL it is given (compiled.py): quoting, and reading
table names, function calls and the clock in code, outside string literals and comments.

The compiled SQL names the app's tables plainly, as the app's own storage does (`tasks`); the builder points
those names at the stored rows (`_base_tasks AS tasks`) with rewrite_tables, so the same SQL also runs on the
app's own database.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
_NUMBER = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
# Words after which a table name follows. FROM and JOIN read rows, INTO and UPDATE write them; IN also takes a
# table (x IN tbl), which SQLite allows.
_TABLE_BEFORE = {"from", "join", "into", "update", "in"}
_CONFLICT = {"rollback", "abort", "replace", "fail", "ignore"}
# Words that end a FROM list at its own depth (a comma in the list names another table).
_FROM_END = {"where", "group", "order", "limit", "having", "window", "union", "except", "intersect", "on", "using",
             "join", "inner", "left", "right", "full", "cross", "natural", "returning", "set", "values", "select"}
_KEYWORDS = {"as", "on", "using", "where", "set", "values", "select", "default", "natural", "left", "right", "inner",
             "cross", "full", "outer", "join", "group", "order", "limit", "having", "window", "union", "except",
             "intersect", "returning", "indexed", "not"}


def q(name: str) -> str:
    """An SQL identifier, double-quoted."""
    return '"' + str(name).replace('"', '""') + '"'


def lit(text: Any) -> str:
    """An SQL string literal."""
    return "'" + str(text).replace("'", "''") + "'"


def literal(value: Any) -> str:
    """A JSON value as an SQL literal."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(value)
    return lit(value)


@dataclass
class Token:
    kind: str  # ws, comment, word, ident (quoted name), string, number, param, op
    text: str

    @property
    def name(self) -> str:
        """A word's or quoted name's name, as SQLite reads it."""
        if self.kind == "ident":
            body, close = self.text[1:-1], self.text[-1]
            return body.replace(close * 2, close) if close in '"`' else body
        return self.text


def tokens(sql: str) -> list[Token]:
    """SQL text as tokens. A string or quoted name left open runs to the end, so the text always comes back
    whole: "".join(t.text for t in tokens(s)) == s."""
    out: list[Token] = []
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c.isspace():
            j = i
            while j < n and sql[j].isspace():
                j += 1
            out.append(Token("ws", sql[i:j]))
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            j = n if j < 0 else j
            out.append(Token("comment", sql[i:j]))
        elif sql.startswith("/*", i):
            j = sql.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append(Token("comment", sql[i:j]))
        elif c in "'\"`[":
            close = "]" if c == "[" else c
            j = i + 1
            while j < n:
                if sql[j] == close:
                    if close != "]" and j + 1 < n and sql[j + 1] == close:
                        j += 2
                        continue
                    break
                j += 1
            j = min(j + 1, n)
            out.append(Token("string" if c == "'" else "ident", sql[i:j]))
        elif (m := _WORD.match(sql, i)) is not None:
            j = m.end()
            out.append(Token("word", sql[i:j]))
        elif (m := _NUMBER.match(sql, i)) is not None:
            j = m.end()
            out.append(Token("number", sql[i:j]))
        elif c in "?:@$" and i + 1 <= n:
            m = _WORD.match(sql, i + 1) if c != "?" else re.compile(r"\d*").match(sql, i + 1)
            j = m.end() if m else i + 1
            out.append(Token("param", sql[i:j]))
        else:
            two = sql[i:i + 2]
            j = i + (2 if two in ("||", "<=", ">=", "==", "!=", "<>", "<<", ">>", "->") else 1)
            out.append(Token("op", sql[i:j]))
        i = j
    return out


def _significant(toks: list[Token]) -> list[int]:
    return [i for i, t in enumerate(toks) if t.kind not in ("ws", "comment")]


def table_references(sql: str) -> list[tuple[int, str, bool]]:
    """Where `sql` names a table: (token index, name, whether an alias follows), for every name after FROM, JOIN,
    INTO, UPDATE (with OR <conflict>) or IN, and every further name in a comma list of FROM. A name followed by
    '(' (a table-valued function such as json_each) or by '.' (a schema) is not one."""
    toks = tokens(sql)
    sig = _significant(toks)
    out = []
    depth = 0
    from_depths: list[int] = []  # depths at which a FROM list is open

    def name_at(k: int, column_list: bool = False) -> tuple[int, str, bool] | None:
        """The table name at significant token k; with column_list (after INTO) a '(' after it opens the
        columns written, not a function's arguments."""
        if k >= len(sig):
            return None
        t = toks[sig[k]]
        if t.kind not in ("word", "ident"):
            return None
        if t.kind == "word" and t.text.lower() in _KEYWORDS:
            return None
        nxt = toks[sig[k + 1]] if k + 1 < len(sig) else None
        if nxt is not None and (nxt.text == "." or (nxt.text == "(" and not column_list)):
            return None
        alias = False
        if nxt is not None and nxt.kind in ("word", "ident"):
            alias = nxt.kind == "ident" or nxt.text.lower() not in _FROM_END | {"set", "default", "values", "select",
                                                                                 "as", "indexed", "not"}
            alias = alias or nxt.text.lower() == "as"
        return sig[k], t.name, alias

    for k, idx in enumerate(sig):
        t = toks[idx]
        if t.text == "(":
            depth += 1
            continue
        if t.text == ")":
            while from_depths and from_depths[-1] >= depth:
                from_depths.pop()
            depth -= 1
            continue
        if t.text == ";":
            from_depths.clear()
            continue
        if t.kind == "word":
            word = t.text.lower()
            if from_depths and from_depths[-1] == depth and word in _FROM_END:
                from_depths.pop()
            if word in _TABLE_BEFORE:
                j = k + 1
                if word == "update" and j < len(sig) and toks[sig[j]].text.lower() == "or":
                    j += 2 if j + 1 < len(sig) and toks[sig[j + 1]].text.lower() in _CONFLICT else 1
                ref = name_at(j, column_list=word == "into")
                if ref is not None:
                    out.append(ref)
                if word == "from":
                    from_depths.append(depth)
            continue
        if t.text == "," and from_depths and from_depths[-1] == depth:
            ref = name_at(k + 1)
            if ref is not None:
                out.append(ref)
    return out


def rewrite_tables(sql: str, names: dict[str, str]) -> str:
    """`sql` with each table name in `names` (lower case -> the name to read instead) replaced, both where it
    names a table and where it qualifies a column (tasks._id -> "_base_tasks"._id), so a qualified column
    resolves to the same table as before, by SQLite's innermost-table rule. No alias is added: SQLite before 3.48
    or so (3.45 on casablanca) refuses an alias on the table an INSERT, UPDATE or DELETE inside a trigger writes."""
    toks = tokens(sql)
    sig = _significant(toks)
    for idx, name, _ in table_references(sql):
        target = names.get(name.lower())
        if target is not None:
            toks[idx] = Token("ident", q(target))
    for k, idx in enumerate(sig[:-1]):  # a qualifier: <table>.<column>, not <schema>.<table>.<column>
        t = toks[idx]
        if t.kind in ("word", "ident") and toks[sig[k + 1]].text == "." and (k == 0 or toks[sig[k - 1]].text != "."):
            target = names.get(t.name.lower())
            if target is not None and not (k + 3 < len(sig) and toks[sig[k + 3]].text == "."):
                toks[idx] = Token("ident", q(target))
    return "".join(t.text for t in toks)


# Words followed by '(' that are SQL syntax, not a function call.
_NOT_CALLS = {"in", "exists", "not", "and", "or", "values", "as", "using", "over", "filter", "on", "when", "then",
              "else", "case", "select", "from", "where", "is", "like", "glob", "between", "into", "set", "returning",
              "conflict", "do", "partition", "by", "with", "recursive", "union", "all", "except", "intersect", "key",
              "check", "unique", "references", "default", "table", "view", "trigger", "limit", "offset", "join"}


def function_calls(sql: str) -> set[str]:
    """The names called as functions in `sql` (lower case): a word followed by '(' that is not SQL syntax."""
    toks = tokens(sql)
    sig = _significant(toks)
    out = set()
    for k, idx in enumerate(sig[:-1]):
        t, nxt = toks[idx], toks[sig[k + 1]]
        if t.kind == "word" and nxt.text == "(" and t.text.lower() not in _NOT_CALLS:
            out.add(t.text.lower())
    return out


def call_arguments(sql: str, name: str) -> list[list[Token | None]]:
    """Each call of the function `name` in `sql` (outside strings and comments): its arguments, each the one token
    it is when it is a single token (a literal, a name), else None."""
    toks = tokens(sql)
    sig = _significant(toks)
    out = []
    for k, idx in enumerate(sig[:-1]):
        t = toks[idx]
        if t.kind != "word" or t.text.lower() != name.lower() or toks[sig[k + 1]].text != "(":
            continue
        args: list[list[Token]] = [[]]
        depth = 0
        for j in sig[k + 2:]:
            u = toks[j]
            if u.text == "(":
                depth += 1
            elif u.text == ")":
                if depth == 0:
                    break
                depth -= 1
            elif u.text == "," and depth == 0:
                args.append([])
                continue
            args[-1].append(u)
        out.append([a[0] if len(a) == 1 else None for a in args] if args != [[]] else [])
    return out


_CLOCK_WORDS = {"current_timestamp", "current_date", "current_time"}
_CLOCK_STRINGS = {"now", "localtime", "utc"}


def clock_uses(sql: str) -> list[str]:
    """SQL's own clock in `sql`: 'now', the zone modifiers 'localtime' and 'utc', and CURRENT_TIMESTAMP and its
    kin. Compiled SQL reads the time from exoapp_now(<stored form>) instead (timeforms.py)."""
    found = []
    for t in tokens(sql):
        if t.kind == "string" and t.name[1:-1].strip().lower() in _CLOCK_STRINGS:
            found.append(t.text)
        elif t.kind == "word" and t.text.lower() in _CLOCK_WORDS:
            found.append(t.text)
    return found


def replace_word(sql: str, word: str, text: str) -> str:
    """`sql` with every occurrence of the placeholder `word` (e.g. '{row}') outside strings, quoted names and
    comments replaced by `text`."""
    out, code = [], []
    for t in tokens(sql):
        if t.kind in ("string", "comment", "ident"):
            out.append("".join(code).replace(word, text))
            code = []
            out.append(t.text)
        else:
            code.append(t.text)
    out.append("".join(code).replace(word, text))
    return "".join(out)


def replace_pseudo(sql: str, rows: dict[str, Any]) -> str:
    """`sql` with each NEW.<column> or OLD.<column> (outside strings and comments, the column bare or quoted) put
    as rows["NEW"](column) or rows["OLD"](column) gives; a row `rows` does not name, or a None given, keeps the
    text. How the layer gives a trigger's statements the row each one is meant to see (layer.py)."""
    toks = tokens(sql)
    sig = _significant(toks)
    out = list(toks)
    for k in range(len(sig) - 2):
        i, dot, col = sig[k], sig[k + 1], sig[k + 2]
        t = toks[i]
        if t.kind != "word" or t.text.upper() not in rows or toks[dot].text != "." \
                or toks[col].kind not in ("word", "ident") or (k > 0 and toks[sig[k - 1]].text == "."):
            continue
        text = rows[t.text.upper()](toks[col].name)
        if text is None:
            continue
        out[i] = Token("op", text)
        for j in range(i + 1, col + 1):
            out[j] = Token("ws", "")
    return "".join(t.text for t in out)


def pseudo_columns(sql: str, row: str) -> set[str]:
    """The columns `sql` reads of the pseudo-row `row` (NEW or OLD), lower case."""
    found: set[str] = set()

    def see(column: str) -> None:
        found.add(column.lower())

    replace_pseudo(sql, {row.upper(): see})
    return found


def has_word(sql: str, word: str) -> bool:
    """Whether the placeholder `word` occurs in `sql` outside strings, quoted names and comments."""
    return replace_word(sql, word, "\0") != sql


def statements(text: str) -> list[str]:
    """Statements split on ';' outside strings, quoted names and comments, each without its ';'. A trigger body
    is one statement list, so CREATE TRIGGER cannot appear in compiled SQL."""
    out, buf, depth = [], [], 0
    for t in tokens(text):
        if t.text == "(":
            depth += 1
        elif t.text == ")":
            depth -= 1
        if t.text == ";" and depth == 0:
            out.append("".join(buf).strip())
            buf = []
            continue
        buf.append(t.text)
    rest = "".join(buf).strip()
    if rest:
        out.append(rest)
    return [s for s in out if s]


def strip_trailing_semicolon(sql: str) -> str:
    return sql.strip().rstrip(";").strip()
