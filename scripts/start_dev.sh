#!/usr/bin/env bash
# FieldProof — start the local development stack without Docker.
#
#   pnpm run start        # from the repository root
#
# Starts the FastAPI backend and Vite frontend, then keeps both attached to
# this terminal. Press Ctrl+C to stop them together.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

BACKEND_HOST="${FIELDPROOF_BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${FIELDPROOF_BACKEND_PORT:-18000}"
FRONTEND_HOST="${FIELDPROOF_FRONTEND_HOST:-127.0.0.1}"
FRONTEND_PORT="${FIELDPROOF_FRONTEND_PORT:-5173}"
API_BASE_URL="http://${BACKEND_HOST}:${BACKEND_PORT}"
APP_URL="http://${FRONTEND_HOST}:${FRONTEND_PORT}"

log() {
  printf '\n==> %s\n' "$*"
}

die() {
  echo "error: $*" >&2
  exit 1
}

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example — add GOOGLE_API_KEY for live Gemini inference."
fi

# This is the local development launcher. dotenv does not override variables
# already present in the environment, so this keeps a production-valued .env
# from blocking local startup unless the caller explicitly exported it.
export FIELDPROOF_ENV="${FIELDPROOF_ENV:-development}"

PYTHON=""
if [ -x .venv/bin/python ] && .venv/bin/python --version >/dev/null 2>&1; then
  PYTHON=".venv/bin/python"
elif command -v python3 >/dev/null 2>&1 \
    && python3 -c 'import fastapi, uvicorn' >/dev/null 2>&1; then
  PYTHON="python3"
fi

if [ -z "$PYTHON" ]; then
  command -v python3 >/dev/null 2>&1 \
    || die "python3 is required to run the FieldProof backend."
  log "Creating Python virtualenv"
  python3 -m venv .venv
  PYTHON=".venv/bin/python"
fi

if ! "$PYTHON" -c 'import fastapi, uvicorn' >/dev/null 2>&1; then
  log "Installing Python dependencies"
  "$PYTHON" -m pip install --upgrade pip
  "$PYTHON" -m pip install -r requirements.txt
fi

port_is_open() {
  "$PYTHON" - "$1" "$2" <<'PY'
import socket
import sys

host, port = sys.argv[1], int(sys.argv[2])
try:
    with socket.create_connection((host, port), timeout=0.5):
        raise SystemExit(0)
except OSError:
    raise SystemExit(1)
PY
}

http_ok() {
  curl -fsS --max-time 2 "$1" >/dev/null 2>&1
}

BACKEND_PID=""
FRONTEND_PID=""
START_BACKEND=1
START_FRONTEND=1
BACKEND_EXTERNAL=0

cleanup() {
  trap - EXIT INT TERM
  local pids=()
  [ -n "${FRONTEND_PID:-}" ] && pids+=("$FRONTEND_PID")
  [ -n "${BACKEND_PID:-}" ] && pids+=("$BACKEND_PID")

  local pid
  for pid in "${pids[@]}"; do
    kill "$pid" 2>/dev/null || true
  done
  sleep 1
  for pid in "${pids[@]}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill -9 "$pid" 2>/dev/null || true
    fi
  done
  for pid in "${pids[@]}"; do
    wait "$pid" 2>/dev/null || true
  done
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if curl -fsS --max-time 2 "$API_BASE_URL/healthz" 2>/dev/null | grep -q '"backend"'; then
  START_BACKEND=0
  BACKEND_EXTERNAL=1
elif port_is_open "$BACKEND_HOST" "$BACKEND_PORT"; then
  die "port $BACKEND_PORT is already in use, but it is not a FieldProof backend (/healthz failed)."
fi

if port_is_open "$FRONTEND_HOST" "$FRONTEND_PORT"; then
  if curl -fsS --max-time 2 "$APP_URL/" 2>/dev/null | grep -q "FieldProof"; then
    START_FRONTEND=0
  else
    die "port $FRONTEND_PORT is already in use by a different application."
  fi
fi

if [ "$START_BACKEND" = "0" ] && [ "$START_FRONTEND" = "0" ]; then
  log "FieldProof is already running"
  echo "  App:  $APP_URL"
  echo "  API:  $API_BASE_URL"
  exit 0
fi

if [ "$START_BACKEND" = "1" ]; then
  log "Starting backend API on $API_BASE_URL"
  "$PYTHON" -m uvicorn fieldproof.api:app \
    --host "$BACKEND_HOST" --port "$BACKEND_PORT" &
  BACKEND_PID=$!
fi

export FIELDPROOF_API="$API_BASE_URL"

if [ "$START_FRONTEND" = "1" ]; then
  if [ ! -x frontend/node_modules/.bin/vite ]; then
    command -v pnpm >/dev/null 2>&1 \
      || die "pnpm is required to install frontend dependencies."
    log "Installing frontend dependencies"
    pnpm --dir frontend install --frozen-lockfile
  fi

  log "Starting frontend on $APP_URL"
  (
    cd frontend
    unset VITE_API_URL
    exec ./node_modules/.bin/vite \
      --host "$FRONTEND_HOST" --port "$FRONTEND_PORT" --strictPort
  ) &
  FRONTEND_PID=$!
fi

if [ "$START_BACKEND" = "1" ] || [ "$BACKEND_EXTERNAL" = "1" ]; then
  log "Waiting for backend readiness"
  backend_ready=0
  for _ in $(seq 1 60); do
    if http_ok "$API_BASE_URL/readyz"; then
      backend_ready=1
      break
    fi
    if [ -n "$BACKEND_PID" ] && ! kill -0 "$BACKEND_PID" 2>/dev/null; then
      backend_status=0
      wait "$BACKEND_PID" || backend_status=$?
      die "backend exited during startup (exit $backend_status)"
    fi
    sleep 2
  done
  [ "$backend_ready" = "1" ] || die "backend did not become ready at $API_BASE_URL/readyz"
fi

if [ "$START_FRONTEND" = "1" ]; then
  log "Waiting for frontend"
  frontend_ready=0
  for _ in $(seq 1 60); do
    if curl -fsS --max-time 2 "$APP_URL/" 2>/dev/null | grep -q "FieldProof"; then
      frontend_ready=1
      break
    fi
    if ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
      frontend_status=0
      wait "$FRONTEND_PID" || frontend_status=$?
      die "frontend exited during startup (exit $frontend_status)"
    fi
    sleep 1
  done
  [ "$frontend_ready" = "1" ] || die "frontend did not become ready at $APP_URL"
fi

cat <<EOF

FieldProof local development stack is running:

  App:       $APP_URL
  API:       $API_BASE_URL
  Health:    $API_BASE_URL/readyz

Logs are attached to this terminal. Press Ctrl+C to stop the processes started here.
EOF

while :; do
  if [ -n "$BACKEND_PID" ] && ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    backend_status=0
    wait "$BACKEND_PID" || backend_status=$?
    echo "error: backend exited (status $backend_status)" >&2
    exit "$backend_status"
  fi
  if [ -n "$FRONTEND_PID" ] && ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
    frontend_status=0
    wait "$FRONTEND_PID" || frontend_status=$?
    echo "error: frontend exited (status $frontend_status)" >&2
    exit "$frontend_status"
  fi
  sleep 1
done
