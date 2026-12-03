"""Shared pytest fixtures for unit and integration tests."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import agent.models  # noqa: F401
from agent.core.config import get_settings
from agent.core.enums import UserRole
from agent.core.security import create_access_token, hash_password, rate_limiter
from agent.database.base import Base
from agent.database.session import clear_db_caches, get_db
from agent.main import app
from agent.models.candidate import Candidate
from agent.models.user import User


@pytest.fixture
def client() -> TestClient:
    """Provide a lightweight FastAPI TestClient for startup/health checks."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db_session(tmp_path: Path, monkeypatch) -> Session:
    """Provide an isolated SQLite database session and temp storage directories."""
    db_path = tmp_path / "test_bgv.db"
    storage_dir = tmp_path / "documents"
    reports_dir = tmp_path / "reports"
    storage_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{db_path}")
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("REPORTS_DIR", str(reports_dir))
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-jwt-secret-key-at-least-32-chars")
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "true")

    get_settings.cache_clear()
    clear_db_caches()
    rate_limiter.reset()

    engine = create_engine(
        f"sqlite+pysqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        get_settings.cache_clear()
        clear_db_caches()
        rate_limiter.reset()


@pytest.fixture
def api_client(db_session: Session) -> TestClient:
    """Provide a TestClient wired to the isolated test database session."""

    def _override_get_db():
        try:
            yield db_session
        except Exception:
            db_session.rollback()
            raise

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def admin_headers(db_session: Session) -> dict[str, str]:
    """Create a test admin user and return Bearer authorization headers."""
    admin_user = User(
        email="admin.test@example.com",
        password_hash=hash_password("AdminPass123!"),
        full_name="Test Administrator",
        role=UserRole.ADMIN.value,
        is_active=True,
    )
    db_session.add(admin_user)
    db_session.commit()
    token, _ = create_access_token(str(admin_user.id), admin_user.role)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def candidate_user_and_headers(
    db_session: Session,
) -> tuple[User, Candidate, dict[str, str]]:
    """Create a consented candidate user and return (user, candidate, auth_headers)."""
    user = User(
        email="candidate.test@example.com",
        password_hash=hash_password("CandidatePass123!"),
        full_name="Synthetic Candidate",
        role=UserRole.CANDIDATE.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()
    candidate = Candidate(
        user_id=user.id,
        phone="+91-9000000000",
        consent_given=True,
        consent_purpose="Employment background verification",
    )
    db_session.add(candidate)
    db_session.commit()
    token, _ = create_access_token(str(user.id), user.role)
    return user, candidate, {"Authorization": f"Bearer {token}"}
