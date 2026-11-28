"""Run one of the shared request checks (../../shared/requests/scripts: gradable.py, readings.py, answer_forms.py)
for one app of this experiment, with the app's category registered first (env.setup), as the reference ran them with
DATAACT_CATEGORY=todo. A path argument may start with OUT/, which becomes the app's output folder (env.py).

    python3 -I scripts/step.py <app> gradable judge --data OUT/requests/judge
    python3 -I scripts/step.py <app> readings --data OUT/requests/judge
    python3 -I scripts/step.py <app> answer_forms scan --data OUT/requests/s6

Standard library only.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import env  # noqa: E402

STEPS = ("gradable", "readings", "answer_forms")


def main() -> None:
    if len(sys.argv) < 3 or sys.argv[2] not in STEPS:
        raise SystemExit(f"usage: step.py <app> {{{','.join(STEPS)}}} ARGS...")
    app, name, args = sys.argv[1], sys.argv[2], sys.argv[3:]
    env.setup(app)
    out = env.app_out(app)
    args = [str(out / a[len("OUT/"):]) if a.startswith("OUT/") else a for a in args]
    module = importlib.import_module(name)
    sys.argv = [f"{name}.py", *args]
    module.main()


if __name__ == "__main__":
    main()
