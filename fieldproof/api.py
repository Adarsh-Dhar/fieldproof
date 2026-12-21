"""FieldProof HTTP API (FastAPI).

Run:  uvicorn fieldproof.api:app --port 8000

Audit execution runs in a worker thread. When the workflow reaches human
approval, the worker blocks until POST /runs/{id}/approval supplies the
decision, so the ADK session state is preserved across API requests.

LIMITATIONS: audit jobs live in this process's memory (_JOBS) and the ADK
InMemoryRunner session does not survive a restart. Job *metadata* is persisted
to the store for visibility, but a restarted server cannot resume a paused
audit — run exactly ONE uvicorn worker until persistent session/job storage
is implemented.

Auth: set FIELDPROOF_API_KEY to require an `X-API-Key` header on every
request. CORS origins come from FIELDPROOF_CORS (comma-separated).
"""
import asyncio
import hashlib
import json
import os
import threading
import time
import uuid
from pathlib import Path, PurePosixPath

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, field_validator

from . import cli, config, store
from .ingest import project_dir

API_KEY = os.getenv("FIELDPROOF_API_KEY", "")
CORS_ORIGINS = [o.strip() for o in os.getenv(
    "FIELDPROOF_CORS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()]

app = FastAPI(title="FieldProof", version="2.1",
             description="Evidence audit API for England NBW bat surveys")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])

# api run id -> live audit state
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()

ALLOWED_UPLOAD_SUFFIXES = {
    ".pdf", ".docx", ".md", ".txt", ".csv", ".geojson", ".json",
    ".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff",
}
SEASONS = {"spring", "summer", "autumn", "winter"}


class ProjectIn(BaseModel):
    name: str
    lat: float
    lon: float
    jurisdiction: str = "England"
    survey_type: str = "NBW"
    timezone: str = "Europe/London"
    as_of: str = ""
    required_seasons: list[str] = Field(default_factory=list)
    data_classification: str = "unspecified"

    @field_validator("lat")
    @classmethod
    def _lat(cls, v):
        if not -90 <= v <= 90:
            raise ValueError("lat must be within -90..90")
        return v

    @field_validator("lon")
    @classmethod
    def _lon(cls, v):
        if not -180 <= v <= 180:
            raise ValueError("lon must be within -180..180")
        return v

    @field_validator("jurisdiction")
    @classmethod
    def _jurisdiction(cls, v):
        if v != "England":
            raise ValueError("FieldProof audits England projects only")
        return v

    @field_validator("survey_type")
    @classmethod
    def _survey_type(cls, v):
        if v != "NBW":
            raise ValueError("FieldProof audits NBW (night-time bat walkover) "
                             "surveys only")
        return v

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, v):
        if v != "Europe/London":
            raise ValueError("FieldProof requires the Europe/London timezone")
        return v

    @field_validator("required_seasons")
    @classmethod
    def _seasons(cls, v):
        bad = [s for s in v if s not in SEASONS]
        if bad:
            raise ValueError(f"unknown seasons: {bad}; expected subset of "
                             f"{sorted(SEASONS)}")
        return v


class ApprovalIn(BaseModel):
    decision: str
    reviewer: str
    comment: str = ""
    acknowledge: bool = False


def _auth(x_api_key: str | None = Header(default=None)):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(401, "invalid or missing X-API-Key")


# Apply auth to every route when FIELDPROOF_API_KEY is configured.
if API_KEY:
    app.router.dependencies.append(Depends(_auth))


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
    meta = {"name": p.name, "lat": p.lat, "lon": p.lon,
            "jurisdiction": p.jurisdiction, "survey_type": p.survey_type,
            "timezone": p.timezone, "as_of": p.as_of or "",
            "required_seasons": p.required_seasons,
            "data_classification": p.data_classification}
    (d / "project.json").write_text(json.dumps(meta, indent=2))
    return {"project": name, "dir": str(d)}


def _project_dir_or_404(project: str) -> Path:
    try:
        return project_dir(project)
    except ValueError as e:
        raise HTTPException(404, str(e))


def _validate_upload(name: str, data: bytes) -> None:
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_UPLOAD_SUFFIXES:
        raise HTTPException(400, f"unsupported file type {suffix!r}; allowed: "
                                 + ", ".join(sorted(ALLOWED_UPLOAD_SUFFIXES)))
    if not data:
        raise HTTPException(400, "empty file")
    if suffix == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(400, "file is not a PDF")
    if suffix == ".docx" and not data.startswith(b"PK"):
        raise HTTPException(400, "file is not a DOCX (zip) container")
    if suffix in (".geojson", ".json"):
        try:
            json.loads(data)
        except ValueError:
            raise HTTPException(400, "file is not valid JSON")
    if suffix == ".csv":
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(400, "CSV is not valid UTF-8")


@app.post("/projects/{project}/files")
async def upload_file(project: str, file: UploadFile = File(...)):
    d = _project_dir_or_404(project)
    raw = (file.filename or "").replace("\\", "/")
    parts = [p for p in PurePosixPath(raw).parts if p not in ("", "/")]
    if not parts or any(p in (".", "..") for p in parts):
        raise HTTPException(400, "bad filename")
    rel = PurePosixPath(*parts)
    target = (d / rel).resolve()
    if d not in target.parents:
        raise HTTPException(400, "path escapes the project folder")
    if target.is_symlink():
        raise HTTPException(400, "refusing to write through a symlink")
    if target.exists():
        raise HTTPException(409, f"{rel.as_posix()!r} already exists; refusing "
                                 "to overwrite evidence")
    data = await file.read(config.MAX_FILE_BYTES + 1)
    if len(data) > config.MAX_FILE_BYTES:
        raise HTTPException(413, "file too large")
    _validate_upload(rel.as_posix(), data)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {"stored": rel.as_posix(), "bytes": len(data)}


@app.get("/projects")
def list_projects():
    if not config.PROJECTS.is_dir():
        return []
    return sorted(p.name for p in config.PROJECTS.iterdir() if p.is_dir())


@app.get("/projects/{project}")
def project_meta(project: str):
    d = _project_dir_or_404(project)
    meta_path = d / "project.json"
    if not meta_path.is_file():
        raise HTTPException(404, "project.json missing")
    return json.loads(meta_path.read_text())


@app.get("/projects/{project}/files")
def project_files(project: str):
    """File inventory for a project folder (path, bytes, sha256, type)."""
    d = _project_dir_or_404(project)
    out = []
    for p in sorted(d.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        data = p.read_bytes()
        rel = p.relative_to(d).as_posix()
        out.append({"path": rel, "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "type": p.suffix.lower() or "file"})
    return out


@app.get("/projects/{project}/runs")
def project_runs(project: str):
    _project_dir_or_404(project)
    return store.runs_for_project(project)


def _start_audit(project: str, offline: bool, model=None) -> str:
    api_id = uuid.uuid4().hex[:8]
    job = {"project": project, "internal": None, "done": threading.Event(),
           "result": None, "error": None, "approval_wait": threading.Event(),
           "reply": None, "model": model}
    with _JOBS_LOCK:
        _JOBS[api_id] = job
    store.put(api_id, "job", "job",
              {"api_run_id": api_id, "project": project, "status": "starting",
               "mode": "offline" if offline else "live"})

    def decide(message: str, run_id: str | None = None):
        # The workflow hands us the EXACT internal run id at the approval
        # pause — no guessing via runs_for_project, which races on concurrent
        # audits of the same project.
        if run_id:
            job["internal"] = run_id
        elif not job.get("internal"):
            runs = store.runs_for_project(project)
            if runs:
                job["internal"] = runs[-1]
        if job.get("internal"):
            store.put(job["internal"], "job", api_id,
                      {"api_run_id": api_id, "project": project,
                       "status": "awaiting_approval"})
        job["approval_message"] = message
        job["approval_wait"].set()
        # Block until the API supplies the reviewer's reply (or 24h timeout).
        deadline = time.time() + 24 * 3600
        while job["reply"] is None and time.time() < deadline:
            time.sleep(0.25)
        return job["reply"]

    def work():
        try:
            result = asyncio.run(cli.audit(project, offline=offline, model=model,
                                            decide=decide))
            job["result"] = result
            job["internal"] = result.get("run_id") if isinstance(result, dict) else None
            if job["internal"] is None:
                runs = store.runs_for_project(project)
                job["internal"] = runs[-1] if runs else None
            if job["internal"]:
                store.put(job["internal"], "job", api_id,
                          {"api_run_id": api_id, "project": project,
                           "status": "finished",
                           "decision": (job["result"] or {}).get("decision")
                           if isinstance(job["result"], dict) else None})
        except Exception as e:  # surfaced via GET /runs/{id}
            job["error"] = str(e)
            store.put(api_id, "job", "job",
                      {"api_run_id": api_id, "project": project,
                       "status": "failed", "error": str(e)})
        finally:
            job["done"].set()

    threading.Thread(target=work, daemon=True).start()
    return api_id


@app.post("/projects/{project}/runs")
def start_run(project: str, offline: bool = False):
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


@app.get("/runs/{run_id}/challenges")
def run_challenges(run_id: str):
    run = _resolve(run_id)
    return {"challenges": list(store.all_(run, "challenge").values()),
            "reviews": list(store.all_(run, "review").values()),
            "review_status": store.all_(run, "review_status")}


@app.get("/runs/{run_id}/evidence/{evidence_id}")
def run_evidence(run_id: str, evidence_id: str):
    """Retrieve a single evidence record for the frontend evidence viewer."""
    doc = store.lookup(_resolve(run_id), evidence_id)
    if doc is None:
        raise HTTPException(404, f"evidence {evidence_id!r} not found")
    return doc


@app.post("/runs/{run_id}/approval")
def submit_approval(run_id: str, body: ApprovalIn):
    decision = body.decision.strip().lower()
    if decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be 'approve' or 'reject'")
    reviewer = body.reviewer.strip()
    if not reviewer:
        raise HTTPException(400, "reviewer identity is required")
    job = _JOBS.get(run_id)
    if not job:
        raise HTTPException(404, "no live run; approvals must be submitted while the "
                                 "audit is paused at the human-review step")
    if job["reply"] is not None:
        raise HTTPException(409, "approval already submitted for this run")
    if not job["approval_wait"].is_set():
        raise HTTPException(409, "audit is not waiting for approval")
    job["reply"] = {"decision": decision, "reviewer": reviewer,
                    "comment": body.comment, "acknowledge": body.acknowledge}
    return {"accepted": True}


@app.post("/runs/{run_id}/reaudit")
def reaudit(run_id: str, offline: bool = False):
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
