"""Application startup, configuration, PII masking, and ORM schema tests."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import create_engine, inspect

import agent.models  # noqa: F401
from agent.core.config import Settings, get_settings
from agent.core.logging import mask_identifier, mask_sensitive_text, sanitize_mapping
from agent.database.base import Base
from agent.database.session import get_session_factory


def test_home_endpoint(client: TestClient) -> None:
    """Verify the root health endpoint returns expected status."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert "running" in data["message"].lower()


def test_health_endpoint_reports_db_status(
    client: TestClient, monkeypatch
) -> None:
    """Verify /health reports connected when DB check succeeds and degraded on error."""
    monkeypatch.setattr("agent.main.check_db_connection", lambda: True)
    ok_resp = client.get("/health")
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "ok"
    assert ok_resp.json()["database"] == "connected"

    def _fail() -> bool:
        raise RuntimeError("db unreachable")

    monkeypatch.setattr("agent.main.check_db_connection", _fail)
    degraded_resp = client.get("/health")
    assert degraded_resp.status_code == 200
    assert degraded_resp.json()["status"] == "degraded"
    assert degraded_resp.json()["database"] == "unavailable"


def test_database_url_normalization() -> None:
    """Verify PostgreSQL URLs are normalized to psycopg v3 dialect."""
    settings = Settings(
        _env_file=None,
        database_url="postgresql://user:pass@localhost:5432/testdb?sslmode=require",
    )
    assert settings.database_url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in settings.database_url


def test_configurable_document_categories() -> None:
    """Verify required categories and custom category extensibility."""
    settings = Settings(_env_file=None)
    assert settings.is_valid_document_category("identity", "aadhaar_card")
    assert settings.is_valid_document_category("identity", "pan_card")
    assert settings.is_valid_document_category("education", "graduation_certificate")
    assert settings.is_valid_document_category("employment", "experience_letter")
    assert not settings.is_valid_document_category("identity", "unknown_doc")


def test_pii_masking_in_logs() -> None:
    """Ensure Aadhaar, PAN, and database credentials are masked in log text."""
    raw = "User PAN ABCDE1234F and Aadhaar 1234 5678 9012 via postgresql+psycopg://admin:secret@host/db"
    masked = mask_sensitive_text(raw)
    assert "ABCDE1234F" not in masked
    assert "1234 5678 9012" not in masked
    assert "secret" not in masked
    assert "XXXX-XXXX-9012" in masked
    assert mask_identifier("ABCDE1234F") == "XXXXXX234F"


def test_orm_metadata_contains_required_tables() -> None:
    """Verify all required background verification tables are registered."""
    expected_tables = {
        "users",
        "candidates",
        "candidate_documents",
        "extracted_data",
        "verification_requests",
        "verification_results",
        "verification_checks",
        "verification_evidence",
        "discrepancies",
        "background_reports",
        "audit_logs",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))


def test_alembic_upgrade_and_downgrade(tmp_path: Path, monkeypatch) -> None:
    """Verify initial migration upgrades and downgrades cleanly."""
    db_file = tmp_path / "migration_test.db"
    test_url = f"sqlite+pysqlite:///{db_file}"
    monkeypatch.setenv("DATABASE_URL", test_url)
    get_settings.cache_clear()

    try:
        alembic_cfg = Config("alembic.ini")
        command.upgrade(alembic_cfg, "head")

        engine = create_engine(test_url)
        tables = set(inspect(engine).get_table_names())
        expected_tables = {
            "users",
            "candidates",
            "candidate_documents",
            "extracted_data",
            "verification_requests",
            "verification_results",
            "verification_evidence",
            "background_reports",
            "audit_logs",
        }
        assert expected_tables.issubset(tables)

        command.downgrade(alembic_cfg, "base")
        remaining_tables = set(inspect(engine).get_table_names())
        assert expected_tables.isdisjoint(remaining_tables)
        engine.dispose()
    finally:
        get_settings.cache_clear()


def test_production_settings_reject_insecure_defaults() -> None:
    """Production mode must fail fast if JWT, encryption key, or SQLite defaults are used."""
    with pytest.raises(PydanticValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql://user:pass@localhost:5432/bgv",
            jwt_secret_key="insecure-dev-only-change-in-env",
            document_encryption_key="some-key",
        )


def test_lowercase_pan_and_mapping_sanitization() -> None:
    """Lowercase PAN and nested sensitive dictionary keys must be redacted."""
    masked = mask_sensitive_text("candidate pan abcde1234f")
    assert "abcde1234f" not in masked.lower()
    assert masked.endswith("F")

    cleaned = sanitize_mapping(
        {
            "password": "secret-value",
            "pan_number": "ABCDE1234F",
            "nested": {"aadhaar_number": "123456789012"},
        }
    )
    assert cleaned["password"] == "***REDACTED***"
    assert cleaned["pan_number"] == "XXXXXX234F"
    assert cleaned["nested"]["aadhaar_number"] == "XXXXXXXX9012"


def test_session_factory_is_cached() -> None:
    """SessionLocal should reuse a single cached sessionmaker instance."""
    assert get_session_factory() is get_session_factory()
