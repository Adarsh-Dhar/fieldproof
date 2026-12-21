"""Structured outputs that agents must return."""
from typing import Literal

from pydantic import BaseModel, Field

Verdict = Literal["supported", "partly_supported", "not_supported", "contradicted", "cannot_assess"]


class Claim(BaseModel):
    quote: str = Field(description="Exact wording copied from the report")
    page: int
    type: Literal["absence", "presence", "impact", "mitigation", "method"]
    species_group: str = ""


class Extraction(BaseModel):
    claims: list[Claim]


class Explanation(BaseModel):
    summary: str
    affected_claim_ids: list[str] = []


class ClaimVerdict(BaseModel):
    claim_id: str
    verdict: Verdict
    reasoning: str
    evidence_for: list[str] = []
    evidence_against: list[str] = []
    missing: list[str] = []
    safer_wording: str = ""


class Review(BaseModel):
    accept: bool
    question: str = ""
    evidence_ids: list[str] = []


class Action(BaseModel):
    finding_id: str
    type: Literal["supply_record", "correct_wording", "repeat_survey", "add_survey", "expert_review"]
    priority: Literal["critical", "high", "medium", "low"]
    description: str
    depends_on: list[str] = []
    earliest_date: str = ""
    closing_test: str


class Plan(BaseModel):
    actions: list[Action]
