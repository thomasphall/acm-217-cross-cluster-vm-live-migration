#!/bin/bash
# Create the Ansible virtual environment used by ./demo.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip ansible-core
echo "Ansible is in ${ROOT}/.venv. ./demo uses it automatically."
