"""Verification orchestration service executing provider checks and discrepancy detection."""

import uuid

from sqlalchemy.orm import Session

from agent.agents.discrepancy_agent import DiscrepancyDetectionAgent, DiscrepancyInput
from agent.core.enums import AdminDecisionStatus, UserRole, VerificationStatus
from agent.core.exceptions import AuthorizationError, NotFoundError, ValidationError
from agent.core.logging import configure_logging, sanitize_mapping
from agent.database.base import utc_now
from agent.integrations.base import ProviderVerificationRequest
from agent.integrations.registry import get_provider_for_document
from agent.models.candidate import Candidate, CandidateDocument
from agent.models.user import User
from agent.models.verification import (
    Discrepancy,
    VerificationCheck,
    VerificationEvidence,
    VerificationRequest,
    VerificationResult,
)
from agent.services.audit_service import record_audit_log
from agent.services.extraction_service import (
    get_latest_extraction,
    process_document_extraction,
    public_extracted_payload,
)

logger = configure_logging()


def _aggregate_overall_status(statuses: list[str]) -> str:
    if not statuses:
        return VerificationStatus.PENDING_VERIFICATION.value
    if VerificationStatus.DISCREPANCY_FOUND.value in statuses:
        return VerificationStatus.DISCREPANCY_FOUND.value
    if VerificationStatus.MANUAL_REVIEW_REQUIRED.value in statuses:
        return VerificationStatus.MANUAL_REVIEW_REQUIRED.value
    if VerificationStatus.UNABLE_TO_VERIFY.value in statuses:
        return VerificationStatus.UNABLE_TO_VERIFY.value
    if VerificationStatus.PENDING_VERIFICATION.value in statuses:
        return VerificationStatus.PENDING_VERIFICATION.value
    if all(s == VerificationStatus.VERIFIED.value for s in statuses):
        return VerificationStatus.VERIFIED.value
    return VerificationStatus.PENDING_VERIFICATION.value


def execute_verification_request(
    db: Session,
    *,
    verification_request: VerificationRequest,
    candidate: Candidate,
    documents: list[CandidateDocument],
    actor: User | None = None,
    ip_address: str | None = None,
) -> VerificationRequest:
    """Execute extraction (if missing), provider verification, and discrepancy comparison."""
    candidate_profile = {
        "full_name": candidate.user.full_name if candidate.user else None,
        "date_of_birth": candidate.date_of_birth.isoformat()
        if candidate.date_of_birth
        else None,
        "current_address": candidate.current_address,
    }

    discrepancy_agent = DiscrepancyDetectionAgent()
    result_statuses: list[str] = []

    for document in documents:
        extracted = get_latest_extraction(db, document_id=document.id)
        if extracted is None:
            extracted = process_document_extraction(
                db, document=document, actor=actor, ip_address=ip_address
            )

        extracted_fields = dict(extracted.structured_payload or {})
        provider = get_provider_for_document(document.category, document.document_type)

        req_payload = ProviderVerificationRequest(
            verification_request_id=verification_request.id,
            candidate_id=candidate.id,
            document_id=document.id,
            category=document.category,
            check_type=provider.check_type,
            consent_given=candidate.consent_given,
            candidate_profile=candidate_profile,
            extracted_fields=extracted_fields,
        )
        provider_resp = provider.verify(req_payload)

        detected_discrepancies = discrepancy_agent.run(
            DiscrepancyInput(
                document_type=document.document_type,
                category=document.category,
                candidate_profile=candidate_profile,
                extracted_fields=public_extracted_payload(extracted_fields),
                verified_fields=provider_resp.verified_fields,
                provider_name=provider_resp.provider_name,
                is_authoritative=provider_resp.is_authoritative,
            )
        )

        # Determine final per-document verification status without ever faking verification
        check_status = provider_resp.status.value
        if detected_discrepancies:
            check_status = VerificationStatus.DISCREPANCY_FOUND.value
        elif extracted.needs_manual_review and check_status == VerificationStatus.VERIFIED.value:
            check_status = VerificationStatus.MANUAL_REVIEW_REQUIRED.value

        result_statuses.append(check_status)

        result = VerificationResult(
            verification_request_id=verification_request.id,
            candidate_id=candidate.id,
            document_id=document.id,
            category=document.category,
            check_type=provider.check_type,
            status=check_status,
            provider_name=provider_resp.provider_name,
            discrepancy_details={
                "count": len(detected_discrepancies),
                "fields": [d.field_name for d in detected_discrepancies],
                "error_message": provider_resp.error_message,
            },
            confidence_score=provider_resp.confidence_score,
            verified_at=provider_resp.checked_at if provider_resp.is_authoritative else None,
        )
        db.add(result)
        db.flush()

        check_row = VerificationCheck(
            verification_request_id=verification_request.id,
            verification_result_id=result.id,
            candidate_id=candidate.id,
            document_id=document.id,
            category=document.category,
            check_type=provider.check_type,
            provider_name=provider_resp.provider_name,
            status=provider_resp.status.value,
            attempt_count=provider_resp.attempt_count,
            request_payload_sanitized=sanitize_mapping(
                {
                    "document_id": str(document.id),
                    "document_type": document.document_type,
                    "extracted_fields": public_extracted_payload(extracted_fields),
                }
            ),
            response_payload_sanitized=sanitize_mapping(
                {
                    "status": provider_resp.status.value,
                    "is_authoritative": provider_resp.is_authoritative,
                    "verified_fields": provider_resp.verified_fields,
                }
            ),
            error_message=provider_resp.error_message,
            checked_at=provider_resp.checked_at,
        )
        db.add(check_row)

        evidence = VerificationEvidence(
            verification_result_id=result.id,
            source_name=provider_resp.provider_name,
            source_type="authorized_provider"
            if provider_resp.is_authoritative
            else "system_check_placeholder",
            reference_id=provider_resp.reference_id,
            evidence_summary=provider_resp.evidence_summary,
            is_authoritative=provider_resp.is_authoritative,
            collected_at=provider_resp.checked_at,
        )
        db.add(evidence)

        for disc in detected_discrepancies:
            db.add(
                Discrepancy(
                    verification_request_id=verification_request.id,
                    verification_result_id=result.id,
                    candidate_id=candidate.id,
                    document_id=document.id,
                    field_name=disc.field_name,
                    submitted_value=disc.submitted_value,
                    extracted_value=disc.extracted_value,
                    verified_value=disc.verified_value,
                    evidence_source=disc.evidence_source,
                    severity=disc.severity.value,
                    explanation=disc.explanation,
                )
            )

    overall_status = _aggregate_overall_status(result_statuses)
    verification_request.overall_status = overall_status
    if overall_status == VerificationStatus.VERIFIED.value:
        verification_request.completed_at = utc_now()

    record_audit_log(
        db,
        action="verification.executed",
        resource_type="verification_request",
        resource_id=str(verification_request.id),
        actor_user_id=actor.id if actor else None,
        candidate_id=candidate.id,
        details={"overall_status": overall_status, "document_count": len(documents)},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(verification_request)
    return verification_request


def start_verification(
    db: Session,
    *,
    candidate: Candidate,
    actor: User,
    document_ids: list[uuid.UUID] | None = None,
    ip_address: str | None = None,
    run_immediately: bool = True,
) -> tuple[VerificationRequest, list[CandidateDocument]]:
    """Create a VerificationRequest and optionally execute checks immediately."""
    if not candidate.consent_given:
        raise ValidationError(
            "Candidate consent must be granted before starting background verification"
        )

    query = db.query(CandidateDocument).filter(
        CandidateDocument.candidate_id == candidate.id,
        CandidateDocument.deleted_at.is_(None),
    )
    if document_ids:
        query = query.filter(CandidateDocument.id.in_(document_ids))

    documents = query.order_by(CandidateDocument.uploaded_at.asc()).all()
    if not documents:
        raise ValidationError("At least one uploaded document is required to start verification")

    verification_request = VerificationRequest(
        candidate_id=candidate.id,
        requested_by_user_id=actor.id,
        overall_status=VerificationStatus.PENDING_VERIFICATION.value,
        admin_decision=AdminDecisionStatus.MANUAL_REVIEW_REQUIRED.value,
        started_at=utc_now(),
    )
    db.add(verification_request)
    db.flush()

    record_audit_log(
        db,
        action="verification.started",
        resource_type="verification_request",
        resource_id=str(verification_request.id),
        actor_user_id=actor.id,
        candidate_id=candidate.id,
        details={"document_ids": [str(d.id) for d in documents]},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(verification_request)

    if run_immediately:
        execute_verification_request(
            db,
            verification_request=verification_request,
            candidate=candidate,
            documents=documents,
            actor=actor,
            ip_address=ip_address,
        )
    return verification_request, documents


def get_verification_for_actor(
    db: Session, *, verification_id: uuid.UUID, actor: User
) -> VerificationRequest:
    """Fetch VerificationRequest enforcing candidate ownership or admin RBAC."""
    vreq = db.get(VerificationRequest, verification_id)
    if vreq is None:
        raise NotFoundError("Verification request not found")
    if actor.role != UserRole.ADMIN.value:
        if actor.candidate_profile is None or vreq.candidate_id != actor.candidate_profile.id:
            raise AuthorizationError("You do not have access to this verification request")
    return vreq
