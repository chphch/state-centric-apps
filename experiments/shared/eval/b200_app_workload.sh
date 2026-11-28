#!/bin/bash
# An app's agent runs behind a model server (b200_app_job.sh starts it), as a run spec names them:
#
#     b200_app_workload.sh <port> <served model name> <run tag> <run spec, from experiments/>
#
# b200_workload.sh with what it fixes to hypothesis 1's Tasks.org taken from the spec, a JSON object:
#   app           the app module's folder (runner.py --app)
#   env           variables the app module reads, each a path from experiments/ (exported as absolute paths)
#   requests      the request set (runner.py --requests)
#   arms          the arms it runs by default (ARMS overrides), comma-separated
#   prereg        the pre-registration list the staged files must match (sha256sum -c)
#   seeds         the aggregation plan whose "seeds" every request runs with (SEEDS overrides)
#   prompt_check  the command, from experiments/, that exits 1 when an arm's prompt is not what its data gives;
#                 {arm} is replaced by each arm it runs
#   api_server    "tasks-org" when an arm starts Tasks.org's MCP server (it needs the staged build and libfaketime)
#   stage         the paths, from experiments/, that stage_app.sh sends (the spec itself goes too)
# 1. checks the pre-registration and each arm's prompt; 2. runs each arm on every request the request set keeps,
# with every seed, the arms at the same time against the one model server; 3. runs an arm again while its planned
# runs are missing (runner.py skips what is done), at most three passes in all, and fails if any is still missing.
# A model server that stops answering ends the workload. Each arm's lines start with [<arm>].
# Settings (b200_app_job.sh passes them; values may be comma-separated): WORKERS runs at once per arm (default 16),
# ARMS, SEEDS, ONLY (request cids), MCP_PORT (the first MCP server port, default 20000; pass k starts 2000k higher),
# DRAFT=1 (a layer from a build not yet frozen: EXOAPP_DRAFT=1 for the prompt check and the runs).
# Without a model: FAKE_MODEL_DIR=<folder with <arm>.json> replays those assistant texts (runner.py --fake-model).
# Out: ${SCR}/out/<run tag>/<arm>/<cid>/seed<n>/ (run.json, start.db, and server/ or tables.db, which grade.py
# reads), COMMIT (a run tag holds one commit's runs), workload.log (each invocation's settings and the spec).
set -euo pipefail

PORT="$1"
MODEL="$2"
TAG="$3"
SPEC_REL="$4"
STAGE="$(cd "$(dirname "$(realpath "$0")")/../../.." && pwd)"   # <scratch>/dataact-<commit>, stage_b200.sh
SCR="$(dirname "${STAGE}")"
EXP="${STAGE}/experiments"
PY="${STAGE}/.venv/bin/python"
SPEC="${EXP}/${SPEC_REL}"
[ -f "${SPEC}" ] || { echo "[workload] no run spec ${SPEC}" >&2; exit 2; }
# The spec's fields, one KEY=VALUE line each (paths made absolute from experiments/); the env lines are exported.
spec_lines="$("${PY}" -I - "${SPEC}" "${EXP}" <<'PY'
import json, sys
from pathlib import Path
spec, exp = json.load(open(sys.argv[1])), Path(sys.argv[2])
unknown = set(spec) - {"app", "env", "requests", "arms", "prereg", "seeds", "prompt_check", "api_server", "stage"}
if unknown:
    sys.exit(f"[workload] the run spec has fields it does not know: {sorted(unknown)}")
for key in ("app", "requests", "prereg", "seeds"):
    print(f"SPEC_{key.upper()}={exp / spec[key]}")
print(f"SPEC_ARMS={spec.get('arms', '')}")
print(f"SPEC_API_SERVER={spec.get('api_server', '')}")
print("SPEC_PROMPT_CHECK=" + "\x1f".join(spec["prompt_check"]))
for name, path in (spec.get("env") or {}).items():
    print(f"ENV_{name}={exp / path}")
PY
)"
while IFS= read -r line; do
  key="${line%%=*}" value="${line#*=}"
  case "${key}" in
    ENV_*) export "${key#ENV_}=${value}" ;;
    SPEC_*) printf -v "${key}" '%s' "${value}" ;;
  esac
done <<< "${spec_lines}"
APPDIR="${SPEC_APP}"
REQUESTS="${SPEC_REQUESTS}"
OUT="${SCR}/out/${TAG}"
WORKERS="${WORKERS:-16}"
ARMS="${ARMS:-${SPEC_ARMS}}"; ARMS="${ARMS//,/ }"
[ -n "${ARMS}" ] || { echo "[workload] no arms: the spec names none and ARMS is unset" >&2; exit 2; }
ONLY="${ONLY:-}"; ONLY="${ONLY//,/ }"
MCP_PORT="${MCP_PORT:-20000}"
if [ "${SPEC_API_SERVER}" = tasks-org ]; then
  export APP="${SCR}/tasks-org" FAKETIME_LIB="${SCR}/libfaketime/src/libfaketime.so.1"
fi
export TASKSORG_LAYER="${TASKSORG_LAYER:-generated}"
if [ "${DRAFT:-0}" = 1 ]; then export EXOAPP_DRAFT=1; fi
# Temporary folders on the workspace: b200's /tmp is noexec, and the MCP server loads its native SQLite from one.
export TMPDIR="${SCR}/tmp"
mkdir -p "${TMPDIR}" "${OUT}"

[ -x "${PY}" ] || { echo "[workload] no ${PY}; run stage_b200.sh" >&2; exit 2; }
if [ "${SPEC_API_SERVER}" = tasks-org ]; then
  [ -x "${APP}/bin/tasks-org" ] || { echo "[workload] no ${APP}/bin/tasks-org; run stage_b200.sh" >&2; exit 2; }
  [ -f "${FAKETIME_LIB}" ] || { echo "[workload] no ${FAKETIME_LIB}; run stage_b200.sh" >&2; exit 2; }
fi
# runner.py imports freezegun only inside the agent's code block, so without it every block fails as the
# agent's own error and the runs look like an agent that never succeeds.
"${PY}" -I -c 'import freezegun'
# The pre-registration's fingerprints: what the runs read must be what was frozen before any agent ran.
(cd "${STAGE}" && sha256sum -c --quiet --ignore-missing "${SPEC_PREREG}") \
  || { echo "[workload] a staged file differs from the pre-registration" >&2; exit 2; }
SEEDS="${SEEDS:-$("${PY}" -I -c 'import json, sys; print(*json.load(open(sys.argv[1]))["seeds"])' \
                   "${SPEC_SEEDS}")}"
SEEDS="${SEEDS//,/ }"
read -ra seeds <<< "${SEEDS}"
read -ra only <<< "${ONLY}"

if [ -f "${OUT}/COMMIT" ] && ! cmp -s "${STAGE}/COMMIT" "${OUT}/COMMIT"; then
  echo "[workload] ${OUT} holds runs of commit $(cat "${OUT}/COMMIT"); use a new run tag" >&2
  exit 2
fi
cp "${STAGE}/COMMIT" "${OUT}/COMMIT"
versions="$("${PY}" -I -c 'import freezegun, sqlite3, sys; print("python", sys.version.split()[0], "sqlite", sqlite3.sqlite_version, "freezegun", freezegun.__version__)')"
echo "$(date -u +%FT%TZ) spec=${SPEC_REL} model=${MODEL} workers=${WORKERS} arms=${ARMS} seeds=${SEEDS} only=${ONLY:-all} fake=${FAKE_MODEL_DIR:-no} layer=${TASKSORG_LAYER} draft=${EXOAPP_DRAFT:-no} ${versions}" >> "${OUT}/workload.log"

IFS=$'\x1f' read -ra prompt_check <<< "${SPEC_PROMPT_CHECK}"
for arm in ${ARMS}; do
  cmd=("${prompt_check[@]//\{arm\}/${arm}}")
  (cd "${EXP}" && "${PY}" -I "${cmd[@]}")
done

missing() {  # how many planned runs of arm $1 have no run.json yet (runner.py's own choice of requests)
  "${PY}" -I - "${REQUESTS}" "${OUT}/$1" "${ONLY}" "${seeds[@]}" <<'PY'
import json
import sys
from pathlib import Path

requests, out, only, seeds = sys.argv[1], Path(sys.argv[2]), set(sys.argv[3].split()), sys.argv[4:]
rows = [json.loads(line) for line in open(requests) if line.strip()]
print(sum(1 for r in rows if not r.get("excluded") and (not only or r["cid"] in only)
          for s in seeds if not (out / r["cid"] / f"seed{s}" / "run.json").exists()))
PY
}

common=(--app "${APPDIR}" --requests "${REQUESTS}" --out "${OUT}" --model-url "http://localhost:${PORT}/v1"
        --model "${MODEL}" --workers "${WORKERS}" --seeds "${seeds[@]}")
[ -n "${ONLY}" ] && common+=(--only "${only[@]}")
run_arm() {  # every pass of arm $1; 3 when the model server stops answering
  local arm="$1" pass left
  local extra=()
  [ -n "${FAKE_MODEL_DIR:-}" ] && extra=(--fake-model "${FAKE_MODEL_DIR}/${arm}.json")
  for pass in 0 1 2; do
    left="$(missing "${arm}")"
    [ "${left}" -eq 0 ] && return 0
    if [ -z "${FAKE_MODEL_DIR:-}" ] && ! curl -sf -m 10 "http://localhost:${PORT}/health" > /dev/null; then
      echo "[workload] the model server does not answer; stopping with ${left} ${arm} runs left" >&2
      return 3
    fi
    echo "[workload] ${arm} pass $((pass + 1)): ${left} runs to do"
    "${PY}" -I "${EXP}/shared/eval/runner.py" --arm "${arm}" --port $((MCP_PORT + 2000 * pass)) "${common[@]}" \
      "${extra[@]}" || echo "[workload] ${arm} pass $((pass + 1)): runner.py exited $?" >&2
  done
}

# Only the API arm starts MCP servers, so the arms share no port. The subshell waits for its sed, and pipefail
# gives it run_arm's status.
pids=()
for arm in ${ARMS}; do
  ( run_arm "${arm}" 2>&1 | sed -u "s/^/[${arm}] /" ) &
  pids+=("$!")
done
status=0
for pid in "${pids[@]}"; do
  rc=0
  wait "${pid}" || rc=$?
  if [ "${rc}" -eq 3 ]; then status=3; fi
done

for arm in ${ARMS}; do
  left="$(missing "${arm}")"
  echo "[workload] ${arm}: $(find "${OUT}/${arm}" -name run.json | wc -l) runs written, ${left} planned runs missing"
  [ "${left}" -eq 0 ] || [ "${status}" -eq 3 ] || status=1
done
exit "${status}"
