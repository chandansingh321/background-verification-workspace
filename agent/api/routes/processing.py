"""Document processing and extraction status API routes."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from agent.api.deps import get_client_ip, get_current_user
from agent.core.config import get_settings
from agent.core.enums import DocumentProcessingStatus
from agent.database.session import get_db
from agent.models.user import User
from agent.schemas.processing import ExtractedDataResponse, ProcessingStatusResponse
from agent.services.document_service import get_document_for_actor
from agent.services.extraction_service import (
    get_latest_extraction,
    process_document_extraction,
    public_extracted_payload,
)
from agent.workers.tasks import process_document_task

router = APIRouter(tags=["AI Processing"])


def _serialize_extraction(extracted) -> ExtractedDataResponse | None:
    if extracted is None:
        return None
    return ExtractedDataResponse(
        id=extracted.id,
        document_id=extracted.document_id,
        candidate_id=extracted.candidate_id,
        detected_document_type=extracted.detected_document_type,
        structured_payload=public_extracted_payload(extracted.structured_payload),
        field_confidences=extracted.field_confidences,
        overall_confidence=extracted.overall_confidence,
        uncertain_fields=extracted.uncertain_fields,
        needs_manual_review=extracted.needs_manual_review,
        source_reference=extracted.source_reference,
        extraction_model=extracted.extraction_model,
        extracted_at=extracted.extracted_at,
    )


@router.post("/process-document/{document_id}", response_model=ProcessingStatusResponse)
def process_document(
    document_id: uuid.UUID,
    request: Request,
    force: bool = Query(default=False),
    async_mode: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingStatusResponse:
    """Trigger OCR + structured AI extraction (synchronously or via Celery worker)."""
    document = get_document_for_actor(db, document_id=document_id, actor=current_user)
    settings = get_settings()

    if async_mode and not settings.celery_task_always_eager:
        if (
            not force
            and document.processing_status == DocumentProcessingStatus.EXTRACTION_COMPLETED.value
        ):
            extracted = get_latest_extraction(db, document_id=document.id)
            return ProcessingStatusResponse(
                document_id=document.id,
                processing_status=document.processing_status,
                processing_error=document.processing_error,
                celery_task_id=document.celery_task_id,
                extracted_data=_serialize_extraction(extracted),
            )
        document.processing_status = DocumentProcessingStatus.PROCESSING.value
        task = process_document_task.delay(str(document.id), str(current_user.id), force)
        document.celery_task_id = str(task.id)
        db.commit()
        return ProcessingStatusResponse(
            document_id=document.id,
            processing_status=document.processing_status,
            processing_error=document.processing_error,
            celery_task_id=document.celery_task_id,
            extracted_data=None,
        )

    extracted = process_document_extraction(
        db,
        document=document,
        actor=current_user,
        force=force,
        ip_address=get_client_ip(request),
    )
    return ProcessingStatusResponse(
        document_id=document.id,
        processing_status=document.processing_status,
        processing_error=document.processing_error,
        celery_task_id=document.celery_task_id,
        extracted_data=_serialize_extraction(extracted),
    )


@router.get("/processing-status/{document_id}", response_model=ProcessingStatusResponse)
def get_processing_status(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingStatusResponse:
    """Inspect processing status and latest extraction metadata for a document."""
    document = get_document_for_actor(db, document_id=document_id, actor=current_user)
    extracted = get_latest_extraction(db, document_id=document.id)
    return ProcessingStatusResponse(
        document_id=document.id,
        processing_status=document.processing_status,
        processing_error=document.processing_error,
        celery_task_id=document.celery_task_id,
        extracted_data=_serialize_extraction(extracted),
    )
