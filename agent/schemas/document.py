"""Document upload, metadata, and category Pydantic schemas."""

from datetime import datetime
import uuid

from pydantic import BaseModel


class DocumentCategoriesResponse(BaseModel):
    """Configured verification categories and supported document types."""

    categories: dict[str, list[str]]
    allowed_extensions: list[str]
    max_upload_size_bytes: int


class DocumentResponse(BaseModel):
    """Sanitized candidate document metadata (never exposes server paths)."""

    id: uuid.UUID
    candidate_id: uuid.UUID
    category: str
    document_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_checksum: str
    storage_backend: str
    processing_status: str
    processing_error: str | None = None
    is_encrypted: bool
    celery_task_id: str | None = None
    uploaded_at: datetime
    retention_until: datetime | None = None

    model_config = {"from_attributes": True}


class DocumentUploadResponse(BaseModel):
    """Response returned after secure document upload."""

    message: str
    document: DocumentResponse
