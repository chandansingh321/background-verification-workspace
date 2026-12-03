"""Orchestration service for OCR, classification, extraction, and validation."""

import uuid

from sqlalchemy.orm import Session

from agent.agents.classification_agent import (
    ClassificationInput,
    DocumentClassificationAgent,
)
from agent.agents.extraction_agent import ExtractionInput, InformationExtractionAgent
from agent.agents.validation_agent import DataValidationAgent, ValidationInput
from agent.core.enums import DocumentProcessingStatus
from agent.core.logging import configure_logging
from agent.database.base import utc_now
from agent.models.candidate import CandidateDocument, ExtractedData
from agent.models.user import User
from agent.services.audit_service import record_audit_log
from agent.services.document_service import read_document_bytes
from agent.services.ocr_service import extract_text_from_document

logger = configure_logging()


def public_extracted_payload(payload: dict) -> dict:
    """Strip internal encrypted helper keys before returning extraction JSON to API callers."""
    return {k: v for k, v in payload.items() if not str(k).startswith("_")}


def process_document_extraction(
    db: Session,
    *,
    document: CandidateDocument,
    actor: User | None = None,
    force: bool = False,
    ip_address: str | None = None,
) -> ExtractedData:
    """Run idempotent OCR + AI classification + extraction + validation for a document."""
    if (
        not force
        and document.processing_status
        in {
            DocumentProcessingStatus.EXTRACTION_COMPLETED.value,
            DocumentProcessingStatus.MANUAL_REVIEW_REQUIRED.value,
        }
    ):
        existing = (
            db.query(ExtractedData)
            .filter(ExtractedData.document_id == document.id)
            .order_by(ExtractedData.extracted_at.desc())
            .first()
        )
        if existing is not None:
            return existing

    document.processing_status = DocumentProcessingStatus.PROCESSING.value
    document.processing_error = None
    db.flush()

    try:
        raw_bytes = read_document_bytes(document)
        ocr_result = extract_text_from_document(raw_bytes, document.mime_type)

        classifier = DocumentClassificationAgent()
        classification = classifier.run(
            ClassificationInput(
                declared_category=document.category,
                declared_document_type=document.document_type,
                ocr_text=ocr_result.text,
            )
        )

        extractor = InformationExtractionAgent()
        extraction = extractor.run(
            ExtractionInput(
                category=classification.detected_category,
                document_type=classification.detected_document_type,
                ocr_text=ocr_result.text,
            )
        )

        validator = DataValidationAgent()
        validation = validator.run(
            ValidationInput(
                category=classification.detected_category,
                document_type=classification.detected_document_type,
                structured_payload=extraction.structured_payload,
                field_confidences=extraction.field_confidences,
                overall_confidence=extraction.overall_confidence,
            )
        )

        needs_review = validation.needs_manual_review or (not classification.matches_declared_type)
        sanitized_payload = dict(validation.sanitized_payload)
        sanitized_payload["_meta"] = {
            "ocr_engine": ocr_result.ocr_engine,
            "page_count": ocr_result.page_count,
            "ocr_warnings": ocr_result.warnings,
            "classification_confidence": classification.confidence,
            "matches_declared_type": classification.matches_declared_type,
            "format_errors": validation.format_errors,
            "missing_required_fields": validation.missing_required_fields,
        }

        extracted = ExtractedData(
            document_id=document.id,
            candidate_id=document.candidate_id,
            detected_document_type=classification.detected_document_type,
            structured_payload=sanitized_payload,
            field_confidences=extraction.field_confidences,
            overall_confidence=extraction.overall_confidence,
            uncertain_fields=validation.uncertain_fields,
            needs_manual_review=needs_review,
            source_reference=f"document:{document.id}:sha256:{document.sha256_checksum[:16]}",
            extraction_model=f"{ocr_result.ocr_engine}+{extraction.extraction_model}",
            extracted_at=utc_now(),
        )
        db.add(extracted)

        document.processing_status = (
            DocumentProcessingStatus.MANUAL_REVIEW_REQUIRED.value
            if needs_review
            else DocumentProcessingStatus.EXTRACTION_COMPLETED.value
        )

        record_audit_log(
            db,
            action="document.extraction_completed",
            resource_type="extracted_data",
            resource_id=str(document.id),
            actor_user_id=actor.id if actor else None,
            candidate_id=document.candidate_id,
            details={
                "detected_document_type": classification.detected_document_type,
                "overall_confidence": extraction.overall_confidence,
                "needs_manual_review": needs_review,
            },
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(extracted)
        db.refresh(document)
        return extracted
    except Exception as exc:
        db.rollback()
        doc_row = db.get(CandidateDocument, document.id)
        if doc_row is not None:
            doc_row.processing_status = DocumentProcessingStatus.MANUAL_REVIEW_REQUIRED.value
            doc_row.processing_error = f"Processing failed: {type(exc).__name__}"
            db.commit()
        logger.exception("Document extraction failed for %s", document.id)
        raise


def get_latest_extraction(db: Session, *, document_id: uuid.UUID) -> ExtractedData | None:
    """Return the latest ExtractedData row for a document, if any."""
    return (
        db.query(ExtractedData)
        .filter(ExtractedData.document_id == document_id)
        .order_by(ExtractedData.extracted_at.desc())
        .first()
    )
