"""Verification request, results, and evidence ORM models."""

from datetime import datetime
import uuid

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from agent.core.enums import AdminDecisionStatus, DiscrepancySeverity, VerificationStatus
from agent.database.base import (
    Base,
    JSONVariant,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    utc_now,
)


class VerificationRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Top-level background verification run for a candidate."""

    __tablename__ = "verification_requests"

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidates.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    overall_status: Mapped[str] = mapped_column(
        String(48),
        default=VerificationStatus.PENDING_VERIFICATION.value,
        index=True,
        nullable=False,
    )
    admin_decision: Mapped[str] = mapped_column(
        String(48),
        default=AdminDecisionStatus.MANUAL_REVIEW_REQUIRED.value,
        index=True,
        nullable=False,
    )
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)

    candidate = relationship("Candidate", back_populates="verification_requests")
    requested_by = relationship("User", foreign_keys=[requested_by_user_id])
    reviewed_by = relationship("User", foreign_keys=[reviewed_by_user_id])
    results = relationship(
        "VerificationResult",
        back_populates="verification_request",
        cascade="all, delete-orphan",
    )
    checks = relationship(
        "VerificationCheck",
        back_populates="verification_request",
        cascade="all, delete-orphan",
    )
    discrepancies = relationship(
        "Discrepancy",
        back_populates="verification_request",
        cascade="all, delete-orphan",
    )
    reports = relationship(
        "BackgroundReport",
        back_populates="verification_request",
        cascade="all, delete-orphan",
    )


class VerificationResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-category/per-document verification check result."""

    __tablename__ = "verification_results"
    __table_args__ = (
        Index("ix_verification_results_req_cat", "verification_request_id", "category"),
    )

    verification_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("verification_requests.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidates.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_documents.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    check_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(48),
        default=VerificationStatus.PENDING_VERIFICATION.value,
        index=True,
        nullable=False,
    )
    provider_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    discrepancy_details: Mapped[dict] = mapped_column(JSONVariant, default=dict, nullable=False)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    verification_request = relationship("VerificationRequest", back_populates="results")
    evidence_items = relationship(
        "VerificationEvidence",
        back_populates="verification_result",
        cascade="all, delete-orphan",
    )


class VerificationEvidence(UUIDPrimaryKeyMixin, Base):
    """Immutable evidence record backing a verification check."""

    __tablename__ = "verification_evidence"

    verification_result_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("verification_results.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    evidence_summary: Mapped[dict] = mapped_column(JSONVariant, default=dict, nullable=False)
    is_authoritative: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    verification_result = relationship("VerificationResult", back_populates="evidence_items")


class VerificationCheck(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Individual external/provider verification check execution record."""

    __tablename__ = "verification_checks"
    __table_args__ = (
        Index("ix_verification_checks_req_type", "verification_request_id", "check_type"),
    )

    verification_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("verification_requests.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    verification_result_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("verification_results.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidates.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_documents.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    check_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    provider_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(
        String(48),
        default=VerificationStatus.PENDING_VERIFICATION.value,
        index=True,
        nullable=False,
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    request_payload_sanitized: Mapped[dict] = mapped_column(
        JSONVariant, default=dict, nullable=False
    )
    response_payload_sanitized: Mapped[dict] = mapped_column(
        JSONVariant, default=dict, nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    verification_request = relationship("VerificationRequest", back_populates="checks")


class Discrepancy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured mismatch detected across profile, extraction, and provider checks."""

    __tablename__ = "discrepancies"
    __table_args__ = (
        Index("ix_discrepancies_req_severity", "verification_request_id", "severity"),
    )

    verification_request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("verification_requests.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    verification_result_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("verification_results.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidates.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_documents.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    field_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    submitted_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_source: Mapped[str] = mapped_column(String(128), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(32),
        default=DiscrepancySeverity.MEDIUM.value,
        index=True,
        nullable=False,
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    verification_request = relationship("VerificationRequest", back_populates="discrepancies")
