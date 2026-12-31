#!/usr/bin/env bash
# FieldProof — idempotently provision the golden-path synthetic demo.
#
#   ./scripts/prepare_demo.sh
#
# Creates the "flawed" synthetic scenario if no demo project exists yet, and
# reuses the newest existing one otherwise — safe to run repeatedly. All data
# is synthetic; real projects are never touched. Runs inside the backend
# container so no API credentials are needed.
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose exec -T backend python - <<'PY'
import json
from pathlib import Path

from demo import provision
from fieldproof import config

SCENARIO = "flawed"
demos = sorted(
    (p for p in config.PROJECTS.glob(f"demo_{SCENARIO}_*")
     if (p / "project.json").is_file()
     and json.loads((p / "project.json").read_text()).get("fieldproof_demo")
     is True),
    key=lambda p: p.stat().st_mtime,
    reverse=True,
)

if demos:
    name = demos[0].name
    meta = json.loads((demos[0] / "project.json").read_text())
    print(f"Demo already provisioned: {name} "
          f"(scenario={meta.get('demo_scenario')}, "
          f"corrected={meta.get('demo_correction_applied', False)})")
    print(f"Open: http://localhost:8080/#/projects/{name}/evidence/quality")
else:
    result = provision.provision_demo_project(SCENARIO)
    print(f"Created synthetic demo project: {result['project']} "
          f"({result['file_count']} files, scenario={result['scenario']})")
    print(f"Open: http://localhost:8080/#/projects/{result['project']}/evidence/quality")
print("All data is synthetic. Corrected-evidence re-audit is available from "
      "the Projects workspace or the project's evidence folder.")
PY
