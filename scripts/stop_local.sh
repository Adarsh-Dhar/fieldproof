#!/usr/bin/env bash
# FieldProof — stop the local stack. Keeps the data volume, so projects,
# evidence and audit history survive a restart.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose down
echo "FieldProof stopped. Data volume preserved — restart with ./scripts/start_local.sh"
