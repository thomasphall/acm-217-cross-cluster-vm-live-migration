#!/bin/bash
# Watch the MTV plan and migration on the hub. This is observation point 1.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
eval "$(python3 "${ROOT}/scripts/configlib.py" --shell)"
echo "hub context ${hub_context}, namespace ${provider_namespace}, plan ${plan_name}"
exec oc --context "${hub_context}" -n "${provider_namespace}" get plan,migration -w
