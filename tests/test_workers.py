"""Tests for Celery task configuration, async dispatch, and idempotency."""

import io
from types import SimpleNamespace

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from agent.core.config import get_settings
from agent.workers.celery_app import celery_app


def _pdf_bytes() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 740, "Name: Synthetic Candidate")
    c.drawString(72, 720, "PAN: ABCDE1234F")
    c.save()
    return buf.getvalue()


def test_celery_app_registers_background_tasks() -> None:
    """Celery app must register extraction and verification tasks."""
    assert "bgv.process_document" in celery_app.tasks
    assert "bgv.run_verification" in celery_app.tasks


def test_async_mode_dispatches_celery_tasks(
    api_client: TestClient,
    candidate_user_and_headers,
    monkeypatch,
) -> None:
    """When async_mode=true and eager mode is off, endpoints queue Celery tasks."""
    _user, _cand, headers = candidate_user_and_headers
    upload_resp = api_client.post(
        "/upload-document",
        headers=headers,
        data={"category": "identity", "document_type": "pan_card"},
        files={"file": ("pan.pdf", _pdf_bytes(), "application/pdf")},
    )
    doc_id = upload_resp.json()["document"]["id"]

    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "false")
    get_settings.cache_clear()

    dispatched = []

    def _fake_doc_delay(d_id, u_id, force):
        dispatched.append(("doc", d_id, u_id, force))
        return SimpleNamespace(id="celery-doc-task-1")

    def _fake_ver_delay(v_id, u_id):
        dispatched.append(("ver", v_id, u_id))
        return SimpleNamespace(id="celery-ver-task-1")

    monkeypatch.setattr("agent.api.routes.processing.process_document_task.delay", _fake_doc_delay)
    monkeypatch.setattr("agent.api.routes.verification.run_verification_task.delay", _fake_ver_delay)

    proc_resp = api_client.post(
        f"/process-document/{doc_id}?async_mode=true",
        headers=headers,
    )
    assert proc_resp.status_code == 200
    assert proc_resp.json()["processing_status"] == "PROCESSING"
    assert proc_resp.json()["celery_task_id"] == "celery-doc-task-1"

    ver_resp = api_client.post(
        "/verification/start",
        headers=headers,
        json={"async_mode": True},
    )
    assert ver_resp.status_code == 201
    assert ver_resp.json()["celery_task_id"] == "celery-ver-task-1"
    assert len(dispatched) == 2
