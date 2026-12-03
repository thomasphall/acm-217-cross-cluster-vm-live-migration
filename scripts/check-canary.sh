#!/bin/bash
# Port-forward the canary Service and wait until the guest answers.
# Usage: check-canary.sh CONTEXT NAMESPACE SERVICE
set -euo pipefail
CONTEXT="$1"
NAMESPACE="$2"
SERVICE="$3"
PORT="${4:-18080}"
LOG="$(mktemp)"
oc --context "${CONTEXT}" -n "${NAMESPACE}" port-forward "svc/${SERVICE}" "${PORT}:8080" >"${LOG}" 2>&1 &
PF=$!
cleanup() {
  kill "${PF}" >/dev/null 2>&1 || true
  wait "${PF}" >/dev/null 2>&1 || true
  rm -f "${LOG}"
}
trap cleanup EXIT

python3 - "${PORT}" <<'PY'
import sys
import time
import urllib.request

port = sys.argv[1]
url = f"http://127.0.0.1:{port}/"
last = "no response"
for _ in range(90):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            print(response.read().decode())
            sys.exit(0)
    except Exception as exc:  # noqa: BLE001 - show the last guest or port-forward error
        last = str(exc)
        time.sleep(5)
print(last, file=sys.stderr)
sys.exit(1)
PY
