#!/usr/bin/env bash
# FieldProof — start the local stack (backend API + nginx frontend).
#
#   ./scripts/start_local.sh
#
# First run: copies .env.example to .env if needed. Add GOOGLE_API_KEY to .env
# for live Gemini inference; without it the app runs in clearly labelled
# offline scripted mode. Everything stays on localhost.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example — add GOOGLE_API_KEY for live inference."
fi

echo "Building and starting FieldProof…"
docker compose up -d --build

echo "Waiting for the backend to become ready…"
for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:18000/readyz >/dev/null 2>&1; then
    echo "Backend ready."
    break
  fi
  if [ "$i" = "60" ]; then
    echo "Backend did not become ready in time — check: docker compose logs backend" >&2
    exit 1
  fi
  sleep 2
done

cat <<'EOF'

FieldProof is running:

  App:       http://localhost:8080
  API:       http://127.0.0.1:18000  (localhost-only)
  Health:    http://127.0.0.1:18000/readyz

Next steps:
  ./scripts/prepare_demo.sh   provision the golden-path synthetic demo
  open http://localhost:8080  → sign in → Projects → open or create a project

Logs:  docker compose logs -f backend frontend
Stop:  ./scripts/stop_local.sh
EOF
