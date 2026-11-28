#!/bin/bash
# One b200 queue job that serves Gemma-4 31B with thinking for agents that run on another host: experiment 1's
# harness on casablanca (experiments/story_success/harness/endpoints.py reaches it through an ssh forward). This is
# the b200 skill's sanctioned cross-host serve (references/serve-and-daemons.md): self-contained behind hcs's
# serve_and_run.sh, which kills vLLM whenever the workload ends, and the workload (b200_serve_wait.sh, beside this
# file) ends as soon as casablanca no longer wants the serve, so a GPU is never held for nothing:
#   - a STOP file in the tag's folder (endpoints.py stop),
#   - casablanca's heartbeat (a file endpoints.py touches every 30 s) older than IDLE minutes, or none IDLE minutes
#     after the serve came up,
#   - no request running or waiting in vLLM for IDLE_REQ minutes,
#   - HOURS hours since the serve came up (0: no such limit).
# vLLM listens on b200's loopback only. Settings are arguments, not environment: hcs run passes only argv, and
# relegate/preempt replay argv; a replayed job publishes a new endpoint file and the manager moves to it.
#
#     hcs run --user hyunwoo --title ss-serve --eta 1h --gpus 1 --wait \
#         bash <staged folder>/experiments/shared/eval/b200_serve_job.sh <tag> \
#         [MAX_SEQS=32] [IDLE=20] [IDLE_REQ=30] [HOURS=0] [DRY=1]
#
# The model settings are run_cell's 31b tier (run_cell.manifest.sh mf_serve_params), as b200_app_job.sh uses them.
# MAX_SEQS is vLLM's --max-num-seqs. 32 is what experiment 1's concurrency pilot served with (2026-11-27,
# story_success/harness/pilot.py): at 24 runs at a time, the harness's setting (common.py RUNS_PER_GPU, where the
# pilot's numbers are), the KV cache was at most 37% full with no preemption; the 8 above 24 take the runs an endpoint
# gets beyond its share, as runs spread over the endpoints by a hash of their id, not evenly.
# Out, in the persistent workspace: <SERVE_ROOT>/<tag>/ with endpoints/endpoint.<stamp>.json while serving,
# heartbeat, STOP, job.<stamp>.log, vllm.<stamp>.log and serve.jsonl (what served, serve_record.py).
set -euo pipefail

TAG="${1:?usage: b200_serve_job.sh <tag> [KEY=VALUE ...]}"
shift
case "${TAG}" in ''|*[!A-Za-z0-9._-]*) echo "[serve] a tag is letters, digits, '.', '_' and '-'" >&2; exit 2 ;; esac
MAX_SEQS=32 IDLE=20 IDLE_REQ=30 HOURS=0 DRY=0
for kv in "$@"; do
  case "${kv%%=*}" in
    MAX_SEQS|IDLE|IDLE_REQ|HOURS|DRY) printf -v "${kv%%=*}" '%s' "${kv#*=}" ;;
    *) echo "[serve] unknown setting ${kv}" >&2; exit 2 ;;
  esac
done
for v in MAX_SEQS IDLE IDLE_REQ HOURS DRY; do
  case "${!v}" in ''|*[!0-9]*) echo "[serve] ${v} must be a whole number, not '${!v}'" >&2; exit 2 ;; esac
done
HERE="$(cd "$(dirname "$(realpath "$0")")" && pwd)"   # <staged folder>/experiments/shared/eval
B200_ROOT="${B200_ROOT:-/NHNHOME/WORKSPACE/26moe001_A/hyunwoo}"   # research-radar scripts/b200-env.sh owns it
SERVE_ROOT="${SERVE_ROOT:-${B200_ROOT}/scratch/story_success/serve}"
set +u
# shellcheck source=/dev/null
source "${B200_ROOT}/b200-env.sh"            # model caches; SERVE_BUNDLE, the hcs serve spine
# shellcheck source=/dev/null
source "${B200_ROOT}/run_cell.manifest.sh"   # the model settings per tier
mf_serve_params 31b
set -u
[ -d "${MF_MODEL_PATH}" ] || { echo "[serve] no model at ${MF_MODEL_PATH}" >&2; exit 2; }
OUT="${SERVE_ROOT}/${TAG}"
SERVE="vllm serve ${MF_MODEL_PATH} --port __PORT__ --host 127.0.0.1 --served-model-name ${MF_SERVED_NAME}"
SERVE="${SERVE} --dtype bfloat16 --max-model-len ${MF_MAX_MODEL_LEN} --gpu-memory-utilization 0.90"
SERVE="${SERVE} --reasoning-parser ${MF_RP} --max-num-seqs ${MAX_SEQS} --enable-prompt-tokens-details"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)-$$"
WORKLOAD=(bash "${HERE}/b200_serve_wait.sh" __PORT__ "${MF_SERVED_NAME}" "${OUT}" "${STAMP}" "${IDLE}" "${IDLE_REQ}"
          "${HOURS}" "${MF_MODEL_PATH}")
if [ "${DRY}" = 1 ]; then
  printf '[serve] serve: %s\n[serve] workload: %s\n[serve] out: %s\n' "${SERVE}" "${WORKLOAD[*]}" "${OUT}"
  exit 0
fi
mkdir -p "${OUT}/endpoints"
exec > >(tee -a "${OUT}/job.${STAMP}.log") 2>&1
echo "[serve] job ${STAMP} on GPU ${CUDA_VISIBLE_DEVICES:-?} for tag ${TAG}: MAX_SEQS=${MAX_SEQS} IDLE=${IDLE} IDLE_REQ=${IDLE_REQ} HOURS=${HOURS}"
TAG="${TAG}" STAMP="${STAMP}" SETTINGS="$*" SERVE="${SERVE}" MANIFEST="${B200_ROOT}/run_cell.manifest.sh" \
  MF_SERVED_NAME="${MF_SERVED_NAME}" MF_MODEL_PATH="${MF_MODEL_PATH}" MF_MAX_MODEL_LEN="${MF_MAX_MODEL_LEN}" \
  MF_RP="${MF_RP}" "${B200_ROOT}/vllm-env/bin/python" "${HERE}/serve_record.py" "${OUT}/serve.jsonl" \
  || echo "[serve] WARN: could not record what serves this job" >&2
exec bash "$(dirname "${SERVE_BUNDLE}")/serve_and_run.sh" \
  --served-name "${MF_SERVED_NAME}" --port-policy free --venv "${B200_ROOT}/vllm-env/bin/activate" \
  --log "${OUT}/vllm.${STAMP}.log" --serve "${SERVE}" -- "${WORKLOAD[@]}"
