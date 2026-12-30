"""Generate docs/RULEBOOK_SOURCE_AUDIT.md from the module rulebooks.

Lists, per module: validation problems, ecological rules whose source is
explicitly unresolved, timing/methodology rules still resting on the
internal FieldProof source (candidates for ecological review), and rules
with ``section`` marked as pending confirmation.

    python scripts/audit_rulebook_sources.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fieldproof.surveys.registry import MODULES, DEFAULT_ID
from fieldproof.surveys.rulebooks import (load_rulebook, validate_rulebook,
                                          _is_internal_source)

OUT = Path(__file__).resolve().parents[1] / "docs" / "RULEBOOK_SOURCE_AUDIT.md"


def _fmt_source(rule: dict) -> str:
    s = rule.get("source") or {}
    publisher = s.get("publisher") or s.get("organization") or "?"
    title = s.get("document_title") or s.get("document") or "?"
    version = s.get("version_or_updated_date") or s.get("edition") \
        or s.get("amendment_date") or "?"
    section = s.get("section") or "?"
    status = s.get("source_status") or ("internal" if _is_internal_source(s)
                                      else "unresolved")
    return (f"{publisher} — {title} ({version}); section: {section}; "
            f"status: {status}")


def audit_module(module_id: str) -> dict:
    data = load_rulebook(module_id)
    rules = data.get("rules") or []
    problems = validate_rulebook(module_id)
    unresolved, internal_tm, unconfirmed, not_assessed = [], [], [], []
    for r in rules:
        s = r.get("source") or {}
        cat = r.get("category")
        if cat in ("timing", "methodology") and _is_internal_source(s):
            internal_tm.append(r)
        if s.get("source_status") == "unresolved":
            unresolved.append(r)
        section = str(s.get("section") or "")
        if section and ("pending" in section or "unconfirmed" in section
                        or section == "unknown"):
            unconfirmed.append(r)
        if r.get("rule_type") == "not_assessed":
            not_assessed.append(r)
    return {"module_id": module_id, "rules": rules, "problems": problems,
            "unresolved": unresolved, "internal_tm": internal_tm,
            "unconfirmed": unconfirmed, "not_assessed": not_assessed}


def render() -> str:
    lines = [
        "# Rulebook source audit",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        "",
        "Scope: the 11 non-NBW survey module rulebooks under "
        "`fieldproof/surveys/rules/`. The NBW rulebook "
        "(`fieldproof/rules.yaml`) uses its own established per-rule "
        "source schema and is not covered by this audit.",
        "",
        "Every module remains `pending_ecologist_review`. Nothing in this "
        "document constitutes professional ecological sign-off; `verified` "
        "source_status means only that the document identity/URL was "
        "confirmed, not that the rule is ecologically correct.",
        "",
    ]
    for module_id in sorted(MODULES):
        if module_id == DEFAULT_ID:
            continue
        a = audit_module(module_id)
        lines += [f"## {module_id}", ""]
        if a["problems"]:
            lines += ["### Validation problems", ""]
            lines += [f"- {p}" for p in a["problems"]] + [""]
        else:
            lines += ["No structural validation problems.", ""]
        if a["unresolved"]:
            lines += ["### Sources explicitly unresolved "
                      "(section/document pending confirmation)", ""]
            for r in a["unresolved"]:
                lines.append(f"- `{r['id']}` — {_fmt_source(r)}")
            lines.append("")
        if a["unconfirmed"]:
            lines += ["### Rules whose source section is not pinpointed", ""]
            for r in a["unconfirmed"]:
                lines.append(f"- `{r['id']}` — {_fmt_source(r)}")
            lines.append("")
        if a["internal_tm"]:
            lines += ["### Timing/methodology rules on the internal "
                      "FieldProof source (evidence-completeness checks; "
                      "review whether any encode ecological claims)", ""]
            for r in a["internal_tm"]:
                lines.append(f"- `{r['id']}` — {r.get('title', '')}")
            lines.append("")
        if a["not_assessed"]:
            lines += ["### Protocol conditions explicitly not assessed "
                      "(professional-judgement limitation)", ""]
            for r in a["not_assessed"]:
                lines.append(f"- `{r['id']}` — {r.get('title', '')}")
                note = str(r.get("note") or "").strip()
                if note:
                    lines.append(f"  - Limitation: {note}")
            lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
