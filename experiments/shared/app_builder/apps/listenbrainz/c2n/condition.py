"""Condition 2 of experiment 1 for ListenBrainz (../../../../../REQUIREMENTS.md §평가 1a): the port of ListenBrainz
v-2017-07-27 extended by the user stories Figure 2's red line counts at the half-way release (this folder's app.json),
built as condition 3's app is. pgapp._load_condition2 calls spec() with condition 3's entry: the two apps extend the same
base port on the same cluster, and their environments (pg_env.py) make the same people (the person `listener`, user 1,
and the test listeners alice to erin), so the person's account, the test accounts to clean, the sign-up row, the
lookups and the listening totals over public.listens stay condition 3's.

What changes besides the app, its step-3 run and its template: the catalogue check. Both apps keep the app's own copy
of the MusicBrainz recordings it uses; condition 3 in public.musicbrainz_recording, this app in public.mb_recording, and
the columns that point at a recording are named recording_mbid here (condition 3's playlist tracks name it mbid). The
integrity checks that every recording these tables point at has its catalogue row, as condition 3's do for its tables,
besides the listening totals.

The app: step 4 ran one round (REQUIREMENTS.md §평가 1a, the user's decision of 2026-12-04 08:21 to stop it after one
round) on step-3 run 20261204-013928-deploy: 348 of 441 criteria and 100 of 154 stories passed (step4/20261204-080653-run,
after 20261204-025135-run; triage 20261204-080730-triage). By the user's decision of 08:23, two causes that triage found
were then fixed without running step 4 again: the app-set columns a user's insert left empty (created, and a new
import's status and progress), and the MusicBrainz catalogue the stories read (step1/20261204-081340-findings with
answers 31 and 32 at 20261204-083329-answer, step2/20261204-083739-all, step 3 at THREE).
"""
from __future__ import annotations

import dataclasses

THREE = "listenbrainz_c2n/v-2017-07-27-redline/step3/20261204-084557-deploy"
# the tables whose rows point at a MusicBrainz recording, as condition 3's LB_C3_CATALOGUE lists them for its own
CATALOGUE = [("public.playlist_recording", "recording_mbid"), ("public.pinned_recording", "recording_mbid"),
             ("public.recording_feedback", "recording_mbid"), ("public.recommendation_feedback", "recording_mbid")]


def spec(c3):
    import pgapp  # noqa: PLC0415 - loaded once CONDITIONS is built (pgapp._load_condition2)
    return dataclasses.replace(
        c3,
        app_json="apps/listenbrainz/c2n/app.json",
        three=THREE,
        template="lb_c2n_start",
        snapshot="apps/listenbrainz/c2n/pg_env.py",
        integrity=pgapp._catalogue(CATALOGUE, "public.mb_recording") + pgapp.LB_C3_TOTALS,  # noqa: SLF001
    )
