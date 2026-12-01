#!/usr/bin/env bash
# run.py's grade-<app>-<cond> stages (story_grade.py with the answer-reading call, then causes.py) for every condition
# of the named apps at once, on the folders scripts/grade_casa.py prepare wrote, then each app's aggregate; on
# casablanca from a deployed copy (scripts/casa.py run NAME -- bash scripts/grade_all.sh ...).
#
#   bash scripts/grade_all.sh DATE [--provisional] APP ...
#
# Each condition's logs are grade.log and causes.log in $STORY_SUCCESS_OUT/runs/<app>-<cond>-<DATE>/.
set -uo pipefail
[ "$#" -ge 2 ] || { echo "usage: $0 DATE [--provisional] APP ..." >&2; exit 2; }
D=$1; shift
PROV=""
if [ "${1:-}" = "--provisional" ]; then PROV="--provisional"; shift; fi
O=$STORY_SUCCESS_OUT

field() { python3 -I -c "import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])" "$1" "$2"; }

grade() {
  local a=$1 c=$2
  local dest=$O/runs/$a-$c-$D
  local db base rc=0
  db=$(field "$dest/grading.json" grade_db) || return
  base=$(field "$dest/grading.json" base) || return
  python3 -I scripts/story_grade.py grade --app "$a" --cond "$c" --runs "$dest/input" \
    --requests "$O/$a/requests/request_set.jsonl" --checks "$O/$a/$c/checks.jsonl" \
    --outside-expected "$O/$a/$c/outside_expected.jsonl" --out "$dest" --judge --workers 8 \
    --admin "$HOME/.ss-grade/$a-$c.conninfo" --start-db "$db" --base "$base" > "$dest/grade.log" 2>&1 || rc=$?
  echo "grade $a $c rc=$rc $(tail -n 1 "$dest/grade.log")"
  [ "$rc" -eq 0 ] || return "$rc"
  python3 -I scripts/causes.py run --app "$a" --cond "$c" --out "$dest" --runs "$dest/input" \
    --requests "$O/$a/requests/request_set.jsonl" --checks "$O/$a/$c/checks.jsonl" --workers 4 \
    > "$dest/causes.log" 2>&1 || rc=$?
  echo "causes $a $c rc=$rc $(tail -n 1 "$dest/causes.log")"
  return "$rc"
}

pids=()
for a in "$@"; do
  for c in c1 c2 c3; do
    grade "$a" "$c" &
    pids+=("$!")
  done
done
failed=0
for pid in "${pids[@]}"; do
  wait "$pid" || failed=1
done
[ "$failed" -eq 0 ] || { echo "grading failed; aggregates were not updated" >&2; exit 1; }
for a in "$@"; do
  rc=0
  python3 -I scripts/story_aggregate.py aggregate --app "$a" --runs-dir "$O/runs" --date "$D" $PROV \
    --requests "$O/$a/requests/request_set.jsonl" --left-out "$O/$a/requests/left_out.jsonl" || rc=$?
  echo "aggregate $a rc=$rc"
  [ "$rc" -eq 0 ] || exit "$rc"
done
