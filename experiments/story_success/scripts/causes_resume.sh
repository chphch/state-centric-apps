#!/usr/bin/env bash
# The failure causes (scripts/causes.py) of graded folders again after their grades changed (the place reader),
# answering an unchanged prompt from the earlier causes: each APP:COND:DATE is runs/<app>-<cond>-<date> under
# $STORY_SUCCESS_OUT. Run from this experiment folder on casablanca; with no argument, the 2026-12-02 folders.
#   bash scripts/causes_resume.sh immich:c1:20261201 immich:c2:20261201
set -eu -o pipefail
r=$STORY_SUCCESS_OUT/runs
if (($# == 0)); then
  set -- listenbrainz:c1:20261202old listenbrainz:c1:20261202new listenbrainz:c2:20261202 listenbrainz:c3:20261202 wger:c1:20261202 wger:c2:20261202 wger:c3:20261202
fi
failed=0
for spec in "$@"; do
  IFS=: read -r a c d <<< "$spec"
  dest=$r/$a-$c-$d
  set +e
  (
    set -e
    # The classifier validates the whole prompt hash; mismatched old rows are ignored.
    scratch=$dest/cause-retry-cache
    mkdir -p "$scratch"
    ln -sfn "$dest/grades.jsonl" "$scratch/grades.jsonl"
    if [[ ! -e $scratch/causes.jsonl ]]; then
      seeds=()
      for source in "$dest/causes.jsonl" "$r/$a-$c-20261201/causes.jsonl"; do
        if [[ -s $source ]]; then seeds+=("$source"); fi
      done
      if ((${#seeds[@]})); then
        jq -cs 'unique_by([.cid,.seed,.prompt_sha256])[]' "${seeds[@]}" > "$scratch/causes.jsonl"
      fi
    fi
    python3 -I - "$a" "$c" "$dest" "$scratch" "$STORY_SUCCESS_OUT/$a" > "$dest/causes-resume.log" 2>&1 <<'PY'
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path('scripts').resolve()))
import causes

app, cond, dest, scratch, root = sys.argv[1:]
dest, scratch, root = map(Path, (dest, scratch, root))
def rows(path):
    return {row['cid']: row for row in map(json.loads, path.read_text().splitlines())}

result = causes.run(app, cond, scratch, dest / 'input',
                    rows(root / 'requests/request_set.jsonl'), rows(root / cond / 'checks.jsonl'), 2)
current = dest / 'causes.jsonl'
backup = dest / 'causes.before-resume.jsonl'
if current.exists() and not backup.exists():
    shutil.copyfile(current, backup)
tmp = dest / 'causes.verified-part.jsonl'
tmp.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in result))
tmp.replace(current)
PY
  )
  rc=$?
  set -e
  if ((rc == 0)); then
    echo "$spec: $(tail -n 1 "$dest/causes-resume.log")"
  else
    echo "$spec: incomplete; see $dest/causes-resume.log"
    failed=1
  fi
done
exit "$failed"