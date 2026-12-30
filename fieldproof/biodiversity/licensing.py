"""Licence classification and attribution helpers for external records.

Reference records carry per-record and per-dataset licence strings that are
frequently non-standard (e.g. "OGL", "CC BY 4.0", provider-specific terms).
This module classifies them conservatively: anything unrecognised is
"review_required" — callers must surface the raw licence text and never
imply unrestricted reuse.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading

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

COMMERCIAL_SCOPE = "commercial_use"

ALLOWED_PERMISSION_SCOPES = {
    COMMERCIAL_SCOPE,
}


class PermissionDecisionStoreError(RuntimeError):
    """Permission history cannot be safely read or written."""


_PERMISSION_DECISION_LOCK = threading.RLock()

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
        if low in ("true", "1"):
            return True
        if low in ("false", "0"):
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


def _load_permission_decisions(path) -> list[dict]:
    """
    Read permission history without silently discarding corruption.

    Missing file means there are no decisions yet.
    Corrupt or unreadable file blocks permission changes and exports.
    """

    try:
        raw = path.read_text(encoding="utf-8")

    except FileNotFoundError:
        return []

    except (OSError, UnicodeError) as exc:
        raise PermissionDecisionStoreError(
            "Permission decision history is unreadable. "
            "Permission operations are blocked."
        ) from exc

    try:
        data = json.loads(raw)

    except json.JSONDecodeError as exc:
        raise PermissionDecisionStoreError(
            "Permission decision history is corrupt. "
            "Restore it from backup before continuing."
        ) from exc

    if not isinstance(data, list):
        raise PermissionDecisionStoreError(
            "Permission decision history must contain a JSON list."
        )

    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise PermissionDecisionStoreError(
                f"Invalid permission decision at index {index}."
            )

        for key in (
            "source_id",
            "decision",
            "decided_by",
            "scope",
        ):
            if not item.get(key):
                raise PermissionDecisionStoreError(
                    f"Invalid permission decision at index "
                    f"{index}: missing {key}."
                )

        rid = item.get("record_id")
        if not isinstance(rid, str) or not rid.strip():
            raise PermissionDecisionStoreError(
                f"Invalid permission decision at index "
                f"{index}: missing record_id."
            )

    return data


def record_permission_decision(decision: dict) -> dict:
    """Append a licence/permission decision to the persisted record.

    Decisions are append-only: a later grant supersedes earlier ones by
    date, and revocations are recorded as new decisions rather than
    edits. Required fields: source_id, decision ("grant"/"deny"),
    decided_by, scope ("commercial_use") and record_id — an explicit
    "*" is required for a source-wide decision; a missing ID is never
    treated as a wildcard. Grants additionally require a licence,
    reference and evidence.
    """
    from datetime import datetime, timezone

    for key in (
        "source_id",
        "decision",
        "decided_by",
        "scope",
    ):
        if not decision.get(key):
            raise ValueError(
                f"permission decision missing '{key}'"
            )

    scope = str(decision["scope"]).strip().lower()

    if scope not in ALLOWED_PERMISSION_SCOPES:
        raise ValueError(
            f"Unsupported permission scope: {scope}"
        )

    if decision["decision"] not in ("grant", "deny"):
        raise ValueError(
            "decision must be 'grant' or 'deny'"
        )

    record_id = decision.get("record_id")
    if not isinstance(record_id, str) or not record_id.strip():
        raise ValueError(
            "record_id is required; "
            "use '*' for a source-wide decision."
        )

    if decision["decision"] == "grant":
        for field in ("licence", "reference", "evidence"):
            if not str(decision.get(field) or "").strip():
                raise ValueError(
                    f"Grant requires supporting {field}."
                )

    if decision.get("expires_at"):
        try:
            datetime.fromisoformat(
                str(decision["expires_at"]).replace(
                    "Z", "+00:00"
                )
            )
        except ValueError as exc:
            raise ValueError(
                "expires_at must be ISO-8601"
            ) from exc

    record = dict(decision)
    record["scope"] = scope
    record["record_id"] = record_id.strip()
    record.setdefault("licence", None)
    record.setdefault("reference", None)
    record.setdefault("evidence", None)
    record.setdefault("expires_at", None)

    record["decided_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    path = _decisions_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    with _PERMISSION_DECISION_LOCK:
        # Corrupt histories raise an error.
        # Never overwrite them with an empty list.
        existing = _load_permission_decisions(path)

        new_history = existing + [record]

        fd, temp_name = tempfile.mkstemp(
            prefix=".permission-decisions-",
            suffix=".tmp",
            dir=path.parent,
        )

        try:
            with os.fdopen(
                fd,
                "w",
                encoding="utf-8",
            ) as fh:
                json.dump(
                    new_history,
                    fh,
                    indent=2,
                    ensure_ascii=False,
                )

                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())

            os.replace(temp_name, path)

        except Exception as exc:
            try:
                os.unlink(temp_name)
            except OSError:
                pass

            raise PermissionDecisionStoreError(
                "Could not safely save permission history."
            ) from exc

    return record


def permission_decisions() -> list[dict]:
    """Read all permission decisions, oldest first."""

    path = _decisions_path()

    with _PERMISSION_DECISION_LOCK:
        return _load_permission_decisions(path)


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


def _decision_scope(decision: dict) -> str:
    return str(decision.get("scope") or "").strip().lower()


def _decision_record_key(decision: dict) -> str:
    rid = decision.get("record_id")

    if not isinstance(rid, str) or not rid.strip():
        return ""

    return rid.strip()


def _is_commercial_decision(decision: dict) -> bool:
    return (
        _decision_scope(decision)
        == COMMERCIAL_SCOPE
    )


def _decision_sort(decision: dict, position: int) -> tuple:
    return (str(decision.get("decided_at") or ""), position)


def _effective_grant(decision: dict) -> bool:
    if decision.get("decision") != "grant":
        return False

    required = (
        "licence",
        "reference",
        "evidence",
    )

    for key in required:
        value = decision.get(key)

        if not isinstance(value, str) or not value.strip():
            return False

    if _decision_scope(decision) != COMMERCIAL_SCOPE:
        return False

    if _decision_record_key(decision) == "":
        return False

    return not _decision_expired(decision)


def _effective_deny(decision: dict) -> bool:
    return decision.get("decision") == "deny" and not _decision_expired(decision)


def _source_commercial_decisions(source_id: str,
                                 decisions: list | None = None) -> list[dict]:
    source_decisions = (permission_decisions() if decisions is None
                        else decisions)
    return [d for d in source_decisions or []
            if isinstance(d, dict) and d.get("source_id") == source_id
            and _is_commercial_decision(d)]


def _latest_applicable_decisions(source_id: str, record_id,
                                 decisions: list | None = None) -> list[dict]:
    """Latest commercial decision per scope applicable to one record.

    ``record_id`` may be a specific ID; wildcard decisions (missing/``*``)
    apply to every record in the source. A later deny therefore revokes an
    earlier grant for the same commercial scope, including wildcard grants.
    """
    wanted = "*" if record_id in (None, "") else str(record_id)
    latest: dict[str, tuple] = {}
    for pos, decision in enumerate(
            _source_commercial_decisions(source_id, decisions)):
        rid = _decision_record_key(decision)
        if rid not in ("*", wanted):
            continue
        scope = _decision_scope(decision)
        sort = _decision_sort(decision, pos)
        if scope not in latest or sort >= latest[scope][0]:
            latest[scope] = (sort, decision)
    return [item[1] for item in latest.values()]


def verified_commercial_grants(source_id: str,
                               record_id: str | None = None) -> list[dict]:
    """Verified, unexpired commercial-use grants for a source/record.

    When ``record_id`` is supplied, wildcard and record-specific decisions
    are resolved to the latest applicable grant. Source-wide listings return
    grants that are not overridden by a later wildcard deny for the same
    scope; callers checking an individual record should pass ``record_id``
    or use :func:`has_verified_commercial_grant` with the raw decisions.
    """
    decisions = _source_commercial_decisions(source_id)
    if record_id is not None:
        return [d for d in _latest_applicable_decisions(
            source_id, record_id, decisions) if _effective_grant(d)]

    latest: dict[tuple, tuple] = {}
    for pos, decision in enumerate(decisions):
        key = (_decision_record_key(decision), _decision_scope(decision))
        sort = _decision_sort(decision, pos)
        if key not in latest or sort >= latest[key][0]:
            latest[key] = (sort, decision)
    out = []
    for (rid, _scope), (sort, decision) in latest.items():
        if not _effective_grant(decision):
            continue
        if rid != "*":
            wildcard = latest.get(("*", _scope))
            if wildcard and _effective_deny(wildcard[1]) \
                    and wildcard[0] > sort:
                continue
        out.append(decision)
    return out


def separate_permission_required(source: dict) -> bool:
    """True when the source's terms require a provider-specific grant
    beyond its dataset-level licence (e.g. NBN per-record terms)."""
    if not isinstance(source, dict):
        return False
    return bool(source.get("requires_permission")) or _permission_pending(source)


_RECORD_PERMISSION_PROVENANCE = {
    "record", "source_record", "provider_record", "adapter",
}


def has_verified_commercial_grant(source: dict, record: dict,
                                  permission_grants: list | None = None
                                  ) -> bool:
    """Whether verified permission covers this record's commercial reuse.

    Persisted grant/deny decisions are authoritative: the latest applicable
    decision per commercial scope wins, so a deny revokes an earlier grant.
    A provider-issued record flag (``commercial_use_allowed=True`` with a
    recognised non-restricted licence) also counts ONLY when
    ``commercial_use_provenance`` establishes that it came from the record
    itself — never from a dataset-wide manifest flag.
    """
    source_id = (source or {}).get("id") or (source or {}).get("source_id")
    record_id = (record or {}).get("record_id")
    decisions = (permission_grants if permission_grants is not None
                 else permission_decisions())
    for decision in _latest_applicable_decisions(
            source_id, record_id, decisions):
        if _effective_grant(decision):
            return True
    provenance = str((record or {}).get("commercial_use_provenance")
                     or "").strip().lower()
    if _flag((record or {}).get("commercial_use_allowed")) is True \
            and provenance in _RECORD_PERMISSION_PROVENANCE:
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
