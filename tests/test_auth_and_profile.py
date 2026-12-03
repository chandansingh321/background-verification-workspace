"""Tests for user registration, JWT authentication, RBAC, and candidate profile consent."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from agent.models.report import AuditLog


def test_register_login_and_me(api_client: TestClient, db_session: Session) -> None:
    """Candidates can register, login, and inspect /auth/me; duplicate email fails."""
    register_resp = api_client.post(
        "/auth/register",
        json={
            "email": "jane.synthetic@example.com",
            "password": "StrongPassword123!",
            "full_name": "Jane Synthetic",
            "phone": "+91-9876543210",
        },
    )
    assert register_resp.status_code == 201
    reg_data = register_resp.json()
    assert reg_data["token_type"] == "bearer"
    assert reg_data["user"]["role"] == "candidate"
    assert reg_data["user"]["email"] == "jane.synthetic@example.com"

    dup_resp = api_client.post(
        "/auth/register",
        json={
            "email": "JANE.SYNTHETIC@example.com",
            "password": "StrongPassword123!",
            "full_name": "Jane Duplicate",
        },
    )
    assert dup_resp.status_code == 409

    bad_login = api_client.post(
        "/auth/login",
        json={"email": "jane.synthetic@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    login_resp = api_client.post(
        "/auth/login",
        json={"email": "jane.synthetic@example.com", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    me_resp = api_client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "jane.synthetic@example.com"

    logs = db_session.query(AuditLog).all()
    assert any(log.action == "user.registered" for log in logs)
    assert any(log.action == "user.login_failed" for log in logs)
    assert any(log.action == "user.logged_in" for log in logs)


def test_unauthenticated_profile_access_rejected(api_client: TestClient) -> None:
    """Missing or malformed Bearer tokens are rejected with 401."""
    resp = api_client.get("/candidate/profile")
    assert resp.status_code == 401

    bad_resp = api_client.get(
        "/candidate/profile",
        headers={"Authorization": "Bearer not-a-real-jwt"},
    )
    assert bad_resp.status_code == 401


def test_candidate_profile_update_and_consent_tracking(
    api_client: TestClient,
    candidate_user_and_headers,
) -> None:
    """Candidate can view and update profile, recording consent timestamp and retention."""
    _user, _candidate, headers = candidate_user_and_headers
    get_resp = api_client.get("/candidate/profile", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["full_name"] == "Synthetic Candidate"

    put_resp = api_client.put(
        "/candidate/profile",
        headers=headers,
        json={
            "full_name": "Synthetic Candidate Updated",
            "date_of_birth": "1996-05-14",
            "current_address": "100 Sample Tech Park, Bengaluru",
            "consent_given": True,
            "consent_purpose": "Pre-employment background verification",
        },
    )
    assert put_resp.status_code == 200
    updated = put_resp.json()
    assert updated["full_name"] == "Synthetic Candidate Updated"
    assert updated["date_of_birth"] == "1996-05-14"
    assert updated["consent_given"] is True
    assert updated["consent_timestamp"] is not None
    assert updated["retention_until"] is not None
