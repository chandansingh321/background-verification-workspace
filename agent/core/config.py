"""Application settings and configurable document category registry."""

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from agent.core.enums import DEFAULT_DOCUMENT_CATEGORIES

BASE_DIR = Path(__file__).resolve().parent.parent.parent
_INSECURE_JWT_PLACEHOLDERS = {
    "",
    "insecure-dev-only-change-in-env",
    "replace-with-strong-random-secret",
}
_INSECURE_ENCRYPTION_PLACEHOLDERS = {
    "",
    "replace-with-fernet-base64-key",
}


class Settings(BaseSettings):
    """Strongly typed environment-backed application settings."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Background Verification API"
    app_version: str = "1.0.0"
    app_env: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    database_url: str = Field(
        default="sqlite+pysqlite:///./bgv_dev.db",
        description="PostgreSQL connection string.",
    )

    jwt_secret_key: str = Field(default="insecure-dev-only-change-in-env")
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    document_encryption_key: str = Field(default="")

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    rate_limit_requests_per_minute: int = 120

    storage_backend: str = "local"
    storage_dir: str = "documents"
    reports_dir: str = "reports"
    max_upload_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    document_retention_days: int = 365

    s3_bucket: str = ""
    s3_region: str = ""
    s3_endpoint_url: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_prefix: str = "bgv-documents"

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    celery_task_always_eager: bool = False

    allowed_extensions: list[str] = Field(
        default_factory=lambda: [".pdf", ".png", ".jpg", ".jpeg"]
    )
    allowed_mime_types: list[str] = Field(
        default_factory=lambda: [
            "application/pdf",
            "image/png",
            "image/jpeg",
        ]
    )
    document_categories: dict[str, list[str]] = Field(
        default_factory=lambda: {
            category: list(types)
            for category, types in DEFAULT_DOCUMENT_CATEGORIES.items()
        }
    )

    llm_provider: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_timeout_seconds: float = 30.0

    ocr_provider: str = ""
    ocr_api_key: str = ""
    ocr_endpoint_url: str = ""
    ocr_timeout_seconds: float = 30.0

    identity_verification_provider: str = ""
    identity_verification_api_url: str = ""
    identity_verification_api_key: str = ""

    pan_verification_provider: str = ""
    pan_verification_api_url: str = ""
    pan_verification_api_key: str = ""

    aadhaar_verification_provider: str = ""
    aadhaar_verification_api_url: str = ""
    aadhaar_verification_api_key: str = ""

    education_verification_provider: str = ""
    education_verification_api_url: str = ""
    education_verification_api_key: str = ""

    employment_verification_provider: str = ""
    employment_verification_api_url: str = ""
    employment_verification_api_key: str = ""

    verification_timeout_seconds: float = 15.0
    verification_max_retries: int = 2

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: Any) -> str:
        """Ensure PostgreSQL URLs use the psycopg v3 SQLAlchemy dialect."""
        if not isinstance(value, str) or not value.strip():
            raise ValueError("DATABASE_URL must be a non-empty string")
        url = value.strip()
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        return url

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        """Accept comma-separated CORS origins from env vars or a list."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        return ["http://localhost:5173"]

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        """Enforce strong secrets and PostgreSQL when running in production."""
        if self.app_env.lower() == "production":
            if self.jwt_secret_key.strip() in _INSECURE_JWT_PLACEHOLDERS:
                raise ValueError("JWT_SECRET_KEY must be set to a strong secret in production")
            if self.document_encryption_key.strip() in _INSECURE_ENCRYPTION_PLACEHOLDERS:
                raise ValueError("DOCUMENT_ENCRYPTION_KEY must be configured in production")
            if self.database_url.startswith("sqlite"):
                raise ValueError("SQLite is not permitted in production; configure PostgreSQL")
        return self

    @property
    def storage_path(self) -> Path:
        """Resolved absolute path for secure document storage."""
        path = Path(self.storage_dir)
        return path if path.is_absolute() else BASE_DIR / path

    @property
    def reports_path(self) -> Path:
        """Resolved absolute path for generated verification reports."""
        path = Path(self.reports_dir)
        return path if path.is_absolute() else BASE_DIR / path

    @property
    def effective_celery_broker_url(self) -> str:
        """Return configured Celery broker URL or fall back to Redis URL."""
        return self.celery_broker_url.strip() or self.redis_url

    @property
    def effective_celery_result_backend(self) -> str:
        """Return configured Celery result backend or fall back to Redis URL."""
        return self.celery_result_backend.strip() or self.redis_url

    def is_valid_document_category(self, category: str, document_type: str) -> bool:
        """Check whether a category/document_type pair is configured."""
        allowed_types = self.document_categories.get(category)
        return allowed_types is not None and document_type in allowed_types


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
