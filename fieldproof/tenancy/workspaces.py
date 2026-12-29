"""Workspace records and project→workspace mapping.

Stored in the document store under run '_tenancy' so they share the
same backup/restore path as the rest of the application state.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from .. import store

_RUN = "_tenancy"
WS = "workspace"
PMAP = "project_workspace"
DEFAULT_WS = "default"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_default() -> str:
    """Create the shared default workspace on first use."""
    if store.get(_RUN, WS, DEFAULT_WS) is None:
        store.put(_RUN, WS, DEFAULT_WS, {
            "workspace_id": DEFAULT_WS,
            "name": "Default workspace",
            "created_at": _now(),
        })
    return DEFAULT_WS


def create_workspace(name: str, workspace_id: str | None = None) -> dict:
    name = (name or "").strip()
    if not name:
        raise ValueError("workspace name is required")
    ws_id = workspace_id or uuid.uuid4().hex[:12]
    if store.get(_RUN, WS, ws_id) is not None:
        raise ValueError(f"workspace {ws_id!r} already exists")
    rec = {"workspace_id": ws_id, "name": name, "created_at": _now()}
    store.put(_RUN, WS, ws_id, rec)
    return rec


def get_workspace(workspace_id: str) -> dict | None:
    return store.get(_RUN, WS, workspace_id or DEFAULT_WS)


def list_workspaces() -> list[dict]:
    ensure_default()
    return sorted(store.all_(_RUN, WS).values(),
                  key=lambda w: w.get("created_at") or "")


def assign_project(project: str, workspace_id: str) -> None:
    """Bind a project folder name to a workspace. Unmapped projects
    belong to the default workspace."""
    if get_workspace(workspace_id) is None:
        raise KeyError(f"unknown workspace: {workspace_id}")
    store.put(_RUN, PMAP, project, {
        "project": project, "workspace_id": workspace_id,
        "assigned_at": _now()})


def workspace_for_project(project: str) -> str:
    rec = store.get(_RUN, PMAP, project)
    ws = (rec or {}).get("workspace_id")
    return ws if ws else ensure_default()


def project_workspace_map() -> dict[str, str]:
    """Explicit assignments only; callers apply the default fallback."""
    return {pid: rec.get("workspace_id")
            for pid, rec in store.all_(_RUN, PMAP).items()}
