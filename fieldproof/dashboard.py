"""Read-only audit overview aggregation for the dashboard API.

build_dashboard() reads project folders and the SQLite document store and
returns a single payload for GET /dashboard. It never starts jobs, never
calls the model and never writes state. Overall finding/severity totals use
only the latest *completed* audit of each project so historical runs are not
double-counted; every run still appears in recent activity.
"""
import json
from datetime import datetime, timezone

from . import config, store

SEVERITIES = ("critical", "high", "medium", "low")
VERDICT_TYPES = ("supported", "partly_supported", "not_supported",
                 "contradicted", "cannot_assess")
ACTION_TRACKING_STATUSES = ("proposed", "in_progress", "awaiting_reaudit")
TERMINAL_JOB_STATUSES = {"finished", "failed", "interrupted"}
MAX_RECENT_RUNS = 25
RUNNING_STATUSES = {"starting", "running", "awaiting_approval"}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def severity_counts(findings: dict) -> dict:
    counts = {s: 0 for s in SEVERITIES}
    for finding in findings.values():
        severity = str(finding.get("severity", "")).lower()
        if severity in counts:
            counts[severity] += 1
    return counts


def claim_verdict_counts(claims: dict, verdicts: dict) -> dict:
    """Count every extracted claim exactly once.

    Claims without a stored verdict are counted as cannot_assess, not
    silently omitted.
    """
    counts = {key: 0 for key in VERDICT_TYPES}
    for claim_id in claims:
        verdict = (verdicts.get(claim_id) or {}).get(
            "verdict", "cannot_assess")
        if verdict not in counts:
            verdict = "cannot_assess"
        counts[verdict] += 1
    return counts


def remediation_counts(actions: dict, tracking: dict) -> dict:
    """Count HUMAN remediation progress, not the AI proposal.

    Generated actions always start as 'proposed'; only reviewer-recorded
    tracking events move an action to in_progress or awaiting_reaudit.
    """
    counts = {"total": len(actions), "proposed": 0, "in_progress": 0,
              "awaiting_reaudit": 0}
    for finding_id in actions:
        status = (tracking.get(finding_id) or {}).get("status", "proposed")
        if status not in ACTION_TRACKING_STATUSES:
            status = "proposed"
        counts[status] += 1
    return counts


def _run_manifest_sha(internal: str | None) -> str:
    if not internal:
        return ""
    try:
        man = store.get(internal, "meta", "evidence_manifest") or {}
        proj = store.get(internal, "meta", "project") or {}
        return (man.get("manifest_sha256")
                or proj.get("evidence_manifest_sha256") or "")
    except Exception:
        return ""


def _live_status(api_id: str):
    """Live in-memory job status when the audit worker is in this process."""
    try:
        from . import api
        job = api._JOBS.get(api_id)
    except Exception:
        return None
    if job is None:
        return None
    if job["done"].is_set():
        return "failed" if job["error"] else "finished"
    if job["approval_wait"].is_set() and job["reply"] is None:
        return "awaiting_approval"
    return "running"


def _entry_status(api_id: str, internal: str | None, rec: dict | None) -> str:
    live = _live_status(api_id)
    if live:
        return live
    status = (rec or {}).get("status")
    if status:
        return status
    if internal and store.get(internal, "done", "done") is not None:
        return "finished"
    return "finished" if internal else "unknown"


def _run_entries(project: str) -> list:
    """(api_run_id, internal_run_id, job_record, status) oldest first.

    Mirrors api.project_runs ordering: ingested internal runs first, then
    API jobs not yet tied to an ingested run (still starting) sort last.
    """
    internals = store.runs_for_project(project)
    jobs = store.jobs_for_project(project)
    by_internal = {rec.get("run_id"): aid for aid, rec in jobs.items()
                   if rec.get("run_id")}
    out, seen = [], set()
    for internal in internals:
        aid = by_internal.get(internal)
        rec = jobs.get(aid) if aid else None
        if aid:
            seen.add(aid)
        out.append((aid or internal, internal, rec))
    for aid, rec in jobs.items():
        rid = rec.get("run_id")
        if aid in seen or (rid and rid in internals):
            continue
        out.append((aid, rid, rec))
    return [(aid, rid, rec, _entry_status(aid, rid, rec))
            for aid, rid, rec in out]


def _run_payload(project: str, aid: str, internal: str | None,
                 rec: dict | None, status: str) -> dict:
    rec = rec or {}
    runtime = {}
    approval = {}
    findings, claims, verdicts, reviews, requests = {}, {}, {}, {}, {}
    actions, action_tracking = {}, {}
    if internal:
        try:
            runtime = store.get(internal, "meta", "runtime") or {}
            approval = store.get(internal, "meta", "approval") or {}
            findings = store.all_(internal, "finding")
            claims = store.all_(internal, "claim")
            verdicts = store.all_(internal, "verdict")
            reviews = store.all_(internal, "human_review_latest")
            requests = store.all_(internal, "evidence_request")
            actions = store.all_(internal, "action")
            action_tracking = store.all_(internal, "action_status_latest")
        except Exception:
            pass
    mode = rec.get("mode") or ("offline" if rec.get("offline")
                               or runtime.get("mode") == "offline"
                               else "live")
    verdict_counts = claim_verdict_counts(claims, verdicts)
    action_summary = remediation_counts(actions, action_tracking)
    return {
        "api_run_id": aid,
        "run_id": internal or "",
        "project": project,
        "status": status,
        "mode": mode,
        "decision": rec.get("decision") or approval.get("decision"),
        "started_at": runtime.get("started_at") or rec.get("created_at"),
        "created_at": rec.get("created_at"),
        "updated_at": rec.get("updated_at"),
        "finished_at": rec.get("finished_at"),
        "manifest_sha256": _run_manifest_sha(internal),
        "approval_timestamp": approval.get("timestamp"),
        "findings": len(findings),
        "claims": len(claims),
        "severity_counts": severity_counts(findings),
        "verdict_counts": verdict_counts,
        "action_counts": action_summary,
        "pending_reviews": sum(1 for fid in findings if fid not in reviews),
        "open_evidence_requests": sum(
            1 for r in requests.values() if r.get("status") == "open"),
    }


def _project_meta(project_dir) -> dict:
    try:
        meta = json.loads((project_dir / "project.json").read_text())
        return meta if isinstance(meta, dict) else {}
    except Exception:
        return {}


def _is_completed(status: str, run: dict) -> bool:
    return status == "finished" or bool(run.get("decision"))


def _pending_reaudit(project: str, audited_run: dict | None,
                     latest_run: dict | None) -> dict | None:
    """A pending re-audit means the project's current evidence manifest
    differs from the manifest its latest *completed* audit ran against.

    `audited_run` supplies the comparison hash; `latest_run` supplies the
    live status so a project is never flagged while a new audit is already
    running or waiting for approval.
    """
    if not audited_run:
        return None
    if latest_run and latest_run.get("status") in RUNNING_STATUSES:
        return None
    audited_hash = audited_run.get("manifest_sha256") or ""
    if not audited_hash:
        return None
    try:
        from .readiness import current_manifest_sha256
        current_hash = current_manifest_sha256(project)
    except Exception:
        return None
    if not current_hash or current_hash == audited_hash:
        return None
    return {
        "project": project,
        "api_run_id": audited_run.get("api_run_id"),
        "run_id": audited_run.get("run_id"),
        "audited_manifest_sha256": audited_hash,
        "current_manifest_sha256": current_hash,
    }


def build_dashboard(visible: set | None = None) -> dict:
    projects_out = []
    recent = []
    pending_reaudit_projects = []
    approved_reports = []
    summary = {
        "projects": 0, "demo_projects": 0, "total_audits": 0,
        "completed_audits": 0, "awaiting_approval": 0, "failed_audits": 0,
        "latest_findings": 0, "pending_reviews": 0,
        "open_evidence_requests": 0,
        "severity_counts": {s: 0 for s in SEVERITIES},
        "claim_verdict_counts": {key: 0 for key in VERDICT_TYPES},
        "remediation_counts": {"total": 0, "proposed": 0,
                               "in_progress": 0, "awaiting_reaudit": 0},
        "pending_reaudits": 0,
    }
    if not config.PROJECTS.is_dir():
        return {"generated_at": _utcnow(), "summary": summary,
                "projects": [], "recent_runs": [],
                "latest_approved_report": None,
                "pending_reaudit_projects": []}

    for p in sorted(config.PROJECTS.iterdir()):
        if not p.is_dir() or (visible is not None and p.name not in visible):
            continue
        pid = p.name
        try:
            meta = _project_meta(p)
            entries = _run_entries(pid)
        except Exception:
            # A malformed project must not take down the whole dashboard.
            meta, entries = {}, []
        is_demo = bool(meta.get("fieldproof_demo"))
        runs = [_run_payload(pid, aid, rid, rec, st)
                for aid, rid, rec, st in entries]
        completed = [r for r in runs if _is_completed(r["status"], r)]
        latest_completed = completed[-1] if completed else None
        latest_run = runs[-1] if runs else None

        summary["projects"] += 1
        summary["demo_projects"] += 1 if is_demo else 0
        summary["total_audits"] += len(runs)
        for r in runs:
            if r["status"] == "finished" or _is_completed(r["status"], r):
                summary["completed_audits"] += 1
            elif r["status"] == "awaiting_approval":
                summary["awaiting_approval"] += 1
            elif r["status"] in ("failed", "interrupted"):
                summary["failed_audits"] += 1
        if latest_completed:
            summary["latest_findings"] += latest_completed["findings"]
            summary["pending_reviews"] += latest_completed["pending_reviews"]
            summary["open_evidence_requests"] += \
                latest_completed["open_evidence_requests"]
            for s, n in latest_completed["severity_counts"].items():
                summary["severity_counts"][s] += n
            for verdict, count in \
                    latest_completed["verdict_counts"].items():
                summary["claim_verdict_counts"][verdict] = \
                    summary["claim_verdict_counts"].get(verdict, 0) + count
            for key, count in \
                    latest_completed["action_counts"].items():
                summary["remediation_counts"][key] = \
                    summary["remediation_counts"].get(key, 0) + count

        pending = _pending_reaudit(pid, latest_completed, latest_run)
        if pending:
            pending["project_name"] = meta.get("name") or pid
            pending_reaudit_projects.append(pending)
            summary["pending_reaudits"] += 1
        for run in runs:
            if run.get("decision") == "approve":
                approved_reports.append({
                    **run,
                    "project_name": meta.get("name") or pid,
                })
        approved_for_project = [
            run for run in runs if run.get("decision") == "approve"]
        latest_approved_run = (
            approved_for_project[-1] if approved_for_project else None)

        projects_out.append({
            "id": pid,
            "name": meta.get("name") or pid,
            "lat": meta.get("lat"),
            "lon": meta.get("lon"),
            "jurisdiction": meta.get("jurisdiction") or "",
            "survey_type": meta.get("survey_type") or "",
            "data_classification": meta.get("data_classification")
                                   or "unspecified",
            "is_demo": is_demo,
            "demo_scenario": meta.get("demo_scenario") or "",
            "run_count": len(runs),
            "latest_run": latest_run,
            "latest_completed_run": latest_completed,
            "latest_approved_run": latest_approved_run,
            # Every run of THIS project waiting at the approval step —
            # recent_runs is capped globally, so per-project lookups must
            # not rely on it.
            "awaiting_approval_runs": [
                r for r in runs if r["status"] == "awaiting_approval"],
        })
        recent.extend(runs)

    recent.sort(key=lambda r: (r.get("started_at") or "",
                               r.get("created_at") or ""), reverse=True)
    approved_reports.sort(
        key=lambda run: (run.get("approval_timestamp")
                         or run.get("started_at")
                         or run.get("created_at") or ""))
    latest_approved_report = (
        approved_reports[-1] if approved_reports else None)
    return {
        "generated_at": _utcnow(),
        "summary": summary,
        "projects": projects_out,
        "recent_runs": recent[:MAX_RECENT_RUNS],
        "latest_approved_report": latest_approved_report,
        "pending_reaudit_projects": pending_reaudit_projects,
    }


def build_reports(page: int = 1, page_size: int = 25,
                  visible: set | None = None) -> dict:
    """Paginated report archive: every audit run across all projects,
    newest first, with the fields the reports UI needs.

    Same read-only aggregation rules as build_dashboard — stored records
    only, no jobs, no model calls, no writes.
    """
    page = max(1, int(page))
    page_size = min(100, max(1, int(page_size)))
    items = []
    if config.PROJECTS.is_dir():
        for p in sorted(config.PROJECTS.iterdir()):
            if not p.is_dir() or (visible is not None and p.name not in visible):
                continue
            pid = p.name
            try:
                meta = _project_meta(p)
                entries = _run_entries(pid)
            except Exception:
                meta, entries = {}, []
            is_demo = bool(meta.get("fieldproof_demo"))
            project_name = meta.get("name") or pid
            for aid, rid, rec, st in entries:
                run = _run_payload(pid, aid, rid, rec, st)
                items.append({
                    **run,
                    "project_name": project_name,
                    "is_demo": is_demo,
                    "demo_scenario": meta.get("demo_scenario") or "",
                })
    items.sort(key=lambda r: (r.get("started_at") or "",
                              r.get("created_at") or ""), reverse=True)
    total = len(items)
    start = (page - 1) * page_size
    return {
        "generated_at": _utcnow(),
        "items": items[start:start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size if total else 0,
    }
