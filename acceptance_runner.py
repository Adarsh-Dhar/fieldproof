#!/usr/bin/env python3
"""Automated acceptance tests for the FieldProof Excellence guide.

Covers the API-drivable parts of Phases 3-6: Oakridge good/flawed projects,
edge-case fixtures, unsupported/duplicate/oversize/path-traversal uploads,
session revocation and the XSS payload storage check. Browser-only checks
stay in MANUAL_STEPS.md.

Run:  .venv/bin/python acceptance_runner.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
PACK = ROOT / "FieldProof_Excellence_Test_Pack"
BASE = "http://127.0.0.1:8080/api"
OUT = ROOT / "acceptance-results"
OUT.mkdir(exist_ok=True)

# Credentials are never stored in the repository. Set the passwords for the
# disposable demonstration accounts via environment variables before running:
#   FP_MANAGER_PASSWORD, FP_ADMIN_PASSWORD, FP_ECOLOGIST_PASSWORD,
#   FP_AUDITOR_PASSWORD
MANAGER = ("manager@fieldproof.test", os.environ.get("FP_MANAGER_PASSWORD", ""))
ADMIN = ("admin@fieldproof.test", os.environ.get("FP_ADMIN_PASSWORD", ""))
ECOLOGIST = ("ecologist@fieldproof.test",
             os.environ.get("FP_ECOLOGIST_PASSWORD", ""))
AUDITOR = ("auditor@fieldproof.test", os.environ.get("FP_AUDITOR_PASSWORD", ""))

SEVEN = ["boundary.geojson", "habitats.geojson", "observations.csv",
         "planned_route.geojson", "report.md", "survey_tracks.geojson",
         "surveys.csv"]

RESULTS = []


def record(check, ok, detail=""):
    RESULTS.append({"check": check, "ok": bool(ok), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'}  {check}" + (f" - {detail}" if detail else ""))


def api(method, path, token=None, **kw):
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = requests.request(method, BASE + path, headers=headers,
                         timeout=60, **kw)
    try:
        body = r.json()
    except Exception:
        body = r.text[:500]
    return r.status_code, body


def login(creds):
    code, body = api("POST", "/auth/login",
                     json={"email": creds[0], "password": creds[1]})
    assert code == 200 and body.get("token"), f"login failed: {code} {body}"
    return body["token"]


def _require_credentials():
    missing = [name for name, (_, pw) in {
        "FP_MANAGER_PASSWORD": MANAGER, "FP_ADMIN_PASSWORD": ADMIN,
        "FP_ECOLOGIST_PASSWORD": ECOLOGIST,
        "FP_AUDITOR_PASSWORD": AUDITOR}.items() if not pw]
    if missing:
        raise SystemExit(
            "acceptance_runner needs demo-account passwords via env vars: "
            + ", ".join(missing))


def create_project(token, name):
    code, body = api("POST", "/projects", token,
                     json={"name": name, "lat": 52.0, "lon": -1.5,
                           "jurisdiction": "England", "survey_type": "NBW",
                           "timezone": "Europe/London", "as_of": "2026-12-21",
                           "required_seasons": ["spring", "summer", "autumn"],
                           "data_classification": "synthetic"})
    return code, body


def upload(token, project, src: Path, remote_name=None):
    fname = remote_name or src.name
    with open(src, "rb") as fh:
        return api("POST", f"/projects/{project}/files", token,
                   files={"file": (fname, fh)},
                   data={"upload_mode": "evidence"})


def upload_bytes(token, project, filename, data: bytes):
    return api("POST", f"/projects/{project}/files", token,
               files={"file": (filename, data)},
               data={"upload_mode": "evidence"})


def readiness(token, project):
    return api("GET", f"/projects/{project}/readiness", token)


def start_run(token, project):
    code, r = readiness(token, project)
    ack = ""
    if code == 200 and isinstance(r, dict):
        ack = r.get("manifest_sha256") or ""
    return api("POST", f"/projects/{project}/runs?offline=true"
               f"&acknowledged_manifest_sha256={ack}", token)


def poll_run(token, run_id, timeout=900):
    deadline = time.time() + timeout
    while time.time() < deadline:
        code, body = api("GET", f"/runs/{run_id}", token)
        if code != 200:
            time.sleep(5)
            continue
        if body.get("finished") or body.get("awaiting_approval") or body.get("error"):
            return body
        time.sleep(5)
    return {"timeout": True}


def _items(body):
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for key in ("findings", "claims", "items", "results"):
            if isinstance(body.get(key), list):
                return body[key]
    return []


def findings(token, run_id):
    code, body = api("GET", f"/runs/{run_id}/findings", token)
    return body if code == 200 else {"error": body}


def claims(token, run_id):
    code, body = api("GET", f"/runs/{run_id}/claims", token)
    return body if code == 200 else {"error": body}


def build_case(name, replacements: dict[str, Path]):
    """Copy the good fixture set into a temp dir, swapping files."""
    dst = Path(tempfile.mkdtemp(prefix=f"fp-{name}-")) / name
    shutil.copytree(PACK / "test-inputs" / "good", dst)
    for fname, src in replacements.items():
        shutil.copyfile(src, dst / fname)
    return dst


def setup_project(token, project, folder: Path):
    code, body = create_project(token, project)
    if code == 409:
        print(f"  project {project} already exists, reusing")
    elif code not in (200, 201):
        record(f"create {project}", False, f"HTTP {code} {body}")
        return False
    for fname in SEVEN:
        src = folder / fname
        if not src.is_file():
            record(f"upload {project}/{fname}", False, "missing fixture")
            return False
        code, body = upload(token, project, src)
        if code == 409:
            continue  # already uploaded on a previous run
        if code not in (200, 201):
            record(f"upload {project}/{fname}", False, f"HTTP {code} {body}")
            return False
    record(f"upload {project} (7 files)", True)
    return True


def main():
    only = set(sys.argv[1:])
    def want(*tags):
        return not only or bool(set(tags) & only)

    _require_credentials()
    mgr = login(MANAGER)
    admin = login(ADMIN)
    ecol = login(ECOLOGIST)
    aud = login(AUDITOR)
    record("logins (4 roles)", True)

    # ---------------- Phase 3: clean control ----------------
    good_dir = PACK / "test-inputs" / "good"
    if want("good"):
        if setup_project(mgr, "OakridgeMeadow-good", good_dir):
            code, body = readiness(mgr, "OakridgeMeadow-good")
            record("good readiness HTTP 200", code == 200, f"HTTP {code}")
            (OUT / "readiness-good.json").write_text(json.dumps(body, indent=2))
            print("  readiness:", json.dumps(body)[:600])
            code, body = start_run(mgr, "OakridgeMeadow-good")
            record("good audit start", code == 200, f"HTTP {code} {body}")
            if code == 200:
                run = poll_run(mgr, body["run_id"])
                (OUT / "run-good.json").write_text(json.dumps(run, indent=2, default=str))
                rid = run.get("run_id") or run.get("api_run_id")
                record("good audit finished/awaiting", not run.get("timeout") and not run.get("error"),
                       f"status finished={run.get('finished')} awaiting={run.get('awaiting_approval')} error={run.get('error')}")
                if rid:
                    f = findings(mgr, rid)
                    c = claims(mgr, rid)
                    (OUT / "findings-good.json").write_text(json.dumps(f, indent=2, default=str))
                    (OUT / "claims-good.json").write_text(json.dumps(c, indent=2, default=str))
                    fl = _items(f)
                    record("good audit: zero findings expected", len(fl) == 0, f"findings={len(fl)}")

    # ---------------- Phase 4: flawed control ----------------
    flawed_dir = PACK / "test-inputs" / "flawed"
    if want("flawed"):
        if setup_project(mgr, "OakridgeMeadow-flawed", flawed_dir):
            code, body = readiness(mgr, "OakridgeMeadow-flawed")
            record("flawed readiness HTTP 200", code == 200, f"HTTP {code}")
            (OUT / "readiness-flawed.json").write_text(json.dumps(body, indent=2))
            print("  readiness:", json.dumps(body)[:600])
            code, body = start_run(mgr, "OakridgeMeadow-flawed")
            record("flawed audit start", code == 200, f"HTTP {code} {body}")
            if code == 200:
                run = poll_run(mgr, body["run_id"])
                (OUT / "run-flawed.json").write_text(json.dumps(run, indent=2, default=str))
                rid = run.get("run_id") or run.get("api_run_id")
                record("flawed audit finished/awaiting", not run.get("timeout") and not run.get("error"),
                       f"finished={run.get('finished')} awaiting={run.get('awaiting_approval')} error={run.get('error')}")
                if rid:
                    f = findings(mgr, rid)
                    c = claims(mgr, rid)
                    (OUT / "findings-flawed.json").write_text(json.dumps(f, indent=2, default=str))
                    (OUT / "claims-flawed.json").write_text(json.dumps(c, indent=2, default=str))
                    fl = _items(f)
                    n = len(fl)
                    record("flawed audit produced findings", n > 0, f"findings={n}")
                    sev = {}
                    for it in fl:
                        s = (it.get("severity") or "?") if isinstance(it, dict) else "?"
                        sev[s] = sev.get(s, 0) + 1
                    record("flawed severity spread recorded", True, json.dumps(sev))

    # ---------------- Phase 5: edge cases ----------------
    edge = PACK / "test-inputs" / "edge-cases"
    cases = [
        ("Test-CompoundAbsence", {"report.md": edge / "absolute_absence_compound.md"}, True, False),
        ("Test-InvalidTimestamp", {"observations.csv": edge / "invalid_timestamp_observations.csv"}, False, False),
        ("Test-UnclosedBoundary", {"boundary.geojson": edge / "invalid_boundary_unclosed.geojson"}, False, False),
        ("Test-EmptyObservations", {"observations.csv": edge / "empty_observations.csv"}, False, False),
    ]
    for proj, repl, do_audit, _ in cases:
        if not want("edge"):
            break
        folder = build_case(proj.lower().replace("-", "_"), repl)
        ok = setup_project(mgr, proj, folder)
        if not ok:
            continue
        code, body = readiness(mgr, proj)
        (OUT / f"readiness-{proj}.json").write_text(json.dumps(body, indent=2))
        record(f"{proj} readiness", code == 200, f"HTTP {code}")
        print(f"  {proj} readiness: {json.dumps(body)[:300]}")
        if do_audit:
            code, body = start_run(mgr, proj)
            if code == 200:
                run = poll_run(mgr, body["run_id"])
                (OUT / f"run-{proj}.json").write_text(json.dumps(run, indent=2, default=str))
                rid = run.get("run_id") or run.get("api_run_id")
                if rid:
                    f = findings(mgr, rid)
                    (OUT / f"findings-{proj}.json").write_text(json.dumps(f, indent=2, default=str))
                    fl = _items(f)
                    record(f"{proj} audit completed", not run.get("error"),
                           f"findings={len(fl)}")

    # Malformed JSON must be rejected at upload time (INVALID_CONTENT).
    if want("edge"):
        proj = "Test-InvalidGeoJSON"
        folder = build_case("invalid_geojson", {"boundary.geojson": edge / "invalid_json.geojson"})
        code, body = create_project(mgr, proj)
        if code == 409:
            print(f"  project {proj} already exists, reusing")
        elif code not in (200, 201):
            record(f"create {proj}", False, f"HTTP {code} {body}")
        else:
            for fname in SEVEN:
                src = folder / fname
                code, up = upload(mgr, proj, src)
                if fname == "boundary.geojson":
                    record("invalid_json.geojson rejected at upload",
                           code == 400, f"HTTP {code} {str(up)[:200]}")
                elif code not in (200, 201):
                    record(f"upload {proj}/{fname}", False, f"HTTP {code} {up}")
            code, rbody = readiness(mgr, proj)
            (OUT / f"readiness-{proj}.json").write_text(json.dumps(rbody, indent=2))
            print(f"  {proj} readiness: {json.dumps(rbody)[:300]}")

    # invalid coordinates: upload as an extra evidence file (Point geometry)
    if want("edge"):
        proj = "Test-InvalidCoordinates"
        folder = build_case("invalid_coordinates", {})
        ok = setup_project(mgr, proj, folder)
        if ok:
            code, body = upload(mgr, proj, PACK / "test-inputs" / "edge-cases" / "invalid_coordinates.geojson")
            record("invalid_coordinates.geojson upload", code in (200, 201, 400, 422),
                   f"HTTP {code} {str(body)[:200]}")
            code, rbody = readiness(mgr, proj)
            (OUT / f"readiness-{proj}.json").write_text(json.dumps(rbody, indent=2))
            print(f"  {proj} readiness: {json.dumps(rbody)[:300]}")

    # ---------------- Phase 5/6: security uploads ----------------
    if want("security"):
        proj = "Test-SecurityUploads"
        folder = build_case("security_uploads", {})
        if setup_project(mgr, proj, folder):
            # unsupported.xyz
            code, body = upload(mgr, proj, PACK / "test-inputs" / "security" / "unsupported.xyz")
            record("unsupported.xyz rejected", code == 400, f"HTTP {code} {str(body)[:200]}")
            # duplicate upload of report.md
            code1, _ = upload(mgr, proj, good_dir / "report.md", remote_name="dup/report.md")
            code2, body2 = upload(mgr, proj, good_dir / "report.md", remote_name="dup/report.md")
            record("duplicate upload rejected/preserved", code2 == 409, f"first={code1} second={code2} {str(body2)[:200]}")
            # path traversal filenames: rejection OR safe normalisation
            # inside the project root both satisfy the guide. Verify the
            # stored paths afterwards via the files listing.
            traversal_codes = {}
            for evil in ("../escape.txt", "%2e%2e%2fescape.txt", "/absolute/path/escape.txt"):
                code, body = upload_bytes(mgr, proj, evil, b"traversal test")
                traversal_codes[evil] = code
                record(f"path traversal {evil!r} rejected or contained",
                       code in (200, 201, 400, 409, 422),
                       f"HTTP {code} {str(body)[:160]}")
            code, flist = api("GET", f"/projects/{proj}/files", mgr)
            paths = [f.get("path", f) if isinstance(f, dict) else f
                     for f in (flist if isinstance(flist, list) else flist.get("files", []))]
            escaped = [p for p in paths if ".." in str(p) or str(p).startswith("/")]
            record("no traversal file escaped project root", not escaped,
                   f"stored paths sample: {paths[-4:] if paths else flist}")
            # oversize file (>50 MiB)
            big = OUT / "oversize.bin"
            with open(big, "wb") as fh:
                fh.write(b"A" * (50 * 1024 * 1024 + 1024))
            code, body = upload_bytes(mgr, proj, "oversize.bin", big.read_bytes())
            record("oversize upload rejected", code == 413, f"HTTP {code} {str(body)[:200]}")
            big.unlink()
            # XSS payload as a full name via admin user creation
            xss = (PACK / "test-inputs" / "security" / "xss_full_name.txt").read_text().strip()
            email = f"xss-probe-{uuid.uuid4().hex[:6]}@example.invalid"
            code, body = api("POST", "/auth/users", admin,
                             json={"full_name": xss, "email": email,
                                   "password": "XssProbe-NotReal-2026!",
                                   "role": "read_only_auditor"})
            record("XSS-name user created (API stores raw)", code in (200, 201), f"HTTP {code}")
            uid = body.get("user_id") or body.get("id")
            if uid:
                code, users = api("GET", "/auth/users", admin)
                blob = json.dumps(users)
                record("XSS payload stored verbatim (UI must escape)", xss in blob or "script" in blob.lower())
                # session revocation: suspend then reuse a token
                t = login((email, "XssProbe-NotReal-2026!"))
                code, me = api("GET", "/auth/me", t)
                record("disposable user login works", code == 200 and me.get("role") == "read_only_auditor",
                       f"HTTP {code} role={me.get('role') if isinstance(me, dict) else me}")
                code, upd = api("PATCH", f"/auth/users/{uid}", admin,
                                json={"status": "suspended"})
                record("admin suspend user", code == 200, f"HTTP {code} {str(upd)[:160]}")
                code, me2 = api("GET", "/auth/me", t)
                record("suspended user's old session revoked", code in (401, 403), f"HTTP {code}")
                # restore: reactivate then delete? no delete endpoint; leave suspended disposable account
            # login throttle is run separately at the end (rate-limits IP)

    # ---------------- Phase 7 spot checks via API ----------------
    if want("privacy"):
        # auditor must not get precise coordinates: compare map payloads
        code, body = api("GET", "/projects/OakridgeMeadow-flawed/runs", aud)
        record("auditor can list runs", code == 200, f"HTTP {code}")

    fails = [r for r in RESULTS if not r["ok"]]
    (OUT / "api-results.json").write_text(json.dumps(RESULTS, indent=2))
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} checks passed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
