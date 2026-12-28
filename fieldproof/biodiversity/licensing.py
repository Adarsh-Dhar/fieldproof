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
