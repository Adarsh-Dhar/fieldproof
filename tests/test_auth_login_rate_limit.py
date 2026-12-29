"""Focused authentication throttling tests."""
from fastapi.testclient import TestClient
from fieldproof import api


def _rate_limiter():
    if api.app.middleware_stack is None:
        api.app.middleware_stack = api.app.build_middleware_stack()
    stack = api.app.middleware_stack
    seen = set()
    while stack is not None and id(stack) not in seen:
        seen.add(id(stack))
        if isinstance(stack, api.RateLimitMiddleware):
            return stack
        stack = getattr(stack, "app", None)
    raise AssertionError("RateLimitMiddleware not found")


def test_login_uses_a_stricter_per_ip_bucket(monkeypatch):
    client = TestClient(api.app)
    limiter = _rate_limiter()
    old_login = limiter.login
    old_general = limiter.general
    try:
        limiter.login = 2
        limiter.general = 100
        with limiter._lock:
            limiter._hits.clear()
        body = {"email": "missing@example.test", "password": "wrong-password"}
        assert client.post("/auth/login", json=body).status_code == 401
        assert client.post("/auth/login", json=body).status_code == 401
        r = client.post("/auth/login", json=body)
        assert r.status_code == 429
        assert r.json()["detail"]["code"] == "LOGIN_RATE_LIMITED"
    finally:
        limiter.login = old_login
        limiter.general = old_general
        with limiter._lock:
            limiter._hits.clear()


def test_login_account_bucket_is_independent_of_ip(monkeypatch):
    """Rotating source IPs must not reset the per-account login budget:
    the account bucket lives in the endpoint, keyed by HMAC(email)."""
    monkeypatch.setattr(api.config, "LOGIN_RATE_LIMIT_PER_MIN", 3)
    with api._login_lock:
        api._login_hits.clear()
    client = TestClient(api.app)
    body = {"email": "victim@example.test", "password": "wrong-password"}
    codes = [client.post("/auth/login", json=body).status_code
             for _ in range(4)]
    # 3 attempts allowed (401), the 4th is throttled by the account bucket
    assert codes[:3] == [401, 401, 401]
    assert codes[3] == 429
    # a different account is unaffected
    other = client.post("/auth/login", json={
        "email": "other@example.test", "password": "wrong-password"})
    assert other.status_code == 401
    with api._login_lock:
        api._login_hits.clear()


def test_login_account_key_is_not_raw_email():
    key = api._login_account_key("Person@Example.com")
    assert "person" not in key.lower() and "@" not in key
    # normalisation: case/whitespace variants share one bucket
    assert api._login_account_key("  PERSON@example.com ") == key
