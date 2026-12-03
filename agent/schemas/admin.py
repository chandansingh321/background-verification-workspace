"""Pydantic schemas for admin dashboard, candidate inspection, and human review."""

from datetime import datetime
import uuid

from pydantic import BaseModel, Field

from agent.core.enums import AdminDecisionStatus


class AdminDashboardResponse(BaseModel):
    """Aggregate statistics for the administrator overview dashboard."""

    total_candidates: int
    total_documents: int
    total_verification_requests: int
    pending_verifications: int
    discrepancy_cases: int
    manual_review_cases: int
    approved_cases: int
    rejected_cases: int


class AdminCandidateSummary(BaseModel):
    """Candidate overview row for admin management table."""

    candidate_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    phone: str | None = None
    consent_given: bool
    document_count: int
    latest_verification_id: uuid.UUID | None = None
    latest_verification_status: str | None = None
    latest_admin_decision: str | None = None
    created_at: datetime


class AdminReviewRequest(BaseModel):
    """Human-in-the-loop administrative decision payload."""

    decision: AdminDecisionStatus
    review_comments: str = Field(min_length=3, max_length=2000)
    resolve_discrepancies: bool = False
    generate_report: bool = True
