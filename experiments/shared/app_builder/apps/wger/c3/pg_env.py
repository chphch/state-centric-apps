"""wger_c3's environment, app.json's deploy.env: wger 1.0's (../1.0/pg_env.py, ../wger_env.py), whose PostgreSQL
server is the cluster this extension's app state goes in, with what the deployment adds to the template, and a `down`
that leaves that environment up while another run uses it.

    python3 -I pg_env.py up | snapshot NAME | down

up        wger 1.0's up: the original app and its PostgreSQL server
snapshot  wger 1.0's snapshot NAME (a copy of the served database), then two things in NAME:
          - ACCOUNTS, the accounts the deployment makes besides the person (user 1): the base's Out of scope makes
            registering a user, with the profile the app makes for a new user, account management that the deployment
            does, and the stories need other users whose data the person sees (shared templates);
          - FIXTURES, the rows the app ships in its reference tables (the state spec's ids of licenses, weight and
            repetition units, equipment and trophies; the developer's answers of step 1), as 1.0 ships languages,
            muscles and days of the week. These tables are new, so they are made here as pg.emit makes a table a port
            adds (pg.port_table_text of the state spec step 3 deploys), and pg.emit then finds them and leaves them;
          - BASE_ROWS, the rows the app ships in a table 1.0 already has (the languages besides German and English).
down      wger 1.0's down, unless another run uses its server: a database there that is not the served one, a
          template or a system database, or wger 1.0's own deployment serving (its tmux session). The cluster is
          shared with the port of wger 1.0, which may be at work.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILDER = HERE.parents[2]  # experiments/shared/app_builder
BASE = HERE.parent / "1.0" / "pg_env.py"
sys.path[:0] = [str(HERE.parent), str(BUILDER), str(BUILDER.parent)]  # -I leaves the script's folder off sys.path
import wger_env  # noqa: E402

RELEASE = wger_env.release("1.0")
DB = f"{RELEASE.key}-db"
KEEP = {"postgres", "template0", "template1", wger_env.DATABASE, "wger_deploy_start", "wger_c3_start"}
BASE_SERVER = "ab-wger_1_0-server"  # deploy.py's tmux session of wger 1.0's deployment
OWNER = "wger_owner"

# (id, username): ordinary active accounts beside the person; a test that needs a contributor or a moderator grants
# the permission itself (wger.auth_user_user_permissions, as staff do in the admin site). Their email addresses are
# in the reserved .invalid domain, which no mail could reach even if the server sent any.
ACCOUNTS = [(2, "second"), (3, "third"), (4, "fourth"), (5, "fifth")]

# rows the app ships in a table 1.0 already has: the languages besides 1 de and 2 en (step 1's answers)
BASE_ROWS: dict[str, list[dict]] = {
    "exercises_language": [{"id": i, "short_name": s, "full_name": f} for i, (s, f) in enumerate(
        [("es", "Español"), ("fr", "Français"), ("it", "Italiano"), ("nl", "Nederlands"), ("pt", "Português"),
         ("pl", "Polski"), ("sv", "Svenska"), ("cs", "Čeština"), ("ru", "Русский"), ("tr", "Türkçe")], 3)],
}

TROPHIES = [  # (name, description, trophy_type, checker, checker_params, is_hidden, is_progressive)
    ("First workout", "Log your first workout", "count", "workout_count", {"count": 1}, False, False),
    ("Dedicated", "Log 10 workouts", "count", "workout_count", {"count": 10}, False, True),
    ("Centurion", "Log 100 workouts", "count", "workout_count", {"count": 100}, False, True),
    ("Ton lifter", "Lift a total of 1000 kg", "volume", "total_volume", {"kg": 1000}, False, True),
    ("Heavy lifter", "Lift a total of 100000 kg", "volume", "total_volume", {"kg": 100000}, False, True),
    ("Seven days", "Work out on 7 days in a row", "sequence", "streak_days", {"count": 7}, False, True),
    ("Four weeks", "Work out in 4 weeks in a row", "sequence", "streak_weeks", {"count": 4}, False, True),
    ("One year", "Use wger for a year", "time", "account_age", {"days": 365}, False, True),
    ("New Year's lift", "Work out on 1 January", "date", "workout_on_date", {"month": 1, "day": 1}, True, False),
    ("Personal record", "Lift more than ever before in an exercise", "pr", "personal_record", {}, False, False),
]

FIXTURES: dict[str, list[dict]] = {
    "core_weightunit": [{"id": i, "name": n} for i, n in
                        enumerate(["kg", "lb", "Plates", "Kettlebells", "Body weight"], 1)],
    "core_repetitionunit": [{"id": i, "name": n, "unit_type": u} for i, (n, u) in enumerate(
        [("Repetitions", "repetitions"), ("Until failure", "repetitions"), ("Seconds", "time"),
         ("Minutes", "time"), ("Kilometers", "distance"), ("Miles", "distance")], 1)],
    "core_license": [{"id": i, "short_name": s, "full_name": f, "url": u} for i, (s, f, u) in enumerate([
        ("CC-BY-SA 4", "Creative Commons Attribution Share Alike 4",
         "https://creativecommons.org/licenses/by-sa/4.0/"),
        ("CC-BY-SA 3", "Creative Commons Attribution Share Alike 3",
         "https://creativecommons.org/licenses/by-sa/3.0/"),
        ("CC-BY 4", "Creative Commons Attribution 4", "https://creativecommons.org/licenses/by/4.0/"),
        ("CC0", "Creative Commons Zero (public domain dedication)",
         "https://creativecommons.org/publicdomain/zero/1.0/"),
        ("ODbL", "Open Database License", "https://opendatacommons.org/licenses/odbl/1-0/")], 1)],
    "exercises_equipment": [{"id": i, "name": n} for i, n in enumerate(
        ["Barbell", "SZ-Bar", "Dumbbell", "Kettlebell", "Bench", "Incline bench", "Pull-up bar", "Gym mat",
         "Swiss Ball", "Resistance band", "none (bodyweight exercise)"], 1)],
    "trophies_trophy": [{"id": i, "name": n, "description": d, "trophy_type": t, "checker": c,
                         "checker_params": p, "is_hidden": h, "is_progressive": g, "is_active": True, "order": i,
                         "image": f"images/trophies/{i}.png"}
                        for i, (n, d, t, c, p, h, g) in enumerate(TROPHIES, 1)],
}


def base(*args: str) -> None:
    done = subprocess.run([sys.executable, "-I", str(BASE), *args], check=False)
    if done.returncode != 0:
        raise SystemExit(done.returncode)


def psql(dbname: str, sql: str) -> str:
    return wger_env.ssh(["docker", "exec", "-i", DB, "psql", "-U", "postgres", "-d", dbname, "-v",
                         "ON_ERROR_STOP=1", "-qtA"], stdin=sql)


def literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (dict, list)):
        value = json.dumps(value)
    return "'" + str(value).replace("'", "''") + "'"


def accounts_sql() -> list[str]:
    out = []
    for uid, name in ACCOUNTS:
        out.append(
            "INSERT INTO public.auth_user (id, password, last_login, is_superuser, username, first_name, last_name, "
            f"email, is_staff, is_active, date_joined) VALUES ({uid}, '!', now(), false, {literal(name)}, '', '', "
            f"{literal(name + '@example.invalid')}, false, true, now()) ON CONFLICT (id) DO NOTHING;")
        out.append("INSERT INTO public.manager_userprofile (user_id, show_comments, show_english_ingredients) "
                   f"SELECT {uid}, false, false WHERE NOT EXISTS "
                   f"(SELECT 1 FROM public.manager_userprofile WHERE user_id = {uid});")
    out += ["SELECT setval(pg_get_serial_sequence('public.auth_user', 'id'), (SELECT max(id) FROM public.auth_user));",
            "SELECT setval(pg_get_serial_sequence('public.manager_userprofile', 'id'), "
            "(SELECT max(id) FROM public.manager_userprofile));"]
    return out


def fixtures_sql() -> list[str]:
    """The reference tables of the state spec step 3 deploys, made as pg.emit makes a port's new table, and their
    rows; a column a row gives that the state spec lacks stops the snapshot."""
    import deploy  # noqa: PLC0415 - its App names the state spec step 3 deploys (step 2's latest and its step 1)
    from exoapp import pg  # noqa: PLC0415
    from exoapp import schema as S  # noqa: PLC0415

    spec_path, _, _ = deploy.App(HERE / "app.json").inputs()
    spec = S.load(spec_path)
    out = []
    for name, rows in FIXTURES.items():
        table = spec.table(name)
        if table is None:
            raise SystemExit(f"{spec_path}: no table {name} for the fixtures")
        have = {c.name: c for c in table.columns}
        missing = sorted({k for r in rows for k in r} - set(have))
        if missing:
            raise SystemExit(f"{spec_path}: {name} has no column {', '.join(missing)} that the fixtures give")
        q = f"public.{pg.ident(name)}"
        out += [pg.port_table_text(table, q), f"ALTER TABLE {q} OWNER TO {pg.ident(OWNER)};"]
        for r in rows:
            cols = ", ".join(pg.ident(k) for k in r)
            values = ", ".join(literal(v) + ("::jsonb" if have[k].type == "json" else "") for k, v in r.items())
            out.append(f"INSERT INTO {q} ({cols}) VALUES ({values});")
        out.append(f"SELECT setval(pg_get_serial_sequence('{q}', 'id'), (SELECT max(id) FROM {q}));")
    for name, rows in BASE_ROWS.items():  # tables the template has: rows only
        q = f"public.{pg.ident(name)}"
        for r in rows:
            cols = ", ".join(pg.ident(k) for k in r)
            values = ", ".join(literal(v) for v in r.values())
            out.append(f"INSERT INTO {q} ({cols}) VALUES ({values}) ON CONFLICT (id) DO NOTHING;")
        out.append(f"SELECT setval(pg_get_serial_sequence('{q}', 'id'), (SELECT max(id) FROM {q}));")
    return out


def snapshot(name: str) -> None:
    sql = accounts_sql() + fixtures_sql()  # built before the copy: a fixture that does not fit stops it early
    base("snapshot", name)
    psql(name, "SET client_encoding = 'UTF8';\nBEGIN;\n" + "\n".join(sql) + "\nCOMMIT;\n")
    print(f"{name}: accounts " + ", ".join(f"{u} {n}" for u, n in ACCOUNTS) + "; fixtures "
          + ", ".join(f"{t} ({len(r)})" for t, r in {**FIXTURES, **BASE_ROWS}.items()))


def in_use() -> list[str]:
    try:
        names = psql("postgres", "SELECT datname FROM pg_database;").split()
    except SystemExit:
        return []  # the server is down already
    users = [n for n in names if n not in KEEP]
    if wger_env.ssh(f"tmux has-session -t {BASE_SERVER} 2>/dev/null && echo yes || true").strip() == "yes":
        users.append(f"tmux {BASE_SERVER}")
    return users


def down() -> None:
    users = in_use()
    if users:
        print(f"wger 1.0's environment stays up: {', '.join(users)} use its server")
        return
    base("down")


def main(argv: list[str]) -> int:
    if argv[1:] == ["up"]:
        base("up")
    elif len(argv) == 3 and argv[1] == "snapshot" and argv[2].replace("_", "").isalnum():
        snapshot(argv[2])
    elif argv[1:] == ["down"]:
        down()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
