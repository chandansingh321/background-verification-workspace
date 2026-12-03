"""Idempotent Celery background tasks for OCR, extraction, verification, and reporting."""

import uuid

from agent.core.enums import DocumentProcessingStatus
from agent.core.logging import configure_logging
from agent.database.session import SessionLocal
from agent.models.candidate import Candidate, CandidateDocument
from agent.models.user import User
from agent.models.verification import VerificationRequest, VerificationResult
from agent.services.extraction_service import process_document_extraction
from agent.services.verification_service import execute_verification_request
from agent.workers.celery_app import celery_app

logger = configure_logging()


@celery_app.task(
    name="bgv.process_document",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def process_document_task(
    self,
    document_id: str,
    actor_user_id: str | None = None,
    force: bool = False,
) -> dict[str, str]:
    """Run OCR and AI extraction asynchronously with idempotency protection."""
    db = SessionLocal()
    try:
        doc_uuid = uuid.UUID(document_id)
        document = db.get(CandidateDocument, doc_uuid)
        if document is None or document.deleted_at is not None:
            return {"document_id": document_id, "status": "not_found"}

        if (
            not force
            and document.processing_status == DocumentProcessingStatus.EXTRACTION_COMPLETED.value
        ):
            return {"document_id": document_id, "status": document.processing_status}

        document.celery_task_id = str(self.request.id) if self.request.id else None
        actor = db.get(User, uuid.UUID(actor_user_id)) if actor_user_id else None
        extracted = process_document_extraction(db, document=document, actor=actor, force=force)
        return {
            "document_id": document_id,
            "status": document.processing_status,
            "extracted_id": str(extracted.id),
        }
    finally:
        db.close()


@celery_app.task(
    name="bgv.run_verification",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def run_verification_task(
    self,
    verification_request_id: str,
    actor_user_id: str | None = None,
) -> dict[str, str]:
    """Run verification provider checks and discrepancy detection asynchronously."""
    db = SessionLocal()
    try:
        vreq_uuid = uuid.UUID(verification_request_id)
        vreq = db.get(VerificationRequest, vreq_uuid)
        if vreq is None:
            return {"verification_request_id": verification_request_id, "status": "not_found"}

        # Idempotency: do not re-run if verification results already exist
        existing_results = (
            db.query(VerificationResult)
            .filter(VerificationResult.verification_request_id == vreq.id)
            .count()
        )
        if existing_results > 0:
            return {
                "verification_request_id": verification_request_id,
                "status": vreq.overall_status,
            }

        candidate = db.get(Candidate, vreq.candidate_id)
        if candidate is None:
            return {"verification_request_id": verification_request_id, "status": "candidate_missing"}

        documents = (
            db.query(CandidateDocument)
            .filter(
                CandidateDocument.candidate_id == candidate.id,
                CandidateDocument.deleted_at.is_(None),
            )
            .order_by(CandidateDocument.uploaded_at.asc())
            .all()
        )
        vreq.celery_task_id = str(self.request.id) if self.request.id else None
        actor = db.get(User, uuid.UUID(actor_user_id)) if actor_user_id else None
        execute_verification_request(
            db,
            verification_request=vreq,
            candidate=candidate,
            documents=documents,
            actor=actor,
        )
        return {
            "verification_request_id": verification_request_id,
            "status": vreq.overall_status,
        }
    finally:
        db.close()


@celery_app.task(
    name="bgv.generate_report",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def generate_report_task(
    self,
    verification_request_id: str,
    actor_user_id: str | None = None,
) -> dict[str, str]:
    """Generate a ReportLab PDF background report asynchronously."""
    from agent.services.report_service import generate_background_report

    db = SessionLocal()
    try:
        vreq = db.get(VerificationRequest, uuid.UUID(verification_request_id))
        if vreq is None:
            return {"verification_request_id": verification_request_id, "status": "not_found"}
        actor = db.get(User, uuid.UUID(actor_user_id)) if actor_user_id else None
        report = generate_background_report(db, verification_request=vreq, actor=actor)
        return {"report_id": str(report.id), "report_number": report.report_number}
    finally:
        db.close()
