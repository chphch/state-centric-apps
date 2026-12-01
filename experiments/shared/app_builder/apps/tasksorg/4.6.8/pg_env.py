"""Tasks.org 4.6.8's environment, app.json's deploy.env: ../tasksorg_env.py for the release this folder is named after
(its commands and why it is as it is are in that file's docstring).

    python3 -I pg_env.py up | check | dump | columns | snapshot NAME | serve DB [NOW] | down
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # -I leaves the script's folder off sys.path on newer Pythons
import tasksorg_env  # noqa: E402

if __name__ == "__main__":
    sys.exit(tasksorg_env.main(HERE.name, sys.argv))
