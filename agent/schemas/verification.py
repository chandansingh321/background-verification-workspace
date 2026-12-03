"""Verification request, result, check, evidence, and discrepancy Pydantic schemas."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, Field


class VerificationStartRequest(BaseModel):
    """Payload to initiate background verification for a candidate."""

    candidate_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = None
    async_mode: bool = False


class VerificationEvidenceResponse(BaseModel):
    """Evidence item backing a verification result."""

    id: uuid.UUID
    source_name: str
    source_type: str
    reference_id: str | None = None
    evidence_summary: dict[str, Any] = Field(default_factory=dict)
    is_authoritative: bool
    collected_at: datetime

    model_config = {"from_attributes": True}


class VerificationCheckResponse(BaseModel):
    """Individual provider check execution status."""

    id: uuid.UUID
    document_id: uuid.UUID | None = None
    category: str
    check_type: str
    provider_name: str | None = None
    status: str
    attempt_count: int
    error_message: str | None = None
    checked_at: datetime | None = None

    model_config = {"from_attributes": True}


class DiscrepancyResponse(BaseModel):
    """Detected cross-source discrepancy."""

    id: uuid.UUID
    document_id: uuid.UUID | None = None
    field_name: str
    submitted_value: str | None = None
    extracted_value: str | None = None
    verified_value: str | None = None
    evidence_source: str
    severity: str
    explanation: str
    is_resolved: bool
    resolution_note: str | None = None

    model_config = {"from_attributes": True}


class VerificationResultResponse(BaseModel):
    """Per-document/category verification result."""

    id: uuid.UUID
    document_id: uuid.UUID | None = None
    category: str
    check_type: str
    status: str
    provider_name: str | None = None
    discrepancy_details: dict[str, Any] = Field(default_factory=dict)
    confidence_score: float | None = None
    verified_at: datetime | None = None
    evidence_items: list[VerificationEvidenceResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class VerificationRequestResponse(BaseModel):
    """Full background verification run status and child records."""

    id: uuid.UUID
    candidate_id: uuid.UUID
    overall_status: str
    admin_decision: str
    review_comments: str | None = None
    reviewed_at: datetime | None = None
    started_at: datetime
    completed_at: datetime | None = None
    celery_task_id: str | None = None
    results: list[VerificationResultResponse] = Field(default_factory=list)
    checks: list[VerificationCheckResponse] = Field(default_factory=list)
    discrepancies: list[DiscrepancyResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}
