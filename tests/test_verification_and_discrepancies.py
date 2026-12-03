"""Tests for verification provider interfaces, fallback statuses, and discrepancy detection."""

import io

from fastapi.testclient import TestClient
import httpx
from reportlab.pdfgen import canvas

from agent.core.config import get_settings


def _multiline_pdf(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 750
    for line in lines:
        c.drawString(72, y, line)
        y -= 20
    c.save()
    return buf.getvalue()


def test_unconfigured_provider_returns_pending_verification(
    api_client: TestClient,
    candidate_user_and_headers,
) -> None:
    """Extraction alone must NEVER mark a check VERIFIED; unconfigured providers return PENDING_VERIFICATION."""
    _user, candidate, headers = candidate_user_and_headers
    pdf_bytes = _multiline_pdf(
        [
            "INCOME TAX DEPARTMENT - GOVT. OF INDIA",
            "Name: Synthetic Candidate",
            "PAN: ABCDE1234F",
            "Date of Birth: 14/05/1996",
        ]
    )
    upload_resp = api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "identity", "document_type": "pan_card"},
        files={"file": ("pan.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_resp.status_code == 201

    start_resp = api_client.post("/verification/start", headers=headers, json={})
    assert start_resp.status_code == 201
    vdata = start_resp.json()
    assert vdata["overall_status"] == "PENDING_VERIFICATION"
    assert vdata["admin_decision"] == "MANUAL_REVIEW_REQUIRED"
    assert len(vdata["results"]) == 1
    assert vdata["results"][0]["status"] == "PENDING_VERIFICATION"
    assert vdata["results"][0]["evidence_items"][0]["is_authoritative"] is False

    list_resp = api_client.get(f"/verification/candidate/{candidate.id}", headers=headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1


def test_configured_pan_provider_verifies_and_detects_no_discrepancy(
    api_client: TestClient,
    candidate_user_and_headers,
    monkeypatch,
) -> None:
    """Authorized PAN provider verification succeeds with authoritative evidence and masked logs."""
    _user, _cand, headers = candidate_user_and_headers
    pdf_bytes = _multiline_pdf(
        [
            "INCOME TAX DEPARTMENT - GOVT. OF INDIA",
            "Name: Synthetic Candidate",
            "PAN: ABCDE1234F",
        ]
    )
    api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "identity", "document_type": "pan_card"},
        files={"file": ("pan.pdf", pdf_bytes, "application/pdf")},
    )

    monkeypatch.setenv("PAN_VERIFICATION_PROVIDER", "nsdl_authorized_sandbox")
    monkeypatch.setenv("PAN_VERIFICATION_API_URL", "https://pan-verify.example/api/v1/verify")
    monkeypatch.setenv("PAN_VERIFICATION_API_KEY", "sandbox-key")
    get_settings.cache_clear()

    seen_payloads = []

    class _MockResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "status": "VERIFIED",
                "reference_id": "NSDL-REF-991",
                "confidence_score": 0.99,
                "verified_fields": {"name": "Synthetic Candidate"},
                "evidence": {"registry": "authorized_pan_api", "match": True},
            }

    class _MockClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, _url, headers=None, json=None):
            seen_payloads.append(json)
            return _MockResponse()

    monkeypatch.setattr("agent.integrations.base.httpx.Client", _MockClient)

    start_resp = api_client.post("/verification/start", headers=headers, json={})
    assert start_resp.status_code == 201
    vdata = start_resp.json()
    assert vdata["overall_status"] == "VERIFIED"
    assert vdata["results"][0]["evidence_items"][0]["is_authoritative"] is True
    assert vdata["results"][0]["evidence_items"][0]["reference_id"] == "NSDL-REF-991"
    assert seen_payloads[0]["pan_number"] == "ABCDE1234F"
    assert "ABCDE1234F" not in str(vdata)


def test_discrepancy_detection_flags_profile_and_provider_mismatches(
    api_client: TestClient,
    candidate_user_and_headers,
    monkeypatch,
) -> None:
    """Mismatches between profile, OCR, and provider create structured Discrepancy records."""
    _user, _cand, headers = candidate_user_and_headers
    pdf_bytes = _multiline_pdf(
        [
            "Graduation Certificate",
            "Candidate Name: Different Person Name",
            "Institution Name: Example University",
            "Qualification: B.Tech Computer Science",
            "Passing Year: 2020",
        ]
    )
    api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "education", "document_type": "graduation_certificate"},
        files={"file": ("degree.pdf", pdf_bytes, "application/pdf")},
    )

    monkeypatch.setenv("EDUCATION_VERIFICATION_PROVIDER", "nad_academic_registry")
    monkeypatch.setenv("EDUCATION_VERIFICATION_API_URL", "https://edu.example/verify")
    monkeypatch.setenv("EDUCATION_VERIFICATION_API_KEY", "edu-key")
    get_settings.cache_clear()

    class _MockResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "status": "VERIFIED",
                "reference_id": "EDU-882",
                "verified_fields": {
                    "candidate_name": "Different Person Name",
                    "qualification": "B.Sc Physics",
                    "passing_year": "2020",
                },
            }

    class _MockClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, _url, **_kwargs):
            return _MockResponse()

    monkeypatch.setattr("agent.integrations.base.httpx.Client", _MockClient)

    start_resp = api_client.post("/verification/start", headers=headers, json={})
    assert start_resp.status_code == 201
    vdata = start_resp.json()
    assert vdata["overall_status"] == "DISCREPANCY_FOUND"
    fields = {d["field_name"] for d in vdata["discrepancies"]}
    assert "name" in fields
    assert "qualification" in fields


def test_failed_provider_timeout_marks_unable_to_verify(
    api_client: TestClient,
    candidate_user_and_headers,
    monkeypatch,
) -> None:
    """External provider timeouts retry and resolve to UNABLE_TO_VERIFY."""
    _user, _cand, headers = candidate_user_and_headers
    pdf_bytes = _multiline_pdf(
        [
            "Experience Letter",
            "Candidate Name: Synthetic Candidate",
            "Company Name: Example Corp",
            "Designation: Engineer",
        ]
    )
    api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "employment", "document_type": "experience_letter"},
        files={"file": ("exp.pdf", pdf_bytes, "application/pdf")},
    )

    monkeypatch.setenv("EMPLOYMENT_VERIFICATION_PROVIDER", "employer_gateway")
    monkeypatch.setenv("EMPLOYMENT_VERIFICATION_API_URL", "https://emp.example/verify")
    monkeypatch.setenv("EMPLOYMENT_VERIFICATION_API_KEY", "emp-key")
    monkeypatch.setenv("VERIFICATION_MAX_RETRIES", "1")
    get_settings.cache_clear()

    class _TimeoutClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, _url, **_kwargs):
            raise httpx.TimeoutException("timed out")

    monkeypatch.setattr("agent.integrations.base.httpx.Client", _TimeoutClient)

    start_resp = api_client.post("/verification/start", headers=headers, json={})
    assert start_resp.status_code == 201
    vdata = start_resp.json()
    assert vdata["overall_status"] == "UNABLE_TO_VERIFY"
    assert vdata["checks"][0]["attempt_count"] == 2
    assert "timed out" in vdata["checks"][0]["error_message"].lower()
