"""Background verification execution and status API routes."""

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from agent.api.deps import get_client_ip, get_current_user
from agent.core.config import get_settings
from agent.core.enums import UserRole
from agent.core.exceptions import AuthorizationError, NotFoundError
from agent.database.session import get_db
from agent.models.candidate import Candidate
from agent.models.user import User
from agent.models.verification import VerificationRequest
from agent.schemas.verification import (
    VerificationRequestResponse,
    VerificationStartRequest,
)
from agent.services.verification_service import (
    get_verification_for_actor,
    start_verification,
)
from agent.workers.tasks import run_verification_task

router = APIRouter(prefix="/verification", tags=["Verification"])


@router.post(
    "/start",
    response_model=VerificationRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_verification_run(
    payload: VerificationStartRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerificationRequestResponse:
    """Start a background verification run for a candidate's uploaded documents."""
    if payload.candidate_id is not None:
        if current_user.role != UserRole.ADMIN.value and (
            current_user.candidate_profile is None
            or payload.candidate_id != current_user.candidate_profile.id
        ):
            raise AuthorizationError("Cannot start verification for another candidate")
        candidate = db.get(Candidate, payload.candidate_id)
    else:
        candidate = current_user.candidate_profile

    if candidate is None:
        raise NotFoundError("Candidate profile not found")

    settings = get_settings()
    run_immediately = not (payload.async_mode and not settings.celery_task_always_eager)

    vreq, _docs = start_verification(
        db,
        candidate=candidate,
        actor=current_user,
        document_ids=payload.document_ids,
        ip_address=get_client_ip(request),
        run_immediately=run_immediately,
    )
    if not run_immediately:
        task = run_verification_task.delay(str(vreq.id), str(current_user.id))
        vreq.celery_task_id = str(task.id)
        db.commit()
        db.refresh(vreq)
    return VerificationRequestResponse.model_validate(vreq)


@router.get("/{verification_id}", response_model=VerificationRequestResponse)
def get_verification(
    verification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerificationRequestResponse:
    """Retrieve verification status, checks, evidence, and discrepancies."""
    vreq = get_verification_for_actor(db, verification_id=verification_id, actor=current_user)
    return VerificationRequestResponse.model_validate(vreq)


@router.get("/candidate/{candidate_id}", response_model=list[VerificationRequestResponse])
def list_candidate_verifications(
    candidate_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VerificationRequestResponse]:
    """List verification runs for a candidate (owner or admin only)."""
    if current_user.role != UserRole.ADMIN.value and (
        current_user.candidate_profile is None
        or current_user.candidate_profile.id != candidate_id
    ):
        raise AuthorizationError("Cannot view verifications for another candidate")

    runs = (
        db.query(VerificationRequest)
        .filter(VerificationRequest.candidate_id == candidate_id)
        .order_by(VerificationRequest.started_at.desc())
        .all()
    )
    return [VerificationRequestResponse.model_validate(r) for r in runs]
