#!/usr/bin/env bash
# FieldProof — remove ALL synthetic demo projects (demo_* folders marked
# fieldproof_demo + data_classification=synthetic). Real projects, evidence
# and audit history are never touched — the backend enforces the same
# restriction, this script only iterates demo folders.
#
#   ./scripts/reset_demo.sh
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose exec -T backend python - <<'PY'
import json
from demo import provision
from fieldproof import config

removed, skipped = [], []
for p in sorted(config.PROJECTS.glob("demo_*")):
    meta_path = p / "project.json"
    if not meta_path.is_file():
        skipped.append(p.name)
        continue
    try:
        meta = json.loads(meta_path.read_text())
    except Exception:
        skipped.append(p.name)
        continue
    if meta.get("fieldproof_demo") is not True or \
            meta.get("data_classification") != "synthetic":
        skipped.append(p.name)   # not server-marked synthetic — leave alone
        continue
    provision.reset_demo_project(p.name)
    removed.append(p.name)

print(f"Removed {len(removed)} demo project(s): {', '.join(removed) or 'none'}")
if skipped:
    print(f"Skipped {len(skipped)} non-demo folder(s): {', '.join(skipped)}")
print("Real projects were not touched.")
PY
