#!/usr/bin/env python3
"""Non-destructive role/authorization smoke probe for a local FieldProof instance.

Prompts for four existing local accounts. Does not create/delete projects or
change user roles. Login throttling is a separate opt-in test because it
briefly rate-limits the caller IP.
"""
from __future__ import annotations
import argparse, getpass, json, sys, urllib.error, urllib.request
from dataclasses import dataclass

ROLES = ("administrator", "project_manager", "ecologist_reviewer", "read_only_auditor")

@dataclass
class Response:
    status: int
    body: object

def request(base: str, path: str, method="GET", token=None, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            try: body = json.loads(raw.decode()) if raw else None
            except Exception: body = raw.decode(errors="replace")
            return Response(r.status, body)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try: body = json.loads(raw.decode()) if raw else None
        except Exception: body = raw.decode(errors="replace")
        return Response(e.code, body)
    except Exception as e:
        return Response(0, str(e))

def check(label, condition, detail=""):
    print(f"{'PASS' if condition else 'FAIL'}  {label}" + (f" - {detail}" if detail else ""))
    return bool(condition)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base-url", default="http://127.0.0.1:8080/api")
    p.add_argument("--check-login-throttle", action="store_true")
    p.add_argument("--confirm-rate-limit", action="store_true")
    a = p.parse_args()
    if a.check_login_throttle and not a.confirm_rate_limit:
        p.error("login throttle temporarily limits this caller IP; add --confirm-rate-limit to proceed")

    cfg = request(a.base_url, "/auth/config")
    if not check("auth config reachable", cfg.status == 200, f"HTTP {cfg.status}"):
        return 2
    registration = isinstance(cfg.body, dict) and cfg.body.get("registration_enabled") is False
    failures = 0
    failures += not check("self-service registration disabled", registration, str(cfg.body))
    reg_public = request(a.base_url, "/auth/register", "POST", payload={
        "full_name": "Security Probe", "email": "fieldproof-security-probe@example.invalid",
        "password": "NotARealAccount-OnlyForProbe-2026!"})
    # With production authentication enabled, the public unauthenticated route
    # can be rejected by the auth dependency first (401); when authenticated,
    # the handler must explicitly return 404 because registration is disabled.
    failures += not check("anonymous registration is not available", reg_public.status in (401, 404), f"HTTP {reg_public.status}")

    sessions = {}
    identities = {}
    for role in ROLES:
        print(f"\nEnter existing {role} account")
        email = input("Email: ").strip()
        password = getpass.getpass("Password: ")
        login = request(a.base_url, "/auth/login", "POST", payload={"email": email, "password": password})
        if login.status != 200 or not isinstance(login.body, dict) or not login.body.get("token"):
            failures += not check(f"{role} login", False, f"HTTP {login.status}: {login.body}")
            continue
        token = login.body["token"]
        sessions[role] = token
        if role == "administrator":
            reg_auth = request(a.base_url, "/auth/register", "POST", token=token, payload={
                "full_name": "Security Probe", "email": "fieldproof-security-probe@example.invalid",
                "password": "NotARealAccount-OnlyForProbe-2026!"})
            failures += not check("authenticated registration remains disabled", reg_auth.status == 404, f"HTTP {reg_auth.status}")
        me = request(a.base_url, "/auth/me", token=token)
        ident = me.body if isinstance(me.body, dict) else {}
        identities[role] = ident
        ok = me.status == 200 and ident.get("role") == role
        failures += not check(f"{role} identity and role", ok, f"HTTP {me.status}; role={ident.get('role')}; credentials={ident.get('credentials_status')}")
        users = request(a.base_url, "/auth/users", token=token)
        expected = 200 if role == "administrator" else 403
        failures += not check(f"{role} user-management boundary", users.status == expected, f"expected HTTP {expected}, got {users.status}")
        approval = request(a.base_url, "/runs/__permission_probe__/approval", "POST", token=token,
                           payload={"decision":"approve","reviewer":"Permission probe","comment":"Non-destructive authorization probe","acknowledge":True})
        if role in ("project_manager", "read_only_auditor"):
            failures += not check(f"{role} cannot approve", approval.status == 403, f"HTTP {approval.status}")
        pdf = request(a.base_url, "/runs/__permission_probe__/report.pdf", token=token)
        if role == "read_only_auditor":
            failures += not check("read-only auditor cannot export PDF", pdf.status == 403, f"HTTP {pdf.status}")
        zipr = request(a.base_url, "/runs/__permission_probe__/evidence.zip", token=token)
        if role == "read_only_auditor":
            failures += not check("read-only auditor cannot export source ZIP", zipr.status == 403, f"HTTP {zipr.status}")
        if role == "read_only_auditor":
            create = request(a.base_url, "/projects", "POST", token=token, payload={
                "name":"__fieldproof_permission_probe__", "lat":52.0, "lon":-1.5,
                "jurisdiction":"England", "survey_type":"NBW", "timezone":"Europe/London",
                "as_of":"2026-12-21", "required_seasons":["spring","summer","autumn"],
                "data_classification":"synthetic"})
            failures += not check("read-only auditor cannot create projects", create.status == 403, f"HTTP {create.status}")

    if a.check_login_throttle:
        print("\nTesting login throttle with a non-existent account. This can limit this IP for 60 seconds.")
        results = []
        for _ in range(12):
            r = request(a.base_url, "/auth/login", "POST", payload={
                "email":"throttle-probe-nonexistent@example.invalid", "password":"not-a-password"})
            results.append(r.status)
        failures += not check("login attempts are rate limited", 429 in results, f"statuses={results}")

    print("\nScope warning: this application is currently a single shared workspace. The probe does not establish project-level tenant isolation.")
    print(f"\nSecurity probe: {failures} failed assertion(s)")
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
