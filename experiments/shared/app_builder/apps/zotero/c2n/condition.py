"""Experiment 1's condition 2 for Zotero since 2026-12-04 (../../../../../../REQUIREMENTS.md §평가 1a): the port of the first
release 1.0.0 extended by the stories Figure 2's red line counts at 3.0.8 (this folder), registered as
pgapp.CONDITIONS[("zotero", "c2")] by pgapp._load_condition2 from condition 3's entry.

What differs from condition 3's entry, all from this app's own state spec:
- The person's personal library. A user is known only by an id (me(), text), and the rows from before the extension, whose
  libraryID is NULL, are library 1, the profile owner's (zotero.libraries.libraryID). The deployment's profile is the person's
  (user 1), so once the app state is built the person has library 1 as the app's write (person_port); without it the
  person would read no library at all (zotero_library_readable).
- Another person's account. There is no table of users or usernames (condition 3 had zotero.users), so another person's
  account is a new user id with that person's personal library: a zotero.libraries row of type `user` with the next
  libraryID, as a user adds one (libraries.A2). With no username kept, an account is not looked up again (no lookup): a
  Writes object keeps each one it made by username.
"""
from __future__ import annotations

import dataclasses
from typing import Any

PERSON_LIBRARY = ('INSERT INTO public.libraries ("libraryID", "type", "userID") SELECT 1, \'user\', %s '
                  'WHERE NOT EXISTS (SELECT 1 FROM public.libraries WHERE "libraryID" = 1)',)


def account(c: Any, username: str, signup: dict[str, dict[str, Any]]) -> int:
    """A new Zotero person: the next free user id (the person is 1) and that user's personal library, written as the app
    writes, as the tables' owner."""
    uid = c.execute('SELECT greatest(coalesce(max("userID"::int), 0), 1) + 1 FROM public.libraries '
                    'WHERE "userID" ~ \'^[0-9]+$\'').fetchone()[0]
    lib = c.execute('SELECT greatest(coalesce(max("libraryID"), 0), 1) + 1 FROM public.libraries').fetchone()[0]
    c.execute('INSERT INTO public.libraries ("libraryID", "type", "userID") VALUES (%s, \'user\', %s)', [lib, str(uid)])
    return uid


def spec(c3: Any) -> Any:
    return dataclasses.replace(
        c3, app_json="apps/zotero/c2n/app.json",
        three="zotero_c2n/1.0.0-redline/step3/20261204-025439-deploy",
        template="zotero_c2n_start", snapshot="apps/zotero/c2n/pg_env.py",
        person_port=PERSON_LIBRARY, account=account, lookup=None)
