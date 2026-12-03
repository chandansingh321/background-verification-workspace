"""Document validation, encrypted persistence, and access control service."""

from datetime import timedelta
import hashlib
import io
from pathlib import Path
import uuid

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy.orm import Session

from agent.core.config import get_settings
from agent.core.enums import DocumentProcessingStatus, UserRole
from agent.core.exceptions import AuthorizationError, NotFoundError, ValidationError
from agent.core.logging import configure_logging
from agent.database.base import utc_now
from agent.models.candidate import Candidate, CandidateDocument
from agent.models.user import User
from agent.services.audit_service import record_audit_log
from agent.services.storage_service import get_storage_backend

logger = configure_logging()

_EXTENSION_TO_MIME = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


def _sanitize_filename(filename: str | None) -> tuple[str, str]:
    if not filename or not filename.strip():
        raise ValidationError("Uploaded file must include a valid filename")
    base_name = Path(filename).name.strip()
    ext = Path(base_name).suffix.lower()
    if not base_name or not ext:
        raise ValidationError("Uploaded file must have a valid extension")
    return base_name[:255], ext


def _verify_file_integrity(raw_bytes: bytes, ext: str, content_type: str) -> None:
    """Verify magic bytes and structural integrity to block spoofed or corrupt uploads."""
    expected_mime = _EXTENSION_TO_MIME.get(ext)
    if expected_mime != content_type:
        raise ValidationError(
            "File extension does not match declared MIME type",
            details={"extension": ext, "content_type": content_type},
        )

    if ext == ".pdf":
        if not raw_bytes.startswith(b"%PDF-"):
            raise ValidationError("Invalid PDF signature")
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            if len(reader.pages) < 1:
                raise ValidationError("PDF document contains no pages")
        except (PdfReadError, Exception) as exc:
            if isinstance(exc, ValidationError):
                raise
            raise ValidationError("Corrupted or unreadable PDF document") from exc
    elif ext == ".png":
        if not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValidationError("Invalid PNG signature")
        _verify_image(raw_bytes, expected_format="PNG")
    elif ext in {".jpg", ".jpeg"}:
        if not raw_bytes.startswith(b"\xff\xd8\xff"):
            raise ValidationError("Invalid JPEG signature")
        _verify_image(raw_bytes, expected_format="JPEG")
    else:
        raise ValidationError("Unsupported file extension")


def _verify_image(raw_bytes: bytes, *, expected_format: str) -> None:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.format != expected_format:
                raise ValidationError("Image header does not match file extension")
            img.verify()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError("Corrupted or invalid image file") from exc


async def _read_bounded_upload(file: UploadFile, max_bytes: int) -> bytes:
    """Read upload stream in chunks while enforcing size limits."""
    chunks: list[bytes] = []
    total = 0
    chunk_size = 256 * 1024
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ValidationError(
                f"File exceeds maximum allowed size of {max_bytes} bytes",
                status_code=413,
                error_code="file_too_large",
            )
        chunks.append(chunk)
    if total == 0:
        raise ValidationError("Uploaded file is empty")
    return b"".join(chunks)


async def upload_candidate_document(
    db: Session,
    *,
    actor: User,
    candidate: Candidate,
    file: UploadFile,
    category: str,
    document_type: str,
    ip_address: str | None = None,
) -> CandidateDocument:
    """Validate, encrypt, store, and catalog an uploaded candidate document."""
    settings = get_settings()

    if not candidate.consent_given:
        raise ValidationError(
            "Candidate verification consent must be granted in profile before uploading documents"
        )

    normalized_category = category.strip().lower()
    normalized_type = document_type.strip().lower()
    if not settings.is_valid_document_category(normalized_category, normalized_type):
        raise ValidationError(
            "Unsupported document category or document type",
            details={"category": normalized_category, "document_type": normalized_type},
        )

    original_filename, ext = _sanitize_filename(file.filename)
    if ext not in settings.allowed_extensions:
        raise ValidationError(
            "File extension is not allowed",
            details={"extension": ext, "allowed": settings.allowed_extensions},
        )

    content_type = (file.content_type or "").strip().lower()
    if content_type not in settings.allowed_mime_types:
        raise ValidationError(
            "MIME type is not allowed",
            details={"content_type": content_type, "allowed": settings.allowed_mime_types},
        )

    raw_bytes = await _read_bounded_upload(file, settings.max_upload_size_bytes)
    _verify_file_integrity(raw_bytes, ext, content_type)

    sha256_checksum = hashlib.sha256(raw_bytes).hexdigest()
    stored_filename = f"{uuid.uuid4().hex}{ext}.enc"
    object_key = f"{candidate.id}/{stored_filename}"

    storage = get_storage_backend()
    storage_location = storage.put_object(object_key, raw_bytes, content_type=content_type)

    now = utc_now()
    document = CandidateDocument(
        candidate_id=candidate.id,
        category=normalized_category,
        document_type=normalized_type,
        original_filename=original_filename,
        stored_filename=stored_filename,
        storage_backend=storage.backend_name,
        storage_path=storage_location,
        object_key=object_key,
        mime_type=content_type,
        file_size_bytes=len(raw_bytes),
        sha256_checksum=sha256_checksum,
        processing_status=DocumentProcessingStatus.DOCUMENT_UPLOADED.value,
        is_encrypted=True,
        retention_until=now + timedelta(days=settings.document_retention_days),
        uploaded_at=now,
    )
    db.add(document)
    db.flush()

    record_audit_log(
        db,
        action="document.uploaded",
        resource_type="candidate_document",
        resource_id=str(document.id),
        actor_user_id=actor.id,
        candidate_id=candidate.id,
        details={
            "category": normalized_category,
            "document_type": normalized_type,
            "file_size_bytes": len(raw_bytes),
            "storage_backend": storage.backend_name,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(document)
    logger.info(
        "Document %s uploaded for candidate %s (%s/%s)",
        document.id,
        candidate.id,
        normalized_category,
        normalized_type,
    )
    return document


def get_document_for_actor(
    db: Session, *, document_id: uuid.UUID, actor: User
) -> CandidateDocument:
    """Fetch a non-deleted document while enforcing candidate ownership or admin RBAC."""
    document = (
        db.query(CandidateDocument)
        .filter(
            CandidateDocument.id == document_id,
            CandidateDocument.deleted_at.is_(None),
        )
        .first()
    )
    if document is None:
        raise NotFoundError("Document not found")

    if actor.role != UserRole.ADMIN.value:
        if actor.candidate_profile is None or document.candidate_id != actor.candidate_profile.id:
            raise AuthorizationError("You do not have access to this document")
    return document


def read_document_bytes(document: CandidateDocument) -> bytes:
    """Retrieve and decrypt the stored document payload."""
    storage = get_storage_backend()
    key = document.object_key or document.stored_filename
    return storage.get_object(key)


def delete_candidate_document(
    db: Session,
    *,
    document: CandidateDocument,
    actor: User,
    ip_address: str | None = None,
) -> None:
    """Delete encrypted object from storage and soft-delete the document record."""
    storage = get_storage_backend()
    key = document.object_key or document.stored_filename
    storage.delete_object(key)

    document.deleted_at = utc_now()
    record_audit_log(
        db,
        action="document.deleted",
        resource_type="candidate_document",
        resource_id=str(document.id),
        actor_user_id=actor.id,
        candidate_id=document.candidate_id,
        details={"category": document.category, "document_type": document.document_type},
        ip_address=ip_address,
    )
    db.commit()
