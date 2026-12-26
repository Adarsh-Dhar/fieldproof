"""Tests for append-only claim deliberation and evidence lineage."""
import pytest
from fastapi.testclient import TestClient

from fieldproof import api, config, deliberation, store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def seed_claim(run="delib-run", claim_id="C01"):
    store.put(run, "meta", "project", {"folder": "synthetic-site"})
    claim = {
        "claim_id": claim_id,
        "quote": "No bats are present on the site.",
        "page": 4,
        "source_locator": "page 4, paragraph 2",
        "source_file_id": "DOC-p4",
        "type": "species_absence",
    }
    store.put(run, "claim", claim_id, claim)
    store.put(run, "page", "DOC-p4", {
        "kind": "page", "page": 4, "source_file": "report.pdf",
        "file_sha256": "b" * 64, "locator": "page 4",
    })
    store.put(run, "observation", "OBS-1", {
        "observation_id": "OBS-1", "source_file": "observations.csv",
        "source_row": 3, "file_sha256": "a" * 64,
    })
    return claim


def test_assessment_revisions_are_append_only_and_numbered(client):
    run = "revision-run"
    seed_claim(run)

    first = deliberation.record_assessment(
        run, "C01", round_number=0,
        proposed={"verdict": "supported", "reasoning": "Initial reasoning."},
        guarded={"verdict": "cannot_assess", "reasoning": "Guarded reasoning.",
                 "evidence_for": [], "evidence_against": ["OBS-1"],
                 "missing": ["SV-2"]},
        guardrail_events=[{
            "event_id": "guard-1", "status": "intervened",
            "details": {"reason_code": "absolute_absence_cap",
                        "proposed_verdict": "supported",
                        "verdict": "cannot_assess"},
        }],
    )
    second = deliberation.record_assessment(
        run, "C01", round_number=1,
        proposed={"verdict": "not_supported", "reasoning": "Revised reasoning."},
        guarded={"verdict": "not_supported", "reasoning": "Revised reasoning.",
                 "evidence_for": [], "evidence_against": ["OBS-1"],
                 "missing": []},
    )

    stored = store.all_(run, "claim_revision")
    assert len(stored) == 2
    assert first["version"] == 1
    assert second["version"] == 2
    assert first["proposed_verdict"] == "supported"
    assert first["final_verdict"] == "cannot_assess"
    assert first["guardrail_events"][0]["rule"] == "absolute_absence_cap"
    assert second["final_verdict"] == "not_supported"


def test_history_endpoint_joins_revisions_reviews_human_decisions_and_lineage(client):
    run = "full-history-run"
    seed_claim(run)
    deliberation.record_assessment(
        run, "C01", round_number=0,
        proposed={"verdict": "supported", "reasoning": "Initial model proposal."},
        guarded={"verdict": "cannot_assess", "reasoning": "Finite surveys do not prove absolute absence.",
                 "evidence_for": [], "evidence_against": ["OBS-1"],
                 "missing": ["SV-2"]},
        guardrail_events=[{
            "event_id": "g1", "status": "intervened",
            "details": {"reason_code": "absolute_absence_cap",
                        "proposed_verdict": "supported",
                        "verdict": "cannot_assess"},
        }],
    )
    deliberation.record_adversarial_review(
        run, "C01", round_number=1, result="challenged",
        question="The observation register contains a record that conflicts with the absolute statement.",
        challenge_reason="contradictory_evidence", evidence_ids=["OBS-1"],
    )
    store.put(run, "finding", "F-claim", {
        "id": "F-claim", "node": "claim", "claim_id": "C01",
        "subject": "No bats are present on the site.",
        "severity": "critical", "status": "failed",
        "message": "Claim is contradicted.", "evidence": ["OBS-1"],
    })
    store.put(run, "human_review_event", "human-1", {
        "event_id": "human-1", "finding_id": "F-claim", "claim_id": "C01",
        "run_id": run, "reviewer": "Qualified reviewer",
        "actor_role": "ecologist_reviewer", "credentials_status": "verified",
        "decision": "confirm", "rationale": "The cited observation was checked.",
        "evidence_ids": ["OBS-1"], "evidence_sources": {"OBS-1": run},
        "timestamp": "2999-12-26T12:00:00+00:00",
    })
    store.put(run, "evidence_request", "request-1", {
        "id": "request-1", "finding_id": "F-claim", "claim_id": "C01",
        "request_type": "supply_documentation", "description": "Supply the visit field sheet.",
        "status": "open", "created_at": "2999-12-26T12:01:00+00:00",
    })
    store.put(run, "evidence_request_event", "request-event-1", {
        "event_id": "request-event-1", "request_id": "request-1",
        "event": "created", "timestamp": "2999-12-26T12:01:00+00:00",
    })
    store.put(run, "action", "F-claim", {
        "finding_id": "F-claim", "type": "supply_evidence",
        "description": "Supply the original visit field sheet.",
        "status": "proposed",
    })

    store.put(run, "action_status_event", "remediation-1", {
        "event_id": "remediation-1", "finding_id": "F-claim", "claim_id": "C01",
        "status": "awaiting_reaudit", "reviewer": "Project Manager",
        "note": "Corrected survey file supplied.", "evidence_ids": ["OBS-1"],
        "timestamp": "2999-12-26T12:02:00+00:00",
    })

    response = client.get(f"/runs/{run}/claims/C01/history")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["claim"]["claim_id"] == "C01"
    assert body["history_complete"] is True
    assert len(body["revisions"]) == 1
    assert body["revisions"][0]["proposed_verdict"] == "supported"
    assert body["revisions"][0]["final_verdict"] == "cannot_assess"
    assert body["revisions"][0]["guardrail_events"][0]["rule"] == "absolute_absence_cap"
    assert body["adversarial_events"][0]["result"] == "challenged"
    assert body["adversarial_events"][0]["question"].startswith("The observation")
    assert body["human_reviews"][0]["decision"] == "confirm"
    assert body["evidence_requests"][0]["id"] == "request-1"
    assert body["related_findings"][0]["id"] == "F-claim"
    assert body["human_review_access"] is True
    assert body["evidence_request_access"] is True
    assert body["remediation_access"] is True
    assert [event["event_type"] for event in body["timeline"]] == [
        "assessment", "adversarial_review", "human_review",
        "evidence_request", "remediation_progress",
    ]
    page_ref = next(ref for ref in body["evidence_lineage"]
                    if ref["evidence_id"] == "DOC-p4")
    assert page_ref["source_page"] == 4
    lineage = next(item for item in body["evidence_lineage"]
                   if item["evidence_id"] == "OBS-1")
    assert lineage["exists"] is True
    assert "contradicts_or_limits_claim" in lineage["relationships"]
    assert lineage["source_file"] == "observations.csv"
    assert lineage["source_row"] == 3


def test_history_does_not_mix_another_claims_records(client):
    run = "claim-isolation-run"
    seed_claim(run, "C01")
    store.put(run, "claim", "C02", {
        "claim_id": "C02", "quote": "Another claim", "type": "other",
    })
    deliberation.record_adversarial_review(
        run, "C02", round_number=1, result="challenged",
        question="This belongs to C02.",
    )
    response = client.get(f"/runs/{run}/claims/C01/history")
    assert response.status_code == 200
    assert response.json()["adversarial_events"] == []


def test_history_supports_legacy_reviews_without_claim_revisions(client):
    run = "legacy-history-run"
    seed_claim(run)
    store.put(run, "review", "C01-1", {
        "claim_id": "C01", "round": 1, "result": "accepted",
        "evidence_ids": ["OBS-1"],
    })
    store.put(run, "challenge", "C01-0", {
        "claim_id": "C01", "round": 0, "question": "Legacy challenge",
        "evidence_ids": ["OBS-1"], "challenge_reason": "missing_evidence",
    })
    response = client.get(f"/runs/{run}/claims/C01/history")
    assert response.status_code == 200
    body = response.json()
    assert body["history_complete"] is False
    assert body["adversarial_events"][0]["legacy_record"] is True
    assert any(
        event.get("question") == "Legacy challenge"
        for event in body["adversarial_events"]
    )


def test_history_unknown_claim_returns_404(client):
    run = "missing-claim-run"
    store.put(run, "meta", "project", {"folder": "synthetic-site"})
    response = client.get(f"/runs/{run}/claims/C404/history")
    assert response.status_code == 404


def test_related_findings_are_joined_by_explicit_claim_id_and_legacy_quote(client):
    run = "claim-join-run"
    claim = seed_claim(run)
    store.put(run, "finding", "F-explicit", {
        "id": "F-explicit", "node": "claim", "claim_id": "C01",
        "subject": "not the quote", "message": "Explicit relation",
    })
    store.put(run, "finding", "F-legacy", {
        "id": "F-legacy", "node": "claim",
        "subject": claim["quote"], "message": "Legacy relation",
    })
    store.put(run, "finding", "F-other", {
        "id": "F-other", "node": "claim", "claim_id": "C02",
        "subject": claim["quote"], "message": "Different claim",
    })
    result = deliberation.build_history(run, "C01")
    ids = {item["id"] for item in result["related_findings"]}
    assert ids == {"F-explicit", "F-legacy"}


def test_read_only_auditor_does_not_receive_human_review_notes(client, monkeypatch):
    run = "restricted-history-run"
    seed_claim(run)
    store.put(run, "finding", "F-claim", {
        "id": "F-claim", "node": "claim", "claim_id": "C01",
        "subject": "No bats are present on the site.",
        "severity": "high", "status": "failed", "message": "Review me.",
    })
    claim = store.get(run, "claim", "C01")
    claim["quote"] = "The roost is at 52.123456, -1.234567."
    store.put(run, "claim", "C01", claim)
    deliberation.record_assessment(
        run, "C01", round_number=0,
        proposed={"verdict": "cannot_assess",
                  "reasoning": "Coordinates 52.123456, -1.234567 are not needed."},
        guarded={"verdict": "cannot_assess",
                 "reasoning": "Coordinates 52.123456, -1.234567 are not needed.",
                 "evidence_for": [], "evidence_against": [], "missing": []},
    )
    store.put(run, "human_review_event", "human-secret", {
        "event_id": "human-secret", "finding_id": "F-claim", "claim_id": "C01",
        "decision": "dispute", "reviewer": "Private reviewer",
        "rationale": "Sensitive internal review note.",
        "evidence_ids": ["OBS-1"], "timestamp": "2026-12-26T13:00:00Z",
    })
    from fieldproof.auth.permissions import permissions_for
    identity = {
        "user_id": "auditor-1", "role": "read_only_auditor",
        "permissions": permissions_for("read_only_auditor"),
        "is_user": True, "credentials_status": "unverified",
    }
    monkeypatch.setattr(api, "_identity", lambda _request: identity)

    response = client.get(f"/runs/{run}/claims/C01/history")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["human_review_access"] is False
    assert body["evidence_request_access"] is False
    assert body["remediation_access"] is False
    assert body["human_reviews"] == []
    assert all(item["event_type"] != "human_review" for item in body["timeline"])
    assert "human_review" not in str(body["evidence_lineage"])
    assert "52.123456" not in body["claim"]["quote"]
    assert "52.123456" not in body["revisions"][0]["final_reasoning"]


def test_project_manager_sees_requests_and_remediation_but_not_ecologist_notes(
    client, monkeypatch
):
    run = "project-manager-history-run"
    seed_claim(run)
    store.put(run, "finding", "F-claim", {
        "id": "F-claim", "node": "claim", "claim_id": "C01",
        "subject": "No bats are present on the site.",
        "severity": "high", "status": "failed", "message": "Review me.",
    })
    store.put(run, "human_review_event", "human-note", {
        "event_id": "human-note", "finding_id": "F-claim", "claim_id": "C01",
        "decision": "confirm", "reviewer": "Ecologist",
        "rationale": "Restricted ecologist rationale.",
        "timestamp": "2026-12-26T13:00:00Z",
    })
    store.put(run, "evidence_request", "request-1", {
        "id": "request-1", "finding_id": "F-claim", "claim_id": "C01",
        "request_type": "supply_documentation",
        "description": "Please supply the original field sheet.",
        "status": "open",
    })
    store.put(run, "evidence_request_event", "request-event-1", {
        "event_id": "request-event-1", "request_id": "request-1",
        "event": "created", "timestamp": "2026-12-26T13:01:00Z",
    })
    store.put(run, "action", "F-claim", {
        "finding_id": "F-claim", "type": "supply_evidence",
        "description": "Supply the original field sheet.",
        "status": "proposed",
    })
    store.put(run, "action_status_event", "progress-1", {
        "event_id": "progress-1", "finding_id": "F-claim",
        "claim_id": "C01", "status": "in_progress",
        "reviewer": "Project Manager", "note": "Requested field sheet from surveyor.",
        "timestamp": "2026-12-26T13:02:00Z",
    })
    from fieldproof.auth.permissions import permissions_for
    identity = {
        "user_id": "manager-1", "role": "project_manager",
        "permissions": permissions_for("project_manager"),
        "is_user": True, "credentials_status": "unverified",
    }
    monkeypatch.setattr(api, "_identity", lambda _request: identity)

    response = client.get(f"/runs/{run}/claims/C01/history")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["human_review_access"] is False
    assert body["evidence_request_access"] is True
    assert body["remediation_access"] is True
    assert body["human_reviews"] == []
    assert body["evidence_requests"][0]["id"] == "request-1"
    assert body["remediation_events"][0]["status"] == "in_progress"
    assert all(item["event_type"] != "human_review" for item in body["timeline"])
    assert any(item["event_type"] == "evidence_request" for item in body["timeline"])
    assert any(item["event_type"] == "remediation_progress" for item in body["timeline"])


def test_legacy_current_verdict_still_builds_evidence_lineage(client):
    run = "legacy-verdict-lineage-run"
    seed_claim(run)
    store.put(run, "verdict", "C01", {
        "claim_id": "C01", "verdict": "cannot_assess",
        "reasoning": "Historical verdict",
        "evidence_for": [], "evidence_against": ["OBS-1"],
        "missing": ["SV-404"],
    })
    response = client.get(f"/runs/{run}/claims/C01/history")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["history_complete"] is False
    references = {item["evidence_id"]: item for item in body["evidence_lineage"]}
    assert "OBS-1" in references
    assert "current_verdict_limitation" in references["OBS-1"]["relationships"]
    assert "SV-404" in references
    assert references["SV-404"]["exists"] is False


def test_non_precise_roles_have_coordinates_redacted_from_all_narratives(
    client, monkeypatch
):
    run = "redaction-all-narratives-run"
    claim = seed_claim(run)
    claim["quote"] = "Roost located at 52.123456, -1.234567."
    store.put(run, "claim", "C01", claim)
    store.put(run, "finding", "F-claim", {
        "id": "F-claim", "node": "claim", "claim_id": "C01",
        "subject": claim["quote"], "message": "Location 52.123456, -1.234567.",
        "severity": "high", "status": "failed",
    })
    store.put(run, "evidence_request", "request-1", {
        "id": "request-1", "finding_id": "F-claim", "claim_id": "C01",
        "description": "Check location 52.123456, -1.234567.",
        "fulfil_note": "Coordinates 52.123456, -1.234567.",
        "status": "open",
    })
    store.put(run, "evidence_request_event", "request-event-1", {
        "event_id": "request-event-1", "request_id": "request-1",
        "event": "created", "note": "Coordinates 52.123456, -1.234567.",
    })
    from fieldproof.auth.permissions import permissions_for
    identity = {
        "user_id": "manager-1", "role": "project_manager",
        "permissions": permissions_for("project_manager"),
        "is_user": True, "credentials_status": "unverified",
    }
    monkeypatch.setattr(api, "_identity", lambda _request: identity)
    response = client.get(f"/runs/{run}/claims/C01/history")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "52.123456" not in str(body)
    assert "1.234567" not in str(body)
    assert "[precise coordinates redacted]" in str(body)


def test_cross_run_review_and_request_evidence_keep_their_source_run(client):
    run = "current-deliberation-run"
    prior = "prior-evidence-run"
    seed_claim(run)
    store.put(run, "finding", "F-claim", {
        "id": "F-claim", "node": "claim", "claim_id": "C01",
        "subject": "No bats are present on the site.",
        "severity": "high", "status": "failed", "message": "Review me.",
    })
    store.put(prior, "meta", "project", {"folder": "synthetic-site"})
    store.put(prior, "observation", "OBS-BASE", {
        "observation_id": "OBS-BASE", "source_file": "prior-observations.csv",
        "source_row": 8, "file_sha256": "c" * 64,
    })
    store.put(run, "human_review_event", "human-cross-run", {
        "event_id": "human-cross-run", "finding_id": "F-claim",
        "claim_id": "C01", "decision": "confirm",
        "reviewer": "Reviewer", "rationale": "Checked the prior record.",
        "evidence_ids": ["OBS-BASE"],
        "evidence_sources": {"OBS-BASE": prior},
        "timestamp": "2026-12-26T13:00:00Z",
    })
    store.put(run, "evidence_request", "request-cross-run", {
        "id": "request-cross-run", "finding_id": "F-claim",
        "claim_id": "C01", "description": "Provide the earlier observation record.",
        "status": "fulfilled", "submission_run_id": prior,
        "evidence_ids": ["OBS-BASE"],
    })

    response = client.get(f"/runs/{run}/claims/C01/history")
    assert response.status_code == 200, response.text
    body = response.json()
    ref = next(item for item in body["evidence_lineage"]
               if item["evidence_id"] == "OBS-BASE")
    assert ref["source_run_id"] == prior
    assert ref["exists"] is True
    assert ref["source_file"] == "prior-observations.csv"
    assert ref["source_row"] == 8
    assert "human_review" in ref["relationships"]
    assert "evidence_request_fulfilment" in ref["relationships"]
