#!/bin/bash
# The request materials of one app (README.md §사실의 표·요청·기대 결과), every model stage in run.py's order, from the
# facts table to the outside-service stand-in's expected rows. It stops at the first stage that ends with an error:
# the hand decisions the stages wait for (an either-or answer, a flagged expected result, a split gradable verdict, a
# disputed outside classification) are written to the files run.py's notes name, then this is started again and every
# finished round and call is skipped. STORY_SUCCESS_SET=pilot keeps the request stages to the app's 15 pilot stories.
#
#   scripts/casa.py run <app>-step3 -- bash scripts/step3.sh <app>
#   scripts/casa.py run <app>-pilot -- env STORY_SUCCESS_SET=pilot bash scripts/step3.sh <app>
# (scripts/casa.py deploy first; casa.py sets the output folder and the account tool.)
set -e
app="$1"
test -n "$app" || { echo "usage: step3.sh <app>"; exit 2; }
for stage in facts requests-draft requests-expected requests-answer-forms requests-outside requests-assemble \
             requests-gradable requests-readings requests-assemble requests-regrade requests-standin; do
  echo "== $stage-$app $(date '+%F %T')"
  python3 -I run.py run "$stage-$app"
done
echo "== step 3 of $app done $(date '+%F %T')"
