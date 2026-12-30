"""Generate professional-review packs for the experimental survey rulebooks.

Each pack assembles, for one module:
  * the rulebook YAML (verbatim) and its SHA-256,
  * module/evidence schema (required files, columns, geo layers),
  * the deterministic checks the software actually runs,
  * guidance sources and AI-agent constraints,
  * a blank sign-off record for the reviewing ecologist.

Usage:  .venv/bin/python scripts/generate_review_packs.py
Output: review-packs/<module_id>.md  +  review-packs/README.md
"""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from fieldproof.surveys import registry  # noqa: E402
from fieldproof.surveys import rulebooks  # noqa: E402
from fieldproof.surveys import verification  # noqa: E402
from fieldproof.surveys.prompts import COMMON, OVERRIDES  # noqa: E402

OUT = ROOT / "review-packs"
NBW_ID = "england.nbw"

RULE_ID_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")

LIMITATIONS = """\
## Known limitations

- These rules audit **evidence integrity and traceability only**. They do not
  encode seasonal windows, effort adequacy, weather thresholds or other
  ecological protocol conditions; where a check cannot decide, it is reported
  for human review rather than pass/fail.
- The deterministic checks verify that required records exist, link correctly
  and are internally consistent. They do **not** verify that a survey was
  ecologically competent, that a species identification was correct, or that
  the underlying fieldwork was adequate.
- AI agents may only assess claims against supplied evidence IDs. They cannot
  certify compliance, approve a report, or convert missing evidence into a
  negative finding. All runs stop at the human-review gate.
- A rulebook marked `pending_ecologist_review` (or without a valid sign-off
  sidecar whose SHA-256 matches the file on disk) is a prototype and must not
  be represented as professionally validated.
"""

SIGNOFF_TEMPLATE = """\
## Sign-off record (to be completed by the reviewer)

| Field | Value |
|---|---|
| Reviewer full name | |
| Professional qualification / registration | |
| Registration body & number | |
| Rulebook file reviewed | `{rulebook_file}` |
| Rulebook SHA-256 | `{sha}` |
| Guidance documents reviewed | |
| Approved conditions or required changes | |
| Decision | approved / approved_with_conditions / changes_required |
| Date of review | |
| Signature | |

After genuine approval, set `meta.verification_status: verified` in the
rulebook YAML **and then freeze the file** — any later edit changes the
SHA-256 and invalidates this sign-off. Record the sign-off through the
FieldProof admin API (`POST /rulebooks/<module_id>/verification`) using an
authenticated administrator session.
"""


def rule_ids_in_source(module) -> list[str]:
    path = Path(module.__module__.replace(".", "/")).with_suffix(".py")
    # module.__module__ gives e.g. fieldproof.surveys.modules.gcn_edna
    src = (ROOT / path).read_text(encoding="utf-8")
    ids = set(RULE_ID_RE.findall(src))
    return sorted(i for i in ids if i != "UTF-8")


def build_pack(module) -> str:
    rb_path = Path(module.rulebook_path)
    rb_text = rb_path.read_text(encoding="utf-8")
    sha = verification.rulebook_sha256(rb_path)
    rb = yaml.safe_load(rb_text) or {}
    meta = rb.get("meta", {})
    rule_entries = rb.get("rules", [])
    rb_ids = {r.get("id") for r in rule_entries if isinstance(r, dict)}
    src_ids = set(rule_ids_in_source(module))

    L = []
    L.append(f"# Review pack — {module.display_name}")
    L.append("")
    L.append(f"- **Module ID:** `{module.id}`")
    L.append(f"- **Survey type:** `{module.survey_type}` · **Jurisdiction:** {module.jurisdiction}")
    L.append(f"- **Method:** {module.method}")
    L.append(f"- **Taxa:** {', '.join(module.taxa)}")
    L.append(f"- **Product role:** {meta.get('product_role', 'evidence_audit')}")
    L.append(f"- **Verification status:** `{meta.get('verification_status', 'unknown')}`")
    L.append(f"- **Rulebook version:** {meta.get('name', 'unnamed')}")
    L.append(f"- **Rulebook file:** `fieldproof/surveys/rules/{rb_path.name}`")
    L.append(f"- **Rulebook SHA-256:** `{sha}`")
    L.append(f"- **Protocol rules encoded:** {module.protocol_rules_encoded}")
    L.append("")
    L.append("## 1. Rulebook YAML (verbatim)")
    L.append("")
    L.append("```yaml")
    L.append(rb_text.rstrip())
    L.append("```")
    L.append("")
    L.append(f"{len(rule_entries)} rules defined. Rule IDs declared in the "
             f"YAML: {len(rb_ids)}.")
    L.append("")
    if src_ids - rb_ids:
        L.append("Rule IDs referenced by the module code but **not** declared "
                 "in the rulebook YAML (reviewer attention required): "
                 + ", ".join(f"`{i}`" for i in sorted(src_ids - rb_ids)))
        L.append("")
    L.append("## 2. Evidence schema")
    L.append("")
    L.append("| File | Record kind | Required columns | Optional file |")
    L.append("|---|---|---|---|")
    for t in module.tables:
        L.append(f"| `{t.filename}` | `{t.kind}` | "
                 + ", ".join(f"`{c}`" for c in sorted(t.required))
                 + f" | {'yes' if t.optional else 'no'} |")
    L.append("")
    L.append(f"Geo layers: " + ", ".join(f"`{g}`" for g in module.geo_layers))
    L.append("")
    L.append("## 3. Deterministic checks")
    L.append("")
    L.append("Check categories run by the module: "
             + ", ".join(f"`{k}`" for k in module.check_functions))
    L.append("")
    L.append("Rule IDs the module code can emit: "
             + ", ".join(f"`{i}`" for i in sorted(src_ids)))
    L.append("")
    L.append("## 4. Guidance sources")
    L.append("")
    for g in module.guidance_sources:
        enc = "encoded into checks" if g.get("encoded") else "**listed only — not encoded into deterministic checks**"
        L.append(f"- {g.get('title', 'untitled')} — {g.get('url', 'no URL')} ({enc})")
    L.append("")
    L.append("## 5. AI-agent constraints")
    L.append("")
    L.append("Module-specific agent context:")
    L.append("")
    L.append("> " + module.agent_context.replace("\n", "\n> "))
    L.append("")
    L.append("Standing agent rules (verbatim from `fieldproof/surveys/prompts.py`):")
    L.append("")
    L.append("```")
    L.append(COMMON.strip())
    L.append("```")
    L.append("")
    L.append("Per-role overrides:")
    L.append("")
    for role, text in OVERRIDES.items():
        L.append(f"**{role}:**")
        L.append("")
        L.append("```")
        L.append(text.strip())
        L.append("```")
        L.append("")
    L.append(LIMITATIONS)
    L.append("## 6. Test evidence")
    L.append("")
    L.append("- Live Gemini smoke run (single synthetic variant): "
             "`acceptance-results/live-modules-2026-12-30/` — pipeline "
             "completed, decision pending at human-review gate.")
    L.append("- Live Gemini acceptance (NBW only): "
             "`acceptance-results/live-gemini-acceptance-2026-12-30/` — "
             "37/37 invariants.")
    L.append("- Offline per-module evaluation: "
             "`acceptance-results/module-eval-offline-2026-12-30/`.")
    L.append("- **Outstanding:** dedicated clean and flawed live fixture "
             "pairs for this module.")
    L.append("")
    L.append(SIGNOFF_TEMPLATE.format(rulebook_file=rb_path.name, sha=sha))
    return "\n".join(L) + "\n"


def main():
    OUT.mkdir(exist_ok=True)
    packs = []
    for m in registry.list_modules():
        if m.id == NBW_ID:
            continue
        slug = m.id.replace("england.", "")
        path = OUT / f"{slug}.md"
        path.write_text(build_pack(m), encoding="utf-8")
        packs.append((m.id, path.name))
    index = ["# Rulebook review packs", "",
             "One pack per experimental (non-NBW) survey module. Each pack "
             "contains the rulebook YAML with its SHA-256, the evidence schema, "
             "the deterministic checks implemented, guidance sources, AI-agent "
             "constraints and a blank sign-off record.", "",
             "| Module | Pack |", "|---|---|"]
    index += [f"| `{mid}` | [{name}](./{name}) |" for mid, name in packs]
    index += ["",
              "All rulebooks are `pending_ecologist_review`. A pack is not "
              "approval — genuine sign-off by a qualified ecologist plus an "
              "authenticated admin API record is required before a module can "
              "be represented as verified.", ""]
    (OUT / "README.md").write_text("\n".join(index), encoding="utf-8")
    print(f"Wrote {len(packs)} packs to {OUT}")


if __name__ == "__main__":
    main()
