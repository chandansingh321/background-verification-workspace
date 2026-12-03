"""Administrator dashboard, candidate monitoring, and human-in-the-loop review routes."""

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from agent.api.deps import get_client_ip, require_admin
from agent.core.enums import AdminDecisionStatus, VerificationStatus
from agent.core.exceptions import NotFoundError
from agent.database.base import utc_now
from agent.database.session import get_db
from agent.models.candidate import Candidate, CandidateDocument
from agent.models.user import User
from agent.models.verification import VerificationRequest
from agent.schemas.admin import (
    AdminCandidateSummary,
    AdminDashboardResponse,
    AdminReviewRequest,
)
from agent.schemas.verification import VerificationRequestResponse
from agent.services.audit_service import record_audit_log
from agent.services.report_service import generate_background_report

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/dashboard", response_model=AdminDashboardResponse)
def get_admin_dashboard(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminDashboardResponse:
    """Return high-level verification and case counts for administrators."""
    total_candidates = db.query(Candidate).count()
    total_documents = (
        db.query(CandidateDocument)
        .filter(CandidateDocument.deleted_at.is_(None))
        .count()
    )
    all_vreqs = db.query(VerificationRequest).all()

    pending = sum(
        1
        for v in all_vreqs
        if v.admin_decision == AdminDecisionStatus.MANUAL_REVIEW_REQUIRED.value
    )
    discrepancies = sum(
        1 for v in all_vreqs if v.overall_status == VerificationStatus.DISCREPANCY_FOUND.value
    )
    manual_review = sum(
        1
        for v in all_vreqs
        if v.overall_status == VerificationStatus.MANUAL_REVIEW_REQUIRED.value
    )
    approved = sum(
        1 for v in all_vreqs if v.admin_decision == AdminDecisionStatus.APPROVED.value
    )
    rejected = sum(
        1 for v in all_vreqs if v.admin_decision == AdminDecisionStatus.REJECTED.value
    )

    return AdminDashboardResponse(
        total_candidates=total_candidates,
        total_documents=total_documents,
        total_verification_requests=len(all_vreqs),
        pending_verifications=pending,
        discrepancy_cases=discrepancies,
        manual_review_cases=manual_review,
        approved_cases=approved,
        rejected_cases=rejected,
    )


@router.get("/candidates", response_model=list[AdminCandidateSummary])
def list_candidates(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AdminCandidateSummary]:
    """List all registered candidates with document counts and latest verification status."""
    candidates = db.query(Candidate).order_by(Candidate.created_at.desc()).all()
    summaries: list[AdminCandidateSummary] = []

    for cand in candidates:
        doc_count = (
            db.query(CandidateDocument)
            .filter(
                CandidateDocument.candidate_id == cand.id,
                CandidateDocument.deleted_at.is_(None),
            )
            .count()
        )
        latest_ver = (
            db.query(VerificationRequest)
            .filter(VerificationRequest.candidate_id == cand.id)
            .order_by(VerificationRequest.started_at.desc())
            .first()
        )
        summaries.append(
            AdminCandidateSummary(
                candidate_id=cand.id,
                user_id=cand.user_id,
                full_name=cand.user.full_name if cand.user else "",
                email=cand.user.email if cand.user else "",
                phone=cand.phone,
                consent_given=cand.consent_given,
                document_count=doc_count,
                latest_verification_id=latest_ver.id if latest_ver else None,
                latest_verification_status=latest_ver.overall_status if latest_ver else None,
                latest_admin_decision=latest_ver.admin_decision if latest_ver else None,
                created_at=cand.created_at,
            )
        )
    return summaries


@router.get("/verifications/pending", response_model=list[VerificationRequestResponse])
def list_pending_verifications(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[VerificationRequestResponse]:
    """List verification requests awaiting administrative review or decision."""
    pending = (
        db.query(VerificationRequest)
        .filter(
            VerificationRequest.admin_decision
            == AdminDecisionStatus.MANUAL_REVIEW_REQUIRED.value
        )
        .order_by(VerificationRequest.started_at.desc())
        .all()
    )
    return [VerificationRequestResponse.model_validate(v) for v in pending]


@router.get("/verifications", response_model=list[VerificationRequestResponse])
def list_all_verifications(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[VerificationRequestResponse]:
    """List all verification requests across candidates."""
    runs = (
        db.query(VerificationRequest)
        .order_by(VerificationRequest.started_at.desc())
        .all()
    )
    return [VerificationRequestResponse.model_validate(v) for v in runs]


@router.post(
    "/verifications/{verification_id}/review",
    response_model=VerificationRequestResponse,
)
def review_verification(
    verification_id: uuid.UUID,
    payload: AdminReviewRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> VerificationRequestResponse:
    """Record an authorized administrator's human-in-the-loop review decision."""
    vreq = db.get(VerificationRequest, verification_id)
    if vreq is None:
        raise NotFoundError("Verification request not found")

    now = utc_now()
    vreq.admin_decision = payload.decision.value
    vreq.reviewed_by_user_id = admin.id
    vreq.review_comments = payload.review_comments.strip()
    vreq.reviewed_at = now
    if payload.decision in {AdminDecisionStatus.APPROVED, AdminDecisionStatus.REJECTED}:
        vreq.completed_at = now

    if payload.resolve_discrepancies:
        for discrepancy in vreq.discrepancies:
            discrepancy.is_resolved = True
            discrepancy.resolution_note = payload.review_comments.strip()

    record_audit_log(
        db,
        action="admin.verification_reviewed",
        resource_type="verification_request",
        resource_id=str(vreq.id),
        actor_user_id=admin.id,
        candidate_id=vreq.candidate_id,
        details={
            "decision": payload.decision.value,
            "resolve_discrepancies": payload.resolve_discrepancies,
        },
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(vreq)

    if payload.generate_report:
        generate_background_report(
            db,
            verification_request=vreq,
            actor=admin,
            ip_address=get_client_ip(request),
        )
        db.refresh(vreq)

    return VerificationRequestResponse.model_validate(vreq)
