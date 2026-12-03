"""Pydantic schemas for background verification reports."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, Field


class ReportResponse(BaseModel):
    """Sanitized BackgroundReport metadata and structured summary."""

    id: uuid.UUID
    verification_request_id: uuid.UUID
    candidate_id: uuid.UUID
    report_number: str
    admin_decision: str
    report_summary: dict[str, Any] = Field(default_factory=dict)
    generated_at: datetime

    model_config = {"from_attributes": True}
