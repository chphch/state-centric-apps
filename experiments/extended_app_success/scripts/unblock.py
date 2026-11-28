"""The fix that freezing needs (README.md 3단계): when the last generate pass leaves sentences the layer needs with no
valid SQL, the version cannot be built at all, so those alerts alone go to the developer agent, apart from the one fix
round, in the same words as a round's (check_stories.FOLLOW_UP, its card first, then ./check and sync); then the last
generate pass runs again and freezes. With extend.COMPILE_ONLY (the default, @user 2026-11-17) it comes right after
the compile, the pass that follows is compile only (no examples, no test, no choose) and the finishing freezes with
what the compiled artifact holds (extend.finish_compiled).

    python3 -I scripts/unblock.py <app> [--round R]     # R: the round number the session and the pass are recorded as

Only the sentences the layer needs that are left with no valid try are sent: the other warnings stay as README.md
3단계 says. Standard library and this repository's modules only.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_stories  # noqa: E402

extend = check_stories.extend


def blocking(v: "extend.Version") -> list[str]:
    """The entries freezing stops on (build.freeze_rest): needed by the layer, not frozen, and with no SQL after every
    try, each with its sentence and why each try failed. The test report's "missing" does not list them: it holds
    entries with no try at all, while these have tries that all failed the compiler's own checks. An entry with no SQL
    picked yet but a valid try is not one: finishing gives it its first valid try (extend.py), which compile only
    needs, since there the unblock comes before any try is picked."""
    import json  # noqa: PLC0415
    from exoapp import compiling  # noqa: PLC0415
    art = json.loads((v.beside(".compiled.json")).read_text())
    out = []
    for e in art["entries"]:
        if e.get("required") and not e.get("frozen") and e.get("sql") is None and not compiling.valid_tries(e):
            why = "; ".join(f"try {t.get('n')}: {t.get('error') or '; '.join(t.get('problems') or [])}"[:400]
                            for t in e.get("tries") or [])
            out.append(f"no valid SQL: {e['kind']} {e['id']} ({e.get('source', '')})\n  {why}")
    return out


DEFAULT_ROUND = 2 if extend.COMPILE_ONLY else check_stories.ROUNDS + 2  # compile only: after generate round 1


def unblock(v: "extend.Version", rnd: int) -> None:
    """The developer's session on the sentences with no valid SQL (when there are any and it has not run for this
    round), then the last generate pass of round `rnd`, which freezes and builds."""
    found = blocking(v)
    print(f"{len(found)} sentences with no valid SQL", flush=True)
    if found and not v.done("unblock", rnd):
        review = v.work / "review"
        shutil.rmtree(review, ignore_errors=True)
        review.mkdir(parents=True)
        (review / "alerts.md").write_text("\n\n".join(found) + "\n")
        card = extend.brief.developer()
        listed = f"- review/alerts.md: {len(found)} {check_stories.FOUND['alerts.md']}"
        text = f"You are {card['name']}. {card['card']}\n\n" + check_stories.FOLLOW_UP.format(found=listed)
        extend.session(v, text, "fix", rnd)
        extend.until_checked(v, rnd, "fix")
        extend.sync(v)
        target = v.dir / "rounds" / str(rnd) / "review"
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(review, target)
        v.mark("unblock", rnd, sent=len(found))
    extend.generate(v, rnd, final=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("app")
    ap.add_argument("--round", type=int, default=DEFAULT_ROUND)
    a = ap.parse_args()
    unblock(extend.Version(a.app), a.round)


if __name__ == "__main__":
    main()
