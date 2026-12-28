"""Licence/permission gating: downloading never grants commercial reuse."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fieldproof.biodiversity import licensing  # noqa: E402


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
    src2 = _src(requires_permission=True, commercial_use_allowed=True)
    assert licensing.allows_commercial_use(src2) is True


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
