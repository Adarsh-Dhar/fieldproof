"""Workspace membership records.

kind='workspace_membership', id='<workspace_id>:<user_id>'.
status: 'active' | 'suspended'. A suspended membership denies access
exactly like a missing one.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .. import store
from . import workspaces

_RUN = "_tenancy"
MEM = "workspace_membership"
ROLES = ("owner", "manager", "member", "viewer")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _mid(workspace_id: str, user_id: str) -> str:
    return f"{workspace_id}:{user_id}"


def set_membership(workspace_id: str, user_id: str, role: str = "member",
                   status: str = "active") -> dict:
    if workspaces.get_workspace(workspace_id) is None:
        raise KeyError(f"unknown workspace: {workspace_id}")
    if role not in ROLES:
        raise ValueError(f"membership role must be one of {list(ROLES)}")
    if status not in ("active", "suspended"):
        raise ValueError("membership status must be 'active' or 'suspended'")
    rec = {"workspace_id": workspace_id, "user_id": user_id, "role": role,
           "status": status, "updated_at": _now()}
    store.put(_RUN, MEM, _mid(workspace_id, user_id), rec)
    return rec


def remove_membership(workspace_id: str, user_id: str) -> bool:
    mid = _mid(workspace_id, user_id)
    if store.get(_RUN, MEM, mid) is None:
        return False
    store.put(_RUN, MEM, mid, {"deleted": True, "deleted_at": _now()})
    return True


def memberships_for(user_id: str) -> list[dict]:
    return [m for m in store.all_(_RUN, MEM).values()
            if m.get("user_id") == user_id and not m.get("deleted")]


def is_active_member(user_id: str, workspace_id: str) -> bool:
    rec = store.get(_RUN, MEM, _mid(workspace_id, user_id))
    return bool(rec) and not rec.get("deleted") \
        and rec.get("status") == "active"


def workspaces_with_membership() -> set[str]:
    """Workspaces that have ever recorded a membership (active or
    suspended, not deleted). Once set, the workspace stays restricted —
    suspending the last member must not silently reopen it."""
    return {m.get("workspace_id") for m in store.all_(_RUN, MEM).values()
            if not m.get("deleted") and m.get("workspace_id")}


def workspace_member_counts() -> dict[str, int]:
    """Active membership count per workspace — a workspace with zero
    active members is still 'open' (shared-workspace mode)."""
    counts: dict[str, int] = {}
    for m in store.all_(_RUN, MEM).values():
        if m.get("deleted") or m.get("status") != "active":
            continue
        ws = m.get("workspace_id")
        counts[ws] = counts.get(ws, 0) + 1
    return counts
