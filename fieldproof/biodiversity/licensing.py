"""Licence classification and attribution helpers for external records.

Reference records carry per-record and per-dataset licence strings that are
frequently non-standard (e.g. "OGL", "CC BY 4.0", provider-specific terms).
This module classifies them conservatively: anything unrecognised is
"review_required" — callers must surface the raw licence text and never
imply unrestricted reuse.
"""
from __future__ import annotations

CLASSES = ("permissive", "attribution_required", "review_required", "restricted")

_PERMISSIVE_MARKERS = (
    "cc0", "public domain", "pddl", "odc-odbl", "odbl",
)
_ATTRIBUTION_MARKERS = (
    "cc by", "cc-by", "cc_by", "ogl", "open government licence",
    "creative commons attribution",
)
_RESTRICTED_MARKERS = (
    "non-commercial", "noncommercial", "nc-", "-nc", "all rights reserved",
    "no derivative", "nd-", "-nd", "proprietary", "confidential",
)


def classify(licence: str | None) -> str:
    """Conservative licence class for display/export gating."""
    text = (licence or "").strip().lower()
    if not text:
        return "review_required"
    if any(m in text for m in _RESTRICTED_MARKERS):
        return "restricted"
    if any(m in text for m in _ATTRIBUTION_MARKERS):
        return "attribution_required"
    if any(m in text for m in _PERMISSIVE_MARKERS):
        return "permissive"
    return "review_required"


def attribution_for(record: dict) -> str:
    """Best-effort attribution string for a record/dataset."""
    parts = [record.get("attribution") or record.get("source_provider") or "",
             record.get("dataset_title") or ""]
    licence = record.get("licence") or ""
    if licence:
        parts.append(f"licence: {licence}")
    return " — ".join(p for p in parts if p) or "attribution not supplied"


# ------------------------------------------------------- permission gating --

def allows_commercial_use(source: dict) -> bool:
    """Whether a manifest source entry permits commercial reuse.

    Conservative: an explicit ``commercial_use_allowed`` flag wins; otherwise
    restricted licences (e.g. CC BY-NC) and permission-gated sources deny
    commercial use. Downloading a file never grants reuse rights by itself.
    """
    flag = source.get("commercial_use_allowed")
    if flag is True or (isinstance(flag, str) and flag.lower() == "true"):
        return True
    if flag is False or (isinstance(flag, str) and flag.lower() == "false"):
        return False
    if source.get("requires_permission"):
        return False
    return classify(source.get("license")) != "restricted"


def check_source_permission(source: dict, commercial_use: bool = False) -> None:
    """Raise PermissionError when reuse terms do not cover the intended use."""
    if commercial_use and not allows_commercial_use(source):
        raise PermissionError(
            f"Dataset '{source.get('id', 'unknown')}' does not have confirmed "
            "commercial reuse permission. Restricted/non-commercial sources "
            "require provider permission before commercial use.")


def permission_summary(source: dict) -> dict:
    """Access/permission state for status reporting — never implies a failed
    download when the real state is 'awaiting provider permission'."""
    return {
        "source_id": source.get("id"),
        "access": source.get("access"),
        "access_status": source.get("access_status"),
        "commercial_use_allowed": allows_commercial_use(source),
        "requires_permission": bool(source.get("requires_permission")),
        "access_permission_ref": source.get("access_permission_ref"),
        "sensitive_location_policy": source.get("sensitive_location_policy"),
    }
