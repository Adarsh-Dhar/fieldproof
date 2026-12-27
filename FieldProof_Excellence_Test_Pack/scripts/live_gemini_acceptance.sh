#!/usr/bin/env bash
set -euo pipefail
# Live inference leaves the machine to Google's Gemini service. Use synthetic fixtures only.
if ! docker compose exec -T backend python -c 'import os,sys; sys.exit(0 if os.getenv("GOOGLE_API_KEY") else 1)'; then
  echo "GOOGLE_API_KEY is not configured in the backend container environment. Add it to the local backend .env before running live evaluation." >&2
  exit 2
fi
mkdir -p ./local-evaluation-results
STAMP=$(date +%Y%m%d-%H%M%S)
OUT="/data/runs/evaluations/excellence-live-${STAMP}"
echo "Starting serial live Gemini acceptance run. This consumes provider quota and may incur costs."
docker compose exec -T -e FIELDPROOF_AGENT_MIN_INTERVAL=12 backend \
  python evaluate.py --scenarios clean,flawed,absence,inject --live --iterations 1 --output "$OUT"
echo "Live evaluation command completed. Inspect JSON/Markdown under the FieldProof data volume: $OUT"
echo "Copy reports to ./local-evaluation-results if you need them outside the Docker volume."
