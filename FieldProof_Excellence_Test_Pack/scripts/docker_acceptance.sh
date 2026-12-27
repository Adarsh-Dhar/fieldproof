#!/usr/bin/env bash
set -euo pipefail
BASE_URL="${FIELDPROOF_BASE_URL:-http://127.0.0.1:8080}"
fail=0
pass() { printf 'PASS  %s\n' "$1"; }
failf() { printf 'FAIL  %s\n' "$1"; fail=1; }
command -v docker >/dev/null 2>&1 || { echo "Docker CLI not found"; exit 2; }
docker compose version >/dev/null 2>&1 || { echo "Docker Compose plugin not found"; exit 2; }
docker info >/dev/null 2>&1 || { echo "Docker daemon is not running"; exit 2; }
docker compose config >/dev/null && pass "docker compose configuration validates" || failf "docker compose configuration"
for svc in backend frontend; do
  if docker compose ps --status running --services | grep -qx "$svc"; then pass "$svc container is running"; else failf "$svc container is not running"; fi
done
for endpoint in /api/healthz /api/readyz /api/auth/config /api/demo/preflight; do
  name=$(echo "$endpoint" | tr '/' '_')
  code=$(curl -sS -o "/tmp/fieldproof-acceptance${name}.json" -w '%{http_code}' "$BASE_URL$endpoint" || true)
  if [[ "$code" == "200" ]]; then pass "$endpoint returned HTTP 200"; else failf "$endpoint returned HTTP ${code:-no response}"; fi
done
if grep -Eq '"registration_enabled"[[:space:]]*:[[:space:]]*false' /tmp/fieldproof-acceptance_api_auth_config.json 2>/dev/null; then pass "self-service registration is disabled"; else failf "self-service registration is not confirmed disabled"; fi
if grep -Eq '127\.0\.0\.1:8080:80' docker-compose.yml; then pass "frontend port is bound to loopback"; else failf "frontend port binding should be loopback only"; fi
if grep -Eq '127\.0\.0\.1:18000:8000' docker-compose.yml; then pass "backend port is bound to loopback"; else failf "backend port binding should be loopback only"; fi
if docker compose exec -T backend tesseract --version >/dev/null 2>&1; then pass "Tesseract is available in backend container"; else failf "Tesseract unavailable (image/OCR flows may be limited)"; fi
if docker compose exec -T backend python -m compileall -q fieldproof demo scripts; then pass "backend source compiles inside container"; else failf "backend compileall"; fi
if [[ "$fail" -eq 0 ]]; then echo "\nDocker acceptance: all checks passed"; else echo "\nDocker acceptance: failures require investigation"; fi
exit "$fail"
