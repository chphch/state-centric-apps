"""A new version of the state spec and its translated rules over the database of an app that is in use, with its rows
(app builder step 3; ../app_builder/deploy.py, `upgrade`, runs it for a deployment).

    problems(conn, schema, rules, base=, create=, drop=)     what stands in the way, one line each; it changes nothing
    upgrade(conn, schema, rules, base=, create=, owner=, trace=, drop=, fill=) -> Upgrade      does it, or raises
                                                             UpgradeError with those lines and leaves all as it was

`conn` is an autocommit connection of a superuser to the app's database; base, create, owner and trace are what
pg.emit takes. Stop the app server first, since an upgrade refuses while anything else is connected to the database, and
take a pg_dump: once an upgrade has committed, nothing else undoes it.

What it does, in one transaction:
 1. It takes off what pg.emit made: the policies, triggers and indexes on the full tables, the users' privileges on
    them, and the schemas <app>, exoapp_sys and exoapp_full with all that is in them. Those schemas are the framework's:
    whatever else was put there goes too. Only exoapp.now() stays, since a port's own column defaults call it.
 2. It brings the full tables to the new state spec: new tables and columns are added, and those that the framework made
    and the new spec has not, or has with another type, are taken away. A table or column that a port's app brought along
    is left as it is, whether the new spec shows it or not.
 3. It builds the new app state as pg.emit does, and puts back the users' logins, a frozen clock and the server
    worker's leases.
 4. It runs `fill`, SQL for the rows from before.
 5. It checks that no table lost a row in the steps before `fill`, and that nothing reads PostgreSQL's own clock.
After the commit it gathers new statistics.

What it refuses. The new spec may leave out a table or a column, give a column another type, or a table another key. When
rows hold data there, the upgrade refuses and lists each one with the number of rows. `drop` names the ones whose data may
go: "<app>.<table>" or "<app>.<table>.<column>". To keep the data under another name, type or key, name the old one in
`drop` and copy from it in `fill`: until `fill` has run, what goes is still there, a column or table that is made anew
under the name <column>__old or <table>__old.

Rows from before. A new column is NULL in them, and a new state constraint may find them broken. As with any row that was
broken already, the constraint refuses only writes that newly break it, so an upgrade does not fail on them; it reports
them (Upgrade.breaking). `fill` is SQL, one or more statements, that gives such rows what the new version expects. It names
tables as the rules do (<app>.<table>), may call the new version's SQL functions, runs as the tables' owner and, as a
migration's SQL should, sets off no trigger and no check.

What was there before is read from exoapp_sys.built, where pg.emit notes the columns, their types and which of them the
framework made. A database built before that note existed is read from its views: which columns of a port the framework
made is then not known, so all of them are treated as the app's own, and a type is taken to have changed only where the
column cannot hold what the new spec says.
"""
from __future__ import annotations

import time
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from . import pg
from .agent_interface import _words
from .schema import Column, StateSchema, Table, app_table
from .sqlread import statements

OLD = "__old"  # what the name of a column or table that is made anew ends in until `fill` has run
LOCK_WAIT = 15.0  # seconds to wait for a table that another connection has locked
OTHERS_WAIT = 5.0  # seconds to wait for the other connections of a server that was just stopped to end
SHOWN = 20  # rows of one state constraint that the report names
_KEPT = ("users", "clock", "queue_claims", "queue_parts", "built")  # the tables of exoapp_sys whose rows outlive an upgrade
_OWN_TRANSACTION = {"begin", "start", "commit", "end", "rollback", "abort", "savepoint", "release", "prepare"}


class UpgradeError(Exception):
    """The upgrade was not done, and the database is as it was: every reason."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


@dataclass
class Upgrade:
    """What an upgrade did: the tables and columns it added, took away and made anew (with another type or key), and the
    rows (how many, and the keys of the first SHOWN) that break a state constraint of the new version."""
    added: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    remade: list[str] = field(default_factory=list)
    breaking: dict[str, tuple[int, list[str]]] = field(default_factory=dict)

    def lines(self) -> list[str]:
        out = [f"{what} {', '.join(names)}" for what, names in (("added", self.added), ("took away", self.dropped),
                                                                ("made anew", self.remade)) if names]
        out += [f"{n} row(s) from before break {rid} (only writes that newly break it are refused): "
                f"{', '.join(rows)}{', ...' if n > len(rows) else ''}" for rid, (n, rows) in self.breaking.items()]
        return out or ["the same tables and columns, and no row breaks a state constraint"]


@dataclass(frozen=True)
class _Going:
    """Something of the full tables that the new state spec has no more, or not as it is."""
    table: str  # the state spec's name
    column: str | None  # None: the whole table
    why: str
    rows: int  # that hold data in it
    made: bool  # by the framework: it is taken away; else it stays, unseen
    again: bool = False  # the new spec has it too, with another type or key: it is made anew

    @property
    def name(self) -> str:
        return self.table if self.column is None else f"{self.table}.{self.column}"

    def problem(self) -> str:
        stays = "" if self.made or self.again else f"; it is the app's own and stays, but {self.table.split('.')[0]} shows it no more"
        return f"{self.name} {self.why}, and {self.rows} row(s) hold data in it{stays}"


@dataclass
class _Database:
    """The full tables as they are, and what the app state over them was built from."""
    app: str
    base: str
    create: bool
    columns: dict[str, dict[str, tuple[str, str]]]  # by the spec's table name: column -> (its type, the type's category)
    keys: dict[str, list[str]]
    was: dict[str, dict[str, tuple[str | None, bool]]]  # what the old spec stored: column -> (type or None, made)
    noted: bool  # whether exoapp_sys.built said so

    def rel(self, table: str) -> str:
        return pg.base_rel(self.base, table)


def _look(conn: Any, app: str, base: str, create: bool) -> _Database:
    schemas = pg.base_schemas(base)
    columns: dict[str, dict[str, tuple[str, str]]] = {}
    keys: dict[str, list[str]] = {}
    for nsp, rel, name, kind, category, key in conn.execute(
            "SELECT n.nspname::text, c.relname::text, a.attname::text, format_type(a.atttypid, a.atttypmod), "
            "y.typcategory::text, array_position(i.indkey::int2[], a.attnum) "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_attribute a ON a.attrelid = c.oid "
            "JOIN pg_type y ON y.oid = a.atttypid LEFT JOIN pg_index i ON i.indrelid = c.oid AND i.indisprimary "
            "WHERE n.nspname = ANY (%s) AND c.relkind IN ('r', 'p') AND a.attnum > 0 AND NOT a.attisdropped "
            "ORDER BY 1, 2, a.attnum", [schemas]).fetchall():
        table = rel if nsp == schemas[0] else f"{nsp}__{rel}"  # the state spec's name (schema.app_table)
        columns.setdefault(table, {})[name] = (kind, category)
        if key is not None:
            keys.setdefault(table, []).append((key, name))
    keys = {t: [name for _, name in sorted(k)] for t, k in keys.items()}
    was: dict[str, dict[str, tuple[str | None, bool]]] = {}
    noted = conn.execute("SELECT to_regclass('exoapp_sys.built') IS NOT NULL").fetchone()[0]
    if noted:
        for table, name, kind, made in conn.execute(
                "SELECT tbl, col, type, made FROM exoapp_sys.built ORDER BY tbl, col").fetchall():
            was.setdefault(table, {})[name] = (kind, made)
    else:
        for table, name in conn.execute(
                "SELECT c.relname::text, a.attname::text FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid "
                "WHERE c.relnamespace = to_regnamespace(%s) AND c.relkind = 'v' AND a.attnum > 0 ORDER BY 1, 2",
                [app]).fetchall():
            was.setdefault(table, {})[name] = (None, create)
        if create:  # a new app's full tables hold what the spec does, the hidden columns too
            for table in was:
                was[table].update({name: (None, True) for name in columns.get(table, {})})
    return _Database(app, base, create, columns, keys, was, noted)


# What PostgreSQL's types of a category may hold of each type of a state spec, for a column whose maker is not known.
_FITS = {"integer": "N", "real": "N", "bool": "BN", "json": "USA", "blob": "US", "text": "ABCDEFGINPRSTUVX"}


def _fits(kind: str, category: str, c: Column) -> bool:
    if c.type == "time":
        return kind == pg.port_type(c) or category in ("N" if pg.port_type(c) == "bigint" else "SD")
    return kind == pg.port_type(c) or category in _FITS.get(c.type, "")


def _going(conn: Any, db: _Database, schema: StateSchema) -> list[_Going]:
    """What of the full tables goes, or is made anew, when `schema` takes the old spec's place."""
    def rows(table: str, column: str | None = None) -> int:
        where = "" if column is None else f" WHERE {pg.ident(column)} IS NOT NULL"
        return conn.execute(f"SELECT count(*) FROM {db.rel(table)}{where}").fetchone()[0]

    out: list[_Going] = []
    for table, old in db.was.items():
        have = db.columns.get(table)
        if have is None:  # gone by another hand
            continue
        t = schema.table(table)
        if t is None:
            made = all(made for _, made in old.values())
            out.append(_Going(f"{db.app}.{table}", None, "is not in the new state spec", rows(table), made))
            continue
        for name, (_, made) in old.items():
            if name in have and t.column(name) is None:
                out.append(_Going(t.qualified, name, "is not in the new state spec", rows(table, name), made))
    for t in schema.tables:
        have = db.columns.get(t.name)
        if have is None:
            continue
        old = db.was.get(t.name, {})
        whole = db.create or (bool(old) and all(made for _, made in old.values()))  # the framework made the table
        key, anew = db.keys.get(t.name, []), []
        for c in t.columns:
            if c.name not in have:
                continue
            (kind, category), want = have[c.name], pg.pg_type(c) if db.create else pg.port_type(c)
            if db.create or old.get(c.name, (None, False))[1]:
                other = kind != want
            else:  # the app's own, or, where that is not noted, perhaps the framework's
                other = not db.noted and c.name in old and c.name not in key and not _fits(kind, category, c)
            if other:
                anew.append((c.name, f"is {kind}, and {want} in the new state spec"))
        keyed = [f"has {name} in its key, which {why}" for name, why in anew if name in key]
        if whole and set(want := _key(t, db.create)) != set(key):
            keyed = [f"has the key {', '.join(key) or 'none'}, and {', '.join(want) or 'none'} in the new state spec"]
        if whole and keyed:  # the key holds the table together: all of it is made anew, and its columns go with it
            out = [g for g in out if g.table != t.qualified] + [_Going(t.qualified, None, keyed[0], rows(t.name), True, again=True)]
        else:
            out += [_Going(t.qualified, name, why, rows(t.name, name), True, again=True) for name, why in anew]
    return out


def _key(t: Table, create: bool) -> list[str]:
    """The primary key of a table that the framework makes (pg._create_table, pg._port_columns)."""
    return list(t.key_columns) or (["id"] if not create and t.column("id") is not None else [])


def problems(conn: Any, schema: StateSchema, rules: pg.Rules, *, base: str | None = None, create: bool = True,
             drop: Iterable[str] = ()) -> list[str]:
    """What stands in the way of the upgrade, one line each; [] when nothing does."""
    app, base = schema.name, base or f"{schema.name}_app"
    if (out := pg.check(schema, rules)):
        return out
    if not conn.execute("SELECT to_regclass('exoapp_sys.users') IS NOT NULL AND to_regnamespace(%s) IS NOT NULL",
                        [app]).fetchone()[0]:
        return [f"this database holds no app state of {app}: pg.emit builds the first one"]
    db = _look(conn, app, base, create)
    going, may = _going(conn, db, schema), set(drop)
    out = [g.problem() for g in going if g.rows and g.name not in may]
    if unknown := sorted(may - {g.name for g in going}):
        out.append(f"drop names {', '.join(unknown)}, which the new state spec does not take away")
    for g in going:
        table = g.table.split(".", 1)[1]
        if g.again and (f"{table}{OLD}" in db.columns if g.column is None else f"{g.column}{OLD}" in db.columns[table]):
            out.append(f"{g.name}{OLD} is there already, the name an upgrade needs for the old {g.name}")
    return out


def upgrade(conn: Any, schema: StateSchema, rules: pg.Rules, *, base: str | None = None, create: bool = True,
            owner: str | None = None, trace: bool = False, drop: Iterable[str] = (), fill: str | None = None) -> Upgrade:
    """The app state of `schema` and `rules` in place of the one this database holds, over its rows (module docstring)."""
    app, base, owner, drop = schema.name, base or f"{schema.name}_app", owner or f"{schema.name}_owner", set(drop)
    if not conn.autocommit:
        raise ValueError("an upgrade is a transaction of its own: pass an autocommit connection")
    if any((_words(part) or [""])[0] in _OWN_TRANSACTION for part in statements(fill or "")):
        raise UpgradeError(["fill runs inside the upgrade's transaction: leave out BEGIN, COMMIT and the like"])
    if (stands := problems(conn, schema, rules, base=base, create=create, drop=drop)):
        raise UpgradeError(stands)
    deadline = time.monotonic() + OTHERS_WAIT
    while (others := conn.execute("SELECT usename::text, count(*) FROM pg_stat_activity WHERE datname = current_database() AND "
                                  "pid <> pg_backend_pid() AND backend_type = 'client backend' GROUP BY 1 ORDER BY 1").fetchall()):
        if time.monotonic() > deadline:
            raise UpgradeError(["others are connected to this database (" + ", ".join(f"{who}: {n}" for who, n in others)
                                + "): stop the app server and what else uses it first"])
        time.sleep(0.1)
    for (gid,) in conn.execute("SELECT gid FROM pg_prepared_xacts WHERE database = current_database() "
                               "AND starts_with(gid, 'exoapp_')").fetchall():
        conn.execute(f"ROLLBACK PREPARED {pg.literal(gid)}")  # a COMMIT that waited for a device when the server stopped
    done = Upgrade()
    import psycopg  # noqa: PLC0415 - only an upgrade needs a database driver

    with conn.transaction():
        conn.execute(f"SET LOCAL client_min_messages = warning; SET LOCAL lock_timeout = '{int(LOCK_WAIT * 1000)}ms'")
        db = _look(conn, app, base, create)
        try:
            for table in db.columns:
                conn.execute(f"LOCK TABLE {db.rel(table)} IN ACCESS EXCLUSIVE MODE")
        except psycopg.errors.LockNotAvailable:
            raise UpgradeError([f"another connection has {app}.{table} locked: stop what uses this database first"]) from None
        if (stands := problems(conn, schema, rules, base=base, create=create, drop=drop)):  # a row may have come since
            raise UpgradeError(stands)
        going = _going(conn, db, schema)
        counted = {t: _count(conn, db.rel(t)) for t in db.columns}

        _keep(conn)
        _take_off(conn, app, base)
        _make_room(conn, db, going)
        there = _look(conn, app, base, create).columns
        existing = [t.name for t in schema.tables if t.name in there]
        if create:
            for name in existing:
                _add_columns(conn, db.rel(name), schema.table(name), there[name])
        conn.execute("\n".join(pg.script(schema, rules, base=base, create=create, owner=owner, trace=trace,
                                         existing=existing)))
        _put_back(conn)
        conn.execute(pg.grant_writer_sql(app, "SELECT u.role_name FROM exoapp_sys.users u JOIN pg_roles p ON p.rolname = u.role_name"))

        now = _look(conn, app, base, create).columns
        anew = {g.table for g in going if g.again and g.column is None}
        done.added = [f"{app}.{t}" for t in now if t not in db.columns and not t.endswith(OLD)] + [
            f"{app}.{t}.{c}" for t in now if t in db.columns and f"{app}.{t}" not in anew for c in now[t]
            if c not in db.columns[t] and not c.endswith(OLD)]
        if (lost := [f"{app}.{t} had {n} rows and has {m}" for t, n in counted.items()
                     if f"{app}.{t}" not in anew and (m := _count(conn, db.rel(t))) != n]):
            raise UpgradeError(lost)
        if fill:
            conn.execute(f"SET LOCAL search_path = exoapp, pg_catalog, {pg.ident(app)}, {pg.base_path(base)}; "
                         f"SET LOCAL session_replication_role = replica; SET LOCAL ROLE {pg.ident(owner)}")
            conn.execute(pg.to_base(fill, app, base, list(now)))
            conn.execute("RESET ROLE; SET LOCAL session_replication_role = origin; SET LOCAL search_path = pg_catalog")
        _take_away(conn, db, going)
        done.dropped = sorted(g.name for g in going if not g.again)
        done.remade = sorted(g.name for g in going if g.again)
        if (clock := pg.clock_report(conn, app, base)):
            raise UpgradeError([f"reads PostgreSQL's own clock, not the app's (exoapp.now()): {line}" for line in clock])
        done.breaking = _breaking(conn)
        conn.execute("SELECT exoapp_sys.find_broken()")  # `fill` wrote past the checks
    conn.execute("ANALYZE")
    return done


def _count(conn: Any, rel: str) -> int:
    return conn.execute(f"SELECT count(*) FROM {rel}").fetchone()[0]


def _keep(conn: Any) -> None:
    """The rows of the framework's own tables that outlive the upgrade, set aside for this transaction."""
    for name in _KEPT:
        if conn.execute("SELECT to_regclass(%s) IS NOT NULL", [f"exoapp_sys.{name}"]).fetchone()[0]:
            conn.execute(f"CREATE TEMP TABLE exoapp_kept_{name} ON COMMIT DROP AS TABLE exoapp_sys.{name}")


def _put_back(conn: Any) -> None:
    """The rows set aside, into the new tables. Of exoapp_sys.built only which columns the framework had made: the new
    app state found them there and noted them as the app's own."""
    def kept(name: str) -> bool:
        return conn.execute("SELECT to_regclass(%s) IS NOT NULL AND to_regclass(%s) IS NOT NULL",
                            [f"pg_temp.exoapp_kept_{name}", f"exoapp_sys.{name}"]).fetchone()[0]

    for name in ("users", "clock", "queue_claims", "queue_parts"):
        if kept(name):  # the columns that both versions of the framework's table have
            [[columns]] = conn.execute(
                "SELECT string_agg(quote_ident(n.attname), ', ') FROM pg_attribute n JOIN pg_attribute o ON o.attname = n.attname "
                "WHERE n.attrelid = %s::regclass AND o.attrelid = %s::regclass AND n.attnum > 0 AND o.attnum > 0",
                [f"exoapp_sys.{name}", f"pg_temp.exoapp_kept_{name}"]).fetchall()
            conn.execute(f"INSERT INTO exoapp_sys.{name} ({columns}) SELECT {columns} FROM pg_temp.exoapp_kept_{name} "
                         "ON CONFLICT DO NOTHING")
    if kept("built"):
        conn.execute("UPDATE exoapp_sys.built b SET made = true FROM pg_temp.exoapp_kept_built k "
                     "WHERE k.tbl = b.tbl AND k.col = b.col AND k.made")
    for name in _KEPT:
        conn.execute(f"DROP TABLE IF EXISTS pg_temp.exoapp_kept_{name}")


# Who outside the framework's schemas uses something in them: [(what it is, its name)]. A rule, a default, a constraint, a
# trigger or a policy counts as its table's.
_OUTSIDE = """
WITH ours AS (
  SELECT oid FROM pg_namespace WHERE nspname = ANY (%(ours)s)
), things AS (
  SELECT 'pg_class'::regclass AS classid, oid AS objid FROM pg_class WHERE relnamespace IN (SELECT oid FROM ours)
  UNION ALL SELECT 'pg_proc'::regclass, oid FROM pg_proc WHERE pronamespace IN (SELECT oid FROM ours)
  UNION ALL SELECT 'pg_type'::regclass, oid FROM pg_type WHERE typnamespace IN (SELECT oid FROM ours)
), users AS (
  SELECT DISTINCT d.classid, d.objid, d.objsubid,
         coalesce(CASE d.classid WHEN 'pg_class'::regclass THEN d.objid END, w.ev_class, a.adrelid, k.conrelid, t.tgrelid,
                  p.polrelid) AS rel
    FROM pg_depend d JOIN things x ON d.refclassid = x.classid AND d.refobjid = x.objid
    LEFT JOIN pg_rewrite w ON d.classid = 'pg_rewrite'::regclass AND w.oid = d.objid
    LEFT JOIN pg_attrdef a ON d.classid = 'pg_attrdef'::regclass AND a.oid = d.objid
    LEFT JOIN pg_constraint k ON d.classid = 'pg_constraint'::regclass AND k.oid = d.objid AND k.conrelid <> 0
    LEFT JOIN pg_trigger t ON d.classid = 'pg_trigger'::regclass AND t.oid = d.objid
    LEFT JOIN pg_policy p ON d.classid = 'pg_policy'::regclass AND p.oid = d.objid
   WHERE d.deptype <> 'i'  -- a part of the thing itself, as a table's TOAST table is
     AND NOT EXISTS (SELECT 1 FROM things y WHERE y.classid = d.classid AND y.objid = d.objid)
)
SELECT DISTINCT CASE WHEN u.rel IS NOT NULL AND u.classid = 'pg_rewrite'::regclass THEN 'view' ELSE i.type END,
       CASE WHEN u.classid = 'pg_rewrite'::regclass THEN u.rel::regclass::text ELSE i.identity END
  FROM users u LEFT JOIN pg_class c ON c.oid = u.rel, LATERAL pg_identify_object(u.classid, u.objid, u.objsubid) i
 WHERE c.relnamespace IS NULL OR c.relnamespace NOT IN (SELECT oid FROM ours)
 ORDER BY 1, 2
"""


def _take_off(conn: Any, app: str, base: str) -> None:
    """Drop all that pg.emit made (module docstring, 1)."""
    schemas, mine = pg.base_schemas(base), [app, "exoapp_sys", pg.FULL]
    for name, rel in conn.execute(
            "SELECT p.polname::text, p.polrelid::regclass::text FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid "
            "JOIN pg_namespace s ON s.oid = c.relnamespace WHERE s.nspname = ANY (%s) AND p.polname IN "
            "('a1_select', 'a1_insert', 'a1_update', 'a1_delete', 'a0_unseen')", [schemas]).fetchall():
        conn.execute(f"DROP POLICY {name} ON {rel}")
        if name == "a1_select":
            conn.execute(f"ALTER TABLE {rel} DISABLE ROW LEVEL SECURITY")
    for name, rel in conn.execute(
            "SELECT t.tgname::text, t.tgrelid::regclass::text FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace s ON s.oid = c.relnamespace JOIN pg_proc p ON p.oid = t.tgfoid "
            "JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'exoapp_sys' AND s.nspname = ANY (%s) AND NOT t.tgisinternal", [schemas]).fetchall():
        conn.execute(f"DROP TRIGGER {pg.ident(name)} ON {rel}")
    for (index,) in conn.execute(
            "SELECT c.oid::regclass::text FROM pg_class c JOIN pg_namespace s ON s.oid = c.relnamespace "
            "WHERE s.nspname = ANY (%s) AND c.relkind = 'i' AND starts_with(c.relname, %s)",
            [schemas, pg.INDEX_PREFIX]).fetchall():
        conn.execute(f"DROP INDEX {index}")
    path = pg.base_path(base)
    if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [f"{app}_user"]).fetchone():
        conn.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA {path} FROM {pg.ident(f'{app}_user')}; "
                     f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA {path} FROM {pg.ident(f'{app}_user')}")
    if (outside := conn.execute(_OUTSIDE, {"ours": mine}).fetchall()):
        raise UpgradeError([f"the {kind} {name} uses what an upgrade makes anew: take it off first" for kind, name in outside])
    conn.execute(f"DROP SCHEMA IF EXISTS {', '.join(pg.ident(s) for s in mine)} CASCADE")
    conn.execute("DROP FUNCTION IF EXISTS exoapp.me(), exoapp.zone()")


def _make_room(conn: Any, db: _Database, going: list[_Going]) -> None:
    """Move what is made anew out of the way of the new app state, under its old name and OLD."""
    for g in going:
        rel, table = db.rel(g.table.split(".", 1)[1]), g.table.split(".", 1)[1]
        if g.again and g.column is None:
            conn.execute(f"ALTER TABLE {rel} RENAME TO {pg.ident(app_table(table, pg.base_schemas(db.base))[1] + OLD)}")
        elif g.again:
            conn.execute(f"ALTER TABLE {rel} RENAME COLUMN {pg.ident(g.column)} TO {pg.ident(g.column + OLD)}")


def _add_columns(conn: Any, rel: str, t: Table, have: Collection[str]) -> None:
    """What a new app's full table lacks of the new state spec (a port's gets it from pg.emit): columns, their defaults, and what
    fills a key column that the app now sets, or no more."""
    for c in t.columns:
        if c.name not in have:
            late = c.default == "now"  # the app's clock, exoapp.now(), cannot be read while an upgrade makes its tables anew
            conn.execute(f"ALTER TABLE {rel} ADD COLUMN {pg.new_column(replace(c, default=None) if late else c)}")
            if late:
                now = pg.column_default(c, pg.pg_type(c))
                conn.execute(f"UPDATE {rel} SET {pg.ident(c.name)} = {now.replace('exoapp.now()', 'pg_catalog.now()')}")
                conn.execute(f"ALTER TABLE {rel} ALTER COLUMN {pg.ident(c.name)} SET DEFAULT {now}")
        elif c.key:
            _key_default(conn, rel, c)
        else:
            new = pg.column_default(c, pg.pg_type(c))
            conn.execute(f"ALTER TABLE {rel} ALTER COLUMN {pg.ident(c.name)} " + (f"SET DEFAULT {new}" if new is not None else "DROP DEFAULT"))


def _key_default(conn: Any, rel: str, c: Column) -> None:
    """Make a key column fill itself as pg.new_column has it, when it does not yet, or no longer."""
    identity, default = conn.execute(
        "SELECT a.attidentity <> '', a.atthasdef FROM pg_attribute a WHERE a.attrelid = %s::regclass AND a.attname = %s",
        [rel, c.name]).fetchone()
    q, kind = pg.ident(c.name), pg.pg_type(c)
    wants_identity, wants_default = not c.by_user and kind == "bigint", kind == "text" and (not c.by_user or c.default == "uuid")
    if identity and not wants_identity:
        conn.execute(f"ALTER TABLE {rel} ALTER COLUMN {q} DROP IDENTITY")
    if default and not wants_default:
        conn.execute(f"ALTER TABLE {rel} ALTER COLUMN {q} DROP DEFAULT")
    if wants_identity and not identity:
        conn.execute(f"ALTER TABLE {rel} ALTER COLUMN {q} ADD GENERATED BY DEFAULT AS IDENTITY")
        conn.execute(f"SELECT setval(pg_get_serial_sequence(%s, %s), max({q})) FROM {rel} HAVING max({q}) >= 1", [rel, c.name])
    if wants_default and not default:
        conn.execute(f"ALTER TABLE {rel} ALTER COLUMN {q} SET DEFAULT {pg.UUID_V7}")


def _take_away(conn: Any, db: _Database, going: list[_Going]) -> None:
    """Drop what `fill` could still read: the old forms of what was made anew, and the columns and tables that the framework
    made and the new state spec has not. What a port's app brought along stays."""
    for g in going:
        table = g.table.split(".", 1)[1]
        if g.column is None:
            if g.made:
                conn.execute(f"DROP TABLE {db.rel(table + OLD if g.again else table)}")
        elif g.made:
            conn.execute(f"ALTER TABLE {db.rel(table)} DROP COLUMN {pg.ident(g.column + OLD if g.again else g.column)}")


def _breaking(conn: Any) -> dict[str, tuple[int, list[str]]]:
    """The rows that break each state constraint now: how many, and the first of them."""
    out = {}
    for rid, view in conn.execute("SELECT id, view::text FROM exoapp_sys.constraints ORDER BY id").fetchall():
        n, rows = conn.execute(f"SELECT count(*), (array_agg(ident ORDER BY ident))[1:{SHOWN}] FROM {view}").fetchone()
        if n:
            out[rid] = (n, [str(r) for r in rows])
    return out
