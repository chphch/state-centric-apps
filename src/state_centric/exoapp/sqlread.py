"""Reading SQL without a database: where its words, strings and comments end.

    tokens(sql, bodies=True)          PostgreSQL text as (kind, text) tokens, whose texts join back to it
    statements(sql)                   the statements of a user's text, each without its white space and comments
    word(token)                       the name a word or a quoted name stands for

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
"""
from __future__ import annotations

import functools
import re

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
