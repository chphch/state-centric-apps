"""Hypothesis 3's two building guides (../README.md, 개발 agent): the state schema guide with its examples taken
from a made-up app, and the guide to building the same kind of app with functions, using the same made-up app at
the same length. The calls that write them see neither the drawn apps nor their stories, records or requests.

    python3 guides.py schema    # one call invents the app and rewrites only the original's example passages
    python3 guides.py api       # one call writes the API guide from the copy, the made-up app and the API rules
    python3 guides.py check     # a call that wrote neither compares the two with the original and the stories

The copy is put together by code: the original (../../shared/state_schema/v1.md) with the passages in EXAMPLES
replaced and the experiment's header and pointers in REMOVED cut, so everything else stays byte for byte. Writes
guides/: state_schema.md, api.md, app.json (the made-up app), calls.jsonl (each call's meta), check.json.
"""
import argparse
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
OUT = HERE / "guides"
ORIGINAL = HERE.parents[1] / "shared" / "state_schema" / "v1.md"  # the guide the current compiler reads
# The drawn app's stories, which only the check sees (K is 1, ../stories/scripts/s6_draw.py).
APP_FEATURES = HERE / "apps" / "snuhcs-course_swpp-2026-project-team-08" / "users" / "app_features.json"
_spec = importlib.util.spec_from_file_location("eval_llm", HERE.parents[1] / "shared" / "eval" / "llm.py")
llm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(llm)

EFFORT = "high"
CHECK_EFFORT = "high"
# The jobs of the apps the experiments use; the made-up app does none of them.
AVOID = ("to-do lists and task management", "personal finance and budgeting",
         "workouts, fitness, body weight or nutrition tracking", "children's meals and feeding")
ENTRY = "Heart of yours(운동 기록 앱)의 `heart.sets`"
# (key, the original's passage, the rule the passage shows); every passage occurs once in the original.
EXAMPLES = [
    ("cross_table_pointer", "(아래 `sets.R2` 가 `heart.exercises` 를 읽듯이)",
     "a pointer, in brackets, to the complete entry's rule that reads another table: that rule's id and the table it "
     "reads"),
    ("keeping_change", "Tasks.org 에서 마감을 지우면 마감 기준 알림도 지우는 `tasks.C6` 가 `alarms.R5`(마감 기준 알림은 마감이 "
     "있는 할 일에만)를 지킨다.",
     "a change of the table that a cross-table rule reads, written so that the rule holds: the change, its id, and "
     "the rule's id with the rule in brackets"),
    ("unkept_condition", "목록을 지워도 앱은 마지막으로 본 목록 설정을 고치지 않으므로, `app_settings.R3` 는 \"쓰기는 이 설정을 "
     "있는 목록으로만 정한다\"이다.",
     "a condition the app itself does not keep, so the rule is written as a condition on writes: why the app does "
     "not keep it, and the rule's id and sentence in quotes"),
    ("mixed_time", "예: Tasks.org 의 마감은 `time (epoch ms; day or moment; day at 12:00; moment at :01)`.",
     "an integer time column that holds both date-only values and date-and-time values, with the stored time of a "
     "date-only value and the second that marks a date-and-time value"),
    ("conditional_time", "예: Tasks.org 의 `alarms.time` 은 `time (epoch ms; moment; none 0; when type in (0, 4))`.",
     "a column that is a time only in the rows of some types, whose none value is not NULL"),
    ("key_name", "`` `p_sort_mode` ``", "the name of one settings key, written as `` `<name>` ``"),
    ("key_family", "`` `filter_sort_list_<caldav_lists.cdl_account>_<caldav_lists.cdl_uuid>_sort_mode` or "
     "`filter_sort_tag_<tagdata.remoteId>_sort_mode` or `filter_sort_builtin_<one of my_tasks, today, "
     "recently_modified>_sort_mode` ``",
     "a key family of several shapes joined by ' or ', inside `` ``, using both placeholder kinds: <table.column> "
     "(one shape with two placeholders from the same table) and <one of a, b, c>"),
    ("file_name", "`15.13.h1.md` 면 `15.13.h1.examples.jsonl`",
     "a state schema file's name and the name of its examples file"),
]
# The experiment's header and its pointers into the experiment's documents, which the developer must not read.
REMOVED = [
    "> 새 앱을 짓는 개발자와 기존 앱을 옮기는 LLM 이 같이 지키는 기준이다",
    " (예시를 빼는 까닭은 `../../conversion/README.md` §옮긴 판이 지키는 것)",
    " (`../../../REQUIREMENTS.md` §평가 의 원칙 2)",
    " (생성기는 `../exoapp/README.md`)",
]
# Words that would show one of the original's apps.
FORBIDDEN = ("Tasks.org", "heart", "Heart", "caldav", "tagdata", "15.13", "kit-g")

SCHEMA_SYSTEM = "You rewrite the examples of a guide so that they come from one made-up app. Answer with JSON only."
SCHEMA_PROMPT = """The guide below tells a developer how to write the state schema of an app. Its examples come from two real apps. Replace them with examples from one made-up app, so that a developer learns the same rules without seeing either real app.

First invent the app. It is not modeled on any existing app. It does none of these jobs: {avoid}. It keeps stored state and also runtime state that lives in memory while the app runs (for example, something in progress), and it has a settings table whose rows are keys.

Then write a replacement for each passage listed under "Passages". A replacement shows the same rule as the passage it replaces, says it with the same kind of detail, keeps the passage's language (Korean prose stays Korean, schema text stays English) and is about as long. All the replacements come from your app and agree with each other: the same table and column names, and ids that point at each other where the originals do.

The passage "entry" is the guide's complete entry: replace it with the complete entry of one stored table of your app in the guide's file shape, written as a new app's entry: no basis lines, and the table's key column (the one whose value names the row, like the original's id) has ", key" at the end of its type, while a column that links to another table's row does not. Its first paragraph says which app and table it is, that a new app's entry has no basis, and that the example writes after it are shown as ExoApp writes them after the LLM judged them, though they live in the examples file. The entry has about six columns, among them the key column and one time column; its changes include one that also changes runtime state; its rules include a range rule and the rule that reads another table which the passage "cross_table_pointer" names; and it ends with example writes for that change and for two rules, in the original's form.

Answer with JSON only:
{{"app": {{"name": "<the app's name>", "about": "<one sentence on who uses it and what for>", "tables": ["<schema>.<table> · stored or runtime: what a row holds", "..."]}}, "passages": {{"<key>": "<replacement>", "...": "..."}}}}

Passages (key, the rule it shows, then the passage):
{passages}

The guide:
{guide}
"""


API_SYSTEM = "You write a guide for developers in Markdown. Answer with the guide only."
API_PROMPT = """A developer will build an app whose user has an assistant that calls the app's functions. Write the guide that tells the developer how to build such an app. The second guide below tells another developer how to build the same kind of app by writing a state schema; yours is its counterpart for building with functions, and the two must help their reader equally.

What the developer builds:
{rules}

The file shape the developer follows:
{shape}

Write the guide:
- in Korean like the second guide, with code, names and schema text in English;
- with a section for each part of the second guide that has a counterpart when building with functions: the parts the developer writes and what each function's description says (its job; each parameter's meaning, stored form, none and default; what it returns, in what order and how none and times look; what it changes along with it, including other tables and runtime state; when it refuses), the rules (one value's range; conditions across data; a rule that reads another table, checked by the function that takes the write; a change of the read table that keeps that rule; a condition the app itself does not keep, which the functions then refuse to break), access per user, testing the rules and changes with real values, what not to write (the answer to a particular request, or how to solve it) and the file shape;
- with a file shape section that covers, in terms of functions, what the second guide's file shape covers: how a parameter or a returned value shows a date alone or a date with a time and how it shows none, how the functions read and set a settings key and a key family, and how names are written;
- with examples from the made-up app below only, using the same tables, columns, rules and values as the second guide's examples, and a complete example of the second guide's complete entry's table built this way: its schema.sql statement, its functions with their descriptions and input schemas, the app code for its changes and rules, and tests matching the second guide's example writes;
- with as much explanation as the second guide: your text outside code blocks is {target} characters within 5% (the second guide's is {target}), and each of your sections has about as much text outside code blocks as its counterpart. The second guide's sections have this much text outside code blocks, in characters: {sections}. Code blocks are counted apart, since code takes more characters than a schema entry to say the same thing: yours hold at most {code_cap} characters in all (the second guide's hold {code}). The file shape's code shows each file's shape once, and the complete example shows, as code, the same table, changes, rules and example writes as the second guide's complete entry: the table's statement, the functions that its tests call, the app code they need and one test for each example write, written compactly, with no helper function or test setup beyond what those need.

The made-up app:
{app}

The second guide:
{copy}
"""
API_RULES = """- the data model: the tables that hold the app's state, stored tables and runtime state that lives in memory while the app runs;
- the app code, which carries out each write's side effects and checks the rules;
- the functions that the assistant calls, each with a description. One function does one job, as with Android AppFunctions or MCP tools. How many functions there are and which filter parameters they take is the developer's choice. No function takes SQL or any other query language."""
API_SHAPE = """- schema.sql: the data model as SQLite statements. Stored tables are CREATE TABLE; the runtime tables, which live in memory while the app runs and start empty when it starts, are CREATE TEMP TABLE.
- tools.py: the app code and the functions.
  - APP_DESCRIPTION = "<one paragraph>": what the app keeps, shown to the assistant before any function.
  - Each function the assistant calls is a top-level function whose first parameter is db, decorated @tool(description, input_schema); tool is given to the module when it loads, so tools.py imports nothing for it.
  - description: its first line is what the assistant's list of functions shows; the rest is shown with the parameters when the assistant looks the function up. The assistant sees no return schema, so the description says what the function returns.
  - input_schema: an MCP tool's inputSchema, a JSON Schema object: each property has a type and a description, and enum, default, minimum, maximum or items where they apply; a parameter without a default is listed in required. Parameters are named one by one (no *args or **kwargs).
  - Any other top-level function is app code that the functions share; the assistant does not see it.
  - tools.py runs on Python 3.10 and may import only datetime, json, math, re and uuid.
  - db is the app's database and clock: db.read(sql, params) returns the rows as dicts; db.write(sql, params) returns {"rows_changed": n, "last_id": id}; db.now() returns the current moment as a datetime in the user's time zone. The database holds the data of the user the assistant works for.
  - A call is one transaction: its writes are kept when it returns and undone when it raises. A function refuses by raising, and the assistant sees the exception's message.
  - The assistant calls a function as apis.<app>.<function>(name=value, ...) and gets back what it returns, as JSON.
- tests.py: the developer's tests of the rules and changes, run on a fresh database while building; they are not part of the app."""
TOLERANCE = 0.10  # the prompt aims at 5%; four attempts landed 7-13% over at ~100k output tokens each, so a guide
# within 10% is taken (../results.md, 개발자 카드와 짓는 법 안내문)
ATTEMPTS = 5  # each later attempt is told the last one's length by section, beside the copy's
CODE_CAP = 2  # the API guide's code blocks hold at most this many times the copy's; compact code showing the copy's
# complete entry took under twice its characters in the earlier tries (../results.md, 개발자 카드와 짓는 법 안내문)

CHECK_SYSTEM = "You check two guides that a study gives to two developers. Answer with JSON only."
CHECK_PROMPT = """A study gives two developers one guide each. Guide A tells how to build an app by writing a state schema; guide B tells how to build the same kind of app with functions that the user's assistant calls. Guide A is a copy of an original guide in which only the passages that showed two real apps were replaced with passages from a made-up app; guide B was written to match guide A. The developers will build an app from user stories, listed at the end; neither saw them before.

Check:
1. Each replaced passage below (original, then replacement): does the replacement show the same rule as the original passage, with the same kind of detail?
2. Do all the examples of both guides come from one made-up app, the same in both guides (the same tables, columns, rules and values)?
3. Is the made-up app an existing app, or does it do any of these jobs: {avoid}?
4. Does guide B state these rules of building with functions, no more and no less: {rules} Does it add anything that would make the app stronger or weaker than its developer chooses (for example a limit on the number of functions or their parameters)?
5. Is either guide less helpful to its reader than the other: is there a part that one guide explains with care and the other passes over?
6. Do the examples of either guide show data, rules or functions that do the work of one of the stories below? Ordinary things such as names, dates or times do not count.

Answer with JSON only: {{"items": [{{"n": 1, "ok": true or false, "reason": "<one or two sentences>"}}, ...]}} with one item for each check.

Replaced passages:
{passages}

Guide A:
{copy}

Guide B:
{api}

User stories:
{stories}
"""


def original() -> str:
    return ORIGINAL.read_text()


def cut(text: str) -> str:
    """The original without the experiment's header paragraph and pointers."""
    head = REMOVED[0]
    start = text.index(head)
    end = text.index("\n", start) + 1
    text = text[:start] + text[end:].lstrip("\n")
    for pointer in REMOVED[1:]:
        assert text.count(pointer) == 1, pointer
        text = text.replace(pointer, "")
    return text


def passages(text: str) -> list[tuple[str, str, str]]:
    """EXAMPLES plus the complete entry, which runs from ENTRY to the end of the guide."""
    for _, passage, _ in EXAMPLES:
        assert text.count(passage) == 1, passage
    entry = text[text.index(ENTRY):]
    return EXAMPLES + [("entry", entry.rstrip("\n"), "the guide's complete entry (see the instructions)")]


def assemble(text: str, written: dict[str, str]) -> str:
    out = cut(text)
    for key, passage, _ in passages(out):
        out = out.replace(passage, written[key].strip(), 1)
    return out if out.endswith("\n") else out + "\n"


def recover(text: str, copy: str) -> dict[str, str]:
    """The replacements in copy, found by walking the cut original's text between the passages in order; raises
    ValueError when any of that text differs, so a copy that passes differs from the original only in the passages
    (and the cut header and pointers)."""
    base = cut(text)
    spans = sorted((base.index(p), p, k) for k, p, _ in passages(base))
    fixed, at = [], 0
    for start, passage, _ in spans:
        fixed.append(base[at:start])
        at = start + len(passage)
    fixed.append(base[at:].rstrip("\n"))
    if not copy.startswith(fixed[0]):
        raise ValueError("the copy's opening differs from the original's")
    out, pos = {}, len(fixed[0])
    for (_, _, key), after in zip(spans, fixed[1:]):
        end = copy.find(after, pos) if after else len(copy.rstrip("\n"))
        if end < 0:
            raise ValueError(f"the text after {key} differs from the original's")
        out[key], pos = copy[pos:end], end + len(after)
    if copy[pos:].strip():
        raise ValueError("the copy has text after the complete entry")
    return out


def problems(copy: str, written: dict[str, str], keys: list[str]) -> list[str]:
    """What code can check of a copy: every passage replaced, no word of the original apps or of the experiment."""
    found = [f"no replacement for {k}" for k in keys if not written.get(k, "").strip()]
    found += [f"the copy still says {w!r}" for w in FORBIDDEN if w in copy]
    found += [f"the copy still says {w!r}" for w in ("../", "@user", "REQUIREMENTS") if w in copy]
    return found


def log_call(step: str, meta: dict) -> None:
    with open(OUT / "calls.jsonl", "a") as f:
        f.write(json.dumps({"step": step, "meta": meta}, ensure_ascii=False) + "\n")


def schema() -> None:
    out = OUT / "state_schema.md"
    if out.exists():
        print(f"{out.relative_to(HERE)} exists; not written again")
        return
    text = original()
    listed = passages(cut(text))
    shown = "\n\n".join(f"[{k}] {role}\n{p}" for k, p, role in listed)
    prompt = SCHEMA_PROMPT.format(avoid="; ".join(AVOID), passages=shown, guide=cut(text))
    answer, meta = llm.claude(prompt, SCHEMA_SYSTEM, effort=EFFORT)
    OUT.mkdir(exist_ok=True)
    log_call("schema", meta)
    reply = llm.parse_json(answer)
    copy = assemble(text, reply["passages"])
    found = problems(copy, reply["passages"], [k for k, _, _ in listed])
    (OUT / "app.json").write_text(json.dumps(reply["app"], ensure_ascii=False, indent=1) + "\n")
    if found:
        (OUT / "state_schema.rejected.md").write_text(copy)
        raise SystemExit("the copy fails: " + "; ".join(found) + " (kept as guides/state_schema.rejected.md)")
    out.write_text(copy)
    print(f"{reply['app']['name']}: {reply['app']['about']}\ncopy {len(copy)} characters, original "
          f"{len(text)}, original without the header and pointers {len(cut(text))}")


def sections(text: str) -> list[tuple[str, int]]:
    """Each "## " section of a Markdown guide with its length in characters (headings inside code fences belong to
    the section around them); the text before the first section counts as the title."""
    out, fenced = [["(title)", 0]], False
    for line in text.splitlines(keepends=True):
        if line.startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        if line.startswith("## "):
            out.append([line[3:].strip(), 0])
        out[-1][1] += len(line)
    return [(name, n) for name, n in out]


def prose(text: str) -> int:
    """A guide's characters outside code blocks: its explanation, which the two guides match (code says the same
    thing in more characters than a schema entry)."""
    return sum(n for _, n in sections(text))


def code(text: str) -> int:
    """A guide's characters inside code blocks, fence lines left out."""
    return len("".join(line for line in text.splitlines(keepends=True) if not line.startswith("```"))) - prose(text)


def sections_text(text: str) -> str:
    return "; ".join(f"{name} {n}" for name, n in sections(text))


def paired(guide: str, copy: str) -> str:
    """The guide's sections with the length of the copy's section in the same place, when both have as many."""
    mine, theirs = sections(guide), sections(copy)
    if len(mine) != len(theirs):
        return sections_text(guide)
    return "; ".join(f"{name} {n} (its counterpart has {m})" for (name, n), (_, m) in zip(mine, theirs))


def app_text() -> str:
    app = json.loads((OUT / "app.json").read_text())
    return f"{app['name']}: {app['about']}\nTables:\n" + "\n".join(f"- {t}" for t in app["tables"])


def api() -> None:
    out = OUT / "api.md"
    if out.exists():
        print(f"{out.relative_to(HERE)} exists; not written again")
        return
    copy = (OUT / "state_schema.md").read_text()
    target, cap = prose(copy), CODE_CAP * code(copy)
    prompt = API_PROMPT.format(rules=API_RULES, shape=API_SHAPE, target=target, sections=sections_text(copy),
                               code_cap=cap, code=code(copy), app=app_text(), copy=copy)
    for attempt in range(1, ATTEMPTS + 1):
        guide, meta = llm.claude(prompt, API_SYSTEM, effort=EFFORT)
        log_call(f"api.{attempt}", meta)
        guide = guide.strip() + "\n"
        off = abs(prose(guide) - target) / target
        found = [f"the guide still says {w!r}" for w in FORBIDDEN if w in guide]
        if found:
            (OUT / "api.rejected.md").write_text(guide)
            raise SystemExit("; ".join(found) + " (kept as guides/api.rejected.md)")
        if off <= TOLERANCE and code(guide) <= cap:
            out.write_text(guide)
            print(f"api.md {prose(guide)} characters outside code blocks, the copy {target} ({off:.1%} apart), code "
                  f"{code(guide)} of at most {cap} (attempt {attempt})")
            return
        (OUT / f"api.off{attempt}.md").write_text(guide)
        print(f"attempt {attempt}: {prose(guide)} characters outside code blocks ({sections_text(guide)}), code "
              f"{code(guide)}")
        prompt += (f"\nYour last guide had {prose(guide)} characters outside code blocks, in these sections: "
                   f"{paired(guide, copy)}, and {code(guide)} in code blocks. Write it again with {target} characters "
                   f"outside code blocks within 5%, each section about as long as its counterpart in the second "
                   f"guide, and at most {cap} in code blocks, keeping every section.\n")
    raise SystemExit(f"api.md has {prose(guide)} characters outside code blocks against {target} and {code(guide)} in "
                     f"code blocks against at most {cap}, after {ATTEMPTS} attempts")


def check() -> None:
    out = OUT / "check.json"
    if out.exists():
        print(f"{out.relative_to(HERE)} exists; not checked again")
        return
    text, copy, guide = original(), (OUT / "state_schema.md").read_text(), (OUT / "api.md").read_text()
    written = recover(text, copy)
    shown = "\n\n".join(f"[{k}] original:\n{p}\n[{k}] replacement:\n{written[k]}" for k, p, _ in passages(cut(text)))
    features = json.loads((APP_FEATURES).read_text())["features"]
    stories = "\n".join(f"- {f['plain']}" for f in features)
    prompt = CHECK_PROMPT.format(avoid="; ".join(AVOID), rules=API_RULES, passages=shown, copy=copy, api=guide,
                                 stories=stories)
    answer, meta = llm.claude(prompt, CHECK_SYSTEM, effort=CHECK_EFFORT)
    log_call("check", meta)
    items = llm.parse_json(answer)["items"]
    out.write_text(json.dumps({"items": items, "stories_from": str(APP_FEATURES.relative_to(HERE))},
                              ensure_ascii=False, indent=1) + "\n")
    for i in items:
        print(f"{i['n']} {'ok ' if i['ok'] else 'NOT'} {i['reason']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("step", choices=["schema", "api", "check"])
    args = parser.parse_args()
    {"schema": schema, "api": api, "check": check}[args.step]()


if __name__ == "__main__":
    main()
