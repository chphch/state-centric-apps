"""The pre-registration of condition 4 (the strawman, ../README.md §조건 4): story_prereg.py's manifest, check and
amendments over condition 4's own groups, in their own files, so experiment 1's registration (prereg.<app>.json,
which hashes story_prereg.py) stays as it is.

    python3 -I scripts/condition4_prereg.py status|write|check [--app A] [--allow-pending]
    python3 -I scripts/condition4_prereg.py amend --app A --files F ... --reason R --results-line TITLE [--date D]

The manifests are inputs/prereg_c4.<app>.json (inputs/prereg_c4.json without --app) and the amendments
inputs/prereg_c4.<app>.amend.json; everything else (what a pattern matches, PENDING, the commit, the amendment rules,
`calls`) is story_prereg.py's. The groups hash what a condition-4 run reads and what grades it: the request set and
its facts and stand-in values, condition 2's check SELECTs (condition 4 is graded with them), condition 2's and
condition 4's frozen apps (with the files their manifests name) and condition 2's start templates, condition 4's prompt
with the shared demos and runner code, the grading and aggregation code (condition4_grade.py with story_grade.py,
condition4_aggregate.py with story_aggregate.py, and what they import) and condition 4's reference end states.
The driver calls check_before_measured_phase before any agent of a condition-4 phase runs. Standard library only.
"""
from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_prereg as P  # noqa: E402

MANIFEST = P.HERE / "inputs" / "prereg_c4.json"
CONDS = ("c2", "c4")  # the conditions whose frozen manifests name files (story_prereg.named_files)
GROUPS: list[tuple[str, str, list[str]]] = [
    ("stories", "repo", ["story_success/apps/{app}/stories.jsonl", "story_success/apps/{app}/stories.json",
                         "story_success/inputs/supported_sets.json"]),
    ("facts_tables", "out", ["{app}/facts/table.json", "{app}/facts/excluded.jsonl"]),
    ("requests_and_expected", "out", ["{app}/requests/request_set.jsonl", "{app}/requests/left_out.jsonl",
                                      "{app}/requests/excluded.jsonl"]),
    ("standin_values", "out", ["{app}/standin/*"]),
    # story_prereg.collect adds the files condition 2's and condition 4's manifests name to this group (CONDS)
    ("frozen_apps_and_start_templates", "out", ["{app}/c2/frozen/*", "{app}/c2/start/*", "{app}/c4/frozen/*"]),
    ("check_selects", "out", ["{app}/c2/checks.jsonl", "{app}/c2/outside_expected.jsonl"]),
    ("prompts_and_demos", "repo", ["story_success/prompts/state_c4.txt", "story_success/prompts/demo/*",
                                   "story_success/prompts/prompt_check.py", "story_success/harness/common.py",
                                   "story_success/harness/worker.py", "story_success/harness/state_runner.py",
                                   "shared/eval/runner.py", "story_success/harness/standin.py",
                                   "shared/exoapp/outside.py"]),
    ("grading_and_aggregation_code", "repo", [
        "story_success/scripts/condition4_grade.py", "story_success/scripts/condition4.py",
        "story_success/scripts/condition4_prereg.py", "story_success/scripts/condition4_aggregate.py",
        "story_success/scripts/story_grade.py", "story_success/scripts/endstate.py", "story_success/scripts/causes.py",
        "story_success/scripts/receipts.py", "story_success/scripts/outside.py",
        "story_success/scripts/story_aggregate.py", "story_success/scripts/story_sets.py",
        "story_success/scripts/figure_data.py", "story_success/scripts/story_prereg.py", "story_success/analysis.json",
        "shared/eval/grade.py", "shared/eval/judges.py", "shared/eval/llm.py", "shared/requests/scripts/values.py",
        "shared/eval/aggregate.py"]),
    ("reference_end_states", "out", ["{app}/checks.c4/*"]),
    ("answer_reading_and_cause_calls", "repo", ["shared/eval/answer_judge.json",
                                                "story_success/prompts/answer_judge.{app}.json"]),
]


@contextmanager
def condition4() -> Iterator[None]:
    """story_prereg with condition 4's groups and files, put back after."""
    saved = (P.GROUPS, P.CONDS, P.manifest_path, P.amend_path)
    P.GROUPS, P.CONDS = GROUPS, CONDS
    P.manifest_path = lambda app: MANIFEST if app is None else MANIFEST.with_name(f"prereg_c4.{app}.json")
    P.amend_path = lambda app: MANIFEST.with_name("prereg_c4.amend.json" if app is None
                                                  else f"prereg_c4.{app}.amend.json")
    try:
        yield
    finally:
        P.GROUPS, P.CONDS, P.manifest_path, P.amend_path = saved


def check_before_measured_phase(out_root_path: Path | None = None,
                                apps: tuple[str, ...] | list[str] | None = None) -> None:
    """story_prereg's check over condition 4's manifests: raises PreregError on any difference."""
    with condition4():
        P.check_before_measured_phase(out_root_path, apps)


def main() -> int:
    with condition4():
        return P.main()


if __name__ == "__main__":
    sys.exit(main())
