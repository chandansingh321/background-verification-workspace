"""ReportLab PDF generation and persistence service for background verification reports."""

import os
from pathlib import Path
import uuid

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from agent.agents.report_agent import ReportGenerationAgent
from agent.core.config import get_settings
from agent.core.enums import UserRole
from agent.core.exceptions import AuthorizationError, NotFoundError
from agent.core.logging import mask_sensitive_text
from agent.database.base import utc_now
from agent.models.candidate import Candidate
from agent.models.report import BackgroundReport
from agent.models.user import User
from agent.models.verification import VerificationRequest
from agent.services.audit_service import record_audit_log


def _render_pdf(
    output_path: Path,
    *,
    report_number: str,
    generated_at_iso: str,
    summary: dict,
) -> None:
    """Render a structured multi-section PDF report using ReportLab."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Background Verification Report {report_number}",
    )
    styles = getSampleStyleSheet()
    heading_style = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        textColor=colors.HexColor("#1e293b"),
        spaceBefore=10,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "BodySmall",
        parent=styles["BodyText"],
        fontSize=9,
        leading=12,
    )

    elements = []
    elements.append(Paragraph("Background Verification Report", styles["Title"]))
    elements.append(Spacer(1, 4))

    cand = summary["candidate"]
    meta_rows = [
        ["Report ID", report_number, "Verification Request ID", summary["verification_request_id"]],
        ["Candidate Name", mask_sensitive_text(str(cand.get("full_name", ""))), "Generated At (UTC)", generated_at_iso],
        ["Candidate Email", str(cand.get("email") or "-"), "Overall Check Status", summary["overall_status"]],
        ["Consent Recorded", "Yes" if cand.get("consent_given") else "No", "Admin Decision", summary["admin_decision"]],
    ]
    meta_table = Table(meta_rows, colWidths=[34 * mm, 56 * mm, 38 * mm, 50 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f1f5f9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(meta_table)

    # Section: Independent Verification & Pending Checks
    elements.append(Paragraph("1. Verification Status by Category & Source", heading_style))
    all_checks = (
        summary["independently_verified"]
        + summary["manual_review_required"]
        + summary["pending_verification"]
    )
    if all_checks:
        check_rows = [["Category", "Check Type", "Provider", "Status", "Authoritative", "Evidence Ref"]]
        for chk in all_checks:
            ev_list = chk.get("evidence") or []
            is_auth = "Yes" if any(e.get("is_authoritative") for e in ev_list) else "No"
            ref = ev_list[0].get("reference_id") if ev_list else "-"
            check_rows.append(
                [
                    chk["category"],
                    chk["check_type"],
                    chk["provider_name"],
                    chk["status"],
                    is_auth,
                    str(ref or "-"),
                ]
            )
        chk_table = Table(check_rows, colWidths=[24 * mm, 34 * mm, 34 * mm, 36 * mm, 22 * mm, 28 * mm])
        chk_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(chk_table)
    else:
        elements.append(Paragraph("No verification checks recorded.", body_style))

    # Section: Extracted Information (explicitly distinguished from verified data)
    elements.append(
        Paragraph(
            "2. Document-Extracted Information (Not Independently Verified Unless Listed Above)",
            heading_style,
        )
    )
    for sec in summary["extracted_information"]:
        fields_str = ", ".join(
            f"{k}: {mask_sensitive_text(str(v))}"
            for k, v in (sec.get("fields") or {}).items()
            if v is not None
        ) or "No fields extracted"
        line = (
            f"<b>{sec['category']} / {sec['document_type']}</b> "
            f"[{sec['processing_status']}] — {fields_str} "
            f"(Manual review: {'Yes' if sec.get('needs_manual_review') else 'No'})"
        )
        elements.append(Paragraph(line, body_style))
        elements.append(Spacer(1, 3))

    # Section: Discrepancies
    elements.append(Paragraph("3. Identified Discrepancies", heading_style))
    discs = summary["discrepancies"]
    if discs:
        disc_rows = [["Field", "Submitted", "Extracted", "Verified", "Severity", "Source"]]
        for d in discs:
            disc_rows.append(
                [
                    d["field_name"],
                    str(d.get("submitted_value") or "-"),
                    str(d.get("extracted_value") or "-"),
                    str(d.get("verified_value") or "-"),
                    d["severity"],
                    d["evidence_source"],
                ]
            )
        disc_table = Table(disc_rows, colWidths=[26 * mm, 32 * mm, 32 * mm, 32 * mm, 20 * mm, 36 * mm])
        disc_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#7f1d1d")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(disc_table)
    else:
        elements.append(Paragraph("No discrepancies detected across evaluated sources.", body_style))

    # Section: Final Administrative Decision
    elements.append(Paragraph("4. Administrative Review & Final Decision", heading_style))
    elements.append(
        Paragraph(
            f"<b>Decision:</b> {summary['admin_decision']}<br/>"
            f"<b>Reviewed At:</b> {summary.get('reviewed_at') or 'Pending human review'}<br/>"
            f"<b>Reviewer Comments:</b> {summary.get('review_comments') or 'None recorded'}",
            body_style,
        )
    )

    doc.build(elements)
    try:
        os.chmod(output_path, 0o600)
    except OSError:
        pass


def generate_background_report(
    db: Session,
    *,
    verification_request: VerificationRequest,
    actor: User | None = None,
    ip_address: str | None = None,
) -> BackgroundReport:
    """Build report summary, render PDF via ReportLab, and persist BackgroundReport."""
    settings = get_settings()
    candidate = db.get(Candidate, verification_request.candidate_id)
    if candidate is None:
        raise NotFoundError("Candidate not found for verification request")

    now = utc_now()
    report_number = f"BGV-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    output_path = settings.reports_path / f"{report_number}.pdf"

    agent = ReportGenerationAgent()
    summary = agent.build_summary(
        db, verification_request=verification_request, candidate=candidate
    )
    _render_pdf(
        output_path,
        report_number=report_number,
        generated_at_iso=now.isoformat(),
        summary=summary,
    )

    report = BackgroundReport(
        verification_request_id=verification_request.id,
        candidate_id=candidate.id,
        report_number=report_number,
        file_path=str(output_path),
        report_summary=summary,
        admin_decision=verification_request.admin_decision,
        generated_by_user_id=actor.id if actor else None,
        generated_at=now,
    )
    db.add(report)
    db.flush()

    record_audit_log(
        db,
        action="report.generated",
        resource_type="background_report",
        resource_id=str(report.id),
        actor_user_id=actor.id if actor else None,
        candidate_id=candidate.id,
        details={"report_number": report_number, "admin_decision": report.admin_decision},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(report)
    return report


def get_report_for_actor(
    db: Session, *, report_id: uuid.UUID, actor: User
) -> BackgroundReport:
    """Fetch BackgroundReport enforcing candidate ownership or admin RBAC."""
    report = db.get(BackgroundReport, report_id)
    if report is None:
        raise NotFoundError("Report not found")
    if actor.role != UserRole.ADMIN.value:
        if actor.candidate_profile is None or report.candidate_id != actor.candidate_profile.id:
            raise AuthorizationError("You do not have access to this report")
    return report
