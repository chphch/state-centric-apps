#!/bin/bash
# The workload of b200_serve_job.sh (read its header): publish where this job's vLLM listens, then wait until the
# serve is no longer wanted and return, which makes serve_and_run.sh kill vLLM and the queue free the GPU.
#
#     b200_serve_wait.sh PORT SERVED_NAME OUT STAMP IDLE IDLE_REQ HOURS MODEL_PATH
#
# The endpoint file (OUT/endpoints/endpoint.STAMP.json, one line of JSON) is written once vLLM answers, renamed into
# place so a reader never sees half of it, and removed when this script ends for any reason.
set -uo pipefail
PORT="$1" NAME="$2" OUT="$3" STAMP="$4" IDLE="$5" IDLE_REQ="$6" HOURS="$7" MODEL="$8"
EP="${OUT}/endpoints/endpoint.${STAMP}.json"
trap 'rm -f "${EP}" "${EP}.tmp"' EXIT INT TERM
log() { echo "[serve-wait $(date -u +%H:%M:%S)] $*"; }

started=$(date +%s)
snapshot="$(basename "${MODEL}")"
printf '{"port": %s, "served": "%s", "stamp": "%s", "gpu": "%s", "host": "%s", "pid": %s, "started": %s, "snapshot": "%s", "max_seqs_note": "see job.%s.log"}\n' \
  "${PORT}" "${NAME}" "${STAMP}" "${CUDA_VISIBLE_DEVICES:-}" "$(hostname)" "$$" "${started}" "${snapshot}" "${STAMP}" \
  > "${EP}.tmp" && mv -f "${EP}.tmp" "${EP}"
log "published ${EP}: port ${PORT}, GPU ${CUDA_VISIBLE_DEVICES:-?}"

age() { local now f="$1"; now=$(date +%s); echo $(( now - $(stat -c %Y "$f") )); }
metric() {  # the sum of a vLLM gauge over its label sets; empty when /metrics does not answer
  curl -sf -m 10 "http://127.0.0.1:${PORT}/metrics" 2>/dev/null \
    | awk -v m="$1" '$1 == m || index($1, m "{") == 1 {s += $NF; n++} END {if (n) printf "%d", s}'
}
last_busy=${started}
while true; do
  now=$(date +%s)
  if [ -e "${OUT}/STOP" ]; then log "STOP file: ending"; exit 0; fi
  if [ -e "${OUT}/heartbeat" ]; then
    if [ "$(age "${OUT}/heartbeat")" -gt $(( IDLE * 60 )) ]; then
      log "casablanca's heartbeat is older than ${IDLE} min: ending"; exit 0
    fi
  elif [ $(( now - started )) -gt $(( IDLE * 60 )) ]; then
    log "no heartbeat from casablanca in ${IDLE} min: ending"; exit 0
  fi
  running="$(metric vllm:num_requests_running)"
  waiting="$(metric vllm:num_requests_waiting)"
  # no answer from /metrics counts as busy: only a serve seen idle is ended for being idle
  if [ -z "${running}" ] || [ $(( running + ${waiting:-0} )) -gt 0 ]; then last_busy=${now}; fi
  if [ $(( now - last_busy )) -gt $(( IDLE_REQ * 60 )) ]; then
    log "no request running or waiting for ${IDLE_REQ} min: ending"; exit 0
  fi
  if [ "${HOURS}" -gt 0 ] && [ $(( now - started )) -gt $(( HOURS * 3600 )) ]; then
    log "${HOURS} h since the serve came up: ending"; exit 0
  fi
  sleep 15
done
