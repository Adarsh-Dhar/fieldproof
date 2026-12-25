"""Tests for the human review workbench: finding reviews, evidence requests,
dispositions and their trace/report integration."""
import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def finding(fid, node="timing", message="issue", evidence=()):
    return {"id": fid, "node": node, "rule": "NBW-WALK-START",
            "subject": "SV-1", "severity": "high", "status": "failed",
            "message": message, "evidence": list(evidence)}


def seed_pair(folder="rwp"):
    """Approved baseline 'rw-prev' + current run 'rw-new' of one project."""
    store.put("rw-prev", "meta", "project",
              {"folder": folder, "files": {}})
    store.put("rw-prev", "done", "done",
              {"project": folder, "decision": "approve"})
    store.put("rw-prev", "check_status", "timing_check", "ran")
    store.put("rw-prev", "check_status", "claim_audit", "ran")
    store.put("rw-prev", "finding", "F-ai", {
        "id": "F-ai", "node": "claim", "rule": "CLAIM-Q",
        "subject": "C01 wording", "severity": "medium", "status": "failed",
        "message": "ai-only disappeared finding", "evidence": []})
    store.put("rw-prev", "action", "F-ai", {
        "finding_id": "F-ai", "type": "correct_wording",
        "closing_test": "re-audit clean", "status": "proposed"})

    store.put("rw-new", "meta", "project",
              {"folder": folder, "files": {}})
    store.put("rw-new", "meta", "evidence_manifest",
              {"manifest_sha256": "manifest-new"})
    store.put("rw-new", "check_status", "timing_check", "ran")
    store.put("rw-new", "check_status", "claim_audit", "ran")
    store.put("rw-new", "finding", "F-cur", finding("F-cur"))
    store.put("rw-new", "evidence", "EV-1", {"kind": "evidence"})
    store.put("rw-new", "verdict", "C01",
              {"verdict": "cannot_assess", "human_review_required": True})
    store.put("rw-new", "claim", "C01", {"claim_id": "C01", "quote": "q"})


def review_body(**kw):
    body = {"finding_id": "F-cur", "decision": "confirm",
            "reviewer": "Sam Ecologist", "declared_role": "ecologist",
            "rationale": "checked against the survey records",
            "evidence_ids": [], "acknowledge": True}
    body.update(kw)
    return body


# ------------------------------------------------------------- workbench ----

def test_workbench_retrieval(client):
    seed_pair()
    r = client.get("/runs/rw-new/review-workbench")
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["run_id"] == "rw-new"
    assert b["project"] == "rwp"
    assert b["locked"] is False
    assert {f["id"] for f in b["findings"]} == {"F-cur"}
    assert b["latest_reviews"] == {}
    assert b["review_events"] == []
    assert b["evidence_requests"] == []
    assert b["has_comparison"] is True
    # F-ai disappeared and is AI-only -> pending human disposition
    assert any(d["finding_id"] == "F-ai" for d in b["pending_comparison"])
    assert b["claims_requiring_review"] == ["C01"]
    assert b["summary"]["awaiting_review"] >= 1
    assert b["summary"]["evidence_requests_open"] == 0
    assert b["evidence_manifest_sha256"] == "manifest-new"


def test_workbench_unknown_run(client):
    assert client.get("/runs/nope/review-workbench").status_code == 404


# --------------------------------------------------------- finding reviews ---

def test_confirm_event(client):
    seed_pair()
    before = dict(store.get("rw-new", "finding", "F-cur"))
    r = client.post("/runs/rw-new/finding-reviews", json=review_body())
    assert r.status_code == 200, r.text
    ev = r.json()["event"]
    assert ev["decision"] == "confirm"
    assert ev["finding_id"] == "F-cur"
    assert ev["reviewer"] == "Sam Ecologist"
    assert ev["evidence_manifest_sha256"] == "manifest-new"
    # original finding record untouched
    assert store.get("rw-new", "finding", "F-cur") == before
    # latest review derived
    assert store.get("rw-new", "human_review_latest", "F-cur")["event_id"] \
        == ev["event_id"]


def test_dispute_event(client):
    seed_pair()
    r = client.post("/runs/rw-new/finding-reviews",
                    json=review_body(decision="dispute",
                                     rationale="evidence actually covers this"))
    assert r.status_code == 200, r.text
    assert r.json()["event"]["decision"] == "dispute"
    assert store.get("rw-new", "finding", "F-cur")["message"] == "issue"


def test_not_applicable_event(client):
    seed_pair()
    r = client.post("/runs/rw-new/finding-reviews",
                    json=review_body(decision="not_applicable",
                                     rationale="survey window makes this moot"))
    assert r.status_code == 200, r.text
    assert r.json()["event"]["decision"] == "not_applicable"
    # a pure judgement: the finding still exists unchanged
    assert store.get("rw-new", "finding", "F-cur") is not None


def test_review_validation_errors(client):
    seed_pair()
    assert client.post("/runs/rw-new/finding-reviews",
                       json=review_body(reviewer="  ")).status_code == 422
    assert client.post("/runs/rw-new/finding-reviews",
                       json=review_body(decision="bogus")).status_code == 422
    assert client.post("/runs/rw-new/finding-reviews",
                       json=review_body(acknowledge=False)).status_code == 400
    assert client.post("/runs/rw-new/finding-reviews",
                       json=review_body(decision="dispute",
                                        rationale="short")).status_code == 400
    assert client.post("/runs/rw-new/finding-reviews",
                       json=review_body(evidence_ids=["NOPE"])).status_code == 400
    # unknown finding
    assert client.post("/runs/rw-new/finding-reviews",
                       json=review_body(finding_id="F-missing")).status_code == 404


def test_review_history_append_only(client):
    seed_pair()
    r1 = client.post("/runs/rw-new/finding-reviews", json=review_body()).json()
    r2 = client.post("/runs/rw-new/finding-reviews",
                     json=review_body(decision="dispute",
                                      rationale="second look disagrees")).json()
    events = store.all_("rw-new", "human_review_event")
    assert {e["event_id"] for e in (r1["event"], r2["event"])} <= set(events)
    assert len(events) == 2
    latest = store.get("rw-new", "human_review_latest", "F-cur")
    assert latest["event_id"] == r2["event"]["event_id"]
    assert latest["decision"] == "dispute"


def test_review_with_evidence(client):
    seed_pair()
    r = client.post("/runs/rw-new/finding-reviews",
                    json=review_body(evidence_ids=["EV-1"]))
    assert r.status_code == 200, r.text
    assert r.json()["event"]["evidence_ids"] == ["EV-1"]


def test_review_does_not_change_approval(client):
    seed_pair()
    store.put("rw-new", "meta", "approval",
              {"decision": "pending"})
    client.post("/runs/rw-new/finding-reviews", json=review_body())
    assert store.get("rw-new", "meta", "approval")["decision"] == "pending"
    assert store.get("rw-new", "done", "done") is None


def test_approved_run_locked(client):
    seed_pair()
    store.put("rw-new", "meta", "approval",
              {"decision": "approve", "reviewer": "boss"})
    r = client.post("/runs/rw-new/finding-reviews", json=review_body())
    assert r.status_code == 409
    assert store.all_("rw-new", "human_review_event") == {}


# ------------------------------------------------------------- resolve -------

def _resolve_body(**kw):
    body = {"finding_id": "F-ai", "decision": "resolve",
            "reviewer": "Sam Ecologist", "declared_role": "ecologist",
            "rationale": "resurvey confirms the claim wording is now accurate",
            "evidence_ids": ["EV-1"], "acknowledge": True}
    body.update(kw)
    return body


def test_ai_only_disappearance_requires_review(client):
    seed_pair()
    c = client.get("/runs/rw-new/compare").json()["comparison"]
    assert "ai-only disappeared finding" in c["requires_review"]
    assert "ai-only disappeared finding" not in c["resolved"]


def test_valid_human_disposition_resolves(client):
    seed_pair()
    r = client.post("/runs/rw-new/finding-reviews", json=_resolve_body())
    assert r.status_code == 200, r.text
    disp = store.get("rw-new", "disposition", "F-ai")
    assert disp["decision"] == "resolved"
    assert disp["reviewer"] == "Sam Ecologist"
    assert disp["evidence_ids"] == ["EV-1"]
    c = client.get("/runs/rw-new/compare").json()["comparison"]
    assert "ai-only disappeared finding" in c["resolved"]
    assert "ai-only disappeared finding" not in c["requires_review"]


def test_resolve_rejects_current_finding(client):
    seed_pair()
    r = client.post("/runs/rw-new/finding-reviews",
                    json=_resolve_body(finding_id="F-cur"))
    assert r.status_code == 400
    assert store.get("rw-new", "disposition", "F-cur") is None


def test_resolve_rejects_deterministic_finding(client):
    """A deterministic baseline finding whose closing test failed stays
    requires_review — a reviewer cannot override it manually."""
    store.put("det-prev", "meta", "project", {"folder": "detp", "files": {}})
    store.put("det-prev", "done", "done",
              {"project": "detp", "decision": "approve"})
    store.put("det-prev", "finding", "F-det", finding("F-det", node="timing"))
    store.put("det-prev", "action", "F-det", {
        "finding_id": "F-det", "type": "correct_timing",
        "closing_test": "timing check passes"})
    store.put("det-new", "meta", "project", {"folder": "detp", "files": {}})
    store.put("det-new", "check_status", "timing_check", "ran")
    store.put("det-new", "evidence", "EV-1", {"kind": "evidence"})
    c = client.get("/runs/det-new/compare").json()["comparison"]
    # deterministic check re-ran and still emits nothing? closing test passes
    # only if the check no longer emits it — checks.CHECKS['timing'] may not
    # reproduce in this bare store, so it resolves or requires review; either
    # way a manual resolve must be refused for a deterministic node.
    r = client.post("/runs/det-new/finding-reviews",
                    json=_resolve_body(finding_id="F-det"))
    assert r.status_code == 400
    assert store.get("det-new", "disposition", "F-det") is None


def test_resolve_rejects_unverified(client):
    """Baseline finding whose check did not run in the new audit is
    'unverified', never manually resolvable."""
    store.put("unv-prev", "meta", "project", {"folder": "unvp", "files": {}})
    store.put("unv-prev", "done", "done",
              {"project": "unvp", "decision": "approve"})
    store.put("unv-prev", "finding", "F-unv",
              finding("F-unv", node="coverage", message="coverage gap"))
    store.put("unv-new", "meta", "project", {"folder": "unvp", "files": {}})
    # no coverage_check status -> unverified
    store.put("unv-new", "evidence", "EV-1", {"kind": "evidence"})
    c = client.get("/runs/unv-new/compare").json()["comparison"]
    assert "coverage gap" in c["unverified"]
    r = client.post("/runs/unv-new/finding-reviews",
                    json=_resolve_body(finding_id="F-unv"))
    assert r.status_code == 400


def test_resolve_requires_current_evidence(client):
    seed_pair()
    r = client.post("/runs/rw-new/finding-reviews",
                    json=_resolve_body(evidence_ids=[]))
    assert r.status_code == 400
    # evidence must resolve in the CURRENT run, not only the baseline
    store.put("rw-prev", "evidence", "EV-OLD", {"kind": "evidence"})
    r = client.post("/runs/rw-new/finding-reviews",
                    json=_resolve_body(evidence_ids=["EV-OLD"]))
    assert r.status_code == 400


def test_not_applicable_disposition_not_resolved(client):
    seed_pair()
    r = client.post("/runs/rw-new/finding-reviews",
                    json=_resolve_body(decision="not_applicable",
                                       rationale="finding does not apply to "
                                                 "this species group"))
    assert r.status_code == 200, r.text
    c = client.get("/runs/rw-new/compare").json()["comparison"]
    assert "ai-only disappeared finding" in c["not_applicable"]
    assert "ai-only disappeared finding" not in c["resolved"]
    assert "ai-only disappeared finding" not in c["requires_review"]


# -------------------------------------------------------- evidence requests --

def _req_body(**kw):
    body = {"finding_id": "F-cur", "request_type": "supply_documentation",
            "description": "Please supply the SV-2 equipment calibration "
                           "certificate.",
            "requested_from": "site ecologist", "due_date": "2027-01-15",
            "reviewer": "Sam Ecologist"}
    body.update(kw)
    return body


def test_evidence_request_create(client):
    seed_pair()
    r = client.post("/runs/rw-new/evidence-requests", json=_req_body())
    assert r.status_code == 200, r.text
    req = r.json()["request"]
    assert req["status"] == "open"
    assert req["request_type"] == "supply_documentation"
    assert req["due_date"] == "2027-01-15"
    # append-only creation event
    events = store.all_("rw-new", "evidence_request_event")
    assert len(events) == 1
    assert next(iter(events.values()))["event"] == "created"
    # appears in workbench
    wb = client.get("/runs/rw-new/review-workbench").json()
    assert wb["summary"]["evidence_requests_open"] == 1
    assert wb["evidence_requests"][0]["events"]


def test_evidence_request_validation(client):
    seed_pair()
    assert client.post("/runs/rw-new/evidence-requests",
                       json=_req_body(request_type="bogus")).status_code == 422
    assert client.post("/runs/rw-new/evidence-requests",
                       json=_req_body(due_date="15/01/2027")).status_code == 422
    assert client.post("/runs/rw-new/evidence-requests",
                       json=_req_body(finding_id="F-missing")).status_code == 404


def test_evidence_request_fulfil(client):
    seed_pair()
    # a later run of the same project carrying the supplied evidence
    store.put("rw-next", "meta", "project", {"folder": "rwp", "files": {}})
    store.put("rw-next", "evidence", "EV-9", {"kind": "evidence"})
    req_id = client.post("/runs/rw-new/evidence-requests",
                         json=_req_body()).json()["request"]["id"]
    r = client.post(f"/runs/rw-new/evidence-requests/{req_id}/fulfill",
                    json={"submission_run_id": "rw-next",
                          "evidence_ids": ["EV-9"],
                          "reviewer": "Sam Ecologist",
                          "note": "certificate uploaded with re-audit"})
    assert r.status_code == 200, r.text
    req = r.json()["request"]
    assert req["status"] == "fulfilled"
    assert req["submission_run_id"] == "rw-next"
    assert req["evidence_ids"] == ["EV-9"]
    events = store.all_("rw-new", "evidence_request_event")
    assert len(events) == 2
    assert any(e["event"] == "fulfilled" for e in events.values())
    # fulfilling does NOT resolve the finding
    assert store.get("rw-new", "human_review_latest", "F-cur") is None
    # history remains visible
    wb = client.get("/runs/rw-new/review-workbench").json()
    assert wb["evidence_requests"][0]["status"] == "fulfilled"
    assert len(wb["evidence_requests"][0]["events"]) == 2


def test_fulfil_invalid_evidence(client):
    seed_pair()
    store.put("rw-next", "meta", "project", {"folder": "rwp", "files": {}})
    req_id = client.post("/runs/rw-new/evidence-requests",
                         json=_req_body()).json()["request"]["id"]
    r = client.post(f"/runs/rw-new/evidence-requests/{req_id}/fulfill",
                    json={"submission_run_id": "rw-next",
                          "evidence_ids": ["EV-MISSING"],
                          "reviewer": "Sam", "note": "see attached"})
    assert r.status_code == 400
    assert store.get("rw-new", "evidence_request", req_id)["status"] == "open"


def test_fulfil_cross_project_rejected(client):
    seed_pair()
    store.put("other-run", "meta", "project", {"folder": "other", "files": {}})
    store.put("other-run", "evidence", "EV-9", {"kind": "evidence"})
    req_id = client.post("/runs/rw-new/evidence-requests",
                         json=_req_body()).json()["request"]["id"]
    r = client.post(f"/runs/rw-new/evidence-requests/{req_id}/fulfill",
                    json={"submission_run_id": "other-run",
                          "evidence_ids": ["EV-9"],
                          "reviewer": "Sam", "note": "wrong project"})
    assert r.status_code == 400


def test_evidence_request_create_locked(client):
    """New evidence requests are refused once the audit has a final
    approve/reject decision — fulfilment of existing requests stays open."""
    seed_pair()
    store.put("rw-new", "meta", "approval",
              {"decision": "approve", "reviewer": "boss"})
    r = client.post("/runs/rw-new/evidence-requests", json=_req_body())
    assert r.status_code == 409
    assert store.all_("rw-new", "evidence_request") == {}


def test_evidence_request_create_rejected_locked(client):
    seed_pair()
    store.put("rw-new", "meta", "approval",
              {"decision": "reject", "reviewer": "boss"})
    r = client.post("/runs/rw-new/evidence-requests", json=_req_body())
    assert r.status_code == 409
    assert store.all_("rw-new", "evidence_request") == {}


def test_fulfil_after_approval_allowed(client):
    """An existing open request can still be fulfilled with later-run
    evidence after the original run is approved."""
    seed_pair()
    store.put("rw-next", "meta", "project", {"folder": "rwp", "files": {}})
    store.put("rw-next", "evidence", "EV-9",
              {"kind": "evidence", "source_file": "cert.pdf",
               "file_sha256": "ab" * 32})
    req_id = client.post("/runs/rw-new/evidence-requests",
                         json=_req_body()).json()["request"]["id"]
    store.put("rw-new", "meta", "approval",
              {"decision": "approve", "reviewer": "boss"})
    r = client.post(f"/runs/rw-new/evidence-requests/{req_id}/fulfill",
                    json={"submission_run_id": "rw-next",
                          "evidence_ids": ["EV-9"],
                          "reviewer": "Sam Ecologist",
                          "note": "certificate supplied with re-audit"})
    assert r.status_code == 200, r.text
    assert r.json()["request"]["status"] == "fulfilled"


def test_fulfil_duplicate_rejected(client):
    seed_pair()
    store.put("rw-next", "meta", "project", {"folder": "rwp", "files": {}})
    store.put("rw-next", "evidence", "EV-9", {"kind": "evidence"})
    req_id = client.post("/runs/rw-new/evidence-requests",
                         json=_req_body()).json()["request"]["id"]
    body = {"submission_run_id": "rw-next", "evidence_ids": ["EV-9"],
            "reviewer": "Sam", "note": "done"}
    assert client.post(
        f"/runs/rw-new/evidence-requests/{req_id}/fulfill",
        json=body).status_code == 200
    assert client.post(
        f"/runs/rw-new/evidence-requests/{req_id}/fulfill",
        json=body).status_code == 409


# ------------------------------------------------------------- integration ---

def test_trace_includes_human_review(client):
    from fieldproof import trace
    seed_pair()
    client.post("/runs/rw-new/finding-reviews", json=review_body())
    client.post("/runs/rw-new/evidence-requests", json=_req_body())
    t = trace.build_trace("rw-new")
    kinds = {n["kind"] for n in t["nodes"]}
    assert "human_review_event" in kinds
    assert "evidence_request" in kinds
    assert "evidence_request_event" in kinds
    rels = {l["rel"] for l in t["links"]}
    assert "reviews_finding" in rels
    assert "about" in rels
    assert "updates" in rels
    # human review is NOT conflated with AI adversarial review nodes
    assert not any(n["kind"] == "review" and "human" in n["id"]
                   for n in t["nodes"])


def test_trace_human_review_cross_run_citation(client):
    """A reviewer citing evidence that only exists in the approved baseline
    run produces a verified external_evidence_reference, not a dangling ref."""
    from fieldproof import trace
    seed_pair()
    store.put("rw-prev", "evidence", "EV-OLD",
              {"kind": "evidence", "source_file": "baseline-survey.csv",
               "file_sha256": "ef" * 32})
    r = client.post("/runs/rw-new/finding-reviews",
                    json=review_body(evidence_ids=["EV-OLD"]))
    assert r.status_code == 200, r.text
    ev = r.json()["event"]
    assert ev["evidence_sources"] == {"EV-OLD": "rw-prev"}
    t = trace.build_trace("rw-new")
    ext = next((n for n in t["nodes"]
                if n["kind"] == "external_evidence_reference"), None)
    assert ext is not None
    assert ext["id"] == "external:rw-prev:EV-OLD"
    assert ext["source_run"] == "rw-prev"
    assert ext["evidence_id"] == "EV-OLD"
    assert ext["source_file"] == "baseline-survey.csv"
    assert ext["verified"] is True
    assert any(l["to"] == ext["id"] and l["rel"] == "cites"
               for l in t["links"])
    assert not any(d["ref"] == "EV-OLD" for d in t["dangling"])


def test_trace_external_evidence_reference(client):
    """Fulfilled cross-run evidence appears as a verified
    external_evidence_reference node, not a dangling citation."""
    from fieldproof import trace
    seed_pair()
    store.put("rw-next", "meta", "project", {"folder": "rwp", "files": {}})
    store.put("rw-next", "evidence", "EV-9",
              {"kind": "evidence", "source_file": "cert.pdf",
               "file_sha256": "cd" * 32})
    req_id = client.post("/runs/rw-new/evidence-requests",
                         json=_req_body()).json()["request"]["id"]
    client.post(f"/runs/rw-new/evidence-requests/{req_id}/fulfill",
                json={"submission_run_id": "rw-next",
                      "evidence_ids": ["EV-9"],
                      "reviewer": "Sam Ecologist", "note": "supplied"})
    t = trace.build_trace("rw-new")
    ext = next((n for n in t["nodes"]
                if n["kind"] == "external_evidence_reference"), None)
    assert ext is not None
    assert ext["id"] == f"external:rw-next:EV-9"
    assert ext["source_run"] == "rw-next"
    assert ext["evidence_id"] == "EV-9"
    assert ext["source_file"] == "cert.pdf"
    assert ext["file_sha256"] == "cd" * 32
    assert ext["verified"] is True
    # links resolve to the external node — nothing dangling for EV-9
    assert any(l["to"] == ext["id"] and l["rel"] == "fulfilled_with"
               for l in t["links"])
    assert not any(d["ref"] == "EV-9" for d in t["dangling"])


def test_report_includes_human_review(client):
    from fieldproof import report as report_mod
    seed_pair()
    client.post("/runs/rw-new/finding-reviews", json=review_body())
    client.post("/runs/rw-new/evidence-requests", json=_req_body())
    path = report_mod.build("rw-new")
    text = open(path).read()
    assert "Human finding reviews and evidence requests" in text
    assert "Sam Ecologist" in text
    assert "supply_documentation" in text
    assert "Findings without a human review decision" in text


# ------------------------------------------------- remediation progress -----

def _status_body(**kw):
    body = {"status": "in_progress", "reviewer": "Sam Ecologist",
            "note": "Site team fitted the replacement bat detector bracket "
                    "and booked the follow-up survey.",
            "evidence_ids": [], "acknowledge": True}
    body.update(kw)
    return body


def _seed_action():
    store.put("rw-new", "action", "F-cur", {
        "finding_id": "F-cur", "type": "additional_survey",
        "priority": "high", "description": "Run a follow-up survey.",
        "closing_test": "timing check passes", "status": "proposed"})


def test_remediation_progress_recorded(client):
    seed_pair()
    _seed_action()
    before = dict(store.get("rw-new", "action", "F-cur"))
    r = client.post("/runs/rw-new/actions/F-cur/status", json=_status_body())
    assert r.status_code == 200, r.text
    ev = r.json()["event"]
    assert ev["status"] == "in_progress"
    assert ev["finding_id"] == "F-cur"
    # append-only event + latest projection
    assert store.get("rw-new", "action_status_latest", "F-cur")[
        "event_id"] == ev["event_id"]
    # the original AI action record is never modified
    assert store.get("rw-new", "action", "F-cur") == before


def test_remediation_progress_visible_in_actions(client):
    seed_pair()
    _seed_action()
    client.post("/runs/rw-new/actions/F-cur/status",
                json=_status_body(status="awaiting_reaudit",
                                  evidence_ids=["EV-1"]))
    actions = client.get("/runs/rw-new/actions").json()
    item = next(a for a in actions if a["finding_id"] == "F-cur")
    assert item["status"] == "proposed"          # AI proposal unchanged
    assert item["tracking_status"] == "awaiting_reaudit"
    assert item["tracking_reviewer"] == "Sam Ecologist"
    assert item["tracking_evidence_ids"] == ["EV-1"]
    assert item["tracking_timestamp"]
    # also surfaced through the review workbench payload
    wb = client.get("/runs/rw-new/review-workbench").json()
    wb_item = next(a for a in wb["actions"]
                   if a["finding_id"] == "F-cur")
    assert wb_item["tracking_status"] == "awaiting_reaudit"


def test_remediation_progress_validation(client):
    seed_pair()
    _seed_action()
    assert client.post("/runs/rw-new/actions/F-cur/status",
                       json=_status_body(acknowledge=False)).status_code == 400
    assert client.post("/runs/rw-new/actions/F-cur/status",
                       json=_status_body(note="short")).status_code == 422
    assert client.post("/runs/rw-new/actions/F-cur/status",
                       json=_status_body(status="verified")).status_code == 422
    assert client.post("/runs/rw-new/actions/F-missing/status",
                       json=_status_body()).status_code == 404
    assert client.post("/runs/rw-new/actions/F-cur/status",
                       json=_status_body(evidence_ids=["NOPE"])).status_code == 400


def test_remediation_progress_does_not_resolve_finding(client):
    """Recording progress — even 'awaiting_reaudit' — never resolves the
    finding; only a passing re-audit closing test can do that."""
    seed_pair()
    client.post("/runs/rw-new/actions/F-cur/status",
                json=_status_body(status="awaiting_reaudit"))
    c = client.get("/runs/rw-new/compare").json()["comparison"]
    # F-cur is a disappeared baseline AI finding: still requires review,
    # not resolved by the human progress note.
    assert "ai-only disappeared finding" in c["requires_review"]
    assert "ai-only disappeared finding" not in c["resolved"]
    assert store.get("rw-new", "disposition", "F-cur") is None
