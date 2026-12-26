// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { api } from "../api/client";
import ClaimDeliberation from "./ClaimDeliberation";

vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: { ...original.api, claimHistory: vi.fn() },
  };
});

const mockHistory = vi.mocked(api.claimHistory);

const historyFixture = {
  run_id: "run-1",
  claim: {
    claim_id: "C01", quote: "No bats are present on the site.",
    page: 4, source_locator: "page 4", source_file_id: "DOC-p4",
    type: "species_absence",
  },
  current_verdict: { verdict: "cannot_assess" },
  revisions: [{
    revision_id: "rev-1", run_id: "run-1", claim_id: "C01",
    version: 1, round: 0, actor: "claim_auditor",
    assessment_status: "success", proposed_verdict: "supported",
    final_verdict: "cannot_assess",
    proposed_reasoning: "The model relied on limited survey evidence.",
    final_reasoning: "Finite surveys cannot establish absolute absence.",
    evidence_for: [], evidence_against: ["OBS-1"], missing: [],
    safer_wording: "No bats were recorded during the survey.",
    evidence_ids: ["OBS-1"],
    guardrail_events: [{
      event_id: "g-1", rule: "absolute_absence_cap",
      proposed_verdict: "supported", final_verdict: "cannot_assess",
      status: "intervened",
    }],
    timestamp: "2026-12-26T10:00:00Z",
  }],
  adversarial_events: [{
    event_id: "adv-1", run_id: "run-1", claim_id: "C01",
    actor: "adversarial_reviewer", round: 1, result: "challenged",
    question: "The observation register contains a conflicting record.",
    challenge_reason: "contradictory_evidence", evidence_ids: ["OBS-1"],
    timestamp: "2026-12-26T10:01:00Z",
  }],
  legacy_challenges: [],
  human_reviews: [{
    event_id: "human-1", finding_id: "F-1", run_id: "run-1",
    reviewer: "Reviewer", declared_role: "ecologist",
    decision: "confirm", rationale: "Reviewed the original record.",
    evidence_ids: ["OBS-1"], timestamp: "2026-12-26T10:02:00Z",
    actor_role: "ecologist_reviewer",
  }],
  related_findings: [{
    id: "F-1", node: "claim", rule: "CLAIM", subject: "No bats",
    severity: "high", status: "failed", message: "Claim requires review.",
    evidence: ["OBS-1"],
  }],
  evidence_requests: [{
    id: "req-1", finding_id: "F-1", request_type: "supply_documentation",
    description: "Supply the original field sheet.", reviewer: "Reviewer",
    created_at: "2026-12-26T10:03:00Z", status: "open",
  }],
  evidence_request_events: [],
  remediation_actions: [],
  remediation_events: [],
  timeline: [
    {
      timeline_id: "rev-1", event_type: "assessment",
      timestamp: "2026-12-26T10:00:00Z", actor: "claim_auditor",
      round: 0, version: 1, status: "success",
      proposed_verdict: "supported", final_verdict: "cannot_assess",
      reasoning: "Finite surveys cannot establish absolute absence.",
      evidence_ids: ["OBS-1"],
      guardrail_events: [{ event_id: "g-1", rule: "absolute_absence_cap",
        proposed_verdict: "supported", final_verdict: "cannot_assess",
        status: "intervened" }],
    },
    {
      timeline_id: "adv-1", event_type: "adversarial_review",
      timestamp: "2026-12-26T10:01:00Z", actor: "adversarial_reviewer",
      round: 1, status: "challenged",
      question: "The observation register contains a conflicting record.",
      evidence_ids: ["OBS-1"],
    },
  ],
  human_review_access: true,
  evidence_request_access: true,
  remediation_access: true,
  current_review_status: "accepted",
  evidence_lineage: [{
    evidence_id: "OBS-1", source_run_id: "run-1",
    relationships: ["contradicts_or_limits_claim", "adversarial_review"],
    exists: true, source_file: "observations.csv", source_row: 3, source_page: null,
    sha256: "a".repeat(64),
  }],
  history_complete: true,
};

describe("ClaimDeliberation", () => {
  beforeEach(() => {
    mockHistory.mockReset().mockResolvedValue(historyFixture as any);
  });

  it("shows model proposal, guarded verdict and explicit guardrail intervention", async () => {
    render(
      <MemoryRouter>
        <ClaimDeliberation runId="run-1" claimId="C01" />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Claim auditor revisions/)).toBeTruthy();
    expect(screen.getAllByText("Proposed:").length).toBeGreaterThan(0);
    expect(screen.getAllByText("absolute absence cap").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Finite surveys cannot establish absolute absence.").length).toBeGreaterThan(0);
  });

  it("shows adversarial and human review separately from the model verdict", async () => {
    render(
      <MemoryRouter>
        <ClaimDeliberation runId="run-1" claimId="C01" />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Adversarial reviewer/)).toBeTruthy();
    expect(screen.getAllByText("The observation register contains a conflicting record.").length).toBeGreaterThan(0);
    expect(screen.getByText(/Human review and evidence requests/)).toBeTruthy();
    expect(screen.getAllByText("Reviewed the original record.").length).toBeGreaterThan(0);
  });

  it("shows the evidence lineage and source location metadata", async () => {
    render(
      <MemoryRouter>
        <ClaimDeliberation runId="run-1" claimId="C01" />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Evidence lineage/)).toBeTruthy();
    expect(screen.getByText(/observations\.csv/)).toBeTruthy();
    expect(screen.getByText(/row 3/)).toBeTruthy();
    expect(screen.getAllByText("OBS-1").length).toBeGreaterThan(0);
  });

  it("shows permission-specific request and remediation history without reviewer notes", async () => {
    mockHistory.mockResolvedValue({
      ...historyFixture,
      human_review_access: false,
      evidence_request_access: true,
      remediation_access: true,
      human_reviews: [],
      evidence_requests: [{
        id: "req-manager", finding_id: "F-1",
        request_type: "supply_documentation",
        description: "Supply the original signed field sheet.",
        reviewer: "Project Manager", created_at: "2026-12-26T10:03:00Z",
        status: "open",
      }],
      evidence_request_events: [{
        event_id: "req-event", request_id: "req-manager",
        event: "created", timestamp: "2026-12-26T10:03:00Z",
      }],
      remediation_actions: [{
        finding_id: "F-1", type: "supply_evidence", priority: "high",
        description: "Collect the original field sheet.", status: "proposed",
        tracking: { status: "in_progress", note: "Requested from surveyor." },
      }],
      remediation_events: [{
        event_id: "progress-1", finding_id: "F-1",
        status: "in_progress", note: "Requested from surveyor.",
      }],
    } as any);

    render(
      <MemoryRouter>
        <ClaimDeliberation runId="run-1" claimId="C01" />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Individual ecologist review decisions and rationales are restricted/i)).toBeTruthy();
    expect(screen.getByText("Supply the original signed field sheet.")).toBeTruthy();
    expect(screen.getAllByText("Requested from surveyor.").length).toBeGreaterThan(0);
    expect(screen.queryByText("Reviewed the original record.")).toBeNull();
  });

  it("explains when older runs do not have versioned history", async () => {
    mockHistory.mockResolvedValue({
      ...historyFixture, revisions: [], history_complete: false,
      adversarial_events: [], legacy_challenges: [], human_reviews: [],
      evidence_requests: [], evidence_request_events: [],
      evidence_lineage: [], related_findings: [], remediation_actions: [],
      timeline: [],
    } as any);
    render(
      <MemoryRouter>
        <ClaimDeliberation runId="run-legacy" claimId="C01" />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/predates versioned claim history/i)).toBeTruthy();
  });

  it("shows a recoverable error when history cannot be loaded", async () => {
    mockHistory.mockRejectedValue(new Error("permission denied"));
    render(
      <MemoryRouter>
        <ClaimDeliberation runId="run-1" claimId="C01" />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/could not load deliberation/i)).toBeTruthy();
  });
});
