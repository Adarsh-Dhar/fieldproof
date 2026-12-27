# Known gaps and declared scope

## Declared product scope

- England.
- Night-time Bat Walkover survey (NBW) evidence auditing.
- BCT fourth-edition rulebook reference with the cited 25 March 2024 amendment.
- Local, single shared workspace for this development/test build.
- Synthetic demonstration/test data only until professional and operational controls are accepted.
- Evidence audit and review support, not regulatory certification or a substitute for ecological judgement.

## Known or previously reported defects requiring retest

| ID | Issue | Severity | Required disposition |
|---|---|---:|---|
| K-001 | Backend restart while awaiting approval may leave reservation/recovery state inconsistent | High | Reproduce and prove recoverable; otherwise fix before Excellent Docker score |
| K-002 | Evidence files list did not reload after refresh/project selection | High | Hardening patch adds refetch; verify in Docker UI |
| K-003 | Compound non-detection + absolute-absence sentence could escape guard | High | Hardening patch updates matcher; run regression tests and live claim test |
| K-004 | Public self-registration was enabled by default | Medium | Hardening patch disables by default; verify `/auth/config` and POST endpoint |
| K-005 | Login lacked a dedicated auth-specific rate limit | Medium | Hardening patch adds per-IP login limit; verify 429 |
| K-006 | Role changes/suspension did not revoke existing sessions | High | Hardening patch revokes sessions; verify token no longer works |
| K-007 | Read-only auditor Markdown export button was visible without export permission | Medium | Hardening patch gates UI; API remains source of authority |
| K-008 | Clean live benchmark recorded one false-positive finding (`CLEAN-001`) | High | Reproduce, inspect and fix or document with professional review |
| K-009 | Local single-workspace project list is not project-membership/tenant scoped | Scope limitation | Do not claim multi-tenant isolation; future architecture change required |
| K-010 | Rulebook professional sign-off not yet established by this pack | Critical for professional use | Independent qualified ecologist must review and sign |

## Rating rules

An unresolved high/critical item prevents the related dimension being rated Excellent for its declared target scope. A limitation can be acceptable only when the scope is explicitly narrowed, the limitation is documented, and there is no misleading product claim.
