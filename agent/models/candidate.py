"""Candidate, document, and extracted-data ORM models."""

from datetime import date, datetime
import uuid

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from agent.core.enums import DocumentProcessingStatus
from agent.database.base import (
    Base,
    JSONVariant,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    utc_now,
)


class Candidate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Candidate profile, consent tracking, and retention metadata."""

    __tablename__ = "candidates"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    current_address: Mapped[str | None] = mapped_column(Text, nullable=True)

    consent_given: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_purpose: Mapped[str | None] = mapped_column(String(255), nullable=True)
    consent_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    retention_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user = relationship("User", back_populates="candidate_profile")
    documents = relationship(
        "CandidateDocument",
        back_populates="candidate",
        cascade="all, delete-orphan",
    )
    verification_requests = relationship(
        "VerificationRequest",
        back_populates="candidate",
        cascade="all, delete-orphan",
    )
    background_reports = relationship(
        "BackgroundReport",
        back_populates="candidate",
        cascade="all, delete-orphan",
    )


class CandidateDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Uploaded candidate document metadata and processing lifecycle."""

    __tablename__ = "candidate_documents"
    __table_args__ = (
        Index("ix_candidate_documents_candidate_category", "candidate_id", "category"),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidates.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    document_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(32), default="local", nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    object_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    processing_status: Mapped[str] = mapped_column(
        String(48),
        default=DocumentProcessingStatus.DOCUMENT_UPLOADED.value,
        index=True,
        nullable=False,
    )
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    is_encrypted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    retention_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    candidate = relationship("Candidate", back_populates="documents")
    extractions = relationship(
        "ExtractedData",
        back_populates="document",
        cascade="all, delete-orphan",
    )


class ExtractedData(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured OCR/AI extraction output with confidence and review flags."""

    __tablename__ = "extracted_data"

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidates.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    detected_document_type: Mapped[str] = mapped_column(String(64), nullable=False)
    structured_payload: Mapped[dict] = mapped_column(JSONVariant, nullable=False)
    field_confidences: Mapped[dict] = mapped_column(JSONVariant, default=dict, nullable=False)
    overall_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    uncertain_fields: Mapped[list] = mapped_column(JSONVariant, default=list, nullable=False)
    needs_manual_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_reference: Mapped[str] = mapped_column(String(512), nullable=False)
    extraction_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    document = relationship("CandidateDocument", back_populates="extractions")
