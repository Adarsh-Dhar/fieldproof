"""Pydantic schemas for the biodiversity reference-data API."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class RecordQuery(BaseModel):
    scientific_name: str = ""
    taxon_group: str = ""
    source_id: str = ""
    source_provider: str = ""
    record_kind: str = ""
    verification_status: str = ""
    spatial_resolution_m: Optional[float] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    radius_km: float = Field(default=5.0, ge=0, le=500)
    date_from: str = ""
    date_to: str = ""
    occurrence_status: str = ""
    include_preview: bool = True
    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class RecordOut(BaseModel):
    record_id: str
    source_id: str
    source_record_id: Optional[str] = None
    source_provider: Optional[str] = None
    dataset_title: Optional[str] = None
    record_kind: Optional[str] = None
    taxon_group: Optional[str] = None
    scientific_name: Optional[str] = None
    common_name: Optional[str] = None
    event_date: Optional[str] = None
    event_date_start: Optional[str] = None
    event_date_end: Optional[str] = None
    occurrence_status: Optional[str] = None
    basis_of_record: Optional[str] = None
    verification_status: Optional[str] = None
    quantity: Optional[float] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    coordinate_uncertainty_m: Optional[float] = None
    spatial_resolution_m: Optional[float] = None
    grid_reference: Optional[str] = None
    record_confidentiality: Optional[str] = None
    access_permission_ref: Optional[str] = None
    commercial_use_allowed: Optional[str] = None
    dataset_commercial_use_allowed: Optional[str] = None
    commercial_use_provenance: Optional[str] = None
    licence: Optional[str] = None
    licence_url: Optional[str] = None
    attribution: Optional[str] = None
    dataset_url: Optional[str] = None
    record_url: Optional[str] = None
    distance_km: Optional[float] = None
    licence_class: str = "review_required"
    is_preview_record: bool = False
    not_project_survey_evidence: bool = True


class DatasetOut(BaseModel):
    source_id: str
    title: str
    provider: str
    organism_groups: list[str] = Field(default_factory=list)
    data_kind: Optional[str] = None
    period: Optional[str] = None
    format: Optional[str] = None
    access_mode: Optional[str] = None
    licence: Optional[str] = None
    licence_url: Optional[str] = None
    attribution: Optional[str] = None
    landing_url: Optional[str] = None
    download_url: Optional[str] = None
    caveats: list[str] = Field(default_factory=list)
    record_count: int = 0
    preview_records: int = 0
    access_status: Optional[str] = None
    access_permission_ref: Optional[str] = None
    requires_permission: bool = False
    commercial_use_allowed: Optional[bool] = None
    sensitive_location_policy: Optional[str] = None


class LinkIn(BaseModel):
    record_id: str
    project: str = ""
    run_id: str = ""
    note: str = ""
    query_context: dict = Field(default_factory=dict)


class LinkOut(BaseModel):
    link_id: str
    record_id: str
    project: Optional[str] = None
    run_id: Optional[str] = None
    note: Optional[str] = None
    query_context: dict = Field(default_factory=dict)
    created_by: Optional[str] = None
    created_at: str


class PermissionDecisionIn(BaseModel):
    source_id: str = Field(
        min_length=1,
        max_length=200,
    )

    record_id: str = Field(
        min_length=1,
        max_length=300,
    )

    decision: Literal["grant", "deny"]

    scope: Literal["commercial_use"] = "commercial_use"

    licence: Optional[str] = Field(
        default=None,
        max_length=500,
    )

    reference: Optional[str] = Field(
        default=None,
        max_length=1000,
    )

    evidence: Optional[str] = Field(
        default=None,
        max_length=2000,
    )

    expires_at: Optional[str] = None

    @model_validator(mode="after")
    def validate_permission_grant(self):
        if self.decision == "grant":
            if not self.record_id:
                raise ValueError(
                    "A grant must identify a record ID "
                    "or explicitly use '*' for a source-wide grant."
                )

            if self.licence is None or not self.licence.strip():
                raise ValueError(
                    "A grant requires a licence."
                )

            if self.reference is None or not self.reference.strip():
                raise ValueError(
                    "A grant requires a provider permission reference."
                )

            if self.evidence is None or not self.evidence.strip():
                raise ValueError(
                    "A grant requires supporting evidence."
                )

        return self


class NbnSearchIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=5.0, ge=0.1, le=50)
    scientific_name: str = ""
    event_date_from: str = ""
    event_date_to: str = ""
    limit: int = Field(default=50, ge=1, le=200)


class StatusOut(BaseModel):
    available: bool
    provider: Optional[str] = None
    remote: bool = False
    db_path: str
    data_dir: str
    datasets: int = 0
    records: int = 0
    preview_records: int = 0
    packaged_fallback: bool = False
    seeded: bool = False
    message: str = ""
