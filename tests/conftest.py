"""Shared pytest fixtures.

The API's RateLimitMiddleware instance lives on the module-level FastAPI app
and is shared by every TestClient in the session. Without a reset, request
counts accumulate across tests and unrelated tests start failing with 429s.
"""
import pytest

from fieldproof import api, config
from fieldproof.biodiversity import db as bio_db


@pytest.fixture(autouse=True)
def _isolate_reference_data(tmp_path, monkeypatch):
    """Keep biodiversity lookups off the local pack DB — it can be multi-GB
    and made endpoint tests crawl. Tests that need records use the ref_db
    fixture, which overrides these paths."""
    monkeypatch.setattr(config, "REFERENCE_DATA_DIR", tmp_path / "refdata")
    monkeypatch.setattr(config, "REFERENCE_DB",
                        tmp_path / "refdata" / "fieldproof_reference_data.sqlite")
    monkeypatch.setattr(bio_db, "PACKAGED_PACK", tmp_path / "nopack")


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """Clear the sliding-window counters before each test."""
    stack = getattr(api.app, "middleware_stack", None)
    seen = set()
    while stack is not None and id(stack) not in seen:
        seen.add(id(stack))
        if isinstance(stack, api.RateLimitMiddleware):
            with stack._lock:
                stack._hits.clear()
        stack = getattr(stack, "app", None)
    yield
