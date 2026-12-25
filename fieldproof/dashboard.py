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
TERMINAL_JOB_STATUSES = {"finished", "failed", "interrupted"}
MAX_RECENT_RUNS = 25


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def severity_counts(findings: dict) -> dict:
    counts = {s: 0 for s in SEVERITIES}
    for finding in findings.values():
        severity = str(finding.get("severity", "")).lower()
        if severity in counts:
            counts[severity] += 1
    return counts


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
    if internal:
        try:
            runtime = store.get(internal, "meta", "runtime") or {}
            approval = store.get(internal, "meta", "approval") or {}
            findings = store.all_(internal, "finding")
            claims = store.all_(internal, "claim")
            verdicts = store.all_(internal, "verdict")
            reviews = store.all_(internal, "human_review_latest")
            requests = store.all_(internal, "evidence_request")
        except Exception:
            pass
    mode = rec.get("mode") or ("offline" if rec.get("offline")
                               or runtime.get("mode") == "offline"
                               else "live")
    verdict_counts = {}
    for v in verdicts.values():
        key = str(v.get("verdict", "unknown"))
        verdict_counts[key] = verdict_counts.get(key, 0) + 1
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
        "findings": len(findings),
        "claims": len(claims),
        "severity_counts": severity_counts(findings),
        "verdict_counts": verdict_counts,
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


def build_dashboard() -> dict:
    projects_out = []
    recent = []
    summary = {
        "projects": 0, "demo_projects": 0, "total_audits": 0,
        "completed_audits": 0, "awaiting_approval": 0, "failed_audits": 0,
        "latest_findings": 0, "pending_reviews": 0,
        "open_evidence_requests": 0,
        "severity_counts": {s: 0 for s in SEVERITIES},
    }
    if not config.PROJECTS.is_dir():
        return {"generated_at": _utcnow(), "summary": summary,
                "projects": [], "recent_runs": []}

    for p in sorted(config.PROJECTS.iterdir()):
        if not p.is_dir():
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
        })
        recent.extend(runs)

    recent.sort(key=lambda r: (r.get("started_at") or "",
                               r.get("created_at") or ""), reverse=True)
    return {
        "generated_at": _utcnow(),
        "summary": summary,
        "projects": projects_out,
        "recent_runs": recent[:MAX_RECENT_RUNS],
    }
