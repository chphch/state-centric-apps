"""Step 2 of README.md §앱을 만드는 순서 (how): the developer agent extends the first version so that every story can
be done, and ExoApp's compiler builds the extended version. Step 3's checks and fixes are check_stories.py, which
calls the functions here for its rounds.

    python3 -I scripts/extend.py brief <app>        # the work folder and the instruction (printed); no session
    python3 -I scripts/extend.py develop <app>      # the developer agent's session (and its ./check sessions)
    python3 -I scripts/extend.py generate <app> --round R [--final]
    python3 -I scripts/extend.py status <app>
    python3 -I scripts/extend.py plan <app> --round R              # which parts of the generate pass a resume would run
    python3 -I scripts/extend.py mark-parts <app> --round R <part>...   # record parts the files hold, as a pass that
                                                                   # ran before the parts were recorded left them

Where things are. The developer agent works in a copy outside this repository, WORK/<app>/: developer.md (hypothesis
3's one developer card, ../h3/developers/personas.jsonl), stories.md (every story of ../apps/<app>/stories.jsonl,
numbered as there, the text only: no story id, release, feature or class), guide.md (../guides/state_schema.md,
guide.py), the first version as it was frozen (state_schema/state_schema.md, renamed from the first version's
<tag>.md so that ./check finds it, and library/, the minimal library its App code names as ../library/<file>), and
./check, hypothesis 3's shape check (../h3/scripts/devcheck.py exoapp) run on state_schema/. The agent writes
there, and adds changes.md (what of the first version it removed or changed, and why). The extended version is
apps/<app>/extended/: the same files after every session (sync), what the compiler makes beside the schema
(state_schema/state_schema.compiled.json, .examples.jsonl, .test.json, ...), extend.json (every step done),
sessions.jsonl and sessions/ (every claude -p session and its transcript) and rounds/<r>/ (check_stories.py).

The instruction is hypothesis 3's (../h3/scripts/brief.py INSTRUCTION) with the situation changed: an app that
exists, to be extended so that every story can be done, with a change log; the persona, the one ./check command and
the sentence that keeps the answer to any one request out are hypothesis 3's, word for word (KEPT, asserted).
The session is ../h3/scripts/build.py's session(): claude -p on claude-opus-5-5 with the file tools and ./check as
its only command, in the copy (--restricted, --safe-mode, --permission-prompts none), at DEV_EFFORT.

COMPILE_ONLY (the default, @user 2026-11-17): the extended version is built by compilation only. A generate pass is
the compile of each unit, one try (TRIES), with the dry-run and format checks the compiler itself does while
compiling; no example is written or judged, no test runs, no call chooses among tries. The last pass then gives each
entry its first valid try, freezes with what the compiled artifact holds (freeze_report: no examples and no basis
judgments, so the freeze checks that the artifact builds, that what the layer needs has SQL, and that no
[unverified] mark is left; every rule and change, having no confirmed example, is frozen as it is through
build.freeze_rest, recorded with FROZEN_COMPILED) and builds the database. A sentence the layer needs that is left
with no valid SQL stops the build; unblock.py sends those to the developer agent and compiles again. Only the
compiled artifact is carried from the first version (seed). ../notes/track_h.md has the decision and why.

With COMPILE_ONLY False, the compiler's passes are build.py's generate (compile three tries a unit, examples, examples judged by a call that did
not write them, test, the diverging tries chosen with stories.md as what decides, test again), and in the last
round build.py's finishing (examples again for items with no confirmed example, first valid try, freeze, what freezing
still blocks frozen as it is), then the build of the database as first.py's final does. Two things differ, both
recorded in ../notes/track_b2.md: the first version's compiled artifact, examples and basis judgments are carried into
the extended version (seed), so a sentence the developer did not change keeps the SQL and examples it was frozen with
(the compiler writes again whatever sentence changed, compiling.compile_items) and a lint dry run against the new
tables first drops a carried try that no longer runs; and the test runs on casablanca by first.py's test().
Standard library and this repository's modules only.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

HERE = Path(__file__).resolve().parent  # experiments/extended_app_success/scripts
SE = HERE.parent
EXP = SE.parent
DATAACT = EXP.parent
sys.path[:0] = [p for p in (str(SE / "h3" / "scripts"), str(EXP / "shared"), str(EXP / "shared" / "eval"),
                            str(HERE)) if p not in sys.path]
import build  # noqa: E402  (hypothesis 3's session, generator passes and finishing: ../h3/scripts/build.py)
import brief  # noqa: E402
import devcheck  # noqa: E402


def _import_first():
    """first.py (the first version's apps, its test on casablanca). Two folders have a module named common: build.py's
    events.py loads ../shared/requests/scripts/common.py, and first.py's exoapp_port.py needs
    ../port/common.py; each is given its own while it loads."""
    theirs = sys.modules.pop("common", None)
    sys.path.insert(0, str(SE / "port"))
    try:
        import first as module  # noqa: PLC0415
    finally:
        sys.path.remove(str(SE / "port"))
        sys.modules["common_port"] = sys.modules.pop("common", None)
        if theirs is not None:
            sys.modules["common"] = theirs
    return module


first = _import_first()

MODEL = build.MODEL
DEV_EFFORT = "high"  # README.md §모델 호출: 개발자 agent, claude-opus-5-5 · high
CHECK_FIXES = build.CHECK_FIXES
WORK = Path.home() / "work" / "exoapp-extended-app-success"
GUIDE = SE / "guides" / "state_schema.md"
STEM = "state_schema"
COMPILE_ONLY = True  # README.md 2-3단계 (@user 2026-11-17): compile, freeze and build only; no example writes or
# judgments, no compiler test, no choose, no test again, no fix round. Tasks.org's rounds 1-3 ran with False, before
# the decision (../notes/track_h.md)
TRIES = 1 if COMPILE_ONLY else 3  # with no test to compare tries, one try a unit
PASS_PARTS = ("lint", "compile") if COMPILE_ONLY else ("lint", "compile", "examples", "judged", "test", "chosen",
                                                         "test_again")
BRIEF_FILES = ("developer.md", "stories.md", "guide.md", "check")
CARRIED = (".compiled.json",) if COMPILE_ONLY else (".compiled.json", ".examples.jsonl", ".basis.jsonl")  # seed()
FIRST_TRY = "no call chose among the tries after the rounds: the first try the compiler found valid (extend.py)"
AFTER_ROUNDS = ("extend.py, after the rounds (README.md 3단계: at most two): frozen as it is, with what freezing "
                "found")
FIRST_TRY_COMPILED = ("compile only (@user 2026-11-17): no test compared tries; the first try the compiler found valid "
                      "(extend.py)")
FROZEN_COMPILED = ("extend.py, compile only (@user 2026-11-17): frozen as it is; no example, test or basis judgment "
                   "checked it, only the compiler's own checks while compiling and the freeze's build")
GENERATOR = build.GENERATOR
CHECKS = build.CHECKS

# Hypothesis 3's sentences that the extension keeps word for word (README.md §개발자 agent: 그대로 두는 것).
KEPT = ("You are {name}. {card}",
        "Write what the app is and what it keeps, not the answer to any one request.",
        "Run ./check and fix what it reports until it passes.",
        "No one can answer questions while you build.")
INSTRUCTION = """You are {name}. {card}

You have been asked to extend an app that already exists, {app}, {about}, so that it can do every one of its users' stories.

Everything you have is in this folder. stories.md holds the user stories the app's users wrote, and guide.md says how to build the app. The app as it stands is state_schema/state_schema.md and the app code files it names, in library/. The app's users have an assistant that works inside the app for them, through what you build.

Extend the app:
1. Change the app so that it can do every story in stories.md, as guide.md says: add or change tables, columns, changes, rules, settings and app code in state_schema/state_schema.md and the app code files it names. Where a story needs work that the app's state cannot express (an outside service, a model's output, logic beyond simple arithmetic), write a function in the app code that does it, and say in its App code line that the assistant calls it. Write what the app is and what it keeps, not the answer to any one request.
2. Write changes.md: each thing of the app as it stood that you removed or changed, what you did and why.
3. Run ./check and fix what it reports until it passes.

No one can answer questions while you build. Where a story leaves something open, decide as the stories suggest and write down the assumption in changes.md.
"""
for _s in KEPT:
    assert _s in brief.INSTRUCTION and _s in INSTRUCTION, _s


# ── the version and its record ─────────────────────────────────────────────────────────────────────────────────────
class Version:
    """The extended version of one app, and the first version it starts from."""

    def __init__(self, app: str):
        if app not in first.APPS:
            raise SystemExit(f"no app {app!r}; first.py knows {sorted(first.APPS)}")
        self.app, self.spec = app, first.APPS[app]
        self.first = first.Version(app)
        self.dir = SE / "apps" / app / "extended"
        self.build = self.dir / "state_schema"  # build.py's functions take the schema's folder (build/state_schema.md)
        self.schema = self.build / f"{STEM}.md"
        self.zone = self.spec["zone"]
        self.work = WORK / app
        self.stem = STEM

    def beside(self, suffix: str) -> Path:
        return self.build / f"{STEM}{suffix}"

    def record(self) -> dict:
        path = self.dir / "extend.json"
        return json.loads(path.read_text()) if path.exists() else {"app": self.app, "steps": [], "files": []}

    def save(self, rec: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "extend.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n")

    def done(self, step: str, rnd: int) -> bool:
        return any(s["step"] == step and s["round"] == rnd and s.get("ok") for s in self.record()["steps"])

    def mark(self, step: str, rnd: int, **what: Any) -> None:
        rec = self.record()
        rec["steps"].append({"step": step, "round": rnd, "when": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ok": True,
                             **what})
        self.save(rec)


def first_ready(v: Version) -> None:
    """The first version is done: first.py's final step ran, and its frozen artifact is there. The extension does
    not start before (README.md 1단계 output: 첫 버전)."""
    f = v.first
    if not f.done("final", 0):  # an untested first version has no compiled artifact (first.TEST_FIRST)
        raise SystemExit(f"the first version of {v.app} is not finished (first.py final has not run): "
                         f"{f.record_path}")


# ── the work folder ────────────────────────────────────────────────────────────────────────────────────────────────
def stories(app: str) -> list[dict]:
    return [json.loads(x) for x in (SE / "apps" / app / "stories.jsonl").read_text().splitlines() if x.strip()]


def stories_text(app: str) -> str:
    parts = ["# User stories", ""]
    for s in stories(app):
        parts += [f"## Story {s['n']}", "", s["story"], ""]
    return "\n".join(parts).rstrip() + "\n"


def instruction(v: Version) -> str:
    card = brief.developer()
    return INSTRUCTION.format(name=card["name"], card=card["card"], app=v.spec["name"], about=v.spec["about"])


def lay_out(v: Version, first_dir: Path, first_schema: Path) -> str:
    """The work folder from a first version (its schema file and its library/), and the instruction; returns it."""
    w = v.work
    if (w / "stories.md").exists():
        return (w.with_name(w.name + ".instruction.txt")).read_text()
    (w / "state_schema").mkdir(parents=True, exist_ok=True)
    card = brief.developer()
    (w / "developer.md").write_text(f"# {card['name']}\n\n{card['card']}\n")
    (w / "stories.md").write_text(stories_text(v.app))
    (w / "guide.md").write_text(GUIDE.read_text())
    shutil.copyfile(first_schema, w / "state_schema" / f"{STEM}.md")
    shutil.copytree(first_dir / "library", w / "library", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    check = w / "check"
    check.write_text(f"#!/bin/sh\ncd \"$(dirname \"$0\")/state_schema\" && exec {sys.executable} -I "
                     f"{SE / 'h3' / 'scripts' / 'devcheck.py'} exoapp .\n")
    check.chmod(0o755)
    text = instruction(v)
    w.with_name(w.name + ".instruction.txt").write_text(text)
    return text


def layout(v: Version) -> str:
    first_ready(v)
    return lay_out(v, v.first.dir, v.first.schema)


def check_report(work: Path) -> tuple[bool, str]:
    problems = devcheck.check_exoapp(work / "state_schema")
    return not problems, "\n\n".join(problems)


def session(v: Version, text: str, step: str, rnd: int) -> dict:
    """build.py's session in the work folder, recorded in the extended version's sessions.jsonl."""
    return build.session(v.work, text, DEV_EFFORT, step, rnd, v.dir)


def until_checked(v: Version, rnd: int, step: str) -> None:
    """A new session of the developer (brief.check_again) while ./check fails after a session, at most CHECK_FIXES."""
    for _ in range(CHECK_FIXES):
        ok, report = check_report(v.work)
        if ok:
            return
        session(v, brief.check_again(report), f"{step}-check", rnd)
    ok, report = check_report(v.work)
    if not ok:
        raise SystemExit(f"./check still fails after {CHECK_FIXES} more sessions:\n{report[-2000:]}")


def app_files(work: Path) -> list[str]:
    """Every file the developer has in the copy: the schema, the library, changes.md and whatever else it wrote; not
    the brief, ./check or review/."""
    names = []
    for p in sorted(work.rglob("*")):
        rel = p.relative_to(work)
        if p.is_file() and rel.parts[0] not in (*BRIEF_FILES, "review") and not any(
                part.startswith(".") or part == "__pycache__" for part in rel.parts):
            names.append(rel.as_posix())
    return names


def sync(v: Version) -> list[str]:
    """The developer's files from the copy into the extended version; a file the copy no longer has goes too (the
    compiler's files beside the schema are not the developer's and stay)."""
    rec = v.record()
    names = app_files(v.work)
    for n in set(rec.get("files", [])) - set(names):
        (v.dir / n).unlink(missing_ok=True)
    for n in names:
        (v.dir / n).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(v.work / n, v.dir / n)
    rec["files"] = names
    v.save(rec)
    return names


def seed(v: Version) -> list[str]:
    """The first version's compiled artifact, examples and basis judgments, renamed for the extended schema, before
    its first compile: what the developer left unchanged keeps what it was frozen with."""
    carried = []
    for suffix in CARRIED:
        src, dst = v.first.beside(suffix), v.beside(suffix)
        if src.exists() and not dst.exists():
            shutil.copyfile(src, dst)
            carried.append(dst.name)
    return carried


# ── 2. develop ─────────────────────────────────────────────────────────────────────────────────────────────────────
def develop(v: Version) -> None:
    if v.done("develop", 0):
        return
    text = layout(v)
    session(v, text, "develop", 0)
    until_checked(v, 0, "develop")
    files = sync(v)
    v.mark("develop", 0, files=files)


# ── 2. the compiler ────────────────────────────────────────────────────────────────────────────────────────────────
def as_json(out: str) -> dict:
    return first.as_json(out)


def lint(v: Version) -> dict:
    """Each carried try dry-run against the extended tables (cli.py lint --write records the failing ones and unpicks
    them); an entry left with no try that runs has its SQL written again."""
    from exoapp import compiled  # noqa: PLC0415
    out = as_json(build.run(GENERATOR + ["lint", v.schema, "--write"]))
    art = compiled.load(v.beside(".compiled.json"))
    dead = [e["id"] for e in art["entries"] if e.get("tries") and e.get("sql") is None
            and all(t.get("problems") or t.get("sql") is None for t in e["tries"])]
    if dead:
        build.run(GENERATOR + ["compile", v.schema, "--tries", str(TRIES), "--effort", "high", "--only",
                               *sorted(set(dead)), "--force"])
    return {"failing": out.get("entries_with_failing_tries"), "written_again": sorted(set(dead))}


def test(v: Version, again: bool = False) -> dict:
    """first.py's test (casablanca) on the extended version; `again` is the test after choose (first.test)."""
    return first.test(SimpleNamespace(dir=v.dir, app=v.app, stem=STEM, zone=v.zone, beside=v.beside), again=again)


def sub(v: Version, name: str, rnd: int, do: Any, infer: Any = None) -> Any:
    """One part of a generate pass, recorded when done (step generate-<name>) as first.py's generate records its parts:
    a pass that stopped resumes at the part it was in. A part not recorded whose output the files already hold (`infer`
    says why, or None) is recorded as inferred and not run again."""
    done = [s for s in v.record()["steps"] if s["step"] == f"generate-{name}" and s["round"] == rnd and s.get("ok")]
    if done:
        return done[-1]["result"]
    why = infer(v) if infer is not None else None
    result = {"inferred": why, **picked_in_files(v)} if why and name == "chosen" else {"inferred": why} if why else do()
    v.mark(f"generate-{name}", rnd, result=result)
    return result


def inferred(v: Version, name: str) -> str | None:
    """Why a part's output is already in the files, or None. The compiler's own steps do nothing for an item whose
    output is there (compile: its three tries for its current text; examples: a current example for its sentence;
    judged: every current example checked), so these say exactly when running them would make no call. The test is
    done when its report is of this schema, has the artifact's items, and is not older than the schema, the examples
    and the artifact; a choose after it makes the artifact newer, and then the artifact holds a choice for an item the
    report found diverged, which only a choose after this test makes (the choose is done too)."""
    from exoapp import compiled, examples as ex  # noqa: PLC0415
    from exoapp.schema import load  # noqa: PLC0415
    schema = load(v.schema)
    if name == "compile":
        art = compiled.load(v.beside(".compiled.json"))
        entries = {(e["kind"], e["id"]): e for e in art["entries"]}
        for it in compiled.items(schema):
            e = entries.get((it.kind, it.id))
            if e is None or e.get("source_sha256") != it.source_sha256 or \
                    not set(range(1, TRIES + 1)) <= {t["n"] for t in e["tries"]}:
                return None
        return f"every item has its {TRIES} tries for its current text"
    rows = ex.load(v.beside(".examples.jsonl"))
    cur = ex.current(schema, rows)
    if name == "examples":
        return "every sentence has a current example" if {s.id for s in schema.statements()} <= {e["item"] for e in cur} \
            else None
    if name == "judged":
        return "every current example is checked" if all(e.get("check") in ex.CHECKS for e in cur) else None
    if name == "test":
        report = v.beside(".test.json")
        if not report.exists() or not v.beside(".test.time").exists():
            return None
        r = json.loads(report.read_text())
        art = compiled.load(v.beside(".compiled.json"))
        if r.get("schema_sha256") != schema.sha256 or r.get("baseline") is not None or \
                list(r["items"]) != [f"{e['kind']} {e['id']}" for e in art["entries"]]:
            return None
        newest = max(v.schema.stat().st_mtime, v.beside(".examples.jsonl").stat().st_mtime)
        if report.stat().st_mtime < newest:
            return None
        if report.stat().st_mtime >= v.beside(".compiled.json").stat().st_mtime:
            return "the report is of this schema and newer than its examples and artifact"
        return "the report is of this schema and newer than its examples; the artifact is newer, by a choose" \
            if _chosen_after(r, art) else None
    if name == "chosen":
        r = json.loads(v.beside(".test.json").read_text()) if v.beside(".test.json").exists() else None
        art = compiled.load(v.beside(".compiled.json"))
        if r is None or inferred(v, "test") is None:
            return None
        diverged = [k for k, i in r["items"].items() if i["status"] == "diverged"]
        if not diverged:
            return "the report found no diverged item"
        return "a diverged item of the report has its choice" if _chosen_after(r, art) else None
    return None


def picked_in_files(v: Version) -> dict:
    """What choose's own output says (`picked`), read from the files: the items the test found diverged that now have a
    choice."""
    from exoapp import compiled  # noqa: PLC0415
    r = json.loads(v.beside(".test.json").read_text())
    art = compiled.load(v.beside(".compiled.json"))
    div = {k for k, i in r["items"].items() if i["status"] == "diverged"}
    return {"picked": sorted(f"{e['kind']} {e['id']}" for e in art["entries"]
                             if f"{e['kind']} {e['id']}" in div and e.get("choice"))}


def _chosen_after(report: dict, art: dict) -> bool:
    """An entry the report found diverged now has a choice (only a choose after the test puts one there)."""
    div = {k for k, i in report["items"].items() if i["status"] == "diverged"}
    return any(f"{e['kind']} {e['id']}" in div and e.get("choice") for e in art["entries"])


def generator_pass(v: Version, rnd: int | None = None) -> dict:
    """build.py's generator_pass with first.py's test on casablanca: compile, examples, examples judged, test, the
    diverging tries chosen with the stories as what decides, test again. With `rnd`, each part is recorded and a
    stopped pass resumes at the part it was in (sub)."""
    s, z = v.schema, v.zone
    if rnd is None:
        rnd = -1
        sub_ = lambda name, do, infer=None: do()  # noqa: E731
    else:
        sub_ = lambda name, do, infer=None: sub(v, name, rnd, do, (lambda x: infer(x, name)) if infer else None)  # noqa: E731
    what: dict[str, Any] = {}
    what["compile"] = sub_("compile", lambda: first.brief(as_json(build.run(
        GENERATOR + ["compile", s, "--tries", str(TRIES), "--effort", "high", "--workers", "8"]))), inferred)
    if COMPILE_ONLY:  # no examples, no judging, no test, no choose (@user 2026-11-17)
        what["compile_only"] = True
        return what
    what["examples"] = sub_("examples", lambda: first.brief(as_json(build.run(
        GENERATOR + ["examples", s, "--zone", z, "--effort", "high", "--workers", "8"]))), inferred)
    what["judged"] = sub_("judged", lambda: as_json(build.run(CHECKS + ["examples", s, "--zone", z, "--workers", "8"])),
                          inferred)
    what["test"] = sub_("test", lambda: test(v), inferred)
    what["chosen"] = sub_("chosen", lambda: as_json(build.run(CHECKS + ["choose", s, "--basis-text",
                                                                        v.work / "stories.md"])), inferred)
    if what["chosen"].get("picked"):
        what["test_again"] = sub_("test_again", lambda: test(v, again=True))
    return what


def freeze_report(schema: Path, zone: str) -> dict:
    """The compiler's freeze with what the compiled artifact holds (compile only): no examples and no basis judgments
    are given (a path that does not exist, which examples.load and basis.load read as no rows; ../../shared/ is not
    changed). Freezing then blocks what the layer needs with no SQL, an [unverified] mark, an artifact that does not
    build, and every rule and change (none has a confirmed example); the caller freezes those with SQL as they are."""
    with tempfile.TemporaryDirectory(prefix="se_freeze_") as tmp:
        none = Path(tmp) / "none.jsonl"  # never written
        return as_json(build.run(GENERATOR + ["freeze", schema, "--zone", zone, "--examples", none, "--basis", none],
                                 check=False))


def blocked_reasons(blocked: dict[str, list[str]]) -> dict[str, int]:
    """How many entries each kind of blocker holds (the blockers themselves stay in each entry's frozen_with)."""
    out: dict[str, int] = {}
    for reasons in blocked.values():
        for r in {r.split(":")[0] for r in reasons}:
            out[r] = out.get(r, 0) + 1
    return out


def build_db(v: Version) -> dict:
    db = v.beside(".db")
    db.unlink(missing_ok=True)
    built = build.run(GENERATOR + ["build", v.schema, v.beside(".compiled.json"), "--out", db, "--zone", v.zone],
                      check=False)
    return {"ok": db.exists(), "report": first.brief(as_json(built)) if db.exists() else built[-2000:]}


def finish_compiled(v: Version) -> dict:
    """Compile only: each entry left unpicked takes its first valid try, freeze with what the artifact holds, what
    freezing blocks frozen as it is (build.freeze_rest, which stops on an entry the layer needs with no SQL: unblock.py),
    then the database."""
    from exoapp import compiled  # noqa: PLC0415
    build.FIRST_TRY, build.AFTER_ROUNDS = FIRST_TRY_COMPILED, FROZEN_COMPILED  # the record says this script did it
    what: dict[str, Any] = {"compile_only": True, "first_tries": build.first_tries(v.build)}
    report = freeze_report(v.schema, v.zone)
    blocked = report.get("blocked") or {}
    what["freeze"] = {"frozen": report.get("frozen"), "blocked": len(blocked), "reasons": blocked_reasons(blocked)}
    if blocked:
        what["frozen_as_is"] = build.freeze_rest(v.build, blocked)
    art = compiled.load(v.beside(".compiled.json"))
    what["entries"] = {"all": len(art["entries"]), "frozen": sum(bool(e.get("frozen")) for e in art["entries"]),
                       "frozen_as_is": len(what.get("frozen_as_is", [])),
                       "unfrozen_no_sql": sum(not e.get("frozen") and e.get("sql") is None for e in art["entries"])}
    what["build"] = build_db(v)
    return what


def finish(v: Version) -> dict:
    """build.py's finishing after the rounds, then the database built as first.py's final builds it."""
    if COMPILE_ONLY:
        return finish_compiled(v)
    from exoapp import examples  # noqa: PLC0415
    build.FIRST_TRY, build.AFTER_ROUNDS = FIRST_TRY, AFTER_ROUNDS  # the record says this script did it
    what: dict[str, Any] = {}
    again = build.without_confirmed(v.build)
    if again:
        what["examples_again"] = again
        path = v.beside(".examples.jsonl")
        examples.save(path, [e for e in examples.load(path) if e["item"] not in set(again)])
        build.run(GENERATOR + ["examples", v.schema, "--zone", v.zone, "--effort", "high", "--only", *again])
        what["judged_again"] = as_json(build.run(CHECKS + ["examples", v.schema, "--zone", v.zone]))
    what["first_tries"] = build.first_tries(v.build)
    report = as_json(build.run(GENERATOR + ["freeze", v.schema, "--zone", v.zone], check=False))
    what["freeze"] = {"frozen": report.get("frozen"), "blocked": report.get("blocked")}
    if report.get("blocked"):
        what["frozen_after_rounds"] = build.freeze_rest(v.build, report["blocked"])
    what["build"] = build_db(v)
    return what


def generate(v: Version, rnd: int, final: bool = False) -> None:
    step = "final" if final else "generate"
    if v.done(step, rnd):
        return
    what: dict[str, Any] = {"seeded": sub(v, "seed", rnd, lambda: seed(v))} if rnd == 1 else {}
    if what.get("seeded") or rnd > 1:
        what["lint"] = sub(v, "lint", rnd, lambda: lint(v))
    what["pass"] = generator_pass(v, rnd)
    if final:
        what["finish"] = sub(v, "finish", rnd, lambda: finish(v))
    v.mark(step, rnd, compile_only=COMPILE_ONLY, **what)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("brief", "develop", "generate", "status", "plan", "mark-parts"))
    ap.add_argument("app")
    ap.add_argument("parts", nargs="*")
    ap.add_argument("--round", type=int, default=1)
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args()
    v = Version(a.app)
    if a.step == "brief":
        print(layout(v))
    elif a.step == "develop":
        develop(v)
    elif a.step == "generate":
        generate(v, a.round, a.final)
    elif a.step == "plan":
        for name in PASS_PARTS:
            rec = [x for x in v.record()["steps"] if x["step"] == f"generate-{name}" and x["round"] == a.round]
            print(f"{name:11} " + ("recorded" if rec else (f"inferred: {why}" if (why := inferred(v, name)) else
                                                            "runs")))
    elif a.step == "mark-parts":
        for name in a.parts:
            why = inferred(v, name) or ("asserted by hand: its output is in the files, as the log of the pass that ran "
                                        "before the parts were recorded shows" if name in ("lint", "seed") else None)
            if why is None:
                raise SystemExit(f"{name}: the files do not hold its output (extend.py plan shows what they hold)")
            v.mark(f"generate-{name}", a.round, result={"inferred": why})
            print(f"recorded generate-{name} round {a.round}: {why}")
    else:
        for s in v.record()["steps"]:
            print(s["when"], s["step"], s["round"])


if __name__ == "__main__":
    main()
