"""Candidate profile and consent management routes."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from agent.api.deps import get_client_ip, get_current_candidate, get_current_user
from agent.core.config import get_settings
from agent.database.base import utc_now
from agent.database.session import get_db
from agent.models.candidate import Candidate
from agent.models.user import User
from agent.schemas.candidate import (
    CandidateProfileResponse,
    CandidateProfileUpdateRequest,
)
from agent.services.audit_service import record_audit_log

router = APIRouter(prefix="/candidate", tags=["Candidate"])


def _serialize_profile(user: User, candidate: Candidate) -> CandidateProfileResponse:
    return CandidateProfileResponse(
        id=candidate.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=candidate.phone,
        date_of_birth=candidate.date_of_birth,
        current_address=candidate.current_address,
        consent_given=candidate.consent_given,
        consent_purpose=candidate.consent_purpose,
        consent_timestamp=candidate.consent_timestamp,
        retention_until=candidate.retention_until,
        created_at=candidate.created_at,
        updated_at=candidate.updated_at,
    )


@router.get("/profile", response_model=CandidateProfileResponse)
def get_profile(
    current_user: User = Depends(get_current_user),
    candidate: Candidate = Depends(get_current_candidate),
) -> CandidateProfileResponse:
    """Return the authenticated candidate's profile and consent status."""
    return _serialize_profile(current_user, candidate)


@router.put("/profile", response_model=CandidateProfileResponse)
def update_profile(
    payload: CandidateProfileUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    candidate: Candidate = Depends(get_current_candidate),
    db: Session = Depends(get_db),
) -> CandidateProfileResponse:
    """Update candidate profile fields and record explicit verification consent."""
    settings = get_settings()
    updated_fields: list[str] = []

    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
        updated_fields.append("full_name")
    if payload.phone is not None:
        candidate.phone = payload.phone.strip() or None
        updated_fields.append("phone")
    if payload.date_of_birth is not None:
        candidate.date_of_birth = payload.date_of_birth
        updated_fields.append("date_of_birth")
    if payload.current_address is not None:
        candidate.current_address = payload.current_address.strip() or None
        updated_fields.append("current_address")
    if payload.consent_purpose is not None:
        candidate.consent_purpose = payload.consent_purpose.strip() or None
        updated_fields.append("consent_purpose")
    if payload.consent_given is not None:
        candidate.consent_given = payload.consent_given
        updated_fields.append("consent_given")
        if payload.consent_given:
            now = utc_now()
            candidate.consent_timestamp = now
            candidate.retention_until = now + timedelta(
                days=settings.document_retention_days
            )
            if not candidate.consent_purpose:
                candidate.consent_purpose = "Employment background verification"
        else:
            candidate.consent_timestamp = None

    record_audit_log(
        db,
        action="candidate.profile_updated",
        resource_type="candidate",
        resource_id=str(candidate.id),
        actor_user_id=current_user.id,
        candidate_id=candidate.id,
        details={"updated_fields": updated_fields, "consent_given": candidate.consent_given},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(current_user)
    db.refresh(candidate)
    return _serialize_profile(current_user, candidate)
