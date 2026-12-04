"""The State catalog that the red-line condition 2's agent was given, per app, for Figure 7's original-stories tick
(../../../REQUIREMENTS.md §평가 1a, @user 2026-12-04 14:53). Every condition-2 run of the app's red-line tag
(runs/c2n-<app>/<app>/c2/<cid>/seed100/spec.json) is rendered as story_grade.interface_text renders it (its usage part
and every table's doc, as apis.sql.show_table_doc gives them); the texts must be one, and that text is written with
where it came from, in the shape of inputs/ported_catalog/. feasible.py redline (../../story_support/scripts/) judges,
on it, the stories the app was not built from.

    python3 -I scripts/redline_catalog.py [APP ...] [--dest DIR]

Run it on casablanca (scripts/casa.py sh), where the runs are; DIR defaults to $STORY_SUCCESS_OUT/redline_catalog.
Copy DIR's files to inputs/redline_catalog/ and commit them. Standard library and this folder's modules only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import env  # noqa: E402  (this folder's: where the outputs are)
import story_grade  # noqa: E402  (this folder's: interface_text, the text a run's agent was given)

WHAT = ("The State catalog the red-line condition 2's agent was given, per app, as story_grade.interface_text renders "
        "a run's spec.json (its usage part and every table's doc); every condition-2 run of the app was given this same "
        "text. feasible.py redline judges, on it, the stories the app was not built from (dataact REQUIREMENTS.md "
        "§평가 1a, @user 2026-12-04 14:53).")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("apps", nargs="*", default=["wger", "tasksorg", "zotero"])
    ap.add_argument("--dest", type=Path, help="where to write <app>.md and sources.json")
    a = ap.parse_args()
    root = env.out_root()
    dest = a.dest or root / "redline_catalog"
    dest.mkdir(parents=True, exist_ok=True)
    index = dest / "sources.json"
    apps = json.loads(index.read_text())["apps"] if index.exists() else {}
    for app in a.apps:
        runs = sorted((root / "runs" / f"c2n-{app}" / app / "c2").glob("*/seed100/spec.json"))
        if not runs:
            raise SystemExit(f"{app}: no condition-2 run of the red-line app under {root / 'runs'}")
        texts: dict[str, list[Path]] = {}
        for spec in runs:
            texts.setdefault(story_grade.interface_text(spec.parent)[1], []).append(spec)
        if len(texts) != 1:
            raise SystemExit(f"{app}: {len(texts)} different catalogs over {len(runs)} runs")
        text, specs = next(iter(texts.items()))
        (dest / f"{app}.md").write_text(text)
        apps[app] = {"from": str(specs[0].relative_to(root)), "runs_with_this_text": len(specs), "texts_seen": 1,
                     "sha256": hashlib.sha256(text.encode()).hexdigest()}
        print(f"{app}: one catalog over {len(specs)} runs -> {dest / f'{app}.md'}")
    index.write_text(json.dumps({"what": WHAT, "outputs_root": "casablanca story_success outputs (env.py "
                                 "STORY_SUCCESS_OUT)", "apps": dict(sorted(apps.items()))}, indent=1,
                                ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
