#!/usr/bin/env bash
# FieldProof backup — snapshot fieldproof.db (SQLite backup API),
# adk_sessions.db, project evidence and run output into a timestamped
# directory. Safe to run while the app is live.
#
#   ./scripts/backup.sh [dest-dir]        # default: ./backups
#
# Respects FIELDPROOF_PROJECTS / FIELDPROOF_OUTPUT, so it works against a
# docker-compose deployment too if pointed at the container's paths —
# for the compose stack prefer:
#   docker compose exec backend python -c \
#     "from fieldproof import store; from pathlib import Path; \
#      store.backup_all(Path('/data/backups'))"
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"
DEST="${1:-$ROOT/backups}"
exec "$PY" - "$DEST" <<'PYEOF'
import sys
from pathlib import Path
from fieldproof import store
result = store.backup_all(Path(sys.argv[1]))
print(f"backup written: {result['backup_dir']} ({len(result['files'])} entries)")
for f in result["files"]:
    print(f"  {f}")
PYEOF
