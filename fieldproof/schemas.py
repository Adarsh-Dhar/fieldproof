"""Structured outputs that agents must return, plus stored-record models."""
from typing import Literal

from pydantic import BaseModel, Field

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
