#!/usr/bin/env python3
"""Run a deterministic, local-only FieldProof agent failure scenario.

Examples:
  python scripts/agent_failure_lab.py --scenario rate_limit_recovery
  python scripts/agent_failure_lab.py --scenario daily_quota_exhausted

The lab uses OfflineModel for all non-injected responses. It exercises workflow
retry/circuit/degradation behaviour without calling Gemini or accepting fault
injection through the HTTP API. Results are written to a temporary directory
unless --output is supplied.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from demo import make_demo
from fieldproof import cli, config, reliability, store


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", required=True,
                        choices=reliability.FaultInjector.SCENARIOS)
    parser.add_argument("--output", type=Path,
                        help="Optional directory for a machine-readable JSON result")
    parser.add_argument("--keep-data", action="store_true",
                        help="Keep the temporary synthetic project and run database")
    args = parser.parse_args()

    original_projects, original_output = config.PROJECTS, config.OUTPUT
    root = Path(tempfile.mkdtemp(prefix="fieldproof-reliability-lab-")).resolve()
    config.PROJECTS = root / "projects"
    config.OUTPUT = root / "runs"
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    config.OUTPUT.mkdir(parents=True, exist_ok=True)
    make_demo.make("flawed", True, root=config.PROJECTS)

    injector = reliability.FaultInjector(
        args.scenario,
        failure_threshold=config.AGENT_CIRCUIT_FAILURE_THRESHOLD,
    )
    try:
        result = asyncio.run(cli.audit(
            "flawed", offline=True, decide=None,
            fault_injector=injector,
        ))
        run_id = result.get("run_id") if isinstance(result, dict) else None
        if not run_id:
            raise RuntimeError(f"workflow did not produce a run ID: {result!r}")

        execution = reliability.reliability_summary(run_id, store)
        events = list(store.all_(run_id, "execution_event").values())
        checks = store.all_(run_id, "check_status")
        payload = {
            "scenario": args.scenario,
            "mode": "offline_fault_injection",
            "run_id": run_id,
            "decision": result.get("decision", "pending"),
            "reliability": execution,
            "deterministic_check_status": {
                key: value for key, value in checks.items()
                if key.endswith("_check")
            },
            "event_count": len(events),
            "events": events,
            "note": (
                "OfflineModel supplied non-injected outputs. This run validates "
                "software failure handling, not ecological or live-model accuracy."
            ),
        }
        text = json.dumps(payload, indent=2, default=str)
        print(text)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text + "\n")
            print(f"\nWrote {args.output}")
        if args.keep_data:
            print(f"\nLab data retained at {root}")
        return 0
    finally:
        config.PROJECTS, config.OUTPUT = original_projects, original_output
        if not args.keep_data:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
