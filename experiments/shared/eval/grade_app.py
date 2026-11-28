"""grade.py for the apps after Tasks.org (README.md §채점; research-radar plan SP.8.32 4b): the frozen grading with
rule B on every change request (grade_rule_b.py, @user 2026-11-01) and the answer judge of the request set's app
category (judges.py: the frozen answer_judge.json with the category's name for the assistant).

    python3 grade_app.py --category <name> [--count-parents] --app <app folder> --runs <dir> --requests <jsonl> \\
        [grade.py's other arguments]
    python3 grade_app.py --category <name> --runs <dir> --judge-only --requests <jsonl>

--category and --requests are needed: grade.py's default request set is the to-do one. The category's judge file
must be there (python3 judges.py write <name>). Every other argument is grade.py's.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import grade  # noqa: E402  (the frozen grading)
import grade_rule_b  # noqa: E402
import judges  # noqa: E402


def _take(args: list[str], flag: str) -> str | None:
    """The value given after `flag` in args, taken out of them."""
    if flag not in args:
        return None
    i = args.index(flag)
    if i + 1 >= len(args):
        raise SystemExit(f"{flag} needs a value")
    value = args[i + 1]
    del args[i:i + 2]
    return value


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    category = _take(args, "--category")
    count_parents = "--count-parents" in args
    if count_parents:
        args.remove("--count-parents")
    if category is None:
        raise SystemExit("--category <name> is needed: the answer judge is the category's (judges.py)")
    if "--requests" not in args:
        raise SystemExit("--requests <the category's request set> is needed: grade.py's default is the to-do set")
    grade.JUDGE = judges.path(category)  # grade.judge_spec() reads the file at each call
    if not grade.JUDGE.exists():
        raise SystemExit(f"no answer judge for {category}: python3 judges.py write {category}")
    grade_rule_b.install(count_parents)
    sys.argv = [sys.argv[0], *args]
    grade.main()


if __name__ == "__main__":
    main()
