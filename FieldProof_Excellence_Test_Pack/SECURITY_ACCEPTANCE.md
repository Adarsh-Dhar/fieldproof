# Security Acceptance Protocol

Scope: authenticated local, single-workspace FieldProof. This pack does not certify multi-tenant/project-membership isolation.

## Role matrix

| Capability | Administrator | Project manager | Verified ecologist reviewer | Read-only auditor |
|---|---:|---:|---:|---:|
| Manage users | Allow | Deny | Deny | Deny |
| Create/edit projects | Allow | Allow | According to current RBAC | Deny |
| Upload/delete evidence | Allow | Allow | Deny under current role model | Deny |
| Start audit | Allow | Allow | Deny under current role model | Deny |
| Review findings | Allow* | Deny | Allow when credential verified | Deny |
| Approve audit | Allow* | Deny | Allow when credential verified | Deny |
| Update remediation | Allow | Allow | Allow | Deny |
| Read reports | Allow | Allow | Allow | Allow |
| View Markdown report content (`reports.read`) | Allow | Allow | Allow | Allow |
| Explicit Markdown download button (`reports.export`) | Allow | Allow | Allow | Hidden |
| Export PDF | Allow | Allow | Allow | Deny |
| Export original evidence ZIP | Allow | Role/credential policy applies | Allow when credential verified | Deny |
| View precise ecological coordinates | Allow | Deny | Allow when credential verified | Deny |

`*` Administrator approval/review policy is governed by the actual permission and professional-credential checks. Test the installed configuration; do not infer from the role label alone.

## Automated probe

```bash
python3 scripts/security_probe.py --base-url http://127.0.0.1:8080/api
```

The script prompts for role-specific account credentials. It does not print passwords and does not create or delete records.

Optional per-IP throttle check (run last; may throttle your local IP for 60 seconds):

```bash
python3 scripts/security_probe.py --base-url http://127.0.0.1:8080/api --check-login-throttle --confirm-rate-limit
```

## Manual security suite

| ID | Attack/test | Expected |
|---|---|---|
| SEC-01 | Anonymous GET `/auth/users` | 401/403 |
| SEC-02 | Non-admin GET `/auth/users` | 403 |
| SEC-03 | Public POST `/auth/register` when disabled | 404; UI signup link hidden |
| SEC-04 | Read-only POST `/projects` | 403 |
| SEC-05 | Project-manager POST approval | 403 |
| SEC-06 | Auditor PDF export | 403 |
| SEC-07 | Auditor evidence ZIP export | 403 |
| SEC-07a | Auditor Markdown report view | Allowed by `reports.read`; this is read access, not a separate download entitlement |
| SEC-07b | Auditor explicit Export Markdown UI action | Hidden without `reports.export`; content visible to a reader can still be copied manually |
| SEC-08 | Unverified ecologist finding review/approval | 403 |
| SEC-09 | Verified reviewer legitimate decision | Allowed, actor ID and timestamp persisted |
| SEC-10 | Suspend user while logged in | Existing session immediately rejected |
| SEC-11 | Change user's role | Previous sessions revoked; re-login reflects new role |
| SEC-12 | 12 rapid bad logins from same IP | Dedicated login limiter returns 429; verify no account enumeration |
| SEC-13 | XSS string in display name | Displayed as escaped text; no script execution |
| SEC-14 | Path traversal file path | Rejected; no write/read outside project root |
| SEC-15 | Duplicate upload | Existing evidence preserved, duplicate rejected/skipped explicitly |
| SEC-16 | File > configured maximum (default 50 MB) | Rejected before persistent write; no partial artifact |
| SEC-17 | Unsupported extension | Rejected with a clear unsupported-type message |
| SEC-18 | ZIP download without precise-location permission | 403 |
| SEC-19 | PDF default export | Exact observation coordinates absent unless explicitly permitted/selected |
| SEC-20 | Audit execution trace | No raw prompts, full evidence bodies, credentials or precise coordinates |

## Safe test inputs

- XSS string: `test-inputs/security/xss_full_name.txt` (use a disposable test account only).
- Path traversal example: `test-inputs/security/path_traversal_filename.txt` (test through path parameter validation; never create an actual file outside the project root).
- Duplicate upload procedure: `test-inputs/security/duplicate_upload_instructions.txt`.
- Unsupported extension: `test-inputs/security/unsupported.xyz`.
- Oversize upload: create a sparse file using `scripts/generate_oversize_fixture.py`; default is one byte above 50 MiB.

Do not test path traversal against the host filesystem with shell commands that write outside the disposable test directory. Use the app's upload/delete APIs and verify the project root remains unchanged.

## Scope limitations to disclose

The current architecture is a shared local workspace; users with `projects.read` can see workspace projects. This is not project-level tenant isolation. To claim multi-tenant security, a future architecture must introduce project membership/tenant scoping at every project, run, evidence, map, trace, report and export endpoint, with cross-tenant negative tests.

Markdown report content is intentionally readable by `reports.read` users. The UI's explicit download button is gated by `reports.export`, but content already visible in a browser cannot be made impossible to copy. Do not present this as a robust anti-exfiltration boundary.
