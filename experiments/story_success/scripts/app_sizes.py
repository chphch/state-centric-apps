"""The size of each frozen state-centric app (Ported = c2, Built = c3) for the paper's Table tab:eval-apps; run on
casablanca, where the frozen apps and the app builder's step-1 records are.

    python3 -I scripts/app_sizes.py [APP ...]

From each condition's frozen manifest (OUT/<app>/<c>/frozen/manifest.json), the deployed state spec (<three>/schema.md,
parsed with ../shared/exoapp/schema.py): tables; State rules = every table's access sentences, triggers and state
constraints plus the constraints across tables (StateSchema.statements); library functions = app_code items. Questions:
the numbered or bulleted lines (one question each) of step 1's latest <version>.questions.md of the build the manifest's app.json names
(<app-builder>/<app dir>[_c3]/<version>/step1/latest/). Prints one JSON object.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent / "shared"))
from exoapp import schema  # noqa: E402

OUT = Path(os.environ.get("STORY_SUCCESS_OUT") or "/data/users/hyunwoojung/efficient-agent/2-traces/dataact/story_success")
BUILDER = OUT.parent / "app-builder"
APPS = ("immich", "listenbrainz", "wger", "tasksorg", "zotero", "joplin")


def size(app: str, cond: str) -> dict:
    manifest = json.loads((OUT / app / cond / "frozen" / "manifest.json").read_text(encoding="utf-8"))
    spec = schema.load(Path(manifest["three"]) / "schema.md")
    app_dir, version = Path(manifest["app_json"]).parts[-3:-1]
    if cond == "c3":  # a Built app's app.json is apps/<app>/c3/; its one build is <app-builder>/<app>_c3/<first>-stories
        builds = [d for d in (BUILDER / f"{app_dir}_c3").iterdir() if d.is_dir()]
        if len(builds) != 1:
            raise SystemExit(f"{app}: expected one build under {BUILDER / f'{app_dir}_c3'}, found {len(builds)}")
        folder, version = builds[0].parent, builds[0].name
    else:
        folder = BUILDER / app_dir
    questions = folder / version / "step1" / "latest" / f"{version}.questions.md"
    numbered = sum(bool(re.match(r"(\d+\.|-) ", line)) for line in questions.read_text(encoding="utf-8").splitlines())
    return {"build": f"{folder.name}/{version}", "tables": len(spec.tables), "state_rules": len(spec.statements()),
            "library_functions": len(spec.app_code), "questions": numbered}


if __name__ == "__main__":
    print(json.dumps({a: {c: size(a, c) for c in ("c2", "c3")} for a in (sys.argv[1:] or APPS)}, indent=1))
