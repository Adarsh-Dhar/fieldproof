"""Live Gemini validation: run the audit pipeline against the real API.

Waits out rate limits, rotates candidate models, and writes results to
runs/live_validation_<project>.json plus a summary line to live_validate.log.
Run detached:  nohup python scripts/live_validate.py > live_validate.log 2>&1 &
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fieldproof import cli, config, store  # noqa: E402

MODELS = ["gemini-3.1-flash-lite", "gemini-2.5-flash", "gemini-3.5-flash-lite"]
PROJECTS = ["flawed", "clean"]
DEADLINE = time.time() + 3 * 3600  # give up after 3h


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


async def one(project, model):
    return await cli.audit(project, offline=False, model=model,
                           decide=lambda m: {"decision": "approve",
                                             "reviewer": "live-validation",
                                             "acknowledge": True,
                                             "comment": "automated live run"})


def snapshot(run_id):
    return {
        "run_id": run_id,
        "findings": list(store.all_(run_id, "finding").values()),
        "claims": store.all_(run_id, "claim"),
        "verdicts": store.all_(run_id, "verdict"),
        "statuses": dict(store.all_(run_id, "check_status")),
        "challenges": store.all_(run_id, "challenge"),
        "actions": store.all_(run_id, "action"),
    }


def main():
    results = {}
    for project in PROJECTS:
        done = False
        attempt = 0
        while not done and time.time() < DEADLINE:
            model = MODELS[attempt % len(MODELS)]
            attempt += 1
            try:
                log(f"{project}: attempt {attempt} model={model}")
                out = asyncio.run(one(project, model))
                rid = out.get("run_id") if isinstance(out, dict) else None
                statuses = dict(store.all_(rid, "check_status")) if rid else {}
                n_claims = len(store.all_(rid, "claim")) if rid else 0
                # A run where agents never executed is a quota failure, not a result.
                if rid and statuses.get("intake") == "ran" and n_claims > 0 \
                        and statuses.get("claim_audit") in ("ran", "partial"):
                    snap = snapshot(rid)
                    Path(config.OUTPUT, f"live_validation_{project}.json").write_text(
                        json.dumps({"project": project, "model": model,
                                    "decision": out.get("decision"), **snap},
                                   indent=1, default=str))
                    results[project] = {"model": model, "run_id": rid,
                                        "decision": out.get("decision"),
                                        "findings": len(snap["findings"]),
                                        "claims": len(snap["claims"]),
                                        "verdicts": {c: v["verdict"]
                                                     for c, v in snap["verdicts"].items()}}
                    log(f"{project}: DONE run={rid} findings={len(snap['findings'])}")
                    done = True
                else:
                    log(f"{project}: unusable result (intake={statuses.get('intake')}, "
                        f"claims={n_claims}) — quota or agent failure, retrying")
                    time.sleep(120)
            except Exception as e:
                msg = str(e)
                log(f"{project}: attempt {attempt} failed: {msg[:160]}")
                # quota errors say how long to wait; otherwise back off 2 min
                time.sleep(120)
        if not done:
            results[project] = {"error": "gave up before deadline"}
    Path(config.OUTPUT, "live_validation_summary.json").write_text(
        json.dumps(results, indent=2, default=str))
    log("summary written")


if __name__ == "__main__":
    main()
