#!/bin/bash
# Stage an app's agent runs named by a run spec (b200_app_workload.sh reads it): stage_b200.sh with the staged paths
# taken from the spec's "stage" field instead of fixed to hypothesis 1's Tasks.org. Run on macmini:
#
#     bash stage_app.sh <run spec, from experiments/>                  # on b200; last line: the staged folder
#     HOST=casablanca bash stage_app.sh <run spec, from experiments/>  # a smoke test with the fake model
#
# Into ${SCR} on the host: dataact-<commit>/, dataact HEAD's committed files at their repo paths (git archive of the
# spec's "stage" paths, which are from experiments/, and the spec itself), COMMIT, and .venv with runner.py's
# dependencies from its script header (b200: its system Python 3.12; casablanca: uv's Python 3.12). One folder per
# commit, never rewritten, so a running job keeps reading its own code while a newer commit is staged. A spec whose
# api_server is tasks-org also needs the Tasks.org build and libfaketime that stage_b200.sh stages into the same
# ${SCR} on b200, so this script refuses it elsewhere. Refuses when a staged path has uncommitted changes.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(git -C "${HERE}" rev-parse --show-toplevel)"
SPEC_REL="${1:?usage: stage_app.sh <run spec, from experiments/>}"
HOST="${HOST:-b200}"
case "${HOST}" in
  b200) SCR="${SCR:-/NHNHOME/WORKSPACE/26moe001_A/hyunwoo/scratch/tasksorg}"; PYTHON=/usr/bin/python3.12 ;;
  casablanca) SCR="${SCR:-work/dataact-apps}"; PYTHON=3.12 ;;
  *) echo "[stage] HOST is b200 or casablanca, not ${HOST}" >&2; exit 2 ;;
esac
on_host() { ssh -o BatchMode=yes -o ServerAliveInterval=30 "${HOST}" "$@"; }

COMMIT="$(git -C "${REPO}" rev-parse HEAD)"
STAGE="${SCR}/dataact-${COMMIT:0:12}"
# The spec's paths, one per line (bash 3.2 has no mapfile); a spec that cannot be read gives none.
PATHS=()
NEEDS_TASKS_ORG=0
while IFS= read -r line; do
  if [ "${line}" = TASKS_ORG ]; then NEEDS_TASKS_ORG=1; else PATHS+=("${line}"); fi
done < <(python3 - "${REPO}/experiments" "${SPEC_REL}" <<'PY'
import json, sys
from pathlib import Path
exp, rel = Path(sys.argv[1]), sys.argv[2]
spec = json.loads((exp / rel).read_text())
if "stage" not in spec:
    sys.exit(f"[stage] {rel} names no paths to stage (its 'stage' field)")
for path in [rel, *spec["stage"]]:
    print(f"experiments/{path}")
if spec.get("api_server") == "tasks-org":
    print("TASKS_ORG")
PY
)
[ "${#PATHS[@]}" -gt 1 ] || { echo "[stage] could not read the paths of ${SPEC_REL}" >&2; exit 2; }
if [ "${NEEDS_TASKS_ORG}" = 1 ]; then
  [ "${HOST}" = b200 ] || { echo "[stage] the spec runs Tasks.org's MCP server, staged on b200 by stage_b200.sh" >&2; exit 2; }
  on_host "test -x '${SCR}/tasks-org/bin/tasks-org' && test -f '${SCR}/libfaketime/src/libfaketime.so.1'" \
    || { echo "[stage] no Tasks.org build or libfaketime in ${SCR}; run stage_b200.sh first" >&2; exit 2; }
fi

dirty="$(git -C "${REPO}" status --porcelain -- "${PATHS[@]}")"
if [ -n "${dirty}" ]; then
  printf '%s\n' "${dirty}" >&2
  echo "[stage] uncommitted changes in the staged paths; commit them first" >&2
  exit 2
fi

# Code and data, unpacked beside the target and renamed into place, so a half-sent copy never looks staged.
if on_host "test -f '${STAGE}/COMMIT'"; then
  echo "[stage] ${STAGE} is already staged"
else
  git -C "${REPO}" archive --format=tar "${COMMIT}" -- "${PATHS[@]}" \
    | on_host "set -e; t='${STAGE}.part'; rm -rf \"\$t\"; mkdir -p \"\$t\"; tar -xf - -C \"\$t\"; echo ${COMMIT} > \"\$t/COMMIT\"; mv -T \"\$t\" '${STAGE}'"
fi

# runner.py's dependencies (freezegun), from its PEP 723 header.
on_host "set -e; cd '${STAGE}'; export PATH=\"\$HOME/.local/bin:\$PATH\"  # uv, which a non-login ssh shell does not see
  [ -x .venv/bin/python ] || uv venv -q --python '${PYTHON}' .venv
  uv export -q --script experiments/shared/eval/runner.py --no-hashes --no-header -o .venv/requirements.txt
  uv pip install -q --python .venv/bin/python -r .venv/requirements.txt
  .venv/bin/python -I -c 'import freezegun, sqlite3, sys; print(\"[stage] python\", sys.version.split()[0], \"sqlite\", sqlite3.sqlite_version, \"freezegun\", freezegun.__version__)'"
echo "[stage] commit $(on_host "cat '${STAGE}/COMMIT'") on ${HOST}"
echo "${STAGE}"
