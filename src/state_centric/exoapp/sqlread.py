"""Reading SQL without a database: where its words, strings and comments end, and by which columns a rule looks up rows.

    tokens(sql, bodies=True)          PostgreSQL text as (kind, text) tokens, whose texts join back to it
    statements(sql)                   the statements of a user's text, each without its white space and comments
    word(token)                       the name a word or a quoted name stands for
    lookups(sql, schema, own=None)    the columns by which the SQL finds rows of the schema's tables

Tokens. The agent interface lets a user's text through for the words it finds in it (agent_interface.classify), so a string or
a comment that ends elsewhere for PostgreSQL would hide a command from it. The tokens are those of PostgreSQL 16's scanner
(src/backend/parser/scan.l, with standard_conforming_strings on), also where they are not what Python would make of the text:
- White space is space, tab, newline, return, form feed and vertical tab. A no-break space is a letter.
- A letter is an ASCII letter, _ or any character above ASCII; a name goes on with letters, digits and $, so that a$x$ is one
  name and no dollar quote, and x_E'...' a name and a plain string. Only ASCII letters have another case: the Kelvin sign is
  no k.
- A comment that begins with -- ends at a newline or a return. One that begins with /* may hold others.
- E'...' has escapes with a backslash, the other strings have none. A string goes on with the next one when white space with a
  newline stands between them, line comments allowed, and then E'...' keeps its escapes.
- A dollar quote's tag is letters and digits, and it begins with a letter.
What PostgreSQL would refuse (a string left open, a letter right after a number) is read somehow, to the end of the text.

Lookups. Which columns those are decides which indexes the framework makes (pg.py, Indexes). The SQL is an expression (a
policy, an access condition), a query (a state constraint) or the PL/pgSQL statements of a trigger body. It is read word by
word, not parsed whole: a comparison it does not understand is left out, which costs an index and changes no result.
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass, field

from .schema import StateSchema

FULL = "exoapp_full"  # the schema of the full views, the tables as the access conditions read them (pg.py)

_SPACE = r" \t\n\r\f\v"
_LETTER = r"A-Za-z_\x80-\U0010ffff"
_DIGITS = "[0-9]+(?:_[0-9]+)*"
_TOKEN = re.compile(rf"""
    (?P<ws>[{_SPACE}]+)
  | (?P<comment>--[^\n\r]*)
  | (?P<nested>/\*)
  | (?P<string>(?:[BbNnXx]|[Uu]&)?')
  | (?P<escaped>[Ee]')
  | (?P<ident>(?:[Uu]&)?"[^"]*(?:""[^"]*)*(?:"|\Z))
  | (?P<dollar>\$(?:[{_LETTER}][{_LETTER}0-9]*)?\$)
  | (?P<word>[{_LETTER}][{_LETTER}0-9$]*)
  | (?P<number>0[xX](?:_?[0-9A-Fa-f])+|0[oO](?:_?[0-7])+|0[bB](?:_?[01])+
              |(?:{_DIGITS}(?:\.(?:{_DIGITS})?)?|\.{_DIGITS})(?:[eE][+-]?{_DIGITS})?)
  | (?P<op>::|.)
""", re.S | re.X)
_IN_COMMENT = re.compile(r"/\*|\*/")
_IN_STRING = {"string": re.compile("''|'"), "escaped": re.compile(r"\\.|''|'", re.S)}
_BETWEEN_STRINGS = re.compile(rf"(?P<ws>[{_SPACE}]+)|--[^\n\r]*")
_ASCII_LOWER = {ord(c): c.lower() for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}

# PostgreSQL 16's reserved key words (pg_get_keywords() categories R and T): a column a port keeps from the app may be
# one (Firefly III's transaction_journals."order", exports."end"), and bare it is a syntax error.
RESERVED = frozenset("""all analyse analyze and any array as asc asymmetric authorization binary both case cast check
collate collation column concurrently constraint create cross current_catalog current_date current_role
current_schema current_time current_timestamp current_user default deferrable desc distinct do else end except false
fetch for foreign freeze from full grant group having ilike in initially inner intersect into is isnull join lateral
leading left like limit localtime localtimestamp natural not notnull null offset on only or order outer overlaps
placing primary references returning right select session_user similar some symmetric system_user table tablesample
then to trailing true union unique user using variadic verbose when where window with""".split())
# What may follow a table's name and is not the name the statement gives it.
NOT_ALIAS = RESERVED | {"set", "values", "matched", "loop", "conflict", "over", "partition", "rows", "range"}
# The PL/pgSQL words after which another statement or expression begins.
_NEXT = {"then", "loop", "else", "begin", "declare", "if", "elsif", "while", "end", "for", "foreach", "return", "perform",
         "exit", "continue", "raise"}
_CONSTANT = {"true", "false", "null", "default", "current_date", "current_timestamp", "current_time", "localtime",
             "localtimestamp"}


def tokens(sql: str, *, bodies: bool = True) -> list[tuple[str, str]]:
    """PostgreSQL text as (kind, text) tokens, whose texts join back to it: ws, comment, string, ident (a quoted name),
    dollar, word, number and op. A dollar quote's tag is a token of its own and what it encloses is read as code: in the
    SQL of rules a dollar quote holds a function's or a DO block's body. With bodies=False it is a string, as in a user's
    statement."""
    return _tokens(sql, True) if bodies else list(_statement_tokens(sql))


@functools.lru_cache(maxsize=16)  # the agent interface reads each statement several times over
def _statement_tokens(sql: str) -> tuple[tuple[str, str], ...]:
    return tuple(_tokens(sql, False))


def _tokens(sql: str, bodies: bool) -> list[tuple[str, str]]:
    out, i, n = [], 0, len(sql)
    while i < n:
        m = _TOKEN.match(sql, i)
        kind, j = m.lastgroup, m.end()
        if kind == "nested":
            kind, j = "comment", _comment_end(sql, j)
        elif kind in _IN_STRING:
            kind, j = "string", _string_end(sql, j, _IN_STRING[kind])
        elif kind == "dollar" and not bodies:
            end = sql.find(m.group(), j)
            kind, j = "string", n if end < 0 else end + len(m.group())
        out.append((kind, sql[i:j]))
        i = j
    return out


def _comment_end(sql: str, i: int) -> int:
    """Where the comment ends that began with the /* before i."""
    depth = 1
    for m in _IN_COMMENT.finditer(sql, i):
        depth += 1 if m.group() == "/*" else -1
        if depth == 0:
            return m.end()
    return len(sql)


def _string_end(sql: str, i: int, inside: re.Pattern[str]) -> int:
    """Where the string ends that began with the quote before i, with those that go on with it."""
    while m := inside.search(sql, i):
        i = m.end()
        if m.group() != "'":
            continue
        j, newline = i, False
        while gap := _BETWEEN_STRINGS.match(sql, j):
            newline = newline or (gap.lastgroup == "ws" and not {"\n", "\r"}.isdisjoint(gap.group()))
            j = gap.end()
        if not newline or not sql.startswith("'", j):
            return i
        i = j + 1
    return len(sql)


def statements(sql: str) -> list[list[tuple[str, str]]]:
    """The statements of a user's text, split at its semicolons, each as its tokens without white space and comments; empty
    ones are dropped, as PostgreSQL drops them."""
    out: list[list[tuple[str, str]]] = [[]]
    for token in tokens(sql, bodies=False):
        if token == ("op", ";"):
            out.append([])
        elif token[0] not in ("ws", "comment"):
            out[-1].append(token)
    return [s for s in out if s]


def word(token: tuple[str, str] | None) -> str:
    """A word's or quoted name's name, lower case for a word; another token's text."""
    if token is None:
        return ""
    kind, text = token
    if kind == "ident":
        return text[text.index('"') + 1:-1].replace('""', '"')
    if kind == "word":
        return text.lower() if text.isascii() else text.translate(_ASCII_LOWER)
    return text


@dataclass(frozen=True)
class Lookup:
    """Rows of a table found by equality in these columns together."""
    table: str
    columns: frozenset[str]


@dataclass
class Read:
    """What `lookups` found: the lookups, and the pairs of (table, column) that some `=` compares, "me" in place of one
    for a comparison with me()."""
    lookups: set[Lookup] = field(default_factory=set)
    pairs: set[tuple[tuple[str, str], tuple[str, str] | str]] = field(default_factory=set)


class _Scope:
    """A SELECT, UPDATE or DELETE: the schema's tables it reads, by the name it knows each as, its comparisons (where the
    `=` or IN stands, and in which parenthesis) and the columns that a JOIN … USING compares."""

    def __init__(self, tables: dict[str, str] | None = None):
        self.tables = dict(tables or {})
        self.compared: list[tuple[int, int]] = []
        self.using: list[str] = []


@dataclass
class _Side:
    """One side of a comparison."""
    kind: str  # column, me, constant, or other (an expression, a subquery, a list)
    alias: str | None = None
    column: str = ""
    cast: str | None = None


def lookups(sql: str, schema: StateSchema, own: str | None = None, known_as: str | None = None) -> Read:
    """By which columns `sql` finds rows of the schema's tables, named <app>.<table> or as the full views. A column counts
    when an `=` or an IN (SELECT …) compares it with something that is not in the same row and not a constant: another
    table's column, NEW or OLD, a variable, me(), a subquery. The columns that one SELECT, UPDATE or DELETE compares so
    for one table are one lookup, but those that stand beside an OR are each their own. A policy's condition is about a row
    of its own table: `own`, which it may also call `known_as`.

    In EXISTS (SELECT 1 FROM members m WHERE m.team_id = teams.id AND m.user_id = me()) the lookup is members by team_id
    and user_id together; teams.id is given there."""
    toks = [t for t in tokens(sql) if t[0] not in ("ws", "comment")]
    words = [word(t) for t in toks]
    names = {t.name: t for t in schema.tables}
    lower = {t.name.lower(): t.name for t in schema.tables}
    n = len(toks)

    def at(k: int) -> str:
        return words[k] if 0 <= k < n else ""

    def is_name(k: int) -> bool:
        return 0 <= k < n and (toks[k][0] == "ident" or toks[k][0] == "word" and words[k] not in RESERVED)

    # the scopes, their tables, and which parentheses hold an OR
    top = _Scope({name: own for name in (own, known_as) if name} if own else None)
    scopes, here, group, cases = [top], top, 0, 0
    outer: list[tuple[_Scope, int]] = []  # what the open parentheses return to
    inside: list[int | None] = [None]  # each parenthesis's own one within the same scope
    has_or, setting = [False], [False]  # of each parenthesis; setting: in it an UPDATE's SET list is open

    def new_group(parent: int | None) -> int:
        inside.append(parent)
        has_or.append(False)
        setting.append(False)
        return len(inside) - 1

    k = 0
    while k < n:
        kind, w = toks[k][0], words[k]
        if kind == "op" and w == "(":
            outer.append((here, group))
            if k + 1 < n and toks[k + 1][0] == "word" and at(k + 1) in ("select", "with", "insert", "update", "delete"):
                here, group = _Scope(), new_group(None)
                scopes.append(here)
            else:
                group = new_group(group)
        elif kind == "op" and w == ")":
            if outer:
                here, group = outer.pop()
        elif kind == "word" and w == "case" and at(k - 1) != "end":  # an expression, or PL/pgSQL's statement
            cases += 1
        elif kind == "word" and cases and w in ("then", "else", "end"):
            cases -= w == "end"
        elif (kind == "op" and w == ";") or (kind == "word" and w in _NEXT and not own and not outer):
            here, group, outer = _Scope(), new_group(None), []
            scopes.append(here)
        elif kind == "word" and w in ("union", "except", "intersect"):
            here, group = _Scope(), new_group(None)
            scopes.append(here)
        elif kind == "word" and w == "or":
            has_or[group] = True
        elif kind == "word" and w == "set":
            setting[group] = True  # UPDATE … SET a = b: no comparison
        elif kind == "word" and w in ("where", "from", "returning"):
            setting[group] = False
        elif kind == "word" and w == "using" and at(k + 1) == "(" and is_name(k + 2):
            while at(k + 1) in ("(", ","):
                here.using.append(at(k + 2))
                k += 2
        elif kind == "word" and w in (schema.name.lower(), FULL) and at(k + 1) == "." and is_name(k + 2) and at(k + 3) != "(":
            table = words[k + 2] if words[k + 2] in names else lower.get(words[k + 2].lower())
            if table is not None and at(k - 1) != "into":  # an INSERT's target is not read
                j = k + 3 + (at(k + 3) == "as")
                named = is_name(j) and at(j) not in NOT_ALIAS and at(j + 1) != "."
                here.tables[words[j] if named else table] = table
            k += 2
        elif kind == "op" and w == "=" and at(k - 1) not in ("<", ">", "!", ":") and not setting[group]:
            here.compared.append((k, group))
        elif kind == "word" and w == "in" and at(k + 1) == "(" and at(k + 2) in ("select", "with"):
            here.compared.append((k, group))
        k += 1

    def left(k: int) -> _Side:
        j, cast = k - 1, None
        if at(j - 1) == "::":
            cast, j = words[j], j - 2
        if words[max(0, j - 2):j + 1] == ["me", "(", ")"]:
            return _Side("me")
        if j >= 0 and (toks[j][0] in ("string", "number") or toks[j][0] == "word" and words[j] in _CONSTANT):
            return _Side("constant")
        if is_name(j):
            return _Side("column", words[j - 2] if at(j - 1) == "." and j >= 2 else None, words[j], cast)
        return _Side("other")

    def right(k: int) -> _Side:
        j = k + 1 + (at(k + 1) == "-")
        if j < n and (toks[j][0] in ("string", "number") or toks[j][0] == "word" and words[j] in _CONSTANT):
            return _Side("constant")
        if at(j) == "(" and at(j + 1) == "select" and words[j + 2 + 2 * (at(j + 2) == "exoapp"):][:4] == ["me", "(", ")", ")"]:
            return _Side("me")
        j += 2 * (at(j) == "exoapp" and at(j + 1) == ".")
        if words[j:j + 3] == ["me", "(", ")"]:
            return _Side("me")
        if is_name(j):
            alias, column, after = (words[j], at(j + 2), j + 3) if at(j + 1) == "." else (None, words[j], j + 1)
            if at(after) != "(":
                return _Side("column", alias, column, at(after + 1) if at(after) == "::" else None)
        return _Side("other")

    def stored(scope: _Scope, side: _Side) -> tuple[str, str, str] | None:
        """(alias, table, column) when the side is a column of a table that this very scope reads, as it is stored."""
        if side.kind != "column":
            return None
        found = {(alias, table) for alias, table in scope.tables.items()
                 if side.alias in (None, alias) and names[table].column(side.column) is not None}
        if side.alias is None and len({table for _, table in found}) == 1:
            found = {sorted(found)[0]}
        if len(found) != 1:
            return None
        [(alias, table)] = found
        kind = names[table].column(side.column).type
        if side.cast not in (None, *{"text": ("text",), "integer": ("bigint", "int8", "integer", "int", "int4")}.get(kind, ())):
            return None  # an index on the column does not serve the column in another type
        return alias, table, side.column

    def beside_or(group: int | None) -> bool:
        while group is not None:
            if has_or[group]:
                return True
            group = inside[group]
        return False

    out = Read()
    for scope in scopes:
        together: dict[tuple[str, str], set[str]] = {}
        for k, group in scope.compared:
            sides = left(k), (right(k) if words[k] == "=" else _Side("other"))
            columns = [stored(scope, s) for s in sides]
            for (mine, theirs), other in zip((columns, columns[::-1]), (sides[1], sides[0])):
                if mine is None:
                    continue
                if other.kind == "me":
                    out.pairs.add((mine[1:], "me"))
                elif other.kind == "column":
                    linked = theirs or _elsewhere(other, scope, scopes, names)
                    if linked is not None:
                        out.pairs.add((mine[1:], linked[-2:]))
                if other.kind == "constant" or (theirs is not None and theirs[0] == mine[0]):
                    continue
                if beside_or(group):
                    out.lookups.add(Lookup(mine[1], frozenset({mine[2]})))
                else:
                    together.setdefault(mine[:2], set()).add(mine[2])
        for column in scope.using:
            joined = [(alias, table) for alias, table in scope.tables.items() if names[table].column(column) is not None]
            for one in joined if len(joined) > 1 else ():
                together.setdefault(one, set()).add(column)
                out.pairs |= {((one[1], column), (table, column)) for _, table in joined if table != one[1]}
        out.lookups |= {Lookup(table, frozenset(columns)) for (_, table), columns in together.items()}
    return out


def _elsewhere(side: _Side, scope: _Scope, scopes: list[_Scope], names: dict) -> tuple[str, str] | None:
    """(table, column) of a column that belongs to a table of another scope, when its alias names the same table in every
    scope that has it."""
    tables = {s.tables[side.alias] for s in scopes if s is not scope and side.alias in s.tables}
    if len(tables) != 1:
        return None
    table = tables.pop()
    return (table, side.column) if names[table].column(side.column) is not None else None
