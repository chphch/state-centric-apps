"""Experiment 1's condition 2 for wger (../../../../../story_success/scripts/pgapp.py _load_condition2; REQUIREMENTS.md
§평가 1a): wger 1.0's port extended by the user stories Figure 2's red line supports at 2.0 (wger_c2n, this folder),
built as condition 3's wger_c3 is. Its entry is condition 3's with this app's app.json, step-3 run and template: the
rest of condition 3's entry names only tables of the 1.0 port both apps extend (the smoke workout the 1.0 environment
gives the person, the deployment's test accounts second to fifth that this app's pg_env.py makes too, the person's
profile row in manager_userprofile, auth_user)."""
from __future__ import annotations

import dataclasses

THREE = "wger_c2n/1.0-redline/step3/20261204-080958-deploy"


def spec(c3):
    return dataclasses.replace(c3, app_json="apps/wger/c2n/app.json", three=THREE, template="wger_c2n_start")
