"""Shared pytest fixtures.

The API's RateLimitMiddleware instance lives on the module-level FastAPI app
and is shared by every TestClient in the session. Without a reset, request
counts accumulate across tests and unrelated tests start failing with 429s.
"""
import pytest

from fieldproof import api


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
