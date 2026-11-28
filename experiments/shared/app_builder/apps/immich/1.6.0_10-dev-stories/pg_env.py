"""The environment of immich_c3 1.6.0_10-dev-stories, Immich v1.6.0_10-dev's port extended by its developer's user
stories (app.json's deploy.env): a second copy of the base's environment (../immich_env.py for release v1.6.0_10-dev:
its two images, its PostgreSQL 16, Redis and app, and the person signed up through the app's own API), under a key of
its own, KEY, so that it comes up and goes down apart from the base's, with its own ports, network, volumes and
secrets. It adds two things the stories need:

- The machine-learning service that every app of this experiment shares (immich_env.ML_IMAGE,
  immich-machine-learning v1.105.1, pinned; its models in the volume immich_env.ML_CACHE, read-only: CLIP ViT-B-32
  and buffalo_l): on the environment's network only, with no port on the host, as
  http://immich-machine-learning:3003, where the app container (and so the server-side bodies, which run in it) reach
  it. It is an outside model service to the app: only its HTTP API is used (POST /predict).
- Three more accounts beside the person, signed up through the app's own API as the person is (POST /auth/signUp,
  then given a fixed id before any row refers to them), so that the stories about other users (partners, shared
  albums and links, face-recognition groups) have users to test with. app.json's deploy.users names the four.
- The server's own plugin, `immich-plugin-core` (server/_core_plugin.py), which the state spec says every server has
  installed, as it has its accounts: `snapshot` puts it into the template it makes (install_core_plugin), so the
  deployed app and every copy step 4 tests on start with it. Its three tables are made there as pg.emit makes a
  table the port adds (pg._port_table, from the state spec deploy.py deploys), which pg.emit then leaves as it is.

    python3 -I pg_env.py up               the base's `up` under KEY (images built when missing, the containers, the
                                          migrations, the person), the ML service, then the three accounts
    python3 -I pg_env.py check            the app's API with the person's token, the tables and the accounts
    python3 -I pg_env.py snapshot NAME    copy the served database to NAME while the app is stopped (the template
                                          deploy.py up makes the app state over), with the server's own plugin in it
    python3 -I pg_env.py down             remove the containers (the ML service's too), volumes, network and secrets

Everything runs on casablanca and listens on its 127.0.0.1 only (the app on APP_PORT, PostgreSQL on app.json's
deploy.cluster.port). The secrets are drawn at `up` and kept in app.json's deploy.cluster.password_file folder there
(mode 700, files 600); nothing secret is written to this repository.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # -I leaves the script's folder off sys.path on newer Pythons
import immich_env as E  # noqa: E402

KEY = "imc3"  # the containers', volumes' and network's prefix (the base's is im160)
APP_PORT = 18489  # the app on casablanca's loopback (the base's is 18089)
BASE = E.release("1.6.0_10-dev")
# (email, id) of the accounts beside the person (immich_env.PERSON_EMAIL, PERSON_ID ...0002), in deploy.users' order
ACCOUNTS = (("user2@example.invalid", "00000000-0000-4000-8000-000000000003"),
            ("user3@example.invalid", "00000000-0000-4000-8000-000000000004"),
            ("user4@example.invalid", "00000000-0000-4000-8000-000000000005"))


class Extension(E.Release):
    """The base release under KEY: its port and secrets from this folder's app.json, its images the base's."""

    @property
    def app_json(self) -> dict:
        return json.loads((HERE / "app.json").read_text(encoding="utf-8"))

    def image(self, part: str) -> str:
        return BASE.image(part)  # the same images the base's environment runs (built once, under the base's names)


R = Extension(tag=BASE.tag, key=KEY, app_port=APP_PORT, inner_port=BASE.inner_port, api=BASE.api,
              redis_image=BASE.redis_image, aliases=BASE.aliases, ml_image=E.ML_IMAGE)


def has_account(email: str) -> bool:
    out = E.ssh(["docker", "exec", f"{R.key}-db", "psql", "-U", "postgres", "-d", E.DATABASE, "-tAc",
                 f"SELECT count(*) FROM users WHERE email = '{email}'"]).strip()
    return out == "1"


def accounts() -> None:
    """The three accounts, each signed up through the app's own API with a password drawn here (kept in the
    secrets folder) and given its fixed id at once, as client.py does for the person."""
    if not E.ON_HOST:
        raise SystemExit("pg_env.py up signs the accounts up through the app on casablanca's loopback: run it there")
    import client  # noqa: PLC0415 - ../client.py: the app's API calls and the id change the person's sign-up uses
    out = Path(R.secrets).expanduser()
    for n, (email, uid) in enumerate(ACCOUNTS, 2):
        if has_account(email):
            continue
        password = secrets.token_urlsafe(18)
        made = client.call(R.base_url, "POST", "/auth/signUp", {"email": email, "password": password})
        client.keep(out / f"password-{n}", password)
        client.set_id(f"{R.key}-db", made["id"], uid)
        print(f"signed up {email} (user {uid})")


def up() -> None:
    E.up(R)  # the base's up under KEY: images, ML cache, containers (the ML service among them), person, check
    accounts()
    print(E.ssh(["docker", "exec", f"{R.key}-db", "psql", "-U", "postgres", "-d", E.DATABASE, "-tAc",
                 "SELECT 'accounts: ' || string_agg(id || ' ' || email, ', ' ORDER BY id) FROM users"]).strip())


def check() -> None:
    E.check(R)
    ml = subprocess.run(["docker", "exec", f"{R.key}-app", "node", "-e",
                         "require('http').get('http://immich-machine-learning:3003/ping', r => { let b = '';"
                         " r.on('data', d => b += d); r.on('end', () => console.log('ml service: ' + b)); })"
                         ".on('error', e => { console.log('ml service: ' + e.message); })"],
                        capture_output=True, text=True, timeout=60)
    print((ml.stdout or ml.stderr).strip())


PLUGIN_TABLES = ("plugins", "plugin_methods", "plugin_templates")


def core_plugin_sql(schema_path: Path) -> str:
    """The server's own plugin as the template gets it: its three tables, made as pg.emit makes a table the port adds
    (and so left by pg.emit as they are), owned by the app's role, then its rows (server/_core_plugin.py)."""
    sys.path[:0] = [str(HERE.parents[3]), str(HERE / "server")]  # experiments/shared (exoapp), the plugin's helper
    import _core_plugin  # noqa: PLC0415
    from exoapp import pg  # noqa: PLC0415
    from exoapp import schema as S  # noqa: PLC0415
    spec = S.load(schema_path)
    tables = {t.name: t for t in spec.tables}
    missing = [n for n in PLUGIN_TABLES if n not in tables]
    if missing:
        raise SystemExit(f"{schema_path} has no {', '.join(missing)}: the server's own plugin has nowhere to go")
    ddl = [s for n in PLUGIN_TABLES for s in pg._port_table(tables[n], "public", E.OWNER)]  # noqa: SLF001
    return "\n".join(["BEGIN;", *ddl, _core_plugin.install_sql("public"), "COMMIT;"])


def install_core_plugin(name: str) -> None:
    """The server's own plugin in database `name` (the template snapshot made), from the state spec deploy.py
    deploys (deploy.App.inputs: step 2's latest and the step-1 run it read)."""
    if not E.ON_HOST:
        raise SystemExit("pg_env.py snapshot installs the server's own plugin on casablanca: run it there")
    sys.path.insert(0, str(HERE.parents[2]))  # app_builder: deploy.py knows which state spec is deployed
    import deploy  # noqa: PLC0415
    schema_path = deploy.App(HERE / "app.json").inputs()[0]
    sql = core_plugin_sql(schema_path)
    done = subprocess.run(["docker", "exec", "-i", f"{R.key}-db", "psql", "-U", "postgres", "-d", name, "-v",
                           "ON_ERROR_STOP=1", "-q"], input=sql, capture_output=True, text=True, timeout=300)
    if done.returncode != 0:
        raise SystemExit(f"the server's own plugin did not go into {name}: {done.stderr.strip()[:1500]}")
    count = E.ssh(["docker", "exec", f"{R.key}-db", "psql", "-U", "postgres", "-d", name, "-tAc",
                   "SELECT (SELECT count(*) FROM plugins) || ' plugin, ' || (SELECT count(*) FROM plugin_methods) "
                   "|| ' methods, ' || (SELECT count(*) FROM plugin_templates) || ' templates'"]).strip()
    print(f"installed the server's own plugin in {name}: {count} (state spec {schema_path.name})")


def main(argv: list[str]) -> int:
    if argv[1:] == ["up"]:
        up()
    elif argv[1:] == ["check"]:
        check()
    elif len(argv) == 3 and argv[1] == "snapshot" and argv[2].replace("_", "").isalnum():
        E.snapshot(R, argv[2])
        install_core_plugin(argv[2])
    elif argv[1:] == ["down"]:
        E.down(R)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
