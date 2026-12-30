"""Per-module rulebooks, provenance validation and verification paths."""

import yaml
from pathlib import Path

from .. import config
from .registry import DEFAULT_ID, get_module

CATEGORIES = {"coverage", "timing", "methodology", "integrity", "claim"}
RULE_TYPES = {"deterministic", "review_required", "not_assessed"}
SOURCE_STATUSES = {"verified", "unresolved", "internal", "unknown"}
IMPL_STATUSES = {"encoded", "partially_encoded", "not_encoded"}
SEVERITIES = {"low", "medium", "high", "critical"}
REVIEWER_STATUSES = {"pending_ecologist_review", "verified",
                     "rejected", "superseded"}

# Rule-id suffixes that place a rule in a deterministic check node. Used
# only to normalise legacy entries; new rulebooks declare ``category``.
_CATEGORY_SUFFIXES = {
    "coverage": ("EVIDENCE-PRESENT", "LOCATION", "UNIT-COVERAGE",
                 "POND-SAMPLED", "REFUGE-CHECKED", "REACH-SAMPLED",
                 "ROUTE-MAP", "HABITAT-MAP"),
    "timing": ("CHRONOLOGY", "CHECK-BEFORE-DEPLOY", "REFUGE-BEDDING"),
    "claim": ("CLAIM-ABSENCE-LIMIT",),
    "integrity": ("-ID", "-LINK", "-TAXON", "-COUNT", "-DUPLICATE",
                  "PRESENCE-RECORDED", "RESULT-COMPLETE",
                  "RESULT-CONFLICT", "RESULT-UNREADABLE",
                  "POSITIVE-RESULT", "BREEDING-EVIDENCE"),
}


def rulebook_path(module_id: str):
    """Resolve the actual deployed rulebook file."""
    module = get_module(module_id)

    if module.id == DEFAULT_ID:
        return config.RULEBOOK.resolve()

    return module.rulebook_path.resolve()


def _infer_category(rule_id: str) -> str:
    # Effort-count methodology rules must not be mistaken for the
    # integrity "counts are whole numbers" checks.
    if rule_id.endswith(("VISIT-COUNT", "TUBE-COUNT")):
        return "methodology"
    for category, suffixes in _CATEGORY_SUFFIXES.items():
        if any(rule_id.endswith(s) for s in suffixes):
            return category
    return "methodology"


def _is_internal_source(source: dict) -> bool:
    return (source.get("source_status") == "internal"
            or str(source.get("publisher") or "").strip() == "FieldProof")


def _normalise_rule(rule: dict, meta: dict) -> dict:
    """Fill structured provenance defaults on a rulebook rule.

    Explicit values in the YAML always win; these defaults only guarantee
    the B1 schema keys exist so downstream consumers and validation see a
    uniform shape.
    """
    rid = str(rule.get("id") or "")
    rule.setdefault("category", _infer_category(rid))
    rule_type = rule.get("rule_type")
    if rule_type not in RULE_TYPES:
        # Legacy vocabulary -> deterministic engine outcome.
        rule["rule_type"] = ("not_assessed" if "NOT-ASSESSED" in rid
                             else "deterministic")
    rule.setdefault("severity", "medium")
    rule.setdefault("reviewer_status",
                    meta.get("reviewer_status", "pending_ecologist_review"))

    applicability = rule.setdefault("applicability", {})
    applicability.setdefault("jurisdiction", meta.get("jurisdiction"))
    applicability.setdefault(
        "methods",
        list(meta.get("method_ids") or [meta.get("survey_type") or ""]))
    applicability.setdefault("taxa", [])

    source = rule.setdefault("source", {})
    for key, value in (meta.get("default_source") or {}).items():
        source.setdefault(key, value)

    implementation = rule.setdefault("implementation", {})
    category = rule["category"]
    code_refs = meta.get("code_refs") or {}
    implementation.setdefault(
        "status",
        "not_encoded" if rule["rule_type"] == "not_assessed"
        else "encoded")
    implementation.setdefault("code_ref", code_refs.get(category))
    implementation.setdefault("test_ref", meta.get("test_ref"))
    return rule


def load_rulebook(module_id: str) -> dict:
    """Load the survey-specific rulebook."""
    module = get_module(module_id)
    path = rulebook_path(module_id)

    data = yaml.safe_load(path.read_text(encoding="utf-8"))

    meta = data.get("meta", {})

    if module.id != DEFAULT_ID:
        if meta.get("module_id") != module.id:
            raise ValueError(
                f"{path.name} does not belong to {module.id}"
            )

        meta.setdefault("reviewer_status", "pending_ecologist_review")
        for rule in data["rules"]:
            _normalise_rule(rule, meta)

    return data


def _repo_root() -> Path:
    # fieldproof/surveys/rulebooks.py -> repo root is three levels up.
    return Path(__file__).resolve().parents[2]


def _verify_code_ref(code_ref: str) -> str:
    """Return '' when ``path::name`` resolves to a real attribute."""
    path, _, name = code_ref.partition("::")
    if not name:
        return "must be 'path::name'"
    target = _repo_root() / path.strip()
    if not target.is_file():
        return f"file {path!r} does not exist"
    try:
        import importlib
        rel = target.resolve().relative_to(_repo_root().resolve())
        module_name = ".".join(rel.with_suffix("").parts)
        module = importlib.import_module(module_name)
    except Exception as exc:  # noqa: BLE001 - report any import failure
        return f"cannot be imported ({type(exc).__name__})"
    if not hasattr(module, name.strip()):
        return f"has no attribute {name!r}"
    return ""


def _verify_test_ref(test_ref: str) -> str:
    """Return '' when ``path::test`` names a real test function."""
    path, _, name = test_ref.partition("::")
    if not name:
        return "must be 'path::name'"
    target = _repo_root() / path.strip()
    if not target.is_file():
        return f"file {path!r} does not exist"
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as exc:
        return f"cannot be read ({type(exc).__name__})"
    if f"def {name.strip()}" not in text:
        return f"has no test function {name!r}"
    return ""


def validate_rulebook(module_id: str) -> list[str]:
    """Structural provenance problems for a module rulebook.

    Returns a list of human-readable problems; an empty list means every
    rule carries the B1 metadata and every ecological source reference is
    either complete or explicitly ``source_status: unresolved``. The NBW
    rulebook uses its own established per-rule schema and is not checked
    here.
    """
    module = get_module(module_id)
    if module.id == DEFAULT_ID:
        return []

    data = load_rulebook(module_id)
    meta = data.get("meta", {})
    rules = data.get("rules") or []
    problems: list[str] = []

    method_ids = set(meta.get("method_ids") or [])
    jurisdiction = meta.get("jurisdiction")

    if meta.get("verification_status") == "verified" \
            and not str(meta.get("verified_by") or "").strip():
        problems.append(
            "meta.verification_status is 'verified' but verified_by "
            "is empty — a rulebook is never verified by loading or "
            "testing alone")

    for rule in rules:
        rid = str(rule.get("id") or "<missing id>")

        category = rule.get("category")
        if category not in CATEGORIES:
            problems.append(f"{rid}: category {category!r} not in "
                            f"{sorted(CATEGORIES)}")
        rule_type = rule.get("rule_type")
        if rule_type not in RULE_TYPES:
            problems.append(f"{rid}: rule_type {rule_type!r} not in "
                            f"{sorted(RULE_TYPES)}")
        if rule.get("severity") not in SEVERITIES:
            problems.append(f"{rid}: severity {rule.get('severity')!r} "
                            f"not in {sorted(SEVERITIES)}")
        if rule.get("reviewer_status") not in REVIEWER_STATUSES:
            problems.append(f"{rid}: reviewer_status "
                            f"{rule.get('reviewer_status')!r} not in "
                            f"{sorted(REVIEWER_STATUSES)}")

        source = rule.get("source") or {}
        source_status = source.get("source_status")
        if source_status is not None and source_status not in SOURCE_STATUSES:
            problems.append(f"{rid}: source_status {source_status!r} "
                            f"not in {sorted(SOURCE_STATUSES)}")

        ecological = category in ("timing", "methodology") \
            and not _is_internal_source(source)
        if ecological:
            if source_status == "unresolved":
                # Explicitly unresolved sources must stay non-committal.
                if rule_type == "deterministic":
                    problems.append(
                        f"{rid}: source is unresolved but rule_type is "
                        "'deterministic' — an unverified requirement "
                        "must be review_required or not_assessed")
            else:
                missing = [k for k in ("publisher", "document_title",
                                       "section", "url")
                           if not str(source.get(k) or "").strip()]
                if missing:
                    problems.append(
                        f"{rid}: ecological rule source missing "
                        f"{', '.join(missing)}")

        implementation = rule.get("implementation") or {}
        impl_status = implementation.get("status")
        if impl_status is not None and impl_status not in IMPL_STATUSES:
            problems.append(f"{rid}: implementation.status "
                            f"{impl_status!r} not in {sorted(IMPL_STATUSES)}")
        if impl_status == "encoded":
            code_ref = str(implementation.get("code_ref") or "")
            if not code_ref.strip():
                problems.append(f"{rid}: encoded rule has no code_ref")
            else:
                problem = _verify_code_ref(code_ref)
                if problem:
                    problems.append(f"{rid}: code_ref {code_ref!r} "
                                    f"{problem}")
            test_ref = str(implementation.get("test_ref") or "")
            if not test_ref.strip():
                problems.append(f"{rid}: encoded rule has no test_ref")
            else:
                problem = _verify_test_ref(test_ref)
                if problem:
                    problems.append(f"{rid}: test_ref {test_ref!r} "
                                    f"{problem}")
        if rule_type == "deterministic" \
                and impl_status == "not_encoded":
            problems.append(
                f"{rid}: deterministic rule is not encoded — it would "
                "be silently treated as unassessed")

        applicability = rule.get("applicability") or {}
        appl_jurisdiction = applicability.get("jurisdiction")
        if appl_jurisdiction and jurisdiction \
                and appl_jurisdiction != jurisdiction:
            problems.append(
                f"{rid}: applicability.jurisdiction "
                f"{appl_jurisdiction!r} does not match module "
                f"jurisdiction {jurisdiction!r}")
        for method in applicability.get("methods") or []:
            if method_ids and method not in method_ids:
                problems.append(
                    f"{rid}: applicability method {method!r} is not a "
                    f"declared method_id {sorted(method_ids)}")

    return problems


def rulebook_quality(module_id: str) -> dict:
    """Summary of rule implementation/source coverage for one module."""
    data = load_rulebook(module_id)
    rules = data.get("rules") or []
    by_impl: dict[str, int] = {}
    external = unresolved = 0
    for rule in rules:
        impl = (rule.get("implementation") or {}).get("status") \
            or "not_encoded"
        by_impl[impl] = by_impl.get(impl, 0) + 1
        source = rule.get("source") or {}
        if not _is_internal_source(source):
            external += 1
            if source.get("source_status") == "unresolved":
                unresolved += 1
    methodology_encoded = sum(
        1 for r in rules
        if r.get("category") == "methodology"
        and (r.get("implementation") or {}).get("status") == "encoded")
    methodology_total = sum(
        1 for r in rules if r.get("category") == "methodology")
    return {
        "rules": len(rules),
        "by_implementation": by_impl,
        "external_source_rules": external,
        "unresolved_source_rules": unresolved,
        "methodology_rules": methodology_total,
        "methodology_encoded_rules": methodology_encoded,
        "validation_problems": validate_rulebook(module_id),
    }


def rule_summary(module_id: str) -> str:
    """Compact trusted description of the module's rulebook.

    Built from the rulebook itself so agent instructions reflect what the
    deterministic checks actually cover for this module. Encoded,
    review-required and explicitly not-assessed requirements stay
    distinct; agents must not collapse them into "all checks passed" or
    "nothing was checked".
    """
    data = load_rulebook(module_id)
    meta = data.get("meta", {})
    methods = ", ".join(meta.get("method_ids") or []) \
        or str(meta.get("survey_type") or "")
    lines = [
        "Trusted module rulebook summary "
        f"(module {meta.get('module_id') or module_id}; "
        f"methods: {methods or 'unspecified'}; "
        f"jurisdiction: {meta.get('jurisdiction') or 'unspecified'}):",
    ]
    rules = data.get("rules") or []
    groups = (
        ("deterministic checks that ran or can run", "deterministic"),
        ("review-required checks (findings need ecologist judgement)",
         "review_required"),
        ("requirements explicitly NOT assessed by this module",
         "not_assessed"),
    )
    for label, rule_type in groups:
        members = [r for r in rules if r.get("rule_type") == rule_type]
        lines.append(f"{label}:")
        if not members:
            lines.append("  (none)")
            continue
        for r in members:
            rid = r.get("id") or "<missing id>"
            title = str(r.get("title") or "").strip()
            category = r.get("category") or "?"
            impl = (r.get("implementation") or {}).get("status") or "?"
            source = r.get("source") or {}
            src = ""
            if source.get("document_title"):
                src = (f" — source: {source.get('publisher') or '?'}: "
                       f"{source['document_title']}"
                       + (f" ({source['section']})"
                          if source.get("section") else ""))
            lines.append(f"  - {rid} [{category}/{r.get('severity') or '?'},"
                         f" impl:{impl}]: {title}{src}")
    return "\n".join(lines)


def find_rule(module_id: str, rule_id: str) -> dict:
    return next(
        (
            rule
            for rule in load_rulebook(module_id)["rules"]
            if rule["id"] == rule_id
        ),
        {"error": "unknown rule"},
    )
