"""FieldProof HTTP API (FastAPI).

Run:  uvicorn fieldproof.api:app --port 8000

Audit execution runs in a worker thread. When the workflow reaches human
approval, the worker blocks until POST /runs/{id}/approval supplies the
decision, so the ADK session state is preserved across API requests.
"""
import asyncio
import json
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from . import cli, config, store
from .ingest import project_dir

app = FastAPI(title="FieldProof", version="2.0")

# api run id -> live audit state
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()


class ProjectIn(BaseModel):
    name: str
    lat: float
    lon: float
    jurisdiction: str = "England"
    survey_type: str = "NBW"
    timezone: str = "Europe/London"
    as_of: str = ""
    required_seasons: list[str] = []


class ApprovalIn(BaseModel):
    decision: str
    reviewer: str
    comment: str = ""
    acknowledge: bool = False


def _job(api_id: str) -> dict:
    with _JOBS_LOCK:
        if api_id not in _JOBS:
            raise HTTPException(404, "unknown run")
        return _JOBS[api_id]


def _resolve(run_id: str) -> str:
    """Map an API job id (or a raw internal run id) to the internal run id."""
    job = _JOBS.get(run_id)
    if job and job.get("internal"):
        return job["internal"]
    if store.get(run_id, "meta", "project") is not None:
        return run_id
    raise HTTPException(404, "run not found or not yet ingested")


def _snapshot(run: str) -> dict:
    return {
        "run_id": run,
        "status": store.all_(run, "check_status"),
        "intake": store.get(run, "check_status", "intake"),
        "claims": len(store.all_(run, "claim")),
        "findings": len(store.all_(run, "finding")),
        "verdicts": {c: v["verdict"] for c, v in store.all_(run, "verdict").items()},
        "approval": store.get(run, "meta", "approval") or {"decision": "pending"},
    }


@app.post("/projects")
def create_project(p: ProjectIn):
    name = "".join(ch for ch in p.name if ch.isalnum() or ch in "-_").strip("-_")
    if not name:
        raise HTTPException(400, "project name must contain letters or digits")
    d = config.PROJECTS / name
    if d.exists():
        raise HTTPException(409, f"project {name!r} already exists")
    d.mkdir(parents=True)
    meta = {"name": p.name, "lat": p.lat, "lon": p.lon, "jurisdiction": p.jurisdiction,
            "survey_type": p.survey_type, "timezone": p.timezone,
            "as_of": p.as_of or "", "required_seasons": p.required_seasons,
            "synthetic": True}
    (d / "project.json").write_text(json.dumps(meta, indent=2))
    return {"project": name, "dir": str(d)}


def _project_dir_or_404(project: str) -> Path:
    try:
        return project_dir(project)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/projects/{project}/files")
async def upload_file(project: str, file: UploadFile = File(...)):
    d = _project_dir_or_404(project)
    name = Path(file.filename or "").name  # strip any path components
    if not name:
        raise HTTPException(400, "empty filename")
    target = (d / name).resolve()
    if d not in target.parents and target != d:
        raise HTTPException(400, "bad filename")
    if target.is_symlink():
        raise HTTPException(400, "refusing to overwrite a symlink")
    data = await file.read(config.MAX_FILE_BYTES + 1)
    if len(data) > config.MAX_FILE_BYTES:
        raise HTTPException(413, "file too large")
    target.write_bytes(data)
    return {"stored": name, "bytes": len(data)}


@app.get("/projects")
def list_projects():
    if not config.PROJECTS.is_dir():
        return []
    return sorted(p.name for p in config.PROJECTS.iterdir() if p.is_dir())


def _start_audit(project: str, offline: bool, model=None) -> str:
    api_id = uuid.uuid4().hex[:8]
    job = {"project": project, "internal": None, "done": threading.Event(),
           "result": None, "error": None, "approval_wait": threading.Event(),
           "reply": None, "model": model}
    with _JOBS_LOCK:
        _JOBS[api_id] = job

    def decide(message: str):
        # Ingestion has completed by now, so the internal run id is discoverable.
        runs = store.runs_for_project(project)
        if runs:
            job["internal"] = runs[-1]
        job["approval_message"] = message
        job["approval_wait"].set()
        # Block until the API supplies the reviewer's reply (or 24h timeout).
        deadline = time.time() + 24 * 3600
        while job["reply"] is None and time.time() < deadline:
            time.sleep(0.25)
        return job["reply"]

    def work():
        try:
            # discover the internal run id once ingestion has stored project meta
            result = asyncio.run(cli.audit(project, offline=offline, model=model,
                                            decide=decide))
            job["result"] = result
            job["internal"] = result.get("run_id") if isinstance(result, dict) else None
            if job["internal"] is None:
                runs = store.runs_for_project(project)
                job["internal"] = runs[-1] if runs else None
        except Exception as e:  # surfaced via GET /runs/{id}
            job["error"] = str(e)
        finally:
            job["done"].set()

    threading.Thread(target=work, daemon=True).start()
    return api_id


@app.post("/projects/{project}/runs")
def start_run(project: str, offline: bool = True):
    _project_dir_or_404(project)
    return {"run_id": _start_audit(project, offline)}


@app.get("/runs/{run_id}")
def run_status(run_id: str):
    job = _JOBS.get(run_id)
    if job:
        internal = job.get("internal")
        out = {"api_run_id": run_id, "project": job["project"],
               "finished": job["done"].is_set(), "error": job["error"],
               "awaiting_approval": job["approval_wait"].is_set() and job["reply"] is None,
               "approval_message": job.get("approval_message")}
        if internal:
            out.update(_snapshot(internal))
            out["run_id"] = internal
        return out
    run = _resolve(run_id)
    return {"run_id": run, "finished": True, **_snapshot(run)}


@app.get("/runs/{run_id}/findings")
def run_findings(run_id: str):
    return list(store.all_(_resolve(run_id), "finding").values())


@app.get("/runs/{run_id}/claims")
def run_claims(run_id: str):
    run = _resolve(run_id)
    verdicts = store.all_(run, "verdict")
    return [{"claim": c, "verdict": verdicts.get(cid, {})}
            for cid, c in store.all_(run, "claim").items()]


@app.get("/runs/{run_id}/actions")
def run_actions(run_id: str):
    return list(store.all_(_resolve(run_id), "action").values())


@app.post("/runs/{run_id}/approval")
def submit_approval(run_id: str, body: ApprovalIn):
    job = _JOBS.get(run_id)
    if not job:
        raise HTTPException(404, "no live run; approvals must be submitted while the "
                                 "audit is paused at the human-review step")
    if not job["approval_wait"].is_set():
        raise HTTPException(409, "audit is not waiting for approval")
    job["reply"] = {"decision": body.decision, "reviewer": body.reviewer,
                    "comment": body.comment, "acknowledge": body.acknowledge}
    return {"accepted": True}


@app.post("/runs/{run_id}/reaudit")
def reaudit(run_id: str, offline: bool = True):
    job = _JOBS.get(run_id)
    project = job["project"] if job else (
        store.get(_resolve(run_id), "meta", "project") or {}).get("folder")
    if not project:
        raise HTTPException(404, "project not found")
    return {"run_id": _start_audit(project, offline)}


@app.get("/runs/{run_id}/report", response_class=PlainTextResponse)
def run_report(run_id: str):
    job = _JOBS.get(run_id)
    internal = job.get("internal") if job else None
    run = internal or _resolve(run_id)
    from . import report as report_mod
    path = report_mod.build(run)
    return Path(path).read_text(encoding="utf-8")
