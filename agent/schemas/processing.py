"""Pydantic schemas for document OCR & AI extraction endpoints."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, Field


class ExtractedDataResponse(BaseModel):
    """Sanitized extraction output (masked PII, no internal encrypted keys)."""

    id: uuid.UUID
    document_id: uuid.UUID
    candidate_id: uuid.UUID
    detected_document_type: str
    structured_payload: dict[str, Any] = Field(default_factory=dict)
    field_confidences: dict[str, float] = Field(default_factory=dict)
    overall_confidence: float
    uncertain_fields: list[str] = Field(default_factory=list)
    needs_manual_review: bool
    source_reference: str
    extraction_model: str | None = None
    extracted_at: datetime


class ProcessingStatusResponse(BaseModel):
    """Combined document processing status and latest extraction snapshot."""

    document_id: uuid.UUID
    processing_status: str
    processing_error: str | None = None
    celery_task_id: str | None = None
    extracted_data: ExtractedDataResponse | None = None
