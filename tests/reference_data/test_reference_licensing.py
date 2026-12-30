"""Licence/permission gating: downloading never grants commercial reuse."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACK = Path(__file__).resolve().parents[2] / "reference_data"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PACK))

from adapters import common  # noqa: E402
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
    # record-level decisions: the provider flag counts only with provenance
    good = {"record_id": "r1", "licence": "CC BY 4.0",
            "commercial_use_allowed": True,
            "commercial_use_provenance": "source_record"}
    inherited_flag = {"record_id": "r1b", "licence": "CC BY 4.0",
                      "commercial_use_allowed": True}
    nc = {"record_id": "r2", "licence": "CC BY-NC 4.0"}
    unlicensed = {"record_id": "r3", "licence": ""}
    unknown_src_record = {"record_id": "r4", "licence": "CC BY 4.0"}
    assert licensing.allows_record_commercial_use(good, src) is True
    # A bare flag with no record-level provenance is not a provider grant.
    assert licensing.allows_record_commercial_use(inherited_flag, src) is False
    assert licensing.allows_record_commercial_use(nc, src) is False
    assert licensing.allows_record_commercial_use(unlicensed, src) is False
    assert licensing.allows_record_commercial_use(
        unknown_src_record, None) is False


def test_dataset_commercial_flag_is_not_inherited_as_record_grant():
    src = _src(id="nbn_bird_occurrence_search", provider="NBN Atlas",
               title="NBN bird occurrences",
               license="Per-record licences vary (CC0, CC BY, OGL, CC BY-NC)",
               requires_permission=True, commercial_use_allowed=True,
               permission_status="pending")
    meta = common.source_meta(src)
    assert meta["dataset_commercial_use_allowed"] == "true"
    assert meta["commercial_use_allowed"] == ""
    assert meta["commercial_use_provenance"] == ""
    record = {"record_id": "nbn:1", "licence": "CC BY 4.0",
              "commercial_use_allowed": meta["commercial_use_allowed"],
              "dataset_commercial_use_allowed":
                  meta["dataset_commercial_use_allowed"],
              "commercial_use_provenance": meta["commercial_use_provenance"]}
    assert licensing.allows_record_commercial_use(record, src, []) is False

    row = common.make_row(src, {"scientific_name": "Turdus merula",
                                "commercial_use_allowed": "true"},
                          "nbn.csv", 2)
    assert row["dataset_commercial_use_allowed"] == "true"
    assert row["commercial_use_allowed"] == "true"
    assert row["commercial_use_provenance"] == "source_record"


def test_verified_permission_grant_allows_pending_source():
    src = _src(id="pending_src", requires_permission=True,
               permission_status="pending")
    record = {"record_id": "r9", "licence": "CC BY 4.0"}
    assert licensing.allows_record_commercial_use(record, src) is False
    grant = licensing.record_permission_decision({
        "source_id": "pending_src", "record_id": "r9",
        "decision": "grant", "decided_by": "licensing.officer",
        "scope": "commercial_use", "licence": "CC BY 4.0",
        "reference": "provider-ticket-123",
        "evidence": "permission-document-1"})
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


def test_permission_decision_revocation_latest_wins():
    src = _src(id="revoke_src", requires_permission=True,
               permission_status="pending")
    r1 = {"record_id": "r1", "licence": "CC BY 4.0"}
    r2 = {"record_id": "r2", "licence": "CC BY 4.0"}
    base = {"source_id": "revoke_src", "decision": "grant",
            "decided_by": "licensing.officer", "scope": "commercial_use",
            "licence": "CC BY 4.0", "reference": "provider-ref-1",
            "evidence": "permission-document-1"}
    licensing.record_permission_decision(base | {"record_id": "*"})
    assert licensing.allows_record_commercial_use(r1, src) is True
    assert licensing.allows_record_commercial_use(r2, src) is True

    licensing.record_permission_decision(base | {
        "record_id": "r1", "decision": "deny"})
    assert licensing.allows_record_commercial_use(r1, src) is False
    assert licensing.allows_record_commercial_use(r2, src) is True

    licensing.record_permission_decision(base | {
        "record_id": "*", "decision": "deny"})
    assert licensing.allows_record_commercial_use(r1, src) is False
    assert licensing.allows_record_commercial_use(r2, src) is False


def test_noncommercial_scope_is_not_commercial():
    assert licensing._is_commercial_decision({
        "scope": "commercial_use"
    })

    assert not licensing._is_commercial_decision({
        "scope": "noncommercial_use"
    })

    assert not licensing._is_commercial_decision({
        "scope": "not_commercial_use"
    })

    assert not licensing._is_commercial_decision({
        "scope": "commercial_use_extra"
    })


def test_unknown_permission_scope_is_rejected():
    with pytest.raises(ValueError):
        licensing.record_permission_decision({
            "source_id": "source-1",
            "record_id": "record-1",
            "decision": "grant",
            "decided_by": "admin-1",
            "scope": "noncommercial_use",
            "licence": "CC BY 4.0",
            "reference": "provider-ref-1",
            "evidence": "permission-document-1",
        })


def test_grant_requires_provider_evidence():
    with pytest.raises(ValueError):
        licensing.record_permission_decision({
            "source_id": "source-1",
            "record_id": "record-1",
            "decision": "grant",
            "decided_by": "admin-1",
            "scope": "commercial_use",
            "licence": "CC BY 4.0",
        })


def test_corrupt_permission_history_is_not_overwritten(tmp_path):
    path = tmp_path / "refdata" / "permission_decisions.json"
    path.parent.mkdir(parents=True)

    original = "{ this is not valid JSON"

    path.write_text(original, encoding="utf-8")

    with pytest.raises(
        licensing.PermissionDecisionStoreError
    ):
        licensing.record_permission_decision({
            "source_id": "source-1",
            "record_id": "record-1",
            "decision": "grant",
            "decided_by": "admin-1",
            "scope": "commercial_use",
            "licence": "CC BY 4.0",
            "reference": "provider-ref-1",
            "evidence": "document-1",
        })

    assert path.read_text(encoding="utf-8") == original


def test_corrupt_permission_history_cannot_authorise_grant(tmp_path):
    path = tmp_path / "refdata" / "permission_decisions.json"
    path.parent.mkdir(parents=True)
    path.write_text("{broken", encoding="utf-8")

    with pytest.raises(
        licensing.PermissionDecisionStoreError
    ):
        licensing.permission_decisions()


def test_explicit_false_flag_wins():
    assert licensing.allows_commercial_use(
        _src(license="CC BY 4.0", commercial_use_allowed=False)) is False


def test_historical_grant_without_record_id_cannot_authorise(tmp_path):
    """A legacy grant with no record_id must not become a wildcard."""
    orphan = {
        "source_id": "s", "decision": "grant", "decided_by": "admin",
        "scope": "commercial_use", "licence": "CC BY 4.0",
        "reference": "provider-ref", "evidence": "evidence-file",
    }
    src = _src(id="s", requires_permission=True,
               permission_status="pending")
    record = {"record_id": "any-record", "licence": "CC BY 4.0"}

    # Even if such a decision reaches the evaluator, it authorises nothing.
    assert licensing.has_verified_commercial_grant(
        src, record, [orphan]) is False
    assert licensing._latest_applicable_decisions(
        "s", "any-record", [orphan]) == []

    # Persisted history containing it fails closed as corrupt.
    path = tmp_path / "refdata" / "permission_decisions.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps([orphan]), encoding="utf-8")

    with pytest.raises(licensing.PermissionDecisionStoreError):
        licensing.permission_decisions()
    with pytest.raises(licensing.PermissionDecisionStoreError):
        licensing.verified_commercial_grants("s", "any-record")
    with pytest.raises(licensing.PermissionDecisionStoreError):
        licensing.record_permission_decision({
            "source_id": "s", "record_id": "*",
            "decision": "deny", "decided_by": "admin",
            "scope": "commercial_use"})
    assert json.loads(path.read_text(encoding="utf-8")) == [orphan]


def test_permission_decision_requires_record_id():
    with pytest.raises(ValueError):
        licensing.record_permission_decision({
            "source_id": "source-1",
            "decision": "deny",
            "decided_by": "admin-1",
            "scope": "commercial_use"})


def test_permission_summary_states():
    s = licensing.permission_summary(
        _src(access="data_request_required",
             access_status="awaiting_provider_permission",
             requires_permission=True))
    assert s["access_status"] == "awaiting_provider_permission"
    assert s["permission_status" if "permission_status" in s else "requires_permission"] is True
