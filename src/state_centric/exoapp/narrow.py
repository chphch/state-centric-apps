"""Which rows a transaction can have made break a state constraint, so that a COMMIT looks at those and not at whole tables.

    narrow(rid, sql, schema)   the narrowed form of a constraint's query (a Narrow), or the reason why it has none (a str)
    functions()                the SQL functions that a built database does the rest with (pg.py makes them in exoapp_sys)

A constraint's query names every row that breaks it, and reads whole tables to do so. After a transaction most of those rows
are as they were, and so is all that the query reads for them. The narrowed query names the others only.

What it looks at. The query is one or more SELECTs joined by UNION, the branches. Each goes through the rows of one table, its
subject (the first of its FROM), and reads other tables in joins and subqueries. Such a read is linked when an equality that
must hold for its rows, a top-level condition of the WHERE or ON it stands under, compares a column of it with a column of a
table that is the subject or linked itself. In

    SELECT d.id FROM entries d JOIN items i ON i.id = d.item_id
     WHERE NOT EXISTS (SELECT 1 FROM kinds k WHERE k.kind = i.kind AND k.field = d.field)

the subject is d, i is linked to d, and k to d (and to i). For each changed row, in its old and its new version, the
narrowed query follows the links to the subject's rows and evaluates the branch for those: here a changed item leads to the
entries of that item. A branch that groups goes through its groups instead: the units it is evaluated for are the values of
the subject's columns in GROUP BY.

Why it misses nothing. Let D0 be the state before the transaction and D1 the state after it, and take a unit u of the
subject that no changed row, old or new, leads to by links through the rows of D1. The subject's rows of u are the same in
D0 and D1, or u would be the unit of a changed row. Going outwards along the links, the rows of a table that equal in the
linked columns a row reached before are the same too, or the changed one would lead to u. All other rows of that table
make the equality false or NULL, so no combination of rows with one of them passes the condition: they are not in what the
join or the subquery yields. (A row on the right of a LEFT JOIN also decides whether the left row stands alone. Under ON that
is so only for rows that pass it. Under WHERE the lone row fails the equality as well, with NULL in the column.) So the
branch reads the same for u in D0 and D1 and yields the same: what it yields in D1 and not in D0 belongs to units that a
changed row leads to, and those are evaluated. A changed row of a table that is read but not linked may matter to every
unit: then the whole branch is evaluated.

What that rests on, and who sees to it:
 - The query is what this module took it for. PostgreSQL decides that when the app state is built (narrow_down): `canonical`
   is the query with a parenthesis around every condition that was taken for one of its own, and PostgreSQL has to read it
   as the very query of the rule (pg_get_viewdef), else a condition was not where it seemed to be; it has to find each table
   in the query as often as this module did (`tables`); and no branch may look at more than one unit, by an aggregate or a
   window. Two reads of a branch may not share a name when one stands within the other, so a name says which read is meant.
 - The query depends on nothing but the rows (impure): it calls immutable functions of PostgreSQL's own only, casts nothing
   whose text depends on a setting, and reads plain tables, by their columns.
 - Every changed row is known. A trigger per statement (log_rows) notes the rows of a table that the constraints read, from
   PostgreSQL's own record of what the statement changed (its transition tables), whoever wrote them: a user, a trigger, a
   foreign key's cascade. An update of columns that no constraint reads is no change here, and of the others the note says
   which columns changed. More than MANY rows of one table are not noted one by one: then the constraints that read the
   table are evaluated in full. So they are while a statement has not ended whose rows are to be noted (exoapp.open).
A query that is not what the first asks for is evaluated in full, but only after a change of what it reads; one that depends on
more than the rows (exoapp_sys.constraints.pure is false) at every COMMIT of a transaction that wrote one of its tables.
exoapp_sys.constraints.why says what stood in the way.

The rows that broke a constraint before the transaction do not count against it (pg.py, step 4), so they have to be known.
Mostly there are none, and exoapp_sys.constraints.clean says so: find_broken looks at all rows and sets it when the app
state is built, after an upgrade and when the app server starts. No transaction ends with a row newly broken, so it stays
true, until rows are written past the checks (a load with session_replication_role = replica, a TRUNCATE), which unsets it.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Iterator

from .schema import StateSchema
from .sqlread import NOT_ALIAS, RESERVED, tokens, word

KEY = "<<key>>"  # in Way.sql: the columns of the subject's primary key, "alias"."column", … (the database knows them)
MANY = 2000  # changed rows of one table that are noted one by one
FEW = 200  # changed rows of one table for which PostgreSQL need not look at it anew


@dataclass
class Way:
    """A branch for the units that changed rows of `tables` lead to, or all of it when such rows may matter to every unit; to
    be evaluated when there are such rows. It asks exoapp_sys.changed(rid, NULL::<table>) for them."""
    sql: str
    tables: list[str]


@dataclass
class Branch:
    """One SELECT of the query."""
    sql: str  # as it is
    bare: str  # without what it says of a row: SELECT 1 FROM …
    tables: list[str]  # what it reads
    ways: list[Way] = field(default_factory=list)  # none: all of it is evaluated when one of its tables has changed
    subject: tuple[str, str] | None = None  # whose units those are, (table, alias), when they are its rows
    groups: bool = False  # or that it groups


@dataclass
class Narrow:
    """The narrowed form of a constraint's query."""
    canonical: str
    branches: list[Branch] = field(default_factory=list)
    tables: Counter = field(default_factory=Counter)  # table -> how often the query reads it
    columns: set[tuple[str, str]] = field(default_factory=set)  # (table, column) that must be known of a changed row
    lookups: set[tuple[str, frozenset[str]]] = field(default_factory=set)  # (table, the columns) it finds rows by, together


class _No(Exception):
    """The query is not one this module narrows."""


@dataclass(frozen=True)
class _Link:
    """An equality that rows of a read have to meet: as text, the read's own column and the other's."""
    text: str
    mine: str
    other: str


@dataclass(eq=False)
class _Read:
    """One table in a FROM clause, by the name it has there."""
    table: str
    alias: str
    inner: bool  # not on the right of a LEFT JOIN
    links: dict[_Read, list[_Link]] = field(default_factory=dict)  # by the read that it is linked to


@dataclass(eq=False)
class _Select:
    """A SELECT: what its FROM names, each a _Read or None (a subquery, a function), and the SELECT it stands in."""
    outer: _Select | None
    names: dict[str, _Read | None] = field(default_factory=dict)

    def find(self, name: str) -> _Read | None:
        at: _Select | None = self
        while at is not None and name not in at.names:
            at = at.outer
        return at.names[name] if at is not None else None


@dataclass
class _Clauses:
    """Where the clauses of a SELECT stand, as token positions; None for one that is not there."""
    first: int
    end: int
    from_: int | None = None
    where: int | None = None
    group: int | None = None
    having: int | None = None

    def after(self, k: int) -> int:
        """Where the clause that begins at k ends."""
        return min([x for x in (self.from_, self.where, self.group, self.having) if x is not None and x > k] + [self.end])


def narrow(rid: str, sql: str, schema: StateSchema) -> Narrow | str:
    """The narrowed form of the query `sql` of the state constraint `rid`, or why there is none. The tables are named
    <app>.<table> in both."""
    try:
        return _Reader(sql, schema).narrowed(rid)
    except _No as e:
        return str(e)


class _Reader:
    """The query's tokens, and what was found in them."""

    def __init__(self, sql: str, schema: StateSchema):
        self.schema = schema
        self.text = "".join(" " if kind == "comment" else text for kind, text in tokens(sql)).strip().rstrip(";")
        self.toks: list[tuple[str, str]] = []
        self.start: list[int] = []
        at = 0
        for kind, text in tokens(self.text):
            if kind == "dollar":
                raise _No("a dollar quote")
            if kind != "ws":
                self.toks.append((kind, text))
                self.start.append(at)
            at += len(text)
        self.close = self._pairs()
        self.marks: dict[int, str] = {}  # the parentheses `canonical` adds, by where they stand in the text
        self.reads: list[_Read] = []
        self.known: set[tuple[_Read, str]] = set()  # columns that a condition says are not NULL

    # ── the words ──────────────────────────────────────────────────────────────────────────────────────────────────
    def _pairs(self) -> dict[int, int]:
        """Where each parenthesis, bracket and CASE ends."""
        out, open_ = {}, []
        for k, (kind, text) in enumerate(self.toks):
            w = text.lower() if kind == "word" else text if kind == "op" else ""
            if w in ("(", "[", "case"):
                open_.append((k, {"(": ")", "[": "]", "case": "end"}[w]))
            elif w in (")", "]") or (w == "end" and open_ and open_[-1][1] == "end"):
                if not open_ or open_[-1][1] != w:
                    raise _No("parentheses that do not match")
                out[open_.pop()[0]] = k
        if open_:
            raise _No("parentheses that do not match")
        return out

    def key(self, k: int) -> str:
        """A key word in lower case or a sign; "" for a name in quotes, a string, a number and past the end."""
        if not 0 <= k < len(self.toks):
            return ""
        kind, text = self.toks[k]
        return text.lower() if kind == "word" else text if kind == "op" else ""

    def is_name(self, k: int) -> bool:
        return 0 <= k < len(self.toks) and (self.toks[k][0] == "ident" or
                                            self.toks[k][0] == "word" and self.key(k) not in RESERVED)

    def top(self, a: int, b: int) -> Iterator[int]:
        """The tokens from a to b that stand in no parenthesis, bracket or CASE of their own; of those the first token."""
        while a < b:
            yield a
            a = self.close.get(a, a) + 1

    def begins(self, k: int) -> int:
        return self.start[k]

    def ends(self, k: int) -> int:
        """Where the text of the tokens before k ends."""
        return self.start[k - 1] + len(self.toks[k - 1][1])

    def part(self, a: int, b: int, add: dict[int, str] | None = None) -> str:
        """The text of the tokens from a to b as `canonical` has it, with what `add` puts in besides."""
        lo, hi = self.begins(a), self.ends(b)
        out, at = [], lo
        for k in sorted(x for x in {*self.marks, *(add or {})} if lo <= x <= hi):
            out += [self.text[at:k], self.marks.get(k, ""), (add or {}).get(k, "")]
            at = k
        return "".join(out) + self.text[at:hi]

    # ── the query ──────────────────────────────────────────────────────────────────────────────────────────────────
    def split(self, a: int, b: int) -> list[tuple[int, int]]:
        """The SELECTs that UNION, INTERSECT and EXCEPT join between a and b."""
        out, first = [], a
        for k in [*(k for k in self.top(a, b) if self.key(k) in ("union", "intersect", "except")), b]:
            out.append((first, k))
            first = k + 1 + (self.key(k + 1) in ("all", "distinct"))
        return out

    def select(self, a: int, b: int, outer: _Select | None) -> tuple[_Clauses, _Select]:
        if self.key(a) != "select":
            raise _No(f"{self.key(a) or 'something'} in place of a SELECT")
        c, here = _Clauses(a, b), _Select(outer)
        for k in self.top(a + 1, b):
            w = self.key(k)
            if w == "from" and self.key(k - 1) != "distinct" and c.from_ is None:  # IS DISTINCT FROM is no clause
                c.from_ = k
            elif w == "where" and c.where is None:
                c.where = k
            elif w == "group" and self.key(k + 1) == "by" and c.group is None:
                c.group = k
            elif w == "having" and c.having is None:
                c.having = k
            elif w in ("limit", "offset", "fetch", "for", "window", "into") or (w == "order" and outer is None):
                raise _No(w.upper())
        if c.from_ is not None:
            self.from_clause(c.from_ + 1, c.after(c.from_), here)
        if c.where is not None:
            self.conditions(c.where + 1, c.after(c.where), here, [r for r in here.names.values() if r is not None])
        for k in (a, c.group, c.having):
            if k is not None:
                self.within(k + 1, c.after(k), here)
        return c, here

    def within(self, a: int, b: int, here: _Select) -> None:
        """Read the subqueries of an expression."""
        k = a
        while k < b:
            if self.key(k) == "(" and self.key(k + 1) in ("select", "with"):
                for arm in self.split(k + 1, self.close[k]):
                    self.select(*arm, here)
                k = self.close[k]
            k += 1

    def joins(self, k: int) -> bool:
        """Whether a join begins at k. left(…) and right(…) are functions."""
        return self.key(k) in ("join", "inner", "cross", "natural", "full") or \
            (self.key(k) in ("left", "right") and self.key(k + 1) in ("join", "outer"))

    def from_clause(self, a: int, b: int, here: _Select) -> None:
        k, read = self.item(a, b, here, inner=True)
        tree = [read] if read else []  # the reads of the join that is being read
        while k < b:
            if self.key(k) == ",":
                k, read = self.item(k + 1, b, here, inner=True)
                tree = [read] if read else []
                continue
            kind = self.key(k)
            if not self.joins(k) or kind in ("right", "full", "natural"):
                raise _No(f"{kind.upper() or 'something'} in a FROM clause")
            k += 1 if kind == "join" else 3 if self.key(k + 1) == "outer" else 2
            if self.key(k - 1) != "join":
                raise _No("a join that is not understood")
            k, read = self.item(k, b, here, inner=kind != "left")
            right = [read] if read else []
            tree += right
            if self.key(k) == "on":
                end = next((x for x in self.top(k + 1, b) if self.key(x) == "," or self.joins(x)), b)
                self.conditions(k + 1, end, here, right if kind == "left" else list(tree))
                k = end
            elif self.key(k) == "using" and self.key(k + 1) == "(":
                k = self.close[k + 1] + 1

    def item(self, k: int, b: int, here: _Select, inner: bool) -> tuple[int, _Read | None]:
        """What follows FROM, a comma or JOIN: a table, a subquery or a function. Where it ends, and the table's read."""
        k += self.key(k) == "lateral"
        table = function = None
        if self.key(k) == "(":
            if self.key(k + 1) != "select":
                raise _No("a parenthesis in a FROM clause")
            self.within(k, k + 1, here)
            k = self.close[k] + 1
        elif [self.key(k), self.key(k + 1)] == [self.schema.name.lower(), "."] and self.is_name(k + 2) \
                and self.key(k + 3) != "(":
            name = word(self.toks[k + 2])
            table = self.schema.table(name)
            if table is None:
                raise _No(f"the table {name}")
            k += 3
        else:
            k += 2 * (self.key(k + 1) == ".")
            if not self.is_name(k) or self.key(k + 1) != "(":
                raise _No("a FROM clause that is not understood")
            function = word(self.toks[k])
            self.within(k + 1, self.close[k + 1], here)
            k = self.close[k + 1] + 1
            k += 2 * (self.key(k) == "with" and self.key(k + 1) == "ordinality")
        k += self.key(k) == "as"
        named = k < b and self.is_name(k) and self.key(k) not in NOT_ALIAS
        alias = word(self.toks[k]) if named else table.name if table else function
        k += named
        if self.key(k) == "(" and k < b:
            if table is not None:
                raise _No("a table whose columns are named anew")
            k = self.close[k] + 1
        if k < b and not (self.key(k) in (",", "on", "using") or self.joins(k)):
            raise _No("a FROM clause that is not understood")
        read = _Read(table.name, alias, inner) if table else None
        if alias is not None:
            at: _Select | None = here
            while at is not None:
                if alias in at.names:
                    raise _No(f"two reads named {alias}, one within the other")
                at = at.outer
            here.names[alias] = read
        if read is not None:
            self.reads.append(read)
        return k, read

    def conditions(self, a: int, b: int, here: _Select, held: list[_Read]) -> None:
        """Read the conditions that AND joins between a and b, each marked: `held` are the reads whose rows have to meet
        them."""
        cuts, between = [], False
        for k in self.top(a, b):
            w = self.key(k)
            if w == "or":
                cuts = []
                break
            if w == "between":
                between = True
            elif w == "and" and between:
                between = False
            elif w == "and":
                cuts.append(k)
        for lo, hi in zip([a, *(k + 1 for k in cuts)], [*cuts, b]):
            if lo >= hi:
                raise _No("a condition that is not understood")
            self.marks[self.begins(lo)] = "("
            self.marks[self.ends(hi)] = ")"
            if self.key(lo) == "(" and self.close[lo] == hi - 1 and self.key(lo + 1) not in ("select", "with"):
                self.conditions(lo + 1, hi - 1, here, held)
                continue
            self.within(lo, hi, here)
            self.link(lo, hi, here, held)
            if hi - lo == 6 and [self.key(k) for k in (lo + 1, lo + 3, lo + 4, lo + 5)] == [".", "is", "not", "null"]:
                if (r := here.find(word(self.toks[lo]))) in held:
                    self.known.add((r, word(self.toks[lo + 2])))

    def link(self, a: int, b: int, here: _Select, held: list[_Read]) -> None:
        """Note a condition `x.c = y.d` as the way from one of its reads to the other."""
        def side(k: int) -> tuple[int, str, str] | None:
            if self.is_name(k) and self.key(k + 1) == "." and self.is_name(k + 2):
                end = k + 3 + 2 * (self.key(k + 3) == "::" and self.toks[k + 4][0] == "word")
                return end, word(self.toks[k]), word(self.toks[k + 2])
            return None

        one = side(a)
        two = side(one[0] + 1) if one and self.key(one[0]) == "=" else None
        if two is None or two[0] != b:
            return
        reads = here.find(one[1]), here.find(two[1])
        if None in reads or reads[0] is reads[1]:
            return
        for mine, other, x, y in ((reads[0], reads[1], one[2], two[2]), (reads[1], reads[0], two[2], one[2])):
            if mine in held:
                mine.links.setdefault(other, []).append(_Link(self.text[self.begins(a):self.ends(b)], x, y))

    # ── the narrowed query ─────────────────────────────────────────────────────────────────────────────────────────
    def narrowed(self, rid: str) -> Narrow:
        parts, n = [], len(self.toks)
        if any(self.key(k) in ("intersect", "except") for k in self.top(0, n)):
            raise _No("INTERSECT or EXCEPT")
        if KEY in self.text:
            raise _No(KEY)
        for a, b in self.split(0, n):
            before = len(self.reads)
            clauses, here = self.select(a, b, None)
            if clauses.from_ is None:
                raise _No("a SELECT without FROM")
            parts.append((clauses, here, self.reads[before:]))
        out = Narrow(self.part(0, n), tables=Counter(r.table for r in self.reads))
        for part in parts:
            self.branch(rid, *part, out)
        return out

    def branch(self, rid: str, c: _Clauses, here: _Select, reads: list[_Read], out: Narrow) -> None:
        app = self.schema.name
        branch = Branch(self.part(c.first, c.end), f"SELECT 1 AS ident {self.part(c.from_, c.end)}",
                        sorted({r.table for r in reads}))
        out.branches.append(branch)
        subject, grouped = self.subject(c, here)
        if subject is None:
            return
        if c.group is None:
            branch.subject, unit = (subject.table, subject.alias), KEY
        else:
            branch.groups, unit = True, ", ".join(f"{_quoted(subject.alias)}.{_quoted(x)}" for x in grouped)
            out.columns |= {(subject.table, x) for x in grouped}
            out.lookups.add((subject.table, frozenset(grouped)))
        far = {subject: 0}  # how many links lead to the subject
        while more := [r for r in reads if r not in far and any(x in far for x in r.links)]:
            far.update({r: 1 + min(far[x] for x in r.links if x in far) for r in more})
        led: dict[str, list[str]] = {}  # table -> the units that its changed rows lead to, one query for each read of it
        for r in far:
            way, at = f"SELECT {unit} FROM {self.changed(rid, r.table)} AS {_quoted(r.alias)}", r
            while at is not subject:
                to = min((x for x in at.links if x in far), key=far.__getitem__)
                on = " AND ".join(x.text for x in at.links[to])
                way += f" JOIN {app}.{_quoted(to.table)} AS {_quoted(to.alias)} ON {on}"
                out.columns |= {(r.table, x.mine) for x in at.links[to]} if at is r else set()
                out.lookups |= {(to.table, frozenset(x.other for x in at.links[to]))} if "::" not in on else set()
                at = to
            led.setdefault(r.table, []).append(way)
        for table, ways in led.items():
            branch.ways.append(Way(self.also(c, f"({unit}) IN ({' UNION ALL '.join(ways)})"), [table]))
        if every := sorted({r.table for r in reads if r not in far}):  # whose rows may matter to every unit
            branch.ways.append(Way(branch.sql, every))
        whole = {x for r, x in self.known if r is subject} | {x.mine for links in subject.links.values() for x in links}
        if loose := [k for k, x in enumerate(grouped) if x not in whole]:
            # the rows with NULL there are a group too, which IN does not find; asked once, before any row is read
            units = " UNION ALL ".join(way for ways in led.values() for way in ways)
            names, null = ", ".join(f"k{k}" for k in range(len(grouped))), " OR ".join(f"u.k{k} IS NULL" for k in loose)
            asked = f"(SELECT EXISTS (SELECT 1 FROM ({units}) AS u({names}) WHERE {null}))"
            branch.ways.append(Way(self.also(c, asked), sorted(led)))

    def changed(self, rid: str, table: str) -> str:
        return f"exoapp_sys.changed({_literal(rid)}, NULL::{self.schema.name}.{_quoted(table)})"

    def subject(self, c: _Clauses, here: _Select) -> tuple[_Read | None, list[str]]:
        """What a branch goes through: the first table of its FROM that no join leaves out of a row, and, in a branch that
        groups, those of its columns that stand in GROUP BY."""
        found = [r for r in here.names.values() if r is not None and r.inner]
        if c.group is None:
            return (found[0] if found and c.having is None else None), []
        keys: dict[_Read | None, list[str]] = {r: [] for r in found}
        cuts = [k for k in self.top(c.group + 2, c.after(c.group)) if self.key(k) == ","]
        for a, b in zip([c.group + 2, *(k + 1 for k in cuts)], [*cuts, c.after(c.group)]):
            if b - a == 3 and self.is_name(a) and self.key(a + 1) == "." and self.is_name(a + 2):
                keys.get(here.names.get(word(self.toks[a])), []).append(word(self.toks[a + 2]))
            elif b - a == 1 and self.is_name(a) and len(here.names) == len(found) == 1:
                keys[found[0]].append(word(self.toks[a]))
        return next(((r, k) for r, k in keys.items() if k), (None, []))

    def also(self, c: _Clauses, condition: str) -> str:
        """The branch with one condition more."""
        at = self.ends(c.after(c.where if c.where is not None else c.from_))
        return self.part(c.first, c.end, {at: f" {'AND' if c.where is not None else 'WHERE'} {condition}"})


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


# ── in the database ────────────────────────────────────────────────────────────────────────────────────────────
# What a view's stored query may be made of for its rows to depend on nothing but the rows of the tables it reads: the node
# types of PostgreSQL's parse tree. Not among them, for one: SQLVALUEFUNCTION (current_user), WINDOWFUNC and
# TABLESAMPLECLAUSE, whose results may depend on more, and what this module never met.
_NODES = """AGGREF ALIAS ARRAYCOERCEEXPR ARRAYEXPR BOOLEANTEST BOOLEXPR CASEEXPR CASETESTEXPR CASEWHEN COALESCEEXPR COERCEVIAIO
COLLATEEXPR COMMONTABLEEXPR CONST DISTINCTEXPR FIELDSELECT FROMEXPR FUNCEXPR JOINEXPR JSONFORMAT JSONISPREDICATE
JSONRETURNING JSONVALUEEXPR MINMAXEXPR NAMEDARGEXPR NULLIFEXPR NULLTEST OPEXPR PARAM QUERY RANGETBLENTRY RANGETBLFUNCTION
RANGETBLREF RELABELTYPE ROWCOMPAREEXPR ROWEXPR RTE RTEPERMISSIONINFO SCALARARRAYOPEXPR SETOPERATIONSTMT SORTGROUPCLAUSE
SUBLINK SUBSCRIPTINGREF TARGETENTRY VAR""".split()
# The aggregates whose result does not depend on the order of the rows.
_AGGREGATES = "count min max sum avg bool_and bool_or every bit_and bit_or".split()

_IMPURE = f"""
DECLARE tree text; odd text;
BEGIN
  -- without the lists of all columns that a join could give, which say nothing of what is read
  SELECT regexp_replace(ev_action::text, ':joinaliasvars .*? :joinleftcols', ':joinleftcols', 'g') INTO tree
    FROM pg_rewrite WHERE ev_class = v AND rulename = '_RETURN';
  SELECT string_agg(DISTINCT m[1], ', ') INTO odd FROM regexp_matches(tree, '(?<!\\\\)\\{{([A-Z_0-9]+)', 'g') m
   WHERE m[1] <> ALL ('{{{",".join(_NODES)}}}'::text[]);
  IF odd IS NOT NULL THEN RETURN 'more than rows is read: ' || odd; END IF;
  IF tree ~ ':limit(Count|Offset) \\{{|:hasDistinctOn true' THEN RETURN 'some of the rows are left out'; END IF;
  IF tree ~ ':varattno (0|-\\d+) ' THEN RETURN 'a whole row or a system column is read'; END IF;
  WITH used(f, equal) AS (
    SELECT m[1]::oid, false FROM regexp_matches(tree, ':(?:funcid|aggfnoid) (\\d+)', 'g') m
    UNION SELECT o.oprcode, o.oprname = '=' FROM pg_operator o WHERE o.oid IN (
      SELECT m[1]::oid FROM regexp_matches(tree, ':opno (\\d+)', 'g') m
      UNION SELECT unnest(string_to_array(m[1], ' '))::oid FROM regexp_matches(tree, ':opnos \\(o ([\\d ]+)\\)', 'g') m))
  SELECT string_agg(DISTINCT p.oid::regprocedure::text, ', ') INTO odd FROM used JOIN pg_proc p ON p.oid = used.f
   WHERE p.provolatile <> 'i' OR p.pronamespace <> 'pg_catalog'::regnamespace OR (used.equal AND NOT p.proisstrict)
      OR (p.prokind = 'a' AND p.proname <> ALL ('{{{",".join(_AGGREGATES)}}}'::text[]));
  IF odd IS NOT NULL THEN RETURN 'the result may change without a change of rows: ' || odd; END IF;
  IF tree ~ '\\{{(COERCEVIAIO|ARRAYCOERCEEXPR)' THEN  -- a cast by way of text: the text of a time depends on the time zone
    SELECT string_agg(DISTINCT t.oid::regtype::text, ', ') INTO odd
      FROM regexp_matches(tree, ':\\w*type (\\d+)', 'g') m JOIN pg_type a ON a.oid = m[1]::oid
      JOIN pg_type t ON t.oid = CASE WHEN a.typcategory = 'A' THEN a.typelem ELSE a.oid END
      JOIN pg_proc i ON i.oid = t.typinput JOIN pg_proc o ON o.oid = t.typoutput
     WHERE i.provolatile <> 'i' OR o.provolatile <> 'i' OR t.typtype <> 'b' OR t.typnamespace <> 'pg_catalog'::regnamespace;
    IF odd IS NOT NULL THEN RETURN 'a cast may depend on the settings: ' || odd; END IF;
  END IF;
  RETURN exoapp_sys.not_plain(tree);
END"""

_NOT_PLAIN = """
SELECT 'not a plain table: ' || string_agg(DISTINCT c.oid::regclass::text, ', ')
  FROM regexp_matches(tree, ':rtekind 0 :relid (\\d+)', 'g') m JOIN pg_class c ON c.oid = m[1]::oid
 WHERE c.relkind <> 'r' OR c.relispartition OR EXISTS (SELECT 1 FROM pg_inherits i WHERE c.oid IN (i.inhparent, i.inhrelid))"""

# It runs with the search_path of its caller, the script that made the constraint's view, so that names mean the same here.
_NARROW_DOWN = """
DECLARE v regclass; reason text := n ->> 'why'; tree text; b jsonb; w jsonb; key text; tables text; way text;
  steps text := ''; i integer := 0; owner regrole;
BEGIN
  SELECT c.view, r.relowner::regrole INTO v, owner
    FROM exoapp_sys.constraints c JOIN pg_class r ON r.oid = c.view WHERE c.id = rid;
  IF reason IS NULL THEN
    BEGIN
      EXECUTE format('CREATE VIEW exoapp_sys.canonical AS SELECT q.ident::text AS ident FROM (%s) q', n ->> 'canonical');
      IF pg_get_viewdef(to_regclass('exoapp_sys.canonical')) <> pg_get_viewdef(v) THEN
        RAISE EXCEPTION 'PostgreSQL reads the query otherwise';
      END IF;
      SELECT ev_action::text INTO tree FROM pg_rewrite WHERE ev_class = v AND rulename = '_RETURN';
      IF EXISTS (SELECT 1
                   FROM (SELECT m[1]::oid AS rel, count(*) AS n
                           FROM regexp_matches(tree, ':rtekind 0 :relid (\\d+)', 'g') m GROUP BY 1) a
                   FULL JOIN (SELECT e.key::regclass::oid AS rel, e.value::bigint AS n
                                FROM jsonb_each_text(n -> 'tables') e) t USING (rel)
                  WHERE a.n IS DISTINCT FROM t.n) THEN
        RAISE EXCEPTION 'PostgreSQL finds other tables in the query';
      END IF;
      IF tree ~ ':varattno (0|-\\d+) ' THEN RAISE EXCEPTION 'a whole row or a system column is read'; END IF;
      reason := exoapp_sys.not_plain(tree);
      IF reason IS NOT NULL THEN RAISE EXCEPTION '%', reason; END IF;
      FOR b IN SELECT e FROM jsonb_array_elements(n -> 'branches') e LOOP
        IF b -> 'ways' <> '[]' THEN
          EXECUTE format('CREATE VIEW exoapp_sys.branch AS %s', b ->> 'sql');
          SELECT ev_action::text INTO tree FROM pg_rewrite
           WHERE ev_class = to_regclass('exoapp_sys.branch') AND rulename = '_RETURN';
          -- the first of each is the branch's own
          IF (substring(tree from ':hasAggs (\\w+)') = 'true' AND NOT (b ->> 'groups')::boolean)
             OR substring(tree from ':hasWindowFuncs (\\w+)') = 'true'
             OR substring(tree from ':hasTargetSRFs (\\w+)') = 'true'
             OR substring(tree from ':hasDistinctOn (\\w+)') = 'true' THEN
            RAISE EXCEPTION 'a branch looks at several rows at once';
          END IF;
          DROP VIEW exoapp_sys.branch;
        END IF;
        EXECUTE format('CREATE VIEW exoapp_sys.branch AS %s', b ->> 'bare');
        reason := exoapp_sys.impure(to_regclass('exoapp_sys.branch'));
        IF reason IS NOT NULL THEN RAISE EXCEPTION '%', reason; END IF;
        DROP VIEW exoapp_sys.branch;
        SELECT string_agg(format('%I.%I', b #>> '{subject,1}', a.attname), ', ' ORDER BY u.n) INTO key
          FROM pg_index p CROSS JOIN LATERAL unnest(p.indkey::int2[]) WITH ORDINALITY u(att, n)
          JOIN pg_attribute a ON a.attrelid = p.indrelid AND a.attnum = u.att
         WHERE p.indrelid = (b #>> '{subject,0}')::regclass AND p.indisprimary;
        IF b -> 'ways' = '[]' OR (key IS NULL AND NOT (b ->> 'groups')::boolean) THEN
          b := jsonb_build_object('ways', jsonb_build_array(b));  -- all of it, when one of its tables has changed
        END IF;
        FOR w IN SELECT e FROM jsonb_array_elements(b -> 'ways') e LOOP
          i := i + 1;
          way := format('exoapp_sys.%I', format('%s_%s', n ->> 'name', i));
          EXECUTE format('CREATE VIEW %1$s AS SELECT a.ident::text AS ident FROM (%2$s) a(ident); '
                         'ALTER VIEW %1$s OWNER TO %3$s', way, replace(w ->> 'sql', '<<key>>', coalesce(key, '')), owner);
          SELECT string_agg(format('%L::regclass', t), ', ') INTO tables FROM jsonb_array_elements_text(w -> 'tables') t;
          steps := steps || format(E'  IF changed && ARRAY[%s]::oid[] THEN\n    more := ARRAY(SELECT ident FROM %s);\n'
                                   '    found := found || more;\n  END IF;\n', tables, way);
        END LOOP;
      END LOOP;
      DROP VIEW exoapp_sys.canonical;
      -- a function of its own for each constraint keeps the plans of its queries for the next COMMIT of the session
      EXECUTE format('CREATE FUNCTION exoapp_sys.%1$I(changed oid[]) RETURNS text[] LANGUAGE plpgsql '
                     'SET search_path = pg_catalog SET plan_cache_mode = force_generic_plan AS %2$L; '
                     'ALTER FUNCTION exoapp_sys.%1$I(oid[]) OWNER TO %3$s; '
                     'REVOKE EXECUTE ON FUNCTION exoapp_sys.%1$I(oid[]) FROM PUBLIC', n ->> 'name', format(
                     E'\nDECLARE found text[] := ''{}''; more text[];\nBEGIN\n%s  RETURN found;\nEND', steps), owner);
    EXCEPTION WHEN OTHERS THEN
      reason := SQLERRM;
    END;
  END IF;
  -- one without a narrowed form need not be looked at either when nothing that it reads has changed
  UPDATE exoapp_sys.constraints c SET narrow = CASE WHEN reason IS NULL THEN n ->> 'name' END, why = reason,
         pure = reason IS NULL OR (c.extra_reads = '{}' AND exoapp_sys.impure(v) IS NULL) WHERE c.id = rid;
  INSERT INTO exoapp_sys.constraint_reads (id, rel, cols)
  SELECT rid, d.refobjid, coalesce(array_agg(DISTINCT a.attname::text) FILTER (WHERE a.attname IS NOT NULL), '{}')
    FROM pg_rewrite r JOIN pg_depend d ON d.classid = 'pg_rewrite'::regclass AND d.objid = r.oid
                       AND d.refclassid = 'pg_class'::regclass AND d.refobjid <> r.ev_class
    LEFT JOIN pg_attribute a ON a.attrelid = d.refobjid AND a.attnum = d.refobjsubid AND d.refobjsubid > 0
   WHERE r.ev_class = v AND (SELECT c.pure FROM exoapp_sys.constraints c WHERE c.id = rid) GROUP BY d.refobjid;
END"""

# The old and new versions of the rows of the table whose row type `t` has that the transaction changed in a column which
# the constraint reads, with the columns that log_rows keeps. The planner is told to expect few.
_CHANGED = """
DECLARE r regclass := (SELECT y.typrelid FROM pg_type y WHERE y.oid = pg_typeof(t));
  noted text := coalesce(current_setting('exoapp.r_' || r::oid, true), '');
BEGIN
  IF noted <> '' THEN
    RETURN QUERY SELECT p.* FROM jsonb_populate_recordset(t, (
      SELECT coalesce(jsonb_agg(e), '[]') FROM jsonb_array_elements(('[' || noted || ']')::jsonb) e
       WHERE NOT e ? '~' OR e -> '~' ?| (SELECT c.cols FROM exoapp_sys.constraint_reads c WHERE c.id = rid AND c.rel = r))) p;
  END IF;
END"""

# A table's trigger function: it appends the statement's changed rows to the setting exoapp.r_<table>, each a JSON object of
# the columns `keep` and, for an update, under "~" the names of the columns that the constraints read and that changed; and
# to exoapp.c_<table> those names, or * for rows that came or went. What an update changed is told by the primary key: the row
# of a key before the statement and the one after it. A key that no row has before or after stands alone, as a row that went
# or came. Foreign keys that update a row of their own table once more, within the same statement, leave several versions of
# one key in its transition tables; then all versions are noted as rows that went or came. PostgreSQL plans the comparison once
# for each connection, for as many rows as the first statement there changed. That one is small as a rule, and a nested loop
# would then compare each of the old rows of a large one with every new one, so the function goes without (and without the
# compiler, which PostgreSQL would start for the price that it puts on a loop that it has to take all the same).
#
# It also has PostgreSQL look at the table anew (ANALYZE) when the transaction has added or changed more rows than half of those
# that PostgreSQL believes to be there, first beyond FEW and then each time that they are four times as many. Autovacuum does
# that too, but some time after the commit. Until then a table that had been emptied counts as one with a row, and all that asks
# for its rows is planned for one: a trigger's lookup reads the whole table for each of the new rows, and a state constraint
# compares each of them with every other.
_LOG = f"""
DECLARE o text := TG_RELID::oid; n bigint; more text; cols text[];
  had text := coalesce(current_setting('exoapp.r_' || o, true), '');
  known text := coalesce(current_setting('exoapp.c_' || o, true), '');
  looked bigint := coalesce(nullif(current_setting('exoapp.a_' || o, true), ''), '0')::bigint;
BEGIN
  PERFORM set_config('exoapp.open',
                     (coalesce(nullif(current_setting('exoapp.open', true), ''), '0')::bigint - 1)::text, true);
  IF had = '*' THEN RETURN NULL; END IF;
  IF TG_OP = 'INSERT' THEN
    SELECT count(*), string_agg(e::text, ',') INTO n, more FROM (SELECT <new> AS e FROM new_rows n LIMIT {MANY + 1}) x;
  ELSIF TG_OP = 'DELETE' THEN
    SELECT count(*), string_agg(e::text, ',') INTO n, more FROM (SELECT <old> AS e FROM old_rows o LIMIT {MANY + 1}) x;
  ELSIF <keyed> THEN
    SELECT count(*), string_agg(e::text, ','), CASE WHEN bool_and(e ? '~') THEN
           (SELECT array_agg(DISTINCT c) FROM jsonb_array_elements(jsonb_agg(e -> '~')) a, jsonb_array_elements_text(a) c) END
      INTO n, more, cols FROM (<update> LIMIT {MANY + 1}) x;
  ELSE
    SELECT count(*), string_agg(e::text, ',') INTO n, more
      FROM (SELECT <old> AS e FROM old_rows o UNION ALL SELECT <new> FROM new_rows n LIMIT {MANY + 1}) x;
  END IF;
  IF n > 0 THEN
    n := n + coalesce(nullif(current_setting('exoapp.n_' || o, true), ''), '0')::bigint;
    PERFORM set_config('exoapp.n_' || o, n::text, true),
            set_config('exoapp.r_' || o, CASE WHEN n > {MANY} THEN '*' ELSE concat_ws(',', nullif(had, ''), more) END, true),
            set_config('exoapp.c_' || o, CASE WHEN cols IS NULL OR known = '*' THEN '*' ELSE
              ARRAY(SELECT DISTINCT unnest(coalesce(nullif(known, ''), '{{}}')::text[] || cols))::text END, true);
    IF TG_OP <> 'DELETE' AND n > greatest({FEW}, 4 * looked) AND n > (SELECT c.reltuples / 2 FROM pg_class c WHERE c.oid = TG_RELID) THEN
      EXECUTE format('ANALYZE (SKIP_LOCKED) %s', TG_RELID::regclass);
      PERFORM set_config('exoapp.a_' || o, n::text, true);
    END IF;
  END IF;
  RETURN NULL;
END"""

_LOG_ROWS = """
DECLARE key text[]; same text; keyed text; differ text; body text; before text; after text; owner regrole;
  f text := (SELECT 'rows_' || n.nspname || '_' || c.relname
               FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = t);
BEGIN
  IF length(f) > 63 THEN f := left(f, 54) || '_' || left(md5(f), 8); END IF;
  SELECT array_agg(a.attname::text ORDER BY u.n) INTO key
    FROM pg_index p CROSS JOIN LATERAL unnest(p.indkey::int2[]) WITH ORDINALITY u(att, n)
    JOIN pg_attribute a ON a.attrelid = p.indrelid AND a.attnum = u.att WHERE p.indrelid = t AND p.indisprimary;
  SELECT format('jsonb_build_object(%s)', string_agg(format('%L, o.%I', x, x), ', ' ORDER BY x)),
         format('jsonb_build_object(%s)', string_agg(format('%L, n.%I', x, x), ', ' ORDER BY x)) INTO before, after
    FROM (SELECT unnest(keep) UNION SELECT unnest(key)) k(x);
  SELECT format('array_remove(ARRAY[%s]::text[], NULL)', string_agg(DISTINCT format(
           'CASE WHEN record_image_ne(ROW(o.%1$I), ROW(n.%1$I)) THEN %1$L END', x), ', '))
    INTO differ FROM exoapp_sys.constraint_reads r, unnest(r.cols) x WHERE r.rel = t;
  SELECT string_agg(format('o.%1$I = n.%1$I', x), ' AND '), string_agg(format('%I', x), ', ')
    INTO same, keyed FROM unnest(key) x;
  keyed := CASE WHEN key IS NULL THEN 'false' ELSE format(
             '(SELECT count(*) = count(DISTINCT (%1$s)) FROM old_rows) '
             'AND (SELECT count(*) = count(DISTINCT (%1$s)) FROM new_rows)', keyed) END;
  body := replace(replace($log$<log>$log$, '<keyed>', keyed), '<update>', replace(
    'SELECT DISTINCT e FROM (SELECT u.e FROM old_rows o JOIN new_rows n ON <same> '
    'CROSS JOIN LATERAL (SELECT ' || differ || ' AS cols) d '
    'CROSS JOIN LATERAL (VALUES (<old> || jsonb_build_object(''~'', d.cols)), '
    '(<new> || jsonb_build_object(''~'', d.cols))) u(e) '
    'WHERE d.cols <> ''{}'' '
    'UNION ALL SELECT <old> FROM old_rows o WHERE NOT EXISTS (SELECT 1 FROM new_rows n WHERE <same>) '
    'UNION ALL SELECT <new> FROM new_rows n WHERE NOT EXISTS (SELECT 1 FROM old_rows o WHERE <same>)) x',
    '<same>', coalesce(same, 'false')));
  SELECT p.proowner::regrole INTO owner FROM pg_proc p WHERE p.oid = 'exoapp_sys.changed(text, anyelement)'::regprocedure;
  EXECUTE format('CREATE FUNCTION exoapp_sys.%1$I() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER '
                 'SET search_path = exoapp, pg_catalog SET enable_nestloop = off SET jit = off AS %2$L; ALTER FUNCTION exoapp_sys.%1$I() OWNER TO %3$s; '
                 'REVOKE EXECUTE ON FUNCTION exoapp_sys.%1$I() FROM PUBLIC', f,
                 replace(replace(body, '<old>', before), '<new>', after), owner);
  EXECUTE format('CREATE TRIGGER s1_rows AFTER INSERT ON %1$s REFERENCING NEW TABLE AS new_rows '
                 'FOR EACH STATEMENT EXECUTE FUNCTION exoapp_sys.%2$I(); '
                 'CREATE TRIGGER s2_rows AFTER UPDATE ON %1$s REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows '
                 'FOR EACH STATEMENT EXECUTE FUNCTION exoapp_sys.%2$I(); '
                 'CREATE TRIGGER s3_rows AFTER DELETE ON %1$s REFERENCING OLD TABLE AS old_rows '
                 'FOR EACH STATEMENT EXECUTE FUNCTION exoapp_sys.%2$I()', t, f);
END""".replace("<log>", _LOG)

_FIND_BROKEN = """
DECLARE c record; broken boolean;
BEGIN
  FOR c IN SELECT k.id, k.view FROM exoapp_sys.constraints k WHERE k.pure AND NOT k.clean ORDER BY k.id LOOP
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s)', c.view) INTO broken;
    IF NOT broken THEN UPDATE exoapp_sys.constraints k SET clean = true WHERE k.id = c.id; END IF;
  END LOOP;
END"""


def functions(owner: str) -> list[str]:
    """The functions of this module in exoapp_sys, for a script that has made its tables; `owner` is a quoted role."""
    alone = "SET search_path = pg_catalog"
    made = [("not_plain(tree text)", "text", f"sql STABLE {alone}", _NOT_PLAIN),
            ("impure(v regclass)", "text", f"plpgsql STABLE {alone}", _IMPURE),
            ("narrow_down(rid text, n jsonb)", "void", "plpgsql", _NARROW_DOWN),
            ("changed(rid text, t anyelement)", "SETOF anyelement", f"plpgsql STABLE ROWS 2 {alone}", _CHANGED),
            ("log_rows(t regclass, keep text[])", "void", f"plpgsql {alone}", _LOG_ROWS),
            ("find_broken()", "void", f"plpgsql {alone}", _FIND_BROKEN)]
    return [*(f"CREATE FUNCTION exoapp_sys.{head} RETURNS {gives} LANGUAGE {how} AS $narrow${body}$narrow$;"
              for head, gives, how, body in made), f"ALTER FUNCTION exoapp_sys.changed(text, anyelement) OWNER TO {owner};"]
