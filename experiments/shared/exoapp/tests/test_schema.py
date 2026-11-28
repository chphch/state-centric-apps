"""Tests of the state schema parser (schema.py): the guide's worked examples, the notebook test app's schema, a
file with many violations, one change at a time to a good file, the lists after the table entries, the state
constraints across tables, the minimal code library and skills, and a time column's options. Standard library only:

    python3 -m unittest discover -s experiments/shared/exoapp/tests -v      (from the dataact folder)
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # experiments/shared
from exoapp import schema as S  # noqa: E402

GUIDE = HERE.parents[1] / "state_schema" / "README.md"  # the format this parser reads
FIXTURES = HERE / "fixtures"
NOTEBOOK = FIXTURES / "notebook" / "test-2.md"

ACCESS = "**Access**\n- `items.A1` Every item.\n- `items.A2` The user adds and deletes items."
TRIGGERS = "**Triggers**\n- `items.T1` When an item is added, the app gives it the next number."
CONSTRAINTS = "**State constraints**\n- `items.S1` An item has a name."

GOOD = f"""# Test state schema — v1

**Time zone** UTC

## app.items · stored
One item: its number and its name.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the item's number |
| `name` | text | user | the item's name |

{ACCESS}

{TRIGGERS}

{CONSTRAINTS}

## App code

## Out of scope
- sharing items: the app has no sharing
"""

TAGS = """## app.tags · stored
One tag of an item: the item and the tag's text.

| column | type | set by | what it holds |
|---|---|---|---|
| `item` | integer | user | the tagged item; links to app.items |
| `tag` | text | user | the tag |

**Access**
- `tags.A1` Every tag.

"""

# GOOD with a second table and a state constraint across the two
TWO = GOOD.replace("## App code", TAGS + "## State constraints across tables\n"
                   "- `across.S1` A tag in app.tags names an item of app.items.\n\n## App code")


def guide_block(marker: str) -> str:
    blocks = re.findall(r"````markdown\n(.*?)\n````", GUIDE.read_text(encoding="utf-8"), re.S)
    return next(b for b in blocks if marker in b)


def problems(text: str, **kw) -> list[S.Problem]:
    try:
        S.parse(text, **kw)
    except S.SchemaError as e:
        return e.problems
    return []


def messages(text: str, **kw) -> list[str]:
    return [p.message for p in problems(text, **kw)]


def line_of(text: str, needle: str, nth: int = 1) -> int:
    """The line of the nth line holding needle."""
    return [i for i, line in enumerate(text.splitlines(), 1) if needle in line][nth - 1]


class GuideExample(unittest.TestCase):
    def test_reads_the_worked_example(self):
        schema = S.parse(guide_block("## heart.sets"), fragment=True)
        t = schema.tables[0]
        self.assertEqual((t.qualified, t.state, t.ui), ("heart.sets", "stored", False))
        self.assertTrue(t.one_line.clean.startswith("One set of an exercise in a workout"))
        self.assertEqual([c.name for c in t.columns], ["id", "exercise_id", "weight", "reps", "completed",
                                                       "completed_at"])
        self.assertEqual([c.type for c in t.columns], ["text", "text", "real", "integer", "bool", "time"])
        self.assertEqual([c.set_by for c in t.columns], [("app",), ("user",), ("user",), ("user",), ("user",),
                                                         ("app",)])
        at = t.column("completed_at").time
        self.assertEqual((at.form, at.kind, at.none), ("ISO 8601 text in UTC", "moment", None))
        self.assertEqual([s.id for s in t.access], ["sets.A1", "sets.A2"])
        self.assertEqual(t.access[0].text.clean, "The sets in the user's own workouts.")
        self.assertEqual([s.id for s in t.triggers], ["sets.T1"])
        self.assertEqual(t.triggers[0].text.basis, [
            "shared/heart_state/lib/src/workouts.dart#markSetAsComplete",
            "shared/heart_state/lib/src/workouts.dart#_closePause",
            "lib/presentation/widgets/workout/rest.dart#startRest"])
        self.assertNotIn("basis", t.triggers[0].text.clean)
        self.assertEqual([s.id for s in t.constraints], ["sets.S1"])
        self.assertEqual(t.constraints[0].text.basis, ["shared/heart_db/lib/src/migrations/0011.dart#sets_new"])
        self.assertEqual([(s.id, s.table, s.kind) for s in schema.across], [("across.S1", "across", "S")])
        across = schema.across[0]
        self.assertEqual(across.text.clean, "A ticked set in heart.sets has a weight and reps when heart.exercises "
                                            "lists its exercise, through heart.workout_exercises, as a barbell lift.")
        self.assertEqual(across.tables, ["heart.sets", "heart.exercises", "heart.workout_exercises"])
        self.assertEqual(across.text.basis, ["shared/heart_models/lib/src/models/exercise_set.dart#canBeCompleted"])
        self.assertEqual([s.id for s in schema.statements()], ["sets.A1", "sets.A2", "sets.T1", "sets.S1",
                                                               "across.S1"])
        self.assertEqual(schema.across_reading("sets"), [across])
        self.assertEqual(schema.across_reading("heart.exercises"), [across])

    def test_reads_the_example_where_users_see_others_rows(self):
        schema = S.parse(guide_block("## sns.users"), fragment=True)
        self.assertEqual([t.qualified for t in schema.tables], ["sns.users", "sns.user_contacts", "sns.posts"])
        users, contacts, posts = schema.tables
        self.assertEqual((users.key_columns, users.column("password_hash").set_by), (["id"], ("app",)))
        self.assertTrue(users.column("password_hash").hidden)
        self.assertEqual(contacts.key_columns, ["user_id"])
        self.assertEqual([s.id for s in posts.access], ["posts.A1", "posts.A2", "posts.A3"])
        self.assertTrue(posts.access[0].text.clean.endswith("and the user's own posts."))
        self.assertEqual([(t.triggers, t.constraints) for t in schema.tables], [([], [])] * 3)
        self.assertEqual(schema.across, [])

    def test_a_fragment_is_not_a_document(self):
        found = messages(guide_block("## heart.sets"))
        self.assertTrue(any("starts with its title" in m for m in found))
        self.assertTrue(any("`## App code`" in m for m in found))
        self.assertTrue(any("`## Out of scope`" in m for m in found))
        # in a document, a constraint across tables names tables of the document; heart.exercises is left out
        self.assertTrue(any("heart.exercises, which is not a table of the state spec" in m for m in found))

    def test_the_test_apps_schema(self):
        schema = S.load(NOTEBOOK)
        self.assertEqual((schema.app, schema.version, schema.name), ("Notebook", "test-2", "notebook"))
        self.assertEqual([(t.name, t.state, t.ui) for t in schema.tables],
                         [("folders", "stored", False), ("notes", "stored", False), ("settings", "stored", False),
                          ("timer", "runtime", False), ("screen", "runtime", True), ("outbox", "stored", False)])
        notes = schema.table("notes")
        self.assertEqual([s.id for s in notes.state_rules()],
                         ["notes.A1", "notes.A2", "notes.T1", "notes.T2", "notes.T3", "notes.S1"])
        self.assertEqual(notes.access[1].text.basis, ["src/notes.py#add_note"])
        settings = schema.table("settings")
        self.assertEqual([(k.key, k.default, k.family) for k in settings.keys],
                         [("sort", "due", False), ("show_done", "true", False), ("folder_*_sort", None, True)])
        self.assertEqual([(i.name, i.side, i.args, i.sql_function) for i in schema.app_code],
                         [("note_slug", "sql", ["title"], ("note_slug", 1)), ("send_note", "server", None, None),
                          ("timer_alarm", "device", None, None)])
        self.assertEqual([(k.name, k.args) for k in schema.skills], [("due_count", ["day"])])
        self.assertEqual([(s.id, s.tables) for s in schema.across],
                         [("across.S1", ["notebook.timer", "notebook.notes"])])
        self.assertEqual(schema.across_reading("timer"), schema.across)
        self.assertEqual(schema.across_reading("folders"), [])
        due = notes.column("due").time
        self.assertEqual((due.day_at, due.mark, due.none), ((12, 0, 0), 1, 0))
        self.assertEqual([o.thing for o in schema.out_of_scope], ["sharing a folder"])
        self.assertEqual(schema.unverified(), [])

    def test_a_key_with_spaces(self):  # the app's own key can hold spaces (Tasks.org 13.4: `Hide check button`)
        text = NOTEBOOK.read_text(encoding="utf-8")
        text = text.replace("| `show_done` |", "| `Show done notes` |", 1)
        key = S.parse(text).table("settings").keys[1]
        self.assertEqual((key.key, key.ident), ("Show done notes", "Show_done_notes"))
        dup = text.replace("| `sort` |", "| `Show_done_notes` |", 1)
        self.assertTrue(any("comes twice" in p.message for p in problems(dup)))

    def test_a_key_family_may_end_in_any_text(self):
        # Firefly III names a warning record bill_overdue_<bill id>_<10 hex of a hash>; the developer kept those rows
        # in preferences, as the app does, so the format took a last <any text> (6.7.9 answer 17, 2026-11-25)
        text = NOTEBOOK.read_text(encoding="utf-8")
        row = "| `folder_<folders.id>_sort` |"
        ends = text.replace(row, "| `folder_<folders.id>_sort_<any text>` |", 1)
        self.assertEqual(problems(ends), [])
        self.assertEqual(S.key_pattern_parts("folder_<folders.id>_sort_<any text>"),
                         ["folder_", ("column", "folders", "id"), "_sort_", ("any",)])
        inside = text.replace(row, "| `folder_<any text>_<folders.id>_sort` |", 1)
        self.assertTrue(any("<any text> ends a pattern" in p.message for p in problems(inside)))
        alone = text.replace(row, "| `<any text>` |", 1)
        self.assertTrue(any("<any text> alone" in p.message for p in problems(alone)))
        other = text.replace(row, "| `folder_<folders.id>_<a hash>` |", 1)
        self.assertTrue(any("none of <table.column>, <one of a, b, ...> and <any text>" in p.message
                            for p in problems(other)))

    def test_keys_in_columns_the_app_names(self):  # a port keeps the app's names (Firefly III: `name`, `data`)
        text = NOTEBOOK.read_text(encoding="utf-8")
        text = text.replace("| `key` | text, key |", "| `name` | text, key |", 1)
        text = text.replace("| `value` | text |", "| `data` | text |", 1)
        bare = [p for p in problems(text) if "**Keys** (key `<column>`, value `<column>`)" in p.message]
        self.assertEqual(len(bare), 1, "\n".join(map(str, problems(text))))
        named = text.replace("**Keys**\n| key |", "**Keys** (key `name`, value `data`)\n| key |", 1)
        self.assertEqual(problems(named), [])
        self.assertEqual(S.parse(named).table("settings").keys_columns, ("name", "data"))
        wrong = text.replace("**Keys**\n| key |", "**Keys** (key name)\n| key |", 1)
        self.assertTrue(any("stands alone on its line, or names the columns" in p.message for p in problems(wrong)))


class Broken(unittest.TestCase):
    def test_every_violation_is_reported_with_its_line(self):
        found = problems((FIXTURES / "broken.md").read_text(encoding="utf-8"))
        want = [(3, "followed by the time zone"), (8, "written in backticks"), (9, "first word is one of"), (10, "`time (<stored form>; <kind>)`"),
                (11, "'epoch minutes' is not one the generator reads"), (12, "set by is"), (13, "is empty"),
                (18, "**Access** is out of order"), (19, "is a state constraint, under **Access**"),
                (20, "starts with its table's name"), (21, "a basis is `<path>#<name>`"),
                (22, "[unverified: <what>]"), (23, "C and R ids are the format before it"),
                (26, "goes under `## State constraints across tables`"), (27, "comes twice (first at line 26)"),
                (29, "**Triggers** comes once"), (30, "a trigger is written `When"),
                (32, "only a runtime table is a UI table"), (32, "one-line description"), (32, "no **Access**"),
                (39, "it names one"), (40, "broken.nothing, which is not a table of the state spec"),
                (41, "a state constraint across tables is"), (44, "shows its shape"), (45, "without arguments"),
                (46, "sql, server or device"), (47, "an App code item is"), (50, "a skill is"),
                (53, "an Out of scope item is")]
        for line, phrase in want:
            self.assertTrue(any(p.line == line and phrase in p.message for p in found),
                            f"line {line}: {phrase!r} not in\n" + "\n".join(map(str, found)))
        self.assertEqual(len(found), len(want), "\n".join(map(str, found)))

    def test_good_is_good(self):
        self.assertEqual(problems(GOOD), [])
        schema = S.parse(GOOD)
        t = schema.tables[0]
        self.assertEqual([(s.id, s.kind) for s in schema.statements()],
                         [("items.A1", "A"), ("items.A2", "A"), ("items.T1", "T"), ("items.S1", "S")])
        self.assertEqual((t.ui, schema.across, schema.app_code, schema.skills), (False, [], [], []))

    def test_one_change_at_a_time(self):
        code = "## App code\n"
        cases = [  # (what to replace, with what, the line to find in the result (None: the document's), phrase)
            ("# Test state schema — v1", "# Test schema v1", "# Test schema", "starts with its title"),
            ("## app.items · stored", "## app.items · cached", "## app.items", "table heading"),
            ("## app.items · stored", "## app.items · stored, ui", "## app.items", "only a runtime table"),
            ("One item: its number and its name.\n", "", "## app.items", "one-line description"),
            ("| column | type | set by | what it holds |", "| name | type | set by | holds |", "| name |",
             "header is"),
            ("|---|---|---|---|", "|---|---|", "|---|---|", "separator"),
            ("| `id` | integer |", "| id | integer |", "| id |", "backticks"),
            ("| `id` | integer |", "| `id` | int |", "| `id` |", "first word is one of"),
            ("| integer | app |", "| integer | system |", "| `id` |", "set by is"),
            ("| the item's name |", "|  |", "| `name` |", "is empty"),
            (ACCESS, "**Access** every item.", "**Access**", "**Access** stands alone"),
            ("`items.A1`", "`item.A1`", "item.A1", "starts with its table's name"),
            ("`items.A1`", "`items.T5`", "items.T5", "is a trigger, under **Access**"),
            ("`items.T1`", "`items.S7`", "items.S7", "is a state constraint, under **Triggers**"),
            ("`items.S1`", "`items.R1`", "items.R1", "C and R ids are the format before it"),
            ("- `items.S1` An item has a name.", "- `items.S1` An item has a name.\n- `items.S1` Again.",
             "Again.", "comes twice"),
            (ACCESS + "\n\n" + TRIGGERS, TRIGGERS + "\n\n" + ACCESS, "**Access**", "out of order"),
            (ACCESS + "\n\n", "", "## app.items", "no **Access**"),
            ("- `items.A1` Every item.\n- `items.A2` The user adds and deletes items.", "", "**Access**",
             "**Access** has no items"),
            (TRIGGERS, "**Triggers**", "**Triggers**", "leave it out when there are none"),
            (CONSTRAINTS, CONSTRAINTS + "\n\n**Triggers**\n- `items.T2` When x, y.", ("**Triggers**", 2),
             "**Triggers** comes once"),
            ("When an item is added, the app", "Adding an item makes the app", "items.T1",
             "a trigger is written `When"),
            ("An item has a name.", "An item's name is not one of the names in app.other.", "items.S1",
             "goes under `## State constraints across tables`"),
            (TRIGGERS, "**Changes**\n- `items.C1` Items are added.\n\n" + TRIGGERS, "**Changes**",
             "**Changes** and **Rules** are the format before it"),
            ("An item has a name.", "An item has a name. — basis: items.py", "items.S1", "a basis is"),
            ("An item has a name.", "An item has a name. - basis: `a.py#b`", "items.S1", "after ' — basis: '"),
            ("An item has a name.", "An item has a name [unverified: why", "items.S1", "[unverified: <what>]"),
            ("## Out of scope\n- sharing items: the app has no sharing\n", "", None,
             "ends with the list `## Out of scope`"),
            ("## App code\n\n", "", None, "ends with the list `## App code`"),
            (code, code + "- nope\n", "- nope", "an App code item is"),
            (code, code + "- `slug`: makes a slug; SQL calls `slug(name)`\n", "`slug`", "an App code item is"),
            (code, code + "- `slug` · sql: makes a slug\n", "`slug`", "shows its shape, `slug(<arguments>)`"),
            (code, code + "- `mail(to)` · server: mails it\n", "`mail(to)`", "server code is named without"),
            (code, code + "- `beep` · client: beeps\n", "`beep`", "marked sql, server or device, not 'client'"),
            (code, code + "- `slug(name)` · sql: a\n- `slug(name)` · sql: b\n", "· sql: b", "comes twice"),
            ("## Out of scope", "## Skills\n- `count`: counts\n\n## Out of scope", "`count`", "a skill is"),
            ("- sharing items: the app has no sharing", "- nothing", "- nothing", "an Out of scope item is"),
            ("| the item's name |", "| the item's name |\n| `at` | time | app | when |", "| `at` |",
             "`time (<stored form>; <kind>)`"),
            ("| the item's name |", "| the item's name |\n| `at` | time (epoch minutes; moment) | app | when |",
             "| `at` |", "stored form"),
            ("| the item's name |", "| the item's name |\n| `at` | time (epoch ms; instant) | app | when |",
             "| `at` |", "kind is"),
            ("| the item's name |", "| the item's name |\nSome note.", "Some note.", "unexpected line"),
            (CONSTRAINTS, CONSTRAINTS + "\n\n**Keys**\n| key | value form | default | what it does |\n"
             "|---|---|---|---|\n| `k` | a number | `1` | something |", "## app.items",
             "holds a key and its value in the columns `key` and `value`"),
            ("## App code", "## other.more · stored\nOne more.\n\n| column | type | set by | what it holds |\n"
             "|---|---|---|---|\n| `x` | text | user | x |\n\n**Access**\n- `more.A1` All.\n\n## App code", None,
             "one schema name"),
        ]
        for old, new, needle, phrase in cases:
            with self.subTest(phrase=phrase, old=old[:30]):
                self.assertIn(old, GOOD)
                text = GOOD.replace(old, new, 1)
                found = problems(text)
                line = 0 if needle is None else line_of(text, *needle) if isinstance(needle, tuple) \
                    else line_of(text, needle)
                ok = [p for p in found if phrase in p.message and p.line == line]
                self.assertTrue(ok, f"{phrase!r} at line {line} not in\n" + "\n".join(map(str, found)))

    def test_the_lists_after_the_tables(self):
        def at(text: str, needle: str, phrase: str, nth: int = 1) -> None:
            line = line_of(text, needle, nth)
            self.assertTrue(any(p.line == line and phrase in p.message for p in problems(text)),
                            f"{phrase!r} at line {line} not in\n" + "\n".join(map(str, problems(text))))

        moved = GOOD.replace("## App code\n", "## App code\n\n" + TAGS, 1)  # a table after a list
        at(moved, "## app.tags", "table entries come before")
        across = "## State constraints across tables\n- `across.S1` A tag in app.tags names an item of app.items.\n\n"
        late = TWO.replace(across, "").replace("## Out of scope", across + "## Out of scope")
        at(late, "## State constraints across tables", "comes before `## App code`")
        twice = GOOD.replace("## Out of scope", "## App code\n\n## Out of scope")
        at(twice, "## App code", "`## App code` comes once", nth=2)
        skills_late = GOOD + "\n## Skills\n- `count()`: counts the items. Saved from \"how many items\".\n"
        at(skills_late, "## Skills", "`## Skills` comes before `## Out of scope`")


class ReadAndWriteSentences(unittest.TestCase):
    """A1 is the read sentence (the rows the user sees, the hidden columns) and A2 on are the writes: the agent
    description leaves out A1, and the PostgreSQL app state turns A1 into row-level security."""

    def test_the_guide_splits_reads_from_writes(self):
        schema = S.parse(guide_block("## sns.users"), fragment=True)
        users, contacts, posts = (schema.table(n) for n in ("users", "user_contacts", "posts"))
        self.assertEqual(users.access_read.text.clean, "All users.")
        self.assertEqual([s.id for s in users.access_writes], ["users.A2"])
        self.assertEqual(contacts.access_read.id, "user_contacts.A1")
        self.assertEqual(posts.access_read.id, "posts.A1")
        self.assertEqual([s.id for s in posts.access_writes], ["posts.A2", "posts.A3"])

    def test_access_without_a1_is_a_violation(self):
        text = GOOD.replace(ACCESS, "**Access**\n- `items.A2` The user adds and deletes items.")
        self.assertEqual([(p.line, p.message) for p in problems(text)],
                         [(line_of(text, "`items.A2`"), "app.items: **Access** has `items.A1`, the read sentence "
                                                        "(the rows the user sees); the "
                                                        "writes are A2 on")])


class Across(unittest.TestCase):
    def test_two_tables(self):
        schema = S.parse(TWO)
        self.assertEqual([(s.id, s.tables) for s in schema.across], [("across.S1", ["app.tags", "app.items"])])
        self.assertEqual(schema.across_reading("items"), schema.across)
        self.assertEqual(schema.across_reading("app.tags"), schema.across)

    def test_checks(self):
        item = "- `across.S1` A tag in app.tags names an item of app.items."
        cases = {
            "- `across.S1` A tag in app.tags is not empty.": "it names one",
            "- `across.S1` Tags are short.": "it names none",
            "- `across.S1` A tag in app.tags names an item of app.things.": "app.things, which is not a table",
            item + "\n- `across.S1` Again app.tags and app.items.": "comes twice",
            "- `tags.S1` A tag names an item of app.items.": "a state constraint across tables is",
            "": "`## State constraints across tables` has no items",
        }
        for new, phrase in cases.items():
            with self.subTest(phrase=phrase):
                text = TWO.replace(item, new, 1)
                self.assertTrue(any(phrase in m for m in messages(text)), "\n".join(messages(text)))

    def test_a_fragment_names_tables_it_leaves_out(self):
        fragment = TAGS + "## State constraints across tables\n- `across.S1` A tag in app.tags names an item of " \
                          "app.items.\n"
        schema = S.parse(fragment, fragment=True)
        self.assertEqual(schema.across[0].tables, ["app.tags", "app.items"])
        self.assertTrue(any("app.items, which is not a table" in m for m in messages(fragment)))


class AppCodeAndSkills(unittest.TestCase):
    QUEUES = ("## app.outbox · stored\nA message to send: its text and whether it was sent.\n\n"
              "| column | type | set by | what it holds |\n|---|---|---|---|\n| `id` | integer | app | the message |\n"
              "| `status` | text | app | queued, sent or failed |\n\n**Access**\n- `outbox.A1` Every message.\n\n"
              "## app.timer · runtime\nThe running timer: when it rings.\n\n"
              "| column | type | set by | what it holds |\n|---|---|---|---|\n| `id` | integer | app | the timer |\n"
              "| `rang_at` | text | app | when it rang |\n\n**Access**\n- `timer.A1` The timer.\n\n")

    def test_the_three_sides_and_skills(self):
        text = GOOD.replace("## App code\n", self.QUEUES + "## App code\n"
                            "- `slug(name)` · sql: makes a slug; the trigger that fills a slug calls it\n"
                            "- `pad(text, …)` · sql: pads any number of texts\n"
                            "- `none()` · sql: takes no argument\n"
                            "- `mailer` · server: follows app.outbox and writes status back\n"
                            "- `buzzer` · device: follows app.timer and writes rang_at back\n"
                            ).replace("## Out of scope", "## Skills\n- `count_items(name)`: counts the items with a "
                                      "name. Saved from \"how many items are called x\".\n\n## Out of scope")
        schema = S.parse(text)
        self.assertEqual([(i.name, i.side, i.args, i.sql_function) for i in schema.app_code],
                         [("slug", "sql", ["name"], ("slug", 1)), ("pad", "sql", ["text", "…"], ("pad", -1)),
                          ("none", "sql", [], ("none", 0)), ("mailer", "server", None, None),
                          ("buzzer", "device", None, None)])
        self.assertEqual([i.follows for i in schema.app_code], [None, None, None, "outbox", "timer"])
        self.assertEqual([(k.name, k.args) for k in schema.skills], [("count_items", ["name"])])
        self.assertTrue(schema.skills[0].text.clean.startswith("counts the items with a name."))

    def test_server_and_device_code_name_the_table_they_follow(self):
        base = GOOD.replace("## App code\n", self.QUEUES + "## App code\n@ITEM@")
        cases = [("- `mailer` · server: sends what is queued and writes status back\n",
                  "server code names the stored table it follows first, as `follows app.<table>`"),
                 ("- `mailer` · server: follows app.timer and writes status back\n",
                  "server code follows a stored table (its queue), and app.timer is runtime"),
                 ("- `buzzer` · device: follows app.outbox and writes status back\n",
                  "device code follows a runtime table (the state the device applies), and app.outbox is stored")]
        for line, phrase in cases:
            with self.subTest(line=line):
                found = messages(base.replace("@ITEM@", line))
                self.assertTrue(any(phrase in m for m in found), "\n".join(found))

    def test_skills_are_named_once(self):
        text = GOOD.replace("## Out of scope", "## Skills\n- `a(x)`: one.\n- `a(y)`: two.\n\n## Out of scope")
        self.assertTrue(any("skill `a` comes twice" in m for m in messages(text)))


class TheFormatBeforeIt(unittest.TestCase):
    """A file in the format before this one (git tag exoapp-v1) is refused with the new parts named."""

    OLD = """## app.items · stored
One item.

| column | type | set by | what it holds |
|---|---|---|---|
| `id` | integer | app | the item's number |

**Changes**
- `items.C1` Items are added.

**Rules**
- `items.R1` An item has a number.

**Access** every item.
"""

    def test_refused_with_the_new_parts(self):
        found = messages(self.OLD, fragment=True)
        self.assertEqual(sum("**Changes** and **Rules** are the format before it" in m for m in found), 2)
        self.assertTrue(any("**Access** stands alone on its line" in m for m in found))
        self.assertFalse(any("C1" in m or "R1" in m for m in found), found)  # one violation per old part
        self.assertEqual(len(found), 3, found)


class TypeOptions(unittest.TestCase):
    """A time column's options and the key mark (the guide's 파일 모양)."""

    TIME = "| `due` | time (epoch ms; day or moment; day at 12:00; moment at :01; none 0) | user | when it is due |"

    def test_read_with_no_flag(self):
        text = GOOD.replace("| the item's name |", "| the item's name |\n" + self.TIME
                            + "\n| `gone` | time (epoch s; moment; none -1) | app | when it went |")
        t = S.parse(text).tables[0]
        self.assertEqual((t.column("due").time.none, t.column("gone").time.none), (0, -1))

    def test_the_guides_options(self):
        text = GOOD.replace("| `id` | integer |", "| `id` | integer, key |").replace(
            "| the item's name |", "| the item's name |\n" + self.TIME
            + "\n| `kind` | integer | user | 0 at a time, 1 an offset |"
            + "\n| `at` | time (epoch ms; moment; none 0; when kind in (0)) | user | when, or an offset |")
        t = S.parse(text).tables[0]
        self.assertEqual(t.key_columns, ["id"])
        self.assertEqual(t.column("due").time, S.TimeSpec("epoch ms", "day or moment", (12, 0, 0), 1, 0, None))
        self.assertEqual(t.column("at").time.when, ("kind", (0,)))

    def test_hidden_marks_a_column_no_user_sees(self):
        text = GOOD.replace("| `id` | integer |", "| `id` | integer, hidden, key |").replace(
            "| the item's name |", "| the item's name |\n| `token` | text, hidden | app | a secret the app keeps |")
        t = S.parse(text).tables[0]
        self.assertEqual((t.column("token").hidden, t.column("token").key, t.column("token").type), (True, False, "text"))
        self.assertEqual((t.column("id").hidden, t.column("id").key), (True, True))
        self.assertFalse(S.parse(GOOD).tables[0].column("id").hidden)

    def test_options_are_checked(self):
        bad = {"time (epoch ms; moment; day at 12:00)": "for a kind that holds a day alone",
               "time (epoch ms; day; moment at :01)": "for the kind `day or moment`",
               "time (ISO 8601 text in UTC; day; day at 12:00)": "for epoch forms",
               "time (epoch ms; day or moment; day at 25:00)": "not a time of day",
               "time (epoch ms; moment; soon)": "not a time option",
               "time (epoch ms; moment; when other in (1))": "`when` names a column"}
        for cell, phrase in bad.items():
            with self.subTest(cell=cell):
                text = GOOD.replace("| the item's name |", f"| the item's name |\n| `at` | {cell} | user | when |")
                self.assertTrue(any(phrase in p.message for p in problems(text)), problems(text))


# GOOD with an owner column, a deletion time, and the two declarations (dataact REQUIREMENTS.md §논문 서술, the line on
# a table entry's declarations)
DECLARED = GOOD.replace(
    "| `name` | text | user | the item's name |",
    "| `name` | text | user | the item's name |\n| `owner_id` | text | app | the user who added it |\n"
    "| `deleted_at` | time (ISO 8601 text in UTC; moment) | app | when the user deleted it; NULL until then |").replace(
    ACCESS, "**Owner** `owner_id`\n**Delete** `deleted_at`\n\n" + ACCESS)


class TimeZone(unittest.TestCase):
    """The **Time zone** line after the title (REQUIREMENTS.md §논문 서술, the time zone line)."""

    def test_one_zone_for_the_app(self):
        zone = S.parse(GOOD.replace("**Time zone** UTC", "**Time zone** America/Los_Angeles")).time_zone
        self.assertEqual((zone.name, zone.per_user, zone.line), ("America/Los_Angeles", False, 3))

    def test_a_zone_per_user(self):
        text = TWO.replace("**Time zone** UTC", "**Time zone** per user: `app.tags.tag` in the row whose `item` is "
                                                "the user, else Asia/Seoul")
        zone = S.parse(text).time_zone
        self.assertEqual((zone.name, zone.table, zone.column, zone.user_column, zone.per_user),
                         ("Asia/Seoul", "tags", "tag", "item", True))
        self.assertTrue(any("holds an IANA name, so its type is text" in m
                            for m in messages(text.replace("`app.tags.tag`", "`app.tags.item`"))))
        self.assertTrue(any("app.nope is not a table" in m for m in messages(text.replace("app.tags.tag", "app.nope.x"))))
        self.assertTrue(any("app.tags.who, the column that names the row's user" in m
                            for m in messages(text.replace("`item` is the user", "`who` is the user"))))

    def test_the_line_is_needed_and_checked(self):
        missing = GOOD.replace("**Time zone** UTC\n\n", "")
        self.assertTrue(any(p.line == 3 and "followed by the time zone" in p.message for p in problems(missing)))
        self.assertTrue(any("is not an IANA time zone name" in m
                            for m in messages(GOOD.replace("**Time zone** UTC", "**Time zone** Mars/Olympus"))))
        self.assertTrue(any("**Time zone** is an IANA name, or `per user:" in m
                            for m in messages(GOOD.replace("**Time zone** UTC", "**Time zone** the user's own"))))
        self.assertEqual(S.parse(guide_block("## heart.sets"), fragment=True).time_zone, None)  # a fragment has none


class Declarations(unittest.TestCase):
    """**Owner** and **Delete** in a table entry (REQUIREMENTS.md §논문 서술, the line on a table entry's declarations)."""

    def test_read(self):
        t = S.parse(DECLARED).tables[0]
        self.assertEqual((t.owner, t.delete, t.declarations()), ("owner_id", "deleted_at",
                                                                 [("Owner", "owner_id"), ("Delete", "deleted_at")]))
        self.assertEqual(t.declared_at["Owner"], line_of(DECLARED, "**Owner**"))
        self.assertEqual(S.parse(GOOD).tables[0].declarations(), [])

    def test_checked(self):
        cases = [("**Owner** `owner_id`", "**Owner** `nobody`", "`nobody`, which is not a column of the table"),
                 ("| `owner_id` | text | app |", "| `owner_id` | text | user |", "its set by is `app`"),
                 ("**Delete** `deleted_at`", "**Delete** `owner_id`", "so it is a time column"),
                 ("**Owner** `owner_id`", "**Owner** owner_id", "**Owner** names one column on its line"),
                 ("**Owner** `owner_id`\n**Delete** `deleted_at`\n\n" + ACCESS,
                  ACCESS + "\n\n**Owner** `owner_id`\n**Delete** `deleted_at`", "is out of order")]
        for old, new, phrase in cases:
            with self.subTest(new=new):
                text = DECLARED.replace(old, new, 1)
                self.assertNotEqual(text, DECLARED)
                self.assertTrue(any(phrase in m for m in messages(text)), messages(text))

    def test_a_deleted_row_a_user_restores(self):
        """A **Delete** column may be `user, app`: the app sets it on a delete, a user's write empties it (a restore,
        as Immich v1.105.1's trash); an **Owner** column stays the app's alone."""
        restored = DECLARED.replace("| `deleted_at` | time (ISO 8601 text in UTC; moment) | app |",
                                    "| `deleted_at` | time (ISO 8601 text in UTC; moment) | user, app |")
        self.assertNotEqual(restored, DECLARED)
        self.assertEqual([m for m in messages(restored) if "**Delete**" in m], [])
        self.assertEqual(S.parse(restored).tables[0].column("deleted_at").set_by, ("user", "app"))
        owned = DECLARED.replace("| `owner_id` | text | app |", "| `owner_id` | text | user, app |")
        self.assertTrue(any("**Owner** `owner_id`: the app sets the column it declares" in m for m in messages(owned)))


class AtCommit(unittest.TestCase):
    """A trigger run once per changed unit at COMMIT (REQUIREMENTS.md §논문 서술, the line on when triggers run)."""

    SENTENCE = ("- `items.T2` At COMMIT, once for each item whose rows in app.items or app.tags changed, the app sets "
                "the item's name to its tags joined.")

    def test_read(self):
        text = TWO.replace(TRIGGERS, TRIGGERS + "\n" + self.SENTENCE)
        t1, t2 = S.parse(text).table("items").triggers
        self.assertEqual((t1.at_commit, t2.at_commit), (False, True))
        self.assertEqual(t2.tables, ["app.items", "app.tags"])

    def test_checked(self):
        for sentence, phrase in (
                (self.SENTENCE.replace("once for each item", "for the item"), "a trigger run at COMMIT is written"),
                (self.SENTENCE.replace(" changed,", " were changed:"), "a trigger run at COMMIT is written"),
                (self.SENTENCE.replace("app.items or app.tags", "the items"), "names the tables whose changed rows"),
                (self.SENTENCE.replace("app.tags", "app.labels"), "app.labels, which is not a table"),
                (self.SENTENCE.replace("At COMMIT, once", "Later, once"), "a trigger is written `When")):
            with self.subTest(sentence=sentence):
                text = TWO.replace(TRIGGERS, TRIGGERS + "\n" + sentence)
                self.assertTrue(any(phrase in m for m in messages(text)), messages(text))


class KoreanTriggers(unittest.TestCase):
    """The trigger forms of a state spec written in Korean (../state_schema/README.md §한국어로 쓰는 state spec)."""

    IN_STATEMENT = "- `items.T2` 사용자가 item 을 더할 때, 앱은 이름이 비어 있으면 이름을 무제로 둔다."
    AT_COMMIT = ("- `items.T2` COMMIT 할 때, app.items 또는 app.tags 의 row 가 바뀐 item 마다 한 번, 앱은 그 item 의 "
                 "이름을 태그를 이은 글로 둔다.")

    def test_read(self):
        t2 = S.parse(TWO.replace(TRIGGERS, TRIGGERS + "\n" + self.IN_STATEMENT)).table("items").triggers[1]
        self.assertFalse(t2.at_commit)
        t2 = S.parse(TWO.replace(TRIGGERS, TRIGGERS + "\n" + self.AT_COMMIT)).table("items").triggers[1]
        self.assertTrue(t2.at_commit)
        self.assertEqual(t2.tables, ["app.items", "app.tags"])

    def test_checked(self):
        for sentence, phrase in (
                (self.AT_COMMIT.replace("마다 한 번, ", "에서 "), "COMMIT 할 때 도는 트리거는"),
                (self.AT_COMMIT.replace("app.items 또는 app.tags", "item 들"), "names the tables whose changed rows"),
                (self.IN_STATEMENT.replace("더할 때, ", "더하면 "), "트리거는 `<쓰기의 조건> 때,")):
            with self.subTest(sentence=sentence):
                text = TWO.replace(TRIGGERS, TRIGGERS + "\n" + sentence)
                self.assertTrue(any(phrase in m for m in messages(text)), messages(text))

    def test_state_documentation_and_step_2_name_the_korean_form(self):
        from exoapp.agent_description import usage  # noqa: PLC0415
        korean = S.parse(TWO.replace(TRIGGERS, TRIGGERS + "\n" + self.AT_COMMIT))
        english = S.parse(TWO.replace(TRIGGERS, TRIGGERS + "\n" + AtCommit.SENTENCE))
        self.assertIn('begins "At COMMIT" or "COMMIT 할 때"', "\n".join(usage(korean)))
        self.assertIn('begins "At COMMIT" runs', "\n".join(usage(english)))
        sys.path.insert(0, str(HERE.parents[1] / "app_builder"))
        import rule_checker as RC  # noqa: PLC0415
        t2 = korean.table("items").triggers[1]
        self.assertIn(RC.KO_AT_COMMIT, RC.translate_prompt(korean, t2, None))
        self.assertIn(RC.KO_AT_COMMIT, RC.examples_prompt(korean, t2.id, "trigger", t2.text.clean, None))
        e2 = english.table("items").triggers[1]
        self.assertNotIn(RC.KO_AT_COMMIT, RC.translate_prompt(english, e2, None))

    def test_english_messages_stay(self):
        """A malformed English trigger gets the English message it got before the Korean forms."""
        text = TWO.replace(TRIGGERS, TRIGGERS + "\n- `items.T2` COMMIT runs this, the app sets the name.")
        self.assertTrue(any("a trigger is written `When" in m for m in messages(text)), messages(text))


if __name__ == "__main__":
    unittest.main()
