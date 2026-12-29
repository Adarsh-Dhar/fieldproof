"""Licence/permission gating: downloading never grants commercial reuse."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fieldproof import config  # noqa: E402
from fieldproof.biodiversity import licensing  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_decisions(tmp_path, monkeypatch):
    """Permission decisions must never touch the real reference_data dir."""
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", tmp_path / "refdata")


def _src(**kw):
    base = {"id": "x", "license": "CC BY 4.0"}
    base.update(kw)
    return base


def test_open_licence_allows_commercial():
    assert licensing.allows_commercial_use(_src()) is True
    assert licensing.allows_commercial_use(_src(license="OGL v3.0")) is True


def test_cc_by_nc_blocks_commercial():
    src = _src(license="CC BY-NC 4.0")
    assert licensing.allows_commercial_use(src) is False
    try:
        licensing.check_source_permission(src, commercial_use=True)
        raise AssertionError("expected PermissionError")
    except PermissionError:
        pass
    # non-commercial check still passes for research use
    licensing.check_source_permission(src, commercial_use=False)


def test_requires_permission_blocks_until_flagged():
    src = _src(requires_permission=True)
    assert licensing.allows_commercial_use(src) is False
    # A commercial_use_allowed flag must NEVER override a pending
    # provider-permission requirement or a contradictory licence.
    src2 = _src(requires_permission=True, commercial_use_allowed=True)
    assert licensing.allows_commercial_use(src2) is False
    src3 = _src(license="CC BY-NC 4.0", commercial_use_allowed=True)
    assert licensing.allows_commercial_use(src3) is False
    src4 = _src(permission_status="pending", commercial_use_allowed=True)
    assert licensing.allows_commercial_use(src4) is False


def test_unknown_or_missing_licence_blocked():
    assert licensing.allows_commercial_use(_src(license="")) is False
    assert licensing.allows_commercial_use(_src(license=None)) is False
    assert licensing.allows_commercial_use(
        _src(license="some bespoke provider terms")) is False
    # even an explicit flag cannot rescue an unclassifiable licence
    assert licensing.allows_commercial_use(
        _src(license="", commercial_use_allowed=True)) is False


def test_mixed_nbn_style_source_requires_record_checks():
    src = _src(id="nbn_mixed",
               license="Per-record licences vary (CC0, CC BY, OGL, CC BY-NC)",
               requires_permission=True, commercial_use_allowed=True,
               permission_status="pending")
    assert licensing.allows_commercial_use(src) is False
    # record-level decisions
    good = {"record_id": "r1", "licence": "CC BY 4.0",
            "commercial_use_allowed": True}
    nc = {"record_id": "r2", "licence": "CC BY-NC 4.0"}
    unlicensed = {"record_id": "r3", "licence": ""}
    unknown_src_record = {"record_id": "r4", "licence": "CC BY 4.0"}
    # per-record provider licence is the applicable permission here
    assert licensing.allows_record_commercial_use(good, src) is True
    assert licensing.allows_record_commercial_use(nc, src) is False
    assert licensing.allows_record_commercial_use(unlicensed, src) is False
    assert licensing.allows_record_commercial_use(
        unknown_src_record, None) is False


def test_verified_permission_grant_allows_pending_source():
    src = _src(id="pending_src", requires_permission=True,
               permission_status="pending")
    record = {"record_id": "r9", "licence": "CC BY 4.0"}
    assert licensing.allows_record_commercial_use(record, src) is False
    grant = licensing.record_permission_decision({
        "source_id": "pending_src", "record_id": "r9",
        "decision": "grant", "decided_by": "licensing.officer",
        "scope": "commercial_use", "licence": "CC BY 4.0",
        "reference": "provider-ticket-123"})
    assert grant["decided_at"]
    assert licensing.allows_record_commercial_use(record, src) is True
    # a grant for a different record does not apply
    other = {"record_id": "r10", "licence": "CC BY 4.0"}
    assert licensing.allows_record_commercial_use(other, src) is False
    # explicit deny wins over nothing: deny then re-grant ordering
    licensing.record_permission_decision({
        "source_id": "pending_src", "record_id": "r10",
        "decision": "deny", "decided_by": "licensing.officer",
        "scope": "commercial_use"})
    assert licensing.allows_record_commercial_use(other, src) is False


def test_explicit_false_flag_wins():
    assert licensing.allows_commercial_use(
        _src(license="CC BY 4.0", commercial_use_allowed=False)) is False


def test_permission_summary_states():
    s = licensing.permission_summary(
        _src(access="data_request_required",
             access_status="awaiting_provider_permission",
             requires_permission=True))
    assert s["access_status"] == "awaiting_provider_permission"
    assert s["permission_status" if "permission_status" in s else "requires_permission"] is True
