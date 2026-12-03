"""Add verification_checks, discrepancies, and storage/task tracking fields.

Revision ID: 0002_checks_discrepancies
Revises: 0001_initial_schema
Create Date: 2026-12-03 04:05:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_checks_discrepancies"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONVariant = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column(
        "candidate_documents",
        sa.Column("storage_backend", sa.String(length=32), nullable=False, server_default="local"),
    )
    op.add_column(
        "candidate_documents",
        sa.Column("object_key", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "candidate_documents",
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "candidate_documents",
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_candidate_documents_celery_task_id",
        "candidate_documents",
        ["celery_task_id"],
    )

    op.add_column(
        "verification_requests",
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
    )
    op.create_index(
        "ix_verification_requests_celery_task_id",
        "verification_requests",
        ["celery_task_id"],
    )

    op.create_table(
        "verification_checks",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("verification_request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("verification_result_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("check_type", sa.String(length=64), nullable=False),
        sa.Column("provider_name", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=48), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("request_payload_sanitized", JSONVariant, nullable=False),
        sa.Column("response_payload_sanitized", JSONVariant, nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["candidate_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["verification_request_id"],
            ["verification_requests.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["verification_result_id"],
            ["verification_results.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_verification_checks_verification_request_id",
        "verification_checks",
        ["verification_request_id"],
    )
    op.create_index(
        "ix_verification_checks_verification_result_id",
        "verification_checks",
        ["verification_result_id"],
    )
    op.create_index("ix_verification_checks_candidate_id", "verification_checks", ["candidate_id"])
    op.create_index("ix_verification_checks_document_id", "verification_checks", ["document_id"])
    op.create_index("ix_verification_checks_category", "verification_checks", ["category"])
    op.create_index("ix_verification_checks_check_type", "verification_checks", ["check_type"])
    op.create_index("ix_verification_checks_status", "verification_checks", ["status"])
    op.create_index(
        "ix_verification_checks_req_type",
        "verification_checks",
        ["verification_request_id", "check_type"],
    )

    op.create_table(
        "discrepancies",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("verification_request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("verification_result_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("field_name", sa.String(length=128), nullable=False),
        sa.Column("submitted_value", sa.Text(), nullable=True),
        sa.Column("extracted_value", sa.Text(), nullable=True),
        sa.Column("verified_value", sa.Text(), nullable=True),
        sa.Column("evidence_source", sa.String(length=128), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("is_resolved", sa.Boolean(), nullable=False),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["candidate_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["verification_request_id"],
            ["verification_requests.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["verification_result_id"],
            ["verification_results.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_discrepancies_verification_request_id",
        "discrepancies",
        ["verification_request_id"],
    )
    op.create_index(
        "ix_discrepancies_verification_result_id",
        "discrepancies",
        ["verification_result_id"],
    )
    op.create_index("ix_discrepancies_candidate_id", "discrepancies", ["candidate_id"])
    op.create_index("ix_discrepancies_document_id", "discrepancies", ["document_id"])
    op.create_index("ix_discrepancies_field_name", "discrepancies", ["field_name"])
    op.create_index("ix_discrepancies_severity", "discrepancies", ["severity"])
    op.create_index(
        "ix_discrepancies_req_severity",
        "discrepancies",
        ["verification_request_id", "severity"],
    )


def downgrade() -> None:
    op.drop_index("ix_discrepancies_req_severity", table_name="discrepancies")
    op.drop_index("ix_discrepancies_severity", table_name="discrepancies")
    op.drop_index("ix_discrepancies_field_name", table_name="discrepancies")
    op.drop_index("ix_discrepancies_document_id", table_name="discrepancies")
    op.drop_index("ix_discrepancies_candidate_id", table_name="discrepancies")
    op.drop_index("ix_discrepancies_verification_result_id", table_name="discrepancies")
    op.drop_index("ix_discrepancies_verification_request_id", table_name="discrepancies")
    op.drop_table("discrepancies")

    op.drop_index("ix_verification_checks_req_type", table_name="verification_checks")
    op.drop_index("ix_verification_checks_status", table_name="verification_checks")
    op.drop_index("ix_verification_checks_check_type", table_name="verification_checks")
    op.drop_index("ix_verification_checks_category", table_name="verification_checks")
    op.drop_index("ix_verification_checks_document_id", table_name="verification_checks")
    op.drop_index("ix_verification_checks_candidate_id", table_name="verification_checks")
    op.drop_index(
        "ix_verification_checks_verification_result_id",
        table_name="verification_checks",
    )
    op.drop_index(
        "ix_verification_checks_verification_request_id",
        table_name="verification_checks",
    )
    op.drop_table("verification_checks")

    op.drop_index(
        "ix_verification_requests_celery_task_id",
        table_name="verification_requests",
    )
    op.drop_column("verification_requests", "celery_task_id")

    op.drop_index(
        "ix_candidate_documents_celery_task_id",
        table_name="candidate_documents",
    )
    op.drop_column("candidate_documents", "retention_until")
    op.drop_column("candidate_documents", "celery_task_id")
    op.drop_column("candidate_documents", "object_key")
    op.drop_column("candidate_documents", "storage_backend")
