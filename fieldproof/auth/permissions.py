"""Role-based access control for FieldProof.

Permissions are enforced on the backend — hiding a button in the frontend is
never the control. Application role (what you may do in FieldProof) is kept
deliberately separate from professional credential status (whether a
reviewer's qualifications have been verified by an administrator).
"""

ROLES = ("administrator", "project_manager", "ecologist_reviewer",
         "read_only_auditor")

ROLE_PERMISSIONS = {
    "administrator": {
        "users.manage", "users.read",
        "projects.manage", "projects.read",
        "audits.run", "audits.read", "audits.approve",
        "findings.review", "remediation.update",
        "evidence.read", "evidence.request",
        "evidence.export", "evidence.precise_locations",
        "reports.read", "reports.export",
        "biodiversity.read", "biodiversity.query",
        "biodiversity.link", "biodiversity.export",
        "biodiversity.permissions.manage",
        "rulebooks.verify",
    },
    "project_manager": {
        "projects.manage", "projects.read",
        "audits.run", "audits.read",
        "remediation.update", "evidence.read", "evidence.request",
        "evidence.export", "reports.read", "reports.export",
        "biodiversity.read", "biodiversity.query",
        "biodiversity.link", "biodiversity.export",
    },
    "ecologist_reviewer": {
        "projects.read", "audits.read", "audits.approve",
        "findings.review", "remediation.update",
        "evidence.read", "evidence.request",
        "evidence.export", "evidence.precise_locations",
        "reports.read", "reports.export",
        "biodiversity.read", "biodiversity.query",
    },
    "read_only_auditor": {
        "projects.read", "audits.read",
        "evidence.read", "reports.read",
        "biodiversity.read", "biodiversity.query",
    },
}

# The anonymous development identity (only reachable when no API key is
# configured) gets the union of every role's permissions so local
# development and the test-suite keep working unchanged.
ROLE_PERMISSIONS["developer"] = set().union(*ROLE_PERMISSIONS.values())

USER_STATUSES = ("active", "suspended", "disabled")
CREDENTIAL_STATUSES = ("unverified", "submitted", "verified", "rejected",
                       "expired")

# Permissions that additionally require a *verified* professional credential
# when the deployment enforces credential checks (see credentials.py).
# findings.review stays restricted to verified ecologist reviewers —
# remediation.update is deliberately NOT gated: recording remediation
# progress is operational work a project manager may legitimately do,
# and it never certifies an ecological finding decision.
CREDENTIAL_GATED = {"findings.review", "audits.approve"}

# Precise ecological locations (bat observation coordinates, coordinate-
# bearing source files, unredacted exports) are sensitive. Administrators
# always hold them; ecologist reviewers hold them only once their
# professional credentials are verified; other roles never do.
PRECISE_LOCATION_ROLES = {"administrator", "ecologist_reviewer"}


def permissions_for(role: str) -> set:
    return set(ROLE_PERMISSIONS.get(role, set()))


def has_permission(user: dict, permission: str) -> bool:
    return permission in permissions_for(user.get("role", ""))


def require_permission(user: dict, permission: str) -> None:
    """Raise PermissionError when the user lacks `permission`."""
    if not has_permission(user, permission):
        raise PermissionError(
            f"role {user.get('role')!r} lacks permission {permission!r}")


def credential_allows(user: dict, permission: str) -> bool:
    """Credential-gated permissions need a verified credential status."""
    if permission in CREDENTIAL_GATED:
        return user.get("credentials_status") == "verified"
    if permission == "evidence.precise_locations":
        if user.get("role") not in PRECISE_LOCATION_ROLES:
            return False
        if user.get("role") == "ecologist_reviewer":
            return user.get("credentials_status") == "verified"
    return True
