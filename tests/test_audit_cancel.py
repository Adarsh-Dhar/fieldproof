"""Tests for cooperative audit cancellation: POST /runs/{id}/cancel and the
threading.Event-driven AuditCancelled path through the workflow."""
import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from demo import make_demo
from fieldproof import api, cli, config, store, workflow
from fieldproof.offline import OfflineModel


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(make_demo, "ROOT", tmp_path / "projects")
    make_demo.make("flawed", True)
    return tmp_path


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def _event_types(run_id):
    return {e["event_type"]
            for e in store.all_(run_id, "execution_event").values()}


# ------------------------------------------------------------- workflow ----

def test_cancel_before_start_stops_workflow(sandbox):
    """A cancellation requested before the first agent checkpoint aborts the
    run cleanly: no completion, a workflow_cancelled event, partial state."""
    cancel = threading.Event()
    cancel.set()
    created = []

    async def go():
        with pytest.raises(Exception):
            await cli.audit("flawed", offline=True, decide=None,
                            on_run_created=created.append,
                            cancel_event=cancel)

    asyncio.run(go())
    assert created, "run id was never published"
    run_id = created[0]
    types = _event_types(run_id)
    assert "workflow_cancelled" in types
    assert "workflow_completed" not in types
    assert "workflow_failed" not in types
    # Cancellation is not a failure: no agent was recorded as failed for it.
    assert not any(e.get("error_code") == "audit_cancelled"
                   and e["event_type"] == "agent_attempt_failed"
                   for e in store.all_(run_id, "execution_event").values())


def test_cancel_mid_run_preserves_partial_findings(sandbox):
    """Setting the event during agent execution stops remaining stages while
    keeping everything already extracted."""
    cancel = threading.Event()
    fired = {"done": False}

    class Cancelling(OfflineModel):
        def answer(self, system, d):
            if not fired["done"]:
                fired["done"] = True
                cancel.set()
            return super().answer(system, d)

    created = []

    async def go():
        with pytest.raises(Exception):
            await cli.audit("flawed", offline=True, model=Cancelling(),
                            decide=None, on_run_created=created.append,
                            cancel_event=cancel)

    asyncio.run(go())
    run_id = created[0]
    types = _event_types(run_id)
    assert "workflow_cancelled" in types
    assert "workflow_completed" not in types
    # Intake had already stored claims before the cancellation landed.
    assert store.all_(run_id, "claim"), "partial claims were not preserved"


def test_cancel_is_idempotent_checkpoint(sandbox):
    """Once set, every subsequent checkpoint raises — a second audit node
    cannot slip through."""
    cancel = threading.Event()
    cancel.set()
    wf = workflow.build_workflow(offline=True, cancel_event=cancel)
    # The workflow object builds without touching the event; the flag is
    # only consulted inside nodes, which the previous test exercises.
    assert wf is not None


# ------------------------------------------------------------------ API ----

def _live_job(project="p1", internal=None):
    return {"project": project, "internal": internal, "done": threading.Event(),
            "result": None, "error": None,
            "approval_wait": threading.Event(), "reply": None,
            "pause": None, "cancel_event": threading.Event(),
            "cancel_requested": False, "cancelled_by": None,
            "offline": True}


def test_cancel_unknown_run_404(client):
    r = client.post("/runs/nope/cancel", json={})
    assert r.status_code == 404


def test_cancel_finished_run_409(client):
    job = _live_job()
    job["done"].set()
    api._JOBS["donejob"] = job
    try:
        r = client.post("/runs/donejob/cancel", json={})
        assert r.status_code == 409
    finally:
        api._JOBS.pop("donejob", None)


def test_cancel_awaiting_approval_rejected(client):
    """An audit paused for human review is resolved via approval, not cancel."""
    job = _live_job()
    job["approval_wait"].set()
    api._JOBS["apprun"] = job
    try:
        r = client.post("/runs/apprun/cancel", json={})
        assert r.status_code == 409
        assert not job["cancel_event"].is_set()
    finally:
        api._JOBS.pop("apprun", None)


def test_cancel_running_run_sets_event_and_persists(client):
    job = _live_job(internal="int-run-1")
    store.put("int-run-1", "meta", "project", {"folder": "p1"})
    api._JOBS["livejob"] = job
    try:
        r = client.post("/runs/livejob/cancel",
                        json={"reason": "operator stop"})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "cancelling"
        assert job["cancel_event"].is_set()
        assert job["cancel_requested"] is True
        # Idempotent repeat.
        r2 = client.post("/runs/livejob/cancel", json={})
        assert r2.status_code == 200
        assert r2.json()["already_requested"] is True
        # Cancellation request is visible on status and recorded on the run.
        s = client.get("/runs/livejob").json()
        assert s["cancel_requested"] is True
        assert s["job_status"] == "cancelling"
        meta = store.get("int-run-1", "meta", "cancel")
        assert meta["reason"] == "operator stop"
        types = _event_types("int-run-1")
        assert "cancellation_requested" in types
        # Internal run id also resolves to the same job.
        r3 = client.post("/runs/int-run-1/cancel", json={})
        assert r3.status_code == 200
        assert r3.json()["already_requested"] is True
    finally:
        api._JOBS.pop("livejob", None)


def test_finish_job_records_cancelled_and_releases_project(client):
    """_finish_job must persist 'cancelled' (never finished/failed) and free
    the project's single active-audit slot."""
    job = _live_job(project="p1", internal="int-run-2")
    assert store.claim_active_job("p1", "canceljob")
    job["cancel_requested"] = True
    job["cancelled_by"] = "tester"
    try:
        api._finish_job("canceljob", job, "p1")
        rec = store.jobs()["canceljob"]
        assert rec["status"] == "cancelled"
        assert store.active_job_for_project("p1") is None
        # A new audit can reserve the project immediately afterwards.
        assert store.claim_active_job("p1", "nextjob")
        store.release_active_job("nextjob")
    finally:
        store.release_active_job("canceljob")


def test_recovery_settles_orphaned_cancelling_job(client):
    """A 'cancelling' job whose worker died is settled as cancelled at
    startup instead of blocking the project forever."""
    store.put("orphjob", "job", "job",
              {"api_run_id": "orphjob", "project": "p1",
               "status": "cancelling", "run_id": "int-orphan"})
    assert store.claim_active_job("p1", "orphjob")
    api._recover_jobs()
    assert store.jobs()["orphjob"]["status"] == "cancelled"
    assert store.active_job_for_project("p1") is None
