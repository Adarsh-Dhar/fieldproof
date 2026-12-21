"""Score seeded-defect detection with the configured model:  python evaluate.py 5"""
import asyncio
import sys

from fieldproof import cli, store

EXPECTED = {"COV-MIN", "TIM-WINDOW", "TIM-VISITS", "MET-FIELDS", "INT-REF"}

for i in range(int(sys.argv[1]) if len(sys.argv) > 1 else 3):
    for project in ("flawed", "clean"):
        run = asyncio.run(cli.audit(project))["run_id"]
        rules = {f["rule"] for f in store.all_(run, "finding").values()}
        claims, verdicts = store.all_(run, "claim"), store.all_(run, "verdict")
        absence = [verdicts[c]["verdict"] for c, v in claims.items() if v["type"] == "absence"]
        print(f"{i + 1} {project:6} claims={len(claims)} code_defects={len(EXPECTED & rules)}/{len(EXPECTED)}"
              f" absence_verdicts={absence} findings={len(rules)}")
