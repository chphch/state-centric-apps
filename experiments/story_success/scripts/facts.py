"""The table of facts of one app (README.md §사실의 표·요청·기대 결과): ../../extended_app_success/scripts/facts.py
as it is — its prompts, calls, efforts, rounds, "today" (2026-10-19, a Monday, 09:30 US Pacific time) and line
format — on this experiment's stories and folders.

    python3 -I scripts/facts.py <app> [--workers 8]

The writer sees every story of the app (apps/<app>/stories.jsonl: S and X, numbered, without feature or release)
and the app's stated purpose (apps/<app>/stories.json "about"); the check reads the S stories BATCH at a time; the
stories still without data after one rewrite go to facts/excluded.jsonl. Outputs and every call are in
OUT/<app>/facts/ (env.py), as the reference writes them in its apps/<app>/facts/; a finished round or batch is not
asked again. Standard library only.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import env  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "reference_facts", HERE.parent / "extended_app_success" / "scripts" / "facts.py")
ref = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ref)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("app", choices=env.APPS)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    folder = env.app_out(a.app) / "facts"
    folder.mkdir(parents=True, exist_ok=True)
    stories = ref.jsonl(HERE / "apps" / a.app / "stories.jsonl")
    s_stories = [s for s in stories if s["class"] == "S"]
    about = json.loads((HERE / "apps" / a.app / "stories.json").read_text())["about"]
    base = ref.WRITE.format(about=about, stories=ref.story_lines(stories), **ref.when())

    rows = ref.write_table(folder, 1, base)
    verdicts = ref.check_table(folder, 1, rows, s_stories, about, a.workers)
    for k in range(2, ref.ROUNDS + 1):
        missing = [s for s in s_stories if not verdicts[s["n"]]["has_data"]]
        print(f"round {k - 1}: {len(missing)} S stories without data", flush=True)
        if not missing:
            break
        reasons = "\n".join(f"{s['n']}. {s['story']}\n   lacks: {verdicts[s['n']]['missing']}" for s in missing)
        rows = ref.write_table(folder, k, base + ref.REWRITE.format(table=ref.table_text(rows).rstrip(),
                                                                    missing=reasons))
        verdicts = ref.check_table(folder, k, rows, s_stories, about, a.workers)

    (folder / "table.txt").write_text(ref.table_text(rows))
    (folder / "table.json").write_text(json.dumps({"app": a.app, "today": ref.TODAY, "time": ref.NOW,
                                                   "zone": ref.ZONE, "rows": rows}, ensure_ascii=False,
                                                  indent=1) + "\n")
    excluded = [{"n": s["n"], "sid": s["sid"], "fid": s["fid"], "class": s["class"], "kind": "no data in the facts",
                 "reason": verdicts[s["n"]]["missing"], "found_by": "facts.py"}
                for s in s_stories if not verdicts[s["n"]]["has_data"]]
    (folder / "excluded.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in excluded))
    print(f"{len(rows)} rows -> {folder / 'table.txt'}; {len(excluded)} S stories without data -> excluded.jsonl")


if __name__ == "__main__":
    main()
