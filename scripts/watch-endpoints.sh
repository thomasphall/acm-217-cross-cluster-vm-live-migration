#!/bin/bash
# Watch VirtualMachineInstance and VirtualMachineInstanceMigration objects.
# Usage: watch-endpoints.sh source|destination|both
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
eval "$(python3 "${ROOT}/scripts/configlib.py" --shell)"
SIDE="${1:-both}"

watch_one() {
  local context="$1"
  local label="$2"
  echo "${label}: oc --context ${context} -n ${canary_namespace} get vmi,vmim -w"
  oc --context "${context}" -n "${canary_namespace}" get vmi,vmim -w
}

case "${SIDE}" in
  source)
    watch_one "${source_context}" "source"
    ;;
  destination)
    watch_one "${destination_context}" "destination"
    ;;
  both)
    echo "Polling both clusters every 2s. Use 'source' or 'destination' for oc get -w."
    while true; do
      printf '\n%s\n' "$(date '+%H:%M:%S')"
      echo "== source ${source_context} =="
      oc --context "${source_context}" -n "${canary_namespace}" get vm,vmi,vmim --no-headers 2>/dev/null || true
      echo "== destination ${destination_context} =="
      oc --context "${destination_context}" -n "${canary_namespace}" get vm,vmi,vmim --no-headers 2>/dev/null || true
      sleep 2
    done
    ;;
  *)
    echo "usage: $0 source|destination|both" >&2
    exit 2
    ;;
esac
