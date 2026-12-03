"""Background verification report generation, listing, and PDF download routes."""

from pathlib import Path
import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from agent.api.deps import get_client_ip, get_current_user
from agent.core.enums import UserRole
from agent.core.exceptions import AuthorizationError, NotFoundError
from agent.database.session import get_db
from agent.models.report import BackgroundReport
from agent.models.user import User
from agent.schemas.report import ReportResponse
from agent.services.audit_service import record_audit_log
from agent.services.report_service import generate_background_report, get_report_for_actor
from agent.services.verification_service import get_verification_for_actor

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.post(
    "/generate/{verification_id}",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_report(
    verification_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportResponse:
    """Generate a PDF background verification report for a verification request."""
    vreq = get_verification_for_actor(db, verification_id=verification_id, actor=current_user)
    report = generate_background_report(
        db,
        verification_request=vreq,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return ReportResponse.model_validate(report)


@router.get("/{candidate_id}", response_model=list[ReportResponse])
def list_candidate_reports(
    candidate_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReportResponse]:
    """List background reports for a candidate (owner or admin only)."""
    if current_user.role != UserRole.ADMIN.value and (
        current_user.candidate_profile is None
        or current_user.candidate_profile.id != candidate_id
    ):
        raise AuthorizationError("Cannot access reports for another candidate")

    reports = (
        db.query(BackgroundReport)
        .filter(BackgroundReport.candidate_id == candidate_id)
        .order_by(BackgroundReport.generated_at.desc())
        .all()
    )
    return [ReportResponse.model_validate(r) for r in reports]


@router.get("/{report_id}/download")
def download_report(
    report_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Stream a generated PDF report to its authorized candidate or admin."""
    report = get_report_for_actor(db, report_id=report_id, actor=current_user)
    pdf_path = Path(report.file_path)
    if not pdf_path.is_file():
        raise NotFoundError("Generated PDF report file not found on disk")

    record_audit_log(
        db,
        action="report.downloaded",
        resource_type="background_report",
        resource_id=str(report.id),
        actor_user_id=current_user.id,
        candidate_id=report.candidate_id,
        details={"report_number": report.report_number},
        ip_address=get_client_ip(request),
        commit=True,
    )
    return Response(
        content=pdf_path.read_bytes(),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{report.report_number}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )
