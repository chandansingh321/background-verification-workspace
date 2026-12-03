"""Tests for secure document upload, validation, encryption at rest, and RBAC."""

import io
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
from PIL import Image
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from agent.core.enums import UserRole
from agent.core.security import create_access_token, hash_password
from agent.models.candidate import Candidate, CandidateDocument
from agent.models.user import User


def build_synthetic_pdf(text: str = "Synthetic Background Verification Document") -> bytes:
    """Create a valid minimal synthetic PDF in memory."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, text)
    c.save()
    return buf.getvalue()


def build_synthetic_png() -> bytes:
    """Create a valid minimal synthetic PNG image in memory."""
    buf = io.BytesIO()
    img = Image.new("RGB", (120, 60), color=(240, 240, 240))
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_upload_encrypt_download_and_delete_pdf(
    api_client: TestClient,
    db_session: Session,
    candidate_user_and_headers,
) -> None:
    """Valid PDF upload encrypts at rest, allows owner/admin download, and cleans up on delete."""
    _user, candidate, headers = candidate_user_and_headers
    pdf_bytes = build_synthetic_pdf("Synthetic PAN Card\nName: Example Candidate")

    upload_resp = api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "identity", "document_type": "pan_card"},
        files={"file": ("synthetic_pan.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_resp.status_code == 201
    doc_payload = upload_resp.json()["document"]
    doc_id = doc_payload["id"]
    assert doc_payload["is_encrypted"] is True
    assert doc_payload["processing_status"] == "DOCUMENT_UPLOADED"

    db_doc = db_session.get(CandidateDocument, uuid.UUID(doc_id))
    assert db_doc is not None
    stored_path = Path(db_doc.storage_path)
    assert stored_path.is_file()
    # Encrypted bytes on disk must not contain raw PDF header
    assert not stored_path.read_bytes().startswith(b"%PDF-")

    list_resp = api_client.get("/documents", headers=headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    dl_resp = api_client.get(f"/documents/{doc_id}/download", headers=headers)
    assert dl_resp.status_code == 200
    assert dl_resp.content == pdf_bytes

    del_resp = api_client.delete(f"/documents/{doc_id}", headers=headers)
    assert del_resp.status_code == 200
    assert not stored_path.exists()

    after_list = api_client.get("/documents", headers=headers)
    assert after_list.json() == []


def test_upload_rejects_invalid_and_spoofed_files(
    api_client: TestClient,
    candidate_user_and_headers,
) -> None:
    """Reject spoofed PDFs, disallowed extensions, empty files, and bad categories."""
    _user, _candidate, headers = candidate_user_and_headers

    # Spoofed text disguised as PDF
    spoof_resp = api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "identity", "document_type": "pan_card"},
        files={"file": ("evil.pdf", b"#!/bin/sh\nrm -rf /", "application/pdf")},
    )
    assert spoof_resp.status_code == 422

    # Disallowed extension
    exe_resp = api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "identity", "document_type": "pan_card"},
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert exe_resp.status_code == 422

    # Empty file
    empty_resp = api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "identity", "document_type": "pan_card"},
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert empty_resp.status_code == 422

    # Invalid category
    bad_cat = api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "unknown", "document_type": "pan_card"},
        files={"file": ("valid.png", build_synthetic_png(), "image/png")},
    )
    assert bad_cat.status_code == 422


def test_upload_requires_consent_and_enforces_ownership(
    api_client: TestClient,
    db_session: Session,
    candidate_user_and_headers,
    admin_headers: dict[str, str],
) -> None:
    """Uploads without consent fail; other candidates cannot access documents, admins can."""
    _user, _cand, headers = candidate_user_and_headers
    upload_resp = api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "education", "document_type": "graduation_certificate"},
        files={"file": ("grad.png", build_synthetic_png(), "image/png")},
    )
    assert upload_resp.status_code == 201
    doc_id = upload_resp.json()["document"]["id"]

    # Second candidate without consent cannot upload and cannot view doc_id
    other_user = User(
        email="other.candidate@example.com",
        password_hash=hash_password("OtherPass123!"),
        full_name="Other Candidate",
        role=UserRole.CANDIDATE.value,
        is_active=True,
    )
    db_session.add(other_user)
    db_session.flush()
    other_cand = Candidate(user_id=other_user.id, consent_given=False)
    db_session.add(other_cand)
    db_session.commit()
    other_token, _ = create_access_token(str(other_user.id), other_user.role)
    other_headers = {"Authorization": f"Bearer {other_token}"}

    no_consent_resp = api_client.post(
        "/upload-document",
        headers=other_headers,
        data={"category": "identity", "document_type": "aadhaar_card"},
        files={"file": ("aadhaar.png", build_synthetic_png(), "image/png")},
    )
    assert no_consent_resp.status_code == 422

    forbidden_get = api_client.get(f"/documents/{doc_id}", headers=other_headers)
    assert forbidden_get.status_code == 403

    admin_get = api_client.get(f"/documents/{doc_id}", headers=admin_headers)
    assert admin_get.status_code == 200
