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


# the attachments the facts name by file (the 9 Kitchen inspiration photos they give only as a count)
NAMED_ATTACHMENTS = ("fig-tree-leaves", "garden-bed-layout", "home-insurance-scan", "kitchen-budget",
                     "permit-application", "plaza-markup", "receipt-hardware-2026-10-04", "receipt-hardware-2026-10-10",
                     "receipt-nursery-2026-09-27", "receipt-tile-2026-10-02", "Riverside-geotech-report",
                     "riverside-sketch", "screenshot-2026-10-12", "site-report-template")


def spec(c3: Any) -> Any:
    import pgapp  # noqa: PLC0415  (imported by pgapp after CONDITIONS is built)

    def mine(q: str) -> str:
        return q.replace("r.item_id", "r.note_id")

    tree = (("every notebook's parent notebook, when it has one, has its folders row",
             "SELECT f.id FROM public.folders f WHERE COALESCE(f.parent_id, '') <> '' AND NOT EXISTS "
             "(SELECT 1 FROM public.folders p WHERE p.id = f.parent_id) ORDER BY 1"),)
    # Added after the first insert (2026-12-04 09:50), which the check calls passed with two gaps condition 3's start
    # does not have: the narrative the facts give only as a word count (F163: 6,800 words) was skipped as "not given"
    # (README §초기 상태: a total is filled by a fixed rule), and every attachment was asked for by a file path alone,
    # which the server cannot read (the facts give no file), so all failed at the freeze and the start held none; this
    # app's attach requests take the bytes themselves (attach_requests.content). A check that only asked for bytes was
    # met by a fix that attached nothing, so the check names the attachments the facts give.
    gaps = (("the Riverside design narrative does not hold its 6,800 words (F163)",
             "SELECT n.title || ': ' || coalesce(array_length(regexp_split_to_array(trim(n.body), '\\s+'), 1), 0) "
             "|| ' words' FROM public.notes n WHERE n.title = 'Riverside design narrative' AND n.is_conflict = 0 AND "
             "coalesce(array_length(regexp_split_to_array(trim(n.body), '\\s+'), 1), 0) <> 6800"),
            ("an attachment the facts name is not a resource. The facts give no file, so an attach request needs its "
             "bytes (attach_requests.content); and while the facts go in, no server-side worker runs, so a request "
             "stays pending: what attach_file does for it (the resources row, the link appended to the note's body, "
             "the request done with its resource_id) is the app's own write, made with apis.app as the app makes it",
             "SELECT v.t FROM (VALUES " + ", ".join(f"('{t}')" for t in NAMED_ATTACHMENTS) + ") v(t) WHERE NOT EXISTS "
             "(SELECT 1 FROM public.resources r WHERE r.title = v.t) ORDER BY 1"),
            ("the Kitchen inspiration note does not link its 9 phone photos (F-row: attachments=9 phone photos)",
             "SELECT n.title || ': ' || count(r.id) || ' attachments' FROM public.notes n LEFT JOIN public.resources r "
             "ON n.body LIKE '%(:/' || r.id || ')%' WHERE n.title = 'Kitchen inspiration' GROUP BY n.id, n.title "
             "HAVING count(r.id) < 9"))
    integrity = (tuple((t, mine(q)) for t, q in pgapp.JOPLIN_INTEGRITY + pgapp.JOPLIN_TOTALS) + tree
                 + pgapp.JOPLIN_C3_KEYS_INTEGRITY + gaps)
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


THREE = "joplin_c2n/v0.10.65-redline/step3/20261204-025952-deploy"  # the step-3 run the experiment freezes
