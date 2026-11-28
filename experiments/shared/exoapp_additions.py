"""What the apps after Tasks.org need from ExoApp's generator (exoapp/), added without changing its files, which
hypotheses 1 and 2's pre-registrations froze (../archived/feature_coverage/freeze.py, ../archived/feature_expansion/pipeline/freeze.py).
Importing this module adds them to the loaded exoapp package; run as a script, it is exoapp/cli.py with them, from
the dataact folder:

    python3 -I experiments/shared/exoapp_additions.py <a command of exoapp/cli.py> ...

What it adds:
  - Stored time text with a space between the day and the time, 'YYYY-MM-DD HH:MM:SS' in the app's local time, as
    Laravel writes its timestamps (Firefly III: ../conversion/fireflyiii/results.md §형식 확인) and as MySQL's
    DATETIME reads. The frozen 'ISO 8601 text in local time' writes a 'T' there, and an app that compares the text
    in SQL ("date <= '2026-10-31 23:59:59'") would then order a written time after every time of that day. A state
    schema names the form as LOCAL_SPACE says, in a time column's type: `time (YYYY-MM-DD HH:MM:SS text in local
    time; moment)`; the name has no quote, so SQL names it as a plain string (exoapp_now('YYYY-MM-DD HH:MM:SS text
    in local time')). The format check lists it with the frozen forms, since the guide (state_schema/README.md) is
    an input hypotheses 1 and 2 already gave and stays as it is (../archived/new_app/README.md, 개발 agent). The frozen
    code already reads such text as local time; this module makes a write, 'now' (exoapp_now) and a day from today
    (exoapp_day) give it, the frozen local form's text with the space. A day alone stays 'YYYY-MM-DD'.

  - The signed-in account (../../REQUIREMENTS.md §평가, principle 7, @user 2026-11-02). A new app's state schema
    fills a column "from the signed-in account" or keeps each account's rows apart, as the guide's Access invites,
    and the frozen generator has no way to say who is signed in: such a fill had no SQL, a rule comparing owners
    refused every write, and one change's SQL took the email of the account running the generator from its own
    session (../archived/new_app/results.md §사전 등록). One account is signed in to every session; exoapp_user() is its id
    on every connection the layer opens (SIGNED_IN; a port gives the id its app keeps for the person, signed_in()).
    The SQL writers' conventions say so, with the id as a text for access predicates, which plain SQLite reads
    without the layer's functions; the example writers are told the id, so the rows of the person's own account
    carry it.

Nothing changes for the frozen forms: each function the module puts in place hands every other form to the frozen
one unchanged, and the frozen prompts get one sentence each. Standard library only.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the exoapp package is in this folder
from exoapp import basis, compiled, prompts, schema, timeforms

LOCAL_SPACE = "YYYY-MM-DD HH:MM:SS text in local time"
SPACED = {LOCAL_SPACE: timeforms.LOCAL_TEXT}  # each added form: the frozen form it is written like, with a space
FROZEN = {"from_local": timeforms._from_local, "now_value": timeforms.now_value, "day_value": timeforms.day_value,
          "register": timeforms.register, "conventions": prompts.conventions,
          "examples_prompt": prompts.examples_prompt}
SIGNED_IN = {"account": "account-1"}  # the id of the account signed in to every session (signed_in() sets another)
CONVENTION = ("- One account is signed in to every session, and exoapp_user() is its id: a column the app fills from "
              "the signed-in account\n  gets exoapp_user(), and a rule or an effect about the signed-in account's "
              "rows compares with exoapp_user().\n  An access predicate is read by plain SQLite, without the layer's "
              "functions, so there the signed-in\n  account is the text {account}.\n")
EXAMPLE_LINE = ("The signed-in account's id is {account}: a column the app fills from the signed-in account gets it, "
                "and the rows of other accounts have other ids.")


def _spaced(value: Any) -> Any:
    """The frozen form's text with a space for the 'T' between the day and the time."""
    return value.replace("T", " ", 1) if isinstance(value, str) else value


def _from_local(text: str, spec: dict[str, Any], zone: ZoneInfo) -> Any:
    base = SPACED.get(spec["form"])
    if base is None:
        return FROZEN["from_local"](text, spec, zone)
    return _spaced(FROZEN["from_local"](text, {**spec, "form": base}, zone))


def now_value(form: str, now_utc: str, zone: ZoneInfo) -> Any:
    base = SPACED.get(form)
    if base is None:
        return FROZEN["now_value"](form, now_utc, zone)
    return _spaced(FROZEN["now_value"](base, now_utc, zone))


def day_value(form: str, at: Any, days: Any, now_utc: str, zone: ZoneInfo) -> Any:
    base = SPACED.get(form)
    if base is None:
        return FROZEN["day_value"](form, at, days, now_utc, zone)
    return _spaced(FROZEN["day_value"](base, at, days, now_utc, zone))


def signed_in(account: str) -> None:
    """The account signed in to every session from now on: a port gives the id its app keeps for the person."""
    SIGNED_IN["account"] = account


def _account_text() -> str:
    """The signed-in account's id as SQL text."""
    return "'" + str(SIGNED_IN["account"]).replace("'", "''") + "'"


def register(con: Any, *, zone: ZoneInfo, now_utc: str, local: bool) -> None:
    """The frozen layer functions on `con`, and exoapp_user()."""
    FROZEN["register"](con, zone=zone, now_utc=now_utc, local=local)
    con.create_function("exoapp_user", 0, lambda: SIGNED_IN["account"], deterministic=True)


def conventions(schema_: Any = None) -> str:
    """The frozen SQL conventions with the sentence on the signed-in account, before the clock's prohibitions."""
    text = FROZEN["conventions"](schema_)
    anchor = "- Never use 'now', 'localtime'"
    if anchor not in text:
        raise RuntimeError("the frozen conventions no longer have the line the signed-in account goes before")
    return text.replace(anchor, CONVENTION.format(account=_account_text()) + anchor, 1)


def examples_prompt(*args: Any, **kwargs: Any) -> tuple[str, str]:
    """The frozen examples prompt with the signed-in account's id after the moment every write runs at."""
    prompt, system = FROZEN["examples_prompt"](*args, **kwargs)
    anchor = " local time.\n\n# The "
    if anchor not in prompt:
        raise RuntimeError("the frozen examples prompt no longer says when a write runs")
    return prompt.replace(anchor, " local time. " + EXAMPLE_LINE.format(account=_account_text()) + "\n\n# The ",
                          1), system


def read_file(repo: Path, tag: str | None, path: str) -> str | None:
    """basis.read_file, reading a file at a commit the way the frozen code reads a file on disk: undecodable bytes
    become U+FFFD. Old releases hold files that are not UTF-8 (Grocy v0.1.0, a 0xfc byte), and the frozen read
    stopped the basis check at the first one. A UTF-8 file reads the same either way."""
    if tag is None:
        p = Path(repo) / path
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
    res = subprocess.run(["git", "-C", str(repo), "show", f"{tag}:{path}"], capture_output=True, check=False)
    return res.stdout.decode("utf-8", errors="replace") if res.returncode == 0 else None


def install() -> None:
    """Put the additions in the loaded exoapp package (once each): the forms in the lists the schema checks a time
    column against and compiled.py checks exoapp_now's and exoapp_day's form against, and the functions above in
    timeforms, which the layer's SQL functions and the generator call by name; exoapp_user() in the function the
    layer registers its SQL functions with and in the list of the layer's own functions (the lint keeps them out
    of access predicates), and the two prompts' sentences."""
    if LOCAL_SPACE not in timeforms.FORMS:
        timeforms.FORMS = (*timeforms.FORMS, *SPACED)
        schema.FORMS = compiled.FORMS = timeforms.FORMS
        timeforms._from_local, timeforms.now_value, timeforms.day_value = _from_local, now_value, day_value
    basis.read_file = read_file
    if "exoapp_user" not in timeforms.FUNCTIONS:
        timeforms.register = register
        timeforms.FUNCTIONS = compiled.LAYER_FUNCTIONS = (*timeforms.FUNCTIONS, "exoapp_user")
        prompts.conventions, prompts.examples_prompt = conventions, examples_prompt


install()

if __name__ == "__main__":
    from exoapp import cli

    sys.exit(cli.main())
