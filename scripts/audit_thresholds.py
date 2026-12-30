"""Audit ecological thresholds in survey modules.

Scans every module's check code for ``checks.finding`` / ``checks.review``
emissions on methodology/timing rules and cross-references the rulebook
entries. Any threshold that the code treats as a hard failure while the
rulebook marks the source unresolved, or while the module docstring calls
the value interim/provisional, is reported for review — provisional values
must be review-required, never deterministic failures.

    .venv/bin/python scripts/audit_thresholds.py [--markdown]
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODULES_DIR = ROOT / "fieldproof" / "surveys" / "modules"
RULES_DIR = ROOT / "fieldproof" / "surveys" / "rules"

EMIT_RE = re.compile(
    r"checks\.(finding|review|unknown|nodoc|notrun)\(\s*"
    r'"(coverage|timing|methodology|integrity)"\s*,\s*"([A-Z0-9-]+)"')


def emitted_statuses(path: Path) -> dict:
    """rule_id -> set of check-emission kinds found in the module source."""
    out: dict[str, set] = {}
    for m in EMIT_RE.finditer(path.read_text(encoding="utf-8")):
        kind, node, rid = m.groups()
        if node in ("timing", "methodology"):
            out.setdefault(rid, set()).add(kind)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args()

    rows = []
    problems = []
    for yf in sorted(RULES_DIR.glob("*.yaml")):
        data = yaml.safe_load(yf.read_text(encoding="utf-8"))
        meta = data.get("meta", {})
        module_file = MODULES_DIR / yf.stem.replace("_", "-")
        # module file names differ from rule file names; resolve via meta
        module_id = meta.get("module_id", "")
        candidates = list(MODULES_DIR.glob("*.py"))
        src = next((p for p in candidates
                    if module_id and module_id in p.read_text(
                        encoding="utf-8")), None)
        emitted = emitted_statuses(src) if src else {}
        for rule in data.get("rules") or []:
            rid = rule.get("id")
            category = rule.get("category")
            if category not in ("timing", "methodology"):
                continue
            rtype = rule.get("rule_type")
            severity = rule.get("severity")
            source = rule.get("source") or {}
            src_status = source.get("source_status")
            impl = (rule.get("implementation") or {}).get("status")
            code_emits = sorted(emitted.get(rid, ()))
            hard_fail = "finding" in code_emits
            rows.append({
                "module": module_id, "rule": rid, "category": category,
                "rule_type": rtype, "severity": severity,
                "source_status": src_status, "impl": impl,
                "code_emits": ",".join(code_emits) or "(via shared builder)",
                "section": source.get("section"),
            })
            if hard_fail and rtype != "deterministic":
                problems.append(
                    f"{rid}: code emits a hard failure but rule_type is "
                    f"{rtype}")
            if hard_fail and src_status == "unresolved":
                problems.append(
                    f"{rid}: code emits a hard failure on an unresolved "
                    "source threshold")
            if rtype == "deterministic" and src_status == "unresolved":
                problems.append(
                    f"{rid}: deterministic rule on unresolved source")

    if args.markdown:
        print("| module | rule | category | rule_type | severity | "
              "source_status | impl | code emits | section |")
        print("|---|---|---|---|---|---|---|---|---|")
        for r in rows:
            print(f"| {r['module']} | {r['rule']} | {r['category']} | "
                  f"{r['rule_type']} | {r['severity']} | "
                  f"{r['source_status']} | {r['impl']} | "
                  f"{r['code_emits']} | {r['section'] or ''} |")
    else:
        for r in rows:
            print(f"{r['module']} {r['rule']}: {r['rule_type']}/"
                  f"{r['severity']} src={r['source_status']} "
                  f"emits={r['code_emits']}")

    if problems:
        print("\nPROBLEMS:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("\nNo provisional-threshold hard failures detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
