"""Joplin's condition 2 since 2026-12-04 (../../../../../../REQUIREMENTS.md §평가 1a): the v0.10.65 port extended by the
50 stories Figure 2's red line counts at v1.4.10 (this folder), registered with the first experiment by
../../../../../story_success/scripts/pgapp.py _load_condition2, which calls spec() with condition 3's entry.

It runs on condition 3's cluster (the v0.10.65 environment, jp010-db) and starts, as condition 3 does, from a snapshot
of the environment's baseline database (the blank profile's rows): no accounts, nothing to clean or register. What
differs from condition 3 is this app's own tables:
- integrity: the checks every Joplin start runs (a note's notebook exists, ids, times) and the facts' totals, with
  saved versions naming their note by note_id (as in condition 3), plus the notebook tree (folders.parent_id, which
  condition 3 does not have) and the three master keys of the encryption facts;
- digest: notes per notebook and tag, to-dos, saved versions, the change history and the master keys; this app has no
  encryption_applied column, so the encrypted-item counts of condition 3's digest are left out;
- no settle: this app has no plugin event queue; the server-side queues (a geolocation lookup per added note) are run
  by the freeze's drains, as many rounds as condition 3 needed for the same facts;
- no finish: condition 3's master-key step writes its encryption request table, which this app does not have; here the
  user's writes make a key (settings.T2, or a master_keys row the user adds), so the insert code makes the keys itself.
"""
from __future__ import annotations

import dataclasses
from typing import Any


def spec(c3: Any) -> Any:
    import pgapp  # noqa: PLC0415  (imported by pgapp after CONDITIONS is built)

    def mine(q: str) -> str:
        return q.replace("r.item_id", "r.note_id")

    tree = (("every notebook's parent notebook, when it has one, has its folders row",
             "SELECT f.id FROM public.folders f WHERE COALESCE(f.parent_id, '') <> '' AND NOT EXISTS "
             "(SELECT 1 FROM public.folders p WHERE p.id = f.parent_id) ORDER BY 1"),)
    integrity = (tuple((t, mine(q)) for t, q in pgapp.JOPLIN_INTEGRITY + pgapp.JOPLIN_TOTALS) + tree
                 + pgapp.JOPLIN_C3_KEYS_INTEGRITY)
    digest = pgapp.JOPLIN_DIGEST + (
        ("notes with saved versions, and how many (the history the app keeps: revisions)",
         "SELECT n.title, count(r.id) FROM public.notes n JOIN public.revisions r ON r.note_id = n.id GROUP BY n.id, "
         "n.title HAVING count(r.id) > 1 ORDER BY 2 DESC, 1"),
        ("rows of the change history (item_changes) and the earliest time in it",
         "SELECT count(*), to_char(to_timestamp(min(created_time) / 1000.0) AT TIME ZONE 'America/Los_Angeles', "
         "'YYYY-MM-DD HH24:MI') FROM public.item_changes"),
        ("master keys, and the encryption settings",
         "SELECT 'master_keys', count(*)::text FROM public.master_keys UNION ALL SELECT \"key\", value FROM "
         "public.settings WHERE \"key\" IN ('encryption.enabled', 'encryption.activeMasterKeyId') ORDER BY 1"),
        ("notebooks in the trash and notes in the trash",
         "SELECT 'folders', count(*) FROM public.folders WHERE COALESCE(deleted_time, 0) <> 0 UNION ALL "
         "SELECT 'notes', count(*) FROM public.notes WHERE COALESCE(deleted_time, 0) <> 0"),
    )
    return dataclasses.replace(
        c3, app_json="apps/joplin/c2n/app.json", three=THREE, template="joplin_c2n_start",
        snapshot="apps/joplin/c2n/pg_env.py", integrity=integrity, digest=digest, settle=(), finish=None,
        drain_rounds=60)


THREE = "joplin_c2n/v0.10.65-redline/step3/20261204-011003-deploy"  # the step-3 run the experiment freezes
