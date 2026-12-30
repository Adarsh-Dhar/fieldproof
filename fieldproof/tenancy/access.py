"""Central workspace access checks.

``enforce_request`` runs inside the ``_auth`` dependency for every API
call: it maps the URL to a project (directly, via a run, or via a demo
project path) and rejects callers who are not members of a *restricted*
workspace. A workspace becomes restricted once it has at least one
active membership record; until then it stays open so existing
single-workspace deployments keep working.

The platform ``administrator`` role is a trusted operator and is not
membership-gated. Non-user identities (service API key, anonymous
development identity) are unrestricted only while tenancy enforcement
is disabled; with ``FIELDPROOF_ENFORCE_TENANCY=1`` they must hold
explicit workspace membership like any other caller.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException

from .. import config
from . import membership, workspaces

# api.py registers a resolver: run_id (api or internal) -> project name.
_run_project_resolver = None


def set_run_project_resolver(fn) -> None:
    global _run_project_resolver
    _run_project_resolver = fn


def _unrestricted(identity: dict) -> bool:
    """
    Only an authenticated FieldProof administrator is globally
    unrestricted.

    When tenancy enforcement is enabled, shared service identities must
    not bypass workspace membership.
    """
    if identity.get("is_user"):
        return identity.get("role") == "administrator"

    if not config.ENFORCE_TENANCY:
        return True

    return False


def workspace_restricted(workspace_id: str) -> bool:
    """A workspace is restricted once any membership has been recorded
    for it; it stays restricted even if every member is later suspended
    (delete the records to return it to shared/open mode)."""
    return workspace_id in membership.workspaces_with_membership()


def can_access_project(identity: dict, project: str) -> bool:
    if _unrestricted(identity):
        return True
    ws = workspaces.workspace_for_project(project)
    if not workspace_restricted(ws):
        return True
    return membership.is_active_member(identity.get("user_id", ""), ws)


def require_project_access(identity: dict, project: str,
                           permission: str | None = None) -> None:
    """Explicit check for endpoints that resolve a project themselves.

    When ``permission`` is given the caller's global permission is
    verified first; workspace membership is then enforced for
    restricted workspaces. Raises HTTPException 403 on denial.
    """
    if permission:
        from ..auth import authentication as authn
        authn.require_permission(identity, permission)
    if not can_access_project(identity, project):
        raise HTTPException(
            403, "you do not have access to this project's workspace")


def _project_from_run(run_id: str) -> str | None:
    if _run_project_resolver is None:
        return None
    try:
        return _run_project_resolver(run_id)
    except Exception:
        return None


def _check(identity: dict, project: str | None) -> None:
    if project and not can_access_project(identity, project):
        raise HTTPException(
            403, "you do not have access to this project's workspace")


def enforce_request(identity: dict, path: str,
                    query_params=None) -> None:
    """Path-level tenancy gate, called from the auth dependency.

    Covers /projects/{name}/..., /runs/{id}/..., /demo/projects/{name}/...
    and project-scoped biodiversity link filters. Aggregate listings
    (/projects, /dashboard, /reports) are filtered per-endpoint via
    ``visible_project_names``.
    """
    if _unrestricted(identity):
        return
    parts = [p for p in path.split("/") if p]
    if not parts:
        return
    if parts[0] == "projects" and len(parts) > 1:
        _check(identity, parts[1])
    elif parts[0] == "runs" and len(parts) > 1:
        _check(identity, _project_from_run(parts[1]))
    elif parts[:2] == ["demo", "projects"] and len(parts) > 2:
        _check(identity, parts[2])
    elif parts[:2] == ["biodiversity", "links"] and query_params is not None:
        project = query_params.get("project")
        if project:
            _check(identity, project)


def visible_project_names(identity: dict) -> set[str] | None:
    """Project folder names the identity may see, or None when
    unrestricted (admin/service/anonymous/dev single-user mode)."""
    if _unrestricted(identity):
        return None
    root = config.PROJECTS
    names = set()
    if root.is_dir():
        names = {p.name for p in root.iterdir() if p.is_dir()}
    out = set()
    for name in names:
        if can_access_project(identity, name):
            out.add(name)
    return out


def filter_links(identity: dict, links: list[dict]) -> list[dict]:
    """Scope stored biodiversity links to visible projects. Links with no
    project attachment are reference-record context and stay visible."""
    visible = visible_project_names(identity)
    if visible is None:
        return links
    return [l for l in links
            if not l.get("project") or l.get("project") in visible]
