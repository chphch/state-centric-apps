"""The state schema 작성 안내문 the developer agent gets (../README.md §개발자 agent): the current state schema guide
(../../shared/state_schema/v1.md) with its rules as they are and its example passages replaced by hypothesis 3's
made-up app, made by hypothesis 3's procedure and checked by its check (../h3/scripts/guides.py).

    python3 -I guide.py schema          # guides/state_schema.md from the current guide and hypothesis 3's passages
    python3 -I guide.py check <app>     # a call that wrote none of it checks the copy (guides/check.<app>.json)

How the copy is made. guides.py's schema step has one call invent an app and write a replacement for each example
passage of the guide; the copy is then the guide with those passages replaced and the experiment's header and
pointers cut, the rest byte for byte. This experiment keeps hypothesis 3's app, Kilnbook (README.md: "예시만 가설 3 이
만든 가상의 앱의 것으로 바꾼다"), so its replacements are read back out of hypothesis 3's copy (guides.recover against
the guide as it stood when that copy was made, HYP3_COMMIT) instead of being written again. That is only sound if
the guide has not changed any passage since: the code asserts that every passage of the current guide is the one
hypothesis 3 replaced, so a later change to a passage stops here instead of leaving an example from the old rules.
The guide has changed since in two places (git diff HYP3_COMMIT -- shared/state_schema/README.md): the pointer cut
from the paragraph on what the agent reads names a renamed section (REMOVED below), and the Keys line says that no
default is a bare none; neither is a passage, so both reach the copy as the current guide has them.

The check is guides.py's CHECK_PROMPT with the parts on guide B (the API guide, which this experiment does not use)
left out, and one item added for the one thing new here: hypothesis 3's passages sit in a guide whose rules changed
after they were written (CHECK_ITEMS). The jobs to avoid are guides.AVOID and the jobs of the apps the stories may come
from (../../story_support/inputs/apps.json); the stories are the app's (../apps/<app>/stories.jsonl).
Writes guides/: state_schema.md, app.json (hypothesis 3's made-up app), source.json (what the copy came from),
calls.jsonl (each call's meta), check.<app>.json. Standard library only.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # experiments/extended_app_success
EXP = HERE.parent
REPO = EXP.parent
OUT = HERE / "guides"
H3 = HERE / "h3"  # hypothesis 3's guides.py and the guide copy it made (h3/README.md)
HYP3_COPY = H3 / "guides" / "state_schema.md"
HYP3_APP = H3 / "guides" / "app.json"
HYP3_COMMIT = "b9540c42"  # the commit that wrote hypothesis 3's guides; the original guide as it stood then
ORIGINAL_REL = "experiments/shared/state_schema/README.md"  # its path at HYP3_COMMIT; the current copy is g.ORIGINAL

_spec = importlib.util.spec_from_file_location("h3_guides", H3 / "scripts" / "guides.py")
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)
llm = g.llm

# The pointer guides.REMOVED[1] cut names the section by its old name; the current guide names it 옮긴 버전이 지키는 것.
REMOVED_NOW = [g.REMOVED[0], " (예시를 빼는 까닭은 `../../conversion/README.md` §옮긴 버전이 지키는 것)", *g.REMOVED[2:]]

CHECK_EFFORT = "high"  # as guides.CHECK_EFFORT
CHECK_SYSTEM = "You check a guide that a study gives to a developer. Answer with JSON only."
CHECK_PROMPT = """A study gives a developer a guide that tells how to build an app by writing a state schema. The guide is a copy of an original guide in which only the passages that showed two real apps were replaced with passages from a made-up app. The developer will extend an app from user stories, listed at the end; the developer did not see them before.

Check:
1. Each replaced passage below (original, then replacement): does the replacement show the same rule as the original passage, with the same kind of detail?
2. Do all the examples of the guide come from one made-up app (the same tables, columns, rules and values wherever they appear)?
3. Is the made-up app an existing app, or does it do any of these jobs: {avoid}?
4. The replacements were written for an earlier version of the guide, whose rules differ from the copy's in places. Does any replacement show something that the copy's rules, as the copy now states them, say otherwise?
5. Do the examples of the guide show data, rules or functions that do the work of one of the stories below? Ordinary things such as names, dates or times do not count.

Answer with JSON only: {{"items": [{{"n": 1, "ok": true or false, "reason": "<one or two sentences>"}}, ...]}} with one item for each check.

Replaced passages:
{passages}

The guide:
{copy}

User stories:
{stories}
"""


def git_show(commit: str, path: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:{path}"], capture_output=True, text=True,
                          check=True).stdout


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hyp3_passages() -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """Hypothesis 3's replacements, read out of its copy against the guide it was made from, and the passages that
    guide had (guides.py's own REMOVED is the one that guide's pointers match)."""
    then = git_show(HYP3_COMMIT, ORIGINAL_REL)
    written = g.recover(then, HYP3_COPY.read_text())
    return written, g.passages(g.cut(then))


def current_passages() -> list[tuple[str, str, str]]:
    g.REMOVED = REMOVED_NOW
    return g.passages(g.cut(g.original()))


def schema() -> None:
    out = OUT / "state_schema.md"
    if out.exists():
        print(f"{out.relative_to(HERE)} exists; not written again")
        return
    written, then = hyp3_passages()
    now = current_passages()  # from here on guides.cut uses the current guide's pointers
    changed = [k for (k, p, _), (k2, p2, _) in zip(then, now) if k != k2 or p != p2]
    if len(then) != len(now) or changed:
        raise SystemExit(f"the current guide changed these passages since {HYP3_COMMIT}: {changed or 'their number'}; "
                         "hypothesis 3's replacements no longer fit them, so write them again (guides.py schema)")
    text = g.original()
    copy = g.assemble(text, written)
    found = g.problems(copy, written, [k for k, _, _ in now])
    back = g.recover(text, copy)
    if back != {k: v for k, v in written.items()}:
        found.append("the copy does not read back as the current guide with hypothesis 3's passages")
    if found:
        raise SystemExit("the copy fails: " + "; ".join(found))
    OUT.mkdir(parents=True, exist_ok=True)
    out.write_text(copy)
    (OUT / "app.json").write_text(HYP3_APP.read_text())
    (OUT / "source.json").write_text(json.dumps({
        "original": str(g.ORIGINAL.relative_to(REPO)), "original_sha256": sha(text),
        "passages_from": str(HYP3_COPY.relative_to(EXP)), "passages_from_sha256": sha(HYP3_COPY.read_text()),
        "passages_read_against": f"{HYP3_COMMIT}:{ORIGINAL_REL}",
        "removed": REMOVED_NOW, "copy_sha256": sha(copy)}, ensure_ascii=False, indent=1) + "\n")
    print(f"copy {len(copy)} characters (hypothesis 3's {len(HYP3_COPY.read_text())}); the current guide "
          f"{len(text)}, without its header and pointers {len(g.cut(text))}")


def stories_of(app: str) -> list[str]:
    rows = [json.loads(x) for x in (HERE / "apps" / app / "stories.jsonl").read_text().splitlines() if x.strip()]
    return [r["story"] for r in rows]


def avoid() -> list[str]:
    apps = json.loads((EXP / "story_support" / "inputs" / "apps.json").read_text())
    return [*g.AVOID, *(f"what {a['name']} does ({a['about']})" for a in apps.values())]


def check(app: str) -> None:
    out = OUT / f"check.{app}.json"
    if out.exists():
        print(f"{out.relative_to(HERE)} exists; not checked again")
        return
    current_passages()
    text, copy = g.original(), (OUT / "state_schema.md").read_text()
    written = g.recover(text, copy)
    shown = "\n\n".join(f"[{k}] original:\n{p}\n[{k}] replacement:\n{written[k]}" for k, p, _ in g.passages(g.cut(text)))
    stories = "\n".join(f"- {s}" for s in stories_of(app))
    prompt = CHECK_PROMPT.format(avoid="; ".join(avoid()), passages=shown, copy=copy, stories=stories)
    answer, meta = llm.claude(prompt, CHECK_SYSTEM, effort=CHECK_EFFORT)
    with open(OUT / "calls.jsonl", "a") as f:
        f.write(json.dumps({"step": f"check.{app}", "prompt_sha256": sha(prompt), "meta": meta},
                           ensure_ascii=False) + "\n")
    items = llm.parse_json(answer)["items"]
    out.write_text(json.dumps({"items": items, "stories_from": f"apps/{app}/stories.jsonl",
                               "copy_sha256": sha(copy)}, ensure_ascii=False, indent=1) + "\n")
    for i in items:
        print(f"{i['n']} {'ok ' if i['ok'] else 'NOT'} {i['reason']}")
    if not all(i["ok"] for i in items):
        raise SystemExit("the check found a problem: add its reason as a general rule and make the copy again")


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("schema", "check") or (sys.argv[1] == "check" and len(sys.argv) != 3):
        sys.exit(__doc__)
    schema() if sys.argv[1] == "schema" else check(sys.argv[2])


if __name__ == "__main__":
    main()
