"""What every script of this experiment sets up before the shared request steps are imported, for one app.

- Where the outputs go: OUT/<app>/ (facts/, requests/), OUT being STORY_SUCCESS_OUT or ../apps. On casablanca the
  stages set it to the dataact archive (run.py), so a later deploy of new code finds the outputs of the earlier one
  and every step resumes. What the code reads from this folder (stories.jsonl, pilot.json) is in ../apps/<app>/.
- The shared steps' folder: TODOLIST_DATA is OUT/<app>/requests/s6, which the shared step 6 reads its requests and
  its "log" (the table of facts) from, as ../../extended_app_success/scripts/requests.py set it.
- The app's category (categories.register), so the shared steps' prompts take the app's words.
- One caller: the shared step 5-6 caller (common.claude) runs the bare `claude`, so on casablanca it would not go
  through the account tool. It is replaced by the same call — the same model, system prompt and effort
  (common.SYSTEM, common.EFFORT) — made by ../../shared/eval/llm.py, which runs EXOAPP_CLAUDE and records the code
  and the CLI (principle 6). The gradable, readings and answer-forms steps already call llm.py.

Standard library only.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]  # experiments/story_success
EXPERIMENTS = HERE.parent
SHARED_REQUESTS = EXPERIMENTS / "shared" / "requests" / "scripts"
APPS = ("immich", "listenbrainz", "wger", "zotero", "tasksorg", "joplin")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import categories  # noqa: E402


def out_root() -> Path:
    return Path(os.environ.get("STORY_SUCCESS_OUT") or HERE / "apps")


def app_out(app: str) -> Path:
    return out_root() / app


def setup(app: str):
    """The shared common module, set up for app (call before importing any other shared request step)."""
    if app not in APPS:
        raise SystemExit(f"app must be one of {APPS}, not {app!r}")
    if "common" in sys.modules:
        raise SystemExit("the shared steps were imported before setup(); one app per process")
    os.environ["TODOLIST_DATA"] = str(app_out(app) / "requests" / "s6")
    categories.register(app)
    sys.path.insert(0, str(SHARED_REQUESTS))
    import common  # noqa: PLC0415 — after TODOLIST_DATA and the category, which it reads at import

    def claude(prompt: str, retries: int = 3, timeout: int = 900) -> tuple[str, dict]:
        """common.claude's call (its SYSTEM, EFFORT and model) through ../../shared/eval/llm.py."""
        return common._llm.claude(prompt, common.SYSTEM, effort=common.EFFORT, retries=retries, timeout=timeout)

    common.claude = claude
    return common
