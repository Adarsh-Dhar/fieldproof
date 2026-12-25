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
        "findings.review", "evidence.read", "evidence.request",
        "reports.read", "reports.export",
    },
    "project_manager": {
        "projects.manage", "projects.read",
        "audits.run", "audits.read",
        "findings.review", "evidence.read", "evidence.request",
        "reports.read", "reports.export",
    },
    "ecologist_reviewer": {
        "projects.read", "audits.read", "audits.approve",
        "findings.review", "evidence.read", "evidence.request",
        "reports.read", "reports.export",
    },
    "read_only_auditor": {
        "projects.read", "audits.read",
        "evidence.read", "reports.read",
    },
}

USER_STATUSES = ("active", "suspended", "disabled")
CREDENTIAL_STATUSES = ("unverified", "submitted", "verified", "rejected",
                       "expired")

# Permissions that additionally require a *verified* professional credential
# when the deployment enforces credential checks (see credentials.py).
CREDENTIAL_GATED = {"findings.review", "audits.approve"}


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
    if permission not in CREDENTIAL_GATED:
        return True
    return user.get("credentials_status") == "verified"
