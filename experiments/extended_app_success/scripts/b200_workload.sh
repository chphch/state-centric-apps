#!/bin/bash
# This experiment's agent runs behind a model server (b200_job.sh beside this file starts it):
#
#     b200_workload.sh <port> <served model name> <run tag> <run spec, from experiments/>
#
# A copy of ../../shared/eval/b200_app_workload.sh, which runs shared/eval/runner.py --arm <arm> --app <app module>
# and cannot run this experiment's runner (runner.py here: a version folder, no arms, no virtual users); shared/ is
# frozen by other experiments' pre-registrations, so the copy is here. What differs: one arm (exoapp) and no MCP
# server; the spec's fields are
#   version       the version's folder (runner.py --version), from experiments/
#   requests      the request set (runner.py --requests)
#   prereg        the pre-registration list the staged files must match (sha256sum -c); needed unless FAKE_MODEL_DIR
#   seeds         the aggregation plan whose "seeds" every request runs with (SEEDS overrides)
#   user_name     optional: runner.py --user-name
#   stage         the paths, from experiments/, that ../../shared/eval/stage_app.sh sends (the spec itself goes too)
# 1. checks the pre-registration and that the version's library loads (libapp.py check); 2. runs every request the
# request set keeps with every seed; 3. runs again while planned runs are missing (runner.py skips what is done), at
# most three passes, and fails if any is still missing. A model server that stops answering ends the workload.
# Settings (b200_job.sh passes them; values may be comma-separated): WORKERS (default 16), SEEDS, ONLY (request cids).
# Without a model: FAKE_MODEL_DIR=<folder with exoapp.json> replays those assistant texts (runner.py --fake-model).
# Out: ${SCR}/out/<run tag>/exoapp/<cid>/seed<n>/ (run.json, start.db, tables.db), COMMIT, workload.log.
set -euo pipefail

PORT="$1"
MODEL="$2"
TAG="$3"
SPEC_REL="$4"
STAGE="$(cd "$(dirname "$(realpath "$0")")/../../.." && pwd)"   # <scratch>/dataact-<commit>
SCR="$(dirname "${STAGE}")"
EXP="${STAGE}/experiments"
PY="${STAGE}/.venv/bin/python"
SPEC="${EXP}/${SPEC_REL}"
[ -f "${SPEC}" ] || { echo "[workload] no run spec ${SPEC}" >&2; exit 2; }
spec_lines="$("${PY}" -I - "${SPEC}" "${EXP}" <<'PY'
import json, sys
from pathlib import Path
spec, exp = json.load(open(sys.argv[1])), Path(sys.argv[2])
unknown = set(spec) - {"version", "requests", "prereg", "seeds", "user_name", "stage"}
if unknown:
    sys.exit(f"[workload] the run spec has fields it does not know: {sorted(unknown)}")
for key in ("version", "requests", "seeds"):
    print(f"SPEC_{key.upper()}={exp / spec[key]}")
print(f"SPEC_PREREG={exp / spec['prereg'] if spec.get('prereg') else ''}")
print(f"SPEC_USER_NAME={spec.get('user_name') or ''}")
PY
)"
while IFS= read -r line; do
  printf -v "${line%%=*}" '%s' "${line#*=}"
done <<< "${spec_lines}"
OUT="${SCR}/out/${TAG}"
WORKERS="${WORKERS:-16}"
ONLY="${ONLY:-}"; ONLY="${ONLY//,/ }"
export TMPDIR="${SCR}/tmp"   # b200's /tmp is noexec
mkdir -p "${TMPDIR}" "${OUT}"

[ -x "${PY}" ] || { echo "[workload] no ${PY}; run stage_app.sh" >&2; exit 2; }
"${PY}" -I -c 'import freezegun'
if [ -n "${SPEC_PREREG}" ]; then
  (cd "${STAGE}" && sha256sum -c --quiet --ignore-missing "${SPEC_PREREG}") \
    || { echo "[workload] a staged file differs from the pre-registration" >&2; exit 2; }
elif [ -z "${FAKE_MODEL_DIR:-}" ]; then
  echo "[workload] the spec names no pre-registration: only a fake-model run may go without one" >&2; exit 2
else
  echo "[workload] WARN: no pre-registration checked (a fake-model run)"
fi
"${PY}" -I "${EXP}/extended_app_success/scripts/libapp.py" check "${SPEC_VERSION}"
SEEDS="${SEEDS:-$("${PY}" -I -c 'import json, sys; print(*json.load(open(sys.argv[1]))["seeds"])' "${SPEC_SEEDS}")}"
SEEDS="${SEEDS//,/ }"
read -ra seeds <<< "${SEEDS}"
read -ra only <<< "${ONLY}"

if [ -f "${OUT}/COMMIT" ] && ! cmp -s "${STAGE}/COMMIT" "${OUT}/COMMIT"; then
  echo "[workload] ${OUT} holds runs of commit $(cat "${OUT}/COMMIT"); use a new run tag" >&2
  exit 2
fi
cp "${STAGE}/COMMIT" "${OUT}/COMMIT"
versions="$("${PY}" -I -c 'import freezegun, sqlite3, sys; print("python", sys.version.split()[0], "sqlite", sqlite3.sqlite_version, "freezegun", freezegun.__version__)')"
echo "$(date -u +%FT%TZ) spec=${SPEC_REL} model=${MODEL} workers=${WORKERS} seeds=${SEEDS} only=${ONLY:-all} fake=${FAKE_MODEL_DIR:-no} ${versions}" >> "${OUT}/workload.log"

missing() {  # how many planned runs have no run.json yet (runner.py's own choice of requests)
  "${PY}" -I - "${SPEC_REQUESTS}" "${OUT}/exoapp" "${ONLY}" "${seeds[@]}" <<'PY'
import json
import sys
from pathlib import Path

requests, out, only, seeds = sys.argv[1], Path(sys.argv[2]), set(sys.argv[3].split()), sys.argv[4:]
rows = [json.loads(line) for line in open(requests) if line.strip()]
print(sum(1 for r in rows if not r.get("excluded") and (not only or r["cid"] in only)
          for s in seeds if not (out / r["cid"] / f"seed{s}" / "run.json").exists()))
PY
}

args=(--version "${SPEC_VERSION}" --requests "${SPEC_REQUESTS}" --out "${OUT}" --model-url "http://localhost:${PORT}/v1"
      --model "${MODEL}" --workers "${WORKERS}" --seeds "${seeds[@]}")
[ -n "${ONLY}" ] && args+=(--only "${only[@]}")
[ -n "${SPEC_USER_NAME}" ] && args+=(--user-name "${SPEC_USER_NAME}")
[ -n "${FAKE_MODEL_DIR:-}" ] && args+=(--fake-model "${FAKE_MODEL_DIR}/exoapp.json")
status=0
for pass in 0 1 2; do
  left="$(missing)"
  [ "${left}" -eq 0 ] && break
  if [ -z "${FAKE_MODEL_DIR:-}" ] && ! curl -sf -m 10 "http://localhost:${PORT}/health" > /dev/null; then
    echo "[workload] the model server does not answer; stopping with ${left} runs left" >&2
    status=3
    break
  fi
  echo "[workload] pass $((pass + 1)): ${left} runs to do"
  "${PY}" -I "${EXP}/extended_app_success/scripts/runner.py" "${args[@]}" \
    || echo "[workload] pass $((pass + 1)): runner.py exited $?" >&2
done
left="$(missing)"
echo "[workload] $(find "${OUT}/exoapp" -name run.json | wc -l) runs written, ${left} planned runs missing"
[ "${left}" -eq 0 ] || [ "${status}" -eq 3 ] || status=1
exit "${status}"
