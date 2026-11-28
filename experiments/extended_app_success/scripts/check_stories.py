"""Step 3 of README.md §앱을 만드는 순서 (how), and the rounds of steps 2-3: the story check of a version, the fixes the
judgments settle, and the developer agent's fixes of the rest.

    python3 -I scripts/check_stories.py run <app>                  # develop, then the rounds (extend.py), every step left
    python3 -I scripts/check_stories.py judge <app> --round R      # the story check of the extended version as it is now
    python3 -I scripts/check_stories.py judge-dir <app> <version dir> [--only N ...] [--out DIR]
                                                                   # the story check of any version folder (a test)

The story check (story 확인, story 확인 검사) is ../story_support/scripts/api_support.py with --way exoapp-first,
imported and run as it is: the same instruction, the same per-chunk judge, the check by a call that did not judge,
the one judgment again with the check's reason, and "supported" only when the last judgment says so and its check
passes. Only where it reads the version from differs: api_support reads the first measured release's state schema
from git (exoapp_docs, through last_commit and show), and here those two read the version folder's
state_schema/<stem>.md instead, so the documents the judge sees are built by api_support's own exoapp_docs, byte for
byte as for the first release. The S stories and the X stories are judged apart, as api_support does (--cls), from
this experiment's stories (../apps/<app>/stories.jsonl, which are ../story_support/'s stories that api_support takes:
the S stories with a marked column and every X story). The judge sees the state schema, whose App code section lists
the minimal library's functions as the developer described them, and not the library's code: the agent that runs the
requests gets those functions with the same descriptions (README.md §agent 실행), and api_support's exoapp-first
judgment gave no more (../notes/track_b2.md). Answers are cached in the version's check/cache/ (by the sha256 of the
system prompt, prompt and effort), and every call's meta goes to check/calls.jsonl.

A round (README.md 3단계), after extend.py generate:
  fixes the judgments settle: the examples the example judge found wrong for their sentence are written again and
    judged again, once (build.py's regenerate, for every wrong item); the tries that differ were already chosen with
    the stories as what decides (extend.generator_pass);
  the story check;
  the rest goes to the developer agent in a new session, its card first (FOLLOW_UP): the stories judged not doable,
    with what the judge found missing, and the compiler's findings whose fix is a design choice (build.py's
    generator_found: examples still judged wrong, tries no call chose, confirmed examples that fail, writes that break
    a rule, two changes writing one column, items with no valid SQL), in review/ of its folder; then ./check, sync.
ROUNDS such rounds, then extend.py's last generate (which freezes) and a last story check, whose failures are recorded
in rounds/<last>/ and left as they are (README.md 3단계: the version is used anyway).

With extend.COMPILE_ONLY (the default, @user 2026-11-17) there are no rounds: develop, the compile (extend.py generate
round 1, compile only), the developer's fix of the sentences the layer needs that have no valid SQL when there are any
(unblock.py, round 2), and the compile of what it changed with the freeze and the database (round 2's last generate).
Standard library and this repository's modules only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SE = HERE.parent
EXP = SE.parent
sys.path.insert(0, str(HERE))
import extend  # noqa: E402

SUPPORT = EXP / "story_support" / "scripts"
ROUNDS = 1  # README.md 3단계: 고치기는 한 번
STORY_CHECK = False  # README.md 3단계: no call judges whether the version can do each story (@user 2026-11-16);
# judge() and judge-dir stay for re-reading Tasks.org's round 1, which ran it before the decision (results.md)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _sharing_modules():
    """../story_support/scripts/stories.py under the name api_support imports it by (this folder has a stories.py
    of its own), then api_support.py and matrix.py."""
    saved = {n: sys.modules.pop(n, None) for n in ("stories", "matrix")}
    sys.path.insert(0, str(SUPPORT))
    try:
        st = _load("stories", SUPPORT / "stories.py")
        mx = _load("matrix", SUPPORT / "matrix.py")
        aps = _load("api_support", SUPPORT / "api_support.py")
    finally:
        sys.path.remove(str(SUPPORT))
        for n, m in saved.items():
            if m is not None:
                sys.modules[n] = m
    return st, aps, mx


st, aps, mx = _sharing_modules()

FOLLOW_UP = """A reviewer read your app (the state schema and the app code it names) and found what is listed in review/, which the stories alone do not settle how to fix:
{found}

Fix each in your files as guide.md says, write in changes.md what you changed and why, and run ./check again until it passes.
"""
FOUND = {
    "stories.md": "stories the reviewer judged the app cannot do, each with what it found missing",
    "examples.md": "example writes of a rule or a change that a reader judged wrong for its sentence, after they were "
                   "written again",
    "choices.md": "sentences whose SQL was written three times with different behaviour, which the stories did not "
                  "decide",
    "alerts.md": "alerts from running the app's tables on its examples and on random writes",
}


# ── the story check ────────────────────────────────────────────────────────────────────────────────────────────────
def schema_of(version_dir: Path) -> Path:
    """The version's state schema: the one .md in state_schema/ that is not a list, questions or answers file."""
    found = [p for p in sorted((version_dir / "state_schema").glob("*.md"))
             if not re.search(r"\.(list|questions|answers|sql_replies)\.md$", p.name)]
    if len(found) != 1:
        raise SystemExit(f"{version_dir}/state_schema: {len(found)} state schemas ({[p.name for p in found]})")
    return found[0]


def our_stories(app: str, only: list[int] | None = None) -> list[dict]:
    rows = extend.stories(app)
    return [r for r in rows if not only or r["n"] in set(only)]


def judge_dir(app: str, version_dir: Path, out: Path, only: list[int] | None = None) -> dict[int, dict]:
    """api_support's exoapp-first judgment of the version in version_dir, for this experiment's stories (or the ones
    numbered in only): {n: its verdict}. Writes out/support.json and out/support_x.json (api_support's own output
    for each class) and out/support.by_n.json."""
    schema_text = schema_of(version_dir).read_text()
    stories = our_stories(app, only)
    out.mkdir(parents=True, exist_ok=True)
    cache = version_dir / "check"
    rows_path = out / "stories.input.jsonl"  # api_support's rows, in ../story_support/'s form
    st.write_jsonl(rows_path, [{"sid": s["sid"], "fid": s["fid"], "release": s["release"], "class": s["class"],
                                "story": s["story"]} for s in stories])
    real_here, real_set_app = st.HERE, st.set_app
    real_last, real_show = aps.last_commit, aps.show
    tmp = Path(tempfile.mkdtemp(prefix="check_stories_"))
    (tmp / "apps" / app).mkdir(parents=True)

    def set_app(a: str) -> None:  # api_support's outputs and cache here; ../story_support/'s matrix and features read
        st.HERE = real_here
        real_set_app(a)
        st.HERE = tmp
        st.STORIES, st.CACHE, st.CALLS = rows_path, cache / "cache", cache / "calls.jsonl"

    digest = hashlib.sha256(schema_text.encode()).hexdigest()
    st.HERE, st.set_app = tmp, set_app
    aps.last_commit = lambda path: f"file:sha256:{digest}"
    aps.show = lambda commit, path: schema_text
    try:
        for cls, name in (("S", "start_support.json"), ("X", "start_support_x.json")):
            aps.run(app, "exoapp-first", cls)
            shutil.move(str(tmp / "apps" / app / name), out / ("support.json" if cls == "S" else "support_x.json"))
    finally:
        st.HERE, st.set_app, aps.last_commit, aps.show = real_here, real_set_app, real_last, real_show
        shutil.rmtree(tmp, ignore_errors=True)
    by_sid = {s["sid"]: s for s in stories}
    verdicts: dict[int, dict] = {}
    for name in ("support.json", "support_x.json"):
        res = json.loads((out / name).read_text())
        for tag, sup in res["support"].items():
            for sid, x in sup.items():
                verdicts[by_sid[sid]["n"]] = {"sid": sid, "class": by_sid[sid]["class"], **x}
    (out / "support.by_n.json").write_text(json.dumps({"schema_sha256": digest, "stories": len(stories),
                                                       "supported": sum(x["supported"] for x in verdicts.values()),
                                                       "verdicts": {str(k): verdicts[k] for k in sorted(verdicts)}},
                                                      ensure_ascii=False, indent=1) + "\n")
    return verdicts


def judge(v: extend.Version, rnd: int) -> dict[int, dict]:
    return judge_dir(v.app, v.dir, v.dir / "rounds" / str(rnd) / "check")


# ── what the judgments settle ──────────────────────────────────────────────────────────────────────────────────────
def wrong_items(v: extend.Version) -> list[str]:
    from exoapp import examples  # noqa: PLC0415
    from exoapp.schema import load as load_schema  # noqa: PLC0415
    rows = examples.load(v.beside(".examples.jsonl"))
    return sorted({e["item"] for e in examples.current(load_schema(v.schema), rows) if e.get("check") == "wrong"})


def settled(v: extend.Version, rnd: int) -> dict[str, Any]:
    """The examples judged wrong are written again and judged again, once, and the test runs again on them."""
    from exoapp import examples  # noqa: PLC0415
    from exoapp.schema import load as load_schema  # noqa: PLC0415
    items = wrong_items(v)
    if not items:
        return {"examples_again": []}
    path = v.beside(".examples.jsonl")
    rows = examples.load(path)
    current = {id(e) for e in examples.current(load_schema(v.schema), rows)}
    dropped = [e for e in rows if id(e) in current and e["item"] in set(items)]
    target = v.dir / "rounds" / str(rnd)
    target.mkdir(parents=True, exist_ok=True)
    with (target / "examples.dropped.jsonl").open("a", encoding="utf-8") as f:
        f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in dropped)
    examples.save(path, [e for e in rows if not (id(e) in current and e["item"] in set(items))])
    extend.build.run(extend.GENERATOR + ["examples", v.schema, "--zone", v.zone, "--effort", "high", "--only", *items])
    judged = extend.as_json(extend.build.run(extend.CHECKS + ["examples", v.schema, "--zone", v.zone]))
    tested = extend.test(v)
    return {"examples_again": items, "judged": judged, "test": tested, "still_wrong": wrong_items(v)}


# ── what goes to the developer ─────────────────────────────────────────────────────────────────────────────────────
def numbered(text: str, by_sid: dict[str, int]) -> str:
    """A judge's text with each story id it names turned into the number the developer knows the story by."""
    for sid, n in sorted(by_sid.items(), key=lambda kv: -len(kv[0])):
        text = text.replace(f"Story {sid}", f"Story {n}").replace(f"story {sid}", f"story {n}")
        text = text.replace(sid, f"Story {n}")
    return text


def story_findings(app: str, verdicts: dict[int, dict]) -> list[str]:
    stories = {s["n"]: s for s in extend.stories(app)}
    by_sid = {s["sid"]: s["n"] for s in stories.values()}
    out = []
    for n in sorted(verdicts):
        x = verdicts[n]
        if x["supported"]:
            continue
        why = x.get("missing") or ""
        if x.get("judged_supported") and not x.get("passed"):
            why = f"a check of the judgment found: {x.get('check', '')}"
        out.append(f"## Story {n}\n\n{stories[n]['story']}\n\nWhat the reviewer found missing: {numbered(why, by_sid)}")
    return out


def findings(v: extend.Version, verdicts: dict[int, dict]) -> dict[str, list[str]]:
    found = {"stories.md": story_findings(v.app, verdicts)}
    found.update(extend.build.generator_found(v.build))
    return found


def fix(v: extend.Version, rnd: int, verdicts: dict[int, dict]) -> dict[str, int]:
    """The developer agent's session on what the round left (FOLLOW_UP), its card first; review/ is kept in
    rounds/<r>/review/."""
    review = v.work / "review"
    shutil.rmtree(review, ignore_errors=True)
    review.mkdir(parents=True)
    found = findings(v, verdicts)
    listed = []
    for fname, items in found.items():
        if items:
            (review / fname).write_text("\n\n".join(items) + "\n")
            listed.append(f"- review/{fname}: {len(items)} {FOUND[fname]}")
    counts = {f: len(items) for f, items in found.items()}
    if listed:
        card = extend.brief.developer()
        text = f"You are {card['name']}. {card['card']}\n\n" + FOLLOW_UP.format(found="\n".join(listed))
        extend.session(v, text, "fix", rnd)
        extend.until_checked(v, rnd, "fix")
        extend.sync(v)
    target = v.dir / "rounds" / str(rnd) / "review"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(review, target)
    return counts


# ── the order ──────────────────────────────────────────────────────────────────────────────────────────────────────
def round_(v: extend.Version, rnd: int) -> bool:
    """One round: generate, the fixes the judgments settle, the story check, the developer's fixes. False when the
    round found nothing for the developer."""
    if v.done("round", rnd):
        return bool(next(s for s in v.record()["steps"] if s["step"] == "round" and s["round"] == rnd)["found"])
    extend.generate(v, rnd)
    what: dict[str, Any] = {"settled": settled(v, rnd)}
    verdicts = judge(v, rnd) if STORY_CHECK else {}
    what["supported"] = sum(x["supported"] for x in verdicts.values())
    what["stories"] = len(verdicts)
    counts = fix(v, rnd, verdicts)
    what["found"] = sum(counts.values())
    what["counts"] = counts
    v.mark("round", rnd, **what)
    return bool(what["found"])


def last(v: extend.Version) -> None:
    rnd = ROUNDS + 1
    if v.done("last", rnd):
        return
    extend.generate(v, rnd, final=True)
    verdicts = judge(v, rnd) if STORY_CHECK else {}
    left = findings(v, verdicts)
    target = v.dir / "rounds" / str(rnd) / "left"
    target.mkdir(parents=True, exist_ok=True)
    for fname, items in left.items():
        if items:
            (target / fname).write_text("\n\n".join(items) + "\n")
    v.mark("last", rnd, supported=sum(x["supported"] for x in verdicts.values()), stories=len(verdicts),
           left={f: len(items) for f, items in left.items()})


def run_all(v: extend.Version) -> None:
    extend.develop(v)
    if extend.COMPILE_ONLY:  # develop -> compile -> unblock if needed -> freeze -> build (@user 2026-11-17)
        import unblock  # noqa: PLC0415  (it imports this module)
        extend.generate(v, 1)
        unblock.unblock(v, unblock.DEFAULT_ROUND)
        return
    for rnd in range(1, ROUNDS + 1):
        if not round_(v, rnd):
            break
    last(v)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("run", "judge", "judge-dir"))
    ap.add_argument("app")
    ap.add_argument("dir", nargs="?")
    ap.add_argument("--round", type=int, default=1)
    ap.add_argument("--only", type=int, nargs="*")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.step == "judge-dir":
        d = Path(a.dir).resolve()
        verdicts = judge_dir(a.app, d, Path(a.out).resolve() if a.out else d / "check" / "out", a.only)
        for n, x in sorted(verdicts.items()):
            print(n, x["sid"], x["class"], "supported" if x["supported"] else "not", (x.get("missing") or "")[:120])
        return
    v = extend.Version(a.app)
    if a.step == "run":
        run_all(v)
    else:
        verdicts = judge(v, a.round)
        print(f"{sum(x['supported'] for x in verdicts.values())}/{len(verdicts)} supported")


if __name__ == "__main__":
    main()
