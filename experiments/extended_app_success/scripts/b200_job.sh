#!/bin/bash
# One b200 queue job for this experiment's agent runs named by a run spec (b200_workload.sh beside this file reads it).
# A copy of ../../shared/eval/b200_app_job.sh (frozen by other experiments' pre-registrations) that runs this folder's
# b200_workload.sh, whose runner is this experiment's; the model, its serve settings (run_cell's 31b) and the serve
# spine are the same. Serve Gemma-4 31B with thinking behind hcs's serve_and_run.sh, which owns the server's life, and
# run b200_workload.sh against it. ../../shared/eval/stage_app.sh prints the staged folder; the queue runs that
# folder's copy of this file (launch.py run does all of it):
#
#     hcs run --user hyunwoo --title <title> --eta 6h --gpus 1 --wait \
#         bash <staged folder>/experiments/extended_app_success/scripts/b200_job.sh <run tag> RUN=<spec, from experiments/> \
#         [WORKERS=16] [SEEDS=100,101,102] [ONLY=<cid>,<cid>]
#
# Settings are arguments, not environment: hcs run passes only argv, and relegate/preempt replay argv. Write
# lists with commas (the queue splits words on spaces). DRY=1 prints the serve and workload commands and starts
# nothing.
set -euo pipefail

TAG="${1:?usage: b200_job.sh <run tag> [KEY=VALUE ...]}"
shift
case "${TAG}" in ''|*[!A-Za-z0-9._-]*) echo "[job] a run tag is letters, digits, '.', '_' and '-'" >&2; exit 2 ;; esac
for kv in "$@"; do
  case "${kv%%=*}" in
    RUN|WORKERS|SEEDS|ONLY|DRY) export "${kv%%=*}=${kv#*=}" ;;
    *) echo "[job] unknown setting ${kv}" >&2; exit 2 ;;
  esac
done
[ -n "${RUN:-}" ] || { echo "[job] RUN=<run spec, from experiments/> is needed" >&2; exit 2; }
HERE="$(cd "$(dirname "$(realpath "$0")")" && pwd)"   # <scratch>/dataact-<commit>/experiments/extended_app_success/scripts
SCR="$(cd "${HERE}/../../../.." && pwd)"
B200_ROOT="${B200_ROOT:-/NHNHOME/WORKSPACE/26moe001_A/hyunwoo}"   # research-radar scripts/b200-env.sh owns it
# Both files are written to be sourced by run_cell.sh, which sets some of what they read first, so unset names
# are allowed while they load.
set +u
# shellcheck source=/dev/null
source "${B200_ROOT}/b200-env.sh"            # model caches; SERVE_BUNDLE, the hcs serve spine
# shellcheck source=/dev/null
source "${B200_ROOT}/run_cell.manifest.sh"   # the model settings per tier
mf_serve_params 31b
set -u
[ -d "${MF_MODEL_PATH}" ] || { echo "[job] no model at ${MF_MODEL_PATH}" >&2; exit 2; }
OUT="${SCR}/out/${TAG}"
SERVE="vllm serve ${MF_MODEL_PATH} --port __PORT__ --host 0.0.0.0 --served-model-name ${MF_SERVED_NAME}"
SERVE="${SERVE} --dtype bfloat16 --max-model-len ${MF_MAX_MODEL_LEN} --gpu-memory-utilization 0.90"
SERVE="${SERVE} --reasoning-parser ${MF_RP}"
WORKLOAD=(bash "${HERE}/b200_workload.sh" __PORT__ "${MF_SERVED_NAME}" "${TAG}" "${RUN}")
if [ "${DRY:-0}" = 1 ]; then
  printf '[job] serve: %s\n[job] workload: %s\n[job] out: %s\n' "${SERVE}" "${WORKLOAD[*]}" "${OUT}"
  exit 0
fi
mkdir -p "${OUT}"
# Jobs of one tag can start in the same second, so the stamp carries this job's pid: each job gets its own server
# log and serve record. The job's output also goes to ${OUT}/job.<stamp>.log, since the queue keeps it only in /tmp.
STAMP="$(date -u +%Y%m%dT%H%M%SZ)-$$"
exec > >(tee -a "${OUT}/job.${STAMP}.log") 2>&1
# What serves this job (model files, server settings, package versions) goes to ${OUT}/serve.jsonl beside its log;
# a failure to record it does not stop the job.
TAG="${TAG}" STAMP="${STAMP}" SETTINGS="$*" SERVE="${SERVE}" MANIFEST="${B200_ROOT}/run_cell.manifest.sh" \
  MF_SERVED_NAME="${MF_SERVED_NAME}" MF_MODEL_PATH="${MF_MODEL_PATH}" MF_MAX_MODEL_LEN="${MF_MAX_MODEL_LEN}" \
  MF_RP="${MF_RP}" "${B200_ROOT}/vllm-env/bin/python" "${HERE}/../../shared/eval/serve_record.py" "${OUT}/serve.jsonl" \
  || echo "[job] WARN: could not record what serves this job" >&2
exec bash "$(dirname "${SERVE_BUNDLE}")/serve_and_run.sh" \
  --served-name "${MF_SERVED_NAME}" --port-policy free --venv "${B200_ROOT}/vllm-env/bin/activate" \
  --log "${OUT}/vllm.${STAMP}.log" --serve "${SERVE}" -- "${WORKLOAD[@]}"
