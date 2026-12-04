"""Condition 2 of experiment 1 for Immich (../../../../../REQUIREMENTS.md §평가 1a): Immich v1.6.0_10-dev's port
extended by the user stories Figure 2's red line counts at the half-way release (this folder's app.json), built as
condition 3's app is. pgapp._load_condition2 calls spec() with condition 3's entry: the two apps extend the same base
port on the same cluster and environment (pg_env.py), with the same accounts (deploy.users) and the same time zone
(UTC), so condition 3's account statements, the test accounts it cleans and its checks of the people, faces, photos and
places hold here as they are (this app's state spec has every table and column they name). What differs, from this
app's state spec (the step-3 run in THREE):

- settle: the upload processing each fact's upload queues here is assets.T2 (tag-image, detect-object, extract-exif)
  and assets.T4 (generate-thumbnails, detect-faces); detect-faces gives each new face a person as recognize_faces does,
  and a person's face picture queues generate-person-thumbnail (people.T3). Those are marked done, as condition 3's
  are (../../../../story_success/README.md §초기 상태). So is scan-library (libraries.T1, queued when the facts add a
  library): the facts give a library already scanned, its assets among the facts' rows; drained here, scan_library
  finds none of their files (the environment has no files) and moves all 19,655 to the trash (the first freeze,
  2026-12-04 13:42). The app has no immich.client_events. Its workflow runs wait
  with status `waiting` (assets.T9), not condition 3's `queued`; they are deleted for the reason condition 3's are.
- digest: a photo's description is assets.description here (immich.exif has none).
"""
from __future__ import annotations

import dataclasses

THREE = "immich_c2n/1.6.0_10-dev-redline/step3/20261204-174438-deploy"

SETTLE = (
    "UPDATE public.background_tasks SET status = 'completed', \"attemptsMade\" = 1 WHERE status = 'waiting' AND name IN "
    "('extract-exif', 'tag-image', 'detect-object', 'generate-thumbnails', 'detect-faces', 'recognize-faces', "
    "'generate-person-thumbnail', 'scan-library')",
    "DELETE FROM public.workflow_runs WHERE status = 'waiting'",
)
C3_DESCRIPTION = "(SELECT count(*) FROM public.exif WHERE coalesce(description, '') <> '')"
DESCRIPTION = "(SELECT count(*) FROM public.assets WHERE coalesce(description, '') <> '')"


def spec(c3):
    digest = tuple((title, sql.replace(C3_DESCRIPTION, DESCRIPTION)) for title, sql in c3.digest)
    if not any(DESCRIPTION in sql for _, sql in digest):
        raise SystemExit("apps/immich/c2n/condition.py: condition 3's digest no longer counts descriptions in exif")
    return dataclasses.replace(
        c3,
        app_json="apps/immich/c2n/app.json",
        three=THREE,
        template="ss_immich_c2_tmpl",
        snapshot="apps/immich/c2n/pg_env.py",
        settle=SETTLE,
        digest=digest,
    )
