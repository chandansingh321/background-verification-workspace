"""Initial background verification database schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-02 16:50:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONVariant = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_role", "users", ["role"], unique=False)

    op.create_table(
        "candidates",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("current_address", sa.Text(), nullable=True),
        sa.Column("consent_given", sa.Boolean(), nullable=False),
        sa.Column("consent_purpose", sa.String(length=255), nullable=True),
        sa.Column("consent_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_candidates_user_id", "candidates", ["user_id"], unique=True)

    op.create_table(
        "candidate_documents",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("document_type", sa.String(length=64), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("stored_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_path", sa.String(length=512), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column("processing_status", sa.String(length=48), nullable=False),
        sa.Column("processing_error", sa.Text(), nullable=True),
        sa.Column("is_encrypted", sa.Boolean(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("stored_filename"),
    )
    op.create_index("ix_candidate_documents_candidate_id", "candidate_documents", ["candidate_id"])
    op.create_index("ix_candidate_documents_category", "candidate_documents", ["category"])
    op.create_index("ix_candidate_documents_document_type", "candidate_documents", ["document_type"])
    op.create_index("ix_candidate_documents_sha256_checksum", "candidate_documents", ["sha256_checksum"])
    op.create_index("ix_candidate_documents_processing_status", "candidate_documents", ["processing_status"])
    op.create_index(
        "ix_candidate_documents_candidate_category",
        "candidate_documents",
        ["candidate_id", "category"],
    )

    op.create_table(
        "extracted_data",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("detected_document_type", sa.String(length=64), nullable=False),
        sa.Column("structured_payload", JSONVariant, nullable=False),
        sa.Column("field_confidences", JSONVariant, nullable=False),
        sa.Column("overall_confidence", sa.Float(), nullable=False),
        sa.Column("uncertain_fields", JSONVariant, nullable=False),
        sa.Column("needs_manual_review", sa.Boolean(), nullable=False),
        sa.Column("source_reference", sa.String(length=512), nullable=False),
        sa.Column("extraction_model", sa.String(length=128), nullable=True),
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["candidate_documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_extracted_data_document_id", "extracted_data", ["document_id"])
    op.create_index("ix_extracted_data_candidate_id", "extracted_data", ["candidate_id"])

    op.create_table(
        "verification_requests",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("overall_status", sa.String(length=48), nullable=False),
        sa.Column("admin_decision", sa.String(length=48), nullable=False),
        sa.Column("reviewed_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("review_comments", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_verification_requests_candidate_id", "verification_requests", ["candidate_id"])
    op.create_index("ix_verification_requests_overall_status", "verification_requests", ["overall_status"])
    op.create_index("ix_verification_requests_admin_decision", "verification_requests", ["admin_decision"])

    op.create_table(
        "verification_results",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("verification_request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("check_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=48), nullable=False),
        sa.Column("provider_name", sa.String(length=128), nullable=True),
        sa.Column("discrepancy_details", JSONVariant, nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["candidate_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["verification_request_id"],
            ["verification_requests.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_verification_results_verification_request_id",
        "verification_results",
        ["verification_request_id"],
    )
    op.create_index("ix_verification_results_candidate_id", "verification_results", ["candidate_id"])
    op.create_index("ix_verification_results_document_id", "verification_results", ["document_id"])
    op.create_index("ix_verification_results_category", "verification_results", ["category"])
    op.create_index("ix_verification_results_check_type", "verification_results", ["check_type"])
    op.create_index("ix_verification_results_status", "verification_results", ["status"])
    op.create_index(
        "ix_verification_results_req_cat",
        "verification_results",
        ["verification_request_id", "category"],
    )

    op.create_table(
        "verification_evidence",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("verification_result_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_name", sa.String(length=128), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("reference_id", sa.String(length=255), nullable=True),
        sa.Column("evidence_summary", JSONVariant, nullable=False),
        sa.Column("is_authoritative", sa.Boolean(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["verification_result_id"],
            ["verification_results.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_verification_evidence_verification_result_id",
        "verification_evidence",
        ["verification_result_id"],
    )

    op.create_table(
        "background_reports",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("verification_request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("report_number", sa.String(length=64), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("report_summary", JSONVariant, nullable=False),
        sa.Column("admin_decision", sa.String(length=48), nullable=False),
        sa.Column("generated_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["generated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["verification_request_id"],
            ["verification_requests.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_background_reports_verification_request_id",
        "background_reports",
        ["verification_request_id"],
    )
    op.create_index("ix_background_reports_candidate_id", "background_reports", ["candidate_id"])
    op.create_index(
        "ix_background_reports_report_number",
        "background_reports",
        ["report_number"],
        unique=True,
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("candidate_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("details", JSONVariant, nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_actor_user_id", "audit_logs", ["actor_user_id"])
    op.create_index("ix_audit_logs_candidate_id", "audit_logs", ["candidate_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_resource_type", "audit_logs", ["resource_type"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])
    op.create_index("ix_audit_logs_resource", "audit_logs", ["resource_type", "resource_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_logs_resource", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_resource_type", table_name="audit_logs")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_candidate_id", table_name="audit_logs")
    op.drop_index("ix_audit_logs_actor_user_id", table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index("ix_background_reports_report_number", table_name="background_reports")
    op.drop_index("ix_background_reports_candidate_id", table_name="background_reports")
    op.drop_index("ix_background_reports_verification_request_id", table_name="background_reports")
    op.drop_table("background_reports")

    op.drop_index(
        "ix_verification_evidence_verification_result_id",
        table_name="verification_evidence",
    )
    op.drop_table("verification_evidence")

    op.drop_index("ix_verification_results_req_cat", table_name="verification_results")
    op.drop_index("ix_verification_results_status", table_name="verification_results")
    op.drop_index("ix_verification_results_check_type", table_name="verification_results")
    op.drop_index("ix_verification_results_category", table_name="verification_results")
    op.drop_index("ix_verification_results_document_id", table_name="verification_results")
    op.drop_index("ix_verification_results_candidate_id", table_name="verification_results")
    op.drop_index(
        "ix_verification_results_verification_request_id",
        table_name="verification_results",
    )
    op.drop_table("verification_results")

    op.drop_index("ix_verification_requests_admin_decision", table_name="verification_requests")
    op.drop_index("ix_verification_requests_overall_status", table_name="verification_requests")
    op.drop_index("ix_verification_requests_candidate_id", table_name="verification_requests")
    op.drop_table("verification_requests")

    op.drop_index("ix_extracted_data_candidate_id", table_name="extracted_data")
    op.drop_index("ix_extracted_data_document_id", table_name="extracted_data")
    op.drop_table("extracted_data")

    op.drop_index("ix_candidate_documents_candidate_category", table_name="candidate_documents")
    op.drop_index("ix_candidate_documents_processing_status", table_name="candidate_documents")
    op.drop_index("ix_candidate_documents_sha256_checksum", table_name="candidate_documents")
    op.drop_index("ix_candidate_documents_document_type", table_name="candidate_documents")
    op.drop_index("ix_candidate_documents_category", table_name="candidate_documents")
    op.drop_index("ix_candidate_documents_candidate_id", table_name="candidate_documents")
    op.drop_table("candidate_documents")

    op.drop_index("ix_candidates_user_id", table_name="candidates")
    op.drop_table("candidates")

    op.drop_index("ix_users_role", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
