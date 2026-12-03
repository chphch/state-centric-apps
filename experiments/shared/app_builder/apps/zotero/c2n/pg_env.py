"""The environment of Zotero c2n (the port of Zotero 1.0.0 extended with the stories Figure 2's red line supports at the half-way release), app.json's deploy.env: the base's
original app (../zotero_env.py for 1.0.0), whose PostgreSQL server holds the app state of an extension of a port
(story_writer.py), and the template the deployment and step 4's copies are made from.

    python3 -I pg_env.py up               the base's environment (zotero_env.py up for 1.0.0)
    python3 -I pg_env.py snapshot NAME    NAME: a copy of the base's baseline database (the blank profile's rows)
    python3 -I pg_env.py down             leaves the base's environment up while another run uses its server: a database
                                          there that is not the baseline or a template, or the base's own deployment

The profile is the single user (the port's user 1), so there are no accounts to add, as the other apps' extended environments add.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # -I leaves the script's folder off sys.path on newer Pythons
import zotero_env  # noqa: E402

TAG = "1.0.0"


def main(argv: list[str]) -> int:
    r = zotero_env.release(TAG)
    if len(argv) == 2 and argv[1] == "up":
        zotero_env.up(r)
        return 0
    if len(argv) == 3 and argv[1] == "snapshot" and argv[2].replace("_", "").isalnum():
        zotero_env.snapshot(r, argv[2])
        return 0
    if len(argv) == 2 and argv[1] == "down":
        busy = zotero_env.ssh(["docker", "exec", f"{r.key}-db", "psql", "-U", "postgres", "-tAc",
                               "SELECT string_agg(datname, ',') FROM pg_database WHERE NOT datistemplate AND datname NOT "
                               f"IN ('postgres', '{zotero_env.DATABASE}')"], check=False)
        names = (busy[1] if isinstance(busy, tuple) else busy).strip()
        if names:
            print(f"left up: other databases are on the server ({names})")
            return 0
        zotero_env.down(r)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
