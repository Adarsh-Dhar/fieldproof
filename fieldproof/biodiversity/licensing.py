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

from .. import config  # noqa: E402

# Licence classes that can ever support commercial reuse. "review_required"
# (missing or unrecognised licence text) is blocked pending review — a
# dataset-wide boolean can never substitute for an identifiable licence.
_COMMERCIAL_OK_CLASSES = ("permissive", "attribution_required")

_PENDING_STATUSES = {
    "pending", "requested", "awaiting_provider_permission",
    "awaiting permission", "under_review", "in_review",
}


def _flag(value) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low == "true":
            return True
        if low == "false":
            return False
    return None


def _permission_pending(source: dict) -> bool:
    for key in ("permission_status", "access_status", "status"):
        status = str(source.get(key) or "").strip().lower()
        if status in _PENDING_STATUSES:
            return True
    return False


def allows_commercial_use(source: dict) -> bool:
    """Whether a manifest source entry permits commercial reuse.

    Conservative: an explicit ``commercial_use_allowed=False`` always
    denies, and ``True`` can NEVER override a restricted/unrecognised
    licence or a pending provider-permission requirement. Only sources
    whose licence classifies as permissive or attribution-required —
    with no permission gate — allow commercial reuse.
    """
    if not isinstance(source, dict):
        return False
    if _flag(source.get("commercial_use_allowed")) is False:
        return False
    licence_class = classify(source.get("license")
                             or source.get("licence"))
    if licence_class not in _COMMERCIAL_OK_CLASSES:
        return False
    if source.get("requires_permission") or _permission_pending(source):
        return False
    return True


# ------------------------------------------- permission-decision records --

def _decisions_path():
    return config.REFERENCE_DATA_DIR / "permission_decisions.json"


def record_permission_decision(decision: dict) -> dict:
    """Append a licence/permission decision to the persisted record.

    Decisions are append-only: a later grant supersedes earlier ones by
    date, and revocations are recorded as new decisions rather than
    edits. Required fields: source_id, decision ("grant"/"deny"),
    decided_by, scope (e.g. "commercial_use"). Optional: record_id,
    licence, reference, evidence, expires_at.
    """
    from datetime import datetime, timezone
    import json
    for key in ("source_id", "decision", "decided_by", "scope"):
        if not decision.get(key):
            raise ValueError(f"permission decision missing '{key}'")
    if decision["decision"] not in ("grant", "deny"):
        raise ValueError("decision must be 'grant' or 'deny'")
    record = dict(decision)
    record.setdefault("record_id", None)
    record.setdefault("licence", None)
    record.setdefault("reference", None)
    record.setdefault("evidence", None)
    record.setdefault("expires_at", None)
    record["decided_at"] = datetime.now(timezone.utc).isoformat()
    path = _decisions_path()
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(existing, list):
            existing = []
    except (OSError, ValueError):
        existing = []
    existing.append(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    tmp.replace(path)
    return record


def permission_decisions() -> list[dict]:
    """All recorded permission decisions (oldest first)."""
    import json
    try:
        data = json.loads(_decisions_path().read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _decision_expired(decision: dict) -> bool:
    from datetime import datetime, timezone
    expires = decision.get("expires_at")
    if not expires:
        return False
    try:
        exp = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return exp <= datetime.now(timezone.utc)
    except ValueError:
        return True  # unparseable expiry cannot be relied on


def verified_commercial_grants(source_id: str,
                               record_id: str | None = None) -> list[dict]:
    """Verified, unexpired commercial-use grants for a source/record.

    Latest decision per (record_id, scope) wins: a 'deny' or expired
    grant removes earlier grants for the same scope.
    """
    latest: dict = {}
    for d in permission_decisions():
        if d.get("source_id") != source_id:
            continue
        if "commercial" not in str(d.get("scope") or "").lower():
            continue
        key = (d.get("record_id"), str(d.get("scope")))
        decided = str(d.get("decided_at") or "")
        if key not in latest or decided >= str(
                latest[key].get("decided_at") or ""):
            latest[key] = d
    out = []
    for d in latest.values():
        if d.get("decision") != "grant" or _decision_expired(d):
            continue
        rid = d.get("record_id")
        if record_id is None or rid in (None, "", "*") \
                or rid == record_id:
            out.append(d)
    return out


def separate_permission_required(source: dict) -> bool:
    """True when the source's terms require a provider-specific grant
    beyond its dataset-level licence (e.g. NBN per-record terms)."""
    if not isinstance(source, dict):
        return False
    return bool(source.get("requires_permission")) or _permission_pending(source)


def has_verified_commercial_grant(source: dict, record: dict,
                                  permission_grants: list | None = None
                                  ) -> bool:
    """Whether a verified permission decision covers this record's
    commercial reuse.

    A persisted grant/deny decision record is the authoritative source.
    A provider-issued licence flag on the record itself
    (``commercial_use_allowed=True`` with a recognised non-restricted
    licence) also counts as the applicable permission — but never a
    dataset-wide flag and never a pending-permission source without a
    matching grant.
    """
    source_id = (source or {}).get("id") or (source or {}).get("source_id")
    record_id = (record or {}).get("record_id")
    grants = (permission_grants if permission_grants is not None
              else verified_commercial_grants(source_id, record_id))
    for g in grants or []:
        rid = g.get("record_id")
        if rid in (None, "", "*") or rid == record_id:
            return True
    # Provider-issued per-record permission: the record's own licence
    # was already validated by the caller; an explicit record-level
    # commercial flag is the provider's grant for that record.
    if _flag((record or {}).get("commercial_use_allowed")) is True:
        rec_class = classify((record or {}).get("licence")
                             or (record or {}).get("license"))
        if rec_class in _COMMERCIAL_OK_CLASSES:
            return True
    return False


def allows_record_commercial_use(record: dict, source: dict | None,
                                 permission_grants: list | None = None
                                 ) -> bool:
    """Record-level commercial-reuse decision.

    Every record must individually establish permission: a registered
    source, a recognised non-restricted record licence, a non-restricted
    source licence, and — where the source requires separate provider
    permission — a verified grant covering this use and record.
    """
    if source is None:
        return False
    if _flag(record.get("commercial_use_allowed")) is False:
        return False
    record_license = record.get("licence") or record.get("license")
    if not record_license:
        return False
    if classify(record_license) not in _COMMERCIAL_OK_CLASSES:
        return False
    source_class = classify(source.get("license") or source.get("licence"))
    # A clean source licence with no permission gate needs nothing more.
    # Anything else — restricted/unknown source licence, separate provider
    # permission, or a pending permission status — requires a verified
    # grant covering this record's commercial use.
    grant_needed = (source_class not in _COMMERCIAL_OK_CLASSES
                    or separate_permission_required(source))
    if grant_needed and not has_verified_commercial_grant(
            source, record, permission_grants):
        return False
    return True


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
