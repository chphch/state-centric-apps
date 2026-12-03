"""tasksorg_c2n's environment, app.json's deploy.env: Tasks.org 4.6.8's (../4.6.8/pg_env.py, ../tasksorg_env.py), whose
PostgreSQL server is the cluster this extension's app state goes in, and a `down` that leaves that environment up while
another run uses it (the cluster is shared with the port of 4.6.8).

    python3 -I pg_env.py up | check | snapshot NAME | down
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # -I leaves the script's folder off sys.path on newer Pythons
import tasksorg_env  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "down":
        print("tasksorg_c2n: 4.6.8's environment stays up (its cluster is shared with the port of 4.6.8)")
        sys.exit(0)
    sys.exit(tasksorg_env.main("4.6.8", sys.argv))
