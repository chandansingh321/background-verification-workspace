"""Report generation agent structuring extracted vs verified vs pending data safely."""

from typing import Any

from sqlalchemy.orm import Session

from agent.core.enums import VerificationStatus
from agent.core.logging import mask_sensitive_text, sanitize_mapping
from agent.models.candidate import Candidate, CandidateDocument
from agent.models.verification import VerificationRequest
from agent.services.extraction_service import (
    get_latest_extraction,
    public_extracted_payload,
)


class ReportGenerationAgent:
    """Assembles a sanitized, evidence-attributed report summary dictionary."""

    def build_summary(
        self,
        db: Session,
        *,
        verification_request: VerificationRequest,
        candidate: Candidate,
    ) -> dict[str, Any]:
        documents = (
            db.query(CandidateDocument)
            .filter(
                CandidateDocument.candidate_id == candidate.id,
                CandidateDocument.deleted_at.is_(None),
            )
            .order_by(CandidateDocument.uploaded_at.asc())
            .all()
        )

        extracted_sections: list[dict[str, Any]] = []
        for doc in documents:
            ext = get_latest_extraction(db, document_id=doc.id)
            if ext is None:
                extracted_sections.append(
                    {
                        "document_id": str(doc.id),
                        "category": doc.category,
                        "document_type": doc.document_type,
                        "processing_status": doc.processing_status,
                        "fields": {},
                        "needs_manual_review": True,
                        "verification_note": "Extracted/uploaded only; not independently verified.",
                    }
                )
            else:
                cleaned_fields = {
                    k: v
                    for k, v in public_extracted_payload(ext.structured_payload).items()
                    if k != "_meta"
                }
                extracted_sections.append(
                    {
                        "document_id": str(doc.id),
                        "category": doc.category,
                        "document_type": ext.detected_document_type,
                        "processing_status": doc.processing_status,
                        "overall_confidence": ext.overall_confidence,
                        "uncertain_fields": ext.uncertain_fields,
                        "needs_manual_review": ext.needs_manual_review,
                        "source_reference": ext.source_reference,
                        "fields": sanitize_mapping(cleaned_fields),
                        "verification_note": "Extracted from document; requires independent source verification.",
                    }
                )

        independently_verified: list[dict[str, Any]] = []
        pending_verification: list[dict[str, Any]] = []
        manual_review_required: list[dict[str, Any]] = []

        for result in verification_request.results:
            evidence_refs = [
                {
                    "source_name": ev.source_name,
                    "source_type": ev.source_type,
                    "reference_id": ev.reference_id,
                    "is_authoritative": ev.is_authoritative,
                    "collected_at": ev.collected_at.isoformat(),
                }
                for ev in result.evidence_items
            ]
            item = {
                "result_id": str(result.id),
                "document_id": str(result.document_id) if result.document_id else None,
                "category": result.category,
                "check_type": result.check_type,
                "provider_name": result.provider_name or "unconfigured",
                "status": result.status,
                "verified_at": result.verified_at.isoformat() if result.verified_at else None,
                "evidence": evidence_refs,
            }
            if result.status == VerificationStatus.VERIFIED.value and any(
                ev["is_authoritative"] for ev in evidence_refs
            ):
                independently_verified.append(item)
            elif result.status in {
                VerificationStatus.MANUAL_REVIEW_REQUIRED.value,
                VerificationStatus.DISCREPANCY_FOUND.value,
            }:
                manual_review_required.append(item)
            else:
                pending_verification.append(item)

        discrepancy_items = [
            {
                "field_name": d.field_name,
                "submitted_value": mask_sensitive_text(d.submitted_value)
                if d.submitted_value
                else None,
                "extracted_value": mask_sensitive_text(d.extracted_value)
                if d.extracted_value
                else None,
                "verified_value": mask_sensitive_text(d.verified_value)
                if d.verified_value
                else None,
                "evidence_source": d.evidence_source,
                "severity": d.severity,
                "explanation": mask_sensitive_text(d.explanation),
                "is_resolved": d.is_resolved,
            }
            for d in verification_request.discrepancies
        ]

        return {
            "verification_request_id": str(verification_request.id),
            "candidate": {
                "candidate_id": str(candidate.id),
                "full_name": candidate.user.full_name if candidate.user else "Unknown",
                "email": candidate.user.email if candidate.user else None,
                "consent_given": candidate.consent_given,
            },
            "overall_status": verification_request.overall_status,
            "admin_decision": verification_request.admin_decision,
            "review_comments": mask_sensitive_text(verification_request.review_comments)
            if verification_request.review_comments
            else None,
            "reviewed_at": verification_request.reviewed_at.isoformat()
            if verification_request.reviewed_at
            else None,
            "extracted_information": extracted_sections,
            "independently_verified": independently_verified,
            "pending_verification": pending_verification,
            "manual_review_required": manual_review_required,
            "discrepancies": discrepancy_items,
        }
