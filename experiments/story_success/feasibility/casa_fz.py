"""scripts/casa.py for the feasibility runs: the same deploy, run, sh and log, from the same copy of HEAD's
committed code (git archive HEAD), except that uncommitted changes of other sessions in the paths casa.py sends do
not stop the deploy. They are not sent either way (the copy is HEAD's), so they are listed and left out. Run it on
macmini.

    python3 -I feasibility/casa_fz.py deploy
    python3 -I feasibility/casa_fz.py run NAME -- python3 -I feasibility/oracle.py ...
    python3 -I feasibility/casa_fz.py sh -- CMD ...
    python3 -I feasibility/casa_fz.py log NAME [-n N]

Standard library only.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

EXP = Path(__file__).resolve().parents[1]  # experiments/story_success


def load():
    spec = importlib.util.spec_from_file_location("story_success_casa", EXP / "scripts" / "casa.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    real = module.git

    def git(*args: str) -> str:
        if args[:2] == ("status", "--porcelain"):
            left = real(*args).strip()
            if left:
                print(f"not sent (uncommitted; the copy is HEAD's):\n{left}", file=sys.stderr)
            return ""
        return real(*args)

    module.git = git
    return module


if __name__ == "__main__":
    sys.exit(load().main())
