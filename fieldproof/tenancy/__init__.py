"""Workspace (tenant) isolation for FieldProof.

FieldProof can run as a single shared workspace or as multiple isolated
organisational workspaces. A workspace is "open" while it has no
membership records — that preserves the original single-consultancy
deployment. Once an administrator records at least one active
membership, the workspace becomes restricted and only members (plus
the platform administrator role) may reach its projects and runs.
"""
