#!/usr/bin/env bash
# Grade prepared folders runs/<app>-<cond>-<date> (scripts/grade_casa.py prepare made grading.json and input/), with
# the reader calls of the 20261201 grading copied in so an unchanged prompt is answered again (the place reader
# runs inside grade). Each argument is APP:COND:DATE; run from this folder on casablanca. Exits 1 when a
# secondary reader left a run undecided, even if grade returned 0.
#   bash scripts/grade_folders.sh immich:c1:20261203 immich:c2:20261203 immich:c3:20261203
set -eu -o pipefail
r=$STORY_SUCCESS_OUT/runs
redo() {
  local a=$1 c=$2 d=$3 src=$r/$1-$2-20261201 dest=$r/$1-$2-$3 fn db base
  for fn in grades_precision_calls.jsonl grades_extra_calls.jsonl grades_guess_calls.jsonl grades_judge_calls.jsonl grades_place_calls.jsonl; do
    if [[ -s $src/$fn && ! -e $dest/$fn ]]; then cp -n "$src/$fn" "$dest/$fn"; fi
  done
  db=$(jq -er .grade_db "$dest/grading.json")
  base=$(jq -er .base "$dest/grading.json")
  python3 -I scripts/story_grade.py grade --app "$a" --cond "$c" --runs "$dest/input" \
    --requests "$STORY_SUCCESS_OUT/$a/requests/request_set.jsonl" --checks "$STORY_SUCCESS_OUT/$a/$c/checks.jsonl" \
    --outside-expected "$STORY_SUCCESS_OUT/$a/$c/outside_expected.jsonl" --out "$dest" --judge --workers 4 \
    --admin "$HOME/.ss-grade/$a-$c.conninfo" --start-db "$db" --base "$base" > "$dest/grade-secondary.log" 2>&1
  grep -E '^(near|extra_changes|two_choice|judged|.*wait for the answer)' "$dest/grade-secondary.log" | sed "s/^/$a $c $d: /"
  # story_grade can keep the code verdict when a secondary reader fails.
  # Treat undelivered or unsettled decisions as incomplete even with RC=0.
  awk '
    /^(near|extra_changes|two_choice): / && $2 != $4 {bad=1}
    / wait for the answer judge/ {
      if ($0 !~ /; 0 wait for the answer judge/) bad=1
      seen++
    }
    END {exit (bad || seen != 1)}
  ' "$dest/grade-secondary.log"
}
pids=()
if (($# == 0)); then
  set -- listenbrainz:c1:20261202new wger:c3:20261202
fi
for spec in "$@"; do
  IFS=: read -r a c d <<< "$spec"
  redo "$a" "$c" "$d" &
  pids+=("$!")
done
failed=0
for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
exit "$failed"