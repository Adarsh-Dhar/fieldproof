"""Production tenancy readiness checks.

A workspace with no membership records is treated as shared/open, which is
fine for a single internal consultancy but unsafe once multiple client
organisations share a deployment. ``validate_tenancy`` reports concrete
misconfigurations so /readyz can fail closed when
FIELDPROOF_ENFORCE_TENANCY=1.
"""
from __future__ import annotations

from .. import config, store
from ..auth import users as auth_users
from . import membership, workspaces

_TENANCY_RUN = "_tenancy"
_MEM = "workspace_membership"
_PMAP = "project_workspace"


def _project_names() -> list[str]:
    root = config.PROJECTS
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir())


def _memberships() -> list[dict]:
    return [m for m in store.all_(_TENANCY_RUN, _MEM).values()
            if not m.get("deleted")]


def validate_tenancy(project_names: list[str] | None = None) -> list[str]:
    """Return a list of tenancy problems; empty means production-ready.

    Checks:
    - every project has an explicit workspace assignment;
    - no project is left in the shared default workspace;
    - every workspace containing projects has >= 1 active membership;
    - project->workspace mappings reference existing workspaces;
    - every non-deleted membership references an existing active user.
    """
    problems: list[str] = []
    projects = sorted(project_names) if project_names is not None \
        else _project_names()
    pmap = workspaces.project_workspace_map()
    known_workspaces = {w["workspace_id"]
                        for w in workspaces.list_workspaces()}

    # Invalid mappings: unknown workspace or stale project record.
    project_set = set(projects)
    for project, ws in pmap.items():
        if ws not in known_workspaces:
            problems.append(
                f"project {project!r} is mapped to unknown workspace {ws!r}")
        if project not in project_set:
            problems.append(
                f"workspace mapping exists for missing project {project!r}")

    # Every project must be explicitly assigned, and none may sit in the
    # shared default workspace (which has no membership gating).
    ws_projects: dict[str, list[str]] = {}
    for project in projects:
        ws = pmap.get(project)
        if ws is None:
            problems.append(
                f"project {project!r} has no explicit workspace assignment")
            continue
        if ws == workspaces.DEFAULT_WS:
            problems.append(
                f"project {project!r} remains in the shared default "
                "workspace")
            continue
        ws_projects.setdefault(ws, []).append(project)

    # Workspaces that contain projects must have at least one active member.
    active_counts = membership.workspace_member_counts()
    for ws, names in sorted(ws_projects.items()):
        if active_counts.get(ws, 0) < 1:
            problems.append(
                f"workspace {ws!r} contains projects "
                f"{sorted(names)} but has no active memberships")

    # Membership user IDs must resolve to existing, active users.
    for m in _memberships():
        user_id = m.get("user_id")
        user = auth_users.get_user(user_id) if user_id else None
        if user is None:
            problems.append(
                f"membership in workspace {m.get('workspace_id')!r} "
                f"references missing user {user_id!r}")
        elif user.get("status") != "active":
            problems.append(
                f"membership in workspace {m.get('workspace_id')!r} "
                f"references non-active user {user_id!r} "
                f"(status={user.get('status')!r})")

    return problems
