"""Structured outputs that agents must return, plus stored-record models."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# Deterministic check / stage statuses. Distinct from claim verdicts.
CheckStatus = Literal["passed", "failed", "not_recorded", "unknown",
                      "not_applicable", "review_required", "not_run"]

Verdict = Literal["supported", "partly_supported", "not_supported", "contradicted", "cannot_assess"]

ClaimType = Literal["absence", "presence", "impact", "mitigation", "method",
                    "species_absence", "other"]

ReviewStatus = Literal["accepted", "challenged", "disputed"]

ActionType = Literal["supply_evidence", "correct_wording", "provide_justification",
                     "arrange_documentation", "additional_survey", "expert_review"]


class Claim(BaseModel):
    claim_id: str = ""
    quote: str = Field(description="Exact wording copied from the report")
    page: int = 0  # PDF page index; 0/absent for non-PDF documents
    source_locator: str = Field(
        default="",
        description="Original document locator, e.g. 'page 3', 'paragraph 4', "
                    "'table 2 row 1' or 'section 2' — not a PDF page for "
                    "DOCX/Markdown sources")
    type: ClaimType
    species_group: str = ""
    source_file_id: str = ""
    start_offset: int = -1
    end_offset: int = -1


class Extraction(BaseModel):
    claims: list[Claim] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    deviations: list[str] = Field(default_factory=list)


class Explanation(BaseModel):
    summary: str
    affected_claim_ids: list[str] = Field(default_factory=list)


class ClaimVerdict(BaseModel):
    claim_id: str
    verdict: Verdict
    reasoning: str
    evidence_for: list[str] = Field(default_factory=list)
    evidence_against: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    safer_wording: str = ""


class Review(BaseModel):
    accept: bool
    question: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    challenge_reason: Literal["", "contradictory_evidence", "unsupported_claim",
                              "overly_harsh", "missing_evidence", "other"] = ""


class Challenge(BaseModel):
    claim_id: str
    round: int
    question: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    challenge_reason: str = ""


class Action(BaseModel):
    finding_id: str
    type: ActionType
    priority: Literal["critical", "high", "medium", "low"]
    description: str
    depends_on: list[str] = Field(default_factory=list)
    earliest_date: str = ""
    closing_test: str


class Plan(BaseModel):
    actions: list[Action] = Field(default_factory=list)


# ---- Stored record shapes (documentation of what ingest/checks write) ----

class EvidenceReference(BaseModel):
    evidence_id: str
    source_file: str = ""
    source_record_id: str = ""
    locator: str = ""
    excerpt: str = ""


class Finding(BaseModel):
    id: str
    node: str
    rule: str
    subject: str
    severity: Literal["critical", "high", "medium", "low"]
    status: CheckStatus = "failed"
    message: str
    evidence: list[str] = Field(default_factory=list)


class SurveyEvent(BaseModel):
    id: str
    survey_date: str
    timezone: str = "Europe/London"
    arrival_time: str = ""
    stationary_observation_start: str = ""
    stationary_observation_end: str = ""
    walk_start: str = ""
    walk_end: str = ""
    method: str = ""
    equipment: str = ""
    surveyor: str = ""
    competence_notes: str = ""
    weather_start_temp_c: str = ""
    weather_start_wind_ms: str = ""
    weather_start_rain_mm: str = ""
    weather_end_temp_c: str = ""
    weather_end_wind_ms: str = ""
    weather_end_rain_mm: str = ""
    weather_start_temp_desc: str = ""
    weather_start_wind_beaufort: str = ""
    weather_start_wind_desc: str = ""
    weather_start_rain_desc: str = ""
    weather_end_temp_desc: str = ""
    weather_end_wind_beaufort: str = ""
    weather_end_wind_desc: str = ""
    weather_end_rain_desc: str = ""
    weather_notes: str = ""
    route_notes: str = ""
    acoustic_notes: str = ""
    deviation_notes: str = ""


class Observation(BaseModel):
    id: str
    source_id: str = ""
    survey_id: str = ""
    species: str = ""
    datetime: str = ""
    lat: str = ""
    lon: str = ""
    uncertainty_m: str = ""
    photo: str = ""
    source_file: str = ""
    source_row: int = 0
    file_sha256: str = ""


class Approval(BaseModel):
    decision: Literal["approve", "reject"]
    reviewer: str
    timestamp: str = ""
    comment: str = ""
    evidence_review_acknowledged: bool = False


# ---- Human review workbench (ecologist finding review) --------------------
# These are HUMAN decisions recorded alongside — never inside — the AI
# adversarial review records (kind 'review'). Reviewer roles are
# self-declared; nothing here verifies professional qualifications.

ReviewDecision = Literal["confirm", "dispute", "not_applicable", "resolve"]

EvidenceRequestType = Literal["supply_documentation", "correct_record",
                              "provide_clarification", "additional_survey",
                              "other"]


class FindingReviewIn(BaseModel):
    """A human reviewer's decision on one finding."""
    finding_id: str = Field(min_length=1, max_length=200)
    decision: ReviewDecision
    reviewer: str = Field(min_length=1, max_length=200)
    declared_role: str = Field(default="", max_length=200)
    rationale: str = Field(default="", max_length=4000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    acknowledge: bool = False

    @field_validator("finding_id", "reviewer", "declared_role", "rationale")
    @classmethod
    def _strip_text(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("reviewer")
    @classmethod
    def _reviewer_required(cls, v):
        if not v:
            raise ValueError("reviewer identity is required")
        return v

    @field_validator("evidence_ids")
    @classmethod
    def _evidence_ids(cls, v):
        return [e.strip() for e in v if isinstance(e, str) and e.strip()]


class EvidenceRequestIn(BaseModel):
    """A request for additional evidence related to a finding."""
    finding_id: str = Field(min_length=1, max_length=200)
    request_type: EvidenceRequestType
    description: str = Field(min_length=1, max_length=4000)
    requested_from: str = Field(default="", max_length=200)
    due_date: str = Field(default="", max_length=40)
    reviewer: str = Field(min_length=1, max_length=200)

    @field_validator("finding_id", "description", "requested_from",
                     "due_date", "reviewer")
    @classmethod
    def _strip_text(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("reviewer", "description")
    @classmethod
    def _nonempty(cls, v):
        if not v:
            raise ValueError("value must not be blank")
        return v

    @field_validator("due_date")
    @classmethod
    def _due_date(cls, v):
        if v:
            try:
                date.fromisoformat(v)
            except ValueError:
                raise ValueError("due_date must be an ISO date (YYYY-MM-DD)")
        return v


class ActionStatusIn(BaseModel):
    """A human reviewer's record of remediation progress on an action.

    This is append-only tracking — it never marks the AI-proposed action
    itself complete. Only a re-audit comparison can resolve a finding.
    """
    status: Literal["in_progress", "awaiting_reaudit"]
    reviewer: str = Field(min_length=1, max_length=200)
    note: str = Field(min_length=10, max_length=4000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    acknowledge: bool = False

    @field_validator("reviewer", "note")
    @classmethod
    def _strip_action_text(cls, value):
        return value.strip()

    @field_validator("reviewer", "note")
    @classmethod
    def _action_text_required(cls, value):
        if not value:
            raise ValueError("value must not be blank")
        return value

    @field_validator("evidence_ids")
    @classmethod
    def _clean_action_evidence(cls, value):
        return [
            item.strip()
            for item in value
            if isinstance(item, str) and item.strip()
        ]


class EvidenceRequestFulfilIn(BaseModel):
    """Fulfil an open evidence request with evidence from a later run."""
    submission_run_id: str = Field(min_length=1, max_length=200)
    evidence_ids: list[str] = Field(min_length=1, max_length=50)
    reviewer: str = Field(min_length=1, max_length=200)
    note: str = Field(min_length=1, max_length=4000)

    @field_validator("submission_run_id", "reviewer", "note")
    @classmethod
    def _strip_text(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("reviewer", "note", "submission_run_id")
    @classmethod
    def _nonempty(cls, v):
        if not v:
            raise ValueError("value must not be blank")
        return v

    @field_validator("evidence_ids")
    @classmethod
    def _evidence_ids(cls, v):
        ids = [e.strip() for e in v if isinstance(e, str) and e.strip()]
        if not ids:
            raise ValueError("at least one evidence id is required")
        return ids
