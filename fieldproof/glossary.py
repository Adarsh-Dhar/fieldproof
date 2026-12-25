"""Consistent professional terminology for FieldProof findings and reviews.

Ecologists should not need to know internal node names or agent identifiers
to understand an audit outcome. This glossary is served verbatim by the API
and reused by the frontend.
"""

GLOSSARY = {
    "evidence_integrity": {
        "term": "Evidence integrity",
        "definition": "The assurance that evidence files are unchanged since "
                       "the audit captured them, verified by SHA-256 hashing "
                       "against the run's evidence manifest.",
    },
    "evidence_completeness": {
        "term": "Evidence completeness",
        "definition": "Whether all documentation the survey method requires "
                       "was supplied — not whether the evidence is correct.",
    },
    "coverage_gap": {
        "term": "Coverage gap",
        "definition": "A part of the site or survey period that the recorded "
                       "effort does not adequately cover.",
    },
    "unsupported_claim": {
        "term": "Unsupported claim",
        "definition": "A report statement that the supplied evidence does "
                       "not substantiate.",
    },
    "contradicted_claim": {
        "term": "Contradicted claim",
        "definition": "A report statement that the supplied evidence "
                       "directly refutes — for example an absence claim "
                       "where observations exist.",
    },
    "human_disposition": {
        "term": "Human disposition",
        "definition": "A reviewer's recorded decision on a finding "
                       "(confirm, dispute, not applicable, resolve), "
                       "attributed to an authenticated account.",
    },
    "finding_resolution": {
        "term": "Finding resolution",
        "definition": "Closure of a finding demonstrated by a passing "
                       "deterministic check in a subsequent audit — never "
                       "by manual override alone.",
    },
    "reaudit_verification": {
        "term": "Re-audit verification",
        "definition": "Comparison of a new audit against the last approved "
                       "baseline to establish which findings resolved, "
                       "persisted, or are new.",
    },
}


def as_list() -> list:
    return [{"id": k, **v} for k, v in GLOSSARY.items()]
