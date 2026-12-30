"""Live Gemini validation for the experimental survey modules.

Runs each synthetic evidence pack from tests/surveys/packs.py through the
real Gemini pipeline (offline=False, decide=None — never auto-approves) and
writes one snapshot per module to runs/live_modules/<pack>.json.

    PYTHONPATH=. .venv/bin/python scripts/live_validate_modules.py
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fieldproof import cli, config, store  # noqa: E402
from fieldproof.surveys.registry import MODULES  # noqa: E402

PACKS = {
    "gcn": "england.gcn_edna",
    "reptile": "england.reptile_presence_absence",
    "bird": "england.breeding_bird_site_survey",
    "badger": "england.badger_sett_survey",
    "dormouse": "england.dormouse_nest_tube",
    "otter": "england.otter_survey",
    "vole": "england.water_vole_survey",
    "butterfly": "england.butterfly_transect",
    "pollinator": "england.pollinator_survey",
    "fish": "england.freshwater_fish_survey",
    "macro": "england.macroinvertebrate_survey",
}

MODEL = os.getenv("FIELDPROOF_LIVE_MODEL", "gemini-3.1-flash-lite")
OUT = Path("runs/live_modules")
DEADLINE = time.time() + 6 * 3600


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def usable(run_id):
    if not run_id:
        return False
    statuses = dict(store.all_(run_id, "check_status"))
    return (statuses.get("intake") == "ran"
            and statuses.get("claim_audit") in ("ran", "partial")
            and len(store.all_(run_id, "claim")) > 0)


def snapshot(run_id, pack, model, decision):
    return {
        "pack": pack,
        "model": model,
        "decision": decision,
        "run_id": run_id,
        "findings": list(store.all_(run_id, "finding").values()),
        "claims": store.all_(run_id, "claim"),
        "verdicts": dict(store.all_(run_id, "verdict")),
        "statuses": dict(store.all_(run_id, "check_status")),
    }


async def one(pack, variant="clean"):
    return await cli.audit(pack, offline=False, model=MODEL, decide=None)


def main():
    from tests.surveys import packs

    OUT.mkdir(parents=True, exist_ok=True)
    config.PROJECTS = (Path(__file__).resolve().parents[1] / "projects").resolve()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    variant = "clean"
    for a in sys.argv[1:]:
        if a.startswith("--variant="):
            variant = a.split("=", 1)[1]
    wanted = args or sorted(PACKS)
    for name in wanted:
        module_id = PACKS[name]
        if module_id not in MODULES:
            log(f"{name}: {module_id} not registered — skipped")
            continue
        project = packs.make(name, variant=variant)
        done = False
        while not done and time.time() < DEADLINE:
            try:
                log(f"{name}/{variant} ({module_id}): live run model={MODEL}")
                out = asyncio.run(one(project, variant))
                rid = out.get("run_id") if isinstance(out, dict) else None
                if usable(rid):
                    snap = snapshot(rid, f"{name}-{variant}", MODEL,
                                    out.get("decision"))
                    (OUT / f"{name}-{variant}.json").write_text(
                        json.dumps(snap, indent=1, default=str))
                    log(f"{name}/{variant}: DONE run={rid} "
                        f"findings={len(snap['findings'])} "
                        f"decision={out.get('decision')}")
                    done = True
                else:
                    log(f"{name}/{variant}: unusable result — retrying in 120s")
                    time.sleep(120)
            except Exception as e:  # noqa: BLE001 - keep the batch alive
                log(f"{name}/{variant}: error {e!r} — retrying in 120s")
                time.sleep(120)
        if not done:
            log(f"{name}: gave up before deadline")
    log("all done")


if __name__ == "__main__":
    main()
