"""Tests for ReportLab PDF generation, admin human-in-the-loop review, and RBAC."""

import io

from fastapi.testclient import TestClient
from pypdf import PdfReader
from reportlab.pdfgen import canvas


def _pan_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 740, "INCOME TAX DEPARTMENT - GOVT. OF INDIA")
    c.drawString(72, 720, "Name: Synthetic Candidate")
    c.drawString(72, 700, "PAN: ABCDE1234F")
    c.save()
    return buf.getvalue()


def test_admin_review_and_pdf_report_generation(
    api_client: TestClient,
    candidate_user_and_headers,
    admin_headers: dict[str, str],
) -> None:
    """Admin can review pending verifications, generating a masked ReportLab PDF report."""
    _user, candidate, cand_headers = candidate_user_and_headers

    # Candidate uploads PAN & starts verification (provider unconfigured -> PENDING_VERIFICATION)
    up = api_client.post(
        "/upload-document",
        headers=cand_headers,
        data={"category": "identity", "document_type": "pan_card"},
        files={"file": ("pan.pdf", _pan_pdf(), "application/pdf")},
    )
    assert up.status_code == 201
    v_resp = api_client.post("/verification/start", headers=cand_headers, json={})
    assert v_resp.status_code == 201
    verification_id = v_resp.json()["id"]

    # Candidate is blocked from admin endpoints
    assert api_client.get("/admin/dashboard", headers=cand_headers).status_code == 403
    assert api_client.get("/admin/candidates", headers=cand_headers).status_code == 403
    assert (
        api_client.post(
            f"/admin/verifications/{verification_id}/review",
            headers=cand_headers,
            json={"decision": "APPROVED", "review_comments": "Self-approve attempt"},
        ).status_code
        == 403
    )

    # Admin inspects dashboard & pending queue
    dash = api_client.get("/admin/dashboard", headers=admin_headers)
    assert dash.status_code == 200
    assert dash.json()["total_candidates"] == 1
    assert dash.json()["pending_verifications"] == 1

    pending = api_client.get("/admin/verifications/pending", headers=admin_headers)
    assert pending.status_code == 200
    assert len(pending.json()) == 1

    # Admin approves after manual review and generates report
    review = api_client.post(
        f"/admin/verifications/{verification_id}/review",
        headers=admin_headers,
        json={
            "decision": "APPROVED",
            "review_comments": "Manually verified against supporting documents.",
            "generate_report": True,
        },
    )
    assert review.status_code == 200
    assert review.json()["admin_decision"] == "APPROVED"

    # Candidate lists and downloads report PDF
    reports_resp = api_client.get(f"/reports/{candidate.id}", headers=cand_headers)
    assert reports_resp.status_code == 200
    reports = reports_resp.json()
    assert len(reports) == 1
    report_id = reports[0]["id"]
    summary = reports[0]["report_summary"]
    assert summary["admin_decision"] == "APPROVED"
    assert len(summary["pending_verification"]) == 1
    assert "ABCDE1234F" not in str(summary)

    pdf_resp = api_client.get(f"/reports/{report_id}/download", headers=cand_headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    reader = PdfReader(io.BytesIO(pdf_resp.content))
    pdf_text = "\n".join((p.extract_text() or "") for p in reader.pages)
    assert "Background Verification Report" in pdf_text
    assert "APPROVED" in pdf_text
    assert "ABCDE1234F" not in pdf_text
    assert "XXXXXX234F" in pdf_text
